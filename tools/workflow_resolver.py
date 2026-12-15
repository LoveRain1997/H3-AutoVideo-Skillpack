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
    _load, _sha, check_profile, check_all, execution_eligibility,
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
    # P0-2：Strategy lifecycle 独立校验，不与 Profile 互相继承
    strat_lifecycle = strategy.get("lifecycle", "candidate")
    if strat_lifecycle == "deprecated":
        raise ResolveError(f"[strategy] {strategy_id} 已 deprecated，不得用于新 Job 自动选择")
    if strat_lifecycle == "candidate":
        raise ResolveError(f"[strategy] {strategy_id} 是 candidate，只能用于分析/测试/候选展示，"
                           "不得自动执行；需先升级为 active")
    if engine_lock not in strategy.get("requirements", {}).get("engine", []):
        raise ResolveError(f"[strategy] {strategy_id} 不支持引擎 {engine_lock}")
    strategy_recipes = list(strategy.get("requirements", {}).get("recipes") or [])
    for rid in strategy_recipes:
        if rid not in recipes:
            raise ResolveError(f"[strategy] {strategy_id} 引用的 Recipe 不存在：{rid}")
    # 兼容关系的唯一权威：requirements.workflow_profile（基础 Profile 约束）
    strategy_base_profiles = list(
        strategy.get("requirements", {}).get("workflow_profile") or [])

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
        # Strategy 兼容（P0-1）：唯一权威是 requirements.workflow_profile。
        # 两条合法路径：
        #  A) 直接支持：Profile.compatibility.execution_strategies 含该策略；
        #  B) 派生支持：Strategy 要求某基础 Profile + Recipe，且基础 Profile 在
        #     recipe_refs 中声明允许这些 Recipe。此时**基础图本身不被误判为支持
        #     AddGuide**，选择结果会带 derived_requirement，须经派生验证后才执行。
        supported = profile.get("compatibility", {}).get("execution_strategies", [])
        profile_recipes = profile.get("compatibility", {}).get("recipe_refs") or []
        derived_ok = (profile["id"] in strategy_base_profiles
                      and bool(strategy_recipes)
                      and all(r in profile_recipes for r in strategy_recipes))
        if strategy_id not in supported and not derived_ok:
            drop("strategy_incompatible:no_direct_support_and_recipe_not_allowed")
            continue
        if strategy_id in supported and strategy_id in \
                profile.get("compatibility", {}).get("not_supported_strategies", []):
            drop("strategy_contradiction:supported_and_not_supported")
            continue
        if derived_ok:
            reasons.append("strategy_via_derived_recipe:" + ",".join(strategy_recipes))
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

    # ---- 阶段 3.2：执行资格（与 check_profile 同源，不是第二套规则）--------
    # 校验器判不合格的 Profile 不得被 Resolver 选中；逐条给出拒绝原因，
    # 不静默换用其他实现。复用 execution_eligibility()：Schema、产物真实性、
    # 图签名、Binding 可定位、active 证据门槛。
    for c in passing:
        why = execution_eligibility(c["profile"])
        if why:
            c["eligible"] = False
            c["rejected"].extend(f"execution_ineligible:{w}" for w in why)
    passing = [c for c in passing if c.get("eligible") is not False]

    rejected_all = rejected_hard + [
        {"id": c["profile"]["id"], "reasons": c["rejected"]}
        for c in candidates
        if not c.get("evidence_passed") or c.get("eligible") is False]

    # ---- 阶段 3.5：项目锁定先于唯一性判断参与候选过滤 ------------------------
    # 锁定的 Profile 若不在通过候选中 → unresolved（不是 needs_user_decision），
    # 因为项目已经表达过选择，不允许静默换用。
    locked = selection.get("locked_profile") or {}
    if locked.get("id"):
        locked_id = locked["id"]
        passing = [c for c in passing if c["profile"]["id"] == locked_id]
        if not passing:
            return {
                "status": "unresolved",
                "reason": "locked_profile_not_among_eligible",
                "locked_profile": locked,
                "rejected_candidates": rejected_all,
                "note": f"项目锁定 {locked_id} 未通过硬条件/能力/证据门槛/执行资格；"
                        "不得静默换用其他 Profile",
            }
        if locked.get("revision"):
            passing = [c for c in passing
                       if c["profile"].get("revision") == locked["revision"]]
            if not passing:
                return {
                    "status": "unresolved",
                    "reason": "locked_revision_mismatch",
                    "locked_profile": locked,
                    "rejected_candidates": rejected_all,
                }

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
        derived = [r for r in chosen["reasons"]
                   if r.startswith("strategy_via_derived_recipe:")]
        result = {
            "status": status,
            "selected_profile": {"id": p["id"], "revision": p.get("revision")},
            "selected_strategy": {"id": strategy_id},
            "evidence_check": {"passed": True},
            "rejected_candidates": rejected_all,
            "reasons": chosen["reasons"],
        }
        if derived:
            # 派生策略：基础图本身不具备该能力，必须经派生验证后才可执行。
            result["derived_requirement"] = {
                "base_profile": {"id": p["id"], "revision": p.get("revision")},
                "required_recipes": strategy_recipes,
                "must_validate_derived_artifact": True,
                "note": "基础图未应用 Recipe 前不具备该策略能力；"
                        "须用 tools/workflow_resolver.py validate-derived-artifact 验证实际产物",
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
    # 项目锁定（P1）：输入锁定**始终**针对选中 Profile 强制校验——
    # 哈希锁定项**重算真实文件**，不比较 Profile JSON 的声明值
    # （文件改了但 Profile 没更新时，声明值比较会漏检）。
    if status == "resolved":
        in_lock = selection.get("locked_profile") or {}
        if in_lock:
            if in_lock.get("id") != p["id"]:
                raise ResolveError(f"[selection] 输入锁定的 Profile（{in_lock.get('id')}）"
                                   f"与选中项（{p['id']}）不一致；不得静默换用")
            if in_lock.get("revision") and in_lock["revision"] != p.get("revision"):
                raise ResolveError(f"[selection] 输入锁定 revision（{in_lock['revision']}）"
                                   f"与选中 Profile 当前 revision（{p.get('revision')}）不符；"
                                   "项目复现锁定不得被静默升级")
            verified_locks: list[str] = []
            for kind, key in (("source", "source_sha256"),
                              ("executable", "executable_sha256")):
                want = in_lock.get(key)
                if not want:
                    continue  # 未提供该项锁定值 → 不声称该项已锁定验证
                art = (p.get("artifacts") or {}).get(kind) or {}
                rel = art.get("file") or ""
                path = REPO / rel
                if (not rel or rel.startswith("UPSTREAM_NOT_BUNDLED")
                        or not path.is_file()):
                    raise ResolveError(f"[selection] 输入锁定 {key}，但选中 Profile 的 "
                                       f"{kind} 产物不存在（{rel or '缺失'}）；"
                                       "锁定的产物无法核验时必须阻断，不得声称已锁定")
                actual = hashlib.sha256(path.read_bytes()).hexdigest()
                if actual != want:
                    raise ResolveError(f"[selection] 输入锁定 {key} 与真实文件不符："
                                       f"锁 {want} / 实际 {actual}；"
                                       "产物哈希锁定不匹配必须阻断，不得忽略")
                verified_locks.append(key)
            result["lock_verification"] = {
                "verified": verified_locks,
                "not_locked": [k for k in ("source_sha256", "executable_sha256")
                               if not in_lock.get(k)],
                "note": "只声称实际重算过文件的锁定项；未提供锁定值的项目如实列出",
            }
        lock = p.get("project_lock")
        if lock:
            result["project_lock"] = lock
    return result


def validate_derived_record(record: dict) -> dict:
    """只校验派生**记录**结构与声明一致性（P0-3）。

    不读取真实产物、不接受自报 verified 作为验证结论。
    真实产物验证用 validate_derived_artifact()。
    """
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
    art = record.get("executable_artifact") or {}
    sig = art.get("graph_signature") or {}
    if sig.get("algorithm") != "canonical_workflow_graph":
        errors.append("[derived] graph_signature.algorithm 必须是 canonical_workflow_graph")
    sha = art.get("sha256")
    if not sha or not re.fullmatch(r"[0-9a-f]{64}", sha):
        errors.append("[derived] 派生产物 sha256 字段缺失或格式非法（未验证文件是否存在）")
    # validation 布尔只是记录声明，不作为验证结论；真实检查见 validate_derived_artifact
    return {"ok": not errors, "errors": errors,
            "scope": "record_only",
            "note": "只检查记录一致性；自报 validation.* 不代表产物已验证"}


def validate_derived_artifact(record: dict, *, repo_root: Path | None = None) -> dict:
    """验证真实派生产物（P0-4）：重新算 SHA-256 与图签名，不信任自报布尔。

    要求记录中给出 executable_artifact.file（相对仓库路径）；读取真实文件：
      * sha256 必须与记录一致；
      * graph_signature.value 必须与规范化后真实图签名一致（若算法可用）；
      * 基础 Profile 存在且 revision 匹配；Recipe 在允许列表内（复用记录检查）。
    """
    errors: list[str] = []
    record_result = validate_derived_record(record)
    errors += [e for e in record_result["errors"]
               if "sha256 字段缺失或格式非法" not in e]  # 真实验证会重算，不依赖声明格式
    art = record.get("executable_artifact") or {}
    rel = art.get("file")
    if not rel:
        errors.append("[artifact] executable_artifact.file 缺失；无法读取真实产物，"
                      "不得用自报 verified 代替验证")
        return {"ok": False, "errors": errors, "scope": "artifact"}
    root = repo_root or REPO
    path = root / rel
    if not path.is_file():
        errors.append(f"[artifact] 派生产物文件不存在：{rel}")
        return {"ok": False, "errors": errors, "scope": "artifact"}
    actual_sha = hashlib.sha256(path.read_bytes()).hexdigest()
    claimed = art.get("sha256")
    if not claimed or not re.fullmatch(r"[0-9a-f]{64}", claimed):
        # 真实产物验证阶段不允许缺声明：必须明确记录期望哈希才能核对
        errors.append("[artifact] executable_artifact.sha256 缺失或非法；"
                      "产物验证必须声明期望哈希，不得以\"文件存在\"代替")
    elif actual_sha != claimed:
        errors.append(f"[artifact] sha256 与真实文件不符：声明 {claimed} / 实际 {actual_sha}")
    # 真实图签名：用通用规范化签名（canonical_workflow_graph v1）重算。
    # PENDING / 缺失都不算通过——签名未定 = 产物未验证，不得假阳性。
    claimed_sig = (art.get("graph_signature") or {}).get("value")
    if not claimed_sig or claimed_sig.upper().startswith("PENDING"):
        errors.append(f"[artifact] graph_signature 未定（{claimed_sig or '缺失'}）；"
                      "签名未定 = 产物未验证，不得返回 ok")
    else:
        try:
            from sigma_schedule import load_workflow  # noqa: PLC0415  仅做 UI→API 视图转换
            from workflow_signature import graph_signature as generic_signature  # noqa: PLC0415
            graph, _fmt = load_workflow(path)
            actual_sig = generic_signature(graph)
            if claimed_sig != actual_sig:
                errors.append(f"[artifact] 图签名与真实产物不符："
                              f"声明 {claimed_sig} / 实际 {actual_sig}")
        except (json.JSONDecodeError, ImportError, TypeError, ValueError,
                FileNotFoundError) as exc:
            errors.append(f"[artifact] 无法重算图签名：{exc}")
    return {"ok": not errors, "errors": errors, "scope": "artifact",
            "actual_sha256": actual_sha}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Workflow Resolver（只读、确定性）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("resolve")
    r.add_argument("--request", required=True)
    r.set_defaults(func=lambda a: _run_resolve(a.request))
    d = sub.add_parser("validate-derived-record")
    d.add_argument("--record", required=True)
    d.set_defaults(func=lambda a: _run_derived(a.record, artifact=False))
    da = sub.add_parser("validate-derived-artifact")
    da.add_argument("--record", required=True)
    da.set_defaults(func=lambda a: _run_derived(a.record, artifact=True))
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


def _run_derived(path: str, *, artifact: bool) -> int:
    record = _load(Path(path))
    result = (validate_derived_artifact(record) if artifact
              else validate_derived_record(record))
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
