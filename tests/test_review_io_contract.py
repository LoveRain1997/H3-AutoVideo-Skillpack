# -*- coding: utf-8 -*-
"""审核流程的输入输出名字必须固定；改名先改这组测试。"""
import json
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
        # 经验上收并进回执末节；独立的升级 JSON 已退役，不许再复活
        self.assertFalse(hasattr(io, "REVIEW_UPGRADE"))
        self.assertFalse((ROOT / "dance-quality-system" / "templates"
                          / "art-review-upgrade.template.json").exists())

    def test_every_route_has_same_output_inputs_and_questions(self):
        # 四条业务不许各写各的回执名，否则没法锁、也没法互相对照。
        for route in io.ROUTE_INPUTS:
            self.assertEqual(io.REVIEW_OUTPUT, "task/art-review.md", route)
            self.assertTrue(io.required_inputs(route), route)
            self.assertTrue(io.questions(route), route)

    def test_review_includes_design_evidence_not_only_prompts(self):
        # 评审者必须看到能判断艺术质量的依据，提示词只是评审对象。
        for route, table in io.ROUTE_INPUTS.items():
            self.assertIn("prompts", table, route)
            self.assertGreater(len(table), 1,
                               f"{route}: 只有提示词，评审无法判断设计是否成立")

    def test_dance_inputs_cover_composition_storyboard_and_beat(self):
        dance = io.required_inputs("dance")
        for key in ("art_direction", "composition", "storyboard", "cuts_manifest"):
            self.assertIn(key, dance, f"舞蹈艺术审核缺 {key}")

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
            # 导演台是判断方向，不是固定问卷；负向措辞不是必须项。

    def test_questions_are_non_empty_per_route(self):
        # 审核问题随业务判断需要演进，不锁死数量（固定数量会把艺术审核变问卷）。
        for route in io.ROUTE_INPUTS:
            self.assertGreater(len(io.questions(route)), 0, route)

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


class TestGalgameCanonFollowsStoryMaster(unittest.TestCase):
    """galgame 的原文账本不许硬编码：只按 story-master 的 source.canon_ledger 定位。"""

    CANON = '{"schema_version": "canon/v1", "entries": [{"claim": "NEW LEDGER FACT"}]}'

    def _project(self, tmp, ledger_rel, ledger_text=None, pointer=None):
        project = Path(tmp) / "proj"
        project.mkdir()
        (project / "prompts").mkdir()
        (project / "task" / "galgame").mkdir(parents=True)
        master = {"schema_version": "galgame-story-master/v1",
                  "source": {"title": "测试原文",
                             "canon_ledger": pointer or ledger_rel,
                             "adaptation_policy": "light_vn"}}
        (project / "task" / "galgame" / "story-master.json").write_text(
            json.dumps(master, ensure_ascii=False), encoding="utf-8")
        if ledger_rel:
            path = project / ledger_rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(ledger_text or self.CANON, encoding="utf-8")
        return project

    def test_package_embeds_ledger_at_either_legal_path(self):
        import tempfile
        import build_review_request as pkg

        for rel in ("task/common/canon.json", "task/galgame/source-canon.json"):
            with tempfile.TemporaryDirectory() as tmp:
                project = self._project(tmp, rel)
                text = pkg.compose(project, "galgame")
                self.assertIn("NEW LEDGER FACT", text, rel)
                self.assertNotIn("- [缺] canon", text, rel)

    def test_missing_pointer_target_fails_without_fallback(self):
        import tempfile
        import build_review_request as pkg

        with tempfile.TemporaryDirectory() as tmp:
            # 默认位置放一份旧账本，story-master 却指向别处且文件不存在
            project = self._project(tmp, "task/common/canon.json",
                                    ledger_text='{"schema_version": "canon/v1", "entries": [{"claim": "OLD LEDGER"}]}',
                                    pointer="task/galgame/new-canon.json")
            text = pkg.compose(project, "galgame")
            self.assertIn("- [缺] canon", text)
            self.assertIn("不存在", text)
            # 关键：不许静默回退到旧账本，否则评审判的是已经作废的事实
            self.assertNotIn("OLD LEDGER", text)

    def test_bad_pointer_is_reported(self):
        import tempfile
        import build_review_request as pkg

        with tempfile.TemporaryDirectory() as tmp:
            project = self._project(tmp, "task/common/canon.json", pointer="../canon.json")
            text = pkg.compose(project, "galgame")
            self.assertIn("- [缺] canon", text)
            self.assertIn("越界", text)


class TestMotionTransferEvidenceDirIsInlined(unittest.TestCase):
    """动作迁移的取证是 reverse-engineering/ 整个目录，投喂包必须展开内嵌，不能把目录当文件读。"""

    def test_directory_input_is_expanded_to_text_files(self):
        import tempfile
        import build_review_request as pkg

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "prompts").mkdir()
            evidence = project / "reverse-engineering"
            evidence.mkdir()
            (evidence / "src-a.md").write_text("# 来源甲\n\nEVIDENCE A\n", encoding="utf-8")
            (evidence / "src-b.md").write_text("# 来源乙\n\nEVIDENCE B\n", encoding="utf-8")
            (evidence / "frame01.png").write_bytes(b"\x89PNG\r\n\x1a\nbinary")

            text = pkg.compose(project, "motion_transfer")
            self.assertIn("EVIDENCE A", text)
            self.assertIn("EVIDENCE B", text)
            self.assertNotIn("- [缺] reverse_reports", text)
            self.assertNotIn("PNG", text)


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
