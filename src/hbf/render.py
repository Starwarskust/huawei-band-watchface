"""Render a theme as a 194 x 368 background and individual image resources.

Draw static graphics on the background and use layers for dynamic data.

The band displays the background pixel for pixel. Firmware fonts, alignment
and data availability affect TEXT and SelectedRes. Draw cards, icons,
waveforms, ticks and dividers on the background. Use layers for changing values.

========================  ==========================================
Element                   Implementation
========================  ==========================================
Cards and line icons      Background pixels
ECG waveform and ruler    Background pixels
Colon, slash, degree      Background pixels
Hours and minutes         Two digit sets (SelectedRes)
Date, HR, sleep, weather  TEXT + Container
Steps, kcal, battery      TEXT + Container
========================  ==========================================

This keeps the preview consistent and avoids gaps from unsupported decorative layers.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PIL import Image, ImageDraw

from .icons import ICON_SIZE, draw_icon
from .theme import SANS, SANS_B, Theme, load_font

__all__ = ["SCREEN_W", "SCREEN_H", "MetricSlot", "render_background", "render_digit", "render_aod"]

SCREEN_W = 194
SCREEN_H = 368

#: Supersample at 4x to keep one-pixel lines and rounded corners clean after resizing.
SUPERSAMPLE = 4


@dataclass(frozen=True)
class MetricSlot:
    """A slot for a metric card.

    value_type is the firmware data ID. See the DATA_* constants in format.py.
    """

    icon: str
    label: str
    value_type: int
    #: Optional static unit suffix drawn on the background next to the value.
    suffix: str = ""


#: First row of heart rate, sleep and weather cards.
ROW1_METRICS = (
    MetricSlot("heart", "Heart rate", 2),
    MetricSlot("moon", "Sleep", 142),
    MetricSlot("sun", "Weather", 4, "°"),
)

#: Second row of step count, calories and battery cards.
ROW2_METRICS = (
    MetricSlot("steps", "Steps", 0),
    MetricSlot("flame", "kcal", 1),
    MetricSlot("battery", "Battery", 9),
)


def _font(path: str, size: float, scale: int = SUPERSAMPLE) -> object:
    return load_font(path, max(1, int(round(size * scale))))


def _text_center(draw: ImageDraw.ImageDraw, cx: float, y: float, text: str, font, fill) -> None:
    """Center the text horizontally at cx with its top at y."""
    bbox = draw.textbbox((0, 0), text, font=font)
    draw.text((cx - (bbox[2] - bbox[0]) / 2 - bbox[0], y - bbox[1]), text, font=font, fill=fill)


def render_background(theme: Theme) -> Image.Image:
    """Draw the main background (194 x 368).

    Render all decorations here. The band displays them pixel for pixel.
    """
    palette = theme.palette
    scale = SUPERSAMPLE
    width = SCREEN_W * scale
    height = SCREEN_H * scale
    image = Image.new("RGB", (width, height), palette.background)
    draw = ImageDraw.Draw(image)

    hairline_px = max(1, scale // 2)

    def hline(x1: float, x2: float, y: float, color) -> None:
        draw.rectangle(
            [int(x1 * scale), int(y * scale), int(x2 * scale), int(y * scale) + hairline_px],
            fill=color,
        )

    # Header with vertical marker, date and status dots
    draw.rectangle([int(14 * scale), int(10 * scale), int(16 * scale), int(30 * scale)],
                   fill=palette.accent)
    for index, x in enumerate((164, 170, 176)):
        radius = 1.4
        color = palette.accent if index == 0 else palette.surface_edge
        draw.ellipse(
            [int((x - radius) * scale), int((22 - radius) * scale),
             int((x + radius) * scale), int((22 + radius) * scale)],
            fill=color,
        )
    # Put the slash between the month (right edge at 74) and day (left edge at 80).
    slash_font = _font(SANS_B, 13)
    draw.text((int(75 * scale), int(15 * scale)), "/", font=slash_font,
              fill=palette.text_secondary)
    hline(14, 180, 40, palette.hairline)
    draw.rectangle([int(14 * scale), int(39 * scale), int(44 * scale), int(41 * scale)],
                   fill=palette.accent)

    # Ruler above the time
    for index, x in enumerate(range(14, 181, 6)):
        if 94 <= x <= 106:
            color, length = palette.accent, 7
        elif index % 5 == 0:
            color, length = palette.text_secondary, 6
        else:
            color, length = palette.surface_edge, 3
        draw.rectangle(
            [int(x * scale), int(52 * scale), int(x * scale) + hairline_px, int((52 + length) * scale)],
            fill=color,
        )

    # Place the colon in the gap between digits at x = 97..109.
    for cy in (90, 118):
        radius = 2.2
        draw.ellipse(
            [int((103 - radius) * scale), int((cy - radius) * scale),
             int((103 + radius) * scale), int((cy + radius) * scale)],
            fill=palette.accent,
        )

    # Divider below the time
    hline(14, 180, 152, palette.hairline)
    draw.rectangle([int(14 * scale), int(151 * scale), int(44 * scale), int(153 * scale)],
                   fill=palette.accent)

    # Section heading and ECG waveform
    # Left-align the heading so the viewport does not clip the left edge.
    draw.text((int(14 * scale), int(159 * scale)), "Today",
              font=_font(SANS, 8), fill=palette.text_secondary)
    radius = 1.8
    draw.ellipse(
        [int((176 - radius) * scale), int((163 - radius) * scale),
         int((176 + radius) * scale), int((163 + radius) * scale)],
        fill=palette.accent,
    )
    waveform = [
        (14, 180), (46, 180), (53, 180), (58, 173), (63, 188), (68, 162), (73, 180),
        (96, 180), (103, 180), (108, 173), (113, 188), (118, 162), (123, 180), (180, 180),
    ]
    draw.line([(int(x * scale), int(y * scale)) for x, y in waveform],
              fill=palette.accent_dim, width=max(1, int(1.5 * scale)), joint="curve")
    for x, color in ((14, palette.accent), (180, palette.surface_edge)):
        radius = 1.8
        draw.ellipse(
            [int((x - radius) * scale), int((180 - radius) * scale),
             int((x + radius) * scale), int((180 + radius) * scale)],
            fill=color,
        )

    # Metric cards
    _render_cards(image, draw, theme, scale)

    # Segmented energy scale at the bottom
    for index in range(20):
        x = 14 + index * 8.4
        if index < 8:
            color = palette.accent
        elif index < 12:
            color = palette.accent_dim
        else:
            color = (26, 28, 33)
        draw.rectangle([int(x * scale), int(344 * scale), int((x + 5) * scale), int(347 * scale)],
                       fill=color)

    return image.resize((SCREEN_W, SCREEN_H), Image.LANCZOS)


def _render_cards(image: Image.Image, draw: ImageDraw.ImageDraw, theme: Theme, scale: int) -> None:
    """Draw six metric cards in two rows.

    Give icons their own row above the firmware values and place labels below.
    Earlier layouts placed icons to the left of the values on the same line.
    Icons overlapped the numbers and stray strokes erased parts of the accent bar.
    """
    palette = theme.palette
    label_font = _font(SANS, 8.5)

    rows = (
        (theme.card1_y, theme.row1_label_y, ROW1_METRICS),
        (theme.card2_y, theme.row2_label_y, ROW2_METRICS),
    )

    for row_index, (card_y, label_y, metrics) in enumerate(rows):
        edge = (50, 54, 62) if row_index == 0 else palette.surface_edge
        value_y = theme.row1_value_y if row_index == 0 else theme.row2_value_y
        for col_index, (cx, metric) in enumerate(zip(theme.card_columns, metrics)):
            x0 = cx - theme.card_width // 2
            # Highlight the first card (heart rate).
            focus = row_index == 0 and col_index == 0
            accent = palette.accent if focus else palette.icon

            draw.rounded_rectangle(
                [int(x0 * scale), int(card_y * scale),
                 int((x0 + theme.card_width) * scale), int((card_y + theme.card_height) * scale)],
                radius=int(6 * scale), fill=palette.surface, outline=edge, width=max(1, scale // 2),
            )
            # Keep the short accent bar on the left, clear of the icon.
            draw.rectangle(
                [int(x0 * scale), int(card_y * scale),
                 int((x0 + (16 if focus else 10)) * scale), int((card_y + 2) * scale)],
                fill=accent,
            )

            # Give the icon its own row below the accent bar.
            icon_x = x0 + (theme.card_width - ICON_SIZE) // 2
            icon_y = card_y + 5
            draw_icon(image, metric.icon, icon_x * scale, icon_y * scale, accent,
                      size=ICON_SIZE * scale)

            # Leave row_value_y clear for the firmware to draw the value.
            # Label
            label = metric.label
            _text_center(draw, cx * scale, label_y * scale, label, label_font,
                         palette.text_secondary)
            # Align the unit suffix with the baseline to the right of the value.
            if metric.suffix:
                suffix_font = _font(SANS_B, 9)
                suffix_bbox = draw.textbbox((0, 0), metric.suffix, font=suffix_font)
                draw.text((int((cx + 11) * scale - suffix_bbox[0]),
                           int((value_y + 5) * scale)),
                          metric.suffix, font=suffix_font,
                          fill=palette.text_secondary)


def render_digit(character: str, theme: Theme, color: tuple[int, int, int]) -> Image.Image:
    """Render a single digit image.

    Use an opaque digit on a solid fill matching the background at this position.
    A mismatch produces visible boxes around digits on the band.
    """
    scale = SUPERSAMPLE
    width = theme.digit_width * scale
    height = theme.digit_height * scale
    image = Image.new("RGB", (width, height), theme.palette.background)
    draw = ImageDraw.Draw(image)

    font = _font(SANS_B, 48)
    bbox = draw.textbbox((0, 0), character, font=font)
    draw.text(
        ((width - (bbox[2] - bbox[0])) / 2 - bbox[0],
         (height - (bbox[3] - bbox[1])) / 2 - bbox[1]),
        character, font=font, fill=color,
    )
    return image.resize((theme.digit_width, theme.digit_height), Image.LANCZOS)


def render_aod(theme: Theme) -> Image.Image:
    """Render the simplified AOD preview (506 x 960).

    Limit lit pixels to outlined time digits and the date. AOD supports time, month,
    day, weekday, temperature and battery. It excludes steps, calories, pulse and sleep.
    """
    palette = theme.palette
    scale = 3
    width = SCREEN_W * scale
    height = SCREEN_H * scale
    image = Image.new("RGB", (width, height), palette.background)
    draw = ImageDraw.Draw(image)

    font = _font(SANS_B, 46)
    left, right = "01", "38"
    bbox_l = draw.textbbox((0, 0), left, font=font)
    bbox_r = draw.textbbox((0, 0), right, font=font)
    gap = 12 * scale
    w_left = bbox_l[2] - bbox_l[0]
    w_right = bbox_r[2] - bbox_r[0]
    x0 = (width - (w_left + gap + w_right)) / 2
    y0 = 118 * scale
    stroke = max(1, int(0.8 * scale))
    draw.text((x0 - bbox_l[0], y0 - bbox_l[1]), left, font=font, fill=palette.background,
              stroke_width=stroke, stroke_fill=(226, 232, 238))
    draw.text((x0 + w_left + gap - bbox_r[0], y0 - bbox_r[1]), right, font=font,
              fill=palette.background, stroke_width=stroke, stroke_fill=palette.accent)

    colon_x = x0 + w_left + gap / 2
    for cy in (y0 + 15 * scale, y0 + 34 * scale):
        radius = 2 * scale
        draw.ellipse([colon_x - radius, cy - radius, colon_x + radius, cy + radius],
                     fill=palette.accent)

    date_font = _font(SANS, 11)
    _text_center(draw, width / 2, 186 * scale, "11 / 05   Wed", date_font, (176, 184, 194))
    draw.rectangle([int(72 * scale), int(330 * scale), int(122 * scale), int(331 * scale)],
                   fill=palette.accent)

    return image.resize((506, 960), Image.LANCZOS)
