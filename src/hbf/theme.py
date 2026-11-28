"""字体查找与主题配置。

字体一律从系统字体目录按名称查找，不捆绑任何字体文件。
找不到时会回退并给出提示——中文标签渲染成方块是最常见的翻车点。
"""

from __future__ import annotations

import glob
import os
import warnings
from dataclasses import dataclass, field

from PIL import ImageFont

__all__ = ["CJK", "SANS_B", "SANS", "MONO", "load_font", "Palette", "Theme"]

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
    warnings.warn(f"未找到{label}，中文标签可能显示为方块，请安装一款中文字体")
    return ""


#: 中文无衬线（背景图上的中文标签）。
CJK = _find(
    [
        "NotoSansCJK-Regular.ttc",
        "NotoSansCJKsc-Regular.otf",
        "SourceHanSansSC-Regular.otf",
        "wqy-microhei.ttc",
        "DroidSansFallbackFull.ttf",
        "msyh.ttc",
        "simhei.ttf",
    ],
    "中文字体",
)

#: 粗体数字（时间与数据数值）。不用 Inter / Roboto 这类万金油。
SANS_B = _find(
    [
        "Bahnschrift-SemiBold.ttf",
        "Bahnschrift.ttf",
        "NotoSansDisplay-Bold.ttf",
        "DejaVuSans-Bold.ttf",
        "LiberationSans-Bold.ttf",
        "arialbd.ttf",
    ],
    "粗体数字字体",
)

#: 常规无衬线（次级文字）。
SANS = _find(
    [
        "NotoSans-Regular.ttf",
        "DejaVuSans.ttf",
        "LiberationSans-Regular.ttf",
        "arial.ttf",
        "segoeui.ttf",
    ],
    "常规字体",
)

#: 等宽（刻度与数字对齐场景）。
MONO = _find(
    [
        "JetBrainsMono-Regular.ttf",
        "DejaVuSansMono.ttf",
        "LiberationMono-Regular.ttf",
        "consola.ttf",
    ],
    "等宽字体",
)

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    """按 (路径, 字号) 缓存字体对象。"""
    key = (path, size)
    if key not in _FONT_CACHE:
        if not path:
            _FONT_CACHE[key] = ImageFont.load_default()
        else:
            _FONT_CACHE[key] = ImageFont.truetype(path, size)
    return _FONT_CACHE[key]


@dataclass(frozen=True)
class Palette:
    """配色方案。

    背景一律使用纯色分区：AMOLED 在低亮度下会把大面积渐变显示成色带。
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


#: 薄荷青：暗底 + 单一强调色，克制、清晰。
MINT = Palette(
    name="薄荷青",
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

#: 琥珀：暖色强调，深棕黑底。
AMBER = Palette(
    name="琥珀",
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

#: 靛蓝：冷色强调。
INDIGO = Palette(
    name="靛蓝",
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
    """一份表盘设计。

    修改这里就能改表盘外观，无需改动渲染与打包逻辑。
    """

    title_en: str = "Dashboard"
    title_cn: str = "仪表盘"
    brief: str = "自定义复杂功能表盘"
    palette: Palette = field(default_factory=lambda: MINT)

    #: 时间数字切片的位置与尺寸。
    time_y: int = 62
    digit_width: int = 42
    digit_height: int = 84
    time_x: tuple[int, int, int, int] = (13, 55, 109, 151)

    #: 顶部日期行的 y 坐标。
    date_y: int = 12

    #: 数据卡片的栅格。
    card_columns: tuple[int, ...] = (42, 97, 151)
    #: 数值行的 y 坐标。须位于图标行之下，避免图标与数值重叠。
    row1_value_y: int = 213
    row1_label_y: int = 238
    row2_value_y: int = 291
    row2_label_y: int = 316
    card_width: int = 50
    card_height: int = 56
    card1_y: int = 198
    card2_y: int = 276

    #: 是否绘制息屏（AOD）图层。
    ambient: bool = True
