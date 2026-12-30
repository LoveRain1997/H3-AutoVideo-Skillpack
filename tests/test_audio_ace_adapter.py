import argparse
import json
import os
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



class _AceFixture(unittest.TestCase):
    RUN_HELP = """Make a song and save its audio

Options:
      --json
      --lyrics <lyrics>
      --lyrics-file <lyrics-file>
      --score-output <score-output>
      --score-format <fmt>
      --plan <file>
      --abc
      --score <score>
      --cover <cover>
      --whole-song
      --plan-caption <plan-caption>
      --plan-caption-file <file>
      --plan-caption-prompt
"""
    PLAN_HELP = "Write only the plan\n\nFields: bpm, caption, duration, keyscale, language, timesignature. Lines starting with # are ignored.\n"
    RETAKE_HELP = "Keep a prefix and regenerate the rest\n\nOptions:\n      --at <at>\n      --seed <seed>\n"
    SCORE_HELP = "Read, transcribe or export a song's score\n\nOptions:\n      --json\n      --format <format>\n      -o <output>\n"
    VERSION = "acemusic 0.3.2 (ACE Music V1 Flash)"
    MOTIF = (
        "X:1\nT:Original Character Motif\nM:4/4\nL:1/8\nQ:1/4=104\nK:Em\n"
        "E2 G2 A2 B2 | A2 G2 E4 |\nG2 A2 B2 d2 | B2 A2 E4 |\n"
    )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="ace-plan-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        # Keep discovery hermetic: host XDG config/data must not point fixtures at a real install.
        from unittest.mock import patch
        env = patch.dict(os.environ, {
            "XDG_CONFIG_HOME": str(self.root / "xdg-config"),
            "XDG_DATA_HOME": str(self.root / "xdg-data"),
        })
        env.start()
        self.addCleanup(env.stop)
        self.paths = {}
        for key, (_, files) in ap.LAYOUT.items():
            base = self.root / key
            self.paths[key] = base
            for rel in files:
                path = base / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
        (self.paths["ace"] / "bin/acemusic.exe").write_bytes(b"exe")

    def discover_patch(self, run_help=None, plan_help=None, retake_help=None, score_help=None):
        from unittest.mock import patch

        table = {
            "--version": self.VERSION,
            "run": self.RUN_HELP if run_help is None else run_help,
            "plan": self.PLAN_HELP if plan_help is None else plan_help,
            "retake": self.RETAKE_HELP if retake_help is None else retake_help,
            "score": self.SCORE_HELP if score_help is None else score_help,
        }

        def fake_run(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 0, table.get(cmd[1], ""), "")

        return patch("ace_adapter.subprocess.run", side_effect=fake_run)

    def write_asset(self, relative, data):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            path.write_text(data, encoding="utf-8", newline="\n")
        else:
            path.write_bytes(data)
        return path

    def ace_args(self, **overrides):
        values = dict(
            backend="ace", prompt="Mandopop ballad", seconds=30, seed=7,
            lyrics="[Verse]\n你好", execute=False,
        )
        values.update(overrides)
        return argparse.Namespace(**values)

    def write_control(self, music_control):
        path = self.root / "music-plan.json"
        path.write_text(
            json.dumps({"director_intent": {}, "music_control": music_control}, ensure_ascii=False),
            encoding="utf-8",
        )
        return path


