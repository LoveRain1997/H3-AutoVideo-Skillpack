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

        def fake(jobs, log, device=None):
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
        self.root = Path(tmp.name)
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
        for name in ("plan", "abc", "score", "cover", "retake", "score_output", "whole_song"):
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
