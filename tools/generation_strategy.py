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
        if codes:
            state = "static_rejected"
        elif route and profile.get("mode") != route:
            state = "route_change_requires_new_resolution"
        elif not route:
            state = "route_unknown"
        elif pid == expected.get("model"):
            state = "selected"
        else:
            state = "requires_binding_and_platform_check"
        profile_rows.append({"id": pid, "state": state, "mode": profile.get("mode"),
                             "checkpoint": profile.get("checkpoint"), "quant": profile.get("quant"),
                             "sampler": profile.get("sampler"), "adapter": profile.get("adapter"),
                             "loras": profile.get("loras"), "capabilities": profile.get("capabilities"),
                             "engine_evidence": profile.get("engine_support"), "rejections": issues,
                             "visual_evidence": "not_established_for_this_job"})
    # A different template route is still a real alternative when the catalog
    # supports it on this engine; excluding it left only the locked default as a
    # "candidate" and turned the comparison into a formality.
    model_alternatives = [p["id"] for p in profile_rows if p["state"] in
                          ("trial_only", "requires_binding_and_platform_check",
                           "route_change_requires_new_resolution")]
    required = {"sampling": sorted(c["id"] for c in candidates if c["id"] != expected.get("sampling")),
                "model": sorted(model_alternatives)}
    viable_models = [p["id"] for p in profile_rows if p["state"] != "static_rejected"]
    limits = ["Compare complete model/adapter/LoRA/scheduler bundles; no isolated Sigma claim from coupled paths.",
              "Registry or topology evidence is not local platform readiness or visual superiority.",
              "Do not change hard requirements, engine, user authorization, or effective graph by editing this report."]
    if len(viable_models) < 2:
        limits.append("Only one engine-compatible model profile is available; "
                      "this is a capability constraint, not a completed model comparison.")
    return {"schema": "generation-strategy-review/v1", "questions": QUESTIONS.get(mode, []),
            "job_context": {"seconds": job.get("seconds"), "route": route,
                            "reference_count": len(job.get("ref_files") or []),
                            "has_audio": bool(job.get("audio_file"))},
            "sampling": candidates, "shared_controls": sampling.get("control_coupling") or [],
            "models": profile_rows, "required_comparisons": required,
            "knowledge": "references/generation-strategy-guide.md",
            "limits": limits}


def comparison_errors(review, axes):
    """Advisory-only candidate coverage helper; never called by technical verify."""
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
    """Advisory route cards only (including split_at_authored_cuts); never auto-applied to project/plan."""
    from tela_window_plan import (frames_from_seconds, ORDINARY_SINGLE_PASS_MAX_FRAMES,
                                  MIN_WINDOW_FRAMES)
    import tela_window_plan as tw
    import engine_limits as el
    single_limit = float(el.limits_for(engine).single_pass_seconds)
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
            if engine == "comfyui" and job["seconds"] > single_limit + 1e-6:
                card["action"] = "split_at_authored_cuts" if multi else "plan_same_shot_chain"
            elif multi:
                card["action"] = "keep_authored_cuts"
            elif mode in ("time_jump", "location_change", "hard_cut"):
                card["action"] = "respect_cut"
            elif mode in ("reaction_shot", "same_scene_new_angle"):
                card["action"] = "preserve_state_change_camera"
                card["anchor"] = (req.get("anchor") or {}).get("method")
            elif engine == "comfyui" and duration > single_limit + 1e-6:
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
                if merged <= tw.ORDINARY_SINGLE_PASS_MAX_FRAMES:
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
                    frames_from_seconds(duration, fps) > ORDINARY_SINGLE_PASS_MAX_FRAMES):
                card["action"] = "compile_overlapping_windows" if transport == "cli" else "requires_cli"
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


# ---------------------------------------------------------------- R2 统一生成意图编译
# 说明：这不是第二个 Continuity Engine。它只读取导演意图与现有引擎/工作流事实，
# 复用 tela_window_plan（窗口/Extend 参数）与 continuity_capability（能力合同），
# 输出可供 AI 决策与后续 R3 prompt 编译消费的候选卡，不执行模型、不改写导演镜头。

COMPILATION_SCHEMA = "generation-compilation/v1"
CANDIDATE_STRATEGIES = (
    "single_pass",
    "windowed_long_video",
    "tela_extend",
    "addguide_chain",
)
_ADD_GUIDE_ACTIONS = ("addguide_chain", "add_guide")


def _num(value):
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def _cand(strategy, available, *, reason=None, parameters=None, requires=None,
          evidence=None):
    return {
        "strategy": strategy,
        "available": bool(available),
        "status": "available" if available else "unsupported",
        "reason": reason,
        "parameters": parameters or {},
        "requires": requires or {},
        "evidence": list(evidence or []),
    }


def _strip_schema(plan: dict) -> dict:
    return {k: v for k, v in (plan or {}).items() if k != "schema"}


def _scene_view(scene: dict, index: int, fps: int) -> dict:
    raw = dict(scene or {})
    seconds = _num(raw.get("seconds"))
    shots_raw = raw.get("shots")
    shots = int(shots_raw) if isinstance(shots_raw, int) and not isinstance(shots_raw, bool) and shots_raw > 0 else 1
    jid = str(raw.get("id") or raw.get("job_id") or f"J{index:02d}").strip()
    shot_id = str(raw.get("shot_id") or "").strip() or None
    mode = raw.get("continuity_mode")
    mode = str(mode).strip() if mode not in (None, "") else None
    return {
        "index": index,
        "id": jid,
        "seconds": seconds if seconds is not None and seconds > 0 else 0.0,
        "shots": shots,
        "shot_id": shot_id,
        "continuity_mode": mode,
        "scene_id": raw.get("scene_id"),
        "raw": raw,
        "fps": fps,
    }


def declared_render_strategy(*blocks) -> str:
    """一段的渲染策略声明：块上的 render_strategy 优先，其次该块 continuity_contract.generation_preference。

    两个字段是同一个决定（single_pass / windowed_long_video）在段层与连续性
    合同层的两种写法，按传入顺序取第一个显式声明；都没有返回 ""，由调用方
    要求导演选择，不替导演决定。
    """
    for block in blocks:
        if not isinstance(block, dict):
            continue
        explicit = str(block.get("render_strategy") or "").strip().lower()
        if explicit in ("single_pass", "windowed_long_video"):
            return explicit
        contract = block.get("continuity_contract")
        if isinstance(contract, dict):
            pref = str(contract.get("generation_preference") or "").strip().lower()
            if pref in ("single_pass", "windowed_long_video"):
                return pref
    return ""


def _declared_strategy(view: dict) -> str | None:
    raw = view.get("raw") or {}
    rs = str(raw.get("render_strategy") or "").strip().lower()
    if raw.get("extend_from"):
        return "tela_extend"
    if raw.get("addguide") is True or rs in _ADD_GUIDE_ACTIONS:
        return "addguide_chain"
    if rs in CANDIDATE_STRATEGIES:
        return rs
    if raw.get("window_plan") or raw.get("window_plan_request"):
        return "windowed_long_video"
    resolved = declared_render_strategy(raw)
    if resolved:
        return resolved
    contract = raw.get("continuity_contract")
    if isinstance(contract, dict):
        pref = str(contract.get("generation_preference") or "").strip().lower()
        if pref in _ADD_GUIDE_ACTIONS:
            return "addguide_chain"
        if pref == "tela_extend":
            return pref
    return None


