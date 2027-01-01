import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))
from templates import build
from runner import run_all
import drama_binding as binding
import capability_decision as cd
import drama_timeline


class Binding(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "task").mkdir()
        self.plan = json.loads(
            (ROOT / "tests/fixtures/drama-plan.legacy.json").read_bytes()
        )
        self.scene = self.plan["scenes"][0]
        self.scene["scene_timeline"]["composition_events"] = [
            dict(start=0, end=12, frame_subjects=["CHAR-A", "CHAR-B"]),
            dict(start=12, end=18, frame_subjects=["CHAR-B"]),
            dict(start=18, end=24, frame_subjects=["CHAR-A"]),
        ]
        for i, event in enumerate(self.scene["scene_timeline"]["composition_events"]):
            event["event_id"]=f"CMP-{i}"
        self.doc = dict(assets=[], per_segment={})
        for n, cid in enumerate(("", "CHAR-A", "CHAR-B"), 1):
            path = f"{n}.png"
            (self.root / path).write_bytes(b"fixture")
            self.doc["assets"].append(
                dict(
                    source=path,
                    label=f"<Picture {n}>",
                    character_id=cid,
                    role="identity_costume" if cid else "world_scene",
                    effective_scope=["全片"],
                )
            )

    def preview(self):
        (self.root / "task/reference-map.json").write_text(json.dumps(self.doc))
        return binding.preview(self.root, self.plan)

    def test_visibility(self):
        slots, errors = self.preview()
        self.assertEqual(errors, [])
        self.assertEqual([row["file"] for row in slots["S02"]], ["1.png", "3.png"])
        self.assertEqual(slots["S02"][1]["picture_label"], "<Picture 2>")
        self.assertEqual([row["file"] for row in slots["S03"]], ["1.png", "2.png"])
        self.doc["per_segment"]["S02"] = {"add": ["<Picture 2>"]}
        self.assertTrue(any("OFFSCREEN" in e for e in self.preview()[1]))

    def test_pending(self):
        self.doc["per_segment"]["S02"] = dict(
            runtime_refs=[
                dict(
                    source_job="S01",
                    source_type="generated_video_frame",
                    capture={"mode": "end"},
                    authority=["body_pose"],
                    inherit_camera=False,
                )
            ]
        )
        slots, errors = self.preview()
        self.assertFalse(errors)
        row = slots["S02"][-1]
        self.assertEqual(row["status"], "pending")
        project = {
            "mode": "drama",
            "reference_resolution": {"file": "reference-resolution.json"},
            "scenes": [{"id": "S02", "ref_files": [r["file"] for r in slots["S02"]]}],
        }
        resolution = dict(
            schema="reference-resolution/v1",
            segments={"S02": {"references": slots["S02"]}},
        )
        (self.root / "reference-resolution.json").write_text(json.dumps(resolution))
        path = self.root / row["file"]
        self.assertNotIn(path, cd._static_inputs(project, self.root))
        with patch.object(run_all, "BASE", self.root):
            pre = []
            run_all.check_reference_resolution(project, project["scenes"], pre)
            self.assertFalse(pre)
            path.parent.mkdir()
            path.write_bytes(b"x" * 68)
            project["scenes"][0]["ref_files"].insert(1, "extra.png")
            run_all.check_reference_resolution(project, project["scenes"], pre)
            self.assertEqual(len(pre), 2)
            self.assertIn("PENDING_FILE", pre[0])
            self.assertTrue(any("PENDING_FILE" in e for e in self.preview()[1]))

    def test_binding(self):
        row = dict(
            character_id="A", role="identity_costume", subject_binding="<Subject 1>"
        )
        self.assertEqual(build._keyframe_index([row], "S01")[1], [])
        body = "subject_definitions:\n<Subject 1>: <Picture 1>\nsummary: x\nretention_analysis:\n<Picture 1> fully_preserved\ndetailed_description: x"
        self.assertEqual(binding.picture_errors(body, 1, [row]), [])
        self.assertTrue(binding.picture_errors(body, 2, [row, {"status": "pending"}]))
        self.assertTrue(binding.picture_errors(body + " <Picture 2>", 1, [row]))
        self.assertTrue(
            binding.picture_errors(body.replace("<Subject 1>", "<Subject 2>"), 1, [row])
        )

    def test_dialogue(self):
        lines = {line["line_id"]: line for line in self.plan["dialogue_lines"]}
        first, second = self.scene["jobs"][:2]
        body = "<d>[Chinese] " + lines["LINE-001"]["text"] + "</d>"
        self.assertFalse(binding.dialogue_errors(self.scene, first, lines, body))
        self.assertTrue(binding.dialogue_errors(self.scene, first, lines, body * 2))
        self.assertTrue(binding.dialogue_errors(self.scene, second, lines, body))
        events = self.scene["scene_timeline"]["dialogue_events"]
        events[0]["end"] = 12.1
        self.assertTrue(
            any(
                "boundary" in x["message"]
                for x in drama_timeline.timeline_errors(self.plan)
            )
        )
        self.plan["audio_strategy"] = "dialogue_drive"
        self.assertFalse(
            any(
                "boundary" in x["message"]
                for x in drama_timeline.timeline_errors(self.plan)
            )
        )
        events[1]["start"] = 12
        lines["LINE-002"]["overlap"] = "none"
        self.assertTrue(
            any(
                "overlap=none" in x["message"]
                for x in drama_timeline.timeline_errors(self.plan)
            )
        )
        lines["LINE-002"]["overlap"] = "interrupt"
        self.assertFalse(
            any(
                "overlap=none" in x["message"]
                for x in drama_timeline.timeline_errors(self.plan)
            )
        )


    def test_preview_projects_state_asset_identity(self):
        self.doc["assets"].append(dict(
            source="state.png", label="<Picture 3>", character_id="CHAR-A",
            role="appearance_state", asset_id="AST-INJ", state_key="injured",
            effective_scope=["all"],
        ))
        (self.root / "state.png").write_bytes(b"fixture")
        slots, errors = self.preview()
        self.assertEqual(errors, [])
        row = next(r for r in slots["S02"] if r.get("manifest_id") == "AST-INJ")
        self.assertEqual(row["state_key"], "injured")

    def test_appearance_state_binding_projection_flags_state_not_visible_to_model(self):
        import build_drama_job_context as ctx
        rows = [{"character_id": "C1", "side": "handoff_in",
                 "asset_ids": ["AST-A", "AST-B"]}]
        bound = ctx._appearance_bindings(rows, [
            {"manifest_id": "AST-A"},
            {"state_asset_ids": ["AST-B"]},
        ])
        self.assertEqual(bound[0]["unbound_asset_ids"], [])
        self.assertEqual(bound[0]["bound_asset_ids"], ["AST-A", "AST-B"])
        unbound = ctx._appearance_bindings(rows, [{"manifest_id": "AST-A"}])
        self.assertEqual(unbound[0]["bound_asset_ids"], ["AST-A"])
        self.assertEqual(unbound[0]["unbound_asset_ids"], ["AST-B"])
        self.assertEqual(ctx._appearance_bindings(rows, []), [])


