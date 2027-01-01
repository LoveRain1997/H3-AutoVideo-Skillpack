"""Execution continuity for Drama Jobs.

This module validates only execution facts and actual visual-state asset
bindings. It never turns director prose, pose/location snapshots, or matching
JSON values into a claim that two independently generated Jobs inherit each
other's pixels. Independent Jobs must either use a real engine continuation
mechanism or rely on a director-authored edit/transition; text alone is not a
carrier.
"""
from __future__ import annotations

from math import isclose
from pathlib import Path

EPS = 1e-6
CONTINUOUS = {"same_shot_continuation", "same_scene_new_angle", "reaction_shot"}
JUMPS = {"time_jump", "location_change"}


def same_time(a, b):
    return isclose(a, b, rel_tol=0, abs_tol=EPS)


def _jump_starts(scene):
    """Real time/location jump boundaries declared by execution Jobs."""
    result = []
    for job in scene.get("jobs") or []:
        if not isinstance(job, dict) or job.get("continuity_mode") not in JUMPS:
            continue
        window = job.get("scene_time_range")
        if isinstance(window, (list, tuple)) and window:
            result.append(window[0])
    return result


def _is_jump_at(scene, at):
    return isinstance(at, (int, float)) and not isinstance(at, bool) and any(
        same_time(at, boundary) for boundary in _jump_starts(scene))


def _state_rows(scene):
    rows = (scene.get("blocking") or {}).get("state_timeline") or []
    return [row for row in rows if isinstance(row, dict)]


def state_at(scene, time, *, outgoing=False):
    rows = _state_rows(scene)
    eligible = [s for s in rows
                if isinstance(s.get("at"), (int, float))
                and s["at"] <= time + EPS
                and not (outgoing and same_time(s["at"], time) and _is_jump_at(scene, s["at"]))]
    return eligible[-1] if eligible else None


def job_world_state(scene, start, end):
    """Declared visual-state asset bindings over the Job window, never prose."""
    rows = _state_rows(scene)
    if not rows or end <= start:
        return []
    cuts = [start] + [r["at"] for r in rows
                      if isinstance(r.get("at"), (int, float)) and start < r["at"] < end] + [end]
    result = []
    for a, b in zip(cuts, cuts[1:]):
        row = state_at(scene, a)
        if row is None:
            continue
        characters = [
            {"character_id": c["character_id"],
             "appearance_state_asset_ids": list(c.get("appearance_state_asset_ids") or [])}
            for c in row.get("characters") or []
            if isinstance(c, dict) and c.get("character_id")
        ]
        props = [
            {"asset_id": p["asset_id"],
             "visual_state_asset_id": p.get("visual_state_asset_id")}
            for p in row.get("props") or []
            if isinstance(p, dict) and p.get("asset_id")
        ]
        result.append({"start": a - start, "end": b - start,
                       "state_id": row.get("state_id"),
                       "characters": characters, "props": props})
    return result


