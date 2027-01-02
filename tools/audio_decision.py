"""Sound-director decision resolution for drama plans.

Voice identity is decided before production.  A plan must declare either an
explicit legacy ``audio_strategy`` or the per-character/per-event
``audio_production_plan``.  Missing sound design is a first-class decision
state, never silently treated as ``native_av``.

This module is intentionally read-only and deterministic: it resolves routes,
checks declared capability evidence, and reports blockers.  It does not spawn
TTS, H3 or Tela.
"""

from __future__ import annotations

VOICE_ROUTES = ("audio.voice_generation", "index_tts")
MUSIC_ROUTES = ("audio.music_generation", "ace_music")
SFX_ROUTES = ("audio.sfx_generation", "moss_sfx")
ROUTES = ("h3_native", *VOICE_ROUTES, "h3_voice_reference", "audio_lock")
# Voice reference is H3-native performance with an identity-only audio ref;
# it is not an external delivery track and must not inherit measured_audio timing.
EXTERNAL_ROUTES = (*VOICE_ROUTES, "audio_lock")
LAYER_ROUTES = ("h3_native", "external_asset", *SFX_ROUTES, *MUSIC_ROUTES, "audio_lock")
IDENTITY_REQUIREMENTS = ("strict", "flexible")
TIMING_POLICIES = ("measured_audio", "performance_driven")
CONTINUITY_SCOPES = ("job", "scene", "whole_work")
VOICE_STATUSES = (
    "VOICE_CANDIDATE",
    "VOICE_VALIDATED",
    "LOCKED",
    "VOICE_FROZEN",
    "VOICE_MIGRATION",
)

# H3 native audio is available, but it does not promise a locked voice identity.
# 第三方 Provider 支持的路线默认可用，不记录是否跑通；只对明确不支持的路线阻断。
DEFAULT_CAPABILITIES = {
    "h3_native": {
        "status": "SUPPORTED",
        "evidence": "H3 built-in generated sound; voice identity is not locked.",
    },
    "audio.voice_generation": {
        "status": "SUPPORTED",
        "evidence": "Local candidate workflow only. Backend readiness and voice approval checked separately.",
    },
    "index_tts": {
        "status": "SUPPORTED",
        "evidence": "Local IndexTTS backend route.",
    },
    "h3_voice_reference": {"status": "SUPPORTED", "evidence": "Requires an actual voice reference binding. Identity must be checked on output."},
    "audio_lock": {"status": "SUPPORTED", "evidence": "Requires a bound audio track and provider support for the selected mode."},
}

ROUTE_STRATEGY = {
    "h3_native": "native_av",
    **dict.fromkeys(VOICE_ROUTES, "dialogue_drive"),
    "h3_voice_reference": "voice_reference",
}


def _strings(*values):
    out = []
    for value in values:
        if isinstance(value, str) and value.strip():
            out.append(value.strip())
        elif isinstance(value, (list, tuple)):
            out.extend(v.strip() for v in value if isinstance(v, str) and v.strip())
    return out


def capabilities(plan):
    raw = ((plan.get("audio_production_plan") or {}).get("capabilities") or {})
    result = {key: dict(value) for key, value in DEFAULT_CAPABILITIES.items()}
    if isinstance(raw, dict):
        for key, value in raw.items():
            if key in result and isinstance(value, dict):
                raw_status = str(value.get("status") or "SUPPORTED").upper()
                status = raw_status if raw_status in ("UNSUPPORTED", "DENIED", "UNAVAILABLE") else "SUPPORTED"
                result[key] = {
                    "status": status,
                    "evidence": str(value.get("evidence") or "").strip(),
                }
    return result


def dialogue_line(lines, event):
    """Resolve a Scene cue without ever silently replacing a conflicting legacy echo."""
    lid = event.get("line_id")
    line = lines.get(lid)
    if not line:
        raise ValueError(f"G7 dialogue mismatch {lid}: dialogue_lines 缺少对应原句")
    for key in ("character_id", "text"):
        if key in event and event[key] != line.get(key):
            raise ValueError(f"G7 dialogue mismatch {lid}: event.{key}={event[key]!r}, "
                             f"dialogue_lines.{key}={line.get(key)!r}。核对 line_id 后去除重复字段。")
    return line


