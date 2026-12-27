"""Declared Scene world-state and continuity bindings; no pose inference from prose."""
from __future__ import annotations

import copy
import json
from math import isclose
from pathlib import Path

EPS = 1e-6
CONTINUOUS = {"same_shot_continuation", "same_scene_new_angle", "reaction_shot"}
JUMPS = {"time_jump", "location_change"}


def same_time(a, b):
    return isclose(a, b, rel_tol=0, abs_tol=EPS)


def state_at(scene, time, *, outgoing=False):
    rows = (scene.get("blocking") or {}).get("state_timeline") or []
    eligible = [s for s in rows if s["at"] <= time + EPS and
                not (outgoing and same_time(s["at"], time) and s.get("discontinuity_reason"))]
    return eligible[-1] if eligible else None


def job_world_state(scene, start, end):
    """Authored persistent state over the Job window; never infer pixels or performance."""
    rows = (scene.get("blocking") or {}).get("state_timeline") or []
    if not rows or end <= start:
        return []
    cuts = [start] + [r["at"] for r in rows if start < r["at"] < end] + [end]
    result = []
    for a, b in zip(cuts, cuts[1:]):
        row = state_at(scene, a)
        if row is not None:
            result.append({"start": a - start, "end": b - start,
                           "state_id": row["state_id"],
                           "characters": row["characters"], "props": row["props"]})
    return result


def projected_handoff(scene, job, side):
    result = dict(job.get(side) or {})
    state = state_at(scene, job["scene_time_range"][0 if side == "handoff_in" else 1],
                     outgoing=side == "handoff_out")
    if state:
        result.update(state_id=state["state_id"], characters=state["characters"], props=state["props"])
    return result


def _indexed(rows, key):
    return {row[key]: row for row in rows}


def expand_state_draft(plan):
    """Materialize explicitly sparse director input once, before schema validation."""
    tracks = {}
    for scene in plan.get("scenes", []):
        looks, items, carried = tracks.setdefault(scene.get("continuity_track", "main"), ({}, {}, {}))
        present = set()
        for row in (scene.get("blocking") or {}).get("state_timeline", []):
            props = row.setdefault("props", [])
            listed = {p["asset_id"] for p in props}
            for person in row["characters"]:
                cid = person["character_id"]
                prior = looks.get(cid, {})
                # Never copy pose, gaze, position, framing or an old camera.
                details = dict(prior.get("appearance_details", {}))
                if not isinstance(person.get("appearance_details", {}), dict):
                    raise ValueError(f"{cid}: expected appearance_details object")
                details.update(person.get("appearance_details", {}))
                if details:
                    person["appearance_details"] = {k: v for k, v in details.items() if v is not None}
                versions = "appearance_state_asset_ids"
                ids = person.get(versions)
                if isinstance(ids, dict):
                    if set(ids) - {"add", "remove"} or not all(isinstance(v, list) for v in ids.values()):
                        raise ValueError(f"{cid}: expected add/remove asset lists")
                    remove = set(ids.get("remove", []))
                    before = prior.get(versions, [])
                    if remove - set(before):
                        raise ValueError(f"{cid}: cannot remove inactive versions {sorted(remove - set(before))}")
                    person[versions] = [a for a in before if a not in remove] + ids.get("add", [])
                elif versions not in person and versions in prior:
                    person[versions] = list(prior[versions])
                looks[cid] = person
                present.update(carried.get(cid, ()))
            props.extend({"asset_id": aid} for aid in sorted(present - listed))
            present.update(listed)
            for i, patch in enumerate(props):
                aid = patch["asset_id"]
                prior = items.get(aid, {})
                old = prior.get("holder")
                item = {**prior, **patch}
                if old != item.get("holder"):
                    # A new holder does not inherit the previous person's hand or contact point.
                    for k in ("hand", "location"):
                        if k not in patch:
                            item.pop(k, None)
                elif prior.get("hand") != item.get("hand") and "location" not in patch:
                    item.pop("location", None)
                if old:
                    carried[old].discard(aid)
                if item.get("holder"):
                    carried.setdefault(item["holder"], set()).add(aid)
                props[i] = items[aid] = {k: v for k, v in item.items()
                                         if v is not None or k not in ("holder", "owner", "hand", "location",
                                                                       "visual_state_asset_id")}


