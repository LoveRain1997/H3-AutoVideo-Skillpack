# -*- coding: utf-8 -*-
"""Deterministic entry-state coverage, materialization and real binding checks.
No image recognition, artistic scoring, prompt keyword gates or generation.

A declared continuation is a claim about the model input, never about the picture:
it must be matched by a real input from the preceding unit, declared at design
time and present in the compiled request at build/run time. These checks cannot
conclude that a result is continuous.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

METHODS = {"reuse_reference", "inherit_state", "inline_recomposition", "derived_keyframe"}
RUNTIME_TYPES = ("generated_video_frame",)     # frames the Runner captures from a produced unit
# Editing transitions (including hard_cut) never decide whether world or performance state
# continues. A seam is a state break only when the director explicitly says so with
# continuity_reference=["none"] or an explicit narrative/spatial jump.
TEMPORAL_ROLES = ("opening_keyframe", "start", "intermediate", "action_peak", "end")
KEYFRAME_CONTROLS = ("native_keyframe", "reference_images", "opening_keyframe")
FITS = {"compatible", "mismatch", "unknown", "not_applicable"}
PLANS = {"dance": "task/storyboard.json", "drama": "task/drama/drama-plan.json"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def plan_jobs(root, route):
    path = root / PLANS[route]
    doc = read(path)
    if route == "dance":
        try:
            import dance_jobs
        except ImportError as exc:
            raise ValueError("dance_jobs module unavailable") from exc
        rows = []
        for idx, seg in enumerate(doc.get("segments") or [], 1):
            if not isinstance(seg, dict):
                continue
            try:
                jobs = dance_jobs.jobs_for_segment(seg, idx)
            except dance_jobs.DanceJobsError as exc:
                raise ValueError(str(exc)) from exc
            for job in jobs:
                if job.get("legacy_single_job"):
                    rows.append((str(seg["id"]), seg))
                    continue
                row = {k: v for k, v in seg.items() if k not in (
                    "jobs", "shots", "entry_preparation", "action_previsualization",
                    "visual_dependencies", "continuity_mode")}
                row.update({
                    "id": job["id"], "seconds": job["seconds"], "shots": job["shots"],
                    "entry_preparation": job.get("entry_preparation"),
                    "action_previsualization": job.get("action_previsualization"),
                    "visual_dependencies": job.get("visual_dependencies"),
                })
                if job.get("continuity_mode") is not None:
                    row["continuity_mode"] = job["continuity_mode"]
                rows.append((job["id"], row))
        return path, doc, rows
    return path, doc, [(str(job["job_id"]), job)
                       for scene in doc["scenes"] for job in scene["jobs"]]


def required(root):
    path = root / "project.manifest.json"
    return path.is_file() and read(path).get("entry_preparation_required") is True


def local(root, value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("missing project-relative path")
    path = Path(value)
    if path.is_absolute() or not (root / path).resolve().is_relative_to(root.resolve()):
        raise ValueError(f"entry asset must be inside project: {value}")
    return (root / path).resolve()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fingerprint(root, entry):
    d = entry["derived"]
    original = local(root, d["original_file"])
    prompt = local(root, d["prompt_file"])
    image = local(root, d["image_file"])
    if original == image:
        raise ValueError("derived image cannot overwrite original")
    for p in (original, prompt, image):
        if not p.is_file() or not p.stat().st_size:
            raise ValueError(f"missing or empty entry asset: {p}")
    for p in (original, image):
        with p.open("rb") as f:
            head = f.read(12)
        if not (head.startswith(b"\x89PNG\r\n\x1a\n") or head.startswith(b"\xff\xd8\xff")
                or (head.startswith(b"RIFF") and head[8:12] == b"WEBP")):
            raise ValueError(f"entry asset is not PNG/JPEG/WebP: {p}")
    if not prompt.read_text(encoding="utf-8-sig").strip():
        raise ValueError("empty image prompt")
    result = {"original_sha256": sha(original), "prompt_sha256": sha(prompt),
              "image_sha256": sha(image),
              "target_state_sha256": hashlib.sha256(entry["target_state"].encode("utf-8")).hexdigest()}
    if "boundary_tradeoff" in entry:
        data = json.dumps(entry["boundary_tradeoff"], sort_keys=True, ensure_ascii=False)
        result["boundary_sha256"] = hashlib.sha256(data.encode("utf-8")).hexdigest()
    return result


def boundary_errors(jid, job, entry, previous_id, mandatory):
    """Check explicit seam declarations, not movement aesthetics."""
    if previous_id is None:
        return []  # Opening of this plan; external episode continuity is owned elsewhere.
    tradeoff = entry.get("boundary_tradeoff")
    shots = job.get("shots") or []
    same_shot = (job.get("continuity_mode") == "same_shot_continuation"
                 or bool(shots and shots[0].get("continued_from")))
    later_noninherit = entry["method"] != "inherit_state"
    if tradeoff is None:
        if later_noninherit and (mandatory or same_shot):
            return [f"{jid}: compare inheritance with chosen entry method; record boundary_tradeoff for preceding {previous_id}"]
        return []
    if (not isinstance(tradeoff, dict)
            or tradeoff.get("previous_job") != previous_id
            or not isinstance(tradeoff.get("intent"), str) or not tradeoff["intent"].strip()
            or not all(isinstance(tradeoff.get(k), str) and tradeoff[k].strip()
                       for k in ("preserve", "change"))):
        return [f"{jid}: boundary_tradeoff must name immediate predecessor {previous_id}, intent, preserve and change"]
    if same_shot and tradeoff["intent"] in ("match_cut", "intentional_discontinuity"):
        return [f"{jid}: same-shot continuation contradicts the declared cut/discontinuity; revise the authoritative boundary or intent"]
    if (job.get("continuity_mode") in ("same_scene_new_angle", "reaction_shot")
            and tradeoff["intent"] == "intentional_discontinuity"):
        return [f"{jid}: same-scene angle/reaction must inherit world and performance state; revise boundary intent or authoritative scene continuity"]
    return []


def _is_temporal_keyframe(entry):
    """A real character/state keyframe, never an action storyboard montage."""
    if not isinstance(entry, dict):
        return False
    roles = entry.get("roles") or entry.get("role") or []
    roles = [roles] if isinstance(roles, str) else list(roles)
    if "action_storyboard" in roles:
        return False
    return str(entry.get("temporal_role") or "") in TEMPORAL_ROLES


def _scope_matches(entry, target_id, index):
    if target_id is None:
        return True
    raw = entry.get("effective_scope") or entry.get("scope") or entry.get("scopes")
    if raw in (None, "", []):
        return True      # legacy reference entries without scope stay compatible
    bits = list(raw) if isinstance(raw, (list, tuple)) else re.split(r"[,，/\s]+", str(raw))
    target = str(target_id).lower()
    for bit in bits:
        value = str(bit or "").strip().lower()
        if value in ("all", "global", "全片"):
            return True
        value = value[4:] if value.startswith("job:") else value
        if value == target or (index is not None and value in (str(index), str(index + 1))):
            return True
        match = re.fullmatch(r"[a-z]*(\d+)\s*[-~—–]\s*[a-z]*(\d+)", value)
        if match and index is not None:
            lo, hi = sorted((int(match.group(1)), int(match.group(2))))
            if lo <= int(index) + 1 <= hi:
                return True
    return False


def _reference_map(root):
    """(per_segment, temporal keyframes, formal state assets) from reference-map.json."""
    path = root / "task/reference-map.json"
    empty = {}, [], []
    if not path.is_file():
        return empty
    try:
        doc = read(path)
        per = doc.get("per_segment") or {}
    except (OSError, ValueError, AttributeError):
        return empty
    temporal, state_assets = [], []
    for section, file_keys in (("assets", ("source", "file")), ("references", ("file",))):
        for entry in doc.get(section) or []:
            if not isinstance(entry, dict):
                continue
            roles = entry.get("roles") or entry.get("role") or []
            roles = [roles] if isinstance(roles, str) else list(roles)
            if "action_storyboard" in roles:
                continue
            item = dict(entry)
            file = next((entry.get(k) for k in file_keys if entry.get(k)), None)
            if file:
                item.setdefault("file", file)
            if _is_temporal_keyframe(entry):
                temporal.append(item)
            elif str(entry.get("state_key") or "").strip():
                state_assets.append(item)
    return ({str(sid).lower(): spec for sid, spec in per.items() if isinstance(spec, dict)},
            temporal, state_assets)


def _config_overrides(root):
    """Per-unit build configuration (build-config.json scenes), keyed like per_segment."""
    path = root / "task/build-config.json"
    if not path.is_file():
        return {}
    try:
        scenes = read(path).get("scenes") or {}
    except (OSError, ValueError, AttributeError):
        return {}
    items = scenes.items() if isinstance(scenes, dict) else (
        (str(s.get("id")), s) for s in scenes if isinstance(s, dict))
    return {str(sid).lower(): {**spec, **(spec.get("overrides") or {})}
            for sid, spec in items if isinstance(spec, dict)}


def _runtime_entries(declared):
    raw = (declared or {}).get("runtime_refs") or []
    return [spec for spec in raw if isinstance(spec, dict)]


def _valid_runtime_spec(spec):
    """Return (source_job, authority) for a real required state-reference declaration."""
    source = str(spec.get("source_job") or "").strip()
    if not source:
        return None
    if str(spec.get("source_type") or RUNTIME_TYPES[0]) not in RUNTIME_TYPES:
        return None
    if spec.get("required") is False:
        return None
    authority = [str(a).strip() for a in (spec.get("authority") or []) if str(a).strip()]
    if not authority:
        return None
    return source, authority


def _video_ref_job(value):
    """Segment/job ID named by a video_ref path such as segments/SEG01.mp4."""
    text = str(value or "").replace("\\", "/").strip()
    if not text:
        return None
    tail = text.rsplit("/", 1)[-1]
    return tail[:-4] if tail.lower().endswith(".mp4") else None


def _empty_carriers():
    return {"runtime_refs": {}, "native_frame": {}, "addguide": {}, "extend": {},
            "keyframes": [], "state_assets": []}


def declared_carriers(job, declared, temporal_keyframes=None, target_id=None, index=None,
                      state_assets=None):
    """Real previous-output inputs the director declared, grouped by kind and source.

    A field name alone is never a carrier: runtime_refs must be required, come from a
    named source and state what authority it lends; AddGuide must name the source
    video; extend must name its source unit. Window overlap inside a unit is not a
    seam carrier, and a generic first_frame/pin is not a previous-output carrier.
    """
    carriers = _empty_carriers()
    for spec in _runtime_entries(declared):
        parsed = _valid_runtime_spec(spec)
        if parsed is None:
            continue
        source, authority = parsed
        carriers["runtime_refs"].setdefault(source, []).append(spec)
        if (spec.get("pin_start") is True and spec.get("inherit_camera") is True
                and (spec.get("capture") or {}).get("mode") == "end" and "body_pose" in authority):
            carriers["native_frame"].setdefault(source, []).append(spec)
    strategies = [job.get("generation_strategy") or {}]
    strategies += [shot.get("generation_strategy") or {} for shot in job.get("shots") or []
                   if isinstance(shot, dict)]
    for strategy in strategies:
        keyframes = strategy.get("keyframes") or {}
        if not isinstance(keyframes, dict):
            continue
        for key in ("first", "last"):
            spec = keyframes.get(key)
            if isinstance(spec, dict) and str(spec.get("source") or "") == "prev_last_frame":
                carriers["native_frame"].setdefault("__previous__", []).append(spec)
    if job.get("addguide") is True:
        source = _video_ref_job(job.get("video_ref"))
        if source:
            carriers["addguide"].setdefault(source, []).append(job.get("video_ref"))
    if job.get("extend_from"):
        source = str(job["extend_from"]).strip()
        if source:
            carriers["extend"].setdefault(source, []).append(source)
    carriers["keyframes"] = [e for e in (temporal_keyframes or [])
                             if _is_temporal_keyframe(e) and _scope_matches(e, target_id, index)]
    carriers["state_assets"] = [e for e in (state_assets or [])
                                if str(e.get("state_key") or "").strip()
                                and _scope_matches(e, target_id, index)]
    return carriers


def bound_carriers(scene, resolution, temporal_keyframes=None):
    """Previous-output inputs actually present in one compiled unit and bound to its slots.

    Only reference-resolution entries that are real runtime frames and also occur in
    the unit's actual input order count. A first_frame/last_frame or non-empty pins
    string by itself proves no source. Keyframes count only when the resolution shows
    they were actually consumed by the target unit.
    """
    carriers = _empty_carriers()
    ordered = list(scene.get("ref_assets") or []) + list(scene.get("ref_files") or [])
    row = ((resolution or {}).get("segments") or {}).get(str(scene.get("id"))) or {}
    refs = [*(row.get("references") or []), *(row.get("frame_conditions") or []),
            *(row.get("media_refs") or [])]
    frames = [e for e in refs if isinstance(e, dict) and e.get("type") in RUNTIME_TYPES
              and e.get("file") in ordered]
    pins = str(scene.get("pins") or "none").split(",")

    def pinned_zero(file):
        if file not in ordered:
            return False
        index = ordered.index(file)
        return index < len(pins) and pins[index].strip().lower() == "0"

    for entry in frames:
        source = str(entry.get("source_job") or "").strip()
        if not source or entry.get("required") is False:
            continue
        authority = [str(a).strip() for a in (entry.get("authority") or []) if str(a).strip()]
        if not authority:
            continue
        carriers["runtime_refs"].setdefault(source, []).append(entry)
        if (entry.get("pin_start") is True and entry.get("inherit_camera") is True
                and (entry.get("capture") or {}).get("mode") == "end"
                and "body_pose" in authority and pinned_zero(entry.get("file"))):
            carriers["native_frame"].setdefault(source, []).append(entry)
    if scene.get("addguide") is True:
        source = _video_ref_job(scene.get("video_ref"))
        if source:
            carriers["addguide"].setdefault(source, []).append(scene.get("video_ref"))
    if scene.get("extend_from"):
        source = str(scene["extend_from"]).strip()
        if source:
            carriers["extend"].setdefault(source, []).append(source)
    for entry in refs:
        if not isinstance(entry, dict):
            continue
        file = str(entry.get("file") or "")
        if (file and _is_temporal_keyframe(entry)
                and entry.get("keyframe_control") in KEYFRAME_CONTROLS
                and (file == scene.get("first_frame") or file == scene.get("last_frame")
                     or file in (scene.get("ref_files") or []) or pinned_zero(file))):
            carriers["keyframes"].append(entry)
        if file and str(entry.get("state_key") or "").strip() and file in ordered:
            carriers["state_assets"].append(entry)
    return carriers


def _carrier_sources(carriers, kind):
    return set((carriers or {}).get(kind) or {})


def _carrier_hit(carriers, kind, allowed, previous_id):
    sources = _carrier_sources(carriers, kind)
    return bool(sources & allowed) or ("__previous__" in sources and previous_id in allowed)


def _carrier_any(carriers, allowed, previous_id):
    return any(_carrier_hit(carriers, kind, allowed, previous_id)
               for kind in ("runtime_refs", "native_frame", "addguide", "extend")) \
        or bool((carriers or {}).get("keyframes")) \
        or bool((carriers or {}).get("state_assets"))


def _all_none_refs(transition):
    refs = [str(r).strip().lower() for r in (transition.get("continuity_reference") or [])
            if str(r).strip()]
    return refs, bool(refs) and all(r == "none" for r in refs)


def seam_requirement(job, boundary, config, previous_id=None, prior_ids=None):
    """What work-state this seam needs, derived from the director's design.

    Editing transitions (including hard_cut) are camera/cut decisions, not state
    resets. Only an explicit continuity_reference=["none"] says the seam carries no
    previous state. A state seam may be satisfied by any earlier unit in the work or
    a real cross-asset state keyframe — never forced to be the immediately previous
    clip. A requirement does not disappear when entry_preparation.method changes.
    """
    config = config or {}
    shots = [s for s in job.get("shots") or [] if isinstance(s, dict)]
    transition = (boundary or {}).get("transition") or {}
    kind, camera = transition.get("type"), transition.get("camera_relation")
    prior = [str(s) for s in (prior_ids or []) if str(s)]
    if previous_id is not None and str(previous_id) not in prior:
        prior.append(str(previous_id))
    refs, explicit_break = _all_none_refs(transition)
    if boundary is not None and explicit_break:
        return {"level": "none",
                "evidence": f"continuity_reference=none (transition={kind}, camera_relation={camera})",
                "sources": []}
    continued = next((str(s.get("continued_from")) for s in shots if s.get("continued_from")), None)
    if continued:
        source = continued.split("-", 1)[0]
        source = source if source in prior else previous_id
        return {"level": "same_shot", "evidence": f"continued_from={continued}",
                "sources": [source] if source else []}
    if kind == "addguide":
        source = _video_ref_job(config.get("video_ref")) or previous_id
        return {"level": "same_shot", "evidence": "boundary transition=addguide",
                "sources": [source] if source else []}
    if config.get("addguide") or config.get("extend_from"):
        source = str(config.get("extend_from") or _video_ref_job(config.get("video_ref")) or previous_id or "")
        return {"level": "same_shot", "evidence": "addguide / extend_from in the build configuration",
                "sources": [source] if source else []}
    if camera == "continue":
        source = _video_ref_job(config.get("video_ref")) or previous_id
        return {"level": "same_shot", "evidence": "boundary camera_relation=continue",
                "sources": [source] if source else []}
    if boundary is not None:
        # Including hard_cut: a cut changes the camera/edit, not the world or performance state.
        return {"level": "state",
                "evidence": f"boundary transition={kind}, camera_relation={camera}",
                "sources": prior}
    mode = job.get("continuity_mode")
    if mode == "same_shot_continuation":
        return {"level": "same_shot", "evidence": f"continuity_mode={mode}",
                "sources": [previous_id] if previous_id else []}
    handoff = job.get("handoff_in")
    handoff = handoff.get("prompt_anchor") if isinstance(handoff, dict) else handoff
    if (str(handoff or "").strip() or any(str(s.get("start_state") or "").strip() for s in shots[:1])
            or mode in ("same_scene_new_angle", "reaction_shot")):
        return {"level": "state", "evidence": "hand-off / performance state design", "sources": prior}
    return {"level": None, "evidence": "", "sources": prior}


def seam_requirements(jobs, rows, overrides):
    """Per unit, in plan order: (previous id, boundary decision, build config, requirement)."""
    by_target = {str(row.get("to") or "").lower(): row for row in rows if isinstance(row, dict)}
    out = {}
    for index, (jid, job) in enumerate(jobs):
        config = overrides.get(jid.lower()) or {}
        boundary = by_target.get(jid.lower())
        previous_id = jobs[index - 1][0] if index else None
        prior_ids = [str(j) for j, _ in jobs[:index]]
        out[jid.lower()] = (previous_id, boundary, config,
                            seam_requirement(job, boundary, config, previous_id, prior_ids))
    return out


def seam_errors(jid, entry, previous_id, requirement, carriers, *, uncertain=False, bound=False):
    """Check whether declared/bound inputs match the work-state need of this seam.

    Text hand-off and config inheritance carry no frame of an earlier unit. Different
    capabilities are not collapsed into one boolean: a soft runtime frame carries
    state; a same-shot seam needs AddGuide from the source video, extend_from, or a
    real pinned/native frame from that source.
    """
    if previous_id is None:
        return []
    requirement = requirement if isinstance(requirement, dict) else {
        "level": requirement[0] if isinstance(requirement, (tuple, list)) else requirement,
        "evidence": requirement[1] if isinstance(requirement, (tuple, list)) and len(requirement) > 1 else "",
        "sources": [previous_id],
    }
    level = requirement.get("level")
    evidence = requirement.get("evidence") or ""
    allowed = {str(s) for s in requirement.get("sources") or []} or {previous_id}
    where = "bound" if bound else "declared"
    method = entry.get("method")
    if level == "none":
        if method == "inherit_state":
            return [f"{jid}: inherit_state claims state across a seam the design explicitly marks as carrying "
                    f"nothing ({evidence}); use reuse_reference / inline_recomposition, or revise the design"]
        return []
    if level is None:
        if method == "inherit_state" and not _carrier_any(carriers, allowed, previous_id) and not uncertain:
            return [f"{jid}: inherit_state claims state of an earlier unit but no input is {where}; "
                    "declare runtime_refs with a real source and authority, a bound formal state asset (state_key) "
                    "or target state keyframe, addguide or extend_from, or record a rebuilt entry with boundary_tradeoff"]
        return []
    if level == "same_shot":
        if any(_carrier_hit(carriers, kind, allowed, previous_id)
               for kind in ("extend", "addguide", "native_frame")):
            return []
        sources = " / ".join(sorted(allowed))
        return [f"{jid}: the design continues the same shot ({evidence}) but no real continuous mechanism "
                f"from {sources} is {where}; a soft runtime frame is not enough — use AddGuide with video_ref, "
                "extend_from, or a bound native first frame / pin from that source"]
    if _carrier_any(carriers, allowed, previous_id):
        return []
    sources = " / ".join(sorted(allowed))
    return [f"{jid}: the design continues work state across this seam ({evidence}) but no real state input "
            f"from an earlier unit ({sources}) is {where}; declare task/reference-map.json runtime_refs with "
            "source_job pointing to the unit that actually holds the needed state and authority for the "
            "dimension, bind a formal state asset (state_key) or target state keyframe, or use AddGuide / "
            "extend_from. The source need not be the immediately previous clip; changing "
            "entry_preparation.method or boundary_tradeoff does not remove the requirement"]


def _boundaries(root):
    """Seam decisions from task/creative_decisions.json; no file = none."""
    path = root / "task/creative_decisions.json"
    if not path.is_file():
        return []
    try:
        rows = read(path).get("boundaries") or []
    except (OSError, ValueError, AttributeError):
        return []
    return [row for row in rows if isinstance(row, dict)]


def reference_errors(rows, carriers_of):
    """A continuity_reference decision must be matched by a binding of its kind."""
    errors = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        target, source = str(row.get("to") or ""), str(row.get("from") or "")
        bound = carriers_of(target)
        if bound is None:      # not a generation unit of this plan / run
            continue
        transition = row.get("transition") or {}
        refs = [str(r).strip().lower() for r in (transition.get("continuity_reference") or [])
                if str(r).strip()]
        carried = [r for r in refs if r in ("previous_early_frames", "workflow_guide_video")]
        if refs and all(r == "none" for r in refs) and carried:
            errors.append(f"{target}: continuity_reference declares no visual inheritance but also names "
                          f"{', '.join(carried)}; revise the decision")
            continue
        runtime_sources = _carrier_sources(bound, "runtime_refs")
        addguide_sources = _carrier_sources(bound, "addguide")
        if "previous_early_frames" in refs and source not in runtime_sources:
            errors.append(f"{target}: continuity_reference=previous_early_frames names {source} but no "
                          f"runtime reference from it is bound; declare per_segment[{target}].runtime_refs "
                          f"with source_job={source} and its authority, or change the decision")
        if "workflow_guide_video" in refs and source not in addguide_sources:
            errors.append(f"{target}: continuity_reference=workflow_guide_video names {source} but no guide "
                          "video from that source is bound; wire addguide with video_ref to that segment, "
                          "or change the decision")
    return errors


def design_errors(root, route, scope):
    root = Path(root)
    if route not in PLANS:
        return []
    if not (root / PLANS[route]).is_file():
        return []  # Existing artifact contract owns missing plan.
    errors = []
    try:
        _, _, jobs = plan_jobs(root, route)
        mandatory = required(root)
        refmap, temporal, state_assets = _reference_map(root)
        rows = _boundaries(root)
        for row in rows:
            transition = row.get("transition") or {}
            if not isinstance(transition, dict):
                continue
            _, explicit_break = _all_none_refs(transition)
            if explicit_break and transition.get("camera_relation") == "continue":
                errors.append(
                    f"{row.get('to')}: continuity_reference=['none'] conflicts with camera_relation=continue; "
                    "an independent seam cannot claim the previous camera continues — use new_angle / "
                    "new_distance / reset / n/a and write a standard film transition, or change the continuity design")
        requirements = seam_requirements(jobs, rows, _config_overrides(root))
        seen = set()
        positions = {jid.lower(): index for index, (jid, _) in enumerate(jobs)}
        for jid, job in jobs:
            previous_id = requirements[jid.lower()][0]
            if jid in seen:
                errors.append(f"{jid}: duplicate generation ID")
            seen.add(jid)
            entry = job.get("entry_preparation")
            if entry is None and not mandatory:
                continue
            if not isinstance(entry, dict):
                errors.append(f"{jid}: write entry_preparation in {PLANS[route]} before proceeding")
                continue
            method = entry.get("method")
            if (method not in METHODS or entry.get("source_fit") not in FITS
                    or not all(isinstance(entry.get(k), str) and entry[k].strip()
                               for k in ("reason", "target_state"))):
                errors.append(f"{jid}: invalid entry method, fit, reason or target_state")
                continue
            if method == "reuse_reference" and entry["source_fit"] == "mismatch":
                errors.append(f"{jid}: mismatched source cannot be reused without adaptation")
            errors.extend(boundary_errors(jid, job, entry, previous_id, mandatory))
            if mandatory and route == "dance":
                _, _, config, requirement = requirements[jid.lower()]
                errors.extend(seam_errors(jid, entry, previous_id, requirement,
                                          declared_carriers({**job, **config}, refmap.get(jid.lower()), temporal,
                                                            target_id=jid, index=positions[jid.lower()],
                                                            state_assets=state_assets),
                                          uncertain=False))
            mode = job.get("h3_mode") or ((job.get("shots") or [{}])[0].get("generation_strategy") or {}).get("mode")
            if method in ("inline_recomposition", "derived_keyframe") and mode and mode.lower() != "ref2va":
                errors.append(f"{jid}: {method} requires ordinary Ref2VA reference semantics")
            if method != "derived_keyframe":
                continue
            try:
                d = entry["derived"]
                original = local(root, d["original_file"])
                prompt = local(root, d["prompt_file"])
                image = local(root, d["image_file"])
                if len({original, prompt, image}) != 3:
                    raise ValueError("original, image prompt and derived image must be distinct files")
                if not isinstance(d["image_recipe"], str) or not d["image_recipe"].strip():
                    raise ValueError("image_recipe missing")
                if scope in ("prompts", "build", "generate"):
                    if not original.is_file() or not prompt.is_file() or not prompt.read_text(encoding="utf-8-sig").strip():
                        raise ValueError("original image or authored static image prompt missing")
                if scope in ("build", "generate"):
                    if d.get("materialization") != fingerprint(root, entry):
                        raise ValueError("formal entry image missing or stale; generate it using the authorized image route and record materialization")
            except (KeyError, TypeError, ValueError, OSError) as exc:
                errors.append(f"{jid}: {exc}")
        if mandatory:
            merged = {jid.lower(): {**job, **requirements[jid.lower()][2]} for jid, job in jobs}

            def declared_of(target):
                unit = merged.get(target.lower())
                return declared_carriers(unit, refmap.get(target.lower()), temporal,
                                         target_id=target,
                                         index=positions.get(target.lower()),
                                         state_assets=state_assets) if unit is not None else None

            errors.extend(reference_errors(rows, declared_of))
    except (KeyError, TypeError, ValueError, OSError) as exc:
        errors.append(f"entry preparation could not read authoritative plan: {exc}")
    return errors


def binding_errors(root, route, project, *, allow_subset=False, resolution=None):
    root = Path(root)
    if route not in PLANS:
        return []
    if not (root / PLANS[route]).is_file():
        return [f"entry preparation: missing {PLANS[route]}"] if required(root) else []
    errors = design_errors(root, route, "build")
    if errors:
        return errors
    _, plan, jobs = plan_jobs(root, route)
    decisions = {jid.lower(): job.get("entry_preparation") for jid, job in jobs}
    mandatory = required(root)
    if resolution is None:      # Runner reads the list the build committed
        path = root / "reference-resolution.json"
        try:
            resolution = read(path) if path.is_file() else {}
        except (OSError, ValueError):
            resolution = {}
    if route == "drama":
        from drama_state import visual_binding_errors
        errors.extend(visual_binding_errors(plan, project, resolution))
    if not mandatory and not any(decisions.values()):
        return errors
    rows = _boundaries(root)
    _, temporal, _ = _reference_map(root)
    requirements = seam_requirements(jobs, rows, _config_overrides(root))
    assets = {a["id"]: a.get("file") or f"assets/{a.get('kind', 'asset')}/{a['id']}.png"
              for a in project.get("assets", [])}
    actual = set()
    for sc in project.get("scenes", []):
        jid = str(sc["id"])
        key = jid.lower()
        if key in actual:
            errors.append(f"{jid}: duplicate compiled job")
        actual.add(key)
        if key not in decisions:
            errors.append(f"{jid}: no authoritative entry decision")
            continue
        entry = decisions[key]
        if not entry:
            continue
        method = entry["method"]
        if mandatory and route == "dance":
            previous_id, _, _, requirement = requirements[key]
            errors.extend(seam_errors(jid, entry, previous_id, requirement,
                                      bound_carriers(sc, resolution, temporal), bound=True))
        if method not in ("inline_recomposition", "derived_keyframe"):
            continue
        if sc.get("first_frame") or sc.get("last_frame"):
            errors.append(f"{jid}: {method} cannot override native frame conditions")
        if any(p.strip().lower() != "none" for p in str(sc.get("pins") or "none").split(",")):
            errors.append(f"{jid}: {method} requires unpinned ordinary reference inputs")
        if method != "derived_keyframe":
            continue
        try:
            ordered = [assets[a] for a in sc.get("ref_assets", [])] + list(sc.get("ref_files", []))
            ordered = [(root / p).resolve() for p in ordered]
            original = local(root, entry["derived"]["original_file"])
            derived = local(root, entry["derived"]["image_file"])
            if ordered.count(derived) != 1 or ordered.count(original) != 1:
                errors.append(f"{jid}: derived entry and original must each occur exactly once in actual ordinary reference slots; use resolved Picture labels")
        except (KeyError, TypeError, ValueError, OSError) as exc:
            errors.append(f"{jid}: invalid resolved entry binding: {exc}")
    if not allow_subset and actual != set(decisions):
        errors.append("entry preparation: compiled generation IDs differ from authoritative plan")
    if mandatory:
        compiled = {str(sc["id"]).lower(): sc for sc in project.get("scenes", [])}
        errors.extend(reference_errors(rows, lambda target: (
            bound_carriers(compiled[target.lower()], resolution, temporal)
            if target.lower() in compiled else None)))
    return errors


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["record"])
    ap.add_argument("--project", type=Path, required=True)
    ap.add_argument("--route", choices=sorted(PLANS), required=True)
    ap.add_argument("--job", required=True)
    args = ap.parse_args()
    path, doc, jobs = plan_jobs(args.project, args.route)
    matches = [job for jid, job in jobs if jid == args.job]
    if len(matches) != 1 or matches[0].get("entry_preparation", {}).get("method") != "derived_keyframe":
        ap.error("job must uniquely select a derived_keyframe decision")
    entry = matches[0]["entry_preparation"]
    entry["derived"]["materialization"] = fingerprint(args.project, entry)
    tmp = path.with_suffix(path.suffix + ".entry-tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    print("Recorded actual file fingerprints, NOT visual quality or proof of model execution.")


if __name__ == "__main__":
    main()
