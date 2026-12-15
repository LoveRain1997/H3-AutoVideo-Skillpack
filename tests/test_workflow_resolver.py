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
import workflow_profile as resolver_wp  # noqa: E402  与 Resolver 同一模块实例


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


def real_graph_signature(workflow_file: Path) -> str:
    """从工作流本体计算真实 canonical_workflow_graph 签名（不写死常量）。"""
    from sigma_schedule import load_workflow  # noqa: PLC0415  仅 UI→API 视图
    from workflow_signature import graph_signature  # noqa: PLC0415
    graph, _ = load_workflow(Path(workflow_file))
    return graph_signature(graph)


def make_active_eligible(profile: dict, workflow_file: Path) -> dict:
    """把夹具 Profile 升为**具备执行资格**的 active：真实签名 + 已知执行证据。

    证据只声明到 build_verified；本测试不跑 GPU、不跑真实 Agent 业务回归，
    因此不写 runtime_verified/visual_verified，保持 NOT_RUN 如实口径。
    """
    profile["lifecycle"] = "active"
    sig = profile.setdefault("signature", {})
    sig["algorithm"] = "canonical_workflow_graph"
    sig["value"] = real_graph_signature(workflow_file)
    ev = profile.setdefault("evidence", {})
    for stage in ("build", "runtime"):
        ev.setdefault(stage, {})["level"] = "build_verified"
    return profile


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
        src_rel = p["artifacts"]["source"]["file"]
        make_active_eligible(p, REPO / src_rel)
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

    def test_project_lock_revision_mismatch_unresolved_before_selection(self):
        """锁定 revision 不符在候选筛选阶段就 unresolved，不进入选择（P0 修复）。"""
        req = base_request()
        req["selection"]["locked_profile"] = {
            "id": "cf.h3.ref2va.standard", "revision": "9.9.9"}
        result = wr.resolve(req)
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "locked_revision_mismatch")

    def test_locked_profile_id_excluded_yields_unresolved(self):
        """锁定的 Profile 不在合格候选中 → unresolved，不得静默换用。"""
        req = base_request()
        req["selection"]["locked_profile"] = {"id": "cf.h3.ref2va.not_eligible"}
        result = wr.resolve(req)
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "locked_profile_not_among_eligible")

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

    def _ab_chain(self) -> dict:
        """评审复现图：两条链，Foo 直接邻接同构但深层链不同。"""
        return {
            "10": {"class_type": "Source", "inputs": {}},
            "20": {"class_type": "Foo", "inputs": {"x": ["10", 0]}},
            "30": {"class_type": "Bar", "inputs": {"y": ["20", 0]}},
            "40": {"class_type": "Sink", "inputs": {"z": ["30", 0]}},
            "11": {"class_type": "Source", "inputs": {}},
            "21": {"class_type": "Foo", "inputs": {"x": ["11", 0]}},
            "31": {"class_type": "Bar", "inputs": {"y": ["21", 0]}},
            "41": {"class_type": "SinkB", "inputs": {"z": ["31", 0]}},
        }

    def _renumber(self, g: dict, mapping: dict) -> dict:
        out = {}
        for nid, n in g.items():
            nn = json.loads(json.dumps(n))
            for f, ref in nn.get("inputs", {}).items():
                if isinstance(ref, list):
                    ref[0] = mapping[ref[0]]
            out[mapping[nid]] = nn
        return out

    def test_arbitrary_permutation_renumbering_stable(self):
        """任意节点 ID 置换（非顺序）签名必须不变——v1 的稳定性缺陷回归。"""
        import random
        g = self._ab_chain()
        s1 = self._sig(g)
        vals = [str(500 + i) for i in range(len(g))]
        random.Random(42).shuffle(vals)
        renamed = self._renumber(g, dict(zip(g.keys(), vals)))
        self.assertEqual(s1, self._sig(renamed),
                         "任意重编号必须稳定；ID 不得参与规范化排序")

    def test_deep_structure_distinguished_despite_same_direct_neighbors(self):
        """直接邻接相同、深层链不同的同类节点：重组结构必须改变签名。"""
        g = self._ab_chain()
        s1 = self._sig(g)
        # 真实结构变化：B 链的 Foo 改接 A 链的 Source（共享源）
        g2 = json.loads(json.dumps(g))
        g2["21"]["inputs"]["x"] = ["10", 0]
        self.assertNotEqual(s1, self._sig(g2))

    def test_signature_is_full_64_hex(self):
        import re as _re
        self.assertTrue(_re.fullmatch(r"[0-9a-f]{64}", self._sig(self._ab_chain())))

    def test_sigma_subgraph_scope_rejected_not_silent_full_graph(self):
        """sigma_relevant_subgraph 未实现前必须拒绝，不得静默签全图。"""
        with self.assertRaises(NotImplementedError):
            from workflow_signature import canonicalize_graph  # noqa: PLC0415
            canonicalize_graph(self._ab_chain(), scope="sigma_relevant_subgraph")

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
        self.assertIn("source_sha256", result["lock_verification"]["verified"])
        self.assertIn("executable_sha256", result["lock_verification"]["not_locked"])

    def test_lock_hash_recomputed_from_real_file_not_declared(self):
        """锁定哈希必须重算真实文件：Profile 声明值过期而文件被改时必须阻断。"""
        import tempfile, shutil
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "profiles" / "workflows").mkdir(parents=True)
            (td / "profiles" / "strategies").mkdir(parents=True)
            p = wp._load(wp.PROFILE_DIR / "cf.h3.ref2va.standard.json")
            src_rel = p["artifacts"]["source"]["file"]
            shutil.copy(REPO / src_rel, td / "wf.json")
            p["artifacts"]["source"]["file"] = "wf.json"
            # 锁定核验只对可选候选生效；candidate 生命周期会先在筛选阶段被拒，
            # 那样测不到哈希重算。这里升 active（真实签名 + 已知证据=具备执行资格），
            # 锁定项仍不含内嵌 project_lock。
            make_active_eligible(p, td / "wf.json")
            p.pop("project_lock", None)
            stale_declared = p["artifacts"]["source"]["sha256"]
            for s in wp.STRATEGY_DIR.glob("*.json"):
                shutil.copy(s, td / "profiles" / "strategies" / s.name)
            # 篡改文件内容（结构不变，只改被排除的动态参数）
            wf = json.loads((td / "wf.json").read_text(encoding="utf-8-sig"))
            for n in wf["nodes"]:
                if n.get("type") == "MarkdownNote" and n.get("widgets_values"):
                    n["widgets_values"][0] += "tampered"
                    break
            (td / "wf.json").write_text(json.dumps(wf, ensure_ascii=False),
                                        encoding="utf-8")
            # Profile 的 artifact 哈希与 legacy 绑定哈希全部跟上新文件（否则会被执行资格
            # 更早拦下，测不到锁定重算）；锁定项保留篡改前哈希——
            # 此时只有"重算真实文件"能识破，比较 Profile 声明值无法发现差异。
            new_sha = wp._sha(td / "wf.json")
            p["artifacts"]["source"]["sha256"] = new_sha
            for io in ("inputs", "outputs"):
                for item in (p.get("interface") or {}).get(io) or []:
                    b = item.get("binding") or {}
                    if "expected_artifact_sha256" in b:
                        b["expected_artifact_sha256"] = new_sha
            (td / "profiles" / "workflows" / "cf.h3.ref2va.standard.json").write_text(
                json.dumps(p, ensure_ascii=False), encoding="utf-8")
            orig_repo, orig_pd, orig_sd = wr.REPO, wr.PROFILE_DIR, wr.STRATEGY_DIR
            orig_v_repo = resolver_wp.REPO
            wr.REPO, wr.PROFILE_DIR, wr.STRATEGY_DIR = td, \
                td / "profiles" / "workflows", td / "profiles" / "strategies"
            # 执行资格校验读的是 Resolver 实际导入的模块实例，产物根必须同步替换，
            # 否则临时 Profile 的 "wf.json" 会在真实仓库里找不到而被更早拒绝。
            resolver_wp.REPO = td
            try:
                req = base_request()
                req["selection"]["locked_profile"] = {
                    "id": "cf.h3.ref2va.standard",
                    "source_sha256": stale_declared}
                with self.assertRaises(wr.ResolveError) as ctx:
                    wr.resolve(req)
                self.assertIn("与真实文件不符", str(ctx.exception))
            finally:
                wr.REPO, wr.PROFILE_DIR, wr.STRATEGY_DIR = orig_repo, orig_pd, orig_sd
                resolver_wp.REPO = orig_v_repo

    def test_lock_beats_multi_candidate_ambiguity(self):
        """两个合格候选 + 项目锁定 → 锁定在唯一性判断**之前**生效，直接选中。"""
        p = wp._load(wr.PROFILE_DIR / "cf.h3.ref2va.standard.json")
        p2 = copy.deepcopy(p)
        p2["id"] = "cf.h3.ref2va.alternative"
        (wr.PROFILE_DIR / "cf.h3.ref2va.alternative.json").write_text(
            json.dumps(p2, ensure_ascii=False), encoding="utf-8")
        req = base_request()
        req["selection"]["locked_profile"] = {"id": "cf.h3.ref2va.standard"}
        result = wr.resolve(req)
        self.assertEqual(result["status"], "resolved",
                         "项目锁定必须先于唯一性判断消除歧义")
        self.assertEqual(result["selected_profile"]["id"], "cf.h3.ref2va.standard")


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

    def test_fourth_strategy_resolves_end_to_end(self):
        """新增第四策略：文件名=id、Profile 声明支持后，Resolver 端到端可解析。"""
        import tempfile, shutil, unittest.mock
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            pd, sd = td / "workflows", td / "strategies"
            pd.mkdir(); sd.mkdir()
            for f in wp.PROFILE_DIR.glob("*.json"):
                p = wp._load(f)
                if p["id"] == "cf.h3.ref2va.standard":
                    make_active_eligible(p, REPO / p["artifacts"]["source"]["file"])
                    p.setdefault("compatibility", {}).setdefault(
                        "execution_strategies", []).append("test.new_fourth_strategy")
                (pd / f.name).write_text(json.dumps(p, ensure_ascii=False),
                                         encoding="utf-8")
            for f in wp.STRATEGY_DIR.glob("*.json"):
                shutil.copy(f, sd / f.name)
            s = wp._load(wp.STRATEGY_DIR / "independent_segment_generation.json")
            s["id"] = "test.new_fourth_strategy"   # 文件名必须与 id 一致
            s["lifecycle"] = "active"
            (sd / "test.new_fourth_strategy.json").write_text(
                json.dumps(s, ensure_ascii=False), encoding="utf-8")
            orig = wr.PROFILE_DIR, wr.STRATEGY_DIR
            wr.PROFILE_DIR, wr.STRATEGY_DIR = pd, sd
            # check_all() 读 workflow_profile 自己的模块全局，必须一并替换，
            # 否则校验的是仓库真实策略目录（本用例的临时第四策略永远看不到）。
            patches = [unittest.mock.patch.object(wp, "PROFILE_DIR", pd),
                       unittest.mock.patch.object(wp, "STRATEGY_DIR", sd)]
            for pt in patches:
                pt.start()
                self.addCleanup(pt.stop)
            try:
                # 先验证文件名不一致会被 check_all 抓出：文件名与 id 必须不同
                bad = dict(s); bad["id"] = "test.mismatched_name"
                (sd / "test.renamed_file.json").write_text(
                    json.dumps(bad, ensure_ascii=False), encoding="utf-8")
                errors, _ = wp.check_all()
                self.assertTrue(any("文件名与策略 id 不一致" in e for e in errors),
                                f"文件名 {bad['id']!r} 与 id 不一致时必须报错：{errors[:3]}")
                (sd / "test.renamed_file.json").unlink()
                # 再端到端解析第四策略
                req = base_request()
                req["execution"]["strategy_id"] = "test.new_fourth_strategy"
                result = wr.resolve(req)
                self.assertEqual(result["status"], "resolved")
                self.assertEqual(result["selected_strategy"]["id"],
                                 "test.new_fourth_strategy")
            finally:
                wr.PROFILE_DIR, wr.STRATEGY_DIR = orig


