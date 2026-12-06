# -*- coding: utf-8 -*-
"""Runner 自举：切到项目 .venv 解释器的方式。

Windows 上 os.execve 会以访问冲突崩掉（0xC0000005；Python 3.13 构建均可复现，连 exec
自己都崩），于是「在任务目录里 python run_all.py」这条路直接死掉，退出码也没了。Windows
改走子进程并透传退出码，POSIX 仍用 execve。

这里在临时目录里放一份 Runner 与一个最小 .venv，真跑一次，确认三件事：不会崩、切换动作
确实发生、子进程的参数与退出码原样透传。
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
RUNNER = REPO / "runner" / "run_all.py"

# 访问冲突 / 非法指令等「进程自己崩了」的退出码（Windows 侧是 unsigned 形式）
CRASH_CODES = {3221225477, 3221225479, -1073741819, -1073740791, 0xC0000005, 0xC000001D}


@unittest.skipUnless(os.name == "nt", "Windows 专属回归：os.execve 的访问冲突")
class BootstrapSwitchTests(unittest.TestCase):
    def test_switch_to_project_venv_does_not_crash_and_keeps_the_exit_code(self):
        tmp = Path(tempfile.mkdtemp(prefix="h3boot_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        shutil.copyfile(RUNNER, tmp / "run_all.py")
        # 最小 .venv：--without-pip 免掉网络；只要有 Scripts/python.exe 就行
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(tmp / ".venv")], check=True)
        (tmp / "project.json").write_text(json.dumps({"assets": [], "scenes": []}), encoding="utf-8")

        env = dict(os.environ)
        env.pop("H3AV_BOOTSTRAP_DONE", None)
        r = subprocess.run([sys.executable, str(tmp / "run_all.py"), "--check"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=env, cwd=str(tmp), timeout=300)
        out = (r.stdout or "") + (r.stderr or "")
        self.assertIn("切换到项目 .venv 解释器", out, out[-800:])
        self.assertNotIn(r.returncode, CRASH_CODES, out[-800:])
        # 子进程因为 project.json 是空壳而失败，退出码必须原样传回来（不是崩溃码）
        self.assertEqual(r.returncode, 1, out[-800:])


if __name__ == "__main__":
    unittest.main()