def state_errors(scene):
    """Check state-asset row structure and Job continuity mechanisms only."""
    errors = []
    sid = scene.get("scene_id") or "?"
    jobs, shots = scene.get("jobs") or [], scene.get("shots") or []

    def fail(where, msg):
        errors.append({"path": where, "message": msg})

    rows = _state_rows(scene)
    if rows:
        last_range = jobs[-1].get("scene_time_range") if jobs else None
        duration = (last_range[1] if isinstance(last_range, (list, tuple)) and len(last_range) == 2
                    else next((s.get("scene_end") for s in reversed(shots)
                               if isinstance(s.get("scene_end"), (int, float))), 0))
        ids = set()
        previous = None
        for row in rows:
            at = row.get("at")
            where = f"{sid}/{row.get('state_id')}"
            if (not isinstance(at, (int, float)) or isinstance(at, bool)
                    or row.get("state_id") in ids or at > duration + EPS
                    or (previous is None and not same_time(at, 0))
                    or (previous and at <= previous["at"] + EPS)):
                fail(where, "E_SCENE_STATE_TIME: duplicate id or non-increasing/out-of-scene state time")
                continue
            ids.add(row["state_id"])
            for field, key in (("characters", "character_id"), ("props", "asset_id")):
                values = [x.get(key) for x in row.get(field) or [] if isinstance(x, dict)]
                if len(set(values)) != len(values):
                    fail(where, f"E_SCENE_STATE_DUPLICATE: {field}")
            previous = row

    for i, job in enumerate(jobs):
        where = f"{sid}/{job.get('job_id')}"
        mode = job.get("continuity_mode")
        if (job.get("continuity_anchor") or {}).get("require_user_source_confirmation") is True and (
                i == 0 or mode not in CONTINUOUS):
            fail(where, "E_USER_SOURCE_CONFIRMATION: requires a preceding continuous Scene Job")
        if not mode:
            # Minimal execution contracts may omit continuity_mode; only explicit
            # continuous mechanisms or entry_preparation carriers are enforced.
            continue
        if i == 0:
            if mode in CONTINUOUS:
                fail(where, "E_CONTINUITY_SOURCE: first Job cannot declare continuity from a missing preceding Job")
            continue
        if mode not in CONTINUOUS:
            continue
        prev = jobs[i - 1]
        anchor = job.get("continuity_anchor") or {}
        method = anchor.get("method")
        if not method:
            fail(where, "E_CONTINUITY_ANCHOR_MISSING: select an actual state carrier or explicit edit")
        if method in ("native_start", "addguide", "tela_extend") and mode != "same_shot_continuation":
            fail(where, "E_CONTINUITY_CAMERA: old full-frame pin/guide cannot assert a new camera angle")
        if method == "target_keyframe" and not anchor.get("reference_id"):
            fail(where, "E_CONTINUITY_ANCHOR_ID: target keyframe requires resolved asset ID")
        if method == "text_only":
            fail(where, "E_CONTINUITY_ANCHOR_TEXT_ONLY: text_only is not a visual carrier for a continuing seam; "
                        "use runtime_ref (soft state frame), target_keyframe, native_start, addguide or tela_extend")
        prev_refs = prev.get("shot_refs") or []
        curr_refs = job.get("shot_refs") or []
        if mode == "same_shot_continuation" and prev_refs and curr_refs and prev_refs[-1] != curr_refs[0]:
            fail(where, "E_CONTINUITY_SHOT: same-shot continuation does not share its boundary Shot")
        if (mode in ("same_scene_new_angle", "reaction_shot") and prev_refs and curr_refs
                and prev_refs[-1] == curr_refs[0]):
            fail(where, "E_CONTINUITY_SHOT: new-angle/reaction cut must reference the actual new Shot")

    # action_previsualization moment references and dependency DAG (facts only)
    state_ids = {row.get("state_id") for row in rows}
    camera_ids = {c["event_id"] for c in (scene.get("scene_timeline") or {}).get("camera_events", [])
                  if isinstance(c, dict) and c.get("event_id")}
    inherit_dims = {"pose", "blocking", "equipment", "damage", "environment", "camera"}
    for shot in shots:
        ap = shot.get("action_previsualization")
        if not isinstance(ap, dict):
            continue
        status = ap.get("status")
        if status is None:
            legacy = ap.get("required")
            status = "required" if legacy is True else "not_required" if legacy is False else None
        where = f"{sid}/{shot.get('shot_id')}"
        if status == "not_required":
            continue
        if status == "unresolved":
            fail(where, "E_ACTION_PREVIS_UNRESOLVED: action_previsualization.status=unresolved; "
                        "resolve the decision before compile/generate")
            continue
        if status != "required":
            fail(where, f"E_ACTION_PREVIS_STATUS: action_previsualization.status must be "
                        f"required / not_required / unresolved, got {status!r}")
            continue
        moments = [m for m in (ap.get("moments") or []) if isinstance(m, dict) and m.get("id")]
        by_id = {str(m["id"]): m for m in moments}
        edges = {}
        for m in moments:
            mid = str(m["id"])
            where = f"{sid}/{shot.get('shot_id')}/{mid}"
            if m.get("state_ref") and m["state_ref"] not in state_ids:
                fail(where, f"E_ACTION_MOMENT_REF: unknown state_ref {m['state_ref']}")
            if m.get("camera_ref") and m["camera_ref"] not in camera_ids:
                fail(where, f"E_ACTION_MOMENT_REF: unknown camera_ref {m['camera_ref']}")
            deps = m.get("depends_on") or []
            if not isinstance(deps, list):
                fail(where, "E_ACTION_MOMENT_DAG: depends_on must be a list")
                deps = []
            edges[mid] = []
            for dep in deps:
                did = dep.get("moment_id") if isinstance(dep, dict) else dep
                if did not in by_id:
                    fail(where, f"E_ACTION_MOMENT_DAG: unknown dependency {did!r}")
                    continue
                if did == mid:
                    fail(where, "E_ACTION_MOMENT_DAG: self dependency")
                if isinstance(dep, dict):
                    bad = [d for d in (dep.get("inherit") or []) if d not in inherit_dims]
                    if bad:
                        fail(where, f"E_ACTION_MOMENT_DAG: unknown inherit dimensions {bad}")
                try:
                    if float(by_id[did].get("scene_time")) > float(m.get("scene_time")) + EPS:
                        fail(where, f"E_ACTION_MOMENT_DAG: future dependency {did}")
                except (TypeError, ValueError):
                    fail(where, f"E_ACTION_MOMENT_DAG: non-numeric scene_time for {did}")
                edges[mid].append(did)
        visiting, done = set(), set()

        def walk(node):
            if node in done:
                return
            if node in visiting:
                fail(f"{sid}/{shot.get('shot_id')}/{node}", "E_ACTION_MOMENT_DAG: dependency cycle")
                return
            visiting.add(node)
            for child in edges.get(node, []):
                walk(child)
            visiting.discard(node)
            done.add(node)
        for mid in edges:
            walk(mid)
    return errors


