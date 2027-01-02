"""Deterministic checks on schema-valid v2 plans, before clipping to Job time."""
from math import isfinite

import audio_decision
import generation_units as gu
from build_drama_job_context import TRACKS


def speech_window(line, event):
    """Scene clock, not Job length. Han character density is not measured speech."""
    text = line.get("text") or ""
    start, end = event.get("start"), event.get("end")
    if not all(isinstance(t, (int, float)) and isfinite(t) for t in (start, end)) or end <= start:
        return {}
    count = sum("\u3400" <= c <= "\u9fff" for c in text)
    result = {"seconds": round(end - start, 6)}
    if count:
        result.update(han_chars=count, han_per_second=round(count / (end - start), 2))
    return result


def dialogue_binding_errors(plan):
    """Shared G7 invariants for design, prompt compilation and direct builds."""
    from build_drama_job_context import job_visibility
    lines = {line["line_id"]: line for line in (plan.get("dialogue_lines") or [])}
    profiles = {v["voice_id"]: v for v in (plan.get("voice_profiles") or [])}
    errors, seen = [], set()
    for scene in plan.get("scenes", []):
        tracks = scene.get("scene_timeline") or {}
        shots = scene.get("shots") or []
        if not tracks.get("dialogue_events"):
            continue
        windows = []
        if shots and all("frame_subjects" in (s.get("composition") or {})
                         and "scene_start" in s and "scene_end" in s for s in shots):
            try:
                windows = job_visibility(sorted(shots, key=lambda s: s["scene_start"]),
                                         tracks, 0, max(s["scene_end"] for s in shots))
            except ValueError as exc:
                errors.append({"path": scene.get("scene_id"), "message": str(exc)})
        for ev in tracks.get("dialogue_events") or []:
            lid = ev.get("line_id")
            where = f"{scene.get('scene_id')}/{ev.get('event_id')}"
            try:
                line = audio_decision.dialogue_line(lines, ev)
            except ValueError as exc:
                errors.append({"path": where, "message": str(exc)})
                continue
            if lid in seen:
                errors.append({"path": where, "message": f"G7 duplicate line_id {lid}; give repeated utterances distinct line IDs"})
            seen.add(lid)
            cid = line.get("character_id")
            voice = profiles.get(line.get("voice_profile_id"))
            if voice and voice.get("character_id") and voice["character_id"] != cid:
                errors.append({"path": where, "message": f"G7 {lid}: {voice['voice_id']} belongs to "
                               f"{voice['character_id']}, not {cid}"})
            if not cid or line.get("vocal_mode") != "on_screen_dialogue" or not windows:
                continue
            start, end = ev.get("start"), ev.get("end")
            if not all(isinstance(t, (int, float)) and isfinite(t) for t in (start, end)) or end <= start:
                continue
            # Only contradict a declared visible performance if the entire interval
            # is known and excludes the speaker. Cutaways and unknown spans are legal.
            cursor = start
            for row in windows:
                if row["end"] <= cursor:
                    continue
                if row["start"] > cursor + 1e-6 or cid in row["frame_subjects"]:
                    break
                cursor = row["end"]
                if cursor >= end - 1e-6:
                    errors.append({"path": where, "message": f"G7 {lid}: on_screen_dialogue {cid} "
                                   f"在 {start}–{end}s 全程不在画内。核对 vocal_mode、分镜和构图事件 frame_subjects。"})
                    break
    return errors


