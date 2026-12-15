"""Workflow Profile 合同与只读校验器静态测试。

**纯静态**：不启动 ComfyUI/Tela、不提交生成、不占 GPU（用户约束）。
覆盖：schema 合同、源产物哈希、ID 引用、证据分层、职责边界、变异拒绝。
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

from tools import workflow_profile as wp  # noqa: E402


class ProfileContractTests(unittest.TestCase):
    def test_all_profiles_pass_non_strict(self):
        errors, warnings = wp.check_all(strict=False)
        self.assertEqual(errors, [])
        self.assertTrue(warnings)  # candidate 草案如实带未定警告

    def test_strict_rejects_pending_fields(self):
        errors, warnings = wp.check_all(strict=True)
        self.assertTrue(any("PENDING" in e or "未随包" in e for e in errors))

    def test_ref2va_source_sha_matches_disk(self):
        profile = wp._load(wp.PROFILE_DIR / "cf.h3.ref2va.standard.json")
        src = profile["artifacts"]["source"]
        self.assertEqual(src["sha256"],
                         wp._sha(REPO / src["file"]))

    def test_tela_source_sha_matches_disk(self):
        profile = wp._load(wp.PROFILE_DIR / "tela.h3.ref2va.json")
        src = profile["artifacts"]["source"]
        self.assertEqual(src["kind"], "tela_profile_template")
        self.assertEqual(src["sha256"], wp._sha(REPO / src["file"]))

    def test_no_windowed_profile_exists(self):
        """职责边界：Windowed 是 Strategy，不应有独立 Profile。"""
        ids = [p.get("id", "") for p in wp.list_profiles()["profiles"]]
        self.assertFalse(any("windowed" in i for i in ids))
        strategy_ids = [s.get("id", "") for s in wp.list_profiles()["strategies"]]
        self.assertIn("tela.windowed_long_video", strategy_ids)

    def test_addguide_is_strategy_with_recipe_ref(self):
        strategy = wp._load(wp.STRATEGY_DIR / "cf.addguide_continuation.json")
        self.assertEqual(strategy["requirements"]["recipes"], ["R-005"])
        self.assertEqual(strategy["requirements"]["engine"], ["comfyui"])
        self.assertEqual(strategy["failure_policy"]["unsupported_engine"], "block")
        ids = [p.get("id", "") for p in wp.list_profiles()["profiles"]]
        self.assertFalse(any("addguide" in i for i in ids))

    def test_evidence_levels_are_stratified(self):
        """静态/build 证据不得冒充 runtime/visual 已验证。"""
        order = ("documented", "static_verified", "build_verified",
                 "runtime_verified", "visual_verified")
        for p in wp.list_profiles()["profiles"]:
            ev = p["evidence"]
            for stage in ("static_analysis", "build"):
                level = ev[stage]["level"]
                self.assertIn(level, ("unknown",) + order[:3],
                              f"{p['id']}.{stage} 不得标 runtime/visual 等级")
            for stage in ("runtime", "visual"):
                level = ev[stage]["level"]
                self.assertIn(level, ("unknown",) + order,
                              f"{p['id']}.{stage} 等级非法：{level}")


class ProfileMutationTests(unittest.TestCase):
    """变异：错配/缺失/越级必须在正确层拒绝。"""

    def setUp(self):
        self.base = wp._load(wp.PROFILE_DIR / "cf.h3.ref2va.standard.json")

    def test_unknown_model_reference_rejected(self):
        p = copy.deepcopy(self.base)
        p["model_compatibility"]["profiles"] = ["model_that_does_not_exist"]
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("[reference]" in e and "Model" in e for e in errors))

    def test_unknown_capability_rejected(self):
        p = copy.deepcopy(self.base)
        p["capability_realization"][0]["capability_id"] = "video.h3.not_a_capability"
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("[reference]" in e and "DICI" in e for e in errors))

    def test_hamming_corrupted_sha_rejected(self):
        p = copy.deepcopy(self.base)
        sha = p["artifacts"]["source"]["sha256"]
        p["artifacts"]["source"]["sha256"] = (
            "0" if sha[0] != "0" else "1") + sha[1:]
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("sha256 与磁盘不一致" in e for e in errors))

    def test_visual_without_runtime_rejected(self):
        p = copy.deepcopy(self.base)
        p["evidence"]["visual"]["level"] = "visual_verified"
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("[evidence]" in e and "runtime_verified" in e
                            for e in errors))

    def test_windowed_profile_shape_rejected(self):
        p = copy.deepcopy(self.base)
        p["id"] = "tela.h3.windowed"
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("[boundary]" in e and "Execution Strategy" in e
                            for e in errors))

    def test_addguide_profile_shape_rejected(self):
        p = copy.deepcopy(self.base)
        p["id"] = "cf.h3.addguide.continuation"
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("[boundary]" in e for e in errors))

    def test_active_with_unknown_evidence_rejected(self):
        p = copy.deepcopy(self.base)
        p["lifecycle"] = "active"
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("lifecycle=active" in e for e in errors))

    def test_bad_schema_version_rejected(self):
        p = copy.deepcopy(self.base)
        p["schema_version"] = "workflow-profile/v0"
        errors, _ = wp.check_profile(p)
        self.assertTrue(any("[schema]" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