def _speaking_chars(plan):
    return {
        line.get("character_id")
        for line in plan.get("dialogue_lines") or []
        if line.get("character_id")
    }


def _line_jobs(plan):
    """Map line_id to the job ids whose windows intersect its dialogue event."""
    result = {}
    for scene in plan.get("scenes") or []:
        jobs = [
            job for job in scene.get("jobs") or []
            if len(job.get("scene_time_range") or []) == 2
        ]
        for event in (scene.get("scene_timeline") or {}).get("dialogue_events") or []:
            line_id = event.get("line_id")
            if not line_id:
                continue
            start, end = event.get("start"), event.get("end")
            if start is None or end is None:
                continue
            spans = [
                job["job_id"] for job in jobs
                if max(job["scene_time_range"][0], start) < min(job["scene_time_range"][1], end)
            ]
            result[line_id] = spans
    return result


def _route_supported(route, caps):
    """Provider 支持即默认通过；只拒绝明确标注不支持的路线。"""
    cap = caps.get(route) or {}
    return str(cap.get("status") or "SUPPORTED").upper() not in ("UNSUPPORTED", "DENIED", "UNAVAILABLE")


def _resolve_legacy(plan, strategy, caps, blockers, warnings):
    lines = plan.get("dialogue_lines") or []
    chars = sorted(_speaking_chars(plan))
    route = {
        "native_av": "h3_native",
        "dialogue_drive": "index_tts",
        "voice_reference": "h3_voice_reference",
    }[strategy]
    identity = "strict" if strategy != "native_av" else "flexible"
    timing = "measured_audio" if route == "index_tts" else "performance_driven"
    voice_routes = {
        char: {
            "character_id": char,
            "production_route": route,
            "identity_requirement": identity,
            # A requirement is not evidence of a frozen voice or verified output.
            "status": "VOICE_CANDIDATE",
            "legacy": True,
        }
        for char in chars
    }
    line_routes = {
        line["line_id"]: {
            "line_id": line["line_id"],
            "character_id": line.get("character_id"),
            "production_route": route,
            "timing_policy": timing,
            "continuity_scope": "scene",
            "legacy": True,
        }
        for line in lines
        if line.get("line_id")
    }
    if not _route_supported(route, caps):
        blockers.append(
            f"E_AUDIO_CAPABILITY_UNVERIFIED: {route} 未验证，不能作为正式对白路线"
        )
    return voice_routes, line_routes


def _timeline_has_sound(plan):
    """True when scenes declare sound/ambience/music events, even without dialogue."""
    for scene in plan.get("scenes") or []:
        if (scene.get("scene_timeline") or {}).get("sound_events"):
            return True
        direction = scene.get("audio_direction") or {}
        if direction.get("ambience_beds") or direction.get("diegetic_music"):
            return True
        if direction.get("non_diegetic_score"):
            return True
    return False


LAYER_ALIASES = {
    "sound_events": ("sound_events", "sound", "sfx"),
    "ambience_beds": ("ambience_beds", "ambience", "ambient"),
    "diegetic_music": ("diegetic_music", "diegetic", "music"),
    "non_diegetic_score": ("non_diegetic_score", "score", "non_diegetic", "music"),
}


def layer_route(plan, layer, label=None, item=None):
    """Return the declared layer route row matching an event/layer.

    Sound-event rows match by event_id first, then by layer aliases.  Music
    rows commonly use layer="score"/"diegetic" without an event_id, so both
    keys are supported without inventing a default route.
    """
    raw = plan.get("audio_production_plan") or {}
    rows = list(raw.get("sound_events") or []) + list(raw.get("music_events") or [])
    item = item or {}
    ids = {
        value
        for value in (
            label,
            item.get("event_id"),
            item.get("bed_id"),
            item.get("source"),
        )
        if isinstance(value, str) and value
    }
    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("event_id") and row.get("event_id") in ids:
            return row
    aliases = set(LAYER_ALIASES.get(layer, (layer,)))
    for row in rows:
        if not isinstance(row, dict):
            continue
        row_layer = row.get("layer")
        if isinstance(row_layer, str) and row_layer in aliases:
            return row
    return None


