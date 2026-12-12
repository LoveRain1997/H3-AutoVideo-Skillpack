# -*- coding: utf-8 -*-
"""启动器缺权重时的下载门：先只读列缺，用户 y 确认后才 apply --confirmed。"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


class LauncherTelaWeightGate(unittest.TestCase):
    def test_launcher_has_no_unconfirmed_download_path(self):
        src = (REPO / "templates" / "start_gen.ps1").read_text(encoding="utf-8")
        self.assertNotIn("ensure-ref2va", src, "启动器不得直接调低层 ensure 自动下载")
        self.assertIn("setup_tela.py", src)
        self.assertIn("'plan'", src)
        self.assertIn("apply --plan", src)
        self.assertIn("--confirmed", src)
        self.assertIn("输入 y 确认", src)

    def test_setup_tela_plan_json_is_machine_readable(self):
        with tempfile.TemporaryDirectory() as td:
            r = subprocess.run(
                [sys.executable, "-I", "-X", "utf8",
                 str(REPO / "tools" / "setup_tela.py"), "plan",
                 "--tier", "int8", "--preset", "video", "--models", td, "--json"],
                capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            doc = json.loads(r.stdout)
            self.assertEqual(doc["schema"], "tela-setup-plan/v1")
            self.assertTrue(doc["requires_confirmation"])
            self.assertTrue(doc["missing"])


if __name__ == "__main__":
    unittest.main()
