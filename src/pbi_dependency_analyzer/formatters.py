"""
Output formatters for the Power BI Report Dependency Analyzer.

Provides ``text`` and ``markdown`` renderers for each subcommand's
output dict.  The ``json`` format is handled directly by the CLI
and does not route through this module.
"""

from __future__ import annotations

import re

# ------------------------------------------------------------------
# Public API
# ------------------------------------------------------------------


def format_output(data: dict, fmt: str) -> str:
    """Render *data* in the requested format.

    Args:
        data: Serializable dict produced by a subcommand handler.
        fmt: ``'text'`` or ``'markdown'``.

    Returns:
        Formatted string ready to write to stdout or a file.
    """
    command = data.get("command", "")
    renderer = _RENDERERS.get(command, _render_generic)
    if fmt == "markdown":
        return renderer(data, markdown=True)
    return renderer(data, markdown=False)


# ------------------------------------------------------------------
# Per-command renderers
# ------------------------------------------------------------------


def _render_deps(data: dict, *, markdown: bool = False) -> str:
    lines: list[str] = []
    report = data.get("report_path", "")

    if markdown:
        lines.append(f"# Dependencies: {report}")
        lines.append("")

        # Check if this is a report-level grouping
        if "dependencies" in data and "pages" not in data:
            lines.append("## Report-Level Dependencies")
            lines.append("")
            lines.append("| Table | Name | Kind |")
            lines.append("|-------|------|------|")
            for dep in data.get("dependencies", []):
                lines.append(
                    f"| {dep.get('table', '-')} | {dep.get('name', '-')} | {dep.get('type', '-')} |"
                )
            lines.append("")
        else:
            total = data.get("total_pages_analyzed", 0)
            with_deps = data.get("pages_with_dependencies", 0)
            lines.append(f"**Pages analyzed:** {total}  ")
            lines.append(f"**Pages with dependencies:** {with_deps}")
            lines.append("")
            for page in data.get("pages", []):
                lines.append(f"## {page['page_name']}")
                lines.append("")

                # Check if this is a page-level grouping (no visuals)
                if "dependencies" in page and "visuals" not in page:
                    lines.append("| Table | Name | Kind |")
                    lines.append("|-------|------|------|")
                    for dep in page.get("dependencies", []):
                        lines.append(
                            f"| {dep.get('table', '-')} | {dep.get('name', '-')} | {dep.get('type', '-')} |"
                        )
                else:
                    lines.append("| Visual | Type | Table | Name | Kind | Usage |")
                    lines.append("|--------|------|-------|------|------|-------|")
                    for vis in page.get("visuals", []):
                        for dep in vis.get("dependencies", []):
                            lines.append(
                                f"| {vis['visual_id'][:8]}... | {vis['visual_type']} "
                                f"| {dep['table']} | {dep['name']} "
                                f"| {dep['type']} | {dep['usage']} |"
                            )
                lines.append("")
    else:
        lines.append(f"Dependencies: {report}")

        if "dependencies" in data and "pages" not in data:
            lines.append("")
            for dep in data.get("dependencies", []):
                lines.append(
                    f"  {dep.get('table', '-')}.{dep.get('name', '-')} ({dep.get('type', '-')})"
                )
            lines.append("")
        else:
            total = data.get("total_pages_analyzed", 0)
            with_deps = data.get("pages_with_dependencies", 0)
            lines.append(f"Pages analyzed: {total}")
            lines.append(f"Pages with dependencies: {with_deps}")
            lines.append("")
            for page in data.get("pages", []):
                lines.append(f"  {page['page_name']}")

                if "dependencies" in page and "visuals" not in page:
                    for dep in page.get("dependencies", []):
                        lines.append(
                            f"    {dep.get('table', '-')}.{dep.get('name', '-')} ({dep.get('type', '-')})"
                        )
                else:
                    for vis in page.get("visuals", []):
                        for dep in vis.get("dependencies", []):
                            lines.append(
                                f"    {vis['visual_type']:20s} "
                                f"{dep['table']}.{dep['name']} ({dep['type']}, {dep['usage']})"
                            )
                lines.append("")
    return "\n".join(lines)


