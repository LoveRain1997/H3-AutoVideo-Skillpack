"""Shared graph fact traversal for Discovery, Build, compiled check and Runner.

This module contains only topology facts (no policy, no capability verdicts).
"""
from __future__ import annotations


def _ref(value, graph):
    if isinstance(value, list) and len(value) == 2 and isinstance(value[1], int):
        if str(value[0]) in graph:
            return str(value[0]), value[1]
    return None


def upstream(graph, start, assignments=None):
    """Traverse known ComfySwitchNode branches; unknown switches stay explicit.

    Returns (sorted active node ids, sorted unresolved switch node ids).
    The start node itself is included.
    """
    assignments = assignments or {}
    seen, unknown, stack = set(), [], [str(start)]

    def ref(v):
        r = _ref(v, graph)
        return r[0] if r else None

    while stack:
        nid = stack.pop()
        if nid in seen or nid not in graph:
            continue
        seen.add(nid)
        node = graph[nid]
        ins = node.get("inputs") or {}
        if node.get("class_type") == "ComfySwitchNode":
            control = ins.get("switch")
            control_id = ref(control)
            value = assignments.get(nid, assignments.get(control_id, control)) if control_id else assignments.get(nid, control)
            if not isinstance(value, bool) and control_id:
                source = graph[control_id]
                value = None
                if (source.get("class_type") == "PrimitiveBoolean"
                        and type(control[1]) is int and control[1] == 0):
                    value = (source.get("inputs") or {}).get("value")
            key = "on_true" if value is True else "on_false"
            if isinstance(value, bool) and key in ins:
                ins = {key: ins[key]}
            else:
                unknown.append(nid)
        stack.extend(r for v in ins.values() if (r := ref(v)))
    return sorted(seen), sorted(unknown)


def mapped_binding(graph, video_map, key, expected_source=None):
    """Return a validated {node, field, ...} mapping entry or None."""
    spec = (video_map or {}).get(key)
    if not isinstance(spec, dict):
        return None
    nid, field = str(spec.get("node") or ""), spec.get("field")
    if not isinstance(field, str) or field not in ((graph.get(nid) or {}).get("inputs") or {}):
        return None
    if expected_source and spec.get("source", key) != expected_source:
        return None
    return {"node": nid, "field": field, **({k: spec[k] for k in ("source", "match", "placeholder_field") if k in spec})}


def node_is_load_audio(graph, binding):
    if not binding:
        return False
    node = graph.get(str(binding.get("node"))) or {}
    return node.get("class_type") == "LoadAudio" and binding.get("field") == "audio"