"""
TMDL Normalizer for semantic model diffing.

Pre-processes TMDL files to remove environment-specific noise (UUIDs, endpoints)
and sorts structural elements (measures, columns) to ignore arbitrary reordering
by Power BI Desktop.
"""

import re


def normalize_tmdl(content: str) -> str:
    """Normalize TMDL content for clean diffing.

    1. Masks environment-specific UUIDs and endpoints.
    2. Sorts top-level elements (measures, columns, partitions) alphabetically.
    """
    blocks = get_normalized_blocks(content)

    lines = []
    if blocks.get("Header"):
        lines.append(blocks["Header"])

    for k in sorted(k for k in blocks if k != "Header"):
        if lines:
            lines.append("")
        lines.append(blocks[k])

    return "\n".join(lines)


def _mask_environment_variables(content: str) -> str:
    """Mask UUIDs and workspace endpoints with placeholders."""
    # Mask Workspace IDs
    content = re.sub(
        r'workspaceId\s*=\s*"[a-f0-9\-]+"',
        'workspaceId = "<WORKSPACE_ID>"',
        content,
        flags=re.IGNORECASE,
    )
    # Mask Dataflow IDs
    content = re.sub(
        r'dataflowId\s*=\s*"[a-f0-9\-]+"',
        'dataflowId = "<DATAFLOW_ID>"',
        content,
        flags=re.IGNORECASE,
    )
    # Mask Lineage Tags
    content = re.sub(
        r"lineageTag: [a-f0-9\-]+",
        "lineageTag: <LINEAGE_TAG>",
        content,
        flags=re.IGNORECASE,
    )
    # Mask Auto-generated UUID variables in M Code (e.g. #"f9b9661c-...")
    content = re.sub(
        r'#"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}"',
        '#"<SYSTEM_UUID>"',
        content,
        flags=re.IGNORECASE,
    )
    # Normalize UUID-suffixed partition names (Fabric appends UUIDs in some environments)
    # Quoted:   partition 'Name-UUID' = m
    content = re.sub(
        r"(partition\s+'[^']+?)-[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}'",
        r"\1'",
        content,
        flags=re.IGNORECASE,
    )
    # Unquoted: partition Name-UUID = m
    content = re.sub(
        r"(partition\s+\S+?)-[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}(?=\s|=|$)",
        r"\1",
        content,
        flags=re.IGNORECASE | re.MULTILINE,
    )
    # Mask PowerBI XMLA Endpoints (e.g. powerbi://api.powerbi.com/v1.0/myorg/...)
    # We match up until the closing quote or space, assuming it's inside M code
    content = re.sub(
        r'powerbi://api\.powerbi\.com/v1\.0/myorg/[^"\',]+',
        "<POWERBI_XMLA_ENDPOINT>",
        content,
        flags=re.IGNORECASE,
    )
    # Mask UI-only annotations that arbitrarily re-order
    # PBI_QueryOrder contains the full array of all queries
    content = re.sub(
        r"annotation PBI_QueryOrder = \[.*?\]",
        "annotation PBI_QueryOrder = [<PBI_QUERY_ORDER>]",
        content,
        flags=re.IGNORECASE | re.DOTALL,
    )
    content = re.sub(
        r"^\s*annotation PBI_NavigationStepName.*$",
        "\tannotation PBI_NavigationStepName = <PBI_NAVIGATION_STEP>",
        content,
        flags=re.IGNORECASE | re.MULTILINE,
    )
    content = re.sub(
        r"^\s*annotation PBI_ResultType.*$",
        "\tannotation PBI_ResultType = <PBI_RESULT_TYPE>",
        content,
        flags=re.IGNORECASE | re.MULTILINE,
    )
    return content


def get_normalized_blocks(content: str) -> dict[str, str]:
    """Parse TMDL content into a dictionary of elements for structured diffing.
    Masks environmental variables first.
    Returns a dict with 'Header' and specific element keys.
    """
    content = _mask_environment_variables(content)
    lines = content.splitlines()
    if not lines:
        return {"Header": ""}

    # Keep the header block (e.g. `table 'Name'` and its direct properties)
    header_lines = []

    # Elements are dictionaries with 'type' (e.g. 'measure'), 'name', and 'lines'
    elements = []

    current_element: dict | None = None

    for line in lines:
        # Check if this line starts a new top-level element.
        # Top-level elements are typically indented with exactly one tab,
        # or followed directly from the table definition.
        # Known element types: column, measure, partition, hierarchy, calculationGroup

        # Power BI TMDL usually uses tabs for indentation.
        # An element declaration usually starts with `\tmeasure`, `\tcolumn`, etc.
        # Docstrings (///) can precede an element, so we must capture them.

        stripped = line.lstrip()
        indent_level = len(line) - len(stripped)

        # If the line is empty, just append to current block if any
        if not stripped:
            if current_element:
                current_element["lines"].append(line)
            else:
                header_lines.append(line)
            continue

        # Detect start of a new block
        is_new_element = False
        element_type = ""
        element_name = ""

        is_docstring = stripped.startswith("///")
        is_root_start = (indent_level == 0) and stripped.startswith(
            (
                "relationship ",
                "queryGroup ",
                "ref table ",
                "culture ",
                "role ",
                "expression ",
                "annotation ",
            )
        )
        is_table_start = (indent_level == 1) and stripped.startswith(
            (
                "measure ",
                "column ",
                "partition ",
                "hierarchy ",
                "calculationGroup ",
                "formatStringDefinition ",
                "tablePermission ",
            )
        )

        if is_docstring:
            if current_element is None:
                header_lines.append(line)
                continue

            # Docstring, might be start of a new element
            if current_element.get("type") != "unknown":
                current_element = {"type": "unknown", "name": "", "lines": [line]}
                elements.append(current_element)
            else:
                current_element["lines"].append(line)
            is_new_element = True
        elif is_root_start or is_table_start:
            is_new_element = True

            # Extract name
            if stripped.startswith("ref table "):
                element_type = "ref table"
                element_name = stripped[10:].strip()
            else:
                parts = stripped.split(" ", 1)
                element_type = parts[0]
                element_name = (
                    parts[1].split("=")[0].strip() if "=" in parts[1] else parts[1].strip()
                )

            if current_element and current_element.get("type") == "unknown":
                # We had docstrings preceding this, update the current element
                current_element["type"] = element_type
                current_element["name"] = element_name
                current_element["lines"].append(line)
                is_new_element = False  # handled
            else:
                current_element = {"type": element_type, "name": element_name, "lines": [line]}
                elements.append(current_element)
                is_new_element = False  # handled

        if current_element and not is_new_element:
            # We are inside an element, just append (except for the line we already appended above)
            if "lines" in current_element and current_element["lines"][-1] is not line:
                current_element["lines"].append(line)
        elif not current_element:
            # Still in header
            header_lines.append(line)

    # Sort elements by type, then by name
    # Unknown blocks (like trailing comments) will just be sorted by their content
    elements.sort(key=lambda e: (e.get("type", ""), e.get("name", ""), "".join(e.get("lines", []))))

    res = {"Header": "\n".join(header_lines).strip()}

    for e in elements:
        t = e.get("type", "").strip()
        n = e.get("name", "").strip()

        base_key = f"{t} [{n}]" if (t or n) else "unknown block"
        key = base_key
        counter = 1
        while key in res:
            key = f"{base_key} ({counter})"
            counter += 1

        res[key] = "\n".join(ln for ln in e.get("lines", []) if ln is not None).strip()

    # remove empty keys just in case
    return {k: v for k, v in res.items() if v}
