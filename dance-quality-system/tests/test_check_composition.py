# -*- coding: utf-8 -*-
"""Contract tests for the dance quality system (v2).

Scope rule (2026-12-08): the checker verifies structure, ids, references, time and
deterministic contradictions. It never judges whether the dance is good. So every
test here asserts one of three things:

  1. a deterministic defect is reported (ERROR),
  2. a fact that is not a defect is reported as a note, never as a defect,
  3. a label change that leaves the artefact untouched does not change the verdict
     (the GQ1 rename test) - the regression against "tags decide quality".

Run: `python -m pytest dance-quality-system/tests -q`
"""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SYSTEM = ROOT / "dance-quality-system"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, SYSTEM / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load("check_composition")
LIB_LINES = checker.load_library(checker.DEFAULT_LIBRARY)
ENTRIES, PROBLEMS, COUNTS = checker.build_registry(LIB_LINES, checker.CATALOG_DIR)
REG = checker.Registry(ENTRIES)

EMITTED: set[str] = set()


def _recording(factory):
    def gate(code, where, message):
        EMITTED.add(code)
        return factory(code, where, message)
    return gate


checker.error = _recording(checker.error)
checker.note = _recording(checker.note)
checker.warning = checker.note          # v2 has no WARN layer; legacy call sites land on note

try:
    import jsonschema
except ImportError:
    jsonschema = None


def example(part: str) -> dict:
    return json.loads((SYSTEM / "examples" / f"segment-01.{part}.json").read_text(encoding="utf-8"))


def codes(issues, level=None) -> set[str]:
    return {i["code"] for i in issues if level is None or i["level"] == level}


def run(comp=None, sb="given", score="given", waiver=None):
    comp = example("composition") if comp is None else comp
    sb = example("storyboard") if sb == "given" else sb
    score = example("score") if score == "given" else score
    issues: list = []
    with contextlib.redirect_stdout(io.StringIO()):
        ctx = checker.run_check(comp, sb, score, REG, LIB_LINES, issues, waiver)
    return issues, ctx


def mutated(change, **kwargs):
    comp = example("composition")
    change(comp)
    return run(comp, **kwargs)


def errors_of(change, **kwargs) -> set[str]:
    return codes(mutated(change, **kwargs)[0], "ERROR")


def notes_of(change, **kwargs) -> set[str]:
    return codes(mutated(change, **kwargs)[0], "INFO")


def seg(comp) -> dict:
    return comp["segments"][0]


def motion(comp) -> dict:
    return comp["segments"][0]["motions"][0]


def shot(sb) -> dict:
    return sb["segments"][0]["shots"][0]


# ---------------------------------------------------------------- 1. baseline

class ExampleTests(unittest.TestCase):
    def test_example_passes_contract_without_errors(self):
        issues, _ctx = run()
        self.assertEqual(codes(issues, "ERROR"), set(),
                         [i for i in issues if i["level"] == "ERROR"])

    def test_example_emits_facts_that_are_counts_not_verdicts(self):
        _issues, ctx = run()
        facts = {f["fact_id"]: f for f in checker.facts_of(ctx)}
        self.assertEqual(set(facts), {"segments", "motions", "holds", "shots", "heroes",
                                      "rotation_full_turns", "clip_seconds"})
        for fact in facts.values():
            self.assertIsInstance(fact["value"], (int, float))
            self.assertNotIn("score", fact)
            self.assertNotIn("grade", fact)

    def test_no_issue_is_level_warning(self):
        issues, _ctx = run()
        self.assertEqual({i["level"] for i in issues} - {"ERROR", "INFO"}, set())


# ---------------------------------------------------------------- 2. schema

@unittest.skipIf(jsonschema is None, "jsonschema 未安装")
class SchemaTests(unittest.TestCase):
    def test_composition_schema_version(self):
        self.assertIn("COMP-SCHEMA", errors_of(lambda c: c.update(schema="dance-composition/v2")))

    def test_storyboard_schema_version(self):
        def change(_c):
            sb = example("storyboard")
            sb["schema"] = "storyboard/v2"
            return sb
        comp = example("composition")
        issues, _ = run(comp, change(None))
        self.assertIn("SB-SCHEMA", codes(issues, "ERROR"))

    def test_score_schema_version(self):
        def change(_c):
            sc = example("score")
            sc["schema"] = "dance-score/v2"
            return sc
        comp = example("composition")
        issues, _ = run(comp, "given", change(None))
        self.assertIn("SCORE-SCHEMA", codes(issues, "ERROR"))

    def test_two_candidates_are_no_longer_required(self):
        """v2: a source may name one candidate; the second contestant was a formality."""
        def change(c):
            motion(c)["source"]["candidates"] = ["C1"]
        self.assertNotIn("SOURCE-CANDIDATES", errors_of(change))

    def test_short_text_is_allowed_anywhere(self):
        """字数不是质量：any text field accepts one character."""
        def change(c):
            motion(c)["source"]["reason"] = "短"
        self.assertEqual(errors_of(change), set())


# ---------------------------------------------------------------- 3. ids and references

