"""Tela 图片视图：出图走 H3-Image 主干，不借视频主干凑 frames=1。

登记（templates/tela/profiles.json）写的模板与权重就是这里断言的模板与权重——
两边任何一边改了而另一边没跟上，测试会挂，不会出现「文档说 A、build 给 B」。
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "make_tela_view.py"
PROFILES = REPO / "templates" / "tela" / "profiles.json"
CKPT = "minimax-h3-ref2va-nvfp4.safetensors"
QUANT = "dit=nvfp4a8,vae-video-dec=int8"


def base_project(image_map: dict | None = None) -> dict:
    return {
        "mode": "design",
        "image_workflow": "workflow_image.api.json",
        "video_workflow": "workflow_first.api.json",
        "image_map": image_map if image_map is not None else
        {"prompt": {"node": "5", "field": "text"},
         "image_output": {"node": "9"}},
        "video_map": {"prompt": {"node": "7", "field": "text"},
                      "seconds": {"node": "5", "field": "frames"},
                      "video_output": {"node": "9"}},
        "defaults": {"fps": 24},
        "output": {"profile": "portrait", "aspect_ratio": "3:4", "megapixels": 1.0,
                   "fps": 24, "align": 32},
        "features": {},
        "capabilities": {},
        "user_options": {},
        "assets": [],
        "scenes": [{"id": "S01", "prompt": "PLACEHOLDER_ONE", "seconds": 5, "shots": 1,
                    "file": "workflow_first.api.json"}],
        "merged_file": "output/merged.mp4",
        "runtime": {},
    }


class TelaImageViewTests(unittest.TestCase):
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

    def graph_of(self, tela: dict) -> dict:
        return json.loads((self.task / tela["image_workflow"]).read_text(encoding="utf-8"))

    def test_t2i_uses_h3_image_backbone_not_borrowed_video(self):
        """文生图模板的 checkpoint/quant 来自登记，不是视频主干 + 借道模板。"""
        r, tela = self.run_view(base_project())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(tela["image_workflow"], "tela/workflow_tela_image.api.json")
        node = self.graph_of(tela)["1"]
        self.assertEqual(node["class_type"], "TelaImage")
        self.assertEqual(node["inputs"]["checkpoint"],
                         "minimax_h3_image_pruned_bf16.safetensors")
        self.assertEqual(node["inputs"]["quant"], "dit=bf16,vae-video-dec=int8")
        self.assertEqual(node["inputs"]["frames"], 1)
        self.assertEqual(node["inputs"]["image_vae"], "auto")
        self.assertNotIn("lora", node["inputs"])
        # 视图层记下图片自己的权重，serve 按请求切模型时不用再从模板里猜
        self.assertEqual(tela["tela_image_checkpoint"],
                         "minimax_h3_image_pruned_bf16.safetensors")
        self.assertEqual(tela["tela_image_quant"], "dit=bf16,vae-video-dec=int8")

    def test_i2i_keeps_reference_slots_and_image_map(self):
        """带参考图的工程换成 i2i 模板：ref_image_* 是 H3-Image 的槽，image_input 也保留。"""
        project = base_project({"prompt": {"node": "5", "field": "text"},
                                "image_input": {"node": "5", "field": "image"},
                                "image_output": {"node": "9"}})
        r, tela = self.run_view(project)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        node = self.graph_of(tela)["1"]
        self.assertIn("ref_image_0", node["inputs"])
        self.assertEqual(node["inputs"]["checkpoint"],
                         "minimax_h3_image_pruned_bf16.safetensors")
        self.assertIn("image_input", tela["image_map"])

    def test_no_image_workflow_leaves_image_view_empty(self):
        """只跑视频的工程不产图片视图，也不留半套 tela_image_* 字段。"""
        project = base_project()
        project["image_workflow"] = ""
        r, tela = self.run_view(project)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(tela["image_workflow"], "")
        self.assertEqual(tela["image_map"], {})
        self.assertNotIn("tela_image_checkpoint", tela)
        self.assertFalse((self.task / "tela" / "workflow_tela_image.api.json").exists())

    def test_constants_match_capability_registration(self):
        """build.py 的图片模板/权重常量与 profiles 登记逐字一致。"""
        sys.path.insert(0, str(REPO / "templates"))
        try:
            import build as build_mod
        finally:
            sys.path.pop(0)
        units = json.loads(PROFILES.read_text(encoding="utf-8"))["capability_units"]["units"]
        for key in ("image.t2i", "image.i2i"):
            unit = units[key]
            # 登记的 workflow 是仓根相对路径，build 常量是 templates/tela 相对路径
            tpl = unit["workflow"].replace("\\", "/")
            prefix = "templates/tela/"
            self.assertTrue(tpl.startswith(prefix), f"{key} 的 workflow 不在 templates/tela 下：{tpl}")
            tpl = tpl[len(prefix):]
            self.assertIn(tpl, build_mod.TELA_IMAGE_TEMPLATES.values(), key)
            self.assertEqual(unit["weight"]["checkpoint"],
                             build_mod.TELA_IMAGE_WEIGHT["checkpoint"], key)
            self.assertEqual(unit["weight"]["quant"],
                             build_mod.TELA_IMAGE_WEIGHT["quant"], key)
            tpl_path = REPO / "templates" / "tela" / tpl
            self.assertTrue(tpl_path.is_file(), f"{key} 登记的模板不存在：{tpl}")


if __name__ == "__main__":
    unittest.main()
