# -*- coding: utf-8 -*-
"""Build gate-status/v3 from a contract result and a resolved context.

The generator is deliberately deterministic: it records what the checker
observed, not an artistic verdict.  It never starts an engine or a model.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import review_receipt
import execution_evidence

REPO = Path(__file__).resolve().parents[1]
SCHEMA = REPO / "schemas" / "gate-status-v3.schema.json"


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _sha_file(path: Path) -> str | None:
    try:
        if path.is_file():
            return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None
    return None


def _reason(code: str, path: str, message: str, action: str = "按 Reason 修复后重跑") -> dict:
    return {"reason_code": code or "E_CONTRACT", "path": path or ".",
            "message": message or code or "contract error",
            "action": action, "severity": "ERROR"}


def _state_of(check: dict) -> str:
    st = str(check.get("state") or "")
    return st if st in ("NOT_APPLICABLE", "MISSING", "PRESENT", "VALID", "STALE", "BLOCKED") else "BLOCKED"


def _evidence_path(root: Path, rel: str) -> str:
    """Turn a contract path/pattern into a concrete, schema-safe evidence path.

    Contract artifacts may be directories, ``<JOB>`` expansions or globs.  The
    gate status records evidence for a real file or the containing directory;
    it must not smuggle a glob into a field whose contract is a concrete path.
    """
    rel = (rel or "").replace("\\", "/")
    if not rel:
        return "."
    if "<" in rel:
        rel = rel.split("<", 1)[0]
    if "*" in rel:
        try:
            matches = sorted(p for p in root.glob(rel) if p.exists())
        except (OSError, ValueError):
            matches = []
        if matches:
            return matches[0].relative_to(root).as_posix()
        rel = str(Path(rel).parent).replace("\\", "/")
    rel = rel.rstrip("/")
    return rel or "."


def _review(root: Path) -> dict:
    return review_receipt.read_review_state(root)


def build(root: str | Path, route: str, stage: str, scope: str,
          checks: list[dict], errors: list[dict], context_result: dict | None,
          artifact_entries: dict | None = None, contract_rel: str | None = None) -> dict:
    root = Path(root).resolve()
    entries = artifact_entries or {}
    error_codes: dict[str, list[str]] = {}
    for e in errors:
        aid = str(e.get("artifact_id") or "")
        code = e.get("code")
        if code and code not in error_codes.setdefault(aid, []):
            error_codes[aid].append(code)

    rank = {"NOT_APPLICABLE": 0, "PRESENT": 1, "VALID": 2,
            "STALE": 3, "MISSING": 4, "BLOCKED": 5}
    merged: dict[str, dict] = {}
    for chk in checks:
        aid = str(chk.get("artifact_id") or "")
        entry = entries.get(aid) or {}
        rel = str(entry.get("path") or "")
        evidence_rel = _evidence_path(root, rel)
        if evidence_rel == ".":
            evidence_rel = aid or "task"
        state = _state_of(chk)
        prev = merged.get(aid)
        if prev is None:
            merged[aid] = {
                "artifact_id": aid,
                "path": evidence_rel,
                "artifact_state": state,
                "artifact_sha256": _sha_file(root / evidence_rel),
                "schema_path": entry.get("schema"),
                "validator_id": f"contract.{aid}" if aid else "contract.unknown",
                "validator_version": "1.0.0",
                "checked_at": now(),
                "stage": stage,
                "delivery_scope": scope,
                "dependencies": [],
                "input_fingerprint": (context_result or {}).get("fingerprint"),
                "last_valid_snapshot_ref": None,
                "reason_codes": list(error_codes.get(aid) or []),
            }
        else:
            if rank.get(state, 0) > rank.get(prev["artifact_state"], 0):
                prev["artifact_state"] = state
            prev["reason_codes"] = sorted(set(prev["reason_codes"]) | set(error_codes.get(aid) or []))
    evidence = list(merged.values())

    sources = []
    for s in (context_result or {}).get("sources", []):
        sources.append({
            "source_id": s.get("source_id"),
            "kind": s.get("kind") or "other",
            "path": s.get("path") or "",
            "required_by_contract": bool(s.get("required_by_contract")),
            "requirement_reasons": s.get("requirement_reasons") or ["ROUTE_MATERIAL"],
            "scope_state": s.get("scope_state") or "UNRESOLVED",
            "requirement_state": s.get("requirement_state") or "UNRESOLVED",
            "availability": s.get("availability") or "UNRESOLVED",
            "content_class": s.get("content_class") or "unknown",
            "integrity_state": s.get("integrity_state") or "NOT_CHECKED",
            "declared_coverage": s.get("declared_coverage"),
            "verified_coverage": s.get("verified_coverage") or "not_checked",
            "source_sha256": s.get("source_sha256"),
            "byte_length": s.get("byte_length"),
            "total_lines": s.get("total_lines"),
            "reason_codes": s.get("reason_codes") or [],
            "evidence_ref": s.get("evidence_ref"),
        })

    required_bad = any(
        s["required_by_contract"] and (s["availability"] != "PRESENT" or s["integrity_state"] != "INTACT")
        for s in sources)
    optional_bad = any(
        (not s["required_by_contract"]) and (s["availability"] != "PRESENT" or s["integrity_state"] not in ("INTACT", "NOT_CHECKED"))
        for s in sources)
    if required_bad:
        input_state = "BLOCKED"
    elif optional_bad:
        input_state = "PARTIAL"
    else:
        input_state = "FULL"

    contract_errors = [
        _reason(e.get("code"), e.get("artifact_id") or "", e.get("detail") or "")
        for e in errors
    ]
    state = "PASS" if not errors else "BLOCKED"
    return {
        "schema_version": "gate-status/v3",
        "generated_at": now(),
        "input": {
            "state": input_state,
            "sources": sources,
            "degradations": [],
            "reasons": [r for r in contract_errors if r["reason_code"].startswith("E_CONTEXT")],
        },
        "contract": {
            "state": state,
            "stage": stage,
            "evidence": evidence,
            "errors": contract_errors,
        },
        "review": _review(root),
        "execution": execution_evidence.read_execution(root),
    }


def validate(doc: dict) -> list[str]:
    try:
        import jsonschema
    except ImportError:
        return ["E_SCHEMA_UNAVAILABLE: jsonschema not installed; run python -m pip install -r config/requirements-gate.txt"]
    try:
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        v = jsonschema.Draft202012Validator(schema)
        return [e.message for e in sorted(v.iter_errors(doc), key=lambda e: list(e.path))]
    except Exception as exc:  # pragma: no cover
        return [str(exc)]