def _resolve_new(plan, raw, caps, blockers, warnings):
    if not isinstance(raw, dict):
        blockers.append("E_AUDIO_PLAN_INVALID: audio_production_plan 必须为对象")
        return {}, {}, "mixed"
    lines = plan.get("dialogue_lines") or []
    chars = sorted(_speaking_chars(plan))
    voice_routes = {}
    line_routes = {}
    mode = str(raw.get("mode") or "").lower()
    if mode in ("none", "silent", "audio_none"):
        if lines or raw.get("sound_events") or raw.get("music_events") or _timeline_has_sound(plan):
            blockers.append("E_AUDIO_NONE_CONFLICT: mode=none 但计划仍含对白/声音事件")
        else:
            return {}, {}, "none"

    declared = raw.get("voice_profiles")
    if not isinstance(declared, list):
        blockers.append("E_AUDIO_VOICE_ROUTE_MISSING: audio_production_plan.voice_profiles 必须为数组")
        declared = []
    by_character = {}
    seen_voice_ids = set()
    for index, entry in enumerate(declared):
        where = f"audio_production_plan.voice_profiles[{index}]"
        if not isinstance(entry, dict):
            blockers.append(f"E_AUDIO_VOICE_ROUTE_INVALID: {where} 必须为对象")
            continue
        char = entry.get("character_id")
        if not char:
            blockers.append(f"E_AUDIO_VOICE_ROUTE_INVALID: {where} 缺少 character_id")
            continue
        if char in by_character:
            blockers.append(f"E_AUDIO_VOICE_ROUTE_DUPLICATE: {char} 有多个声音路线，一个角色只允许一个稳定身份")
            continue
        by_character[char] = entry
        voice_id = entry.get("voice_id")
        if not voice_id:
            blockers.append(f"E_AUDIO_VOICE_ROUTE_INVALID: {char} 缺少 voice_id")
        elif voice_id in seen_voice_ids:
            blockers.append(f"E_AUDIO_VOICE_ROUTE_DUPLICATE: {voice_id} 被多个角色复用")
        seen_voice_ids.add(voice_id)
        route = entry.get("production_route")
        if route not in ROUTES:
            blockers.append(f"E_AUDIO_ROUTE_INVALID: {char} 的 production_route 必须为 {ROUTES}")
            continue
        identity = entry.get("identity_requirement")
        if identity not in IDENTITY_REQUIREMENTS:
            blockers.append(
                f"E_AUDIO_IDENTITY_REQUIREMENT_MISSING: {char} 必须声明 identity_requirement=strict|flexible"
            )
            continue
        status = entry.get("status")
        if status and status not in VOICE_STATUSES:
            blockers.append(f"E_AUDIO_VOICE_STATUS_INVALID: {char} 的 status 非法: {status}")
        if identity == "strict" and status not in ("LOCKED", "VOICE_FROZEN"):
            warnings.append(
                f"W_AUDIO_VOICE_NOT_FROZEN: {char} 为 strict，正式生产前须锁定并冻结 Voice Profile"
            )
        # Voice identity must agree with the plan's voice_profiles registry.
        profiles = [
            p for p in plan.get("voice_profiles") or []
            if p.get("voice_id") == voice_id
        ]
        if voice_id and len(profiles) != 1:
            blockers.append(f"E_AUDIO_VOICE_PROFILE_MISSING: {char} 的 {voice_id} 在 voice_profiles 中不唯一")
        elif profiles and profiles[0].get("character_id") != char:
            blockers.append(f"E_AUDIO_VOICE_PROFILE_MISMATCH: {voice_id} 不属于 {char}")

        if not _route_supported(route, caps):
            blockers.append(
                f"E_AUDIO_CAPABILITY_UNSUPPORTED: {char} 选择 {route}，但该路线被明确标记为不支持"
            )
        if route == "h3_native":
            if identity == "strict" and not _strings(entry.get("native_voice_evidence")):
                blockers.append(
                    f"E_AUDIO_STRICT_NATIVE_UNPROVEN: {char} 要求 strict 固定声线，h3_native 无身份参考，须改用已验证的 h3_voice_reference 或提供跨 Job 实测证据"
                )
        elif route == "h3_voice_reference":
            if not (entry.get("reference_audio_id") or (profiles[0].get("reference_audio_id") if profiles else None)):
                blockers.append(f"E_AUDIO_REFERENCE_MISSING: {char} 选择 h3_voice_reference 但没有 reference_audio_id")
        elif route == "audio_lock":
            if not (entry.get("reference_audio_id") or entry.get("audio_asset_id")):
                blockers.append(f"E_AUDIO_LOCK_SOURCE_MISSING: {char} 选择 audio_lock 但没有音频资产")
        elif route in VOICE_ROUTES:
            if identity == "strict" and not (
                entry.get("reference_audio_id")
                or (profiles[0].get("reference_audio_id") if profiles else None)
            ):
                blockers.append(
                    f"E_AUDIO_VOICE_SAMPLE_MISSING: {char} 选择 strict {route}，但尚未绑定角色音色样本"
                )
        voice_routes[char] = {
            "character_id": char,
            "voice_id": voice_id,
            "production_route": route,
            "identity_requirement": identity,
            "status": status or "VOICE_CANDIDATE",
            "provider": entry.get("provider") or (profiles[0].get("provider") if profiles else None),
            "model_version": entry.get("model_version") or (profiles[0].get("model_version") if profiles else None),
            "reference_audio_id": entry.get("reference_audio_id")
            or (profiles[0].get("reference_audio_id") if profiles else None),
        }

    for char in chars:
        if char not in by_character:
            blockers.append(f"E_AUDIO_VOICE_ROUTE_MISSING: 发声角色 {char} 没有 production_route 决策")

    line_by_id = {line.get("line_id"): line for line in lines if line.get("line_id")}
    declared_events = raw.get("dialogue_events")
    if not isinstance(declared_events, list):
        blockers.append("E_AUDIO_EVENT_ROUTE_MISSING: audio_production_plan.dialogue_events 必须为数组")
        declared_events = []
    seen_lines = set()
    for index, entry in enumerate(declared_events):
        where = f"audio_production_plan.dialogue_events[{index}]"
        if not isinstance(entry, dict):
            blockers.append(f"E_AUDIO_EVENT_ROUTE_INVALID: {where} 必须为对象")
            continue
        line_id = entry.get("line_id")
        if not line_id:
            blockers.append(f"E_AUDIO_EVENT_ROUTE_INVALID: {where} 缺少 line_id")
            continue
        if line_id in seen_lines:
            blockers.append(f"E_AUDIO_EVENT_ROUTE_DUPLICATE: {line_id} 出现多个生产路线")
            continue
        seen_lines.add(line_id)
        line = line_by_id.get(line_id)
        if not line:
            blockers.append(f"E_AUDIO_EVENT_UNKNOWN_LINE: {line_id} 不在 dialogue_lines 中")
            continue
        char = entry.get("character_id") or line.get("character_id")
        if char != line.get("character_id"):
            blockers.append(f"E_AUDIO_SPEAKER_MISMATCH: {line_id} 的事件角色 {char} 与台词说话人不一致")
        route = entry.get("production_route")
        if route not in ROUTES:
            blockers.append(f"E_AUDIO_ROUTE_INVALID: {line_id} 的 production_route 必须为 {ROUTES}")
            continue
        voice_route = voice_routes.get(char, {})
        if voice_route and route != voice_route.get("production_route") and not _strings(entry.get("route_change_reason")):
            blockers.append(
                f"E_AUDIO_ROUTE_MISMATCH: {line_id} 的路线 {route} 与角色 {char} 的稳定路线 {voice_route.get('production_route')} 不一致，须显式说明"
            )
        if not _route_supported(route, caps):
            blockers.append(
                f"E_AUDIO_CAPABILITY_UNVERIFIED: {line_id} 选择 {route}，但该能力未验证"
            )
        identity = voice_route.get("identity_requirement")
        if route == "h3_native" and identity == "strict":
            entry_voice = next((v for v in declared if isinstance(v, dict) and v.get("character_id") == char), {})
            if not _strings(entry_voice.get("native_voice_evidence")):
                blockers.append(
                    f"E_AUDIO_STRICT_NATIVE_UNPROVEN: {line_id} 属于 strict 角色 {char}，不能用未经验证的 h3_native"
                )
        timing = entry.get("timing_policy")
        if timing not in TIMING_POLICIES:
            blockers.append(f"E_AUDIO_TIMING_POLICY_MISSING: {line_id} 必须声明 timing_policy=measured_audio|performance_driven")
        elif route in EXTERNAL_ROUTES and timing != "measured_audio":
            blockers.append(f"E_AUDIO_TIMING_CONFLICT: {line_id} 为外部音轨路线，必须用 measured_audio 安排表演")
        elif route in ("h3_native", "h3_voice_reference") and timing != "performance_driven":
            blockers.append(f"E_AUDIO_TIMING_CONFLICT: {line_id} 为 H3 原生表演，必须用 performance_driven")
        scope = entry.get("continuity_scope")
        if scope not in CONTINUITY_SCOPES:
            blockers.append(f"E_AUDIO_CONTINUITY_SCOPE_MISSING: {line_id} 必须声明 continuity_scope")
        line_routes[line_id] = {
            "line_id": line_id,
            "character_id": char,
            "production_route": route,
            "timing_policy": timing,
            "continuity_scope": scope,
            "route_change_reason": entry.get("route_change_reason"),
        }
    for line_id in sorted(set(line_by_id) - seen_lines):
        blockers.append(f"E_AUDIO_EVENT_ROUTE_MISSING: 台词 {line_id} 没有逐事件声音路线")

    line_jobs = _line_jobs(plan)
    for line_id, row in line_routes.items():
        jobs = line_jobs.get(line_id) or []
        if len(jobs) > 1 and row.get("continuity_scope") == "job":
            blockers.append(
                f"E_AUDIO_CONTINUITY_JOB_SPLIT: {line_id} 跨 Job {jobs}，continuity_scope=job 会把一句台词切成多段"
            )

    for key in ("sound_events", "music_events"):
        rows = raw.get(key)
        if rows is None:
            continue
        if not isinstance(rows, list):
            blockers.append(f"E_AUDIO_LAYER_INVALID: {key} 必须为数组")
            continue
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                blockers.append(f"E_AUDIO_LAYER_INVALID: {key}[{index}] 必须为对象")
                continue
            route = row.get("production_route")
            if not route:
                blockers.append(
                    f"E_AUDIO_LAYER_ROUTE_MISSING: {key}[{index}] 必须显式声明 production_route={LAYER_ROUTES}"
                )
            elif route not in LAYER_ROUTES:
                blockers.append(f"E_AUDIO_LAYER_ROUTE_INVALID: {key}[{index}] 的 production_route 非法: {route}")

    routes_used = {row.get("production_route") for row in line_routes.values() if row.get("production_route")}
    if len(routes_used) > 1:
        strategy = "mixed"
    elif routes_used:
        strategy = ROUTE_STRATEGY.get(next(iter(routes_used)), "mixed")
    else:
        strategy = "none"
    return voice_routes, line_routes, strategy


