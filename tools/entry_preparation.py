# -*- coding: utf-8 -*-
"""Deterministic entry-state coverage, materialization and real binding checks.
No image recognition, artistic scoring, prompt keyword gates or generation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

METHODS = {"reuse_reference", "inherit_state", "inline_recomposition", "derived_keyframe"}
FITS = {"compatible", "mismatch", "unknown", "not_applicable"}
BOUNDARY_INTENTS = {"preserve_motion", "match_cut", "new_angle", "intentional_discontinuity"}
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
        seen = set()
        for index, (jid, job) in enumerate(jobs):
            previous_id = jobs[index - 1][0] if index else None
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
    except (KeyError, TypeError, ValueError, OSError) as exc:
        errors.append(f"entry preparation could not read authoritative plan: {exc}")
    return errors


def binding_errors(root, route, project, *, allow_subset=False):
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
    if not required(root) and not any(decisions.values()):
        return []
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
