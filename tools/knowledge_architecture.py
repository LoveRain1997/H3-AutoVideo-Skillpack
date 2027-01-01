# -*- coding: utf-8 -*-
"""Knowledge layering, on-demand selection and style isolation (HR-00).

The single source of truth is ``core/quality/route-reading-contract.json``:
``progressive.knowledge_architecture`` defines layers/states/precedence and
``progressive.knowledge_entries`` is the index-level registry.  This module
only checks factual constraints:

* index entries and files exist;
* selected knowledge is compatible with the route and its dependencies resolve;
* explicitly excluded / default-isolated style knowledge is not loaded;
* style knowledge is never registered as globally required;
* structured shot references never inject unauthorized style knowledge.

It never judges whether a picture is "actually Cthulhu" or whether the art is
good, and it cannot prove that an external AI never opened other files.
"""
from __future__ import annotations

import fnmatch
import json
import re
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CONTRACT_REL = "core/quality/route-reading-contract.json"
INDEX_REL = "references/KNOWLEDGE_INDEX.md"
POLICY_REL = "task/creative_context.json"
VALID_ROUTES = ("dance", "drama", "motion_transfer", "galgame", "music")
SHOT_SOURCES = {
    "dance": ("task/storyboard.json", "segments", "shots"),
    "drama": ("task/drama/drama-plan.json", "scenes", "shots"),
    "motion_transfer": ("master/transfer-plan.json", "segments", None),
    "galgame": ("task/galgame/story-master.json", "scenes", None),
    "music": (None, None, None),
}


def _contract(contract=None) -> dict:
    if contract is not None:
        return contract
    return json.loads((REPO / CONTRACT_REL).read_text(encoding="utf-8"))


def progressive(contract=None) -> dict:
    return _contract(contract).get("progressive", {})


def architecture(contract=None) -> dict:
    return progressive(contract).get("knowledge_architecture", {})


def entries(contract=None) -> dict:
    return progressive(contract).get("knowledge_entries", {})


def entry_paths(entry: dict) -> list[str]:
    """Ordered unique file paths of an entry."""
    out = []
    for row in entry.get("paths") or []:
        if not isinstance(row, dict):
            continue
        p = row.get("path")
        if p and p not in out:
            out.append(p)
    return out


def entry_files(entry: dict) -> list[dict]:
    return [dict(row) for row in (entry.get("paths") or []) if isinstance(row, dict) and row.get("path")]


def entry_view(eid: str, entry: dict, state: str) -> dict:
    """Index-level view only: capability, conditions and file entry, never body text."""
    return {
        "id": eid,
        "layer": entry.get("layer"),
        "title": entry.get("title", ""),
        "capability": entry.get("capability", ""),
        "load_when": list(entry.get("load_when") or []),
        "exclude_when": list(entry.get("exclude_when") or []),
        "requires": list(entry.get("requires") or []),
        "routes": list(entry.get("routes") or []),
        "style": bool(entry.get("style")),
        "case": bool(entry.get("case")),
        "branch": bool(entry.get("branch")),
        "status": entry.get("status", "packaged"),
        "state": state,
        "files": entry_files(entry),
        "authority": "case_evidence" if entry.get("case") else (
            "scoped_style" if entry.get("style") else "technique"),
        "evidence": entry.get("evidence", "documented_only"),
        "counterexample": entry.get("counterexample") or entry.get("exclude_when", []),
    }


def entries_for_path(path: str, contract=None) -> list[str]:
    return [eid for eid, entry in entries(contract).items() if path in entry_paths(entry)]


def _issue(code: str, path: str, reason: str, action: str = "") -> dict:
    return {
        "code": code,
        "path": path,
        "reason": reason,
        "action": action or "按 knowledge_policy / 镜头 knowledge_refs 修正后重跑 knowledge check。",
        "repair_class": "requires_author",
        "validator": "knowledge_architecture",
    }


def _string_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return [v.strip() for v in value if isinstance(v, str) and v.strip()]


def load_policy(root, contract=None) -> dict:
    """Read optional project knowledge policy from task/creative_context.json."""
    out = {"present": False, "select": [], "exclude": [], "exclude_layers": [],
           "note": "", "source": None, "issues": []}
    if root is None:
        return out
    path = Path(root) / POLICY_REL
    if not path.is_file():
        return out
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        out["present"] = True
        out["source"] = POLICY_REL
        out["issues"].append(_issue(
            "E_KNOWLEDGE_POLICY_UNREADABLE", POLICY_REL,
            f"knowledge_policy 无法读取：{exc}",
            "修复 task/creative_context.json 的 JSON 后重跑。"))
        return out
    if not isinstance(doc, dict):
        out["present"] = True
        out["source"] = POLICY_REL
        out["issues"].append(_issue(
            "E_KNOWLEDGE_POLICY_INVALID", POLICY_REL,
            "creative_context 顶层不是对象",
            "修复 task/creative_context.json 顶层对象后重跑。"))
        return out
    # Intake owns explicit user constraints. Keep them separate from the
    # director's optional selections and never infer either from prose.
    requirements = doc.get("user_requirements")
    if isinstance(requirements, list):
        out["requirements"] = [r for r in requirements if isinstance(r, dict)]
    policy = doc.get("knowledge_policy")
    if policy is None:
        return out
    out["present"] = True
    out["source"] = POLICY_REL
    if not isinstance(policy, dict):
        out["issues"].append(_issue(
            "E_KNOWLEDGE_POLICY_INVALID", POLICY_REL,
            "knowledge_policy 必须是对象：{select, exclude, exclude_layers, note}",
            "按 knowledge-architecture/v1 修正 knowledge_policy。"))
        return out
    for key in ("select", "exclude", "exclude_layers"):
        raw = policy.get(key, [])
        if raw is None:
            raw = []
        if not isinstance(raw, list) or any(not isinstance(x, str) or not x.strip() for x in raw):
            out["issues"].append(_issue(
                "E_KNOWLEDGE_POLICY_INVALID", POLICY_REL,
                f"knowledge_policy.{key} 必须是字符串数组",
                f"把 knowledge_policy.{key} 改为知识 ID 数组（如 [\"L2.high_speed_camera\"]）。"))
            raw = []
        out[key] = [x.strip() for x in raw]
    note = policy.get("note", "")
    out["note"] = note if isinstance(note, str) else ""
    for layer in out["exclude_layers"]:
        if layer not in ("L1", "L2", "L3"):
            out["issues"].append(_issue(
                "E_KNOWLEDGE_POLICY_INVALID", POLICY_REL,
                f"knowledge_policy.exclude_layers 含未知层：{layer}",
                "exclude_layers 只接受 L1 / L2 / L3。"))
    return out


def _expand_patterns(patterns: list[str], ents: dict, field: str) -> tuple[list[str], list[dict]]:
    matched, issues = [], []
    for raw in patterns:
        if "*" in raw or "?" in raw or "[" in raw:
            hits = sorted(eid for eid in ents if fnmatch.fnmatchcase(eid, raw))
            if not hits:
                issues.append(_issue(
                    "E_KNOWLEDGE_POLICY_UNKNOWN_PATTERN", POLICY_REL,
                    f"knowledge_policy.{field} 的模式未匹配任何知识条目：{raw}",
                    f"检查 {field} 的模式拼写或删除无效项。"))
            matched.extend(hits)
        elif raw not in ents:
            issues.append(_issue(
                "E_KNOWLEDGE_ID_UNKNOWN", POLICY_REL,
                f"knowledge_policy.{field} 引用了不存在的知识 ID：{raw}",
                f"改用 references/KNOWLEDGE_INDEX.md 中的有效 ID，或删除 {raw}。"))
        else:
            matched.append(raw)
    return list(dict.fromkeys(matched)), issues


def resolve(route: str | None = None, root=None, contract=None, policy: dict | None = None) -> dict:
    """Resolve the four knowledge states for one route and optional project policy."""
    prog = progressive(contract)
    arch = prog.get("knowledge_architecture", {})
    ents = prog.get("knowledge_entries", {})
    policies = load_policy(root, contract) if policy is None else dict(policy)
    issues: list[dict] = list(policies.get("issues") or [])

    select_ids, sel_issues = _expand_patterns(policies.get("select") or [], ents, "select")
    exclude_ids, exc_issues = _expand_patterns(policies.get("exclude") or [], ents, "exclude")
    issues.extend(sel_issues)
    issues.extend(exc_issues)
    for layer in policies.get("exclude_layers") or []:
        if layer in ("L1", "L2", "L3"):
            exclude_ids.extend(sorted(eid for eid, e in ents.items() if e.get("layer") == layer))
    exclude_ids = list(dict.fromkeys(exclude_ids))

    demands = []
    if route == "drama":
        for eid, rule in prog.get("drama_direction", {}).items():
            kind = rule.get("requirement")
            if not kind or not rule.get("track") or eid not in ents:
                continue
            for req in policies.get("requirements", []):
                if req.get("kind") != kind:
                    continue
                demands.append({"id": eid, "track": rule["track"], "kind": kind,
                                "requirement_id": req.get("requirement_id"),
                                "statement": req.get("statement"), "evidence_excerpt": req.get("evidence_excerpt")})
                if eid not in select_ids:
                    select_ids.append(eid)

    ids = [d["requirement_id"] for d in demands]
    if any(not isinstance(i, str) or not i.strip() for i in ids) or len(ids) != len(set(map(str, ids))):
        issues.append(_issue("E_DRAMA_REQUIREMENT_ID", POLICY_REL,
                             "上镜要求需要非空且唯一的 requirement_id。",
                             "核对 user_requirements 和对应事件的 requirement_refs。"))

    conflicts = sorted(set(select_ids) & set(exclude_ids))
    for eid in conflicts:
        if any(d["id"] == eid for d in demands):
            issues.append(_issue(
                "E_KNOWLEDGE_POLICY_CONFLICT", POLICY_REL,
                f"用户要求对应的 {eid} 被 knowledge_policy.exclude/exclude_layers 排除，未加载。",
                "核对原始要求与排除范围，冲突未澄清前不得擅自解除排除或删除需求。"))
            continue
        issues.append(_issue(
            "E_KNOWLEDGE_POLICY_CONFLICT", POLICY_REL,
            f"{eid} 同时在 knowledge_policy.select 与排除集合中；按优先级排除生效",
            f"从 select 移除 {eid}，或从 exclude/exclude_layers 移除该排除。"))
    select_ids = [eid for eid in select_ids if eid not in set(exclude_ids)]

    def compatible(eid: str) -> bool:
        routes = ents[eid].get("routes") or list(VALID_ROUTES)
        return route is None or route in routes

    required_ids = [] if route is None else [
        eid for eid, e in ents.items() if e.get("layer") == "L1" and compatible(eid)]

    packaged_by_route = {eid for eid, e in ents.items() if e.get("status", "packaged") == "packaged"}
    for eid in select_ids:
        entry = ents[eid]
        if entry.get("status", "packaged") != "packaged":
            issues.append(_issue(
                "E_KNOWLEDGE_NOT_PACKAGED", POLICY_REL,
                f"{eid} 状态为 {entry.get('status')}，当前未随包提供正文",
                f"从 select 移除 {eid}，或先随包补充该知识正文与索引。"))
        if entry.get("status", "packaged") == "packaged" and eid in packaged_by_route:
            for req in entry.get("requires") or []:
                if req not in ents:
                    issues.append(_issue(
                        "E_KNOWLEDGE_DEP_UNRESOLVED", POLICY_REL,
                        f"{eid} 依赖的知识 ID 不存在：{req}",
                        "修正 knowledge_entries 的 requires。"))
                elif req not in set(select_ids) | set(required_ids):
                    issues.append(_issue(
                        "E_KNOWLEDGE_DEPENDENCY_MISSING", POLICY_REL,
                        f"{eid} 依赖 {req}，但项目 knowledge_policy.select 未包含它",
                        f"在 knowledge_policy.select 中同时加入 {req}。"))

    states_map: dict[str, str] = {}
    for eid, entry in ents.items():
        if eid in exclude_ids:
            state = "excluded"
        elif eid in select_ids:
            # Explicit project selection wins over business route labels (cross-domain sharing).
            state = "selected"
        elif not compatible(eid):
            state = "incompatible"
        elif entry.get("layer") == "L1":
            state = "required" if route is not None else "available"
        elif entry.get("layer") == "L2":
            state = "available"
        else:
            state = "excluded"  # L3 default isolation, including planned / not packaged
        states_map[eid] = state

    buckets = {"required": [], "selected": [], "available": [], "excluded": [], "incompatible": []}
    for eid in sorted(states_map):
        buckets[states_map[eid]].append(eid)

    return {
        "route": route,
        "layers": arch.get("layers", {}),
        "states_definition": arch.get("states", {}),
        "precedence": arch.get("precedence", []),
        "precedence_rule": arch.get("precedence_rule", ""),
        "indexes": arch.get("indexes", []),
        "policy": {k: policies.get(k) for k in ("present", "select", "exclude", "exclude_layers", "note", "source")},
        **({"action_requirements": demands} if demands else {}),
        "entry_states": states_map,
        "states": buckets,
        "issues": issues,
        "honesty_boundary": arch.get("honesty_boundary", ""),
        "state_note": "required 表示当前路线默认导演知识范围（阶段强绑定仍以阅读计划 current 为准）；"
                      "selected 才表示本次显式选择加载；available 默认可检索，短剧事件摘录按 drama_direction；"
                      "excluded 不得主动加载（含 L3 默认隔离）。",
    }


