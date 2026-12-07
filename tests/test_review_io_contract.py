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

    def test_prompt_is_the_only_input(self):
        # 审核只收提示词；编排、分镜、段计划、参考图、歌词、音频分析、JSON 一律不进包。
        for route, table in io.ROUTE_INPUTS.items():
            self.assertEqual(list(table.keys()), ["prompts"], route)
            self.assertEqual(len(table), 1, route)

    def test_dance_inputs_are_exact(self):
        self.assertEqual(
            io.required_inputs("dance"),
            {"prompts": "prompts/seg{index:02d}.md"},
        )

    def test_prompt_paths_all_live_under_prompts_dir(self):
        for route, table in io.ROUTE_INPUTS.items():
            self.assertTrue(table["prompts"].startswith("prompts/"), route)
            self.assertIn("{index:02d}", table["prompts"], route)

    def test_director_stand_is_one_fixed_file_per_route(self):
        doc = ROOT / "core" / "quality" / io.DIRECTOR_STAND
        self.assertTrue(doc.exists(), io.DIRECTOR_STAND)
        text = doc.read_text(encoding="utf-8")
        for route in io.ROUTE_INPUTS:
            title = io.director_stand(route)
            self.assertIn(title, text, f"{io.DIRECTOR_STAND} 缺 {title}")
            # 每台一个 ```text 块，审核照原文贴：块里必须带判断问题与边界。
            body = text[text.index(title):]
            opened = body.index("```text")
            closed = body.index("```", opened + 1)
            block = body[opened:closed]
            self.assertGreater(len(io.questions(route)), 0, route)
            self.assertIn("不要做", block, f"{title} 缺“不要做”边界")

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
            with self.assertRaises(KeyError):
                io.director_stand(route)

    def test_roles_are_three_and_separated(self):
        self.assertEqual(set(io.ROLES), {"director", "reviewer", "script"})


class TestNoRetiredArtifactsInDocs(unittest.TestCase):
    DOCS = [
        "AGENT_START_HERE.md",
        "core/quality/review-prompt.md",
        "core/quality/review-protocol.md",
        "core/quality/director-stand.md",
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
