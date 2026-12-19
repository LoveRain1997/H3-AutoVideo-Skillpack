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


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
class Audio(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="声音-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.planpath = self.root / ap.PLAN
        self.planpath.parent.mkdir(parents=True)
        self.jobs = [
            dict(job_id=k, duration_seconds=4, scene_time_range=[4 * i, 4 * i + 4])
            for i, k in enumerate("AB")
        ]
        self.plan = dict(
            audio_strategy="dialogue_drive",
            voice_profiles=[
                dict(
                    voice_id="V",
                    character_id="C",
                    reference_audio_id="voice",
                    language="zh",
                )
            ],
            dialogue_lines=[
                dict(
                    line_id="L",
                    character_id="C",
                    voice_profile_id="V",
                    text="试音",
                    audio_asset_id="line",
                )
            ],
            scenes=[
                dict(
                    scene_id="SC",
                    jobs=self.jobs,
                    scene_timeline=dict(
                        dialogue_events=[
                            dict(
                                event_id="D",
                                line_id="L",
                                character_id="C",
                                start=3.5,
                                end=4.5,
                            )
                        ],
                        sound_events=[
                            dict(event_id="S", start=1, end=2, audio_asset_id="door")
                        ],
                    ),
                )
            ],
        )
        self.planpath.write_text(json.dumps(self.plan), encoding="utf8")
        for i, (aid, kind) in enumerate(
            [("voice", "voice_sample"), ("line", "dialogue"), ("door", "sfx")]
        ):
            path = self.root / (aid + ".wav")
            with wave.open(str(path), "wb") as f:
                f.setparams((1, 2, 48000, 0, "NONE", ""))
                f.writeframes((1000 + i).to_bytes(2, "little") * 48000)
            ap.register(
                self.root,
                argparse.Namespace(
                    file=path,
                    kind=kind,
                    id=aid,
                    line="L",
                    character="C",
                    sha256=ap.assets._sha256_file(path),
                    approval="synthetic fixture",
                ),
            )
        self.cfg = dict(
            mode="drama",
            engine="tela",
            scenes={"from": "director_plan"},
            output={"fps": 24},
        )
        (self.root / "task/build-config.json").write_text(json.dumps(self.cfg))
        (self.root / "prompts").mkdir()
        for n in ("01", "02"):
            (self.root / f"prompts/job{n}.md").write_text("## H3 BODY\ntest")
        self.cfg["scenes"]["prompt_file"] = "prompts/job{nn}.md"
        (self.root / "task/build-config.json").write_text(json.dumps(self.cfg))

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

    def fake_paths(self):
        paths = {k: self.root / k for k in ap.LAYOUT}
        for k, (_, files) in ap.LAYOUT.items():
            for f in files:
                path = paths[k] / f
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
        return paths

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

    def test_audio_file_survives_build(self):
        from templates import build

        project = dict(
            mode="drama", scenes=[dict(id="A", audio_file="voice.wav"), dict(id="B")]
        )
        spec = build.video_job_spec(project, None)
        self.assertEqual(spec["jobs"][0]["audio"], ["voice.wav"])
        self.assertEqual(spec["jobs"][1]["audio"], [])
        self.assertIn("audio", spec["requires"])
        self.assertEqual(
            build.tela_video_map_for(project)["audio_input"]["field"], "ref_audio_0"
        )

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

    def test_unknown_track(self):
        folder, doc = ap.compose(self.root, self.plan, True)
        doc["tracks"]["ghost"] = doc["tracks"]["A"]
        (folder / "mix.json").write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "未知 Job"):
            ap.compose(self.root, self.plan)

    def audio_cli(self, *args):
        return json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    "-X",
                    "utf8",
                    str(ROOT / "scripts/h3av.py"),
                    "audio",
                    *args,
                    "--project",
                    str(self.root),
                ]
            )
        )

    def test_draft_and_binding(self):
        self.plan["voice_profiles"][0]["reference_audio_id"] = None
        self.plan["dialogue_lines"][0].pop("audio_asset_id")
        self.plan["scenes"][0].pop("jobs")
        self.planpath.write_text(json.dumps(self.plan))
        direct = self.audio_cli("direct")
        self.assertEqual(direct["voices"][0]["action"], "SELECT")
        self.assertEqual(direct["layers"][0]["source"], "asset")
        self.assertEqual(
            self.audio_cli("timing")["lines"][0]["status"], "NEEDS_RECORDING"
        )
        for flag, target, asset in [("--voice", "V", "voice"), ("--line", "L", "line")]:
            args = ["bind", flag, target, "--id", asset]
            self.assertTrue(self.audio_cli(*args)["changed"])
            self.assertFalse(self.audio_cli(*args)["changed"])
        self.assertEqual(self.audio_cli("direct")["voices"][0]["action"], "REUSE")
        self.assertFalse(self.audio_cli("timing")["needs_revision"])

    def test_time_feedback(self):
        event = self.plan["scenes"][0]["scene_timeline"]["dialogue_events"][0]
        event["end"] = 4
        self.planpath.write_text(json.dumps(self.plan))
        before = self.planpath.read_bytes()
        timing = self.audio_cli("timing")
        self.assertEqual(self.planpath.read_bytes(), before)
        row = timing["lines"][0]
        self.assertEqual(
            (row["status"], row["samples"], row["delta_seconds"], row["measured_end"]),
            ("OVERFLOW", 48000, 0.5, 4.5),
        )
        with self.assertRaisesRegex(ValueError, "audio timing"):
            ap.compose(self.root, self.plan, True)
        event["end"] = 5
        self.assertEqual(
            ap.timing(self.root, self.plan)["lines"][0]["delta_seconds"], -0.5
        )
        self.plan["scenes"] = []
        self.assertEqual(
            ap.timing(self.root, self.plan)["lines"][0]["status"], "NEEDS_EVENT"
        )

    def test_no_automatic_replacement(self):
        args = argparse.Namespace(
            file=self.root / "door.wav",
            kind="voice_sample",
            id="voice2",
            character="C",
            sha256=ap.assets._sha256_file(self.root / "door.wav"),
            approval="fixture",
        )
        ap.register(self.root, args)
        change = argparse.Namespace(voice="V", id="voice2", replace=None)
        with self.assertRaisesRegex(ValueError, "replace"):
            ap.bind(self.root, change)
        change.replace = "voice"
        ap.bind(self.root, change)
        with self.assertRaisesRegex(ValueError, "音色"):
            ap.timing(self.root, ap.read(self.planpath))

    def test_task_next(self):
        for route in ("drama", "dance"):
            (self.root / "project.manifest.json").write_text(
                json.dumps(dict(mode=route, delivery_scope="design_only"))
            )
            result = json.loads(
                subprocess.check_output(
                    [
                        sys.executable,
                        "-B",
                        "-X",
                        "utf8",
                        str(ROOT / "scripts/h3av.py"),
                        "task",
                        "next",
                        str(self.root),
                        "--scope",
                        "design_only",
                        "--json",
                    ]
                )
            )
            head = result["agent_head"]
            if route == "drama":
                self.assertIn("audio direct", head["audio_direction"]["direct"])
                self.assertIn("audio timing", head["audio_direction"]["timing"])
            else:
                self.assertNotIn("audio_direction", head)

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
        self.assertEqual(data["strategy"], "native_av")
        self.assertEqual(len(data["voices"]), 1)
        self.assertEqual(data["voices"][0]["action"], "PLAN_H3_AUDITION")
        self.assertEqual(ap.direct(self.root, {})["voices"], [])
        self.assertEqual(ap.index_language("Chinese"), "zh")
        self.assertEqual(ap.index_language("en-US"), "en")

    def make_sound(self, kind, levels):
        path = self.root / f"{kind}.wav"
        with wave.open(str(path), "wb") as f:
            f.setparams((2, 2, 48000, 0, "NONE", ""))
            for level in levels:
                f.writeframes(level.to_bytes(2, "little", signed=True) * 96000)
        ap.register(
            self.root,
            argparse.Namespace(
                file=path,
                kind=kind,
                id=kind,
                sha256=ap.assets._sha256_file(path),
                approval="fixture",
            ),
        )

    def pcm_left(self, path):
        from array import array

        with wave.open(str(path)) as f:
            return array("h", f.readframes(f.getnframes()))[::2]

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

    def test_scene_continuation(self):
        self.make_sound("ambience", [2000, 4000])

        def scene(jid):
            return dict(
                scene_id=jid,
                jobs=[dict(job_id=jid, duration_seconds=1, scene_time_range=[0, 1])],
                scene_timeline={},
                audio_direction=dict(
                    ambience_beds=[
                        dict(
                            bed_id="rain",
                            audio_asset_id="ambience",
                            continuity="sustained",
                        )
                    ]
                ),
            )

        plan = dict(scenes=[scene("X"), scene("Y")])
        bed = plan["scenes"][1]["audio_direction"]["ambience_beds"][0]
        bed.update(continue_from_previous=True, fade_out_seconds=0.1)
        first, doc = ap.compose(self.root, plan, True)
        self.assertEqual(doc["cues"][1]["source_start"], 48000)
        pcm = self.pcm_left(first / "master.wav")
        self.assertEqual(list(pcm[47999:48001]), [2000, 4000])
        self.assertLess(abs(pcm[-1]), 10)
        bed["continue_from_previous"] = False
        second, _ = ap.compose(self.root, plan, True)
        self.assertEqual(self.pcm_left(second / "master.wav")[48000], 2000)
        bed.update(continue_from_previous=True, start=0.2)
        with self.assertRaisesRegex(ValueError, "续播"):
            ap.schedule(self.root, plan)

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

    def test_episode_queue(self):
        from unittest.mock import patch
        import audio_batch as batch

        paths = self.fake_paths()
        scene = self.plan["scenes"][0]
        scene["scene_timeline"]["sound_events"] += [
            dict(event_id=k, start=2, end=4, production_prompt="雨声")
            for k in ("E1", "E2")
        ]
        scene["audio_direction"] = dict(
            non_diegetic_score=dict(production_prompt="配乐"),
            ambience_beds=[dict(bed_id="rain", production_prompt="环境")],
        )
        self.planpath.write_text(json.dumps(self.plan))
        args = argparse.Namespace(backend=None, execute=False, min_free_mb=0)
        launched = []

        def fake(jobs, log):
            launched.append([j["backend"] for j in jobs])
            for j in jobs:
                ap.publish(
                    j, lambda path: shutil.copyfile(self.root / "door.wav", path)
                )

        with (
            patch.dict("os.environ", {"H3AV_HOME": str(self.root / "home")}),
            patch.object(ap, "locations", return_value=paths),
            patch.object(ap, "launch", side_effect=fake),
            patch.object(batch, "ace_session"),
            patch.object(batch.host, "probe", return_value={"gpu": {"free_mb": 12000}}),
        ):
            preview = batch.produce(self.root, args)
            self.assertEqual(preview["unique_pending"], 3)
            self.assertEqual(
                [i["status"] for i in preview["items"]][:4],
                ["BOUND", "BOUND", "PENDING", "SHARED"],
            )
            self.assertFalse((self.root / "audio/candidates").exists())
            self.assertEqual(launched, [])
            args.execute = True
            result = batch.produce(self.root, args)
            self.assertEqual(launched, [["moss", "moss"], ["ace"]])
            self.assertEqual(result["status"], "REVIEW")
            self.assertEqual(batch.produce(self.root, args)["batches"], [])
            self.assertEqual(len(launched), 2)
            Path(result["items"][2]["output"]).write_bytes(b"broken")
            self.assertEqual(batch.produce(self.root, args)["status"], "BLOCKED")
            self.assertEqual(len(launched), 2)

    def test_episode_worker_resume(self):
        from unittest.mock import patch
        import audio_batch as batch

        paths = self.fake_paths()
        base = paths["index"]
        (base / "indextts/__init__.py").write_text("")
        (base / "indextts/infer_v2_5.py").write_text(
            "from pathlib import Path\nimport shutil\nclass IndexTTS2:\n"
            " def __init__(self,**kw):\n  with open('calls','a') as f:f.write('load;')\n"
            " def infer(self,output_path,spk_audio_prompt,text,**kw):\n"
            "  with open('calls','a') as f:f.write(text+';')\n"
            "  if text=='two' and not Path('recover').exists():raise RuntimeError('simulated')\n"
            "  shutil.copyfile(spk_audio_prompt,output_path)\n"
        )
        self.plan["dialogue_lines"] = [
            dict(line_id=t, voice_profile_id="V", character_id="C", text=t)
            for t in ("one", "two", "three")
        ]
        self.planpath.write_text(json.dumps(self.plan))
        args = argparse.Namespace(backend=["index"], execute=True, min_free_mb=0)
        real_run = subprocess.run

        def local_python(cmd, **kwargs):
            if str(cmd[0]).endswith("python.exe"):
                self.assertEqual(Path(cmd[0]), base / ".venv/Scripts/python.exe")
                cmd = [sys.executable, *cmd[1:]]
            return real_run(cmd, **kwargs)

        with (
            patch.dict("os.environ", {"H3AV_HOME": str(self.root / "home")}),
            patch.object(ap, "locations", return_value=paths),
            patch.object(subprocess, "run", side_effect=local_python),
            patch.object(batch.host, "probe", return_value={"gpu": None}),
        ):
            with self.assertRaisesRegex(ValueError, "执行失败"):
                batch.produce(self.root, args)
            self.assertEqual((base / "calls").read_text(), "load;one;two;")
            (base / "recover").touch()
            resumed = batch.produce(self.root, args)
            self.assertEqual(resumed["batches"][0]["count"], 2)
            self.assertEqual(
                (base / "calls").read_text(), "load;one;two;load;two;three;"
            )
            self.assertTrue(all(r["status"] == "UNREVIEWED" for r in resumed["items"]))
            self.assertEqual(ap.read(self.planpath), self.plan)

    def test_drama_native_effects(self):
        import audio_batch

        scene = self.plan["scenes"][0]
        scene["scene_timeline"]["sound_events"] = [
            dict(event_id="door", source="knock", start=0, end=2)
        ]
        scene["audio_direction"] = dict(
            ambience_beds=[dict(bed_id="room", description="night")]
        )
        self.assertEqual(
            [r["kind"] for r in audio_batch.requests(self.plan)], ["dialogue"]
        )
        self.plan["audio_strategy"] = "native_av"
        self.assertEqual(list(audio_batch.requests(self.plan)), [])

    def test_episode_resource_guards(self):
        from unittest.mock import patch
        import audio_batch as batch

        job = {"backend": "index", "output": str(self.root / "missing/voice.wav")}
        with (
            patch.dict("os.environ", {"H3AV_HOME": str(self.root / "home")}),
            patch.object(ap, "launch") as launch,
            patch.object(batch.host, "probe", return_value={"gpu": {"free_mb": 3000}}),
        ):
            with (
                batch.exclusive_audio(),
                self.assertRaisesRegex(ValueError, "另一个声音"),
            ):
                batch.execute(self.root, [job])
            with self.assertRaisesRegex(ValueError, "显存"):
                batch.execute(self.root, [job], 4000)
            with (
                patch.object(batch.task_control, "active_tasks", return_value=[{}]),
                self.assertRaisesRegex(ValueError, "视频任务"),
            ):
                batch.execute(self.root, [job])
            with self.assertRaisesRegex(ValueError, "导演计划"):
                batch.execute(self.root, [job], plan_hash="old")
            launch.assert_not_called()

    def test_episode_continued_bed(self):
        import audio_batch as batch

        def scene(k):
            return dict(
                scene_id=k,
                jobs=[dict(duration_seconds=4)],
                audio_direction=dict(
                    ambience_beds=[
                        dict(
                            bed_id="rain",
                            description="雨声",
                            continue_from_previous=k == "Y",
                        )
                    ]
                ),
            )

        plan = dict(scenes=[scene("X"), scene("Y")])
        self.assertEqual(list(batch.requests(plan)), [])
        plan["audio_strategy"] = "dialogue_drive"
        self.assertEqual(list(batch.requests(plan)), [])
        for s in plan["scenes"]:
            s["audio_direction"]["ambience_beds"][0]["production_prompt"] = "雨声"
        rows = list(batch.requests(plan))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["seconds"], 8)
        self.assertEqual(rows[0]["continues"][0]["scene"], "Y")

    def test_mix(self):
        folder, doc = ap.compose(self.root, self.plan, True)
        self.assertEqual(ap.samples(folder / "master.wav"), 384000)
        self.assertEqual(ap.compose(self.root, self.plan, True)[1], doc)

        def pcm(file):
            with wave.open(str(file)) as f:
                return f.readframes(f.getnframes())

        combined = b"".join(pcm(self.root / doc["tracks"][j]["file"]) for j in "AB")
        self.assertEqual(combined, pcm(folder / "dialogue.wav"))
        self.assertNotEqual(combined, pcm(folder / "master.wav"))
        self.assertTrue(any(combined[4 * 48000 * 4 - 100 : 4 * 48000 * 4 + 100]))
        items, _, _ = gen.collect_segments(self.root, self.cfg)
        self.assertEqual(items[1]["audio_file"], doc["tracks"]["B"]["file"])
        (folder / "B.drive.wav").write_bytes((folder / "A.drive.wav").read_bytes())
        with self.assertRaises(ValueError):
            ap.compose(self.root, self.plan)

    def test_real_drama_discovery(self):
        plan = json.loads(
            (ROOT / "examples/drama/drama-plan.example.json").read_bytes()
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

    def test_guard(self):
        self.assertEqual(ap.drive_tracks(self.root, {}, {}), {})
        with self.assertRaises(ValueError):
            ap.drive_tracks(self.root, self.plan, dict(engine="comfyui"))
        self.plan["dialogue_lines"][0]["text"] = "updated"
        with self.assertRaises(ValueError):
            ap.schedule(self.root, self.plan)
        self.plan["dialogue_lines"][0]["text"] = "试音"
        sample, _ = ap.audio_file(self.root, "voice", "voice_sample")
        sample.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            ap.schedule(self.root, self.plan)

    def test_grid_tail_removal(self):
        folder, doc = ap.compose(self.root, self.plan, True)
        scenes = []
        for jid in ("A", "B"):
            file = self.root / (jid + ".mp4")
            ap.ff(
                "-f",
                "lavfi",
                "-i",
                "color=size=64x64:duration=4.25:rate=24",
                "-c:v",
                "libx264",
                file,
            )
            scenes.append(dict(id=jid, file=file.name, seconds=4))
        (self.root / "project.json").write_text(
            json.dumps(dict(mode="drama", scenes=scenes))
        )
        with self.assertRaisesRegex(ValueError, "已编译对白"):
            ap.mux(self.root, folder, doc, None)
        for scene in scenes:
            scene["audio_file"] = doc["tracks"][scene["id"]]["file"]
        (self.root / "project.json").write_text(
            json.dumps(dict(mode="drama", scenes=scenes))
        )
        result = ap.mux(self.root, folder, doc, None)
        self.assertEqual(int(result["streams"][0]["nb_frames"]), 192)
        self.assertEqual(result["status"], "UNREVIEWED")

    def test_edl_dialogue(self):
        import edit_plan as ed

        _, doc = ap.compose(self.root, self.plan, True)
        scenes = []
        for jid in ("A", "B"):
            file = self.root / (jid + ".mp4")
            ap.ff(
                "-f",
                "lavfi",
                "-i",
                "color=size=64x64:duration=4:rate=24",
                "-c:v",
                "libx264",
                file,
            )
            scenes.append(
                dict(id=jid, file=file.name, audio_file=doc["tracks"][jid]["file"])
            )
        (self.root / "project.json").write_text(
            json.dumps(dict(mode="drama", output=dict(fps=24), scenes=scenes))
        )
        (self.root / ed.PLAN).parent.mkdir()
        cuts = [
            dict(cut_id="X", source_job="A", in_frame=24, out_frame=96),
            dict(cut_id="Y", source_job="B", in_frame=0, out_frame=72),
        ]
        (self.root / ed.PLAN).write_text(json.dumps(dict(audio="scene", cuts=cuts)))
        spec = ed.compile_plan(self.root)
        self.assertEqual(
            next(c["start"] for c in spec["mix"]["cues"] if c["kind"] == "dialogue"),
            120000,
        )
        ed.render(self.root, spec)
        self.assertEqual(ed.verify(self.root, spec)["frames"], 144)

    def test_mux(self):
        folder, doc = ap.compose(self.root, self.plan, True)
        video = self.root / "video.mp4"
        ap.ff(
            "-f",
            "lavfi",
            "-i",
            "color=size=64x64:duration=8:rate=24",
            "-c:v",
            "libx264",
            video,
        )
        proc = subprocess.check_output(
            [
                sys.executable,
                "-B",
                "-X",
                "utf8",
                str(ROOT / "scripts/h3av.py"),
                "audio",
                "mux",
                "--project",
                str(self.root),
                "--video",
                str(video),
                "--replace-audio",
            ]
        )
        dest = json.loads(proc)["output"]
        info = json.loads(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "stream=codec_type,duration",
                    "-of",
                    "json",
                    dest,
                ]
            )
        )
        self.assertEqual([s["codec_type"] for s in info["streams"]], ["video", "audio"])
        self.assertAlmostEqual(float(info["streams"][1]["duration"]), 8, places=2)
