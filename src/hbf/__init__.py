"""Huawei Band watch face toolkit.

Build custom .hwt packages for Huawei Band 6/7/8/9/10 (194 x 368).
"""

from __future__ import annotations

__version__ = "1.0.0"

from .builder import BuildResult, build_face
from .theme import AMBER, INDIGO, MINT, PALETTES, Palette, Theme

__all__ = [
    "__version__",
    "BuildResult",
    "build_face",
    "Theme",
    "Palette",
    "MINT",
    "AMBER",
    "INDIGO",
    "PALETTES",
]