def seam_requirements(plan):
    out = {}
    for scene in plan.get("scenes") or []:
        jobs = scene.get("jobs") or []
        for i, job in enumerate(jobs):
            if i and job.get("continuity_mode") in CONTINUOUS:
                out[job["job_id"]] = {
                    "source_job": jobs[i - 1]["job_id"],
                    "mode": job["continuity_mode"],
                    "shot_refs": job.get("shot_refs") or [],
                    "anchor": job.get("continuity_anchor") or {},
                    "source_review_required": False,
                    "user_source_confirmation_required": (
                        (job.get("continuity_anchor") or {}).get("require_user_source_confirmation") is True),
                    "visual_verification": "not_run",
                }
    return out


def load_requirements(root):
    path = Path(root) / "task/drama/drama-plan.json"
    if not path.is_file():
        raise ValueError("E_DRAMA_PLAN_MISSING: cannot establish continuity requirements")
    import json
    return requirements_from_plan(json.loads(path.read_text(encoding="utf-8-sig")))


def requirements_from_plan(plan):
    errors = [e for sc in (plan.get("scenes") or []) for e in state_errors(sc)]
    if errors:
        raise ValueError("; ".join(e["path"] + ": " + e["message"] for e in errors))
    return seam_requirements(plan)


def binding_errors(requirement, scene, references, frames, engine, *, compiled=False):
    """Validate resolved rows and selected input intent; never claim visual fidelity."""
    anchor = requirement["anchor"]
    method = anchor.get("method")
    source = requirement["source_job"]
    changed_camera = requirement["mode"] != "same_shot_continuation"
    if scene.get("extend_from") and method != "tela_extend":
        return ["Extend binding differs from the director's continuity anchor"]
    if method == "text_only":
        return ["text_only describes planned state but carries no previous output into the model; "
                "bind runtime_ref, target_keyframe, native_start, addguide or tela_extend"]
    if method == "tela_extend":
        valid = not changed_camera and engine == "tela" and scene.get("extend_from") == source
        return [] if valid else ["Extend requires preceding same-shot Tela Job"]
    if method == "addguide":
        valid = engine == "comfyui" and scene.get("addguide") is True and str(
            scene.get("video_ref") or "").replace(chr(92), "/") == f"segments/{source}.mp4"
        return [] if valid else ["AddGuide requires selected CF Job and actual preceding video; wiring checked separately"]
    if method in ("runtime_ref", "native_start"):
        rows = [e for e in references if e.get("type") == "generated_video_frame" and e.get("source_job") == source
                and e.get("required") is True and (e.get("authority") or [])
                and (not changed_camera or not e.get("inherit_camera")) and e.get("input_slot")]
        if method == "native_start":
            rows = [e for e in rows if e.get("pin_start") is True and e.get("inherit_camera") is True
                    and "body_pose" in (e.get("authority") or [])
                    and (e.get("capture") or {}).get("mode") == "end"]
            if engine != "tela":
                return ["runtime native_start currently supports Tela Ref2VA pins only"]
        else:
            rows = [e for e in rows if not e.get("pin_start")
                    and ((e.get("capture") or {}).get("mode") != "timeline_grid" or not e.get("inherit_camera"))]
        if not rows:
            return [f"{method} requires resolved required state-reference input from preceding Job {source}"]
        if compiled:
            rows = [e for e in rows if e.get("file") in (scene.get("ref_files") or [])]
            if not rows:
                return ["continuity frame missing from actual ref_files"]
            if method == "native_start":
                ordered = list(scene.get("ref_assets") or []) + list(scene.get("ref_files") or [])
                pins = str(scene.get("pins") or "").split(",")
                if len(pins) != len(ordered) or not any(pins[ordered.index(e["file"])] == "0" for e in rows):
                    return ["runtime native_start not bound to actual pins frame 0"]
        return []
    if method == "target_keyframe":
        rid = anchor.get("reference_id")
        rows = [e for e in references + frames if e.get("asset_id") == rid and e.get("status") != "pending"
                and e.get("shot_id") == requirement["shot_refs"][0]
                and e.get("time_position") == 0 and e.get("keyframe_control") in ("native_keyframe", "reference_images")]
        if not rows:
            return ["target_keyframe requires a resolved opening state image for the target Shot, not a generic identity image"]
        if compiled:
            def bound(e):
                file = e.get("file")
                if e.get("keyframe_control") == "native_keyframe":
                    if e.get("temporal_role") == "opening_keyframe":
                        return bool(file) and file == scene.get("first_frame")
                    ordered = list(scene.get("ref_assets") or []) + list(scene.get("ref_files") or [])
                    pins = str(scene.get("pins") or "").split(",")
                    return file in ordered and len(pins) == len(ordered) and pins[ordered.index(file)] == "0"
                return file in (scene.get("ref_files") or [])
            if not any(bound(e) for e in rows):
                return ["target keyframe not present in actual selected first_frame/ref_files/pins"]
        return []
    return ["no executable continuity disposition"]


