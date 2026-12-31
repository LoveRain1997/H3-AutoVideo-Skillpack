# -*- coding: utf-8 -*-
"""P1: director design -> Job mapping, continuity, reuse validity, film reconciliation."""
from __future__ import annotations

import hashlib
import json
import subprocess
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import design_binding  # noqa: E402
import director_map  # noqa: E402


def write_json(path: Path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def shot(sid, start, end, **extra):
    row = {
        "id": sid, "start": start, "end": end,
        "motion_refs": ["M01"], "motion_detail": "走位",
        "visible_action_focus": "身体", "subject": "舞者", "size": "full",
        "visual_goal": "看清动作", "start_state": "站", "end_state": "转",
        "handoff_point": "下一镜接手", "transition_in": "TR-01",
        "transition_kind": "hard_cut",
        "transition_note": "硬切入下一镜", "camera": {"viewpoint": "中景"},
    }
    row.update(extra)
    return row


def board_doc(*, continued=False):
    s2 = shot("SEG01-SH02", 2, 4)
    s1 = shot("SEG01-SH01", 0, 2)
    if continued:
        s1["continues_as"] = s2["id"]
        s2["continued_from"] = s1["id"]
        s2["transition_in"] = None
        s2["transition_note"] = None
    return {
        "schema": "storyboard/v1",
        "segments": [{
            "id": "SEG01", "seconds": 4, "shots": [s1, s2],
            "jobs": [
                {"id": "SEG01-J01", "shots": [s1["id"]]},
                {"id": "SEG01-J02", "shots": [s2["id"]]},
            ],
        }],
    }


PROMPTS = {
    "prompts/seg01-j01.md": "detailed_description:\n[Shot 1] 舞者站立。\n",
    "prompts/seg01-j02.md": "detailed_description:\n[Shot 1] 舞者转身。\n",
}


def make_project(root: Path, *, continued=False, outputs=True, prompt_override=None):
    write_json(root / "task/storyboard.json", board_doc(continued=continued))
    (root / "prompts").mkdir(parents=True, exist_ok=True)
    for rel, text in PROMPTS.items():
        (root / rel).write_text(prompt_override.get(rel, text) if prompt_override else text,
                                encoding="utf-8")
    (root / "refs").mkdir(exist_ok=True)
    (root / "refs/a.png").write_bytes(b"ref-image")
    scenes = []
    state = {}
    for jid, local in (("SEG01-J01", 1), ("SEG01-J02", 1)):
        prompt = ("detailed_description:\n[Shot 1] 舞者站立。\n" if jid == "SEG01-J01"
                  else "detailed_description:\n[Shot 1] 舞者转身。\n")
        scene = {"id": jid, "seconds": 2, "prompt": prompt,
                 "file": f"segments/{jid}.mp4", "ref_files": ["refs/a.png"]}
        scenes.append(scene)
    project = {"mode": "dance", "scenes": scenes}
    write_json(root / "project.json", project)
    for scene in scenes:
        jid = scene["id"]
        out = root / scene["file"]
        out.parent.mkdir(parents=True, exist_ok=True)
        if outputs:
            out.write_bytes(f"video-{jid}".encode("utf-8"))
            digest, _ = design_binding.job_design_digest(root, project, jid, route="dance")
            state["scene:" + jid] = {
                "status": "completed", "file": str(out),
                "output_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
                "design_digest": digest,
            }
    write_json(root / ".run_state.json", state)
    return root


class DirectorMapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "project"
        self.root.mkdir()

    def test_map_links_every_shot_to_job_prompt_and_output(self):
        make_project(self.root)
        doc = director_map.build_director_map(self.root)
        self.assertEqual(doc["schema"], "director-map/v1")
        self.assertEqual([r["shot_id"] for r in doc["shots"]],
                         ["SEG01-SH01", "SEG01-SH02"])
        self.assertEqual([(r["job_id"], r["local_shot"], r["global_start"]) for r in doc["shots"]],
                         [("SEG01-J01", 1, 0.0), ("SEG01-J02", 1, 2.0)])
        self.assertTrue(all(r["prompt_anchor"] for r in doc["shots"]))
        self.assertTrue(all(r["generation_output"]["output_ok"] for r in doc["shots"]))
        self.assertEqual(doc["summary"]["shots_with_prompt_anchor"], 2)
        self.assertEqual(doc["summary"]["jobs_with_valid_output"], 2)
        self.assertEqual(doc["summary"]["shots_with_output_binding"], 2)
        self.assertEqual(doc["summary"]["shots_with_visual_evidence"], 0)
        self.assertEqual(doc["summary"]["shots_verified"], 0)
        self.assertEqual(doc["summary"]["continuity_boundaries"], 1)
        codes = {i["code"] for i in doc["issues"]}
        # No explicit lineart_keyframes/keyframe requests/action previsualization:
        # plain text-directed shots neither require images nor report missing previews.
        self.assertNotIn("E_MAP_PREVIEW_MISSING", codes)
        self.assertNotIn("E_MAP_VISUAL_MISSING", codes)
        self.assertNotIn("E_CONTINUITY_LINK", codes)

    def test_task_reconcile_cli_writes_map(self):
        make_project(self.root)
        proc = subprocess.run(
            [sys.executable, str(REPO / "scripts/h3av.py"), "task", "reconcile",
             str(self.root), "--write", "--json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertIn(proc.returncode, (0, 1))
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["schema"], "director-map/v1")
        self.assertTrue((self.root / "task/director-map.json").is_file())

    def test_prompt_anchor_coverage_is_checked(self):
        make_project(self.root, prompt_override={
            "prompts/seg01-j01.md": "detailed_description:\n[Shot 1] a\n[Shot 2] b\n",
            "prompts/seg01-j02.md": "detailed_description:\n[Shot 1] c\n",
        })
        doc = director_map.build_director_map(self.root)
        codes = [i["code"] for i in doc["issues"]]
        self.assertIn("E_MAP_PROMPT_COVERAGE", codes)
        self.assertIn("extra_anchors", doc["jobs"][0]["prompt"])

    def test_continuity_continuation_link_is_mutual_and_cross_job(self):
        make_project(self.root, continued=True)
        doc = director_map.build_director_map(self.root)
        codes = {i["code"] for i in doc["issues"]}
        self.assertNotIn("E_CONTINUITY_LINK", codes)
        self.assertNotIn("E_CONTINUITY_TRANSITION", codes)
        self.assertTrue(doc["continuity"]["boundaries"][0]["continued"])
        film = director_map.reconcile_film(self.root, {"duration_s": 4.0}, [])
        self.assertEqual(film["planned_cut_count"], 0)

    def test_broken_continuation_and_missing_transition_are_reported(self):
        make_project(self.root, continued=True)
        doc = json.loads((self.root / "task/storyboard.json").read_text(encoding="utf-8"))
        shot2 = doc["segments"][0]["shots"][1]
        shot2["continued_from"] = None
        shot2["transition_in"] = None
        write_json(self.root / "task/storyboard.json", doc)
        mapped = director_map.build_director_map(self.root)
        codes = {i["code"] for i in mapped["issues"]}
        self.assertIn("E_CONTINUITY_LINK", codes)
        self.assertIn("E_CONTINUITY_TRANSITION", codes)


class ReuseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = make_project(Path(self.tmp.name) / "source")
        self.current = make_project(Path(self.tmp.name) / "current")

    def declare_reuse(self, source=None):
        write_json(self.current / "task/segment-reuse.json", {
            "schema": "segment-reuse/v1",
            "reused": [{"job_id": "SEG01-J01", "source_project": str(source or self.source),
                        "source_job": "SEG01-J01"}],
        })

    def test_valid_reuse_not_materialized_then_materialized(self):
        self.declare_reuse()
        # Current project initially has its own output; remove it to model a pending copy.
        (self.current / "segments/SEG01-J01.mp4").unlink()
        doc = director_map.build_director_map(self.current)
        row = doc["reuse"]["declared"][0]
        self.assertEqual(row["status"], "VALID_NOT_MATERIALIZED")
        (self.current / "segments/SEG01-J01.mp4").write_bytes(
            (self.source / "segments/SEG01-J01.mp4").read_bytes())
        doc = director_map.build_director_map(self.current)
        self.assertEqual(doc["reuse"]["declared"][0]["status"], "VALID_MATERIALIZED")

    def test_design_change_invalidates_old_segment(self):
        self.declare_reuse()
        doc = json.loads((self.current / "project.json").read_text(encoding="utf-8"))
        doc["scenes"][0]["prompt"] = "detailed_description:\n[Shot 1] 改过的表演。\n"
        write_json(self.current / "project.json", doc)
        mapped = director_map.build_director_map(self.current)
        row = mapped["reuse"]["declared"][0]
        self.assertEqual(row["status"], "INVALID")
        self.assertIn("E_REUSE_DESIGN_CHANGED", {i["code"] for i in row["issues"]})

    def test_corrupt_source_output_is_invalid(self):
        self.declare_reuse()
        (self.source / "segments/SEG01-J01.mp4").write_bytes(b"corrupted")
        mapped = director_map.build_director_map(self.current)
        row = mapped["reuse"]["declared"][0]
        self.assertIn("E_REUSE_SOURCE_CORRUPT", {i["code"] for i in row["issues"]})

    def test_current_output_different_from_source_is_mismatch(self):
        self.declare_reuse()
        (self.current / "segments/SEG01-J01.mp4").write_bytes(b"different-output")
        mapped = director_map.build_director_map(self.current)
        row = mapped["reuse"]["declared"][0]
        self.assertIn("E_REUSE_OUTPUT_MISMATCH", {i["code"] for i in row["issues"]})


class FilmReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_project(Path(self.tmp.name) / "project")

    def test_cut_candidates_match_without_issuing_a_verdict(self):
        doc = director_map.reconcile_film(
            self.root, {"duration_s": 4.0}, [{"t": 2.05}, {"t": 3.5}], tolerance=0.3)
        self.assertEqual(doc["status"], "EVIDENCE_ONLY")
        self.assertEqual(doc["planned_cut_count"], 1)
        self.assertEqual(doc["matched_count"], 1)
        self.assertEqual(doc["cuts"][0]["after"], "SEG01-SH02")
        self.assertAlmostEqual(doc["cuts"][0]["delta_s"], 0.05)
        self.assertEqual([u["t"] for u in doc["unplanned_candidates"]], [3.5])
        self.assertTrue(doc["duration_within_tolerance"])
        self.assertNotIn("PASS", json.dumps(doc, ensure_ascii=False).upper())

    def test_split_single_take_appears_in_playback_without_a_false_cut(self):
        from unittest.mock import patch
        shots = [{"job_id": job, "shot_id": "one", "shot_order": i, "transition_kind": "hard_cut",
                  "global_start": 2*i, "global_end": 2*i+2} for i, job in enumerate(("A", "B"))]
        with patch.object(director_map, "build_director_map", return_value={"shots": shots, "route": "dance"}):
            result = director_map.reconcile_film(self.root, {"duration_s": 4.0}, [])
        self.assertEqual(result["planned_cut_count"], 0)
        self.assertEqual(result["job_playback"], [{"from_job": "A", "to_job": "B", "planned_t": 2,
                                                  "transition_kind": "continuous_handoff"}])

    def test_missing_candidates_and_duration_delta_are_reported_as_evidence(self):
        doc = director_map.reconcile_film(self.root, {"duration_s": 3.0}, [], tolerance=0.3)
        self.assertEqual(doc["matched_count"], 0)
        self.assertEqual(len(doc["missing_candidates"]), 1)
        self.assertEqual(doc["duration_delta_s"], -1.0)
        self.assertFalse(doc["duration_within_tolerance"])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_dance_seam_plays_retained_tail_then_real_next_head(self):
        import film_review
        cfg = json.loads((self.root / "project.json").read_text(encoding="utf8"))
        state = {}
        cfg["postprocess"] = {"trim_to_target": True, "segments": {}}
        for scene, color in zip(cfg["scenes"], ("red", "blue")):
            jid = scene["id"]
            cfg["postprocess"]["segments"][jid] = {
                "generation_frames": 56, "generation_fps": 24, "trim_frames": 48}
            path = self.root / scene["file"]
            subprocess.run([film_review.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
                            f"color={color}:s=64x64:r=24", "-frames:v", "56", str(path)], check=True)
        write_json(self.root / "project.json", cfg)
        for scene in cfg["scenes"]:
            jid = scene["id"]
            path = self.root / scene["file"]
            digest, _ = design_binding.job_design_digest(self.root, cfg, jid, route="dance")
            state["scene:" + jid] = {"status": "completed", "file": str(path), "design_digest": digest,
                                     "output_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        write_json(self.root / ".run_state.json", state)
        doc = film_review.dance_seam_previews(self.root, "all")
        self.assertEqual(doc["unavailable"], {})
        self.assertEqual(doc["visual_verification"], "not_run")
        pair = doc["results"]["SEG01-J02"]
        self.assertEqual([s["frames"] for s in pair["sources"]], [[24, 48], [0, 24]])
        self.assertEqual(film_review.probe(Path(pair["file"]))["video"]["frames"], 48)
        self.assertFalse((self.root / "output/merged.mp4").exists())
        path.write_bytes(b"stale")
        stale = film_review.dance_seam_previews(self.root, "SEG01-J02")
        self.assertIn("SEG01-J02", stale["unavailable"])
        self.assertFalse(stale["results"])

    def test_film_review_checklist_exposes_reconciliation(self):
        import film_review
        lines = film_review.dance_checklist({
            "status": "EVIDENCE_ONLY", "planned_duration_s": 4.0, "actual_duration_s": 4.0,
            "duration_delta_s": 0.0, "planned_cut_count": 1, "detected_cut_count": 0,
            "matched_count": 0, "missing_candidates": [{"after": "SEG01-SH02", "t": 2.0}],
            "unplanned_candidates": [], "note": "仅作证据",
        })
        text = "\n".join(lines)
        self.assertIn("SEG01-SH02", text)
        self.assertIn("不是通过结论", text)


if __name__ == "__main__":
    unittest.main()