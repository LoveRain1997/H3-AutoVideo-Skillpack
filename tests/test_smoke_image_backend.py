"""图片后端识别：H3-Image 主干 vs Ref2VA 借道，不能混为一谈。"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "engine_smoke_matrix.py"


def load_tool():
    spec = importlib.util.spec_from_file_location("h3smoke_img", TOOL)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["h3smoke_img"] = mod
    spec.loader.exec_module(mod)
    return mod


class ImageBackendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_tool()

    def test_h3_image_weights_are_recognised(self):
        self.assertEqual(
            self.mod._image_backend("minimax_h3_image_pruned_bf16.safetensors"), "h3-image")

    def test_ref2va_borrowed_is_not_h3_image(self):
        self.assertEqual(
            self.mod._image_backend("minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors"),
            "ref2va-borrowed")

    def test_unknown_when_checkpoint_missing(self):
        self.assertEqual(self.mod._image_backend(None), "unknown")
        self.assertEqual(self.mod._image_backend(""), "unknown")

    def test_repo_templates_classified_correctly(self):
        t2i = json.loads((REPO / "templates" / "tela" / "image" / "h3-image-t2i.json")
                         .read_text(encoding="utf-8"))
        borrowed = json.loads((REPO / "templates" / "tela" / "tela-image.json")
                              .read_text(encoding="utf-8"))
        self.assertEqual(self.mod._image_backend(t2i["1"]["inputs"]["checkpoint"]), "h3-image")
        self.assertEqual(self.mod._image_backend(borrowed["1"]["inputs"]["checkpoint"]),
                         "ref2va-borrowed")

    def test_audit_project_records_backend(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tela").mkdir()
            (root / "project.tela.json").write_text(json.dumps({
                "engine": "tela", "video_workflow": "tela/wf.json"}), encoding="utf-8")
            (root / "tela" / "wf.json").write_text(json.dumps({
                "1": {"class_type": "TelaImage",
                      "inputs": {"checkpoint": "minimax_h3_image_pruned_bf16.safetensors",
                                 "ref_image_0": "a.png", "ref_image_1": "b.png"}}}),
                encoding="utf-8")
            audit = self.mod.audit_project(root, "tela")
        self.assertEqual(audit["image_backend"], "h3-image")
        self.assertEqual(audit["image_slots"], 2)


if __name__ == "__main__":
    unittest.main()
