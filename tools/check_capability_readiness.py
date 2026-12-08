#!/usr/bin/env python3
"""Capability Readiness Gate (drama route) - runs after DESIGN-CONTRACT-PASS and
before any Job context / H3 prompt compilation.

  python tools/check_capability_readiness.py <project-root> [--plan <drama-plan.json>]
      [--registry <capability-registry.json>] [--context <creative_context.json>] [--json]

What it checks (structured design facts only, never prompt keywords):

  - every Job's `h3_mode` maps to one required capability id: `video.h3.<mode>`
  - the execution engine comes from `task/creative_context.json` -> execution.engine
    (fallback: `project.json` -> engine); the registry record must have that provider
  - the matching record must exist and be `status=verified` (unverified / degraded /
    unavailable all block)
  - when a verified record declares `limits.max_duration_seconds`, no Job may exceed it
  - W: `execution.capabilities` ids with no registry record at all
  - W: known_limits of the records in use are echoed for the reviewer

Error families (blocking, exit 1): E_REGISTRY_SCHEMA / E_CAPABILITY_ENGINE_UNKNOWN /
E_CAPABILITY_MISSING / E_CAPABILITY_PROVIDER_MISMATCH / E_CAPABILITY_UNVERIFIED /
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
BLOCKING = ("E_",)


def required_capability_id(h3_mode: str) -> str:
    return f"video.h3.{(h3_mode or '').strip().lower()}"


def load_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def resolve_engine(context: dict | None, project: dict | None) -> str | None:
    for doc in (context, project):
        if isinstance(doc, dict):
            eng = (doc.get("execution") or {}).get("engine") if "execution" in doc else doc.get("engine")
            if eng:
                return str(eng).strip().lower()
    return None


def evaluate(requirements: list[dict], engine: str | None, registry: dict | None) -> list[tuple[str, str, str]]:
    """requirements: [{job_id, h3_mode, duration_seconds}]. Returns [(severity, code, message)]."""
    out: list[tuple[str, str, str]] = []
    caps = []
    if registry is None:
        out.append(("E", "E_REGISTRY_SCHEMA", "capability-registry.json 不存在或不是合法 JSON"))
    elif registry.get("schema_version") != SCHEMA_VERSION or not isinstance(registry.get("capabilities"), list):
        out.append(("E", "E_REGISTRY_SCHEMA", f"schema_version 必须为 {SCHEMA_VERSION} 且 capabilities 为列表"))
    else:
        caps = [c for c in registry.get("capabilities", []) if isinstance(c, dict)]

    if not engine:
        out.append(("E", "E_CAPABILITY_ENGINE_UNKNOWN",
                    "execution.engine 未声明（task/creative_context.json 或 project.json），无法匹配 provider"))
    seen: set[str] = set()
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
        if cap_id not in seen:
            seen.add(cap_id)
            for lim in rec.get("known_limits") or []:
                out.append(("W", "W_CAPABILITY_KNOWN_LIMIT", f"{cap_id}: {lim}"))
        status = rec.get("status")
        if status != "verified":
            out.append(("E", "E_CAPABILITY_UNVERIFIED",
                        f"{job}: {cap_id} 的 status={status}，只有 verified 可进入提示词编译；"
                        "status 只能由真实生成证据升级"))
            continue
        limit = (rec.get("limits") or {}).get("max_duration_seconds")
        if isinstance(limit, (int, float)) and isinstance(dur, (int, float)) and dur > limit:
            out.append(("E", "E_CAPABILITY_DURATION_EXCEEDED",
                        f"{job}: duration_seconds={dur} 超过 {cap_id} 已验证上限 {limit}s"))
    return out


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

    requirements: list[dict] = []
    for sc in plan.get("scenes", []):
        for j in sc.get("jobs", []):
            requirements.append({"job_id": j.get("job_id"), "h3_mode": j.get("h3_mode"),
                                 "duration_seconds": j.get("duration_seconds")})

    findings = evaluate(requirements, engine, registry)
    registered = {c.get("capability_id") for c in (registry or {}).get("capabilities", []) if isinstance(c, dict)}
    declared = ((context or {}).get("execution") or {}).get("capabilities") or []
    for cap in declared:
        cid = cap.get("capability_id") if isinstance(cap, dict) else cap
        if cid and cid not in registered:
            findings.append(("W", "W_CAPABILITY_DECLARED_UNREGISTERED",
                             f"execution.capabilities 声明了 {cid}，registry 中没有记录"))

    errors = [f for f in findings if f[1].startswith(BLOCKING)]
    warnings = [f for f in findings if not f[1].startswith(BLOCKING)]
    if args.json:
        print(json.dumps({"ok": not errors, "engine": engine, "jobs": len(requirements),
                          "registry": str(reg_path), "errors": errors, "warnings": warnings},
                         ensure_ascii=False, indent=2))
    else:
        print("CAPABILITY-READY OK" if not errors else "CAPABILITY-READY FAIL")
        for sev, code, msg in findings:
            print(f"  {'- ' if sev == 'E' else 'WARN '}{code}: {msg}")
        print(f"事实：jobs={len(requirements)}，engine={engine or '未声明'}，registry={reg_path}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
