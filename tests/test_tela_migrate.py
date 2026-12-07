# -*- coding: utf-8 -*-
"""tools/tela_migrate.py（工作流 → Tela 迁移级别 M0–M4）的行为。

只读工具：给定一份 ComfyUI api.json，判定 M0/M1/M2/M3/M4，不改任何文件。
运行：python -m pytest tests/test_tela_migrate.py -q
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "tela_migrate.py"


def node(cls, title=""):
    return {"class_type": cls, "inputs": {}, "_meta": {"title": title}}


def wf(*items):
    return {str(i): n for i, n in enumerate(items, 1)}


def run(workflow: dict, *extra):
    with tempfile.TemporaryDirectory(prefix="h3mig_") as d:
        p = Path(d) / "workflow.api.json"
        p.write_text(json.dumps(workflow), encoding="utf-8")
        r = subprocess.run([sys.executable, "-X", "utf8", "-B", str(TOOL), str(p), *extra],
                           capture_output=True, text=True, encoding="utf-8")
        return r.returncode, (r.stdout or "") + (r.stderr or "")


class TelaMigrateTests(unittest.TestCase):
    def level(self, workflow):
        code, out = run(workflow, "--json")
        self.assertEqual(code, 0, out)
        return json.loads(out)

    def test_single_h3_node_is_m1(self):
        res = self.level(wf(node("MiniMaxH3Ref2VASampler"), node("VAELoader"), node("CLIPTextEncode")))
        self.assertEqual(res["level"], "M1")
        self.assertTrue(res["tela_ready"])
        self.assertEqual(len(res["h3_nodes"]), 1)

    def test_two_h3_nodes_is_m2(self):
        res = self.level(wf(node("MiniMaxH3Sampler"), node("MiniMaxH3Sampler")))
        self.assertEqual(res["level"], "M2")
        self.assertTrue(res["tela_ready"])
        self.assertIn("拆成多段", " ".join(res["hints"]))

    def test_h3_plus_rife_is_m3(self):
        res = self.level(wf(node("MiniMaxH3Sampler"), node("RIFEInterp")))
        self.assertEqual(res["level"], "M3")
        self.assertEqual([n["role"] for n in res["prepost_nodes"]], ["插帧"])

    def test_h3_plus_openpose_is_m3(self):
        res = self.level(wf(node("MiniMaxH3Sampler"), node("OpenPosePreprocessor")))
        self.assertEqual(res["level"], "M3")

    def test_non_h3_pipeline_is_m4(self):
        res = self.level(wf(node("MOSSImageToVideo"), node("VAEDecode")))
        self.assertEqual(res["level"], "M4")
        self.assertFalse(res["tela_ready"])

    def test_mixed_models_is_m4(self):
        res = self.level(wf(node("MiniMaxH3Sampler"), node("KreaImageModel")))
        self.assertEqual(res["level"], "M4")
        self.assertIn("混用", " ".join(res["reasons"]))

    def test_bare_workflow_is_m4(self):
        res = self.level(wf(node("VAELoader")))
        self.assertEqual(res["level"], "M4")

    def test_ui_format_is_supported(self):
        """Neko 的工作流是 UI 格式（nodes 数组），不是 API 映射。"""
        ui = {"nodes": [{"id": 1, "type": "MiniMaxH3ReferenceToVideo",
                         "title": "", "widgets_values": []}], "links": []}
        res = self.level(ui)
        self.assertEqual(res["level"], "M1")
        self.assertEqual(len(res["h3_nodes"]), 1)

    def test_note_mentioning_moss_is_not_a_model(self):
        """说明文字里提到 MOSS 不算混用（曾把纯 H3 工作流误判成 M4）。"""
        ui = {"nodes": [
            {"id": 1, "type": "MiniMaxH3ImageToVideo", "title": "", "widgets_values": []},
            {"id": 2, "type": "MarkdownNote", "title": "功能说明",
             "widgets_values": ["无需加载 MOSS 模型，直接导入图片"]},
        ], "links": []}
        self.assertEqual(self.level(ui)["level"], "M1")

    def test_moss_checkpoint_name_counts_as_mixed(self):
        """权重文件名里的 MOSS 才是真混用（MOSS 首帧 + H3 视频）。"""
        ui = {"nodes": [
            {"id": 1, "type": "MiniMaxH3ImageToVideo", "title": "", "widgets_values": []},
            {"id": 2, "type": "CheckpointLoaderSimple", "title": "",
             "widgets_values": ["MOSS_8G.safetensors"]},
        ], "links": []}
        res = self.level(ui)
        self.assertEqual(res["level"], "M4")
        self.assertIn("MOSS", " ".join(res["reasons"]))

    def test_vae_loader_from_another_pack_is_not_mixed(self):
        """VAELoader 借别家包不算混用模型。"""
        ui = {"nodes": [
            {"id": 1, "type": "MiniMaxH3ImageToVideo", "title": "", "widgets_values": []},
            {"id": 2, "type": "VAELoader", "title": "", "widgets_values": ["moss_vae.safetensors"]},
        ], "links": []}
        self.assertEqual(self.level(ui)["level"], "M1")

    def test_text_mode_prints_level_and_reasons(self):
        code, out = run(wf(node("MiniMaxH3Sampler")))
        self.assertEqual(code, 0, out)
        self.assertIn("迁移级别 : M1", out)
        self.assertIn("建议", out)

    def test_missing_file_exits_2(self):
        r = subprocess.run([sys.executable, "-X", "utf8", "-B", str(TOOL), "nope.json"],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 2)

    def test_project_mode_reads_video_workflow(self):
        with tempfile.TemporaryDirectory(prefix="h3migp_") as d:
            root = Path(d)
            (root / "workflow_first_l.api.json").write_text(
                json.dumps(wf(node("MiniMaxH3Sampler"))), encoding="utf-8")
            (root / "project.json").write_text(
                json.dumps({"video_workflow": "workflow_first_l.api.json"}), encoding="utf-8")
            r = subprocess.run([sys.executable, "-X", "utf8", "-B", str(TOOL), "--project", str(root), "--json"],
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(json.loads(r.stdout)["level"], "M1")


if __name__ == "__main__":
    unittest.main()
