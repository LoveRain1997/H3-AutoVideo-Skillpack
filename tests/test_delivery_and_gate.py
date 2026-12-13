# -*- coding: utf-8 -*-
"""Delivery-set and gate-state regressions (2026-12-09 review).

Three defects this pins down:
  * final_format used to glob only segNN.md, so a drama delivery of
    prompts/jobNN.md was never checked and the gate stayed green;
  * gate treated a missing prompt set as SKIP -> PASS, and read the capability
    registry as a dict while capability-registry/v1 ships a list;
  * a Picture declared the visual identity authority could still be
    re-described in words, contradicting the image it is meant to preserve.
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "tools" / "h3_rules"))

import final_format  # noqa: E402
import gate  # noqa: E402
import contracts  # noqa: E402

PLAN = {
    "schema_version": "drama-director-plan/v1",
    "plan_version": 1,
    "episode_engine": {"format": "horizontal"},
    "scenes": [{"scene_id": "SC01", "jobs": [
        {"job_id": "S01", "duration_seconds": 6.0, "h3_mode": "Ref2VA"},
        {"job_id": "S02", "duration_seconds": 6.0, "h3_mode": "Ref2VA"},
        {"job_id": "S03", "duration_seconds": 6.0, "h3_mode": "Ref2VA"},
    ]}],
}

BODY = """## PROMPT
duration: {duration}

## H3 BODY

subject_definitions:
<Picture 1> is the visual identity authority for LIU.
Preserve LIU's depicted appearance as shown. Do not reinterpret or
restate her visual features.

summary:
LIU waits by the desk.

retention_analysis:
<Picture 1> - fully_preserved: identity and appearance.

detailed_description:
[Shot 1]
00:00.00 - 06.00s LIU waits by the desk, then the shot closes on her shoulder.

INITIAL REFERENCE

overall_soundscape:
explicit silence

