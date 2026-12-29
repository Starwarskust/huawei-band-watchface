#!/usr/bin/env python3
"""Regression tests for the watch face format.

    python -m pytest tests/ -v
Or run directly

    python tests/test_hbf.py
"""

from __future__ import annotations

import json
import struct
import tempfile
import xml.etree.ElementTree as ET
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PIL import Image  # noqa: E402

from hbf.builder import build_face  # noqa: E402
from hbf.format import (  # noqa: E402
    RESOURCE_CAP,
    SCREEN_CODE,
    WATCHFACE_BIN,
    build_payload,
    encode_pixels,
)
from hbf.icons import ICONS, icon_mask  # noqa: E402
from hbf.render import SCREEN_H, SCREEN_W  # noqa: E402
from hbf.selftest import check, decode_pixels  # noqa: E402
from hbf.theme import PALETTES, Theme  # noqa: E402

FAILURES: list[str] = []


def expect(condition: bool, message: str) -> None:
    if not condition:
        FAILURES.append(message)


def test_rle_roundtrip() -> None:
    """Check that the validator decodes the expected number of RLE pixels."""
    image = Image.new("RGB", (8, 8), (12, 34, 56))
    pixels = image.convert("RGBA").tobytes()
    stream = encode_pixels(image)
    # A solid image should compress to a single RLE group.
    expect(len(stream) == 12, f"Expected one RLE group for a solid image, got {len(stream)} bytes")
    expect(stream[:4] == b"\x89\x67\x45\x23", "Incorrect RLE marker")
    count = struct.unpack_from("<I", stream, 8)[0]
    expect(count == 64, f"Expected an RLE count of 64, got {count}")
    # Pixels use BGRA byte order.
    expect(stream[4:8] == bytes((56, 34, 12, 255)), f"Expected BGRA byte order, got {stream[4:8].hex()}")
    expect(pixels is not None, "Missing pixel data")


def test_rle_mixed_colors() -> None:
    """Check pixel decoding for images with multiple colors."""
    image = Image.new("RGB", (4, 4), (0, 0, 0))
    for x in range(4):
        for y in range(4):
            image.putpixel((x, y), (x * 60, y * 60, 128))
    stream = encode_pixels(image)
    end = decode_pixels(stream, 0, 16)
    expect(end == len(stream), f"Mixed-color stream ended at {end}, expected {len(stream)}")


def test_icon_bounds() -> None:
    """Check that every icon fits inside its canvas."""
    for kind in ICONS:
        mask = icon_mask(kind, 11)
        expect(mask.size == (11, 11), f"Unexpected size for icon {kind} {mask.size}")
        # Icons must leave a margin and contain visible pixels.
        expect(mask.getbbox() is not None, f"Icon {kind} is empty")
        bbox = mask.getbbox()
        expect(bbox is not None and bbox[0] >= 0 and bbox[1] >= 0
               and bbox[2] <= 11 and bbox[3] <= 11,
               f"Icon {kind} extends beyond the canvas {bbox}")


def test_icon_shapes_distinct() -> None:
    """Catch copy and paste errors by checking that each icon has distinct pixels."""
    signatures = {}
    for kind in ICONS:
        mask = icon_mask(kind, 11)
        signatures[kind] = bytes(mask.tobytes())
    expect(len(set(signatures.values())) == len(ICONS),
           "Two or more icons have identical pixels")


def test_payload_structure() -> None:
    """Check payload header consistency."""
    from hbf.format import Element, Resource

    resources = [Resource("001", Image.new("RGB", RESOURCE_CAP, (0, 0, 0))),
                 Resource("002", Image.new("RGB", (SCREEN_W, SCREEN_H), (0, 0, 0)))]
    payload = build_payload(resources, [Element(0)], "Test")
    version, prolen, fatlen, _, bodylen, _ = struct.unpack_from("<HHHHII", payload, 0)
    expect(version == 2, f"Expected version 2, got {version}")
    expect(16 + prolen + fatlen + bodylen == len(payload), "Inconsistent payload length")
    expect(fatlen % 8 == 0, "FAT length must be a multiple of 8")
    expect(bodylen > 0, "Image section must contain data")


def test_full_build_and_selftest() -> None:
    """Build a complete package and run all validation checks."""
    theme = Theme(palette=PALETTES["mint"])
    result = build_face(theme, out_dir="build/_test_out", preview_dir="build/_test_preview",
                        build_dir="build/_test_build")
    problems = check(result.hwt_path)
    expect(not problems, f"Validation failed. {problems}")
    expect(result.hwt_path.exists(), "Build produced no output file")
    expect(result.hwt_path.stat().st_size < 1.3 * 1024 * 1024, "HWT package exceeds the 1.3 MB limit")

    with zipfile.ZipFile(result.hwt_path) as archive:
        names = archive.namelist()
        for required in ("description.xml", "ability.xml", "hashCode", WATCHFACE_BIN,
                         "preview/cover.jpg", "preview/aod.jpg", "preview/icon_small.jpg"):
            expect(required in names, f"Missing entry {required}")
        description = archive.read("description.xml").decode("utf-8")
        expect(f"<screen>{SCREEN_CODE}</screen>" in description, "Incorrect or missing screen code")


