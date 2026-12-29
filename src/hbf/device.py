"""Draw a simulated band using geometric shapes without external assets."""

from __future__ import annotations

from PIL import Image, ImageDraw

__all__ = ["render_device"]

SCREEN_W = 194
SCREEN_H = 368


def render_device(face: Image.Image, scale: int = 2) -> Image.Image:
    """Place the watch face inside a simulated device case."""
    screen_w = SCREEN_W * scale
    screen_h = SCREEN_H * scale
    pad_x, pad_y = 24, 28
    case_w = screen_w + pad_x * 2
    case_h = screen_h + pad_y * 2
    strap, margin = 108, 26
    canvas_w = case_w + 96
    canvas_h = case_h + strap * 2 + margin * 2

    canvas = Image.new("RGB", (canvas_w, canvas_h), (237, 239, 242))
    draw = ImageDraw.Draw(canvas)
    center_x = canvas_w // 2
    case_top = margin + strap
    case_bottom = margin + strap + case_h

    band_w = int(case_w * 0.62)
    half = band_w // 2
    for y0, y1 in ((margin, case_top + 4), (case_bottom - 4, canvas_h - margin)):
        height = y1 - y0
        for i in range(height):
            t = i / max(1, height)
            level = 41 + int(9 * (1 - t if y0 == margin else t))
            draw.rectangle([center_x - half, y0 + i, center_x + half, y0 + i + 1],
                           fill=(level, level + 1, level + 3))
        if y0 == margin:
            draw.rounded_rectangle([center_x - half, y0, center_x + half, y0 + 20],
                                   radius=10, fill=(41, 42, 44))
        else:
            draw.rounded_rectangle([center_x - half, y1 - 20, center_x + half, y1],
                                   radius=10, fill=(32, 33, 35))

    draw.rounded_rectangle([center_x - case_w // 2, case_top, center_x + case_w // 2, case_bottom],
                           radius=50, fill=(19, 20, 22))
    draw.rounded_rectangle([center_x - case_w // 2, case_top, center_x + case_w // 2, case_bottom],
                           radius=50, outline=(74, 76, 80), width=2)
    canvas.paste(face.resize((screen_w, screen_h), Image.LANCZOS),
                 (center_x - screen_w // 2, case_top + pad_y))
    draw.rounded_rectangle([center_x + case_w // 2 - 1, case_top + case_h // 2 - 15,
                            center_x + case_w // 2 + 4, case_top + case_h // 2 + 15],
                           radius=3, fill=(82, 84, 88))
    return canvas