def continuity_errors(plan):
    """Track each entity independently, including off-screen gaps and cutaways."""
    errors = []
    tracks = {}
    scenes = plan.get("scenes", [])
    for scene in scenes:
        sid = scene.get("scene_id")
        if not sid:  # episode grouping can also consume a job-only index
            continue
        history, carried = tracks.setdefault(scene.get("continuity_track", "main"), ({}, {}))
        previous = None
        blocking = scene.get("blocking") or {}
        rows = blocking.get("state_timeline") or []
        if not rows and len(scenes) > 1:
            errors.append({"path": sid, "message": "E_SCENE_STATE_MISSING: multi-scene plan needs opening state"})
        cast = {c["character_id"] for c in blocking.get("initial_positions", [])}
        cast.update(cid for shot in scene.get("shots", [])
                    for cid in shot.get("composition", {}).get("frame_subjects", []))
        timeline = scene.get("scene_timeline") or {}
        effects = {e["event_id"]: e.get("state_after") for e in timeline.get("actor_events", [])}
        cast.update(cid for e in timeline.get("composition_events", []) for cid in e.get("frame_subjects", []))
        for row in rows:
            where = f"{sid}/{row['state_id']}"
            effect = any(effects.get(ref) == row["state_id"] for ref in row.get("event_refs", []))
            reasons = row.get("change_reasons", {})
            unused = set(reasons)

            def fail(message):
                errors.append({"path": where, "message": message})

            chars = _indexed(row["characters"], "character_id")
            props = _indexed(row["props"], "asset_id")
            for cid in cast - chars.keys():
                if ("characters", cid) in history:
                    fail(f"E_CONTINUITY_CAST: missing returning character {cid}")
            for cid in chars:
                for aid in carried.get(cid, set()) - props.keys():
                    origin = history["props", aid][1]
                    fail(f"E_CONTINUITY_PROP: {aid} held by {cid} at {origin} missing")
            for kind, members in (("characters", chars), ("props", props)):
                for entity, obj in members.items():
                    if kind == "characters":
                        facts = dict(obj.get("appearance_details", {}))
                        facts.update({aid: True for aid in obj.get("appearance_state_asset_ids", [])})
                    else:
                        facts = {k: v for k, v in obj.items() if k != "asset_id"}
                        if facts.get("hand") and not facts.get("holder"):
                            fail(f"E_CONTINUITY_PROP: {entity} has hand without holder")
                    key = kind, entity
                    if key in history:
                        prior, origin = history[key]
                        for field in sorted(prior.keys() | facts.keys()):
                            if prior.get(field) == facts.get(field):
                                continue
                            token = f"{entity}.{field}"
                            unused.discard(token)
                            # An event applies only inside this scene, never across a cut or a gap.
                            if origin == previous and not row.get("discontinuity_reason") and effect:
                                continue
                            if not reasons.get(token, "").strip():
                                fail(f"E_CONTINUITY_CHANGE: {token} {prior.get(field)!r} ({origin}) -> "
                                     f"{facts.get(field)!r}; restore state or supply change_reasons")
                    if kind == "props":
                        old_holder = history.get(key, ({}, None))[0].get("holder")
                        if old_holder:
                            carried[old_holder].discard(entity)
                        if facts.get("holder"):
                            carried.setdefault(facts["holder"], set()).add(entity)
                    history[key] = facts, where
            for token in sorted(unused):
                fail(f"E_CONTINUITY_REASON: {token} does not match a change")
            previous = where
    return errors


