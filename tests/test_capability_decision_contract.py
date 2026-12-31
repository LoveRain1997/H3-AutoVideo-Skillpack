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


if __name__ == "__main__":
    unittest.main()
