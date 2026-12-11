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

SCHEMA = "director-capability-match/v1"


def _facts(snapshot: dict, fid: str) -> list[dict]:
    return [f for f in snapshot.get("facts") or [] if f.get("id") == fid]


def _best(snapshot: dict, fid: str) -> str:
    """Facts are scoped per workflow; a requirement is satisfied if any scope is."""
    states = [str(f.get("status") or "unknown") for f in _facts(snapshot, fid)]
    for s in ("available", "available_after_derivation", "unknown", "unavailable"):
        if s in states:
            return s
    return "unknown"


def match(requirements: dict, snapshot: dict) -> dict:
    req = requirements or {}
    engine = str((snapshot.get("project") or {}).get("engine") or "")
    single = bool(req.get("single_unbroken_take"))
    duration = float(req.get("duration_seconds") or 0)
    needs_continuation = bool(req.get("generated_continuation")) or (
        single and duration > 15)
    needs_source_video = bool(req.get("source_video_reference"))
    needs_postprocess = bool(req.get("postprocess_nodes"))

    satisfied: list[str] = []
    derive: list[str] = []
    missing: list[str] = []
    unknown: list[str] = []
    reasons: list[str] = []
    recommended = ""

    def check(fid: str, label: str):
        state = _best(snapshot, fid)
        if state == "available":
            satisfied.append(label)
        elif state == "available_after_derivation":
            derive.append(label)
        elif state == "unavailable":
            missing.append(label)
        else:
            unknown.append(label)
        return state

    if needs_continuation:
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
    elif missing:
        decision = "blocked"
    elif unknown:
        decision = "unknown"
    elif derive:
        decision = "derive"
    else:
        decision = "proceed"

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
            "recommended_engine": recommended, "required": {
                "single_unbroken_take": single, "duration_seconds": duration,
                "generated_continuation": needs_continuation,
                "source_video_reference": needs_source_video,
                "postprocess_nodes": needs_postprocess},
            "satisfied": satisfied, "needs_derivation": derive,
            "unsatisfied": missing, "unknown": unknown,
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