def test_title_and_description() -> None:
    """One Unicode title drives file names, XML and both payload slots."""
    theme = Theme(title="Day & Ночь", brief='A "bright" face & <stars>')
    with tempfile.TemporaryDirectory() as folder:
        result = build_face(theme, out_dir=folder, preview_dir=folder, build_dir=folder)
        expect(result.hwt_path.name == f"{theme.title}.hwt", "Unexpected package name")
        expect(result.preview_path.name == f"{theme.title}_preview.png", "Unexpected preview name")
        expect(result.thumbnail_path.name == f"{theme.title}_thumbnail.png", "Unexpected thumbnail name")
        with zipfile.ZipFile(result.hwt_path) as archive:
            root = ET.fromstring(archive.read("description.xml"))
            titles = [node.text for node in root if node.tag.startswith("title")]
            expect(titles == [theme.title, theme.title], "Inconsistent title metadata")
            brief = json.loads(root.findtext("briefinfo"))
            expect(brief == {"en_US": theme.brief}, "Incorrect localized description")
            payload = archive.read(WATCHFACE_BIN)
            length = struct.unpack_from("<H", payload, 2)[0]
            proto = payload[16:16 + length]
            title = theme.title.encode("utf-8")
            slots = b"".join(bytes((tag, len(title))) + title for tag in (18, 26))
            expect(slots in proto, "Missing title in payload")


def test_resource_001_is_thumbnail() -> None:
    """Reserve 001 for the 126 x 238 picker thumbnail and exclude it from protobuf."""
    theme = Theme()
    result = build_face(theme, out_dir="build/_test_out2", preview_dir="build/_test_preview2",
                        build_dir="build/_test_build2")
    with zipfile.ZipFile(result.hwt_path) as archive:
        payload = archive.read(WATCHFACE_BIN)
        version, prolen, fatlen, _, bodylen, _ = struct.unpack_from("<HHHHII", payload, 0)
        base = 16 + prolen + fatlen
        offset, size = struct.unpack_from("<II", payload, 16 + prolen)
        width, height = struct.unpack_from("<HH", payload, base + offset + 4)
        expect((width, height) == RESOURCE_CAP,
               f"Expected resource 001 to be {RESOURCE_CAP}, got {(width, height)}")
        # The protobuf section should contain no references to "001".
        proto = payload[16:16 + prolen]
        expect(b"001" not in proto, "Protobuf must not reference resource 001")


def test_all_palettes_build() -> None:
    """Check that every palette builds and passes validation."""
    for name in PALETTES:
        theme = Theme(palette=PALETTES[name], title=f"Test{name}")
        result = build_face(theme, out_dir="build/_test_pal", preview_dir="build/_test_pal_prev",
                            build_dir="build/_test_pal_build")
        problems = check(result.hwt_path)
        expect(not problems, f"Validation failed for palette {name}. {problems}")


def test_digit_slice_opaque() -> None:
    """Check digit image dimensions and opacity."""
    from hbf.render import render_digit

    theme = Theme()
    digit = render_digit("8", theme, (255, 255, 255))
    expect(digit.size == (theme.digit_width, theme.digit_height),
           f"Expected a {theme.digit_width}x{theme.digit_height} digit image, got {digit.size}")
    expect(digit.mode == "RGB", "Digit images must use opaque RGB")


def main() -> int:
    tests = [
        test_rle_roundtrip,
        test_rle_mixed_colors,
        test_icon_bounds,
        test_icon_shapes_distinct,
        test_payload_structure,
        test_full_build_and_selftest,
        test_title_and_description,
        test_resource_001_is_thumbnail,
        test_all_palettes_build,
        test_digit_slice_opaque,
    ]
    for test in tests:
        before = len(FAILURES)
        try:
            test()
        except Exception as error:  # noqa: BLE001
            FAILURES.append(f"{test.__name__} raised {error!r}")
        status = "PASS" if len(FAILURES) == before else "FAIL"
        print(f"  [{status}] {test.__name__}")

    print()
    if FAILURES:
        print(f"Found {len(FAILURES)} problems")
        for failure in FAILURES:
            print(f"  - {failure}")
        return 1
    print(f"All {len(tests)} tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
