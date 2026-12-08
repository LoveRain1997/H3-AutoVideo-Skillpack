# -*- coding: utf-8 -*-
"""The public quality protocol must be mechanically checkable, not just prose."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "core" / "schemas"
QUALITY = ROOT / "core" / "quality"

try:
    import jsonschema
except ImportError:  # pragma: no cover
    jsonschema = None


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate(name: str, doc: dict):
    return jsonschema.Draft7Validator(load(SCHEMAS / f"{name}.schema.json")).validate(doc)


CONTRACT = {
    "schema_version": "contract-result/v1",
    "route": "dance",
    "artifact": "dance-composition.json",
    "artifact_sha256": "0" * 64,
    "state": "CONTRACT_PASS",
    "checks": [{"check_id": "json_schema", "status": "PASS"}],
    "errors": 0,
    "notes": [],
    "facts": [{"fact_id": "motions", "value": 19}],
    "generated_by": "dance-quality-system/check_composition.py",
    "generated_at": "2026-12-08T12:00:00",
    "statement": "Contract and configuration only. No artistic-quality judgement was performed.",
}

REVIEW = {
    "schema_version": "review-report/v2",
    "review_id": "REV-001",
    "artifact_ref": "task/dance-composition.json",
    "artifact_hash": "a" * 64,
    "review_type": "plan",
    "reviewer_type": "independent_agent",
    "status": "APPROVE",
    "findings": [{"finding_id": "F-001", "severity": "minor", "dimension": "continuity",
                  "refs": ["SEG03"], "recommendation": "把入态 id 补上"}],
    "independence_basis": "critique context reloaded from source library",
    "review_session": {"creator_session": "creator-1", "reviewer_session": "reviewer-1",
                       "saw_self_review": False, "independence_level": "separate_context"},
    "scored": True,
    "score": {"value": 85.5, "scale": 100, "rubric_version": "review/v2", "threshold": 80},
    "reviewed_version": 1,
    "created_at": "2026-12-08T12:00:00",
}


@unittest.skipIf(jsonschema is None, "jsonschema 未安装")
class ProtocolSchemaTests(unittest.TestCase):
    def test_contract_result_sample_is_valid(self):
        validate("contract-result", CONTRACT)

    def test_contract_result_cannot_carry_a_score(self):
        bad = dict(CONTRACT, score=90)
        with self.assertRaises(jsonschema.ValidationError):
            validate("contract-result", bad)

    def test_contract_state_is_three_valued(self):
        for state in ("CONTRACT_PASS", "CONTRACT_BLOCKED", "CONTRACT_NOT_RUN"):
            validate("contract-result", dict(CONTRACT, state=state))
        with self.assertRaises(jsonschema.ValidationError):
            validate("contract-result", dict(CONTRACT, state="PASS"))

    def test_review_report_sample_is_valid(self):
        validate("review-report", REVIEW)

    def test_independent_agent_needs_an_audit_trail(self):
        bad = {k: v for k, v in REVIEW.items() if k != "review_session"}
        with self.assertRaises(jsonschema.ValidationError):
            validate("review-report", bad)

    def test_finding_needs_a_resolvable_ref(self):
        bad = dict(REVIEW, findings=[{"finding_id": "F-001", "severity": "major",
                                      "dimension": "continuity", "recommendation": "改"}])
        with self.assertRaises(jsonschema.ValidationError):
            validate("review-report", bad)

    def test_waived_is_not_approve_and_needs_a_waiver(self):
        waived = dict(REVIEW, status="WAIVED", reviewer_type="human",
                      waiver={"authorized_by": "user", "accepted_risk": True,
                              "reason": "开发阶段", "authorized_at": "2026-12-08"})
        validate("review-report", waived)
        with self.assertRaises(jsonschema.ValidationError):
            validate("review-report", {k: v for k, v in waived.items() if k != "waiver"})

    def test_unscored_is_a_state_not_a_pass(self):
        unscored = dict(REVIEW, status="UNSCORED", scored=False)
        unscored.pop("score")
        validate("review-report", unscored)


class QualityBarTests(unittest.TestCase):
    def test_every_route_declares_its_review_policy(self):
        bar = load(QUALITY / "quality-bar.json")
        self.assertEqual(bar["schema"], "quality-bar/v1")
        for route, item in bar["routes"].items():
            with self.subTest(route=route):
                self.assertTrue(item["blocker_policy"])
                self.assertTrue(item["rubric_path"])
                if item["delivery_threshold"] is None:
                    # unscored route: no numeric gate anywhere, the review's go/no-go stands alone
                    self.assertIsNone(item["scale"])
                else:
                    self.assertGreater(item["delivery_threshold"], 0)
                    self.assertLessEqual(item["delivery_threshold"], item["scale"])
                    self.assertTrue(item["rubric_version"])

    def test_dance_is_unscored_and_blocker_only(self):
        bar = load(QUALITY / "quality-bar.json")
        dance = bar["routes"]["dance"]
        self.assertIsNone(dance["delivery_threshold"])
        self.assertIsNone(dance["scale"])
        self.assertIn("不能往下走", dance["blocker_policy"])
        self.assertEqual(dance["art_review_output"], "task/art-review.md")

    def test_protocol_documents_exist(self):
        for name in ("README.md", "contract-protocol.md", "review-protocol.md", "final-acceptance.md"):
            with self.subTest(name=name):
                self.assertTrue((QUALITY / name).is_file())
