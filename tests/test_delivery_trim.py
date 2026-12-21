import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from runner import run_all as runner

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gen_build_config as gbc  # noqa: E402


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


class TimeBudgetMasterBoundaryTests(unittest.TestCase):
    """交付预算按累计时间边界取整，与母带切点（merge_music_master）用同一条边界。

    逐段各自 round(target×fps) 时，8 段累计在第 7 段少 1 帧（2163 vs 2164），
    交付裁切后母带合成直接报 E_MASTER_FRAME_SHORTAGE。
    """

    TARGETS = [12.52, 12.526, 12.522, 13.174, 13.173, 12.603, 13.644, 9.438]
    FPS = 24

    def _postprocess(self, targets=None, fps=None):
        targets = list(targets if targets is not None else self.TARGETS)
        fps = fps or self.FPS
        cfg = {"defaults": {"fps": fps}, "output": {}}
        segments = [{"id": f"SEG{i:02d}", "seconds": t} for i, t in enumerate(targets, 1)]
        gbc.apply_time_budget(cfg, segments, {}, [])
        return cfg["postprocess"], segments

    def test_trim_frames_follow_cumulative_master_boundaries(self):
        post, segments = self._postprocess()
        budgets = [post["segments"][s["id"]]["trim_frames"] for s in segments]
        self.assertEqual(budgets, [300, 301, 301, 316, 316, 302, 328, 226])
        self.assertEqual(sum(budgets), round(sum(self.TARGETS) * self.FPS))

    def test_delivery_plan_total_equals_master_boundary(self):
        post, segments = self._postprocess()
        scenes = [{"id": s["id"]} for s in segments]
        plan = runner.delivery_trim_plan({"postprocess": post}, scenes)
        self.assertIsNotNone(plan)
        elapsed, previous = 0.0, 0
        for row, target in zip(plan["segments"], self.TARGETS):
            elapsed += target
            boundary = round(elapsed * self.FPS)
            self.assertEqual(row["frames"], boundary - previous)
            previous = boundary
        self.assertEqual(plan["frames"], round(sum(self.TARGETS) * self.FPS))


if __name__ == "__main__":
    unittest.main()