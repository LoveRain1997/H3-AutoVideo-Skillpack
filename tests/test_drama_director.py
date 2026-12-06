"""Regression tests for the drama-director decision layer.

Covers tools/build_drama_rule_index.py, tools/validate_drama_plan.py and the
mode=drama gate in tools/validate_prompts.py. Run with:
  python -I -X utf8 -B -m unittest discover -s tests -v
"""
from __future__ import annotations

import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EXAMPLE_DIR = REPO / "examples" / "drama"
PLAN = EXAMPLE_DIR / "director-plan.example.json"
PROJECT = EXAMPLE_DIR / "project.example.json"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


builder = _load("build_drama_rule_index")
plan_tool = _load("validate_drama_plan")
prompt_tool = _load("validate_prompts")


def _job(plan: dict, job_id: str) -> dict:
    for sc in plan["scenes"]:
        for jb in sc["jobs"]:
            if jb["id"] == job_id:
                return jb
    raise KeyError(job_id)


def _shot(plan: dict, shot_id: str) -> dict:
    for sc in plan["scenes"]:
        for sh in sc["shots"]:
            if sh["id"] == shot_id:
                return sh
    raise KeyError(shot_id)


def _review(plan: dict, item: str) -> dict:
    for r in plan["review"]:
        if r["item"] == item:
            return r
    raise KeyError(item)


class RuleIndexTests(unittest.TestCase):
    def test_index_is_rebuilt_from_the_vendored_source(self):
        index, problems = builder.build(builder.load_source())
        self.assertEqual(problems, [])
        self.assertEqual(index["counts"], {"main": 558, "supplement": 36})
        on_disk = json.loads(builder.INDEX.read_text(encoding="utf-8"))
        self.assertEqual(on_disk, index)

    def test_every_group_matches_its_declared_count(self):
        index = plan_tool.load_index()
        for g in index["groups"]:
            rules = [r for r in index["rules"] if r["kind"] == "main" and r["group"] == g["code"]]
            self.assertEqual(len(rules), g["claimed"], g["name"])
        ids = [r["id"] for r in index["rules"]]
        self.assertEqual(len(ids), len(set(ids)), "rule ids must be unique")

    def test_find_resolves_a_cited_rule(self):
        hits = plan_tool.find(["后退"])
        self.assertIn("DR-PSY-049", [h["id"] for h in hits])


class ExamplePlanTests(unittest.TestCase):
    def test_example_plan_and_project_pass(self):
        errs, warns = plan_tool.check_plan(PLAN, PROJECT)
        self.assertEqual(errs, [])
        self.assertEqual(warns, [])

    def test_example_prompts_pass_the_build_validator(self):
        self.assertEqual(prompt_tool.validate(PROJECT, PLAN), [])

    def test_example_score_is_full_marks_approve(self):
        errs, warns = plan_tool.check_plan(PLAN, PROJECT)
        self.assertEqual(errs, [])
        plan = json.loads(PLAN.read_text(encoding="utf-8"))
        score = plan_tool.score_plan(plan, errs, warns)
        self.assertEqual(score["verdict"], "approve")
        self.assertEqual(score["total"], 100)
        self.assertTrue(all(g == "pass" for g in score["gates"].values()))

    def test_drama_project_without_a_plan_is_rejected(self):
        errs = prompt_tool.validate(PROJECT)
        self.assertTrue(any(e.startswith("DRAMA-PLAN-MISSING") for e in errs), errs)

    def test_non_drama_project_is_not_gated(self):
        with tempfile.TemporaryDirectory() as tmp:
            task_dir = Path(tmp) / "task"
            task_dir.mkdir(parents=True)
            (task_dir / "choreography.json").write_text(
                json.dumps({"synthetic_fixture": True, "chains": [
                    {"id": "qa-chain", "ten_elements": {"source": "synthetic",
                     "entry": "synthetic", "peak": "synthetic", "recovery": "synthetic",
                     "exit": "synthetic"}}],
                    "used_chains": ["qa-chain"]}), encoding="utf-8")
            p = Path(tmp) / "project.json"
            p.write_text(json.dumps({
                "mode": "dance",
                "scenes": [{"id": "S01", "prompt": "[Shot 1] she lifts her arms\n[Shot 2] 4s she turns",
                            "seconds": 10}],
            }), encoding="utf-8")
            self.assertEqual(prompt_tool.validate(p), [])


