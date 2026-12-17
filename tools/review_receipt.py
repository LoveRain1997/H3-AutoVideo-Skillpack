# -*- coding: utf-8 -*-
"""Review receipt / user-skip receipts for gate-status/v3.

The gate does not trust a prose claim that review happened.  It reads a small
JSON receipt, re-hashes the review request and every reviewed artifact, and only
then reports REVIEWED.  A user skip is a separate receipt with a confirmation
id; it is not silently treated as a review.

Invalid receipts are not silently downgraded: `inspect_*` returns the precise
error code while `read_*_state` returns the gate-safe {state, basis} block.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import creative_context_resolver as ccr

REPO = Path(__file__).resolve().parents[1]
RECEIPT_REL = "task/reviews/receipt.json"
SKIP_REL = "task/reviews/skip.json"
REQUEST_REL = "task/review-request.md"
REPORT_REL = "task/art-review.md"
REVIEW_SCHEMA = "review-receipt/v1"
SKIP_SCHEMA = "review-skip/v1"
REVIEW_SCHEMA_PATH = REPO / "schemas" / "review-receipt.schema.json"
SKIP_SCHEMA_PATH = REPO / "schemas" / "review-skip.schema.json"
INVALID_REVIEW = "E_REVIEW_RECEIPT_INVALID"
INVALID_SKIP = "E_REVIEW_SKIP_INVALID"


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


def _schema_errors(doc: dict, schema_path: Path) -> list[str]:
    try:
        import jsonschema
    except ImportError:
        return []
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        return [e.message for e in sorted(validator.iter_errors(doc), key=lambda e: list(e.path))]
    except Exception as exc:  # pragma: no cover - schema install issue
        return [f"schema unavailable: {exc}"]


def _error(code: str, message: str) -> dict:
    return {"code": code, "message": message}


def _pending(errors: list[dict]) -> dict:
    return {"state": "PENDING", "basis": {}, "errors": errors}


def _norm_rel(rel: str) -> str:
    norm = str(rel).replace("\\", "/").strip()
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def artifact_id(rel: str) -> str:
    """Stable, collision-resistant id for one project-relative artifact path.

    The stem keeps receipts readable; the path hash makes same-named files in
    different directories distinct and survives moving the receipt file.
    """
    norm = _norm_rel(rel)
    digest = _sha(norm.encode("utf-8"))[:12]
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "-", Path(norm).stem).strip("-._")[:48]
    return f"{stem or 'artifact'}-{digest}"


def prepare_review(root: str | Path, route: str, *, refresh: bool = False) -> dict:
    """Prepare, never dispatch or attest to a real independent session."""
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError("project directory is missing")
    sys.path.insert(0, str(REPO / "dance-quality-system"))
    import build_review_request as pack
    if route not in pack.contract.ROUTE_INPUTS:
        raise ValueError(f"unsupported review route: {route}")
    target = root / REQUEST_REL
    try:
        if target.exists() and not refresh:
            request = target.read_text(encoding="utf-8-sig")
            paths = pack.validate_packet(root, request)
            if not request.startswith(f"# 艺术审核投喂包 · {route} ·"):
                raise ValueError("existing packet has another route")
        else:
            request = pack.compose(root, route)
            paths = pack.validate_packet(root, request)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(request, encoding="utf-8")
    except (OSError, ValueError, pack.contract.ReviewInputError) as exc:
        raise ValueError(f"review preparation failed: {exc}; refresh stale packet explicitly") from exc
    state = inspect_review_state(root)
    digest, err = _artifact_hash(root, REQUEST_REL)
    if err:
        raise ValueError(err)
    return {"state": state["state"], "request": REQUEST_REL,
            "request_sha256": digest, "artifacts": paths, "response": REPORT_REL,
            "dispatch": "not_dispatched", "independence": "not_authenticated",
            "next": "Use a genuinely separate reviewer context if available; pass the complete packet "
                    "without director history. Save its actual response and record the real reviewer id. "
                    "If unavailable keep PENDING. Never simulate a reviewer or user skip."}


def _packet_evidence(root: Path, request_rel: str) -> tuple[list[str], str]:
    if _norm_rel(request_rel) != REQUEST_REL:
        raise ValueError("review request must be task/review-request.md")
    sys.path.insert(0, str(REPO / "dance-quality-system"))
    import build_review_request as pack
    req = ccr.safe_read(root, REQUEST_REL)
    report = ccr.safe_read(root, REPORT_REL)
    if not req.get("ok"):
        raise ValueError("review request unreadable")
    if not report.get("ok") or not report["data"].decode("utf-8-sig").strip():
        raise ValueError("task/art-review.md is missing or empty")
    try:
        paths = pack.validate_packet(root, req["data"].decode("utf-8-sig"))
    except (OSError, ValueError, pack.contract.ReviewInputError) as exc:
        raise ValueError(str(exc)) from exc
    return paths, _sha(report["data"])


def inspect_review(root: str | Path, receipt_rel: str = RECEIPT_REL) -> dict:
    """Return PENDING/REVIEWED plus explicit errors for an invalid receipt."""
    root = Path(root).resolve()
    if not (root / receipt_rel).is_file():
        return _pending([])
    doc, err = _read(root, receipt_rel)
    if err or not isinstance(doc, dict):
        return _pending([_error(INVALID_REVIEW, err or "receipt is not a JSON object")])
    schema_errors = _schema_errors(doc, REVIEW_SCHEMA_PATH)
    if schema_errors:
        return _pending([_error(INVALID_REVIEW, "; ".join(schema_errors[:4]))])
    request_rel = doc.get("review_request") or REQUEST_REL
    request_hash, err = _artifact_hash(root, request_rel)
    if err:
        return _pending([_error(INVALID_REVIEW, f"review request unreadable: {err}")])
    if request_hash != doc.get("review_request_sha256"):
        return _pending([_error(INVALID_REVIEW, "review request hash no longer matches")])
    try:
        expected_paths, report_hash = _packet_evidence(root, request_rel)
    except (OSError, ValueError) as exc:
        return _pending([_error(INVALID_REVIEW, str(exc))])
    if report_hash != doc.get("art_review_sha256"):
        return _pending([_error(INVALID_REVIEW, "art-review.md missing from receipt or changed")])
    reviewer = doc.get("reviewer")
    reviewed_at = doc.get("reviewed_at")
    if not _valid_text(reviewer) or not _valid_text(reviewed_at):
        return _pending([_error(INVALID_REVIEW, "reviewer/reviewed_at is missing")])
    rows = doc.get("reviewed_artifacts")
    if not isinstance(rows, list) or not rows:
        return _pending([_error(INVALID_REVIEW, "reviewed_artifacts is empty")])
    reviewed = []
    ids, paths = set(), set()
    for row in rows:
        if not isinstance(row, dict):
            return _pending([_error(INVALID_REVIEW, "reviewed_artifacts contains a non-object")])
        aid = row.get("artifact_id")
        rel = row.get("path")
        if not _valid_text(aid) or not _valid_text(rel):
            return _pending([_error(INVALID_REVIEW, "artifact_id/path is missing")])
        if aid in ids:
            return _pending([_error(INVALID_REVIEW, f"duplicate artifact_id: {aid}")])
        if rel in paths:
            return _pending([_error(INVALID_REVIEW, f"duplicate artifact path: {rel}")])
        ids.add(aid)
        paths.add(rel)
        actual, err = _artifact_hash(root, rel)
        if err:
            return _pending([_error(INVALID_REVIEW, f"reviewed artifact unreadable: {rel}: {err}")])
        if actual != row.get("artifact_sha256"):
            return _pending([_error(INVALID_REVIEW, f"reviewed artifact changed: {rel}")])
        reviewed.append({"artifact_id": aid, "artifact_sha256": actual})
    if paths != set(expected_paths):
        return _pending([_error(INVALID_REVIEW, "reviewed artifacts differ from current complete Job prompt set")])
    receipt_hash, err = _artifact_hash(root, receipt_rel)
    if err:
        return _pending([_error(INVALID_REVIEW, f"receipt unreadable: {err}")])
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
        "errors": [],
    }


def inspect_skip(root: str | Path, skip_rel: str = SKIP_REL) -> dict:
    root = Path(root).resolve()
    if not (root / skip_rel).is_file():
        return _pending([])
    doc, err = _read(root, skip_rel)
    if err or not isinstance(doc, dict):
        return _pending([_error(INVALID_SKIP, err or "skip receipt is not a JSON object")])
    schema_errors = _schema_errors(doc, SKIP_SCHEMA_PATH)
    if schema_errors:
        return _pending([_error(INVALID_SKIP, "; ".join(schema_errors[:4]))])
    if not _valid_text(doc.get("user_confirmation_id")) or not _valid_text(doc.get("confirmed_at")):
        return _pending([_error(INVALID_SKIP, "user_confirmation_id/confirmed_at is missing")])
    skip_hash, err = _artifact_hash(root, skip_rel)
    if err:
        return _pending([_error(INVALID_SKIP, f"skip receipt unreadable: {err}")])
    return {
        "state": "USER_SKIPPED",
        "basis": {
            "skip_receipt_path": skip_rel,
            "skip_receipt_sha256": skip_hash,
            "user_confirmation_id": doc["user_confirmation_id"],
            "confirmed_at": doc["confirmed_at"],
        },
        "errors": [],
    }


def inspect_review_state(root: str | Path) -> dict:
    """Full state including errors. Prefer review, then an explicit user skip."""
    reviewed = inspect_review(root)
    skipped = inspect_skip(root)
    errors = list(reviewed.get("errors") or []) + list(skipped.get("errors") or [])
    if reviewed.get("state") == "REVIEWED":
        return {**reviewed, "errors": errors}
    if skipped.get("state") == "USER_SKIPPED":
        return {**skipped, "errors": errors}
    return _pending(errors)


def read_review(root: str | Path, receipt_rel: str = RECEIPT_REL) -> dict | None:
    state = inspect_review(root, receipt_rel)
    return {"state": state["state"], "basis": state["basis"]} \
        if state["state"] == "REVIEWED" else None


def read_skip(root: str | Path, skip_rel: str = SKIP_REL) -> dict | None:
    state = inspect_skip(root, skip_rel)
    return {"state": state["state"], "basis": state["basis"]} \
        if state["state"] == "USER_SKIPPED" else None


def read_review_state(root: str | Path) -> dict:
    """Gate-safe block: {state, basis}; invalid receipts become PENDING."""
    state = inspect_review_state(root)
    return {"state": state["state"], "basis": state["basis"]}


def write_receipt(root: str | Path, *, reviewer: str, artifacts: list[str],
                  expected_request_sha256: str,
                  request_rel: str = REQUEST_REL, receipt_rel: str = RECEIPT_REL) -> dict:
    root = Path(root).resolve()
    request_hash, err = _artifact_hash(root, request_rel)
    if err:
        raise ValueError(f"review request unreadable: {err}")
    if not isinstance(expected_request_sha256, str) or request_hash != expected_request_sha256:
        raise ValueError("Review request changed since dispatch; do not bind a response to another packet")
    expected_paths, report_hash = _packet_evidence(root, request_rel)
    if not artifacts:
        artifacts = expected_paths
    if len(artifacts) != len(expected_paths) or {_norm_rel(p) for p in artifacts} != set(expected_paths):
        raise ValueError("reviewed artifacts must cover exactly the current Job prompt set")
    if not _valid_text(reviewer):
        raise ValueError("reviewer session identifier is required")
    rows = []
    seen = set()
    for rel in artifacts:
        norm = _norm_rel(rel)
        if norm in seen:
            raise ValueError(f"duplicate reviewed artifact: {rel}")
        seen.add(norm)
        actual, err = _artifact_hash(root, rel)
        if err:
            raise ValueError(f"reviewed artifact unreadable: {rel}: {err}")
        rows.append({"artifact_id": artifact_id(norm), "path": norm,
                     "artifact_sha256": actual})
    doc = {
        "schema": REVIEW_SCHEMA,
        "review_request": request_rel,
        "review_request_sha256": request_hash,
        "art_review_sha256": report_hash,
        "reviewer": reviewer,
        "reviewed_at": now(),
        "reviewed_artifacts": rows,
    }
    schema_errors = _schema_errors(doc, REVIEW_SCHEMA_PATH)
    if schema_errors:
        raise ValueError("generated receipt violates schema: " + "; ".join(schema_errors[:4]))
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
    schema_errors = _schema_errors(doc, SKIP_SCHEMA_PATH)
    if schema_errors:
        raise ValueError("generated skip receipt violates schema: " + "; ".join(schema_errors[:4]))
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
    wr.add_argument("--request-sha256", required=True, help="Request digest captured before reviewer dispatch")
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
                                artifacts=args.artifact, request_rel=args.request,
                                expected_request_sha256=args.request_sha256)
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