def _contract_requests_cut(view: dict) -> bool:
    contract = (view.get("raw") or {}).get("continuity_contract")
    if not isinstance(contract, dict):
        return False
    shot_type = str(contract.get("shot_type") or "").strip().lower()
    visual = str(contract.get("visual_continuity") or "").strip().lower()
    return shot_type in ("authored_cut", "cut", "hard_cut") or visual in ("cut", "hard_cut", "discontinuous")


def same_shot_bridge(previous, current):
    """Use the compiler's cut rules before wiring an actual inter-Job bridge."""
    return bool(previous and _same_shot_continuation(
        _scene_view(previous, 1, 24), _scene_view(current, 2, 24)))


def _same_shot_continuation(prev: dict, cur: dict) -> bool:
    """Only a shared shot_id + single-shot jobs + non-cut continuity proves one Shot."""
    if _contract_requests_cut(prev) or _contract_requests_cut(cur):
        return False
    if not (prev.get("shot_id") and cur.get("shot_id")):
        return False
    if prev["shot_id"] != cur["shot_id"]:
        return False
    if prev.get("shots") != 1 or cur.get("shots") != 1:
        return False
    allowed = (None, "same_shot_continuation")
    # continuity_mode describes only the incoming edge. An opening or cut may
    # itself start a long take which the next job explicitly continues.
    if cur.get("continuity_mode") not in allowed:
        return False
    return True


def _normalize_intent(view: dict, group: list[dict], group_pos: int) -> dict:
    raw = view.get("raw") or {}
    contract = raw.get("continuity_contract")
    contract = dict(contract) if isinstance(contract, dict) else None
    multi_job = len(group) > 1 and all(g.get("shot_id") == view.get("shot_id") for g in group)
    if view.get("shots", 1) > 1:
        status = "multi_shot_job"
    elif multi_job:
        status = "same_shot_multi_job"
    elif view.get("shot_id"):
        status = "same_shot_single_job"
    else:
        status = "independent_job"
    derived_continuous = status in ("same_shot_multi_job",)
    if view.get("continuity_mode") == "same_shot_continuation":
        derived_continuous = True
    declared_uninterrupted = bool(
        contract and (
            str(contract.get("visual_continuity") or "").strip().lower() in ("uninterrupted", "continuous")
            or str(contract.get("shot_type") or "").strip().lower() in ("continuous_take", "continuous_shot")
        )
    )
    return {
        "how_declared": "continuity_contract" if contract else "existing_plan_fields",
        "shot_id": view.get("shot_id"),
        "continuity_mode": view.get("continuity_mode"),
        "shot_status": status,
        "group_job_ids": [g["id"] for g in group],
        "group_role": ("single" if len(group) == 1 else
                       "chain_start" if group_pos == 0 else "continuation"),
        "continuous_across_jobs": derived_continuous,
        "uninterrupted_requested": bool(derived_continuous or declared_uninterrupted),
        "explicit_contract": contract,
    }


def _resolve_doc(provided, *, jid: str, engine: str, graph, transport: str, kind: str):
    import continuity_capability as cc
    if isinstance(provided, dict):
        if "mechanisms" in provided or "capabilities" in provided:
            return provided
        if isinstance(provided.get(jid), dict):
            return provided[jid]
    template_inputs = None
    if engine == "tela" and isinstance(graph, dict):
        node = graph.get("1") if isinstance(graph.get("1"), dict) else None
        if node and isinstance(node.get("inputs"), dict):
            template_inputs = node["inputs"]
    if kind == "mechanisms":
        return cc.compute_execution_mechanisms(
            engine, graph=graph, template_inputs=template_inputs,
            transport=transport)
    return cc.compute_capabilities(
        engine, graph=graph, template_inputs=template_inputs, transport=transport)


def _mechanism(doc: dict, name: str) -> dict:
    return ((doc or {}).get("mechanisms") or {}).get(name) or {
        "available": False, "allowed": False, "reason": f"{name} 机制事实缺失"}


def _video_ref_limit_reason(raw: dict, seconds: float) -> str | None:
    """Actual Video reference inputs are a <=10s execution contract (not a Shot-duration rule)."""
    has_video = bool(raw.get("video_ref") or raw.get("video_refs") or raw.get("guide_video"))
    if has_video and float(seconds) > 10.0 + 1e-6:
        return (f"实际传入 Video 参考的单次生成上限 10s，当前 {float(seconds):g}s；"
                "请剪短 Video 参考片段，或改用图片参考/首尾帧/仅分析源视频")
    return None


def _tela_single_pass_plan(seconds: float, fps: int, *, rope: str | None = None) -> dict:
    """确定性参数换算：只校验引擎单次采样硬上限，不把 15s 普通生产默认窗口当硬限制。"""
    import tela_window_plan as tw
    total = tw.frames_from_seconds(seconds, fps)
    if total > tw.SINGLE_PASS_MAX_FRAMES:
        raise ValueError(
            f"single_pass 需要 {total} 帧，超过 Tela 引擎单次采样硬上限 "
            f"{tw.SINGLE_PASS_MAX_FRAMES} 帧（{tw.seconds_from_frames(tw.SINGLE_PASS_MAX_FRAMES, fps):g}s）；"
            "超过引擎硬上限请显式改用 windowed_long_video 或由导演拆分镜头")
    wf = tw.next_grid(total)
    return {
        "schema": "tela-window-plan/v1",
        "render_strategy": "single_pass",
        "total_frames": total,
        "frames": wf,
        "overlap": 0,
        "blend": None,
        "rope": str(rope or tw.DEFAULT_ROPE),
        "expected_windows": 1,
        "duration_seconds": tw.seconds_from_frames(total, fps),
    }


