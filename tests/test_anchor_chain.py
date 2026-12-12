import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "h3_rules"))

import syntax  # noqa: E402
import anchor  # noqa: E402


class SyntaxTests(unittest.TestCase):
    def test_shot_first_untimed_later_timed(self):
        body = "[Shot 1] opening\n[Shot 2] At 00:03.500 turn"
        parsed = syntax.parse_shots(body)
        self.assertEqual(len(parsed.shots), 2)
        self.assertIsNone(parsed.shots[0].timestamp_ms)
        self.assertEqual(parsed.shots[1].timestamp_ms, 3500)
        self.assertFalse(parsed.first_has_timestamp)
        self.assertTrue(parsed.later_all_timed)
        self.assertEqual(parsed.errors, [])

    def test_shot_first_timestamp_is_error(self):
        parsed = syntax.parse_shots("[Shot 1] At 00:00.000 opening")
        self.assertTrue(any(e["code"] == "E_SHOT_FIRST_TIMESTAMP" for e in parsed.errors))

    def test_subject_official_forms(self):
        body = ("<Subject 1>: a woman\n"
                "<Subject 2> is a beach\n"
                "<Subject 3> supplies the light\n"
                "Use <Subject 1> and <Subject 2> and <Subject 3>.")
        parsed = syntax.parse_subjects(body)
        self.assertEqual(parsed.undefined_refs, [])
        self.assertEqual(parsed.orphan_defs, [])
        self.assertEqual(parsed.duplicates, [])

    def test_undefined_subject(self):
        parsed = syntax.parse_subjects("<Subject 1>: a woman\nUse <Subject 2>.")
        self.assertEqual(parsed.undefined_refs, [2])

    def test_shot_refs_count(self):
        parsed = syntax.parse_shots("[Shot 1] a\n[Shot 2] At 00:02.000 b")
        self.assertTrue(syntax.validate_shot_refs(["a"], parsed))

    def test_voice_hash_drift(self):
        issues = syntax.validate_voice_bindings([
            {"voice_profile_hashes": {"C1": "aa"}},
            {"voice_profile_hashes": {"C1": "bb"}},
        ])
        self.assertEqual(issues[0]["code"], "E_VOICE_HASH_DRIFT")


class AnchorTests(unittest.TestCase):
    def job(self, jid, mode, anchor_in, anchor_out, chars=None):
        return {"id": jid, "continuity_mode": mode,
                "handoff_in": {"prompt_anchor": anchor_in,
                               "characters": [{"character_id": "C1",
                                               "appearance_state_asset_ids": chars or []}]},
                "handoff_out": {"prompt_anchor": anchor_out,
                                "characters": [{"character_id": "C1",
                                                "appearance_state_asset_ids": chars or []}]}}

    def test_chain_mismatch_in_continuous_mode(self):
        jobs = [self.job("S01", "same_shot_continuation", "start", "end"),
                self.job("S02", "same_shot_continuation", "different", "end2")]
        issues = anchor.check_chain(jobs)
        self.assertTrue(any(i["code"] == "E_ANCHOR_CHAIN_MISMATCH" for i in issues))

    def test_chain_equal_passes(self):
        jobs = [self.job("S01", "same_shot_continuation", "start", "same"),
                self.job("S02", "same_shot_continuation", "same", "end")]
        self.assertEqual(anchor.check_chain(jobs), [])

    def test_review_stale_after_anchor_change(self):
        jobs = [self.job("S01", "same_scene_new_angle", "start", "end")]
        review = {"schema": "anchor-review/v1", "plan_sha256": "0" * 64,
                  "reviewer": {"kind": "independent_ai", "reviewed_at": "now"},
                  "anchors": [{"anchor_id": "S01:in",
                               "anchor_sha256": anchor.anchor_sha256("old"),
                               "verdict": "PASS", "issues": []}]}
        issues = anchor.check_review(jobs, review)
        self.assertTrue(any(i["code"] == "E_ANCHOR_REVIEW_STALE" for i in issues))

    def test_review_missing(self):
        jobs = [self.job("S01", "same_scene_new_angle", "start", "end")]
        issues = anchor.check_review(jobs, None)
        self.assertTrue(any(i["code"] == "E_ANCHOR_REVIEW_MISSING" for i in issues))


if __name__ == "__main__":
    unittest.main()