def _shot_records(root, route):
    rel, container_key, child_key = SHOT_SOURCES.get(route, (None, None, None))
    if not rel:
        return None, None, []
    path = Path(root) / rel
    if not path.resolve().is_relative_to(Path(root).resolve()):
        return rel, "plan path escapes project", []
    if not path.is_file():
        return rel, None, []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return rel, f"无法读取 {rel}: {exc}", []
    rows = []
    if not isinstance(doc, dict):
        return rel, f"{rel} 顶层不是对象", []
    containers = doc.get(container_key) or []
    if not isinstance(containers, list):
        return rel, None, []
    for ci, container in enumerate(containers):
        if not isinstance(container, dict):
            continue
        cid = container.get("id") or container.get("scene_id") or container.get("segment_id")
        items = container.get(child_key) if child_key else [container]
        if not isinstance(items, list):
            continue
        for si, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            # Dance shot_id can be a shared catalogue key, not the timeline identity.
            sid = ((item.get("id") if route == "dance" else item.get("shot_id"))
                   or item.get("id") or item.get("shot_id") or cid or f"row-{ci}")
            pointer = f"{rel}#/{container_key}/{ci}" + (f"/{child_key}/{si}" if child_key else "")
            rows.append({"shot_id": str(sid), "container_id": cid, "source": pointer,
                         "fields": sorted(k for k in item if k not in ("id", "shot_id", "knowledge_refs")),
                         "start": item.get("start") if "start" in item else item.get("scene_start"),
                         "end": item.get("end") if "end" in item else item.get("scene_end"),
                         "knowledge_refs": item.get("knowledge_refs")})
    return rel, None, rows


def shot_context(root, route: str, shot_id: str | None = None, *, contract=None,
                 res: dict | None = None, job=None) -> dict:
    """Per-shot knowledge injection from structured shot ``knowledge_refs`` only."""
    res = res or resolve(route, root=root, contract=contract)
    rel, read_issue, rows = _shot_records(root, route)
    if job is not None:
        rows = [r for r in rows if r["container_id"] == job["segment_id"]
                and r["shot_id"] in job["shot_ids"]]
    issues: list[dict] = []
    if read_issue:
        issues.append(_issue("E_SHOT_PLAN_UNREADABLE", rel, read_issue,
                             "修复计划/分镜 JSON 后重跑 knowledge context。"))
    ents = entries(contract)
    states_map = res["entry_states"]
    selected = set(res["states"]["selected"])
    required = set(res["states"]["required"])
    out_shots = []
    cache = {}
    matched = False
    for row in rows:
        sid = row["shot_id"]
        if shot_id is not None and sid != shot_id:
            continue
        matched = True
        where = f"{rel}#{sid}"
        raw = row["knowledge_refs"]
        refs: list[str] = []
        if raw is None:
            refs = []
        elif not isinstance(raw, list) or any(not isinstance(x, str) or not x.strip() for x in raw):
            issues.append(_issue("E_SHOT_KNOWLEDGE_REF_INVALID", where,
                                 "knowledge_refs 必须是知识 ID 字符串数组",
                                 "改为如 [\"L2.high_speed_camera\"] 的数组。"))
        else:
            refs = list(dict.fromkeys(x.strip() for x in raw))
        injected, rejected = [], []
        shot_issues = []
        for ref in refs:
            if ref not in ents:
                shot_issues.append(_issue("E_KNOWLEDGE_REF_UNKNOWN", where,
                                          f"镜头 knowledge_refs 引用了不存在的知识 ID：{ref}",
                                          "改用 references/KNOWLEDGE_INDEX.md 中的有效 ID。"))
                continue
            entry = ents[ref]
            if entry.get("layer") not in ("L2", "L3"):
                shot_issues.append(_issue("E_SHOT_KNOWLEDGE_INVALID_LAYER", where,
                                          f"{ref} 属于 {entry.get('layer')}；镜头 knowledge_refs 只声明 L2/L3 模块",
                                          "L0/L1 仍由路线阅读合同管理，不写入镜头 knowledge_refs。"))
                continue
            if entry.get("status", "packaged") != "packaged":
                shot_issues.append(_issue("E_KNOWLEDGE_NOT_PACKAGED", where,
                                          f"{ref} 状态为 {entry.get('status')}，未随包提供正文",
                                          f"从镜头移除 {ref}，或先随包补充知识正文。"))
                continue
            state = states_map.get(ref)
            if ref not in selected:
                if state == "excluded":
                    reason = ("该知识被项目 knowledge_policy 明确排除"
                              if ref in (res["policy"].get("exclude") or [])
                              or entry.get("layer") in (res["policy"].get("exclude_layers") or [])
                              else "L3 默认隔离，且未在项目 knowledge_policy.select 中显式选择")
                    shot_issues.append(_issue("E_SHOT_KNOWLEDGE_EXCLUDED", where,
                                              f"镜头 {sid} 引用了排除状态知识 {ref}：{reason}",
                                              f"从镜头与项目 policy 一致地移除 {ref}，或由用户明确授权后先在 knowledge_policy.select 声明。"))
                else:
                    shot_issues.append(_issue("E_SHOT_KNOWLEDGE_UNAUTHORIZED", where,
                                              f"镜头 {sid} 注入了未在项目 knowledge_policy.select 授权的知识/风格：{ref}",
                                              f"先在 task/creative_context.json 的 knowledge_policy.select 声明 {ref}（项目级），再写入该镜头 knowledge_refs；未授权时从镜头移除。"))
                continue
            missing_dep = [req for req in (entry.get("requires") or [])
                           if req not in set(refs) | selected | required]
            if missing_dep:
                shot_issues.append(_issue("E_KNOWLEDGE_DEPENDENCY_MISSING", where,
                                          f"{ref} 依赖 {missing_dep}，但项目 select 与镜头 refs 均未包含",
                                          f"在项目 knowledge_policy.select 或该镜头 knowledge_refs 中同时声明 {missing_dep}。"))
                continue
            if ref not in cache:
                view = entry_view(ref, entry, "selected")
                view["files"] = [chapter_source(f) for f in view["files"]]
                cache[ref] = view
            injected.append(cache[ref])
        issues.extend(shot_issues)
        out_shots.append({
            "shot_id": sid,
            "container_id": row["container_id"],
            "source": row["source"],
            "fields": row["fields"],
            "start": row["start"],
            "end": row["end"],
            "declared_refs": refs,
            "injected": injected,
            "not_injected_project_selected": [eid for eid in sorted(selected) if eid not in refs],
            "issues": shot_issues,
        })
    if shot_id is not None and not matched:
        raise ValueError(f"shot not found: {shot_id}")
    return {
        "status": "OK" if rows else "NO_PLAN",
        "route": route,
        "plan": rel,
        "policy": res["policy"],
        "precedence": res["precedence"],
        "precedence_rule": res["precedence_rule"],
        "states": {k: res["states"][k] for k in ("required", "selected", "excluded")},
        "available_count": len(res["states"]["available"]),
        "index": INDEX_REL,
        "shots": out_shots,
        "issues": list(res.get("issues") or []) + issues,
        "note": "单镜头只接收该镜头 knowledge_refs 声明且项目已授权的 L2/L3 知识；项目已选但本镜未声明的风格不注入。",
        "honesty_boundary": res["honesty_boundary"],
    }


def chapter_source(file, *, include_text=False):
    """Whole Markdown section, including nested headings. Use reading page for continuation."""
    import hashlib
    path = (REPO / file["path"]).resolve()
    if not path.is_relative_to(REPO.resolve()) or not path.is_file():
        return {**file, "sha256": None}
    lines = path.read_text(encoding="utf-8-sig").splitlines(keepends=True)
    locator = file.get("locator", "")
    start, end = 0, len(lines)
    if locator.startswith("#"):
        matches = [n for n, line in enumerate(lines) if line.strip() == locator.strip()]
        if len(matches) != 1:
            return {**file, "sha256": None, "status": "locator_unresolved"}
        start = matches[0]
        depth = len(locator) - len(locator.lstrip("#"))
        for i in range(start+1, len(lines)):
            heading = lines[i].split(" ", 1)[0]
            if heading and len(heading) <= depth and not heading.strip("#"):
                end = i
                break
    body = "".join(lines[start:end])
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return {**file, "start_line": start+1, "end_line": end, "sha256": digest,
            **({"text": body} if include_text else {})}


RELATION_KINDS = ("synergy", "alternatives", "tradeoffs", "failures")
_REL_OK_STATES = frozenset({"required", "selected", "available"})


def _rel_path_ok(rel_path, states_map, contract, cache):
    if rel_path not in cache:
        p = Path(rel_path)
        target = (REPO / p).resolve()
        ok = not p.is_absolute() and ".." not in p.parts \
            and target.is_relative_to(REPO.resolve()) and target.is_file()
        owners = entries_for_path(rel_path, contract) if ok else []
        if owners:
            ok = ok and any(states_map.get(o) in _REL_OK_STATES for o in owners)
        cache[rel_path] = ok
    return cache[rel_path]


def browse_relation_map(states_map, contract=None):
    """Compact route-filtered relation edges for default knowledge browse (no body, no injection)."""
    ents = entries(contract)
    out, cache = {}, {}
    for eid in sorted(ents):
        rel = ents[eid].get("related") or {}
        if not rel or states_map.get(eid) not in _REL_OK_STATES:
            continue
        row = {}
        for rkind in RELATION_KINDS:
            refs = []
            for spec in rel.get(rkind) or []:
                kind_t, val = _norm_rel_spec(spec)
                if kind_t == "id":
                    tid = val["id"]
                    tgt = ents.get(tid)
                    if tgt and states_map.get(tid) in _REL_OK_STATES \
                            and tgt.get("status", "packaged") == "packaged" and tid not in refs:
                        refs.append(tid)
                elif _rel_path_ok(val["path"], states_map, contract, cache):
                    item = {"path": val["path"], "locator": val["locator"]}
                    if item not in refs:
                        refs.append(item)
            if refs:
                row[rkind] = refs
        if row:
            out[eid] = row
    return out


def _norm_rel_spec(spec):
    """Normalize one `related` item to ("id", value_dict) or ("path", value_dict); raise ValueError on bad shape."""
    if isinstance(spec, str) and spec.strip():
        return "id", {"id": spec.strip()}
    if isinstance(spec, dict):
        has_id, has_path = bool(spec.get("id")), bool(spec.get("path"))
        if has_id and not has_path and (spec.get("note") is None or isinstance(spec.get("note"), str)):
            return "id", {"id": str(spec["id"]).strip(), **({"note": spec["note"]} if spec.get("note") else {})}
        if has_path and not has_id and spec.get("locator") and isinstance(spec.get("note"), str) and spec["note"].strip():
            return "path", {"path": str(spec["path"]), "locator": str(spec["locator"]),
                            "note": spec["note"].strip()}
    raise ValueError("related 项必须是知识 ID 字符串、{id[, note]} 或 {path, locator, note} 对象")


def related_neighbors(eids, *, route=None, root=None, depth=1, contract=None, resolved=None, limit=24):
    """Expand creative relation edges from AI-chosen seed knowledge IDs (navigation only, never injection).

    `requires` stays a hard prerequisite gate; `related` edges are artistic opportunities only.
    Candidates obey the exact same four-state + route compatibility + L3 isolation resolution:
    excluded / incompatible / unpackaged / default-isolated L3 targets are never returned, for
    both knowledge IDs and chapter `path` pointers. Cycles and multi-parent repeats are deduped.
    """
    if depth not in (1, 2):
        raise ValueError("related depth 只支持 1 或 2")
    if not 1 <= limit <= 100:
        raise ValueError("related limit 须在 1..100")
    ents = entries(contract)
    res = resolved or resolve(route, root=root, contract=contract)
    states_map = res["entry_states"]
    ok_states = {"required", "selected", "available"}
    wanted = list(dict.fromkeys(str(x).strip() for x in (eids or []) if str(x).strip()))
    unknown_seeds = [s for s in wanted if s not in ents]
    unavailable_seeds = [s for s in wanted if s in ents and states_map.get(s) not in ok_states]
    seed_ids = [s for s in wanted if s in ents and states_map.get(s) in ok_states]
    seed_set = set(seed_ids)

    cache = {}

    def path_ok(rel_path):
        return _rel_path_ok(rel_path, states_map, contract, cache)

    def build_link(spec):
        kind_t, val = _norm_rel_spec(spec)
        if kind_t == "id":
            tid = val["id"]
            if tid not in ents or states_map.get(tid) not in ok_states:
                return None, None
            entry = ents[tid]
            if entry.get("status", "packaged") != "packaged":
                return None, None
            files = entry_files(entry)
            base = {"id": tid, "title": entry.get("title", ""), "layer": entry.get("layer", ""),
                    "state": states_map.get(tid, "available")}
            if files:
                base["path"] = files[0]["path"]
                if files[0].get("locator"):
                    base["locator"] = files[0]["locator"]
            return ("id", tid), base
        rel_path, loc = val["path"], val["locator"]
        if not path_ok(rel_path):
            return None, None
        return ("path", rel_path, loc), {"path": rel_path, "locator": loc}

    by_id = {}
    order = []
    skipped_unavailable = 0
    traversed = set(seed_ids)
    frontier = list(seed_ids)
    for hop in range(1, depth + 1):
        next_frontier = []
        for src in frontier:
            src_related = ents[src].get("related") or {}
            for rkind in RELATION_KINDS:
                for spec in src_related.get(rkind) or []:
                    try:
                        key, base = build_link(spec)
                    except ValueError:
                        key, base = None, None
                    if key is None or (key[0] == "id" and key[1] in seed_set):
                        skipped_unavailable += 1
                        continue
                    note = _norm_rel_spec(spec)[1].get("note", "")
                    if key in by_id:
                        row = by_id[key]
                        if rkind not in row["relations"]:
                            row["relations"].append(rkind)
                        if note and note not in row["notes"]:
                            row["notes"].append(note)
                        if src not in row["from"]:
                            row["from"].append(src)
                    else:
                        row = {**base, "relations": [rkind], "notes": ([note] if note else []), "from": [src]}
                        by_id[key] = row
                        order.append(key)
                    if key[0] == "id" and key[1] not in traversed and hop < depth:
                        traversed.add(key[1])
                        next_frontier.append(key[1])
        frontier = next_frontier
    rows = [by_id[k] for k in order]
    return {
        "seeds": seed_ids,
        "unknown_seeds": unknown_seeds,
        "unavailable_seeds": unavailable_seeds,
        "depth": depth,
        "total": len(rows),
        "candidates": rows[:limit],
        "skipped_unavailable_targets": skipped_unavailable,
        "read_with": "python scripts/h3av.py knowledge chapter --path <path> --locator <locator>",
        "note": "关系候选是可选创作机会线索（synergy 协同 / alternatives 替代 / tradeoffs 取舍 / failures 失败机制与解法），"
                "不是必读清单、不自动注入正文；是否采用由 AI 导演判断，不授予 knowledge_policy 授权。",
    }