def required_capabilities(requirement, references, frames):
    method = requirement["anchor"].get("method")
    if method == "runtime_ref":
        return ["video.condition.runtime_ref"]
    if method == "native_start":
        return ["video.condition.runtime_ref", "video.condition.timed_keyframe"]
    if method == "tela_extend":
        return ["video.continuity.long_shot"]
    if method == "addguide":
        return ["video.continuity.long_shot"]
    if method == "target_keyframe":
        rid = requirement["anchor"].get("reference_id")
        for entry in references + frames:
            if entry.get("asset_id") != rid:
                continue
            if entry.get("keyframe_control") == "native_keyframe":
                return ["video.condition.first_frame" if entry.get("temporal_role") == "opening_keyframe"
                        else "video.condition.timed_keyframe"]
            return ["video.condition.soft_reference"]
    return []


def seam_evidence(requirement, scene, references, frames, engine, *, compiled=False):
    return {"requirement": requirement,
            "required_capabilities": required_capabilities(requirement, references, frames),
            "problems": binding_errors(requirement, scene, references, frames, engine, compiled=compiled),
            "state": "compiled_binding" if compiled else "preview_binding",
            "visual_verification": "not_run"}


def visual_versions(row, visible=None):
    versions = {}
    for c in row.get("characters") or []:
        if not isinstance(c, dict) or not c.get("character_id"):
            continue
        if visible is None or c["character_id"] in visible:
            for aid in c.get("appearance_state_asset_ids") or []:
                if aid:
                    versions[aid] = c["character_id"]
    for prop in row.get("props") or []:
        if isinstance(prop, dict) and prop.get("visual_state_asset_id") and prop.get("asset_id"):
            versions[prop["visual_state_asset_id"]] = prop["asset_id"]
    return versions


