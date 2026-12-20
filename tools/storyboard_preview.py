#!/usr/bin/env python3
"""Real-image storyboard preview through the registered image-engine adapter.

Reads the built project and never edits formal video assets. Rendering resolves
the project's registered `visual.image_generation` backend; Qwen is one
implementation, not a hardcoded requirement.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import tempfile
import uuid
from datetime import datetime, timezone

REPO = Path(__file__).resolve().parents[1]
import sys  # noqa: E402
sys.path.insert(0, str(REPO / "tools"))
import image_engine_adapter as iea  # noqa: E402
FIELDS = re.compile(r"(?im)^\s*(subject_definitions|summary|retention_analysis|detailed_description|integrated_multimodal_description|overall_soundscape|non_diegetic_music)\s*[:：][ \t]*")
SHOTS = re.compile(r"(?m)^\s*\[Shot\s+(\d+)\][ \t]*([^\n]*)")
RATIOS = {"1:1": "1:1 (Square)", "3:2": "3:2 (Photo)", "4:3": "4:3 (Standard)",
          "16:9": "16:9 (Widescreen)", "21:9": "21:9 (Ultrawide)",
          "2:3": "2:3 (Portrait Photo)", "3:4": "3:4 (Portrait Standard)",
          "9:16": "9:16 (Portrait Widescreen)"}
MIN_PREVIEW_SIDE = 256
APPROVED_PATH = Path("task") / "storyboard-preview.json"
ACTION_MOMENT_PREFIX = "action:"
ACTION_REF_ROLE = "action_storyboard"
MAX_ACTION_PANELS = 9


def _is_action_moment(moment):
    return isinstance(moment, str) and moment.startswith(ACTION_MOMENT_PREFIX)


def _action_identity(moment):
    """Stable director-content identity of one action moment (no delivery/binding fields)."""
    if not isinstance(moment, dict):
        return None
    out = {k: moment[k] for k in ("id", "shot", "scene_time", "job_local_time", "purpose", "note",
                                   "state_ref", "camera_ref", "depends_on")
           if moment.get(k) is not None}
    return out


def _action_order(rows):
    """Stable topological order by dependency edge; ties fall back to (scene_time, id)."""
    by_id = {r["id"]: r for r in rows}
    deps = {r["id"]: {d.get("moment_id") if isinstance(d, dict) else str(d)
                      for d in (r.get("depends_on") or [])}
            for r in rows}
    ordered = []
    ready = sorted([r for r in rows if not (deps[r["id"]] & set(by_id))],
                   key=lambda r: (float(r.get("scene_time") or 0), r["id"]))
    done = set()
    while ready:
        row = ready.pop(0)
        ordered.append(row)
        done.add(row["id"])
        nxt = sorted([r for r in rows if r["id"] not in done and r["id"] not in {x["id"] for x in ordered}
                      and deps[r["id"]] <= done],
                     key=lambda r: (float(r.get("scene_time") or 0), r["id"]))
        ready = nxt
    if len(ordered) != len(rows):
        raise ValueError("action moment dependencies contain a cycle or unknown moment id")
    return ordered


def action_moments(scene, shot=None):
    """Director-declared key action states of a Shot (from project.json action_previsualization).

    Built from drama-plan Shot.action_previsualization; no keyword guessing and no fixed count.
    Dependency edges must reference declared moments of the same Shot; cycles are rejected.
    A Shot may declare any number of moments; pack() splits them into pure-image montages of
    at most MAX_ACTION_PANELS panels following this topological / Scene-clock order.
    """
    ap = scene.get("action_previsualization")
    if not isinstance(ap, dict):
        return []
    delivery = ap.get("delivery") if isinstance(ap.get("delivery"), dict) else {}
    out = []
    for m in ap.get("moments") or []:
        if not isinstance(m, dict) or not m.get("id"):
            continue
        try:
            shot_no = int(m.get("shot") or 1)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{scene.get('id')}: invalid action moment shot {m.get('shot')!r}") from exc
        if shot is not None and shot_no != int(shot):
            continue
        d = m.get("delivery") if isinstance(m.get("delivery"), dict) else delivery
        row = {"id": str(m["id"]), "shot": shot_no,
               "scene_time": m.get("scene_time"), "job_local_time": m.get("job_local_time"),
               "purpose": m.get("purpose"),
               "control": str(d.get("control") or "storyboard_panels"),
               "required_model_input": bool(d.get("required_model_input"))}
        if m.get("note"):
            row["note"] = str(m["note"])
        for key in ("state_ref", "camera_ref"):
            if m.get(key):
                row[key] = str(m[key])
        if m.get("depends_on"):
            if not isinstance(m["depends_on"], list):
                raise ValueError(f"{scene.get('id')}: action moment {row['id']} depends_on must be a list")
            row["depends_on"] = [dict(x) if isinstance(x, dict) else {"moment_id": str(x)}
                                 for x in m["depends_on"]]
        out.append(row)
    ids = {r["id"] for r in out}
    for r in out:
        for dep in r.get("depends_on") or []:
            did = dep.get("moment_id")
            if did == r["id"]:
                raise ValueError(f"{scene.get('id')}: action moment {r['id']} depends on itself")
            if did not in ids:
                raise ValueError(f"{scene.get('id')}: action moment {r['id']} depends on unknown moment {did!r}")
    return _action_order(out)


def action_moment_spec(scene, shot, moment):
    if not _is_action_moment(moment):
        return None
    mid = moment[len(ACTION_MOMENT_PREFIX):]
    for row in action_moments(scene, shot):
        if row["id"] == mid:
            return row
    raise ValueError(f"{scene.get('id')}: Shot {shot} has no declared action moment {mid!r}")


def _ratio(project, scene):
    ratio = (scene.get("output") or {}).get("aspect_ratio") or (project.get("output") or {}).get("aspect_ratio")
    return str(ratio or "").split(" ", 1)[0]


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def sha(path):
    with Path(path).open("rb") as f:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def image_size(path):
    """Return (width, height) using only the file header; never load pixels."""
    path = Path(path)
    with path.open("rb") as f:
        head = f.read(32)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            if len(head) < 24 or head[12:16] != b"IHDR":
                raise ValueError("invalid PNG header")
            return struct.unpack(">II", head[16:24])
        if head[:2] == b"\xff\xd8":
            f.seek(2)
            data = f.read()
            i = 0
            while i + 3 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                i += 2
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    continue
                if i + 2 > len(data):
                    break
                seglen = struct.unpack(">H", data[i:i + 2])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    if i + 7 > len(data):
                        break
                    h, w = struct.unpack(">HH", data[i + 3:i + 7])
                    return w, h
                i += max(2, seglen)
            raise ValueError("invalid JPEG header")
        if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            chunk = head[12:16]
            if chunk == b"VP8X" and len(head) >= 30:
                return (int.from_bytes(head[24:27], "little") + 1,
                        int.from_bytes(head[27:30], "little") + 1)
        raise ValueError("unsupported or truncated image header")


def _key(job, shot, moment=None):
    base = f"{safe_id(job)}-shot{int(shot):02d}"
    if _is_action_moment(moment):
        return f"{base}-action-{safe_id(str(moment)[len(ACTION_MOMENT_PREFIX):])}"
    return base


def split_prompt(body):
    heads = list(FIELDS.finditer(body))
    return {m.group(1).lower(): body[m.end():heads[i+1].start() if i+1 < len(heads) else len(body)].strip()
            for i, m in enumerate(heads)}


def shot_blocks(body):
    fields = split_prompt(body)
    visual = fields.get("detailed_description") or fields.get("integrated_multimodal_description")
    if not visual:
        raise ValueError("Missing H3 visual field; rebuild from the authoritative prompt")
    marks = list(SHOTS.finditer(visual))
    if not marks:
        return fields, {1: {"start": "segment entry", "source": visual}}
    out = {}
    for i, m in enumerate(marks):
        n = int(m.group(1))
        if n in out:
            raise ValueError(f"Duplicate Shot {n}")
        out[n] = {"start": m.group(2).strip() or ("segment entry" if n == 1 else "see source"),
                  "source": visual[m.start():marks[i+1].start() if i+1 < len(marks) else len(visual)].strip()}
    return fields, out


def ref_paths(root, project, scene):
    """Follow Runner's ordering, including the reference-resolution override.

    Pending runtime refs (previous generated video frames) have no real file before
    video generation.  They remain explicit preview_pending slots; render() requires
    an explicit preview-only stand-in and records it without editing formal refs.
    """
    resolution_file = (project.get("reference_resolution") or {}).get("file")
    if resolution_file:
        resolution = root / resolution_file
        entries = ((read_json(resolution).get("segments") or {}).get(scene["id"]) or {}).get("references") or []
        paths = list(scene.get("ref_files") or [])
        if entries:
            refs = []
            for i, entry in enumerate(entries, 1):
                meta = {"role": entry.get("role"), "roles": entry.get("roles") or [],
                        "picture_label": entry.get("picture_label"),
                        "input_slot": entry.get("input_slot"),
                        "keyframe_control": entry.get("keyframe_control")}
                if entry.get("status") == "pending":
                    refs.append({"slot": i, "status": "preview_pending",
                                 "source_job": entry.get("source_job"),
                                 "file": None, "sha256": None,
                                 "role": entry.get("role"),
                                 "capture": entry.get("capture") or {"mode": "end"},
                                 "authority": entry.get("authority") or [],
                                 "inherit_camera": bool(entry.get("inherit_camera"))})
                    continue
                name = entry.get("file") or (paths[i - 1] if i - 1 < len(paths) else None)
                if not name:
                    raise ValueError(f"{scene['id']}: reference slot {i} has no file")
                path = root / name
                if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".bmp") or not path.is_file():
                    raise ValueError(f"{scene['id']}: image slot {i} missing or not an image: {name}")
                refs.append({"slot": i, "file": str(name), "sha256": sha(path), **meta})
            if len(refs) > 16:
                raise ValueError("Preview image backend supports at most 16 reference slots; do not silently truncate")
            return refs
    else:
        assets = {a["id"]: a for a in project.get("assets") or []}
        paths = []
        roles = []
        for aid in scene.get("ref_assets") or []:
            asset = assets.get(aid)
            if asset is None:
                raise ValueError(f"{scene['id']}: unknown asset {aid}")
            paths.append(asset.get("file") or f"assets/{asset.get('kind', 'asset')}/{aid}.png")
            roles.append(asset.get("role"))
        for f in scene.get("ref_files") or []:
            paths.append(f)
            roles.append(None)
    if len(paths) > 16:
        raise ValueError("Preview image backend supports at most 16 reference slots; do not silently truncate")
    refs = []
    for i, name in enumerate(paths, 1):
        path = root / name
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".bmp") or not path.is_file():
            raise ValueError(f"{scene['id']}: image slot {i} missing or not an image: {name}")
        refs.append({"slot": i, "file": str(name), "sha256": sha(path),
                     "role": roles[i - 1] if i - 1 < len(roles) else None})
    return refs


def _is_action_reference(ref):
    return (str(ref.get("role") or "").strip() == ACTION_REF_ROLE
            or ACTION_REF_ROLE in [str(x) for x in (ref.get("roles") or [])])


def _stable_refs(refs):
    out = []
    for r in refs:
        if _is_action_reference(r):
            # 动作参考本身是本预演流水线的产出（动作宫格/关键接触图），不能反过来作为
            # 预演静帧的内容输入，否则登记动作参考后又要重渲预演图（循环依赖）。
            continue
        if r.get("status") == "preview_pending":
            out.append({"status": "preview_pending", "role": r.get("role"),
                        "source_job": r.get("source_job"), "capture": r.get("capture")})
        else:
            out.append({"role": r.get("role"), "sha256": r.get("sha256")})
    out.sort(key=lambda x: json.dumps(x, sort_keys=True, ensure_ascii=False))
    return out


def _normalize_prompt_refs(text, refs):
    """Bind <Picture N> tags to stable reference identities so renumbering is not a content change."""
    def repl(m):
        n = int(m.group(1))
        if 1 <= n <= len(refs):
            r = refs[n - 1]
            if _is_action_reference(r):
                return f"<ActionRef:{r.get('sha256') or r.get('source_job') or 'pending'}>"
            return f"<Ref:{r.get('role') or 'ref'}:{str(r.get('sha256') or 'pending')[:12]}>"
        return f"<Picture {n}>"
    return re.sub(r"<Picture\s*(\d+)>", repl, str(text or ""), flags=re.I)


def _plan_job_context(plan, job_id):
    for sc in (plan or {}).get("scenes") or []:
        if not isinstance(sc, dict):
            continue
        for jb in sc.get("jobs") or []:
            if isinstance(jb, dict) and str(jb.get("job_id") or jb.get("id")) == str(job_id):
                return sc, jb
    return None, None


def _event_in_window(ev, start, end):
    try:
        a = float(ev.get("start"))
        b = float(ev.get("end", a))
    except (TypeError, ValueError):
        return True
    return b >= start - 1e-6 and a <= end + 1e-6


def _load_optional_json(path):
    path = Path(path)
    if not path.is_file():
        return None
    try:
        return read_json(path)
    except (OSError, ValueError):
        return None


def _drama_plan_part(root, scene, number, moment):
    plan = _load_optional_json(Path(root) / "task/drama/drama-plan.json")
    if not isinstance(plan, dict):
        return None
    p_scene, p_job = _plan_job_context(plan, scene.get("id"))
    if p_scene is None or p_job is None:
        return None
    shots_by_id = {s.get("shot_id"): s for s in (p_scene.get("shots") or [])
                   if isinstance(s, dict) and s.get("shot_id")}
    order = [s for s in (p_job.get("shot_refs") or []) if s in shots_by_id]
    if not order and p_job.get("shot_id") in shots_by_id:
        order = [p_job.get("shot_id")]
    if not (1 <= int(number) <= len(order)):
        return None
    rng = p_job.get("scene_time_range")
    try:
        j_start, j_end = ((float(rng[0]), float(rng[1]))
                          if isinstance(rng, (list, tuple)) and len(rng) >= 2 else (0.0, 0.0))
    except (TypeError, ValueError):
        j_start, j_end = 0.0, 0.0
    if j_end <= j_start:
        try:
            j_end = j_start + float(p_job.get("duration_seconds") or 0)
        except (TypeError, ValueError):
            j_end = j_start
    scene_content = {k: v for k, v in p_scene.items() if k not in ("jobs", "shots")}
    timeline = p_scene.get("scene_timeline")
    if isinstance(timeline, dict):
        scene_content["scene_timeline"] = {
            k: ([ev for ev in v if isinstance(ev, dict) and _event_in_window(ev, j_start, j_end)]
                if isinstance(v, list) else v)
            for k, v in timeline.items()}
    job_content = {k: v for k, v in p_job.items() if k != "reference_ids"}
    return {"source": "task/drama/drama-plan.json",
            "scene": scene_content, "shot": shots_by_id[order[int(number) - 1]],
            "job": job_content, "shot_order": order,
            "action_moment": (_action_identity(action_moment_spec(scene, number, moment))
                              if _is_action_moment(moment) else None)}


def _dance_plan_part(root, scene, number, moment):
    sb = _load_optional_json(Path(root) / "task/storyboard.json")
    if not isinstance(sb, dict):
        return None
    seg = next((s for s in (sb.get("segments") or []) if isinstance(s, dict)
                and str(s.get("id") or s.get("segment_id")) == str(scene.get("id"))), None)
    if seg is None:
        return None
    shots = [s for s in (seg.get("shots") or []) if isinstance(s, dict)]
    if not (1 <= int(number) <= len(shots)):
        return None
    order = [str(s.get("shot_id") or s.get("id") or i + 1) for i, s in enumerate(shots)]
    return {"source": "task/storyboard.json",
            "segment": {k: v for k, v in seg.items() if k != "shots"},
            "shot": shots[int(number) - 1], "shot_order": order,
            "action_moment": (_action_identity(action_moment_spec(scene, number, moment))
                              if _is_action_moment(moment) else None)}


def _transfer_plan_part(root, scene, number, moment):
    plan = _load_optional_json(Path(root) / "master/transfer-plan.json")
    if not isinstance(plan, dict):
        return None
    segments = [s for s in (plan.get("segments") or []) if isinstance(s, dict)]
    seg = next((s for s in segments if str(s.get("id")) == str(scene.get("id"))), None)
    if seg is None:
        return None
    return {"source": "master/transfer-plan.json",
            "segment": seg,
            "plan": {k: plan.get(k) for k in ("unit", "sequence", "engine", "output", "director_intent")
                     if plan.get(k) is not None},
            "segment_order": [str(s.get("id")) for s in segments],
            "action_moment": (_action_identity(action_moment_spec(scene, number, moment))
                              if _is_action_moment(moment) else None)}


def _galgame_plan_part(root, scene, number, moment):
    master = _load_optional_json(Path(root) / "task/galgame/story-master.json")
    if not isinstance(master, dict):
        return None
    sc = next((s for s in (master.get("scenes") or []) if isinstance(s, dict)
               and str(s.get("id")) == str(scene.get("id"))), None)
    if sc is None:
        return None
    loc = next((l for l in (master.get("locations") or []) if isinstance(l, dict)
                and str(l.get("id")) == str(sc.get("location"))), None)
    chars = {str(c.get("id")): c for c in (master.get("characters") or []) if isinstance(c, dict)}
    return {"source": "task/galgame/story-master.json",
            "scene": sc, "location": loc,
            "characters": [chars[str(cid)] for cid in (sc.get("characters") or []) if str(cid) in chars],
            "action_moment": (_action_identity(action_moment_spec(scene, number, moment))
                              if _is_action_moment(moment) else None)}


def _director_content_plan(root, scene, number, moment, mode=None):
    """Director-authored content for one still, from the route's own plan.

    drama -> task/drama/drama-plan.json (scene/shot/job/timeline subtree)
    dance -> task/storyboard.json (segment + shot + shot order)
    motion_transfer -> master/transfer-plan.json (segment + plan facts)
    galgame -> task/galgame/story-master.json (scene + location + characters)

    Prompt wording, <Picture N> numbering and reference binding location are compiled output:
    adding an action-storyboard Picture must not invalidate an already rendered still.
    Action / pose / character-state / scene / camera changes in the plan do invalidate it.
    """
    mode = mode or "drama"
    if mode == "drama":
        return _drama_plan_part(root, scene, number, moment)
    if mode == "dance":
        return _dance_plan_part(root, scene, number, moment)
    if mode == "motion_transfer":
        return _transfer_plan_part(root, scene, number, moment)
    if mode == "galgame":
        return _galgame_plan_part(root, scene, number, moment)
    return None


def _compact(value):
    """Drop empty/None entries so the packet only carries director-authored facts."""
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            cleaned = _compact(item)
            if cleaned not in (None, "", [], {}):
                out[key] = cleaned
        return out
    if isinstance(value, list):
        return [_compact(v) for v in value if _compact(v) not in (None, "", [], {})]
    if isinstance(value, str):
        return value.strip() or None
    return value


def _still_neighbor(shot):
    if not isinstance(shot, dict):
        return None
    comp = shot.get("composition") if isinstance(shot.get("composition"), dict) else {}
    return _compact({
        "shot_id": shot.get("shot_id") or shot.get("id"),
        "audience_purpose": shot.get("audience_purpose") or shot.get("visual_goal"),
        "shot_size": comp.get("shot_size") or shot.get("size"),
        "visual_hierarchy": comp.get("visual_hierarchy"),
        "cut_in_reason": shot.get("cut_in_reason") or shot.get("cut_reason_in"),
        "cut_out_reason": shot.get("cut_out_reason") or shot.get("cut_reason_out"),
        "edit_relation": shot.get("edit_relation"),
    })


def _still_context(root, project, scene, number, moment="entry"):
    """Director-authored still intent carried into the preview packet (three-layer still design).

    Three layers the director already wrote (or left empty): facts / composition / narrative.
    This only passes structured intent through; it never judges whether the still is beautiful.
    """
    import director_intent
    from knowledge_architecture import shot_look
    root = Path(root)
    plan_path = root / "task/drama/drama-plan.json"
    if project.get("mode") == "drama" and plan_path.is_file():
        try:
            plan = read_json(plan_path)
        except (OSError, ValueError):
            plan = None
        if isinstance(plan, dict):
            p_scene, p_job = _plan_job_context(plan, scene.get("id"))
            if p_scene is not None and p_job is not None:
                shots = [s for s in (p_scene.get("shots") or []) if isinstance(s, dict)]
                by_id = {s.get("shot_id") or s.get("id"): s for s in shots}
                order = [s for s in (p_job.get("shot_refs") or []) if s in by_id]
                if not order and p_job.get("shot_id") in by_id:
                    order = [p_job.get("shot_id")]
                idx = int(number) - 1
                if 0 <= idx < len(order):
                    shot = by_id[order[idx]]
                    thesis = plan.get("directorial_thesis") if isinstance(plan.get("directorial_thesis"), dict) else {}
                    return _compact({
                        "source": "task/drama/drama-plan.json",
                        "shot_id": order[idx],
                        "direction": shot_look(director_intent.explicit_intent("drama", plan),
                                               p_scene.get("scene_id"), order[idx]),
                        "still_design": shot.get("still_design") if isinstance(shot.get("still_design"), dict) else None,
                        "visual_motif": thesis.get("visual_motif"),
                        "scene_art_direction": p_scene.get("art_direction") if isinstance(p_scene.get("art_direction"), dict) else None,
                        "audience_purpose": shot.get("audience_purpose"),
                        "edit": {k: shot.get(k) for k in ("cut_in_reason", "cut_out_reason", "edit_relation") if shot.get(k)},
                        "previous_shot": _still_neighbor(by_id.get(order[idx - 1])) if idx > 0 else None,
                        "next_shot": _still_neighbor(by_id.get(order[idx + 1])) if idx + 1 < len(order) else None,
                    }) or None
    sb_path = root / "task/storyboard.json"
    if sb_path.is_file():
        try:
            sb = read_json(sb_path)
        except (OSError, ValueError):
            sb = None
        if isinstance(sb, dict):
            seg = next((s for s in (sb.get("segments") or []) if isinstance(s, dict)
                        and str(s.get("id") or s.get("segment_id")) == str(scene.get("id"))), None)
            if seg is not None:
                shots = [s for s in (seg.get("shots") or []) if isinstance(s, dict)]
                idx = int(number) - 1
                if 0 <= idx < len(shots):
                    shot = shots[idx]
                    art = None
                    ad_path = root / "task/art-direction.json"
                    if ad_path.is_file():
                        try:
                            loaded = read_json(ad_path)
                            art = loaded if isinstance(loaded, dict) else None
                        except (OSError, ValueError):
                            art = None
                    return _compact({
                        "source": "task/storyboard.json",
                        "shot_id": shot.get("id") or shot.get("shot_id"),
                        "direction": shot_look(director_intent.explicit_intent("dance", art or {}),
                                               seg.get("id"), shot.get("id") or shot.get("shot_id")),
                        "still_design": shot.get("still_design") if isinstance(shot.get("still_design"), dict) else None,
                        "visual_motif": (art or {}).get("visual_motif"),
                        "motifs": (art or {}).get("motifs") if isinstance((art or {}).get("motifs"), list) else None,
                        "audience_purpose": shot.get("visual_goal"),
                        "edit": {k: shot.get(k) for k in ("cut_reason_in", "cut_reason_out") if shot.get(k)},
                        "previous_shot": _still_neighbor(shots[idx - 1]) if idx > 0 else None,
                        "next_shot": _still_neighbor(shots[idx + 1]) if idx + 1 < len(shots) else None,
                    }) or None
    return None


ACTION_REF_TOKEN = re.compile(r"<ActionRef:[^>]*>", re.I)


def _strip_action_ref_clauses(text):
    """Drop only an action-reference usage clause, never arbitrary text on the same line.

    A binding sentence starts with the normalized <ActionRef:...> token (e.g. "<Picture 3> is the
    ordered action-planning reference; ..."), so from that sentence to line end is binding/usage
    metadata. Sentences before it on the same line (e.g. "The character closes her eyes.") are
    visual content and stay in the content fingerprint; a mid-sentence token is also kept.
    """
    kept = []
    for line in str(text or "").splitlines():
        sentences = re.split(r"(?<=[.!?])\s+", line)
        cut = next((i for i, part in enumerate(sentences)
                    if re.match(r"\s*<ActionRef:", part, re.I)), None)
        if cut is not None:
            sentences = sentences[:cut]
        kept.extend(p.strip() for p in sentences if p.strip())
    return " ".join(kept)


def content_fingerprint(root, project, scene, number, moment="entry"):
    """Stable director-content fingerprint for one preview still (P0-E).

    Binds what the still depicts: job/shot/moment, action-moment identity, ratio, the content
    hashes of non-action references, the director-authored plan subtree of the project's route
    (drama-plan / storyboard.json / transfer-plan.json / story-master.json), and the compiled
    prompt fields (normalized so <Picture N> renumbering and action_storyboard usage clauses do
    not count, while real prompt wording changes do). This prevents silently reusing a still
    after the prompt was edited to depict a different eye state, side, camera, pose or lighting.
    """
    root = Path(root).resolve()
    fields, shots = shot_blocks(scene["prompt"])
    if number not in shots:
        raise ValueError(f"{scene['id']}: no Shot {number}")
    refs = ref_paths(root, project, scene)
    payload = {
        "schema": "storyboard-content/v4",
        "job": scene["id"], "shot": int(number), "moment": moment,
        "action_moment": (_action_identity(action_moment_spec(scene, number, moment))
                          if _is_action_moment(moment) else None),
        "ratio": _ratio(project, scene),
        "refs": _stable_refs(refs),
        "native_frames": {k: (scene.get(k), sha(root / scene[k]))
                          for k in ("first_frame", "last_frame") if scene.get(k)},
        "prompt": {
            "shot_source": _strip_action_ref_clauses(_normalize_prompt_refs(shots[number]["source"], refs)),
            "subject_definitions": _strip_action_ref_clauses(
                _normalize_prompt_refs(fields.get("subject_definitions", ""), refs)),
            "retention_analysis": _strip_action_ref_clauses(
                _normalize_prompt_refs(fields.get("retention_analysis", ""), refs)),
        },
    }
    plan_part = _director_content_plan(root, scene, number, moment, project.get("mode"))
    if plan_part is not None:
        payload["plan"] = plan_part
    still_part = _still_context(root, project, scene, number, moment)
    if still_part is not None:
        payload["still_context"] = still_part
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()


def packet(root, project, scene, number, moment="entry"):
    if moment not in ("entry", "hero", "exit") and not _is_action_moment(moment):
        raise ValueError("Unknown preview moment")
    fields, shots = shot_blocks(scene["prompt"])
    if number not in shots:
        raise ValueError(f"{scene['id']}: no Shot {number}")
    action = action_moment_spec(scene, number, moment) if _is_action_moment(moment) else None
    refmap = root / "task/reference-map.json"
    resolution_file = (project.get("reference_resolution") or {}).get("file")
    three_layers = (
        "Author the still in three director layers (think in layers; output one continuous natural-language image "
        "prompt, never layer labels): (1) FACT CONSISTENCY — reference authority, identity, costume, set, props, "
        "pose/blocking, spatial relations and carried continuity (Carries/New); (2) CAMERA COMPOSITION — visual "
        "centre, visual hierarchy and reading order (first read, second read, background), foreground/midground/background depth and "
        "occlusion, sightlines, negative space, geometry (body/cloth/costume lines against set lines), light and "
        "shadow layers, scale reference and silhouette readability; (3) CINEMATIC NARRATIVE — how this frame "
        "connects to the previous/next shot and cut, the declared visual motif if any, emotional shift, scale "
        "progression and climax position. ")
    context_note = (
        "director_plan carries this route's director-authored plan facts for this shot when a plan "
        "file exists (drama-plan scene/shot/job/timeline, dance storyboard segment+shot, transfer-plan "
        "segment, or galgame story-master scene/location/characters); it is the fact authority for this "
        "still. director_still_context carries the director's structured intent: if still_design is present, "
        "follow its facts/composition/narrative (and optional motif) as authored intent and preserve them "
        "in the prompt; if it is absent, derive the three layers yourself from the plan, neighbouring shots "
        "and references. Carry the global Look and this shot group's purpose only. Across media, "
        "match only authorized geometry, direction or timing, never another identity or style. "
        "Use visual_motif and previous_shot/next_shot only to connect this frame to the "
        "edit and motif; never let them override reference authority or add characters/props/sets the "
        "project did not authorize. ")
    if action is not None:
        instruction = (
            f"Director: author the still for action moment {action['id']} ({action.get('purpose')}) of "
            f"Shot {number}: scene_time {action.get('scene_time')}s (job-local {action.get('job_local_time')}s)"
            + (f" — {action['note']}" if action.get("note") else "") + ". "
            + three_layers
            + "Write one continuous static image prompt paragraph as a director-designed still (not a video frame "
            "extraction, not a poster): body mechanics and weight support, grip and weapon direction, contact point "
            "and spacing between subjects, reaction pose, expression and gaze, framing, static camera "
            "position/height/direction, VFX source/layer/occlusion/light response if any. The still must work as a "
            "readable start/state for later H3 motion, not a beautiful endpoint. Use <image1> etc. in original input "
            "order (or <Picture N>, which the compiler converts). Resolve Subject identities in natural language. No "
            "temporal choreography, audio, dialogue, lyrics, camera paths, panel borders, labels or numbering. For a "
            "fast-motion moment, express direction and momentum through body lean, support, cloth/hair inertia, debris "
            "and foreground/background parallax rather than speed lines; if the moment is a Moving Hero peak, keep the "
            "dynamic composition readable around face, contact point or silhouette and state why the camera frames it "
            "this way at this instant. Do not invent identity, costume, set, extra weapons or focal length. "
            + context_note)
    else:
        instruction = (
            "Director: choose the requested instant within this shot (entry=start, hero=one important pose, "
            "exit=end). Read the existing storyboard/plan and reference-map. "
            + three_layers
            + "Write one continuous static image prompt paragraph as a director-designed still (not a video frame "
            "extraction, not a poster): visible pose and relative positions, expression, framing, camera "
            "position/height/direction, and how this still serves the next motion beat. Use <image1> etc. in original "
            "input order (or <Picture N>, which the compiler converts). Resolve Subject identities in natural "
            "language. No temporal choreography, audio, dialogue, lyrics, camera paths or internal labels. If "
            "ambiguous, resolve with the director before rendering. Do not invent identity, costume, set or focal "
            "length. "
            + context_note)
    refs_list = ref_paths(root, project, scene)
    native_frames = {k: {"file": scene[k], "sha256": sha(root / scene[k]),
                         "input_role": f"native_{k}", "model_input": "appended_reference"}
                     for k in ("first_frame", "last_frame") if scene.get(k)}
    action_deps = []
    if action is not None:
        for i, dep in enumerate(action.get("depends_on") or []):
            if not isinstance(dep, dict) or not dep.get("moment_id"):
                continue
            mid = str(dep["moment_id"])
            action_deps.append({
                "moment_id": mid, "inherit": list(dep.get("inherit") or []),
                "input_role": f"dep_{mid}",
                "input_index": len(refs_list) + len(native_frames) + i + 1,
                "model_input": "appended_reference",
            })
        if action_deps:
            instruction += (" Dynamic dependency inputs (upstream action moments): "
                            + "; ".join(f"<image{d['input_index']}> = moment {d['moment_id']}"
                                        + (f" (inherit only: {', '.join(d['inherit'])})"
                                           if d["inherit"] else "")
                                        for d in action_deps) + ".")
    plan_part = _compact(_director_content_plan(root, scene, number, moment, project.get("mode")))
    result = {"purpose": "preview_only", "job": scene["id"], "shot": number, "moment": moment,
              "action_moment": action, "action_dependencies": action_deps,
              "director_plan": plan_part,
              "director_still_context": _still_context(root, project, scene, number, moment),
              "content_fingerprint": content_fingerprint(root, project, scene, number, moment),
              "prompt_sha256": hashlib.sha256(scene["prompt"].encode()).hexdigest(),
              "reference_map_sha256": sha(refmap) if refmap.is_file() else None,
              "reference_resolution_sha256": sha(root / resolution_file) if resolution_file else None,
              "ratio": _ratio(project, scene), "references": refs_list,
              "native_frames": native_frames,
              "subject_definitions": fields.get("subject_definitions", ""),
              "retention_analysis": fields.get("retention_analysis", ""),
              "shot_source": shots[number],
              "instruction": instruction}
    return result


def expected_items(project):
    """Every preview still the current project requires, in editorial order.

    Shots that declare action_previsualization are covered by one still per director-declared
    action moment (ordered by Scene clock); all other shots use one shot-level still.
    """
    rows = []
    for scene in project.get("scenes") or []:
        _, shots = shot_blocks(scene["prompt"])
        for n in sorted(shots):
            acts = action_moments(scene, n)
            if acts:
                for m in acts:
                    moment = ACTION_MOMENT_PREFIX + m["id"]
                    rows.append({"job": scene["id"], "shot": n, "moment": moment,
                                 "key": _key(scene["id"], n, moment), "action_moment": m})
            else:
                rows.append({"job": scene["id"], "shot": n, "moment": None,
                             "key": _key(scene["id"], n), "action_moment": None})
    return rows


def expected_shots(project):
    return [{"job": r["job"], "shot": r["shot"], "key": r["key"]} for r in expected_items(project)]


def compile_image_prompt(text, count):
    """Compile an AI-authored static description; do not infer pose/camera from verbs."""
    text = re.sub(r"<Picture\s+(\d+)>", lambda m: f"<image{int(m.group(1))}>", text, flags=re.I)
    if re.search(r"<\/?(?:Subject\b|Audio\b|Video\b|d(?:\s|>))|\[Shot\s+\d+\]|\b(?:ENTRY|HERO|EXIT)\s*:", text, re.I) or FIELDS.search(text):
        raise ValueError("Unconverted H3/internal structure: supply one static natural-language image description")
    for match in re.finditer(r"<image(\d+)>", text, re.I):
        if not 1 <= int(match.group(1)) <= count:
            raise ValueError(f"Unbound image reference {match.group(0)}")
    text = re.sub(r"<image(\d+)>", lambda m: f"<image{int(m.group(1))}>", text, flags=re.I)
    text = " ".join(text.split())
    if not text:
        raise ValueError("Supply the director's reviewed static image prompt")
    return text


def _dependency_scope_clause(dep_inputs):
    """Compiler-owned reference authority for upstream action-moment inputs.

    The director decides the art; the compiler guarantees every rendered prompt states what each
    dynamic dependency image may and may not contribute, instead of relying on the writer to
    remember the packet instruction.
    """
    if not dep_inputs:
        return ""
    parts = []
    for dep in dep_inputs:
        inherit = [str(x) for x in (dep.get("inherit") or []) if str(x).strip()]
        idx = dep.get("input_index")
        mid = dep.get("moment_id")
        if inherit:
            parts.append(
                f"<image{idx}> is the preceding action-moment still for moment {mid}; inherit only: "
                f"{', '.join(inherit)} from it. Do not copy its framing, camera position, background, "
                "lighting, or any aspect not listed.")
        else:
            parts.append(
                f"<image{idx}> is an ordering-only action-moment reference for moment {mid}; do not copy "
                "its pose, framing, camera position, background, lighting or style.")
    return " Reference scope (binding contract, compiler-applied): " + " ".join(parts)


def safe_id(value):
    if not re.fullmatch(r"[A-Za-z0-9._-]+", value) or value in (".", ".."):
        raise ValueError(f"Unsafe Job id: {value!r}")
    return value


def prepare(root, project, out, jobs, shot, moment="entry"):
    scenes = project.get("scenes") or []
    by_id = {s["id"]: s for s in scenes}
    chosen = jobs or list(by_id)
    if not chosen or len(by_id) != len(scenes) or len(set(chosen)) != len(chosen):
        raise ValueError("Empty or duplicate Job list")
    rows = []
    for jid in chosen:
        scene = by_id[jid]
        numbers = list(shot_blocks(scene["prompt"])[1]) if shot == "all" else [int(shot)]
        for n in numbers:
            if n not in shot_blocks(scene["prompt"])[1]:
                raise ValueError(f"{jid}: no Shot {n}")
            acts = action_moments(scene, n)
            if acts:
                # 复杂动作镜头：每个导演声明的动作节点各出一张真实静帧（不固定张数、不按关键词触发）
                for m in acts:
                    moment = ACTION_MOMENT_PREFIX + m["id"]
                    rows.append((f"{_key(jid, n, moment)}.json", packet(root, project, scene, n, moment)))
            else:
                rows.append((f"{_key(jid, n)}.json", packet(root, project, scene, n, moment)))
    out.mkdir(parents=True, exist_ok=False)
    for name, row in rows:
        (out / name).write_text(json.dumps(row, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raw = "\n\n".join(v for v in (row["subject_definitions"], row["retention_analysis"], row["shot_source"]["source"]) if v)
        (out / name.replace(".json", ".raw.txt")).write_text(raw, encoding="utf-8")
    return rows


def _runtime_standin_info(root, project, ref, substitute):
    """Resolve and verify a preview-only stand-in for a pending runtime reference slot.

    A stand-in must be a real earlier storyboard preview under previews/storyboard,
    with a readable upstream source/preview-run receipt (Job + selected image hash).
    Exact start/end use requires an entry/exit preview; a hero or action-moment still
    is accepted only when the project explicitly authorizes approximate stand-ins,
    and the substitution receipt records approximate=true (never a real video frame).
    """
    root = Path(root).resolve()
    src = Path(substitute).resolve()
    if not src.is_file():
        raise ValueError(f"{ref.get('source_job')}: runtime preview stand-in missing: {src}")
    if not src.is_relative_to((root / "previews" / "storyboard").resolve()):
        raise ValueError("runtime preview stand-in must be an earlier storyboard preview under previews/storyboard")
    source_path, run_path = src.parent / "source.json", src.parent / "preview-run.json"
    if not source_path.is_file() or not run_path.is_file():
        raise ValueError(f"runtime preview stand-in {src.name} has no upstream preview receipt "
                         "(source.json + preview-run.json)")
    try:
        upstream = read_json(source_path)
        run = read_json(run_path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"runtime preview stand-in receipt unreadable: {exc}") from exc
    source_job = ref.get("source_job")
    if str(upstream.get("job")) != str(source_job):
        raise ValueError(f"runtime preview stand-in comes from Job {upstream.get('job')!r}, "
                         f"expected {source_job!r}")
    if run.get("purpose") != "preview_only":
        raise ValueError("runtime preview stand-in receipt is not preview_only")
    images = run.get("images") or []
    chosen = (run.get("selected_candidate") or {}).get("file") if isinstance(run.get("selected_candidate"), dict) else None
    chosen = chosen or (images[0].get("file") if images else None)
    if not chosen or src.name != Path(chosen).name:
        raise ValueError(f"runtime preview stand-in {src.name} is not the upstream receipt's selected image")
    row = next((i for i in images if isinstance(i, dict) and i.get("file") == chosen), None)
    actual = sha(src)
    if row is None or row.get("sha256") != actual:
        raise ValueError("runtime preview stand-in hash does not match its upstream preview receipt")
    mode = (ref.get("capture") or {}).get("mode") or "end"
    expected_moment = "entry" if mode == "start" else "exit"
    upstream_moment = str(upstream.get("moment") or "entry")
    exact = upstream_moment == expected_moment
    if not exact:
        allow = bool((((project.get("storyboard_preview") or {}).get("allow_approximate_runtime_standin")) is True))
        if not allow:
            raise ValueError(
                f"runtime slot <Picture {ref['slot']}> capture={mode} needs a {expected_moment} preview "
                f"from {source_job}, but the stand-in is a {upstream_moment} still; a hero/action preview "
                "is not a start/end frame. Render an entry/exit still or set "
                "storyboard_preview.allow_approximate_runtime_standin=true for an explicit approximate stand-in")
    try:
        rel = src.relative_to(root).as_posix()
    except ValueError:
        rel = str(src)
    return {"slot": ref["slot"], "source_job": source_job, "capture": ref.get("capture"),
            "file": rel, "sha256": actual, "purpose": "preview_only_runtime_standin",
            "upstream_moment": upstream_moment, "approximate": not exact}


def _action_dependency_info(root, scene_id, shot, dep, substitute):
    """Verify an upstream action-moment still used as a dynamic reference input (same Job + Shot + Moment)."""
    root = Path(root).resolve()
    src = Path(substitute).resolve()
    mid = str(dep.get("moment_id"))
    if not src.is_file():
        raise ValueError(f"{scene_id}: dependency image for action moment {mid} is missing: {src}")
    if not src.is_relative_to((root / "previews" / "storyboard").resolve()):
        raise ValueError(f"{scene_id}: dependency image for action moment {mid} must be a storyboard preview")
    source_path, run_path = src.parent / "source.json", src.parent / "preview-run.json"
    if not source_path.is_file() or not run_path.is_file():
        raise ValueError(f"{scene_id}: dependency image for action moment {mid} has no upstream preview receipt")
    try:
        upstream = read_json(source_path)
        run = read_json(run_path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"{scene_id}: dependency image receipt unreadable: {exc}") from exc
    expected_moment = ACTION_MOMENT_PREFIX + mid
    if (str(upstream.get("job")) != str(scene_id) or int(upstream.get("shot") or 1) != int(shot)
            or str(upstream.get("moment") or "") != expected_moment):
        raise ValueError(
            f"{scene_id}: dependency image {src.name} belongs to "
            f"{upstream.get('job')}/shot {upstream.get('shot')}/{upstream.get('moment')}, "
            f"expected {scene_id}/shot {shot}/{expected_moment} (Job + Shot + Moment identity required)")
    if run.get("purpose") != "preview_only" or not run.get("images"):
        raise ValueError("dependency image receipt is not a valid preview_only run")
    images = run.get("images") or []
    chosen = (run.get("selected_candidate") or {}).get("file") if isinstance(run.get("selected_candidate"), dict) else None
    chosen = chosen or images[0].get("file")
    if src.name != Path(chosen).name:
        raise ValueError(f"dependency image {src.name} is not the upstream receipt's selected candidate")
    row = next((i for i in images if isinstance(i, dict) and i.get("file") == chosen), None)
    actual = sha(src)
    if row is None or row.get("sha256") != actual:
        raise ValueError("dependency image hash does not match its upstream preview receipt")
    try:
        rel = src.relative_to(root).as_posix()
    except ValueError:
        rel = str(src)
    return {"moment_id": mid, "inherit": list(dep.get("inherit") or []),
            "input_role": str(dep.get("input_role") or f"dep_{mid}"), "file": rel,
            "sha256": actual, "purpose": "preview_only_action_dependency",
            "upstream_job": str(upstream.get("job")), "upstream_shot": int(upstream.get("shot") or 1),
            "upstream_moment": expected_moment}


def render(root, project, path, prompt_path, out, base=None, seed=336, ratio=None,
           runtime_preview=None, image_engine=None, selected_candidate=None, dependency_images=None,
           count=None):
    saved = read_json(path)
    scene = next(s for s in project["scenes"] if s["id"] == saved["job"])
    current = packet(root, project, scene, saved["shot"], saved.get("moment", "entry"))
    if current != saved:
        raise ValueError("Preview source changed; rebuild/prepare and re-review")
    native = []
    for kind, meta in (current.get("native_frames") or {}).items():
        p = Path(root) / str(meta.get("file") or "")
        if not p.is_file() or sha(p) != meta.get("sha256"):
            raise ValueError(f"{scene['id']}: native {kind} frame missing or changed: {meta.get('file')}")
        native.append({"kind": kind, "file": str(meta["file"]), "sha256": meta["sha256"],
                       "input_role": str(meta.get("input_role") or f"native_{kind}")})
    dep_inputs = []
    for dep in current.get("action_dependencies") or []:
        mid = str(dep.get("moment_id"))
        substitute = ((dependency_images or {}).get(mid)
                      or (dependency_images or {}).get(dep.get("input_role")))
        if not substitute:
            raise ValueError(
                f"{scene['id']} shot {saved['shot']} action moment "
                f"{str(saved.get('moment'))[len(ACTION_MOMENT_PREFIX):]} depends on {mid}; "
                f"render that upstream moment first or pass --dependency-image {mid}=PATH")
        dep_inputs.append(_action_dependency_info(root, scene["id"], saved["shot"], dep, substitute))
    for i, dep in enumerate(dep_inputs):
        dep["input_index"] = len(current["references"]) + len(native) + i + 1
    prompt = compile_image_prompt(prompt_path.read_text(encoding="utf-8-sig"),
                                  len(current["references"]) + len(native) + len(dep_inputs))
    prompt += _dependency_scope_clause(dep_inputs)
    ratio = ratio or current["ratio"]
    if ratio not in RATIOS:
        raise ValueError("Specify the intended image aspect ratio explicitly")
    if seed < 0:
        raise ValueError("Use a fixed nonnegative preview seed")
    if count is not None and (not isinstance(count, int) or not 1 <= count <= 8):
        raise ValueError("--count must be 1..8")
    backend = iea.resolve_backend(project, image_engine)
    out.mkdir(parents=True, exist_ok=False)
    (out / "source.json").write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "image-prompt.txt").write_text(prompt, encoding="utf-8")
    substitutions = []
    staged_refs = []
    with tempfile.TemporaryDirectory(prefix="h3-preview-") as temp:
        for ref in current["references"]:
            if ref.get("status") == "preview_pending":
                source_job = ref.get("source_job")
                mode = (ref.get("capture") or {}).get("mode") or "end"
                substitute = ((runtime_preview or {}).get((source_job, mode))
                              or (runtime_preview or {}).get(source_job))
                if not substitute:
                    raise ValueError(
                        f"{scene['id']}: runtime slot <Picture {ref['slot']}> needs preview-only stand-in "
                        f"from {source_job}; supply --runtime-preview {source_job}=PATH or render-all in Job order")
                info = _runtime_standin_info(root, project, ref, substitute)
                expected_sha, src = info["sha256"], Path(substitute).resolve()
                substitutions.append(info)
            else:
                src, expected_sha = root / ref["file"], ref["sha256"]
            dst = Path(temp) / f"preview_{uuid.uuid4().hex}_{ref['slot']}{src.suffix.lower()}"
            shutil.copyfile(src, dst)
            if sha(dst) != expected_sha:
                raise ValueError("Reference changed while staging")
            staged_refs.append({"slot": ref["slot"], "file": dst})
        native_inputs = []
        for i, meta in enumerate(native):
            src = root / meta["file"]
            dst = Path(temp) / f"preview_native_{uuid.uuid4().hex}_{i}{src.suffix.lower()}"
            shutil.copyfile(src, dst)
            if sha(dst) != meta["sha256"]:
                raise ValueError(f"Native {meta['kind']} frame changed while staging")
            staged_refs.append({"slot": meta["input_role"], "file": dst})
            native_inputs.append({"kind": meta["kind"], "file": meta["file"],
                                  "sha256": meta["sha256"], "input_role": meta["input_role"],
                                  "input_index": len(current["references"]) + i + 1})
        for i, dep in enumerate(dep_inputs):
            src = root / dep["file"]
            dst = Path(temp) / f"preview_dep_{uuid.uuid4().hex}_{i}{src.suffix.lower()}"
            shutil.copyfile(src, dst)
            if sha(dst) != dep["sha256"]:
                raise ValueError(f"Dependency image for {dep['moment_id']} changed while staging")
            staged_refs.append({"slot": dep["input_role"], "file": dst})
            dep["input_index"] = len(current["references"]) + len(native) + i + 1
        workflow_out = out / "image-workflow.api.json"
        preview_kwargs = dict(prompt_file=out / "image-prompt.txt", out_dir=out,
                              references=staged_refs, seed=seed, aspect_ratio=RATIOS[ratio],
                              workflow_out=workflow_out, base=base)
        if count and count > 1:
            preview_kwargs["count"] = count
        iea.render_preview(backend, **preview_kwargs)
    images = [{"file": p.name, "sha256": sha(p)} for p in sorted(out.iterdir())
              if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and p.stat().st_size]
    if not images:
        raise ValueError("No nonempty image output")
    for item in images:
        w, h = image_size(out / item["file"])
        if min(w, h) < MIN_PREVIEW_SIDE:
            raise ValueError(f"Preview image too small ({w}x{h}); placeholder output is not a storyboard still")
    if selected_candidate is None:
        if len(images) != 1:
            workflow = workflow_out if workflow_out.is_file() else out / "render-request.json"
            (out / "preview-run.json").write_text(json.dumps({"purpose": "preview_only", "seed": seed,
                "aspect_ratio": ratio, "engine": backend["engine"],
                "implementation_id": backend["implementation_id"],
                "workflow_sha256": sha(workflow) if workflow.is_file() else None,
                "image_prompt_sha256": sha(out / "image-prompt.txt"),
                "still_prompt_sha256": sha(prompt_path),
                "runtime_preview_substitutions": substitutions,
                "native_frame_inputs": native_inputs,
                "action_dependency_inputs": dep_inputs,
                "selected_candidate": None,
                "images": images}, indent=2), encoding="utf-8")
            raise ValueError(f"{len(images)} candidate images produced; select one explicitly with "
                             "--select N (do not silently take the first output)")
        chosen_index, policy = 0, "single_output"
    else:
        if not isinstance(selected_candidate, int) or not 1 <= selected_candidate <= len(images):
            raise ValueError(f"--select must be 1..{len(images)}")
        chosen_index, policy = selected_candidate - 1, "explicit_index"
    chosen = images[chosen_index]
    workflow = workflow_out if workflow_out.is_file() else out / "render-request.json"
    (out / "preview-run.json").write_text(json.dumps({"purpose": "preview_only", "seed": seed,
        "aspect_ratio": ratio,
        "engine": backend["engine"],
        "implementation_id": backend["implementation_id"],
        "workflow_sha256": sha(workflow) if workflow.is_file() else None,
        "image_prompt_sha256": sha(out / "image-prompt.txt"),
        "still_prompt_sha256": sha(prompt_path),
        "runtime_preview_substitutions": substitutions,
        "native_frame_inputs": native_inputs,
        "action_dependency_inputs": dep_inputs,
        "selected_candidate": {"file": chosen["file"], "sha256": chosen["sha256"],
                               "index": chosen_index + 1, "candidates": len(images), "policy": policy},
        "images": images}, indent=2), encoding="utf-8")


def _packets_in_order(draft):
    project_packets = []
    for path in sorted(Path(draft).glob("*.json")):
        doc = read_json(path)
        if doc.get("purpose") != "preview_only" or "job" not in doc or "shot" not in doc:
            continue
        project_packets.append((path, doc))
    return project_packets


def _packet_sort_key(item, order, by_id):
    doc = item[1]
    mom = doc.get("moment") or "entry"
    rank = 0
    if _is_action_moment(mom):
        scene = by_id.get(doc["job"]) or {}
        try:
            ids = [m["id"] for m in action_moments(scene, doc["shot"])]
        except (ValueError, TypeError):
            ids = []
        mid = str(mom)[len(ACTION_MOMENT_PREFIX):]
        rank = 1 + (ids.index(mid) if mid in ids else 10**6)
    return (order.get(doc["job"], 10**9), int(doc["shot"]), rank)


def _reselect_candidate(child, selected_candidate=None):
    """Choose among already rendered candidates without re-running generation."""
    run_path = child / "preview-run.json"
    run = read_json(run_path)
    images = run.get("images") or []
    if not images:
        raise ValueError(f"{child.name}: preview-run has no candidate images")
    current = run.get("selected_candidate") if isinstance(run.get("selected_candidate"), dict) else {}
    if selected_candidate is None:
        chosen_name = current.get("file")
        if not chosen_name:
            if len(images) != 1:
                raise ValueError(f"{child.name}: {len(images)} candidates were rendered without a selection; "
                                 "pass --select STEM=N with --resume to choose one")
            chosen_name = images[0]["file"]
        idx = next((i for i, row in enumerate(images) if row.get("file") == chosen_name), None)
        if idx is None:
            raise ValueError(f"{child.name}: recorded selected candidate is not in images")
        chosen = images[idx]
    else:
        if not isinstance(selected_candidate, int) or not 1 <= selected_candidate <= len(images):
            raise ValueError(f"{child.name}: --select must be 1..{len(images)}")
        idx = selected_candidate - 1
        chosen = images[idx]
        run["selected_candidate"] = {"file": chosen["file"], "sha256": chosen["sha256"],
                                     "index": idx + 1, "candidates": len(images), "policy": "explicit_index"}
        run_path.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    image = child / chosen["file"]
    if not image.is_file() or sha(image) != chosen.get("sha256"):
        raise ValueError(f"{child.name}: candidate image missing or hash mismatch")
    return image


def render_all(root, project, draft, out, base=None, seed=336, prompt_dir=None,
               image_engine=None, selections=None, resume=False, count=None):
    draft = Path(draft).resolve()
    prompt_dir = Path(prompt_dir).resolve() if prompt_dir else draft
    packets = _packets_in_order(draft)
    if not packets:
        raise ValueError("No preview packets found in --draft")
    order = {s["id"]: i for i, s in enumerate(project.get("scenes") or [])}
    by_id = {s["id"]: s for s in project.get("scenes") or []}
    packets.sort(key=lambda item: _packet_sort_key(item, order, by_id))
    missing = [p for p, _ in packets if not (prompt_dir / (p.stem + ".txt")).is_file()]
    if missing:
        raise ValueError("Missing still prompts (write one static image paragraph per packet): "
                         + ", ".join(p.stem + ".txt" for p in missing))
    out = Path(out).resolve()
    if out.exists() and not resume:
        raise FileExistsError(out)
    out.mkdir(parents=True, exist_ok=True)
    seen_jobs = set()
    for path, doc in packets:
        for ref in doc.get("references") or []:
            if ref.get("status") == "preview_pending":
                source_job = ref.get("source_job")
                if source_job not in seen_jobs and source_job != doc["job"]:
                    raise ValueError(f"{path.stem}: pending runtime slot needs preview from {source_job}; "
                                     "include that earlier Job in this render-all or render it first")
        seen_jobs.add(doc["job"])
    runtime_map = {}
    moment_images = {}
    rendered = []
    approx_ok = ((project.get("storyboard_preview") or {}).get("allow_approximate_runtime_standin") is True)
    for path, doc in packets:
        child = out / path.stem
        selected = (selections.get(path.stem) if isinstance(selections, dict)
                    else selections if isinstance(selections, int) else None)
        dep_map = {}
        for dep in doc.get("action_dependencies") or []:
            key = (doc["job"], doc["shot"], str(dep.get("moment_id")))
            if key not in moment_images:
                raise ValueError(
                    f"{path.stem}: action moment depends on {dep.get('moment_id')} of {doc['job']} shot "
                    f"{doc['shot']}, but that upstream moment has not been rendered in this run")
            dep_map[str(dep.get("moment_id"))] = moment_images[key]
        reused = False
        if resume and child.is_dir() and (child / "source.json").is_file() and (child / "preview-run.json").is_file():
            if read_json(child / "source.json") != doc:
                raise ValueError(f"{path.stem}: existing preview source differs from the current packet; "
                                 "cannot resume without re-rendering")
            existing = read_json(child / "preview-run.json")
            prompt_sha = sha(prompt_dir / (path.stem + ".txt"))
            if existing.get("still_prompt_sha256") and existing["still_prompt_sha256"] != prompt_sha:
                raise ValueError(f"{path.stem}: still prompt changed after the existing render; "
                                 "remove that preview folder or render to a new --out-dir")
            dep_now = {mid: sha(Path(p)) for mid, p in dep_map.items()}
            dep_old = {str(d.get("moment_id")): d.get("sha256")
                       for d in existing.get("action_dependency_inputs") or [] if isinstance(d, dict)}
            if dep_now != dep_old:
                # Upstream candidate/state changed → invalidate only this dependent node, keep its
                # old render under _superseded for audit, and re-render it with the new input.
                sup_root = out / "_superseded"
                sup_root.mkdir(parents=True, exist_ok=True)
                n = 1
                while (sup_root / f"{path.stem}-{n}").exists():
                    n += 1
                child.rename(sup_root / f"{path.stem}-{n}")
            else:
                if selected is not None:
                    image = _reselect_candidate(child, selected)
                else:
                    image = _reselect_candidate(child, None)
                reused = True
        if not reused:
            if child.exists():
                raise FileExistsError(child)
            render(root, project, path, prompt_dir / (path.stem + ".txt"), child, base, seed,
                   runtime_preview=runtime_map, image_engine=image_engine,
                   selected_candidate=selected, dependency_images=dep_map, count=count)
            run = read_json(child / "preview-run.json")
            chosen = (run.get("selected_candidate") or {}).get("file") or run["images"][0]["file"]
            image = child / chosen
        job = doc["job"]
        moment = doc.get("moment") or "entry"
        if _is_action_moment(moment):
            moment_images[(job, int(doc["shot"]), str(moment)[len(ACTION_MOMENT_PREFIX):])] = image
        # Only a real entry/exit still stands in for start/end. A hero or action still is
        # never silently promoted: it is mapped only under explicit director authorization
        # and the substitution receipt then records approximate=true.
        if moment == "entry":
            runtime_map.setdefault((job, "start"), image)
        elif moment == "exit":
            runtime_map[(job, "end")] = image
        if approx_ok:
            runtime_map.setdefault((job, "start"), image)
            runtime_map[(job, "end")] = image
            runtime_map[job] = image
        elif moment in ("entry", "exit"):
            runtime_map[job] = image
        rendered.append(image)
    return rendered


def _paste_grid(paths, target, columns):
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise SystemExit("多格拼版需要 Pillow。请在当前 Python 环境安装 Pillow。") from exc
    if not paths or columns < 1 or columns > len(paths):
        raise ValueError("列数应介于 1 和图片数之间")
    with Image.open(paths[0]) as first:
        width, height = ImageOps.exif_transpose(first).size
    rows = (len(paths) + columns - 1) // columns
    scale = min(1, 4096 / max(width * columns, height * rows))
    w, h = max(1, int(width * scale)), max(1, int(height * scale))
    board = Image.new("RGB", (columns * w, rows * h), "#161b22")
    for i, path in enumerate(paths):
        with Image.open(path) as image:
            tile = ImageOps.exif_transpose(image).convert("RGB")
            tile.thumbnail((w, h), Image.Resampling.LANCZOS)
            board.paste(tile, (i % columns * w + (w - tile.width) // 2, i // columns * h + (h - tile.height) // 2))
    target.parent.mkdir(parents=True, exist_ok=True)
    board.save(target)
    return target


def grid(paths, out, columns):
    """Compose approved stills in editorial order without changing source pixels on disk."""
    out.mkdir(parents=True, exist_ok=False)
    _paste_grid(paths, out / "storyboard.png", columns)
    return out / "storyboard.png"


def _preview_path(root, value):
    if not isinstance(value, str) or not value:
        raise ValueError("empty preview file path")
    path = (root / value).resolve()
    preview_root = (root / "previews" / "storyboard").resolve()
    if not path.is_relative_to(preview_root):
        raise ValueError("preview image must live under previews/storyboard")
    return path


def validate_manifest(root, doc, project=None, require_review=False):
    root = Path(root).resolve()
    issues = []

    def add(code, reason):
        issues.append({"code": code, "reason": reason})

    if not isinstance(doc, dict):
        return [{"code": "E_STORYBOARD_PREVIEW_INVALID", "reason": "manifest is not a JSON object"}]
    if project is None:
        try:
            project = read_json(root / "project.json")
        except (OSError, ValueError) as exc:
            return [{"code": "E_STORYBOARD_PREVIEW_INVALID", "reason": f"cannot read project.json: {exc}"}]
    if doc.get("purpose") != "preview_only":
        add("E_STORYBOARD_PREVIEW_INVALID", "manifest purpose must be preview_only")
    if doc.get("mode") != project.get("mode"):
        add("E_STORYBOARD_PREVIEW_INVALID", f"manifest mode {doc.get('mode')!r} does not match project mode")
    # v1 manifests (no content fingerprints) stay readable for facts, but cannot cover action
    # moments or prove director content; v2 separates content staleness from config staleness.
    legacy = str(doc.get("schema_version") or "") != "storyboard-preview/v2"
    try:
        current_project_sha = sha(root / "project.json")
    except OSError as exc:
        add("E_STORYBOARD_PREVIEW_INVALID", f"cannot hash project.json: {exc}")
        current_project_sha = None
    if current_project_sha and doc.get("project_sha256") != current_project_sha:
        add("E_STORYBOARD_PREVIEW_STALE",
            "project.json execution config changed after storyboard preview; re-run pack "
            "(unchanged stills are reused) and approve")
    try:
        expected_all = expected_items(project)
    except (ValueError, KeyError, TypeError) as exc:
        add("E_STORYBOARD_PREVIEW_INVALID", f"cannot enumerate expected shots: {exc}")
        expected_all = []
    scenes_by_id = {s["id"]: s for s in project.get("scenes") or []}
    if legacy:
        expected_keys = [_key(r["job"], r["shot"]) for r in expected_all if r["action_moment"] is None]
        if any(r["action_moment"] is not None for r in expected_all):
            add("E_STORYBOARD_PREVIEW_COVERAGE",
                "action previsualization is declared; legacy storyboard-preview/v1 cannot cover action moments — "
                "re-prepare/render-all/pack")
    else:
        expected_keys = [r["key"] for r in expected_all]
    shots = doc.get("shots")
    if not isinstance(shots, list):
        add("E_STORYBOARD_PREVIEW_INVALID", "manifest shots must be a list")
        shots = []
    found = []
    rows_by_key = {}
    for item in shots:
        if not isinstance(item, dict):
            add("E_STORYBOARD_PREVIEW_INVALID", "shot entry is not an object")
            continue
        try:
            key = _key(item.get("job"), item.get("shot"), item.get("moment"))
        except (ValueError, TypeError) as exc:
            add("E_STORYBOARD_PREVIEW_INVALID", f"invalid shot key: {exc}")
            continue
        if key in found:
            add("E_STORYBOARD_PREVIEW_COVERAGE", f"duplicate shot {key}")
        found.append(key)
        rows_by_key[key] = item
        try:
            image = _preview_path(root, item.get("image"))
        except (ValueError, OSError) as exc:
            add("E_STORYBOARD_PREVIEW_IMAGE", f"{key}: {exc}")
            continue
        if not image.is_file():
            add("E_STORYBOARD_PREVIEW_IMAGE", f"{key}: image missing: {item.get('image')}")
            continue
        try:
            if sha(image) != item.get("sha256"):
                add("E_STORYBOARD_PREVIEW_IMAGE", f"{key}: image hash mismatch")
            w, h = image_size(image)
            if min(w, h) < MIN_PREVIEW_SIDE:
                add("E_STORYBOARD_PREVIEW_IMAGE", f"{key}: image too small ({w}x{h}); placeholder is not a still")
        except (OSError, ValueError) as exc:
            add("E_STORYBOARD_PREVIEW_IMAGE", f"{key}: {exc}")
        for sub in item.get("runtime_preview_substitutions") or []:
            if not isinstance(sub, dict):
                add("E_STORYBOARD_PREVIEW_IMAGE", f"{key}: invalid runtime preview substitution")
                continue
            try:
                sub_path = _preview_path(root, sub.get("file"))
            except (ValueError, OSError) as exc:
                add("E_STORYBOARD_PREVIEW_IMAGE", f"{key}: runtime preview stand-in: {exc}")
                continue
            if not sub_path.is_file() or sha(sub_path) != sub.get("sha256"):
                add("E_STORYBOARD_PREVIEW_IMAGE",
                    f"{key}: runtime preview stand-in missing or hash mismatch: {sub.get('file')}")
        if not legacy:
            # 内容变化（动作/姿态/人物状态/场景/机位/身份参考内容）→ 该镜预演图失效；
            # 仅参考编号、绑定位置或正文措辞变化不算内容变化（P0-E）。
            scene = scenes_by_id.get(item.get("job"))
            if scene is None:
                add("E_STORYBOARD_PREVIEW_COVERAGE", f"{key}: unknown Job {item.get('job')!r}")
            else:
                moment = item.get("moment") or "entry"
                try:
                    current_fp = content_fingerprint(root, project, scene, int(item.get("shot")), moment)
                except (ValueError, KeyError, TypeError) as exc:
                    add("E_STORYBOARD_PREVIEW_CONTENT_STALE",
                        f"{key}: director content cannot be resolved against current project ({exc}); re-prepare")
                else:
                    if item.get("content_fingerprint") != current_fp:
                        add("E_STORYBOARD_PREVIEW_CONTENT_STALE",
                            f"{key}: director content changed (action / pose / character state / scene / camera / "
                            "reference image); re-prepare and re-render this shot")
    missing = [k for k in expected_keys if k not in found]
    extra = [k for k in found if k not in expected_keys]
    if missing or extra:
        add("E_STORYBOARD_PREVIEW_COVERAGE",
            f"shot coverage mismatch; missing={missing[:8]} extra={extra[:8]}")
    pages = doc.get("pages")
    if not isinstance(pages, list) or not pages:
        add("E_STORYBOARD_PREVIEW_PAGES", "manifest pages must be a nonempty list")
        pages = []
    page_order = []
    for item in pages:
        if not isinstance(item, dict):
            add("E_STORYBOARD_PREVIEW_PAGES", "page entry is not an object")
            continue
        try:
            page = _preview_path(root, item.get("file"))
        except (ValueError, OSError) as exc:
            add("E_STORYBOARD_PREVIEW_PAGES", str(exc))
            continue
        if not page.is_file():
            add("E_STORYBOARD_PREVIEW_PAGES", f"page missing: {item.get('file')}")
            continue
        try:
            if sha(page) != item.get("sha256"):
                add("E_STORYBOARD_PREVIEW_PAGES", f"page hash mismatch: {item.get('file')}")
            w, h = image_size(page)
            if min(w, h) < MIN_PREVIEW_SIDE:
                add("E_STORYBOARD_PREVIEW_PAGES", f"page too small ({w}x{h}): {item.get('file')}")
        except (OSError, ValueError) as exc:
            add("E_STORYBOARD_PREVIEW_PAGES", f"{item.get('file')}: {exc}")
        page_shots = item.get("shots")
        if not isinstance(page_shots, list) or not page_shots:
            add("E_STORYBOARD_PREVIEW_PAGES", f"page declares no shots: {item.get('file')}")
        else:
            page_order.extend(str(s) for s in page_shots)
    if pages and page_order != expected_keys:
        add("E_STORYBOARD_PREVIEW_PAGES",
            "grid pages must list every expected shot exactly once in editorial order")
    if not legacy:
        expected_by_key = {r["key"]: r for r in expected_all}
        for key, row in rows_by_key.items():
            # Reconcile against the current plan, not just the recorded list: a missing dependency
            # record must be caught as well as a stale hash.
            exp = expected_by_key.get(key) or {}
            am = exp.get("action_moment") or {}
            want_deps = {str(d.get("moment_id")): list(d.get("inherit") or [])
                         for d in (am.get("depends_on") or []) if isinstance(d, dict) and d.get("moment_id")}
            dep_list = row.get("action_dependency_inputs") or []
            dep_list = [d for d in dep_list if isinstance(d, dict)]
            have_deps = [str(d.get("moment_id")) for d in dep_list]
            missing_dep = sorted(set(want_deps) - set(have_deps))
            extra_dep = sorted(set(have_deps) - set(want_deps))
            dup_dep = sorted({m for m in have_deps if have_deps.count(m) > 1})
            if missing_dep or extra_dep or dup_dep:
                add("E_STORYBOARD_PREVIEW_ACTION",
                    f"{key}: action dependency records do not match the plan "
                    f"(missing={missing_dep} extra={extra_dep} duplicate={dup_dep}); re-render/pack")
            for dep in dep_list:
                mid = str(dep.get("moment_id"))
                if mid in want_deps and list(dep.get("inherit") or []) != want_deps[mid]:
                    add("E_STORYBOARD_PREVIEW_ACTION",
                        f"{key}: action dependency {mid} inherit={dep.get('inherit')!r} does not match "
                        f"plan inherit={want_deps[mid]!r}")
                up_key = _key(row.get("job"), row.get("shot"), ACTION_MOMENT_PREFIX + mid)
                up = rows_by_key.get(up_key)
                if up is None or up.get("sha256") != dep.get("sha256"):
                    add("E_STORYBOARD_PREVIEW_ACTION",
                        f"{key}: action dependency {mid} no longer matches the packed upstream still — "
                        "re-render dependent moments after an upstream change")
        _validate_action_montages(root, doc, expected_all, rows_by_key, add)
    if require_review:
        review = doc.get("review")
        if not isinstance(review, dict):
            add("E_STORYBOARD_PREVIEW_NOT_APPROVED",
                "missing review receipt: ask the user to check the local grid pages, then record their confirmation with approve")
        else:
            if review.get("status") != "PASS":
                add("E_STORYBOARD_PREVIEW_NOT_APPROVED",
                    f"storyboard review status is {review.get('status')!r}, not PASS")
            if review.get("reviewer") not in ("user", "ai"):
                add("E_STORYBOARD_PREVIEW_NOT_APPROVED", "请按当前用户确认或明确授权的 AI 审核重新签发")
            authorization = review.get("ai_image_authorization")
            if review.get("reviewer") == "ai" and not (isinstance(authorization, str) and authorization.strip()):
                add("E_STORYBOARD_PREVIEW_NOT_APPROVED", "AI 读图缺少用户授权范围")
            for field in ("reviewer", "notes", "at"):
                value = review.get(field)
                if not isinstance(value, str) or not value.strip():
                    add("E_STORYBOARD_PREVIEW_NOT_APPROVED", f"storyboard review {field} is empty")
    return issues


def approved_errors(root):
    root = Path(root).resolve()
    path = root / APPROVED_PATH
    if not path.is_file():
        return [{"code": "E_STORYBOARD_PREVIEW_MISSING",
                 "reason": "drama build/generate requires task/storyboard-preview.json; "
                           "prepare/render-all/pack the real image storyboard, obtain user confirmation of the local grids, then approve"}]
    if not path.resolve().is_relative_to(root):
        return [{"code": "E_STORYBOARD_PREVIEW_INVALID", "reason": "storyboard receipt escapes project"}]
    try:
        doc = read_json(path)
    except (OSError, ValueError) as exc:
        return [{"code": "E_STORYBOARD_PREVIEW_INVALID", "reason": f"cannot read storyboard receipt: {exc}"}]
    return validate_manifest(root, doc, require_review=True)


def _validate_action_montages(root, doc, expected_all, rows_by_key, add):
    """P0-B: pure-image action montage(s) per Shot that declares action moments.

    A Shot may declare more than MAX_ACTION_PANELS moments: pack emits consecutive montages
    (part 1..N, each 1..MAX_ACTION_PANELS panels) following Scene-clock order; together their
    moments must equal the current plan exactly.
    """
    groups = {}
    for r in expected_all:
        if r["action_moment"] is not None:
            groups.setdefault((r["job"], int(r["shot"])), []).append(r)
    montages = doc.get("action_montages")
    if not groups:
        if montages not in (None, []):
            add("E_STORYBOARD_PREVIEW_ACTION",
                "action_montages present but the current project declares no action previsualization")
        return
    if not isinstance(montages, list):
        add("E_STORYBOARD_PREVIEW_ACTION",
            "manifest action_montages must be a list when action previsualization is declared")
        montages = []
    parts_by_group = {}
    seen_files = {}
    for mg in montages:
        if not isinstance(mg, dict):
            add("E_STORYBOARD_PREVIEW_ACTION", "action montage entry is not an object")
            continue
        try:
            gkey = (str(mg.get("job")), int(mg.get("shot")))
        except (TypeError, ValueError):
            add("E_STORYBOARD_PREVIEW_ACTION",
                f"action montage has invalid job/shot: {mg.get('job')!r}/{mg.get('shot')!r}")
            continue
        tag = _key(gkey[0], gkey[1])
        try:
            part = int(mg.get("part", 1))
        except (TypeError, ValueError):
            part = 0
        if part < 1:
            add("E_STORYBOARD_PREVIEW_ACTION", f"{tag}: action montage part must be a positive integer")
            continue
        parts_by_group.setdefault(gkey, []).append(mg)
        expected = groups.get(gkey)
        if not expected:
            add("E_STORYBOARD_PREVIEW_ACTION", f"{tag}: action montage declared for a shot without action moments")
            continue
        file_key = mg.get("file")
        if file_key in seen_files:
            add("E_STORYBOARD_PREVIEW_ACTION", f"{tag}: action montage file reused across entries: {file_key}")
        seen_files[file_key] = gkey
        try:
            plate = _preview_path(root, mg.get("file"))
        except (ValueError, OSError) as exc:
            add("E_STORYBOARD_PREVIEW_ACTION", f"{tag}: {exc}")
            continue
        if not plate.is_file():
            add("E_STORYBOARD_PREVIEW_ACTION", f"{tag}: action montage file missing: {mg.get('file')}")
        else:
            try:
                if sha(plate) != mg.get("sha256"):
                    add("E_STORYBOARD_PREVIEW_ACTION", f"{tag}: action montage hash mismatch")
                w, h = image_size(plate)
                if min(w, h) < MIN_PREVIEW_SIDE:
                    add("E_STORYBOARD_PREVIEW_ACTION", f"{tag}: action montage too small ({w}x{h})")
            except (OSError, ValueError) as exc:
                add("E_STORYBOARD_PREVIEW_ACTION", f"{tag}: {exc}")
        moments = mg.get("moments")
        if not isinstance(moments, list) or not moments:
            add("E_STORYBOARD_PREVIEW_ACTION", f"{tag}: action montage declares no moments")
            continue
        if mg.get("panels") != len(moments) or not 1 <= len(moments) <= MAX_ACTION_PANELS:
            add("E_STORYBOARD_PREVIEW_ACTION",
                f"{tag}: action montage part {part} panels={mg.get('panels')!r} moments={len(moments)}; "
                f"must be 1–{MAX_ACTION_PANELS} and equal")
        if str(mg.get("control") or "") not in ("storyboard_panels", "reference_images"):
            add("E_STORYBOARD_PREVIEW_ACTION",
                f"{tag}: action montage control must be storyboard_panels or reference_images")
        for i, got in enumerate(moments):
            if not isinstance(got, dict):
                add("E_STORYBOARD_PREVIEW_ACTION", f"{tag}: montage part {part} moment {i + 1} is not an object")
    for gkey, expected in groups.items():
        tag = _key(gkey[0], gkey[1])
        parts = parts_by_group.get(gkey) or []
        if not parts:
            add("E_STORYBOARD_PREVIEW_ACTION", f"{tag}: no action montage for declared action moments")
            continue
        ordered = sorted(parts, key=lambda mg: int(mg.get("part", 1)))
        seq = [int(mg.get("part", 1)) for mg in ordered]
        if seq != list(range(1, len(ordered) + 1)):
            add("E_STORYBOARD_PREVIEW_ACTION",
                f"{tag}: action montage parts must be numbered 1..{len(ordered)} (got {seq})")
        for mg in ordered:
            if "parts" in mg and mg.get("parts") != len(ordered):
                add("E_STORYBOARD_PREVIEW_ACTION",
                    f"{tag}: montage part {mg.get('part')} declares parts={mg.get('parts')!r}, "
                    f"found {len(ordered)} montages")
        flat = []
        for mg in ordered:
            for got in mg.get("moments") or []:
                flat.append((mg, got))
        if len(flat) != len(expected):
            add("E_STORYBOARD_PREVIEW_ACTION",
                f"{tag}: action montages hold {len(flat)} moments in total, current plan declares "
                f"{len(expected)}; re-pack")
        for i, exp in enumerate(expected):
            if i >= len(flat):
                break
            mg, got = flat[i]
            part = mg.get("part", 1)
            if not isinstance(got, dict):
                continue
            mid = exp["action_moment"]["id"]
            if got.get("id") != mid:
                add("E_STORYBOARD_PREVIEW_ACTION",
                    f"{tag}: panel {i + 1} (part {part}) is {got.get('id')!r}, expected {mid!r} "
                    "(Scene clock order)")
            for field in ("scene_time", "purpose"):
                if got.get(field) != exp["action_moment"].get(field):
                    add("E_STORYBOARD_PREVIEW_ACTION",
                        f"{tag}: moment {mid} {field}={got.get(field)!r} does not match plan "
                        f"{exp['action_moment'].get(field)!r}")
            row = rows_by_key.get(exp["key"])
            if not row:
                add("E_STORYBOARD_PREVIEW_ACTION", f"{tag}: missing shot row for action moment {mid}")
            elif got.get("image_sha256") != row.get("sha256"):
                add("E_STORYBOARD_PREVIEW_ACTION",
                    f"{tag}: moment {mid} panel image hash does not match the rendered still")


def _needs_action_input(scene):
    ap = scene.get("action_previsualization")
    if not isinstance(ap, dict):
        return False
    delivery = ap.get("delivery") if isinstance(ap.get("delivery"), dict) else {}
    for m in ap.get("moments") or []:
        if not isinstance(m, dict):
            continue
        d = m.get("delivery") if isinstance(m.get("delivery"), dict) else delivery
        if d.get("required_model_input"):
            return True
    return False


def _required_action_moments(scene):
    """Required action moments as {shot: {moment_id: declared_control}} from action_previsualization."""
    ap = scene.get("action_previsualization")
    if not isinstance(ap, dict):
        return {}
    delivery = ap.get("delivery") if isinstance(ap.get("delivery"), dict) else {}
    out = {}
    for m in ap.get("moments") or []:
        if not isinstance(m, dict) or not m.get("id"):
            continue
        d = m.get("delivery") if isinstance(m.get("delivery"), dict) else delivery
        if not d.get("required_model_input"):
            continue
        try:
            shot_no = int(m.get("shot") or 1)
        except (TypeError, ValueError):
            shot_no = 1
        control = str(d.get("control") or "storyboard_panels")
        out.setdefault(shot_no, {})[str(m["id"])] = control
    return out


def _is_action_entry(entry):
    return (str(entry.get("role") or "").strip() == ACTION_REF_ROLE
            or ACTION_REF_ROLE in [str(x) for x in (entry.get("roles") or [])])


def action_binding_errors(root, project=None):
    """P0-C/P0-D 最终绑定核对：复杂动作分镜参考必须真的进入模型输入槽。

    Facts only: reference-resolution 里有 action_storyboard 引用、有编译出的 <Picture N>
    与实际 input_slot、不在 first_frame/last_frame、在本段 ref_files 里、图片存在且 sha256
    与已批准分镜回执中的动作宫格/动作时刻图一致、且不超模板槽位。无动作声明的项目恒返回 []。
    """
    root = Path(root).resolve()
    if project is None:
        try:
            project = read_json(root / "project.json")
        except (OSError, ValueError) as exc:
            return [{"code": "E_ACTION_REF_INVALID", "reason": f"cannot read project.json: {exc}"}]
    need_scenes = [s for s in (project.get("scenes") or []) if _needs_action_input(s)]
    if not need_scenes:
        return []
    issues = []

    def add(code, reason):
        issues.append({"code": code, "reason": reason})

    res_name = (project.get("reference_resolution") or {}).get("file")
    resolution = None
    if not res_name:
        add("E_ACTION_REF_MISSING",
            "project.json has no reference_resolution file; cannot verify action storyboard input slots")
    else:
        rp = root / res_name
        if not rp.is_file():
            add("E_ACTION_REF_MISSING", f"reference-resolution missing: {res_name}")
        else:
            try:
                resolution = read_json(rp)
            except (OSError, ValueError) as exc:
                add("E_ACTION_REF_INVALID", f"reference-resolution unreadable: {exc}")
    approved = None
    ap_path = root / APPROVED_PATH
    if ap_path.is_file():
        try:
            approved = read_json(ap_path)
        except (OSError, ValueError):
            approved = None
    # Approved binding identity is (job, shot, moment, control, sha256): a montage or still
    # approved for another Job/Shot/Moment, or the wrong control mode, cannot satisfy this Scene.
    approved_montages = []
    approved_shots = []
    if isinstance(approved, dict):
        for mg in approved.get("action_montages") or []:
            if isinstance(mg, dict) and mg.get("sha256"):
                approved_montages.append(mg)
        for row in approved.get("shots") or []:
            if isinstance(row, dict) and row.get("sha256"):
                approved_shots.append(row)
    segments = (resolution or {}).get("segments") if isinstance(resolution, dict) else None
    segments = segments if isinstance(segments, dict) else {}
    limit = resolution.get("slot_limit") if isinstance(resolution, dict) else None
    for scene in need_scenes:
        sid = str(scene.get("id"))
        entries = (segments.get(sid) or {}).get("references") or []
        if not isinstance(entries, list):
            entries = []
        acts = [e for e in entries if isinstance(e, dict) and _is_action_entry(e)]
        if not acts:
            add("E_ACTION_REF_MISSING",
                f"段 {sid}: complex action storyboard reference is not bound into model input "
                "(action_previsualization requires action_storyboard, but reference-resolution has none); "
                "finish action stills, register the action montage as an action_storyboard asset, then rebuild")
            continue
        ref_files_list = [str(x) for x in (scene.get("ref_files") or [])]
        ref_files = set(ref_files_list)
        pins = scene.get("pins") if isinstance(scene.get("pins"), list) else None
        required_by_shot = _required_action_moments(scene)
        controls_by_shot = {}
        for m in action_moments(scene):
            controls_by_shot.setdefault(int(m["shot"]), {})[str(m["id"])] = str(m.get("control") or "")
        covered = {(sid, shot): set() for shot in required_by_shot}
        for e in acts:
            aid = e.get("asset_id") or e.get("picture_label") or "<action_storyboard>"
            label = str(e.get("picture_label") or "")
            if not re.fullmatch(r"<Picture\s+\d+>", label):
                add("E_ACTION_REF_INPUT",
                    f"段 {sid}: action storyboard reference {aid} has no compiled <Picture N> label "
                    f"(got {label or 'none'})")
            if not str(e.get("input_slot") or "").strip():
                add("E_ACTION_REF_INPUT",
                    f"段 {sid}: action storyboard reference {aid} has no compiled input_slot")
            if e.get("status") == "pending" or not e.get("file"):
                add("E_ACTION_REF_INPUT",
                    f"段 {sid}: action storyboard reference {aid} must be a real static image, not a pending slot")
                continue
            if e.get("keyframe_control") == "native_keyframe":
                add("E_ACTION_REF_INPUT",
                    f"段 {sid}: action storyboard reference {aid} cannot be native_keyframe")
            ef = str(e["file"])
            if ef in (str(scene.get("first_frame") or ""), str(scene.get("last_frame") or "")):
                add("E_ACTION_REF_INPUT",
                    f"段 {sid}: action storyboard reference {aid} cannot occupy first_frame/last_frame")
            if ef not in ref_files:
                add("E_ACTION_REF_INPUT",
                    f"段 {sid}: action storyboard reference {aid} is not in this scene's ref_files "
                    "(it will not be uploaded to the model input)")
            elif pins:
                slot_i = ref_files_list.index(ef)
                if slot_i < len(pins) and str(pins[slot_i]).strip().lower() not in ("none", "", "null"):
                    add("E_ACTION_REF_INPUT",
                        f"段 {sid}: action storyboard reference {aid} ({ef}) is written as native "
                        f"pin={pins[slot_i]!r}; action storyboard may only be a soft reference, "
                        "never a native keyframe")
            p = root / ef
            if not p.is_file():
                add("E_ACTION_REF_MISSING", f"段 {sid}: action storyboard reference file missing: {e['file']}")
                continue
            actual = sha(p)
            if e.get("file_sha256") and e.get("file_sha256") != actual:
                add("E_ACTION_REF_INVALID",
                    f"段 {sid}: action storyboard reference {aid} file hash differs from reference-resolution "
                    f"({e['file']}); rebuild reference-resolution")
            if approved is None:
                add("E_ACTION_REF_UNVERIFIED",
                    f"段 {sid}: task/storyboard-preview.json is missing; cannot verify action storyboard "
                    f"reference {aid} comes from a reviewed action montage")
                continue
            control = str(e.get("keyframe_control") or "")
            if control == "storyboard_panels":
                hits = []
                for mg in approved_montages:
                    if str(mg.get("job")) == sid and str(mg.get("sha256")) == actual:
                        key = (int(mg.get("shot") or 1), mg)
                        if key not in hits:
                            hits.append(key)
                hit_shots = {s for s, _ in hits}
                if not hits:
                    add("E_ACTION_REF_UNVERIFIED",
                        f"段 {sid}: action storyboard reference {aid} ({ef}) is not an approved "
                        "action montage of this Job (hash must match this Job's action_montages entry)")
                    continue
                if len(hit_shots) > 1:
                    add("E_ACTION_REF_INVALID",
                        f"段 {sid}: action storyboard reference {aid} ({ef}) hash matches approved montages "
                        f"of multiple shots {sorted(hit_shots)}; cannot prove the target Shot — re-pack "
                        "with distinct montage images")
                    continue
                shot_no, mg = hits[0]
                mg_controls = {str(m.get("control") or "") for _, m in hits}
                if control not in mg_controls:
                    add("E_ACTION_REF_INPUT",
                        f"段 {sid}: action storyboard reference {aid} is approved as control="
                        f"{sorted(mg_controls)[0]!r} but bound as control={control!r}")
                    continue
                for _, mg in hits:
                    ids = {str(m.get("id")) for m in (mg.get("moments") or []) if isinstance(m, dict)}
                    for mid in ids:
                        # A montage contains every moment panel of its page, but it only satisfies
                        # moments whose director-declared control is storyboard_panels.
                        if controls_by_shot.get(shot_no, {}).get(mid) == "storyboard_panels":
                            covered.setdefault((sid, shot_no), set()).add((mid, "storyboard_panels"))
            elif control == "reference_images":
                hits = []
                for row in approved_shots:
                    if str(row.get("job")) != sid or str(row.get("sha256")) != actual:
                        continue
                    shot_no = int(row.get("shot") or 1)
                    am = row.get("action_moment") if isinstance(row.get("action_moment"), dict) else {}
                    mid = str(am.get("id")) if am.get("id") else (
                        str(row.get("moment"))[len(ACTION_MOMENT_PREFIX):]
                        if str(row.get("moment") or "").startswith(ACTION_MOMENT_PREFIX) else "")
                    if mid and (shot_no, mid) not in hits:
                        hits.append((shot_no, mid))
                if not hits:
                    add("E_ACTION_REF_UNVERIFIED",
                        f"段 {sid}: action storyboard reference {aid} ({ef}) with control=reference_images "
                        "does not match an approved action-moment still of this Job")
                    continue
                if len(hits) > 1:
                    add("E_ACTION_REF_INVALID",
                        f"段 {sid}: action storyboard reference {aid} ({ef}) hash matches multiple approved "
                        f"action moments {hits}; identity is ambiguous — render a distinct still per moment")
                    continue
                shot_no, mid = hits[0]
                declared = controls_by_shot.get(shot_no, {}).get(mid)
                if declared is None:
                    add("E_ACTION_REF_UNVERIFIED",
                        f"段 {sid}: action storyboard reference {aid} matches approved still "
                        f"{shot_no}/{mid}, but the current plan declares no such action moment")
                    continue
                if declared != "reference_images":
                    add("E_ACTION_REF_INPUT",
                        f"段 {sid} Shot {shot_no}: action moment {mid} declares control={declared!r}; "
                        "a reference_images still cannot satisfy it")
                    continue
                covered.setdefault((sid, shot_no), set()).add((mid, "reference_images"))
            else:
                add("E_ACTION_REF_INPUT",
                    f"段 {sid}: action storyboard reference {aid} has invalid keyframe_control {control!r}; "
                    "must be storyboard_panels or reference_images")
        for shot_no, want in required_by_shot.items():
            if not want:
                continue
            have = covered.get((sid, shot_no), set())
            missing_m = sorted(mid for mid, want_control in want.items()
                               if (mid, want_control) not in have)
            if missing_m:
                add("E_ACTION_REF_MISSING",
                    f"段 {sid} Shot {shot_no}: required action moments {missing_m} are not covered by a "
                    "bound action_storyboard reference with the declared control")
        if isinstance(limit, int) and limit > 0 and len(entries) > limit:
            add("E_ACTION_REF_INPUT",
                f"段 {sid}: {len(entries)} reference images exceed the template's {limit} input slots")
    return issues


def pack(root, project, draft, renders, out):
    root = Path(root).resolve()
    draft = Path(draft).resolve()
    renders = Path(renders).resolve()
    out = Path(out).resolve()
    preview_root = (root / "previews" / "storyboard").resolve()
    if not out.is_relative_to(preview_root) or out == preview_root:
        raise ValueError("--out-dir must be a new child directory of PROJECT/previews/storyboard")
    if out.exists():
        raise FileExistsError(out)
    packets = _packets_in_order(draft)
    if not packets:
        raise ValueError("No preview packets found in --draft")
    order = {s["id"]: i for i, s in enumerate(project.get("scenes") or [])}
    by_id = {s["id"]: s for s in project.get("scenes") or []}
    packets.sort(key=lambda item: _packet_sort_key(item, order, by_id))
    shot_rows = []
    image_paths = []
    for path, saved in packets:
        scene = by_id.get(saved["job"])
        if scene is None:
            raise ValueError(f"{path.name}: unknown Job {saved['job']}")
        moment = saved.get("moment") or "entry"
        if not saved.get("content_fingerprint"):
            raise ValueError(f"{path.stem}: packet predates the content-fingerprint preview contract; re-prepare")
        # P0-E: 已渲染图绑定导演内容指纹；只重编号/挪绑定位置/重写正文措辞不算内容变化，
        # 可以复用同一张真实静帧重新 pack（approve 再绑定最终执行配置）。动作、姿态、
        # 人物状态、场景、机位或身份参考内容变化才算内容变化，必须重渲该镜。
        try:
            current_fp = content_fingerprint(root, project, scene, saved["shot"], moment)
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"{path.stem}: director content no longer exists in current project ({exc}); re-prepare")
        if saved["content_fingerprint"] != current_fp:
            raise ValueError(f"{path.stem}: director content changed (action / pose / character state / scene / "
                             "camera / reference image); re-prepare and re-render this shot")
        child = renders / path.stem
        source = child / "source.json"
        run_path = child / "preview-run.json"
        if not source.is_file() or not run_path.is_file():
            raise ValueError(f"{path.stem}: missing rendered preview under {child}")
        if read_json(source) != saved:
            raise ValueError(f"{path.stem}: render source does not match packet")
        run = read_json(run_path)
        if run.get("purpose") != "preview_only" or not run.get("images"):
            raise ValueError(f"{path.stem}: invalid preview-run receipt")
        selected = run.get("selected_candidate")
        chosen_name = (selected.get("file") if isinstance(selected, dict) else None) or run["images"][0]["file"]
        chosen_row = next((i for i in run["images"] if i.get("file") == chosen_name), None)
        if chosen_row is None:
            raise ValueError(f"{path.stem}: selected candidate is not in the recorded candidate list")
        if isinstance(selected, dict) and selected.get("sha256") not in (None, chosen_row.get("sha256")):
            raise ValueError(f"{path.stem}: selected candidate hash does not match candidate list")
        image = child / chosen_name
        if not image.is_file() or sha(image) != chosen_row.get("sha256"):
            raise ValueError(f"{path.stem}: rendered image missing or hash mismatch")
        w, h = image_size(image)
        if min(w, h) < MIN_PREVIEW_SIDE:
            raise ValueError(f"{path.stem}: rendered image too small ({w}x{h})")
        pending_slots = [r["slot"] for r in saved.get("references") or [] if r.get("status") == "preview_pending"]
        recorded_slots = [s.get("slot") for s in run.get("runtime_preview_substitutions") or []]
        if sorted(pending_slots) != sorted(recorded_slots):
            raise ValueError(f"{path.stem}: pending runtime preview stand-ins not fully recorded")
        for sub in run.get("runtime_preview_substitutions") or []:
            sub_path = _preview_path(root, sub.get("file"))
            if not sub_path.is_file() or sha(sub_path) != sub.get("sha256"):
                raise ValueError(f"{path.stem}: runtime preview stand-in missing or hash mismatch")
        dep_recorded = run.get("action_dependency_inputs") or []
        dep_want = [str(d.get("moment_id")) for d in saved.get("action_dependencies") or []]
        dep_have = [str(d.get("moment_id")) for d in dep_recorded]
        if sorted(dep_want) != sorted(dep_have):
            raise ValueError(f"{path.stem}: action dependency inputs not fully recorded in preview-run")
        for dep in dep_recorded:
            dep_path = _preview_path(root, dep.get("file"))
            if not dep_path.is_file() or sha(dep_path) != dep.get("sha256"):
                raise ValueError(f"{path.stem}: action dependency image missing or hash mismatch "
                                 f"({dep.get('moment_id')})")
            if (str(dep.get("upstream_job")) != str(saved["job"])
                    or int(dep.get("upstream_shot") or 1) != int(saved["shot"])
                    or str(dep.get("upstream_moment")) != ACTION_MOMENT_PREFIX + str(dep.get("moment_id"))):
                raise ValueError(f"{path.stem}: action dependency identity does not match "
                                 f"{saved['job']} shot {saved['shot']} moment {dep.get('moment_id')}")
            upstream_ok = any(
                r["job"] == saved["job"] and int(r["shot"]) == int(saved["shot"])
                and r["moment"] == ACTION_MOMENT_PREFIX + str(dep.get("moment_id"))
                and r["sha256"] == dep.get("sha256")
                for r in shot_rows)
            if not upstream_ok:
                raise ValueError(f"{path.stem}: action dependency {dep.get('moment_id')} is stale or "
                                 "does not match the packed upstream action-moment still")
        action = action_moment_spec(scene, saved["shot"], moment) if _is_action_moment(moment) else None
        image_paths.append(image)
        shot_rows.append({
            "job": saved["job"], "shot": saved["shot"], "moment": moment,
            "action_moment": _action_identity(action) if action else None,
            "content_fingerprint": saved["content_fingerprint"],
            "image": image.relative_to(root).as_posix(), "sha256": sha(image),
            "runtime_preview_substitutions": run.get("runtime_preview_substitutions") or [],
            "action_dependency_inputs": run.get("action_dependency_inputs") or [],
        })
    try:
        from PIL import Image  # noqa: F401
    except ImportError as exc:
        raise SystemExit("多格拼版需要 Pillow。请在当前 Python 环境安装 Pillow。") from exc
    out.mkdir(parents=True, exist_ok=False)
    pages = []
    per_page = 9
    for pi in range(0, len(image_paths), per_page):
        chunk = image_paths[pi:pi + per_page]
        page_file = out / f"storyboard-{pi // per_page + 1:02d}.png"
        _paste_grid(chunk, page_file, 3)
        pages.append({
            "file": page_file.relative_to(root).as_posix(),
            "sha256": sha(page_file),
            "shots": [_key(shot_rows[pi + j]["job"], shot_rows[pi + j]["shot"], shot_rows[pi + j]["moment"])
                      for j in range(len(chunk))],
        })
    # Job 专用动作宫格：同 Shot 的动作时刻静帧按 Scene 时钟顺序合成纯图板
    # （无文字、无边框、无编号，每张最多九格）。它才是后续登记为 action_storyboard 的正式参考图。
    # 动作节点超过九格时按同一顺序拆成多张：action-<job>-shotNN-01.png、-02.png……（part/parts 记录页序）。
    groups = {}
    for row in shot_rows:
        if row.get("action_moment"):
            groups.setdefault((row["job"], int(row["shot"])), []).append(row)
    action_montages = []
    for (job, shot_no), rows in groups.items():
        scene = by_id[job]
        specs = {m["id"]: m for m in action_moments(scene, shot_no)}
        total_parts = (len(rows) + MAX_ACTION_PANELS - 1) // MAX_ACTION_PANELS
        base_name = f"action-{_key(job, shot_no)}"
        for part_idx in range(total_parts):
            chunk = rows[part_idx * MAX_ACTION_PANELS:(part_idx + 1) * MAX_ACTION_PANELS]
            controls = {specs[r["action_moment"]["id"]]["control"] for r in chunk
                        if r["action_moment"]["id"] in specs}
            control = "storyboard_panels" if ("storyboard_panels" in controls or not controls) else "reference_images"
            n = len(chunk)
            cols = 1 if n == 1 else 2 if n <= 4 else 3
            plate_file = out / (f"{base_name}.png" if total_parts == 1
                                else f"{base_name}-{part_idx + 1:02d}.png")
            _paste_grid([root / r["image"] for r in chunk], plate_file, cols)
            action_montages.append({
                "job": job, "shot": int(shot_no),
                "part": part_idx + 1, "parts": total_parts,
                "file": plate_file.relative_to(root).as_posix(),
                "sha256": sha(plate_file),
                "panels": n, "columns": cols, "control": control,
                "moments": [{
                    "id": r["action_moment"]["id"],
                    "scene_time": r["action_moment"].get("scene_time"),
                    "job_local_time": r["action_moment"].get("job_local_time"),
                    "purpose": r["action_moment"].get("purpose"),
                    "image": r["image"], "image_sha256": r["sha256"],
                } for r in chunk],
            })
    manifest = {
        "schema_version": "storyboard-preview/v2",
        "purpose": "preview_only",
        "mode": project.get("mode"),
        "project_sha256": sha(root / "project.json"),
        "shots": shot_rows,
        "pages": pages,
        "action_montages": action_montages,
    }
    issues = validate_manifest(root, manifest, project=project)
    if issues:
        raise ValueError("; ".join(f"{i['code']}: {i['reason']}" for i in issues[:6]))
    (out / "pack.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out / "pack.json"


def approve(root, pack_path, reviewer, notes, *, ai_image_authorization=None):
    root = Path(root).resolve()
    pack_path = Path(pack_path).resolve()
    if not pack_path.is_file():
        raise ValueError(f"pack manifest not found: {pack_path}")
    if reviewer not in ("user", "ai"):
        raise ValueError("须由用户确认预演图后使用 --reviewer user；AI 读图需要用户明确授权")
    if reviewer == "ai" and not (ai_image_authorization or "").strip():
        raise ValueError("AI 读图必须提供 --ai-image-authorization 并记录用户明确授权的范围")
    if not notes or not notes.strip():
        raise ValueError("--notes is required (record what you visually checked)")
    doc = read_json(pack_path)
    project = read_json(root / "project.json")
    issues = validate_manifest(root, doc, project=project)
    if issues:
        raise ValueError("; ".join(f"{i['code']}: {i['reason']}" for i in issues[:6]))
    doc = dict(doc)
    try:
        pack_rel = pack_path.relative_to(root).as_posix()
    except ValueError:
        pack_rel = str(pack_path)
    doc["source_pack"] = {"file": pack_rel, "sha256": sha(pack_path)}
    doc["review"] = {"status": "PASS", "reviewer": reviewer.strip(),
                     **({"ai_image_authorization": ai_image_authorization.strip()} if reviewer == "ai" else {}),
                     "notes": notes.strip(),
                     "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    issues = validate_manifest(root, doc, project=project, require_review=True)
    if issues:
        raise ValueError("; ".join(f"{i['code']}: {i['reason']}" for i in issues[:6]))
    target = root / APPROVED_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def _runtime_arg(values):
    out = {}
    for value in values or []:
        if "=" not in value:
            raise ValueError("--runtime-preview must be JOB=PATH")
        key, path = value.split("=", 1)
        if not key or not path:
            raise ValueError("--runtime-preview must be JOB=PATH")
        out[key] = Path(path).resolve()
    return out


def _dependency_arg(values):
    out = {}
    for value in values or []:
        if "=" not in value:
            raise ValueError("--dependency-image must be MOMENT_ID=PATH")
        key, path = value.split("=", 1)
        if not key or not path:
            raise ValueError("--dependency-image must be MOMENT_ID=PATH")
        out[key] = Path(path).resolve()
    return out


def _select_arg(values):
    """Parse repeated --select STEM=N (dict) or N (global int)."""
    out = {}
    for value in values or []:
        if "=" in value:
            key, num = value.split("=", 1)
            out[key] = int(num)
        else:
            return int(value)
    return out or None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", required=True, type=Path)
    p.add_argument("--out-dir", type=Path, help="New child directory of PROJECT/previews/storyboard")
    sub = p.add_subparsers(dest="command", required=True)
    board = sub.add_parser("grid", help="按叙事顺序拼接已有预演图，不调用模型")
    board.add_argument("--frames", nargs="+", type=Path, required=True)
    board.add_argument("--columns", type=int, default=3)
    prep = sub.add_parser("prepare", help="Extract source packets only; no GPU or network")
    prep.add_argument("--job", action="append")
    prep.add_argument("--shot", default="1", help="Shot number or all")
    prep.add_argument("--moment", choices=("entry", "hero", "exit"), default="entry", help="Internal frame selection only; not model syntax")
    run = sub.add_parser("render", help="Explicit image generation for one packet")
    run.add_argument("--packet", required=True, type=Path)
    run.add_argument("--prompt-file", required=True, type=Path)
    run.add_argument("--base", default=None, help="Optional backend service endpoint; Qwen defaults to localhost:8188")
    run.add_argument("--image-engine", default=None,
                     help="Registered image backend (defaults to project declaration, then qwen)")
    run.add_argument("--seed", type=int, default=336)
    run.add_argument("--count", type=int, default=None,
                     help="Generate N candidate images (1-8) into this packet's out dir; choose one with --select")
    run.add_argument("--aspect-ratio", choices=list(RATIOS))
    run.add_argument("--select", type=int, default=None, dest="selected_candidate",
                     help="1-based candidate index when the backend produces more than one output")
    run.add_argument("--runtime-preview", action="append", default=[], metavar="JOB=PATH",
                     help="Preview-only stand-in for a pending runtime reference slot")
    run.add_argument("--dependency-image", action="append", default=[], metavar="MOMENT_ID=PATH",
                     help="Upstream action-moment still for a declared depends_on dynamic reference")
    batch = sub.add_parser("render-all", help="Render every prepared packet in Job/Shot order")
    batch.add_argument("--draft", required=True, type=Path)
    batch.add_argument("--prompt-dir", type=Path, help="Directory with <packet-stem>.txt; default --draft")
    batch.add_argument("--base", default=None, help="Optional backend service endpoint; Qwen defaults to localhost:8188")
    batch.add_argument("--image-engine", default=None,
                       help="Registered image backend (defaults to project declaration, then qwen)")
    batch.add_argument("--seed", type=int, default=336)
    batch.add_argument("--count", type=int, default=None,
                       help="Generate N candidate images (1-8) per packet; choose the approved one with --select")
    batch.add_argument("--select", action="append", default=[], metavar="STEM=N|N",
                       help="Candidate index for one packet stem (or every packet); can be repeated")
    batch.add_argument("--resume", action="store_true",
                       help="Reuse matching existing packet renders under --out-dir; allows selecting another "
                            "already-rendered candidate without re-running generation")
    pack_p = sub.add_parser("pack", help="Compose pure-image grid pages and the preview manifest")
    pack_p.add_argument("--draft", required=True, type=Path)
    pack_p.add_argument("--renders", required=True, type=Path)
    app = sub.add_parser("approve", help="Record human/director visual confirmation of a generated pack")
    app.add_argument("--pack", required=True, type=Path)
    app.add_argument("--reviewer", choices=("user", "ai"), required=True)
    app.add_argument("--ai-image-authorization", help="用户明确要求 AI 查看这些预演图片的原话及范围")
    app.add_argument("--notes", required=True, help="What was visually checked in the pure-image grid pages")
    a = p.parse_args()
    root = a.project.resolve()
    project = read_json(root / "project.json")
    if project.get("mode") not in ("dance", "drama", "motion_transfer", "galgame"):
        p.error("This preview recipe supports dance, drama, motion_transfer and galgame")
    preview_root = (root / "previews" / "storyboard").resolve()
    out = a.out_dir.resolve() if a.out_dir else None
    if a.command in ("grid", "prepare", "render", "render-all", "pack"):
        if out is None:
            p.error("--out-dir is required for this command")
        if not out.is_relative_to(preview_root) or out == preview_root:
            p.error("--out-dir must be a new child directory of PROJECT/previews/storyboard")
    if a.command == "grid":
        print(grid(a.frames, out, a.columns))
    elif a.command == "prepare":
        rows = prepare(root, project, out, a.job, a.shot, a.moment)
        print(f"Prepared {len(rows)} preview source packets; no images generated")
    elif a.command == "render":
        render(root, project, a.packet, a.prompt_file, out, a.base, a.seed, a.aspect_ratio,
               runtime_preview=_runtime_arg(a.runtime_preview), image_engine=a.image_engine,
               selected_candidate=a.selected_candidate,
               dependency_images=_dependency_arg(a.dependency_image), count=a.count)
    elif a.command == "render-all":
        images = render_all(root, project, a.draft, out, a.base, a.seed, a.prompt_dir,
                            image_engine=a.image_engine, selections=_select_arg(a.select),
                            resume=a.resume, count=a.count)
        print(f"Rendered {len(images)} preview stills")
    elif a.command == "pack":
        manifest = pack(root, project, a.draft, a.renders, out)
        print(manifest)
    else:
        print(approve(root, a.pack, a.reviewer, a.notes, ai_image_authorization=a.ai_image_authorization))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())