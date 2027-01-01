#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic self-check for the dance quality system.

This is the skill-development gate, not the project art-review gate. It proves
that the checker, schemas, catalogs and examples still agree; it never asks an
independent reviewer for a signature and never scores a work.

    python dance-quality-system/selfcheck.py --quick   # catalogs + example + schema
    python dance-quality-system/selfcheck.py           # also the full test suite
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILLPACK = ROOT.parent
EXAMPLE = ROOT / "examples" / "segment-01.composition.json"
STORYBOARD = ROOT / "examples" / "segment-01.storyboard.json"



def run(label: str, argv: list[str], expect_zero: bool = True) -> bool:
    started = time.perf_counter()
    proc = subprocess.run(argv, cwd=SKILLPACK, text=True, encoding="utf-8",
                          errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    tail = [line for line in proc.stdout.splitlines() if line.strip()][-3:]
    ok = (proc.returncode == 0) if expect_zero else (proc.returncode != 0)
    print(f"[{'PASS' if ok else 'FAIL'}] {label} ({time.perf_counter() - started:.2f}s)")
    for line in tail:
        print(f"       {line}")
    return ok


def schema_check() -> bool:
    try:
        import jsonschema
    except ImportError:
        print("[SKIP] schema: jsonschema not installed")
        return True
    sb_doc = json.loads(STORYBOARD.read_text(encoding="utf-8"))
    sb_schema = (ROOT / "schemas" / ("storyboard.v1.schema.json"
                                     if sb_doc.get("schema") == "storyboard/v1"
                                     else "storyboard.schema.json"))
    pairs = [
        ("dance-composition", ROOT / "schemas" / "dance-composition.schema.json", EXAMPLE),
        ("storyboard", sb_schema, STORYBOARD),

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
        run("example composition + storyboard",
            [sys.executable, "-I", "-X", "utf8", "-B",
             str(ROOT / "check_composition.py"), "check", str(EXAMPLE),
             "--storyboard", str(STORYBOARD)]),
        schema_check(),
    ]
    if not args.quick:
        # 一次 pytest 启动跑完两套：重复启动解释器比测试本身还贵
        checks.append(run("tests (checker + review io contract)",
                          [sys.executable, "-X", "utf8", "-B", "-m", "pytest",
                           str(ROOT / "tests"), str(SKILLPACK / "tests" / "test_review_io_contract.py"), "-q"]))
    ok = all(checks)
    print("SKILL SELFCHECK PASS" if ok else "SKILL SELFCHECK FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
