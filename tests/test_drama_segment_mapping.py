"""短剧审计的配对与定位：按段 id 配对，不靠数组下标。

评审提的问题：plan 的 job 列表和 project.json 的 scenes 列表原先按下标配对，
两个文件顺序不同（总数相同）时会把提示词审到错的 Job 上，100 段的审计结果整片错位。
另外钉住两条口径：
- note 只是线索，退出码不受 note 影响；
- 美术 note 的名字说的是「关键词缺席」，不是「美术失败」。
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
import importlib.util


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


drama = load(REPO / "tools" / "h3_rules" / "drama.py", "drama_mapping_t")

BODY = ("integrated_multimodal_description:\n[Shot 1]\nA medium shot of two men at a table.\n"
        "overall_soundscape:\nRoom tone, a clock.\nnon_diegetic_music:\nN/A\n")


def job(jid: str) -> dict:
    return {"job_id": jid, "duration_seconds": 6, "h3_mode": "T2VA",
            "handoff_in": {"prompt_anchor": "hand on the file"},
            "handoff_out": {"prompt_anchor": "leaning over the table"}}


def plan(jobs: list[dict]) -> dict:
    return {"schema_version": "drama-director-plan/v2",
            "scenes": [{"scene_id": "SC01", "art_direction": {}, "jobs": jobs}],
            "dialogue_lines": []}


def project(segments: list[dict]) -> dict:
    return {"scenes": segments}


class SegmentMappingTests(unittest.TestCase):
    def run_audit(self, plan_doc: dict, proj_doc: dict) -> dict:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "task" / "drama").mkdir(parents=True)
            (root / "task" / "drama" / "drama-plan.json").write_text(
                json.dumps(plan_doc, ensure_ascii=False), encoding="utf-8")
            (root / "project.json").write_text(json.dumps(proj_doc, ensure_ascii=False),
                                               encoding="utf-8")
            import io
            import contextlib
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = drama.main(["--root", str(root), "--json"])
            return {"code": code, "out": buf.getvalue()}

    def test_order_mismatch_is_paired_by_id_not_position(self):
        # 计划 S01→S02；工程里 S02 排在前面。按 id 配对，不该报缺段。
        out = self.run_audit(plan([job("S01"), job("S02")]),
                             project([{"id": "S02", "prompt": BODY},
                                      {"id": "S01", "prompt": BODY}]))
        data = json.loads(out["out"])
        codes = [e["code"] for e in data["errors"]]
        self.assertNotIn("E_SEGMENT_ID_MISSING", codes)
        self.assertNotIn("E_JOB_COUNT", codes)
        locs = [n["loc"] for n in data["notes"]]
        self.assertIn("segments[S01]", locs)
        self.assertIn("segments[S02]", locs)

    def test_prompt_is_read_from_the_right_segment(self):
        # S02 的提示词里有它自己的台词；顺序打乱后仍应对到 S02 上。
        out = self.run_audit(plan([job("S01"), job("S02")]),
                             project([{"id": "S02", "prompt": BODY + '"Where did you get it?"\n'},
                                      {"id": "S01", "prompt": BODY}]))
        data = json.loads(out["out"])
        invented = [n for n in data["notes"] if n["code"] == "N_LINE_INVENTED"]
        self.assertEqual([n["loc"] for n in invented], ["segments[S02]"])

    def test_missing_segment_is_an_error(self):
        out = self.run_audit(plan([job("S01"), job("S02")]),
                             project([{"id": "S01", "prompt": BODY}]))
        data = json.loads(out["out"])
        codes = [e["code"] for e in data["errors"]]
        self.assertIn("E_SEGMENT_ID_MISSING", codes)
        self.assertEqual(out["code"], 1)

    def test_duplicate_segment_id_is_an_error(self):
        out = self.run_audit(plan([job("S01")]),
                             project([{"id": "S01", "prompt": BODY},
                                      {"id": "S01", "prompt": BODY}]))
        data = json.loads(out["out"])
        self.assertIn("E_SEGMENT_ID_DUPLICATE", [e["code"] for e in data["errors"]])

    def test_missing_ids_fall_back_with_a_note(self):
        out = self.run_audit(plan([job("S01")]),
                             project([{"prompt": BODY}]))
        data = json.loads(out["out"])
        self.assertIn("N_SEGMENT_ID_ABSENT", [n["code"] for n in data["notes"]])

    def test_seam_method_is_only_a_migration_note(self):
        plan_doc = plan([job("S01")])
        plan_doc["scenes"][0]["jobs"][0]["seam_method"] = "tail_frame"
        out = self.run_audit(plan_doc, project([{"id": "S01", "prompt": BODY}]))
        data = json.loads(out["out"])
        note = next(n for n in data["notes"] if n["code"] == "N_SEAM_METHOD_MIGRATION_ONLY")
        self.assertIn("continuity_mode", note["msg"])
        self.assertEqual(out["code"], 0)

    def test_notes_never_change_the_exit_code(self):
        # 交接锚点故意不复述 → 产生 note，但退出码仍为 0。
        out = self.run_audit(plan([job("S01")]), project([{"id": "S01", "prompt": BODY}]))
        data = json.loads(out["out"])
        self.assertTrue(any(n["code"].startswith("N_HANDOFF") for n in data["notes"]))
        self.assertEqual(out["code"], 0)
        self.assertEqual(data["errors"], [])

    def test_art_note_is_named_as_keyword_absence(self):
        plan_doc = plan([job("S01")])
        plan_doc["scenes"][0]["art_direction"] = {"depth": "shallow focus on the hand"}
        out = self.run_audit(plan_doc, project([{"id": "S01", "prompt": BODY}]))
        data = json.loads(out["out"])
        codes = [n["code"] for n in data["notes"]]
        self.assertIn("N_ART_CHANNEL_KEYWORD_ABSENT", codes)
        self.assertNotIn("N_ART_UNREALIZED", codes)

    def test_note_footer_says_it_is_not_a_repair_order(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "task" / "drama").mkdir(parents=True)
            (root / "task" / "drama" / "drama-plan.json").write_text(
                json.dumps(plan([job("S01")]), ensure_ascii=False), encoding="utf-8")
            (root / "project.json").write_text(
                json.dumps(project([{"id": "S01", "prompt": BODY}]), ensure_ascii=False),
                encoding="utf-8")
            report = root / "audit.md"
            import io
            import contextlib
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                drama.main(["--root", str(root), "--report", "audit.md"])
            text = report.read_text(encoding="utf-8")
            self.assertIn("note 不是返修命令", text)
            self.assertIn("note 是审计线索", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