non_diegetic_music:
explicit silence
"""


def write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


class DeliverySetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="h3delivery_"))
        write(self.tmp, "task/drama/drama-plan.json", json.dumps(PLAN, ensure_ascii=False))

    def _run(self) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = final_format.main([str(self.tmp)])
        return rc, buf.getvalue()

    def test_drama_job_prompts_are_collected(self):
        for i, dur in enumerate((6.0, 6.0, 6.0), 1):
            write(self.tmp, f"prompts/job{i:02d}.md", BODY.format(duration=dur))
        _, out = self._run()
        self.assertIn("[OK] file-set", out)       # 3 jobNN.md recognized and counted
        self.assertNotIn("E_DELIVERY_MISSING", out)

    def test_shot_ref_outside_shot_body_is_not_a_cut(self):
        body = BODY.replace("subject_definitions:\n",
                            "subject_definitions:\nLIU appears in [Shot 2].\n")
        for i, dur in enumerate((6.0, 6.0, 6.0), 1):
            write(self.tmp, f"prompts/job{i:02d}.md", body.format(duration=dur))
        _, out = self._run()
        self.assertNotIn("shot numbers", out)

    def test_inline_shot_ref_inside_shot_body_is_not_a_cut(self):
        body = BODY.replace("then the shot closes on her shoulder.",
                            "then the shot closes on her shoulder; "
                            "the storyboard maps [Shot 2] to a close-up.")
        for i, dur in enumerate((6.0, 6.0, 6.0), 1):
            write(self.tmp, f"prompts/job{i:02d}.md", body.format(duration=dur))
        _, out = self._run()
        self.assertNotIn("shot numbers", out)

    def test_plan_without_prompts_is_an_error_not_a_skip(self):
        rc, out = self._run()
        self.assertEqual(rc, 1)
        self.assertIn("E_DELIVERY_MISSING", out)

    def test_missing_h3_body_fails_at_prompts_gate(self):
        write(self.tmp, "prompts/job01.md", "no marker here\n")
        write(self.tmp, "prompts/job02.md", BODY.format(duration=6.0))
        write(self.tmp, "prompts/job03.md", BODY.format(duration=6.0))
        rc, out = self._run()
        self.assertEqual(rc, 1)
        self.assertIn("E_H3_BODY_MISSING", out)

    def test_empty_h3_body_fails_at_prompts_gate(self):
        write(self.tmp, "prompts/job01.md", "## H3 BODY\n\n")
        write(self.tmp, "prompts/job02.md", BODY.format(duration=6.0))
        write(self.tmp, "prompts/job03.md", BODY.format(duration=6.0))
        rc, out = self._run()
        self.assertEqual(rc, 1)
        self.assertIn("E_H3_BODY_EMPTY", out)

    def test_dance_seg_prompts_still_work(self):
        write(self.tmp, "task/drama/drama-plan.json", "{}")
        for i, dur in enumerate((6.0, 6.0, 6.0), 1):
            write(self.tmp, f"prompts/seg{i:03d}.md", BODY.format(duration=dur))
        _, out = self._run()
        self.assertIn("[OK] file-set", out)


class GateFailClosedTests(unittest.TestCase):
    """构建门禁不许 fail-open：适用但缺模块 = 失败，不是 SKIP。"""

    def test_missing_rule_module_is_a_failure(self):
        r = final_format.R()
        final_format.run_rule("h3-craft", Path(tempfile.mkdtemp()) / "nope.py", [], r)
        self.assertEqual(len(r.errors), 1)
        self.assertEqual(r.errors[0]["code"], "E_RULE_MODULE_MISSING")
        self.assertNotIn("SKIP", [c[1] for c in r.checks])


class GateStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="h3gate_"))
        write(self.tmp, "task/drama/drama-plan.json", json.dumps(PLAN, ensure_ascii=False))

    def _run(self) -> tuple[str, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            state, _ = gate.run_format(self.tmp)
        return state, buf.getvalue()

    def test_plan_without_prompts_reports_format_issue_not_gate_state(self):
        state, out = self._run()
        self.assertEqual(state, "FORMAT_ISSUES")
        self.assertIn("E_DELIVERY_MISSING", out)
        self.assertIn("FORMAT", out)
        self.assertNotIn("GATE PASS", out)
        self.assertFalse((self.tmp / "task" / "gate-status.json").exists())
        self.assertNotEqual(gate.main([str(self.tmp)]), 0)

    def test_capability_registry_is_not_read_by_format_gate(self):
        write(self.tmp, "task/common/capability-registry.json", json.dumps({
            "schema_version": "capability-registry/v1",
            "capabilities": [{"capability_id": "video.h3.ref2va", "provider": "tela",
                              "status": "unverified"}]}, ensure_ascii=False))
        _, out = self._run()
        self.assertNotIn("ADVISORY", out)
        self.assertNotIn("capability", out)
        self.assertIn("FORMAT", out)

    def test_non_drama_project_is_format_ok(self):
        other = Path(tempfile.mkdtemp(prefix="h3gate_plain_"))
        buf = io.StringIO()
        with redirect_stdout(buf):
            state, _ = gate.run_format(other)
        self.assertEqual(state, "FORMAT_OK")


class AppearanceAuthorityTests(unittest.TestCase):
    def _warnings(self, body: str) -> list[str]:
        rep = contracts.Report()
        contracts.audit_segments([("SEG01", body)], rep)
        return [w["code"] for w in rep.warnings]

    def test_mapping_and_retention_only_is_clean(self):
        self.assertNotIn("W_APPEARANCE_RESTATED", self._warnings(BODY.format(duration=6.0)))

    def test_restated_appearance_after_authority_is_flagged(self):
        body = BODY.format(duration=6.0) + "\nLIU has long black hair and pale skin.\n"
        self.assertIn("W_APPEARANCE_RESTATED", self._warnings(body))

    def test_explicit_change_declaration_lifts_the_rule(self):
        body = BODY.format(duration=6.0) + (
            "\nAPPEARANCE CHANGE: LIU has long black hair and pale skin as the user requested.\n")
        self.assertNotIn("W_APPEARANCE_RESTATED", self._warnings(body))


if __name__ == "__main__":
    unittest.main()
