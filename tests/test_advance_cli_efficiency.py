#!/usr/bin/env python3
"""Tests for task advance --scope/--brief aliases, compact default JSON, and capability split."""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import capability_decision as cd  # noqa: E402
import capability_tech_check as ctc  # noqa: E402
import project_cli  # noqa: E402

MOVED_NAMES = (
    "digest", "file_hash", "read", "_read_json_if", "_rel_in_root", "_wf_disk_path",
    "_workflow_graph", "_build_module", "_upstream", "prompt_rewriters", "cf_prompt_errors",
    "_cf_observed_models", "_cf_profile_errors", "_condition_bindings", "_execution_conditions",
    "_lora_entries", "_lora_errors", "_continuity_contract_for", "_explicit_continuity_requests",
    "_continuity_request_errors", "targets", "_request_facts", "_common_continuity",
    "_basic_config_technical_errors", "_request_is_hard_technical_block", "_hard_request_technical_errors",
    "_inventory_technical_errors", "_rr_relative_path", "_graph_technical_errors", "check_compiled",
    "_policy_hash", "_static_inputs", "_execution_copy_paths", "_write_text_map", "make_receipt",
    "verify_receipt",
)


def _write_minimal_drama(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "project.manifest.json").write_text(
        json.dumps({"mode": "drama", "delivery_scope": "generate"}, ensure_ascii=False),
        encoding="utf-8")
    (root / "task/drama").mkdir(parents=True, exist_ok=True)
    (root / "task/director-manuscript.md").write_text(
        "# 导演母稿\n雨夜霓虹街道，主角撑伞走过街角，镜头缓慢推进。\n", encoding="utf-8")
    plan = {
        "schema_version": "drama-director-plan/v2",
        "scenes": [{
            "scene_id": "SC01",
            "shots": [{"shot_id": "SC01-SH01"}],
            "jobs": [{"job_id": "J01", "shot_refs": ["SC01-SH01"], "duration_seconds": 6,
                      "h3_mode": "T2VA", "scene_time_range": [0, 6], "continuity_mode": "scene_opening"}],
        }],
        "dialogue_lines": [],
        "voice_profiles": [],
    }
    (root / "task/drama/drama-plan.json").write_text(
        json.dumps(plan, ensure_ascii=False), encoding="utf-8")


