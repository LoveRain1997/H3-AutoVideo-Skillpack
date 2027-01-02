# -*- coding: utf-8 -*-
"""Progressive-authoring container split + writing-context media/music facts."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import knowledge_architecture as ka  # noqa: E402
import prompt_master as pm  # noqa: E402


def write_json(path: Path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def drama_root(root: Path):
    write_json(root / "task/drama/drama-plan.json", {"scenes": [{"scene_id": "S01", "jobs": [
        {"job_id": "J01"}, {"job_id": "J02", "prompt_file": "prompts/custom-j02.md"}]}]})


def dance_board(jobs):
    def shot(sid, start, end):
        return {"id": sid, "start": start, "end": end, "motion_refs": ["M01"]}
    return {"schema": "storyboard/v2", "segments": [{
        "id": "SEG01", "seconds": 6,
        "shots": [shot("SEG01-SH01", 0, 2), shot("SEG01-SH02", 2, 4), shot("SEG01-SH03", 4, 6)],
        "jobs": jobs,
    }]}


class PromptMasterSplitTests(unittest.TestCase):
    def test_drama_master_splits_to_declared_paths_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            drama_root(root)
            master = root / "prompts/prompts-master.md"
            master.parent.mkdir()
            master.write_text(
                "# 创作记忆\n\n<!-- JOB: J01 -->\n## H3 BODY\nfirst body\n\n"
                "<!-- JOB: J02 -->\n## H3 BODY\nsecond body\n", encoding="utf-8")
            res = pm.split_master(root)
            self.assertEqual(res["status"], "SPLIT")
            self.assertEqual(set(res["written"]), {"prompts/job01.md", "prompts/custom-j02.md"})
            self.assertEqual((root / "prompts/job01.md").read_text(encoding="utf-8"),
                             "## H3 BODY\nfirst body\n")
            self.assertEqual((root / "prompts/custom-j02.md").read_text(encoding="utf-8"),
                             "## H3 BODY\nsecond body\n")
            again = pm.split_master(root)
            self.assertEqual(again["status"], "SPLIT")
            self.assertEqual(again["written"], [])
            self.assertEqual(len(again["unchanged"]), 2)
            chk = pm.split_master(root, check=True)
            self.assertEqual(chk["status"], "IN_SYNC")

    def test_conflicting_target_requires_force_and_check_never_writes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            drama_root(root)
            (root / "prompts").mkdir()
            (root / "prompts/job01.md").write_text("old hand edit\n", encoding="utf-8")
            master = root / "prompts/prompts-master.md"
            master.write_text("<!-- JOB: J01 -->\n## H3 BODY\nnew\n<!-- JOB: J02 -->\n## H3 BODY\nb\n",
                              encoding="utf-8")
            chk = pm.split_master(root, check=True)
            self.assertEqual(chk["status"], "OUT_OF_SYNC")
            self.assertEqual((root / "prompts/job01.md").read_text(encoding="utf-8"), "old hand edit\n")
            self.assertFalse((root / "prompts/custom-j02.md").exists())
            res = pm.split_master(root)
            self.assertEqual(res["status"], "CONFLICT")
            self.assertIn("prompts/job01.md", res["conflicts"])
            self.assertEqual((root / "prompts/job01.md").read_text(encoding="utf-8"), "old hand edit\n")
            forced = pm.split_master(root, force=True)
            self.assertEqual(forced["status"], "SPLIT")
            self.assertEqual((root / "prompts/job01.md").read_text(encoding="utf-8"),
                             "## H3 BODY\nnew\n")

    def test_incomplete_unknown_duplicate_or_empty_blocks_are_refused(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            drama_root(root)
            master = root / "prompts/prompts-master.md"
            master.parent.mkdir()
            master.write_text("<!-- JOB: J01 -->\nbody\n", encoding="utf-8")
            with self.assertRaisesRegex(pm.PromptMasterError, "尚未完成"):
                pm.split_master(root)
            master.write_text("<!-- JOB: J01 -->\nbody\n<!-- JOB: J02 -->\nb\n<!-- JOB: X -->\nx\n",
                              encoding="utf-8")
            with self.assertRaisesRegex(pm.PromptMasterError, "未声明"):
                pm.split_master(root)
            master.write_text("<!-- JOB: J01 -->\na\n<!-- JOB: J01 -->\nb\n", encoding="utf-8")
            with self.assertRaisesRegex(pm.PromptMasterError, "重复"):
                pm.split_master(root)
            master.write_text("<!-- JOB: J01 -->\n   \n<!-- JOB: J02 -->\nb\n", encoding="utf-8")
            with self.assertRaisesRegex(pm.PromptMasterError, "没有正文"):
                pm.split_master(root)

    def test_context_ref_paths_reads_partial_master_before_split_and_overrides_stale_file(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            master = root / "prompts/prompts-master.md"
            master.parent.mkdir()
            master.write_text(
                "<!-- JOB: J01 -->\n## H3 BODY\nJ01 latest in master\n\n"
                "<!-- JOB: J02 -->\n## H3 BODY\nJ02 just appended\n", encoding="utf-8")
            stale = root / "prompts/job01.md"
            stale.write_text("J01 stale split file\n", encoding="utf-8")
            rows = [
                {"job_id": "J01", "prompt_path": "prompts/job01.md"},
                {"job_id": "J02", "prompt_path": "prompts/job02.md"},
                {"job_id": "J03", "prompt_path": "prompts/job03.md"},
            ]
            refs = ka.context_ref_paths(root, rows, "J02", before=3, after=1, include_text=True)
            prev, cur, nxt = refs["previous"][0], refs["current"], refs["next"][0]
            self.assertEqual(cur["prompt_source"], "prompts/prompts-master.md")
            self.assertTrue(cur["prompt_exists"])
            self.assertFalse(cur["prompt_file_exists"])
            self.assertIn("J02 just appended", cur["prompt_text"])
            self.assertEqual(prev["prompt_source"], "prompts/prompts-master.md")
            self.assertIn("J01 latest in master", prev["prompt_text"])
            self.assertNotIn("stale", prev["prompt_text"])
            self.assertTrue(prev["prompt_file_differs"])
            self.assertFalse(nxt["prompt_exists"])
            self.assertNotIn("prompt_text", nxt)
            self.assertIn("prompts-master.md", refs["prompt_source_policy"])

    def test_dance_master_uses_storyboard_declared_prompt_files(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            jobs = [{"id": "SEG01-J01", "shots": ["SEG01-SH01", "SEG01-SH02"]},
                    {"id": "SEG01-J02", "shots": ["SEG01-SH03"]}]
            write_json(root / "task/storyboard.json", dance_board(jobs))
            master = root / "prompts/prompts-master.md"
            master.parent.mkdir()
            master.write_text("<!-- JOB: SEG01-J01 -->\none\n<!-- JOB: SEG01-J02 -->\ntwo\n",
                              encoding="utf-8")
            res = pm.split_master(root)
            self.assertEqual(res["status"], "SPLIT")
            self.assertEqual(set(res["written"]),
                             {"prompts/seg01-j01.md", "prompts/seg01-j02.md"})


    def test_custom_names_stay_bound_across_split_format_and_review(self):
        import check_deliverables as cd
        import review_coverage as rc
        import final_format
        from h3_rules import prompt_contract
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plan = {"scenes": [{"jobs": [
                {"job_id": "J01", "prompt_path": "prompts/zeta.md", "duration_seconds": 2},
                {"job_id": "J02", "duration_seconds": 3},
                {"job_id": "J03", "prompt_file": "prompts/alpha.md", "duration_seconds": 4}]}]}
            write_json(root / "task/drama/drama-plan.json", plan)
            master = root / pm.MASTER_REL
            master.parent.mkdir()
            master.write_text("".join(
                f"<!-- JOB: J0{i} -->\nduration: {i+1}\n## H3 BODY\nbody {i}\n"
                for i in (3, 1, 2)), encoding="utf-8")
            pm.split_master(root)
            expected = ["prompts/zeta.md", "prompts/job02.md", "prompts/alpha.md"]
            targets = rc.targets(root, "drama")
            self.assertEqual(set(targets), set(expected))
            self.assertEqual(rc._review_order(root, "drama", targets), expected)
            local = rc._drama_local_map(plan, targets)
            self.assertEqual([local[p]["job"]["job_id"] for p in expected], ["J01", "J02", "J03"])
            digest = cd.prompt_set_digest(root, "drama")
            master.write_text("working notes", encoding="utf-8")
            self.assertEqual(digest, cd.prompt_set_digest(root, "drama"))
            (root / expected[0]).write_text("duration: 2\n## H3 BODY\nchanged\n", encoding="utf-8")
            self.assertNotEqual(digest, cd.prompt_set_digest(root, "drama"))
            result = final_format.collect(root)
            self.assertNotIn("E_NAME_SEQUENCE", str(result))
            self.assertNotIn("E_COUNT_MISMATCH", str(result))
            (root / expected[1]).rename(root / "prompts/job04.md")
            issues = prompt_contract.validate_design(root, "drama")
            self.assertIn("E_COUNT_MISMATCH", {issue.code for issue in issues})
            self.assertIn("E_PROMPT_NAME", {issue.code for issue in issues})
            self.assertEqual(rc._drama_local_map(plan, ["prompts/job04.md"]), {})

    def test_dance_custom_name_is_checked_by_both_standalone_rules(self):
        import review_coverage as rc
        import final_format
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            board = dance_board([{"id": "SEG01-J01", "shots": ["SEG01-SH01", "SEG01-SH02", "SEG01-SH03"],
                                  "prompt_file": "prompts/intro.md"}])
            write_json(root / "task/storyboard.json", board)
            master = root / pm.MASTER_REL
            master.parent.mkdir()
            master.write_text("<!-- JOB: SEG01-J01 -->\n## H3 BODY\none\n", encoding="utf-8")
            pm.split_master(root)
            self.assertEqual(list(rc.targets(root, "dance")), ["prompts/intro.md"])
            import gate
            (root / "task/director-manuscript.md").write_text("direction", encoding="utf-8")
            write_json(root / "project.json", {"mode": "dance"})
            self.assertEqual(gate.gate_detect_stage(root, "dance")[0], "preflight")
            result = final_format.collect(root)
            for code in ("E_NO_SEGMENTS", "E_FIELD_NO_SEGMENTS", "E_NAME_SEQUENCE", "Traceback"):
                self.assertNotIn(code, str(result))

    def test_force_never_replaces_source_or_unrelated_files(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            master = root / pm.MASTER_REL
            master.parent.mkdir()
            text = "<!-- JOB: J01 -->\nbody\n"
            master.write_text(text, encoding="utf-8")
            for rel in ("../prompts/out.md", "/prompts/out.md", "task/director-manuscript.md",
                        "prompts/a.json", pm.MASTER_REL):
                with self.subTest(rel=rel):
                    write_json(root / "task/drama/drama-plan.json", {"scenes": [
                        {"jobs": [{"job_id": "J01", "prompt_file": rel}]}]})
                    with self.assertRaises(pm.PromptMasterError):
                        pm.split_master(root, force=True)
                    self.assertEqual(master.read_text(encoding="utf-8"), text)
            self.assertFalse((root / "prompts/out.md").exists())

    def test_split_rolls_back_previous_job_on_second_write_failure(self):
        from unittest.mock import patch
        import os
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            drama_root(root)
            master = root / pm.MASTER_REL
            master.parent.mkdir()
            master.write_text("<!-- JOB: J01 -->\nnew\n<!-- JOB: J02 -->\nsecond\n", encoding="utf-8")
            first = root / "prompts/job01.md"
            first.write_bytes(b"original\r\n")
            replace = os.replace

            def fail_second(src, dst):
                if Path(dst).name == "custom-j02.md":
                    raise PermissionError("busy")
                return replace(src, dst)

            with patch("os.replace", side_effect=fail_second):
                with self.assertRaisesRegex(pm.PromptMasterError, "busy"):
                    pm.split_master(root, force=True)
            self.assertEqual(first.read_bytes(), b"original\r\n")
            self.assertEqual(set(first.parent.iterdir()), {master, first})


class WritingContextFactsTests(unittest.TestCase):
    def test_music_facts_filter_current_segment_and_time_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_json(root / "task/music-analysis.json", {
                "analysis_status": "complete", "summary": "测试曲",
                "full_analysis": {
                    "tempo": {"bpm": 112, "confidence": 0.9}, "meter": "4/4",
                    "rhythmic_character": "steady",
                    "section_readings": [
                        {"id": "A", "label": "主歌", "interpretation": "低能量",
                         "manifest_ranges": [{"segment_id": "SEG01", "local_start": 0, "local_end": 4}]},
                        {"id": "B", "label": "副歌", "interpretation": "爆点",
                         "manifest_ranges": [{"segment_id": "SEG01", "local_start": 4, "local_end": 8}]}],
                    "phrase_readings": [
                        {"id": "P1", "label": "乐句1", "interpretation": "抬升",
                         "manifest_ranges": [{"segment_id": "SEG01", "local_start": 4, "local_end": 6}]}]}})
            facts = ka._music_facts(root, segment_id="SEG01", start=4, end=6)
            self.assertTrue(facts["available"])
            self.assertEqual([r["id"] for r in facts["section_readings"]], ["B"])
            self.assertEqual([r["id"] for r in facts["phrase_readings"]], ["P1"])
            self.assertEqual(facts["tempo"]["bpm"], 112)
            self.assertIn("导演", facts["note"])
            self.assertIn("LoRA 是生成阶段辅助能力", facts["note"])
            self.assertNotIn("默认卡点", facts["note"])
            self.assertEqual(facts["usage"], "director_reference_only")
            # Without Segment/time filter, never dump every reading into every Job.
            unfiltered = ka._music_facts(root)
            self.assertEqual(unfiltered["section_readings"], [])
            self.assertEqual(unfiltered["phrase_readings"], [])
            self.assertIn("readings_note", unfiltered)
            self.assertEqual(unfiltered["tempo"]["bpm"], 112)

    def test_reference_media_states_viewing_rule_and_generated_media(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            drama_root(root)
            write_json(root / "task/reference-map.json", {
                "references": [{"id": "img_1", "file": "assets/a.png", "role": "identity_costume",
                                "scopes": ["all"]}],
                "per_segment": {}, "assets": [{
                    "label": "<Picture 1>", "asset_id": "img_1", "role": "identity_costume",
                    "source": "assets/a.png", "effective_scope": ["all"]}]})
            (root / "output").mkdir()
            (root / "output/J01_take1.mp4").write_bytes(b"fake")
            (root / "output/J02_take1.mp4").write_bytes(b"fake")
            for other in ("output/J010.mp4", "runs/old/segments/J01.mp4",
                          "output/partial/J01.mp4", "segments/J01.mp4"):
                path = root / other
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(b"" if other == "segments/J01.mp4" else b"old")
            facts = ka._reference_media_facts(root, "J01", scope_tokens={"J01"}, route="drama")
            self.assertIn("首次查看", facts["visual_read_rule"])
            self.assertIn("按需重看", facts["visual_read_rule"])
            self.assertIn("只给当前有效参考的位置与存在性", facts["visual_read_rule"])
            self.assertNotIn("写当前 Job 前必须实际查看", facts["visual_read_rule"])
            self.assertEqual([row["path"] for row in facts["generated_media"]],
                             ["output/J01_take1.mp4"])
            self.assertEqual([row["asset_id"] for row in facts["asset_files"]], ["img_1"])
            self.assertFalse(facts["asset_files"][0]["file_exists"])
            self.assertEqual(facts["asset_files"][0]["status"], "missing")

    def test_reference_media_reuses_build_resolution_for_all_local_rebind_references_and_runtime(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_json(root / "task/drama/drama-plan.json", {"scenes": [
                {"scene_id": "SC01", "jobs": [
                    {"job_id": "SEG01-J01", "duration_seconds": 4},
                    {"job_id": "SEG01-J02", "duration_seconds": 4}]},
                {"scene_id": "SC02", "jobs": [
                    {"job_id": "SEG02-J01", "duration_seconds": 4},
                    {"job_id": "SEG02-J02", "duration_seconds": 4,
                     "reference_ids": ["ref_extra"]}]}]})
            for name in ("main", "local", "alt", "extra"):
                path = root / f"assets/{name}.png"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
            write_json(root / "task/reference-map.json", {
                "references": [
                    {"id": "identity_main", "file": "assets/main.png", "role": "identity_costume",
                     "scopes": ["all"]},
                    {"id": "ref_b", "file": "assets/local.png", "role": "pose_structure",
                     "scopes": ["SEG01-J02"]},
                    {"id": "alt_main", "file": "assets/alt.png", "role": "identity_costume",
                     "scopes": ["SEG02-J01"]},
                    {"id": "ref_extra", "file": "assets/extra.png", "role": "prop",
                     "scopes": ["SEG02-J02"]}],
                "assets": [
                    {"label": "<Picture 1>", "asset_id": "identity_main", "character_id": "CHAR-A",
                     "role": "identity_costume", "source": "assets/main.png",
                     "controls": ["identity"], "preserve": ["face"], "forbid": ["scene_swap"],
                     "scope": "全片", "effective_scope": ["all"],
                     "authority_dimensions": ["identity"]},
                    {"label": "<Picture 2>", "asset_id": "ref_b", "role": "pose_structure",
                     "source": "assets/local.png", "controls": ["pose"],
                     "preserve": ["silhouette"], "forbid": ["identity"],
                     "scope": "SEG01-J02", "effective_scope": ["SEG01-J02"]},
                    {"label": "<Picture 3>", "asset_id": "alt_main", "character_id": "CHAR-A",
                     "role": "identity_costume", "source": "assets/alt.png",
                     "controls": ["identity"], "preserve": ["hair"], "forbid": ["pose"],
                     "scope": "SEG02-J01", "effective_scope": ["SEG02-J01"],
                     "authority_dimensions": ["identity"]},
                    {"label": "<Picture 4>", "asset_id": "ref_extra", "role": "prop",
                     "source": "assets/extra.png", "controls": ["prop"],
                     "preserve": ["shape"], "forbid": ["identity"], "scope": "legacy"}],
                "per_segment": {
                    "SEG02-J01": {
                        "inherit_from": "SEG01-J01", "remove": ["<Picture 1>"],
                        "add": ["<Picture 3>"],
                        "runtime_refs": [{"source_job": "SEG01-J01", "capture": {"mode": "end"}}]},
                    "SEG02-J02": {
                        "inherit_from": "SEG02-J01", "remove": ["<Picture 3>"],
                        "add": ["<Picture 1>"]}}})

            def facts(job_id):
                return ka._reference_media_facts(root, job_id, route="drama",
                                                 scope_tokens={job_id})

            first = facts("SEG01-J01")
            self.assertEqual([r["asset_id"] for r in first["asset_files"]], ["identity_main"])
            self.assertEqual(first["asset_files"][0]["file"], "assets/main.png")
            self.assertEqual(first["asset_files"][0]["status"], "available")
            self.assertEqual(first["asset_files"][0]["controls"], ["identity"])
            self.assertEqual(first["asset_files"][0]["preserve"], ["face"])
            self.assertEqual(first["runtime_refs"], [])

            local = facts("SEG01-J02")
            self.assertEqual([r["asset_id"] for r in local["asset_files"]],
                             ["identity_main", "ref_b"])

            rebound = facts("SEG02-J01")
            self.assertEqual([r["asset_id"] for r in rebound["asset_files"]], ["alt_main"])
            self.assertEqual(len(rebound["runtime_refs"]), 1)
            self.assertEqual(rebound["runtime_refs"][0]["source_job"], "SEG01-J01")
            self.assertEqual(rebound["runtime_refs"][0]["status"], "pending")
            self.assertFalse(rebound["runtime_refs"][0]["media_exists"])
            self.assertIn("runtime_refs/SEG02-J01_SEG01-J01_1.png",
                          rebound["runtime_refs"][0]["media_path"])

            context = {"context_refs": {"window": {"active_before": 1, "active_after": 0}}}
            (root / "prompts").mkdir()
            (root / "prompts/job01.md").write_text("earlier shot", encoding="utf8")
            ka._enrich_drama_writing_context(root, context, "SEG02-J01")
            neighbors = context["neighbor_context"]
            self.assertEqual([r["job_id"] for r in neighbors["previous"]], ["SEG01-J02"])
            self.assertEqual([r["job_id"] for r in neighbors["linked"]], ["SEG01-J01"])
            self.assertEqual(neighbors["linked"][0]["prompt_text"], "earlier shot")

            inherited_reference = facts("SEG02-J02")
            self.assertEqual([r["asset_id"] for r in inherited_reference["asset_files"]],
                             ["identity_main", "ref_extra"])


if __name__ == "__main__":
    unittest.main()
