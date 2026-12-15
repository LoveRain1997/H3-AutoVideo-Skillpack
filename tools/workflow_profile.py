#!/usr/bin/env python3
"""Workflow Profile 只读校验器（workflow-profile/v1）。

纯静态：只读文件、算哈希、校验 schema/ID 引用/证据门槛/职责边界。
**不启动 ComfyUI / Tela、不提交生成、不占 GPU。**

校验层：
  schema      Profile/Strategy 合同符合各自 schema
  artifact    source/executable 文件存在；sha256 与磁盘一致（PENDING_* 如实报未定）
  reference   model profile / DICI capability / recipe / strategy ID 真实存在
  signature   通用图签名算法版本与占位符状态（canonical_workflow_graph v1 未落地→报未定）
  evidence    证据等级分层；静态通过不得冒充 runtime/visual；candidate 不得当 active 用
  boundary    Windowed 不建独立 Profile；AddGuide 是 Strategy+Recipe；Capability/Profile 不混

用法：
  python tools/workflow_profile.py list
  python tools/workflow_profile.py check [--strict]
  python tools/workflow_profile.py show --id cf.h3.ref2va.standard
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PROFILE_DIR = REPO / "profiles" / "workflows"
STRATEGY_DIR = REPO / "profiles" / "strategies"
PROFILE_SCHEMA = REPO / "core" / "schemas" / "workflow-profile.schema.json"
CATALOG = REPO / "core" / "abstraction" / "capability-catalog.json"
MODELS = REPO / "references" / "model-profiles" / "catalog.json"
RECIPES = REPO / "skills" / "python-script-generator" / "references" / "workflow-recipes.md"

LEVELS = ("documented", "static_verified", "build_verified",
          "runtime_verified", "visual_verified", "unknown")
STRATEGY_SCHEMA = REPO / "core" / "schemas" / "execution-strategy.schema.json"


def known_strategy_ids() -> set[str]:
    """策略文件是事实源，不再硬编码 STRATEGY_LEVELS 常量。"""
    return {_load(p).get("id") for p in STRATEGY_DIR.glob("*.json")
            if _load(p).get("id")}


PENDING = re.compile(r"^PENDING")


class ProfileError(ValueError):
    pass


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def list_profiles() -> dict:
    profiles = [_load(p) for p in sorted(PROFILE_DIR.glob("*.json"))]
    strategies = [_load(p) for p in sorted(STRATEGY_DIR.glob("*.json"))]
    return {"profiles": profiles, "strategies": strategies}


def _known_ids() -> tuple[set[str], set[str], set[str]]:
    caps = {c["id"] for cat in _load(CATALOG).get("categories", [])
            for c in cat.get("capabilities", [])}
    models: set[str] = set()

    def walk(o):
        if isinstance(o, dict):
            v = o.get("id")
            if isinstance(v, str) and v:
                models.add(v)
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    walk(_load(MODELS))
    recipes = set(re.findall(r"^### (R-\d+)：", RECIPES.read_text(encoding="utf-8"),
                             re.MULTILINE))
    return caps, models, recipes


def _check_evidence(ev: dict, label: str, errors: list[str], warnings: list[str]) -> None:
    for stage in ("static_analysis", "build", "runtime", "visual"):
        level = (ev.get(stage) or {}).get("level")
        if level not in LEVELS:
            errors.append(f"[evidence] {label}.{stage} 非法等级 {level!r}")
    # 分层不可越级：没有 build/runtime 证据却写 visual_verified
    if ev.get("visual", {}).get("level") == "visual_verified":
        if ev.get("runtime", {}).get("level") not in ("runtime_verified", "visual_verified"):
            errors.append(f"[evidence] {label} visual_verified 必须有 runtime_verified 前置")


def check_profile(profile: dict, *, strict: bool = False) -> tuple[list[str], list[str]]:
    """校验单个 Profile，返回 (errors, warnings)。strict 把 PENDING 视为 error。"""
    errors: list[str] = []
    warnings: list[str] = []
    pid = profile.get("id", "?")
    try:
        import jsonschema
        schema = _load(PROFILE_SCHEMA)
        jsonschema.validate(profile, schema)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"[schema] {pid}: {exc}")
        return errors, warnings

    caps, models, recipes = _known_ids()

    # artifact：文件存在 + 哈希一致；PENDING 占位如实报
    for kind in ("source", "executable"):
        art = (profile.get("artifacts") or {}).get(kind)
        if not art:
            if kind == "executable":
                warnings.append(f"[artifact] {pid} 无 executable 产物：源文件需派生后才可校验，"
                                "不得声称可执行图已验证")
            continue
        rel = art.get("file") or ""
        if rel.startswith("UPSTREAM_NOT_BUNDLED/"):
            msg = (f"[artifact] {pid}.{kind} 上游原件未随包：{rel}；"
                   "取得原件并派生后才能声明签名或验证结论")
            if profile.get("lifecycle") == "active" or strict:
                errors.append(msg)
            else:
                warnings.append(msg)
            continue
        p = REPO / rel
        if not p.is_file():
            errors.append(f"[artifact] {pid}.{kind} 文件不存在：{rel}")
            continue
        claim = art.get("sha256")
        if not claim or PENDING.match(claim):
            (errors if strict else warnings).append(
                f"[artifact] {pid}.{kind}.sha256 未定（PENDING）；文件存在但哈希未固定")
        elif claim != _sha(p):
            errors.append(f"[artifact] {pid}.{kind}.sha256 与磁盘不一致：{rel}")

    sig = profile.get("signature") or {}
    if sig.get("algorithm") != "canonical_workflow_graph":
        errors.append(f"[signature] {pid} 算法必须是 canonical_workflow_graph")
    if PENDING.match(sig.get("value") or ""):
        (errors if strict else warnings).append(
            f"[signature] {pid} 通用图签名未定；canonical_workflow_graph v1 未落地前"
            "不得据此校验工作流变更")

    for mid in profile.get("model_compatibility", {}).get("profiles", []):
        if mid not in models:
            errors.append(f"[reference] {pid} Model Profile 不存在：{mid}")
    for cr in profile.get("capability_realization", []):
        if cr.get("capability_id") not in caps:
            errors.append(f"[reference] {pid} DICI 能力不存在：{cr.get('capability_id')}")
    for rid in profile.get("compatibility", {}).get("recipe_refs", []):
        if rid not in recipes:
            errors.append(f"[reference] {pid} Recipe 不存在：{rid}")
    for sid in profile.get("compatibility", {}).get("execution_strategies", []):
        if sid not in known_strategy_ids():
            errors.append(f"[reference] {pid} Strategy 非法或未在策略文件中定义：{sid}")

    _check_evidence(profile.get("evidence") or {}, pid, errors, warnings)

    # 职责边界
    if "windowed" in pid.lower():
        errors.append(f"[boundary] {pid} Windowed 是 Execution Strategy，不应是 Profile；"
                      "除非有独立拓扑/接口证据")
    if "addguide" in pid.lower():
        errors.append(f"[boundary] {pid} AddGuide 是 Strategy + Recipe，不应是独立 Profile；"
                      "除非形成独立可执行图")

    if profile.get("lifecycle") == "active":
        ev = profile.get("evidence") or {}
        if any((ev.get(s) or {}).get("level") == "unknown"
               for s in ("build", "runtime")):
            errors.append(f"[evidence] {pid} lifecycle=active 但 build/runtime 证据未定")
    return errors, warnings


def check_all(*, strict: bool = False) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    for p in sorted(PROFILE_DIR.glob("*.json")):
        e, w = check_profile(_load(p), strict=strict)
        errors += e
        warnings += w
    schema = _load(STRATEGY_SCHEMA)
    import jsonschema
    known = known_strategy_ids()
    caps, models, recipes = _known_ids()
    for p in sorted(STRATEGY_DIR.glob("*.json")):
        s = _load(p)
        # 真正的 Strategy Schema 校验（P1）
        errs = list(jsonschema.Draft202012Validator(schema).iter_errors(s))
        for e in errs:
            errors.append(f"[schema] {p.name}: {e.message}")
        if not s.get("id") or s["id"] not in known:
            errors.append(f"[reference] {p.name} Strategy ID 缺失或重复：{s.get('id')}")
        # 引用一致性：requirements 中引用的实体必须真实存在
        req = s.get("requirements") or {}
        for mid in req.get("workflow_profile") or []:
            if not (PROFILE_DIR / f"{mid}.json").is_file():
                errors.append(f"[reference] {p.name} 引用 Profile 不存在：{mid}")
        for rid in req.get("recipes") or []:
            if rid not in recipes:
                errors.append(f"[reference] {p.name} 引用 Recipe 不存在：{rid}")
        for eng in req.get("engine") or []:
            if eng not in ("comfyui", "tela"):
                errors.append(f"[reference] {p.name} 引用引擎非法：{eng}")
        # lifecycle 不是 active 的策略不能自动执行（只用 warning，Resolver 负责阻断）
        if s.get("lifecycle") != "active":
            warnings.append(f"[lifecycle] {s.get('id')} 非 active，Resolver 将拒绝自动选择")
    return errors, warnings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Workflow Profile 只读校验")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").set_defaults(func=lambda a: _print_list())
    chk = sub.add_parser("check")
    chk.add_argument("--strict", action="store_true")
    chk.set_defaults(func=lambda a: _print_check(strict=a.strict))
    sh = sub.add_parser("show")
    sh.add_argument("--id", required=True)
    sh.set_defaults(func=lambda a: _show(a.id))
    args = ap.parse_args(argv)
    return args.func(args)


def _print_list() -> int:
    d = list_profiles()
    for kind in ("profiles", "strategies"):
        print(f"{kind} ({len(d[kind])}):")
        for x in d[kind]:
            print(f"  {x.get('id')}  rev={x.get('revision', '-')}  "
                  f"lifecycle={x.get('lifecycle', '-')}")
    return 0


def _print_check(strict: bool) -> int:
    errors, warnings = check_all(strict=strict)
    print(json.dumps({"ok": not errors, "errors": errors, "warnings": warnings,
                      "strict": strict}, ensure_ascii=False, indent=1))
    return 1 if errors else 0


def _show(pid: str) -> int:
    for p in sorted(PROFILE_DIR.glob("*.json")):
        d = _load(p)
        if d.get("id") == pid:
            print(json.dumps(d, ensure_ascii=False, indent=1))
            return 0
    for p in sorted(STRATEGY_DIR.glob("*.json")):
        d = _load(p)
        if d.get("id") == pid:
            print(json.dumps(d, ensure_ascii=False, indent=1))
            return 0
    print(f"not found: {pid}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
