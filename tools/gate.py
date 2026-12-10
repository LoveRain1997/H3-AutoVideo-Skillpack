#!/usr/bin/env python3
"""Output-format entry: one thing only, is the delivered text shaped like H3?

  python tools/gate.py <project-root> [--report task/format-report.md]

This is NOT a production gate. It does not read a contract, a capability
registry, a plan approval, or a review status, and it writes no gate-status
file. It runs tools/final_format.py and reports the positions of JSON / field /
timecode / label / naming problems so the AI can fix them. Directing choices,
provenance prose, sound design and whether a shot earns its place are not
format questions.

Exit 0 = no format errors, 1 = format errors, 2 = usage.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

def _root() -> Path:
    env = os.environ.get("H3_SKILLPACK_ROOT")
    if env and (Path(env) / "tools" / "final_format.py").is_file():
        return Path(env).resolve()
    return Path(__file__).resolve().parent.parent


ROOT = _root()


def run(root: Path, report: Path | None = None):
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--report", default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    state, out = run(root, Path(a.report) if a.report else None)
    if a.json:
        print(json.dumps({"state": state}, ensure_ascii=False))
    return 0 if state == "FORMAT_OK" else 1


if __name__ == "__main__":
    sys.exit(main())
