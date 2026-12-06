# -*- coding: utf-8 -*-
"""Tests for the dance quality system (design draft). Kept out of the repo's own tests/ on purpose:
`python -I -X utf8 -B -m unittest discover -s dance-quality-system/tests`

Every compliance gate gets a mutation test: change the example so that exactly one rule is
broken and assert the checker reports it. A gate without such a test would be a claim, not a gate.
"""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SYSTEM = ROOT / "dance-quality-system"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, SYSTEM / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load("check_composition")
builder = load("build_catalogs")
LIB_LINES = checker.load_library(checker.DEFAULT_LIBRARY)
ENTRIES, PROBLEMS, COUNTS = checker.build_registry(LIB_LINES, checker.CATALOG_DIR)
REG = checker.Registry(ENTRIES)

# Every gate the checker emits while this module runs is recorded here; the last test class
# asserts that none of the declared gates went untriggered (see ZzGateCoverageTests).
EMITTED: set[str] = set()


def _recording(factory):
    def gate(code, where, message):
        EMITTED.add(code)
        return factory(code, where, message)
    return gate


checker.error, checker.warning = _recording(checker.error), _recording(checker.warning)

try:
    import jsonschema
except ImportError:  # the repo's own tests are stdlib-only; schema checks are a bonus
    jsonschema = None


def example(part: str) -> dict:
    return json.loads((SYSTEM / "examples" / f"segment-01.{part}.json").read_text(encoding="utf-8"))


def codes(issues, level=None) -> set[str]:
    return {item["code"] for item in issues if level is None or item["level"] == level}


def run(comp=None, sb="given", score="given"):
    comp = example("composition") if comp is None else comp
    sb = example("storyboard") if sb == "given" else sb
    score = example("score") if score == "given" else score
    with contextlib.redirect_stdout(io.StringIO()):
        return checker.run_check(comp, sb, score, REG, LIB_LINES)


def motions(comp) -> list:
    return comp["segments"][0]["motions"]


def shots(sb) -> list:
    return sb["segments"][0]["shots"]


def mutated(change, sb="given", score="given"):
    comp = example("composition")
    change(comp)
    return run(comp, sb, score)


def errors_of(change, **kwargs) -> set[str]:
    return codes(mutated(change, **kwargs)[0], "ERROR")


class ExampleTests(unittest.TestCase):
    def test_example_passes_with_only_the_honest_warning(self):
        issues, metrics, _ctx = run()
        self.assertEqual(codes(issues, "ERROR"), set(), [i for i in issues if i["level"] == "ERROR"])
        self.assertEqual(codes(issues, "WARN"), {"MUSIC-UNVERIFIED"})

    def test_example_metrics(self):
        _issues, metrics, _ctx = run()
        self.assertEqual(metrics["motions"], 4)
        self.assertEqual(metrics["motion_types"], 4)
        self.assertEqual(metrics["body_groups"], 4)
        self.assertEqual(metrics["heroes"], 1)
        self.assertEqual(metrics["shots"], 4)
        self.assertEqual(metrics["viewpoints"], 4)
        self.assertEqual(metrics["camera_moves"], 4)
        self.assertEqual(metrics["transitions"], 2)

    def test_templates_are_scaffolds_that_do_not_pass_untouched(self):
        def template(name):
            return json.loads((SYSTEM / "templates" / f"{name}.template.json").read_text(encoding="utf-8"))

        self.assertIn("SOURCE-QUOTE", codes(run(template("composition"), None, None)[0], "ERROR"))
        self.assertIn("SB-SECONDS", codes(run(None, template("storyboard"), None)[0], "ERROR"))
        self.assertIn("SCORE-COMPLIANCE-STALE", codes(run(None, "given", template("evaluation"))[0], "ERROR"))


class TokenAndBeatTests(unittest.TestCase):
    def test_token_boundaries(self):
        self.assertTrue(checker.has_token("### C8 连环平转高潮链", "C8"))
        self.assertTrue(checker.has_token("E6 附:视角词纪律", "E6 附"))
        self.assertFalse(checker.has_token("C80", "C8"))
        self.assertFalse(checker.has_token("HERO-CHAIN-C8", "C8"))
        self.assertFalse(checker.has_token("D016-A1", "A1"))
        self.assertFalse(checker.has_token("I.10", "I.1"))

    def test_beats_from_titles(self):
        self.assertEqual(checker.chain_beats("C8 连环平转高潮链(8拍｜全片唯一高潮)"), (8.0, 8.0))
        self.assertEqual(checker.chain_beats("C1 提沉起势链(4-8拍｜所有古风的呼吸引擎)"), (4.0, 8.0))
        self.assertEqual(checker.chain_beats("C35 五圈行进连环平转链(8.5拍｜高潮)"), (8.5, 8.5))
        self.assertIsNone(checker.chain_beats("E2 动作→运镜映射表(10 对)"))

    def test_bands_and_decisions(self):
        self.assertEqual(checker.band_of(100), "电影级设计目标")
        self.assertEqual(checker.band_of(90), "电影级设计目标")
        self.assertEqual(checker.band_of(89.9), "可进入生成")
        self.assertEqual(checker.band_of(80), "可进入生成")
        self.assertEqual(checker.band_of(79.9), "需要修改")
        self.assertEqual(checker.band_of(70), "需要修改")
        self.assertEqual(checker.band_of(69.9), "需要重新设计")
        self.assertEqual(checker.band_of(60), "需要重新设计")
        self.assertEqual(checker.band_of(59.9), "不予通过")
        self.assertEqual(checker.decision_of(85, True), "approve")
        self.assertEqual(checker.decision_of(75, True), "repair")
        self.assertEqual(checker.decision_of(65, True), "redesign")
        self.assertEqual(checker.decision_of(99, False), "reject")


