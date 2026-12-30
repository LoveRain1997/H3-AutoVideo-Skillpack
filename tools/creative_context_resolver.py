# -*- coding: utf-8 -*-
"""creative-context/v2 resolver.

Resolves declared sources against the project root, verifies path containment,
hashes the bytes read from one open handle, verifies text read ranges, computes
the context lock fingerprint and writes the resolver-owned `computed` block.

This module does not judge directing quality and never starts a model.
"""
from __future__ import annotations

import json
import os
import stat
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

from runtime_paths import local_now as now, sha256_bytes as _sha

try:
    import jsonschema
    HAVE_JSONSCHEMA = True
except ImportError:  # pragma: no cover
    HAVE_JSONSCHEMA = False

REPO = Path(__file__).resolve().parents[1]
SCHEMA = REPO / "schemas" / "creative-context-v2.schema.json"
MATRIX = REPO / "core" / "quality" / "route-units-v5-task-type-matrix.json"
CONTEXT_REL = Path("task") / "creative_context.json"

ZERO = "0" * 64
MATERIAL_KINDS = {
    "audio": "audio",
    "lyrics": "lyrics",
    "images": "image",
    "image": "image",
    "source_videos": "video",
    "video": "video",
    "script": "script",
    "story": "reference_document",
    "characters": "reference_document",
    "locations": "reference_document",
    "user_constraints": "other",
    "execution": "other",
}


def _atomic_write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".ctx-", suffix=".json", dir=str(path.parent))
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


def _is_junction(p: Path) -> bool:
    try:
        return bool(p.is_junction())
    except (AttributeError, OSError):
        return False


def _check_components(root: Path, rel: str) -> list[str]:
    bad: list[str] = []
    cur = root
    for part in PurePosixPath(rel).parts:
        cur = cur / part
        try:
            if cur.is_symlink() or _is_junction(cur):
                bad.append(f"reparse_point:{cur.relative_to(root).as_posix()}")
        except OSError:
            bad.append(f"unreadable:{cur}")
    return bad


def safe_read(root: Path, rel: str) -> dict:
    """Read one project-relative regular file, rejecting path escapes."""
    root = root.resolve(strict=True)
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel:
        return {"ok": False, "code": "E_PATH_INVALID", "message": "path must be project-relative POSIX"}
    parts = PurePosixPath(rel).parts
    if any(p in ("", ".", "..") for p in parts):
        return {"ok": False, "code": "E_PATH_TRAVERSAL", "message": "path contains . or .."}
    bad = _check_components(root, rel)
    if bad:
        return {"ok": False, "code": "E_PATH_REPARSE", "message": ", ".join(bad)}
    target = root / Path(*parts)
    try:
        real = target.resolve(strict=True)
    except (OSError, RuntimeError):
        return {"ok": False, "code": "E_PATH_MISSING", "message": "cannot resolve path"}
    try:
        real.relative_to(root)
    except ValueError:
        return {"ok": False, "code": "E_PATH_ESCAPE", "message": "resolved path escapes project root"}
    try:
        st = real.stat()
    except OSError as exc:
        return {"ok": False, "code": "E_PATH_UNREADABLE", "message": str(exc)}
    if not stat.S_ISREG(st.st_mode):
        return {"ok": False, "code": "E_PATH_NOT_REGULAR", "message": "not a regular file"}
    try:
        with open(real, "rb") as fh:
            fst = os.fstat(fh.fileno())
            data = fh.read()
    except OSError as exc:
        return {"ok": False, "code": "E_PATH_UNREADABLE", "message": str(exc)}
    # Same file after read?  This is the cheap TOCTOU check; full atomicity is
    # OS/filesystem dependent, but a swapped path or replaced inode is caught.
    try:
        after = real.stat()
    except OSError as exc:
        return {"ok": False, "code": "E_PATH_CHANGED", "message": str(exc)}
    if (after.st_dev, after.st_ino) != (fst.st_dev, fst.st_ino):
        return {"ok": False, "code": "E_PATH_CHANGED", "message": "file changed while being read"}
    return {"ok": True, "data": data, "resolved": real.relative_to(root).as_posix(),
            "byte_length": len(data)}


