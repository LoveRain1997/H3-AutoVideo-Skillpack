"""Project existing discovery into director comparison cards; no aesthetic scoring."""
from __future__ import annotations


QUESTIONS = {
    "dance": ["动作是否逐拍清晰、身体重心连续？", "人脸、服装、背景是否保持参考身份？",
              "音频条件是否真实接通？速度收益是否牺牲动作或音乐对齐？"],
    "drama": ["表情、对白、空间关系与角色身份是否稳定？", "镜头需要硬首尾帧还是软参考？",
              "加速路线是否保留本段表演与关键帧条件？"],
    "motion_transfer": ["源视频动作、节奏与身体轨迹是否保留？", "参考与源视频控制是否真实接通？",
                        "风格 LoRA 是否可能改变源动作，是否已有授权与对照？"],
}


def _branch_weights(path):
    rows = []
    for nid, node in sorted((path or {}).items()):
        kind = str(node.get("class_type") or "")
        if "loader" in kind.lower() or "lora" in kind.lower():
            rows.append({"node": nid, "class_type": kind, "inputs": node.get("inputs") or {}})
    return rows


def compare_job(job, models, mode):
    """Use actual branch IDs and profile registry evidence, not guessed presets.

    'review' means compare, not permission to run. The existing resolver,
    authorizations, graph compiler and live platform checks remain authoritative.
    """
    expected = job.get("expected") or {}
    facts = job.get("effective_workflow") or {}
    sampling = facts.get("sampling") or {}
    candidates = []
    for branch in sampling.get("candidates") or []:
        cid = branch["id"]
        state = ("unknown" if branch.get("unresolved_switches") or sampling.get("selected") is None
                 else "selected" if cid == expected.get("sampling") and cid == sampling.get("selected")
                 else "requires_derivation")
        candidates.append({"id": cid, "state": state, "scheduler_nodes": branch.get("nodes") or {},
                           "native_parameters": branch.get("parameters") or {},
                           "model_lora_path": _branch_weights(branch.get("model_path")),
                           "unresolved_switches": branch.get("unresolved_switches") or [],
                           "visual_evidence": "unknown"})
    profile_rows = []
    route = job.get("route_mode")
    for profile in models:
        pid = profile["id"]
        issues = profile.get("rejections") or []
        codes = [i.get("code") for i in issues]
        if any(c != "E_MODEL_UNVERIFIED" for c in codes):
            state = "static_rejected"
        elif route and profile.get("mode") != route:
            state = "route_change_requires_new_resolution"
        elif not route:
            state = "route_unknown"
        elif pid == expected.get("model"):
            state = "selected"
        elif codes:
            state = "trial_only"
        else:
            state = "requires_binding_and_platform_check"
        profile_rows.append({"id": pid, "state": state, "mode": profile.get("mode"),
                             "checkpoint": profile.get("checkpoint"), "quant": profile.get("quant"),
                             "sampler": profile.get("sampler"), "adapter": profile.get("adapter"),
                             "loras": profile.get("loras"), "capabilities": profile.get("capabilities"),
                             "engine_evidence": profile.get("engine_support"), "rejections": issues,
                             "constraints": profile.get("constraints") or {},
                             "tela_official_tier": profile.get("tela_official_tier"),
                             "visual_evidence": "not_established_for_this_job"})
    required = {"sampling": sorted(c["id"] for c in candidates if c["id"] != expected.get("sampling")),
                "model": sorted(p["id"] for p in profile_rows if p["state"] in
                                ("trial_only", "requires_binding_and_platform_check"))}
    return {"schema": "generation-strategy-review/v1", "questions": QUESTIONS.get(mode, []),
            "job_context": {"seconds": job.get("seconds"), "route": route,
                            "reference_count": len(job.get("ref_files") or []),
                            "has_audio": bool(job.get("audio_file"))},
            "sampling": candidates, "shared_controls": sampling.get("control_coupling") or [],
            "models": profile_rows, "required_comparisons": required,
            "knowledge": "references/generation-strategy-guide.md",
            "limits": ["Compare complete model/adapter/LoRA/scheduler bundles; no isolated Sigma claim from coupled paths.",
                       "Registry or topology evidence is not local platform readiness or visual superiority.",
                       "Do not change hard requirements, engine, user authorization, or effective graph by editing this report."]}


def comparison_errors(review, axes):
    """Only check coverage and candidate identity, never grade artistic reasoning."""
    errors = []
    for axis, ids in (review.get("required_comparisons") or {}).items():
        if not ids:
            continue
        entry = axes.get(axis) or {}
        comparisons = entry.get("comparisons") if isinstance(entry, dict) else None
        if not isinstance(comparisons, dict):
            errors.append(f"{axis}: E_STRATEGY_COMPARISON_MISSING: {', '.join(ids)}")
            continue
        for cid in ids:
            reason = comparisons.get(cid)
            if not isinstance(reason, str) or not reason.strip():
                errors.append(f"{axis}: E_STRATEGY_COMPARISON_MISSING: {cid}")
        for cid in comparisons:
            if cid not in ids:
                errors.append(f"{axis}: E_STRATEGY_COMPARISON_UNKNOWN: {cid}")
    return errors
