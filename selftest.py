#!/usr/bin/env python3
"""Standalone validator. No PYTHONPATH setup required.

    python selftest.py output/xxx.hwt [...]
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from hbf.selftest import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
