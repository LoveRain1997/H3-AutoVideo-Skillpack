# -*- coding: utf-8 -*-
"""P0-4: Shot/Job/Segment separation for dance storyboards."""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import dance_jobs  # noqa: E402
import gen_build_config as gbc  # noqa: E402


def write_json(path: Path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def shot(sid, start, end, **extra):
    row = {"id": sid, "start": start, "end": end, "motion_refs": ["M01"],
           "subject": "舞者", "size": "full", "start_state": "站", "end_state": "转"}
    row.update(extra)
    return row


def silent_wav(path: Path, seconds=6, rate=8000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds))


def board(jobs):
    return {"schema": "storyboard/v1", "segments": [{
        "id": "SEG01", "seconds": 6,
        "shots": [shot("SEG01-SH01", 0, 2), shot("SEG01-SH02", 2, 4),
                  shot("SEG01-SH03", 4, 6)],
        "jobs": jobs,
    }]}


JOBS = [
    {"id": "SEG01-J01", "shots": ["SEG01-SH01", "SEG01-SH02"]},
    {"id": "SEG01-J02", "shots": ["SEG01-SH03"]},
]


class DanceJobPartitionTests(unittest.TestCase):
    def test_jobs_partition_shots_with_local_windows(self):
        jobs = dance_jobs.jobs_for_storyboard(board(JOBS))
        self.assertEqual([j["id"] for j in jobs], ["SEG01-J01", "SEG01-J02"])
        self.assertEqual([j["seconds"] for j in jobs], [4.0, 2.0])
        self.assertEqual([len(j["shots"]) for j in jobs], [2, 1])
        self.assertEqual([j["prompt_file"] for j in jobs],
                         ["prompts/seg01-j01.md", "prompts/seg01-j02.md"])

    def test_partition_must_cover_every_shot_in_order(self):
        with self.assertRaisesRegex(dance_jobs.DanceJobsError, "恰好分区覆盖"):
            dance_jobs.jobs_for_storyboard(board([
                {"id": "SEG01-J01", "shots": ["SEG01-SH02"]},
                {"id": "SEG01-J02", "shots": ["SEG01-SH01", "SEG01-SH03"]},
            ]))
        with self.assertRaisesRegex(dance_jobs.DanceJobsError, "恰好分区覆盖"):
            dance_jobs.jobs_for_storyboard(board([
                {"id": "SEG01-J01", "shots": ["SEG01-SH01", "SEG01-SH02"]},
            ]))

    def test_segment_level_action_previsualization_must_move_to_job(self):
        doc = board(JOBS)
        doc["segments"][0]["action_previsualization"] = {"status": "required", "reason": "test"}
        with self.assertRaisesRegex(dance_jobs.DanceJobsError, "下沉到具体 jobs"):
            dance_jobs.jobs_for_storyboard(doc)

    def test_legacy_storyboard_remains_single_job(self):
        doc = {"segments": [{"id": "SEG01", "seconds": 4,
                             "shots": [shot("SEG01-SH01", 0, 4)]}]}
        jobs = dance_jobs.jobs_for_storyboard(doc)
        self.assertEqual([(j["id"], j["legacy_single_job"], j["prompt_file"]) for j in jobs],
                         [("SEG01", True, "prompts/seg01.md")])


class DeriveAndPromptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "task").mkdir()
        (self.root / "prompts").mkdir()

    def write_base(self, jobs=JOBS, with_audio=True):
        write_json(self.root / "task/storyboard.json", board(jobs))
        write_json(self.root / "task/dance-composition.json", {
            "schema": "dance-composition/v1",
            "segments": [{"id": "SEG01", "seconds": 6, "visual_event": "转身"}],
        })
        if with_audio:
            wav = self.root / "task/audio_cuts/seg01.wav"
            silent_wav(wav)
            write_json(self.root / "task/cuts_manifest.json", {
                "segments": [{"id": "SEG01", "seg": "SEG01", "start": 0, "end": 6,
                              "seconds": 6, "audio_file": "task/audio_cuts/seg01.wav",
                              "audio_sha256": hashlib.sha256(wav.read_bytes()).hexdigest()}],
            })

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is required for job audio slicing")
    def test_derive_multiple_jobs_and_slice_audio(self):
        self.write_base()
        doc, fact = gbc.derive_dance_segments(self.root, self.root / "task/storyboard.json")
        rows = {s["id"]: s for s in doc["segments"]}
        self.assertEqual(list(rows), ["SEG01-J01", "SEG01-J02"])
        self.assertEqual(rows["SEG01-J01"]["prompt_file"], "prompts/seg01-j01.md")
        self.assertEqual(rows["SEG01-J01"]["shots"], 2)
        self.assertEqual(rows["SEG01-J01"]["seconds"], 4.0)
        self.assertEqual(rows["SEG01-J02"]["shots"], 1)
        self.assertEqual(rows["SEG01-J02"]["seconds"], 2.0)
        self.assertNotEqual(rows["SEG01-J01"]["audio_file"], "task/audio_cuts/seg01.wav")
        self.assertNotEqual(rows["SEG01-J01"]["audio_file"], rows["SEG01-J02"]["audio_file"])
        for row in rows.values():
            self.assertTrue((self.root / row["audio_file"]).is_file())

    def fusion(self):
        import dance_reference_analysis as dra
        self.write_base(with_audio=False)
        write = lambda name, data: write_json(self.root / "task" / name, data)
        write("creative_context.json", {
            "user_requirements": [{"kind": "require_reference_fusion", "statement": "关灯后双人接舞"}],
            "sources": [{"source_id": "song", "kind": "audio"},
                        {"source_id": "v1", "kind": "video"}, {"source_id": "v2", "kind": "video"}],
            "computed": {"source_integrity": [{"source_id": "v1", "locked_snapshot": {"source_sha256": "a"*64}}]}})
        intent = {"schema": "director-intent/v1", "creative_mode": "fusion", "task_type": "dance",
                  "creative_goal": "relay", "style_brief": "natural light",
                  "reference_inputs": [
                      {"source_type": "video", "reference_id": "v1",
                       "authority_scope": ["timing"], "adopted_reason": "one dancer catches the other's downbeat",
                       "applicable_targets": ["SEG01-SH03"]},
                      {"source_type": "video", "reference_id": "v2", "adaptation_status": "rejected",
                       "rejected_reason": "incompatible axis"}]}
        write("art-direction.json", {"director_intent": intent})
        write("music-analysis.json", {"audio_source_id": "song", "analysis_status": "complete",
              "full_analysis": {"section_readings": [{"id": "B", "interpretation": "break before final beat",
                  "manifest_ranges": [{"segment_id": "SEG01", "local_start": 4, "local_end": 6}]}]}})
        ref = {"reference_id": "v1", "source": {"duration_seconds": 86, "sha256": "a"*64},
               "analysis_status": "director_reviewed", "analysis": {"visual_rhythm": [
                   {"start": 55, "end": 57, "observation": "switch on beat",
                    "transition": {"before": "lit", "trigger": "switch", "after": "silhouette"}}]}}
        dra.save_reference(self.root/"task/reference-analysis.json", ref)
        return intent, ref

    def test_fusion_job_writer_reviewer_and_clip_scope(self):
        import dance_reference_analysis as dra
        import knowledge_architecture as ka
        import review_coverage as rc
        from unittest.mock import patch
        intent, ref = self.fusion()
        plan = dra.direction(self.root)
        self.assertEqual([], plan["issues"])
        self.assertEqual(["SEG01-J02"], list(plan["by_job"]))
        writer = ka.dance_job_context(self.root, "dance", "SEG01-J02")["job"]["design"]
        review = rc.dance_local_design(self.root)["prompts/seg01-j02.md"]
        self.assertEqual(writer["reference_direction"], review["reference_direction"])
        row = writer["reference_direction"][0]
        self.assertEqual(row["observations"][0]["transition"]["trigger"], "switch")
        self.assertEqual(row["input"], "analysis_only")
        self.assertEqual(row["music"][0]["id"], "B")
        segments = gbc.derive_dance_segments(self.root, self.root/"task/storyboard.json")[0]["segments"]
        self.assertFalse(any(s.get("video_ref") for s in segments))
        project = {"scenes": segments}
        segments[1]["video_ref"] = "clip.mp4"
        self.assertTrue(dra.input_errors(self.root, project, plan))
        intent["reference_inputs"][0]["clips"] = [
            {"job_id": "SEG01-J02", "file": "clip.mp4", "start": 55, "end": 57}]
        write_json(self.root/"task/art-direction.json", {"director_intent": intent})
        segments = gbc.derive_dance_segments(self.root, self.root/"task/storyboard.json")[0]["segments"]
        self.assertEqual([None, "clip.mp4"], [s.get("video_ref") for s in segments])
        (self.root/"clip.mp4").touch()
        plan = dra.direction(self.root)
        with patch.object(dra, "probe_video", return_value={"duration_seconds": 2, "sha256": "b"*64}) as probe:
            self.assertFalse(dra.input_errors(self.root, {"scenes": segments}, plan))
            probe.return_value["duration_seconds"] = 12
            self.assertTrue(dra.input_errors(self.root, {"scenes": segments}, plan))

    def test_fusion_unresolved_evidence_stops_before_prompts(self):
        import dance_reference_analysis as dra
        import project_cli
        import check_deliverables as cd
        intent, ref = self.fusion()
        ref.update(analysis_status="deterministic_candidates_only", analysis={})
        ref["source"]["sha256"] = "b"*64
        dra.save_reference(self.root/"task/reference-analysis.json", ref)
        write_json(self.root/"project.manifest.json", {"mode": "dance", "delivery_scope": "prompts"})
        task = project_cli.advance_stage(self.root)["task"]
        self.assertIn("director_reviewed", str(task["creative_brief"]["unresolved"]))
        self.assertIn("指纹", str(dra.direction(self.root)["issues"]))
        self.assertIn("E_REFERENCE_DIRECTION", str(cd.evaluate(self.root, route="dance", stage="design")))
        with self.assertRaisesRegex(gbc.GenError, "E_REFERENCE_DIRECTION"):
            gbc.derive_dance_segments(self.root, self.root/"task/storyboard.json")
        intent["creative_mode"] = "original"
        write_json(self.root/"task/art-direction.json", {"director_intent": intent})
        self.assertIn("creative_mode=fusion", str(dra.direction(self.root)["issues"]))

    def test_prompt_contract_uses_job_local_shots_and_duration(self):
        self.write_base(with_audio=False)
        (self.root / "prompts/seg01-j01.md").write_text(
            "## H3 BODY\n[Shot 1] One.\n[Shot 2] At 00:02.000 Two.\n", encoding="utf-8")
        (self.root / "prompts/seg01-j02.md").write_text(
            "## H3 BODY\n[Shot 1] Three.\n", encoding="utf-8")
        from h3_rules import prompt_contract
        issues = prompt_contract.validate_design(self.root, "dance")
        self.assertEqual([i.code for i in issues if i.severity == "ERROR"], [])
        # A J01 prompt with three shots is rejected against its own two-shot Job.
        (self.root / "prompts/seg01-j01.md").write_text(
            "## H3 BODY\n[Shot 1] One.\n[Shot 2] At 00:01.000 Two.\n[Shot 3] At 00:03.000 Three.\n",
            encoding="utf-8")
        issues = prompt_contract.validate_design(self.root, "dance")
        self.assertIn("E_SHOT_COUNT", [i.code for i in issues])

    def test_expected_preview_items_use_job_local_shot_numbers(self):
        self.write_base(with_audio=False)
        import storyboard_preview as sp
        project = {"mode": "dance", "scenes": [
            {"id": "SEG01-J01", "seconds": 4, "prompt": "## H3 BODY\n[Shot 1] a\n[Shot 2] At 00:02.000 b"},
            {"id": "SEG01-J02", "seconds": 2, "prompt": "## H3 BODY\n[Shot 1] c"},
        ]}
        rows = sp.expected_items(project, root=self.root)
        self.assertEqual([(r["job"], r["shot"]) for r in rows],
                         [("SEG01-J01", 1), ("SEG01-J01", 2), ("SEG01-J02", 1)])

    def test_review_rows_and_plan_jobs_follow_jobs(self):
        self.write_base(with_audio=False)
        (self.root / "prompts/seg01-j01.md").write_text(
            "## H3 BODY\n[Shot 1] a\n[Shot 2] At 00:02.000 b\n", encoding="utf-8")
        (self.root / "prompts/seg01-j02.md").write_text(
            "## H3 BODY\n[Shot 1] c\n", encoding="utf-8")
        import entry_preparation
        import review_coverage as rc
        rows = rc.dance_review(self.root)["shots"]
        self.assertEqual([(r["job_id"], r["shot_id"], r["prompt"]) for r in rows], [
            ("SEG01-J01", "SEG01-SH01", "prompts/seg01-j01.md"),
            ("SEG01-J01", "SEG01-SH02", "prompts/seg01-j01.md"),
            ("SEG01-J02", "SEG01-SH03", "prompts/seg01-j02.md"),
        ])
        _path, _doc, plan_jobs = entry_preparation.plan_jobs(self.root, "dance")
        self.assertEqual([(jid, len(job["shots"])) for jid, job in plan_jobs],
                         [("SEG01-J01", 2), ("SEG01-J02", 1)])


