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
    def test_k41_source_phases_are_not_equal_musical_beats(self):
        import reading_receipt
        entry = reading_receipt.motion_timing(reading_receipt.motion_library_index(), "K41")
        with tempfile.TemporaryDirectory() as td:
            task = Path(td) / "task"
            self.assertEqual(dance_jobs.search_tempo(td), (None, None))
            self.assertNotIn("beat_projection_s", dance_jobs.timing_view(entry))
            write_json(task / "dance-composition.json", {"work": {"bpm": 80}})
            self.assertEqual(dance_jobs.search_tempo(td)[0], 80)
            write_json(task / "music-analysis.json", {"full_analysis": {"tempo": {"bpm": 100}}})
            tempo, source = dance_jobs.search_tempo(td)
            self.assertEqual(source, "music-analysis.json")
            timing = dance_jobs.timing_view(entry, tempo)
            self.assertEqual(timing["source_seconds"], 2.6)
            self.assertEqual([t for _, t in timing["phase_durations_s"]], [0.8, 1, 0.8])
            self.assertEqual(timing["beat_projection_s"], [1.8, 1.8])

    def test_only_explicit_phase_codes_supply_durations(self):
        entry = dance_jobs.chain_timing("4-8拍", "来源:片段 01:04-06.5s\n"
            "分解:拍1 0-0.375s 进场，0.1-0.2s 焦点转移；拍2 侧身；拍3-4 技术峰值=1.2-2.0s 回望")
        self.assertEqual(entry["source_seconds"], 2.5)
        self.assertEqual(entry["phase_durations_s"], [["拍1", 0.375], ["拍3-4", 0.8]])
        self.assertEqual(dance_jobs.timing_view(entry, 120)["beat_projection_s"], [2, 4])

    def test_adjacent_job_carries_motion_camera_and_only_facing_prompt_body(self):
        import knowledge_architecture as ka
        import review_coverage
        doc = board(JOBS)
        edge = doc["segments"][0]["shots"][1]
        edge.update(camera={"path": "track right"}, motion_detail="transfer",
                    dancer_space={"path": "right diagonal"},
                    end_state="low", handoff_point="still travelling")
        doc["segments"].append({"id": "SEG02", "seconds": 2, "shots": [
            shot("SEG02-SH01", 0, 2, camera={"trajectory": "tilt up"})]})
        comp = {"segments": [{"id": "SEG01", "motions": [
            {"id": "M01", "range": [2, 5], "description": "heel lifts"}]}]}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_json(root / "task/storyboard.json", doc)
            write_json(root / "task/dance-composition.json", comp)
            jobs = dance_jobs.jobs_for_storyboard(doc)
            (root / "prompts").mkdir()
            (root / jobs[0]["prompt_file"]).write_text(
                "## H3 BODY\nsummary: [Shot 9] bogus\ndetailed_description:\n[Shot 1] start\n"
                "[Shot 2] At 00:02.000 travelling\ntrailing sleeve\noverall_soundscape: excluded", encoding="utf8")
            writer = ka.writing_context(root, "dance", job_id=jobs[1]["id"])["job"]
            neighbors = writer["neighbors"]
            prev = neighbors["previous"]
            # Neighbour edges carry execution facts and reading pointers only;
            # artistic direction lives in task/director-manuscript.md.
            self.assertEqual(prev["design_source"], "task/director-manuscript.md")
            self.assertEqual(prev["shot_id"], "SEG01-SH02")
            for art_key in ("camera", "dancer_space", "motion_detail", "handoff_point",
                            "start_state", "end_state"):
                self.assertNotIn(art_key, prev)
            self.assertEqual(review_coverage._artistic_text({"asset": {"path": "secret"}}), {"asset": {}})
            motion, = prev["motions_at_cut"]
            self.assertTrue(motion["continues_out"])
            self.assertEqual(motion["description"], "heel lifts")
            self.assertEqual(motion["elapsed_motion_s"], [0, 2])
            self.assertNotIn("draft_excerpt", prev)
            self.assertNotIn("draft_excerpt", neighbors["next"])
            refs = ka.writing_context(root, "dance", job_id=jobs[1]["id"])["context_refs"]
            self.assertEqual([r["job_id"] for r in refs["previous"]], [jobs[0]["id"]])
            self.assertEqual(refs["previous"][0]["prompt_path"], jobs[0]["prompt_file"])
            self.assertTrue(refs["previous"][0]["prompt_exists"])
            self.assertEqual(refs["next"][0]["job_id"], jobs[2]["id"])
            self.assertFalse(refs["next"][0]["prompt_exists"])
            self.assertEqual(neighbors["next"]["shot_id"], "SEG02-SH01")
            self.assertNotIn("camera", neighbors["next"])
            shared = review_coverage._shared_design(
                root, "dance", [j["prompt_file"] for j in jobs], [writer["prompt_file"]], {},
                required=[writer["prompt_file"]])
            self.assertEqual(shared["neighbors"][writer["prompt_file"]], neighbors)
            (root / jobs[2]["prompt_file"]).write_text(
                "## H3 BODY\ndetailed_description:\n[Shot 1] release\n[Shot 2] later", encoding="utf8")
            view = ka.dance_job_context(root, "dance", jobs[1]["id"])
            self.assertEqual(view["job"]["neighbors"]["previous"]["design_source"],
                             "task/director-manuscript.md")
            self.assertTrue(view["context_refs"]["next"][0]["prompt_exists"])
            self.assertEqual(view["context_refs"]["next"][0]["prompt_path"], jobs[2]["prompt_file"])

    def test_music_grid_transient_phrase_and_lyric_cross_job_without_restarting(self):
        import knowledge_architecture as ka
        import review_coverage as rc
        import dance_singing
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = board(JOBS)
            doc["singing"] = "none"
            write_json(root / "task/storyboard.json", doc)
            write_json(root / "task/dance-composition.json", {"segments": [{"id": "SEG01"}]})
            write_json(root / "task/music-analysis.json", {"analysis_scope": "full",
                "analysis_status": "complete", "full_analysis": {"section_readings": [
                    {"id": "B", "interpretation": "leave space", "manifest_ranges": [
                        {"segment_id": "SEG01", "local_start": 3, "local_end": 5.5}]}]}})
            self.assertEqual(dance_singing.planning_audio(root, "comfyui")["status"], "NEEDS_TIMING")
            cut = {"seg": 1, "start": 8, "end": 14,
                   "beats": [{"local": 4, "accent": "downbeat"}],
                   "onset_candidates": [{"local": 3.91, "strength": .9}, {"local": 4.2, "strength": .5}],
                   "lyric_events": [{"text": "test", "local_start": 3.5, "local_end": 4.8,
                                     "global_start": 11.5, "global_end": 12.8}]}
            write_json(root / "task/cuts_manifest.json", {"segments": [cut]})
            review = rc.dance_local_design(root, with_references=True)
            left, right = [review[j["prompt_file"]]["music_window"] for j in dance_jobs.jobs_for_storyboard(doc)]
            self.assertNotIn("grid_s", left)
            self.assertEqual(right["grid_s"], [[0, "downbeat"]])
            self.assertEqual(right["onsets_s"], [[.2, .5]])
            self.assertEqual(left["onsets_s"], [[3.91, .9]])
            self.assertEqual(right["phrases"][0]["job_s"], [0, 1.5])
            self.assertTrue(left["vocal_lines"][0]["continues_out"])
            self.assertTrue(right["vocal_lines"][0]["continues_in"])
            self.assertEqual(right["vocal_lines"][0]["job_s"], [0, .8])
            writer = ka.writing_context(root, "dance", job_id="SEG01-J02")
            self.assertEqual(writer["job"]["design"]["music_window"], right)
            self.assertEqual(writer["performance_audio"]["segment_cues"], [])
            self.assertEqual(dance_singing.planning_audio(root, "comfyui")["event_counts"]["onset_candidates"], 2)
            cut["seg"] = 2
            write_json(root / "task/cuts_manifest.json", {"segments": [cut]})
            rebound = rc.dance_local_design(root)
            self.assertEqual(rebound["prompts/seg01-j02.md"]["music_window"], {"status": "CHECK_CUT_BINDING"})

    def test_job_context_keeps_whole_work_and_user_decisions_not_isolated_fragment(self):
        # R06: local Job context projects the 8 required context relations rather
        # than only the current fragment; no new memory system or forced 5s split.
        import knowledge_architecture as ka
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_json(root / "task/storyboard.json", board(JOBS))
            write_json(root / "task/dance-composition.json", {"segments": [{"id": "SEG01", "motions": [{"id": "M01"}]}]})
            write_json(root / "task/art-direction.json", {
                "visual_thesis": "冷蓝逆光慢起", "camera_language": {"unifying": "低位凝视"},
                "director_intent": {"schema": "director-intent/v1", "task_type": "dance",
                                    "creative_goal": "冷蓝逆光慢起", "style_brief": "克制"}})
            write_json(root / "task/common/user-contract.json", {
                "goal": "舞蹈MV", "constraints": [{"kind": "hard", "text": "锁死固定机位"}],
                "creative_freedom": ["动作细节"]})
            ctx = ka.writing_context(root, "dance", job_id="SEG01-J02")
            job = ctx["job"]
            # 1 整片艺术方向 + 2 当前段落作用 + 3 当前镜头设计
            self.assertEqual(job["whole_work"]["camera_language"], {"unifying": "低位凝视"})
            self.assertIn("segment_id", job)
            self.assertIn("design", job)
            # 4 前后镜头关系 + 5 人物状态（艺术内容由导演母稿承载，邻镜边只留执行事实与读取指针）
            self.assertEqual(job["neighbors"]["previous"]["job_id"], "SEG01-J01")
            self.assertEqual(job["neighbors"]["previous"]["design_source"], "task/director-manuscript.md")
            self.assertNotIn("start_state", job["neighbors"]["previous"])
            # 6 音乐时间关系 + 7 参考权责诚实投影（未声明参考图时不伪造绑定）+ 8 用户关键决定
            self.assertIn("segment_cues", ctx["performance_audio"])
            self.assertNotIn("reference_preview", job["design"])
            self.assertEqual(ctx["creative_brief"]["user_contract"]["constraints"][0]["text"], "锁死固定机位")
        # Drama side: run the real context builder at runtime (not AST literal-key inspection).
        import build_drama_job_context as bdjc
        with tempfile.TemporaryDirectory() as td:
            droot = Path(td)
            example_plan = json.loads((REPO / "tests/fixtures/drama-plan.legacy.json").read_text(encoding="utf-8"))
            plan_path = droot / "task/drama/drama-plan.json"
            plan_path.parent.mkdir(parents=True, exist_ok=True)
            plan_path.write_text(json.dumps(example_plan, ensure_ascii=False), encoding="utf-8")
            write_json(droot / "project.json", {"mode": "drama", "engine": "tela"})
            write_json(droot / "task/common/user-contract.json", {
                "goal": "运行时上下文验证", "constraints": [{"kind": "hard", "text": "禁止改原台词"}]})
            dctx = bdjc.build_context(plan_path, "S02")
        for needed in ("shot_designs", "continuity_mode", "continuity_anchor", "audio_direction",
                       "picture_slots", "user_contract", "dialogue_lines"):
            self.assertIn(needed, dctx)
        self.assertTrue(dctx["shot_designs"])
        self.assertNotIn("handoff_in", dctx)
        self.assertNotIn("handoff_out", dctx)
        self.assertEqual(dctx["continuity_mode"], "same_scene_new_angle")
        self.assertEqual(dctx["continuity_anchor"]["method"], "runtime_ref")
        self.assertIsInstance(dctx["dialogue_lines"], list)
        # 艺术母稿/人物心理/观众认知不再重复展开进执行上下文；由提示词和设计文本承载。
        for art_only in ("directorial_thesis", "scene_dramatic_change", "audience_state",
                         "character_states", "beats", "beat_refs", "prop_states",
                         "handoff_in", "handoff_out", "appearance_continuity_warnings"):
            self.assertNotIn(art_only, dctx)
        for row in dctx["shot_visibility"]:
            self.assertNotIn("subject_relationships", row)
        self.assertLessEqual(set(dctx["audio_direction"]),
                             {"ambience_beds", "diegetic_music", "non_diegetic_score"})
        self.assertIsInstance(dctx["picture_slots"], list)
        self.assertEqual(dctx["user_contract"]["hard_constraints"][0]["text"], "禁止改原台词")

    def test_dance_writer_and_review_resume_at_the_same_motion_phase(self):
        import knowledge_architecture
        import review_coverage
        comp = {"work": {"bpm": 80}, "segments": [{
            "id": "SEG01", "tempo_contract": {"bpm": 100, "beat_seconds": 0.6, "first_beat_s": 0.4,
                "events": [{"beat": 6, "time_s": 4, "body": "换重心"}]},
            "motions": [{"id": "M01", "range": [1, 5], "chain": "K41"}]}]}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_json(root / "task/storyboard.json", board(JOBS))
            write_json(root / "task/dance-composition.json", comp)
            review = review_coverage.dance_local_design(root)
            jobs = dance_jobs.jobs_for_storyboard(board(JOBS))
            first, second = [review[j["prompt_file"]] for j in jobs]
            self.assertEqual([r["job_s"] for r in first["motion_windows"]], [[1, 2], [2, 4]])
            self.assertTrue(first["motion_windows"][1]["continues_out"])
            writer = knowledge_architecture.dance_job_context(root, "dance", jobs[1]["id"])["job"]["design"]
            self.assertEqual(writer["motion_windows"], second["motion_windows"])
            self.assertEqual(writer["chain_timing"]["K41"]["bpm"], 100)
            self.assertNotIn("music_cues", first)
            self.assertEqual(writer["music_cues"], [{"job_s": 0, "beat": 6, "body": "换重心"}])
            row, = writer["motion_windows"]
            self.assertEqual(row["job_s"], [0, 1])
            self.assertEqual(row["elapsed_motion_s"], [3, 4])
            self.assertTrue(row["continues_in"])
            self.assertFalse(row["continues_out"])
            self.assertEqual(json.loads((root / "task/dance-composition.json").read_bytes()), comp)

    def test_job_context_carries_whole_work_and_seam_decisions(self):
        import knowledge_architecture
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_json(root / "task/storyboard.json", board(JOBS))
            write_json(root / "task/dance-composition.json", {
                "work": {"bpm": 80}, "segments": [{"id": "SEG01", "motions": []}]})
            write_json(root / "task/art-direction.json", {
                "director_intent": {
                    "schema": "director-intent/v1", "task_type": "dance",
                    "creative_goal": "one continuous turn phrase",
                    "style_brief": "neutral warm-white base exposure",
                },
                "visual_thesis": "one continuous turn phrase",
                "camera_language": {"unifying": "full body with readable weight shift"},
                "editing_grammar": "cut on the weight transfer",
                "remembered_image": "two silhouettes on the floor",
                "high_points": [{"segment": "SEG01", "reason": "turn lands on the beat"},
                                {"segment": "SEG02", "reason": "not this job"}],
                "boundary_intent": [{"from": "SEG01-J01", "to": "SEG01-J02",
                                     "audience_sees": "hands pass through the frame edge",
                                     "continuity_kind": "full_body"}],
            })
            write_json(root / "task/creative_decisions.json", {"boundaries": [
                {"from": "SEG01", "to": "SEG01", "transition": {"type": "hard_cut", "reason": "generic"}},
                {"from": "SEG01-J01", "to": "SEG01-J02",
                 "transition": {"type": "hard_cut", "decision": "use", "reason": "exact job seam"},
                 "addguide": {"decision": "not_use", "reason": "new angle"}},
            ]})
            ctx = knowledge_architecture.dance_job_context(root, "dance", "SEG01-J02")
            job = ctx["job"]
            self.assertEqual(job["director_intent"]["creative_goal"], "one continuous turn phrase")
            self.assertNotIn("visual_thesis", job["whole_work"])
            self.assertEqual(job["whole_work"]["remembered_image"], "two silhouettes on the floor")
            self.assertEqual(job["whole_work"]["camera_language"]["unifying"],
                             "full body with readable weight shift")
            self.assertEqual(job["whole_work"]["editing_grammar"], "cut on the weight transfer")
            self.assertIn("整片母稿高于局部派生", job["whole_work"]["authority"])
            self.assertEqual([r["segment"] for r in job["whole_work"]["high_points"]], ["SEG01"])
            seam = job["seams"]["previous"]
            self.assertEqual((seam["from"], seam["to"]), ("SEG01-J01", "SEG01-J02"))
            self.assertEqual(seam["scope"], "job")
            self.assertEqual(seam["transition"]["reason"], "exact job seam")
            self.assertEqual(seam["addguide"]["decision"], "not_use")
            self.assertEqual(seam["audience_sees"], "hands pass through the frame edge")
            self.assertEqual(job["neighbors"]["previous"]["job_id"], "SEG01-J01")
            self.assertNotIn("next", job["seams"])

    def test_short_direction_and_substrings_survive_in_writer_and_review(self):
        import knowledge_architecture as ka
        import review_coverage as rc
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "task/storyboard.json", board(JOBS))
            art = {"visual_thesis": "月下独舞", "core_emotion": "静",
                   "camera_language": {"unifying_trait": "贴地", "intentional_change": "上摇"},
                   "cinematic_grammar": "背光后缓慢移近",
                   "director_intent": {"schema": "director-intent/v1", "task_type": "dance",
                                       "creative_goal": "背光后缓慢移近看清眼神", "style_brief": "静"}}
            write_json(root / "task/art-direction.json", art)
            writer = ka.dance_job_context(root, "dance", "SEG01-J02")["job"]["whole_work"]
            shared = rc._shared_design(root, "dance", {}, [], {})["whole_work"]
            for key in ("visual_thesis", "core_emotion", "camera_language", "cinematic_grammar"):
                self.assertEqual(writer[key], art[key])
                self.assertEqual(shared[key], art[key])

    def test_art_only_seam_has_endpoints_scope_and_both_views(self):
        import knowledge_architecture as ka
        import review_coverage as rc
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "task/storyboard.json", board(JOBS))
            write_json(root / "task/dance-composition.json", {"segments": [{"id": "SEG01"}]})
            seam = {"from": "SEG01-J01", "to": "SEG01-J02", "audience_sees": "hands pass frame",
                    "continuity_kind": "full_body"}
            write_json(root / "task/art-direction.json", {"boundary_intent": [seam]})
            review = rc.dance_local_design(root, with_references=True)
            for job, edge in zip(JOBS, ("next", "previous")):
                view = ka.dance_job_context(root, "dance", job["id"])["job"]
                self.assertEqual(view["seams"], {edge: {**seam, "scope": "job"}})
                self.assertEqual(review[view["prompt_file"]]["seams"], view["seams"])
            self.assertFalse((root / "task/creative_decisions.json").exists())

    def test_job_context_seams_follow_real_boundaries_across_segments(self):
        import knowledge_architecture
        jobs = [
            {"id": "SEG01-J01", "shots": ["SEG01-SH01"]},
            {"id": "SEG02-J01", "shots": ["SEG02-SH01"]},
            {"id": "SEG02-J02", "shots": ["SEG02-SH02"]},
            {"id": "SEG03-J01", "shots": ["SEG03-SH01"]},
        ]
        multi = {"schema": "storyboard/v1", "segments": [
            {"id": "SEG01", "seconds": 2, "shots": [shot("SEG01-SH01", 0, 2)], "jobs": [jobs[0]]},
            {"id": "SEG02", "seconds": 4, "shots": [shot("SEG02-SH01", 0, 2), shot("SEG02-SH02", 2, 4)],
             "jobs": [jobs[1], jobs[2]]},
            {"id": "SEG03", "seconds": 2, "shots": [shot("SEG03-SH01", 0, 2)], "jobs": [jobs[3]]},
        ]}
        comp = {"work": {"bpm": 80}, "segments": [
            {"id": "SEG01", "motions": []}, {"id": "SEG02", "motions": []}, {"id": "SEG03", "motions": []}]}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_json(root / "task/storyboard.json", multi)
            write_json(root / "task/dance-composition.json", comp)
            write_json(root / "task/art-direction.json", {
                "director_intent": {"schema": "director-intent/v1", "task_type": "dance",
                                    "creative_goal": "boundary test", "style_brief": "neutral base"},
                "high_points": [{"segment": "SEG01", "reason": "previous segment high"},
                                {"segment": "SEG02-J01", "reason": "current internal high"},
                                {"segment": "SEG03", "reason": "next segment high"}],
            })
            write_json(root / "task/creative_decisions.json", {"boundaries": [
                {"from": "SEG01", "to": "SEG02", "transition": {"type": "hard_cut", "reason": "segment fallback"}},
                {"from": "SEG02", "to": "SEG02", "transition": {"type": "hard_cut", "reason": "wrong same-segment rule"}},
                {"from": "SEG02-J01", "to": "SEG02-J02",
                 "transition": {"type": "new_angle", "reason": "internal job seam"}},
                {"from": "SEG02", "to": "SEG03", "transition": {"type": "hard_cut", "reason": "tail to next segment"}},
            ]})
            first = knowledge_architecture.dance_job_context(root, "dance", "SEG01-J01")["job"]
            self.assertNotIn("previous", first.get("seams", {}))
            self.assertEqual((first["seams"]["next"]["from"], first["seams"]["next"]["to"]), ("SEG01", "SEG02"))
            self.assertEqual(first["seams"]["next"]["scope"], "segment")

            middle = knowledge_architecture.dance_job_context(root, "dance", "SEG02-J01")["job"]
            self.assertEqual(middle["seams"]["previous"]["transition"]["reason"], "segment fallback")
            self.assertEqual(middle["seams"]["next"]["transition"]["reason"], "internal job seam")
            self.assertEqual(middle["seams"]["next"]["scope"], "job")
            self.assertEqual([r["segment"] for r in middle["whole_work"]["high_points"]],
                             ["SEG01", "SEG02-J01"])

            tail = knowledge_architecture.dance_job_context(root, "dance", "SEG02-J02")["job"]
            self.assertEqual(tail["seams"]["previous"]["transition"]["reason"], "internal job seam")
            self.assertEqual(tail["seams"]["next"]["transition"]["reason"], "tail to next segment")
            self.assertEqual(tail["seams"]["next"]["scope"], "segment")
            self.assertEqual([r["segment"] for r in tail["whole_work"]["high_points"]],
                             ["SEG02-J01", "SEG03"])

            last = knowledge_architecture.dance_job_context(root, "dance", "SEG03-J01")["job"]
            self.assertEqual(last["seams"]["previous"]["transition"]["reason"], "tail to next segment")
            self.assertNotIn("next", last.get("seams", {}))

    def test_job_context_seam_prefers_exact_job_then_mixed_then_segment(self):
        import knowledge_architecture
        jobs = [{"id": "SEG01-J01", "shots": ["SEG01-SH01"]},
                {"id": "SEG02-J01", "shots": ["SEG02-SH01"]}]
        multi = {"schema": "storyboard/v1", "segments": [
            {"id": "SEG01", "seconds": 2, "shots": [shot("SEG01-SH01", 0, 2)], "jobs": [jobs[0]]},
            {"id": "SEG02", "seconds": 2, "shots": [shot("SEG02-SH01", 0, 2)], "jobs": [jobs[1]]},
        ]}
        comp = {"work": {"bpm": 80}, "segments": [{"id": "SEG01", "motions": []}, {"id": "SEG02", "motions": []}]}
        exact = {"from": "SEG01-J01", "to": "SEG02-J01", "transition": {"type": "hard_cut", "reason": "exact"}}
        mixed = {"from": "SEG01", "to": "SEG02-J01", "transition": {"type": "hard_cut", "reason": "mixed"}}
        segment = {"from": "SEG01", "to": "SEG02", "transition": {"type": "hard_cut", "reason": "segment"}}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_json(root / "task/storyboard.json", multi)
            write_json(root / "task/dance-composition.json", comp)
            write_json(root / "task/art-direction.json", {
                "director_intent": {"schema": "director-intent/v1", "task_type": "dance",
                                    "creative_goal": "priority test", "style_brief": "neutral base"}})
            for rows, reason, scope in (([segment, mixed, exact], "exact", "job"),
                                        ([segment, mixed], "mixed", "mixed"),
                                        ([segment], "segment", "segment")):
                write_json(root / "task/creative_decisions.json", {"boundaries": rows})
                seam = knowledge_architecture.dance_job_context(root, "dance", "SEG02-J01")["job"]["seams"]["previous"]
                self.assertEqual(seam["transition"]["reason"], reason)
                self.assertEqual(seam["scope"], scope)

    def test_design_reading_plan_surfaces_whole_work_and_director_method(self):
        import reading_receipt
        with tempfile.TemporaryDirectory() as td:
            plan = reading_receipt.reading_plan(Path(td), "dance", "design")
            focus = {row["path"] for row in plan["focus_sources"]}
            self.assertIn("skills/dance-director/references/whole-work.md", focus)
            self.assertIn("skills/dance-director/references/directing-and-continuity.md", focus)
            self.assertIn("skills/dance-choreography/SKILL.md",
                          {row["path"] for row in plan["on_demand"]})

    def test_runtime_slots_follow_uploaded_captures_without_mutating_template(self):
        from runner import run_all as runner
        import asset_resolver

        names = ["S3_S2-J02_2.png", "face.png", "S3_S2-J02_1.png"]
        mapping = {"image_input_slots": [
            {"node": str(i), "match": name} for i, name in enumerate(names)]}
        scene = {"ref_assets": ["face"], "ref_files": [
            "static.png", "runtime_refs/" + names[2], "runtime_refs/" + names[0]]}
        pool = ["face.png", "static.png", "S3_S2-J02_end_abc.png", "S3_S2-J02_t1_abc (1).png"]
        bound = runner.runtime_slot_mapping(mapping, scene, pool)
        result = asset_resolver.resolve_image_slots(bound, pool)
        self.assertEqual(result["errors"], [])
        self.assertEqual([b["ref"] for b in result["bindings"]], [pool[3], pool[0], pool[2]])
        self.assertEqual([s["match"] for s in mapping["image_input_slots"]], names)
        self.assertTrue(asset_resolver.resolve_image_slots(bound, pool[:-1])["errors"])
        self.assertIs(runner.runtime_slot_mapping(mapping, {}, pool), mapping)

    def test_split_master_uses_parent_offset_and_exact_slice_name(self):
        cut = dict(file="mix.wav", seg=1, start=10, end=16)
        spans = dance_jobs.split_master_cuts(board(JOBS), [cut])
        self.assertEqual(spans["SEG01-J02"], dict(file="mix-seg01-j02.wav", start=14, end=16))
        with self.assertRaises(dance_jobs.DanceJobsError):
            dance_jobs.split_master_cuts(board(JOBS), [dict(cut, end=15)])

    def test_opening_requires_first_frame_on_selected_workflow(self):
        from templates.build import _native_keyframe_evidence_errors as errors
        yes = dict(available=True, allowed=True, provider="H3 first_frame")
        no = dict(available=False, allowed=False, provider="reference only")
        doc = {"assets": [dict(scope="SEG02-J02", temporal_role="opening_keyframe",
                               keyframe_control="native_keyframe")]}
        project = {"scenes": [{"id": "SEG02-J01"}, {"id": "SEG02-J02"}],
                   "continuity_capabilities": {"capabilities": {"image_keyframe": no}}}
        self.assertFalse(errors(doc, project, {"SEG02-J02": yes}))
        self.assertTrue(errors(doc, project, {"SEG02-J01": yes}))
        project["continuity_capabilities"]["capabilities"]["image_keyframe"] = yes
        self.assertTrue(errors(doc, project, {"SEG02-J02": no}))

    def test_split_job_scope_is_exact_and_segment_ranges_still_work(self):
        from templates.build import _scope_hits
        self.assertTrue(_scope_hits("job:SEG24-J02", "SEG24-J02", 34))
        self.assertFalse(_scope_hits("SEG24-J02", "SEG02-J02", 4))
        self.assertFalse(_scope_hits("SEG24-J02", "SEG10", 15))
        self.assertTrue(_scope_hits("SEG01-SEG05", "SEG03", 3))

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
    def test_mixed_job_files_follow_storyboard_and_reject_missing_or_extra(self):
        import final_format
        doc = board(JOBS)
        doc["segments"].append({"id": "SEG02", "seconds": 3,
                                "shots": [shot("SEG02-SH01", 0, 3)]})
        path = self.root / "task/storyboard.json"
        write_json(path, doc)
        plan, _ = gbc.derive_dance_segments(self.root, path)
        files = [row["prompt_file"] for row in plan["segments"]]
        self.assertEqual(files, ["prompts/seg01-j01.md", "prompts/seg01-j02.md", "prompts/seg02.md"])
        import check_deliverables as checks
        scenes = [dict(id=row["id"], prompt="Dance " + row["id"]) for row in plan["segments"]]
        for name, scene in zip(files, scenes):
            (self.root / name).write_text("## H3 BODY\n" + scene["prompt"], encoding="utf8")
        def drift():
            write_json(self.root / "project.json", {"scenes": scenes})
            return "E_COMPILED_PROMPT_DRIFT" in str(checks.review_execution_errors(self.root, "dance"))
        self.assertFalse(drift())
        scenes[1]["prompt"] = "wrong cue"
        self.assertTrue(drift())
        scenes.reverse()
        self.assertTrue(drift())
        for name in files:
            (self.root / name).write_text("## H3 BODY\n", encoding="utf-8")
        def errors():
            report = final_format.R()
            final_format.check(self.root, self.root / "prompts", None, report)
            return {row["code"] for row in report.errors}
        self.assertNotIn("E_NAME_SEQUENCE", errors())
        (self.root / "prompts/seg01.md").touch()
        self.assertIn("E_NAME_SEQUENCE", errors())
        (self.root / "prompts/seg01.md").unlink()
        (self.root / files[1]).unlink()
        self.assertIn("E_NAME_SEQUENCE", errors())

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is required for job audio slicing")
    def test_preview_does_not_render_or_replace_job_audio(self):
        import artifact_compiler as ac
        from unittest.mock import patch
        self.write_base()
        cfg = {"mode": "dance", "scenes": {"from": "segment_plan"}}
        with patch.object(gbc, "_slice_job_audio", side_effect=AssertionError("read-only")):
            items, _, _ = gbc.collect_segments(self.root, cfg)
            first = self.root / items[0]["audio_file"]
            self.assertFalse(first.exists())
            first.write_bytes(b"existing")
            self.assertEqual(ac._compute_dance(self.root)[0], "READY")
            self.assertEqual(first.read_bytes(), b"existing")

    def compile_audio(self):
        import artifact_compiler as ac
        status, issues, outputs = ac._compute_dance(self.root, materialize=True)
        self.assertEqual(status, "READY", issues)
        outputs.pop("_fact")
        ac._atomic_commit(self.root, outputs)
        return json.loads(outputs["task/segment-plan.json"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is required for job audio slicing")
    def test_delivery_only_preserves_mix_for_one_job(self):
        self.write_base([JOBS[0], dict(JOBS[1], audio_input_mode="delivery_only")])
        cuts = self.root / "task/cuts_manifest.json"
        data = json.loads(cuts.read_text(encoding="utf-8"))
        silent_wav(self.root / "task/audio_cuts/music.wav")
        data["segments"][0]["audio_driver_file"] = "task/audio_cuts/music.wav"
        write_json(cuts, data)
        plan = self.compile_audio()
        first, second = plan["segments"]
        self.assertIn("audio_driver_file", first)
        self.assertNotIn("audio_driver_file", second)
        self.assertTrue((self.root / second["audio_file"]).is_file())
        import dance_singing
        def errors():
            return dance_singing._multi_job_audio_errors(
                self.root, board([JOBS[0], dict(JOBS[1], audio_input_mode="delivery_only")]),
                data["segments"], [first, second])
        self.assertEqual([], errors())
        first["audio_file"], second["audio_file"] = second["audio_file"], first["audio_file"]
        self.assertIn("audio_file", str(errors()))
        first["audio_file"], second["audio_file"] = second["audio_file"], first["audio_file"]
        from unittest.mock import patch
        with patch.object(gbc, "_slice_job_audio", side_effect=AssertionError("unchanged")):
            self.assertEqual(plan, self.compile_audio())
        (self.root / first["audio_driver_file"]).write_bytes(b"wrong")
        self.assertIn("audio_driver_file", str(errors()))
        self.compile_audio()
        self.assertEqual([], errors())
        second["audio_driver_file"] = first["audio_driver_file"]
        self.assertIn("delivery_only", str(errors()))
        del second["audio_driver_file"]
        del first["audio_driver_file"]
        self.assertTrue(errors())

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

    def sound_master(self, events):
        write_json(self.root / "task/creative_context.json", {"route": "dance"})
        write_json(self.root / "task/art-direction.json", {"director_intent": {
            "schema": "director-intent/v1", "task_type": "dance", "creative_goal": "测试",
            "style_brief": "测试", "performance_events": events}})

    def test_non_singing_audio_shares_writer_and_review_clock(self):
        import knowledge_architecture as ka
        import review_coverage as rc
        import audio_production as audio
        self.write_base()
        line = dict(event_id="A", start=1, end=3, kind="dialogue", text="这边",
                    production="native", source="on_screen", lip_sync=True, character_id="C1")
        reply = dict(line, event_id="B", start=3, end=5, character_id="C2", listener="C1",
                     reaction="回身", source="off_screen", text="等等", lip_sync=False)
        thought = dict(line, event_id="C", start=5, end=6, source="inner", lip_sync=False,
                       text="还来得及", production="embedded")
        self.sound_master([line, reply, thought])
        first, second = [ka.writing_context(self.root, "dance", job_id=j["id"]) for j in JOBS]
        early, late = [ctx["performance_audio"]["events"] for ctx in (first, second)]
        self.assertNotIn("还来得及", str(first))
        self.assertEqual([e["event_id"] for e in early], ["A", "B"])
        self.assertEqual([e["event_id"] for e in late], ["B", "C"])
        self.assertTrue(early[0]["lip_sync"])
        self.assertTrue(early[1]["continues_out"])
        self.assertTrue(late[0]["continues_in"])
        self.assertEqual(late[0]["local"], [0, 1])
        self.assertEqual(late[0]["reaction"], reply["reaction"])
        self.assertFalse(late[1]["lip_sync"])
        focus = {r["shot_id"]: r["focus"] for r in rc.dance_review(self.root)["shots"]}
        self.assertIn("speech", focus["SEG01-SH01"])
        self.assertNotIn("voiceover", focus["SEG01-SH01"])
        for question in ("voiceover", "off_screen_dialogue", "reaction", "carry"):
            self.assertIn(question, focus["SEG01-SH03"])
        jobs = dance_jobs.jobs_for_storyboard(board(JOBS))
        designs = rc.dance_timed_design(self.root, jobs[1:], audio.read(self.root / "task/dance-composition.json"))
        self.assertEqual(designs[jobs[1]["prompt_file"]]["performance_events"], late)
        for invalid in ([dict(reply, lip_sync=True)], [dict(line, production="post")],
                        [line, line], [dict(thought, end=7)], [dict(line, start="0")]):
            with self.assertRaises(ValueError):
                audio.performance_windows(audio.validate_events(invalid), [("job", 6)])
        with self.assertRaisesRegex(ValueError, "audio_file"):
            audio.performance_spec(self.root, "dance", jobs)
        with self.assertRaisesRegex(ValueError, "原生"):
            audio.performance_spec(self.root, "dance", [dict(j, audio_file="mix.wav") for j in jobs])

    def test_task_projects_open_post_layer_without_music_plan(self):
        import project_cli
        self.write_base()
        write_json(self.root / "project.manifest.json", {"mode": "dance", "project_id": "fixture", "delivery_scope": "prompts"})
        write_json(self.root / "task/build-config.json", {"mode": "dance", "engine": "tela"})
        self.sound_master([dict(event_id="FX1", kind="sfx", start=1, end=1.5, source="device",
                                production="post", lip_sync=False)])
        task = project_cli.next_action(self.root, "prompts", section="capabilities")
        layers = task["performance_audio"]["timed_layers"]
        self.assertEqual(layers["execution"], "NOT_RUN")
        self.assertEqual(layers["unbound_post"], ["FX1"])

    def test_transfer_audio_uses_target_order_not_source_clock(self):
        import review_coverage as rc
        event = dict(event_id="FX", kind="sfx", start=2, end=2.5, source="device",
                     production="native", lip_sync=False)
        write_json(self.root / "master/transfer-plan.json", {
            "director_intent": {"performance_events": [event]},
            "segments": [{"id": "J1", "start": 20, "end": 22}, {"id": "J2", "start": 0, "end": 1}]})
        a, b = rc.transfer_design(self.root).values()
        self.assertNotIn("performance_events", a)
        self.assertEqual(b["performance_events"][0]["local"], [0, .5])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "media tools required")
    def test_approved_post_line_across_cut_is_mixed_once_and_keeps_video(self):
        import audio_production as audio
        from types import SimpleNamespace
        root = self.root
        def register(kind, path, aid):
            audio.register(root, SimpleNamespace(kind=kind, file=path, id=aid,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(), approval="fixture",
                character="C1", line="E1"))
        source, speech = root / "voice.wav", root / "dialogue.wav"
        silent_wav(source, 1)
        audio.ff("-f", "lavfi", "-i", "sine=frequency=880:duration=0.4", speech)
        register("voice_sample", source, "SAMPLE")
        line = dict(event_id="E1", kind="narration", source="inner", production="post",
                    start=.75, end=1.25, lip_sync=False, text="等一等", character_id="C1",
                    voice_profile_id="V1", reference_audio_id="SAMPLE", language="zh")
        self.sound_master([line])
        scenes = [dict(id=j, seconds=1) for j in ("A", "B")]
        with self.assertRaisesRegex(ValueError, "audio_asset_id"):
            audio.performance_spec(root, "dance", scenes)
        register("dialogue", speech, "SPOKEN")
        line.update(audio_asset_id="SPOKEN")
        self.sound_master([line])
        spec = audio.performance_spec(root, "dance", scenes)
        self.assertEqual(len(spec["cues"]), 1)
        self.assertFalse((root / audio.PLAN).exists())
        audio.check_performance_clock(spec, [1, 1], 24)
        with self.assertRaises(ValueError):
            audio.check_performance_clock(spec, [1.25, .75], 24)
        video = root / "merged.mp4"
        audio.ff("-f", "lavfi", "-i", "color=size=32x32:rate=24:duration=2",
                 "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=2", "-c:v", "mpeg4", video)
        audio.mix_performance(root, video, spec)
        self.assertEqual(audio.probe(video)[0]["nb_frames"], "48")
        output = root / "out.wav"
        audio.decode_audio(video, output)
        from array import array
        with wave.open(str(output)) as wav:
            levels = [max(array("h", wav.readframes(12000))) for _ in range(8)]
        self.assertGreater(min(levels[3:5]), 100)
        self.assertLess(max(levels[:2] + levels[6:]), 10)
        # The full music route must compare the final track with the authorized
        # mix, and still reject the very same cut with the added voice missing.
        import dance_singing
        from runner import run_all as runner
        from unittest.mock import patch
        music = root / "music.wav"
        audio.ff("-f", "lavfi", "-i", "sine=frequency=400:duration=3:sample_rate=48000", music)
        write_json(root / "task/cuts_manifest.json", {
            "meta": {"source": music.name, "source_sha256": audio.assets._sha256_file(music)},
            "segments": [dict(file=s["id"] + ".wav", start=i, end=i+1)
                         for s, i in zip(scenes, [0, 2])]})
        for scene in scenes:
            scene["audio_file"] = scene["id"] + ".wav"
        cfg = dict(scenes=scenes, postprocess={"performance_audio_sha256": audio.digest(spec)})
        clip = root / "segment.mp4"
        audio.ff("-f", "lavfi", "-i", "color=size=32x32:rate=24:duration=1", "-c:v", "libx264", clip)
        with patch.object(runner, "BASE", root), patch.object(runner, "LOG_FILE", root / "runner.log"):
            for layers in (spec, None):
                self.assertTrue(runner.merge_music_master([clip, clip], video, scenes, cfg, performance=layers))
                if layers:
                    dance_singing.check_music_duration(cfg, video, root=root)
                else:
                    with self.assertRaisesRegex(ValueError, "交付音轨"):
                        dance_singing.check_music_duration(cfg, video, root=root)
        self.sound_master([dict(line, text="改词")])
        with self.assertRaisesRegex(ValueError, "台词"):
            audio.performance_spec(root, "dance", scenes)

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is required for job audio slicing")
    def test_short_audio_cannot_publish_partial_job_set(self):
        import artifact_compiler as ac
        self.write_base()
        wav = self.root / "task/audio_cuts/seg01.wav"
        silent_wav(wav, seconds=5)
        cuts = self.root / "task/cuts_manifest.json"
        data = json.loads(cuts.read_text(encoding="utf-8"))
        data["segments"][0]["audio_sha256"] = hashlib.sha256(wav.read_bytes()).hexdigest()
        write_json(cuts, data)
        status, issues, outputs = ac._compute_dance(self.root, materialize=True)
        self.assertEqual(status, "BLOCKED")
        self.assertIn("SEG01-J02", issues[0]["reason"])
        self.assertFalse(outputs)
        self.assertFalse(list(wav.parent.glob("*-j*.wav")))

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is required for job audio slicing")
    def test_derive_multiple_jobs_and_slice_audio(self):
        self.write_base()
        doc = self.compile_audio()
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
        cuts = json.loads((self.root / "task/cuts_manifest.json").read_text())["segments"]
        projected = dance_jobs.split_master_cuts(board(JOBS), cuts)
        self.assertEqual(projected["SEG01-J02"]["start"], 4.0)
        self.assertEqual(projected["SEG01-J02"]["end"], 6.0)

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
        direction = dra.direction(self.root)
        self.assertIn("creative_mode", str(direction["advisory"]))
        self.assertTrue(direction["fusion"])
        self.assertTrue(any("指纹" in x for x in direction["issues"]))

    def test_prompt_contract_uses_job_local_shots_and_duration(self):
        self.write_base(with_audio=False)
        (self.root / "prompts/seg01-j01.md").write_text(
            "## H3 BODY\n[Shot 1] One.\n[Shot 2] At 00:02.000 Two.\n", encoding="utf-8")
        (self.root / "prompts/seg01-j02.md").write_text(
            "## H3 BODY\n[Shot 1] Three.\n", encoding="utf-8")
        from h3_rules import prompt_contract
        issues = prompt_contract.validate_design(self.root, "dance")
        self.assertEqual([i.code for i in issues if i.severity == "ERROR"], [])
        # Cut count is a director decision: three cuts in a two-shot Job do not raise E_SHOT_COUNT.
        (self.root / "prompts/seg01-j01.md").write_text(
            "## H3 BODY\n[Shot 1] One.\n[Shot 2] At 00:01.000 Two.\n[Shot 3] At 00:03.000 Three.\n",
            encoding="utf-8")
        issues = prompt_contract.validate_design(self.root, "dance")
        codes = [i.code for i in issues if i.severity == "ERROR"]
        self.assertNotIn("E_SHOT_COUNT", codes)
        # Untimed native prose without [Shot 1] is legal and not rejected.
        (self.root / "prompts/seg01-j01.md").write_text(
            "## H3 BODY\nThe dancer turns once and holds still.\n", encoding="utf-8")
        issues = prompt_contract.validate_design(self.root, "dance")
        self.assertNotIn("E_SHOT_SYNTAX", [i.code for i in issues if i.severity == "ERROR"])
        # Official Shot-label syntax errors are still caught when the author uses [Shot N].
        (self.root / "prompts/seg01-j01.md").write_text(
            "## H3 BODY\n[Shot 1] At 00:02.000 One.\n[Shot 3] At 00:01.000 Three.\n",
            encoding="utf-8")
        issues = prompt_contract.validate_design(self.root, "dance")
        codes = [i.code for i in issues if i.severity == "ERROR"]
        self.assertIn("E_SHOT_FIRST_TS", codes)
        self.assertIn("E_SHOT_SEQUENCE", codes)
        self.assertIn("E_SHOT_ORDER", codes)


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
        doc = {"schema": "storyboard/v2", "segments": [{
            "id": "SEG01", "seconds": 6,
            "shots": [{"id": "SEG01-SH01", "start": 0, "end": 2, "motion_refs": ["M01"]},
                      {"id": "SEG01-SH02", "start": 2, "end": 4, "motion_refs": ["M01"]},
                      {"id": "SEG01-SH03", "start": 4, "end": 6, "motion_refs": ["M01"]}],
            "jobs": JOBS,
        }]}
        jsonschema.Draft202012Validator(schema).validate(doc)


class CreativeContextRefsTests(unittest.TestCase):
    def test_drama_context_refs_are_paths_in_playback_order(self):
        import build_drama_job_context as bdjc
        plan = json.loads((REPO / "tests/fixtures/drama-plan.legacy.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plan_path = root / "task/drama/drama-plan.json"
            write_json(plan_path, plan)
            write_json(root / "project.json", {"mode": "drama", "engine": "tela"})
            (root / "prompts").mkdir()
            sentinel = "UNIQUE_FULL_PROMPT_BODY_DO_NOT_INLINE"
            (root / "prompts/job01.md").write_text(
                f"## H3 BODY\ndetailed_description:\n[Shot 1] {sentinel}", encoding="utf-8")
            middle = bdjc.build_context(plan_path, "S02")
            refs = middle["context_refs"]
            self.assertEqual(refs["order"], "playback")
            self.assertEqual(refs["window"], {
                "default_before": 3, "default_after": 3,
                "active_before": 3, "active_after": 3})
            self.assertEqual(refs["current"]["job_id"], "S02")
            self.assertEqual(refs["current"]["prompt_path"], "prompts/job02.md")
            self.assertFalse(refs["current"]["prompt_exists"])
            self.assertEqual([r["job_id"] for r in refs["previous"]], ["S01"])
            self.assertTrue(refs["previous"][0]["prompt_exists"])
            self.assertTrue(refs["previous"][0]["prompt_readable"])
            self.assertEqual([r["job_id"] for r in refs["next"]], ["S03"])
            self.assertFalse(refs["next"][0]["prompt_exists"])
            self.assertIn("task/drama/drama-plan.json#/scenes/0/jobs/2",
                          refs["next"][0]["design_refs"])
            self.assertEqual([r["job_id"] for r in refs["ordered_jobs"]],
                             ["S01", "S02", "S03"])
            self.assertEqual([r["prompt_path"] for r in refs["ordered_jobs"]],
                             ["prompts/job01.md", "prompts/job02.md", "prompts/job03.md"])
            self.assertNotIn(sentinel, json.dumps(middle, ensure_ascii=False))
            self.assertIn("read_rule", refs)
            first = bdjc.build_context(plan_path, "S01")["context_refs"]
            self.assertEqual(first["previous"], [])
            self.assertEqual([r["job_id"] for r in first["next"]], ["S02", "S03"])
            last = bdjc.build_context(plan_path, "S03")["context_refs"]
            self.assertEqual(last["next"], [])
            self.assertEqual([r["job_id"] for r in last["previous"]], ["S01", "S02"])
            expanded = bdjc.build_context(plan_path, "S02", before=0, after=0)["context_refs"]
            self.assertEqual(expanded["previous"], [])
            self.assertEqual(expanded["next"], [])
            self.assertEqual(len(expanded["ordered_jobs"]), 3)
            with self.assertRaises(ValueError):
                bdjc.build_context(plan_path, "S02", before=-1)

    def test_dance_context_refs_expand_and_keep_full_ordered_index(self):
        import knowledge_architecture as ka
        board_doc = {"segments": [{
            "id": f"SEG{i:02d}", "seconds": 2,
            "shots": [shot(f"SEG{i:02d}-SH01", 0, 2)],
        } for i in range(1, 7)]}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_json(root / "task/storyboard.json", board_doc)
            write_json(root / "task/dance-composition.json", {"segments": []})
            (root / "prompts").mkdir()
            for i in (2, 3, 4, 6):
                (root / f"prompts/seg{i:02d}.md").write_text(
                    f"## H3 BODY\ndetailed_description:\n[Shot 1] BODY_TOKEN_{i}", encoding="utf-8")
            doc = ka.writing_context(root, "dance", job_id="SEG05")
            refs = doc["context_refs"]
            self.assertEqual([r["job_id"] for r in refs["previous"]],
                             ["SEG02", "SEG03", "SEG04"])
            self.assertEqual([r["job_id"] for r in refs["next"]], ["SEG06"])
            self.assertTrue(all(r["prompt_exists"] for r in refs["previous"]))
            self.assertTrue(refs["next"][0]["prompt_exists"])
            self.assertFalse(refs["current"]["prompt_exists"])
            self.assertIn("task/storyboard.json#/segments/4", refs["current"]["design_refs"])
            self.assertEqual([r["prompt_path"] for r in refs["ordered_jobs"]],
                             [f"prompts/seg{i:02d}.md" for i in range(1, 7)])
            # Written previous/next prompts are inlined in full; ordered_jobs and unwritten
            # current remain lightweight references without prompt_text.
            self.assertEqual([r["prompt_text"] for r in refs["previous"]],
                             [f"## H3 BODY\ndetailed_description:\n[Shot 1] BODY_TOKEN_{i}" for i in (2, 3, 4)])
            self.assertEqual(refs["next"][0]["prompt_text"],
                             "## H3 BODY\ndetailed_description:\n[Shot 1] BODY_TOKEN_6")
            self.assertTrue(all("prompt_text" not in r for r in refs["ordered_jobs"]))
            self.assertNotIn("prompt_text", refs["current"])
            self.assertNotIn("draft_excerpt", json.dumps(doc, ensure_ascii=False))
            wide = ka.writing_context(root, "dance", job_id="SEG05", before=5, after=0)
            self.assertEqual([r["job_id"] for r in wide["context_refs"]["previous"]],
                             ["SEG01", "SEG02", "SEG03", "SEG04"])
            self.assertEqual(wide["context_refs"]["next"], [])

    def test_context_ref_helper_does_not_judge_art_or_write_files(self):
        import knowledge_architecture as ka
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rows = [{"job_id": "J1", "prompt_path": "prompts/j1.md"},
                    {"job_id": "J2", "prompt_path": "prompts/j2.md"}]
            refs = ka.context_ref_paths(root, rows, "J1", before=3, after=3)
            self.assertEqual(refs["current"]["prompt_exists"], False)
            self.assertFalse((root / "prompts").exists())
            self.assertNotIn("related", refs)
            self.assertNotIn("scores", refs)


if __name__ == "__main__":
    unittest.main()