class IdTests(unittest.TestCase):
    def test_segment_id_shape_and_duplicate(self):
        def change(c):
            seg(c)["id"] = "S1"
        self.assertIn("SEG-ID", errors_of(change))

        def dup(c):
            c["segments"].append(copy.deepcopy(seg(c)))
            seg(c)["id"] = "SEG01"
            c["segments"][1]["id"] = "SEG01"
            c["work"]["duration_seconds"] = 30.0
        self.assertIn("SEG-ID-DUP", errors_of(dup))

    def test_motion_id_shape_and_duplicate(self):
        def change(c):
            motion(c)["id"] = "1"
        self.assertIn("MOTION-ID", errors_of(change))

        def dup(c):
            first = copy.deepcopy(motion(c))
            first["range"] = [2.5, 5.0]
            seg(c)["motions"].append(first)
        self.assertIn("MOTION-ID-DUP", errors_of(dup))

    def test_section_points_at_a_real_segment(self):
        def change(c):
            c["sections"][0]["segment_ids"] = ["SEG99"]
        self.assertIn("SECTION-SEGMENT", errors_of(change))

    def test_storyboard_shot_ids_are_sequential(self):
        def change(_c):
            sb = example("storyboard")
            shot(sb)["id"] = "SEG01-SH9"
            return sb
        issues, _ = run(example("composition"), change(None))
        self.assertIn("SB-SHOT-ID", codes(issues, "ERROR"))

    def test_storyboard_reference_outside_the_segment(self):
        def change(_c):
            sb = example("storyboard")
            shot(sb)["motion_refs"] = ["M99"]
            return sb
        issues, _ = run(example("composition"), change(None))
        self.assertIn("SB-MOTION-UNKNOWN", codes(issues, "ERROR"))


class SourceTests(unittest.TestCase):
    def test_chain_is_required_and_must_exist(self):
        def missing(c):
            motion(c)["chain"] = None
        self.assertIn("CHAIN-MISSING", errors_of(missing))

        def unknown(c):
            motion(c)["chain"] = "C999"
        self.assertIn("CHAIN-UNKNOWN", errors_of(unknown))

    def test_heading_line_must_match_the_library(self):
        def change(c):
            motion(c)["source"]["heading_line"] = 999
        self.assertIn("SOURCE-LINE", errors_of(change))

    def test_entry_quote_must_be_verbatim(self):
        def change(c):
            motion(c)["source"]["entry_quote"] = "这不是库里的句子"
        self.assertIn("SOURCE-QUOTE", errors_of(change))

    def test_custom_motion_needs_permission_and_form(self):
        def change(c):
            motion(c)["custom"] = {"name": "自创转身", "reason": "库里没有"}
        self.assertIn("CUSTOM-NOT-ALLOWED", errors_of(change))

        def form(c):
            c["permission"] = {"level": "L2", "authorization": {"granted": True, "by": "user", "note": "授权"}}
            motion(c)["custom"] = {"name": "", "reason": ""}
        self.assertIn("CUSTOM-FORM", errors_of(form))


# ---------------------------------------------------------------- 4. body description

class MotionDescriptionTests(unittest.TestCase):
    """The ten-element quota is dead; a body must still be described somewhere."""

    def test_no_description_and_no_substantive_legacy_expansion_is_an_error(self):
        def change(c):
            m = motion(c)
            m.pop("expansion", None)
            m.pop("description", None)
        self.assertIn("MOTION-DESCRIPTION", errors_of(change))

    def test_a_single_short_description_is_enough(self):
        def change(c):
            m = motion(c)
            m.pop("expansion", None)
            m["description"] = "吸气提沉后松肩落回，重心留在左脚"
        self.assertEqual(errors_of(change), set())

    def test_legacy_expansion_with_states_and_two_items_is_enough(self):
        def change(c):
            m = motion(c)
            m.pop("description", None)
            m["expansion"] = {
                "state": {"in": "站立", "out": "提气立直"},
                "force_source": "呼气下沉",
                "technical_peak": "第三拍到位",
            }
        self.assertEqual(errors_of(change), set())

    def test_level_and_dynamics_accept_any_language(self):
        """The enum was the machine judging a body position. Text now, judgement by review."""
        def change(c):
            motion(c)["tags"]["level"] = "正面半蹲，重心低于站立"
            motion(c)["tags"]["dynamics"] = "fast→slow 的四连快断开"
        self.assertEqual(errors_of(change), set())


# ---------------------------------------------------------------- 5. time

class TimeTests(unittest.TestCase):
    def test_motion_range_inside_the_segment(self):
        def change(c):
            motion(c)["range"] = [0.0, 16.0]
        self.assertIn("MOTION-RANGE", errors_of(change))

    def test_motions_do_not_overlap(self):
        def change(c):
            second = copy.deepcopy(motion(c))
            second["id"] = "M02"
            second["chain"] = "C2"
            second["range"] = [1.0, 3.0]
            seg(c)["motions"].append(second)
        self.assertIn("MOTION-OVERLAP", errors_of(change))

    def test_work_duration_is_the_sum_of_segments(self):
        def change(c):
            c["work"]["duration_seconds"] = 238.32
        self.assertIn("WORK-DURATION", errors_of(change))

    def test_hold_needs_a_range_inside_the_segment_and_a_pose(self):
        def change(c):
            seg(c)["holds"] = [{"id": "H01", "range": [20.0, 21.0], "pose": "定住"}]
        self.assertIn("HOLD-RANGE", errors_of(change))

        def pose(c):
            seg(c)["holds"] = [{"id": "H01", "range": [13.0, 14.0], "pose": ""}]
        self.assertIn("HOLD-POSE", errors_of(pose))

    def test_storyboard_must_cover_the_segment(self):
        def change(_c):
            sb = example("storyboard")
            sb["segments"][0]["shots"][-1]["end"] = 12.0
            return sb
        issues, _ = run(example("composition"), change(None))
        self.assertIn("SB-COVERAGE", codes(issues, "ERROR"))


# ---------------------------------------------------------------- 6. continuity

class ContinuityTests(unittest.TestCase):
    def test_state_ids_that_disagree_break_the_chain(self):
        def change(c):
            motions = seg(c)["motions"]
            motions[0]["expansion"]["state"]["out_id"] = "STATE-A"
            motions[1]["expansion"]["state"]["in_id"] = "STATE-B"
        self.assertIn("STATE-BREAK", errors_of(change))

    def test_matching_state_ids_pass(self):
        def change(c):
            motions = seg(c)["motions"]
            motions[0]["expansion"]["state"]["out_id"] = "STATE-A"
            motions[1]["expansion"]["state"]["in_id"] = "STATE-A"
        self.assertEqual(errors_of(change), set())

    def test_missing_ids_are_a_note_not_a_defect(self):
        issues, _ = run()
        self.assertIn("STATE-ID-MISSING", codes(issues, "INFO"))
        self.assertEqual(codes(issues, "ERROR"), set())


