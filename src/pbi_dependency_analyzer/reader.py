"""
Lazy reader for Power BI Report (PBIR) definition files.

Provides a single entry point for loading report structure files on demand,
avoiding duplicate I/O and unnecessary parsing across subcommands.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=dict | list)


class ReportReader:
    """Lazily reads and caches Power BI report definition files.

    All file reads happen on first access and are cached for the lifetime
    of the reader instance.  Subcommands should create one reader per
    report and query only the properties they need.

    Args:
        report_path: Path to the `*.Report` folder.
    """

    def __init__(self, report_path: str | Path) -> None:
        self.report_path = Path(report_path)
        self.definition_path = self.report_path / "definition"
        self.pages_path = self.definition_path / "pages"
        self.bookmarks_path = self.definition_path / "bookmarks"

        # Lazy caches (None = not loaded yet)
        self._definition_pbir: dict | None = None
        self._report_json: dict | None = None
        self._pages_json: dict | None = None
        self._bookmarks_json: dict | None = None
        self._page_jsons: dict[str, dict] | None = None
        self._visual_cache: dict[tuple[str, str], dict] = {}
        self._page_visual_ids: dict[str, list[str]] | None = None

    # ------------------------------------------------------------------
    # Public predicates
    # ------------------------------------------------------------------

    @property
    def is_pbir(self) -> bool:
        """Whether this report uses the PBIR (definition/) format."""
        return self.definition_path.exists()

    # ------------------------------------------------------------------
    # Top-level files
    # ------------------------------------------------------------------

    @property
    def definition_pbir(self) -> dict:
        """Load ``definition.pbir`` (semantic model reference)."""
        if self._definition_pbir is None:
            path = self.report_path / "definition.pbir"
            self._definition_pbir = self._load_json(path, default={})
        return self._definition_pbir

    @property
    def report_json(self) -> dict:
        """Load ``definition/report.json`` (theme, report-level filters)."""
        if self._report_json is None:
            path = self.definition_path / "report.json"
            self._report_json = self._load_json(path, default={})
        return self._report_json

    @property
    def pages_json(self) -> dict:
        """Load ``definition/pages/pages.json`` (page ordering)."""
        if self._pages_json is None:
            path = self.pages_path / "pages.json"
            self._pages_json = self._load_json(path, default={})
        return self._pages_json

    @property
    def bookmarks_json(self) -> dict:
        """Load ``definition/bookmarks/bookmarks.json`` (bookmark tree)."""
        if self._bookmarks_json is None:
            path = self.bookmarks_path / "bookmarks.json"
            self._bookmarks_json = self._load_json(path, default={})
        return self._bookmarks_json

    # ------------------------------------------------------------------
    # Semantic model reference
    # ------------------------------------------------------------------

    @property
    def semantic_model_path(self) -> str | None:
        """Return the semantic model path from ``definition.pbir``."""
        ref = self.definition_pbir.get("datasetReference") or {}
        by_path = ref.get("byPath") or {}
        return by_path.get("path")

    @property
    def semantic_model_connection(self) -> tuple[str | None, str | None]:
        """Return the (workspace_name, catalog_name) from byConnection if present."""
        ref = self.definition_pbir.get("datasetReference") or {}
        by_conn = ref.get("byConnection") or {}
        conn_str = by_conn.get("connectionString")
        if not conn_str:
            return None, None

        workspace_name = None
        catalog_name = None

        # Match Data Source (e.g., .../myorg/Workspace Name)
        ds_match = re.search(r'myorg/([^;"]+)', conn_str)
        if ds_match:
            workspace_name = ds_match.group(1).strip()

        # Match initial catalog
        cat_match = re.search(
            r"initial catalog=(?:[\"\']?)([^;\"\']+)(?:[\"\']?)", conn_str, re.IGNORECASE
        )
        if cat_match:
            catalog_name = cat_match.group(1).strip()

        return workspace_name, catalog_name

    # ------------------------------------------------------------------
    # Theme helpers
    # ------------------------------------------------------------------

    @property
    def theme_name(self) -> str | None:
        """Return the custom theme name if set."""
        theme_coll = self.report_json.get("themeCollection", {})
        custom = theme_coll.get("customTheme", {})
        return custom.get("name")

    # ------------------------------------------------------------------
    # Page helpers
    # ------------------------------------------------------------------

    @property
    def page_ids_ordered(self) -> list[str]:
        """Return page IDs in display order from ``pages.json``.

        Supports both ``pageOrder`` (list of IDs) and ``items``
        (list of dicts with ``name`` key) formats.
        """
        pj = self.pages_json
        # Format 1: pageOrder (list of strings) — most common
        if "pageOrder" in pj:
            return pj["pageOrder"]
        # Format 2: items with name key
        items = pj.get("items", [])
        return [item["name"] for item in items if "name" in item]

    @property
    def page_jsons(self) -> dict[str, dict]:
        """Load all ``page.json`` files, keyed by page ID."""
        if self._page_jsons is None:
            self._page_jsons = {}
            if not self.pages_path.exists():
                return self._page_jsons
            for page_dir in sorted(self.pages_path.iterdir()):
                if not page_dir.is_dir():
                    continue
                page_json_path = page_dir / "page.json"
                if page_json_path.exists():
                    data: dict = self._load_json(page_json_path, default={})
                    self._page_jsons[page_dir.name] = data
        return self._page_jsons

    def page_name(self, page_id: str) -> str:
        """Return the display name for a page ID.

        Args:
            page_id: The page folder name.

        Returns:
            Display name, or the page_id if not found.
        """
        data = self.page_jsons.get(page_id, {})
        return data.get("displayName", page_id)

    def find_page_id(self, name_or_id: str) -> str | None:
        """Find a page ID by display name (case-insensitive) or by ID.

        Args:
            name_or_id: Either a page display name or a page folder ID.

        Returns:
            The page folder ID, or None if not found.
        """
        # Direct ID match
        if name_or_id in self.page_jsons:
            return name_or_id
        # Case-insensitive name match
        lower = name_or_id.lower()
        for pid, data in self.page_jsons.items():
            display = data.get("displayName", "").lower()
            if display == lower:
                return pid
        return None

    # ------------------------------------------------------------------
    # Visual helpers
    # ------------------------------------------------------------------

    def visual_ids(self, page_id: str) -> list[str]:
        """Return all visual IDs (subdirectory names) for a page.

        Args:
            page_id: The page folder name.

        Returns:
            Sorted list of visual directory names.
        """
        if self._page_visual_ids is None:
            self._page_visual_ids = {}
        if page_id not in self._page_visual_ids:
            visuals_dir = self.pages_path / page_id / "visuals"
            if visuals_dir.exists():
                self._page_visual_ids[page_id] = sorted(
                    d.name for d in visuals_dir.iterdir() if d.is_dir()
                )
            else:
                self._page_visual_ids[page_id] = []
        return self._page_visual_ids[page_id]

    def visual_json(self, page_id: str, visual_id: str) -> dict:
        """Load a single ``visual.json`` file.

        Args:
            page_id: The page folder name.
            visual_id: The visual folder name.

        Returns:
            Parsed visual JSON, or empty dict on failure.
        """
        cache_key = (page_id, visual_id)
        if cache_key not in self._visual_cache:
            path = self.pages_path / page_id / "visuals" / visual_id / "visual.json"
            self._visual_cache[cache_key] = self._load_json(path, default={})
        return self._visual_cache[cache_key]

    # ------------------------------------------------------------------
    # Bookmark helpers
    # ------------------------------------------------------------------

    def bookmark_ids(self) -> list[str]:
        """Return IDs of all bookmark files (excluding bookmarks.json)."""
        if not self.bookmarks_path.exists():
            return []
        return sorted(
            p.stem.replace(".bookmark", "") for p in self.bookmarks_path.glob("*.bookmark.json")
        )

    def bookmark_json(self, bookmark_id: str) -> dict:
        """Load a single bookmark definition file.

        Args:
            bookmark_id: The bookmark ID (filename without .bookmark.json).

        Returns:
            Parsed bookmark JSON, or empty dict on failure.
        """
        path = self.bookmarks_path / f"{bookmark_id}.bookmark.json"
        return self._load_json(path, default={})

    # ------------------------------------------------------------------
    # Report-level filters
    # ------------------------------------------------------------------

    def report_filters_raw(self) -> list[dict]:
        """Return raw report-level filter definitions.

        Returns:
            List of filter dicts from report.json filterConfig.
        """
        config = self.report_json.get("filterConfig", {})
        return config.get("filters", [])

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _load_json(path: Path, *, default: T) -> T:
        """Load and parse a JSON file, returning *default* on failure.

        Args:
            path: Absolute path to the JSON file.
            default: Value to return if the file is missing or invalid.

        Returns:
            Parsed JSON or the default value.
        """
        if not path.exists():
            logger.debug("File not found: %s", path)
            return default
        try:
            with open(path, "r", encoding="utf-8") as f:
                result = json.load(f)
                return result if isinstance(result, type(default)) else default
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Failed to read %s: %s", path, exc)
            return default
