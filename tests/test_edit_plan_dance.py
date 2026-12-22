# -*- coding: utf-8 -*-
"""MV Director 2.0 M2.1: edit_plan supports dance full_music_mv with master audio."""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import edit_plan as ed  # noqa: E402


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "media tools")
class DanceEditPlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "task/edit").mkdir(parents=True)
        self.scenes = []
        for key, color in zip("AB", ["red", "blue"]):
            ed.audio.ff(
                "-f", "lavfi", "-i", f"color={color}:size=64x64:r=24:d=1",
                "-f", "lavfi", "-i", "sine=duration=1",
                "-c:v", "libx264", "-c:a", "aac", self.root / f"{key}.mp4",
            )
            self.scenes.append({"id": key, "file": f"{key}.mp4"})
        ed.audio.ff(
            "-f", "lavfi", "-i", "color=black:size=64x64:r=24:d=2",
            "-f", "lavfi", "-i", "sine=duration=2",
            "-c:v", "libx264", "-c:a", "aac", self.root / "master.mp4",
        )
        self.project = {"mode": "dance", "merged_file": "master.mp4",
                        "output": {"fps": 24}, "scenes": self.scenes}
        self.plan = {"cuts": [{"cut_id": f"C{i}", "source_job": k, "in_frame": 2, "out_frame": 14}
                              for i, k in enumerate("BAB")]}
        self.save()

    def save(self):
        (self.root / "project.json").write_text(json.dumps(self.project), encoding="utf-8")
        (self.root / ed.PLAN).write_text(json.dumps(self.plan), encoding="utf-8")

    def test_default_master_audio_and_originals_immutable(self):
        before = {p.name: sha(p) for p in [self.root / "A.mp4", self.root / "B.mp4", self.root / "master.mp4"]}
        spec = ed.compile_plan(self.root)
        self.assertEqual(spec["audio"], "master")
        self.assertEqual(spec["audio_source"]["file"], "master.mp4")
        ed.render(self.root, spec)
        result = ed.verify(self.root, spec)
        self.assertEqual(result["frames"], 36)
        self.assertEqual({p.name: sha(p) for p in [self.root / "A.mp4", self.root / "B.mp4", self.root / "master.mp4"]}, before)
        self.assertEqual(ed.compile_plan(self.root), spec)

    def test_silent_and_invalid_audio_modes(self):
        self.plan["audio"] = "silent"
        self.save()
        spec = ed.compile_plan(self.root)
        self.assertEqual(spec["audio"], "silent")
        ed.render(self.root, spec)
        result = ed.verify(self.root, spec)
        self.assertEqual(result["frames"], 36)

        self.plan["audio"] = "native"
        self.save()
        with self.assertRaisesRegex(ValueError, "master 或 silent"):
            ed.compile_plan(self.root)

    def test_short_master_rejected(self):
        (self.root / "master.mp4").unlink()
        ed.audio.ff(
            "-f", "lavfi", "-i", "color=black:size=64x64:r=24:d=0.5",
            "-f", "lavfi", "-i", "sine=duration=0.5",
            "-c:v", "libx264", "-c:a", "aac", self.root / "master.mp4",
        )
        with self.assertRaisesRegex(ValueError, "音乐母带过短"):
            ed.compile_plan(self.root)


if __name__ == "__main__":
    unittest.main()
