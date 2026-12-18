"""Review evidence integration with actual packet builder and receipt validator."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "dance-quality-system"))
import review_receipt as rr
import build_review_request as pack


class TestReviewHandoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # The packet resolver returns canonical absolute paths (including Windows 8.3 aliases).
        self.root = Path(tmp.name).resolve()
        self.put("task/drama/drama-plan.json", json.dumps({
            "scenes": [{"jobs": [{"job_id": "S01"}, {"job_id": "S02"}]}]}))
        self.put("task/episode-master.md", "Synthetic director design")
        self.put("prompts/job01.md", "First synthetic prompt")
        self.put("prompts/job02.md", "Second synthetic prompt")

    def put(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def prepare(self, refresh=False):
        return rr.prepare_review(self.root, "drama", refresh=refresh)

    def write(self, digest, artifacts=None):
        return rr.write_receipt(self.root, reviewer="synthetic-test-session",
                                artifacts=artifacts or [], expected_request_sha256=digest)

    def test_complete_packet_and_response_binding(self):
        pending = self.prepare()
        self.assertEqual(pending["dispatch"], "not_dispatched")
        self.assertEqual(pending["state"], "PENDING")
        self.assertEqual(pending["artifacts"], ["prompts/job01.md", "prompts/job02.md"])
        with self.assertRaises(ValueError):
            self.write(pending["request_sha256"])
        self.put(rr.REPORT_REL, "Synthetic test response, not a real art review")
        with self.assertRaises(ValueError):
            self.write(pending["request_sha256"], ["prompts/job01.md"])
        self.write(pending["request_sha256"])
        self.assertEqual(rr.inspect_review(self.root)["state"], "REVIEWED")
        self.put(rr.REPORT_REL, "Changed test response")
        self.assertEqual(rr.inspect_review(self.root)["state"], "PENDING")

    def test_prompt_audit_and_art_packet_coexist(self):
        import check_deliverables as cd
        self.put("task/creative_context.json", "{}")
        request = self.prepare()
        self.put(rr.REPORT_REL, "Synthetic art response")
        self.write(request["request_sha256"])
        adapter = self.root / "fixture.py"
        adapter.write_text(
            "import sys,json\n"
            "r=json.load(sys.stdin)\n"
            "print(json.dumps(dict(g2_status='PASS',g3_status='PASS',"
            "g2_coverage=list(r['prompts']),g2='both jobs',g3='seam',art_review='adapter advice')))\n",
            encoding="utf-8")
        result = rr.run_prompt_audit(self.root, "drama", [sys.executable, str(adapter)])
        self.assertEqual(result["G1"], "NOT_RUN")
        self.assertEqual(rr.inspect_review(self.root)["state"], "REVIEWED")
        self.assertEqual(self.prepare()["request_sha256"], request["request_sha256"])
        def mismatches():
            return [e for e in cd.review_execution_errors(self.root, "drama")
                    if e["code"] == "E_PROMPT_AUDIT_REQUEST_MISMATCH"]
        self.assertFalse(mismatches())
        self.put(rr.AUDIT_REQUEST_REL, "{}")
        self.assertTrue(mismatches())
        self.assertEqual(rr.inspect_review(self.root)["state"], "REVIEWED")
        self.put("prompts/job02.md", "changed after dispatch")
        self.assertEqual(rr.inspect_review(self.root)["state"], "PENDING")

    def test_stale_response_after_refresh(self):
        old = self.prepare()
        self.put("prompts/job02.md", "Changed second prompt")
        new = self.prepare(refresh=True)
        self.assertNotEqual(old["request_sha256"], new["request_sha256"])
        self.put(rr.REPORT_REL, "Response from old synthetic packet")
        with self.assertRaisesRegex(ValueError, "changed since dispatch"):
            self.write(old["request_sha256"])
        self.assertFalse((self.root / rr.RECEIPT_REL).exists())

    def test_prebuild_coverage_uses_authoritative_plan(self):
        for route, source in (("dance", "task/cuts_manifest.json"),
                              ("motion_transfer", "master/transfer-plan.json")):
            self.put(source, json.dumps({"segments": [{"id": "S01"}, {"id": "S02"}]}))
            self.put("prompts/seg01.md", "Only one existing segment")
            rows, _ = pack.attachments(self.root, route)
            prompts = [p for label, p, exists, _ in rows if label == "prompts" and not exists]
            self.assertIn(self.root / "prompts/seg02.md", prompts)


if __name__ == "__main__":
    unittest.main()
