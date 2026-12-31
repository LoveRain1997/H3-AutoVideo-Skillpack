"""Tela 0.6.1 适配的离线回归：compat 基线、参考修饰后缀、首尾帧组合预检、零历史采样器集合。"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT), str(ROOT / "templates")]

import compat
import tela_window_plan as twp
from runner import run_all as runner


def _preflight(mode, n_refs, pins=None, first=True, last=True, seconds=3):
    tpl = json.loads((ROOT / "templates/tela" / {"fl2va": "tela-video-fl2va.json",
                                                  "i2va": "tela-video-i2va.json",
                                                  "l2va": "tela-video-l2va.json"}[mode]).read_text(encoding="utf-8"))
    inputs = list(tpl["1"]["inputs"].keys())
    mapping = {k: {"node": "1", "field": k} for k in ("prompt", "seed", "width", "height")}
    mapping["seconds"] = {"node": "1", "field": "frames", "source": "seconds",
                          "transform": "seconds_to_frames_17k5"}
    mapping["image_input"] = {"node": "1", "field": "ref_image_{i}", "placeholder_field": "ref_image_{i}"}
    mapping["pins"] = {"node": "1", "field": "pins", "source": "pins"}
    mapping["video_output"] = {"node": "1"}
    if first and "first_frame" in inputs:
        mapping["first_frame"] = {"node": "1", "field": "first_frame", "source": "first_frame"}
    if last and "last_frame" in inputs:
        mapping["last_frame"] = {"node": "1", "field": "last_frame", "source": "last_frame"}
    pre, warn = [], []
    kwargs = dict(graph=tpl, mapping=mapping, label="S01", prompt="x", seed=1, seconds=seconds,
                  n_refs=n_refs, has_audio=False, has_video=False, later_ids=[],
                  defaults={"width": 832, "height": 480, "fps": 24, "align": 32},
                  pre=pre, warn=warn, pins=pins)
    if first:
        kwargs["first_frame"] = "first.png"
    if last:
        kwargs["last_frame"] = "last.png"
    runner.tela_preflight(**kwargs)
    return pre


class Tela061CompatTests(unittest.TestCase):
    def test_baseline_is_061_and_newer_default_supported(self):
        self.assertEqual(compat.TELA_BASELINE, (0, 6, 1))
        self.assertEqual(compat.tela_status((0, 6, 1))["state"], "supported")
        newer = compat.tela_status((0, 7, 0))
        self.assertEqual(newer["state"], "supported")
        self.assertFalse(newer["blocking"])

    def test_split_ref_preserves_modifiers(self):
        self.assertEqual(runner.tela_split_ref("a.png:0.92mp"), ("a.png", "0.92mp"))
        self.assertEqual(runner.tela_split_ref("a.png:w0"), ("a.png", "w0"))
        self.assertEqual(runner.tela_split_ref("a.png:0.92mp:w0:prompt"), ("a.png", "0.92mp:w0:prompt"))
        self.assertEqual(runner.tela_split_ref("a.mp4:w0-2"), ("a.mp4", "w0-2"))
        self.assertEqual(runner.tela_split_ref("a.png:match"), ("a.png", "match"))
        self.assertEqual(runner.tela_split_ref(r"C:\x\a.png"), (r"C:\x\a.png", ""))

    def test_zero_history_samplers_are_061_set(self):
        self.assertEqual(set(twp.ZERO_HISTORY_SAMPLERS), {"lcm", "euler", "euler_ancestral"})

    def test_fl2va_family_accepts_refs_and_non_colliding_pins(self):
        self.assertEqual(_preflight("fl2va", 2, pins="10,20"), [])
        self.assertEqual(_preflight("i2va", 1, first=True, last=False), [])
        self.assertEqual(_preflight("l2va", 1, first=False, last=True), [])

    def test_fl2va_pins_collision_is_rejected(self):
        errs = _preflight("fl2va", 2, pins="0,20")
        self.assertTrue(any("首帧" in e or "帧号 0" in e for e in errs), errs)
        # seconds=3 -> 73 帧，末帧帧号 72
        errs_last = _preflight("fl2va", 2, pins="10,72")
        self.assertTrue(any("last_frame" in e for e in errs_last), errs_last)
        errs_count = _preflight("fl2va", 3, pins="10,20")
        self.assertTrue(any("帧号" in e for e in errs_count), errs_count)

    def test_family_templates_carry_ref_slots(self):
        for name in ("tela-video-fl2va.json", "tela-video-i2va.json", "tela-video-l2va.json"):
            ins = json.loads((ROOT / "templates/tela" / name).read_text(encoding="utf-8"))["1"]["inputs"]
            self.assertEqual(ins["checkpoint"], "minimax_h3_fl2va_pruned_int8_convrot.safetensors")
            self.assertEqual(ins["sampler"], "euler")
            self.assertEqual(ins["shift"], "6/3")
            for i in range(8):
                self.assertIn(f"ref_image_{i}", ins)
            self.assertIn("pins", ins)

    def test_native_pins_compiled_for_all_family_modes(self):
        import build
        entries = [
            {"file": "open.png", "temporal_role": "opening_keyframe",
             "keyframe_control": "native_keyframe", "time_position": 0.0},
            {"file": "a.png", "keyframe_control": "native_keyframe", "time_position": 0.5},
            {"file": "b.png"},
        ]
        for mode in ("fl2va", "i2va", "l2va", "ref2va"):
            proj = {"engine": "tela", "defaults": {"fps": 24}, "scenes": [{
                "id": "S01", "seconds": 3, "ref_files": ["a.png", "b.png"],
                "generation_strategy": {"mode": mode}}]}
            got = build._tela_native_pins(proj["scenes"][0], entries, proj)
            self.assertEqual(got, "36,none", mode)

    def test_nvfp4_mismatch_allows_fl2va_with_refs(self):
        ins = {"1": {"inputs": {"first_frame": "f.png", "last_frame": "l.png", "ref_image_0": "r.png"}}}
        self.assertIsNone(runner.tela_nvfp4_task_mismatch(
            ins["1"]["inputs"], "minimax-h3-fl2va-nvfp4.safetensors"))
        pure_refs = {"ref_image_0": "r.png"}
        self.assertIn("Ref2VA", runner.tela_nvfp4_task_mismatch(
            pure_refs, "minimax-h3-fl2va-nvfp4.safetensors"))
        self.assertIn("FL2VA", runner.tela_nvfp4_task_mismatch(
            ins["1"]["inputs"], "minimax-h3-ref2va-nvfp4.safetensors"))


if __name__ == "__main__":
    unittest.main()
