import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import capability_decision as cd  # noqa: E402
import engine_limits as el  # noqa: E402
import final_format as ff  # noqa: E402
import gen_build_config as gbc  # noqa: E402
import tela_window_plan as tw  # noqa: E402
from templates import build  # noqa: E402


class TelaWindowPolicyTests(unittest.TestCase):
    def test_single_authority_and_layered_limits(self):
        policy = json.loads((ROOT / "templates/tela/profiles.json").read_text(encoding="utf-8"))
        tela = policy["vram_guidance"]["single_pass_policy"]
        self.assertEqual(tela["ordinary_single_pass_max_seconds"], 15)
        self.assertEqual(tela["recommended_short_window_frames"], 124)
        self.assertEqual(el.limits_for("tela").single_pass_frames, tela["single_pass_frames"])
        # 651 frames / 27.125 s remains the Provider sampling boundary only.
        self.assertAlmostEqual(el.limits_for("tela").single_pass_seconds, 27.125, places=3)
        self.assertAlmostEqual(el.limits_for("tela").limit_for("single_pass"), 27.125, places=3)
        self.assertEqual(el.limits_for("tela").limit_for("windowed_long_video"), 600)
        self.assertFalse(hasattr(el, "TELA_ORDINARY_SINGLE_PASS_FRAMES"))
        self.assertEqual(tw.ordinary_single_pass_seconds(24), 15)
        self.assertEqual(tw.ordinary_single_pass_seconds(25), 15)
        self.assertEqual(tw.ordinary_single_pass_frames(24), 362)
        self.assertEqual(tw.ordinary_single_pass_frames(25), 379)
        self.assertEqual(tw.production_limit_for("single_pass", 25), 15)
        self.assertEqual(tw.production_limit_for("windowed_long_video", 25), 600)

    def test_duration_boundaries_and_grid_alignment(self):
        self.assertEqual(tw.frames_from_seconds(15, 24), 362)
        p = tw.plan(seconds=15, fps=24, render_strategy="single_pass")
        self.assertEqual((p["total_frames"], p["frames"], p["expected_windows"]), (362, 362, 1))
        self.assertEqual(tw.plan(seconds=1.5, fps=24, render_strategy="single_pass")["expected_windows"], 1)
        self.assertEqual(tw.plan(seconds=9, fps=24, render_strategy="single_pass")["expected_windows"], 1)
        self.assertGreaterEqual(tw.plan(seconds=12, fps=24, render_strategy="windowed_long_video")["expected_windows"], 2)
        self.assertGreaterEqual(tw.plan(seconds=18, fps=24, render_strategy="windowed_long_video")["expected_windows"], 2)
        # Explicit director single_pass is bounded by the 651-frame engine sampling limit,
        # not by the 15s ordinary production target.
        p18 = tw.plan(seconds=18, fps=24, render_strategy="single_pass")
        self.assertEqual(p18["render_strategy"], "single_pass")
        self.assertGreater(tw.frames_from_seconds(18, 24), tw.ordinary_single_pass_frames(24))
        self.assertLessEqual(p18["total_frames"], tw.SINGLE_PASS_MAX_FRAMES)
        self.assertEqual(tw.production_limit_for("single_pass", 24, explicit=True),
                         tw.SINGLE_PASS_MAX_FRAMES / 24)
        with self.assertRaises(ValueError):
            tw.plan(seconds=(tw.SINGLE_PASS_MAX_FRAMES + 34) / 24.0, fps=24,
                    render_strategy="single_pass")
        with self.assertRaises(ValueError):
            tw.plan(seconds=18, fps=24)

    def test_strategy_never_inferred_from_duration(self):
        self.assertEqual(tw.strategy_for(tw.frames_from_seconds(4, 24), "single_pass", None), "single_pass")
        self.assertEqual(tw.strategy_for(tw.frames_from_seconds(12, 24), "windowed_long_video", None),
                         "windowed_long_video")
        # 12 s has both single_pass and multi-window alternatives: no Python default.
        self.assertEqual(tw.strategy_for(tw.frames_from_seconds(12, 24)), "")
        # A short clip that fits one window has no real alternative.
        self.assertEqual(tw.strategy_for(tw.frames_from_seconds(4, 24)), "single_pass")
        self.assertEqual(tw.strategy_for(tw.frames_from_seconds(16, 24)), "")

    def test_director_plan_not_rejected_by_ordinary_production_window(self):
        plan = {"scenes": [{"shots": [{"shot_id": "SH1"}], "jobs": [{
            "job_id": "S01", "duration_seconds": 15, "shot_refs": ["SH1"],
            "scene_time_range": [0, 15],
        }]}]}
        r = ff.R()
        ff.plan_checks(plan, r, engine="tela")
        self.assertFalse([e for e in r.errors if e.get("code") == "E_DURATION_LIMIT"], r.errors)

    def _cfg(self, seconds=12, **scene_extra):
        return {
            "schema": "build-config/v1", "mode": "dance", "engine": "tela",
            "video_workflow": "wf.json",
            "video_map": {"prompt": {"node": "1", "field": "prompt"},
                          "video_output": {"node": "1", "field": "output"}},
            "workflows": [],
            "defaults": {"fps": 24}, "output": {"fps": 24},
            "scenes": {"from": "list", "list": [dict(id="S01", seconds=seconds, **scene_extra)]},
        }

    def test_config_keeps_explicit_strategy_and_requires_choice_over_15s(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = self._cfg(12)
            errors = []
            gbc.validate_config(root, cfg, [{"id": "S01", "seconds": 12}], errors)
            self.assertTrue(any("不能由 Python 默认 single_pass" in e for e in errors), errors)
            self.assertNotIn("overrides", cfg["scenes"])
            # The same 12s can be single_pass or windowed; no duration rewrite.
            for strategy in ("single_pass", "windowed_long_video"):
                cfg2 = self._cfg(12)
                cfg2["scenes"]["overrides"] = {"S01": {"render_strategy": strategy}}
                errors2 = []
                gbc.validate_config(root, cfg2, [{"id": "S01", "seconds": 12}], errors2)
                self.assertEqual(errors2, [], (strategy, errors2))
            # build.py must also refuse to choose single_pass on the director's behalf.
            project = {"engine": "tela", "output": {"fps": 24}, "scenes": [
                {"id": "S01", "seconds": 12, "shots": 1, "prompt": "body"}]}
            with self.assertRaises(build.BuildError) as raised:
                build.apply_window_plans(self._cfg(12), project, [])
            self.assertIn("不能由 Python 默认 single_pass", str(raised.exception))
            self.assertNotIn("render_strategy", project["scenes"][0])
            cfg3 = self._cfg(18)
            errors3 = []
            gbc.validate_config(root, cfg3, [{"id": "S01", "seconds": 18}], errors3)
            self.assertTrue(any("请由导演显式选择" in e for e in errors3), errors3)
            cfg4 = self._cfg(18)
            cfg4["scenes"]["overrides"] = {"S01": {"render_strategy": "windowed_long_video"}}
            errors4 = []
            gbc.validate_config(root, cfg4, [{"id": "S01", "seconds": 18}], errors4)
            self.assertEqual(errors4, [])
            cfg5 = self._cfg(15)
            cfg5["scenes"]["overrides"] = {"S01": {"render_strategy": "single_pass"}}
            errors5 = []
            gbc.validate_config(root, cfg5, [{"id": "S01", "seconds": 15}], errors5)
            self.assertEqual(errors5, [])
            project = {"engine": "tela", "output": {"fps": 24}, "scenes": [
                {"id": "S01", "seconds": 15, "shots": 1, "prompt": "body",
                 "render_strategy": "single_pass"}]}
            build.apply_window_plans({"skillpack_root": str(ROOT)}, project, [])
            self.assertEqual(project["scenes"][0]["window_plan"]["total_frames"], 362)

    def test_video_reference_10s_limit_is_input_contract_not_shot_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Same 12s Shot: Video reference is rejected on both Tela and CF; first/last frames allowed.
            for engine in ("tela", "comfyui"):
                cfg = self._cfg(12, video_ref="guides/ref.mp4")
                cfg["engine"] = engine
                cfg["video_workflow"] = "wf.json"
                if engine == "comfyui":
                    cfg["video_map"] = {"prompt": {"node": "1", "field": "prompt"},
                                        "video_output": {"node": "1", "field": "output"},
                                        "video_input": {"node": "2", "field": "video"}}
                errors = []
                gbc.validate_config(root, cfg, [{"id": "S01", "seconds": 12, "video_ref": "guides/ref.mp4"}], errors)
                self.assertTrue(any("10s" in e for e in errors), (engine, errors))
            cfg = self._cfg(12)
            cfg["scenes"]["list"][0]["first_frame"] = "refs/f.png"
            cfg["scenes"]["list"][0]["last_frame"] = "refs/l.png"
            cfg["scenes"]["list"][0]["render_strategy"] = "single_pass"
            errors = []
            gbc.validate_config(root, cfg, [{"id": "S01", "seconds": 12, "render_strategy": "single_pass"}], errors)
            self.assertEqual(errors, [])
            cfg = self._cfg(9, video_ref="guides/ref.mp4", render_strategy="single_pass")
            errors = []
            gbc.validate_config(root, cfg, [{"id": "S01", "seconds": 9, "video_ref": "guides/ref.mp4",
                                             "render_strategy": "single_pass"}], errors)
            self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