def _clean_cf_graph() -> dict:
    return {
        "92": {"class_type": "SaveVideo", "inputs": {"video": ["11", 0], "filename_prefix": "video/h3"}},
        "11": {"class_type": "CreateVideo", "inputs": {"images": ["10", 0], "fps": 24.0}},
        "10": {"class_type": "KSampler", "inputs": {
            "model": ["20", 0], "positive": ["30", 0], "latent_image": ["40", 0],
            "seed": 1, "steps": 8, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "20": {"class_type": "UNETLoader", "inputs": {"unet_name": "minimax_h3.safetensors", "weight_dtype": "default"}},
        "30": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {
            "prompt": "placeholder", "width": 640, "height": 360, "length": 124, "clip": ["21", 0], "vae": ["22", 0]}},
        "21": {"class_type": "CLIPLoader", "inputs": {"clip_name": "clip.safetensors", "type": "minimax"}},
        "22": {"class_type": "VAELoader", "inputs": {"vae_name": "vae.safetensors"}},
        "40": {"class_type": "EmptyLatentImage", "inputs": {"width": 640, "height": 360, "batch_size": 1}},
    }


class AdvanceScopeAndBriefTests(unittest.TestCase):
    def test_parser_accepts_scope_and_brief(self):
        args = project_cli.build_parser().parse_args(
            ["task", "advance", "D:/proj", "--scope", "prompts", "--json", "--brief"])
        self.assertEqual(args.scope, "prompts")
        self.assertTrue(args.brief)
        self.assertFalse(args.details)
        self.assertIsNone(args.until)

    def test_scope_maps_to_until_and_until_wins(self):
        expected = {
            "design": "design", "design_only": "design", "prompts": "prompts",
            "capability": "capability", "build": "build", "preflight": "preflight",
            "final": "final", "generate": "preflight",
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            _write_minimal_drama(root)
            fake_out = {"stop_reason": "COMPLETED", "stage": "design", "issue_count": 0, "issues": []}
            import contextlib, io
            for scope_val, until_val in expected.items():
                with patch.object(project_cli, "advance_stage", return_value=dict(fake_out)) as adv, \
                        patch("run_metrics.timed") as timed, contextlib.redirect_stdout(io.StringIO()):
                    timed.return_value.__enter__.return_value = {}
                    timed.return_value.__exit__.return_value = False
                    rc = project_cli.main(["task", "advance", str(root), "--scope", scope_val, "--json", "--brief"])
                self.assertEqual(rc, 0, f"{scope_val} rc={rc}")
                self.assertEqual(adv.call_args.args[1], until_val, f"{scope_val} -> until")
                self.assertIsNone(adv.call_args.kwargs["scope"])
                self.assertFalse(adv.call_args.kwargs["details"])

            with patch.object(project_cli, "advance_stage", return_value=dict(fake_out)) as adv, \
                    patch("run_metrics.timed") as timed, contextlib.redirect_stdout(io.StringIO()):
                timed.return_value.__enter__.return_value = {}
                timed.return_value.__exit__.return_value = False
                rc = project_cli.main(["task", "advance", str(root), "--until", "design",
                                       "--scope", "prompts", "--json", "--brief"])
            self.assertEqual(rc, 0)
            self.assertEqual(adv.call_args.args[1], "design", "--until must win over --scope")

    def test_h3av_cli_scope_prompts_brief_real_run(self):
        script = str(ROOT / "scripts/h3av.py")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "drama"
            _write_minimal_drama(root)
            env = {**os.environ, "H3AV_HOME": str(Path(tmp) / "home"), "PYTHONUTF8": "1"}
            brief = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", script, "task", "advance", str(root),
                 "--scope", "prompts", "--json", "--brief"],
                capture_output=True, env=env, timeout=120)
            self.assertNotEqual(brief.returncode, 2, brief.stderr.decode("utf-8", "replace"))
            self.assertIn(brief.returncode, (0, 1), brief.stderr.decode("utf-8", "replace"))
            payload = json.loads(brief.stdout.decode("utf-8"))
            self.assertEqual(payload["stage"], "prompts")
            self.assertEqual(payload["stop_reason"], "NEEDS_PROMPT_AUTHORING")
            self.assertLess(len(brief.stdout), 16 * 1024, f"default brief stdout={len(brief.stdout)} bytes")

            until_run = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", script, "task", "advance", str(root),
                 "--until", "prompts", "--json", "--brief"],
                capture_output=True, env=env, timeout=120)
            self.assertEqual(json.loads(until_run.stdout.decode("utf-8"))["stop_reason"],
                             payload["stop_reason"])

            prio = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", script, "task", "advance", str(root),
                 "--until", "design", "--scope", "prompts", "--json", "--brief"],
                capture_output=True, env=env, timeout=120)
            self.assertEqual(prio.returncode, 0, prio.stderr.decode("utf-8", "replace"))
            self.assertEqual(json.loads(prio.stdout.decode("utf-8"))["stage"], "design")


