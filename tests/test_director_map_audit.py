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
import storyboard_preview as sp  # noqa: E402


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
        self.assertEqual(doc["summary"]["shots_with_approved_storyboard"], 0)
        for row in doc["shots"]:
            self.assertFalse(row["generation_output"]["counts_as_shot_output"])
            self.assertFalse(row["shot_output_verified"])

    def test_missing_content_fingerprint_is_unverified_not_current(self):
        image = self.root / "still.png"
        image.write_bytes(b"fake-image")
        row = {"image": "still.png", "sha256": hashlib.sha256(image.read_bytes()).hexdigest()}
        state = director_map._shot_visual_state(self.root, {"mode": "dance"}, {}, row, 1, "entry")
        self.assertEqual(state["state"], "UNVERIFIED")
        self.assertFalse(state["current"])
        self.assertFalse(state["fingerprint_ok"])

    def test_visual_completeness_uses_authoritative_approval_and_all_required_rows(self):
        image = self.root / "still.png"
        image.write_bytes(b"fake-image")
        image_sha = hashlib.sha256(image.read_bytes()).hexdigest()
        job = {"id": "SEG01-J01", "shots": [{"id": "SEG01-SH01"}]}
        scene = {"id": "SEG01-J01", "prompt": "x"}
        expected = [
            {"job": "SEG01-J01", "shot": 1, "moment": None, "key": "SEG01-J01-shot01"},
            {"job": "SEG01-J01", "shot": 1, "moment": "action:a1", "key": "SEG01-J01-shot01-action-a1"},
        ]
        rows = {it["key"]: {"key": it["key"], "image": "still.png", "sha256": image_sha,
                            "content_fingerprint": "sha256:ok"} for it in expected}
        snapshot = {"present": True, "approved": True, "authoritative": True,
                    "manifest_issues": [], "expected_by_job": {"SEG01-J01": expected},
                    "rows_by_key": rows}
        with mock.patch.object(sp, "content_fingerprint", return_value="sha256:ok"):
            full = director_map._preview_report(self.root, {"mode": "dance"}, snapshot, job, scene)
            self.assertTrue(full["complete"])
            partial_rows = dict(rows)
            partial_rows.pop(expected[1]["key"])
            partial = director_map._preview_report(
                self.root, {"mode": "dance"},
                dict(snapshot, rows_by_key=partial_rows), job, scene)
            self.assertFalse(partial["complete"])
            self.assertIn(expected[1]["key"], partial["missing_keys"])
            unapproved = director_map._preview_report(
                self.root, {"mode": "dance"},
                dict(snapshot, approved=False, authoritative=False,
                     manifest_issues=[{"code": "E_STORYBOARD_PREVIEW_NOT_REGISTERED",
                                       "reason": "not registered"}]),
                job, scene)
            self.assertFalse(unapproved["complete"])
            self.assertTrue(all(r["state"] == "CURRENT" for r in unapproved["still_rows"]))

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

    def test_visual_issue_carries_structured_job_shot_key(self):
        make_two_job_project(self.root)
        mapped = director_map.build_director_map(self.root)
        # Text-only direction: no image obligation and no missing-visual issue.
        self.assertFalse([i for i in mapped["issues"] if i["code"] == "E_MAP_VISUAL_MISSING"])
        board_path = self.root / "task/storyboard.json"
        board = json.loads(board_path.read_text(encoding="utf-8"))
        board["lineart_keyframes"] = [{
            "id": "WB01", "shot_id": "SEG01-SH01",
            "purpose": "blocking study",
            "why_text_insufficient": "stage blocking and depth relation need a storyboard diagram",
            "subject": "neutral dancer proxy", "scene": "stage",
            "panels": [{
                "shot_id": "SEG01-SH01", "time_start": 0.0, "time_end": 1.0,
                "shot_size": "medium shot", "camera_position": "physical camera at stage left",
                "camera_movement": {"type": "pan", "direction": "left to right",
                                    "path": "red line across stage", "end_framing": "medium framing"},
                "characters": [{"label": "A", "position": "stage left", "orientation": "facing right",
                                "action": "steps out"}],
                "blocking": "A crosses stage left toward mark", "action": "step out",
                "continuity": "opening state",
            }, {
                "shot_id": "SEG01-SH01", "time_start": 1.0, "time_end": 2.0,
                "shot_size": "medium shot", "camera_position": "physical camera at stage center",
                "camera_movement": {"type": "static", "direction": "fixed", "path": "locked position",
                                    "end_framing": "medium framing"},
                "characters": [{"label": "A", "position": "stage center", "orientation": "facing front",
                                "action": "holds mark"}],
                "blocking": "A holds center mark", "action": "hold",
                "continuity": "continues panel 1 path",
            }]}]
        write_json(board_path, board)
        mapped = director_map.build_director_map(self.root)
        visual = [i for i in mapped["issues"] if i["code"] == "E_MAP_VISUAL_MISSING"]
        self.assertTrue(visual)
        self.assertTrue(all({"job_id", "shot_id", "key"} <= set(i) for i in visual))

    def test_preview_validation_and_expected_items_run_once_for_many_jobs(self):
        count = 40
        shots = [shot(f"SEG01-SH{i:02d}", i - 1, i) for i in range(1, count + 1)]
        jobs = [{"id": f"SEG01-J{i:02d}", "shots": [shots[i - 1]["id"]]}
                for i in range(1, count + 1)]
        board = {"segments": [{"id": "SEG01", "seconds": float(count), "shots": shots,
                               "jobs": jobs}]}
        write_json(self.root / "task/storyboard.json", board)
        (self.root / "prompts").mkdir()
        scenes = []
        for i in range(1, count + 1):
            prompt = f"detailed_description:\n[Shot 1] 动作{i}。\n"
            (self.root / f"prompts/seg01-j{i:02d}.md").write_text(prompt, encoding="utf-8")
            scenes.append({"id": f"SEG01-J{i:02d}", "seconds": 1, "prompt": prompt,
                           "file": f"segments/SEG01-J{i:02d}.mp4", "ref_files": []})
        write_json(self.root / "project.json", {"mode": "dance", "scenes": scenes})
        write_json(self.root / "task/storyboard-preview.json", {"shots": []})
        calls = {"validate": 0, "expected": 0}
        real_expected = sp.expected_items
        def counted_validate(*a, **kw):
            calls["validate"] += 1
            return []
        def counted_expected(*a, **kw):
            calls["expected"] += 1
            return real_expected(*a, **kw)
        with mock.patch.object(sp, "validate_manifest", side_effect=counted_validate), \
                mock.patch.object(sp, "expected_items", side_effect=counted_expected):
            doc = director_map.build_director_map(self.root)
        self.assertEqual(doc["summary"]["jobs"], count)
        self.assertEqual(calls["validate"], 1)
        self.assertEqual(calls["expected"], 1)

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
        plan = json.loads((REPO / "examples/drama/drama-plan.example.json").read_text(encoding="utf-8"))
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

    def test_drama_project_prompt_preview_and_handoff_are_verified(self):
        from test_storyboard_preview import write_png, sha
        plan = json.loads((REPO / "examples/drama/drama-plan.example.json").read_text(encoding="utf-8"))
        write_json(self.root / "task/drama/drama-plan.json", plan)
        write_png(self.root / "assets/hero.png", 64, 64, (30, 20, 10))
        write_json(self.root / "task/reference-map.json", {})
        project = {
            "mode": "drama",
            "output": {"aspect_ratio": "9:16 (Portrait Widescreen)"},
            "reference_resolution": {"file": "reference-resolution.json"},
            "scenes": [
                {"id": jid, "ref_files": ["assets/hero.png"],
                 "prompt": f"detailed_description:\n[Shot 1] Test shot in {jid}.\n",
                 "seconds": sec}
                for jid, sec in (("S01", 12), ("S02", 6), ("S03", 6))],
        }
        write_json(self.root / "project.json", project)
        write_json(self.root / "reference-resolution.json", {
            "segments": {s["id"]: {"references": [
                {"file": "assets/hero.png", "role": "identity_costume"}]}
                for s in project["scenes"]}})
        draft = self.root / "previews/storyboard/draft01"
        renders = self.root / "previews/storyboard/render01"
        out = self.root / "previews/storyboard/pack01"
        rows = sp.prepare(self.root, project, draft, None, "all", "hero")
        for index, (name, packet) in enumerate(rows):
            stem = name.replace(".json", "")
            child = renders / stem
            child.mkdir(parents=True, exist_ok=True)
            (child / "source.json").write_text(json.dumps(packet, ensure_ascii=False),
                                               encoding="utf-8")
            image = child / "still.png"
            write_png(image, 256, 256, (40 + index, 80, 120))
            (child / "preview-run.json").write_text(json.dumps({
                "purpose": "preview_only", "seed": 336, "aspect_ratio": "9:16",
                "workflow_sha256": "0" * 64, "image_prompt_sha256": "0" * 64,
                "runtime_preview_substitutions": [],
                "images": [{"file": "still.png", "sha256": sha(image)}],
            }), encoding="utf-8")
        pack_path = sp.pack(self.root, project, draft, renders, out)
        sp.approve(self.root, pack_path, "user", "checked drama stills")
        doc = director_map.build_director_map(self.root, route="drama")
        self.assertEqual(doc["summary"]["issues"], 0)
        self.assertEqual(doc["summary"]["shots_with_approved_storyboard"], 2)
        self.assertEqual(doc["summary"]["shots_with_current_storyboard_stills"], 2)
        self.assertTrue(all(j["visual_storyboard"]["complete"] for j in doc["jobs"]))
        self.assertTrue(all(h["fields_match"] for h in doc["continuity"]["job_handoffs"]))
        # Editing the project prompt makes the approved still STALE, not silently current.
        project["scenes"][0]["prompt"] = "detailed_description:\n[Shot 1] Changed. \n"
        write_json(self.root / "project.json", project)
        stale = director_map.build_director_map(self.root, route="drama")
        self.assertIn("E_MAP_VISUAL_STALE", [i["code"] for i in stale["issues"]])
        # A mismatched structured handoff becomes a diagnostic issue.
        plan["scenes"][0]["jobs"][0]["handoff_out"]["prompt_anchor"] = "nonsequitur"
        line = plan["scenes"][0]["jobs"][0]["handoff_out"]["prompt_anchor"]
        self.assertEqual(line, "nonsequitur")
        write_json(self.root / "task/drama/drama-plan.json", plan)
        broken = director_map.build_director_map(self.root, route="drama")
        self.assertIn("E_CONTINUITY_JOB_HANDOFF", [i["code"] for i in broken["issues"]])


if __name__ == "__main__":
    unittest.main()