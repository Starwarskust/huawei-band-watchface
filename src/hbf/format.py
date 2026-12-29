"""Binary payload encoder for Huawei wearable watch faces (.hwt).

Target screen size is 194 x 368 (HWHD07) on Huawei Band
models 6, 7, 8, 9 and 10.

The format derives from observations of public .hwt packages. It contains
no vendor source code or specification text. See docs/FORMAT.md.

Payload structure::

    +--------------+------------+---------+----------------------+
    | header 16 B  | protobuf  | FAT    | body (images)         |
    +--------------+------------+---------+----------------------+

Little-endian header layout ``<HHHHII>``

===========  ======  =========================================
Offset       Size   Meaning
===========  ======  =========================================
0            2      version, must be 2
2            2      prolen, protobuf size in bytes
4            2      fatlen, FAT size in bytes (8 per entry)
6            2      reserved, 0
8            4      bodylen, image data size in bytes
12           4      reserved, 0
===========  ======  =========================================

The payload must satisfy ``16 + prolen + fatlen + bodylen == len(payload)``.
"""

from __future__ import annotations

import hashlib
import json
import struct
import zipfile
from xml.sax.saxutils import escape
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

from PIL import Image

__all__ = [
    "SCREEN_W",
    "SCREEN_H",
    "SCREEN_CODE",
    "RESOURCE_CAP",
    "WATCHFACE_BIN",
    "Resource",
    "FaceSpec",
    "encode_pixels",
    "build_payload",
    "assemble_hwt",
]

SCREEN_W = 194
SCREEN_H = 368
SCREEN_CODE = "HWHD07"

#: The picker expects a thumbnail of this size in resource slot 001.
RESOURCE_CAP = (126, 238)

#: Name of the binary watch face entry in the .hwt archive.
WATCHFACE_BIN = "com.huawei.watchface"

#: BGRA image block header (4 bytes per pixel). The RGB565 variant is unused here.
_IMAGE_MARK = b"\x45\x23\x88\x88"

#: Signature at the start of the image section.
_BODY_SIG = b"\x55\x55\x55\x55\x01\x00\x00\x01"

#: Run-length encoding marker.
_RLE_MARK = b"\x89\x67\x45\x23"


# --------------------------------------------------------------------------
# BGRA run-length encoding for image data
# --------------------------------------------------------------------------
def encode_pixels(image: Image.Image) -> bytes:
    """Encode an image as a run-length encoded BGRA stream.

    Encode four or more identical pixels as a marker, a four-byte BGRA value
    and a count. Write shorter runs literally to avoid unnecessary overhead.
    """
    raw = image.convert("RGBA").tobytes()
    total = len(raw) // 4
    out = bytearray()
    i = 0
    while i < total:
        pixel = raw[i * 4:i * 4 + 4]
        run = 1
        while i + run < total and raw[(i + run) * 4:(i + run) * 4 + 4] == pixel:
            run += 1
        r, g, b, a = pixel
        wire = bytes((b, g, r, a))
        if run > 3:
            out += _RLE_MARK + wire + struct.pack("<I", run)
        else:
            out += wire * run
        i += run
    return bytes(out)


def _image_block(image: Image.Image) -> bytes:
    """Wrap an image in a block with its header, dimensions and pixel stream."""
    width, height = image.size
    return _IMAGE_MARK + struct.pack("<HH", width, height) + encode_pixels(image)


# --------------------------------------------------------------------------
# Protobuf encoding primitives
# --------------------------------------------------------------------------
def _varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _tag(field: int, wire: int) -> bytes:
    return _varint((field << 3) | wire)


def pb_var(field: int, value: int) -> bytes:
    """Encode a variable-length integer field."""
    return _tag(field, 0) + _varint(value)


