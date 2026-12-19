import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from runner import run_all as runner


def _cfg(ids, gen_frames=10, keep_frames=8, fps=24):
    return {
        "postprocess": {
            "trim_to_target": True,
            "segments": {
                sid: {
                    "target_seconds": keep_frames / fps,
                    "generation_frames": gen_frames,
                    "generation_fps": fps,
                    "trim_frames": keep_frames,
                }
                for sid in ids
            },
        }
    }


class DeliveryTrimPlanTests(unittest.TestCase):
    def test_plan_keeps_per_segment_frames(self):
        scenes = [{"id": "S01"}, {"id": "S02"}, {"id": "S03"}]
        plan = runner.delivery_trim_plan(_cfg(["S01", "S02", "S03"]), scenes)
        self.assertIsNotNone(plan)
        self.assertEqual(plan["frames"], 24)
        self.assertEqual(plan["source_frames"], 30)
        self.assertEqual([row["frames"] for row in plan["segments"]], [8, 8, 8])
        self.assertEqual([row["trim_frames"] for row in plan["segments"]], [8, 8, 8])

    def test_partial_selection_still_has_plan(self):
        scenes = [{"id": "S02"}, {"id": "S03"}]
        plan = runner.delivery_trim_plan(_cfg(["S01", "S02", "S03"]), scenes)
        self.assertEqual(len(plan["segments"]), 2)
        self.assertEqual(plan["frames"], 16)

    def test_no_trim_when_target_equals_generation(self):
        scenes = [{"id": "S01"}, {"id": "S02"}]
        cfg = _cfg(["S01", "S02"], keep_frames=10)
        self.assertIsNone(runner.delivery_trim_plan(cfg, scenes))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                         "ffmpeg/ffprobe required")
    def test_segments_trim_before_concat(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            clips = []
            for i, color in enumerate(("red", "green", "blue"), 1):
                src = root / f"s{i}.mp4"
                subprocess.run(
                    ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                     "-i", f"color=c={color}:s=64x64:r=24:d={10/24:.6f}",
                     "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=stereo",
                     "-t", f"{10/24:.6f}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-c:a", "aac", str(src)],
                    check=True, capture_output=True, text=True,
                )
                clips.append(src)
            scenes = [{"id": f"S{i:02d}", "seconds": 8 / 24} for i in range(1, 4)]
            plan = runner.delivery_trim_plan(_cfg([s["id"] for s in scenes]), scenes)
            out_dir = root / "trimmed"
            trimmed = runner.trim_delivery_segments(clips, plan, out_dir)
            self.assertEqual([runner.tela_probe_video(p)[1] for p in trimmed], [8, 8, 8])
            merged = root / "merged.mp4"
            self.assertTrue(runner.make_concat(trimmed, merged, tela=False))
            self.assertEqual(runner.tela_probe_video(merged)[1], 24)


if __name__ == "__main__":
    unittest.main()