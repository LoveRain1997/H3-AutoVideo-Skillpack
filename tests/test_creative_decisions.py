# -*- coding: utf-8 -*-
"""creative_decisions.json 的机器校验。

两件事都要测到：
  1. 自洽——必填段、理由、summary 计数；
  2. 对齐——workflow_capability 声明某能力可用时，当前引擎基线是否真有这个入口。

以前只有 schema 和文档，没有任何代码读它；声明 addguide 可用也不会有人拦。
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "final_format.py"
PROFILES = REPO / "templates" / "tela" / "profiles.json"
TELA_TEMPLATE = REPO / "templates" / "tela" / "tela-video-ref2va.json"


def tela_evidence(slot="ref_video_0", *, template=TELA_TEMPLATE) -> dict:
    return {
        "engine": "tela", "template": str(template),
        "sha256": hashlib.sha256(template.read_bytes()).hexdigest(),
        "slot": slot, "version": "0.5.4", "active": True, "reachable": True,
    }


def base_doc():
    return {
        "schema_version": 1,
        "mode": "drama",
        "boundaries": [{
            "from": "S01", "to": "S02",
            "transition": {"decision": "use", "type": "normal_reference", "reason": "同一人同机位"},
            "addguide": {"decision": "not_use", "reason": "普通参考图够用"},
        }],
        "reference_frames": [{
            "segment": "S02", "purpose": "visual_consistency",
            "source": "reference_map_image", "decision": "use", "reason": "保持脸与服装",
        }],
        "visual_effects": [],
        "lora": [{"decision": "not_use", "reason": "本片不追风格化"}],
        "workflow_capability": [{"feature": "guide_video", "available": True,
                                 "evidence": tela_evidence()}],
        "summary": {"use": 2, "not_use": 2, "unsupported": 0, "needs_user_confirmation": 0},
    }


class DecisionsCheckTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3dec_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def run_decisions(self, doc) -> subprocess.CompletedProcess:
        p = self.root / "creative_decisions.json"
        p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        return subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL),
                               "--decisions", str(p), "--json"],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=dict(os.environ))

    def out(self, r):
        """--json 的 stdout 里前面还有逐条人类可读行，取出第一个完整 JSON 对象。"""
        dec = json.JSONDecoder()
        s = r.stdout
        for i, ch in enumerate(s):
            if ch != "{":
                continue
            try:
                obj, _ = dec.raw_decode(s[i:])
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and "checks" in obj:
                return obj
        raise AssertionError(f"stdout 里没有校验结果 JSON：{r.stdout[:300]}")

    def test_self_consistent_document_passes(self):
        r = self.run_decisions(base_doc())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_missing_section_is_error(self):
        doc = base_doc()
        del doc["workflow_capability"]
        r = self.run_decisions(doc)
        self.assertEqual(r.returncode, 1)
        codes = {e["code"] for e in self.out(r)["errors"]}
        self.assertIn("E_DECISIONS_MISSING", codes)

    def test_summary_must_match_actual_entries(self):
        doc = base_doc()
        doc["summary"]["use"] = 99
        r = self.run_decisions(doc)
        self.assertEqual(r.returncode, 1)
        self.assertIn("E_DECISIONS_SUMMARY", {e["code"] for e in self.out(r)["errors"]})

    def test_not_use_also_needs_a_reason(self):
        doc = base_doc()
        doc["lora"][0]["reason"] = "  "
        r = self.run_decisions(doc)
        self.assertEqual(r.returncode, 1)
        self.assertIn("E_DECISIONS_REASON", {e["code"] for e in self.out(r)["errors"]})

    def test_claiming_addguide_is_rejected_on_this_baseline(self):
        """0.5.4 没有 --guides；写 available=true 必须被拦，而不是静默通过。"""
        doc = base_doc()
        doc["workflow_capability"] = [{"feature": "addguide", "available": True,
                                       "evidence": "导演觉得能用"}]
        r = self.run_decisions(doc)
        self.assertEqual(r.returncode, 1)
        err = next(e for e in self.out(r)["errors"] if e["code"] == "E_DECISIONS_CAPABILITY")
        self.assertIn("video.control_guides", err["detail"])

    def test_claiming_guide_video_is_allowed(self):
        """引导视频走 --ref，基线支持，不该被误拦。"""
        r = self.run_decisions(base_doc())
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_unregistered_feature_is_a_note_not_an_error(self):
        doc = base_doc()
        doc["workflow_capability"] = [{"feature": "particles", "available": True, "evidence": "后期加"}]
        r = self.run_decisions(doc)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue(any("particles" in n["detail"] for n in self.out(r)["notes"]))

    def test_cf_default_bypassed_video_loader_cannot_be_claimed_available(self):
        """节点存在但 mode=4：证据声称 active=true 必须被工作流事实推翻。"""
        wf = REPO / "templates" / "dance-default-workflow" / "工作流-ui.json"
        doc = base_doc()
        doc["workflow_capability"] = [{
            "feature": "guide_video", "available": True,
            "evidence": {
                "engine": "comfyui", "workflow": str(wf),
                "sha256": hashlib.sha256(wf.read_bytes()).hexdigest(),
                "node_id": "154", "class_type": "VHS_LoadVideo",
                "active": True, "reachable": True, "consumer_path": ["136"],
            },
        }]
        r = self.run_decisions(doc)
        self.assertEqual(r.returncode, 1)
        err = next(e for e in self.out(r)["errors"] if e["code"] == "E_DECISIONS_CAPABILITY")
        self.assertIn("mode=4", err["detail"])

    def test_cf_derived_active_loader_is_accepted(self):
        wf = self.root / "derived-workflow.json"
        wf.write_text(json.dumps({
            "nodes": [
                {"id": 154, "type": "VHS_LoadVideo", "mode": 0},
                {"id": 136, "type": "MiniMaxH3ReferenceToVideo", "mode": 0},
                {"id": 999, "type": "SaveVideo", "mode": 0},
            ],
            "links": [
                [1, 154, 0, 136, 0, "IMAGE"],
                [2, 136, 0, 999, 0, "IMAGE"],
            ],
        }), encoding="utf-8")
        doc = base_doc()
        doc["workflow_capability"] = [{
            "feature": "guide_video", "available": True,
            "evidence": {
                "engine": "comfyui", "workflow": str(wf),
                "sha256": hashlib.sha256(wf.read_bytes()).hexdigest(),
                "node_id": "154", "class_type": "VHS_LoadVideo",
                "active": True, "reachable": True,
                "consumer_path": ["154", "136", "999"],
            },
        }]
        r = self.run_decisions(doc)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_tela_evidence_with_missing_slot_is_rejected(self):
        doc = base_doc()
        doc["workflow_capability"] = [{
            "feature": "addguide", "available": True,
            "evidence": tela_evidence("guides"),
        }]
        r = self.run_decisions(doc)
        self.assertEqual(r.returncode, 1)
        err = next(e for e in self.out(r)["errors"] if e["code"] == "E_DECISIONS_CAPABILITY")
        self.assertIn("guides", err["detail"])


if __name__ == "__main__":
    unittest.main()
