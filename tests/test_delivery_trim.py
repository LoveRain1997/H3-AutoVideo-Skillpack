import json
from unittest.mock import patch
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
    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires ffmpeg")
    def test_merged_seam_uses_retained_frames_and_real_audio(self):
        import film_review as film
        import engine_request_evidence as evidence
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = root / "master.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:r=24:d=3",
                            "-f", "lavfi", "-i", "sine=frequency=700:duration=3", "-c:v", "libx264",
                            "-c:a", "aac", str(master)], check=True)
            ids = ["B", "A"]
            config = {"merged_file": master.name, "scenes": [{"id": sid, "seconds": 10} for sid in ids]}
            delivery = {"scope": "full", "expected_count": 2, "status": "merged", "selected": ids, "run_id": "r",
                        "file": master.name, "sha256": film._sha_file(master)}
            rows = [{"id": sid, "delivery_facts": {"frames": 36, "fps": "24/1"}} for sid in ids]
            manifest = {"run_id": "r", "delivery": delivery, "merged_file": master.name,
                        "config_sha256": evidence.config_fingerprint(root, config), "segments": rows}
            def write(rel, doc):
                (root / rel).parent.mkdir(exist_ok=True, parents=True)
                (root / rel).write_text(json.dumps(doc))
            write("task/last-run.json", {"delivery": delivery})
            write("project.json", config)
            write("runs/r/run.json", manifest)
            result = film.merged_seam_previews(root, "all")
            self.assertEqual(result["results"]["A"]["cut_s"], 1.5)
            self.assertTrue(result["results"]["A"]["has_audio"])
            self.assertEqual(film.probe(Path(result["results"]["A"]["file"]))["video"]["frames"], 48)
            manifest["trim"] = {"mode": "per_segment", "fps": 24,
                                "segments": [{"id": "B", "trim_frames": 12}, {"id": "A", "trim_frames": 60}]}
            write("runs/r/run.json", manifest)
            self.assertEqual(film.merged_seam_previews(root, "A")["results"]["A"]["clip_cut_s"], .5)
            manifest["trim"]["segments"][0]["trim_frames"] += 1
            write("runs/r/run.json", manifest)
            with self.assertRaises(ValueError):
                film.merged_seam_previews(root, "A")
            master.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "合片已变更"):
                film.merged_seam_previews(root, "A")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires ffmpeg")
    def test_precut_guide_uses_local_clock_and_rejects_excess(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "cut.mp4", Path(tmp) / "out.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:r=24:d=2",
                            "-c:v", "libx264", str(src)], check=True)
            runner.prepare_guide([src], out, width=64, height=64, frames=48)
            self.assertEqual(runner.tela_probe_video(out)[1], 48)
            with patch.object(runner, "tela_probe_video", return_value=(24, 241, False)), \
                    patch.object(runner, "fail", side_effect=ValueError):
                with self.assertRaises(ValueError):
                    runner.prepare_guide([src], out, frames=48)

    def test_drama_defaults_to_native_duration(self):
        cfg = {"mode": "drama", "postprocess": {"trim_to_target": False}}
        gbc.apply_time_budget(cfg, [{"id": "J01", "seconds": 20}], {}, [])
        budget = cfg["postprocess"]["segments"]["J01"]
        self.assertIsNone(budget["trim_frames"])
        self.assertIsNone(budget["delivered_seconds"])
        self.assertEqual(budget["generation_frames"], 481)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires ffmpeg")
    def test_episode_frames_and_review_binding(self):
        import review_receipt as rr
        with tempfile.TemporaryDirectory() as tmp, patch.object(runner, "BASE", Path(tmp).resolve()):
            root = runner.BASE
            master = root / "merged.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:r=24:d=40",
                            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=40",
                            "-c:v", "libx264", "-c:a", "aac", str(master)], check=True)
            groups = {"EP01": ["J01", "J02", "J03"], "EP02": ["J04", "J05", "J06"]}
            seconds_by_id = dict(zip([j for jobs in groups.values() for j in jobs], [6, 7, 7, 6, 7, 7]))
            scenes = []
            for jid, seconds in seconds_by_id.items():
                segment = root / "segments" / f"{jid}.mp4"
                segment.parent.mkdir(parents=True, exist_ok=True)
                segment.write_bytes(b"placeholder")
                scenes.append({"id": jid, "seconds": seconds, "file": f"segments/{jid}.mp4"})
            cfg = {"mode": "drama", "scenes": scenes}
            gbc.apply_time_budget(cfg, scenes, {}, [])
            real_probe = runner.tela_probe_video
            def probe(path):
                p = Path(path)
                if p.parent == root / "segments" and p.name in {f"{j}.mp4" for j in seconds_by_id}:
                    jid = p.stem
                    return (24, int(round(seconds_by_id[jid] * 24)), True)
                return real_probe(path)
            with patch.object(runner, "tela_probe_video", side_effect=probe):
                rows = runner.export_episodes(master, groups, cfg)
            self.assertEqual([x["start_frame"] for x in rows], [0, 480])
            for row in rows:
                self.assertEqual(runner.tela_probe_video(root / row["file"]), (24, 480, True))
            (root / "task/drama").mkdir(parents=True)
            plan = {"scenes": [{"episode_id": eid, "jobs": [{"job_id": j} for j in jobs],
                                "starting_state": {"continuity": {"prop": "cup"}},
                                "ending_state": {"continuity": {"prop": "cup"}}} for eid, jobs in groups.items()]}
            (root / "task/drama/drama-plan.json").write_text(json.dumps(plan))
            delivery = {"scope": "full", "status": "merged", "file": master.name,
                        "sha256": runner.sha256_file(master), "episodes": rows}
            (root / "task/last-run.json").write_text(json.dumps({"delivery": delivery}))
            def check(files):
                rr.write_receipt(root, reviewer="fixture", artifacts=files)
                return rr.delivery_review_errors(root, rr.inspect_review_state(root))
            self.assertEqual(len(check([master.name])), 2)
            self.assertEqual(check([master.name] + [row["file"] for row in rows]), [])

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

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires ffmpeg")
    def test_music_master_trim_can_skip_dialogue_audio_guard(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "music_tail.mp4"
            subprocess.run([
                "ffmpeg", "-v", "error", "-y",
                "-f", "lavfi", "-i", "testsrc2=s=64x64:r=24:d=2",
                "-f", "lavfi", "-i",
                "sine=frequency=440:sample_rate=48000:duration=0.5,apad=pad_dur=1.5",
                "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                str(src),
            ], check=True, capture_output=True, text=True)
            plan = {"fps": 24, "frames": 12, "segments": [
                {"id": "SEG01", "frames": 12, "generation_frames": 48}]}
            # Music-only tail without speech-window metadata is not guessed to be dialogue.
            runner.trim_delivery_segments([src], plan, root / "music_unflagged")
            dialogue_plan = {"fps": 24, "frames": 12, "segments": [
                {"id": "SEG01", "frames": 12, "generation_frames": 48,
                 "speech_windows": [[0.0, 1.0]]}]}
            with self.assertRaises(RuntimeError):
                runner.trim_delivery_segments([src], dialogue_plan, root / "guarded")
            trimmed = runner.trim_delivery_segments(
                [src], plan, root / "music", guard_audio_cut=False)
            self.assertEqual(runner.tela_probe_video(trimmed[0])[1], 12)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires ffmpeg")
    def test_trim_preserves_fractional_frame_boundary_for_master(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "source.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=64x64:r=24:d=12.958",
                            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=12.32",
                            "-c:v", "libx264", "-c:a", "aac", str(src)], check=True)
            clip = runner._trim_video_to_frames(src, Path(td) / "trim.mp4", 296, 24)
            streams, _ = runner._merge_streams(clip)
            video = next(s for s in streams if s["codec_type"] == "video")
            self.assertAlmostEqual(float(video["duration"]), 296 / 24, delta=1e-5)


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
        cfg = {"defaults": {"fps": fps}, "output": {}, "postprocess": {"trim_to_target": True}}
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