def dialogue_relation_errors(plan):
    """Structural checks for the five-dimension dialogue relationship model.

    Speaker/Addressee/Listener/Gaze/Blocking are director decisions.  The
    checker only rejects unknown references and impossible knowledge/claim
    combinations; it never infers an addressee or gaze target.
    """
    errors = []
    lines = plan.get("dialogue_lines") or []
    known = {
        row.get("character_id")
        for row in lines
        if row.get("character_id")
    }
    known.update(
        row.get("character_id")
        for row in plan.get("voice_profiles") or []
        if row.get("character_id")
    )
    for scene in plan.get("scenes") or []:
        # Silent listeners can be introduced visually. Do not fabricate blocking
        # rows, require a voice, or let a dialogue relation declare its own target.
        tracks = scene.get("scene_timeline") or {}
        for event in tracks.get("actor_events") or []:
            if event.get("character_id"):
                known.add(event["character_id"])
        for row in [*(scene.get("shots") or []), *(scene.get("jobs") or [])]:
            known.update(row.get("reference_character_ids") or [])
            known.update((row.get("composition") or {}).get("frame_subjects") or [])
        for event in tracks.get("composition_events") or []:
            known.update(event.get("frame_subjects") or [])
        blocking = scene.get("blocking") or {}
        for row in blocking.get("initial_positions") or []:
            if row.get("character_id"):
                known.add(row["character_id"])
        for state in blocking.get("state_timeline") or []:
            for row in state.get("characters") or []:
                if row.get("character_id"):
                    known.add(row["character_id"])
    for line in lines:
        where = f"dialogue_lines/{line.get('line_id')}"
        mode = line.get("vocal_mode")
        addressee = line.get("addressee_character_id")
        listeners = line.get("listener_character_ids") or []
        gaze = line.get("gaze_target_character_id")
        if addressee and addressee not in known:
            errors.append({"path": where, "message": f"G7 unknown addressee_character_id {addressee}"})
        if gaze and gaze not in known:
            errors.append({"path": where, "message": f"G7 unknown gaze_target_character_id {gaze}"})
        if not isinstance(listeners, list):
            errors.append({"path": where, "message": "G7 listener_character_ids must be an array"})
            listeners = []
        for listener in listeners:
            if listener not in known:
                errors.append({"path": where, "message": f"G7 unknown listener_character_id {listener}"})
        if mode == "voiceover":
            if addressee:
                errors.append({"path": where, "message": "G7 voiceover is not spoken to an in-world addressee; addressee_character_id must be null"})
            if gaze:
                errors.append({"path": where, "message": "G7 voiceover must not create an in-frame gaze_target_character_id"})
            if listeners:
                errors.append({"path": where, "message": "G7 voiceover is not heard by in-world listeners; listener_character_ids must be empty"})
        if gaze and addressee and gaze != addressee:
            # Gaze target and addressee are independent director choices.
            # No prose reason gate here; execution checks only world facts.
            continue
    return errors


def scene_dialogue_ledger(plan, scene_id=None):
    """Return per-scene dialogue events with their explicit relationship fields.

    Blocking snapshots are inherited from the latest state_timeline entry at or
    before the event start; unchanged state is not repeated per Shot.
    """
    lines = {row.get("line_id"): row for row in plan.get("dialogue_lines") or []}
    result = {}
    for scene in plan.get("scenes") or []:
        sid = scene.get("scene_id")
        if scene_id and sid != scene_id:
            continue
        blocking = scene.get("blocking") or {}
        states = sorted(
            blocking.get("state_timeline") or [],
            key=lambda row: row.get("at", 0),
        )
        events = []
        for event in (scene.get("scene_timeline") or {}).get("dialogue_events") or []:
            line = lines.get(event.get("line_id"), {})
            start = event.get("start", 0)
            state = None
            for candidate in states:
                if candidate.get("at", 0) <= start:
                    state = candidate
                else:
                    break
            actors = {
                row.get("character_id"): row
                for row in ((state or {}).get("characters") or [])
                if row.get("character_id")
            }
            if not actors:
                actors = {
                    row.get("character_id"): row
                    for row in blocking.get("initial_positions") or []
                    if row.get("character_id")
                }
            events.append({
                "event_id": event.get("event_id"),
                "line_id": event.get("line_id"),
                "scene_time": [start, event.get("end")],
                "speaker": line.get("character_id") or event.get("character_id"),
                "addressee": line.get("addressee_character_id"),
                "listeners": list(line.get("listener_character_ids") or []),
                "gaze_target": line.get("gaze_target_character_id"),
                "vocal_mode": line.get("vocal_mode"),
                "blocking_state": state.get("state_id") if state else None,
                "blocking": actors,
            })
        result[sid] = events
    return result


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
        "after_action": end <= onset,
    }
    if not valid[mode]:
        return f"{mode} conflicts with {ref} timing"


