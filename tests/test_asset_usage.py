import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import asset_usage  # noqa: E402
import decision_status  # noqa: E402


class AssetUsageTests(unittest.TestCase):
    def test_required_but_unattached_is_pending(self):
        report = asset_usage.build(
            plan={"scenes": [{"id": "SC05", "location_asset_id": "SC_temple"}]},
            reference_map={"assets": [{"asset_id": "SC_temple"}]},
            resolution={"segments": {}},
        )
        self.assertEqual(report["assets"][0]["status"], "PENDING")
        self.assertTrue(asset_usage.errors(report))

    def test_attached_passes(self):
        report = asset_usage.build(
            plan={"scenes": [{"id": "SC05", "location_asset_id": "SC_temple"}]},
            reference_map={"assets": [{"asset_id": "SC_temple"}]},
            resolution={"segments": {"S05": {"references": [{"asset_id": "SC_temple"}]}}},
        )
        self.assertEqual(report["assets"][0]["status"], "ATTACHED")
        self.assertEqual(asset_usage.errors(report), [])

    def test_not_used_requires_reason(self):
        report = asset_usage.build(
            plan={"scenes": []},
            reference_map={"assets": [{"asset_id": "SC_corridor"}]},
        )
        self.assertEqual(report["assets"][0]["status"], "NOT_USED")
        self.assertFalse(asset_usage.errors(report))
        report["assets"][0]["reason"] = ""
        self.assertTrue(asset_usage.errors(report))


class DecisionStatusTests(unittest.TestCase):
    def test_p4_pending_blocks(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "task").mkdir()
            (root / "task" / "lora_decision.json").write_text(
                json.dumps({"loras": [{"decision": "enable"}]}), encoding="utf-8")
            doc = decision_status.build(root)
            self.assertEqual(doc["p4_approval"], "PENDING")
            self.assertEqual(doc["overall"], "BLOCKED")

    def test_skips_are_not_pass(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "task").mkdir()
            (root / "task" / "asset-usage.json").write_text(
                json.dumps({"assets": [{"asset_id": "SC1", "status": "NOT_USED",
                                        "reason": "unused"}]}), encoding="utf-8")
            (root / "task" / "approval.json").write_text(
                json.dumps({"gate": "P4", "status": "APPROVED"}), encoding="utf-8")
            doc = decision_status.build(root)
            self.assertEqual(doc["overall"], "PASS_WITH_SKIPS")

    def test_failed_preview_is_fail(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "task").mkdir()
            (root / "task" / "build-config.json").write_text(
                json.dumps({"variants": [{"variant": "p1", "status": "FAILED"}]}),
                encoding="utf-8")
            (root / "task" / "approval.json").write_text(
                json.dumps({"gate": "P4", "status": "APPROVED"}), encoding="utf-8")
            self.assertEqual(decision_status.build(root)["overall"], "FAIL")


if __name__ == "__main__":
    unittest.main()
