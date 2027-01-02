import json
import sys
import tempfile
import unittest
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
SCHEMA = json.loads((ROOT / "schemas/drama-plan-v2.schema.json").read_text(encoding="utf-8"))


def minimal_plan():
    return {
        "schema_version": "drama-director-plan/v2",
        "plan_id": "DRP-MIN",
        "project_id": "MIN",
        "plan_version": 1,
        "status": "draft",
        "contract_ref": "task/common/user-contract.json",
        "canon_ref": "task/common/canon.md",
        "reference_registry_ref": "task/reference-map.json",
        "asset_registry_ref": "assets/manifest.json",
        "scenes": [{
            "scene_id": "SC01",
            "shots": [{"shot_id": "SC01-SH01"}],
            "jobs": [{
                "job_id": "JOB-01", "shot_refs": ["SC01-SH01"],
                "duration_seconds": 5, "h3_mode": "Ref2VA",
                "scene_time_range": [0, 5], "continuity_mode": "scene_opening",
            }],
        }],
        "dialogue_lines": [],
        "voice_profiles": [],
    }


class DramaPlanMinimalContractTests(unittest.TestCase):
    def test_silent_listener_needs_no_placeholder_position_or_voice(self):
        import drama_timeline
        import audio_decision
        plan = minimal_plan()
        scene = plan["scenes"][0]
        scene["shots"][0]["reference_character_ids"] = ["B"]
        scene["scene_timeline"] = {"actor_events": [{"character_id": "C"}]}
        line = {"character_id": "A", "line_id": "L1", "addressee_character_id": "B",
                "listener_character_ids": ["C"]}
        plan["dialogue_lines"] = [line]
        self.assertEqual(drama_timeline.dialogue_relation_errors(plan), [])
        line["gaze_target_character_id"] = "UNKNOWN"
        self.assertTrue(drama_timeline.dialogue_relation_errors(plan))
        plan["audio_strategy"] = "dialogue_drive"
        voice = audio_decision.resolve(plan)["voice_routes"]["A"]
        self.assertEqual(voice["identity_requirement"], "strict")
        self.assertEqual(voice["status"], "VOICE_CANDIDATE")

    def test_art_fields_are_not_required_execution_contract(self):
        jsonschema.Draft7Validator(SCHEMA).validate(minimal_plan())

    def test_authored_execution_fields_validate_and_art_shadow_fields_are_gone(self):
        plan = minimal_plan()
        plan["scenes"][0]["scene_timeline"] = {"dialogue_events": []}
        plan["scenes"][0]["audio_direction"] = {}
        plan["voice_profiles"] = [{"voice_id": "VOICE-A", "character_id": "CHAR-A", "language": "Chinese"}]
        plan["dialogue_lines"] = [{
            "line_id": "LINE-01", "character_id": "CHAR-A", "text": "回来。",
            "delivery": {"emotion": "克制"},
        }]
        jsonschema.Draft7Validator(SCHEMA).validate(plan)
        # Fields that only copied art prose into JSON are removed, not just made optional.
        for target, key in ((plan["scenes"][0], "dramatic_change"),
                            (plan["scenes"][0], "starting_state"),
                            (plan["scenes"][0]["shots"][0], "audience_purpose"),
                            (plan["scenes"][0]["shots"][0], "cut_in_reason"),
                            (plan["scenes"][0]["shots"][0], "pov"),
                            (plan["scenes"][0]["shots"][0], "edit_relation")):
            bad = json.loads(json.dumps(plan, ensure_ascii=False))
            if target is plan["scenes"][0]:
                bad["scenes"][0][key] = "art prose"
            else:
                bad["scenes"][0]["shots"][0][key] = "art prose"
            with self.assertRaises(jsonschema.ValidationError):
                jsonschema.Draft7Validator(SCHEMA).validate(bad)

    def test_multi_episode_minimal_plan_without_art_state_builds(self):
        import drama_timeline
        plan = minimal_plan()
        scene2 = json.loads(json.dumps(plan["scenes"][0], ensure_ascii=False))
        plan["scenes"][0]["episode_id"] = "EP01"
        plan["scenes"].append({
            **scene2,
            "scene_id": "SC02", "episode_id": "EP02",
            "shots": [{"shot_id": "SC02-SH01"}],
            "jobs": [{
                "job_id": "JOB-02", "shot_refs": ["SC02-SH01"],
                "duration_seconds": 5, "h3_mode": "Ref2VA",
                "scene_time_range": [0, 5], "continuity_mode": "scene_opening",
            }],
        })
        jsonschema.Draft7Validator(SCHEMA).validate(plan)
        self.assertEqual(drama_timeline.episode_jobs(plan),
                         {"EP01": ["JOB-01"], "EP02": ["JOB-02"]})
        self.assertEqual(drama_timeline.timeline_errors(plan), [])

    def test_minimal_contract_runs_through_timeline_and_context_builders(self):
        import build_drama_job_context as bdjc
        import drama_timeline
        plan = minimal_plan()
        self.assertEqual(drama_timeline.timeline_errors(plan), [])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plan_path = root / "task/drama/drama-plan.json"
            plan_path.parent.mkdir(parents=True)
            plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            (root / "project.json").write_text(json.dumps({"mode": "drama", "engine": "tela"}), encoding="utf-8")
            ctx = bdjc.build_context(plan_path, "JOB-01")
        self.assertEqual(ctx["job_id"], "JOB-01")
        self.assertEqual(ctx["duration_seconds"], 5.0)
        self.assertIn("shot_designs", ctx)
        self.assertNotIn("audience_state", ctx)

    def test_repository_minimal_example_is_executable_without_art_fields(self):
        import build_drama_job_context as bdjc
        import drama_timeline
        plan = json.loads((ROOT / "examples/drama/drama-plan.minimal.example.json").read_text(encoding="utf-8"))
        jsonschema.Draft7Validator(SCHEMA).validate(plan)
        self.assertEqual(drama_timeline.timeline_errors(plan), [])
        for key in ("directorial_thesis", "story_model", "episode_engine"):
            self.assertNotIn(key, plan)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plan_path = root / "task/drama/drama-plan.json"
            plan_path.parent.mkdir(parents=True)
            plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            (root / "project.json").write_text(json.dumps({"mode": "drama", "engine": "tela"}), encoding="utf-8")
            ctx = bdjc.build_context(plan_path, "S01")
        self.assertEqual(ctx["job_id"], "S01")
        self.assertEqual(ctx["duration_seconds"], 5.0)

    def test_formal_example_and_natural_language_master_are_the_reference_pair(self):
        example = ROOT / "examples/drama/drama-plan.example.json"
        plan = json.loads(example.read_text(encoding="utf-8"))
        jsonschema.Draft7Validator(SCHEMA).validate(plan)
        master = example.with_name("drama-director-master.example.md")
        self.assertTrue(master.is_file())
        text = master.read_text(encoding="utf-8")
        self.assertIn("自然语言", text)
        self.assertIn("H3", text)
        for key in ("directorial_thesis", "story_model", "handoff_in", "handoff_out"):
            self.assertNotIn(key, json.dumps(plan, ensure_ascii=False))
        self.assertNotIn("reason", json.dumps(plan["scenes"][0]["jobs"][1]["continuity_anchor"], ensure_ascii=False))

    def test_art_handoff_and_anchor_reason_are_rejected_by_schema(self):
        base = minimal_plan()
        bad_handoff = json.loads(json.dumps(base, ensure_ascii=False))
        bad_handoff["scenes"][0]["jobs"][0]["handoff_out"] = {"prompt_anchor": "art prose"}
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.Draft7Validator(SCHEMA).validate(bad_handoff)
        bad_reason = json.loads(json.dumps(base, ensure_ascii=False))
        bad_reason["scenes"][0]["jobs"][0]["continuity_anchor"] = {
            "method": "runtime_ref", "reason": "art prose"}
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.Draft7Validator(SCHEMA).validate(bad_reason)
        plan = json.loads(json.dumps(base, ensure_ascii=False))
        plan["scenes"][0]["jobs"][0]["continuity_anchor"] = {"method": "runtime_ref"}
        jsonschema.Draft7Validator(SCHEMA).validate(plan)


if __name__ == "__main__":
    unittest.main()
