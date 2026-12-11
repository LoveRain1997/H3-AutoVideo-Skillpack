# -*- coding: utf-8 -*-
"""Tela 视图派生的最小集成回归。

用 examples/drama 里那份纯 ComfyUI 工程派生一份 tela 视图，确认：
  1. 派生不改原工程，只多出 project.tela.json 与模板副本；
  2. 派生出的视图能被静态审计认出来（view_present，且槽位与模板一致）。

不跑模型：derive 只落文件，smoke matrix 不带 --run。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
VIEWS = REPO / "tools" / "engine_views.py"
SMOKE = REPO / "tools" / "engine_smoke_matrix.py"
EXAMPLE = REPO / "examples" / "drama"


def run(tool: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", "-X", "utf8", str(tool), *args],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=dict(os.environ))


class TelaViewDeriveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3derive_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for src in EXAMPLE.glob("*"):
            if src.is_file():
                shutil.copy2(src, self.root / src.name)
        shutil.copy2(self.root / "project.example.json", self.root / "project.json")

    def _derive(self):
        return run(VIEWS, "derive", str(self.root), "--to", "tela")

    def test_derive_writes_tela_view_beside_the_original(self):
        r = self._derive()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        view = self.root / "project.tela.json"
        self.assertTrue(view.is_file(), "没有生成 project.tela.json")
        doc = json.loads(view.read_text(encoding="utf-8"))
        self.assertEqual(doc.get("engine"), "tela")
        self.assertTrue(str(doc.get("video_workflow") or "").startswith("tela/"))
        self.assertTrue((self.root / doc["video_workflow"]).is_file())
        # 原工程不动
        orig = json.loads((self.root / "project.json").read_text(encoding="utf-8"))
        self.assertNotEqual(orig.get("engine"), "tela")

    def test_derived_view_passes_static_audit(self):
        r = self._derive()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        s = run(SMOKE, "--project", str(self.root), "--engines", "tela")
        doc = json.loads(s.stdout)
        case = next(c for c in doc["cases"] if c["engine"] == "tela")
        self.assertTrue(case["view_present"], case.get("reason"))
        self.assertTrue(case["ok"], case.get("reason"))
        self.assertIsNone(case["run"], "静态审计不许真跑")


if __name__ == "__main__":
    unittest.main()
