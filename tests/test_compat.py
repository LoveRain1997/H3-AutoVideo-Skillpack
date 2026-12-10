# -*- coding: utf-8 -*-
"""版本兼容矩阵：Python 门槛、Tela 门槛、Runner 与 CLI 的口径一致。"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


compat = _load("h3_compat_under_test", REPO / "tools" / "compat.py")
runner = _load("h3_runner_under_test", REPO / "runner" / "run_all.py")


class PythonGateTests(unittest.TestCase):
    def test_38_is_blocked(self):
        st = compat.python_status((3, 8, 10))
        self.assertTrue(st["blocking"])
        self.assertEqual(st["state"], "unsupported")

    def test_39_is_ok(self):
        self.assertFalse(compat.python_status((3, 9, 0))["blocking"])

    def test_newer_than_tested_warns_but_runs(self):
        st = compat.python_status((3, 14, 0))
        self.assertEqual(st["state"], "untested")
        self.assertFalse(st["blocking"])
        self.assertTrue(any("3.13" in n for n in st["notes"]))


class TelaGateTests(unittest.TestCase):
    def test_below_min_blocks(self):
        st = compat.tela_status((0, 4, 30))
        self.assertTrue(st["blocking"])
        self.assertEqual(st["state"], "below_min")

    def test_min_is_supported_with_feature_gaps(self):
        st = compat.tela_status((0, 4, 31))
        self.assertFalse(st["blocking"])
        notes = "\n".join(st["notes"])
        self.assertIn("多 guide", notes)
        self.assertIn("api-key", notes)

    def test_436_unlocks_multi_guide_only(self):
        st = compat.tela_status((0, 4, 36))
        notes = "\n".join(st["notes"])
        self.assertNotIn("多 guide", notes)
        self.assertIn("api-key", notes)

    def test_050_unlocks_key_and_quant(self):
        notes = "\n".join(compat.tela_status((0, 5, 0))["notes"])
        self.assertNotIn("api-key", notes)
        self.assertNotIn("text=auto", notes)

    def test_tested_baseline(self):
        st = compat.tela_status((0, 5, 4))
        self.assertEqual(st["state"], "tested")
        self.assertFalse(st["blocking"])

    def test_newer_is_flagged_untested(self):
        st = compat.tela_status((0, 5, 5))
        self.assertEqual(st["state"], "newer_untested")
        self.assertFalse(st["blocking"])
        self.assertTrue(any("smoke" in n or "冒烟" in n or "engine_smoke" in n for n in st["notes"]))

    def test_unknown_version_never_blocks(self):
        st = compat.tela_status(())
        self.assertEqual(st["state"], "unknown")
        self.assertFalse(st["blocking"])

    def test_version_from_build_path(self):
        self.assertEqual(compat.tela_version_from_path(
            r"D:\tela\build\tela-v0.5.4\bin\tela.exe"), (0, 5, 4))
        self.assertEqual(compat.tela_version_from_path(r"C:\tools\tela.exe"), ())


class RunnerParityTests(unittest.TestCase):
    def test_constants_do_not_drift(self):
        self.assertEqual(runner.TELA_MIN_VERSION, compat.TELA_MIN)
        self.assertEqual(runner.TELA_TESTED_VERSION, compat.TELA_TESTED)
        self.assertEqual(runner.TELA_FEATURE_FLOORS, compat.TELA_FEATURE_FLOORS)

    def test_runner_blocks_below_min(self):
        block, _ = runner.tela_compat("0.4.30")
        self.assertTrue(block)

    def test_runner_warns_on_newer(self):
        block, notes = runner.tela_compat("0.5.5")
        self.assertFalse(block)
        self.assertTrue(any("0.5.4" in n for n in notes))


class CliCompatTests(unittest.TestCase):
    def test_compat_json_runs_without_tela(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, H3AV_HOME=tmp)
            env.pop("TELA_BIN", None)
            env.pop("H3AV_TELA_BIN", None)
            p = subprocess.run([sys.executable, "-X", "utf8", "-B",
                                str(REPO / "scripts" / "h3av.py"), "compat", "--json"],
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=120, env=env, cwd=str(REPO))
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        doc = json.loads(p.stdout.strip().splitlines()[-1])
        self.assertIn("python", doc)
        self.assertIn("tela", doc)
        self.assertIn("package", doc)


if __name__ == "__main__":
    unittest.main()