def normalize_text(data: bytes) -> tuple[str, bytes, int]:
    text = data.decode("utf-8")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text, text.encode("utf-8"), len(text.splitlines())


def verify_ranges(text: str, total_lines: int, ranges: list,
                  source_sha256: str | None = None) -> tuple[list[dict], list[str], str]:
    """Verify declared ranges; return (normalized ranges, errors, coverage).

    Only start_line/end_line are authored by AI. range_sha256, char_count and
    source_sha256 are derived from the real file and backfilled into the
    normalized ranges; if the declaration already includes them they must match.
    """
    errors: list[str] = []
    lines = text.splitlines()
    checked: list[dict] = []
    covered: list[tuple[int, int]] = []
    for i, r in enumerate(ranges):
        try:
            start = int(r["start_line"])
            end = int(r["end_line"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"range[{i}] missing/invalid start_line or end_line")
            continue
        if start < 1 or end < start or end > total_lines:
            errors.append(f"range[{i}] out of bounds {start}-{end}/{total_lines}")
            continue
        body = "\n".join(lines[start - 1:end])
        digest = _sha(body.encode("utf-8"))
        count = len(body)
        if r.get("range_sha256") is not None and digest != r.get("range_sha256"):
            errors.append(f"range[{i}] range_sha256 mismatch")
        if r.get("char_count") is not None and count != r.get("char_count"):
            errors.append(f"range[{i}] char_count {count} != {r.get('char_count')}")
        if (source_sha256 is not None and r.get("source_sha256") is not None
                and source_sha256 != r.get("source_sha256")):
            errors.append(f"range[{i}] source_sha256 mismatch")
        checked.append({"start_line": start, "end_line": end,
                        "range_sha256": digest,
                        "char_count": count,
                        "source_sha256": source_sha256 or r.get("source_sha256")})
        covered.append((start, end))
    if not covered:
        return checked, errors, "none"
    covered.sort()
    merged: list[list[int]] = []
    for start, end in covered:
        if merged and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    full = len(merged) == 1 and merged[0][0] == 1 and merged[0][1] == total_lines
    return checked, errors, "full" if full else "partial"


def _material_kinds(materials: list) -> list[str]:
    out = []
    for m in materials or []:
        kind = MATERIAL_KINDS.get(str(m))
        if kind and kind not in out:
            out.append(kind)
    return out


def required_kinds(route: str, task_type: str | None) -> list[str]:
    try:
        doc = json.loads(MATRIX.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    route_doc = (doc.get("routes") or {}).get(route) or {}
    if not task_type:
        return []
    spec = (route_doc.get("task_types") or {}).get(task_type) or {}
    if "required_materials" in spec:
        mats = spec.get("required_materials") or []
    elif "materials" in spec:
        mats = spec.get("materials") or []
    else:
        mats = []
        for cond in spec.get("conditional_materials") or []:
            mats.extend(cond.get("requires_materials") or [])
    return _material_kinds(mats)


def _source_evidence(source: dict, read: dict, ranges: list, coverage: str,
                     required: bool, reason: str) -> dict:
    kind = source.get("kind")
    content_class = source.get("content_class")
    if not read.get("ok"):
        return {
            "source_id": source.get("source_id"),
            "kind": kind,
            "path": source.get("path"),
            "required_by_contract": required,
            "requirement_reasons": [reason] if reason else ["DECLARED_SOURCE"],
            "scope_state": "IN_SCOPE",
            "requirement_state": "REQUIRED" if required else "OPTIONAL",
            "availability": "UNRESOLVED" if read.get("code") in ("E_PATH_UNREADABLE", "E_PATH_CHANGED", "E_PATH_REPARSE") else "MISSING",
            "content_class": content_class,
            "integrity_state": "MISSING" if read.get("code") == "E_PATH_MISSING" else "UNREADABLE",
            "declared_coverage": source.get("declared_coverage"),
            "verified_coverage": "not_checked",
            "source_sha256": None,
            "byte_length": None,
            "total_lines": None,
            "reason_codes": [read.get("code", "E_SOURCE_UNRESOLVED")],
            "evidence_ref": None,
        }
    return {
        "source_id": source.get("source_id"),
        "kind": kind,
        "path": source.get("path"),
        "required_by_contract": required,
        "requirement_reasons": [reason] if reason else ["DECLARED_SOURCE"],
        "scope_state": "IN_SCOPE",
        "requirement_state": "REQUIRED" if required else "OPTIONAL",
        "availability": "PRESENT",
        "content_class": content_class,
        "integrity_state": "INTACT",
        "declared_coverage": source.get("declared_coverage"),
        "verified_coverage": coverage,
        "source_sha256": read.get("source_sha256"),
        "byte_length": read.get("byte_length"),
        "total_lines": read.get("total_lines"),
        "reason_codes": [],
        "evidence_ref": None,
    }


def _legacy_context(root: Path, raw: dict, stage: str | None) -> dict:
    """Map the v1 flat context into the v2 declaration shape.

    The old `task_type: "dance"` is deliberately not guessed into a v5 task
    type.  It becomes UNRESOLVED and the contract is blocked; that is the fix
    for the original false NOT_APPLICABLE bug.
    """
    mats = raw.get("materials") or {}
    sources = []
    if isinstance(mats, dict):
        for key, items in mats.items():
            if not isinstance(items, list):
                continue
            kind = MATERIAL_KINDS.get(key, "other")
            for i, item in enumerate(items, 1):
                if not isinstance(item, dict):
                    continue
                rel = str(item.get("path") or "")
                if not rel:
                    continue
                sources.append({
                    "source_id": f"{key}_{i:02d}",
                    "kind": kind,
                    "path": rel.replace("\\", "/"),
                    "content_class": "binary" if kind in ("image", "video", "audio") else "text",
                    **({"declared_coverage": "unknown", "read_ranges": []}
                       if kind in ("lyrics", "script") else {}),
                    "role": item.get("role"),
                })
    task_type = raw.get("task_type")
    if task_type == "dance":
        task_type = "UNRESOLVED"
    return {
        "schema_version": "creative-context/v2",
        "task": {
            "route": raw.get("route") or "UNRESOLVED",
            "unit": {"dance": "whole_music_work", "drama": "episode",
                     "motion_transfer": "full_source_motion_sequence",
                     "galgame": "story_arc"}.get(raw.get("route"), "UNRESOLVED"),
            "task_type": task_type or "UNRESOLVED",
            "source_mode": raw.get("source_mode"),
        },
        "participation": raw.get("participation") or {
            "audio": {"participation": "UNRESOLVED"},
            "lyrics": {"participation": "UNRESOLVED"},
        },
        "user_requirements": raw.get("user_requirements") or [],
        "sources": sources,
        "computed": {},
    }


def _canonical_fingerprint(context: dict) -> str:
    task = context.get("task") or {}
    payload = {
        "route": task.get("route"),
        "unit": task.get("unit"),
        "task_type": task.get("task_type"),
        "source_mode": task.get("source_mode"),
        "participation": context.get("participation"),
        "sources": [
            {"source_id": s.get("source_id"),
             "sha256": (s.get("locked_snapshot") or {}).get("source_sha256")
                       or s.get("sha256")}
            for s in (context.get("computed", {}).get("source_integrity") or [])
        ],
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return _sha(raw.encode("utf-8"))


def resolve_context(root: str | Path, context_path: str | Path | None = None,
                    stage: str | None = None, write: bool = False,
                    lock: bool = True) -> dict:
    root = Path(root).resolve(strict=True)
    path = Path(context_path) if context_path else root / CONTEXT_REL
    if not path.is_absolute():
        path = root / path
    errors: list[dict] = []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"ok": False, "errors": [{"code": "E_CONTEXT_PARSE", "path": str(path),
                                          "message": str(exc)}],
                "context": None, "sources": [], "lock": None, "fingerprint": None}

    if raw.get("schema_version") != "creative-context/v2":
        context = _legacy_context(root, raw, stage)
        if context["task"]["task_type"] == "UNRESOLVED":
            errors.append({"code": "E_TASK_TYPE_UNRESOLVED", "path": str(path),
                           "message": "legacy task_type cannot be mapped to a v5 task_type"})
    else:
        context = raw

    context.setdefault("sources", [])
    context.setdefault("computed", {})
    if HAVE_JSONSCHEMA:
        try:
            schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
            inst = dict(context)
            inst.pop("computed", None)
            # Validate the declaration block only; computed is resolver-owned.
            decl = {
                "schema_version": inst.get("schema_version"),
                "task": inst.get("task"),
                "user_requirements": inst.get("user_requirements", []),
                "sources": inst.get("sources", []),
            }
            if "participation" in inst:
                decl["participation"] = inst["participation"]
            required = [x for x in (schema.get("required") or []) if x != "computed"]
            jsonschema.Draft202012Validator(
                {k: v for k, v in schema.items() if k != "required"}
                | {"required": required}
            ).validate(decl)
        except Exception as exc:
            errors.append({"code": "E_CONTEXT_SCHEMA", "path": str(path),
                           "message": str(exc)})
    else:
        errors.append({"code": "E_SCHEMA_UNAVAILABLE", "path": str(path),
                       "message": "jsonschema not installed; run python -m pip install -r config/requirements-gate.txt"})

    route = (context.get("task") or {}).get("route")
    task_type = (context.get("task") or {}).get("task_type")
    need_kinds = required_kinds(route, task_type)
    sources = context.get("sources") or []
    seen: dict[str, int] = {}
    for s in sources:
        sid = str(s.get("source_id") or "")
        seen[sid] = seen.get(sid, 0) + 1
    dup = [sid for sid, n in seen.items() if n > 1]
    if dup:
        errors.append({"code": "E_SOURCE_ID_DUPLICATE", "path": "sources",
                       "message": ", ".join(dup)})

    integrity = []
    evidence = []
    declared_kinds = {s.get("kind") for s in sources}
    for s in sources:
        sid = s.get("source_id")
        kind = s.get("kind")
        declared = s.get("declared_coverage")
        read = safe_read(root, str(s.get("path") or ""))
        checked_ranges: list = []
        coverage = "not_checked"
        if read.get("ok"):
            if s.get("content_class") == "text":
                try:
                    text, norm, total = normalize_text(read["data"])
                except UnicodeDecodeError as exc:
                    read = {"ok": False, "code": "E_TEXT_DECODE", "message": str(exc)}
                else:
                    read["source_sha256"] = _sha(norm)
                    read["byte_length"] = len(norm)
                    read["total_lines"] = total
                    checked_ranges, range_errors, coverage = verify_ranges(
                        text, total, s.get("read_ranges") or [],
                        read["source_sha256"])
                    if range_errors:
                        errors.extend({"code": "E_RANGE_INVALID", "path": s.get("path"),
                                       "message": e} for e in range_errors)
                        coverage = "invalid"
                    elif checked_ranges:
                        s["read_ranges"] = checked_ranges
                    if declared in ("full", "partial") and coverage != "full":
                        errors.append({"code": "E_COVERAGE_INCOMPLETE", "path": s.get("path"),
                                       "message": f"declared {declared}, verified {coverage}"})
            elif s.get("content_class") == "binary":
                read["source_sha256"] = _sha(read["data"])
                read["total_lines"] = None
            else:
                read = {"ok": False, "code": "E_CONTENT_UNKNOWN", "message": "content_class unknown"}
        else:
            errors.append({"code": read.get("code", "E_SOURCE_UNRESOLVED"),
                           "path": s.get("path"), "message": read.get("message", "")})

        required = kind in need_kinds
        ev = _source_evidence(s, read, checked_ranges, coverage, required, "ROUTE_MATERIAL")
        ev["scope_state"] = "IN_SCOPE"
        if read.get("ok") and ev["integrity_state"] == "INTACT" and s.get("content_class") == "text":
            ev["verified_coverage"] = coverage
        evidence.append(ev)

        locked = {
            "resolved_path": str(s.get("path") or ""),
            "hash_mode": "normalized_text_sha256" if s.get("content_class") == "text" else "raw_bytes_sha256",
            "byte_length": int(read.get("byte_length") or 0),
            "total_lines": read.get("total_lines") if s.get("content_class") == "text" else None,
            "source_sha256": read.get("source_sha256") or ZERO,
        }
        integrity.append({
            "source_id": sid,
            "locked_snapshot": locked,
            "verification": {
                "integrity_state": ev["integrity_state"],
                "checked_at": now() if ev["integrity_state"] != "NOT_CHECKED" else None,
                "observed": {
                    "resolved_path": read.get("resolved") if read.get("ok") else None,
                    "byte_length": read.get("byte_length") if read.get("ok") else None,
                    "total_lines": read.get("total_lines") if read.get("ok") else None,
                    "source_sha256": read.get("source_sha256") if read.get("ok") else None,
                },
            },
        })

    # Required material kinds with no declaration are explicit missing sources.
    for kind in need_kinds:
        if kind in declared_kinds:
            continue
        evidence.append({
            "source_id": f"req.{kind}",
            "kind": kind,
            "path": f"requirements/{kind}",
            "required_by_contract": True,
            "requirement_reasons": ["ROUTE_MATERIAL"],
            "scope_state": "IN_SCOPE",
            "requirement_state": "REQUIRED",
            "availability": "MISSING",
            "content_class": "unknown",
            "integrity_state": "MISSING",
            "declared_coverage": None,
            "verified_coverage": "not_checked",
            "source_sha256": None,
            "byte_length": None,
            "total_lines": None,
            "reason_codes": ["E_REQUIRED_MATERIAL_MISSING"],
            "evidence_ref": None,
        })
        errors.append({"code": "E_REQUIRED_MATERIAL_MISSING", "path": f"materials/{kind}",
                       "message": f"task_type {task_type!r} requires {kind!r}"})

    context["computed"]["resolver_version"] = "c1-rev1"
    context["computed"]["contract_resolution"] = {
        "state": "RESOLVED" if not errors else "UNRESOLVED",
        "required_sources": [
            {"source_id": e["source_id"], "required_by_contract": e["required_by_contract"],
             "reason_codes": e["requirement_reasons"] or ["ROUTE_MATERIAL"],
             "scope_state": e["scope_state"], "requirement_state": e["requirement_state"],
             "availability": e["availability"]}
            for e in evidence if e["required_by_contract"]
        ],
        "unresolved_reasons": [e["code"] for e in errors],
    }
    context["computed"]["source_integrity"] = integrity
    if not context["computed"].get("composition"):
        dance = route == "dance"
        context["computed"]["composition"] = {
            "composition_origin": "UNRESOLVED" if dance else "NOT_APPLICABLE",
            "trace_state": "UNRESOLVED" if dance else "NOT_APPLICABLE",
            "action_count": 0,
            "conflicts": [],
        }

    fingerprint = _canonical_fingerprint(context)
    prior = (raw.get("computed") or {}).get("lock") or {}
    if errors:
        lock_doc = {"state": "INCOMPLETE", "attempted_at": now(), "locked_at": None,
                    "input_fingerprint": None, "current_fingerprint": None}
    elif lock:
        if prior.get("state") in ("LOCKED", "STALE") and prior.get("input_fingerprint") not in (None, fingerprint):
            lock_doc = {"state": "STALE", "attempted_at": now(),
                        "locked_at": prior.get("locked_at") or now(),
                        "input_fingerprint": prior.get("input_fingerprint"),
                        "current_fingerprint": fingerprint}
        elif prior.get("state") == "STALE":
            lock_doc = {"state": "STALE", "attempted_at": now(),
                        "locked_at": prior.get("locked_at") or now(),
                        "input_fingerprint": prior.get("input_fingerprint"),
                        "current_fingerprint": fingerprint}
        else:
            lock_doc = {"state": "LOCKED", "attempted_at": now(),
                        "locked_at": now(), "input_fingerprint": fingerprint,
                        "current_fingerprint": fingerprint}
    else:
        lock_doc = {"state": "UNLOCKED", "attempted_at": None, "locked_at": None,
                    "input_fingerprint": None, "current_fingerprint": None}
    context["computed"]["lock"] = lock_doc

    if write:
        _atomic_write(path, context)

    return {
        "ok": not errors,
        "errors": errors,
        "context": context,
        "context_path": str(path),
        "sources": evidence,
        "source_integrity": integrity,
        "lock": lock_doc,
        "fingerprint": fingerprint,
        "required_kinds": need_kinds,
    }
