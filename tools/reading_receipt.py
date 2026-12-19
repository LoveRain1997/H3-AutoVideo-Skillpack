# -*- coding: utf-8 -*-
"""Stage source identity registration for the current Skillpack.

This is not evidence of reading comprehension, creative application or review.
Only the current progressive receipt is produced or accepted.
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
SCHEMA = "reading-receipt/v2"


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
STAGED_SCHEMA = SCHEMA


def locked_platform(root):
    """Use the shared declaration reader; narrow only for a confirmed current lock."""
    import engine_lock
    return engine_lock.inspect_sources(
        project=root / "project.json",
        build_config=root / "task/build-config.json",
        creative_context=root / "task/creative_context.json",
        require_locked=True)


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


def require_scope(root, required):
    """Validate the current declared delivery ceiling, not user authorization."""
    return query_scope(delivery_scope(Path(root).resolve()), required, require_declared=True)


def execution_scope(*, build_only=False, generate_only=False, dry_run=False, build_args=None):
    """Same scope for foreground and queued project execution plans."""
    if build_only and generate_only:
        raise ValueError("--build-only and --generate-only are mutually exclusive")
    if generate_only:
        # The official execution preflight belongs to the generate scope.
        return "generate"
    return "build" if build_only or dry_run or "--dry-run" in (build_args or []) else "generate"


def specialist_details(route, parent, policy=None):
    """The existing reading contract owns the specialist's applicable detail files."""
    if policy is None:
        policy = load_contract().get("progressive", {})
    return [row["path"] for row in policy.get("detail_sources", {}).get(parent, [])
            if not row.get("routes") or route in row["routes"]]


STANDALONE_SKILLS = ("intent-router", "story-developer", "asset-art-director",
                     "galgame-director", "creative-orchestrator", "music-director")


def standalone_routes(policy=None):
    """Standalone (non-video-project) routes declared by the reading contract."""
    if policy is None:
        policy = load_contract().get("progressive", {})
    rows = policy.get("standalone_routes") or {}
    return {route: spec["skill"] for route, spec in rows.items()
            if isinstance(spec, dict) and spec.get("skill") in STANDALONE_SKILLS}


def standalone_plan(skill, route=None):
    """Reference-only view; never creates an H3 project or stage receipt."""
    if skill not in STANDALONE_SKILLS:
        raise ValueError("unsupported standalone specialist")
    parent = f"skills/{skill}/SKILL.md"
    return {"route": route or skill, "stage": "reference",
            "current": [{"path": parent, "why": "核心入口"}],
            "on_demand": [{"path": path, "why": "适用专业原文", "detail_for": parent}
                          for path in specialist_details(skill, parent)],
            "deferred": [], "excluded": []}