def _render_summary(data: dict, *, markdown: bool = False) -> str:
    lines: list[str] = []
    name = data.get("report_name", data.get("report_path", ""))

    if markdown:
        lines.append(f"# Report Summary: {name}")
        lines.append("")
        if data.get("semantic_model"):
            lines.append(f"**Semantic model:** `{data['semantic_model']}`  ")
        if data.get("theme"):
            lines.append(f"**Theme:** `{data['theme']}`  ")
        lines.append(f"**Pages:** {data.get('page_count', 0)}  ")
        lines.append(f"**Visuals:** {data.get('visual_count', 0)}  ")
        lines.append(f"**Bookmarks:** {data.get('bookmark_count', 0)}")
        lines.append("")

        # Visual types
        vt = data.get("visual_types", {})
        if vt:
            lines.append("### Visual Types")
            lines.append("")
            lines.append("| Type | Count |")
            lines.append("|------|-------|")
            for t, c in sorted(vt.items(), key=lambda x: -x[1]):
                lines.append(f"| {t} | {c} |")
            lines.append("")

        # Pages
        pages = data.get("pages", [])
        if pages:
            lines.append("### Pages")
            lines.append("")
            lines.append("| # | Name | Visuals | Hidden |")
            lines.append("|---|------|---------|--------|")
            for i, p in enumerate(pages, 1):
                hidden = "yes" if p.get("hidden") else ""
                lines.append(f"| {i} | {p['page_name']} | {p.get('visual_count', 0)} | {hidden} |")
            lines.append("")
    else:
        lines.append(f"Report: {name}")
        if data.get("semantic_model"):
            lines.append(f"Semantic model: {data['semantic_model']}")
        if data.get("theme"):
            lines.append(f"Theme: {data['theme']}")
        lines.append(
            f"Pages: {data.get('page_count', 0)} | "
            f"Visuals: {data.get('visual_count', 0)} | "
            f"Bookmarks: {data.get('bookmark_count', 0)}"
        )
        lines.append("")
        for p in data.get("pages", []):
            hidden = " [hidden]" if p.get("hidden") else ""
            lines.append(f"  {p['page_name']:40s} {p.get('visual_count', 0):3d} visuals{hidden}")
        lines.append("")
        vt = data.get("visual_types", {})
        if vt:
            lines.append("Visual types:")
            for t, c in sorted(vt.items(), key=lambda x: -x[1]):
                lines.append(f"  {t:30s} {c:4d}")
    return "\n".join(lines)


def _render_search(data: dict, *, markdown: bool = False) -> str:
    lines: list[str] = []
    query = data.get("query", {})
    total = data.get("total_matches", 0)
    query_str = ", ".join(f"{k}={v}" for k, v in query.items())

    if markdown:
        lines.append(f"# Search Results ({total} matches)")
        lines.append("")
        lines.append(f"**Query:** {query_str}")
        lines.append("")
        lines.append("| Page | Visual ID | Type | Matches |")
        lines.append("|------|-----------|------|---------|")
        for r in data.get("results", []):
            match_str = "; ".join(f"{m['table']}.{m['name']}" for m in r.get("matches", []))
            lines.append(
                f"| {r['page_name']} | {r['visual_id'][:8]}... "
                f"| {r['visual_type']} | {match_str or '-'} |"
            )
        lines.append("")
    else:
        lines.append(f"Search: {query_str} -> {total} matches")
        lines.append("")
        for r in data.get("results", []):
            match_strs = [f"{m['table']}.{m['name']}" for m in r.get("matches", [])]
            lines.append(
                f"  {r['page_name']:30s} {r['visual_type']:20s} "
                + (", ".join(match_strs) if match_strs else "")
            )
    return "\n".join(lines)


