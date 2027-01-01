# -*- coding: utf-8 -*-
"""LoRA decision: director-recorded enable without user flag, explicit disable, candidate brief."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import lora_decision as ld  # noqa: E402
import gen_build_config as gb  # noqa: E402


class LoraDecisionProtocol(unittest.TestCase):
    def test_enable_without_user_flag_is_valid(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "dummy.safetensors").write_bytes(b"x")
            dec = ld.Decision(
                path=str(root / "lora_decision.json"),
                schema_version=2,
                status="approved",
                source_dir=str(root),
                candidates=[{
                    "id": "a", "lora_file": "dummy.safetensors", "decision": "enable",
                    "final_strength": 1.0, "final_clip_strength": None,
                }],
            )
            self.assertEqual(ld.validate(dec, root), [])
            self.assertEqual([r.lora_file for r in dec.requests()], ["dummy.safetensors"])

    def test_all_disabled_is_explicit_no_lora(self):
        dec = ld.Decision(
            path="x", schema_version=2, status="approved",
            candidates=[{"id": "a", "lora_file": "dummy.safetensors", "decision": "disable"}],
        )
        self.assertEqual(ld.validate(dec), [])

    def test_brief_reads_metadata_and_filters(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "guofeng.safetensors").write_bytes(b"x")
            (root / "guofeng.metadata.json").write_text(json.dumps({
                "base_model": "MiniMax H3",
                "civitai": {"trainedWords": ["古风宅舞"]},
                "modelDescription": "<p>Fast-paced guofeng wutao dance LoRA, strength 1.0</p>",
            }, ensure_ascii=False), encoding="utf-8")
            rows = ld.brief_candidates(root, query="宅舞")
            self.assertEqual([r["file"] for r in rows], ["guofeng.safetensors"])
            self.assertEqual(rows[0]["base_model"], "MiniMax H3")
            self.assertEqual(rows[0]["recommendation"].get("model_strength"), 1.0)
            self.assertIn("古风宅舞", rows[0]["trigger_words"])
            self.assertEqual(ld.brief_candidates(root, query="不存在的关键词"), [])

    def test_project_default_candidate_is_not_output_default(self):
        defaults = gb.package_output_defaults()
        self.assertNotIn("loras", defaults)
        doc = json.loads((REPO / "config/project-defaults.json").read_text(encoding="utf-8"))
        by_role = {x.get("role"): x for x in doc["cf_video"]["loras"] if isinstance(x, dict)}
        self.assertIs(by_role["dance_beat_slider"].get("required"), False)
        self.assertIs(by_role["dance"].get("required"), False)


if __name__ == "__main__":
    unittest.main()
