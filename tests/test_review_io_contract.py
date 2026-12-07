# -*- coding: utf-8 -*-
"""艺术审核的输入输出名字必须固定，之后任何改名都要先过这组测试。"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys

sys.path.insert(0, str(ROOT / "dance-quality-system"))

import review_io_contract as io  # noqa: E402


class TestFixedNames(unittest.TestCase):
    def test_review_output_name_is_fixed(self):
        self.assertEqual(io.REVIEW_OUTPUT, "task/art-review.md")
        self.assertEqual(io.REVIEW_UPGRADE, "task/art-review-upgrade.json")
        self.assertEqual(io.REVIEW_PROMPT, "review-prompt.md")

    def test_every_route_has_the_same_review_output(self):
        # 四条业务不许各写各的产物名，否则测试无法锁。
        for route in io.ROUTE_INPUTS:
            self.assertEqual(io.REVIEW_OUTPUT, "task/art-review.md", route)
            self.assertTrue(io.required_inputs(route), route)

    def test_dance_input_table_is_locked(self):
        # 名字一旦定下就是契约；要改先改这里，并同步改文档与项目。
        self.assertEqual(
            io.required_inputs("dance"),
            {
                "prompts": "prompts/seg{index:02d}.md",
                "prompt_index": "prompts/all_prompts.md",
                "music_facts": "docs/audio_analysis.json",
                "cuts": "audio/segments/cuts_manifest.json",
                "composition": "task/dance-composition.json",
                "storyboard": "task/storyboard.json",
                "reference_map": "task/reference-map.json",
            },
        )

    def test_each_route_has_exactly_one_fact_source(self):
        for route in io.ROUTE_INPUTS:
            sources = io.single_fact_source(route)
            self.assertEqual(len(sources), 1, route)
            self.assertIn(sources[0], io.required_inputs(route), route)

    def test_no_dynamic_placeholders_outside_prompt_pattern(self):
        for route, table in io.ROUTE_INPUTS.items():
            for role, path in table.items():
                if role == "prompts":
                    self.assertIn("{index:02d}", path)
                else:
                    self.assertNotIn("{", path, f"{route}/{role}")

    def test_unknown_route_is_rejected_not_defaulted(self):
        with self.assertRaises(KeyError):
            io.required_inputs("podcast")


class TestNoRetiredArtifactsInDocs(unittest.TestCase):
    DOCS = [
        "AGENT_START_HERE.md",
        "core/quality/review-prompt.md",
        "core/quality/review-protocol.md",
        "core/quality/art-requirements.md",
        "skills/dance-director/SKILL.md",
        "dance-quality-system/README.md",
    ]

    def test_docs_do_not_name_retired_artifacts(self):
        for rel in self.DOCS:
            path = ROOT / rel
            if not path.exists():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for banned in io.BANNED_ARTIFACTS:
                self.assertNotIn(banned, text, f"{rel} 仍写着已退出的产物 {banned}")


if __name__ == "__main__":
    unittest.main()
