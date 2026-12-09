# -*- coding: utf-8 -*-
"""NVFP4 是两份专用权重：ref2va 只跑 Ref2VA，fl2va 只跑 FL2VA，不可互换。

int8 混合主干（minimax_h3_hybrid_fl2va_ref2va_b25-49-int8）才是两种能力都覆盖的那一款；
一个 tela serve 只装载一份 checkpoint，所以混合工程不能用 NVFP4。
"""
from __future__ import annotations

import json
import sys
import unittest
from unittest import mock
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "runner") not in sys.path:
    sys.path.insert(0, str(REPO / "runner"))
import run_all  # noqa: E402

PROFILES = json.loads((REPO / "templates" / "tela" / "profiles.json").read_text(encoding="utf-8"))
REF = "minimax-h3-ref2va-nvfp4.safetensors"
FL = "minimax-h3-fl2va-nvfp4.safetensors"
HYBRID = "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors"
FL2VA_INS = {"checkpoint": "", "first_frame": "", "last_frame": "", "ref_audio_0": ""}
REF2VA_INS = {"checkpoint": "", "ref_image_0": "", "ref_image_1": "", "chain_last_frame": ""}


class TaskMismatch(unittest.TestCase):
    def check(self, ins, ckpt):
        return run_all.tela_nvfp4_task_mismatch(ins, ckpt)

    def test_ref2va_weight_rejected_on_fl2va(self):
        msg = self.check(FL2VA_INS, REF)
        self.assertIn("只支持 Ref2VA", msg)
        self.assertIn("minimax-h3-fl2va-nvfp4.safetensors", msg)

    def test_fl2va_weight_rejected_on_ref2va(self):
        msg = self.check(REF2VA_INS, FL)
        self.assertIn("只支持 FL2VA", msg)
        self.assertIn("minimax-h3-ref2va-nvfp4.safetensors", msg)

    def test_matching_nvfp4_passes(self):
        self.assertIsNone(self.check(REF2VA_INS, REF))
        self.assertIsNone(self.check(FL2VA_INS, FL))

    def test_hybrid_covers_both(self):
        # int8 混合主干一份覆盖 Ref2VA 与 FL2VA，两种图都不拦
        self.assertIsNone(self.check(REF2VA_INS, HYBRID))
        self.assertIsNone(self.check(FL2VA_INS, HYBRID))


class PreflightMismatchWarns(unittest.TestCase):
    def test_mismatch_goes_to_warn_not_pre(self):
        """ref2va-nvfp4 + first_frame：只提醒，不阻断（用户 2026-12-09 定）。"""
        ins = {"checkpoint": REF, "quant": "dit=nvfp4a8,vae-video-dec=int8",
               "first_frame": "start.png", "frames": 73, "width": 672, "height": 1184,
               "sampler": "euler"}
        graph = {"1": {"class_type": "TelaVideo", "inputs": ins}}
        node = ("TelaVideo", {"class_type": "TelaVideo", "inputs": ins})
        pre, warn = [], []
        with mock.patch.object(run_all, "render", return_value=graph), \
             mock.patch.object(run_all, "tela_graph_node", return_value=node):
            run_all.tela_preflight("视频段 S01", graph, {}, prompt="x", seed=1, seconds=10,
                                   n_refs=0, has_audio=False, has_video=0, later_ids=(),
                                   defaults={}, pre=pre, warn=warn)
        self.assertEqual(pre, [])
        self.assertEqual(len(warn), 1)
        self.assertIn("只支持 Ref2VA", warn[0])


class ProfilesSplit(unittest.TestCase):
    def test_tela_native_nvfp4_is_default_for_16gb(self):
        ck = PROFILES["profiles"]["nvfp4"]["checkpoints"]
        self.assertEqual(ck["ref2va"]["file"], "minimax-h3-ref2va-nvfp4.safetensors")
        self.assertTrue(ck["ref2va"]["auto_select"])
        self.assertEqual(PROFILES["resolver"]["format_by_vram_tier"].get("16gb"), "NVFP4")
        self.assertNotIn("minimax-h3-ref2va-nvfp4.safetensors",
                         PROFILES["resolver"]["never_auto_files"])

    def test_comfy_packaged_nvfp4_hybrid_is_disabled(self):
        # ComfyUI NVFP4 打包不被 Tela 接受；保留条目但不得自动选用
        ck = PROFILES["profiles"]["nvfp4_hybrid"]["checkpoints"]
        self.assertEqual({x["file"] for x in ck.values()},
                         {"minimax_h3_hybrid_fl2va_ref2va_b25-49_nvfp4.safetensors"})
        self.assertFalse(any(x["auto_select"] for x in ck.values()))
        self.assertEqual(PROFILES["base_stack"][0]["file"],
                         "qwen3vl_32b_minimax_h3_ultra_uncensored_heretic_int8_convrot.safetensors")


if __name__ == "__main__":
    unittest.main()
