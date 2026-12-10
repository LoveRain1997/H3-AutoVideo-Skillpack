"""engine-views/v1：工程级引擎视图的登记、校验与切换。

钉住以下边界：
  1. 初次检查能识别已有 ComfyUI 视图，并把当前引擎登记为 comfyui；
  2. 已有 Tela 视图可直接切换，不重新构建、不改 project.json 的 engine；
  3. 创作源变化后视图变 stale，validate 与 switch 都拒绝旧视图；
  4. 原生 Tela 工程没有 ComfyUI 视图时，不伪造节点图，直接报缺失；
  5. engine-views.json 只记录视图，不改写 project*.json 的创作字段。
"""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"


def load(name: str):
    path = TOOLS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_h3_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ev = load("engine_views")

CF_GRAPH = {
    "1": {"class_type": "UNETLoader",
          "inputs": {"unet_name": "h3.safetensors", "weight_dtype": "default"}},
    "2": {"class_type": "KSampler",
          "inputs": {"sampler_name": "euler", "steps": 20, "cfg": 1.0}},
}
TELA_GRAPH = {
    "1": {"class_type": "TelaVideo",
          "inputs": {"checkpoint": "ref2va.safetensors",
                     "quant": "dit=int8,vae-video-dec=int8",
                     "prompt": "", "seed": 1}},
}


def make_cf_project(root: Path, *, engine: str = "comfyui") -> Path:
    (root / "task").mkdir(parents=True, exist_ok=True)
    (root / "prompts").mkdir(parents=True, exist_ok=True)
    (root / "workflow.api.json").write_text(
        json.dumps(CF_GRAPH, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "project.json").write_text(json.dumps({
        "engine": engine,
        "mode": "dance",
        "video_workflow": "workflow.api.json",
        "scenes": [{"id": "S01"}],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "task" / "build-config.json").write_text(json.dumps({
        "schema": "build-config/v1", "mode": "dance",
        "video_workflow": "workflow.api.json",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "prompts" / "seg01.md").write_text("shot one\n", encoding="utf-8")
    return root


def add_tela_view(root: Path) -> None:
    (root / "tela").mkdir(parents=True, exist_ok=True)
    (root / "tela" / "workflow_tela_ref2va.api.json").write_text(
        json.dumps(TELA_GRAPH, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "project.tela.json").write_text(json.dumps({
        "engine": "tela",
        "video_workflow": "tela/workflow_tela_ref2va.api.json",
        "tela_checkpoint": "ref2va.safetensors",
        "tela_quant": "dit=int8,vae-video-dec=int8",
        "scenes": [{"id": "S01"}],
    }, ensure_ascii=False, indent=2), encoding="utf-8")


class EngineViewsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_initial_comfy_view_is_ready_and_index_written(self):
        make_cf_project(self.root)
        index = ev.refresh(self.root)
        self.assertEqual(index["active_engine"], "comfyui")
        self.assertEqual(index["views"]["comfyui"]["status"], "ready")
        self.assertEqual(index["views"]["tela"]["status"], "missing")
        saved = json.loads((self.root / "engine-views.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["schema_version"], "engine-views/v1")
        self.assertEqual(saved["views"]["comfyui"]["config"], "project.json")

    def test_switch_to_existing_tela_keeps_project_json_engine(self):
        make_cf_project(self.root)
        ev.refresh(self.root)
        add_tela_view(self.root)
        report = ev.switch(self.root, "tela", REPO)
        self.assertTrue(report["ok"])
        self.assertEqual(report["active_engine"], "tela")
        index = ev.load_index(self.root)
        self.assertEqual(index["active_engine"], "tela")
        project = json.loads((self.root / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(project["engine"], "comfyui")
        # 再切回 ComfyUI，原有视图不需要重建
        record = ev.switch(self.root, "comfyui", REPO)
        self.assertEqual(record["active_engine"], "comfyui")

    def test_source_change_marks_stale_and_blocks_switch(self):
        make_cf_project(self.root)
        ev.refresh(self.root)
        add_tela_view(self.root)
        ev.refresh(self.root)
        (self.root / "prompts" / "seg01.md").write_text("shot one changed\n",
                                                        encoding="utf-8")
        report = ev.validate(self.root, "comfyui")
        self.assertFalse(report["ok"])
        self.assertIn("ENGINE_VIEW_STALE",
                      [i["code"] for i in report["issues"]])
        # ComfyUI 没有可自动重建的模板，切换必须拒绝并保留原引擎。
        with self.assertRaises(ev.EngineViewError):
            ev.switch(self.root, "comfyui", REPO)
        self.assertEqual(ev.load_index(self.root)["active_engine"], "comfyui")

    def test_native_tela_project_does_not_fake_comfy_graph(self):
        (self.root / "project.json").write_text(json.dumps({
            "engine": "tela", "video_workflow": "tela/wf.json", "scenes": [],
        }), encoding="utf-8")
        (self.root / "tela").mkdir()
        (self.root / "tela" / "wf.json").write_text(
            json.dumps(TELA_GRAPH), encoding="utf-8")
        with self.assertRaises(ev.EngineViewError) as ctx:
            ev.derive(self.root, "comfyui", REPO)
        self.assertIn("ComfyUI 视图", str(ctx.exception))

    def test_switch_back_to_comfyui_when_legacy_project_has_no_engine(self):
        """旧工程 project.json 没有 engine 字段时，不能只能切走、切不回来。"""
        make_cf_project(self.root, engine="")
        ev.refresh(self.root)
        add_tela_view(self.root)
        self.assertEqual(ev.switch(self.root, "tela", REPO)["active_engine"], "tela")
        record = ev.switch(self.root, "comfyui", REPO)
        self.assertTrue(record["ok"])
        self.assertEqual(record["active_engine"], "comfyui")
        self.assertIn("ENGINE_DECLARED_EMPTY",
                      [w["code"] for w in record["warnings"]])

    def test_engine_switch_rejects_config_engine_mismatch(self):
        make_cf_project(self.root)
        (self.root / "project.tela.json").write_text(json.dumps({
            "engine": "comfyui",  # 故意写错
            "video_workflow": "workflow.api.json",
            "tela_checkpoint": "x.safetensors",
            "tela_quant": "dit=int8",
            "scenes": [],
        }), encoding="utf-8")
        ev.refresh(self.root)
        report = ev.validate(self.root, "tela")
        self.assertFalse(report["ok"])
        self.assertIn("ENGINE_MISMATCH", [i["code"] for i in report["issues"]])


if __name__ == "__main__":
    unittest.main()
