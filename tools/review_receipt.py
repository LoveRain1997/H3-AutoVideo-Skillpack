# -*- coding: utf-8 -*-
"""Review receipt / user-skip receipts for gate-status/v3.

The gate does not trust a prose claim that review happened.  It reads a small
JSON receipt, re-hashes the review request and every reviewed artifact, and only
then reports REVIEWED.  A user skip is a separate receipt with a confirmation
id; it is not silently treated as a review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import creative_context_resolver as ccr

RECEIPT_REL = "task/reviews/receipt.json"
SKIP_REL = "task/reviews/skip.json"
REQUEST_REL = "task/review-request.md"
REVIEW_SCHEMA = "review-receipt/v1"
SKIP_SCHEMA = "review-skip/v1"


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read(root: Path, rel: str) -> tuple[dict | None, str | None]:
    res = ccr.safe_read(root, rel)
    if not res.get("ok"):
        return None, f"{res.get('code')}: {res.get('message')}"
    try:
        return json.loads(res["data"].decode("utf-8-sig")), None
    except (UnicodeDecodeError, ValueError) as exc:
        return None, f"E_RECEIPT_JSON: {exc}"


def _artifact_hash(root: Path, rel: str) -> tuple[str | None, str | None]:
    res = ccr.safe_read(root, rel)
    if not res.get("ok"):
        return None, f"{res.get('code')}: {res.get('message')}"
    return _sha(res["data"]), None


def _valid_text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def read_review(root: str | Path, receipt_rel: str = RECEIPT_REL) -> dict | None:
    """Return a gate-status review block, or None when no valid receipt exists."""
    root = Path(root).resolve()
    path = root / receipt_rel
    if not path.is_file():
        return None
    doc, err = _read(root, receipt_rel)
    if err or not isinstance(doc, dict):
        return None
    if doc.get("schema") != REVIEW_SCHEMA:
        return None
    request_rel = doc.get("review_request") or REQUEST_REL
    if not isinstance(request_rel, str):
        return None
    request_hash, err = _artifact_hash(root, request_rel)
    if err or request_hash != doc.get("review_request_sha256"):
        return None
    reviewer = doc.get("reviewer")
    reviewed_at = doc.get("reviewed_at")
    if not _valid_text(reviewer) or not _valid_text(reviewed_at):
        return None
    rows = doc.get("reviewed_artifacts")
    if not isinstance(rows, list) or not rows:
        return None
    reviewed = []
    for row in rows:
        if not isinstance(row, dict):
            return None
        aid = row.get("artifact_id")
        rel = row.get("path")
        if not _valid_text(aid) or not _valid_text(rel):
            return None
        actual, err = _artifact_hash(root, rel)
        if err or actual != row.get("artifact_sha256"):
            return None
        reviewed.append({"artifact_id": aid, "artifact_sha256": actual})
    receipt_hash, err = _artifact_hash(root, receipt_rel)
    if err:
        return None
    return {
        "state": "REVIEWED",
        "basis": {
            "receipt_path": receipt_rel,
            "receipt_sha256": receipt_hash,
            "review_request_sha256": request_hash,
            "reviewer": reviewer,
            "reviewed_at": reviewed_at,
            "reviewed_artifacts": reviewed,
        },
    }


def read_skip(root: str | Path, skip_rel: str = SKIP_REL) -> dict | None:
    root = Path(root).resolve()
    path = root / skip_rel
    if not path.is_file():
        return None
    doc, err = _read(root, skip_rel)
    if err or not isinstance(doc, dict) or doc.get("schema") != SKIP_SCHEMA:
        return None
    if not _valid_text(doc.get("user_confirmation_id")) or not _valid_text(doc.get("confirmed_at")):
        return None
    skip_hash, err = _artifact_hash(root, skip_rel)
    if err:
        return None
    return {
        "state": "USER_SKIPPED",
        "basis": {
            "skip_receipt_path": skip_rel,
            "skip_receipt_sha256": skip_hash,
            "user_confirmation_id": doc["user_confirmation_id"],
            "confirmed_at": doc["confirmed_at"],
        },
    }


def read_review_state(root: str | Path) -> dict:
    """Prefer a valid review receipt; otherwise a valid user-skip receipt."""
    reviewed = read_review(root)
    if reviewed:
        return reviewed
    skipped = read_skip(root)
    if skipped:
        return skipped
    return {"state": "PENDING", "basis": {}}


def write_receipt(root: str | Path, *, reviewer: str, artifacts: list[str],
                  request_rel: str = REQUEST_REL, receipt_rel: str = RECEIPT_REL) -> dict:
    root = Path(root).resolve()
    request_hash, err = _artifact_hash(root, request_rel)
    if err:
        raise ValueError(f"review request unreadable: {err}")
    if not artifacts:
        raise ValueError("at least one reviewed artifact is required")
    rows = []
    for rel in artifacts:
        actual, err = _artifact_hash(root, rel)
        if err:
            raise ValueError(f"reviewed artifact unreadable: {rel}: {err}")
        rows.append({"artifact_id": Path(rel).stem, "path": rel,
                     "artifact_sha256": actual})
    doc = {
        "schema": REVIEW_SCHEMA,
        "review_request": request_rel,
        "review_request_sha256": request_hash,
        "reviewer": reviewer,
        "reviewed_at": now(),
        "reviewed_artifacts": rows,
    }
    target = root / receipt_rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    return doc


def write_skip(root: str | Path, *, confirmation_id: str, reason: str,
               skip_rel: str = SKIP_REL) -> dict:
    if not confirmation_id.strip():
        raise ValueError("user confirmation id is required")
    doc = {
        "schema": SKIP_SCHEMA,
        "reason": reason,
        "user_confirmation_id": confirmation_id,
        "confirmed_at": now(),
    }
    target = Path(root).resolve() / skip_rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="review receipt / skip receipt")
    sub = ap.add_subparsers(dest="cmd", required=True)
    wr = sub.add_parser("write", help="write task/reviews/receipt.json")
    wr.add_argument("--project", default=".")
    wr.add_argument("--reviewer", required=True)
    wr.add_argument("--artifact", action="append", default=[])
    wr.add_argument("--request", default=REQUEST_REL)
    sk = sub.add_parser("skip", help="write task/reviews/skip.json")
    sk.add_argument("--project", default=".")
    sk.add_argument("--confirmation-id", required=True)
    sk.add_argument("--reason", default="user declined review")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "write":
            doc = write_receipt(args.project, reviewer=args.reviewer,
                                artifacts=args.artifact, request_rel=args.request)
        else:
            doc = write_skip(args.project, confirmation_id=args.confirmation_id,
                             reason=args.reason)
    except (OSError, ValueError) as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 1
    print(json.dumps(doc, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
