#!/usr/bin/env python3
"""Storyboard continuity: one visual dependency graph for every preview still.

Shared by templates/build.py (compile-time validation) and tools/storyboard_preview.py
(scheduling, invalidation, receipts). Pure data functions: no I/O, no engine, no CLI.

A node is one still: (job, shot, moment). Its key is the packet stem — ``S01-shot02`` for a
Shot's single still, ``S01-shot02-action-M01`` for a declared action moment. Edges come only
from director declarations:

* same-Shot action moments: ``action_previsualization.moments[].depends_on[{moment_id, inherit}]``
* cross-Shot / cross-Job:   ``scenes[].visual_dependencies[{shot, depends_on[{source, inherit}]}]
  and ``moments[].visual_depends_on[{source, inherit}]`` (compiled sources carry job_id/shot/moment).

An upstream still contributes only the listed inherit dimensions. Permanent identity, costume and
scene authority come from the Job's own references every time and are never inherited from a still.
"""
from __future__ import annotations

import hashlib
import heapq
import json
import re

ACTION_PREFIX = "action:"
# Same six dimensions as ACTION_MOMENT_INHERIT in templates/build.py; a test pins them together.
INHERIT_DIMS = ("pose", "blocking", "equipment", "damage", "environment", "camera")
# Lasting dimensions describe state that holds until the director's timeline changes it.
PERSISTENT_DIMS = ("damage", "equipment", "environment")
# Instant dimensions describe one instant and never reach a later node by default.
INSTANT_DIMS = ("pose", "blocking", "camera")
# A still from another Scene lends only these; lasting state crosses Scenes through the state
# timeline and state assets, never through an upstream still.
CROSS_SCENE_DIMS = ("pose", "camera")
COMPILER_VERSION = "storyboard-continuity/1"
EPS = 1e-6
_SAFE_ID = re.compile(r"[A-Za-z0-9._-]+")


class ContinuityDependencyError(ValueError):
    """A declared dependency cannot be resolved into a valid edge."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def safe_id(value):
    value = str(value)
    if not _SAFE_ID.fullmatch(value) or value in (".", ".."):
        raise ContinuityDependencyError("E_VISUAL_DEPENDENCY_UNKNOWN", f"节点 id 非法：{value!r}")
    return value


def is_action_moment(moment):
    return isinstance(moment, str) and moment.startswith(ACTION_PREFIX)


def action_moment_id(moment):
    return moment[len(ACTION_PREFIX):] if is_action_moment(moment) else None


def node_key(job, shot, moment=None):
    """Same key as storyboard_preview._key (the packet stem)."""
    base = f"{safe_id(job)}-shot{int(shot):02d}"
    return f"{base}-action-{safe_id(action_moment_id(moment))}" if is_action_moment(moment) else base


def _time(value):
    try:
        return float(value) if value is not None and not isinstance(value, bool) else None
    except (TypeError, ValueError):
        return None


def shot_numbers(scene, explicit=None):
    """Shot numbers one Job carries: an explicit list wins, else scenes[].shots, else a single Shot."""
    if explicit is not None:
        return sorted({int(n) for n in explicit})
    try:
        count = int(scene.get("shots")) if scene.get("shots") is not None else 1
    except (TypeError, ValueError):
        count = 1
    return list(range(1, max(1, count) + 1))


def shot_moments(scene, shot):
    """Compiled action-moment rows of one Shot, by Scene clock then id."""
    ap = scene.get("action_previsualization")
    if not isinstance(ap, dict):
        return []
    status = ap.get("status")
    if status is None:
        legacy = ap.get("required")
        if legacy is True:
            status = "required"
        elif legacy is False:
            return []
        elif ap.get("moments"):
            raise ValueError(f"{scene.get('id')}: action_previsualization missing status")
        else:
            return []
    if status == "not_required":
        return []
    if status == "unresolved":
        raise ValueError(f"{scene.get('id')}: action_previsualization status is unresolved")
    if status != "required":
        raise ValueError(f"{scene.get('id')}: invalid action_previsualization status {status!r}")
    rows = ap.get("moments") or []
    out = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        try:
            shot_no = int(row.get("shot") or 1)
        except (TypeError, ValueError):
            continue
        if shot_no == int(shot):
            out.append(row)
    return sorted(out, key=lambda r: (_time(r.get("scene_time")) or 0.0, str(r["id"])))


def is_entry_node(node):
    """A Shot's entry node: its single still, or its earliest declared action moment."""
    if node["kind"] != "action":
        return True
    moments = shot_moments(node["_scene"], node["shot"])
    return bool(moments) and str(moments[0]["id"]) == action_moment_id(node["moment"])