class ExecutionEligibilityTests(unittest.TestCase):
    """Resolver 必须复用校验器的执行资格规则：校验器判不合格的 Profile 不得被选中。

    夹具在独立临时仓库内构造（REPO/PROFILE_DIR/STRATEGY_DIR 一并替换），
    因此可以篡改产物文件、伪造签名、写坏 Binding，而不触碰真实仓库数据。
    """

    SRC_REL = "templates/dance-default-workflow/工作流-ui.json"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="h3elig_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        pd = self.tmp / "profiles" / "workflows"
        sd = self.tmp / "profiles" / "strategies"
        pd.mkdir(parents=True)
        sd.mkdir(parents=True)
        (self.tmp / "wf").mkdir()
        self.wf = self.tmp / "wf" / "workflow.json"
        shutil.copy(REPO / self.SRC_REL, self.wf)
        p = wp._load(wp.PROFILE_DIR / "cf.h3.ref2va.standard.json")
        p["artifacts"]["source"]["file"] = "wf/workflow.json"
        p["artifacts"]["source"]["sha256"] = wp._sha(self.wf)
        make_active_eligible(p, self.wf)
        p["project_lock"] = {"revision": "1.0.0",
                             "source_sha256": p["artifacts"]["source"]["sha256"]}
        self.pd, self.sd = pd, sd
        self.write_profile(p)
        for s in wp.STRATEGY_DIR.glob("*.json"):
            d = wp._load(s)
            if d["id"] == "independent_segment_generation":
                d["lifecycle"] = "active"
            (sd / s.name).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        for mod in (wr, wp, resolver_wp):
            for attr, val in (("REPO", self.tmp), ("PROFILE_DIR", pd),
                              ("STRATEGY_DIR", sd)):
                pt = unittest.mock.patch.object(mod, attr, val)
                pt.start()
                self.addCleanup(pt.stop)

    def write_profile(self, p: dict) -> None:
        (self.pd / f"{p['id']}.json").write_text(
            json.dumps(p, ensure_ascii=False), encoding="utf-8")

    def current_profile(self) -> dict:
        return wp._load(self.pd / "cf.h3.ref2va.standard.json")

    def rejected_reasons(self, result: dict) -> list[str]:
        return [r for c in result.get("rejected_candidates", [])
                for r in c.get("reasons", [])]

    def test_fixture_active_profile_is_eligible_baseline(self):
        """基线：夹具本身具备执行资格，否则下面三条反例测不到东西。"""
        self.assertEqual(wp.execution_eligibility(self.current_profile()), [])
        result = wr.resolve(base_request())
        self.assertEqual(result["status"], "resolved")

    def test_active_with_pending_signature_not_selected(self):
        p = self.current_profile()
        p["signature"]["value"] = "PENDING_CANONICAL_ALGORITHM"
        self.write_profile(p)
        self.assertTrue(wp.execution_eligibility(p))
        result = wr.resolve(base_request())
        self.assertEqual(result["status"], "unresolved")
        reasons = self.rejected_reasons(result)
        self.assertTrue(any(r.startswith("execution_ineligible:[signature]")
                            and "PENDING" in r for r in reasons),
                        f"active+PENDING 必须显式拒绝：{reasons}")
        self.assertNotIn("selected_profile", result)

    def test_tampered_artifact_file_not_selected(self):
        """真实文件被改而声明哈希未更新 → 拒绝，且不静默换用别的 Profile。"""
        wf = json.loads(self.wf.read_text(encoding="utf-8-sig"))
        for n in wf["nodes"]:
            if n.get("type") == "MarkdownNote" and n.get("widgets_values"):
                n["widgets_values"][0] += "tampered"
                break
        self.wf.write_text(json.dumps(wf, ensure_ascii=False), encoding="utf-8")
        result = wr.resolve(base_request())
        self.assertEqual(result["status"], "unresolved")
        reasons = self.rejected_reasons(result)
        self.assertTrue(any(r.startswith("execution_ineligible:[artifact]")
                            and "与磁盘不一致" in r for r in reasons),
                        f"哈希不符必须显式拒绝：{reasons}")

    def test_invalid_binding_not_selected(self):
        """Binding 指向图中不存在的节点 → 校验器不合法，Resolver 也不得选。"""
        p = self.current_profile()
        p["interface"]["inputs"] = [{
            "id": "test",
            "binding": {"artifact_ref": "source",
                        "locator": {"node_type": "LoadImage", "field": "image",
                                    "node_id": "999999"}}}]
        self.write_profile(p)
        result = wr.resolve(base_request())
        self.assertEqual(result["status"], "unresolved")
        reasons = self.rejected_reasons(result)
        self.assertTrue(any(r.startswith("execution_ineligible:[binding]")
                            and "不存在于" in r for r in reasons),
                        f"无效 Binding 必须显式拒绝：{reasons}")

    def test_locked_ineligible_profile_does_not_fall_back(self):
        """项目锁定的 Profile 不合格 → unresolved，不得换用其他合格 Profile。"""
        p = self.current_profile()
        p["signature"]["value"] = "PENDING_CANONICAL_ALGORITHM"
        self.write_profile(p)
        alt = copy.deepcopy(p)
        alt["id"] = "cf.h3.ref2va.eligible_alt"
        make_active_eligible(alt, self.wf)
        self.write_profile(alt)
        req = base_request()
        req["selection"]["locked_profile"] = {"id": "cf.h3.ref2va.standard"}
        result = wr.resolve(req)
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "locked_profile_not_among_eligible")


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

    def test_locator_node_id_not_in_graph_blocked(self):
        p = self._profile_with_binding(
            {"artifact_ref": "source",
             "locator": {"node_type": "LoadImage", "field": "image",
                         "node_id": "999999"}})
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("不存在于" in e for e in errors),
                        f"虚假 node_id 必须阻断：{errors[:3]}")

    def test_locator_node_id_class_mismatch_blocked(self):
        """node_id 真实存在但类型与声明不符 → 阻断。"""
        p = self._profile_with_binding(
            {"artifact_ref": "source",
             "locator": {"node_type": "LoadImage", "field": "image",
                         "node_id": "161"}})
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("实际类型" in e and "不符" in e for e in errors),
                        f"node_id 类型不符必须阻断：{errors[:3]}")

    def test_locator_field_missing_blocked(self):
        """定位到真实唯一节点但字段不存在 → 阻断（PrimitiveBoolean 字段已展开）。"""
        p = self._profile_with_binding(
            {"artifact_ref": "source",
             "locator": {"node_type": "PrimitiveBoolean", "field": "no_such_field"}})
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("不存在输入字段" in e for e in errors))

    def test_structural_path_resolves_uniquely(self):
        """structural_path 能解析到唯一节点 → 通过。"""
        p = self._profile_with_binding(
            {"artifact_ref": "source",
             "locator": {"node_type": "PrimitiveBoolean", "field": "value",
                         "structural_path": "ComfySwitchNode>SamplerCustomAdvanced"}})
        errors, _ = wp.check_profile(p)
        self.assertFalse([e for e in errors if e.startswith("[binding]")],
                         f"可解析的结构路径应通过：{errors[:3]}")

    def test_unsatisfiable_structural_path_blocked(self):
        p = self._profile_with_binding(
            {"artifact_ref": "source",
             "locator": {"node_type": "PrimitiveBoolean", "field": "value",
                         "structural_path": "NoSuchClassAnywhere"}})
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("无法解析" in e for e in errors))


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

    def test_legacy_null_sha_rejected_by_schema(self):
        """expected_artifact_sha256=null 不再合法（评审 P0 收尾）。"""
        self.assertTrue(self._binding_errors(
            {"node_id": "138", "field": "text", "expected_artifact_sha256": None}))

    def test_legacy_empty_sha_rejected_by_schema(self):
        """空串不再能跳过哈希校验；必须是 64 位十六进制。"""
        self.assertTrue(self._binding_errors(
            {"node_id": "138", "field": "text", "expected_artifact_sha256": ""}))
        self.assertTrue(self._binding_errors(
            {"node_id": "138", "field": "text", "expected_artifact_sha256": "abc"}))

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
