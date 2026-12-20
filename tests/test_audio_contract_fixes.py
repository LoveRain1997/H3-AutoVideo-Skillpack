"""Regression tests for unified dual-track audio facts and receipt migration."""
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


class ReceiptMigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "prompts").mkdir()
        self.prompt = self.root / "prompts/seg01.md"
        self.prompt.write_text("H3\n\n[SEG01] test prompt\n", encoding="utf-8")
        digest = hashlib.sha256(self.prompt.read_bytes()).hexdigest()
        self.basis = {
            "route": "dance", "basis_sha256": "basis1", "prompt_sha256": "prompt1",
            "review_targets": {"prompts/seg01.md": digest},
            "review_receipt_path": "task/prompt-audit.md",
            "inputs": [{"path": "task/art-direction.json", "state": "PRESENT"}],
            "basis_components": {
                "design_sha256": "design1", "review_rules_sha256": "rules1",
                "request_format_sha256": "format1", "review_policy_sha256": "policy1",
            },
            "dance_review": {"shots": []},
        }
        rc.init_audit(self.root, self.basis)
        self.audit_path = self.root / "task/prompt-audit.md"
        # Mark an existing review PASS so migration behavior is observable.
        text = self.audit_path.read_text(encoding="utf-8")
        text = text.replace("G2 结论：NOT_RUN", "G2 结论：PASS").replace("G3 结论：NOT_RUN", "G3 结论：PASS")
        lines = []
        for line in text.splitlines():
            if line.startswith("审核批次："):
                row = json.loads(line.split("：", 1)[1])
                if row["files"]:
                    row["status"] = "PASS"
                line = "审核批次：" + json.dumps(row, ensure_ascii=False)
            lines.append(line)
        self.audit_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_mechanical_format_change_migrates_without_touching_verdicts(self):
        basis = copy.deepcopy(self.basis)
        basis["basis_components"]["request_format_sha256"] = "format2"
        result = rc.sync_pending(self.root, basis)
        self.assertFalse(result["design_changed"])
        self.assertTrue(result["request_format_changed"])
        self.assertIn("review_request_format_contract", result["mechanical_migrations"])
        text = self.audit_path.read_text(encoding="utf-8")
        self.assertIn("请求包格式 SHA256：format2", text)
        self.assertIn("G2 结论：PASS", text)
        self.assertIn("G3 结论：PASS", text)
        self.assertIn('"status": "PASS"', text)

    def test_rebuilt_packet_serialization_migrates_pointer_only(self):
        request = self.root / "task/prompt-review-request.md"
        request.write_bytes(b'{"role":"x"}\n')
        old_hash = hashlib.sha256(request.read_bytes()).hexdigest()
        text = self.audit_path.read_text(encoding="utf-8")
        text = text.replace("评审请求 SHA256：" + ("NOT_RUN" if "评审请求 SHA256：NOT_RUN" in text else ""),
                            "评审请求 SHA256：" + old_hash)
        # Normalize whatever init wrote.
        lines = []
        for line in text.splitlines():
            if line.startswith("评审请求 SHA256："):
                line = "评审请求 SHA256：" + old_hash
            lines.append(line)
        self.audit_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        request.write_bytes(b'{"role":"x"}\n\n')
        new_hash = hashlib.sha256(request.read_bytes()).hexdigest()
        with mock.patch.object(rc, "verify_packet", return_value=None):
            result = rc.sync_pending(self.root, copy.deepcopy(self.basis))
        self.assertIn("review_request_serialization", result["mechanical_migrations"])
        text = self.audit_path.read_text(encoding="utf-8")
        self.assertIn("评审请求 SHA256：" + new_hash, text)
        self.assertIn("G2 结论：PASS", text)
        self.assertIn('"status": "PASS"', text)

    def test_unverified_packet_change_is_not_migrated(self):
        request = self.root / "task/prompt-review-request.md"
        request.write_bytes(b'{"role":"x"}\n')
        old_hash = hashlib.sha256(request.read_bytes()).hexdigest()
        lines = []
        for line in self.audit_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("评审请求 SHA256："):
                line = "评审请求 SHA256：" + old_hash
            lines.append(line)
        self.audit_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        request.write_bytes(b'{"role":"TAMPERED"}\n')
        with mock.patch.object(rc, "verify_packet", side_effect=ValueError("bad packet")):
            result = rc.sync_pending(self.root, copy.deepcopy(self.basis))
        self.assertNotIn("review_request_serialization", result["mechanical_migrations"])
        self.assertIn("评审请求 SHA256：" + old_hash, self.audit_path.read_text(encoding="utf-8"))

    def test_design_content_change_invalidates_review(self):
        basis = copy.deepcopy(self.basis)
        basis["basis_sha256"] = "basis2"
        basis["basis_components"]["design_sha256"] = "design2"
        result = rc.sync_pending(self.root, basis)
        self.assertTrue(result["design_changed"])
        text = self.audit_path.read_text(encoding="utf-8")
        self.assertIn("G1 结论：NOT_RUN", text)
        self.assertIn("G2 结论：NOT_RUN", text)
        self.assertIn("G3 结论：NOT_RUN", text)
        self.assertIn('"status": "NOT_RUN"', text)
        self.assertTrue(result["invalidated"])
        self.assertEqual(result["invalidated"][0]["reason"], "design_or_material_changed")

    def test_review_rule_change_invalidates_review_with_reason(self):
        basis = copy.deepcopy(self.basis)
        basis["basis_sha256"] = "basis2"
        basis["basis_components"]["review_rules_sha256"] = "rules2"
        result = rc.sync_pending(self.root, basis)
        self.assertTrue(result["review_rules_changed"])
        self.assertFalse(result["design_changed"])
        self.assertIn("G2 结论：NOT_RUN", self.audit_path.read_text(encoding="utf-8"))
        self.assertEqual(result["invalidated"][0]["reason"], "review_rules_changed")

    def test_legacy_receipt_without_components_fails_closed(self):
        text = self.audit_path.read_text(encoding="utf-8")
        text = "\n".join(line for line in text.splitlines()
                         if not line.startswith(("设计依据 SHA256：", "审核规则 SHA256：", "请求包格式 SHA256："))) + "\n"
        self.audit_path.write_text(text, encoding="utf-8")
        basis = copy.deepcopy(self.basis)
        basis["basis_sha256"] = "basis2"
        result = rc.sync_pending(self.root, basis)
        self.assertTrue(result["design_changed"])
        self.assertIn("G2 结论：NOT_RUN", self.audit_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()