def pb_bytes(field: int, data: bytes | str) -> bytes:
    """Encode a length-delimited string or nested message."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    return _tag(field, 2) + _varint(len(data)) + data


def _point(x: int, y: int) -> bytes:
    return pb_var(1, x) + pb_var(2, y)


def _rect(x: int, y: int, w: int, h: int) -> bytes:
    return pb_var(1, x) + pb_var(2, y) + pb_var(3, w) + pb_var(4, h)


def _color(r: int, g: int, b: int, a: int = 255) -> bytes:
    return pb_var(1, r) + pb_var(2, g) + pb_var(3, b) + pb_var(4, a)


# --------------------------------------------------------------------------
# Layer model
# --------------------------------------------------------------------------
#: Ambient modes are 0 for normal only, 1 for AOD only and 2 for both.
AMBIENT_NORMAL_ONLY = 0
AMBIENT_ONLY = 1
AMBIENT_BOTH = 2

#: Layer.draw_type
DRAW_TEXT = 0
DRAW_SINGLE = 1
DRAW_SELECTED = 2

#: Observed data identifiers (value_type).
DATA_STEPS = 0
DATA_CALORIES = 1
DATA_HEART_RATE = 2
DATA_TEMPERATURE = 4
DATA_BATTERY = 9
DATA_DAY = 17
DATA_MONTH = 51
DATA_HOUR_HIGH = 59
DATA_HOUR_LOW = 60
DATA_MINUTE_HIGH = 61
DATA_MINUTE_LOW = 62
DATA_SLEEP = 142
DATA_WEEKDAY = 231

#: Observed firmware font identifiers (font_type).
FONT_SMALL = 146
FONT_MEDIUM = 163
FONT_LARGE = 127


@dataclass
class Resource:
    """An image resource in the watch face.

    Each three-digit name ("001", "002", ...) corresponds to one FAT entry.
    """

    name: str
    image: Image.Image


@dataclass
class TextLayer:
    """Live data layer rendered using a firmware font.

    Place live data inside a :class:`Container`. Attaching it directly
    to an Element as a Layer left the field blank in device tests.
    """

    value_type: int
    rect: tuple[int, int, int, int]
    color: tuple[int, int, int] = (240, 244, 248)
    font_type: int = FONT_MEDIUM
    align: int = 1
    ambient_mode: int = AMBIENT_BOTH

    def to_bytes(self) -> bytes:
        body = pb_bytes(1, _rect(*self.rect))
        body += pb_bytes(2, _color(*self.color))
        body += pb_var(3, self.font_type)
        body += pb_var(4, self.align)
        body += pb_var(5, self.value_type)
        body += pb_var(7, self.ambient_mode)
        return body


@dataclass
class ImageLayer:
    """Static image layer for backgrounds, icons and similar graphics."""

    resource: str
    x: int = 0
    y: int = 0
    ambient_mode: int = AMBIENT_BOTH

    def to_bytes(self) -> bytes:
        return pb_bytes(1, self.resource) + pb_bytes(2, _point(self.x, self.y)) + pb_var(5, self.ambient_mode)


@dataclass
class DigitLayer:
    """Select a digit image by value.

    Use only for fixed-width fields with a known range. Give each of the four
    time digits its own layer and image set. A single layer shows only one digit.
    """

    resources: Sequence[str]
    x: int
    y: int
    value_type: int
    ambient_mode: int = AMBIENT_BOTH

    def to_bytes(self) -> bytes:
        body = b"".join(pb_bytes(1, name) for name in self.resources)
        body += pb_bytes(2, _point(self.x, self.y))
        body += pb_var(3, self.value_type)
        body += pb_var(6, self.ambient_mode)
        return body


@dataclass
class Container:
    """Container for live data."""

    index: int
    rect: tuple[int, int, int, int]
    text: TextLayer

    def to_bytes(self) -> bytes:
        body = pb_var(1, self.index)
        body += pb_var(2, 0)
        body += pb_bytes(5, _rect(*self.rect))
        body += pb_bytes(6, self.text.to_bytes())
        body += pb_bytes(7, b"")
        body += pb_var(8, 10)
        return body


@dataclass
class Element:
    """A functional section of the watch face.

    Labels identify the background (0), time (1) and data containers (3).
    Duplicate Element labels can conflict and hide data fields.
    """

    label: int
    layers: list[bytes] = field(default_factory=list)
    containers: list[Container] = field(default_factory=list)

    def to_bytes(self) -> bytes:
        body = pb_var(1, self.label) + pb_var(2, 0)
        for layer in self.layers:
            body += pb_bytes(5, layer)
        for container in self.containers:
            body += pb_bytes(8, container.to_bytes())
        return body


def _layer(index: int, draw_type: int, payload: bytes, field_no: int) -> bytes:
    return pb_var(1, index) + pb_var(2, draw_type) + pb_bytes(field_no, payload)


# --------------------------------------------------------------------------
# Payload assembly
# --------------------------------------------------------------------------
def build_payload(
    resources: Sequence[Resource],
    elements: Sequence[Element],
    title: str,
) -> bytes:
    """Assemble resources and layers into a watch face payload."""
    proto = b"".join(pb_bytes(1, element.to_bytes()) for element in elements)
    # Mirror the same title in both firmware slots.
    proto += pb_bytes(2, title)
    proto += pb_bytes(3, title)
    proto += pb_bytes(4, SCREEN_CODE)

    blocks: list[bytes] = []
    fat: list[tuple[int, int]] = []
    body = bytearray(_BODY_SIG)
    for resource in resources:
        block = _image_block(resource.image)
        fat.append((len(body), len(block)))
        body += block

    fat_bytes = b"".join(struct.pack("<II", offset, size) for offset, size in fat)
    header = struct.pack("<HHHHII", 2, len(proto), len(fat_bytes), 0, len(body), 0)
    payload = header + proto + fat_bytes + bytes(body)

    version, prolen, fatlen, _, bodylen, _ = struct.unpack_from("<HHHHII", payload, 0)
    assert 16 + prolen + fatlen + bodylen == len(payload), "Payload length does not match the header"
    assert version == 2, f"Expected payload version 2, got {version}"
    return payload


# --------------------------------------------------------------------------
# Assemble the .hwt archive
# --------------------------------------------------------------------------
#: The format requires a fixed capability bitmap in ability.xml.
#: These values have passed device tests. Test any recalculated bitmaps
#: on the band again, as some fields may otherwise appear blank.
ABILITY_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n        <attribute>\n'
    "            <dataType>00000000001000000000010001000000,"
    "00000000000000000000000000000000,0000000000000000000000</dataType>\n"
    "            <valueType>10001000000000000100000000000000,"
    "00000000000001000000011110000000,00000000000000000000000000000000,"
    "00000000000000000000000000000000,00001000000000000000000000000000,"
    "00000000000000000000000000000000,00000000000000000000000000000000,"
    "00000000000000000000000000000000,00000000000000000000000000000000,"
    "00000000000000000000000000000000,00000000000000000000000000000000,"
    "00000000000000000000000000000000,00000000000000000000000000000000,"
    "00000000000000000000000000000000,00000000000000000000000000000000,"
    "00000000000000000000000000000000,00000000000000000000000000000000,"
    "00000000000000000000000000000000,00000000000000000000000000000000,"
    "0000</valueType>\n"
    "            <xmlType>10101100000000000000000000000000,00</xmlType>\n"
    "        </attribute>"
)

#: The fourth hashCode segment has two observed values independent of package contents.
HASH_TAIL = "A75D19EA7A43F155C52B564310E34E463A05BC2CC110326121290C645829106D"

_DESCRIPTION_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<HwTheme>
    <title>{title}</title>
    <title-cn>{title}</title-cn>
    <author>{author}</author>
    <designer>{designer}</designer>
    <screen>{screen}</screen>
    <version>{version}</version>
    <font>Default</font>
    <font-cn>Default</font-cn>
    <briefinfo>{brief}</briefinfo>
</HwTheme>
"""


