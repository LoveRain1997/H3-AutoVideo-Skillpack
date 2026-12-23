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


class AudioEpisodeRuntimeTests(AudioBase):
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

        plan = dict(scenes=[scene("X"), scene("Y")], audio_strategy="native_av")
        self.assertEqual(list(batch.requests(plan)), [])
        plan["audio_strategy"] = "dialogue_drive"
        self.assertEqual(list(batch.requests(plan)), [])
        for s in plan["scenes"]:
            s["audio_direction"]["ambience_beds"][0]["production_prompt"] = "雨声"
        rows = list(batch.requests(plan))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["seconds"], 8)
        self.assertEqual(rows[0]["continues"][0]["scene"], "Y")


if __name__ == "__main__":
    unittest.main()