def collect_nodes(scenes, shot_counts=None):
    """Every still the project requires, in editorial order (Job order, Shot, then Scene clock)."""
    nodes = []
    for scene in scenes or []:
        if not isinstance(scene, dict) or scene.get("id") is None:
            continue
        job = str(scene["id"])
        for shot in shot_numbers(scene, (shot_counts or {}).get(job)):
            moments = shot_moments(scene, shot)
            if moments:
                for row in moments:
                    moment = ACTION_PREFIX + str(row["id"])
                    nodes.append({"key": node_key(job, shot, moment), "job": job, "shot": int(shot),
                                  "moment": moment, "kind": "action",
                                  "scene_time": _time(row.get("scene_time")), "_scene": scene})
            else:
                nodes.append({"key": node_key(job, shot), "job": job, "shot": int(shot),
                              "moment": None, "kind": "shot", "scene_time": None, "_scene": scene})
    for index, node in enumerate(nodes):
        node["order"] = index
    return nodes


def declared_dependencies(node):
    """Dependencies declared for one node, unresolved.

    kind: ``action`` (same-Shot moment, ordering reference of the action DAG) or ``visual``
    (cross-Shot / cross-Job). via: ``moment`` or ``shot`` (a Shot-level declaration).
    """
    scene = node["_scene"]
    out = []
    if node["kind"] == "action":
        row = next((r for r in shot_moments(scene, node["shot"])
                    if str(r["id"]) == action_moment_id(node["moment"])), None) or {}
        for dep in row.get("depends_on") or []:
            if isinstance(dep, dict) and dep.get("source"):
                out.append({"kind": "visual", "via": "moment", "source": dep["source"],
                            "inherit": dep.get("inherit") or []})
                continue
            mid = dep.get("moment_id") if isinstance(dep, dict) else dep
            out.append({"kind": "action", "via": "moment",
                        "source": {"job_id": node["job"], "shot": node["shot"],
                                   "moment": ACTION_PREFIX + str(mid)},
                        "inherit": (dep.get("inherit") or []) if isinstance(dep, dict) else []})
        for dep in row.get("visual_depends_on") or []:
            if isinstance(dep, dict):
                out.append({"kind": "visual", "via": "moment", "source": dep.get("source"),
                            "inherit": dep.get("inherit") or []})
    for block in scene.get("visual_dependencies") or []:
        if not isinstance(block, dict):
            continue
        try:
            block_shot = int(block.get("shot") or 0)
        except (TypeError, ValueError):
            continue
        if block_shot == int(node["shot"]):
            for dep in block.get("depends_on") or []:
                if isinstance(dep, dict):
                    out.append({"kind": "visual", "via": "shot", "source": dep.get("source"),
                                "inherit": dep.get("inherit") or []})
    return out


def _inherit(values, where, kind):
    if not isinstance(values, (list, tuple)):
        raise ContinuityDependencyError("E_VISUAL_DEPENDENCY_SCOPE", f"{where}：inherit 必须是数组")
    out = []
    for value in values:
        value = str(value).strip()
        if value not in INHERIT_DIMS:
            raise ContinuityDependencyError(
                "E_VISUAL_DEPENDENCY_SCOPE",
                f"{where}：继承维度 {value!r} 不在允许清单 {' / '.join(INHERIT_DIMS)} 中")
        if value not in out:
            out.append(value)
    if kind == "visual" and not out:
        raise ContinuityDependencyError(
            "E_VISUAL_DEPENDENCY_SCOPE",
            f"{where}：跨镜头依赖必须至少写一个继承维度（没有可继承维度的上游静帧不应进入生图输入）")
    return out


