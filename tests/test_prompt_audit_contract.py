# -*- coding: utf-8 -*-
"""G1/G2/G3 prompt-audit receipt contract.

The gate may only check structure: the three audit chapters, target/basis, and
PASS verdicts.  It must not score the audit or scan camera/art keywords.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import check_deliverables as cd  # noqa: E402


VALID = """# H3 Prompt Audit — G1/G2/G3 回执

审计对象：prompts/seg001.md @ v1
审计依据：task/storyboard.json + task/master-prompt.md + Skill 原文
G1 结论：PASS
G2 结论：PASS
G3 结论：PASS

## G1 — Design Readiness

### 全片设计

- 结论：PASS
- 证据与定位：导演设计、时间轴、人物/表演/镜头/空间状态完整。

## G2 — Batch Prompt Integrity

### SEG01

- 结论：PASS
- 证据与定位：正文与 storyboard 的 camera/path 一致。
- 修复与 Final Recheck：无需修复。

## G3 — Whole-Work Consistency

### 全片

- 结论：PASS
- 证据与定位：段间人物、服装、机位交接一致。
- 修复与 Final Recheck：无需修复。
"""


class PromptAuditContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="h3promptaudit_"))
        self.path = self.tmp / "task" / "prompt-audit.md"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _check(self, text: str) -> cd.Result:
        self.path.write_text(text, encoding="utf-8")
        res = cd.Result()
        cd._check_prompt_audit(self.path, res)
        return res

    def test_contract_requires_receipt_for_all_h3_video_routes(self):
        contract = json.loads((REPO / "core" / "quality" / "route-units.json").read_text(encoding="utf-8"))
        for route in ("dance", "drama", "motion_transfer"):
            entry = contract["routes"][route]["artifact_contract"]["prompt_audit"]
            self.assertEqual(entry["path"], "task/prompt-audit.md")
            self.assertIn("prompts", entry["required_scopes"])

    def test_valid_receipt_passes(self):
        res = self._check(VALID)
        self.assertEqual(res.errors, [])

    def test_missing_g1_heading_blocks(self):
        res = self._check(VALID.replace("## G1 — Design Readiness", "## Ready"))
        self.assertTrue(any(e["code"] == "E_PROMPT_AUDIT_G1_MISSING" for e in res.errors))

    def test_missing_g2_heading_blocks(self):
        res = self._check(VALID.replace("## G2 — Batch Prompt Integrity", "## Batch"))
        self.assertTrue(any(e["code"] == "E_PROMPT_AUDIT_G2_MISSING" for e in res.errors))

    def test_missing_g3_heading_blocks(self):
        res = self._check(VALID.replace("## G3 — Whole-Work Consistency", "## Whole"))
        self.assertTrue(any(e["code"] == "E_PROMPT_AUDIT_G3_MISSING" for e in res.errors))

    def test_non_pass_verdict_blocks(self):
        res = self._check(VALID.replace("G2 结论：PASS", "G2 结论：NOT_RUN"))
        self.assertTrue(any(e["code"] == "E_PROMPT_AUDIT_G2_NOT_PASS" for e in res.errors))

    def test_missing_g1_verdict_blocks(self):
        res = self._check(VALID.replace("G1 结论：PASS\n", ""))
        self.assertTrue(any(e["code"] == "E_PROMPT_AUDIT_G1_VERDICT_MISSING" for e in res.errors))

    def test_missing_target_or_basis_blocks(self):
        res = self._check(VALID.replace("审计对象：prompts/seg001.md @ v1\n", ""))
        self.assertTrue(any(e["code"] == "E_PROMPT_AUDIT_FIELD_MISSING" for e in res.errors))

    def test_missing_verdict_blocks(self):
        res = self._check(VALID.replace("G3 结论：PASS\n", ""))
        self.assertTrue(any(e["code"] == "E_PROMPT_AUDIT_G3_VERDICT_MISSING" for e in res.errors))

    def test_template_placeholder_cannot_pass_gate(self):
        task = REPO / "templates" / "prompt-audit.template.md"
        res = self._check(task.read_text(encoding="utf-8"))
        codes = {e["code"] for e in res.errors}
        self.assertIn("E_PROMPT_AUDIT_FIELD_PLACEHOLDER", codes)
        for label in ("G1", "G2", "G3"):
            self.assertIn(f"E_PROMPT_AUDIT_{label}_PLACEHOLDER", codes)

    def test_placeholder_verdict_blocks_even_with_valid_chapters(self):
        res = self._check(VALID.replace(
            "G2 结论：PASS",
            "G2 结论：<PASS | FIX | BLOCK | NOT_RUN>",
        ))
        self.assertTrue(any(e["code"] == "E_PROMPT_AUDIT_G2_PLACEHOLDER" for e in res.errors))

    def test_placeholder_target_and_basis_block(self):
        res = self._check(VALID.replace(
            "审计依据：task/storyboard.json + task/master-prompt.md + Skill 原文",
            "审计依据：<填写母稿、storyboard/plan、素材、Skill 原文>",
        ))
        self.assertTrue(any(e["code"] == "E_PROMPT_AUDIT_FIELD_PLACEHOLDER" for e in res.errors))

    def test_current_prompt_set_requires_digest(self):
        prompt = self.tmp / "prompts" / "seg001.md"
        prompt.parent.mkdir(parents=True, exist_ok=True)
        prompt.write_text("## H3 BODY\n\nbody\n", encoding="utf-8")
        res = self._check(VALID)
        self.assertTrue(any(e["code"] == "E_PROMPT_AUDIT_DIGEST_MISSING" for e in res.errors))

    def test_stale_prompt_digest_blocks(self):
        prompt = self.tmp / "prompts" / "seg001.md"
        prompt.parent.mkdir(parents=True, exist_ok=True)
        prompt.write_text("## H3 BODY\n\nbody\n", encoding="utf-8")
        text = VALID.replace(
            "审计依据：",
            "审计对象 SHA256：" + "0" * 64 + "\n审计依据：",
        )
        res = self._check(text)
        self.assertTrue(any(e["code"] == "E_PROMPT_AUDIT_DIGEST_MISMATCH" for e in res.errors))

    def test_matching_prompt_digest_passes(self):
        prompt = self.tmp / "prompts" / "seg001.md"
        prompt.parent.mkdir(parents=True, exist_ok=True)
        prompt.write_text("## H3 BODY\n\nbody\n", encoding="utf-8")
        digest = cd.prompt_set_digest(self.tmp)
        text = VALID.replace(
            "审计依据：",
            f"审计对象 SHA256：{digest}\n审计依据：",
        )
        res = self._check(text)
        self.assertFalse(any(e["code"].startswith("E_PROMPT_AUDIT_DIGEST") for e in res.errors))


if __name__ == "__main__":
    unittest.main()