def _render_page(data: dict, *, markdown: bool = False) -> str:
    lines: list[str] = []
    name = data.get("page_name", "")
    w = data.get("width", "?")
    h = data.get("height", "?")

    if markdown:
        lines.append(f"# Page: {name}")
        lines.append("")
        lines.append(f"**Dimensions:** {w} x {h}  ")
        lines.append(f"**Visuals:** {data.get('visual_count', 0)}")
        if data.get("hidden"):
            lines.append("**Hidden:** yes")
        lines.append("")
        visuals = data.get("visuals", [])
        if visuals:
            lines.append("## Visuals")
            lines.append("")
            lines.append("| ID | Type | Position | Dependencies |")
            lines.append("|----|------|----------|--------------|")
            for v in visuals:
                pos = v.get("position", {})
                pos_str = f"({pos.get('x', 0):.0f}, {pos.get('y', 0):.0f})" if pos else "-"
                dep_str = "; ".join(f"{d['table']}.{d['name']}" for d in v.get("dependencies", []))
                lines.append(
                    f"| {v['visual_id'][:8]}... | {v['visual_type']} "
                    f"| {pos_str} | {dep_str or '-'} |"
                )
            lines.append("")
        filters = data.get("filters", [])
        if filters:
            lines.append("## Page Filters")
            lines.append("")
            for f in filters:
                lines.append(f"- {f['entity']}.{f['property']} ({f.get('filter_type', '?')})")
            lines.append("")
    else:
        hidden = " [hidden]" if data.get("hidden") else ""
        lines.append(f"Page: {name} ({w}x{h}){hidden}")
        lines.append(f"Visuals: {data.get('visual_count', 0)}")
        lines.append("")
        for v in data.get("visuals", []):
            deps = v.get("dependencies", [])
            dep_str = ", ".join(f"{d['table']}.{d['name']}" for d in deps)
            lines.append(f"  {v['visual_type']:20s} {dep_str or '(no deps)'}")
        filters = data.get("filters", [])
        if filters:
            lines.append("")
            lines.append("Filters:")
            for f in filters:
                lines.append(f"  {f['entity']}.{f['property']}")
    return "\n".join(lines)


def _render_filters(data: dict, *, markdown: bool = False) -> str:
    lines: list[str] = []
    total = data.get("total_filters", 0)

    if markdown:
        lines.append(f"# Filters ({total} total)")
        lines.append("")
        for level in ("report_filters", "page_filters", "visual_filters"):
            items = data.get(level, [])
            if not items:
                continue
            label = level.replace("_", " ").title()
            lines.append(f"## {label} ({len(items)})")
            lines.append("")
            lines.append("| Entity | Property | Type | Page | Visual |")
            lines.append("|--------|----------|------|------|--------|")
            for f in items:
                lines.append(
                    f"| {f['entity']} | {f['property']} "
                    f"| {f.get('filter_type', '-')} "
                    f"| {f.get('page_name', '-')} "
                    f"| {f.get('visual_id', '-')[:8] if f.get('visual_id') else '-'} |"
                )
            lines.append("")
    else:
        lines.append(f"Filters: {total} total")
        for level, label in [
            ("report_filters", "Report"),
            ("page_filters", "Page"),
            ("visual_filters", "Visual"),
        ]:
            items = data.get(level, [])
            if items:
                lines.append(f"  {label} ({len(items)}):")
                for f in items:
                    ctx = ""
                    if f.get("page_name"):
                        ctx += f" [{f['page_name']}]"
                    if f.get("visual_id"):
                        ctx += f" vis:{f['visual_id'][:8]}"
                    lines.append(f"    {f['entity']}.{f['property']}{ctx}")
    return "\n".join(lines)


def _render_bookmarks(data: dict, *, markdown: bool = False) -> str:
    lines: list[str] = []
    total = data.get("total_bookmarks", 0)

    if markdown:
        lines.append(f"# Bookmarks ({total})")
        lines.append("")
        groups = data.get("bookmark_groups", [])
        if groups:
            lines.append("## Groups")
            lines.append("")
            for g in groups:
                lines.append(f"- **{g['display_name']}** ({len(g.get('children', []))} children)")
            lines.append("")
        standalone = data.get("standalone_bookmarks", [])
        if standalone:
            lines.append("## Standalone")
            lines.append("")
            for b in standalone:
                targets = ", ".join(b.get("target_visuals", [])) or "-"
                lines.append(f"- {b['display_name']} -> targets: {targets}")
            lines.append("")
    else:
        lines.append(f"Bookmarks: {total}")
        for g in data.get("bookmark_groups", []):
            lines.append(f"  [group] {g['display_name']} ({len(g.get('children', []))} children)")
        for b in data.get("standalone_bookmarks", []):
            lines.append(f"  {b['display_name']}")
    return "\n".join(lines)


