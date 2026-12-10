#!/usr/bin/env python3
"""启动 H3 AutoVideo 工程台（tkinter 原生窗口，零依赖）。

界面只管理项目、配置与产物，执行一律走命令行——所以这个界面是**可选**的：
不装任何东西（tkinter 随 Python 自带）就能用，命令行路线完全不受影响。

用法：
    python scripts/h3av_ui.py                     # 打开工程台
    python scripts/h3av_ui.py --project E:/work/proj
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from apps.h3av_ui.app import main  # noqa: E402

if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raise SystemExit(main())
