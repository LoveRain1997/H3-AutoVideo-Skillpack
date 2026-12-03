#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""galgame_assets.py（前置视觉资产准备）测试：盘点 / 两阶段门 / scope 选择。"""
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "examples" / "galgame"

spec = importlib.util.spec_from_file_location("galgame_launcher", ROOT / "galgame_launcher.py")
g = importlib.util.module_from_spec(spec)
sys.modules["galgame_launcher"] = g
spec.loader.exec_module(g)
spec2 = importlib.util.spec_from_file_location("galgame_assets", ROOT / "galgame_assets.py")
ga = importlib.util.module_from_spec(spec2)
sys.modules["galgame_assets"] = ga
spec2.loader.exec_module(ga)


class GalgameAssetsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.project_dir = Path(self.tmp.name) / "demo"
        shutil.copytree(DEMO, self.project_dir)
        self.project = g.Project(self.project_dir / "galgame.json")
        old_state = ga.STATE_FILE
        ga.STATE_FILE = self.project_dir / ".galgame_assets_state.json"
        self.addCleanup(setattr, ga, "STATE_FILE", old_state)

    def test_inventory_counts_anchors_and_variants(self):
        counts = ga.inventory(self.project)
        self.assertEqual(counts["character_anchor"], 1)
        self.assertEqual(counts["scene_anchor"], 1)
        self.assertEqual(counts["character_variant"], 1)
        self.assertEqual(counts["scene_variant"], 1)

    def test_phase2_blocked_until_anchors_confirmed(self):
        state = ga.load_state()
        self.assertFalse(state["anchors_confirmed"])
        with self.assertRaises(SystemExit):
            ga.run_phase(self.project, "story", state,
                         type("Args", (), {"scope": "all", "n": None, "chapter": None,
                                           "route": None, "base_url": None, "mock_images": True})())

    def test_confirm_anchors_requires_real_images(self):
        state = ga.load_state()
        with self.assertRaises(SystemExit):
            ga.confirm_anchors(self.project, state)  # no anchor images yet
        for aid in ga.collect_anchors(self.project):
            fp = self.project.asset_path(aid)
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 400)
        ga.confirm_anchors(self.project, state)
        self.assertTrue(ga.load_state()["anchors_confirmed"])

    def test_scope_modes(self):
        all_assets = ga.scope_assets(self.project, "all")
        self.assertEqual(len(all_assets), 2)   # 2 story assets (excl. anchors)
        self.assertEqual(len(ga.scope_assets(self.project, "count", n=1)), 1)
        ch1 = ga.scope_assets(self.project, "chapter", chapter=1)
        self.assertIn("bg_placeholder", ch1)
        route_a = ga.scope_assets(self.project, "route", route="a")
        self.assertIn("bg_placeholder", route_a)

    def test_ref_rules_declared(self):
        self.assertIn("character_variant", ga.REF_RULES)
        self.assertEqual(ga.REF_RULES["cg_dual"], ["character", "character", "background"])


if __name__ == "__main__":
    unittest.main()