@dataclass
class FaceSpec:
    """Complete metadata for a .hwt package."""

    title: str
    brief: str = "Custom watch face"
    author: str = "WZY"
    designer: str = "WZY"
    version: str = "2.2.1"


def assemble_hwt(
    payload: bytes,
    spec: FaceSpec,
    cover: bytes,
    icon_small: bytes,
    aod: bytes,
    out_path: str | Path,
) -> Path:
    """Package the payload and previews into an installable .hwt file.

    Archive entries

    * ``com.huawei.watchface`` holds the watch face payload.
    * ``description.xml`` records the title, author, screen ID and version.
    * ``ability.xml`` declares data capabilities as bitmaps.
    * ``hashCode`` contains four comma-separated uppercase SHA-256 strings.
    * ``preview/cover.jpg`` shows the full watch face (506 x 960).
    * ``preview/icon_small.jpg`` is the list icon (206 x 390).
    * ``preview/aod.jpg`` shows the simplified AOD with fewer elements (506 x 960).
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    description = _DESCRIPTION_TEMPLATE.format(
        title=escape(spec.title),
        author=escape(spec.author),
        designer=escape(spec.designer),
        screen=SCREEN_CODE,
        version=escape(spec.version),
        brief=escape(json.dumps({"en_US": spec.brief}, ensure_ascii=False)),
    ).encode("utf-8")
    ability = ABILITY_XML.encode("utf-8")

    hashes = [
        hashlib.sha256(description).hexdigest().upper(),
        hashlib.sha256(payload).hexdigest().upper(),
        hashlib.sha256(ability).hexdigest().upper(),
        HASH_TAIL,
    ]

    with zipfile.ZipFile(out_path, "w") as archive:
        archive.writestr("ability.xml", ability, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr(WATCHFACE_BIN, payload, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("description.xml", description, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("hashCode", ",".join(hashes).encode(), compress_type=zipfile.ZIP_DEFLATED)
        directory = zipfile.ZipInfo("preview/")
        directory.compress_type = zipfile.ZIP_STORED
        archive.writestr(directory, b"")
        archive.writestr("preview/cover.jpg", cover, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("preview/aod.jpg", aod, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("preview/icon_small.jpg", icon_small, compress_type=zipfile.ZIP_DEFLATED)

    return out_path


def resource_names(count: int, start: int = 1) -> list[str]:
    """Generate consecutive three-digit resource names starting at ``start``."""
    return [f"{index + start:03d}" for index in range(count)]
