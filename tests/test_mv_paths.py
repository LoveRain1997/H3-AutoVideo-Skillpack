# -*- coding: utf-8 -*-
"""MV Director 2.0 M2.4: paths, Unicode/spaces/long paths, traversal and CLI failures."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import audio_production as audio  # noqa: E402
import edit_plan as ed  # noqa: E402


class PathSafetyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "中文 工程 目录"
        self.root.mkdir()

    def test_unicode_space_and_forward_slash_paths_stay_inside_root(self):
        rel = "audio/cuts/歌 曲 名.wav"
        target = audio.local(self.root, rel)
        self.assertTrue(target.is_relative_to(self.root.resolve()))
        self.assertEqual(target.name, "歌 曲 名.wav")
        # Windows separators in logical input are accepted on Windows; on POSIX a
        # backslash is a literal filename character but still cannot escape the root.
        backslash = audio.local(self.root, "audio\\cuts\\a.wav")
        self.assertTrue(backslash.is_relative_to(self.root.resolve()))

    def test_traversal_absolute_and_symlink_escape_are_rejected(self):
        bad = ["../outside.mp4", "audio/../../outside.mp4",
               "/etc/passwd" if os.name != "nt" else "C:\\Windows\\win.ini"]
        if os.name == "nt":
            bad += ["..\\outside.mp4", "audio\\..\\..\\outside.mp4"]
        else:
            # POSIX treats backslash as a literal character: it stays inside root.
            inside = audio.local(self.root, "..\\outside.mp4")
            self.assertTrue(inside.is_relative_to(self.root.resolve()))
        for bad_path in bad:
            with self.assertRaises(ValueError, msg=bad_path):
                audio.local(self.root, bad_path)
        outside = Path(self.tmp.name) / "outside_dir"
        outside.mkdir()
        link_name = "link-out"
        link = self.root / link_name
        try:
            os.symlink(outside, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            if os.name != "nt":
                self.skipTest("symlink creation not permitted")
            # Windows without symlink privilege can still prove redirect rejection
            # with a directory junction, which os.symlink cannot create.
            link_name = "junction-out"
            link = self.root / link_name
            made = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
                capture_output=True, text=True,
            )
            if made.returncode != 0:
                self.skipTest("symlink/junction creation not permitted")
            self.addCleanup(
                lambda: subprocess.run(["cmd", "/c", "rmdir", str(link)],
                                       capture_output=True)
            )
        with self.assertRaises(ValueError):
            audio.local(self.root, f"{link_name}/evil.mp4")

    def test_long_nested_path_is_resolved(self):
        parts = [f"长目录 {i:02d} segment" for i in range(15)] + ["文件 名称.wav"]
        rel = "/".join(parts)
        target = audio.local(self.root, rel)
        self.assertTrue(target.is_relative_to(self.root.resolve()))
        self.assertEqual(target.name, "文件 名称.wav")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "media tools")
class ExceptionMediaTests(unittest.TestCase):
    def test_ffmpeg_and_ffprobe_failures_are_explicit_nonzero(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "带 空格 目录"
            root.mkdir()
            out = root / "bad output.mp4"
            with self.assertRaises(subprocess.CalledProcessError):
                audio.ff("-f", "no-such-demuxer", "-i", "missing", str(out))
            junk = root / "junk with space.mp4"
            junk.write_bytes(b"not a media file")
            with self.assertRaises((subprocess.CalledProcessError, ValueError, json.JSONDecodeError)):
                audio.probe(junk)
            # A valid command still accepts paths containing spaces.
            good = root / "good clip.mp4"
            audio.ff("-f", "lavfi", "-i", "color=black:size=32x32:r=24:d=0.5",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p", str(good))
            self.assertTrue(good.is_file())
            streams = audio.probe(good)
            self.assertTrue(any(s["codec_type"] == "video" for s in streams))

    def test_edit_plan_cli_rejects_traversal_with_exit_code_and_keeps_temp_isolated(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "组合 工程"
            (root / "task/edit").mkdir(parents=True)
            # outside file exists, but referenced through traversal and must never be read
            Path(td, "outside.mp4").write_bytes(b"x" * 2048)
            (root / "project.json").write_text(json.dumps({
                "mode": "dance", "output": {"fps": 24},
                "scenes": [{"id": "A", "file": "../outside.mp4"}],
            }), encoding="utf-8")
            (root / "task/edit/edit-plan.json").write_text(json.dumps({
                "audio": "silent",
                "cuts": [{"cut_id": "C1", "source_job": "A", "in_frame": 0, "out_frame": 12}],
            }), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", str(ROOT / "scripts/h3av.py"),
                 "edit", "check", "--project", str(root)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("BLOCKED edit:", proc.stderr)
            self.assertIn("路径越界", proc.stderr)
            self.assertFalse((root / "output").exists())
            # Invalid CLI arguments are nonzero too (argparse exit 2), never silent success.
            bad_cli = subprocess.run(
                [sys.executable, str(ROOT / "scripts/h3av.py"),
                 "edit", "bogus", "--project", str(root)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
            )
            self.assertNotEqual(bad_cli.returncode, 0)


if __name__ == "__main__":
    unittest.main()