# ---------------------------------------------------------------- 7. permission

class PermissionTests(unittest.TestCase):
    def test_level_must_be_known(self):
        def change(c):
            c["permission"]["level"] = "L9"
        self.assertIn("PERM-LEVEL", errors_of(change))

    def test_l2_needs_a_user_authorization_record(self):
        def change(c):
            c["permission"] = {"level": "L2", "authorization": None}
        self.assertIn("L2-NO-AUTH", errors_of(change))

    def test_l0_may_not_adapt(self):
        def change(c):
            motion(c)["adaptations"] = [{"field": "technical_peak", "why": "想改"}]
        self.assertIn("L0-ADAPTATION", errors_of(change))

    def test_l1_may_not_touch_the_core_mechanism(self):
        def change(c):
            c["permission"] = {"level": "L1", "authorization": None}
            motion(c)["adaptations"] = [{"field": "force_source", "why": "换个发力"}]
        self.assertIn("L1-CORE", errors_of(change))


# ---------------------------------------------------------------- 8. hero

class HeroTests(unittest.TestCase):
    def hero_comp(self):
        comp = example("composition")
        m = motion(comp)
        m["role"] = "hero"
        # hero_id 必须与动链同源：要么是锚点相同的 HERO 模板，要么直接引用本动作的动链。
        m["hero"] = {"hero_id": "C1", "family": "AIR", "template": "HERO-01",
                     "feasibility": "A", "music_peak": {"time": 1.2, "event": "第二拍重音"},
                     "visual_purpose": "看见腾空", "lock": [1.2, 1.5]}
        return comp

    def run_hero(self, comp):
        """Run without the score: a contract error must not be masked by a passing score."""
        return run(comp, "given", None)

    def test_baseline_hero_block_passes(self):
        issues, _ = self.run_hero(self.hero_comp())
        self.assertEqual(codes(issues, "ERROR"), set())

    def test_hero_block_requires_the_hero_role(self):
        comp = self.hero_comp()
        motion(comp)["role"] = "main"
        issues, _ = self.run_hero(comp)
        self.assertIn("HERO-ROLE", codes(issues, "ERROR"))

    def test_peak_must_fall_inside_the_motion(self):
        comp = self.hero_comp()
        motion(comp)["hero"]["music_peak"]["time"] = 9.0
        issues, _ = self.run_hero(comp)
        self.assertIn("HERO-PEAK", codes(issues, "ERROR"))

    def test_lock_must_fall_inside_the_motion(self):
        comp = self.hero_comp()
        motion(comp)["hero"]["lock"] = [4.0, 5.0]
        issues, _ = self.run_hero(comp)
        self.assertIn("HERO-LOCK", codes(issues, "ERROR"))

    def test_purpose_is_presence_only(self):
        comp = self.hero_comp()
        motion(comp)["hero"]["visual_purpose"] = "看"
        issues, _ = self.run_hero(comp)
        self.assertEqual(codes(issues, "ERROR"), set())


# ---------------------------------------------------------------- 9. storyboard camera

