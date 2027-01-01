"""P1/P2: optional combat/VFX Scene events, weapon prop fields, job-context slicing, combat knowledge library."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import build_drama_job_context as compiler  # noqa: E402
import drama_timeline  # noqa: E402
import reading_receipt as rr  # noqa: E402

EXAMPLE = REPO / "tests/fixtures/drama-plan.legacy.json"
SCHEMA = REPO / "schemas/drama-plan-v2.schema.json"


def fixture():
    plan = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    scene = plan["scenes"][0]
    scene["blocking"]["prop_states"] = [{
        "asset_id": "AST-WPN-001", "holder": "CHAR-A", "state": "drawn_clean",
    }]
    scene["combat_events"] = [
        {
            "event_id": "CBT-01", "start": 0.5, "end": 2.0,
            "actor": "CHAR-B", "targets": ["CHAR-A"], "kind": "heavy_weapon",
            "action": "overhead downward cut toward the table edge",
            "trigger_ref": "SC01-BEAT-01",
            "phases": [
                {"phase": "stimulus", "start": 0.5, "end": 0.7, "behavior": "glance at incoming hand"},
                {"phase": "preparation", "start": 0.7, "end": 1.0, "behavior": "weight shifts onto front foot"},
                {"phase": "drive", "start": 1.0, "end": 1.3, "behavior": "torque through hips, blade arcs down"},
                {"phase": "contact", "start": 1.3, "end": 1.5, "behavior": "edge meets raised weapon"},
                {"phase": "impact", "start": 1.5, "end": 1.8, "behavior": "CHAR-A's wrist rocks back"},
                {"phase": "recovery", "start": 1.8, "end": 2.0, "behavior": "blade rebounds to guard"},
            ],
            "support": "front foot on floor, rear heel lifted",
            "weapon_refs": ["AST-WPN-001"], "contact": "edge-on-edge block at center frame",
            "outcome": "CHAR-A holds the block but is pressed back",
            "state_after": "blade locked, CHAR-A stepped back",
            "follow_up_ref": "CBT-02", "camera_ref": "CAM-01", "sound_refs": ["SND-01", "SND-02"],
        },
        {
            "event_id": "CBT-02", "start": 2.0, "end": 2.8,
            "actor": "CHAR-A", "targets": ["CHAR-B"], "kind": "heavy_weapon",
            "action": "low upward counter", "trigger_ref": "CBT-01",
            "outcome": "CHAR-B's guard opens",
        },
    ]
    scene["vfx_events"] = [{
        "event_id": "VFX-01", "start": 1.3, "end": 1.8, "trigger_ref": "CBT-01",
        "layer": "L3_contact_impact", "source": "steel edge contact",
        "behavior": "brief white sparks at contact point then fade", "attached_to": "AST-WPN-001",
        "sound_refs": ["SND-01"],
    }]
    return plan, scene


def messages(plan):
    return " | ".join(e["message"] for e in drama_timeline.timeline_errors(plan))


def compile_context(plan, job_id):
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        plan_path = root / "task/drama/drama-plan.json"
        plan_path.parent.mkdir(parents=True)
        plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        out = root / "ctx.json"
        rc = compiler.main([str(plan_path), "--job", job_id, "--out", str(out)])
        assert rc == 0, rc
        return json.loads(out.read_text(encoding="utf-8"))


class IntakeActionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "task/drama/drama-plan.json"
        self.path.parent.mkdir(parents=True)
        (self.root / "project.manifest.json").write_text('{"mode":"drama","delivery_scope":"generate"}')
        (self.root / "project.json").write_text('{"mode":"drama","scenes":[]}')
        self.context = self.root / "task/creative_context.json"

    def intake(self, *kinds, policy=None):
        import jsonschema
        schema = json.loads((REPO / "schemas/creative-context-v2.schema.json").read_text(encoding="utf-8"))
        reqs = []
        for i, kind in enumerate(kinds):
            text = {"require_onscreen_combat": "她侧身卸掉对手的刀，反制。",
                    "require_causal_vfx": "屏障将追兵弹回。",
                    "other": "口述过去的打斗，不拍交锋。"}[kind]
            req = {"kind": kind, "requirement_id": f"R{i}", "statement": text, "evidence_excerpt": text}
            jsonschema.validate(req, schema["$defs"]["userRequirement"])
            reqs.append(req)
        context = {"task": {"route": "drama"}, "user_requirements": reqs}
        if policy is not None:
            context["knowledge_policy"] = policy
        self.context.write_text(json.dumps(context), encoding="utf-8")

    def test_advance_delivers_requested_chapter_before_plan_without_select(self):
        import project_cli
        self.intake("require_onscreen_combat")
        original = self.context.read_bytes()
        for _ in range(2):
            result = project_cli.advance_stage(self.root)
            guidance = result["task"]["drama_direction"]
            self.assertEqual(result["stage"], "design")
            self.assertNotIn("excerpts", guidance)
            self.assertNotIn("practice", guidance)
            self.assertIn("L2.combat_melee", guidance["chapters"])
            self.assertEqual(guidance["decisions"][0]["reason"], "required_event_missing")
            self.assertIn("卸掉", guidance["action_requirements"][0]["evidence_excerpt"])
            self.assertEqual(original, self.context.read_bytes())
            self.assertFalse(self.path.exists())
        menu = project_cli.next_action(self.root, section="capabilities")
        self.assertIn("L2.combat_melee", menu["drama_direction"]["chapters"])
        self.assertIn("完整攻防链", menu["drama_direction"]["chapters"]["L2.combat_melee"]["text"])

    def test_missing_and_off_clock_events_fail_then_only_affected_job_gets_requirements(self):
        import knowledge_architecture as ka
        self.intake("require_onscreen_combat", "require_causal_vfx")
        plan, scene = fixture()
        events = scene.pop("combat_events")
        for invalid in [[], [{}], [dict(events[0], start=24, end=25)]]:
            scene["combat_events"] = invalid
            self.path.write_text(json.dumps(plan), encoding="utf-8")
            issues = ka.check_project(self.root, "drama")
            self.assertEqual([i["code"] for i in issues], ["E_DRAMA_REQUIRED_EVENT_MISSING"])
            self.assertIn("R0", issues[0]["reason"])
            self.assertIn("combat_events", issues[0]["reason"])
        scene["combat_events"] = events
        scene["shots"][0]["knowledge_refs"] = ["L2.combat_melee"]
        self.path.write_text(json.dumps(plan), encoding="utf-8")
        self.assertEqual(ka.check_project(self.root, "drama"), [])
        for job, expected in [("S01", ["R0", "R1"]), ("S02", [])]:
            out = self.root / "context.json"
            self.assertEqual(compiler.main([str(self.path), "--job", job, "--out", str(out)]), 0)
            guidance = json.loads(out.read_text(encoding="utf-8"))["direction_scope"]["guidance"]
            self.assertEqual([r["requirement_id"] for r in guidance.get("action_requirements", [])], expected)
            direct = ka.writing_context(self.root, "drama", job_id=job)
            self.assertIn("opening", direct["direction_scope"]["shot_direction"])
            self.assertEqual(direct["direction_scope"]["guidance"], guidance)
            self.assertEqual(direct["job_id"], job)

    def test_no_keyword_trigger_no_cross_route_leak_and_exclusion_wins(self):
        import knowledge_architecture as ka
        self.intake("other")
        self.assertNotIn("L2.combat_melee", ka.drama_guidance(self.root)["chapters"])
        self.intake("require_onscreen_combat")
        self.assertNotIn("L2.combat_melee", ka.resolve("dance", self.root)["states"]["selected"])
        self.intake("require_onscreen_combat", policy={"exclude_layers": ["L2"]})
        self.assertNotIn("L2.combat_melee", ka.drama_guidance(self.root)["chapters"])
        self.assertEqual([i["code"] for i in ka.check_project(self.root, "drama")],
                         ["E_KNOWLEDGE_POLICY_CONFLICT"])


class SchemaTests(unittest.TestCase):
    def test_schema_accepts_combat_vfx_and_dropped_zero_consumer_fields(self):
        import jsonschema
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        plan, _ = fixture()
        jsonschema.Draft202012Validator(schema).validate(plan)
        definitions = schema["definitions"]
        self.assertIn("combatEvent", definitions)
        self.assertIn("vfxEvent", definitions)
        layers = definitions["vfxEvent"]["properties"]["layer"]["enum"]
        self.assertEqual(len(layers), 6)
        props = definitions["blocking"]["properties"]["prop_states"]["items"]["properties"]
        self.assertEqual(sorted(props), ["asset_id", "holder", "location", "state"])
        validator = jsonschema.Draft202012Validator(schema)
        legacy, scene = fixture()
        scene["blocking"]["prop_states"][0]["droppable"] = True
        self.assertTrue(list(validator.iter_errors(legacy)))
        legacy, scene = fixture()
        scene["vfx_events"][0]["occludes_action"] = False
        self.assertTrue(list(validator.iter_errors(legacy)))

    def test_schema_rejects_bad_layer_id_and_prop_type(self):
        import jsonschema
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        bad_layer, scene = fixture()
        scene["vfx_events"][0]["layer"] = "L7_unknown"
        self.assertTrue(list(validator.iter_errors(bad_layer)))
        bad_id, scene = fixture()
        scene["combat_events"][0]["event_id"] = "BAD-1"
        self.assertTrue(list(validator.iter_errors(bad_id)))
        bad_prop, scene = fixture()
        scene["blocking"]["prop_states"][0]["state"] = ""
        self.assertTrue(list(validator.iter_errors(bad_prop)))


class TimelineFactTests(unittest.TestCase):
    def test_valid_combat_and_vfx_have_no_errors(self):
        plan, _ = fixture()
        self.assertEqual(drama_timeline.timeline_errors(plan), [])

    def test_phase_bounds_overlap_and_scene_clock(self):
        plan, scene = fixture()
        scene["combat_events"][0]["phases"][2]["start"] = 0.4
        self.assertIn("phase outside combat event or empty interval", messages(plan))

        plan, scene = fixture()
        scene["combat_events"][0]["phases"][1]["start"] = 0.6
        self.assertIn("combat phases overlap or are out of order", messages(plan))

        plan, scene = fixture()
        scene["combat_events"][1]["end"] = 30.0
        self.assertIn("combat event outside Scene or empty interval", messages(plan))

        plan, scene = fixture()
        scene["vfx_events"][0]["end"] = 0.0
        self.assertIn("vfx event outside Scene or empty interval", messages(plan))

    def test_duplicate_and_colliding_ids(self):
        plan, scene = fixture()
        scene["combat_events"][1]["event_id"] = "CBT-01"
        self.assertIn("empty or duplicate event_id", messages(plan))

        plan, scene = fixture()
        scene["combat_events"][0]["event_id"] = "ACT-01"
        self.assertIn("collides with scene_timeline event", messages(plan))

    def test_reference_existence_facts(self):
        plan, scene = fixture()
        scene["combat_events"][0]["weapon_refs"] = ["AST-WPN-999"]
        self.assertIn("weapon_ref AST-WPN-999 not declared in blocking.prop_states", messages(plan))

        plan, scene = fixture()
        scene["combat_events"][0]["trigger_ref"] = "NOPE"
        self.assertIn("unknown combat trigger_ref NOPE", messages(plan))

        plan, scene = fixture()
        scene["combat_events"][0]["follow_up_ref"] = "CBT-01"
        self.assertIn("unknown combat follow_up_ref CBT-01", messages(plan))

        plan, scene = fixture()
        scene["combat_events"][0]["camera_ref"] = "CAM-99"
        self.assertIn("unknown combat camera_ref CAM-99", messages(plan))

        plan, scene = fixture()
        scene["combat_events"][0]["sound_refs"] = ["SND-99"]
        self.assertIn("unknown combat sound_ref SND-99", messages(plan))

        plan, scene = fixture()
        scene["combat_events"][0]["targets"] = ["CHAR-A", "CHAR-B"]
        self.assertIn("combat actor cannot target itself", messages(plan))

        plan, scene = fixture()
        scene["vfx_events"][0]["trigger_ref"] = "VFX-01"
        self.assertIn("unknown vfx trigger_ref VFX-01", messages(plan))

        plan, scene = fixture()
        scene["vfx_events"][0]["sound_refs"] = ["SND-99"]
        self.assertIn("unknown vfx sound_ref SND-99", messages(plan))


class JobContextTests(unittest.TestCase):
    def test_drama_guidance_tracks_real_events_and_cut_boundaries(self):
        plan, scene = fixture()
        first, second, third = [compile_context(plan, job)["direction_scope"]
                                for job in ("S01", "S02", "S03")]
        self.assertNotIn("axis_definition", first)
        self.assertEqual(first["adjacent_frames"]["next"]["shot_id"], "SC01-SH02")
        self.assertEqual(second["adjacent_frames"]["previous"], {"shot_id": "SC01-SH01"})
        self.assertTrue(second["adjacent_frames"]["next"]["same_shot"])
        self.assertTrue(third["adjacent_frames"]["previous"]["same_shot"])
        for eid in ("L2.combat_melee", "L2.vfx_directing"):
            chapter = first["guidance"]["chapters"][eid]
            self.assertIn("写前自检", chapter["text"])
            self.assertNotIn(eid, second["guidance"]["chapters"])
        self.assertEqual(first["guidance"]["decisions"][0]["events"], ["CBT-01", "CBT-02"])
        self.assertEqual(first["guidance"]["decisions"][0]["action_previsualization"], "undeclared")
        self.assertFalse(second["guidance"]["decisions"])

    def test_guidance_before_plan_and_exclusion_do_not_write_or_claim_reading(self):
        import knowledge_architecture as ka
        import project_cli
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task/drama").mkdir(parents=True)
            (root / "project.json").write_text('{"mode":"drama","scenes":[]}', encoding="utf-8")
            (root / "project.manifest.json").write_text('{"mode":"drama","delivery_scope":"generate"}')
            ctx = root / "task/creative_context.json"
            ctx.write_text(json.dumps({"knowledge_policy": {
                "select": ["L2.combat_melee", "L2.cinematic_composition"],
                "exclude": ["L2.vfx_directing"]}}), encoding="utf-8")
            guidance = ka.drama_guidance(root)
            self.assertIn("L2.cinematic_composition", guidance["chapters"])
            self.assertIn("场面试演", guidance["chapters"]["L1.drama_directing"]["text"])
            self.assertEqual(guidance["decisions"], [])
            self.assertIn("L2.combat_melee", guidance["chapters"])
            plan, _ = fixture()
            path = root / "task/drama/drama-plan.json"
            path.write_text(json.dumps(plan), encoding="utf-8")
            original = path.read_bytes()
            task = project_cli.next_action(root, "generate", section="capabilities")
            guidance = task["drama_direction"]
            self.assertIn("完整攻防链", guidance["chapters"]["L2.combat_melee"]["text"])
            self.assertNotIn("L2.vfx_directing", guidance["chapters"])
            self.assertNotIn("L3.", json.dumps(guidance))
            self.assertTrue(any(d.get("reason") == "excluded" for d in guidance["decisions"]))
            self.assertEqual(path.read_bytes(), original)
            self.assertFalse((root / "task/reading-receipt.json").exists())

    def test_reviewer_gets_actual_combat_questions_only_for_affected_prompts(self):
        import review_coverage as rc
        plan, scene = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "task/drama/drama-plan.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(plan), encoding="utf-8")
            review = rc.drama_review(root)
            basis = {"drama_review": review}
            targets = {row["prompt"]: "fixture" for row in review["shots"]}
            first = rc._shared_design(root, "drama", targets, ["prompts/job01.md"], basis)
            later = rc._shared_design(root, "drama", targets, ["prompts/job02.md"], basis)
            for key in ("combat", "vfx"):
                self.assertIn(key, first["review_focus"]["questions"])
                self.assertNotIn(key, later["review_focus"]["questions"])
            scene["combat_events"].clear()
            scene["shots"][0]["knowledge_refs"] = ["L2.combat_melee"]
            self.assertIn("combat", rc._drama_shots(plan)[0]["focus"])

    def test_preview_cues_are_scoped_questions_even_when_policy_and_events_are_missing(self):
        import review_coverage as rc
        import knowledge_architecture as ka
        plan, scene = fixture()
        cut = sum(j["duration_seconds"] for j in scene["jobs"][:2])
        scene["shots"][1]["action_previsualization"] = {"status": "required", "moments": [
            {"id": "a", "scene_time": cut - 1, "purpose": "weapon_contact"},
            {"id": "b", "scene_time": cut, "purpose": "cast_release"},
            {"id": "c", "scene_time": cut + 1, "purpose": "contact"}]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "task/drama/drama-plan.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(plan), encoding="utf-8")
            cues = [d for d in ka.drama_guidance(root)["decisions"]
                    if d.get("reason") == "preview_without_event"]
            self.assertEqual([d["moment_id"] for d in cues], ["a", "b"])
        review = rc._drama_shots(plan)
        for n, focus, other, cue in [(2, "combat", "vfx", "a"), (3, "vfx", "combat", "b")]:
            guidance = compile_context(plan, f"S0{n}")["direction_scope"]["guidance"]
            self.assertEqual([d["moment_id"] for d in guidance["decisions"]], [cue])
            self.assertFalse(any(k.startswith("L2.") for k in guidance["chapters"]))
            self.assertIn(focus, review[n-1]["focus"])
            self.assertNotIn(other, review[n-1]["focus"])

    def test_prior_cause_is_context_only_and_invalid_chains_are_detected(self):
        plan, scene = fixture()
        fx = scene["vfx_events"][0]
        fx.update(start=12.1, end=12.8)
        ctx = compile_context(plan, "S02")
        self.assertNotIn("combat_events", ctx)
        prior, = ctx["direction_scope"]["prior_causes"]
        self.assertEqual(prior["state_after"], scene["combat_events"][0]["state_after"])
        self.assertNotIn("phases", prior)
        self.assertNotIn("behavior", prior)
        self.assertNotIn("prior_causes", compile_context(plan, "S03")["direction_scope"])
        scene["combat_events"][0]["trigger_ref"] = fx["event_id"]
        self.assertIn("starts after dependent", messages(plan))
        fx.update(start=0.5)
        self.assertIn("cyclic combat/vfx", messages(plan))

    def test_plain_dialogue_does_not_select_techniques_by_words(self):
        plan = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        plan["scenes"][0]["shots"][0]["audience_purpose"] = "他误以为门外在打斗，实际是隔壁电视的特效声"
        chapters = compile_context(plan, "S01")["direction_scope"]["guidance"]["chapters"]
        self.assertIn("L1.performance_directing", chapters)
        self.assertIn("L1.space_blocking", chapters)
        self.assertIn("L1.camera_directing", chapters)
        self.assertFalse(any(k.startswith("L2.") for k in chapters))

    def test_ordinary_plan_context_shape_unchanged(self):
        plan = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        ctx = compile_context(plan, "S01")
        self.assertNotIn("combat_events", ctx)
        self.assertNotIn("vfx_events", ctx)
        self.assertNotIn("prop_states", ctx)
        self.assertNotIn("combat_events", ctx["timebase"]["job_local_seconds"])

    def test_combat_and_vfx_are_sliced_to_job_local_time(self):
        plan, scene = fixture()
        scene["combat_events"].append({
            "event_id": "CBT-03", "start": 12.5, "end": 13.0,
            "actor": "CHAR-A", "targets": ["CHAR-B"], "action": "re-engage",
            "trigger_ref": "SC01-BEAT-01", "outcome": "contact renewed",
        })
        scene["vfx_events"].append({
            "event_id": "VFX-02", "start": 12.5, "end": 13.5, "trigger_ref": "CBT-03",
            "layer": "L2_subject_attached", "source": "blade aura",
            "behavior": "thin glow on the edge then fades",
        })
        first = compile_context(plan, "S01")
        self.assertEqual([e["event_id"] for e in first["combat_events"]], ["CBT-01", "CBT-02"])
        self.assertEqual(first["combat_events"][0]["start"], 0.5)
        self.assertEqual(first["combat_events"][0]["phases"][0]["start"], 0.5)
        self.assertEqual(first["combat_events"][0]["phases"][-1]["end"], 2.0)
        self.assertEqual(first["vfx_events"][0]["start"], 1.3)
        self.assertNotIn("prop_states", first)
        self.assertIn("combat_events", first["timebase"]["job_local_seconds"])
        self.assertIn("vfx_events", first["timebase"]["job_local_seconds"])

        second = compile_context(plan, "S02")
        self.assertEqual([e["event_id"] for e in second["combat_events"]], ["CBT-03"])
        self.assertEqual(second["combat_events"][0]["start"], 0.5)
        self.assertEqual(second["combat_events"][0]["end"], 1.0)
        self.assertEqual(second["vfx_events"][0]["start"], 0.5)
        self.assertEqual(second["vfx_events"][0]["end"], 1.5)


class KnowledgeLibraryTests(unittest.TestCase):
    def test_combat_library_registered_and_files_exist(self):
        contract = json.loads((REPO / "core/quality/route-reading-contract.json").read_text(encoding="utf-8"))
        progressive = contract["progressive"]
        library = progressive["knowledge_libraries"]["combat"]
        self.assertEqual(library["routes"], ["dance", "drama", "motion_transfer", "galgame"])
        self.assertEqual(library["layer"], "L2")
        self.assertFalse(library["default_navigation"])
        self.assertNotIn("references/style-packs/ink-wash-wuxia.md", library["files"])
        self.assertIn("action", progressive["knowledge_libraries"])
        action_library = progressive["knowledge_libraries"]["action"]
        self.assertEqual(action_library["routes"], ["dance", "drama", "motion_transfer", "galgame"])
        self.assertEqual(action_library["layer"], "L3")
        self.assertFalse(action_library["default_navigation"])
        for rel in library["files"] + action_library["files"]:
            path = REPO / rel
            self.assertTrue(path.is_file(), rel)
            self.assertGreater(path.stat().st_size, 200, rel)
        shared = {row["path"]: row for row in progressive["knowledge_sources_shared"]}
        self.assertIn("references/source-library/action-vfx-reference-patterns.md", shared)
        self.assertIn("references/source-library/jushen-gaoda-case-index.md", shared)
        for key in ("references/source-library/action-vfx-reference-patterns.md", "references/source-library/jushen-gaoda-case-index.md"):
            self.assertEqual(shared[key].get("layer"), "L3")
            self.assertEqual(shared[key].get("selection"), "explicit")
        prompt_sources = [row["path"] for row in progressive["detail_sources"]["skills/h3-multimodal-prompt/SKILL.md"]]
        self.assertIn("skills/h3-multimodal-prompt/references/blockbuster-density.md", prompt_sources)

    def test_browse_exposes_combat_as_conditional_and_cases_isolated(self):
        # HR-00：combat 是 L2 条件技法（不是默认导航库），L3 案例默认隔离。
        drama = rr.knowledge_browse("drama")
        self.assertEqual([row["name"] for row in drama["libraries"]], ["camera", "performance", "drama", "continuity"])
        cond_ids = [row["id"] for row in drama["conditional_techniques"]]
        self.assertIn("L2.combat_melee", cond_ids)
        self.assertIn("L2.vfx_directing", cond_ids)
        isolated = {row["id"]: row for row in drama["isolated"]}
        self.assertEqual(isolated["L3.action_vfx_reference_patterns"]["state"], "excluded")
        self.assertEqual(isolated["L3.action_vfx_reference_patterns"]["status"], "packaged")
        cases = {row["id"]: row for row in drama["shared_cases"]}
        self.assertIn("L3.action_vfx_reference_patterns", cases)
        self.assertEqual(cases["L3.action_vfx_reference_patterns"]["state"], "excluded")
        dance = rr.knowledge_browse("dance")
        names = [row["name"] for row in dance["libraries"]]
        self.assertNotIn("combat", names)
        self.assertNotIn("action", names)
        self.assertNotIn("style_packs", names)
        cases = {row["id"]: row for row in dance["shared_cases"]}
        self.assertIn("L3.jushen_gaoda_case", cases)
        self.assertEqual(cases["L3.jushen_gaoda_case"]["state"], "excluded")
        self.assertEqual(len(dance["states"]["excluded"]), 10)
        self.assertEqual(dance["states"]["selected"], [])


if __name__ == "__main__":
    unittest.main()