def _render_layout(data: dict, *, markdown: bool = False) -> str:
    lines: list[str] = []

    if markdown:
        lines.append("# Layout")
        lines.append("")
        for page in data.get("pages", []):
            w = page.get("width", "?")
            h = page.get("height", "?")
            lines.append(f"## {page['page_name']} ({w}x{h})")
            lines.append("")
            visuals = page.get("visuals", [])
            if visuals:
                lines.append("| ID | Type | X | Y | W | H | Z |")
                lines.append("|----|------|---|---|---|---|---|")
                for v in visuals:
                    lines.append(
                        f"| {v['visual_id'][:8]}... | {v['visual_type']} "
                        f"| {v.get('x', 0):.0f} | {v.get('y', 0):.0f} "
                        f"| {v.get('width', 0):.0f} | {v.get('height', 0):.0f} "
                        f"| {v.get('z', 0):.0f} |"
                    )
                lines.append("")
    else:
        for page in data.get("pages", []):
            w = page.get("width", "?")
            h = page.get("height", "?")
            lines.append(f"{page['page_name']} ({w}x{h})")
            for v in page.get("visuals", []):
                lines.append(
                    f"  {v['visual_type']:20s} "
                    f"x={v.get('x', 0):<6.0f} y={v.get('y', 0):<6.0f} "
                    f"w={v.get('width', 0):<6.0f} h={v.get('height', 0):<6.0f}"
                )
            lines.append("")
    return "\n".join(lines)


def _render_batch(data: dict, *, markdown: bool = False) -> str:
    lines: list[str] = []
    total = data.get("total_reports", 0)
    pbir = data.get("pbir_reports", 0)
    legacy = data.get("legacy_reports", 0)
    ok = data.get("succeeded", 0)
    fail = data.get("failed", 0)

    if markdown:
        lines.append(f"# Batch: {data.get('subcommand', '?')}")
        lines.append("")
        lines.append(f"**Root:** `{data.get('root_path', '')}`  ")
        lines.append(f"**Reports:** {total} ({pbir} PBIR, {legacy} legacy)  ")
        lines.append(f"**Succeeded:** {ok} | **Failed:** {fail}")
        lines.append("")
        lines.append("| Report | PBIR | Status |")
        lines.append("|--------|------|--------|")
        for e in data.get("entries", []):
            is_pbir = "yes" if e.get("is_pbir", True) else "no"
            status = "OK" if e.get("result") is not None else e.get("error", "skipped")
            lines.append(f"| {e['report_name']} | {is_pbir} | {status} |")
        lines.append("")
    else:
        lines.append(
            f"Batch {data.get('subcommand', '?')}: {total} reports ({pbir} PBIR, {legacy} legacy)"
        )
        lines.append(f"Succeeded: {ok}, Failed: {fail}")
        lines.append("")
        for e in data.get("entries", []):
            if e.get("result") is not None:
                lines.append(f"  [OK]   {e['report_name']}")
            elif not e.get("is_pbir", True):
                lines.append(f"  [SKIP] {e['report_name']} (legacy, skipped)")
            else:
                lines.append(f"  [FAIL] {e['report_name']}: {e.get('error', '?')}")
    return "\n".join(lines)


def _render_diff(data: dict, *, markdown: bool = False) -> str:
    lines: list[str] = []
    total = data.get("total_changes", 0)
    a = data.get("report_a", "")
    b = data.get("report_b", "")

    if markdown:
        lines.append(f"# Diff: {a} -> {b}")
        lines.append("")
        lines.append(f"**Total changes:** {total}")
        lines.append("")
        for heading, key in [
            ("Pages Added", "pages_added"),
            ("Pages Removed", "pages_removed"),
            ("Pages Modified", "pages_modified"),
        ]:
            items = data.get(key, [])
            if items:
                lines.append(f"### {heading}")
                lines.append("")
                for item in items:
                    lines.append(f"- {item}")
                lines.append("")
        changes = data.get("changes", [])
        if changes:
            lines.append("### Change Details")
            lines.append("")
            lines.append("| Category | Change | Path | Details |")
            lines.append("|----------|--------|------|---------|")
            for c in changes:
                details_parts = []
                for k, v in c.get("details", {}).items():
                    if isinstance(v, list):
                        details_parts.append(f"{k}: {', '.join(str(i) for i in v)}")
                    else:
                        details_parts.append(f"{k}: {v}")
                details_str = "; ".join(details_parts) if details_parts else "-"
                lines.append(
                    f"| {c['category']} | {c['change_type']} | {c['path']} | {details_str} |"
                )
            lines.append("")
    else:
        lines.append(f"Diff: {a} -> {b} ({total} changes)")
        lines.append("")
        for label, key in [
            ("Added", "pages_added"),
            ("Removed", "pages_removed"),
            ("Modified", "pages_modified"),
        ]:
            items = data.get(key, [])
            if items:
                lines.append(f"Pages {label}:")
                for item in items:
                    lines.append(f"  {item}")
                lines.append("")
        for c in data.get("changes", []):
            details = c.get("details", {})
            detail_str = ""
            if "changed_sections" in details:
                detail_str = f" [{', '.join(details['changed_sections'])}]"
            elif "page_name" in details:
                detail_str = f" ({details['page_name']})"
            lines.append(f"  {c['change_type']:10s} {c['category']:10s} {c['path']}{detail_str}")
    return "\n".join(lines)


