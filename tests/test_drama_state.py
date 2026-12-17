"""Targeted deterministic regression, not aesthetic scoring or GPU simulation."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import drama_state as ds
from drama_timeline import timeline_errors


class TestDramaState(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((ROOT / "examples/drama/drama-plan.example.json").read_text(encoding="utf-8"))
        self.scene = self.plan["scenes"][0]

    def test_example_state_and_clock(self):
        self.assertEqual(timeline_errors(self.plan), [])
        first, second = self.scene["jobs"][:2]
        a = ds.projected_handoff(self.scene, first, "handoff_out")
        b = ds.projected_handoff(self.scene, second, "handoff_in")
        self.assertEqual(a["state_id"], b["state_id"])
        self.assertEqual(a["characters"], b["characters"])
        self.assertEqual(len(b["characters"]), 2)

    def test_reject_reset_and_missing_anchor(self):
        job = self.scene["jobs"][1]
        job["handoff_in"]["characters"] = copy.deepcopy(self.scene["blocking"]["state_timeline"][0]["characters"])
        job.pop("continuity_anchor")
        messages = " ".join(e["message"] for e in ds.state_errors(self.scene))
        self.assertIn("E_SCENE_STATE_PROJECTION", messages)
        self.assertIn("E_CONTINUITY_ANCHOR_MISSING", messages)

    def test_reject_missing_state_effect(self):
        self.scene["scene_timeline"]["actor_events"][0].pop("state_after")
        self.assertIn("E_SCENE_STATE_EFFECT", " ".join(e["message"] for e in ds.state_errors(self.scene)))

    def test_actual_runtime_reference_binding(self):
        req = ds.seam_requirements(self.plan)["S02"]
        ref = {"type": "generated_video_frame", "source_job": "S01", "required": True,
               "authority": ["body_pose"], "input_slot": "ref_image_0", "file": "runtime_refs/S02_S01_1.png"}
        scene = {"ref_files": [ref["file"]]}
        self.assertEqual(ds.binding_errors(req, scene, [ref], [], "tela", compiled=True), [])
        self.assertTrue(ds.binding_errors(req, {}, [ref], [], "tela", compiled=True))
        self.assertTrue(ds.binding_errors(req, scene, [{**ref, "inherit_camera": True}], [], "tela"))

    def test_native_pins_actual_input(self):
        req = ds.seam_requirements(self.plan)["S03"]
        req["anchor"]["method"] = "native_start"
        ref = {"type": "generated_video_frame", "source_job": "S02", "required": True,
               "authority": ["body_pose"], "input_slot": "ref_image_1", "file": "runtime_refs/S03_S02_1.png",
               "pin_start": True, "inherit_camera": True, "capture": {"mode": "end"}}
        scene = {"ref_files": ["identity.png", ref["file"]], "pins": "none,0"}
        self.assertEqual(ds.binding_errors(req, scene, [ref], [], "tela", compiled=True), [])
        scene["pins"] = "0,none"
        self.assertTrue(ds.binding_errors(req, scene, [ref], [], "tela", compiled=True))


if __name__ == "__main__":
    unittest.main()
