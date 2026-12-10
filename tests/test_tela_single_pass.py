# -*- coding: utf-8 -*-
"""TELA_SINGLE_PASS_POLICY：静态门禁 + 运行期日志判定（2026-12-09 定稿）。

规则本身是执行合同，不是可调参数：
  每段 ≤15 s → 一窗装得下；窗口参数以 tela_serve_args 为唯一来源，固定 384 帧 / rope=global；
  0 / auto / 偏小 / local 全部判错；运行期只信 serve 日志，windows>1 即中止。
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "runner") not in sys.path:
    sys.path.insert(0, str(REPO / "runner"))
import run_all  # noqa: E402

GOOD = '--checkpoint "x.safetensors" --window-frames 384 --window-rope global'


class SinglePassPolicy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3sp_")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.addCleanup(setattr, run_all, "BASE", run_all.BASE)
        self.addCleanup(setattr, run_all, "LOG_FILE", run_all.LOG_FILE)
        run_all.BASE = self.tmp
        run_all.LOG_FILE = self.tmp / "run.log"

    def problems(self, args, scenes=None):
        scenes = scenes if scenes is not None else [{"id": "S01", "seconds": 13.38}]
        policy = {"tela_serve_args": args} if args is not None else {}
        return run_all.tela_single_pass_problems(policy, scenes, 24)

    def test_good_policy_passes(self):
        self.assertEqual(self.problems(GOOD), [])

    def test_signed_form_passes(self):
        self.assertEqual(self.problems("--window-frames=384 --window-rope=global"), [])

    def test_missing_serve_args_fails(self):
        out = self.problems(None)
        self.assertIn("缺 tela_serve_args", out[0])
        self.assertIn("384", out[0])

    def test_missing_window_frames_fails(self):
        out = self.problems("--window-rope global")
        self.assertTrue(any("缺 --window-frames" in x for x in out))
        self.assertTrue(any("384" in x for x in out))

    def test_zero_is_auto_and_banned(self):
        out = self.problems("--window-frames 0 --window-rope global")
        self.assertTrue(any("auto" in x and "禁止" in x for x in out), out)

    def test_auto_banned(self):
        out = self.problems("--window-frames auto --window-rope global")
        self.assertTrue(any("不是正整数" in x for x in out), out)

    def test_too_small_fails(self):
        out = self.problems("--window-frames 328 --window-rope global")
        self.assertTrue(any("小于本工程所需" in x and "384" in x for x in out), out)

    def test_local_rope_fails(self):
        out = self.problems("--window-frames 384 --window-rope local")
        self.assertTrue(any("global" in x and "local" in x for x in out), out)

    def test_missing_rope_fails(self):
        out = self.problems("--window-frames 384")
        self.assertTrue(any("缺 --window-rope" in x for x in out), out)

    def test_required_grows_past_384_for_overlong_segment(self):
        # 20 s 属于违规超长段：门禁同时报「超过 15 s」和窗口帧数不足
        need = run_all.tela_required_window_frames([{"seconds": 20}], 24)
        self.assertGreater(need, run_all.TELA_SINGLE_PASS_FRAMES)
        out = self.problems("--window-frames 384 --window-rope global", [{"id": "S01", "seconds": 20}])
        self.assertTrue(any("小于本工程所需" in x for x in out), out)

    def test_parse_window_args(self):
        self.assertEqual(run_all.tela_window_args(GOOD), (384, "global"))
        self.assertEqual(run_all.tela_window_args("--window-frames 0"), ("0", None))
        self.assertEqual(run_all.tela_window_args("--window-frames=328 --window-rope=local"), (328, "local"))


class WindowLogVerdict(unittest.TestCase):
    def test_six_windows_rejected(self):
        text = "total_t=97 (328f) W=27 (90f) S=15 O=12 windows=6 rope=local blend=pin"
        ok, detail = run_all.tela_window_log_verdict(text)
        self.assertFalse(ok)
        self.assertIn("windows=6", detail)

    def test_one_window_ok(self):
        ok, detail = run_all.tela_window_log_verdict("windows=1 rope=global")
        self.assertTrue(ok, detail)

    def test_no_record_is_single_pass(self):
        # v0.4.31 单次采样不打印窗口行
        ok, detail = run_all.tela_window_log_verdict("loaded ... sampling 1/6 ...\nsaved out.mp4")
        self.assertTrue(ok, detail)
        self.assertIn("无分窗记录", detail)

    def test_context_window_without_count_is_unverified(self):
        ok, detail = run_all.tela_window_log_verdict("context_window plan total_t=97")
        self.assertFalse(ok)
        self.assertIn("无法确认", detail)


class Monitor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3spm_")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.addCleanup(setattr, run_all, "BASE", run_all.BASE)
        self.addCleanup(setattr, run_all, "LOG_FILE", run_all.LOG_FILE)
        run_all.BASE = self.tmp
        run_all.LOG_FILE = self.tmp / "run.log"

    def test_multiwindow_product_is_moved_out(self):
        log = self.tmp / "tela-server.log"
        log.write_text("boot ok\n", encoding="utf-8")
        prod = self.tmp / "segments" / "S01.mp4"
        prod.parent.mkdir()
        prod.write_bytes(b"x" * 1024)
        mon = run_all.TelaWindowMonitor(log)
        with log.open("a", encoding="utf-8") as f:
            f.write("total_t=97 (328f) W=27 (90f) S=15 O=12 windows=6 rope=local\n")
        with self.assertRaises(RuntimeError) as ctx:
            mon.check("视频段 S01", prod)
        self.assertIn("单窗合同被破坏", str(ctx.exception))
        self.assertFalse(prod.exists())
        self.assertTrue((prod.parent / "S01.multiwindow.mp4").is_file())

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
        mon.check("视频段 S01", None)          # 不抛异常


class OomHint(unittest.TestCase):
    def test_oom_detected(self):
        hint = run_all.tela_oom_hint("CUDA out of memory. Tried to allocate 2.00 GiB")
        self.assertIn("显存不足", hint)
        self.assertIn("不会为了过显存自动分窗", hint)

    def test_other_error_not_misreported(self):
        self.assertEqual(run_all.tela_oom_hint("prompt is empty"), "")


if __name__ == "__main__":
    unittest.main()
