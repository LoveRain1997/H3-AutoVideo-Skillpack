# -*- coding: utf-8 -*-
"""media_env 的任务级就绪判定。

只锁与机器无关的结构性事实：未接通执行链路的任务，无论权重和模板是否齐全，
都不许报 ready。这条以前没人测，模板一建好就容易被当成“能力可用”。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "media_env.py"


def doctor(task: str) -> dict:
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), "doctor",
                        "--task", task, "--json"],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=dict(os.environ))
    return json.loads(r.stdout)["tasks"][task]


class MediaEnvTaskTests(unittest.TestCase):
    def test_unwired_image_tasks_are_never_ready(self):
        for task in ("image.t2i", "image.i2i"):
            t = doctor(task)
            self.assertFalse(t["ready"], task)
            self.assertTrue(any("执行链路未接通" in b for b in t["blocked_by"]),
                            f"{task} 没把未接通列为阻塞：{t['blocked_by']}")

    def test_unwired_blocker_comes_first(self):
        """这条不修，权重和模板齐了也白搭，所以必须排在最前。"""
        t = doctor("image.t2i")
        self.assertIn("执行链路未接通", t["blocked_by"][0])

    def test_wired_task_is_not_blocked_by_wiring(self):
        t = doctor("video.ref2va")
        self.assertFalse(any("执行链路未接通" in b for b in t["blocked_by"]),
                         t["blocked_by"])

    def test_unknown_task_lists_known_tasks(self):
        t = doctor("nope.xyz")
        self.assertFalse(t["ready"])
        self.assertIn("image.t2i", t["known_tasks"])
        self.assertIn("video.ref2va", t["known_tasks"])


if __name__ == "__main__":
    unittest.main()
