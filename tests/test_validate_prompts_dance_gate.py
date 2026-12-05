# -*- coding: utf-8 -*-
"""Regression: mode=dance must pass the choreography-selection gate."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import validate_prompts as vp

PROJ = {"mode": "dance", "scenes": [{"id": "S01", "prompt": "subject_definitions:\n<Subject 1>: ok", "ref_files": ["a.png"]}]}


class TestDanceChoreoGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "task").mkdir()
        (self.root / "project.json").write_text(json.dumps(PROJ, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_gate(self):
        return vp.validate(self.root / "project.json")

    def test_missing_choreography_fails(self):
        errs = self.run_gate()
        self.assertTrue(any("DANCE-CHOREO-MISSING" in e for e in errs), errs)

    def test_empty_used_chains_fails(self):
        (self.root / "task" / "choreography.json").write_text(
            json.dumps({"used_chains": []}), encoding="utf-8")
        errs = self.run_gate()
        self.assertTrue(any("DANCE-CHOREO-EMPTY" in e for e in errs), errs)

    def test_duplicate_chain_fails(self):
        (self.root / "task" / "choreography.json").write_text(
            json.dumps({"used_chains": [{"id": "A1"}, {"id": "A1"}]}), encoding="utf-8")
        errs = self.run_gate()
        self.assertTrue(any("DANCE-CHOREO-REUSE" in e for e in errs), errs)

    def test_valid_choreography_passes(self):
        (self.root / "task" / "choreography.json").write_text(
            json.dumps({"used_chains": [{"id": "A1"}, {"id": "A2"}]}), encoding="utf-8")
        errs = self.run_gate()
        self.assertFalse(any("DANCE-CHOREO" in e for e in errs), errs)

    def _with_choreo(self, scenes):
        (self.root / "task" / "choreography.json").write_text(
            json.dumps({"used_chains": [{"id": "A1"}]}), encoding="utf-8")
        p = {"mode": "dance", "scenes": scenes}
        (self.root / "project.json").write_text(json.dumps(p), encoding="utf-8")
        return vp.validate(self.root / "project.json")

    def test_handoff_without_chain_fails(self):
        scenes = [{"id": "S01", "prompt": "detailed_description:\nCONTINUOUS HANDOFF: inherit pose", "ref_files": ["a.png"]}]
        errs = self._with_choreo(scenes)
        self.assertTrue(any("ENTRY-HANDOFF-WITHOUT-CHAIN" in e for e in errs), errs)

    def test_visual_reanchor_without_chain_passes(self):
        scenes = [{"id": "S01", "prompt": "detailed_description:\nVISUAL RE-ANCHOR + BODY HANDOFF: re-anchor", "ref_files": ["a.png"]}]
        errs = self._with_choreo(scenes)
        self.assertFalse(any("ENTRY-HANDOFF-WITHOUT-CHAIN" in e for e in errs), errs)

    def test_continuation_budget_over_3_fails(self):
        scenes = [{"id": f"S{i:02d}", "video_ref": f"prev{i}.mp4",
                   "prompt": "detailed_description:\nCONTINUOUS HANDOFF: inherit pose",
                   "ref_files": ["a.png"]} for i in range(1, 5)]
        errs = self._with_choreo(scenes)
        self.assertTrue(any("CONTINUATION-BUDGET" in e for e in errs), errs)

    def test_drama_mode_not_affected(self):
        proj = dict(PROJ, mode="drama", director_plan="x")
        (self.root / "project.json").write_text(json.dumps(proj), encoding="utf-8")
        errs = self.run_gate()
        self.assertFalse(any("DANCE-CHOREO" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main(verbosity=2)
