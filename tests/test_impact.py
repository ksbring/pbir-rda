"""
Test suite for TMDL parser and impact analysis.

Tests the tmdl_parser module (measure extraction from .tmdl files) and the
impact subcommand (cross-referencing model measures against report visuals).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pbi_dependency_analyzer.analyzer import PowerBIReportAnalyzer
from pbi_dependency_analyzer.models import to_dict
from pbi_dependency_analyzer.tmdl_parser import (
    discover_semantic_models,
    parse_tmdl_model,
)

# ------------------------------------------------------------------
# Fixtures — synthetic TMDL semantic model
# ------------------------------------------------------------------


@pytest.fixture()
def model_dir(tmp_path: Path) -> Path:
    """Create a synthetic TMDL semantic model.

    Layout::

        TestModel.SemanticModel/
        └── definition/
            ├── model.tmdl
            └── tables/
                ├── Sales.tmdl
                └── _Measures.tmdl
    """
    root = tmp_path / "TestModel.SemanticModel"
    tables = root / "definition" / "tables"
    tables.mkdir(parents=True)

    # model.tmdl
    (root / "definition" / "model.tmdl").write_text(
        "model Model\n\tculture: en-US\n\n\tref table Sales\n\tref table _Measures\n",
        encoding="utf-8",
    )

    # Sales.tmdl — table with one measure inline
    (tables / "Sales.tmdl").write_text(
        "table Sales\n"
        "\tlineageTag: abc-123\n"
        "\n"
        "\tcolumn Amount\n"
        "\t\tdataType: int64\n"
        "\t\tlineageTag: col-1\n"
        "\n"
        "\t/// Total revenue from all sales.\n"
        "\tmeasure 'Total Sales' = SUM(Sales[Amount])\n"
        "\t\tformatString: $#,##0\n"
        "\t\tdisplayFolder: Revenue\n"
        "\t\tlineageTag: m-1\n"
        "\n"
        "\tcolumn Region\n"
        "\t\tdataType: string\n",
        encoding="utf-8",
    )

    # _Measures.tmdl — dedicated measures table with multiple measures
    (tables / "_Measures.tmdl").write_text(
        "table _Measures\n"
        "\tlineageTag: meas-table\n"
        "\n"
        "\t/// Average order value.\n"
        "\tmeasure 'Avg Order Value' = DIVIDE([Total Sales], [Order Count])\n"
        "\t\tformatString: $#,##0.00\n"
        "\t\tdisplayFolder: KPIs\n"
        "\t\tlineageTag: m-2\n"
        "\n"
        "\tmeasure 'Order Count' = COUNTROWS(Sales)\n"
        "\t\tformatString: #,##0\n"
        "\t\tlineageTag: m-3\n"
        "\n"
        "\tmeasure 'Dead Measure' = 42\n"
        "\t\tlineageTag: m-4\n"
        "\n"
        "\t/// Year-over-year growth.\n"
        "\t/// Compares current vs previous year.\n"
        "\tmeasure 'YoY Growth' = ```\n"
        "\t\tVAR CurrentYear = [Total Sales]\n"
        "\t\tVAR PriorYear = CALCULATE([Total Sales], SAMEPERIODLASTYEAR(Date[Date]))\n"
        "\t\tRETURN DIVIDE(CurrentYear - PriorYear, PriorYear)\n"
        "\t\t```\n"
        "\t\tformatString: 0.0%\n"
        "\t\tdisplayFolder: KPIs\n"
        "\t\tlineageTag: m-5\n",
        encoding="utf-8",
    )

    return root


@pytest.fixture()
def report_with_model(tmp_path: Path, model_dir: Path) -> Path:
    """Create a PBIR report that references the test semantic model.

    Uses two measures from the model:
    - Sales[Total Sales] in a card visual
    - _Measures[Avg Order Value] in a bar chart
    """
    root = tmp_path / "TestReport.Report"
    defn = root / "definition"
    pages = defn / "pages"
    page1 = pages / "page1"
    vis1 = page1 / "visuals" / "vis1"
    vis2 = page1 / "visuals" / "vis2"

    for d in [vis1, vis2]:
        d.mkdir(parents=True)

    # definition.pbir — points to model
    rel_model = f"../{model_dir.name}"
    (root / "definition.pbir").write_text(
        json.dumps(
            {
                "version": "4.0",
                "datasetReference": {"byPath": {"path": rel_model}},
            }
        ),
        encoding="utf-8",
    )

    # report.json
    (defn / "report.json").write_text(
        json.dumps({}),
        encoding="utf-8",
    )

    # pages.json
    (pages / "pages.json").write_text(
        json.dumps({"pageOrder": ["page1"]}),
        encoding="utf-8",
    )

    # page1/page.json
    (page1 / "page.json").write_text(
        json.dumps(
            {
                "displayName": "Overview",
                "width": 1280,
                "height": 720,
            }
        ),
        encoding="utf-8",
    )

    # vis1 — card with Sales[Total Sales]
    (vis1 / "visual.json").write_text(
        json.dumps(
            {
                "visual": {
                    "visualType": "card",
                    "query": {
                        "queryState": {
                            "Values": {
                                "projections": [
                                    {
                                        "field": {
                                            "Measure": {
                                                "Expression": {"SourceRef": {"Entity": "Sales"}},
                                                "Property": "Total Sales",
                                            }
                                        }
                                    }
                                ]
                            }
                        }
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    # vis2 — bar chart with _Measures[Avg Order Value]
    (vis2 / "visual.json").write_text(
        json.dumps(
            {
                "visual": {
                    "visualType": "barChart",
                    "query": {
                        "queryState": {
                            "Values": {
                                "projections": [
                                    {
                                        "field": {
                                            "Measure": {
                                                "Expression": {
                                                    "SourceRef": {"Entity": "_Measures"}
                                                },
                                                "Property": "Avg Order Value",
                                            }
                                        }
                                    }
                                ]
                            },
                            "Category": {
                                "projections": [
                                    {
                                        "field": {
                                            "Column": {
                                                "Expression": {"SourceRef": {"Entity": "Sales"}},
                                                "Property": "Region",
                                            }
                                        }
                                    }
                                ]
                            },
                        }
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    return root


@pytest.fixture()
def second_report(tmp_path: Path, model_dir: Path) -> Path:
    """Create a second report referencing the same model.

    Uses Sales[Total Sales] — making it a shared measure.
    """
    root = tmp_path / "SecondReport.Report"
    defn = root / "definition"
    pages = defn / "pages"
    page1 = pages / "page1"
    vis1 = page1 / "visuals" / "vis1"

    vis1.mkdir(parents=True)

    rel_model = f"../{model_dir.name}"
    (root / "definition.pbir").write_text(
        json.dumps(
            {
                "version": "4.0",
                "datasetReference": {"byPath": {"path": rel_model}},
            }
        ),
        encoding="utf-8",
    )

    (defn / "report.json").write_text(json.dumps({}), encoding="utf-8")
    (pages / "pages.json").write_text(json.dumps({"pageOrder": ["page1"]}), encoding="utf-8")
    (page1 / "page.json").write_text(
        json.dumps({"displayName": "Dashboard", "width": 1280, "height": 720}),
        encoding="utf-8",
    )

    (vis1 / "visual.json").write_text(
        json.dumps(
            {
                "visual": {
                    "visualType": "kpi",
                    "query": {
                        "queryState": {
                            "Values": {
                                "projections": [
                                    {
                                        "field": {
                                            "Measure": {
                                                "Expression": {"SourceRef": {"Entity": "Sales"}},
                                                "Property": "Total Sales",
                                            }
                                        }
                                    }
                                ]
                            }
                        }
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    return root


# ==================================================================
# TMDL Parser tests
# ==================================================================


class TestTmdlParser:
    """Tests for the tmdl_parser module."""

    def test_parse_model_basic(self, model_dir: Path) -> None:
        """Parser finds all measures across multiple .tmdl files."""
        model = parse_tmdl_model(model_dir)
        assert model.measure_count == 5
        assert "Sales" in model.tables_with_measures
        assert "_Measures" in model.tables_with_measures

    def test_measure_names(self, model_dir: Path) -> None:
        """Every expected measure is present."""
        model = parse_tmdl_model(model_dir)
        names = {m.name for m in model.measures}
        assert names == {
            "Total Sales",
            "Avg Order Value",
            "Order Count",
            "Dead Measure",
            "YoY Growth",
        }

    def test_qualified_names(self, model_dir: Path) -> None:
        """Qualified names follow Table[Measure] format."""
        model = parse_tmdl_model(model_dir)
        qnames = model.qualified_names()
        assert "Sales[Total Sales]" in qnames
        assert "_Measures[Avg Order Value]" in qnames
        assert "_Measures[Dead Measure]" in qnames

    def test_description_single_line(self, model_dir: Path) -> None:
        """Single-line /// descriptions are captured."""
        model = parse_tmdl_model(model_dir)
        m = model.find("Sales[Total Sales]")
        assert m is not None
        assert "revenue" in m.description.lower()

    def test_description_multi_line(self, model_dir: Path) -> None:
        """Multi-line /// descriptions are joined."""
        model = parse_tmdl_model(model_dir)
        m = model.find("_Measures[YoY Growth]")
        assert m is not None
        assert "year-over-year" in m.description.lower()
        assert "previous year" in m.description.lower()

    def test_display_folder(self, model_dir: Path) -> None:
        """displayFolder property is captured."""
        model = parse_tmdl_model(model_dir)
        m = model.find("Sales[Total Sales]")
        assert m is not None
        assert m.display_folder == "Revenue"

    def test_format_string(self, model_dir: Path) -> None:
        """formatString property is captured."""
        model = parse_tmdl_model(model_dir)
        m = model.find("_Measures[Avg Order Value]")
        assert m is not None
        assert "$" in m.format_string

    def test_inline_expression(self, model_dir: Path) -> None:
        """Single-line expressions are captured."""
        model = parse_tmdl_model(model_dir)
        m = model.find("Sales[Total Sales]")
        assert m is not None
        assert "SUM" in m.expression

    def test_backtick_expression(self, model_dir: Path) -> None:
        """Triple-backtick DAX blocks are captured."""
        model = parse_tmdl_model(model_dir)
        m = model.find("_Measures[YoY Growth]")
        assert m is not None
        assert "CALCULATE" in m.expression

    def test_find_returns_none_for_unknown(self, model_dir: Path) -> None:
        """find() returns None for non-existent measures."""
        model = parse_tmdl_model(model_dir)
        assert model.find("Nope[Nothing]") is None

    def test_no_table_files(self, tmp_path: Path) -> None:
        """Parser returns empty model if no tables directory exists."""
        empty = tmp_path / "Empty.SemanticModel"
        empty.mkdir()
        model = parse_tmdl_model(empty)
        assert model.measure_count == 0

    def test_discover_semantic_models(self, model_dir: Path) -> None:
        """discover_semantic_models finds models under a root."""
        models = discover_semantic_models(model_dir.parent)
        assert len(models) == 1
        assert models[0].name == model_dir.name


