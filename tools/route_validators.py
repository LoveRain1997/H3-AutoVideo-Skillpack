# -*- coding: utf-8 -*-
"""Route-validator registry access.

The registry is the declarative list of route-specific checks.  This module
selects the checks that apply to the current route/stage/scope and executes the
data-driven ones (currently forbidden artifacts).  Checks that still live in the
checker are selected here too, so their stage/scope gating is one source.
"""
from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REGISTRY = REPO / "core" / "quality" / "route-validators.json"


def load(path: str | Path | None = None) -> dict:
    p = Path(path) if path else REGISTRY
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"validators": []}


def select(route: str, stage: str | None, scope: str | None,
           task_type: str | None = None, doc: dict | None = None) -> list[dict]:
    out = []
    for v in (doc or load()).get("validators") or []:
        if v.get("route") != route:
            continue
        if stage and stage not in (v.get("stages") or []):
            continue
        if scope and scope not in (v.get("delivery_scopes") or []):
            continue
        types = v.get("task_types") or []
        if types and task_type not in types:
            continue
        out.append(v)
    return out


def forbidden_paths(route: str, scope: str | None = None,
                    task_type: str | None = None,
                    stage: str | None = None) -> list[str]:
    paths = []
    for v in select(route, stage, scope, task_type):
        for rel in v.get("forbidden_paths") or []:
            if rel not in paths:
                paths.append(rel)
    return paths
