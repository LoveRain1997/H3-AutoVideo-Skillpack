#!/usr/bin/env python3
"""Compute and verify the canonical voice_description hash.

  python tools/voice_profile_hash.py task/drama/drama-plan.json
  python tools/voice_profile_hash.py task/drama/drama-plan.json --write
  python tools/voice_profile_hash.py task/drama/drama-plan.json --check

The hash is SHA256 of the whitespace-normalised English voice_description.
It exists so a Job prompt can be checked against the profile text without
asking an AI to eyeball two near-identical English paragraphs. It does not
prove the generated voice sounds the same.

Exit codes: 0 = ok / written, 1 = missing or mismatched hash, 2 = bad input.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


def normalise(text: str) -> str:
    return " ".join(str(text or "").split())


def description_hash(text: str) -> str:
    return hashlib.sha256(normalise(text).encode("utf-8")).hexdigest()


def profile_hashes(plan: dict) -> list[dict]:
    rows: list[dict] = []
    for p in plan.get("voice_profiles", []) or []:
        if not isinstance(p, dict):
            continue
        rows.append({
            "voice_id": p.get("voice_id"),
            "character_id": p.get("character_id"),
            "language": p.get("language"),
            "voice_kind": p.get("voice_kind") or "base",
            "variant_of": p.get("variant_of"),
            "scopes": p.get("scope") or [],
            "description_hash": description_hash(p.get("voice_description", "")),
            "declared_hash": p.get("description_hash"),
        })
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("plan", help="path to drama-plan.json")
    ap.add_argument("--write", action="store_true", help="write description_hash into the plan")
    ap.add_argument("--check", action="store_true", help="fail when declared_hash is missing or stale")
    ap.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = ap.parse_args(argv)
    if args.write and args.check:
        ap.error("--write and --check are mutually exclusive")

    path = Path(args.plan)
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot read plan: {exc}", file=sys.stderr)
        return 2

    rows = profile_hashes(plan)
    duplicates = sorted({r["voice_id"] for r in rows if r["voice_id"]
                         and sum(1 for x in rows if x["voice_id"] == r["voice_id"]) > 1})
    if duplicates:
        print(f"ERROR: duplicate voice_id(s): {', '.join(duplicates)}", file=sys.stderr)
        return 2

    stale = []
    for r in rows:
        if args.check and (not r["declared_hash"] or r["declared_hash"] != r["description_hash"]):
            stale.append(r["voice_id"])

    if args.write:
        by_id = {r["voice_id"]: r["description_hash"] for r in rows}
        for p in plan.get("voice_profiles", []) or []:
            if isinstance(p, dict) and p.get("voice_id") in by_id:
                p["description_hash"] = by_id[p["voice_id"]]
        path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps({"profiles": rows, "stale": stale}, ensure_ascii=False, indent=2))
    else:
        for r in rows:
            state = "OK"
            if args.check and r["voice_id"] in stale:
                state = "MISSING" if not r["declared_hash"] else "STALE"
            print(f"{r['voice_id']}\t{r['character_id']}\t{r['language']}\t"
                  f"{r['description_hash']}\t{state}")
        if args.write:
            print(f"wrote {len(rows)} description_hash field(s) -> {path}")
    if stale:
        print(f"ERROR: {len(stale)} voice profile hash(es) missing or stale: {', '.join(stale)}",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
