"""AI 模型决策层：Profile、model-plan 校验与构建配置合并。

Run with: python -I -X utf8 -B -m unittest discover -s tests -p "test_model_plan.py" -v
"""
from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))
import model_plan as mp  # noqa: E402


def catalog() -> dict:
    return mp.load_catalog(REPO)


def base_plan() -> dict:
    return {
        "schema": "model-plan/v1",
        "engine": "tela",
        "project_default": {
            "profile_id": "h3-ref2va-int8",
            "reason": "全片以人物、服装、场景多参考为主",
        },
        "jobs": {},
    }


class CatalogTests(unittest.TestCase):
    def test_catalog_is_structurally_sound(self):
        self.assertEqual(mp.catalog_errors(catalog()), [])

    def test_all_required_routes_are_registered(self):
        ids = {p["id"] for p in catalog()["profiles"]}
        for pid in ("h3-ref2va-int8", "h3-fl2va-int8",
                    "pih3-1.5-dwd-4step", "pih3-1.5-dwd-2step",
                    "pih3-1.0-dwd-4step", "pih3-1.0-dwd-2step"):
            self.assertIn(pid, ids)

    def test_pih3_is_not_claimed_as_ref2va(self):
        p = mp.profile_map(catalog())["pih3-1.5-dwd-4step"]
        self.assertEqual(p["base_mode"], "FL2VA")
        self.assertEqual(p["capabilities"]["multi_reference_images"], "unsupported")
        self.assertEqual(p["adapter"]["type"], "dwd_adapter")


class PlanValidationTests(unittest.TestCase):
    def test_valid_plan_passes(self):
        plan = base_plan()
        plan["jobs"] = {"S03": {
            "profile_id": "pih3-1.5-dwd-4step",
            "reason": "单主体、首尾姿态明确，适合高速 FL2VA",
            "allow_unverified": True,
        }}
        self.assertEqual(mp.check_plan(plan, catalog()), [])

    def test_unknown_profile_is_rejected(self):
        plan = base_plan()
        plan["project_default"]["profile_id"] = "made-up-route"
        issues = mp.check_plan(plan, catalog())
        self.assertIn("E_MODEL_PLAN_PROFILE_UNKNOWN", {i["code"] for i in issues})

    def test_documented_route_needs_explicit_allow_unverified(self):
        plan = base_plan()
        plan["jobs"] = {"S03": {
            "profile_id": "pih3-1.5-dwd-4step",
            "reason": "试跑 pi-H3",
        }}
        cat = catalog()
        for p in cat["profiles"]:
            if p["id"] == "pih3-1.5-dwd-4step":
                p["engine_support"]["tela"]["status"] = "documented"
        issues = mp.check_plan(plan, cat)
        self.assertIn("E_MODEL_UNVERIFIED", {i["code"] for i in issues})

    def test_hard_requirement_cannot_be_met_by_limited_capability(self):
        plan = base_plan()
        plan["jobs"] = {"S03": {
            "profile_id": "pih3-1.5-dwd-4step",
            "reason": "需要多参考",
            "allow_unverified": True,
            "requirements": {"multi_reference_images": True},
        }}
        issues = mp.check_plan(plan, catalog())
        issue = next(i for i in issues if i["code"] == "E_MODEL_HARD_REQUIREMENT")
        self.assertIn("multi_reference_images", issue["message"])

    def test_engine_unavailable_route_is_rejected(self):
        plan = base_plan()
        plan["jobs"] = {"S03": {
            "profile_id": "pih3-1.0-dwd-2step",
            "reason": "旧路线",
            "allow_unverified": True,
        }}
        cat = catalog()
        for p in cat["profiles"]:
            if p["id"] == "pih3-1.0-dwd-2step":
                p["engine_support"]["tela"]["status"] = "unknown"
        issues = mp.check_plan(plan, cat)
        self.assertIn("E_MODEL_ENGINE_UNAVAILABLE", {i["code"] for i in issues})

    def test_engine_mismatch_is_rejected(self):
        plan = base_plan()
        issues = mp.check_plan(plan, catalog(), engine="comfyui")
        self.assertIn("E_MODEL_PLAN_ENGINE_MISMATCH", {i["code"] for i in issues})

    def test_unknown_job_is_rejected_when_scene_ids_are_known(self):
        plan = base_plan()
        plan["jobs"] = {"S99": {
            "profile_id": "h3-ref2va-int8",
            "reason": "多参考",
        }}
        issues = mp.check_plan(plan, catalog(), scene_ids=["S01", "S02"])
        self.assertIn("E_MODEL_PLAN_JOB_UNKNOWN", {i["code"] for i in issues})

    def test_reason_is_required(self):
        plan = base_plan()
        plan["project_default"].pop("reason")
        issues = mp.check_plan(plan, catalog())
        self.assertIn("E_MODEL_PLAN_REASON", {i["code"] for i in issues})


