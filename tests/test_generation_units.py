# -*- coding: utf-8 -*-
"""R1: one Shot identity maps to one or more generation units."""
from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import director_map  # noqa: E402
import drama_timeline  # noqa: E402
import dance_jobs  # noqa: E402
import generation_units as gu  # noqa: E402


def _phases(shot_id):
    return [
        {"id": f"{shot_id}-U01", "start": 0, "end": 5, "action_phase": "起势"},
        {"id": f"{shot_id}-U02", "start": 5, "end": 10, "action_phase": "第一次换位"},
        {"id": f"{shot_id}-U03", "start": 10, "end": 15, "action_phase": "旋转"},
        {"id": f"{shot_id}-U04", "start": 15, "end": 20, "action_phase": "收势"},
    ]


def dance_board():
    sid = "SEG01-SH01"
    return {"schema": "storyboard/v1", "segments": [{
        "id": "SEG01", "seconds": 20,
        "shots": [{
            "id": sid, "start": 0, "end": 20, "dance_phrase_id": "P1",
            "generation_units": _phases(sid),
        }],
        "jobs": [
            {"id": f"SEG01-J{i:02d}", "shots": [sid],
             "unit_refs": [f"{sid}-U{i:02d}"]}
            for i in range(1, 5)
        ],
    }]}


def drama_plan(with_units=True):
    shot = {
        "shot_id": "SC01-SH01", "scene_start": 0, "scene_end": 20,
        "composition": {"shot_size": "full", "frame_subjects": ["A"]},
    }
    if with_units:
        shot["generation_units"] = _phases("SC01-SH01")
    return {
        "schema": "drama-plan/v2",
        "scenes": [{
            "scene_id": "SC01",
            "shots": [shot],
            "jobs": [
                {"job_id": f"J{i:02d}", "scene_time_range": [5 * (i - 1), 5 * i],
                 "duration_seconds": 5, "shot_refs": ["SC01-SH01"]}
                for i in range(1, 5)
            ],
        }],
    }


