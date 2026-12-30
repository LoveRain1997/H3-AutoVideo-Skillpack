import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import audio_batch
import audio_decision
import audio_production as ap
import drama_timeline


def base_plan():
    return {
        "schema_version": "drama-director-plan/v2",
        "plan_id": "P-TEST",
        "project_id": "P-TEST",
        "plan_version": "1",
        "status": "draft",
        "dialogue_lines": [
            {
                "line_id": "LINE-001",
                "character_id": "CHAR-A",
                "text": "你凭什么？",
                "voice_profile_id": "VOICE-001",
                "vocal_mode": "on_screen_dialogue",
                "addressee_character_id": "CHAR-B",
                "listener_character_ids": ["CHAR-C"],
                "gaze_target_character_id": "CHAR-B",
            },
            {
                "line_id": "LINE-002",
                "character_id": "CHAR-B",
                "text": "凭我是你的老板。",
                "voice_profile_id": "VOICE-002",
                "vocal_mode": "on_screen_dialogue",
                "addressee_character_id": "CHAR-A",
                "listener_character_ids": ["CHAR-C"],
                "gaze_target_character_id": "CHAR-A",
            },
        ],
        "voice_profiles": [
            {
                "voice_id": "VOICE-001",
                "character_id": "CHAR-A",
                "language": "Chinese",
                "voice_description": "A clear, restrained feminine voice.",
                "reference_audio_id": "VOICE-SAMPLE-A",
            },
            {
                "voice_id": "VOICE-002",
                "character_id": "CHAR-B",
                "language": "Chinese",
                "voice_description": "A calm mid-register masculine voice.",
                "reference_audio_id": None,
            },
        ],
        "scenes": [
            {
                "scene_id": "SC01",
                "blocking": {
                    "space_id": "office",
                    "initial_positions": [
                        {"character_id": "CHAR-A", "zone": "left", "orientation": "facing_right", "gaze_target": "CHAR-B"},
                        {"character_id": "CHAR-B", "zone": "right", "orientation": "facing_left", "gaze_target": "CHAR-A"},
                        {"character_id": "CHAR-C", "zone": "background", "orientation": "observing", "gaze_target": "CHAR-A"},
                    ],
                    "state_timeline": [],
                },
                "jobs": [{"job_id": "JOB-01", "scene_time_range": [0, 5], "duration_seconds": 5}],
                "scene_timeline": {
                    "dialogue_events": [
                        {"event_id": "DIA-01", "line_id": "LINE-001", "character_id": "CHAR-A", "start": 1, "end": 2.5},
                        {"event_id": "DIA-02", "line_id": "LINE-002", "character_id": "CHAR-B", "start": 3, "end": 4.5},
                    ]
                },
            }
        ],
    }


def mixed_plan():
    plan = base_plan()
    plan["audio_production_plan"] = {
        "schema_version": "audio-production-plan/v1",
        "voice_profiles": [
            {
                "character_id": "CHAR-A",
                "voice_id": "VOICE-001",
                "production_route": "index_tts",
                "identity_requirement": "strict",
                "status": "VOICE_FROZEN",
                "provider": "IndexTTS",
                "model_version": "v2.5",
                "reference_audio_id": "VOICE-SAMPLE-A",
            },
            {
                "character_id": "CHAR-B",
                "voice_id": "VOICE-002",
                "production_route": "h3_native",
                "identity_requirement": "flexible",
                "status": "VOICE_CANDIDATE",
            },
        ],
        "dialogue_events": [
            {
                "line_id": "LINE-001",
                "character_id": "CHAR-A",
                "production_route": "index_tts",
                "timing_policy": "measured_audio",
                "continuity_scope": "scene",
            },
            {
                "line_id": "LINE-002",
                "character_id": "CHAR-B",
                "production_route": "h3_native",
                "timing_policy": "performance_driven",
                "continuity_scope": "scene",
            },
        ],
        "capabilities": {
            "h3_voice_reference": {"status": "UNVERIFIED", "evidence": ""},
            "audio_lock": {"status": "UNVERIFIED", "evidence": ""},
        },
    }
    return plan


