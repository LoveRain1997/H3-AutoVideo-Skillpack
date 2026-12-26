# -*- coding: utf-8 -*-
"""P2: local infinite storyboard canvas, candidate selection and local rework requests."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import storyboard_canvas  # noqa: E402
import storyboard_preview as sp  # noqa: E402


def write_json(path: Path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def make_project(root: Path):
    (root / "prompts").mkdir(parents=True, exist_ok=True)
    (root / "prompts/seg01-j01.md").write_text(
        "detailed_description:\n[Shot 1] 舞者站立。\n", encoding="utf-8")
    (root / "prompts/seg01-j02.md").write_text(
        "detailed_description:\n[Shot 1] 舞者转身。\n", encoding="utf-8")
    board = {
        "schema": "storyboard/v1",
        "segments": [{
            "id": "SEG01", "seconds": 4,
            "shots": [
                {"id": "SEG01-SH01", "start": 0, "end": 2,
                 "subject": "舞者", "start_state": "站", "end_state": "转"},
                {"id": "SEG01-SH02", "start": 2, "end": 4,
                 "subject": "舞者", "start_state": "转", "end_state": "回头",
                 "transition_in": "cut", "transition_note": "硬切"},
            ],
            "jobs": [
                {"id": "SEG01-J01", "shots": ["SEG01-SH01"]},
                {"id": "SEG01-J02", "shots": ["SEG01-SH02"]},
            ],
        }],
    }
    write_json(root / "task/storyboard.json", board)
    write_json(root / "project.json", {"mode": "dance", "scenes": [
        {"id": "SEG01-J01", "seconds": 2, "prompt": "detailed_description:\n[Shot 1] 舞者站立。\n"},
        {"id": "SEG01-J02", "seconds": 2, "prompt": "detailed_description:\n[Shot 1] 舞者转身。\n"},
    ]})
    renders = root / "previews/storyboard/production/renders"
    for key, files in (("SEG01-J01-shot01", ("a.png", "b.png")),
                       ("SEG01-J02-shot01", ("c.png",))):
        child = renders / key
        child.mkdir(parents=True, exist_ok=True)
        images = []
        for name in files:
            path = child / name
            path.write_bytes(("bytes-" + key + name).encode("utf-8"))
            images.append({"file": name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        run = {"purpose": "preview_only", "images": images,
               "selected_candidate": {"file": files[0], "sha256": images[0]["sha256"],
                                      "index": 1, "candidates": len(files),
                                      "policy": "single_output"}}
        write_json(child / "preview-run.json", run)


class StoryboardCanvasTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Windows 临时目录可能落在 8.3 短路径下（如 RUNNER~1），而生产接口返回 resolve() 后的
        # 规范绝对路径（runneradmin）；统一用规范路径比较，避免同一条路径因写法不同判定不等。
        self.root = (Path(self.tmp.name) / "project").resolve()
        make_project(self.root)

    def test_canvas_html_embeds_cards_candidates_and_relative_images(self):
        result = storyboard_canvas.build_canvas(self.root)
        self.assertEqual(result["status"], "READY")
        html_path = Path(result["canvas"])
        self.assertTrue(html_path.is_file())
        self.assertEqual(html_path.parent, self.root / "previews/storyboard/review")
        text = html_path.read_text(encoding="utf-8")
        start = text.index('<script id="data" type="application/json">') + len(
            '<script id="data" type="application/json">')
        end = text.index("</script>", start)
        data = json.loads(text[start:end])
        self.assertEqual(data["schema"], "storyboard-canvas/v1")
        self.assertEqual(len(data["cards"]), 2)
        first = data["cards"][0]
        self.assertEqual(first["key"], "SEG01-J01-shot01")
        self.assertEqual(len(first["candidates"]), 2)
        self.assertTrue(first["display"]["url"].startswith("../production/renders/SEG01-J01-shot01/"))
        self.assertIn("Storyboard Canvas", text)
        # HTML references pan/zoom handlers and export selection schema.
        self.assertIn("pointerdown", text)
        self.assertIn("storyboard-selection/v1", text)
        self.assertNotIn("window.open", text)

    def test_apply_selection_switches_candidate_and_records_rework(self):
        selection = {
            "schema": "storyboard-selection/v1",
            "items": [
                {"key": "SEG01-J01-shot01", "decision": "select",
                 "file": "b.png",
                 "sha256": hashlib.sha256(
                     (self.root / "previews/storyboard/production/renders/SEG01-J01-shot01/b.png")
                     .read_bytes()).hexdigest()},
                {"key": "SEG01-J02-shot01", "decision": "rework",
                 "note": "转身幅度不够，重做这一镜"},
            ],
        }
        path = self.root / "previews/storyboard/review/storyboard-selection.json"
        write_json(path, selection)
        result = storyboard_canvas.apply_selection(self.root, path)
        self.assertEqual(result["status"], "APPLIED")
        self.assertEqual([x["key"] for x in result["selected"]], ["SEG01-J01-shot01"])
        self.assertEqual(result["rework"], ["SEG01-J02-shot01"])
        run = sp.read_json(self.root / "previews/storyboard/production/renders/SEG01-J01-shot01/preview-run.json")
        self.assertEqual(run["selected_candidate"]["file"], "b.png")
        self.assertEqual(run["selected_candidate"]["selected_by"], "storyboard_canvas")
        rework = json.loads(Path(result["rework_file"]).read_text(encoding="utf-8"))
        self.assertEqual(rework["schema"], "storyboard-rework/v1")
        self.assertEqual(rework["items"][0]["note"], "转身幅度不够，重做这一镜")
        self.assertIn("--invalidate SEG01-J02-shot01", result["rerender_hint"])

    def test_apply_selection_rejects_missing_or_mismatched_candidate(self):
        bad = self.root / "bad.json"
        write_json(bad, {"schema": "storyboard-selection/v1", "items": [
            {"key": "SEG01-J01-shot01", "decision": "select", "file": "a.png",
             "sha256": "0" * 64}]})
        with self.assertRaisesRegex(ValueError, "selection 中的候选哈希"):
            storyboard_canvas.apply_selection(self.root, bad)
        write_json(bad, {"schema": "storyboard-selection/v1", "items": [
            {"key": "SEG01-J01-shot01", "decision": "select", "file": "missing.png"}]})
        with self.assertRaisesRegex(ValueError, "不在该镜头候选列表"):
            storyboard_canvas.apply_selection(self.root, bad)
        write_json(bad, {"schema": "storyboard-selection/v1", "items": [
            {"key": "SEG01-J01-shot01", "decision": "select", "file": "../a.png"}]})
        with self.assertRaisesRegex(ValueError, "必须是候选文件名"):
            storyboard_canvas.apply_selection(self.root, bad)

    def test_cli_canvas_and_apply_selection(self):
        proc = subprocess.run(
            [sys.executable, str(REPO / "scripts/h3av.py"), "image",
             "--project", str(self.root), "canvas"],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        result = json.loads(proc.stdout)
        self.assertEqual(result["status"], "READY")
        selection = self.root / "sel.json"
        write_json(selection, {"schema": "storyboard-selection/v1", "items": []})
        proc = subprocess.run(
            [sys.executable, str(REPO / "scripts/h3av.py"), "image",
             "--project", str(self.root), "apply-selection", "--selection", str(selection)],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertEqual(json.loads(proc.stdout)["status"], "APPLIED")

    def test_cli_preview_accepts_invalidate_and_plans_without_engine(self):
        proc = subprocess.run(
            [sys.executable, str(REPO / "scripts/h3av.py"), "image",
             "--project", str(self.root), "preview", "--source", "still", "--invalidate", "SEG01-J01-shot01"],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        result = json.loads(proc.stdout)
        self.assertIn(result.get("action"), ("WRITE_STILL_PROMPTS", "AWAIT_IMAGE_AUTHORIZATION"))

if __name__ == "__main__":
    unittest.main()