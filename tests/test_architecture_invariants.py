"""Architecture boundary and invariant tests (no GPU, no AI blackbox execution).

Covers the refactor contract: Shot-First authority, minimal execution contracts,
director manuscript as sole art authority, prompt-body integrity, on-demand asset
production, separation of production strategy defaults from engine limits, and
technical vs formal gating.
"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parent.parent
for rel in ("tools", "dance-quality-system", "runner"):
    sys.path.insert(0, str(ROOT / rel))

import asset_requirements  # noqa: E402
import artifact_compiler  # noqa: E402
import capability_decision  # noqa: E402
import check_composition  # noqa: E402
import dance_jobs  # noqa: E402
import drama_state  # noqa: E402
import drama_timeline  # noqa: E402
import drama_binding  # noqa: E402
import entry_preparation  # noqa: E402
import knowledge_architecture as ka  # noqa: E402
import run_all as runner_main  # noqa: E402
import tela_window_plan as tw  # noqa: E402

V2_SCHEMA = json.loads(
    (ROOT / "dance-quality-system/schemas/storyboard.schema.json").read_text(encoding="utf-8"))


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def minimal_v2_board(durations=(2.0, 4.5, 18.0, 3.2, 7.8)):
    shots = []
    cursor = 0.0
    for i, dur in enumerate(durations, 1):
        shots.append({"id": f"SEG01-SH{i:02d}", "start": round(cursor, 3), "end": round(cursor + dur, 3)})
        cursor = round(cursor + dur, 3)
    return {
        "schema": "storyboard/v2",
        "segments": [{
            "id": "SEG01", "seconds": cursor,
            "shots": shots,
        }],
    }


class MinimalStoryboardContractTests(unittest.TestCase):
    def test_v2_schema_accepts_id_start_end_only_and_varied_durations(self):
        board = minimal_v2_board((1.3, 18.0, 2.7, 9.4))
        jsonschema.Draft7Validator(V2_SCHEMA).validate(board)
        for seg in board["segments"]:
            for shot in seg["shots"]:
                self.assertEqual(set(shot), {"id", "start", "end"})

    def test_v2_storyboard_checks_without_dance_composition_or_art_direction(self):
        board = minimal_v2_board()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "task/storyboard.json", board)
            manuscript = root / "task/director-manuscript.md"
            manuscript.write_text("# 导演母稿\n\n黄昏天台，主角独舞，情绪由克制逐渐推向释放。\n", encoding="utf-8")
            # No dance-composition.json, no art-direction.json, no capability-decisions.json.
            issues = []
            check_composition.run_contract(None, board, check_composition.Registry({}), [], issues)
            errs = [i for i in issues if i.get("level") == "ERROR"]
            self.assertEqual(errs, [], f"v2 minimal storyboard blocked by composition checker: {errs}")
            res = artifact_compiler.compile_target(root, "dance")
            self.assertEqual(res["status"], "COMPILED", f"v2 compile without dance-composition failed: {res.get('issues')}")

    def test_minimal_dance_resumes_at_prompts_until_design_changes(self):
        import gate
        import project_cli
        import director_intent
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "prompts"})
            write_json(root / "task/storyboard.json", minimal_v2_board((3.5,)))
            self.assertEqual(gate.gate_detect_stage(root, "dance")[0], "design")
            rel = "task/director-manuscript.md"
            self.assertEqual(director_intent.creative_brief(root, "dance")["master"], rel)
            (root / rel).write_text("# test", encoding="utf-8")
            self.assertEqual(gate.gate_detect_stage(root, "dance")[0], "prompts")
            for _ in range(2):
                out = project_cli.advance_stage(root, until="prompts")
                self.assertEqual(out["stop_reason"], "NEEDS_PROMPT_AUTHORING")
                self.assertEqual(project_cli._resume_walk_stage(root, "dance", "prompts"), "prompts")
            self.assertFalse((root / "task/creative_context.json").exists())
            (root / rel).write_text("# changed", encoding="utf-8")
            self.assertEqual(project_cli._resume_walk_stage(root, "dance", "prompts"), "design")

    def test_capability_verify_does_not_require_decision_json_or_reasons(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "project.json", {"engine": "tela", "scenes": []})
            self.assertEqual(capability_decision.verify(root), [])
            # Even an AI-authored decisions file with free choices and no reasons must not gate.
            write_json(root / "task/capability-decisions.json", {
                "jobs": {"J01": {"axes": {"FL2VA": {"choice": "not_applicable"}}}}
            })
            self.assertEqual(capability_decision.verify(root), [])


class ShotFirstTimelineTests(unittest.TestCase):
    def test_continuous_18s_shot_stays_one_director_shot(self):
        board = minimal_v2_board((18.0,))
        jobs = dance_jobs.jobs_for_storyboard(board)
        seg = board["segments"][0]
        shot_ids = [s["id"] for s in seg["shots"]]
        self.assertEqual(shot_ids, ["SEG01-SH01"])
        self.assertEqual(seg["shots"][0]["start"], 0.0)
        self.assertEqual(seg["shots"][0]["end"], 18.0)
        # One Job covering one continuous shot, not split into 5s shots.
        self.assertEqual(len(jobs), 1, f"continuous 18s shot split into jobs: {jobs}")
        self.assertAlmostEqual(float(jobs[0]["seconds"]), 18.0, places=4)

    def test_multicut_cuts_survive_jobs_and_compile_and_window_policy_change(self):
        durations = (1.5, 3.2, 2.4, 4.1, 6.8)
        board = minimal_v2_board(durations)
        cuts = [(s["start"], s["end"]) for s in board["segments"][0]["shots"]]
        jobs_a = dance_jobs.jobs_for_storyboard(copy.deepcopy(board))
        self.assertEqual(len(board["segments"][0]["shots"]), 5)
        for s, want in zip(board["segments"][0]["shots"], cuts):
            self.assertEqual((s["start"], s["end"]), want)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "task/storyboard.json", board)
            (root / "task/director-manuscript.md").write_text("# 母稿\n多切镜头练习。", encoding="utf-8")
            res = artifact_compiler.compile_target(root, "dance")
            self.assertEqual(res["status"], "COMPILED", res.get("issues"))
            after = json.loads((root / "task/storyboard.json").read_text(encoding="utf-8"))
            self.assertEqual([(s["start"], s["end"]) for s in after["segments"][0]["shots"]], cuts)
            self.assertEqual(len(after["segments"][0]["shots"]), 5)

    def test_explicit_18s_single_pass_allowed_by_engine_and_over_limit_rejected(self):
        policy = {"tela_transport": "cli",
                  "tela_serve_args": ["--window-frames", "445", "--window-rope", "global"]}
        ok_scenes = [{"id": "SH1", "seconds": 18.0, "render_strategy": "single_pass"}]
        self.assertEqual(runner_main.tela_single_pass_problems(policy, ok_scenes, 24), [])
        over_scenes = [{"id": "SH1", "seconds": 30.0, "render_strategy": "single_pass"}]
        probs = runner_main.tela_single_pass_problems(
            {"tela_transport": "cli",
             "tela_serve_args": ["--window-frames", "725", "--window-rope", "global"]},
            over_scenes, 24)
        self.assertTrue(probs, "30s single_pass must exceed engine 651-frame sampling boundary")


class PromptIntegrityTests(unittest.TestCase):
    def test_drama_compile_preserves_prompt_file_and_prose_semantics(self):
        prose = ("赤足少女穿过雨后霓虹小巷，积水倒映破碎灯牌，她收紧外套领口，"
                 "在转角突然停下，侧耳倾听远处模糊的海浪声。")
        body = f"[Shot 1]\n{prose}\n"
        prompt_md = "## H3 BODY\n\n" + body + "\n"
        plan = {
            "schema_version": "drama-director-plan/v2",
            "scenes": [{
                "scene_id": "SC01",
                "shots": [{"shot_id": "SC01-SH01"}],
                "jobs": [{
                    "job_id": "JOB-01", "shot_refs": ["SC01-SH01"], "duration_seconds": 18,
                    "h3_mode": "T2VA", "scene_time_range": [0, 18], "continuity_mode": "scene_opening",
                }],
            }],
            "dialogue_lines": [],
            "voice_profiles": [],
        }
        scene = {"id": "JOB-01", "seconds": 18}
        job = plan["scenes"][0]["jobs"][0]
        compiled = drama_binding.compile_prompt_body(
            body, scene=scene, job=job, rows=[], lines_map={}, profiles={})
        self.assertIn(prose, compiled)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "task/drama/drama-plan.json", plan)
            (root / "task/director-manuscript.md").write_text("# 母稿\n雨夜独行。", encoding="utf-8")
            pfile = root / "prompts/job01.md"
            pfile.parent.mkdir(parents=True)
            pfile.write_text(prompt_md, encoding="utf-8")
            before = pfile.read_bytes()
            res = artifact_compiler.compile_target(root, "drama", include_prompts=True)
            self.assertEqual(res["status"], "COMPILED", res.get("issues"))
            self.assertEqual(pfile.read_bytes(), before, "compiler overwrote author prompt source file")

    def test_windowed_prompt_compilation_repeats_context_without_forcing_new_actions(self):
        prompt = "[Shot 1]\n" + ("一名舞者在空荡的旧仓库里连续完成一段缓慢而绵长的现代舞长镜头，" * 4)
        for frames in (124, 243):
            plan_doc = tw.plan(seconds=18.0, fps=24, render_strategy="windowed_long_video",
                               frames=frames, overlap=22)
            out = tw.compile_window_prompts(prompt, plan_doc, fps=24)
            block_texts = [b.strip() for b in out["prompt"].split("||")]
            self.assertEqual(len(block_texts), plan_doc["expected_windows"])
            for body in block_texts:
                self.assertIn("一名舞者在空荡的旧仓库里", body)


class DramaMinimalExecutionTests(unittest.TestCase):
    def test_multi_shot_job_and_omitted_continuity_mode_are_allowed(self):
        plan = {
            "schema_version": "drama-director-plan/v2",
            "scenes": [{
                "scene_id": "SC01",
                "shots": [{"shot_id": "SH-A"}, {"shot_id": "SH-B"}],
                "jobs": [{
                    "job_id": "JOB-01", "shot_refs": ["SH-A", "SH-B"],
                    "duration_seconds": 18, "h3_mode": "T2VA", "scene_time_range": [0, 18],
                }],
            }],
            "dialogue_lines": [],
            "voice_profiles": [],
        }
        self.assertEqual(drama_timeline.timeline_errors(plan), [])
        self.assertEqual(drama_state.state_errors(plan["scenes"][0]), [])

    def test_hard_cut_does_not_require_state_media_carrier(self):
        job = {"id": "SH2", "shot_id": "SH2", "entry_preparation": None}
        boundary = {"kind": "hard_cut", "transition_kind": "hard_cut", "type": "cut"}
        cfg = {}
        req = entry_preparation.seam_requirement(job, boundary, cfg, previous_id="SH1", prior_ids=["SH1"])
        self.assertNotEqual(req.get("level"), "state", f"hard cut forced state input: {req}")


class AssetOnDemandTests(unittest.TestCase):
    def test_scene_views_not_defaulted_and_reverse_not_default_authorized(self):
        self.assertFalse(asset_requirements.production_authorized_by_default("scene_environment", "reverse"))
        self.assertFalse(asset_requirements.production_authorized_by_default("scene_environment", "master"))

    def test_declared_scene_views_project_only_requested_views(self):
        plan = {
            "scenes": [
                {"scene_id": "S_NO_VIEWS",
                 "shots": [{"shot_id": "A"}, {"shot_id": "B"}],
                 "jobs": [{"job_id": "J1", "shot_refs": ["A", "B"], "duration_seconds": 10}]},
                {"scene_id": "S_WITH_VIEWS",
                 "shots": [{"shot_id": "C", "scene_views": ["master", "reverse"]}],
                 "jobs": [{"job_id": "J2", "shot_refs": ["C"], "duration_seconds": 6}]},
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = asset_requirements.derive_requirements(root, plan)
        reqs = doc.get("requirements") if isinstance(doc, dict) else None
        if reqs is None and isinstance(doc, dict):
            reqs = doc.get("items") or doc.get("rows") or []
        rows = reqs if isinstance(reqs, list) else list(reqs.values())
        scene_reqs = [r for r in rows if r.get("kind") == "scene_environment"]
        no_views = [r for r in scene_reqs if "S_NO_VIEWS" in json.dumps(r)]
        self.assertEqual(no_views, [], f"undeclared scene_views produced environment requirements: {no_views}")
        with_views_ids = [r.get("requirement_id") or r.get("id") for r in scene_reqs if "S_WITH_VIEWS" in json.dumps(r)]
        self.assertTrue(any("master" in str(x) for x in with_views_ids), with_views_ids)
        self.assertTrue(any("reverse" in str(x) for x in with_views_ids), with_views_ids)


class FullContextAndManuscriptTests(unittest.TestCase):
    def test_dance_writing_context_returns_full_manuscript_and_neighbor_prompt_texts(self):
        board = {
            "schema": "storyboard/v2", "title": "ctx",
            "segments": [
                {"id": "SEG01", "kind": "dance", "seconds": 10,
                 "shots": [{"id": "SH1", "start": 0, "end": 10}]},
                {"id": "SEG02", "kind": "dance", "seconds": 10,
                 "shots": [{"id": "SH2", "start": 0, "end": 10}]},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "task/storyboard.json", board)
            manuscript_text = "# 导演母稿\n\n整片关于孤独与爆发，雨夜旧站台。镜头 SH2 强调逆光剪影。\n"
            (root / "task/director-manuscript.md").write_text(manuscript_text, encoding="utf-8")
            jobs = dance_jobs.jobs_for_storyboard(board)
            self.assertGreaterEqual(len(jobs), 2, f"expected >=2 jobs, got {len(jobs)}")
            second = jobs[1]
            pf0 = jobs[0]["prompt_file"]
            (root / pf0).parent.mkdir(parents=True, exist_ok=True)
            p1_text = "## H3 BODY\n\n[Shot 1]\n雨夜站台上舞者甩开湿透的长发，水花四溅。\n"
            (root / pf0).write_text(p1_text, encoding="utf-8")
            ctx = ka.writing_context(root, "dance", job_id=second["id"])
            self.assertIsInstance(ctx, dict)
            issues = ctx.get("issues") or []
            self.assertFalse(any("E_DANCE_COMPOSITION" in json.dumps(i, ensure_ascii=False) for i in issues),
                             f"context required dance-composition.json: {issues}")
            self.assertEqual(ctx["director_manuscript"]["text"].strip(), manuscript_text.strip())
            prev_items = (ctx.get("adjacent_prompts") or {}).get("previous") or []
            self.assertTrue(prev_items, f"missing adjacent previous context: {list(ctx.keys())}")
            self.assertIn("水花四溅", prev_items[0].get("prompt_text") or "")
            for item in (ctx.get("adjacent_prompts") or {}).get("next") or []:
                self.assertFalse(item.get("prompt_exists") and not item.get("prompt_text"))


class LauncherContractTests(unittest.TestCase):
    def test_start_gen_supports_serve_only_and_stop_modes(self):
        text = (ROOT / "templates/start_gen.ps1").read_text(encoding="utf-8")
        self.assertIn("serve-only", text)
        self.assertIn("stop", text.lower())
        self.assertNotIn("先在 P1 完成能力确认", text)


class TechnicalIntegrityAndMinimalContractTests(unittest.TestCase):
    """A09：去掉形式门禁后，真实时间轴/官方语法/窗口结构错误仍被捕获；最小合同不重复登记。"""

    def test_real_shot_tag_syntax_errors_still_caught_while_prose_free(self):
        from h3_rules import drama as h3_drama

        class Aud:
            def __init__(self):
                self.codes = []

            def error(self, code, loc, msg):
                self.codes.append(code)

        def codes_for(body):
            aud = Aud()
            h3_drama.audit_shot_syntax(body, {}, 6.0, aud, "prompts/job01.md")
            return aud.codes

        self.assertEqual(codes_for("雨夜小巷，少女停在积水前。"), [])
        self.assertEqual(codes_for("[Shot 1]\n停步。\n[Shot 2] At 00:03.000\n特写。"), [])
        self.assertIn("E_SHOT_SEQUENCE", codes_for("[Shot 2] At 00:01.000\n切。"))
        self.assertIn("E_SHOT_FIRST_TS", codes_for("[Shot 1] At 00:00.000\n开。"))
        self.assertIn("E_SHOT_SYNTAX", codes_for("[Shot 1]\n甲。\n[Shot 2]\n乙。"))
        self.assertIn("E_SHOT_BEYOND", codes_for("[Shot 1]\n甲。\n[Shot 2] At 00:09.000\n乙。"))
        self.assertIn("E_SHOT_ORDER", codes_for("[Shot 1]\n甲。\n[Shot 2] At 00:05.000\n乙。\n[Shot 3] At 00:02.000\n丙。"))

    def test_real_timeline_overlap_and_order_errors_still_caught(self):
        valid = {"schema": "storyboard/v2", "segments": [{"id": "SEG01", "shots": [
            {"id": "SEG01-SH01", "start": 0, "end": 1.3}, {"id": "SEG01-SH02", "start": 1.3, "end": 19.3}]}]}
        overlap = {"schema": "storyboard/v2", "segments": [{"id": "SEG01", "shots": [
            {"id": "SEG01-SH01", "start": 0, "end": 4}, {"id": "SEG01-SH02", "start": 2, "end": 6}]}]}
        reversed_ = {"schema": "storyboard/v2", "segments": [{"id": "SEG01", "shots": [
            {"id": "SEG01-SH01", "start": 3, "end": 1}]}]}
        for board, expected in ((valid, 0), (overlap, 1), (reversed_, 1)):
            issues = []
            check_composition.run_contract(None, board, check_composition.Registry({}), [], issues)
            self.assertEqual(len(issues), expected, board)
        zero_dur = {"scenes": [{"scene_id": "SC01", "shots": [], "jobs": [{"job_id": "J1", "duration_seconds": 0}]}]}
        self.assertTrue(drama_timeline.timeline_errors(zero_dur))

    def test_drama_minimal_plan_without_duplicate_shots_array_and_partial_timeline(self):
        schema = json.loads((ROOT / "schemas/drama-plan-v2.schema.json").read_text(encoding="utf-8"))
        plan = {"schema_version": "drama-director-plan/v2", "scenes": [{
            "scene_id": "SC01",
            "jobs": [{"job_id": "J01", "shot_refs": ["SC01-SH01"], "duration_seconds": 6,
                      "timeline": {"camera_events": [{"event_id": "C1", "mode": "moving", "start": 0, "end": 3}]}}],
        }]}
        jsonschema.Draft7Validator(schema).validate(plan)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "task/drama/drama-plan.json", plan)
            (root / "task/director-manuscript.md").write_text("# 母稿\n镜头缓慢推进。", encoding="utf-8")
            res = artifact_compiler.compile_target(root, "drama", include_prompts=False)
            self.assertEqual(res["status"], "COMPILED", res.get("issues"))
            self.assertTrue((root / "task/generation/contexts/J01.json").is_file())

    def test_dance_segment_seconds_derived_when_omitted(self):
        board = {"schema": "storyboard/v2", "segments": [{"id": "SEG01", "shots": [
            {"id": "SEG01-SH01", "start": 0, "end": 8}]}]}
        jsonschema.Draft7Validator(V2_SCHEMA).validate(board)
        jobs = dance_jobs.jobs_for_storyboard(board)
        self.assertAlmostEqual(jobs[0]["seconds"], 8.0)

    def test_window_precompiled_delimiter_still_rejected(self):
        plan = tw.plan(seconds=12.0, fps=24, render_strategy="windowed_long_video", frames=243, overlap=22)
        with self.assertRaises(ValueError):
            tw.compile_window_prompts("已写好的窗口||重复内容", plan, fps=24)

    def test_v2_accepts_optional_asset_request_fields_but_rejects_art_fields(self):
        base = {"schema": "storyboard/v2", "segments": [{"id": "SEG01", "shots": [
            {"id": "SEG01-SH01", "start": 0, "end": 8}]}]}
        jsonschema.Draft202012Validator(V2_SCHEMA).validate(base)
        with_optional = json.loads(json.dumps(base))
        panel = {"shot_id": "SEG01-SH01", "time_start": 0, "time_end": 4, "shot_size": "full",
                 "camera_position": "正面稍低", "blocking": "两人相距一步",
                 "camera_movement": {"type": "static", "direction": "fixed", "path": "none",
                                     "end_framing": "same"},
                 "characters": [{"label": "A", "position": "left", "orientation": "right",
                                 "action": "抬手"}],
                 "action": "抬手", "continuity": "同一舞台"}
        with_optional["lineart_keyframes"] = [{
            "id": "K1", "shot_id": "SEG01-SH01", "purpose": "复杂调度",
            "why_text_insufficient": "多人交错遮挡难以用文字说清", "subject": "双人", "scene": "舞台",
            "panels": [dict(panel), dict(panel, time_start=4, time_end=8)]}]
        with_optional["segments"][0]["action_previsualization"] = {"status": "not_required"}
        with_optional["segments"][0]["shots"][0]["motion_refs"] = ["M1"]
        jsonschema.Draft202012Validator(V2_SCHEMA).validate(with_optional)
        with_job = json.loads(json.dumps(base))
        with_job["segments"][0]["jobs"] = [{"id": "SEG01-J01", "shots": ["SEG01-SH01"],
            "action_previsualization": {"status": "not_required"}}]
        jsonschema.Draft202012Validator(V2_SCHEMA).validate(with_job)
        with_art = json.loads(json.dumps(base))
        with_art["segments"][0]["shots"][0]["start_state"] = "站在舞台中央"
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.Draft202012Validator(V2_SCHEMA).validate(with_art)
        with_camera = json.loads(json.dumps(base))
        with_camera["segments"][0]["shots"][0]["camera"] = {"shot_size": "full"}
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.Draft202012Validator(V2_SCHEMA).validate(with_camera)


class DeclaredReferenceDependencyTests(unittest.TestCase):
    """§6 边界：设计/提示词阶段身份图缺口不阻断；已声明的引用依赖在 build/preflight 必须真实绑定。"""

    def _project(self, root: Path, body: str, mode: str = "T2VA"):
        plan = {
            "schema_version": "drama-director-plan/v2",
            "scenes": [{
                "scene_id": "SC01",
                "shots": [{"shot_id": "SC01-SH01", "scene_start": 0, "scene_end": 18,
                           "composition": {"shot_size": "medium", "frame_subjects": ["CHAR-A"]}}],
                "jobs": [{"job_id": "JOB-01", "shot_refs": ["SC01-SH01"], "duration_seconds": 18,
                          "h3_mode": mode, "scene_time_range": [0, 18]}],
            }],
            "dialogue_lines": [], "voice_profiles": [],
        }
        write_json(root / "task/drama/drama-plan.json", plan)
        (root / "task/director-manuscript.md").write_text("# 母稿\n雨夜独行。", encoding="utf-8")
        pfile = root / "prompts/job01.md"
        pfile.parent.mkdir(parents=True, exist_ok=True)
        pfile.write_text(body, encoding="utf-8")

    def test_text_only_prompt_with_identity_gap_passes_prompts_and_build(self):
        import gate
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._project(root, "## H3 BODY\n\n雨夜小巷，少女收起伞抬头。\n")
            res = artifact_compiler.compile_target(root, "drama", include_prompts=True)
            self.assertEqual(res["status"], "COMPILED", res.get("issues"))
            self.assertEqual(gate.check_stage(root, "prompts", route="drama")["status"], "PASS")
            self.assertEqual(gate.bound_media_issues(root, "drama", "build"), [])

    def test_prompt_referencing_unbound_picture_blocks_at_build_not_at_prompts(self):
        import gate
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._project(root, "## H3 BODY\n\n<Picture 1> 中的少女走入雨巷。\n")
            res = artifact_compiler.compile_target(root, "drama", include_prompts=True)
            self.assertEqual(res["status"], "COMPILED", res.get("issues"))
            # Prompt authoring stays non-blocking; the real dependency is enforced before generation.
            self.assertEqual(gate.check_stage(root, "prompts", route="drama")["status"], "PASS")
            for stage in ("build", "preflight"):
                issues = gate.bound_media_issues(root, "drama", stage)
                self.assertTrue(any(i["code"] == "E_BOUND_MEDIA_MISSING" for i in issues), issues)
                self.assertTrue(any("<Picture 1>" in i["reason"] for i in issues), issues)

    def test_i2va_without_first_frame_blocks_at_build(self):
        import gate
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._project(root, "## H3 BODY\n\n她抬头望向屋檐。\n", mode="I2VA")
            issues = gate.bound_media_issues(root, "drama", "build")
            self.assertTrue(any(i["code"] == "E_BOUND_MEDIA_MISSING" and "first_frame" in i["reason"]
                                for i in issues), issues)


if __name__ == "__main__":
    unittest.main()
