"""Security control coverage tracking against a control framework."""

from __future__ import annotations

__version__ = "1.0.0"

from .coverage import (
    STATUS_COVERED,
    STATUS_GAP,
    STATUS_PARTIAL,
    STATUS_STALE,
    Assessment,
    ControlAssessment,
    assess,
    by_theme,
    gap_register,
)
from .evidence import EvidenceItem, load_register
from .framework import Control, Framework
from .report import render_markdown, write_outputs

__all__ = [
    "Assessment",
    "Control",
    "ControlAssessment",
    "EvidenceItem",
    "Framework",
    "STATUS_COVERED",
    "STATUS_GAP",
    "STATUS_PARTIAL",
    "STATUS_STALE",
    "assess",
    "by_theme",
    "gap_register",
    "load_register",
    "render_markdown",
    "write_outputs",
    "__version__",
]
