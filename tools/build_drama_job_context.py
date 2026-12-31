#!/usr/bin/env python3
"""Compile the minimal sufficient generation context for drama Jobs.

  python tools/build_drama_job_context.py <drama-plan.json> --job S01 \
      [--project <creative_project.json>] [--out <path>] [--no-capability-gate]
  python tools/build_drama_job_context.py <drama-plan.json> --all-jobs
      # every Job in one call -> task/generation/contexts/<JOB>.json

The context carries ONLY what the current shot needs plus the cross-shot
continuity state - never the whole project's characters or research material:

  - user hard constraints and creative freedom (from the user contract)
  - the scene(s)/beats the job's shot draws on
  - characters/assets actually in frame, with their asset/reference ids
  - the Job's event tracks, sliced from the Scene's authoritative scene_timeline
    and shifted to Job-local seconds (seven tracks, sound_events included)
  - the sound contract: voice profiles of everyone who speaks or is in frame,
    the Scene's audio direction, and the audio handoff in/out
  - handoff in/out
  - H3 mode allowance: mode + duration limit read from the plan/job
    (max_duration comes only from a verified registry record, when found)
  - the job's acceptance criteria
  - sha256 of plan / contract / canon / reference registry / asset registry

Capability status and user approval are recorded as facts in the context and
printed once; this tool never blocks on them (REVIEW_POLICY.md: the user's
confirmation is the only gate).

Exit codes: 0 = compiled, 1 = job not found or plan unreadable, 2 = usage.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from runtime_paths import sha256_file as _sha256_file

sys.path.insert(0, str(Path(__file__).resolve().parent))

import director_intent
from h3_rules.drama import voice_description_hash as _description_hash


UNDECIDED_LABEL = "未指定（由总导演决定）"


def rhythm_options():
    path = Path(__file__).resolve().parents[1] / "config/user-input-options.json"
    return json.loads(path.read_text(encoding="utf8"))["simple"]["rhythm_preference"]


def director_style(plan):
    """Pass the director's declared intent through unchanged; never pick a default style."""
    resolved = director_intent.resolve_for_plan(plan, "drama")
    options = rhythm_options()
    profiles = {row["key"]: row for row in options["options"]}
    intent = resolved.get("intent") or {}
    strategy = resolved["strategy"]
    if not resolved["declared"] or strategy == director_intent.UNDECLARED_STRATEGY:
        label, direction = UNDECIDED_LABEL, ""
    elif strategy in options["legacy"]:
        label = direction = options["legacy"][strategy]
    elif strategy in profiles:
        label, direction = profiles[strategy]["label"], profiles[strategy]["direction"]
    else:
        label = (resolved.get("style_brief_text") or strategy
                 if strategy in ("declared_in_style_brief", "declared_in_intent") else strategy)
        direction = resolved.get("direction") or resolved.get("style_brief_text", "")
    style_brief = intent.get("style_brief") if resolved["declared"] else ""
    priorities = intent.get("creative_priorities") or []
    return dict(
        rhythm_preference=strategy,
        label=label,
        direction=direction,
        style_brief=style_brief,
        source=resolved["source"],
        declared=resolved["declared"],
        intent_sha256=resolved["intent_sha256"],
        director_intent=intent or None,
        review_focus=resolved.get("review_focus", []),
        priorities=priorities or "导演声明的创作意图与用户授权优先。保留已设计的表演、台词和时间轴，不规定镜头数、停顿或固定审美。",
    )


def sha256_file(path: Path) -> str | None:
    try:
        return _sha256_file(path)
    except OSError:
        return None


def resolve(root: Path, rel: str | None) -> Path | None:
    if not rel:
        return None
    p = Path(rel)
    return p if p.is_absolute() else root / p