def chapter(path, *, locator=None, line=None, route=None, root=None, contract=None):
    """Problem-first on-demand section delivery shared by every professional domain.

    Without ``locator`` returns the outline (exact heading locators, ranges, char
    counts) so the AI can choose what it needs; with ``locator`` returns the full
    section text.  Explicitly excluded / default-isolated L3 knowledge is never
    delivered.  Never interprets natural-language creative intent by keywords.
    """
    import difflib
    import hashlib
    import reading_receipt as rr

    raw_path = str(path or "").strip().replace("\\", "/")
    if not raw_path or Path(raw_path).is_absolute():
        return {"status": "INVALID_PATH", "path": raw_path,
                "reason": "path 必须是仓库内的相对文件路径。"}
    target = (REPO / raw_path).resolve()
    if not target.is_relative_to(REPO.resolve()) or not target.is_file():
        return {"status": "INVALID_PATH", "path": raw_path,
                "reason": "文件不存在或不在仓库内；先用 knowledge browse 或 KNOWLEDGE_INDEX.md 核对路径。"}
    rel = target.relative_to(REPO.resolve()).as_posix()
    policy = resolve(route, root=root, contract=contract)
    related = set(entries_for_path(rel, contract))
    excluded_hits = sorted(related & set(policy["states"]["excluded"]))
    if excluded_hits:
        return {"status": "EXCLUDED", "path": rel,
                "excluded_entries": excluded_hits,
                "reason": "该文件属于当前路线不兼容或 knowledge_policy 排除/默认隔离的知识条目，未加载正文。",
                "next": "若确属当前作品需要，先确认原因并在项目 task/creative_context.json 的 knowledge_policy.select 中显式授权。"}

    data = target.read_bytes().replace(b"\r\n", b"\n")
    outline = []
    raw_lines = data.splitlines(keepends=True)
    lines = [raw.decode("utf8") for raw in raw_lines]
    offsets = [0]
    for raw in lines:
        offsets.append(offsets[-1] + len(raw))
    for row in rr._outline(raw_lines):
        span, title = row.decode("utf8").strip().split(" ", 1)
        start, end = (int(x) for x in span.split("-"))
        outline.append({"locator": title, "level": len(title) - len(title.lstrip("#")),
                        "start_line": start, "end_line": end, "chars": offsets[end] - offsets[start - 1]})
    file_digest = rr._sha(data)
    if not locator or not str(locator).strip():
        return {"status": "OUTLINE", "path": rel, "sha256": file_digest,
                "total_lines": len(data.splitlines()), "knowledge_entries": sorted(related),
                "headings": outline,
                "next": "选定章节后用 knowledge chapter --path <path> --locator \"<完整标题，含 #>\" 读取正文；不要把大纲当已读正文。"}

    want = str(locator).strip()
    exact = [h for h in outline if h["locator"] == want or h["locator"] == want + "\r"]
    if not exact and not want.startswith("#"):
        exact = [h for h in outline if h["locator"].lstrip("# ").strip() == want]
    if not exact:
        # Deterministic section-number lookup (e.g. "§2" or "2.1") -> unique heading number prefix.
        import re as _re
        m = _re.fullmatch(r"§?\s*(\d+(?:\.\d+)*)", want)
        if m:
            num = m.group(1)
            exact = [h for h in outline
                     if h["locator"].lstrip("# ").strip().split(" ", 1)[0].rstrip(".") == num]
    if line is not None:
        exact = [h for h in exact if h["start_line"] == line]
    if len(exact) > 1:
        return {"status": "LOCATOR_AMBIGUOUS", "path": rel, "locator": want,
                "candidates": exact,
                "next": "同名子标题不唯一，追加 --line 候选的 start_line 精确定位。"}
    if not exact:
        titles = [h["locator"] for h in outline]
        close = difflib.get_close_matches(want, titles, n=6, cutoff=0.35)
        return {"status": "LOCATOR_UNRESOLVED", "path": rel, "locator": want,
                "candidates": [h for h in outline if h["locator"] in close][:6] or outline[:12],
                "next": "未找到该标题；从 candidates 选择真实标题重试，或先不带 --locator 获取完整大纲。"}

    hit = exact[0]
    body = "".join(lines[hit["start_line"] - 1:hit["end_line"]])
    related_states = {eid: policy["entry_states"].get(eid) for eid in sorted(related)}
    return {"status": "OK", "path": rel, "locator": hit["locator"],
            "start_line": hit["start_line"], "end_line": hit["end_line"],
            "total_lines": len(lines), "chars": len(body),
            "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
            "file_sha256": file_digest, "knowledge_states": related_states,
            "text": body,
            "note": "知识影响设计的方式：改变一个调度/动作/光色/剪辑/声音选择或排除一个原方案；不产出学习报告。"}


def writing_brief(route, stage="design", *, excluded=(), contract=None):
    """Return only the applicable editorial guidance, never author or rewrite project text."""
    doc = _contract(contract)
    rule = progressive(doc)["writing_briefs"]
    eid = rule["entry"]
    names = rule["routes"].get(route)
    if not names or eid in excluded or stage not in ("design", "prompts", "final"):
        return None
    chosen = [rule["common"], *names]
    if stage == "prompts":
        chosen.append(rule["prompt"])
    elif stage == "final":
        chosen = [rule["delivery"]]
    path = entry_paths(entries(doc)[eid])[0]
    page = chapter_source({"path": path, "locator": rule["locator"]}, include_text=True)
    sections = {}
    for section in page.get("text", "").split("\n### ")[1:]:
        title, _, body = section.partition("\n")
        if title in sections or not body.strip():
            raise ValueError(f"{path}: 写作指引重复或为空 {title}")
        sections[title] = body.strip()
    missing = set(chosen) - sections.keys()
    if missing:
        raise ValueError(f"{path}: 缺少写作指引 {sorted(missing)}")
    return {"source": path, "guidance": {name: sections[name] for name in chosen}}


def preview_tracks(shot, window=None):
    """Explicit storyboard evidence only. A cue is a question, never a policy selection."""
    tracks = {"weapon_contact": "combat_events", "cast_release": "vfx_events"}
    preview = shot.get("action_previsualization") or {}
    if not isinstance(preview, dict):
        return
    for moment in preview.get("moments") or []:
        if not isinstance(moment, dict):
            continue
        track = tracks.get(moment.get("purpose"))
        time = moment.get("scene_time")
        if not track or type(time) not in (int, float):
            continue
        if window and not window[0] <= time < window[1]:
            continue
        yield track, moment


def _shot_events(scene, track, shot, *, clipped=False):
    """Scene clock, half-open. The timeline validator checks exact Job coverage."""
    lo, hi = shot.get("scene_start"), shot.get("scene_end")
    if not all(type(n) in (float, int) for n in (lo, hi)) or hi <= lo:
        return []
    a, b = ("scene_start", "scene_end") if clipped else ("start", "end")
    return [ev for ev in scene.get(track) or []
            if isinstance(ev, dict) and ev.get("event_id")
            and type(ev.get(a)) in (float, int) and type(ev.get(b)) in (float, int)
            and max(ev[a], lo) < min(ev[b], hi)]


def _event_requirements(demands, track, event):
    """An explicit link belongs to its event. Infer only an unambiguous single demand."""
    ids = {d["requirement_id"] for d in demands if d["track"] == track
           and isinstance(d.get("requirement_id"), str)}
    if "requirement_refs" not in event:
        return (ids if len(ids) == 1 else set()), set()
    refs = set(_string_list(event["requirement_refs"]))
    return ids & refs, refs - ids


def drama_guidance(root, *, scene=None, shots=None, combat_events=None, vfx_events=None, window=None,
                   contract=None, resolved=None):
    """Deliver actual short chapters. Task view covers the design, Job view only its slice."""
    contract = _contract(contract)
    rules = progressive(contract).get("drama_direction", {})
    registry = entries(contract)
    if resolved is None:
        resolved = resolve("drama", root=root, contract=contract)
    states = resolved["entry_states"]
    if scene is None:
        path = Path(root) / SHOT_SOURCES["drama"][0]
        plan = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
        scenes = [s for s in plan.get("scenes") or [] if isinstance(s, dict)]
    else:
        # Events here have already been clipped to this Job by the compiler.
        scenes = [dict(scene, shots=shots, combat_events=combat_events, vfx_events=vfx_events)]
    active, refs, decisions = set(), set(), []
    demands = resolved.get("action_requirements", [])
    covered = set()
    tracks = {rule["track"]: eid for eid, rule in rules.items() if rule.get("track")}
    for current in scenes:
        for shot in current.get("shots") or []:
            if not isinstance(shot, dict):
                continue
            refs.update(_string_list(shot.get("knowledge_refs")))
            for track, moment in preview_tracks(shot, window):
                if track not in tracks:
                    continue
                time = moment["scene_time"]
                a, b = ("start", "end") if scene is None else ("scene_start", "scene_end")
                if any(isinstance(ev, dict) and type(ev.get(a)) in (int, float)
                       and type(ev.get(b)) in (int, float) and ev[a] <= time < ev[b]
                       for ev in current.get(track) or []):
                    continue
                eid = tracks[track]
                decisions.append({"scene_id": current.get("scene_id"), "shot_id": shot.get("shot_id"),
                                  "track": track, "id": eid, "state": states.get(eid),
                                  "moment_id": moment.get("id"), "scene_time": time,
                                  "reason": "preview_without_event"})
            for track in tracks:
                events = _shot_events(current, track, shot, clipped=scene is not None)
                if events:
                    active.add(track)
                    for event in events:
                        covered.update(_event_requirements(demands, track, event)[0])
                    preview = shot.get("action_previsualization") or {}
                    decisions.append({"scene_id": current.get("scene_id"), "shot_id": shot.get("shot_id"),
                                      "track": track, "events": [e.get("event_id") for e in events],
                                      "action_previsualization": preview.get("status", "undeclared")})
    result = {"chapters": {}, "decisions": decisions}
    if scene is None:
        result["intake"] = ("先对照用户原话与原作，区分画面交锋、因果特效和仅口述/表演。"
                            "用户明确要求上镜时在 user_requirements 按意图归类，保留原句。"
                            "按需查阅专业原文，事件以实际设计为准。")
        result["requirement_kinds"] = {rule["track"]: rule["requirement"]
                                       for rule in rules.values() if rule.get("requirement")}
    relevant = [d for d in demands if scene is None or d["requirement_id"] in covered]
    if relevant:
        result["action_requirements"] = relevant
        if scene is None:
            for demand in demands:
                if demand["requirement_id"] not in covered:
                    decisions.append({"reason": "required_event_missing", "track": demand["track"],
                                      "id": demand["id"], "requirement_id": demand["requirement_id"],
                                      "action": "按场景编排动作与后果，多项同类要求用事件 requirement_refs 区分，按需决定动作预演。"})
    for eid, rule in rules.items():
        state = states.get(eid)
        track = rule.get("track")
        triggered = track in active
        if state not in ("selected", "required", "available"):
            if triggered:
                result["decisions"].append({"track": track, "id": eid, "reason": state})
            continue
        if state != "required" and not triggered and not (
                state == "selected" and (scene is None or eid in refs)):
            continue
        if scene is not None and eid == "L1.drama_directing":
            continue  # design alternatives belong upstream, never rewrite a chosen camera in a Job
        chapter = _drama_chapter(registry, eid, rule, design=scene is None)
        if not chapter.get("text"):
            result["decisions"].append({"id": eid, "reason": "source_unavailable"})
            continue
        chapter["basis"] = track if triggered else state
        result["chapters"][eid] = chapter
    return result


def _drama_chapter(registry, eid, rule, *, design=False):
    entry = registry.get(eid, {})
    if entry.get("style") or entry.get("case") or entry.get("status") != "packaged":
        return {}
    if entry.get("layer") not in ("L1", "L2") or "drama" not in entry.get("routes", []):
        return {}
    paths = [p for p in entry_paths(entry) if Path(p).name == rule.get("file")]
    locator = rule.get("design") if design and rule.get("design") else rule.get("locator")
    if len(paths) != 1 or not isinstance(locator, str) or not locator.startswith("## "):
        return {}
    return chapter_source({"path": paths[0], "locator": locator}, include_text=True)


