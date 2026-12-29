#!/usr/bin/env python3
"""Build and validate a watch face package from the command line.

Usage::

    # Build with the default mint palette
    python build.py

    # Choose a palette
    python build.py --palette amber

    # Customize the title and description
    python build.py --title MyFace --brief "Custom watch face with complications"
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
    parser = argparse.ArgumentParser(description="Huawei Band watch face generator")
    parser.add_argument("--palette", default="mint", choices=sorted(PALETTES),
                        help="Color palette")
    parser.add_argument("--title", help="Watch face title and output file name (default: Dashboard)")
    parser.add_argument("--brief", default=None, help="Watch face description")
    parser.add_argument("--out", default="output", help="Output directory")
    parser.add_argument("--preview", default="preview", help="Preview directory")
    parser.add_argument("--build", default="build", help="Intermediate build directory")
    args = parser.parse_args()

    theme = Theme(palette=PALETTES[args.palette])
    if args.title:
        theme.title = args.title
    if args.brief:
        theme.brief = args.brief

    result = build_face(theme, out_dir=args.out, preview_dir=args.preview, build_dir=args.build)

    # Show the watch face on a simulated band.
    from PIL import Image

    preview = Image.open(result.preview_path).convert("RGB")
    render_device(preview).save(Path(args.preview) / f"{theme.title}_device.png")

    print(result.summary())
    print(f"Preview {result.preview_path}")
    print(f"      {result.thumbnail_path}")

    problems = check(result.hwt_path)
    if problems:
        print("Validation failed")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("Validation passed. Package structure, resources and hashCode are valid. Ready to install.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
