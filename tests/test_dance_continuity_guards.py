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


class PhraseBoundaryTests(unittest.TestCase):
    def test_job_boundary_phrase_label_is_advisory_not_blocked(self):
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
        jobs = dance_jobs.jobs_for_storyboard(board)
        self.assertEqual([j["id"] for j in jobs], ["SEG01-J01", "SEG01-J02"])
        notes = jobs[1]["phrase_split_boundaries"]
        self.assertEqual(notes[0]["phrase_id"], "P1")
        self.assertIn("advisory", notes[0]["advisory"])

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
        self.assertIn("declared continuity", jobs[1]["phrase_split_boundaries"][0]["advisory"])

    def test_cross_segment_phrase_label_is_advisory_not_blocked(self):
        board = {"segments": [
            {"id": "SEG01", "seconds": 4, "shots": [
                {"id": "SEG01-SH01", "start": 0, "end": 4, "dance_phrase_id": "P1"}]},
            {"id": "SEG02", "seconds": 4, "shots": [
                {"id": "SEG02-SH01", "start": 0, "end": 4, "dance_phrase_id": "P1"}]},
        ]}
        jobs = dance_jobs.jobs_for_storyboard(board)
        self.assertEqual(len(jobs), 2)
        self.assertEqual(jobs[1]["phrase_split_boundaries"][0]["phrase_id"], "P1")
        self.assertEqual(jobs[1]["phrase_split_boundaries"][0]["scope"], "SEG01→SEG02")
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




class LibraryTimingViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = REPO / "references/source-library/dance-motion-chain-h3-Rev1.14.md"
        cls.lines = check_composition.load_library(cls.library)
        entries, _problems, _counts = check_composition.build_registry(
            cls.lines, check_composition.CATALOG_DIR)
        cls.entries = entries

    def test_library_entry_carries_beats_and_source_duration(self):
        k41 = self.entries["K41"]
        self.assertEqual(k41["beats"], (3.0, 3.0))
        self.assertEqual(k41["source_seconds"], 2.6)
        self.assertFalse(k41["loop"])
        self.assertTrue(self.entries["A1"]["loop"])

    def test_timing_view_projects_beats_without_overruling_choreography(self):
        view = dance_jobs.timing_view(self.entries["K41"], bpm=96)
        self.assertEqual(view["beats"], (3.0, 3.0))
        self.assertEqual(view["source_seconds"], 2.6)
        self.assertEqual(view["bpm"], 96)
        self.assertEqual(view["beat_projection_s"], [1.875, 1.875])
        self.assertNotIn("recommended_seconds", view)
        self.assertNotIn("duration_limit", view)


if __name__ == "__main__":
    unittest.main()