# -*- coding: utf-8 -*-
"""Review receipt / skip receipt contracts for gate-status/v3."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import gate_status  # noqa: E402
import review_receipt  # noqa: E402
import check_deliverables as cd  # noqa: E402


class ReviewReceiptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "task").mkdir()
        (self.root / "prompts").mkdir()
        (self.root / "task" / "review-request.md").write_text("# request\n", encoding="utf-8")
        (self.root / "prompts" / "seg01.md").write_text("# prompt\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid_receipt_becomes_reviewed_and_gate_schema_accepts(self):
        doc = review_receipt.write_receipt(
            self.root, reviewer="independent", artifacts=["prompts/seg01.md"])
        self.assertEqual(doc["schema"], "review-receipt/v1")
        state = review_receipt.read_review_state(self.root)
        self.assertEqual(state["state"], "REVIEWED")
        self.assertEqual(state["basis"]["reviewer"], "independent")
        self.assertEqual(len(state["basis"]["reviewed_artifacts"]), 1)
        gate = gate_status.build(self.root, "dance", "design", "design_only", [], [],
                                 {"fingerprint": "a" * 64, "sources": []})
        self.assertEqual(gate["review"]["state"], "REVIEWED")
        self.assertEqual(gate_status.validate(gate), [])

    def test_changed_artifact_invalidates_receipt(self):
        review_receipt.write_receipt(
            self.root, reviewer="independent", artifacts=["prompts/seg01.md"])
        (self.root / "prompts" / "seg01.md").write_text("# changed\n", encoding="utf-8")
        self.assertEqual(review_receipt.read_review_state(self.root)["state"], "PENDING")

    def test_changed_request_invalidates_receipt(self):
        review_receipt.write_receipt(
            self.root, reviewer="independent", artifacts=["prompts/seg01.md"])
        (self.root / "task" / "review-request.md").write_text("# changed\n", encoding="utf-8")
        self.assertEqual(review_receipt.read_review_state(self.root)["state"], "PENDING")

    def test_skip_receipt_is_not_reviewed(self):
        review_receipt.write_skip(self.root, confirmation_id="u-1", reason="not now")
        state = review_receipt.read_review_state(self.root)
        self.assertEqual(state["state"], "USER_SKIPPED")
        self.assertEqual(state["basis"]["user_confirmation_id"], "u-1")

    def test_no_receipt_is_pending(self):
        self.assertEqual(review_receipt.read_review_state(self.root),
                         {"state": "PENDING", "basis": {}})

    def test_traversal_artifact_is_rejected(self):
        with self.assertRaises(ValueError):
            review_receipt.write_receipt(
                self.root, reviewer="independent", artifacts=["../outside.md"])

    def test_missing_request_is_rejected(self):
        (self.root / "task" / "review-request.md").unlink()
        with self.assertRaises(ValueError):
            review_receipt.write_receipt(
                self.root, reviewer="independent", artifacts=["prompts/seg01.md"])

    def test_invalid_receipt_reports_explicit_code(self):
        review_receipt.write_receipt(
            self.root, reviewer="independent", artifacts=["prompts/seg01.md"])
        path = self.root / "task" / "reviews" / "receipt.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["reviewer"] = ""
        path.write_text(json.dumps(doc), encoding="utf-8")
        state = review_receipt.inspect_review_state(self.root)
        self.assertEqual(state["state"], "PENDING")
        self.assertEqual(state["errors"][0]["code"], review_receipt.INVALID_REVIEW)

    def test_stable_artifact_ids_disambiguate_same_stem(self):
        (self.root / "a").mkdir()
        (self.root / "b").mkdir()
        (self.root / "a" / "seg01.md").write_text("a", encoding="utf-8")
        (self.root / "b" / "seg01.md").write_text("b", encoding="utf-8")
        first = review_receipt.artifact_id("a/seg01.md")
        second = review_receipt.artifact_id("b/seg01.md")
        self.assertNotEqual(first, second)
        self.assertEqual(first, review_receipt.artifact_id("a\\seg01.md"))
        self.assertEqual(first, review_receipt.artifact_id("./a/seg01.md"))

    def test_duplicate_artifact_is_rejected(self):
        with self.assertRaises(ValueError):
            review_receipt.write_receipt(
                self.root, reviewer="independent",
                artifacts=["prompts/seg01.md", "./prompts/seg01.md"])

    def test_checker_reports_invalid_receipt(self):
        review_receipt.write_receipt(
            self.root, reviewer="independent", artifacts=["prompts/seg01.md"])
        path = self.root / "task" / "reviews" / "receipt.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["reviewed_artifacts"][0]["artifact_sha256"] = "0" * 64
        path.write_text(json.dumps(doc), encoding="utf-8")
        contract = json.loads((REPO / "core" / "quality" / "route-units.json").read_text(encoding="utf-8"))
        res = cd.Result()
        cd.check_route(self.root, contract, "dance", "design_only",
                       "silent_choreography", res)
        self.assertIn("E_REVIEW_RECEIPT_INVALID",
                      {e.get("code") for e in res.errors})

    def test_h3av_review_write_and_skip(self):
        import subprocess
        cli = REPO / "scripts" / "h3av.py"
        write = subprocess.run(
            [sys.executable, str(cli), "review", "write", "--project", str(self.root),
             "--reviewer", "independent", "--artifact", "prompts/seg01.md"],
            capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(write.returncode, 0, write.stdout + write.stderr)
        self.assertEqual(review_receipt.read_review_state(self.root)["state"], "REVIEWED")
        skip = subprocess.run(
            [sys.executable, str(cli), "review", "skip", "--project", str(self.root),
             "--confirmation-id", "u-2"],
            capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(skip.returncode, 0, skip.stdout + skip.stderr)
        # A valid review outranks a skip receipt.
        self.assertEqual(review_receipt.read_review_state(self.root)["state"], "REVIEWED")


if __name__ == "__main__":
    unittest.main()
