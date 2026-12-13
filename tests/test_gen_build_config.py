"""Script-first build-config generation.

These tests pin the workflow rule: configuration comes from project facts, not
from a copyable example. They also cover four-segment projects, missing facts,
audio mapping, engine-capability changes and a different working directory.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
GEN = REPO / "tools" / "gen_build_config.py"


def load_gen():
    spec = importlib.util.spec_from_file_location("_h3_gen_test", GEN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_json(path: Path, obj) -> None:
    write(path, json.dumps(obj, ensure_ascii=False, indent=2))


def make_project(root: Path, engine: str = "tela", segments: int = 4,
                 audio: bool = True, prompts: bool = True) -> Path:
    (root / "task").mkdir(parents=True)
    cfg = {
        "schema": "build-config/v1",
        "name": "case",
        "mode": "dance",
        "engine": engine,
        "workflows": [],
        "scenes": {"from": "segment_plan", "file": "task/segment-plan.json",
                   "prompt_file": "prompts/seg{nn}.md"},
    }
    if engine == "comfyui":
        cfg.update({
            "workflows": [{"file": "workflow.api.json", "source": "workflow.api.json"}],
            "video_workflow": "workflow.api.json",
            "video_map": {"prompt": {"node": "1", "field": "text"},
                          "video_output": {"node": "2"}},
            "capabilities": {"image_slots": 1, "audio_input": "unsupported",
                             "aspect_ratio": {"status": "adjustable", "values": ["9:16"]},
                             "megapixels": {"status": "adjustable", "values": [0.8]},
                             "fps": {"status": "fixed", "values": [24]},
                             "duration": {"status": "adjustable", "max_seconds": 15},
                             "subtitles": "supported", "dialogue_audio": "supported"},
        })
        write_json(root / "workflow.api.json", {
            "1": {"class_type": "PrimitiveStringMultiline", "inputs": {"text": "x"}},
            "2": {"class_type": "SaveVideo", "inputs": {}},
        })
    write_json(root / "task/build-config.json", cfg)
    plan = {"segments": []}
    for n in range(1, segments + 1):
        item = {"id": f"S{n:02d}", "seconds": 8.0,
                "ref_files": ["reference/pic1.png"]}
        if audio:
            item["audio_file"] = f"music/seg{n:02d}.mp3"
            write(root / f"music/seg{n:02d}.mp3", "fake")
        plan["segments"].append(item)
        if prompts:
            write(root / f"prompts/seg{n:02d}.md",
                  f"# S{n:02d}\n## 中文设计稿\n- x\n\n## H3 BODY\n"
                  "integrated_multimodal_description:\nFour dancers move.\n")
    write_json(root / "task/segment-plan.json", plan)
    write(root / "reference/pic1.png", "fake")
    write_json(root / "reference-map.json", {
        "assets": [{"label": "<Picture 1>", "source": "reference/pic1.png",
                    "character_id": "CHAR-A", "scope": "all"}]})
    return root


class GenBuildConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="h3gen_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.gen = load_gen()

    def test_capability_resolution_is_recorded_in_source_trace(self):
        root = make_project(self.tmp / "cap")
        write_json(root / "task/capability-requests.json", {
            "schema": "capability-request/v1",
            "requests": [{"request_id": "r1", "capability_id": "video.h3.ref2va",
                          "necessity": "hard"}],
        })
        write_json(root / "task/capability-resolution.json", {
            "schema": "capability-resolution/v1",
            "catalog_version": "1.0.0",
            "engine": "tela",
            "requests": [{
                "request_id": "r1", "capability_id": "video.h3.ref2va",
                "necessity": "hard", "outcome": "satisfied",
                "selected": {"implementation_id": "impl.h3.ref2va.runner",
                             "kind": "engine", "provider": "runner/run_all.py"},
            }],
            "summary": {"satisfied": 1, "degraded": 0, "blocked": 0,
                        "unknown": 0, "needs_confirmation": 0,
                        "hard_blocked": False},
            "warnings": [],
        })
        result = self.gen.generate(root, write=False)
        self.assertTrue(result["ok"])
        trace = result["trace"]
        self.assertEqual("tela", trace["capability_resolution"]["engine"])
        self.assertEqual("impl.h3.ref2va.runner",
                         trace["capability_resolution"]["selected"][0]["implementation_id"])
        self.assertIn("capability_resolution", trace["fields"])
        self.assertIn("task/capability-resolution.json", trace["inputs"])

    def test_hard_blocked_capability_resolution_stops_build(self):
        root = make_project(self.tmp / "cap-blocked")
        write_json(root / "task/capability-resolution.json", {
            "schema": "capability-resolution/v1",
            "catalog_version": "1.0.0",
            "engine": "tela",
            "requests": [],
            "summary": {"satisfied": 0, "degraded": 0, "blocked": 1,
                        "unknown": 0, "needs_confirmation": 0,
                        "hard_blocked": True},
            "warnings": [],
        })
        with self.assertRaises(self.gen.GenError) as ctx:
            self.gen.generate(root, write=False)
        self.assertIn("hard_blocked", str(ctx.exception))

    def test_capability_resolution_engine_mismatch_stops_build(self):
        root = make_project(self.tmp / "cap-engine")
        write_json(root / "task/capability-resolution.json", {
            "schema": "capability-resolution/v1",
            "catalog_version": "1.0.0",
            "engine": "comfyui",
            "requests": [],
            "summary": {"satisfied": 0, "degraded": 0, "blocked": 0,
                        "unknown": 0, "needs_confirmation": 0,
                        "hard_blocked": False},
            "warnings": [],
        })
        with self.assertRaises(self.gen.GenError) as ctx:
            self.gen.generate(root, write=False)
        self.assertIn("两套引擎事实不能混用", str(ctx.exception))

    def test_capability_requests_without_resolution_stop_build(self):
        root = make_project(self.tmp / "cap-missing")
        write_json(root / "task/capability-requests.json", {
            "schema": "capability-request/v1",
            "requests": [{"request_id": "r1", "capability_id": "video.h3.ref2va",
                          "necessity": "hard"}],
        })
        with self.assertRaises(self.gen.GenError) as ctx:
            self.gen.generate(root, write=False)
        self.assertIn("capability-resolution.json", str(ctx.exception))

    def test_tela_megapixels_recommends_but_does_not_cap(self):
        """1.0MP 是 16GB 实测建议值；1.2MP 必须能通过生成器（不是 range.max）。"""
        root = make_project(self.tmp / "p")
        result = self.gen.generate(root, write=False)
        self.assertTrue(result["ok"])
        mp = result["config"]["capabilities"]["megapixels"]
        self.assertEqual(0.1, mp["range"]["min"])
        self.assertNotIn("max", mp["range"])
        self.assertEqual(1.0, mp["recommended_max"])
        self.assertIn("16GB", mp["recommended_basis"])

    def test_absent_output_gets_package_default_and_traceable_source(self):
        root = make_project(self.tmp / "p")
        result = self.gen.generate(root, write=False)
        out = result["config"]["output"]
        self.assertEqual("9:16 (Portrait Widescreen)", out["aspect_ratio"])
        self.assertEqual(0.8, out["megapixels"])
        self.assertEqual("package_default", out["sources"]["aspect_ratio"])
        self.assertEqual("package_default", out["sources"]["megapixels"])

    def test_explicit_output_is_never_overwritten_by_package_default(self):
        root = make_project(self.tmp / "p")
        cfg = json.loads((root / "task/build-config.json").read_text(encoding="utf-8"))
        cfg["output"] = {"aspect_ratio": "16:9", "megapixels": 1.2,
                         "sources": {"aspect_ratio": "user", "megapixels": "user"}}
        write_json(root / "task/build-config.json", cfg)
        result = self.gen.generate(root, write=False)
        out = result["config"]["output"]
        self.assertEqual("16:9", out["aspect_ratio"])
        self.assertEqual(1.2, out["megapixels"])
        self.assertEqual("user", out["sources"]["aspect_ratio"])
        self.assertEqual("user", out["sources"]["megapixels"])

    def test_tela_image_input_describes_placeholder_and_all_slots(self):
        root = make_project(self.tmp / "p")
        result = self.gen.generate(root, write=False)
        img = result["config"]["video_map"]["image_input"]
        self.assertEqual("ref_image_{i}", img["field"])
        self.assertEqual("ref_image_{i}", img["placeholder_field"])
        self.assertGreaterEqual(img["slots"], 8)

    def test_check_then_write_four_segments(self):
        root = make_project(self.tmp / "p")
        before = (root / "task/build-config.json").read_text(encoding="utf-8")
        result = self.gen.generate(root, write=False)
        self.assertTrue(result["ok"])
        self.assertEqual(4, len(result["trace"]["segments"]))
        self.assertEqual(["reference/pic1.png"],
                         result["config"]["scenes"]["overrides"]["S01"]["ref_files"])
        self.assertEqual("music/seg01.mp3",
                         result["config"]["scenes"]["overrides"]["S01"]["audio_file"])
        self.assertEqual(32, result["config"]["output"]["align"])
        self.assertEqual(before, (root / "task/build-config.json").read_text(encoding="utf-8"),
                         "check mode must not write")
        result = self.gen.generate(root, write=True)
        self.assertTrue(result["ok"])
        cfg = json.loads((root / "task/build-config.json").read_text(encoding="utf-8"))
        self.assertEqual("tela", cfg["engine"])
        self.assertEqual("skillpack://templates/tela/tela-video-ref2va.json",
                         cfg["workflows"][0]["source"])
        self.assertEqual(4, len(result["trace"]["segments"]))
        self.assertEqual(["S01", "S02", "S03", "S04"],
                         [s["id"] for s in result["trace"]["segments"]])
        self.assertEqual(27.125, cfg["capabilities"]["duration"]["max_seconds"])
        self.assertEqual(651, cfg["capabilities"]["duration"]["single_pass_frames"])
        self.assertEqual(120, cfg["max_segment_seconds"])
        self.assertTrue((root / "task/build-config.source.json").is_file())
        self.assertTrue((root / "task/build-config.bak.json").is_file())

    def test_generate_preserves_tela_set_inputs_and_video_map(self):
        root = make_project(self.tmp / "p")
        cfg = json.loads((root / "task/build-config.json").read_text(encoding="utf-8"))
        cfg["workflows"] = [{
            "file": "workflow.api.json",
            "source": "skillpack://templates/tela/tela-video-ref2va.json",
            "aliases": ["workflow_first.api.json"],
            "expect_output": "1",
            "set_inputs": {"1": {
                "checkpoint": "minimax-h3-ref2va-nvfp4.safetensors",
                "quant": "dit=nvfp4a8,vae-video-dec=int8",
            }},
        }]
        cfg["video_workflow"] = "workflow.api.json"
        cfg["video_map"] = {"prompt": {"node": "1", "field": "custom_prompt"}}
        write_json(root / "task/build-config.json", cfg)

        result = self.gen.generate(root, write=True)
        self.assertTrue(result["ok"])
        out = json.loads((root / "task/build-config.json").read_text(encoding="utf-8"))
        self.assertEqual("minimax-h3-ref2va-nvfp4.safetensors",
                         out["workflows"][0]["set_inputs"]["1"]["checkpoint"])
        self.assertEqual("dit=nvfp4a8,vae-video-dec=int8",
                         out["workflows"][0]["set_inputs"]["1"]["quant"])
        self.assertEqual("custom_prompt", out["video_map"]["prompt"]["field"])
        self.assertIn("seed", out["video_map"], "generated keys must still be filled")

    def test_reset_workflows_is_explicit_and_destructive(self):
        root = make_project(self.tmp / "p")
        cfg = json.loads((root / "task/build-config.json").read_text(encoding="utf-8"))
        cfg["workflows"] = [{
            "file": "workflow.api.json",
            "source": "skillpack://templates/tela/tela-video-ref2va.json",
            "set_inputs": {"1": {"checkpoint": "custom.safetensors"}},
        }]
        cfg["video_workflow"] = "workflow.api.json"
        write_json(root / "task/build-config.json", cfg)

        result = self.gen.generate(root, write=True, reset_workflows=True)
        self.assertTrue(result["ok"])
        out = json.loads((root / "task/build-config.json").read_text(encoding="utf-8"))
        self.assertNotIn("set_inputs", out["workflows"][0])

    def test_extra_tela_workflow_is_preserved(self):
        root = make_project(self.tmp / "p")
        cfg = json.loads((root / "task/build-config.json").read_text(encoding="utf-8"))
        cfg["workflows"] = [
            {"file": "workflow_guide.api.json",
             "source": "skillpack://templates/tela/tela-video-ref2va.json",
             "set_inputs": {"1": {"audio": "forced"}}},
            {"file": "workflow.api.json",
             "source": "skillpack://templates/tela/tela-video-ref2va.json"},
        ]
        cfg["video_workflow"] = "workflow_guide.api.json"
        write_json(root / "task/build-config.json", cfg)

        result = self.gen.generate(root, write=True)
        self.assertTrue(result["ok"])
        out = json.loads((root / "task/build-config.json").read_text(encoding="utf-8"))
        self.assertEqual(["workflow_guide.api.json", "workflow.api.json"],
                         [w["file"] for w in out["workflows"]])
        self.assertEqual("workflow_guide.api.json", out["video_workflow"])

    def test_missing_prompt_is_an_error(self):
        root = make_project(self.tmp / "p", prompts=False)
        with self.assertRaises(self.gen.GenError) as ctx:
            self.gen.generate(root)
        self.assertIn("提示词不存在", str(ctx.exception))

    def test_empty_h3_body_is_an_error(self):
        root = make_project(self.tmp / "p")
        write(root / "prompts/seg03.md", "# S03\n## H3 BODY\n\n")
        with self.assertRaises(self.gen.GenError) as ctx:
            self.gen.generate(root)
        self.assertIn("H3 BODY 为空", str(ctx.exception))

    def test_missing_audio_is_an_error(self):
        root = make_project(self.tmp / "p", audio=False)
        # segment-plan without audio_file: warns for silent, but an explicit
        # missing file must fail. Add one explicit path that does not exist.
        plan = json.loads((root / "task/segment-plan.json").read_text(encoding="utf-8"))
        plan["segments"][0]["audio_file"] = "music/nope.mp3"
        write_json(root / "task/segment-plan.json", plan)
        with self.assertRaises(self.gen.GenError) as ctx:
            self.gen.generate(root)
        self.assertIn("audio_file 不存在", str(ctx.exception))

    def test_missing_reference_file_is_an_error(self):
        root = make_project(self.tmp / "p")
        write_json(root / "reference-map.json", {
            "assets": [{"label": "<Picture 1>", "source": "reference/nope.png"}]})
        with self.assertRaises(self.gen.GenError) as ctx:
            self.gen.generate(root)
        self.assertIn("引用的文件不存在", str(ctx.exception))

    def test_comfyui_without_mapping_is_an_error(self):
        root = make_project(self.tmp / "p", engine="comfyui")
        cfg = json.loads((root / "task/build-config.json").read_text(encoding="utf-8"))
        cfg["video_map"] = {}
        write_json(root / "task/build-config.json", cfg)
        with self.assertRaises(self.gen.GenError) as ctx:
            self.gen.generate(root)
        self.assertIn("ComfyUI 工程缺少", str(ctx.exception))

    def test_engine_lock_mismatch_is_an_error(self):
        root = make_project(self.tmp / "p")
        cfg = json.loads((root / "task/build-config.json").read_text(encoding="utf-8"))
        cfg["engine_lock"] = {"locked": True, "engine": "comfyui"}
        write_json(root / "task/build-config.json", cfg)
        with self.assertRaises(self.gen.GenError) as ctx:
            self.gen.generate(root)
        self.assertIn("engine_lock", str(ctx.exception))

    def test_cuts_manifest_audio_copy_and_derive(self):
        root = make_project(self.tmp / "p", audio=False)
        plan = json.loads((root / "task/segment-plan.json").read_text(encoding="utf-8"))
        for item in plan["segments"]:
            item.pop("audio_file", None)
        write_json(root / "task/segment-plan.json", plan)
        write_json(root / "task/cuts_manifest.json", {"segments": [
            {"id": f"S{n:02d}", "start": 0, "end": 8, "file": f"task/s{n:02d}.mp3"}
            for n in range(1, 5)]})
        for n in range(1, 5):
            write(root / f"task/s{n:02d}.mp3", "fake")
        cfg = json.loads((root / "task/build-config.json").read_text(encoding="utf-8"))
        cfg["scenes"]["from"] = "cuts_manifest"
        cfg["scenes"]["file"] = "task/cuts_manifest.json"
        write_json(root / "task/build-config.json", cfg)
        result = self.gen.generate(root)
        self.assertTrue(result["ok"])
        self.assertEqual("segments/audio/{basename:file}",
                         result["config"]["scenes"]["derive"]["audio_file"])
        self.assertIn({"from": "task/*.mp3", "to": "segments/audio"},
                      result["config"]["copy"])

    def test_tela_capability_has_one_source(self):
        root = make_project(self.tmp / "p")
        profiles = self.tmp / "profiles.json"
        template = self.tmp / "template.json"
        write_json(profiles, {"vram_guidance": {"single_pass_policy": {
            "single_pass_frames": 480, "single_pass_seconds": 20.0, "fps": 24,
            "max_segment_seconds": 90}}})
        write_json(template, {"7": {"class_type": "TelaVideo", "inputs": {
            "prompt": "", "seed": 0, "frames": 0, "width": 0, "height": 0,
            "ref_image_0": "", "ref_audio_0": "", "ref_video_0": ""}}})
        with mock.patch.object(self.gen, "TELA_PROFILES", profiles), \
             mock.patch.object(self.gen, "TELA_VIDEO", template):
            facts = self.gen.tela_facts()
        self.assertEqual(480, facts["frames"])
        self.assertEqual(20.0, facts["seconds"])
        self.assertEqual(90, facts["max_segment_seconds"])
        self.assertEqual("7", facts["node_id"])

    def test_cli_runs_from_another_cwd_without_pythonpath(self):
        root = make_project(self.tmp / "p")
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
                   PYTHONDONTWRITEBYTECODE="1")
        env.pop("PYTHONPATH", None)
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(GEN), str(root),
                            "--check", "--json"],
                           cwd=str(self.tmp), capture_output=True, text=True,
                           encoding="utf-8", env=env)
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        self.assertIn('"ok": true', r.stdout)

    def test_h3av_config_generate_dispatches(self):
        root = make_project(self.tmp / "p")
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
                   PYTHONDONTWRITEBYTECODE="1", H3AV_DISABLE_TELA_PROBE="1")
        r = subprocess.run([sys.executable, "-X", "utf8",
                            str(REPO / "scripts" / "h3av.py"),
                            "config", "generate", str(root), "--write", "--json"],
                           cwd=str(self.tmp), capture_output=True, text=True,
                           encoding="utf-8", env=env)
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        cfg = json.loads((root / "task/build-config.json").read_text(encoding="utf-8"))
        self.assertTrue(cfg["video_map"])
        self.assertTrue(cfg["workflows"])


if __name__ == "__main__":
    unittest.main()
