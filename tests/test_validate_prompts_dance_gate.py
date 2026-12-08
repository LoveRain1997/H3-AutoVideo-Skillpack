# -*- coding: utf-8 -*-
"""Regression: mode=dance must pass the choreography gate on its single source.

Authority (2026-12-08): `task/dance-composition.json` is the only choreography
source. `task/choreography.json` is a read-only export and is rejected with a
migration message, never silently consulted.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import validate_prompts as vp

PROJ = {"mode": "dance", "scenes": [{"id": "S01", "prompt": "subject_definitions:\n<Subject 1>: ok", "ref_files": ["a.png"]}]}


def composition(motions, schema="dance-composition/v1"):
    return {"schema": schema, "status": "draft",
            "segments": [{"id": "SEG01", "seconds": 8.0, "motions": motions}]}


def motion(mid, chain=None, custom=None, description=None):
    m = {"id": mid, "range": [0.0, 2.0], "role": "main"}
    if chain is not None:
        m["chain"] = chain
    if custom is not None:
        m["custom"] = custom
    if description is not None:
        m["description"] = description
    return m


class TestDanceChoreoGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "task").mkdir()
        (self.root / "project.json").write_text(json.dumps(PROJ, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, doc, name="dance-composition.json"):
        (self.root / "task" / name).write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    def run_gate(self):
        return vp.validate(self.root / "project.json")

    def test_missing_composition_fails(self):
        errs = self.run_gate()
        self.assertTrue(any("DANCE-CHOREO-MISSING" in e for e in errs), errs)

    def test_legacy_choreography_export_is_rejected_with_migration_message(self):
        self.write({"used_chains": [{"id": "A1"}]}, "choreography.json")
        errs = self.run_gate()
        self.assertTrue(any("DANCE-CHOREO-LEGACY" in e for e in errs), errs)

    def test_empty_segment_fails(self):
        self.write(composition([]))
        errs = self.run_gate()
        self.assertTrue(any("DANCE-CHOREO-EMPTY-SEGMENT" in e for e in errs), errs)

    def test_no_segments_fails(self):
        self.write({"schema": "dance-composition/v1", "segments": []})
        errs = self.run_gate()
        self.assertTrue(any("DANCE-CHOREO-EMPTY" in e for e in errs), errs)

    def test_undescribed_motion_without_chain_fails(self):
        self.write(composition([motion("M01")]))
        errs = self.run_gate()
        self.assertTrue(any("DANCE-CHOREO-BAD-ENTRY" in e for e in errs), errs)

    def test_described_original_motion_needs_no_chain(self):
        # Original / integrated movement is written in prose. No library id, no
        # custom block, no authorisation is needed for it to pass the gate.
        self.write(composition([motion("M01", description="吸气提沉，重心移到左脚，右臂顺势划开")]))
        errs = self.run_gate()
        self.assertFalse(any("DANCE-CHOREO" in e for e in errs), errs)

    def test_reusing_a_chain_needs_no_reprise_declaration(self):
        self.write(composition([motion("M01", "C1"), motion("M02", "C1"), motion("M03", "C1")]))
        errs = self.run_gate()
        self.assertFalse(any("DANCE-CHOREO" in e for e in errs), errs)

    def test_declared_reprise_is_accepted_as_provenance(self):
        second = motion("M02", "C1")
        second["reprise_of"] = "M01"
        self.write(composition([motion("M01", "C1"), second]))
        errs = self.run_gate()
        self.assertFalse(any("DANCE-CHOREO" in e for e in errs), errs)

    def test_custom_motion_counts_as_declared(self):
        self.write(composition([motion("M01", custom={"name": "qa"})]))
        errs = self.run_gate()
        self.assertFalse(any("DANCE-CHOREO" in e for e in errs), errs)

    def test_wrong_schema_fails(self):
        self.write(composition([motion("M01", "C1")], schema="dance-composition/v0"))
        errs = self.run_gate()
        self.assertTrue(any("DANCE-CHOREO-SCHEMA" in e for e in errs), errs)

    def test_valid_composition_passes(self):
        self.write(composition([motion("M01", "C1"), motion("M02", "C2")]))
        errs = self.run_gate()
        self.assertFalse(any("DANCE-CHOREO" in e for e in errs), errs)

    def _with_choreo(self, scenes):
        self.write(composition([motion("M01", "C1")]))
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

    def test_continuation_density_is_not_mechanically_capped(self):
        scenes = [{"id": f"S{i:02d}", "video_ref": f"prev{i}.mp4",
                   "prompt": "detailed_description:\nCONTINUOUS HANDOFF: inherit pose",
                   "ref_files": ["a.png"]} for i in range(1, 5)]
        errs = self._with_choreo(scenes)
        self.assertFalse(any("ADDGUIDE-BUDGET" in e for e in errs), errs)

    def test_drama_mode_not_affected(self):
        proj = dict(PROJ, mode="drama", director_plan="x")
        (self.root / "project.json").write_text(json.dumps(proj), encoding="utf-8")
        errs = self.run_gate()
        self.assertFalse(any("DANCE-CHOREO" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main(verbosity=2)
