"""Deterministic review-contract tests, not reviewer reasoning tests."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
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

    def test_dance_shot_scope_and_independence(self):
        import check_deliverables as cd
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task").mkdir()
            (root / "prompts").mkdir()
            (root / "task/storyboard.json").write_text(json.dumps({"segments": [
                {"id": "S01", "shots": [{"id": "A", "shot_id": "catalog"}, {"id": "B", "shot_id": "catalog"}]},
                {"id": "S02", "shots": [{"id": "A", "shot_id": "catalog"}]}]}))
            for name in ("seg01.md", "seg02.md"):
                (root / "prompts" / name).write_text("prompt")
            review = cd.audit_basis(root, "dance")["dance_review"]
            self.assertEqual([(r["job_id"], r["shot_id"]) for r in review["shots"]],
                             [("S01", "A"), ("S01", "B"), ("S02", "A")])
            evidence = {"L0": "actual binding", "L1": "weight transfer", "L2": "phrase peak", "L3": "no authorized VFX"}
            overall = "分类复核：" + json.dumps(evidence)
            marks = ["镜头复核：" + json.dumps({**row, **evidence}) for row in review["shots"]]
            files = rc.targets(root, "dance")
            parts = {"G1": overall, "G2": batch(files, "\n".join(marks)), "G3": overall}
            self.assertFalse(rc.video_section_errors(parts, root, "dance"))
            for altered in (marks[:-1], marks + marks[:1], [marks[0].replace('A', 'catalog'), *marks[1:]]):
                self.assertTrue(rc.video_section_errors({**parts, "G2": batch(files, "\n".join(altered))}, root, "dance"))
            for mode, code in (("SELF_REVIEW", "INDEPENDENT_REQUIRED"), ("HOST_SESSION", "REQUEST_REQUIRED")):
                path = root / "task/prompt-audit.md"
                path.write_text("审计方式：" + mode, encoding="utf-8")
                result = cd.Result()
                cd._check_prompt_audit(path, result, root, "dance")
                self.assertIn("E_PROMPT_AUDIT_" + code, {e["code"] for e in result.errors})

    def test_dance_final_receipt_must_cover_current_film(self):
        import review_receipt as rr
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task").mkdir()
            (root / "output").mkdir()
            (root / "task/review-request.md").write_text("review request")
            (root / "prompt.md").write_text("prompt")
            film = root / "output/final.mp4"
            film.write_bytes(b"test film bytes")
            (root / "task/last-run.json").write_text(json.dumps({"delivery": {
                "scope": "full", "status": "merged", "file": "output/final.mp4",
                "sha256": hashlib.sha256(film.read_bytes()).hexdigest()}}))
            rr.write_receipt(root, reviewer="test", artifacts=["prompt.md"])
            self.assertTrue(rr.delivery_review_errors(root, rr.inspect_review_state(root)))
            rr.write_receipt(root, reviewer="test", artifacts=["output/final.mp4"])
            self.assertFalse(rr.delivery_review_errors(root, rr.inspect_review_state(root)))
            film.write_bytes(b"changed")
            self.assertEqual(rr.inspect_review_state(root)["state"], "PENDING")

    def test_prompt_audit_request_is_separate_from_art_review_request(self):
        import check_deliverables as cd
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task").mkdir(parents=True)
            (root / "prompts").mkdir()
            (root / "prompts/job01.md").write_text("prompt", encoding="utf-8")
            prompt_sha, basis_sha = "a" * 64, "b" * 64
            prompt_request = json.dumps({"prompt_sha256": prompt_sha, "basis_sha256": basis_sha,
                                         "call_id": "call-1"}, ensure_ascii=False)
            (root / "task/prompt-review-request.md").write_text(prompt_request, encoding="utf-8")
            (root / "task/review-request.md").write_text("ART REVIEW FEED ONLY", encoding="utf-8")
            request_hash = hashlib.sha256(prompt_request.encode("utf-8")).hexdigest()
            audit = root / "task/prompt-audit.md"
            audit.write_text("\n".join([
                "审计对象：job01", "审计对象 SHA256：" + prompt_sha,
                "审计依据：plan", "审计依据 SHA256：" + basis_sha,
                "审计方式：HOST_SUBAGENT", "评审调用：subagent-session-7",
                "评审请求 SHA256：" + request_hash,
                "G1 结论：PASS", "G2 结论：PASS", "G3 结论：PASS",
                "## G1 — Design Readiness", "ready",
                "## G2 — Batch Prompt Integrity", "checked",
                "## G3 — Whole-Work Consistency", "checked", "Final Recheck：verified"]),
                encoding="utf-8")
            basis = {"prompt_sha256": prompt_sha, "basis_sha256": basis_sha}
            with patch.object(cd, "audit_basis", return_value=basis), \
                    patch.object(cd.reading_receipt, "verify_receipt", return_value=[]):
                res = cd.Result()
                cd._check_prompt_audit(audit, res, root=root, route="drama")
                self.assertNotIn("E_PROMPT_AUDIT_REQUEST_MISMATCH",
                                 {row["code"] for row in res.errors})
                facts = {row["fact_id"]: row["value"] for row in res.facts}
                self.assertEqual(facts.get("prompt_audit_independence"), "RECORDED_NOT_ATTESTED")
                # Using the art-review request hash must not satisfy the prompt-audit gate.
                art_hash = hashlib.sha256((root / "task/review-request.md").read_bytes()).hexdigest()
                audit.write_text(audit.read_text(encoding="utf-8").replace(request_hash, art_hash),
                                 encoding="utf-8")
                res2 = cd.Result()
                cd._check_prompt_audit(audit, res2, root=root, route="drama")
                self.assertIn("E_PROMPT_AUDIT_REQUEST_MISMATCH",
                              {row["code"] for row in res2.errors})

    def test_run_prompt_audit_keeps_art_review_files_untouched(self):
        import review_receipt
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task/drama").mkdir(parents=True)
            (root / "prompts").mkdir()
            (root / "task/drama/drama-plan.json").write_text(
                json.dumps({"scenes": [{"jobs": [{"job_id": "J1", "shot_refs": ["S1"]}]}]}), encoding="utf-8")
            (root / "task/creative_context.json").write_text("{}", encoding="utf-8")
            (root / "task/episode-master.md").write_text("episode master", encoding="utf-8")
            (root / "prompts/job01.md").write_text("prompt", encoding="utf-8")
            (root / "task/review-request.md").write_text("ART REVIEW INPUT", encoding="utf-8")
            (root / "task/art-review.md").write_text("ART REVIEW RESULT", encoding="utf-8")
            response = {"g2_status": "PASS", "g3_status": "PASS",
                        "g2_coverage": ["prompts/job01.md"],
                        "g2": "actual comparison", "g3": "actual seam check"}
            with patch("drama_session.invoke", return_value=response):
                result = review_receipt.run_prompt_audit(root, "drama", ["fake-reviewer"])
            self.assertEqual(result["status"], "REVIEW_REQUIRED")  # G1 stays creator-owned NOT_RUN
            self.assertTrue((root / "task/prompt-review-request.md").is_file())
            self.assertIn("G2 结论：PASS", (root / "task/prompt-audit.md").read_text(encoding="utf-8"))
            self.assertEqual((root / "task/review-request.md").read_text(encoding="utf-8"), "ART REVIEW INPUT")
            self.assertEqual((root / "task/art-review.md").read_text(encoding="utf-8"), "ART REVIEW RESULT")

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
