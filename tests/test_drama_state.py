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

    def test_cross_episode_continuity(self):
        from drama_timeline import episode_jobs
        a = {"episode_id": "EP01", "jobs": [{"job_id": "J01"}],
             "ending_state": {"continuity": {"knows": False}}}
        b = {"episode_id": "EP02", "jobs": [{"job_id": "J02"}],
             "starting_state": {"continuity": {"knows": True}}}
        with self.assertRaisesRegex(ValueError, "跨集状态冲突"):
            episode_jobs({"scenes": [a, b]})
        b["starting_state"]["continuity"]["knows"] = False
        self.assertEqual(episode_jobs({"scenes": [a, b]}), {"EP01": ["J01"], "EP02": ["J02"]})

    def test_multi_shot_job_is_rejected(self):
        first, second, *_ = self.scene["jobs"]
        first["scene_time_range"][1] = second["scene_time_range"][1]
        first["shot_refs"] += second["shot_refs"]
        self.assertTrue(any("拆分 Job" in err["message"] for err in timeline_errors(self.plan)))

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
        job.pop("continuity_anchor")
        messages = " ".join(e["message"] for e in ds.state_errors(self.scene))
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

    def test_visual_review_is_not_execution_dependency(self):
        req = ds.seam_requirements(self.plan)["S02"]
        self.assertFalse(req["source_review_required"])
        self.assertEqual(req["visual_verification"], "not_run")
        grid = {"type": "generated_video_frame", "source_job": "S01", "required": True,
                "authority": ["scene_layout"], "input_slot": "ref_image_0",
                "file": "runtime_refs/grid.png", "capture": {"mode": "timeline_grid", "points": [0.2, 1.0]}}
        self.assertEqual(ds.binding_errors(req, {"ref_files": [grid["file"]]}, [grid], [], "tela", compiled=True), [])
        self.assertTrue(ds.binding_errors(req, {}, [{**grid, "pin_start": True}], [], "tela"))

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

    def test_text_only_cannot_carry_a_continuing_drama_seam(self):
        job = self.scene["jobs"][1]          # same_scene_new_angle in the example
        self.assertEqual(job["continuity_mode"], "same_scene_new_angle")
        job["continuity_anchor"] = {"method": "text_only", "reason": "describe the planned state"}
        messages = " ".join(e["message"] for e in ds.state_errors(self.scene))
        self.assertIn("E_CONTINUITY_ANCHOR_TEXT_ONLY", messages)
        req = ds.seam_requirements(self.plan)["S02"]
        req["anchor"] = {"method": "text_only", "reason": "describe the planned state"}
        self.assertTrue(ds.binding_errors(req, {}, [], [], "tela"))


class TestTimedVisibility(unittest.TestCase):
    def test_visibility_projection_and_empty_interval(self):
        from build_drama_job_context import job_visibility
        shots = [{"shot_id": "SH1", "scene_start": 10, "scene_end": 20,
                  "composition": {"frame_subjects": ["A"]}}]
        timeline = {"composition_events": [
            {"start": 2, "end": 4, "frame_subjects": ["A", "B"]},
            {"start": 4, "end": 5, "frame_subjects": []}],
            "dialogue_events": [{"start": 0, "end": 2, "character_id": "B"}]}
        rows = job_visibility(shots, timeline, 12, 18)
        self.assertEqual([(r["start"], r["end"], r["frame_subjects"]) for r in rows],
                         [(0, 2, ["A"]), (2, 4, ["A", "B"]), (4, 5, []), (5, 6, ["A"])])

    def test_overlapping_visibility_is_not_silently_resolved(self):
        from build_drama_job_context import job_visibility
        shots = [{"shot_id": "SH1", "composition": {"frame_subjects": ["A"]}}]
        timeline = {"composition_events": [
            {"start": 0, "end": 3, "frame_subjects": ["A"]},
            {"start": 2, "end": 4, "frame_subjects": ["B"]}]}
        with self.assertRaises(ValueError):
            job_visibility(shots, timeline, 0, 4)


class TestDramaPromptStructure(unittest.TestCase):
    def test_concise_voiceover_is_not_rejected_for_word_count(self):
        from h3_rules.drama import Audit, audit_ref2va_craft
        body = """summary:
[reference generation] A private thought.
detailed_description:
A quiet close view of the character.
[Shot 1]
He remains seated. The man (S1) says in an off-screen voiceover:
<d>[Chinese] 我明白了。</d> while his lips remain completely closed.
overall_soundscape:
Quiet room ambience.
non_diegetic_music:
N/A
"""
        expected = {"LINE-001": {"text": "我明白了。", "vocal_mode": "voiceover"}}
        audit = Audit()
        audit_ref2va_craft(body, expected, audit, "S01")
        self.assertEqual(audit.errors, [])
        # Preserve the existing structural requirement for actual spoken words.
        broken = Audit()
        audit_ref2va_craft(body.replace("<d>[Chinese] 我明白了。</d>", "我明白了。"),
                            expected, broken, "S01")
        self.assertIn("E_DIALOGUE_NOT_IN_D", [item["code"] for item in broken.errors])


if __name__ == "__main__":
    unittest.main()