def state_errors(scene):
    errors = []
    sid = scene["scene_id"]
    jobs, shots = scene["jobs"], scene["shots"]

    def fail(where, msg):
        errors.append({"path": where, "message": msg})

    rows = (scene.get("blocking") or {}).get("state_timeline") or []
    if not rows:
        if len(jobs) > 1 or len(shots) > 1:
            fail(sid, "E_SCENE_STATE_MISSING: populate blocking.state_timeline from actual blocking")
    else:
        events = {ev["event_id"]: ev for track in ("actor_events", "performance_events", "reaction_events") for ev in scene["scene_timeline"][track]}
        duration = jobs[-1]["scene_time_range"][1] if jobs else 0
        jumps = [j["scene_time_range"][0] for j in jobs if j["continuity_mode"] in JUMPS]
        ids = set()
        previous = None
        for row in rows:
            at = row["at"]
            where = f"{sid}/{row['state_id']}"
            if row["state_id"] in ids or at > duration + EPS or (previous is None and not same_time(at, 0)) or (previous and at <= previous["at"] + EPS):
                fail(where, "E_SCENE_STATE_TIME: duplicate id or non-increasing/out-of-scene state time")
            ids.add(row["state_id"])
            for character in row["characters"]:
                if character.get("eye_state") == "closed" and str(character.get("gaze") or "").strip():
                    fail(where, f"E_SCENE_EYE_GAZE: {character['character_id']} has closed eyes and a visual gaze target")
            for field, key in (("characters", "character_id"), ("props", "asset_id")):
                if len(_indexed(row[field], key)) != len(row[field]):
                    fail(where, f"E_SCENE_STATE_DUPLICATE: {field}")
            if row.get("discontinuity_reason") and not any(same_time(at, t) for t in jumps):
                fail(where, "E_SCENE_STATE_JUMP: discontinuity requires declared time/location jump")
            if previous and not row.get("discontinuity_reason"):
                changed = any(_indexed(row[k], key) != _indexed(previous[k], key)
                              for k, key in (("characters", "character_id"), ("props", "asset_id")))
                if changed and not row["event_refs"]:
                    fail(where, "E_SCENE_STATE_CAUSE: changed state has no event reference")
            for ref in row["event_refs"]:
                ev = events.get(ref)
                if not ev or ev["start"] > at + EPS or (previous and ev["end"] < previous["at"] - EPS):
                    fail(where, f"E_SCENE_STATE_EVENT: unknown or out-of-interval event {ref}")
            previous = row
        for event in scene["scene_timeline"]["actor_events"]:
            where = f"{sid}/{event['event_id']}"
            if "state_after" not in event:
                fail(where, "E_SCENE_STATE_EFFECT: declare state_after (state ID or null if no persistent change)")
                continue
            ref = event["state_after"]
            if ref is not None:
                points = [row for row in rows if row["state_id"] == ref and same_time(row["at"], event["end"])
                          and event["event_id"] in row["event_refs"]]
                if not points:
                    fail(where, "E_SCENE_STATE_EFFECT: state_after must reference the authored end snapshot and its event")
            if event.get("state_before"):
                before = state_at(scene, event["start"])
                if not before or before["state_id"] != event["state_before"]:
                    fail(where, "E_SCENE_STATE_EFFECT: state_before is not current at event start")
        boundaries = {t for j in jobs for t in j["scene_time_range"]}
        boundaries |= {sh[k] for sh in shots for k in ("scene_start", "scene_end") if k in sh}
        for at in sorted(boundaries):
            active = [e for e in scene["scene_timeline"]["actor_events"] if e["start"] + EPS < at < e["end"] - EPS]
            if active and not any(same_time(row["at"], at) for row in rows):
                fail(sid, f"E_SCENE_STATE_MID_ACTION: at {at:g}s describe ongoing physical state explicitly")
        cast = {c["character_id"] for c in (scene.get("blocking") or {}).get("initial_positions", [])}
        for row in rows:
            missing = cast - {c["character_id"] for c in row["characters"]}
            if missing:
                fail(f"{sid}/{row['state_id']}", f"E_SCENE_STATE_CAST: missing declared Scene actors {sorted(missing)}; keep off-screen state")
        # Handoff state fields are derived by project_handoffs(); the plan schema
        # rejects hand-authored state_id/characters/props, so no duplicate check is needed.
    for i, job in enumerate(jobs):
        where = f"{sid}/{job['job_id']}"
        mode = job["continuity_mode"]
        if (job.get("continuity_anchor") or {}).get("require_user_source_confirmation") is True and (
                i == 0 or mode not in CONTINUOUS):
            fail(where, "E_USER_SOURCE_CONFIRMATION: requires a preceding continuous Scene Job")
        if i == 0:
            if mode not in {"scene_opening", "time_jump", "location_change"}:
                fail(where, "E_CONTINUITY_SOURCE: first Job has no preceding Job in this Scene")
            continue
        if mode == "scene_opening":
            fail(where, "E_CONTINUITY_SOURCE: scene_opening cannot reset a continuing Scene")
        if mode not in CONTINUOUS:
            if mode in JUMPS and rows and not any(same_time(row["at"], job["scene_time_range"][0]) and row.get("discontinuity_reason") for row in rows):
                fail(where, "E_SCENE_STATE_JUMP: declare the new state and reason at the jump")
            continue
        prev = jobs[i-1]
        anchor = job.get("continuity_anchor") or {}
        method = anchor.get("method")
        if not method:
            fail(where, "E_CONTINUITY_ANCHOR_MISSING: select actual state anchor or explicit accepted trade-off")
        if method in ("native_start", "addguide", "tela_extend") and mode != "same_shot_continuation":
            fail(where, "E_CONTINUITY_CAMERA: old full-frame pin/guide cannot assert a new camera angle")
        if method == "target_keyframe" and not anchor.get("reference_id"):
            fail(where, "E_CONTINUITY_ANCHOR_ID: target keyframe requires resolved asset ID")
        if method == "text_only":
            fail(where, "E_CONTINUITY_ANCHOR_TEXT_ONLY: text_only is not a visual carrier for a continuing seam; "
                        "use runtime_ref (soft state frame), target_keyframe, native_start, addguide or tela_extend")
        if mode == "same_shot_continuation" and prev["shot_refs"][-1] != job["shot_refs"][0]:
            fail(where, "E_CONTINUITY_SHOT: same-shot continuation does not share its boundary Shot")
        if mode in ("same_scene_new_angle", "reaction_shot") and prev["shot_refs"][-1] == job["shot_refs"][0]:
            fail(where, "E_CONTINUITY_SHOT: new-angle/reaction cut must reference the actual new Shot")
    # action_previsualization moment references and dependency DAG (facts only)
    state_ids = {row["state_id"] for row in rows}
    camera_ids = {c["event_id"] for c in scene["scene_timeline"]["camera_events"]}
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
                    if float(by_id[did].get("scene_time")) > float(m.get("scene_time")) + 1e-6:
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


