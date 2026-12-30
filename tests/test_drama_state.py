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

    def test_closed_eyes_with_gaze_target_is_not_schema_conflict(self):
        character = self.scene["blocking"]["state_timeline"][0]["characters"][0]
        character.update(eye_state="closed", gaze="toward the door")
        messages = " ".join(e["message"] for e in ds.state_errors(self.scene))
        self.assertNotIn("E_SCENE_EYE_GAZE", messages)

    def test_sparse_director_draft_materializes_before_validation(self):
        import tempfile
        from artifact_compiler import apply_design
        self.plan["inherit_persistent_state"] = True
        rows = self.scene["blocking"]["state_timeline"]
        a = rows[0]["characters"][0]
        a.update(appearance_details={"left_arm": "cut", "costume": "black"},
                 appearance_state_asset_ids=["AST-BLACK", "AST-CUT"])
        rows[1]["characters"][0].update(appearance_details={"costume": "white"},
                                        appearance_state_asset_ids={"remove": ["AST-BLACK"], "add": ["AST-WHITE"]})
        rows[0]["props"][0].update(owner="CHAR-A", hand="right", state="broken")
        rows[1]["props"] = [{"asset_id": "AST-FOLDER", "holder": "CHAR-A", "hand": "left"}]
        for row in rows[2:]:
            row.pop("props")
        request = {"artifacts": {"drama_plan": self.plan}}
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "task/drama/drama-plan.json"
            apply_design(d, "drama", request, write=False)
            self.assertFalse(target.exists())
            apply_design(d, "drama", request, write=True)
            self.assertEqual(apply_design(d, "drama", request, write=True)["changed"], [])
            actual = json.loads(target.read_text(encoding="utf-8"))
            self.assertNotIn("inherit_persistent_state", actual)
            end = actual["scenes"][0]["blocking"]["state_timeline"][-1]
            self.assertEqual(end["characters"][0]["appearance_details"], {"left_arm": "cut", "costume": "white"})
            self.assertEqual(end["characters"][0]["appearance_state_asset_ids"], ["AST-CUT", "AST-WHITE"])
            self.assertEqual(end["props"], [{"asset_id": "AST-FOLDER", "holder": "CHAR-A", "owner": "CHAR-A",
                                             "state": "broken", "hand": "left"}])
            self.assertNotIn("props", rows[-1])

    def test_sparse_reentry_respects_story_track_and_deliberate_release(self):
        def scene(track, person, props):
            return {"continuity_track": track, "blocking": {"state_timeline": [
                {"characters": [dict(character_id="A", **person)], "props": props}]}}
        plan = {"scenes": [
            scene("main", {"appearance_details": {"left_arm": "cut"}, "pose": "standing"},
                  [{"asset_id": "P", "holder": "A", "hand": "right", "state": "broken"}]),
            scene("past", {}, []), scene("main", {"pose": "seated"}, []),
            scene("main", {"appearance_details": {"left_arm": None}},
                  [{"asset_id": "P", "holder": None, "location": "desk"}]),
            scene("main", {}, [])]}
        ds.expand_state_draft(plan)
        _, past, now, release, later = [s["blocking"]["state_timeline"][0] for s in plan["scenes"]]
        self.assertEqual(past, {"characters": [{"character_id": "A"}], "props": []})
        self.assertEqual(now["characters"][0]["pose"], "seated")
        self.assertEqual(now["characters"][0]["appearance_details"]["left_arm"], "cut")
        self.assertEqual(now["props"][0]["hand"], "right")
        self.assertEqual(release["props"], [{"asset_id": "P", "state": "broken", "location": "desk"}])
        self.assertFalse(later["props"])
        self.assertFalse(later["characters"][0].get("appearance_details"))

    def test_cross_episode_physical_reset_cannot_hide_behind_matching_summary(self):
        from drama_timeline import episode_jobs
        self.scene.update(episode_id="EP01", ending_state={"continuity": {"knows": True}})
        for row in self.scene["blocking"]["state_timeline"]:
            row["characters"][0].update(appearance_state_asset_ids=["AST-BLACK", "AST-WOUND"],
                                        appearance_details={"left_arm": "bleeding"})
            row["props"][0].update(holder="CHAR-A", hand="left", owner="CHAR-A", state="broken")
        second = copy.deepcopy(self.scene)
        second.update(scene_id="SC02", episode_id="EP02",
                      starting_state={"continuity": {"knows": True}, "discontinuity_reason": "later"})
        for job in second["jobs"]:
            job["job_id"] += "2"
        self.plan["scenes"].append(second)
        for row in second["blocking"]["state_timeline"]:
            row["characters"][0].update(appearance_state_asset_ids=["AST-WHITE"])
            row["characters"][0].pop("appearance_details")
            row["props"][0].update(holder="CHAR-B", hand="right", state="intact")
        opening = second["blocking"]["state_timeline"][0]
        reasons = {"CHAR-A.AST-BLACK": "removed", "CHAR-A.AST-WHITE": "changed",
                   "CHAR-A.AST-WOUND": "treated", "CHAR-A.left_arm": "healed",
                   "AST-FOLDER.holder": "passed to B", "AST-FOLDER.hand": "B takes it",
                   "AST-FOLDER.state": "repaired", "AST-FOLDER.location": "moved"}
        with self.assertRaisesRegex(ValueError, "E_CONTINUITY_CHANGE"):
            episode_jobs(self.plan)
        messages = " ".join(e["message"] for e in timeline_errors(self.plan))
        for key in reasons:
            self.assertIn(key, messages)
        opening["change_reasons"] = reasons
        self.assertEqual(ds.continuity_errors(self.plan), [])
        self.assertEqual(len(episode_jobs(self.plan)), 2)
        del reasons["CHAR-A.AST-WOUND"]
        self.assertIn("CHAR-A.AST-WOUND", ds.continuity_errors(self.plan)[0]["message"])

    def test_cutaway_and_flashback_do_not_reset_present(self):
        row = self.scene["blocking"]["state_timeline"][-1]
        row["characters"][0]["appearance_details"] = {"left_arm": "bandage"}
        row["props"][0].update(holder="CHAR-A", hand="right")
        opening = copy.deepcopy(row)
        opening["characters"][0].pop("appearance_details")
        opening["props"] = []
        self.plan["scenes"].extend([
            {"scene_id": "SC02", "blocking": {"state_timeline": [
                {"state_id": "away", "characters": [], "props": []}]}},
            {"scene_id": "SC03", "continuity_track": "memory", "blocking": {"state_timeline": [opening]}},
            {"scene_id": "SC04", "blocking": {"state_timeline": [opening]}}])
        errors = ds.continuity_errors(self.plan)
        self.assertEqual(len(errors), 2)
        self.assertTrue(all(e["path"].startswith("SC04/") for e in errors))
        self.plan["scenes"][-1]["blocking"]["state_timeline"] = [row]
        self.assertEqual(ds.continuity_errors(self.plan), [])

    def test_performance_only_event_cannot_erase_injury(self):
        from check_deliverables import schema_check
        import tempfile
        rows = self.scene["blocking"]["state_timeline"]
        self.scene["continuity_track"] = "main"
        for row in rows:
            row["characters"][0]["appearance_details"] = {"left_arm": "bandaged"}
            row["props"][0].update(owner="CHAR-B", visual_state_asset_id="AST-TORN")
        rows[0]["props"][0]["hand"] = "right"
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "plan.json"

            def check():
                path.write_text(json.dumps(self.plan), encoding="utf-8")
                return schema_check(path, "schemas/drama-plan-v2.schema.json")
            self.assertEqual(check(), ("VALID", []))
            rows[2]["characters"][0].pop("appearance_details")
            self.assertIn("CHAR-A.left_arm", str(check()))
            rows[2]["change_reasons"] = {"CHAR-A.left_arm": "  "}
            self.assertEqual(check()[0], "INVALID")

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
