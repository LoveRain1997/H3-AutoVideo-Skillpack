"""drama-plan 的 h3_mode → scene 的 generation_strategy 映射与冲突检测。"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BUILD = REPO / "templates" / "build.py"


def load_build():
    spec = importlib.util.spec_from_file_location("h3build_dpmodes", BUILD)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["h3build_dpmodes"] = mod
    spec.loader.exec_module(mod)
    return mod


def shot(sid: str, mode: str | None = None, with_kf: bool = False) -> dict:
    s = {"shot_id": sid}
    if mode:
        s["generation_strategy"] = {"mode": mode}
        if with_kf:
            s["generation_strategy"]["keyframes"] = {
                "first": {"source": "asset", "owner": "drama-director"},
                "last": {"source": "asset", "owner": "drama-director"},
            }
            s["generation_strategy"]["rationale"] = {
                "visual_problem": "起止构图必须锁死",
                "why_this_mode": "两端都有明确构图",
                "why_keyframes": "承接上一镜并交给下一镜",
                "why_not_others": "Ref2VA 约束不了起止帧",
            }
    return s


def job(jid: str, refs, h3_mode: str | None = None) -> dict:
    j = {"job_id": jid, "shot_refs": refs, "duration_seconds": 5}
    if h3_mode:
        j["h3_mode"] = h3_mode
    return j


class DramaPlanModeTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_build()
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "task" / "drama").mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def scenes(self, shots, jobs):
        plan = {"scenes": [{"scene_id": "SC1", "shots": shots, "jobs": jobs}]}
        (self.root / "task" / "drama" / "drama-plan.json").write_text(
            json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        return self.mod.load_scene_sources({"scenes": {"from": "director_plan"}}, self.root)

    def test_job_h3_mode_becomes_generation_strategy(self):
        items = self.scenes([shot("SH1")], [job("S01", ["SH1"], "FL2VA")])
        self.assertEqual(items[0]["generation_strategy"]["mode"], "fl2va")

    def test_no_mode_keeps_legacy_behaviour(self):
        items = self.scenes([shot("SH1")], [job("S01", ["SH1"])])
        self.assertNotIn("generation_strategy", items[0])

    def test_shot_level_declaration_is_used_when_job_is_silent(self):
        items = self.scenes([shot("SH1", "I2VA")], [job("S01", ["SH1"])])
        self.assertEqual(items[0]["generation_strategy"]["mode"], "i2va")

    def test_job_and_shot_mode_conflict_is_rejected(self):
        with self.assertRaises(self.mod.BuildError) as ctx:
            self.scenes([shot("SH1", "I2VA")], [job("S01", ["SH1"], "FL2VA")])
        self.assertIn("不一致", str(ctx.exception))

    def test_mixed_shot_modes_in_one_job_is_rejected(self):
        with self.assertRaises(self.mod.BuildError) as ctx:
            self.scenes([shot("SH1", "I2VA"), shot("SH2", "FL2VA")],
                        [job("S01", ["SH1", "SH2"])])
        self.assertIn("不一致", str(ctx.exception))

    def test_single_shot_job_keeps_full_declaration(self):
        items = self.scenes([shot("SH1", "FL2VA", with_kf=True)],
                            [job("S01", ["SH1"])])
        gs = items[0]["generation_strategy"]
        self.assertIn("keyframes", gs)
        self.assertIn("rationale", gs)

    def test_multi_shot_job_keeps_mode_only(self):
        items = self.scenes([shot("SH1", "FL2VA", with_kf=True),
                             shot("SH2", "FL2VA")],
                            [job("S01", ["SH1", "SH2"])])
        self.assertEqual(items[0]["generation_strategy"], {"mode": "fl2va"})


if __name__ == "__main__":
    unittest.main()
