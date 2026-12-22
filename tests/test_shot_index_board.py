import hashlib
import importlib.util
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import shot_index_board as sib  # noqa: E402


def write_png(path, width, height, rgb=(120, 140, 160)):
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n"
                     + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw))
                     + chunk(b"IEND", b""))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class ShotIndexBoardTests(unittest.TestCase):
    def test_timecode_roundtrip(self):
        self.assertEqual(sib.parse_timecode("01:05"), 65.0)
        self.assertEqual(sib.parse_timecode("1:02:03.5"), 3723.5)
        with self.assertRaises(ValueError):
            sib.parse_timecode("abc")

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
    def test_build_board_pages_with_chapter_header_shot_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            for name, color in (("f01", (10, 20, 30)), ("f02", (40, 50, 60)), ("f03", (70, 80, 90))):
                write_png(root / "review/frames" / f"{name}.png", 320, 180, color)
            index = {
                "schema": "shot-index/v1",
                "title": "测试片",
                "chapters": [
                    {"title": "城市遇袭", "shots": [
                        {"no": "01", "name": "巨兽登场", "timecode": "00:03",
                         "source_take": "shot 0001 take 002", "frame_file": "review/frames/f01.png"},
                        {"no": "02", "name": "机甲升空", "timecode": "00:12",
                         "source_take": "shot 0002 take 001", "frame_file": "review/frames/f02.png"},
                        {"no": "03", "name": "热束横扫", "time": 20.0,
                         "source_take": "shot 0003 take 004", "frame_file": "review/frames/f03.png"},
                    ]},
                    {"title": "终局", "shots": [
                        {"no": "04", "name": "收束", "timecode": "01:02:03",
                         "source_take": "shot 0004 take 001", "frame_file": "review/frames/f01.png"},
                    ]},
                ],
            }
            index_path = root / "task/shot-index.json"
            index_path.parent.mkdir(parents=True, exist_ok=True)
            index_path.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
            out = root / "review/shot-index"
            manifest_path = sib.build_board(root, index_path, out, per_page=2, columns=2)
            self.assertEqual(manifest_path, out / "board.json")
            doc = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(doc["schema"], "shot-index-board/v1")
            self.assertEqual(doc["title"], "测试片")
            self.assertEqual([p["page"] for p in doc["pages"]], [1, 2, 3])
            self.assertEqual([p["file"] for p in doc["pages"]],
                             ["board-01.png", "board-02.png", "board-03.png"])
            self.assertEqual([(p["chapter"], p["page_in_chapter"], p["pages_in_chapter"]) for p in doc["pages"]],
                             [("城市遇袭", 1, 2), ("城市遇袭", 2, 2), ("终局", 1, 1)])
            first = doc["pages"][0]
            self.assertEqual(first["sha256"], sha(out / "board-01.png"))
            self.assertGreaterEqual(first["width"], 256)
            self.assertGreaterEqual(first["height"], 256)
            self.assertEqual([s["no"] for s in first["shots"]], ["01", "02"])
            self.assertEqual(first["shots"][0]["source_take"], "shot 0001 take 002")
            self.assertEqual(first["shots"][0]["frame_sha256"], sha(root / "review/frames/f01.png"))
            # timecode is derived from numeric time when absent
            self.assertEqual(doc["pages"][1]["shots"][0]["timecode"], "00:20")
            self.assertEqual(doc["pages"][2]["shots"][0]["timecode"], "01:02:03")
            # refuses to overwrite an existing output directory
            with self.assertRaises(FileExistsError):
                sib.build_board(root, index_path, out, per_page=2, columns=2)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
    def test_rejects_bad_schema_and_missing_frame_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bad = root / "bad.json"
            bad.write_text(json.dumps({"schema": "other/v1", "chapters": []}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "schema"):
                sib.load_index(bad)
            missing = {
                "schema": "shot-index/v1", "title": "T",
                "chapters": [{"title": "C", "shots": [
                    {"no": "01", "name": "A", "frame_file": "review/frames/missing.png"}]}],
            }
            p = root / "missing.json"
            p.write_text(json.dumps(missing, ensure_ascii=False), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "frame_file missing"):
                sib.build_board(root, p, root / "out", per_page=2, columns=2)
            no_time = {
                "schema": "shot-index/v1", "title": "T",
                "chapters": [{"title": "C", "shots": [
                    {"no": "01", "name": "A", "file": "segments/S01.mp4"}]}],
            }
            p2 = root / "no_time.json"
            p2.write_text(json.dumps(no_time, ensure_ascii=False), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "time or timecode"):
                sib.build_board(root, p2, root / "out2", per_page=2, columns=2)


if __name__ == "__main__":
    unittest.main()