class DanceGenerationUnitMapTests(unittest.TestCase):
    def test_internal_window_never_hands_off_full_shot_ending(self):
        board = dance_board()
        board["segments"][0]["shots"][0].update(start_state="opening", end_state="finish",
                                                 handoff_point="final pose")
        jobs = dance_jobs.jobs_for_storyboard(board)
        designs = dance_jobs.design_by_prompt(jobs, {})
        edges = dance_jobs.phrase_neighbors(jobs, designs, 1)
        self.assertNotIn("end_state", edges["previous"])
        self.assertNotIn("handoff_point", edges["previous"])
        self.assertNotIn("start_state", edges["next"])
        self.assertEqual(edges["next"]["shot_window_s"], [10, 15])
        self.assertEqual(edges["previous"]["action_phase"], jobs[0]["generation_units"][0]["action_phase"])

    def test_twenty_second_shot_compiles_to_four_units_but_one_shot(self):
        board = dance_board()
        jobs = dance_jobs.jobs_for_storyboard(board)
        self.assertEqual([j["id"] for j in jobs],
                         ["SEG01-J01", "SEG01-J02", "SEG01-J03", "SEG01-J04"])
        for job in jobs:
            self.assertEqual(job["shot_ids"], ["SEG01-SH01"])
            self.assertEqual(job["seconds"], 5.0)
            self.assertEqual(len(job["generation_units"]), 1)
            self.assertTrue(job["shot_windows"][0]["partial_shot"])
        self.assertEqual(jobs[1]["generation_unit_boundaries"][0]["kind"],
                         "same_shot_generation_units")

        doc = gu.compile_dance_board(board, jobs=jobs)
        self.assertEqual(len(doc["shots"]), 1)
        shot = doc["shots"][0]
        self.assertEqual(shot["shot_id"], "SEG01-SH01")
        self.assertEqual(shot["duration"], 20.0)
        self.assertEqual([u["unit_id"] for u in shot["generation_units"]],
                         [f"SEG01-SH01-U{i:02d}" for i in range(1, 5)])
        self.assertEqual([u["action_phase"] for u in shot["generation_units"]],
                         ["起势", "第一次换位", "旋转", "收势"])
        self.assertEqual([u["global_start"] for u in shot["generation_units"]],
                         [0.0, 5.0, 10.0, 15.0])
        for index, unit in enumerate(shot["generation_units"], 1):
            self.assertEqual(unit["jobs"], [{
                "job_id": f"SEG01-J{index:02d}",
                "job_local_start": 0.0,
                "job_local_end": 5.0,
                "scene_or_segment_start": 5.0 * (index - 1),
                "scene_or_segment_end": 5.0 * index,
                "covers_unit": True,
            }])

    def test_legacy_single_job_carries_all_units_without_new_shots(self):
        board = dance_board()
        board["segments"][0].pop("jobs")
        jobs = dance_jobs.jobs_for_storyboard(board)
        self.assertEqual(len(jobs), 1)
        self.assertTrue(jobs[0]["legacy_single_job"])
        self.assertEqual(jobs[0]["shot_ids"], ["SEG01-SH01"])
        self.assertEqual(len(jobs[0]["generation_units"]), 4)
        doc = gu.compile_dance_board(board, jobs=jobs)
        self.assertEqual(len(doc["shots"]), 1)
        self.assertEqual(doc["generation_unit_count"], 4)
        self.assertTrue(all(u["jobs"][0]["covers_unit"]
                            for u in doc["shots"][0]["generation_units"]))

    def test_unit_refs_must_cover_units_in_order(self):
        board = dance_board()
        board["segments"][0]["jobs"][0]["unit_refs"] = ["SEG01-SH01-U01", "SEG01-SH01-U03"]
        with self.assertRaisesRegex(dance_jobs.DanceJobsError, "连续引用"):
            dance_jobs.jobs_for_storyboard(board)
        board = dance_board()
        board["segments"][0]["jobs"][1]["unit_refs"] = ["SEG01-SH01-U01"]
        with self.assertRaisesRegex(dance_jobs.DanceJobsError, "恰好分区覆盖"):
            dance_jobs.jobs_for_storyboard(board)

    def test_invalid_generation_units_are_rejected(self):
        board = dance_board()
        board["segments"][0]["shots"][0]["generation_units"][1]["start"] = 6
        with self.assertRaisesRegex(dance_jobs.DanceJobsError, "不衔接"):
            dance_jobs.jobs_for_storyboard(board)

    def test_director_map_continuity_treats_same_shot_units_as_one_shot(self):
        rows = [
            {"shot_order": 1, "shot_id": "SEG01-SH01", "job_id": "SEG01-J01",
             "local_shot": 1, "job_last_shot": 1, "state": {}, "transition_in": None,
             "cut_reason_in": None},
            {"shot_order": 2, "shot_id": "SEG01-SH01", "job_id": "SEG01-J02",
             "local_shot": 1, "job_last_shot": 1, "state": {}, "transition_in": None,
             "cut_reason_in": None},
        ]
        doc = director_map._continuity(None, None, [], rows, route="dance")
        self.assertEqual([i for i in doc["issues"] if i["code"] == "E_CONTINUITY_TRANSITION"], [])
        self.assertTrue(doc["boundaries"][0]["same_shot_units"])


