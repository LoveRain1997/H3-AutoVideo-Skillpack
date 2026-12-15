# -*- coding: utf-8 -*-
"""冻结启动壳的运行时协议（launcher/entry.py + tools/runtime_paths.py）。

不依赖 PyInstaller：源文件直接模拟 `sys.frozen`，并用子进程验证启动壳
`__runtime` / `--version` 能找到 Skillpack 与真实 Python、执行外部 CLI。
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ENTRY = REPO / "launcher" / "entry.py"


def load_runtime():
    spec = importlib.util.spec_from_file_location(
        "runtime_paths_test", REPO / "tools" / "runtime_paths.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


runtime = load_runtime()


class RuntimeRootTests(unittest.TestCase):
    def test_env_root_wins_when_valid(self):
        with unittest.mock.patch.dict(os.environ, {"H3_SKILLPACK_ROOT": str(REPO)}, clear=False):
            self.assertEqual(runtime.resolve_root(), REPO.resolve())

    def test_invalid_env_is_ignored(self):
        with unittest.mock.patch.dict(os.environ, {"H3_SKILLPACK_ROOT": "Z:/no/such/root"}, clear=False):
            self.assertEqual(runtime.resolve_root(REPO), REPO.resolve())

    def test_frozen_never_uses_exe_as_python(self):
        script = REPO / "scripts" / "h3av.py"
        with unittest.mock.patch.object(sys, "frozen", True, create=True):
            with unittest.mock.patch.dict(os.environ, {"H3AV_PYTHON": sys.executable}, clear=False):
                cmd = runtime.py_cmd(script)
            with self.assertRaises(RuntimeError):
                with unittest.mock.patch.dict(os.environ, {}, clear=True), \
                        unittest.mock.patch.object(runtime.shutil, "which", return_value=None):
                    runtime.find_python()
        self.assertEqual(cmd, [sys.executable, str(script)])

    def test_project_venv_wins_over_path(self):
        with tempfile.TemporaryDirectory(prefix="h3proj_") as tmp:
            venv = Path(tmp) / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            venv.parent.mkdir(parents=True)
            venv.write_bytes(b"x")
            with unittest.mock.patch.object(sys, "frozen", True, create=True):
                self.assertEqual(runtime.find_python(tmp), [str(venv)])


class EntryProtocolTests(unittest.TestCase):
    def run_entry(self, *args, env_extra=None):
        env = dict(os.environ)
        env.pop("H3_SKILLPACK_ROOT", None)
        env.update(env_extra or {})
        return subprocess.run([sys.executable, str(ENTRY), *map(str, args)],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env, timeout=180)

    def test_runtime_report_points_at_skillpack_and_python(self):
        r = self.run_entry("__runtime")
        self.assertEqual(r.returncode, 0, r.stderr)
        doc = json.loads(r.stdout[r.stdout.index("{"):r.stdout.rindex("}") + 1])
        self.assertFalse(doc["frozen"])
        self.assertEqual(Path(doc["root"]).resolve(), REPO.resolve())
        self.assertTrue(doc["python"])
        self.assertTrue(doc["cli_exists"])
        self.assertTrue(doc["project_cli_exists"])
        self.assertTrue(doc["runner_exists"])

    def test_version_delegates_to_external_cli(self):
        r = self.run_entry("--version")
        self.assertEqual(r.returncode, 0, r.stderr)
        expected = json.loads((REPO / "VERSION.json").read_text(encoding="utf-8"))["package_version"]
        self.assertIn(expected, r.stdout)


class ProjectRunProtocolTests(unittest.TestCase):
    """project run 不能用启动壳 EXE 直接跑脚本；必须走 py_cmd。"""

    def test_project_run_uses_runtime_py_cmd(self):
        spec = importlib.util.spec_from_file_location(
            "project_cli_run_test", REPO / "tools" / "project_cli.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)

        from types import SimpleNamespace
        with tempfile.TemporaryDirectory(prefix="h3proj_") as tmp:
            root = Path(tmp)
            (root / "task").mkdir()
            (root / "task" / "build.py").write_text("", encoding="utf-8")
            (root / "run_all.py").write_text("", encoding="utf-8")
            seen = []

            class Done:
                returncode = 0

            with unittest.mock.patch.object(cli.runtime_paths, "py_cmd",
                                           side_effect=lambda s, **kw: ["FX", str(s)]), \
                    unittest.mock.patch.object(cli.subprocess, "run",
                                               side_effect=lambda cmd, **kw: seen.append(cmd) or Done()):
                args = SimpleNamespace(dir=str(root), dry_run=True, build_only=False,
                                       generate_only=False, build_arg=[], run_arg=[], json=False)
                self.assertEqual(cli.cmd_project_run(args), 0)
                self.assertEqual(len(seen), 1)
                self.assertEqual(seen[0][0], "FX")
                self.assertTrue(seen[0][1].endswith("h3av.py"))
                self.assertEqual(seen[0][2:], ["build", "--project", str(root), "--", "--dry-run"])
                seen.clear()
                args.generate_only = True
                self.assertEqual(cli.cmd_project_run(args), 0)
                self.assertEqual(seen[0][2:], ["run", "--project", str(root), "--preflight-only", "--"])
                seen.clear()
                args.generate_only = args.dry_run = False
                args.run_arg = ["--segments", "S02"]
                self.assertEqual(cli.cmd_project_run(args), 0)
                self.assertEqual([cmd[2] for cmd in seen], ["build", "run"])
                self.assertEqual(seen[1][-3:], ["--", "--segments", "S02"])


if __name__ == "__main__":
    unittest.main()
