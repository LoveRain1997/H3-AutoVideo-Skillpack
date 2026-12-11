# -*- coding: utf-8 -*-
"""Tela 长视频窗口策略：静态门禁 + 运行期日志判定。

新合同（engine-lock / tela-window-plan）：
  - 15 s 不再是 Tela 通用上限；single_pass ≤651 帧，超出走 windowed_long_video；
  - windowed 的窗口数由构建期计算，运行期日志必须精确等于 expected_windows；
  - HTTP serve 的请求级 window_* 不生效，窗口化第一阶段只走 cli。
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
for extra in (REPO / "runner", REPO / "tools"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))
import run_all  # noqa: E402
import tela_window_plan  # noqa: E402


class WindowPolicy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3sp_")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.addCleanup(setattr, run_all, "BASE", run_all.BASE)
        self.addCleanup(setattr, run_all, "LOG_FILE", run_all.LOG_FILE)
        run_all.BASE = self.tmp
        run_all.LOG_FILE = self.tmp / "run.log"

    def problems(self, args, scenes=None, transport="server"):
        scenes = scenes if scenes is not None else [{"id": "S01", "seconds": 13.38}]
        policy = {"tela_serve_args": args, "tela_transport": transport}
        return run_all.tela_single_pass_problems(policy, scenes, 24)

    def test_server_good_policy_passes(self):
        self.assertEqual(self.problems(
            '--checkpoint "x.safetensors" --window-frames 362 --window-rope global'), [])

    def test_cli_does_not_need_serve_args(self):
        self.assertEqual(self.problems(None, transport="cli"), [])

    def test_server_missing_serve_args_fails(self):
        out = self.problems(None)
        self.assertIn("缺 tela_serve_args", out[0])
        self.assertIn("328", out[0])

    def test_server_missing_window_frames_fails(self):
        out = self.problems("--window-rope global")
        self.assertTrue(any("缺 --window-frames" in x for x in out), out)

    def test_auto_is_not_positive_integer(self):
        out = self.problems("--window-frames auto --window-rope global")
        self.assertTrue(any("不是正整数" in x for x in out), out)

    def test_too_small_fails(self):
        out = self.problems("--window-frames 300 --window-rope global")
        self.assertTrue(any("小于本工程所需" in x and "328" in x for x in out), out)

    def test_local_rope_fails(self):
        out = self.problems("--window-frames 362 --window-rope local")
        self.assertTrue(any("global" in x and "local" in x for x in out), out)

    def test_missing_rope_fails(self):
        out = self.problems("--window-frames 362")
        self.assertTrue(any("缺 --window-rope" in x for x in out), out)

    def test_20s_single_pass_is_allowed(self):
        scenes = [{"id": "S01", "seconds": 20, "render_strategy": "single_pass"}]
        self.assertEqual(self.problems(
            "--window-frames 482 --window-rope global", scenes), [])

    def test_30s_single_pass_is_rejected(self):
        scenes = [{"id": "S01", "seconds": 30, "render_strategy": "single_pass"}]
        out = self.problems(
            "--window-frames 720 --window-rope global", scenes)
        self.assertTrue(any("超过上游单次能力点" in x for x in out), out)

    def test_windowed_skips_serve_gate(self):
        scenes = [{"id": "S01", "seconds": 30, "render_strategy": "windowed_long_video"}]
        self.assertEqual(self.problems(None, scenes, transport="server"), [])

    def test_parse_window_args(self):
        self.assertEqual(run_all.tela_window_args(
            "--window-frames 362 --window-rope global"), (362, "global"))
        self.assertEqual(run_all.tela_window_args("--window-frames 0"), ("0", None))
        self.assertEqual(run_all.tela_window_args(
            "--window-frames=328 --window-rope=local"), (328, "local"))


class Planner(unittest.TestCase):
    def test_frame_grid(self):
        self.assertEqual(tela_window_plan.frames_from_seconds(15, 24), 362)
        self.assertTrue(tela_window_plan.grid_ok(124))
        self.assertFalse(tela_window_plan.grid_ok(120))

    def test_window_count_matches_upstream_examples(self):
        self.assertEqual(tela_window_plan.window_count(209, 124, 22), 2)
        self.assertEqual(tela_window_plan.window_count(226, 124, 22), 2)
        self.assertEqual(tela_window_plan.window_count(227, 124, 22), 3)
        self.assertEqual(tela_window_plan.window_count(362, 141, 22), 3)

    def test_auto_picks_windowed_over_27s(self):
        p = tela_window_plan.plan(seconds=30)
        self.assertEqual(p["render_strategy"], "windowed_long_video")
        self.assertGreater(p["expected_windows"], 1)

    def test_window_plan_rejects_wrong_block_count(self):
        p = tela_window_plan.plan(seconds=30, frames=124, overlap=22, render_strategy="windowed_long_video")
        errs = tela_window_plan.validate_plan(p, prompt="one block", transport="cli")
        self.assertTrue(any("prompt blocks" in e for e in errs), errs)
        ok = " || ".join(["block"] * p["expected_windows"])
        self.assertEqual(tela_window_plan.validate_plan(p, prompt=ok, transport="cli"), [])

    def test_server_windowed_rejected(self):
        p = tela_window_plan.plan(seconds=30, frames=124, overlap=22, render_strategy="windowed_long_video")
        errs = tela_window_plan.validate_plan(p, prompt="", transport="server")
        self.assertTrue(any("只允许 tela_transport=cli" in e for e in errs), errs)


class WindowLogVerdict(unittest.TestCase):
    def test_expected_two_gets_six_rejected(self):
        text = "total_t=97 (328f) W=27 (90f) S=15 O=12 windows=6 rope=local blend=pin"
        ok, detail, observed = run_all.tela_window_log_verdict(text, expected=2)
        self.assertFalse(ok)
        self.assertEqual(observed, 6)
        self.assertIn("windows=6", detail)

    def test_expected_two_gets_two_ok(self):
        ok, detail, _ = run_all.tela_window_log_verdict("windows=2 rope=global", expected=2)
        self.assertTrue(ok, detail)

    def test_single_pass_no_record_ok(self):
        ok, detail, _ = run_all.tela_window_log_verdict(
            "loaded ... sampling 1/6 ...\nsaved out.mp4", expected=1)
        self.assertTrue(ok, detail)

    def test_windowed_no_record_is_unverified(self):
        ok, detail, _ = run_all.tela_window_log_verdict("saved out.mp4", expected=3)
        self.assertFalse(ok)
        self.assertIn("UNVERIFIED", detail)


class Monitor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3spm_")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.addCleanup(setattr, run_all, "BASE", run_all.BASE)
        self.addCleanup(setattr, run_all, "LOG_FILE", run_all.LOG_FILE)
        run_all.BASE = self.tmp
        run_all.LOG_FILE = self.tmp / "run.log"

    def test_wrong_window_product_is_moved_out(self):
        log = self.tmp / "tela-server.log"
        log.write_text("boot ok\n", encoding="utf-8")
        prod = self.tmp / "segments" / "S01.mp4"
        prod.parent.mkdir()
        prod.write_bytes(b"x" * 1024)
        mon = run_all.TelaWindowMonitor(log, expected=2)
        with log.open("a", encoding="utf-8") as f:
            f.write("total_t=97 (328f) W=27 (90f) S=15 O=12 windows=6 rope=global\n")
        with self.assertRaises(RuntimeError) as ctx:
            mon.check("视频段 S01", prod)
        self.assertIn("窗口合同不一致", str(ctx.exception))
        self.assertFalse(prod.exists())
        self.assertTrue((prod.parent / "S01.badwindows.mp4").is_file())

    def test_missing_log_is_unverified(self):
        mon = run_all.TelaWindowMonitor(self.tmp / "nope.log")
        with self.assertRaises(RuntimeError):
            mon.check("视频段 S01", None)

    def test_clean_log_passes(self):
        log = self.tmp / "tela-server.log"
        log.write_text("boot ok\n", encoding="utf-8")
        mon = run_all.TelaWindowMonitor(log)
        with log.open("a", encoding="utf-8") as f:
            f.write("saved S01.mp4\n")
        mon.check("视频段 S01", None)


class OomHint(unittest.TestCase):
    def test_oom_detected(self):
        hint = run_all.tela_oom_hint("CUDA out of memory. Tried to allocate 2.00 GiB")
        self.assertIn("显存不足", hint)

    def test_other_error_not_misreported(self):
        self.assertEqual(run_all.tela_oom_hint("prompt is empty"), "")


if __name__ == "__main__":
    unittest.main()
