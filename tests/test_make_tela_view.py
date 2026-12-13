"""make_tela_view：给既有 ComfyUI 工程补 Tela 视图（不重建、不碰提示词）。"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "make_tela_view.py"
CKPT = "minimax-h3-ref2va-nvfp4.safetensors"
QUANT = "dit=nvfp4a8,vae-video-dec=int8"


def legacy_project() -> dict:
    """旧 schema：video_map 没有 image_input / width / height，参考图靠遍历序。"""
    return {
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
        "features": {"dialogue_lipsync": False},
        "capabilities": {},
        "user_options": {},
        "assets": [],
        "scenes": [
            {"id": "S01", "prompt": "PLACEHOLDER_ONE", "seconds": 5, "shots": 1,
             "ref_files": ["a.png"], "file": "workflow_first.api.json"},
            {"id": "S02", "prompt": "PLACEHOLDER_TWO", "seconds": 5, "shots": 1,
             "ref_files": ["a.png"], "file": "workflow_cont.api.json",
             "video_workflow": "workflow_cont.api.json",
             "video_ref": "../segments/S01.mp4"},
        ],
        "merged_file": "output/merged.mp4",
        "runtime": {},
    }


class MakeTelaViewTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.task = Path(self._tmp.name)
        (self.task / "project.json").write_text(
            json.dumps(legacy_project(), ensure_ascii=False), encoding="utf-8")
        (self.task / "execution-policy.json").write_text(
            json.dumps({"base_url": "http://127.0.0.1:8188"}, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def run_tool(self, *extra):
        env = {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PATH": ""}
        return subprocess.run([sys.executable, "-X", "utf8", str(TOOL), str(self.task), *extra],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env, cwd=str(REPO))

    def test_view_declares_tela_template_capabilities(self):
        """视图必须带 Tela 模板自己的能力，否则能力清单全是「无法从工作流确认」。"""
        r = self.run_tool("--checkpoint", CKPT, "--quant", QUANT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        tela = json.loads((self.task / "project.tela.json").read_text(encoding="utf-8"))
        caps = tela["capabilities"]
        self.assertEqual(caps["image_slots"], 8)
        self.assertEqual(caps["audio_input"], "supported")
        self.assertEqual(caps["fps"], {"status": "fixed", "values": [24]})
        self.assertEqual(caps["duration"]["max_seconds"], 27.1)
        self.assertTrue(caps["duration"]["windowed_long_video"])
        self.assertEqual(caps["megapixels"]["range"]["min"], 0.1)
        self.assertNotIn("max", caps["megapixels"]["range"])   # 1.0 是建议值，不是引擎上限
        self.assertEqual(caps["megapixels"]["recommended_max"], 1.0)   # 默认 0.8 在建议范围内
        self.assertEqual(caps["subtitles"], "supported")

    def test_explicit_guide_video_slot_is_kept_without_top_level_source_video(self):
        """动作迁移/编舞复刻：段里显式写了 ref_video_0，就不能被改判成续接。"""
        project = legacy_project()
        project["scenes"][0]["video_map"] = {
            "prompt": {"node": "1", "field": "prompt", "source": "prompt"},
            "video_input": {"node": "1", "field": "ref_video_0", "source": "source_video"},
        }
        project["scenes"][0]["video_ref"] = "reference/motion_S01.mp4"
        (self.task / "project.json").write_text(
            json.dumps(project, ensure_ascii=False), encoding="utf-8")
        r = self.run_tool("--checkpoint", CKPT, "--quant", QUANT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        tela = json.loads((self.task / "project.tela.json").read_text(encoding="utf-8"))
        sc = [s for s in tela["scenes"] if s.get("video_map")][0]
        self.assertEqual(sc["video_map"]["video_input"]["field"], "ref_video_0")

    def test_comfyui_node_and_field_names_are_normalized(self):
        """CF 的 node 号与字段名不能照搬：Tela 只有一个节点，字段必须是模板里的槽名。"""
        project = legacy_project()
        project["scenes"][0]["video_map"] = {
            "prompt": {"node": "1", "field": "prompt", "source": "prompt"},
            # CF 续接写法：node 193、字段名 video
            "video_input": {"node": "193", "field": "video", "source": "source_video"},
        }
        project["scenes"][1]["video_map"] = {
            "prompt": {"node": "1", "field": "prompt", "source": "prompt"},
            # CF 动作迁移写法：ref_videos.ref_video_0
            "video_input": {"node": "265", "field": "ref_videos.ref_video_0", "source": "source_video"},
        }
        (self.task / "project.json").write_text(
            json.dumps(project, ensure_ascii=False), encoding="utf-8")
        r = self.run_tool("--checkpoint", CKPT, "--quant", QUANT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        tela = json.loads((self.task / "project.tela.json").read_text(encoding="utf-8"))
        maps = [s["video_map"]["video_input"] for s in tela["scenes"] if s.get("video_map")]
        self.assertTrue(maps)
        for m in maps:
            self.assertEqual(m["node"], "1", "Tela 模板只有一个节点，不能沿用 CF 的 193/265")
        # CF 的 AddGuide 字段不再迁成 chain_last_frame；Tela 只保留 ref_video_0
        self.assertEqual(maps[0]["field"], "ref_video_0")
        # CF 的 ref_videos.ref_video_0 → Tela 的 ref_video_0
        self.assertEqual(maps[1]["field"], "ref_video_0")

    def test_legacy_map_gets_image_and_size_slots(self):
        r = self.run_tool("--checkpoint", CKPT, "--quant", QUANT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        tela = json.loads((self.task / "project.tela.json").read_text(encoding="utf-8"))
        self.assertEqual(tela["engine"], "tela")
        self.assertEqual(tela["tela_checkpoint"], CKPT)
        self.assertEqual(tela["tela_quant"], QUANT)
        for key in ("prompt", "seed", "seconds", "width", "height", "image_input", "video_output"):
            self.assertIn(key, tela["video_map"], key)
        self.assertEqual(tela["video_map"]["image_input"]["field"], "ref_image_{i}")
        # 没有外部动作视频时也不再把 video_ref 自动判成 chain_last_frame
        self.assertEqual(tela["video_map"]["video_input"]["field"], "ref_video_0")
        # 模板副本带上同一份权重
        tpl = json.loads((self.task / "tela" / "workflow_tela_ref2va.api.json").read_text(encoding="utf-8"))
        self.assertEqual(tpl["1"]["inputs"]["checkpoint"], CKPT)
        self.assertEqual(tpl["1"]["inputs"]["quant"], QUANT)
        self.assertEqual(tela["video_workflow"], "tela/workflow_tela_ref2va.api.json")
        # 段级 workflow 路径必须收敛到 Tela 模板
        own = [s for s in tela["scenes"] if "video_workflow" in s]
        self.assertTrue(own)
        self.assertTrue(all(s["video_workflow"] == "tela/workflow_tela_ref2va.api.json" for s in own))

    def test_main_project_only_records_pointers(self):
        self.run_tool("--checkpoint", CKPT, "--quant", QUANT)
        proj = json.loads((self.task / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(proj["tela_project"], "project.tela.json")
        self.assertTrue(proj["tela_enabled"])
        self.assertEqual(proj["tela_checkpoint"], CKPT)
        # ComfyUI 语义不动
        self.assertNotIn("engine", proj)
        self.assertEqual(proj["video_workflow"], "workflow_first.api.json")
        self.assertEqual(proj["video_map"]["prompt"]["node"], "7")

    def test_never_writes_prompt_files(self):
        self.run_tool("--checkpoint", CKPT, "--quant", QUANT)
        written = {p.name for p in self.task.rglob("*") if p.is_file()}
        self.assertNotIn("全部提示词合并.md", written)
        self.assertFalse((self.task / "prompts").exists())
        # 提示词正文只搬不解析：scenes 原样
        tela = json.loads((self.task / "project.tela.json").read_text(encoding="utf-8"))
        self.assertEqual([s["prompt"] for s in tela["scenes"]],
                         ["PLACEHOLDER_ONE", "PLACEHOLDER_TWO"])

    def test_refuses_to_overwrite_without_force(self):
        self.assertEqual(self.run_tool("--checkpoint", CKPT, "--quant", QUANT).returncode, 0)
        r = self.run_tool("--checkpoint", CKPT, "--quant", QUANT)
        self.assertEqual(r.returncode, 1)
        self.assertIn("--force", r.stdout + r.stderr)

    def test_requires_quant_with_checkpoint(self):
        r = self.run_tool("--checkpoint", CKPT)
        self.assertEqual(r.returncode, 1)
        self.assertIn("--quant", r.stdout + r.stderr)

    def test_variant_project_gets_its_own_view(self):
        """变体工程（project_xxx.json）各写一份 <stem>.tela.json，不互相覆盖。"""
        variant = self.task / "project_s05.json"
        variant.write_text(json.dumps(legacy_project(), ensure_ascii=False), encoding="utf-8")
        r = self.run_tool("--project", "project_s05.json", "--checkpoint", CKPT, "--quant", QUANT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.task / "project_s05.tela.json").is_file())
        self.assertFalse((self.task / "project.tela.json").exists())
        proj = json.loads(variant.read_text(encoding="utf-8"))
        self.assertEqual(proj["tela_project"], "project_s05.tela.json")


if __name__ == "__main__":
    unittest.main()