def _render_generic(data: dict, *, markdown: bool = False) -> str:
    """Fallback renderer for unknown commands."""
    import json as _json

    return _json.dumps(data, indent=2, ensure_ascii=False)


def _render_measure_diff(data: dict, *, markdown: bool = False) -> str:
    """Render measure-diff output."""
    lines: list[str] = []
    a = data.get("report_a", "")
    b = data.get("report_b", "")
    total_a = data.get("total_measures_a", 0)
    total_b = data.get("total_measures_b", 0)
    added = data.get("measures_added", 0)
    removed = data.get("measures_removed", 0)

    if markdown:
        lines.append(f"# Measure Diff: {a} -> {b}")
        lines.append("")
        lines.append(f"**Measures in A:** {total_a} | **in B:** {total_b}  ")
        lines.append(f"**Added:** {added} | **Removed:** {removed}")
        lines.append("")

        global_added = data.get("global_added", [])
        global_removed = data.get("global_removed", [])
        if global_added:
            lines.append("## Globally Added Measures")
            lines.append("")
            for m in global_added:
                lines.append(f"- `{m}`")
            lines.append("")
        if global_removed:
            lines.append("## Globally Removed Measures")
            lines.append("")
            for m in global_removed:
                lines.append(f"- `{m}`")
            lines.append("")

        pages = data.get("pages", [])
        if pages:
            lines.append("## Per-Page Changes")
            lines.append("")
            for page in pages:
                lines.append(f"### {page['page_name']}")
                lines.append("")
                if page.get("measures_added"):
                    lines.append("**Added:**")
                    for m in page["measures_added"]:
                        lines.append(f"- `{m}`")
                if page.get("measures_removed"):
                    lines.append("**Removed:**")
                    for m in page["measures_removed"]:
                        lines.append(f"- `{m}`")
                lines.append("")
    else:
        lines.append(f"Measure diff: {a} -> {b}")
        lines.append(f"Measures in A: {total_a} | in B: {total_b}")
        lines.append(f"Added: {added} | Removed: {removed}")
        lines.append("")

        global_added = data.get("global_added", [])
        global_removed = data.get("global_removed", [])
        if global_added:
            lines.append("Globally added:")
            for m in global_added:
                lines.append(f"  + {m}")
        if global_removed:
            lines.append("Globally removed:")
            for m in global_removed:
                lines.append(f"  - {m}")
        if global_added or global_removed:
            lines.append("")

        for page in data.get("pages", []):
            lines.append(f"  {page['page_name']}")
            for m in page.get("measures_added", []):
                lines.append(f"    + {m}")
            for m in page.get("measures_removed", []):
                lines.append(f"    - {m}")
            lines.append("")
    return "\n".join(lines)