class CatalogTests(unittest.TestCase):
    def test_every_catalog_id_is_proven_against_the_library(self):
        self.assertEqual([p for p in PROBLEMS if p["level"] == "ERROR"], [])
        self.assertGreaterEqual(len(ENTRIES), 600)
        self.assertEqual(COUNTS[checker.ORIGINAL] + COUNTS[checker.ALIAS], len(ENTRIES))
        self.assertEqual(ENTRIES["C8"]["line"], 350)
        self.assertEqual(ENTRIES["C8"]["kind"], checker.ORIGINAL)
        self.assertEqual(ENTRIES["HERO-CHAIN-C8"]["kind"], checker.ALIAS)
        self.assertEqual(ENTRIES["HERO-CHAIN-C8"]["anchor"], ENTRIES["C8"]["anchor"])

    def test_the_library_never_numbers_the_f_section_items_so_they_are_aliases(self):
        self.assertNotIn("F1", ENTRIES)
        self.assertEqual(ENTRIES["ROUTINE-DUAL-1"]["kind"], checker.ALIAS)

    def test_catalogs_on_disk_are_what_the_generator_builds(self):
        catalogs, provenance = builder.build_all()
        for name, (text, _count) in catalogs.items():
            self.assertEqual((SYSTEM / "catalogs" / name).read_text(encoding="utf-8"), text, name)
        self.assertEqual((SYSTEM / "catalogs" / checker.PROVENANCE_NAME).read_text(encoding="utf-8"), provenance)

    def test_the_published_catalogs_stay_slim(self):
        # 目录是给 agent 读的：只留四列（编号 / 类型 / 名称 / 要点），锚点与逐字引句在机器专用的出处文件里
        for name in checker.CATALOGS:
            text = (SYSTEM / "catalogs" / name).read_text(encoding="utf-8")
            header = [ln for ln in text.splitlines() if ln.startswith("| 编号")][0]
            self.assertEqual(header, "| 编号 | 类型 | 名称 | 要点 |", name)

    def registry_with(self, name: str, transform, prov_transform=None) -> list[dict]:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for catalog in checker.CATALOGS:
                shutil.copy(SYSTEM / "catalogs" / catalog, folder / catalog)
            prov_path = folder / checker.PROVENANCE_NAME
            shutil.copy(SYSTEM / "catalogs" / checker.PROVENANCE_NAME, prov_path)
            path = folder / name
            path.write_text(transform(path.read_text(encoding="utf-8")), encoding="utf-8")
            if prov_transform is not None:
                prov_path.write_text(prov_transform(prov_path.read_text(encoding="utf-8")), encoding="utf-8")
            _entries, problems, _counts = checker.build_registry(LIB_LINES, folder)
            return problems

    def add_row(self, catalog: str, row: str, record: dict | None = None) -> tuple:
        """A row in the published catalog plus its provenance record (both needed to reach the gate)."""
        def text_transform(text):
            return text.replace("\n共 ", row + "\n共 ")

        def prov_transform(text):
            data = json.loads(text)
            if record is not None:
                data[catalog][record["id"]] = {k: record[k] for k in ("kind", "name", "note", "anchor", "quote")}
            return json.dumps(data, ensure_ascii=False, indent=1) + "\n"

        return text_transform, prov_transform

    def test_fabricated_quote_is_rejected(self):
        row = "| SHOT-FAKE-01 | 索引别名 | 伪造 | 备注 |\n"
        record = {"id": "SHOT-FAKE-01", "kind": "索引别名", "name": "伪造", "note": "备注",
                  "anchor": "E2 动作→运镜映射表(10 对)", "quote": "这句原文里根本没有"}
        text_t, prov_t = self.add_row("shot-catalog.md", row, record)
        problems = self.registry_with("shot-catalog.md", text_t, prov_t)
        self.assertIn("CAT-QUOTE", codes(problems))

    def test_fabricated_anchor_is_rejected(self):
        row = "| SHOT-FAKE-02 | 索引别名 | 伪造 | 备注 |\n"
        record = {"id": "SHOT-FAKE-02", "kind": "索引别名", "name": "伪造", "note": "备注",
                  "anchor": "库里没有这个标题", "quote": "任意引句"}
        text_t, prov_t = self.add_row("shot-catalog.md", row, record)
        problems = self.registry_with("shot-catalog.md", text_t, prov_t)
        self.assertIn("CAT-ANCHOR", codes(problems))

    def test_a_row_without_provenance_is_rejected(self):
        row = "| SHOT-FAKE-06 | 索引别名 | 无出处 | 备注 |\n"
        text_t, prov_t = self.add_row("shot-catalog.md", row, None)
        problems = self.registry_with("shot-catalog.md", text_t, prov_t)
        self.assertIn("CAT-PROV-MISSING", codes(problems))

    def test_a_row_that_disagrees_with_its_provenance_is_rejected(self):
        # 改已发布行里的名字，出处文件里还是原名 —— 两边必须对得上
        def rename(text):
            return "".join(
                ("| C8 | 原编号 | 名字被改了 | 要点被改了 |\n" if line.startswith("| C8 |") else line + "\n")
                for line in text.split("\n"))
        problems = self.registry_with("motion-catalog.md", rename)
        self.assertIn("CAT-ROW-MISMATCH", codes(problems))

    def test_broken_provenance_file_is_rejected(self):
        problems = self.registry_with("shot-catalog.md", lambda text: text,
                                       lambda text: "{ this is not json")
        self.assertIn("CAT-PROV-BROKEN", codes(problems))

    def test_alias_may_not_collide_with_library_numbering(self):
        # D001 appears in the library text ("存量 D001-D015") but is not a catalog id, so it is a collision here.
        row = "| D001 | 索引别名 | 冒充 | 备注 |\n"
        record = {"id": "D001", "kind": "索引别名", "name": "冒充", "note": "备注",
                  "anchor": builder.A_M, "quote": "D016"}
        text_t, prov_t = self.add_row("routine-catalog.md", row, record)
        problems = self.registry_with("routine-catalog.md", text_t, prov_t)
        self.assertIn("CAT-ALIAS-COLLISION", codes(problems))

    def test_forged_original_numbering_is_rejected(self):
        anchor = "F. 同曲异构双版本纪律(宅舞 vs 抖舞,5 条)"
        row = "| F1 | 原编号 | 冒充原始编号 | 备注 |\n"
        record = {"id": "F1", "kind": "原编号", "name": "冒充原始编号", "note": "备注",
                  "anchor": anchor, "quote": "同一拍网格,两套密度"}
        text_t, prov_t = self.add_row("routine-catalog.md", row, record)
        problems = self.registry_with("routine-catalog.md", text_t, prov_t)
        self.assertIn("CAT-ORIGINAL-TOKEN", codes(problems))

    def test_deleting_a_row_cannot_hide_a_chain(self):
        problems = self.registry_with("motion-catalog.md", lambda text: "".join(
            line + "\n" for line in text.split("\n") if not line.startswith("| C8 |")))
        self.assertIn("CAT-COVERAGE", codes(problems))

    def test_table_shape_kind_and_uniqueness(self):
        def with_row(row):
            return lambda text: text.replace("\n共 ", row + "\n共 ")

        cases = {
            "CAT-SHAPE": "| SHOT-FAKE-04 | 索引别名 | 只有三列 |\n",
            "CAT-KIND": "| SHOT-FAKE-05 | 别名 | 类型取值不合法 | 备注 |\n",
            "CAT-ID-DUP": "| C8 | 索引别名 | 与动作链编号重复 | 备注 |\n",
        }
        for code, row in cases.items():
            with self.subTest(code=code):
                self.assertIn(code, codes(self.registry_with("shot-catalog.md", with_row(row))))

    def test_missing_catalog_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            for catalog in checker.CATALOGS[:-1]:
                shutil.copy(SYSTEM / "catalogs" / catalog, Path(tmp) / catalog)
            shutil.copy(SYSTEM / "catalogs" / checker.PROVENANCE_NAME, Path(tmp) / checker.PROVENANCE_NAME)
            _entries, problems, _counts = checker.build_registry(LIB_LINES, Path(tmp))
            self.assertIn("CAT-MISSING", codes(problems))
            self.assertIn("CAT-COVERAGE", codes(problems))