class DramaGenerationUnitMapTests(unittest.TestCase):
    def test_explicit_units_map_to_multiple_jobs_one_shot(self):
        doc = gu.compile_drama_plan(drama_plan(with_units=True))
        self.assertEqual(len(doc["shots"]), 1)
        shot = doc["shots"][0]
        self.assertEqual(shot["shot_id"], "SC01-SH01")
        self.assertEqual(len(shot["generation_units"]), 4)
        self.assertEqual([u["action_phase"] for u in shot["generation_units"]],
                         ["起势", "第一次换位", "旋转", "收势"])
        for index, unit in enumerate(shot["generation_units"], 1):
            self.assertEqual(unit["jobs"][0]["job_id"], f"J{index:02d}")
            self.assertTrue(unit["jobs"][0]["covers_unit"])

    def test_implicit_units_derive_from_job_windows(self):
        doc = gu.compile_drama_plan(drama_plan(with_units=False))
        shot = doc["shots"][0]
        self.assertEqual(len(shot["generation_units"]), 4)
        self.assertEqual([u["id"] for u in shot["generation_units"]],
                         [f"SC01-SH01-U{i:02d}" for i in range(1, 5)])
        self.assertTrue(all(u["derived_from"] == "job_window" and u["implicit"]
                            for u in shot["generation_units"]))
        self.assertEqual([u["scene_start"] for u in shot["generation_units"]],
                         [0.0, 5.0, 10.0, 15.0])

    def test_example_split_shot_compiles_and_validates(self):
        plan = json.loads((REPO / "tests/fixtures/drama-plan.legacy.json")
                          .read_text(encoding="utf-8"))
        self.assertEqual(drama_timeline.timeline_errors(plan), [])
        doc = drama_timeline.compile_generation_units(plan)
        sh02 = next(s for s in doc["shots"] if s["shot_id"] == "SC01-SH02")
        self.assertEqual(len(sh02["generation_units"]), 2)
        self.assertEqual([u["jobs"][0]["job_id"] for u in sh02["generation_units"]],
                         ["S02", "S03"])

    def test_drama_rejects_gapped_explicit_units(self):
        plan = drama_plan(with_units=True)
        plan["scenes"][0]["shots"][0]["generation_units"][1]["start"] = 6
        errors = gu.drama_generation_unit_errors(plan)
        self.assertTrue(any("不衔接" in e["message"] for e in errors))


class SchemaTests(unittest.TestCase):
    def test_dance_and_drama_schemas_accept_generation_units(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema not installed")
        from test_mv_contract_wiring import shot as schema_shot
        schema = json.loads((REPO / "dance-quality-system/schemas/storyboard.schema.json")
                            .read_text(encoding="utf-8"))
        sid = "SEG01-SH01"
        units = [
            {"id": f"{sid}-U01", "start": 0, "end": 5, "action_phase": "起势"},
            {"id": f"{sid}-U02", "start": 5, "end": 10, "action_phase": "收势"},
        ]
        # Minimal execution contract v2 carries generation units without artistic fields.
        doc = {"schema": "storyboard/v2", "segments": [{
            "id": "SEG01", "seconds": 10,
            "shots": [{"id": sid, "start": 0, "end": 10, "motion_refs": ["M01"],
                       "generation_units": units}],
            "jobs": [
                {"id": "SEG01-J01", "shots": [sid], "unit_refs": [f"{sid}-U01"]},
                {"id": "SEG01-J02", "shots": [sid], "unit_refs": [f"{sid}-U02"]},
            ],
        }]}
        jsonschema.Draft202012Validator(schema).validate(doc)
        legacy_schema = json.loads((REPO / "dance-quality-system/schemas/storyboard.v1.schema.json")
                                   .read_text(encoding="utf-8"))
        legacy = {"schema": "storyboard/v1", "segments": [{
            "id": "SEG01", "seconds": 10,
            "shots": [schema_shot(sid, 0, 10, generation_units=units)],
            "jobs": doc["segments"][0]["jobs"],
        }]}
        jsonschema.Draft202012Validator(legacy_schema).validate(legacy)

        drama_schema = json.loads((REPO / "schemas/drama-plan-v2.schema.json")
                                  .read_text(encoding="utf-8"))
        plan = json.loads((REPO / "tests/fixtures/drama-plan.legacy.json")
                          .read_text(encoding="utf-8"))
        shot = plan["scenes"][0]["shots"][0]
        shot["generation_units"] = [
            {"id": f"{shot['shot_id']}-U01", "start": 0, "end": 6, "action_phase": "起"},
            {"id": f"{shot['shot_id']}-U02", "start": 6, "end": 12, "action_phase": "收"},
        ]
        jsonschema.Draft202012Validator(drama_schema).validate(plan)


if __name__ == "__main__":
    unittest.main()