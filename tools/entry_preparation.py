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
from pathlib import Path

METHODS = {"reuse_reference", "inherit_state", "inline_recomposition", "derived_keyframe"}
RUNTIME_TYPES = ("generated_video_frame",)     # frames the Runner captures from a produced unit
BREAK_TYPES = ("hard_cut",)                     # the design uses no picture of the previous unit
REAL_CONTINUITY = ("native_frame", "addguide", "extend")   # carries the previous unit itself, not a still of it
FITS = {"compatible", "mismatch", "unknown", "not_applicable"}
PLANS = {"dance": "task/storyboard.json", "drama": "task/drama/drama-plan.json"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def plan_jobs(root, route):
    path = root / PLANS[route]
    doc = read(path)
    if route == "dance":
        return path, doc, [(str(seg["id"]), seg) for seg in doc["segments"]]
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


KEYFRAME_KEYS = ("keyframe_control", "temporal_role", "keyframe_order", "time_position")


def _reference_map(root):
    """(per_segment by lower-case generation ID, whether a temporal keyframe is registered)."""
    path = root / "task/reference-map.json"
    empty = {}, False
    if not path.is_file():
        return empty
    try:
        doc = read(path)
        per = doc.get("per_segment") or {}
    except (OSError, ValueError, AttributeError):
        return empty
    temporal = any(isinstance(e, dict) and any(e.get(k) not in (None, "") for k in KEYFRAME_KEYS)
                   for e in doc.get("references") or [])
    return {str(sid).lower(): spec for sid, spec in per.items() if isinstance(spec, dict)}, temporal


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


def _runtime_frames(declared):
    """source_job ids of runtime reference frames declared for one unit."""
    raw = (declared or {}).get("runtime_refs") or []
    return [str(spec.get("source_job") or "") for spec in raw if isinstance(spec, dict)]


def declared_carriers(job, declared):
    """Previous-output inputs the director declared for one unit, by kind.

    Window overlap inside a unit is not a carrier: it continues that unit's own
    windows and says nothing about the seam before it.
    """
    kinds = set()
    frames = _runtime_frames(declared)
    if frames:
        kinds.add("runtime_refs")
    strategies = [job.get("generation_strategy") or {}]
    strategies += [shot.get("generation_strategy") or {} for shot in job.get("shots") or []
                   if isinstance(shot, dict)]
    for strategy in strategies:
        keyframes = strategy.get("keyframes") or {}
        if any(isinstance(keyframes.get(k), dict) and keyframes[k].get("source") == "prev_last_frame"
               for k in ("first", "last")):
            kinds.add("native_frame")
    if job.get("addguide") or job.get("video_ref"):
        kinds.add("addguide")
    if job.get("extend_from"):
        kinds.add("extend")
    return kinds, frames


def bound_carriers(scene, resolution):
    """Previous-output inputs actually present in one compiled unit.

    Only the reference-resolution list says which picture is a runtime frame; a
    frame counts when it is also in the unit's real input order.
    """
    ordered = list(scene.get("ref_assets") or []) + list(scene.get("ref_files") or [])
    row = ((resolution or {}).get("segments") or {}).get(str(scene.get("id"))) or {}
    frames = [e for e in [*(row.get("references") or []), *(row.get("media_refs") or [])]
              if isinstance(e, dict) and e.get("type") in RUNTIME_TYPES and e.get("file") in ordered]
    kinds = set()
    if frames:
        kinds.add("runtime_refs")
    if scene.get("first_frame") or scene.get("last_frame"):
        kinds.add("native_frame")
    if any(p.strip().lower() != "none" for p in str(scene.get("pins") or "none").split(",")):
        kinds.add("native_frame")
    if scene.get("addguide") or scene.get("video_ref"):
        kinds.add("addguide")
    if scene.get("extend_from"):
        kinds.add("extend")
    return kinds, [str(e.get("source_job") or "") for e in frames]


def seam_requirement(job, boundary, config):
    """(level, evidence): what the design says this unit takes from the previous one.

    Read from the design itself — the boundary decision, a continued shot, the
    hand-off text — never from entry_preparation.method. A requirement of the
    work does not disappear when the opening technique changes. ``None`` means
    the design says nothing about the seam.
    """
    config = config or {}
    shots = [s for s in job.get("shots") or [] if isinstance(s, dict)]
    transition = (boundary or {}).get("transition") or {}
    kind, camera = transition.get("type"), transition.get("camera_relation")
    # A camera change — any angle, distance or reset — is an editorial decision; it
    # never exempts carrying the performance state across the seam.
    if boundary is not None and kind in BREAK_TYPES:
        return "none", f"boundary transition={kind}, camera_relation={camera}"
    continued = next((str(s.get("continued_from")) for s in shots if s.get("continued_from")), None)
    if continued:
        return "same_shot", f"continued_from={continued}"
    if kind == "addguide":
        return "same_shot", "boundary transition=addguide"
    if config.get("addguide") or config.get("extend_from"):
        return "same_shot", "addguide / extend_from in the build configuration"
    if boundary is not None:
        return "state", f"boundary transition={kind}, camera_relation={camera}"
    handoff = job.get("handoff_in")
    handoff = handoff.get("prompt_anchor") if isinstance(handoff, dict) else handoff
    if str(handoff or "").strip() or any(str(s.get("start_state") or "").strip() for s in shots[:1]):
        return "state", "hand-off state text"
    return None, ""


def seam_requirements(jobs, rows, overrides):
    """Per unit, in plan order: (previous id, boundary decision, build config, requirement)."""
    by_target = {str(row.get("to") or "").lower(): row for row in rows if isinstance(row, dict)}
    out = {}
    for index, (jid, job) in enumerate(jobs):
        config = overrides.get(jid.lower()) or {}
        boundary = by_target.get(jid.lower())
        out[jid.lower()] = (jobs[index - 1][0] if index else None, boundary, config,
                            seam_requirement(job, boundary, config))
    return out


def seam_errors(jid, entry, previous_id, requirement, carriers, *, uncertain=False, bound=False):
    """The seam requirement of the design and the honesty of the entry method.

    ``carriers`` is what is declared (design time) or actually bound (build and
    run time). Text hand-off and config inheritance carry no frame of the
    previous unit, so they are never carriers.
    """
    level, evidence = requirement
    method = entry.get("method")
    kinds, sources = carriers
    where = "bound" if bound else "declared"
    if previous_id is None:
        return []
    if level == "none":
        if method == "inherit_state":
            return [f"{jid}: inherit_state claims the state of {previous_id} but the design breaks this "
                    f"seam ({evidence}); use reuse_reference / inline_recomposition, or change the design"]
        return []
    if level is None:
        if method == "inherit_state" and not kinds and not uncertain:
            return [f"{jid}: inherit_state claims the state of {previous_id} but no input from it is "
                    f"{where}; declare task/reference-map.json per_segment runtime_refs, a native frame, "
                    "addguide or extend_from, or record a rebuilt entry with boundary_tradeoff"]
        return []
    real = kinds & set(REAL_CONTINUITY)
    if level == "same_shot":
        if real:
            return []
        return [f"{jid}: the design continues the same shot ({evidence}) but no continuity mechanism is "
                f"{where}; a soft reference frame is not enough — use addguide with video_ref, "
                "extend_from, or a native first frame / pin"]
    if real or (uncertain and not bound) or previous_id in sources:
        return []
    return [f"{jid}: the design continues the previous unit across this seam ({evidence}) but no input "
            f"from {previous_id} is {where}; declare task/reference-map.json per_segment[{jid}].runtime_refs "
            f"with source_job={previous_id} (a soft reference frame is enough), a native frame, addguide or "
            "extend_from. Changing entry_preparation.method or recording boundary_tradeoff does not remove "
            "this requirement; only a designed break does (transition.type=hard_cut)"]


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
        kinds, sources = bound
        refs = (row.get("transition") or {}).get("continuity_reference") or []
        carried = [r for r in refs if r in ("previous_early_frames", "workflow_guide_video")]
        if (row.get("transition") or {}).get("type") in BREAK_TYPES and carried:
            errors.append(f"{target}: transition.type=hard_cut uses no picture of the previous unit, but "
                          f"continuity_reference names {', '.join(carried)}; revise the decision")
            continue
        if "previous_early_frames" in refs and source not in sources:
            errors.append(f"{target}: continuity_reference=previous_early_frames names {source} but no "
                          f"runtime reference from it is bound; declare per_segment[{target}].runtime_refs "
                          f"with source_job={source}, or change the decision")
        if "workflow_guide_video" in refs and "addguide" not in kinds:
            errors.append(f"{target}: continuity_reference=workflow_guide_video but no guide video is bound; "
                          "wire addguide with video_ref, or change the decision")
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
        refmap, temporal = _reference_map(root)
        rows = _boundaries(root)
        requirements = seam_requirements(jobs, rows, _config_overrides(root))
        seen = set()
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
                                          declared_carriers({**job, **config}, refmap.get(jid.lower())),
                                          uncertain=temporal))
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
                return declared_carriers(unit, refmap.get(target.lower())) if unit is not None else None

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
    _, _, jobs = plan_jobs(root, route)
    decisions = {jid.lower(): job.get("entry_preparation") for jid, job in jobs}
    mandatory = required(root)
    if not mandatory and not any(decisions.values()):
        return []
    if resolution is None:      # Runner reads the list the build committed
        path = root / "reference-resolution.json"
        try:
            resolution = read(path) if path.is_file() else {}
        except (OSError, ValueError):
            resolution = {}
    rows = _boundaries(root)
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
                                      bound_carriers(sc, resolution), bound=True))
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
            bound_carriers(compiled[target.lower()], resolution) if target.lower() in compiled else None)))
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
