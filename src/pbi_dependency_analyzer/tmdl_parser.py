"""
TMDL (Tabular Model Definition Language) measure parser.

Extracts measure definitions from `*.SemanticModel/definition/tables/*.tmdl`
files.  Only parses the subset of TMDL syntax needed for impact analysis:
table names, measure names, display folders, descriptions, and format strings.

Does **not** parse columns, partitions, relationships, or other table elements —
those are out of scope for measure-level impact analysis.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class TmdlMeasure:
    """A single measure extracted from a TMDL file."""

    name: str
    table: str
    expression: str = ""
    description: str = ""
    display_folder: str = ""
    format_string: str = ""

    @property
    def qualified_name(self) -> str:
        """Return ``Table[Measure]`` notation matching RDA dependency format."""
        return f"{self.table}[{self.name}]"


@dataclass
class TmdlModel:
    """All measures extracted from a semantic model's TMDL files."""

    model_path: str
    measures: list[TmdlMeasure] = field(default_factory=list)

    @property
    def measure_count(self) -> int:
        return len(self.measures)

    @property
    def tables_with_measures(self) -> list[str]:
        """Return sorted unique table names that contain measures."""
        return sorted({m.table for m in self.measures})

    def qualified_names(self) -> set[str]:
        """Return the set of all ``Table[Measure]`` strings."""
        return {m.qualified_name for m in self.measures}

    def find(self, qualified_name: str) -> TmdlMeasure | None:
        """Look up a measure by its ``Table[Measure]`` qualified name."""
        for m in self.measures:
            if m.qualified_name == qualified_name:
                return m
        return None


def parse_tmdl_model(model_path: str | Path) -> TmdlModel:
    """Parse all measures from a ``*.SemanticModel/definition/`` directory.

    Args:
        model_path: Path to the ``*.SemanticModel`` folder (the one
            containing ``definition/``).

    Returns:
        A :class:`TmdlModel` with all discovered measures.
    """
    model_path = Path(model_path)
    tables_dir = model_path / "definition" / "tables"
    if not tables_dir.exists():
        logger.warning("Tables directory not found: %s", tables_dir)
        return TmdlModel(model_path=str(model_path))

    all_measures: list[TmdlMeasure] = []
    for tmdl_file in sorted(tables_dir.glob("*.tmdl")):
        measures = _parse_tmdl_file(tmdl_file)
        all_measures.extend(measures)

    return TmdlModel(model_path=str(model_path), measures=all_measures)


