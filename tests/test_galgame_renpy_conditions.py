#!/usr/bin/env python3
"""Regression: Ren'Py export keeps conditional branches and node-level flags.

Before the fix, build_renpy_script called visible_choices(node, {}) which
filtered out every choice with `requires` (flags empty at export time), and
never emitted node-level set_flags. Self-check could either 422 on orphan
labels or silently drop the conditional branch.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "galgame_launcher.py"
spec = importlib.util.spec_from_file_location("galgame_launcher_renpy_test", SCRIPT)
g = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = g
spec.loader.exec_module(g)


class RenpyConditionalExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Path(self.tmp.name) / "galgame.json"

    def tearDown(self):
        self.tmp.cleanup()

    def _project(self, nodes, start="n1"):
        # Project accepts nodes as an array; each node carries its own "id".
        node_list = [dict(nid, id=k) for k, nid in nodes.items()]
        data = {
            "project": {"title": "cond test"},
            "start_node": start,
            "assets": [],
            "nodes": node_list,
        }
        self.cfg.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return g.Project(self.cfg)

    def test_requires_branch_survives_export(self):
        # n1 sets a flag, then offers two choices: one gated by requires.
        nodes = {
            "n1": {"type": "dialogue", "speaker": "", "text": "start",
                   "set_flags": {"trust": 1},
                   "choices": [
                       {"id": "c1", "label": "gated", "target": "n2", "requires": {"trust": 1}},
                       {"id": "c2", "label": "plain", "target": "n3"},
                   ]},
            "n2": {"type": "dialogue", "text": "secret", "next": "n4"},
            "n3": {"type": "dialogue", "text": "plain path", "next": "n4"},
            "n4": {"type": "end", "text": "the end"},
        }
        project = self._project(nodes)
        script = g.build_renpy_script(project)
        self.assertIn("menu:", script)
        self.assertIn("gated", script)
        self.assertIn("if", script)                       # requires compiled to Ren'Py if
        self.assertIn("$ fl_trust = 1", script)            # node-level set_flags emitted (key -> fl_<key>)
        self.assertIn("default fl_trust = None", script)  # flag initialized
        self.assertIn("jump", script)

    def test_unreachable_gated_target_no_longer_orphan(self):
        # The gated branch's target is ONLY reachable through the gated choice;
        # filtering it previously made self-check report an orphan label.
        nodes = {
            "n1": {"type": "dialogue", "text": "root",
                   "choices": [{"id": "c1", "label": "only", "target": "n2", "requires": {"key": True}}]},
            "n2": {"type": "end", "text": "gated ending"},
        }
        project = self._project(nodes)
        script = g.build_renpy_script(project)   # must not raise from self-check
        self.assertIn("only", script)
        self.assertIn("if", script)


if __name__ == "__main__":
    unittest.main(verbosity=2)
