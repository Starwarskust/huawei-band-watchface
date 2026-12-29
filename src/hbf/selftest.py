#!/usr/bin/env python3
"""Validate generated packages without external reference files or tools.

    python -m hbf.selftest output/xxx.hwt

Checks

1. The ZIP contains all required entries and ``description.xml`` declares ``HWHD07``.
2. ``version == 2`` and ``16 + prolen + fatlen + bodylen == len(payload)``.
3. The FAT has one entry per image block. Each resource decodes to ``w*h`` pixels
   and ends exactly where the next block starts.
4. Resource ``001`` is the 126 x 238 picker thumbnail.
5. The first three ``hashCode`` segments match their corresponding entries.
6. Protobuf contains no references to ``001``.
7. All three preview images exist and have the correct dimensions.
8. For 194 x 368, the payload limit is 0.8 MB and the HWT limit is 1.3 MB.
"""

from __future__ import annotations

import hashlib
import struct
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hbf.format import RESOURCE_CAP, WATCHFACE_BIN  # noqa: E402

COLOR_ID = b"\x89\x67\x45\x23"

#: Official size limits for 194 x 368.
MAX_RESOURCE_BYTES = 0.8 * 1024 * 1024
MAX_HWT_BYTES = 1.3 * 1024 * 1024

COVER_SIZE = (506, 960)
ICON_SIZE = (206, 390)


def decode_pixels(buffer: bytes, position: int, pixel_count: int) -> int:
    """Decode ``pixel_count`` pixels and return the end position."""
    index = position
    decoded = 0
    while decoded < pixel_count:
        if index + 4 > len(buffer):
            raise ValueError("Truncated pixel stream")
        if buffer[index:index + 4] == COLOR_ID:
            if index + 12 > len(buffer):
                raise ValueError("RLE group extends past the buffer")
            count = struct.unpack_from("<I", buffer, index + 8)[0]
            if not (0 < count and decoded + count <= pixel_count):
                raise ValueError(f"Invalid RLE count {count}")
            index += 12
            decoded += count
        else:
            index += 4
            decoded += 1
    return index


def _jpeg_size(data: bytes) -> tuple[int, int]:
    """Read JPEG dimensions without Pillow."""
    index = 2
    while index < len(data):
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                      0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            height, width = struct.unpack_from(">HH", data, index + 5)
            return width, height
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            index += 2
            continue
        length = struct.unpack_from(">H", data, index + 2)[0]
        index += 2 + length
    raise ValueError("JPEG dimensions not found")


def check(path: Path) -> list[str]:
    """Return a list of problems. An empty list means all checks passed."""
    problems: list[str] = []

    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        for required in ("description.xml", "ability.xml", "hashCode", WATCHFACE_BIN,
                         "preview/cover.jpg", "preview/aod.jpg", "preview/icon_small.jpg"):
            if required not in names:
                problems.append(f"Missing entry {required}")

        description = archive.read("description.xml").decode("utf-8", "ignore")
        if "<screen>HWHD07</screen>" not in description:
            problems.append("description.xml does not declare HWHD07")

        payload = archive.read(WATCHFACE_BIN)
        version, prolen, fatlen, _, bodylen, _ = struct.unpack_from("<HHHHII", payload, 0)
        if version != 2:
            problems.append(f"Expected payload version 2, got {version}")
        base = 16 + prolen + fatlen
        if base + bodylen != len(payload):
            problems.append("Header lengths do not match the payload size")
        if len(payload) > MAX_RESOURCE_BYTES:
            problems.append(f"Payload size {len(payload)}B exceeds the limit of {int(MAX_RESOURCE_BYTES)}B")

        fat = [struct.unpack_from("<II", payload, 16 + prolen + i * 8)
               for i in range(fatlen // 8)]

        for index, (offset, size) in enumerate(fat):
            position = base + offset
            width, height = struct.unpack_from("<HH", payload, position + 4)
            if index == 0 and (width, height) != RESOURCE_CAP:
                problems.append(
                    f"Resource 001 is {width}x{height}, expected {RESOURCE_CAP[0]}x{RESOURCE_CAP[1]}"
                    " (reserved for the picker)")
            try:
                end = decode_pixels(payload, position + 8, width * height)
            except ValueError as error:
                problems.append(f"Could not decode resource {index + 1:03d}. {error}")
                continue
            if end != base + offset + size:
                problems.append(
                    f"Resource {index + 1:03d} decoding boundary off by {end - (base + offset + size)} bytes")

        # Protobuf must never reference resource 001.
        proto = payload[16:16 + prolen]
        if b"\x0300\x01" in proto and b"001" in proto:
            problems.append("Protobuf references system-reserved resource 001")

        hashes = archive.read("hashCode").decode().split(",")
        if len(hashes) != 4:
            problems.append(f"Expected 4 hashCode segments, got {len(hashes)}")
        for i, entry in enumerate(("description.xml", WATCHFACE_BIN, "ability.xml")):
            if hashlib.sha256(archive.read(entry)).hexdigest().upper() != hashes[i]:
                problems.append(f"hashCode[{i}] does not match {entry}")

        for entry, expected in (("preview/cover.jpg", COVER_SIZE),
                                ("preview/aod.jpg", COVER_SIZE),
                                ("preview/icon_small.jpg", ICON_SIZE)):
            if entry in names:
                width, height = _jpeg_size(archive.read(entry))
                if (width, height) != expected:
                    problems.append(f"{entry} is {width}x{height}, expected {expected[0]}x{expected[1]}")

    if path.stat().st_size > MAX_HWT_BYTES:
        problems.append(f"HWT size {path.stat().st_size}B exceeds the limit of {int(MAX_HWT_BYTES)}B")

    return problems


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("Usage: python -m hbf.selftest <file.hwt> [...]")
        return 2

    failed = False
    for argument in argv[1:]:
        path = Path(argument)
        if not path.exists():
            print(f"[{path.name}] File not found")
            failed = True
            continue
        problems = check(path)
        if problems:
            print(f"[{path.name}] Validation failed")
            for problem in problems:
                print(f"  - {problem}")
            failed = True
        else:
            with zipfile.ZipFile(path) as archive:
                payload = archive.read(WATCHFACE_BIN)
                version, prolen, fatlen, _, bodylen, _ = struct.unpack_from("<HHHHII", payload, 0)
                base = 16 + prolen + fatlen
                first_offset, _ = struct.unpack_from("<II", payload, 16 + prolen)
                first = struct.unpack_from("<HH", payload, base + first_offset + 4)
            print(f"[{path.name}] Validation passed | Payload {len(payload)}B | {fatlen // 8} resources | "
                  f"Resource 001={first[0]}x{first[1]} | Package {path.stat().st_size}B")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))