def _parse_tmdl_file(path: Path) -> list[TmdlMeasure]:
    """Parse a single ``.tmdl`` file and extract all measure definitions.

    Handles the three DAX expression styles:
    1. Single-line: ``measure 'Name' = <expr>``
    2. Multi-line indented: ``measure 'Name' =\\n<indented DAX>``
    3. Triple-backtick block: ``measure 'Name' = ```<DAX>```''``
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        logger.warning("Failed to read %s: %s", path, exc)
        return []

    lines = text.splitlines()
    table_name = _extract_table_name(lines)
    if not table_name:
        return []

    measures: list[TmdlMeasure] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Collect doc comments (///) immediately preceding a measure
        if stripped.startswith("///"):
            desc_lines: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("///"):
                desc_lines.append(lines[i].strip().lstrip("/").strip())
                i += 1
            description = " ".join(desc_lines)

            # Now check if a measure follows
            if i < len(lines):
                measure = _try_parse_measure(lines, i, table_name, description)
                if measure:
                    measures.append(measure)
                    i = measure._end_line  # type: ignore[attr-defined]
                    continue
            continue

        # Try to parse a measure without a preceding description
        measure = _try_parse_measure(lines, i, table_name, "")
        if measure:
            measures.append(measure)
            i = measure._end_line  # type: ignore[attr-defined]
            continue

        i += 1

    return measures


def _extract_table_name(lines: list[str]) -> str | None:
    """Extract the table name from TMDL lines.

    Looks for ``table 'Name'`` or ``table Name`` at the start.
    """
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("table "):
            name = stripped[6:].strip()
            # Remove trailing properties on same line (rare)
            # Remove quotes
            name = name.strip("'\"")
            # Stop at lineageTag or other properties if on same line
            return name
    return None


# Pattern for ``measure 'Name' = ...`` or ``measure Name = ...``
_MEASURE_RE = re.compile(
    r"^\s+measure\s+'([^']+)'\s*=\s*(.*)|"
    r"^\s+measure\s+(\S+)\s*=\s*(.*)"
)


def _try_parse_measure(
    lines: list[str],
    start: int,
    table_name: str,
    description: str,
) -> TmdlMeasure | None:
    """Try to parse a measure starting at line *start*.

    Returns the measure with a private ``_end_line`` attribute set to
    the next line index to process, or ``None`` if this line is not a
    measure definition.
    """
    line = lines[start]
    m = _MEASURE_RE.match(line)
    if not m:
        return None

    # Extract name from whichever group matched
    name = m.group(1) or m.group(3)
    if not name:
        return None

    # Extract inline expression (may be empty for multi-line)
    inline_expr = (m.group(2) or m.group(4) or "").strip()

    expression, end_line = _parse_expression(lines, start, inline_expr)

    # Parse properties after the expression (displayFolder, formatString, etc.)
    display_folder = ""
    format_string = ""
    i = end_line
    while i < len(lines):
        prop_line = lines[i].strip()
        # Stop at the next measure, column, partition, or annotation block
        if (
            prop_line.startswith("measure ")
            or prop_line.startswith("///")
            or prop_line.startswith("column ")
            or prop_line.startswith("partition ")
            or prop_line.startswith("table ")
            or prop_line.startswith("hierarchy ")
            or prop_line.startswith("calculationGroup")
        ):
            break
        if prop_line.startswith("displayFolder:"):
            display_folder = prop_line.split(":", 1)[1].strip()
        elif prop_line.startswith("formatString:"):
            format_string = prop_line.split(":", 1)[1].strip()
        i += 1

    measure = TmdlMeasure(
        name=name,
        table=table_name,
        expression=expression.strip(),
        description=description,
        display_folder=display_folder,
        format_string=format_string,
    )
    measure._end_line = i  # type: ignore[attr-defined]
    return measure


def _parse_expression(lines: list[str], start: int, inline_expr: str) -> tuple[str, int]:
    """Parse the DAX expression for a measure.

    Handles three styles:
    1. Single-line: expression is fully on the ``measure`` line
    2. Triple-backtick: expression wrapped in ``` ... ```
    3. Multi-line indented: continuation lines indented deeper than properties

    Returns:
        (expression_text, next_line_index)
    """
    # Style 2: Triple-backtick block
    if inline_expr.startswith("```"):
        # Expression starts after ``` on the measure line
        expr_parts: list[str] = [inline_expr[3:]]
        i = start + 1
        while i < len(lines):
            line = lines[i]
            if line.strip().endswith("```"):
                # Last line of block — strip trailing ```
                closing = line.rstrip()
                if closing.strip() == "```":
                    pass  # empty closing line
                else:
                    expr_parts.append(closing[: closing.rfind("```")])
                i += 1
                break
            expr_parts.append(line)
            i += 1
        return "\n".join(expr_parts), i

    # Style 1: Single-line (non-empty inline, no continuation)
    if inline_expr:
        # Check if next lines are indented continuation (deeper than property indent)
        # Properties typically start at 16 spaces; expression continuation at 24+
        i = start + 1
        expr_parts_sl: list[str] = [inline_expr]
        while i < len(lines):
            next_line = lines[i]
            if not next_line.strip():
                i += 1
                continue
            # DAX continuation is deeply indented (typically 24+ spaces)
            indent = len(next_line) - len(next_line.lstrip())
            stripped_next = next_line.strip()
            # Property lines (formatString:, displayFolder:, etc.) or next
            # measure/column break the expression
            if _is_property_or_element(stripped_next) or indent < 20:
                break
            expr_parts_sl.append(next_line)
            i += 1
        return "\n".join(expr_parts_sl), i

    # Style 3: Multi-line indented (nothing after = on measure line)
    i = start + 1
    expr_parts_ml: list[str] = []
    while i < len(lines):
        next_line = lines[i]
        if not next_line.strip():
            i += 1
            continue
        indent = len(next_line) - len(next_line.lstrip())
        stripped_next = next_line.strip()
        # Expression lines are deeply indented; properties are less indented
        if _is_property_or_element(stripped_next) or indent < 20:
            break
        expr_parts_ml.append(next_line)
        i += 1
    return "\n".join(expr_parts_ml), i


def _is_property_or_element(stripped: str) -> bool:
    """Return True if *stripped* looks like a property or a new TMDL element."""
    return (
        stripped.startswith("formatString:")
        or stripped.startswith("displayFolder:")
        or stripped.startswith("lineageTag:")
        or stripped.startswith("dataCategory:")
        or stripped.startswith("isHidden")
        or stripped.startswith("annotation ")
        or stripped.startswith("changedProperty")
        or stripped.startswith("measure ")
        or stripped.startswith("column ")
        or stripped.startswith("partition ")
        or stripped.startswith("table ")
        or stripped.startswith("hierarchy ")
        or stripped.startswith("///")
        or stripped.startswith("calculationGroup")
        or stripped.startswith("calculationItem ")
    )


def discover_semantic_models(root: str | Path) -> list[Path]:
    """Find all ``*.SemanticModel`` directories under *root*."""
    root = Path(root)
    return sorted(
        p
        for p in root.rglob("*.SemanticModel")
        if p.is_dir() and (p / "definition" / "tables").exists()
    )
