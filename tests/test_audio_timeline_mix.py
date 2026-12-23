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


class AudioTimelineMixTests(AudioBase):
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

    def test_unknown_track(self):
        folder, doc = ap.compose(self.root, self.plan, True)
        doc["tracks"]["ghost"] = doc["tracks"]["A"]
        (folder / "mix.json").write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "未知 Job"):
            ap.compose(self.root, self.plan)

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

    def test_guard(self):
        with self.assertRaisesRegex(ValueError, "声音路线|audio_production_plan"):
            ap.drive_tracks(self.root, {}, {})
        self.assertEqual(
            ap.drive_tracks(self.root, {"audio_strategy": "native_av"}, {}), {}
        )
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


if __name__ == "__main__":
    unittest.main()
