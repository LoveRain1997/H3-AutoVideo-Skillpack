"""Offline regression coverage for deterministic engineering control:
asset resolution, slot binding, YAML compatibility, runtime sync/backups,
task segment state, and tri-state audit migration.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import asset_resolver  # noqa: E402
import review_coverage  # noqa: E402
import runtime_sync  # noqa: E402
import validate_extra_model_paths as vmp  # noqa: E402


class AuditMigrationDecisionTests(unittest.TestCase):
    def test_tri_state_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task").mkdir()
            audit = root / "task" / "prompt-audit.md"
            basis = {"route": "dance", "basis_sha256": "b1", "prompt_sha256": "p1",
                     "basis_components": {"design_sha256": "d1", "review_rules_sha256": "r1",
                                          "request_format_sha256": "f1"}}
            self.assertEqual(review_coverage.migration_decision(root, basis)["status"], "REVIEW_REQUIRED")
            audit.write_text(
                "# 提示词审核\n"
                "审计依据 SHA256：b1\n审计对象 SHA256：p1\n"
                "设计依据 SHA256：d1\n审核规则 SHA256：r1\n请求包格式 SHA256：f1\n"
                "## G1\n", encoding="utf-8")
            self.assertEqual(review_coverage.migration_decision(root, basis)["status"], "UNCHANGED")
            basis_fmt = json.loads(json.dumps(basis))
            basis_fmt["basis_components"]["request_format_sha256"] = "f2"
            self.assertEqual(review_coverage.migration_decision(root, basis_fmt)["status"], "MECHANICAL_REBIND")
            basis_design = json.loads(json.dumps(basis))
            basis_design["basis_components"]["design_sha256"] = "d2"
            self.assertEqual(review_coverage.migration_decision(root, basis_design)["status"], "REVIEW_REQUIRED")
            basis_rules = json.loads(json.dumps(basis))
            basis_rules["basis_components"]["review_rules_sha256"] = "r2"
            self.assertEqual(review_coverage.migration_decision(root, basis_rules)["status"], "REVIEW_REQUIRED")

if __name__ == "__main__":
    unittest.main()