class AudioDecisionTests(unittest.TestCase):
    def test_missing_design_never_defaults_to_native(self):
        plan = base_plan()
        decision = audio_decision.resolve(plan)
        self.assertEqual(decision["state"], "NEEDS_AUDIO_DESIGN")
        self.assertIsNone(decision["strategy"])
        self.assertFalse(decision["explicit"])
        self.assertTrue(any("E_AUDIO_DESIGN_MISSING" in b for b in decision["blockers"]))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, "声音路线|audio_production_plan"):
                ap.drive_tracks(root, plan, {})

    def test_mixed_routes_are_resolved_per_character_and_event(self):
        plan = mixed_plan()
        decision = audio_decision.resolve(plan)
        self.assertEqual(decision["state"], "READY", decision["blockers"])
        self.assertEqual(decision["strategy"], "mixed")
        self.assertEqual(decision["voice_routes"]["CHAR-A"]["production_route"], "index_tts")
        self.assertEqual(decision["voice_routes"]["CHAR-B"]["production_route"], "h3_native")
        self.assertEqual(decision["line_routes"]["LINE-001"]["timing_policy"], "measured_audio")
        self.assertEqual(decision["line_routes"]["LINE-002"]["timing_policy"], "performance_driven")
        self.assertTrue(decision["job_routes"]["JOB-01"]["mixed_within_job"])

    def test_provider_independent_routes_preserve_native_and_legacy_locks(self):
        plan = mixed_plan()
        legacy = list(audio_batch.requests(plan, voice_backend="qwen"))
        self.assertEqual(legacy[0]["backend"], "index")
        for rows in plan["audio_production_plan"].values():
            if isinstance(rows, list):
                for row in rows:
                    if row["production_route"] == "index_tts":
                        row["production_route"] = "audio.voice_generation"
        plan["scenes"][0]["audio_direction"] = {"non_diegetic_score": {"production_prompt": "strings"}}
        plan["audio_production_plan"]["music_events"] = [
            {"layer": "score", "production_route": "audio.music_generation"}]
        decision = audio_decision.resolve(plan)
        self.assertEqual(decision["state"], "READY", decision["blockers"])
        rows = list(audio_batch.requests(plan, voice_backend="qwen"))
        self.assertEqual([r["backend"] for r in rows if r["kind"] == "dialogue"], ["qwen"])
        self.assertEqual([r["backend"] for r in rows if r["kind"] == "music"], ["ace"])

    def test_strict_native_requires_evidence(self):
        plan = mixed_plan()
        plan["audio_production_plan"]["voice_profiles"][1]["identity_requirement"] = "strict"
        decision = audio_decision.resolve(plan)
        self.assertEqual(decision["state"], "BLOCKED")
        self.assertTrue(any("E_AUDIO_STRICT_NATIVE_UNPROVEN" in b for b in decision["blockers"]))

    def test_voice_reference_stays_unverified_until_evidence(self):
        plan = mixed_plan()
        plan["audio_production_plan"]["voice_profiles"][1].update(
            production_route="h3_voice_reference", reference_audio_id="VOICE-SAMPLE-B"
        )
        plan["audio_production_plan"]["dialogue_events"][1].update(
            production_route="h3_voice_reference", timing_policy="performance_driven"
        )
        decision = audio_decision.resolve(plan)
        self.assertEqual(decision["state"], "BLOCKED")
        self.assertTrue(any("E_AUDIO_CAPABILITY_UNVERIFIED" in b for b in decision["blockers"]))

    def test_cross_job_line_cannot_use_job_scope(self):
        plan = mixed_plan()
        plan["scenes"][0]["jobs"] = [
            {"job_id": "JOB-01", "scene_time_range": [0, 2], "duration_seconds": 2},
            {"job_id": "JOB-02", "scene_time_range": [2, 5], "duration_seconds": 3},
        ]
        plan["audio_production_plan"]["dialogue_events"][0]["continuity_scope"] = "job"
        decision = audio_decision.resolve(plan)
        self.assertEqual(decision["state"], "BLOCKED")
        self.assertTrue(any("E_AUDIO_CONTINUITY_JOB_SPLIT" in b for b in decision["blockers"]))

    def test_silent_mode_is_explicit(self):
        plan = {"dialogue_lines": [], "scenes": [], "audio_production_plan": {"mode": "none"}}
        decision = audio_decision.resolve(plan)
        self.assertEqual(decision["state"], "READY")
        self.assertEqual(decision["strategy"], "none")

    def test_non_dialogue_layers_follow_declared_route(self):
        plan = mixed_plan()
        plan["scenes"][0]["scene_timeline"]["sound_events"] = [
            {"event_id": "SND-01", "start": 0, "end": 1, "production_prompt": "rain"},
            {"event_id": "SND-02", "start": 1, "end": 2, "production_prompt": "door slam"},
            {"event_id": "SND-03", "start": 2, "end": 3, "production_prompt": "phone buzz"},
        ]
        plan["audio_production_plan"]["sound_events"] = [
            {"event_id": "SND-01", "production_route": "h3_native"},
            {"event_id": "SND-02", "production_route": "moss_sfx"},
        ]
        self.assertEqual(audio_decision.resolve(plan)["state"], "READY")
        rows = list(audio_batch.requests(plan))
        sounds = [row for row in rows if row["kind"] == "sfx"]
        self.assertEqual([row["event"] for row in sounds], ["SND-02", "SND-03"])
        by_event = {row["event"]: row for row in sounds}
        self.assertEqual(by_event["SND-02"]["backend"], "moss")
        self.assertEqual(by_event["SND-02"]["route"], "moss_sfx")
        self.assertIn("未声明非对白事件路线", by_event["SND-03"].get("error", ""))
        self.assertNotIn("SND-01", by_event)

    def test_music_layer_route_chooses_ace_and_rejects_layer_mismatch(self):
        plan = mixed_plan()
        plan["scenes"][0]["audio_direction"] = {
            "non_diegetic_score": {"production_prompt": "low tension bed"},
        }
        plan["scenes"][0]["scene_timeline"]["sound_events"] = [
            {"event_id": "SND-01", "start": 0, "end": 1, "production_prompt": "thunder"}
        ]
        plan["audio_production_plan"]["music_events"] = [
            {"layer": "score", "production_route": "ace_music"}
        ]
        plan["audio_production_plan"]["sound_events"] = [
            {"event_id": "SND-01", "production_route": "ace_music"}
        ]
        rows = list(audio_batch.requests(plan))
        music = [row for row in rows if row["kind"] == "music"]
        self.assertEqual(len(music), 1)
        self.assertEqual((music[0]["backend"], music[0]["route"]), ("ace", "ace_music"))
        sfx = [row for row in rows if row["kind"] == "sfx"]
        self.assertIn("ace_music 路线只能用于音乐事件", sfx[0].get("error", ""))

    def test_missing_layer_route_is_blocked_at_decision_layer(self):
        plan = mixed_plan()
        plan["audio_production_plan"]["sound_events"] = [{"event_id": "SND-01"}]
        decision = audio_decision.resolve(plan)
        self.assertEqual(decision["state"], "BLOCKED")
        self.assertTrue(any("E_AUDIO_LAYER_ROUTE_MISSING" in b for b in decision["blockers"]))

    def test_index_tts_requires_real_sample_not_only_preset_name(self):
        plan = mixed_plan()
        plan["voice_profiles"][0]["reference_audio_id"] = None
        plan["audio_production_plan"]["voice_profiles"][0].pop("reference_audio_id")
        plan["audio_production_plan"]["voice_profiles"][0]["preset_voice_id"] = "preset-feminine"
        decision = audio_decision.resolve(plan)
        self.assertEqual(decision["state"], "BLOCKED")
        self.assertTrue(any("E_AUDIO_VOICE_SAMPLE_MISSING" in b for b in decision["blockers"]))

    def test_voice_uses_route_reference_fallback_and_delivery_prompt(self):
        from unittest.mock import patch
        plan = mixed_plan()
        plan["voice_profiles"][0]["reference_audio_id"] = None
        plan["dialogue_lines"][0]["delivery"] = {
            "emotion": "压抑愤怒",
            "intensity": "high",
            "pace": "slow",
            "breath": "controlled",
            "volume": "low",
            "articulation": "咬字清楚",
        }
        with patch.object(
            ap,
            "audio_file",
            return_value=(
                Path("voice.wav"),
                {"source": {"character_id": "CHAR-A"}},
            ),
        ) as mocked:
            profile, path, row = ap.voice(Path("."), plan, plan["dialogue_lines"][0])
        self.assertEqual(path, Path("voice.wav"))
        self.assertEqual(mocked.call_args.args[1], "VOICE-SAMPLE-A")
        self.assertEqual(profile["voice_id"], "VOICE-001")
        prompt = ap.delivery_prompt(plan["dialogue_lines"][0])
        self.assertIn("压抑愤怒", prompt)
        self.assertIn("偏慢", prompt)
        self.assertIn("轻声", prompt)
        self.assertIn("咬字清楚", prompt)

    def test_native_line_timing_does_not_require_external_recording(self):
        plan = base_plan()
        plan["dialogue_lines"] = plan["dialogue_lines"][:1]
        plan["scenes"][0]["scene_timeline"]["dialogue_events"] = plan["scenes"][0]["scene_timeline"]["dialogue_events"][:1]
        plan["audio_production_plan"] = {
            "voice_profiles": [
                {
                    "character_id": "CHAR-A",
                    "voice_id": "VOICE-001",
                    "production_route": "h3_native",
                    "identity_requirement": "flexible",
                }
            ],
            "dialogue_events": [
                {
                    "line_id": "LINE-001",
                    "character_id": "CHAR-A",
                    "production_route": "h3_native",
                    "timing_policy": "performance_driven",
                    "continuity_scope": "scene",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            timing = ap.timing(Path(tmp), plan)
        self.assertEqual(timing["lines"][0]["status"], "NATIVE")
        self.assertFalse(timing["lines"][0]["needs_measured_audio"])
        self.assertFalse(timing["needs_revision"])

    def test_d1_three_scripts_resolve_to_explicit_mixed_routes(self):
        # 30s solo: fixed-voice dialogue + native breathing/nonverbal.
        plan = base_plan()
        plan["dialogue_lines"] = plan["dialogue_lines"][:1]
        plan["scenes"][0]["scene_timeline"]["dialogue_events"] = plan["scenes"][0]["scene_timeline"]["dialogue_events"][:1]
        plan["audio_production_plan"] = {
            "voice_profiles": [
                {"character_id": "CHAR-A", "voice_id": "VOICE-001", "production_route": "index_tts", "identity_requirement": "strict", "status": "VOICE_FROZEN"}
            ],
            "dialogue_events": [
                {"line_id": "LINE-001", "character_id": "CHAR-A", "production_route": "index_tts", "timing_policy": "measured_audio", "continuity_scope": "whole_work"}
            ],
            "sound_events": [{"event_id": "SND-01", "production_route": "h3_native"}],
        }
        decision = audio_decision.resolve(plan)
        self.assertEqual(decision["state"], "READY", decision["blockers"])
        self.assertEqual(decision["voice_routes"]["CHAR-A"]["production_route"], "index_tts")

        # Office conflict: two strict TTS leads + one flexible native minor + native nonverbal.
        decision = audio_decision.resolve(mixed_plan())
        self.assertEqual(decision["state"], "READY", decision["blockers"])
        self.assertEqual(decision["strategy"], "mixed")

        # 2-minute emotional drama: strict profiles across jobs + external music bed.
        plan = mixed_plan()
        plan["audio_production_plan"]["voice_profiles"][1].update(
            production_route="index_tts",
            identity_requirement="strict",
            status="VOICE_FROZEN",
            reference_audio_id="VOICE-SAMPLE-B",
        )
        plan["audio_production_plan"]["dialogue_events"][1].update(
            production_route="index_tts", timing_policy="measured_audio", continuity_scope="whole_work"
        )
        plan["audio_production_plan"]["music_events"] = [{"layer": "score", "production_route": "ace_music"}]
        decision = audio_decision.resolve(plan)
        self.assertEqual(decision["state"], "READY", decision["blockers"])
        self.assertEqual(decision["line_routes"]["LINE-002"]["continuity_scope"], "whole_work")


class DialogueRelationTests(unittest.TestCase):
    def test_valid_relations_and_ledger(self):
        plan = base_plan()
        self.assertEqual(drama_timeline.dialogue_relation_errors(plan), [])
        ledger = drama_timeline.scene_dialogue_ledger(plan)
        row = ledger["SC01"][0]
        self.assertEqual(row["speaker"], "CHAR-A")
        self.assertEqual(row["addressee"], "CHAR-B")
        self.assertEqual(row["listeners"], ["CHAR-C"])
        self.assertEqual(row["gaze_target"], "CHAR-B")
        self.assertIn("CHAR-B", row["blocking"])

    def test_unknown_addressee_and_listener(self):
        plan = base_plan()
        plan["dialogue_lines"][0]["addressee_character_id"] = "CHAR-X"
        plan["dialogue_lines"][0]["listener_character_ids"] = ["CHAR-Y"]
        messages = [e["message"] for e in drama_timeline.dialogue_relation_errors(plan)]
        self.assertTrue(any("unknown addressee" in m for m in messages))
        self.assertTrue(any("unknown listener" in m for m in messages))

    def test_voiceover_cannot_have_in_world_addressee_or_listeners(self):
        plan = base_plan()
        line = plan["dialogue_lines"][0]
        line["vocal_mode"] = "voiceover"
        line["listener_character_ids"] = ["CHAR-C"]
        messages = [e["message"] for e in drama_timeline.dialogue_relation_errors(plan)]
        self.assertTrue(any("in-world addressee" in m for m in messages))
        self.assertTrue(any("in-frame gaze" in m for m in messages))
        self.assertTrue(any("in-world listeners" in m for m in messages))

    def test_gaze_difference_requires_director_reason(self):
        plan = base_plan()
        plan["dialogue_lines"][0]["gaze_target_character_id"] = "CHAR-C"
        errors = drama_timeline.dialogue_relation_errors(plan)
        self.assertTrue(any("gaze_exception_reason" in e["message"] for e in errors))
        plan["dialogue_lines"][0]["gaze_exception_reason"] = "故意避开老板，看向旁听者"
        self.assertEqual(drama_timeline.dialogue_relation_errors(plan), [])


if __name__ == "__main__":
    unittest.main()