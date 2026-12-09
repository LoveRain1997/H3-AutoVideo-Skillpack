# -*- coding: utf-8 -*-
"""NVFP4 是两份专用权重：ref2va 只跑 Ref2VA，fl2va 只跑 FL2VA，不可互换。

int8 混合主干（minimax_h3_hybrid_fl2va_ref2va_b25-49-int8）才是两种能力都覆盖的那一款；
一个 tela serve 只装载一份 checkpoint，所以混合工程不能用 NVFP4。
"""
from __future__ import annotations

import json
import sys
import unittest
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


class ProfilesSplit(unittest.TestCase):
    def test_two_distinct_nvfp4_files(self):
        ck = PROFILES["profiles"]["nvfp4"]["checkpoints"]
        self.assertNotEqual(ck["ref2va"]["file"], ck["fl2va"]["file"])
        self.assertIn("ref2va", ck["ref2va"]["file"])
        self.assertIn("fl2va", ck["fl2va"]["file"])
        self.assertEqual(ck["ref2va"]["quant"], "dit=nvfp4a8,vae-video-dec=int8")
        self.assertEqual(ck["fl2va"]["quant"], "dit=nvfp4a8,vae-video-dec=int8")

    def test_ref2va_entry_does_not_cover_fl2va(self):
        ck = PROFILES["profiles"]["nvfp4"]["checkpoints"]
        self.assertNotIn("FL2VA", ck["ref2va"]["covers"])
        self.assertIn("Ref2VA", ck["ref2va"]["covers"])

    def test_no_vram_tier_forces_nvfp4(self):
        # 用户 2026-12-09：默认一律融合主干，NVFP4 仅显式 --profile；resolver 目标仍是 resolve-ref2va
        self.assertNotIn("16gb", PROFILES["resolver"]["format_by_vram_tier"])
        self.assertEqual(PROFILES["resolver"]["format_by_vram_tier"].get("8gb"), "W6A8")
        self.assertEqual(PROFILES["resolver"]["target"][:6], "Ref2VA")


if __name__ == "__main__":
    unittest.main()
