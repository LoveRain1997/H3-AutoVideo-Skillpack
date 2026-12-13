# -*- coding: utf-8 -*-
"""The mistakes that made a 13-segment dance read as one locked camera.

2026-12-13 雪落人间: the prompt pack treated each pre-cut audio Segment as one
visual shot and wrote "No cut inside this segment".  The rules were already in
the Skill, but no gate read the dance prompt's [Shot] structure.  These tests
pin the prompt contract to task/storyboard.json so the next pack cannot pass
without a Shot Timeline.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
from h3_rules import prompt_contract as pc  # noqa: E402

try:
    import jsonschema
except ImportError:  # pragma: no cover
    jsonschema = None


class DanceShotContract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3danceshot_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "prompts").mkdir()
        (self.root / "task").mkdir()

    def prompt(self, text: str) -> Path:
        p = self.root / "prompts" / "seg01.md"
        p.write_text("## H3 BODY\n" + text, encoding="utf-8")
        return p

    def storyboard(self, shots: int, reason: str | None = None) -> None:
        (self.root / "task" / "storyboard.json").write_text(json.dumps({
            "schema": "storyboard/v1",
            "segments": [{
                "id": "SEG01",
                "seconds": 5,
                "single_take_reason": reason,
                "shots": [{"id": f"SEG01-SH{i:02d}"} for i in range(1, shots + 1)],
            }],
        }), encoding="utf-8")

    def codes(self, text: str) -> list[str]:
        return [i.code for i in pc.validate_prompt_shots(
            self.prompt(text), 1, "dance", self.root)]

    def test_dance_prompt_without_storyboard_is_blocked(self):
        self.assertIn("E_SHOT_DESIGN_MISSING", self.codes("[Shot 1]\nbody\n"))

    def test_segment_cannot_claim_no_cut_when_storyboard_has_two_shots(self):
        self.storyboard(2)
        codes = self.codes(
            "[Shot 1]\nbody\nNo cut inside this segment; hold to the end.\n")
        self.assertIn("E_SHOT_COUNT", codes)
        self.assertIn("E_SHOT_CONTRADICTION", codes)

    def test_first_shot_must_not_carry_a_timestamp(self):
        self.storyboard(2)
        codes = self.codes(
            "[Shot 1] 00:00.000–00:02.500 body\n"
            "[Shot 2] At 00:02.500, cut to the hands.\n")
        self.assertIn("E_SHOT_FIRST_TS", codes)

    def test_cut_must_be_at_mm_ss_mmm(self):
        self.storyboard(2)
        codes = self.codes(
            "[Shot 1]\nbody\n[Shot 2] 00:02.500–00:05.000 hands.\n")
        self.assertIn("E_SHOT_SYNTAX", codes)

    def test_two_matching_shots_pass(self):
        self.storyboard(2)
        self.assertEqual(self.codes(
            "[Shot 1]\nbody\n"
            "[Shot 2] At 00:02.500, cut to the hands.\n"), [])


@unittest.skipIf(jsonschema is None, "jsonschema not installed")
class SingleTakeReason(unittest.TestCase):
    def test_one_shot_segment_requires_a_reason(self):
        schema = json.loads((REPO / "dance-quality-system" / "schemas" /
                             "storyboard.schema.json").read_text(encoding="utf-8"))
        example = json.loads((REPO / "dance-quality-system" / "examples" /
                              "segment-01.storyboard.json").read_text(encoding="utf-8"))
        shot = example["segments"][0]["shots"][0]
        base = {
            "schema": "storyboard/v1",
            "segments": [{
                "id": "SEG01", "seconds": 5,
                "single_take_reason": None,
                "shots": [shot],
            }],
        }
        with self.assertRaises(jsonschema.ValidationError) as ctx:
            jsonschema.validate(base, schema)
        self.assertIn("single_take_reason", str(ctx.exception))

        base["segments"][0]["single_take_reason"] = (
            "One continuous take: the sleeve crosses the lens and hides the cut.")
        jsonschema.validate(base, schema)


if __name__ == "__main__":
    unittest.main()