def resolve_edges(scenes, nodes=None, shot_counts=None, strict=True):
    """Resolve every declared dependency to an edge between existing nodes.

    strict=True raises ContinuityDependencyError at the first bad declaration (preview tool);
    strict=False returns ``(edges, errors)`` so the build template can list them all.
    Same-Shot action dependencies keep the "no future moment" rule; cross-Shot dependencies are
    production edges only (a flashback may reuse a later still), so they are limited to be acyclic.
    """
    nodes = nodes if nodes is not None else collect_nodes(scenes, shot_counts)
    by_key = {n["key"]: n for n in nodes}
    edges, seen, errors = [], {}, []

    def bad(exc):
        if strict:
            raise exc
        errors.append(str(exc))

    for node in nodes:
        for dep in declared_dependencies(node):
            source = dep.get("source")
            if not isinstance(source, dict):
                bad(ContinuityDependencyError("E_VISUAL_DEPENDENCY_UNKNOWN",
                                              f"{node['key']}：depends_on 项缺少 source"))
                continue
            moment = source.get("moment")
            if moment not in (None, "") and not is_action_moment(moment):
                # A non-action moment would otherwise fall back to the Shot-level still by key arithmetic.
                bad(ContinuityDependencyError(
                    "E_VISUAL_DEPENDENCY_SCOPE",
                    f"{node['key']}：source.moment={moment!r} 无图可指。普通 Shot 每个只有一张镜头级静帧"
                    "（不写 moment 表示它），具体时刻只接受 action:<id>"))
                continue
            try:
                source_key = node_key(source.get("job_id"), source.get("shot"), source.get("moment") or None)
                inherit = _inherit(dep.get("inherit"), f"{node['key']} -> {source_key}", dep["kind"])
            except ContinuityDependencyError as exc:
                bad(exc)
                continue
            where = f"{node['key']} -> {source_key}"
            if source_key not in by_key:
                bad(ContinuityDependencyError("E_VISUAL_DEPENDENCY_UNKNOWN",
                                              f"{where}：上游静帧不存在（Job/Shot/moment 不在当前工程里）"))
                continue
            if source_key == node["key"]:
                bad(ContinuityDependencyError("E_VISUAL_DEPENDENCY_SCOPE", f"{where}：节点不能依赖自己"))
                continue
            if dep["kind"] == "action":
                up, down = by_key[source_key], node
                if up.get("scene_time") is not None and down.get("scene_time") is not None \
                        and up["scene_time"] > down["scene_time"] + EPS:
                    bad(ContinuityDependencyError(
                        "E_VISUAL_DEPENDENCY_SCOPE",
                        f"{where}：同 Shot 动作依赖不能指向未来时刻"
                        f"（{up['scene_time']:g}s > {down['scene_time']:g}s）"))
                    continue
            if source_key in seen.get(node["key"], set()):
                bad(ContinuityDependencyError("E_VISUAL_DEPENDENCY_SCOPE",
                                              f"{where}：重复声明同一上游节点，请合并到一条 depends_on"))
                continue
            seen.setdefault(node["key"], set()).add(source_key)
            edges.append({"source_key": source_key, "target_key": node["key"], "inherit": inherit,
                          "kind": dep["kind"], "via": dep["via"]})
    if not strict:
        return edges, errors
    return edges


def _adjacency(nodes, edges):
    incoming = {n["key"]: [] for n in nodes}
    outgoing = {n["key"]: [] for n in nodes}
    for edge in edges:
        if edge["source_key"] in outgoing and edge["target_key"] in incoming:
            outgoing[edge["source_key"]].append(edge["target_key"])
            incoming[edge["target_key"]].append(edge["source_key"])
    return incoming, outgoing


def topological_order(nodes, edges):
    """Stable topological order: ready nodes are taken in editorial order. Raises on a cycle."""
    order = {n["key"]: n.get("order", index) for index, n in enumerate(nodes)}
    incoming, outgoing = _adjacency(nodes, edges)
    pending = {key: len(values) for key, values in incoming.items()}
    ready = [(order[key], key) for key, count in pending.items() if count == 0]
    heapq.heapify(ready)
    result = []
    while ready:
        _, key = heapq.heappop(ready)
        result.append(key)
        for nxt in outgoing[key]:
            pending[nxt] -= 1
            if pending[nxt] == 0:
                heapq.heappush(ready, (order[nxt], nxt))
    if len(result) != len(nodes):
        # Every stuck node has an unprocessed source, and that source is stuck too: walking
        # from one stuck node to its first stuck source must revisit a node.
        stuck = {key for key, count in pending.items() if count > 0}
        walk = min(stuck, key=lambda key: order[key])
        path = [walk]
        while True:
            walk = next(key for key in incoming[walk] if key in stuck)
            if walk in path:
                path = path[path.index(walk):] + [walk]
                break
            path.append(walk)
        raise ContinuityDependencyError("E_VISUAL_DEPENDENCY_CYCLE",
                                        "视觉依赖成环：" + " -> ".join(path))
    return result


def validate_graph(nodes, edges):
    """Problems of a resolved graph as issue dicts (declaration errors raise in resolve_edges)."""
    issues = []
    keys = {n["key"] for n in nodes}
    for edge in edges:
        for key in (edge["source_key"], edge["target_key"]):
            if key not in keys:
                issues.append({"code": "E_VISUAL_DEPENDENCY_UNKNOWN", "reason": f"edge references unknown node {key}"})
    try:
        topological_order(nodes, edges)
    except ContinuityDependencyError as exc:
        issues.append({"code": exc.code, "reason": exc.message})
    return issues


