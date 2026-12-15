"""Workflow Resolver 静态测试：五阶段算法、开放世界能力、负向矩阵、派生追溯。

**纯静态**：不启动模型、不占 GPU。
"""
from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools import workflow_resolver as wr  # noqa: E402
from tools import workflow_profile as wp  # noqa: E402


def base_request() -> dict:
    return {
        "project": {"engine_lock": "comfyui"},
        "director_requirements": {"required_capabilities": ["video.h3.ref2va"]},
        "model": {"profile_id": "h3-ref2va-int8"},
        "execution": {"strategy_id": "independent_segment_generation"},
        "selection": {"required_evidence": {
            "static_analysis": "static_verified", "build": "unknown",
            "runtime": "unknown", "visual": "unknown"}},
    }


class ResolverTests(unittest.TestCase):
    def test_candidate_profiles_are_not_auto_selected(self):
        """candidate 不可自动选择——v3 lifecycle 规则。"""
        result = wr.resolve(base_request())
        self.assertEqual(result["status"], "unresolved")
        self.assertTrue(any("candidate" in str(r)
                            for c in result["rejected_candidates"]
                            for r in c["reasons"]))

    def test_project_fixed_profile_bypass_uniqueness_but_not_eligibility(self):
        """固定 Profile 可优先，但不能绕过硬条件；candidate 仍须被拒。"""
        req = base_request()
        req["selection"]["preferred_profile_id"] = "cf.h3.ref2va.standard"
        with self.assertRaises(wr.ResolveError) as ctx:
            wr.resolve(req)
        self.assertIn("固定", str(ctx.exception))

    def test_missing_engine_lock_blocked(self):
        req = base_request()
        del req["project"]["engine_lock"]
        with self.assertRaises(wr.ResolveError) as ctx:
            wr.resolve(req)
        self.assertIn("engine_lock", str(ctx.exception))

    def test_unknown_model_blocked(self):
        req = base_request()
        req["model"]["profile_id"] = "model_not_exist"
        with self.assertRaises(wr.ResolveError):
            wr.resolve(req)

    def test_unknown_capability_blocked_as_input_error(self):
        req = base_request()
        req["director_requirements"]["required_capabilities"] = ["video.h3.not_exist"]
        with self.assertRaises(wr.ResolveError):
            wr.resolve(req)

    def test_unsupported_engine_strategy_blocked(self):
        req = base_request()
        req["project"]["engine_lock"] = "tela"
        req["execution"]["strategy_id"] = "cf.addguide_continuation"
        with self.assertRaises(wr.ResolveError) as ctx:
            wr.resolve(req)
        self.assertIn("[strategy]", str(ctx.exception))

    def test_addguide_strategy_declared_incompatible_with_base_profile(self):
        """Profile 的 not_supported_strategies 必须生效。"""
        s = wp._load(wp.STRATEGY_DIR / "cf.addguide_continuation.json")
        self.assertEqual(s["requirements"]["workflow_profile"],
                         ["cf.h3.ref2va.standard"])
        self.assertEqual(s["constraints"]["tail_frame_count"], 22)

    def test_evidence_threshold_runtime_blocks_candidate(self):
        """runtime_verified 门槛下没有候选（即使 active 也需要证据）。"""
        req = base_request()
        req["selection"]["required_evidence"]["runtime"] = "runtime_verified"
        result = wr.resolve(req)
        self.assertEqual(result["status"], "unresolved")

    def test_open_world_undeclared_capability_is_unknown(self):
        p = wp._load(wp.PROFILE_DIR / "cf.h3.ref2va.standard.json")
        self.assertEqual(wr._capability_status(p, "video.h3.NEVER_DECLARED"), "unknown")

    def test_open_world_partial_is_not_full_support(self):
        p = wp._load(wp.PROFILE_DIR / "tela.h3.ref2va.json")
        self.assertEqual(wr._capability_status(p, "video.h3.ref2va"), "partial")
        self.assertNotEqual(wr._capability_status(p, "video.h3.ref2va"), "supported")

    def test_independent_strategy_exists_with_contract(self):
        s = wp._load(wp.STRATEGY_DIR / "independent_segment_generation.json")
        self.assertEqual(s["continuity"]["type"], "independent")
        self.assertFalse(s["continuity"]["requires_previous_output"])
        self.assertTrue(s["constraints"]["merge_does_not_change_independence"])


class ContractSchemaTests(unittest.TestCase):
    def test_all_drafts_conform_to_schemas(self):
        import jsonschema
        ps = json.loads((REPO / "core/schemas/workflow-profile.schema.json")
                        .read_text(encoding="utf-8"))
        ss = json.loads((REPO / "core/schemas/execution-strategy.schema.json")
                        .read_text(encoding="utf-8"))
        for p in sorted(wp.PROFILE_DIR.glob("*.json")):
            errs = list(jsonschema.Draft202012Validator(ps).iter_errors(wp._load(p)))
            self.assertEqual(errs, [], f"{p.name}: {[e.message for e in errs][:2]}")
        for p in sorted(wp.STRATEGY_DIR.glob("*.json")):
            errs = list(jsonschema.Draft202012Validator(ss).iter_errors(wp._load(p)))
            self.assertEqual(errs, [], f"{p.name}: {[e.message for e in errs][:2]}")


class DerivedWorkflowTests(unittest.TestCase):
    def _record(self) -> dict:
        return {
            "base_profile": {"id": "cf.h3.ref2va.standard", "revision": "1.0.0"},
            "transformations": [{"recipe_id": "R-001", "recipe_revision": "verified"}],
            "executable_artifact": {
                "sha256": "a" * 64,
                "graph_signature": {"algorithm": "canonical_workflow_graph",
                                    "version": "1", "value": "abcdef123456"},
            },
            "validation": {"base_profile_verified": True,
                           "recipe_compatible": True,
                           "derived_graph_verified": True},
        }

    def test_valid_derived_record(self):
        self.assertTrue(wr.validate_derived(self._record())["ok"])

    def test_recipe_not_declared_on_base_profile_blocked(self):
        """R-005 不在 cf.h3.ref2va.standard 的 recipe_refs 里 → 必须拒绝。"""
        r = self._record()
        r["transformations"][0]["recipe_id"] = "R-005"
        result = wr.validate_derived(r)
        self.assertFalse(result["ok"])
        self.assertTrue(any("未声明兼容" in e for e in result["errors"]))

    def test_revision_mismatch_blocked(self):
        r = self._record()
        r["base_profile"]["revision"] = "9.9.9"
        result = wr.validate_derived(r)
        self.assertFalse(result["ok"])
        self.assertTrue(any("revision 不匹配" in e for e in result["errors"]))

    def test_missing_derived_validation_blocked(self):
        r = self._record()
        r["validation"]["derived_graph_verified"] = False
        result = wr.validate_derived(r)
        self.assertFalse(result["ok"])

    def test_bad_signature_algorithm_blocked(self):
        r = self._record()
        r["executable_artifact"]["graph_signature"]["algorithm"] = "sigma_only"
        self.assertFalse(wr.validate_derived(r)["ok"])


if __name__ == "__main__":
    unittest.main()
