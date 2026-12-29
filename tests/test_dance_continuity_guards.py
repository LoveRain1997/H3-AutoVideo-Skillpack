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
sys.path.insert(0, str(REPO / "dance-quality-system"))

import check_composition  # noqa: E402
import dance_jobs  # noqa: E402
import storyboard_preview as sp  # noqa: E402
from test_storyboard_preview import make_project, sha, write_png  # noqa: E402


class PhraseBoundaryTests(unittest.TestCase):
    def test_job_boundary_cannot_split_phrase_without_continuity_declaration(self):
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
        self.assertIn("先考虑用一个连续 Job", str(ctx.exception))

    def test_phrase_split_is_allowed_when_continuity_is_declared(self):
        board = {"segments": [{
            "id": "SEG01", "seconds": 4,
            "shots": [
                {"id": "SEG01-SH01", "start": 0, "end": 2, "dance_phrase_id": "P1"},
                {"id": "SEG01-SH02", "start": 2, "end": 4, "dance_phrase_id": "P1"},
            ],
            "jobs": [
                {"id": "SEG01-J01", "shots": ["SEG01-SH01"]},
                {"id": "SEG01-J02", "shots": ["SEG01-SH02"],
                 "continuity_mode": "same_shot_continuation",
                 "entry_preparation": {"method": "inherit_state"}},
            ],
        }]}
        jobs = dance_jobs.jobs_for_storyboard(board)
        self.assertEqual([j["id"] for j in jobs], ["SEG01-J01", "SEG01-J02"])
        self.assertEqual(jobs[1]["phrase_split_boundaries"][0]["phrase_id"], "P1")
        self.assertIn("entry_preparation", jobs[1]["phrase_split_boundaries"][0]["advisory"])

    def test_cross_segment_phrase_requires_continuity(self):
        board = {"segments": [
            {"id": "SEG01", "seconds": 4, "shots": [
                {"id": "SEG01-SH01", "start": 0, "end": 4, "dance_phrase_id": "P1"}]},
            {"id": "SEG02", "seconds": 4, "shots": [
                {"id": "SEG02-SH01", "start": 0, "end": 4, "dance_phrase_id": "P1"}]},
        ]}
        with self.assertRaises(dance_jobs.DanceJobsError) as ctx:
            dance_jobs.jobs_for_storyboard(board)
        self.assertIn("SEG01→SEG02", str(ctx.exception))
        board["segments"][1]["entry_preparation"] = {"method": "inherit_state"}
        jobs = dance_jobs.jobs_for_storyboard(board)
        self.assertEqual(len(jobs), 2)
        self.assertEqual(jobs[1]["phrase_split_boundaries"][0]["phrase_id"], "P1")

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
    def _approve_keyframes(self, root, previsualization):
        project = make_project(root)
        project["mode"] = "dance"
        project["scenes"] = project["scenes"][:1]
        (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2),
                                            encoding="utf-8")
        (root / "task/art-direction.json").write_text(json.dumps({
            "style_brief": "test style",
            "previsualization": dict({"policy": "keyframe_only", "reason": "two keyframes",
                                      "keyframe_shots": ["S01-SH01", "S01-SH02"]}, **previsualization)},
            ensure_ascii=False), encoding="utf-8")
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
        target = sp.approve(root, pack_path, "user", "checked both keyframe stills")
        doc = json.loads(target.read_text(encoding="utf-8"))
        refmap = json.loads((root / "task/reference-map.json").read_text(encoding="utf-8"))
        return doc.get("keyframe_bindings") or [], {a["asset_id"]: a for a in refmap["assets"]}

    def test_keyframes_default_to_composition_only(self):
        with tempfile.TemporaryDirectory() as temp:
            bindings, by_asset = self._approve_keyframes(Path(temp), {})
            self.assertEqual(len(bindings), 2)
            self.assertFalse(any(b["pose_reference"] for b in bindings))
            self.assertTrue(all(b["reference_mode"] == "composition_only" for b in bindings))
            self.assertTrue(all(by_asset[b["asset_id"]]["role"] == "camera_composition" for b in bindings))

    def test_director_can_explicitly_choose_a_later_pose_reference(self):
        with tempfile.TemporaryDirectory() as temp:
            bindings, by_asset = self._approve_keyframes(
                Path(temp), {"pose_reference_shots": ["S01-SH02"]})
            self.assertEqual(len(bindings), 2)
            self.assertFalse(bindings[0]["pose_reference"])
            self.assertEqual(bindings[0]["reference_mode"], "composition_only")
            self.assertTrue(bindings[1]["pose_reference"])
            self.assertEqual(bindings[1]["reference_mode"], "pose_structure")
            first = by_asset[bindings[0]["asset_id"]]
            second = by_asset[bindings[1]["asset_id"]]
            self.assertEqual(first["role"], "camera_composition")
            self.assertEqual(first["controls"], ["composition"])
            self.assertEqual(second["role"], "pose_structure")
            self.assertIn("pose", second["controls"])

    def test_pose_reference_must_be_a_selected_keyframe(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "task").mkdir(parents=True, exist_ok=True)
            (root / "task/art-direction.json").write_text(json.dumps({
                "previsualization": {"policy": "keyframe_only", "reason": "policy subset",
                                     "keyframe_shots": ["S01-SH01"],
                                     "pose_reference_shots": ["S01-SH02"]}}, ensure_ascii=False),
                encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "subset of keyframe_shots"):
                sp.dance_preview_policy(root)


class LibraryChainDurationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = REPO / "references/source-library/dance-motion-chain-h3-Rev1.14.md"
        cls.lines = check_composition.load_library(cls.library)
        entries, _problems, _counts = check_composition.build_registry(
            cls.lines, check_composition.CATALOG_DIR)
        cls.entries = entries
        cls.reg = check_composition.Registry(entries)
        cls.example = json.loads(
            (REPO / "dance-quality-system/examples/segment-01.composition.json").read_text(encoding="utf-8"))

    def _example_with_k41(self, end):
        comp = json.loads(json.dumps(self.example))
        motion = comp["segments"][0]["motions"][0]
        entry = self.entries["K41"]
        motion["chain"] = "K41"
        motion["range"] = [0.0, end]
        motion["source"]["heading_line"] = entry["line"]
        motion["source"]["entry_quote"] = entry["quote"]
        issues = []
        check_composition.check_composition(comp, self.reg, self.lines, issues)
        return [issue for issue in issues if issue["code"] == "CHAIN-DURATION"]

    def test_library_entry_carries_beats_and_source_duration(self):
        k41 = self.entries["K41"]
        self.assertEqual(k41["beats"], (3.0, 3.0))
        self.assertEqual(k41["source_seconds"], 2.6)
        self.assertFalse(k41["loop"])
        self.assertTrue(self.entries["A1"]["loop"])

    def test_stretched_library_chain_offers_comparison_without_overruling_choreography(self):
        issues = self._example_with_k41(9.53)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["level"], "INFO")
        self.assertIn("2.6s", issues[0]["message"])
        self.assertIn("9.53s", issues[0]["message"])
        self.assertIn("K41", issues[0]["message"])
        self.assertIn("变奏", issues[0]["message"])

    def test_library_chain_within_its_own_time_passes(self):
        self.assertEqual(self._example_with_k41(2.6), [])


if __name__ == "__main__":
    unittest.main()