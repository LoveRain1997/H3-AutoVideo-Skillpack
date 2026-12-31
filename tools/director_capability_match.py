#!/usr/bin/env python3
"""Director requirement -> execution capability match (P8-D2).

Pure decision layer: it does not route by hardware preference and never changes
the user's creative requirement to fit an engine. It reads a compiled snapshot
and says whether the current engine can do the job, needs a derivation, must
switch engine, or cannot be decided from evidence.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import engine_limits as el

SCHEMA = "director-capability-match/v1"


def _facts(snapshot: dict, fid: str, scope: str) -> list[dict]:
    return [f for f in snapshot.get("facts") or []
            if f.get("id") == fid and str(f.get("scope") or "") == scope]


def _resolve_scope(requirements: dict, snapshot: dict) -> tuple[str | None, str]:
    """Pick the one workflow scope this decision belongs to; never merge scopes."""
    workflows = (snapshot.get("sources") or {}).get("workflows") or []
    labels = {str(w.get("label") or "") for w in workflows}
    explicit = str(requirements.get("scope") or "")
    if explicit:
        return (explicit, "explicit") if explicit in labels else (None, "explicit_missing")

    fields = (("segment_id", "segment_ids"), ("scene_id", "scene_ids"),
              ("job_id", "job_ids"))
    wanted = [(str(requirements[k]), plural)
              for k, plural in fields if requirements.get(k)]
    if wanted:
        matches = []
        for wf in workflows:
            biz = wf.get("business") or {}
            if any(value in (biz.get(plural) or []) for value, plural in wanted):
                matches.append(str(wf.get("label") or ""))
        matches = sorted(set(matches))
        if len(matches) == 1:
            return matches[0], "business_match"
        if len(matches) > 1:
            return None, "ambiguous_business_match"

    if len(workflows) == 1:
        return str(workflows[0].get("label") or ""), "single_workflow"

    defaults = [str(w.get("label") or "") for w in workflows
                if (w.get("business") or {}).get("role") == "default_video_workflow"]
    if len(defaults) == 1 and (requirements.get("uses_default_workflow") is True
                               or wanted):
        return defaults[0], "default_workflow"
    return None, "scope_required"


def match(requirements: dict, snapshot: dict) -> dict:
    req = requirements or {}
    engine = str((snapshot.get("project") or {}).get("engine") or "")
    scope, scope_basis = _resolve_scope(req, snapshot)
    single = bool(req.get("single_unbroken_take"))
    duration = float(req.get("duration_seconds") or 0)
    limits = el.limits_for(engine)
    # Ordinary production single-pass ceiling is 15 s for both Tela and ComfyUI;
    # Tela's 651-frame sampling boundary is a provider capability, not a creative
    # single-window target. Longer shots keep the director's Shot intact and use
    # an explicit continuous mechanism (windowed_long_video / AddGuide).
    if engine == "tela":
        import tela_window_plan as _tw
        single_limit = float(_tw.ordinary_single_pass_seconds())
    else:
        single_limit = float(limits.single_pass_seconds)
    exceeds_single_window = bool(single and duration > single_limit + 1e-6)
    needs_continuation = bool(req.get("generated_continuation")) or exceeds_single_window
    needs_source_video = bool(req.get("source_video_reference"))
    needs_postprocess = bool(req.get("postprocess_nodes"))

    satisfied: list[str] = []
    derive: list[str] = []
    missing: list[str] = []
    unknown: list[str] = []
    policy_denied: list[str] = []
    policy_unconfirmed: list[str] = []
    reasons: list[str] = []
    recommended = ""

    def check(fid: str, label: str):
        facts = _facts(snapshot, fid, scope) if scope else []
        if not facts:
            unknown.append(label)
            reasons.append(f"{label} 在目标工作流 scope 内没有事实，不能推断可用或不可用")
            return "unknown"
        states = {str(f.get("status") or "unknown") for f in facts}
        allowed = {f.get("allowed") for f in facts}
        if "available" in states:
            if False in allowed:
                policy_denied.append(label)
                reasons.append(f"{label} 技术上可用，但执行政策明确禁止")
                return "policy_denied"
            if not all(a is True for a in allowed):
                policy_unconfirmed.append(label)
                unknown.append(label)
                reasons.append(f"{label} 技术可用，但政策许可尚未确认；不得当作允许")
                return "policy_unconfirmed"
            satisfied.append(label)
            return "available"
        if "available_after_derivation" in states:
            if False in allowed:
                policy_denied.append(label)
                reasons.append(f"{label} 即使派生也不被政策允许")
                return "policy_denied"
            if not all(a is True for a in allowed):
                policy_unconfirmed.append(label)
                unknown.append(label)
                reasons.append(f"{label} 派生路径存在，但政策许可尚未确认")
                return "policy_unconfirmed"
            derive.append(label)
            return "available_after_derivation"
        if "unavailable" in states:
            missing.append(label)
            return "unavailable"
        unknown.append(label)
        return "unknown"

    if scope is None:
        unknown.append("工作流 scope")
        reasons.append({"scope_required": "任务没有明确对应的 Segment / Scene / Job 工作流，"
                                         "不得跨工作流借用能力",
                        "ambiguous_business_match": "多个工作流都声明了该业务对象，"
                                                    "无法确定唯一 scope",
                        "explicit_missing": "指定的工作流 scope 不在当前工程快照里"}
                       .get(scope_basis, "无法确定目标工作流 scope"))

    if needs_continuation:
        if exceeds_single_window and limits.windowed:
            label = ("Tela" if engine == "tela" else "ComfyUI")
            state = check("window_latent_carry", f"{label} 窗口化长镜头")
            if state == "unavailable" and engine == "comfyui":
                # 旧快照里窗口能力可能被记成不可用；仍有真实接通的 AddGuide 时退回跨 Job 引导。
                state = check("addguide", "同一不中断镜头")
        else:
            state = check("addguide", "同一不中断镜头")
        if state == "unavailable":
            recommended = "comfyui"
            reasons.append("当前引擎没有真正的生成段连续引导路径；不得缩小用户要求的镜头")
        elif state == "unknown":
            reasons.append("连续引导链路证据不足，不能承诺，也不能判不可用")

    if needs_source_video:
        state = check("guide_video", "源视频动作参考")
        if state == "unavailable" and engine == "tela":
            recommended = recommended or "comfyui"

    if needs_postprocess:
        if engine == "tela":
            missing.append("多节点后处理")
            recommended = recommended or "comfyui"
            reasons.append("Tela 当前包内模板不是任意节点工作流")

    if not engine:
        unknown.append("工程引擎")
        reasons.append("工程没有固定引擎，无法匹配执行能力")

    if engine and recommended and recommended != engine:
        decision = "switch_engine"
    elif policy_denied:
        decision = "blocked"
    elif missing:
        decision = "blocked"
    elif unknown:
        decision = "unknown"
    elif derive:
        decision = "derive"
    else:
        decision = "proceed"

    if policy_denied:
        reasons.append("政策不允许的能力不得绕过，也不得改写成不可用")

    # 面向用户的说法：不暴露节点/脚本；只解释创作结果是否受影响。
    if decision == "proceed":
        message = "按你的要求可以直接执行。"
    elif decision == "derive":
        message = "这段需要专门准备连续镜头流程，我会在工程副本中配置并检查后再生成。"
    elif decision == "switch_engine":
        message = "这段需要另一种执行方式才能保持你要的镜头连续性，我会按能满足要求的方案准备。"
    elif decision == "blocked":
        message = "当前配置无法保持你要求的画面；我会先说明可选的替代方案，不擅自降低要求。"
    else:
        message = "现有信息还不足以确认这段能否完全按你的要求执行，我会先补齐检查。"

    return {"schema": SCHEMA, "engine": engine, "decision": decision,
            "scope": scope, "scope_basis": scope_basis,
            "recommended_engine": recommended, "required": {
                "single_unbroken_take": single, "duration_seconds": duration,
                "generated_continuation": needs_continuation,
                "source_video_reference": needs_source_video,
                "postprocess_nodes": needs_postprocess},
            "satisfied": satisfied, "needs_derivation": derive,
            "unsatisfied": missing, "unknown": unknown,
            "policy_denied": policy_denied,
            "policy_unconfirmed": policy_unconfirmed,
            "reasons": reasons, "user_message": message}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="按创作需求匹配执行能力（不选硬件偏好）")
    ap.add_argument("snapshot", help="compiled-execution-context JSON")
    ap.add_argument("--requirements", required=True, help="requirements JSON")
    a = ap.parse_args(argv)
    snap = json.loads(Path(a.snapshot).read_text(encoding="utf-8"))
    req = json.loads(Path(a.requirements).read_text(encoding="utf-8"))
    print(json.dumps(match(req, snap), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
