# -*- coding: utf-8 -*-
"""Audit counterexamples for P1 director-map implementation."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import design_binding  # noqa: E402
import director_map  # noqa: E402


def write_json(path: Path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def shot(sid, start, end):
    return {
        "id": sid, "start": start, "end": end,
        "motion_refs": ["M01"], "motion_detail": "走位",
        "visible_action_focus": "身体", "subject": "舞者", "size": "full",
        "visual_goal": "看清动作", "start_state": "站", "end_state": "转",
        "handoff_point": "下一镜接手", "transition_in": "TR-01",
        "transition_kind": "hard_cut", "transition_note": "硬切入下一镜",
        "camera": {"viewpoint": "中景"},
    }


def make_two_job_project(root: Path):
    s1 = shot("SEG01-SH01", 0, 2)
    s2 = shot("SEG01-SH02", 2, 4)
    write_json(root / "task/storyboard.json", {"segments": [{
        "id": "SEG01", "seconds": 4, "shots": [s1, s2],
        "jobs": [{"id": "SEG01-J01", "shots": [s1["id"]]},
                 {"id": "SEG01-J02", "shots": [s2["id"]]}]}]})
    (root / "prompts").mkdir(parents=True, exist_ok=True)
    scenes, state = [], {}
    for jid, text in (("SEG01-J01", "detailed_description:\n[Shot 1] 舞者站立。\n"),
                      ("SEG01-J02", "detailed_description:\n[Shot 1] 舞者转身。\n")):
        rel = f"prompts/{jid.lower().replace('-', '-j')}.md"
        # Resolve the canonical prompt path used by dance_jobs.
        rel = "prompts/seg01-j01.md" if jid == "SEG01-J01" else "prompts/seg01-j02.md"
        (root / rel).write_text(text, encoding="utf-8")
        scenes.append({"id": jid, "seconds": 2, "prompt": text,
                       "file": f"segments/{jid}.mp4", "ref_files": []})
    project = {"mode": "dance", "scenes": scenes}
    write_json(root / "project.json", project)
    for scene in scenes:
        out = root / scene["file"]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(f"video-{scene['id']}".encode())
        digest, _ = design_binding.job_design_digest(root, project, scene["id"], route="dance")
        state["scene:" + scene["id"]] = {
            "status": "completed", "file": str(out),
            "output_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
            "design_digest": digest}
    write_json(root / ".run_state.json", state)
    return project


class AuditCounterexampleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "project"
        self.root.mkdir()

    def make_single_job_project(self, shot_count=8):
        shots = [shot(f"SEG01-SH{i:02d}", i - 1, i) for i in range(1, shot_count + 1)]
        board = {"segments": [{
            "id": "SEG01", "seconds": float(shot_count), "shots": shots,
            "jobs": [{"id": "SEG01-J01", "shots": [s["id"] for s in shots]}]}]}
        prompt = "detailed_description:\n" + "".join(
            f"[Shot {i}] 舞者动作{i}。\n" for i in range(1, shot_count + 1))
        (self.root / "prompts").mkdir(parents=True, exist_ok=True)
        (self.root / "prompts/seg01-j01.md").write_text(prompt, encoding="utf-8")
        write_json(self.root / "task/storyboard.json", board)
        out = self.root / "segments/SEG01-J01.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"one-continuous-video")
        project = {"mode": "dance", "scenes": [{
            "id": "SEG01-J01", "seconds": float(shot_count), "prompt": prompt,
            "file": "segments/SEG01-J01.mp4", "ref_files": []}]}
        write_json(self.root / "project.json", project)
        digest, _ = design_binding.job_design_digest(self.root, project, "SEG01-J01", route="dance")
        write_json(self.root / ".run_state.json", {"scene:SEG01-J01": {
            "status": "completed", "file": str(out),
            "output_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
            "design_digest": digest}})
        return project

    def test_one_job_output_is_not_counted_as_eight_shot_outputs(self):
        self.make_single_job_project(8)
        doc = director_map.build_director_map(self.root)
        self.assertEqual(doc["summary"]["jobs_with_valid_output"], 1)
        self.assertEqual(doc["summary"]["shots_with_output_binding"], 8)
        self.assertEqual(doc["summary"]["shots_verified"], 0)
        self.assertEqual(doc["summary"]["shots_with_visual_evidence"], 0)
        for row in doc["shots"]:
            self.assertFalse(row["generation_output"]["counts_as_shot_output"])
            self.assertFalse(row["shot_output_verified"])



    def test_reuse_cannot_launder_old_video_after_both_projects_edit_design(self):
        source = Path(self.tmp.name) / "source_b"
        current = Path(self.tmp.name) / "current_b"
        source.mkdir(); current.mkdir()
        make_two_job_project(source)
        make_two_job_project(current)
        write_json(current / "task/segment-reuse.json", {
            "schema": "segment-reuse/v1",
            "reused": [{"job_id": "SEG01-J01", "source_project": str(source),
                        "source_job": "SEG01-J01"}]})
        for root in (source, current):
            doc = json.loads((root / "project.json").read_text(encoding="utf-8"))
            doc["scenes"][0]["prompt"] = "detailed_description:\n[Shot 1] 后来改成 B 设计。\n"
            write_json(root / "project.json", doc)
        (current / "segments/SEG01-J01.mp4").unlink()
        mapped = director_map.build_director_map(current)
        row = mapped["reuse"]["declared"][0]
        self.assertIn("E_REUSE_SOURCE_DESIGN_CHANGED", {i["code"] for i in row["issues"]})
        self.assertEqual(row["design_digest_current"], row["design_digest_source"])
        self.assertNotEqual(row["source_generation_design_digest"], row["design_digest_current"])

    def test_duplicate_reuse_declaration_is_rejected(self):
        source = Path(self.tmp.name) / "source_d"; source.mkdir()
        current = Path(self.tmp.name) / "current_d"; current.mkdir()
        make_two_job_project(source); make_two_job_project(current)
        write_json(current / "task/segment-reuse.json", {
            "schema": "segment-reuse/v1",
            "reused": [
                {"job_id": "SEG01-J01", "source_project": str(source), "source_job": "SEG01-J01"},
                {"job_id": "SEG01-J01", "source_project": str(source), "source_job": "SEG01-J01"}]})
        mapped = director_map.build_director_map(current)
        self.assertEqual(mapped["reuse"]["declared"][0]["status"], "INVALID")
        self.assertIn("E_REUSE_DUPLICATE_JOB", {i["code"] for i in mapped["issues"]})

    def test_design_digest_errors_are_propagated_with_structured_fields(self):
        make_two_job_project(self.root)
        doc = json.loads((self.root / "project.json").read_text(encoding="utf-8"))
        doc["scenes"][0]["audio_file"] = "missing/audio.mp3"
        write_json(self.root / "project.json", doc)
        mapped = director_map.build_director_map(self.root)
        issues = [i for i in mapped["issues"] if i["code"] == "E_MAP_DESIGN_DIGEST"]
        self.assertTrue(issues)
        self.assertEqual(issues[0]["job_id"], "SEG01-J01")
        self.assertEqual(issues[0]["path"], "missing/audio.mp3")
        self.assertIsNone(mapped["jobs"][0]["design_digest"])



    def test_only_declared_hard_cut_is_planned_cut(self):
        self.make_single_job_project(5)
        doc = json.loads((self.root / "task/storyboard.json").read_text(encoding="utf-8"))
        seg_shots = doc["segments"][0]["shots"]
        seg_shots[1]["transition_kind"] = "soft_dissolve"
        seg_shots[2]["transition_kind"] = "occlusion_transition"
        seg_shots[3]["transition_kind"] = "continuous_camera"
        seg_shots[4]["transition_kind"] = None
        write_json(self.root / "task/storyboard.json", doc)
        film = director_map.reconcile_film(
            self.root, {"duration_s": 5.0}, [{"t": 1.02}, {"t": 3.01}], tolerance=0.2)
        self.assertEqual(film["planned_hard_cut_count"], 0)
        self.assertEqual(film["planned_soft_transition_count"], 3)
        self.assertEqual(film["unclassified_boundary_count"], 1)
        self.assertEqual(film["matched_count"], 0)
        self.assertEqual(len(film["unplanned_candidates"]), 2)
        seg_shots[4]["transition_kind"] = "hard_cut"
        write_json(self.root / "task/storyboard.json", doc)
        film = director_map.reconcile_film(
            self.root, {"duration_s": 5.0}, [{"t": 4.03}], tolerance=0.2)
        self.assertEqual(film["planned_hard_cut_count"], 1)
        self.assertEqual(film["matched_count"], 1)
        self.assertEqual(film["cuts"][0]["after"], "SEG01-SH05")

    def test_stage_probe_writes_map_without_manual_reconcile(self):
        make_two_job_project(self.root)
        probe = director_map.stage_probe(self.root, "dance", "prompts", write=True)
        self.assertEqual(probe["stage"], "prompts")
        self.assertTrue((self.root / "task/director-map.json").is_file())
        self.assertIn("summary", probe)
        self.assertEqual(probe["route"], "dance")

    def test_drama_route_uses_unified_director_map(self):
        plan = json.loads((REPO / "tests/fixtures/drama-plan.legacy.json").read_text(encoding="utf-8"))
        write_json(self.root / "task/drama/drama-plan.json", plan)
        doc = director_map.build_director_map(self.root, route="drama")
        self.assertEqual(doc["schema"], "director-map/v1")
        self.assertEqual(doc["route"], "drama")
        self.assertEqual(doc["summary"]["jobs"], 3)
        self.assertEqual(doc["summary"]["shots"], 2)
        shot2 = next(r for r in doc["shots"] if r["shot_id"] == "SC01-SH02")
        self.assertEqual([b["job_id"] for b in shot2["job_bindings"]], ["S02", "S03"])
        self.assertTrue(all(j["design_digest"] for j in doc["jobs"]))
        probe = director_map.stage_probe(self.root, "drama", "design", write=True)
        self.assertEqual(probe["route"], "drama")
        self.assertTrue((self.root / "task/director-map.json").is_file())



if __name__ == "__main__":
    unittest.main()