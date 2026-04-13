"""
Power BI Report Dependency Analyzer — Core Module.

Analyzes a Power BI report to extract dependencies between measures,
tables, and visuals.  Also provides ``summary``, ``search``, ``filters``,
``bookmarks``, ``layout``, and ``page`` subcommand implementations.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from pathlib import Path
from typing import Any, Sequence

from .models import (
    BatchEntry,
    BatchResults,
    BookmarkInfo,
    BookmarkResults,
    DependencyInfo,
    DiffItem,
    DiffResults,
    FilterInfo,
    FilterResults,
    ImpactResults,
    LayoutPage,
    LayoutResults,
    LayoutVisual,
    MeasureDiffResults,
    MeasureImpact,
    MeasureReference,
    PageDetail,
    PageInfo,
    PageMeasureDiff,
    ReportSummary,
    SearchResult,
    SearchResults,
    VisualInfo,
    to_dict,
)
from .reader import ReportReader
from .tmdl_parser import parse_tmdl_model

logger = logging.getLogger(__name__)


def _split_qualified(qualified_name: str) -> tuple[str, str]:
    """Split ``Table[Measure]`` into ``(table, measure)``."""
    if "[" in qualified_name and qualified_name.endswith("]"):
        idx = qualified_name.index("[")
        return qualified_name[:idx], qualified_name[idx + 1 : -1]
    return "", qualified_name


class PowerBIReportAnalyzer:
    """Analyzes Power BI report definition files to extract measure and table dependencies.

    Provides both the legacy ``analyze()`` method (used by the ``deps`` subcommand)
    and new subcommand methods (``summary``, ``search``, etc.).

    Args:
        report_path: Path to the ``*.Report`` folder (containing ``definition/``).
    """

    def __init__(
        self,
        report_path: str | Path,
        *,
        exclude_hidden: bool = False,
    ) -> None:
        self.report_path = Path(report_path)
        self.reader = ReportReader(report_path)
        self.exclude_hidden = exclude_hidden

    # ------------------------------------------------------------------
    # Page filtering
    # ------------------------------------------------------------------

    @staticmethod
    def _is_hidden_page(pdata: dict) -> bool:
        """Check whether a page is hidden.

        PBIR uses ``"visibility": "HiddenInViewMode"`` (string) while
        some legacy/internal formats use ``"visibility": 1`` (int).
        A page without a ``visibility`` key is visible.
        """
        vis = pdata.get("visibility")
        if vis is None:
            return False
        if isinstance(vis, int):
            return vis == 1
        if isinstance(vis, str):
            return vis.lower() == "hiddeninviewmode"
        return False

    def _visible_page_ids(self) -> list[str]:
        """Return page IDs, optionally excluding hidden pages.

        When :attr:`exclude_hidden` is ``True``, hidden pages are omitted.
        """
        if not self.exclude_hidden:
            return list(self.reader.page_jsons.keys())
        return [
            pid for pid, pdata in self.reader.page_jsons.items() if not self._is_hidden_page(pdata)
        ]

    # ------------------------------------------------------------------
    # Expression parsing helpers  (unchanged logic, style-updated)
    # ------------------------------------------------------------------

    @staticmethod
    def extract_entity_property(expr: Any) -> tuple[str | None, str | None]:
        """Extract Entity and Property from an expression.

        Returns:
            Tuple of ``(entity, property)`` or ``(None, None)``.
        """
        try:
            if isinstance(expr, dict):
                if "SourceRef" in expr:
                    source_ref = expr["SourceRef"]
                    if isinstance(source_ref, dict):
                        entity = source_ref.get("Entity")
                        if entity:
                            return entity, None

                if "Column" in expr or "Measure" in expr:
                    item = expr.get("Column") or expr.get("Measure")
                    if isinstance(item, dict):
                        entity_prop = item.get("Expression", {}).get("SourceRef", {}).get("Entity")
                        prop = item.get("Property")
                        return entity_prop, prop
        except (KeyError, TypeError, AttributeError):
            pass
        return None, None

    @staticmethod
    def parse_field_expression(
        field_expr: Any,
    ) -> tuple[str | None, str | None, str | None]:
        """Parse a field expression to extract table, name, and type.

        Returns:
            Tuple of ``(table, name, type)`` where *type* is
            ``'measure'``, ``'column'``, or ``None``.
        """
        try:
            if not isinstance(field_expr, dict):
                return None, None, None
            if "Measure" in field_expr:
                measure = field_expr["Measure"]
                table = measure.get("Expression", {}).get("SourceRef", {}).get("Entity")
                name = measure.get("Property")
                return table, name, "measure"
            if "Column" in field_expr:
                column = field_expr["Column"]
                table = column.get("Expression", {}).get("SourceRef", {}).get("Entity")
                name = column.get("Property")
                return table, name, "column"
        except (KeyError, TypeError, AttributeError):
            pass
        return None, None, None

    def extract_references_from_expr(
        self,
        expr: Any,
        usage_type: str = "property",
    ) -> list[DependencyInfo]:
        """Recursively extract measure/column references from an expression.

        Args:
            expr: The expression object to parse.
            usage_type: Type of usage (e.g. ``'values'``, ``'filter'``).

        Returns:
            List of :class:`DependencyInfo` instances.
        """
        deps: list[DependencyInfo] = []
        if not isinstance(expr, dict):
            return deps

        if "Measure" in expr:
            table, name, dep_type = self.parse_field_expression(expr)
            if table and name:
                deps.append(DependencyInfo(table, name, dep_type or "unknown", usage_type))
        elif "Column" in expr:
            table, name, dep_type = self.parse_field_expression(expr)
            if table and name:
                deps.append(DependencyInfo(table, name, dep_type or "unknown", usage_type))

        for _key, value in expr.items():
            if isinstance(value, dict):
                deps.extend(self.extract_references_from_expr(value, usage_type))
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        deps.extend(self.extract_references_from_expr(item, usage_type))
        return deps

    # ------------------------------------------------------------------
    # Visual-level extraction
    # ------------------------------------------------------------------

    # Known PBIR queryState section names mapped to semantic usage types.
    # Visual types use different section names depending on their encoding:
    #   - Table/matrix: Rows, Columns, Values
    #   - Bar/line/ribbon/area charts: Category, Series, Y, Y2
    #   - Scatter/bubble: X, Y, Size, Details, Legend
    #   - Map visuals: Location, Latitude, Longitude, Size, Legend
    #   - Cards/KPIs: Values
    # Sections not in this map get their name lowercased as usage type.
    _SECTION_USAGE: dict[str, str] = {
        "Rows": "rows",
        "Columns": "columns",
        "Values": "values",
        "Category": "category",
        "Series": "series",
        "Y": "values",
        "X": "category",
        "Y2": "values",
        "Size": "size",
        "Tooltips": "tooltip",
        "Details": "details",
        "Legend": "legend",
        "Group": "group",
        "Gradient": "gradient",
        "Location": "location",
        "Latitude": "latitude",
        "Longitude": "longitude",
        "Image": "image",
        "SmallMultiples": "small_multiples",
    }

    def _extract_query_deps(self, query: dict) -> list[DependencyInfo]:
        """Extract dependencies from a visual's queryState.

        Iterates **all** sections in ``queryState`` rather than a fixed
        list, so the parser works for every visual type (tables, charts,
        maps, cards, etc.).
        """
        deps: list[DependencyInfo] = []
        query_state = query.get("queryState", {})

        for section, section_data in query_state.items():
            if not isinstance(section_data, dict):
                continue
            usage = self._SECTION_USAGE.get(section, section.lower())
            for proj in section_data.get("projections", []):
                field_expr = proj.get("field", {})
                table, name, dep_type = self.parse_field_expression(field_expr)
                if table and name:
                    deps.append(DependencyInfo(table, name, dep_type or "unknown", usage))
        return deps

    def _extract_filter_deps(self, visual_obj: dict) -> list[DependencyInfo]:
        """Extract dependencies from visual-level slicing/filters."""
        deps: list[DependencyInfo] = []
        slicing = visual_obj.get("slicing", {})
        for _key, value in slicing.items():
            if isinstance(value, dict):
                deps.extend(self.extract_references_from_expr(value, "filter"))
        return deps

    @staticmethod
    def _find_exprs_in_value(value: object) -> list[dict]:
        """Recursively find all ``expr`` dicts inside a property value.

        Power BI stores expressions at varying depths:
        - Direct:  ``{"expr": {"Measure": ...}}``
        - Nested:  ``{"solid": {"color": {"expr": {"Measure": ...}}}}``
        - Image:   ``{"image": {"name": {"expr": ...}}}``

        Returns a list of expression dicts that contain ``Measure`` or
        ``Column`` references.
        """
        results: list[dict] = []
        if not isinstance(value, dict):
            return results
        if "expr" in value:
            expr = value["expr"]
            if isinstance(expr, dict) and ("Measure" in str(expr) or "Column" in str(expr)):
                results.append(expr)
        # Recurse into nested dicts (but skip "expr" itself to avoid
        # re-processing the expression we just captured).
        for key, child in value.items():
            if key == "expr":
                continue
            if isinstance(child, dict):
                results.extend(PowerBIReportAnalyzer._find_exprs_in_value(child))
        return results

    def _extract_object_deps(self, objects: dict) -> list[DependencyInfo]:
        """Extract dependencies from visual objects (formatting, tooltips, etc.).

        Recursively searches each property value for ``expr`` dicts so that
        measures nested inside ``solid.color.expr`` (used for border,
        drop-shadow, and background conditional formatting) are captured.
        """
        deps: list[DependencyInfo] = []
        if not isinstance(objects, dict):
            return deps

        for _obj_type, obj_list in objects.items():
            if not isinstance(obj_list, list):
                continue
            for obj_item in obj_list:
                if not isinstance(obj_item, dict):
                    continue
                properties = obj_item.get("properties", {})
                for prop_name, prop_value in properties.items():
                    if not isinstance(prop_value, dict):
                        continue
                    for expr in self._find_exprs_in_value(prop_value):
                        usage = self._infer_usage_from_property(prop_name)
                        deps.extend(self.extract_references_from_expr(expr, usage))
        return deps

    @staticmethod
    def _infer_usage_from_property(prop_name: str) -> str:
        """Infer usage type from property name."""
        prop_lower = prop_name.lower()
        if "tooltip" in prop_lower:
            return "tooltip"
        if "conditional" in prop_lower or "color" in prop_lower:
            return "conditional_formatting"
        if "text" in prop_lower:
            return "text"
        if "title" in prop_lower:
            return "title"
        return "property"

    def _analyze_visual_data(self, visual_data: dict) -> tuple[str, list[DependencyInfo]]:
        """Analyze parsed visual JSON and return (visual_type, deps).

        Args:
            visual_data: Parsed content of a ``visual.json`` file.

        Returns:
            Tuple of ``(visual_type, dependencies)``.
        """
        deps: list[DependencyInfo] = []
        visual_obj = visual_data.get("visual", {})
        visual_type = visual_obj.get("visualType", "unknown")

        if "query" in visual_obj:
            deps.extend(self._extract_query_deps(visual_obj["query"]))
        deps.extend(self._extract_filter_deps(visual_obj))
        if "objects" in visual_obj:
            deps.extend(self._extract_object_deps(visual_obj["objects"]))
        if "visualContainerObjects" in visual_data:
            deps.extend(self._extract_object_deps(visual_data["visualContainerObjects"]))
        if "visualContainerObjects" in visual_obj:
            deps.extend(self._extract_object_deps(visual_obj["visualContainerObjects"]))
        return visual_type, deps

    @staticmethod
    def _dedup_deps(deps: list[DependencyInfo]) -> list[DependencyInfo]:
        """Deduplicate dependencies by their key."""
        seen: dict[tuple, DependencyInfo] = {}
        for dep in deps:
            if dep.key not in seen:
                seen[dep.key] = dep
        return list(seen.values())

    # ------------------------------------------------------------------
    # deps subcommand  (legacy behavior preserved)
    # ------------------------------------------------------------------

    def analyze(self) -> dict:
        """Analyze the entire report for dependencies (``deps`` subcommand).

        Returns:
            Dictionary with all report dependencies in legacy format.
        """
        if not self.reader.is_pbir:
            logger.error("Pages path not found: %s", self.reader.pages_path)
            return {"pages": []}

        active_pids = self._visible_page_ids()
        pages_data: list[dict] = []

        for page_id in sorted(active_pids):
            page_name = self.reader.page_name(page_id)
            page_result: dict = {
                "page_id": page_id,
                "page_name": page_name,
                "visuals": [],
            }

            for vid in self.reader.visual_ids(page_id):
                vdata = self.reader.visual_json(page_id, vid)
                if not vdata:
                    continue
                vtype, deps = self._analyze_visual_data(vdata)
                unique = self._dedup_deps(deps)
                if unique:
                    page_result["visuals"].append(
                        {
                            "visual_id": vid,
                            "visual_type": vtype,
                            "dependencies": [to_dict(d) for d in unique],
                        }
                    )

            if page_result["visuals"]:
                pages_data.append(page_result)

        return {
            "report_path": str(self.report_path.name),
            "command": "deps",
            "total_pages_analyzed": len(active_pids),
            "pages_with_dependencies": len(pages_data),
            "pages": pages_data,
        }

    # ------------------------------------------------------------------
    # summary subcommand
    # ------------------------------------------------------------------

    def summary(self) -> ReportSummary:
        """Generate a high-level report overview.

        Returns:
            :class:`ReportSummary` with page list, visual type counts,
            bookmarks, theme, report-level filters, and semantic model ref.
        """
        r = self.reader
        page_jsons = r.page_jsons
        active_pids = self._visible_page_ids()
        type_counter: Counter[str] = Counter()
        pages: list[PageInfo] = []

        for pid in r.page_ids_ordered:
            if pid not in active_pids:
                continue
            pdata = page_jsons.get(pid, {})
            vids = r.visual_ids(pid)
            hidden = self._is_hidden_page(pdata)
            pages.append(
                PageInfo(
                    page_id=pid,
                    page_name=pdata.get("displayName", pid),
                    visual_count=len(vids),
                    hidden=hidden,
                )
            )
            # Count visual types without fully parsing each visual
            for vid in vids:
                vdata = r.visual_json(pid, vid)
                vtype = vdata.get("visual", {}).get("visualType", "unknown")
                type_counter[vtype] += 1

        # Bookmarks
        bm_items = r.bookmarks_json.get("items", [])
        bm_names: list[str] = []
        for bm in bm_items:
            bm_names.append(bm.get("displayName", bm.get("name", "")))

        # Report-level filters
        report_filters = self._parse_filters_raw(r.report_filters_raw(), "report")

        return ReportSummary(
            report_path=str(self.report_path.name),
            report_name=self.report_path.stem,
            semantic_model=r.semantic_model_path,
            page_count=len(pages),
            pages=pages,
            visual_count=sum(p.visual_count for p in pages),
            visual_types=dict(type_counter.most_common()),
            bookmark_count=len(bm_items),
            bookmarks=bm_names,
            theme=r.theme_name,
            report_filters=report_filters,
        )

    # ------------------------------------------------------------------
    # search subcommand
    # ------------------------------------------------------------------

    def search(
        self,
        *,
        table: str | None = None,
        measure: str | None = None,
        column: str | None = None,
        visual_type: str | None = None,
    ) -> SearchResults:
        """Search for visuals matching criteria.

        At least one of the keyword arguments must be provided.

        Args:
            table: Table/entity name to search for (case-insensitive).
            measure: Measure name to search for (case-insensitive).
            column: Column name to search for (case-insensitive).
            visual_type: Visual type to filter by (case-insensitive).

        Returns:
            :class:`SearchResults` with matching visuals grouped by page.
        """
        r = self.reader
        query_desc: dict[str, str] = {}
        if table:
            query_desc["table"] = table
        if measure:
            query_desc["measure"] = measure
        if column:
            query_desc["column"] = column
        if visual_type:
            query_desc["visual_type"] = visual_type

        results: list[SearchResult] = []
        active_pids = set(self._visible_page_ids())

        for pid, pdata in r.page_jsons.items():
            if pid not in active_pids:
                continue
            page_name = pdata.get("displayName", pid)
            for vid in r.visual_ids(pid):
                vdata = r.visual_json(pid, vid)
                if not vdata:
                    continue
                vobj = vdata.get("visual", {})
                vtype = vobj.get("visualType", "unknown")

                # Visual type filter (no deps needed)
                if visual_type and vtype.lower() != visual_type.lower():
                    continue

                # If search is purely by visual type, we don't need deps
                if visual_type and not (table or measure or column):
                    results.append(
                        SearchResult(
                            page_id=pid,
                            page_name=page_name,
                            visual_id=vid,
                            visual_type=vtype,
                        )
                    )
                    continue

                # Need to compute deps for table/measure/column search
                _, deps = self._analyze_visual_data(vdata)
                deps = self._dedup_deps(deps)

                matching: list[DependencyInfo] = []
                for dep in deps:
                    if table and dep.table.lower() != table.lower():
                        continue
                    if measure and (dep.type != "measure" or dep.name.lower() != measure.lower()):
                        continue
                    if column and (dep.type != "column" or dep.name.lower() != column.lower()):
                        continue
                    matching.append(dep)

                if matching:
                    results.append(
                        SearchResult(
                            page_id=pid,
                            page_name=page_name,
                            visual_id=vid,
                            visual_type=vtype,
                            matches=matching,
                        )
                    )

        return SearchResults(
            report_path=str(self.report_path.name),
            query=query_desc,
            total_matches=len(results),
            results=results,
        )

    # ------------------------------------------------------------------
    # page subcommand
    # ------------------------------------------------------------------

    def page_detail(self, name_or_id: str) -> PageDetail | None:
        """Get full detail for a single page.

        Args:
            name_or_id: Page display name or page folder ID.

        Returns:
            :class:`PageDetail` or ``None`` if the page is not found.
        """
        r = self.reader
        pid = r.find_page_id(name_or_id)
        if pid is None:
            return None

        pdata = r.page_jsons.get(pid, {})
        page_name = pdata.get("displayName", pid)
        width = pdata.get("width")
        height = pdata.get("height")
        display_option = pdata.get("displayOption")
        hidden = self._is_hidden_page(pdata)

        visuals: list[VisualInfo] = []
        for vid in r.visual_ids(pid):
            vdata = r.visual_json(pid, vid)
            if not vdata:
                continue
            vobj = vdata.get("visual", {})
            vtype = vobj.get("visualType", "unknown")
            _, deps = self._analyze_visual_data(vdata)
            deps = self._dedup_deps(deps)

            # Position is at top level of visual.json, not inside visual
            position = vdata.get("position")
            parent_group = vobj.get("parentGroupName")

            visuals.append(
                VisualInfo(
                    visual_id=vid,
                    visual_type=vtype,
                    position=position,
                    parent_group=parent_group,
                    dependencies=deps,
                )
            )

        # Page-level filters
        page_filter_config = pdata.get("filterConfig", {})
        page_filters_raw = page_filter_config.get("filters", [])
        page_filters = self._parse_filters_raw(
            page_filters_raw, "page", page_name=page_name, page_id=pid
        )

        return PageDetail(
            page_id=pid,
            page_name=page_name,
            width=width,
            height=height,
            display_option=display_option,
            hidden=hidden,
            visual_count=len(visuals),
            visuals=visuals,
            filters=page_filters,
        )

    # ------------------------------------------------------------------
    # filters subcommand
    # ------------------------------------------------------------------

    def filters(self) -> FilterResults:
        """Extract all filters at report, page, and visual level.

        Returns:
            :class:`FilterResults` with hierarchical filter data.
        """
        r = self.reader

        # Report-level
        report_filters = self._parse_filters_raw(r.report_filters_raw(), "report")

        # Page-level and visual-level
        page_filters: list[FilterInfo] = []
        visual_filters: list[FilterInfo] = []
        active_pids = set(self._visible_page_ids())

        for pid, pdata in r.page_jsons.items():
            if pid not in active_pids:
                continue
            page_name = pdata.get("displayName", pid)

            # Page filters
            pf_config = pdata.get("filterConfig", {})
            pf_raw = pf_config.get("filters", [])
            page_filters.extend(
                self._parse_filters_raw(pf_raw, "page", page_name=page_name, page_id=pid)
            )

            # Visual filters (filterConfig is at top level of visual.json)
            for vid in r.visual_ids(pid):
                vdata = r.visual_json(pid, vid)
                if not vdata:
                    continue
                vf_config = vdata.get("filterConfig", {})
                vf_raw = vf_config.get("filters", [])
                visual_filters.extend(
                    self._parse_filters_raw(
                        vf_raw,
                        "visual",
                        page_name=page_name,
                        page_id=pid,
                        visual_id=vid,
                    )
                )

        total = len(report_filters) + len(page_filters) + len(visual_filters)
        return FilterResults(
            report_path=str(self.report_path.name),
            report_filters=report_filters,
            page_filters=page_filters,
            visual_filters=visual_filters,
            total_filters=total,
        )

    # ------------------------------------------------------------------
    # bookmarks subcommand
    # ------------------------------------------------------------------

    def bookmarks(self) -> BookmarkResults:
        """Extract all bookmark definitions.

        Returns:
            :class:`BookmarkResults` with groups and standalone bookmarks.
        """
        r = self.reader
        bm_meta = r.bookmarks_json.get("items", [])

        groups: list[BookmarkInfo] = []
        standalone: list[BookmarkInfo] = []
        # Build a set of child IDs so we know which are grouped
        child_ids: set[str] = set()
        for item in bm_meta:
            for child_id in item.get("children", []):
                child_ids.add(child_id)

        for item in bm_meta:
            bid = item.get("name", "")
            display = item.get("displayName", bid)
            children = item.get("children", [])

            # Load individual bookmark file for richer data
            bm_data = r.bookmark_json(bid)
            target_visuals = bm_data.get("options", {}).get("targetVisualNames", [])
            active_section = bm_data.get("explorationState", {}).get("activeSection")
            bm_type = bm_data.get("reportBookmarkType")

            info = BookmarkInfo(
                bookmark_id=bid,
                display_name=bm_data.get("displayName", display),
                report_bookmark_type=bm_type,
                children=children,
                target_visuals=target_visuals,
                active_section=active_section,
            )
            if children:
                groups.append(info)
            elif bid not in child_ids:
                standalone.append(info)
            # Children of groups are intentionally omitted from standalone

        return BookmarkResults(
            report_path=str(self.report_path.name),
            total_bookmarks=len(bm_meta),
            bookmark_groups=groups,
            standalone_bookmarks=standalone,
        )

    # ------------------------------------------------------------------
    # layout subcommand
    # ------------------------------------------------------------------

    def layout(self, page_name_or_id: str | None = None) -> LayoutResults:
        """Extract visual positions/sizes.

        Args:
            page_name_or_id: Optional page filter; if ``None`` returns all pages.

        Returns:
            :class:`LayoutResults` with positional data per page.
        """
        r = self.reader
        target_pids: list[str]

        if page_name_or_id:
            pid = r.find_page_id(page_name_or_id)
            if pid is None:
                return LayoutResults(report_path=str(self.report_path.name), pages=[])
            target_pids = [pid]
        else:
            target_pids = self._visible_page_ids()

        layout_pages: list[LayoutPage] = []
        for pid in sorted(target_pids):
            pdata = r.page_jsons.get(pid, {})
            lp = LayoutPage(
                page_id=pid,
                page_name=pdata.get("displayName", pid),
                width=pdata.get("width"),
                height=pdata.get("height"),
            )
            for vid in r.visual_ids(pid):
                vdata = r.visual_json(pid, vid)
                if not vdata:
                    continue
                vobj = vdata.get("visual", {})
                # Position is at the top level of visual.json, not inside visual
                pos = vdata.get("position", {})
                lp.visuals.append(
                    LayoutVisual(
                        visual_id=vid,
                        visual_type=vobj.get("visualType", "unknown"),
                        x=pos.get("x", 0),
                        y=pos.get("y", 0),
                        width=pos.get("width", 0),
                        height=pos.get("height", 0),
                        z=pos.get("z", 0),
                        tab_order=pos.get("tabOrder"),
                        parent_group=vobj.get("parentGroupName"),
                    )
                )
            layout_pages.append(lp)

        return LayoutResults(report_path=str(self.report_path.name), pages=layout_pages)

    # ------------------------------------------------------------------
    # diff — compare two reports
    # ------------------------------------------------------------------

    @staticmethod
    def diff(
        report_a: str | Path,
        report_b: str | Path,
        *,
        page_name_or_id: str | None = None,
    ) -> DiffResults:
        """Structurally compare two PBIR reports.

        Identifies pages, visuals, filters, bookmarks, and metadata that
        were added, removed, or modified between *report_a* and *report_b*.

        Args:
            report_a: Path to the first ``*.Report`` folder (e.g. dev).
            report_b: Path to the second ``*.Report`` folder (e.g. prod).
            page_name_or_id: Optional page to filter the diff down to.

        Returns:
            :class:`DiffResults` summarising all structural differences.
        """
        ra = ReportReader(report_a)
        rb = ReportReader(report_b)

        changes: list[DiffItem] = []

        target_pid_a = ra.find_page_id(page_name_or_id) if page_name_or_id else None
        target_pid_b = rb.find_page_id(page_name_or_id) if page_name_or_id else None

        # Determine the set of pages to compare
        if page_name_or_id:
            pages_a = {target_pid_a} if target_pid_a else set()
            pages_b = {target_pid_b} if target_pid_b else set()
        else:
            pages_a = set(ra.page_jsons.keys())
            pages_b = set(rb.page_jsons.keys())

        # If a single page is requested, skip report-level metadata diffs (theme, semantic model)
        # --- semantic model path ---
        if not page_name_or_id and ra.semantic_model_path != rb.semantic_model_path:
            changes.append(
                DiffItem(
                    category="metadata",
                    change_type="modified",
                    path="definition.pbir/semanticModel",
                    details={
                        "a": ra.semantic_model_path,
                        "b": rb.semantic_model_path,
                    },
                )
            )

        # --- theme ---
        if not page_name_or_id and ra.theme_name != rb.theme_name:
            changes.append(
                DiffItem(
                    category="metadata",
                    change_type="modified",
                    path="report.json/theme",
                    details={"a": ra.theme_name, "b": rb.theme_name},
                )
            )

        # --- pages ---
        added_page_ids = pages_b - pages_a
        removed_page_ids = pages_a - pages_b
        common_page_ids = pages_a & pages_b

        pages_added: list[str] = []
        pages_removed: list[str] = []
        pages_modified: list[str] = []

        for pid in sorted(added_page_ids):
            name = rb.page_name(pid)
            pages_added.append(name)
            changes.append(
                DiffItem(
                    category="page",
                    change_type="added",
                    path=f"pages/{pid}",
                    details={"page_name": name},
                )
            )

        for pid in sorted(removed_page_ids):
            name = ra.page_name(pid)
            pages_removed.append(name)
            changes.append(
                DiffItem(
                    category="page",
                    change_type="removed",
                    path=f"pages/{pid}",
                    details={"page_name": name},
                )
            )

        for pid in sorted(common_page_ids):
            page_changed = False
            name_b = rb.page_name(pid)
            page_name = name_b  # Use current name for display

            # Page-level property changes
            pdata_a = ra.page_jsons.get(pid, {})
            pdata_b = rb.page_jsons.get(pid, {})
            for prop in ("displayName", "width", "height", "visibility", "displayOption"):
                val_a = pdata_a.get(prop)
                val_b = pdata_b.get(prop)
                if val_a != val_b:
                    page_changed = True
                    changes.append(
                        DiffItem(
                            category="page",
                            change_type="modified",
                            path=f"pages/{pid}/{prop}",
                            details={"page_name": page_name, "a": val_a, "b": val_b},
                        )
                    )

            # Visual changes within page
            vids_a = set(ra.visual_ids(pid))
            vids_b = set(rb.visual_ids(pid))

            for vid in sorted(vids_b - vids_a):
                page_changed = True
                vdata = rb.visual_json(pid, vid)
                vtype = vdata.get("visual", {}).get("visualType", "unknown")
                changes.append(
                    DiffItem(
                        category="visual",
                        change_type="added",
                        path=f"pages/{pid}/visuals/{vid}",
                        details={"page_name": page_name, "visual_type": vtype},
                    )
                )

            for vid in sorted(vids_a - vids_b):
                page_changed = True
                vdata = ra.visual_json(pid, vid)
                vtype = vdata.get("visual", {}).get("visualType", "unknown")
                changes.append(
                    DiffItem(
                        category="visual",
                        change_type="removed",
                        path=f"pages/{pid}/visuals/{vid}",
                        details={"page_name": page_name, "visual_type": vtype},
                    )
                )

            for vid in sorted(vids_a & vids_b):
                vdata_a = ra.visual_json(pid, vid)
                vdata_b = rb.visual_json(pid, vid)
                if vdata_a != vdata_b:
                    page_changed = True
                    vtype_a = vdata_a.get("visual", {}).get("visualType", "unknown")
                    vtype_b = vdata_b.get("visual", {}).get("visualType", "unknown")
                    detail: dict = {
                        "page_name": page_name,
                        "visual_type": vtype_b,
                    }
                    if vtype_a != vtype_b:
                        detail["visual_type_was"] = vtype_a

                    # Detect specific sub-changes
                    sub_changes: list[str] = []
                    vobj_a = vdata_a.get("visual", {})
                    vobj_b = vdata_b.get("visual", {})
                    if vobj_a.get("query") != vobj_b.get("query"):
                        sub_changes.append("query")
                    if vobj_a.get("objects") != vobj_b.get("objects"):
                        sub_changes.append("objects")
                    if vdata_a.get("position") != vdata_b.get("position"):
                        sub_changes.append("position")
                    if vdata_a.get("filterConfig") != vdata_b.get("filterConfig"):
                        sub_changes.append("filterConfig")
                    if vobj_a.get("slicing") != vobj_b.get("slicing"):
                        sub_changes.append("slicing")
                    if sub_changes:
                        detail["changed_sections"] = sub_changes

                    changes.append(
                        DiffItem(
                            category="visual",
                            change_type="modified",
                            path=f"pages/{pid}/visuals/{vid}",
                            details=detail,
                        )
                    )

            if page_changed:
                pages_modified.append(page_name)

        # --- page-level filter changes (for common pages) ---
        for pid in sorted(common_page_ids):
            pdata_a = ra.page_jsons.get(pid, {})
            pdata_b = rb.page_jsons.get(pid, {})
            fc_a = pdata_a.get("filterConfig", {})
            fc_b = pdata_b.get("filterConfig", {})
            if fc_a != fc_b:
                page_name = rb.page_name(pid)
                changes.append(
                    DiffItem(
                        category="filter",
                        change_type="modified",
                        path=f"pages/{pid}/filterConfig",
                        details={"page_name": page_name},
                    )
                )

        # --- report-level filters ---
        if not page_name_or_id:
            rf_a = ra.report_filters_raw()
            rf_b = rb.report_filters_raw()
            if rf_a != rf_b:
                changes.append(
                    DiffItem(
                        category="filter",
                        change_type="modified",
                        path="report.json/filterConfig",
                        details={"a_count": len(rf_a), "b_count": len(rf_b)},
                    )
                )

        # --- bookmarks ---
        if not page_name_or_id:
            bm_a = ra.bookmarks_json.get("items", [])
            bm_b = rb.bookmarks_json.get("items", [])
            bm_names_a = {b.get("name", "") for b in bm_a}
            bm_names_b = {b.get("name", "") for b in bm_b}

            for bid in sorted(bm_names_b - bm_names_a):
                display = next(
                    (b.get("displayName", bid) for b in bm_b if b.get("name") == bid),
                    bid,
                )
                changes.append(
                    DiffItem(
                        category="bookmark",
                        change_type="added",
                        path=f"bookmarks/{bid}",
                        details={"display_name": display},
                    )
                )
            for bid in sorted(bm_names_a - bm_names_b):
                display = next(
                    (b.get("displayName", bid) for b in bm_a if b.get("name") == bid),
                    bid,
                )
                changes.append(
                    DiffItem(
                        category="bookmark",
                        change_type="removed",
                        path=f"bookmarks/{bid}",
                        details={"display_name": display},
                    )
                )

        return DiffResults(
            report_a=str(Path(report_a).name),
            report_b=str(Path(report_b).name),
            total_changes=len(changes),
            pages_added=pages_added,
            pages_removed=pages_removed,
            pages_modified=pages_modified,
            changes=changes,
        )

    # ------------------------------------------------------------------
    # measure-diff — compare measure usage between two reports
    # ------------------------------------------------------------------

    @classmethod
    def measure_diff(
        cls,
        report_a: str | Path,
        report_b: str | Path,
        *,
        exclude_hidden: bool = False,
        page_name_or_id: str | None = None,
    ) -> MeasureDiffResults:
        """Compare measure usage between two PBIR reports, grouped by page.

        For each page, identifies which measures were added or removed
        relative to *report_a*.  Also provides a global summary of all
        distinct measure references across the entire report.

        Args:
            report_a: Path to the first ``*.Report`` folder (e.g. dev).
            report_b: Path to the second ``*.Report`` folder (e.g. prod).
            exclude_hidden: Exclude hidden pages from comparison.

        Returns:
            :class:`MeasureDiffResults` with per-page measure changes.
        """
        analyzer_a = cls(report_a, exclude_hidden=exclude_hidden)
        analyzer_b = cls(report_b, exclude_hidden=exclude_hidden)

        target_name_a = None
        target_name_b = None
        if page_name_or_id:
            pid_a = analyzer_a.reader.find_page_id(page_name_or_id)
            if pid_a:
                target_name_a = analyzer_a.reader.page_name(pid_a)
            pid_b = analyzer_b.reader.find_page_id(page_name_or_id)
            if pid_b:
                target_name_b = analyzer_b.reader.page_name(pid_b)

        deps_a = analyzer_a.analyze()
        deps_b = analyzer_b.analyze()

        def _page_measures(deps_data: dict) -> dict[str, set[str]]:
            """Extract {page_name: set(Table[Measure])} from deps output."""
            result: dict[str, set[str]] = {}
            for page in deps_data.get("pages", []):
                pname = page["page_name"]
                measures: set[str] = set()
                for vis in page.get("visuals", []):
                    for dep in vis.get("dependencies", []):
                        if dep["type"] == "measure":
                            measures.add(f"{dep['table']}[{dep['name']}]")
                result[pname] = measures
            return result

        measures_a = _page_measures(deps_a)
        measures_b = _page_measures(deps_b)

        if page_name_or_id:
            # Drop measures from irrelevant pages
            if target_name_a:
                measures_a = {target_name_a: measures_a.get(target_name_a, set())}
            else:
                measures_a = {}
            if target_name_b:
                measures_b = {target_name_b: measures_b.get(target_name_b, set())}
            else:
                measures_b = {}

        all_pages = sorted(set(measures_a.keys()) | set(measures_b.keys()))
        page_diffs: list[PageMeasureDiff] = []
        global_a: set[str] = set()
        global_b: set[str] = set()

        for pname in all_pages:
            m_a = measures_a.get(pname, set())
            m_b = measures_b.get(pname, set())
            global_a |= m_a
            global_b |= m_b

            added = sorted(m_b - m_a)
            removed = sorted(m_a - m_b)
            unchanged = sorted(m_a & m_b)

            if added or removed:
                page_diffs.append(
                    PageMeasureDiff(
                        page_name=pname,
                        measures_added=added,
                        measures_removed=removed,
                        measures_unchanged=unchanged,
                    )
                )

        global_added = sorted(global_b - global_a)
        global_removed = sorted(global_a - global_b)

        return MeasureDiffResults(
            report_a=str(Path(report_a).name),
            report_b=str(Path(report_b).name),
            total_measures_a=len(global_a),
            total_measures_b=len(global_b),
            measures_added=len(global_added),
            measures_removed=len(global_removed),
            pages=page_diffs,
            global_added=global_added,
            global_removed=global_removed,
        )

    # ------------------------------------------------------------------
    # impact — cross-reference semantic model measures against reports
    # ------------------------------------------------------------------

    @classmethod
    def impact(
        cls,
        model_path: str | Path,
        report_paths: Sequence[str | Path] | None = None,
        *,
        root: str | Path | None = None,
        measure_name: str | None = None,
        exclude_hidden: bool = False,
    ) -> ImpactResults:
        """Cross-reference a semantic model's measures against PBIR reports.

        For every measure defined in the TMDL semantic model, find all
        report visuals that reference it.  Produces:

        * **Dead measures** — defined in the model but unused by any report.
        * **Used measures** — with per-report, per-page, per-visual locations.
        * **Shared measures** — referenced by two or more reports.

        Reports can be provided explicitly via *report_paths*, or discovered
        automatically by searching *root* (or the model's parent directory)
        for ``*.Report`` folders whose ``definition.pbir`` points to the
        same semantic model.

        Args:
            model_path: Path to the ``*.SemanticModel`` folder.
            report_paths: Explicit list of ``*.Report`` folders to scan.
            root: Root directory to search for reports. Defaults to the
                  parent of *model_path*.
            measure_name: If given, restrict output to this single
                          ``Table[Measure]`` qualified name.
            exclude_hidden: Exclude hidden report pages.

        Returns:
            :class:`ImpactResults` with full measure-to-report mapping.
        """
        model_path = Path(model_path)
        model = parse_tmdl_model(model_path)

        # Resolve report paths -----------------------------------------
        if report_paths:
            resolved_reports = [Path(p) for p in report_paths]
        else:
            search_root = Path(root) if root else model_path.parent
            resolved_reports = cls.discover_linked_reports(search_root, model_path)

        # Extract measure references from each report ------------------
        # Structure: {qualified_name: [MeasureReference, ...]}
        refs: dict[str, list[MeasureReference]] = {}

        for rpath in resolved_reports:
            reader = ReportReader(rpath)
            if not reader.is_pbir:
                logger.info("Skipping non-PBIR report: %s", rpath)
                continue
            analyzer = cls(rpath, exclude_hidden=exclude_hidden)
            report_name = rpath.name

            for page_id in analyzer._visible_page_ids():
                page_name = reader.page_name(page_id)
                for vid in reader.visual_ids(page_id):
                    vdata = reader.visual_json(page_id, vid)
                    if not vdata:
                        continue
                    vtype, deps = analyzer._analyze_visual_data(vdata)
                    for dep in deps:
                        if dep.type != "measure":
                            continue
                        qname = f"{dep.table}[{dep.name}]"
                        ref = MeasureReference(
                            report_path=str(rpath),
                            report_name=report_name,
                            page_name=page_name,
                            visual_id=vid,
                            visual_type=vtype,
                            usage=dep.usage,
                        )
                        refs.setdefault(qname, []).append(ref)

        # Extract DAX measure dependencies -----------------------------
        measure_names = {m.name.lower(): m for m in model.measures}
        for m in model.measures:
            expr = m.expression
            if not expr:
                continue
            matches = set(re.findall(r"\[([^\]]+)\]", expr))
            for match in matches:
                match_lower = match.lower()
                if match_lower in measure_names and match_lower != m.name.lower():
                    target = measure_names[match_lower]
                    ref = MeasureReference(
                        report_path=str(model.model_path),
                        report_name="Semantic Model",
                        page_name="DAX Expression",
                        visual_id=m.qualified_name,  # Use qual name as visual ID
                        visual_type="measure",
                        usage="dax",
                    )
                    refs.setdefault(target.qualified_name, []).append(ref)

        # Build per-measure impact entries -----------------------------
        measures_out: list[MeasureImpact] = []
        dead_names: list[str] = []
        shared_names: list[str] = []

        for tmdl_m in model.measures:
            qname = tmdl_m.qualified_name
            if measure_name:
                mn_lower = measure_name.lower()
                if mn_lower != qname.lower() and mn_lower != tmdl_m.name.lower():
                    continue
            measure_refs = refs.get(qname, [])
            report_set = {r.report_name for r in measure_refs}
            status = "used" if measure_refs else "dead"

            mi = MeasureImpact(
                name=tmdl_m.name,
                table=tmdl_m.table,
                display_folder=tmdl_m.display_folder,
                description=tmdl_m.description,
                status=status,
                reference_count=len(measure_refs),
                report_count=len(report_set),
                references=measure_refs,
            )
            measures_out.append(mi)

            if status == "dead":
                dead_names.append(qname)
            if len(report_set) >= 2:
                shared_names.append(qname)

        # Also flag measures referenced in reports but NOT in the model
        # (could indicate stale references or renamed measures)
        model_qnames = model.qualified_names()
        for qname, measure_refs in refs.items():
            if qname not in model_qnames:
                # Orphaned reference — measure may have been deleted/renamed
                table, name = _split_qualified(qname)
                if measure_name:
                    mn_lower = measure_name.lower()
                    if mn_lower != qname.lower() and mn_lower != name.lower():
                        continue

                report_set = {r.report_name for r in measure_refs}
                mi = MeasureImpact(
                    name=name,
                    table=table,
                    status="orphaned",
                    reference_count=len(measure_refs),
                    report_count=len(report_set),
                    references=measure_refs,
                )
                measures_out.append(mi)

        used_count = sum(1 for m in measures_out if m.status == "used")
        dead_count = sum(1 for m in measures_out if m.status == "dead")

        return ImpactResults(
            model_path=str(model_path.name),
            report_paths=[str(p.name) for p in resolved_reports],
            total_measures=model.measure_count,
            used_measures=used_count,
            dead_measures=dead_count,
            shared_measures=len(shared_names),
            reports_scanned=len(resolved_reports),
            measures=measures_out,
            dead_measure_names=sorted(dead_names),
            shared_measure_names=sorted(shared_names),
        )

    @classmethod
    def discover_linked_reports(
        cls,
        root: Path,
        model_path: Path,
    ) -> list[Path]:
        """Find ``*.Report`` folders that reference *model_path*.

        Resolves the ``datasetReference.byPath.path`` in
        ``definition.pbir`` relative to each report and checks whether
        it resolves to *model_path*.
        """
        reports: list[Path] = []
        model_resolved = model_path.resolve()

        for rpath in cls.discover_reports(root):
            reader = ReportReader(rpath)
            sm_ref = reader.semantic_model_path

            if sm_ref:
                # Resolve relative path (e.g. "../Model.SemanticModel")
                resolved = (rpath / sm_ref).resolve()
                if resolved == model_resolved:
                    reports.append(rpath)

                    # Log risk if environments mismatch based on local directory names
                    report_parts = [p.lower() for p in rpath.parts[:-1]]
                    is_rep_dev = any(re.search(r"\bdev\b", p) for p in report_parts)
                    is_rep_prod = not is_rep_dev

                    model_parts = [p.lower() for p in model_path.parts[:-1]]
                    is_mod_dev = any(re.search(r"\bdev\b", p) for p in model_parts)
                    is_mod_prod = not is_mod_dev

                    if is_rep_prod and is_mod_dev:
                        logger.warning(
                            "RISK: Report in Prod directory is connected to a Dev semantic model via byPath: %s",
                            rpath,
                        )
                    elif is_rep_dev and is_mod_prod:
                        logger.warning(
                            "RISK: Report in Dev directory is connected to a Prod semantic model via byPath: %s",
                            rpath,
                        )

            else:
                # Handle byConnection for cross-workspace reports
                w_name, c_name = reader.semantic_model_connection
                if c_name and c_name.lower() == model_path.stem.lower():
                    # Validate Dev vs Prod lineage
                    w_name_lower = (w_name or "").lower().strip()
                    # Rule: if ending with dev, it is dev. Otherwise Prod.
                    is_conn_dev = w_name_lower.endswith("dev")
                    is_conn_prod = not is_conn_dev if w_name_lower else False

                    # Check the target model's directory path for 'dev' or 'prod'
                    model_parts = [p.lower() for p in model_path.parts[:-1]]
                    is_model_dev = any(re.search(r"\bdev\b", p) for p in model_parts)
                    is_model_prod = not is_model_dev

                    if is_conn_dev and is_model_prod:
                        continue  # Mismatch: Report targets Dev workspace, analyzing Prod model
                    if is_conn_prod and is_model_dev:
                        continue  # Mismatch: Report targets Prod workspace, analyzing Dev model

                    reports.append(rpath)

                    # Log risk if environments mismatch based on report local dir vs connection target
                    report_parts = [p.lower() for p in rpath.parts[:-1]]
                    is_rep_dev = any(re.search(r"\bdev\b", p) for p in report_parts)
                    is_rep_prod = not is_rep_dev

                    if is_rep_prod and is_conn_dev:
                        logger.warning(
                            "RISK: Report in Prod directory is connected to a Dev semantic model via byConnection: %s",
                            rpath,
                        )
                    elif is_rep_dev and is_conn_prod:
                        logger.warning(
                            "RISK: Report in Dev directory is connected to a Prod semantic model via byConnection: %s",
                            rpath,
                        )

        return reports

    # ------------------------------------------------------------------
    # batch — run a subcommand across all .Report folders
    # ------------------------------------------------------------------

    @staticmethod
    def discover_reports(root: str | Path) -> list[Path]:
        """Find all ``*.Report`` directories under *root*.

        Walks up to 6 levels deep to match typical workspace layouts.

        Args:
            root: Directory to search recursively.

        Returns:
            Sorted list of ``*.Report`` folder paths.
        """
        root = Path(root)
        reports: list[Path] = []
        for p in sorted(root.rglob("*.Report")):
            if p.is_dir():
                reports.append(p)
        return reports

    @classmethod
    def batch(
        cls,
        root: str | Path,
        subcommand: str,
        *,
        subcommand_args: dict | None = None,
        exclude_hidden: bool = False,
    ) -> BatchResults:
        """Run a subcommand across all ``.Report`` folders in *root*.

        Legacy reports (without ``definition/``) are logged as skipped
        and included in the results with ``is_pbir=False``.

        Args:
            root: Directory to scan for ``*.Report`` folders.
            subcommand: Name of the subcommand to run per report
                        (``deps``, ``summary``, ``search``, ``page``,
                        ``filters``, ``bookmarks``, ``layout``).
            subcommand_args: Extra keyword arguments forwarded to the
                             subcommand method (e.g. ``table`` for search).

        Returns:
            :class:`BatchResults` aggregating all per-report results.
        """
        if subcommand_args is None:
            subcommand_args = {}

        root = Path(root)
        discovered = cls.discover_reports(root)
        entries: list[BatchEntry] = []
        pbir_count = 0
        legacy_count = 0
        succeeded = 0
        failed = 0

        method_map = {
            "deps": lambda a, kw: a.analyze(),
            "summary": lambda a, kw: to_dict(a.summary()),
            "search": lambda a, kw: to_dict(a.search(**kw)),
            "filters": lambda a, kw: to_dict(a.filters()),
            "bookmarks": lambda a, kw: to_dict(a.bookmarks()),
            "layout": lambda a, kw: to_dict(a.layout(**kw)),
            "page": lambda a, kw: to_dict(a.page_detail(kw.get("name_or_id", ""))),
        }

        for report_path in discovered:
            reader = ReportReader(report_path)
            name = report_path.name

            if not reader.is_pbir:
                legacy_count += 1
                entries.append(
                    BatchEntry(
                        report_path=str(report_path),
                        report_name=name,
                        is_pbir=False,
                        error=(
                            "Legacy format — convert to enhanced PBIR "
                            "(Power BI Enhanced Report) format to analyze."
                        ),
                    )
                )
                continue

            pbir_count += 1
            try:
                analyzer = cls(report_path, exclude_hidden=exclude_hidden)
                runner = method_map.get(subcommand)
                if runner is None:
                    entries.append(
                        BatchEntry(
                            report_path=str(report_path),
                            report_name=name,
                            error=f"Unknown subcommand: {subcommand}",
                        )
                    )
                    failed += 1
                    continue
                result = runner(analyzer, subcommand_args)
                entries.append(
                    BatchEntry(
                        report_path=str(report_path),
                        report_name=name,
                        result=result,
                    )
                )
                succeeded += 1
            except Exception as exc:
                logger.warning("Error analyzing %s: %s", report_path, exc)
                entries.append(
                    BatchEntry(
                        report_path=str(report_path),
                        report_name=name,
                        error=str(exc),
                    )
                )
                failed += 1

        return BatchResults(
            root_path=str(root),
            subcommand=subcommand,
            total_reports=len(discovered),
            pbir_reports=pbir_count,
            legacy_reports=legacy_count,
            succeeded=succeeded,
            failed=failed,
            entries=entries,
        )

    # ------------------------------------------------------------------
    # Filter parsing helper
    # ------------------------------------------------------------------

    def _parse_filters_raw(
        self,
        raw_filters: list[dict],
        level: str,
        *,
        page_name: str | None = None,
        page_id: str | None = None,
        visual_id: str | None = None,
    ) -> list[FilterInfo]:
        """Parse raw filter JSON into :class:`FilterInfo` instances.

        Args:
            raw_filters: List of filter dicts from ``filterConfig.filters``.
            level: Filter level (``'report'``, ``'page'``, ``'visual'``).
            page_name: Optional page display name.
            page_id: Optional page folder ID.
            visual_id: Optional visual folder ID.

        Returns:
            List of :class:`FilterInfo` objects.
        """
        results: list[FilterInfo] = []
        for f in raw_filters:
            field_expr = f.get("field", {})
            entity, prop = self.extract_entity_property(field_expr)
            if entity is None and prop is None:
                # Try deeper parsing
                table, name, _ = self.parse_field_expression(field_expr)
                entity = table
                prop = name
            if entity or prop:
                is_hidden = f.get("isHiddenInViewMode")
                is_locked = f.get("isLockedInViewMode")
                results.append(
                    FilterInfo(
                        level=level,
                        entity=entity or "",
                        property=prop or "",
                        filter_type=f.get("type"),
                        page_name=page_name,
                        page_id=page_id,
                        visual_id=visual_id,
                        is_hidden=is_hidden if is_hidden else None,
                        is_locked=is_locked if is_locked else None,
                    )
                )
        return results

    @classmethod
    def model_diff(
        cls,
        model_a_path: str | Path,
        model_b_path: str | Path,
        element_type: str | None = None,
        file_filter: str | None = None,
    ) -> dict:
        """Calculate a semantic diff between two TMDL models.

        Uses normalization to ignore arbitrary block reordering and common
        environment-specific differences (UUIDs, endpoints).

        Args:
            element_type: If provided, restrict diff output to blocks of this
                type only (e.g. 'measure', 'column', 'partition', 'relationship',
                'expression', 'tablePermission', 'role').
            file_filter: If provided, only diff TMDL files whose relative path
                contains this string (e.g. 'Sustainability', 'roles/', 'expressions').
        """
        import difflib

        from pbi_dependency_analyzer.tmdl_normalizer import get_normalized_blocks

        path_a = Path(model_a_path).resolve()
        path_b = Path(model_b_path).resolve()

        def_a = path_a / "definition"
        def_b = path_b / "definition"

        if not def_a.exists():
            raise ValueError(f"Not a TMDL model: {path_a}")
        if not def_b.exists():
            raise ValueError(f"Not a TMDL model: {path_b}")

        def _get_files(base_dir: Path) -> dict[str, Path]:
            # Recursively find all .tmdl files except those in a 'cultures' directory
            return {
                p.relative_to(base_dir).as_posix(): p
                for p in base_dir.rglob("*.tmdl")
                if "cultures" not in p.parts
            }

        a_files = _get_files(def_a)
        b_files = _get_files(def_b)

        all_files = sorted(set(a_files.keys()) | set(b_files.keys()))

        # Normalise filter inputs
        _file_filter = file_filter.lower() if file_filter else None
        _element_type = element_type.lower() if element_type else None

        diff_output = []

        for name in all_files:
            if _file_filter and _file_filter not in name.lower():
                continue

            if name not in a_files:
                diff_output.append(f"File added: {name}")
                continue
            if name not in b_files:
                diff_output.append(f"File removed: {name}")
                continue

            content_a = a_files[name].read_text(encoding="utf-8")
            content_b = b_files[name].read_text(encoding="utf-8")

            blocks_a = get_normalized_blocks(content_a)
            blocks_b = get_normalized_blocks(content_b)

            if blocks_a == blocks_b:
                continue

            all_keys = sorted(set(blocks_a.keys()) | set(blocks_b.keys()))
            for key in all_keys:
                # Apply element_type filter: key format is "type [name]" or "Header"
                if _element_type:
                    key_type = key.split(" ")[0].lower()
                    if key_type != _element_type:
                        continue

                text_a = blocks_a[key] if key in blocks_a else ""
                text_b = blocks_b[key] if key in blocks_b else ""

                if text_a == text_b:
                    continue

                import re

                def _squash_ws(t: str) -> str:
                    t = t.replace("#(lf)", " ").replace("#(cr)", " ").replace("#(tab)", " ")
                    return re.sub(r"\s+", " ", t).strip()

                if _squash_ws(text_a) == _squash_ws(text_b):
                    continue

                lines_a = text_a.splitlines() if text_a else []
                lines_b = text_b.splitlines() if text_b else []

                if True:
                    header_str = "" if key == "Header" else f" [{key}]"
                    from_file = f"a/.../{name}{header_str}" if lines_a else "/dev/null"
                    to_file = f"b/.../{name}{header_str}" if lines_b else "/dev/null"

                    udiff = list(
                        difflib.unified_diff(
                            lines_a, lines_b, fromfile=from_file, tofile=to_file, lineterm=""
                        )
                    )
                    if udiff:
                        diff_output.extend(udiff)

        return {
            "model_a": path_a.name,
            "model_b": path_b.name,
            "diff_lines": diff_output,
            "has_differences": len(diff_output) > 0,
            "filter_element_type": element_type,
            "filter_file": file_filter,
        }
