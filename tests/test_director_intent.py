import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "dance-quality-system"))
import director_intent as di


class DirectorIntentContract(unittest.TestCase):
    def test_brief_preserves_late_locks_and_separates_decisions_from_authority(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            common = root / "task/common"
            common.mkdir(parents=True)
            requirements = [{"requirement_id": str(i), "kind": "other", "statement": f"lock {i}"}
                            for i in range(10)]
            (root / "task/creative_context.json").write_text(json.dumps({"user_requirements": requirements}))
            contract = {"constraints": [{"kind": "hard", "statement": "preserve ending"}],
                        "approval_gates": ["paid_generation"], "creative_freedom": ["lighting"],
                        "open_questions": ["perspective"], "adaptation_policy": "strict"}
            (common / "user-contract.json").write_text(json.dumps(contract))
            history = common / "decisions.jsonl"
            history.write_text("\n".join(json.dumps(d) for d in [
                {"decision_id": "DEC-001", "status": "accepted", "chosen": "obsolete"},
                {"decision_id": "DEC-001", "status": "superseded"},
                {"decision_id": "DEC-002", "status": "accepted", "chosen": "counterpoint"},
                {"decision_id": "DEC-003", "status": "deferred", "chosen": "new ending"}]))
            for route, paths in di.ROUTE_MASTERS.items():
                path = root / paths[0]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"director_intent": {
                    "schema": "director-intent/v1", "task_type": route, "creative_goal": "surprise",
                    "style_brief": "restrained", "creative_priorities": ["contrast"]}}))
                with self.subTest(route=route):
                    doc = di.creative_brief(root, route, handoff=True)
                    self.assertEqual(doc["requirements"], requirements)
                    self.assertEqual(doc["master"], paths[0])
                    self.assertEqual(doc["director_intent"]["creative_goal"], "surprise")
                    self.assertEqual(doc["user_contract"]["approval_gates"], ["paid_generation"])
                    rows = doc["decision_history"]["recent"]
                    self.assertEqual([r["status"] for r in rows], ["accepted", "deferred"])
                    self.assertNotIn("approved_by", rows[0])
                    self.assertNotIn("obsolete", str(doc))
                    self.assertNotIn("unresolved", doc)
            history.write_text(history.read_text() + "\n{")
            damaged = di.creative_brief(root, "drama")
            self.assertNotIn("decision_history", damaged)
            self.assertIn("decisions.jsonl", str(damaged["unresolved"]))
            self.assertEqual(damaged["user_contract"]["constraints"], contract["constraints"])

    def test_design_precedes_timing_and_camera(self):
        from drama_timeline import drama_review_targets, design_choices
        targets = drama_review_targets({"dialogue_lines": [
            {"line_id": "a", "character_id": "device", "vocal_mode": "device_playback"}]})
        design = design_choices(targets, "tela", "cli")
        self.assertEqual(design["speakers"], {"device": 1})
        self.assertIn("dialogue_drive", design["voice_options"][1])
        self.assertNotIn("dialogue_drive", design_choices(targets, "comfyui", "cli")["voice_options"][1])
        self.assertFalse(design["return_groups"])

    def test_device_voice_returns_and_cuts_are_not_verdicts(self):
        from drama_timeline import drama_review_targets
        from film_review import drama_evidence, drama_checklist
        scene = dict(scene_id="s", jobs=[dict(job_id=k, scene_time_range=[i, i+1], shot_refs=[k])
                                         for i, k in enumerate("ab")],
                     shots=[dict(shot_id=k, scene_start=i, scene_end=i+1, camera_design=dict(mode="locked"),
                                 composition=dict(frame_subjects=["device"], shot_size="close"))
                            for i, k in enumerate("ab")],
                     scene_timeline=dict(dialogue_events=[dict(start=.5, end=1.5, line_id="L")],
                                         sound_events=[dict(event_id="ding", start=1, end=1.1)]))
        targets = drama_review_targets(dict(scenes=[scene], dialogue_lines=[
            dict(line_id="L", character_id="device", vocal_mode="device_playback")]))
        self.assertEqual(targets["dialogue"][0]["jobs"], {"a": [.5, 1], "b": [0, .5]})
        self.assertEqual(targets["cross_job_voices"][0]["jobs"], ["a", "b"])
        self.assertEqual(targets["shot_returns"][0]["shot_ids"], ["a", "b"])
        self.assertEqual(targets["sound_events"][0]["jobs"], {"b": [0, .1]})
        result = drama_evidence(targets, [{"t": 1.2}], 2)
        self.assertEqual(result["cut_candidates_by_order"][0]["delta_s"], .2)
        self.assertFalse(drama_evidence(targets, [{"t": 1.2}], 3)["cut_candidates_by_order"])
        self.assertEqual(set(result["verification"].values()), {"NOT_RUN"})
        self.assertIn("ding", " ".join(drama_checklist(result)))

    def test_open_contract_custom_mixed_style(self):
        plan = {
            "director_intent": {
                "schema": "director-intent/v1",
                "task_type": "drama",
                "creative_goal": {"audience": "festival", "experience": "unease"},
                "style_brief": {"visual_style": "handheld black-and-white with one color accent"},
                "rhythm": {"strategy": "staged-silence", "intentional_pauses": "long"},
                "review_focus": ["silence must carry tension"],
                "custom_future_field": {"anything": "allowed"},
            }
        }
        resolved = di.resolve_for_plan(plan)
        self.assertTrue(resolved["declared"])
        self.assertEqual(resolved["source"], "director_intent")
        self.assertEqual(resolved["strategy"], "staged-silence")
        self.assertEqual(resolved["review_focus"], ["silence must carry tension"])
        self.assertEqual(len(resolved["intent_sha256"]), 64)
        self.assertEqual(resolved["intent"]["custom_future_field"], {"anything": "allowed"})

    def test_no_declared_decision_is_not_defaulted(self):
        for plan in ({}, {"episode_engine": {}}, {"episode_engine": {"format": "vertical"}}):
            resolved = di.resolve_for_plan(plan)
            self.assertFalse(resolved["declared"])
            self.assertEqual(resolved["source"], "undeclared")
            self.assertEqual(resolved["strategy"], di.UNDECLARED_STRATEGY)
            self.assertIsNone(resolved["intent"])
        self.assertEqual(di.resolve_for_plan({})["intent_sha256"],
                         di.resolve_for_plan({"episode_engine": {}})["intent_sha256"])

    def test_fingerprint_tracks_intent_changes(self):
        first = di.resolve_for_plan({"episode_engine": {"style_brief": "表演克制"}})
        second = di.resolve_for_plan({"episode_engine": {"style_brief": "表演外放"}})
        self.assertTrue(first["declared"])
        self.assertEqual(first["source"], "legacy_fields")
        self.assertNotEqual(first["intent_sha256"], second["intent_sha256"])
        explicit = di.resolve_for_plan({
            "episode_engine": {"style_brief": "表演克制"},
            "director_intent": {
                "schema": "director-intent/v1", "task_type": "drama",
                "creative_goal": "test", "style_brief": "表演克制",
                "rhythm": {"strategy": "payoff"},
            },
        })
        self.assertEqual(explicit["source"], "director_intent")
        self.assertNotEqual(first["intent_sha256"], explicit["intent_sha256"])

    def test_malformed_intent_rejected(self):
        with self.assertRaises(ValueError):
            di.resolve_for_plan({"director_intent": {"schema": "director-intent/v1", "task_type": "drama"}})
        with self.assertRaises(ValueError):
            di.resolve_for_plan({"director_intent": {"schema": "other/v1", "task_type": "drama",
                                                     "creative_goal": "x", "style_brief": "y"}})
        with self.assertRaises(ValueError):
            di.resolve_for_plan({"director_intent": {
                "schema": "director-intent/v1", "task_type": "drama",
                "creative_goal": "x", "style_brief": "y", "rhythm": "fast"}})

    def test_strict_runtime_types_match_schema(self):
        invalid_intents = [
            {"schema": "director-intent/v1", "task_type": 123,
             "creative_goal": True, "style_brief": ["example"]},
            {"schema": "director-intent/v1", "task_type": "drama",
             "creative_goal": "x", "style_brief": "y", "rhythm": {"strategy": 123}},
            {"schema": "director-intent/v1", "task_type": "drama",
             "creative_goal": "x", "style_brief": "y", "rhythm": "fast"},
            {"schema": "director-intent/v1", "task_type": "drama",
             "creative_goal": "x", "style_brief": "y", "execution_intent": ["not", "object"]},
            {"schema": "director-intent/v1", "task_type": "drama",
             "creative_goal": "x", "style_brief": "y", "review_focus": [123]},
            {"schema": "director-intent/v1", "task_type": "drama",
             "creative_goal": {}, "style_brief": "y"},
            {"schema": "director-intent/v1", "task_type": "drama",
             "creative_goal": "x", "style_brief": "y", "review_focus": ["   "]},
            {"schema": "director-intent/v1", "task_type": "drama",
             "creative_goal": "x", "style_brief": "y", "rhythm": {"intentional_pauses": 3}},
        ]
        for raw in invalid_intents:
            with self.assertRaises(di.DirectorIntentError, msg=raw):
                di.validate_embedded_intent(raw)
            with self.assertRaises(di.DirectorIntentError, msg=raw):
                di.resolve_for_plan({"director_intent": raw})
        valid = {
            "schema": "director-intent/v1", "task_type": "drama/suspense",
            "creative_goal": "x", "style_brief": "y",
            "rhythm": {"strategy": "open", "intentional_pauses": True},
            "execution_intent": {}, "review_focus": ["a"],
        }
        self.assertEqual(di.validate_embedded_intent(valid), valid)
        try:
            import jsonschema
        except ImportError:
            return
        schema = json.loads((ROOT / "schemas/director-intent-v1.schema.json").read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        self.assertTrue(validator.is_valid(valid))
        for raw in invalid_intents:
            self.assertFalse(validator.is_valid(raw), raw)

    def test_dance_rhythmic_intelligence_inputs(self):
        base = {
            "schema": "director-intent/v1",
            "task_type": "dance",
            "creative_mode": "reference_assisted",
            "creative_goal": "40s anime-matched dance MV",
            "style_brief": {"visual_style": "pink bedroom live-action"},
            "dance_intent": {
                "primary_style": "high-energy cute idol",
                "secondary_styles": ["street stance", "playful character acting"],
                "artistic_thesis": "playful collisions between cute costume and sharp body accents",
                "performance_character": "confident, teasing, explosive on accents",
            },
            "rhythmic_direction": {
                "density_development": [
                    {"section": "intro", "direction": "clear accents with sudden holds"},
                    "peak section: dense limb hits, body rebounds and direction changes on the beat grid",
                ],
                "body_language_priorities": ["hips and shoulders lead", "sharp wrist accents", "asymmetric weight shifts"],
                "contrast_strategy": "freeze-rebound bursts against short low travelling phrases",
            },
            "visual_direction": {
                "camera_language": "camera movement follows body accents, never substitutes for choreography",
                "editing_language": "cut on accents and preserve complete dance phrases",
                "shot_rhythm": {"rule": "cut density follows energy change, not a fixed count"},
            },
            "reference_inputs": [{
                "reference_id": "ref_video_01",
                "source_type": "reference_video",
                "authority_scope": ["motion_rhythm", "cut_rhythm"],
                "applicable_targets": ["SEG01", "SEG04"],
                "confidence": "high",
                "adaptation_status": "adopted",
                "adopted_reason": "detected strong accent sync in peak group dance",
                "rejected_reason": "",
            }],
        }
        resolved = di.resolve_inline(base)
        self.assertEqual(resolved["intent"]["creative_mode"], "reference_assisted")
        self.assertEqual(resolved["intent"]["rhythmic_direction"]["body_language_priorities"][0],
                         "hips and shoulders lead")
        self.assertEqual(len(resolved["intent_sha256"]), 64)
        changed = json.loads(json.dumps(base))
        changed["rhythmic_direction"]["contrast_strategy"] = "slow continuous motion"
        self.assertNotEqual(di.resolve_inline(base)["intent_sha256"],
                            di.resolve_inline(changed)["intent_sha256"])

        invalid_modes = [
            {**base, "creative_mode": "reference_only"},
            {**base, "dance_intent": "cute"},
            {**base, "dance_intent": {"secondary_styles": [""]}},
            {**base, "rhythmic_direction": {"density_development": 3}},
            {**base, "visual_direction": {"camera_language": []}},
            {**base, "reference_inputs": {}},
            {**base, "reference_inputs": [{"reference_id": "x"}]},
            {**base, "reference_inputs": [{"reference_id": "x", "source_type": "video",
                                           "authority_scope": []}]},
            {**base, "reference_inputs": [{"reference_id": "x", "source_type": "video",
                                           "applicable_targets": [""]}]},
        ]
        for raw in invalid_modes:
            with self.assertRaises(di.DirectorIntentError, msg=raw):
                di.validate_embedded_intent(raw)
        try:
            import jsonschema
        except ImportError:
            return
        schema = json.loads((ROOT / "schemas/director-intent-v1.schema.json").read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        self.assertTrue(validator.is_valid(base))
        for raw in invalid_modes:
            self.assertFalse(validator.is_valid(raw), raw)

    def test_project_task_types_use_the_registered_route(self):
        from contract_service import load_contract
        for route, types in load_contract()["task_types"].items():
            for name in types:
                with self.subTest(name=name):
                    self.assertEqual(di._route_for_task_type(name), route)
                    with self.assertRaises(di.DirectorIntentError):
                        di.validate_route_match({"task_type": name}, "music")

    def test_task_type_route_cross_validation(self):
        raw = {"schema": "director-intent/v1", "task_type": "dance",
               "creative_goal": "g", "style_brief": "s"}
        with self.assertRaises(di.DirectorIntentError) as ctx:
            di.resolve_for_plan({"director_intent": raw}, "drama")
        self.assertEqual(ctx.exception.code, "E_DIRECTOR_INTENT_ROUTE_MISMATCH")
        with self.assertRaises(di.DirectorIntentError):
            di.resolve_inline(raw, route="drama")
        subtype = {**raw, "task_type": "drama/suspense"}
        resolved = di.resolve_for_plan({"director_intent": subtype}, "drama")
        self.assertEqual(resolved["intent"]["task_type"], "drama/suspense")
        self.assertEqual(di.resolve_inline({**raw, "task_type": "dance-ritual"})["route"], "dance")
        with self.assertRaises(di.DirectorIntentError):
            di.resolve_inline({**raw, "task_type": "commercial"})

    def test_corrupt_master_is_invalid_not_undeclared(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / "task/drama/drama-plan.json"
            path.parent.mkdir(parents=True)
            path.write_text("{broken json", encoding="utf-8")
            with self.assertRaises(di.DirectorIntentError) as ctx:
                di.resolve_for_project(root, "drama")
            self.assertEqual(ctx.exception.code, "E_MASTER_UNREADABLE")
            path.write_text("[1, 2, 3]", encoding="utf-8")
            with self.assertRaises(di.DirectorIntentError) as ctx:
                di.resolve_for_project(root, "drama")
            self.assertEqual(ctx.exception.code, "E_MASTER_INVALID")
            path.unlink()
            missing = di.resolve_for_project(root, "drama")
            self.assertFalse(missing["declared"])
            self.assertEqual(missing["source"], "undeclared")
            # CLI surfaces a structured error with exit code 2.
            path.write_text("{broken json", encoding="utf-8")
            cli = di.main(["--project", str(root), "--route", "drama", "--json"])
            self.assertEqual(cli, 2)

    def test_other_routes_legacy_resolution(self):
        dance = di.resolve_for_plan({"visual_thesis": "light through water", "editing_grammar": "long takes"},
                                    "dance")
        self.assertTrue(dance["declared"])
        self.assertEqual(dance["source"], "legacy_fields")
        self.assertIn("visual_thesis", dance["intent"]["style_brief"])
        galgame = di.resolve_for_plan({
            "constraints": {"visual_style": "soft pastel", "aspect": "16:9"},
            "source": {"title": "demo", "adaptation_policy": "light_vn"},
        }, "galgame")
        self.assertTrue(galgame["declared"])
        self.assertEqual(galgame["intent"]["style_brief"]["visual_style"], "soft pastel")
        self.assertEqual(galgame["intent"]["style_brief"]["adaptation_policy"], "light_vn")
        motion_empty = di.resolve_for_plan({"schema_version": "transfer-plan/v1"}, "motion_transfer")
        self.assertFalse(motion_empty["declared"])
        self.assertEqual(motion_empty["strategy"], "undecided")
        motion = di.resolve_for_plan({
            "schema_version": "motion-sequence/v1",
            "unit": "两段联迁",
            "mode": "multi_continuous",
            "authority": {"identity": "用主体参考图替换人物", "motion": "忠实源动作时间线",
                          "audio": "保留源片节奏与音效"},
        }, "motion_transfer")
        self.assertTrue(motion["declared"])
        self.assertEqual(motion["source"], "legacy_fields")
        self.assertEqual(motion["intent"]["legacy_source"], "motion-sequence")
        self.assertEqual(motion["strategy"], "declared_in_motion_sequence")
        transfer = di.resolve_for_plan({
            "schema_version": "transfer-plan/v1",
            "unit": "执行计划",
            "output": {"aspect": "9:16", "fps": 24},
            "segments": [{"claim": "guided"}, {"claim": "reconstructed"}],
        }, "motion_transfer")
        self.assertTrue(transfer["declared"])
        self.assertEqual(transfer["intent"]["legacy_source"], "transfer-plan")
        self.assertEqual(transfer["intent"]["style_brief"]["fidelity_claims"],
                         ["guided", "reconstructed"])

    def test_schemas_expose_optional_director_intent(self):
        for name in ("drama-plan-v2.schema.json", "art-direction-v1.schema.json",
                     "transfer-plan-v1.schema.json", "motion-sequence-v1.schema.json",
                     "galgame-story-master-v1.schema.json"):
            schema = json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))
            self.assertIn("director_intent", schema["properties"], name)
        contract = json.loads((ROOT / "schemas/director-intent-v1.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(contract["properties"]["schema"]["const"], "director-intent/v1")
        def has_enum(obj):
            if isinstance(obj, dict):
                return "enum" in obj or any(has_enum(v) for v in obj.values())
            if isinstance(obj, list):
                return any(has_enum(v) for v in obj)
            return False
        for key in ("rhythm", "style_brief", "task_type"):
            self.assertFalse(has_enum(contract["properties"][key]), key)

    def test_resolution_standalone_and_project(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "task/drama").mkdir(parents=True)
            (root / "task/drama/drama-plan.json").write_text(json.dumps({
                "episode_engine": {"rhythm_preference": "suspense-slow", "style_brief": "悬疑累积"},
            }, ensure_ascii=False), encoding="utf-8")
            resolved = di.resolve_for_project(root, "drama")
            self.assertTrue(resolved["declared"])
            self.assertEqual(resolved["strategy"], "suspense-slow")
            inline = di.resolve_inline({
                "schema": "director-intent/v1", "task_type": "dance",
                "creative_goal": "g", "style_brief": "classical fusion",
                "rhythm": {"strategy": "rubato"},
            })
            self.assertEqual(inline["route"], "dance")
            self.assertEqual(inline["strategy"], "rubato")

    def test_audit_basis_binds_director_intent(self):
        import check_deliverables as cd
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "task/drama").mkdir(parents=True)
            (root / "prompts").mkdir()
            plan = root / "task/drama/drama-plan.json"
            plan.write_text(json.dumps({"episode_engine": {"style_brief": "版本A"}}), encoding="utf-8")
            (root / "prompts/job01.md").write_text("same prompt", encoding="utf-8")
            first = cd.audit_basis(root, "drama")
            plan.write_text(json.dumps({"episode_engine": {"style_brief": "版本B"}}), encoding="utf-8")
            second = cd.audit_basis(root, "drama")
            self.assertEqual(first["prompt_sha256"], second["prompt_sha256"])
            self.assertNotEqual(first["director_intent_sha256"], second["director_intent_sha256"])
            self.assertNotEqual(first["basis_sha256"], second["basis_sha256"])

    def test_review_request_includes_intent_contract(self):
        import build_review_request as brr
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "task/drama").mkdir(parents=True)
            (root / "task/drama/drama-plan.json").write_text(json.dumps({
                "episode_engine": {"style_brief": "悬疑慢热"},
                "director_intent": {
                    "schema": "director-intent/v1", "task_type": "drama",
                    "creative_goal": "suspense", "style_brief": "慢热悬疑",
                    "rhythm": {"strategy": "slow-burn-suspense"},
                    "review_focus": ["伏笔累积"],
                },
            }, ensure_ascii=False), encoding="utf-8")
            text = brr.compose(root, "drama")
            self.assertIn("导演意图与风格契约", text)
            self.assertIn("slow-burn-suspense", text)
            self.assertIn("伏笔累积", text)
            self.assertIn("L0", text)
            self.assertIn("本业务按需加载的审核问题", text)

    def test_audit_protocol_is_route_scoped(self):
        import build_review_request as brr
        protocol = brr.audit_protocol("drama")
        self.assertEqual(protocol["mode"], "layered_dynamic")
        questions = protocol["route_questions"]
        self.assertTrue(questions)
        self.assertTrue(all(isinstance(x, str) and x for x in questions))
        # Other routes are not injected; full self-audit manual is not included.
        self.assertNotIn("舞蹈", " ".join(questions))
        self.assertNotIn("audit_rules", protocol)
        dance = brr.audit_protocol("dance")
        self.assertNotEqual(questions, dance["route_questions"])

    def test_resolution_tamper_and_staleness_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plan = root / "task/drama/drama-plan.json"
            plan.parent.mkdir(parents=True)
            raw = {
                "schema": "director-intent/v1", "task_type": "drama",
                "creative_goal": "悬疑", "style_brief": "慢热悬疑",
                "rhythm": {"strategy": "slow-burn", "rationale": "信息差累积"},
                "review_focus": ["伏笔"],
            }
            plan.write_text(json.dumps({"director_intent": raw}, ensure_ascii=False), encoding="utf-8")
            resolution = di.resolve_for_project(root, "drama")
            self.assertEqual(di.verify_resolution(resolution)["intent_sha256"],
                             resolution["intent_sha256"])
            self.assertEqual(di.verify_resolution_fresh(resolution, root, "drama")["intent_sha256"],
                             resolution["intent_sha256"])

            forged = json.loads(json.dumps(resolution))
            forged["intent"]["rhythm"]["strategy"] = "payoff"
            with self.assertRaises(di.DirectorIntentError) as ctx:
                di.verify_resolution(forged)
            self.assertEqual(ctx.exception.code, "E_RESOLUTION_TAMPERED")

            forged2 = json.loads(json.dumps(resolution))
            forged2["strategy"] = "payoff"
            with self.assertRaises(di.DirectorIntentError):
                di.verify_resolution(forged2)

            plan.write_text(json.dumps({"director_intent": {**raw, "style_brief": "新版本"}},
                                       ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(di.DirectorIntentError) as ctx:
                di.verify_resolution_fresh(resolution, root, "drama")
            self.assertEqual(ctx.exception.code, "E_DIRECTOR_INTENT_STALE")

            import film_review
            with self.assertRaises(ValueError):
                film_review.resolve_review_intent(forged, route="drama")
            with self.assertRaises(ValueError):
                film_review.resolve_review_intent(resolution, route="drama", project=root)
            current = di.resolve_for_project(root, "drama")
            verified, binding = film_review.resolve_review_intent(
                current, route="drama", project=root)
            self.assertEqual(verified["intent_sha256"], current["intent_sha256"])
            self.assertEqual(binding["state"], "VERIFIED_AGAINST_MASTER")
            internal, internal_binding = film_review.resolve_review_intent(current, route="drama")
            self.assertEqual(internal["intent_sha256"], current["intent_sha256"])
            self.assertEqual(internal_binding["state"], "VERIFIED_INTERNAL_ONLY")

    def test_final_gate_requires_master_verified_film_intent(self):
        import check_deliverables as cd
        contract = json.loads(cd.CONTRACT.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plan = root / "task/drama/drama-plan.json"
            plan.parent.mkdir(parents=True)
            plan.write_text(json.dumps({"director_intent": {
                "schema": "director-intent/v1", "task_type": "drama",
                "creative_goal": "g", "style_brief": "s",
                "rhythm": {"strategy": "open-strategy"},
            }}, ensure_ascii=False), encoding="utf-8")
            current = di.resolve_for_project(root, "drama")
            (root / "review").mkdir()
            film = root / "review/film-review.json"
            cases = [
                ("stale", "0" * 64, {"state": "VERIFIED_AGAINST_MASTER"},
                 "BLOCKED", "E_FILM_DIRECTOR_INTENT_STALE"),
                ("unverified", current["intent_sha256"], {"state": "VERIFIED_INTERNAL_ONLY"},
                 "BLOCKED", "E_FILM_DIRECTOR_INTENT_UNVERIFIED"),
                ("ok", current["intent_sha256"], {"state": "VERIFIED_AGAINST_MASTER"},
                 "VALID", None),
            ]
            for label, sha, binding, state, code in cases:
                film.write_text(json.dumps({
                    "director_intent": current,
                    "director_intent_sha256": sha,
                    "director_intent_binding": binding,
                }, ensure_ascii=False), encoding="utf-8")
                res = cd.Result()
                cd.check_route(root, contract, "drama", "final", None, res, final_stage=True)
                rows = [i for i in res.items if i["artifact_id"] == "film-director-intent"]
                self.assertEqual(len(rows), 1, label)
                self.assertEqual(rows[0]["state"], state, label)
                if code:
                    self.assertIn(code, [e["code"] for e in res.errors
                                         if e["artifact_id"] == "film-director-intent"], label)


class MotionTransferMasterPrecedence(unittest.TestCase):
    EXPLICIT = {
        "schema": "director-intent/v1",
        "task_type": "motion_transfer",
        "creative_goal": "显式动作迁移意图",
        "style_brief": "忠实动作时间线",
        "rhythm": {"strategy": "source-driven"},
    }

    def test_explicit_intent_beats_legacy_fields_regardless_of_file_order(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            transfer = root / "master/transfer-plan.json"
            sequence = root / "master/motion-sequence.json"
            transfer.parent.mkdir(parents=True)
            # transfer-plan has legacy fields first in ROUTE_MASTERS order.
            transfer.write_text(json.dumps({
                "schema_version": "transfer-plan/v1", "unit": "旧字段计划",
                "output": {"aspect": "9:16"}, "segments": [{"claim": "guided"}],
            }, ensure_ascii=False), encoding="utf-8")
            sequence.write_text(json.dumps({
                "schema_version": "motion-sequence/v1",
                "director_intent": self.EXPLICIT,
            }, ensure_ascii=False), encoding="utf-8")
            resolved = di.resolve_for_project(root, "motion_transfer")
            self.assertTrue(resolved["declared"])
            self.assertEqual(resolved["source"], "director_intent")
            self.assertEqual(resolved["master_path"], "master/motion-sequence.json")
            self.assertEqual(resolved["intent"]["creative_goal"], "显式动作迁移意图")

            # When both files carry explicit intent, ROUTE_MASTERS order decides.
            transfer.write_text(json.dumps({
                "schema_version": "transfer-plan/v1",
                "director_intent": {**self.EXPLICIT, "creative_goal": "计划显式意图"},
            }, ensure_ascii=False), encoding="utf-8")
            resolved = di.resolve_for_project(root, "motion_transfer")
            self.assertEqual(resolved["source"], "director_intent")
            self.assertEqual(resolved["master_path"], "master/transfer-plan.json")
            self.assertEqual(resolved["intent"]["creative_goal"], "计划显式意图")

    def test_corrupt_explicit_intent_is_not_hidden_by_legacy_master(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            transfer = root / "master/transfer-plan.json"
            sequence = root / "master/motion-sequence.json"
            transfer.parent.mkdir(parents=True)
            transfer.write_text(json.dumps({
                "schema_version": "transfer-plan/v1", "unit": "旧计划",
                "output": {"aspect": "9:16"}, "segments": [{"claim": "guided"}],
            }, ensure_ascii=False), encoding="utf-8")
            sequence.write_text(json.dumps({
                "schema_version": "motion-sequence/v1",
                "director_intent": {"schema": "director-intent/v1", "task_type": "drama"},
            }, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(di.DirectorIntentError) as ctx:
                di.resolve_for_project(root, "motion_transfer")
            self.assertIn(ctx.exception.code,
                          ("E_DIRECTOR_INTENT_ROUTE_MISMATCH",
                           "E_DIRECTOR_INTENT_INVALID", "E_MASTER_INVALID"))

            # Transfer master is the higher-priority explicit intent; a corrupt
            # motion-sequence master still fails existence validation.
            sequence.write_text("{broken json", encoding="utf-8")
            with self.assertRaises(di.DirectorIntentError) as ctx:
                di.resolve_for_project(root, "motion_transfer")
            self.assertEqual(ctx.exception.code, "E_MASTER_UNREADABLE")


class GenerationIntentProvenance(unittest.TestCase):
    INTENT = {
        "schema": "director-intent/v1", "task_type": "drama",
        "creative_goal": "家庭悬疑短剧", "style_brief": "冷色写实",
        "rhythm": {"strategy": "缓慢累积的压迫感"},
    }

    def test_generation_provenance_distinguishes_generation_and_review_intent(self):
        import film_review
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plan = root / "task/drama/drama-plan.json"
            plan.parent.mkdir(parents=True)
            plan.write_text(json.dumps({"director_intent": self.INTENT},
                                       ensure_ascii=False), encoding="utf-8")
            generated = di.resolve_for_project(root, "drama")
            (root / ".run_state.json").write_text(json.dumps({
                "S01": {
                    "status": "completed", "fingerprint": "fp1",
                    "file": "segments/S01.mp4",
                    "director_intent": {
                        "schema": "generation-intent-provenance/v1",
                        "route": "drama", "declared": True,
                        "master_path": "task/drama/drama-plan.json",
                        "intent_sha256": generated["intent_sha256"],
                        "source": "director_intent", "strategy": generated["strategy"],
                    },
                }
            }, ensure_ascii=False), encoding="utf-8")
            matched = film_review.generation_intent_binding(root, "drama", generated)
            self.assertEqual(matched["state"], "MATCH")
            verified, binding = film_review.resolve_review_intent(
                generated, route="drama", project=root)
            self.assertEqual(verified["intent_sha256"], generated["intent_sha256"])
            self.assertEqual(binding["generation_intent"]["state"], "MATCH")

            # Master changes after generation: review can bind to the new master,
            # but cannot prove the old video was generated from it.
            plan.write_text(json.dumps({"director_intent": {
                **self.INTENT, "rhythm": {"strategy": "改为快节奏"}},
            }, ensure_ascii=False), encoding="utf-8")
            changed = di.resolve_for_project(root, "drama")
            mismatch = film_review.generation_intent_binding(root, "drama", changed)
            self.assertEqual(mismatch["state"], "MISMATCH")
            self.assertIn("重新生成", mismatch["reason"])
            with self.assertRaises(ValueError):
                film_review.resolve_review_intent(changed, route="drama", project=root)

    def test_runner_state_records_generation_intent_provenance(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "run_all_for_provenance_test", ROOT / "runner/run_all.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        provenance = {
            "schema": "generation-intent-provenance/v1", "route": "drama",
            "declared": True, "master_path": "task/drama/drama-plan.json",
            "intent_sha256": "a" * 64, "source": "director_intent",
        }
        with tempfile.TemporaryDirectory() as temp:
            old_state = mod.STATE_FILE
            old_prov = mod._GEN_INTENT_PROVENANCE
            try:
                mod.STATE_FILE = Path(temp) / ".run_state.json"
                mod._GEN_INTENT_PROVENANCE = provenance
                mod.State().set("S01", "fp1", "completed", file="segments/S01.mp4")
                saved = json.loads(mod.STATE_FILE.read_text(encoding="utf-8"))
            finally:
                mod.STATE_FILE = old_state
                mod._GEN_INTENT_PROVENANCE = old_prov
        self.assertEqual(saved["S01"]["director_intent"], provenance)
        self.assertEqual(saved["S01"]["status"], "completed")

    def test_missing_generation_provenance_is_explicitly_not_recorded(self):
        import film_review
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plan = root / "task/drama/drama-plan.json"
            plan.parent.mkdir(parents=True)
            plan.write_text(json.dumps({"director_intent": self.INTENT},
                                       ensure_ascii=False), encoding="utf-8")
            current = di.resolve_for_project(root, "drama")
            result = film_review.generation_intent_binding(root, "drama", current)
            self.assertEqual(result["state"], "NOT_RECORDED")
            verified, binding = film_review.resolve_review_intent(
                current, route="drama", project=root)
            self.assertEqual(verified["intent_sha256"], current["intent_sha256"])
            self.assertEqual(binding["generation_intent"]["state"], "NOT_RECORDED")


if __name__ == "__main__":
    unittest.main()
