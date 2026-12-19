import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import edit_plan as ed


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "media tools")
class Edit(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        (self.root / "task/edit").mkdir(parents=True)
        scenes = []
        for k, color in zip("AB", ["red", "blue"]):
            ed.audio.ff(
                "-f",
                "lavfi",
                "-i",
                f"color={color}:size=64x64:r=24:d=1",
                "-f",
                "lavfi",
                "-i",
                "sine=duration=1",
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                self.root / f"{k}.mp4",
            )
            scenes.append(dict(id=k, file=f"{k}.mp4"))
        (self.root / "project.json").write_text(
            json.dumps(dict(mode="drama", output=dict(fps=24), scenes=scenes))
        )
        self.plan = dict(
            cuts=[
                dict(cut_id=f"C{i}", source_job=k, in_frame=2, out_frame=14)
                for i, k in enumerate("BAB")
            ],
            subtitles=[dict(cut_id="C1", in_frame=3, out_frame=12, text="test")],
        )
        self.save()

    def save(self):
        (self.root / ed.PLAN).write_text(json.dumps(self.plan))

    def test_delivery(self):
        s = ed.compile_plan(self.root)
        self.assertEqual(ed.subtitle_cues(self.root, s)[0][0], 13)
        ed.render(self.root, s)
        result = ed.verify(self.root, s)
        self.assertEqual(result["frames"], 36)
        self.assertEqual(len(result["cut_facts"]), 2)
        self.assertGreater(result["cut_facts"][0]["rms_before"], 0)
        ed.validate(self.root, s)
        self.plan["cuts"][0]["out_frame"] = 10
        self.save()
        with self.assertRaises(ValueError):
            ed.validate(self.root, ed.compile_plan(self.root))

    def test_take(self):
        path = self.root / "alt.mp4"
        shutil.copyfile(self.root / "A.mp4", path)
        self.plan["takes"] = {
            "B": {"file": "alt.mp4", "sha256": ed.sha(path), "reason": "reaction"}
        }
        self.plan["cuts"][0]["brightness"] = 0.05
        self.save()
        spec = ed.compile_plan(self.root)
        self.assertEqual(spec["sources"]["B"]["file"], "alt.mp4")
        ed.render(self.root, spec)
        ed.verify(self.root, spec)
        path.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            ed.compile_plan(self.root)

    def test_subtitles_explicit_only(self):
        from runner import run_all
        import subtitle_delivery as sub

        for flags in ({}, {"subtitles": True}, {"subtitles": False}):
            cfg = dict(mode="drama", features=flags)
            self.assertFalse(run_all.subtitle_enabled(cfg))
            self.assertFalse(run_all.resolve_features(cfg, "drama")["subtitles"])
        self.assertTrue(
            run_all.subtitle_enabled(dict(mode="dance", features={"subtitles": True}))
        )
        spec = ed.compile_plan(self.root)
        ed.render(self.root, spec)
        ed.verify(self.root, spec)
        master = self.root / ed.OUTPUT
        before = ed.sha(master)
        self.assertFalse(
            any(s["codec_type"] == "subtitle" for s in ed.audio.probe(master))
        )
        for mode, ext in [("sidecar", ".srt"), ("soft", ".mp4"), ("burn", ".mp4")]:
            target = self.root / (mode + ext)
            self.assertEqual(
                sub.main([mode, "--project", str(self.root), "--out", str(target)]), 0
            )
            self.assertTrue(target.is_file())
        self.assertEqual(ed.sha(master), before)
        self.plan["subtitles"][0]["out_frame"] = 999
        self.save()
        ed.validate(self.root, ed.compile_plan(self.root))
        with self.assertRaises(ValueError):
            ed.subtitle_cues(self.root, spec)
        self.assertIn("00:00:00,542", (self.root / "sidecar.srt").read_text())
        source = self.root / "中文.srt"
        source.write_bytes("1\n00:00:00,050 --> 00:00:01,000\n测试\n".encode("gb18030"))
        sub.deliver(master, source, "sidecar", self.root / "zh.srt", "gb18030")
        self.assertIn("测试", (self.root / "zh.srt").read_text(encoding="utf8"))
        with self.assertRaises(ValueError):
            sub.deliver(master, source, "burn", master)
        source.write_text("1\n00:00:00,050 --> 00:00:05,000\nlate\n")
        with self.assertRaises(ValueError):
            sub.deliver(master, source, "soft", self.root / "late.mp4")

    def test_ass_delivery(self):
        import subtitle_delivery as sub
        import subprocess
        from runner import run_all

        source = self.root / "clean.mp4"
        ed.audio.ff(
            "-f",
            "lavfi",
            "-i",
            "color=black:s=360x640:r=24:d=2",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=2",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            source,
        )
        _, ass = run_all.write_subtitle_files(
            [dict(start=0.25, end=1.75, text="你为什么要救他？")], self.root, 360, 640
        )

        def stream_hash(path, stream):
            return subprocess.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    str(path),
                    "-map",
                    stream,
                    "-c",
                    "copy",
                    "-f",
                    "hash",
                    "-",
                ]
            )

        for mode in ("sidecar", "soft", "burn"):
            out = self.root / (mode + (".ass" if mode == "sidecar" else ".mp4"))
            sub.deliver(source, ass, mode, out)
            if mode == "sidecar":
                self.assertEqual(
                    out.read_text(encoding="utf8"), ass.read_text(encoding="utf8")
                )
            else:
                self.assertEqual(stream_hash(source, "0:a"), stream_hash(out, "0:a"))
                self.assertEqual(
                    stream_hash(source, "0:v") == stream_hash(out, "0:v"),
                    mode == "soft",
                )
                if mode == "burn":
                    pixels = subprocess.check_output(
                        [
                            "ffmpeg",
                            "-v",
                            "error",
                            "-ss",
                            "1",
                            "-i",
                            str(out),
                            "-frames:v",
                            "1",
                            "-pix_fmt",
                            "gray",
                            "-f",
                            "rawvideo",
                            "-",
                        ]
                    )
                    self.assertGreater(max(pixels), 150)

    def test_invalid(self):
        self.plan["cuts"][0]["in_frame"] = -1
        self.save()
        with self.assertRaises(ValueError):
            ed.compile_plan(self.root)

    def test_voice(self):
        mix = dict(
            jobs={"A": [0, 48000]},
            peak_limit=0.89,
            cues=[dict(scene="S", event="D", kind="dialogue", start=100, end=12000)],
        )
        cuts = [dict(job="A", start=1, end=24, at=0)]
        with self.assertRaises(ValueError):
            ed.remap(mix, cuts, 24, 23, {})
        self.assertEqual(
            ed.remap(mix, cuts, 24, 23, {"S/D": [2]})["cues"][0]["start"], 4000
        )
