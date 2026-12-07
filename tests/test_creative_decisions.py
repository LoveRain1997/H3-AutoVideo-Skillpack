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
                    "decision": "not_use",
                    "type": "hard_cut",
                    "reason": "新乐句开始，动作重置比硬接更诚实",
                    "camera_relation": "reset",
                    "continuity_reference": ["none"],
                },
                "addguide": {"decision": "use", "reason": "歌词跨段，乐句连续，需要引导帧"},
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
        "summary": {"use": 5, "not_use": 4, "unsupported": 0, "needs_user_confirmation": 0},
    }


class CreativeDecisionCheck(unittest.TestCase):
    def assert_error(self, doc: dict, needle: str, project: dict | None = None) -> None:
        errs = ccd.check(doc, project or PROJECT)
        self.assertTrue(any(needle in e for e in errs), f"expected {needle!r} in {errs}")

    def test_valid_record_passes(self):
        self.assertEqual(ccd.check(base_doc(), PROJECT), [])

    def test_not_use_without_reason_is_rejected(self):
        doc = base_doc()
        doc["boundaries"][1]["transition"]["reason"] = "n/a"
        self.assert_error(doc, "reason missing or placeholder")

    def test_missing_family_is_rejected(self):
        doc = base_doc()
        del doc["lora"]
        self.assert_error(doc, "FAMILY-MISSING: lora")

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
                "addguide": {"decision": "use", "reason": "乐句连续需要引导帧"},
            }
            for n in range(1, 5)
        ]
        doc["reference_frames"] = [
            {"segment": f"S{n:02d}", "purpose": "addguide_guide", "source": "workflow_guide_video",
             "decision": "use", "reason": "引导帧"} for n in range(2, 6)
        ]
        doc["summary"] = {"use": 9, "not_use": 6, "unsupported": 0, "needs_user_confirmation": 0}
        self.assert_error(doc, "ADDGUIDE-BUDGET", {"scenes": scenes})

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