DEFAULT_CONTEXT_WINDOW = 3
CONTEXT_READ_RULE = (
    "Full texts are delivered inline for writing: director_manuscript.text holds the whole "
    "director manuscript, and context_refs.current/previous/next plus adjacent_prompts / "
    "neighbor_context carry latest full prompt_text for prompts already written: a completed "
    "Job block in prompts/prompts-master.md wins over a stale split prompt file (prompt_source "
    "names the authority; prompt_file_differs=true means the split file is outdated). Future "
    "unwritten prompts are never fabricated and supply their design instead. Read all of them "
    "before writing this Job, then create, self-check and save/append this Job's prompt before "
    "starting the next Job (progressive authoring: never draft all Jobs from one template pass). "
    "Candidate professional knowledge stays dynamic: use knowledge search for the current "
    "design problem, not a fixed reading list. Locate real reference images and "
    "generated media, and actually view them with Read (images/frames); media exists/paths in "
    "reference_media only locate files and never prove you saw them. For continuous or cross-Job "
    "handoffs, read real preceding visual media where media_exists/file_exists is true rather "
    "than treating text as real continuity; text context is never a substitute for real media. "
    "Widen --before/--after when the directing decision needs cross-shot or long-take context "
    "(not mechanically fixed to 3; ordered_jobs lists every prompt path for non-contiguous "
    "callbacks/setup-payoff). Missing future prompt files are normal and must not be created "
    "as placeholders. Inherit prior artistic cognition and excellent design, but only bind a "
    "previous Job's actual generated frame/state when this shot truly needs visual continuity. "
    "This context is for the writer only; H3 receives only the current Job's self-contained "
    "native prompt and bound references."
)


def _read_text_file(root, rel):
    if not rel:
        return None
    try:
        target = (Path(root) / str(rel)).resolve()
        if not target.is_relative_to(Path(root).resolve()) or not target.is_file():
            return None
        return target.read_text(encoding="utf-8-sig")
    except OSError:
        return None


def _master_prompt_blocks(root):
    """Read completed Job blocks from prompts/prompts-master.md (partial is normal)."""
    rel = "prompts/prompts-master.md"
    if not (Path(root) / rel).is_file():
        return {}, None
    text = _read_text_file(root, rel)
    if text is None:
        return {}, f"{rel} 存在但不可读"
    try:
        import prompt_master
        return dict(prompt_master.parse_master(text)), None
    except Exception as exc:  # noqa: BLE001 - report malformed container, keep reading blocked? no fallback claim
        return {}, f"{rel} 无法解析（{exc}）；不要用旧的切分文件冒充最新正文"


def _resolve_prompt_text(root, job_id, rel, master_blocks):
    """Resolve one Job's latest authored prompt text.

    A block in prompts/prompts-master.md is the latest progressive-authoring text and wins
    over a stale split file; otherwise the declared prompt file is used. Returns facts only.
    """
    files = _context_file(root, rel)
    out = {
        "prompt_exists": files["exists"],
        "prompt_readable": files["readable"],
        "prompt_path": Path(rel).as_posix(),
        "prompt_file_exists": files["exists"],
    }
    file_text = _read_text_file(root, rel) if files["exists"] and files["readable"] else None
    body = (master_blocks or {}).get(str(job_id))
    if body is not None:
        out.update({
            "prompt_exists": True,
            "prompt_readable": True,
            "prompt_text": body,
            "prompt_source": "prompts/prompts-master.md",
        })
        if file_text is not None:
            out["prompt_file_differs"] = (
                file_text.replace("\r\n", "\n").replace("\r", "\n")
                != body.replace("\r\n", "\n").replace("\r", "\n")
            )
    elif file_text is not None:
        out.update({"prompt_text": file_text, "prompt_source": Path(rel).as_posix()})
    elif files["exists"]:
        out["prompt_warning"] = f"{rel} 存在但不可读"
    return out


def _attach_window_prompt_text(root, refs, master_blocks=None):
    """Attach latest full prompt_text in-place to context_refs window slices."""
    if not isinstance(refs, dict):
        return refs
    if master_blocks is None:
        master_blocks, master_warning = _master_prompt_blocks(root)
        if master_warning:
            refs["master_read_warning"] = master_warning
    for entry in [refs.get("current")] + list(refs.get("previous") or []) + list(refs.get("next") or []):
        if isinstance(entry, dict) and entry.get("job_id") and entry.get("prompt_path"):
            fact = _resolve_prompt_text(root, entry["job_id"], entry["prompt_path"], master_blocks)
            entry.update(fact)
    # Keep the lightweight ordered index accurate without inlining its prompt bodies.
    for entry in refs.get("ordered_jobs") or []:
        if isinstance(entry, dict) and entry.get("job_id") and entry.get("prompt_path"):
            fact = _resolve_prompt_text(root, entry["job_id"], entry["prompt_path"], master_blocks)
            fact.pop("prompt_text", None)
            entry.update(fact)
    return refs


def _range_overlaps_job(row, *, segment_id=None, start=None, end=None):
    ranges = row.get("manifest_ranges") if isinstance(row, dict) else None
    if not isinstance(ranges, list):
        return segment_id is None
    for item in ranges:
        if not isinstance(item, dict):
            continue
        if segment_id is not None and str(item.get("segment_id")) != str(segment_id):
            continue
        ls, le = item.get("local_start"), item.get("local_end")
        if start is not None and end is not None and isinstance(ls, (int, float)) and isinstance(le, (int, float)):
            if float(le) > float(start) and float(ls) < float(end):
                return True
        elif segment_id is not None:
            return True
    return False


def _music_facts(root, *, segment_id=None, start=None, end=None):
    """Current-Job view of the existing music-analysis authority, not a second timeline.

    Returns tempo/meter/character, overview and only the section/phrase readings whose
    existing manifest_ranges touch this Job's segment/time. When no Segment/time filter is
    available, readings are not dumped wholesale (avoid repeating the full analysis per Job).
    Music facts are reference material for understanding and directing, never a per-beat
    mapping or mandatory timestamp instruction: beat-sync LoRA handles default rhythm
    adaptation where the active engine/route supports it; the director selects only key
    musical events with artistic value. No Python choreography is performed.
    """
    path = Path(root) / "task/music-analysis.json"
    out = {"source": "task/music-analysis.json", "available": False,
           "usage": "director_reference_only",
           "note": ("音乐分析只帮助导演理解风格/情绪、乐句与演唱、节奏动力和段落反差，不是逐项写入提示词的执行指令；"
                    "默认卡点由当前支持的卡点 LoRA 承担（配置与兼容性查能力层/工程配置），提示词聚焦舞蹈、表演、摄影、"
                    "美术、灯光、剪辑与必要关键事件，不写密集时间戳、逐拍动作表或逐拍摄影表；少数有艺术价值的关键重音、"
                    "骤停、唱句或反拍由导演主动选择。精确切点/歌词时间以原音乐权威清单为准。")}
    if not path.is_file():
        return out
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return out
    if not isinstance(doc, dict):
        return out
    out["available"] = True
    for key in ("analysis_status", "summary", "audio_source_id"):
        if doc.get(key) not in (None, ""):
            out[key] = doc[key]
    full = doc.get("full_analysis") if isinstance(doc.get("full_analysis"), dict) else {}
    for key in ("tempo", "meter", "rhythmic_character"):
        if key in full:
            out[key] = full[key]
    for key in ("section_readings", "phrase_readings"):
        rows = full.get(key) or []
        if segment_id is None and start is None and end is None:
            out[key] = []
        else:
            out[key] = [row for row in rows if isinstance(row, dict)
                        and _range_overlaps_job(row, segment_id=segment_id, start=start, end=end)]
    if segment_id is None and start is None and end is None:
        out["readings_note"] = "缺少当前 Job 的 Segment/时间过滤依据，未内联全量乐句/乐段解读；需要细节时直接查音乐分析权威文件。"
    return out


def _generated_media_facts(root, job_id, shot_ids=()):
    """Locate real generated media on disk for this Job/shot as feedback evidence.

    Filename discovery only (existing output directories); a match reports what exists,
    not whether it is good or should become a visual reference.
    """
    root = Path(root)
    tokens = {str(job_id or ""), *(str(s) for s in (shot_ids or []))}
    needles = {re.sub(r"[^a-z0-9]", "", t.lower()) for t in tokens if t}
    needles.discard("")
    if not needles:
        return []
    exts = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
    found, seen = [], set()
    for folder in ("output", "segments", "runs", "task/outputs"):
        base = root / folder
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in exts:
                continue
            try:
                rel = path.relative_to(root)
            except ValueError:
                continue
            if len(rel.parts) > 5:
                continue
            stem = re.sub(r"[^a-z0-9]", "", path.stem.lower())
            if not any(n in stem for n in needles):
                continue
            key = rel.as_posix()
            if key in seen:
                continue
            seen.add(key)
            try:
                st = path.stat()
                size, mtime = st.st_size, st.st_mtime
            except OSError:
                size, mtime = None, None
            found.append({"path": key, "media_exists": True, "size": size,
                          "mtime": mtime})
            if len(found) >= 24:
                return found
    return found


def _resolved_reference_rows(root, route, *, jobs=None):
    """Resolve effective references through the same resolver the build uses (preview, no writes)."""
    root = Path(root)
    if route == "drama":
        import drama_binding
        plan = drama_binding.read_plan(root)
        return drama_binding.preview(root, plan, include_frame_conditions=True)
    if route == "dance":
        import review_coverage as rc
        if jobs is None:
            board = rc._json_doc(root, "task/storyboard.json")
            if not isinstance(board, dict):
                return {}, []
            import dance_jobs
            jobs = dance_jobs.jobs_for_storyboard(board)
        resolution, errors = rc.dance_reference_resolution(root, jobs)
        rows = {jid: list(entries or [])
                for jid, entries in (resolution.get("slots") or {}).items()}
        for jid, entries in (resolution.get("frame_conditions") or {}).items():
            rows.setdefault(jid, []).extend(entries or [])
        return rows, errors
    return {}, []


def _reference_fact_row(root, entry):
    raw = str(entry.get("file") or "").strip()
    rel = raw.replace("\\", "/")
    target = Path(raw) if raw else None
    if target is not None:
        if target.is_absolute():
            try:
                rel = target.resolve().relative_to(root.resolve()).as_posix()
            except ValueError:
                rel = target.as_posix()
        else:
            target = root / raw
    exists = bool(target and target.is_file())
    status = entry.get("status")
    if entry.get("_preview_crop"):
        status = "crop_pending"
    elif not status:
        status = "available" if exists else "missing"
    row = {
        "asset_id": str(entry.get("manifest_id") or entry.get("asset_id")
                        or entry.get("picture_label") or ""),
        "role": entry.get("role") or "",
        "file": rel,
        "file_exists": exists,
        "status": status,
    }
    for key in ("picture_label", "character_id", "subject_binding", "state_key",
                "view_role", "view_id", "source_job"):
        if entry.get(key) not in (None, ""):
            row[key] = entry[key]
    for key in ("roles", "controls", "preserve", "forbid", "authority_dimensions",
                "state_asset_ids", "authority"):
        if entry.get(key):
            row[key] = list(entry[key]) if isinstance(entry[key], list) else entry[key]
    if isinstance(entry.get("capture"), dict):
        row["capture"] = entry["capture"]
    for key in ("inherit_camera", "pin_start", "required"):
        if key in entry:
            row[key] = bool(entry[key])
    return row


def _reference_media_facts(root, job_id, *, scope_tokens=(), route=None,
                           resolved=None, jobs=None):
    """Current effective reference slots via the build resolver, with on-disk facts."""
    root = Path(root)
    out = {
        "runtime_refs": [],
        "asset_files": [],
        "generated_media": _generated_media_facts(root, job_id, scope_tokens),
        "dependency_rule": ("前序 Job 的真实画面/截图媒体只有在其渲染落盘后才存在（media_exists / file_exists "
                            "如实报告磁盘现状）；文本提示词上下文不代表真实视觉连续性已建立。"),
        "visual_read_rule": ("asset_files / runtime_refs / generated_media 只给当前有效参考的位置与存在性，"
                             "不等于已看图或看片。参考资产在整片设计阶段首次查看，建立人物、服装、场景、"
                             "道具与视觉风格认知；后续 Job 使用相同且未变化的参考图默认继承已有视觉认知，"
                             "不强制重复读取。新增、换绑、修改、特殊构图/身份服装冲突、细节设计或上下文中断时"
                             "按需重看相关图片；实际生成视频按连续性、质量分析和创作反馈需要查看。不把图片读取"
                             "次数当质量证据，不凭文件名、role 或 JSON 声称看见；参考图底色、景别、姿态等条件"
                             "是否影响构图由导演判断（必要时选择软参考控制），不把某张参考图的特征写成全局禁令。"
                             "AI 的视觉认知复用不改变 H3 每次生成按实际绑定传入参考资产。"),
    }
    if resolved is None:
        if route is None:
            if (root / "task/drama/drama-plan.json").is_file():
                route = "drama"
            elif (root / "task/storyboard.json").is_file():
                route = "dance"
        if route:
            try:
                resolved, _ = _resolved_reference_rows(root, route, jobs=jobs)
            except (OSError, ValueError, KeyError):
                resolved = {}
    rows = resolved.get(str(job_id), []) if isinstance(resolved, dict) else []
    for entry in rows:
        if not isinstance(entry, dict):
            continue
        row = _reference_fact_row(root, entry)
        if entry.get("status") == "pending" or entry.get("source_job"):
            row["media_path"] = row["file"]
            row["media_exists"] = row["file_exists"]
            out["runtime_refs"].append(row)
        else:
            out["asset_files"].append(row)
    return out


