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
            (ROOT / "examples/drama/drama-plan.example.json").read_bytes()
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
retention_analysis: keep identity
detailed_description:
[Shot 1] At 00:00.000, She waits.
[Shot 2] He turns.
overall_soundscape: room tone.
non_diegetic_music: N/A"""
        out = binding.compile_prompt_body(body, scene=scene, job=job, rows=rows,
                                          lines_map=lines, profiles=profiles)
        self.assertIn("[Shot 1] She waits.", out)
        self.assertIn("[Shot 2] At 00:05.000, He turns.", out)
        self.assertNotIn("At 00:00.000", out)
        self.assertIn("<Picture 1>", out)
        self.assertIn("<d>[Chinese] 等一下。</d>", out)
        self.assertIn("Low steady voice.", out)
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
        self.assertIn("At 00:01.500, <Subject 1> (S1) speaks: <d>[Chinese] 等一下。</d>", out)
        self.assertNotIn("At 00:00.000", out)
        again = binding.compile_prompt_body(out, scene=scene, job=job, rows=rows,
                                            lines_map=lines, profiles=profiles)
        self.assertEqual(again, out)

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
            result = binding.compile_project_prompts(root)
            self.assertEqual(result["jobs"], 3)
            self.assertEqual(result["changed"], ["S01", "S02"])
            expected = {
                "job01.md": ([1, 2], [None, 4000], ["She waits.", "He keeps the folder closed."]),
                "job02.md": ([1], [None], ["She listens."]),
                "job03.md": ([1], [None], ["She looks away."]),
            }
            for name, (numbers, times, prose) in expected.items():
                text = (root / "prompts" / name).read_text(encoding="utf-8")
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
            plan = json.loads((ROOT / "examples/drama/drama-plan.example.json").read_bytes())
            (root / "task/drama").mkdir(parents=True)
            (root / "task/drama/drama-plan.json").write_text(json.dumps(plan), encoding="utf-8")
            (root / "prompts").mkdir()
            target = root / "prompts/job01.md"
            target.write_text("## H3 BODY\nsubject_definitions:\n<Subject 1> — face\n"
                              "summary: test\nretention_analysis: keep\n"
                              "detailed_description:\n[Shot 1]\nShe waits.\n"
                              "overall_soundscape: tone\nnon_diegetic_music: N/A\n",
                              encoding="utf-8")
            result = binding.compile_project_prompts(root)
            self.assertEqual(result["changed"], ["S01"])
            text = target.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("## H3 BODY\nsubject_definitions:"))
            self.assertIn("<d>[Chinese] 你从哪里拿到的？</d>", text)
            self.assertEqual(binding.compile_project_prompts(root)["changed"], [])

    def test_schema_check_reports_schema_and_timeline_conflicts_together(self):
        import check_deliverables as cd
        plan = json.loads((ROOT / "examples/drama/drama-plan.example.json").read_bytes())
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
