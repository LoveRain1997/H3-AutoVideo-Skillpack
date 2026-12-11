# -*- coding: utf-8 -*-
"""Route-validator registry selection."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import check_deliverables as cd  # noqa: E402
import route_validators as rv  # noqa: E402


class RouteValidatorTests(unittest.TestCase):
    def test_dance_design_selects_boundary_and_forbidden(self):
        ids = {v["validator_id"] for v in rv.select(
            "dance", "design", "design_only", "image_analysis_only")}
        self.assertIn("dance.image-analysis-only-boundary", ids)
        self.assertIn("dance.forbidden-artifacts", ids)
        self.assertNotIn("drama.prompt-naming", ids)

    def test_prompts_stage_still_guards_image_analysis_boundary(self):
        ids = {v["validator_id"] for v in rv.select(
            "dance", "prompts", "prompts", "image_analysis_only")}
        self.assertIn("dance.image-analysis-only-boundary", ids)
        self.assertIn("dance.forbidden-artifacts", ids)

    def test_task_type_filter(self):
        ids = {v["validator_id"] for v in rv.select(
            "dance", "design", "design_only", "music_only")}
        self.assertNotIn("dance.image-analysis-only-boundary", ids)

    def test_forbidden_paths_are_deduplicated(self):
        paths = rv.forbidden_paths("dance", scope="design_only",
                                   task_type="silent_choreography")
        self.assertEqual(len(paths), len(set(paths)))
        self.assertIn("task/choreography.json", paths)
        self.assertIn("task/art-review-upgrade.json", paths)

    def test_checker_dispatches_registry_forbidden_artifact(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task").mkdir()
            (root / "task" / "choreography.json").write_text("{}", encoding="utf-8")
            contract = json.loads((REPO / "core" / "quality" / "route-units.json").read_text(encoding="utf-8"))
            res = cd.Result()
            cd.check_route(root, contract, "dance", "design_only",
                           "silent_choreography", res)
            self.assertIn("E_FORBIDDEN_ARTIFACT",
                          {e.get("code") for e in res.errors})

    def test_checker_blocks_image_analysis_only_outside_design(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task").mkdir()
            (root / "prompts").mkdir()
            (root / "prompts" / "seg01.md").write_text("x", encoding="utf-8")
            contract = json.loads((REPO / "core" / "quality" / "route-units.json").read_text(encoding="utf-8"))
            res = cd.Result()
            cd.check_route(root, contract, "dance", "prompts",
                           "image_analysis_only", res)
            self.assertIn("IMAGE_ANALYSIS_SCOPE_VIOLATION",
                          {e.get("code") for e in res.errors})

    def test_checker_requires_galgame_story_master(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task").mkdir()
            contract = json.loads((REPO / "core" / "quality" / "route-units.json").read_text(encoding="utf-8"))
            res = cd.Result()
            cd.check_route(root, contract, "galgame", "prompts", None, res)
            self.assertIn("GALGAME_STORY_MASTER_MISSING",
                          {e.get("code") for e in res.errors})


if __name__ == "__main__":
    unittest.main()
