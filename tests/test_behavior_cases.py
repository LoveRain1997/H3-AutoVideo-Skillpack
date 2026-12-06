# -*- coding: utf-8 -*-
"""Wrap the behavior-contract validator into unittest discovery."""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import validate_behavior_cases as vc  # noqa: E402


class TestBehaviorCases(unittest.TestCase):
    def test_file_valid(self):
        data = __import__("json").loads(vc.CASES.read_text(encoding="utf-8"))
        self.assertEqual(vc.validate(data), [])

    def test_cover_all_categories(self):
        data = __import__("json").loads(vc.CASES.read_text(encoding="utf-8"))
        covered = {c["category"] for c in data["cases"]}
        self.assertEqual(vc.REQUIRED_CATEGORIES - covered, set())

    def test_expected_are_constraints_not_results(self):
        data = __import__("json").loads(vc.CASES.read_text(encoding="utf-8"))
        for case in data["cases"]:
            for item in case["expected"]:
                self.assertIsNone(vc.RESULT_CLAIMS.search(item), case["id"])


if __name__ == "__main__":
    unittest.main()
