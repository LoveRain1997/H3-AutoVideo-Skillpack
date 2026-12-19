import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "dance-quality-system"))
import director_intent as di


class DirectorIntentContract(unittest.TestCase):
    def test_open_contract_custom_mixed_style(self):
        plan = {
            "director_intent": {
                "schema": "director-intent/v1",
                "task_type": "drama",
                "creative_goal": {"audience": "festival", "experience": "unease"},
                "style_brief": {"visual_style": "handheld black-and-white with one color accent"},
                "rhythm": {"strategy": "staged-silence", "intentional_pauses": "long"},
                "review_focus": ["silence must carry tension"],
                "custom_future_field": {"anything": "allowed"},
            }
        }
        resolved = di.resolve_for_plan(plan)
        self.assertTrue(resolved["declared"])
        self.assertEqual(resolved["source"], "director_intent")
        self.assertEqual(resolved["strategy"], "staged-silence")
        self.assertEqual(resolved["review_focus"], ["silence must carry tension"])
        self.assertEqual(len(resolved["intent_sha256"]), 64)
        self.assertEqual(resolved["intent"]["custom_future_field"], {"anything": "allowed"})

    def test_no_declared_decision_is_not_defaulted(self):
        for plan in ({}, {"episode_engine": {}}, {"episode_engine": {"format": "vertical"}}):
            resolved = di.resolve_for_plan(plan)
            self.assertFalse(resolved["declared"])
            self.assertEqual(resolved["source"], "undeclared")
            self.assertEqual(resolved["strategy"], di.UNDECLARED_STRATEGY)
            self.assertIsNone(resolved["intent"])
        self.assertEqual(di.resolve_for_plan({})["intent_sha256"],
                         di.resolve_for_plan({"episode_engine": {}})["intent_sha256"])

    def test_fingerprint_tracks_intent_changes(self):
        first = di.resolve_for_plan({"episode_engine": {"style_brief": "表演克制"}})
        second = di.resolve_for_plan({"episode_engine": {"style_brief": "表演外放"}})
        self.assertTrue(first["declared"])
        self.assertEqual(first["source"], "legacy_fields")
        self.assertNotEqual(first["intent_sha256"], second["intent_sha256"])
        explicit = di.resolve_for_plan({
            "episode_engine": {"style_brief": "表演克制"},
            "director_intent": {
                "schema": "director-intent/v1", "task_type": "drama",
                "creative_goal": "test", "style_brief": "表演克制",
                "rhythm": {"strategy": "payoff"},
            },
        })
        self.assertEqual(explicit["source"], "director_intent")
        self.assertNotEqual(first["intent_sha256"], explicit["intent_sha256"])

    def test_malformed_intent_rejected(self):
        with self.assertRaises(ValueError):
            di.resolve_for_plan({"director_intent": {"schema": "director-intent/v1", "task_type": "drama"}})
        with self.assertRaises(ValueError):
            di.resolve_for_plan({"director_intent": {"schema": "other/v1", "task_type": "drama",
                                                     "creative_goal": "x", "style_brief": "y"}})
        with self.assertRaises(ValueError):
            di.resolve_for_plan({"director_intent": {
                "schema": "director-intent/v1", "task_type": "drama",
                "creative_goal": "x", "style_brief": "y", "rhythm": "fast"}})

    def test_other_routes_legacy_resolution(self):
        dance = di.resolve_for_plan({"visual_thesis": "light through water", "editing_grammar": "long takes"},
                                    "dance")
        self.assertTrue(dance["declared"])
        self.assertEqual(dance["source"], "legacy_fields")
        self.assertIn("visual_thesis", dance["intent"]["style_brief"])
        galgame = di.resolve_for_plan({
            "constraints": {"visual_style": "soft pastel", "aspect": "16:9"},
            "source": {"title": "demo", "adaptation_policy": "light_vn"},
        }, "galgame")
        self.assertTrue(galgame["declared"])
        self.assertEqual(galgame["intent"]["style_brief"]["visual_style"], "soft pastel")
        self.assertEqual(galgame["intent"]["style_brief"]["adaptation_policy"], "light_vn")
        motion = di.resolve_for_plan({"schema_version": "transfer-plan/v1"}, "motion_transfer")
        self.assertFalse(motion["declared"])
        self.assertEqual(motion["strategy"], "undecided")

    def test_schemas_expose_optional_director_intent(self):
        for name in ("drama-plan-v2.schema.json", "art-direction-v1.schema.json",
                     "transfer-plan-v1.schema.json", "motion-sequence-v1.schema.json",
                     "galgame-story-master-v1.schema.json"):
            schema = json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))
            self.assertIn("director_intent", schema["properties"], name)
        contract = json.loads((ROOT / "schemas/director-intent-v1.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(contract["properties"]["schema"]["const"], "director-intent/v1")
        def has_enum(obj):
            if isinstance(obj, dict):
                return "enum" in obj or any(has_enum(v) for v in obj.values())
            if isinstance(obj, list):
                return any(has_enum(v) for v in obj)
            return False
        for key in ("rhythm", "style_brief", "task_type"):
            self.assertFalse(has_enum(contract["properties"][key]), key)

    def test_resolution_standalone_and_project(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "task/drama").mkdir(parents=True)
            (root / "task/drama/drama-plan.json").write_text(json.dumps({
                "episode_engine": {"rhythm_preference": "suspense-slow", "style_brief": "悬疑累积"},
            }, ensure_ascii=False), encoding="utf-8")
            resolved = di.resolve_for_project(root, "drama")
            self.assertTrue(resolved["declared"])
            self.assertEqual(resolved["strategy"], "suspense-slow")
            inline = di.resolve_inline({
                "schema": "director-intent/v1", "task_type": "dance",
                "creative_goal": "g", "style_brief": "classical fusion",
                "rhythm": {"strategy": "rubato"},
            })
            self.assertEqual(inline["route"], "dance")
            self.assertEqual(inline["strategy"], "rubato")

    def test_audit_basis_binds_director_intent(self):
        import check_deliverables as cd
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "task/drama").mkdir(parents=True)
            (root / "prompts").mkdir()
            plan = root / "task/drama/drama-plan.json"
            plan.write_text(json.dumps({"episode_engine": {"style_brief": "版本A"}}), encoding="utf-8")
            (root / "prompts/job01.md").write_text("same prompt", encoding="utf-8")
            first = cd.audit_basis(root, "drama")
            plan.write_text(json.dumps({"episode_engine": {"style_brief": "版本B"}}), encoding="utf-8")
            second = cd.audit_basis(root, "drama")
            self.assertEqual(first["prompt_sha256"], second["prompt_sha256"])
            self.assertNotEqual(first["director_intent_sha256"], second["director_intent_sha256"])
            self.assertNotEqual(first["basis_sha256"], second["basis_sha256"])

    def test_review_request_includes_intent_contract(self):
        import build_review_request as brr
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "task/drama").mkdir(parents=True)
            (root / "task/drama/drama-plan.json").write_text(json.dumps({
                "episode_engine": {"style_brief": "悬疑慢热"},
                "director_intent": {
                    "schema": "director-intent/v1", "task_type": "drama",
                    "creative_goal": "suspense", "style_brief": "慢热悬疑",
                    "rhythm": {"strategy": "slow-burn-suspense"},
                    "review_focus": ["伏笔累积"],
                },
            }, ensure_ascii=False), encoding="utf-8")
            text = brr.compose(root, "drama")
            self.assertIn("导演意图与风格契约", text)
            self.assertIn("slow-burn-suspense", text)
            self.assertIn("伏笔累积", text)
            self.assertIn("L0", text)


if __name__ == "__main__":
    unittest.main()