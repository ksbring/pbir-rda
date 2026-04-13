"""
Command-line interface for Power BI Report Dependency Analyzer.

Supports subcommands: deps, summary, search, page, filters, bookmarks,
layout, batch, diff, measure-diff, impact.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any, Callable, Sequence

from .analyzer import PowerBIReportAnalyzer
from .formatters import format_output
from .models import to_dict
from .reader import ReportReader

logger = logging.getLogger(__name__)


# ------------------------------------------------------------------
# Argument parser
# ------------------------------------------------------------------


def _global_flags(parser: argparse.ArgumentParser) -> None:
    """Add global flags to *parser* (used by both parent and every subparser).

    Adding the same flags to each subparser lets users place them before
    **or** after the subcommand name::

        pbir-rda --format markdown deps report   # OK
        pbir-rda deps report --format markdown   # also OK
    """
    parser.add_argument(
        "-v", "--verbose", action="store_true", default=None, help="Enable debug logging"
    )
    parser.add_argument(
        "--format",
        choices=["json", "text", "markdown"],
        default=None,
        help="Output format: json (default), text (human-readable), markdown",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        default=None,
        help="Minimize JSON output (no indentation) for token efficiency",
    )
    parser.add_argument(
        "--exclude-hidden",
        action="store_true",
        default=None,
        help="Exclude hidden pages from results",
    )


def _merge_global_flags(args: argparse.Namespace) -> None:
    """Apply defaults for global flags that weren't set at either level.

    When a flag appears on both the parent parser and a subparser, argparse
    may place the value in two attributes.  This helper collapses them to a
    single canonical value with sensible defaults.
    """
    if args.format is None:
        args.format = "json"
    if args.verbose is None:
        args.verbose = False
    if args.compact is None:
        args.compact = False
    if args.exclude_hidden is None:
        args.exclude_hidden = False


def _build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser with subcommands.

    Returns:
        Configured :class:`argparse.ArgumentParser`.
    """
    parser = argparse.ArgumentParser(
        prog="pbir-rda",
        description=(
            "Power BI Report Dependency Analyzer — extract dependencies, "
            "summaries, filters, bookmarks, and layout from PBIR reports."
        ),
    )
    _global_flags(parser)
    sub = parser.add_subparsers(dest="command")

    # -- deps (default / legacy) -----------------------------------
    p_deps = sub.add_parser(
        "deps",
        help="Extract visual dependencies (default behaviour)",
    )
    _global_flags(p_deps)
    p_deps.add_argument("report", help="Path to the *.Report folder")
    p_deps.add_argument("output", nargs="?", help="Optional output JSON path")

    # -- summary ---------------------------------------------------
    p_sum = sub.add_parser(
        "summary",
        help="Report overview: pages, visual counts, bookmarks, semantic model",
    )
    _global_flags(p_sum)
    p_sum.add_argument("report", help="Path to the *.Report folder")
    p_sum.add_argument("output", nargs="?", help="Optional output JSON path")

    # -- search ----------------------------------------------------
    p_search = sub.add_parser(
        "search",
        help="Find visuals by table, measure, column, or visual type",
    )
    _global_flags(p_search)
    p_search.add_argument("report", help="Path to the *.Report folder")
    p_search.add_argument("--table", help="Filter by table/entity name")
    p_search.add_argument("--measure", help="Filter by measure name")
    p_search.add_argument("--column", help="Filter by column name")
    p_search.add_argument("--visual-type", help="Filter by visual type (e.g. slicer, cardVisual)")
    p_search.add_argument("output", nargs="?", help="Optional output JSON path")

    # -- page ------------------------------------------------------
    p_page = sub.add_parser(
        "page",
        help="Full detail for a single page (visuals, deps, filters)",
    )
    _global_flags(p_page)
    p_page.add_argument("report", help="Path to the *.Report folder")
    p_page.add_argument("page", help="Page display name or page folder ID")
    p_page.add_argument("output", nargs="?", help="Optional output JSON path")

    # -- filters ---------------------------------------------------
    p_filt = sub.add_parser(
        "filters",
        help="Extract all filters (report, page, visual level)",
    )
    _global_flags(p_filt)
    p_filt.add_argument("report", help="Path to the *.Report folder")
    p_filt.add_argument("output", nargs="?", help="Optional output JSON path")

    # -- bookmarks -------------------------------------------------
    p_bm = sub.add_parser(
        "bookmarks",
        help="Bookmark tree with targets and filter overrides",
    )
    _global_flags(p_bm)
    p_bm.add_argument("report", help="Path to the *.Report folder")
    p_bm.add_argument("output", nargs="?", help="Optional output JSON path")

    # -- layout ----------------------------------------------------
    p_lay = sub.add_parser(
        "layout",
        help="Visual positions/sizes per page",
    )
    _global_flags(p_lay)
    p_lay.add_argument("report", help="Path to the *.Report folder")
    p_lay.add_argument("--page", dest="page_filter", help="Optional page name or ID filter")
    p_lay.add_argument("output", nargs="?", help="Optional output JSON path")

    # -- batch -----------------------------------------------------
    p_batch = sub.add_parser(
        "batch",
        help="Run a subcommand across all .Report folders",
    )
    _global_flags(p_batch)
    p_batch.add_argument(
        "root",
        help="Root directory to scan for *.Report folders",
    )
    p_batch.add_argument(
        "subcommand_name",
        metavar="SUBCOMMAND",
        choices=["deps", "summary", "search", "filters", "bookmarks", "layout"],
        help="Subcommand to run per report (deps, summary, search, filters, bookmarks, layout)",
    )
    p_batch.add_argument("--table", help="For search: filter by table name")
    p_batch.add_argument("--measure", help="For search: filter by measure name")
    p_batch.add_argument("--column", help="For search: filter by column name")
    p_batch.add_argument("--visual-type", help="For search: filter by visual type")
    p_batch.add_argument(
        "--page",
        dest="page_filter",
        help="For layout: filter to a specific page",
    )
    p_batch.add_argument("output", nargs="?", help="Optional output JSON path")

    # -- diff ------------------------------------------------------
    p_diff = sub.add_parser(
        "diff",
        help="Structural diff between two report versions",
    )
    _global_flags(p_diff)
    p_diff.add_argument("report_a", help="Path to the first *.Report folder")
    p_diff.add_argument("report_b", help="Path to the second *.Report folder")
    p_diff.add_argument("output", nargs="?", help="Optional output JSON path")

    # -- measure-diff ----------------------------------------------
    p_mdiff = sub.add_parser(
        "measure-diff",
        help="Compare measure usage between two report versions, grouped by page",
    )
    _global_flags(p_mdiff)
    p_mdiff.add_argument("report_a", help="Path to the first *.Report folder")
    p_mdiff.add_argument("report_b", help="Path to the second *.Report folder")
    p_mdiff.add_argument("output", nargs="?", help="Optional output JSON path")

    # -- impact ----------------------------------------------------
    p_impact = sub.add_parser(
        "impact",
        help=(
            "Cross-reference a semantic model's measures against PBIR reports "
            "to find dead, used, shared, and orphaned measures"
        ),
    )
    _global_flags(p_impact)
    p_impact.add_argument(
        "model",
        help="Path to the *.SemanticModel folder",
    )
    p_impact.add_argument(
        "reports",
        nargs="*",
        help=(
            "Paths to *.Report folders to scan. "
            "If omitted, discovers reports linked to the model "
            "in the model's parent directory."
        ),
    )
    p_impact.add_argument(
        "--root",
        help=("Root directory to search for linked reports (default: parent of model path)"),
    )
    p_impact.add_argument(
        "--measure",
        dest="measure_filter",
        help="Restrict to a single Table[Measure] qualified name",
    )

    # -- linked ----------------------------------------------------
    p_linked = sub.add_parser(
        "linked",
        help="Quickly discover reports linked to a semantic model",
    )
    _global_flags(p_linked)
    p_linked.add_argument(
        "model",
        help="Path to the *.SemanticModel folder",
    )
    p_linked.add_argument(
        "--root",
        help=("Root directory to search for linked reports (default: parent of model path)"),
    )
    p_linked.add_argument("output", nargs="?", help="Optional output JSON path")

    return parser


