#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Galgame 的 Tela 图片通道（TelaImageClient）。

背景：P3 只把「一个图片任务客户端该有哪些方法」定成了契约，galgame 仍然只构造
ComfyClient，于是 Galgame 出图被锁死在 ComfyUI 上——退役门禁里 galgame:full
永远跑不到 Tela。这里锁住新实现的行为，不启动模型（假 tela 出图）。
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from tests.tela_support import fake_tela_cli, make_png  # noqa: E402

spec = importlib.util.spec_from_file_location("galgame_launcher", ROOT / "galgame_launcher.py")
g = importlib.util.module_from_spec(spec)
sys.modules["galgame_launcher"] = g
spec.loader.exec_module(g)

T2I_GRAPH = {
    "1": {"class_type": "TelaImage", "inputs": {
        "checkpoint": "minimax_h3_image_pruned_bf16.safetensors",
        "quant": "dit=bf16,vae-video-dec=int8",
        "image_vae": "auto", "spark": "on", "sampler": "lcm", "cfg": 1.0, "shift": "12/3",
        "frames": 1, "prompt": "银饰蓝纱汉服美人，正面全身", "prompt_neg": "lowres",
        "seed": 336, "width": 1024, "height": 1536,
    }},
}


class PureHelperTests(unittest.TestCase):
    def _project(self, d, ig):
        (d / "galgame.json").write_text(json.dumps({
            "project": {"id": "t", "title": "t"},
            "start_node": "n1",
            "image_generation": ig,
            "assets": [],
            "nodes": [{"id": "n1", "type": "end", "text": "结尾"}],
        }), encoding="utf-8")
        return g.Project(d / "galgame.json")

    def test_slot_order_is_numeric_not_lexical(self):
        keys = ["ref_image_10", "ref_image_2", "ref_image_0", "checkpoint"]
        self.assertEqual(g.tela_slot_order(keys, "ref_image_"),
                         ["ref_image_0", "ref_image_2", "ref_image_10"])

    def test_engine_defaults_to_comfyui(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._project(Path(tmp), {"enabled": False})
            self.assertEqual(g.image_engine_of(p), "comfyui")

    def test_engine_reads_declaration(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._project(Path(tmp), {"enabled": True, "engine": "TELA"})
            self.assertEqual(g.image_engine_of(p), "tela")


class TelaImageClientTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.png = self.root / "fixture.png"
        if not make_png(self.png):
            self.skipTest("需要 ffmpeg 生成测试 PNG")
        self.exe = fake_tela_cli(self.root / "fake")
        self.log = self.root / "calls.jsonl"
        os.environ["FAKE_TELA_LOG"] = str(self.log)
        os.environ["FAKE_TELA_PNG"] = str(self.png)
        self.addCleanup(os.environ.pop, "FAKE_TELA_LOG", None)
        self.addCleanup(os.environ.pop, "FAKE_TELA_PNG", None)
        self.client = g.TelaImageClient(self.exe, self.root / "work", timeout_s=120)

    def calls(self):
        if not self.log.is_file():
            return []
        return [json.loads(x) for x in self.log.read_text(encoding="utf-8").splitlines() if x.strip()]

    def test_health_uses_version(self):
        self.assertTrue(self.client.health())
        self.assertIn("0.5.4", self.client.version())

    def test_submit_builds_render_argv_and_downloads(self):
        graph = json.loads(json.dumps(T2I_GRAPH))
        graph["1"]["inputs"]["ref_image_0"] = str(self.png)
        jid = self.client.submit(graph)
        argv = self.calls()[-1]["argv"]
        self.assertEqual(argv[0], "render")
        # 单窗参数必须带上（与 Runner 的 cli 通道同纪律）
        self.assertIn("--window-frames", argv)
        self.assertEqual(argv[argv.index("--window-frames") + 1], "384")
        self.assertEqual(argv[argv.index("--window-rope") + 1], "global")
        self.assertEqual(argv[argv.index("--checkpoint") + 1], "minimax_h3_image_pruned_bf16.safetensors")
        # quant 是成对串，必须拆成多个 --quant
        self.assertEqual([argv[i + 1] for i, a in enumerate(argv) if a == "--quant"],
                         ["dit=bf16", "vae-video-dec=int8"])
        self.assertEqual(argv[argv.index("--image-vae") + 1], "auto")
        self.assertEqual(argv[argv.index("--width") + 1], "1024")
        self.assertEqual(argv[argv.index("--ref") + 1], str(self.png.resolve()))
        # 提示词走 @file，不塞进命令行
        prompt_arg = argv[argv.index("--prompt") + 1]
        self.assertTrue(prompt_arg.startswith("@"))
        self.assertIn("银饰蓝纱", Path(prompt_arg[1:]).read_text(encoding="utf-8"))
        self.assertIn("--prompt-neg", argv)

        outputs = self.client.wait(jid)
        info = self.client.pick_image(outputs, "1")
        target = self.root / "assets" / "char.png"
        self.client.download(info, target)
        self.assertTrue(target.is_file())
        self.assertEqual(target.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

    def test_frames_other_than_one_is_refused(self):
        graph = json.loads(json.dumps(T2I_GRAPH))
        graph["1"]["inputs"]["frames"] = 17
        with self.assertRaises(ValueError):
            self.client.submit(graph)

    def test_width_must_be_multiple_of_32(self):
        graph = json.loads(json.dumps(T2I_GRAPH))
        graph["1"]["inputs"]["width"] = 1080
        with self.assertRaises(ValueError):
            self.client.submit(graph)

    def test_unknown_field_is_refused_not_dropped(self):
        graph = json.loads(json.dumps(T2I_GRAPH))
        graph["1"]["inputs"]["ref_video_0"] = "loop.mp4"
        with self.assertRaises(ValueError):
            self.client.submit(graph)

    def test_non_image_output_is_refused(self):
        os.environ["FAKE_TELA_PNG"] = str(self.root / "not-an-image.png")
        (self.root / "not-an-image.png").write_bytes(b"plain text, not a png" * 100)
        jid = self.client.submit(json.loads(json.dumps(T2I_GRAPH)))
        info = self.client.pick_image(self.client.wait(jid), "1")
        with self.assertRaises(RuntimeError):
            self.client.download(info, self.root / "x.png")

    def test_render_failure_raises(self):
        os.environ["FAKE_TELA_RC"] = "3"
        self.addCleanup(os.environ.pop, "FAKE_TELA_RC", None)
        with self.assertRaises(RuntimeError):
            self.client.submit(json.loads(json.dumps(T2I_GRAPH)))

    def test_missing_output_raises(self):
        os.environ["FAKE_TELA_NO_OUTPUT"] = "1"
        self.addCleanup(os.environ.pop, "FAKE_TELA_NO_OUTPUT", None)
        with self.assertRaises(RuntimeError):
            self.client.submit(json.loads(json.dumps(T2I_GRAPH)))


if __name__ == "__main__":
    unittest.main()
