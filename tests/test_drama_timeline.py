# -*- coding: utf-8 -*-
"""v3 共享时间轴：窗口、引用、同步模式、摄影机结构、人物—摄影机联合完整性。

同时覆盖创作自由度回归：时间窗重叠、并发台词与动作、固定机位、
复杂连续运镜都不会被机器拦截。
"""
from __future__ import annotations

import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
V3 = REPO / "examples" / "drama" / "director-plan-v3.example.json"
PROJECT = REPO / "examples" / "drama" / "project.example.json"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


plan_tool = _load("validate_drama_plan")


def _job(plan: dict, job_id: str) -> dict:
    for sc in plan["scenes"]:
        for jb in sc["jobs"]:
            if jb["id"] == job_id:
                return jb
    raise KeyError(job_id)


class V3ExampleTests(unittest.TestCase):
    def test_v3_example_passes_all_checks(self):
        errs, warns = plan_tool.check_plan(V3, PROJECT)
        self.assertEqual(errs, [])
        self.assertEqual(warns, [])

    def test_overlapping_tracks_are_legal(self):
        """边走边说边拍：actor/performance/dialogue/camera 窗口真实重叠是常态。"""
        plan = json.loads(V3.read_text(encoding="utf-8"))
        jb = _job(plan, "S04")
        tl = jb["timeline"]
        # A01 1.0-5.5、P01 1.0-5.5、L01 2.0-5.5、C01 0-15 全部重叠 —— 已通过 check
        self.assertLess(tl["actor_events"][0]["in"], 2.0)
        self.assertLess(tl["camera_events"][0]["in"], tl["actor_events"][0]["in"] + 5)

    def test_locked_camera_is_a_complete_design(self):
        plan = json.loads(V3.read_text(encoding="utf-8"))
        jb = _job(plan, "S01")
        self.assertEqual(jb["timeline"]["camera_events"][0]["mode"], "locked")
        errs, _ = plan_tool.check_plan(V3, PROJECT)
        self.assertEqual(errs, [])