def _render_impact(data: dict, *, markdown: bool = False) -> str:
    """Render impact analysis results."""
    lines: list[str] = []
    model = data.get("model_path", "")
    total = data.get("total_measures", 0)
    used = data.get("used_measures", 0)
    dead = data.get("dead_measures", 0)
    shared = data.get("shared_measures", 0)
    scanned = data.get("reports_scanned", 0)

    if markdown:
        lines.append(f"# Impact Analysis: {model}")
        lines.append("")
        lines.append(f"**Reports scanned:** {scanned}  ")
        lines.append(f"**Total measures:** {total}  ")
        lines.append(f"**Used:** {used} | **Dead:** {dead} | **Shared:** {shared}")
        lines.append("")

        # Reports scanned
        report_paths = data.get("report_paths", [])
        if report_paths:
            lines.append("### Reports")
            lines.append("")
            for rp in report_paths:
                lines.append(f"- {rp}")
            lines.append("")

        # Dead measures
        dead_names = data.get("dead_measure_names", [])
        if dead_names:
            lines.append("### Dead Measures (not used by any report)")
            lines.append("")
            for m in dead_names:
                lines.append(f"- {m}")
            lines.append("")

        # Shared measures
        shared_names = data.get("shared_measure_names", [])
        if shared_names:
            lines.append("### Shared Measures (used by 2+ reports)")
            lines.append("")
            for m in shared_names:
                lines.append(f"- {m}")
            lines.append("")

        # Per-measure detail
        measures = data.get("measures", [])
        if measures:
            lines.append("### Measure Details")
            lines.append("")
            lines.append("| Measure | Table | Folder | Status | Refs | Reports |")
            lines.append("|---------|-------|--------|--------|------|---------|")
            for m in measures:
                name = m.get("name", "")
                table = m.get("table", "")
                folder = m.get("display_folder", "")
                status = m.get("status", "")
                ref_count = m.get("reference_count", 0)
                rpt_count = m.get("report_count", 0)
                status_icon = (
                    "dead" if status == "dead" else "orphaned" if status == "orphaned" else "used"
                )
                lines.append(
                    f"| {name} | {table} | {folder} | {status_icon} | {ref_count} | {rpt_count} |"
                )
            lines.append("")

            # Detailed references for used/orphaned measures
            used_measures = [m for m in measures if m.get("references")]
            if used_measures:
                lines.append("### Reference Details")
                lines.append("")
                for m in used_measures:
                    qname = f"{m['table']}[{m['name']}]"
                    lines.append(f"#### {qname}")
                    if m.get("description"):
                        lines.append(f"_{m['description']}_")
                    lines.append("")
                    lines.append("| Report | Page | Visual | Type | Usage |")
                    lines.append("|--------|------|--------|------|-------|")
                    for ref in m.get("references", []):
                        lines.append(
                            f"| {ref['report_name']} "
                            f"| {ref['page_name']} "
                            f"| {ref['visual_id'][:8]}... "
                            f"| {ref['visual_type']} "
                            f"| {ref['usage']} |"
                        )
                    lines.append("")
    else:
        lines.append(f"Impact Analysis: {model}")
        lines.append(f"Reports scanned: {scanned}")
        lines.append(f"Total measures: {total}")
        lines.append(f"Used: {used} | Dead: {dead} | Shared: {shared}")
        lines.append("")

        dead_names = data.get("dead_measure_names", [])
        if dead_names:
            lines.append("Dead measures:")
            for m in dead_names:
                lines.append(f"  x {m}")
            lines.append("")

        shared_names = data.get("shared_measure_names", [])
        if shared_names:
            lines.append("Shared measures:")
            for m in shared_names:
                lines.append(f"  * {m}")
            lines.append("")

        measures = data.get("measures", [])
        for m in measures:
            qname = f"{m['table']}[{m['name']}]"
            status = m.get("status", "")
            ref_count = m.get("reference_count", 0)
            folder = m.get("display_folder", "")
            folder_str = f" [{folder}]" if folder else ""
            lines.append(f"  {status:8s} {qname}{folder_str} ({ref_count} refs)")
            for ref in m.get("references", []):
                lines.append(
                    f"           -> {ref['report_name']}"
                    f" / {ref['page_name']}"
                    f" / {ref['visual_type']}"
                    f" ({ref['usage']})"
                )
        lines.append("")
    return "\n".join(lines)


def _render_report_diff_large(data: dict, *, markdown: bool = False) -> str:
    """Render a high-level summary of large structural changes."""
    lines: list[str] = []
    a = data.get("report_a", "")
    b = data.get("report_b", "")
    total = data.get("total_changes", 0)

    if markdown:
        lines.append(f"# Large Diff Summary: {a} -> {b}")
        lines.append("")
        lines.append(f"**Total structural changes:** {total} (details suppressed due to size)")
        lines.append("")
        for heading, key in [
            ("Pages Added", "pages_added"),
            ("Pages Removed", "pages_removed"),
            ("Pages Modified", "pages_modified"),
        ]:
            items = data.get(key, [])
            if items:
                lines.append(f"### {heading}")
                lines.append("")
                for item in items:
                    lines.append(f"- {item}")
                lines.append("")
    else:
        lines.append(f"Large diff summary: {a} -> {b} ({total} changes)")
        lines.append("")
        for label, key in [
            ("Added", "pages_added"),
            ("Removed", "pages_removed"),
            ("Modified", "pages_modified"),
        ]:
            items = data.get(key, [])
            if items:
                lines.append(f"Pages {label}:")
                for item in items:
                    lines.append(f"  {item}")
                lines.append("")
    return "\n".join(lines)


