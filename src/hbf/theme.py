"""System font lookup and theme settings.

Look up fonts by name in system directories. The project bundles no fonts.
Warn and fall back when a font is missing.
"""

from __future__ import annotations

import glob
import os
import warnings
from dataclasses import dataclass, field

from PIL import ImageFont

__all__ = ["SANS_B", "SANS", "MONO", "load_font", "Palette", "Theme"]

_ROOTS = [
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    os.path.expanduser("~/.fonts"),
    os.path.expanduser("~/.local/share/fonts"),
    "/Library/Fonts",
    "/System/Library/Fonts",
    "C:/Windows/Fonts",
]


def _find(patterns: list[str], label: str) -> str:
    for root in _ROOTS:
        if not os.path.isdir(root):
            continue
        for pattern in patterns:
            hits = sorted(glob.glob(os.path.join(root, "**", pattern), recursive=True))
            if hits:
                return hits[0]
    warnings.warn(f"Could not find {label}. Using Pillow's default font.")
    return ""


#: Bold digits for time and metrics. Avoid generic choices such as Inter or Roboto.
SANS_B = _find(
    [
        "Bahnschrift-SemiBold.ttf",
        "Bahnschrift.ttf",
        "NotoSansDisplay-Bold.ttf",
        "DejaVuSans-Bold.ttf",
        "LiberationSans-Bold.ttf",
        "arialbd.ttf",
    ],
    "a bold font for digits",
)

#: Regular sans serif for secondary text.
SANS = _find(
    [
        "NotoSans-Regular.ttf",
        "DejaVuSans.ttf",
        "LiberationSans-Regular.ttf",
        "arial.ttf",
        "segoeui.ttf",
    ],
    "a regular font",
)

#: Monospaced font for aligned ticks and digits.
MONO = _find(
    [
        "JetBrainsMono-Regular.ttf",
        "DejaVuSansMono.ttf",
        "LiberationMono-Regular.ttf",
        "consola.ttf",
    ],
    "a monospaced font",
)

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    """Cache font objects by path and point size."""
    key = (path, size)
    if key not in _FONT_CACHE:
        if not path:
            _FONT_CACHE[key] = ImageFont.load_default()
        else:
            _FONT_CACHE[key] = ImageFont.truetype(path, size)
    return _FONT_CACHE[key]


@dataclass(frozen=True)
class Palette:
    """Color palette.

    Use solid background regions. Large gradients show banding on dim AMOLED displays.
    """

    name: str
    background: tuple[int, int, int]
    surface: tuple[int, int, int]
    surface_edge: tuple[int, int, int]
    hairline: tuple[int, int, int]
    text_primary: tuple[int, int, int]
    text_secondary: tuple[int, int, int]
    accent: tuple[int, int, int]
    accent_dim: tuple[int, int, int]
    icon: tuple[int, int, int]


#: Mint uses a single accent on a dark background for clarity.
MINT = Palette(
    name="mint",
    background=(0, 0, 0),
    surface=(11, 12, 15),
    surface_edge=(42, 45, 52),
    hairline=(34, 36, 42),
    text_primary=(248, 250, 252),
    text_secondary=(124, 132, 142),
    accent=(77, 224, 192),
    accent_dim=(40, 104, 96),
    icon=(92, 178, 164),
)

#: Amber combines a warm accent with a near-black brown background.
AMBER = Palette(
    name="amber",
    background=(0, 0, 0),
    surface=(16, 13, 9),
    surface_edge=(52, 44, 32),
    hairline=(40, 35, 26),
    text_primary=(250, 247, 242),
    text_secondary=(140, 128, 108),
    accent=(240, 178, 66),
    accent_dim=(122, 92, 36),
    icon=(184, 146, 84),
)

#: Indigo uses a cool accent.
INDIGO = Palette(
    name="indigo",
    background=(0, 0, 0),
    surface=(10, 12, 18),
    surface_edge=(38, 44, 58),
    hairline=(30, 35, 46),
    text_primary=(244, 246, 250),
    text_secondary=(120, 130, 146),
    accent=(126, 154, 240),
    accent_dim=(62, 80, 132),
    icon=(106, 130, 196),
)

PALETTES = {p.name: p for p in (MINT, AMBER, INDIGO)}


@dataclass
class Theme:
    """Watch face design.

    Change the appearance here without modifying rendering or packaging.
    """

    title: str = "Dashboard"
    brief: str = "Custom watch face with complications"
    palette: Palette = field(default_factory=lambda: MINT)

    #: Position and size of the time digit images.
    time_y: int = 62
    digit_width: int = 42
    digit_height: int = 84
    time_x: tuple[int, int, int, int] = (13, 55, 109, 151)

    #: Vertical position of the date header.
    date_y: int = 12

    #: Metric card grid.
    card_columns: tuple[int, ...] = (42, 97, 151)
    #: Keep values below the icon row to avoid overlap.
    row1_value_y: int = 213
    row1_label_y: int = 238
    row2_value_y: int = 291
    row2_label_y: int = 316
    card_width: int = 50
    card_height: int = 56
    card1_y: int = 198
    card2_y: int = 276

    #: Enable always-on display (AOD) layers.
    ambient: bool = True
