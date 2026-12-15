# -*- coding: utf-8 -*-
"""步骤台账：`DONE` 必须被阅读回执证明，`SKIPPED` 必须有理由码。

这不是“让 AI 更努力地反省”，是把反省变成可失败的行。被防的具体事故形态：
G1/G2/G3 三行都写 PASS、审计依据是自由文本，而必读文件只是扫了一眼（或根本没读），
门禁全绿。台账把这种“模糊执行”变成一条可判定的矛盾：台账说读了，回执说没读全。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import prompt_audit_ledger as pal  # noqa: E402

ROUTE = "drama"
REQUIRED = pal.required_paths(ROUTE)
assert REQUIRED, "reading contract for drama must not be empty"
FILE = REQUIRED[0]
TOTAL = 400


def receipt(root: Path, entries: list[dict]) -> None:
    p = root / "task" / "reading-receipt.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"schema_version": "reading-receipt/v1",
                             "route": ROUTE, "files": entries}, ensure_ascii=False),
                 encoding="utf-8")


def full_entry(rel: str) -> dict:
    return {"path": rel, "sha256": "0" * 64, "total_lines": TOTAL,
            "covered_lines": f"1-{TOTAL}", "full": True, "why": "test"}


def ledger(*rows: str) -> str:
    return ("# audit\n\n审计对象：x\n审计依据：y\n\n## G1 — Design Readiness\n\n"
            "## G2 — Batch Prompt Integrity\n\n## G3 — Whole-Work Consistency\n\n"
            "## 步骤台账\n\n| 步骤 | 状态 | 依据 | 跳过理由码 |\n|---|---|---|---|\n"
            + "\n".join(rows) + "\n")


def codes(issues: list[dict], level: str | None = None) -> list[str]:
    return [i["code"] for i in issues if level is None or i["level"] == level]


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_project_requires_complete_ledger(self):
        (self.root / "project.manifest.json").write_text(
            json.dumps({"require_prompt_ledger": True}), encoding="utf8")
        receipt(self.root, [full_entry(rel) for rel in REQUIRED])
        self.assertIn("E_AUDIT_LEDGER_MISSING", codes(pal.audit(self.root, ROUTE, "PASS")))
        rows = [f"| {rel} | DONE | task/design.md | |" for rel in REQUIRED]
        self.assertIn("E_AUDIT_REQUIRED_READING",
                      codes(pal.audit(self.root, ROUTE, ledger(*rows[1:]))))
        self.assertEqual(pal.audit(self.root, ROUTE, ledger(*rows)), [])

    def test_missing_ledger_is_a_note_not_a_block(self):
        """旧回执没有台账：只提示，不拦。否则历史工程会一夜之间全红。"""
        issues = pal.audit(self.root, ROUTE, "# audit\n\n## G1 — Design Readiness\n")
        self.assertEqual(codes(issues), ["N_AUDIT_LEDGER_MISSING"])
        self.assertEqual(codes(issues, "error"), [])

    def test_done_backed_by_full_receipt_is_clean_for_that_row(self):
        receipt(self.root, [full_entry(FILE)])
        text = ledger(f"| {FILE} | DONE | 回执 fields[] covered_lines=1-{TOTAL} | |")
        issues = pal.audit(self.root, ROUTE, text)
        self.assertEqual(codes(issues, "error"), [])

    def test_done_with_partial_receipt_is_rejected(self):
        """台账说读完，回执只有前 10 行——这正是“扫一眼就写 DONE”。"""
        receipt(self.root, [{"path": FILE, "sha256": "0" * 64, "total_lines": TOTAL,
                             "covered_lines": "1-10", "full": False, "why": "test"}])
        text = ledger(f"| {FILE} | DONE | 我读完了 | |")
        issues = pal.audit(self.root, ROUTE, text)
        self.assertIn("E_AUDIT_LEDGER_DONE_UNVERIFIED", codes(issues, "error"))
        self.assertIn(FILE, " ".join(i["message"] for i in issues))

    def test_done_without_receipt_entry_is_rejected(self):
        text = ledger(f"| {FILE} | DONE | 凭记忆 | |")
        issues = pal.audit(self.root, ROUTE, text)
        self.assertIn("E_AUDIT_LEDGER_DONE_UNVERIFIED", codes(issues, "error"))

    def test_done_without_evidence_is_rejected(self):
        receipt(self.root, [full_entry(FILE)])
        text = ledger(f"| {FILE} | DONE | | |")
        issues = pal.audit(self.root, ROUTE, text)
        self.assertIn("E_AUDIT_LEDGER_EVIDENCE_MISSING", codes(issues, "error"))

    def test_skip_needs_allowed_reason(self):
        ok = pal.audit(self.root, ROUTE, ledger("| 音乐拍点分析 | SKIPPED | 无音轨 | ROUTE_NOT_APPLICABLE |"))
        self.assertEqual(codes(ok, "error"), [])

    def test_skip_without_reason_is_rejected(self):
        issues = pal.audit(self.root, ROUTE, ledger("| 音乐拍点分析 | SKIPPED | 时间不够 | |"))
        self.assertIn("E_AUDIT_LEDGER_SKIP_NO_REASON", codes(issues, "error"))

    def test_skip_with_bogus_reason_is_rejected(self):
        issues = pal.audit(self.root, ROUTE, ledger("| 音乐拍点分析 | SKIPPED | 懒 | LATER |"))
        self.assertIn("E_AUDIT_LEDGER_SKIP_NO_REASON", codes(issues, "error"))

    def test_not_yet_run_cannot_ride_along_with_pass(self):
        issues = pal.audit(self.root, ROUTE, ledger("| G2 独立审计 | SKIPPED | 还没做 | NOT_YET_RUN |"))
        self.assertIn("E_AUDIT_LEDGER_SKIPPED_REQUIRED", codes(issues, "error"))

    def test_unknown_state_is_rejected(self):
        issues = pal.audit(self.root, ROUTE, ledger("| 音乐拍点分析 | DONE_ISH | x | |"))
        self.assertIn("E_AUDIT_LEDGER_STATE_UNKNOWN", codes(issues, "error"))

    def test_bare_filename_does_not_count_as_coverage(self):
        """只写 SKILL.md 会撞上多个文件，不能算覆盖了某一条必读。"""
        receipt(self.root, [full_entry(FILE)])
        issues = pal.audit(self.root, ROUTE, ledger("| SKILL.md | DONE | 读了 | |"))
        self.assertIn("N_AUDIT_LEDGER_INCOMPLETE", codes(issues, "note"))

    def test_uncovered_required_files_are_listed(self):
        text = ledger(f"| {FILE} | DONE | 回执 | |")
        issues = pal.audit(self.root, ROUTE, text)
        incomplete = [i for i in issues if i["code"] == "N_AUDIT_LEDGER_INCOMPLETE"]
        self.assertTrue(incomplete, "至少应报出未登记的必读文件")
        self.assertTrue(all(any(r in i["message"] for r in REQUIRED) for i in incomplete))

    def test_placeholder_rows_are_rejected(self):
        issues = pal.audit(self.root, ROUTE, ledger("| <必读文件> | <DONE / SKIPPED> | <依据> | |"))
        self.assertIn("E_AUDIT_LEDGER_PLACEHOLDER", codes(issues, "error"))


if __name__ == "__main__":
    unittest.main()
