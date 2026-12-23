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
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import creative_context_resolver as ccr
from h3_rules import prompt_contract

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


def final_acceptance_errors(root, review):
    """Final-stage semantic gate over the explicit acceptance block.

    Engineering/storyboard/structure checks live elsewhere; this function only
    prevents a technical CONTRACT_PASS from standing in for an unperformed
    visual review or an open blocking finding. A missing block is reported as
    NOT_RUN, not silently accepted.
    """
    root = Path(root).resolve()
    if review.get("state") != "REVIEWED":
        return []
    receipt, error = _read(root, review["basis"]["receipt_path"])
    if error or not isinstance(receipt, dict):
        return [{"code": "E_FINAL_ACCEPTANCE_INVALID",
                 "message": "成片审核回执无法读取，不能计算最终验收"}]
    acceptance = receipt.get("acceptance")
    if not isinstance(acceptance, dict):
        return [{"code": "E_FINAL_ACCEPTANCE_NOT_RUN",
                 "message": "回执缺 acceptance：视觉验收尚未完成，不能把技术/文本 PASS 当最终验收"}]
    errors = []
    if acceptance.get("visual_verification") != "verified":
        errors.append({"code": "E_FINAL_VISUAL_NOT_VERIFIED",
                       "message": "最终视觉验收尚未完成（visual_verification=not_run）；技术抽帧或合同 PASS 不等于视觉通过"})
    verdict = acceptance.get("verdict")
    if verdict != "PASS":
        errors.append({"code": "E_FINAL_ARTISTIC_NOT_PASS",
                       "message": f"独立导演/评审对当前成片的结论为 {verdict!r}，不是 PASS"})
    blocking = acceptance.get("blocking_count")
    if isinstance(blocking, bool) or not isinstance(blocking, int) or blocking < 0:
        errors.append({"code": "E_FINAL_ACCEPTANCE_INVALID",
                       "message": "acceptance.blocking_count 必须是非负整数"})
    elif blocking:
        errors.append({"code": "E_FINAL_BLOCKING_OPEN",
                       "message": f"仍有 {blocking} 条 blocking 未关闭，不能最终通过"})
    return errors


