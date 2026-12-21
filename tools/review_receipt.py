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


def delivery_review_errors(root, review, *, edited=False):
    """Check the full run even on explicit review skip. Edited films bind separately."""
    root = Path(root).resolve()
    last, error = _read(root, "task/last-run.json")
    if error or not isinstance(last, dict):
        return ["缺少当前运行交付记录 task/last-run.json"]
    delivery = last.get("delivery") or {}
    rel = delivery.get("file")
    if delivery.get("scope") != "full" or delivery.get("status") != "merged" or not rel:
        return ["当前运行尚未完成全片合并"]
    actual, error = _artifact_hash(root, rel)
    if error or actual != delivery.get("sha256"):
        return ["当前成片缺失或交付摘要已过期"]
    if edited or review.get("state") != "REVIEWED":
        return []
    receipt, error = _read(root, review["basis"]["receipt_path"])
    if error or not isinstance(receipt, dict):
        return ["成片审核回执无法读取"]
    if not any(row.get("path") == rel and row.get("artifact_sha256") == actual
               for row in receipt.get("reviewed_artifacts", [])):
        return ["当前最终成片未列入实际评审回执；复核后用 review write --artifact " + rel]
    return []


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
                  request_rel: str = REQUEST_REL, receipt_rel: str = RECEIPT_REL) -> dict:
    root = Path(root).resolve()
    request_hash, err = _artifact_hash(root, request_rel)
    if err:
        raise ValueError(f"review request unreadable: {err}")
    if not artifacts:
        raise ValueError("at least one reviewed artifact is required")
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


def _host_review_key():
    """Machine policy only. Never accept keys from a project, CLI argument or response."""
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\H3-AutoVideo",
                            0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return winreg.QueryValueEx(key, "ReviewEd25519")[0]
    return Path("/etc/h3-autovideo/review-ed25519.pub").read_text(encoding="ascii").strip()


def review_message(request, response):
    """Canonical payload for the independent host, never signed by the project."""
    data = {"domain": "h3av/prompt-review/v1", "request": request,
            "review_mode": response.get("review_mode", "EXTERNAL_EXPLICIT"),
            "g2_status": response["g2_status"], "g3_status": response["g3_status"],
            "g2_coverage": sorted(response["g2_coverage"]),
            "g2": response["g2"].replace("\r\n", "\n").strip(),
            "g3": response["g3"].replace("\r\n", "\n").strip()}
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def host_verified(request, response, signature):
    if not signature or not isinstance(request, dict) or not request.get("call_id"):
        return False
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        return False
    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(_host_review_key()))
        key.verify(bytes.fromhex(signature), review_message(request, response))
        return True
    except (InvalidSignature, ValueError, OSError, TypeError, KeyError, AttributeError):
        return False


RECHECK = "Final Recheck：仅核对调用前后输入快照；未完成的修复须实际复审，不自动批准。"


