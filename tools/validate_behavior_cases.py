#!/usr/bin/env python3
"""Validate tests/cases.json - the AI behavior contract.

This is NOT a video-generation test. It checks that every declared behavior
category has at least one case and that expected entries are constraints
(not result claims). Run standalone or via unittest (test_behavior_cases).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CASES = REPO / "tests" / "cases.json"
REQUIRED_CATEGORIES = {
    "choreography_source", "choreography_completeness", "motion_force",
    "motion_repetition", "camera_design", "reference_authority",
    "segment_handoff", "music_sync", "user_intent", "output_mode",
}
# Claims that would turn an expected constraint into a fake result.
RESULT_CLAIMS = re.compile(r"(生成成功|成片通过|已渲染|视频质量\d|保证每次)", re.I)


def validate(data: dict) -> list[str]:
    errs: list[str] = []
    if data.get("schema") != "h3av-behavior-cases/v1":
        errs.append("schema must be h3av-behavior-cases/v1")
    categories = data.get("categories") or {}
    for c in REQUIRED_CATEGORIES:
        if c not in categories:
            errs.append(f"missing category: {c}")
    cases = data.get("cases") or []
    ids = [c.get("id") for c in cases]
    if len(ids) != len(set(ids)):
        errs.append("duplicate case id")
    for c in cases:
        cid = c.get("id", "?")
        if not re.fullmatch(r"[a-z][a-z0-9-]+", str(cid)):
            errs.append(f"{cid}: invalid id format")
        if c.get("category") not in categories:
            errs.append(f"{cid}: unknown category {c.get('category')!r}")
        if not str(c.get("request") or "").strip():
            errs.append(f"{cid}: empty request")
        exp = c.get("expected") or []
        if not isinstance(exp, list) or len(exp) < 2:
            errs.append(f"{cid}: expected needs >=2 constraints")
        for item in exp:
            if not isinstance(item, str) or len(item.strip()) < 8:
                errs.append(f"{cid}: expected item too short")
            elif RESULT_CLAIMS.search(item):
                errs.append(f"{cid}: expected must not claim generation results")
    covered = {c.get("category") for c in cases}
    for c in REQUIRED_CATEGORIES - covered:
        errs.append(f"no case for category: {c}")
    return errs


def main() -> int:
    try:
        data = json.loads(CASES.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"BEHAVIOR CASES FAILED: {e}")
        return 1
    errs = validate(data)
    for e in errs:
        print("  - " + e)
    n = len(data.get("cases") or [])
    print(f"BEHAVIOR CASES {'OK' if not errs else 'FAILED'}: {n} case(s), "
          f"{len(REQUIRED_CATEGORIES)} categories")
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