# ------------------------------------------------------------------
# Subcommand handlers
# ------------------------------------------------------------------


def _handle_deps(
    analyzer: PowerBIReportAnalyzer,
    args: argparse.Namespace,
) -> dict:
    """Run the ``deps`` subcommand."""
    result = analyzer.analyze()
    if getattr(args, "format", "json") == "json":
        _print_deps_summary(result)
    return result


def _handle_summary(
    analyzer: PowerBIReportAnalyzer,
    args: argparse.Namespace,
) -> dict:
    """Run the ``summary`` subcommand."""
    return to_dict(analyzer.summary())


def _handle_search(
    analyzer: PowerBIReportAnalyzer,
    args: argparse.Namespace,
) -> dict:
    """Run the ``search`` subcommand."""
    if not any([args.table, args.measure, args.column, args.visual_type]):
        logger.error("search requires at least one of --table, --measure, --column, --visual-type")
        sys.exit(1)
    result = analyzer.search(
        table=args.table,
        measure=args.measure,
        column=args.column,
        visual_type=args.visual_type,
    )
    return to_dict(result)


def _handle_page(
    analyzer: PowerBIReportAnalyzer,
    args: argparse.Namespace,
) -> dict:
    """Run the ``page`` subcommand."""
    detail = analyzer.page_detail(args.page)
    if detail is None:
        logger.error("Page not found: %s", args.page)
        sys.exit(1)
    return to_dict(detail)


