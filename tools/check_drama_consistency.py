#!/usr/bin/env python3
"""Track which Context files still match the current drama plan / contract.

  python tools/check_drama_consistency.py --root . \
      --plan task/drama/drama-plan.json [--context-dir task/drama/contexts] [--json]

A Context compiled from an older plan is not "probably fine": it carries the old
beats, dialogue and hashes. This tool writes a manifest of the current authority
hashes and marks every Context FRESH / STALE / MISSING_HASH / UNREADABLE, and
CAPABILITY_BYPASSED when it was compiled with --no-capability-gate, so the Runner
and reviewers can refuse to submit a stale or gate-bypassed prompt.

Exit codes: 0 = all fresh, 1 = stale / bypassed contexts, 2 = usage/read error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path


def sha256_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def resolve(root: Path, rel: str | None) -> Path | None:
    if not rel:
        return None
    p = Path(rel)
    return p if p.is_absolute() else root / p


def build(root: Path, plan_path: Path, context_dir: Path | None) -> dict:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    inputs = {"plan": sha256_file(plan_path)}
    for key, rel in (("contract", plan.get("contract_ref")),
                     ("canon", plan.get("canon_ref")),
                     ("reference_registry", plan.get("reference_registry_ref")),
                     ("asset_registry", plan.get("asset_registry_ref"))):
        p = resolve(root, rel)
        inputs[key] = sha256_file(p) if p and p.is_file() else None

    contexts = []
    if context_dir and context_dir.is_dir():
        for path in sorted(context_dir.glob("*.json")):
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                contexts.append({"path": path.as_posix(), "status": "UNREADABLE", "reason": str(exc)})
                continue
            old = doc.get("input_hashes") or {}
            mismatch = [k for k in ("plan", "contract") if old.get(k) and inputs.get(k)
                        and old[k] != inputs[k]]
            missing = [k for k in ("plan", "contract") if not old.get(k)]
            if mismatch:
                status = "STALE"
            elif missing:
                status = "MISSING_HASH"
            else:
                status = "FRESH"
            if status == "FRESH" and (doc.get("capability") or {}).get("gate") == "bypassed":
                # compiled with --no-capability-gate: current, but not prompt-compile eligible
                status = "CAPABILITY_BYPASSED"
            contexts.append({"path": path.as_posix(), "job_id": doc.get("job_id"),
                             "status": status, "mismatch": mismatch, "missing": missing,
                             "file_sha256": sha256_file(path)})

    counts = {s: sum(1 for c in contexts if c["status"] == s)
              for s in ("FRESH", "STALE", "MISSING_HASH", "CAPABILITY_BYPASSED", "UNREADABLE")}
    return {
        "schema_version": "drama-consistency-report/v1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "plan_ref": plan_path.as_posix(),
        "plan_status": plan.get("status"),
        "plan_version": plan.get("plan_version"),
        "authority_hashes": inputs,
        "contexts": contexts,
        "counts": counts,
        "ok": counts["STALE"] == 0 and counts["MISSING_HASH"] == 0 and counts["UNREADABLE"] == 0
               and counts["CAPABILITY_BYPASSED"] == 0,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".", help="task root (default: cwd)")
    ap.add_argument("--plan", default="task/drama/drama-plan.json")
    ap.add_argument("--context-dir", default=None, help="directory holding compiled job contexts")
    ap.add_argument("--json", action="store_true", help="print the full report")
    ap.add_argument("--out", default=None, help="also write the report here")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    plan_path = Path(args.plan)
    if not plan_path.is_absolute():
        plan_path = root / plan_path
    if not plan_path.is_file():
        print(f"CONSISTENCY-MISSING: {plan_path} not found", file=sys.stderr)
        return 2
    ctx_dir = Path(args.context_dir) if args.context_dir else None
    if ctx_dir and not ctx_dir.is_absolute():
        ctx_dir = root / ctx_dir

    try:
        report = build(root, plan_path, ctx_dir)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"CONSISTENCY-INVALID: {exc}", file=sys.stderr)
        return 2

    if args.out:
        out = Path(args.out)
        if not out.is_absolute():
            out = root / out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"plan {report['plan_ref']} v{report['plan_version']} ({report['plan_status']})")
        print(f"authority hashes: {report['authority_hashes']}")
        for c in report["contexts"]:
            print(f"  [{c['status']}] {c['path']}" + (f" job={c.get('job_id')}" if c.get("job_id") else ""))
        print("contexts: " + ", ".join(f"{k}={v}" for k, v in report["counts"].items()))
    if not report["ok"]:
        print("DRAMA CONSISTENCY FAILED: stale, unverifiable or capability-bypassed contexts",
              file=sys.stderr)
        return 1
    if not args.json:
        print("DRAMA CONSISTENCY OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
