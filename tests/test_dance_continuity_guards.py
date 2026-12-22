# -*- coding: utf-8 -*-
"""Dance continuity guards: phrase-safe Job boundaries and pose-reference cap."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "tests"))

import dance_jobs  # noqa: E402
import storyboard_preview as sp  # noqa: E402
from test_storyboard_preview import make_project, sha, write_png  # noqa: E402


class PhraseBoundaryTests(unittest.TestCase):
    def test_job_boundary_cannot_split_one_dance_phrase(self):
        board = {"segments": [{
            "id": "SEG01", "seconds": 4,
            "shots": [
                {"id": "SEG01-SH01", "start": 0, "end": 2, "dance_phrase_id": "P1"},
                {"id": "SEG01-SH02", "start": 2, "end": 4, "dance_phrase_id": "P1"},
            ],
            "jobs": [
                {"id": "SEG01-J01", "shots": ["SEG01-SH01"]},
                {"id": "SEG01-J02", "shots": ["SEG01-SH02"]},
            ],
        }]}
        with self.assertRaises(dance_jobs.DanceJobsError) as ctx:
            dance_jobs.jobs_for_storyboard(board)
        self.assertIn("dance_phrase_id", str(ctx.exception))
        self.assertIn("SEG01-J01", str(ctx.exception))

    def test_job_boundary_at_phrase_break_is_allowed(self):
        board = {"segments": [{
            "id": "SEG01", "seconds": 4,
            "shots": [
                {"id": "SEG01-SH01", "start": 0, "end": 2, "dance_phrase_id": "P1"},
                {"id": "SEG01-SH02", "start": 2, "end": 4, "dance_phrase_id": "P2"},
            ],
            "jobs": [
                {"id": "SEG01-J01", "shots": ["SEG01-SH01"]},
                {"id": "SEG01-J02", "shots": ["SEG01-SH02"]},
            ],
        }]}
        jobs = dance_jobs.jobs_for_storyboard(board)
        self.assertEqual([j["id"] for j in jobs], ["SEG01-J01", "SEG01-J02"])


class KeyframePoseCapTests(unittest.TestCase):
    def test_only_first_keyframe_in_a_job_carries_pose_structure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            project["mode"] = "dance"
            project["scenes"] = project["scenes"][:1]
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2),
                                                encoding="utf-8")
            (root / "task/art-direction.json").write_text(json.dumps({
                "style_brief": "test style",
                "previsualization": {"policy": "required", "reason": "two keyframes",
                                     "keyframe_shots": ["S01-SH01", "S01-SH02"]}}, ensure_ascii=False),
                encoding="utf-8")
            (root / "task/storyboard.json").write_text(json.dumps({"segments": [{
                "id": "S01", "shots": [
                    {"id": "S01-SH01"}, {"id": "S01-SH02", "shot_id": "SHOT-01-B"}]}]},
                ensure_ascii=False), encoding="utf-8")
            draft = root / "previews/storyboard/draft01"
            renders = root / "previews/storyboard/render01"
            out = root / "previews/storyboard/pack01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            for index, (name, packet) in enumerate(rows):
                stem = name.replace(".json", "")
                child = renders / stem
                child.mkdir(parents=True, exist_ok=True)
                (child / "source.json").write_text(json.dumps(packet, ensure_ascii=False),
                                                   encoding="utf-8")
                image = child / "still.png"
                write_png(image, 256, 256, (40 + index, 80, 120))
                (child / "preview-run.json").write_text(json.dumps({
                    "purpose": "preview_only", "seed": 336, "aspect_ratio": "9:16",
                    "workflow_sha256": "0" * 64, "image_prompt_sha256": "0" * 64,
                    "runtime_preview_substitutions": [],
                    "images": [{"file": "still.png", "sha256": sha(image)}],
                }), encoding="utf-8")
            pack_path = sp.pack(root, project, draft, renders, out)
            with mock.patch.object(sp, "_confirm_review", return_value=True):
                target = sp.approve(root, pack_path, "user", "checked both keyframe stills")
            doc = json.loads(target.read_text(encoding="utf-8"))
            bindings = doc.get("keyframe_bindings") or []
            self.assertEqual(len(bindings), 2)
            self.assertTrue(bindings[0]["pose_reference"])
            self.assertEqual(bindings[0]["reference_mode"], "pose_structure")
            self.assertFalse(bindings[1]["pose_reference"])
            self.assertEqual(bindings[1]["reference_mode"], "composition_only")
            refmap = json.loads((root / "task/reference-map.json").read_text(encoding="utf-8"))
            by_asset = {a["asset_id"]: a for a in refmap["assets"]}
            first = by_asset[bindings[0]["asset_id"]]
            second = by_asset[bindings[1]["asset_id"]]
            self.assertEqual(first["role"], "pose_structure")
            self.assertIn("pose", first["controls"])
            self.assertEqual(second["role"], "camera_composition")
            self.assertEqual(second["controls"], ["composition"])
            self.assertEqual(second["reference_mode"], "composition_only")


if __name__ == "__main__":
    unittest.main()