def resolve(plan):
    """Resolve declared sound decisions without inventing a default."""
    plan = plan or {}
    caps = capabilities(plan)
    blockers, warnings = [], []
    voice_routes, line_routes = {}, {}
    strategy = None
    explicit = False
    state = "NEEDS_AUDIO_DESIGN"

    if "audio_production_plan" in plan and plan.get("audio_production_plan") is not None:
        explicit = True
        voice_routes, line_routes, strategy = _resolve_new(
            plan, plan.get("audio_production_plan"), caps, blockers, warnings
        )
        state = "BLOCKED" if blockers else "READY"
    elif "audio_strategy" in plan and plan.get("audio_strategy"):
        explicit = True
        strategy = plan.get("audio_strategy")
        if strategy not in ("native_av", "voice_reference", "dialogue_drive"):
            blockers.append(f"E_AUDIO_STRATEGY_INVALID: 未知 audio_strategy={strategy}")
            strategy = None
        else:
            voice_routes, line_routes = _resolve_legacy(plan, strategy, caps, blockers, warnings)
        state = "BLOCKED" if blockers else "READY"
    else:
        # 原生 H3 提示词本身可以承载对白与环境声；未填写声音路线 JSON 不构成编译阻断。
        # 保留 NEEDS_AUDIO_DESIGN 状态供外部 TTS/音频批产探针识别，但移入非阻断 warnings。
        warnings.append(
            "W_AUDIO_NATIVE_DEFAULT: 未声明 audio_production_plan/audio_strategy，"
            "对白与声音默认由 H3 原生提示词承载（不阻断提示词编译与生成）；"
            "如需外部 TTS、固定音色样本或锁定音轨，请显式声明 production_route。"
        )

    job_routes = {}
    for scene in plan.get("scenes") or []:
        for job in scene.get("jobs") or []:
            jid = job.get("job_id")
            if jid:
                job_routes.setdefault(jid, {"routes": set(), "line_ids": []})
        for event in (scene.get("scene_timeline") or {}).get("dialogue_events") or []:
            line_id = event.get("line_id")
            row = line_routes.get(line_id)
            if not row:
                continue
            for job in scene.get("jobs") or []:
                span = job.get("scene_time_range") or []
                if len(span) == 2 and max(span[0], event.get("start", 0)) < min(span[1], event.get("end", 0)):
                    jid = job.get("job_id")
                    if jid:
                        job_routes.setdefault(jid, {"routes": set(), "line_ids": []})
                        job_routes[jid]["routes"].add(row.get("production_route"))
                        job_routes[jid]["line_ids"].append(line_id)
    for row in job_routes.values():
        row["routes"] = sorted(r for r in row["routes"] if r)
        row["mixed_within_job"] = len(row["routes"]) > 1
    mixed_within_job = [jid for jid, row in job_routes.items() if row.get("mixed_within_job")]

    return {
        "state": state,
        "strategy": strategy,
        "explicit": explicit,
        "voice_routes": voice_routes,
        "line_routes": line_routes,
        "job_routes": job_routes,
        "mixed_within_job": mixed_within_job,
        "capabilities": caps,
        "blockers": blockers,
        "warnings": warnings,
        "next_step": (
            "先完成逐角色声音路线与逐事件制作方式决策（audio_production_plan），不要默认 native_av。"
            if state == "NEEDS_AUDIO_DESIGN"
            else blockers[0]
            if blockers
            else "运行 audio timing / produce 按声明路线继续。"
        ),
    }


