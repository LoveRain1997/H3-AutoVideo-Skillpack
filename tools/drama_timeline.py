"""Deterministic checks on schema-valid v2 plans, before clipping to Job time."""
from math import isfinite

from build_drama_job_context import TRACKS


def sync_error(line, actions):
    mode = line.get("sync_mode")
    ref = line.get("action_ref")
    if not mode or mode == "speech_only":
        return "unexpected action_ref" if ref else None
    action = actions.get(ref)
    if not action:
        return f"unknown action_ref {ref}"
    start, end = action["start"], action["end"]
    onset = line["start"]
    valid = {
        "overlap": max(start, onset) < min(end, line["end"]),
        "line_leads": onset < start,
        "action_leads": start < onset < end,
        "after_action": end <= onset and bool(line.get("sync_reason", "").strip()),
    }
    if not valid[mode]:
        return f"{mode} conflicts with {ref} timing or missing sync_reason"


def timeline_errors(plan):
    errors = []

    def fail(where, message):
        errors.append({"path": where, "message": message})

    def index(rows, key, where):
        result = {}
        for row in rows:
            value = row[key]
            if not value.strip() or value in result:
                fail(where, f"empty or duplicate {key}: {value}")
            result[value] = row
        return result

    lines = index(plan["dialogue_lines"], "line_id", "dialogue_lines")
    scenes = index(plan["scenes"], "scene_id", "scenes")
    index((j for s in scenes.values() for j in s["jobs"]), "job_id", "jobs")
    seen_lines = set()
    for sid, scene in scenes.items():
        from drama_state import state_errors
        errors.extend(state_errors(scene))
        tracks = scene["scene_timeline"]
        shots = index(scene["shots"], "shot_id", sid)
        beats = index(scene["beats"], "beat_id", sid)
        events = index((e for t in TRACKS for e in tracks[t]), "event_id", sid)
        actions = {e["event_id"]: e for t in ("actor_events", "performance_events", "reaction_events")
                   for e in tracks[t]}
        cursor = 0
        covered = set()
        shot_cursor = 0
        for shot in scene["shots"]:
            where = f"{sid}/{shot['shot_id']}"
            start, end = shot.get("scene_start"), shot.get("scene_end")
            if start is None or end is None or not isfinite(start) or not isfinite(end) or abs(start - shot_cursor) > 1e-6 or end <= start:
                fail(where, "G8 Shot needs ordered, gap-free Scene clock range")
            else:
                shot_cursor = end
            cam = shot["camera_design"]
            if cam["mode"] == "locked" and (not cam.get("start_position") or not str(cam.get("locked_rationale") or "").strip()):
                fail(where, "G8 locked Shot needs physical start_position and locked_rationale")
        for job in scene["jobs"]:
            start, end = job["scene_time_range"]
            where = f"{sid}/{job['job_id']}"
            if (not isfinite(start) or not isfinite(end) or abs(start - cursor) > 1e-6
                    or abs(end - start - job["duration_seconds"]) > 1e-6):
                fail(where, "scene_time_range gap, overlap or duration mismatch")
            cursor = end
            for beat in job.get("beat_refs", []):
                if beat not in beats:
                    fail(where, f"unknown beat {beat}")
            covered.update(job["shot_refs"])
            overlap = [sh["shot_id"] for sh in scene["shots"] if sh.get("scene_start") is not None and sh.get("scene_end") is not None and sh["scene_start"] < end - 1e-6 and sh["scene_end"] > start + 1e-6]
            if overlap != job["shot_refs"]:
                fail(where, "G8 shot_refs differ from actual Scene-clock overlap/order")
            for track in ("camera_events", "composition_events"):
                if not any(e["start"] < end and e["end"] > start for e in tracks[track]):
                    fail(where, f"G8 missing {track} in Job")
        if abs(shot_cursor - cursor) > 1e-6:
            fail(sid, "G8 Shot clock and Job clock end differ")
        if covered != set(shots):
            fail(sid, f"shot coverage mismatch {sorted(covered ^ set(shots))}")
        for eid, event in events.items():
            if not 0 <= event["start"] < event["end"] <= cursor:
                fail(f"{sid}/{eid}", "event outside Scene or empty interval")
        authored = sorted((e for e in tracks["composition_events"] if "frame_subjects" in e),
                          key=lambda e: e["start"])
        for previous, current in zip(authored, authored[1:]):
            if current["start"] < previous["end"]:
                fail(f"{sid}/{current['event_id']}", "overlapping explicit visibility intervals")
        for event in tracks["reaction_events"] + tracks["performance_events"]:
            ref = event.get("trigger_ref") or event.get("stimulus_ref")
            if ref and ref not in events and ref not in beats:
                fail(f"{sid}/{event['event_id']}", f"unknown trigger {ref}")
        latest_end = -1
        for event in sorted(tracks["dialogue_events"], key=lambda e:e["start"]):
            where = f"{sid}/{event['event_id']}"
            line = lines.get(event["line_id"])
            if not line or any(event.get(k, line.get(k)) != line.get(k)
                               for k in ("character_id", "text")):
                fail(where, f"G7 dialogue mismatch {event['line_id']}")
            if line:
                if event["line_id"] in seen_lines:
                    fail(where, "G7 duplicate line_id; give repeated utterances distinct line IDs")
                seen_lines.add(event["line_id"])
                if line.get("overlap")=="none" and event["start"] < latest_end-1e-6:
                    fail(where, "G7 overlap=none contradicts overlapping dialogue; declare interruption or adjust clock")
                latest_end=max(latest_end,event["end"])
                if plan.get("audio_strategy","native_av")=="native_av" and any(
                    event["start"] < j["scene_time_range"][1]-1e-6 < event["end"]-1e-6
                    for j in scene["jobs"]):
                    fail(where, "G7 native dialogue crosses Job boundary; move cut, split at natural pause or use dialogue_drive")
            conflict = sync_error(event, actions)
            if conflict:
                fail(where, f"G7 {conflict}")
        camera_cursor = 0.0
        for camera in sorted(tracks["camera_events"], key=lambda row: row["start"]):
            if abs(camera["start"] - camera_cursor) > 1e-6:
                fail(f"{sid}/{camera['event_id']}", "G8 camera clock has overlap or gap")
            camera_cursor = camera["end"]
        if abs(camera_cursor - cursor) > 1e-6:
            fail(sid, "G8 camera clock does not cover the Scene")
        for camera in tracks["camera_events"]:
            if camera["mode"] == "locked":
                if not camera.get("start_position") or not str(camera.get("final_composition") or "").strip() or not str(camera.get("locked_rationale") or "").strip():
                    fail(f"{sid}/{camera['event_id']}", "G8 locked camera requires observation position, composition and rationale")
                continue
            where = f"{sid}/{camera['event_id']}"
            for key in ("start_position", "path", "end_position", "final_composition"):
                if not camera.get(key) or not str(camera[key]).strip():
                    fail(where, f"G8 missing {key}")
            ref = camera.get("trigger_ref")
            trigger = events.get(ref) or (beats.get(ref) or {}).get("time_hint")
            if ref not in beats and (not trigger or trigger in tracks["camera_events"]):
                fail(where, f"G8 unknown trigger {ref}")
            if camera.get("trigger_relation") == "anticipatory":
                if not camera.get("anticipation_reason", "").strip():
                    fail(where, "G8 missing anticipation_reason")
            elif trigger and camera["start"] < trigger.get("start", 0):
                fail(where, f"G8 camera precedes {ref}")

        # Optional combat/VFX events share the Scene clock; only structural, time
        # arithmetic and reference existence are checked here (never aesthetics).
        combat = scene.get("combat_events") or []
        vfx = scene.get("vfx_events") or []
        combat_index = index(combat, "event_id", f"{sid}/combat_events")
        vfx_index = index(vfx, "event_id", f"{sid}/vfx_events")
        for eid in sorted((set(combat_index) | set(vfx_index)) & set(events)):
            fail(f"{sid}/{eid}", "event_id collides with scene_timeline event")
        known_causes = set(events) | set(combat_index) | set(vfx_index) | set(beats)
        prop_ids = {p.get("asset_id") for p in (scene.get("blocking") or {}).get("prop_states", [])}
        camera_ids = {c["event_id"] for c in tracks["camera_events"]}
        sound_ids = {s["event_id"] for s in tracks["sound_events"]}
        for eid, event in combat_index.items():
            where = f"{sid}/{eid}"
            if not 0 <= event["start"] < event["end"] <= cursor:
                fail(where, "combat event outside Scene or empty interval")
            if event["actor"] in (event.get("targets") or []):
                fail(where, "combat actor cannot target itself")
            phase_cursor = event["start"]
            for i, phase in enumerate(event.get("phases") or []):
                pwhere = f"{where}/phases[{i}]"
                if not (event["start"] - 1e-6 <= phase["start"] < phase["end"] <= event["end"] + 1e-6):
                    fail(pwhere, "phase outside combat event or empty interval")
                if phase["start"] < phase_cursor - 1e-6:
                    fail(pwhere, "combat phases overlap or are out of order")
                phase_cursor = max(phase_cursor, phase["end"])
            trigger = event.get("trigger_ref")
            if trigger and (trigger == eid or trigger not in known_causes):
                fail(where, f"unknown combat trigger_ref {trigger}")
            follow = event.get("follow_up_ref")
            if follow and (follow == eid or follow not in combat_index):
                fail(where, f"unknown combat follow_up_ref {follow}")
            for wid in event.get("weapon_refs") or []:
                if wid not in prop_ids:
                    fail(where, f"weapon_ref {wid} not declared in blocking.prop_states")
            camera_ref = event.get("camera_ref")
            if camera_ref and camera_ref not in camera_ids:
                fail(where, f"unknown combat camera_ref {camera_ref}")
            for sref in event.get("sound_refs") or []:
                if sref not in sound_ids:
                    fail(where, f"unknown combat sound_ref {sref}")
        for eid, event in vfx_index.items():
            where = f"{sid}/{eid}"
            if not 0 <= event["start"] < event["end"] <= cursor:
                fail(where, "vfx event outside Scene or empty interval")
            trigger = event["trigger_ref"]
            if trigger == eid or trigger not in known_causes:
                fail(where, f"unknown vfx trigger_ref {trigger}")
            for sref in event.get("sound_refs") or []:
                if sref not in sound_ids:
                    fail(where, f"unknown vfx sound_ref {sref}")
    return errors
