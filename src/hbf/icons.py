"""表盘图标绘制。

每个图标在独立的正方形画布内绘制，全部几何都限制在画布边界内。
这一点很关键：早先版本直接在背景图上按绝对坐标绘制，月牙的挖空圆与
太阳的射线越过了绘制原点，越界部分把卡片顶部的强调色条啃掉，
放大后能清楚看到心形被压成「两点 + 尖角」。

改为在独立画布内绘制后，越界只会被画布裁掉，不会影响背景图。
"""

from __future__ import annotations

import math

from PIL import Image, ImageDraw

__all__ = ["ICONS", "draw_icon", "icon_mask"]

#: 图标逻辑边长（像素）。表盘背景以 4 倍超采样绘制，图标按最终尺寸出图。
ICON_SIZE = 11

#: 每个图标在 0..1 归一化画布内的定义。
#: 统一用「描边类」（outline）表达，避免实心块在小尺寸下糊成一团。
ICONS = {
    "heart": {
        "stroke": [
            ("arc", (0.06, 0.16, 0.48, 0.58), 150, 340),
            ("arc", (0.52, 0.16, 0.94, 0.58), 200, 30),
            ("line", [(0.06, 0.40), (0.30, 0.60), (0.50, 0.94), (0.70, 0.60), (0.94, 0.40)]),
        ],
    },
    "moon": {
        "stroke": [
            ("arc", (0.10, 0.08, 0.90, 0.92), 40, 320),
            ("arc", (0.34, 0.20, 0.94, 0.86), 250, 130),
        ],
    },
    "sun": {
        "stroke": [
            ("circle", (0.26, 0.26, 0.74, 0.74)),
            ("ray", (0.50, 0.04, 0.50, 0.18)),
            ("ray", (0.50, 0.82, 0.50, 0.96)),
            ("ray", (0.04, 0.50, 0.18, 0.50)),
            ("ray", (0.82, 0.50, 0.96, 0.50)),
            ("ray", (0.17, 0.17, 0.27, 0.27)),
            ("ray", (0.73, 0.73, 0.83, 0.83)),
            ("ray", (0.83, 0.17, 0.73, 0.27)),
            ("ray", (0.27, 0.73, 0.17, 0.83)),
        ],
    },
    "steps": {
        "stroke": [
            ("ellipse", (0.08, 0.46, 0.44, 0.92)),
            ("ellipse", (0.56, 0.08, 0.92, 0.54)),
        ],
    },
    "flame": {
        "stroke": [
            ("poly", [(0.50, 0.04), (0.78, 0.30), (0.90, 0.60),
                      (0.76, 0.90), (0.50, 0.96), (0.24, 0.90),
                      (0.10, 0.60), (0.22, 0.30)]),
            ("poly", [(0.50, 0.46), (0.66, 0.64), (0.58, 0.86), (0.42, 0.86), (0.34, 0.64)]),
        ],
    },
    "battery": {
        "stroke": [
            ("rect", (0.06, 0.22, 0.82, 0.78)),
            ("line", [(0.86, 0.40), (0.96, 0.40), (0.96, 0.60), (0.86, 0.60)]),
            ("line", [(0.18, 0.50), (0.44, 0.50)]),
        ],
    },
    "bolt": {
        "stroke": [
            ("poly", [(0.58, 0.04), (0.26, 0.54), (0.46, 0.54),
                      (0.40, 0.96), (0.74, 0.44), (0.52, 0.44)]),
        ],
    },
    "moon_phase": {
        "stroke": [
            ("circle", (0.10, 0.10, 0.90, 0.90)),
            ("line", [(0.10, 0.50), (0.90, 0.50)]),
        ],
    },
}


def icon_mask(kind: str, size: int = ICON_SIZE, scale: int = 4) -> Image.Image:
    """生成图标的 alpha 掩膜（L 模式）。

    在 ``size*scale`` 的独立画布内绘制，再缩放到 ``size``。
    归一化坐标保证所有笔画都落在画布内。
    """
    spec = ICONS.get(kind)
    if spec is None:
        raise KeyError(f"未知图标: {kind}，可用: {sorted(ICONS)}")

    canvas = size * scale
    mask = Image.new("L", (canvas, canvas), 0)
    draw = ImageDraw.Draw(mask)
    width = max(1, int(round(scale * 0.9)))
    stroke = 255

    def pt(nx: float, ny: float) -> tuple[float, float]:
        return (nx * canvas, ny * canvas)

    def box(b: tuple[float, float, float, float]) -> list[float]:
        return [b[0] * canvas, b[1] * canvas, b[2] * canvas, b[3] * canvas]

    for shape in spec["stroke"]:
        kindname = shape[0]
        if kindname == "line":
            points = [pt(nx, ny) for nx, ny in shape[1]]
            draw.line(points, fill=stroke, width=width, joint="curve")
        elif kindname == "poly":
            points = [pt(nx, ny) for nx, ny in shape[1]]
            draw.line(points + [points[0]], fill=stroke, width=width, joint="curve")
        elif kindname == "circle":
            draw.ellipse(box(shape[1]), outline=stroke, width=width)
        elif kindname == "ellipse":
            draw.ellipse(box(shape[1]), outline=stroke, width=width)
        elif kindname == "arc":
            draw.arc(box(shape[1]), shape[2], shape[3], fill=stroke, width=width)
        elif kindname == "rect":
            draw.rectangle(box(shape[1]), outline=stroke, width=width)
        elif kindname == "ray":
            x1, y1, x2, y2 = shape[1]
            draw.line([pt(x1, y1), pt(x2, y2)], fill=stroke, width=width)
        else:
            raise ValueError(f"未知图形: {kindname}")

    return mask.resize((size, size), Image.LANCZOS)


def draw_icon(
    target: Image.Image,
    kind: str,
    x: int,
    y: int,
    color: tuple[int, int, int],
    size: int = ICON_SIZE,
) -> None:
    """在目标图上绘制一个图标。

    目标图须为 RGB。图标以掩膜合成方式叠加，不会覆盖背景像素。
    """
    mask = icon_mask(kind, size)
    solid = Image.new("RGB", (size, size), color)
    target.paste(solid, (int(x), int(y)), mask)
