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
    UI_FILE = "templates/dance-default-workflow/工作流-ui.json"

    def _real_sig(self) -> str:
        from sigma_schedule import load_workflow  # noqa: PLC0415  仅 UI→API 视图
        from workflow_signature import graph_signature  # noqa: PLC0415
        graph, _ = load_workflow(REPO / self.UI_FILE)
        return graph_signature(graph)

    def _record(self) -> dict:
        return {
            "base_profile": {"id": "cf.h3.ref2va.standard", "revision": "1.0.0"},
            "transformations": [{"recipe_id": "R-001", "recipe_revision": "verified"}],
            "executable_artifact": {
                "file": self.UI_FILE,
                "sha256": hashlib.sha256(
                    (REPO / self.UI_FILE).read_bytes()).hexdigest(),
                "graph_signature": {"algorithm": "canonical_workflow_graph",
                                    "version": "1", "value": self._real_sig()},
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

    def test_pending_signature_is_not_a_pass(self):
        """评审 P0-4 漏洞回归：签名 PENDING 必须失败，不得假阳性。"""
        r = self._record()
        r["executable_artifact"]["graph_signature"]["value"] = "PENDING_VERIFY"
        result = wr.validate_derived_artifact(r)
        self.assertFalse(result["ok"])
        self.assertTrue(any("签名未定" in e for e in result["errors"]))

    def test_missing_signature_is_not_a_pass(self):
        r = self._record()
        del r["executable_artifact"]["graph_signature"]["value"]
        self.assertFalse(wr.validate_derived_artifact(r)["ok"])

    def test_missing_sha256_declaration_blocked(self):
        r = self._record()
        del r["executable_artifact"]["sha256"]
        result = wr.validate_derived_artifact(r)
        self.assertFalse(result["ok"])
        self.assertTrue(any("sha256 缺失" in e for e in result["errors"]))


class GenericGraphSignatureTests(unittest.TestCase):
    """canonical_workflow_graph v1：bypass / 开关变化必变；prompt/seed 变化不变。"""

    def _sig(self, graph: dict) -> str:
        from workflow_signature import graph_signature  # noqa: PLC0415
        return graph_signature(graph)

    def _base_graph(self) -> dict:
        return {
            "1": {"class_type": "PrimitiveBoolean", "inputs": {"value": True}},
            "2": {"class_type": "ComfySwitchNode",
                  "inputs": {"switch": ["1", 0], "on_true": ["3", 0],
                             "on_false": ["4", 0]}},
            "3": {"class_type": "BasicScheduler", "inputs": {"steps": 20}},
            "4": {"class_type": "BasicScheduler", "inputs": {"steps": 12}},
            "5": {"class_type": "KSampler", "inputs": {"seed": 1, "sigmas": ["2", 0],
                                                       "text": ["6", 0]}},
            "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "hello"}},
        }

    def test_bypass_change_changes_signature(self):
        g = self._base_graph()
        s1 = self._sig(g)
        g["4"]["_bypass"] = True
        self.assertNotEqual(s1, self._sig(g), "bypass 状态必须进入通用图签名")

    def test_switch_branch_value_change_changes_signature(self):
        g = self._base_graph()
        s1 = self._sig(g)
        g["1"]["inputs"]["value"] = False  # 有效分支从 on_true 切到 on_false
        self.assertNotEqual(s1, self._sig(g), "Switch 有效分支变化必须改变签名")

    def test_prompt_and_seed_change_do_not_change_signature(self):
        g = self._base_graph()
        s1 = self._sig(g)
        g["6"]["inputs"]["text"] = "completely different prompt"
        g["5"]["inputs"]["seed"] = 999999
        g["3"]["inputs"]["steps"] = 8
        self.assertEqual(s1, self._sig(g), "动态执行参数不得被误判成拓扑变化")

    def test_renumbering_stable(self):
        g = self._base_graph()
        s1 = self._sig(g)
        renamed = {str(int(k) + 100): v for k, v in g.items()}
        # 修正连线引用
        for n in renamed.values():
            for f, ref in n["inputs"].items():
                if isinstance(ref, list):
                    ref[0] = str(int(ref[0]) + 100)
        self.assertEqual(s1, self._sig(renamed))

    def test_structurally_distinct_same_class_swap_detected(self):
        """两个同类节点结构可区分（上游不同类）时互换连线 → 签名必变。"""
        g = self._base_graph()
        g["7"] = {"class_type": "LoraLoader", "inputs": {}}
        g["8"] = {"class_type": "KSamplerSelect", "inputs": {}}
        g["3"]["inputs"]["model"] = ["7", 0]
        g["4"]["inputs"]["model"] = ["8", 0]
        s1 = self._sig(g)
        g["2"]["inputs"]["on_true"], g["2"]["inputs"]["on_false"] = \
            g["2"]["inputs"]["on_false"], g["2"]["inputs"]["on_true"]
        self.assertNotEqual(s1, self._sig(g),
                            "结构可区分的同类节点互换连接必须改变签名")

    def test_structurally_identical_swap_is_automorphism(self):
        """两个同类节点结构完全相同（差异只在动态参数）时互换是自同构：签名不变。

        这不是漏检——两节点在排除动态参数后语义等价；结构可区分的互换由
        test_structurally_distinct_same_class_swap_detected 覆盖。
        """
        g = self._base_graph()
        s1 = self._sig(g)
        g["2"]["inputs"]["on_true"], g["2"]["inputs"]["on_false"] = \
            g["2"]["inputs"]["on_false"], g["2"]["inputs"]["on_true"]
        self.assertEqual(s1, self._sig(g))


class ProjectLockTests(ActiveProfileFixture):
    def test_lock_sha_mismatch_blocked_without_embedded_lock(self):
        """Profile 无内嵌 lock 时，输入锁定的产物哈希也必须被强制校验。"""
        p = wp._load(wr.PROFILE_DIR / "cf.h3.ref2va.standard.json")
        p.pop("project_lock", None)
        (wr.PROFILE_DIR / "cf.h3.ref2va.standard.json").write_text(
            json.dumps(p, ensure_ascii=False), encoding="utf-8")
        req = base_request()
        req["selection"]["locked_profile"] = {
            "id": "cf.h3.ref2va.standard", "source_sha256": "0" * 64}
        with self.assertRaises(wr.ResolveError) as ctx:
            wr.resolve(req)
        self.assertIn("source_sha256", str(ctx.exception))

    def test_lock_sha_match_passes_without_embedded_lock(self):
        p = wp._load(wr.PROFILE_DIR / "cf.h3.ref2va.standard.json")
        src_sha = p["artifacts"]["source"]["sha256"]
        p.pop("project_lock", None)
        (wr.PROFILE_DIR / "cf.h3.ref2va.standard.json").write_text(
            json.dumps(p, ensure_ascii=False), encoding="utf-8")
        req = base_request()
        req["selection"]["locked_profile"] = {
            "id": "cf.h3.ref2va.standard", "revision": "1.0.0",
            "source_sha256": src_sha}
        result = wr.resolve(req)
        self.assertEqual(result["status"], "resolved")


class StrategyRegistryTests(unittest.TestCase):
    def test_duplicate_strategy_id_detected(self):
        import tempfile, shutil, unittest.mock
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            for f in wp.STRATEGY_DIR.glob("*.json"):
                shutil.copy(f, sd / f.name)
            dup = wp._load(wp.STRATEGY_DIR / "independent_segment_generation.json")
            dup["_note"] = "duplicate fixture"
            (sd / "copy_of_independent.json").write_text(
                json.dumps(dup, ensure_ascii=False), encoding="utf-8")
            with unittest.mock.patch.object(wp, "STRATEGY_DIR", sd):
                errors, _ = wp.check_all()
            self.assertTrue(any("Strategy ID 重复定义" in e for e in errors))

    def test_fourth_strategy_needs_no_schema_change(self):
        """新增策略 ID 只需新增数据文件，不需要改 Schema 正则。"""
        import tempfile, shutil, unittest.mock, jsonschema
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            for f in wp.STRATEGY_DIR.glob("*.json"):
                shutil.copy(f, sd / f.name)
            s = wp._load(wp.STRATEGY_DIR / "independent_segment_generation.json")
            s["id"] = "test.new_fourth_strategy"
            errs = list(jsonschema.Draft202012Validator(
                wp._load(wp.STRATEGY_SCHEMA)).iter_errors(s))
            self.assertEqual(errs, [], [e.message for e in errs])


class BindingCrossValidationTests(unittest.TestCase):
    def _profile_with_binding(self, binding: dict, artifacts: dict | None = None) -> dict:
        p = wp._load(wp.PROFILE_DIR / "cf.h3.ref2va.standard.json")
        p["interface"]["inputs"] = [{"id": "test", "binding": binding}]
        if artifacts is not None:
            p["artifacts"] = artifacts
        return p

    def test_structural_locator_to_missing_executable_blocked(self):
        p = self._profile_with_binding(
            {"artifact_ref": "executable",
             "locator": {"node_type": "CLIPTextEncode", "field": "text"}})
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("无真实产物可定位" in e for e in errors),
                        f"executable 产物不存在时必须阻断：{errors[:3]}")

    def test_legacy_binding_with_wrong_hash_blocked(self):
        p = self._profile_with_binding(
            {"node_id": "138", "field": "text",
             "expected_artifact_sha256": "0" * 64})
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("与 source 产物哈希不符" in e for e in errors))

    def test_ambiguous_structural_locator_blocked(self):
        """LoadImage 在 dance 工作流有 6 个实例；无 node_id/structural_path 必须阻断。"""
        p = self._profile_with_binding(
            {"artifact_ref": "source",
             "locator": {"node_type": "LoadImage", "field": "image"}})
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("歧义" in e for e in errors),
                        f"同类多实例必须报歧义：{errors[:3]}")

    def test_precise_structural_locator_passes(self):
        """PrimitiveBoolean 在该工作流只有 1 个实例，结构定位唯一应通过。"""
        p = self._profile_with_binding(
            {"artifact_ref": "source",
             "locator": {"node_type": "PrimitiveBoolean", "field": "value"}})
        errors, _ = wp.check_profile(p)
        self.assertFalse([e for e in errors if e.startswith("[binding]")],
                         f"唯一实例的结构定位不应报 binding 错误：{errors[:3]}")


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

    def test_legacy_node_id_binding_with_hash_still_valid(self):
        errs = self._binding_errors({"node_id": "138", "field": "text",
                                     "expected_artifact_sha256": "a" * 64})
        self.assertEqual(errs, [], [e.message for e in errs])

    def test_legacy_node_id_binding_without_hash_rejected(self):
        """旧式绑定依赖易变节点号，必须强制绑定产物哈希（评审 P0-3 收尾）。"""
        self.assertTrue(self._binding_errors({"node_id": "138", "field": "text"}))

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
