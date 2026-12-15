"""Workflow Resolver 静态测试：正向选择、负向矩阵、开放世界、派生验证、Binding Schema。

**纯静态**：不启动模型、不占 GPU。
正向测试用临时 profiles 目录（把 candidate 临时升为 active），不改仓库数据。
"""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
import unittest.mock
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


class ActiveProfileFixture(unittest.TestCase):
    """临时把 Profile/Strategy 升 active，用于正向选择测试。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="h3resolver_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.orig_profiles, self.orig_strategies = wr.PROFILE_DIR, wr.STRATEGY_DIR
        pd = self.tmp / "profiles" / "workflows"
        sd = self.tmp / "profiles" / "strategies"
        pd.mkdir(parents=True)
        sd.mkdir(parents=True)
        p = wp._load(wp.PROFILE_DIR / "cf.h3.ref2va.standard.json")
        p["lifecycle"] = "active"
        p["project_lock"] = {"revision": "1.0.0",
                             "source_sha256": p["artifacts"]["source"]["sha256"]}
        (pd / "cf.h3.ref2va.standard.json").write_text(
            json.dumps(p, ensure_ascii=False), encoding="utf-8")
        for s in wp.STRATEGY_DIR.glob("*.json"):
            d = wp._load(s)
            if d["id"] == "independent_segment_generation":
                d["lifecycle"] = "active"
            (sd / s.name).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        wr.PROFILE_DIR, wr.STRATEGY_DIR = pd, sd
        self.addCleanup(self._restore)

    def _restore(self):
        wr.PROFILE_DIR, wr.STRATEGY_DIR = self.orig_profiles, self.orig_strategies


class ResolverPositiveTests(ActiveProfileFixture):
    def test_successful_selection_returns_auditable_record(self):
        result = wr.resolve(base_request())
        self.assertEqual(result["status"], "resolved")
        self.assertEqual(result["selected_profile"]["id"], "cf.h3.ref2va.standard")
        self.assertEqual(result["selected_profile"]["revision"], "1.0.0")
        self.assertTrue(result["evidence_check"]["passed"])
        self.assertIn("engine_compatible", result["reasons"])
        self.assertEqual(result["project_lock"]["revision"], "1.0.0")

    def test_fixed_profile_is_honored(self):
        req = base_request()
        req["selection"]["preferred_profile_id"] = "cf.h3.ref2va.standard"
        result = wr.resolve(req)
        self.assertIn("explicitly_fixed_by_user_or_project", result["reasons"])

    def test_fixed_profile_mismatch_rejected(self):
        req = base_request()
        req["selection"]["preferred_profile_id"] = "cf.h3.not_there"
        with self.assertRaises(wr.ResolveError):
            wr.resolve(req)

    def test_project_default_is_honored(self):
        req = base_request()
        req["project"]["default_profile_id"] = "cf.h3.ref2va.standard"
        result = wr.resolve(req)
        self.assertIn("project_default_profile", result["reasons"])

    def test_project_lock_input_mismatch_rejected(self):
        req = base_request()
        req["selection"]["locked_profile"] = {
            "id": "cf.h3.ref2va.standard", "revision": "9.9.9"}
        with self.assertRaises(wr.ResolveError):
            wr.resolve(req)

    def test_multiple_candidates_needs_user_decision(self):
        p = wp._load(wr.PROFILE_DIR / "cf.h3.ref2va.standard.json")
        p2 = copy.deepcopy(p)
        p2["id"] = "cf.h3.ref2va.alternative"
        (wr.PROFILE_DIR / "cf.h3.ref2va.alternative.json").write_text(
            json.dumps(p2, ensure_ascii=False), encoding="utf-8")
        result = wr.resolve(base_request())
        self.assertEqual(result["status"], "needs_user_decision")
        self.assertEqual(len(result["candidates"]), 2)

    def test_addguide_via_derived_recipe_is_reported(self):
        req = base_request()
        req["execution"]["strategy_id"] = "cf.addguide_continuation"
        req["director_requirements"]["required_capabilities"] = []
        s = wp._load(wr.STRATEGY_DIR / "cf.addguide_continuation.json")
        s["lifecycle"] = "active"
        (wr.STRATEGY_DIR / "cf.addguide_continuation.json").write_text(
            json.dumps(s, ensure_ascii=False), encoding="utf-8")
        result = wr.resolve(req)
        self.assertEqual(result["status"], "resolved")
        self.assertTrue(any(r.startswith("strategy_via_derived_recipe:")
                            for r in result["reasons"]))
        self.assertTrue(result["derived_requirement"]["must_validate_derived_artifact"])
        self.assertIn("R-005", result["derived_requirement"]["required_recipes"])


class ResolverNegativeTests(unittest.TestCase):
    def test_candidate_profiles_are_not_auto_selected(self):
        result = wr.resolve(base_request())
        self.assertEqual(result["status"], "unresolved")
        self.assertTrue(any("candidate" in str(r)
                            for c in result["rejected_candidates"]
                            for r in c["reasons"]))

    def test_candidate_strategy_blocked(self):
        req = base_request()
        req["execution"]["strategy_id"] = "tela.windowed_long_video"
        with self.assertRaises(wr.ResolveError) as ctx:
            wr.resolve(req)
        self.assertIn("candidate", str(ctx.exception))

    def test_deprecated_strategy_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            s = wp._load(wp.STRATEGY_DIR / "independent_segment_generation.json")
            s["lifecycle"] = "deprecated"
            (Path(td) / "independent_segment_generation.json").write_text(
                json.dumps(s, ensure_ascii=False), encoding="utf-8")
            with unittest.mock.patch.object(wr, "STRATEGY_DIR", Path(td)):
                with self.assertRaises(wr.ResolveError):
                    wr.resolve(base_request())

    def test_missing_engine_lock_blocked(self):
        req = base_request()
        del req["project"]["engine_lock"]
        with self.assertRaises(wr.ResolveError):
            wr.resolve(req)

    def test_unknown_model_blocked(self):
        req = base_request()
        req["model"]["profile_id"] = "model_not_exist"
        with self.assertRaises(wr.ResolveError):
            wr.resolve(req)

    def test_unknown_capability_blocked(self):
        req = base_request()
        req["director_requirements"]["required_capabilities"] = ["video.h3.not_exist"]
        with self.assertRaises(wr.ResolveError):
            wr.resolve(req)

    def test_unsupported_engine_strategy_blocked(self):
        """AddGuide 只声明 comfyui；请求 tela 时必须在引擎检查层被拒。"""
        with tempfile.TemporaryDirectory() as td:
            s = wp._load(wp.STRATEGY_DIR / "cf.addguide_continuation.json")
            s["lifecycle"] = "active"  # 越过 lifecycle 检查，专门测 engine
            (Path(td) / "cf.addguide_continuation.json").write_text(
                json.dumps(s, ensure_ascii=False), encoding="utf-8")
            with unittest.mock.patch.object(wr, "STRATEGY_DIR", Path(td)):
                req = base_request()
                req["project"]["engine_lock"] = "tela"
                req["execution"]["strategy_id"] = "cf.addguide_continuation"
                with self.assertRaises(wr.ResolveError) as ctx:
                    wr.resolve(req)
                self.assertIn("不支持引擎", str(ctx.exception))

    def test_evidence_threshold_runtime_blocks(self):
        req = base_request()
        req["selection"]["required_evidence"]["runtime"] = "runtime_verified"
        self.assertEqual(wr.resolve(req)["status"], "unresolved")

    def test_open_world_undeclared_is_unknown(self):
        p = wp._load(wp.PROFILE_DIR / "cf.h3.ref2va.standard.json")
        self.assertEqual(wr._capability_status(p, "video.h3.NEVER_DECLARED"), "unknown")

    def test_open_world_partial_is_not_supported(self):
        p = wp._load(wp.PROFILE_DIR / "tela.h3.ref2va.json")
        self.assertEqual(wr._capability_status(p, "video.h3.ref2va"), "partial")


class StrategyContractTests(unittest.TestCase):
    def test_strategy_uses_requirements_workflow_profile_only(self):
        p = wp._load(wp.PROFILE_DIR / "cf.h3.ref2va.standard.json")
        self.assertIn("R-005", p["compatibility"]["recipe_refs"])
        self.assertNotIn("cf.addguide_continuation",
                         p["compatibility"]["not_supported_strategies"])
        s = wp._load(wp.STRATEGY_DIR / "cf.addguide_continuation.json")
        self.assertEqual(s["requirements"]["workflow_profile"],
                         ["cf.h3.ref2va.standard"])
        for f in wp.STRATEGY_DIR.glob("*.json"):
            self.assertNotIn("compatible_profiles", wp._load(f))

    def test_check_all_uses_strategy_schema(self):
        errors, warnings = wp.check_all(strict=False)
        self.assertEqual(errors, [], f"Strategy/Profile 校验错误：{errors[:3]}")

    def test_known_strategy_ids_comes_from_files(self):
        ids = wp.known_strategy_ids()
        self.assertIn("independent_segment_generation", ids)
        self.assertEqual(len(ids), len(list(wp.STRATEGY_DIR.glob("*.json"))))


class DerivedWorkflowTests(unittest.TestCase):
    def _record(self) -> dict:
        return {
            "base_profile": {"id": "cf.h3.ref2va.standard", "revision": "1.0.0"},
            "transformations": [{"recipe_id": "R-001", "recipe_revision": "verified"}],
            "executable_artifact": {
                "file": "templates/dance-default-workflow/工作流-ui.json",
                "sha256": hashlib.sha256(
                    (REPO / "templates/dance-default-workflow/工作流-ui.json").read_bytes()
                ).hexdigest(),
                "graph_signature": {"algorithm": "canonical_workflow_graph",
                                    "version": "1", "value": "PENDING_VERIFY"},
            },
            "validation": {"base_profile_verified": True,
                           "recipe_compatible": True,
                           "derived_graph_verified": True},
        }

    def test_record_check_does_not_trust_self_reported_flags(self):
        r = self._record()
        r["validation"] = {"base_profile_verified": False,
                           "recipe_compatible": False,
                           "derived_graph_verified": False}
        self.assertTrue(wr.validate_derived_record(r)["ok"])

    def test_recipe_not_allowed_on_base_profile_blocked(self):
        r = self._record()
        r["transformations"][0]["recipe_id"] = "R-999"
        result = wr.validate_derived_record(r)
        self.assertFalse(result["ok"])
        self.assertTrue(any("未声明兼容" in e for e in result["errors"]))

    def test_revision_mismatch_blocked(self):
        r = self._record()
        r["base_profile"]["revision"] = "9.9.9"
        result = wr.validate_derived_record(r)
        self.assertFalse(result["ok"])
        self.assertTrue(any("revision 不匹配" in e for e in result["errors"]))

    def test_bad_signature_algorithm_blocked(self):
        r = self._record()
        r["executable_artifact"]["graph_signature"]["algorithm"] = "sigma_only"
        self.assertFalse(wr.validate_derived_record(r)["ok"])

    def test_artifact_check_reads_real_file_and_recomputes_sha(self):
        r = self._record()
        ok = wr.validate_derived_artifact(r)
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["actual_sha256"], r["executable_artifact"]["sha256"])
        r["executable_artifact"]["sha256"] = "0" * 64
        bad = wr.validate_derived_artifact(r)
        self.assertFalse(bad["ok"])
        self.assertTrue(any("sha256 与真实文件不符" in e for e in bad["errors"]))

    def test_artifact_check_requires_real_file(self):
        r = self._record()
        r["executable_artifact"]["file"] = "nonexistent/file.json"
        result = wr.validate_derived_artifact(r)
        self.assertFalse(result["ok"])
        self.assertTrue(any("文件不存在" in e for e in result["errors"]))

    def test_artifact_check_recomputes_graph_signature(self):
        r = self._record()
        r["executable_artifact"]["graph_signature"]["value"] = "deadbeefdeadbeef"
        result = wr.validate_derived_artifact(r)
        self.assertFalse(result["ok"])
        self.assertTrue(any("图签名与真实产物不符" in e for e in result["errors"]))


class BindingSchemaTests(unittest.TestCase):
    def setUp(self):
        import jsonschema
        self.schema = json.loads((REPO / "core/schemas/workflow-profile.schema.json")
                                 .read_text(encoding="utf-8"))
        self.validator = jsonschema.Draft202012Validator(self.schema)

    def _binding_errors(self, binding: dict) -> list:
        p = wp._load(wp.PROFILE_DIR / "cf.h3.ref2va.standard.json")
        p["interface"]["inputs"] = [{"id": "test", "binding": binding}]
        return list(self.validator.iter_errors(p))

    def test_legacy_node_id_binding_still_valid(self):
        self.assertEqual(self._binding_errors({"node_id": "138", "field": "text"}), [])

    def test_new_structural_locator_binding_valid(self):
        errs = self._binding_errors({
            "artifact_ref": "source",
            "locator": {"node_type": "CLIPTextEncode", "field": "text"}})
        self.assertEqual(errs, [], [e.message for e in errs])

    def test_new_locator_without_node_type_rejected(self):
        self.assertTrue(self._binding_errors({
            "artifact_ref": "source", "locator": {"field": "text"}}))

    def test_new_locator_without_field_rejected(self):
        self.assertTrue(self._binding_errors({
            "artifact_ref": "source", "locator": {"node_type": "CLIPTextEncode"}}))

    def test_artifact_ref_must_be_known_key(self):
        self.assertTrue(self._binding_errors({
            "artifact_ref": "nonexistent",
            "locator": {"node_type": "CLIPTextEncode", "field": "text"}}))

    def test_binding_missing_all_location_rejected(self):
        self.assertTrue(self._binding_errors({}))


if __name__ == "__main__":
    unittest.main()