class ResolveTests(unittest.TestCase):
    def test_pih3_resolves_dwd_adapter_and_4step(self):
        plan = base_plan()
        plan["jobs"] = {"S03": {
            "profile_id": "pih3-1.5-dwd-4step",
            "reason": "单主体、首尾姿态明确，适合高速 FL2VA",
            "allow_unverified": True,
            "bindings": {"first_frame": "runtime_ref:S02:end"},
        }}
        res = mp.resolve_plan(plan, catalog())
        job = res["jobs"]["S03"]
        self.assertEqual(job["model"]["dwd_adapter"],
                         "pi_h3_1_5_4step_dwd_adapter_int8_convrot.safetensors")
        self.assertEqual(job["model"]["checkpoint"],
                         "minimax_h3_fl2va_pruned_int8_convrot.safetensors")
        self.assertEqual(job["sampler"]["steps"], 4)
        self.assertEqual(job["sampler"]["sampler"], "piflow")
        self.assertEqual(job["bindings"]["first_frame"], "runtime_ref:S02:end")

    def test_pih3_1_0_4step_is_kept_as_the_runtime_verified_legacy(self):
        plan = base_plan()
        plan["jobs"] = {"S03": {
            "profile_id": "pih3-1.0-dwd-4step",
            "reason": "已跑通的 1.0 4-step legacy 对照",
            "allow_unverified": True,
        }}
        res = mp.resolve_plan(plan, catalog())
        job = res["jobs"]["S03"]
        self.assertEqual(job["model"]["dwd_adapter"],
                         "pi_h3_4step_dwd_adapter_int8_convrot.safetensors")
        self.assertEqual(job["model"]["checkpoint"],
                         "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors")
        self.assertEqual(job["sampler"]["steps"], 4)

    def test_apply_keeps_handwritten_workflow_and_merges_job_layer(self):
        plan = base_plan()
        plan["jobs"] = {"S03": {
            "profile_id": "pih3-1.5-dwd-4step",
            "reason": "单主体、首尾姿态明确，适合高速 FL2VA",
            "allow_unverified": True,
            "bindings": {"first_frame": "reference/s02_end.png"},
        }}
        cfg = {
            "schema": "build-config/v1",
            "mode": "drama",
            "video_workflow": "workflow.api.json",
            "video_map": {},
            "workflows": [{"file": "workflow.api.json",
                           "set_inputs": {"8": {"filename_prefix": "keep/me"}}}],
            "parameters": {"schema_version": "parameter-ledger/v1", "jobs": {}},
            "scenes": {"overrides": {}},
        }
        before = copy.deepcopy(cfg)
        merged = mp.apply_to_build_config(cfg, mp.resolve_plan(plan, catalog()))
        self.assertEqual(merged["workflows"], before["workflows"])
        self.assertNotIn("defaults", merged["parameters"])
        self.assertEqual(merged["parameters"]["project"]["model"]["checkpoint"], mp.resolve_plan(plan, catalog())["project_default"]["model"]["checkpoint"])
        job = merged["parameters"]["jobs"]["S03"]
        self.assertEqual(job["model"]["dwd_adapter"],
                         "pi_h3_1_5_4step_dwd_adapter_int8_convrot.safetensors")
        self.assertEqual(job["sampler"]["steps"], 4)
        self.assertEqual(job["loras"], [])
        self.assertEqual(merged["scenes"]["overrides"]["S03"]["first_frame"],
                         "reference/s02_end.png")

    def test_candidates_filter_hard_requirements_and_evidence(self):
        rows = mp.candidate_profiles(
            catalog(), "tela", {"multi_reference_images": True})
        ids = {r["id"] for r in rows}
        self.assertIn("h3-ref2va-int8", ids)
        self.assertNotIn("pih3-1.5-dwd-4step", ids)
        # Tela 上 runtime_verified 的路线默认就进候选，不需要 allow unverified
        rows2 = mp.candidate_profiles(catalog(), "tela", include_unverified=True)
        self.assertIn("pih3-1.5-dwd-4step", {r["id"] for r in rows2})


if __name__ == "__main__":
    unittest.main()
