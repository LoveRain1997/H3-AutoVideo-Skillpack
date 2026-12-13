# -*- coding: utf-8 -*-
"""One Prompt Artifact Contract for design, prompts, Build and final-format."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
from h3_rules import prompt_contract as pc  # noqa: E402


class MarkerMatrix(unittest.TestCase):
    def test_canonical_marker(self):
        p = pc.parse_prompt("说明\n## H3 BODY\nsubject_definitions:\n")
        self.assertEqual(p.marker_style, "canonical")
        self.assertIn("subject_definitions", p.body)
        self.assertFalse([i for i in p.issues if i.severity == "ERROR"])

    def test_legacy_marker_is_accepted_with_note(self):
        p = pc.parse_prompt("## H3 BODY (English only)\nbody\n")
        self.assertEqual(p.marker_style, "legacy")
        self.assertIn("N_PROMPT_MARKER_LEGACY", [i.code for i in p.issues])

    def test_typo_is_rejected(self):
        p = pc.parse_prompt("## H3 BODYtypo\nbody\n")
        self.assertIn("E_H3_BODY_INVALID", [i.code for i in p.issues])
        self.assertIn("E_H3_BODY_MISSING", [i.code for i in p.issues])

    def test_extra_words_are_rejected(self):
        p = pc.parse_prompt("## H3 BODY extra words\nbody\n")
        self.assertIn("E_H3_BODY_INVALID", [i.code for i in p.issues])

    def test_duplicate_is_rejected(self):
        p = pc.parse_prompt("## H3 BODY\none\n## H3 BODY\ntwo\n")
        self.assertIn("E_H3_BODY_DUPLICATE", [i.code for i in p.issues])

    def test_indented_marker_is_rejected(self):
        p = pc.parse_prompt("  ## H3 BODY\nbody\n")
        self.assertIn("E_H3_BODY_INVALID", [i.code for i in p.issues])

    def test_empty_body_is_rejected(self):
        p = pc.parse_prompt("## H3 BODY\n\n")
        self.assertIn("E_H3_BODY_EMPTY", [i.code for i in p.issues])

    def test_galgame_contract_has_no_marker(self):
        p = pc.parse_prompt("scene text", marker=None)
        self.assertIsNone(p.marker_style)
        self.assertEqual(p.body, "scene text")


class DesignGate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3pc_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "prompts").mkdir()
        (self.root / "task").mkdir()
        (self.root / "task" / "segment-plan.json").write_text(json.dumps({
            "segments": [{"id": "seg01", "seconds": 5}, {"id": "seg02", "seconds": 5}]
        }), encoding="utf-8")
        (self.root / "task" / "build-config.json").write_text(json.dumps({
            "scenes": {"from": "segment_plan", "prompt_file": "prompts/seg{nn}.md"}
        }), encoding="utf-8")

    def write(self, name, text):
        (self.root / "prompts" / name).write_text(text, encoding="utf-8")

    def codes(self):
        return [i.code for i in pc.validate_design(self.root, "dance")]

    def test_missing_marker_blocks_design(self):
        self.write("seg01.md", "no marker\n")
        self.write("seg02.md", "## H3 BODY\nbody\n")
        self.assertIn("E_H3_BODY_MISSING", self.codes())

    def test_name_mismatch_blocks_design(self):
        self.write("job01.md", "## H3 BODY\nbody\n")
        self.write("job02.md", "## H3 BODY\nbody\n")
        codes = self.codes()
        self.assertIn("E_PROMPT_NAME", codes)

    def test_sequence_gap_blocks_design(self):
        self.write("seg01.md", "## H3 BODY\nbody\n")
        self.write("seg03.md", "## H3 BODY\nbody\n")
        self.assertIn("E_PROMPT_SEQUENCE", self.codes())

    def test_count_mismatch_blocks_design(self):
        self.write("seg01.md", "## H3 BODY\nbody\n")
        self.assertIn("E_COUNT_MISMATCH", self.codes())

    def test_valid_design_passes(self):
        (self.root / "task" / "storyboard.json").write_text(json.dumps({
            "schema": "storyboard/v1",
            "segments": [
                {"id": "SEG01", "seconds": 5, "shots": [
                    {"id": "SEG01-SH01"}, {"id": "SEG01-SH02"}]},
                {"id": "SEG02", "seconds": 5, "shots": [
                    {"id": "SEG02-SH01"}, {"id": "SEG02-SH02"}]},
            ],
        }), encoding="utf-8")
        shots = "[Shot 1]\nbody\n[Shot 2] At 00:02.500, the camera cuts to the hands.\n"
        self.write("seg01.md", "## H3 BODY\n" + shots)
        self.write("seg02.md", "## H3 BODY\n" + shots)
        self.assertEqual(self.codes(), [])

    def test_no_prompt_files_only_checks_contract(self):
        self.assertEqual(self.codes(), [])


if __name__ == "__main__":
    unittest.main()
