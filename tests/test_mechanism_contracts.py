# -*- coding: utf-8 -*-
"""Acceptance tests for the four Seedance-derived mechanisms.

These verify the CONTRACT, not any model's artistic output.
"""
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
SCHEMA = REPO / "schemas" / "reference-map.schema.json"
EXAMPLE = REPO / "examples" / "multi-reference" / "reference-map.example.json"


class TestAssetRoleContract(unittest.TestCase):
    def test_schema_requires_assets(self):
        d = json.loads(SCHEMA.read_text(encoding="utf-8"))
        self.assertIn("references", d["required"])
        self.assertIn("assets", d["required"])
        a = d["properties"]["assets"]
        self.assertEqual(a["type"], "array")
        self.assertEqual(a.get("minItems"), 1)
        fields = a["items"]["required"]
        for f in ("label", "source", "controls", "preserve", "forbid", "scope"):
            self.assertIn(f, fields)

    def test_empty_assets_array_fails_minimal_schema_check(self):
        """A reference-map with empty assets must fail, enforced by real validation."""
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        assets_rule = schema["properties"]["assets"]
        example = json.loads(EXAMPLE.read_text(encoding="utf-8"))

        def check(doc):
            # Minimal but real validation of the root + assets contract
            # (stdlib only, mirrors the schema rules this repo relies on).
            errors = []
            for key in schema["required"]:
                if key not in doc:
                    errors.append("missing:" + key)
            arr = doc.get("assets")
            if arr is not None:
                if not isinstance(arr, list):
                    errors.append("assets:type")
                elif len(arr) < assets_rule.get("minItems", 0):
                    errors.append("assets:minItems")
                else:
                    req = assets_rule["items"]["required"]
                    for i, item in enumerate(arr):
                        if not isinstance(item, dict):
                            errors.append(f"assets[{i}]:type")
                            continue
                        for key in req:
                            if key not in item:
                                errors.append(f"assets[{i}]:missing:{key}")
            return errors

        self.assertEqual(check(example), [])
        empty = dict(example)
        empty["assets"] = []
        self.assertIn("assets:minItems", check(empty))
        no_assets = {k: v for k, v in example.items() if k != "assets"}
        self.assertIn("missing:assets", check(no_assets))
        missing_field = dict(example)
        missing_field["assets"] = [dict(example["assets"][0])]
        missing_field["assets"][0].pop("forbid")
        self.assertTrue(any("missing:forbid" in e for e in check(missing_field)))

    def test_example_has_assets_with_all_six_fields(self):
        d = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        self.assertTrue(d.get("assets"))
        self.assertTrue(d.get("references"))
        for a in d["assets"]:
            for f in ("label", "source", "controls", "preserve", "forbid", "scope"):
                self.assertIn(f, a)

    def test_skill_section_1_5_and_example_references_assets(self):
        t = (REPO / "skills/reference-mapper/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("## 1.5 素材职责表", t)
        for col in ("来源", "控制对象", "必须保留", "禁止继承", "生效范围"):
            self.assertIn(col, t)
        self.assertNotIn('"images": [', t)  # stale example removed

    def test_no_broken_shell_expanded_quotes(self):
        for rel in ("skills/reference-mapper/SKILL.md", "skills/video-reverse/SKILL.md"):
            t = (REPO / rel).read_text(encoding="utf-8")
            self.assertNotIn("按  写", t, rel)
            self.assertNotIn("规则是  下", t, rel)
            self.assertNotIn("\n> ，", t, rel)
            self.assertNotIn("\n>\n", t, rel)


class TestInheritanceAndAudit(unittest.TestCase):
    def test_inheritance_contract_is_single_authority(self):
        p = REPO / "references/reference-inheritance-contract.md"
        self.assertTrue(p.is_file())
        t = p.read_text(encoding="utf-8")
        for dim in ("structure", "choreography", "camera", "rhythm",
                    "performance", "style", "sound", "full_recreation"):
            self.assertIn(dim, t)
        for forbid in ("identity", "costume", "environment", "props", "music", "text"):
            self.assertIn(forbid, t)
        # two skills point at the one authority
        for rel in ("skills/reference-mapper/SKILL.md", "skills/video-reverse/SKILL.md"):
            self.assertIn("references/reference-inheritance-contract.md",
                          (REPO / rel).read_text(encoding="utf-8"))

    def test_contradiction_audit_referenced_by_three_routes(self):
        p = REPO / "references/contradiction-audit.md"
        self.assertTrue(p.is_file())
        t = p.read_text(encoding="utf-8")
        for cls in ("镜头语法", "动作与时间窗", "运镜与动作",
                    "参考图权限", "段间承接", "声音与内容"):
            self.assertIn(cls, t)
        for rel in ("skills/h3-camera-director/SKILL.md",
                    "skills/dance-director/SKILL.md",
                    "skills/drama-director/SKILL.md"):
            self.assertIn("references/contradiction-audit.md",
                          (REPO / rel).read_text(encoding="utf-8"), rel)


class TestBehaviorContract(unittest.TestCase):
    def test_cases_cover_ten_categories(self):
        import validate_behavior_cases as vc
        d = json.loads(vc.CASES.read_text(encoding="utf-8"))
        self.assertEqual(vc.validate(d), [])
        self.assertEqual(len(vc.REQUIRED_CATEGORIES), 10)

    def test_validator_is_reachable_from_unittest(self):
        import validate_behavior_cases as vc
        self.assertTrue(vc.CASES.is_file())


if __name__ == "__main__":
    unittest.main()
