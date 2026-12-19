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
        self.assertEqual(s["subtitles"][0][0], 13)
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