def knowledge_browse(route=None, stage="design", policy=None):
    """Navigation, not a reading receipt or an artistic recommendation."""
    contract = load_contract()
    policy = policy if policy is not None else contract.get("progressive", {})
    standalone = standalone_routes(policy)
    if route is not None and route not in contract.get("routes", {}) and route not in standalone:
        raise ValueError("unknown video route: " + route)
    if stage not in STAGES:
        raise ValueError("unknown stage: " + stage)
    out = {"route": route, "stage": stage, "libraries": [], "motion": None,
           "shared_cases": [], "method": "navigation_only",
           "note": "先了解创作可能性，再按任务选择原文。分类仅导航，不是动作白名单；不强制全读、跨族配额或额外回执。"}
    if route in standalone:
        out["standalone_skill"] = standalone[route]
        out["note"] = ("独立业务路线导航：按需读取六篇知识与自检卡；原文用 "
                       f"reading page --skill {standalone[route]} --path PATH，"
                       "或用 knowledge search --library " + route + " \"术语\" 定位章节。"
                       "不建视频工程，不进入视频阶段回执。")
    if stage not in ("design", "prompts"):
        out["note"] = "此阶段以 reading plan 的执行合同为准；创作探索可查 design/prompts。"
        return out
    for name, lib in policy.get("knowledge_libraries", {}).items():
        if route and lib.get("routes") and route not in lib["routes"]:
            continue
        out["libraries"].append({"name": name, "purpose": lib.get("purpose", ""),
                                 "files": lib["files"]})
    # Library isolation is default loading order, not capability isolation: a
    # route keeps its own default navigation, while other route libraries stay
    # listed as on-demand cross-route retrieval (e.g. a drama director who
    # decides on an original song can find music knowledge without switching
    # the project route).
    cross = [{"name": name, "purpose": lib.get("purpose", ""),
              "files": lib["files"], "routes": lib.get("routes") or []}
             for name, lib in policy.get("knowledge_libraries", {}).items()
             if route and lib.get("routes") and route not in lib["routes"]]
    if cross:
        out["cross_route_libraries"] = cross
        out["cross_route_note"] = ("不属于当前路线的默认导航；需要其它领域创作时可按需检索"
                                   "（knowledge search --library NAME \"术语\"）或交给对应专业导演，"
                                   "不改变当前工程主业务路线，也不要求默认加载。")
    if route in (None, "dance", "motion_transfer"):
        out["motion"] = {"path": "references/source-library/dance-motion-chain-h3-Rev1.14.md",
                         "purpose": "跨族身体机制、完整动作链和摄影范本；按音乐和身体任务组合、变奏",
                         "navigation": "reading page --outline；knowledge search --motion ID/动作机制"}
    out["shared_cases"] = [source for source in policy.get("knowledge_sources_shared", [])
                           if not route or not source.get("routes") or route in source["routes"]]
    # Creative discovery is optional navigation, never a receipt or judgement.
    if route in (None, "dance", "drama"):
        out["creative_exploration"] = {
            "method": "references/film-directing-knowledge/DIRECTING.md",
            "locator": "## 5A. 艺术构思：从效果倒推、试演、再取舍（dance / drama）",
            "questions": (
                ["音乐或身体动力变化如何被看见？", "如何用支撑、路径、母题变奏及摄影关系表现人物特点？"]
                if route == "dance" else
                ["哪个行为或声音让观众改变对人物的理解？", "看说话者还是倾听者，提前知道还是延迟揭示？"]
                if route == "drama" else
                ["观众应感知何种变化？", "哪种身体、表演、摄影或声音机制能实现它？"]
            ),
            "note": "按实际艺术难题探索与阅读；无需打卡、固定候选或新增门禁。"
        }
    out["next"] = "按当前导演问题阅读完整适用原文（reading page --outline 或直接打开）；先探索可能性，明确机制后可用 knowledge search --library all。"
    return out


def reading_plan(root, route, stage, scope=None):
    files = required_files(route)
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
    focus = {}
    for parent in policy.get("detail_sources", {}):
        parent_stages = [key for key, paths in stages.items() if parent in paths]
        if not parent_stages:
            continue
        for rel in specialist_details(route, parent, policy):
            if rel in detail_parents or any(rel in paths for paths in stages.values()):
                raise ValueError(f"duplicate detail source: {rel}")
            detail_parents[rel] = parent
            for row in policy["detail_sources"][parent]:
                if row["path"] == rel and stage in row.get("focus_stages", []) and (
                        not row.get("focus_routes") or route in row["focus_routes"]):
                    focus[rel] = row.get("focus_why", "Read the applicable specialist rules before acting.")
            for key in parent_stages:
                stages[key].add(rel)
    knowledge_paths = set()
    for library in policy.get("knowledge_libraries", {}).values():
        if library.get("routes") and route not in library["routes"]:
            continue
        knowledge_paths.update(library["files"])
    navigation = knowledge_browse(route, stage, policy)
    # The artistic method is an applicable focus source, not a gate or full-library load.
    # Surface it in the first-screen reading plan before an open creative task is designed.
    creative = navigation.get("creative_exploration", {})
    if stage == "design" and route in ("dance", "drama") and creative.get("method") in knowledge_paths:
        focus[creative["method"]] = "读取 §5A：从目标观看效果探索、比较和试演；按具体创作问题应用，不设候选配额。"
    knowledge_paths.update(source["path"] for source in policy.get("knowledge_sources_shared", [])
                           if not source.get("routes") or route in source["routes"])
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
    plan["focus_sources"] = [{"path": row["path"], "why": focus[row["path"]]}
                             for row in plan["on_demand"] if row["path"] in focus]
    if stage in ("design", "prompts") and not (scope == "design_only" and stage == "prompts"):
        plan["knowledge_navigation"] = navigation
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


