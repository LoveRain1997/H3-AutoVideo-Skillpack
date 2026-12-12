#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""能力位登记与 resolve --task（P0-1）的回归。

只验登记与解析逻辑，不启动 tela、不跑 doctor、不碰模型。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "tela_env.py"
PROFILES = REPO / "templates" / "tela" / "profiles.json"

SIX = ("task_mode", "weight", "hardware", "input_slots", "conflicts", "consumed_by")


def run(*args: str, profiles: Path | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    if profiles is not None:
        env["H3_TELA_PROFILES"] = str(profiles)
    return subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), *args],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)


def units() -> dict:
    return json.loads(PROFILES.read_text(encoding="utf-8"))["capability_units"]["units"]


class RegistryShapeTests(unittest.TestCase):
    def test_fifteen_units_registered(self):
        self.assertEqual(len(units()), 15)

    def test_every_unit_declares_the_six_items(self):
        for name, u in units().items():
            for key in SIX:
                self.assertIn(key, u, f"{name} 缺 {key}")

    def test_weight_is_registered_as_a_pair(self):
        for name, u in units().items():
            w = u.get("weight") or {}
            self.assertEqual(bool(w.get("checkpoint")), bool(w.get("quant")),
                             f"{name} 的权重与量化必须成对")

    def test_no_unit_claims_verified_without_evidence(self):
        """标了 verified 就必须有真跑证据，否则就是自己给自己发证。"""
        for name, u in units().items():
            if u.get("status") == "verified":
                self.assertTrue(u.get("evidence"), f"{name} 标了 verified 却没有 evidence")

    def test_units_with_consumer_have_workflow(self):
        """有消费阶段的视频/音频能力必须指向真实模板文件。"""
        for name, u in units().items():
            if u.get("consumed_by") and u.get("weight", {}).get("checkpoint") and name.startswith("video."):
                wf = u.get("workflow")
                self.assertTrue(wf, f"{name} 有消费者却没有模板")
                self.assertTrue((REPO / wf).is_file(), f"{name} 的模板不存在：{wf}")

    def test_every_unit_records_upstream_basis(self):
        """登记必须写明这条能力在当前基线上到底存不存在，不能只凭旧版源码推断。"""
        for name, u in units().items():
            upstream = u.get("upstream") or {}
            self.assertEqual(upstream.get("version"), "0.5.4", f"{name} 缺基线版本")
            self.assertIn(upstream.get("supported"), (True, False, "unverified"), name)
            self.assertTrue(upstream.get("evidence"), f"{name} 没有给依据")

    def test_units_absent_in_0_5_4_carry_no_params(self):
        """0.5.4 没有的能力必须显式记 absence，且不许挂任何上游参数。"""
        absent = {n for n, u in units().items()
                  if (u.get("upstream") or {}).get("supported") is False}
        self.assertEqual(absent, {"video.multi_audio", "video.upscale",
                                  "image.upscale", "video.control_guides"})
        for name in absent:
            self.assertEqual(units()[name]["upstream"]["params"], [], name)

    def test_fl2va_records_measured_conflict_with_ref(self):
        """0.5.4 实测：首尾帧单独可用，与 --ref 同用一律被 CLI 拒绝。

        这条曾经是「帮助没写、本地预检没出处」的悬置项；矩阵 B 跑完后必须落成
        事实，否则登记会一直停在 unverified，把已经跑通的能力藏起来。
        """
        unit = units()["video.fl2va"]
        self.assertIs(unit["upstream"]["supported"], True)
        self.assertEqual(unit["status"], "degraded")
        conflicts = " ".join(unit["conflicts"])
        self.assertIn("cannot be combined with --ref", conflicts)
        self.assertIn("tela-compat-matrix.md", conflicts)


class ResolveBehaviourTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.tmp = Path(self.td.name)

    def tearDown(self):
        self.td.cleanup()

    def _synthetic(self, *, status: str, workflow: str | None,
                   evidence: list[str] | None = None) -> Path:
        doc = json.loads(PROFILES.read_text(encoding="utf-8"))
        unit = doc["capability_units"]["units"]["video.ref2va"]
        unit["status"] = status
        unit["workflow"] = workflow
        unit["evidence"] = evidence or []
        f = self.tmp / "profiles.json"
        f.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        return f

    def test_unverified_capability_is_refused(self):
        r = run("resolve", "--task", "video.ref2va", "--json")
        self.assertEqual(r.returncode, 1)
        doc = json.loads(r.stdout)
        self.assertFalse(doc["ok"])
        self.assertEqual(doc["next_action"], "VERIFY_CAPABILITY")
        self.assertIsNone(doc["selected_model"])

    def test_incomplete_registration_is_reported_separately(self):
        # 样本换成还没有消费阶段的 image.multi_ref：image.t2i 已真跑并接上 Runner，
        # 不能再拿它当「注册不全」的例子。
        r = run("resolve", "--task", "image.multi_ref", "--json")
        self.assertEqual(r.returncode, 1)
        doc = json.loads(r.stdout)
        self.assertEqual(doc["next_action"], "FIX_CAPABILITY_REGISTRATION")
        self.assertIn("consumed_by", [m["item"] for m in doc["missing"]])

    def test_absent_on_baseline_is_not_reported_as_registration_gap(self):
        """0.5.4 没有 --upscaler/--guides/多音频，补登记也不会让它可用。"""
        r = run("resolve", "--task", "video.upscale", "--json")
        self.assertEqual(r.returncode, 1)
        doc = json.loads(r.stdout)
        self.assertEqual(doc["next_action"], "UNAVAILABLE_ON_BASELINE")
        self.assertEqual([m["item"] for m in doc["missing"]], ["upstream"])
        self.assertIn("--upscaler", doc["missing"][0]["reason"])

    def test_capabilities_summary_reports_absence_first(self):
        r = run("capabilities", "--json")
        self.assertEqual(r.returncode, 0)
        rows = {u["task"]: u for u in json.loads(r.stdout)["units"]}
        for name in ("video.upscale", "image.upscale", "video.multi_audio",
                     "video.control_guides"):
            self.assertEqual(rows[name]["next_action"], "UNAVAILABLE_ON_BASELINE", name)
            self.assertIs(rows[name]["upstream_supported"], False, name)
        self.assertNotEqual(rows["video.ref2va"]["next_action"], "UNAVAILABLE_ON_BASELINE")

    def test_unknown_task_lists_known_tasks(self):
        r = run("resolve", "--task", "nope.xyz", "--json")
        self.assertEqual(r.returncode, 2)
        doc = json.loads(r.stdout)
        self.assertEqual(doc["next_action"], "FIX_CAPABILITY_REGISTRATION")
        self.assertEqual(len(doc["known_tasks"]), 15)

    def test_verified_without_workflow_needs_dependencies(self):
        p = self._synthetic(status="verified", workflow=None, evidence=["run-001"])
        r = run("resolve", "--task", "video.ref2va", "--json", profiles=p)
        self.assertEqual(r.returncode, 1)
        doc = json.loads(r.stdout)
        self.assertEqual(doc["next_action"], "RESOLVE_DEPENDENCIES")
        self.assertIn("workflow", [m["item"] for m in doc["missing"]])

    def test_verified_and_complete_is_ready(self):
        p = self._synthetic(status="verified",
                            workflow="templates/tela/tela-video-ref2va.json",
                            evidence=["run-001"])
        r = run("resolve", "--task", "video.ref2va", "--json", profiles=p)
        self.assertEqual(r.returncode, 0, r.stdout)
        doc = json.loads(r.stdout)
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["next_action"], "READY")
        self.assertEqual(doc["selected_model"],
                         "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors")
        self.assertTrue(doc["quant"])

    def test_half_registered_weight_is_rejected(self):
        """只写 checkpoint 不写 quant，等于不知道要请求什么量化。"""
        doc = json.loads(PROFILES.read_text(encoding="utf-8"))
        unit = doc["capability_units"]["units"]["video.ref2va"]
        unit["weight"] = {"checkpoint": unit["weight"]["checkpoint"], "quant": None}
        f = self.tmp / "half.json"
        f.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        r = run("resolve", "--task", "video.ref2va", "--json", profiles=f)
        self.assertEqual(r.returncode, 1)
        out = json.loads(r.stdout)
        self.assertEqual(out["next_action"], "FIX_CAPABILITY_REGISTRATION")
        self.assertIn("weight", [m["item"] for m in out["missing"]])


