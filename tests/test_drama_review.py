# -*- coding: utf-8 -*-
"""独立审核报告结构门：格式、覆盖、证据、严重度一致性、NOT_RUN 规则。

Python 只校验结构与一致性；艺术判断本身不可机器验证——这正是分工边界。
"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
V3 = REPO / "examples" / "drama" / "director-plan-v3.example.json"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vt = _load("validate_drama_plan")


def _clean_review(kind="prompt_review", verdict="APPROVE"):
    items = [{"item": n, "verdict": "PASS", "evidence": ["S05"]} for n in vt.REVIEW10]
    return {"schema": "drama-review/v1", "kind": kind,
            "reviewer": {"role": "independent drama director",
                         "independent_of_generator": True, "call_ref": "call-42"},
            "target": {"generation_context": ["scene_SC02.json"], "jobs": ["S05"]},
            "items": items, "verdict": verdict}


class ReviewCheckTests(unittest.TestCase):
    def test_clean_prompt_review_passes(self):
        errs, warns = vt.review_check(_clean_review(), None)
        self.assertEqual(errs, [])
        self.assertEqual(warns, [])

    def test_all_ten_dimensions_required_for_prompt_review(self):
        report = _clean_review()
        report["items"] = report["items"][:9]
        errs, _ = vt.review_check(report, None)
        self.assertTrue(any("REVIEW-ITEM" in e for e in errs), errs)

    def test_not_applicable_is_legal(self):
        report = _clean_review()
        for it in report["items"]:
            if it["item"] == "景别与剪辑":
                it["verdict"] = "NOT_APPLICABLE"   # 一镜到底没有传统切点
        errs, _ = vt.review_check(report, None)
        self.assertEqual(errs, [])

    def test_critical_requires_blocked(self):
        report = _clean_review()
        report["items"].append({"item": "额外", "verdict": "ISSUE", "problem": "x",
                                "severity": "critical"})
        errs, _ = vt.review_check(report, None)
        self.assertTrue(any("BLOCKED" in e for e in errs), errs)

    def test_major_requires_revise(self):
        report = _clean_review(verdict="APPROVE")
        report["items"].append({"item": "额外", "verdict": "ISSUE", "problem": "x",
                                "severity": "major"})
        errs, _ = vt.review_check(report, None)
        self.assertTrue(any("REVISE" in e for e in errs), errs)

    def test_minor_does_not_block(self):
        report = _clean_review(verdict="APPROVE")
        report["items"].append({"item": "额外", "verdict": "ISSUE", "problem": "x",
                                "severity": "minor"})
        errs, _ = vt.review_check(report, None)
        self.assertEqual(errs, [])

    def test_self_review_is_never_independent(self):
        report = _clean_review()
        report["reviewer"]["independent_of_generator"] = False
        errs, _ = vt.review_check(report, None)
        self.assertTrue(any("INDEPENDENCE" in e for e in errs), errs)

    def test_film_review_without_video_must_be_not_run(self):
        report = _clean_review(kind="final_film_review", verdict="APPROVE")
        errs, _ = vt.review_check(report, None)
        self.assertTrue(any("NOT_RUN" in e for e in errs), errs)

    def test_film_review_with_verified_video_is_accepted(self):
        report = _clean_review(kind="final_film_review", verdict="APPROVE")
        report["target"]["videos"] = ["segments/S05.mp4"]
        report["video_verified"] = True
        errs, _ = vt.review_check(report, None)
        self.assertEqual(errs, [])

    def test_evidence_ids_resolve_against_the_plan(self):
        report = _clean_review()
        report["items"][0]["evidence"] = ["NOPE-99"]
        errs, _ = vt.review_check(report, plan_path=V3)
        self.assertTrue(any("unknown id" in e for e in errs), errs)

    def test_empty_evidence_on_pass_warns(self):
        report = _clean_review()
        report["items"][0]["evidence"] = []
        _errs, warns = vt.review_check(report, None)
        self.assertTrue(any("REVIEW-EVIDENCE" in w for w in warns), warns)

    def test_scope_statement_keeps_python_in_its_lane(self):
        """文档口径：结构门不构成艺术合格证明。"""
        src = (REPO / "tools" / "validate_drama_plan.py").read_text(encoding="utf-8")
        self.assertIn("not an artistic verdict", src)


if __name__ == "__main__":
    unittest.main()
