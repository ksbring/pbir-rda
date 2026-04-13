# Power BI Report Dependency Analyzer — Agent Instructions

This document provides instructions for LLM Agents on how to interact with the Power BI Report Dependency Analyzer tools.

## RDA MCP Server (Preferred)

When the RDA MCP server is running, prefer MCP tools (prefixed `rda_`) over the CLI. MCP avoids shell/path issues and returns structured data directly.

| MCP Tool | Equivalent CLI | Purpose |
|----------|---------------|---------|
| `rda_discover` | --- | Find `*.Report` folders under a directory |
| `rda_summary` | `summary` | Page count, visual types, bookmarks, semantic model ref, theme |
| `rda_deps` | `deps` | Per-visual dependencies (table, name, type, usage) |
| `rda_search` | `search` | Find visuals by table, measure, column, or visual type |
| `rda_page_detail` | `page` | Full detail for one page (visuals, positions, deps, filters) |
| `rda_filters` | `filters` | All filters at report/page/visual level |
| `rda_bookmarks` | `bookmarks` | Bookmark tree with groups, children, targets |
| `rda_layout` | `layout` | Visual positions (x/y/w/h) per page |
| `rda_batch` | `batch` | Run any subcommand across all `*.Report` folders under a root |
| `rda_report_diff` | --- | Dynamic structural comparison of two reports that adapts output verbosity based on diff size |
| `rda_model_diff` | --- | Smart semantic diff between two TMDL models. Normalizes UUIDs, ignores arbitrary reordering, and suppresses pure formatting/whitespace differences. |
| --- | `diff` | Structural comparison of two reports (*.Report only) |
| --- | `measure-diff` | Compare measures between two PBIR report versions |
| `rda_impact` | `impact` | Cross-reference semantic model measures against PBIR reports |
| `rda_model_measures` | `model-measures` | List all measures defined in a TMDL semantic model |
| `rda_linked_reports` | `linked` | Find all `*.Report` folders that link to a model |

All MCP tools accept `format` (`json`, `text`, `markdown`) and `exclude_hidden` (boolean) parameters. The diff tools also accept a `page_name_or_id` (string) parameter to isolate the comparison to a specific page.

## pbir-rda CLI (Fallback)

If the MCP server is not available, use the CLI.

**Important:** Use the `--project` flag when running from a different working directory to ensure `uv` activates the correct virtual environment.

```bash
uv run --project ~/repos/pbir-rda pbir-rda [--format json|text|markdown] [--compact] [--exclude-hidden] <subcommand> <report> [output]
```

### Dependency Grouping Strategies

For generating documentation or comparisons, use the `group_by` parameter:

- `group_by="page"`: Collapse visuals and provide a clean list of measures/columns per page.
- `group_by="report"`: Flat mapping of what tables/measures the report uses in total. Combine with `rda_batch` to efficiently extract dependencies for every report in a workspace without exceeding token context windows.
