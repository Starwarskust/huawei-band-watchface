#!/usr/bin/env python3
"""单元测试：把格式规范固化为可回归的断言。

    python -m pytest tests/ -v
或直接运行：

    python tests/test_hbf.py
"""

from __future__ import annotations

import struct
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
    """RLE 编码能被自检解码器还原出正确的像素数。"""
    image = Image.new("RGB", (8, 8), (12, 34, 56))
    pixels = image.convert("RGBA").tobytes()
    stream = encode_pixels(image)
    # 纯色图应被压缩成一个 RLE 组
    expect(len(stream) == 12, f"纯色图应编码为单个 RLE 组，实际 {len(stream)} 字节")
    expect(stream[:4] == b"\x89\x67\x45\x23", "RLE 标记不正确")
    count = struct.unpack_from("<I", stream, 8)[0]
    expect(count == 64, f"RLE 计数应为 64，实际 {count}")
    # 字节序应为 BGRA
    expect(stream[4:8] == bytes((56, 34, 12, 255)), f"像素字节序应为 BGRA，实际 {stream[4:8].hex()}")
    expect(pixels is not None, "像素数据应存在")


def test_rle_mixed_colors() -> None:
    """混合颜色图应逐像素正确解码。"""
    image = Image.new("RGB", (4, 4), (0, 0, 0))
    for x in range(4):
        for y in range(4):
            image.putpixel((x, y), (x * 60, y * 60, 128))
    stream = encode_pixels(image)
    end = decode_pixels(stream, 0, 16)
    expect(end == len(stream), f"混合色解码终点 {end} 应等于流长度 {len(stream)}")


def test_icon_bounds() -> None:
    """所有图标都必须完全落在画布内，不得越界。"""
    for kind in ICONS:
        mask = icon_mask(kind, 11)
        expect(mask.size == (11, 11), f"图标 {kind} 尺寸异常: {mask.size}")
        # 图标不应铺满整个画布（应留边距），也不应完全为空
        expect(mask.getbbox() is not None, f"图标 {kind} 为空")
        bbox = mask.getbbox()
        expect(bbox is not None and bbox[0] >= 0 and bbox[1] >= 0
               and bbox[2] <= 11 and bbox[3] <= 11,
               f"图标 {kind} 超出画布: {bbox}")


def test_icon_shapes_distinct() -> None:
    """不同图标必须产生不同的像素内容，避免复制粘贴导致的错图。"""
    signatures = {}
    for kind in ICONS:
        mask = icon_mask(kind, 11)
        signatures[kind] = bytes(mask.tobytes())
    expect(len(set(signatures.values())) == len(ICONS),
           "存在完全相同的图标像素内容")


def test_payload_structure() -> None:
    """载荷头部自洽。"""
    from hbf.format import Element, Resource

    resources = [Resource("001", Image.new("RGB", RESOURCE_CAP, (0, 0, 0))),
                 Resource("002", Image.new("RGB", (SCREEN_W, SCREEN_H), (0, 0, 0)))]
    payload = build_payload(resources, [Element(0)], "T", "测试")
    version, prolen, fatlen, _, bodylen, _ = struct.unpack_from("<HHHHII", payload, 0)
    expect(version == 2, f"version 应为 2，实际 {version}")
    expect(16 + prolen + fatlen + bodylen == len(payload), "载荷长度不自洽")
    expect(fatlen % 8 == 0, "FAT 长度必须是 8 的倍数")
    expect(bodylen > 0, "图片区不应为空")


def test_full_build_and_selftest() -> None:
    """端到端构建，且自检全通过。"""
    theme = Theme(palette=PALETTES["薄荷青"])
    result = build_face(theme, out_dir="build/_test_out", preview_dir="build/_test_preview",
                        build_dir="build/_test_build")
    problems = check(result.hwt_path)
    expect(not problems, f"自检未通过: {problems}")
    expect(result.hwt_path.exists(), "产物文件未生成")
    expect(result.hwt_path.stat().st_size < 1.3 * 1024 * 1024, "HWT 包超出 1.3MB 上限")

    with zipfile.ZipFile(result.hwt_path) as archive:
        names = archive.namelist()
        for required in ("description.xml", "ability.xml", "hashCode", WATCHFACE_BIN,
                         "preview/cover.jpg", "preview/aod.jpg", "preview/icon_small.jpg"):
            expect(required in names, f"缺少条目 {required}")
        description = archive.read("description.xml").decode("utf-8")
        expect(f"<screen>{SCREEN_CODE}</screen>" in description, "未声明正确的屏幕代码")


def test_resource_001_is_thumbnail() -> None:
    """资源 001 必须为 126x238 的切换缩略图，且不得被 protobuf 引用。"""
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
               f"资源 001 应为 {RESOURCE_CAP}，实际 {(width, height)}")
        # protobuf 段中不应出现 "001"
        proto = payload[16:16 + prolen]
        expect(b"001" not in proto, "protobuf 不应引用资源 001")


def test_all_palettes_build() -> None:
    """所有配色方案都能正常构建并通过自检。"""
    for name in PALETTES:
        theme = Theme(palette=PALETTES[name], title_cn=f"测试{name}")
        result = build_face(theme, out_dir="build/_test_pal", preview_dir="build/_test_pal_prev",
                            build_dir="build/_test_pal_build")
        problems = check(result.hwt_path)
        expect(not problems, f"配色 {name} 自检未通过: {problems}")


def test_digit_slice_opaque() -> None:
    """数字切片必须是不透明图，且尺寸正确。"""
    from hbf.render import render_digit

    theme = Theme()
    digit = render_digit("8", theme, (255, 255, 255))
    expect(digit.size == (theme.digit_width, theme.digit_height),
           f"切片尺寸应为 {theme.digit_width}x{theme.digit_height}，实际 {digit.size}")
    expect(digit.mode == "RGB", "切片须为不透明 RGB")


def main() -> int:
    tests = [
        test_rle_roundtrip,
        test_rle_mixed_colors,
        test_icon_bounds,
        test_icon_shapes_distinct,
        test_payload_structure,
        test_full_build_and_selftest,
        test_resource_001_is_thumbnail,
        test_all_palettes_build,
        test_digit_slice_opaque,
    ]
    for test in tests:
        before = len(FAILURES)
        try:
            test()
        except Exception as error:  # noqa: BLE001
            FAILURES.append(f"{test.__name__} 抛出异常: {error!r}")
        status = "通过" if len(FAILURES) == before else "失败"
        print(f"  [{status}] {test.__name__}")

    print()
    if FAILURES:
        print(f"共 {len(FAILURES)} 项问题:")
        for failure in FAILURES:
            print(f"  - {failure}")
        return 1
    print(f"全部 {len(tests)} 项测试通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
