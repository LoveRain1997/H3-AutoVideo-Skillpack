#!/usr/bin/env python3
"""Capability Readiness Gate (drama route) - runs after DESIGN-CONTRACT-PASS and
before any Job context / H3 prompt compilation.

  python tools/check_capability_readiness.py <project-root> [--plan <drama-plan.json>]
      [--registry <capability-registry.json>] [--context <creative_context.json>] [--json]

What it checks (structured design facts only, never prompt keywords):

  - the plan is `status=approved` (the gate sits after the independent review)
  - every Job's `h3_mode` maps to one required capability id: `video.h3.<mode>`
  - the execution engine comes from `task/creative_context.json` -> execution.engine
    (fallback: `project.json` -> engine); the registry record must have that provider
  - the registry validates against core/schemas/capability-registry.schema.json
    (built-in draft-07 subset validator: no third-party dependency), and
    capability_id + provider pairs are unique
  - the matching record must be `status=verified` AND carry real evidence:
    non-empty `evidence`, `verified_at`, `model_id`; path-like evidence entries must
    exist on disk. A `verified` label without evidence does not pass.
  - when a verified record declares `limits.max_duration_seconds`, no Job may exceed it
  - W: `execution.capabilities` ids with no registry record at all; known_limits echoed

Error families (blocking, exit 1): E_REGISTRY_SCHEMA / E_REGISTRY_DUPLICATE /
E_CAPABILITY_PLAN_NOT_APPROVED / E_CAPABILITY_ENGINE_UNKNOWN / E_CAPABILITY_MISSING /
E_CAPABILITY_PROVIDER_MISMATCH / E_CAPABILITY_UNVERIFIED / E_CAPABILITY_EVIDENCE_MISSING /
E_CAPABILITY_DURATION_EXCEEDED.

The gate never infers a capability from camera or action vocabulary, and it never
assigns or upgrades a status. Status changes come only from real generation evidence.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCHEMA_VERSION = "capability-registry/v1"
SCHEMA_PATH = Path(__file__).resolve().parent.parent / "core/schemas/capability-registry.schema.json"
EVIDENCE_SUFFIXES = {".mp4", ".webm", ".mov", ".mkv", ".json", ".jsonl", ".log", ".txt",
                     ".md", ".png", ".jpg", ".jpeg", ".webp", ".csv", ".yaml", ".yml"}
_TYPES = {"object": dict, "array": list, "string": str, "number": (int, float),
          "integer": int, "boolean": bool, "null": type(None)}


def required_capability_id(h3_mode: str) -> str:
    return f"video.h3.{(h3_mode or '').strip().lower()}"


def load_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _type_ok(value, type_name: str) -> bool:
    py = _TYPES.get(type_name)
    if py is None:
        return True
    if py is bool or py in (int,):
        return isinstance(value, py) and not isinstance(value, bool)
    return isinstance(value, py)


def validate_schema(value, schema: dict, path: str = "$") -> list[str]:
    """Minimal draft-07 validator covering every keyword used by the registry schema."""
    errors: list[str] = []
    types = schema.get("type")
    if types is not None:
        allowed = types if isinstance(types, list) else [types]
        if not any(_type_ok(value, t) for t in allowed):
            errors.append(f"{path}: type must be {'/'.join(allowed)}")
            return errors
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: must equal {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: must be one of {schema['enum']}")
    if isinstance(value, str) and "minLength" in schema and len(value) < schema["minLength"]:
        errors.append(f"{path}: shorter than minLength {schema['minLength']}")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required '{key}'")
        props = schema.get("properties", {})
        for key, sub in props.items():
            if key in value:
                errors += validate_schema(value[key], sub, f"{path}.{key}")
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append(f"{path}: additional property '{key}' is not allowed")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            errors += validate_schema(item, schema["items"], f"{path}[{i}]")
    return errors


def _looks_like_path(entry: str) -> bool:
    return (" " not in entry and "://" not in entry
            and Path(entry).suffix.lower() in EVIDENCE_SUFFIXES)


def _evidence_exists(entry: str, root: Path | None) -> bool:
    p = Path(entry)
    if p.is_absolute():
        return p.is_file()
    return bool(root) and (root / p).is_file()


def evaluate(requirements: list[dict], engine: str | None, registry: dict | None,
             plan_status: str | None = "approved", evidence_root: Path | None = None,
             schema: dict | None = None) -> list[tuple[str, str, str]]:
    """requirements: [{job_id, h3_mode, duration_seconds}]. Returns [(severity, code, message)]."""
    out: list[tuple[str, str, str]] = []
    caps: list[dict] = []
    if registry is None:
        out.append(("E", "E_REGISTRY_SCHEMA", "capability-registry.json 不存在或不是合法 JSON"))
    else:
        schema_errors = []
        if schema:
            schema_errors = validate_schema(registry, schema)
        elif registry.get("schema_version") != SCHEMA_VERSION or not isinstance(registry.get("capabilities"), list):
            schema_errors = [f"$.schema_version 必须为 {SCHEMA_VERSION} 且 capabilities 为列表"]
        if schema_errors:
            for err in schema_errors[:20]:
                out.append(("E", "E_REGISTRY_SCHEMA", err))
        else:
            caps = [c for c in registry.get("capabilities", []) if isinstance(c, dict)]
            seen_pairs: set[tuple[str, str]] = set()
            for c in caps:
                pair = (str(c.get("capability_id")), str(c.get("provider")).strip().lower())
                if pair in seen_pairs:
                    out.append(("E", "E_REGISTRY_DUPLICATE",
                                f"{pair[0]} + provider={pair[1]} 有重复记录，匹配结果依赖顺序"))
                seen_pairs.add(pair)

    if plan_status != "approved":
        out.append(("E", "E_CAPABILITY_PLAN_NOT_APPROVED",
                    f"drama-plan status={plan_status!r}，能力就绪门只对 approved 计划生效"))

    if not engine:
        out.append(("E", "E_CAPABILITY_ENGINE_UNKNOWN",
                    "execution.engine 未声明（task/creative_context.json 或 project.json），无法匹配 provider"))
    echoed: set[str] = set()
    for req in requirements:
        cap_id = required_capability_id(req.get("h3_mode", ""))
        job = req.get("job_id")
        dur = req.get("duration_seconds")
        matches = [c for c in caps if c.get("capability_id") == cap_id]
        if not matches:
            out.append(("E", "E_CAPABILITY_MISSING", f"{job}: 需要 {cap_id}，registry 中没有该能力记录"))
            continue
        same_provider = [c for c in matches if str(c.get("provider", "")).strip().lower() == engine]
        if not same_provider:
            providers = "、".join(sorted({str(c.get("provider")) for c in matches})) or "（空）"
            out.append(("E", "E_CAPABILITY_PROVIDER_MISMATCH",
                        f"{job}: {cap_id} 只登记在 provider={providers}，当前 execution.engine={engine}"))
            continue
        rec = same_provider[0]
        if cap_id not in echoed:
            echoed.add(cap_id)
            for lim in rec.get("known_limits") or []:
                out.append(("W", "W_CAPABILITY_KNOWN_LIMIT", f"{cap_id}: {lim}"))
        status = rec.get("status")
        if status != "verified":
            out.append(("E", "E_CAPABILITY_UNVERIFIED",
                        f"{job}: {cap_id} 的 status={status}，只有带真实证据的 verified 可进入提示词编译；"
                        "status 只能由真实生成证据升级"))
            continue
        missing = [k for k in ("model_id", "verified_at") if not rec.get(k)]
        evidence = rec.get("evidence") or []
        if not evidence:
            missing.append("evidence")
        lost = [e for e in evidence if _looks_like_path(e) and not _evidence_exists(e, evidence_root)]
        if missing or lost:
            detail = "、".join(missing) if missing else "无"
            out.append(("E", "E_CAPABILITY_EVIDENCE_MISSING",
                        f"{job}: {cap_id} 标为 verified 但证据不足（缺失: {detail}"
                        + (f"；文件不存在: {'、'.join(lost)}" if lost else "") + "）"))
            continue
        limit = (rec.get("limits") or {}).get("max_duration_seconds")
        if isinstance(limit, (int, float)) and isinstance(dur, (int, float)) and dur > limit:
            out.append(("E", "E_CAPABILITY_DURATION_EXCEEDED",
                        f"{job}: duration_seconds={dur} 超过 {cap_id} 已验证上限 {limit}s"))
    return out


def resolve_engine(context: dict | None, project: dict | None) -> str | None:
    for doc in (context, project):
        if isinstance(doc, dict):
            eng = (doc.get("execution") or {}).get("engine") if "execution" in doc else doc.get("engine")
            if eng:
                return str(eng).strip().lower()
    return None


def gate(project_root: Path, plan: dict, registry: dict | None, context: dict | None,
         project: dict | None) -> tuple[list, list]:
    """Whole-plan check. Returns (errors, warnings) as (severity, code, message) tuples."""
    requirements = [{"job_id": j.get("job_id"), "h3_mode": j.get("h3_mode"),
                     "duration_seconds": j.get("duration_seconds")}
                    for sc in plan.get("scenes", []) for j in sc.get("jobs", [])]
    findings = evaluate(requirements, resolve_engine(context, project), registry,
                        plan.get("status"), project_root, load_json(SCHEMA_PATH))
    registered = {c.get("capability_id") for c in (registry or {}).get("capabilities", []) if isinstance(c, dict)}
    for cap in ((context or {}).get("execution") or {}).get("capabilities") or []:
        cid = cap.get("capability_id") if isinstance(cap, dict) else cap
        if cid and cid not in registered:
            findings.append(("W", "W_CAPABILITY_DECLARED_UNREGISTERED",
                             f"execution.capabilities 声明了 {cid}，registry 中没有记录"))
    return ([f for f in findings if f[1].startswith("E_")],
            [f for f in findings if not f[1].startswith("E_")])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", help="project root (contains task/)")
    parser.add_argument("--plan", default=None, help="drama-plan.json (default task/drama/drama-plan.json)")
    parser.add_argument("--registry", default=None,
                        help="capability-registry.json (default task/common/capability-registry.json)")
    parser.add_argument("--context", default=None,
                        help="creative_context.json (default task/creative_context.json)")
    parser.add_argument("--json", action="store_true", help="machine-readable result")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    plan_path = Path(args.plan) if args.plan else root / "task/drama/drama-plan.json"
    reg_path = Path(args.registry) if args.registry else root / "task/common/capability-registry.json"
    ctx_path = Path(args.context) if args.context else root / "task/creative_context.json"

    plan = load_json(plan_path) if plan_path.is_file() else None
    if not isinstance(plan, dict):
        print(f"CAPABILITY-READY FAIL\n  - plan: 无法读取 {plan_path}", file=sys.stderr)
        return 1
    registry = load_json(reg_path) if reg_path.is_file() else None
    context = load_json(ctx_path) if ctx_path.is_file() else None
    project = load_json(root / "project.json") if (root / "project.json").is_file() else None
    engine = resolve_engine(context, project)

    errors, warnings = gate(root, plan, registry, context, project)
    if args.json:
        print(json.dumps({"ok": not errors, "engine": engine,
                          "jobs": sum(len(sc.get("jobs", [])) for sc in plan.get("scenes", [])),
                          "registry": str(reg_path), "errors": errors, "warnings": warnings},
                         ensure_ascii=False, indent=2))
    else:
        print("CAPABILITY-READY OK" if not errors else "CAPABILITY-READY FAIL")
        for sev, code, msg in errors + warnings:
            print(f"  {'- ' if sev == 'E' else 'WARN '}{code}: {msg}")
        print(f"事实：plan status={plan.get('status')!r}，engine={engine or '未声明'}，registry={reg_path}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
