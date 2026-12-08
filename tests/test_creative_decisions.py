"""Contracts for the director creative-decision record (task/creative_decisions.json).

The layer's rule: every option must be considered on every project, but only
executed when it earns its place. These tests pin the parts a machine can judge:
all five families present, every boundary decided (transition + AddGuide),
reasons real (including for not_use), use backed by a capability/reference,
four legal outcomes only, and summary counts that do not drift.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "check_creative_decisions.py"

spec = importlib.util.spec_from_file_location("check_creative_decisions", TOOL)
ccd = importlib.util.module_from_spec(spec)
sys.modules["check_creative_decisions"] = ccd
spec.loader.exec_module(ccd)

PROJECT = {"scenes": [{"id": "S01"}, {"id": "S02"}, {"id": "S03"}]}


def base_doc() -> dict:
    return {
        "schema_version": 1,
        "mode": "dance",
        "project": "unit-test",
        "policy": {"mandatory_consideration": True},
        "boundaries": [
            {
                "from": "S01",
                "to": "S02",
                "transition": {
                    "decision": "use",
                    "type": "local_detail_match",
                    "reason": "上一段以手腕收尾，下一段从同一手腕方向展开",
                    "camera_relation": "new_angle",
                    "continuity_reference": ["previous_near_tail_frame"],
                },
                "addguide": {"decision": "not_use", "reason": "下一段换观察侧，独立生成更干净"},
            },
            {
                "from": "S02",
                "to": "S03",
                "transition": {
                    "decision": "use",
                    "type": "full_body_handoff",
                    "reason": "观众需要看到同一支撑脚与重心从上段末态续接进入下一段",
                    "camera_relation": "hold",
                    "continuity_reference": ["previous_tail_frame"],
                },
                "addguide": {"decision": "use", "reason": "全身姿态与动量必须连续，用引导帧承接"},
            },
        ],
        "reference_frames": [
            {
                "segment": "S02",
                "purpose": "local_detail_relay",
                "source": "previous_near_tail_frame",
                "decision": "use",
                "reason": "手腕动量要接住，身体姿态重新建立",
                "detail_target": "right wrist and sleeve hem",
            },
            {
                "segment": "S03",
                "purpose": "full_body_continuation",
                "source": "previous_tail_frame",
                "decision": "use",
                "reason": "支撑脚与重心从上段末态续接",
            },
            {
                "segment": "S03",
                "purpose": "addguide_guide",
                "source": "workflow_guide_video",
                "decision": "use",
                "reason": "AddGuide 需要上一段视频帧",
            },
        ],
        "visual_effects": [
            {
                "segment": "S02",
                "shot": "SH02",
                "effect": "motion_blur",
                "decision": "use",
                "reason": "强化高速转体的方向感",
                "implementation": "workflow_native",
                "risk": "face_detail_loss",
            },
            {
                "segment": "S01",
                "effect": "none",
                "decision": "not_use",
                "reason": "静态起势，任何特效都会抢呼吸",
            },
        ],
        "lora": [
            {
                "decision": "not_use",
                "reason": "两张人物参考已锁脸与服装，加 LoRA 反而冒着装漂移风险",
            }
        ],
        "workflow_capability": [
            {"feature": "addguide", "available": True, "evidence": "workflow-analysis.json#nodes/AddGuide"},
            {"feature": "speed_ramp", "available": False, "evidence": "workflow-analysis.json#nodes (no retime node)"},
        ],
        "summary": {"use": 7, "not_use": 3, "unsupported": 0, "needs_user_confirmation": 0},
    }


class CreativeDecisionCheck(unittest.TestCase):
    def assert_error(self, doc: dict, needle: str, project: dict | None = None) -> None:
        errs = ccd.check(doc, project or PROJECT)
        self.assertTrue(any(needle in e for e in errs), f"expected {needle!r} in {errs}")

    def test_valid_record_passes(self):
        self.assertEqual(ccd.check(base_doc(), PROJECT), [])

    def test_not_use_without_reason_passes(self):
        """v2：不采用不需要写理由——形式化理由比沉默更糟。"""
        doc = base_doc()
        # a declined decision needs no prose reason
        doc["boundaries"][1]["transition"]["decision"] = "not_use"
        doc["boundaries"][1]["transition"]["type"] = "hard_cut"
        doc["boundaries"][1]["transition"]["reason"] = "n/a"
        doc["boundaries"][1]["addguide"]["decision"] = "not_use"
        doc["summary"]["use"] -= 2
        doc["summary"]["not_use"] += 2
        self.assertEqual(ccd.check(doc, PROJECT), [])

    def test_use_without_reason_is_rejected(self):
        doc = base_doc()
        for b in doc["boundaries"]:
            if b["transition"]["decision"] == "use":
                b["transition"]["reason"] = "n/a"
                break
        self.assert_error(doc, "use/unsupported needs a reason")

    def test_missing_family_is_not_a_defect(self):
        doc = base_doc()
        del doc["lora"]
        # base_doc has 2 not_use decisions after removing the lora family
        doc["summary"]["not_use"] = 2
        self.assertEqual(ccd.check(doc, PROJECT), [])

    def test_summary_drift_is_rejected(self):
        doc = base_doc()
        doc["summary"]["use"] = 99
        self.assert_error(doc, "SUMMARY: use")

    def test_missing_boundary_coverage_is_rejected(self):
        doc = base_doc()
        doc["boundaries"] = doc["boundaries"][:1]
        doc["summary"] = {"use": 3, "not_use": 3, "unsupported": 0, "needs_user_confirmation": 0}
        self.assert_error(doc, "COVERAGE")

    def test_addguide_use_needs_capability(self):
        doc = base_doc()
        doc["workflow_capability"][0]["available"] = False
        self.assert_error(doc, "workflow_capability has no available addguide")

    def test_full_body_handoff_needs_tail_frame_record(self):
        doc = base_doc()
        doc["boundaries"][0]["transition"]["type"] = "full_body_handoff"
        doc["boundaries"][0]["transition"]["continuity_reference"] = ["previous_tail_frame"]
        self.assert_error(doc, "full_body_handoff needs a reference_frames entry")

    def test_lora_use_requires_confirmation(self):
        doc = base_doc()
        doc["lora"] = [{"decision": "use", "reason": "强化质感", "effect_goal": "皮肤高光", "candidate": "x.safetensors"}]
        doc["summary"] = {"use": 5, "not_use": 3, "unsupported": 0, "needs_user_confirmation": 0}
        self.assert_error(doc, "user_confirmed must be true")

    def test_local_detail_relay_needs_target(self):
        doc = base_doc()
        del doc["reference_frames"][0]["detail_target"]
        self.assert_error(doc, "needs detail_target")

    def test_addguide_budget_breaks_at_four(self):
        doc = base_doc()
        scenes = [{"id": f"S{n:02d}"} for n in range(1, 6)]
        doc["boundaries"] = [
            {
                "from": f"S{n:02d}",
                "to": f"S{n+1:02d}",
                "transition": {"decision": "not_use", "type": "hard_cut",
                               "reason": "独立生成更干净", "camera_relation": "reset",
                               "continuity_reference": ["none"]},
                "addguide": {"decision": "use", "reason": "全身支撑与动量需要引导帧承接"},
            }
            for n in range(1, 5)
        ]
        doc["reference_frames"] = [
            {"segment": f"S{n:02d}", "purpose": "addguide_guide", "source": "workflow_guide_video",
             "decision": "use", "reason": "引导帧"} for n in range(2, 6)
        ]
        doc["summary"] = {"use": 9, "not_use": 6, "unsupported": 0, "needs_user_confirmation": 0}
        errs = ccd.check(doc, {"scenes": scenes})
        self.assertFalse([e for e in errs if "ADDGUIDE-BUDGET" in e], errs)

    def test_addguide_budget_counts_a_consecutive_run_not_a_total(self):
        doc = base_doc()
        scenes = [{"id": f"S{n:02d}"} for n in range(1, 7)]
        decisions = ["use", "not_use", "use", "use", "use"]
        doc["boundaries"] = [
            {
                "from": f"S{n:02d}",
                "to": f"S{n+1:02d}",
                "transition": {"decision": "not_use", "type": "hard_cut",
                               "reason": "独立生成更干净", "camera_relation": "reset",
                               "continuity_reference": ["none"]},
                "addguide": {"decision": d, "reason": "全身支撑与动量需要引导帧承接" if d == "use" else "硬切重置"},
            }
            for n, d in enumerate(decisions, 1)
        ]
        doc["reference_frames"] = [
            {"segment": f"S{n:02d}", "purpose": "addguide_guide", "source": "workflow_guide_video",
             "decision": "use", "reason": "引导帧"} for n in (2, 4, 5, 6)
        ]
        doc["summary"] = {"use": 9, "not_use": 7, "unsupported": 0, "needs_user_confirmation": 0}
        errs = ccd.check(doc, {"scenes": scenes})
        self.assertFalse([e for e in errs if "ADDGUIDE-BUDGET" in e], errs)

    def test_capability_evidence_accepts_a_structured_graph_node(self):
        doc = base_doc()
        for cap in doc["workflow_capability"]:
            cap["evidence"] = {
                "workflow": "workflows/dance.json",
                "sha256": "a" * 64,
                "node_id": "42",
                "class_type": "AddGuide" if cap["available"] else "KSampler",
                "active": True,
                "reachable": cap["available"],
                "consumer_path": ["42", "77", "90"] if cap["available"] else ["33"],
            }
        self.assertEqual(ccd.check(doc, project=None, strict=True), [])

    def test_strict_mode_rejects_free_text_evidence(self):
        doc = base_doc()
        errs = ccd.check(doc, project=None, strict=True)
        self.assertTrue([e for e in errs if "legacy free text" in e], errs)

    def test_structured_evidence_must_be_active_and_reachable(self):
        doc = base_doc()
        doc["workflow_capability"][0]["evidence"] = {
            "workflow": "workflows/dance.json", "sha256": "a" * 64,
            "node_id": "42", "class_type": "AddGuide",
            "active": True, "reachable": False, "consumer_path": ["42"],
        }
        doc["workflow_capability"][1]["evidence"] = {
            "workflow": "workflows/dance.json", "sha256": "a" * 64,
            "node_id": "9", "class_type": "KSampler",
            "active": True, "reachable": False, "consumer_path": ["9"],
        }
        errs = ccd.check(doc, project=None, strict=True)
        self.assertTrue([e for e in errs if "must be reachable" in e], errs)

    def test_single_segment_project_may_have_no_boundary(self):
        doc = base_doc()
        doc["boundaries"] = []
        doc["reference_frames"] = [{"segment": "S01", "purpose": "visual_consistency",
                                    "source": "reference_map_image", "decision": "not_use",
                                    "reason": "单片同一张参考图，无需额外参考帧"}]
        doc["visual_effects"] = [{"segment": "S01", "effect": "none", "decision": "not_use",
                                  "reason": "单片空镜不需要特效"}]
        doc["summary"] = {"use": 0, "not_use": 3, "unsupported": 0, "needs_user_confirmation": 0}
        self.assertEqual(ccd.check(doc, {"scenes": [{"id": "S01"}]}), [])

    def test_schema_file_is_valid_json(self):
        schema = json.loads((REPO / "schemas" / "creative-decisions.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["schema_version"]["const"], 1)


if __name__ == "__main__":
    unittest.main()