# ==================================================================
# Impact analysis tests
# ==================================================================


class TestImpact:
    """Tests for the impact subcommand."""

    def test_basic_impact(self, model_dir: Path, report_with_model: Path) -> None:
        """Impact correctly identifies used, dead, and measure counts."""
        result = PowerBIReportAnalyzer.impact(
            model_dir,
            report_paths=[report_with_model],
        )
        assert result.total_measures == 5
        assert result.used_measures == 3  # Total Sales, Avg Order Value, Order Count
        assert result.dead_measures == 2  # Dead Measure, YoY Growth
        assert result.reports_scanned == 1

    def test_dead_measures_identified(self, model_dir: Path, report_with_model: Path) -> None:
        """Dead measures appear in the dead_measure_names list."""
        result = PowerBIReportAnalyzer.impact(
            model_dir,
            report_paths=[report_with_model],
        )
        assert "_Measures[Dead Measure]" in result.dead_measure_names
        assert "_Measures[YoY Growth]" in result.dead_measure_names
        # Used measures should NOT be in dead list
        assert "Sales[Total Sales]" not in result.dead_measure_names
        assert "_Measures[Order Count]" not in result.dead_measure_names

    def test_used_measure_references(self, model_dir: Path, report_with_model: Path) -> None:
        """Used measures have correct reference details."""
        result = PowerBIReportAnalyzer.impact(
            model_dir,
            report_paths=[report_with_model],
        )
        used = [m for m in result.measures if m.status == "used"]
        assert len(used) == 3

        total_sales = next(m for m in used if m.name == "Total Sales")
        assert total_sales.reference_count >= 1
        assert total_sales.references[0].page_name == "Overview"
        assert total_sales.references[0].visual_type == "card"

    def test_shared_measures(
        self,
        model_dir: Path,
        report_with_model: Path,
        second_report: Path,
    ) -> None:
        """Measures used by 2+ reports are flagged as shared."""
        result = PowerBIReportAnalyzer.impact(
            model_dir,
            report_paths=[report_with_model, second_report],
        )
        assert result.shared_measures >= 1
        assert "Sales[Total Sales]" in result.shared_measure_names

    def test_measure_filter(self, model_dir: Path, report_with_model: Path) -> None:
        """--measure flag restricts output to a single measure."""
        result = PowerBIReportAnalyzer.impact(
            model_dir,
            report_paths=[report_with_model],
            measure_name="Sales[Total Sales]",
        )
        # Only the filtered measure should appear
        assert len(result.measures) == 1
        assert result.measures[0].name == "Total Sales"
        assert result.measures[0].status == "used"

    def test_measure_filter_dead(self, model_dir: Path, report_with_model: Path) -> None:
        """--measure flag works for dead measures too."""
        result = PowerBIReportAnalyzer.impact(
            model_dir,
            report_paths=[report_with_model],
            measure_name="_Measures[Dead Measure]",
        )
        assert len(result.measures) == 1
        assert result.measures[0].status == "dead"

    def test_auto_discover_reports(self, model_dir: Path, report_with_model: Path) -> None:
        """When no reports given, discovers linked reports in parent dir."""
        # Both model and report are in tmp_path
        result = PowerBIReportAnalyzer.impact(model_dir)
        # Should discover the report via definition.pbir linkage
        assert result.reports_scanned >= 1

    def test_impact_to_dict(self, model_dir: Path, report_with_model: Path) -> None:
        """Impact results serialize to dict correctly."""
        result = PowerBIReportAnalyzer.impact(
            model_dir,
            report_paths=[report_with_model],
        )
        d = to_dict(result)
        assert d["command"] == "impact"
        assert d["total_measures"] == 5
        assert isinstance(d["measures"], list)
        assert isinstance(d["dead_measure_names"], list)


class TestImpactFormatting:
    """Tests for impact output formatting."""

    def test_markdown_format(self, model_dir: Path, report_with_model: Path) -> None:
        """Markdown output contains expected sections."""
        from pbi_dependency_analyzer.formatters import format_output

        result = PowerBIReportAnalyzer.impact(
            model_dir,
            report_paths=[report_with_model],
        )
        md = format_output(to_dict(result), "markdown")
        assert "# Impact Analysis:" in md
        assert "Dead Measures" in md
        assert "Measure Details" in md

    def test_text_format(self, model_dir: Path, report_with_model: Path) -> None:
        """Text output contains expected content."""
        from pbi_dependency_analyzer.formatters import format_output

        result = PowerBIReportAnalyzer.impact(
            model_dir,
            report_paths=[report_with_model],
        )
        text = format_output(to_dict(result), "text")
        assert "Impact Analysis:" in text
        assert "Dead measures:" in text