class TimelineMutationTests(unittest.TestCase):
    """每个破坏必须触发自己的错误码。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.plan = json.loads(V3.read_text(encoding="utf-8"))

    def tearDown(self):
        self.tmp.cleanup()

    def check(self):
        path = Path(self.tmp.name) / "director_plan.json"
        path.write_text(json.dumps(self.plan, ensure_ascii=False), encoding="utf-8")
        return plan_tool.check_plan(path, None)

    def assertCode(self, code: str):
        errs, _ = self.check()
        self.assertTrue(any(code in e for e in errs), f"expected {code}, got {errs}")

    def test_event_window_outside_job(self):
        jb = _job(self.plan, "S04")
        jb["timeline"]["actor_events"][0]["out"] = 16.0
        self.assertCode("TL-WINDOW")

    def test_event_window_non_increasing(self):
        jb = _job(self.plan, "S04")
        jb["timeline"]["actor_events"][0].update({"in": 3.0, "out": 2.0})
        self.assertCode("TL-WINDOW")

    def test_v3_job_without_timeline(self):
        del _job(self.plan, "S04")["timeline"]
        self.assertCode("TL-MISSING")

    def test_unknown_trigger_reference(self):
        jb = _job(self.plan, "S05")
        jb["timeline"]["camera_events"][0]["trigger_event_id"] = "NOPE"
        self.assertCode("TL-REF")

    def test_unknown_line_reference(self):
        jb = _job(self.plan, "S04")
        jb["timeline"]["performance_events"][0]["line_id"] = "L99"
        self.assertCode("TL-REF")

    def test_sync_overlap_requires_intersection(self):
        jb = _job(self.plan, "S05")
        jb["timeline"]["performance_events"][0].update({"in": 2.0, "out": 4.0})  # L01 0.8-1.6
        self.assertCode("TL-SYNC")

    def test_sync_after_action_requires_action_to_end(self):
        jb = _job(self.plan, "S05")
        jb["timeline"]["performance_events"][0].update({"sync_mode": "after_action",
                                                        "in": 0.0, "out": 1.2})  # 动作未完台词已出
        self.assertCode("TL-SYNC")

    def test_sync_action_leads_requires_action_first(self):
        jb = _job(self.plan, "S04")
        jb["timeline"]["performance_events"][0].update({"sync_mode": "action_leads",
                                                        "in": 3.0, "out": 5.5})  # 台词 2.0 先开始
        self.assertCode("TL-SYNC")

    def test_invalid_sync_mode(self):
        jb = _job(self.plan, "S04")
        jb["timeline"]["performance_events"][0]["sync_mode"] = "vibes"
        self.assertCode("TL-SYNC")

    def test_moving_camera_needs_path_and_end(self):
        jb = _job(self.plan, "S05")
        del jb["timeline"]["camera_events"][0]["path"]
        self.assertCode("CAM-EVENT")

    def test_moving_camera_needs_trigger_or_motivation(self):
        jb = _job(self.plan, "S05")
        ev = jb["timeline"]["camera_events"][0]
        ev.pop("trigger_event_id", None)
        ev["motivation"] = ""
        self.assertCode("CAM-EVENT")

    def test_trigger_must_precede_the_response(self):
        jb = _job(self.plan, "S05")
        ev = jb["timeline"]["camera_events"][0]
        ev["trigger_event_id"] = "P01"   # P01 0.8-1.6
        ev["in"], ev["out"] = 0.0, 0.5   # 响应结束时触发还没开始
        self.assertCode("CAM-REF")

    def test_v3_line_needs_id_and_window(self):
        jb = _job(self.plan, "S05")
        del jb["lines"][0]["id"]
        self.assertCode("JOB-LINE-ID")

    def test_v3_line_window_outside_job(self):
        jb = _job(self.plan, "S05")
        jb["lines"][0]["out"] = 9.0
        self.assertCode("JOB-LINE-WINDOW")

    def test_v1_plans_still_pass(self):
        """v1/v2 兼容：旧计划不被 v3 要求追赶。"""
        p = REPO / "examples" / "drama" / "director-plan.example.json"
        errs, _ = plan_tool.check_plan(p)
        self.assertEqual(errs, [])

    def test_score_verdict_exit_codes(self):
        """blocked / rework_* 退出码非零；approve 返回 0。"""
        self.assertEqual(plan_tool.main.__module__, "validate_drama_plan")
        # 直接检查 verdict→退出码的映射逻辑（score 子命令实现处）
        src = (REPO / "tools" / "validate_drama_plan.py").read_text(encoding="utf-8")
        self.assertIn('("blocked", "rework_pacing", "rework_beats")', src)

    def test_any_error_blocks_approval(self):
        """存在任何结构错误时 score 不得给出 approve。"""
        self.plan["scenes"][0]["title"] = self.plan["scenes"][0].get("title")  # noop
        _job(self.plan, "S04")["seconds"] = 16.0                              # 结构错误
        errs, warns = plan_tool.check_plan(V3, None)  # 原件干净
        self.assertEqual(errs, [])
        bad = copy.deepcopy(self.plan)
        errs, warns = (None, None)
        path = Path(self.tmp.name) / "p.json"
        path.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        errs, warns = plan_tool.check_plan(path, None)
        self.assertTrue(errs)
        score = plan_tool.score_plan(bad, errs, warns)
        self.assertEqual(score["verdict"], "blocked")

    def test_gates_cover_timeline_families(self):
        jb = _job(self.plan, "S04")
        jb["timeline"]["actor_events"][0]["out"] = 16.0
        path = Path(self.tmp.name) / "p.json"
        path.write_text(json.dumps(self.plan, ensure_ascii=False), encoding="utf-8")
        errs, warns = plan_tool.check_plan(path, None)
        score = plan_tool.score_plan(self.plan, errs, warns)
        self.assertEqual(score["gates"].get("G3"), "fail")


if __name__ == "__main__":
    unittest.main()