def episode_jobs(plan):
    """Ordered episode boundaries in the same clock as the compiled Job list."""
    scenes = plan.get("scenes", [])
    if not any("episode_id" in sc for sc in scenes):
        return {}
    import re
    groups = {}
    previous = None
    for scene in scenes:
        eid = scene.get("episode_id")
        if not isinstance(eid, str) or not re.fullmatch(r"EP[0-9]{2,}", eid):
            raise ValueError("多集母稿每场必须声明 episode_id，例如 EP01")
        if not scene.get("jobs"):
            raise ValueError(f"{eid} 缺少生成任务")
        if previous and previous["episode_id"] != eid:
            if eid in groups:
                raise ValueError(f"{eid} 场次必须连续")
            # Cross-episode story facts are director manuscript content.
            # Episode grouping only needs real Job boundaries, not prose state copies.
        groups.setdefault(eid, []).extend(j["job_id"] for j in scene["jobs"])
        previous = scene
    return groups


def timeline_errors(plan):
    errors = []

    def fail(where, message):
        errors.append({"path": where, "message": message})

    def index(rows, key, where):
        result = {}
        for row in rows:
            value = row.get(key) if isinstance(row, dict) else None
            if not isinstance(value, str) or not value.strip() or value in result:
                fail(where, f"empty or duplicate {key}: {value}")
                continue
            result[value] = row
        return result

    lines = index(plan.get("dialogue_lines") or [], "line_id", "dialogue_lines")
    scenes = index(plan.get("scenes") or [], "scene_id", "scenes")
    index((j for s in scenes.values() for j in (s.get("jobs") or [])), "job_id", "jobs")
    errors.extend(dialogue_binding_errors(plan))
    line_routes = audio_decision.resolve(plan).get("line_routes") or {}
    for sid, scene in scenes.items():
        from drama_state import state_errors
        errors.extend(state_errors(scene))
        raw_tracks = scene.get("scene_timeline") or {}
        tracks = {name: list(raw_tracks.get(name) or []) for name in TRACKS}
        shots = index(scene.get("shots") or [], "shot_id", sid)
        beats = index(scene.get("beats") or [], "beat_id", sid)
        events = index((e for t in TRACKS for e in tracks[t]), "event_id", sid)
        actions = {e["event_id"]: e for t in ("actor_events", "performance_events", "reaction_events")
                   for e in tracks[t]}
        job_rows = scene.get("jobs") or []
        shot_rows = scene.get("shots") or []
        single_shot_range = None
        if len(shot_rows) == 1 and len(job_rows) == 1 and shot_rows[0].get("shot_id") in (job_rows[0].get("shot_refs") or []):
            rng = job_rows[0].get("scene_time_range")
            if isinstance(rng, list) and len(rng) == 2:
                single_shot_range = (rng[0], rng[1])
        cursor = 0
        covered = set()
        shot_cursor = 0
        shot_clock_complete = bool(shot_rows)
        for shot in shot_rows:
            where = f"{sid}/{shot.get('shot_id')}"
            start, end = shot.get("scene_start"), shot.get("scene_end")
            if start is None or end is None:
                if single_shot_range and len(shot_rows) == 1:
                    start, end = single_shot_range
                else:
                    # Shots may rely on the Job clock in minimal execution contracts;
                    # only validate Scene clock ordering when numeric bounds are given.
                    shot_clock_complete = False
                    continue
            if not isfinite(start) or not isfinite(end) or abs(start - shot_cursor) > 1e-6 or end <= start:
                fail(where, "G8 Shot needs ordered, gap-free Scene clock range")
            else:
                shot_cursor = end
        for job in job_rows:
            where = f"{sid}/{job.get('job_id')}"
            dur_raw = job.get("duration_seconds")
            if dur_raw is not None and isinstance(dur_raw, (int, float)) and (not isfinite(dur_raw) or dur_raw <= 0):
                fail(where, "duration_seconds must be positive")
            rng = job.get("scene_time_range")
            if isinstance(rng, (list, tuple)) and len(rng) == 2 and all(isinstance(v, (int, float)) for v in rng):
                start, end = rng
            else:
                refs = job.get("shot_refs") or []
                bounds = [(shots[r]["scene_start"], shots[r]["scene_end"]) for r in refs
                          if r in shots and shots[r].get("scene_start") is not None and shots[r].get("scene_end") is not None]
                if not bounds:
                    dur = job.get("duration_seconds")
                    if isinstance(dur, (int, float)) and isfinite(dur) and dur > 0:
                        cursor += dur
                    covered.update(r for r in refs if r in shots)
                    continue
                start, end = bounds[0][0], bounds[-1][1]
            duration = job.get("duration_seconds")
            if (not isfinite(start) or not isfinite(end) or abs(start - cursor) > 1e-6
                    or (isinstance(duration, (int, float)) and abs(end - start - duration) > 1e-6)):
                fail(where, "scene_time_range gap, overlap or duration mismatch")
            cursor = end
            for beat in job.get("beat_refs") or []:
                if beat not in beats:
                    fail(where, f"unknown beat {beat}")
            refs = list(job.get("shot_refs") or [])
            covered.update(refs)
            overlap = [sh["shot_id"] for sh in shot_rows if sh.get("scene_start") is not None and sh.get("scene_end") is not None and sh["scene_start"] < end - 1e-6 and sh["scene_end"] > start + 1e-6]
            # Shot is the artistic unit and Job is the production container: one Job may
            # span multiple authored cuts (e.g. multi_shot) without being split at cuts.
            if refs and overlap and refs != overlap and all(r in overlap for r in refs):
                fail(where, "G8 shot_refs differ from actual Scene-clock overlap/order")
            if not overlap and not single_shot_range and refs != sorted(refs):
                fail(where, "G8 shot_refs order mismatch")
        if shot_clock_complete and abs(shot_cursor - cursor) > 1e-6:
            fail(sid, "G8 Shot clock and Job clock end differ")
        if covered and covered != set(shots):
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
            if line:
                if line.get("overlap")=="none" and event["start"] < latest_end-1e-6:
                    fail(where, "G7 overlap=none contradicts overlapping dialogue; declare interruption or adjust clock")
                latest_end=max(latest_end,event["end"])
                line_route = line_routes.get(event["line_id"], {})
                if line_route.get("timing_policy") != "measured_audio" and any(
                    event["start"] < j["scene_time_range"][1]-1e-6 < event["end"]-1e-6
                    for j in scene["jobs"]):
                    fail(where, "G7 dialogue without measured external audio crosses Job boundary; move cut, split at natural pause or use external measured audio")
            conflict = sync_error(event, actions)
            if conflict:
                fail(where, f"G7 {conflict}")
        camera_cursor = 0.0
        for camera in sorted(tracks["camera_events"], key=lambda row: row["start"]):
            if abs(camera["start"] - camera_cursor) > 1e-6:
                fail(f"{sid}/{camera['event_id']}", "G8 camera clock has overlap or gap")
            camera_cursor = camera["end"]
        if tracks["camera_events"] and abs(camera_cursor - cursor) > 1e-6:
            fail(sid, "G8 camera clock does not cover the Scene")
        camera_ids = {e["event_id"] for e in tracks["camera_events"]}
        for camera in tracks["camera_events"]:
            if camera.get("mode") == "locked":
                continue
            where = f"{sid}/{camera['event_id']}"
            ref = camera.get("trigger_ref")
            trigger = events.get(ref) or (beats.get(ref) or {}).get("time_hint")
            if ref and ref not in beats and (not trigger or trigger in tracks["camera_events"]):
                fail(where, f"G8 unknown trigger {ref}")
            if camera.get("trigger_relation") == "anticipatory" and trigger and camera["start"] < trigger.get("start", 0):
                fail(where, f"G8 camera precedes {ref}")

        # Optional combat/VFX events share the Scene clock; only structural, time
        # arithmetic and reference existence are checked here (never aesthetics).
        combat = scene.get("combat_events") or []
        vfx = scene.get("vfx_events") or []
        combat_index = index(combat, "event_id", f"{sid}/combat_events")
        vfx_index = index(vfx, "event_id", f"{sid}/vfx_events")
        for eid in sorted((set(combat_index) | set(vfx_index)) & set(events)):
            fail(f"{sid}/{eid}", "event_id collides with scene_timeline event")
        effects = {**combat_index, **vfx_index}
        known_causes = set(events) | set(effects) | set(beats)
        # Causal links are distinct from forward-looking follow_up_ref.
        visited = set()
        for eid, event in effects.items():
            ref = event.get("trigger_ref")
            cause = effects.get(ref) or events.get(ref)
            if cause and cause["start"] > event["start"]:
                fail(f"{sid}/{eid}", f"trigger_ref {ref} starts after dependent event")
            chain, node = set(), eid
            while node in effects and node not in visited:
                chain.add(node)
                node = effects[node].get("trigger_ref")
                if node in chain:
                    if len(chain) > 1 and effects[node].get("trigger_ref") != node:
                        fail(f"{sid}/{node}", "cyclic combat/vfx trigger_ref")
                    break
            visited.update(chain)
        prop_ids = {p.get("asset_id") for p in (scene.get("blocking") or {}).get("prop_states", [])}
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
    errors.extend(dialogue_relation_errors(plan))
    errors.extend(gu.drama_generation_unit_errors(plan))
    return errors


