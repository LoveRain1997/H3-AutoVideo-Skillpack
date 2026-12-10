"""Continuity policy regression tests.

The policy has two and only two generation routes:
  A. normal_reference: previous segment's early frames as ordinary pictures;
  B. addguide: only a genuinely uninterrupted shot >15s, with a real AddGuide wiring.

These tests pin the execution-level checks so a node name alone cannot count as wiring.
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "runner") not in sys.path:
    sys.path.insert(0, str(REPO / "runner"))


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


build = load("build_policy", REPO / "templates" / "build.py")
runner = load("runner_policy", REPO / "runner" / "run_all.py")


def wired_graph(image_from_video=True):
    return {
        # AddGuide: conditioning -> BasicGuider -> SamplerCustomAdvanced
        "190": {"class_type": "MiniMaxH3AddGuide",
                "inputs": {"positive": ["388", 0], "latent": ["390", 0],
                           "vae": ["397", 0], "image": ["194", 0]}},
        "194": {"class_type": "GetImageRangeFromBatch",
                "inputs": {"image": ["193", 0], "start_index": -1, "num_frames": 1}},
        "193": {"class_type": "VHS_LoadVideo",
                "inputs": {"video": "S01.mp4", "force_rate": 24}},
        "183": {"class_type": "BasicGuider",
                "inputs": {"model": ["191", 0], "conditioning": ["190", 0]}},
        "182": {"class_type": "SamplerCustomAdvanced",
                "inputs": {"noise": ["2", 0], "guider": ["183", 0],
                           "sampler": ["179", 0], "sigmas": ["175", 0],
                           "latent_image": ["390", 0]}},
        "191": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {}},
    }


def static_image_graph():
    g = wired_graph()
    g["194"] = {"class_type": "LoadImage", "inputs": {"image": "S01_last.png"}}
    g["193"] = {"class_type": "PrimitiveString", "inputs": {"value": "unused"}}
    return g


class AddGuideWiringTests(unittest.TestCase):
    def test_real_video_addguide_passes(self):
        self.assertEqual(runner.addguide_wiring_errors(wired_graph(), "S02"), [])
        self.assertEqual(build.addguide_wiring_errors(wired_graph(), "S02"), [])

    def test_static_last_frame_image_is_not_video_guide(self):
        errs = runner.addguide_wiring_errors(static_image_graph(), "S02")
        self.assertTrue(any("VHS_LoadVideo" in e for e in errs), errs)

    def test_bypassed_or_missing_addguide_is_reported(self):
        g = wired_graph()
        del g["190"]
        errs = runner.addguide_wiring_errors(g, "S02")
        self.assertTrue(any("没有 MiniMaxH3AddGuide" in e for e in errs), errs)

    def test_addguide_not_reaching_guider_is_reported(self):
        g = wired_graph()
        g["183"]["inputs"]["conditioning"] = ["388", 0]
        errs = runner.addguide_wiring_errors(g, "S02")
        self.assertTrue(any("没有接到 BasicGuider" in e for e in errs), errs)


class AddGuidePolicyContractTests(unittest.TestCase):
    """政策合同：AddGuide 只用于「同一不中断镜头 | 总时长 >15 秒」。

    接线通过 ≠ 合同允许；这两类检查必须同时成立。
    """

    def test_missing_shot_id_is_rejected(self):
        scenes = [{"id": "S01", "seconds": 10}, {"id": "S02", "seconds": 10, "addguide": True,
                                                  "video_ref": "segments/S01.mp4"}]
        errs = build.addguide_policy_errors(scenes[1], scenes, "P")
        self.assertTrue(any("必须写 shot_id" in e for e in errs), errs)

    def test_shot_total_must_exceed_15_seconds(self):
        scenes = [{"id": "S01", "seconds": 5, "shot_id": "sh1"},
                  {"id": "S02", "seconds": 5, "shot_id": "sh1", "addguide": True,
                   "video_ref": "segments/S01.mp4"}]
        errs = build.addguide_policy_errors(scenes[1], scenes, "P")
        self.assertTrue(any("总时长只有 10s" in e for e in errs), errs)

    def test_cross_shot_addguide_is_rejected(self):
        scenes = [{"id": "S01", "seconds": 10, "shot_id": "sh1"},
                  {"id": "S02", "seconds": 10, "shot_id": "sh2", "addguide": True,
                   "video_ref": "segments/S01.mp4"}]
        errs = build.addguide_policy_errors(scenes[1], scenes, "P")
        self.assertTrue(any("跨镜头使用" in e for e in errs), errs)

    def test_same_shot_over_15_seconds_passes(self):
        scenes = [{"id": "S01", "seconds": 10, "shot_id": "sh1"},
                  {"id": "S02", "seconds": 10, "shot_id": "sh1", "addguide": True,
                   "video_ref": "segments/S01.mp4"}]
        self.assertEqual(build.addguide_policy_errors(scenes[1], scenes, "P"), [])


class TelaChainTests(unittest.TestCase):
    def test_tela_chain_last_frame_is_rejected(self):
        with self.assertRaises(build.BuildError) as ctx:
            build.tela_video_map_for({
                "engine": "tela",
                "scenes": [{"id": "S02", "video_ref": "segments/S01.mp4"}],
                "video_map": {"video_input": {"node": "1", "field": "chain_last_frame",
                                              "source": "source_video"}},
            })
        self.assertIn("chain_last_frame", str(ctx.exception))
        self.assertIn("AddGuide", str(ctx.exception))

    def test_tela_previous_segment_video_is_not_auto_chained(self):
        vm = build.tela_video_map_for({
            "engine": "tela",
            "scenes": [{"id": "S02", "video_ref": "segments/S01.mp4"}],
            "video_map": {"video_input": {"node": "1", "field": "video",
                                          "source": "source_video"}},
        })
        self.assertEqual(vm["video_input"]["field"], "ref_video_0")


if __name__ == "__main__":
    unittest.main()