def project_handoffs(plan):
    """Read-only projection into existing consumers; original plan/hash unchanged."""
    result = copy.deepcopy(plan)
    for scene in result.get("scenes", []):
        if (scene.get("blocking") or {}).get("state_timeline"):
            for job in scene["jobs"]:
                for side in ("handoff_in", "handoff_out"):
                    job[side] = projected_handoff(scene, job, side)
    return result


def seam_requirements(plan):
    out = {}
    for scene in plan.get("scenes", []):
        for i, job in enumerate(scene["jobs"]):
            if i and job["continuity_mode"] in CONTINUOUS:
                out[job["job_id"]] = {"source_job": scene["jobs"][i-1]["job_id"],
                                     "mode": job["continuity_mode"],
                                     "shot_refs": job["shot_refs"],
                                     "anchor": job.get("continuity_anchor") or {},
                                     "source_review_required": False,
                                     "user_source_confirmation_required": (job.get("continuity_anchor") or {}).get("require_user_source_confirmation") is True,
                                     "visual_verification": "not_run"}
    return out


def load_requirements(root):
    path = Path(root) / "task/drama/drama-plan.json"
    if not path.is_file():
        raise ValueError("E_DRAMA_PLAN_MISSING: cannot establish continuity requirements")
    return requirements_from_plan(json.loads(path.read_text(encoding="utf-8-sig")))


def requirements_from_plan(plan):
    errors = [e for sc in plan["scenes"] for e in state_errors(sc)]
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
        valid = engine == "comfyui" and scene.get("addguide") is True and str(scene.get("video_ref") or "").replace(chr(92), "/") == f"segments/{source}.mp4"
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
        return ["video.continuity.tela_extend"]
    if method == "addguide":
        return ["video.continuity.addguide_chain"]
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
    for c in row["characters"]:
        if visible is None or c["character_id"] in visible:
            versions.update(dict.fromkeys(c.get("appearance_state_asset_ids", []), c["character_id"]))
    for prop in row["props"]:
        if prop.get("visual_state_asset_id"):
            versions[prop["visual_state_asset_id"]] = prop["asset_id"]
    return versions


def visual_binding_errors(plan, project, resolution):
    """Match declared versions against compiled Picture and native opening slots."""
    errors = [e["path"] + ": " + e["message"] for e in continuity_errors(plan)]
    scenes = plan.get("scenes", [])
    known = {aid for sc in scenes for row in (sc.get("blocking") or {}).get("state_timeline", [])
             for aid in visual_versions(row)}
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
            people = {c["character_id"] for row in (scene.get("blocking") or {}).get("state_timeline", [])
                      for c in row["characters"]}
            for interval in job_world_state(scene, start, end):
                for view in visibility or [dict(start=0, end=end-start, frame_subjects=None)]:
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
                    state = state_at(scene, start + (end-start)*pos, outgoing=pos == 1)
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
