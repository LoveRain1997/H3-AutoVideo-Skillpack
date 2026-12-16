"""DICI 业务发现链路：每条业务线都能找到入口、执行与交付能力。

这不是创作质量测试；它只验证能力目录的语义和解析结果没有把业务线导向
错误的实现，例如把 Galgame 运行时误登记成视频生成。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools import capability_engine as ce  # noqa: E402


BUSINESS_CHAINS = {
    "story": [
        "creative.story_development",
    ],
    "dance": [
        "project.intent_route",
        "creative.director_plan_dance",
        "creative.dance_choreography",
        "creative.camera_design",
        "creative.music_analysis",
        "reference.authority_mapping",
        "review.h3_prompt",
        "model.route_selection",
        "execution.config_generate",
        "execution.video_generation",
        "post.merge",
        "review.deliverables",
    ],
    "drama": [
        "project.intent_route",
        "creative.director_plan_drama",
        "creative.story_to_assets",
        "visual.asset_inventory",
        "reference.authority_mapping",
        "review.h3_prompt",
        "model.route_selection",
        "execution.config_generate",
        "execution.video_generation",
        "post.merge",
        "review.deliverables",
    ],
    "motion_transfer": [
        "project.intent_route",
        "creative.video_reverse",
        "creative.segment_planning",
        "reference.authority_mapping",
        "model.route_selection",
        "execution.config_generate",
        "execution.video_generation",
        "post.merge",
    ],
    "galgame": [
        "project.intent_route",
        "creative.director_plan_galgame",
        "visual.asset_inventory",
        "execution.galgame_runtime",
    ],
    "image_only": [
        "project.intent_route",
        "visual.asset_inventory",
        "visual.identity_anchor",
        "visual.image_generation",
        "review.asset_chain",
    ],
    "creative_os": [
        "project.route_domains",
    ],
    "opening_hero": [
        "visual.opening_hero_keyframe",
        "video.condition.first_frame",
    ],
}


def request_doc(business: str, capabilities: list[str]) -> dict:
    return {
        "schema": "capability-request/v1",
        "project_id": f"selfcheck-{business}",
        "requests": [
            {
                "request_id": f"{business}-{index:02d}",
                "capability_id": capability_id,
                "necessity": "hard",
            }
            for index, capability_id in enumerate(capabilities, start=1)
        ],
    }


class BusinessDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.catalog = ce.load_catalog()

    def test_every_business_chain_has_no_blocked_or_unknown_capability(self):
        for business, capabilities in BUSINESS_CHAINS.items():
            with self.subTest(business=business):
                result = ce.resolve(
                    request_doc(business, capabilities), self.catalog,
                    engine="tela",
                    continuity={"capabilities": {"image_keyframe": {
                        "available": True, "allowed": True}}},
                )
                if business == "image_only":
                    # Exercise both sides of the paid-image authorization boundary in isolation.
                    from tools.capability_decision import digest
                    doc = request_doc(business, capabilities)
                    req = next(r for r in doc["requests"] if r["capability_id"] == "visual.image_generation")
                    row = next(r for r in result["requests"] if r["request_id"] == req["request_id"])
                    self.assertEqual(row["outcome"], "needs_confirmation")
                    self.assertTrue(result["summary"]["hard_blocked"])
                    with tempfile.TemporaryDirectory() as tmp:
                        path = Path(tmp) / "task/capability-authorizations.json"
                        path.parent.mkdir()
                        path.write_text(json.dumps({"schema": "capability-authorizations/v1",
                            "authorizations": [{"request_id": req["request_id"], "request_sha256": digest(req),
                                "implementation_id": row["selected"]["implementation_id"], "approved": True,
                                "user_confirmation": "synthetic offline unit-test fixture"}]}), encoding="utf8")
                        result = ce.resolve(doc, self.catalog, engine="tela", root=tmp)
                self.assertFalse(result["summary"]["hard_blocked"], result)
                for item in result["requests"]:
                    self.assertNotIn(item["outcome"], {"blocked", "unknown"}, item)
                    self.assertIsNotNone(item["selected"], item)

    def test_galgame_runtime_is_not_video_generation(self):
        index = ce.index_catalog(self.catalog)
        galgame_runtime = index["skills"]["galgame-runtime"]
        self.assertIn("execution.galgame_runtime", galgame_runtime["capabilities"])
        self.assertNotIn("execution.video_generation", galgame_runtime["capabilities"])

        result = ce.resolve(
            request_doc("galgame-runtime", ["execution.galgame_runtime"]),
            self.catalog,
        )
        item = result["requests"][0]
        self.assertEqual(item["outcome"], "satisfied")
        self.assertEqual(item["selected"]["provider"], "galgame_launcher.py")

    def test_doc_implementation_is_never_ready_execution(self):
        for implementation in self.catalog["implementations"]:
            if implementation["kind"] == "doc":
                self.assertNotEqual(
                    implementation["status"]["executable"],
                    "ready",
                    f"{implementation['id']} 是知识文档，不能冒充可执行实现",
                )

    def test_skill_implementation_provider_matches_registered_skill_path(self):
        index = ce.index_catalog(self.catalog)
        for implementation in self.catalog["implementations"]:
            if implementation["kind"] != "skill":
                continue
            skill = index["skills"].get(implementation["provider"])
            self.assertIsNotNone(skill, implementation["id"])
            self.assertEqual(implementation["path"], skill["path"], implementation["id"])


if __name__ == "__main__":
    unittest.main()