def motion_library_index():
    """Exact source ranges shared by retrieval and review; never select choreography."""
    source = "references/source-library/dance-motion-chain-h3-Rev1.14.md"
    catalog = json.loads((REPO / "dance-quality-system/catalogs/provenance.json").read_text(encoding="utf-8"))
    entries = {**catalog["motion-catalog.md"], **catalog["motion-catalog.k.md"]}
    data, _ = _normalized(REPO / source)
    lines = data.splitlines(keepends=True)
    ranges = {}
    for row in _outline(lines):
        span, heading = row.decode().split(" ", 1)
        match = re.match(r"### (\S+)\s", heading)
        if match and match[1] in entries:
            key = match[1]
            if key in ranges:
                raise ValueError(f"duplicate motion anchor: {key}")
            ranges[key] = tuple(map(int, span.split("-")))
    if ranges.keys() != entries.keys():
        raise ValueError("motion catalog and source headings disagree")
    return source, data, lines, entries, ranges


def adopted_motion_sources(composition, *, include_text=False):
    """Project explicit chain references from the authored composition only.

    Candidate IDs and original choreography are not adopted library entries.
    No aesthetic judgement, required adoption count, or proof of comprehension.
    """
    used = {}
    for segment in composition.get("segments", []):
        for motion in segment.get("motions", []):
            cid = motion.get("chain")
            if isinstance(cid, str) and cid:
                used.setdefault(cid, []).append({"segment_id": segment.get("id"),
                                                 "motion_id": motion.get("id")})
    for cid in (composition.get("floor_layer") or {}).get("chains", []):
        if isinstance(cid, str) and cid:
            used.setdefault(cid, []).append({"scope": "floor_layer"})
    if not used:
        return []
    source, _, lines, entries, ranges = motion_library_index()
    result = []
    for cid, locations in sorted(used.items()):
        row = {"chain_id": cid, "path": source, "used_at": locations}
        if cid not in ranges:
            result.append({**row, "state": "UNRESOLVED"})
            continue
        start, end = ranges[cid]
        raw = b"".join(lines[start-1:end])
        row.update(state="AVAILABLE", name=entries[cid]["name"], start_line=start,
                   end_line=end, entry_sha256=_sha(raw))
        if include_text:
            row["text"] = raw.decode("utf-8")
        result.append(row)
    return result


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


STAGE_CONTEXT_BYTES = 32768
STAGE_CONTEXT_PAGE_BYTES = 8192


