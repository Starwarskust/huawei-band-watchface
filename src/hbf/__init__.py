"""华为手环自制表盘工具包。

用于生成可安装到华为手环 6/7/8/9/10（194x368）的自定义 .hwt 表盘包。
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
