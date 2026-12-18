import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build_drama_job_context as compiler


class Direction(unittest.TestCase):
    def test_style_round_trip(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plan = root / "task/drama/drama-plan.json"
            plan.parent.mkdir(parents=True)
            original = json.dumps(dict(episode_engine={"style_brief": "表演克制"},
                scenes=[dict(scene_id="S", jobs=[dict(job_id="A", shot_refs=["X"], duration_seconds=2)],
                             shots=[dict(shot_id="X")])])).encode()
            plan.write_bytes(original)

            def edit(action, **fields):
                return json.loads(subprocess.check_output([sys.executable, "-B", "-X", "utf8",
                    str(ROOT/"scripts/h3av.py"), "project", "edit", temp, "--job", "A", "--json"],
                    input=json.dumps(dict(key="rhythm_preference", action=action, **fields)).encode()))

            def context():
                out = root/"ctx.json"
                self.assertEqual(compiler.main([str(plan), "--job", "A", "--out", str(out)]), 0)
                return json.loads(out.read_bytes())["director_style"]

            self.assertEqual(context()["rhythm_preference"], "payoff")
            info = edit("read")
            self.assertEqual(len(info["options"]), 5)
            fields = dict(value="电影叙事", revision=info["revision"])
            preview = edit("preview", **fields)
            self.assertEqual(plan.read_bytes(), original)
            saved = edit("save", preview=preview["preview"], **fields)
            self.assertEqual(context()["rhythm_preference"], "cinema")
            self.assertEqual(context()["style_brief"], "表演克制")
            edit("undo", revision=saved["revision"], before=saved["before"])
            self.assertEqual(plan.read_bytes(), original)

    def test_legacy_and_schema(self):
        opts = compiler.rhythm_options()
        schema = json.loads((ROOT/"schemas/drama-plan-v2.schema.json").read_bytes())
        field = schema["properties"]["episode_engine"]["properties"]["rhythm_preference"]
        self.assertEqual(field["default"], opts["default"])
        self.assertEqual(set(field["enum"]), set(opts["legacy"]) | {v["key"] for v in opts["options"]})
        for key in field["enum"]:
            self.assertEqual(compiler.director_style({"episode_engine":{"rhythm_preference":key}})["rhythm_preference"], key)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
    def test_board(self):
        from storyboard_preview import grid
        from PIL import Image
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            frames = [root/f"{i}.png" for i in range(9)]
            for i, path in enumerate(frames):
                Image.new("RGB", (32, 16), (i,0,0)).save(path)
            with Image.open(grid(frames, root/"board", 3)) as image:
                self.assertEqual(image.size, (96,48))
                self.assertEqual([image.getpixel((i%3*32,i//3*16))[0] for i in range(9)], list(range(9)))
            with self.assertRaises(FileExistsError):
                grid(frames, root/"board", 3)