def _single_pass(view: dict, engine: str, fps: int, limits) -> dict:
    import tela_window_plan as tw
    raw = view["raw"]
    seconds = view["seconds"]
    if seconds <= 0:
        return _cand("single_pass", False, reason="Job seconds 缺失或非正数")
    video_reason = _video_ref_limit_reason(raw, seconds)
    if video_reason:
        return _cand("single_pass", False, reason=video_reason)
    if engine == "tela":
        explicit = _declared_strategy(view) == "single_pass"
        try:
            if explicit:
                # 导演/用户显式声明 single_pass：上限是引擎硬上限 651 帧，不是 15s 普通生产默认值。
                p = _tela_single_pass_plan(seconds, fps)
            else:
                # 未指定策略：ordinary_single_pass_frames 只用于默认候选推荐，不改动用户选择。
                p = tw.plan(seconds=seconds, fps=fps, render_strategy="single_pass",
                            guided=bool(raw.get("video_ref") or raw.get("video_refs")))
        except (TypeError, ValueError) as exc:
            return _cand("single_pass", False, reason=str(exc))
        params = _strip_schema(p)
        ordinary_max = tw.ordinary_single_pass_frames(fps)
        if not explicit and int(params.get("total_frames") or 0) > ordinary_max:
            return _cand(
                "single_pass", False,
                reason=(f"单窗 {params['total_frames']} 帧超过普通单窗默认推荐窗口 "
                        f"{ordinary_max} 帧（{tw.ordinary_single_pass_seconds(fps):g}s）；"
                        "如需一次采样，可由导演显式声明 render_strategy=single_pass（引擎硬上限 "
                        f"{tw.SINGLE_PASS_MAX_FRAMES} 帧内），或显式选择 windowed_long_video"),
                parameters=params,
            )
        params.update({"fps": fps, "prompt_blocks": 1})
        if explicit and int(params.get("total_frames") or 0) > ordinary_max:
            evidence = [
                f"显式 single_pass：{params['total_frames']} 帧在引擎单次采样硬上限 "
                f"{tw.SINGLE_PASS_MAX_FRAMES} 帧内（超过 {ordinary_max} 帧普通生产默认目标，按显式声明保留）"]
        else:
            evidence = [f"Tela 常规单窗 single_pass：{params['total_frames']} 帧 / "
                        f"{params['expected_windows']} 窗（普通生产默认目标 "
                        f"{tw.ordinary_single_pass_seconds(fps):g}s，非镜头时长模板）"]
        return _cand(
            "single_pass", True, parameters=params,
            requires={"render_strategy": "single_pass"},
            evidence=evidence,
        )
    if seconds <= float(limits.single_pass_seconds) + 1e-6:
        return _cand(
            "single_pass", True,
            parameters={"seconds": seconds, "fps": fps,
                        "max_job_seconds": float(limits.single_pass_seconds),
                        "prompt_blocks": 1},
            requires={"render_strategy": "single_pass"},
            evidence=[f"ComfyUI 单 Job {seconds:g}s ≤ {limits.single_pass_seconds:g}s"],
        )
    return _cand(
        "single_pass", False,
        reason=(f"ComfyUI 当前 Job {seconds:g}s 超过单窗口 {limits.single_pass_seconds:g}s；"
                "不能把超过 "
                f"{limits.single_pass_seconds:g}s 的单 Job 直接单次生成"),
    )


def _windowed_candidate(view: dict, engine: str, fps: int, mech: dict,
                        limits) -> dict:
    import tela_window_plan as tw
    raw = view["raw"]
    if engine not in ("tela", "comfyui"):
        return _cand("windowed_long_video", False,
                     reason="windowed_long_video 只支持 Tela / ComfyUI 同 Job 窗口化")
    if view.get("shots", 1) > 1:
        return _cand("windowed_long_video", False,
                     reason="这是多镜头 Job，不是一条不中断长镜头；windowed_long_video 不可直接套用")
    if not (mech.get("available") and mech.get("allowed")):
        return _cand("windowed_long_video", False,
                     reason=mech.get("reason") or f"{engine} 窗口化机制当前不可用")
    seconds = view["seconds"]
    if seconds <= 0:
        return _cand("windowed_long_video", False, reason="Job seconds 缺失或非正数")
    video_reason = _video_ref_limit_reason(raw, seconds)
    if video_reason:
        return _cand("windowed_long_video", False, reason=video_reason)
    req = raw.get("window_plan") if isinstance(raw.get("window_plan"), dict) else {}
    req = req or (raw.get("window_plan_request") if isinstance(raw.get("window_plan_request"), dict) else {})
    if engine == "comfyui":
        import cf_window_plan as cw
        try:
            p = cw.plan(
                seconds=seconds, fps=fps, render_strategy="windowed_long_video",
                frames=req.get("frames"), overlap=req.get("overlap"),
                sequential_steps=req.get("sequential_steps"),
                carry_frames=req.get("carry_frames"),
                fuse_method=req.get("fuse_method"), freenoise=req.get("freenoise"),
            )
            if int(p.get("expected_windows") or 0) < 2:
                return _cand(
                    "windowed_long_video", False,
                    reason=(f"Job {seconds:g}s 按窗口计划只有 {p.get('expected_windows')} 个窗口；"
                            "单窗请用 single_pass，或把同 Shot 合并为一个长 Job"),
                    parameters=_strip_schema(p),
                )
            wins = p.get("windows") or []
        except (TypeError, ValueError) as exc:
            return _cand("windowed_long_video", False, reason=str(exc))
        params = _strip_schema(p)
        params.update({
            "fps": fps,
            "prompt_blocks": 1,
            "windows": [{k: w.get(k) for k in ("block", "start_frame", "end_frame")}
                        for w in wins],
        })
        return _cand(
            "windowed_long_video", True, parameters=params,
            requires={"render_strategy": "windowed_long_video"},
            evidence=[f"ComfyUI 同 Job 自动计算 {params['expected_windows']} 个窗口；"
                      f"context_length={params['frames']}, context_overlap={params['overlap']}, "
                      f"sequential_steps={params.get('sequential_steps')}；"
                      "Runner 自动把 MiniMaxH3ContextWindows 插到 BasicGuider.model 前；"
                      "整段保持一份完整提示词，不分块"],
        )
    try:
        p = tw.plan(
            seconds=seconds, fps=fps, render_strategy="windowed_long_video",
            frames=req.get("frames"), overlap=req.get("overlap"),
            blend=req.get("blend"), rope=req.get("rope"),
            guided=bool(raw.get("video_ref") or raw.get("video_refs")),
        )
        if int(p.get("expected_windows") or 0) < 2:
            return _cand(
                "windowed_long_video", False,
                reason=(f"Job {seconds:g}s 按窗口计划只有 {p.get('expected_windows')} 个窗口；"
                        "单窗请用 single_pass，或把同 Shot 合并为一个长 Job"),
                parameters=_strip_schema(p),
            )
        wins = tw.intervals(p, fps)
    except (TypeError, ValueError) as exc:
        return _cand("windowed_long_video", False, reason=str(exc))
    params = _strip_schema(p)
    params.update({
        "fps": fps,
        "prompt_blocks": int(p.get("expected_windows") or 0),
        "windows": [{k: w.get(k) for k in ("block", "start_frame", "end_frame", "start_s", "end_s")}
                    for w in wins],
    })
    return _cand(
        "windowed_long_video", True, parameters=params,
        requires={"render_strategy": "windowed_long_video"},
        evidence=[f"Tela 同一 Job 内自动计算 {params['expected_windows']} 个窗口；"
                  f"frames={params['frames']}, overlap={params['overlap']}, blend={params.get('blend')}；"
                  "AI 不需要填写这些底层帧参数，只需写一份完整 Shot 的带时间码正文，"
                  "构建期自动编译逐窗局部提示词"],
    )


