"""连续性能力合同（continuity-capability/v1）回归测试。

规格：《H3 生成工程系统改造方案》§六 / P0-1——五个能力标识必须是互相独立的引擎能力，
native_av_latent_continuation 不得由 frame_reference_chain / window_latent_carry /
image_keyframe 冒充；任何降级都要显式告知。

这些测试钉的是三件事：
  1. 能力事实只从真实工作流 / 真实模板算出来（没有证据就是不可用）；
  2. 显式 runtime_refs 截帧参考允许；自动末帧链仍禁用；
  3. 请求拿不到的能力 → 报错并点名「哪些弱能力不能顶替」，不静默降级。
"""
from __future__ import annotations

import importlib.util
import json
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


cap = load("continuity_capability", REPO / "tools" / "continuity_capability.py")


def ref2va_graph() -> dict:
    """一份最小但真实的 Ref2VA 工作流：图片参考槽 + 音频输入，没有 Continuation 节点。"""
    return {
        "136": {"class_type": "MiniMaxH3ReferenceToVideo",
                "inputs": {"ref_images.ref_image_0": None, "ref_images.ref_image_1": None,
                           "prompt": "", "width": 832, "height": 480}},
        "155": {"class_type": "LoadAudio", "inputs": {"audio": "a.mp3"}},
        "170": {"class_type": "UNETLoader", "inputs": {"unet_name": "h3.safetensors"}},
    }


class ContractShapeTests(unittest.TestCase):
    def test_five_capability_ids_are_fixed(self):
        self.assertEqual(len(cap.CAPABILITY_IDS), 5)
        for cid in ("image_keyframe", "frame_reference_chain", "window_latent_carry",
                    "native_av_latent_continuation", "audio_continuation"):
            self.assertIn(cid, cap.CAPABILITY_IDS)

    def test_contract_covers_every_id(self):
        contract = cap.compute_capabilities("comfyui", graph=ref2va_graph())
        for cid in cap.CAPABILITY_IDS:
            self.assertIn(cid, contract["capabilities"], cid)
            c = contract["capabilities"][cid]
            self.assertIn("available", c)
            self.assertIn("allowed", c)
            self.assertTrue(c["provider"])

    def test_contract_matches_its_schema(self):
        schema = json.loads((REPO / "schemas" / "continuity-capability.schema.json")
                            .read_text(encoding="utf-8"))
        props = schema["properties"]["capabilities"]["properties"]
        self.assertEqual(sorted(props), sorted(cap.CAPABILITY_IDS))


