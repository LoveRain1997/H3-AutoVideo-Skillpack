# -*- coding: utf-8 -*-
"""测试目录卫生：一个 test_*.py 只要收集不到用例，就是假绿。

历史故障（2026-12-14 体检）：`tests/test_add_lora.py`、`tests/test_runner_ui_to_api.py`、
`tests/test_motion_transfer_contract.py` 是带 `if __name__` 的脚本式回归，
pytest 收集 0 条 —— 全量 1541 条全绿，这三条链路其实一次都没跑。
tools/test_impact.py 还会把它们推荐成“受影响测试”，实际什么也没跑。

这里改不了 pytest 的收集规则，就让“收集不到”这件事本身红一次。
"""
from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent


def collect_counts() -> dict[str, int]:
    """一次子进程拿到「文件 → 收集到的用例数」。

    用 -o addopts= 清掉默认参数：这个内层调用只收集、不执行。
    别再传 `-n 0` —— 它和 addopts 无关，没装 pytest-xdist 时会直接 exit 4，
    整条自检于是变成“依赖 xdist 才能跑的自检”（在裸 venv 上实测红过）。
    """
    r = subprocess.run(
        [sys.executable, "-m", "pytest", str(TESTS_DIR), "--collect-only", "-q",
         "--no-header", "-o", "addopts=", "-p", "no:cacheprovider"],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    counts: dict[str, int] = {}
    for line in (r.stdout or "").splitlines():
        s = line.strip()
        # 两种输出形态都要认：`tests/x.py: 12`（摘要）与 `tests/x.py::Case::test`（逐条 nodeid）
        m = re.search(r"(?:^|[/\\])tests[/\\](\S+\.py):\s*(\d+)\s*$", s)
        if m:
            counts[m.group(1)] = int(m.group(2))
            continue
        m = re.search(r"(?:^|[/\\])tests[/\\](\S+\.py)::", s)
        if m:
            counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    return counts


class SuiteHygieneTests(unittest.TestCase):
    def test_every_test_file_collects_at_least_one_case(self):
        counts = collect_counts()
        self.assertTrue(counts, "内层收集没有任何输出，先修这个自检本身")
        files = sorted(p.name for p in TESTS_DIR.glob("test_*.py"))
        empty = [f for f in files if counts.get(f, 0) == 0]
        self.assertEqual(
            empty, [],
            "这些 test_*.py 一个用例都收集不到（脚本式回归 / 命名错）："
            + ", ".join(empty))


if __name__ == "__main__":
    unittest.main()
