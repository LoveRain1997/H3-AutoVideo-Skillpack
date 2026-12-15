# -*- coding: utf-8 -*-
"""Machine-verified reading receipt for route-critical Skill files.

The problem this closes: an agent can write "已完整读完动作库 5582 行" in prose
and no gate can tell whether it read a page or nothing.  This module reads the
actual files, records their normalized sha256 + line count, and the stage gate
re-reads them on every check.  Any missing, stale, or partial entry blocks.

It proves file identity and coverage, not understanding.  Art judgment stays
with the independent audit.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CONTRACT_REL = "core/quality/route-reading-contract.json"
RECEIPT_REL = Path("task") / "reading-receipt.json"
SCHEMA = "reading-receipt/v1"


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _normalized(path: Path) -> tuple[bytes, int]:
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return data, len(data.decode("utf-8").splitlines())


def _atomic_write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".reading-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


def load_contract() -> dict:
    return json.loads((REPO / CONTRACT_REL).read_text(encoding="utf-8"))


def contract_sha256() -> str:
    data, _ = _normalized(REPO / CONTRACT_REL)
    return _sha(data)


def required_files(route: str) -> list[dict]:
    doc = load_contract()
    route_doc = (doc.get("routes") or {}).get(route) or {}
    return list(route_doc.get("files") or [])


def detect_task_type(root: Path, route: str) -> str:
    for rel, key in (("project.manifest.json", "task_type"),
                     ("task/creative_context.json", "task_type"),
                     ("project.json", "task_type")):
        p = root / rel
        if not p.is_file():
            continue
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        value = doc.get(key)
        if isinstance(value, str) and value:
            return value
    return {"dance": "full_music_mv", "drama": "episode",
            "motion_transfer": "full_source_motion_sequence"}.get(route, "UNKNOWN")


def open_receipt(root: str | Path, route: str, task_type: str | None = None, *,
                 readings: list[dict] | None = None) -> dict:
    """Read every contract file now and write task/reading-receipt.json."""
    root = Path(root).resolve(strict=True)
    task_type = task_type or detect_task_type(root, route)
    files = required_files(route)
    if not files:
        raise ValueError(f"route {route!r} has no reading contract")
    entries = []
    for item in files:
        rel = str(item.get("path") or "")
        path = (REPO / rel).resolve()
        try:
            path.relative_to(REPO.resolve())
        except ValueError as exc:
            raise ValueError(f"reading contract path escapes repo: {rel}") from exc
        if not path.is_file():
            raise FileNotFoundError(f"required reading file missing: {rel}")
        data, lines = _normalized(path)
        if readings is not None:
            readings.append({"path": rel, "why": item.get("why", ""),
                             "sha256": _sha(data), "text": data.decode("utf-8")})
        entries.append({
            "path": rel,
            "sha256": _sha(data),
            "total_lines": lines,
            "covered_lines": f"1-{lines}" if lines else "0-0",
            "full": True,
            "why": item.get("why", ""),
        })
    doc = {
        "schema_version": SCHEMA,
        "route": route,
        "task_type": task_type,
        "contract_path": CONTRACT_REL,
        "contract_sha256": contract_sha256(),
        "generated_at": now(),
        "files": entries,
    }
    _atomic_write(root / RECEIPT_REL, doc)
    return doc


def verify_receipt(root: str | Path, route: str,
                   task_type: str | None = None) -> list[dict]:
    """Return errors as {code,path,reason,action}; empty means valid."""
    root = Path(root).resolve()
    path = root / RECEIPT_REL
    if not path.is_file():
        return [{
            "code": "E_READING_RECEIPT_MISSING",
            "path": RECEIPT_REL.as_posix(),
            "reason": "缺少机器可核的阅读回执；prose 里的“完整读取”不算证据",
            "action": f'RUN_READING_OPEN — python scripts/h3av.py reading open --project "{root}" --route {route}',
        }]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [{
            "code": "E_READING_RECEIPT_PARSE",
            "path": RECEIPT_REL.as_posix(),
            "reason": f"reading receipt unreadable: {exc}",
            "action": "REBUILD_READING_RECEIPT — 重新运行 h3av reading open",
        }]
    errors: list[dict] = []
    if doc.get("schema_version") != SCHEMA:
        errors.append({
            "code": "E_READING_RECEIPT_SCHEMA",
            "path": RECEIPT_REL.as_posix(),
            "reason": f"expected {SCHEMA}, got {doc.get('schema_version')!r}",
            "action": "REBUILD_READING_RECEIPT — 重新运行 h3av reading open",
        })
    if doc.get("route") != route:
        errors.append({
            "code": "E_READING_RECEIPT_ROUTE",
            "path": RECEIPT_REL.as_posix(),
            "reason": f"receipt route {doc.get('route')!r} != {route!r}",
            "action": "REBUILD_READING_RECEIPT — 用当前路线重新生成",
        })
    expected_type = task_type or detect_task_type(root, route)
    if doc.get("task_type") != expected_type:
        errors.append({
            "code": "E_READING_RECEIPT_TASK_TYPE",
            "path": RECEIPT_REL.as_posix(),
            "reason": f"receipt task_type {doc.get('task_type')!r} != {expected_type!r}",
            "action": "REBUILD_READING_RECEIPT — 用当前 task_type 重新生成",
        })
    if doc.get("contract_sha256") != contract_sha256():
        errors.append({
            "code": "E_READING_RECEIPT_STALE",
            "path": RECEIPT_REL.as_posix(),
            "reason": "阅读合同已变化，旧回执不能证明当前必读范围",
            "action": "REBUILD_READING_RECEIPT — 重新运行 h3av reading open",
        })
    by_path = {str(e.get("path")): e for e in (doc.get("files") or [])}
    for item in required_files(route):
        rel = str(item.get("path") or "")
        entry = by_path.get(rel)
        if not entry:
            errors.append({
                "code": "E_READING_FILE_MISSING",
                "path": rel,
                "reason": "必读文件未登记到 reading receipt",
                "action": "REBUILD_READING_RECEIPT — 重新运行 h3av reading open",
            })
            continue
        file_path = REPO / rel
        if not file_path.is_file():
            errors.append({
                "code": "E_READING_FILE_UNAVAILABLE",
                "path": rel,
                "reason": "必读文件当前不可访问",
                "action": "RESTORE_FILE — 恢复 Skillpack 文件后重跑",
            })
            continue
        data, lines = _normalized(file_path)
        if entry.get("sha256") != _sha(data) or entry.get("total_lines") != lines:
            errors.append({
                "code": "E_READING_RECEIPT_STALE",
                "path": rel,
                "reason": "文件已变化；回执记录的不是当前版本",
                "action": "REBUILD_READING_RECEIPT — 重新运行 h3av reading open",
            })
            continue
        if not entry.get("full") or entry.get("covered_lines") != f"1-{lines}":
            errors.append({
                "code": "E_READING_FILE_PARTIAL",
                "path": rel,
                "reason": f"只登记了 {entry.get('covered_lines')!r}，不是 1-{lines} 全文",
                "action": "REBUILD_READING_RECEIPT — 重新运行 h3av reading open",
            })
    return errors