def stage_context(plan, max_bytes=STAGE_CONTEXT_BYTES):
    """Bounded verbatim current-stage context, not a receipt or reading proof.

    Prioritize compact specialist execution cards; reserve a share for every
    other current source. Long files retain exact cursor-based continuation.
    On-demand knowledge is never silently expanded into the packet.
    """
    if not 1 <= max_bytes <= STAGE_CONTEXT_BYTES:
        raise ValueError("stage context byte budget outside supported range")
    items = sorted(plan["current"], key=lambda item: (
        not item["path"].endswith("/SKILL.md"),))
    if len(items) * 4 > max_bytes:
        raise ValueError("stage context budget cannot expose every current source")
    pages = []
    used = 0
    reserve = min(1024, max_bytes // len(items)) if items else 0
    for index, item in enumerate(items):
        left = len(items) - index
        available = max_bytes - used
        # Give execution cards room to finish while preserving a useful
        # minimum for every remaining source. Other sources share the rest.
        share = (available - (left - 1) * reserve
                 if item["path"].endswith("/SKILL.md") else available // left)
        share = min(STAGE_CONTEXT_PAGE_BYTES, share)
        page = reading_page(plan, item["path"], max_bytes=share, max_lines=1000)
        pages.append({**page, "why": item["why"]})
        used += page["bytes"]
    incomplete = [page["path"] for page in pages if not page["range_complete"]]
    return {"route": plan["route"], "stage": plan["stage"],
            "status": "PARTIAL" if incomplete else "COMPLETE",
            "source_byte_budget": max_bytes, "source_bytes": used,
            "source_pages": pages, "incomplete_sources": incomplete,
            "note": "原文来自当前来源合同；PARTIAL 表示须按同路径及 next_cursor 续读。"
                    "COMPLETE 仅指当前核心正文输出完整，不代表已理解或应用；"
                    "专业详情和案例继续按任务读取。原文包本身不代表阅读回执、审核或执行授权。"
            }


def stage_record(root, route, stage, readings=None, *, _fingerprints=None):
    plan = reading_plan(root, route, stage)
    if plan["scope_reasons"] or plan["delivery_scope"] not in SCOPE_ORDER:
        raise ValueError("Declare a consistent project delivery_scope before registering sources: " + "; ".join(plan["scope_reasons"]))
    last = {"design_only": "design", "prompts": "prompts", "build": "build", "generate": "preflight"}[plan["delivery_scope"]]
    if STAGES.index(stage) > STAGES.index(last):
        raise ValueError("stage outside project delivery scope")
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


def open_stage(root, route, task_type, stage, *, readings=None, reset=False):
    path = root / RECEIPT_REL
    if reset and stage != "intake":
        raise ValueError("--reset is only valid at intake")
    previous = {} if reset or not path.exists() else json.loads(path.read_text(encoding="utf8"))
    identity = {"schema_version": SCHEMA, "route": route, "task_type": task_type,
                "contract_sha256": contract_sha256()}
    if not isinstance(previous, dict) or (previous and any(previous.get(k) != v for k, v in identity.items())):
        raise ValueError("source receipt identity changed; use reading open --stage intake --reset")
    stages = previous.get("stages", {})
    if not isinstance(stages, dict):
        raise ValueError("invalid receipt stages; reset at intake")
    record = stage_record(root, route, stage, readings)
    if not record["files"]:
        raise ValueError("stage outside project delivery scope")
    # Preserve unrelated stages; every later check recomputes the cumulative source identities.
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


def verify_receipt(root: str | Path, route: str,
                   task_type: str | None = None, *, stage=None) -> list[dict]:
    """Return current stage-source issues, never infer a legacy/full reading mode."""
    root = Path(root).resolve()
    path = root / RECEIPT_REL
    command = f'python scripts/h3av.py reading open --project "{root}" --stage intake'
    def issue(code, reason, action=None):
        return [{"code": code, "path": RECEIPT_REL.as_posix(), "reason": reason,
                 "action": action or command + " --reset"}]
    if not path.is_file():
        return issue("E_READING_RECEIPT_MISSING", "缺少阶段来源登记；登记不证明理解", command)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            raise ValueError("expected object")
    except (OSError, ValueError) as exc:
        return issue("E_READING_RECEIPT_PARSE", str(exc))
    checks = (("schema_version", SCHEMA, "SCHEMA"), ("route", route, "ROUTE"),
              ("task_type", task_type or detect_task_type(root, route), "TASK_TYPE"),
              ("contract_sha256", contract_sha256(), "STALE"))
    for key, expected, code in checks:
        if doc.get(key) != expected:
            return issue("E_READING_RECEIPT_" + code, f"{key} differs from current source contract")
    try:
        return verify_stages(root, route, doc, stage)
    except (ValueError, OSError, AttributeError, TypeError) as exc:
        return issue("E_READING_STAGE_INVALID", str(exc),
                     "Resolve the current delivery_scope and source files, then run task next again.")