def _extend_candidate(view: dict, views: list[dict], group: list[dict], pos: int,
                      engine: str, transport: str, fps: int, mech: dict) -> dict:
    import tela_window_plan as tw
    if engine != "tela":
        return _cand("tela_extend", False,
                     reason="tela_extend 只支持 Tela CLI；ComfyUI 不可用")
    if not (mech.get("available") and mech.get("allowed")):
        return _cand("tela_extend", False,
                     reason=mech.get("reason") or "Tela Extend 当前不可用")
    if len(group) <= 1 or pos <= 0:
        return _cand("tela_extend", False,
                     reason="没有紧邻的同一 Shot 上一 Job；Extend 是跨 Job 媒体桥接，不用于链首")
    prev = group[pos - 1]
    if view.get("shots", 1) > 1 or prev.get("shots", 1) > 1:
        return _cand("tela_extend", False,
                     reason="Extend 只允许同一不中断单镜头 Job 之间使用，不能跨多镜头 Job")
    if not (view.get("shot_id") and prev.get("shot_id") == view.get("shot_id")):
        return _cand("tela_extend", False,
                     reason="缺少同一 shot_id 证据；不能把不同镜头或未声明 Shot 身份的 Job 当作 Extend")
    declared = view["raw"].get("extend_from")
    if declared and str(declared) != prev["id"]:
        return _cand("tela_extend", False,
                     reason=f"声明的 extend_from={declared!r} 不是紧邻同一 Shot 上一 Job {prev['id']!r}")
    timeline = []
    for item in views:
        raw = dict(item["raw"])
        raw.update({"id": item["id"], "seconds": item["seconds"],
                    "shot_id": item.get("shot_id"), "shots": item.get("shots", 1)})
        if item.get("continuity_mode") is not None:
            raw["continuity_mode"] = item["continuity_mode"]
        timeline.append(raw)
    candidate = dict(timeline[view["index"]])
    candidate["extend_from"] = prev["id"]
    try:
        bridge = tw.extend_plan(timeline, candidate, fps, transport)
    except (TypeError, ValueError) as exc:
        return _cand("tela_extend", False, reason=str(exc))
    return _cand(
        "tela_extend", True, parameters=bridge,
        requires={"extend_from": prev["id"]},
        evidence=[f"Tela 自动计算跨 Job 媒体桥接：{prev['id']} → {view['id']}；"
                  f"source_start={bridge.get('source_start')}, keep={bridge.get('keep')}, "
                  f"render_frames={bridge.get('render_frames')}"],
    )


def _addguide_candidate(view: dict, views: list[dict], group: list[dict], pos: int,
                        group_seconds: float, engine: str, limits: int | float,
                        mech: dict, all_group_mechs: list[dict]) -> dict:
    if engine != "comfyui":
        return _cand("addguide_chain", False,
                     reason="addguide_chain 只支持 ComfyUI MiniMaxH3AddGuide；Tela 不可用")
    if not (mech.get("available") and mech.get("allowed")):
        return _cand("addguide_chain", False,
                     reason=mech.get("reason") or "当前工作流没有真实接通的 MiniMaxH3AddGuide")
    if view.get("shots", 1) > 1:
        return _cand("addguide_chain", False,
                     reason="这是多镜头 Job，不是同一不中断镜头；AddGuide 不可跨剪辑镜头使用")
    if not view.get("shot_id"):
        return _cand("addguide_chain", False,
                     reason="缺少 shot_id；无法证明这是同一不中断镜头")
    if view["seconds"] > float(limits.single_pass_seconds) + 1e-6:
        return _cand(
            "addguide_chain", False,
            reason=(f"当前 Job {view['seconds']:g}s 超过 ComfyUI 单 Job {limits.single_pass_seconds:g}s；"
                    f"AddGuide 需要先拆成 ≤{limits.single_pass_seconds:g}s 的同一 Shot 连续 Job"),
        )
    if len(group) <= 1 or not any(g.get("shot_id") == view.get("shot_id") for g in group):
        return _cand("addguide_chain", False,
                     reason="没有同一 Shot 的相邻上一 Job；AddGuide 用于同一无切镜 Shot 的跨 Job 媒体条件续接")
    if pos <= 0:
        # 链首 Job 不需要 AddGuide 输入；把它作为链起点候选返回，供后续 Job 接续。
        chain_missing = [m.get("reason") for i, m in enumerate(all_group_mechs)
                         if i > 0 and not (m.get("available") and m.get("allowed"))]
        if chain_missing:
            return _cand(
                "addguide_chain", False,
                reason="同一 Shot 链中后续 Job 的工作流未接通 AddGuide：" + "；".join(x for x in chain_missing if x),
            )
        return _cand(
            "addguide_chain", True,
            parameters={"role": "chain_start", "shot_id": view["shot_id"],
                        "job_seconds": view["seconds"],
                        "max_job_seconds": float(limits.single_pass_seconds),
                        "shot_total_seconds": round(group_seconds, 6)},
            requires={"shot_id": view["shot_id"]},
            evidence=[f"链首 Job：后续同 Shot Job 需保持 ≤{limits.single_pass_seconds:g}s 并接 AddGuide"],
        )
    prev = group[pos - 1]
    if not (prev.get("shot_id") == view.get("shot_id") and view.get("shots") == 1 and prev.get("shots") == 1):
        return _cand("addguide_chain", False,
                     reason="上一 Job 不是同一 shot_id 的单镜头 Job；AddGuide 只能同 Shot 内部续接")
    # 链上每个后续 Job 的实际工作流都需要接通 AddGuide（链首 Job 不需要 AddGuide 节点）。
    missing = [g["id"] for idx, (g, m) in enumerate(zip(group, all_group_mechs))
               if idx > 0 and not (m.get("available") and m.get("allowed"))]
    if missing and view["id"] not in missing:
        return _cand("addguide_chain", False,
                     reason="同一 Shot 链上存在未接通 AddGuide 的后续 Job：" + "、".join(missing))
    video_ref = f"segments/{prev['id']}.mp4"
    return _cand(
        "addguide_chain", True,
        parameters={
            "action": "continue_chain",
            "source_job": prev["id"],
            "video_ref": video_ref,
            "shot_id": view["shot_id"],
            "addguide": True,
            "job_seconds": view["seconds"],
            "max_job_seconds": float(limits.single_pass_seconds),
            "shot_total_seconds": round(group_seconds, 6),
            "wiring": {
                "available": True,
                "evidence": list(mech.get("evidence") or []),
            },
        },
        requires={
            "addguide": True,
            "video_ref": video_ref,
            "shot_id": view["shot_id"],
        },
        evidence=list(mech.get("evidence") or []) + [
            f"ComfyUI 同 Shot 跨 Job 媒体条件续接：{prev['id']} → {view['id']}，总时长 {group_seconds:g}s"
        ],
    )