def _handle_filters(
    analyzer: PowerBIReportAnalyzer,
    args: argparse.Namespace,
) -> dict:
    """Run the ``filters`` subcommand."""
    return to_dict(analyzer.filters())


def _handle_bookmarks(
    analyzer: PowerBIReportAnalyzer,
    args: argparse.Namespace,
) -> dict:
    """Run the ``bookmarks`` subcommand."""
    return to_dict(analyzer.bookmarks())


def _handle_layout(
    analyzer: PowerBIReportAnalyzer,
    args: argparse.Namespace,
) -> dict:
    """Run the ``layout`` subcommand."""
    return to_dict(analyzer.layout(page_name_or_id=args.page_filter))


def _handle_batch(
    analyzer: PowerBIReportAnalyzer | None,
    args: argparse.Namespace,
) -> dict:
    """Run the ``batch`` subcommand (does not use an analyzer instance)."""
    sub_args: dict = {}
    if args.subcommand_name == "search":
        sub_args = {
            k: v
            for k, v in {
                "table": args.table,
                "measure": args.measure,
                "column": args.column,
                "visual_type": args.visual_type,
            }.items()
            if v is not None
        }
    elif args.subcommand_name == "layout" and getattr(args, "page_filter", None):
        sub_args = {"page_name_or_id": args.page_filter}

    result = PowerBIReportAnalyzer.batch(
        args.root,
        args.subcommand_name,
        subcommand_args=sub_args,
        exclude_hidden=getattr(args, "exclude_hidden", False),
    )
    # Print summary to stderr
    sys.stderr.write(
        f"\nBatch: {result.total_reports} reports found"
        f" ({result.pbir_reports} PBIR, {result.legacy_reports} legacy)\n"
        f"Succeeded: {result.succeeded}, Failed: {result.failed}\n"
    )
    return to_dict(result)


def _handle_diff(
    analyzer: PowerBIReportAnalyzer | None,
    args: argparse.Namespace,
) -> dict:
    """Run the ``diff`` subcommand (does not use an analyzer instance)."""
    result = PowerBIReportAnalyzer.diff(args.report_a, args.report_b)
    # Print summary to stderr
    sys.stderr.write(
        f"\nDiff: {result.total_changes} changes between {result.report_a} and {result.report_b}\n"
    )
    if result.pages_added:
        sys.stderr.write(f"  Pages added: {', '.join(result.pages_added)}\n")
    if result.pages_removed:
        sys.stderr.write(f"  Pages removed: {', '.join(result.pages_removed)}\n")
    if result.pages_modified:
        sys.stderr.write(f"  Pages modified: {', '.join(result.pages_modified)}\n")
    return to_dict(result)


def _handle_measure_diff(
    analyzer: PowerBIReportAnalyzer | None,
    args: argparse.Namespace,
) -> dict:
    """Run the ``measure-diff`` subcommand (does not use an analyzer instance)."""
    result = PowerBIReportAnalyzer.measure_diff(
        args.report_a,
        args.report_b,
        exclude_hidden=getattr(args, "exclude_hidden", False),
    )
    sys.stderr.write(
        f"\nMeasure diff: {result.report_a} -> {result.report_b}\n"
        f"  Measures in A: {result.total_measures_a}"
        f" | in B: {result.total_measures_b}\n"
        f"  Added: {result.measures_added}"
        f" | Removed: {result.measures_removed}\n"
        f"  Pages with changes: {len(result.pages)}\n"
    )
    return to_dict(result)


