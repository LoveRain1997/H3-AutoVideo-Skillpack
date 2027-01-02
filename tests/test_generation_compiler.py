"""R2 unified generation-intent compilation contracts (offline, no model run)."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]

import continuity_capability as cc
import generation_strategy as gs
import generation_units as gu
import tela_window_plan as tw
from templates import build


def wired_cf_graph():
    return {
        "1": {"class_type": "VHS_LoadVideo", "inputs": {}},
        "2": {"class_type": "MiniMaxH3AddGuide", "inputs": {"image": ["1", 0]}},
        "3": {"class_type": "SaveVideo", "inputs": {"images": ["2", 0]}},
    }


def same_shot_scenes(count=4, seconds=5.0, shot_id="SH1", **extra):
    return [{"id": chr(ord("A") + i), "seconds": seconds, "shot_id": shot_id,
             "shots": 1, "continuity_mode": "same_shot_continuation", **extra}
            for i in range(count)]


class GenerationCompilerTests(unittest.TestCase):
    def test_tela_long_job_auto_computes_windowed_params(self):
        result = gs.compile_generation_intents(
            [{"id": "A", "seconds": 40, "shot_id": "SH1", "shots": 1}],
            engine="tela", fps=24)
        self.assertEqual(result["schema"], "generation-compilation/v1")
        job = result["jobs"]["A"]
        cands = job["candidates"]
        self.assertFalse(cands["single_pass"]["available"])
        self.assertIn("single_pass", cands["single_pass"]["reason"])
        self.assertTrue(cands["windowed_long_video"]["available"])
        self.assertEqual(job["recommended"], "windowed_long_video")
        self.assertEqual(job["selection"], "recommended")
        params = cands["windowed_long_video"]["parameters"]
        expected = tw.plan(seconds=40, fps=24, render_strategy="windowed_long_video")
        self.assertEqual(params["frames"], expected["frames"])
        self.assertEqual(params["overlap"], expected["overlap"])
        self.assertEqual(params["expected_windows"], expected["expected_windows"])
        self.assertEqual(params["prompt_blocks"], expected["expected_windows"])
        self.assertTrue(params["windows"])
        self.assertFalse(result["manual_tela_frame_params_required"])
        self.assertTrue(result["not_native_av_latent_continuation"])

    def test_tela_same_shot_multi_job_recommends_extend_chain(self):
        scenes = same_shot_scenes(4, 5.0)
        result = gs.compile_generation_intents(scenes, engine="tela", fps=24)
        self.assertEqual(len(result["shots"]), 1)
        group = result["shots"][0]
        self.assertEqual(group["shot_id"], "SH1")
        self.assertEqual(group["job_ids"], ["A", "B", "C", "D"])
        self.assertEqual(group["shot_status"], "same_shot_multi_job")
        self.assertEqual(group["recommended"], "tela_extend")
        self.assertEqual(result["jobs"]["A"]["recommended"], "single_pass")
        for prev, jid in zip("ABC", "BCD"):
            job = result["jobs"][jid]
            self.assertEqual(job["recommended"], "tela_extend")
            cand = job["candidates"]["tela_extend"]
            self.assertTrue(cand["available"])
            bridge = cand["parameters"]
            self.assertEqual(bridge["source_job"], prev)
            self.assertIn("render_frames", bridge)
            self.assertIn("keep", bridge)
            self.assertEqual(cand["requires"], {"extend_from": prev})
            # 5 s jobs do not silently become a fake single-window windowed plan
            self.assertFalse(job["candidates"]["windowed_long_video"]["available"])
        self.assertEqual(len(group["candidates"]["tela_extend"]["parameters"]["bridges"]), 3)

    def test_time_jump_cut_keeps_editorial_groups_separate(self):
        scenes = [
            {"id": "A", "seconds": 5, "shot_id": "SH1", "shots": 1},
            {"id": "B", "seconds": 5, "shot_id": "SH1", "shots": 1,
             "continuity_mode": "time_jump", "continuity_contract": {"generation_preference": "tela_extend"}},
        ]
        result = gs.compile_generation_intents(scenes, engine="tela", fps=24)
        self.assertEqual(len(result["shots"]), 2)
        self.assertEqual(result["jobs"]["B"]["declared_strategy"], "tela_extend")
        self.assertEqual(result["jobs"]["B"]["selection"], "declared_unsupported")
        self.assertIsNone(result["jobs"]["B"]["recommended"])
        self.assertIn("Extend", result["jobs"]["B"]["blocking_reason"])

    def test_cf_addguide_chain_requires_real_wired_graph(self):
        graph = wired_cf_graph()
        scenes = same_shot_scenes(4, 5.0)
        result = gs.compile_generation_intents(
            scenes, engine="comfyui", fps=24, graphs={s["id"]: graph for s in scenes})
        self.assertEqual(result["shots"][0]["recommended"], "addguide_chain")
        self.assertEqual(result["jobs"]["A"]["recommended"], "single_pass")
        for prev, jid in zip("ABC", "BCD"):
            job = result["jobs"][jid]
            self.assertEqual(job["recommended"], "addguide_chain")
            cand = job["candidates"]["addguide_chain"]
            self.assertTrue(cand["available"])
            self.assertEqual(cand["parameters"]["source_job"], prev)
            self.assertEqual(cand["parameters"]["video_ref"], f"segments/{prev}.mp4")
            self.assertEqual(cand["parameters"]["shot_id"], "SH1")
            self.assertEqual(cand["parameters"]["shot_total_seconds"], 20.0)
            self.assertEqual(cand["requires"]["addguide"], True)
            self.assertEqual(cand["requires"]["video_ref"], f"segments/{prev}.mp4")

        unwired = gs.compile_generation_intents(scenes, engine="comfyui", fps=24)
        cand = unwired["jobs"]["B"]["candidates"]["addguide_chain"]
        self.assertFalse(cand["available"])
        self.assertIn("MiniMaxH3AddGuide", cand["reason"])
        self.assertIsNone(unwired["jobs"]["B"]["recommended"])
        self.assertEqual(unwired["jobs"]["B"]["selection"], "unsupported")
        self.assertTrue(unwired["unsupported"])

    def test_cf_single_long_job_uses_same_job_context_windows(self):
        result = gs.compile_generation_intents(
            [{"id": "A", "seconds": 20, "shot_id": "SH1", "shots": 1}],
            engine="comfyui", fps=24)
        job = result["jobs"]["A"]
        self.assertFalse(job["candidates"]["single_pass"]["available"])
        self.assertIn("15", job["candidates"]["single_pass"]["reason"])
        cand = job["candidates"]["windowed_long_video"]
        self.assertTrue(cand["available"])
        params = cand["parameters"]
        self.assertEqual(params["engine"], "comfyui")
        self.assertEqual(params["node_class"], "MiniMaxH3ContextWindows")
        self.assertEqual(params["frames"], 124)
        self.assertEqual(params["overlap"], 39)
        self.assertGreaterEqual(params["expected_windows"], 2)
        self.assertEqual(params["prompt_blocks"], 1)
        self.assertFalse(job["candidates"]["tela_extend"]["available"])
        self.assertFalse(job["candidates"]["addguide_chain"]["available"])
        self.assertEqual(job["recommended"], "windowed_long_video")
        self.assertEqual(job["selection"], "recommended")
        self.assertFalse(result["unsupported"])

    def test_cf_addguide_policy_allows_stage_feedback_under_15s_but_requires_same_shot(self):
        graph = wired_cf_graph()
        # 4s + 4s = 8s stage-wise iteration on one uninterrupted shot (<=15s, generate-and-refine).
        scenes = same_shot_scenes(2, 4.0)
        result = gs.compile_generation_intents(
            scenes, engine="comfyui", fps=24, graphs={s["id"]: graph for s in scenes})
        cand = result["jobs"]["B"]["candidates"]["addguide_chain"]
        self.assertTrue(cand["available"], cand.get("reason"))
        built_b = dict(scenes[1], **cand["requires"])
        self.assertEqual(build.addguide_policy_errors(built_b, [scenes[0], built_b], "test"), [])
        # Cross-shot edit boundary (different shot_id) is not media continuation:
        # it must still be rejected by the policy contract.
        cross = [dict(scenes[0], id="X1", shot_id="SH_A"), dict(scenes[1], id="X2", video_ref="segments/X1.mp4", shot_id="SH_B")]
        errs = build.addguide_policy_errors(cross[1], cross, "test")
        self.assertTrue(errs)
        self.assertIn("shot_id", " ".join(errs))

    def test_tela_server_explains_windowed_unsupported(self):
        result = gs.compile_generation_intents(
            [{"id": "A", "seconds": 40, "shot_id": "SH1", "shots": 1}],
            engine="tela", transport="server", fps=24)
        job = result["jobs"]["A"]
        cand = job["candidates"]["windowed_long_video"]
        self.assertFalse(cand["available"])
        self.assertIn("CLI", cand["reason"])
        self.assertEqual(job["selection"], "unsupported")
        self.assertIsNone(job["recommended"])

    def test_continuity_contract_preference_and_cut(self):
        result = gs.compile_generation_intents(
            [{"id": "A", "seconds": 12, "shot_id": "SH1", "shots": 1,
              "continuity_contract": {"visual_continuity": "uninterrupted",
                                      "generation_preference": "windowed_long_video"}}],
            engine="tela", fps=24)
        job = result["jobs"]["A"]
        self.assertEqual(job["intent"]["how_declared"], "continuity_contract")
        self.assertEqual(job["declared_strategy"], "windowed_long_video")
        self.assertEqual(job["selection"], "declared_available")
        self.assertEqual(job["recommended"], "windowed_long_video")

        cut = gs.compile_generation_intents(
            [{"id": "A", "seconds": 10, "shot_id": "SH1", "shots": 1},
             {"id": "B", "seconds": 10, "shot_id": "SH1", "shots": 1,
              "continuity_contract": {"shot_type": "authored_cut",
                                      "generation_preference": "tela_extend"}}],
            engine="tela", fps=24)
        self.assertEqual(len(cut["shots"]), 2)
        self.assertEqual(cut["jobs"]["B"]["selection"], "declared_unsupported")

    def test_r1_generation_units_attach_to_one_shot_and_jobs(self):
        board = {"segments": [{
            "id": "SEG01", "seconds": 20.0,
            "shots": [{
                "id": "SH1", "start": 0.0, "end": 20.0,
                "generation_units": [
                    {"id": "SH1-U01", "start": 0, "end": 5, "action_phase": "起势"},
                    {"id": "SH1-U02", "start": 5, "end": 10, "action_phase": "转身"},
                    {"id": "SH1-U03", "start": 10, "end": 15, "action_phase": "爆发"},
                    {"id": "SH1-U04", "start": 15, "end": 20, "action_phase": "收束"},
                ],
            }],
        }]}
        job_rows = [{"id": jid, "segment_id": "SEG01", "start": i * 5.0, "end": (i + 1) * 5.0}
                    for i, jid in enumerate("ABCD")]
        shot_map = gu.compile_dance_board(board, job_rows)
        scenes = same_shot_scenes(4, 5.0, shot_id="SH1")
        result = gs.compile_generation_intents(
            scenes, engine="tela", fps=24, shot_map=shot_map)
        self.assertEqual(len(result["shots"]), 1)
        units = result["shots"][0]["generation_units"]
        self.assertEqual([u["id"] for u in units], ["SH1-U01", "SH1-U02", "SH1-U03", "SH1-U04"])
        for i, jid in enumerate("ABCD"):
            self.assertEqual(result["jobs"][jid]["unit_ids"], [f"SH1-U0{i + 1}"])
            self.assertEqual(result["jobs"][jid]["generation_units"][0]["action_phase"],
                             ["起势", "转身", "爆发", "收束"][i])
            self.assertIn(jid, result["jobs"][jid]["generation_units"][0]["job_ids"])

    def test_execution_mechanisms_are_separate_facts(self):
        tela = cc.compute_execution_mechanisms("tela", transport="cli")["mechanisms"]
        self.assertTrue(tela["windowed_long_video"]["available"])
        self.assertTrue(tela["tela_extend"]["available"])
        self.assertFalse(tela["addguide_chain"]["available"])
        server = cc.compute_execution_mechanisms("tela", transport="server")["mechanisms"]
        self.assertFalse(server["windowed_long_video"]["allowed"])
        self.assertFalse(server["tela_extend"]["allowed"])
        cf = cc.compute_execution_mechanisms("comfyui", graph=wired_cf_graph())["mechanisms"]
        self.assertTrue(cf["addguide_chain"]["available"])
        self.assertTrue(cf["windowed_long_video"]["available"])
        self.assertEqual(cf["windowed_long_video"]["evidence_level"], "runner_injects_builtin_node")
        self.assertTrue(cf["windowed_long_video"]["allowed"])
        self.assertIsNone(cf["windowed_long_video"]["reason"])
        self.assertIn("MiniMaxH3ContextWindows", cf["windowed_long_video"]["provider"])
        self.assertFalse(cf["tela_extend"]["available"])
        absent = cc.compute_execution_mechanisms("comfyui")["mechanisms"]
        self.assertFalse(absent["addguide_chain"]["available"])
        self.assertIn("MiniMaxH3AddGuide", absent["addguide_chain"]["reason"])


class CompilerProjectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "task").mkdir()

    def test_compile_plan_cli_and_discovery_attach(self):
        import capability_decision as cd
        import capability_engine as ce
        import engine_lock
        cfg = {
            "engine": "tela", "mode": "dance", "engine_lock": engine_lock.build_lock("tela"),
            "output": {"fps": 24}, "scenes": {"from": "list", "list": [{"id": "A", "seconds": 40}]},
        }
        (self.root / "task/build-config.json").write_text(json.dumps(cfg))
        out = self.root / "task/generation-compilation.json"
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            rc = ce.main(["compile-plan", "--project", str(self.root), "--out", str(out)])
        self.assertEqual(rc, 0, stdout.getvalue())
        doc = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], "generation-compilation/v1")
        self.assertEqual(doc["jobs"]["A"]["recommended"], "windowed_long_video")
        self.assertEqual(doc["jobs"]["A"]["candidates"]["windowed_long_video"]
                         ["parameters"]["expected_windows"],
                         tw.plan(seconds=40, fps=24, render_strategy="windowed_long_video")["expected_windows"])
        inv = cd.discover(self.root)
        attached = inv["jobs"]["A"].get("generation_compilation") or {}
        self.assertEqual(attached.get("recommended"), "windowed_long_video")

    def test_bridge_intent_reaches_build_and_honors_cut(self):
        for engine, pref in (("tela", "tela_extend"), ("comfyui", "addguide_chain")):
            with self.subTest(engine=engine):
                contract = {"generation_preference": pref}
                cfg = {"engine": engine, "mode": "dance",
                       "scenes": {"overrides": {"B": {"continuity_contract": contract}}}}
                project = {"engine": engine, "scenes": same_shot_scenes(2, 12)}
                project["scenes"][0]["continuity_mode"] = "scene_opening"
                build.apply_window_plans(cfg, project, [])
                target = project["scenes"][1]
                if engine == "tela":
                    self.assertEqual(target["extend_from"], "A")
                else:
                    self.assertTrue(target["addguide"])
                    self.assertEqual(target["video_ref"], "segments/A.mp4")
                contract["visual_continuity"] = "cut"
                project["scenes"] = same_shot_scenes(2, 12)
                with self.assertRaisesRegex(build.BuildError, "不能跨剪辑点"):
                    build.apply_window_plans(cfg, project, [])

    def test_build_reads_high_level_contract_without_manual_window_params(self):
        expected = tw.plan(seconds=12, fps=24, render_strategy="windowed_long_video")
        n = expected["expected_windows"]
        cfg = {
            "engine": "tela", "mode": "dance",
            "scenes": {"from": "list", "list": [{
                "id": "A", "seconds": 12,
                "continuity_contract": {"visual_continuity": "uninterrupted",
                                        "generation_preference": "windowed_long_video"},
            }]},
        }
        project = {"engine": "tela", "output": {"fps": 24}, "scenes": [{
            "id": "A", "seconds": 12,
            "prompt": " || ".join([f"shot body {i}" for i in range(n)]),
        }]}
        notes = []
        build.apply_window_plans(cfg, project, notes)
        sc = project["scenes"][0]
        self.assertEqual(sc["render_strategy"], "windowed_long_video")
        self.assertEqual(sc["window_plan"]["frames"], expected["frames"])
        self.assertEqual(sc["window_plan"]["overlap"], expected["overlap"])
        self.assertEqual(sc["window_plan"]["expected_windows"], n)
        self.assertNotIn("window_plan", cfg["scenes"]["list"][0])
        self.assertNotIn("render_strategy", cfg["scenes"]["list"][0])

    def test_build_preserves_explicit_tela_strategies_1s_30s_60s(self):
        cfg = {"engine": "tela", "mode": "dance",
               "scenes": {"from": "list", "list": [
                   {"id": "ONE", "seconds": 1, "shots": 1},
                   {"id": "HALF", "seconds": 30, "shots": 1, "render_strategy": "windowed_long_video"},
                   {"id": "LONG", "seconds": 60, "shots": 1, "render_strategy": "windowed_long_video"},
               ]}}
        scenes = []
        for sid, sec, strategy in (("ONE", 1, "single_pass"), ("HALF", 30, "windowed_long_video"),
                                   ("LONG", 60, "windowed_long_video")):
            expected = tw.plan(seconds=sec, fps=24, render_strategy=strategy)
            prompt = " || ".join([f"body {i}" for i in range(expected["expected_windows"])])
            scenes.append({"id": sid, "seconds": sec, "shots": 1, "prompt": prompt,
                           "render_strategy": strategy})
        project = {"engine": "tela", "output": {"fps": 24}, "scenes": scenes}
        notes = []
        build.apply_window_plans(cfg, project, notes)
        one, half, long = project["scenes"]
        self.assertEqual(one["render_strategy"], "single_pass")
        self.assertEqual(half["render_strategy"], "windowed_long_video")
        self.assertEqual(long["render_strategy"], "windowed_long_video")
        self.assertEqual(half["window_plan"]["expected_windows"],
                         tw.plan(seconds=30, fps=24, render_strategy="windowed_long_video")["expected_windows"])
        self.assertEqual(long["window_plan"]["expected_windows"],
                         tw.plan(seconds=60, fps=24, render_strategy="windowed_long_video")["expected_windows"])
        self.assertFalse(any("错误" in n or "失败" in n for n in notes))


if __name__ == "__main__":
    unittest.main()