class AdvanceCompactOutputTests(unittest.TestCase):
    def test_reading_queries_are_bounded_and_write_nothing(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_minimal_drama(root)
            def snapshot():
                return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            def query(command, *flags):
                return json.loads(subprocess.check_output([
                    sys.executable, "-B", "-X", "utf8", str(Path(project_cli.REPO) / "scripts/h3av.py"),
                    "reading", command, "--project", str(root), "--stage", "design", "--json", *flags]))
            before = snapshot()
            short = query("plan")
            full = query("plan", "--details")
            self.assertNotIn("on_demand", short)
            self.assertIn("on_demand", full)
            path = full["current"][0]["path"]
            self.assertIn(path, [r["path"] for r in short["sources"]])
            self.assertEqual(query("page", "--path", path)["path"], path)
            self.assertEqual(snapshot(), before)

    def test_real_advance_default_sizes_and_details_expansion(self):
        # task advance 的 _walk 仅做工程检查与派生编译；额外禁止任何子进程以兜底防误跑生成。
        with tempfile.TemporaryDirectory() as tmp, \
                patch("subprocess.run", side_effect=AssertionError("subprocess forbidden")), \
                patch("subprocess.Popen", side_effect=AssertionError("Popen forbidden")):
            root = Path(tmp) / "proj"
            _write_minimal_drama(root)
            design_out = project_cli.advance_stage(root, until="design", details=False)
            prompts_out = project_cli.advance_stage(root, until="prompts", details=False)
            prompts_detail = project_cli.advance_stage(root, until="prompts", details=True)

            design_bytes = len(json.dumps(design_out, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            prompts_bytes = len(json.dumps(prompts_out, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            detail_bytes = len(json.dumps(prompts_detail, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            print(f"\n[measured] design_default={design_bytes}B prompts_default={prompts_bytes}B "
                  f"prompts_details={detail_bytes}B")

            self.assertEqual(design_out["stop_reason"], "COMPLETED")
            self.assertIn("engineering_verified", design_out)
            self.assertLess(design_bytes, 16 * 1024)
            self.assertEqual(prompts_out["stage"], "prompts")
            for key in ("status", "stop_reason", "stage", "issues", "issue_count", "action"):
                self.assertIn(key, prompts_out)
            self.assertLess(prompts_bytes, 16 * 1024)
            self.assertGreater(detail_bytes, prompts_bytes)
            self.assertIn("stage_context", prompts_detail["task"])

    def test_asset_production_and_audio_compacted_only_without_details(self):
        long_cmd = "python " + "x" * 400
        reqs = [{"requirement_id": f"R{i}", "kind": "character_identity", "gap": "no_asset",
                 "prompt_file": f"prompts/r{i}.md", "produce_command": long_cmd, "fulfill_command": long_cmd,
                 "reason": f"gap {i}"} for i in range(10)]
        doc = {
            "action": "PRODUCE_ASSETS", "stage": "design", "route": "drama", "next_query": "q",
            "issues": [{"code": "E_ASSET", "reason": "r" * 200, "action": "fix", "path": "assets/a.png"}],
            "asset_production": {"status": "NEEDS_PRODUCTION", "summary": {"gaps": 10},
                                 "requirements": reqs, "note": "n" * 1500,
                                 "commands": {"needs": "h3av assets needs", "fulfill": long_cmd}},
            "audio_direction": {"draft": "task/drama/drama-plan.json",
                                "produce": "p" * 200, "timing": "t" * 200,
                                "auto": {"status": "READ", "contract": {"state": "PASS", "issues": ["x" * 500]},
                                         "produce": {"status": "PREVIEW", "items": ["y" * 500] * 10}}},
        }
        brief = project_cli._advance_result(json.loads(json.dumps(doc)), False)
        full = project_cli._advance_result(json.loads(json.dumps(doc)), True)
        b_bytes = len(json.dumps(brief, ensure_ascii=False).encode("utf-8"))
        f_bytes = len(json.dumps(full, ensure_ascii=False).encode("utf-8"))
        self.assertEqual(brief["asset_production"]["requirements_count"], 10)
        self.assertEqual(brief["asset_production"]["summary"]["gaps"], 10)
        self.assertLessEqual(len(brief["asset_production"]["requirements"]), 4)
        self.assertNotIn("produce_command", brief["asset_production"]["requirements"][0])
        self.assertEqual(full["asset_production"], doc["asset_production"])
        self.assertGreater(f_bytes, b_bytes * 3)


class CapabilityTechCheckSplitTests(unittest.TestCase):
    def test_reexports_point_to_tech_check_and_no_reverse_import(self):
        for name in MOVED_NAMES:
            self.assertTrue(hasattr(cd, name), f"cd missing {name}")
            self.assertIs(getattr(cd, name), getattr(ctc, name), f"re-export mismatch for {name}")
        for name in ("verify", "discover", "resolve_project", "review_errors", "decision_template"):
            self.assertTrue(callable(getattr(cd, name)), name)
        tree = ast.parse((TOOLS / "capability_tech_check.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self.assertNotIn("capability_decision", [a.name for a in node.names])
            elif isinstance(node, ast.ImportFrom):
                self.assertNotEqual(node.module, "capability_decision")

    def test_public_technical_entrypoints_work_via_cd(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertEqual(cd.verify(root), [])
            graph = _clean_cf_graph()
            project = {
                "engine": "comfyui", "video_workflow": "workflow.api.json",
                "video_map": {"prompt": {"node": "30", "field": "prompt"}, "video_output": {"node": "92"}},
                "output": {"fps": 24},
                "scenes": [{"id": "SEG01", "seconds": 5, "prompt": "clean prompt",
                            "video_workflow": "workflow.api.json", "render_strategy": "single_pass"}],
            }
            (root / "prompts").mkdir(parents=True, exist_ok=True)
            (root / "prompts/seg01.md").write_text("clean prompt\n", encoding="utf-8")
            writes = {
                (root / "workflow.api.json").resolve(): json.dumps(graph),
                (root / "project.json").resolve(): json.dumps(project),
            }
            for path, text in writes.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            self.assertEqual(cd.check_compiled(root, project, {"workflow.api.json": graph}, writes), [])
            receipt = cd.make_receipt(root, writes, {"workflow.api.json": graph})
            (root / cd.RECEIPT).parent.mkdir(parents=True, exist_ok=True)
            (root / cd.RECEIPT).write_text(json.dumps(receipt), encoding="utf-8")
            self.assertEqual(cd.verify_receipt(root, "project.json"), [])
            # 与契约测试一致：patch cd._policy_hash 不影响 verify_receipt。
            with patch.object(cd, "_policy_hash", return_value="f" * 64):
                self.assertEqual(cd.verify_receipt(root, "project.json"), [])
            (root / "prompts/seg01.md").write_text("tampered prompt\n", encoding="utf-8")
            errs = cd.verify_receipt(root, "project.json")
            self.assertTrue(any("E_CAPABILITY_EXECUTION_RECEIPT" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main()
