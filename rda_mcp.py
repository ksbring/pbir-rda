"""MCP server for the Power BI Report Dependency Analyzer.

Exposes the full RDA toolkit as MCP tools so LLM agents can analyze
Power BI PBIR reports without touching the filesystem directly.

Run via:  uv run rda_mcp.py            (stdio transport — default)
Test:     uv run fastmcp dev rda_mcp.py (interactive inspector)
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

from fastmcp import FastMCP

from pbi_dependency_analyzer.analyzer import PowerBIReportAnalyzer
from pbi_dependency_analyzer.formatters import format_output
from pbi_dependency_analyzer.models import to_dict
from pbi_dependency_analyzer.reader import ReportReader

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------
# Server
# ------------------------------------------------------------------

mcp = FastMCP(
    "rda",
    instructions=(
        "Power BI Report Dependency Analyzer (RDA). "
        "Use these tools to analyze PBIR-format Power BI reports and TMDL "
        "semantic models: extract dependencies, summaries, filters, bookmarks, "
        "layout, diffs, and cross-model impact analysis. "
        "All report_path arguments must point to a *.Report folder that "
        "contains a definition/ subdirectory (PBIR format). "
        "All model_path arguments must point to a *.SemanticModel folder. "
        "Use 'rda_discover' first to find available reports in a directory. "
        "Prefer 'format=markdown' for human-readable output; use 'format=json' "
        "when you need structured data for further processing."
    ),
)


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------


def _resolve_path(raw: str) -> Path:
    """Expand ~ and resolve a path string to an absolute Path."""
    return Path(raw).expanduser().resolve()


def _validate_report(report_path: Path) -> str | None:
    """Return an error string if *report_path* is not a valid PBIR report, else None."""
    if not report_path.exists():
        return f"Report path not found: {report_path}"
    if not report_path.is_dir():
        return f"Report path is not a directory: {report_path}"
    if not ReportReader(report_path).is_pbir:
        return (
            f"'{report_path.name}' is not a PBIR report (no definition/ folder). "
            "Convert to PBIR format in Power BI Desktop first."
        )
    return None


def _format_result(data: dict, fmt: str = "json") -> str:
    """Serialize *data* to JSON or text/markdown via the formatter."""
    if fmt in ("text", "markdown"):
        return format_output(data, fmt)
    return json.dumps(data, indent=2, ensure_ascii=False)


# ------------------------------------------------------------------
# Tools
# ------------------------------------------------------------------


@mcp.tool(
    description=(
        "Discover all *.Report folders under a root directory. "
        "Returns a list of absolute paths, flagging which ones are PBIR vs legacy. "
        "Use this first to find report paths before calling other tools."
    ),
    tags={"discovery", "reports"},
)
def rda_discover(root: str) -> str:
    """Find all Power BI report folders under *root*.

    Args:
        root: Directory to scan recursively for *.Report folders.
    """
    root_path = _resolve_path(root)
    if not root_path.exists():
        return f"Error: root path not found: {root_path}"

    reports = PowerBIReportAnalyzer.discover_reports(root_path)
    if not reports:
        return f"No *.Report folders found under {root_path}"

    lines: list[str] = [f"Found {len(reports)} report(s) under {root_path}:\n"]
    for rp in reports:
        reader = ReportReader(rp)
        fmt_tag = "PBIR" if reader.is_pbir else "LEGACY"
        lines.append(f"  [{fmt_tag}] {rp}")
    return "\n".join(lines)


def _summarize_deps(result: dict, group_by: str) -> dict:
    """Summarize the deps result based on the requested grouping."""
    if group_by == "visual" or "pages" not in result:
        return result

    if group_by == "page":
        summarized_pages = []
        for p in result["pages"]:
            deps = set()
            for v in p.get("visuals", []):
                for d in v.get("dependencies", []):
                    deps.add((d["table"], d["name"], d["type"]))

            sorted_deps = sorted(
                [{"table": t, "name": n, "type": ty} for t, n, ty in deps],
                key=lambda x: (x["table"], x["name"]),
            )

            summarized_pages.append(
                {
                    "page_id": p.get("page_id"),
                    "page_name": p.get("page_name"),
                    "dependencies": sorted_deps,
                }
            )

        result["pages"] = summarized_pages
        return result

    elif group_by == "report":
        deps = set()
        for p in result["pages"]:
            for v in p.get("visuals", []):
                for d in v.get("dependencies", []):
                    deps.add((d["table"], d["name"], d["type"]))

        sorted_deps = sorted(
            [{"table": t, "name": n, "type": ty} for t, n, ty in deps],
            key=lambda x: (x["table"], x["name"]),
        )

        result.pop("pages", None)
        result.pop("total_pages_analyzed", None)
        result.pop("pages_with_dependencies", None)
        result["dependencies"] = sorted_deps
        return result

    return result


@mcp.tool(
    description=(
        "Extract per-visual measure and column dependencies from a PBIR report. "
        "Returns every table/measure/column binding grouped by page and visual. "
        "Use this for impact analysis or lineage tracing."
    ),
    tags={"analysis", "dependencies"},
)
def rda_deps(
    report_path: str,
    group_by: str = "visual",
    format: str = "markdown",
    exclude_hidden: bool = False,
) -> str:
    """Extract visual dependencies from a PBIR report.

    Args:
        report_path: Absolute path to a *.Report folder.
        group_by: Output grouping level: 'visual' (default detailed), 'page' (summarized), or 'report' (flat list).
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
        exclude_hidden: Exclude hidden pages from results.
    """
    rp = _resolve_path(report_path)
    err = _validate_report(rp)
    if err:
        return f"Error: {err}"

    try:
        analyzer = PowerBIReportAnalyzer(rp, exclude_hidden=exclude_hidden)
        result = analyzer.analyze()
        result.setdefault("command", "deps")
        result = _summarize_deps(result, group_by)
        return _format_result(result, format)
    except Exception as exc:
        logger.exception("deps failed for %s", rp)
        return f"Error analyzing {rp}: {exc}"


@mcp.tool(
    description=(
        "High-level report overview: page list, visual type distribution, "
        "bookmark count, semantic model reference, and theme. "
        "Good first tool to call to understand a report's structure."
    ),
    tags={"analysis", "summary"},
)
def rda_summary(
    report_path: str,
    format: str = "markdown",
    exclude_hidden: bool = False,
) -> str:
    """Return a high-level summary of a PBIR report.

    Args:
        report_path: Absolute path to a *.Report folder.
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
        exclude_hidden: Exclude hidden pages from the summary.
    """
    rp = _resolve_path(report_path)
    err = _validate_report(rp)
    if err:
        return f"Error: {err}"

    try:
        analyzer = PowerBIReportAnalyzer(rp, exclude_hidden=exclude_hidden)
        result = to_dict(analyzer.summary())
        return _format_result(result, format)
    except Exception as exc:
        logger.exception("summary failed for %s", rp)
        return f"Error analyzing {rp}: {exc}"


@mcp.tool(
    description=(
        "Search visuals by table name, measure name, column name, or visual type. "
        "Returns matching visuals with page context. At least one filter is required."
    ),
    tags={"analysis", "search"},
)
def rda_search(
    report_path: str,
    table: Optional[str] = None,
    measure: Optional[str] = None,
    column: Optional[str] = None,
    visual_type: Optional[str] = None,
    format: str = "markdown",
    exclude_hidden: bool = False,
) -> str:
    """Search visuals by table/measure/column or visual type.

    Args:
        report_path: Absolute path to a *.Report folder.
        table: Filter by table/entity name (case-insensitive).
        measure: Filter by measure name (case-insensitive).
        column: Filter by column name (case-insensitive).
        visual_type: Filter by visual type (e.g. 'slicer', 'cardVisual').
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
        exclude_hidden: Exclude hidden pages from results.
    """
    if not any([table, measure, column, visual_type]):
        return "Error: at least one of table, measure, column, or visual_type is required."

    rp = _resolve_path(report_path)
    err = _validate_report(rp)
    if err:
        return f"Error: {err}"

    try:
        analyzer = PowerBIReportAnalyzer(rp, exclude_hidden=exclude_hidden)
        result = to_dict(
            analyzer.search(table=table, measure=measure, column=column, visual_type=visual_type)
        )
        return _format_result(result, format)
    except Exception as exc:
        logger.exception("search failed for %s", rp)
        return f"Error searching {rp}: {exc}"


@mcp.tool(
    description=(
        "Full detail for a single page: all visuals with types, positions, "
        "dependencies, and page-level filters. Accepts page name (case-insensitive) "
        "or page folder ID."
    ),
    tags={"analysis", "page"},
)
def rda_page_detail(
    report_path: str,
    page: str,
    format: str = "markdown",
    exclude_hidden: bool = False,
) -> str:
    """Return full detail for one page of a PBIR report.

    Args:
        report_path: Absolute path to a *.Report folder.
        page: Page display name (case-insensitive) or page folder ID.
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
        exclude_hidden: Exclude hidden pages.
    """
    rp = _resolve_path(report_path)
    err = _validate_report(rp)
    if err:
        return f"Error: {err}"

    try:
        analyzer = PowerBIReportAnalyzer(rp, exclude_hidden=exclude_hidden)
        detail = analyzer.page_detail(page)
        if detail is None:
            return f"Page not found: '{page}'. Use rda_summary to list available pages."
        result = to_dict(detail)
        result.setdefault("command", "page")
        return _format_result(result, format)
    except Exception as exc:
        logger.exception("page_detail failed for %s", rp)
        return f"Error analyzing page '{page}' in {rp}: {exc}"


@mcp.tool(
    description=(
        "Extract all filters at report, page, and visual level with entity/property/type info."
    ),
    tags={"analysis", "filters"},
)
def rda_filters(
    report_path: str,
    format: str = "markdown",
    exclude_hidden: bool = False,
) -> str:
    """Extract report/page/visual filters from a PBIR report.

    Args:
        report_path: Absolute path to a *.Report folder.
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
        exclude_hidden: Exclude hidden pages from results.
    """
    rp = _resolve_path(report_path)
    err = _validate_report(rp)
    if err:
        return f"Error: {err}"

    try:
        analyzer = PowerBIReportAnalyzer(rp, exclude_hidden=exclude_hidden)
        result = to_dict(analyzer.filters())
        return _format_result(result, format)
    except Exception as exc:
        logger.exception("filters failed for %s", rp)
        return f"Error extracting filters from {rp}: {exc}"


@mcp.tool(
    description=("Bookmark tree with groups, children, target visuals, and active sections."),
    tags={"analysis", "bookmarks"},
)
def rda_bookmarks(
    report_path: str,
    format: str = "markdown",
    exclude_hidden: bool = False,
) -> str:
    """Return the bookmark tree with targets and filter overrides.

    Args:
        report_path: Absolute path to a *.Report folder.
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
        exclude_hidden: Exclude hidden pages.
    """
    rp = _resolve_path(report_path)
    err = _validate_report(rp)
    if err:
        return f"Error: {err}"

    try:
        analyzer = PowerBIReportAnalyzer(rp, exclude_hidden=exclude_hidden)
        result = to_dict(analyzer.bookmarks())
        return _format_result(result, format)
    except Exception as exc:
        logger.exception("bookmarks failed for %s", rp)
        return f"Error extracting bookmarks from {rp}: {exc}"


@mcp.tool(
    description=(
        "Visual positions (x/y/width/height/z) per page. "
        "Optionally filter to a single page by name or ID."
    ),
    tags={"analysis", "layout"},
)
def rda_layout(
    report_path: str,
    page_name_or_id: Optional[str] = None,
    format: str = "markdown",
    exclude_hidden: bool = False,
) -> str:
    """Return visual positions/sizes per page.

    Args:
        report_path: Absolute path to a *.Report folder.
        page_name_or_id: Optional page name or ID to filter to.
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
        exclude_hidden: Exclude hidden pages.
    """
    rp = _resolve_path(report_path)
    err = _validate_report(rp)
    if err:
        return f"Error: {err}"

    try:
        analyzer = PowerBIReportAnalyzer(rp, exclude_hidden=exclude_hidden)
        result = to_dict(analyzer.layout(page_name_or_id=page_name_or_id))
        return _format_result(result, format)
    except Exception as exc:
        logger.exception("layout failed for %s", rp)
        return f"Error extracting layout from {rp}: {exc}"


@mcp.tool(
    description=(
        "Run a subcommand (deps, summary, search, filters, bookmarks, layout) "
        "across all *.Report folders under a root directory. "
        "Great for workspace-wide analysis."
    ),
    tags={"analysis", "batch"},
)
def rda_batch(
    root: str,
    subcommand_name: str,
    subcommand_args: Optional[dict] = None,
    format: str = "markdown",
    exclude_hidden: bool = False,
) -> str:
    """Run a batch operation across all reports under a root directory.

    Args:
        root: Root directory to scan for *.Report folders.
        subcommand_name: One of: deps, summary, search, filters, bookmarks, layout.
        subcommand_args: Optional dict of extra args (e.g. {"table": "Losses"} for search, {"group_by": "report"} for deps).
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
        exclude_hidden: Exclude hidden pages from results.
    """
    root_path = _resolve_path(root)
    if not root_path.exists():
        return f"Error: root path not found: {root_path}"

    valid_subs = {"deps", "summary", "search", "filters", "bookmarks", "layout"}
    if subcommand_name not in valid_subs:
        return f"Error: subcommand must be one of {sorted(valid_subs)}, got '{subcommand_name}'."

    args_to_use = subcommand_args or {}
    if subcommand_name == "deps" and "group_by" not in args_to_use:
        args_to_use["group_by"] = "report"

    analyzer_args = {k: v for k, v in args_to_use.items() if k != "group_by"}

    try:
        result = PowerBIReportAnalyzer.batch(
            root_path,
            subcommand_name,
            subcommand_args=analyzer_args,
            exclude_hidden=exclude_hidden,
        )
        data = to_dict(result)

        if subcommand_name == "deps":
            group_by = args_to_use.get("group_by", "report")
            for entry in data.get("successes", []):
                if "result" in entry:
                    entry["result"] = _summarize_deps(entry["result"], group_by)

        return _format_result(data, format)
    except Exception as exc:
        logger.exception("batch failed for %s", root_path)
        return f"Error during batch analysis: {exc}"


@mcp.tool(
    description=(
        "Smart semantic diff between two TMDL models. Normalizes files to ignore "
        "block re-ordering and environment-specific UUIDs before diffing. "
        "Returns a Change Summary table (by element type) and a Changes by File breakdown "
        "so an agent can identify which files are worth drilling into. "
        "For large diffs, use element_type or file_filter to narrow the scope before "
        "requesting the raw diff — e.g. element_type='measure' to see only measure changes, "
        "or file_filter='Sustainability' to focus on a specific table file. "
        "IMPORTANT: pass PROD as model_a and DEV as model_b to see deployment changes."
    ),
    tags={"analysis", "diff", "smart", "semantic-model"},
)
def rda_model_diff(
    model_a: str,
    model_b: str,
    format: str = "markdown",
    element_type: Optional[str] = None,
    file_filter: Optional[str] = None,
) -> str:
    """Smart diff that adapts output based on the volume of changes.

    Args:
        model_a: Path to the first *.SemanticModel folder (e.g. prod version).
        model_b: Path to the second *.SemanticModel folder (e.g. dev version).
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
        element_type: Restrict output to one element type only — e.g. 'measure',
            'column', 'partition', 'relationship', 'expression', 'tablePermission'.
            Use after reviewing the Change Summary to drill into a specific category.
        file_filter: Restrict output to TMDL files whose path contains this string —
            e.g. 'Sustainability', 'roles/', 'expressions'. Case-insensitive substring match.
            Use after reviewing Changes by File to focus on a specific table or folder.
    """
    path_a = _resolve_path(model_a)
    path_b = _resolve_path(model_b)

    try:
        data = PowerBIReportAnalyzer.model_diff(
            path_a, path_b, element_type=element_type, file_filter=file_filter
        )
        data["command"] = "model-diff"
        return _format_result(data, format)
    except Exception as exc:
        logger.exception("model_diff failed")
        return f"Error during model diff: {exc}"


@mcp.tool(
    description=(
        "Dynamic diff for dev vs prod reports. Automatically adjusts output verbosity "
        "based on the size of the changes. Returns full structural diff for small changes, "
        "measure-level diffs grouped by page for medium changes, and a high-level summary "
        "for massive changes. Always prefer this over rda_diff or rda_measure_diff. "
        "IMPORTANT: pass PROD as report_a and DEV as report_b to see deployment changes."
    ),
    tags={"analysis", "diff", "smart"},
)
def rda_report_diff(
    report_a: str,
    report_b: str,
    page_name_or_id: Optional[str] = None,
    format: str = "markdown",
    exclude_hidden: bool = False,
) -> str:
    """Smart diff that adapts output based on the volume of changes.

    Args:
        report_a: Path to the first *.Report folder (e.g. prod version).
        report_b: Path to the second *.Report folder (e.g. dev version).
        page_name_or_id: Optional page to filter the diff down to.
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
        exclude_hidden: Exclude hidden pages from comparison.
    """
    path_a = _resolve_path(report_a)
    path_b = _resolve_path(report_b)

    for label, p in [("report_a", path_a), ("report_b", path_b)]:
        err = _validate_report(p)
        if err:
            return f"Error ({label}): {err}"

    try:
        # First get the structural diff to understand the scale
        structural_result = PowerBIReportAnalyzer.diff(
            path_a, path_b, page_name_or_id=page_name_or_id
        )
        total_changes = structural_result.total_changes

        # Threshold 1: Small Diff
        if total_changes <= 20:
            data = to_dict(structural_result)
            return _format_result(data, format)

        # Needs measure diff for Medium/Large
        measure_result = PowerBIReportAnalyzer.measure_diff(
            path_a, path_b, exclude_hidden=exclude_hidden, page_name_or_id=page_name_or_id
        )
        total_measure_changes = measure_result.measures_added + measure_result.measures_removed

        # Threshold 3: Large Diff
        if total_changes > 100 or total_measure_changes > 50:
            data = {
                "command": "report-diff-large",
                "report_a": str(path_a.name),
                "report_b": str(path_b.name),
                "total_changes": total_changes,
                "pages_added": structural_result.pages_added,
                "pages_removed": structural_result.pages_removed,
                "pages_modified": structural_result.pages_modified,
            }
            return _format_result(data, format)

        # Threshold 2: Medium Diff
        data = to_dict(measure_result)
        data["command"] = "report-diff-medium"
        data["pages_added"] = structural_result.pages_added
        data["pages_removed"] = structural_result.pages_removed
        data["pages_modified"] = structural_result.pages_modified
        return _format_result(data, format)

    except Exception as exc:
        logger.exception("report_diff failed")
        return f"Error during report diff: {exc}"


def rda_diff(
    report_a: str,
    report_b: str,
    page_name_or_id: Optional[str] = None,
    format: str = "markdown",
) -> str:
    """Compute structural diff between two PBIR reports.

    Args:
        report_a: Path to the first *.Report folder (e.g. dev version).
        report_b: Path to the second *.Report folder (e.g. prod version).
        page_name_or_id: Optional page to filter the diff down to.
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
    """
    path_a = _resolve_path(report_a)
    path_b = _resolve_path(report_b)

    for label, p in [("report_a", path_a), ("report_b", path_b)]:
        err = _validate_report(p)
        if err:
            return f"Error ({label}): {err}"

    try:
        result = PowerBIReportAnalyzer.diff(path_a, path_b, page_name_or_id=page_name_or_id)
        data = to_dict(result)
        return _format_result(data, format)
    except Exception as exc:
        logger.exception("diff failed")
        return f"Error during diff: {exc}"


def rda_measure_diff(
    report_a: str,
    report_b: str,
    page_name_or_id: Optional[str] = None,
    format: str = "markdown",
    exclude_hidden: bool = False,
) -> str:
    """Compare measure usage between two PBIR report versions.

    Args:
        report_a: Path to the first *.Report folder (e.g. dev version).
        report_b: Path to the second *.Report folder (e.g. prod version).
        page_name_or_id: Optional page to filter the diff down to.
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
        exclude_hidden: Exclude hidden pages from comparison.
    """
    path_a = _resolve_path(report_a)
    path_b = _resolve_path(report_b)

    for label, p in [("report_a", path_a), ("report_b", path_b)]:
        err = _validate_report(p)
        if err:
            return f"Error ({label}): {err}"

    try:
        result = PowerBIReportAnalyzer.measure_diff(
            path_a, path_b, exclude_hidden=exclude_hidden, page_name_or_id=page_name_or_id
        )
        data = to_dict(result)
        data.setdefault("command", "measure-diff")
        return _format_result(data, format)
    except Exception as exc:
        logger.exception("measure_diff failed")
        return f"Error during measure diff: {exc}"


@mcp.tool(
    description=(
        "Cross-reference a TMDL semantic model's measures against one or more "
        "PBIR reports. Identifies dead measures (defined but unused), used "
        "measures (with per-report/page/visual locations), shared measures "
        "(referenced by 2+ reports), and orphaned references (report uses a "
        "measure not in the model). "
        "Use this for impact analysis, cleanup of unused measures, validation "
        "after model changes, and understanding measure lineage across reports."
    ),
    tags={"analysis", "impact", "measures", "semantic-model"},
)
def rda_impact(
    model_path: str,
    report_paths: Optional[list[str]] = None,
    root: Optional[str] = None,
    measure_name: Optional[str] = None,
    format: str = "markdown",
    exclude_hidden: bool = False,
) -> str:
    """Cross-reference semantic model measures against PBIR reports.

    Args:
        model_path: Absolute path to the *.SemanticModel folder.
        report_paths: Optional list of *.Report folder paths. If omitted,
            discovers linked reports automatically.
        root: Root directory to search for linked reports (default: parent
            of model_path).
        measure_name: Restrict to a single Table[Measure] qualified name.
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
        exclude_hidden: Exclude hidden report pages from scan.
    """
    mp = _resolve_path(model_path)
    if not mp.exists():
        return f"Error: semantic model path not found: {mp}"
    if not mp.is_dir():
        return f"Error: semantic model path is not a directory: {mp}"
    tables_dir = mp / "definition" / "tables"
    if not tables_dir.exists():
        return (
            f"Error: '{mp.name}' does not appear to be a TMDL semantic model "
            f"(no definition/tables/ directory found)."
        )

    resolved_reports = None
    if report_paths:
        resolved_reports = []
        for rp_str in report_paths:
            rp = _resolve_path(rp_str)
            err = _validate_report(rp)
            if err:
                return f"Error (report): {err}"
            resolved_reports.append(rp)

    resolved_root = root if root is None else str(_resolve_path(root))

    try:
        result = PowerBIReportAnalyzer.impact(
            mp,
            report_paths=resolved_reports,
            root=resolved_root,
            measure_name=measure_name,
            exclude_hidden=exclude_hidden,
        )
        data = to_dict(result)
        data.setdefault("command", "impact")
        return _format_result(data, format)
    except Exception as exc:
        logger.exception("impact failed for %s", mp)
        return f"Error during impact analysis: {exc}"


@mcp.tool(
    description=(
        "List all measures defined in a TMDL semantic model. Returns measure "
        "names, tables, display folders, descriptions, and format strings. "
        "Use this to explore a model's measures before running impact analysis."
    ),
    tags={"discovery", "measures", "semantic-model"},
)
def rda_model_measures(
    model_path: str,
    details: bool = False,
    format: str = "markdown",
) -> str:
    """List all measures in a TMDL semantic model.

    Args:
        model_path: Absolute path to the *.SemanticModel folder.
        details: If true, include descriptions, folders, and format strings.
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
    """
    from pbi_dependency_analyzer.tmdl_parser import parse_tmdl_model

    mp = _resolve_path(model_path)
    if not mp.exists():
        return f"Error: semantic model path not found: {mp}"
    tables_dir = mp / "definition" / "tables"
    if not tables_dir.exists():
        return f"Error: '{mp.name}' does not appear to be a TMDL semantic model."

    try:
        model = parse_tmdl_model(mp)

        if format == "json":
            import json as _json

            if details:
                measures_data = [
                    {
                        "name": m.name,
                        "table": m.table,
                        "qualified_name": m.qualified_name,
                        "display_folder": m.display_folder,
                        "description": m.description,
                        "format_string": m.format_string,
                    }
                    for m in model.measures
                ]
            else:
                measures_data = [
                    {
                        "name": m.name,
                        "table": m.table,
                        "qualified_name": m.qualified_name,
                    }
                    for m in model.measures
                ]
            return _json.dumps(
                {
                    "model_path": str(mp.name),
                    "measure_count": model.measure_count,
                    "tables_with_measures": model.tables_with_measures,
                    "measures": measures_data,
                },
                indent=2,
                ensure_ascii=False,
            )

        # text / markdown
        lines: list[str] = []
        if format == "markdown":
            lines.append(f"# Measures: {mp.name}")
            lines.append("")
            lines.append(f"**Total measures:** {model.measure_count}  ")
            lines.append(f"**Tables with measures:** {', '.join(model.tables_with_measures)}")
            lines.append("")
            if details:
                lines.append("| # | Measure | Table | Folder | Description |")
                lines.append("|---|---------|-------|--------|-------------|")
                for i, m in enumerate(model.measures, 1):
                    desc = (
                        (m.description[:60] + "...") if len(m.description) > 60 else m.description
                    )
                    lines.append(f"| {i} | {m.name} | {m.table} | {m.display_folder} | {desc} |")
            else:
                lines.append("| # | Measure | Table |")
                lines.append("|---|---------|-------|")
                for i, m in enumerate(model.measures, 1):
                    lines.append(f"| {i} | {m.name} | {m.table} |")
        else:
            lines.append(f"Measures: {mp.name}")
            lines.append(f"Total: {model.measure_count}")
            lines.append("")
            for m in model.measures:
                if details:
                    folder = f" [{m.display_folder}]" if m.display_folder else ""
                    lines.append(f"  {m.table}[{m.name}]{folder}")
                else:
                    lines.append(f"  {m.table}[{m.name}]")
        return "\n".join(lines)
    except Exception as exc:
        logger.exception("model_measures failed for %s", mp)
        return f"Error reading model: {exc}"


@mcp.tool(
    description=(
        "Discover all *.Report folders that are connected to a specific "
        "semantic model based on datasetReference strings (byPath and byConnection). "
        "Returns absolute paths to connected reports."
    ),
    tags={"discovery", "reports", "semantic-model", "lineage"},
)
def rda_linked_reports(
    model_path: str,
    root: Optional[str] = None,
    format: str = "markdown",
) -> str:
    """Find reports linked to a PBIR semantic model.

    Args:
        model_path: Absolute path to the *.SemanticModel folder.
        root: Optional directory to search within (defaults to model's parent repo).
        format: Output format — 'json', 'text', or 'markdown' (default: markdown).
    """
    mp = _resolve_path(model_path)
    if not mp.exists():
        return f"Error: semantic model path not found: {mp}"

    resolved_root = _resolve_path(root) if root else mp.parent

    try:
        linked_paths = PowerBIReportAnalyzer.discover_linked_reports(resolved_root, mp)

        data = {
            "command": "linked",
            "model_path": str(mp.name),
            "linked_reports": [str(p) for p in linked_paths],
        }
        return _format_result(data, format)
    except Exception as exc:
        logger.exception("linked_reports failed for %s", mp)
        return f"Error discovering linked reports: {exc}"


# ------------------------------------------------------------------
# Entry point
# ------------------------------------------------------------------

if __name__ == "__main__":
    mcp.run()