def _handle_impact(
    analyzer: PowerBIReportAnalyzer | None,
    args: argparse.Namespace,
) -> dict:
    """Run the ``impact`` subcommand (does not use an analyzer instance)."""
    model_path = Path(args.model)
    if not model_path.exists():
        logger.error("Semantic model not found: %s", model_path)
        sys.exit(1)

    report_paths = [Path(r) for r in args.reports] if args.reports else None

    result = PowerBIReportAnalyzer.impact(
        model_path,
        report_paths=report_paths,
        root=args.root,
        measure_name=getattr(args, "measure_filter", None),
        exclude_hidden=getattr(args, "exclude_hidden", False),
    )
    sys.stderr.write(
        f"\nImpact: {result.model_path}\n"
        f"  Reports scanned: {result.reports_scanned}\n"
        f"  Total measures: {result.total_measures}\n"
        f"  Used: {result.used_measures}"
        f" | Dead: {result.dead_measures}"
        f" | Shared: {result.shared_measures}\n"
    )
    return to_dict(result)


def _handle_linked(
    analyzer: PowerBIReportAnalyzer | None,
    args: argparse.Namespace,
) -> dict:
    """Run the ``linked`` subcommand (does not use an analyzer instance)."""
    model_path = Path(args.model)
    if not model_path.exists():
        logger.error("Semantic model not found: %s", model_path)
        sys.exit(1)

    search_root = Path(args.root) if getattr(args, "root", None) else model_path.parent
    linked_paths = PowerBIReportAnalyzer.discover_linked_reports(search_root, model_path)

    sys.stderr.write(f"\nLinked Reports for: {model_path.name}\n  Found: {len(linked_paths)}\n")

    return {
        "command": "linked",
        "model_path": str(model_path.name),
        "linked_reports": [str(p) for p in linked_paths],
    }


_HANDLERS: dict[str, Callable[[Any, argparse.Namespace], dict]] = {
    "deps": _handle_deps,
    "summary": _handle_summary,
    "search": _handle_search,
    "page": _handle_page,
    "filters": _handle_filters,
    "bookmarks": _handle_bookmarks,
    "layout": _handle_layout,
    "batch": _handle_batch,
    "diff": _handle_diff,
    "measure-diff": _handle_measure_diff,
    "impact": _handle_impact,
    "linked": _handle_linked,
}

# Subcommands that operate on a single report (need PBIR validation)
_REPORT_COMMANDS = {"deps", "summary", "search", "page", "filters", "bookmarks", "layout"}


# ------------------------------------------------------------------
# Legacy summary for deps
# ------------------------------------------------------------------


def _print_deps_summary(results: dict) -> None:
    """Print a human-readable summary after deps analysis."""
    total_visuals = sum(len(p["visuals"]) for p in results.get("pages", []))
    total_deps = sum(len(v["dependencies"]) for p in results.get("pages", []) for v in p["visuals"])
    sys.stderr.write(
        f"\nPages analyzed: {results.get('total_pages_analyzed', 0)}\n"
        f"Pages with dependencies: {results.get('pages_with_dependencies', 0)}\n"
        f"Visuals with dependencies: {total_visuals}\n"
        f"Total dependencies found: {total_deps}\n"
    )


# ------------------------------------------------------------------
# Output helpers
# ------------------------------------------------------------------


def _write_output(
    data: dict,
    output_path: str | None,
    *,
    fmt: str = "json",
    compact: bool = False,
) -> None:
    """Write formatted output to file or stdout.

    Args:
        data: Serializable dict to output.
        output_path: File path, or ``None`` for stdout.
        fmt: Output format — ``'json'``, ``'text'``, or ``'markdown'``.
        compact: When ``True`` and *fmt* is ``'json'``, omit indentation.
    """
    if fmt in ("text", "markdown"):
        text = format_output(data, fmt)
    else:
        indent = None if compact else 2
        text = json.dumps(data, indent=indent, ensure_ascii=False)

    if output_path:
        Path(output_path).write_text(text, encoding="utf-8")
        sys.stderr.write(f"Results saved to: {output_path}\n")
    else:
        sys.stdout.buffer.write((text + "\n").encode("utf-8"))