def _group_candidates(group, views, dps, fps, engine, transport, limits, shot_map,
                      contracts, mechanisms, graphs):
    """Shot group-level candidates: merge single_pass/windowed or a cross-Job chain."""
    import tela_window_plan as tw
    jids = [g["id"] for g in group]
    total = round(sum(g["seconds"] for g in group), 6)
    multi_shot = any(g.get("shots", 1) > 1 for g in group)
    out = {}
    # single_pass for the whole group (requires merging Jobs if >1)
    if multi_shot:
        out["single_pass"] = _cand(
            "single_pass", False,
            reason="Shot 组含多镜头 Job，不能用一次 single_pass 冒充；需按导演镜头切分",
        )
    elif engine == "tela":
        video_ref_reason = next((r for g in group
                                 if (r := _video_ref_limit_reason(g["raw"], total))), None)
        if video_ref_reason:
            out["single_pass"] = _cand("single_pass", False, reason=video_ref_reason)
        else:
            explicit = _declared_strategy(group[0]) == "single_pass"
            try:
                p = (_tela_single_pass_plan(total, fps) if explicit else
                     tw.plan(seconds=total, fps=fps, render_strategy="single_pass"))
                params = _strip_schema(p)
                if not explicit and int(params.get("total_frames") or 0) > tw.ordinary_single_pass_frames(fps):
                    out["single_pass"] = _cand(
                        "single_pass", False,
                        reason=(f"Shot 总时长 {total:g}s / {params['total_frames']} 帧超过普通单窗默认推荐窗口 "
                                f"{tw.ordinary_single_pass_frames(fps)} 帧 / {tw.ordinary_single_pass_seconds(fps):g}s"),
                        parameters=params)
                else:
                    params.update({"fps": fps, "prompt_blocks": 1,
                                   "requires_job_merge": len(jids) > 1})
                    note = (f"Shot 总时长 {total:g}s 在 Tela 常规单窗默认窗口内，可作为候选"
                            if int(params["total_frames"]) <= tw.ordinary_single_pass_frames(fps)
                            else f"Shot 总时长 {total:g}s 按显式 single_pass 声明保留，在引擎硬上限 "
                                 f"{tw.SINGLE_PASS_MAX_FRAMES} 帧内")
                    out["single_pass"] = _cand(
                        "single_pass", True, parameters=params,
                        requires={"render_strategy": "single_pass"},
                        evidence=[note + ("（需要合并当前多个 Job）" if len(jids) > 1 else "")],
                    )
            except (TypeError, ValueError) as exc:
                out["single_pass"] = _cand("single_pass", False, reason=str(exc))
    else:
        if total <= float(limits.single_pass_seconds) + 1e-6:
            out["single_pass"] = _cand(
                "single_pass", True,
                parameters={"seconds": total, "fps": fps,
                            "max_job_seconds": float(limits.single_pass_seconds),
                            "prompt_blocks": 1, "requires_job_merge": len(jids) > 1},
                requires={"render_strategy": "single_pass"},
                evidence=[f"Shot 总时长 {total:g}s ≤ {limits.single_pass_seconds:g}s"],
            )
        else:
            out["single_pass"] = _cand(
                "single_pass", False,
                reason=(f"同一 Shot 总时长 {total:g}s 超过 ComfyUI 单 Job {limits.single_pass_seconds:g}s；"
                        "CF 需要同 Shot 拆 Job 并接通 AddGuide"),
            )
    # windowed: one Job with internal windows (merge group if multiple Jobs)
    if multi_shot or engine not in ("tela", "comfyui"):
        out["windowed_long_video"] = _cand(
            "windowed_long_video", False,
            reason=("windowed_long_video 只支持 Tela/ComfyUI 同一不中断单镜头 Job，不适用于多镜头 Job"
                    if multi_shot else "windowed_long_video 只支持 Tela / ComfyUI"),
        )
    else:
        mech = _mechanism(mechanisms.get(jids[0]) or {}, "windowed_long_video")
        if not (mech.get("available") and mech.get("allowed")):
            out["windowed_long_video"] = _cand(
                "windowed_long_video", False, reason=mech.get("reason") or "窗口化当前不可用")
        else:
            try:
                if engine == "comfyui":
                    import cf_window_plan as cw
                    p = cw.plan(seconds=total, fps=fps, render_strategy="windowed_long_video")
                    wins = p.get("windows") or []
                    win_keys = ("block", "start_frame", "end_frame")
                    prompt_blocks = 1
                else:
                    p = tw.plan(seconds=total, fps=fps, render_strategy="windowed_long_video")
                    wins = tw.intervals(p, fps)
                    win_keys = ("block", "start_frame", "end_frame", "start_s", "end_s")
                    prompt_blocks = int(p.get("expected_windows") or 0)
                params = _strip_schema(p)
                params.update({
                    "fps": fps, "prompt_blocks": prompt_blocks,
                    "requires_job_merge": len(jids) > 1,
                    "windows": [{k: w.get(k) for k in win_keys} for w in wins],
                })
                if int(p.get("expected_windows") or 0) < 2:
                    out["windowed_long_video"] = _cand(
                        "windowed_long_video", False,
                        reason=f"Shot 总时长 {total:g}s 只产生 1 个窗口；不需要 windowed_long_video",
                        parameters=params,
                    )
                else:
                    if engine == "comfyui":
                        ev = [f"ComfyUI 同 Job 自动计算 {params['expected_windows']} 个窗口；"
                              "Runner 自动插入 MiniMaxH3ContextWindows，整段一份提示词"
                              + ("；当前多个 Job 需要合并为一个长 Job" if len(jids) > 1 else "")]
                    else:
                        ev = [f"Tela 同 Job 自动计算 {params['expected_windows']} 个窗口；"
                              + ("当前多个 Job 需要合并为一个长 Job" if len(jids) > 1 else
                                 "当前已是单 Job，直接按窗口生成 prompt blocks")]
                    out["windowed_long_video"] = _cand(
                        "windowed_long_video", True, parameters=params,
                        requires={"render_strategy": "windowed_long_video"},
                        evidence=ev,
                    )
            except (TypeError, ValueError) as exc:
                out["windowed_long_video"] = _cand("windowed_long_video", False, reason=str(exc))
    # cross-Job candidates are summarized from per-job compiler results later
    return {
        "single_pass": out["single_pass"],
        "windowed_long_video": out["windowed_long_video"],
        "tela_extend": None,
        "addguide_chain": None,
    }, total