def _context_file(root, rel):
    """Existence/readability facts for one project-relative path; never file content."""
    import os
    target = (Path(root) / rel).resolve()
    root = Path(root).resolve()
    inside = target.is_relative_to(root)
    exists = inside and target.is_file()
    return {"exists": exists, "readable": bool(exists and os.access(target, os.R_OK))}


def context_ref_paths(root, ordered_jobs, current_job_id, *, before=DEFAULT_CONTEXT_WINDOW,
                      after=DEFAULT_CONTEXT_WINDOW, authorities=(), include_text=False):
    """Playback-order prompt index shared by drama and dance writers.

    ``ordered_jobs`` must already be in playback order. With ``include_text=True``
    the active window slices (``current``/``previous``/``next``) also carry full
    ``prompt_text`` when the file exists and is readable; ``ordered_jobs`` always
    stays a lightweight path/design-pointer index. Never writes or invents files.
    """
    before = DEFAULT_CONTEXT_WINDOW if before is None else before
    after = DEFAULT_CONTEXT_WINDOW if after is None else after
    if not isinstance(before, int) or not isinstance(after, int) or before < 0 or after < 0:
        raise ValueError("context window --before/--after must be non-negative integers")
    rows = list(ordered_jobs or [])
    ids = [str(row.get("job_id")) for row in rows]
    if current_job_id not in ids:
        raise ValueError(f"Job not found in context index: {current_job_id}")
    index = ids.index(current_job_id)

    if include_text:
        master_blocks, master_warning = _master_prompt_blocks(root)
    else:
        # Persisted execution contexts stay lean and only report real execution prompt files;
        # writing_context enriches via _attach_window_prompt_text/_resolve_prompt_text.
        master_blocks, master_warning = {}, None

    def entry(i, with_text=False):
        row = rows[i]
        rel = Path(row["prompt_path"]).as_posix()
        fact = _resolve_prompt_text(root, row["job_id"], rel, master_blocks)
        out = {"job_id": row["job_id"], "order": i + 1, "prompt_path": rel,
               "prompt_exists": fact["prompt_exists"],
               "prompt_readable": fact["prompt_readable"],
               "prompt_file_exists": fact.get("prompt_file_exists", False)}
        if fact.get("prompt_source"):
            out["prompt_source"] = fact["prompt_source"]
        if fact.get("prompt_file_differs") is not None:
            out["prompt_file_differs"] = fact["prompt_file_differs"]
        if row.get("design_refs"):
            out["design_refs"] = list(row["design_refs"])
        if row.get("shot_ids"):
            out["shot_ids"] = list(row["shot_ids"])
        if with_text and fact.get("prompt_text") is not None:
            out["prompt_text"] = fact["prompt_text"]
        return out

    ordered = [entry(i) for i in range(len(rows))]
    lo, hi = max(0, index - before), min(len(rows), index + after + 1)
    auth = []
    for item in authorities:
        if not item or not item.get("path"):
            continue
        rel = Path(item["path"]).as_posix()
        files = _context_file(root, rel)
        auth.append({"role": item.get("role"), "path": rel,
                     "exists": files["exists"], "readable": files["readable"]})
    result = {
        "order": "playback",
        "window": {"default_before": DEFAULT_CONTEXT_WINDOW,
                   "default_after": DEFAULT_CONTEXT_WINDOW,
                   "active_before": before, "active_after": after},
        "current": entry(index, with_text=include_text),
        "previous": [entry(i, with_text=include_text) for i in range(lo, index)],
        "next": [entry(i, with_text=include_text) for i in range(index + 1, hi)],
        "ordered_jobs": ordered,
        "authorities": auth,
        "read_rule": CONTEXT_READ_RULE,
    }
    if master_blocks or master_warning:
        result["prompt_source_policy"] = (
            "prompts/prompts-master.md 中已完成的 Job 块是渐进创作最新正文，优先于可能过期的独立提示词文件；"
            "prompt_source 标明来源，prompt_file_differs=true 表示独立文件落后于母文件，不要继承旧正文。")
    if master_warning:
        result["master_read_warning"] = master_warning
    return result


def writing_context(root, route, *, job_id=None, shot_id=None,
                    before=DEFAULT_CONTEXT_WINDOW, after=DEFAULT_CONTEXT_WINDOW):
    """Carry user boundaries alongside the route's own Job or Shot design."""
    import director_intent
    doc = _writing_view(root, route, job_id=job_id, shot_id=shot_id,
                        before=before, after=after)
    if boundaries := director_intent.creative_brief(root, route, local=True):
        doc["creative_brief"] = boundaries
    return doc


def _writing_view(root, route, *, job_id=None, shot_id=None,
                  before=DEFAULT_CONTEXT_WINDOW, after=DEFAULT_CONTEXT_WINDOW):
    import review_coverage as rc
    root = Path(root).resolve()
    before = DEFAULT_CONTEXT_WINDOW if before is None else before
    after = DEFAULT_CONTEXT_WINDOW if after is None else after
    if job_id is not None:
        if route == "dance":
            return dance_job_context(root, route, job_id, before=before, after=after)
        if route != "drama":
            raise ValueError("--job 适用于 dance / drama；其他路线请用 --shot")
        from build_drama_job_context import build_context
        plan = root / SHOT_SOURCES["drama"][0]
        if not plan.resolve().is_relative_to(root):
            raise ValueError("plan path escapes project")
        doc = build_context(plan, job_id, root / "project.json", before=before, after=after)
        _enrich_drama_writing_context(root, doc, job_id)
        return doc
    doc = shot_context(root, route, shot_id)
    if questions := rc.shot_direction(route):
        doc["shot_direction"] = questions
    brief = writing_brief(route, "prompts", excluded=doc["states"]["excluded"])
    if brief:
        doc["writing"] = brief
    if shot_id is None:
        return doc
    if route == "motion_transfer":
        matches = list(rc.transfer_design(root, segment_id=shot_id).values())
        if len(matches) != 1:
            raise ValueError(f"master/transfer-plan.json: 无法唯一定位 {shot_id}")
        local = doc["design"] = matches[0]
        if "performance_events" in local:
            doc["performance_audio"] = {"events": local.pop("performance_events")}
        if local["unresolved_sequence_ids"]:
            doc["issues"].append(_issue("E_SEQUENCE_REF", "master/motion-sequence.json",
                f"未找到动作 {local['unresolved_sequence_ids']}", "核对 timeline[].id 与本段 sequence_ids。"))
    elif route == "galgame":
        from h3_rules.prompt_contract import asset_plan_rows
        master = rc._json_doc(root, SHOT_SOURCES[route][0]) or {}
        msc = next((s for s in (master.get("scenes") or []) if isinstance(s, dict)
                    and str(s.get("id")) == str(shot_id)), None)
        if msc is None:
            raise ValueError(f"story-master.json: 无法定位 {shot_id}")
        loc = next((l for l in (master.get("locations") or []) if isinstance(l, dict)
                    and str(l.get("id")) == str(msc.get("location"))), None)
        chars = {str(c.get("id")): c for c in (master.get("characters") or []) if isinstance(c, dict)}
        local = {
            "source": "task/galgame/story-master.json",
            "scene": msc,
            "location": loc,
            "characters": [chars[str(cid)] for cid in (msc.get("characters") or []) if str(cid) in chars],
        }
        ids = local["scene"].get("assets") or []
        local["asset_plan"] = [row for row in asset_plan_rows(master) or [] if row.get("id") in ids]
        local["nodes"] = [row for row in (master.get("route_graph") or {}).get("nodes", [])
                          if row.get("scene") == shot_id]
        doc["design"] = rc._artistic_text(local)
    return doc


def _enrich_drama_writing_context(root, doc, job_id):
    """Attach manuscript + adjacent full prompt texts/designs to drama writing context.

    Applied only in ``writing_context`` (not ``project_job``), so persisted
    ``task/generation/contexts/<JOB>.json`` execution contexts stay lean.
    """
    import json as _json
    root = Path(root)
    manuscript_rel = "task/director-manuscript.md"
    manuscript_path = root / manuscript_rel
    manuscript_exists = manuscript_path.is_file()
    manuscript_text = _read_text_file(root, manuscript_rel) if manuscript_exists else None
    doc["director_manuscript"] = {
        "path": manuscript_rel,
        "exists": manuscript_exists,
        "role": "sole artistic authority; read the whole file before writing this prompt",
    }
    if manuscript_text is not None:
        doc["director_manuscript"]["text"] = manuscript_text
    else:
        doc["director_manuscript"]["warning"] = "缺少 task/director-manuscript.md（非阻断提示）；上下文附现有分镜/计划设计与相邻提示词原文"

    master_blocks, master_warning = _master_prompt_blocks(root)
    if master_warning:
        doc.setdefault("context_warnings", []).append(master_warning)
    _attach_window_prompt_text(root, doc.get("context_refs"), master_blocks)

    plan_doc = None
    plan_path = root / SHOT_SOURCES["drama"][0]
    if plan_path.is_file():
        try:
            loaded = _json.loads(plan_path.read_text(encoding="utf-8-sig"))
            plan_doc = loaded if isinstance(loaded, dict) else None
        except (OSError, ValueError):
            plan_doc = None
    flat = []
    for scene in (plan_doc or {}).get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        for item in scene.get("jobs") or []:
            if isinstance(item, dict) and item.get("job_id"):
                flat.append((scene, item))
    ids = [str(item.get("job_id")) for _, item in flat]
    if job_id not in ids:
        return doc
    index = ids.index(job_id)
    refs_win = (doc.get("context_refs") or {}).get("window") or {}
    before = int(refs_win.get("active_before", DEFAULT_CONTEXT_WINDOW))
    after = int(refs_win.get("active_after", DEFAULT_CONTEXT_WINDOW))
    lo, hi = max(0, index - before), min(len(flat), index + after + 1)

    ordered_rows = (doc.get("context_refs") or {}).get("ordered_jobs") or []
    try:
        resolved_refs, _ = _resolved_reference_rows(root, "drama")
    except (OSError, ValueError, KeyError):
        resolved_refs = {}

    def neighbor_entry(i):
        scene, item = flat[i]
        jid = str(item.get("job_id"))
        prompt_rel = (ordered_rows[i].get("prompt_path")
                      if i < len(ordered_rows) and ordered_rows[i].get("prompt_path")
                      else f"prompts/job{i + 1:02d}.md")
        prompt_fact = _resolve_prompt_text(root, jid, prompt_rel, master_blocks)
        shots_all = [s for s in (scene.get("shots") or []) if isinstance(s, dict)]
        from build_drama_job_context import _job_shot_ids
        shot_ids = _job_shot_ids(item)
        if shot_ids:
            shot_rows = [s for s in shots_all if str(s.get("shot_id")) in shot_ids]
        else:
            shot_rows = shots_all
        scene_info = {k: scene[k] for k in (
            "scene_id", "location_asset_id", "location", "setting", "time_of_day",
            "atmosphere", "summary", "description", "visual_style") if k in scene}
        shot_designs = [dict(s) for s in shot_rows]
        shot_ids_set = {str(s.get("shot_id")) for s in shot_rows if s.get("shot_id")}
        scope_tokens = {jid, f"job:{jid}", str(scene.get("scene_id") or "")} | shot_ids_set
        entry = {
            "job_id": jid,
            "prompt_file": prompt_rel,
            "prompt_exists": prompt_fact["prompt_exists"],
            "prompt_readable": prompt_fact["prompt_readable"],
            "prompt_file_exists": prompt_fact.get("prompt_file_exists", False),
            "job": {k: v for k, v in item.items() if k != "timeline"},
            "scene": scene_info,
            "shot_designs": shot_designs,
            "reference_media": _reference_media_facts(
                root, jid, scope_tokens=scope_tokens | {jid}, route="drama",
                resolved=resolved_refs),
        }
        if prompt_fact.get("prompt_source"):
            entry["prompt_source"] = prompt_fact["prompt_source"]
        if prompt_fact.get("prompt_file_differs") is not None:
            entry["prompt_file_differs"] = prompt_fact["prompt_file_differs"]
        if prompt_fact.get("prompt_text") is not None:
            entry["prompt_text"] = prompt_fact["prompt_text"]
        return entry

    doc["neighbor_context"] = {
        "current": neighbor_entry(index),
        "previous": [neighbor_entry(i) for i in range(lo, index)],
        "next": [neighbor_entry(i) for i in range(index + 1, hi)],
    }
    cur_media = doc["neighbor_context"]["current"]["reference_media"]
    doc["reference_media"] = cur_media
    doc["music_facts"] = _music_facts(root)
    return doc


def _dance_whole_work(art, intent):
    """Keep distinct authored fields; omit only equal values at known equivalent keys."""
    fields = ("visual_thesis", "type_contract", "audience_experience", "core_emotion",
              "remembered_image", "development", "camera_language", "visual_motif",
              "music_dramaturgy", "choreographic_arc", "editing_grammar", "cinematic_grammar",
              "spatial_design", "performance_grammar", "sound_dramaturgy", "spine")
    out = {key: art[key] for key in fields if key in art and art[key] != intent.get(key)}
    if "visual_thesis" in out and out["visual_thesis"] == intent.get("creative_goal"):
        del out["visual_thesis"]
    if out:
        out["authority"] = "整片母稿高于局部派生。遇到冲突先核对用户锁定项和导演母稿，再修正受影响的镜头。"
    return out


