# -*- coding: utf-8 -*-
"""测试分层：把「要起真实子进程/真写文件」的端到端文件标成 slow。

原因：全量 1541 条里 6 个文件占 60% 的墙钟（2026-12-14 用 `-n 0 --durations=0` 实测），
它们测的是同一条链路的端到端行为，改一行配置就要重跑一次 build.py / run_all.py。
日常内循环只需要快的那 1000 多条，端到端留给推前和发版。

名单是唯一来源：按文件名判定，不在 1500 个用例里逐个加装饰器；
文件改名或新增慢用例只改下面这一处。
"""
from __future__ import annotations

from pathlib import Path

import pytest

SLOW_FILES = frozenset({
    "test_runner_tela.py",              # 62s：MockTela + run_all.py 端到端
    "test_build_template.py",           # 45s：build.py 端到端
    "test_portable_core.py",            # 18s：便携核心/清单指纹
    "test_engine_retirement.py",        # 15s：引擎退役路径要真跑脚本
    "test_start_gen_selection.py",      # 14s：起 pwsh 跑 start_gen.ps1
    "test_runner_mock_integration.py",  # 13s：runner 与假服务联调
})


def pytest_collection_modifyitems(config, items):
    for item in items:
        if Path(str(item.fspath)).name in SLOW_FILES:
            item.add_marker(pytest.mark.slow)
