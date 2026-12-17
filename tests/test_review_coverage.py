"""Deterministic review-contract tests, not reviewer reasoning tests."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import review_coverage as rc


def batch(files, evidence="Actual comparison evidence.", status="PASS", basis="current"):
    return "审核批次：" + json.dumps({"files": files, "status": status, "basis_sha256": basis}) + "\n" + evidence


class ReviewCoverageTests(unittest.TestCase):
    def test_partial_stale_duplicate_and_empty_evidence(self):
        expected = {"prompts/job01.md": "a", "prompts/job02.md": "b"}
        self.assertFalse(rc.coverage_errors(batch(expected), expected, "current"))
        self.assertTrue(rc.coverage_errors(batch({"prompts/job01.md": "a"}), expected, "current"))
        self.assertTrue(rc.coverage_errors(batch({**expected, "prompts/job01.md": "old"}), expected))
        self.assertTrue(rc.coverage_errors(batch(expected, ""), expected))
        self.assertTrue(rc.coverage_errors(batch(expected, status="FIX"), expected))
        self.assertTrue(rc.coverage_errors(batch(expected, basis="old"), expected, "current"))
        self.assertTrue(rc.coverage_errors(batch(expected) + "\n" + batch(expected), expected))

    def test_g10_requires_current_config_and_declared_coverage(self):
        basis = {"basis_sha256": "current", "review_targets": {"galgame.json": "a", "task/galgame/story-master.json": "b"}}
        text = "审计依据 SHA256：current\n审计方式：SELF_REVIEW\nG10 结论：PASS\n## G10 — Semantic Review\n"
        self.assertFalse(rc.galgame_errors(text + batch(basis["review_targets"]), basis))
        self.assertTrue(rc.galgame_errors(text + batch({"galgame.json": "a"}), basis))
        self.assertTrue(rc.galgame_errors(text.replace("：current", "：old") + batch(basis["review_targets"]), basis))

    def test_actual_file_version_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "prompts").mkdir()
            p = root / "prompts/job01.md"
            p.write_text("one", encoding="utf-8")
            old = rc.targets(root, "drama")
            p.write_text("two", encoding="utf-8")
            self.assertTrue(rc.coverage_errors(batch(old), rc.targets(root, "drama")))

    def test_headings_without_evidence(self):
        self.assertTrue(rc.video_section_errors({"G1": "", "G2": "", "G3": ""}, Path("."), "drama"))


if __name__ == "__main__":
    unittest.main()