def _read_json_or_none(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _asset_map(root: Path, plan: dict) -> tuple[dict[str, dict], str | None]:
    rel = plan.get("asset_registry_ref")
    path = resolve(root, rel)
    if not path or not path.is_file():
        return {}, "asset_registry_missing"
    doc = _read_json_or_none(path)
    if not isinstance(doc, dict):
        return {}, "asset_registry_unreadable"
    return {a.get("asset_id"): a for a in doc.get("assets", [])
            if isinstance(a, dict) and a.get("asset_id")}, None


def _appearance_state(job: dict, assets: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    """Resolve declared visual-state assets for a Job's in/out handoff.

    Missing, wrong-owner or retired assets are reported as structural errors.
    Approval is reported separately: the user/director may still be reviewing it.
    """
    rows: list[dict] = []
    errors: list[dict] = []
    for side in ("handoff_in", "handoff_out"):
        for c in (job.get(side) or {}).get("characters", []) or []:
            if not isinstance(c, dict):
                continue
            cid = c.get("character_id")
            ids = c.get("appearance_state_asset_ids") or []
            resolved = []
            for aid in ids:
                asset = assets.get(aid)
                if asset is None:
                    errors.append({"code": "VISUAL_STATE_ASSET_MISSING",
                                   "character_id": cid, "asset_id": aid,
                                   "message": "appearance_state_asset_ids references an unregistered asset"})
                    continue
                if asset.get("owner_id") != cid:
                    errors.append({"code": "VISUAL_STATE_OWNER_MISMATCH",
                                   "character_id": cid, "asset_id": aid,
                                   "message": f"asset owner is {asset.get('owner_id')!r}"})
                if asset.get("status") != "active":
                    errors.append({"code": "VISUAL_STATE_NOT_ACTIVE",
                                   "character_id": cid, "asset_id": aid,
                                   "message": f"asset status is {asset.get('status')!r}"})
                approval = (asset.get("approval") or {}).get("status")
                if approval not in ("approved",):
                    errors.append({"code": "VISUAL_STATE_NOT_APPROVED",
                                   "character_id": cid, "asset_id": aid,
                                   "message": f"asset approval is {approval!r}; review before generation"})
                resolved.append({
                    "asset_id": aid,
                    "state_key": asset.get("state_key"),
                    "state_family": asset.get("state_family"),
                    "asset_type": asset.get("asset_type"),
                    "status": asset.get("status"),
                    "approval": approval,
                })
            if ids:
                rows.append({"character_id": cid, "side": side,
                             "asset_ids": list(ids), "assets": resolved})
    return rows, errors


def _appearance_sets(job: dict, side: str) -> dict[str, frozenset[str]]:
    out: dict[str, frozenset[str]] = {}
    for c in (job.get(side) or {}).get("characters", []) or []:
        if not isinstance(c, dict):
            continue
        cid = c.get("character_id")
        ids = c.get("appearance_state_asset_ids") or []
        if cid and ids:
            out[cid] = frozenset(ids)
    return out


def _appearance_bindings(rows: list[dict], picture_slots: list[dict]) -> list[dict]:
    """Project declared visual-state assets against the resolved Picture slots.

    A state ledger entry is design intent, not model input. Only assets that
    appear as a Picture slot (or are listed in a bound keyframe's
    state_asset_ids) actually reach the model; report any remainder as unbound.
    """
    if not picture_slots:
        return []
    bound: set[str] = set()
    for slot in picture_slots:
        if not isinstance(slot, dict):
            continue
        for key in ("manifest_id",):
            if slot.get(key):
                bound.add(str(slot[key]))
        for aid in slot.get("state_asset_ids") or []:
            if aid:
                bound.add(str(aid))
    out = []
    for row in rows or []:
        ids = [str(x) for x in row.get("asset_ids") or [] if x]
        if not ids:
            continue
        out.append({
            "character_id": row.get("character_id"),
            "side": row.get("side"),
            "required_asset_ids": ids,
            "bound_asset_ids": [aid for aid in ids if aid in bound],
            "unbound_asset_ids": [aid for aid in ids if aid not in bound],
        })
    return out


def _appearance_transition_warnings(scene: dict, job: dict) -> list[dict]:
    """Report an unexplained state change across adjacent Jobs in one Scene."""
    previous = None
    for other in scene.get("jobs", []):
        if other is job:
            break
        previous = other
    if previous is None:
        return []
    before = _appearance_sets(previous, "handoff_out")
    after = _appearance_sets(job, "handoff_in")
    transition = (job.get("handoff_in") or {}).get("appearance_transition") or {}
    explained = bool(transition.get("reason"))
    warnings = []
    for cid in sorted(set(before) | set(after)):
        if before.get(cid, frozenset()) == after.get(cid, frozenset()):
            continue
        if explained:
            continue
        warnings.append({
            "code": "APPEARANCE_STATE_CHANGED_WITHOUT_TRANSITION",
            "character_id": cid,
            "from": sorted(before.get(cid, frozenset())),
            "to": sorted(after.get(cid, frozenset())),
            "message": "相邻 Job 的外观状态不同，但 handoff_in 没有 appearance_transition.reason；"
                       "若是剧情换装/受伤/时间跳跃，请补声明；否则检查是否继承了过期状态",
        })
    return warnings



def _capability(root: Path, mode, engine) -> dict:
    """Look up video.h3.<mode> in the capability registry. Returns a factual record:
    status is verified / <declared status> / unregistered. Never a gate."""
    cap_id = f"video.h3.{str(mode).lower()}" if mode else None
    caps = (_read_json_or_none(root / "task/common/capability-registry.json") or {}).get("capabilities")
    records = ([dict(v, capability_id=k) for k, v in caps.items() if isinstance(v, dict)]
               if isinstance(caps, dict) else [c for c in (caps or []) if isinstance(c, dict)])
    hit = None
    for rec in records:
        if cap_id and rec.get("capability_id") == cap_id:
            provider = str(rec.get("provider", "")).lower()
            if not engine or not provider or provider == str(engine).lower():
                hit = rec
                break
    if hit is None:
        return {"required_capability_id": cap_id, "provider": engine, "status": "unregistered",
                "max_duration_seconds": None}
    verified = hit.get("status") == "verified"
    return {"required_capability_id": cap_id, "provider": engine,
            "status": str(hit.get("status") or "unregistered"),
            "max_duration_seconds": hit.get("limits", {}).get("max_duration_seconds") if verified else None}


def _approval(root: Path, plan_path: Path) -> str:
    """confirmed / stale / none, from task/approval.json {artifact, sha256}."""
    doc = _read_json_or_none(root / "task/approval.json")
    if not isinstance(doc, dict):
        return "none"
    artifact = Path(str(doc.get("artifact") or "").replace("\\", "/")).name
    if artifact == plan_path.name and doc.get("sha256") == sha256_file(plan_path):
        return "confirmed"
    return "stale"


def prepare_contexts(plan_path, project_file=None, *, only_job=None):
    """One read-only projection for a single compiler invocation. Never reused after writes."""
    import audio_decision
    import drama_binding
    import knowledge_architecture as ka
    from drama_timeline import drama_review_targets
    plan_path = Path(plan_path).resolve()
    root = plan_path.parent.parent.parent  # <root>/task/drama/plan.json -> <root>
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read plan: {exc}") from exc

    from drama_state import project_handoffs
    plan = project_handoffs(plan)
    jobs = {}
    for scene in plan.get("scenes", []):
        for job in scene.get("jobs", []):
            jid = job.get("job_id")
            if not isinstance(jid, str) or not jid or any(c in jid for c in "/\\:"):
                raise ValueError(f"invalid Job ID {jid!r}")
            if jid in jobs:
                raise ValueError(f"duplicate Job ID {jid}")
            jobs[jid] = (scene, job)
    if only_job is not None and only_job not in jobs:
        raise ValueError(f"job {only_job!r} not found in plan")
    if not jobs:
        raise ValueError("plan has no jobs")
    context_doc = _read_json_or_none(root / "task/creative_context.json") or {}
    project_doc = _read_json_or_none(root / "project.json") or {}
    engine = ((context_doc.get("execution") or {}).get("engine") or project_doc.get("engine")
              or (project_file and (_read_json_or_none(Path(project_file)) or {}).get("engine")))
    input_hashes = {}
    for key, rel in (("plan", str(plan_path)), ("contract", plan.get("contract_ref")),
                     ("canon", plan.get("canon_ref")),
                     ("reference_registry", plan.get("reference_registry_ref")),
                     ("asset_registry", plan.get("asset_registry_ref"))):
        p = Path(rel) if key == "plan" else resolve(root, rel)
        if p and p.is_file():
            input_hashes[key] = sha256_file(p)

    contract = _contract(root, plan)
    decision = audio_decision.resolve(plan)
    selected = [only_job] if only_job is not None else jobs
    tracks = {}
    native = {"h3_native", "h3_voice_reference"}
    routes = decision.get("job_routes") or {}
    if decision.get("strategy") in ("dialogue_drive", "mixed") and any(
            native.isdisjoint(routes.get(jid, {}).get("routes") or []) for jid in selected):
        import audio_production
        _, mix = audio_production.compose(root, plan)
        tracks = mix["tracks"]
    knowledge = ka.resolve("drama", root=root)
    writing = ka.writing_brief("drama", "prompts", excluded=knowledge["states"]["excluded"])
    return dict(plan=plan, path=plan_path, root=root, jobs=jobs, engine=engine, contract=contract,
                decision=decision, tracks=tracks, input_hashes=input_hashes,
                lines={row["line_id"]: row for row in plan.get("dialogue_lines", [])},
                approval=_approval(root, plan_path), assets=_asset_map(root, plan),
                pictures=drama_binding.preview(root, plan), style=director_style(plan),
                knowledge=knowledge, writing=writing, directions=ka.shot_context(root, "drama", res=knowledge),
                targets=drama_review_targets(plan, decision=decision))


def build_context(plan_path, job_id, project_file=None, *, note=lambda message: None):
    return project_job(prepare_contexts(plan_path, project_file, only_job=job_id), job_id, note=note)


def project_job(batch, job_id, *, note=lambda message: None):
    import audio_decision
    plan, root = batch["plan"], batch["root"]
    scene, job = batch["jobs"][job_id]
    contract, engine, decision = batch["contract"], batch["engine"], batch["decision"]
    # Keep legacy multi-shot and shot_id inputs readable. Current v2 plans use one Shot per Job.
    # Keep the director's shot_refs order - it is the playback order inside the Job.
    shot_ids = _job_shot_ids(job)
    shots = _job_shots(scene, shot_ids)
    shot = shots[0] if shots else None

    # One clock per Scene. The Job-local timeline is derived by slicing the Scene
    # timeline, never maintained as a second hand-written axis.
    start, end, window_source = _job_scene_window(scene, job)
    dur = float(job.get("duration_seconds") or 0)
    timeline, timeline_source, timeline_conflicts = _job_timeline(scene, job, start, end)
    if timeline_source == "scene" and plan.get("schema_version") == "drama-director-plan/v2":
        for event in timeline["dialogue_events"]:
            event["character_id"] = audio_decision.dialogue_line(batch["lines"], event)["character_id"]
    if timeline_conflicts:
        note(f"NOTE {job_id}: timeline split detected between scene_timeline and job.timeline: "
              f"{', '.join(timeline_conflicts[:4])}")

    # Visibility is authored, never inferred from speech or persistent world state.
    visibility = job_visibility(shots, timeline, start, end)
    from drama_state import job_world_state
    world_state = job_world_state(scene, start, end)
    frame_chars = list(dict.fromkeys(cid for row in visibility for cid in row["frame_subjects"]))
    involved = list(frame_chars)
    for track in ("actor_events", "performance_events", "dialogue_events", "reaction_events"):
        for ev in timeline.get(track, []):
            cid = ev.get("character_id")
            if cid and cid not in involved:
                involved.append(cid)
    for side in ("handoff_in", "handoff_out"):
        for ch in (job.get(side) or {}).get("characters", []):
            cid = ch.get("character_id")
            if cid and cid not in involved:
                involved.append(cid)
    for row in world_state:
        for ch in row["characters"]:
            cid = ch.get("character_id")
            if cid and cid not in involved:
                involved.append(cid)
    states = [cs for cs in plan.get("story_model", {}).get("character_states", [])
              if cs.get("character_id") in involved]

    # canonical dialogue lines used by this job; text stays in one place only.
    # A line that began before this Job's window is NOT re-sent in full: two
    # independent H3 generations would both speak the same sentence.
    import drama_binding
    dialogue_events = timeline.get("dialogue_events", [])
    entering_ids = {e.get("line_id") for e in dialogue_events if e.get("enters_mid_event")}
    line_ids = {e.get("line_id") for e in dialogue_events if e.get("line_id")} - entering_ids
    lines = [ln for ln in plan.get("dialogue_lines", []) if ln.get("line_id") in line_ids]
    continuing = [{"line_id": ln.get("line_id"), "character_id": ln.get("character_id"),
                   "voice_profile_id": ln.get("voice_profile_id"),
                   "rule": "本句在上一 Job 已开始；不要在这里从头重说，按导演接缝处理"}
                  for ln in plan.get("dialogue_lines", []) if ln.get("line_id") in entering_ids]

    # voice identity crosses Jobs; (S1)/(S2) are per-prompt speaker ids.
    # Do not filter profiles by the ids that happen to be filled in: a missing
    # binding must be reported, not silently dropped from the context.
    all_lines = list(lines) + list(continuing)
    speaking_chars = {ln.get("character_id") for ln in all_lines if ln.get("character_id")}
    profiles = [v for v in plan.get("voice_profiles", []) if isinstance(v, dict)]
    by_voice = {v.get("voice_id"): v for v in profiles if v.get("voice_id")}
    voice_binding_errors: list[dict] = []
    selected_voice_ids: set[str] = set()
    for ln in all_lines:
        lid, cid = ln.get("line_id"), ln.get("character_id")
        vid = ln.get("voice_profile_id")
        if not vid:
            voice_binding_errors.append({
                "code": "VOICE_PROFILE_UNBOUND", "line_id": lid, "character_id": cid,
                "message": "实际发声行没有 voice_profile_id；不要静默绑定或丢弃",
            })
            continue
        prof = by_voice.get(vid)
        if prof is None:
            voice_binding_errors.append({
                "code": "VOICE_PROFILE_UNKNOWN", "line_id": lid, "character_id": cid,
                "voice_id": vid, "message": "voice_profile_id 不在 voice_profiles 中",
            })
            continue
        selected_voice_ids.add(vid)
        if prof.get("character_id") != cid:
            voice_binding_errors.append({
                "code": "VOICE_PROFILE_CHARACTER_MISMATCH", "line_id": lid,
                "character_id": cid, "voice_id": vid,
                "message": f"该 Voice Profile 属于 {prof.get('character_id')!r}",
            })
    for cid in sorted(speaking_chars):
        if not any(v.get("character_id") == cid for v in profiles):
            voice_binding_errors.append({
                "code": "VOICE_PROFILE_MISSING", "character_id": cid,
                "message": "实际发声角色没有任何 Voice Profile",
            })

    voice_profiles: list[dict] = []
    for v in profiles:
        vid, cid = v.get("voice_id"), v.get("character_id")
        base = (v.get("voice_kind") or "base") == "base"
        if vid in selected_voice_ids or (cid in speaking_chars and base):
            if not any(x.get("voice_id") == vid for x in voice_profiles):
                voice_profiles.append(v)
    if not speaking_chars:
        for v in profiles:
            if v.get("character_id") in frame_chars and (v.get("voice_kind") or "base") == "base":
                if not any(x.get("voice_id") == v.get("voice_id") for x in voice_profiles):
                    voice_profiles.append(v)
    voice_profile_hashes = {
        v.get("voice_id"): _description_hash(v.get("voice_description"))
        for v in voice_profiles if v.get("voice_id")
    }

    # Per-Job speaker slots: same character keeps one (Sx) across every Shot
    # in this Job; the numbering may restart in the next independent Job.
    speaker_order = drama_binding.speaker_slots(dialogue_events, {line["line_id"]: line for line in all_lines})
    speaker_line_ids: dict[str, list[str]] = {}
    for ev in dialogue_events:
        lid = ev.get("line_id")
        ln = next((x for x in all_lines if x.get("line_id") == lid), None)
        cid = ln.get("character_id") if ln else ev.get("character_id")
        if not cid:
            continue
        if lid:
            speaker_line_ids.setdefault(cid, []).append(lid)
    speaker_bindings = [
        {"speaker_slot": f"S{i + 1}", "character_id": cid,
         "voice_id": next((x.get("voice_profile_id") for x in all_lines
                           if x.get("character_id") == cid and x.get("voice_profile_id")), None),
         "line_ids": speaker_line_ids.get(cid, [])}
        for i, cid in enumerate(speaker_order)
    ]

    # visual-state assets actually declared for this Job's entry/exit
    assets_by_id, asset_registry_error = batch["assets"]
    appearance_state, appearance_state_errors = _appearance_state(job, assets_by_id)
    if asset_registry_error and any(
            (c.get("appearance_state_asset_ids") or [])
            for side in ("handoff_in", "handoff_out")
            for c in (job.get(side) or {}).get("characters", []) or []):
        appearance_state_errors.append({
            "code": "ASSET_REGISTRY_MISSING", "message": asset_registry_error,
        })
    appearance_continuity_warnings = _appearance_transition_warnings(scene, job)


    # H3 capability: derived from the STRUCTURED h3_mode only (video.h3.<mode>).
    # Status and duration limit are facts copied from the registry; nothing here decides
    # whether the Job may be generated.
    mode = job.get("h3_mode")
    capability = _capability(root, mode, engine)
    approval = batch["approval"]
    note(f"NOTE {job_id}: capability {capability['required_capability_id']} "
          f"status={capability['status']} provider={engine}; plan approval={approval} "
          "(facts for the director and the user, not a gate)")
    for err in voice_binding_errors:
        note(f"NOTE {job_id}: {err['code']} {err.get('line_id') or err.get('character_id')}: "
              f"{err['message']}")
    for err in appearance_state_errors:
        note(f"NOTE {job_id}: {err['code']} {err.get('character_id') or ''} "
              f"{err.get('asset_id') or ''}: {err['message']}")
    for warn in appearance_continuity_warnings:
        note(f"NOTE {job_id}: {warn['code']} {warn['character_id']}: "
              f"{warn['message']}")

    # beats overlapping this job's window on the SCENE clock. Beat time_hint is
    # scene-local, so a job-local [0, dur] comparison silently picks the wrong beat
    # for every job after the first. Prefer an explicit job.scene_time_range; fall
    # back to the sum of previous job durations and mark the context as legacy.
    beat_refs = job.get("beat_refs")
    beats = []
    for b in scene.get("beats", []):
        if isinstance(beat_refs, list) and beat_refs:
            if b.get("beat_id") in beat_refs:
                beats.append(b)
            continue
        th = b.get("time_hint") or {}
        if not th or (th.get("start", 0) < end and th.get("end", end) > start):
            beats.append(b)

    # referenced assets in frame (props etc.)
    asset_refs: list[str] = []
    for src in ([scene.get("location_asset_id")]
                + [p.get("asset_id") for p in scene.get("blocking", {}).get("prop_states", [])]
                + [p.get("asset_id") for p in job.get("handoff_in", {}).get("props", [])]
                + [p.get("asset_id") for p in job.get("handoff_out", {}).get("props", [])]):
        if src and src not in asset_refs:
            asset_refs.append(src)

    job_routes = (decision.get("job_routes") or {}).get(job["job_id"]) or {}
    voice_references = []
    if any((row or {}).get("production_route") == "h3_voice_reference"
           for row in (decision.get("voice_routes") or {}).values()):
        import audio_production
        voice_references = audio_production.voice_reference_bindings(root, plan, job_id, decision=decision)
    audio_binding = batch["tracks"].get(job_id)
    projected, binding_issues = batch["pictures"]
    appearance_bindings = _appearance_bindings(
        appearance_state, (projected or {}).get(job["job_id"], []))
    for row in appearance_bindings:
        if row["unbound_asset_ids"]:
            note(f"NOTE {job_id}: APPEARANCE_STATE_UNBOUND {row['character_id']} "
                 f"{', '.join(row['unbound_asset_ids'])}: declared visual state is not in "
                 "resolved Picture slots; the model will not receive it")
    combat_events = _slice_combat_events(scene.get("combat_events"), start, end)
    vfx_events = _slice_events(scene.get("vfx_events"), start, end)
    import knowledge_architecture as ka
    style = dict(batch["style"])
    scope = ka.direction_scope(root, "drama", style.get("director_intent"),
                               scene_id=scene.get("scene_id"), shot_ids=shot_ids, context=batch["directions"])
    from review_coverage import shot_direction
    scope["shot_direction"] = shot_direction("drama")
    if isinstance(style["style_brief"], dict) and "shot_groups" in style["style_brief"]:
        brief = {k: v for k, v in style["style_brief"].items() if k != "shot_groups"}
        for key in ("label", "direction"):
            if style[key] == json.dumps(style["style_brief"], ensure_ascii=False, sort_keys=True):
                style[key] = json.dumps(brief, ensure_ascii=False, sort_keys=True)
        style["style_brief"] = brief
        style["director_intent"] = {**style["director_intent"], "style_brief": brief}
    context = {
        "direction_scope": scope,
        "picture_slots": projected.get(job["job_id"], []),
        "offscreen_speakers": sorted(c for c in speaking_chars if c and c not in frame_chars),
        "private_lines": [l["line_id"] for l in all_lines if l.get("vocal_mode")=="voiceover"],
        "source_review": [{"line_id":l["line_id"],"source_ref":l.get("source_ref"),
            "check":"Verify the original passage and adaptation scope; a source label is not proof."} for l in lines],
        "picture_issues": binding_issues,
        "picture_policy": "Use only local picture_label in both subject_definitions and retention_analysis. Never infer visibility from speech. Runtime frames control only the stated dimensions.",
        "director_review": "Check source text and knowledge boundaries. For each revelation trace stimulus, observable response, what remains private, and what the camera can see. Review changes of axis, occlusion, prop state and light in world space.",
        "schema_version": "drama-job-context/v1",
        "dialogue_drive": audio_binding,
        "voice_references": voice_references,
        "director_style": style,
        "subtitle_policy": "保留发声标签与台词，不把对白渲染为画面字幕；字幕仅在最终定剪后单独制作。",
        "audio_strategy": decision.get("strategy"),
        "audio_routes": job_routes,
        "audio_plan_blockers": decision.get("blockers") or [],
        "plan_ref": str(batch["path"]),
        "plan_id": plan.get("plan_id"),
        "plan_status": plan.get("status"),
        "plan_version": plan.get("plan_version"),
        "job_id": job.get("job_id"),
        "shot_refs": shot_ids,
        "shot_id": job.get("shot_id") or (shot_ids[0] if shot_ids else None),
        "scene_id": scene.get("scene_id"),
        "duration_seconds": dur,
        "job_scene_time_range": {"start": start, "end": end, "source": window_source},
        "timeline_source": timeline_source,
        "timeline_conflicts": timeline_conflicts,
        "beat_refs": beat_refs if isinstance(beat_refs, list) else [],
        "h3_mode": mode,
        "h3_limits": {"max_duration_seconds": capability["max_duration_seconds"]},
        "capability": capability,
        "plan_approval": approval,
        "user_contract": {
            "hard_constraints": [
                c if isinstance(c, dict) else {"kind": "hard", "text": str(c)}
                for c in contract.get("constraints", [])
                if not isinstance(c, dict) or c.get("kind") == "hard"
            ],
            "creative_freedom": contract.get("creative_freedom", []),
        },
        "directorial_thesis": plan.get("directorial_thesis", {}),
        "scene_dramatic_change": scene.get("dramatic_change"),
        "audience_state": scene.get("audience_state", {}),
        "characters_in_frame": frame_chars,
        "offscreen_characters": [cid for cid in involved if cid not in frame_chars],
        "visibility_authority": "Job cast union is for identity binding, NOT per-shot presence. Keep Subject definitions stable; place all appearance/occlusion/reveal restrictions in timed Shot descriptions. A cut cannot remove a world-state actor. No image recognition required.",
        "visibility_intervals": visibility,
        "world_state_intervals": world_state,
        "shot_visibility": [
            {"shot_id": sh.get("shot_id"),
             "job_local_range": [max(0, sh.get("scene_start", start) - start),
                                 min(dur, sh.get("scene_end", end) - start)],
             "declared_frame_subjects": list(dict.fromkeys(cid for row in visibility
                 if row["shot_id"] == sh.get("shot_id") for cid in row["frame_subjects"])),
             "subject_relationships": sh.get("subject_relationships", []),
             "other_scene_actors": [cid for cid in involved
                                   if not any(row["shot_id"] == sh.get("shot_id") and cid in row["frame_subjects"]
                                               for row in visibility)],
             "note": "Other actors are not absent from the world; check camera geometry and timed reveals against actor events. No inferred image visibility."}
            for sh in shots
        ],
        "character_states": states,
        "assets_in_frame": asset_refs,
        "beats": beats,
        "shot_designs": shots,
        "timeline": timeline,
        "timebase": {
            "job_local_seconds": ["timeline", "dialogue_events", "visibility_intervals", "world_state_intervals"],
            "scene_seconds": ["job_scene_time_range", "beats", "shot_designs", "audio_direction"],
            "note": "timeline/声音事件是 Job 本地 [0, duration)；beats、shot_designs、"
                    "job_scene_time_range、audio_direction 保持 Scene 时钟，不换算。",
        },
        "audio_direction": scene.get("audio_direction", {}),
        "dialogue_lines": lines,
        "dialogue_lines_continuing": continuing,
        "voice_profiles": voice_profiles,
        "voice_profile_hashes": voice_profile_hashes,
        "voice_binding_errors": voice_binding_errors,
        "speaker_bindings": speaker_bindings,
        "appearance_state": appearance_state,
        "appearance_state_bindings": appearance_bindings,
        "appearance_state_errors": appearance_state_errors,
        "appearance_continuity_warnings": appearance_continuity_warnings,
        "continuity_mode": job.get("continuity_mode"),
        "continuity_anchor": job.get("continuity_anchor"),
        "handoff_in": job.get("handoff_in", {}),
        "handoff_out": job.get("handoff_out", {}),
        "acceptance": job.get("acceptance", []),
        "input_hashes": batch["input_hashes"],
    }
    if plan.get("schema_version") == "drama-director-plan/v2":
        from review_coverage import drama_job_focus, shot_questions
        focus = drama_job_focus(scene, job, {s["shot_id"]: s for s in shots}, batch["lines"],
                                start, end, window_source, timeline, timeline_conflicts)
        scope["questions"] = shot_questions(focus)
        by_shot = {row["shot_id"]: row for row in focus}
        for row in context["shot_visibility"]:
            row.update(by_shot.get(row["shot_id"], {}))
        context["speech_windows"] = {
            row["line_id"]: row["speech_window"] for row in batch["targets"]["dialogue"]
            if row["line_id"] in line_ids or row["line_id"] in entering_ids}
    if batch.get("writing"):
        context["writing"] = batch["writing"]
    scope["guidance"] = ka.drama_guidance(
        root, scene=scene, shots=shots, combat_events=combat_events, vfx_events=vfx_events,
        window=(start, end), resolved=batch["knowledge"])
    # Earlier causes explain residual effects. Keep them outside the local action clock.
    triggers = {ev["trigger_ref"] for ev in combat_events + vfx_events if ev.get("trigger_ref")}
    if triggers:
        history = [{key: ev[key] for key in ("event_id", "actor", "outcome", "state_after",
                                            "source", "attached_to", "behavior") if key in ev}
                   for track in ("combat_events", "vfx_events")
                   for ev in scene.get(track) or []
                   if ev.get("event_id") in triggers and ev["end"] <= start]
        if history:
            scope["prior_causes"] = history
    # Compare the outgoing and incoming frames, without moving a neighbour's
    # dialogue or actions onto the current Job clock.
    scope["axis_definition"] = (scene.get("blocking") or {}).get("axis_definition")
    ordered = scene.get("shots") or []
    indices = [i for i, sh in enumerate(ordered) if sh.get("shot_id") in shot_ids]
    if indices:
        neighbours = {}
        for side, index, boundary in (("previous", indices[0] - 1, start), ("next", indices[-1] + 1, end)):
            current = ordered[indices[0] if side == "previous" else indices[-1]]
            cut = current.get("scene_start" if side == "previous" else "scene_end")
            if isinstance(cut, (float, int)) and abs(cut - boundary) > 1e-6:
                neighbours[side] = {"shot_id": current["shot_id"], "same_shot": True}
            elif 0 <= index < len(ordered):
                other = ordered[index]
                neighbours[side] = {k: other[k] for k in ("shot_id", "audience_purpose", "pov",
                                      "composition", "camera_design", "cut_in_reason", "cut_out_reason") if k in other}
        scope["adjacent_frames"] = neighbours
    if combat_events:
        context["combat_events"] = combat_events
    if vfx_events:
        context["vfx_events"] = vfx_events
    if combat_events or vfx_events:
        context["timebase"]["job_local_seconds"] = (
            context["timebase"]["job_local_seconds"] + ["combat_events", "vfx_events"])
    prop_states = (scene.get("blocking") or {}).get("prop_states") or []
    if prop_states:
        context["prop_states"] = prop_states

    from drama_timeline import review_notes
    guidance = review_notes(batch["targets"], job_id)
    if guidance:
        context["continuity_review"] = guidance
    return context


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("plan", help="path to drama-plan.json")
    parser.add_argument("--job", default=None, help="job_id to compile, e.g. S01")
    parser.add_argument("--all-jobs", action="store_true",
                        help="compile every Job in one call into task/generation/contexts/<JOB>.json")
    parser.add_argument("--project", default=None, help="creative_project.json for extra registration")
    parser.add_argument("--out", default=None, help="output path (default: stdout; with --all-jobs: "
                                                    "task/generation/contexts/<JOB>.json)")
    args = parser.parse_args(argv)
    if not args.job and not args.all_jobs:
        parser.error("pass --job <JOB> or --all-jobs")
    if args.all_jobs and args.out:
        parser.error("--all-jobs writes one file per Job; do not pass --out")

    if args.all_jobs:
        import artifact_compiler as compiler
        path = Path(args.plan).resolve()
        root = path.parent.parent.parent
        status, issues, outputs = compiler._compute_drama(root, plan_path=path, project_file=args.project,
                                                        note=lambda msg: print(msg, file=sys.stderr))
        if status != "READY":
            for issue in issues:
                print(f"ERROR: {issue['reason']}", file=sys.stderr)
            return 1
        try:
            compiler._atomic_commit(root, outputs)
        except (RuntimeError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(f"COMPILE-JOBS OK: {len(outputs)}/{len(outputs)} contexts -> {root / 'task/generation/contexts'}")
        return 0

    try:
        context = build_context(args.plan, args.job, args.project, note=lambda msg: print(msg, file=sys.stderr))
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    payload = json.dumps(context, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload, encoding="utf-8")
        print(f"compiled job {args.job} -> {out_path} ({len(payload)} bytes)")
    else:
        print(payload, end="")
    return 0


TRACKS = ("actor_events", "performance_events", "dialogue_events", "reaction_events",
          "camera_events", "composition_events", "sound_events")


def job_visibility(shots, timeline, start, end):
    """Project authored composition events to Job-local intervals; no visual inference."""
    rows = []
    for shot in shots:
        lo = max(0, round(shot.get("scene_start", start) - start, 3))
        hi = min(round(end - start, 3), round(shot.get("scene_end", end) - start, 3))
        if hi <= lo:
            continue
        events = [e for e in timeline.get("composition_events", [])
                  if "frame_subjects" in e and e["start"] < hi and e["end"] > lo]
        cuts = sorted({lo, hi} | {max(lo, e["start"]) for e in events}
                      | {min(hi, e["end"]) for e in events})
        for a, b in zip(cuts, cuts[1:]):
            active = [e for e in events if e["start"] <= a and e["end"] >= b]
            if len(active) > 1:
                raise ValueError("overlapping explicit visibility intervals")
            ids = active[0]["frame_subjects"] if active else (shot.get("composition") or {}).get("frame_subjects", [])
            rows.append({"shot_id": shot.get("shot_id"), "start": a, "end": b,
                         "frame_subjects": list(dict.fromkeys(ids)),
                         "source": "composition_event" if active else "shot_composition"})
    return rows


def planned_capture_visibility(reference_map, visibility_by_job, limitations=None):
    """Compact plan evidence for soft source captures, not observed image content.

    Missing or ambiguous coverage is unknown (null), not an empty visible cast.
    The end capture uses the final authored interval only when it reaches the
    declared source Job end, supplied by the caller in its visibility map.
    """
    limitations = limitations or {}
    result = {}
    for target, spec in (reference_map.get("per_segment") or {}).items():
        rows = []
        for ref in (spec or {}).get("runtime_refs") or []:
            if ref.get("pin_start"):
                continue
            source = ref.get("source_job")
            cap = ref.get("capture") or {}
            mode = cap.get("mode", "end")
            source_info = visibility_by_job.get(source) or {}
            intervals = source_info.get("intervals") or []
            duration = source_info.get("duration")
            points = (cap.get("points") or []) if mode == "timeline_grid" else [
                0 if mode == "start" else cap.get("seconds") if mode == "seconds" else duration]
            captures = []
            for t in points:
                matches = []
                if isinstance(t, (int, float)) and not isinstance(t, bool):
                    if mode == "end":
                        matches = [r for r in intervals if r["start"] < t and abs(r["end"] - t) < 1e-6]
                    else:
                        matches = [r for r in intervals if r["start"] <= t < r["end"]]
                r = matches[0] if len(matches) == 1 else None
                captures.append({"seconds": t, "shot_id": r["shot_id"] if r else None,
                                 "planned_frame_subjects": r["frame_subjects"] if r else None})
            rows.append({"source_job": source, "mode": mode, "captures": captures,
                         "limitation": limitations.get(source),
                         "authority": ref.get("authority") or []})
        if rows:
            result[target] = rows
    return result


def _job_shot_ids(job: dict) -> list[str]:
    """Real shots carried by one generation. v2 writes shot_refs; v1 wrote shot_id."""
    refs = job.get("shot_refs")
    if isinstance(refs, list) and refs:
        return [str(x) for x in refs]
    sid = job.get("shot_id")
    return [str(sid)] if sid else []


def _scene_timeline(scene: dict) -> dict | None:
    tl = scene.get("scene_timeline")
    return tl if isinstance(tl, dict) else None


def _slice_events(events, start: float, end: float) -> list[dict]:
    """Events overlapping [start, end) on the Scene clock -> Job-local [0, dur)."""
    out: list[dict] = []
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        s, e = ev.get("start"), ev.get("end")
        if not isinstance(s, (int, float)) or not isinstance(e, (int, float)):
            continue
        if e <= start or s >= end:
            continue
        item = dict(ev)
        item["scene_start"] = round(float(s), 3)
        item["scene_end"] = round(float(e), 3)
        item["start"] = round(max(float(s), start) - start, 3)
        item["end"] = round(min(float(e), end) - start, 3)
        # The event exists on both sides of the cut. `enters_mid_event` says it began
        # before this Job, so the Job must not speak/perform it again in full.
        item["carries_across_cut"] = float(s) < start - 1e-6 or float(e) > end + 1e-6
        item["enters_mid_event"] = float(s) < start - 1e-6
        if item["end"] <= 0:
            continue
        out.append(item)
    out.sort(key=lambda x: (x["start"], x["end"], str(x.get("event_id", ""))))
    return out


def _slice_combat_events(events, start: float, end: float) -> list[dict]:
    """Slice optional combat_events and their nested Scene-clock phases."""
    out = _slice_events(events, start, end)
    for item in out:
        if isinstance(item.get("phases"), list):
            item["phases"] = _slice_events(item["phases"], start, end)
    return out


def _timeline_diff(sliced: dict, job_timeline: dict | None, offset: float) -> list[str]:
    """Compare the derived slice with a hand-written Job timeline (migration aid)."""
    if not isinstance(job_timeline, dict):
        return []
    diffs: list[str] = []
    for track in TRACKS:
        written = {e.get("event_id"): e for e in (job_timeline.get(track) or [])
                   if isinstance(e, dict) and e.get("event_id")}
        for ev in sliced.get(track, []):
            other = written.get(ev.get("event_id"))
            if not other:
                continue
            for key in ("start", "end"):
                a, b = float(ev[key]), float(other.get(key, 0)) + offset
                if abs(a - b) > 0.05:
                    diffs.append(f"{track}.{ev['event_id']}.{key} {a:.2f}!={b:.2f}")
    return diffs


def _job_timeline(scene: dict, job: dict, start: float, end: float) -> tuple[dict, str, list[str]]:
    """Return (timeline, source, conflicts).

    scene_timeline present -> slice it (the authoritative path). Otherwise the
    hand-written Job timeline is used and the context says so honestly.
    """
    st = _scene_timeline(scene)
    if st is not None:
        sliced = {t: _slice_events(st.get(t), start, end) for t in TRACKS}
        return sliced, "scene", _timeline_diff(sliced, job.get("timeline"), start)
    written = job.get("timeline") if isinstance(job.get("timeline"), dict) else {}
    return {t: list(written.get(t) or []) for t in TRACKS}, "job_local", []


def _job_shots(scene: dict, shot_ids: list[str]) -> list[dict]:
    """Shots in the director's playback order (shot_refs), not scene list order."""
    by_id = {sh.get("shot_id"): sh for sh in scene.get("shots", [])}
    return [by_id[sid] for sid in shot_ids if sid in by_id]


def _job_scene_window(scene: dict, job: dict) -> tuple[float, float, str]:
    """Return the job's [start, end) on the scene clock and where it came from.

    Declared `scene_time_range` wins. Legacy plans without it are derived from the
    sum of preceding job durations, but the context says so instead of pretending
    the value was verified.
    """
    dur = float(job.get("duration_seconds") or 0)
    rng = job.get("scene_time_range")
    if (isinstance(rng, list) and len(rng) == 2
            and all(isinstance(v, (int, float)) and v >= 0 for v in rng)
            and rng[0] < rng[1]):
        return float(rng[0]), float(rng[1]), "declared"
    offset = 0.0
    for other in scene.get("jobs", []):
        if other is job:
            break
        offset += float(other.get("duration_seconds") or 0)
    return offset, offset + dur, "legacy_derived"


def _contract(root: Path, plan: dict) -> dict:
    p = resolve(root, plan.get("contract_ref"))
    if p and p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return {}


if __name__ == "__main__":
    sys.exit(main())