class UnifiedEntryTests(unittest.TestCase):
    """h3av tela 是唯一入口；子命令必须转发到同一套登记，不许另起口径。"""

    H3AV = REPO / "scripts" / "h3av.py"

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        return subprocess.run([sys.executable, "-I", "-X", "utf8", str(self.H3AV), *args],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env)

    def test_capabilities_lists_all_units(self):
        r = self._run("tela", "capabilities", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        doc = json.loads(r.stdout)
        self.assertEqual(doc["schema"], "tela-capabilities/v1")
        self.assertEqual(doc["count"], 15)
        self.assertEqual({u["task"] for u in doc["units"]}, set(units()))

    def test_resolve_through_entry_matches_direct_call(self):
        r = self._run("tela", "resolve", "--task", "video.ref2va", "--json")
        self.assertEqual(r.returncode, 1)
        doc = json.loads(r.stdout)
        self.assertEqual(doc["next_action"], "VERIFY_CAPABILITY")

    def test_resolve_without_task_is_a_usage_error(self):
        r = self._run("tela", "resolve", "--json")
        self.assertEqual(r.returncode, 2)

    def test_capabilities_text_mode_names_every_unit(self):
        r = self._run("tela", "capabilities")
        self.assertEqual(r.returncode, 0, r.stderr)
        for task in units():
            self.assertIn(task, r.stdout)


class TemplateContractTests(unittest.TestCase):
    """模板的键必须是 Tela 认的字段。写错一个键不会被报错，只会被静默忽略。"""

    # run_all.TELA_JSON_FIELDS + 四族映射槽 + 单节点模板的固定键
    KNOWN = {
        "checkpoint", "quant", "lora", "spark", "audio", "sampler", "cfg", "shift",
        "steps", "knots", "size", "crf", "pix_fmt", "preset", "prompt", "prompt_neg", "seed",
        "frames", "width", "height", "first_frame", "last_frame", "image_vae",
        "ref_mask", "ref_cache", "remake", "pins", "keyframe_until", "vram_budget",
        "dwd_adapter", "chain_last_frame", "ref_audio_0",
    } | {f"ref_image_{i}" for i in range(8)} | {f"ref_video_{i}" for i in range(4)}

    def _inputs(self, rel: str) -> dict:
        doc = json.loads((REPO / rel).read_text(encoding="utf-8"))
        self.assertEqual(len(doc), 1, f"{rel} 应当只有一个节点")
        node = next(iter(doc.values()))
        return node["class_type"], node["inputs"]

    def test_every_template_key_is_a_known_field(self):
        for rel in sorted(p.relative_to(REPO).as_posix()
                          for p in (REPO / "templates" / "tela").rglob("*.json")
                          if p.name != "profiles.json"):
            cls, ins = self._inputs(rel)
            self.assertIn(cls, ("TelaVideo", "TelaImage"), rel)
            unknown = set(ins) - self.KNOWN
            self.assertFalse(unknown, f"{rel} 里有 Tela 不认识的键：{sorted(unknown)}")

    def test_mode_templates_only_carry_their_own_frame_slot(self):
        self.assertIn("first_frame", self._inputs("templates/tela/tela-video-i2va.json")[1])
        self.assertNotIn("last_frame", self._inputs("templates/tela/tela-video-i2va.json")[1])
        self.assertIn("last_frame", self._inputs("templates/tela/tela-video-l2va.json")[1])
        self.assertNotIn("first_frame", self._inputs("templates/tela/tela-video-l2va.json")[1])
        fl = self._inputs("templates/tela/tela-video-fl2va.json")[1]
        self.assertIn("first_frame", fl)
        self.assertIn("last_frame", fl)

    def test_mode_templates_carry_no_ref_slots(self):
        """首尾帧与参考能否同用未实测，模板里先不放参考槽，免得默认组合撞预检。"""
        for name in ("tela-video-i2va.json", "tela-video-l2va.json", "tela-video-fl2va.json"):
            ins = self._inputs(f"templates/tela/{name}")[1]
            self.assertFalse([k for k in ins if k.startswith("ref_")], name)

    def test_mode_templates_leave_lora_undecided(self):
        """lcm 6 步要蒸馏 LoRA，int8 上又只收 :branch/:ref；选谁没定就别填假值。"""
        for name in ("tela-video-i2va.json", "tela-video-l2va.json", "tela-video-fl2va.json"):
            ins = self._inputs(f"templates/tela/{name}")[1]
            self.assertNotIn("lora", ins, f"{name} 不许先塞一个占位 LoRA")
            self.assertEqual(ins["sampler"], "lcm", name)

    def test_mode_templates_respect_tela_grid(self):
        """73 = 17*4+5，832/480 都是 32 的倍数；写错就被 Tela 静默取整。"""
        for name in ("tela-video-i2va.json", "tela-video-l2va.json", "tela-video-fl2va.json"):
            ins = self._inputs(f"templates/tela/{name}")[1]
            self.assertEqual((ins["frames"] - 5) % 17, 0, name)
            self.assertEqual(ins["width"] % 32, 0, name)
            self.assertEqual(ins["height"] % 32, 0, name)

    def test_every_registered_workflow_exists(self):
        for name, u in units().items():
            wf = u.get("workflow")
            if wf:
                self.assertTrue((REPO / wf).is_file(), f"{name} 的模板不存在：{wf}")


class DriftTests(unittest.TestCase):
    """登记要对得上当前二进制的 --help。用注入文本，不跑引擎。"""

    FULL = ("--prompt <t> --prompt-neg <t> --ref <p> --quant <q> --image-vae <v> --frames <n> "
            "--first-frame <p> --last-frame <p> --audio <m> --mask <p> --denoise <d> "
            "--shots <f>")

    def _drift(self, text: str):
        r = run("drift", "--json", "--help-text", text)
        return r, json.loads(r.stdout)

    def test_consistent_registry_has_no_drift(self):
        r, doc = self._drift(self.FULL)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["drifting"], 0)

    def test_missing_param_is_reported_as_drift(self):
        r, doc = self._drift(self.FULL.replace("--shots <f>", ""))
        self.assertEqual(r.returncode, 1)
        rows = {u["task"]: u for u in doc["units"]}
        self.assertEqual(rows["video.shots"]["verdict"], "drift")
        self.assertEqual(rows["video.shots"]["missing"], ["--shots"])

    def test_absent_units_stay_absent_when_help_lacks_them(self):
        r, doc = self._drift(self.FULL)
        rows = {u["task"]: u for u in doc["units"]}
        for name in ("video.upscale", "image.upscale", "video.multi_audio",
                     "video.control_guides"):
            self.assertEqual(rows[name]["verdict"], "absent", name)

    def test_excluded_params_are_not_counted_as_unregistered(self):
        """refmod/concept 是明确不开放的决定，不是漏登记；两者必须分开报。"""
        r, doc = self._drift(self.FULL + " --refmod <n> --concept <c>")
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("--refmod", doc["unregistered_params"])
        self.assertNotIn("--concept", doc["unregistered_params"])
        self.assertEqual(doc["excluded_params"]["--refmod"], "refmod")
        self.assertEqual(doc["excluded_params"]["--concept"], "concept")
        # 通用管道项既不算未登记，也不算不开放
        self.assertNotIn("--prompt", doc["unregistered_params"])
        self.assertNotIn("--prompt", doc["excluded_params"])

    def test_unregistered_still_lists_unknown_params(self):
        """真正没登记过的能力开关仍要报出来，别被 excluded 机制吃掉。"""
        r, doc = self._drift(self.FULL + " --brand-new-switch <x>")
        self.assertEqual(r.returncode, 0)
        self.assertIn("--brand-new-switch", doc["unregistered_params"])


if __name__ == "__main__":
    unittest.main()