class FindTests(unittest.TestCase):
    def test_find_reports_kind_and_library_line(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = checker.main(["find", "提沉"])
        self.assertEqual(code, 0)
        self.assertIn("C1\t原编号\tmotion\tL312", buffer.getvalue())

    def test_find_can_scope_to_a_catalog(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            checker.main(["find", "平转", "--catalog", "hero"])
        self.assertIn("HERO-CHAIN-C8", buffer.getvalue())
        self.assertNotIn("\nC7\t", buffer.getvalue())


class IdGateTests(unittest.TestCase):
    def test_unknown_chain(self):
        self.assertIn("CHAIN-UNKNOWN", errors_of(lambda c: motions(c)[1].__setitem__("chain", "C99")))

    def test_archive_action_number_is_not_a_chain(self):
        found = errors_of(lambda c: motions(c)[1].__setitem__("chain", "D016-A3"))
        self.assertIn("CHAIN-ARCHIVE-ID", found)
        self.assertNotIn("CHAIN-UNKNOWN", found)

    def test_alias_is_not_an_expandable_chain(self):
        self.assertIn("CHAIN-NOT-ORIGINAL", errors_of(lambda c: motions(c)[1].__setitem__("chain", "HERO-CHAIN-C8")))

    def test_chain_repeated(self):
        self.assertIn("CHAIN-REPEAT", errors_of(lambda c: motions(c)[1].__setitem__("chain", "C1")))

    def test_floor_layer_must_be_declared(self):
        self.assertIn("FLOOR-UNDECLARED", errors_of(lambda c: motions(c)[0].__setitem__("role", "floor")))

    def test_declared_floor_layer_may_repeat(self):
        def change(comp):
            comp["floor_layer"] = {"chains": ["C1"], "reason": "开场与收束各用一次同一条待机链"}
            motions(comp)[0]["role"] = "floor"
            motions(comp)[1]["chain"] = "C1"
            motions(comp)[1]["role"] = "floor"
        found = errors_of(change)
        self.assertNotIn("CHAIN-REPEAT", found)
        self.assertNotIn("FLOOR-UNDECLARED", found)

    def test_source_must_prove_the_entry_was_read(self):
        self.assertIn("SOURCE-READ", errors_of(lambda c: motions(c)[0]["source"].__setitem__("read_status", "index_only")))
        self.assertIn("SOURCE-LINE", errors_of(lambda c: motions(c)[0]["source"].__setitem__("heading_line", 999)))
        self.assertIn("SOURCE-QUOTE", errors_of(lambda c: motions(c)[0]["source"].__setitem__("entry_quote", "库里没有这句分解文字")))

    def test_wrong_line_for_a_real_chain(self):
        found = errors_of(lambda c: motions(c)[1]["source"].__setitem__("heading_line", 312))  # C1's line, not C2's
        self.assertIn("SOURCE-LINE", found)


class PermissionTests(unittest.TestCase):
    def test_l0_forbids_any_adaptation(self):
        def change(comp):
            motions(comp)[0]["adaptations"] = [{"field": "speed", "from": "原速", "to": "更慢", "reason": "测试"}]
        self.assertIn("L0-ADAPTATION", errors_of(change))

    def test_l1_may_adapt_non_core_fields(self):
        def change(comp):
            comp["permission"]["level"] = "L1"
            motions(comp)[0]["adaptations"] = [{"field": "speed", "from": "原速", "to": "更慢", "reason": "跟音乐的呼吸"}]
        self.assertEqual(codes(mutated(change)[0], "ERROR"), set())

    def test_l1_may_not_touch_the_core_mechanism(self):
        for field in checker.CORE_FIELDS:
            def change(comp, field=field):
                comp["permission"]["level"] = "L1"
                motions(comp)[0]["adaptations"] = [{"field": field, "from": "原", "to": "改", "reason": "测试"}]
            self.assertIn("L1-CORE", errors_of(change), field)

    def test_adaptation_needs_from_to_reason(self):
        def change(comp):
            comp["permission"]["level"] = "L1"
            motions(comp)[0]["adaptations"] = [{"field": "speed", "from": "慢", "to": "", "reason": "测试"}]
        self.assertIn("ADAPTATION-FORM", errors_of(change))

    def test_l2_requires_explicit_authorization(self):
        def change(comp):
            comp["permission"]["level"] = "L2"
        found = errors_of(change)
        self.assertIn("L2-NO-AUTH", found)

    def test_custom_motion_is_forbidden_below_l2(self):
        def change(comp):
            motions(comp)[0]["chain"] = None
            motions(comp)[0]["custom"] = {"name": "测试自创", "reason": "库里没有合适的动链"}
        self.assertIn("CUSTOM-NOT-ALLOWED", errors_of(change))

    def test_authorized_l2_allows_a_fully_expanded_custom_motion(self):
        def change(comp):
            comp["permission"]["level"] = "L2"
            comp["permission"]["authorization"] = {"granted": True, "by": "user", "note": "测试用授权"}
            motions(comp)[0]["chain"] = None
            motions(comp)[0]["source"] = None
            motions(comp)[0]["custom"] = {"name": "测试自创", "reason": "库里没有合适的动链"}
        self.assertEqual(codes(mutated(change)[0], "ERROR"), set())


class ExpansionAndWindowTests(unittest.TestCase):
    def test_every_element_is_required(self):
        for key in checker.TEN:
            def change(comp, key=key):
                motions(comp)[0]["expansion"].pop(key)
            self.assertIn("EXPANSION-MISSING" if key == "state" else "EXPANSION-THIN", errors_of(change), key)

    def test_a_name_plus_adjectives_is_not_an_expansion(self):
        self.assertIn("EXPANSION-THIN", errors_of(lambda c: motions(c)[0]["expansion"].__setitem__("force_source", "流畅")))

    def test_window_cannot_be_shorter_than_the_chain(self):
        found = errors_of(lambda c: motions(c)[3].__setitem__("range", [10.0, 12.0]))
        self.assertIn("WINDOW-OVERLOAD", found)

    def test_window_has_a_floor(self):
        self.assertIn("WINDOW-TOO-SHORT", errors_of(lambda c: motions(c)[0].__setitem__("range", [0.0, 0.4])))

    def test_exact_window_is_not_flagged_as_stretched(self):
        self.assertNotIn("WINDOW-STRETCHED", codes(mutated(lambda c: motions(c)[0].__setitem__("range", [0.0, 2.5]))[0]))

    def test_stretched_window_is_flagged(self):
        # At 192 BPM a beat is 0.3125s, so a 4-beat chain does not fill 2.5s any more.
        self.assertIn("WINDOW-STRETCHED", codes(mutated(lambda c: c["work"].__setitem__("bpm", 192))[0], "WARN"))

    def test_motions_may_not_overlap(self):
        self.assertIn("MOTION-OVERLAP", errors_of(lambda c: motions(c)[1].__setitem__("range", [2.0, 5.0])))

    def test_rotation_needs_axis_and_angular_momentum(self):
        def change(comp):
            expansion = motions(comp)[3]["expansion"]
            for key in checker.TEN:
                if key != "state":
                    expansion[key] = "这里是一段用于测试的展开文字，没有任何与旋转支撑相关的内容"
        self.assertIn("ROT-AXIS", codes(mutated(change)[0], "WARN"))

    def test_tags_must_come_from_the_vocabulary(self):
        self.assertIn("TAGS-TYPES", errors_of(lambda c: motions(c)[0]["tags"].__setitem__("move_types", ["杂技"])))
        self.assertIn("TAGS-LEVEL", errors_of(lambda c: motions(c)[0]["tags"].__setitem__("level", "空中")))

    def test_title_hints_at_an_untagged_move_type(self):
        self.assertIn("TAG-TITLE", codes(mutated(lambda c: motions(c)[3]["tags"].__setitem__("move_types", ["造型定格"]))[0], "WARN"))


class ContinuityTests(unittest.TestCase):
    def test_out_state_must_equal_next_in_state(self):
        def change(comp):
            motions(comp)[1]["expansion"]["state"]["in"] = "另一个状态描述，与上一链的出态对不上"
        self.assertIn("STATE-BREAK", errors_of(change))

    def test_hold_pose_must_match_its_neighbours(self):
        self.assertIn("STATE-BREAK", errors_of(lambda c: c["segments"][0]["holds"][0].__setitem__("pose", "另一个姿势描述文字")))

    def test_hold_may_not_overlap_a_motion(self):
        self.assertIn("HOLD-OVERLAP", errors_of(lambda c: c["segments"][0]["holds"][0].__setitem__("range", [7.0, 10.0])))

    def test_uncovered_time_is_flagged(self):
        def change(comp):
            motions(comp)[2]["range"] = [5.0, 7.0]
            comp["segments"][0]["holds"][0]["range"] = [7.2, 10.0]
        self.assertIn("GAP-UNCOVERED", codes(mutated(change)[0], "WARN"))

    def test_reset_entry_releases_cross_segment_continuity(self):
        def change(comp):
            second = copy.deepcopy(comp["segments"][0])
            second["id"], second["entry"], second["reset_reason"] = "SEG02", "reset", "新场景新姿势直接进"
            for motion in second["motions"]:
                motion["id"] = motion["id"][0] + "9" + motion["id"][2:]
                motion["role"], motion["hero"] = "main", None  # the copied segment is not a second hero
            second["motions"][0]["expansion"]["state"]["in"] = "完全不同的入态描述文字内容"
            comp["segments"].append(second)
            comp["work"]["duration_seconds"] = 30.0
            comp["sections"][0]["segment_ids"].append("SEG02")
        self.assertNotIn("STATE-BREAK", errors_of(change, sb=None, score=None))

        def same_without_reset(comp):
            change(comp)
            comp["segments"][1]["entry"] = "continue"
        self.assertIn("STATE-BREAK", errors_of(same_without_reset, sb=None, score=None))


class HeroTests(unittest.TestCase):
    def hero_error(self, change) -> set[str]:
        return errors_of(lambda c: change(c["segments"][0]["motions"][3]["hero"]))

    def test_hero_block_is_mandatory_for_a_hero_motion(self):
        self.assertIn("HERO-MISSING", errors_of(lambda c: motions(c)[3].pop("hero")))

    def test_hero_needs_a_music_peak(self):
        self.assertIn("HERO-PEAK", self.hero_error(lambda h: h["music_peak"].__setitem__("time", 99)))
        self.assertIn("HERO-PEAK", self.hero_error(lambda h: h["music_peak"].__setitem__("event", "")))

    def test_hero_needs_a_visual_purpose(self):
        self.assertIn("HERO-PURPOSE", self.hero_error(lambda h: h.__setitem__("visual_purpose", "")))

    def test_writing_rules_are_not_selectable_heroes(self):
        for hid in ("HERO-G5-VALUE", "G0", "HERO-G3-TECH"):
            self.assertIn("HERO-ID", self.hero_error(lambda h, hid=hid: h.__setitem__("hero_id", hid)), hid)

    def test_hero_id_must_match_the_motion(self):
        self.assertIn("HERO-MISMATCH", self.hero_error(lambda h: h.__setitem__("hero_id", "HERO-CHAIN-C35")))

    def test_family_grade_template(self):
        self.assertIn("HERO-FAMILY", self.hero_error(lambda h: h.__setitem__("family", "SPIN")))
        self.assertIn("HERO-GRADE", self.hero_error(lambda h: h.__setitem__("feasibility", "X")))
        self.assertIn("HERO-TEMPLATE", self.hero_error(lambda h: h.__setitem__("template", "HERO-99")))

    def test_lock_must_sit_inside_the_motion(self):
        self.assertIn("HERO-LOCK", self.hero_error(lambda h: h.__setitem__("lock", [9.0, 9.3])))

    def test_lock_window_and_high_risk_are_warnings(self):
        warns = codes(mutated(lambda c: c["segments"][0]["motions"][3]["hero"].__setitem__("lock", [13.75, 14.75]))[0], "WARN")
        self.assertIn("HERO-LOCK-WINDOW", warns)
        warns = codes(mutated(lambda c: c["segments"][0]["motions"][3]["hero"].__setitem__("feasibility", "S"))[0], "WARN")
        self.assertIn("HERO-HIGH-RISK", warns)


class StructureTests(unittest.TestCase):
    def test_unknown_routine(self):
        self.assertIn("ROUTINE-UNKNOWN", errors_of(lambda c: c["routines"][0].__setitem__("routine_id", "ROUTINE-NOPE")))

    def test_full_dance_needs_a_routine_and_an_arc(self):
        def change(comp):
            comp["work"]["scope"] = "full"
            comp["routines"], comp["sections"] = [], []
        found = errors_of(change)
        self.assertIn("ROUTINE-MISSING", found)
        self.assertIn("SECTION-MISSING", found)

    def test_arc_only_moves_forward(self):
        def change(comp):
            comp["sections"] = [{"id": "SEC01", "role": "高光", "segment_ids": ["SEG01"]},
                                {"id": "SEC02", "role": "发展", "segment_ids": ["SEG02"]}]
        found = errors_of(change)
        self.assertIn("SECTION-ORDER", found)
        self.assertIn("SECTION-SEGMENT", found)

    def test_one_climax_only(self):
        def change(comp):
            comp["sections"] = [{"id": "SEC01", "role": "高光", "segment_ids": ["SEG01"]},
                                {"id": "SEC02", "role": "高光", "segment_ids": ["SEG02"]}]
        self.assertIn("SECTION-HIGHLIGHT", errors_of(change))

    def test_every_segment_belongs_to_a_section(self):
        self.assertIn("SECTION-COVERAGE", errors_of(lambda c: c.__setitem__("sections", [])))

    def test_duration_and_segment_length(self):
        self.assertIn("WORK-DURATION", errors_of(lambda c: c["work"].__setitem__("duration_seconds", 14.0)))
        self.assertIn("SEG-SECONDS", errors_of(lambda c: c["segments"][0].__setitem__("seconds", 16.0)))

    def test_three_layers_must_be_written(self):
        self.assertIn("LAYER-MISSING", errors_of(lambda c: c["work"].__setitem__("persistent_layer", "")))

    def test_library_baselines_are_warnings(self):
        self.assertIn("DENSITY", codes(mutated(lambda c: c["work"].__setitem__("style", "宅舞"))[0], "WARN"))

        def three_rotations(comp):
            motions(comp)[0]["chain"], motions(comp)[0]["source"]["heading_line"] = "C7", 345
            motions(comp)[1]["chain"], motions(comp)[1]["source"]["heading_line"] = "C37", 521
        self.assertIn("ROTATION-BUDGET", codes(mutated(three_rotations)[0], "WARN"))

    def test_declared_gap(self):
        def change(comp):
            comp["gaps"] = [{"layer": "SHOT", "need": "普通跪姿全景", "workaround": "用 SHOT-FULL-BODY 代替"}]
        self.assertEqual(codes(mutated(change)[0], "ERROR"), set())
        self.assertIn("GAP-FORM", errors_of(lambda c: c.__setitem__("gaps", [{"layer": "SHOT"}])))


class StoryboardTests(unittest.TestCase):
    def test_storyboard_is_required_per_segment(self):
        self.assertIn("SB-SEGMENT-MISSING", errors_of(lambda c: None, sb={"schema": "storyboard/v1", "segments": []}))
        self.assertIn("SB-NOT-GIVEN", codes(run(sb=None)[0], "WARN"))

    def test_final_requires_a_storyboard(self):
        self.assertIn("SB-MISSING", errors_of(lambda c: c.__setitem__("status", "final"), sb=None))

    def test_shots_must_cover_the_segment_without_gaps(self):
        sb = example("storyboard")
        shots(sb)[1]["start"] = 5.5
        self.assertIn("SB-COVERAGE", codes(run(sb=sb)[0], "ERROR"))

    def test_shot_ids_follow_time_order(self):
        sb = example("storyboard")
        shots(sb)[1]["id"] = "SEG01-SH99"
        self.assertIn("SB-SHOT-ID", codes(run(sb=sb)[0], "ERROR"))

    def test_storyboard_seconds_match_the_composition(self):
        sb = example("storyboard")
        sb["segments"][0]["seconds"] = 14.0
        self.assertIn("SB-SECONDS", codes(run(sb=sb)[0], "ERROR"))

    def shot_errors(self, index, change) -> set[str]:
        sb = example("storyboard")
        change(shots(sb)[index])
        return codes(run(sb=sb)[0], "ERROR")

    def test_shot_ids_must_exist(self):
        self.assertIn("SB-SHOT-UNKNOWN", self.shot_errors(0, lambda s: s.__setitem__("shot_id", "SHOT-MADE-UP")))
        self.assertIn("SB-SHOT-UNKNOWN", self.shot_errors(0, lambda s: s.__setitem__("shot_id", None)))

    def test_missing_shot_component_can_be_declared_as_a_gap(self):
        def change(comp):
            comp["gaps"] = [{"layer": "SHOT", "need": "普通跪姿全景", "workaround": "先用全身景"}]
        sb = example("storyboard")
        shots(sb)[0]["shot_id"] = None
        self.assertNotIn("SB-SHOT-UNKNOWN", codes(mutated(change, sb=sb)[0], "ERROR"))

    def test_viewpoint_is_an_i_chapter_number(self):
        self.assertIn("SB-VIEWPOINT", self.shot_errors(0, lambda s: s["camera"].__setitem__("viewpoint", "I.30")))
        self.assertIn("SB-VIEWPOINT", self.shot_errors(0, lambda s: s["camera"].__setitem__("viewpoint", "I.23")))

    def test_camera_and_transition_numbers_must_exist(self):
        self.assertIn("SB-CAMERA-UNKNOWN", self.shot_errors(0, lambda s: s["camera"].__setitem__("movement", "CAM-ZOOM-X")))
        self.assertIn("SB-TRANSITION-UNKNOWN", self.shot_errors(1, lambda s: s.__setitem__("transition_in", "TR-NOPE")))
        self.assertIn("SB-TRANSITION-KIND", self.shot_errors(1, lambda s: s.__setitem__("transition_in", "CAM-E1-07")))
        self.assertIn("SB-TRANSITION-MISSING", self.shot_errors(1, lambda s: s.__setitem__("transition_in", None)))

    def test_delivery_contract_fields(self):
        for key in ("music_event", "motion_detail", "subject", "visual_goal", "start_state", "end_state", "handoff_point"):
            self.assertIn("SB-FIELD", self.shot_errors(0, lambda s, key=key: s.__setitem__(key, "")), key)
        self.assertIn("CAMERA-FIELD", self.shot_errors(0, lambda s: s["camera"].__setitem__("path", "")))

    def test_motion_refs(self):
        self.assertIn("SB-MOTION-UNKNOWN", self.shot_errors(0, lambda s: s.__setitem__("motion_refs", ["M99"])))
        self.assertIn("MOTION-UNCOVERED", self.shot_errors(0, lambda s: s.__setitem__("motion_refs", ["M02"])))
        self.assertIn("SB-MOTION-REF", self.shot_errors(0, lambda s: s.__setitem__("motion_refs", [])))

    def test_camera_trigger_shares_the_motion_timecode(self):
        self.assertIn("CAMERA-TRIGGER", self.shot_errors(0, lambda s: s["camera"].__setitem__("trigger_time", 1.0)))
        self.assertIn("CAMERA-TRIGGER", self.shot_errors(0, lambda s: s["camera"].__setitem__("trigger_ref", "M03")))
        self.assertIn("CAMERA-TRIGGER", self.shot_errors(0, lambda s: s["camera"].pop("trigger_time")))

    def test_cut_inside_a_motion_needs_match_on_action(self):
        def cut_at(sb, transition):
            shots(sb)[2]["end"] = 10.6
            shots(sb)[3]["start"] = 10.6
            shots(sb)[3]["transition_in"] = transition
        sb = example("storyboard")
        cut_at(sb, "TR-DB-CUT")
        self.assertIn("CUT-MID-MOTION", codes(run(sb=sb)[0], "ERROR"))
        sb = example("storyboard")
        cut_at(sb, "TR-MATCH-ACTION")
        self.assertNotIn("CUT-MID-MOTION", codes(run(sb=sb)[0], "ERROR"))

    def test_states_line_up_across_cuts(self):
        self.assertIn("SB-STATE-BREAK", self.shot_errors(1, lambda s: s.__setitem__("start_state", "别的状态描述文字")))
        self.assertIn("SB-STATE-ENTRY", self.shot_errors(0, lambda s: s.__setitem__("start_state", "别的起幅状态文字")))

    def test_scene_reset_cuts_start_from_a_new_pose(self):
        sb = example("storyboard")
        shots(sb)[1]["transition_in"] = "TR-WHITE-FLASH"
        shots(sb)[1]["start_state"] = "白闪之后的另一个姿势"
        self.assertNotIn("SB-STATE-BREAK", codes(run(sb=sb)[0], "ERROR"))

    def test_single_shot_segment_needs_a_reason(self):
        sb = example("storyboard")
        only = shots(sb)[0]
        only["end"], only["motion_refs"] = 15.0, ["M01", "M02", "M03", "M04"]
        sb["segments"][0]["shots"] = [only]
        self.assertIn("SB-SINGLE-TAKE-REASON", codes(run(sb=sb)[0], "ERROR"))
        sb["segments"][0]["single_take_reason"] = "一个固定机位看完整段，让提沉呼吸成为唯一的节奏"
        # the example score cites SH02–SH04, which no longer exist: it must be withheld here
        self.assertEqual(codes(run(sb=sb, score=None)[0], "ERROR"), set())

    def shot_warnings(self, index, change) -> set[str]:
        sb = example("storyboard")
        change(shots(sb)[index])
        return codes(run(sb=sb)[0], "WARN")

    def test_angle_adjectives(self):
        self.assertIn("ANGLE-ADJECTIVE", self.shot_warnings(0, lambda s: s["camera"].__setitem__("position", s["camera"]["position"] + " low angle")))
        self.assertIn("ANGLE-ADJECTIVE", self.shot_warnings(0, lambda s: s["camera"].__setitem__("geometry", "镜头上仰 15 度朝向她的上身与面部，透视自然可信")))
        self.assertNotIn("ANGLE-ADJECTIVE", self.shot_warnings(0, lambda s: s["camera"].__setitem__("geometry", "机位位于她正前方偏右约 40 度的位置，光轴接近水平方向，全身都完整入画")))

    def test_top_down_only_for_concept_shots(self):
        self.assertIn("TOP-DOWN", self.shot_warnings(1, lambda s: s["camera"].__setitem__("viewpoint", "I.9")))
        self.assertNotIn("TOP-DOWN", self.shot_warnings(1, lambda s: (s["camera"].__setitem__("viewpoint", "I.9"), s.__setitem__("concept_shot", True))))

    def test_orbit_only_on_rotation(self):
        self.assertIn("ORBIT-NO-ROTATION", self.shot_warnings(1, lambda s: s["camera"].__setitem__("movement", "CAM-E7-04")))

    def test_short_shot(self):
        def shorten(index, shot):
            if index == 2:
                shot["end"] = 10.8
            else:
                shot["start"] = 10.8
        sb = example("storyboard")
        shorten(2, shots(sb)[2])
        shorten(3, shots(sb)[3])
        self.assertIn("SHOT-SHORT", codes(run(sb=sb)[0], "WARN"))

    def test_monotony_hints(self):
        sb = example("storyboard")
        for shot in shots(sb)[1:]:
            shot["camera"]["viewpoint"], shot["camera"]["movement"], shot["size"] = "I.12", "CAM-E2-01", "full"
        shots(sb)[3]["camera"]["trigger_time"] = 10.0
        self.assertIn("MONOTONY-CAMERA", codes(run(sb=sb)[0], "WARN"))

        sb = example("storyboard")
        for shot in shots(sb):
            shot["camera"]["viewpoint"], shot["camera"]["movement"], shot["size"] = "I.12", None, "full"
        self.assertIn("MONOTONY-STATIC", codes(run(sb=sb)[0], "WARN"))

    def test_shot_density_hint(self):
        sb = example("storyboard")
        template = shots(sb)[3]  # static camera: nothing to re-trigger
        dense = []
        for index in range(15):
            shot = copy.deepcopy(template)
            shot.update(id=f"SEG01-SH{index + 1:02d}", start=float(index), end=float(index + 1), motion_refs=["M01"])
            shot["transition_in"] = None if index == 0 else "TR-DB-CUT"
            shot["transition_note"] = None if index == 0 else "测试用硬切，衔接关系说明文字"
            dense.append(shot)
        sb["segments"][0]["shots"] = dense
        self.assertIn("SHOT-DENSE", codes(run(sb=sb)[0], "WARN"))


class ScoreTests(unittest.TestCase):
    def score_errors(self, change, comp_change=None) -> set[str]:
        score = example("score")
        change(score)
        comp = example("composition")
        if comp_change:
            comp_change(comp)
        return codes(run(comp, "given", score)[0], "ERROR")

    def test_arithmetic_is_recomputed(self):
        def bump(score):
            score["dimensions"][2]["score"] = 9
        found = self.score_errors(bump)
        self.assertIn("SCORE-ARITHMETIC", found)
        self.assertIn("SCORE-TOTAL", found)

    def test_band_and_decision_are_recomputed(self):
        self.assertIn("SCORE-BAND", self.score_errors(lambda s: s.__setitem__("band", "需要修改")))
        self.assertIn("SCORE-DECISION", self.score_errors(lambda s: s.__setitem__("decision", "repair")))

    def test_reviewer_must_be_independent(self):
        self.assertIn("REVIEWER-INDEPENDENT", self.score_errors(lambda s: s["reviewer"].__setitem__("involved_in_choreography", True)))
        self.assertIn("REVIEWER-ROLE", self.score_errors(lambda s: s["reviewer"].__setitem__("role", "director_ai")))
        self.assertIn("SELF-REVIEW", self.score_errors(lambda s: s["reviewer"].__setitem__("id", "director-A")))

    def test_evidence_must_be_locatable(self):
        self.assertIn("SCORE-REF", self.score_errors(lambda s: s["dimensions"][0]["evidence"][0].__setitem__("ref", "SEG09")))
        self.assertIn("SCORE-EVIDENCE", self.score_errors(lambda s: s["dimensions"][0].__setitem__("evidence", [])))
        self.assertIn("SCORE-EVIDENCE-NOTE", self.score_errors(lambda s: s["dimensions"][0]["evidence"][0].__setitem__("note", "好")))
        self.assertIn("SCORE-REF", self.score_errors(lambda s: s["repair_suggestions"][0].__setitem__("ref", "NOWHERE")))

    def test_artistry_parts_sum(self):
        self.assertIn("SCORE-ARTISTRY-SUM", self.score_errors(lambda s: s["dimensions"][6]["parts"].__setitem__("visual_theme", 2.5)))
        self.assertIn("SCORE-ARTISTRY-PART", self.score_errors(lambda s: s["dimensions"][6]["parts"].__setitem__("visual_theme", 2.3)))

    def test_all_eight_dimensions(self):
        self.assertIn("SCORE-DIMENSION-MISSING", self.score_errors(lambda s: s["dimensions"].pop(0)))
        self.assertIn("SCORE-DIMENSION-UNKNOWN", self.score_errors(lambda s: s["dimensions"][0].__setitem__("key", "vibes")))

    def test_compliance_cannot_be_masked_by_a_high_score(self):
        found = self.score_errors(lambda s: None, comp_change=lambda c: motions(c)[1].__setitem__("chain", "C99"))
        self.assertIn("CHAIN-UNKNOWN", found)
        self.assertIn("SCORE-COMPLIANCE-MASK", found)

    def test_stale_compliance_claim(self):
        def claim_failed(score):
            score["compliance"]["passed"] = False
            score["decision"] = "reject"
        self.assertIn("SCORE-COMPLIANCE-STALE", self.score_errors(claim_failed))

    def test_final_needs_a_score(self):
        self.assertIn("FINAL-WITHOUT-SCORE", errors_of(lambda c: c.__setitem__("status", "final"), score=None))

    def test_final_needs_a_passing_score(self):
        def scaled(score, factor):
            """A consistent score at another level: artistry follows its rounded parts."""
            total = 0.0
            for dimension in score["dimensions"]:
                key = dimension["key"]
                maximum = checker.DIMENSIONS[key]
                if key == "artistry":
                    for part in dimension["parts"]:
                        dimension["parts"][part] = round(dimension["parts"][part] * factor * 2) / 2
                    dimension["score"] = sum(dimension["parts"].values())
                else:
                    dimension["score"] = round(dimension["score"] * factor * 2) / 2
                dimension["deductions"] = [] if dimension["score"] == maximum else [
                    {"points": maximum - dimension["score"], "reason": "按比例下调用于测试"}]
                total += dimension["score"]
            score["total"] = total
            score["band"], score["decision"] = checker.band_of(total), checker.decision_of(total, True)

        def verified(comp):
            comp["status"] = "final"
            comp["work"]["music"]["beat_verified"] = True
        self.assertEqual(self.score_errors(lambda s: scaled(s, 0.8), verified), {"FINAL-NOT-APPROVED"})
        self.assertEqual(self.score_errors(lambda s: scaled(s, 1.0), verified), set())

    def test_unverified_beats_block_a_final_plan(self):
        def unverified(comp):
            comp["status"] = "final"
            comp["work"]["music"]["beat_verified"] = False
        found = self.score_errors(lambda s: None, unverified)
        self.assertEqual(found, {"MUSIC-UNVERIFIED", "SCORE-COMPLIANCE-MASK"})


@unittest.skipUnless(jsonschema, "jsonschema is not installed; schema checks skipped")
class SchemaTests(unittest.TestCase):
    def validate(self, schema_name, data):
        schema = json.loads((SYSTEM / "schemas" / schema_name).read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(data), key=lambda e: list(e.absolute_path))
        return [f"{list(e.absolute_path)}: {e.message[:120]}" for e in errors]

    def test_examples_match_their_schemas(self):
        for part, schema in (("composition", "dance-composition.schema.json"), ("storyboard", "storyboard.schema.json"),
                             ("score", "dance-score.schema.json")):
            self.assertEqual(self.validate(schema, example(part)), [], part)

    def test_templates_match_their_schemas(self):
        for name, schema in (("composition", "dance-composition.schema.json"), ("storyboard", "storyboard.schema.json"),
                             ("evaluation", "dance-score.schema.json")):
            data = json.loads((SYSTEM / "templates" / f"{name}.template.json").read_text(encoding="utf-8"))
            self.assertEqual(self.validate(schema, data), [], name)

    def test_schemas_reject_unknown_fields_and_levels(self):
        data = example("composition")
        data["permission"]["level"] = "L3"
        self.assertTrue(self.validate("dance-composition.schema.json", data))
        data = example("composition")
        data["vibes"] = 10
        self.assertTrue(self.validate("dance-composition.schema.json", data))


COMPOSITION_CASES = [
    ("COMP-SCHEMA", None, lambda c: c.__setitem__("schema", "dance-composition/v2")),
    ("COMP-STATUS", None, lambda c: c.__setitem__("status", "approved")),
    ("WORK-SCOPE", None, lambda c: c["work"].__setitem__("scope", "snippet")),
    ("WORK-BPM", None, lambda c: c["work"].__setitem__("bpm", 0)),
    ("WORK-BPM-FAKE", None, lambda c: (c["work"]["music"].__setitem__("status", "unavailable"),
                                        c["work"].__setitem__("bpm", 120))),
    ("PERM-LEVEL", None, lambda c: c["permission"].__setitem__("level", "L3")),
    ("FLOOR-REASON", None, lambda c: c.__setitem__("floor_layer", {"chains": ["C1"]})),
    ("ROUTINE-ROLE", None, lambda c: c["routines"][0].__setitem__("role", "template")),
    ("ROUTINE-APPLIED", None, lambda c: c["routines"][0].__setitem__("how_applied", "")),
    ("SEG-ID", None, lambda c: c["segments"][0].__setitem__("id", "S1")),
    ("SEG-ID-DUP", None, lambda c: c["segments"].append(copy.deepcopy(c["segments"][0]))),
    ("SEG-ENTRY", None, lambda c: c["segments"][0].__setitem__("entry", "fade")),
    ("SEG-RESET-REASON", None, lambda c: c["segments"][0].__setitem__("entry", "reset")),
    ("SEG-EMPTY", None, lambda c: c["segments"][0].__setitem__("motions", [])),
    ("MOTION-ID", None, lambda c: motions(c)[0].__setitem__("id", "X1")),
    ("MOTION-ID-DUP", None, lambda c: motions(c)[1].__setitem__("id", "M01")),
    ("MOTION-RANGE", None, lambda c: motions(c)[0].__setitem__("range", [5.0, 2.5])),
    ("MOTION-RANGE", None, lambda c: motions(c)[0].__setitem__("range", [0.0, 20.0])),
    ("MOTION-ROLE", None, lambda c: motions(c)[0].__setitem__("role", "solo")),
    ("CHAIN-MISSING", None, lambda c: motions(c)[0].__setitem__("chain", "")),
    ("CUSTOM-CHAIN", None, lambda c: (c["permission"].update(level="L2", authorization={"granted": True, "by": "user", "note": "测试"}),
                                      motions(c)[0].__setitem__("custom", {"name": "自创", "reason": "测试用自创动作"}))),
    ("CUSTOM-FORM", None, lambda c: (c["permission"].update(level="L2", authorization={"granted": True, "by": "user", "note": "测试"}),
                                     motions(c)[0].__setitem__("chain", None), motions(c)[0].__setitem__("custom", {"name": "", "reason": ""}))),
    ("HERO-ROLE", None, lambda c: motions(c)[0].__setitem__("hero", copy.deepcopy(motions(c)[3]["hero"]))),
    ("HOLD-RANGE", None, lambda c: c["segments"][0]["holds"][0].__setitem__("range", [7.5, 16.0])),
    ("HOLD-POSE", None, lambda c: c["segments"][0]["holds"][0].__setitem__("pose", "")),
    ("TAGS-DYNAMICS", None, lambda c: motions(c)[0]["tags"].__setitem__("dynamics", "groovy")),
    ("TAGS-PARTS", None, lambda c: motions(c)[0]["tags"].__setitem__("body_parts", ["尾巴"])),
    ("SECTION-ID", None, lambda c: c["sections"][0].__setitem__("id", "PART1")),
    ("SECTION-ID-DUP", None, lambda c: c["sections"].append(copy.deepcopy(c["sections"][0]))),
    ("SECTION-ROLE", None, lambda c: c["sections"][0].__setitem__("role", "爆发")),
    ("HERO-COUNT", "WARN", lambda c: c["work"].__setitem__("scope", "full")),
    ("MONOTONY-DYNAMICS", "WARN", lambda c: [m["tags"].update(level="stand", dynamics="slow") for m in motions(c)]),
]

STORYBOARD_CASES = [
    ("SB-SCHEMA", None, lambda s: s.__setitem__("schema", "storyboard/v2")),
    ("SB-SEGMENT-UNKNOWN", None, lambda s: s["segments"][0].__setitem__("id", "SEG07")),
    ("SB-EMPTY", None, lambda s: s["segments"][0].__setitem__("shots", [])),
    ("SB-SHOT-RANGE", None, lambda s: shots(s)[1].__setitem__("end", 5.0)),
    ("SB-SIZE", None, lambda s: shots(s)[0].__setitem__("size", "huge")),
    ("SB-FIRST-TRANSITION", None, lambda s: shots(s)[0].__setitem__("transition_in", "TR-DB-CUT")),
    ("SB-TRANSITION-NOTE", None, lambda s: shots(s)[1].__setitem__("transition_note", "")),
    ("CAMERA-LOCK-UNKNOWN", None, lambda s: shots(s)[0]["camera"].__setitem__("locks", ["I.99"])),
    ("CUT-OFF-PHRASE", "WARN", lambda s: (shots(s)[1].__setitem__("end", 8.75), shots(s)[2].__setitem__("start", 8.75))),
    ("CUT-OFF-BEAT", "WARN", lambda s: (shots(s)[1].__setitem__("end", 8.9), shots(s)[2].__setitem__("start", 8.9))),
]

SCORE_CASES = [
    ("SCORE-SCHEMA", None, lambda s: s.clear()),
    ("REVIEWER-DATE", None, lambda s: s["reviewer"].__setitem__("reviewed_at", "")),
    ("SCORE-COMPLIANCE-FIELD", None, lambda s: s["compliance"].__setitem__("passed", "yes")),
    ("SCORE-DEDUCTION-FORM", None, lambda s: s["dimensions"][0].__setitem__("deductions", [{"points": 0, "reason": "测试"}])),
    ("SCORE-DIMENSION-DUP", None, lambda s: s["dimensions"].append(copy.deepcopy(s["dimensions"][0]))),
    ("SCORE-RANGE", None, lambda s: s["dimensions"][0].__setitem__("score", 20)),
    ("SCORE-SUBSCORE-SUM", None, lambda s: s["dimensions"][0].__setitem__("subscores", {"动力传递": 99})),
    ("SCORE-EVIDENCE-LAYER", "WARN", lambda s: [item.__setitem__("ref", "SEG01") for item in s["dimensions"][3]["evidence"]]),
    ("SCORE-SUGGESTION-FORM", None, lambda s: s["repair_suggestions"][0].__setitem__("fix", "")),
]


def issues_after(kind: str, change) -> list:
    """Run the example with one file changed by `change`."""
    if kind == "composition":
        return mutated(change)[0]
    if kind == "storyboard":
        sb = example("storyboard")
        change(sb)
        return run(sb=sb)[0]
    score = example("score")
    change(score)
    return run(score=score)[0]


class GateTableTests(unittest.TestCase):
    def test_field_level_gates(self):
        tables = (("composition", COMPOSITION_CASES), ("storyboard", STORYBOARD_CASES), ("score", SCORE_CASES))
        for kind, cases in tables:
            for code, level, change in cases:
                with self.subTest(kind=kind, code=code):
                    self.assertIn(code, codes(issues_after(kind, change), level), f"{code} was not reported")

    def test_jump_chain_needs_takeoff_and_landing(self):
        jump = next(entry for entry in ENTRIES.values() if entry["catalog"] == "motion-catalog.md" and entry["jump"])

        def change(comp):
            motion = motions(comp)[0]
            motion["chain"] = jump["id"]
            motion["source"].update(heading_line=jump["line"], entry_quote=jump["quote"])
        self.assertIn("JUMP-ABSORB", codes(mutated(change)[0], "WARN"))


class CommandLineTests(unittest.TestCase):
    def call(self, *argv) -> tuple[int, str]:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = checker.main(list(argv))
        return code, buffer.getvalue()

    def test_catalogs_command(self):
        code, out = self.call("catalogs")
        self.assertEqual(code, 0)
        self.assertIn("CATALOGS VERIFIED", out)

    def test_check_command_exit_codes(self):
        base = SYSTEM / "examples"
        code, out = self.call("check", str(base / "segment-01.composition.json"), "--storyboard", str(base / "segment-01.storyboard.json"),
                              "--score", str(base / "segment-01.score.json"))
        self.assertEqual(code, 0)
        self.assertIn("PASS", out)
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "broken.json"
            broken.write_text(json.dumps({"schema": "dance-composition/v1", "segments": []}), encoding="utf-8")
            code, out = self.call("check", str(broken))
            self.assertEqual(code, 1)
            self.assertIn("FAIL", out)
        self.assertEqual(self.call("check")[0], 2)

    def test_usage_and_json_output(self):
        self.assertEqual(self.call()[0], 2)
        self.assertEqual(self.call("nope")[0], 2)
        code, out = self.call("catalogs", "--json")
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["ok"])


class ZzGateCoverageTests(unittest.TestCase):
    """Runs last (classes run in alphabetical order): a gate no test ever triggers is a claim, not a gate."""

    def test_every_declared_gate_is_triggered_by_a_test(self):
        if len(EMITTED) < 100:
            self.skipTest("only meaningful when the whole module runs")
        with open(checker.__file__, encoding="utf-8") as handle:
            declared = set(re.findall(r'(?:error|warning|level)\("([A-Z][A-Z0-9-]+)"', handle.read()))
        self.assertEqual(sorted(declared - EMITTED), [])


if __name__ == "__main__":
    unittest.main()
