# -*- coding: utf-8 -*-
"""gate-status/v3 builder contracts (2026-12-11 C1)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import creative_context_resolver as ccr  # noqa: E402
import gate_status  # noqa: E402


class GateStatusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "refs").mkdir()
        (self.root / "refs" / "a.png").write_bytes(b"x")
        self.ctx = {
            "schema_version": "creative-context/v2",
            "task": {"route": "dance", "unit": "whole_music_work",
                     "task_type": "silent_choreography", "source_mode": "create_from_image",
                     "delivery_scope": "design_only"},
            "participation": {"audio": {"participation": "not_used"},
                              "lyrics": {"participation": "not_used"}},
            "user_requirements": [],
            "sources": [{"source_id": "img_01", "kind": "image", "path": "refs/a.png",
                         "content_class": "binary"}],
            "computed": {},
        }

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, ctx=None):
        p = self.root / "task" / "creative_context.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(ctx or self.ctx, ensure_ascii=False), encoding="utf-8")
        return p

    def test_build_is_schema_valid_and_has_contract_evidence(self):
        self._write()
        resolved = ccr.resolve_context(self.root)
        doc = gate_status.build(
            self.root, "dance", "design", "design_only",
            [{"artifact_id": "creative_context", "state": "VALID", "detail": "ok"}],
            [], resolved,
            {"creative_context": {"path": "task/creative_context.json",
                                  "schema": "schemas/creative-context-v2.schema.json"}})
        self.assertEqual(doc["schema_version"], "gate-status/v3")
        self.assertEqual(doc["input"]["state"], "FULL")
        self.assertEqual(doc["contract"]["state"], "PASS")
        self.assertEqual(doc["review"]["state"], "PENDING")
        self.assertEqual(doc["execution"]["state"], "NOT_RUN")
        self.assertEqual(gate_status.validate(doc), [])

    def test_missing_required_source_blocks_input(self):
        self.ctx["task"]["task_type"] = "music_only"
        self._write()
        resolved = ccr.resolve_context(self.root)
        doc = gate_status.build(self.root, "dance", "design", "design_only", [], [], resolved, {})
        self.assertEqual(doc["input"]["state"], "BLOCKED")
        self.assertTrue(any(s["requirement_state"] == "REQUIRED" and s["availability"] == "MISSING"
                            for s in doc["input"]["sources"]))
        self.assertEqual(gate_status.validate(doc), [])

    def test_context_errors_are_surfaced_by_checker_not_hidden_in_input(self):
        # A schema/condition error belongs to the contract layer.  gate-status
        # records it through contract.evidence/errors, not by silently turning
        # an unrelated input source into BLOCKED.
        self.ctx["task"]["task_type"] = "unknown_task"
        self._write()
        resolved = ccr.resolve_context(self.root)
        doc = gate_status.build(
            self.root, "dance", "design", "design_only",
            [{"artifact_id": "creative_context", "state": "BLOCKED",
              "detail": "E_CONTEXT_SCHEMA"}],
            [{"artifact_id": "creative_context", "code": "E_CONTEXT_SCHEMA",
              "message": "unknown task_type"}],
            resolved, {})
        self.assertEqual(doc["contract"]["state"], "BLOCKED")
        self.assertEqual(gate_status.validate(doc), [])


if __name__ == "__main__":
    unittest.main()
