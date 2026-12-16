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
import re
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


STAGES = ("intake", "design", "prompts", "capability", "build", "preflight")
STAGED_SCHEMA = "reading-receipt/v2"


def locked_platform(root):
    """Only a confirmed project lock and consistent supporting facts can narrow reading."""
    import engine_lock
    paths = [root / name for name in ("project.json", "task/build-config.json",
                                      "task/creative_context.json")]
    reasons = engine_lock.validate_sources(project=paths[0], build_config=paths[1],
                                           creative_context=paths[2], require_locked=True)
    engine = None
    for path in paths:
        if not path.is_file():
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
            if path == paths[2]:
                doc = doc.get("execution", {})
            if path == paths[0]:
                engine = doc.get("engine")
            elif "engine" in doc and str(doc["engine"]).strip().lower() != engine:
                reasons.append(f"{path.name}: conflicting engine")
            if "engine_locked" in doc and doc["engine_locked"] is not True:
                reasons.append(f"{path.name}: engine explicitly unlocked")
            lock = doc.get("engine_lock")
            if lock is not None:
                if (lock.get("locked") is not True or lock.get("engine", engine) != engine
                        or lock.get("schema") not in (engine_lock.SCHEMA_V1, engine_lock.SCHEMA_V2)
                        or not engine_lock.can_run(lock)[0]):
                    reasons.append(f"{path.name}: unconfirmed or conflicting lock")
        except (ValueError, OSError, AttributeError):
            reasons.append(f"{path.name}: unreadable engine declaration")
    return {"engine": engine if not reasons and engine in engine_lock.ENGINES else "unknown",
            "reasons": reasons}


SCOPE_ORDER = ("design_only", "prompts", "build", "generate")


def delivery_scope(root):
    """Read project declarations; ambiguity cannot authorize a wider query."""
    declarations, reasons = {}, []
    for rel in ("project.manifest.json", "task/creative_context.json"):
        path = root / rel
        if not path.is_file():
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(doc, dict):
                raise ValueError("expected object")
            task = doc.get("task")
            for key, obj in (("delivery_scope", doc), ("task.delivery_scope", task)):
                if not isinstance(obj, dict) or "delivery_scope" not in obj:
                    continue
                value = obj["delivery_scope"]
                if value not in SCOPE_ORDER:
                    reasons.append(f"{rel}:{key}: invalid delivery_scope")
                else:
                    declarations[f"{rel}:{key}"] = value
        except (OSError, ValueError):
            reasons.append(f"{rel}: unreadable scope declaration")
    values = set(declarations.values())
    if len(values) > 1:
        reasons.append("conflicting delivery_scope declarations")
    if reasons or len(values) != 1:
        return {"scope": "unknown", "declarations": declarations, "reasons": reasons}
    return {"scope": next(iter(values)), "declarations": declarations, "reasons": []}


def query_scope(info, requested=None, *, require_declared=False):
    """A temporary query may narrow, never extend, a declared project scope."""
    declared = info["scope"]
    if info["reasons"]:
        raise ValueError("Resolve project delivery_scope declarations: " + "; ".join(info["reasons"]))
    if requested is not None and requested not in SCOPE_ORDER:
        raise ValueError("invalid requested delivery_scope")
    if declared == "unknown":
        if require_declared:
            raise ValueError("Declare project delivery_scope before task next")
        return requested or declared
    if requested is not None and SCOPE_ORDER.index(requested) > SCOPE_ORDER.index(declared):
        raise ValueError(f"Requested scope {requested} exceeds declared scope {declared}; update the project declaration after user agreement")
    return requested or declared


def specialist_details(route, parent, policy=None):
    """The existing reading contract owns the specialist's applicable detail files."""
    if policy is None:
        policy = load_contract().get("progressive", {})
    return [row["path"] for row in policy.get("detail_sources", {}).get(parent, [])
            if not row.get("routes") or route in row["routes"]]


STANDALONE_SKILLS = ("intent-router", "story-developer", "asset-art-director",
                     "galgame-director", "creative-orchestrator")


