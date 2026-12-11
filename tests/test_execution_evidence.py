# -*- coding: utf-8 -*-
"""Execution evidence: task-state + run.json -> gate-status/v3 execution."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import execution_evidence  # noqa: E402
import gate_status  # noqa: E402


class ExecutionEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "runs" / "task-1").mkdir(parents=True)
        (self.root / "runs" / "run-1").mkdir(parents=True)
        (self.root / "output").mkdir()
        (self.root / "output" / "merged.mp4").write_bytes(b"video")
        self.state = {
            "schema": "task-state/v1",
            "task_id": "task-1",
            "run_id": "run-1",
            "runner": "runner/run_all.py",
            "state": "completed",
            "started_at": "2026-12-12T01:00:00+00:00",
            "finished_at": "2026-12-12T01:05:00+00:00",
            "exit_code": 0,
            "error": None,
        }
        self.run = {
            "run_id": "run-1",
            "runner": "runner/run_all.py",
            "engine": "tela",
            "merged_file": "output/merged.mp4",
            "segments": [],
        }

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self):
        (self.root / "runs" / "task-1" / "task-state.json").write_text(
            json.dumps(self.state, ensure_ascii=False), encoding="utf-8")
        (self.root / "runs" / "run-1" / "run.json").write_text(
            json.dumps(self.run, ensure_ascii=False), encoding="utf-8")

    def test_completed_task_with_output_is_generated(self):
        self._write()
        got = execution_evidence.read_execution(self.root)
        self.assertEqual(got["state"], "GENERATED")
        self.assertEqual(got["evidence"]["run_id"], "run-1")
        self.assertEqual(got["evidence"]["outputs"][0]["path"], "output/merged.mp4")
        self.assertEqual(got["evidence"]["outputs"][0]["sha256"],
                         hashlib.sha256(b"video").hexdigest())
        gate = gate_status.build(self.root, "dance", "design", "design_only", [], [],
                                 {"fingerprint": "a" * 64, "sources": []})
        self.assertEqual(gate["execution"]["state"], "GENERATED")
        self.assertEqual(gate_status.validate(gate), [])

    def test_running_task_is_not_run_even_if_old_output_exists(self):
        self.state.update(state="running", started_at=None, finished_at=None)
        self._write()
        self.assertEqual(execution_evidence.read_execution(self.root)["state"], "NOT_RUN")

    def test_failed_task_is_failed(self):
        self.state.update(state="failed", error="boom")
        self._write()
        got = execution_evidence.read_execution(self.root)
        self.assertEqual(got["state"], "FAILED")
        self.assertEqual(got["evidence"]["error"], "boom")

    def test_completed_without_merged_is_not_generated(self):
        self._write()
        (self.root / "output" / "merged.mp4").unlink()
        self.assertEqual(execution_evidence.read_execution(self.root)["state"], "NOT_RUN")

    def test_no_task_state_is_not_run(self):
        self.assertEqual(execution_evidence.read_execution(self.root)["state"], "NOT_RUN")

    def test_run_id_mismatch_is_not_evidence(self):
        self._write()
        self.run["run_id"] = "run-2"
        (self.root / "runs" / "run-1" / "run.json").write_text(
            json.dumps(self.run, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(execution_evidence.read_execution(self.root)["state"], "NOT_RUN")

    def test_runner_comes_from_task_state(self):
        self.state["runner"] = "runner/custom.py"
        self._write()
        got = execution_evidence.read_execution(self.root)
        self.assertEqual(got["evidence"]["runner"], "runner/custom.py")

    def test_capability_snapshot_without_run_is_ready(self):
        (self.root / "task").mkdir()
        (self.root / "project.json").write_text(json.dumps({
            "engine": "tela", "checkpoint": "ckpt.safetensors", "mode": "dance",
        }), encoding="utf-8")
        (self.root / "task" / "compiled-execution-context.json").write_text(
            json.dumps({"snapshot_type": "compiled-execution-context/v1",
                        "project": {"engine": "tela"}, "facts": [],
                        "sources": {}}), encoding="utf-8")
        got = execution_evidence.read_execution(self.root)
        self.assertEqual(got["state"], "READY")
        self.assertEqual(got["evidence"]["engine"], "tela")
        self.assertEqual(got["evidence"]["model"], "ckpt.safetensors")
        gate = gate_status.build(self.root, "dance", "design", "design_only", [], [],
                                 {"fingerprint": "a" * 64, "sources": []})
        self.assertEqual(gate["execution"]["state"], "READY")
        self.assertEqual(gate_status.validate(gate), [])


if __name__ == "__main__":
    unittest.main()