def verified_audit(raw, sections, call, signature, g2, g3, mode="EXTERNAL_EXPLICIT"):
    """Reconstruct the signed response from the existing receipt, including all prose."""
    try:
        request = json.loads(raw)
        if not isinstance(request, dict) or request.get("call_id") != call:
            return False
        line, body = sections["G2"].split("\n", 1)
        if not line.startswith("审核批次：") or not sections["G3"].endswith("\n\n" + RECHECK):
            return False
        batch = json.loads(line.split("：", 1)[1])
        if batch["status"] != g2 or batch["basis_sha256"] != request["basis_sha256"]:
            return False
        response = {"review_mode": mode, "g2_status": g2, "g3_status": g3, "g2_coverage": list(batch["files"]),
                    "g2": body, "g3": sections["G3"].removesuffix("\n\n" + RECHECK)}
        return host_verified(request, response, signature)
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def run_prompt_audit(root, route, command, *, timeout=600, include_source_text=False):
    """Explicit pre-generation independent process; never sign a film receipt."""
    import importlib.util
    import uuid
    import check_deliverables as cd
    import drama_session
    root = Path(root).resolve()
    if not command or not 1 <= timeout <= 3600:
        raise ValueError("explicit reviewer command and timeout 1..3600 required")
    spec = importlib.util.spec_from_file_location(
        "_h3_review_packet", REPO / "dance-quality-system/build_review_request.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    request, basis = builder.compose_audit(root, route, include_source_text=include_source_text)
    audit_path = root / "task/prompt-audit.md"
    prior = ccr.safe_read(root, "task/prompt-audit.md") if audit_path.exists() else None
    if prior is not None and not prior.get("ok"):
        raise ValueError("existing prompt audit unreadable")
    prior_bytes = prior["data"] if prior else None
    old = prior_bytes.decode("utf-8-sig").replace("\r\n", "\n") if prior_bytes else ""
    header = old.split("## G1", 1)[0]
    g1 = re.search(r"(?ms)^## G1\s*[-—–]\s*Design Readiness\s*\n(.*?)(?=^## G[23]\s*[-—–]|\Z)", old)
    old_basis = re.search(r"(?m)^审计依据 SHA256\s*[:：]\s*([0-9a-f]{64})\s*$", header)
    old_g1 = re.search(r"(?m)^G1 结论\s*[:：]\s*(PASS|FIX|BLOCK|REVIEW|NOT_RUN|PARTIAL|UNVERIFIED|WAIVED)\s*$", header)
    if g1 and g1.group(1).strip() and old_basis and old_basis.group(1) == basis["basis_sha256"] and old_g1:
        g1_status, g1_body = old_g1.group(1), g1.group(1).strip()
    else:
        g1_status, g1_body = "NOT_RUN", "主窗口尚未登记与当前依据一致的 G1；须实际核对设计，不由评审进程代签。"
    call_id = uuid.uuid4().hex
    request["call_id"] = call_id
    # Match the exact UTF-8 transport serialization in drama_session.invoke.
    request_text = json.dumps(request, ensure_ascii=False)
    response = drama_session.invoke(command, request, timeout=timeout)
    allowed = {"PASS", "FIX", "BLOCK", "REVIEW", "PARTIAL", "UNVERIFIED"}
    if not isinstance(response, dict) or any(response.get(k) not in allowed for k in ("g2_status", "g3_status")):
        raise ValueError("reviewer did not return recognized G2/G3 verdicts")
    # A request listing all files does not prove that the reviewer reviewed them.
    coverage = response.get("g2_coverage")
    if not isinstance(coverage, list) or not all(isinstance(path, str) for path in coverage) or len(set(coverage)) != len(coverage):
        raise ValueError("reviewer must explicitly return unique g2_coverage paths")
    expected = basis["review_targets"]
    if not coverage or any(path not in expected for path in coverage) or (response["g2_status"] == "PASS" and set(coverage) != set(expected)):
        raise ValueError("G2 PASS requires actual coverage of all current prompt paths")
    coverage_line = "审核批次：" + json.dumps({"files": {p: expected[p] for p in coverage},
                                             "status": response["g2_status"], "basis_sha256": basis["basis_sha256"]}, ensure_ascii=False)
    for key in ("g2", "g3"):
        if not _valid_text(response.get(key)):
            raise ValueError("reviewer did not return evidence: " + key)
        if re.search(r"(?m)^## G[123]\s*[-—–]", response[key]):
            raise ValueError("conflicting top-level audit sections")
    if route in ("dance", "drama") and g1_status == response["g2_status"] == response["g3_status"] == "PASS":
        import review_coverage as rc
        errors = rc.shot_errors({"G1": g1_body, "G2": coverage_line + "\n" + response["g2"],
                                   "G3": response["g3"]}, basis[f"{route}_review"], route)
        if errors:
            raise ValueError(errors[0]["reason"])
    after = cd.audit_basis(root, route)
    if any(after[k] != basis[k] for k in ("basis_sha256", "prompt_sha256", "basis_components", "review_job_inputs")):
        raise ValueError("review target changed during review; result not applied")
    if (audit_path.read_bytes() if audit_path.is_file() else None) != prior_bytes:
        raise ValueError("creator audit changed during review; result not applied")
    prompt_request_rel = builder.contract.PROMPT_REVIEW_REQUEST
    targets = [root / prompt_request_rel, audit_path]
    for target in targets:
        if not target.resolve().is_relative_to(root) or target.is_symlink():
            raise ValueError("review output escapes project: " + str(target))
        target.parent.mkdir(parents=True, exist_ok=True)
    request_hash = _sha(request_text.encode("utf-8"))
    mode = response.get("review_mode", "EXTERNAL_EXPLICIT")
    if mode not in ("EXTERNAL_EXPLICIT", "HOST_SESSION", "HOST_INDEPENDENT", "HOST_SUBAGENT"):
        raise ValueError("unknown host review mode")
    signature = response.get("host_signature")
    verified = host_verified(request, response, signature)
    evidence = "INDEPENDENT_REVIEW" if verified else "UNVERIFIED"
    audit = "\n".join([
        "# H3 Prompt Audit — G1/G2/G3 回执",
        "审计对象：当前完整提示词集合",
        "审计对象 SHA256：" + basis["prompt_sha256"],
        "审计依据：当前导演母稿、参考权责与独立审查投喂包",
        "审计依据 SHA256：" + basis["basis_sha256"],
        "审计方式：" + mode,
        "G1 结论：" + g1_status, "G2 结论：" + response["g2_status"], "G3 结论：" + response["g3_status"],
        "评审调用：" + call_id,
        "评审请求 SHA256：" + request_hash,
        "调用证据：" + evidence,
        *(["宿主签名：" + signature] if verified else []),
        "", "## G1 — Design Readiness", g1_body,
        "", "## G2 — Batch Prompt Integrity", coverage_line, response["g2"].strip(),
        "", "## G3 — Whole-Work Consistency", response["g3"].strip(),
        "", "Final Recheck：仅核对调用前后输入快照；未完成的修复须实际复审，不自动批准。", "",
    ])
    for target, text in zip(targets, (request_text, audit)):
        target.write_bytes(text.encode("utf-8"))
    status = "REVIEW_RETURNED" if verified and all(v == "PASS" for v in (
        g1_status, response["g2_status"], response["g3_status"])) else "REVIEW_REQUIRED"
    return {"status": status, "evidence": evidence, "call_id": call_id, "request_sha256": request_hash,
            "basis_sha256": basis["basis_sha256"], "prompt_sha256": basis["prompt_sha256"],
            "G1": g1_status, "G2": response["g2_status"], "G3": response["g3_status"],
            "files": [p.relative_to(root).as_posix() for p in targets],
            "note": "Actual process returned text review; no final film receipt or generation authorization. "
                    "Run the existing contract checks separately."}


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
