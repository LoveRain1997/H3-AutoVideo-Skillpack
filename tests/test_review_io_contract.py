# -*- coding: utf-8 -*-
"""审核流程的输入输出名字必须固定；改名先改这组测试。"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dance-quality-system"))

import review_io_contract as io  # noqa: E402


class TestFixedNames(unittest.TestCase):
    def test_three_shared_names_are_locked(self):
        self.assertEqual(io.REVIEW_PROMPT, "review-prompt.md")
        self.assertEqual(io.REVIEW_OUTPUT, "task/art-review.md")
        self.assertEqual(io.REVIEW_UPGRADE, "task/art-review-upgrade.json")

    def test_every_route_has_same_output_inputs_and_questions(self):
        # 四条业务不许各写各的回执名，否则没法锁、也没法互相对照。
        for route in io.ROUTE_INPUTS:
            self.assertEqual(io.REVIEW_OUTPUT, "task/art-review.md", route)
            self.assertTrue(io.required_inputs(route), route)
            self.assertTrue(io.questions(route), route)

    def test_dance_inputs_are_exact(self):
        self.assertEqual(
            io.required_inputs("dance"),
            {
                "prompts": "prompts/seg{index:02d}.md",
                "prompt_index": "prompts/all_prompts.md",
                "music_facts": "docs/audio_analysis.json",
                "cuts": "audio/segments/cuts_manifest.json",
                "composition": "task/dance-composition.json",
                "storyboard": "task/storyboard.json",
                "plan": "task/segment-plan.json",
                "trace": "task/knowledge_trace.json",
                "decisions": "task/creative_decisions.json",
                "reference_map": "task/reference-map.json",
            },
        )

    def test_each_route_has_one_fact_source_inside_its_inputs(self):
        for route, table in io.ROUTE_INPUTS.items():
            path = io.fact_source(route)
            self.assertIn(path, table.values(), route)
            # 事实单源只能出现一次，出现两份就说明有人开了第二个权威。
            self.assertEqual(list(table.values()).count(path), 1, route)

    def test_no_dynamic_placeholder_except_prompt_index(self):
        for route, table in io.ROUTE_INPUTS.items():
            for role, path in table.items():
                if role == "prompts":
                    self.assertIn("{index:02d}", path, route)
                else:
                    self.assertNotIn("{", path, f"{route}/{role}")

    def test_question_counts_are_fixed(self):
        self.assertEqual(len(io.questions("dance")), 5)
        self.assertEqual(len(io.questions("drama")), 5)
        self.assertEqual(len(io.questions("motion_transfer")), 5)
        self.assertEqual(len(io.questions("galgame")), 4)

    def test_unknown_route_is_rejected(self):
        for route in ("podcast", ""):
            with self.assertRaises(KeyError):
                io.required_inputs(route)
            with self.assertRaises(KeyError):
                io.questions(route)

    def test_roles_are_three_and_separated(self):
        self.assertEqual(set(io.ROLES), {"director", "reviewer", "script"})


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
