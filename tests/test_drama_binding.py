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
        self.assertIn("[Shot 2]\nAt 00:05.000, He turns.", out)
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