def compile_generation_intents(scenes, *, engine: str, transport: str = "cli",
                               fps: int = 24, mode: str | None = None,
                               contract=None, mechanisms=None, graphs=None,
                               shot_map=None, max_segment_seconds=None) -> dict:
    """统一编译 Shot → Generation Unit → Job 的候选执行方式。

    只做确定性事实/参数计算：读取导演连续性意图、真实引擎能力与工作流接线，
    为 Single-pass / Windowed / Extend / AddGuide 生成候选和明确不支持原因。
    不执行模型，不替导演判断艺术好坏，不把任何弱机制冒充 AV latent continuation。
    """
    import continuity_capability as cc
    import engine_limits as el
    engine = str(engine or "").strip().lower()
    transport = str(transport or "cli").strip().lower() or "cli"
    fps = int(fps or 24)
    views = [_scene_view(scene, i, fps) for i, scene in enumerate(scenes or [])]
    if not views:
        raise ValueError("没有可编译的 Job/Scene")
    limits = el.limits_for(engine)
    if max_segment_seconds is not None:
        limits = type(limits)(limits.engine, limits.single_pass_seconds,
                              float(max_segment_seconds), limits.windowed)
    # 分组：只有同一 shot_id、单镜头、非切镜且在相邻 Job 才属于同一 Shot 连续组
    groups = []
    for view in views:
        if groups and _same_shot_continuation(groups[-1][-1], view):
            groups[-1].append(view)
        else:
            groups.append([view])
    graphs = graphs if isinstance(graphs, dict) else {}
    contract_arg, mech_arg = contract, mechanisms
    contracts, mech_docs = {}, {}
    unified_mech = mech_arg if isinstance(mech_arg, dict) and "mechanisms" in mech_arg else None
    for view in views:
        jid = view["id"]
        graph = graphs.get(jid)
        contracts[jid] = _resolve_doc(contract_arg, jid=jid, engine=engine, graph=graph,
                                      transport=transport, kind="capabilities")
        mech_docs[jid] = (unified_mech if unified_mech is not None else
                          _resolve_doc(mech_arg, jid=jid, engine=engine, graph=graph,
                                       transport=transport, kind="mechanisms"))
    mechanisms = mech_docs
    # shot_map 支持列表或字典；用于把 R1 的 Generation Unit 映射附着到 Shot / Job 编译结果
    shot_index = {}
    if isinstance(shot_map, dict):
        iterable = shot_map.get("shots") if isinstance(shot_map.get("shots"), list) else list(shot_map.values())
    elif isinstance(shot_map, list):
        iterable = shot_map
    else:
        iterable = []
    for row in iterable or []:
        if isinstance(row, dict) and row.get("shot_id"):
            shot_index[str(row["shot_id"])] = row

    jobs_out = {}
    shots_out = []
    warnings = []
    unsupported = []
    for group in groups:
        first = group[0]
        group_ids = [v["id"] for v in group]
        group_seconds = round(sum(v["seconds"] for v in group), 6)
        base_group_cands, _ = _group_candidates(
            group, views, jobs_out, fps, engine, transport, limits, shot_index,
            contracts, mechanisms, graphs)
        group_mech_docs = [mechanisms.get(v["id"]) or {} for v in group]
        # First compute per-job candidates
        job_cards = []
        for pos, view in enumerate(group):
            jid = view["id"]
            c_doc = contracts.get(jid) or {}
            m_doc = mechanisms.get(jid) or {}
            raw = view["raw"]
            intent = _normalize_intent(view, group, pos)
            cands = {
                "single_pass": _single_pass(view, engine, fps, limits),
                "windowed_long_video": _windowed_candidate(
                    view, engine, fps, _mechanism(m_doc, "windowed_long_video"), limits),
                "tela_extend": _extend_candidate(
                    view, views, group, pos, engine, transport, fps,
                    _mechanism(m_doc, "tela_extend")),
                "addguide_chain": _addguide_candidate(
                    view, views, group, pos, group_seconds, engine, limits,
                    _mechanism(m_doc, "addguide_chain"), group_mech_docs),
            }
            # 多镜头 Job 的 windowed/AddGuide 另行明确原因
            if view.get("shots", 1) > 1:
                for name, reason in (
                    ("windowed_long_video", "多镜头 Job 不是一条不中断长镜头，不能直接 windowed_long_video"),
                    ("addguide_chain", "多镜头 Job 不是同一不中断镜头，不能跨剪辑镜头使用 AddGuide"),
                ):
                    if cands[name]["available"]:
                        cands[name] = _cand(name, False, reason=reason)
            declared = _declared_strategy(view)
            if declared:
                chosen = cands.get(declared)
                if chosen and chosen.get("available"):
                    selection = "declared_available"
                    recommended = declared
                    basis = f"导演/配置已声明 {declared}，引擎能力与工作流接线检查通过"
                else:
                    selection = "declared_unsupported"
                    recommended = None
                    reason = (chosen or {}).get("reason") or "声明机制当前不可用"
                    basis = f"声明 {declared} 不可用：{reason}"
                    unsupported.append({"job_id": jid, "shot_id": view.get("shot_id"),
                                        "declared": declared, "reason": reason})
            elif view.get("shots", 1) > 1:
                if cands["single_pass"]["available"]:
                    recommended, selection = "single_pass", "recommended"
                    basis = "多镜头 Job 在单窗口内，按原镜头切分单次生成"
                else:
                    recommended, selection = None, "unsupported"
                    reason = cands["single_pass"].get("reason") or "多镜头 Job 超过单窗口能力"
                    basis = "多镜头 Job 无法自动编译：" + reason
                    unsupported.append({"job_id": jid, "shot_id": view.get("shot_id"),
                                        "reason": reason})
            elif engine == "tela":
                if len(group) == 1 or pos == 0:
                    avail = [n for n in ("single_pass", "windowed_long_video")
                             if cands[n]["available"]]
                    if len(avail) == 2:
                        recommended, selection = None, "requires_choice"
                        basis = ("single_pass 与 windowed_long_video 均可用；由导演结合表演、动作、"
                                 "摄影、剪辑、音乐、声音、参考约束、提示词密度与实际资源选择，"
                                 "Python 不按秒数代选")
                    elif avail:
                        recommended, selection = avail[0], "recommended"
                        basis = ("唯一可用候选：" + avail[0])
                    else:
                        recommended, selection = None, "unsupported"
                        reason = (cands["single_pass"].get("reason") or
                                  cands["windowed_long_video"].get("reason") or "无可用 Tela 执行方式")
                        basis = "Tela 无可用执行候选：" + reason
                        unsupported.append({"job_id": jid, "shot_id": view.get("shot_id"),
                                            "reason": reason})
                else:
                    if cands["tela_extend"]["available"]:
                        recommended, selection = "tela_extend", "recommended"
                        basis = "同 Shot 跨 Job 续接：用 Tela Extend 媒体桥接"
                    else:
                        recommended, selection = None, "unsupported"
                        reason = (cands["tela_extend"].get("reason") or
                                  "同 Shot 跨 Job 续接没有可用 Extend")
                        basis = "同 Shot 跨 Job 续接不可用：" + reason
                        unsupported.append({"job_id": jid, "shot_id": view.get("shot_id"),
                                            "reason": reason})
            else:  # comfyui
                if len(group) == 1:
                    if cands["single_pass"]["available"]:
                        recommended, selection = "single_pass", "recommended"
                        basis = f"CF 单 Job 在 {limits.single_pass_seconds:g}s 单窗内，single_pass"
                    elif cands["windowed_long_video"]["available"]:
                        recommended, selection = "windowed_long_video", "recommended"
                        basis = (f"CF 单 Job {view['seconds']:g}s 超过 {limits.single_pass_seconds:g}s 单窗；"
                                 "同一 Job 用 MiniMaxH3ContextWindows 窗口化长镜头")
                    else:
                        recommended, selection = None, "unsupported"
                        reason = (cands["single_pass"].get("reason") or "超过 CF 单窗") + "；" + (
                            cands["windowed_long_video"].get("reason") or "窗口化不可用") + "；" + (
                            cands["addguide_chain"].get("reason") or "需拆 Job 接 AddGuide")
                        basis = "CF 长镜头无法在当前单 Job 自动编译：" + reason
                        unsupported.append({"job_id": jid, "shot_id": view.get("shot_id"),
                                            "reason": reason})
                elif pos == 0:
                    if cands["single_pass"]["available"]:
                        recommended, selection = "single_pass", "recommended"
                        basis = "CF 同 Shot 链首 Job：single_pass 起链"
                    elif cands["windowed_long_video"]["available"]:
                        recommended, selection = "windowed_long_video", "recommended"
                        basis = "CF 同 Shot 链首 Job 超过单窗：同 Job 窗口化起链，后续 Job 接 AddGuide"
                    else:
                        recommended, selection = None, "unsupported"
                        reason = cands["single_pass"].get("reason") or (
                            f"链首 Job 超过 {limits.single_pass_seconds:g}s")
                        basis = "CF 链首 Job 超单窗：" + reason
                        unsupported.append({"job_id": jid, "shot_id": view.get("shot_id"),
                                            "reason": reason})
                else:
                    if cands["addguide_chain"]["available"]:
                        recommended, selection = "addguide_chain", "recommended"
                        basis = (f"CF 同 Shot 跨 Job 且总时长 >{limits.single_pass_seconds:g}s："
                                 "用已接通的 AddGuide 链")
                    else:
                        recommended, selection = None, "unsupported"
                        reason = (cands["addguide_chain"].get("reason") or
                                  "AddGuide 链不可用")
                        basis = "CF 同 Shot 跨 Job 续接不可用：" + reason
                        unsupported.append({"job_id": jid, "shot_id": view.get("shot_id"),
                                            "reason": reason})
            job_out = {
                "job_id": jid,
                "shot_id": view.get("shot_id"),
                "scene_id": view.get("scene_id"),
                "seconds": view["seconds"],
                "fps": fps,
                "shot_group": group_ids,
                "group_role": "single" if len(group) == 1 else ("chain_start" if pos == 0 else "continuation"),
                "intent": intent,
                "declared_strategy": declared,
                "candidates": cands,
                "recommended": recommended,
                "selection": selection,
                "selection_basis": basis,
                "required_inputs": (cands.get(recommended or declared or "") or {}).get("requires") or {},
                "blocking_reason": None if recommended else basis,
            }
            # Attach R1 Generation Units bound to this Job (if provided)
            map_entry = shot_index.get(view.get("shot_id") or "")
            units = []
            if map_entry:
                for unit in map_entry.get("generation_units") or []:
                    bindings = unit.get("jobs") or []
                    bound_ids = [str(b.get("job_id")) for b in bindings if isinstance(b, dict)]
                    if bound_ids and jid not in bound_ids:
                        continue
                    row = {k: v for k, v in unit.items() if k not in ("jobs",)}
                    row["job_ids"] = bound_ids
                    units.append(row)
            job_out["generation_units"] = units
            job_out["unit_ids"] = [u.get("id") or u.get("unit_id") for u in units]
            job_cards.append(job_out)
            jobs_out[jid] = job_out
            if view.get("continuity_mode") == "same_shot_continuation" and not view.get("shot_id"):
                warnings.append(f"{jid}: 声明 same_shot_continuation 但没有 shot_id，无法证明同一不中断 Shot")
        # finalize group-level cross-Job candidates
        if len(group) > 1:
            ext_cards = [jobs_out[j]["candidates"]["tela_extend"] for j in group_ids[1:]]
            if ext_cards and all(c.get("available") for c in ext_cards):
                params = {j: jobs_out[j]["candidates"]["tela_extend"]["parameters"]
                          for j in group_ids[1:]}
                base_group_cands["tela_extend"] = _cand(
                    "tela_extend", True,
                    parameters={"job_ids": group_ids,
                                "bridges": params,
                                "requires_job_merge": False},
                    requires={"extend_from_by_job": {j: group_ids[pos] for pos, j in enumerate(group_ids) if pos}},
                    evidence=[f"Tela Extend 覆盖同 Shot 链 {len(group_ids)} 个 Job 的全部相邻接缝"],
                )
            else:
                bad = next((c for c in ext_cards if not c.get("available")), None)
                base_group_cands["tela_extend"] = _cand(
                    "tela_extend", False,
                    reason=(bad or {}).get("reason") or "同 Shot 链存在未接通的 Tela Extend 接缝",
                )
            ag_cards = [jobs_out[j]["candidates"]["addguide_chain"] for j in group_ids[1:]]
            total_ok = group_seconds > float(limits.single_pass_seconds) + 1e-6
            if engine == "comfyui" and total_ok and ag_cards and all(c.get("available") for c in ag_cards):
                base_group_cands["addguide_chain"] = _cand(
                    "addguide_chain", True,
                    parameters={
                        "job_ids": group_ids,
                        "shot_id": first.get("shot_id"),
                        "shot_total_seconds": group_seconds,
                        "max_job_seconds": float(limits.single_pass_seconds),
                        "jobs": [{"job_id": jid, "role": ("chain_start" if i == 0 else "continue_chain"),
                                  "parameters": jobs_out[jid]["candidates"]["addguide_chain"]["parameters"]}
                                 for i, jid in enumerate(group_ids)],
                    },
                    requires={"shot_id": first.get("shot_id")},
                    evidence=[f"ComfyUI AddGuide 链覆盖 {len(group_ids)} 个同 Shot Job，"
                              f"总时长 {group_seconds:g}s > {limits.single_pass_seconds:g}s"],
                )
            else:
                if engine == "comfyui":
                    bad = next((c for c in ag_cards if not c.get("available")), None)
                    reason = ((bad or {}).get("reason") if bad else None) or (
                        f"同一 Shot 总时长 {group_seconds:g}s 不满足 AddGuide "
                        f">{limits.single_pass_seconds:g}s 政策")
                    base_group_cands["addguide_chain"] = _cand("addguide_chain", False, reason=reason)
                else:
                    base_group_cands["addguide_chain"] = _cand(
                        "addguide_chain", False,
                        reason="addguide_chain 只支持 ComfyUI MiniMaxH3AddGuide，Tela 不可用")
        else:
            base_group_cands["tela_extend"] = _cand(
                "tela_extend", False,
                reason="该组只有一个 Job，没有跨 Job Extend 接缝；长镜头优先 windowed_long_video")
            if engine != "comfyui":
                base_group_cands["addguide_chain"] = _cand(
                    "addguide_chain", False,
                    reason="addguide_chain 只支持 ComfyUI MiniMaxH3AddGuide，Tela 不可用")
            elif jobs_out[group_ids[0]]["candidates"]["addguide_chain"]["available"]:
                # 单 Job 超过单窗时上述 candidate 会给“链首”提示，放在 group 上仍标明需要拆 Job
                base_group_cands["addguide_chain"] = _cand(
                    "addguide_chain", False,
                    reason=(f"当前只有一个 Job；AddGuide 链需要将同一 Shot 拆成 "
                            f"≤{limits.single_pass_seconds:g}s 的连续 Job 并接通 MiniMaxH3AddGuide"),
                )
            else:
                base_group_cands["addguide_chain"] = _cand(
                    "addguide_chain", False,
                    reason=jobs_out[group_ids[0]]["candidates"]["addguide_chain"].get("reason")
                    or "同一 Shot 不满足 AddGuide 使用条件")
        # Group recommendation: don't silently cross an editorial boundary
        if len(group) == 1:
            group_rec = jobs_out[group_ids[0]]["recommended"]
            group_sel = jobs_out[group_ids[0]]["selection"]
        elif engine == "tela":
            if base_group_cands["tela_extend"]["available"]:
                group_rec, group_sel = "tela_extend", "recommended"
            elif base_group_cands["windowed_long_video"]["available"]:
                group_rec, group_sel = "windowed_long_video", "requires_choice"
            elif base_group_cands["single_pass"]["available"] and group_seconds <= limits.single_pass_seconds:
                group_rec, group_sel = "single_pass", "requires_choice"
                warnings.append(f"同 Shot {first.get('shot_id')} 跨 {len(group_ids)} 个 Job 但无 Extend；"
                                "可合并单次或补齐 Extend")
            else:
                group_rec, group_sel = None, "unsupported"
        else:
            if base_group_cands["addguide_chain"]["available"]:
                group_rec, group_sel = "addguide_chain", "recommended"
            elif base_group_cands["single_pass"]["available"]:
                group_rec, group_sel = "single_pass", "requires_choice"
                warnings.append(f"同 Shot {first.get('shot_id')} 跨 {len(group_ids)} 个 CF Job "
                                f"但总时长 {group_seconds:g}s ≤{limits.single_pass_seconds:g}s；建议合并或调整")
            else:
                group_rec, group_sel = None, "unsupported"
        shot_entry = {
            "shot_id": first.get("shot_id"),
            "scene_id": first.get("scene_id"),
            "job_ids": group_ids,
            "seconds": group_seconds,
            "fps": fps,
            "shot_status": (
                "multi_shot_job" if any(v.get("shots", 1) > 1 for v in group) else
                "same_shot_multi_job" if len(group) > 1 and first.get("shot_id") else
                "same_shot_single_job" if first.get("shot_id") else "independent_job"),
            "generation_units": ([u for u in (shot_index.get(first.get("shot_id") or "") or {}).get("generation_units") or []]
                                 if first.get("shot_id") else []),
            "intent": _normalize_intent(first, group, 0),
            "candidates": base_group_cands,
            "recommended": group_rec,
            "selection": group_sel,
            "blocking_reason": (None if group_rec or group_sel == "requires_choice"
                                else (unsupported[-1]["reason"] if unsupported else None)),
        }
        shots_out.append(shot_entry)
    # AI-facing concise summary
    summary = [
        f"引擎 {engine} / 传输 {transport} / {fps} fps；{len(shots_out)} 个 Shot 组、{len(jobs_out)} 个 Job。",
        "候选只来自真实引擎能力合同与工作流接线；不按引擎最大时长机械拆镜，也不把单一编辑镜头升格成新镜头。",
    ]
    for jid, row in jobs_out.items():
        rec = row.get("recommended") or "无"
        summary.append(f"{jid}（Shot {row.get('shot_id') or '?'}，{row['seconds']:g}s）："
                       f"{row['selection']} → {rec}｜{row['selection_basis']}")
    if not unsupported:
        summary.append("所有 Job 均存在可执行推荐；Tela 窗口化的 frames/overlap/blend/rope/expected_windows "
                       "已由编译器自动计算，AI 不需要填写底层帧参数。")
    return {
        "schema": COMPILATION_SCHEMA,
        "engine": engine,
        "transport": transport,
        "fps": fps,
        "mode": mode,
        "capabilities": {jid: doc for jid, doc in contracts.items()},
        "execution_mechanisms": {jid: doc for jid, doc in mechanisms.items()},
        "shots": shots_out,
        "jobs": jobs_out,
        "unsupported": unsupported,
        "warnings": warnings,
        "summary": summary,
        "manual_tela_frame_params_required": False,
        "not_native_av_latent_continuation": True,
    }


