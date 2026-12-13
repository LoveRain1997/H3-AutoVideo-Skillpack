# -*- coding: utf-8 -*-
"""media_env 的任务级就绪判定。

只锁与机器无关的结构性事实：未接通执行链路的任务，无论权重和模板是否齐全，
都不许报 ready。这条以前没人测，模板一建好就容易被当成“能力可用”。
"""
from __future__ import annotations

import functools
import importlib.util
import json
import os
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "media_env.py"

# 一条用例都要问一次 doctor 的话，4 条用例 = 4 次进程 × 每次重探 torch/tela/端口。
# doctor 支持重复 --task，所以一次进程拿全部结论：结果与逐条调用等价，只是不再重复付探测成本。
WANTED = ("image.t2i", "image.i2i", "video.ref2va", "nope.xyz")


@functools.lru_cache(maxsize=None)
def doctor_report() -> dict:
    cmd = [sys.executable, "-I", "-X", "utf8", str(TOOL), "doctor", "--json"]
    for task in WANTED:
        cmd += ["--task", task]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=dict(os.environ))
    return json.loads(r.stdout)["tasks"]


def doctor(task: str) -> dict:
    return doctor_report()[task]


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


def _tool_module():
    spec = importlib.util.spec_from_file_location("media_env_under_test", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ProbeCostTests(unittest.TestCase):
    """端口探测必须是毫秒级。

    历史故障：port_open 用 settimeout(1.0)，Windows 上连本机死端口要等满超时，
    于是每次 doctor 白等 2s，测试里被放大成几十秒。探活不是业务等待，不能按秒算。
    """

    def test_probe_timeout_constant_stays_small(self):
        self.assertLessEqual(_tool_module().PROBE_TIMEOUT_S, 0.3)

    def test_closed_port_probe_returns_quickly(self):
        mod = _tool_module()
        with socket.socket() as s:                 # 拿一个刚释放的端口 = 一定没人听
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        t0 = time.perf_counter()
        self.assertFalse(mod.port_open("127.0.0.1", port))
        self.assertLess(time.perf_counter() - t0, 0.5)


if __name__ == "__main__":
    unittest.main()
