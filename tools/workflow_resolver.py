#!/usr/bin/env python3
"""Workflow Resolver —— 把导演需求确定性映射到 Workflow Profile（只读）。

按规格 v3 §5：五阶段算法 + 开放世界能力规则 + 可审计输出。
**纯静态**：只读 profiles/ 与 catalog，不启动 ComfyUI/Tela、不提交生成、不占 GPU。

选择优先级（禁止字母序/文件名序/最高 revision 当默认依据）：
  1. 用户或项目明确固定的 Profile
  2. 项目配置的默认 Profile
  3. 唯一满足全部条件的候选
  4. 多个仍满足 → 返回候选与差异，交用户/导演决策

用法：
  python tools/workflow_resolver.py resolve --request <request.json> [--json]
  python tools/workflow_resolver.py validate-derived --record <derived.json>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
from workflow_profile import (  # noqa: E402
    PROFILE_DIR, STRATEGY_DIR, PROFILE_SCHEMA, CATALOG, MODELS, RECIPES,
    _load, _sha, check_profile, check_all,
)

EVIDENCE_ORDER = ("documented", "static_verified", "build_verified",
                  "runtime_verified", "visual_verified")
CAP_STATUS = ("supported", "partial", "unsupported", "unknown")


class ResolveError(ValueError):
    pass


def _engine_of(profile: dict) -> str:
    return (profile.get("engine") or {}).get("id", "")


def _capability_status(profile: dict, cap_id: str) -> str:
    """开放世界：未声明 = unknown；partial 不是完整支持。"""
    for cr in profile.get("capability_realization", []):
        if cr.get("capability_id") == cap_id:
            return cr.get("status", "unknown")
    return "unknown"


def _evidence_meets(profile: dict, stage: str, required: str | None) -> bool:
    if not required or required == "unknown":
        return True
    actual = (profile.get("evidence") or {}).get(stage, {}).get("level", "unknown")
    if actual == "unknown":
        return False
    return EVIDENCE_ORDER.index(actual) >= EVIDENCE_ORDER.index(required)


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


def resolve(request: dict) -> dict:
    """五阶段映射：读约束 → 硬过滤 → 证据门槛 → 唯一性 → 决策记录。"""
    project = request.get("project") or {}
    director = request.get("director_requirements") or {}
    model = request.get("model") or {}
    execution = request.get("execution") or {}
    selection = request.get("selection") or {}

    engine_lock = project.get("engine_lock")
    if not engine_lock:
        raise ResolveError("[input] project.engine_lock 缺失；不允许猜引擎")
    model_id = model.get("profile_id")
    if not model_id:
        raise ResolveError("[input] model.profile_id 缺失")
    strategy_id = execution.get("strategy_id") or "independent_segment_generation"
    required_caps = list(director.get("required_capabilities") or [])
    optional_caps = list(director.get("optional_capabilities") or [])
    required_evidence = selection.get("required_evidence") or {}

    caps, models, recipes = _known_ids()
    if model_id not in models:
        raise ResolveError(f"[input] model.profile_id 不存在：{model_id}")
    for cid in required_caps + optional_caps:
        if cid not in caps:
            raise ResolveError(f"[input] DICI 能力不存在：{cid}")

    strategy_path = STRATEGY_DIR / f"{strategy_id}.json"
    if not strategy_path.is_file():
        raise ResolveError(f"[input] Execution Strategy 不存在：{strategy_id}")
    strategy = _load(strategy_path)
    if engine_lock not in strategy.get("requirements", {}).get("engine", []):
        raise ResolveError(f"[strategy] {strategy_id} 不支持引擎 {engine_lock}")
    for rid in strategy.get("requirements", {}).get("recipes", []):
        if rid not in recipes:
            raise ResolveError(f"[strategy] {strategy_id} 引用的 Recipe 不存在：{rid}")

    # ---- 阶段 1+2：硬条件过滤 ------------------------------------------------
    candidates: list[dict] = []
    rejected_hard: list[dict] = []
    for p in sorted(PROFILE_DIR.glob("*.json")):
        profile = _load(p)
        reasons: list[str] = []
        rejected: list[str] = []

        def drop(why: str) -> None:
            rejected_hard.append({"id": profile["id"], "reasons": [why] + rejected})

        if _engine_of(profile) != engine_lock:
            drop(f"engine_mismatch({_engine_of(profile)})")
            continue
        if model_id not in profile.get("model_compatibility", {}).get("profiles", []):
            drop("model_profile_incompatible")
            continue
        # Strategy 兼容：Profile 声明支持，或 Strategy 声明兼容该 Profile
        supported = profile.get("compatibility", {}).get("execution_strategies", [])
        strat_compatible = strategy.get("compatible_profiles", [])
        if strategy_id not in supported and profile["id"] not in strat_compatible:
            drop("strategy_incompatible")
            continue
        if "addguide" in strategy_id and "cf.addguide_continuation" in \
                profile.get("compatibility", {}).get("not_supported_strategies", []):
            drop("strategy_explicitly_unsupported")
            continue
        if profile.get("lifecycle") == "deprecated":
            drop("deprecated")
            continue
        if profile.get("lifecycle") == "candidate":
            drop("candidate_not_auto_selectable")
            continue
        # 开放世界能力规则：必需能力 supported 才满足；partial 只在无限制条件时算满足
        cap_ok = True
        for cid in required_caps:
            st = _capability_status(profile, cid)
            if st == "supported":
                reasons.append(f"capability_supported:{cid}")
            else:
                rejected.append(f"required_capability_{st}:{cid}")
                cap_ok = False
        for cid in optional_caps:
            if _capability_status(profile, cid) != "supported":
                reasons.append(f"optional_capability_unmet_{_capability_status(profile, cid)}:{cid}")
        if not cap_ok:
            rejected_hard.append({"id": profile["id"], "reasons": rejected})
            continue
        reasons += ["engine_compatible", "model_compatible", "strategy_compatible"]
        candidates.append({"profile": profile, "reasons": reasons,
                           "rejected": rejected, "cap_ok": True})

    # ---- 阶段 3：证据门槛过滤 ------------------------------------------------
    passing = []
    for c in candidates:
        failed = [s for s in ("static_analysis", "build", "runtime", "visual")
                  if not _evidence_meets(c["profile"], s, required_evidence.get(s))]
        if failed:
            c["rejected"].append("evidence_below_threshold:" + ",".join(failed))
        else:
            c["evidence_passed"] = True
            passing.append(c)

    rejected_all = rejected_hard + [
        {"id": c["profile"]["id"], "reasons": c["rejected"]}
        for c in candidates if not c.get("evidence_passed")]

    # ---- 阶段 4：唯一性判断（固定 > 默认 > 唯一 > 交用户）-------------------
    fixed = selection.get("preferred_profile_id") or project.get("profile_id")
    default = project.get("default_profile_id")
    status = "resolved"
    chosen = None
    if fixed:
        matched = [c for c in passing if c["profile"]["id"] == fixed]
        if not matched:
            raise ResolveError(f"[selection] 固定的 Profile {fixed!r} 不在通过候选中；"
                               "不允许静默换用其他 Profile")
        chosen = matched[0]
        chosen["reasons"].insert(0, "explicitly_fixed_by_user_or_project")
    elif default:
        matched = [c for c in passing if c["profile"]["id"] == default]
        if matched:
            chosen = matched[0]
            chosen["reasons"].insert(0, "project_default_profile")
        # 项目默认不可用 → 落到唯一候选判断，不报错
    if chosen is None:
        if len(passing) == 1:
            chosen = passing[0]
        elif not passing:
            return {
                "status": "unresolved",
                "reason": "no_candidate_meets_all_constraints",
                "rejected_candidates": rejected_all,
                "required_evidence": required_evidence,
            }
        else:
            status = "needs_user_decision"
    if status == "resolved":
        p = chosen["profile"]
        result = {
            "status": status,
            "selected_profile": {"id": p["id"], "revision": p.get("revision")},
            "selected_strategy": {"id": strategy_id},
            "evidence_check": {"passed": True},
            "rejected_candidates": rejected_all,
            "reasons": chosen["reasons"],
        }
    else:
        result = {
            "status": status,
            "candidates": [
                {"id": c["profile"]["id"], "revision": c["profile"].get("revision"),
                 "reasons": c["reasons"]} for c in passing],
            "rejected_candidates": rejected_all,
            "note": "多个 Profile 满足全部条件；按规格不得静默选择，交用户/导演决策",
        }
    # 项目锁定信息随结果返回，便于复现
    lock = next((c["profile"].get("project_lock") for c in passing
                 if c["profile"].get("project_lock")), None)
    if lock:
        result["project_lock"] = lock
    return result


def validate_derived(record: dict) -> dict:
    """校验 Recipe 派生产物记录（P0-3），不执行变换本身。"""
    errors: list[str] = []
    base = record.get("base_profile") or {}
    profile_path = PROFILE_DIR / f"{base.get('id', '')}.json"
    if not profile_path.is_file():
        errors.append(f"[derived] 基础 Profile 不存在：{base.get('id')}")
    else:
        p = _load(profile_path)
        if p.get("revision") != base.get("revision"):
            errors.append(f"[derived] 基础 Profile revision 不匹配："
                          f"记录 {base.get('revision')} / 实际 {p.get('revision')}")
        for t in record.get("transformations") or []:
            rid = t.get("recipe_id")
            if rid not in (p.get("compatibility", {}).get("recipe_refs") or []):
                errors.append(f"[derived] Recipe {rid} 未声明兼容基础 Profile "
                              f"{p['id']}@{p.get('revision')}")
        if not (record.get("validation") or {}).get("base_profile_verified"):
            errors.append("[derived] base_profile_verified 必须为 true")
    art = record.get("executable_artifact") or {}
    sig = art.get("graph_signature") or {}
    if sig.get("algorithm") != "canonical_workflow_graph":
        errors.append("[derived] graph_signature.algorithm 必须是 canonical_workflow_graph")
    sha = art.get("sha256")
    if not sha or not re.fullmatch(r"[0-9a-f]{64}", sha):
        errors.append("[derived] 派生产物 sha256 缺失或非法")
    for k in ("base_profile_verified", "recipe_compatible", "derived_graph_verified"):
        if not (record.get("validation") or {}).get(k):
            errors.append(f"[derived] validation.{k} 必须为 true")
    return {"ok": not errors, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Workflow Resolver（只读、确定性）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("resolve")
    r.add_argument("--request", required=True)
    r.set_defaults(func=lambda a: _run_resolve(a.request))
    d = sub.add_parser("validate-derived")
    d.add_argument("--record", required=True)
    d.set_defaults(func=lambda a: _run_derived(a.record))
    args = ap.parse_args(argv)
    return args.func(args)


def _run_resolve(path: str) -> int:
    req = _load(Path(path))
    try:
        result = resolve(req)
    except ResolveError as exc:
        print(json.dumps({"status": "error", "error": str(exc)},
                         ensure_ascii=False, indent=1))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0 if result["status"] == "resolved" else 1


def _run_derived(path: str) -> int:
    result = validate_derived(_load(Path(path)))
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