def compiled_errors(scenes, shot_counts=None):
    """All declaration/graph errors of a compiled scenes[] list, for the build template."""
    edges, errors = resolve_edges(scenes, shot_counts=shot_counts, strict=False)
    issues = validate_graph(collect_nodes(scenes, shot_counts), edges)
    return errors + [f"{issue['code']}: {issue['reason']}" for issue in issues]


def downstream(keys, edges):
    """keys plus everything that depends on them, directly or transitively."""
    outgoing = {}
    for edge in edges:
        outgoing.setdefault(edge["source_key"], []).append(edge["target_key"])
    out, frontier = set(keys), list(keys)
    while frontier:
        for nxt in outgoing.get(frontier.pop(), []):
            if nxt not in out:
                out.add(nxt)
                frontier.append(nxt)
    return out


def upstream(keys, edges):
    """keys plus everything they depend on, directly or transitively."""
    incoming = {}
    for edge in edges:
        incoming.setdefault(edge["target_key"], []).append(edge["source_key"])
    out, frontier = set(keys), list(keys)
    while frontier:
        for nxt in incoming.get(frontier.pop(), []):
            if nxt not in out:
                out.add(nxt)
                frontier.append(nxt)
    return out


def _signature(state, key, fields):
    return sorted(json.dumps([row.get(field) for field in fields], ensure_ascii=False, sort_keys=True)
                  for row in (state.get(key) or []) if isinstance(row, dict))


def _props_signature(state):
    return _signature(state, "props", ("asset_id", "owner", "holder", "hand", "location", "state", "visual_state_asset_id"))


def _appearance_signature(state):
    return sorted(json.dumps([row.get("character_id"), sorted(row.get("appearance_state_asset_ids") or []),
                              row.get("appearance_details", {})],
                             ensure_ascii=False, sort_keys=True)
                  for row in (state.get("characters") or []) if isinstance(row, dict))


def _position_signature(state):
    return sorted(json.dumps([row.get("character_id"), row.get("position")], ensure_ascii=False, sort_keys=True)
                  for row in (state.get("characters") or []) if isinstance(row, dict))


STATE_CHECKS = {"equipment": _props_signature, "damage": _appearance_signature, "blocking": _position_signature}

# Why a dimension was not inherited. Codes are data; the prompt compiler turns them into words.
DROP_CROSS_SCENE = "cross_scene"
DROP_SHOT_LEVEL_INSTANT = "shot_level_instant"
DROP_STATE_CHANGED = "state_changed"


def filter_inherit(inherit, *, node_kind, node_is_entry, same_scene, via="moment",
                   node_state=None, source_state=None):
    """Narrow declared dimensions to what this node may truly inherit.

    An upstream still never overrides director events that already happened at the node:
    a Shot-level declaration's (``via="shot"``) instant dimensions reach only the Shot's entry
    node, while a moment-level declaration is the director's explicit choice for that moment;
    lasting dimensions are dropped when the state timeline changed them in between; a still from
    another Scene lends pose/camera only.

    ``source_state`` is the world state an upstream action moment depicts, or — for a still whose
    instant is not pinned — the list of every state its Shot window contains: if any of them
    differs from the node's state, the dimension is dropped (the still may show any of them).
    Returns (effective, dropped[{dim, reason}], state_checked).
    """
    candidates = source_state if isinstance(source_state, list) else \
        [source_state] if isinstance(source_state, dict) else []
    comparable = isinstance(node_state, dict) and bool(candidates) and same_scene
    effective, dropped = [], []
    for dim in inherit:
        if not same_scene and dim not in CROSS_SCENE_DIMS:
            dropped.append({"dim": dim, "reason": DROP_CROSS_SCENE})
        elif via == "shot" and node_kind == "action" and not node_is_entry and dim in INSTANT_DIMS:
            dropped.append({"dim": dim, "reason": DROP_SHOT_LEVEL_INSTANT})
        elif comparable and dim in STATE_CHECKS and any(
                not isinstance(s, dict) or STATE_CHECKS[dim](s) != STATE_CHECKS[dim](node_state)
                for s in candidates):
            dropped.append({"dim": dim, "reason": DROP_STATE_CHANGED})
        else:
            effective.append(dim)
    return effective, dropped, comparable


def render_fingerprint(payload):
    """Fingerprint of everything that actually shaped a render. Unverifiable facts must be listed
    by the caller under evidence_missing instead of being filled with placeholders."""
    body = {"compiler_version": COMPILER_VERSION, **payload}
    return "sha256:" + hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False,
                                                 separators=(",", ":")).encode("utf-8")).hexdigest()
