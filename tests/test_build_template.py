"""Regression tests for templates/build.py, the task build template.

Covers: end-to-end build of a drama task, the three scene sources, conditional
segment rules with placeholders, preview variants, and the errors the template
must catch before anything is written. TelaBuildTests covers engine=tela: the
pack's Tela parameter templates referenced via skillpack://, the build-time
checks, and the engine/template exclusivity. Run with:
  python -I -X utf8 -B -m unittest discover -s tests -v
"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TESTS = REPO / "tests"
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))
from tests.tela_support import (CHECKPOINT, LORA, MEDIA_MP4, MEDIA_PNG, fake_cli_env,
                          fake_tela_cli, runner_env)  # noqa: E402
TEMPLATE = REPO / "templates" / "build.py"
EXAMPLE_PLAN = REPO / "examples" / "drama" / "director-plan-v1.example.json"

SOURCE_GRAPH = {
    "1": {"class_type": "PrimitiveStringMultiline", "inputs": {"text": "old prompt"}},
    "2": {"class_type": "RandomNoise", "inputs": {"noise_seed": 0}},
    "3": {"class_type": "PrimitiveFloat", "inputs": {"value": 5.0}},
    "4": {"class_type": "LoadImage", "inputs": {"image": "none.png"}},
    "5": {"class_type": "ImageScaleBy", "inputs": {"image": ["4", 0], "width": 64,
                                                   "height": 64, "scale_method": "nearest-exact",
                                                   "crop": "disabled"}},
    "6": {"class_type": "CreateVideo", "inputs": {"images": ["5", 0], "fps": ["3", 0],
                                                  "bit_depth": 8, "color_space": "sRGB",
                                                  "chroma_subsampling": "auto", "codec": "none"}},
    "8": {"class_type": "SaveVideo", "inputs": {"video": ["6", 0], "filename_prefix": "x",
                                                "format": "auto", "codec": "auto",
                                                "format.codec": "auto"}},
    "99": {"class_type": "easy showAnything", "inputs": {"anything": ["8", 0]}},
}

VIDEO_MAP = {
    "prompt": {"node": "1", "field": "text"},
    "seed": {"node": "2", "field": "noise_seed"},
    "seconds": {"node": "3", "field": "value", "source": "seconds"},
    "image_input": {"node": "4", "field": "image"},
    "video_output": {"node": "8"},
}

CAPS = {
    "image_slots": 1, "audio_input": "unsupported",
    "aspect_ratio": {"status": "adjustable", "values": ["9:16 (Portrait Widescreen)"]},
    "megapixels": {"status": "adjustable", "values": [0.8]},
    "fps": {"status": "fixed", "values": [24]},
    "duration": {"status": "adjustable", "max_seconds": 15},
    "subtitles": "unsupported", "dialogue_audio": "supported",
}

PROMPT = ("# {sid}\n## 中文设计稿\n- 说明\n\n## H3 BODY (English only)\n"
          "Night office. {pics} is the only reference. The camera does not move.\n")


def drama_config() -> dict:
    """A fresh deep copy every time: negative tests mutate the maps in place."""
    return copy.deepcopy({
        "schema": "build-config/v1",
        "mode": "drama",
        "workflows": [{
            "file": "workflow_first.api.json", "source": "task/workflow_source.api.json",
            "aliases": ["workflow.api.json"], "remove_nodes": ["99"],
            "set_inputs": {"8": {"filename_prefix": "video/test"}}, "expect_output": "8",
        }],
        "video_workflow": "workflow_first.api.json",
        "video_map": VIDEO_MAP,
        "defaults": {"seed": 336, "fps": 24},
        "output": {"profile": "portrait", "aspect_ratio": "9:16 (Portrait Widescreen)",
                   "megapixels": 0.8, "fps": 24},
        "capabilities": CAPS,
        "user_options": {"lipsync_policy": "none"},
        "scenes": {"from": "director_plan", "file": "task/drama/drama-plan.json",
                   "defaults": {"ref_files": ["reference/pic.png"]}},
    })


class Task:
    """A throwaway task directory with the template copied in as task/build.py."""

    def __init__(self, root: Path):
        self.root = root
        (root / "task").mkdir(parents=True)
        shutil.copy2(TEMPLATE, root / "task" / "build.py")

    def write(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")

    def json(self, rel: str, obj) -> None:
        self.write(rel, json.dumps(obj, ensure_ascii=False, indent=2))

    def prompts(self, ids, pics="<Picture 1>") -> None:
        for n, sid in enumerate(ids, 1):
            self.write(f"prompts/seg{n:02d}.md", PROMPT.format(sid=sid, pics=pics))

    def build(self, *extra, env_extra=None) -> tuple[int, str]:
        env = dict(os.environ, H3_SKILLPACK_ROOT=str(REPO), PYTHONUTF8="1",
                   PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
        env.update(env_extra or {})
        r = subprocess.run([sys.executable, "-X", "utf8", "-B", "task/build.py", *extra],
                           cwd=str(self.root), env=env, capture_output=True, text=True, encoding="utf-8")
        return r.returncode, (r.stdout or "") + (r.stderr or "")

    def project(self, name="project.json") -> dict:
        return json.loads((self.root / name).read_text(encoding="utf-8"))


class BuildTemplateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3build_")
        self.addCleanup(tmp.cleanup)
        self.task = Task(Path(tmp.name) / "task_x")
        self.task.json("task/workflow_source.api.json", SOURCE_GRAPH)
        (self.task.root / "task" / "drama").mkdir(parents=True)
        shutil.copy2(EXAMPLE_PLAN, self.task.root / "task" / "drama" / "drama-plan.json")
        self.plan = json.loads(EXAMPLE_PLAN.read_text(encoding="utf-8"))
        self.jobs = [jb for sc in self.plan["scenes"] for jb in sc["jobs"]]
        self.task.prompts([jb["job_id"] for jb in self.jobs])
        self.task.write("reference/pic.png", "not a real png, only existence matters")
        self.cfg = drama_config()

    def configure(self) -> None:
        self.task.json("task/build-config.json", self.cfg)

    def assertFails(self, *needles: str) -> str:
        self.configure()
        code, out = self.task.build()
        self.assertEqual(code, 1, out)
        self.assertIn("BUILD FAILED", out)
        for n in needles:
            self.assertIn(n, out)
        self.assertFalse((self.task.root / "project.json").exists(), "failed build must not write project.json")
        return out

    # ------------------------------------------------------------ drama end to end

    def test_drama_build_end_to_end(self):
        self.configure()
        code, out = self.task.build()
        self.assertEqual(code, 0, out)
        self.assertIn("BUILD OK", out)
        proj = self.task.project()
        self.assertEqual(proj["mode"], "drama")
        self.assertEqual([s["id"] for s in proj["scenes"]], [j["job_id"] for j in self.jobs])
        self.assertEqual([s["seconds"] for s in proj["scenes"]], [j["duration_seconds"] for j in self.jobs])
        for s in proj["scenes"]:
            self.assertEqual(s["shots"], 1)
            self.assertEqual(s["ref_files"], ["reference/pic.png"])
            self.assertEqual(s["file"], f"segments/{s['id']}.mp4")
            # only the English body after the marker goes into the prompt
            self.assertTrue(s["prompt"].startswith("Night office. <Picture 1>"))
            self.assertNotIn("中文设计稿", s["prompt"])
            self.assertNotIn("## H3 BODY", s["prompt"])
        self.assertEqual(proj["video_map"], VIDEO_MAP)
        self.assertEqual(proj["image_map"], {})
        self.assertNotIn("engine", proj)      # 缺省引擎不写进 project.json（Runner 同样缺省 comfyui）
        self.assertEqual(proj["assets"], [])
        self.assertEqual(proj["merged_file"], "output/merged.mp4")
        self.assertEqual(proj["features"], {"music_sync": False, "dance_choreography": False,
                                            "dialogue_lipsync": False})

    def test_video_job_spec_is_engine_neutral_and_body_free(self):
        self.configure()
        code, out = self.task.build(env_extra={"H3AV_DISABLE_TELA_PROBE": "1"})
        self.assertEqual(code, 0, out)
        spec = json.loads((self.task.root / "video-job-spec.json").read_text(encoding="utf-8"))
        self.assertEqual(spec["schema"], "video-job-spec/1")
        self.assertEqual([j["id"] for j in spec["jobs"]], ["S01", "S02", "S03"])
        self.assertEqual(set(spec["output"]), {"aspect_ratio", "megapixels", "fps", "align"})
        self.assertIn("ref_image", spec["requires"])
        self.assertNotIn("comfyui_node", json.dumps(spec))          # 不带节点号
        for j in spec["jobs"]:
            self.assertGreater(j["prompt_chars"], 0)
            self.assertNotIn("Night office", json.dumps(j, ensure_ascii=False))   # 不复制正文
        self.assertEqual(spec["engines"]["comfyui"]["workflow"], "workflow_first.api.json")

    def test_engine_policy_keeps_comfyui_when_no_tela_is_available(self):
        self.configure()
        code, out = self.task.build(env_extra={"H3AV_DISABLE_TELA_PROBE": "1"})
        self.assertEqual(code, 0, out)
        proj = self.task.project()
        self.assertEqual(proj["engine_policy"]["preference"], "comfyui")
        self.assertEqual(proj["engine_policy"]["fallback"], "none")
        self.assertFalse(proj["engine_policy"]["allow_automatic_fallback"])
        self.assertFalse(proj["engine_policy"]["preserve_legacy_engine"])

    def test_workflow_is_copied_trimmed_and_aliased(self):
        self.configure()
        code, out = self.task.build()
        self.assertEqual(code, 0, out)
        first = json.loads((self.task.root / "workflow_first.api.json").read_text(encoding="utf-8"))
        alias = json.loads((self.task.root / "workflow.api.json").read_text(encoding="utf-8"))
        self.assertNotIn("99", first)
        self.assertEqual(first["8"]["inputs"]["filename_prefix"], "video/test")
        self.assertEqual(first, alias)
        src = json.loads((self.task.root / "task" / "workflow_source.api.json").read_text(encoding="utf-8"))
        self.assertIn("99", src, "the source file must be left untouched")

    def test_policy_and_merged_prompts_are_written(self):
        self.configure()
        code, out = self.task.build()
        self.assertEqual(code, 0, out)
        policy = json.loads((self.task.root / "execution-policy.json").read_text(encoding="utf-8"))
        self.assertEqual(policy["base_url"], "http://127.0.0.1:8188")
        self.assertEqual(policy["comfy_input_dir"], "")
        merged = (self.task.root / "全部提示词合并.md").read_text(encoding="utf-8")
        for jb in self.jobs:
            self.assertIn(f"## {jb['job_id']} · ", merged)
        self.assertEqual(merged.count("\n---\n"), len(self.jobs) - 1)

    def test_outputs_pass_the_repo_validators(self):
        self.configure()
        code, out = self.task.build()
        self.assertEqual(code, 0, out)
        self.assertIn("PROMPT VALIDATION OK", out)
        self.assertIn("drama director plan valid", out)

    def test_dry_run_writes_nothing(self):
        self.configure()
        code, out = self.task.build("--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn("DRY-RUN OK", out)
        self.assertFalse((self.task.root / "project.json").exists())
        self.assertFalse((self.task.root / "workflow_first.api.json").exists())

    # ------------------------------------------------------------ caught before writing

    def test_missing_video_output_fails(self):
        del self.cfg["video_map"]["video_output"]
        self.assertFails("video_output")

    def test_map_pointing_to_missing_node_fails(self):
        self.cfg["video_map"]["prompt"]["node"] = "404"
        self.assertFails("不在对应的工作流里")

    def test_map_pointing_to_missing_field_fails(self):
        self.cfg["video_map"]["seed"]["field"] = "nope"
        self.assertFails("没有输入字段")

    def test_picture_slot_overflow_fails(self):
        self.task.prompts([jb["job_id"] for jb in self.jobs][:1], pics="<Picture 2>")
        self.assertFails("<Picture 2>")

    def test_unknown_scene_key_fails(self):
        self.cfg["scenes"]["defaults"]["foo"] = 1
        self.assertFails("不允许写键 foo")

    def test_ui_format_source_fails(self):
        self.task.json("task/workflow_source.api.json", {"nodes": [], "links": []})
        self.assertFails("界面格式")

    def test_expect_output_on_non_output_node_fails(self):
        self.cfg["workflows"][0]["expect_output"] = "1"
        self.assertFails("不是输出节点")

    def test_removing_a_node_that_others_link_to_fails(self):
        self.cfg["workflows"][0]["remove_nodes"] = ["3"]
        self.assertFails("不存在的节点 3")

    def test_missing_reference_slot_fails(self):
        self.cfg["video_map"]["image_input"] = {"node": "4", "field": "ref_images.ref_image_{i}",
                                                "placeholder_field": "ref_images.ref_image_{i}"}
        self.assertFails("静默丢弃")

    def test_missing_reference_file_fails(self):
        self.cfg["scenes"]["defaults"]["ref_files"] = ["reference/absent.png"]
        self.assertFails("文件不存在")

    def test_capability_mismatch_fails(self):
        self.cfg["output"]["aspect_ratio"] = "16:9 (Widescreen)"
        self.assertFails("不在工作流支持值")

    def test_seconds_out_of_range_fails(self):
        self.cfg["scenes"]["from"] = "list"
        self.cfg["scenes"]["list"] = [{"id": "S01", "seconds": 20}]
        self.cfg["scenes"]["defaults"] = {}
        self.assertFails("越界")

    # ------------------------------------------------------------ other scene sources

    def test_cuts_manifest_list_with_rules_and_placeholders(self):
        cuts = [
            {"id": "S01", "seconds": 10.0, "file": "segments/audio/s01.mp3", "outfit": "coated"},
            {"id": "S02", "seconds": 9.5, "file": "segments/audio/s02.mp3", "outfit": "coated", "continue_from": "S01"},
            {"id": "S03", "seconds": 8.0, "file": "segments/audio/s03.mp3", "outfit": "reveal"},
            {"id": "S04", "seconds": 7.0, "file": "segments/audio/s04.mp3", "outfit": "silhouette", "continue_from": "S03"},
        ]
        self.task.json("task/cuts_manifest.json", cuts)
        for c in cuts:
            self.task.write(c["file"], "ID3")
        self.task.write("reference/duo.png", "x")
        self.task.write("reference/single.png", "x")
        self.task.json("workflow_cont.api.json", SOURCE_GRAPH)
        for n, c in enumerate(cuts, 1):       # a segment with audio must bind <Audio 1> in its body
            entry = ("VISUAL RE-ANCHOR: entry state carried over from the previous segment's "
                     "final frame.\n" if n > 1 else "")
            self.task.write(f"prompts/seg{n:02d}.md",
                            PROMPT.format(sid=c["id"], pics="<Picture 1>")
                            + entry
                            + "<Audio 1> plays once as the complete soundtrack.\n")
        caps = json.loads(json.dumps(CAPS))
        caps["audio_input"] = "supported"
        self.cfg.update({
            "mode": "dance",
            "workflows": [{"file": "workflow_first.api.json", "source": "task/workflow_source.api.json",
                           "remove_nodes": ["99"], "expect_output": "8"},
                          {"file": "workflow_cont.api.json", "expect_output": "8"}],
            "capabilities": caps,
            "scenes": {
                "from": "cuts_manifest",
                "derive": {"audio_file": "segments/audio/{basename:file}"},
                "defaults": {"lyrics_reviewed": True},
                "seed_sequence": {"start": 336, "step": 1},
                "when": [
                    {"field": "outfit", "equals": "coated",
                     "set": {"ref_files": ["reference/duo.png", "reference/duo.png"]}},
                    {"field": "outfit", "not_equals": "coated",       # whatever the post-change outfit is called
                     "set": {"ref_files": ["reference/duo.png", "reference/single.png"]}},
                    {"field": "id", "not_in": ["S01"],
                     "set": {"source_start": 1.5}},
                    {"field": "continue_from",
                     "set": {"video_workflow": "workflow_cont.api.json", "video_map": VIDEO_MAP,
                             "video_ref": "segments/{continue_from}.mp4"}},
                ],
            },
        })
        self.task.json("task/dance-composition.json", {
            "schema": "dance-composition/v1", "status": "draft",
            "segments": [{"id": "SEG01", "seconds": 1.0,
                          "motions": [{"id": "M01", "range": [0.0, 1.0], "role": "main",
                                       "custom": {"name": "qa", "reason": "synthetic QA fixture"}}]}]})
        self.configure()
        code, out = self.task.build()
        self.assertEqual(code, 0, out)
        proj = self.task.project()
        s1, s2, s3, s4 = proj["scenes"]
        self.assertEqual(proj["features"]["music_sync"], True)
        self.assertEqual(s1["ref_files"], ["reference/duo.png", "reference/duo.png"])
        self.assertEqual(s3["ref_files"], ["reference/duo.png", "reference/single.png"])
        self.assertEqual(s4["ref_files"], ["reference/duo.png", "reference/single.png"])
        self.assertNotIn("source_start", s1)
        self.assertTrue(all(s["source_start"] == 1.5 for s in (s2, s3, s4)))
        self.assertEqual([s["seed"] for s in proj["scenes"]], [336, 337, 338, 339])
        self.assertEqual(s2["audio_file"], "segments/audio/s02.mp3")
        self.assertTrue(all(s["lyrics_reviewed"] for s in proj["scenes"]))
        self.assertEqual(s2["video_ref"], "segments/S01.mp4")
        self.assertEqual(s4["video_ref"], "segments/S03.mp4")
        self.assertEqual(s2["video_workflow"], "workflow_cont.api.json")
        self.assertNotIn("video_ref", s1)
        self.assertNotIn("shots", s1, "shots is a drama-only key")
        for s in proj["scenes"]:
            self.assertNotIn("outfit", s, "source-only fields must not leak into the scene")

    def test_cuts_manifest_wrapped_form_with_id_format(self):
        self.task.json("task/cuts_manifest.json", {"meta": {"bpm": 96}, "segments": [
            {"index": 1, "start": 0.0, "end": 10.0, "audio_file": "music/seg01.mp3"},
            {"index": 2, "start": 10.0, "end": 19.5, "audio_file": "music/seg02.mp3"},
        ]})
        self.task.prompts(["a", "b"])
        self.cfg["mode"] = "dance"
        self.cfg["scenes"] = {"from": "cuts_manifest", "id_format": "seg{:02d}",
                              "defaults": {"ref_files": ["reference/pic.png"]}}
        self.task.json("task/dance-composition.json", {
            "schema": "dance-composition/v1", "status": "draft",
            "segments": [{"id": "SEG01", "seconds": 1.0,
                          "motions": [{"id": "M01", "range": [0.0, 1.0], "role": "main",
                                       "custom": {"name": "qa", "reason": "synthetic QA fixture"}}]}]})
        self.configure()
        code, out = self.task.build()
        self.assertEqual(code, 0, out)
        proj = self.task.project()
        self.assertEqual([s["id"] for s in proj["scenes"]], ["seg01", "seg02"])
        self.assertEqual([s["seconds"] for s in proj["scenes"]], [10.0, 9.5])
        self.assertEqual(proj["scenes"][0]["file"], "segments/seg01.mp4")

    def test_explicit_list_carries_runner_fields(self):
        self.task.write("reference_motion.mp4", "vid")
        self.task.write("reference/left.png", "x")
        self.task.write("reference/right.png", "x")
        self.task.prompts(["S01", "S02"])
        self.cfg.update({
            "mode": "motion_transfer",
            "source_video": "reference_motion.mp4",
            "extra_project_keys": {"identity_mapping": {"never_swap": True}},
            "scenes": {"from": "list", "defaults": {}, "list": [
                {"id": "S01", "seconds": 14.5, "source_start": 0.0, "source_range": "00:00.000-00:14.500",
                 "ref_files": ["reference/left.png", "reference/right.png"], "video_ref": "reference_motion.mp4"},
                {"id": "S02", "seconds": 6.82, "source_start": 14.5, "source_range": "00:14.500-00:21.320",
                 "ref_files": ["reference/left.png", "reference/right.png"], "video_ref": "reference_motion.mp4"},
            ]},
        })
        self.configure()
        code, out = self.task.build()
        self.assertEqual(code, 0, out)
        proj = self.task.project()
        self.assertEqual(proj["source_video"], "reference_motion.mp4")
        self.assertEqual(proj["identity_mapping"], {"never_swap": True})
        self.assertEqual(proj["scenes"][1]["source_start"], 14.5)
        self.assertEqual(proj["scenes"][0]["source_range"], "00:00.000-00:14.500")
        self.assertEqual(proj["scenes"][0]["video_ref"], "reference_motion.mp4")

    def test_extra_key_colliding_with_generated_key_fails(self):
        self.cfg["extra_project_keys"] = {"mode": "dance"}
        self.assertFails("已由模板生成")

    # ------------------------------------------------------------ preview variants

    def test_variant_contains_only_the_requested_segments(self):
        self.cfg["variants"] = [{"name": "s01_preview", "only": ["S01"]}]
        self.configure()
        code, out = self.task.build()
        self.assertEqual(code, 0, out)
        variant = self.task.project("project_s01_preview.json")
        self.assertEqual([s["id"] for s in variant["scenes"]], ["S01"])
        self.assertEqual(variant["mode"], "drama")

    def test_variant_with_unknown_segment_fails(self):
        self.cfg["variants"] = [{"name": "bad", "only": ["S99"]}]
        self.assertFails("S99")

    def test_variant_video_ref_outside_variant_fails(self):
        self.cfg["variants"] = [{"name": "s02", "only": ["S02"]}]
        self.cfg["scenes"]["overrides"] = {"S02": {"video_ref": "segments/S01.mp4"}}
        self.assertFails("变体之外")


# ---------------------------------------------------------------- engine=tela

TELA_DIR = REPO / "templates" / "tela"
EXAMPLES = REPO / "examples"
COATED = "reference/璃月夜色中的双姝 cosplay.png"


def example(name: str) -> dict:
    """包内示例配置的深拷贝（examples/build-config.*.example.json）。"""
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def validate_prompts(doc: dict) -> list[str]:
    """tools/validate_prompts.py 对一份 project.json 文档的判定结果。"""
    spec = importlib.util.spec_from_file_location("validate_prompts", REPO / "tools" / "validate_prompts.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with tempfile.TemporaryDirectory(prefix="h3vp_") as d:
        p = Path(d) / "project.json"
        p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        return mod.validate(p)


class TelaBuildTests(unittest.TestCase):
    """engine=tela：包内 Tela 模板经 skillpack:// 引用、构建期校验、与 ComfyUI 的互斥，
    以及三份 Tela 示例配置都能真的构建出来。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3build_tela_")
        self.addCleanup(tmp.cleanup)
        self.task = Task(Path(tmp.name) / "task_tela")
        plan = json.loads(EXAMPLE_PLAN.read_text(encoding="utf-8"))
        self.task.json("task/drama/drama-plan.json", plan)
        ids = [jb["job_id"] for sc in plan["scenes"] for jb in sc["jobs"]]
        self.task.prompts(ids)
        self.task.write("reference/picture_1.jpg", "not a real image, only existence matters")
        self.cfg = example("build-config.tela-drama.example.json")
        self.ids = ids
        # Build gate 2 probes real weights for engine=tela; simulate a ready host.
        self.fake_exe = fake_tela_cli(self.task.root.parent / "bin")
        self.models = self.task.root.parent / "models"
        for rel in ("diffusion_models/" + CHECKPOINT, "loras/" + LORA,
                    "text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
                    "vae/minimax_h3_video_vae_int8_convrot.safetensors",
                    "vae/minimax_h3_audio_vae_fp32.safetensors"):
            p = self.models / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"weights")
        self.build_env = runner_env(**fake_cli_env(
            self.task.root.parent / "calls.jsonl", MEDIA_MP4, MEDIA_PNG,
            FAKE_TELA_MODELS=str(self.models), TELA_BIN=str(self.fake_exe)))

    def build(self, *extra) -> tuple[int, str]:
        self.task.json("task/build-config.json", self.cfg)
        return self.task.build(*extra, env_extra=self.build_env)

    def assertFails(self, *needles: str) -> str:
        code, out = self.build()
        self.assertEqual(code, 1, out)
        self.assertIn("BUILD FAILED", out)
        for n in needles:
            self.assertIn(n, out)
        self.assertFalse((self.task.root / "project.json").exists())
        return out

    def policy(self) -> dict:
        return json.loads((self.task.root / "execution-policy.json").read_text(encoding="utf-8"))

    # ------------------------------------------------------------ 三份示例

    def test_engine_policy_defaults_to_tela_for_tela_projects(self):
        code, out = self.build()
        self.assertEqual(code, 0, out)
        proj = self.task.project()
        self.assertEqual(proj["engine_policy"], {"preference": "tela", "fallback": "comfyui",
                                                 "allow_automatic_fallback": True,
                                                 "allow_hybrid_pipeline": False,
                                                 "preserve_legacy_engine": True})
        spec = json.loads((self.task.root / "video-job-spec.json").read_text(encoding="utf-8"))
        self.assertEqual(spec["engine"]["preference"], "tela")
        self.assertEqual(spec["engines"]["tela"]["config"], "project.json")   # 原生 Tela 工程指自己
        self.assertIn("nvfp4", spec["engines"]["tela"]["checkpoint"])

    def test_drama_example_builds_from_the_pack_template(self):
        code, out = self.build()
        self.assertEqual(code, 0, out)
        self.assertIn("BUILD OK", out)
        self.assertIn("PROMPT VALIDATION OK", out)
        self.assertIn("drama director plan valid", out)
        proj = self.task.project()
        self.assertEqual((proj["engine"], proj["mode"]), ("tela", "drama"))
        self.assertEqual(proj["tela_server"], "http://127.0.0.1:8791")
        self.assertEqual([s["id"] for s in proj["scenes"]], self.ids)
        tpl = json.loads((TELA_DIR / "tela-video-ref2va.json").read_text(encoding="utf-8"))
        for name in ("workflow_first.api.json", "workflow.api.json"):
            self.assertEqual(json.loads((self.task.root / name).read_text(encoding="utf-8")), tpl)
        policy = self.policy()
        self.assertEqual((policy["tela_base_url"], policy["tela_transport"]),
                         ("http://127.0.0.1:8791", "server"))
        self.assertEqual(policy["tela_bin"], "")            # 本机路径由探针探测后填写，示例不预置
        self.assertNotIn("comfy_input_dir", policy)
        for needle in ("Administrator", "C:/", "C:\\\\", "D:/", "D:\\\\", "StudioProjects"):
            self.assertNotIn(needle, json.dumps(self.cfg, ensure_ascii=False))

    def test_project_records_checkpoint_and_quant(self):
        """checkpoint 与 quant 都要落进 project.json，server 与 Runner 才能同源。"""
        code, out = self.build()
        self.assertEqual(code, 0, out)
        proj = self.task.project()
        self.assertEqual(proj["tela_checkpoint"], CHECKPOINT)
        self.assertEqual(proj["tela_quant"], "dit=nvfp4a8,vae-video-dec=int8")

    def test_same_checkpoint_with_two_quants_fails_build(self):
        """同一工程两个 quant 必须构建失败：只比 checkpoint 会让服务端与请求分叉。"""
        w = dict(self.cfg["workflows"][0])
        w["file"] = "workflow_second.api.json"
        w["aliases"] = []
        w["set_inputs"] = {"1": {"quant": "dit=int8,vae-video-dec=int8"}}
        self.cfg["workflows"].append(w)
        out = self.assertFails("量化")
        self.assertIn("成对统一", out)

    def test_build_gate_prefers_this_build_policy_over_stale_one(self):
        """门禁必须用本次 build 写入的 policy，而不是磁盘上旧的 execution-policy.json。"""
        stale = self.task.root / "stale_models"
        stale.mkdir()
        (self.task.root / "execution-policy.json").write_text(
            json.dumps({"base_url": "http://127.0.0.1:8791", "tela_models": str(stale)}),
            encoding="utf-8")
        self.cfg["execution_policy"] = {"tela_models": str(self.models)}
        code, out = self.build()
        self.assertEqual(code, 0, out)
        self.assertIn("BUILD OK", out)

    def test_motion_transfer_example_keeps_two_template_variants(self):
        cfg = self.cfg = example("build-config.tela-motion-transfer.example.json")
        for name in ("char_left.png", "char_right.png", "motion_S01.mp4", "motion_S02.mp4"):
            self.task.write("reference/" + name, "x")
        for n in (1, 2):
            self.task.write(f"prompts/seg{n:02d}.md",
                            "# S%02d\n## 中文设计稿\n- 说明\n\n## H3 BODY (English only)\n"
                            "SEG%02d: the dancers from <Picture 1> and <Picture 2> follow <Video 1>.\n"
                            % (n, n))
        code, out = self.build()
        self.assertEqual(code, 0, out)
        proj = self.task.project()
        self.assertEqual(proj["engine"], "tela")
        self.assertEqual([s["video_ref"] for s in proj["scenes"]],
                         ["reference/motion_S01.mp4", "reference/motion_S02.mp4"])
        self.assertTrue(all(s["video_workflow"] == "workflow_guide.api.json" for s in proj["scenes"]))
        guide = json.loads((self.task.root / "workflow_guide.api.json").read_text(encoding="utf-8"))
        base = json.loads((self.task.root / "workflow.api.json").read_text(encoding="utf-8"))
        self.assertEqual(guide["1"]["inputs"]["audio"], "forced")     # set_inputs 只改了这一份
        self.assertEqual(base["1"]["inputs"]["audio"], "generate")
        self.assertEqual(guide["1"]["inputs"]["checkpoint"], base["1"]["inputs"]["checkpoint"])

    def test_video1_tag_is_only_allowed_for_a_tela_guide_segment(self):
        cfg = self.cfg = example("build-config.tela-motion-transfer.example.json")
        for name in ("char_left.png", "char_right.png", "motion_S01.mp4", "motion_S02.mp4"):
            self.task.write("reference/" + name, "x")
        for n in (1, 2):
            self.task.write(f"prompts/seg{n:02d}.md",
                            "# S%02d\n## 中文设计稿\n\n## H3 BODY (English only)\nfollow <Video 1>.\n" % (n,))
        code, out = self.build()
        self.assertEqual(code, 0, out)                    # Tela：<Video 1> 是真实的引导视频
        proj = self.task.project()
        proj.pop("engine")
        errs = validate_prompts(proj)                     # ComfyUI：同一段文案仍是模板残留
        self.assertTrue(any("VIDEO1-LEAK" in e for e in errs), errs)
        proj["engine"] = "tela"
        proj["scenes"][0]["video_map"] = dict(proj["video_map"], video_input={
            "node": "1", "field": "chain_last_frame", "source": "source_video"})
        errs = validate_prompts(proj)                     # Tela 续接段不是引导段：<Video 1> 照样拦
        self.assertTrue(any("VIDEO1-LEAK" in e for e in errs), errs)

    def test_multi_guide_videos_use_the_ref_video_family(self):
        """段级 video_refs → 模板的 ref_video_0..N 槽族（不是单槽 ref_video_0，也不是续接末帧）。"""
        spec = importlib.util.spec_from_file_location("h3build_vm", TEMPLATE)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["h3build_vm"] = mod
        spec.loader.exec_module(mod)
        proj = {"scenes": [{"id": "S01", "video_refs": ["reference/a.mp4", "reference/b.mp4"]}]}
        vi = mod.tela_video_map_for(proj)["video_input"]
        self.assertEqual(vi["placeholder_field"], "ref_video_{i}")
        self.assertEqual(vi["source"], "video_refs")
        self.assertEqual(vi["node"], "1")

    def test_dance_example_builds_with_last_frame_continuation(self):
        cfg = self.cfg = example("build-config.tela-dance.example.json")
        cuts = [{"id": f"S0{n}", "seconds": 9.0 + n, "file": f"task/s0{n}.mp3", "outfit": "coated"}
                for n in (1, 2, 3, 4)]
        self.task.json("task/cuts_manifest.json", cuts)
        self.task.write(COATED, "x")
        for c in cuts:                                    # 音频切片：源件给 copy，落位件给构建期预检
            self.task.write(c["file"], "ID3")
            self.task.write(f"segments/audio/{c['id'].lower()}.mp3", "ID3")
        for n in (1, 2, 3, 4):
            entry = ("VISUAL RE-ANCHOR: entry state carried over from the previous segment's final frame.\n"
                     if n in (2, 3) else "")
            extra_pic = "<Picture 4>" if n in (2, 3) else ""     # 续接段：<Picture 4> 是上一段末帧
            self.task.write(f"prompts/seg{n:02d}.md",
                            "# S0%d\n## 中文设计稿\n- 说明\n\n## H3 BODY (English only)\n"
                            "Night stage. <Picture 1> <Picture 2> <Picture 3> %s\n%s"
                            "<Audio 1> plays once as the complete soundtrack.\n" % (n, extra_pic, entry))
        self.task.json("task/dance-composition.json", {
            "schema": "dance-composition/v1", "status": "draft",
            "segments": [{"id": "SEG01", "seconds": 1.0,
                          "motions": [{"id": "M01", "range": [0.0, 1.0], "role": "main",
                                       "custom": {"name": "qa", "reason": "synthetic QA fixture"}}]}]})
        cfg["variants"] = [{"name": "s04_preview", "only": ["S04"]}]
        code, out = self.build()
        self.assertEqual(code, 0, out)
        proj = self.task.project()
        s1, s2, s3, s4 = proj["scenes"]
        self.assertEqual([s["seed"] for s in proj["scenes"]], [336, 337, 338, 339])
        self.assertEqual(s2["video_ref"], "segments/S01.mp4")
        self.assertEqual(s2["video_map"]["video_input"], {"node": "1", "field": "chain_last_frame",
                                                          "source": "source_video"})
        self.assertNotIn("video_ref", s1)
        self.assertNotIn("video_ref", s4)
        self.assertEqual(s2["audio_file"], "segments/audio/s02.mp3")
        self.assertEqual((proj["output"]["align"], proj["output"]["megapixels"]), (32, 0.8))
        self.assertTrue((self.task.root / "segments" / "audio" / "s01.mp3").is_file(), "copy 已落位")
        variant = self.task.project("project_s04_preview.json")
        self.assertEqual([s["id"] for s in variant["scenes"]], ["S04"])

    # ------------------------------------------------------------ 构建期拦截

    def test_missing_tela_model_blocks_build(self):
        """Gate 2: a task must never be written as runnable without its weights."""
        self.task.json("task/build-config.json", self.cfg)
        empty_models = self.task.root.parent / "empty_models"
        empty_models.mkdir(parents=True, exist_ok=True)
        env = runner_env(**fake_cli_env(
            self.task.root.parent / "empty_calls.jsonl", MEDIA_MP4, MEDIA_PNG,
            FAKE_TELA_MODELS=str(empty_models), TELA_BIN=str(self.fake_exe)))
        code, out = self.task.build(env_extra=env)
        self.assertEqual(code, 1, out)
        self.assertIn("BUILD FAILED", out)
        self.assertIn("tela_env.py check", out)
        self.assertIn("缺失", out)
        self.assertFalse((self.task.root / "project.json").exists())

    def test_engine_tela_rejects_a_comfyui_workflow(self):
        self.cfg["workflows"][0].update(source="task/workflow_source.api.json", expect_output="8")
        self.task.json("task/workflow_source.api.json", SOURCE_GRAPH)
        self.assertFails("不是 Tela 模板", "ComfyUI 工作流不能用于 Tela")

    def test_tela_template_needs_engine_tela(self):
        del self.cfg["engine"]
        self.assertFails("是 Tela 模板，但 engine=comfyui", "engine=tela")

    def test_unknown_engine_fails(self):
        self.cfg["engine"] = "nvdia"
        self.assertFails("engine 只能是 comfyui 或 tela")

    def test_size_alignment_must_be_32(self):
        self.cfg["output"]["align"] = 16
        self.assertFails("output.align 必须是 32 的倍数", "实际 16")

    def test_pictures_over_the_template_slot_count_fail(self):
        refs = [f"reference/p{i}.png" for i in range(9)]
        for r in refs:
            self.task.write(r, "x")
        self.cfg["scenes"]["defaults"]["ref_files"] = refs
        self.assertFails("超过 Tela 模板的 8 个参考图槽", "静默丢弃")

    def test_skillpack_url_must_point_to_a_pack_file(self):
        self.cfg["workflows"][0]["source"] = "skillpack://templates/tela/nope.json"
        self.assertFails("nope.json", "不存在")

    def test_set_inputs_on_unknown_node_fails(self):
        self.cfg["workflows"][0]["set_inputs"] = {"9": {"audio": "none"}}
        self.assertFails("节点 9 不存在")

    def test_map_field_must_exist_on_the_tela_node(self):
        self.cfg["video_map"]["seconds"]["field"] = "length"
        self.assertFails("没有输入字段")

    def test_continuation_picture_counts_only_on_tela(self):
        self.task.json("task/cuts_manifest.json", [
            {"id": "S01", "seconds": 9.0, "file": "task/s01.mp3", "outfit": "coated"},
            {"id": "S02", "seconds": 9.0, "file": "task/s02.mp3", "outfit": "coated"}])
        self.task.write(COATED, "x")
        for n in (1, 2):
            self.task.write(f"task/s0{n}.mp3", "ID3")
            self.task.write(f"segments/audio/s0{n}.mp3", "ID3")
            self.task.write(f"prompts/seg{n:02d}.md",
                            "# S0%d\n## 中文设计稿\n\n## H3 BODY (English only)\n"
                            "Night stage. <Picture 1> <Picture 2> <Picture 3>%s\n%s"
                            "<Audio 1> plays once as the complete soundtrack.\n"
                            % (n, " <Picture 4>" if n == 2 else "",
                               "VISUAL RE-ANCHOR: entry state.\n" if n == 2 else ""))
        self.task.json("task/dance-composition.json", {
            "schema": "dance-composition/v1", "status": "draft",
            "segments": [{"id": "SEG01", "seconds": 1.0,
                          "motions": [{"id": "M01", "range": [0.0, 1.0], "role": "main",
                                       "custom": {"name": "qa", "reason": "synthetic QA fixture"}}]}]})
        cfg = example("build-config.tela-dance.example.json")
        cfg["variants"] = []
        cfg["scenes"]["when"] = [
            {"field": "outfit", "equals": "coated", "set": {"ref_files": [COATED, COATED, COATED]}},
            {"id_in": ["S02"], "set": {"video_map": {
                "prompt": {"node": "1", "field": "prompt", "source": "prompt"},
                "seed": {"node": "1", "field": "seed", "source": "seed"},
                "seconds": {"node": "1", "field": "frames", "source": "seconds",
                            "transform": "seconds_to_frames_17k5"},
                "width": {"node": "1", "field": "width"}, "height": {"node": "1", "field": "height"},
                "image_input": {"node": "1", "field": "ref_image_{i}", "placeholder_field": "ref_image_{i}"},
                "audio_input": {"node": "1", "field": "ref_audio_0", "source": "audio"},
                "video_output": {"node": "1"},
                "video_input": {"node": "1", "field": "chain_last_frame", "source": "source_video"}},
                "video_ref": "segments/S01.mp4"}}]
        self.cfg = cfg
        code, out = self.build()
        self.assertEqual(code, 0, out)                    # Tela 续接段的 <Picture 4> 是上一段末帧
        proj = self.task.project()
        proj["engine"] = "comfyui"                        # 同样的段在 ComfyUI 上只有 3 张参考图
        errs = validate_prompts(proj)
        self.assertTrue(any("<Picture 4> referenced but ref_files has 3 slot(s)" in e for e in errs), errs)

    # ------------------------------------------------------------ 策略与落盘

    def test_policy_merges_local_transport_settings(self):
        self.cfg["execution_policy"].update({"tela_transport": "cli", "tela_bin": "/opt/tela/tela"})
        code, out = self.build()
        self.assertEqual(code, 0, out)
        policy = self.policy()
        self.assertEqual(policy["tela_transport"], "cli")
        self.assertEqual(policy["tela_bin"], "/opt/tela/tela")
        self.assertEqual(policy["tela_base_url"], "http://127.0.0.1:8791")
        self.assertEqual(policy["base_url"], "")          # Tela 不占 ComfyUI 的 base_url
        self.assertFalse(policy["interactive_fallback"])

    def test_dry_run_with_skillpack_source_writes_nothing(self):
        code, out = self.build("--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn("DRY-RUN OK", out)
        self.assertFalse((self.task.root / "workflow_first.api.json").exists())
        self.assertFalse((self.task.root / "execution-policy.json").exists())

    def test_scaffold_verifier_accepts_a_tela_task_without_comfy_model_paths(self):
        code, out = self.build()
        self.assertEqual(code, 0, out)
        (self.task.root / "segments").mkdir()                   # 骨架要求的固定目录（运行时才有内容）
        for name, src in (("run_all.py", "runner"), ("start_gen.ps1", "templates"), ("一键启动.bat", "templates")):
            shutil.copy2(REPO / src / name, self.task.root / name)
        self.task.write("reference-map.json", "{}")
        verifier = [sys.executable, "-X", "utf8", "-B", str(REPO / "tools" / "verify_task_scaffold.py")]
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        r = subprocess.run([*verifier, str(self.task.root)], capture_output=True, text=True,
                           encoding="utf-8", env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)    # Tela 任务不需要 extra_model_paths.yaml
        self.assertNotIn("extra_model_paths", r.stdout + r.stderr)
        (self.task.root / "project.json").write_text(json.dumps({
            **self.task.project(), "engine": "comfyui"}), encoding="utf-8")
        r = subprocess.run([*verifier, str(self.task.root)], capture_output=True, text=True,
                           encoding="utf-8", env=env)
        self.assertEqual(r.returncode, 1)
        self.assertIn("extra_model_paths.yaml", r.stdout + r.stderr)   # ComfyUI 任务照旧要求


if __name__ == "__main__":
    unittest.main()