class DialogueContract(unittest.TestCase):
    def setUp(self):
        self.line = dict(line_id="L1", character_id="A", text="一二三四五六", language="Chinese", vocal_mode="on_screen_dialogue")
        self.event = dict(event_id="D1", line_id="L1", start=0, end=1, character_id="A")
        self.job = dict(job_id="J1", continuity_mode="scene_opening", h3_mode="Ref2VA", scene_time_range=[0, 4],
                        duration_seconds=4, shot_refs=["SH1", "SH2"])
        self.scene = dict(scene_id="SC1", jobs=[self.job], shots=[
            dict(shot_id="SH1", scene_start=0, scene_end=2, composition=dict(frame_subjects=["A"])),
            dict(shot_id="SH2", scene_start=2, scene_end=4, composition=dict(frame_subjects=["B"])),
        ], scene_timeline=dict(dialogue_events=[self.event], camera_events=[]))
        self.plan = dict(schema_version="drama-director-plan/v2", scenes=[self.scene],
                         dialogue_lines=[self.line])

    def test_direct_build_and_compile_reject_event_swap_without_pictures(self):
        self.event["character_id"] = "B"
        self.scene["shots"] = self.scene["shots"][:1]
        self.scene["shots"][0]["scene_end"] = 4
        self.job["shot_refs"] = ["SH1"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / binding.PLAN
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(self.plan), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "G7 dialogue mismatch"):
                binding.compile_project_prompts(root)
            with self.assertRaisesRegex(build.BuildError, "G7 dialogue mismatch"):
                build.apply_reference_resolution({"mode": "drama"}, {"scenes": [{"id": "J1"}]},
                                                 root, "tela", {}, {})
            self.assertFalse((root / "reference-resolution.json").exists())

    def test_visibility_uses_event_interval_and_allows_cutaways(self):
        override = dict(start=0, end=1, frame_subjects=["B"])
        self.scene["scene_timeline"]["composition_events"] = [override]
        self.assertIn("on_screen_dialogue", str(drama_timeline.dialogue_binding_errors(self.plan)))
        for mode in ("off_screen_dialogue", "device_playback", "voiceover"):
            self.line["vocal_mode"] = mode
            self.assertFalse(drama_timeline.dialogue_binding_errors(self.plan))
        self.line["vocal_mode"] = "on_screen_dialogue"
        override["start"] = 0.5
        self.assertFalse(drama_timeline.dialogue_binding_errors(self.plan))

    def test_pace_advisory_uses_line_not_job_duration(self):
        targets = drama_timeline.drama_review_targets(self.plan)
        self.assertIn("6.0 字/秒", str(drama_timeline.review_notes(targets, "J1")))
        self.assertFalse(drama_timeline.review_notes(targets, "other"))
        import review_coverage
        shared = review_coverage._drama_shared_context(self.plan, ["job01"], ["job01"])
        self.assertEqual(shared["speech_windows"]["L1"]["han_per_second"], 6)
        self.assertEqual(review_coverage._drama_shared_context(self.plan, ["job01"], [])["speech_windows"], {})
        self.assertFalse(drama_timeline.dialogue_binding_errors(self.plan))

    def test_formal_speaker_and_unresolved_markers(self):
        row = dict(id="J1", prompt="(S1) speaks: <d>[Chinese] 一二三四五六</d>")
        self.assertFalse(binding.build_dialogue_errors(self.plan, [row]))
        row["prompt"] = row["prompt"].replace("S1", "S2") + "\n{V} {L} <Subject 3>"
        errors = str(binding.build_dialogue_errors(self.plan, [row]))
        for code in ("E_DRAMA_SPEAKER", "E_DRAMA_PLACEHOLDER", "E_LABEL_ROLE"):
            self.assertIn(code, errors)
        self.line["voice_profile_id"] = "V1"
        self.plan["voice_profiles"] = [dict(voice_id="V1", character_id="B")]
        self.assertIn("V1 belongs to B", str(drama_timeline.dialogue_binding_errors(self.plan)))

    def test_explicit_subject_owner_and_clipped_speaker_order(self):
        rows = [{"subject_binding": "<Subject 2>", "character_id": "B"}]
        body = "<Subject 2> (S1) speaks: <d>[Chinese] 一二三四五六</d>"
        issues = binding.dialogue_errors(self.scene, self.job, {"L1": self.line}, body, rows)
        self.assertIn("E_DRAMA_SPEAKER", str(issues))
        rows[0]["character_id"] = "A"
        self.assertFalse(binding.dialogue_errors(self.scene, self.job, {"L1": self.line}, body, rows))
        clipped = [dict(character_id="B", start=0, scene_start=2),
                   dict(character_id="A", start=0, scene_start=1)]
        self.assertEqual(binding.speaker_slots(clipped, {}), {"A": 1, "B": 2})

    def test_compiler_never_injects_repeated_or_missing_dialogue(self):
        self.scene["scene_timeline"]["dialogue_events"].append(
            dict(event_id="D2", line_id="L2", start=2, end=3, character_id="B"))
        lines = {"L1": self.line, "L2": dict(self.line, line_id="L2", character_id="B",
                                             text="一二三四五六")}
        body = ("detailed_description:\n[Shot 1] A turns: (S1) speaks: "
                "<d>[Chinese] 一二三四五六</d>\n[Shot 2] B replies.")
        kwargs = dict(scene=self.scene, job=self.job, lines_map=lines)
        out = binding.compile_prompt_body(body, **kwargs)
        # Only the canonical Shot timecode changes; no second line is invented or moved.
        self.assertIn("(S1) speaks: <d>[Chinese] 一二三四五六</d>", out)
        self.assertEqual(out.count("<d>"), 1)
        self.assertIn("E_DRAMA_SPEECH", "; ".join(
            binding.dialogue_errors(self.scene, self.job, lines, out)))
        authored = body.replace("B replies.", "B replies: (S2) speaks: <d>[Chinese] 一二三四五六</d>")
        fixed = binding.compile_prompt_body(authored, **kwargs)
        self.assertEqual(fixed.count("<d>"), 2)
        self.assertFalse(binding.dialogue_errors(self.scene, self.job, lines, fixed))


