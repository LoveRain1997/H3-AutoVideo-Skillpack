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


def run(comp=None, sb="given", score=None, waiver=None):
    comp = example("composition") if comp is None else comp
    sb = example("storyboard") if sb == "given" else sb
    issues: list = []
    with contextlib.redirect_stdout(io.StringIO()):
        ctx = checker.run_check(comp, sb, REG, LIB_LINES, issues)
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
    def test_a_declared_chain_must_exist(self):
        def unknown(c):
            motion(c)["chain"] = "C999"
        self.assertIn("CHAIN-UNKNOWN", errors_of(unknown))

    def test_original_motion_without_chain_needs_only_a_body_description(self):
        # A motion with no library id is an original / integrated motion. It is
        # allowed at any level and needs no authorisation record; it still must
        # describe a body (that contract is tested in MotionDescriptionTests).
        def original(c):
            m = motion(c)
            m["chain"] = None
            m["source"] = None
            m["description"] = "吸气提沉，重心移到左脚后松肩落回，右臂顺势划到侧后方"
        issues = mutated(original)[0]
        self.assertEqual(codes(issues, "ERROR"), set(), issues)
        self.assertNotIn("CHAIN-MISSING", codes(issues))

    def test_undescribed_motion_without_chain_is_still_an_error(self):
        def hollow(c):
            m = motion(c)
            m["chain"] = None
            m["source"] = None
            m["description"] = ""
            m.pop("expansion", None)
        self.assertTrue(codes(mutated(hollow)[0], "ERROR"))

    def test_heading_line_must_match_the_library(self):
        def change(c):
            motion(c)["source"]["heading_line"] = 999
        self.assertIn("SOURCE-LINE", errors_of(change))

    def test_entry_quote_must_be_verbatim(self):
        def change(c):
            motion(c)["source"]["entry_quote"] = "这不是库里的句子"
        self.assertIn("SOURCE-QUOTE", errors_of(change))

    def test_custom_motion_needs_a_name_but_no_permission(self):
        def change(c):
            m = motion(c)
            m["chain"] = None
            m["source"] = None
            m["custom"] = {"name": "自创转身"}
            m["description"] = "拧身带臂起转，两圈后落脚跟收住"
        issues = mutated(change)[0]
        self.assertEqual(codes(issues, "ERROR"), set(), issues)
        self.assertNotIn("CUSTOM-NOT-ALLOWED", codes(issues))

        def form(c):
            m = motion(c)
            m["chain"] = None
            m["source"] = None
            m["custom"] = {"name": "", "reason": "x"}
            m["description"] = "拧身带臂起转，两圈后落脚跟收住"
        self.assertIn("CUSTOM-FORM", errors_of(form))

    def test_custom_motion_may_not_also_claim_a_chain(self):
        def both(c):
            motion(c)["custom"] = {"name": "自创转身"}
        self.assertIn("CUSTOM-CHAIN", errors_of(both))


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


# ---------------------------------------------------------------- 7. provenance, not permission
#
# L0 / L1 / L2 describe how much of a motion is library / adapted / original.
# They are metadata. None of the tests below may produce an ERROR or an INFO
# that tells the director a movement, an adaptation or a repeat is not allowed.

class ProvenanceTests(unittest.TestCase):
    def test_level_must_be_known(self):
        def change(c):
            c["permission"]["level"] = "L9"
        self.assertIn("PERM-LEVEL", errors_of(change))

    def test_l2_needs_no_authorization_record(self):
        def change(c):
            c["permission"] = {"level": "L2", "authorization": None}
        issues = mutated(change)[0]
        self.assertNotIn("L2-NO-AUTH", codes(issues))
        self.assertEqual(codes(issues, "ERROR"), set(), issues)

    def test_adapting_the_core_mechanism_is_allowed_at_l0_and_l1(self):
        def l0(c):
            motion(c)["adaptations"] = [{"field": "technical_peak", "from": "单脚立", "to": "双脚立", "reason": "适合初学者"}]
        issues = mutated(l0)[0]
        self.assertEqual(codes(issues, "ERROR"), set(), issues)

        def l1(c):
            c["permission"] = {"level": "L1", "authorization": None}
            motion(c)["adaptations"] = [{"field": "force_source", "from": "胯", "to": "肩", "reason": "换发力"}]
        issues = mutated(l1)[0]
        self.assertNotIn("L1-CORE", codes(issues))
        self.assertEqual(codes(issues, "ERROR"), set(), issues)

    def test_malformed_adaptation_is_still_a_form_error(self):
        def bad(c):
            motion(c)["adaptations"] = [{"field": "technical_peak", "why": "想改"}]
        self.assertIn("ADAPTATION-FORM", errors_of(bad))

    def _second_motion_reuses_the_first_chain(self, c, reprise_of=None):
        first = motion(c)
        second = seg(c)["motions"][1]
        second["chain"] = first["chain"]
        second["source"] = dict(first["source"])
        second.pop("custom", None)
        if reprise_of is not None:
            second["reprise_of"] = reprise_of
        else:
            second.pop("reprise_of", None)

    def test_repeating_a_chain_needs_no_reprise_declaration(self):
        issues = mutated(self._second_motion_reuses_the_first_chain, sb=None)[0]
        self.assertEqual(codes(issues, "ERROR"), set(), issues)
        self.assertFalse(codes(issues) & {"CHAIN-REPEAT", "REPRISE-NOTE", "REPRISE-CHAIN"}, issues)

    def test_reprise_of_is_optional_but_must_point_at_a_real_motion(self):
        def good(c):
            self._second_motion_reuses_the_first_chain(c, motion(c)["id"])
        issues = mutated(good, sb=None)[0]
        self.assertNotIn("REPRISE-REF", codes(issues))

        def bad(c):
            self._second_motion_reuses_the_first_chain(c, "M00")
        self.assertIn("REPRISE-REF", errors_of(bad, sb=None))

    def test_floor_role_needs_no_floor_layer_registration(self):
        def floor(c):
            motion(c)["role"] = "floor"
            c.pop("floor_layer", None)
        issues = mutated(floor)[0]
        self.assertNotIn("FLOOR-UNDECLARED", codes(issues))
        self.assertEqual(codes(issues, "ERROR"), set(), issues)

    def test_rotation_count_is_never_a_load_signal(self):
        def many(c):
            m = motion(c)
            m["rotation"] = {"full_turns": 9}
        self.assertNotIn("ROTATION-LOAD", notes_of(many))

    def test_named_moves_are_never_blocked(self):
        # A user brief that asks for a leap, a split, a turn and a pull-back is
        # ordinary choreography. The checker must not react to the words.
        def named(c):
            m = motion(c)
            m["chain"] = None
            m["source"] = None
            m["description"] = "大跳落地接一字马，起身连续旋转两圈，收尾定格拉远"
        issues = mutated(named)[0]
        self.assertEqual(codes(issues, "ERROR"), set(), issues)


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

