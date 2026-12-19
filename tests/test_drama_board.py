import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import drama_board as board


class DirectorBoard(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / "task/drama").mkdir(parents=True)
        shutil.copyfile(
            ROOT / "examples/drama/drama-plan.example.json",
            self.root / board.binding.PLAN,
        )

    def test_unbuilt(self):
        data = board.collect(self.root)
        self.assertEqual([r["job"] for r in data["jobs"]], ["S01", "S02", "S03"])
        self.assertTrue(
            all(
                "缺原稿" in job["flags"] and job["compiled_inputs"] is None
                for job in data["jobs"]
            )
        )
        self.assertFalse((self.root / "project.json").exists())

    def test_preproduction_board(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow unavailable")
        stills = self.root / "stills"
        stills.mkdir()
        Image.new("RGB", (80, 100), "red").save(stills / "S01-shot01.png")
        out = self.root / "out"
        with patch.dict(
            os.environ,
            {"H3_BOARD_FONT": "msyh.ttc" if os.name == "nt" else "DejaVuSans.ttf"},
        ):
            board.font.cache_clear()
            self.addCleanup(board.font.cache_clear)
            self.assertEqual(board.generate(self.root, out, stills=stills), 1)
            result = json.loads((out / "board.json").read_bytes())
            self.assertEqual(result["jobs"][0]["shots"][0]["view"], "预演静帧")
            self.assertEqual(result["jobs"][1]["shots"][0]["view"], "构图层次示意")
            with Image.open(out / "board-01.png") as page:
                page.verify()
            with self.assertRaises(FileExistsError):
                board.generate(self.root, out)

    def test_outside_reference(self):
        with self.assertRaises(ValueError):
            board.local(self.root, "../other.png")
