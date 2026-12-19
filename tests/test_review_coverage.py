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
    def test_drama_plan_scope_and_independent_review(self):
        import check_deliverables as cd
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task/drama").mkdir(parents=True)
            (root / "prompts").mkdir()
            jobs = [{"job_id": "A", "shot_refs": ["X", "Y"]}, {"job_id": "B", "shot_refs": ["Y"]}]
            (root / "task/drama/drama-plan.json").write_text(
                json.dumps({"scenes": [{"jobs": jobs}]}), encoding="utf8")
            for filename in ("job01.md", "job02.md"):
                (root / "prompts" / filename).write_text("prompt", encoding="utf8")
            review = cd.audit_basis(root, "drama")["drama_review"]
            self.assertEqual(len(review["shots"]), 3)
            evidence = {"L0": "图一绑定主角", "L1": "抬头回应", "L2": "静默蓄势", "L3": "门在左侧"}
            overall = "分类复核：" + json.dumps(evidence)
            marks = ["镜头复核：" + json.dumps({**s, **evidence}) for s in review["shots"]]
            files = rc.targets(root, "drama")
            parts = {"G1": overall, "G2": batch(files, "\n".join(marks)), "G3": overall}
            self.assertFalse(rc.video_section_errors(parts, root, "drama"))
            for bad in (marks[:-1], marks + marks[:1], [marks[0].replace('"L1"', '"X"'), *marks[1:]]):
                self.assertTrue(rc.drama_errors({**parts, "G2": batch(files, "\n".join(bad))}, review))
            self.assertTrue(rc.drama_errors({**parts, "G1": "ready"}, review))
            self.assertTrue(rc.drama_errors({**parts, "G3": overall.replace('"L3"', '"X"')}, review))
            swapped = "\n".join(batch({name: files[name]}, "\n".join(group))
                                for name, group in zip(sorted(files), [marks[2:], marks[:2]]))
            self.assertTrue(rc.drama_errors({**parts, "G2": swapped}, review))
            path = root / "task/prompt-audit.md"
            def errors(mode, extra=""):
                path.write_text(f"审计方式：{mode}\n{extra}", encoding="utf8")
                result = cd.Result()
                cd._check_prompt_audit(path, result, root, "drama")
                return {e["code"] for e in result.errors}
            self.assertIn("E_PROMPT_AUDIT_INDEPENDENT_REQUIRED", errors("SELF_REVIEW"))
            self.assertIn("E_PROMPT_AUDIT_REQUEST_REQUIRED", errors("HOST_INDEPENDENT"))
            self.assertIn("E_PROMPT_AUDIT_REQUEST_MISMATCH",
                          errors("HOST_INDEPENDENT", "评审调用：session-1\n评审请求 SHA256：bad"))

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
