#!/usr/bin/env python3
"""DICI capability catalog and resolver (capability-catalog/v1).

Director intent -> capability request -> registered implementation. This module
does not choose models, engine templates, workflow nodes, or creative content.
It only answers: which registered skill/script can honour this request, and what
is missing if none can.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "core" / "abstraction" / "capability-catalog.json"
REQUEST_SCHEMA = ROOT / "core" / "schemas" / "capability-request.schema.json"
RESOLUTION_SCHEMA = ROOT / "core" / "schemas" / "capability-resolution.schema.json"
CATALOG_SCHEMA = ROOT / "core" / "schemas" / "capability-catalog.schema.json"

STATUS_VALUES = {
    "technical": {"native", "derived", "limited", "unsupported", "unknown"},
    "evidence": {"documented", "source_verified", "runtime_verified", "visual_verified", "none"},
    "executable": {"ready", "needs_derivation", "unavailable", "unknown"},
    "policy": {"allowed", "denied", "unconfirmed"},
}
NECESSITY = {"hard", "preferred", "optional"}


class CatalogError(ValueError):
    """Catalog is structurally invalid."""


def load_catalog(path: Path | str = CATALOG_PATH) -> dict:
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != "capability-catalog/v1":
        raise CatalogError(f"{path}: schema must be capability-catalog/v1")
    if not data.get("version"):
        raise CatalogError(f"{path}: version is required")
    return data


def index_catalog(catalog: dict) -> dict:
    caps: dict[str, dict] = {}
    for category in catalog.get("categories") or []:
        for cap in category.get("capabilities") or []:
            cid = str(cap.get("id") or "")
            if not cid:
                raise CatalogError("capability without id")
            if cid in caps:
                raise CatalogError(f"duplicate capability id: {cid}")
            item = dict(cap)
            item["category"] = category.get("id")
            caps[cid] = item
    skills: dict[str, dict] = {}
    for skill in catalog.get("skills") or []:
        sid = str(skill.get("id") or "")
        if not sid:
            raise CatalogError("skill without id")
        if sid in skills:
            raise CatalogError(f"duplicate skill id: {sid}")
        skills[sid] = skill
    impls: dict[str, list[dict]] = {}
    seen: set[str] = set()
    for impl in catalog.get("implementations") or []:
        iid = str(impl.get("id") or "")
        if not iid:
            raise CatalogError("implementation without id")
        if iid in seen:
            raise CatalogError(f"duplicate implementation id: {iid}")
        seen.add(iid)
        cid = str(impl.get("capability_id") or "")
        if cid not in caps:
            raise CatalogError(f"{iid}: unknown capability_id {cid}")
        impls.setdefault(cid, []).append(impl)
    for cid in caps:
        if cid not in impls:
            raise CatalogError(f"{cid}: no registered implementation")
    for cid, items in impls.items():
        items.sort(key=lambda x: (int(x.get("priority", 100)), str(x.get("id"))))
    return {"capabilities": caps, "skills": skills, "implementations": impls}


def validate_catalog(catalog: dict, root: Path | None = None, strict_paths: bool = True) -> list[str]:
    """Return warnings; raise CatalogError on hard structural errors."""
    root = Path(root or ROOT)
    index = index_catalog(catalog)
    warnings: list[str] = []
    for cid, cap in index["capabilities"].items():
        fallback = cap.get("fallback_capability")
        if fallback and fallback not in index["capabilities"]:
            raise CatalogError(f"{cid}: unknown fallback_capability {fallback}")
        for owner in cap.get("owner_skills") or []:
            if owner not in index["skills"]:
                raise CatalogError(f"{cid}: unknown owner_skill {owner}")
    for sid, skill in index["skills"].items():
        if skill.get("type") not in {"director", "functional", "orchestrator", "adapter"}:
            raise CatalogError(f"{sid}: invalid skill.type")
        for cid in skill.get("capabilities") or []:
            if cid not in index["capabilities"]:
                raise CatalogError(f"{sid}: unknown capability {cid}")
        path = skill.get("path")
        if path and strict_paths and not (root / path).exists():
            warnings.append(f"{sid}: skill path missing: {path}")
    for cid, items in index["implementations"].items():
        for impl in items:
            status = impl.get("status") or {}
            for dim, allowed in STATUS_VALUES.items():
                value = status.get(dim)
                if value not in allowed:
                    raise CatalogError(f"{impl.get('id')}: invalid status.{dim}={value!r}")
            path = impl.get("path")
            if path and strict_paths and not (root / path).exists():
                warnings.append(f"{impl.get('id')}: implementation path missing: {path}")
    return warnings


def _validate_with_schema(document: dict, schema_path: Path) -> None:
    try:
        import jsonschema
    except Exception:
        return
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.validate(document, schema)


def load_requests(path: Path | str) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        data = {"schema": "capability-request/v1", "requests": data}
    if not isinstance(data, dict):
        raise ValueError("request file must be an object or an array of requests")
    if data.get("schema") != "capability-request/v1":
        raise ValueError("request file schema must be capability-request/v1")
    if not isinstance(data.get("requests"), list) or not data["requests"]:
        raise ValueError("request file must contain a non-empty requests array")
    return data


def _pick_usable(items: list[dict]) -> tuple[dict | None, list[dict]]:
    usable = []
    for impl in items:
        status = impl.get("status") or {}
        if status.get("executable") == "ready" and status.get("policy") == "allowed" \
                and status.get("technical") in {"native", "derived", "limited"}:
            usable.append(impl)
    return (usable[0] if usable else None), usable[1:]


def _selected(impl: dict) -> dict:
    status = impl.get("status") or {}
    return {
        "implementation_id": impl.get("id"),
        "kind": impl.get("kind"),
        "provider": impl.get("provider"),
        "path": impl.get("path"),
        "status": {dim: status.get(dim) for dim in STATUS_VALUES},
        "approval_required": bool(impl.get("approval_required")),
    }


def _resolve_one(req: dict, catalog: dict, position: int) -> dict:
    index = index_catalog(catalog)
    cid = str(req.get("capability_id") or "")
    necessity = str(req.get("necessity") or "preferred")
    if necessity not in NECESSITY:
        raise ValueError(f"request {position}: invalid necessity {necessity!r}")
    request_id = str(req.get("request_id") or f"req-{position:02d}")
    notes: list[str] = []
    produced = list(req.get("outputs") or [])

    if cid not in index["capabilities"]:
        return {
            "request_id": request_id, "capability_id": cid, "necessity": necessity,
            "outcome": "unknown", "selected": None, "alternatives": [],
            "missing": ["capability_not_in_catalog"], "produced": produced,
            "notes": [f"能力目录没有登记 {cid}，不能推断其可用性"],
        }

    items = index["implementations"].get(cid, [])
    chosen, rest = _pick_usable(items)
    if chosen:
        status = chosen.get("status") or {}
        outcome = "needs_confirmation" if chosen.get("approval_required") else "satisfied"
        if status.get("technical") in {"derived", "limited"}:
            notes.append(f"{chosen.get('id')} 技术程度为 {status.get('technical')}；按该实现的限制执行，不得夸大")
        return {
            "request_id": request_id, "capability_id": cid, "necessity": necessity,
            "outcome": outcome, "selected": _selected(chosen),
            "alternatives": [str(x.get("id")) for x in rest],
            "missing": [], "produced": produced,
            "notes": notes + ([str(chosen.get("notes"))] if chosen.get("notes") else []),
        }

    fallback = index["capabilities"][cid].get("fallback_capability")
    allow_soft = bool((req.get("fallback") or {}).get("allow_soft_reference"))
    if fallback and allow_soft and fallback in index["capabilities"]:
        fb_chosen, fb_rest = _pick_usable(index["implementations"].get(fallback, []))
        if fb_chosen:
            return {
                "request_id": request_id, "capability_id": cid, "necessity": necessity,
                "outcome": "degraded", "selected": _selected(fb_chosen),
                "alternatives": [str(x.get("id")) for x in fb_rest],
                "missing": [], "produced": produced,
                "notes": [f"没有 ready 的 {cid}；导演允许软参考，降级使用 {fallback}。不得对用户声称已锁定硬要求。"],
            }

    derivable = [x for x in items if (x.get("status") or {}).get("executable") == "needs_derivation"]
    unconfirmed = [x for x in items if (x.get("status") or {}).get("policy") == "unconfirmed"]
    denied = [x for x in items if (x.get("status") or {}).get("policy") == "denied"]
    if unconfirmed and not derivable:
        return {
            "request_id": request_id, "capability_id": cid, "necessity": necessity,
            "outcome": "needs_confirmation", "selected": None,
            "alternatives": [str(x.get("id")) for x in items],
            "missing": [], "produced": produced,
            "notes": ["实现存在，但执行政策尚未确认；不得当成允许"],
        }
    missing = ["no_ready_implementation"]
    if derivable:
        missing = ["needs_derivation"]
        notes.append("存在派生路径，但当前不是 ready；硬要求不能被未派生的实现满足")
    if denied:
        missing = ["policy_denied"]
        notes.append("实现被政策禁止，即使技术上可行也不得采用")
    return {
        "request_id": request_id, "capability_id": cid, "necessity": necessity,
        "outcome": "blocked", "selected": None,
        "alternatives": [str(x.get("id")) for x in items],
        "missing": missing, "produced": produced, "notes": notes,
    }


def resolve(requests_doc: dict, catalog: dict) -> dict:
    warnings = validate_catalog(catalog, strict_paths=False)
    results = [_resolve_one(req, catalog, i + 1) for i, req in enumerate(requests_doc["requests"])]
    summary = {key: 0 for key in ("satisfied", "degraded", "blocked", "unknown", "needs_confirmation")}
    for item in results:
        summary[item["outcome"]] = summary.get(item["outcome"], 0) + 1
    summary["hard_blocked"] = any(
        item["necessity"] == "hard" and item["outcome"] in {"blocked", "unknown"}
        for item in results
    )
    return {
        "schema": "capability-resolution/v1",
        "catalog_version": str(catalog.get("version")),
        "project_id": requests_doc.get("project_id"),
        "job_id": requests_doc.get("job_id"),
        "requests": results,
        "summary": summary,
        "warnings": warnings,
    }


def write_json(path: Path | str, document: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def audit(catalog: dict, root: Path | str = ROOT) -> dict:
    """Inventory what is registered vs what exists on disk. Never edits anything."""
    root = Path(root)
    index = index_catalog(catalog)
    disk_skills = sorted(p.parent.name for p in (root / "skills").glob("*/SKILL.md"))
    disk_tools = sorted(str(p.relative_to(root)).replace("\\", "/")
                        for p in (root / "tools").rglob("*.py"))
    registered_tools: set[str] = set()
    for impl in catalog.get("implementations") or []:
        path = str(impl.get("path") or "")
        if path.startswith("tools/") and path.endswith(".py"):
            registered_tools.add(path)
    for skill in catalog.get("skills") or []:
        for dep in skill.get("script_dependencies") or []:
            if str(dep).startswith("tools/") and str(dep).endswith(".py"):
                registered_tools.add(str(dep))
    registered_skills = set(index["skills"])
    multi = {cid: len(items) for cid, items in index["implementations"].items() if len(items) > 1}
    return {
        "schema": "capability-audit/v1",
        "catalog_version": str(catalog.get("version")),
        "counts": {
            "capabilities": len(index["capabilities"]),
            "implementations": len(catalog.get("implementations") or []),
            "skills_registered": len(registered_skills),
            "skills_on_disk": len(disk_skills),
            "tools_registered": len(registered_tools),
            "tools_on_disk": len(disk_tools),
        },
        "unregistered_skills": sorted(set(disk_skills) - registered_skills),
        "missing_skill_paths": sorted(
            sid for sid, skill in index["skills"].items()
            if skill.get("path") and not (root / skill["path"]).exists()
        ),
        "unregistered_tools": sorted(set(disk_tools) - registered_tools),
        "multi_implementation_capabilities": dict(sorted(multi.items())),
        "non_script_capabilities": sorted(
            cid for cid in index["capabilities"]
            if not any((impl.get("kind") in {"script", "engine"})
                       for impl in index["implementations"].get(cid, []))
        ),
    }


def _cmd_check(args) -> int:
    catalog = load_catalog(args.catalog)
    warnings = validate_catalog(catalog, strict_paths=True)
    problems: list[str] = []
    try:
        _validate_with_schema(catalog, CATALOG_SCHEMA)
    except Exception as exc:  # noqa: BLE001
        problems.append(f"catalog schema invalid: {exc}")
    if args.request:
        try:
            doc = load_requests(args.request)
            _validate_with_schema(doc, REQUEST_SCHEMA)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"request invalid: {exc}")
    if args.strict and warnings:
        problems.extend(warnings)
    for warning in warnings:
        print(f"WARN {warning}")
    for problem in problems:
        print(f"ERROR {problem}", file=sys.stderr)
    if problems:
        return 1
    print(f"capability catalog: {len(index_catalog(catalog)['capabilities'])} capabilities, "
          f"{len(catalog.get('implementations') or [])} implementations, "
          f"{len(catalog.get('skills') or [])} skills")
    return 0


def _cmd_list(args) -> int:
    catalog = load_catalog(args.catalog)
    index = index_catalog(catalog)
    if args.json:
        print(json.dumps(catalog, ensure_ascii=False, indent=2))
        return 0
    for category in catalog.get("categories") or []:
        print(f"\n[{category.get('id')}] {category.get('label')}")
        for cap in category.get("capabilities") or []:
            impls = index["implementations"].get(cap.get("id"), [])
            usable = sum(1 for x in impls if (x.get("status") or {}).get("executable") == "ready"
                         and (x.get("status") or {}).get("policy") == "allowed")
            print(f"  {cap.get('id'):42s} {cap.get('label')}  ({usable}/{len(impls)} ready)")
    return 0


def _cmd_resolve(args) -> int:
    catalog = load_catalog(args.catalog)
    requests_doc = load_requests(args.request)
    if args.strict:
        _validate_with_schema(requests_doc, REQUEST_SCHEMA)
    result = resolve(requests_doc, catalog)
    if args.out:
        write_json(args.out, result)
        print(f"wrote {args.out}")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.strict and result["summary"].get("hard_blocked"):
        return 1
    return 0


def _cmd_audit(args) -> int:
    catalog = load_catalog(args.catalog)
    report = audit(catalog, args.root or ROOT)
    if args.out:
        write_json(args.out, report)
    if args.json or args.out:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    counts = report["counts"]
    print(f"capabilities={counts['capabilities']} implementations={counts['implementations']} "
          f"skills={counts['skills_registered']}/{counts['skills_on_disk']} "
          f"tools={counts['tools_registered']}/{counts['tools_on_disk']}")
    for key in ("unregistered_skills", "missing_skill_paths", "multi_implementation_capabilities"):
        value = report[key]
        if value:
            print(f"{key}: {value}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DICI capability catalog and resolver")
    parser.add_argument("--catalog", default=str(CATALOG_PATH))
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="validate catalog and optional request")
    check.add_argument("--request")
    check.add_argument("--strict", action="store_true")
    check.set_defaults(func=_cmd_check)

    listing = sub.add_parser("list", help="list capabilities and readiness")
    listing.add_argument("--json", action="store_true")
    listing.set_defaults(func=_cmd_list)

    res = sub.add_parser("resolve", help="resolve capability requests")
    res.add_argument("--request", required=True)
    res.add_argument("--out")
    res.add_argument("--strict", action="store_true")
    res.set_defaults(func=_cmd_resolve)

    aud = sub.add_parser("audit", help="inventory registered capabilities vs skills/tools on disk")
    aud.add_argument("--root", default=str(ROOT))
    aud.add_argument("--json", action="store_true")
    aud.add_argument("--out")
    aud.set_defaults(func=_cmd_audit)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
