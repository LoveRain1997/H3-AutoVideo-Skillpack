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


if __name__ == "__main__":
    unittest.main()