def _load_project_graphs(root, cfg):
    """Read actual workflow graph(s) without starting any engine or model process."""
    import json
    from pathlib import Path
    import importlib.util
    import sys
    root = Path(root).resolve()
    try:
        spec = importlib.util.spec_from_file_location(
            "_h3_compile_build", Path(__file__).resolve().parents[1] / "templates/build.py")
        build = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = build
        spec.loader.exec_module(build)
        graphs, _, _ = build.prepare_workflows(dict(cfg), root)
        return graphs if isinstance(graphs, dict) else {}
    except Exception:
        wf = str(cfg.get("video_workflow") or "")
        if not wf:
            return {}
        for path in (root / wf, Path(__file__).resolve().parents[1] / wf):
            if path.is_file():
                try:
                    return {wf: json.loads(path.read_text(encoding="utf-8"))}
                except Exception:
                    return {}
        return {}


def _load_project_shot_map(root, cfg):
    """Reuse R1 Shot -> Generation Unit map when the director source exists."""
    import json
    from pathlib import Path
    root = Path(root).resolve()
    mode = cfg.get("mode")
    try:
        import dance_jobs as dj
        import generation_units as gu
        import drama_timeline as dt
        if mode == "dance":
            path = root / "task/storyboard.json"
            if not path.is_file():
                return None
            board = json.loads(path.read_text(encoding="utf-8"))
            return gu.compile_dance_board(board, dj.jobs_for_storyboard(board))
        if mode == "drama":
            path = root / "task/drama/drama-plan.json"
            if not path.is_file():
                return None
            plan = json.loads(path.read_text(encoding="utf-8"))
            return dt.compile_generation_units(plan)
    except Exception:
        return None
    return None