class BuildAssemblyJobPromptTests(unittest.TestCase):
    def test_assemble_scenes_uses_each_rows_prompt_file(self):
        from test_action_previsualization import load_build_module
        build = load_build_module()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "prompts").mkdir()
            (root / "prompts/seg01-j01.md").write_text(
                "## H3 BODY\ndetailed_description:\n[Shot 1] a\n[Shot 2] At 00:02.000 b\n",
                encoding="utf-8")
            (root / "prompts/seg01-j02.md").write_text(
                "## H3 BODY\ndetailed_description:\n[Shot 1] c\n", encoding="utf-8")
            items = [
                {"id": "SEG01-J01", "seconds": 4, "shots": 2,
                 "prompt_file": "prompts/seg01-j01.md"},
                {"id": "SEG01-J02", "seconds": 2, "shots": 1,
                 "prompt_file": "prompts/seg01-j02.md"},
            ]
            cfg = {"skillpack_root": str(REPO), "mode": "dance",
                   "scenes": {"from": "list", "prompt_file": "prompts/seg{nn}.md"}}
            scenes = build.assemble_scenes(cfg, root, source_items=items)
            self.assertEqual([s["id"] for s in scenes], ["SEG01-J01", "SEG01-J02"])
            self.assertIn("[Shot 2]", scenes[0]["prompt"])
            self.assertNotIn("[Shot 2]", scenes[1]["prompt"])


class StoryboardSchemaJobsTests(unittest.TestCase):
    def test_schema_accepts_jobs(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema not installed")
        schema = json.loads((REPO / "dance-quality-system/schemas/storyboard.schema.json")
                            .read_text(encoding="utf-8"))
        from test_mv_contract_wiring import shot as schema_shot
        doc = {"schema": "storyboard/v1", "segments": [{
            "id": "SEG01", "seconds": 6,
            "shots": [schema_shot("SEG01-SH01", 0, 2), schema_shot("SEG01-SH02", 2, 4),
                      schema_shot("SEG01-SH03", 4, 6)],
            "jobs": JOBS,
        }]}
        jsonschema.Draft202012Validator(schema).validate(doc)


if __name__ == "__main__":
    unittest.main()
