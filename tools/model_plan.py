"""AI 模型决策层：Model Profile 目录、model-plan 校验、解析与构建配置合并。

设计边界（与 references/model-selection-policy.md 对齐）：
- AI 负责「这段创作应该用什么模型路线」，脚本只负责「这个选择在本机/引擎上是否可执行」。
- Profile 是模型路线，不是工作流；CF / Tela 只是把 Profile 编译成执行参数。
- 硬需求（requirements 里为 true）只能由 native / derived 满足；limited / unknown / unsupported
  一律不满足。documented 证据只有在显式 allow_unverified 时才允许执行，且不会被升级成
  runtime_verified 或 visual_verified。
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from effective_job import merge_profile_parameters

REPO_DEFAULT = Path(__file__).resolve().parents[1]
CATALOG_REL = Path("references/model-profiles/catalog.json")
CAPABILITY_KEYS = (
    "identity_reference",
    "costume_reference",
    "scene_reference",
    "multi_reference_images",
    "first_frame_anchor",
    "last_frame_anchor",
    "native_timed_keyframe",
    "source_video_reference",
    "audio_generation",
    "windowed_long_video",
)
HARD_OK = {"native", "derived"}
ENGINE_OK = {"verified", "runtime_verified", "verified_limited", "documented"}
ENGINE_STOP = {"unavailable", "unknown"}


class ModelPlanError(ValueError):
    """model-plan 无法解析时抛出。"""


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ModelPlanError(f"文件不存在：{path}") from None
    except json.JSONDecodeError as exc:
        raise ModelPlanError(f"JSON 解析失败：{path}: {exc}") from None


def load_catalog(repo: str | Path = REPO_DEFAULT) -> dict:
    path = Path(repo) / CATALOG_REL
    doc = read_json(path)
    if not isinstance(doc, dict) or not isinstance(doc.get("profiles"), list):
        raise ModelPlanError(f"模型目录格式错误：{path}")
    # Official Ref2VA values have one technical authority: the existing Tela tier
    # table. Preserve profile IDs and evidence; never promote another tier's evidence.
    linked = [p for p in doc["profiles"] if isinstance(p, dict) and p.get("tela_official_tier")]
    if linked:
        official = read_json(Path(repo) / "templates/tela/profiles.json")["official_defaults"]["ref2va"]
        template = read_json(Path(repo) / "templates/tela/tela-video-ref2va.json")["1"]["inputs"]
        for p in linked:
            tier = official["tiers"][p["tela_official_tier"]]
            name, strength, mode = tier["lora"].rsplit(":", 2)
            expected = dict(checkpoint=tier["checkpoint"], quant=tier["quant"],
                            loras=[{"file": name, "strength": float(strength), "mode": mode, "enabled": True}],
                            **{k: official[k] for k in ("sampler", "steps", "cfg", "shift", "knots")})
            # Changing an upstream recipe must not silently inherit the old
            # profile's runtime evidence. Reconcile the registry explicitly.
            different = [key for key, value in expected.items() if p.get(key) != value]
            if different:
                raise ModelPlanError(f"{p['id']}: official tier/profile mismatch: {', '.join(different)}")
            p.update(expected)
            p["spark"] = template["spark"]
    return doc


def profile_map(catalog: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for raw in catalog.get("profiles") or []:
        if not isinstance(raw, dict):
            continue
        pid = str(raw.get("id") or "").strip()
        if not pid:
            raise ModelPlanError("模型目录存在没有 id 的 profile")
        if pid in out:
            raise ModelPlanError(f"模型目录 id 重复：{pid}")
        out[pid] = raw
    return out


def catalog_errors(catalog: dict) -> list[dict]:
    """不依赖 jsonschema 的结构体检；只查会直接影响决策的硬错误。"""
    issues: list[dict] = []
    seen: set[str] = set()
    for idx, p in enumerate(catalog.get("profiles") or []):
        if not isinstance(p, dict):
            issues.append({"code": "E_MODEL_PROFILE_INVALID", "where": f"profiles[{idx}]",
                           "message": "profile 不是对象"})
            continue
        pid = str(p.get("id") or "")
        if not pid:
            issues.append({"code": "E_MODEL_PROFILE_INVALID", "where": f"profiles[{idx}]",
                           "message": "缺 id"})
        elif pid in seen:
            issues.append({"code": "E_MODEL_PROFILE_DUPLICATE", "where": pid,
                           "message": "id 重复"})
        seen.add(pid)
        for key in ("family", "base_mode", "template_mode", "checkpoint", "capabilities",
                    "engine_support"):
            if key not in p:
                issues.append({"code": "E_MODEL_PROFILE_INVALID", "where": pid or f"profiles[{idx}]",
                               "message": f"缺字段 {key}"})
        caps = p.get("capabilities") if isinstance(p.get("capabilities"), dict) else {}
        for cap in CAPABILITY_KEYS:
            if cap not in caps:
                issues.append({"code": "E_MODEL_PROFILE_INVALID", "where": pid,
                               "message": f"capabilities 缺 {cap}"})
        eng = p.get("engine_support") if isinstance(p.get("engine_support"), dict) else {}
        for name in ("comfyui", "tela"):
            if not isinstance(eng.get(name), dict):
                issues.append({"code": "E_MODEL_PROFILE_INVALID", "where": pid,
                               "message": f"engine_support 缺 {name}"})
    return issues


def _engine_support(profile: dict, engine: str) -> dict:
    return ((profile.get("engine_support") or {}).get(engine) or {})


def _status_ok(status: str) -> bool:
    return str(status or "unknown") in HARD_OK


def profile_requirements(profile: dict, requirements: dict | None) -> list[str]:
    """返回该 profile 不能满足的硬需求列表。"""
    caps = profile.get("capabilities") or {}
    missing: list[str] = []
    for cap, needed in (requirements or {}).items():
        if not needed:
            continue
        if not _status_ok(str(caps.get(cap) or "unknown")):
            missing.append(f"{cap}={caps.get(cap) or 'unknown'}")
    return missing


def profile_problems(profile: dict, engine: str, *, allow_unverified: bool = False,
                     requirements: dict | None = None) -> list[dict]:
    pid = str(profile.get("id") or "?")
    issues: list[dict] = []
    eng = _engine_support(profile, engine)
    status = str(eng.get("status") or "unknown")
    if status in ENGINE_STOP:
        issues.append({
            "code": "E_MODEL_ENGINE_UNAVAILABLE",
            "where": pid,
            "message": f"{pid} 在 {engine} 上不可用（status={status}）",
        })
    elif status == "documented" and not allow_unverified:
        issues.append({
            "code": "E_MODEL_UNVERIFIED",
            "where": pid,
            "message": f"{pid} 在 {engine} 上只有文档/源码证据（documented），"
                       f"不是 runtime_verified；如确认试跑请在该 Job 写 allow_unverified=true",
        })
    elif status not in ENGINE_OK:
        issues.append({
            "code": "E_MODEL_ENGINE_UNKNOWN",
            "where": pid,
            "message": f"{pid} 在 {engine} 上证据不足（status={status}）",
        })
    missing = profile_requirements(profile, requirements)
    if missing:
        issues.append({
            "code": "E_MODEL_HARD_REQUIREMENT",
            "where": pid,
            "message": f"{pid} 不满足硬需求：" + "、".join(missing),
        })
    return issues


def check_plan(plan: dict, catalog: dict, *, engine: str | None = None,
               scene_ids: list[str] | None = None) -> list[dict]:
    """校验 model-plan。只做确定性检查，不评价艺术选择。"""
    if not isinstance(plan, dict):
        return [{"code": "E_MODEL_PLAN_INVALID", "where": "plan", "message": "不是对象"}]
    issues: list[dict] = []
    plan_engine = str(plan.get("engine") or "")
    if plan_engine not in ("comfyui", "tela"):
        issues.append({"code": "E_MODEL_PLAN_ENGINE", "where": "engine",
                       "message": "engine 只能是 comfyui / tela"})
    if engine and plan_engine and plan_engine != engine:
        issues.append({"code": "E_MODEL_PLAN_ENGINE_MISMATCH", "where": "engine",
                       "message": f"model-plan 锁定 {plan_engine}，工程是 {engine}"})
    resolved_engine = engine or plan_engine
    profiles = profile_map(catalog)
    jobs = plan.get("jobs") or {}
    if not isinstance(jobs, dict):
        issues.append({"code": "E_MODEL_PLAN_JOBS", "where": "jobs",
                       "message": "jobs 必须是对象（可为空，表示只用 project_default）"})
    default = plan.get("project_default")
    if not isinstance(default, dict) or not default.get("profile_id"):
        issues.append({"code": "E_MODEL_PLAN_DEFAULT", "where": "project_default",
                       "message": "project_default 必须有 profile_id"})
    selections: list[tuple[str, dict]] = []
    if isinstance(default, dict):
        selections.append(("project_default", default))
    for jid, sel in jobs.items() if isinstance(jobs, dict) else []:
        if not isinstance(sel, dict):
            issues.append({"code": "E_MODEL_PLAN_JOB", "where": str(jid),
                           "message": "Job 选择不是对象"})
            continue
        selections.append((str(jid), sel))
    if scene_ids:
        unknown = [jid for jid, _ in selections[1:] if jid not in scene_ids]
        for jid in unknown:
            issues.append({"code": "E_MODEL_PLAN_JOB_UNKNOWN", "where": jid,
                           "message": f"model-plan 指向不存在的段 {jid}"})
    for where, sel in selections:
        pid = str(sel.get("profile_id") or "")
        if not pid:
            issues.append({"code": "E_MODEL_PLAN_PROFILE", "where": where,
                           "message": "缺 profile_id"})
            continue
        profile = profiles.get(pid)
        if profile is None:
            issues.append({"code": "E_MODEL_PLAN_PROFILE_UNKNOWN", "where": where,
                           "message": f"未登记 profile：{pid}"})
            continue
        for issue in profile_problems(
                profile, resolved_engine,
                allow_unverified=bool(sel.get("allow_unverified")),
                requirements=sel.get("requirements") or {}):
            issues.append({**issue, "where": where, "profile_id": pid})
        if not str(sel.get("reason") or "").strip():
            issues.append({"code": "E_MODEL_PLAN_REASON", "where": where,
                           "message": "必须写 reason：为什么这段选这条模型路线"})
    return issues


def _lora_specs(profile: dict) -> list[dict]:
    """Profile 的 LoRA 声明 → 参数账本认识的 LoRA 对象。

    不能在这里拍平成 `file:strength:mode` 字符串：参数账本的 loras 层要按
    file/stem 合并字段，字符串会被直接跳过，导致 Job 级 LoRA 静默不生效。
    """
    out: list[dict] = []
    for lora in profile.get("loras") or []:
        if not isinstance(lora, dict) or not lora.get("file"):
            continue
        if lora.get("enabled") is False:
            continue
        out.append({
            "file": lora["file"],
            "strength": lora.get("strength", 1.0),
            "mode": lora.get("mode") or "fold",
            "enabled": True,
        })
    return out


def resolve_plan(plan: dict, catalog: dict, *, engine: str | None = None,
                 scene_ids: list[str] | None = None) -> dict:
    """把 model-plan 解析为每 Job 的实际参数；不写盘。"""
    resolved_engine = engine or str(plan.get("engine") or "")
    issues = check_plan(plan, catalog, engine=resolved_engine, scene_ids=scene_ids)
    if issues:
        raise ModelPlanError("model-plan 校验失败：" + json.dumps(issues, ensure_ascii=False))
    profiles = profile_map(catalog)
    default = plan.get("project_default") or {}
    jobs = plan.get("jobs") or {}
    out_jobs: dict[str, dict] = {}
    for jid, raw in jobs.items():
        sel = {**default, **(raw or {})}
        if sel.get("profile_id") != default.get("profile_id"):
            for key in ("bindings", "workflow", "allow_unverified"):
                if key not in (raw or {}):
                    sel.pop(key, None)
        profile = profiles[str(sel["profile_id"])]
        out_jobs[str(jid)] = _resolve_selection(sel, profile, resolved_engine)
    return {
        "schema": "model-plan-resolution/v1",
        "engine": resolved_engine,
        "project_default": _resolve_selection(default, profiles[str(default["profile_id"])],
                                               resolved_engine),
        "jobs": out_jobs,
    }


def _resolve_selection(sel: dict, profile: dict, engine: str) -> dict:
    out: dict[str, Any] = {
        "profile_id": profile["id"],
        "label": profile.get("label"),
        "family": profile.get("family"),
        "base_mode": profile.get("base_mode"),
        "template_mode": profile.get("template_mode"),
        "engine": engine,
        "engine_status": _engine_support(profile, engine).get("status"),
        "capabilities": dict(profile.get("capabilities") or {}),
        "reason": str(sel.get("reason") or ""),
        "model": {
            "checkpoint": profile.get("checkpoint"),
            "quant": profile.get("quant"),
        },
        "sampler": {
            "sampler": profile.get("sampler"),
            "steps": profile.get("steps"),
            "cfg": profile.get("cfg"),
            "shift": profile.get("shift"),
            **({"knots": profile.get("knots", ""), "spark": profile.get("spark")} if engine == "tela" else {}),
        },
        "loras": _lora_specs(profile),
        "bindings": dict(sel.get("bindings") or {}),
        "workflow": sel.get("workflow"),
        "tradeoffs": list(profile.get("tradeoffs") or []) + list(sel.get("tradeoffs") or []),
        "constraints": dict(profile.get("constraints") or {}),
    }
    adapter = profile.get("adapter")
    if isinstance(adapter, dict) and adapter.get("file"):
        if adapter.get("type") == "dwd_adapter":
            out["model"]["dwd_adapter"] = adapter["file"]
        else:
            out["adapter"] = dict(adapter)
    return {k: v for k, v in out.items()
            if k == "loras" or v not in (None, {}, [])}


def apply_to_build_config(cfg: dict, resolution: dict) -> dict:
    """模型方案合并到实际账本层；CF 不导入 Tela 数值。
    用户显式参数保留，构建/发现器另核真实绑定，不把冲突伪装成已生效。
    """
    out = copy.deepcopy(cfg)
    merge_profile_parameters(out, resolution)
    scenes = out.setdefault("scenes", {})
    if isinstance(scenes, dict):
        default = resolution.get("project_default") or {}
        default_wf = default.get("workflow")
        if default_wf and resolution.get("engine") == "comfyui":
            scenes.setdefault("defaults", {}).setdefault("video_workflow", default_wf)
        overrides = scenes.setdefault("overrides", {})
        if isinstance(overrides, dict):
            for jid, res in (resolution.get("jobs") or {}).items():
                bindings = res.get("bindings") or {}
                wf = res.get("workflow")
                if not bindings and not wf:
                    continue
                layer = overrides.setdefault(jid, {})
                if not isinstance(layer, dict):
                    continue
                if bindings.get("first_frame"):
                    layer.setdefault("first_frame", bindings["first_frame"])
                if bindings.get("last_frame"):
                    layer.setdefault("last_frame", bindings["last_frame"])
                if wf and resolution.get("engine") == "comfyui":
                    layer.setdefault("video_workflow", wf)
    return out


def candidate_profiles(catalog: dict, engine: str, requirements: dict | None = None,
                       *, include_unverified: bool = False) -> list[dict]:
    out = []
    for profile in (catalog.get("profiles") or []):
        if not isinstance(profile, dict):
            continue
        eng = _engine_support(profile, engine)
        status = str(eng.get("status") or "unknown")
        if status in ENGINE_STOP:
            continue
        if status == "documented" and not include_unverified:
            continue
        if profile_requirements(profile, requirements):
            continue
        out.append({
            "id": profile.get("id"),
            "label": profile.get("label"),
            "family": profile.get("family"),
            "base_mode": profile.get("base_mode"),
            "engine_status": status,
            "checkpoint": profile.get("checkpoint"),
            "quant": profile.get("quant"),
            "sampler": {k: profile[k] for k in ("sampler", "steps", "cfg", "shift", "knots", "spark") if k in profile},
            "loras": profile.get("loras") or [],
            "constraints": profile.get("constraints") or {},
        })
    return out


def _parse_requirements(raw: str | None) -> dict:
    out: dict[str, bool] = {}
    for item in (raw or "").split(","):
        key = item.strip()
        if key:
            out[key] = True
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="模型方案目录与 AI 模型决策校验")
    ap.add_argument("--repo", default=str(REPO_DEFAULT))
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="列出模型方案")
    p_list.add_argument("--engine", choices=("comfyui", "tela"))
    p_list.add_argument("--require", default="", help="逗号分隔的硬需求能力 id")

    p_check = sub.add_parser("check", help="校验 model-plan")
    p_check.add_argument("--plan", required=True)
    p_check.add_argument("--engine", choices=("comfyui", "tela"))
    p_check.add_argument("--scene", action="append", default=[])

    p_res = sub.add_parser("resolve", help="解析 model-plan")
    p_res.add_argument("--plan", required=True)
    p_res.add_argument("--engine", choices=("comfyui", "tela"))
    p_res.add_argument("--scene", action="append", default=[])
    p_res.add_argument("--json", action="store_true")

    p_cat = sub.add_parser("catalog-check", help="体检模型目录")
    p_cat.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    repo = Path(args.repo).resolve()
    catalog = load_catalog(repo)
    if args.cmd == "catalog-check":
        issues = catalog_errors(catalog)
        if args.json:
            print(json.dumps(issues, ensure_ascii=False, indent=2))
        else:
            print("模型目录 OK" if not issues else f"模型目录 {len(issues)} 项问题")
            for i in issues:
                print(f"  - {i['code']}: {i['where']}: {i['message']}")
        return 0 if not issues else 1
    if args.cmd == "list":
        req = _parse_requirements(args.require)
        if args.engine:
            rows = candidate_profiles(catalog, args.engine, req, include_unverified=True)
        else:
            rows = []
            for p in catalog.get("profiles") or []:
                if profile_requirements(p, req):
                    continue
                rows.append({
                    "id": p.get("id"), "label": p.get("label"), "family": p.get("family"),
                    "base_mode": p.get("base_mode"),
                    "engine_status": {e: _engine_support(p, e).get("status")
                                      for e in ("comfyui", "tela")},
                    "checkpoint": p.get("checkpoint"),
                })
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    plan = read_json(Path(args.plan))
    if args.cmd == "check":
        issues = check_plan(plan, catalog, engine=args.engine,
                            scene_ids=args.scene or None)
        print(json.dumps(issues, ensure_ascii=False, indent=2))
        return 0 if not issues else 1
    if args.cmd == "resolve":
        try:
            res = resolve_plan(plan, catalog, engine=args.engine,
                               scene_ids=args.scene or None)
        except ModelPlanError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
