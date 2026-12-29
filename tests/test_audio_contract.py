"""Unified dual-track audio facts and receipt migration."""
import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import audio_binding as ab
import capability_decision as cd
import model_plan as mp
import review_coverage as rc


def _graph(mux_audio="300", ref_audio="301"):
    return {
        "92": {"class_type": "SaveVideo", "inputs": {"images": ["11", 0]}},
        "11": {"class_type": "CreateVideo", "inputs": {"images": ["10", 0], "audio": [mux_audio, 0]}},
        "10": {"class_type": "KSampler", "inputs": {
            "model": ["20", 0], "positive": ["30", 0], "latent_image": ["40", 0]}},
        "20": {"class_type": "UNETLoader", "inputs": {"unet_name": "custom.safetensors"}},
        "30": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {
            "ref_audios.ref_audio_0": [ref_audio, 0]}},
        "40": {"class_type": "EmptyLatentImage", "inputs": {}},
        "300": {"class_type": "LoadAudio", "inputs": {"audio": "mix.wav"}},
        "301": {"class_type": "LoadAudio", "inputs": {"audio": "drive.wav"}},
    }


DUAL_SCENE = {"id": "SEG01", "audio_file": "audio/mix.wav", "audio_driver_file": "audio/drive.wav"}
SINGLE_SCENE = {"id": "SEG01", "audio_file": "audio/mix.wav"}
DUAL_MAP = {
    "video_output": {"node": "92"},
    "audio_input": {"node": "300", "field": "audio"},
    "audio_driver_input": {"node": "301", "field": "audio"},
}