class DramaCompilationFlow(unittest.TestCase):
    def setUp(self):
        import artifact_compiler
        self.compiler = artifact_compiler
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / binding.PLAN
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes((ROOT / "tests/fixtures/drama-plan.legacy.json").read_bytes())
        self.prompts = self.root / "prompts"
        self.prompts.mkdir()
        plan = json.loads(self.source.read_text(encoding="utf-8"))
        scene = plan["scenes"][0]
        lines = {row["line_id"]: row for row in plan["dialogue_lines"]}
        for n, job in enumerate(scene["jobs"], 1):
            events = binding._job_dialogue(scene, job)
            slots = binding.speaker_slots(events, lines)
            spoken = []
            for ev in events:
                line = lines[ev["line_id"]]
                local = max(0.0, ev["start"] - job["scene_time_range"][0])
                spoken.append(f"At {binding._h3_time(local)}, (S{slots[line['character_id']]}) "
                              f"speaks: <d>[{line.get('language') or 'Chinese'}] {line['text']}</d>")
            body = ("## H3 BODY\nsubject_definitions:\nsummary: a question\n"
                    "retention_analysis: same room\ndetailed_description:\n"
                    "[Shot 1] She waits." + ("\n" + "\n".join(spoken) if spoken else "") + "\n"
                    "overall_soundscape: quiet\nnon_diegetic_music: N/A\n")
            (self.prompts / f"job{n:02d}.md").write_text(body, encoding="utf8")
        self.originals = {path.name: path.read_text(encoding="utf8")
                          for path in self.prompts.glob("job*.md")}
        self.first = self.prompts / "job01.md"
        self.draft = ("## H3 BODY\nsubject_definitions:\nsummary: a question\n"
                      "retention_analysis: same room\ndetailed_description:\n"
                      "[Shot 1] She waits.\noverall_soundscape: quiet\nnon_diegetic_music: N/A\n")

    def compile(self, write=True):
        return self.compiler.compile_target(self.root, "drama", include_prompts=True, write=write)

    def test_one_authority_through_context_prompt_review_audio_and_runner(self):
        import audio_production
        import build_drama_job_context as jobs
        import review_coverage as review
        op = {"op": "set", "target": "drama_plan", "selector": {"line_id": "LINE-001"},
              "field": "text", "value": "你从哪儿拿到这份文件的？"}
        self.compiler.apply_design(self.root, "drama", {"operations": [op]}, write=True)
        source = self.source.read_bytes()
        plan = json.loads(source)
        scene = plan["scenes"][0]
        event = scene["scene_timeline"]["dialogue_events"][0]
        self.assertNotIn("character_id", event)
        self.assertNotIn("text", event)
        self.assertEqual(self.compile(False)["status"], "BLOCKED")
        self.assertFalse((self.root / "task/generation").exists())
        self.assertNotIn(op["value"], self.first.read_text(encoding="utf8"))
        # The AI owns the native prompt: the changed dialogue must be edited into
        # the authored prompt; Python never injects or rewrites performance text.
        stale = self.first.read_text(encoding="utf8")
        self.first.write_text(stale.replace("你从哪里拿到的？", op["value"]), encoding="utf8")
        with patch.object(binding, "preview", wraps=binding.preview) as refs, \
                patch.object(drama_timeline, "drama_review_targets", wraps=drama_timeline.drama_review_targets) as targets:
            result = self.compile()
            self.assertEqual(result["status"], "COMPILED", result["issues"])
            self.assertEqual(refs.call_count, 1)
            self.assertEqual(targets.call_count, 1)
        self.assertEqual(self.source.read_bytes(), source)
        self.assertIn(op["value"], self.first.read_text(encoding="utf8"))
        self.assertEqual(self.compile()["status"], "UNCHANGED")
        rows = review.drama_review(self.root)["shots"]
        for jid in ("S01", "S02", "S03"):
            ctx = json.loads((self.root / f"task/generation/contexts/{jid}.json").read_bytes())
            self.assertEqual(ctx, jobs.build_context(self.source, jid))
            self.assertEqual(set(ctx["writing"]["guidance"]), {"共通", "短剧", "画面"})
            self.assertNotIn("写作指引", self.first.read_text(encoding="utf8"))
            self.assertEqual(ctx["shot_visibility"][0]["focus"],
                             next(row["focus"] for row in rows if row["job_id"] == jid))
            if jid == "S01":
                self.assertEqual(ctx["timeline"]["dialogue_events"][0]["character_id"], "CHAR-A")
                self.assertIn("LINE-001", ctx["speech_windows"])
                self.assertNotIn("LINE-002", ctx["speech_windows"])
                self.assertEqual(ctx["speaker_bindings"][0]["voice_id"], "VOICE-001")
                self.assertTrue(ctx["direction_scope"]["questions"])
        timing = audio_production.timing(self.root, plan)
        self.assertEqual([r["line_id"] for r in timing["lines"]], ["LINE-001", "LINE-002"])
        line = build._job_dialogue_lines(plan, scene, 0, 12)[0]
        self.assertEqual((line["speaker"], line["text"]), ("CHAR-A", op["value"]))

    def test_late_failure_and_recovery_leave_no_partial_prompt_or_context(self):
        last = self.prompts / "job03.md"
        last.write_text(self.draft + "{V}\n", encoding="utf8")
        before = self.first.read_bytes()
        blocked = self.compile()
        self.assertEqual(blocked["status"], "BLOCKED")
        self.assertIn("E_DRAMA_PLACEHOLDER", str(blocked["issues"]))
        self.assertEqual(self.first.read_bytes(), before)
        self.assertFalse((self.root / "task/generation").exists())
        last.write_text(self.originals["job03.md"], encoding="utf8")
        self.assertEqual(self.compile()["status"], "COMPILED")
        self.assertEqual(self.compile()["status"], "UNCHANGED")

    def test_write_interruption_rolls_back_prompts_and_contexts(self):
        last = self.prompts / "job03.md"
        last.write_text(last.read_text(encoding="utf8").replace(
            "[Shot 1] She waits.", "[Shot 1] At 00:00.000, She waits."), encoding="utf8")
        last_before = last.read_bytes()
        derived_last = self.root / "task/generation/compiled-prompts/job03.md"
        original = self.first.read_bytes()
        replace = self.compiler.os.replace

        def interrupted(source, target):
            # Source prompts are never written; interruption is simulated on a derived copy.
            if Path(target).resolve() == derived_last.resolve():
                raise OSError("simulated write interruption")
            return replace(source, target)

        with patch.object(self.compiler.os, "replace", side_effect=interrupted):
            result = self.compile()
        self.assertEqual(result["status"], "FAILED")
        self.assertIn("rolled back", str(result["issues"]))
        self.assertEqual(self.first.read_bytes(), original)
        self.assertEqual(last.read_bytes(), last_before)
        self.assertFalse(list(self.root.rglob(".compile-*")))
        self.assertFalse(list(self.root.glob("task/generation/contexts/*.json")))
        self.assertEqual(self.compile()["status"], "COMPILED")

    def test_concurrent_prompt_edit_is_preserved(self):
        project = self.compiler.COMPUTERS["drama"]
        def edit_during_compile(root, **kwargs):
            result = project(root, **kwargs)
            self.first.write_text("导演的新稿", encoding="utf8")
            return result
        with patch.dict(self.compiler.COMPUTERS, {"drama": edit_during_compile}):
            self.assertEqual(self.compile()["status"], "CONFLICT")
        self.assertEqual(self.first.read_text(encoding="utf8"), "导演的新稿")
        self.assertFalse((self.root / "task/generation").exists())

    def test_shot_questions_do_not_leak_combat_to_other_shots(self):
        import knowledge_architecture as ka
        from build_drama_job_context import _slice_combat_events
        shots = [{"shot_id": "SH1", "scene_start": 10, "scene_end": 12},
                 {"shot_id": "SH2", "scene_start": 12, "scene_end": 15}]
        events = _slice_combat_events([dict(event_id="CBT", start=12, end=14)], 10, 15)
        result = ka.drama_guidance(self.root, scene={"scene_id": "A"}, shots=shots,
                                   combat_events=events, vfx_events=[], window=(10, 15))
        self.assertEqual([d["shot_id"] for d in result["decisions"] if d.get("events")], ["SH2"])


