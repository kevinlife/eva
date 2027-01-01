#!/usr/bin/env python3
"""Project Eva 根目錄直接執行入口（可從任意工作目錄呼叫，不需 -m 或 PYTHONPATH）。"""

from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = str(Path(__file__).resolve().parent)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from eva.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