def standalone_plan(skill):
    """Reference-only view; never creates an H3 project or stage receipt."""
    if skill not in STANDALONE_SKILLS:
        raise ValueError("unsupported standalone specialist")
    parent = f"skills/{skill}/SKILL.md"
    return {"route": skill, "stage": "reference",
            "current": [{"path": parent, "why": "核心入口"}],
            "on_demand": [{"path": path, "why": "适用专业原文", "detail_for": parent}
                          for path in specialist_details(skill, parent)],
            "deferred": [], "excluded": []}


def reading_plan(root, route, stage, scope=None):
    files = [item for item in required_files(route) if not item.get("legacy_only")]
    if not files or stage not in STAGES:
        raise ValueError("unsupported reading route or stage")
    platform = locked_platform(root)
    scope_info = delivery_scope(root)
    # Diagnostic plans remain available for damaged projects. They cannot
    # narrow ambiguous inputs or authorize stage registration.
    scope = ("unknown" if scope is None and scope_info["reasons"]
             else query_scope(scope_info, scope))
    policy = load_contract().get("progressive", {})
    platforms = policy.get("platforms", {})
    stages = {key: set(policy.get("stages", {}).get(key, [])) for key in STAGES}
    assigned = set().union(*stages.values(), platforms.values())
    stages["design"] = {item["path"] for item in files if item["path"] not in assigned}
    stages["design"].update(("core/quality/whole-work-first.md", "skills/reference-mapper/SKILL.md",
                             "USER_INPUT_GUIDE.md", "LORA_DECISION.md",
                             "references/generation-continuity-policy.md"))
    stages["preflight"].update(platforms.values())
    stages["build"].update(platforms.values())
    stages["capability"].update(platforms.values())
    detail_parents = {}
    for parent in policy.get("detail_sources", {}):
        parent_stages = [key for key, paths in stages.items() if parent in paths]
        if not parent_stages:
            continue
        for rel in specialist_details(route, parent, policy):
            if rel in detail_parents or any(rel in paths for paths in stages.values()):
                raise ValueError(f"duplicate detail source: {rel}")
            detail_parents[rel] = parent
            for key in parent_stages:
                stages[key].add(rel)
    knowledge_paths = set()
    for library in policy.get("knowledge_libraries", {}).values():
        if library.get("routes") and route not in library["routes"]:
            continue
        knowledge_paths.update(library["files"])
    for key in ("design", "prompts"):
        stages[key].update(knowledge_paths)
    by_path = {item["path"]: item["why"] for item in files}
    for rel in sorted(set().union(*stages.values())):
        if rel not in by_path:
            by_path[rel] = "阶段参考"
    plan = {"route": route, "stage": stage, "delivery_scope": scope, "platform": platform,
            "declared_scope": scope_info["scope"], "scope_reasons": scope_info["reasons"],
            "current": [], "deferred": [], "on_demand": [], "excluded": []}
    for rel, why in by_path.items():
        applicable = [key for key in STAGES if rel in stages[key]]
        record = {"path": rel, "why": why, "stages": applicable}
        if rel in detail_parents:
            record["detail_for"] = detail_parents[rel]
            record["why"] = "专业原文：按实际任务读取适用条款"
        if rel in platforms.values() and platform["engine"] != "unknown" and rel != platforms[platform["engine"]]:
            bucket = "excluded"
        elif scope == "design_only" and stage == "prompts":
            bucket = "deferred"
        elif scope in ("design_only", "prompts") and set(applicable) <= {"capability", "build", "preflight"}:
            bucket = "deferred"
        elif rel in detail_parents:
            bucket = "on_demand" if stage in applicable else "deferred"
        elif stage in applicable and stage in policy.get("lookup_only", {}).get(rel, []):
            bucket = "on_demand"
            record["bind_source"] = True
            record["why"] = "权威合同或字段参考：按实际问题查原文；保留来源版本"
        elif rel in knowledge_paths:
            bucket = "on_demand" if stage in applicable else "deferred"
            record["why"] = "专业知识：按导演问题检索，不默认全文注入"
        elif rel in policy.get("on_demand", []):
            bucket = "on_demand"
        else:
            bucket = "current" if stage in applicable else "deferred"
        plan[bucket].append(record)
    return plan