def final_acceptance_dimensions(root, review):
    """Human/CLI-readable split; never collapses unverified visual into PASS."""
    errors = final_acceptance_errors(root, review)
    codes = {row["code"] for row in errors}
    if review.get("state") == "USER_SKIPPED":
        return {"state": "USER_SKIPPED", "visual": "not_run", "artistic": "not_run",
                "blocking_open": 0, "errors": []}
    if not isinstance(review.get("basis"), dict) or review.get("state") != "REVIEWED":
        return {"state": "NOT_RUN", "visual": "not_run", "artistic": "not_run",
                "blocking_open": 0, "errors": []}
    receipt, error = _read(root, review["basis"]["receipt_path"])
    acc = (receipt or {}).get("acceptance") if isinstance(receipt, dict) else None
    if not isinstance(acc, dict):
        return {"state": "NOT_RUN", "visual": "not_run", "artistic": "not_run",
                "blocking_open": 0, "errors": errors}
    visual = acc.get("visual_verification") if acc.get("visual_verification") in ("verified", "not_run") else "not_run"
    artistic = acc.get("verdict") if acc.get("verdict") in ("PASS", "FIX", "BLOCK", "REVIEW") else "NOT_RUN"
    blocking = acc.get("blocking_count") if isinstance(acc.get("blocking_count"), int) and not isinstance(acc.get("blocking_count"), bool) else 0
    state = "ACCEPTED" if not errors else (
        "NOT_RUN" if "E_FINAL_VISUAL_NOT_VERIFIED" in codes or "E_FINAL_ACCEPTANCE_NOT_RUN" in codes else "BLOCKED")
    return {"state": state, "visual": visual, "artistic": artistic,
            "blocking_open": max(0, blocking), "errors": errors}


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
                  request_rel: str = REQUEST_REL, receipt_rel: str = RECEIPT_REL,
                  verdict: str | None = None, visual_verification: str | None = None,
                  blocking_count: int | None = None) -> dict:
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
    supplied = [verdict is not None, visual_verification is not None, blocking_count is not None]
    if any(supplied) and not all(supplied):
        raise ValueError("acceptance requires verdict, visual_verification and blocking_count together")
    if all(supplied):
        if verdict not in ("PASS", "FIX", "BLOCK", "REVIEW"):
            raise ValueError("verdict must be PASS, FIX, BLOCK or REVIEW")
        if visual_verification not in ("verified", "not_run"):
            raise ValueError("visual_verification must be verified or not_run")
        if isinstance(blocking_count, bool) or not isinstance(blocking_count, int) or blocking_count < 0:
            raise ValueError("blocking_count must be a non-negative integer")
        doc["acceptance"] = {
            "verdict": verdict,
            "visual_verification": visual_verification,
            "blocking_count": blocking_count,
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


def review_policy():
    policy = os.environ.get("H3AV_REVIEW_POLICY", "native").strip().lower()
    if policy not in ("native", "signed"):
        raise ValueError("H3AV_REVIEW_POLICY must be native or signed")
    return policy


def host_readiness():
    """Discover only machine policy. A configured verifier is not a review."""
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        return {"state": "NO_VERIFIER", "next": "在运行 h3av 的 Python 环境安装 cryptography"}
    try:
        text = _host_review_key()
    except (OSError, ImportError, KeyError, ValueError):
        return {"state": "NO_KEY", "next": "由管理员从受信独立审核宿主取得 Ed25519 公钥并核对指纹，运行 review host --install-public-key FILE --fingerprint SHA256"}
    try:
        raw = bytes.fromhex(text)
        Ed25519PublicKey.from_public_bytes(raw)
    except (TypeError, ValueError):
        return {"state": "INVALID_KEY", "next": "请管理员修复机器级审核公钥"}
    return {"state": "READY", "fingerprint": hashlib.sha256(raw).hexdigest(),
            "next": "使用已授权的独立审核宿主，review audit --project P --reviewer-command ADAPTER；仅有效签名计入独立证据"}


def install_host_public_key(path, fingerprint):
    """Explicit administrator enrollment only. No private keys, fallback, or key rotation."""
    if host_readiness()["state"] == "NO_VERIFIER":
        raise ValueError("安装公钥前需要 cryptography")
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    raw = bytes.fromhex(Path(path).read_text(encoding="ascii").strip())
    Ed25519PublicKey.from_public_bytes(raw)
    if not fingerprint or hashlib.sha256(raw).hexdigest() != fingerprint.lower():
        raise ValueError("独立来源的公钥 SHA256 不匹配")
    if host_readiness()["state"] != "NO_KEY":
        raise ValueError("不会替换已有机器级信任根")
    if sys.platform == "win32":
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\H3-AutoVideo", 0,
                                winreg.KEY_WRITE | winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            try:
                winreg.QueryValueEx(key, "ReviewEd25519")
            except FileNotFoundError:
                winreg.SetValueEx(key, "ReviewEd25519", 0, winreg.REG_SZ, raw.hex())
            else:
                raise ValueError("机器级公钥已存在")
    else:
        dest = Path("/etc/h3-autovideo/review-ed25519.pub")
        dest.parent.mkdir(mode=0o755, exist_ok=True)
        with dest.open("x", encoding="ascii") as stream:
            stream.write(raw.hex())
    return host_readiness()


def review_message(request, response):
    """Canonical payload for the independent host, never signed by the project."""
    data = {"domain": "h3av/prompt-review/v1", "request": request,
            "review_mode": response.get("review_mode", "EXTERNAL_EXPLICIT"),
            "g2_status": response["g2_status"], "g3_status": response["g3_status"],
            "g2_coverage": sorted(response["g2_coverage"]),
            "g2": response["g2"].replace("\r\n", "\n").strip(),
            "g3": response["g3"].replace("\r\n", "\n").strip()}
    if isinstance(response.get("g2_targets"), dict):
        data["g2_targets"] = {str(k): str(v) for k, v in response["g2_targets"].items()}
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def host_verify_state(request, response, signature):
    """VERIFIED / INVALID / NO_SIGNATURE / NO_KEY / NO_VERIFIER.

    Missing host trust root is an honest UNVERIFIED state, never silently green
    and never misreported as tampering.
    """
    if not signature:
        return "NO_SIGNATURE"
    if not isinstance(request, dict) or not request.get("call_id"):
        return "INVALID"
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        return "NO_VERIFIER"
    try:
        key_text = _host_review_key()
    except (OSError, ImportError, FileNotFoundError, KeyError, ValueError):
        return "NO_KEY"
    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(key_text))
        key.verify(bytes.fromhex(signature), review_message(request, response))
        return "VERIFIED"
    except InvalidSignature:
        return "INVALID"
    except (ValueError, OSError, TypeError, KeyError, AttributeError):
        return "INVALID"


