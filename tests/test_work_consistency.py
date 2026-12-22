"""Work-consistency facts that must hold across dance/drama routes and engines.

These tests are intentionally phrased around product outcomes (persistent state,
non-adjacent return, same-shot continuation, input capacity, asset dependencies),
not around one entry method, Picture numbering, segment count or engine template.
"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import entry_preparation as ep
import expand_workflow_image_slots as ew
import run_dependencies as rd

OPENING = {"method": "reuse_reference", "source_fit": "compatible",
           "reason": "opening", "target_state": "standing"}
INHERITED = {"method": "inherit_state", "source_fit": "compatible",
             "reason": "continue the same performance", "target_state": "carried state"}
REUSE = {"method": "reuse_reference", "source_fit": "compatible",
         "reason": "new scene", "target_state": "starts a new beat"}


class WorkConsistencyFacts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "task").mkdir()
        (self.root / "project.manifest.json").write_text(
            json.dumps({"entry_preparation_required": True}), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, doc):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    def base(self, segments, boundaries=None, per_segment=None, assets=None):
        self.write("task/storyboard.json", {"segments": segments})
        self.write("task/creative_decisions.json", {"boundaries": boundaries or []})
        self.write("task/reference-map.json", {
            "per_segment": per_segment or {}, "assets": assets or []})

    def test_hard_cut_and_non_adjacent_return_keep_persistent_state(self):
        segments = [
            {"id": "SEG01", "shots": [{}], "entry_preparation": OPENING},
            {"id": "SEG02", "shots": [{}], "entry_preparation": INHERITED},
            {"id": "SEG03", "shots": [{}], "entry_preparation": {
                **REUSE, "boundary_tradeoff": {
                    "previous_job": "SEG02", "intent": "time_jump",
                    "preserve": "identity and costume", "change": "new beat"}}},
            {"id": "SEG04", "shots": [{}], "entry_preparation": INHERITED},
        ]
        boundaries = [
            {"from": "SEG01", "to": "SEG02", "transition": {
                "type": "hard_cut", "camera_relation": "reset",
                "continuity_reference": ["visual_consistency_ref"]}},
            {"from": "SEG02", "to": "SEG03", "transition": {
                "type": "hard_cut", "camera_relation": "reset",
                "continuity_reference": ["none"]}},
            {"from": "SEG03", "to": "SEG04", "transition": {
                "type": "hard_cut", "camera_relation": "reset",
                "continuity_reference": ["visual_consistency_ref"]}},
        ]
        ref = lambda source, **extra: {"source_job": source, "required": True,
                                       "authority": ["body_pose", "costume_state"], **extra}
        # SEG04 returns to the state held by SEG01, not by the neighbouring SEG03.
        self.base(segments, boundaries, {
            "SEG02": {"runtime_refs": [ref("SEG01")]},
            "SEG04": {"runtime_refs": [ref("SEG01")]},
        })
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))

        # An explicit continuity_reference=none is the only way this seam drops state.
        self.base(segments, boundaries, {
            "SEG02": {"runtime_refs": [ref("SEG01")]},
        })
        errors = ep.design_errors(self.root, "dance", "design_only")
        self.assertTrue(errors)
        self.assertTrue(any("SEG04" in e for e in errors))

        # A future/self screenshot is not a valid earlier holder of the state.
        self.base(segments, boundaries, {
            "SEG02": {"runtime_refs": [ref("SEG01")]},
            "SEG04": {"runtime_refs": [ref("SEG04")]},
        })
        self.assertTrue(any("SEG04" in e for e in
                            ep.design_errors(self.root, "dance", "design_only")))

    def test_same_shot_needs_real_continuation_whatever_the_entry_method(self):
        segments = [
            {"id": "SEG01", "shots": [{}], "entry_preparation": OPENING},
            {"id": "SEG02", "shots": [{"continued_from": "SEG01-SH01"}],
             "entry_preparation": INHERITED},
        ]
        boundaries = [{"from": "SEG01", "to": "SEG02", "transition": {
            "type": "normal_reference", "camera_relation": "continue",
            "continuity_reference": ["visual_consistency_ref"]}}]
        runtime = {"SEG02": {"runtime_refs": [
            {"source_job": "SEG01", "required": True, "authority": ["body_pose"]}]}}
        self.base(segments, boundaries, runtime)
        self.assertTrue(ep.design_errors(self.root, "dance", "design_only"))

        # Changing only the entry method must not weaken the same-shot requirement.
        for method in ("reuse_reference", "inherit_state", "inline_recomposition"):
            segments[1]["entry_preparation"] = {**INHERITED, "method": method}
            if method == "inline_recomposition":
                segments[1]["entry_preparation"]["source_fit"] = "mismatch"
                segments[1]["entry_preparation"]["boundary_tradeoff"] = {
                    "previous_job": "SEG01", "intent": "preserve_motion",
                    "preserve": "body phase", "change": "none"}
            self.base(segments, boundaries, runtime)
            self.assertTrue(any("SEG02" in e for e in
                                ep.design_errors(self.root, "dance", "design_only")), method)

        # A real engine continuation route satisfies it.
        segments[1]["entry_preparation"] = INHERITED
        self.base(segments, boundaries, runtime)
        self.write("task/build-config.json", {"scenes": {"SEG02": {"overrides": {
            "addguide": True, "video_ref": "segments/SEG01.mp4"}}}})
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))

    def test_capacity_shortage_widens_the_workflow_not_the_continuity_need(self):
        one_slot = {
            "1": {"class_type": "MiniMaxH3ReferenceToVideo",
                  "inputs": {"ref_images.ref_image_0": ["2", 0], "prompt": "x"}},
            "2": {"class_type": "LoadImage", "inputs": {"image": "person.png"}},
        }
        advice = ew.expansion_advice(one_slot, "comfyui", 4, 1)
        self.assertIn("--add", advice)
        self.assertIn("not a fix", advice)
        expanded, added = ew.expand_workflow(one_slot, 3)
        self.assertEqual(added, 3)
        self.assertEqual(ew.wired_slots(expanded)[1], [0, 1, 2, 3])
        # The caller's original workflow and the existing reference remain intact.
        self.assertEqual(ew.wired_slots(one_slot)[1], [0])
        self.assertEqual(one_slot["1"]["inputs"]["ref_images.ref_image_0"], ["2", 0])

    def test_asset_restyle_reaches_only_true_dependents(self):
        (self.root / "assets").mkdir()
        wardrobe = self.root / "assets" / "wardrobe.png"
        wardrobe.write_bytes(b"look v1")
        h = lambda: hashlib.sha256(wardrobe.read_bytes()).hexdigest()
        a = self.root / "segments"; a.mkdir()
        (a / "SEG01.mp4").write_bytes(b"seg01")
        (a / "SEG02.mp4").write_bytes(b"seg02")
        (a / "SEG03.mp4").write_bytes(b"seg03")
        state = {}
        state["scene:SEG01"] = {"status": "completed", "file": "segments/SEG01.mp4",
                                "deps": {"file:assets/wardrobe.png": h()}}
        state["scene:SEG02"] = {"status": "completed", "file": "segments/SEG02.mp4",
                                "deps": {"SEG01": hashlib.sha256(b"seg01").hexdigest()}}
        state["scene:SEG03"] = {"status": "completed", "file": "segments/SEG03.mp4", "deps": {}}
        self.assertEqual(rd.stale_units(state, self.root), [])
        wardrobe.write_bytes(b"look v2")
        rows = rd.stale_units(state, self.root)
        self.assertEqual([r["id"] for r in rows], ["SEG01", "SEG02"])
        self.assertEqual(rows[1]["via"], ["SEG01"])
        self.assertNotIn("SEG03", [r["id"] for r in rows])


if __name__ == "__main__":
    unittest.main()