"""Tela 视频四模式分流：按 generation_strategy.mode 选模板，未知模式不回落。"""
from __future__ import annotations

import json
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "make_tela_view.py"
CKPT = "minimax-h3-ref2va-nvfp4.safetensors"
QUANT = "dit=nvfp4a8,vae-video-dec=int8"


def kf(*slots) -> dict:
    names = {"first": "first", "last": "last"}
    return {"keyframes": {names[s]: {"source": "asset", "owner": "drama-director"}
                          for s in slots}}


def gs(mode: str, *slots) -> dict:
    out = {"mode": mode}
    out.update(kf(*slots))
    return out


def base_project(scenes=None, **extra) -> dict:
    proj = {
        "mode": "drama",
        "image_workflow": "",
        "video_workflow": "workflow_first.api.json",
        "image_map": {},
        "video_map": {"prompt": {"node": "7", "field": "text"},
                      "seed": {"node": "3", "field": "seed"},
                      "seconds": {"node": "5", "field": "frames"},
                      "video_output": {"node": "9"}},
        "defaults": {"fps": 24},
        "output": {"profile": "portrait", "aspect_ratio": "9:16", "megapixels": 0.4,
                   "fps": 24, "align": 32},
        "features": {},
        "capabilities": {},
        "user_options": {},
        "assets": [],
        "scenes": scenes if scenes is not None else [
            {"id": "S01", "prompt": "PLACEHOLDER_ONE", "seconds": 5, "shots": 1,
             "file": "workflow_first.api.json"},
        ],
        "merged_file": "output/merged.mp4",
        "runtime": {},
    }
    proj.update(extra)
    return proj


class TelaVideoModeRoutingTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.task = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def run_view(self, project: dict):
        (self.task / "project.json").write_text(
            json.dumps(project, ensure_ascii=False), encoding="utf-8")
        (self.task / "execution-policy.json").write_text(
            json.dumps({"base_url": "http://127.0.0.1:8188"}, ensure_ascii=False),
            encoding="utf-8")
        env = {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PATH": ""}
        r = subprocess.run([sys.executable, "-X", "utf8", str(TOOL), str(self.task),
                            "--checkpoint", CKPT, "--quant", QUANT, "--force"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env, cwd=str(REPO))
        tela = None
        p = self.task / "project.tela.json"
        if p.is_file():
            tela = json.loads(p.read_text(encoding="utf-8"))
        return r, tela

    def test_native_tela_modes_materialize_per_job_templates(self):
        """原生 engine=tela 也要按 Job 切模板，不是只读顶层 Ref2VA。"""
        spec = importlib.util.spec_from_file_location(
            "h3build_native", REPO / "templates" / "build.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["h3build_native"] = mod
        spec.loader.exec_module(mod)
        top = json.loads((REPO / "templates" / "tela" / "tela-video-ref2va.json")
                         .read_text(encoding="utf-8"))
        top["1"]["inputs"]["checkpoint"] = CKPT
        top["1"]["inputs"]["quant"] = QUANT
        project = {
            "engine": "tela",
            "video_workflow": "workflow_first.api.json",
            "video_map": {},
            "scenes": [
                {"id": "S01", "generation_strategy": {"mode": "ref2va"}},
                {"id": "S02", "first_frame": "a.png", "last_frame": "b.png",
                 "generation_strategy": {"mode": "fl2va", "keyframes": {
                     "first": {"source": "a.png", "owner": "S02"},
                     "last": {"source": "b.png", "owner": "S02"}}}},
            ],
        }
        graphs = {"workflow_first.api.json": top}
        cfg = {"workflows": [{"file": "workflow_first.api.json",
                              "set_inputs": {"1": {"checkpoint": CKPT, "quant": QUANT}}}]}
        writes = {}
        notes = mod.stage_tela_native_modes(
            project, self.task, cfg, graphs, writes, REPO)
        self.assertIn("原生 Tela 多模式", " ".join(notes))
        self.assertEqual(project["scenes"][0]["video_workflow"],
                         "tela/workflow_tela_ref2va.api.json")
        self.assertEqual(project["scenes"][1]["video_workflow"],
                         "tela/workflow_tela_fl2va.api.json")
        self.assertEqual(project["scenes"][1]["video_map"]["first_frame"]["field"],
                         "first_frame")
        self.assertIn(self.task / "tela" / "workflow_tela_fl2va.api.json", writes)
        tpl = graphs["tela/workflow_tela_fl2va.api.json"]["1"]["inputs"]
        self.assertIn("lora", tpl)
        self.assertEqual(tpl["checkpoint"], CKPT)

    def test_model_plan_mode_fills_missing_job_mode(self):
        """model-plan 选了 FL2VA，Job 没写 h3_mode 时不能回落 Ref2VA。"""
        spec = importlib.util.spec_from_file_location(
            "h3build_mp_align", REPO / "templates" / "build.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["h3build_mp_align"] = mod
        spec.loader.exec_module(mod)
        (self.task / "task").mkdir(parents=True, exist_ok=True)
        (self.task / "task" / "model-plan.json").write_text(json.dumps({
            "schema": "model-plan/v1",
            "engine": "tela",
            "project_default": {"profile_id": "h3-ref2va-int8", "reason": "default"},
            "jobs": {"S02": {"profile_id": "h3-fl2va-int8", "reason": "endpoints"}},
        }, ensure_ascii=False), encoding="utf-8")
        top = json.loads((REPO / "templates" / "tela" / "tela-video-ref2va.json")
                         .read_text(encoding="utf-8"))
        top["1"]["inputs"]["checkpoint"] = CKPT
        top["1"]["inputs"]["quant"] = QUANT
        project = {
            "engine": "tela",
            "video_workflow": "workflow_first.api.json",
            "video_map": {},
            "scenes": [
                {"id": "S01"},
                {"id": "S02", "first_frame": "a.png", "last_frame": "b.png",
                 "generation_strategy": {"keyframes": {
                     "first": {"source": "a.png", "owner": "S02"},
                     "last": {"source": "b.png", "owner": "S02"}}}},
            ],
        }
        graphs = {"workflow_first.api.json": top}
        cfg = {"workflows": [{"file": "workflow_first.api.json",
                              "set_inputs": {"1": {"checkpoint": CKPT, "quant": QUANT}}}]}
        writes = {}
        notes = mod.stage_tela_native_modes(
            project, self.task, cfg, graphs, writes, REPO)
        self.assertIn("按 model-plan 补", " ".join(notes))
        self.assertEqual(project["scenes"][0]["video_workflow"],
                         "tela/workflow_tela_ref2va.api.json")
        self.assertEqual(project["scenes"][1]["video_workflow"],
                         "tela/workflow_tela_fl2va.api.json")

    def test_model_plan_mode_conflict_fails_build(self):
        """Job 写 Ref2VA、model-plan 选 FL2VA：构建必须失败，不能各跑一套。"""
        spec = importlib.util.spec_from_file_location(
            "h3build_mp_conflict", REPO / "templates" / "build.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["h3build_mp_conflict"] = mod
        spec.loader.exec_module(mod)
        (self.task / "task").mkdir(parents=True, exist_ok=True)
        (self.task / "task" / "model-plan.json").write_text(json.dumps({
            "schema": "model-plan/v1",
            "engine": "tela",
            "project_default": {"profile_id": "h3-fl2va-int8", "reason": "endpoints"},
            "jobs": {},
        }, ensure_ascii=False), encoding="utf-8")
        top = json.loads((REPO / "templates" / "tela" / "tela-video-ref2va.json")
                         .read_text(encoding="utf-8"))
        top["1"]["inputs"]["checkpoint"] = CKPT
        top["1"]["inputs"]["quant"] = QUANT
        project = {
            "engine": "tela",
            "video_workflow": "workflow_first.api.json",
            "video_map": {},
            "scenes": [{"id": "S01",
                        "generation_strategy": {"mode": "ref2va"}}],
        }
        with self.assertRaises(mod.BuildError):
            mod.stage_tela_native_modes(
                project, self.task,
                {"workflows": [{"file": "workflow_first.api.json",
                                "set_inputs": {"1": {"checkpoint": CKPT, "quant": QUANT}}}]},
                {"workflow_first.api.json": top}, {}, REPO)

    def test_no_strategy_keeps_ref2va_only(self):
        """没有 generation_strategy 的旧工程行为不变：只出 ref2va 一份模板。"""
        r, tela = self.run_view(base_project())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(tela["video_workflow"], "tela/workflow_tela_ref2va.api.json")
        self.assertTrue((self.task / "tela" / "workflow_tela_ref2va.api.json").is_file())
        self.assertFalse((self.task / "tela" / "workflow_tela_fl2va.api.json").exists())
        self.assertIn("image_input", tela["video_map"])

    def test_project_level_fl2va_uses_frame_slots(self):
        """工程级 generation_strategy.mode=fl2va：出 fl2va 模板，map 换成帧槽。"""
        scenes = [{"id": "S01", "prompt": "A", "seconds": 5, "shots": 1,
                   "file": "workflow_first.api.json",
                   "generation_strategy": gs("fl2va", "first", "last"),
                   "first_frame": "a.png", "last_frame": "b.png"}]
        proj = base_project(scenes=scenes,
                            generation_strategy=gs("fl2va", "first", "last"))
        r, tela = self.run_view(proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(tela["video_workflow"], "tela/workflow_tela_fl2va.api.json")
        for name in ("first_frame", "last_frame"):
            self.assertIn(name, tela["video_map"])
        # fl2va 模板没有参考图槽，map 里不能再出现 image_input
        self.assertNotIn("image_input", tela["video_map"])

    def test_mixed_scenes_get_their_own_templates(self):
        """同一工程混用模式：每个 scene 指向自己那份模板，没有串用。"""
        scenes = [
            {"id": "S01", "prompt": "A", "seconds": 5, "shots": 1,
             "file": "workflow_first.api.json"},
            {"id": "S02", "prompt": "B", "seconds": 5, "shots": 1,
             "file": "workflow_first.api.json",
             "generation_strategy": gs("i2va", "first"), "first_frame": "a.png"},
            {"id": "S03", "prompt": "C", "seconds": 5, "shots": 1,
             "file": "workflow_first.api.json",
             "generation_strategy": gs("fl2va", "first", "last"),
             "first_frame": "a.png", "last_frame": "b.png"},
        ]
        r, tela = self.run_view(base_project(scenes=scenes))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        by_id = {s["id"]: s for s in tela["scenes"]}
        self.assertEqual(by_id["S02"]["video_workflow"], "tela/workflow_tela_i2va.api.json")
        self.assertEqual(by_id["S03"]["video_workflow"], "tela/workflow_tela_fl2va.api.json")
        self.assertIn("first_frame", by_id["S02"]["video_map"])
        self.assertNotIn("last_frame", by_id["S02"]["video_map"])
        for mode in ("ref2va", "i2va", "fl2va"):
            self.assertTrue((self.task / "tela" / f"workflow_tela_{mode}.api.json").is_file())

    def test_unknown_mode_fails_loudly(self):
        """未知模式必须报错，不能静默回落成 ref2va。"""
        proj = base_project(generation_strategy={"mode": "fl2v"})
        r, _ = self.run_view(proj)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("未知的生成模式", r.stdout + r.stderr)

    def test_business_mode_is_not_read_as_generation_mode(self):
        """scene.mode 是业务类型（dance），不能当成生成模式。"""
        scenes = [{"id": "S01", "prompt": "A", "seconds": 5, "shots": 1,
                   "mode": "dance", "file": "workflow_first.api.json"}]
        r, tela = self.run_view(base_project(scenes=scenes))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(tela["scenes"][0]["video_workflow"],
                         "tela/workflow_tela_ref2va.api.json")

    def test_fl2va_without_last_frame_is_rejected(self):
        """声明了 fl2va 却没给末帧路径：构建期报错，不带着空槽继续。"""
        scenes = [{"id": "S01", "prompt": "A", "seconds": 5, "shots": 1,
                   "file": "workflow_first.api.json",
                   "generation_strategy": gs("fl2va", "first", "last"),
                   "first_frame": "a.png"}]
        r, _ = self.run_view(base_project(scenes=scenes))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("last_frame", r.stdout + r.stderr)

    def test_i2va_with_last_frame_declaration_is_rejected(self):
        """i2va 只锁首帧，keyframes 里写末帧说明导演意图与模式不符。"""
        scenes = [{"id": "S01", "prompt": "A", "seconds": 5, "shots": 1,
                   "file": "workflow_first.api.json",
                   "generation_strategy": gs("i2va", "first", "last"),
                   "first_frame": "a.png", "last_frame": "b.png"}]
        r, _ = self.run_view(base_project(scenes=scenes))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("不使用", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
