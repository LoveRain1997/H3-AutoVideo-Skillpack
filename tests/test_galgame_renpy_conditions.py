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
import re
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


class RenpyExportBehaviorTests(unittest.TestCase):
    """Regression: CG mode, sprite exit/hide, and settings header in the rpy export."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Path(self.tmp.name) / "galgame.json"

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def _asset(aid, kind, mode=None):
        a = {"id": aid, "kind": kind, "prompt": "prompt", "file": f"assets/{aid}.png"}
        if mode:
            a["cg_mode"] = mode
        return a

    def _project(self, nodes, assets, start="n1", settings=None):
        data = {
            "project": {"title": "export behavior test"},
            "start_node": start,
            "settings": settings or {},
            "assets": assets,
            "nodes": [dict(v, id=k) for k, v in nodes.items()],
        }
        self.cfg.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return g.Project(self.cfg)

    def _block(self, script, label):
        blocks, current = {}, None
        for line in script.splitlines():
            m = re.match(r"^label (\w+):", line)
            if m:
                current = m.group(1)
                blocks[current] = []
            elif current is not None:
                blocks[current].append(line)
        return blocks.get(label, [])

    def test_fullscreen_cg_does_not_overlay_sprite(self):
        assets = [self._asset("bg1", "background"),
                  self._asset("cg1", "cg", "fullscreen"),
                  self._asset("sp1", "character")]
        nodes = {
            "n1": {"type": "dialogue", "text": "open", "background": "bg1",
                   "characters": [{"id": "h", "sprite": "sp1", "position": "center"}],
                   "next": "n2"},
            "n2": {"type": "dialogue", "text": "cg moment", "cg": "cg1",
                   "characters": [{"id": "h", "sprite": "sp1", "position": "center"}],
                   "next": "n3"},
            "n3": {"type": "end", "text": "end"},
        }
        project = self._project(nodes, assets)
        script = g.build_renpy_script(project)
        self.assertEqual(g.renpy_export_selfcheck(script, project), [])
        block = self._block(script, "n2")
        self.assertTrue(any(re.match(r"^\s*scene cg1", ln) for ln in block))
        self.assertFalse(any(re.match(r"^\s*show sp1", ln) for ln in block))

    def test_selfcheck_flags_fullscreen_cg_with_overlay(self):
        assets = [self._asset("cg1", "cg", "fullscreen"), self._asset("sp1", "character")]
        nodes = {
            "n1": {"type": "dialogue", "text": "cg", "cg": "cg1", "next": "n2"},
            "n2": {"type": "end", "text": "end"},
        }
        project = self._project(nodes, assets)
        # Hand-written script that violates the fullscreen rule (sprite over CG).
        script = (
            'define sp1 = Image("assets/sp1.png")\n'
            'define cg1 = Image("assets/cg1.png")\n'
            'label start:\n    jump n1\n'
            'label n1:\n    scene cg1\n    show sp1 at center\n    "cg"\n    jump n2\n'
            'label n2:\n    "end"\n    return\n'
        )
        problems = g.renpy_export_selfcheck(script, project)
        self.assertTrue(any("fullscreen CG 节点 n1" in p for p in problems))

    def test_exiting_node_hides_previous_sprite(self):
        assets = [self._asset("bg1", "background"), self._asset("sp1", "character")]
        nodes = {
            "n1": {"type": "dialogue", "text": "here", "background": "bg1",
                   "characters": [{"id": "h", "sprite": "sp1", "position": "center"}],
                   "next": "n2"},
            "n2": {"type": "narration", "text": "alone now", "background": "bg1", "next": "n3"},
            "n3": {"type": "end", "text": "end"},
        }
        project = self._project(nodes, assets)
        script = g.build_renpy_script(project)
        self.assertEqual(g.renpy_export_selfcheck(script, project), [])
        block = self._block(script, "n2")
        self.assertTrue(any(re.match(r"^\s*hide sp1", ln) for ln in block))

    def test_settings_header_emitted(self):
        assets = [self._asset("bg1", "background")]
        nodes = {
            "n1": {"type": "narration", "text": "open", "background": "bg1", "next": "n2"},
            "n2": {"type": "end", "text": "end"},
        }
        project = self._project(nodes, assets, settings={"save_slots": 3, "autosave": True})
        script = g.build_renpy_script(project)
        self.assertIn("define config.save_slots = 3", script)
        self.assertIn("define config.has_autosave = True", script)


if __name__ == "__main__":
    unittest.main(verbosity=2)