class AcePlanControl(_AceFixture):
    def test_map_control_to_plan_fields(self):
        import ace_adapter

        mapped = ace_adapter.map_control({
            "tempo": {"target_bpm": 104, "priority": "required"},
            "tonality": {"target": "E-flat major", "priority": "preferred"},
            "meter": {"target": "4/4", "priority": "preferred"},
        })
        self.assertEqual(
            mapped["fields"], {"bpm": 104, "keyscale": "E♭ major", "timesignature": "4"}
        )
        self.assertEqual(
            mapped["priorities"],
            {"bpm": "required", "keyscale": "preferred", "timesignature": "preferred"},
        )
        self.assertEqual(mapped["unspecified"], ["language"])
        self.assertEqual(
            mapped["intent"]["tempo"], {"target_bpm": 104, "priority": "required"}
        )
        lines = ace_adapter.plan_text(mapped).splitlines()
        self.assertIn("bpm: 104", lines)
        self.assertIn("keyscale: E♭ major", lines)
        self.assertIn("timesignature: 4", lines)
        self.assertFalse(any(line.startswith("language:") for line in lines))
        # Only specified fields are sent: no default bpm/key/meter is invented.
        only = ace_adapter.map_control({"tempo": {"target_bpm": 96}})
        self.assertEqual(only["fields"], {"bpm": 96})
        self.assertEqual(only["priorities"], {"bpm": "preferred"})
        self.assertEqual(only["unspecified"], ["keyscale", "timesignature", "language"])
        body = [l for l in ace_adapter.plan_text(only).splitlines() if not l.startswith("#")]
        self.assertEqual(body, ["bpm: 96"])
        self.assertEqual(ace_adapter.normalize_tonality("f# minor"), "F♯ minor")
        self.assertEqual(ace_adapter.normalize_tonality("Bb maj"), "B♭ major")
        self.assertEqual(ace_adapter.normalize_meter("6/8"), "6")
        self.assertEqual(ace_adapter.map_control({"language": {"target": "ZH"}})["fields"], {"language": "zh"})

    def test_control_validation(self):
        import ace_adapter

        bad = [
            {},
            {"tempo": {"target_bpm": 0}},
            {"tempo": {"target_bpm": 301}},
            {"tempo": {"target_bpm": True}},
            {"tempo": {"target_bpm": "104"}},
            {"tempo": {"target_bpm": 100, "priority": "must"}},
            {"tempo": {"tempo": 100}},
            {"tempo": 100},
            {"tonality": {"target": "E"}},
            {"tonality": {"target": "H major"}},
            {"meter": {"target": "33/4"}},
            {"meter": {"target": "4/3"}},
            {"meter": {"target": "waltz"}},
            {"language": {"target": "chinese"}},
            {"mood": {"target": "calm"}},
        ]
        for control in bad:
            with self.assertRaises(ValueError, msg=str(control)):
                ace_adapter.map_control(control)
        with self.assertRaises(ValueError):
            ace_adapter.control_from_document({"director_intent": {}}, "文件")

    def test_discover_installed_cli_controls(self):
        import ace_adapter

        with self.discover_patch():
            caps = ace_adapter.discover(self.paths["ace"])
        self.assertEqual(caps["version"], "0.3.2")
        for name in ("plan", "abc", "score", "cover", "retake", "score_output", "whole_song",
                     "plan_caption", "plan_caption_prompt"):
            self.assertTrue(caps["controls"][name]["supported"], name)
        self.assertEqual(
            caps["controls"]["plan"]["fields"],
            ["bpm", "caption", "duration", "keyscale", "language", "timesignature"],
        )
        self.assertEqual(caps["verification"]["plan_fields_enforced"], "UNVERIFIED")
        # Older CLI without --plan / Fields line: plan reported unsupported, not assumed.
        with self.discover_patch(run_help="Options:\n  --json\n  --lyrics <lyrics>\n", plan_help="Write only the plan\n"):
            old = ace_adapter.discover(self.paths["ace"])
        self.assertFalse(old["controls"]["plan"]["supported"])
        self.assertFalse(old["controls"]["abc"]["supported"])
        self.assertTrue(old["controls"]["retake"]["supported"])
        self.assertIn("evidence", old["controls"]["plan"])

    def test_render_preview_with_control_keeps_legacy_route(self):
        from unittest.mock import patch

        control_file = self.write_control({
            "tempo": {"target_bpm": 104, "priority": "required"},
            "tonality": {"target": "E-flat major"},
        })
        with patch.object(ap, "locations", return_value=self.paths), self.discover_patch():
            legacy = ap.render(self.root, self.ace_args(control_file=None))
            result = ap.render(self.root, self.ace_args(control_file=control_file))
        self.assertEqual(legacy["status"], "NOT_RUN")
        self.assertNotIn("ace_plan", legacy)
        self.assertEqual(legacy["music_request"], {"prompt": "Mandopop ballad", "lyrics": "[Verse]\n你好",
                                                   "seconds": 30, "seed": 7})
        self.assertEqual(legacy["music_request"], result["music_request"])
        self.assertEqual(result["ace_plan"]["fields"], {"bpm": 104, "keyscale": "E♭ major"})
        self.assertEqual(
            result["music_control"]["tempo"], {"target_bpm": 104, "priority": "required"}
        )
        self.assertIn("bpm: 104", result["plan_text"])
        self.assertNotEqual(legacy["key"], result["key"])
        with patch.object(ap, "locations", return_value=self.paths):
            with self.assertRaises(ValueError):
                ap.prepare(
                    self.root,
                    self.ace_args(backend="moss", prompt="rain", seconds=3, lyrics=None,
                                  control_file=control_file),
                )
        with patch.object(ap, "locations", return_value=self.paths), self.discover_patch(
            run_help="Options:\n  --json\n", plan_help="Write only the plan\n"
        ):
            with self.assertRaisesRegex(ValueError, "plan"):
                ap.prepare(self.root, self.ace_args(control_file=control_file))

    def test_plan_file_cache_identity_and_publish(self):
        from unittest.mock import patch

        control = {"tempo": {"target_bpm": 104, "priority": "required"}, "meter": {"target": "3/4"}}
        with patch.object(ap, "locations", return_value=self.paths), self.discover_patch():
            job = ap.prepare(self.root, self.ace_args(control=control))
        plan_file = Path(job["output"]).parent / "ace-plan.txt"

        def fake_generate(out):
            with open(Path(out).parent / "ace-plan.txt", "w", encoding="utf-8", newline="\n") as stream:
                stream.write(job["plan_text"])
            Path(out).write_bytes(b"fake-audio")

        with patch.object(ap, "probe", return_value=[{"codec_type": "audio", "duration": "30"}]):
            ap.publish(job, fake_generate)
        receipt = ap.cached(job)
        self.assertEqual(receipt["ace_plan_sha256"], ap._sha256_text(job["plan_text"]))
        self.assertEqual(receipt["status"], "UNREVIEWED")
        request = json.loads((plan_file.parent / "music-request.json").read_text(encoding="utf-8"))
        self.assertEqual(request["ace_plan"]["fields"], {"bpm": 104, "timesignature": "3"})
        self.assertEqual(request["music_control"]["meter"], {"target": "3/4", "priority": "preferred"})
        self.assertEqual(request["ace_plan"]["plan_sha256"], ap._sha256_text(job["plan_text"]))
        with patch.object(ap, "locations", return_value=self.paths), self.discover_patch():
            other = ap.prepare(self.root, self.ace_args(control={
                "tempo": {"target_bpm": 105, "priority": "required"}, "meter": {"target": "3/4"},
            }))
        self.assertNotEqual(job["key"], other["key"])
        # Tampered plan text invalidates cache reuse.
        with open(plan_file, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(job["plan_text"].replace("104", "96"))
        with self.assertRaises(ValueError):
            ap.cached(job)

    def test_launch_passes_plan_file_and_keeps_legacy_command(self):
        from unittest.mock import patch

        with patch.object(ap, "locations", return_value=self.paths), self.discover_patch():
            job = ap.prepare(self.root, self.ace_args(control={"tempo": {"target_bpm": 104}}))
            legacy = ap.prepare(self.root, self.ace_args(control=None))
        stage = self.root / "stage"
        stage.mkdir()
        out = stage / "original.flac"
        captured = {}

        def fake_publish(j, fn):
            fn(str(out))
            captured["cmd"] = run_mock.call_args.args[0]

        with patch.object(ap, "publish", side_effect=fake_publish), patch.object(subprocess, "run") as run_mock:
            ap.launch([job], None)
            self.assertIn("--plan", captured["cmd"])
            plan_arg = captured["cmd"][captured["cmd"].index("--plan") + 1]
            self.assertEqual(Path(plan_arg).read_text(encoding="utf-8"), job["plan_text"])
            self.assertEqual(captured["cmd"][-2:], ["--", "Mandopop ballad"])
            run_mock.reset_mock()
            ap.launch([legacy], None)
            self.assertNotIn("--plan", run_mock.call_args.args[0])

    def test_ace_capabilities_command(self):
        from unittest.mock import patch

        with patch.object(ap, "locations", return_value=self.paths), self.discover_patch(), patch("builtins.print") as printed:
            rc = ap.main(["ace-capabilities"])
        self.assertEqual(rc, 0)
        payload = json.loads(printed.call_args.args[0])
        self.assertEqual(payload["version"], "0.3.2")
        self.assertTrue(payload["controls"]["plan"]["supported"])

    def test_episode_music_control_passthrough(self):
        import audio_batch as batch

        plan = {"scenes": [{
            "scene_id": "SC", "jobs": [{"duration_seconds": 10}], "scene_timeline": {},
            "audio_direction": {"non_diegetic_score": {
                "production_prompt": "tense", "production_lyrics": None,
                "production_seed": 1, "start": 0, "end": 10,
                "music_control": {"tempo": {"target_bpm": 60}},
            }},
        }]}
        rows = list(batch.requests(plan))
        self.assertEqual(rows[0]["backend"], "ace")
        self.assertEqual(rows[0]["control"], {"tempo": {"target_bpm": 60}})


class AceScoreCoverAndRetake(_AceFixture):
    def caps(self, unsupported=()):
        names = ("plan", "abc", "score", "cover", "score_output", "whole_song",
                 "retake", "song_score")
        return {
            "version": "0.3.2",
            "controls": {
                name: {"supported": name not in unsupported, "evidence": "fixture"}
                for name in names
            },
        }

    def test_b01_abc_score_input_passing(self):
        import ace_adapter
        from unittest.mock import patch

        self.write_asset("assets/motif.abc", self.MOTIF)
        control = {
            "score": {"source": "assets/motif.abc", "purpose": "theme_motif"},
            "write_score": {},
            "score_output": {"format": "abc"},
        }
        mapped = ace_adapter.map_control(control, base_dir=self.root)
        self.assertEqual(mapped["fields"], {})
        self.assertEqual(mapped["capabilities_required"], ["score", "abc", "score_output"])
        self.assertEqual(
            mapped["score"]["metas"], {"keyscale": "E minor", "timesignature": "4", "bpm": 104}
        )
        self.assertEqual(mapped["score"]["file"], "score.abc")
        self.assertEqual(mapped["flags"], {"abc": True})
        self.assertEqual(
            mapped["intent"]["score"],
            {"source": "assets/motif.abc", "purpose": "theme_motif", "priority": "preferred"},
        )
        # Deterministic anchor checks only: K: header and one complete bar are required.
        with self.assertRaisesRegex(ValueError, "K:"):
            ace_adapter.validate_abc("X:1\nE2 G2 |\n")
        with self.assertRaisesRegex(ValueError, "小节"):
            ace_adapter.validate_abc("X:1\nK:Em\nE2 G2\n")
        bad = self.write_asset("assets/bad.abc", "X:1\nK:Em\nE2 G2\n")
        with self.assertRaises(ValueError):
            ace_adapter.map_control({"score": {"source": str(bad)}}, base_dir=self.root)

        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            job = ap.prepare(self.root, self.ace_args(control=control, seconds=20))
            legacy = ap.prepare(self.root, self.ace_args(control=None, seconds=20))
            preview = ap.render(
                self.root, self.ace_args(control=control, seconds=20, control_file=None)
            )
        self.assertEqual(job["request"]["ace_controls"]["score"]["sha256"], mapped["score"]["sha256"])
        self.assertTrue(job["request"]["ace_controls"]["flags"]["abc"])
        self.assertNotIn("bpm", job["request"].get("ace_plan", {}).get("fields", {}))
        self.assertNotEqual(job["key"], legacy["key"])
        self.assertNotIn("ace_controls", legacy["request"])
        self.assertEqual(preview["status"], "NOT_RUN")
        self.assertIn("score", preview["ace_controls"])

        stage = self.root / "stage-b01"
        stage.mkdir()
        captured = {}

        def fake_publish(j, fn):
            fn(str(stage / "original.flac"))
            captured["cmd"] = run_mock.call_args.args[0]

        with patch.object(ap, "publish", side_effect=fake_publish), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ) as _:
            with patch.object(subprocess, "run") as run_mock:
                ap.launch([job], None)
        cmd = captured["cmd"]
        self.assertIn("--score", cmd)
        self.assertEqual(
            Path(cmd[cmd.index("--score") + 1]).read_text(encoding="utf-8"), self.MOTIF
        )
        self.assertIn("--abc", cmd)
        self.assertIn("--score-format", cmd)
        self.assertEqual(cmd[cmd.index("--score-format") + 1], "abc")
        self.assertTrue(Path(cmd[cmd.index("--score-output") + 1]).name == "score-output.abc")
        self.assertNotIn("--plan", cmd)
        self.assertNotIn("--cover", cmd)
        self.assertNotIn("--whole-song", cmd)
        # Unsupported CLI score interface: refuses instead of degrading silently.
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps(unsupported=("score",))
        ):
            with self.assertRaisesRegex(ValueError, "不静默降级"):
                ap.prepare(self.root, self.ace_args(control=control, seconds=20))

    def test_b02_score_plan_conflict_limitations_and_required(self):
        import ace_adapter
        from unittest.mock import patch

        self.write_asset("assets/motif.abc", self.MOTIF)
        control = {
            "tempo": {"target_bpm": 100, "priority": "required"},
            "tonality": {"target": "E minor"},
            "meter": {"target": "6/8"},
            "score": {"source": "assets/motif.abc"},
        }
        mapped = ace_adapter.map_control(control, base_dir=self.root)
        self.assertEqual(
            mapped["fields"], {"bpm": 100, "keyscale": "E minor", "timesignature": "6"}
        )
        self.assertEqual(mapped["conflicts"]["overridden_by_music_control"], ["bpm", "timesignature"])
        self.assertEqual(mapped["conflicts"]["score_metas"]["bpm"], 104)
        self.assertTrue(any("meter_denominator" in item and "6/8" in item for item in mapped["limitations"]))
        self.assertTrue(any("required" in item and "UNVERIFIED" in item for item in mapped["warnings"]))
        plan = ace_adapter.plan_text(mapped).splitlines()
        self.assertIn("bpm: 100", plan)
        self.assertIn("keyscale: E minor", plan)
        self.assertIn("timesignature: 6", plan)
        self.assertFalse(any(line.startswith("caption:") for line in plan))
        # Same numerator, different denominator: same submitted field, different limitation text.
        three_four = ace_adapter.map_control({"meter": {"target": "3/4"}})
        three_eight = ace_adapter.map_control({"meter": {"target": "3/8"}})
        self.assertEqual(three_four["fields"]["timesignature"], "3")
        self.assertEqual(three_eight["fields"]["timesignature"], "3")
        self.assertEqual(three_four["limitations"], [])
        self.assertTrue(any("3/8" in item for item in three_eight["limitations"]))
        self.assertNotEqual(three_four["intent"]["meter"], three_eight["intent"]["meter"])
        # Key spellings: one accidental max, no enharmonic rewrite, no other modes.
        self.assertEqual(ace_adapter.normalize_tonality("Eb major"), "E♭ major")
        self.assertEqual(ace_adapter.normalize_tonality("D# minor"), "D♯ minor")
        self.assertEqual(ace_adapter.normalize_tonality("c minor"), "C minor")
        for bad in ("E dorian", "C## major", "F mixolydian", "H major"):
            with self.assertRaises(ValueError, msg=bad):
                ace_adapter.normalize_tonality(bad)

        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            job = ap.prepare(self.root, self.ace_args(control=control, seconds=20))
        request = job["request"]
        self.assertEqual(request["ace_plan"]["fields"]["bpm"], 100)
        self.assertEqual(request["ace_plan"]["conflicts"]["overridden_by_music_control"], ["bpm", "timesignature"])
        self.assertTrue(any("6/8" in item for item in request["ace_controls"]["limitations"]))
        self.assertTrue(any("required" in item for item in request["ace_controls"]["warnings"]))
        stage = self.root / "stage-b02"
        stage.mkdir()
        captured = {}

        def fake_publish(j, fn):
            fn(str(stage / "original.flac"))
            captured["cmd"] = run_mock.call_args.args[0]

        with patch.object(ap, "publish", side_effect=fake_publish), patch.object(subprocess, "run") as run_mock:
            ap.launch([job], None)
        cmd = captured["cmd"]
        self.assertIn("--plan", cmd)
        self.assertIn("--score", cmd)
        plan_arg = Path(cmd[cmd.index("--plan") + 1]).read_text(encoding="utf-8")
        self.assertIn("bpm: 100", plan_arg)
        self.assertIn("timesignature: 6", plan_arg)

    def test_b03_score_output_binding_and_song_score(self):
        import ace_adapter
        from unittest.mock import patch

        self.write_asset("assets/motif.abc", self.MOTIF)
        control = {"score_output": {"format": "musicxml"}}
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            job = ap.prepare(self.root, self.ace_args(control=control))
        folder = Path(job["output"]).parent

        def write_audio_only(out):
            Path(out).write_bytes(b"fake-audio")

        with patch.object(ap, "probe", return_value=[{"codec_type": "audio", "duration": "30"}]):
            with self.assertRaisesRegex(ValueError, "乐谱"):
                ap.publish(job, write_audio_only)

        def write_with_score(out):
            (Path(out).parent / "score-output.musicxml").write_bytes(b"<score/>")
            Path(out).write_bytes(b"fake-audio")

        with patch.object(ap, "probe", return_value=[{"codec_type": "audio", "duration": "30"}]):
            ap.publish(job, write_with_score)
        receipt = ap.cached(job)
        self.assertEqual(receipt["score_output"]["file"], "score-output.musicxml")
        self.assertEqual(
            receipt["score_output"]["sha256"],
            ap.assets._sha256_file(folder / "score-output.musicxml"),
        )
        (folder / "score-output.musicxml").write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            ap.cached(job)

        score_args = argparse.Namespace(song="5e23201bb4d641c59c3e10f3ff711ec9", format="abc", execute=False)
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            preview = ap.song_score(self.root, score_args)
        self.assertEqual(preview["status"], "NOT_RUN")
        self.assertEqual(preview["command"][1], "score")
        self.assertEqual(preview["command"][-1], "5e23201bb4d641c59c3e10f3ff711ec9")
        self.assertEqual(preview["source"], "ace_library")
        self.assertEqual(preview["verification"], "UNVERIFIED")
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps(unsupported=("song_score",))
        ):
            with self.assertRaisesRegex(ValueError, "score"):
                ap.song_score(self.root, score_args)

    def test_b04_cover_reference_audio_checks(self):
        import ace_adapter
        from unittest.mock import patch

        ref_bytes = b"fake-reference-audio"
        ref_path = self.write_asset("assets/reference.wav", ref_bytes)
        control = {
            "tempo": {"target_bpm": 103},
            "reference_audio": {
                "source": "assets/reference.wav",
                "preserve": ["melody"],
                "allow_changes": ["arrangement"],
            },
        }
        mapped = ace_adapter.map_control(control, base_dir=self.root)
        self.assertEqual(mapped["reference_audio"]["file"], "reference-audio.wav")
        self.assertEqual(mapped["reference_audio"]["sha256"], ap.assets._sha256_file(ref_path))
        self.assertEqual(mapped["flags"], {"cover": True})
        self.assertEqual(mapped["intent"]["reference_audio"]["preserve"], ["melody"])
        self.assertEqual(mapped["intent"]["reference_audio"]["allow_changes"], ["arrangement"])
        self.assertTrue(any("UNVERIFIED" in item for item in mapped["warnings"]))
        outside = Path(tempfile.mkdtemp(prefix="outside-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(outside, ignore_errors=True))
        (outside / "ref.wav").write_bytes(b"x")
        with self.assertRaisesRegex(ValueError, "越出工程目录"):
            ace_adapter.map_control({"reference_audio": {"source": str(outside / "ref.wav")}}, base_dir=self.root)
        with self.assertRaises(ValueError):
            ace_adapter.map_control({"reference_audio": {"source": "assets/missing.wav"}}, base_dir=self.root)

        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ), patch.object(ap, "probe", return_value=[{"codec_type": "audio", "duration": "12.0"}]):
            job = ap.prepare(self.root, self.ace_args(control=control, seconds=10))
            with self.assertRaisesRegex(ValueError, "超过参考音频"):
                ap.prepare(self.root, self.ace_args(control=control, seconds=13))
        meta = job["request"]["ace_controls"]["reference_audio"]
        self.assertEqual(meta["sha256"], mapped["reference_audio"]["sha256"])
        self.assertEqual(meta["duration_seconds"], 12.0)
        self.assertEqual(job["request"]["ace_controls"]["flags"], {"cover": True})

        stage = self.root / "stage-b04"
        stage.mkdir()
        captured = {}

        def fake_publish(j, fn):
            fn(str(stage / "original.flac"))
            captured["cmd"] = run_mock.call_args.args[0]

        with patch.object(ap, "publish", side_effect=fake_publish), patch.object(subprocess, "run") as run_mock:
            ap.launch([job], None)
        cmd = captured["cmd"]
        self.assertIn("--cover", cmd)
        cover_arg = Path(cmd[cmd.index("--cover") + 1])
        self.assertEqual(cover_arg.name, "reference-audio.wav")
        self.assertEqual(cover_arg.read_bytes(), ref_bytes)
        self.assertIn("--plan", cmd)
        ref_path.write_bytes(b"changed-after-prepare")
        with patch.object(ap, "publish", side_effect=fake_publish):
            with self.assertRaisesRegex(ValueError, "参考音频在执行前被修改"):
                ap.launch([job], None)

        # Publish keeps the reference file hashed; missing or altered copy is rejected.
        ref_path.write_bytes(ref_bytes)
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ), patch.object(ap, "probe", return_value=[{"codec_type": "audio", "duration": "12.0"}]):
            fresh = ap.prepare(self.root, self.ace_args(control=control, seconds=10))

        def audio_only(out):
            (Path(out).parent / "ace-plan.txt").write_text(fresh["plan_text"], encoding="utf-8", newline="\n")
            Path(out).write_bytes(b"fake-audio")

        def audio_and_ref(out):
            (Path(out).parent / "reference-audio.wav").write_bytes(ref_bytes)
            (Path(out).parent / "ace-plan.txt").write_text(fresh["plan_text"], encoding="utf-8", newline="\n")
            Path(out).write_bytes(b"fake-audio")

        with patch.object(ap, "probe", return_value=[{"codec_type": "audio", "duration": "10"}]):
            with self.assertRaisesRegex(ValueError, "参考音频"):
                ap.publish(fresh, audio_only)
            ap.publish(fresh, audio_and_ref)
        receipt = ap.cached(fresh)
        self.assertEqual(receipt["reference_audio_sha256"], meta["sha256"])

    def test_b05_retake_semantics_parent_and_execution(self):
        import ace_adapter
        from contextlib import nullcontext
        from unittest.mock import patch
        import tela_window_plan

        args = argparse.Namespace(
            song="5e23201bb4d641c59c3e10f3ff711ec9", at=30.0, seed=5,
            parent_candidate=None, execute=False, min_free_mb=0,
        )
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            preview = ap.retake(self.root, args)
        self.assertEqual(preview["status"], "NOT_RUN")
        self.assertEqual(preview["mode"], "retake")
        self.assertEqual(preview["command"][1], "retake")
        self.assertEqual(preview["command"][preview["command"].index("--at") + 1], "30")
        self.assertEqual(preview["command"][preview["command"].index("--seed") + 1], "5")
        self.assertEqual(preview["command"][-1], "5e23201bb4d641c59c3e10f3ff711ec9")
        self.assertIn("任意局部", preview["retake"]["not_supported"])
        self.assertEqual(preview["retake"]["verification"], "UNVERIFIED")
        self.assertIsNone(preview["parent"])
        self.assertEqual(preview["output"], str(self.root / "audio" / "candidates" / preview["key"] / "original.flac"))
        self.assertFalse((self.root / "logs").exists())
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            with self.assertRaisesRegex(ValueError, "--at"):
                ap.retake(self.root, argparse.Namespace(**{**vars(args), "at": 0}))
            with self.assertRaisesRegex(ValueError, "retake"):
                with patch.object(ace_adapter, "discover", return_value=self.caps(unsupported=("retake",))):
                    ap.retake(self.root, args)

        # Parent candidate: preview records key + sha; tampering is detected.
        parent_key = "a" * 64
        parent_dir = self.root / "audio" / "candidates" / parent_key
        parent_dir.mkdir(parents=True)
        (parent_dir / "original.flac").write_bytes(b"parent-audio")
        (parent_dir / "result.json").write_text(
            json.dumps({"key": parent_key, "sha256": ap.assets._sha256_file(parent_dir / "original.flac")}),
            encoding="utf-8",
        )
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            child = ap.retake(self.root, argparse.Namespace(**{**vars(args), "parent_candidate": parent_key}))
        self.assertEqual(child["parent"]["key"], parent_key)
        self.assertEqual(child["parent"]["sha256"], ap.assets._sha256_file(parent_dir / "original.flac"))
        self.assertNotEqual(child["key"], preview["key"])
        (parent_dir / "original.flac").write_bytes(b"tampered-parent")
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            with self.assertRaisesRegex(ValueError, "父候选"):
                ap.retake(self.root, argparse.Namespace(**{**vars(args), "parent_candidate": parent_key}))
            with self.assertRaisesRegex(ValueError, "父候选"):
                ap.retake(self.root, argparse.Namespace(**{**vars(args), "parent_candidate": "b" * 64}))

        # Execution: original parent bytes stay untouched; child receipt links the parent.
        (parent_dir / "original.flac").write_bytes(b"parent-audio")
        parent_sha = ap.assets._sha256_file(parent_dir / "original.flac")
        exec_args = argparse.Namespace(**{**vars(args), "parent_candidate": parent_key, "execute": True})

        def fake_run(cmd, **kwargs):
            out = Path(cmd[cmd.index("-o") + 1])
            out.write_bytes(b"child-audio")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ), patch("task_control.active_tasks", return_value=[]), patch.object(
            tela_window_plan, "probe", return_value={"gpu": {"free_mb": 4096}}
        ), patch("audio_batch.exclusive_audio", lambda: nullcontext()), patch(
            "audio_batch.ace_session", lambda job: nullcontext()
        ), patch.object(subprocess, "run", side_effect=fake_run), patch.object(
            ap, "probe", return_value=[{"codec_type": "audio", "duration": "60"}]
        ):
            with patch.dict("os.environ", {"H3AV_HOME": str(self.root / "test-home")}):
                result = ap.retake(self.root, exec_args)
        self.assertEqual(result["status"], "UNREVIEWED")
        self.assertEqual(result["retake"]["parent"]["key"], parent_key)
        self.assertEqual(result["retake"]["parent"]["sha256"], parent_sha)
        self.assertEqual(result["retake"]["request"]["at_seconds"], 30.0)
        self.assertEqual(ap.assets._sha256_file(parent_dir / "original.flac"), parent_sha)
        self.assertEqual(result["key"], child["key"])

    def test_b06_whole_song_flag_and_b08_unsupported_capabilities(self):
        import ace_adapter
        from unittest.mock import patch

        control = {"whole_song": {"priority": "preferred"}, "tempo": {"target_bpm": 90}}
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            job = ap.prepare(self.root, self.ace_args(control=control, seconds=120))
        self.assertEqual(job["request"]["ace_controls"]["flags"], {"whole_song": True})
        stage = self.root / "stage-b06"
        stage.mkdir()
        captured = {}

        def fake_publish(j, fn):
            fn(str(stage / "original.flac"))
            captured["cmd"] = run_mock.call_args.args[0]

        with patch.object(ap, "publish", side_effect=fake_publish), patch.object(subprocess, "run") as run_mock:
            ap.launch([job], None)
        self.assertIn("--whole-song", captured["cmd"])
        self.assertIn("--plan", captured["cmd"])

        self.write_asset("assets/motif.abc", self.MOTIF)
        self.write_asset("assets/reference.wav", b"ref")
        cases = {
            "plan": ({"tempo": {"target_bpm": 90}}, "plan"),
            "abc": ({"write_score": {}}, "abc"),
            "score_output": ({"score_output": {"format": "abc"}}, "score_output"),
            "cover": ({"reference_audio": {"source": "assets/reference.wav"}}, "cover"),
            "whole_song": ({"whole_song": {}}, "whole_song"),
        }
        for capability, (control, name) in cases.items():
            with patch.object(ap, "locations", return_value=self.paths), patch.object(
                ace_adapter, "discover", return_value=self.caps(unsupported=(capability,))
            ), patch.object(ap, "probe", return_value=[{"codec_type": "audio", "duration": "10"}]):
                with self.assertRaisesRegex(ValueError, "不静默降级") as caught:
                    ap.prepare(self.root, self.ace_args(control=control, seconds=10))
            self.assertIn(name, str(caught.exception))

    def test_b07_b09_b10_legacy_cache_invalidation_and_preview_side_effects(self):
        import ace_adapter
        from unittest.mock import patch

        motif = self.write_asset("assets/motif.abc", self.MOTIF)
        control = {"score": {"source": "assets/motif.abc"}}
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            legacy = ap.prepare(self.root, self.ace_args(control=None))
            first = ap.prepare(self.root, self.ace_args(control=control))
            preview = ap.render(self.root, self.ace_args(control=control, control_file=None))
        self.assertEqual(preview["status"], "NOT_RUN")
        # B07: legacy Caption + Lyrics request shape is unchanged.
        self.assertEqual(
            set(legacy["request"]), {"prompt", "seconds", "seed", "lyrics"}
        )
        self.assertNotIn("plan_text", legacy)
        self.assertEqual(first["request"]["ace_controls"]["score"]["sha256"], ap._sha256_text(self.MOTIF))

        def fake(out):
            (Path(out).parent / "score.abc").write_bytes(self.MOTIF.encode("utf-8"))
            Path(out).write_bytes(b"candidate-audio")

        with patch.object(ap, "probe", return_value=[{"codec_type": "audio", "duration": "20"}]):
            ap.publish(first, fake)
        self.assertEqual(ap.cached(first)["ace_score_sha256"], first["request"]["ace_controls"]["score"]["sha256"])
        folder = Path(first["output"]).parent
        (folder / "score.abc").write_text("X:1\nK:G\nG2 G2 |\n", encoding="utf-8", newline="\n")
        with self.assertRaises(ValueError):
            ap.cached(first)
        # B09: editing the source score invalidates identity and the stale candidate cache.
        motif.write_text(self.MOTIF + "D2 E2 F4 |\n", encoding="utf-8", newline="\n")
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            second = ap.prepare(self.root, self.ace_args(control=control))
        self.assertNotEqual(first["key"], second["key"])
        self.assertIsNone(ap.cached(second))
        # B10: preview-only paths never touch candidates/logs or launch a process.
        self.assertFalse((self.root / "logs").exists())
        self.assertEqual(list((self.root / "audio" / "candidates").iterdir()), [folder])
        self.assertEqual(list((self.root / "audio").iterdir()), [folder.parent])


