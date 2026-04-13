# Power BI Report Dependency Analyzer (`pbir-rda`)

A Python tool to statically analyze Power BI report definitions (PBIR format) and TMDL semantic models. Extracts measure and table dependencies, report summaries, filters, bookmarks, layout, and cross-model impact — without connecting to Power BI Service or Desktop.

## Features

- **Hierarchical Analysis**: Organizes dependencies by page and visual for easy navigation
- **Usage Tracking**: Captures how each measure/column is used (values, rows, filters, text, etc.)
- **Deduplication**: Automatically removes duplicate dependencies per visual
- **Multiple Visual Types**: Supports analysis of all Power BI visual types (charts, tables, cards, slicers, etc.)
- **Impact Analysis**: Cross-references semantic model measures against reports to identify dead, used, and shared measures
- **Structural Diffing**: Compares two versions of a report or measure usage between dev/prod
- **MCP Server**: Exposes all tools to LLM agents (GitHub Copilot, Claude, etc.) via the Model Context Protocol
- **Multiple Output Formats**: JSON (default), human-readable text, and Markdown

## Installation

### Prerequisites

- Python 3.10+
- [UV](https://docs.astral.sh/uv/) package manager

### Setup

```bash
# Clone the repository
git clone https://github.com/your-org/pbir-rda.git
cd pbir-rda

# Install with UV
uv sync
```

### Install as a tool (global CLI)

```bash
uv tool install .
```

## Usage

### Command Line

```bash
# Global flags (--format, --compact, -v, --exclude-hidden) work before OR after the subcommand
pbir-rda [--format json|text|markdown] [--compact] [-v] [--exclude-hidden] <subcommand> <report> [output]
pbir-rda <subcommand> <report> [output] [--format json|text|markdown] [--compact]
```

### Subcommands

| Subcommand | Purpose |
| ---------- | ------- |
| `deps` | Per-visual dependencies (table, name, type, usage) — default |
| `summary` | Page count, visual types, bookmarks, semantic model ref, theme |
| `search` | Find visuals by `--table`, `--measure`, `--column`, `--visual-type` |
| `page` | Full detail for one page (visuals, positions, deps, filters) |
| `filters` | All filters at report, page, and visual level |
| `bookmarks` | Bookmark tree with groups, children, targets |
| `layout` | Visual positions (x/y/w/h) per page |
| `batch` | Run any subcommand across all `*.Report` folders under a root |
| `diff` | Structural comparison of two reports |
| `measure-diff` | Compare measure usage between two report versions, grouped by page |
| `impact` | Cross-reference semantic model measures against reports (dead/used/shared) |
| `linked` | Find all `*.Report` folders that link to a `*.SemanticModel` |

### Examples

```bash
# Extract dependencies (default subcommand)
pbir-rda deps "/path/to/report.Report"

# Report summary in markdown
pbir-rda --format markdown summary "/path/to/report.Report"

# Find all visuals using a specific table
pbir-rda search "/path/to/report.Report" --table "Sales"

# Compare dev vs prod reports
pbir-rda diff "/path/to/dev.Report" "/path/to/prod.Report"

# Compare measure usage between dev and prod
pbir-rda --format markdown measure-diff "/path/to/dev.Report" "/path/to/prod.Report"

# Impact analysis: find dead, used, and shared measures
pbir-rda --format markdown impact "/path/to/Model.SemanticModel"

# Impact analysis with explicit report paths
pbir-rda impact "/path/to/Model.SemanticModel" "/path/to/report1.Report" "/path/to/report2.Report"

# Check impact of a single measure
pbir-rda --format markdown impact "/path/to/Model.SemanticModel" --measure "Sales[Total Revenue]"
pbir-rda --format markdown impact "/path/to/Model.SemanticModel" --measure "'Table With Spaces'[Total Revenue]"
pbir-rda --format markdown impact "/path/to/Model.SemanticModel" --measure "Total Revenue"

# Batch analyze all reports under a workspace folder
pbir-rda batch "/path/to/workspace/" summary

# Compact JSON for LLM token efficiency
pbir-rda --compact deps "/path/to/report.Report"

# Save output to file
pbir-rda --format json deps "/path/to/report.Report" output.json
```

### MCP Server (for LLM Agents)

The project includes an MCP (Model Context Protocol) server that exposes all analysis tools to LLM agents like GitHub Copilot, Claude, etc.

**Tools available:** `rda_discover`, `rda_deps`, `rda_summary`, `rda_search`, `rda_page_detail`, `rda_filters`, `rda_bookmarks`, `rda_layout`, `rda_batch`, `rda_diff`, `rda_measure_diff`, `rda_impact`, `rda_model_measures`, `rda_linked_reports`

```bash
# Run the MCP server (stdio transport)
uv run rda_mcp.py

# Interactive inspector for testing
uv run fastmcp dev rda_mcp.py
```

**VS Code MCP config** (`mcp.json`):

```json
{
  "servers": {
    "rda": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "--project", "/path/to/pbir-rda", "python", "/path/to/pbir-rda/rda_mcp.py"]
    }
  }
}
```

### Python API

```python
from pbi_dependency_analyzer import PowerBIReportAnalyzer

# Initialize analyzer
analyzer = PowerBIReportAnalyzer("/path/to/report.Report")

# Run analysis
results = analyzer.analyze()

# Access results
for page in results["pages"]:
    print(f"Page: {page['page_name']}")
    for visual in page["visuals"]:
        print(f"  Visual: {visual['visual_type']}")
        for dep in visual["dependencies"]:
            print(f"    - {dep['table']}.{dep['name']} ({dep['usage']})")
```

## Output Format

The analyzer produces a hierarchical JSON structure grouped by page and visual:

```json
{
  "report_path": "Sales Analysis.Report",
  "total_pages_analyzed": 5,
  "pages_with_dependencies": 4,
  "pages": [
    {
      "page_id": "8e2025f60bd0ab58ae6b",
      "page_name": "Monthly Summary",
      "visuals": [
        {
          "visual_id": "c96cf6106b45d70c86be",
          "visual_type": "pivotTable",
          "dependencies": [
            {
              "table": "Sales",
              "name": "Total Revenue",
              "type": "measure",
              "usage": "values"
            }
          ]
        }
      ]
    }
  ]
}
```

### Usage Types

- **values**: Measure in the values well of a visual
- **rows**: Column in the rows axis
- **columns**: Column in the columns axis
- **text**: Used in text properties (titles, labels)
- **property**: Used in visual properties (formatting, sizing, etc.)
- **filter**: Used in page or visual filters
- **conditional_formatting**: Used in conditional formatting rules
- **tooltip**: Used in tooltip expressions

## Project Structure

```text
pbir-rda/
├── .github/
│   └── copilot-instructions.md  # AI agent instructions (CLI ref, patterns)
├── src/pbi_dependency_analyzer/
│   ├── __init__.py              # Package initialization
│   ├── analyzer.py              # Core analysis engine
│   ├── cli.py                   # CLI with subcommands
│   ├── models.py                # Output dataclasses
│   ├── reader.py                # Lazy PBIR reader with caching
│   ├── formatters.py            # Text/markdown renderers
│   ├── tmdl_parser.py           # TMDL semantic model parser
│   └── tmdl_normalizer.py       # TMDL diff normalization helpers
├── rda_mcp.py                   # MCP server
├── tests/
│   ├── test_analyzer.py         # Core analyzer test suite
│   └── test_impact.py           # TMDL parser and impact analysis tests
├── pyproject.toml               # Project configuration (UV/Hatch)
├── README.md                    # This file
├── CONTRIBUTING.md              # Contribution guidelines
├── AGENT_INSTRUCTIONS.md        # LLM agent usage guide
└── .gitignore
```

## Prerequisites: PBIR Format

Reports must be in **PBIR format** (the report folder contains a `definition/` subdirectory). Legacy `.pbix`-style reports are not supported.

To convert, open the report in Power BI Desktop and save as a PBIP project.

## Development

### Running Tests

```bash
uv run pytest
```

### Code Quality

```bash
# Format code
uv run black src tests

# Lint code
uv run ruff check src tests

# Type checking
uv run mypy src
```

## Performance

Tested on large reports:

| Report Size | Pages | Visuals | Dependencies | Processing Time |
|-------------|-------|---------|--------------|-----------------|
| Small       |     1 |       5 |           19 | < 1s            |
| Large       |    28 |     167 |          589 | < 5s            |

## Limitations

- **No DAX Resolution via Reports**: Extracts direct visual-to-measure/column bindings only when reading PBIRs. Does not parse DAX to resolve transitive dependencies during `deps` extraction. (The `impact` subcommand *does* parse raw DAX to map measure-to-measure lineage within the Semantic Model.)
- **No Semantic Model Connection**: Does not validate that referenced measures/tables exist in the model during standard visual operations (though `impact` handles cross-referencing).
- **Drillthrough Pages**: May not capture all implicit dependencies.
- **Custom Visuals**: Dependencies are extracted from the visual definition, but custom visual-specific logic is not analyzed.

## Future Enhancements

- [x] Validate dependencies against actual semantic model via `impact`
- [ ] Parse Calculation Groups properly
- [ ] Generate visual dependency graphs (Mermaid/DOT)
- [ ] Integration with Power BI REST API for live metadata enrichment
- [ ] Async batch processing for large workspaces

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

## License

MIT License — see [LICENSE](LICENSE) for details.

## Support

Open an issue on GitHub for questions, bug reports, or feature requests.
