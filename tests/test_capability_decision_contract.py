"""Offline contract tests for review host-key readiness, registered-reading
refresh, capability decision templates/infeasible diagnostics, and decision
sync validation.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import asset_resolver  # noqa: E402
import review_coverage  # noqa: E402
import validate_extra_model_paths as vmp  # noqa: E402


class DecisionDiagnosticsTests(unittest.TestCase):
    def test_review_host_missing_or_invalid_key_cannot_enroll(self):
        import review_receipt as rr
        from unittest.mock import patch
        with patch.object(rr, "_host_review_key", side_effect=FileNotFoundError):
            self.assertIn(rr.host_readiness()["state"], ("NO_KEY", "NO_VERIFIER"))
        with patch.object(rr, "_host_review_key", return_value="not-hex"):
            self.assertIn(rr.host_readiness()["state"], ("INVALID_KEY", "NO_VERIFIER"))

    def test_refresh_registered_changes_once(self):
        import reading_receipt as rr
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            receipt = root / rr.RECEIPT_REL
            receipt.parent.mkdir(parents=True)
            rel = "skills/drama-director/SKILL.md"
            data, lines = rr._normalized(rr.REPO / rel)
            identity = rr._identity("drama", "drama")
            stale = {"files": [{"path": rel, "sha256": "old"}]}
            current = {"files": [{"path": rel, "sha256": rr._sha(data), "total_lines": lines}]}
            receipt.write_text(json.dumps(dict(identity, stages={"intake": stale, "design": stale})))
            with patch.object(rr, "stage_record", return_value=current):
                doc = rr.open_changed(root, "drama", "drama", "design")
                self.assertEqual(len(doc["readings"]), 1)
                self.assertEqual(set(doc["changed_stages"]), {"intake","design"})
                with patch.object(rr, "_atomic_write") as write:
                    self.assertFalse(rr.open_changed(root, "drama", "drama", "design")["readings"])
                    write.assert_not_called()

    def test_template_without_discovery_facts_is_blank(self):
        import capability_decision as cd
        inv = {"jobs": {"A": {"strategy_review": {"required_comparisons": {"model": ["m1", "m2"]}}}}}
        axes = cd.decision_template(inv)["jobs"]["A"]
        self.assertEqual(set(axes), set(cd.AXES))
        self.assertTrue(all(not x["reason"] and x["choice"] is None for x in axes.values()))
        self.assertEqual(axes["model"]["comparisons"], {"m1": "", "m2": ""})

    def test_template_prefills_discovery_facts_but_not_creative_axes(self):
        import capability_decision as cd
        inv = {"jobs": {"A": {
            "expected": {"workflow": "wf", "model": "workflow_native", "sampling": "native"},
            "strategy_review": {"required_comparisons": {"model": ["m1"]}},
            "lora_review": {"state": "observed", "active": [
                {"file": "style.safetensors", "provider_default_acceleration": False}]},
            "ref_files": [],
            "audio_file": None,
            "audio_strategy": "native_av",
            "continuity_mode": "scene_opening",
            "continuity_review": None,
            "execution_conditions": {},
        }}}
        axes = cd.decision_template(inv)["jobs"]["A"]
        self.assertEqual(axes["workflow"]["choice"], "wf")
        # Model/sampling/LoRA are adaptation decisions; discovery facts alone
        # must not pre-answer them or make a single default look confirmed.
        self.assertIsNone(axes["model"]["choice"])
        self.assertEqual(axes["model"]["reason"], "")
        self.assertIsNone(axes["sampling"]["choice"])
        self.assertEqual(axes["sampling"]["reason"], "")
        self.assertIsNone(axes["lora"]["choice"])
        self.assertEqual(axes["lora"]["reason"], "")
        self.assertEqual(axes["references"]["choice"], "not_applicable")
        self.assertEqual(axes["audio"]["choice"], "not_applicable")
        self.assertEqual(axes["continuity"]["choice"], "not_applicable")
        self.assertIsNone(axes["postprocess"]["choice"])
        self.assertTrue(all(axes[a]["reason"] for a in (
            "workflow", "references", "audio", "continuity")))
        self.assertEqual(axes["model"]["comparisons"], {"m1": ""})

    def test_legacy_creative_context_cannot_skip_dance_music_evidence(self):
        import check_deliverables as cdel
        import dance_singing as ds
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "task").mkdir()
            legacy = {"schema_version": "creative-context/v1", "route": "dance",
                      "task_type": "full_music_mv", "materials": {},
                      "participation": {"audio": {"participation": "performance"}}}
            (root / "task/creative_context.json").write_text(
                json.dumps(legacy, ensure_ascii=False), encoding="utf-8")
            ctx = cdel.check_route(root, cdel.load_json(cdel.CONTRACT), "dance", "design",
                                   None, cdel.Result())
            context = (ctx.get("context_result") or {}).get("context")
            self.assertIsNotNone(context, "legacy creative_context must be resolved like v2")
            codes = {row[1] for row in ds.design_inputs(root, context, ctx.get("task_type"))}
            self.assertIn("E_DANCE_MUSIC_SOURCE", codes)

    def test_provider_default_acceleration_lora_is_auto_retained(self):
        import capability_decision as cd
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pika = ("pika_h3_flex_ref2va_v1_bf16.safetensors", 1.0, None)
            turbo = ("minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors",
                     1.0000000000000002, None)
            self.assertEqual(cd._lora_errors(root, [pika], "tela", decision_only=True), [])
            self.assertEqual(cd._lora_errors(root, [turbo], "comfyui", decision_only=True), [])
            # Changed strength is no longer the Provider default -> creative/effect approval required.
            changed = cd._lora_errors(
                root, [("pika_h3_flex_ref2va_v1_bf16.safetensors", 0.8, None)],
                "tela", decision_only=True)
            self.assertTrue(any(e.startswith("E_LORA_NOT_APPROVED:") for e in changed), changed)
            # DANCE / beat-slider are creative-task LoRAs even when required=false in defaults.
            creative = cd._lora_errors(
                root, [("DANCE-minimax-h3.safetensors", 0.65, None)],
                "comfyui", decision_only=True)
            self.assertTrue(any(e.startswith("E_LORA_NOT_APPROVED:") for e in creative), creative)
        inv = {"jobs": {"A": {
            "strategy_review": {"required_comparisons": {}},
            "lora_review": {"state": "observed", "authorization_errors": [], "active": [
                {"file": "pika_h3_flex_ref2va_v1_bf16.safetensors", "provider_default_acceleration": True}]},
        }}}
        axes = cd.decision_template(inv)["jobs"]["A"]
        self.assertEqual(axes["lora"]["choice"], "retain")
        self.assertIn("Provider", axes["lora"]["reason"])

    def test_provider_default_sampling_compatibility_is_validated(self):
        import capability_decision as cd
        import effective_job as ej
        pika = "pika_h3_flex_ref2va_v1_bf16.safetensors:1.0:fold"
        graph = {"1": {"class_type": "TelaVideo", "inputs": {
            "sampler": "lcm", "steps": 6, "cfg": 1.0, "lora": [pika]}}}
        self.assertEqual(ej.tela_profile_errors(None, graph), [])
        graph["1"]["inputs"]["steps"] = 8
        self.assertTrue(any(e.startswith("E_LORA_PROVIDER_SAMPLING_MISMATCH:")
                            for e in ej.tela_profile_errors(None, graph)))
        graph["1"]["inputs"].update({"steps": 6, "sampler": "euler"})
        self.assertTrue(any(e.startswith("E_LORA_PROVIDER_SAMPLER_MISMATCH:")
                            for e in ej.tela_profile_errors(None, graph)))
        graph["1"]["inputs"].update({"sampler": "lcm", "lora": [
            pika, "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors:1.0:fold"]})
        self.assertTrue(any(e.startswith("E_LORA_PROVIDER_INCOMPATIBLE:")
                            for e in ej.tela_profile_errors(None, graph)))

    def test_preflight_stage_consumes_capability_gate(self):
        import gate
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "project.json").write_text("{}", encoding="utf-8")
            with patch.object(gate, "_gate_contract_check",
                              return_value=("PASS", [], [], {})), \
                    patch.object(gate, "_gate_format_check",
                                 return_value=("PASS", [], [])), \
                    patch("check_deliverables.check_compiled_inputs", return_value=None), \
                    patch.object(gate, "capability_gate",
                                 return_value=["J1: E_LORA_NOT_APPROVED: actual loader style.safetensors"]):
                result = gate._evaluate_stage(root, "dance", "preflight", False, "full_music_mv")
        self.assertEqual(result["status"], "BLOCKED", result)
        self.assertTrue(any(i.get("code") == "E_CAPABILITY_PREFLIGHT" for i in result["issues"]), result)

    def test_template_leaves_required_continuity_blank(self):
        import capability_decision as cd
        inv = {"jobs": {"A": {
            "continuity_mode": "same_scene_new_angle",
            "continuity_review": {"problems": ["runtime_ref missing"]},
            "strategy_review": {"required_comparisons": {}},
            "execution_conditions": {},
        }}}
        axes = cd.decision_template(inv)["jobs"]["A"]
        self.assertIsNone(axes["continuity"]["choice"])
        self.assertEqual(axes["continuity"]["reason"], "")

    def test_template_prefills_proven_runtime_ref_seam_and_multi_job_merge(self):
        import capability_decision as cd
        seam = {"problems": [],
                "requirement": {"source_job": "S01", "anchor": {"method": "runtime_ref"}}}
        job = {"continuity_mode": "same_scene_new_angle", "continuity_review": seam,
               "strategy_review": {"required_comparisons": {}}, "execution_conditions": {}}
        inv = {"jobs": {"S01": dict(job, continuity_review=None), "S02": job}}
        axes = cd.decision_template(inv)["jobs"]
        self.assertEqual(axes["S02"]["continuity"]["choice"], "use")
        self.assertIn("runtime_ref", axes["S02"]["continuity"]["reason"])
        for jid in ("S01", "S02"):
            self.assertEqual(axes[jid]["postprocess"]["choice"], "use")
            self.assertIn("合并", axes[jid]["postprocess"]["reason"])

    def test_infeasible_identifies_dependency_gap(self):
        from capability_combinations import resolve_rows
        rows = [dict(request_id=k, necessity="hard", selected={"implementation_id": k},
                     capability_id=k, outcome="satisfied", notes=[]) for k in ("route", "audio")]
        impl = {k: dict(capability_id=k, status=dict(executable="ready", policy="allowed",
                                                      technical="native")) for k in ("route", "audio")}
        impl["route"]["requires_capabilities"] = ["audio"]
        result, state, _ = resolve_rows(rows, rows, {"route": {"A", "B"}, "audio": {"A"}}, impl, None)
        self.assertEqual(state, "infeasible")
        self.assertIn("requires audio for ['B']", result[0]["notes"][0])

    def test_sync_submits_filled_decisions_only_when_valid(self):
        """Exercise the real capability_decision.review_errors validator on a minimal fixture."""
        import capability_decision as cd
        import capability_engine as ce
        from unittest.mock import patch
        inv = {"engine": "tela", "jobs": {"JOB-01": {
            "model": {"model_route": "registered_profile", "template_mode": "ref2va"},
            "expected": {},
            "strategy_review": {"required_comparisons": {}},
            "lora_review": {"state": "observed"},
            "continuity_review": {},
        }}}
        doc = {"schema": "capability-request/v1", "requests": [
            {"request_id": "R1", "capability_id": "model.route_selection",
             "necessity": "hard", "scope": {"job_id": "JOB-01"}},
            {"request_id": "R2", "capability_id": "execution.video_generation",
             "necessity": "hard", "scope": {"job_id": "JOB-01"}},
            {"request_id": "R3", "capability_id": "video.h3.ref2va",
             "necessity": "hard", "scope": {"job_id": "JOB-01"}},
        ]}
        resolution = {"requests": [{"request_id": rid, "outcome": "satisfied"} for rid in ("R1", "R2", "R3")],
                      "summary": {"hard_blocked": False, "satisfied": 3}, "diagnosis": []}
        decisions = {"schema": "capability-decisions/v1", "discovery_sha256": cd.digest(inv),
                     "jobs": {"JOB-01": {axis: {"choice": "retain", "reason": "fixture review"}
                                         for axis in cd.AXES}}}
        self.assertEqual(cd.review_errors(inv, decisions, doc, resolution), [])
        stale = json.loads(json.dumps(decisions))
        stale["discovery_sha256"] = "0" * 64
        wrong_schema = json.loads(json.dumps(decisions))
        wrong_schema["schema"] = "capability-decisions/v0"
        bad_axis = json.loads(json.dumps(decisions))
        bad_axis["jobs"]["JOB-01"]["lora"]["choice"] = "maybe"

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / cd.REQUEST).parent.mkdir(parents=True, exist_ok=True)
            (root / cd.REQUEST).write_text(json.dumps(doc), encoding="utf8")

            def run(payload):
                filled = root / "filled.json"
                filled.write_text(json.dumps(payload), encoding="utf8")
                with patch.object(ce, "load_catalog", return_value={}), \
                        patch("jsonschema.validate"), \
                        patch.object(cd, "discover", return_value=inv), \
                        patch.object(cd, "resolve_project", return_value=resolution), \
                        patch.object(cd, "verify", return_value=[]):
                    return ce.sync(root, decisions_from=filled)

            ok = run(decisions)
            self.assertEqual(ok["status"], "PASS", ok)
            self.assertIn(cd.DECISIONS, ok["updated"])
            accepted = (root / cd.DECISIONS).read_bytes()
            self.assertEqual(json.loads(accepted), decisions)

            for payload, code in ((stale, "E_CAPABILITY_DECISION_STALE"),
                                  (wrong_schema, "E_CAPABILITY_DECISION_STALE"),
                                  (bad_axis, "JOB-01/lora: E_CAPABILITY_DISPOSITION_MISSING")):
                with self.subTest(code=code):
                    blocked = run(payload)
                    self.assertEqual(blocked["status"], "BLOCKED")
                    self.assertIn(code, " | ".join(blocked["issues"]))
                    self.assertEqual((root / cd.DECISIONS).read_bytes(), accepted)

class ContinuityLimitSourceTests(unittest.TestCase):
    def test_single_take_threshold_comes_from_engine_limits(self):
        import director_capability_match as dcm
        import engine_limits as el
        tela = el.limits_for("tela")
        tela_limit = float(tela.single_pass_seconds)
        self.assertEqual((tela.single_pass_frames, tela_limit), (651, 27.125))
        import tela_window_plan as tw
        self.assertEqual((tw.ordinary_single_pass_frames(), tw.ordinary_single_pass_seconds()),
                         (362, 15.0))
        self.assertGreater(tela_limit, 15)
        snapshot = {"project": {"engine": "tela"},
                    "workflows": [{"label": "a"}, {"label": "b"}]}
        within = dcm.match({"single_unbroken_take": True,
                            "duration_seconds": 14}, snapshot)
        self.assertFalse(within["required"]["generated_continuation"])
        over = dcm.match({"single_unbroken_take": True,
                          "duration_seconds": 16}, snapshot)
        self.assertTrue(over["required"]["generated_continuation"])
        beyond = dcm.match({"single_unbroken_take": True,
                            "duration_seconds": tela_limit + 0.1}, snapshot)
        self.assertTrue(beyond["required"]["generated_continuation"])
        comfy = dcm.match({"single_unbroken_take": True, "duration_seconds": 16},
                          {"project": {"engine": "comfyui"},
                           "workflows": [{"label": "a"}, {"label": "b"}]})
        self.assertTrue(comfy["required"]["generated_continuation"])


def _technical_cf_graph():
    return {
        "92": {"class_type": "SaveVideo", "inputs": {"video": ["11", 0], "filename_prefix": "video/h3"}},
        "11": {"class_type": "CreateVideo", "inputs": {"images": ["10", 0], "fps": 24.0}},
        "10": {"class_type": "KSampler", "inputs": {
            "model": ["20", 0], "positive": ["30", 0], "latent_image": ["40", 0],
            "seed": 1, "steps": 8, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "20": {"class_type": "UNETLoader", "inputs": {"unet_name": "minimax_h3.safetensors", "weight_dtype": "default"}},
        "30": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {
            "prompt": "placeholder", "width": 640, "height": 360, "length": 124, "clip": ["21", 0], "vae": ["22", 0]}},
        "21": {"class_type": "CLIPLoader", "inputs": {"clip_name": "clip.safetensors", "type": "minimax"}},
        "22": {"class_type": "VAELoader", "inputs": {"vae_name": "vae.safetensors"}},
        "40": {"class_type": "EmptyLatentImage", "inputs": {"width": 640, "height": 360, "batch_size": 1}},
    }


def _write_technical_project(root: Path, engine: str, scenes: list[dict], *, mode: str = "dance") -> dict:
    import engine_lock
    import gen_build_config as gen
    root = Path(root)
    (root / "task").mkdir(parents=True, exist_ok=True)
    (root / "prompts").mkdir(parents=True, exist_ok=True)
    for i in range(1, len(scenes) + 1):
        body = f"## H3 BODY\ndetailed_description:\n[Shot 1] Scene {i} cinematic shot with natural motion.\n"
        (root / f"prompts/seg{i:02d}.md").write_text(body, encoding="utf-8")
    cfg = {
        "schema": "build-config/v1", "mode": mode, "engine": engine,
        "skillpack_root": str(ROOT), "engine_lock": engine_lock.build_lock(engine),
        "output": {"width": 640, "height": 360, "megapixels": 0.4, "fps": 24},
        "scenes": {"from": "list", "list": scenes, "prompt_file": "prompts/seg{nn}.md"},
    }
    if engine == "comfyui":
        (root / "source_wf.json").write_text(json.dumps(_technical_cf_graph()), encoding="utf-8")
        cfg["workflows"] = [{"file": "workflow.api.json", "source": "source_wf.json", "expect_output": "92"}]
        cfg["video_workflow"] = "workflow.api.json"
        cfg["video_map"] = {"prompt": {"node": "30", "field": "prompt"}, "video_output": {"node": "92"}}
    else:
        facts = gen.tela_facts()
        cfg["workflows"] = gen.tela_workflows(cfg, facts)
        cfg["video_workflow"] = gen._pick_video_workflow(cfg, cfg["workflows"])
        cfg["video_map"] = gen.tela_video_map(facts)
    (root / "task/build-config.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    return cfg


class TechnicalVerifyAndReceiptTests(unittest.TestCase):
    def test_verify_passes_without_any_capability_bookkeeping_files(self):
        import capability_decision as cd
        bookkeeping = (cd.REQUEST, cd.RESOLUTION, cd.DISCOVERY, cd.DECISIONS)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertEqual(cd.verify(root), [])

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "project.json").write_text(json.dumps({"engine": "comfyui"}), encoding="utf-8")
            self.assertEqual(cd.verify(root), [])
            self.assertFalse((root / "task").exists(), "verify 不得创建 task 目录或能力文件")

        for engine, strategy, seconds in (("comfyui", "single_pass", 5), ("tela", "windowed_long_video", 20),
                                          ("tela", "single_pass", 20)):
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                _write_technical_project(root, engine, [
                    {"id": "SEG01", "shot_id": "SH1", "seconds": seconds, "render_strategy": strategy}])
                self.assertEqual(cd.verify(root), [], f"{engine}/{strategy} minimal technical project must pass")
                for rel in bookkeeping:
                    self.assertFalse((root / rel).exists(), f"verify must not require or create {rel}")

    def test_verify_ignores_empty_reasons_wrong_choices_and_stale_discovery(self):
        import capability_decision as cd
        import capability_engine as ce
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_technical_project(root, "comfyui", [
                {"id": "SEG01", "shot_id": "SH1", "seconds": 5, "render_strategy": "single_pass"}])
            req_doc = {"schema": "capability-request/v1", "requests": [
                {"request_id": "R_PREF", "capability_id": "video.continuity.long_shot", "necessity": "preferred"},
            ]}
            (root / cd.REQUEST).write_text(json.dumps(req_doc), encoding="utf-8")
            cat = ce.load_catalog()
            inv = cd.discover(root, cat)
            res = cd.resolve_project(root, req_doc, cat, inv)

            decisions = {"schema": "capability-decisions/v1", "discovery_sha256": "0" * 64,
                         "jobs": {"SEG01": {axis: {"choice": "not_applicable", "reason": "", "comparisons": {}}
                                            for axis in cd.AXES}}}
            (root / cd.DISCOVERY).write_text('{"stale": "totally different bytes"}', encoding="utf-8")
            (root / cd.RESOLUTION).write_text('{"requests": []}', encoding="utf-8")
            (root / cd.DECISIONS).write_text(json.dumps(decisions, ensure_ascii=False), encoding="utf-8")

            self.assertEqual(cd.verify(root), [],
                             "verify 不得要求 reason/choice、不得比较 Python expected、不得检查 discovery_sha256 或旧文件字节一致性")
            advisory_errors = cd.review_errors(inv, decisions, req_doc, res)
            self.assertNotEqual(advisory_errors, [], "advisory review_errors 仍可用于检查理由/比较覆盖")

    def test_verify_hard_unsupported_vs_preferred_and_real_extend_binding(self):
        import capability_decision as cd
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_technical_project(root, "comfyui", [
                {"id": "SEG01", "shot_id": "SH1", "seconds": 5, "render_strategy": "single_pass"}])
            # post.upscale 在目录中只有 engines=['tela'] 的实现；CF 上显式 hard 不可满足。
            req_doc = {"schema": "capability-request/v1", "requests": [
                {"request_id": "R_UPSCALE", "capability_id": "post.upscale", "necessity": "hard"}]}
            (root / cd.REQUEST).write_text(json.dumps(req_doc), encoding="utf-8")
            errs = cd.verify(root)
            self.assertTrue(any("E_CAPABILITY_HARD_UNSUPPORTED" in e and "post.upscale" in e for e in errs), errs)

            # 同样不支持的能力若标为 preferred，允许回退，不阻断技术可行性检查。
            req_doc["requests"][0]["necessity"] = "preferred"
            (root / cd.REQUEST).write_text(json.dumps(req_doc), encoding="utf-8")
            self.assertEqual(cd.verify(root), [])

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            # 没有任何 capability-*.json 时，跨镜头/非紧邻的 extend_from 仍是真实工程接线错误。
            _write_technical_project(root, "tela", [
                {"id": "SEG01", "shot_id": "SH1", "seconds": 5, "render_strategy": "single_pass"},
                {"id": "SEG02", "shot_id": "SH1", "seconds": 5, "render_strategy": "single_pass"},
                {"id": "SEG03", "shot_id": "SH2", "seconds": 5, "extend_from": "SEG01"}])
            errs = cd.verify(root)
            self.assertTrue(any("invalid same-shot Tela Extend binding" in e for e in errs), errs)
            self.assertFalse(any("E_CONTINUITY_REQUEST_MISSING" in e or "E_CONTINUITY_CAPABILITY_COVERAGE" in e
                                 for e in errs), errs)

    def test_verify_windowed_needs_no_long_shot_request_and_explicit_single_pass_651_cap(self):
        import capability_decision as cd
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_technical_project(root, "tela", [
                {"id": "SEG01", "shot_id": "SH1", "seconds": 20, "render_strategy": "windowed_long_video"}])
            # 显式给一个空的请求清单：windowed 条件可用时，不得因未写 video.continuity.long_shot 请求而阻断。
            (root / cd.REQUEST).write_text(json.dumps({"schema": "capability-request/v1", "requests": []}),
                                           encoding="utf-8")
            self.assertEqual(cd.verify(root), [])

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            # 26s ≈ 629 帧 ≤ 651 引擎硬上限：即使超过 15s 普通窗口，显式 single_pass 也不得阻断。
            _write_technical_project(root, "tela", [
                {"id": "SEG01", "shot_id": "SH1", "seconds": 26, "render_strategy": "single_pass"}])
            self.assertEqual(cd.verify(root), [])

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            # 28s → 677 帧 > 651 引擎单次采样硬上限：真实引擎硬边界不可满足。
            _write_technical_project(root, "tela", [
                {"id": "SEG01", "shot_id": "SH1", "seconds": 28, "render_strategy": "single_pass"}])
            errs = cd.verify(root)
            self.assertTrue(any("651" in e for e in errs), errs)

    def test_check_compiled_and_verify_receipt_enforce_real_graph_wiring_without_decisions(self):
        import capability_decision as cd
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "task").mkdir(parents=True)
            project = {
                "engine": "comfyui", "video_workflow": "workflow.api.json",
                "video_map": {"prompt": {"node": "30", "field": "prompt"}, "video_output": {"node": "92"}},
                "output": {"fps": 24},
                "scenes": [{"id": "SEG01", "seconds": 5, "prompt": "clean prompt",
                            "video_workflow": "workflow.api.json", "render_strategy": "single_pass"}],
            }
            clean_graph = _technical_cf_graph()
            writes = {
                (root / "workflow.api.json").resolve(): json.dumps(clean_graph),
                (root / "project.json").resolve(): json.dumps(project),
            }
            self.assertEqual(cd.check_compiled(root, project, {"workflow.api.json": clean_graph}, writes), [])

            # 输入槽映射错误：节点存在但 field 不存在。
            bad_map = {"prompt": {"node": "30", "field": "not_a_real_input"},
                       "video_output": {"node": "92"}}
            bad_project = json.loads(json.dumps(project))
            bad_project["video_map"] = bad_map
            map_errs = cd.check_compiled(root, bad_project, {"workflow.api.json": clean_graph}, writes)
            self.assertTrue(any("输入槽映射" in e for e in map_errs), map_errs)

            # prompt_rewriters / cf_prompt_errors：即使回执哈希完全匹配也必须被 check_compiled 与 verify_receipt 拦截。
            rewrite_graph = _technical_cf_graph()
            rewrite_graph["77"] = {"class_type": "PromptEnhancer", "inputs": {"prompt": "rewrite me"}}
            rewrite_writes = dict(writes)
            rewrite_writes[(root / "workflow.api.json").resolve()] = json.dumps(rewrite_graph)
            comp_errs = cd.check_compiled(root, project, {"workflow.api.json": rewrite_graph}, rewrite_writes)
            self.assertTrue(any("E_CF_PROMPT_REWRITE" in e for e in comp_errs), comp_errs)

            for path, text in rewrite_writes.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            receipt = cd.make_receipt(root, rewrite_writes, {"workflow.api.json": rewrite_graph})
            (root / cd.RECEIPT).parent.mkdir(parents=True, exist_ok=True)
            (root / cd.RECEIPT).write_text(json.dumps(receipt), encoding="utf-8")
            receipt_errs = cd.verify_receipt(root, "project.json")
            self.assertTrue(any("E_CF_PROMPT_REWRITE" in e for e in receipt_errs),
                            f"verify_receipt 必须做图级接线检查而不只是哈希比对：{receipt_errs}")

            # 恢复干净图与回执后 round-trip 通过。
            for path, text in writes.items():
                path.write_text(text, encoding="utf-8")
            clean_receipt = cd.make_receipt(root, writes, {"workflow.api.json": clean_graph})
            (root / cd.RECEIPT).write_text(json.dumps(clean_receipt), encoding="utf-8")
            self.assertEqual(cd.verify_receipt(root, "project.json"), [])

    def test_verify_receipt_roundtrip_from_real_build_writer(self):
        """Run real templates/build.py main() writer (only external h3av gate subprocess stubbed)."""
        import contextlib
        import io
        import subprocess
        from unittest.mock import patch
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from templates import build
        import capability_decision as cd

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _write_technical_project(root, "comfyui", [
                {"id": "SEG01", "shot_id": "SH1", "seconds": 5, "render_strategy": "single_pass"}])
            # build.py 编译入口接受 general 最小工程（默认只允许 dance/drama/motion_transfer）。
            cfg_path = root / "task/build-config.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["mode"] = "general"
            cfg_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")

            orig_run = subprocess.run

            def run_without_external_gate(cmd, *args, **kwargs):
                text = " ".join(str(x) for x in cmd)
                if "h3av.py" in text and "--preflight-only" in text:
                    # 外部 stage 门禁由 gate/project_cli 测试负责；这里验证 build 自身的编译与收据写入器。
                    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
                return orig_run(cmd, *args, **kwargs)

            buf = io.StringIO()
            with patch.object(sys, "argv", ["build.py", "--project-root", str(root)]), \
                    patch.object(build, "MODES", (*build.MODES, "general")), \
                    patch("subprocess.run", side_effect=run_without_external_gate), \
                    contextlib.redirect_stdout(buf):
                rc = build.main()
            self.assertEqual(rc, 0, buf.getvalue())

            receipt_path = root / cd.RECEIPT
            self.assertTrue(receipt_path.is_file(), "build.py 必须写出执行回执")
            for rel in (cd.REQUEST, cd.RESOLUTION, cd.DISCOVERY, cd.DECISIONS):
                self.assertFalse((root / rel).exists(), f"构建回执不得依赖 {rel}")

            self.assertEqual(cd.verify_receipt(root, "project.json"), [])
            self.assertEqual(cd.verify_receipt(root, str(root / "project.json")), [])
            self.assertEqual(cd.verify(root), [])

            # policy 规则哈希变化不影响运行收据；事后创建/修改 4 个能力 JSON 也不影响。
            with patch.object(cd, "_policy_hash", return_value="f" * 64):
                self.assertEqual(cd.verify_receipt(root, "project.json"), [])
            for rel in (cd.REQUEST, cd.RESOLUTION, cd.DISCOVERY, cd.DECISIONS):
                (root / rel).write_text('{"changed": "bookkeeping only"}', encoding="utf-8")
            self.assertEqual(cd.verify_receipt(root, "project.json"), [])

            # 真实生成输入被改动时必须被回执新鲜度检查捕获。
            for target_rel in ("project.json", "workflow.api.json", "prompts/seg01.md", "task/build-config.json"):
                target = root / target_rel
                original = target.read_bytes()
                try:
                    if target.suffix == ".json":
                        doc = json.loads(original.decode("utf-8"))
                        doc["_tamper_for_test"] = True
                        target.write_text(json.dumps(doc), encoding="utf-8")
                    else:
                        target.write_bytes(original + b"\nchanged prompt\n")
                    errs = cd.verify_receipt(root, "project.json")
                    self.assertTrue(any(target_rel in e and "E_CAPABILITY_EXECUTION_RECEIPT" in e for e in errs),
                                    f"{target_rel} 变更未被 verify_receipt 捕获：{errs}")
                finally:
                    target.write_bytes(original)
                self.assertEqual(cd.verify_receipt(root, "project.json"), [])


if __name__ == "__main__":
    unittest.main()