def host_verified(request, response, signature):
    return host_verify_state(request, response, signature) == "VERIFIED"


EVIDENCE_DIR_REL = "task/reviews/prompt-review-calls"


def read_evidence_records(root) -> list[dict]:
    """Read immutable per-call evidence files without trusting their contents."""
    root = Path(root).resolve()
    directory = root / EVIDENCE_DIR_REL
    if not directory.is_dir() or not directory.resolve().is_relative_to(root):
        return []
    records = []
    for path in sorted(directory.glob("*.json")):
        if not path.resolve().is_relative_to(directory):
            records.append({"_invalid": True, "_path": str(path), "_error": "path escapes evidence directory"})
            continue
        try:
            raw = path.read_bytes()
            doc = json.loads(raw.decode("utf-8-sig"))
            if not isinstance(doc, dict):
                raise ValueError("evidence record is not a JSON object")
            doc["_path"] = path.relative_to(root).as_posix()
            # Digest the same bytes that were parsed: a second read could race an edit.
            doc["_bytes_sha256"] = _sha(raw)
            records.append(doc)
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            records.append({"_invalid": True, "_path": path.relative_to(root).as_posix(), "_error": str(exc)})
    return records


def _session_id(value):
    return (isinstance(value, str) and value == value.strip() and 0 < len(value) <= 256
            and value.isprintable() and value.upper() not in
            {"SELF_REVIEW", "NOT_RUN", "UNVERIFIED", "UNKNOWN", "N/A", "NONE", "SELF"})


def _native_digest(record):
    # Detect accidental edits, not an identity attestation.
    fields = ("schema", "call_id", "recorded_at", "request", "response", "host_call")
    return _sha(json.dumps({k: record.get(k) for k in fields}, sort_keys=True,
                           ensure_ascii=False, separators=(",", ":")).encode("utf8"))


def evidence_state(record):
    request, response = record["request"], record["response"]
    if record.get("schema") != "prompt-review-call/native-v1":
        return host_verify_state(request, response, record.get("host_signature"))
    if record.get("host_signature") is not None or record.get("content_sha256") != _native_digest(record):
        return "INVALID"
    if review_policy() == "signed":
        return "NO_SIGNATURE"
    call = record.get("host_call")
    if not isinstance(call, dict):
        return "INVALID"
    creator, reviewer = call.get("creator_session"), call.get("reviewer_session")
    if (not _session_id(creator) or not _session_id(reviewer) or creator.casefold() == reviewer.casefold()
            or call.get("call_id") != request.get("call_id") or not call.get("call_id")
            or response.get("review_mode") not in ("HOST_SESSION", "HOST_SUBAGENT")):
        return "INVALID"
    return "HOST_RECORDED"


def native_exchange(request, creator, timeout):
    """The host dispatches this text packet and relays one isolated session result."""
    if not _session_id(creator) or creator == "CREATOR_SESSION" or review_policy() != "native":
        raise ValueError("需要真实创作会话 ID 和 native 审核模式")
    print(json.dumps({"status": "AWAIT_HOST_REVIEW", "request": request,
                      "return": "由宿主原样转交独立评审 JSON，附 call_id、review_mode、reviewer_session"},
                     ensure_ascii=False), flush=True)
    import queue
    import threading
    replies = queue.Queue()
    def receive():
        try:
            replies.put(sys.stdin.readline())
        except (OSError, UnicodeError):
            replies.put("")
    threading.Thread(target=receive, daemon=True).start()
    try:
        raw = replies.get(timeout=timeout)
    except queue.Empty:
        raise ValueError("NOT_RUN: independent review timeout") from None
    if not raw:
        raise ValueError("NOT_RUN: host returned no independent review")
    return json.loads(raw)