class PromptCompiler(unittest.TestCase):
    def test_compiles_deterministic_prompt_facts_idempotently(self):
        from h3_rules import drama, syntax
        scene = {
            "scene_timeline": {"dialogue_events": [
                {"line_id": "L1", "start": 1.5, "character_id": "A"}]},
            "shots": [
                {"shot_id": "SH1", "scene_start": 0, "scene_end": 5},
                {"shot_id": "SH2", "scene_start": 5, "scene_end": 10},
            ],
        }
        job = {"job_id": "S01", "h3_mode": "Ref2VA", "scene_time_range": [0, 10],
               "duration_seconds": 10, "shot_refs": ["SH1", "SH2"]}
        scene["jobs"] = [job]
        lines = {"L1": {"line_id": "L1", "character_id": "A", "text": "等一下。",
                        "voice_profile_id": "V1"}}
        profiles = {"V1": {"voice_id": "V1", "language": "Chinese",
                           "voice_description": "Low steady voice."}}
        rows = [{"character_id": "A", "role": "identity_costume",
                 "subject_binding": "<Subject 1>"}]
        body = """subject_definitions:
<Subject 1> — face
summary: test
retention_analysis: <Picture 1> keep identity
detailed_description:
[Shot 1] She waits. At 00:01.500, (S1) speaks: <d>[Chinese] 等一下。</d>
Voice: Low steady voice.
[Shot 2] He turns.
overall_soundscape: room tone.
non_diegetic_music: N/A"""
        out = binding.compile_prompt_body(body, scene=scene, job=job, rows=rows,
                                          lines_map=lines, profiles=profiles)
        self.assertIn("[Shot 1]\nShe waits. At 00:01.500", out)
        self.assertIn("[Shot 2] At 00:05.000, He turns.", out)
        self.assertIn("<Picture 1>", out)
        self.assertIn("<d>[Chinese] 等一下。</d>", out)
        self.assertIn("Low steady voice.", out)
        self.assertEqual(out.count("<d>"), 1)
        self.assertFalse(binding.picture_errors(out, 1, rows))
        self.assertFalse(binding.dialogue_errors(scene, job, lines, out))
        audit = drama.Audit()
        drama.audit_ref_sections(out, audit, "job01.md")
        drama.audit_shot_syntax(out, job, 10, audit, "job01.md")
        drama.audit_voice_prompt(out, drama.expected_lines(scene, job, lines),
                                 profiles, audit, "job01.md", native=True)
        self.assertEqual(audit.errors, [])
        self.assertEqual(syntax.parse_subjects(out).duplicates, [])
        again = binding.compile_prompt_body(out, scene=scene, job=job, rows=rows,
                                            lines_map=lines, profiles=profiles)
        self.assertEqual(again, out)

    def test_compiler_maps_slots_without_inventing_reference_placeholders(self):
        scene = {"scene_timeline": {}, "shots": [{"shot_id": "SH1", "scene_start": 0, "scene_end": 5}]}
        job = {"job_id": "S01", "h3_mode": "Ref2VA", "scene_time_range": [0, 5],
               "duration_seconds": 5, "shot_refs": ["SH1"]}
        scene["jobs"] = [job]
        body = ("subject_definitions:\n<Subject 1> — face\nsummary: test\n"
                "retention_analysis: keep the authored face and coat\n"
                "detailed_description:\n[Shot 1] She waits.\n"
                "overall_soundscape: room tone.\nnon_diegetic_music: N/A")
        rows = [{"character_id": "A", "subject_binding": "<Subject 1>", "role": "identity_costume"}]
        out = binding.compile_prompt_body(body, scene=scene, job=job, rows=rows,
                                          lines_map={}, profiles={})
        # Allowed: mechanical slot mapping onto an explicit subject binding.
        self.assertIn("<Subject 1> — face <Picture 1>", out)
        # Forbidden: inventing retention verdict or generic reference prose.
        self.assertIn("retention_analysis: keep the authored face and coat", out)
        for invented in ("fully_preserved", "partially_preserved", "weak_reference", "— reference."):
            self.assertNotIn(invented, out)
        self.assertIn("E_DRAMA_PICTURE retention_analysis", "; ".join(binding.picture_errors(out, 1, rows)))

        no_binding = [{"character_id": "A", "role": "identity_costume"}]
        out2 = binding.compile_prompt_body(body, scene=scene, job=job, rows=no_binding,
                                           lines_map={}, profiles={})
        self.assertNotIn("<Picture 1>", out2)
        self.assertNotIn("— reference.", out2)
        self.assertIn("E_DRAMA_PICTURE subject_definitions", "; ".join(binding.picture_errors(out2, 1, no_binding)))

    def test_compiler_never_invents_dialogue_or_language_and_audit_rejects_it(self):
        scene = {"scene_timeline": {"dialogue_events": [
            {"line_id": "L1", "start": 1.0, "character_id": "A"}]},
            "shots": [{"shot_id": "SH1", "scene_start": 0, "scene_end": 5}],
            "jobs": []}
        job = {"job_id": "S01", "h3_mode": "Ref2VA", "scene_time_range": [0, 5],
               "duration_seconds": 5, "shot_refs": ["SH1"]}
        scene["jobs"] = [job]
        lines = {"L1": {"line_id": "L1", "character_id": "A", "text": "等一下。", "voice_profile_id": "V1"}}
        body = ("subject_definitions:\n<Subject 1> — face\nsummary: test\n"
                "retention_analysis: keep\ndetailed_description:\n[Shot 1] She waits.\n"
                "overall_soundscape: room tone.\nnon_diegetic_music: N/A")
        out = binding.compile_prompt_body(body, scene=scene, job=job, rows=[],
                                          lines_map=lines, profiles={"V1": {"voice_id": "V1"}})
        self.assertNotIn("<d>", out)
        self.assertIn("E_DRAMA_SPEECH", "; ".join(
            binding.dialogue_errors(scene, job, lines, out)))
        empty_language = out.replace("She waits.",
                                     "(S1) speaks: <d>[] 等一下。</d> She waits.")
        self.assertIn("E_DRAMA_LANGUAGE", "; ".join(
            binding.dialogue_errors(scene, job, lines, empty_language)))

    def test_first_shot_preserves_inline_event_clocks_across_compilation(self):
        from h3_rules import syntax, drama
        scene = {"shots": [{"shot_id": "SH1", "scene_start": 0, "scene_end": 5}]}
        job = {"job_id": "JOB01", "h3_mode": "Ref2VA", "scene_time_range": [0, 5],
               "duration_seconds": 5, "shot_refs": ["SH1"]}
        scene["jobs"] = [job]
        for event in ("At 00:01.900, (S1) speaks: <d>[Chinese] 只讨一个。</d>",
                      "The hand rises. At 00:00.400, the wood strikes the cart.",
                      "At 00:00.000, (S1) speaks: <d>[Chinese] 停。</d>"):
            with self.subTest(event=event):
                text = "detailed_description:\n[Shot 1] " + event + "\noverall_soundscape: room"
                out = binding.compile_prompt_body(text, scene=scene, job=job)
                self.assertIn(event, out)
                self.assertEqual(binding.compile_prompt_body(out, scene=scene, job=job), out)
                self.assertFalse(syntax.parse_shots(out).errors)
                audit = drama.Audit()
                drama.audit_shot_syntax(out, job, 5, audit, "job01.md")
                self.assertFalse(audit.errors)

        # A bare range is not an H3 event. Do not hide its diagnostic by moving it.
        invalid = "detailed_description:\n[Shot 1] 00:00.000–00:02.000 Wait."
        result = binding.compile_prompt_body(invalid, scene=scene, job=job)
        self.assertEqual(syntax.parse_shots(result).errors[0]["code"], "E_SHOT_FIRST_TIMESTAMP")

    def test_first_shot_clocks_agree_between_audit_and_final_format(self):
        import final_format
        from h3_rules import drama
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "prompts").mkdir()
            for tail, invalid in ((" 00:00.100 Title", True), (" Wait. At 00:01.500, turn.", True),
                                  ("\nAt 00:01.500, turn.", False)):
                with self.subTest(tail=tail):
                    body = "detailed_description:\n[Shot 1]" + tail
                    audit = drama.Audit()
                    drama.audit_shot_syntax(body, {}, 4, audit, "job01.md")
                    self.assertEqual(bool(audit.errors), invalid)
                    (root / "prompts/job01.md").write_text("## H3 BODY\n" + body, encoding="utf8")
                    result = final_format.collect(root)
                    self.assertEqual(any(e["check"] == "shot-syntax" for e in result["errors"]), invalid)

    def test_single_shot_dialogue_keeps_its_timestamp_and_is_idempotent(self):
        scene = {
            "scene_timeline": {"dialogue_events": [
                {"line_id": "L1", "start": 1.5, "character_id": "A"}]},
            "shots": [{"shot_id": "SH1", "scene_start": 0, "scene_end": 5}],
        }
        job = {"job_id": "S01", "h3_mode": "Ref2VA", "scene_time_range": [0, 5],
               "duration_seconds": 5, "shot_refs": ["SH1"]}
        scene["jobs"] = [job]
        lines = {"L1": {"line_id": "L1", "character_id": "A", "text": "等一下。",
                        "voice_profile_id": "V1"}}
        profiles = {"V1": {"voice_id": "V1", "language": "Chinese",
                           "voice_description": "Low steady voice."}}
        rows = [{"character_id": "A", "role": "identity_costume",
                 "subject_binding": "<Subject 1>"}]
        body = """subject_definitions:
<Subject 1> — face
summary: test
retention_analysis: keep identity
detailed_description:
[Shot 1] At 00:00.000, She waits.
overall_soundscape: room tone.
non_diegetic_music: N/A"""
        out = binding.compile_prompt_body(body, scene=scene, job=job, rows=rows,
                                          lines_map=lines, profiles=profiles)
        self.assertIn("[Shot 1] She waits.", out)
        self.assertNotIn("<d>", out)
        authored = body.replace(
            "[Shot 1] At 00:00.000, She waits.",
            "[Shot 1] She waits. At 00:01.500, <Subject 1> (S1) speaks: <d>[Chinese] 等一下。</d>")
        compiled = binding.compile_prompt_body(authored, scene=scene, job=job, rows=rows,
                                               lines_map=lines, profiles=profiles)
        self.assertIn("At 00:01.500, <Subject 1> (S1) speaks: <d>[Chinese] 等一下。</d>", compiled)
        self.assertEqual(binding.compile_prompt_body(compiled, scene=scene, job=job, rows=rows,
                                                     lines_map=lines, profiles=profiles), compiled)

    def test_multishot_multiline_output_matches_shared_syntax_parser(self):
        from h3_rules import drama, syntax
        scene = {
            "scene_timeline": {"dialogue_events": []},
            "shots": [
                {"shot_id": "SH1", "scene_start": 0, "scene_end": 3.2},
                {"shot_id": "SH2", "scene_start": 3.2, "scene_end": 5.6},
                {"shot_id": "SH3", "scene_start": 5.6, "scene_end": 10},
            ],
        }
        job = {"job_id": "S01", "h3_mode": "Ref2VA", "scene_time_range": [0, 10],
               "duration_seconds": 10, "shot_refs": ["SH1", "SH2", "SH3"]}
        scene["jobs"] = [job]
        body = """subject_definitions:
<Subject 1> — face
summary: test
retention_analysis: keep identity
detailed_description:
[Shot 1] At 00:00.000, She waits in the doorway.
[Shot 2] At 00:03.900, He turns toward the desk.
He keeps one hand on the folder.
[Shot 3] She looks up.
The lamp flickers once.
overall_soundscape: room tone.
non_diegetic_music: N/A"""
        out = binding.compile_prompt_body(body, scene=scene, job=job,
                                          rows=[], lines_map={}, profiles={})
        self.assertIn("[Shot 1] She waits in the doorway.", out)
        self.assertIn("[Shot 2] At 00:03.200, He turns toward the desk.", out)
        self.assertIn("He keeps one hand on the folder.", out)
        self.assertIn("[Shot 3] At 00:05.600, She looks up.", out)
        self.assertIn("The lamp flickers once.", out)
        self.assertEqual(out.count("At 00:03.200"), 1)
        self.assertNotIn("00:03.900", out)
        parsed = syntax.parse_shots(syntax.shot_field_text(out))
        self.assertEqual(parsed.errors, [])
        self.assertEqual([s.number for s in parsed.shots], [1, 2, 3])
        self.assertEqual([s.timestamp_ms for s in parsed.shots], [None, 3200, 5600])
        audit = drama.Audit()
        drama.audit_shot_syntax(out, job, 10, audit, "job01.md")
        self.assertEqual(audit.errors, [])
        again = binding.compile_prompt_body(out, scene=scene, job=job,
                                            rows=[], lines_map={}, profiles={})
        self.assertEqual(again, out)

    def test_missing_or_non_increasing_design_time_is_rejected(self):
        base = {
            "scene_timeline": {"dialogue_events": []},
            "jobs": [],
        }
        job = {"job_id": "S01", "h3_mode": "Ref2VA", "scene_time_range": [0, 10],
               "duration_seconds": 10, "shot_refs": ["SH1", "SH2"]}
        body = """subject_definitions:
<Subject 1> — face
summary: test
retention_analysis: keep identity
detailed_description:
[Shot 1] She waits.
[Shot 2] He turns.
overall_soundscape: room tone.
non_diegetic_music: N/A"""
        missing = dict(base, shots=[
            {"shot_id": "SH1", "scene_start": 0, "scene_end": 5},
            {"shot_id": "SH2", "scene_end": 10},
        ])
        missing["jobs"] = [job]
        with self.assertRaisesRegex(ValueError, "no numeric scene_start"):
            binding.compile_prompt_body(body, scene=missing, job=job)
        non_increasing = dict(base, shots=[
            {"shot_id": "SH1", "scene_start": 0, "scene_end": 5},
            {"shot_id": "SH2", "scene_start": 0, "scene_end": 10},
        ])
        non_increasing["jobs"] = [job]
        with self.assertRaisesRegex(ValueError, "strictly positive and increasing"):
            binding.compile_prompt_body(body, scene=non_increasing, job=job)

    def test_three_job_project_compilation_passes_syntax_and_is_stable(self):
        from h3_rules import syntax
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = {
                "schema_version": "drama-director-plan/v2",
                "scenes": [{
                    "scene_id": "SC1",
                    "shots": [
                        {"shot_id": "SH1", "scene_start": 0, "scene_end": 4},
                        {"shot_id": "SH2", "scene_start": 4, "scene_end": 12},
                        {"shot_id": "SH3", "scene_start": 12, "scene_end": 18},
                        {"shot_id": "SH4", "scene_start": 18, "scene_end": 24},
                    ],
                    "jobs": [
                        {"job_id": "S01", "h3_mode": "Ref2VA", "scene_time_range": [0, 12],
                         "duration_seconds": 12, "shot_refs": ["SH1", "SH2"]},
                        {"job_id": "S02", "h3_mode": "Ref2VA", "scene_time_range": [12, 18],
                         "duration_seconds": 6, "shot_refs": ["SH3"]},
                        {"job_id": "S03", "h3_mode": "Ref2VA", "scene_time_range": [18, 24],
                         "duration_seconds": 6, "shot_refs": ["SH4"]},
                    ],
                }],
            }
            (root / "task/drama").mkdir(parents=True)
            (root / "task/drama/drama-plan.json").write_text(
                json.dumps(plan), encoding="utf-8")
            (root / "prompts").mkdir()
            bodies = {
                "job01.md": """subject_definitions:
<Subject 1> — face
summary: job 01
retention_analysis: keep identity
detailed_description:
[Shot 1] She waits.
[Shot 2] At 00:09.000, He turns.
He keeps the folder closed.
overall_soundscape: room tone.
non_diegetic_music: N/A
""",
                "job02.md": """subject_definitions:
<Subject 1> — face
summary: job 02
retention_analysis: keep identity
detailed_description:
[Shot 1] At 00:00.000, She listens.
overall_soundscape: room tone.
non_diegetic_music: N/A
""",
                "job03.md": """subject_definitions:
<Subject 1> — face
summary: job 03
retention_analysis: keep identity
detailed_description:
[Shot 1] She looks away.
overall_soundscape: room tone.
non_diegetic_music: N/A
""",
            }
            for name, body in bodies.items():
                (root / "prompts" / name).write_text("## H3 BODY\n" + body, encoding="utf-8")
            sources_before = {name: (root / "prompts" / name).read_bytes() for name in bodies}
            result = binding.compile_project_prompts(root)
            self.assertEqual(result["jobs"], 3)
            self.assertEqual(result["changed"], ["S01", "S02", "S03"])
            expected = {
                "job01.md": ([1, 2], [None, 4000], ["She waits.", "He keeps the folder closed."]),
                "job02.md": ([1], [None], ["She listens."]),
                "job03.md": ([1], [None], ["She looks away."]),
            }
            for name, (numbers, times, prose) in expected.items():
                self.assertEqual((root / "prompts" / name).read_bytes(), sources_before[name],
                                 f"source prompt must not be modified: {name}")
                text = (root / "task/generation/compiled-prompts" / name).read_text(encoding="utf-8")
                body = text.split("## H3 BODY", 1)[1].strip("\n")
                parsed = syntax.parse_shots(syntax.shot_field_text(body))
                self.assertEqual(parsed.errors, [], name)
                self.assertEqual([s.number for s in parsed.shots], numbers, name)
                self.assertEqual([s.timestamp_ms for s in parsed.shots], times, name)
                for line in prose:
                    self.assertIn(line, body, name)
                if name == "job01.md":
                    self.assertIn("[Shot 2] At 00:04.000, He turns.", body)
                    self.assertNotIn("00:09.000", body)
            second = binding.compile_project_prompts(root)
            self.assertEqual(second["changed"], [])

    def test_compile_project_prompts_preserves_body_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = json.loads((ROOT / "tests/fixtures/drama-plan.legacy.json").read_bytes())
            (root / "task/drama").mkdir(parents=True)
            (root / "task/drama/drama-plan.json").write_text(json.dumps(plan), encoding="utf-8")
            (root / "prompts").mkdir()
            target = root / "prompts/job01.md"
            target.write_text("## H3 BODY\nsubject_definitions:\n<Subject 1> — face\n"
                              "summary: test\nretention_analysis: keep\n"
                              "detailed_description:\n[Shot 1] At 00:00.000,\n"
                              "She waits: (S1) speaks: <d>[Chinese] 你从哪里拿到的？</d>\n"
                              "overall_soundscape: tone\nnon_diegetic_music: N/A\n",
                              encoding="utf-8")
            source_before = target.read_text(encoding="utf-8")
            result = binding.compile_project_prompts(root)
            self.assertEqual(result["changed"], ["S01"])
            self.assertEqual(target.read_text(encoding="utf-8"), source_before)
            text = (root / "task/generation/compiled-prompts/job01.md").read_text(encoding="utf-8")
            self.assertTrue(text.startswith("## H3 BODY\nsubject_definitions:"))
            # Authored dialogue is preserved exactly; the compiler removes only
            # the illegal Shot-1 timecode and never writes a line into the prompt.
            self.assertEqual(text.count("<d>"), 1)
            self.assertIn("She waits: (S1) speaks: <d>[Chinese] 你从哪里拿到的？</d>", text)
            self.assertNotIn("[Shot 1] At 00:00.000", text)
            self.assertEqual(binding.compile_project_prompts(root)["changed"], [])

    def test_schema_check_reports_schema_and_timeline_conflicts_together(self):
        import check_deliverables as cd
        plan = json.loads((ROOT / "tests/fixtures/drama-plan.legacy.json").read_bytes())
        plan["unexpected_top_level_field"] = True
        plan["scenes"][0]["jobs"][0]["scene_time_range"] = [0, 9]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "drama-plan.json"
            path.write_text(json.dumps(plan), encoding="utf-8")
            state, errors = cd.schema_check(path, "schemas/drama-plan-v2.schema.json")
        self.assertEqual(state, "INVALID")
        messages = " | ".join(e["message"] for e in errors)
        self.assertIn("Additional properties", messages)
        self.assertIn("scene_time_range gap", messages)


