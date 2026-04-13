"""
Power BI Report Dependency Analyzer.

A tool to analyze Power BI report definitions and extract measure and table
dependencies used by visuals, pages, and filters.
"""

from __future__ import annotations

__version__ = "0.8.0"

from .analyzer import PowerBIReportAnalyzer
from .formatters import format_output
from .reader import ReportReader

__all__ = ["PowerBIReportAnalyzer", "ReportReader", "format_output"]
