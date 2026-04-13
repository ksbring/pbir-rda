"""
Data models for Power BI Report Dependency Analyzer.

Typed dataclasses for all analyzer outputs, ensuring consistent
and serializable results across subcommands.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class DependencyInfo:
    """A single measure or column dependency found in a visual."""

    table: str
    name: str
    type: str  # 'measure' or 'column'
    usage: str  # 'values', 'rows', 'columns', 'filter', 'tooltip', etc.

    @property
    def key(self) -> tuple[str, str, str, str]:
        """Unique key for deduplication."""
        return (self.table, self.name, self.type, self.usage)


@dataclass
class VisualInfo:
    """Metadata and dependencies for a single visual."""

    visual_id: str
    visual_type: str
    position: dict[str, int | float] | None = None
    parent_group: str | None = None
    dependencies: list[DependencyInfo] = field(default_factory=list)

    @property
    def has_dependencies(self) -> bool:
        """Whether this visual has any data dependencies."""
        return len(self.dependencies) > 0


@dataclass
class FilterInfo:
    """A filter at any level (report, page, or visual)."""

    level: str  # 'report', 'page', 'visual'
    entity: str
    property: str
    filter_type: str | None = None
    page_name: str | None = None
    page_id: str | None = None
    visual_id: str | None = None
    is_hidden: bool | None = None  # isHiddenInViewMode
    is_locked: bool | None = None  # isLockedInViewMode


@dataclass
class PageInfo:
    """Summary info about a page (used in report summary)."""

    page_id: str
    page_name: str
    visual_count: int = 0
    hidden: bool = False


@dataclass
class PageDetail:
    """Full detail for a single page including all visuals."""

    page_id: str
    page_name: str
    width: int | None = None
    height: int | None = None
    display_option: int | None = None
    hidden: bool = False
    visual_count: int = 0
    visuals: list[VisualInfo] = field(default_factory=list)
    filters: list[FilterInfo] = field(default_factory=list)


@dataclass
class BookmarkInfo:
    """A bookmark or bookmark group."""

    bookmark_id: str
    display_name: str
    report_bookmark_type: int | None = None
    children: list[str] = field(default_factory=list)
    target_visuals: list[str] = field(default_factory=list)
    active_section: str | None = None


@dataclass
class ReportSummary:
    """High-level report overview returned by the summary subcommand."""

    report_path: str
    report_name: str
    command: str = "summary"
    semantic_model: str | None = None
    page_count: int = 0
    pages: list[PageInfo] = field(default_factory=list)
    visual_count: int = 0
    visual_types: dict[str, int] = field(default_factory=dict)
    bookmark_count: int = 0
    bookmarks: list[str] = field(default_factory=list)
    theme: str | None = None
    report_filters: list[FilterInfo] = field(default_factory=list)


@dataclass
class SearchResult:
    """A single search hit — a visual matching the search criteria."""

    page_id: str
    page_name: str
    visual_id: str
    visual_type: str
    matches: list[DependencyInfo] = field(default_factory=list)


@dataclass
class SearchResults:
    """Results from the search subcommand."""

    report_path: str
    command: str = "search"
    query: dict[str, str] = field(default_factory=dict)
    total_matches: int = 0
    results: list[SearchResult] = field(default_factory=list)


@dataclass
class DependencyResults:
    """Results from the deps subcommand (original behavior)."""

    report_path: str
    command: str = "deps"
    total_pages_analyzed: int = 0
    pages_with_dependencies: int = 0
    pages: list[dict] = field(default_factory=list)


@dataclass
class FilterResults:
    """Results from the filters subcommand."""

    report_path: str
    command: str = "filters"
    report_filters: list[FilterInfo] = field(default_factory=list)
    page_filters: list[FilterInfo] = field(default_factory=list)
    visual_filters: list[FilterInfo] = field(default_factory=list)
    total_filters: int = 0


@dataclass
class BookmarkResults:
    """Results from the bookmarks subcommand."""

    report_path: str
    command: str = "bookmarks"
    total_bookmarks: int = 0
    bookmark_groups: list[BookmarkInfo] = field(default_factory=list)
    standalone_bookmarks: list[BookmarkInfo] = field(default_factory=list)


@dataclass
class LayoutVisual:
    """Visual position info for layout subcommand."""

    visual_id: str
    visual_type: str
    x: int | float = 0
    y: int | float = 0
    width: int | float = 0
    height: int | float = 0
    z: int | float = 0
    tab_order: int | float | None = None
    parent_group: str | None = None


@dataclass
class LayoutPage:
    """Page layout info."""

    page_id: str
    page_name: str
    width: int | None = None
    height: int | None = None
    visuals: list[LayoutVisual] = field(default_factory=list)


@dataclass
class LayoutResults:
    """Results from the layout subcommand."""

    report_path: str
    command: str = "layout"
    pages: list[LayoutPage] = field(default_factory=list)


# ------------------------------------------------------------------
# Batch models
# ------------------------------------------------------------------


@dataclass
class BatchEntry:
    """Result for a single report in a batch run."""

    report_path: str
    report_name: str
    is_pbir: bool = True
    result: dict | None = None
    error: str | None = None


@dataclass
class BatchResults:
    """Results from the batch subcommand."""

    command: str = "batch"
    root_path: str = ""
    subcommand: str = ""
    total_reports: int = 0
    pbir_reports: int = 0
    legacy_reports: int = 0
    succeeded: int = 0
    failed: int = 0
    entries: list[BatchEntry] = field(default_factory=list)


# ------------------------------------------------------------------
# Diff models
# ------------------------------------------------------------------


@dataclass
class DiffItem:
    """A single difference between two reports."""

    category: str  # 'page', 'visual', 'filter', 'bookmark', 'metadata'
    change_type: str  # 'added', 'removed', 'modified'
    path: str  # e.g. "pages/Overview/visuals/vis1"
    details: dict = field(default_factory=dict)


@dataclass
class DiffResults:
    """Results from the diff subcommand."""

    command: str = "diff"
    report_a: str = ""
    report_b: str = ""
    total_changes: int = 0
    pages_added: list[str] = field(default_factory=list)
    pages_removed: list[str] = field(default_factory=list)
    pages_modified: list[str] = field(default_factory=list)
    changes: list[DiffItem] = field(default_factory=list)


# ------------------------------------------------------------------
# Measure-diff models
# ------------------------------------------------------------------


@dataclass
class MeasureDiffEntry:
    """A single measure that was added, removed, or moved between reports."""

    table: str
    name: str
    change_type: str  # 'added', 'removed', 'unchanged'


@dataclass
class PageMeasureDiff:
    """Measure usage changes for a single page."""

    page_name: str
    measures_added: list[str] = field(default_factory=list)
    measures_removed: list[str] = field(default_factory=list)
    measures_unchanged: list[str] = field(default_factory=list)


@dataclass
class MeasureDiffResults:
    """Results from the measure-diff subcommand.

    Compares measures used between two report versions, grouped by page.
    """

    command: str = "measure-diff"
    report_a: str = ""
    report_b: str = ""
    total_measures_a: int = 0
    total_measures_b: int = 0
    measures_added: int = 0
    measures_removed: int = 0
    pages: list[PageMeasureDiff] = field(default_factory=list)
    global_added: list[str] = field(default_factory=list)
    global_removed: list[str] = field(default_factory=list)


# ------------------------------------------------------------------
# Impact models
# ------------------------------------------------------------------


@dataclass
class MeasureDefinition:
    """A measure definition extracted from a TMDL semantic model."""

    name: str
    table: str
    expression: str = ""
    description: str = ""
    display_folder: str = ""
    format_string: str = ""

    @property
    def qualified_name(self) -> str:
        """Return ``Table[Measure]`` notation."""
        return f"{self.table}[{self.name}]"


@dataclass
class MeasureReference:
    """A reference to a measure found in a report visual."""

    report_path: str
    report_name: str
    page_name: str
    visual_id: str
    visual_type: str
    usage: str  # 'values', 'filter', 'tooltip', etc.


@dataclass
class MeasureImpact:
    """Impact profile for a single measure across scanned reports.

    ``status`` is **used** when at least one reference exists, **dead**
    when the measure is defined but not referenced by any scanned report.
    """

    name: str
    table: str
    display_folder: str = ""
    description: str = ""
    status: str = "dead"  # 'used' or 'dead'
    reference_count: int = 0
    report_count: int = 0
    references: list[MeasureReference] = field(default_factory=list)

    @property
    def qualified_name(self) -> str:
        return f"{self.table}[{self.name}]"


@dataclass
class ImpactResults:
    """Results from the impact subcommand.

    Cross-references measures from a TMDL semantic model against one
    or more PBIR reports to identify dead, used, and shared measures.
    """

    command: str = "impact"
    model_path: str = ""
    report_paths: list[str] = field(default_factory=list)
    total_measures: int = 0
    used_measures: int = 0
    dead_measures: int = 0
    shared_measures: int = 0  # used by 2+ reports
    reports_scanned: int = 0
    measures: list[MeasureImpact] = field(default_factory=list)
    dead_measure_names: list[str] = field(default_factory=list)
    shared_measure_names: list[str] = field(default_factory=list)


def to_dict(obj: Any) -> dict:
    """Convert a dataclass to a JSON-serializable dictionary.

    Filters out None values for cleaner output.

    Args:
        obj: A dataclass instance.

    Returns:
        Dictionary representation with None values removed.
    """
    raw = asdict(obj)
    res = _strip_none(raw)
    return res if isinstance(res, dict) else {}


def _strip_none(d: dict | list) -> dict | list:
    """Recursively remove None values from dicts and lists."""
    if isinstance(d, dict):
        return {k: _strip_none(v) for k, v in d.items() if v is not None}
    if isinstance(d, list):
        return [_strip_none(item) for item in d]
    return d


def to_json(obj: object, indent: int = 2) -> str:
    """Convert a dataclass to a JSON string.

    Args:
        obj: A dataclass instance.
        indent: JSON indentation level.

    Returns:
        JSON string representation.
    """
    return json.dumps(to_dict(obj), indent=indent, ensure_ascii=False)
