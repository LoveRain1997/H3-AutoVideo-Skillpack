"""Offline regression coverage for deterministic engineering control:
asset resolution, slot binding, YAML compatibility, runtime sync/backups,
task segment state, and tri-state audit migration.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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

    def test_template_histories_are_batched_and_git_failure_is_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            project = Path(tmp) / "proj"
            (repo / "runner").mkdir(parents=True)
            (repo / "templates").mkdir(parents=True)
            (project / "task").mkdir(parents=True)
            (repo / "runner" / "run_all.py").write_text("# new runner\n", encoding="utf-8")
            (repo / "templates" / "build.py").write_text("# new build\n", encoding="utf-8")
            (project / "run_all.py").write_text("# old runner\n", encoding="utf-8")
            (project / "task" / "build.py").write_text("# old build\n", encoding="utf-8")
            with mock.patch.object(runtime_sync, "_git_run",
                                   return_value=(False, "", "PermissionError: git denied")) as git:
                plan = runtime_sync.plan_runtime(project, repo)
            self.assertEqual(git.call_count, 1)
            stale = [r for r in plan["files"] if r["status"] == "outdated"]
            self.assertEqual(len(stale), 2)
            for row in stale:
                self.assertEqual(row["template_provenance"], "unverifiable")
                self.assertFalse(row["old_template"])
                self.assertTrue(row["user_modified"])
                self.assertIn("PermissionError", row["provenance_note"])

    def test_template_provenance_distinguishes_old_copy_and_user_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            template = repo / "runner" / "run_all.py"
            template.parent.mkdir(parents=True)
            template.write_text("# new\n", encoding="utf-8")
            dst = Path(tmp) / "run_all.py"
            dst.write_text("# old\n", encoding="utf-8")
            old_blob = "a" * 40
            history_line = f":100644 100644 {old_blob} {'b' * 40} M\trunner/run_all.py\n"
            with mock.patch.object(runtime_sync, "_git_run",
                                   side_effect=[(True, history_line, ""),
                                                (True, old_blob + "\n", "")]):
                self.assertTrue(runtime_sync.is_untouched_older_template(repo, dst, template))
            with mock.patch.object(runtime_sync, "_git_run",
                                   side_effect=[(True, history_line, ""),
                                                (True, "c" * 40 + "\n", "")]):
                provenance = runtime_sync.template_provenance(repo, dst, template)
            self.assertEqual(provenance["status"], "user_modified")
            self.assertFalse(provenance["old_template"])


class AtomicWriteRegressionTests(unittest.TestCase):
    def test_audit_backup_prune_runs_only_after_successful_replace(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "prompt-audit.md"
            raw = b"old audit\n"
            path.write_bytes(raw)
            backups = []
            for index in range(5):
                backup = Path(tmp) / f"prompt-audit.{index}.bak"
                backup.write_text(f"backup {index}", encoding="utf-8")
                os.utime(backup, (1000 + index, 1000 + index))
                backups.append(backup)
            with mock.patch.object(Path, "replace", side_effect=OSError("disk locked")):
                with self.assertRaises(OSError):
                    review_coverage._atomic_write_preserving(raw, path, "new audit\n")
            self.assertEqual(path.read_bytes(), raw)
            self.assertTrue(all(backup.is_file() for backup in backups))

    def test_runner_atomic_state_write_uses_unique_temp_and_reports_failure(self):
        spec = importlib.util.spec_from_file_location("_h3_runner_atomic", ROOT / "runner" / "run_all.py")
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "state.json"
            with mock.patch.object(runner.tempfile, "mkstemp",
                                   wraps=runner.tempfile.mkstemp) as mkstemp:
                runner._atomic_write_text(target, "hello\n")
            self.assertTrue(mkstemp.called)
            self.assertEqual(target.read_text(encoding="utf-8"), "hello\n")
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["state.json"])
            state = Path(tmp) / "task-state.json"
            state.write_text('{"state":"running"}', encoding="utf-8")
            with mock.patch.dict(os.environ, {"H3AV_TASK_STATE": str(state)}), \
                    mock.patch.object(runner, "_atomic_write_text", side_effect=OSError("locked")), \
                    mock.patch("sys.stderr") as stderr:
                runner._task_update(state="failed")
            self.assertIn("update failed", stderr.write.call_args_list[0].args[0])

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
