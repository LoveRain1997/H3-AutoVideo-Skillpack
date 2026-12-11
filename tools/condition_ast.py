# -*- coding: utf-8 -*-
"""Three-valued condition AST for artifact contracts.

The legacy v4 contract stored conditions as Chinese free text.  This module is
the only evaluator: it maps those literals to the recursive AST in
core/quality/condition-migration.json, then evaluates TRUE / FALSE /
UNRESOLVED.  UNRESOLVED is never folded into FALSE and never becomes
NOT_APPLICABLE.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
MIGRATION = REPO / "core" / "quality" / "condition-migration.json"
REGISTRY = REPO / "core" / "quality" / "condition-field-registry.json"

TRUE = "TRUE"
FALSE = "FALSE"
UNRESOLVED = "UNRESOLVED"
TRUTH_VALUES = (TRUE, FALSE, UNRESOLVED)


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _legacy_map() -> dict[str, dict]:
    try:
        doc = _load(MIGRATION)
    except (OSError, ValueError):
        return {}
    return {row["legacy_literal"]: row["target_ast"] for row in doc.get("unique_expressions", [])}


LEGACY_TO_AST = _legacy_map()


def field_registry() -> dict:
    try:
        return _load(REGISTRY).get("fields", {})
    except (OSError, ValueError):
        return {}


def get_field(fields: dict, path: str) -> Any:
    cur: Any = fields
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return UNRESOLVED
        cur = cur[part]
    if cur is UNRESOLVED or cur == UNRESOLVED:
        return UNRESOLVED
    return cur


def _strict_eq(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if a is None or b is None:
        return a is None and b is None
    return type(a) is type(b) and a == b


def _leaf(node: dict, fields: dict, registry: dict) -> str:
    path = node.get("field")
    op = node.get("op")
    if not isinstance(path, str) or op not in ("eq", "in"):
        return UNRESOLVED
    definition = registry.get(path)
    if definition is not None:
        if op not in definition.get("allowed_ops", []):
            return UNRESOLVED
    value = get_field(fields, path)
    if value is UNRESOLVED:
        return UNRESOLVED
    if op == "eq":
        return TRUE if _strict_eq(value, node.get("value")) else FALSE
    allowed = node.get("value")
    if not isinstance(allowed, list) or not allowed:
        return UNRESOLVED
    return TRUE if any(_strict_eq(value, item) for item in allowed) else FALSE


def evaluate(node: Any, fields: dict, registry: dict | None = None) -> str:
    """Evaluate one AST node with three-valued logic."""
    registry = field_registry() if registry is None else registry
    if not isinstance(node, dict):
        return UNRESOLVED
    if "all" in node:
        values = node["all"]
        if not isinstance(values, list) or not values:
            return UNRESOLVED
        results = [evaluate(v, fields, registry) for v in values]
        if FALSE in results:
            return FALSE
        if UNRESOLVED in results:
            return UNRESOLVED
        return TRUE
    if "any" in node:
        values = node["any"]
        if not isinstance(values, list) or not values:
            return UNRESOLVED
        results = [evaluate(v, fields, registry) for v in values]
        if TRUE in results:
            return TRUE
        if UNRESOLVED in results:
            return UNRESOLVED
        return FALSE
    if "not" in node:
        value = evaluate(node["not"], fields, registry)
        return {TRUE: FALSE, FALSE: TRUE, UNRESOLVED: UNRESOLVED}[value]
    return _leaf(node, fields, registry)


def condition_node(entry: dict, key: str) -> dict | None:
    """Return the AST for required_when / not_applicable_when, if present."""
    raw = entry.get(key)
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        return LEGACY_TO_AST.get(raw.strip())
    return None


def condition_truth(entry: dict, key: str, fields: dict, registry: dict | None = None) -> str:
    node = condition_node(entry, key)
    if node is None:
        return UNRESOLVED if entry.get(key) is not None else FALSE
    return evaluate(node, fields, registry)


def requirement_state(entry: dict, fields: dict, scope: str,
                      registry: dict | None = None) -> tuple[str, str]:
    """Return (scope_state, requirement_state) for one artifact entry.

    required_scopes is a scope filter, not an AST field.  A positive
    required_when is monotonic OR: TRUE -> REQUIRED, UNRESOLVED -> UNRESOLVED,
    FALSE -> OPTIONAL.  not_applicable_when=TRUE overrides to NOT_APPLICABLE.
    """
    registry = field_registry() if registry is None else registry
    scopes = entry.get("required_scopes")
    if isinstance(scopes, list) and scopes:
        if scope not in scopes:
            return "NOT_IN_SCOPE", "NOT_APPLICABLE"
        scope_state = "IN_SCOPE"
    elif scopes is not None:
        return "UNRESOLVED", "UNRESOLVED"
    else:
        scope_state = "IN_SCOPE"

    na = condition_truth(entry, "not_applicable_when", fields, registry)
    if na == TRUE:
        return scope_state, "NOT_APPLICABLE"
    if na == UNRESOLVED and entry.get("not_applicable_when") is not None:
        return scope_state, "UNRESOLVED"

    if entry.get("required_when") is not None:
        req = condition_truth(entry, "required_when", fields, registry)
        if req == TRUE:
            return scope_state, "REQUIRED"
        if req == UNRESOLVED:
            return scope_state, "UNRESOLVED"
        return scope_state, "OPTIONAL"

    if isinstance(scopes, list) and scopes:
        return scope_state, "REQUIRED"
    return scope_state, "OPTIONAL"
