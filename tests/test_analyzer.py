"""
Test suite for Power BI Report Dependency Analyzer.

Uses synthetic PBIR fixtures to test each subcommand independently.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pbi_dependency_analyzer.analyzer import PowerBIReportAnalyzer
from pbi_dependency_analyzer.models import to_dict
from pbi_dependency_analyzer.reader import ReportReader

# ------------------------------------------------------------------
# Fixtures — synthetic PBIR report on disk
# ------------------------------------------------------------------


@pytest.fixture()
def report_dir(tmp_path: Path) -> Path:
    """Create a minimal synthetic PBIR report structure.

    Layout::

        TestReport.Report/
        ├── definition.pbir
        └── definition/
            ├── report.json
            ├── pages/
            │   ├── pages.json
            │   └── page1/
            │       ├── page.json
            │       └── visuals/
            │           ├── vis1/visual.json   (card with a measure)
            │           └── vis2/visual.json   (slicer with a column)
            └── bookmarks/
                ├── bookmarks.json
                └── bm1.bookmark.json
    """
    root = tmp_path / "TestReport.Report"
    defn = root / "definition"
    pages = defn / "pages"
    page1 = pages / "page1"
    vis1 = page1 / "visuals" / "vis1"
    vis2 = page1 / "visuals" / "vis2"
    vis3 = page1 / "visuals" / "vis3"
    vis4 = page1 / "visuals" / "vis4"
    bm_dir = defn / "bookmarks"

    for d in [vis1, vis2, vis3, vis4, bm_dir]:
        d.mkdir(parents=True)

    # definition.pbir
    (root / "definition.pbir").write_text(
        json.dumps(
            {
                "version": "4.0",
                "datasetReference": {"byPath": {"path": "../MyModel.SemanticModel"}},
            }
        ),
        encoding="utf-8",
    )

    # report.json (theme + report-level filter)
    (defn / "report.json").write_text(
        json.dumps(
            {
                "themeCollection": {
                    "customTheme": {"name": "TestTheme.json", "type": "RegisteredResources"}
                },
                "filterConfig": {
                    "filters": [
                        {
                            "name": "rf1",
                            "field": {
                                "Column": {
                                    "Expression": {"SourceRef": {"Entity": "Date"}},
                                    "Property": "Year",
                                }
                            },
                            "type": "Categorical",
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    # pages.json
    (pages / "pages.json").write_text(
        json.dumps({"pageOrder": ["page1"]}),
        encoding="utf-8",
    )

    (page1 / "page.json").write_text(
        json.dumps(
            {
                "displayName": "Overview",
                "width": 1280,
                "height": 720,
                "displayOption": "FitToPage",
                "filterConfig": {
                    "filters": [
                        {
                            "name": "pf1",
                            "field": {
                                "Column": {
                                    "Expression": {"SourceRef": {"Entity": "Plant"}},
                                    "Property": "Name",
                                }
                            },
                            "type": "Categorical",
                        },
                        {
                            "name": "pf2",
                            "field": {
                                "Column": {
                                    "Expression": {"SourceRef": {"Entity": "Plant"}},
                                    "Property": "Network",
                                }
                            },
                            "type": "Categorical",
                            "isHiddenInViewMode": True,
                            "isLockedInViewMode": True,
                        },
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    # vis1 — card with a measure
    (vis1 / "visual.json").write_text(
        json.dumps(
            {
                "name": "vis1",
                "position": {
                    "x": 10,
                    "y": 20,
                    "width": 200,
                    "height": 100,
                    "z": 1000,
                    "tabOrder": 1,
                },
                "visual": {
                    "visualType": "cardVisual",
                    "query": {
                        "queryState": {
                            "Values": {
                                "projections": [
                                    {
                                        "field": {
                                            "Measure": {
                                                "Expression": {"SourceRef": {"Entity": "Sales"}},
                                                "Property": "Total Revenue",
                                            }
                                        }
                                    }
                                ]
                            }
                        }
                    },
                },
                "filterConfig": {
                    "filters": [
                        {
                            "name": "vf1",
                            "field": {
                                "Column": {
                                    "Expression": {"SourceRef": {"Entity": "Product"}},
                                    "Property": "Category",
                                }
                            },
                            "type": "Categorical",
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    # vis2 — slicer with a column
    (vis2 / "visual.json").write_text(
        json.dumps(
            {
                "name": "vis2",
                "position": {"x": 300, "y": 20, "width": 150, "height": 50, "z": 2000},
                "visual": {
                    "visualType": "slicer",
                    "query": {
                        "queryState": {
                            "Rows": {
                                "projections": [
                                    {
                                        "field": {
                                            "Column": {
                                                "Expression": {"SourceRef": {"Entity": "Date"}},
                                                "Property": "Month",
                                            }
                                        }
                                    }
                                ]
                            }
                        }
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    # vis3 — shape with a measure in solid.color.expr (border color)
    (vis3 / "visual.json").write_text(
        json.dumps(
            {
                "name": "vis3",
                "position": {"x": 500, "y": 20, "width": 100, "height": 100, "z": 3000},
                "visual": {
                    "visualType": "shape",
                },
                "visualContainerObjects": {
                    "border": [
                        {
                            "properties": {
                                "color": {
                                    "solid": {
                                        "color": {
                                            "expr": {
                                                "Measure": {
                                                    "Expression": {
                                                        "SourceRef": {"Entity": "_Measures"}
                                                    },
                                                    "Property": "Accent Color",
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    # vis4 — textbox with visualContainerObjects inside visual (nested path)
    (vis4 / "visual.json").write_text(
        json.dumps(
            {
                "name": "vis4",
                "position": {"x": 600, "y": 20, "width": 200, "height": 50, "z": 4000},
                "visual": {
                    "visualType": "textbox",
                    "visualContainerObjects": {
                        "title": [
                            {
                                "properties": {
                                    "text": {
                                        "expr": {
                                            "Measure": {
                                                "Expression": {
                                                    "SourceRef": {"Entity": "_Measures"}
                                                },
                                                "Property": "Period Title",
                                            }
                                        }
                                    }
                                }
                            }
                        ]
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    # bookmarks.json
    (bm_dir / "bookmarks.json").write_text(
        json.dumps(
            {
                "items": [
                    {"name": "bm1", "displayName": "Default View"},
                ]
            }
        ),
        encoding="utf-8",
    )

    # bm1.bookmark.json
    (bm_dir / "bm1.bookmark.json").write_text(
        json.dumps(
            {
                "displayName": "Default View",
                "name": "bm1",
                "options": {
                    "targetVisualNames": ["vis1"],
                },
                "explorationState": {"activeSection": "page1"},
            }
        ),
        encoding="utf-8",
    )

    return root


# ------------------------------------------------------------------
# ReportReader tests
# ------------------------------------------------------------------


class TestReportReader:
    def test_is_pbir(self, report_dir: Path) -> None:
        r = ReportReader(report_dir)
        assert r.is_pbir is True

    def test_semantic_model_path(self, report_dir: Path) -> None:
        r = ReportReader(report_dir)
        assert r.semantic_model_path == "../MyModel.SemanticModel"

    def test_theme_name(self, report_dir: Path) -> None:
        r = ReportReader(report_dir)
        assert r.theme_name == "TestTheme.json"

    def test_page_ids_ordered(self, report_dir: Path) -> None:
        r = ReportReader(report_dir)
        assert r.page_ids_ordered == ["page1"]

    def test_page_name(self, report_dir: Path) -> None:
        r = ReportReader(report_dir)
        assert r.page_name("page1") == "Overview"

    def test_find_page_id_by_name(self, report_dir: Path) -> None:
        r = ReportReader(report_dir)
        assert r.find_page_id("Overview") == "page1"
        assert r.find_page_id("overview") == "page1"  # case-insensitive

    def test_find_page_id_by_id(self, report_dir: Path) -> None:
        r = ReportReader(report_dir)
        assert r.find_page_id("page1") == "page1"

    def test_find_page_not_found(self, report_dir: Path) -> None:
        r = ReportReader(report_dir)
        assert r.find_page_id("nonexistent") is None

    def test_visual_ids(self, report_dir: Path) -> None:
        r = ReportReader(report_dir)
        assert r.visual_ids("page1") == ["vis1", "vis2", "vis3", "vis4"]

    def test_visual_json(self, report_dir: Path) -> None:
        r = ReportReader(report_dir)
        vdata = r.visual_json("page1", "vis1")
        assert vdata["visual"]["visualType"] == "cardVisual"

    def test_bookmark_ids(self, report_dir: Path) -> None:
        r = ReportReader(report_dir)
        assert r.bookmark_ids() == ["bm1"]

    def test_report_filters_raw(self, report_dir: Path) -> None:
        r = ReportReader(report_dir)
        filters = r.report_filters_raw()
        assert len(filters) == 1
        assert filters[0]["name"] == "rf1"


# ------------------------------------------------------------------
# Analyzer deps (legacy) tests
# ------------------------------------------------------------------


class TestDeps:
    def test_analyze_returns_pages(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        result = a.analyze()
        assert result["command"] == "deps"
        assert result["total_pages_analyzed"] == 1
        assert result["pages_with_dependencies"] == 1

    def test_deps_finds_measure_and_column(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        result = a.analyze()
        page = result["pages"][0]
        all_deps = [d for v in page["visuals"] for d in v["dependencies"]]
        tables = {d["table"] for d in all_deps}
        assert "Sales" in tables
        assert "Date" in tables

    def test_deps_visual_types(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        result = a.analyze()
        page = result["pages"][0]
        types = {v["visual_type"] for v in page["visuals"]}
        assert "cardVisual" in types
        assert "slicer" in types


# ------------------------------------------------------------------
# Summary tests
# ------------------------------------------------------------------


class TestSummary:
    def test_summary_basic(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        s = a.summary()
        assert s.command == "summary"
        assert s.report_name == "TestReport"
        assert s.page_count == 1
        assert s.visual_count == 4
        assert s.semantic_model == "../MyModel.SemanticModel"
        assert s.theme == "TestTheme.json"
        assert s.bookmark_count == 1

    def test_summary_visual_types(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        s = a.summary()
        assert s.visual_types.get("cardVisual") == 1
        assert s.visual_types.get("slicer") == 1
        assert s.visual_types.get("shape") == 1
        assert s.visual_types.get("textbox") == 1

    def test_summary_report_filters(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        s = a.summary()
        assert len(s.report_filters) == 1
        assert s.report_filters[0].entity == "Date"
        assert s.report_filters[0].property == "Year"

    def test_summary_serializable(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        d = to_dict(a.summary())
        assert isinstance(d, dict)
        assert d["command"] == "summary"
        # Ensure JSON roundtrip works
        json.dumps(d)


# ------------------------------------------------------------------
# Search tests
# ------------------------------------------------------------------


class TestSearch:
    def test_search_by_table(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        r = a.search(table="Sales")
        assert r.total_matches == 1
        assert r.results[0].visual_type == "cardVisual"

    def test_search_by_measure(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        r = a.search(measure="Total Revenue")
        assert r.total_matches == 1

    def test_search_by_column(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        r = a.search(column="Month")
        assert r.total_matches == 1
        assert r.results[0].visual_type == "slicer"

    def test_search_by_visual_type(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        r = a.search(visual_type="slicer")
        assert r.total_matches == 1

    def test_search_case_insensitive(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        r = a.search(table="sales")
        assert r.total_matches == 1

    def test_search_no_match(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        r = a.search(table="NonexistentTable")
        assert r.total_matches == 0


# ------------------------------------------------------------------
# Page tests
# ------------------------------------------------------------------


class TestPage:
    def test_page_by_name(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        p = a.page_detail("Overview")
        assert p is not None
        assert p.page_name == "Overview"
        assert p.visual_count == 4
        assert p.width == 1280
        assert p.height == 720

    def test_page_by_id(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        p = a.page_detail("page1")
        assert p is not None
        assert p.page_name == "Overview"

    def test_page_not_found(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        p = a.page_detail("nonexistent")
        assert p is None

    def test_page_has_filters(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        p = a.page_detail("Overview")
        assert p is not None
        assert len(p.filters) == 2
        assert p.filters[0].entity == "Plant"

    def test_page_visuals_have_deps(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        p = a.page_detail("Overview")
        assert p is not None
        card = next(v for v in p.visuals if v.visual_type == "cardVisual")
        assert any(d.name == "Total Revenue" for d in card.dependencies)


# ------------------------------------------------------------------
# Filters tests
# ------------------------------------------------------------------


class TestFilters:
    def test_filter_counts(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        f = a.filters()
        assert f.command == "filters"
        assert len(f.report_filters) == 1
        assert len(f.page_filters) == 2
        assert len(f.visual_filters) == 1
        assert f.total_filters == 4

    def test_filter_levels(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        f = a.filters()
        assert f.report_filters[0].level == "report"
        assert f.page_filters[0].level == "page"
        assert f.visual_filters[0].level == "visual"

    def test_visual_filter_entity(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        f = a.filters()
        vf = f.visual_filters[0]
        assert vf.entity == "Product"
        assert vf.property == "Category"
        assert vf.visual_id == "vis1"


# ------------------------------------------------------------------
# Nested expression (solid.color.expr) tests
# ------------------------------------------------------------------


class TestNestedExprDeps:
    """Tests that measures inside solid.color.expr patterns are captured."""

    def test_solid_color_measure_found(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        p = a.page_detail("Overview")
        assert p is not None
        vis = next(v for v in p.visuals if v.visual_type == "shape")
        assert any(d.table == "_Measures" and d.name == "Accent Color" for d in vis.dependencies)

    def test_solid_color_usage_is_conditional_formatting(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        p = a.page_detail("Overview")
        assert p is not None
        vis = next(v for v in p.visuals if v.visual_type == "shape")
        dep = next(d for d in vis.dependencies if d.name == "Accent Color")
        assert dep.usage == "conditional_formatting"

    def test_solid_color_searchable(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        r = a.search(measure="Accent Color")
        assert r.total_matches == 1
        assert r.results[0].visual_type == "shape"

    def test_nested_visual_container_objects_inside_visual(self, report_dir: Path) -> None:
        """Measures in visual.visualContainerObjects (nested path) are captured."""
        a = PowerBIReportAnalyzer(report_dir)
        p = a.page_detail("Overview")
        assert p is not None
        vis = next(v for v in p.visuals if v.visual_type == "textbox")
        assert any(d.table == "_Measures" and d.name == "Period Title" for d in vis.dependencies)


# ------------------------------------------------------------------
# Hidden/locked filter tests
# ------------------------------------------------------------------


class TestHiddenFilters:
    """Tests that isHiddenInViewMode and isLockedInViewMode are captured."""

    def test_hidden_filter_flag(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        f = a.filters()
        hidden = [pf for pf in f.page_filters if pf.is_hidden]
        assert len(hidden) == 1
        assert hidden[0].property == "Network"

    def test_locked_filter_flag(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        f = a.filters()
        locked = [pf for pf in f.page_filters if pf.is_locked]
        assert len(locked) == 1
        assert locked[0].property == "Network"

    def test_non_hidden_filter_has_none(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        f = a.filters()
        normal = next(pf for pf in f.page_filters if pf.property == "Name")
        assert normal.is_hidden is None
        assert normal.is_locked is None


# ------------------------------------------------------------------
# Bookmarks tests
# ------------------------------------------------------------------


class TestBookmarks:
    def test_bookmark_count(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        b = a.bookmarks()
        assert b.command == "bookmarks"
        assert b.total_bookmarks == 1

    def test_standalone_bookmark(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        b = a.bookmarks()
        assert len(b.standalone_bookmarks) == 1
        bm = b.standalone_bookmarks[0]
        assert bm.display_name == "Default View"
        assert bm.target_visuals == ["vis1"]
        assert bm.active_section == "page1"


# ------------------------------------------------------------------
# Layout tests
# ------------------------------------------------------------------


class TestLayout:
    def test_layout_all_pages(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        lay = a.layout()
        assert lay.command == "layout"
        assert len(lay.pages) == 1
        assert len(lay.pages[0].visuals) == 4

    def test_layout_single_page(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        lay = a.layout(page_name_or_id="Overview")
        assert len(lay.pages) == 1
        assert lay.pages[0].page_name == "Overview"

    def test_layout_positions(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        lay = a.layout()
        card = next(v for v in lay.pages[0].visuals if v.visual_type == "cardVisual")
        assert card.x == 10
        assert card.y == 20
        assert card.width == 200
        assert card.height == 100
        assert card.z == 1000
        assert card.tab_order == 1

    def test_layout_page_not_found(self, report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(report_dir)
        lay = a.layout(page_name_or_id="nonexistent")
        assert len(lay.pages) == 0


# ------------------------------------------------------------------
# CLI tests
# ------------------------------------------------------------------


class TestCLI:
    def test_cli_deps(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["deps", str(report_dir)])
        assert result == 0

    def test_cli_backwards_compat(self, report_dir: Path) -> None:
        """Bare report path (no subcommand) should default to deps."""
        from pbi_dependency_analyzer.cli import main

        result = main([str(report_dir)])
        assert result == 0

    def test_cli_summary(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["summary", str(report_dir)])
        assert result == 0

    def test_cli_search(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["search", str(report_dir), "--table", "Sales"])
        assert result == 0

    def test_cli_page(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["page", str(report_dir), "Overview"])
        assert result == 0

    def test_cli_filters(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["filters", str(report_dir)])
        assert result == 0

    def test_cli_bookmarks(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["bookmarks", str(report_dir)])
        assert result == 0

    def test_cli_layout(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["layout", str(report_dir)])
        assert result == 0

    def test_cli_search_requires_flag(self, report_dir: Path) -> None:
        """search without criteria should exit with error."""
        from pbi_dependency_analyzer.cli import main

        with pytest.raises(SystemExit):
            main(["search", str(report_dir)])

    def test_cli_bad_path(self) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["deps", "/nonexistent/path"])
        assert result == 1


# ------------------------------------------------------------------
# Legacy report PBIR validation tests
# ------------------------------------------------------------------


@pytest.fixture()
def legacy_report_dir(tmp_path: Path) -> Path:
    """Create a legacy report (no definition/ folder)."""
    root = tmp_path / "Legacy.Report"
    root.mkdir()
    # Legacy format has a single report.json at root
    (root / "report.json").write_text(
        json.dumps({"id": "legacy-report", "reportId": "12345"}),
        encoding="utf-8",
    )
    return root


class TestLegacyValidation:
    def test_reader_reports_not_pbir(self, legacy_report_dir: Path) -> None:
        r = ReportReader(legacy_report_dir)
        assert r.is_pbir is False

    def test_cli_rejects_legacy_deps(self, legacy_report_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["deps", str(legacy_report_dir)])
        assert result == 1

    def test_cli_rejects_legacy_summary(self, legacy_report_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["summary", str(legacy_report_dir)])
        assert result == 1

    def test_cli_rejects_legacy_search(self, legacy_report_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["search", str(legacy_report_dir), "--table", "Sales"])
        assert result == 1


# ------------------------------------------------------------------
# Diff tests
# ------------------------------------------------------------------


@pytest.fixture()
def report_dir_b(tmp_path: Path, report_dir: Path) -> Path:
    """Create a modified copy of the base report for diff testing.

    Changes vs report_dir:
      - page1/Overview: vis1 measure changed to "Gross Revenue"
      - page2 added: "Details" page with vis3
      - bookmarks: bm2 added
    """
    import shutil

    root = tmp_path / "TestReportB.Report"
    shutil.copytree(report_dir, root)

    defn = root / "definition"
    pages = defn / "pages"

    # Modify vis1 — change measure from "Total Revenue" to "Gross Revenue"
    vis1_path = pages / "page1" / "visuals" / "vis1" / "visual.json"
    vis1_data = json.loads(vis1_path.read_text(encoding="utf-8"))
    vis1_data["visual"]["query"]["queryState"]["Values"]["projections"][0]["field"]["Measure"][
        "Property"
    ] = "Gross Revenue"
    vis1_path.write_text(json.dumps(vis1_data), encoding="utf-8")

    # Add page2 with vis3
    page2 = pages / "page2"
    vis3 = page2 / "visuals" / "vis3"
    vis3.mkdir(parents=True)
    (page2 / "page.json").write_text(
        json.dumps({"displayName": "Details", "width": 1280, "height": 720}),
        encoding="utf-8",
    )
    (vis3 / "visual.json").write_text(
        json.dumps(
            {
                "name": "vis3",
                "position": {"x": 0, "y": 0, "width": 400, "height": 300, "z": 0},
                "visual": {
                    "visualType": "pivotTable",
                    "query": {
                        "queryState": {
                            "Values": {
                                "projections": [
                                    {
                                        "field": {
                                            "Measure": {
                                                "Expression": {
                                                    "SourceRef": {"Entity": "Inventory"}
                                                },
                                                "Property": "On Hand",
                                            }
                                        }
                                    }
                                ]
                            }
                        }
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    # Update pages.json to include page2
    pages_json_path = pages / "pages.json"
    pages_json_path.write_text(
        json.dumps({"pageOrder": ["page1", "page2"]}),
        encoding="utf-8",
    )

    # Add bookmark bm2
    bm_dir = defn / "bookmarks"
    bm_meta = json.loads((bm_dir / "bookmarks.json").read_text(encoding="utf-8"))
    bm_meta["items"].append({"name": "bm2", "displayName": "Filtered View"})
    (bm_dir / "bookmarks.json").write_text(json.dumps(bm_meta), encoding="utf-8")
    (bm_dir / "bm2.bookmark.json").write_text(
        json.dumps(
            {
                "displayName": "Filtered View",
                "name": "bm2",
                "options": {"targetVisualNames": ["vis3"]},
                "explorationState": {"activeSection": "page2"},
            }
        ),
        encoding="utf-8",
    )

    return root


class TestDiff:
    def test_diff_detects_added_page(self, report_dir: Path, report_dir_b: Path) -> None:
        result = PowerBIReportAnalyzer.diff(report_dir, report_dir_b)
        assert "Details" in result.pages_added

    def test_diff_detects_modified_visual(self, report_dir: Path, report_dir_b: Path) -> None:
        result = PowerBIReportAnalyzer.diff(report_dir, report_dir_b)
        visual_changes = [
            c for c in result.changes if c.category == "visual" and c.change_type == "modified"
        ]
        assert len(visual_changes) >= 1
        assert any("query" in c.details.get("changed_sections", []) for c in visual_changes)

    def test_diff_detects_added_bookmark(self, report_dir: Path, report_dir_b: Path) -> None:
        result = PowerBIReportAnalyzer.diff(report_dir, report_dir_b)
        bm_added = [
            c for c in result.changes if c.category == "bookmark" and c.change_type == "added"
        ]
        assert len(bm_added) == 1
        assert bm_added[0].details.get("display_name") == "Filtered View"

    def test_diff_total_changes(self, report_dir: Path, report_dir_b: Path) -> None:
        result = PowerBIReportAnalyzer.diff(report_dir, report_dir_b)
        assert result.total_changes > 0
        assert result.command == "diff"
        assert result.report_a == "TestReport.Report"
        assert result.report_b == "TestReportB.Report"

    def test_diff_serializable(self, report_dir: Path, report_dir_b: Path) -> None:
        result = PowerBIReportAnalyzer.diff(report_dir, report_dir_b)
        d = to_dict(result)
        json.dumps(d)  # Must not raise

    def test_diff_no_changes_same_report(self, report_dir: Path) -> None:
        result = PowerBIReportAnalyzer.diff(report_dir, report_dir)
        assert result.total_changes == 0

    def test_diff_page_name_or_id_filter(self, report_dir: Path, report_dir_b: Path) -> None:
        """Test diff with page filtering only shows changes for that page."""
        # Diff for "Overview"
        result1 = PowerBIReportAnalyzer.diff(report_dir, report_dir_b, page_name_or_id="Overview")
        # Should detect the modified visual on Overview, but skip added "Details" page
        # and skip added "bm2" bookmark.
        assert "Details" not in result1.pages_added
        assert not any(c.category == "bookmark" for c in result1.changes)

        visual_changes = [
            c for c in result1.changes if c.category == "visual" and c.change_type == "modified"
        ]
        assert len(visual_changes) == 1
        assert "page1" in visual_changes[0].path

        # Diff for "Details"
        # "Details" is a newly added page.
        result2 = PowerBIReportAnalyzer.diff(report_dir, report_dir_b, page_name_or_id="Details")
        # Should gracefully handle it and not leak changes from Overview
        assert not any(
            c.category == "visual" and c.change_type == "modified" and "Overview" in c.path
            for c in result2.changes
        )

    def test_measure_diff_page_name_or_id_filter(
        self, report_dir: Path, report_dir_b: Path
    ) -> None:
        """Test measure_diff correctly scopes measure changes to the requested page."""
        result = PowerBIReportAnalyzer.measure_diff(
            report_dir, report_dir_b, page_name_or_id="Overview"
        )
        assert len(result.pages) == 1
        page_diff = result.pages[0]
        assert page_diff.page_name == "Overview"
        assert "Sales[Gross Revenue]" in page_diff.measures_added
        assert "Sales[Total Revenue]" in page_diff.measures_removed

        result2 = PowerBIReportAnalyzer.measure_diff(
            report_dir, report_dir_b, page_name_or_id="Details"
        )
        assert len(result2.pages) == 1
        page_diff2 = result2.pages[0]
        assert page_diff2.page_name == "Details"
        assert "Inventory[On Hand]" in page_diff2.measures_added
        assert "Sales[Gross Revenue]" not in page_diff2.measures_added

    def test_cli_diff(self, report_dir: Path, report_dir_b: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["diff", str(report_dir), str(report_dir_b)])
        assert result == 0

    def test_cli_diff_rejects_legacy(self, report_dir: Path, legacy_report_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["diff", str(report_dir), str(legacy_report_dir)])
        assert result == 1


# ------------------------------------------------------------------
# Batch tests
# ------------------------------------------------------------------


@pytest.fixture()
def workspace_dir(tmp_path: Path, report_dir: Path) -> Path:
    """Create a workspace with multiple reports (PBIR + legacy)."""
    import shutil

    ws = tmp_path / "workspace"
    ws.mkdir()

    # Copy the PBIR report
    shutil.copytree(report_dir, ws / "TestReport.Report")

    # Create a second PBIR report
    second = ws / "SecondReport.Report"
    shutil.copytree(report_dir, second)

    # Create a legacy report (no definition/ folder)
    legacy = ws / "Legacy.Report"
    legacy.mkdir()
    (legacy / "report.json").write_text(json.dumps({"id": "legacy"}), encoding="utf-8")

    return ws


class TestBatch:
    def test_batch_discovers_all_reports(self, workspace_dir: Path) -> None:
        reports = PowerBIReportAnalyzer.discover_reports(workspace_dir)
        assert len(reports) == 3

    def test_batch_summary(self, workspace_dir: Path) -> None:
        result = PowerBIReportAnalyzer.batch(workspace_dir, "summary")
        assert result.command == "batch"
        assert result.total_reports == 3
        assert result.pbir_reports == 2
        assert result.legacy_reports == 1
        assert result.succeeded == 2
        assert result.failed == 0

    def test_batch_legacy_skipped(self, workspace_dir: Path) -> None:
        result = PowerBIReportAnalyzer.batch(workspace_dir, "summary")
        legacy = [e for e in result.entries if not e.is_pbir]
        assert len(legacy) == 1
        assert legacy[0].error is not None
        assert "convert" in legacy[0].error.lower()

    def test_batch_deps(self, workspace_dir: Path) -> None:
        result = PowerBIReportAnalyzer.batch(workspace_dir, "deps")
        succeeded = [e for e in result.entries if e.result is not None]
        assert len(succeeded) == 2

    def test_batch_search(self, workspace_dir: Path) -> None:
        result = PowerBIReportAnalyzer.batch(
            workspace_dir, "search", subcommand_args={"table": "Sales"}
        )
        succeeded = [e for e in result.entries if e.result is not None]
        assert len(succeeded) == 2
        # Both should find the Sales table
        for entry in succeeded:
            assert entry.result is not None
            assert entry.result["total_matches"] >= 1

    def test_batch_serializable(self, workspace_dir: Path) -> None:
        result = PowerBIReportAnalyzer.batch(workspace_dir, "summary")
        d = to_dict(result)
        json.dumps(d)

    def test_batch_unknown_subcommand(self, workspace_dir: Path) -> None:
        result = PowerBIReportAnalyzer.batch(workspace_dir, "nonexistent")
        # Legacy reports are skipped, PBIR reports fail with unknown subcommand
        assert result.failed == 2

    def test_cli_batch(self, workspace_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["batch", str(workspace_dir), "summary"])
        assert result == 0

    def test_cli_batch_search(self, workspace_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["batch", str(workspace_dir), "summary"])
        assert result == 0


# ------------------------------------------------------------------
# Format / compact output tests
# ------------------------------------------------------------------


class TestFormat:
    """Tests for ``--format`` and ``--compact`` flags."""

    def test_format_text_summary(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.formatters import format_output

        analyzer = PowerBIReportAnalyzer(report_dir)
        data = to_dict(analyzer.summary())
        text = format_output(data, "text")
        assert "Report:" in text
        assert "Pages:" in text
        assert "Visuals:" in text

    def test_format_markdown_summary(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.formatters import format_output

        analyzer = PowerBIReportAnalyzer(report_dir)
        data = to_dict(analyzer.summary())
        md = format_output(data, "markdown")
        assert md.startswith("# Report Summary:")
        assert "| Type | Count |" in md
        assert "| # | Name |" in md

    def test_format_text_deps(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.formatters import format_output

        analyzer = PowerBIReportAnalyzer(report_dir)
        data = analyzer.analyze()
        text = format_output(data, "text")
        assert "Dependencies:" in text
        assert "Pages analyzed:" in text

    def test_format_markdown_deps(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.formatters import format_output

        analyzer = PowerBIReportAnalyzer(report_dir)
        data = analyzer.analyze()
        md = format_output(data, "markdown")
        assert "# Dependencies:" in md
        assert "| Visual | Type |" in md

    def test_format_text_search(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.formatters import format_output

        analyzer = PowerBIReportAnalyzer(report_dir)
        data = to_dict(analyzer.search(table="Sales"))
        text = format_output(data, "text")
        assert "Search:" in text

    def test_format_text_filters(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.formatters import format_output

        analyzer = PowerBIReportAnalyzer(report_dir)
        data = to_dict(analyzer.filters())
        text = format_output(data, "text")
        assert "Filters:" in text

    def test_format_text_bookmarks(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.formatters import format_output

        analyzer = PowerBIReportAnalyzer(report_dir)
        data = to_dict(analyzer.bookmarks())
        text = format_output(data, "text")
        assert "Bookmarks:" in text

    def test_format_text_layout(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.formatters import format_output

        analyzer = PowerBIReportAnalyzer(report_dir)
        data = to_dict(analyzer.layout())
        text = format_output(data, "text")
        assert "Overview" in text
        assert "cardVisual" in text

    def test_format_text_page(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.formatters import format_output

        analyzer = PowerBIReportAnalyzer(report_dir)
        detail = analyzer.page_detail("Overview")
        data = to_dict(detail)
        data["command"] = "page"
        text = format_output(data, "text")
        assert "Overview" in text

    def test_compact_json(self, report_dir: Path) -> None:
        """--compact produces single-line JSON without indentation."""
        analyzer = PowerBIReportAnalyzer(report_dir)
        data = to_dict(analyzer.summary())
        compact = json.dumps(data, indent=None, ensure_ascii=False)
        pretty = json.dumps(data, indent=2, ensure_ascii=False)
        assert "\n" not in compact
        assert "\n" in pretty
        assert json.loads(compact) == json.loads(pretty)

    def test_cli_format_text(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["--format", "text", "summary", str(report_dir)])
        assert result == 0

    def test_cli_compact(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["--compact", "summary", str(report_dir)])
        assert result == 0

    def test_cli_format_markdown(self, report_dir: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["--format", "markdown", "deps", str(report_dir)])
        assert result == 0

    def test_format_text_diff(self, report_dir: Path, report_dir_b: Path) -> None:
        from pbi_dependency_analyzer.formatters import format_output

        result = PowerBIReportAnalyzer.diff(report_dir, report_dir_b)
        data = to_dict(result)
        text = format_output(data, "text")
        assert "Diff:" in text

    def test_format_text_batch(self, workspace_dir: Path) -> None:
        from pbi_dependency_analyzer.formatters import format_output

        result = PowerBIReportAnalyzer.batch(workspace_dir, "summary")
        data = to_dict(result)
        text = format_output(data, "text")
        assert "Batch" in text
        assert "3 reports" in text


# ------------------------------------------------------------------
# queryState section coverage tests (Category, Series, Y, etc.)
# ------------------------------------------------------------------


@pytest.fixture()
def chart_report_dir(tmp_path: Path) -> Path:
    """Create a report with visuals using non-standard queryState sections.

    Contains a ribbonChart (Category/Series/Y) and a scatterChart
    (X/Y/Size/Details) to test that the parser handles all section names.
    """
    root = tmp_path / "ChartReport.Report"
    defn = root / "definition"
    pages = defn / "pages"
    page1 = pages / "page1"
    vis_ribbon = page1 / "visuals" / "ribbon1"
    vis_scatter = page1 / "visuals" / "scatter1"
    bm_dir = defn / "bookmarks"

    for d in [vis_ribbon, vis_scatter, bm_dir]:
        d.mkdir(parents=True)

    (root / "definition.pbir").write_text(
        json.dumps(
            {
                "version": "4.0",
                "datasetReference": {"byPath": {"path": "../ChartModel.SemanticModel"}},
            }
        ),
        encoding="utf-8",
    )
    (defn / "report.json").write_text(
        json.dumps({"filterConfig": {"filters": []}}),
        encoding="utf-8",
    )
    (pages / "pages.json").write_text(
        json.dumps({"pageOrder": ["page1"]}),
        encoding="utf-8",
    )
    (page1 / "page.json").write_text(
        json.dumps({"displayName": "Charts", "width": 1280, "height": 720}),
        encoding="utf-8",
    )
    (bm_dir / "bookmarks.json").write_text(json.dumps({"items": []}), encoding="utf-8")

    # ribbonChart — uses Category / Series / Y
    (vis_ribbon / "visual.json").write_text(
        json.dumps(
            {
                "name": "ribbon1",
                "position": {"x": 0, "y": 0, "width": 600, "height": 400, "z": 0},
                "visual": {
                    "visualType": "ribbonChart",
                    "query": {
                        "queryState": {
                            "Category": {
                                "projections": [
                                    {
                                        "field": {
                                            "Column": {
                                                "Expression": {"SourceRef": {"Entity": "Date"}},
                                                "Property": "Calendar Year",
                                            }
                                        },
                                        "queryRef": "Date.Calendar Year",
                                    }
                                ]
                            },
                            "Series": {
                                "projections": [
                                    {
                                        "field": {
                                            "Column": {
                                                "Expression": {"SourceRef": {"Entity": "Plant"}},
                                                "Property": "Region",
                                            }
                                        },
                                        "queryRef": "Plant.Region",
                                    }
                                ]
                            },
                            "Y": {
                                "projections": [
                                    {
                                        "field": {
                                            "Measure": {
                                                "Expression": {"SourceRef": {"Entity": "Safety"}},
                                                "Property": "Injury Rate",
                                            }
                                        },
                                        "queryRef": "Safety.Injury Rate",
                                    }
                                ]
                            },
                        }
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    # scatterChart — uses X / Y / Size / Details
    (vis_scatter / "visual.json").write_text(
        json.dumps(
            {
                "name": "scatter1",
                "position": {"x": 620, "y": 0, "width": 600, "height": 400, "z": 1},
                "visual": {
                    "visualType": "scatterChart",
                    "query": {
                        "queryState": {
                            "X": {
                                "projections": [
                                    {
                                        "field": {
                                            "Measure": {
                                                "Expression": {"SourceRef": {"Entity": "Metrics"}},
                                                "Property": "Cost",
                                            }
                                        }
                                    }
                                ]
                            },
                            "Y": {
                                "projections": [
                                    {
                                        "field": {
                                            "Measure": {
                                                "Expression": {"SourceRef": {"Entity": "Metrics"}},
                                                "Property": "Revenue",
                                            }
                                        }
                                    }
                                ]
                            },
                            "Size": {
                                "projections": [
                                    {
                                        "field": {
                                            "Measure": {
                                                "Expression": {"SourceRef": {"Entity": "Metrics"}},
                                                "Property": "Volume",
                                            }
                                        }
                                    }
                                ]
                            },
                            "Details": {
                                "projections": [
                                    {
                                        "field": {
                                            "Column": {
                                                "Expression": {"SourceRef": {"Entity": "Product"}},
                                                "Property": "Name",
                                            }
                                        }
                                    }
                                ]
                            },
                        }
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    return root


class TestQueryStateSections:
    """Verify deps extraction for visuals that use Category/Series/Y, X/Size/Details, etc."""

    def test_ribbon_chart_deps(self, chart_report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(chart_report_dir)
        result = a.analyze()
        assert result["pages_with_dependencies"] == 1
        page = result["pages"][0]
        ribbon = next(v for v in page["visuals"] if v["visual_type"] == "ribbonChart")
        deps = ribbon["dependencies"]
        tables = {d["table"] for d in deps}
        assert "Date" in tables
        assert "Plant" in tables
        assert "Safety" in tables

    def test_ribbon_chart_usage_types(self, chart_report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(chart_report_dir)
        result = a.analyze()
        page = result["pages"][0]
        ribbon = next(v for v in page["visuals"] if v["visual_type"] == "ribbonChart")
        deps = ribbon["dependencies"]
        usages = {d["usage"] for d in deps}
        assert "category" in usages
        assert "series" in usages
        assert "values" in usages  # Y maps to "values"

    def test_scatter_chart_deps(self, chart_report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(chart_report_dir)
        result = a.analyze()
        page = result["pages"][0]
        scatter = next(v for v in page["visuals"] if v["visual_type"] == "scatterChart")
        deps = scatter["dependencies"]
        names = {d["name"] for d in deps}
        assert "Cost" in names
        assert "Revenue" in names
        assert "Volume" in names
        assert "Name" in names

    def test_scatter_chart_usage_types(self, chart_report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(chart_report_dir)
        result = a.analyze()
        page = result["pages"][0]
        scatter = next(v for v in page["visuals"] if v["visual_type"] == "scatterChart")
        deps = scatter["dependencies"]
        usages = {d["usage"] for d in deps}
        assert "category" in usages  # X maps to "category"
        assert "values" in usages  # Y maps to "values"
        assert "size" in usages
        assert "details" in usages

    def test_search_finds_ribbon_measure(self, chart_report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(chart_report_dir)
        r = a.search(measure="Injury Rate")
        assert r.total_matches == 1
        assert r.results[0].visual_type == "ribbonChart"

    def test_page_detail_includes_chart_deps(self, chart_report_dir: Path) -> None:
        a = PowerBIReportAnalyzer(chart_report_dir)
        p = a.page_detail("Charts")
        assert p is not None
        ribbon = next(v for v in p.visuals if v.visual_type == "ribbonChart")
        assert any(d.name == "Injury Rate" for d in ribbon.dependencies)
        assert any(d.name == "Calendar Year" for d in ribbon.dependencies)


# ------------------------------------------------------------------
# --exclude-hidden tests
# ------------------------------------------------------------------


@pytest.fixture()
def report_with_hidden(tmp_path: Path) -> Path:
    """Create a report with 2 visible pages and 1 hidden page.

    - page1 "Overview" (visible) — cardVisual with Sales.Total Revenue
    - page2 "Details" (visible) — slicer with Date.Month
    - page3 "Hidden Admin" (hidden, visibility="HiddenInViewMode") — cardVisual with Admin.Users
    """
    root = tmp_path / "HiddenTest.Report"
    defn = root / "definition"
    pages = defn / "pages"
    bm_dir = defn / "bookmarks"

    for pid, pname, hidden, vis_id, vis_type, entity, prop, dep_type in [
        ("page1", "Overview", False, "vis1", "cardVisual", "Sales", "Total Revenue", "Measure"),
        ("page2", "Details", False, "vis2", "slicer", "Date", "Month", "Column"),
        ("page3", "Hidden Admin", True, "vis3", "cardVisual", "Admin", "Users", "Measure"),
    ]:
        vis_dir = pages / pid / "visuals" / vis_id
        vis_dir.mkdir(parents=True)
        page_data = {"displayName": pname, "width": 1280, "height": 720}
        if hidden:
            page_data["visibility"] = "HiddenInViewMode"
        (pages / pid / "page.json").write_text(json.dumps(page_data), encoding="utf-8")
        (vis_dir / "visual.json").write_text(
            json.dumps(
                {
                    "name": vis_id,
                    "position": {"x": 0, "y": 0, "width": 200, "height": 100, "z": 0},
                    "visual": {
                        "visualType": vis_type,
                        "query": {
                            "queryState": {
                                "Values": {
                                    "projections": [
                                        {
                                            "field": {
                                                dep_type: {
                                                    "Expression": {"SourceRef": {"Entity": entity}},
                                                    "Property": prop,
                                                }
                                            }
                                        }
                                    ]
                                }
                            }
                        },
                    },
                }
            ),
            encoding="utf-8",
        )

    bm_dir.mkdir(parents=True)
    (root / "definition.pbir").write_text(
        json.dumps(
            {
                "version": "4.0",
                "datasetReference": {"byPath": {"path": "../HiddenModel.SemanticModel"}},
            }
        ),
        encoding="utf-8",
    )
    (defn / "report.json").write_text(
        json.dumps({"filterConfig": {"filters": []}}), encoding="utf-8"
    )
    (pages / "pages.json").write_text(
        json.dumps({"pageOrder": ["page1", "page2", "page3"]}), encoding="utf-8"
    )
    (bm_dir / "bookmarks.json").write_text(json.dumps({"items": []}), encoding="utf-8")

    return root


class TestExcludeHidden:
    """Verify --exclude-hidden filters hidden pages across all subcommands."""

    # -- deps --

    def test_deps_include_hidden_by_default(self, report_with_hidden: Path) -> None:
        a = PowerBIReportAnalyzer(report_with_hidden)
        result = a.analyze()
        assert result["total_pages_analyzed"] == 3
        page_names = [p["page_name"] for p in result["pages"]]
        assert "Hidden Admin" in page_names

    def test_deps_exclude_hidden(self, report_with_hidden: Path) -> None:
        a = PowerBIReportAnalyzer(report_with_hidden, exclude_hidden=True)
        result = a.analyze()
        assert result["total_pages_analyzed"] == 2
        page_names = [p["page_name"] for p in result["pages"]]
        assert "Hidden Admin" not in page_names
        assert "Overview" in page_names

    # -- summary --

    def test_summary_include_hidden_by_default(self, report_with_hidden: Path) -> None:
        a = PowerBIReportAnalyzer(report_with_hidden)
        s = a.summary()
        assert s.page_count == 3
        hidden_pages = [p for p in s.pages if p.hidden]
        assert len(hidden_pages) == 1

    def test_summary_exclude_hidden(self, report_with_hidden: Path) -> None:
        a = PowerBIReportAnalyzer(report_with_hidden, exclude_hidden=True)
        s = a.summary()
        assert s.page_count == 2
        hidden_pages = [p for p in s.pages if p.hidden]
        assert len(hidden_pages) == 0

    # -- search --

    def test_search_include_hidden_by_default(self, report_with_hidden: Path) -> None:
        a = PowerBIReportAnalyzer(report_with_hidden)
        r = a.search(table="Admin")
        assert r.total_matches == 1

    def test_search_exclude_hidden(self, report_with_hidden: Path) -> None:
        a = PowerBIReportAnalyzer(report_with_hidden, exclude_hidden=True)
        r = a.search(table="Admin")
        assert r.total_matches == 0

    # -- filters --

    def test_filters_exclude_hidden(self, report_with_hidden: Path) -> None:
        a = PowerBIReportAnalyzer(report_with_hidden, exclude_hidden=True)
        f = a.filters()
        # Should not contain any page/visual filters from hidden page
        for pf in f.page_filters:
            assert pf.page_id != "page3"
        for vf in f.visual_filters:
            assert vf.page_id != "page3"

    # -- layout --

    def test_layout_include_hidden_by_default(self, report_with_hidden: Path) -> None:
        a = PowerBIReportAnalyzer(report_with_hidden)
        lay = a.layout()
        assert len(lay.pages) == 3

    def test_layout_exclude_hidden(self, report_with_hidden: Path) -> None:
        a = PowerBIReportAnalyzer(report_with_hidden, exclude_hidden=True)
        lay = a.layout()
        assert len(lay.pages) == 2
        page_names = [p.page_name for p in lay.pages]
        assert "Hidden Admin" not in page_names

    # -- CLI --

    def test_cli_exclude_hidden_deps(self, report_with_hidden: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["--exclude-hidden", "deps", str(report_with_hidden)])
        assert result == 0

    def test_cli_exclude_hidden_summary(self, report_with_hidden: Path) -> None:
        from pbi_dependency_analyzer.cli import main

        result = main(["--exclude-hidden", "summary", str(report_with_hidden)])
        assert result == 0