class StoryboardTests(unittest.TestCase):
    def sb_with(self, change):
        sb = example("storyboard")
        change(shot(sb))
        return run(example("composition"), sb)

    def test_top_down_is_a_fact_note_not_a_defect(self):
        """Top-down framing is an artistic choice; recorded as INFO, never an error."""
        issues, _ = self.sb_with(lambda s: s["camera"].update(viewpoint="I.7"))
        self.assertIn("TOP-DOWN", codes(issues, "INFO"))
        self.assertNotIn("TOP-DOWN", codes(issues, "ERROR"))

        issues, _ = self.sb_with(lambda s: (s["camera"].update(viewpoint="I.7"),
                                            s.update(concept_shot=True)))
        self.assertNotIn("TOP-DOWN", codes(issues, "INFO"))

    def test_fixed_camera_with_a_trigger_is_a_contradiction(self):
        def change(s):
            s["camera"]["movement"] = None
            s["camera"]["trigger_time"] = 1.0
        issues, _ = self.sb_with(change)
        self.assertIn("CAM-FIXED-TRIGGER", codes(issues, "ERROR"))

    def test_fixed_camera_without_a_trigger_is_legal(self):
        """Locked camera is a legitimate choice; only the contradiction is an error."""
        def change(s):
            s["camera"]["movement"] = None
            s["camera"].pop("trigger_time", None)
            s["camera"].pop("trigger_ref", None)
        issues, _ = self.sb_with(change)
        self.assertNotIn("CAM-FIXED-TRIGGER", codes(issues, "ERROR"))

    def test_shot_delivery_fields_are_presence_only(self):
        def change(s):
            s["start_state"] = ""
        issues, _ = self.sb_with(change)
        self.assertIn("SB-FIELD", codes(issues, "ERROR"))

    def test_camera_missing_field_is_a_note_not_a_defect(self):
        def change(s):
            s["camera"].pop("geometry", None)
        issues, _ = self.sb_with(change)
        self.assertIn("CAMERA-FIELD", codes(issues, "INFO"))
        self.assertNotIn("CAMERA-FIELD", codes(issues, "ERROR"))

    def test_handwritten_viewpoint_is_not_an_error(self):
        """A prose viewpoint (no I.x code, no physical numbers) is legal;
        the catalog code is a reference, not a contract requirement."""
        def change(s):
            s["camera"].update(viewpoint="knee height looking slightly up")
        issues, _ = self.sb_with(change)
        self.assertNotIn("SB-VIEWPOINT", codes(issues, "ERROR"))
        self.assertEqual(codes(issues, "ERROR"), set(),
                         [i for i in issues if i["level"] == "ERROR"])

    def test_movement_without_trigger_is_a_note(self):
        """A moving camera missing its trigger reports the trajectory fact as
        INFO, not a contract error; a dangling motion reference would still be."""
        def change(s):
            s["camera"].pop("trigger_time", None)
            s["camera"].pop("trigger_ref", None)
        issues, _ = self.sb_with(change)
        self.assertIn("CAM-TRIGGER-TIME", codes(issues, "INFO"))
        self.assertIn("CAM-TRIGGER-REF", codes(issues, "INFO"))
        self.assertNotIn("CAM-TRIGGER-TIME", codes(issues, "ERROR"))
        self.assertNotIn("CAM-TRIGGER-REF", codes(issues, "ERROR"))

    def test_handwritten_viewpoint_with_trajectory_passes(self):
        """Prose viewpoint, no I.x code, no physical numbers, a two-beat
        trajectory with valid refs and in-window `at`: no ERROR."""
        def change(s):
            cam = s["camera"]
            cam.update(viewpoint="knee height looking slightly up", movement=None,
                       position=None, geometry=None, path=None, end_position=None,
                       trigger_time=None, trigger_ref=None,
                       trajectory=[
                           {"at": 1.0, "behavior": "slow lateral truck beside her",
                            "trigger_ref": "M01", "end_framing": "medium full body"},
                           {"at": 3.0, "behavior": "settle into waist-up framing",
                            "trigger_ref": "M02", "end_framing": "waist-up close"},
                       ])
        issues, _ = self.sb_with(change)
        self.assertEqual(codes(issues, "ERROR"), set(),
                         [i for i in issues if i["level"] == "ERROR"])

    def test_trajectory_problems_are_notes_not_errors(self):
        """Missing fields, a dangling ref and an out-of-window `at` are facts
        recorded as INFO; none blocks the contract."""
        def change(s):
            cam = s["camera"]
            cam.update(movement=None, trigger_time=None, trigger_ref=None,
                       trajectory=[
                           {"at": 99.0, "behavior": "arc around her",
                            "trigger_ref": "M99", "end_framing": "close-up"},
                           {"at": "第四拍", "behavior": "", "trigger_ref": "", "end_framing": ""},
                       ])
        issues, _ = self.sb_with(change)
        self.assertIn("CAM-TRAJ-WINDOW", codes(issues, "INFO"))
        self.assertIn("CAM-TRAJ-REF", codes(issues, "INFO"))
        self.assertIn("CAM-TRAJ-FIELD", codes(issues, "INFO"))
        self.assertEqual(codes(issues, "ERROR"), set(),
                         [i for i in issues if i["level"] == "ERROR"])


# ---------------------------------------------------------------- 10. score integrity

class ScoreTests(unittest.TestCase):
    def score_with(self, change):
        sc = example("score")
        change(sc)
        return run(example("composition"), "given", sc)

    def test_reviewer_must_be_independent(self):
        issues, _ = self.score_with(lambda s: s["reviewer"].update(involved_in_choreography=True))
        self.assertIn("REVIEWER-INDEPENDENT", codes(issues, "ERROR"))

    def test_self_review_is_rejected(self):
        """评审者与编舞者是同一个会话：自评不合格。"""
        issues, _ = self.score_with(lambda s: s["reviewer"].update(id="director-A"))
        self.assertIn("SELF-REVIEW", codes(issues, "ERROR"))

    def test_total_band_and_decision_must_agree(self):
        issues, _ = self.score_with(lambda s: s.update(total=99.0))
        self.assertTrue({"SCORE-TOTAL", "SCORE-SUBSCORE-SUM"} & codes(issues, "ERROR"))

    def test_dimension_score_stays_in_range(self):
        def change(s):
            next(d for d in s["dimensions"] if d["key"] == "music_fit")["score"] = 20
        issues, _ = self.score_with(change)
        self.assertIn("SCORE-RANGE", codes(issues, "ERROR"))

    def test_a_high_score_may_not_mask_a_contract_error(self):
        comp = example("composition")
        seg(comp)["id"] = "S1"
        issues, _ = run(comp, "given", example("score"))
        self.assertIn("SCORE-COMPLIANCE-MASK", codes(issues, "ERROR"))


# ---------------------------------------------------------------- 11. waiver

class WaiverTests(unittest.TestCase):
    def waiver(self, **over):
        base = {"schema": "g6-waiver/v1", "authorized_by": "user", "accepted_risk": True,
                "reason": "开发阶段先看结构", "authorized_at": "2026-12-08"}
        base.update(over)
        return base

    def test_only_the_user_can_waive(self):
        issues, _ = run(example("composition"), "given", None, self.waiver(authorized_by="agent"))
        self.assertIn("WAIVER-AUTH", codes(issues, "ERROR"))

    def test_risk_must_be_explicit(self):
        issues, _ = run(example("composition"), "given", None, self.waiver(accepted_risk=False))
        self.assertIn("WAIVER-RISK", codes(issues, "ERROR"))

    def test_waiver_and_score_together_are_a_conflict(self):
        issues, _ = run(example("composition"), "given", example("score"), self.waiver())
        self.assertIn("WAIVER-SCORE-CONFLICT", codes(issues, "ERROR"))

    def test_valid_waiver_is_a_note_not_a_pass(self):
        issues, _ = run(example("composition"), "given", None, self.waiver())
        self.assertEqual(codes(issues, "ERROR"), set())
        self.assertIn("G6-WAIVED-BY-USER", codes(issues, "INFO"))
        self.assertEqual(checker.review_state(None, True)["state"], "REVIEW_WAIVED")