class UnifiedAudioContractTests(unittest.TestCase):
    def test_image_only_job_requires_mux_and_cannot_drive_from_audio(self):
        graph = _graph()
        graph["30"] = {"class_type": "MiniMaxH3ImageToVideo", "inputs": {}}
        graph["21"] = {"class_type": "MiniMaxH3MemoryEfficientSageAttentionPatch",
                       "inputs": {"model": ["20", 0]}}
        graph["10"]["inputs"]["model"] = ["21", 0]
        vm = {key: value for key, value in DUAL_MAP.items() if key != "audio_driver_input"}
        ctx = ab.resolve_audio_context(SINGLE_SCENE, vm, graph, "comfyui")
        self.assertTrue(ctx.reference_fact["not_applicable"])
        self.assertTrue(ctx.delivery_fact["available"])
        dual = ab.resolve_audio_context(DUAL_SCENE, DUAL_MAP, graph, "comfyui")
        self.assertFalse(dual.reference_fact["available"])
        graph["11"]["inputs"]["audio"] = ["301", 0]
        broken = ab.resolve_audio_context(SINGLE_SCENE, vm, graph, "comfyui")
        self.assertFalse(broken.delivery_fact["available"])

    def test_shared_audio_compiles_only_for_unambiguous_single_track(self):
        graph = _graph()
        graph["30"]["inputs"].clear()
        vm = {k: v for k, v in DUAL_MAP.items() if k != "audio_driver_input"}
        for scenes in ([], [SINGLE_SCENE, DUAL_SCENE], [SINGLE_SCENE, {}]):
            self.assertFalse(ab.bind_single_track(graph, vm, scenes))
        self.assertFalse(ab.bind_single_track(graph, DUAL_MAP, [SINGLE_SCENE]))
        self.assertTrue(ab.bind_single_track(graph, vm, [SINGLE_SCENE]))
        self.assertEqual(graph["30"]["inputs"]["ref_audios.ref_audio_0"], ["300", 0])
        self.assertFalse(ab.bind_single_track(graph, vm, [SINGLE_SCENE]))
        self.assertFalse(ab.bind_single_track(_graph(), vm, [SINGLE_SCENE]))
        self.assertEqual(ab.resolve_audio_context(SINGLE_SCENE, vm, graph, "comfyui").diagnostics("build", "SEG01"), [])

    def test_single_track_h3_passes(self):
        graph = _graph(mux_audio="300", ref_audio="300")
        ctx = ab.resolve_audio_context(SINGLE_SCENE, DUAL_MAP, graph, "comfyui")
        self.assertEqual(ctx.mode, "single_track")
        self.assertIs(ctx.reference_fact["available"], True)
        self.assertIs(ctx.delivery_fact["available"], True)
        self.assertEqual(ctx.diagnostics("build_config", "SEG01"), [])

    def test_correct_dual_track_passes(self):
        ctx = ab.resolve_audio_context(DUAL_SCENE, DUAL_MAP, _graph(), "comfyui")
        self.assertEqual(ctx.mode, "dual_track")
        self.assertIs(ctx.reference_fact["available"], True)
        self.assertIs(ctx.delivery_fact["available"], True)
        self.assertTrue(any("301" in e for e in ctx.reference_fact["evidence"]))
        self.assertTrue(any("300" in e for e in ctx.delivery_fact["evidence"]))

    def test_dual_track_same_node_is_blocked(self):
        vm = {**DUAL_MAP, "audio_input": {"node": "301", "field": "audio"}}
        ctx = ab.resolve_audio_context(DUAL_SCENE, vm, _graph(), "comfyui")
        self.assertIs(ctx.available(), False)
        diags = ctx.diagnostics("compiled_validation", "SEG01")
        self.assertTrue(any(d["code"] == "E_AUDIO_TRACKS_NOT_DISTINCT" for d in diags))

    def test_driver_correct_but_delivery_wired_to_driver_is_blocked_with_fields(self):
        graph = _graph(mux_audio="301", ref_audio="301")   # actual bad workflow
        discovery = ab.resolve_audio_context(DUAL_SCENE, DUAL_MAP, _graph(), "comfyui")
        compiled = ab.resolve_audio_context(DUAL_SCENE, DUAL_MAP, graph, "comfyui")
        self.assertIs(compiled.reference_fact["available"], True)
        self.assertIs(compiled.delivery_fact["available"], False)
        diags = compiled.diagnostics("compiled_validation", "SEG01", expected=discovery.to_dict())
        delivery = next(d for d in diags if d["code"] == "E_AUDIO_DELIVERY_BINDING")
        self.assertEqual(delivery["selected_mapping"], "audio_input")
        self.assertEqual(delivery["selected_node"], "300")
        self.assertEqual(delivery["expected_mapping"], "audio_input")
        self.assertEqual(delivery["expected_node"], "300")
        self.assertEqual(delivery["target_node"], "11")
        self.assertEqual(delivery["target_field"], "audio")
        self.assertIs(delivery["discovery_result"], True)
        self.assertIs(delivery["compiled_result"], False)
        self.assertEqual(delivery["root_cause"], "audio_delivery_wiring_mismatch")
        diff = ab.diff_context(discovery.to_dict(), compiled.to_dict())
        self.assertIn("delivery_fact", diff)
        self.assertEqual(diff["delivery_fact"]["available"],
                         {"discovery": True, "compiled": False})

    def test_scene_override_merges_top_map_and_blocks_partial_conflict(self):
        top = {"audio_input": {"node": "300", "field": "audio"},
               "audio_driver_input": {"node": "301", "field": "audio"}}
        image_only = {"image_input_slots": [{"node": "50", "field": "image"}]}
        merged = ab.merge_video_map(top, image_only)
        self.assertEqual(merged["audio_input"]["node"], "300")
        self.assertEqual(merged["audio_driver_input"]["node"], "301")
        # Override one audio slot to the driver node: merged effective map conflicts.
        conflict = ab.merge_video_map(top, {"audio_input": {"node": "301", "field": "audio"}})
        ctx = ab.resolve_audio_context(DUAL_SCENE, {**DUAL_MAP, **conflict}, _graph(), "comfyui")
        self.assertIs(ctx.available(), False)

    def test_workflow_native_custom_model_with_dual_track_passes(self):
        plan = {
            "schema": "model-plan/v1", "engine": "comfyui",
            "project_default": {"model_route": "workflow_native",
                                "checkpoint": "custom.safetensors",
                                "checkpoint_replacement": False, "reason": "user selected workflow"},
            "jobs": {"SEG01": {"model_route": "custom_model", "checkpoint": "custom.safetensors",
                               "loader": "UNETLoader", "reason": "local custom checkpoint"}},
        }
        self.assertEqual(mp.check_plan(plan, {"profiles": []}, engine="comfyui"), [])
        ctx = ab.resolve_audio_context(DUAL_SCENE, DUAL_MAP, _graph(), "comfyui")
        self.assertIs(ctx.available(), True)

    def test_sixteen_jobs_share_one_aggregated_binding_root_cause(self):
        graph = _graph(mux_audio="301", ref_audio="301")
        diags = []
        for i in range(1, 17):
            scene = {**DUAL_SCENE, "id": f"SEG{i:02d}"}
            ctx = ab.resolve_audio_context(scene, DUAL_MAP, graph, "comfyui")
            diags.extend(ctx.diagnostics("compiled_validation", scene["id"]))
        agg = ab.aggregate_diagnostics(diags)
        delivery = [d for d in agg if d["code"] == "E_AUDIO_DELIVERY_BINDING"]
        self.assertEqual(len(delivery), 1)
        self.assertEqual(delivery[0]["affected_count"], 16)
        self.assertEqual(delivery[0]["affected_scenes"][0], "SEG01")
        self.assertEqual(delivery[0]["affected_scenes"][-1], "SEG16")
        self.assertIsNone(delivery[0]["scene"])

    def test_graph_options_accepts_unified_context(self):
        ctx = ab.resolve_audio_context(DUAL_SCENE, DUAL_MAP, _graph(), "comfyui")
        opts = cd._graph_options(_graph(), "comfyui", DUAL_MAP, "10", audio_context=ctx)
        self.assertIs(opts["condition_bindings"]["audio_reference_binding"]["available"], True)
        self.assertIs(opts["condition_bindings"]["audio_delivery_binding"]["available"], True)


if __name__ == "__main__":
    unittest.main()