def compile_project(root, *, job_id: str | None = None, fps: int | None = None,
                    contract=None, mechanisms=None) -> dict:
    """Compile a project's effective scenes from task/build-config.json."""
    import json
    from pathlib import Path
    import gen_build_config as gen
    import continuity_capability as cc
    root = Path(root).resolve()
    cfg_path = root / "task/build-config.json"
    if not cfg_path.is_file():
        raise ValueError(f"缺少 task/build-config.json：{root}")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    engine = str(cfg.get("engine") or "").strip().lower()
    if engine not in ("comfyui", "tela"):
        raise ValueError("build-config.engine 必须显式锁定为 comfyui / tela")
    mode = cfg.get("mode")
    transport = str((cfg.get("execution_policy") or {}).get("tela_transport")
                    or cfg.get("tela_transport") or "cli").strip().lower()
    fps_val = fps or cfg.get("fps") or (cfg.get("runtime") or {}).get("fps") or 24
    try:
        fps_val = int(fps_val)
    except (TypeError, ValueError):
        fps_val = 24
    items, _src, _source = gen.collect_segments(root, cfg)
    sc_cfg = cfg.get("scenes") if isinstance(cfg.get("scenes"), dict) else {}
    defaults = sc_cfg.get("defaults") if isinstance(sc_cfg.get("defaults"), dict) else {}
    overrides = sc_cfg.get("overrides") if isinstance(sc_cfg.get("overrides"), dict) else {}
    scenes = []
    for item in items:
        sid = str(item.get("id"))
        merged = {**defaults, **item, **(overrides.get(sid) or {})}
        merged["id"] = sid
        merged["seconds"] = item.get("seconds")
        scenes.append(merged)
    graphs = _load_project_graphs(root, cfg)
    scene_graphs = {}
    for sc in scenes:
        wf = str(sc.get("video_workflow") or cfg.get("video_workflow") or "")
        if wf and wf in graphs:
            scene_graphs[sc["id"]] = graphs[wf]
        elif graphs:
            # prepare_workflows may key graphs by workflow file name only
            first = next(iter(graphs.values()))
            scene_graphs[sc["id"]] = first
    shot_map = _load_project_shot_map(root, cfg)
    result = compile_generation_intents(
        scenes, engine=engine, transport=transport, fps=fps_val, mode=mode,
        contract=contract, mechanisms=mechanisms, graphs=scene_graphs,
        shot_map=shot_map)
    if job_id:
        if job_id not in result["jobs"]:
            raise ValueError(f"未知 Job：{job_id}")
        result["jobs"] = {job_id: result["jobs"][job_id]}
        result["shots"] = [s for s in result["shots"] if job_id in s.get("job_ids", [])]
        result["requested_job"] = job_id
    result["project"] = str(root)
    return result
