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


class RuntimeSyncTests(unittest.TestCase):
    def test_one_shot_sync_backup_receipt_and_ascii_bat(self):
        from tools import verify_task_scaffold as vts  # noqa: F401  (ensures helper import works)
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "DemoProj"
            (project / "task").mkdir(parents=True)
            (project / "run_all.py").write_text("# old runner\n", encoding="utf-8")
            (project / "task" / "build.py").write_text("# old build\n", encoding="utf-8")
            (project / "start_gen.ps1").write_text("# old launcher\n", encoding="utf-8")
            plan = runtime_sync.plan_runtime(project, ROOT)
            stale = {r["path"] for r in plan["files"] if r["status"] != "current"}
            self.assertTrue({"run_all.py", "task/build.py", "start_gen.ps1"} <= stale)
            receipt = runtime_sync.sync_runtime(project, repo=ROOT, apply=True)
            self.assertEqual(receipt["status"], "synced")
            self.assertTrue(receipt["verification"]["ok"])
            self.assertEqual((project / "run_all.py").read_bytes(),
                             (ROOT / "runner" / "run_all.py").read_bytes())
            self.assertEqual((project / "task" / "build.py").read_bytes(),
                             (ROOT / "templates" / "build.py").read_bytes())
            self.assertTrue(receipt["receipt"].startswith(".h3-autovideo/sync-receipts/"))
            for row in receipt["files"]:
                if row.get("backup"):
                    self.assertIn(".h3-autovideo/backups/DemoProj/", row["backup"])
                    self.assertTrue((project / row["backup"]).is_file())
            # Template BAT is pure ASCII + CRLF and passes compatibility checks.
            bat = project / "一键启动.bat"
            self.assertTrue(bat.is_file())
            bat.read_bytes().decode("ascii")
            self.assertIn(b"\r\n", bat.read_bytes())
            self.assertEqual(runtime_sync.sync_errors(project, ROOT), [])
            # Re-run is idempotent and reports up_to_date.
            again = runtime_sync.sync_runtime(project, repo=ROOT, apply=True)
            self.assertEqual(again["status"], "up_to_date")

class TaskSegmentStateTests(unittest.TestCase):
    def test_initial_segments_filters_requested_ids(self):
        import task_control
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "project.json").write_text(json.dumps({"scenes": [
                {"id": "SEG01"}, {"id": "SEG02"}, {"id": "SEG05"}]}), encoding="utf-8")
            seg = task_control._initial_segments(project, "SEG05,1")
            self.assertEqual(seg["SEG01"]["status"], "PENDING")
            self.assertEqual(seg["SEG02"]["status"], "SKIPPED")
            self.assertEqual(seg["SEG05"]["status"], "PENDING")

if __name__ == "__main__":
    unittest.main()