def _dance_points(art, jobs, index):
    points = {}
    near = {j[k] for j in jobs[max(0, index - 1):index + 2] for k in ("id", "segment_id")}
    for key in ("high_points", "breathing_points", "fulcrum"):
        rows = [row for row in art.get(key) or [] if isinstance(row, dict)
                and str(row.get("job") or row.get("segment")) in near]
        if rows:
            points[key] = rows
    return points


def _dance_seams(art, decisions, jobs, index):
    """Resolve both sources at each actual cut, preferring Job over segment defaults."""
    def pick(rows, before, after):
        best = None
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            a, b = row.get("from"), row.get("to")
            if a not in (before["id"], before["segment_id"]) or b not in (after["id"], after["segment_id"]):
                continue
            rank = int(a != before["segment_id"]) + int(b != after["segment_id"])
            if rank == 0 and before["segment_id"] == after["segment_id"]:
                continue
            if best is None or rank >= best[0]:
                best = rank, row
        return best

    result = {}
    for side, i in (("previous", index - 1), ("next", index)):
        if not 0 <= i < len(jobs) - 1:
            continue
        before, after = jobs[i:i + 2]
        choices = pick(decisions.get("boundaries"), before, after)
        design = pick(art.get("boundary_intent"), before, after)
        if not (choices or design):
            continue
        rank, row = max(filter(None, (choices, design)), key=lambda hit: hit[0])
        seam = {"from": row["from"], "to": row["to"], "scope": ("segment", "mixed", "job")[rank]}
        for hit, keys in ((choices, ("transition", "addguide")), (design, ("audience_sees", "continuity_kind"))):
            if hit:
                seam.update({key: hit[1][key] for key in keys if key in hit[1]})
        result[side] = seam
    return result


def dance_direction(root, jobs, indices, intent=None):
    """Use one pair of mother documents for the requested writing or review scope."""
    from review_coverage import _json_doc
    if (Path(root).resolve() / "task/director-manuscript.md").is_file():
        # Once the sole artistic authority exists, legacy art-direction /
        # creative_decisions must not be injected as a parallel art voice.
        return {}
    art = _json_doc(root, "task/art-direction.json")
    decisions = _json_doc(root, "task/creative_decisions.json")
    art = art if isinstance(art, dict) else {}
    decisions = decisions if isinstance(decisions, dict) else {}
    result = {}
    for i in indices:
        whole = _dance_whole_work(art, intent) if intent is not None else {}
        whole.update(_dance_points(art, jobs, i))
        seams = _dance_seams(art, decisions, jobs, i)
        result[jobs[i]["prompt_file"]] = {**({"whole_work": whole} if whole else {}),
                                          **({"seams": seams} if seams else {})}
    return result


def _facing_shot(body, side):
    """Review-only facing excerpt. Writing context uses full prompt paths, never excerpts."""
    from h3_rules.syntax import parse_shots, shot_field_text
    field = shot_field_text(body or "")
    shots = parse_shots(field).shots
    if not shots:
        return None
    lines = field.splitlines()
    if side == "previous":
        text = "\n".join(lines[shots[-1].line - 1:]).strip()
        return text if len(text) <= 640 else "…" + text[-640:]
    text = "\n".join(lines[shots[0].line - 1:shots[1].line - 1 if len(shots) > 1 else None]).strip()
    return text if len(text) <= 640 else text[:640] + "…"


def dance_job_context(root, route, job_id, *, before=DEFAULT_CONTEXT_WINDOW,
                      after=DEFAULT_CONTEXT_WINDOW):
    """Read-only writing context. Manuscript-first full-text context for one Job."""
    import dance_jobs
    import director_intent
    import dance_singing
    import review_coverage as rc
    if route != "dance":
        raise ValueError("--job 适用于 dance；其他路线请用 --shot")
    root = Path(root).resolve()
    before = DEFAULT_CONTEXT_WINDOW if before is None else before
    after = DEFAULT_CONTEXT_WINDOW if after is None else after
    board = rc._json_doc(root, "task/storyboard.json")
    if not isinstance(board, dict):
        raise ValueError("无法读取 task/storyboard.json")
    jobs = dance_jobs.jobs_for_storyboard(board)
    index = next((i for i, j in enumerate(jobs) if j["id"] == job_id), None)
    if index is None:
        raise ValueError(f"Job not found: {job_id}")
    job = jobs[index]
    doc = shot_context(root, route, job=job)
    manuscript_rel = "task/director-manuscript.md"
    manuscript_path = root / manuscript_rel
    manuscript_exists = manuscript_path.is_file()
    manuscript_text = _read_text_file(root, manuscript_rel) if manuscript_exists else None
    doc["director_manuscript"] = {
        "path": manuscript_rel,
        "exists": manuscript_exists,
        "role": "sole artistic authority; read the whole file before writing this prompt",
    }
    if manuscript_text is not None:
        doc["director_manuscript"]["text"] = manuscript_text
    else:
        doc["director_manuscript"]["warning"] = "缺少 task/director-manuscript.md（非阻断提示）：先写整片导演母稿"
    brief = writing_brief(route, "prompts", excluded=doc["states"]["excluded"])
    if brief:
        doc["writing"] = brief
    composition_rel = "task/dance-composition.json"
    composition_path = root / composition_rel
    # Legacy choreography JSON is a compatibility source only when no manuscript exists.
    composition_exists = (not manuscript_exists) and composition_path.is_file()
    composition = (rc._json_doc(root, composition_rel) or {}) if composition_exists else {}
    if not isinstance(composition, dict):
        composition = {}
    lo, hi = max(0, index - before), min(len(jobs), index + after + 1)
    # Cover both the full requested window and phrase_neighbors' immediate sides.
    d_lo, d_hi = max(0, min(lo, index - 1)), min(len(jobs), max(hi, index + 2))
    designs = rc.dance_timed_design(root, jobs[d_lo:d_hi], composition)
    design = designs[job["prompt_file"]]
    import dance_reference_analysis as dra
    direction = dra.direction(root, jobs=jobs)
    for reason in direction["issues"]:
        doc["issues"].append(_issue("E_REFERENCE_DIRECTION", "task/reference-analysis.json", reason,
                                    "先按 mv-directing §1A 补足取舍，再写词。"))
    if job_id in direction["by_job"]:
        design["reference_direction"] = direction["by_job"][job_id]
    if ("dance_composition_segment" not in design and composition.get("segments")
            and board.get("schema") != "storyboard/v2"):
        doc["issues"].append(_issue("E_DANCE_COMPOSITION", composition_rel,
                                    f"未找到 {job['segment_id']} 的编舞", "核对段 ID 和编舞母稿。"))
    intent = dict(director_intent.resolve_for_project(root, route).get("intent") or {})
    if not intent:
        cd = dra.creative_direction(root)
        if cd.get("creative_mode"):
            intent["creative_mode"] = cd["creative_mode"]
        if cd.get("reference_inputs"):
            intent["reference_inputs"] = cd["reference_inputs"]
    intent.pop("performance_events", None)
    if direction.get("references"):
        intent = {**intent, "reference_inputs": [
            r for r in intent.get("reference_inputs", []) if r.get("source_type") != "video"]}
    audio = dance_singing.project(root, board, only=job["segment_index"])
    cues = [cue for cue in audio.get("cues", [])
            if cue["local"][0] < job["end"] and cue["local"][1] > job["start"]]
    questions = rc.dance_questions(job["shots"], singing=bool(cues),
                                   events=design.get("performance_events", ()))
    doc["performance_audio"] = {
        "policy": audio.get("policy"), "segment_cues": cues,
        "warnings": audio.get("warnings", []), "errors": audio.get("errors", []),
        "vocal_overlap": [row for row in audio.get("vocal_overlap", [])
                          if job["segment"]["shots"][row["shot"]-1]["id"] in job["shot_ids"]]}
    if "performance_events" in design:
        doc["performance_audio"]["events"] = design.pop("performance_events")
    for error in audio.get("errors", []):
        doc["issues"].append(_issue("E_DANCE_SINGING", "task/storyboard.json", error,
                                    "核对唱句时钟与分镜。"))
    groups = {}
    for sid in job["shot_ids"]:
        groups.update(shot_look(intent, job["segment_id"], sid).get("groups", {}))
    neighbors = dance_jobs.phrase_neighbors(jobs, designs, index)
    authority_specs = [
        {"role": "director_manuscript", "path": manuscript_rel},
        {"role": "storyboard", "path": "task/storyboard.json"},
    ]
    if manuscript_exists:
        for role, rel in (("creative_context", "task/creative_context.json"),
                          ("cuts_manifest", "task/cuts_manifest.json"),
                          ("music_analysis", "task/music-analysis.json")):
            if (root / rel).is_file():
                authority_specs.append({"role": role, "path": rel})
    else:
        for role, rel in (("choreography_master", composition_rel),
                          ("director_master", "task/art-direction.json"),
                          ("creative_context", "task/creative_context.json"),
                          ("cuts_manifest", "task/cuts_manifest.json"),
                          ("music_analysis", "task/music-analysis.json")):
            if (root / rel).is_file():
                authority_specs.append({"role": role, "path": rel})
    refs = context_ref_paths(
        root,
        [{
            "job_id": j["id"],
            "prompt_path": j["prompt_file"],
            "design_refs": (
                [f"task/storyboard.json#/segments/{j['segment_index'] - 1}"]
                if j.get("legacy_single_job") else
                [f"task/storyboard.json#/segments/{j['segment_index'] - 1}"
                 f"/jobs/{j['job_index'] - 1}"]
            ) + ([f"{composition_rel}#/segments/{j['segment_index'] - 1}"]
                 if composition_exists else []),
            "shot_ids": j.get("shot_ids") or [],
        } for j in jobs],
        job_id, before=before, after=after,
        authorities=authority_specs, include_text=True,
    )
    doc["context_refs"] = refs
    if refs.get("master_read_warning"):
        doc.setdefault("context_warnings", []).append(refs["master_read_warning"])
    master_blocks, _ = _master_prompt_blocks(root)
    try:
        resolved_refs, ref_errors = _resolved_reference_rows(root, "dance", jobs=jobs)
    except (OSError, ValueError, KeyError):
        resolved_refs, ref_errors = {}, []
    adjacent = {"previous": [], "next": []}
    for side, indices in (("previous", range(lo, index)), ("next", range(index + 1, hi))):
        for i in indices:
            j = jobs[i]
            pf = j["prompt_file"]
            prompt_fact = _resolve_prompt_text(root, j["id"], pf, master_blocks)
            neighbor_design = dict(designs[pf])
            # Audio performance events stay local to each Job's own clock
            # (same projection as current Job's design -> performance_audio).
            neighbor_design.pop("performance_events", None)
            row = {
                "job_id": j["id"],
                "prompt_file": pf,
                "prompt_exists": prompt_fact["prompt_exists"],
                "prompt_readable": prompt_fact["prompt_readable"],
                "prompt_file_exists": prompt_fact.get("prompt_file_exists", False),
                "design": neighbor_design,
                "reference_media": _reference_media_facts(
                    root, j["id"],
                    scope_tokens={j["id"], j["segment_id"], *(j.get("shot_ids") or [])},
                    route="dance", resolved=resolved_refs),
            }
            if prompt_fact.get("prompt_source"):
                row["prompt_source"] = prompt_fact["prompt_source"]
            if prompt_fact.get("prompt_file_differs") is not None:
                row["prompt_file_differs"] = prompt_fact["prompt_file_differs"]
            if prompt_fact.get("prompt_text") is not None:
                row["prompt_text"] = prompt_fact["prompt_text"]
            adjacent[side].append(row)
    doc["adjacent_prompts"] = adjacent
    doc["reference_media"] = _reference_media_facts(
        root, job["id"], scope_tokens={job["id"], job["segment_id"], *(job.get("shot_ids") or [])},
        route="dance", resolved=resolved_refs)
    doc["music_facts"] = _music_facts(
        root, segment_id=job.get("segment_id"), start=job.get("start"), end=job.get("end"))
    direction_view = dance_direction(root, jobs, [index], intent).get(job["prompt_file"], {})
    doc["job"] = rc._artistic_text({
        **{k: job[k] for k in ("id", "prompt_file", "segment_id", "start", "end", "seconds")},
        "director_intent": intent, **direction_view,
        "look_groups": groups, "design": design, "neighbors": neighbors,
        "questions": questions, "shot_direction": rc.shot_direction(route),
    })
    slots_by_prompt, errors = rc.dance_reference_preview(
        root, jobs, resolved=resolved_refs, errors=ref_errors)
    if job["prompt_file"] in slots_by_prompt:
        local = doc["job"]["design"]
        if errors:
            local["reference_status"] = "UNRESOLVED"
        for error in errors:
            doc["issues"].append(_issue("E_REFERENCE_PLAN", "task/reference-map.json", error,
                                        "核对引用范围和继承关系。"))
        slots = slots_by_prompt[job["prompt_file"]]
        local["reference_preview"] = rc._artistic_text(slots)
        doc["reference_note"] = ("reference_preview 仅是设计声明，不等于实际绑定；真实模型输入以构建生成的 "
                                 "reference-resolution.json 与执行记录为准，成片是否接上须看片验证。")
        assets = rc._json_doc(root, "assets/manifest.json") or {}
        drawings = {a.get("asset_id") for a in assets.get("assets", [])
                    if isinstance(a, dict) and a.get("kind") == "storyboard_lineart" and a.get("asset_id")}
        if any(slot.get("asset_id") in drawings for slot in slots):
            doc["lineart"] = chapter_source({"path": "skills/storyboard-lineart/SKILL.md",
                                             "locator": "## H3 输入：显式选择才绑定"}, include_text=True)
            if not doc["lineart"].get("text"):
                raise ValueError("无法定位线稿提示词来源，请核对 Skill 安装版本")
    return doc


