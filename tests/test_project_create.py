"""新建工程骨架与无人值守入口的回归。

钉三件事：
  1. `project create` 只建骨架、不伪造成品：目录 / 启动三件套 / task/build.py /
     最小 build-config / H3AutoVideo.bat / NEXT_STEPS.md，并自动登记；
  2. 目标目录非空时默认拒绝，避免把已有工程盖掉；
  3. `launcher/entry.py` 带参数转 CLI（AI 可直接调用），不带参数才开窗口。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CLI = REPO / "scripts" / "h3av.py"
ENTRY = REPO / "launcher" / "entry.py"


def run_cli(home: Path, *args: str, extra_env: dict | None = None) -> tuple[int, str]:
    env = dict(os.environ, H3AV_HOME=str(home), PYTHONUTF8="1",
               PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1",
               H3AV_DISABLE_TELA_PROBE="1")
    env.update(extra_env or {})
    r = subprocess.run([sys.executable, "-X", "utf8", "-B", str(CLI), *args],
                       capture_output=True, text=True, encoding="utf-8", env=env)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


# 工程内双 bat 默认停用（问题未清零前不进主流程），要显式开启才产出。
BATS_ON = {"H3AV_LAUNCHER_BATS": "1"}


class ProjectCreateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="h3create_"))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.projects = self.tmp / "projects"

    def test_dance_skeleton_is_created_and_registered(self):
        target = self.projects / "dance_001"
        code, out = run_cli(self.home, "project", "create", str(target),
                            "--template", "dance", "--json", extra_env=BATS_ON)
        self.assertEqual(code, 0, out)
        doc = json.loads(out)
        for rel in ("task/build.py", "run_all.py", "start_gen.ps1", "一键启动.bat",
                    "task/build-config.json", "H3AutoVideo.bat", "NEXT_STEPS.md"):
            self.assertTrue((target / rel).is_file(), rel)
        for d in ("prompts", "reference", "segments", "output", "runs"):
            self.assertTrue((target / d).is_dir(), d)
        cfg = json.loads((target / "task/build-config.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["mode"], "dance")
        self.assertEqual(cfg["scenes"]["from"], "segment_plan")
        self.assertEqual(cfg["scenes"]["prompt_file"], "prompts/seg{nn}.md")
        steps = (target / "NEXT_STEPS.md").read_text(encoding="utf-8")
        self.assertIn("config generate", steps)
        self.assertNotIn("examples/build-config", steps)
        self.assertNotIn("抄一份", steps)
        reg = json.loads((self.home / "projects" / "registry.json").read_text(encoding="utf-8"))
        self.assertEqual([p["path"] for p in reg["projects"]], [str(target.resolve())])

    def test_launcher_bats_are_opt_in(self):
        """默认不产双 bat：它们是尚未过关的入口，不能悄悄进新建工程。"""
        target = self.projects / "no_bats"
        code, out = run_cli(self.home, "project", "create", str(target))
        self.assertEqual(code, 0, out)
        self.assertFalse((target / "H3AutoVideo.bat").exists())
        self.assertFalse((target / "启动工程台.bat").exists())
        self.assertTrue((target / "一键启动.bat").is_file())

    def test_drama_skeleton_uses_job_prompts(self):
        target = self.projects / "drama_001"
        code, out = run_cli(self.home, "project", "create", str(target),
                            "--template", "drama", "--json")
        self.assertEqual(code, 0, out)
        cfg = json.loads((target / "task/build-config.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["mode"], "drama")
        self.assertEqual(cfg["scenes"]["from"], "director_plan")
        self.assertEqual(cfg["scenes"]["prompt_file"], "prompts/job{nn}.md")
        self.assertEqual(cfg["scenes"]["file"], "task/drama/drama-plan.json")

    def test_non_empty_directory_is_refused_without_force(self):
        target = self.projects / "busy"
        target.mkdir(parents=True)
        (target / "keep.txt").write_text("user data", encoding="utf-8")
        code, out = run_cli(self.home, "project", "create", str(target))
        self.assertEqual(code, 2, out)
        self.assertIn("目录非空", out)
        self.assertFalse((target / "task" / "build.py").exists())

    def test_project_bats_run_and_ui_entrypoints(self):
        target = self.projects / "dance_002"
        code, out = run_cli(self.home, "project", "create", str(target), extra_env=BATS_ON)
        self.assertEqual(code, 0, out)
        # H3AutoVideo.bat：无参=构建+生成（skill 契约），带参=透传 CLI
        run_bat = (target / "H3AutoVideo.bat").read_text(encoding="utf-8-sig")
        self.assertIn("project run", run_bat)
        self.assertIn("launcher\\entry.py", run_bat)
        self.assertIn("%*", run_bat)
        # 启动工程台.bat：无参=打开 UI 并选中本工程，pythonw 无黑框，路径相对
        ui_bat = (target / "启动工程台.bat").read_text(encoding="utf-8-sig")
        self.assertIn("--gui", ui_bat)
        self.assertIn("--project", ui_bat)
        self.assertIn("!PYW!", ui_bat)                 # pythonw（延迟展开）
        self.assertIn("EnableDelayedExpansion", ui_bat)
        self.assertIn("%~dp0", ui_bat)


class LauncherEntryTests(unittest.TestCase):
    def test_args_are_forwarded_to_cli(self):
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
                   PYTHONDONTWRITEBYTECODE="1")
        r = subprocess.run([sys.executable, "-X", "utf8", "-B", str(ENTRY), "--version"],
                           capture_output=True, text=True, encoding="utf-8", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        expected = json.loads((REPO / "VERSION.json").read_text(encoding="utf-8"))["package_version"]
        self.assertIn(expected, (r.stdout or "") + (r.stderr or ""))


if __name__ == "__main__":
    unittest.main()
