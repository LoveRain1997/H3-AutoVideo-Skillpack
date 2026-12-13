"""Scene-clock authority, H3 shot syntax and the sound contract.

Covers the structural repair: one authoritative Scene timeline sliced into
Job-local seconds, multi-shot Jobs, official MM:SS.mmm cut times, 4-15s Jobs,
matching audio handoffs across a Job seam, and the voiceover/off-screen/device
and soundscape budgets the director now has to design for.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EXAMPLE_PLAN = REPO / "examples" / "drama" / "drama-plan.example.json"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


final_format = load(REPO / "tools" / "final_format.py", "drama_final_format_t")
drama = load(REPO / "tools" / "h3_rules" / "drama.py", "drama_rules_t")
ctx = load(REPO / "tools" / "build_drama_job_context.py", "drama_job_ctx_t")
migrate = load(REPO / "tools" / "migrate_legacy_plans.py", "drama_migrate_t")

try:
    import jsonschema
except ImportError:  # pragma: no cover
    jsonschema = None


def plan() -> dict:
    return json.loads(EXAMPLE_PLAN.read_text(encoding="utf-8"))


def codes(r) -> list[str]:
    return [e["code"] for e in r.errors]


def notes(r) -> list[str]:
    return [e["code"] for e in r.notes]


def scene_of(p: dict) -> dict:
    return p["scenes"][0]


class SceneClockTests(unittest.TestCase):
    def test_example_is_v2_with_one_scene_clock(self):
        p = plan()
        self.assertEqual(p["schema_version"], "drama-director-plan/v2")
        sc = scene_of(p)
        self.assertIn("scene_timeline", sc)
        self.assertIn("audio_direction", sc)
        self.assertTrue(p["voice_profiles"])
        for job in sc["jobs"]:
            self.assertNotIn("timeline", job, "Job must not keep a second hand-written axis")
            self.assertIsInstance(job["duration_seconds"], int)
            self.assertTrue(job["shot_refs"])

    def test_events_shift_from_scene_to_job_clock(self):
        p = plan()
        sc = scene_of(p)
        second = sc["jobs"][1]
        start, end, src = ctx._job_scene_window(sc, second)
        self.assertEqual(src, "declared")
        self.assertEqual((start, end), (12.0, 18.0))
        tl, source, conflicts = ctx._job_timeline(sc, second, start, end)
        self.assertEqual(source, "scene")
        self.assertEqual(conflicts, [])
        ev = next(e for e in tl["sound_events"] if e["event_id"] == "SND-04")
        self.assertAlmostEqual(ev["start"], 0.0)
        self.assertAlmostEqual(ev["end"], 0.8)
        self.assertAlmostEqual(ev["scene_start"], 12.0)

    def test_slice_clips_to_window_and_keeps_scene_bounds(self):
        ev = ctx._slice_events([{"event_id": "X", "start": 10.0, "end": 14.0}], 12.0, 18.0)
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0]["start"], ev[0]["end"]), (0.0, 2.0))
        self.assertEqual((ev[0]["scene_start"], ev[0]["scene_end"]), (10.0, 14.0))

    def test_hand_written_job_timeline_is_flagged_when_it_disagrees(self):
        p = plan()
        sc = scene_of(p)
        second = sc["jobs"][1]
        second["timeline"] = {"sound_events": [{"event_id": "SND-04", "start": 0.4, "end": 0.8}]}
        _, _, conflicts = ctx._job_timeline(sc, second, 12.0, 18.0)
        self.assertTrue(conflicts)
        self.assertTrue(any("SND-04.start" in c for c in conflicts))

    def test_shot_order_follows_shot_refs_not_scene_list_order(self):
        scene = {"shots": [{"shot_id": "SH-01"}, {"shot_id": "SH-02"}, {"shot_id": "SH-03"}]}
        got = [sh["shot_id"] for sh in ctx._job_shots(scene, ["SH-03", "SH-01", "SH-02"])]
        self.assertEqual(got, ["SH-03", "SH-01", "SH-02"])

    def test_slice_marks_events_that_enter_mid_flight(self):
        ev = ctx._slice_events([{"event_id": "D1", "start": 9.0, "end": 12.0},
                                {"event_id": "D2", "start": 13.0, "end": 14.0}], 10.0, 20.0)
        first, second = ev
        self.assertTrue(first["enters_mid_event"])
        self.assertTrue(first["carries_across_cut"])
        self.assertEqual((first["start"], first["end"]), (0.0, 2.0))
        self.assertFalse(second["enters_mid_event"])
        self.assertFalse(second["carries_across_cut"])

    def test_dialogue_events_come_from_the_scene_clock(self):
        scene = {"jobs": [{"job_id": "A", "duration_seconds": 10},
                          {"job_id": "B", "duration_seconds": 10}],
                 "scene_timeline": {"dialogue_events": [
                     {"line_id": "L1", "start": 3.0, "end": 5.0},
                     {"line_id": "L2", "start": 10.5, "end": 12.0},
                     {"line_id": "L3", "start": 9.5, "end": 11.0},
                 ]}}
        lines = {f"L{i}": {"line_id": f"L{i}", "text": f"t{i}"} for i in (1, 2, 3)}
        got = drama.expected_lines(scene, scene["jobs"][1], lines)
        self.assertEqual(list(got), ["L2"], "a line that began earlier must not be re-spoken")

    def test_legacy_plan_without_scene_timeline_still_reads_its_own_timeline(self):
        scene = {"jobs": [{"job_id": "A", "duration_seconds": 10,
                           "timeline": {"dialogue_events": [{"line_id": "L1", "start": 1}]}}]}
        lines = {"L1": {"line_id": "L1", "text": "x"}}
        self.assertEqual(list(drama.expected_lines(scene, scene["jobs"][0], lines)), ["L1"])

    def test_legacy_job_without_window_is_declared_as_derived(self):
        sc = {"jobs": [{"job_id": "A", "duration_seconds": 10, "shot_id": "S1"},
                       {"job_id": "B", "duration_seconds": 6, "shot_id": "S2"}]}
        start, end, src = ctx._job_scene_window(sc, sc["jobs"][1])
        self.assertEqual((start, end, src), (10.0, 16.0, "legacy_derived"))
        self.assertEqual(ctx._job_shot_ids(sc["jobs"][1]), ["S2"])


class PlanCheckTests(unittest.TestCase):
    def run_checks(self, p: dict):
        r = final_format.R()
        final_format.plan_checks(p, r)
        return r

    def test_example_plan_passes(self):
        self.assertEqual(codes(self.run_checks(plan())), [])

    def test_generation_window_is_4_to_15_seconds(self):
        """4-15s 是 H3 单次生成的硬上限，不是风格建议：越界必须在构建前拦停。"""
        p = plan()
        scene_of(p)["jobs"][0]["duration_seconds"] = 16
        r = self.run_checks(p)
        self.assertIn("E_DURATION_LIMIT", codes(r))
        p = plan()
        scene_of(p)["jobs"][0]["duration_seconds"] = 3
        r = self.run_checks(p)
        self.assertIn("E_DURATION_LIMIT", codes(r))
        p = plan()
        scene_of(p)["jobs"][0]["duration_seconds"] = 12
        self.assertEqual(codes(self.run_checks(p)), [])

    def test_scene_windows_must_tile_the_scene(self):
        p = plan()
        job = scene_of(p)["jobs"][1]
        job["scene_time_range"] = [13.0, 19.0]
        self.assertEqual(codes(self.run_checks(p)), [])
        self.assertIn("N_SCENE_WINDOW", notes(self.run_checks(p)))

    def test_audio_handoff_must_match_across_the_seam(self):
        p = plan()
        scene_of(p)["jobs"][1]["handoff_in"]["audio"] = {"voice_state": "different"}
        self.assertEqual(codes(self.run_checks(p)), [])
        self.assertIn("N_AUDIO_HANDOFF", notes(self.run_checks(p)))

    def test_v2_job_must_name_its_shots(self):
        p = plan()
        scene_of(p)["jobs"][1]["shot_refs"] = []
        scene_of(p)["jobs"][1].pop("shot_id", None)
        self.assertEqual(codes(self.run_checks(p)), [])
        self.assertIn("N_SHOT_REF", notes(self.run_checks(p)))

    def test_v1_plan_without_shot_fields_is_not_treated_as_v2(self):
        p = plan()
        p["schema_version"] = "drama-director-plan/v1"
        for job in scene_of(p)["jobs"]:
            job.pop("shot_refs", None)
            job.pop("shot_id", None)
        self.assertNotIn("E_SHOT_REF", codes(self.run_checks(p)))

    def test_sound_event_needs_a_source_and_a_visual_trigger(self):
        p = plan()
        ev = scene_of(p)["scene_timeline"]["sound_events"][0]
        del ev["source"]
        self.assertEqual(codes(self.run_checks(p)), [])
        self.assertIn("N_SOUND_EVENT_CONTRACT", notes(self.run_checks(p)))


class ShotSyntaxTests(unittest.TestCase):
    def audit(self, body: str, refs: list[str], dur: float = 12):
        a = drama.Audit()
        drama.audit_shot_syntax(body, {"shot_refs": refs}, dur, a, "seg01.md")
        return [e["code"] for e in a.errors]

    def test_official_three_digit_cut_passes(self):
        body = ("[Shot 1] The woman stops at the door.\n"
                "[Shot 2] At 00:03.500, the camera cuts to her hand on the handle.\n"
                "[Shot 3] At 00:07.000, the man's voice continues over her face.")
        self.assertEqual(self.audit(body, ["SH1", "SH2", "SH3"]), [])

    def test_first_shot_must_not_carry_a_timecode(self):
        self.assertIn("E_SHOT_FIRST_TS",
                      self.audit("[Shot 1] At 00:01.000, she turns.", ["SH1"]))

    def test_later_shot_without_official_timecode_fails(self):
        self.assertIn("E_SHOT_SYNTAX",
                      self.audit("[Shot 1] She turns.\n[Shot 2] At 3.50s, cut.", ["SH1", "SH2"]))

    def test_cut_beyond_job_length_fails(self):
        self.assertIn("E_SHOT_BEYOND",
                      self.audit("[Shot 1] She turns.\n[Shot 2] At 00:13.000, cut.",
                                 ["SH1", "SH2"], dur=12))

    def test_cut_times_must_increase(self):
        body = ("[Shot 1] She turns.\n[Shot 2] At 00:05.000, cut.\n"
                "[Shot 3] At 00:04.000, cut back.")
        self.assertIn("E_SHOT_ORDER", self.audit(body, ["SH1", "SH2", "SH3"]))

    def test_shot_count_must_match_shot_refs(self):
        body = "[Shot 1] She turns.\n[Shot 2] At 00:03.000, cut to him."
        self.assertIn("E_SHOT_COUNT", self.audit(body, ["SH1"]))

    def test_shot_refs_outside_shot_body_are_not_declarations(self):
        body = ("subject_definitions:\n"
                "S1: the dancer, appears in [Shot 2].\n"
                "retention_analysis:\n"
                "[Shot 1] the identity anchor stays unchanged.\n"
                "detailed_description:\n"
                "[Shot 1] She turns.\n")
        self.assertEqual(self.audit(body, ["SH1"]), [])

    def test_inline_shot_reference_inside_shot_body_is_not_declaration(self):
        body = ("detailed_description:\n"
                "[Shot 1] She turns. The storyboard maps [Shot 2] to a close-up.\n")
        self.assertEqual(self.audit(body, ["SH1"]), [])


class SoundContractTests(unittest.TestCase):
    def audit(self, body: str, modes: dict, beds=None):
        a = drama.Audit()
        scene = {"audio_direction": {"ambience_beds": beds or []}}
        expected = {lid: {"vocal_mode": m} for lid, m in modes.items()}
        drama.audit_sound(body, scene, expected, a, "seg01.md")
        return [e["code"] for e in a.errors], [n["code"] for n in a.notes]

    BODY = (
        "integrated_multimodal_description: [Shot 1] A quiet room.\n"
        "overall_soundscape: Room tone continues under the exchange.\n"
        "non_diegetic_music: A single low piano note enters and stays.\n"
    )

    def test_example_body_passes(self):
        self.assertEqual(self.audit(self.BODY, {"L1": "on_screen_dialogue"}), ([], []))

    def test_voiceover_phrase_and_lips_are_review_notes_not_errors(self):
        errors, notes = self.audit(self.BODY + "She speaks about the letter.\n",
                                   {"L1": "voiceover"})
        self.assertEqual(errors, [])
        self.assertIn("N_VOICEOVER_PHRASE", notes)
        self.assertIn("N_VOICEOVER_LIPS", notes)

    def test_voiceover_with_official_phrase_passes_without_notes(self):
        body = self.BODY + ("She says in an off-screen voiceover: I knew he would come back.\n"
                            "while her lips remain completely closed.\n")
        self.assertEqual(self.audit(body, {"L1": "voiceover"}), ([], []))

    def test_off_screen_and_device_evidence_are_review_notes(self):
        errors, notes = self.audit(self.BODY + "A man (S2) says the line.\n",
                                   {"L2": "off_screen_dialogue"})
        self.assertEqual(errors, [])
        self.assertIn("N_OFFSCREEN_SOURCE", notes)
        errors, notes = self.audit(self.BODY, {"L1": "device_playback"})
        self.assertEqual(errors, [])
        self.assertIn("N_AUDIO_SOURCE", notes)

    def test_soundscape_is_capped_at_four_sentences(self):
        body = (self.BODY.replace("Room tone continues under the exchange.",
                                  "Room tone continues. The lamp hums. A chair creaks. "
                                  "Paper slides. A breath catches.")
                )
        errors, notes = self.audit(body, {})
        self.assertEqual(errors, [])
        self.assertIn("N_SOUNDSCAPE_SENTENCES", notes)

    def test_score_is_capped_at_three_sentences(self):
        body = self.BODY.replace(
            "A single low piano note enters and stays.",
            "A low piano note enters. Strings swell. A cello answers. Percussion ticks.")
        errors, notes = self.audit(body, {})
        self.assertEqual(errors, [])
        self.assertIn("N_SCORE_SENTENCES", notes)

    def test_silence_is_only_justified_when_no_ambience_is_designed(self):
        body = self.BODY.replace("Room tone continues under the exchange.", "N/A.")
        errors, notes = self.audit(body, {})
        self.assertEqual(errors, [])
        self.assertNotIn("N_SILENCE_UNJUSTIFIED", notes)
        beds = [{"bed_id": "AMB-01"}]
        errors, notes = self.audit(body, {}, beds=beds)
        self.assertEqual(errors, [])
        self.assertIn("N_SILENCE_UNJUSTIFIED", notes)


class SchemaTests(unittest.TestCase):
    @unittest.skipIf(jsonschema is None, "jsonschema 未安装")
    def test_example_validates_against_v2_schema(self):
        schema = json.loads((REPO / "schemas" / "drama-plan-v2.schema.json")
                            .read_text(encoding="utf-8"))
        jsonschema.Draft7Validator(schema).validate(plan())

    @unittest.skipIf(jsonschema is None, "jsonschema 未安装")
    def test_migration_lifts_a_legacy_plan_onto_v2(self):
        legacy = {
            "schema_version": "drama-director-plan/v1",
            "plan_id": "DRP-LEGACY", "project_id": "PRJ-LEGACY", "plan_version": 1,
            "dialogue_lines": [{
                "line_id": "LINE-001", "character_id": "CHAR-A", "text": "你还在外面吗？",
                "language": "Chinese", "source_ref": "SC01-BEAT-01", "evidence_refs": ["SC01-BEAT-01"],
                "face_visible": True}],
            "scenes": [{
                "scene_id": "SC01", "shots": [{"shot_id": "SC01-SH01"}],
                "jobs": [{"job_id": "S01", "shot_id": "SC01-SH01", "duration_seconds": 12.4,
                          "timeline": {"actor_events": [{"event_id": "ACT-01",
                                                         "start": 2.0, "end": 4.0}]}}]}],
        }
        m = migrate.Migration()
        out = migrate.upgrade_to_v2(copy.deepcopy(legacy), m)
        self.assertEqual(out["schema_version"], "drama-director-plan/v2")
        job = out["scenes"][0]["jobs"][0]
        self.assertEqual(job["duration_seconds"], 12)
        self.assertEqual(job["scene_time_range"], [0.0, 12.0])
        self.assertEqual(job["shot_refs"], ["SC01-SH01"])
        self.assertNotIn("timeline", job)
        self.assertEqual(out["scenes"][0]["shots"][0]["scene_start"], 0.0)
        ev = out["scenes"][0]["scene_timeline"]["actor_events"][0]
        self.assertEqual((ev["start"], ev["end"]), (2.0, 4.0))
        self.assertEqual(out["dialogue_lines"][0]["voice_profile_id"], "VOICE-001")
        self.assertTrue(out["scenes"][0]["audio_direction"])
        self.assertTrue(m.review_list, "migration must report what it could not know")


if __name__ == "__main__":
    unittest.main()
