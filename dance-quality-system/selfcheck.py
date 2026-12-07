#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic self-check for the dance quality system.

This is the skill-development gate, not the project G6 release gate. It proves
that the checker, schemas, catalogs and examples still agree; it never asks an
independent reviewer for a signature and never writes a dance-score.

    python dance-quality-system/selfcheck.py --quick   # catalogs + example + schema
    python dance-quality-system/selfcheck.py           # also the full test suite
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILLPACK = ROOT.parent
EXAMPLE = ROOT / "examples" / "segment-01.composition.json"
STORYBOARD = ROOT / "examples" / "segment-01.storyboard.json"
SCORE = ROOT / "examples" / "segment-01.score.json"


def run(label: str, argv: list[str], expect_zero: bool = True) -> bool:
    proc = subprocess.run(argv, cwd=SKILLPACK, text=True, encoding="utf-8",
                          errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    tail = [line for line in proc.stdout.splitlines() if line.strip()][-3:]
    ok = (proc.returncode == 0) if expect_zero else (proc.returncode != 0)
    print(f"[{'PASS' if ok else 'FAIL'}] {label}")
    for line in tail:
        print(f"       {line}")
    return ok


def schema_check() -> bool:
    try:
        import jsonschema
    except ImportError:
        print("[SKIP] schema: jsonschema not installed")
        return True
    pairs = [
        ("dance-composition", ROOT / "schemas" / "dance-composition.schema.json", EXAMPLE),
        ("storyboard", ROOT / "schemas" / "storyboard.schema.json", STORYBOARD),
        ("dance-score", ROOT / "schemas" / "dance-score.schema.json", SCORE),
    ]
    ok = True
    for name, schema_path, instance_path in pairs:
        try:
            jsonschema.validate(json.loads(instance_path.read_text(encoding="utf-8")),
                                json.loads(schema_path.read_text(encoding="utf-8")))
            print(f"[PASS] schema {name}")
        except Exception as exc:  # noqa: BLE001 - report the validator's message
            print(f"[FAIL] schema {name}: {exc}")
            ok = False
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic dance-quality skill self-check")
    parser.add_argument("--quick", action="store_true", help="skip the pytest suite")
    args = parser.parse_args()

    checks = [
        run("catalogs", [sys.executable, "-I", "-X", "utf8", "-B",
                         str(ROOT / "check_composition.py"), "catalogs"]),
        run("example composition + storyboard + score",
            [sys.executable, "-I", "-X", "utf8", "-B",
             str(ROOT / "check_composition.py"), "check", str(EXAMPLE),
             "--storyboard", str(STORYBOARD), "--score", str(SCORE)]),
        schema_check(),
        run("routes (drama / motion transfer / galgame)",
            [sys.executable, "-I", "-X", "utf8", "-B",
             str(ROOT.parent / "tools" / "selfcheck_routes.py")]),
    ]
    if not args.quick:
        checks.append(run("dance-quality-system tests",
                          [sys.executable, "-X", "utf8", "-B", "-m", "pytest",
                           str(ROOT / "tests"), "-q"]))
        # 审核流程的输入输出名字是契约：名字一改，这里先红。
        checks.append(run("review io contract (fixed input/output names)",
                          [sys.executable, "-X", "utf8", "-B", "-m", "pytest",
                           str(SKILLPACK / "tests" / "test_review_io_contract.py"), "-q"]))
    ok = all(checks)
    print("SKILL SELFCHECK PASS" if ok else "SKILL SELFCHECK FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