class DirectorToExecutionVertical(unittest.TestCase):
    def test_fl2va_choice_and_continuity_reach_build_scene_sources(self):
        plan = json.loads((ROOT / "examples/drama/drama-plan.minimal.example.json").read_text(encoding="utf-8"))
        shot = plan["scenes"][0]["shots"][0]
        shot["generation_strategy"] = {
            "mode": "fl2va",
            "keyframes": {
                "first": {"source": "asset", "asset_id": "AST-FIRST", "owner": "director"},
                "last": {"source": "asset", "asset_id": "AST-LAST", "owner": "director"},
            },
            "rationale": {
                "visual_problem": "起止状态必须锁定",
                "why_this_mode": "首尾帧联合控制",
                "why_keyframes": "起止姿态都可精确描述",
                "why_not_others": "纯提示词无法稳定控制两端",
            },
        }
        job = plan["scenes"][0]["jobs"][0]
        job["h3_mode"] = "FL2VA"
        job["continuity_mode"] = "same_shot_continuation"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "task/drama/drama-plan.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            items = build.load_scene_sources(
                {"mode": "drama", "scenes": {"from": "director_plan", "file": "task/drama/drama-plan.json"}},
                root)
        item = items[0]
        self.assertEqual(item["id"], "S01")
        self.assertEqual(item["continuity_mode"], "same_shot_continuation")
        self.assertEqual(item["generation_strategy"]["mode"], "fl2va")
        self.assertEqual(
            [item["generation_strategy"]["keyframes"][side]["asset_id"] for side in ("first", "last")],
            ["AST-FIRST", "AST-LAST"])
        self.assertNotIn("rationale", item["generation_strategy"])