def compile_generation_units(plan, jobs=None):
    """Map the Scene/Shot clock to Generation Units without rewriting Shots."""
    return gu.compile_drama_plan(plan, jobs=jobs)


def drama_review_targets(plan, *, decision=None):
    """Project explicit scene facts only. No media inference or acceptance decisions."""
    lines = {x["line_id"]: x for x in (plan.get("dialogue_lines") or []) if x.get("line_id")}
    voices, dialogue, cues, returns, shots = {}, [], [], [], []
    for scene in plan.get("scenes", []):
        sid = scene.get("scene_id")
        tracks = scene.get("scene_timeline") or {}
        jobs = [j for j in scene.get("jobs", []) if j.get("job_id")]
        groups = {}
        for shot in scene.get("shots", []):
            ident = shot.get("shot_id")
            comp = shot.get("composition") or {}
            mode = (shot.get("camera_design") or {}).get("mode")
            subjects = tuple(sorted(comp.get("frame_subjects") or []))
            size = comp.get("shot_size")
            shots.append(dict(scene_id=sid, shot_id=ident, scene_start=shot.get("scene_start"),
                              scene_end=shot.get("scene_end")))
            if subjects and size and mode and ident:
                groups.setdefault((subjects, size, mode), []).append(ident)
        for (subjects, size, mode), ids in groups.items():
            if len(ids) > 1:
                returns.append(dict(scene_id=sid, subjects=list(subjects), size=size, mode=mode,
                                    shot_ids=ids, jobs=[j["job_id"] for j in jobs
                                    if set(ids).intersection(j.get("shot_refs", []))]))
        for key, dest in (("dialogue_events", dialogue), ("sound_events", cues)):
            for event in tracks.get(key, []):
                start, end = event.get("start"), event.get("end")
                if start is None or end is None:
                    continue
                row = dict(scene_id=sid, event_id=event.get("event_id"), scene_time=[start, end], jobs={})
                for job in jobs:
                    if len(job.get("scene_time_range") or []) != 2:
                        continue
                    a, b = job["scene_time_range"]
                    if max(a, start) < min(b, end) or (start == end and a <= start < b):
                        row["jobs"][job["job_id"]] = [round(max(a, start)-a, 6), round(min(b, end)-a, 6)]
                dest.append(row)
                if key == "sound_events":
                    row.update(source=event.get("source"), sync=event.get("sync_requirement"))
                    continue
                line = lines.get(event.get("line_id"), {})
                actor = line.get("character_id") or event.get("character_id")
                row.update(speech_window=speech_window(line, event),
                           character_id=actor, line_id=event.get("line_id"), text=line.get("text"),
                           mode=line.get("vocal_mode"), voice_profile_id=line.get("voice_profile_id"))
                if actor:
                    voice = voices.setdefault(actor, dict(character_id=actor, jobs=[], line_ids=[], profiles=[]))
                    for field, values in (("jobs", row["jobs"]), ("line_ids", [row["line_id"]]),
                                          ("profiles", [row["voice_profile_id"]])):
                        voice[field].extend(v for v in values if v and v not in voice[field])
    if decision is None:
        decision = audio_decision.resolve(plan)
    return dict(audio_strategy=decision.get("strategy"),
                audio_plan=decision,
                dialogue_ledger=scene_dialogue_ledger(plan),
                speaker_counts={actor: sum(x.get("character_id") == actor for x in lines.values())
                                for actor in dict.fromkeys(x.get("character_id") for x in lines.values())
                                if actor},
                cross_job_voices=[v for v in voices.values() if len(v["jobs"]) > 1],
                dialogue=dialogue, sound_events=cues, shots=shots, shot_returns=returns)


