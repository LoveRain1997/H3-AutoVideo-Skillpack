# -*- coding: utf-8 -*-
"""清单覆盖率门禁：git 跟踪的每个文件都必须出现在 PACKAGE_MANIFEST.json 里。

历史故障（同一类，犯了两次）：
- 0.19.1：清单从 538 条补到 644 条，才和 git tracked 一一对应；
- 2026-12-14 体检：又漂了 15 个文件（.cursor/skills/verify-h3av/*、scripts/*.ps1、
  tests/test_behavior_probes.py 等 4 个测试、tools/token_ledger.py、
  tools/audio-lyric-splitter/scripts/*、references/source-library/hero-actions/G6-*.md）。
  这些文件没登记 → doctor 不校验指纹 → 被改动/丢失都不会有任何提示。

手工登记注定漏，所以把差集本身变成红灯：doctor 与这条测试都用 scripts/h3av.py
的 manifest_coverage()，修法就写在报错里（python scripts/h3av.py manifest）。
"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
H3AV = REPO / "scripts" / "h3av.py"


def load_h3av():
    spec = importlib.util.spec_from_file_location("_h3av_manifest_coverage_test", H3AV)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ManifestCoverageTests(unittest.TestCase):
    def setUp(self):
        self.h3av = load_h3av()
        self.cov = self.h3av.manifest_coverage()
        if not self.cov["available"]:
            self.skipTest("不是 git 工作树（或没有 git）：清单覆盖率只在仓库里校验")

    def test_every_tracked_file_is_listed(self):
        self.assertEqual(
            self.cov["missing"], [],
            "这些 git 跟踪文件没登记进清单，doctor 校验不到它们"
            "（修法：python scripts/h3av.py manifest）：" + ", ".join(self.cov["missing"]))

    def test_no_entry_outlives_its_file(self):
        self.assertEqual(
            self.cov["orphan"], [],
            "这些清单条目已不在 git 跟踪里，属于僵尸条目"
            "（修法：python scripts/h3av.py manifest）：" + ", ".join(self.cov["orphan"]))


if __name__ == "__main__":
    unittest.main()
