"""任务骨架校验的两条诚实性回归：

1. 提示词文件名跟 task/build-config.json 的 scenes.prompt_file 走——短剧 jobNN.md
   不能被写死的 segNN.md 误报；
2. --fix 覆盖任务文件前必须留底（.scaffold_backup/），不能无备份直接改写用户文件。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "verify_task_scaffold.py"


def make_task(root: Path, prompt_pattern: str) -> Path:
    task = root / "task_x"
    for d in ("task", "prompts", "segments", "reference"):
        (task / d).mkdir(parents=True, exist_ok=True)
    (task / "task" / "build.py").write_text("# stub\n", encoding="utf-8")
    (task / "task" / "build-config.json").write_text(
        json.dumps({"schema": "build-config/v1",
                    "scenes": {"prompt_file": prompt_pattern}}, ensure_ascii=False),
        encoding="utf-8")
    (task / "project.json").write_text(
        json.dumps({"scenes": [{"id": "S01"}, {"id": "S02"}]}), encoding="utf-8")
    for name in ("execution-policy.json", "reference-map.json", "全部提示词合并.md",
                 "extra_model_paths.yaml", "workflow.api.json"):
        (task / name).write_text("{}\n", encoding="utf-8")
    for i in (1, 2):
        name = prompt_pattern.replace("{nn}", f"{i:02d}")
        p = task / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("## H3 BODY (English only)\nbody\n", encoding="utf-8")
    return task


def run(task: Path, *args: str) -> tuple[int, str]:
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
               PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, "-X", "utf8", "-B", str(TOOL), str(task), *args],
                       capture_output=True, text=True, encoding="utf-8", env=env)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


class PromptNamingTests(unittest.TestCase):
    def test_drama_job_prompts_are_not_reported_missing(self):
        with tempfile.TemporaryDirectory(prefix="h3scaffold_") as tmp:
            task = make_task(Path(tmp), "prompts/job{nn}.md")
            _, out = run(task)
            self.assertNotIn("缺失 prompts/job01.md", out)
            self.assertNotIn("缺失 prompts/seg01.md", out)

    def test_dance_seg_prompts_still_checked(self):
        with tempfile.TemporaryDirectory(prefix="h3scaffold_") as tmp:
            task = make_task(Path(tmp), "prompts/seg{nn}.md")
            (task / "prompts" / "seg01.md").unlink()
            _, out = run(task)
            self.assertIn("缺失 prompts/seg01.md", out)


class FixBackupTests(unittest.TestCase):
    def test_fix_backs_up_before_overwriting(self):
        with tempfile.TemporaryDirectory(prefix="h3scaffold_") as tmp:
            task = make_task(Path(tmp), "prompts/seg{nn}.md")
            local = task / "run_all.py"
            local.write_text("# user edited\n", encoding="utf-8")
            code, out = run(task, "--fix")
            self.assertIn("旧文件已备份", out)
            backups = list((task / ".scaffold_backup").glob("run_all.py.*"))
            self.assertTrue(backups, out)
            self.assertIn("user edited", backups[0].read_text(encoding="utf-8"))


class TemplateDriftTests(unittest.TestCase):
    """2026-12-13：v01 的 run_all.py 与 00:51 那版模板逐字节一致，门禁却说「禁止手改」。模板后来改了，不是有人改它。"""

    @staticmethod
    def git(repo: Path, *args: str) -> None:
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                        "-c", "commit.gpgsign=false", *args], capture_output=True, check=True)

    def test_older_template_copy_is_not_reported_as_hand_edited(self):
        with tempfile.TemporaryDirectory(prefix="h3scaffold_") as tmp:
            root = Path(tmp)
            repo = root / "repo"
            (repo / "runner").mkdir(parents=True)
            (repo / "templates").mkdir()
            trio = {"run_all.py": "runner/run_all.py", "start_gen.ps1": "templates/start_gen.ps1",
                    "一键启动.bat": "templates/一键启动.bat"}
            for rel in trio.values():
                (repo / rel).write_text("rem v1\n", encoding="utf-8")
            self.git(repo, "init", "-q")
            self.git(repo, "add", "-A")
            self.git(repo, "commit", "-q", "-m", "v1")
            task = make_task(root, "prompts/seg{nn}.md")
            for name, rel in trio.items():
                shutil.copyfile(repo / rel, task / name)
            _, out = run(task, "--skillpack-root", str(repo))
            self.assertNotIn("run_all.py", out)

            (repo / "runner" / "run_all.py").write_text("rem v2\n", encoding="utf-8")  # 模板升级，工程里的副本没动
            self.git(repo, "add", "-A")
            self.git(repo, "commit", "-q", "-m", "v2")
            _, out = run(task, "--skillpack-root", str(repo))
            self.assertIn("run_all.py 是旧版模板的原样副本", out)
            self.assertNotIn("run_all.py 与模板不一致", out)

            (task / "run_all.py").write_text("rem hacked\n", encoding="utf-8")  # 这才是手改
            _, out = run(task, "--skillpack-root", str(repo))
            self.assertIn("run_all.py 与模板不一致", out)


if __name__ == "__main__":
    unittest.main()