def shot_look(intent, container_id, shot_id):
    """Keep a whole-work Look and only the groups owning this timeline shot."""
    brief = (intent or {}).get("style_brief")
    if not isinstance(brief, dict):
        return {"look": brief} if brief else {}
    groups = brief.get("shot_groups") or []
    return {"look": {k: v for k, v in brief.items() if k != "shot_groups"},
            "groups": {str(i): group for i, group in enumerate(groups)
                       if isinstance(group, dict) and group.get("container_id") == container_id
                       and isinstance(group.get("shots"), list) and shot_id in group["shots"]}}


def direction_scope(root, route, intent, *, scene_id=None, shot_ids=None, context=None):
    """Project existing source locations and authorized knowledge, never a second clock."""
    ctx = context if context is not None else shot_context(root, route)
    rows, modules, groups = [], {}, {}
    for shot in ctx["shots"]:
        sid, cid = shot["shot_id"], shot["container_id"]
        if ((scene_id is not None and cid != scene_id)
                or (shot_ids is not None and sid not in shot_ids)):
            continue
        row = {k: shot[k] for k in ("container_id", "shot_id", "source", "start", "end", "fields")}
        selected = shot_look(intent, cid, sid).get("groups", {})
        row["groups"] = [int(i) for i in selected]
        groups.update(selected)
        row["knowledge"] = []
        for entry in shot["injected"]:
            eid = entry["id"]
            row["knowledge"].append(eid)
            if eid not in modules:
                files = entry["files"]
                modules[eid] = {"authority": entry["authority"], "evidence": entry["evidence"],
                                "requires": entry["requires"], "files": files}
        rows.append(row)
    return {"shots": rows, "modules": modules,
            "groups": groups,
            "issues": ctx["issues"]}


def linked_skill_names(contract=None, repo=REPO) -> set[str]:
    """Skill cards that have at least one route/stage/on-demand entry."""
    doc = _contract(contract)
    names: set[str] = set()

    def scan(value):
        if isinstance(value, str):
            match = re.fullmatch(r"skills/([^/]+)/SKILL\.md", value.strip())
            if match:
                names.add(match.group(1))
        elif isinstance(value, dict):
            for item in value.values():
                scan(item)
        elif isinstance(value, list):
            for item in value:
                scan(item)

    scan(doc)
    for spec in (progressive(doc).get("standalone_routes") or {}).values():
        if isinstance(spec, dict) and isinstance(spec.get("skill"), str):
            names.add(spec["skill"])
    units_path = Path(repo) / "core/quality/route-units.json"
    if units_path.is_file():
        try:
            units = json.loads(units_path.read_text(encoding="utf-8-sig"))
            for unit in (units.get("routes") or {}).values():
                for name in (unit.get("skills") or []) if isinstance(unit, dict) else []:
                    if isinstance(name, str):
                        names.add(name)
        except (OSError, ValueError):
            pass
    return names


def unlinked_skills(contract=None, repo=REPO) -> list[str]:
    linked = linked_skill_names(contract, repo)
    skills_dir = Path(repo) / "skills"
    present = sorted(p.parent.name for p in skills_dir.glob("*/SKILL.md"))
    return [name for name in present if name not in linked]


def _event_requirement_issues(root, route: str, res: dict, contract=None) -> list[dict]:
    """Verify explicit user demands and event references, independent of reading choices."""
    if route != "drama":
        return []
    rel = "task/drama/drama-plan.json"
    path = Path(root) / rel
    if not path.is_file():
        return []
    try:
        plan = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    scenes = plan.get("scenes") if isinstance(plan, dict) else None
    if not isinstance(scenes, list):
        return []
    rules = progressive(contract).get("drama_direction") or {}
    by_track = {rule.get("track"): eid for eid, rule in rules.items()
                if isinstance(rule, dict) and rule.get("track")}
    out = []
    demands = res.get("action_requirements", [])
    covered = set()
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        sid = scene.get("scene_id") or scene.get("id") or f"scene-{index + 1}"
        for field, eid in by_track.items():
            if not eid or not scene.get(field):
                continue
            for shot in scene.get("shots") or []:
                if not isinstance(shot, dict):
                    continue
                for event in _shot_events(scene, field, shot):
                    matched, unknown = _event_requirements(demands, field, event)
                    covered.update(matched)
                    if unknown:
                        out.append(_issue(
                            "E_DRAMA_EVENT_REQUIREMENT_REF", rel,
                            f"{sid}/{event['event_id']} 引用未知或不同类型的要求 {sorted(unknown)}。",
                            f"对照 {POLICY_REL} 修正 {field} 的 requirement_refs。"))
    for demand in demands:
        field = demand["track"]
        if demand["requirement_id"] not in covered:
            out.append(_issue(
                "E_DRAMA_REQUIRED_EVENT_MISSING", rel,
                f"用户要求 {demand['requirement_id']} ({demand['kind']}) 缺少与镜头时间相交的 scenes[].{field}。",
                f"对照 {POLICY_REL} 的原句与 {demand['id']}，在对应场景编排 {field}，多项同类要求用事件 requirement_refs 区分。"))
    return out


def check_project(root, route: str, contract=None) -> list[dict]:
    res = resolve(route, root=root, contract=contract)
    ctx = shot_context(root, route, contract=contract, res=res)
    out, seen = [], set()
    for issue in (list(res.get("issues") or []) + list(ctx.get("issues") or [])
                  + _event_requirement_issues(root, route, res, contract)):
        key = (issue.get("code"), issue.get("path"), issue.get("reason"))
        if key not in seen:
            seen.add(key)
            out.append(issue)
    return out


def check_repo(contract=None) -> list[dict]:
    """Deterministic repo-level checks (index exists, registry valid, L3 never required)."""
    doc = _contract(contract)
    prog = doc.get("progressive", {})
    arch = prog.get("knowledge_architecture") or {}
    ents = prog.get("knowledge_entries") or {}
    issues: list[dict] = []

    try:
        for name in set(VALID_ROUTES).union(prog["writing_briefs"]["routes"]):
            if not writing_brief(name, "prompts", contract=doc):
                raise ValueError(f"{name} 缺少业务写作指引")
        writing_brief("drama", "final", contract=doc)
    except (KeyError, ValueError, IndexError, OSError) as exc:
        issues.append(_issue("E_KNOWLEDGE_ARCHITECTURE_INVALID", CONTRACT_REL, f"writing_briefs: {exc}"))
    for eid, rule in prog.get("drama_direction", {}).items():
        if not all(_drama_chapter(ents, eid, rule, design=design).get("text")
                   for design in ([False, True] if rule.get("design") else [False])):
            issues.append(_issue("E_KNOWLEDGE_ARCHITECTURE_INVALID", CONTRACT_REL,
                                 f"drama_direction.{eid} 需唯一、可读的章节"))
    for layer in ("L0", "L1", "L2", "L3"):
        if layer not in (arch.get("layers") or {}):
            issues.append(_issue("E_KNOWLEDGE_ARCHITECTURE_INVALID", CONTRACT_REL,
                                 f"knowledge_architecture.layers 缺少 {layer}"))
    for state in ("required", "selected", "available", "excluded"):
        if state not in (arch.get("states") or {}):
            issues.append(_issue("E_KNOWLEDGE_ARCHITECTURE_INVALID", CONTRACT_REL,
                                 f"knowledge_architecture.states 缺少 {state}"))
    if len(arch.get("precedence") or []) != 6:
        issues.append(_issue("E_KNOWLEDGE_ARCHITECTURE_INVALID", CONTRACT_REL,
                             "knowledge_architecture.precedence 必须完整声明 6 级优先级"))
    for rel in [INDEX_REL, "references/style-packs/INDEX.md",
                "references/source-library/INDEX.md",
                "references/film-directing-knowledge/README.md"]:
        if not (REPO / rel).is_file():
            issues.append(_issue("E_KNOWLEDGE_INDEX_MISSING", rel,
                                 f"知识索引入口不存在：{rel}",
                                 "恢复该索引文件（只列能力/条件/文件入口，不展开正文）。"))
    index_text = (REPO / INDEX_REL).read_text(encoding="utf-8") if (REPO / INDEX_REL).is_file() else ""
    style_index = ((REPO / "references/style-packs/INDEX.md").read_text(encoding="utf-8")
                   if (REPO / "references/style-packs/INDEX.md").is_file() else "")
    source_index = ((REPO / "references/source-library/INDEX.md").read_text(encoding="utf-8")
                    if (REPO / "references/source-library/INDEX.md").is_file() else "")

    l3_files: set[str] = set()
    covered_files: set[str] = set()
    for eid, entry in ents.items():
        if not isinstance(entry, dict):
            issues.append(_issue("E_KNOWLEDGE_ENTRY_INVALID", CONTRACT_REL, f"{eid}: 条目必须是对象"))
            continue
        for key in ("layer", "title", "capability", "load_when", "exclude_when", "routes", "status", "paths", "requires"):
            if key not in entry:
                issues.append(_issue("E_KNOWLEDGE_ENTRY_INVALID", CONTRACT_REL,
                                     f"{eid}: 缺少字段 {key}"))
        layer = entry.get("layer")
        if layer not in ("L1", "L2", "L3"):
            issues.append(_issue("E_KNOWLEDGE_ENTRY_INVALID", CONTRACT_REL,
                                 f"{eid}: layer 必须是 L1/L2/L3（L0 核心执行层固定）"))
        if layer in ("L2", "L3") and (not entry.get("load_when") or not entry.get("exclude_when")):
            issues.append(_issue("E_KNOWLEDGE_ENTRY_INVALID", CONTRACT_REL,
                                 f"{eid}: L2/L3 必须写清 load_when 与 exclude_when"))
        if entry.get("style") and layer != "L3":
            issues.append(_issue("E_KNOWLEDGE_ENTRY_INVALID", CONTRACT_REL,
                                 f"{eid}: 风格知识必须归入 L3"))
        routes = entry.get("routes") or []
        for r in routes:
            if r not in VALID_ROUTES:
                issues.append(_issue("E_KNOWLEDGE_ENTRY_INVALID", CONTRACT_REL,
                                     f"{eid}: 未知路由 {r}"))
        status = entry.get("status", "packaged")
        if status not in ("packaged", "planned", "not_packaged"):
            issues.append(_issue("E_KNOWLEDGE_ENTRY_INVALID", CONTRACT_REL,
                                 f"{eid}: status 必须是 packaged/planned/not_packaged"))
        paths = entry_paths(entry)
        if status == "packaged" and not paths:
            issues.append(_issue("E_KNOWLEDGE_ENTRY_INVALID", CONTRACT_REL,
                                 f"{eid}: packaged 条目必须至少有一个文件入口"))
        for rel in paths:
            covered_files.add(rel)
            if status == "packaged" and not (REPO / rel).is_file():
                issues.append(_issue("E_KNOWLEDGE_FILE_MISSING", rel,
                                     f"{eid}: 知识文件不存在：{rel}"))
            if layer == "L3":
                l3_files.add(rel)
        for req in entry.get("requires") or []:
            if req not in ents:
                issues.append(_issue("E_KNOWLEDGE_DEP_UNRESOLVED", CONTRACT_REL,
                                     f"{eid}: requires 指向不存在的条目 {req}"))
            elif status == "packaged" and (ents[req].get("status", "packaged") != "packaged"):
                issues.append(_issue("E_KNOWLEDGE_DEP_UNRESOLVED", CONTRACT_REL,
                                     f"{eid}: 依赖的 {req} 尚未随包提供"))
        if index_text and eid not in index_text:
            issues.append(_issue("E_KNOWLEDGE_INDEX_INCOMPLETE", INDEX_REL,
                                 f"总索引未登记知识 ID：{eid}"))
        if layer == "L3":
            for rel in paths:
                target = style_index if rel.startswith("references/style-packs/") else (
                    source_index if rel.startswith("references/source-library/") else index_text)
                if target and Path(rel).name not in target:
                    issues.append(_issue("E_KNOWLEDGE_INDEX_INCOMPLETE",
                                         "references/style-packs/INDEX.md" if rel.startswith("references/style-packs/")
                                         else "references/source-library/INDEX.md",
                                         f"分索引未登记文件入口：{rel}（{eid}）"))

    # Creative relation edges (`related`) are hand-authored pointers, checked statically here
    # so broken IDs, L3 leaks, incompatible route links or bad chapter locators fail before shipping.
    for eid, entry in ents.items():
        rel = entry.get("related")
        if rel is None:
            continue
        if not isinstance(rel, dict) or not set(rel) <= set(RELATION_KINDS):
            issues.append(_issue("E_KNOWLEDGE_RELATED_INVALID", CONTRACT_REL,
                                 f"{eid}: related 必须是只含 {list(RELATION_KINDS)} 键的对象",
                                 "只使用四种关系键，其他语义写进 note。"))
            continue
        src_routes = set(entry.get("routes") or [])
        for rkind, items in rel.items():
            if not isinstance(items, list) or not items:
                issues.append(_issue("E_KNOWLEDGE_RELATED_INVALID", CONTRACT_REL,
                                     f"{eid}.{rkind}: 存在时必须是非空列表",
                                     "不需要该关系键时省略该键，不写空数组。"))
                continue
            for spec in items:
                try:
                    kind_t, val = _norm_rel_spec(spec)
                except ValueError as exc:
                    issues.append(_issue("E_KNOWLEDGE_RELATED_INVALID", CONTRACT_REL,
                                         f"{eid}.{rkind}: {exc}", "改用合法目标结构。"))
                    continue
                if kind_t == "id":
                    tid = val["id"]
                    if tid not in ents or tid == eid:
                        issues.append(_issue("E_KNOWLEDGE_RELATED_INVALID", CONTRACT_REL,
                                             f"{eid}.{rkind}: 目标 {tid} 不存在或指向自身",
                                             "修正为已登记的其他知识 ID。"))
                        continue
                    tgt = ents[tid]
                    if tgt.get("layer") == "L3" or tgt.get("status", "packaged") != "packaged":
                        issues.append(_issue("E_KNOWLEDGE_RELATED_INVALID", CONTRACT_REL,
                                             f"{eid}.{rkind}: 目标 {tid} 是 L3 隔离条目或未随包提供",
                                             "关系图只链 L1/L2 通用创作知识；案例或风格由导演显式选择。"))
                    tr = set(tgt.get("routes") or [])
                    if src_routes and tr and not (src_routes & tr):
                        issues.append(_issue("E_KNOWLEDGE_RELATED_INVALID", CONTRACT_REL,
                                             f"{eid}.{rkind}: 目标 {tid} 与来源路线无交集",
                                             "改为目标路线兼容的知识或精确章节指针。"))
                else:
                    rel_path, loc = val["path"], val["locator"]
                    p = Path(rel_path)
                    target = (REPO / p).resolve()
                    if p.is_absolute() or ".." in p.parts or not target.is_relative_to(REPO.resolve()) \
                            or not target.is_file() or rel_path in l3_files:
                        issues.append(_issue("E_KNOWLEDGE_RELATED_INVALID", CONTRACT_REL,
                                             f"{eid}.{rkind}: 章节路径无效或属于 L3 隔离文件：{rel_path}",
                                             "改用真实非 L3 文件的仓库相对路径。"))
                        continue
                    owners = entries_for_path(rel_path, doc)
                    if owners:
                        routes_sets = [set(ents[o].get("routes") or []) for o in owners]
                        if src_routes and all(rs and not (src_routes & rs) for rs in routes_sets):
                            issues.append(_issue("E_KNOWLEDGE_RELATED_INVALID", CONTRACT_REL,
                                                 f"{eid}.{rkind}: 章节 {rel_path} 所属条目与来源路线不兼容",
                                                 "改为当前路线兼容章节。"))
                    resolved_ch = chapter_source({"path": rel_path, "locator": loc})
                    if resolved_ch.get("status") == "locator_unresolved" or not resolved_ch.get("sha256"):
                        issues.append(_issue("E_KNOWLEDGE_RELATED_INVALID", CONTRACT_REL,
                                             f"{eid}.{rkind}: locator 未精确命中章节：{rel_path} -> {loc}",
                                             "用 knowledge chapter --path 查看精确标题后修正 locator。"))

    # Libraries and shared sources must be covered by the registry and layer metadata.
    libs = prog.get("knowledge_libraries") or {}
    default_files: set[str] = set()
    for name, lib in libs.items():
        files = list(lib.get("files") or [])
        for rel in files:
            covered_files.add(rel)
            if not (REPO / rel).is_file():
                issues.append(_issue("E_KNOWLEDGE_FILE_MISSING", rel,
                                     f"knowledge_libraries.{name} 文件不存在：{rel}"))
        if lib.get("default_navigation", True):
            default_files.update(files)
        elif not lib.get("layer"):
            issues.append(_issue("E_KNOWLEDGE_ENTRY_INVALID", CONTRACT_REL,
                                 f"knowledge_libraries.{name} 需要声明 layer"))
    for row in prog.get("knowledge_sources_shared") or []:
        rel = row.get("path")
        if not rel:
            continue
        covered_files.add(rel)
        if not (REPO / rel).is_file():
            issues.append(_issue("E_KNOWLEDGE_FILE_MISSING", rel,
                                 f"knowledge_sources_shared 文件不存在：{rel}"))
        if row.get("layer") == "L3":
            l3_files.add(rel)
    for rel in sorted(covered_files):
        if not entries_for_path(rel, doc):
            issues.append(_issue("E_KNOWLEDGE_UNREGISTERED_FILE", rel,
                                 f"知识文件未登记到 knowledge_entries：{rel}"))
    for rel in sorted(l3_files & default_files):
        issues.append(_issue("E_STYLE_DEFAULT_NAVIGATION", rel,
                             f"L3 风格/案例知识被放入默认导航：{rel}",
                             "从默认导航库移除，改为显式选择后检索。"))
    for name in unlinked_skills(doc):
        issues.append(_issue("E_SKILL_UNLINKED", f"skills/{name}/SKILL.md",
                             f"Skill 未关联任何路线/阶段/按需入口：skills/{name}/SKILL.md",
                             "在 route-reading-contract 或 route-units 中登记该 Skill 的路线/阶段/按需入口；不允许孤立或跳过。"))

    # L3/style files must never appear in route-required reading surfaces.
    named_required = set()
    for route_name, route_doc in (doc.get("routes") or {}).items():
        for item in route_doc.get("files") or []:
            if isinstance(item, dict) and item.get("path"):
                named_required.add((route_name, item["path"], "routes[].files"))
    for stage, paths in (prog.get("stages") or {}).items():
        for rel in paths or []:
            named_required.add(("all", rel, f"stages.{stage}"))
    for key in ("on_demand",):
        for rel in prog.get(key) or []:
            named_required.add(("all", rel, key))
    for rel in (prog.get("lookup_only") or {}):
        named_required.add(("all", rel, "lookup_only"))
    for parent, rows in (prog.get("detail_sources") or {}).items():
        for row in rows or []:
            if isinstance(row, dict) and row.get("path"):
                named_required.add(("detail", row["path"], f"detail_sources[{parent}]"))
    for scope, rel, where in sorted(named_required):
        if rel in l3_files:
            issues.append(_issue("E_STYLE_LISTED_REQUIRED", rel,
                                 f"L3 风格/案例知识被登记为路线必读/默认读取：{where} ({scope})",
                                 "从必读清单移除；改为项目 knowledge_policy.select 显式选择。"))
    import knowledge_semantic as ks
    issues.extend(ks.check_semantic_config(contract=doc))
    return issues