class AcePlanProvenanceAndDeviceControl(_AceFixture):
    def caps(self, unsupported=(), runtime=None, optional_components=None):
        names = ("plan", "abc", "score", "cover", "score_output", "whole_song",
                 "retake", "song_score")
        report = {
            "version": "0.3.2",
            "controls": {
                name: {"supported": name not in unsupported, "evidence": "fixture"}
                for name in names
            },
        }
        if runtime is not None:
            report["runtime"] = runtime
        if optional_components is not None:
            report["optional_components"] = optional_components
        return report

    def test_e_model_plan_capture_and_cache_binding(self):
        import ace_adapter
        from unittest.mock import patch

        stage = self.root / "capture"
        stage.mkdir()
        log = self.root / "ace-run.log"
        log.write_text(
            "warming up\n"
            'Plan: {"bpm": 103, "keyscale": "E\\u266d major", "timesignature": "4"}\n'
            "rendering\n",
            encoding="utf-8",
        )
        with log.open("r", encoding="utf-8") as handle:
            self.assertTrue(ap._capture_ace_model_plan(stage, handle, self.paths["ace"]))
        captured = json.loads((stage / "model-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(captured["fields"]["bpm"], 103)
        self.assertEqual(captured["fields"]["keyscale"], "E♭ major")
        self.assertIn("Plan line", captured["source"])

        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            job = ap.prepare(self.root, self.ace_args())

        def fake(out):
            plan = {"schema": "ace-model-plan/v1", "fields": {"bpm": 103}}
            (Path(out).parent / "model-plan.json").write_text(
                json.dumps(plan), encoding="utf-8"
            )
            Path(out).write_bytes(b"candidate-audio")

        with patch.object(ap, "probe", return_value=[{"codec_type": "audio", "duration": "30"}]):
            ap.publish(job, fake)
        receipt = ap.cached(job)
        folder = Path(job["output"]).parent
        self.assertEqual(
            receipt["model_plan"]["sha256"],
            ap.assets._sha256_file(folder / "model-plan.json"),
        )
        self.assertEqual(ap.cached(job)["key"], job["key"])
        (folder / "model-plan.json").write_text('{"fields":{"bpm":99}}', encoding="utf-8")
        with self.assertRaises(ValueError):
            ap.cached(job)

    def test_e_model_plan_capture_from_run_json_plan_field(self):
        stage = self.root / "capture-json"
        stage.mkdir()
        log = self.root / "ace-run-043.log"
        song_id = "0123456789abcdef0123456789abcdef"
        result = {
            "id": song_id,
            "title": "Morning light",
            "seconds": 30.0,
            "file": str(self.root / "out.flac"),
            "format": "flac",
            "plan": {
                "bpm": 112,
                "keyscale": "A minor",
                "timesignature": "4",
                "duration": 30,
                "caption": "late-2000s dance-pop",
            },
            "seed": 7,
        }
        log.write_text(
            "warming up\nplan: 112 bpm, A minor, 4, 30.0 s\nrendering\n"
            + json.dumps(result, ensure_ascii=False)
            + "\n",
            encoding="utf-8",
        )
        with log.open("r", encoding="utf-8") as handle:
            self.assertTrue(ap._capture_ace_model_plan(stage, handle, self.paths["ace"]))
        captured = json.loads((stage / "model-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(captured["fields"]["bpm"], 112)
        self.assertEqual(captured["fields"]["keyscale"], "A minor")
        self.assertEqual(captured["fields"]["caption"], "late-2000s dance-pop")
        self.assertEqual(captured["session_id"], song_id)
        self.assertIn("run --json", captured["source"])

    def test_e_model_plan_capture_session_fallback_uses_settings_audio(self):
        import ace_adapter
        from unittest.mock import patch

        stage = self.root / "capture-events"
        stage.mkdir()
        song_id = "fedcba9876543210fedcba9876543210"
        library = self.root / "ace-library"
        events = library / "versions" / song_id / "events.jsonl"
        events.parent.mkdir(parents=True)
        events.write_text(
            json.dumps({"event": "metadata", "metadata": {
                "bpm": 98, "keyscale": "C major", "timesignature": 4,
            }}) + "\n",
            encoding="utf-8",
        )
        xdg = self.root / "xdg-config"
        (xdg / "acemusic").mkdir(parents=True)
        (xdg / "acemusic" / "settings.json").write_text(
            json.dumps({"audio": str(library)}), encoding="utf-8"
        )
        log = self.root / "ace-run-noplan.log"
        log.write_text(
            "plan: 98 bpm, C major, 4, 30.0 s\n"
            + json.dumps({"id": song_id, "file": str(self.root / "out.flac"), "seed": 7})
            + "\n",
            encoding="utf-8",
        )
        with patch.dict("os.environ", {"XDG_CONFIG_HOME": str(xdg)}):
            self.assertIn(library, ace_adapter.audio_dirs(self.paths["ace"]))
            with log.open("r", encoding="utf-8") as handle:
                self.assertTrue(ap._capture_ace_model_plan(stage, handle, self.paths["ace"]))
        captured = json.loads((stage / "model-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(captured["fields"]["bpm"], 98)
        self.assertEqual(captured["session_id"], song_id)
        self.assertIn("events.jsonl", captured["source"])

    def test_e_portable_install_discovery_accepts_posix_binary_and_lm_precision(self):
        import ace_adapter

        base = self.root / "ace-portable"
        for rel in (
            "bin/acemusic",
            "models/lm-int4/model.safetensors",
            "models/lm-int4/loop/weights.safetensors",
            "models/dit/weights.safetensors",
            "models/decoder/weights.safetensors",
        ):
            path = base / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
        self.assertEqual(ace_adapter.executable(base).name, "acemusic")
        self.assertEqual(ace_adapter.missing_files(base), [])
        self.assertEqual(len(ace_adapter.install_files(base)), 5)

    def test_e_score_output_provenance(self):
        import ace_adapter
        from unittest.mock import patch

        self.write_asset("assets/motif.abc", self.MOTIF)
        control = {
            "score": {"source": "assets/motif.abc"},
            "score_output": {"format": "abc"},
        }

        def publish_with(score_bytes, seed):
            with patch.object(ap, "locations", return_value=self.paths), patch.object(
                ace_adapter, "discover", return_value=self.caps()
            ):
                job = ap.prepare(self.root, self.ace_args(control=control, seed=seed))

            def fake(out):
                (Path(out).parent / "score.abc").write_bytes(self.MOTIF.encode("utf-8"))
                (Path(out).parent / "score-output.abc").write_bytes(score_bytes)
                Path(out).write_bytes(b"candidate-audio")

            with patch.object(ap, "probe", return_value=[{"codec_type": "audio", "duration": "30"}]):
                ap.publish(job, fake)
            return ap.cached(job)

        same = publish_with(self.MOTIF.encode("utf-8"), 7)
        self.assertTrue(same["score_output"]["matches_input_score"])
        self.assertEqual(same["score_output"]["provenance"], "identical_to_input_score")
        self.assertEqual(same["score_output"]["input_score_sha256"], ap._sha256_text(self.MOTIF))
        differs = publish_with(b"X:1\nK:G\nG2 G2 |\n", 8)
        self.assertFalse(differs["score_output"]["matches_input_score"])
        self.assertEqual(differs["score_output"]["provenance"], "differs_from_input_score")

    def test_e_render_min_free_and_launch_device_pin(self):
        import ace_adapter
        import audio_batch
        from unittest.mock import patch

        args = self.ace_args(
            execute=True, min_free_mb=15000, gpu_policy="fail_fast", gpu_wait_seconds=2.0
        )
        seen = {}

        def fake_execute(root, jobs, **kwargs):
            seen.update(kwargs)
            return [{"resource": {"device": 1}, "service": {"backend": "ace"}}]

        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            job = ap.prepare(self.root, self.ace_args())
            with patch.object(audio_batch, "execute", side_effect=fake_execute), patch.object(
                ap, "cached", return_value={"key": job["key"], "status": "UNREVIEWED"}
            ):
                result = ap.render(self.root, args)
            self.assertEqual(seen, {"min_free_mb": 15000, "policy": "fail_fast", "wait_seconds": 2.0})
            self.assertEqual(result["resource"]["device"], 1)

            import io

            calls = []

            def fake_run(cmd, **kwargs):
                calls.append(kwargs)
                if "-o" in cmd:
                    Path(cmd[cmd.index("-o") + 1]).write_bytes(b"candidate-audio")
                return subprocess.CompletedProcess(cmd, 0, "", "")

            launch_job = ap.prepare(self.root, self.ace_args())
            with patch.object(subprocess, "run", side_effect=fake_run), patch.object(
                ap, "probe", return_value=[{"codec_type": "audio", "duration": "30"}]
            ):
                ap.launch([launch_job], io.StringIO(""), device=2)
            self.assertTrue(calls)
            for kwargs in calls:
                self.assertEqual(kwargs["env"]["CUDA_VISIBLE_DEVICES"], "2")

    def test_e_cover_refused_when_sheetsage2_missing(self):
        import ace_adapter
        from unittest.mock import patch

        self.write_asset("assets/reference.wav", b"fake-reference-audio")
        control = {"reference_audio": {"source": "assets/reference.wav"}}
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ap, "probe", return_value=[{"codec_type": "audio", "duration": "12.0"}]
        ):
            with patch.object(
                ace_adapter, "discover",
                return_value=self.caps(runtime={"service_running": True, "sheetsage2_available": False}),
            ):
                with self.assertRaisesRegex(ValueError, "SheetSage2"):
                    ap.prepare(self.root, self.ace_args(control=control, seconds=10))
            with patch.object(
                ace_adapter, "discover",
                return_value=self.caps(runtime={"service_running": False, "sheetsage2_available": None}),
            ):
                job = ap.prepare(self.root, self.ace_args(control=control, seconds=10))
            with patch.object(
                ace_adapter, "discover",
                return_value=self.caps(
                    runtime={"service_running": False, "sheetsage2_available": None},
                    optional_components={
                        "sheet_sage2": {"present": False, "status": "MISSING", "path": "fixture"}
                    },
                ),
            ):
                with self.assertRaisesRegex(ValueError, "磁盘模型目录未发现完整组件"):
                    ap.prepare(self.root, self.ace_args(control=control, seconds=10))
        self.assertEqual(job["backend"], "ace")

    def test_f_optional_component_discovery_and_license(self):
        import ace_adapter
        from unittest.mock import patch

        root = self.root / "ace"
        component_dir = root / "models" / "sheetsage2"
        for rel, data in {
            "SheetSage2/config.json": json.dumps({
                "architectures": ["SheetSage2Model"],
                "base_model_revision": "ef3b0e441d17b9f6ecd3b031d8d6d2d8f25fc683",
                "base_model_sha256": "e6dd" * 16,
                "tokenizer_schema_version": "v1",
            }),
            "SheetSage2/model.safetensors": "weights" * 10,
            "SheetSage2/LICENSE": "Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)",
            "MERT-v2-FullSong/config.json": json.dumps({"architectures": ["MERT2Model"]}),
            "MERT-v2-FullSong/model.safetensors": "mert" * 10,
            "MERT-v2-FullSong/LICENSE": "Creative Commons Attribution-NonCommercial 4.0",
        }.items():
            path = component_dir / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(data, encoding="utf-8")
        table = {
            "--version": self.VERSION,
            "run": self.RUN_HELP,
            "plan": self.PLAN_HELP,
            "retake": self.RETAKE_HELP,
            "score": self.SCORE_HELP,
        }

        def fake_run(cmd, **kwargs):
            if cmd[1] == "ps":
                return subprocess.CompletedProcess(cmd, 0, '{"running":false}', "")
            return subprocess.CompletedProcess(cmd, 0, table.get(cmd[1], ""), "")

        with patch("ace_adapter.subprocess.run", side_effect=fake_run):
            report = ace_adapter.discover(root)
        component = report["optional_components"]["sheet_sage2"]
        self.assertTrue(component["present"])
        self.assertEqual(component["status"], "PRESENT")
        self.assertEqual(component["license"]["label"], "CC BY-NC 4.0")
        self.assertTrue(component["license"]["non_commercial"])
        self.assertEqual(component["revision"], "ef3b0e441d17b9f6ecd3b031d8d6d2d8f25fc683")
        self.assertTrue(component["fingerprint"])
        cover = report["controls"]["cover"]["dependencies"][0]
        self.assertEqual(cover["availability"], "INSTALLED_UNVERIFIED")
        self.assertTrue(report["runtime"]["sheetsage2_installed"])

    def test_e_discover_runtime_and_cover_dependency(self):
        import ace_adapter
        from unittest.mock import patch

        table = {
            "--version": self.VERSION,
            "run": self.RUN_HELP,
            "plan": self.PLAN_HELP,
            "retake": self.RETAKE_HELP,
            "score": self.SCORE_HELP,
        }

        def fake_run(cmd, **kwargs):
            if cmd[1] == "ps":
                return subprocess.CompletedProcess(
                    cmd, 0, '{"running":true,"sheetsage2":false,"gpu_device":"cuda"}', ""
                )
            return subprocess.CompletedProcess(cmd, 0, table.get(cmd[1], ""), "")

        with patch("ace_adapter.subprocess.run", side_effect=fake_run):
            report = ace_adapter.discover(self.paths["ace"])
        self.assertTrue(report["runtime"]["service_running"])
        self.assertIs(report["runtime"]["sheetsage2_available"], False)
        cover = report["controls"]["cover"]["dependencies"][0]
        self.assertEqual(cover["name"], "sheet_sage2")
        self.assertEqual(cover["availability"], "MISSING")

    def test_e_music_source_dance_reuses_analyzer(self):
        from unittest.mock import patch

        source = self.root / "registered.wav"
        source.write_bytes(b"audio")
        row = {"sha256": ap.assets._sha256_file(source), "source": {"approval": "test"}}
        with patch.object(ap, "audio_file", return_value=(source, row)), patch(
            "music_review.run_bpm_analyzer", return_value={"bpm": 121.5, "duration": 10.0}
        ) as analyzer:
            result = ap.music_source(
                self.root, argparse.Namespace(id="theme", target="dance")
            )
        analyzer.assert_called_once_with(source)
        stored = json.loads(Path(result["analysis"]).read_text(encoding="utf-8"))
        self.assertEqual(stored["bpm"], 121.5)
        self.assertEqual(stored["source_sha256"], row["sha256"])
        plan = result["lyric_cut_plan"]
        self.assertEqual(plan[plan.index("--audio")+1], str(source))
        self.assertEqual(plan[plan.index("--analysis")+1], result["analysis"])
        self.assertIn("--plan", plan)
        self.assertNotIn("--execute", plan)
        with patch.object(ap, "audio_file", return_value=(source, row)), patch(
            "music_review.run_bpm_analyzer", return_value={"bpm": 121, "source_sha256": "changed"}
        ), self.assertRaisesRegex(ValueError, "不一致"):
            ap.music_source(self.root, argparse.Namespace(id="theme", target="dance"))


class AcePlanCaption(_AceFixture):
    def caps(self, unsupported=()):
        names = ("plan", "abc", "score", "cover", "score_output", "whole_song",
                 "retake", "song_score", "plan_caption", "plan_caption_prompt")
        return {
            "version": "0.3.2",
            "controls": {
                name: {"supported": name not in unsupported, "evidence": "fixture"}
                for name in names
            },
        }

    def test_plan_caption_mapping_and_validation(self):
        import ace_adapter

        mapped = ace_adapter.map_control({
            "plan_caption": {
                "text": "  Early-2010s Mandarin city-pop hook, 120 BPM.\nWarm female lead, muted funk guitar.  ",
                "use_in_prompt": True,
                "priority": "required",
            }
        })
        caption = mapped["plan_caption"]
        self.assertEqual(
            caption["text"],
            "Early-2010s Mandarin city-pop hook, 120 BPM. Warm female lead, muted funk guitar.",
        )
        self.assertEqual(caption["file"], "plan-caption.txt")
        self.assertEqual(caption["sha256"], ace_adapter._sha256_text(caption["text"]))
        self.assertTrue(caption["use_in_prompt"])
        self.assertEqual(
            mapped["capabilities_required"], ["plan_caption", "plan_caption_prompt"]
        )
        self.assertEqual(mapped["fields"], {})
        self.assertEqual(mapped["intent"]["plan_caption"]["priority"], "required")
        only = ace_adapter.map_control({"plan_caption": {"text": "Sparse piano ballad"}})
        self.assertEqual(only["capabilities_required"], ["plan_caption"])
        self.assertFalse(only["plan_caption"]["use_in_prompt"])

        bad = [
            {"plan_caption": "raw string"},
            {"plan_caption": {}},
            {"plan_caption": {"text": "   "}},
            {"plan_caption": {"text": "x" * 2049}},
            {"plan_caption": {"text": "n/a"}},
            {"plan_caption": {"text": "intro </think> tail"}},
            {"plan_caption": {"text": "captions ok", "use_in_prompt": "yes"}},
            {"plan_caption": {"text": "captions ok", "extra": 1}},
            {"plan_caption": {"text": "captions ok", "priority": "must"}},
        ]
        for control in bad:
            with self.assertRaises(ValueError, msg=str(control)):
                ace_adapter.map_control(control)

    def test_plan_caption_prepare_launch_publish_and_cache(self):
        import ace_adapter
        from unittest.mock import patch

        text = "  Early-2010s Mandarin city-pop hook, 120 BPM.\nWarm female lead.  "
        normalized = "Early-2010s Mandarin city-pop hook, 120 BPM. Warm female lead."
        control = {"plan_caption": {"text": text, "use_in_prompt": True}, "tempo": {"target_bpm": 120}}
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            job = ap.prepare(self.root, self.ace_args(control=control))
            plain = ap.prepare(self.root, self.ace_args(control={"tempo": {"target_bpm": 120}}))
            preview = ap.render(self.root, self.ace_args(control=control, control_file=None))
        self.assertNotEqual(job["key"], plain["key"])
        self.assertEqual(job["plan_caption_text"], normalized)
        self.assertEqual(job["request"]["ace_controls"]["plan_caption"]["sha256"],
                         ap._sha256_text(normalized))
        self.assertEqual(job["request"]["music_control"]["plan_caption"]["use_in_prompt"], True)
        self.assertEqual(preview["status"], "NOT_RUN")
        self.assertEqual(preview["ace_controls"]["plan_caption"]["text"], normalized)

        stage = self.root / "stage-caption"
        stage.mkdir()
        captured = {}

        def fake_publish(j, fn):
            fn(str(stage / "original.flac"))
            captured["cmd"] = run_mock.call_args.args[0]

        with patch.object(ap, "publish", side_effect=fake_publish), patch.object(
            subprocess, "run"
        ) as run_mock, patch.object(ace_adapter, "discover", return_value=self.caps()):
            ap.launch([job], None)
        cmd = captured["cmd"]
        self.assertIn("--plan-caption-file", cmd)
        caption_path = Path(cmd[cmd.index("--plan-caption-file") + 1])
        self.assertEqual(caption_path.read_text(encoding="utf-8"), normalized)
        self.assertIn("--plan-caption-prompt", cmd)
        self.assertNotIn("--plan-caption", cmd)

        def fake_generate(out):
            if job.get("plan_text") is not None:
                (Path(out).parent / "ace-plan.txt").write_text(job["plan_text"], encoding="utf-8", newline="\n")
            (Path(out).parent / "plan-caption.txt").write_text(normalized, encoding="utf-8", newline="\n")
            Path(out).write_bytes(b"candidate-audio")

        with patch.object(ap, "probe", return_value=[{"codec_type": "audio", "duration": "30"}]):
            ap.publish(job, fake_generate)
        receipt = ap.cached(job)
        self.assertEqual(receipt["ace_plan_caption_sha256"], ap._sha256_text(normalized))
        folder = Path(job["output"]).parent
        self.assertEqual(
            json.loads((folder / "music-request.json").read_text(encoding="utf-8"))
            ["ace_controls"]["plan_caption"]["text"],
            normalized,
        )
        (folder / "plan-caption.txt").write_text("tampered", encoding="utf-8", newline="\n")
        with self.assertRaises(ValueError):
            ap.cached(job)

        # Without use_in_prompt the prompt flag is not passed.
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            job2 = ap.prepare(self.root, self.ace_args(control={"plan_caption": {"text": normalized}}))
        stage2 = self.root / "stage-caption-2"
        stage2.mkdir()

        def fake_publish2(j, fn):
            fn(str(stage2 / "original.flac"))
            captured["cmd2"] = run_mock.call_args.args[0]

        with patch.object(ap, "publish", side_effect=fake_publish2), patch.object(
            subprocess, "run"
        ) as run_mock:
            ap.launch([job2], None)
        self.assertIn("--plan-caption-file", captured["cmd2"])
        self.assertNotIn("--plan-caption-prompt", captured["cmd2"])

        # Unsupported CLI flags are refused, not silently degraded.
        for unsupported, name in (("plan_caption", "plan_caption"),
                                  ("plan_caption_prompt", "plan_caption_prompt")):
            with patch.object(ap, "locations", return_value=self.paths), patch.object(
                ace_adapter, "discover", return_value=self.caps(unsupported=(unsupported,))
            ):
                with self.assertRaisesRegex(ValueError, "不静默降级") as caught:
                    ap.prepare(self.root, self.ace_args(control=control))
            self.assertIn(name, str(caught.exception))

        # use_in_prompt rewrites the strict LM prompt: heading overhead + lyrics must fit 4096.
        long_lyrics = "[Verse]\n" + "你" * 4042
        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            with self.assertRaisesRegex(ValueError, "plan_caption.use_in_prompt.*4096"):
                ap.prepare(self.root, self.ace_args(control=control, lyrics=long_lyrics))

    def test_plan_caption_missing_file_fails_publish(self):
        import ace_adapter
        from unittest.mock import patch

        with patch.object(ap, "locations", return_value=self.paths), patch.object(
            ace_adapter, "discover", return_value=self.caps()
        ):
            job = ap.prepare(self.root, self.ace_args(control={"plan_caption": {"text": "Sparse piano"}}))

        def fake_generate(out):
            Path(out).write_bytes(b"candidate-audio")

        with patch.object(ap, "probe", return_value=[{"codec_type": "audio", "duration": "30"}]):
            with self.assertRaisesRegex(ValueError, "plan 描述文件"):
                ap.publish(job, fake_generate)

    def test_plan_caption_reported_unsupported_by_old_cli(self):
        import ace_adapter

        old_help = "Options:\n  --json\n  --lyrics <lyrics>\n  --whole-song\n"
        with self.discover_patch(run_help=old_help):
            caps = ace_adapter.discover(self.paths["ace"])
        self.assertFalse(caps["controls"]["plan_caption"]["supported"])
        self.assertFalse(caps["controls"]["plan_caption_prompt"]["supported"])
        self.assertEqual(caps["controls"]["plan_caption"]["status"], "UNSUPPORTED")


if __name__ == "__main__":
    unittest.main()
