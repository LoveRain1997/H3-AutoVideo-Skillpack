#!/usr/bin/env python3
"""Build independent-session execution packets from tests/cases.json.

Usage:
  python tools/run_behavior_cases.py list [--category NAME]
  python tools/run_behavior_cases.py packets --out <dir> [--category NAME]

Why this exists (2026-12-08 audit, P2):
  tests/test_behavior_cases.py only validates the *format* of the case texts.
  It never runs an AI against them. This tool turns each case into a sealed
  packet for an INDEPENDENT agent session: the runner must start from the
  original request and evidence, not from the generating model's self-review.
  Execution itself belongs to the Agent host; this script never calls a model
  and never claims a case passed.

Each packet contains:
  - request.txt       : the verbatim test request
  - contract.json     : expected constraints + independence rules + case id
  - verdict.template.json : where the independent session writes its verdict
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CASES = REPO / "tests" / "cases.json"

INDEPENDENCE = [
    "Start a fresh session with only the request and the evidence explicitly named in the case.",
    "Do NOT read any self-review, score, or draft produced by the session under test.",
    "If you cannot verify a claim from artifacts, mark it UNVERIFIED - never infer a pass.",
    "Record which requirement each observed fact supports; do not output a single overall score.",
]


def load_cases() -> dict:
    return json.loads(CASES.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_list = sub.add_parser("list", help="list case ids and categories")
    p_list.add_argument("--category")
    p_pack = sub.add_parser("packets", help="write independent-session packets")
    p_pack.add_argument("--out", required=True)
    p_pack.add_argument("--category")
    args = ap.parse_args(argv)

    data = load_cases()
    cases = [c for c in data["cases"]
             if not args.category or c.get("category") == args.category]
    if args.cmd == "list":
        for c in cases:
            print(f"{c['id']:<52} {c.get('category')}")
        print(f"-- {len(cases)} case(s), {len(data['categories'])} categories")
        return 0

    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    manifest = []
    for c in cases:
        d = out / c["id"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "request.txt").write_text(c["request"] + "\n", encoding="utf-8")
        (d / "contract.json").write_text(json.dumps({
            "case_id": c["id"],
            "category": c["category"],
            "expected": c["expected"],
            "independence_rules": INDEPENDENCE,
            "status": "NOT_RUN",
            "note": "The Agent host executes each packet in an independent session. "
                    "This tool never marks a case PASS.",
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (d / "verdict.template.json").write_text(json.dumps({
            "case_id": c["id"], "status": "NOT_RUN",
            "requirements": [{"requirement": e, "observed": "", "verdict": "UNVERIFIED"}
                             for e in c["expected"]],
            "session": {"independent": False, "evidence_read": []},
            "completed_at": None,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        manifest.append({"case_id": c["id"], "packet": str(d / "request.txt"), "status": "NOT_RUN"})

    (out / "manifest.json").write_text(json.dumps({
        "schema": "behavior-case-packets/v1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": "tests/cases.json",
        "cases": manifest,
        "reminder": "packets are inputs for independent sessions; PASS requires a "
                    "host-side run with evidence, never a static file write",
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(manifest)} independent-session packet(s) -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
