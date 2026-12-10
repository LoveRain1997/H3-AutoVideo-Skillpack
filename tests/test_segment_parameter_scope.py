"""段级参数为空时必须自我解释：空 ≠ 账本缺失。"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


build = load(REPO / "templates" / "build.py", "build_segment_scope_t")


class SegmentParameterScopeTests(unittest.TestCase):
    def test_no_override_says_why_it_is_empty(self):
        scope = build.segment_parameter_scope(100, 0)
        self.assertEqual(scope["mode"], "none")
        self.assertEqual(scope["jobs_with_overrides"], 0)
        self.assertEqual(scope["jobs_total"], 100)
        self.assertIn("没有段级可配项", scope["note"])
        self.assertIn("段级", scope["note"])

    def test_overrides_report_mode_and_counts(self):
        scope = build.segment_parameter_scope(12, 3)
        self.assertEqual(scope["mode"], "per_job")
        self.assertEqual(scope["jobs_with_overrides"], 3)
        self.assertEqual(scope["jobs_total"], 12)
        self.assertIn("沿用工程层参数", scope["note"])

    def test_zero_jobs_does_not_crash(self):
        scope = build.segment_parameter_scope(0, 0)
        self.assertEqual(scope["mode"], "none")
        self.assertEqual(scope["jobs_total"], 0)


if __name__ == "__main__":
    unittest.main()