def _render_report_diff_medium(data: dict, *, markdown: bool = False) -> str:
    """Render measure-diff output alongside a summary of structural changes."""
    lines: list[str] = []
    a = data.get("report_a", "")
    b = data.get("report_b", "")

    if markdown:
        lines.append(f"# Medium Diff: {a} -> {b}")
        lines.append("")
        # Top-level page changes
        has_page_changes = False
        for heading, key in [
            ("Pages Added", "pages_added"),
            ("Pages Removed", "pages_removed"),
        ]:
            items = data.get(key, [])
            if items:
                has_page_changes = True
                lines.append(f"**{heading}:** {', '.join(items)}  ")
        if has_page_changes:
            lines.append("")
            lines.append("---")
            lines.append("")

        # Borrow the rest from _render_measure_diff without its main header
        measure_diff_body = _render_measure_diff(data, markdown=True)
        # Skip the "# Measure Diff..." lines
        body_lines = measure_diff_body.split("\n")[2:]
        lines.extend(body_lines)

    else:
        lines.append(f"Medium diff: {a} -> {b}")
        for label, key in [
            ("Added", "pages_added"),
            ("Removed", "pages_removed"),
        ]:
            items = data.get(key, [])
            if items:
                lines.append(f"Pages {label}: {', '.join(items)}")

        lines.append("---")
        measure_diff_body = _render_measure_diff(data, markdown=False)
        body_lines = measure_diff_body.split("\n")[1:]
        lines.extend(body_lines)

    return "\n".join(lines)


_DIFF_RAW_THRESHOLD = 80  # lines; above this, omit raw diff and show summary only


def _classify_model_diff(diff_lines: list[str]) -> dict:
    """Parse unified diff lines into a structured change summary for rendering."""
    _ELEMENT_TYPE_RE = re.compile(r" \[(\w+)\s+\[", re.IGNORECASE)
    # Extract filename from "a/.../tables/Foo.tmdl [element [Name]]" or "/dev/null"
    _FILE_RE = re.compile(r"[ab]/\.\.\./(.*?)(?:\s+\[|$)")

    files_added: list[str] = []
    files_removed: list[str] = []
    elements: list[dict] = []

    i = 0
    while i < len(diff_lines):
        line = diff_lines[i]
        if line.startswith("File added: "):
            files_added.append(line[12:].strip())
        elif line.startswith("File removed: "):
            files_removed.append(line[14:].strip())
        elif line.startswith("--- "):
            next_line = diff_lines[i + 1] if i + 1 < len(diff_lines) else ""
            from_part = line[4:].strip()
            to_part = next_line[4:].strip() if next_line.startswith("+++ ") else ""
            is_added = from_part == "/dev/null"
            is_removed = to_part == "/dev/null"
            header = to_part if is_added else from_part

            m = _ELEMENT_TYPE_RE.search(header)
            if m:
                element_type = m.group(1)
            elif "/dev/null" not in header:
                element_type = "table"  # table header change (no element suffix)
            else:
                element_type = "unknown"

            fm = _FILE_RE.search(header)
            file_name = fm.group(1).strip() if fm else "unknown"

            change = "added" if is_added else ("removed" if is_removed else "modified")
            elements.append({"type": element_type, "change": change, "file": file_name})
        i += 1

    by_type: dict[str, dict] = {}
    by_file: dict[str, dict] = {}
    for el in elements:
        t = el["type"]
        c = el["change"]
        f = el["file"]
        by_type.setdefault(t, {"added": 0, "removed": 0, "modified": 0})
        by_type[t][c] += 1
        by_file.setdefault(f, {})
        by_file[f].setdefault(t, {"added": 0, "removed": 0, "modified": 0})
        by_file[f][t][c] += 1

    return {
        "files_added": files_added,
        "files_removed": files_removed,
        "by_type": by_type,
        "by_file": by_file,
        "total_elements": len(elements) + len(files_added) + len(files_removed),
    }


