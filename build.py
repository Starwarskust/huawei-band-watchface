#!/usr/bin/env python3
"""命令行入口：生成表盘包并自检。

用法::

    # 生成默认（薄荷青）
    python build.py

    # 指定配色
    python build.py --palette 琥珀

    # 自定义名称与简介
    python build.py --title-cn 我的表盘 --title-en MyFace --brief "自定义复杂功能表盘"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from hbf.builder import build_face  # noqa: E402
from hbf.device import render_device  # noqa: E402
from hbf.selftest import check  # noqa: E402
from hbf.theme import PALETTES, Theme  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="华为手环自制表盘生成器")
    parser.add_argument("--palette", default="薄荷青", choices=sorted(PALETTES),
                        help="配色方案")
    parser.add_argument("--title-cn", default=None, help="中文表名")
    parser.add_argument("--title-en", default=None, help="英文表名")
    parser.add_argument("--brief", default=None, help="表盘简介")
    parser.add_argument("--out", default="output", help="产物目录")
    parser.add_argument("--preview", default="preview", help="预览图目录")
    parser.add_argument("--build", default="build", help="中间产物目录")
    args = parser.parse_args()

    theme = Theme(palette=PALETTES[args.palette])
    if args.title_cn:
        theme.title_cn = args.title_cn
    if args.title_en:
        theme.title_en = args.title_en
    if args.brief:
        theme.brief = args.brief

    result = build_face(theme, out_dir=args.out, preview_dir=args.preview, build_dir=args.build)

    # 佩戴效果模拟
    from PIL import Image

    preview = Image.open(result.preview_path).convert("RGB")
    render_device(preview).save(Path(args.preview) / f"{theme.title_cn}_手环效果.png")

    print(result.summary())
    print(f"预览: {result.preview_path}")
    print(f"      {result.thumbnail_path}")

    problems = check(result.hwt_path)
    if problems:
        print("自检未通过:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("自检通过：结构自洽、资源完整、hashCode 正确，可安装。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