# ---------------------------------------------------------------- 12. tri-state and gate status

class TriStateTests(unittest.TestCase):
    def test_contract_state_is_three_valued(self):
        self.assertEqual(checker.contract_state([], []), "CONTRACT_PASS")
        self.assertEqual(checker.contract_state([checker.error("X", "w", "m")], []), "CONTRACT_BLOCKED")
        self.assertEqual(checker.contract_state([], ["jsonschema 未安装"]), "CONTRACT_NOT_RUN")

    def test_not_run_wins_over_clean_checks(self):
        """A check that never ran must never be报告成 PASS."""
        self.assertEqual(checker.contract_state([], ["x"]), "CONTRACT_NOT_RUN")


class GateStatusTests(unittest.TestCase):
    def write(self, review):
        tmp = Path(tempfile.mkdtemp()) / "gate_status.json"
        payload = checker.write_gate_status(tmp, "CONTRACT_PASS", [], [], [], Path("x.json"), review)
        written = json.loads(tmp.read_text(encoding="utf-8"))
        return payload, written

    def test_approved_review_reaches_final_acceptance(self):
        review = checker.review_state(example("score"), False)   # 85.5 / approve
        payload, written = self.write(review)
        self.assertEqual(payload["final"]["state"], "FINAL_ACCEPTED")
        self.assertTrue(all(payload["final"]["locks"].values()))
        self.assertEqual(written["schema_version"], "gate-status/v2")

    def test_repair_review_is_not_acceptance(self):
        sc = example("score")
        sc.update(total=75.5, band="需要修改", decision="repair")
        payload, _ = self.write(checker.review_state(sc, False))
        self.assertEqual(payload["final"]["state"], "NOT_ACCEPTED")
        self.assertFalse(payload["final"]["locks"]["score_at_or_above_threshold"])

    def test_no_score_is_unscored_not_approved(self):
        payload, _ = self.write(checker.review_state(None, False))
        self.assertEqual(payload["review"]["state"], "UNSCORED")
        self.assertEqual(payload["final"]["state"], "NOT_ACCEPTED")

    def test_contract_blocked_blocks_everything(self):
        tmp = Path(tempfile.mkdtemp()) / "gate_status.json"
        payload = checker.write_gate_status(tmp, "CONTRACT_BLOCKED", [], [], [], Path("x.json"),
                                            checker.review_state(example("score"), False))
        self.assertEqual(payload["final"]["state"], "NOT_ACCEPTED")

    def test_status_carries_the_no_judgement_statement(self):
        _payload, written = self.write(checker.review_state(example("score"), False))
        self.assertIn("No artistic-quality judgement", written["statement"])
        self.assertNotIn("score", written["contract"])


# ---------------------------------------------------------------- 13. GQ1 rename test

class RenameTest(unittest.TestCase):
    """The GQ1 regression: changing labels only must not change the machine verdict."""

    def test_label_only_changes_do_not_change_the_verdict(self):
        base_issues, base_ctx = run()
        comp = example("composition")
        relabeled = copy.deepcopy(comp)
        m = motion(relabeled)
        m["tags"]["level"] = "半蹲低位"
        m["tags"]["dynamics"] = "先快后极慢"
        m["tags"]["move_types"] = ["完全另一个名字"]
        m["tags"]["body_parts"] = ["脚踝"]
        for section in relabeled.get("sections", []):
            section["role"] = "自由文本高潮"
        issues, ctx = run(relabeled)
        self.assertEqual(codes(issues, "ERROR"), codes(base_issues, "ERROR"))
        self.assertEqual(checker.facts_of(ctx), checker.facts_of(base_ctx))

    def test_labels_never_become_a_score(self):
        _issues, ctx = run()
        facts = checker.facts_of(ctx)
        self.assertFalse(any(isinstance(f["value"], str) and "分" in f["value"] for f in facts))


# ---------------------------------------------------------------- 14. command line

