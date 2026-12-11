# -*- coding: utf-8 -*-
"""Three-valued condition contracts (2026-12-11 C1)."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import condition_ast as ca  # noqa: E402


class TruthTableTests(unittest.TestCase):
    def test_all_and_any_keep_unresolved(self):
        fields = {"a": True, "b": ca.UNRESOLVED}
        self.assertEqual(ca.evaluate({"all": [{"field": "a", "op": "eq", "value": True}]}, fields), ca.TRUE)
        self.assertEqual(ca.evaluate({"all": [
            {"field": "a", "op": "eq", "value": True},
            {"field": "b", "op": "eq", "value": True},
        ]}, fields), ca.UNRESOLVED)
        self.assertEqual(ca.evaluate({"any": [
            {"field": "a", "op": "eq", "value": False},
            {"field": "b", "op": "eq", "value": True},
        ]}, fields), ca.UNRESOLVED)
        self.assertEqual(ca.evaluate({"not": {"field": "b", "op": "eq", "value": True}}, fields), ca.UNRESOLVED)

    def test_missing_field_is_unresolved_not_false(self):
        self.assertEqual(ca.evaluate({"field": "missing", "op": "eq", "value": True}, {}), ca.UNRESOLVED)

    def test_in_requires_non_empty_array(self):
        self.assertEqual(ca.evaluate({"field": "x", "op": "in", "value": []}, {"x": "a"}), ca.UNRESOLVED)

    def test_all_legacy_expressions_map_and_evaluate(self):
        doc = json.loads((REPO / "core" / "quality" / "condition-migration.json").read_text(encoding="utf-8"))
        self.assertEqual(len(ca.LEGACY_TO_AST), 11)
        self.assertEqual(doc["counts"]["artifact_condition_occurrences"], 17)
        for row in doc["unique_expressions"]:
            self.assertIn(row["legacy_literal"], ca.LEGACY_TO_AST)


class RequirementStateTests(unittest.TestCase):
    def test_scope_filter(self):
        entry = {"required_scopes": ["prompts", "build"]}
        self.assertEqual(ca.requirement_state(entry, {}, "design"), ("NOT_IN_SCOPE", "NOT_APPLICABLE"))
        self.assertEqual(ca.requirement_state(entry, {}, "build"), ("IN_SCOPE", "REQUIRED"))

    def test_unresolved_condition(self):
        entry = {"required_when": "task_type in [full_music_mv, music_only]"}
        self.assertEqual(
            ca.requirement_state(entry, {"task": {"task_type": ca.UNRESOLVED}}, "design"),
            ("IN_SCOPE", "UNRESOLVED"))

    def test_false_required_when_is_optional_not_not_applicable(self):
        entry = {"required_when": "task_type == silent_choreography"}
        self.assertEqual(
            ca.requirement_state(entry, {"task": {"task_type": "music_only"}}, "design"),
            ("IN_SCOPE", "OPTIONAL"))

    def test_not_applicable_overrides(self):
        entry = {"required_when": "task_type == silent_choreography",
                 "not_applicable_when": "task_type == silent_choreography"}
        self.assertEqual(
            ca.requirement_state(entry, {"task": {"task_type": "silent_choreography"}}, "design"),
            ("IN_SCOPE", "NOT_APPLICABLE"))


if __name__ == "__main__":
    unittest.main()
