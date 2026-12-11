#!/usr/bin/env python3
"""INTERNAL module - AI and Skills must call scripts/h3av.py instead.

Compatibility wrapper kept for existing workflows and humans:
  python tools/gate.py <project-root>                 # format only (unchanged)
  python tools/gate.py <project-root> --stage design|prompts|build|preflight|auto

Default (no --stage): runs tools/final_format.py and reports the positions of
JSON / field / timecode / label / naming problems. This is NOT a production
gate: it reads no contract, capability registry, plan approval or review status
and writes no state file.

--stage: routes to tools/check_deliverables.py, which executes
core/quality/route-units.json for the current delivery scope (artifact
presence, counts, schema, references, freshness, forbidden files) and writes
task/gate-status.json unless --no-write. See REVIEW_POLICY.md "产物合同层".

Unified public entry with stage gating and repair feedback:
  python scripts/h3av.py inspect|check|build|run --project <root> [--stage S] [--json]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

STAGES = ("design", "prompts", "build", "preflight", "auto")


def _root() -> Path:
    env = os.environ.get("H3_SKILLPACK_ROOT")
    if env and (Path(env) / "tools" / "final_format.py").is_file():
        return Path(env).resolve()
    return Path(__file__).resolve().parent.parent


ROOT = _root()


def run_format(root: Path, report: Path | None = None):
    tool = ROOT / "tools" / "final_format.py"
    proc = subprocess.run([sys.executable, "-I", "-X", "utf8", str(tool), str(root)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    for ln in out.splitlines():
        print("    " + ln)
    state = "FORMAT_OK" if proc.returncode == 0 else "FORMAT_ISSUES"
    print(f"FORMAT {state}")
    if report:
        p = report if report.is_absolute() else root / report
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(out + "\n", encoding="utf-8")
    return state, out


def run_contract(root: Path, stage: str, extra: list[str]):
    tool = ROOT / "tools" / "check_deliverables.py"
    if not tool.is_file():
        print("CONTRACT_NOT_RUN: tools/check_deliverables.py missing", file=sys.stderr)
        return 3
    proc = subprocess.run([sys.executable, "-I", "-X", "utf8", str(tool), str(root),
                           "--stage", stage, *extra],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    for ln in out.splitlines():
        print("    " + ln)
    return proc.returncode


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--report", default=None)
    ap.add_argument("--stage", choices=STAGES, default=None,
                    help="run the artifact-contract layer for this delivery stage")
    ap.add_argument("--no-write", action="store_true",
                    help="(with --stage) audit only, write no state files")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    if a.stage is not None:
        extra = []
        if a.no_write:
            extra.append("--no-write")
        if a.json:
            extra.append("--json")
        return run_contract(root, a.stage, extra)
    state, _ = run_format(root, Path(a.report) if a.report else None)
    if a.json:
        print(json.dumps({"state": state}, ensure_ascii=False))
    return 0 if state == "FORMAT_OK" else 1


if __name__ == "__main__":
    sys.exit(main())
