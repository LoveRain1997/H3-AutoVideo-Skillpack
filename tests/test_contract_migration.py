# -*- coding: utf-8 -*-
"""Legacy contract migration scanner: classify, never fabricate."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import migrate_contract_artifacts as mig  # noqa: E402


class ContractMigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "task").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def _context(self, **extra):
        doc = {"route": "dance", "unit": "unit-1", "source_mode": "create_from_image",
               "delivery_scope": "design_only"}
        doc.update(extra)
        (self.root / "task" / "creative_context.json").write_text(
            json.dumps(doc), encoding="utf-8")

    def test_legacy_task_type_dance_is_blocked_not_guessed(self):
        self._context(task_type="dance")
        doc = mig.scan(self.root)
        self.assertEqual(doc["status"], "BLOCKED")
        self.assertEqual(doc["items"][0]["code"], "LEGACY_TASK_TYPE_UNMAPPED")

    def test_known_v1_task_type_is_manual_not_auto_rewritten(self):
        self._context(task_type="silent_choreography")
        doc = mig.scan(self.root)
        self.assertEqual(doc["status"], "ACTION_REQUIRED")
        self.assertEqual(doc["items"][0]["status"], "MANUAL")

    def test_old_music_analysis_requires_reanalysis(self):
        (self.root / "task" / "music-analysis.json").write_text(
            json.dumps({"has_music": True}), encoding="utf-8")
        doc = mig.scan(self.root)
        self.assertEqual(doc["items"][0]["code"], "LEGACY_MUSIC_NEEDS_REANALYSIS")

    def test_prose_review_is_not_a_receipt(self):
        (self.root / "task" / "art-review.md").write_text("# review\n", encoding="utf-8")
        doc = mig.scan(self.root)
        self.assertEqual(doc["items"][0]["status"], "LEGACY_REVIEW_UNRECEIPTED")

    def test_apply_writes_report_and_leaves_sources_untouched(self):
        self._context(task_type="dance")
        before = (self.root / "task" / "creative_context.json").read_bytes()
        doc = mig.apply(self.root)
        self.assertEqual(doc["schema"], "contract-migration/v1")
        self.assertTrue((self.root / "task" / "contract-migration.json").is_file())
        self.assertEqual(before, (self.root / "task" / "creative_context.json").read_bytes())

    def test_h3av_cli_scan_and_apply(self):
        import subprocess
        self._context(task_type="dance")
        cli = REPO / "scripts" / "h3av.py"
        scan = subprocess.run([sys.executable, str(cli), "migrate-contracts", str(self.root)],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(scan.returncode, 1)  # BLOCKED is a non-zero verdict
        self.assertIn("LEGACY_TASK_TYPE_UNMAPPED", scan.stdout)
        applied = subprocess.run([sys.executable, str(cli), "migrate-contracts", str(self.root),
                                  "--apply"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(applied.returncode, 1)
        self.assertTrue((self.root / "task" / "contract-migration.json").is_file())


if __name__ == "__main__":
    unittest.main()
