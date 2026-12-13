# -*- coding: utf-8 -*-
"""Series-root delivery contract.

A horizontal series project is a container: it declares episodes under its own
directories and never carries task/drama/drama-plan.json at the top level.
Auditing that root against the single-episode artifact list produced a false
CONTRACT_BLOCKED on 2026-12-11, which would have made drama:series impossible to
evidence without faking per-episode files into the parent directory.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import check_deliverables as cd  # noqa: E402


def _write(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def _episode(root: Path, name: str) -> None:
    _write(root / name / "task" / "drama" / "drama-plan.json",
           {"plan_version": 1, "scenes": [{"scene_id": "SC01", "jobs": [
               {"job_id": "job01", "duration_seconds": 12.0}]}]})
    p = root / name / "prompts" / "job01.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("## H3 BODY\n", encoding="utf-8")


def _manifest(root: Path, episodes) -> None:
    _write(root / "project.manifest.json", {
        "manifest_version": 1, "mode": "drama", "route": "drama",
        "status": "in_progress",
        "series": {"episode_range": [1, 2], "episodes": episodes},
    })


class SeriesRootTests(unittest.TestCase):
    def setUp(self):
        self.contract = cd.load_json(cd.CONTRACT)
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _audit(self):
        res = cd.Result()
        cd.check_route(self.root, self.contract, "drama", "generate", None, res)
        return res

    def test_series_root_is_not_audited_as_a_single_episode(self):
        _manifest(self.root, [
            {"episode_id": "EP01", "path": "ep01", "status": "prompts_ready"},
            {"episode_id": "EP02", "path": "ep02", "status": "prompts_ready"},
        ])
        _episode(self.root, "ep01")
        _episode(self.root, "ep02")
        res = self._audit()
        self.assertEqual(res.errors, [])
        states = {i["artifact_id"]: i["state"] for i in res.items}
        self.assertEqual(states.get("project"), "NOT_APPLICABLE")
        self.assertEqual(states.get("drama_plan"), "NOT_APPLICABLE")
        self.assertEqual(states.get("series:EP01"), "VALID")
        self.assertEqual(states.get("series:EP02"), "VALID")

    def test_episode_missing_plan_still_blocks(self):
        _manifest(self.root, [
            {"episode_id": "EP01", "path": "ep01", "status": "prompts_ready"},
            {"episode_id": "EP02", "path": "ep02", "status": "prompts_ready"},
        ])
        _episode(self.root, "ep01")
        (self.root / "ep02" / "prompts").mkdir(parents=True)
        (self.root / "ep02" / "prompts" / "job01.md").write_text("x", encoding="utf-8")
        res = self._audit()
        codes = {e["code"] for e in res.errors}
        self.assertIn("E_SERIES_EPISODE", codes)

    def test_empty_container_is_not_a_pass(self):
        # series present, episode list empty -> the root is audited as a single
        # episode (no episodes to delegate to), so it must not pass silently.
        _manifest(self.root, [])
        res = self._audit()
        self.assertTrue(res.errors)
        self.assertIn("E_ARTIFACT_MISSING", {e["code"] for e in res.errors})

    def test_final_stage_requires_review_receipt(self):
        # A text/contract PASS is not a picture-quality proof. The final stage
        # must block until someone actually reviewed the rendered film.
        _manifest(self.root, [
            {"episode_id": "EP01", "path": "ep01", "status": "prompts_ready"},
            {"episode_id": "EP02", "path": "ep02", "status": "prompts_ready"},
        ])
        _episode(self.root, "ep01")
        _episode(self.root, "ep02")
        res = cd.Result()
        cd.check_route(self.root, self.contract, "drama", "generate", None, res,
                       final_stage=True)
        self.assertIn("E_FINAL_REVIEW_MISSING", {e["code"] for e in res.errors})


if __name__ == "__main__":
    unittest.main()