def design_choices(targets, engine, transport):
    """Offer choices before shot and job boundaries are committed, without changing locks."""
    actors = targets["speaker_counts"]
    shared = [row["character_id"] for row in targets["cross_job_voices"]]
    drive = engine == "tela" and transport == "cli"
    return {
        "speakers": actors,
        "cross_job": shared, "audio_strategy": targets["audio_strategy"],
        "voice_options": [
            "同一表演连续生成：原生声音只统一声线描述，不锁定音色。",
            ("对白驱动 dialogue_drive：当前引擎/传输声明支持；需绑定逐句批准音轨并核对实测时长。"
             if drive else "对白驱动：当前引擎/传输未声明支持。")
        ] if actors else [],
        "return_groups": [row["shot_ids"] for row in targets["shot_returns"]],
        "cue_sources": [row["event_id"] for row in targets["sound_events"] if row["sync"] != "ambient_only"],
    }


def review_notes(targets, job_id=None):
    notes = []
    for row in targets.get("dialogue", []):
        if job_id and job_id not in row["jobs"]:
            continue
        clock = row.get("speech_window") or {}
        if clock.get("han_per_second", 0) > 5:
            notes.append(f"{row['line_id']} 计划 {clock['han_chars']} 汉字 / {clock['seconds']} 秒"
                         f"（{clock['han_per_second']} 字/秒）。结合情绪、停连和实测发声时长复核，"
                         "不能据字数自动改词或判失败。")
    actors = [v["character_id"] for v in targets["cross_job_voices"] if not job_id or job_id in v["jobs"]]
    if actors:
        state = ("audio_strategy=native_av" if targets["audio_strategy"] == "native_av"
                 else f"audio_strategy={targets['audio_strategy']}")
        notes.append("跨段角色 " + "、".join(actors) + "：" + state + "；存在跨段声音绑定，需核对实际音轨。")
    for group in targets["shot_returns"]:
        if not job_id or job_id in group["jobs"]:
            notes.append("同主体、景别与机位模式 " + " / ".join(group["shot_ids"])
                         + "：回切时核对前后视线、站位和动作落点；相同构图可保留，说明本次观众能读到的变化或重复意图。")
    return notes


def project_review_targets(root):
    import json
    path = root / "task/drama/drama-plan.json"
    if not path.is_file():
        return None
    try:
        return drama_review_targets(json.loads(path.read_text(encoding="utf-8-sig")))
    except (ValueError, TypeError, AttributeError, KeyError, OSError):
        # Incomplete drafts belong to the schema validator, never replace its diagnostics.
        return None