def _render_model_diff(data: dict, *, markdown: bool = False) -> str:
    a_name = data.get("model_a", "Model A")
    b_name = data.get("model_b", "Model B")
    diff_lines = data.get("diff_lines", [])
    has_differences = data.get("has_differences", False)
    filter_element_type = data.get("filter_element_type")
    filter_file = data.get("filter_file")

    lines = []
    if markdown:
        lines.append(f"# Semantic Model Diff: {b_name} → {a_name}")
    else:
        lines.append(f"Semantic Model Diff: {b_name} -> {a_name}")
    lines.append("")

    # Show active filters so the agent knows what scope this covers
    active_filters = []
    if filter_element_type:
        active_filters.append(f"element_type={filter_element_type}")
    if filter_file:
        active_filters.append(f"file_filter={filter_file}")
    if active_filters:
        filter_str = ", ".join(active_filters)
        lines.append(f"> Filtered by: {filter_str}" if markdown else f"Filtered by: {filter_str}")
        lines.append("")

    if not has_differences:
        lines.append("No semantic differences found between the two models.")
        return "\n".join(lines)

    summary = _classify_model_diff(diff_lines)
    by_type = summary["by_type"]
    by_file = summary["by_file"]
    files_added = summary["files_added"]
    files_removed = summary["files_removed"]
    total_elements = summary["total_elements"]

    # Summary section
    if markdown:
        lines.append("## Change Summary")
        lines.append("")

    if files_added:
        label = "**Tables added:**" if markdown else "Tables added:"
        lines.append(f"{label} {', '.join(files_added)}")
    if files_removed:
        label = "**Tables removed:**" if markdown else "Tables removed:"
        lines.append(f"{label} {', '.join(files_removed)}")

    if by_type:
        if markdown:
            lines.append("")
            lines.append("| Element Type | Added | Removed | Modified |")
            lines.append("|---|---|---|---|")
            for etype, counts in sorted(by_type.items()):
                a = counts.get("added", 0)
                r = counts.get("removed", 0)
                m = counts.get("modified", 0)
                lines.append(f"| `{etype}` | {a} | {r} | {m} |")
        else:
            for etype, counts in sorted(by_type.items()):
                a = counts.get("added", 0)
                r = counts.get("removed", 0)
                m = counts.get("modified", 0)
                lines.append(f"  {etype}: +{a} -{r} ~{m}")

    # Per-file breakdown — helps agent decide which file to drill into
    if by_file and markdown:
        lines.append("")
        lines.append("## Changes by File")
        lines.append("")
        lines.append("| File | Element Type | Added | Removed | Modified |")
        lines.append("|---|---|---|---|---|")
        for fname in sorted(by_file.keys()):
            for etype, counts in sorted(by_file[fname].items()):
                a = counts.get("added", 0)
                r = counts.get("removed", 0)
                m = counts.get("modified", 0)
                lines.append(f"| `{fname}` | `{etype}` | {a} | {r} | {m} |")

    lines.append("")

    # Raw diff — only included when small enough to be useful
    if len(diff_lines) <= _DIFF_RAW_THRESHOLD:
        if markdown:
            lines.append("## Diff")
            lines.append("")
            lines.append("```diff")
        for dl in diff_lines:
            lines.append(dl.rstrip("\n"))
        if markdown:
            lines.append("```")
    else:
        note = (
            f"> Raw diff omitted ({len(diff_lines)} lines across {total_elements} elements). "
            "Use `format=json` to retrieve the full diff programmatically."
            if markdown
            else f"Raw diff omitted ({len(diff_lines)} lines across {total_elements} elements). "
            "Use format=json for full diff."
        )
        lines.append(note)

    return "\n".join(lines)


# ------------------------------------------------------------------
# Renderer registry
# ------------------------------------------------------------------

_RENDERERS = {
    "deps": _render_deps,
    "summary": _render_summary,
    "search": _render_search,
    "page": _render_page,
    "filters": _render_filters,
    "bookmarks": _render_bookmarks,
    "layout": _render_layout,
    "batch": _render_batch,
    "diff": _render_diff,
    "measure-diff": _render_measure_diff,
    "report-diff-medium": _render_report_diff_medium,
    "report-diff-large": _render_report_diff_large,
    "model-diff": _render_model_diff,
    "impact": _render_impact,
}
