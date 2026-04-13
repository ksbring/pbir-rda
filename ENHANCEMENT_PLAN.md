# Codebase Analysis & Enhancement Plan

Following a comprehensive static analysis (using Ruff and MyPy) and a structural review of the Power BI Report Dependency Analyzer (RDA) repository, here are the key risks identified and high-value enhancement opportunities.

## Identified Risks & Technical Debt

### 1. Strict Type Violations in CLI Handler Routing

Running MyPy revealed strict typing errors across the project. The most significant are in `cli.py`:

```python
src/pbi_dependency_analyzer/cli.py:608: error: Argument 1 has incompatible type "None"; expected "PowerBIReportAnalyzer"
```

**The Risk:** The CLI routing engine assumes a unified signature of `handler(analyzer, args)`. However, commands like `batch`, `diff`, `impact`, and `linked` are designed as `ClassMethods` or `StaticMethods` on `PowerBIReportAnalyzer`, meaning they don't need an instance. The CLI currently passes `None` into these handlers to bypass instantiation. While Python dynamically allows this, it breaks static type checkers and risks runtime `AttributeError` crashes if future developers attempt to use `analyzer.something` inside those wrapper functions.

### 2. Invariant List Types

MyPy flagged multiple invariant type mismatch errors:

```python
rda_mcp.py:613: error: Argument "report_paths" to "impact" of "PowerBIReportAnalyzer" has incompatible type "list[Path]"; expected "list[str | Path] | None"
```

**The Risk:** Python typing treats mutable lists as invariant. Passing a `list[Path]` to a function expecting `list[str | Path]` is rejected because the function theoretically could mutate the list and insert a `str`.  
**The Fix:** Signatures should accept `Sequence[str | Path]` instead of mutable lists.

### 3. Synchronous I/O Bottlenecks

The `rda_batch` command scans recursively for `*.Report` folders (`rglob`) and processes them one by one.  
**The Risk:** As workspaces grow to dozens or hundreds of reports, sequential `json.load` calls over thousands of visual geometries will become a bottleneck, especially in CI/CD pipelines.

---

## Recommended Enhancements

### 1. Microsoft Fabric REST API Integration (Cloud-Native Mode)

Currently, RDA relies strictly on locally cloned `.Report` and `.SemanticModel` folders.  
**Enhancement:** Leverage the **Microsoft Fabric Items APIs** (`/v1/workspaces/{workspaceId}/items/{itemId}/getDefinition`). This would allow users (and AI agents via MCP) to pass a Workspace ID, and the tool would dynamically pull the `definition.pbir` and TMDL JSON structures straight from the cloud into memory, bypassing local git-clones entirely.

### 2. Asynchronous Execution for Batch Tools

Refactor the foundational `ReportReader` and file crawlers to support `asyncio` or `concurrent.futures`. `rda_batch deps` should parse 50 reports in parallel rather than sequentially, dropping execution time from seconds to milliseconds.

### 3. Extend Impact Analysis Beyond Measures

Right now, `rda_impact` maps DAX Measures (used, shared, dead, internal DAX lineage).  
**Enhancement:** Extend `rda_impact` (or create `rda_column_impact`) to trace base Table and Column usage across connected reports. This gives data engineers confidence when dropping unneeded columns from upstream data layers.

### 4. Direct Visual Dependency Graphs (Mermaid/DOT)

Currently, `formatters.py` flattens output into Markdown tables or JSON.  
**Enhancement:** Add `--format mermaid`. When calculating dependencies or cross-model impact, format the output as a valid Mermaid.js graph. This allows AI agents to instantly generate visual maps of Power BI architecture for documentation without manually translating JSON to graph nodes.