# ------------------------------------------------------------------
# Entry point
# ------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point for the analyzer.

    Args:
        argv: Command-line arguments (defaults to ``sys.argv[1:]``).

    Returns:
        Exit code (0 for success, 1 for error).
    """
    if argv is None:
        argv = sys.argv[1:]

    parser = _build_parser()

    # ------------------------------------------------------------------
    # Backwards compatibility: bare  pbir-rda <report> [output]
    # If the first positional arg isn't a known subcommand, treat it as
    # the legacy ``deps`` invocation.
    # ------------------------------------------------------------------
    known_cmds = set(_HANDLERS)
    if argv and argv[0] not in known_cmds and not argv[0].startswith("-"):
        argv = ["deps", *argv]

    args = parser.parse_args(argv)
    _merge_global_flags(args)

    if args.verbose:
        logging.basicConfig(level=logging.DEBUG)
    else:
        logging.basicConfig(level=logging.WARNING)

    if not args.command:
        parser.print_help()
        return 1

    handler = _HANDLERS[args.command]

    # ------------------------------------------------------------------
    # batch and diff don't use a single-report analyzer
    # ------------------------------------------------------------------
    if args.command == "batch":
        root_path = Path(args.root)
        if not root_path.exists():
            logger.error("Root path not found: %s", root_path)
            return 1
        try:
            result = handler(None, args)
            _write_output(
                result,
                getattr(args, "output", None),
                fmt=args.format,
                compact=args.compact,
            )
            return 0
        except Exception:
            logger.exception("Error during batch analysis")
            return 1

    if args.command == "diff":
        path_a = Path(args.report_a)
        path_b = Path(args.report_b)
        if not path_a.exists():
            logger.error("Report A not found: %s", path_a)
            return 1
        if not path_b.exists():
            logger.error("Report B not found: %s", path_b)
            return 1
        # PBIR validation for both reports
        for label, p in [("A", path_a), ("B", path_b)]:
            if not ReportReader(p).is_pbir:
                logger.error(
                    "Report %s (%s) uses legacy format. "
                    "Convert to enhanced PBIR format to use this tool.",
                    label,
                    p,
                )
                return 1
        try:
            result = handler(None, args)
            _write_output(
                result,
                getattr(args, "output", None),
                fmt=args.format,
                compact=args.compact,
            )
            return 0
        except Exception:
            logger.exception("Error during diff")
            return 1

    if args.command == "measure-diff":
        path_a = Path(args.report_a)
        path_b = Path(args.report_b)
        if not path_a.exists():
            logger.error("Report A not found: %s", path_a)
            return 1
        if not path_b.exists():
            logger.error("Report B not found: %s", path_b)
            return 1
        for label, p in [("A", path_a), ("B", path_b)]:
            if not ReportReader(p).is_pbir:
                logger.error(
                    "Report %s (%s) uses legacy format. "
                    "Convert to enhanced PBIR format to use this tool.",
                    label,
                    p,
                )
                return 1
        try:
            result = handler(None, args)
            _write_output(
                result,
                getattr(args, "output", None),
                fmt=args.format,
                compact=args.compact,
            )
            return 0
        except Exception:
            logger.exception("Error during measure-diff")
            return 1

    if args.command in ("impact", "linked"):
        try:
            result = handler(None, args)
            _write_output(
                result,
                getattr(args, "output", None),
                fmt=args.format,
                compact=args.compact,
            )
            return 0
        except Exception:
            logger.exception("Error during %s analysis", args.command)
            return 1

    # ------------------------------------------------------------------
    # Single-report subcommands
    # ------------------------------------------------------------------
    report_path = Path(args.report)
    if not report_path.exists():
        logger.error("Report path not found: %s", report_path)
        return 1

    # PBIR format validation
    if not ReportReader(report_path).is_pbir:
        sys.stderr.write(
            f"\nError: '{report_path.name}' uses legacy report format.\n"
            "This tool requires the enhanced PBIR (Power BI Enhanced Report) format.\n"
            "\nTo convert:\n"
            "  1. Open the report in Power BI Desktop\n"
            "  2. File → Save as → select PBIR format\n"
            "  — or —\n"
            "  Enable 'Power BI project (.pbip)' save format in Options → Preview features\n"
            "\nSee: https://learn.microsoft.com/power-bi/developer/projects/projects-overview\n"
        )
        return 1

    try:
        analyzer = PowerBIReportAnalyzer(
            report_path,
            exclude_hidden=getattr(args, "exclude_hidden", False),
        )
        result = handler(analyzer, args)
        # Ensure command key is present for formatters
        result.setdefault("command", args.command)
        _write_output(
            result,
            getattr(args, "output", None),
            fmt=args.format,
            compact=args.compact,
        )
        return 0
    except Exception:
        logger.exception("Error during analysis")
        return 1


if __name__ == "__main__":
    sys.exit(main())
