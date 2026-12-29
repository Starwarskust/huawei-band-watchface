"""Draw watch face icons.

Draw each icon on its own square canvas. Earlier versions drew directly on
the background using absolute coordinates. The moon cutout and sun rays
extended past the origin and erased parts of the card accent bar.
Under magnification, the heart looked like two dots and a point.

The separate canvas clips overflowing strokes without affecting the background.
"""

from __future__ import annotations

import math

from PIL import Image, ImageDraw

__all__ = ["ICONS", "draw_icon", "icon_mask"]

#: Icon side length in pixels. The background uses 4x supersampling. Icons use their final size.
ICON_SIZE = 11

#: Define each icon in normalized coordinates from 0 to 1.
#: Use outlines so small solid shapes do not blur together.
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
    """Generate an alpha mask for an icon in L mode.

    Draw on a separate ``size*scale`` canvas and resize to ``size``.
    Normalized coordinates keep the strokes within the canvas.
    """
    spec = ICONS.get(kind)
    if spec is None:
        raise KeyError(f"Unknown icon {kind}. Available icons {sorted(ICONS)}")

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
            raise ValueError(f"Unknown shape {kindname}")

    return mask.resize((size, size), Image.LANCZOS)


def draw_icon(
    target: Image.Image,
    kind: str,
    x: int,
    y: int,
    color: tuple[int, int, int],
    size: int = ICON_SIZE,
) -> None:
    """Draw an icon on the target image.

    Use an RGB target. Mask compositing preserves the surrounding background pixels.
    """
    mask = icon_mask(kind, size)
    solid = Image.new("RGB", (size, size), color)
    target.paste(solid, (int(x), int(y)), mask)