# Admission checks concern shipped instructions and routing facts, never artistic prose.
_HISTORY = re.compile(r"实锤|在途重构|不拦不轮回|旧全文回执|v1 保留全部|v1 视频路线|\bBatch [A-Z]\b|本轮不授权|"
                      r"20\d\d-\d\d-\d\d (?:修复|实测|用户纠正)|\bP[0-9]-[A-Z]\b")
_COMMAND = re.compile(r"(?<![\w./-])(?:h3av|scripts/h3av\.py)\s+([a-z][a-z0-9-]*)\b(?:\s+([a-z][a-z0-9-]*)\b)?")
_LINK = re.compile(r"\]\(([^)\s]+)\)")


def _md_anchor_slugs(text):
    slugs = set()
    for line in text.splitlines():
        m = re.match(r"^#{1,6}\s+(.*)$", line)
        if not m:
            continue
        h = re.sub(r"[`*_]", "", m.group(1)).strip().lower()
        h = re.sub(r"[^\w\u4e00-\u9fff\s\-]", "", h)
        h = re.sub(r"\s+", "-", h.strip())
        slugs.add(h)
        slugs.add(h.replace("-", ""))
    return slugs


def _anchor_exists(path, anchor):
    from urllib.parse import unquote
    key = unquote(anchor).strip().lower()
    if not key:
        return True
    try:
        slugs = _md_anchor_slugs(path.read_text(encoding="utf-8-sig", errors="replace"))
    except OSError:
        return True
    return key in slugs or key.replace("-", "") in slugs


def runtime_text_issues(rel, text, commands, repo=REPO, subcommands=None):
    result = []
    for n, line in enumerate(text.splitlines(), 1):
        def report(code, reason, action):
            result.append(_issue(code, rel, f"L{n} {reason}", action))
        if _HISTORY.search(line):
            report("E_RUNTIME_HISTORY", "开发过程标记进入运行指令", "提炼现行规则，开发证据放入 reports 或提交记录")
        for command, sub in _COMMAND.findall(line):
            if command not in commands:
                report("E_RUNTIME_COMMAND", command, "对照 h3av --help 核实命令注册")
            elif sub and subcommands and command in subcommands and sub not in subcommands[command]:
                report("E_RUNTIME_SUBCOMMAND", f"{command} {sub}", "对照 h3av <命令> --help 核实子命令")
        for link in _LINK.findall(line):
            if link.startswith(("http://", "https://", "mailto:", "skill://", "file://")):
                continue
            path_part, _, anchor = link.partition("#")
            if not path_part:
                continue
            path = (repo / rel).parent / path_part
            if not path.resolve().is_relative_to(repo.resolve()) or not path.exists():
                report("E_RUNTIME_LINK", path_part, "使用相对当前文档的有效链接")
                continue
            if anchor and path.is_file() and path.suffix.lower() == ".md" and not _anchor_exists(path, anchor):
                report("E_RUNTIME_ANCHOR", link, "修正锚点以匹配目标文档当前标题")
    return result


def check_admission(commands, subcommands=None):
    """Use actual CLI registrations, DICI paths and the effective reading plans."""
    import capability_engine as ce
    import reading_receipt as rr
    catalog = ce.load_catalog()
    issues = [_issue("E_RUNTIME_CATALOG", "core/abstraction/capability-catalog.json", warning,
                     "修正 DICI 注册或实现路径") for warning in ce.validate_catalog(catalog, REPO)]
    skills = {s["id"]: s for s in catalog["skills"]}
    files = set(REPO.glob("*.md"))
    files.update((REPO / "skills").rglob("*.md"))
    files.update((REPO / "core/quality").glob("*.md"))
    files.update((REPO / "references").glob("*.md"))
    costs = {}
    paragraphs = {}
    for path in sorted(files):
        rel = path.relative_to(REPO).as_posix()
        text = path.read_text(encoding="utf-8-sig")
        if path.name == "SKILL.md" and path.parent != REPO:
            if skills.get(path.parent.name, {}).get("path") != rel:
                issues.append(_issue("E_RUNTIME_SKILL", rel, "未注册专业入口", "复用已有模块或在 DICI 登记"))
        if path.name == "SKILL.md" or path.parent == REPO:
            costs[rel] = len(text)
        if path.name == "SKILL.md" or path.name in {"IMAGE_GEN.md", "AGENT_ROUTE_GUIDE.md"}:
            for paragraph in text.split("\n\n"):
                paragraph = paragraph.strip()
                if len(paragraph) >= 120:
                    paragraphs.setdefault(paragraph, set()).add(rel)
        issues.extend(runtime_text_issues(rel, text, commands, subcommands=subcommands))
    routes = json.loads((REPO / "core/quality/route-units.json").read_text(encoding="utf8"))["routes"]
    stage_chars = {}
    for route, unit in routes.items():
        director = unit.get("director")
        owners = [s for s in unit["skills"] if skills.get(s, {}).get("type") == "director"]
        if not director or owners != [director]:
            issues.append(_issue("E_RUNTIME_DIRECTOR", "core/quality/route-units.json",
                                 f"{route}: {owners}", "为路线绑定唯一已注册业务导演"))
    with tempfile.TemporaryDirectory() as empty:
        for route in rr.load_contract()["routes"]:
            stage_chars[route] = _route_costs(rr, Path(empty), route, skills, issues)
    # Exact repetition is an editorial lead only. Shared safety reminders can be intentional.
    return issues, {"entry_chars": costs, "default_stage_chars": stage_chars,
                    "repeated_passages": [sorted(paths) for paths in paragraphs.values() if len(paths) > 1]}


def _route_costs(rr, root, route, skills, issues):
    costs = {}
    for stage in rr.STAGES:
        # No local project configuration participates in the default reading budget.
        plan = rr.reading_plan(root, route, stage)
        current = {row["path"] for row in plan["current"]}
        if stage == "design":
            cards = {p for p in current if p.endswith("/SKILL.md")}
            expected = skills.get(plan["director"], {}).get("path")
            if cards != {expected}:
                issues.append(_issue("E_RUNTIME_DESIGN", CONTRACT_REL, f"{route}: {sorted(cards)}",
                                     "设计阶段只默认加载业务导演，专业卡按需查阅并绑定来源"))
        size = 0
        for row in plan["current"] + plan["on_demand"]:
            rel = row["path"]
            source = (REPO / rel).resolve()
            if (not source.is_relative_to(REPO) or not source.is_file()
                    or rel.split("/")[0] in {"reports", "audit", "research-archive", "tests"}):
                issues.append(_issue("E_RUNTIME_SOURCE", rel, f"{route}/{stage}", "修正运行来源或改用专业知识原文"))
            elif rel in current:
                size += len(source.read_text(encoding="utf-8-sig"))
        costs[stage] = size
    return costs
