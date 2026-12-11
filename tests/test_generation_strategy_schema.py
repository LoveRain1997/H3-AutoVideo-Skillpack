"""generation_strategy 字段：三份权威计划 schema 形状一致，四问与模式受约束。"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import jsonschema

REPO = Path(__file__).resolve().parents[1]

SCHEMAS = {
    "drama": (REPO / "schemas" / "drama-plan-v2.schema.json",
              lambda d: d["definitions"]["shot"]["properties"]["generation_strategy"]),
    "transfer": (REPO / "schemas" / "transfer-plan-v1.schema.json",
                 lambda d: d["properties"]["segments"]["items"]["properties"]
                 ["generation_strategy"]),
    "storyboard": (REPO / "dance-quality-system" / "schemas" / "storyboard.schema.json",
                   lambda d: d["$defs"]["shot"]["properties"]["generation_strategy"]),
}


def load(which: str) -> dict:
    path, getter = SCHEMAS[which]
    return getter(json.loads(path.read_text(encoding="utf-8")))


def valid_payload(**over) -> dict:
    payload = {
        "mode": "fl2va",
        "keyframes": {
            "first": {"source": "prev_last_frame", "owner": "drama-director"},
            "last": {"source": "asset", "asset_id": "A12", "owner": "drama-director"},
        },
        "motion_bridge": "chain",
        "rationale": {
            "visual_problem": "从门口到窗边的视线转移会断",
            "why_this_mode": "两端都有明确构图，需要锁首尾",
            "why_keyframes": "首帧承接上一镜末帧，末帧对齐下一镜起幅",
            "why_not_others": "Ref2VA 无法约束起止构图",
        },
    }
    payload.update(over)
    return payload


class GenerationStrategySchemaTests(unittest.TestCase):
    def test_all_three_schemas_carry_the_field(self):
        for which in SCHEMAS:
            with self.subTest(which=which):
                self.assertEqual(load(which)["required"][0], "mode")

    def test_definitions_are_identical(self):
        """三处内联定义必须逐字节一致，否则改一处忘两处。"""
        base = json.dumps(load("drama"), sort_keys=True, ensure_ascii=False)
        for which in ("transfer", "storyboard"):
            with self.subTest(which=which):
                self.assertEqual(
                    json.dumps(load(which), sort_keys=True, ensure_ascii=False), base)

    def test_valid_payload_passes(self):
        for which in SCHEMAS:
            with self.subTest(which=which):
                jsonschema.Draft202012Validator(load(which)).validate(valid_payload())

    def test_missing_fourth_question_is_rejected(self):
        bad = valid_payload()
        del bad["rationale"]["why_not_others"]
        for which in SCHEMAS:
            with self.subTest(which=which):
                with self.assertRaises(jsonschema.ValidationError):
                    jsonschema.Draft202012Validator(load(which)).validate(bad)

    def test_unknown_mode_is_rejected(self):
        for which in SCHEMAS:
            with self.subTest(which=which):
                with self.assertRaises(jsonschema.ValidationError):
                    jsonschema.Draft202012Validator(load(which)).validate(
                        valid_payload(mode="ref2v"))

    def test_keyframe_source_is_constrained(self):
        bad = valid_payload(keyframes={"first": {"source": "guess", "owner": "x"}})
        for which in SCHEMAS:
            with self.subTest(which=which):
                with self.assertRaises(jsonschema.ValidationError):
                    jsonschema.Draft202012Validator(load(which)).validate(bad)


if __name__ == "__main__":
    unittest.main()
