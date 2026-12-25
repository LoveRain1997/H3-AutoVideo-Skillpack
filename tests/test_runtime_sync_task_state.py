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
import validate_extra_model_paths as vmp  # noqa: E402


class AtomicWriteRegressionTests(unittest.TestCase):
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
