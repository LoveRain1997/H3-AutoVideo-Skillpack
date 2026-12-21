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


def director_routes(jobs, engine, transport, fps):
    """Separate the editorial boundary from how each Job will be rendered."""
    from tela_window_plan import frames_from_seconds, SINGLE_PASS_MAX_FRAMES, MIN_WINDOW_FRAMES
    groups = []
    timeline = [dict(j["render_input"], id=k, seconds=j["seconds"],
                     render_strategy=j.get("render_strategy")) for k, j in jobs.items()]
    previous = None
    for jid, job in jobs.items():
        inputs = job["render_input"]
        req = (job.get("continuity_review") or {}).get("requirement") or {}
        mode = req.get("mode") or job.get("continuity_mode")
        shot = inputs.get("shot_id")
        key = (job.get("scene_id"), shot) if shot and inputs.get("shots", 1) == 1 else None
        same = (key and previous == key and mode in (None, "same_shot_continuation")
                and (not req.get("source_job") or req["source_job"] == groups[-1][-1][0]))
        if not same:
            groups.append([])
        groups[-1].append((jid, job, mode))
        previous = key
    for group in groups:
        duration = sum(j["seconds"] for _, j, _ in group)
        for index, (jid, job, mode) in enumerate(group):
            inputs = job["render_input"]
            req = (job.get("continuity_review") or {}).get("requirement") or {}
            multi = inputs.get("shots", 1) > 1
            boundary = mode or ("same_shot_continuation" if index else "independent_or_cut")
            card = dict(boundary=boundary, shot_seconds=round(duration, 5),
                        source_job=req.get("source_job") or (group[index-1][0] if index else None))
            card["native_shots"] = inputs.get("shots", 1)
            card["editorial_unit"] = ("native_sequence" if multi else
                                      "continuous_across_jobs" if len(group) > 1 else "single_shot")
            card["job_seconds"] = job["seconds"]
            if multi:
                card.pop("shot_seconds")
            compare = []
            if engine == "comfyui" and job["seconds"] > 15:
                card["action"] = "split_at_authored_cuts" if multi else "plan_same_shot_chain"
            elif multi:
                card["action"] = "keep_authored_cuts"
            elif mode in ("time_jump", "location_change", "hard_cut"):
                card["action"] = "respect_cut"
            elif mode in ("reaction_shot", "same_scene_new_angle"):
                card["action"] = "preserve_state_change_camera"
                card["anchor"] = (req.get("anchor") or {}).get("method")
            elif engine == "comfyui" and duration > 15:
                if index:
                    card["action"] = "verify_addguide_chain"
                    compare = ["addguide_chain", "state_anchor"]
                else:
                    card["action"] = "start_chain"
            elif engine == "tela" and len(group) > 1:
                card["action"] = "compare_one_job_with_anchored_jobs"
                if index and transport == "cli":
                    from tela_window_plan import extend_plan
                    candidate = dict(inputs, id=jid, seconds=job["seconds"], extend_from=group[index-1][0],
                                     render_strategy=job.get("render_strategy"))
                    try:
                        card["extend_candidate"] = extend_plan(timeline, candidate, fps, transport)
                    except ValueError as exc:
                        card["extend_unavailable"] = str(exc)
                merged = frames_from_seconds(duration, fps)
                if merged <= SINGLE_PASS_MAX_FRAMES:
                    compare.append("single_pass")
                if transport == "cli" and merged > MIN_WINDOW_FRAMES:
                    compare.append("windowed_long_video")
                if compare:
                    compare.append("anchored_jobs")
                    if card.get("extend_candidate"):
                        compare.append("tela_extend")
                else:
                    card["action"] = "keep_anchored_jobs"
            elif engine == "tela" and (job.get("window_plan_request") or
                    job.get("render_strategy") == "windowed_long_video" or
                    frames_from_seconds(duration, fps) > SINGLE_PASS_MAX_FRAMES):
                card["action"] = "author_overlapping_windows" if transport == "cli" else "requires_cli"
                if transport == "cli":
                    compare = ["windowed_long_video", "anchored_jobs"]
            else:
                card["action"] = "retain_anchor" if index or mode == "same_shot_continuation" else "check_single_job"
            review = job["strategy_review"]
            review["director_route"] = card
            if compare:
                review["required_comparisons"]["continuity"] = compare
            else:
                review["required_comparisons"].pop("continuity", None)
