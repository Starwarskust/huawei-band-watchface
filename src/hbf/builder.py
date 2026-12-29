"""Render a theme and build an installable .hwt package.

Resource slot conventions

* Reserve ``001`` for the 126 x 238 picker thumbnail. Never reference it in protobuf.
* Layer resources start at ``002``.

The system displays ``001`` in a fixed 126 x 238 frame. A 194 x 368 background
in that slot overflows into neighboring cards. The picker crops the top and
bottom of the thumbnail and the large time digits disappear.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

from .format import (
    AMBIENT_BOTH,
    DATA_BATTERY,
    DATA_CALORIES,
    DATA_DAY,
    DATA_HEART_RATE,
    DATA_HOUR_HIGH,
    DATA_HOUR_LOW,
    DATA_MINUTE_HIGH,
    DATA_MINUTE_LOW,
    DATA_MONTH,
    DATA_SLEEP,
    DATA_STEPS,
    DATA_TEMPERATURE,
    DATA_WEEKDAY,
    FONT_SMALL,
    Resource,
    Container,
    DigitLayer,
    Element,
    FaceSpec,
    ImageLayer,
    TextLayer,
    assemble_hwt,
    build_payload,
    resource_names,
)
from .render import ROW1_METRICS, ROW2_METRICS, render_aod, render_background, render_digit
from .theme import SANS_B, Theme, load_font

__all__ = ["BuildResult", "build_face"]

#: Size of resource 001, the thumbnail in the watch face picker.
THUMB_SIZE = (126, 238)

#: Preview dimensions.
COVER_SIZE = (506, 960)
ICON_SIZE = (206, 390)


@dataclass
class BuildResult:
    """Build artifacts."""

    hwt_path: Path
    cover_path: Path
    icon_path: Path
    aod_path: Path
    thumbnail_path: Path
    preview_path: Path
    payload_size: int
    resource_count: int

    def summary(self) -> str:
        return (
            f"{self.hwt_path.name} | Payload {self.payload_size}B | "
            f"{self.resource_count} resources | Package {self.hwt_path.stat().st_size}B"
        )


def _time_layers(theme: Theme, digit_names: list[str]) -> list[bytes]:
    """Build four layers for the time digits.

    Split HH:MM into tens and units for hours and minutes. Give each layer
    its own digit images. A single layer displays only one digit on the band.
    Draw the colon in the gap on the background to save a layer.
    """
    x0, x1, x2, x3 = theme.time_x
    y = theme.time_y
    ambient = AMBIENT_BOTH if theme.ambient else 0
    layers = [
        DigitLayer(digit_names[:3], x0, y, DATA_HOUR_HIGH, ambient),
        DigitLayer(digit_names, x1, y, DATA_HOUR_LOW, ambient),
        DigitLayer(digit_names[:6], x2, y, DATA_MINUTE_HIGH, ambient),
        DigitLayer(digit_names, x3, y, DATA_MINUTE_LOW, ambient),
    ]
    return [
        bytes([0]) for _ in ()
    ] + [
        # Layer(index, draw_type, payload, field_no)
        _layer_bytes(index, 2, layer.to_bytes(), 5)
        for index, layer in enumerate(layers)
    ]


def _layer_bytes(index: int, draw_type: int, payload: bytes, field_no: int) -> bytes:
    from .format import pb_bytes, pb_var

    return pb_var(1, index) + pb_var(2, draw_type) + pb_bytes(field_no, payload)


def _data_containers(theme: Theme) -> list[Container]:
    """Six live metric containers.

    This layout requires a Container for live data. Attaching the layer
    directly to an Element left the field blank in device tests.
    """
    ambient = AMBIENT_BOTH if theme.ambient else 0
    containers: list[Container] = []

    # Date header with month, day and weekday
    containers.append(Container(
        0, (40, theme.date_y, 34, 22),
        TextLayer(DATA_MONTH, (40, theme.date_y, 34, 22),
                  theme.palette.text_secondary, FONT_SMALL, 2, ambient),
    ))
    containers.append(Container(
        1, (80, theme.date_y, 34, 22),
        TextLayer(DATA_DAY, (80, theme.date_y, 34, 22),
                  theme.palette.text_secondary, FONT_SMALL, 0, ambient),
    ))
    containers.append(Container(
        2, (122, theme.date_y, 46, 22),
        TextLayer(DATA_WEEKDAY, (122, theme.date_y, 46, 22),
                  theme.palette.text_secondary, FONT_SMALL, 0, ambient),
    ))

    # First row of heart rate, sleep and weather cards
    for index, (cx, metric) in enumerate(zip(theme.card_columns, ROW1_METRICS)):
        containers.append(Container(
            3 + index, (cx - 36, theme.row1_value_y - 4, 72, 38),
            TextLayer(metric.value_type, (cx - 32, theme.row1_value_y, 64, 30),
                      theme.palette.text_primary, 163, 1, ambient),
        ))

    # Second row of step count, calories and battery cards
    for index, (cx, metric) in enumerate(zip(theme.card_columns, ROW2_METRICS)):
        containers.append(Container(
            6 + index, (cx - 36, theme.row2_value_y - 4, 72, 38),
            TextLayer(metric.value_type, (cx - 32, theme.row2_value_y, 64, 30),
                      theme.palette.text_primary, 163, 1, ambient),
        ))

    return containers


def build_face(
    theme: Theme,
    out_dir: str | Path = "output",
    preview_dir: str | Path = "preview",
    build_dir: str | Path = "build",
) -> BuildResult:
    """Build a watch face and return paths to all artifacts."""
    out_dir = Path(out_dir)
    preview_dir = Path(preview_dir)
    build_dir = Path(build_dir)
    for directory in (out_dir, preview_dir, build_dir):
        directory.mkdir(parents=True, exist_ok=True)

    palette = theme.palette
    background = render_background(theme)

    # White hour digits and accent-colored minute digits
    white_digits = [render_digit(str(i), theme, palette.text_primary) for i in range(10)]
    accent_digits = [render_digit(str(i), theme, palette.accent) for i in range(10)]

    # Reserve 001 for the picker thumbnail. Layer resources start at 002.
    background_name = "002"
    white_names = resource_names(10, 3)      # 003..012
    accent_names = resource_names(10, 13)    # 013..022

    resources: list[Resource] = []
    preview = background.copy()

    # Paste the actual digit images for a pixel-accurate preview.
    for character, x, images in (("1", theme.time_x[0], white_digits),
                                 ("2", theme.time_x[1], white_digits),
                                 ("4", theme.time_x[2], accent_digits),
                                 ("7", theme.time_x[3], accent_digits)):
        preview.paste(images[int(character)], (x, theme.time_y))

    _draw_preview_data(preview, theme)
    thumbnail = preview.resize(THUMB_SIZE, Image.LANCZOS)

    resources.append(Resource("001", thumbnail))
    resources.append(Resource(background_name, background))
    for name, image in zip(white_names, white_digits):
        resources.append(Resource(name, image))
    for name, image in zip(accent_names, accent_digits):
        resources.append(Resource(name, image))

    # Protobuf layer structure
    elements = [
        # Label 0 holds the background.
        Element(0, [_layer_bytes(0, 1, ImageLayer(background_name, 0, 0,
                                                   AMBIENT_BOTH if theme.ambient else 0).to_bytes(), 4)]),
        # Label 1 holds the time.
        Element(1, _time_layers(theme, white_names)),
        # Label 3 holds the data containers.
        Element(3, containers=_data_containers(theme)),
    ]

    payload = build_payload(resources, elements, theme.title)
    version, prolen, fatlen, _, bodylen, _ = struct.unpack_from("<HHHHII", payload, 0)
    assert 16 + prolen + fatlen + bodylen == len(payload)

    # Previews
    cover_path = build_dir / "cover.jpg"
    icon_path = build_dir / "icon.jpg"
    aod_path = build_dir / "aod.jpg"
    preview.resize(COVER_SIZE, Image.LANCZOS).save(cover_path, quality=93, optimize=True)
    preview.resize(ICON_SIZE, Image.LANCZOS).save(icon_path, quality=93, optimize=True)

    aod = render_aod(theme)
    aod.save(aod_path, quality=93, optimize=True)

    thumbnail_path = preview_dir / f"{theme.title}_thumbnail.png"
    preview_path = preview_dir / f"{theme.title}_preview.png"
    thumbnail.resize((THUMB_SIZE[0] * 3, THUMB_SIZE[1] * 3), Image.LANCZOS).save(thumbnail_path)
    preview.resize((582, 1104), Image.LANCZOS).save(preview_path)

    # Package assembly
    hwt_path = out_dir / f"{theme.title}.hwt"
    assemble_hwt(
        payload,
        FaceSpec(title=theme.title, brief=theme.brief),
        cover=cover_path.read_bytes(),
        icon_small=icon_path.read_bytes(),
        aod=aod_path.read_bytes(),
        out_path=hwt_path,
    )

    return BuildResult(
        hwt_path=hwt_path,
        cover_path=cover_path,
        icon_path=icon_path,
        aod_path=aod_path,
        thumbnail_path=thumbnail_path,
        preview_path=preview_path,
        payload_size=len(payload),
        resource_count=len(resources),
    )


def _draw_preview_data(preview: Image.Image, theme: Theme) -> None:
    """Draw sample live data on the preview.

    Use these values to check the layout. The firmware renders actual values on the band.
    """
    draw = ImageDraw.Draw(preview)
    palette = theme.palette

    date_font = load_font(SANS_B, 14)
    draw.text((46, theme.date_y + 2), "11", font=date_font, fill=palette.text_secondary)
    draw.text((80, theme.date_y + 2), "05", font=date_font, fill=palette.text_secondary)
    draw.text((75, theme.date_y + 3), "/", font=load_font(SANS_B, 13),
              fill=palette.text_secondary)

    value_font = load_font(SANS_B, 21)
    for cx, value in zip(theme.card_columns, ("72", "7h32", "24")):
        bbox = draw.textbbox((0, 0), value, font=value_font)
        draw.text((cx - (bbox[2] - bbox[0]) / 2 - bbox[0], theme.row1_value_y),
                  value, font=value_font, fill=palette.text_primary)
    for cx, value in zip(theme.card_columns, ("7645", "328", "86%")):
        bbox = draw.textbbox((0, 0), value, font=value_font)
        draw.text((cx - (bbox[2] - bbox[0]) / 2 - bbox[0], theme.row2_value_y),
                  value, font=value_font, fill=palette.text_primary)
