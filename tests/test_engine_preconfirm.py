# -*- coding: utf-8 -*-
"""引擎前置确认 / 项目锁定 / Tela Long Video 离线合同（不启动模型）。"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
for extra in (REPO, REPO / "tools", REPO / "runner", REPO / "tests"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))
import engine_lock  # noqa: E402
import tela_window_plan  # noqa: E402
import run_all  # noqa: E402


def load_build():
    spec = importlib.util.spec_from_file_location("h3build_engine_preconfirm",
                                                  REPO / "templates" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class EngineLockContract(unittest.TestCase):
    def test_capability_snapshot_hash_is_stable(self):
        a = engine_lock.capability_snapshot("tela")
        b = engine_lock.capability_snapshot("tela")
        self.assertEqual(engine_lock.json_sha256(a), engine_lock.json_sha256(b))
        self.assertEqual(a["duration"]["single_pass_max_frames"], 651)
        self.assertTrue(a["duration"]["windowed"])

    def test_new_lock_is_locked_and_hashed(self):
        lock = engine_lock.build_lock("tela", selected_by="user",
                                      capability=engine_lock.capability_snapshot("tela"))
        self.assertTrue(lock["locked"])
        self.assertEqual(lock["status"], "CONFIRMED")
        self.assertEqual(lock["schema"], "engine-lock/v2")
        self.assertEqual(len(lock["capability_snapshot_sha256"]), 64)

    def test_legacy_lock_is_explicitly_unconfirmed(self):
        lock = engine_lock.legacy_lock("comfyui")
        self.assertFalse(lock["locked"])
        self.assertEqual(lock["status"], "LEGACY_ENGINE_UNCONFIRMED")
        self.assertEqual(lock["selected_by"], "legacy_default")

    def test_three_sources_must_agree(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "project.json").write_text(json.dumps({
                "engine": "tela",
                "engine_lock": engine_lock.build_lock("tela")}), encoding="utf-8")
            (root / "build-config.json").write_text(json.dumps({"engine": "comfyui"}),
                                                    encoding="utf-8")
            ctx = {"execution": {"engine": "tela", "engine_locked": True}}
            (root / "creative_context.json").write_text(json.dumps(ctx), encoding="utf-8")
            errs = engine_lock.validate_sources(
                project=root / "project.json", build_config=root / "build-config.json",
                creative_context=root / "creative_context.json", require_locked=True)
            self.assertTrue(any("不一致" in e for e in errs), errs)

    def test_missing_project_engine_is_error(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "project.json"
            p.write_text(json.dumps({"engine_lock": {}}), encoding="utf-8")
            errs = engine_lock.validate_sources(project=p, require_locked=True)
            self.assertTrue(any("缺 engine" in e for e in errs), errs)


class BuildWindowContract(unittest.TestCase):
    def setUp(self):
        self.build = load_build()

    def test_build_project_rejects_missing_engine(self):
        with self.assertRaises(self.build.BuildError):
            self.build.build_project({"mode": "dance"}, [], engine="")

    def test_cf_over_15s_is_rejected_before_window_plan(self):
        notes = []
        project = {"engine": "comfyui", "output": {"fps": 24},
                   "scenes": [{"id": "S01", "seconds": 20, "prompt": "x"}]}
        with self.assertRaises(self.build.BuildError) as ctx:
            self.build.apply_window_plans({}, project, notes)
        self.assertIn("超过当前 CF 单 Job 15 s 能力", str(ctx.exception))

    def test_tela_30s_gets_computed_window_count(self):
        frames = tela_window_plan.frames_from_seconds(30, 24)
        w = tela_window_plan.choose_window_frames(frames)
        p = tela_window_plan.plan(seconds=30, frames=w, overlap=22,
                                  render_strategy="windowed_long_video")
        prompt = " || ".join(f"block {i}" for i in range(p["expected_windows"]))
        project = {"engine": "tela", "output": {"fps": 24},
                   "scenes": [{"id": "S01", "seconds": 30, "prompt": prompt}]}
        self.build.apply_window_plans({}, project, [])
        got = project["scenes"][0]
        self.assertEqual(got["render_strategy"], "windowed_long_video")
        self.assertEqual(got["window_plan"]["expected_windows"], p["expected_windows"])

    def test_tela_window_prompt_block_mismatch_fails(self):
        project = {"engine": "tela", "output": {"fps": 24},
                   "scenes": [{"id": "S01", "seconds": 30, "prompt": "one block"}]}
        with self.assertRaises(self.build.BuildError) as ctx:
            self.build.apply_window_plans({}, project, [])
        self.assertIn("prompt blocks", str(ctx.exception))


class RunnerEngineLock(unittest.TestCase):
    def test_runtime_override_to_other_engine_fails(self):
        with self.assertRaises(RuntimeError):
            run_all.validate_engine_lock({"engine": "tela"}, "comfyui")

    def test_same_engine_argument_is_compatible(self):
        engine, _ = run_all.validate_engine_lock({"engine": "tela"}, "tela")
        self.assertEqual(engine, "tela")

    def test_legacy_lock_requires_confirmation(self):
        engine, warnings = run_all.validate_engine_lock({
            "engine": "comfyui", "engine_lock": engine_lock.legacy_lock("comfyui")})
        self.assertEqual(engine, "comfyui")
        self.assertTrue(any("LEGACY_ENGINE_UNCONFIRMED" in w for w in warnings))

    def test_windowed_server_transport_is_rejected(self):
        plan = tela_window_plan.plan(seconds=30, frames=124, overlap=22,
                                     render_strategy="windowed_long_video")
        errs = tela_window_plan.validate_plan(plan, prompt="x", transport="server")
        self.assertTrue(any("只允许 tela_transport=cli" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main()