def _outline(lines):
    """Map ATX headings to inclusive source ranges, skipping fenced examples."""
    headings, stack = [], []
    fence = None
    for number, raw in enumerate(lines, 1):
        line = raw.decode("utf8").strip()
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]):
                fence = None
            continue
        marker = re.match(r"`{3,}|~{3,}", line)
        if marker:
            fence = marker.group()
            continue
        match = re.match(r"(#{1,6})\s+(.+)", line)
        if match:
            level = len(match[1])
            while stack and stack[-1][0] >= level:
                stack.pop()[1][1] = number - 1
            entry = [number, len(lines), line]
            stack.append((level, entry))
            headings.append(entry)
    if lines and (not headings or headings[0][0] > 1):
        headings.insert(0, [1, headings[0][0]-1 if headings else len(lines), "正文开头"])
    return [f"{start}-{end} {title}\n".encode() for start, end, title in headings]


def reading_page(plan, path, start=1, end=None, max_bytes=8192, max_lines=100, cursor=None, *, outline=False):
    """Read a bounded UTF-8 slice. Cursors bind the normalized file, range and route."""
    allowed = {item["path"] for key in ("current", "on_demand") for item in plan[key]}
    if path not in allowed:
        raise ValueError("path is outside this stage or route")
    source = (REPO / path).resolve()
    source.relative_to(REPO.resolve())
    data, _ = _normalized(source)
    lines = data.splitlines(keepends=True)
    if not 1 <= max_bytes <= 65536 or not 1 <= max_lines <= 1000:
        raise ValueError("max-bytes must be 1..65536 and max-lines 1..1000")
    identity = _sha(data)
    binding = _sha(json.dumps([plan["route"], plan["stage"], path, identity]).encode())
    if outline:
        lines = _outline(lines)
        binding = _sha(("outline:" + binding).encode())
    offset = 0
    if cursor:
        token, line, stop, pos = cursor.split(":")
        if token != binding or start != 1 or end is not None:
            raise ValueError("stale cursor or conflicting range")
        start, end, offset = int(line), int(stop), int(pos)
    end = len(lines) if end is None else end
    if not 1 <= start <= end <= len(lines) or not 0 <= offset < len(lines[start-1]):
        raise ValueError("invalid reading range")
    lines[start-1][:offset].decode("utf8")
    page = bytearray()
    line = start
    while line <= min(end, start + max_lines - 1) and len(page) < max_bytes:
        remaining = lines[line-1][offset:]
        chunk = remaining[:max_bytes-len(page)].decode("utf8", errors="ignore").encode("utf8")
        page.extend(chunk)
        if len(chunk) < len(remaining):
            offset += len(chunk)
            break
        offset = 0
        line += 1
    if not page:
        raise ValueError("byte budget cannot fit the next UTF-8 character")
    next_cursor = f"{binding}:{line}:{end}:{offset}" if line <= end else None
    return {"path": path, "sha256": identity, "view": "outline" if outline else "source",
            "total_lines": len(lines), "start_line": start,
            "end_line": line if offset else line-1, "range_end": end, "bytes": len(page),
            "text": page.decode("utf8"), "next_cursor": next_cursor, "range_complete": not next_cursor,
            "remaining_lines": max(0, end-line+1)}


def stage_record(root, route, stage, readings=None, *, _fingerprints=None):
    plan = reading_plan(root, route, stage)
    if plan["scope_reasons"]:
        raise ValueError("Resolve project delivery_scope declarations: " + "; ".join(plan["scope_reasons"]))
    entries, details = [], []
    for item in plan["current"] + [row for row in plan["on_demand"] if row.get("detail_for") or row.get("bind_source")]:
        path = (REPO / item["path"]).resolve()
        path.relative_to(REPO.resolve())
        # Reuse only within one cumulative verification; never cache across commands.
        # Content-producing calls read the actual text and do not use fingerprints.
        if readings is None and _fingerprints is not None and path in _fingerprints:
            digest, lines = _fingerprints[path]
        else:
            data, lines = _normalized(path)
            digest = _sha(data)
            if readings is None and _fingerprints is not None:
                _fingerprints[path] = (digest, lines)
        entry = {"path": item["path"], "sha256": digest, "total_lines": lines}
        if item.get("detail_for") or item.get("bind_source"):
            details.append(entry)
        else:
            entries.append(entry)
            if readings is not None:
                readings.append({**entry, "why": item["why"], "text": data.decode("utf8")})
    record = {"files": entries}
    if details:
        record["detail_sources"] = details
    if stage in ("build", "preflight", "capability"):
        record["engine"] = plan["platform"]["engine"]
    return record