def write_evidence_record(root, request: dict, response: dict, signature: str | None, *, host_call=None) -> str:
    """Append-only evidence record. Existing signed facts are never overwritten."""
    root = Path(root).resolve()
    call_id = request.get("call_id") if isinstance(request, dict) else None
    if not isinstance(call_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,96}", call_id):
        raise ValueError("evidence record requires a safe call_id")
    directory = root / EVIDENCE_DIR_REL
    if not directory.resolve().is_relative_to(root):
        raise ValueError("evidence directory escapes project")
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{call_id}.json"
    if target.exists():
        raise ValueError("evidence record already exists; old signed evidence is immutable")
    doc = {"schema": "prompt-review-call/v1", "call_id": call_id, "recorded_at": now(),
           "request": request, "response": response, "host_signature": signature}
    if host_call is not None:
        doc.update(schema="prompt-review-call/native-v1", host_call=host_call)
        doc["content_sha256"] = _native_digest(doc)
        if evidence_state(doc) != "HOST_RECORDED":
            raise ValueError("UNVERIFIED: 宿主独立会话、调用 ID 或审核方式不匹配")
    try:
        with target.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    except FileExistsError as exc:
        raise ValueError("evidence record already exists; old signed evidence is immutable") from exc
    return target.relative_to(root).as_posix()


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


def _render_audit_receipt(*, request, basis, response, signature, verified,
                          call_id, request_hash, mode, g1_status, g1_body,
                          evidence_calls, combined) -> str:
    import review_coverage as rc
    current_assurance = next((row.get("assurance") for row in (combined or {}).get("verified_calls") or []
                              if row.get("call_id") == call_id), None)
    batches = []
    seen_calls = set()
    # Keep every still-valid historical batch as its original fact.
    ordered_calls = sorted(evidence_calls, key=lambda row: (
        min((rc._sequence_key(p) for p in row.get("valid_targets") or ["~"]), default=(10 ** 9, "~")),
        str(row.get("call_id"))))
    for call in ordered_calls:
        valid = list(call.get("valid_targets") or [])
        if not valid:
            continue
        seen_calls.add(call.get("call_id"))
        req = call.get("request") or {}
        resp = call.get("response") or {}
        files = {p: req["review_targets"][p] for p in valid if p in (req.get("review_targets") or {})}
        if not files:
            continue
        batch_status = ("PASS" if isinstance(resp.get("g2_targets"), dict)
                        and all(resp["g2_targets"].get(p) == "PASS" for p in valid)
                        else resp.get("g2_status"))
        row = {"files": files, "status": batch_status,
               "basis_sha256": req.get("basis_sha256"), "call_id": call.get("call_id"),
               "review_mode": req.get("review_mode")}
        batches.append("审核批次：" + json.dumps(row, ensure_ascii=False) + "\n" + resp.get("g2", "").strip())
    if call_id not in seen_calls:
        files = {p: request["review_targets"][p] for p in response["g2_coverage"]}
        batch_status = ("PASS" if isinstance(response.get("g2_targets"), dict)
                        and all(response["g2_targets"].get(p) == "PASS"
                                for p in response["g2_coverage"])
                        else response["g2_status"])
        row = {"files": files, "status": batch_status,
               "basis_sha256": basis["basis_sha256"], "call_id": call_id,
               "review_mode": request.get("review_mode")}
        batches.append("审核批次：" + json.dumps(row, ensure_ascii=False) + "\n" + response["g2"].strip())
    g2_body = "\n\n".join(batches)
    comp = basis.get("basis_components") or {}
    lines = [
        "# H3 Prompt Audit — G1/G2/G3 回执",
        "审计对象：当前完整提示词集合",
        "审计对象 SHA256：" + basis["prompt_sha256"],
        "审计依据：当前导演母稿、参考权责与独立审查投喂包",
        "审计依据 SHA256：" + basis["basis_sha256"],
        "设计依据 SHA256：" + str(comp.get("design_sha256", "NOT_RECORDED")),
        "审核规则 SHA256：" + str(comp.get("review_rules_sha256", "NOT_RECORDED")),
        "请求包格式 SHA256：" + str(comp.get("request_format_sha256", "NOT_RECORDED")),
        "审计方式：" + mode,
        "评审调用：" + call_id,
        "评审请求 SHA256：" + request_hash,
        "调用证据：" + ("INDEPENDENT_REVIEW" if verified else "UNVERIFIED"),
        "审核证据等级：" + (current_assurance or "UNVERIFIED"),
        *(["宿主签名：" + signature] if verified and signature else []),
        *(["独立性依据：宿主会话记录（未签名）：内容哈希只防误改，不是身份认证；需要签名认证时设 H3AV_REVIEW_POLICY=signed"]
          if verified and not signature else []),
        "G1 结论：" + g1_status, "G2 结论：" + response["g2_status"], "G3 结论：" + response["g3_status"],
        "", "## G1 — Design Readiness", g1_body,
        "", "## G2 — Batch Prompt Integrity", g2_body,
        "", "## G3 — Whole-Work Consistency", response["g3"].strip(),
        "", RECHECK, "",
    ]
    return "\n".join(lines)