class FactComputationTests(unittest.TestCase):
    def test_native_av_latent_is_unavailable_without_continuation_node(self):
        c = cap.compute_capabilities("comfyui", graph=ref2va_graph())["capabilities"]
        self.assertFalse(c["native_av_latent_continuation"]["available"])
        self.assertIn("Continuation", c["native_av_latent_continuation"]["provider"])

    def test_native_av_latent_is_available_only_when_wired_to_output(self):
        g = ref2va_graph()
        g["200"] = {"class_type": "ComfyUIH3ContinuationAppend", "inputs": {}}
        c = cap.compute_capabilities("comfyui", graph=g)["capabilities"]
        # 节点存在但没接到输出链：只算「节点在，未接通」，不能报可用。
        self.assertFalse(c["native_av_latent_continuation"]["available"])
        self.assertEqual(c["native_av_latent_continuation"]["evidence_level"],
                         "node_present_unwired")
        g["210"] = {"class_type": "SaveVideo", "inputs": {"video": ["200", 0]}}
        c2 = cap.compute_capabilities("comfyui", graph=g)["capabilities"]
        self.assertTrue(c2["native_av_latent_continuation"]["available"])
        self.assertEqual(c2["native_av_latent_continuation"]["evidence_level"], "wired_in_graph")

    def test_frame_reference_chain_is_allowed_for_explicit_runtime_refs(self):
        c = cap.compute_capabilities("comfyui", graph=ref2va_graph())["capabilities"]
        self.assertTrue(c["frame_reference_chain"]["available"])
        self.assertTrue(c["frame_reference_chain"]["allowed"])
        self.assertIn("runtime_refs", c["frame_reference_chain"]["reason"])
        self.assertIn("chain_last_frame", c["frame_reference_chain"]["reason"])

    def test_image_keyframe_needs_a_real_keyframe_input(self):
        c = cap.compute_capabilities("comfyui", graph=ref2va_graph())["capabilities"]
        self.assertFalse(c["image_keyframe"]["available"])
        g = ref2va_graph()
        g["300"] = {"class_type": "SomeH3Node", "inputs": {"first_frame": "a.png"}}
        c2 = cap.compute_capabilities("comfyui", graph=g)["capabilities"]
        self.assertTrue(c2["image_keyframe"]["available"])
        # 首/尾帧槽不是原生时间码关键帧：provider 不能冒充 native。
        self.assertNotIn("native", c2["image_keyframe"]["provider"].lower())

    def test_native_timed_keyframe_needs_a_real_timecode_slot(self):
        g = ref2va_graph()
        g["300"] = {"class_type": "SomeH3Node", "inputs": {"native_keyframe": "frames.json"}}
        c = cap.compute_capabilities("comfyui", graph=g)["capabilities"]
        self.assertTrue(c["image_keyframe"]["available"])
        self.assertIn("native", c["image_keyframe"]["provider"].lower())

    def test_audio_continuation_follows_a_real_audio_node(self):
        c = cap.compute_capabilities("comfyui", graph=ref2va_graph())["capabilities"]
        self.assertTrue(c["audio_continuation"]["available"])
        c2 = cap.compute_capabilities("comfyui", graph={"1": {"class_type": "SaveVideo",
                                                              "inputs": {}}})["capabilities"]
        self.assertFalse(c2["audio_continuation"]["available"])

    def test_tela_facts_come_from_the_real_template(self):
        tpl = json.loads((REPO / "templates" / "tela" / "tela-video-ref2va.json")
                         .read_text(encoding="utf-8"))
        inputs = tpl["1"]["inputs"]
        c = cap.compute_capabilities("tela", template_inputs=inputs)["capabilities"]
        # 包内 Ref2VA 模板已有 pins / keyframe_until：这是原生时间码钉帧，
        # 但构建期必须把 native_keyframe 编译成实际帧号，不能只留空槽。
        self.assertTrue(c["image_keyframe"]["available"])
        self.assertTrue(c["image_keyframe"]["allowed"])
        self.assertIn("timecode", c["image_keyframe"]["provider"].lower())
        self.assertEqual(c["image_keyframe"]["evidence_level"], "template_slot")
        self.assertTrue(c["frame_reference_chain"]["available"])       # 模板有 ref_image_N
        self.assertTrue(c["frame_reference_chain"]["allowed"])         # 显式 runtime_refs 允许
        self.assertIn("runtime_refs", c["frame_reference_chain"]["reason"])
        self.assertFalse(c["native_av_latent_continuation"]["available"])
        self.assertTrue(c["window_latent_carry"]["allowed"])           # 单次长视频内窗口携带
        self.assertTrue(c["window_latent_carry"]["available"])
        self.assertIn("同一个 Tela 长视频任务内部", c["window_latent_carry"]["reason"])
        self.assertIn("不是跨 Run", c["window_latent_carry"]["reason"])
        self.assertTrue(c["audio_continuation"]["available"])

    def test_tela_without_frame_slots_is_runner_accepts_only(self):
        tpl = json.loads((REPO / "templates" / "tela" / "tela-video-ref2va.json")
                         .read_text(encoding="utf-8"))
        inputs = dict(tpl["1"]["inputs"])
        inputs.pop("pins", None)
        inputs.pop("keyframe_until", None)
        c = cap.compute_capabilities("tela", template_inputs=inputs)["capabilities"]
        self.assertFalse(c["image_keyframe"]["available"])
        self.assertEqual(c["image_keyframe"]["evidence_level"], "runner_accepts_only")


class RequestCheckTests(unittest.TestCase):
    def setUp(self):
        self.contract = cap.compute_capabilities("comfyui", graph=ref2va_graph())

    def test_unavailable_request_is_an_error_and_names_the_forbidden_substitutes(self):
        notices = cap.check_request(["native_av_latent_continuation"], self.contract)
        self.assertEqual(len(notices), 1)
        n = notices[0]
        self.assertEqual(n["code"], "CONTINUITY_CAPABILITY_UNAVAILABLE")
        self.assertEqual(n["level"], "error")
        self.assertIn("frame_reference_chain", n["message"])
        self.assertIn("window_latent_carry", n["message"])

    def test_explicit_runtime_ref_request_passes(self):
        notices = cap.check_request(["frame_reference_chain"], self.contract)
        self.assertEqual(notices[0]["code"], "CONTINUITY_CAPABILITY_AVAILABLE")
        self.assertEqual(notices[0]["level"], "info")

    def test_unknown_capability_is_rejected(self):
        notices = cap.check_request(["latent_teleport"], self.contract)
        self.assertEqual(notices[0]["code"], "CONTINUITY_CAPABILITY_UNKNOWN")

    def test_available_and_allowed_request_passes(self):
        notices = cap.check_request(["audio_continuation"], self.contract)
        self.assertEqual(notices[0]["code"], "CONTINUITY_CAPABILITY_AVAILABLE")
        self.assertEqual(notices[0]["level"], "info")

    def test_no_silent_substitution_when_request_is_denied(self):
        """请求被拒时不得改口说「已用更弱的能力代替」。"""
        notices = cap.check_request(["native_av_latent_continuation"], self.contract)
        self.assertNotIn("已改用", notices[0]["message"])
        self.assertNotIn("已降级为 frame_reference_chain", notices[0]["message"])


if __name__ == "__main__":
    unittest.main()
