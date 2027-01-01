import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import audio_production as ap
import gen_build_config as gen
import capability_decision as cd


sys.path.insert(0, str(Path(__file__).resolve().parent))
from audio_test_support import AudioBase


class AudioVoiceMusicTests(AudioBase):
    def test_extract(self):
        args = argparse.Namespace(file=self.root / "voice.wav", start=0.25, end=0.75)
        clip = ap.extract(self.root, args)
        self.assertEqual(clip["status"], "UNREVIEWED")
        self.assertEqual(ap.samples(Path(clip["output"])), 24000)
        self.assertEqual(ap.extract(self.root, args), clip)
        args.end = 2
        with self.assertRaises(ValueError):
            ap.extract(self.root, args)
        self.assertEqual(len(list((self.root / "audio/auditions").iterdir())), 1)

    def test_ace_lyrics(self):
        from unittest.mock import patch

        paths = self.fake_paths()
        words = self.root / "中文.txt"
        words.write_text("[Chorus]\n向光而行", encoding="utf-8-sig")
        args = argparse.Namespace(
            backend="ace", prompt="Dance pop", seconds=30, seed=3, lyrics_file=words
        )
        with patch.object(ap, "locations", return_value=paths):
            song = ap.prepare(self.root, args)
            with (
                patch.object(
                    ap, "publish", side_effect=lambda job, fn: fn("test.flac")
                ),
                patch.object(subprocess, "run") as run,
            ):
                ap.launch([song], None)
                self.assertIn("--lyrics-file", run.call_args.args[0])
                self.assertEqual(
                    run.call_args.kwargs["input"].decode(), "[Chorus]\n向光而行"
                )
            words.write_text("[Chorus]", encoding="utf8")
            with self.assertRaises(ValueError):
                ap.prepare(self.root, args)
            args.lyrics_file = None
            self.assertNotEqual(song["key"], ap.prepare(self.root, args)["key"])
            args.lyrics = "x" * 4096
            with self.assertRaises(ValueError):
                ap.prepare(self.root, args)

    def test_ace_service(self):
        import audio_batch as batch
        from unittest.mock import patch

        job = dict(backend="ace", base=str(self.root))
        with (
            patch.dict("os.environ", {"ACEMUSIC_HOST": ""}),
            patch.object(
                subprocess,
                "check_output",
                side_effect=[
                    b'{"running":true}',
                    b'{"running":false}',
                    b'{"running":true,"busy":false}',
                ],
            ),
            patch.object(subprocess, "run") as run,
        ):
            with batch.ace_session(job):
                pass
            run.assert_not_called()
            with batch.ace_session(job):
                pass
            self.assertEqual(run.call_args.args[0][1:3], ["service", "stop"])

    def test_music_handoff(self):
        self.make_sound("music", [4000] * 4)
        args = argparse.Namespace(id="music", target="game")
        result = ap.music_source(self.root, args)
        self.assertEqual(ap.samples(self.root / result["bgm_file"]), 192000)
        args.target = "drama"
        self.assertEqual(
            ap.music_source(self.root, args)["non_diegetic_score"]["audio_asset_id"],
            "music",
        )

    def test_voice_candidates_resolve_models_without_launch_or_dialogue_binding(self):
        from unittest.mock import patch
        paths = self.fake_paths()
        (paths["qwen_custom"] / "config.json").write_text(
            '{"talker_config":{"spk_id":{"serena":1}}}', encoding="utf8")
        args = argparse.Namespace(capability="audio.voice_generation", backend=None, line=None,
                                  prompt="轻声", sample_text="测试", character="A", language="zh",
                                  require_feature=["voice_design"], execute=False)
        with patch.object(ap, "locations", return_value=paths), patch.object(ap, "launch") as launch:
            self.assertTrue(ap.render(self.root, args)["model_id"].endswith("VoiceDesign"))
            self.assertEqual(ap.prepare(self.root, args)["request"]["instruct"], "轻声")
            args.prompt = None
            with self.assertRaises(ValueError):
                ap.prepare(self.root, args)
            args.require_feature, args.speaker = [], "Serena"
            self.assertTrue(ap.render(self.root, args)["model_id"].endswith("CustomVoice"))
            self.assertEqual(ap.prepare(self.root, args)["request"]["speaker"], "serena")
            args.line = "L"
            with self.assertRaises(ValueError):
                ap.prepare(self.root, args)
            args.line, args.speaker = None, "unknown"
            with self.assertRaises(ValueError):
                ap.prepare(self.root, args)
            launch.assert_not_called()

    def test_audio_contract_resolves_before_local_execution(self):
        from unittest.mock import patch
        paths = self.fake_paths()
        args = argparse.Namespace(capability="audio.voice_generation", backend="qwen",
                                  line="L", prompt=None, execute=False)
        with patch.object(ap, "locations", return_value=paths), patch.object(ap, "launch") as launch:
            preview = ap.render(self.root, args)
            self.assertEqual(preview["status"], "NOT_RUN")
            self.assertEqual(preview["model_id"], "Qwen3-TTS-12Hz-1.7B-Base")
            job = ap.prepare(self.root, args)
            self.assertEqual(job["request"]["language"], "Chinese")
            self.assertNotIn("emo_text", job["request"])
            self.assertTrue(job["request"]["x_vector_only_mode"])
            args.require_feature = ["voice_design"]
            with self.assertRaises(ValueError):
                ap.prepare(self.root, args)
            args.require_feature = []
            args.capability = "audio.music_generation"
            with self.assertRaises(ValueError):
                ap.prepare(self.root, args)
            args.backend = None
            args.line, args.prompt, args.seconds, args.seed = None, "local preview", 5, 0
            self.assertEqual(ap.render(self.root, args)["backend"], "ace")
            args.capability = "audio.sfx_generation"
            self.assertEqual(ap.render(self.root, args)["backend"], "moss")
            launch.assert_not_called()

    def test_non_drama_voices_use_existing_provider_requests_without_drama_plan(self):
        from unittest.mock import patch
        self.planpath.unlink()
        event = dict(event_id="E1", start=.1, end=1.5, kind="dialogue", source="off_screen",
                     production="post", lip_sync=False, character_id="C", voice_profile_id="V",
                     reference_audio_id="voice", text="一起来", language="zh")
        for route, master, doc in (
                ("dance", "task/reference-map.json",
                 {"references": [], "assets": [],
                  "creative_direction": {"performance_events": [event]}}),
                ("motion_transfer", "master/transfer-plan.json",
                 {"director_intent": {"performance_events": [event]}})):
            (self.root / "task/build-config.json").write_text(json.dumps({"mode": route}))
            path = self.root / master
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(doc))
            with patch.object(ap, "locations", return_value=self.fake_paths()), patch.object(ap, "launch") as launch:
                for backend in ("index", "qwen"):
                    request = ap.prepare(self.root, argparse.Namespace(
                        backend=backend, line="E1", prompt=None, seed=42, execute=False))
                    self.assertEqual(request["request"]["text"], event["text"])
                    self.assertEqual(request["inputs"]["line_id"], "E1")
                    self.assertEqual(request["inputs"]["voice_id"], "V")
                launch.assert_not_called()

    def test_qwen_sampling_controls_enter_request_and_fingerprint(self):
        from unittest.mock import patch
        paths = self.fake_paths()
        args = argparse.Namespace(capability="audio.voice_generation", backend="qwen",
                                  line="L", prompt=None, execute=False, seed=42,
                                  temperature=0.7)
        with patch.object(ap, "locations", return_value=paths), patch.object(ap, "launch") as launch:
            job = ap.prepare(self.root, args)
            self.assertEqual(job["request"]["seed"], 42)
            self.assertEqual(job["request"]["temperature"], 0.7)
            args.seed = 43
            self.assertNotEqual(job["key"], ap.prepare(self.root, args)["key"])
            args.seed, args.temperature = 42, 3.0
            with self.assertRaises(ValueError):
                ap.prepare(self.root, args)
            args.temperature, args.backend, args.capability = 0.7, "ace", "audio.music_generation"
            args.line, args.prompt, args.seconds = None, "local preview", 5
            with self.assertRaises(ValueError):
                ap.prepare(self.root, args)
            launch.assert_not_called()

    def test_preview(self):
        from unittest.mock import patch

        paths = self.fake_paths()
        with patch.object(ap, "locations", return_value=paths):
            for backend in ("index", "moss", "ace"):
                result = ap.render(
                    self.root,
                    argparse.Namespace(
                        backend=backend,
                        line="L",
                        prompt="test",
                        seconds=3,
                        seed=0,
                        execute=False,
                    ),
                )
                self.assertEqual(result["status"], "NOT_RUN")
                self.assertFalse(Path(result["output"]).exists())

    def test_candidate_changed_before_registration(self):
        folder = self.root / "audio/candidates" / ("a" * 64)
        folder.mkdir(parents=True)
        path = folder / "original.wav"
        shutil.copyfile(self.root / "line.wav", path)
        _, sample = ap.audio_file(self.root, "voice", "voice_sample")
        line = self.plan["dialogue_lines"][0]
        receipt = dict(
            key=folder.name,
            backend="index",
            inputs=ap.dialogue_inputs(line, sample),
            sha256=ap.assets._sha256_file(path),
        )
        (folder / "result.json").write_text(json.dumps(receipt))
        line["text"] = "新台词"
        self.planpath.write_text(json.dumps(self.plan))
        with self.assertRaisesRegex(ValueError, "候选对白"):
            ap.register(
                self.root,
                argparse.Namespace(
                    file=path,
                    kind="dialogue",
                    id="updated",
                    line="L",
                    approval="fixture",
                    sha256=receipt["sha256"],
                ),
            )

    def test_native_and_audition(self):
        self.plan.pop("audio_strategy")
        self.plan["voice_profiles"][0].update(
            character_id="other", reference_audio_id=None
        )
        self.plan["dialogue_lines"][0]["character_id"] = "other"
        self.plan["dialogue_lines"].append(
            dict(self.plan["dialogue_lines"][0], line_id="L2")
        )
        data = ap.direct(self.root, self.plan)
        self.assertIsNone(data["strategy"])
        self.assertEqual(data["audio_plan"]["state"], "NEEDS_AUDIO_DESIGN")
        self.assertFalse(data["explicit"])
        self.plan["audio_strategy"] = "native_av"
        data = ap.direct(self.root, self.plan)
        self.assertEqual(data["strategy"], "native_av")
        self.assertEqual(len(data["voices"]), 1)
        self.assertEqual(data["voices"][0]["action"], "PLAN_H3_AUDITION")
        self.assertEqual(ap.direct(self.root, {})["voices"], [])
        self.assertEqual(ap.index_language("Chinese"), "zh")
        self.assertEqual(ap.index_language("en-US"), "en")

    def test_music_ducking_and_timing(self):
        self.make_sound("music", [6000] * 8)
        scene = self.plan["scenes"][0]
        score = {"audio_asset_id": "music"}
        scene["audio_direction"] = {"non_diegetic_score": score}
        first, doc = ap.compose(self.root, self.plan, True)
        self.assertTrue(doc["ducking_active"])
        score["duck_under_dialogue"] = False
        second, raw = ap.compose(self.root, self.plan, True)
        self.assertFalse(raw["ducking_active"])
        self.assertNotEqual(first, second)
        self.planpath.write_text(json.dumps(self.plan))
        self.cfg["scenes"]["overrides"] = {
            "A": {"audio_file": doc["tracks"]["A"]["file"]}
        }
        items, _, _ = gen.collect_segments(self.root, self.cfg)
        self.assertEqual(items[0]["audio_file"], raw["tracks"]["A"]["file"])
        (first / "A.drive.wav").write_bytes(b"tampered")
        with self.assertRaisesRegex(gen.GenError, "冲突"):
            gen.collect_segments(self.root, self.cfg)
        self.assertEqual(
            (first / "dialogue.wav").read_bytes(),
            (second / "dialogue.wav").read_bytes(),
        )
        a = self.pcm_left(first / "master.wav")
        b = self.pcm_left(second / "master.wav")
        self.assertEqual(a[0], 6000)
        self.assertEqual(a[3 * 48000], b[3 * 48000])
        self.assertLess(a[4 * 48000], b[4 * 48000] - 500)
        self.assertAlmostEqual(a[7 * 48000], 6000, delta=2)
        dialogue = self.pcm_left(first / "dialogue.wav")
        self.assertEqual(next(i for i, x in enumerate(dialogue) if x), 168000)
        self.assertEqual(next(i for i, x in enumerate(b) if x != 6000), 48000)

    def test_peak_protection(self):
        self.make_sound("music", [30000] * 8)
        self.plan["scenes"][0]["audio_direction"] = {
            "diegetic_music": [{"audio_asset_id": "music", "gain_db": 6}]
        }
        folder, doc = ap.compose(self.root, self.plan, True)
        self.assertFalse(doc["ducking_active"])
        peak = max(map(abs, self.pcm_left(folder / "master.wav")))
        self.assertLessEqual(peak, round(32768 * 0.89) + 1)
        self.assertGreater(peak, 28000)
        self.assertEqual(doc["pcm16_peaks"]["master"], peak)

    def test_short_bed_and_fades(self):
        self.make_sound("ambience", [7000])
        bed = dict(audio_asset_id="ambience", continuity="fade_in")
        self.plan["scenes"][0]["audio_direction"] = dict(ambience_beds=[bed])
        folder, doc = ap.compose(self.root, self.plan, True)
        self.assertEqual(doc["warnings"][0]["short_samples"], 7 * 48000)
        pcm = self.pcm_left(folder / "master.wav")
        self.assertEqual(pcm[0], 0)
        self.assertEqual(pcm[24000], 7000)
        bed.update(fade_in_seconds=5, fade_out_seconds=5)
        with self.assertRaisesRegex(ValueError, "淡入淡出"):
            ap.schedule(self.root, self.plan)

    def test_real_drama_discovery(self):
        plan = json.loads(
            (ROOT / "tests/fixtures/drama-plan.legacy.json").read_bytes()
        )
        plan["audio_strategy"] = "dialogue_drive"
        for i, line in enumerate(plan["dialogue_lines"]):
            vid = line["voice_profile_id"]
            profile = next(v for v in plan["voice_profiles"] if v["voice_id"] == vid)
            profile["reference_audio_id"] = "voice" + str(i)
            line["audio_asset_id"] = "line" + str(i)
        self.planpath.write_text(json.dumps(plan), encoding="utf8")
        for i, line in enumerate(plan["dialogue_lines"]):
            for j, (aid, kind) in enumerate(
                [("voice", "voice_sample"), ("line", "dialogue")]
            ):
                path = self.root / f"{aid}{i}.wav"
                with wave.open(str(path), "wb") as f:
                    f.setparams((1, 2, 48000, 0, "NONE", ""))
                    f.writeframes((2000 + i * 2 + j).to_bytes(2, "little") * 48000)
                ap.register(
                    self.root,
                    argparse.Namespace(
                        file=path,
                        kind=kind,
                        id=aid + str(i),
                        line=line["line_id"],
                        character=line["character_id"],
                        sha256=ap.assets._sha256_file(path),
                        approval="synthetic fixture",
                    ),
                )
        (self.root / "prompts/job03.md").write_text("## H3 BODY\ntest")
        folder, doc = ap.compose(self.root, plan, True)
        jobs = cd.discover(self.root)["jobs"]
        self.assertEqual(set(doc["tracks"]), {"S01", "S03"})
        self.assertNotIn("dialogue_drive", jobs["S02"])
        self.assertEqual(jobs["S02"]["audio_strategy"], "dialogue_drive")
        self.cfg["scenes"]["overrides"] = {"S02": {"audio_file": "old.wav"}}
        with self.assertRaisesRegex(gen.GenError, "S02"):
            gen.collect_segments(self.root, self.cfg)
        self.assertEqual(jobs["S01"]["dialogue_drive"], doc["tracks"]["S01"])
        self.assertFalse(
            [e for e in jobs["S01"]["model_binding_errors"] if "dialogue_drive" in e]
        )
        import jsonschema

        direction = plan["scenes"][0].setdefault("audio_direction", {})
        direction.setdefault("non_diegetic_score", {}).update(
            duck_under_dialogue=False, fade_in_seconds=0.1, continue_from_previous=False
        )

        jsonschema.validate(
            plan, json.loads((ROOT / "schemas/drama-plan-v2.schema.json").read_bytes())
        )


if __name__ == "__main__":
    unittest.main()
