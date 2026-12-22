# -*- coding: utf-8 -*-
"""MV Director 2.0 M2.2: integer CFR boundaries and audio sample-rate handling."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import edit_plan as ed  # noqa: E402


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "media tools")
class MediaTimeBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def clip(self, name, fps="24", audio_rate="48000", video_filter=None, extra_in=None):
        out = self.root / name
        args = ["-f", "lavfi", "-i", "color=black:size=64x64:r=" + ("24" if video_filter else fps) + ":d=1"]
        if extra_in:
            args += extra_in
        args += ["-f", "lavfi", "-i", f"sine=duration=1:sample_rate={audio_rate}"]
        if video_filter:
            args += ["-vf", video_filter, "-r", fps]
        args += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)]
        ed.audio.ff(*args)
        return out

    def write_plan(self, fps, clips, audio="silent"):
        (self.root / "task/edit").mkdir(parents=True, exist_ok=True)
        for key, path in clips.items():
            (self.root / f"{key}.mp4").write_bytes(path.read_bytes())
        project = {
            "mode": "drama", "output": {"fps": fps},
            "scenes": [{"id": k, "file": f"{k}.mp4"} for k in clips],
        }
        plan = {"audio": audio, "cuts": [
            {"cut_id": f"C{i}", "source_job": k, "in_frame": 2, "out_frame": 14}
            for i, k in enumerate(clips)
        ]}
        (self.root / "project.json").write_text(json.dumps(project), encoding="utf-8")
        (self.root / ed.PLAN).write_text(json.dumps(plan), encoding="utf-8")

    def test_25fps_drama_native_keeps_44k1_audio_and_preserves_originals(self):
        rel = self.clip("a.mp4", fps="25", audio_rate="44100")
        self.write_plan(25, {"A": rel}, audio="native")
        spec = ed.compile_plan(self.root)
        ed.render(self.root, spec)
        result = ed.verify(self.root, spec)
        self.assertEqual(result["frames"], 12)
        audio_streams = [s for s in result["streams"] if s["codec_type"] == "audio"]
        self.assertEqual(len(audio_streams), 1)
        self.assertEqual(audio_streams[0]["sample_rate"], "48000")

    def test_29_97_is_rejected_with_explicit_actual_rate(self):
        rel = self.clip("ntsc.mp4", fps="30000/1001", audio_rate="48000")
        self.write_plan(30, {"A": rel})
        with self.assertRaisesRegex(ValueError, r"帧率不一致.*24/25/30.*30000/1001"):
            ed.compile_plan(self.root)

    def test_vfr_is_rejected(self):
        # concat a 24fps second and a 30fps second, then let ffmpeg produce VFR timestamps.
        a = self.clip("v24.mp4", fps="24")
        (self.root / "v30.mp4").unlink(missing_ok=True)
        ed.audio.ff("-f", "lavfi", "-i", "color=red:size=64x64:r=30:d=1",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", self.root / "v30.mp4")
        vfr = self.root / "vfr.mp4"
        ed.audio.ff("-i", str(a), "-i", str(self.root / "v30.mp4"), "-filter_complex",
                    "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-fps_mode", "vfr",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(vfr))
        info = next(s for s in ed.audio.probe(vfr) if s["codec_type"] == "video")
        self.assertNotEqual(info.get("r_frame_rate"), info.get("avg_frame_rate"))
        self.write_plan(24, {"A": vfr})
        with self.assertRaisesRegex(ValueError, r"VFR|帧率不一致"):
            ed.compile_plan(self.root)


if __name__ == "__main__":
    unittest.main()