class MutatedPlanTests(unittest.TestCase):
    """Each mutation must trip its own error code - never silently pass."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.plan = json.loads(PLAN.read_text(encoding="utf-8"))

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, with_project: bool = False):
        path = Path(self.tmp.name) / "director_plan.json"
        path.write_text(json.dumps(self.plan, ensure_ascii=False), encoding="utf-8")
        return plan_tool.check_plan(path, PROJECT if with_project else None)

    def assertCode(self, code: str, with_project: bool = False):
        errs, _warns = self.check(with_project)
        self.assertTrue(any(code in e for e in errs), f"expected an error containing {code}, got {errs}")

    def assertWarn(self, code: str):
        _errs, warns = self.check()
        self.assertTrue(any(code in w for w in warns), f"expected a warning containing {code}, got {warns}")

    def _line(self, text: str) -> dict:
        return {"speaker": "S2", "language": "Chinese", "face_visible": True, "text": text}

    def test_example_plan_raises_no_script_craft_warnings(self):
        _errs, warns = self.check()
        for code in ("RHY-LONG-SILENCE", "RHY-NO-EVENT", "LINE-FRAGMENT-RUN", "LINE-EXPOSITION"):
            self.assertFalse(any(code in w for w in warns), f"{code} fired on the example: {warns}")

    def test_long_wordless_non_pause_job_warns(self):
        _shot(self.plan, "SC02-SH01")["budget_note"] = ""
        jb = _job(self.plan, "S04")
        jb["lines"] = []
        jb["capacity"]["reaction"] += jb["capacity"]["dialogue"]
        jb["capacity"]["dialogue"] = 0.0
        self.assertWarn("RHY-LONG-SILENCE")

    def test_wordless_job_with_a_budget_note_is_exempt(self):
        jb = _job(self.plan, "S04")
        jb["lines"] = []
        jb["capacity"]["reaction"] += jb["capacity"]["dialogue"]
        jb["capacity"]["dialogue"] = 0.0
        _errs, warns = self.check()
        self.assertFalse(any("RHY-LONG-SILENCE" in w for w in warns), warns)

    def test_pure_reaction_over_breath_limit_warns(self):
        jb = _job(self.plan, "S03")
        jb["capacity"].update({"performance": 2.5, "action": 0.0, "dialogue": 0.0,
                               "camera_move": 0.0, "reaction": 2.0})
        self.assertWarn("RHY-NO-EVENT")

    def test_fragment_run_in_locked_lines_warns(self):
        _job(self.plan, "S04")["lines"] = [self._line(t) for t in ("那", "我", "不是", "别问")]
        self.assertWarn("LINE-FRAGMENT-RUN")

    def test_short_lines_with_an_intent_do_not_warn(self):
        _job(self.plan, "S04")["lines"] = [self._line(t) for t in ("当年那件事", "你就一点不记得了？")]
        _errs, warns = self.check()
        self.assertFalse(any("LINE-FRAGMENT-RUN" in w for w in warns), warns)

    def test_lines_naming_places_warns(self):
        _job(self.plan, "S04")["lines"] = [self._line(t) for t in ("你去客厅等我", "办公室的灯还亮着")]
        self.assertWarn("LINE-EXPOSITION")

    def test_missing_review_item(self):
        self.plan["review"] = [r for r in self.plan["review"] if r["item"] != "节奏呼吸"]
        self.assertCode("REVIEW-ITEM")

    def test_review_item_not_passed(self):
        _review(self.plan, "剪辑语义")["verdict"] = "fix"
        self.assertCode("REVIEW-VERDICT")

    def test_review_notes_too_short_warns(self):
        _review(self.plan, "时间预算")["notes"] = "ok"
        _errs, warns = self.check()
        self.assertTrue(any("REVIEW-NOTES-WEAK" in w for w in warns), warns)

    def test_review_evidence_type_mismatch_warns(self):
        # 景别变化 expects shot/job; a scene-only citation is a weak match.
        _review(self.plan, "景别变化")["evidence"] = ["SC01"]
        _errs, warns = self.check()
        self.assertTrue(any("REVIEW-EVIDENCE-WEAK" in w for w in warns), warns)

    def test_job_over_fifteen_seconds(self):
        jb = _job(self.plan, "S04")
        jb["seconds"] = 16.0
        jb["shot_span"] = [0.0, 16.0]
        self.assertCode("JOB-SECONDS")

    def test_capacity_must_equal_job_length(self):
        _job(self.plan, "S01")["capacity"]["reaction"] = 0.5
        self.assertCode("JOB-CAPACITY")

    def test_several_shots_in_one_job_need_a_fixed_duration_workflow(self):
        jb = _job(self.plan, "S01")
        jb["shot_ids"] = ["SC01-SH01", "SC01-SH02"]
        jb["shots"] = 2
        self.assertCode("JOB-MULTI-SHOT")

    def test_fixed_duration_exception_needs_a_reason(self):
        self._make_fixed_exception_job()
        self.assertCode("JOB-MULTI-SHOT: exception_reason is empty")

    def test_fixed_duration_exception_passes_when_justified(self):
        self._make_fixed_exception_job(reason="workflow only renders 10.5s; the slam, the held "
                                             "hands and the nod stay whole inside one generation")
        errs, warns = self.check()
        self.assertEqual(errs, [])
        self.assertEqual(warns, [])

    def test_fixed_duration_exception_is_capped_at_three_shots(self):
        self._make_fixed_exception_job(reason="fixed workflow")
        scene = self.plan["scenes"][0]
        extra = copy.deepcopy(_shot(self.plan, "SC01-SH03"))
        extra["id"] = "SC01-SH04"
        scene["shots"].append(extra)
        jb = _job(self.plan, "S01")
        jb["shot_ids"].append("SC01-SH04")
        jb["shots"] = 4
        jb["seconds"] = 14.5
        self.plan["duration_capability"]["fixed_seconds"] = 14.5
        self.assertCode("at most 3 shots")

    def _make_fixed_exception_job(self, reason: str = ""):
        """Trim the plan to scene SC01 on a fixed-duration workflow and fold its three shots into one Job."""
        self.plan["scenes"] = self.plan["scenes"][:1]
        self.plan["foreshadows"] = []
        self.plan["duration_capability"] = {"status": "fixed", "fixed_seconds": 10.5}
        scene = self.plan["scenes"][0]
        jb = _job(self.plan, "S01")
        jb.update({"shot_ids": ["SC01-SH01", "SC01-SH02", "SC01-SH03"], "shots": 3, "seconds": 10.5,
                   "exception_reason": reason,
                   "capacity": {"performance": 4.5, "action": 2.0, "dialogue": 0.0,
                                "camera_move": 0.0, "reaction": 4.0}})
        scene["jobs"] = [jb]
        for r in self.plan["review"]:
            r["evidence"] = sorted({"S01" if e in ("S02", "S03", "S04", "S05") else e
                                    for e in r["evidence"] if not e.startswith("SC02")})

    def test_exception_reason_on_a_single_shot_job(self):
        _job(self.plan, "S01")["exception_reason"] = "not needed"
        self.assertCode("JOB-MULTI-SHOT")

    def test_unknown_rule_id(self):
        _shot(self.plan, "SC01-SH01")["rule_ids"] = ["DR-POW-999"]
        self.assertCode("RULE-ID")

    def test_split_shot_handoff_must_continue(self):
        _job(self.plan, "S05")["handoff_in"]["character_state"] = "she is already seated"
        self.assertCode("HANDOFF-MISMATCH")

    def test_split_shot_needs_a_reason(self):
        _job(self.plan, "S04")["split_reason"] = ""
        self.assertCode("JOB-SPLIT")

    def test_dialogue_overload_is_rejected(self):
        jb = _job(self.plan, "S04")
        jb["lines"] = [{"speaker": "S2", "language": "Chinese",
                        "text": "这件事我记得清清楚楚那年冬天你说过的每一句话我都没有忘记过",
                        "face_visible": True}]
        errs, _ = self.check()
        self.assertTrue(any("DIALOGUE-OVERLOAD" in e for e in errs), errs)

    def test_line_missing_field_is_rejected(self):
        jb = _job(self.plan, "S04")
        jb["lines"] = [{"speaker": "S2", "language": "Chinese"}]
        errs, _ = self.check()
        self.assertTrue(any("JOB-LINE" in e for e in errs), errs)

    def test_dialogue_capacity_without_line_warns(self):
        _job(self.plan, "S04")["lines"] = []
        _errs, warns = self.check()
        self.assertTrue(any("DIALOGUE-UNBUDGETED" in w for w in warns), warns)

    def test_optional_handoff_mismatch_is_rejected(self):
        _job(self.plan, "S05")["handoff_in"]["knowledge_state"] = "a different state"
        errs, _ = self.check()
        self.assertTrue(any("HANDOFF-MISMATCH" in e for e in errs), errs)

    def test_beat_density_warns_without_note(self):
        sc = self.plan["scenes"][1]  # SC02, 22s continuous take
        sc["beats"] = [sc["beats"][0]]
        sc["budget_note"] = ""
        _errs, warns = self.check()
        self.assertTrue(any("average beat" in w for w in warns), warns)

    def test_score_is_blocked_when_a_gate_fails(self):
        _review(self.plan, "剪辑语义")["verdict"] = "fix"
        errs, warns = self.check()
        self.assertTrue(errs)
        score = plan_tool.score_plan(self.plan, errs, warns)
        self.assertEqual(score["verdict"], "blocked")

    def test_invalid_rhythm_preference_errors(self):
        self.plan["rhythm_preference"] = "zoom"
        self.assertCode("RHYTHM")

    def test_rhythm_tier_mismatch_warns(self):
        self.plan["rhythm_preference"] = "slow_mood"
        for sc in self.plan["scenes"]:
            sc["budget_note"] = ""
        _errs, warns = self.check()
        self.assertTrue(any("RHYTHM-PREFERENCE" in w for w in warns), warns)

    def test_foreshadow_unknown_id_errors(self):
        self.plan["foreshadows"] = [{"id": "F01", "planted": "SC01", "payoff": "NOPE"}]
        self.assertCode("FORESHADOW-UNKNOWN")

    def test_foreshadow_order_warns(self):
        self.plan["foreshadows"] = [{"id": "F01", "planted": "S05", "payoff": "S01"}]
        _errs, warns = self.check()
        self.assertTrue(any("FORESHADOW-ORDER" in w for w in warns), warns)

    def test_all_jobs_packed_to_ceiling_warns(self):
        for sc in self.plan["scenes"]:
            for jb in sc["jobs"]:
                jb["seconds"] = 15.0
        _errs, warns = self.check()
        self.assertTrue(any("JOB-DURATION-PACKED" in w for w in warns), warns)

    def test_shot_without_camera_motive(self):
        _shot(self.plan, "SC01-SH03")["camera_motivation"] = ""
        self.assertCode("SHOT-FIELD")

    def test_shot_failing_the_delete_test_cannot_be_generated(self):
        _shot(self.plan, "SC01-SH02")["delete_test"]["verdict"] = "cut"
        self.assertCode("DELETE-TEST")

    def test_shot_nothing_generates(self):
        _job(self.plan, "S03")["shot_id"] = "SC01-SH01"
        _job(self.plan, "S03")["shot_span"] = [0.0, 4.0]
        self.assertCode("SHOT-UNCOVERED")

    def test_final_status_needs_the_rule_library(self):
        self.plan["knowledge_status"] = "unavailable"
        self.assertCode("KNOWLEDGE")

    def test_budget_deviation_warns_until_justified(self):
        _shot(self.plan, "SC01-SH03")["estimated_seconds"] = 8.0
        _errs, warns = self.check()
        self.assertEqual(_errs, [])
        self.assertTrue(any("SC01-SH03" in w for w in warns), warns)
        _shot(self.plan, "SC01-SH03")["budget_note"] = "the nod carries the whole decision"
        _errs, warns = self.check()
        self.assertEqual(warns, [])

    def test_project_must_match_the_plan(self):
        project = json.loads(PROJECT.read_text(encoding="utf-8"))
        project["scenes"][0]["seconds"] = 5.0
        path = Path(self.tmp.name) / "project.json"
        path.write_text(json.dumps(project), encoding="utf-8")
        plan_path = Path(self.tmp.name) / "director_plan.json"
        plan_path.write_text(json.dumps(self.plan, ensure_ascii=False), encoding="utf-8")
        errs, _warns = plan_tool.check_plan(plan_path, path)
        self.assertTrue(any("PROJECT: S01 seconds" in e for e in errs), errs)

    def test_second_shot_inside_a_single_shot_job_prompt(self):
        project = json.loads(PROJECT.read_text(encoding="utf-8"))
        project["scenes"][0]["prompt"] += "\n[Shot 2] she looks away"
        path = Path(self.tmp.name) / "project.json"
        path.write_text(json.dumps(project), encoding="utf-8")
        errs = prompt_tool.validate(path, PLAN)
        self.assertTrue(any("DRAMA-MULTI-SHOT" in e for e in errs), errs)


class CopySafety(unittest.TestCase):
    def test_mutation_tests_do_not_touch_the_examples(self):
        before = PLAN.read_bytes()
        plan = json.loads(before)
        plan["scenes"][0]["shots"].clear()
        self.assertEqual(PLAN.read_bytes(), before)
        self.assertTrue(copy.deepcopy(plan) is not plan)


if __name__ == "__main__":
    unittest.main()