def open_stage(root, route, task_type, stage, *, readings=None, migrate=False):
    path = root / RECEIPT_REL
    previous = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    identity = {"schema_version": STAGED_SCHEMA, "route": route, "task_type": task_type,
                "contract_sha256": contract_sha256()}
    if previous and any(previous.get(k) != v for k, v in identity.items()):
        if not migrate:
            raise ValueError("receipt version, route or contract changed; use --migrate to rebuild from scratch")
        previous = {}
    record = stage_record(root, route, stage, readings)
    if not record["files"]:
        raise ValueError("stage outside project delivery scope")
    stages = previous.get("stages", {})
    stages[stage] = record
    _atomic_write(path, {**identity, "generated_at": now(), "stages": stages})
    return record


def verify_stages(root, route, doc, stage):
    if stage is None:
        scope = reading_plan(root, route, "intake")["delivery_scope"]
        stage = {"design_only": "design", "prompts": "prompts", "build": "build"}.get(scope, "preflight")
    errors = []
    records = doc.get("stages")
    fingerprints = {}
    for key in STAGES[:STAGES.index(stage)+1]:
        current = stage_record(root, route, key, _fingerprints=fingerprints)
        stored = records.get(key) if isinstance(records, dict) else None
        if stored != current or not current["files"]:
            errors.append({"code": "E_READING_STAGE_STALE" if stored else "E_READING_STAGE_MISSING",
                           "path": RECEIPT_REL.as_posix(), "reason": f"{key}: missing, stale or outside scope",
                           "action": f'python scripts/h3av.py reading open --project "{root}" --stage {key}'})
    return errors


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
                   task_type: str | None = None, *, stage=None) -> list[dict]:
    """Return errors as {code,path,reason,action}; empty means valid."""
    root = Path(root).resolve()
    path = root / RECEIPT_REL
    if not path.is_file():
        return [{
            "code": "E_READING_RECEIPT_MISSING",
            "path": RECEIPT_REL.as_posix(),
            "reason": "缺少阶段来源登记；登记证明来源身份，不证明理解",
            "action": f'python scripts/h3av.py reading open --project "{root}" --route {route} --stage intake' if stage is not None else f'python scripts/h3av.py reading plan --project "{root}" --route {route} --stage intake',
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
    if not isinstance(doc, dict):
        return [{"code": "E_READING_RECEIPT_PARSE", "path": RECEIPT_REL.as_posix(),
                 "reason": "expected object", "action": "REBUILD_READING_RECEIPT"}]
    if doc.get("schema_version") not in (SCHEMA, STAGED_SCHEMA):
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
            "reason": "阅读合同已变化，旧回执不再绑定当前来源版本",
            "action": (f'python scripts/h3av.py reading open --project "{root}" --route {route} --stage intake --migrate; then register subsequent required stages'
                       if doc.get("schema_version") == STAGED_SCHEMA else
                       f'python scripts/h3av.py reading open --project "{root}" --route {route} (legacy v1; use explicit --stage intake --migrate to move to v2)'),
        })
    if doc.get("schema_version") == STAGED_SCHEMA:
        if errors:
            return errors
        try:
            return verify_stages(root, route, doc, stage)
        except (ValueError, OSError, AttributeError) as exc:
            return [{"code": "E_READING_STAGE_INVALID", "path": RECEIPT_REL.as_posix(),
                     "reason": str(exc), "action": "REBUILD_READING_RECEIPT"}]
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