def run_prompt_audit(root, route, command, *, timeout=600, include_source_text=False, native_creator=None):
    """Explicit pre-generation independent process; never sign a film receipt."""
    import importlib.util
    import uuid
    import check_deliverables as cd
    import drama_session
    import review_coverage as rc
    root = Path(root).resolve()
    if bool(command) == (native_creator is not None) or not 1 <= timeout <= 3600:
        raise ValueError("select one review transport and timeout 1..3600")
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
    fields = prompt_contract.parse_audit_fields(header)
    def _hex_field(name):
        value = fields.get(name)
        return value if isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) else None
    old_design = _hex_field("设计依据 SHA256")
    old_basis = _hex_field("审计依据 SHA256")
    old_g1_value = fields.get("G1")
    old_g1 = old_g1_value if old_g1_value in {
        "PASS", "FIX", "BLOCK", "REVIEW", "NOT_RUN", "PARTIAL", "UNVERIFIED", "WAIVED"
    } else None
    design_now = (basis.get("basis_components") or {}).get("design_sha256")
    design_same = bool(old_design and design_now and old_design == design_now) or bool(
        not old_design and old_basis and old_basis == basis["basis_sha256"])
    if not design_same and route in rc.INDEPENDENT_VIDEO_ROUTES:
        # Per-target design evidence may still cover unchanged targets after a
        # mechanical/local design edit; only a full-scope change resets G1.
        scope_now = rc.review_scope(root, basis, route)
        design_same = scope_now.get("status") == "COVERED" or \
            scope_now.get("review_mode") == "incremental"
    if g1 and g1.group(1).strip() and design_same and old_g1:
        g1_status, g1_body = old_g1, g1.group(1).strip()
    else:
        g1_status, g1_body = "NOT_RUN", "主窗口尚未登记与当前依据一致的 G1；须实际核对设计，不由评审进程代签。"
    call_id = uuid.uuid4().hex
    request["call_id"] = call_id
    # Match the exact UTF-8 transport serialization in drama_session.invoke.
    request_text = json.dumps(request, ensure_ascii=False)
    response = (native_exchange(request, native_creator, timeout) if native_creator is not None
                else drama_session.invoke(command, request, timeout=timeout))
    allowed = {"PASS", "FIX", "BLOCK", "REVIEW", "PARTIAL", "UNVERIFIED"}
    if not isinstance(response, dict) or any(response.get(k) not in allowed for k in ("g2_status", "g3_status")):
        raise ValueError("reviewer did not return recognized G2/G3 verdicts")
    # A request listing targets does not prove the reviewer reviewed them.
    coverage = response.get("g2_coverage")
    if not isinstance(coverage, list) or not all(isinstance(path, str) for path in coverage) or len(set(coverage)) != len(coverage):
        raise ValueError("reviewer must explicitly return unique g2_coverage paths")
    expected_bodies = set((request.get("prompts") or {}).keys())
    expected_targets = request.get("review_targets") or {}
    if not coverage or any(path not in expected_bodies for path in coverage) or \
            (response["g2_status"] == "PASS" and set(coverage) != expected_bodies):
        scope_note = "本轮请求目标" if request.get("review_mode") == "incremental" else "当前全部提示词路径"
        raise ValueError("G2 PASS requires actual coverage of all " + scope_note)
    g2_targets = response.get("g2_targets")
    if g2_targets is not None:
        if not isinstance(g2_targets, dict) or set(g2_targets) != set(coverage) or any(
                value not in ("PASS", "FIX", "BLOCK") for value in g2_targets.values()):
            raise ValueError("g2_targets must map every covered path to PASS/FIX/BLOCK")
        if response["g2_status"] == "PASS" and any(value != "PASS" for value in g2_targets.values()):
            raise ValueError("G2 PASS conflicts with a non-PASS target verdict")
    for key in ("g2", "g3"):
        if not _valid_text(response.get(key)):
            raise ValueError("reviewer did not return evidence: " + key)
        if re.search(r"(?m)^## G[123]\s*[-—–]", response[key]):
            raise ValueError("conflicting top-level audit sections")
    coverage_line = "审核批次：" + json.dumps({"files": {p: expected_targets[p] for p in coverage},
                                             "status": response["g2_status"], "basis_sha256": basis["basis_sha256"],
                                             "call_id": call_id, "review_mode": request.get("review_mode")},
                                            ensure_ascii=False)
    if request.get("review_mode") == "full" and route in ("dance", "drama") and \
            g1_status == response["g2_status"] == response["g3_status"] == "PASS":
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
    stored_response = {"review_mode": mode, "g2_status": response["g2_status"],
                       "g3_status": response["g3_status"],
                       "g2_coverage": list(response["g2_coverage"]),
                       "g2": response["g2"], "g3": response["g3"]}
    if g2_targets is not None:
        stored_response["g2_targets"] = dict(g2_targets)
    host_call = None
    if native_creator is not None:
        if "host_signature" in response:
            raise ValueError("签名结果须由受信适配器直接返回，不能改作未签名会话")
        host_call = {"creator_session": native_creator, "reviewer_session": response.get("reviewer_session"),
                     "call_id": response.get("call_id")}
    evidence_rel = write_evidence_record(root, request, stored_response, signature, host_call=host_call)
    ev_state = rc.evaluate_evidence(root, route, basis)
    combined = rc.combined_audit_status(root, route, basis, ev_state)
    assurance = next((c["assurance"] for c in ev_state["verified_calls"] if c["call_id"] == call_id), "UNVERIFIED")
    verified = assurance in ("VERIFIED", "HOST_RECORDED")
    audit = _render_audit_receipt(
        request=request, basis=basis, response=stored_response, signature=signature,
        verified=verified, call_id=call_id, request_hash=request_hash, mode=mode,
        g1_status=g1_status, g1_body=g1_body,
        evidence_calls=ev_state.get("verified_calls") or [], combined=combined)
    for target, text in zip(targets, (request_text, audit)):
        target.write_bytes(text.encode("utf-8"))
    all_pass = all(v == "PASS" for v in (g1_status, stored_response["g2_status"], stored_response["g3_status"]))
    status = "REVIEW_RETURNED" if verified and all_pass and combined.get("complete") else "REVIEW_REQUIRED"
    return {"status": status, "assurance": assurance, "evidence": "INDEPENDENT_REVIEW" if verified else "UNVERIFIED",
            "call_id": call_id, "request_sha256": request_hash,
            "basis_sha256": basis["basis_sha256"], "prompt_sha256": basis["prompt_sha256"],
            "review_mode": request.get("review_mode"),
            "required_targets": list((request.get("review_targets") or {}).keys()),
            "context_prompts": list((request.get("context_prompts") or {}).keys()),
            "affected_handoffs": request.get("affected_handoffs") or [],
            "missing_targets": combined.get("missing") or [],
            "evidence_record": evidence_rel,
            "G1": g1_status, "G2": stored_response["g2_status"], "G3": stored_response["g3_status"],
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
