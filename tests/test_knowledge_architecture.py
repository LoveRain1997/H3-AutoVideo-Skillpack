# -*- coding: utf-8 -*-
"""HR-00 knowledge layering, on-demand loading and style isolation tests."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import knowledge_architecture as ka  # noqa: E402
import reading_receipt as rr  # noqa: E402


def _contract() -> dict:
    return json.loads((REPO / ka.CONTRACT_REL).read_text(encoding="utf-8"))


def _make_project(policy=None, files: dict | None = None) -> Path:
    root = Path(tempfile.mkdtemp(prefix="hr00_"))
    (root / "task").mkdir(parents=True, exist_ok=True)
    ctx = {"delivery_scope": "prompts"}
    if policy is not None:
        ctx["knowledge_policy"] = policy
    (root / "task/creative_context.json").write_text(json.dumps(ctx, ensure_ascii=False), encoding="utf-8")
    for rel, doc in (files or {}).items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return root


class KnowledgeArchitectureRepo(unittest.TestCase):
    def test_standalone_cards_expose_all_their_specialist_reference_pages(self):
        for skill in rr.STANDALONE_SKILLS:
            plan = rr.standalone_plan(skill)
            listed = {entry["path"] for entry in plan["on_demand"]}
            for source in (REPO/"skills"/skill/"references").glob("*.md"):
                self.assertIn(source.relative_to(REPO).as_posix(), listed, skill)


    def test_writing_briefs_are_scoped_and_full_reference_remains_optional(self):
        for skill, field in (("music-director", "歌曲"), ("story-developer", "故事"),
                             ("galgame-director", "互动"), ("asset-art-director", "画面"),
                             ("creative-orchestrator", "交付")):
            plan = rr.standalone_plan(skill)
            guide = plan["writing"]
            self.assertIn(field, guide["guidance"])
            self.assertNotIn("MIT License", str(guide))
            self.assertIn(guide["source"], {row["path"] for row in plan["on_demand"]})
            page = rr.reading_page(plan, guide["source"], section="## 2. 按任务落笔")
            self.assertIn(guide["guidance"][field], page["text"])
        self.assertNotIn("writing", rr.standalone_plan("intent-router"))
        blocked = rr.standalone_plan("galgame-director", excluded=["L2.anti_ai_slop"])
        self.assertNotIn("writing", blocked)
        self.assertNotIn(guide["source"], {row["path"] for row in blocked["on_demand"]})
        self.assertEqual(set(ka.writing_brief("dance", "final")["guidance"]), {"交付"})
        self.assertIsNone(ka.writing_brief("dance", "preflight"))

    def test_writing_exclusion_and_no_project_mutation(self):
        for policy in ({}, {"exclude": ["L2.anti_ai_slop"]}, {"exclude_layers": ["L2"]}):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "task").mkdir()
                ctx = root / "task/creative_context.json"
                ctx.write_text(json.dumps({"delivery_scope": "prompts", "knowledge_policy": policy}))
                before = ctx.read_bytes()
                plan = rr.reading_plan(root, "dance", "prompts")
                view = ka.writing_context(root, "dance")
                for doc in (plan, view):
                    self.assertEqual("writing" in doc, not policy)
                self.assertEqual(ctx.read_bytes(), before)
                self.assertEqual(list((root / "task").iterdir()), [ctx])
                self.assertNotIn("writing", rr.knowledge_browse("dance", root=root))

    def test_writing_missing_chapter_is_detected_before_distribution(self):
        contract = _contract()
        contract["progressive"]["writing_briefs"]["routes"]["dance"] = ["missing"]
        self.assertTrue(any("writing_briefs" in row["reason"] for row in ka.check_repo(contract)))

    def test_registry_and_indexes_are_complete(self):
        self.assertEqual(ka.check_repo(), [])
        self.assertEqual(ka.unlinked_skills(), [])
        contract = _contract()
        ents = ka.entries(contract)
        self.assertEqual(len(ents), 47)
        layers = {}
        for eid, entry in ents.items():
            layers.setdefault(entry["layer"], []).append(eid)
            self.assertRegex(eid, r"^L[123]\.[a-z0-9_]+$")
            self.assertTrue(entry["load_when"], eid)
            if entry["layer"] in ("L2", "L3"):
                self.assertTrue(entry["exclude_when"], eid)
            if entry.get("style"):
                self.assertEqual(entry["layer"], "L3", eid)
        self.assertEqual(len(layers["L1"]), 9)
        self.assertEqual(len(layers["L2"]), 28)
        self.assertEqual(len(layers["L3"]), 10)
        arch = ka.architecture(contract)
        self.assertEqual(sorted(arch["layers"]), ["L0", "L1", "L2", "L3"])
        self.assertEqual(sorted(arch["states"]), ["available", "excluded", "required", "selected"])
        self.assertEqual(len(arch["precedence"]), 6)
        self.assertIn("不能证明外部 AI", arch["honesty_boundary"])
        for rel in arch["indexes"]:
            self.assertTrue((REPO / rel).is_file(), rel)
        # 索引只给入口/条件，不展开正文（正文文件由 paths 登记）
        index_text = (REPO / ka.INDEX_REL).read_text(encoding="utf-8")
        for eid in ents:
            self.assertIn(eid, index_text)

    def test_hit_and_run_split_between_l2_and_l3(self):
        ents = ka.entries()
        for eid in ("L2.high_speed_camera", "L2.explosive_momentum", "L2.moving_hero",
                    "L2.emotional_montage", "L2.visual_scale_escalation",
                    "L2.front_mid_back_negative_space", "L2.combat_melee",
                    "L2.mobile_casting", "L2.multi_stage_energy"):
            self.assertEqual(ents[eid]["layer"], "L2", eid)
            self.assertFalse(ents[eid].get("style"), eid)
        case = ents["L3.hit_and_run_case"]
        self.assertEqual(case["layer"], "L3")
        self.assertTrue(case["style"])
        self.assertTrue(case["case"])
        self.assertEqual(case["status"], "not_packaged")
        self.assertEqual(case["paths"], [])
        for token in ("月轮", "墓园", "魔女", "巨兽", "非欧几何", "认知侵蚀"):
            self.assertIn(token, case["capability"] + case["title"])
        # 通用技法条目不得携带案例专属元素
        for eid, entry in ents.items():
            if entry["layer"] == "L2":
                text = json.dumps(entry, ensure_ascii=False)
                for token in ("月轮", "金色法阵", "墓园", "魔女", "非欧几何", "认知侵蚀"):
                    self.assertNotIn(token, text, f"{eid} carries L3 case element {token}")

    def test_style_knowledge_never_globally_required(self):
        contract = _contract()
        prog = contract["progressive"]
        ents = ka.entries(contract)
        l3_files = {p for eid, e in ents.items() if e["layer"] == "L3" for p in ka.entry_paths(e)}
        for name, lib in prog["knowledge_libraries"].items():
            if lib.get("layer") == "L3":
                self.assertFalse(lib.get("default_navigation", True), name)
        for row in prog.get("knowledge_sources_shared") or []:
            if row.get("layer") == "L3":
                self.assertEqual(row.get("selection"), "explicit", row.get("path"))
        for row in prog.get("knowledge_libraries", {}).get("combat", {}).get("files", []):
            self.assertNotIn("style-packs", row)
        # A forced regression: listing an L3 file in a default library or route-required surface must be caught.
        broken = copy.deepcopy(contract)
        broken["progressive"]["knowledge_libraries"]["style_packs"]["default_navigation"] = True
        broken["progressive"]["knowledge_libraries"]["camera"]["files"].append(
            "references/style-packs/ink-wash-wuxia.md")
        broken["progressive"]["on_demand"].append("references/style-packs/ink-wash-wuxia.md")
        codes = {i["code"] for i in ka.check_repo(broken)}
        self.assertIn("E_STYLE_DEFAULT_NAVIGATION", codes)
        self.assertIn("E_STYLE_LISTED_REQUIRED", codes)
        self.assertTrue(l3_files)


class KnowledgeStates(unittest.TestCase):
    def test_default_states_for_ordinary_dance(self):
        res = ka.resolve("dance")
        self.assertEqual(res["issues"], [])
        states = res["entry_states"]
        self.assertEqual(states["L1.dance_directing"], "required")
        self.assertEqual(states["L1.directing_judgment"], "required")
        self.assertEqual(states["L2.high_speed_camera"], "available")
        self.assertEqual(states["L2.combat_melee"], "available")
        self.assertEqual(states["L3.ink_wash_wuxia"], "excluded")
        self.assertEqual(states["L3.heavy_mecha_tokusatsu"], "excluded")
        self.assertEqual(states["L3.hit_and_run_case"], "excluded")
        self.assertEqual(res["states"]["selected"], [])
        self.assertEqual(len(res["states"]["excluded"]), 10)
        self.assertEqual(res["precedence"], ka.architecture()["precedence"])
        self.assertTrue(res["honesty_boundary"])

    def test_policy_select_exclude_and_layers(self):
        root = _make_project({"select": ["L2.high_speed_camera", "L3.ink_wash_wuxia"],
                              "exclude": ["L3.heavy_mecha_tokusatsu"]})
        res = ka.resolve("dance", root=root)
        self.assertEqual(res["issues"], [])
        self.assertEqual(res["entry_states"]["L2.high_speed_camera"], "selected")
        self.assertEqual(res["entry_states"]["L3.ink_wash_wuxia"], "selected")
        self.assertEqual(res["entry_states"]["L3.heavy_mecha_tokusatsu"], "excluded")
        self.assertEqual(res["entry_states"]["L2.visual_motif"], "available")
        # exclude_layers removes a whole layer and still conflicts with explicit select.
        root = _make_project({"exclude_layers": ["L2"], "select": ["L2.visual_motif"]})
        res = ka.resolve("dance", root=root)
        self.assertIn("E_KNOWLEDGE_POLICY_CONFLICT", {i["code"] for i in res["issues"]})
        self.assertEqual(res["entry_states"]["L2.visual_motif"], "excluded")
        self.assertEqual(res["states"]["selected"], [])
        # wildcard select must not pull default-excluded L3 into default navigation.
        root = _make_project({"select": ["L3.*"]})
        res = ka.resolve("dance", root=root)
        codes = {i["code"] for i in res["issues"]}
        self.assertIn("E_KNOWLEDGE_NOT_PACKAGED", codes)

    def test_policy_error_codes(self):
        cases = [
            ({"select": ["L2.does_not_exist"]}, "E_KNOWLEDGE_ID_UNKNOWN"),
            ({"select": ["L3.*.nope"]}, "E_KNOWLEDGE_POLICY_UNKNOWN_PATTERN"),
            ({"select": ["L3.magitek_fantasy"]}, "E_KNOWLEDGE_DEPENDENCY_MISSING"),
            ({"select": ["L3.victorian_romanticism"]}, "E_KNOWLEDGE_NOT_PACKAGED"),
            ({"select": ["L3.hit_and_run_case"]}, "E_KNOWLEDGE_NOT_PACKAGED"),
            ({"exclude_layers": ["L9"]}, "E_KNOWLEDGE_POLICY_INVALID"),
            ("not-an-object", "E_KNOWLEDGE_POLICY_INVALID"),
        ]
        for policy, code in cases:
            root = _make_project(policy)
            res = ka.resolve("dance", root=root)
            self.assertIn(code, {i["code"] for i in res["issues"]}, policy)
        # unreadable creative_context
        root = _make_project()
        (root / "task/creative_context.json").write_text("{broken", encoding="utf-8")
        res = ka.resolve("dance", root=root)
        self.assertIn("E_KNOWLEDGE_POLICY_UNREADABLE", {i["code"] for i in res["issues"]})

    def test_combat_and_vfx_events_are_independent_of_knowledge_selection(self):
        files = {"task/drama/drama-plan.json": {"scenes": [{
            "scene_id": "SC1",
            "combat_events": [{"event_id": "CBT-1"}],
            "vfx_events": [{"event_id": "VFX-1"}],
        }]}}
        missing = _make_project(None, files)
        codes = [i["code"] for i in ka.check_project(missing, "drama")]
        self.assertEqual(codes, [])
        linked = _make_project({"select": ["L2.combat_melee", "L2.vfx_directing"]}, files)
        codes = [i["code"] for i in ka.check_project(linked, "drama")]
        self.assertEqual(codes, [])

    def test_dependency_resolved_when_parent_selected(self):
        root = _make_project({"select": ["L2.vfx_directing", "L3.magitek_fantasy"]})
        res = ka.resolve("dance", root=root)
        self.assertEqual(res["issues"], [])
        self.assertEqual(res["entry_states"]["L3.magitek_fantasy"], "selected")

    def test_adding_l3_entries_does_not_grow_default_navigation(self):
        base = _contract()
        base_browse = rr.knowledge_browse("dance", contract=base)
        base_res = ka.resolve("dance", contract=base)
        extended = copy.deepcopy(base)
        for i in range(20):
            extended["progressive"]["knowledge_entries"][f"L3.future_style_{i}"] = {
                "layer": "L3", "title": f"未来风格 {i}", "capability": "cap", "routes": list(ka.VALID_ROUTES),
                "status": "not_packaged", "style": True, "case": False, "branch": False, "paths": [],
                "load_when": ["x"], "exclude_when": ["y"], "requires": [],
            }
        ext_browse = rr.knowledge_browse("dance", contract=extended)
        ext_res = ka.resolve("dance", contract=extended)
        self.assertEqual([row["name"] for row in ext_browse["libraries"]],
                         [row["name"] for row in base_browse["libraries"]])
        self.assertEqual(len(ext_browse["conditional_techniques"]), len(base_browse["conditional_techniques"]))
        self.assertEqual(len(ext_res["states"]["required"]), len(base_res["states"]["required"]))
        self.assertEqual(len(ext_res["states"]["available"]), len(base_res["states"]["available"]))
        self.assertEqual(len(ext_res["states"]["excluded"]), len(base_res["states"]["excluded"]) + 20)


class ReadingPlanIsolation(unittest.TestCase):
    def test_high_speed_only_when_selected(self):
        for route in ("dance", "drama"):
            for selected in (False, True):
                root = _make_project({"select": ["L2.high_speed_camera"]} if selected else None)
                focus = rr.reading_plan(root, route, "prompts")["focus_sources"]
                self.assertEqual(any(x["path"].endswith("blockbuster-density.md") for x in focus), selected)

    def test_ordinary_dance_plan_has_no_style_or_combat_paths(self):
        for policy in (None, {"exclude": ["L3.*", "L2.combat_melee", "L2.vfx_directing"]}):
            root = _make_project(policy)
            for stage in ("design", "prompts"):
                plan = rr.reading_plan(root, "dance", stage)
                all_paths = [row["path"] for bucket in ("current", "deferred", "on_demand", "excluded")
                             for row in plan[bucket]]
                for rel in all_paths:
                    self.assertNotIn("references/style-packs/", rel)
                    self.assertNotIn("references/source-library/action-vfx", rel)
                    self.assertNotIn("references/source-library/jushen-gaoda", rel)
                    self.assertNotIn("COMBAT-CHOREOGRAPHY.md", rel)
                    self.assertNotIn("VFX-DIRECTING.md", rel)
                know = plan["knowledge"]
                self.assertEqual(know["states"]["selected"], [])
                self.assertTrue(all(eid.startswith("L3.") for eid in ka.resolve("dance")["states"]["excluded"]))
                for eid in ka.resolve("dance")["states"]["excluded"]:
                    self.assertIn(eid, know["states"]["excluded"])
                if policy:
                    self.assertIn("L2.combat_melee", know["states"]["excluded"])
                    self.assertIn("L2.vfx_directing", know["states"]["excluded"])
                self.assertEqual(know["issues"], [])
                states_on_demand = {row.get("knowledge_state") for row in plan["on_demand"]
                                    if row.get("knowledge_state")}
                self.assertTrue(states_on_demand <= {"required", "selected"})

    def test_selected_l3_is_explicit_in_plan(self):
        root = _make_project({"select": ["L3.ink_wash_wuxia"]})
        plan = rr.reading_plan(root, "dance", "design")
        rows = {row["path"]: row for bucket in ("current", "deferred", "on_demand", "excluded")
                for row in plan[bucket]}
        rel = "references/style-packs/ink-wash-wuxia.md"
        self.assertIn(rel, rows)
        self.assertEqual(rows[rel].get("knowledge_state"), "selected")
        self.assertEqual(rows[rel].get("knowledge_entry"), "L3.ink_wash_wuxia")
        # still not universally required in the browse default libraries
        browse = rr.knowledge_browse("dance", root=root)
        self.assertNotIn("style_packs", [row["name"] for row in browse["libraries"]])
        self.assertIn("L3.ink_wash_wuxia", browse["states"]["selected"])
        card = rr.stage_execution_card(plan)
        self.assertEqual(card["knowledge_index"], "references/KNOWLEDGE_INDEX.md")
        self.assertIn("L3.ink_wash_wuxia", card["knowledge_states"]["selected"])
        self.assertNotIn("L3.ink_wash_wuxia", card["knowledge_states"]["excluded"])
        self.assertIn("L3.heavy_mecha_tokusatsu", card["knowledge_states"]["excluded"])


class ShotLevelIsolation(unittest.TestCase):
    def test_scope_binds_real_timeline_ids_group_and_full_chapter(self):
        shots = [{"id": "SEG01-SH01", "shot_id": "catalog", "start": 0, "end": 1,
                  "knowledge_refs": ["L2.high_speed_camera"]},
                 {"id": "SEG01-SH02", "shot_id": "catalog", "start": 1, "end": 2}]
        root = _make_project({"select": ["L2.high_speed_camera"]},
                             {"task/storyboard.json": {"segments": [{"id": "SEG01", "shots": shots}]}})
        intent = {"style_brief": {"shot_groups": [{"container_id": "SEG01", "shots": ["SEG01-SH01"],
                                                   "purpose": "reacquire"}]}}
        ctx = ka.direction_scope(root, "dance", intent)
        self.assertEqual(ctx["shots"][0]["source"], "task/storyboard.json#/segments/0/shots/0")
        self.assertEqual(ctx["shots"][0]["groups"], [0])
        f = ctx["modules"]["L2.high_speed_camera"]["files"][0]
        self.assertGreater(f["end_line"], f["start_line"])
        self.assertEqual(len(f["sha256"]), 64)
        local = ka.direction_scope(root, "dance", intent, shot_ids=["SEG01-SH02"])
        self.assertEqual(local["groups"], {})
        self.assertEqual(local["modules"], {})
        self.assertEqual(local["shots"][0]["knowledge"], [])


    def test_shot_injects_only_declared_authorized_modules(self):
        storyboard = {"segments": [{"id": "SEG01", "shots": [
            {"shot_id": "SH01", "knowledge_refs": ["L2.high_speed_camera"]},
            {"shot_id": "SH02"},
        ]}]}
        root = _make_project({"select": ["L2.high_speed_camera", "L3.ink_wash_wuxia"]},
                             {"task/storyboard.json": storyboard})
        ctx = ka.shot_context(root, "dance")
        self.assertEqual(ctx["issues"], [])
        self.assertEqual(ctx["status"], "OK")
        sh01, sh02 = {row["shot_id"]: row for row in ctx["shots"]}["SH01"], {row["shot_id"]: row for row in ctx["shots"]}["SH02"]
        self.assertEqual([row["id"] for row in sh01["injected"]], ["L2.high_speed_camera"])
        self.assertEqual(sh01["not_injected_project_selected"], ["L3.ink_wash_wuxia"])
        self.assertEqual(sh02["injected"], [])
        self.assertEqual(sorted(sh02["not_injected_project_selected"]),
                         ["L2.high_speed_camera", "L3.ink_wash_wuxia"])
        only = ka.shot_context(root, "dance", "SH02")
        self.assertEqual([row["shot_id"] for row in only["shots"]], ["SH02"])

    def test_shot_reference_violations(self):
        def run(policy, refs, route="dance", plan_rel="task/storyboard.json", doc=None):
            if doc is None:
                doc = {"segments": [{"id": "SEG01", "shots": [{"shot_id": "SH01", "knowledge_refs": refs}]}]}
            root = _make_project(policy, {plan_rel: doc})
            return ka.shot_context(root, route)

        # L3 not selected by project (default isolation).
        codes = {i["code"] for i in run(None, ["L3.ink_wash_wuxia"])["issues"]}
        self.assertIn("E_SHOT_KNOWLEDGE_EXCLUDED", codes)
        # L2 not selected by project -> unauthorized (available != selected).
        codes = {i["code"] for i in run(None, ["L2.high_speed_camera"])["issues"]}
        self.assertIn("E_SHOT_KNOWLEDGE_UNAUTHORIZED", codes)
        # explicitly excluded L2.
        codes = {i["code"] for i in run({"exclude": ["L2.high_speed_camera"]}, ["L2.high_speed_camera"])["issues"]}
        self.assertIn("E_SHOT_KNOWLEDGE_EXCLUDED", codes)
        # unknown ref and L1 ref.
        codes = {i["code"] for i in run(None, ["L9.nope", "L1.directing_judgment"])["issues"]}
        self.assertIn("E_KNOWLEDGE_REF_UNKNOWN", codes)
        self.assertIn("E_SHOT_KNOWLEDGE_INVALID_LAYER", codes)
        # dependency declared at project level but not in this shot nor project select is OK;
        # when neither declares it, the shot fails.
        codes = {i["code"] for i in run({"select": ["L3.magitek_fantasy"]}, ["L3.magitek_fantasy"])["issues"]}
        self.assertIn("E_KNOWLEDGE_DEPENDENCY_MISSING", codes)
        ctx = run({"select": ["L2.vfx_directing", "L2.mobile_casting", "L3.magitek_fantasy"]},
                  ["L3.magitek_fantasy", "L2.mobile_casting"])
        self.assertEqual(ctx["issues"], [])
        injected = {row["id"] for row in ctx["shots"][0]["injected"]}
        self.assertEqual(injected, {"L3.magitek_fantasy", "L2.mobile_casting"})
        self.assertEqual(ctx["shots"][0]["not_injected_project_selected"], ["L2.vfx_directing"])
        # wrong ref type
        codes = {i["code"] for i in run(None, "L2.high_speed_camera")["issues"]}
        self.assertIn("E_SHOT_KNOWLEDGE_REF_INVALID", codes)

    def test_cross_route_knowledge_can_be_selected_and_injected_into_shots(self):
        # L2.damped_kinetic_choreography has routes dance/motion_transfer; a drama MV with dialogue+dance
        # can explicitly select it and use it in shot knowledge_refs without business-route blocking.
        plan = {"scenes": [{"scene_id": "SC01", "shots": [
            {"shot_id": "D01", "knowledge_refs": ["L2.damped_kinetic_choreography"]},
        ]}]}
        root = _make_project({"select": ["L2.damped_kinetic_choreography"]},
                             {"task/drama/drama-plan.json": plan})
        ctx = ka.shot_context(root, "drama")
        self.assertEqual(ctx["issues"], [])
        self.assertEqual([r["id"] for r in ctx["shots"][0]["injected"]],
                         ["L2.damped_kinetic_choreography"])
        pol = ka.resolve("drama", root=root)
        self.assertIn("L2.damped_kinetic_choreography", pol["states"]["selected"])
        # Still without project select, shot refs for unselected L2 stays unauthorized (style/explicit policy intact).
        root2 = _make_project(None, {"task/drama/drama-plan.json": plan})
        ctx2 = ka.shot_context(root2, "drama")
        self.assertEqual(ctx2["shots"][0]["injected"], [])

    def test_drama_shot_and_dependency_via_shot_refs(self):
        plan = {"scenes": [{"scene_id": "SC01", "shots": [
            {"shot_id": "D01", "knowledge_refs": ["L2.vfx_directing", "L3.magitek_fantasy"]},
            {"shot_id": "D02", "knowledge_refs": ["L2.combat_melee"]},
        ]}]}
        root = _make_project({"select": ["L2.vfx_directing", "L3.magitek_fantasy"]},
                             {"task/drama/drama-plan.json": plan})
        ctx = ka.shot_context(root, "drama")
        # D01: parent declared at project + shot -> OK.
        rows = {row["shot_id"]: row for row in ctx["shots"]}
        self.assertEqual([i["id"] for i in rows["D01"]["injected"]], ["L2.vfx_directing", "L3.magitek_fantasy"])
        # D02: combat not selected at project -> unauthorized, and not injected.
        self.assertEqual({i["code"] for i in rows["D02"]["issues"]}, {"E_SHOT_KNOWLEDGE_UNAUTHORIZED"})
        self.assertEqual(rows["D02"]["injected"], [])
        issues = ka.check_project(root, "drama")
        self.assertEqual({i["code"] for i in issues}, {"E_SHOT_KNOWLEDGE_UNAUTHORIZED"})

    def test_motion_transfer_and_galgame_sources(self):
        transfer = {"segments": [{"segment_id": "T01", "knowledge_refs": ["L2.emotional_montage"]}]}
        root = _make_project({"select": ["L2.emotional_montage"]}, {"master/transfer-plan.json": transfer})
        ctx = ka.shot_context(root, "motion_transfer")
        self.assertEqual(ctx["issues"], [])
        self.assertEqual([row["id"] for row in ctx["shots"][0]["injected"]], ["L2.emotional_montage"])
        gal = {"scenes": [{"scene_id": "G01", "knowledge_refs": ["L3.victorian_romanticism"]}]}
        root = _make_project({"select": ["L3.ink_wash_wuxia"]}, {"task/galgame/story-master.json": gal})
        codes = {i["code"] for i in ka.shot_context(root, "galgame")["issues"]}
        # victorian is planned (not packaged) and not selected: reported, never injected.
        self.assertTrue(codes)
        self.assertIn("E_KNOWLEDGE_NOT_PACKAGED", codes)

    def test_no_plan_is_not_an_error(self):
        root = _make_project(None)
        ctx = ka.shot_context(root, "dance")
        self.assertEqual(ctx["status"], "NO_PLAN")
        self.assertEqual(ctx["issues"], [])



class FilmAestheticsKnowledge(unittest.TestCase):
    """Film-aesthetics L2 entries and the isolated cosmic-horror L3 style pack."""

    def test_l2_aesthetics_entries_are_catalogued_and_optional(self):
        ents = ka.entries()
        expected = {
            "L2.cinematic_composition": ("COMPOSITION.md", "## 1. 先定视觉中心"),
            "L2.visual_motif": ("VISUAL-NARRATIVE.md", "## 1. 视觉母题"),
            "L2.color_narrative": ("VISUAL-NARRATIVE.md", "## 4. 跨镜头色彩叙事"),
            "L2.visual_scale_progression": ("VISUAL-NARRATIVE.md", "## 3. 跨镜头视觉尺度控制"),
            "L2.lighting_reveal": ("LIGHTING-REVEAL.md", "## 0. 先做实现方式选择"),
            "L2.slow_rhythm_accents": ("SLOW-SONG-ACCENTS.md", "## 1. 四种可独立或叠加的卡点"),
            "L2.damped_kinetic_choreography": ("DAMPED-KINETIC-CHOREOGRAPHY.md", "## 01 专业认知"),
        }
        for eid, (filename, locator) in expected.items():
            entry = ents[eid]
            self.assertEqual(entry["layer"], "L2", eid)
            self.assertFalse(entry.get("style"), eid)
            self.assertEqual(entry["status"], "packaged", eid)
            self.assertTrue(entry["paths"], eid)
            self.assertEqual(Path(entry["paths"][0]["path"]).name, filename, eid)
            self.assertIn(locator, entry["paths"][0].get("locator", ""), eid)
            self.assertTrue((REPO / entry["paths"][0]["path"]).is_file(), eid)
        # default: available, not required, not excluded — and selectable per project.
        res = ka.resolve("dance")
        self.assertEqual(res["issues"], [])
        for eid in expected:
            self.assertEqual(res["entry_states"][eid], "available", eid)
        root = _make_project({"select": list(expected)})
        res = ka.resolve("dance", root=root)
        self.assertEqual(res["issues"], [])
        for eid in expected:
            self.assertEqual(res["entry_states"][eid], "selected", eid)

    def test_composition_and_visual_narrative_docs(self):
        # Engineering gate checks packaging and catalog anchors, not evolving art prose.
        comp = (REPO / "references/film-directing-knowledge/COMPOSITION.md").read_text(encoding="utf-8")
        vis = (REPO / "references/film-directing-knowledge/VISUAL-NARRATIVE.md").read_text(encoding="utf-8")
        self.assertTrue(comp.strip() and vis.strip())
        entries = ka.entries()
        for eid in ("L2.cinematic_composition", "L2.visual_motif", "L2.color_narrative",
                    "L2.visual_scale_progression"):
            for path in entries[eid]["paths"]:
                self.assertTrue((REPO / path["path"]).is_file(), eid)
                self.assertTrue(path.get("locator"), eid)
        # Cross-reference from prompt guidance stays a structural link.
        density = REPO / "skills/h3-multimodal-prompt/references/blockbuster-density.md"
        self.assertIn("VISUAL-NARRATIVE.md", density.read_text(encoding="utf-8"))

    def test_cosmic_horror_is_packaged_but_isolated_by_default(self):
        ents = ka.entries()
        entry = ents["L3.cosmic_horror"]
        self.assertEqual(entry["layer"], "L3")
        self.assertTrue(entry["style"])
        self.assertEqual(entry["status"], "packaged")
        self.assertEqual([p["path"] for p in entry["paths"]], ["references/style-packs/cosmic-horror.md"])
        self.assertTrue((REPO / entry["paths"][0]["path"]).is_file())
        # Art theory prose is not frozen here; isolation and explicit selection are the contracts.
        # default for a normal project: excluded, never in default libraries or reading plan.
        res = ka.resolve("dance")
        self.assertEqual(res["entry_states"]["L3.cosmic_horror"], "excluded")
        browse = rr.knowledge_browse("dance")
        self.assertNotIn("style_packs", [row["name"] for row in browse["libraries"]])
        plan = rr.reading_plan(_make_project(None), "dance", "design")
        paths = [row["path"] for bucket in ("current", "deferred", "on_demand", "excluded") for row in plan[bucket]]
        self.assertNotIn("references/style-packs/cosmic-horror.md", paths)
        # explicit project selection: selected, available to declared shots only.
        root = _make_project({"select": ["L3.cosmic_horror", "L2.cinematic_composition", "L2.color_narrative"]})
        res = ka.resolve("dance", root=root)
        self.assertEqual(res["issues"], [])
        self.assertEqual(res["entry_states"]["L3.cosmic_horror"], "selected")
        plan = rr.reading_plan(root, "dance", "design")
        rows = {row["path"]: row for bucket in ("current", "deferred", "on_demand", "excluded") for row in plan[bucket]}
        self.assertEqual(rows["references/style-packs/cosmic-horror.md"].get("knowledge_state"), "selected")
        # a shot that does not declare it never receives it.
        sb = {"segments": [{"id": "SEG01", "shots": [
            {"shot_id": "SH01", "knowledge_refs": ["L2.cinematic_composition"]},
            {"shot_id": "SH02"},
        ]}]}
        sroot = _make_project({"select": ["L3.cosmic_horror", "L2.cinematic_composition"]}, {"task/storyboard.json": sb})
        ctx = ka.shot_context(sroot, "dance")
        self.assertEqual(ctx["issues"], [])
        rows = {row["shot_id"]: row for row in ctx["shots"]}
        self.assertEqual([i["id"] for i in rows["SH01"]["injected"]], ["L2.cinematic_composition"])
        self.assertEqual(rows["SH01"]["not_injected_project_selected"], ["L3.cosmic_horror"])
        self.assertEqual(rows["SH02"]["injected"], [])
        self.assertIn("L3.cosmic_horror", rows["SH02"]["not_injected_project_selected"])

    def test_schemas_accept_optional_still_design_and_visual_motif(self):
        import jsonschema
        drama = json.loads((REPO / "schemas/drama-plan-v2.schema.json").read_text(encoding="utf-8"))
        self.assertNotIn("still_design", drama["definitions"]["shot"]["properties"])
        thesis = drama["properties"]["directorial_thesis"]
        self.assertIn("visual_motif", thesis["properties"])
        self.assertNotIn("visual_motif", thesis.get("required", []))
        storyboard = json.loads((REPO / "dance-quality-system/schemas/storyboard.schema.json").read_text(encoding="utf-8"))
        sb_shot = storyboard["$defs"]["shot"]
        # Minimal execution contract (v2): artistic still design lives in the director manuscript.
        self.assertNotIn("still_design", sb_shot["properties"])
        legacy = json.loads((REPO / "dance-quality-system/schemas/storyboard.v1.schema.json").read_text(encoding="utf-8"))
        self.assertIn("still_design", legacy["$defs"]["shot"]["properties"])
        self.assertNotIn("still_design", legacy["$defs"]["shot"].get("required", []))

class KnowledgeCli(unittest.TestCase):
    def _run(self, *args):
        proc = subprocess.run([sys.executable, str(REPO / "scripts/h3av.py"), "knowledge", *args],
                              cwd=str(REPO), capture_output=True, text=True, encoding="utf-8")
        return proc

    def test_check_repo_cli(self):
        proc = self._run("check", "--repo")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["status"], "PASS")
        self.assertEqual(doc["issues"], [])
        self.assertIn("不证明", doc["note"])

    def test_context_and_check_project_cli(self):
        storyboard = {"segments": [{"id": "SEG01", "shots": [
            {"shot_id": "SH01", "knowledge_refs": ["L2.high_speed_camera"]}]}]}
        good = _make_project({"select": ["L2.high_speed_camera"]}, {"task/storyboard.json": storyboard})
        proc = self._run("context", "--project", str(good), "--route", "dance", "--shot", "SH01")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual([row["id"] for row in doc["shots"][0]["injected"]], ["L2.high_speed_camera"])
        self.assertTrue(doc["note"])
        proc = self._run("check", "--project", str(good), "--route", "dance")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["status"], "PASS")
        bad = _make_project(None, {"task/storyboard.json": storyboard})
        proc = self._run("check", "--project", str(bad), "--route", "dance")
        self.assertEqual(proc.returncode, 1)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["status"], "BLOCKED")
        self.assertIn("E_SHOT_KNOWLEDGE_UNAUTHORIZED", {i["code"] for i in doc["issues"]})

    def test_lighting_reveal_is_browsable_and_searchable(self):
        contract = _contract()
        library = contract["progressive"]["knowledge_libraries"]["lighting_reveal"]
        self.assertEqual(library["layer"], "L2")
        self.assertFalse(library["default_navigation"])
        self.assertEqual(library["routes"], ["dance", "drama", "motion_transfer"])
        self.assertEqual(library["files"], ["references/film-directing-knowledge/LIGHTING-REVEAL.md"])
        browse = self._run("browse", "--route", "dance")
        self.assertEqual(browse.returncode, 0, browse.stdout + browse.stderr)
        rows = json.loads(browse.stdout)["conditional_techniques"]
        entry = next((row for row in rows if row["id"] == "L2.lighting_reveal"), None)
        self.assertIsNotNone(entry)
        self.assertEqual(entry["state"], "available")
        search = self._run("search", "--library", "lighting_reveal", "剪影 光")
        self.assertEqual(search.returncode, 0, search.stdout + search.stderr)
        self.assertGreater(json.loads(search.stdout)["total"], 0)
        slow_lib = contract["progressive"]["knowledge_libraries"]["slow_accents"]
        self.assertEqual(slow_lib["layer"], "L2")
        self.assertFalse(slow_lib["default_navigation"])
        slow_search = self._run("search", "--library", "slow_accents", "慢歌 卡点")
        self.assertEqual(slow_search.returncode, 0, slow_search.stdout + slow_search.stderr)
        self.assertGreater(json.loads(slow_search.stdout)["total"], 0)

    def test_post_vfx_is_browsable_and_whitespace_terms_are_split(self):
        browse = self._run("browse", "--route", "drama")
        self.assertEqual(browse.returncode, 0, browse.stdout + browse.stderr)
        rows = json.loads(browse.stdout)["conditional_techniques"]
        entry = next((row for row in rows if row["id"] == "L2.post_production_vfx"), None)
        self.assertIsNotNone(entry)
        self.assertEqual(entry["state"], "available")
        search = self._run("search", "--library", "post_vfx", "快切 闪切")
        self.assertEqual(search.returncode, 0, search.stdout + search.stderr)
        doc = json.loads(search.stdout)
        self.assertGreater(doc["total"], 0)
        self.assertEqual(doc["query_tokens"], ["快切", "闪切"])

    def test_browse_with_project_reports_states(self):
        root = _make_project({"exclude": ["L3.ink_wash_wuxia", "L2.combat_melee"]})
        proc = self._run("browse", "--project", str(root), "--route", "drama")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertNotIn("combat", [row["name"] for row in doc["libraries"]])
        self.assertIn("L2.combat_melee", doc["states"]["excluded"])
        self.assertIn("L2.vfx_directing", [row["id"] for row in doc["conditional_techniques"]])
        self.assertEqual(doc["policy"]["present"], True)


class KnowledgeRelationNetwork(unittest.TestCase):
    @staticmethod
    def _cli(group, *args):
        return subprocess.run([sys.executable, "-X", "utf8", "-B",
                               str(REPO / "scripts/h3av.py"), group, *args],
                              cwd=str(REPO), capture_output=True, text=True, encoding="utf-8")

    def test_related_neighbors_carry_notes_and_exact_chapter_pointers(self):
        nb = ka.related_neighbors(["L1.camera_directing"], route="drama")
        kinds = {k for row in nb["candidates"] for k in row["relations"]}
        self.assertEqual(kinds, {"synergy", "alternatives", "tradeoffs", "failures"})
        self.assertTrue(nb["candidates"])
        for row in nb["candidates"]:
            self.assertNotIn("text", row)
            self.assertIn("L1.camera_directing", row["from"])
            self.assertTrue(row["path"])
            if row.get("locator"):
                res = ka.chapter(row["path"], locator=row["locator"], route="drama")
                self.assertEqual(res["status"], "OK", (row["path"], row["locator"]))
        again = ka.related_neighbors(["L1.camera_directing"], route="drama")
        self.assertEqual(nb["candidates"], again["candidates"])

    def test_cross_route_craft_discovery_keeps_provider_boundaries(self):
        for seed, route, expected in (
            ("L1.dance_directing", "dance", "L2.h3_voice"),
            ("L2.complex_choreography", "drama", "L2.slow_rhythm_accents"),
            ("L1.drama_directing", "drama", "L2.musical_phrasing"),
            ("L2.combat_melee", "drama", "L2.musical_phrasing"),
            ("L1.performance_directing", "motion_transfer", "L2.performance_sound"),
            ("L1.performance_directing", "galgame", "L2.performance_sound"),
        ):
            rows = ka.related_neighbors([seed], route=route)["candidates"]
            row = next(r for r in rows if r.get("id") == expected)
            self.assertNotIn("text", row)
            self.assertEqual(ka.chapter(row["path"], locator=row["locator"], route=route)["status"], "OK")
        rows = ka.related_neighbors(["L2.performance_sound"], route="galgame")["candidates"]
        self.assertNotIn("L2.h3_voice", [row.get("id") for row in rows])

    def test_related_respects_policy_exclusion_route_and_l3_isolation(self):
        root = _make_project({"exclude": ["L2.front_mid_back_negative_space", "L2.vfx_directing"]})
        nb = ka.related_neighbors(
            ["L1.space_blocking", "L2.combat_melee", "L3.ink_wash_wuxia"],
            route="drama", root=root)
        cand_ids = {c["id"] for c in nb["candidates"] if "id" in c}
        self.assertNotIn("L2.front_mid_back_negative_space", cand_ids)
        self.assertNotIn("L2.vfx_directing", cand_ids)
        self.assertTrue(all(not x.startswith("L3.") for x in cand_ids))
        self.assertTrue(all(not c.get("path", "").startswith("references/style-packs/")
                            for c in nb["candidates"]))
        self.assertIn("L3.ink_wash_wuxia", nb["unavailable_seeds"])
        self.assertGreaterEqual(nb["skipped_unavailable_targets"], 1)

        incompat = ka.related_neighbors(["L1.music_directing", "L2.dance_vfx"], route="drama")
        self.assertIn("L1.music_directing", incompat["unavailable_seeds"])
        self.assertIn("L2.dance_vfx", incompat["unavailable_seeds"])
        self.assertEqual(incompat["candidates"], [])

        # Runtime defense even if a custom contract linked to an excluded L3 file path directly.
        custom = _contract()
        custom["progressive"]["knowledge_entries"]["L1.camera_directing"]["related"] = {
            "synergy": [{"path": "references/style-packs/ink-wash-wuxia.md", "note": "test"}]
        }
        # chapter locator omitted -> invalid spec at runtime is skipped safely, never crashes
        nb_bad = ka.related_neighbors(["L1.camera_directing"], route="drama", contract=custom)
        self.assertEqual(nb_bad["candidates"], [])
        self.assertGreaterEqual(nb_bad["skipped_unavailable_targets"], 1)

    def test_related_dedup_merge_and_cycle_termination(self):
        custom = _contract()
        ents = custom["progressive"]["knowledge_entries"]
        ents["L1.camera_directing"]["related"] = {
            "synergy": [{"id": "L1.space_blocking", "note": "协同说明A"}],
            "alternatives": [{"id": "L1.space_blocking", "note": "替代说明B"}],
        }
        ents["L1.space_blocking"]["related"] = {
            "synergy": ["L1.camera_directing"]  # back-edge cycle to seed
        }
        nb = ka.related_neighbors(["L1.camera_directing"], route="drama",
                                  depth=2, contract=custom)
        matches = [c for c in nb["candidates"] if c.get("id") == "L1.space_blocking"]
        self.assertEqual(len(matches), 1)
        self.assertEqual(set(matches[0]["relations"]), {"synergy", "alternatives"})
        self.assertEqual(matches[0]["notes"], ["协同说明A", "替代说明B"])
        self.assertNotIn("L1.camera_directing", {c.get("id") for c in nb["candidates"]})

    def test_check_repo_rejects_invalid_related_edges(self):
        cases = [
            ("synergy", ["L3.ink_wash_wuxia"]),          # L3 isolated target forbidden
            ("synergy", ["L2.not_a_real_entry"]),        # unknown ID
            ("synergy", ["L1.camera_directing"]),        # self link on L1.camera_directing below
            ("tradeoffs", []),                           # empty list forbidden
            ("synergy", [{"path": "references/film-directing-knowledge/ACTING.md",
                          "locator": "## 完全不存在的标题XYZ", "note": "bad locator"}]),
            ("synergy", [{"path": "references/film-directing-knowledge/ACTING.md",
                          "locator": "## 2. 五个判断"}]),  # chapter pointer requires note
        ]
        for rkind, items in cases:
            custom = _contract()
            custom["progressive"]["knowledge_entries"]["L1.camera_directing"]["related"] = {
                rkind: items
            }
            codes = {i["code"] for i in ka.check_repo(custom)}
            self.assertIn("E_KNOWLEDGE_RELATED_INVALID", codes, (rkind, items))

    def test_browse_default_related_map_and_around_cli(self):
        nav = rr.knowledge_browse("drama")
        self.assertIn("L2.combat_melee", nav["related_map"])
        self.assertTrue(all(not k.startswith("L3.") for k in nav["related_map"]))
        self.assertNotIn("related", ka.entry_view("L2.combat_melee", ka.entries()["L2.combat_melee"], "available"))

        proc = self._cli("knowledge", "browse", "--route", "drama",
                         "--around", "L2.combat_melee", "L1.camera_directing", "--depth", "1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["mode"], "relation_neighbors")
        self.assertNotIn("conditional_techniques", doc)
        self.assertLess(len(proc.stdout), 12000)

        conflict = self._cli("knowledge", "browse", "--around", "L2.combat_melee", "--brief", "测试")
        self.assertEqual(conflict.returncode, 2)

    def test_library_search_skips_excluded_and_allows_cross_route(self):
        from scripts.h3av import _library_search
        l3 = _library_search("style_packs", ["武侠", "水墨"], 5, route="dance")
        self.assertEqual(l3["results"], [])
        self.assertEqual(l3["total"], 0)
        self.assertTrue(l3.get("excluded_skipped"))

        res = _library_search("all", ["运镜"], 15, route="drama")
        self.assertTrue(res["results"])
        self.assertTrue(all(r["state"] != "excluded" for r in res["results"]))
        self.assertTrue(all(r["kind_hint"] in ("creative_method", "case") for r in res["results"]))
        self.assertFalse(res.get("incompatible_skipped"))
        cross = [r for r in res["results"] if r.get("cross_route")]
        self.assertTrue(all(r["state"] == "incompatible" for r in cross))

    def test_entry_skills_and_selected_technical_dependencies(self):
        import capability_engine as ce
        index = ce.index_catalog(ce.load_catalog())
        entry = (REPO / "SKILL.md").read_text(encoding="utf-8")
        for name, spec in index["skills"].items():
            with self.subTest(skill=name):
                self.assertIn(name, entry)
                self.assertTrue((REPO / spec["path"]).is_file())

        cases = [
            (["cf-workflow-analyzer"], ["cf-workflow-analyzer"]),
            (["workflow-adapter"], ["cf-workflow-analyzer", "workflow-adapter"]),
            (["workflow-adapter", "cf-workflow-analyzer"], ["cf-workflow-analyzer", "workflow-adapter"]),
            (["creative.segment_planning"], ["video-segment-planner"]),
        ]
        for selected, expected in cases:
            with self.subTest(selected=selected):
                doc = ce.creative_call("drama", "technical request", selected, story_source="none")
                self.assertEqual([r["skill"] for r in doc["planned"]], expected)
                self.assertEqual(doc["execution"], "NOT_RUN")
        audio = ["audio.voice_generation", "audio.sfx_generation"]
        doc = ce.creative_call("drama", "sound design", audio)
        self.assertEqual(doc["execution"], "NOT_RUN")
        for cid in audio:
            self.assertIn(cid, doc["technical_check"]["audio_implementations"])

    def test_browse_global_vs_projectless_brief(self):
        bare = self._cli("knowledge", "browse")
        self.assertEqual(bare.returncode, 0, bare.stderr)
        self.assertNotIn("assignments", json.loads(bare.stdout))
        missing = self._cli("knowledge", "browse", "--brief", "one take")
        self.assertEqual(missing.returncode, 2)
        self.assertIn("--route", missing.stderr)
        self.assertIn("--brief", missing.stderr)
        shot = self._cli("knowledge", "browse", "--brief", "one take",
                         "--route", "drama", "--story-source", "none")
        self.assertEqual(shot.returncode, 0, shot.stderr)
        doc = json.loads(shot.stdout)
        self.assertEqual([s["skill"] for s in doc["assignments"]], ["drama-director"])
        self.assertNotIn("story-developer", [s["skill"] for s in doc["planned"]])
        self.assertEqual(doc["execution"], "NOT_RUN")

    def test_creative_call_compact_overview_and_domain_expansion(self):
        import capability_engine as ce
        doc = ce.creative_call("drama", "丰富运镜", [])
        self.assertLess(len(json.dumps(doc, ensure_ascii=False)), 2800)
        self.assertGreaterEqual(len(doc["capability_navigation"]["domains"]), 5)
        for row in doc["capability_navigation"]["domains"]:
            self.assertIn("problems", row)
            self.assertNotIn("capability_ids", row)

        proc = self._cli("capability", "list", "--domain", "摄影与空间调度")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["view"], "domain_capability_candidates")
        ids = [r["id"] for r in data["results"]]
        self.assertIn("creative.camera_design", ids)
        self.assertTrue(all("owner_skills" in r and "summary" in r for r in data["results"]))
        detail = self._cli("capability", "list", "--id", "creative.dance_choreography")
        self.assertEqual(detail.returncode, 0, detail.stderr)
        links = json.loads(detail.stdout)["results"][0]["related_by_artifact"]
        self.assertIn("creative.music_analysis", links["consumes"]["music_analysis"])
        self.assertIn("creative.camera_design", links["produces"]["choreography"])
        bad = self._cli("capability", "list", "--domain", "不存在的领域名")
        self.assertEqual(bad.returncode, 2)


if __name__ == "__main__":
    unittest.main()