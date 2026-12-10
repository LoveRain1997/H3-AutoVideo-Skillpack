"""任务生命周期（task-state/v1 + task-control/v1）与 Runner 段边界控制。

不启动任何模型、不连接 ComfyUI/Tela：只验证状态机、控制文件语义和
“暂停/停止只在段边界生效”的代码路径。
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"


def load(name: str, path: Path | None = None):
    path = path or (TOOLS / f"{name}.py")
    spec = importlib.util.spec_from_file_location(f"_h3_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tasks = load("task_control")
runner = load("run_all", REPO / "runner" / "run_all.py")


def make_project(root: Path) -> Path:
    (root / "task").mkdir(parents=True, exist_ok=True)
    (root / "project.json").write_text(json.dumps({
        "engine": "comfyui", "name": "task demo"}), encoding="utf-8")
    return root


def state_file(root: Path, task_id: str) -> Path:
    return root / "runs" / task_id / "task-state.json"


class TaskStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.project = make_project(Path(self.tmp.name) / "proj")

    def tearDown(self):
        self.tmp.cleanup()

    def test_start_uses_silent_as_single_argument_and_refuses_duplicate(self):
        with mock.patch.object(tasks, "_spawn_worker", return_value=12345):
            result = tasks.start_task(self.project, task_id="task-a")
        self.assertEqual(result["state"], "queued")
        self.assertIn("--run-arg=--silent", result["command"])
        self.assertIn("12345", [str(result["worker_pid"])])
        with mock.patch.object(tasks, "_spawn_worker", return_value=12345):
            with self.assertRaises(tasks.TaskError):
                tasks.start_task(self.project, task_id="task-b")

    def test_pause_resume_stop_only_change_control_not_fake_process(self):
        with mock.patch.object(tasks, "_spawn_worker", return_value=12345):
            tasks.start_task(self.project, task_id="task-a")
        paused = tasks.request_control(self.project, "task-a", "pause")
        self.assertEqual(paused["state"], "pause_requested")
        self.assertEqual(tasks.control_action(self.project, "task-a"), "pause")
        resumed = tasks.request_control(self.project, "task-a", "run")
        self.assertEqual(resumed["state"], "running")
        self.assertEqual(tasks.control_action(self.project, "task-a"), "run")
        stopped = tasks.request_control(self.project, "task-a", "stop")
        self.assertEqual(stopped["state"], "stop_requested")
        self.assertEqual(tasks.control_action(self.project, "task-a"), "stop")

    def test_worker_runs_a_non_model_command_and_writes_terminal_state(self):
        folder = self.project / "runs" / "task-a"
        folder.mkdir(parents=True)
        state = {
            "schema": tasks.STATE_SCHEMA, "task_id": "task-a",
            "project": str(self.project), "state": "queued", "phase": "queued",
            "pid": None, "worker_pid": None, "created_at": tasks.now(),
            "started_at": None, "updated_at": tasks.now(), "finished_at": None,
            "exit_code": None, "error": None,
            "command": [sys.executable, "-c", "print('stub ok', flush=True)"],
            "log": "runs/task-a/task.log", "control": "runs/task-a/control.json",
        }
        (folder / "task-state.json").write_text(json.dumps(state), encoding="utf-8")
        tasks.write_control(self.project, "task-a", "run")
        self.assertEqual(tasks._worker(folder / "task-state.json"), 0)
        final = tasks.read_state(folder / "task-state.json")
        self.assertEqual(final["state"], "completed")
        self.assertEqual(final["exit_code"], 0)
        self.assertIn("stub ok", (folder / "task.log").read_text(encoding="utf-8"))


class RunnerControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.state = self.root / "task-state.json"
        self.control = self.root / "control.json"
        self.state.write_text(json.dumps({
            "schema": "task-state/v1", "task_id": "t1", "state": "running",
            "phase": "running"}), encoding="utf-8")
        self.env = mock.patch.dict(os.environ, {
            "H3AV_TASK_STATE": str(self.state),
            "H3AV_CONTROL_FILE": str(self.control),
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _control(self, action: str):
        self.control.write_text(json.dumps({"action": action}), encoding="utf-8")

    def test_pause_waits_at_boundary_then_resumes(self):
        self._control("pause")

        def resume():
            time.sleep(0.7)
            self._control("run")

        t = threading.Thread(target=resume)
        t.start()
        runner._wait_for_control()
        t.join()
        data = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual(data["state"], "running")
        self.assertEqual(data["phase"], "running")

    def test_stop_raises_and_marks_stopping(self):
        self._control("stop")
        with self.assertRaises(runner.TaskStopped):
            runner._wait_for_control()
        data = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual(data["state"], "stopping")


if __name__ == "__main__":
    unittest.main()
