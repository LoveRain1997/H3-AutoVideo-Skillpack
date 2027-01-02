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

    def test_exact_line_reuse_is_note_only_and_reaches_gate_hints(self):
        from unittest.mock import patch
        long_line = "her wrist draws a slow circle before the shoulder pops and settles softly"
        bodies = {
            Path("seg01.md"): f"subject_definitions: A\n{long_line}\nshort line",
            Path("seg02.md"): f"subject_definitions: B\n  {long_line}   \nother",
        }
        report = ff.R()
        ff._exact_line_reuse_notes(bodies, report)
        self.assertEqual(report.errors, [])
        self.assertTrue(any(n.get("code") == "N_PROMPT_EXACT_LINE_REUSE" for n in report.notes), report.notes)

        short_only = ff.R()
        ff._exact_line_reuse_notes({Path("seg01.md"): "same short\nline a",
                                    Path("seg02.md"): "same short\nline b"}, short_only)
        self.assertEqual(short_only.notes, [])

        import gate
        with patch.object(ff, "collect", return_value={
                "checks": [], "errors": [],
                "notes": [{"check": "exact-line-reuse", "code": "N_PROMPT_EXACT_LINE_REUSE",
                           "detail": "1 verbatim line shared"}]}):
            state, issues, lines = gate._gate_format_check(Path("."))
        self.assertEqual((state, issues), ("PASS", []))
        self.assertTrue(any("N_PROMPT_EXACT_LINE_REUSE" in ln for ln in lines), lines)

    def test_existing_tela_lock_never_discards_a_user_cf_workflow(self):
        import engine_capability
        for field in ("existing_engine", "engine"):
            result = engine_capability.decide(
                {field: "tela", "user_supplied_workflow": True}, {"probe_disabled": True})
            self.assertEqual(result["source"], "workflow_conflict")
            self.assertFalse(result["engine"])
            self.assertTrue(result["error"])

    def test_auto_route_to_tela_warns_against_user_comfyui_workflow(self):
        from unittest.mock import patch
        import project_cli as pc
        fake = {"schema": "engine-route/v1", "engine": "tela", "source": "capability_route",
                "reasons": [], "warnings": [], "gates": {}, "tela_ready": True,
                "ask_user": False, "error": ""}
        with patch.dict("sys.modules", {"engine_capability": type("M", (), {
                "route_new_project": staticmethod(lambda cfg, repo: dict(fake, warnings=[]))
        })}):
            route = pc._route_engine_for_new_project("dance", "auto")
        self.assertTrue(any("--engine comfyui" in w for w in route["warnings"]), route["warnings"])

    def test_generation_preference_in_continuity_contract_reaches_config_and_build(self):
        """只在 continuity_contract.generation_preference 声明时，config 校验与 build 必须读到同一策略。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for pref in ("single_pass", "windowed_long_video"):
                cfg = self._cfg(12)
                seg = [{"id": "S01", "seconds": 12,
                        "continuity_contract": {"generation_preference": pref}}]
                errors = []
                gbc.validate_config(root, cfg, seg, errors)
                self.assertEqual(errors, [], (pref, errors))
            cfg18 = self._cfg(18)
            seg18 = [{"id": "S01", "seconds": 18,
                      "continuity_contract": {"generation_preference": "windowed_long_video"}}]
            errors18 = []
            gbc.validate_config(root, cfg18, seg18, errors18)
            self.assertEqual(errors18, [])
            # 段覆盖优先于段本身；build 期使用同一策略，且不改写时长
            cfg_mix = self._cfg(18)
            cfg_mix["scenes"]["overrides"] = {"S01": {"continuity_contract": {
                "generation_preference": "windowed_long_video"}}}
            seg_mix = [{"id": "S01", "seconds": 18,
                        "continuity_contract": {"generation_preference": "single_pass"}}]
            errors_mix = []
            gbc.validate_config(root, cfg_mix, seg_mix, errors_mix)
            self.assertEqual(errors_mix, [])
            project = {"engine": "tela", "output": {"fps": 24}, "scenes": [
                {"id": "S01", "seconds": 18, "shots": 1, "prompt": "body"}]}
            build.apply_window_plans(dict(cfg_mix, skillpack_root=str(ROOT)), project, [])
            self.assertEqual(project["scenes"][0]["render_strategy"], "windowed_long_video")

    def test_config_keeps_explicit_strategy_and_requires_choice_over_15s(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = self._cfg(12)
            errors = []
            gbc.validate_config(root, cfg, [{"id": "S01", "seconds": 12}], errors)
            self.assertTrue(any("不能由 Python 默认 single_pass" in e for e in errors), errors)
            self.assertTrue(any("storyboard" in e and "勿用全片同一策略一刀切" in e for e in errors), errors)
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
