# -*- coding: utf-8 -*-
"""Legacy project contract migration scanner.

This tool never invents a review, a task type, or a music timeline.  It reports
which legacy inputs are safely readable and which must stop for author action:

  creative_context v1 + known task_type -> MANUAL (needs v2 declaration authoring)
  creative_context v1 + task_type "dance" -> BLOCKED (ambiguous task type)
  music-analysis without music-analysis/v2 -> BLOCKED (needs re-analysis)
  art-review.md without a receipt -> LEGACY_REVIEW_UNRECEIPTED (not a receipt)

`apply` writes only `task/contract-migration.json` as evidence of the decision.
Source artifacts are never rewritten by this tool.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCHEMA = "contract-migration/v1"
CONTEXT = "task/creative_context.json"
MUSIC = "task/music-analysis.json"
REVIEW = "task/art-review.md"
RECEIPT = "task/reviews/receipt.json"
SKIP = "task/reviews/skip.json"
REPORT = "task/contract-migration.json"
MATRIX = REPO / "core" / "quality" / "route-units-v5-task-type-matrix.json"


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _sha(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _matrix() -> dict:
    return _load(MATRIX) or {}


def _known(route: str, task_type: str) -> bool:
    rows = (_matrix().get("routes") or {}).get(route) or {}
    return task_type in ((rows.get("task_types") or {}).keys())


def _item(kind: str, path: str, status: str, code: str, message: str,
          sha256: str | None = None) -> dict:
    out = {"kind": kind, "path": path, "status": status, "code": code,
           "message": message}
    if sha256:
        out["sha256"] = sha256
    return out


def scan(root: str | Path) -> dict:
    root = Path(root).resolve()
    items: list[dict] = []

    context = root / CONTEXT
    if context.is_file():
        doc = _load(context)
        sha = _sha(context)
        if not isinstance(doc, dict):
            items.append(_item("creative_context", CONTEXT, "BLOCKED",
                               "LEGACY_CONTEXT_UNREADABLE", "creative context is not JSON", sha))
        elif doc.get("schema_version") == "creative-context/v2":
            items.append(_item("creative_context", CONTEXT, "OK",
                               "CONTEXT_V2", "creative-context/v2", sha))
        else:
            route = str(doc.get("route") or doc.get("task_route") or "")
            task_type = str(doc.get("task_type") or "")
            if task_type == "dance":
                items.append(_item("creative_context", CONTEXT, "BLOCKED",
                                   "LEGACY_TASK_TYPE_UNMAPPED",
                                   "task_type='dance' is ambiguous; author a v2 task_type instead of guessing",
                                   sha))
            elif route and task_type and _known(route, task_type):
                items.append(_item("creative_context", CONTEXT, "MANUAL",
                                   "CONTEXT_V1_NEEDS_V2_AUTHORING",
                                   f"known task_type={task_type!r}; write creative-context/v2 declarations, do not copy v1 computed fields",
                                   sha))
            else:
                items.append(_item("creative_context", CONTEXT, "BLOCKED",
                                   "LEGACY_CONTEXT_UNMAPPED",
                                   "route/task_type is missing or not in route-units v5", sha))

    music = root / MUSIC
    if music.is_file():
        doc = _load(music)
        sha = _sha(music)
        if not isinstance(doc, dict):
            items.append(_item("music_analysis", MUSIC, "BLOCKED",
                               "LEGACY_MUSIC_UNREADABLE", "music analysis is not JSON", sha))
        elif doc.get("schema_version") == "music-analysis/v2":
            items.append(_item("music_analysis", MUSIC, "OK",
                               "MUSIC_V2", "music-analysis/v2", sha))
        else:
            items.append(_item("music_analysis", MUSIC, "BLOCKED",
                               "LEGACY_MUSIC_NEEDS_REANALYSIS",
                               "old music-analysis cannot be upgraded without cuts_manifest; rerun music analysis",
                               sha))

    has_receipt = (root / RECEIPT).is_file()
    has_skip = (root / SKIP).is_file()
    if has_receipt or has_skip:
        items.append(_item("review", RECEIPT if has_receipt else SKIP, "OK",
                           "REVIEW_RECEIPT_PRESENT",
                           "review/skip receipt is present; gate will validate its hashes"))
    elif (root / REVIEW).is_file():
        items.append(_item("review", REVIEW, "LEGACY_REVIEW_UNRECEIPTED",
                           "LEGACY_REVIEW_UNRECEIPTED",
                           "prose review exists but is not a receipt; checker legacy fallback does not make gate REVIEWED",
                           _sha(root / REVIEW)))

    statuses = {i["status"] for i in items}
    status = "BLOCKED" if "BLOCKED" in statuses else (
        "ACTION_REQUIRED" if "MANUAL" in statuses or "LEGACY_REVIEW_UNRECEIPTED" in statuses
        else "OK")
    return {"schema": SCHEMA, "project": str(root),
            "generated_at": now(), "status": status, "items": items}


def apply(root: str | Path) -> dict:
    root = Path(root).resolve()
    report = scan(root)
    target = root / REPORT
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="legacy contract migration scan")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("scan", "apply"):
        p = sub.add_parser(name)
        p.add_argument("project")
        p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        doc = scan(a.project) if a.cmd == "scan" else apply(a.project)
    except OSError as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 1
    print(json.dumps(doc, ensure_ascii=False, indent=2))
    return 0 if doc["status"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