def design_contract_issues(root, plan):
    """Unified design-time audio decision + voice sample facts (shared by gate and compiler)."""
    from pathlib import Path
    if not isinstance(plan, dict):
        return ["E_AUDIO_PLAN_INVALID: drama plan is not a JSON object"]
    try:
        decision = resolve(plan)
    except Exception as exc:  # noqa: BLE001
        return [f"E_AUDIO_PLAN_INVALID: {exc}"]
    issues = [str(x) for x in (decision.get("blockers") or [])]
    routes = decision.get("voice_routes") or {}
    try:
        import audio_production
    except Exception as exc:  # noqa: BLE001
        return issues + ([f"E_AUDIO_VALIDATION_UNAVAILABLE: {exc}"] if routes else [])
    root = Path(root)
    if any(isinstance(v, dict) and v.get("production_route") == "h3_voice_reference"
           for v in routes.values()):
        try:
            audio_production.voice_reference_bindings(root, plan)
        except Exception as exc:  # noqa: BLE001
            issues.append(f"E_AUDIO_VOICE_SAMPLE_INVALID: {exc}")
    checked = set()
    for line in plan.get("dialogue_lines") or []:
        if not isinstance(line, dict):
            continue
        char = line.get("character_id")
        route = routes.get(char) if isinstance(routes.get(char), dict) else {}
        if char in checked:
            continue
        if not (route.get("production_route") in VOICE_ROUTES or route.get("reference_audio_id")):
            continue
        checked.add(char)
        try:
            audio_production.voice(root, plan, line)
        except Exception as exc:  # noqa: BLE001
            issues.append(f"E_AUDIO_VOICE_SAMPLE_INVALID: {char}: {exc}")
    return issues