class DesignDigestExecutionBoundary(unittest.TestCase):
    def test_art_prose_does_not_invalidate_but_execution_inputs_do(self):
        import copy
        import design_binding
        plan = json.loads((ROOT / "examples/drama/drama-plan.minimal.example.json").read_text(encoding="utf-8"))
        plan["scenes"][0]["jobs"][0]["job_id"] = "S01"
        plan["scenes"][0]["shots"][0]["generation_strategy"] = {
            "mode": "ref2va", "rationale": {"visual_problem": "original words"}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets").mkdir()
            (root / "assets/hero.png").write_bytes(b"hero-v1")
            (root / "assets/ref.png").write_bytes(b"ref-v1")
            (root / "assets/audio.mp3").write_bytes(b"audio-v1")
            (root / "assets/first.png").write_bytes(b"first-v1")
            project = {"mode": "drama", "scenes": [{
                "id": "S01", "prompt": "detailed_description:\n[Shot 1] She waits.\n",
                "seconds": 5, "ref_files": ["assets/hero.png"], "audio_file": "assets/audio.mp3",
            }]}

            def digest(p=plan, pr=project):
                return design_binding.job_design_digest(
                    root, pr, "S01", route="drama", drama_plan=p)[0]

            base = digest()
            # Art prose / legacy state copies / strategy rationale are outside execution identity.
            art = copy.deepcopy(plan)
            art["scenes"][0]["dramatic_change"] = "changed mood"
            art["scenes"][0]["starting_state"] = {"continuity": "old"}
            art["scenes"][0]["blocking"] = {"axis_definition": "new axis"}
            art["scenes"][0]["audio_direction"] = {"silence_policy": "hold silence"}
            art["scenes"][0]["beats"] = [{"beat_id": "B1", "summary": "new beat"}]
            art["scenes"][0]["shots"][0]["composition"] = {"shot_size": "extreme close"}
            art["scenes"][0]["shots"][0]["camera_design"] = {"mode": "whip pan"}
            art["scenes"][0]["shots"][0]["audience_purpose"] = "new purpose"
            art["scenes"][0]["shots"][0]["generation_strategy"] = {
                "mode": "ref2va", "rationale": {"visual_problem": "different wording"}}
            self.assertEqual(digest(p=art), base)

            # Actual prompt, reference media, first/last binding, mode and window changes do invalidate.
            pr = copy.deepcopy(project)
            pr["scenes"][0]["prompt"] += "\n[Shot 2] She turns.\n"
            self.assertNotEqual(digest(pr=pr), base)

            (root / "assets/hero.png").write_bytes(b"hero-v2")
            self.assertNotEqual(digest(), base)
            (root / "assets/hero.png").write_bytes(b"hero-v1")

            pr = copy.deepcopy(project)
            pr["scenes"][0]["first_frame"] = "assets/first.png"
            self.assertNotEqual(digest(pr=pr), base)

            pr = copy.deepcopy(project)
            pr["scenes"][0]["window_plan"] = {"schema": "tela-window-plan/v1", "frames": 124}
            self.assertNotEqual(digest(pr=pr), base)

            mode = copy.deepcopy(plan)
            mode["scenes"][0]["jobs"][0]["h3_mode"] = "I2VA"
            self.assertNotEqual(digest(p=mode), base)


class PromptFidelity(unittest.TestCase):
    def test_compile_prompt_body_preserves_dense_directing_prose(self):
        scene = {"shots": [{"shot_id": "SH1", "scene_start": 0, "scene_end": 5},
                           {"shot_id": "SH2", "scene_start": 5, "scene_end": 10}]}
        job = {"job_id": "S01", "h3_mode": "T2VA", "scene_time_range": [0, 10],
               "duration_seconds": 10, "shot_refs": ["SH1", "SH2"]}
        scene["jobs"] = [job]
        dense1 = ("Close on her trembling fingers as the ceramic cup slips half an inch; "
                  "his left hand snaps out under her wrist while his right shoulder turns "
                  "to shield her from the doorway shadow, breath held.")
        dense2 = ("The lantern flame gutters hard left; both heads turn on the same beat "
                  "as the thunderclap lands, and her whisper lands after the silence.")
        body = ("subject_definitions:\n<Subject 1> — face\nsummary: test\n"
                "retention_analysis: keep identity\ndetailed_description:\n"
                f"[Shot 1] {dense1}\n[Shot 2] At 00:05.000, {dense2}\n"
                "overall_soundscape: rain.\nnon_diegetic_music: N/A")
        out = binding.compile_prompt_body(body, scene=scene, job=job, rows=[], lines_map={}, profiles={})
        self.assertIn(dense1, out)
        self.assertIn(dense2, out)
        self.assertEqual(out, binding.compile_prompt_body(out, scene=scene, job=job,
                                                          rows=[], lines_map={}, profiles={}))

    def test_compiler_never_invents_art_prose_or_competes_with_real_voice_reference(self):
        scene = {"shots": [{"shot_id": "SH1", "scene_start": 0, "scene_end": 5}]}
        job = {"job_id": "S01", "h3_mode": "Ref2VA", "scene_time_range": [0, 5],
               "duration_seconds": 5, "shot_refs": ["SH1"]}
        scene["jobs"] = [job]
        body = ("subject_definitions:\n<Subject 1> — face\nsummary: test\n"
                "retention_analysis: keep authored face and coat\n"
                "detailed_description:\n[Shot 1] She waits by the rain-streaked window, breath shallow.\n"
                "overall_soundscape: rain on glass.\nnon_diegetic_music: N/A")
        same = binding.compile_prompt_body(body, scene=scene, job=job, rows=[], lines_map={}, profiles={})
        self.assertEqual(same, body)

        scene["scene_timeline"] = {"dialogue_events": [
            {"line_id": "L1", "start": 1.0, "character_id": "A"}]}
        lines = {"L1": {"line_id": "L1", "character_id": "A", "text": "等一下。", "voice_profile_id": "V1"}}
        profiles = {"V1": {"voice_id": "V1", "language": "Chinese", "reference_audio_id": "VOICE-A",
                           "voice_description": "Low breathy alto near a whisper."}}
        out = binding.compile_prompt_body(body, scene=scene, job=job, rows=[],
                                          lines_map=lines, profiles=profiles)
        self.assertEqual(out, body)
        self.assertNotIn("Low breathy alto", out)
        self.assertNotIn("At 00:01.000", out)
        self.assertIn("E_DRAMA_SPEECH", "; ".join(
            binding.dialogue_errors(scene, job, lines, out)))

    def test_dense_genres_and_modes_keep_artistic_detail(self):
        samples = {
            "combat": "His lead heel digs in, hips coil, the blade whips from low right to high left, "
                      "sparks shear off the guard as her wrist folds and she answers with a knee check.",
            "fl2va": "From the first-frame stillness, her fingers unclench, weight rolls onto the front foot, "
                     "then she turns and reaches the lamp as the last-frame mark.",
            "multi_person": "A stays screen-left watching B; C leans in from the doorway behind B, catches A's eye, "
                            "and A answers with a small head shake while B keeps talking.",
            "voiceover": "Her lips stay closed while the inner voice overlaps the room tone: 'Don't turn around.'",
            "lighting": "The practical lamp on the desk flares warm as the overhead tube dies cold; a hard slash "
                        "of corridor light sweeps across her cheek on the downbeat.",
            "music_beat": "On the snare she snaps the fan shut; on the bass drop the camera pivots and the crowd "
                          "takes one step back.",
        }
        for name, prose in samples.items():
            with self.subTest(name=name):
                scene = {"shots": [{"shot_id": "SH1", "scene_start": 0, "scene_end": 5}]}
                job = {"job_id": "S01", "h3_mode": "T2VA", "scene_time_range": [0, 5],
                       "duration_seconds": 5, "shot_refs": ["SH1"]}
                scene["jobs"] = [job]
                body = ("subject_definitions:\n<Subject 1> — face\nsummary: test\n"
                        "retention_analysis: keep identity\ndetailed_description:\n"
                        f"[Shot 1] {prose}\noverall_soundscape: room tone.\nnon_diegetic_music: N/A")
                out = binding.compile_prompt_body(body, scene=scene, job=job,
                                                  rows=[], lines_map={}, profiles={})
                self.assertIn(prose, out, name)