def visual_binding_errors(plan, project, resolution):
    """Match declared visual-state assets against compiled Picture and opening slots."""
    errors = []
    scenes = plan.get("scenes", [])
    known = {aid for sc in scenes for row in _state_rows(sc) for aid in visual_versions(row)}
    if not known and not any(
            e.get("state_asset_ids") for seg in resolution.get("segments", {}).values()
            for e in seg.get("references", []) + seg.get("frame_conditions", [])):
        return errors
    from build_drama_job_context import _job_shots, _job_timeline, job_visibility
    compiled = {sc["id"].lower(): sc for sc in project.get("scenes", [])}
    for scene in scenes:
        for job in scene["jobs"]:
            target = compiled.get(job["job_id"].lower())
            if not target:
                continue  # partial render
            jid = target["id"]
            start, end = job["scene_time_range"]
            shots = _job_shots(scene, job["shot_refs"])
            timeline, _, _ = _job_timeline(scene, job, start, end)
            visibility = job_visibility(shots, timeline, start, end)
            expected = {}
            people = {c["character_id"] for row in _state_rows(scene)
                      for c in row.get("characters") or []
                      if isinstance(c, dict) and c.get("character_id")}
            for interval in job_world_state(scene, start, end):
                for view in visibility or [dict(start=0, end=end - start, frame_subjects=None)]:
                    if interval["start"] < view["end"] and interval["end"] > view["start"]:
                        expected.update(visual_versions(interval, view["frame_subjects"]))
            resolved = resolution.get("segments", {}).get(jid, {})
            ordered = list(target.get("ref_assets", [])) + list(target.get("ref_files", []))
            bound = set()
            for entry in resolved.get("references", []) + resolved.get("frame_conditions", []):
                aid = entry.get("asset_id")
                claims = set(entry.get("state_asset_ids") or [])
                if aid in known:
                    claims.add(aid)
                if not claims:
                    continue
                file = entry.get("file")
                slot = entry.get("input_slot")
                roles = set(entry.get("roles") or []) | {entry.get("role")}
                valid = (file and slot and entry.get("status") != "pending"
                         and "action_storyboard" not in roles and entry.get("type") != "generated_video_frame")
                if slot == "first_frame":
                    valid = valid and file == target.get("first_frame")
                else:
                    valid = valid and file in ordered
                    if valid:
                        index = ordered.index(file)
                        valid = entry.get("picture_label") == f"<Picture {index + 1}>"
                        if resolution.get("engine") == "tela":
                            valid = valid and slot == f"ref_image_{index}"
                if not valid:
                    errors.append(f"{jid}: E_STATE_SLOT {aid} missing or misordered input {file}")
                    continue
                active = expected
                pos = 0 if slot == "first_frame" else entry.get("time_position")
                if pos is not None:
                    state = state_at(scene, start + (end - start) * pos, outgoing=pos == 1)
                    active = visual_versions(state) if state else {}
                stale = claims - active.keys()
                if stale:
                    errors.append(f"{jid}: E_STATE_STALE {aid} conflicts with current state {sorted(stale)}")
                for version in claims & active.keys():
                    if (active[version] in people and entry.get("character_id")
                            and entry["character_id"] != active[version]):
                        errors.append(f"{jid}: E_STATE_OWNER {version} requires {active[version]}")
                bound.update(claims)
            for aid in sorted(expected.keys() - bound):
                errors.append(f"{jid}: E_STATE_UNBOUND {expected[aid]} needs {aid} in actual inputs")
    return errors
