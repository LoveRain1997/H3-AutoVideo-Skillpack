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


class TestDanceFeedCarriesCutsManifest(unittest.TestCase):
    """舞蹈要判“与音乐同拍”，投喂包必须内嵌 cuts_manifest（段界、拍点、字位）。"""

    def test_dance_inline_json_is_locked(self):
        self.assertEqual(io.CUTS_MANIFEST, "task/cuts_manifest.json")
        self.assertEqual(io.inline_json("dance"), ("task/cuts_manifest.json",))
        for route in ("drama", "motion_transfer", "galgame"):
            self.assertEqual(io.inline_json(route), (), route)

    def test_dance_package_embeds_manifest_and_others_do_not(self):
        import tempfile
        import build_review_request as pkg

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "prompts").mkdir()
            (project / "task").mkdir()
            (project / "prompts" / "seg01.md").write_text("# seg01\n\nBODY\n", encoding="utf-8")
            (project / "prompts" / "job01.md").write_text("# job01\n\nJOB BODY\n", encoding="utf-8")
            manifest = '{"meta": {"bpm": 89.88}, "segments": [{"id": "SEG01"}]}'
            (project / "task" / "cuts_manifest.json").write_text(manifest, encoding="utf-8")

            text = pkg.compose(project, "dance")
            self.assertIn("切段与节拍", text)
            self.assertIn('"bpm": 89.88', text)
            self.assertIn("```json", text)

            other = pkg.compose(project, "drama")
            self.assertNotIn("切段与节拍", other)
            self.assertNotIn('"bpm": 89.88', other)


class TestPackageIsSelfContained(unittest.TestCase):

    """投喂包必须内嵌提示词全文：审核只读一份文件，不许让它自己去找。"""

    def test_package_embeds_every_prompt_body(self):
        import tempfile
        import build_review_request as pkg

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "prompts").mkdir()
            for i, body in ((1, "SEG ONE BODY"), (2, "SEG TWO BODY")):
                (project / "prompts" / f"seg{i:02d}.md").write_text(
                    f"# seg{i:02d}\n\n{body}\n", encoding="utf-8"
                )
            text = pkg.compose(project, "dance")
            for body in ("SEG ONE BODY", "SEG TWO BODY"):
                self.assertIn(body, text)
            self.assertIn("### seg01", text)
            self.assertIn("### seg02", text)
            # 不回退成“给路径让他自己开”：正文里不出现逐条文件路径清单。
            self.assertNotIn("- [有]", text)
            self.assertIn("这份文件自足", text)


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