class CommandLineTests(unittest.TestCase):
    def cli(self, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = checker.main(argv)
        return code, buf.getvalue()

    def test_contract_exit_codes(self):
        comp = SYSTEM / "examples" / "segment-01.composition.json"
        sb = SYSTEM / "examples" / "segment-01.storyboard.json"
        code, out = self.cli(["contract", str(comp), "--storyboard", str(sb)])
        self.assertEqual(code, 0)
        self.assertIn("CONTRACT: PASS", out)
        self.assertIn("No artistic-quality judgement was performed.", out)

    def test_blocked_contract_exits_one(self):
        comp = example("composition")
        seg(comp)["id"] = "S1"
        tmp = Path(tempfile.mkdtemp()) / "c.json"
        tmp.write_text(json.dumps(comp, ensure_ascii=False), encoding="utf-8")
        sb = SYSTEM / "examples" / "segment-01.storyboard.json"
        code, out = self.cli(["contract", str(tmp), "--storyboard", str(sb)])
        self.assertEqual(code, 1)
        self.assertIn("CONTRACT: BLOCKED", out)

    def test_gate_status_is_written_by_the_tool(self):
        comp = SYSTEM / "examples" / "segment-01.composition.json"
        sb = SYSTEM / "examples" / "segment-01.storyboard.json"
        score = SYSTEM / "examples" / "segment-01.score.json"
        out_path = Path(tempfile.mkdtemp()) / "gate_status.json"
        code, out = self.cli(["check", str(comp), "--storyboard", str(sb), "--score", str(score),
                              "--gate-status", str(out_path)])
        self.assertEqual(code, 0)
        self.assertIn("FINAL: FINAL_ACCEPTED", out)
        written = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(written["schema_version"], "gate-status/v2")
        self.assertEqual(written["review"]["state"], "REVIEW_APPROVED")


# ---------------------------------------------------------------- 14b. review-report/v2 path

def v2_report(artifact_hash, value=85.0, status="APPROVE", findings=None):
    return {
        "schema_version": "review-report/v2", "review_id": "REV-001",
        "artifact_ref": "composition.json", "artifact_hash": artifact_hash,
        "review_type": "plan", "reviewer_type": "independent_agent",
        "status": status, "findings": findings or [],
        "independence_basis": "reviewer never saw the creator session",
        "review_session": {"creator_session": "c1", "reviewer_session": "r1",
                           "saw_self_review": False, "independence_level": "separate_context"},
        "scored": True, "score": {"value": value, "scale": 100,
                                   "rubric_version": "dance-review/v2.1", "threshold": 80},
        "reviewed_version": 1, "created_at": "2026-12-08T00:00:00+08:00",
    }


class ReviewReportTests(unittest.TestCase):
    """The gate must read review-report/v2 as a first-class review product, not as a bad score file."""

    def test_v2_approve_is_approved(self):
        state = checker.review_state(v2_report("a" * 64), False)
        self.assertEqual(state["state"], "REVIEW_APPROVED")
        self.assertEqual(state["total"], 85.0)
        self.assertEqual(state["critical"], 0)

    def test_critical_finding_blocks_even_with_approve(self):
        report = v2_report("a" * 64, findings=[{"finding_id": "F-1", "severity": "critical",
                                                "dimension": "continuity", "refs": ["SEG01"],
                                                "recommendation": "补拍"}])
        self.assertEqual(checker.review_state(report, False)["state"], "REVIEW_REPAIR")

    def test_below_threshold_is_repair(self):
        self.assertEqual(checker.review_state(v2_report("a" * 64, value=75.0), False)["state"],
                         "REVIEW_REPAIR")

    def test_revise_status_is_repair_even_above_threshold(self):
        self.assertEqual(checker.review_state(v2_report("a" * 64, status="REVISE"), False)["state"],
                         "REVIEW_REPAIR")

    def test_no_score_is_unscored(self):
        report = v2_report("a" * 64)
        report.pop("score")
        self.assertEqual(checker.review_state(report, False)["state"], "UNSCORED")

    def test_critical_zeroes_the_no_blocker_lock(self):
        report = v2_report("a" * 64, findings=[{"finding_id": "F-1", "severity": "major",
                                                "dimension": "camera", "refs": ["SEG01"],
                                                "recommendation": "改机位"}])
        state = checker.review_state(report, False)
        payload = checker.write_gate_status(Path(tempfile.mkdtemp()) / "g.json",
                                            "CONTRACT_PASS", [], [], [], Path("x.json"), state)
        self.assertTrue(payload["final"]["locks"]["no_blocker"])
        self.assertEqual(payload["final"]["state"], "FINAL_ACCEPTED")

    def test_cli_reads_v2_review_and_rejects_stale_hash(self):
        comp = SYSTEM / "examples" / "segment-01.composition.json"
        sb = SYSTEM / "examples" / "segment-01.storyboard.json"
        tmp = Path(tempfile.mkdtemp())
        report_path = tmp / "review.json"
        report_path.write_text(json.dumps(v2_report(checker.file_hash(comp)),
                                          ensure_ascii=False), encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = checker.main(["check", str(comp), "--storyboard", str(sb),
                                 "--review", str(report_path), "--gate-status", str(tmp / "g.json")])
        self.assertEqual(code, 0)
        self.assertIn("REVIEW_APPROVED", buf.getvalue())
        self.assertEqual(json.loads((tmp / "g.json").read_text(encoding="utf-8"))["final"]["state"],
                         "FINAL_ACCEPTED")

        stale = v2_report("0" * 64)
        report_path.write_text(json.dumps(stale, ensure_ascii=False), encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = checker.main(["check", str(comp), "--storyboard", str(sb),
                                 "--review", str(report_path)])
        self.assertEqual(code, 1)
        self.assertIn("REVIEW-STALE-HASH", buf.getvalue())


def _bundle():
    return {"c": example("composition"), "sb": example("storyboard"),
            "sc": example("score"), "w": None}


def _motions(b):
    return b["c"]["segments"][0]["motions"]


def _shots(b):
    return b["sb"]["segments"][0]["shots"]


def _dim(b, key):
    return next(d for d in b["sc"]["dimensions"] if d["key"] == key)


ROUTINE_ID = next(k for k, v in ENTRIES.items() if v["catalog"] == "routine-catalog.md")
ALIAS_CHAIN = next(k for k, v in ENTRIES.items()
                   if v["kind"] == "索引别名" and v["catalog"] != "motion-catalog.md")


def _reprise(b, times):
    """Append `times` re-appearances of the first chain, each with variation + reason."""
    base = copy.deepcopy(_motions(b)[0])
    for i in range(times):
        m = copy.deepcopy(base)
        m["id"] = f"M{5 + i:02d}"
        m["range"] = [7.5 + i * 0.5, 8.0 + i * 0.5]
        m["reprise_of"] = "M01"
        m["variation"] = {"tempo": "放慢", "amplitude": "收小"}
        m["reprise_reason"] = "主题在这段回来是刻意的呼应"
        b["c"]["segments"][0]["motions"].append(m)


CASES: list[tuple[str, object]] = [
    # work / permission / bookkeeping
    ("WORK-SCOPE", lambda b: b["c"]["work"].update(scope="part")),
    ("COMP-STATUS", lambda b: b["c"].update(status="locked")),
    ("WORK-BPM", lambda b: b["c"]["work"].pop("bpm")),
    ("WORK-BPM-FAKE", lambda b: b["c"]["work"].update(music={"status": "unavailable"})),
    # segments
    ("SEG-SECONDS", lambda b: b["c"]["segments"][0].update(seconds=20.0)),
    ("SEG-ENTRY", lambda b: b["c"]["segments"][0].update(entry="jump")),
    ("SEG-RESET-REASON", lambda b: b["c"]["segments"][0].update(entry="reset")),
    ("SEG-KIND", lambda b: b["c"]["segments"][0].update(kind="solo")),
    ("SEG-KIND-FIELD", lambda b: b["c"]["segments"][0].update(kind="insert")),
    ("SEG-EMPTY", lambda b: b["c"]["segments"][0].update(motions=[], holds=[])),
    # motions
    ("MOTION-ROLE", lambda b: _motions(b)[0].update(role="solo")),
    ("SOURCE-READ", lambda b: _motions(b)[0]["source"].update(read_status="title_only")),
    ("ROTATION-FORM", lambda b: _motions(b)[0].update(rotation={"full_turns": 1.5})),
    ("ADAPTATION-FORM", lambda b: _motions(b)[0].update(adaptations=[{"field": "tempo"}]))
    ,
    ("CHAIN-ARCHIVE-ID", lambda b: _motions(b)[0].update(chain="D001-A5")),
    ("CHAIN-NOT-ORIGINAL", lambda b: _motions(b)[0].update(chain=ALIAS_CHAIN)),
    ("FLOOR-UNDECLARED", lambda b: (_motions(b)[0].update(role="floor"),
                                    b["c"].update(floor_layer={"chains": [], "reason": "垫底"}))),
    ("FLOOR-REASON", lambda b: b["c"].update(floor_layer={"chains": ["C1"]})),
    # routines and gaps
    ("ROUTINE-UNKNOWN", lambda b: b["c"]["routines"].append({"routine_id": "ROUTINE-999"})),
    ("ROUTINE-ROLE", lambda b: b["c"]["routines"].append({"routine_id": ROUTINE_ID, "role": "style"})),
    ("ROUTINE-APPLIED", lambda b: b["c"]["routines"].append({"routine_id": ROUTINE_ID, "how_applied": ""})),
    ("GAP-FORM", lambda b: b["c"].update(gaps=[{"layer": "MOTION"}])),
    # hero
    ("HERO-MISSING", lambda b: _motions(b)[3].pop("hero")),
    ("HERO-ID", lambda b: _motions(b)[3]["hero"].update(hero_id="G2")),
    ("HERO-MISMATCH", lambda b: _motions(b)[3]["hero"].update(hero_id="HERO-CHAIN-C35")),
    ("HERO-FAMILY", lambda b: _motions(b)[3]["hero"].update(family="SPIN")),
    ("HERO-GRADE", lambda b: _motions(b)[3]["hero"].update(feasibility="D")),
    ("HERO-TEMPLATE", lambda b: _motions(b)[3]["hero"].update(template="HERO-99")),
    ("HERO-PURPOSE", lambda b: _motions(b)[3]["hero"].update(visual_purpose="")),
    # theme reprise: repeating a chain is an artistic choice; only a declared reference
    # that points nowhere / at another theme is a factual contradiction.
    ("REPRISE-REF", lambda b: (_reprise(b, 1), _motions(b)[4].update(reprise_of="M99"))),
    ("REPRISE-CHAIN", lambda b: (_reprise(b, 1), _motions(b)[4].update(reprise_of="M02"))),
    # sections
    ("SECTION-ID", lambda b: b["c"]["sections"][0].update(id="S1")),
    ("SECTION-ID-DUP", lambda b: b["c"]["sections"].append(copy.deepcopy(b["c"]["sections"][0]))),
    ("SECTION-COVERAGE", lambda b: b["c"]["sections"].append(
        {"id": "SEC02", "role": "收束", "segment_ids": ["SEG01"]})),
    # storyboard structure
    ("SB-EMPTY", lambda b: b["sb"]["segments"][0].update(shots=[])),
    ("SB-SECONDS", lambda b: b["sb"]["segments"][0].update(seconds=20.0)),
    ("SB-SHOT-RANGE", lambda b: _shots(b)[0].update(end=0.0)),
    ("SB-SEGMENT-MISSING", lambda b: b["sb"].update(segments=[])),
    ("SB-SIZE", lambda b: _shots(b)[0].update(size="wide2")),
    ("CAMERA-LOCK-UNKNOWN", lambda b: _shots(b)[0]["camera"].update(locks=["LOCK-X"])),
    ("SB-MOTION-REF", lambda b: _shots(b)[0].update(motion_refs=[])),
    ("MOTION-UNCOVERED", lambda b: [s.update(motion_refs=["M01"]) for s in _shots(b)]),
    ("CUT-MID-MOTION", lambda b: (_shots(b)[0].update(end=1.0), _shots(b)[1].update(start=1.0))),
    # camera trigger: only a dangling motion reference is a deterministic error;
    # missing trigger time / ref and out-of-window times are trajectory facts (INFO).
    ("CAM-TRIGGER-UNKNOWN", lambda b: _shots(b)[0]["camera"].update(trigger_ref="M99")),
    # score integrity
    ("REVIEWER-ROLE", lambda b: b["sc"]["reviewer"].update(role="choreographer")),
    ("REVIEWER-DATE", lambda b: b["sc"]["reviewer"].pop("reviewed_at")),
    ("SCORE-COMPLIANCE-FIELD", lambda b: b["sc"]["compliance"].update(passed="yes")),
    ("SCORE-DIMENSION-UNKNOWN", lambda b: b["sc"]["dimensions"].append({"key": "vibes", "score": 1})),
    ("SCORE-DIMENSION-DUP", lambda b: b["sc"]["dimensions"].append(
        copy.deepcopy(b["sc"]["dimensions"][0]))),
    ("SCORE-DIMENSION-MISSING", lambda b: b["sc"]["dimensions"].pop(0)),
    ("SCORE-SUBSCORE-SUM", lambda b: _dim(b, "source_integrity").update(
        subscores={"a": 1, "b": 2}, score=15)),
    ("SCORE-DEDUCTION-FORM", lambda b: _dim(b, "source_integrity")["deductions"].append({"points": -1})),
    ("SCORE-REF", lambda b: _dim(b, "source_integrity")["deductions"].append(
        {"points": 1, "reason": "扣", "ref": "ZZZ"})),
    ("SCORE-ARITHMETIC", lambda b: _dim(b, "source_integrity").update(score=14)),
    ("SCORE-EVIDENCE", lambda b: _dim(b, "source_integrity").update(evidence=[])),
    ("SCORE-EVIDENCE-NOTE", lambda b: _dim(b, "source_integrity").update(
        evidence=[{"ref": "M01"}])),
    ("SCORE-SUGGESTION-FORM", lambda b: b["sc"]["repair_suggestions"].append({"ref": "M01"})),
    ("SCORE-BAND", lambda b: b["sc"].update(band="需要修改")),
    ("SCORE-DECISION", lambda b: b["sc"].update(decision="accept")),
    ("SCORE-COMPLIANCE-STALE", lambda b: b["sc"]["compliance"].update(passed=False)),
    ("SCORE-ARTISTRY-PART", lambda b: _dim(b, "artistry")["parts"].update(visual_theme=3.0)),
    ("SCORE-ARTISTRY-SUM", lambda b: _dim(b, "artistry")["parts"].update(
        visual_theme=1.0, emotional_development=1.0, motion_motivation=1.0,
        visual_memory_point=1.0)),
    # waiver form
    ("WAIVER-SCHEMA", lambda b: b.update(sc=None, w={})),
    ("WAIVER-REASON", lambda b: b.update(sc=None, w={"schema": "g6-waiver/v1", "authorized_by": "user",
                                                     "accepted_risk": True, "reason": "",
                                                     "authorized_at": "2026-12-08"})),
    ("WAIVER-DATE", lambda b: b.update(sc=None, w={"schema": "g6-waiver/v1", "authorized_by": "user",
                                                   "accepted_risk": True, "reason": "开发阶段",
                                                   "authorized_at": "08/12/2026"})),
]


class FieldGateTableTests(unittest.TestCase):
    def test_each_field_gate_fires_on_its_own_mutation(self):
        for code, mutate in CASES:
            with self.subTest(code=code):
                b = _bundle()
                mutate(b)
                issues, _ = run(b["c"], b["sb"], b["sc"], b.get("w"))
                self.assertIn(code, codes(issues, "ERROR"),
                              [i for i in issues if i["level"] == "ERROR"])

    def test_final_without_a_score_is_an_error(self):
        comp = example("composition")
        comp["status"] = "final"
        issues, _ = run(comp, "given", None)
        self.assertIn("FINAL-WITHOUT-SCORE", codes(issues, "ERROR"))

    def test_final_below_the_delivery_line_may_not_be_approved(self):
        comp = example("composition")
        comp["status"] = "final"
        sc = example("score")
        for d in sc["dimensions"]:
            if d["key"] == "choreography_richness":
                d["score"] = 10
                d["deductions"] = [{"points": 10, "reason": "示例：降分", "ref": "M01"}]
        sc["total"] = 75.5
        sc["band"] = "需要修改"
        sc["decision"] = "repair"
        issues, _ = run(comp, "given", sc)
        self.assertIn("FINAL-NOT-APPROVED", codes(issues, "ERROR"))

    def test_final_without_a_storyboard_is_an_error(self):
        comp = example("composition")
        comp["status"] = "final"
        issues, _ = run(comp, None, example("score"))
        self.assertIn("SB-MISSING", codes(issues, "ERROR"))

# ---------------------------------------------------------------- 16. gate coverage

def source_error_codes() -> set[str]:
    text = (SYSTEM / "check_composition.py").read_text(encoding="utf-8")
    import re
    return set(re.findall(r'error\("([A-Z0-9-]+)', text))


# Codes that this suite cannot trigger from the shipped example without building a
# second fixture: catalog builders and preflight failures. They are structural
# claims of the same kind as the rest; the list is explicit so nothing disappears
# silently.
# Codes this suite cannot reach from the shipped example: catalogue-integrity checks
# need a corrupted catalog directory, and the schema preflight needs a broken
# environment. Both are deterministic contract claims; the whitelist is explicit so
# nothing can disappear silently.
DECLARED_UNTRIGGERED: set[str] = {
    "SCHEMA-UNAVAILABLE", "SCHEMA-UNREADABLE",
    "CAT-PROV-MISSING", "CAT-PROV-BROKEN", "CAT-MISSING", "CAT-SHAPE", "CAT-KIND",
    "CAT-ID-DUP", "CAT-ROW-MISMATCH", "CAT-ANCHOR", "CAT-QUOTE", "CAT-ORIGINAL-TOKEN",
    "CAT-ALIAS-COLLISION", "CAT-COVERAGE",
}


class ZzGateCoverageTests(unittest.TestCase):
    def test_every_error_code_is_either_exercised_or_declared(self):
        missing = source_error_codes() - DECLARED_UNTRIGGERED - EMITTED
        self.assertEqual(missing, set(),
                         f"这些 ERROR 规则没有任何用例触发，也没有登记豁免：{sorted(missing)}")

    def test_declared_list_does_not_rot(self):
        stale = DECLARED_UNTRIGGERED - source_error_codes()
        self.assertEqual(stale, set(), f"豁免表里已不存在于代码的编号：{sorted(stale)}")
        overlap = DECLARED_UNTRIGGERED & EMITTED
        self.assertEqual(overlap, set(), f"这些编号其实已被用例触发，应从豁免表删除：{sorted(overlap)}")


if __name__ == "__main__":
    unittest.main()
