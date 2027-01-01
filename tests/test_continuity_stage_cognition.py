# -*- coding: utf-8 -*-
"""Continuity capability cognition by stage: Intra-gen vs Media-conditioned vs Keyframe vs Shot.

Tests real planners, prompt compilers, bridge argument builders, EDL/plan mappings and
capability list CLI queries (offline, no GPU generation).
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]

import generation_strategy as gs  # noqa: E402
import generation_units as gu  # noqa: E402
import tela_window_plan as tw  # noqa: E402
import cf_window_plan as cw  # noqa: E402
from templates import build  # noqa: E402
from runner import run_all  # noqa: E402


def wired_cf_graph():
    return {
        "1": {"class_type": "VHS_LoadVideo", "inputs": {}},
        "2": {"class_type": "MiniMaxH3AddGuide", "inputs": {"image": ["1", 0]}},
        "3": {"class_type": "SaveVideo", "inputs": {"images": ["2", 0]}},
    }


class ContinuityStageCognitionTests(unittest.TestCase):
    def test_case1_planned_20s_one_take_uses_single_job_windows_and_partition_prompts(self):
        # Tela Sliding Window: one Job, >1 internal windows, real per-window compiled prompts.
        p = tw.plan(seconds=20.0, fps=24, render_strategy="windowed_long_video")
        self.assertEqual(p["render_strategy"], "windowed_long_video")
        self.assertGreaterEqual(p["expected_windows"], 2)
        lines = ["subject_definitions:\n<Subject 1>: heroine.\n", "detailed_description:"]
        for sec in range(20):
            lines.append(f"From 00:{sec:02d}.000 to 00:{sec + 1:02d}.000 she advances beat {sec} of the phrase.")
        timecoded = "\n".join(lines)
        compiled = tw.compile_window_prompts(timecoded, p)
        self.assertEqual(len(compiled["blocks"]), p["expected_windows"])
        self.assertEqual(tw.prompt_block_count(compiled["prompt"]), p["expected_windows"])
        self.assertIn("<Subject 1>: heroine.", compiled["prompt"])

        # Candidate compiler for a single pre-planned 20s Job never splits into cross-Job extend/addguide:
        for engine in ("tela", "comfyui"):
            out = gs.compile_generation_intents(
                [{"id": "A", "seconds": 20.0, "shot_id": "SH20", "shots": 1,
                  "render_strategy": "windowed_long_video"}],
                engine=engine, transport="cli", fps=24,
                graphs={"A": wired_cf_graph()} if engine == "comfyui" else None)
            self.assertEqual(len(out["jobs"]), 1)
            job = out["jobs"]["A"]
            self.assertEqual(job["recommended"], "windowed_long_video")
            self.assertFalse(job["candidates"]["tela_extend"]["available"])
            self.assertFalse(job["candidates"]["addguide_chain"]["available"])
            # Shot identity stays one Shot (windows are not new Shots):
            self.assertEqual(len(out["shots"]), 1)
            self.assertEqual(out["shots"][0]["shot_id"], "SH20")

        # CF window planner produces real overlapping windows and passes validation.
        cp = cw.plan(seconds=20.0, fps=24, render_strategy="windowed_long_video")
        self.assertGreaterEqual(cp["expected_windows"], 2)
        self.assertEqual(cw.validate_plan(cp, engine="comfyui", seconds=20.0, fps=24), [])

    def test_case2_generate_and_refine_7s_plus_9s_uses_real_media_conditioning(self):
        # Tela cross-Job Extend on 7s + 9s (no director cut, same shot_id):
        scenes = [
            {"id": "A", "seconds": 7.0, "shot_id": "SH16", "shots": 1},
            {"id": "B", "seconds": 9.0, "shot_id": "SH16", "shots": 1},
        ]
        out = gs.compile_generation_intents(scenes, engine="tela", transport="cli", fps=24)
        self.assertEqual(out["jobs"]["B"]["recommended"], "tela_extend")
        req = out["jobs"]["B"]["candidates"]["tela_extend"]
        self.assertEqual(req["requires"]["extend_from"], "A")
        self.assertEqual(req["parameters"]["source_job"], "A")
        self.assertGreater(req["parameters"]["overlap"], 0)

        # Bridge argument builder actually passes real source latent (.safetensors) to --extend:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            latent = base / "A.latent.safetensors"
            latent.write_bytes(b"real-latent-placeholder-bytes")
            req_obj = {"audio_file": "", "audio_mode": "generate", "out": base / "B.mp4"}
            args = ["--frames", "220", "--window-frames", "220"]
            plan = {"overlap": 39, "forced": False, "render_frames": 220, "latent": True}
            run_all._bridge_args(req_obj, args, plan, str(latent))
            idx = args.index("--extend")
            self.assertTrue(args[idx + 1].startswith(latent.as_posix() + ":39"))
            self.assertFalse((base / "B.bridge.mp4").exists(), "latent mode must not rebuild an mp4 bridge")

            # Missing real source latent fails loudly instead of falling back to text continuation:
            args2 = ["--frames", "220", "--window-frames", "220"]
            with self.assertRaises(RuntimeError):
                run_all._bridge_args(dict(req_obj), args2, dict(plan), str(base / "missing.latent.safetensors"))

            # Default media bridge on a real mp4 builds an actual trimmed bridge file:
            src_mp4 = base / "A.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                 "-i", "color=blue:size=64x64:r=24:d=8", "-f", "lavfi",
                 "-i", "sine=frequency=330:duration=8", "-c:v", "libx264",
                 "-c:a", "aac", "-ar", "48000", "-ac", "2", "-r", "24", str(src_mp4)],
                check=True)
            args3 = ["--frames", "220", "--window-frames", "220"]
            plan_mp4 = {"overlap": 39, "forced": False, "render_frames": 220, "source_start": 129}
            run_all._bridge_args(dict(req_obj), args3, plan_mp4, str(src_mp4))
            idx3 = args3.index("--extend")
            bridge_path = base / "B.bridge.mp4"
            self.assertTrue(bridge_path.is_file() and bridge_path.stat().st_size > 0)
            self.assertTrue(args3[idx3 + 1].startswith(bridge_path.as_posix() + ":39"))

        # CF AddGuide for 7s + 9s consumes prior job's real video_ref and shares shot_id:
        cf_scenes = [
            {"id": "A", "seconds": 7.0, "shot_id": "SH16", "shots": 1},
            {"id": "B", "seconds": 9.0, "shot_id": "SH16", "shots": 1},
        ]
        cf_out = gs.compile_generation_intents(
            cf_scenes, engine="comfyui", fps=24,
            graphs={s["id"]: wired_cf_graph() for s in cf_scenes})
        ag = cf_out["jobs"]["B"]["candidates"]["addguide_chain"]
        self.assertTrue(ag["available"], ag.get("reason"))
        self.assertEqual(ag["parameters"]["video_ref"], "segments/A.mp4")
        self.assertEqual(ag["parameters"]["shot_id"], "SH16")
        built_b = dict(cf_scenes[1], **ag["requires"])
        self.assertEqual(build.addguide_policy_errors(built_b, [cf_scenes[0], built_b], "t"), [])
        # Cross-shot AddGuide misuse is refused by the policy contract:
        bad = [dict(cf_scenes[0]),
               dict(cf_scenes[1], video_ref="segments/A.mp4", shot_id="OTHER")]
        self.assertTrue(build.addguide_policy_errors(bad[1], bad, "t"))
        no_ref = dict(cf_scenes[1], shot_id="SH16")
        no_ref.pop("video_ref", None)
        self.assertTrue(build.addguide_policy_errors(no_ref, [cf_scenes[0], no_ref], "t"))

    def test_case3_independent_7s_plus_9s_with_real_cut_needs_no_extend_or_addguide(self):
        scenes = [
            {"id": "S1", "seconds": 7.0, "shot_id": "SHOT_WIDE", "shots": 1},
            {"id": "S2", "seconds": 9.0, "shot_id": "SHOT_CLOSE_SIDE", "shots": 1},
        ]
        out = gs.compile_generation_intents(
            scenes, engine="tela", transport="cli", fps=24,
            graphs={"S2": wired_cf_graph()})
        for jid in ("S1", "S2"):
            job = out["jobs"][jid]
            self.assertFalse(job["candidates"]["tela_extend"]["available"])
            self.assertFalse(job["candidates"]["addguide_chain"]["available"])
            self.assertIn(job["recommended"], ("single_pass", "windowed_long_video", None))
        self.assertEqual(len(out["shots"]), 2, "两个真实切镜镜头不能被并成一个 Shot")

        # Plan-level mapping: each independent Shot maps to its own Job and may carry keyframe constraints.
        dplan = {"scenes": [{
            "scene_id": "SC1",
            "jobs": [
                {"job_id": "J_WIDE", "scene_time_range": [0.0, 7.0]},
                {"job_id": "J_CLOSE", "scene_time_range": [7.0, 16.0]},
            ],
            "shots": [
                {"shot_id": "SHOT_WIDE", "scene_start": 0.0, "scene_end": 7.0},
                {"shot_id": "SHOT_CLOSE_SIDE", "scene_start": 7.0, "scene_end": 16.0},
            ],
        }]}
        gmap = gu.compile_drama_plan(dplan)
        by_shot = {s["shot_id"]: s for s in gmap["shots"]}
        wide_jobs = {j["job_id"] for u in by_shot["SHOT_WIDE"]["generation_units"] for j in u["jobs"]}
        close_jobs = {j["job_id"] for u in by_shot["SHOT_CLOSE_SIDE"]["generation_units"] for j in u["jobs"]}
        self.assertEqual(wide_jobs, {"J_WIDE"})
        self.assertEqual(close_jobs, {"J_CLOSE"})
        # Overlapping a single windowed Job across the editorial cut is not required, but independent
        # keyframe conditioning is free to be used inside each shot:
        self.assertTrue(gs.compile_generation_intents(
            [dict(scenes[0], first_frame="refs/wide_start.png")], engine="comfyui", fps=24)["jobs"]["S1"]
            ["candidates"]["single_pass"]["available"])

    def test_keyframe_and_continuity_combination_boundaries_match_real_contract(self):
        base_scenes = [
            {"id": "A", "seconds": 7.0, "shot_id": "SH1", "shots": 1},
            {"id": "B", "seconds": 9.0, "shot_id": "SH1", "shots": 1, "extend_from": "A",
             "render_strategy": "single_pass"},
        ]
        # Baseline Tela Extend (media bridge) works when no hard keyframes mixed:
        bridge = tw.extend_plan(base_scenes, base_scenes[1], 24, "cli")
        self.assertEqual(bridge["source_job"], "A")
        # Hard keyframes / pins / window_plan conflict with Extend in extend_plan contract:
        for extra in ({"first_frame": "refs/f.png"}, {"last_frame": "refs/l.png"},
                      {"pins": "12"}, {"render_strategy": "windowed_long_video"}):
            b = dict(base_scenes[1], **extra)
            try:
                tw.extend_plan(base_scenes, b, 24, "cli")
            except ValueError as exc:
                self.assertIn("Extend", str(exc))
            else:
                self.fail(f"expected extend_plan to reject {extra}")

        # CF AddGuide and windowed_long_video are mutually exclusive in the same Job.
        scene = {"id": "A", "seconds": 8.0, "shots": 1, "addguide": True,
                 "video_ref": "segments/PREV.mp4", "shot_id": "SHX",
                 "render_strategy": "windowed_long_video"}
        cfg = {"skillpack_root": str(ROOT), "engine": "comfyui", "mode": "dance",
               "scenes": {"from": "list", "list": [dict(scene)]}}
        project = {"engine": "comfyui", "output": {"fps": 24}, "scenes": [dict(scene)]}
        with self.assertRaises(Exception) as ctx:
            build.apply_window_plans(cfg, project, [])
        self.assertIn("互斥", str(ctx.exception))

    def test_capability_list_cli_exposes_stage_capabilities_and_wired_consumers(self):
        cli = [sys.executable, str(ROOT / "scripts/h3av.py")]
        p1 = subprocess.run(cli + ["capability", "list", "--id", "video.latent_extend"],
                            cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p1.returncode, 0, p1.stderr)
        d1 = json.loads(p1.stdout)
        unit = d1["results"][0]["capability"]
        self.assertEqual(unit["id"], "video.latent_extend")
        self.assertTrue(unit.get("consumed_by"))

        p2 = subprocess.run(cli + ["capability", "list", "--id", "video.continuity.long_shot"],
                            cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p2.returncode, 0, p2.stderr)
        d2 = json.loads(p2.stdout)
        summary = d2["results"][0]["capability"]["summary"]
        self.assertIn("Intra-generation", summary)
        self.assertIn("Generate-and-refine", summary)

        for kf_id in ("video.h3.fl2va", "video.condition.first_frame", "video.condition.last_frame"):
            pk = subprocess.run(cli + ["capability", "list", "--id", kf_id],
                                cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(pk.returncode, 0, f"{kf_id}: {pk.stderr}")


    def test_explicit_tela_single_pass_uses_651_hard_cap_not_15s_default_and_is_advisory_only(self):
        import copy
        for seconds in (18.0, 20.0, 26.0):
            scenes = [{"id": "A", "seconds": seconds, "shot_id": "SH1", "shots": 1,
                       "render_strategy": "single_pass"}]
            snapshot = copy.deepcopy(scenes)
            out = gs.compile_generation_intents(scenes, engine="tela", transport="cli", fps=24)
            job = out["jobs"]["A"]
            self.assertEqual(scenes, snapshot, "候选编译不得改写输入 project/plan 场景")
            self.assertTrue(job["candidates"]["single_pass"]["available"], job["candidates"]["single_pass"])
            self.assertEqual(job["selection"], "declared_available", job)
            self.assertEqual(job["recommended"], "single_pass")
            self.assertIsNone(job["blocking_reason"])

        # continuity_contract 里的显式 generation_preference 同样属于显式声明。
        out_pref = gs.compile_generation_intents(
            [{"id": "A", "seconds": 20.0, "shot_id": "SH1", "shots": 1,
              "continuity_contract": {"generation_preference": "single_pass"}}],
            engine="tela", transport="cli", fps=24)
        self.assertEqual(out_pref["jobs"]["A"]["selection"], "declared_available")
        self.assertEqual(out_pref["jobs"]["A"]["recommended"], "single_pass")

        # 未指定策略：ordinary 15s/362 帧普通生产默认目标仍用于默认推荐，不默认单窗 20s。
        out_unspecified = gs.compile_generation_intents(
            [{"id": "A", "seconds": 20.0, "shot_id": "SH1", "shots": 1}],
            engine="tela", transport="cli", fps=24)
        self.assertNotEqual(out_unspecified["jobs"]["A"]["recommended"], "single_pass")

        # 超过引擎单次采样硬上限 SINGLE_PASS_MAX_FRAMES(651)：候选标记不可用（advisory），不强制拆窗动作。
        out_over_hard = gs.compile_generation_intents(
            [{"id": "A", "seconds": 28.0, "shot_id": "SH1", "shots": 1,
              "render_strategy": "single_pass"}], engine="tela", transport="cli", fps=24)
        over_job = out_over_hard["jobs"]["A"]
        self.assertGreater(tw.frames_from_seconds(28.0, 24), tw.SINGLE_PASS_MAX_FRAMES)
        self.assertFalse(over_job["candidates"]["single_pass"]["available"])
        self.assertEqual(over_job["selection"], "declared_unsupported")
        self.assertIn("651", over_job["blocking_reason"])


if __name__ == "__main__":
    unittest.main()
