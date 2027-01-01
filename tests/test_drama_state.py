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
        self.plan = json.loads((ROOT / "tests/fixtures/drama-plan.legacy.json").read_text(encoding="utf-8"))
        self.scene = self.plan["scenes"][0]

    def test_text_state_machine_and_pseudo_inheritance_are_gone(self):
        for old in ("continuity_errors", "projected_handoff", "project_handoffs",
                    "expand_state_draft"):
            self.assertFalse(hasattr(ds, old), old)
        # Matching prose in JSON never creates a seam requirement.
        scene = {
            "scene_id": "SC01",
            "blocking": {"state_timeline": [
                {"state_id": "ST-01", "at": 0, "characters": [
                    {"character_id": "A", "appearance_state_asset_ids": ["AST-A-BASE"]}], "props": []},
                {"state_id": "ST-02", "at": 2, "characters": [
                    {"character_id": "A", "appearance_state_asset_ids": ["AST-A-BASE"]}], "props": []}],
                    "initial_positions": [{"character_id": "A", "zone": "left"}]},
            "shots": [{"shot_id": "SH1", "scene_start": 0, "scene_end": 2},
                      {"shot_id": "SH2", "scene_start": 2, "scene_end": 4}],
            "jobs": [
                {"job_id": "J1", "shot_refs": ["SH1"], "scene_time_range": [0, 2],
                 "duration_seconds": 2, "continuity_mode": "scene_opening"},
                {"job_id": "J2", "shot_refs": ["SH2"], "scene_time_range": [2, 4],
                 "duration_seconds": 2, "continuity_mode": "time_jump"}],
        }
        self.assertEqual(ds.state_errors(scene), [])
        self.assertEqual(ds.seam_requirements({"scenes": [scene]}), {})
        state_reset = {
            **scene,
            "blocking": {"state_timeline": [
                {"state_id": "ST-01", "at": 0, "characters": [
                    {"character_id": "A", "appearance_state_asset_ids": ["AST-A-OLD"]}], "props": []},
                {"state_id": "ST-02", "at": 2, "characters": [
                    {"character_id": "A", "appearance_state_asset_ids": ["AST-A-NEW"]}], "props": []}]},
        }
        # Asset versions may change at any cut without a JSON change_reasons entry.
        self.assertEqual(ds.state_errors(state_reset), [])

    def test_only_visual_state_asset_bindings_are_projected(self):
        rows = self.scene["blocking"]["state_timeline"]
        rows[0]["characters"][0]["appearance_state_asset_ids"] = ["AST-A-BASE"]
        rows[1]["characters"][0]["appearance_state_asset_ids"] = ["AST-A-COAT"]
        rows[0]["props"][0]["visual_state_asset_id"] = "AST-FOLDER-CLOSED"
        spans = ds.job_world_state(self.scene, 0, rows[1]["at"])
        self.assertEqual(spans[0]["characters"][0]["appearance_state_asset_ids"], ["AST-A-BASE"])
        self.assertEqual(spans[0]["props"][0], {"asset_id": "AST-FOLDER",
                                                "visual_state_asset_id": "AST-FOLDER-CLOSED"})
        for key in ("position", "pose", "orientation", "support", "gaze", "state", "holder"):
            self.assertNotIn(f'"{key}"', json.dumps(spans, ensure_ascii=False))

    def test_state_snapshot_shape_is_minimal_and_structural(self):
        rows = self.scene["blocking"]["state_timeline"]
        rows[1]["at"] = rows[0]["at"]
        messages = " ".join(e["message"] for e in ds.state_errors(self.scene))
        self.assertIn("E_SCENE_STATE_TIME", messages)
        rows[1]["at"] = rows[0]["at"] + 1
        rows[0]["characters"].append({"character_id": rows[0]["characters"][0]["character_id"]})
        self.assertIn("E_SCENE_STATE_DUPLICATE",
                      json.dumps(ds.state_errors(self.scene), ensure_ascii=False))

    def test_version_binding_checks_compiled_slot_and_frame_time(self):
        import entry_preparation
        import tempfile
        for i, row in enumerate(self.scene["blocking"]["state_timeline"]):
            row["characters"][0]["appearance_state_asset_ids"] = ["AST-WOUND" if i else "AST-COAT"]
            row["props"][0]["visual_state_asset_id"] = "AST-TORN"
        target = {"id": "S01", "ref_files": ["key.png", "wound.png"]}
        project = {"scenes": [target]}
        key = {"file": "key.png", "asset_id": "AST-KEY", "input_slot": "ref_image_0",
               "picture_label": "<Picture 1>", "time_position": 0,
               "state_asset_ids": ["AST-COAT", "AST-TORN"]}
        wound = {"file": "wound.png", "asset_id": "AST-WOUND", "input_slot": "ref_image_1",
                 "picture_label": "<Picture 2>"}
        resolution = {"engine": "tela", "segments": {"S01": {"references": [key, wound]}}}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            path = root / "task/drama/drama-plan.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(self.plan), encoding="utf-8")
            def check():
                return entry_preparation.binding_errors(root, "drama", project, allow_subset=True,
                                                        resolution=resolution)
            self.assertEqual(check(), [])
            key["state_asset_ids"].append("AST-WOUND")
            self.assertIn("E_STATE_STALE", str(check()))
            key["state_asset_ids"].pop()
            target["ref_files"].reverse()
            self.assertIn("E_STATE_SLOT", str(check()))
            target["ref_files"] = []
            self.assertIn("E_STATE_UNBOUND", str(check()))
            target["first_frame"] = "key.png"
            key["input_slot"] = "first_frame"
            key["picture_label"] = "first_frame"
            target["ref_files"] = ["wound.png"]
            wound.update(input_slot="ref_image_0", picture_label="<Picture 1>")
            self.assertEqual(check(), [])

    def test_cross_episode_grouping_does_not_require_art_state_prose(self):
        from drama_timeline import episode_jobs
        # Multi-episode Jobs group by real episode boundaries. Story-state prose
        # (old ending_state/starting_state copies) is not an engineering contract.
        a = {"episode_id": "EP01", "jobs": [{"job_id": "J01"}],
             "ending_state": {"continuity": {"knows": False}}}
        b = {"episode_id": "EP02", "jobs": [{"job_id": "J02"}],
             "starting_state": {"continuity": {"knows": True}}}
        self.assertEqual(episode_jobs({"scenes": [a, b]}), {"EP01": ["J01"], "EP02": ["J02"]})
        for scene in (a, b):
            scene.pop("ending_state", None)
            scene.pop("starting_state", None)
        self.assertEqual(episode_jobs({"scenes": [a, b]}), {"EP01": ["J01"], "EP02": ["J02"]})

    def test_multi_shot_job_is_not_forced_to_split_at_cut(self):
        # A Job is a production container and may span an authored cut; Python must not
        # force splitting at shot boundaries. Shot ids and cut positions stay intact.
        first, second, *_ = self.scene["jobs"]
        first["scene_time_range"][1] = second["scene_time_range"][1]
        first["duration_seconds"] = first["scene_time_range"][1] - first["scene_time_range"][0]
        first["shot_refs"] += second["shot_refs"]
        remaining = self.scene["jobs"][1:]
        self.scene["jobs"] = [first] + [j for j in remaining if j is not second]
        errs = [e for e in timeline_errors(self.plan) if "拆分 Job" in e["message"] or "shot_refs differ" in e["message"]]
        self.assertEqual(errs, [])
        self.assertEqual(first["shot_refs"], [sh["shot_id"] for sh in self.scene["shots"][:len(first["shot_refs"])]])

    def test_reject_reset_and_missing_anchor(self):
        job = self.scene["jobs"][1]
        job.pop("continuity_anchor")
        messages = " ".join(e["message"] for e in ds.state_errors(self.scene))
        self.assertIn("E_CONTINUITY_ANCHOR_MISSING", messages)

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
