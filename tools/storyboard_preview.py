#!/usr/bin/env python3
"""Real-image storyboard preview through the registered image-engine adapter.

Reads the built project and never edits formal video assets. Rendering resolves
the project's registered `visual.image_generation` backend; Qwen is one
implementation, not a hardcoded requirement.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone

REPO = Path(__file__).resolve().parents[1]
import sys  # noqa: E402
sys.path.insert(0, str(REPO / "tools"))
import image_engine_adapter as iea  # noqa: E402
import storyboard_continuity as sc  # noqa: E402
import dance_jobs  # noqa: E402
FIELDS = re.compile(r"(?im)^\s*(subject_definitions|summary|retention_analysis|detailed_description|integrated_multimodal_description|overall_soundscape|non_diegetic_music)\s*[:：][ \t]*")
SHOTS = re.compile(r"(?m)^\s*\[Shot\s+(\d+)\][ \t]*([^\n]*)")
RATIOS = {"1:1": "1:1 (Square)", "3:2": "3:2 (Photo)", "4:3": "4:3 (Standard)",
          "16:9": "16:9 (Widescreen)", "21:9": "21:9 (Ultrawide)",
          "2:3": "2:3 (Portrait Photo)", "3:4": "3:4 (Portrait Standard)",
          "9:16": "9:16 (Portrait Widescreen)"}
MIN_PREVIEW_SIDE = 256
APPROVED_PATH = Path("task") / "storyboard-preview.json"
DANCE_PREVIEW_POLICIES = ("keyframe_only", "none")
ACTION_PREVIS_STATUSES = ("required", "not_required", "unresolved")
ACTION_MOMENT_PREFIX = "action:"
ACTION_REF_ROLE = "action_storyboard"
MAX_ACTION_PANELS = 9
LINEART_ASSET_KIND = "storyboard_lineart"
LINEART_SHOT_REF_ROLE = "camera_composition"
STILL_PREVIEW_BRIEF = REPO / "core/quality/still-preview-director.md"


def _still_brief_section(name):
    """Load one named director-brief section from the shared quality doc."""
    text = STILL_PREVIEW_BRIEF.read_text(encoding="utf-8")
    start = f"<!-- section:{name} -->"
    if start not in text:
        raise KeyError(f"still-preview-director.md missing section:{name}")
    body = text.split(start, 1)[1]
    if "<!-- section:end -->" not in body:
        raise ValueError(f"still-preview-director.md section:{name} missing end marker")
    return body.split("<!-- section:end -->", 1)[0].strip()


def _is_action_moment(moment):
    return isinstance(moment, str) and moment.startswith(ACTION_MOMENT_PREFIX)


def action_previs_status(ap, where="action_previsualization", *, allow_legacy=True,
                         block_unresolved=True):
    """Validate the director's action-previsualization decision state.

    Facts only: required/not_required/unresolved; reason is required only for
    status=required. Legacy boolean ``required`` is accepted only when
    ``status`` is absent, and is normalized to the same three-state semantics.
    No keyword or complexity judgement happens here.
    """
    if not isinstance(ap, dict):
        return None
    status = ap.get("status")
    if status is None and allow_legacy:
        legacy = ap.get("required")
        if legacy is True:
            status = "required"
        elif legacy is False:
            status = "not_required"
    if status not in ACTION_PREVIS_STATUSES:
        raise ValueError(
            f"{where}: action_previsualization.status must be one of "
            + " / ".join(ACTION_PREVIS_STATUSES) + f"; got {status!r}")
    reason = str(ap.get("reason") or "").strip()
    if status == "unresolved":
        if block_unresolved:
            raise ValueError(
                f"{where}: action_previsualization.status=unresolved; resolve the "
                "decision before storyboard preview/compile/generate")
        return status
    if status == "not_required":
        if ap.get("moments"):
            raise ValueError(
                f"{where}: action_previsualization.status=not_required must not "
                "declare moments")
        if ap.get("delivery"):
            raise ValueError(
                f"{where}: action_previsualization.status=not_required must not "
                "declare delivery")
        return status
    if not reason:
        raise ValueError(f"{where}: action_previsualization.reason is required "
                         "for status=required")
    if not ap.get("moments"):
        raise ValueError(
            f"{where}: action_previsualization.status=required requires moments")
    return status


def _action_identity(moment):
    """Stable director-content identity of one action moment (no delivery/binding fields)."""
    if not isinstance(moment, dict):
        return None
    out = {k: moment[k] for k in ("id", "shot", "scene_time", "job_local_time", "purpose", "note",
                                   "state_ref", "camera_ref", "depends_on", "visual_depends_on")
           if moment.get(k) is not None}
    return out


def _action_order(rows):
    """Stable topological order by dependency edge; ties fall back to (scene_time, id)."""
    by_id = {r["id"]: r for r in rows}
    # Only same-Shot moments order the action DAG; a cross-Shot source is another node's business.
    deps = {r["id"]: {d.get("moment_id") if isinstance(d, dict) else str(d)
                      for d in (r.get("depends_on") or []) if not (isinstance(d, dict) and d.get("source"))}
            for r in rows}
    # Same-Shot dependencies must point at a declared moment of this Shot; the shared graph
    # resolver reports cross-Shot sources.
    for rid, wanted in deps.items():
        for did in sorted(wanted):
            if did not in by_id:
                raise ValueError(f"action moment {rid} depends on unknown moment {did!r}")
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
    Same-Shot dependency edges must reference declared moments of the same Shot; cycles are
    rejected. Items addressed by ``{source, inherit}`` are cross-Shot stills: they do not order
    the action DAG and are validated by storyboard_continuity.resolve_edges.
    A Shot may declare any number of moments; pack() splits them into pure-image montages of
    at most MAX_ACTION_PANELS panels following this topological / Scene-clock order.
    """
    ap = scene.get("action_previsualization")
    if not isinstance(ap, dict):
        return []
    status = action_previs_status(ap, f"{scene.get('id')}: action_previsualization")
    if status != "required":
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
        # Same-Shot edges keep their {moment_id, inherit} storage; items addressed by {source}
        # are cross-Shot and are carried apart so legacy readers only ever see moment ids.
        for key in ("depends_on", "visual_depends_on"):
            items = m.get(key)
            if not items:
                continue
            if not isinstance(items, list):
                raise ValueError(f"{scene.get('id')}: action moment {row['id']} {key} must be a list")
            for item in items:
                if isinstance(item, dict) and item.get("source"):
                    row.setdefault("visual_depends_on", []).append(dict(item))
                elif key == "depends_on":
                    row.setdefault("depends_on", []).append(
                        dict(item) if isinstance(item, dict) else {"moment_id": str(item)})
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
        roles = []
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
    for raw in scene.get("runtime_refs") or []:
        if not isinstance(raw, dict):
            continue
        if len(refs) >= 16:
            raise ValueError(
                f"{scene['id']}: preview image backend supports at most 16 reference slots; "
                "runtime reference cannot be appended without silently dropping a slot")
        refs.append({"slot": len(refs) + 1, "status": "preview_pending",
                     "role": raw.get("role") or "runtime_frame",
                     "source_job": raw.get("source_job"),
                     "file": None, "sha256": None,
                     "capture": raw.get("capture") or {"mode": "end"},
                     "authority": list(raw.get("authority") or []),
                     "inherit_camera": bool(raw.get("inherit_camera", False)),
                     "picture_label": raw.get("picture_label"),
                     "required": bool(raw.get("required", True))})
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
    for psc in (plan or {}).get("scenes") or []:
        if not isinstance(psc, dict):
            continue
        for jb in psc.get("jobs") or []:
            if isinstance(jb, dict) and str(jb.get("job_id") or jb.get("id")) == str(job_id):
                return psc, jb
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


def _scene_prompt(scene):
    return str(scene.get("prompt") or "")


def _plan_ref_files(root, unit_ids):
    """Reference images for a plan-only preview scene, before project.json exists.

    Resolution overrides (when present) still win inside ref_paths(); this is the
    reference-map fallback in declaration order, filtered by declared scope.
    """
    rm = _load_optional_json(Path(root) / "task/reference-map.json")
    if not isinstance(rm, dict):
        return []
    wanted = {str(x) for x in unit_ids if x}
    assets_by_id = {a.get("asset_id"): a for a in (rm.get("assets") or [])
                    if isinstance(a, dict) and a.get("asset_id")}
    files = []
    for ref in rm.get("references") or []:
        if not isinstance(ref, dict):
            continue
        # Approved storyboard keyframes are outputs bound for later H3 video
        # generation, not inputs to the plan-only still board itself. Ignoring
        # them here keeps approve() from mutating the packets it just approved.
        rid = str(ref.get("id") or "")
        roles = ref.get("role") or []
        if (rid.startswith("ref_kf_") or "storyboard_keyframe" in roles
                or "storyboard_keyframe" in (ref.get("roles") or [])):
            continue
        name = ref.get("file")
        if not isinstance(name, str) or Path(name).suffix.lower() not in (
                ".png", ".jpg", ".jpeg", ".webp", ".bmp"):
            continue
        if not (Path(root) / name).is_file():
            continue
        scopes = ref.get("effective_scope") or ref.get("scopes") or ref.get("scope")
        if scopes in (None, "", []):
            asset = assets_by_id.get(ref.get("asset_id")) or {}
            scopes = asset.get("effective_scope") or asset.get("scope")
        if scopes not in (None, "", []):
            bits = list(scopes) if isinstance(scopes, (list, tuple)) else [scopes]
            units = {str(bit).split(":", 1)[-1].strip() for bit in bits if str(bit).strip()}
            if not (units & wanted):
                continue
        if name not in files:
            files.append(name)
    return files


def _preview_required_action_previs(ap, where):
    """Keep only a validated required decision; not_required drops, unresolved raises."""
    status = action_previs_status(ap, where)
    if status != "required":
        return None
    out = copy.deepcopy(ap)
    out["status"] = "required"
    out["required"] = True
    return out


def _plan_preview_scene(scene_id, refs, shots, job=None, segment=None, *, extra_moments=None):
    scene = {"id": str(scene_id), "prompt": "", "_preview_plan_only": True,
             "ref_files": list(refs or [])}
    if shots is not None:
        scene["_preview_shot_numbers"] = list(range(1, int(shots) + 1))
    for key in ("action_previsualization", "visual_dependencies", "entry_preparation", "continuity_mode"):
        value = None
        if isinstance(job, dict) and job.get(key) is not None:
            value = job.get(key)
        elif isinstance(segment, dict) and segment.get(key) is not None:
            value = segment.get(key)
        if key == "action_previsualization" and value is not None:
            value = _preview_required_action_previs(value, f"scene {scene_id}: action_previsualization")
        if value is not None:
            scene[key] = value if key == "action_previsualization" else copy.deepcopy(value)
    if extra_moments:
        scene["action_previsualization"] = {
            "status": "required", "required": True,
            "reason": "director_declared_action_moments",
            "delivery": {}, "moments": copy.deepcopy(extra_moments)}
    return scene


def _plan_runtime_refs(root, job_id):
    """Planned runtime reference slots from task/reference-map.json (before build).

    Storyboard preview runs before compiled prompts exist, so it must see the
    director's already-declared runtime dependencies without waiting for
    reference-resolution.json. Slot order is resolved later against static refs.
    """
    rm = _load_optional_json(Path(root) / "task/reference-map.json")
    if not isinstance(rm, dict):
        return []
    declared = ((rm.get("per_segment") or {}).get(str(job_id)) or {})
    out = []
    for raw in declared.get("runtime_refs") or []:
        if not isinstance(raw, dict) or not raw.get("source_job"):
            continue
        out.append({"status": "preview_pending", "role": "runtime_frame",
                    "source_job": raw.get("source_job"),
                    "capture": raw.get("capture") or {"mode": "end"},
                    "authority": list(raw.get("authority") or []),
                    "inherit_camera": bool(raw.get("inherit_camera", False)),
                    "picture_label": raw.get("picture_label"),
                    "required": bool(raw.get("required", True))})
    return out


def plan_preview_project(root, *, mode=None):
    """Build a preview-only project view directly from the director plan.

    Storyboard design is upstream of compiled H3 prompts and final Job scenes:
    dance reads task/storyboard.json (its jobs[] are a director decision, not a
    compiled prompt product); drama reads task/drama/drama-plan.json. No video,
    generated frame, project.json or H3 prompt is required.
    """
    root = Path(root).resolve()
    sb_path = root / "task" / "storyboard.json"
    drama_path = root / "task" / "drama" / "drama-plan.json"
    config = _load_optional_json(root / "task" / "build-config.json")
    output = {}
    if isinstance(config, dict) and isinstance(config.get("output"), dict):
        output = {"aspect_ratio": config["output"].get("aspect_ratio") or "16:9"}
    else:
        output = {"aspect_ratio": "16:9"}
    project = {"mode": None, "output": output, "scenes": [], "_preview_plan_only": True}
    # Plan-only packets use task/reference-map.json declaration order. A later
    # build may derive task/reference-resolution.json for H3; that engineering
    # derivative must not change an already-approved storyboard's packet refs.
    if mode != "drama" and sb_path.is_file():
        board = _load_optional_json(sb_path)
        if not isinstance(board, dict):
            raise ValueError("task/storyboard.json must be a JSON object")
        comp = _load_optional_json(root / "task" / "dance-composition.json") or {}
        comp_segs = {str(s.get("id")): s for s in (comp.get("segments") or []) if isinstance(s, dict)}
        jobs = dance_jobs.jobs_for_storyboard(board)
        scenes = []
        for job in jobs:
            seg = job.get("segment") or {}
            scene = _plan_preview_scene(job["id"], [], None, job=job, segment=seg)
            if job.get("legacy_single_job") and scene.get("action_previsualization") is None:
                comp_seg = comp_segs.get(str(seg.get("id")) or "") or {}
                if comp_seg.get("action_previsualization") is not None:
                    normalized = _preview_required_action_previs(
                        comp_seg["action_previsualization"],
                        f"scene {job['id']} (composition): action_previsualization")
                    if normalized is not None:
                        scene["action_previsualization"] = normalized
            scene["seconds"] = job.get("seconds")
            scene["ref_files"] = _plan_ref_files(root, (job["id"], job.get("segment_id")))
            runtime_refs = _plan_runtime_refs(root, job["id"])
            if runtime_refs:
                scene["runtime_refs"] = runtime_refs
            scenes.append(scene)
        project["mode"] = "dance"
        project["scenes"] = scenes
        return project
    if mode != "dance" and drama_path.is_file():
        plan = _load_optional_json(drama_path)
        if not isinstance(plan, dict):
            raise ValueError("task/drama/drama-plan.json must be a JSON object")
        scenes = []
        for p_scene in plan.get("scenes") or []:
            if not isinstance(p_scene, dict):
                continue
            shots_by_id = {s.get("shot_id"): s for s in (p_scene.get("shots") or [])
                           if isinstance(s, dict) and s.get("shot_id")}
            for job in p_scene.get("jobs") or []:
                if not isinstance(job, dict):
                    continue
                jid = str(job.get("job_id") or job.get("id") or "").strip()
                if not jid:
                    continue
                order = [s for s in (job.get("shot_refs") or []) if s in shots_by_id]
                if not order and job.get("shot_id") in shots_by_id:
                    order = [job.get("shot_id")]
                moments = []
                reasons = []
                for local_no, sid in enumerate(order, 1):
                    shot = shots_by_id[sid]
                    ap = shot.get("action_previsualization") if isinstance(shot, dict) else None
                    if not isinstance(ap, dict):
                        continue
                    where = (f"drama {p_scene.get('scene_id')}/{sid}: "
                             "action_previsualization")
                    status = action_previs_status(ap, where)
                    if status != "required":
                        continue
                    reasons.append(str(ap.get("reason") or "").strip())
                    for m in ap.get("moments") or []:
                        if isinstance(m, dict) and m.get("id"):
                            item = copy.deepcopy(m)
                            item["shot"] = local_no
                            moments.append(item)
                scene = _plan_preview_scene(jid, _plan_ref_files(root, (jid,)), max(1, len(order)), job=job)
                runtime_refs = _plan_runtime_refs(root, jid)
                if runtime_refs:
                    scene["runtime_refs"] = runtime_refs
                if moments:
                    scene["action_previsualization"] = {
                        "status": "required", "required": True,
                        "reason": "; ".join(dict.fromkeys(reasons)) or "director_declared_action_moments",
                        "delivery": {}, "moments": moments}
                scenes.append(scene)
        project["mode"] = "drama"
        project["scenes"] = scenes
        return project
    raise ValueError("missing project.json; write task/storyboard.json (dance) or "
                     "task/drama/drama-plan.json (drama) before storyboard preview")


def load_preview_project(root):
    """A newly scaffolded project.json has no compiled Jobs. Read its route's plan."""
    path = Path(root) / "project.json"
    if path.is_file():
        project = read_json(path)
        if not isinstance(project, dict):
            raise ValueError("project.json must be a JSON object")
        mode = project.get("mode")
        plan = {"dance": "task/storyboard.json", "drama": "task/drama/drama-plan.json"}.get(mode)
        if not project.get("scenes") and plan and (Path(root) / plan).is_file():
            return plan_preview_project(root, mode=mode)
        return project
    return plan_preview_project(root)


def _plan_stamp(root):
    """Hash director design inputs for a plan-only storyboard receipt.

    Do not include build/approval derivatives here: reference-resolution.json is
    produced by build, storyboard_keyframe entries are appended to reference-map
    by approve, and unrelated build-config settings must not invalidate visual
    approval. Source reference hashes/scopes are already part of each packet's
    content fingerprint; reference-map edits that change a packet are caught by
    the content check instead of invalidating every unrelated shot.
    """
    root = Path(root).resolve()
    rels = ("task/storyboard.json", "task/dance-composition.json", "task/drama/drama-plan.json",
            "task/art-direction.json", "master/transfer-plan.json")
    payload = {rel: (sha(root / rel) if (root / rel).is_file() else None) for rel in rels}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def _project_stamp(root, project):
    if isinstance(project, dict) and project.get("_preview_plan_only"):
        return _plan_stamp(root)
    return sha(Path(root) / "project.json")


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


def _dance_scene_job(root, project, scene):
    """(storyboard segment, Job descriptor) for a dance Scene; legacy index fallback kept."""
    sb = _load_optional_json(Path(root) / "task/storyboard.json")
    if not isinstance(sb, dict):
        return None, None
    seg, job = dance_jobs.segment_for_scene_id(sb, scene.get("id"))
    if isinstance(seg, dict):
        return seg, job
    try:
        explicit = dance_jobs.has_explicit_jobs(sb)
    except dance_jobs.DanceJobsError:
        return None, None
    if explicit:
        return None, None
    scenes = [s for s in (project.get("scenes") or []) if isinstance(s, dict)]
    sid = str(scene.get("id"))
    idx = next((i for i, row in enumerate(scenes) if str(row.get("id")) == sid), None)
    segments = [s for s in (sb.get("segments") or []) if isinstance(s, dict)]
    if idx is None or idx >= len(segments):
        return None, None
    try:
        jobs = dance_jobs.jobs_for_segment(segments[idx], idx + 1)
    except dance_jobs.DanceJobsError:
        return None, None
    return segments[idx], jobs[0]


def _dance_job_view(seg, job):
    """A legacy segment is returned unchanged; an explicit Job gets its local shot view."""
    if not isinstance(seg, dict) or job is None:
        return None
    if job.get("legacy_single_job"):
        return seg
    view = {k: v for k, v in seg.items() if k != "jobs"}
    view["id"] = job["id"]
    view["segment_id"] = job["segment_id"]
    view["seconds"] = job["seconds"]
    view["shots"] = list(job.get("shots") or [])
    view["_job_local"] = True
    for key in ("entry_preparation", "action_previsualization", "visual_dependencies", "continuity_mode"):
        if job.get(key) is not None:
            view[key] = job[key]
        else:
            view.pop(key, None)
    return view


def _dance_plan_part(root, scene, number, moment):
    sb = _load_optional_json(Path(root) / "task/storyboard.json")
    if not isinstance(sb, dict):
        return None
    seg, job = dance_jobs.segment_for_scene_id(sb, scene.get("id"))
    if seg is None or job is None:
        return None
    shots = [s for s in (job.get("shots") or []) if isinstance(s, dict)]
    if not (1 <= int(number) <= len(shots)):
        return None
    order = [str(s.get("shot_id") or s.get("id") or i + 1) for i, s in enumerate(shots)]
    out = {"source": "task/storyboard.json",
           "segment": {k: v for k, v in seg.items() if k not in ("shots", "jobs")},
           "shot": shots[int(number) - 1], "shot_order": order,
           "action_moment": (_action_identity(action_moment_spec(scene, number, moment))
                             if _is_action_moment(moment) else None)}
    if not job.get("legacy_single_job"):
        out["job"] = {"id": job["id"], "segment_id": job["segment_id"],
                      "index": job["job_index"], "seconds": job["seconds"]}
    return out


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
    msc = next((s for s in (master.get("scenes") or []) if isinstance(s, dict)
                and str(s.get("id")) == str(scene.get("id"))), None)
    if msc is None:
        return None
    loc = next((l for l in (master.get("locations") or []) if isinstance(l, dict)
                and str(l.get("id")) == str(msc.get("location"))), None)
    chars = {str(c.get("id")): c for c in (master.get("characters") or []) if isinstance(c, dict)}
    return {"source": "task/galgame/story-master.json",
            "scene": msc, "location": loc,
            "characters": [chars[str(cid)] for cid in (msc.get("characters") or []) if str(cid) in chars],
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
                    thesis_context = {k: v for k, v in thesis.items() if k != "visual_motif"}
                    film_context = {}
                    if thesis_context:
                        film_context["directorial_thesis"] = thesis_context
                    if p_scene.get("dramatic_change"):
                        film_context["scene_dramatic_change"] = p_scene["dramatic_change"]
                    return _compact({
                        "source": "task/drama/drama-plan.json",
                        "shot_id": order[idx],
                        "direction": shot_look(director_intent.explicit_intent("drama", plan),
                                               p_scene.get("scene_id"), order[idx]),
                        "film_context": film_context or None,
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
            seg, job = _dance_scene_job(root, project, scene)
            seg = _dance_job_view(seg, job) if seg is not None else None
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
                    direction = shot_look(director_intent.explicit_intent("dance", art or {}),
                                          seg.get("segment_id") or seg.get("id"),
                                          shot.get("id") or shot.get("shot_id"))
                    existing_look = direction.get("look") if isinstance(direction, dict) else None
                    film_fields = ("core_emotion", "remembered_image", "development", "spine",
                                   "visual_thesis", "audience_experience", "camera_language",
                                   "performance_grammar", "choreographic_arc", "spatial_design",
                                   "hero_visuals", "motifs", "fulcrum", "boundary_intent",
                                   "music_dramaturgy", "editing_grammar")
                    film_context = {k: (art or {}).get(k) for k in film_fields
                                    if (art or {}).get(k) not in (None, "", [], {})}
                    if isinstance(existing_look, dict):
                        film_context = {k: v for k, v in film_context.items() if k not in existing_look}
                    return _compact({
                        "source": "task/storyboard.json",
                        "shot_id": shot.get("id") or shot.get("shot_id"),
                        "direction": direction,
                        "film_context": film_context or None,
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


def _storyboard_segment(root, project, scene):
    """Job-local Shot timeline view for this Scene, if storyboard.json exists."""
    if root is None or project.get("mode") == "drama":
        return None
    seg, job = _dance_scene_job(root, project, scene)
    return _dance_job_view(seg, job) if seg is not None else None


def _storyboard_shot_numbers(root, project, scene):
    seg = _storyboard_segment(root, project, scene)
    if not isinstance(seg, dict):
        return None
    shots = [s for s in (seg.get("shots") or []) if isinstance(s, dict)]
    if not shots:
        return None
    if seg.get("_job_local"):
        return list(range(1, len(shots) + 1))
    numbers = []
    for pos, shot in enumerate(shots, 1):
        raw = shot.get("shot_number", shot.get("number", pos))
        if isinstance(raw, bool):
            raw = pos
        try:
            number = int(raw)
        except (TypeError, ValueError):
            number = pos
        numbers.append(number)
    return numbers


def _scene_shot_numbers(root, project, scene, *, framing=False):
    """Planned Shot numbers: director storyboard, plan preview view, then prompt fallback."""
    # A framing board covers the whole director plan. Explicit real-still
    # packets address the actual compiled prompt blocks (including split Jobs).
    if framing and root is not None and project.get("mode") == "drama":
        part = _drama_plan_part(root, scene, 1, "entry")
        if part:
            return list(range(1, len(part["shot_order"]) + 1))
    known = _storyboard_shot_numbers(root, project, scene)
    if known is not None:
        return known
    planned = scene.get("_preview_shot_numbers")
    if isinstance(planned, list) and planned:
        try:
            return [int(n) for n in planned]
        except (TypeError, ValueError):
            return None
    prompt = _scene_prompt(scene)
    if prompt.strip():
        return sorted(shot_blocks(prompt)[1])
    return None


def _director_shot_block(root, project, scene, number):
    """Fallback when no compiled H3 prompt exists: read the director plan's own Shot."""
    seg = _storyboard_segment(root, project, scene)
    if isinstance(seg, dict):
        shots = [s for s in (seg.get("shots") or []) if isinstance(s, dict)]
        pos = int(number) - 1
        if 0 <= pos < len(shots):
            return {"source": json.dumps(shots[pos], ensure_ascii=False, sort_keys=True),
                    "director_shot_id": shots[pos].get("id") or shots[pos].get("shot_id"),
                    "fallback": "task/storyboard.json"}
    mode = (project or {}).get("mode")
    if mode:
        try:
            part = _director_content_plan(root, scene, number, "entry", mode)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            part = None
        if isinstance(part, dict):
            shot = part.get("shot") if isinstance(part.get("shot"), dict) else None
            if shot is None:
                shot = part.get("segment") if isinstance(part.get("segment"), dict) else None
            if shot is None:
                shot = part.get("scene") if isinstance(part.get("scene"), dict) else None
            if isinstance(shot, dict):
                return {"source": json.dumps(shot, ensure_ascii=False, sort_keys=True),
                        "director_shot_id": shot.get("id") or shot.get("shot_id"),
                        "fallback": part.get("source") or "director plan"}
    return None


def content_fingerprint(root, project, scene, number, moment="entry", *, plan_only=None):
    """Stable director-content fingerprint for one preview still (P0-E).

    Binds what the still depicts: job/shot/moment, action-moment identity, ratio, the content
    hashes of non-action references, the director-authored plan subtree of the project's route
    (drama-plan / storyboard.json / transfer-plan.json / story-master.json), and — for compiled
    projects only — the compiled prompt fields (normalized so <Picture N> renumbering and
    action_storyboard usage clauses do not count). When a still is designed before H3 prompts
    exist (plan_only), its authority is the director plan and reference images, so prompt fields
    are not part of the fingerprint. This prevents silently reusing a still after its visual
    design changed without making storyboard creation depend on the final video prompt.
    """
    root = Path(root).resolve()
    prompt = _scene_prompt(scene)
    if plan_only is None:
        plan_only = (not prompt.strip()) or bool(scene.get("_preview_plan_only"))
    if prompt.strip() and not plan_only:
        fields, shots = shot_blocks(prompt)
    else:
        fields, shots = {}, {}
    shot = shots.get(number)
    if shot is None:
        shot = _director_shot_block(root, project, scene, number)
    if shot is None and plan_only and prompt.strip():
        # Legacy projects without a director timeline have only the authored prompt.
        fields, shots = shot_blocks(prompt)
        shot = shots.get(number)
        plan_only = False
    if shot is None:
        raise ValueError(f"{scene['id']}: no Shot {number}")
    refs = ref_paths(root, project, scene)
    payload = {
        "schema": "storyboard-content/v5-plan-only" if plan_only else "storyboard-content/v4",
        "job": scene["id"], "shot": int(number), "moment": moment,
        "action_moment": (_action_identity(action_moment_spec(scene, number, moment))
                          if _is_action_moment(moment) else None),
        "ratio": _ratio(project, scene),
        "refs": _stable_refs(refs),
        "native_frames": {k: (scene.get(k), sha(root / scene[k]))
                          for k in ("first_frame", "last_frame") if scene.get(k)},
    }
    if not plan_only:
        payload["prompt"] = {
            "shot_source": _strip_action_ref_clauses(_normalize_prompt_refs(shot["source"], refs)),
            "subject_definitions": _strip_action_ref_clauses(
                _normalize_prompt_refs(fields.get("subject_definitions", ""), refs)),
            "retention_analysis": _strip_action_ref_clauses(
                _normalize_prompt_refs(fields.get("retention_analysis", ""), refs)),
        }
    plan_part = _director_content_plan(root, scene, number, moment, project.get("mode"))
    if plan_part is not None:
        payload["plan"] = plan_part
    still_part = _still_context(root, project, scene, number, moment)
    if still_part is not None:
        # Neighbour summaries / whole-work context are writing context in the packet; they do
        # not rewrite this shot's own rendered content. Dropping them here keeps a neighbour or
        # global thesis wording edit from invalidating an unchanged shot's still.
        still_part = {k: v for k, v in still_part.items()
                      if k not in ("previous_shot", "next_shot", "film_context")}
        payload["still_context"] = still_part
    block = _shot_block(scene, number)
    if block and block.get("depends_on"):
        # A cross-Shot declaration binds what this still may inherit. Stills without one keep their v4 hash.
        payload["visual_dependencies"] = block
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()


def packet(root, project, scene, number, moment="entry", *, preview_key=None):
    if moment not in ("entry", "hero", "exit") and not _is_action_moment(moment):
        raise ValueError("Unknown preview moment")
    node_key = preview_key or _planned_key(root, project, scene["id"], number, moment)
    prompt_text = _scene_prompt(scene)
    if prompt_text.strip():
        fields, shots = shot_blocks(prompt_text)
    else:
        fields, shots = {}, {}
    shot = shots.get(number)
    if shot is None:
        shot = _director_shot_block(root, project, scene, number)
    if shot is None:
        raise ValueError(f"{scene['id']}: no Shot {number}")
    action = action_moment_spec(scene, number, moment) if _is_action_moment(moment) else None
    refmap = root / "task/reference-map.json"
    resolution_file = (project.get("reference_resolution") or {}).get("file")
    layers = _still_brief_section("layers")
    context_note = _still_brief_section("context")
    if action is not None:
        instruction = _still_brief_section("action").format(
            action_id=action["id"], purpose=action.get("purpose"), shot=number,
            scene_time=action.get("scene_time"), job_local_time=action.get("job_local_time"),
            note_clause=(f" — {action['note']}" if action.get("note") else ""),
            layers=layers, context=context_note)
    else:
        instruction = _still_brief_section("shot").format(layers=layers, context=context_note)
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
    # Cross-Shot dependencies are resolved and narrowed here, once, so the author writes <imageN> against
    # the inputs this still really gets. Only stills that declare them gain the key: every other packet
    # stays byte-identical to a draft prepared before the continuity contract.
    node = {"key": node_key, "job": scene["id"], "kind": "action" if action is not None
            else "shot", "_scene": scene, "shot": int(number),
            "moment": moment if action is not None else None}
    visual_deps = []
    if any(dep["kind"] == "visual" for dep in sc.declared_dependencies(node)):
        visual_deps = _visual_dependencies(root, project, scene, number, moment, action, key=node_key)
        passed = [dep for dep in visual_deps if dep["passed"]]
        for rank, dep in enumerate(passed, 1):
            dep["input_index"] = len(refs_list) + len(native_frames) + len(action_deps) + rank
        if passed:
            instruction += (" Cross-Shot dependency inputs (selected upstream stills of other Shots): "
                            + "; ".join(f"<image{dep['input_index']}> = {dep['source_key']}"
                                        + (f" (inherit only: {', '.join(dep['inherit'])})"
                                           if dep["inherit"] else "")
                                        for dep in passed) + ".")
    plan_part = _compact(_director_content_plan(root, scene, number, moment, project.get("mode")))
    result = {"purpose": "preview_only", "job": scene["id"], "shot": number, "moment": moment,
              "action_moment": action, "action_dependencies": action_deps,
              "director_plan": plan_part,
              "director_still_context": _still_context(root, project, scene, number, moment),
              "content_fingerprint": content_fingerprint(root, project, scene, number, moment),
              "prompt_sha256": hashlib.sha256(prompt_text.encode()).hexdigest(),
              "reference_map_sha256": sha(refmap) if refmap.is_file() else None,
              "reference_resolution_sha256": sha(root / resolution_file) if resolution_file else None,
              "ratio": _ratio(project, scene), "references": refs_list,
              "native_frames": native_frames,
              "subject_definitions": fields.get("subject_definitions", ""),
              "retention_analysis": fields.get("retention_analysis", ""),
              "shot_source": shot,
              "instruction": instruction}
    if visual_deps:
        result["visual_dependencies"] = visual_deps
    return result


def _base_items(project, root, *, framing=False):
    """Action moments plus one shot-level placeholder per plain Shot (no moment choice yet)."""
    rows = []
    for scene in project.get("scenes") or []:
        numbers = _scene_shot_numbers(root, project, scene, framing=framing)
        if numbers is None:
            raise ValueError(f"{scene.get('id')}: no planned shots; provide a director plan or prompt")
        for n in numbers:
            acts = action_moments(scene, n)
            if acts:
                for m in acts:
                    moment = ACTION_MOMENT_PREFIX + m["id"]
                    rows.append({"job": scene["id"], "shot": n, "moment": moment,
                                 "key": _key(scene["id"], n, moment), "base_key": _key(scene["id"], n),
                                 "action_moment": m})
            else:
                base = _key(scene["id"], n)
                rows.append({"job": scene["id"], "shot": n, "moment": None,
                             "key": base, "base_key": base, "action_moment": None})
    return rows


def _runtime_needs(root, project):
    root = Path(root).resolve()
    needs = []
    resolution_file = (project.get("reference_resolution") or {}).get("file")
    if resolution_file and (root / resolution_file).is_file():
        doc = read_json(root / resolution_file)
        for target, segment in ((doc.get("segments") or {}) if isinstance(doc, dict) else {}).items():
            for ref in (segment or {}).get("references") or []:
                if not isinstance(ref, dict) or ref.get("status") != "pending" or not ref.get("source_job"):
                    continue
                mode = (ref.get("capture") or {}).get("mode") or "end"
                needs.append((target, ref.get("source_job"), mode))
    else:
        rm = _load_optional_json(root / "task/reference-map.json") or {}
        for target, segment in (rm.get("per_segment") or {}).items():
            if not isinstance(segment, dict):
                continue
            for ref in segment.get("runtime_refs") or []:
                if not isinstance(ref, dict) or not ref.get("source_job"):
                    continue
                mode = (ref.get("capture") or {}).get("mode") or "end"
                needs.append((target, ref.get("source_job"), mode))
    return list(dict.fromkeys(needs))


def _auto_moment_plan(root, project, default_moment="hero"):
    """Minimum still moments per plain Shot, derived only from declared runtime dependencies.

    One Shot may legitimately need both its entry and exit stills in the same project:
    a single key stores the primary moment, extra moments get a ``-<moment>`` suffix.
    Mid-segment captures (e.g. capture.mode=seconds) are never mislabeled as entry/exit.
    """
    rows = _base_items(project, root)
    known_jobs = {row["job"] for row in rows}
    plain_by_job, plan = {}, {}
    for row in rows:
        if row.get("action_moment") is not None:
            continue
        plain_by_job.setdefault(row["job"], []).append(row)
        plan[row["base_key"]] = [default_moment]
    for target, source, mode in _runtime_needs(root, project):
        if mode not in ("start", "end"):
            continue
        if source not in known_jobs:
            raise ValueError(f"{target}: runtime dependency refers to missing source Job {source}")
        plain = plain_by_job.get(source) or []
        if not plain:
            raise ValueError(f"{target}: runtime dependency needs a shot-level still from {source}, "
                             "but only action moments are planned")
        chosen = plain[0] if mode == "start" else plain[-1]
        moment = "entry" if mode == "start" else "exit"
        cur = plan[chosen["base_key"]]
        if cur == [default_moment] and default_moment == "hero":
            cur = [moment]
        elif moment not in cur:
            cur = cur + [moment]
        order = {"entry": 0, "exit": 1, "hero": 2}
        plan[chosen["base_key"]] = sorted(cur, key=lambda m: order.get(m, 9))
    return plan


def preview_moment_plan(root, project, default_moment="hero"):
    """Choose each planned still's moment(s) before any prompt packet is authored.

    Reads only the director's declared runtime dependencies. Shots with no such
    handoff keep one hero still; a Job's first/last plain Shot gets entry/exit
    when later Jobs consume it, including both moments when both are needed.
    """
    return _auto_moment_plan(Path(root).resolve(), project, default_moment)


def _planned_key(root, project, job, shot, moment, moment_plan=None):
    """Manifest/packet key for one moment; primary keeps the legacy base key."""
    if _is_action_moment(moment):
        return _key(job, shot, moment)
    base = _key(job, shot)
    if moment_plan is None:
        if root is None:
            return base
        try:
            moment_plan = _auto_moment_plan(Path(root).resolve(), project, "hero")
        except (OSError, ValueError, KeyError, TypeError):
            moment_plan = {}
    moments = moment_plan.get(base) or []
    if len(moments) <= 1:
        return base
    return base if moment is None or moment == moments[0] else f"{base}-{moment}"


def expected_items(project, root=None, moment_plan=None, default_moment=None, single_moment=False):
    """Every preview still the current project requires, in editorial order.

    With project files available (``root``), plain Shots use the declared runtime
    dependency plan: hero by default, entry/exit where consumed, two moments for
    the same Shot when both are required.  ``single_moment`` is for framing-only
    consumers such as lineart; callers without ``root`` keep the legacy single
    Shot-level row shape.
    """
    rows = []
    base_rows = _base_items(project, root, framing=single_moment)
    auto_plan = None
    if not single_moment and root is not None and moment_plan is None:
        auto_plan = _auto_moment_plan(Path(root).resolve(), project, default_moment or "hero")
    for row in base_rows:
        if row.get("action_moment") is not None:
            rows.append(row)
            continue
        base = row["base_key"]
        if single_moment:
            moments = [default_moment or "hero"]
        elif root is None:
            moments = [None]
        else:
            plan = auto_plan if moment_plan is None else moment_plan
            moments = list((plan or {}).get(base) or [default_moment or "hero"])
        for moment in moments:
            key = base if moment is None or moment == moments[0] else f"{base}-{moment}"
            rows.append({"job": row["job"], "shot": row["shot"], "moment": moment,
                         "key": key, "base_key": base, "action_moment": None})
    return rows


_LINEART_TIMECODE = re.compile(r"^(?:(\d{1,2}):)?(\d{1,2}):(\d{2}(?:\.\d{1,3})?)$")
_LINEART_TIME_TOL = 1e-6


def _lineart_shot_span(start, end):
    """Positive finite duration for a start/end pair, else None."""
    if isinstance(start, bool) or isinstance(end, bool):
        return None
    try:
        a, b = float(start), float(end)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(a) and math.isfinite(b)) or b <= a:
        return None
    return round(b - a, 6)


def _lineart_shot_ranges(doc):
    """Shot id -> shot-local duration in seconds, derived from the director plan.

    Dance storyboards carry segment-clock ``start``/``end`` on each Shot; its
    shot-local range is 0..(end-start). Drama Shots carry ``duration_estimate``;
    a single-shot Job's ``scene_time_range`` is a fallback. No guessed timing.
    """
    ranges = {}
    if isinstance(doc.get("segments"), list):
        for seg in doc.get("segments") or []:
            if not isinstance(seg, dict):
                continue
            for shot in seg.get("shots") or []:
                if not isinstance(shot, dict):
                    continue
                sid = str(shot.get("id") or shot.get("shot_id") or "").strip()
                span = _lineart_shot_span(shot.get("start"), shot.get("end"))
                if sid and span:
                    ranges[sid] = span
    if not ranges and isinstance(doc.get("scenes"), list):
        single_job_spans = {}
        for scene in doc.get("scenes") or []:
            if not isinstance(scene, dict):
                continue
            for job in scene.get("jobs") or []:
                if not isinstance(job, dict):
                    continue
                refs = job.get("shot_refs") or ([job.get("shot_id")] if job.get("shot_id") else [])
                refs = [str(x).strip() for x in refs if isinstance(x, str) and x.strip()]
                tr = job.get("scene_time_range")
                span = None
                if isinstance(tr, (list, tuple)) and len(tr) == 2:
                    span = _lineart_shot_span(tr[0], tr[1])
                elif isinstance(tr, dict):
                    span = _lineart_shot_span(tr.get("start"), tr.get("end"))
                if span and len(refs) == 1:
                    single_job_spans.setdefault(refs[0], span)
            for shot in scene.get("shots") or []:
                if not isinstance(shot, dict):
                    continue
                sid = str(shot.get("shot_id") or shot.get("id") or "").strip()
                if not sid:
                    continue
                span = _lineart_shot_span(shot.get("start"), shot.get("end"))
                if not span and isinstance(shot.get("duration_estimate"), dict):
                    de = shot["duration_estimate"]
                    for key in ("target", "max", "min"):
                        value = de.get(key)
                        if isinstance(value, (int, float)) and not isinstance(value, bool):
                            try:
                                value_f = float(value)
                            except (TypeError, ValueError):
                                continue
                            if math.isfinite(value_f) and value_f > 0:
                                span = round(value_f, 6)
                                break
                if not span:
                    span = single_job_spans.get(sid)
                if span:
                    ranges[sid] = span
    return ranges


def _lineart_time_seconds(value, where, field="time_position"):
    """Normalize an image-annotation time to shot-local seconds.

    Accepted forms: non-negative finite number (seconds from Shot start) or
    timecode ``MM:SS[.mmm]`` / ``HH:MM:SS[.mmm]``. This is a storyboard
    annotation time, not an H3 exact temporal control claim.
    """
    if isinstance(value, bool):
        raise ValueError(f"{where}.{field} must be seconds or a timecode string")
    if isinstance(value, (int, float)):
        seconds = float(value)
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError(f"{where}.{field} must be a finite non-negative number")
        return round(seconds, 6)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where}.{field} must be seconds or a timecode string")
    text = value.strip()
    match = _LINEART_TIMECODE.fullmatch(text)
    if not match:
        raise ValueError(f"{where}.{field} timecode must be MM:SS.mmm or HH:MM:SS.mmm, got {text!r}")
    hours, minutes, sec_text = match.groups()
    sec = float(sec_text)
    if sec >= 60 or (hours is not None and int(minutes) >= 60):
        raise ValueError(f"{where}.{field} has out-of-range minutes/seconds: {text!r}")
    seconds = (int(hours) * 3600 if hours is not None else 0) + int(minutes) * 60 + sec
    return round(seconds, 6)


def _lineart_time_phase(seconds, duration):
    if seconds <= _LINEART_TIME_TOL:
        return "entry"
    if duration - seconds <= _LINEART_TIME_TOL:
        return "exit"
    return "mid"


_LINEART_MIN_PANELS = 2
_LINEART_WHY_MIN_LEN = 6
_LINEART_CAMERA_MOVES = {
    "static", "dolly_in", "dolly_out", "pan", "tilt", "tracking", "orbit", "crane", "other",
}
_LINEART_PANEL_REQUIRED = (
    "shot_id", "time_start", "time_end", "shot_size", "camera_position",
    "camera_movement", "characters", "blocking", "action", "continuity",
)
_LINEART_CHARACTER_REQUIRED = ("label", "position", "orientation", "action")
_LINEART_CAMERA_REQUIRED = ("type", "direction", "path", "end_framing")
_LINEART_GAP_REASON_FIELD = "time_gap_reason"


def _lineart_shot_context(doc):
    """Shot id -> {job, order} from the director plan itself (no preview rows)."""
    context = {}
    order = 0
    if isinstance(doc.get("segments"), list):
        for seg in doc.get("segments") or []:
            if not isinstance(seg, dict):
                continue
            seg_id = str(seg.get("id") or seg.get("segment_id") or "").strip()
            shot_ids = []
            for shot in seg.get("shots") or []:
                if not isinstance(shot, dict):
                    continue
                sid = str(shot.get("id") or shot.get("shot_id") or "").strip()
                if sid:
                    shot_ids.append(sid)
                    context[sid] = {"job": None, "order": order}
                    order += 1
            for job in seg.get("jobs") or []:
                if not isinstance(job, dict):
                    continue
                jid = str(job.get("id") or job.get("job_id") or "").strip()
                refs = job.get("shots") or job.get("shot_refs") or []
                for sid in refs:
                    if isinstance(sid, str) and sid.strip() in context:
                        context[sid.strip()]["job"] = jid
            if seg_id:
                for sid in shot_ids:
                    if not context[sid].get("job"):
                        context[sid]["job"] = seg_id
    elif isinstance(doc.get("scenes"), list):
        for scene in doc.get("scenes") or []:
            if not isinstance(scene, dict):
                continue
            scene_id = str(scene.get("scene_id") or scene.get("id") or "").strip()
            shot_ids = []
            for shot in scene.get("shots") or []:
                if not isinstance(shot, dict):
                    continue
                sid = str(shot.get("shot_id") or shot.get("id") or "").strip()
                if sid:
                    shot_ids.append(sid)
                    context[sid] = {"job": None, "order": order}
                    order += 1
            for job in scene.get("jobs") or []:
                if not isinstance(job, dict):
                    continue
                jid = str(job.get("job_id") or job.get("id") or "").strip()
                refs = job.get("shot_refs") or ([job.get("shot_id")] if job.get("shot_id") else [])
                for sid in refs:
                    if isinstance(sid, str) and sid.strip() in context:
                        context[sid.strip()]["job"] = jid
            if scene_id:
                for sid in shot_ids:
                    if not context[sid].get("job"):
                        context[sid]["job"] = scene_id
    return context


def _lineart_panels_sha(panels):
    canonical = json.dumps(panels, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _lineart_sequence_phase(panels, duration):
    first_start = panels[0]["time_start_seconds"]
    if first_start <= _LINEART_TIME_TOL:
        return "entry"
    last = panels[-1]
    if last["shot_id"] == panels[0]["shot_id"] and duration - last["time_end_seconds"] <= _LINEART_TIME_TOL:
        return "exit"
    return _lineart_time_phase(first_start, duration)


def _lineart_fp_moment(row):
    panels_sha = str(row.get("panels_sha256") or "")
    why = str(row.get("why_text_insufficient") or "")
    purpose = str(row.get("purpose") or "")
    why_sha = hashlib.sha256(why.encode("utf-8")).hexdigest()[:12]
    purpose_sha = hashlib.sha256(purpose.encode("utf-8")).hexdigest()[:12]
    return (f"keyframe:{row.get('keyframe_id') or row.get('id') or ''}"
            f"@{float(row.get('time_position_seconds') or 0.0):.3f}"
            f"|panels:{panels_sha[:16]}|why:{why_sha}|purpose:{purpose_sha}")


def _lineart_panel_spec(panel, where, ranges, context):
    if not isinstance(panel, dict):
        raise ValueError(f"{where} must be an object")
    missing = [key for key in _LINEART_PANEL_REQUIRED if key not in panel]
    if missing:
        raise ValueError(f"{where} missing required fields: {', '.join(missing)}")
    for field in ("shot_id", "shot_size", "camera_position", "blocking", "action", "continuity"):
        if not isinstance(panel.get(field), str) or not panel[field].strip():
            raise ValueError(f"{where}.{field} must be a non-empty string")
    shot_id = panel["shot_id"].strip()
    duration = ranges.get(shot_id)
    if duration is None:
        raise ValueError(f"{where}.shot_id {shot_id!r} has no timed range in the director plan")
    start = _lineart_time_seconds(panel.get("time_start"), where, "time_start")
    end = _lineart_time_seconds(panel.get("time_end"), where, "time_end")
    if end <= start + _LINEART_TIME_TOL:
        raise ValueError(f"{where}.time_end={end:g}s must be after time_start={start:g}s")
    if end > duration + _LINEART_TIME_TOL:
        raise ValueError(f"{where}.time_end={end:g}s is outside shot {shot_id!r} range 0..{duration:g}s")
    movement = panel.get("camera_movement")
    if not isinstance(movement, dict):
        raise ValueError(f"{where}.camera_movement must be an object")
    missing = [key for key in _LINEART_CAMERA_REQUIRED if key not in movement]
    if missing:
        raise ValueError(f"{where}.camera_movement missing required fields: {', '.join(missing)}")
    for field in ("type", "direction", "path", "end_framing"):
        if not isinstance(movement.get(field), str) or not movement[field].strip():
            raise ValueError(f"{where}.camera_movement.{field} must be a non-empty string")
    move_type = movement["type"].strip().lower()
    if move_type not in _LINEART_CAMERA_MOVES:
        raise ValueError(f"{where}.camera_movement.type must be one of {sorted(_LINEART_CAMERA_MOVES)}")
    characters = panel.get("characters")
    if not isinstance(characters, list):
        raise ValueError(f"{where}.characters must be an array")
    labels, char_specs = set(), []
    for j, char in enumerate(characters):
        cwhere = f"{where}.characters[{j}]"
        if not isinstance(char, dict):
            raise ValueError(f"{cwhere} must be an object")
        missing = [key for key in _LINEART_CHARACTER_REQUIRED if key not in char]
        if missing:
            raise ValueError(f"{cwhere} missing required fields: {', '.join(missing)}")
        for field in _LINEART_CHARACTER_REQUIRED:
            if not isinstance(char.get(field), str) or not char[field].strip():
                raise ValueError(f"{cwhere}.{field} must be a non-empty string")
        label = char["label"].strip()
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,7}", label):
            raise ValueError(f"{cwhere}.label must be a stable short cast label such as A, B, C")
        if label in labels:
            raise ValueError(f"{where}.characters duplicate label: {label}")
        labels.add(label)
        char_specs.append({"label": label, "position": char["position"].strip(),
                           "orientation": char["orientation"].strip(),
                           "action": char["action"].strip()})
    gap_reason = panel.get(_LINEART_GAP_REASON_FIELD)
    if gap_reason is not None:
        if not isinstance(gap_reason, str) or not gap_reason.strip():
            raise ValueError(f"{where}.{_LINEART_GAP_REASON_FIELD} must be a non-empty string when present")
        gap_reason = gap_reason.strip()
    return {
        "shot_id": shot_id,
        "time_start": panel["time_start"],
        "time_end": panel["time_end"],
        "time_start_seconds": start,
        "time_end_seconds": end,
        "shot_duration": duration,
        "shot_size": panel["shot_size"].strip(),
        "camera_position": panel["camera_position"].strip(),
        "camera_movement": {
            "type": move_type,
            "direction": movement["direction"].strip(),
            "path": movement["path"].strip(),
            "end_framing": movement["end_framing"].strip(),
        },
        "characters": char_specs,
        "blocking": panel["blocking"].strip(),
        "action": panel["action"].strip(),
        "continuity": panel["continuity"].strip(),
        **({_LINEART_GAP_REASON_FIELD: gap_reason} if gap_reason else {}),
    }


def _director_plan_path(root, project=None):
    """The director plan that owns explicit lineart keyframe selection."""
    root = Path(root)
    mode = (project or {}).get("mode") if isinstance(project, dict) else None
    if mode == "drama" or (mode is None and (root / "task" / "drama" / "drama-plan.json").is_file()):
        candidates = [root / "task" / "drama" / "drama-plan.json",
                      root / "task" / "drama-plan.json"]
    else:
        candidates = [root / "task" / "storyboard.json"]
    for path in candidates:
        if path.is_file():
            return path
    return candidates[0]


def lineart_keyframe_specs(root, project=None):
    """Explicit director-selected cinematic storyboard sequences that alone may request lineart.

    Text-only shots and shots without a selected sequence never imply an image.
    Each entry is a multi-panel storyboard sheet (at least two ordered panels)
    inside one planned Job: concrete shots, shot-local panel time ranges,
    framing, physical camera position/movement, cast positions/orientation,
    blocking/action and panel-to-panel continuity. The entry also carries a
    concrete purpose and why text/existing references are insufficient.
    """
    path = _director_plan_path(root, project)
    if not path.is_file():
        return []
    doc = read_json(path)
    if not isinstance(doc, dict):
        raise ValueError(f"{path}: director plan must be a JSON object")
    raw = doc.get("lineart_keyframes")
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("lineart_keyframes must be an array")
    ranges = _lineart_shot_ranges(doc)
    context = _lineart_shot_context(doc)
    specs, seen = [], set()
    for index, item in enumerate(raw):
        where = f"lineart_keyframes[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{where} must be an object")
        missing = [key for key in ("id", "shot_id", "purpose", "why_text_insufficient", "subject", "scene", "panels")
                   if key not in item or item.get(key) in (None, "", [])]
        if missing:
            raise ValueError(f"{where} missing required fields: {', '.join(missing)}")
        kid = str(item.get("id") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", kid):
            raise ValueError(f"{where}.id must match [A-Za-z0-9_-]{{1,48}}")
        if kid in seen:
            raise ValueError(f"duplicate lineart keyframe id: {kid}")
        seen.add(kid)
        for field in ("shot_id", "purpose", "why_text_insufficient", "subject", "scene"):
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ValueError(f"{where}.{field} must be a non-empty string")
        if len(item["purpose"].strip()) < 4:
            raise ValueError(f"{where}.purpose must state the concrete visual control "
                             "problem this storyboard solves")
        why = item["why_text_insufficient"].strip()
        if len(why) < _LINEART_WHY_MIN_LEN:
            raise ValueError(f"{where}.why_text_insufficient must explain concretely why text direction "
                             "and existing references are insufficient")
        shot_id = item["shot_id"].strip()
        if shot_id not in ranges:
            raise ValueError(f"{where}.shot_id={shot_id!r} has no timed range in the director plan")
        panels_raw = item.get("panels")
        if not isinstance(panels_raw, list):
            raise ValueError(f"{where}.panels must be an array")
        if len(panels_raw) < _LINEART_MIN_PANELS:
            raise ValueError(f"{where}.panels must contain at least {_LINEART_MIN_PANELS} ordered panels; "
                             "a single image is not a cinematic storyboard sequence")
        panels = []
        prev = None
        for j, panel in enumerate(panels_raw):
            spec_panel = _lineart_panel_spec(panel, f"{where}.panels[{j}]", ranges, context)
            pshot = spec_panel["shot_id"]
            if pshot not in context:
                raise ValueError(f"{where}.panels[{j}].shot_id {pshot!r} is not in the director plan")
            if context[pshot]["job"] != context[shot_id]["job"]:
                raise ValueError(f"{where}.panels[{j}] belongs to Job {context[pshot]['job']!r}, "
                                 f"but the storyboard anchor shot belongs to Job {context[shot_id]['job']!r}; "
                                 "split into one storyboard sheet per Job")
            if prev is not None:
                prev_order = context[prev["shot_id"]]["order"]
                cur_order = context[pshot]["order"]
                if cur_order < prev_order:
                    raise ValueError(f"{where}.panels[{j}] goes backwards in Shot order")
                if pshot == prev["shot_id"]:
                    if spec_panel["time_start_seconds"] < prev["time_end_seconds"] - _LINEART_TIME_TOL:
                        raise ValueError(f"{where}.panels[{j}] starts before the previous panel ends "
                                         f"within shot {pshot!r}")
                    if (spec_panel["time_start_seconds"] > prev["time_end_seconds"] + _LINEART_TIME_TOL
                            and not spec_panel.get(_LINEART_GAP_REASON_FIELD)):
                        raise ValueError(f"{where}.panels[{j}] leaves a same-shot time gap after "
                                         f"panel {j - 1}; explain the intentional pause/jump with "
                                         f"{_LINEART_GAP_REASON_FIELD}")
                elif cur_order == prev_order:
                    raise ValueError(f"{where}.panels[{j}] order is ambiguous")
                # Across a Shot change, panel time is Shot-local and may legitimately reset/jump.
            panels.append(spec_panel)
            prev = spec_panel
        if panels[0]["shot_id"] != shot_id:
            raise ValueError(f"{where}.shot_id must equal panels[0].shot_id ({panels[0]['shot_id']!r})")
        anchor_duration = ranges[shot_id]
        first = panels[0]
        panels_sha = _lineart_panels_sha(panels)
        specs.append({
            "id": kid,
            "shot_id": shot_id,
            "time_position": first["time_start"],
            "time_position_seconds": first["time_start_seconds"],
            "time_position_label": f"{first['time_start_seconds']:.3f}",
            "moment": _lineart_sequence_phase(panels, anchor_duration),
            "shot_duration": anchor_duration,
            "purpose": item["purpose"].strip(),
            "why_text_insufficient": why,
            "subject": item["subject"].strip(),
            "scene": item["scene"].strip(),
            "panels": panels,
            "panel_count": len(panels),
            "panels_sha256": panels_sha,
        })
    return specs


def _planned_lineart_shot_index(root, project):
    """Map planned director shot ids to their single-moment preview item."""
    index = {}
    for item in expected_items(project, root=root, single_moment=True, default_moment="entry"):
        if item.get("action_moment") is not None:
            continue
        scene = next((s for s in project.get("scenes") or [] if s.get("id") == item["job"]), None)
        if scene is None:
            continue
        shot_id = _planned_lineart_shot_id(root, project, scene, item["shot"])
        index.setdefault(shot_id, item)
    return index


def lineart_preview_items(root, project):
    """Expected lineart rows are explicitly selected keyframes, never all shots."""
    planned = _planned_lineart_shot_index(root, project)
    rows = []
    for spec in lineart_keyframe_specs(root, project):
        item = planned.get(spec["shot_id"])
        extra = {
            "keyframe_id": spec["id"], "shot_id": spec["shot_id"],
            "time_position": spec["time_position"],
            "time_position_seconds": spec["time_position_seconds"],
            "shot_duration": spec["shot_duration"],
            "purpose": spec["purpose"], "why_text_insufficient": spec["why_text_insufficient"],
            "subject": spec["subject"], "keyframe_scene": spec["scene"],
            "panels": spec["panels"], "panel_count": spec["panel_count"],
            "panels_sha256": spec["panels_sha256"],
        }
        if item is None:
            rows.append({"job": None, "shot": None, "moment": "entry",
                         "key": f"unknown-lineart-{safe_id(spec['id'])}",
                         "base_key": f"unknown-lineart-{safe_id(spec['id'])}",
                         "action_moment": None, **extra})
            continue
        base = _key(item["job"], item["shot"])
        rows.append({"job": item["job"], "shot": int(item["shot"]), "moment": spec["moment"],
                     "key": f"{base}-lk-{safe_id(spec['id'])}", "base_key": base,
                     "action_moment": None, **extra})
    return rows


def preview_items(root, project, manifest):
    """Still preview covers planned stills; lineart covers only selected keyframes."""
    lineart = isinstance(manifest, dict) and manifest.get("asset_kind") == LINEART_ASSET_KIND
    if lineart:
        return lineart_preview_items(root, project)
    return expected_items(project, root=root)


def _lineart_asset_map(root):
    """Registered storyboard_lineart assets keyed by asset_id (from assets/manifest.json)."""
    path = Path(root) / "assets" / "manifest.json"
    if not path.is_file():
        return {}
    try:
        doc = read_json(path)
    except (OSError, ValueError):
        return {}
    rows = doc.get("assets") if isinstance(doc, dict) else doc
    if not isinstance(rows, list):
        return {}
    return {str(a.get("asset_id")): a for a in rows
            if isinstance(a, dict) and a.get("kind") == LINEART_ASSET_KIND and a.get("asset_id")}


def _planned_lineart_shot_id(root, project, scene, number):
    """Director shot id for a planned shot; legacy prompts fall back to <Job>-SH<NN>."""
    try:
        block = _director_shot_block(root, project, scene, number)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        block = None
    sid = block.get("director_shot_id") if isinstance(block, dict) else None
    if sid:
        return str(sid)
    return f"{scene.get('id')}-SH{int(number):02d}"


def _lineart_asset_path(root, value):
    """A lineart asset may live under assets/ or previews/storyboard/; reject anything else."""
    if not isinstance(value, str) or not value:
        raise ValueError("empty lineart file path")
    path = (Path(root) / value).resolve()
    allowed = ((Path(root) / "assets").resolve(), (Path(root) / "previews" / "storyboard").resolve())
    if not any(path.is_relative_to(base) for base in allowed):
        raise ValueError("lineart image must live under assets/ or previews/storyboard")
    if not path.is_file():
        raise ValueError(f"lineart image missing: {value}")
    return path


def lineart_bindings(root, project, rows):
    """Expose compiled Picture authority separately from preview coverage. No inference."""
    rel = (project.get("reference_resolution") or {}).get("file")
    if not rel:
        return {"status": "NOT_COMPILED", "next": "按 Job 在 task/reference-map.json 声明 camera_composition 软参考"}
    path = (Path(root) / rel).resolve()
    if not path.is_relative_to(Path(root).resolve()) or not path.is_file():
        return {"status": "UNAVAILABLE", "file": rel}
    resolution = _load_optional_json(path)
    if not isinstance(resolution, dict) or not isinstance(resolution.get("segments"), dict):
        return {"status": "UNAVAILABLE", "file": rel}
    segments = resolution["segments"]
    bindings = []
    for row in rows:
        refs = (segments.get(row["job"]) or {}).get("references") or []
        # Older builds used the global Picture key as asset_id. A label alone
        # cannot establish identity; only accept that form with matching bytes.
        matches = [ref for ref in refs if ref.get("file") == row["image"] and
                   (ref.get("asset_id") == row["asset_id"] or
                    (re.fullmatch(r"(?:<Picture [1-9][0-9]*>(?:#\d+)?)?", str(ref.get("asset_id") or ""))
                     and ref.get("file_sha256") == row["sha256"]))]
        ref = matches[0] if len(matches) == 1 else {}
        roles = {ref.get("role"), *(ref.get("roles") or [])}
        bound = (LINEART_SHOT_REF_ROLE in roles and bool(ref.get("picture_label"))
                 and ref.get("file_sha256") in (None, row["sha256"])
                 and not ref.get("keyframe_control") and "pose_structure" not in roles)
        bindings.append({"job": row["job"], "shot_id": row["shot_id"],
                         "picture": ref.get("picture_label"), "role": ref.get("role"),
                         "status": "COMPILED" if bound else "CHECK_REFERENCE_MAP"})
    return {"status": "CHECK_REFERENCE_MAP" if any(b["status"] != "COMPILED" for b in bindings)
            else "COMPILED", "shots": bindings}


def _lineart_rework(root):
    """Only an explicit canvas request for this exact drawing returns it to design."""
    path = Path(root) / "previews/storyboard/review/rework.json"
    if not path.is_file():
        return {}
    doc = read_json(path)
    return {(r["shot_id"], r["sha256"]): r.get("note") or "请按画布意见返修"
            for r in doc.get("items", []) if r.get("shot_id") and r.get("sha256")}


def _lineart_plan_rows(root, project):
    """Explicit lineart keyframes mapped to registered LINEART-<keyframe_id> assets."""
    root = Path(root).resolve()
    specs = lineart_keyframe_specs(root, project)
    assets = _lineart_asset_map(root)
    rework = _lineart_rework(root)
    planned = _planned_lineart_shot_index(root, project)
    rows, missing = [], []
    for spec in specs:
        kid = spec["id"]
        asset_id = f"LINEART-{kid}"
        item = planned.get(spec["shot_id"])
        if item is None:
            missing.append({"key": f"lineart-{kid}", "keyframe_id": kid, "shot_id": spec["shot_id"],
                            "reason": f"lineart keyframe {kid} references unknown planned shot "
                                      f"{spec['shot_id']}"})
            continue
        scene = next((s for s in project.get("scenes") or [] if s.get("id") == item["job"]), None)
        if scene is None:
            missing.append({"key": f"lineart-{kid}", "keyframe_id": kid, "shot_id": spec["shot_id"],
                            "reason": f"unknown Job {item['job']}"})
            continue
        asset = assets.get(asset_id)
        if not asset:
            missing.append({"key": f"lineart-{kid}", "keyframe_id": kid, "shot_id": spec["shot_id"],
                            "reason": f"missing registered storyboard_lineart asset {asset_id}"})
            continue
        try:
            image = _lineart_asset_path(root, asset.get("path"))
            digest = sha(image)
            w, h = image_size(image)
        except (OSError, ValueError) as exc:
            missing.append({"key": f"lineart-{kid}", "keyframe_id": kid, "shot_id": spec["shot_id"],
                            "reason": str(exc)})
            continue
        if (spec["shot_id"], digest) in rework:
            missing.append({"key": f"lineart-{kid}", "keyframe_id": kid, "shot_id": spec["shot_id"],
                            "reason": "canvas_rework", "note": rework[spec["shot_id"], digest]})
            continue
        if asset.get("sha256") != digest:
            missing.append({"key": f"lineart-{kid}", "keyframe_id": kid, "shot_id": spec["shot_id"],
                            "reason": f"asset manifest hash differs from lineart file: {asset.get('path')}"})
            continue
        if min(w, h) < MIN_PREVIEW_SIDE:
            missing.append({"key": f"lineart-{kid}", "keyframe_id": kid, "shot_id": spec["shot_id"],
                            "reason": f"lineart image too small ({w}x{h})"})
            continue
        # Bind the exact storyboard sequence too: moving, editing panels, purpose
        # or why_text_insufficient invalidates the old drawing instead of silently
        # reusing it.
        fp_moment = _lineart_fp_moment(spec)
        fp = content_fingerprint(root, project, scene, int(item["shot"]), fp_moment, plan_only=True)
        base = _key(item["job"], item["shot"])
        rows.append({
            "job": item["job"], "shot": int(item["shot"]), "moment": spec["moment"],
            "key": f"{base}-lk-{safe_id(kid)}", "base_key": base, "action_moment": None,
            "asset_kind": LINEART_ASSET_KIND, "asset_id": asset_id, "keyframe_id": kid,
            "shot_id": spec["shot_id"], "time_position": spec["time_position"],
            "time_position_seconds": spec["time_position_seconds"],
            "shot_duration": spec["shot_duration"],
            "purpose": spec["purpose"], "why_text_insufficient": spec["why_text_insufficient"],
            "subject": spec["subject"], "keyframe_scene": spec["scene"],
            "panels": spec["panels"], "panel_count": spec["panel_count"],
            "panels_sha256": spec["panels_sha256"],
            "image": str(Path(asset["path"]).as_posix()), "sha256": digest,
            "content_fingerprint": fp,
            "width": w, "height": h,
        })
    return rows, missing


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
    """Compiler-owned contribution scope for upstream action-moment inputs.

    The director decides the art; the compiler states what each dynamic dependency image
    contributes and where the rest of the visual authority comes from.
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
                f"<image{idx}> is the preceding action-moment still for moment {mid}; it contributes "
                f"{', '.join(inherit)} to this still. This shot's own references and director description "
                "remain the authority for framing, camera position, background, lighting and all other aspects.")
        else:
            parts.append(
                f"<image{idx}> is an ordering-only action-moment reference for moment {mid}; it contributes "
                "sequence order to this still. This shot's own references and director description remain "
                "the authority for pose, framing, camera position, background, lighting and style.")
    return " Reference scope (binding contract, compiler-applied): " + " ".join(parts)


def safe_id(value):
    if not re.fullmatch(r"[A-Za-z0-9._-]+", value) or value in (".", ".."):
        raise ValueError(f"Unsafe Job id: {value!r}")
    return value


def prepare(root, project, out, jobs, shot, moment="entry", *, moment_by_key=None):
    scenes = project.get("scenes") or []
    by_id = {s["id"]: s for s in scenes}
    chosen = jobs or list(by_id)
    if not chosen or len(by_id) != len(scenes) or len(set(chosen)) != len(chosen):
        raise ValueError("Empty or duplicate Job list")
    rows = []
    for jid in chosen:
        scene = by_id[jid]
        known = _scene_shot_numbers(root, project, scene)
        if known is None:
            raise ValueError(f"{jid}: no planned shots; provide a director plan or prompt")
        numbers = list(known) if shot == "all" else [int(shot)]
        for n in numbers:
            if n not in known:
                raise ValueError(f"{jid}: no Shot {n}")
            acts = action_moments(scene, n)
            if acts:
                # 复杂动作镜头：每个导演声明的动作节点各出一张真实静帧（不固定张数、不按关键词触发）
                for m in acts:
                    node_moment = ACTION_MOMENT_PREFIX + m["id"]
                    rows.append((f"{_key(jid, n, node_moment)}.json",
                                 packet(root, project, scene, n, node_moment)))
            else:
                base = _key(jid, n)
                if moment_by_key is None:
                    node_key = _planned_key(root, project, jid, n, moment)
                    rows.append((f"{node_key}.json",
                                 packet(root, project, scene, n, moment, preview_key=node_key)))
                    continue
                val = moment_by_key.get(base, moment)
                moments = list(val) if isinstance(val, (list, tuple)) else [val]
                for idx, node_moment in enumerate(moments):
                    key = base if idx == 0 else f"{base}-{node_moment}"
                    rows.append((f"{key}.json",
                                 packet(root, project, scene, n, node_moment, preview_key=key)))
    if any(Path(name).name != name or "/" in name or "\\" in name for name, _ in rows):
        raise ValueError("Unsafe storyboard packet name")
    out.mkdir(parents=True, exist_ok=False)
    for name, row in rows:
        (out / name).write_text(json.dumps(row, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raw = "\n\n".join(v for v in (row["subject_definitions"], row["retention_analysis"], row["shot_source"]["source"]) if v)
        (out / name.replace(".json", ".raw.txt")).write_text(raw, encoding="utf-8")
        if row.get("visual_dependencies"):
            # Author-facing context beside the packet: the world state at this still's own instant and
            # what each upstream still may lend. Not a packet (different purpose), never a model input.
            scene = by_id[row["job"]]
            state = _node_state(root, project, scene, row["shot"], row["moment"], row.get("action_moment"),
                                _shot_block(scene, row["shot"]))
            context = {"purpose": "still_context", "job": row["job"], "shot": row["shot"], "moment": row["moment"],
                       "current_state": state,
                       "visual_dependencies": [{k: dep.get(k) for k in
                                               ("source_key", "via", "inherit", "inherit_declared", "dropped", "passed")}
                                              for dep in row["visual_dependencies"]]}
            (out / name.replace(".json", ".context.json")).write_text(
                json.dumps(context, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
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
    exact_required = mode in ("start", "end")
    expected_moment = ("entry" if mode == "start" else "exit") if exact_required else None
    upstream_moment = str(upstream.get("moment") or "entry")
    exact = bool(exact_required and upstream_moment == expected_moment)
    if not exact:
        allow = bool((((project.get("storyboard_preview") or {}).get("allow_approximate_runtime_standin")) is True))
        if not allow:
            if exact_required:
                problem = (f"runtime slot <Picture {ref['slot']}> capture={mode} needs a {expected_moment} "
                           f"preview from {source_job}, but the stand-in is a {upstream_moment} still")
            else:
                problem = (f"runtime slot <Picture {ref['slot']}> capture={mode} is a mid-segment instant; "
                           f"the {upstream_moment} still cannot be an exact stand-in")
            raise ValueError(
                problem + "; render a matching real capture stage or set "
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


def _shot_block(scene, number):
    """The Shot-level visual_continuity block compiled onto a Job, if any."""
    return next((b for b in scene.get("visual_dependencies") or []
                 if isinstance(b, dict) and int(b.get("shot") or 0) == int(number)), None)


def _project_nodes(project, root=None):
    """Every still of the project as a continuity node, in editorial order."""
    by_id = {s["id"]: s for s in project.get("scenes") or []}
    nodes = []
    for index, row in enumerate(expected_items(project, root=root)):
        action = row["action_moment"]
        nodes.append({"key": row["key"], "job": row["job"], "shot": int(row["shot"]),
                      "moment": row["moment"] if action is not None else None,
                      "kind": "action" if action is not None else "shot",
                      "scene_time": (action or {}).get("scene_time"),
                      "_scene": by_id[row["job"]], "order": index})
    return nodes


def _project_graph(project, root=None):
    """Every still of the project as a continuity node, plus its resolved dependency edges."""
    nodes = _project_nodes(project, root=root)
    return nodes, sc.resolve_edges(project.get("scenes") or [], nodes=nodes)


def _director_scene_id(root, job_id):
    plan = _load_optional_json(Path(root) / "task/drama/drama-plan.json")
    scene, _ = _plan_job_context(plan, job_id) if isinstance(plan, dict) else (None, None)
    return scene.get("scene_id") if isinstance(scene, dict) else None


def _plan_shot(root, job_id, number):
    """(director Scene, Shot) behind one still, or (None, {})."""
    plan = _load_optional_json(Path(root) / "task/drama/drama-plan.json")
    if not isinstance(plan, dict):
        return None, {}
    scene, job = _plan_job_context(plan, job_id)
    if scene is None or job is None:
        return None, {}
    shots = {s.get("shot_id"): s for s in (scene.get("shots") or []) if isinstance(s, dict) and s.get("shot_id")}
    order = [s for s in (job.get("shot_refs") or []) if s in shots]
    if not order and job.get("shot_id") in shots:
        order = [job.get("shot_id")]
    return scene, (shots.get(order[int(number) - 1]) if 1 <= int(number) <= len(order) else {})


def _node_state(root, project, scene, number, moment, action, block):
    """World state in force at this still's own instant, or None when the route has no timeline.

    An action moment uses its own scene_time, never the Shot start. A Shot-level still uses
    scene_start for entry, scene_end for exit and the director's still_time for hero; a hero
    without a pinned instant is reported as unresolved instead of silently borrowing the Shot
    start (a hero with only state_ref is resolved from that state, with no instant claimed).
    """
    if project.get("mode") != "drama":
        return None
    p_scene, shot = _plan_shot(root, scene.get("id"), number)
    if p_scene is None:
        return None
    import drama_state
    timeline = (p_scene.get("blocking") or {}).get("state_timeline") or []
    block, outgoing, time = block or {}, False, None
    if action is not None:
        declared, time, source = action.get("state_ref"), action.get("scene_time"), "action_moment.scene_time"
    else:
        declared = block.get("state_ref")
        if moment == "entry":
            time, source = shot.get("scene_start"), "shot.scene_start"
        elif moment == "exit":
            time, source, outgoing = shot.get("scene_end"), "shot.scene_end", True
        elif block.get("still_time") is not None:
            time, source = block.get("still_time"), "visual_continuity.still_time"
        else:
            start, end = shot.get("scene_start"), shot.get("scene_end")
            window = (drama_state.job_world_state(p_scene, float(start), float(end))
                      if isinstance(start, (int, float)) and isinstance(end, (int, float)) else [])
            pinned = next((s for s in timeline if isinstance(s, dict) and s.get("state_id") == declared), None) \
                if declared else None
            if pinned is not None:
                return {"resolved": True, "source": "visual_continuity.state_ref", "node_time": None,
                        "state_id": pinned.get("state_id"), "at": pinned.get("at"),
                        "characters": _compact(pinned.get("characters") or []),
                        "props": _compact(pinned.get("props") or []), "event_refs": pinned.get("event_refs") or []}
            return {"resolved": False, "source": "unresolved_hero",
                    "note": "hero still has no pinned instant; pin it with visual_continuity.still_time "
                            "or state_ref, or take state facts from the director's description",
                    "states_in_window": [{"state_id": w["state_id"], "from": w["start"], "to": w["end"]}
                                         for w in window]}
    where = f"{scene['id']} Shot {number}"
    if declared:
        row = next((s for s in timeline if isinstance(s, dict) and s.get("state_id") == declared), None)
        if row is None:
            raise ValueError(f"E_VISUAL_STATE_CONFLICT: {where}: state_ref {declared!r} is not in this "
                             f"Scene's blocking.state_timeline")
        if time is not None and float(row.get("at") or 0) > float(time) + 1e-6:
            raise ValueError(f"E_VISUAL_STATE_CONFLICT: {where}: state {declared!r} only starts at "
                             f"{float(row.get('at') or 0):g}s, after this still's instant {float(time):g}s")
        source = "state_ref"
    else:
        row = drama_state.state_at(p_scene, float(time), outgoing=outgoing) if time is not None else None
    if row is None:
        return None
    return {"resolved": True, "source": source,
            "node_time": round(float(time), 3) if time is not None else None,
            "state_id": row.get("state_id"), "at": row.get("at"),
            "characters": _compact(row.get("characters") or []), "props": _compact(row.get("props") or []),
            "event_refs": row.get("event_refs") or []}


def _same_director_scene(root, job_a, job_b):
    """False only when both Jobs sit in known, different director Scenes (routes without a plan: True)."""
    a, b = _director_scene_id(root, job_a), _director_scene_id(root, job_b)
    return a is None or b is None or str(a) == str(b)


def _upstream_states(root, project, up_scene, source_node):
    """World state(s) the upstream still may depict, as comparable {characters, props} rows.

    An action moment stands at its own scene_time. The instant of a Shot-level still is not pinned
    by the dependency, so it may show any state of its Shot window — unless the director pinned
    state_ref on that Shot, which is then the only candidate.
    """
    block = _shot_block(up_scene, source_node["shot"]) or {}
    if source_node["kind"] == "action":
        up_action = next((r for r in sc.shot_moments(up_scene, source_node["shot"])
                          if str(r["id"]) == sc.action_moment_id(source_node["moment"])), None)
        state = _node_state(root, project, up_scene, source_node["shot"], source_node["moment"], up_action, block)
        return [state] if isinstance(state, dict) and state.get("resolved") else []
    p_scene, shot = _plan_shot(root, up_scene["id"], source_node["shot"])
    start, end = shot.get("scene_start"), shot.get("scene_end")
    if p_scene is None or not isinstance(start, (int, float)) or not isinstance(end, (int, float)) \
            or float(end) <= float(start):
        return []
    import drama_state
    pinned = block.get("state_ref")
    return [{"state_id": w["state_id"], "characters": w["characters"], "props": w["props"]}
            for w in drama_state.job_world_state(p_scene, float(start), float(end))
            if pinned is None or w["state_id"] == pinned]


def _narrowed_inherit(root, project, scene, number, moment, action, source_node, inherit, via="moment"):
    """Inherit dimensions an upstream still may truly lend to this still, and why others were dropped."""
    node_state = _node_state(root, project, scene, number, moment, action, _shot_block(scene, number))
    node = {"kind": "action" if sc.is_action_moment(moment) else "shot", "_scene": scene, "shot": int(number),
            "moment": moment if sc.is_action_moment(moment) else None}
    return sc.filter_inherit(
        inherit, node_kind=node["kind"], node_is_entry=sc.is_entry_node(node), via=via,
        same_scene=_same_director_scene(root, scene["id"], source_node["_scene"]["id"]),
        node_state=node_state if isinstance(node_state, dict) and node_state.get("resolved") else None,
        source_state=_upstream_states(root, project, source_node["_scene"], source_node))


def _visual_dependencies(root, project, scene, number, moment, action, *, key=None):
    """Cross-Shot dependencies of one still, narrowed to what this node may truly inherit.

    Only stills that declare them get this packet key, so every packet without a cross-Shot
    dependency stays byte-identical to drafts prepared before the continuity contract.
    """
    key = key or _planned_key(root, project, scene["id"], number, moment)
    nodes, edges = _project_graph(project, root)
    mine = [e for e in edges if e["target_key"] == key and e["kind"] == "visual"]
    if not mine:
        return []
    by_key = {n["key"]: n for n in nodes}
    out = []
    for edge in mine:
        up = by_key[edge["source_key"]]
        effective, dropped, checked = _narrowed_inherit(
            root, project, scene, number, moment, action, up, edge["inherit"], via=edge["via"])
        out.append({"source": {"job_id": up["job"], "shot": up["shot"], "moment": up["moment"]},
                    "source_key": edge["source_key"], "via": edge["via"],
                    "inherit": effective, "inherit_declared": edge["inherit"], "dropped": dropped,
                    "state_checked": checked, "passed": bool(effective),
                    "input_role": f"dep_{edge['source_key']}", "model_input": "appended_reference" if effective else None})
    return out


def _visual_dependency_info(root, dep, substitute):
    """Verify an upstream still used as a cross-Shot dependency input (any Job / Shot / moment)."""
    root = Path(root).resolve()
    src = Path(substitute).resolve()
    want = dep.get("source") or {}
    if not src.is_file():
        raise ValueError(f"dependency image for upstream still {dep.get('source_key')} is missing: {src}")
    if not src.is_relative_to((root / "previews" / "storyboard").resolve()):
        raise ValueError(f"dependency image {src.name} for {dep.get('source_key')} must be a storyboard preview")
    source_path, run_path = src.parent / "source.json", src.parent / "preview-run.json"
    if not source_path.is_file() or not run_path.is_file():
        raise ValueError(f"dependency image for {dep.get('source_key')} has no upstream preview receipt")
    try:
        upstream = read_json(source_path)
        run = read_json(run_path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"dependency image receipt unreadable: {exc}") from exc
    actual_moment = upstream.get("moment") or None
    declared_moment = want.get("moment")
    # An action source must be that exact moment; a Shot-level source is whichever single still the
    # Shot has (entry / hero / exit — the receipt records which), never one of its action moments.
    wrong_moment = (actual_moment != declared_moment if sc.is_action_moment(declared_moment)
                    else sc.is_action_moment(actual_moment))
    if (str(upstream.get("job")) != str(want.get("job_id"))
            or int(upstream.get("shot") or 1) != int(want.get("shot") or 1)
            or wrong_moment):
        raise ValueError(
            f"dependency image {src.name} belongs to {upstream.get('job')}/shot {upstream.get('shot')}/"
            f"{upstream.get('moment')}, expected {want.get('job_id')}/shot {want.get('shot')}/"
            f"{declared_moment or 'the Shot-level still'} (Job + Shot + Moment identity required)")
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
    return {"source_key": dep["source_key"], "kind": "visual", "via": dep.get("via"),
            "source": {"job_id": str(upstream.get("job")), "shot": int(upstream.get("shot") or 1),
                       "moment": actual_moment},
            "inherit": list(dep.get("inherit") or []),
            "inherit_declared": list(dep.get("inherit_declared") or dep.get("inherit") or []),
            "dropped": list(dep.get("dropped") or []), "state_checked": bool(dep.get("state_checked")),
            "input_role": str(dep.get("input_role") or f"dep_{dep['source_key']}"),
            "input_index": dep.get("input_index"), "file": rel, "sha256": actual,
            "purpose": "preview_only_visual_dependency",
            "upstream_job": str(upstream.get("job")), "upstream_shot": int(upstream.get("shot") or 1),
            "upstream_moment": actual_moment}


def _resolution_authority(root, project, current):
    """Declared authority of each reference slot, read from the compiled resolution at render time.

    Packets keep only slot/file/hash so earlier drafts stay valid; controls / preserve / forbid are
    looked up here so the compiler states exactly what the director already declared, no more.
    """
    resolution_file = (project.get("reference_resolution") or {}).get("file")
    count = len(current["references"])
    if not resolution_file:
        return [{} for _ in range(count)]
    entries = ((read_json(Path(root) / resolution_file).get("segments") or {}).get(current["job"]) or {}).get("references") or []
    return [entries[i] if i < len(entries) and isinstance(entries[i], dict) else {} for i in range(count)]


def _input_plan(current, native, dep_inputs, vis_inputs, substitutions, authority):
    """The one ordered input plan of a still; every <imageN> in the prompt derives from it."""
    plan = []
    for i, ref in enumerate(current["references"]):
        meta = authority[i]
        if ref.get("status") == "preview_pending":
            sub = next((s for s in substitutions if s["slot"] == ref["slot"]), None)
            plan.append({"index": i + 1, "kind": "runtime_standin", "slot": ref["slot"], "stage_slot": ref["slot"],
                         "role": ref.get("role"), "source_job": ref.get("source_job"), "capture": ref.get("capture"),
                         "authority": list(meta.get("authority") or ref.get("authority") or []),
                         "file": sub["file"] if sub else None, "sha256": sub["sha256"] if sub else None,
                         "approximate": sub["approximate"] if sub else None})
        else:
            plan.append({"index": i + 1, "kind": "reference", "slot": ref["slot"], "stage_slot": ref["slot"],
                         "role": meta.get("role") or ref.get("role"),
                         "roles": list(meta.get("roles") or ref.get("roles") or []),
                         "asset_id": meta.get("asset_id"), "character_id": meta.get("character_id"),
                         "subject_binding": meta.get("subject_binding"),
                         "preserve": [str(x) for x in (meta.get("preserve") or meta.get("controls") or []) if str(x).strip()],
                         "forbid": [str(x) for x in (meta.get("forbid") or []) if str(x).strip()],
                         "keyframe_control": meta.get("keyframe_control") or ref.get("keyframe_control"),
                         "file": ref["file"], "sha256": ref["sha256"]})
    for meta in native:
        plan.append({"index": meta["input_index"], "kind": "native_frame", "frame": meta["kind"],
                     "stage_slot": meta["input_role"], "keyframe_control": meta.get("keyframe_control"),
                     "file": meta["file"], "sha256": meta["sha256"]})
    for dep in list(dep_inputs) + list(vis_inputs):
        # inherit = the scope actually written into the prompt; inherit_declared = what the director wrote.
        effective = dep.get("inherit_effective", dep.get("inherit"))
        plan.append({"index": dep["input_index"], "kind": "dependency", "dependency_kind": dep.get("kind", "action"),
                     "stage_slot": dep["input_role"], "source_key": dep.get("source_key"),
                     "source": dep.get("source"), "inherit": list(effective or []),
                     "inherit_declared": list(dep.get("inherit_declared") or dep.get("inherit") or []),
                     "dropped": list(dep.get("dropped") or []), "file": dep["file"], "sha256": dep["sha256"]})
    return sorted(plan, key=lambda item: item["index"])


def _authority_sentence(item):
    role = item.get("role") or "/".join(item.get("roles") or []) or "reference"
    who = (f"; subject {item['subject_binding']}" if item.get("subject_binding")
           else f"; character {item['character_id']}" if item.get("character_id") else "")
    gives, denies = item.get("preserve") or [], item.get("forbid") or []
    text = f"<image{item['index']}> ({role}{who}) supplies only: "
    text += "; ".join(gives) if gives else "what its role names"
    if denies:
        text += ". Must not supply: " + "; ".join(denies)
    return text + "."


_DROP_WORDS = {
    sc.DROP_CROSS_SCENE: "state from another Scene is carried by the state timeline and state assets, not by a still",
    sc.DROP_SHOT_LEVEL_INSTANT: "a Shot-level pose/blocking/camera declaration reaches only the Shot's entry node",
    sc.DROP_STATE_CHANGED: "the state timeline changed it between the two stills",
}


def _world_state_lines(state, detail, plan):
    """Director-authored world state at this still's instant, transcribed mechanically."""
    bound = {item.get("asset_id"): item["index"] for item in plan
             if item["kind"] == "reference" and item.get("asset_id")}
    unbound, lines = [], []
    fields = (("position", "pose", "support") if detail == "compact"
              else ("position", "orientation", "pose", "support", "gaze", "motion", "eye_state"))
    for character in state.get("characters") or []:
        facts = [f"{field}: {character[field]}" for field in fields if character.get(field)]
        facts.extend(f"{k}: {v}" for k, v in character.get("appearance_details", {}).items())
        ids = character.get("appearance_state_asset_ids") or []
        shown = [f"<image{bound[a]}>" for a in ids if a in bound]
        unbound.extend(a for a in ids if a not in bound)
        if shown:
            facts.append("appearance state: " + ", ".join(shown))
        if facts:
            lines.append(f"  {character.get('character_id') or 'character'} — " + "; ".join(facts) + ".")
    for prop in state.get("props") or []:
        text = f"  {prop.get('asset_id') or 'prop'} — state: {prop.get('state') or 'as declared'}"
        if prop.get("holder"):
            text += f"; holder: {prop['holder']}"
        for key in ("hand", "owner"):
            if prop.get(key):
                text += f"; {key}: {prop[key]}"
        version = prop.get("visual_state_asset_id")
        if version in bound:
            text += f"; current version: <image{bound[version]}>"
        elif version:
            unbound.append(version)
        if detail == "full" and prop.get("location"):
            text += f"; location: {prop['location']}"
        lines.append(text + ".")
    return lines, sorted(set(unbound))


def _authority_block(plan, state, state_detail):
    """Compiler-owned reference authority appended to every formal still prompt.

    Not optional: an upstream still or a permanent asset without a written scope is just an
    unconstrained image input, which is exactly how identity and state drift across a long story.
    """
    lines = ["Reference authority (binding contract, compiler-applied):"]
    for item in plan:
        if item["kind"] == "reference":
            lines.append("  " + _authority_sentence(item))
        elif item["kind"] == "native_frame":
            lines.append(f"  <image{item['index']}> is the formal native {item['frame']} frame of this shot"
                         f" (keyframe_control {item.get('keyframe_control') or 'n/a'}); it constrains that "
                         "frame, while identity, costume and scene are defined by the references below.")
        elif item["kind"] == "runtime_standin":
            mode = (item.get("capture") or {}).get("mode") or "end"
            lines.append(f"  <image{item['index']}> is a preview-only stand-in for a runtime frame of Job "
                         f"{item.get('source_job')} (capture {mode}); its authority: "
                         f"{', '.join(item.get('authority') or []) or 'the scope the director states'}.")
    lines.append("  Permanent identity, costume, prop and scene authority come from the references above; "
                 "each upstream still and stand-in contributes its stated scope.")
    dropped = [(item, d) for item in plan if item["kind"] == "dependency" for d in item.get("dropped") or []]
    if dropped:
        lines.append("  This still draws the following from its own references and director description: " + "; ".join(
            f"<image{item['index']}> {d['dim']} ({_DROP_WORDS.get(d['reason'], d['reason'])})"
            for item, d in dropped) + ".")
    if isinstance(state, dict) and state.get("resolved"):
        clock = (f"Scene clock {state['node_time']:g}s" if state.get("node_time") is not None else "unpinned instant")
        lines.append(f"World state at this still ({clock}; state {state.get('state_id')}):")
        lines.extend(_world_state_lines(state, state_detail, plan)[0])
    lines.append("Camera: framing, camera position and screen-space composition follow the director's still "
                 "description for this shot; upstream stills contribute only their stated scope.")
    return "\n" + "\n".join(lines)


def _visual_scope_clause(dep_inputs):
    """Compiler-owned scope for cross-Shot upstream stills (same contract as the action clause)."""
    if not dep_inputs:
        return ""
    parts = []
    for dep in dep_inputs:
        source = dep.get("source") or {}
        where = f"{source.get('job_id')} Shot {source.get('shot')}"
        if sc.is_action_moment(source.get("moment")):
            where += f" moment {sc.action_moment_id(source['moment'])}"
        inherit = [str(x) for x in (dep.get("inherit") or []) if str(x).strip()]
        text = f"<image{dep.get('input_index')}> is the selected upstream storyboard still for {where}; "
        text += (f"it contributes {', '.join(inherit)} to this still" if inherit
                 else "it contributes ordering only to this still")
        parts.append(text + ". This shot's own references and director description remain the authority for "
                     "framing, camera position, background, lighting and all other aspects.")
    return " Upstream still scope (binding contract, compiler-applied): " + " ".join(parts)


STATE_DETAILS = ("compact", "full")


def _prepare_request(root, project, path, prompt_path, *, seed, ratio, count, backend, runtime_preview,
                     dependency_images, visual_images, state_detail, experimental_plain_prompt):
    """Everything a render will actually send, resolved and fingerprinted before any generation.

    Reads only: cache validation calls it for every node without touching the engine.
    """
    saved = read_json(path)
    scene = next(s for s in project["scenes"] if s["id"] == saved["job"])
    number, moment = saved["shot"], saved.get("moment", "entry")
    label = saved.get("key") or _planned_key(root, project, scene["id"], number, moment)
    current = packet(root, project, scene, number, moment, preview_key=label)
    if current != saved:
        raise ValueError("Preview source changed; rebuild/prepare and re-review")
    native, native_inputs = [], []
    for kind, meta in (current.get("native_frames") or {}).items():
        p = Path(root) / str(meta.get("file") or "")
        if not p.is_file() or sha(p) != meta.get("sha256"):
            raise ValueError(f"{scene['id']}: native {kind} frame missing or changed: {meta.get('file')}")
        native.append({"kind": kind, "file": str(meta["file"]), "sha256": meta["sha256"],
                       "input_role": str(meta.get("input_role") or f"native_{kind}"),
                       "keyframe_control": meta.get("keyframe_control")})
        native_inputs.append({"kind": kind, "file": str(meta["file"]), "sha256": meta["sha256"],
                              "input_role": native[-1]["input_role"],
                              "input_index": len(current["references"]) + len(native_inputs) + 1})
    dep_inputs, by_key = [], {}
    if current.get("action_dependencies"):
        # Only a still with same-Shot action dependencies needs the node index (to resolve its upstream).
        by_key = {n["key"]: n for n in _project_nodes(project, root)}
    for dep in current.get("action_dependencies") or []:
        mid = str(dep.get("moment_id"))
        substitute = ((dependency_images or {}).get(mid)
                      or (dependency_images or {}).get(dep.get("input_role")))
        if not substitute:
            raise ValueError(
                f"{scene['id']} shot {number} action moment "
                f"{str(moment)[len(ACTION_MOMENT_PREFIX):]} depends on {mid}; "
                f"render that upstream moment first or pass --dependency-image {mid}=PATH")
        dep_inputs.append(_action_dependency_info(root, scene["id"], number, dep, substitute))
    clause_parts = []
    for dep in dep_inputs:
        dep["input_index"] = len(current["references"]) + len(native) + len(clause_parts) + 1
        dep["source_key"] = _key(scene["id"], number, ACTION_MOMENT_PREFIX + dep["moment_id"])
        effective, dropped, checked = _narrowed_inherit(
            root, project, scene, number, moment, current.get("action_moment"),
            by_key[dep["source_key"]], dep["inherit"])
        # The action DAG keeps passing the image (its binding contract is unchanged); the written
        # scope narrows to what the director's timeline still allows at this moment.
        dep.update(source={"job_id": dep["upstream_job"], "shot": dep["upstream_shot"],
                           "moment": dep["upstream_moment"]},
                   inherit_effective=effective, inherit_declared=list(dep.get("inherit") or []),
                   dropped=dropped, state_checked=checked)
        clause_parts.append({"moment_id": dep["moment_id"], "inherit": effective, "input_index": dep["input_index"]})
    vis_inputs = []
    for dep in current.get("visual_dependencies") or []:
        if not dep.get("passed", True):
            continue            # every declared dimension was dropped for this node: no image input
        substitute = (visual_images or {}).get(dep["source_key"])
        if not substitute:
            raise ValueError(f"{label}: depends on upstream still {dep['source_key']}; render that upstream "
                             f"still first or pass --dependency-image {dep['source_key']}=PATH")
        info = _visual_dependency_info(root, dep, substitute)
        info["input_index"] = dep.get("input_index")
        vis_inputs.append(info)
    substitutions = []
    for ref in current["references"]:
        if ref.get("status") != "preview_pending":
            continue
        source_job = ref.get("source_job")
        mode = (ref.get("capture") or {}).get("mode") or "end"
        substitute = ((runtime_preview or {}).get((source_job, mode))
                      or (runtime_preview or {}).get(source_job))
        if not substitute:
            raise ValueError(
                f"{scene['id']}: runtime slot <Picture {ref['slot']}> needs preview-only stand-in "
                f"from {source_job}; supply --runtime-preview {source_job}=PATH or render-all in Job order")
        substitutions.append(_runtime_standin_info(root, project, ref, substitute))
    plan = _input_plan(current, native_inputs, dep_inputs, vis_inputs, substitutions,
                       _resolution_authority(root, project, current))
    capacity = iea.describe_reference_capabilities(backend)["reference_inputs"]["capacity"]
    if len(plan) > capacity:
        used = {kind: sum(1 for item in plan if item["kind"] == kind) for kind in
                ("reference", "runtime_standin", "native_frame", "dependency")}
        raise ValueError(
            f"E_VISUAL_REFERENCE_CAPACITY: {label} needs {len(plan)} image inputs but the resolved image "
            f"backend accepts {capacity} (references {used['reference']}, runtime stand-ins "
            f"{used['runtime_standin']}, native frames {used['native_frame']}, upstream stills "
            f"{used['dependency']}); no reference is dropped silently — re-declare the references or "
            "dependencies for this shot")
    author_text = compile_image_prompt(prompt_path.read_text(encoding="utf-8-sig"), len(plan))
    state = _node_state(root, project, scene, number, moment, current.get("action_moment"),
                        _shot_block(scene, number))
    if experimental_plain_prompt:
        prompt = author_text
    else:
        prompt = (author_text + _dependency_scope_clause(clause_parts) + _visual_scope_clause(vis_inputs)
                  + _authority_block(plan, state, state_detail))
    ratio = ratio or current["ratio"]
    if ratio not in RATIOS:
        raise ValueError("Specify the intended image aspect ratio explicitly")
    if seed < 0:
        raise ValueError("Use a fixed nonnegative preview seed")
    if count is not None and (not isinstance(count, int) or not 1 <= count <= 8):
        raise ValueError("--count must be 1..8")
    identity = iea.implementation_identity(backend)
    fingerprint = sc.render_fingerprint({
        "content_fingerprint": current["content_fingerprint"],
        "still_prompt_sha256": hashlib.sha256(author_text.encode("utf-8")).hexdigest(),
        "image_prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "input_plan": [{k: item.get(k) for k in ("index", "kind", "slot", "role", "sha256", "preserve", "forbid",
                                                "source_key", "inherit", "frame", "source_job", "approximate")}
                       for item in plan],
        "backend": {"implementation_id": backend.get("implementation_id"), "adapter": backend.get("adapter"),
                    "identity": identity},
        "seed": seed, "aspect_ratio": ratio, "count": count,
        "state_detail": None if experimental_plain_prompt else state_detail,
        "experimental_plain_prompt": bool(experimental_plain_prompt)})
    return {"root": str(Path(root).resolve()),
            "saved": current, "scene": scene, "number": number, "moment": moment, "label": label,
            "still_prompt_sha256": sha(prompt_path), "state_detail": state_detail,
            "native": native, "native_inputs": native_inputs, "dep_inputs": dep_inputs, "vis_inputs": vis_inputs,
            "substitutions": substitutions, "plan": plan, "author_text": author_text, "prompt": prompt,
            "ratio": ratio, "state": state, "identity": identity, "fingerprint": fingerprint,
            "state_assets_unbound": (_world_state_lines(state, state_detail, plan)[1]
                                     if isinstance(state, dict) and state.get("resolved") else []),
            "experimental_plain_prompt": bool(experimental_plain_prompt), "backend": backend, "seed": seed,
            "count": count, "capacity": capacity}


def _generate(request, staging, base, prompt_path):
    """Stage the planned inputs and run the registered local backend into the staging directory.

    Returns True when several candidates were produced without a selection: the render itself is
    complete and publishable (candidates + receipt with selected_candidate=null), only the choice
    is still open, so --resume --select can pick among them without generating again.
    """
    root, current, backend = Path(request["root"]), request["saved"], request["backend"]
    staging = Path(staging)
    (staging / "source.json").write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    (staging / "image-prompt.txt").write_text(request["prompt"], encoding="utf-8")
    # Debug comparison copy: the director's own text without the compiler-owned authority.
    (staging / "image-prompt.author.txt").write_text(request["author_text"] + "\n", encoding="utf-8")
    staged_refs = []
    with tempfile.TemporaryDirectory(prefix="h3-preview-") as temp:
        for item in request["plan"]:
            src = root / item["file"]
            dst = Path(temp) / f"preview_{uuid.uuid4().hex}_{item['stage_slot']}{src.suffix.lower()}"
            shutil.copyfile(src, dst)
            if sha(dst) != item["sha256"]:
                raise ValueError(f"<image{item['index']}> ({item['kind']}) changed while staging")
            staged_refs.append({"slot": item["stage_slot"], "file": dst})
        workflow_out = staging / "image-workflow.api.json"
        preview_kwargs = dict(prompt_file=staging / "image-prompt.txt", out_dir=staging,
                              references=staged_refs, seed=request["seed"], aspect_ratio=RATIOS[request["ratio"]],
                              workflow_out=workflow_out, base=base)
        if request["count"] and request["count"] > 1:
            preview_kwargs["count"] = request["count"]
        iea.render_preview(backend, **preview_kwargs)
    images = []
    for p in sorted(staging.iterdir()):
        if p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp") or not p.stat().st_size:
            continue
        w, h = image_size(p)                 # header only; also the record of the real output size
        if min(w, h) < MIN_PREVIEW_SIDE:
            raise ValueError(f"Preview image too small ({w}x{h}); placeholder output is not a storyboard still")
        images.append({"file": p.name, "sha256": sha(p), "size": [w, h]})
    if not images:
        raise ValueError("No nonempty image output")
    selected = request.get("selected_candidate")
    needs_selection = selected is None and len(images) != 1
    if selected is not None and (not isinstance(selected, int) or not 1 <= selected <= len(images)):
        raise ValueError(f"--select must be 1..{len(images)}")
    if needs_selection:
        chosen, policy = None, None
    elif selected is None:
        chosen, policy = images[0], "single_output"
    else:
        chosen, policy = images[selected - 1], "explicit_index"
    workflow = staging / "image-workflow.api.json"
    dependency_inputs = ([dict(dep, kind="action") for dep in request["dep_inputs"]]
                         + [dict(dep) for dep in request["vis_inputs"]])
    run = {"purpose": "preview_only", "seed": request["seed"], "aspect_ratio": request["ratio"],
           "engine": backend["engine"],
           "implementation_id": backend["implementation_id"],
           "implementation": request["identity"],
           "workflow_sha256": sha(workflow) if workflow.is_file() else None,
           "image_prompt_sha256": sha(staging / "image-prompt.txt"),
           "still_prompt_sha256": sha(prompt_path),
           "render_fingerprint": request["fingerprint"],
           "input_plan": request["plan"],
           "runtime_preview_substitutions": request["substitutions"],
           "native_frame_inputs": request["native_inputs"],
           "action_dependency_inputs": request["dep_inputs"],
           "dependency_inputs": dependency_inputs,
           "current_state": request["state"],
           "state_detail": None if request["experimental_plain_prompt"] else request["state_detail"],
           "state_assets_unbound": request["state_assets_unbound"],
           "experimental_plain_prompt": request["experimental_plain_prompt"],
           "selected_candidate": ({"file": chosen["file"], "sha256": chosen["sha256"],
                                   "index": images.index(chosen) + 1, "candidates": len(images), "policy": policy}
                                  if chosen else None),
           "images": images}
    (staging / "preview-run.json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    return needs_selection


def render(root, project, path, prompt_path, out, base=None, seed=336, ratio=None,
           runtime_preview=None, image_engine=None, selected_candidate=None, dependency_images=None,
           count=None, visual_images=None, state_detail="compact", experimental_plain_prompt=False,
           supersede=False):
    """Render one packet into its own directory and publish it only once its receipt verifies.

    Generation runs in a sibling staging directory: a failed or interrupted render leaves the
    previous version, its selection receipt and the approval untouched, and downstream nodes can
    never pick up a half-finished render. With supersede=True the previous version moves to
    _superseded/ at the moment the new one is complete.
    """
    if state_detail not in STATE_DETAILS:
        raise ValueError("state_detail must be compact or full")
    out = Path(out).resolve()
    if out.exists() and not supersede:
        raise FileExistsError(out)
    prompt_path = Path(prompt_path)
    backend = iea.resolve_backend(project, image_engine)
    request = _prepare_request(root, project, path, prompt_path, seed=seed, ratio=ratio, count=count,
                               backend=backend, runtime_preview=runtime_preview,
                               dependency_images=dependency_images, visual_images=visual_images,
                               state_detail=state_detail,
                               experimental_plain_prompt=experimental_plain_prompt)
    request["selected_candidate"] = selected_candidate
    out.parent.mkdir(parents=True, exist_ok=True)
    # .staging/<run id>/<still>/ keeps the still's directory name inside the staging area (logs and
    # receipts read it) while no two runs can ever share a staging directory.
    staging_root = out.parent / ".staging" / uuid.uuid4().hex
    staging = staging_root / out.name
    staging.mkdir(parents=True, exist_ok=False)
    try:
        needs_selection = _generate(request, staging, base, prompt_path)
    except BaseException:
        shutil.rmtree(staging_root, ignore_errors=True)
        raise
    superseded = None
    if out.exists():
        sup_root = out.parent / "_superseded"
        n = 1
        while (sup_root / f"{out.name}-{n}").exists():
            n += 1
        superseded = sup_root / f"{out.name}-{n}"
        superseded.parent.mkdir(parents=True, exist_ok=True)
        out.rename(superseded)
    try:
        staging.rename(out)
    except OSError:
        if superseded is not None:
            superseded.rename(out)       # put the previous version back before failing
        shutil.rmtree(staging_root, ignore_errors=True)
        raise
    shutil.rmtree(staging_root, ignore_errors=True)
    if needs_selection:
        run = read_json(out / "preview-run.json")
        raise ValueError(f"{len(run['images'])} candidate images produced; select one explicitly with "
                         "--select N (do not silently take the first output)")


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
        rank = 10 + (ids.index(mid) if mid in ids else 10**6)
    else:
        rank = {"entry": 0, "hero": 1, "exit": 2}.get(mom, 3)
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


def _cached(child):
    """Existing render of a node (packet + receipt), or None when absent or unreadable."""
    if not (child / "source.json").is_file() or not (child / "preview-run.json").is_file():
        return None
    try:
        return {"source": read_json(child / "source.json"), "run": read_json(child / "preview-run.json")}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _selected_image(child, run):
    """The still a receipt selected, verified against its recorded hash; None when it cannot serve."""
    images = run.get("images") if isinstance(run, dict) else None
    if not isinstance(images, list) or not images or not isinstance(images[0], dict):
        return None
    selected = run.get("selected_candidate") if isinstance(run.get("selected_candidate"), dict) else {}
    chosen = selected.get("file") or images[0].get("file")
    row = next((i for i in images if isinstance(i, dict) and i.get("file") == chosen), None)
    image = (child / chosen) if chosen else None
    if row is None or image is None or not image.is_file() or row.get("sha256") != sha(image):
        return None
    return image


def _standin_requirements(project, key, doc, by_job, moment_of):
    """Which still may stand in for each pending runtime slot of one packet.

    The existing runtime contract, unchanged: capture start takes the source Job's first entry
    still, end its last exit still; only a project that explicitly allows approximate stand-ins
    may fall back to another still (then the Job's first / last). ``moment_of(key)`` is the instant
    a still really depicts (the moment of its packet or render) — never its position in a grid, so
    a Job's last panel is not assumed to be an exit, and a missing qualified still is reported
    before anything is rendered.
    """
    approx_ok = (project.get("storyboard_preview") or {}).get("allow_approximate_runtime_standin") is True
    rows = []
    for ref in doc.get("references") or []:
        if ref.get("status") != "preview_pending":
            continue
        job = ref.get("source_job")
        mode = (ref.get("capture") or {}).get("mode") or "end"
        exact_required = mode in ("start", "end")
        expected = ("entry" if mode == "start" else "exit") if exact_required else mode
        members = [n for n in by_job.get(job) or [] if moment_of(n["key"])]
        exact = [n for n in members
                 if exact_required and moment_of(n["key"]) == expected]
        candidates = exact or (members if approx_ok else [])
        if not candidates:
            if exact_required:
                detail = (f"capture={mode} needs a {expected} preview from {job}, "
                          f"but that Job has no {expected} still")
            else:
                detail = (f"capture={mode} is a mid-segment instant for {job}; "
                          "entry/exit stills cannot be exact stand-ins for it")
            raise ValueError(
                f"{key}: runtime slot <Picture {ref['slot']}> {detail}"
                + ("" if approx_ok else "; plan a real capture moment or set "
                   "storyboard_preview.allow_approximate_runtime_standin=true for an explicit approximate stand-in"))
        chosen = candidates[0] if mode == "start" else candidates[-1]
        rows.append({"slot": ref["slot"], "source_job": job, "mode": mode, "expected": expected,
                     "standin_key": chosen["key"], "exact": bool(exact)})
    return rows


def _stale_reason(cached, run, request):
    """Why a fingerprinted render no longer matches, in plain words (first difference found)."""
    if cached["source"].get("content_fingerprint") != request["saved"].get("content_fingerprint"):
        return "director content or packet changed"
    if run.get("still_prompt_sha256") != request.get("still_prompt_sha256"):
        return "still prompt changed"
    before = {i.get("index"): i for i in run.get("input_plan") or [] if isinstance(i, dict)}
    for item in request["plan"]:
        old = before.get(item["index"])
        if old is None:
            return f"input <image{item['index']}> was added"
        if old.get("sha256") != item.get("sha256"):
            return f"input <image{item['index']}> changed ({item['kind']})"
        if old.get("source_key") != item.get("source_key") or list(old.get("inherit") or []) != list(item.get("inherit") or []):
            return f"authority of <image{item['index']}> changed"
    if len(before) != len(request["plan"]):
        return "an input was removed"
    if (run.get("implementation") or {}).get("files") != (request.get("identity") or {}).get("files"):
        return "image engine implementation or template changed"
    if run.get("state_detail") != (None if request["experimental_plain_prompt"] else request["state_detail"]):
        return "state detail level changed"
    return "compiled prompt or compiler version changed"


def run_all(root, project, draft, out, base=None, seed=336, prompt_dir=None, image_engine=None,
            selections=None, resume=False, count=None, jobs=None, include_dependencies=False,
            invalidate=None, dry_run=False, state_detail="compact", experimental_plain_prompt=False, max_new=None,
            workers=1):
    """Bound local submissions. ComfyUI retains GPU scheduling and batch ownership."""
    from concurrent.futures import ThreadPoolExecutor
    if workers not in (1, 2):
        raise ValueError("preview workers must be 1 or 2")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return _run_queue(root, project, draft, out, base, seed, prompt_dir, image_engine,
                          selections, resume, count, jobs, include_dependencies, invalidate,
                          dry_run, state_detail, experimental_plain_prompt, max_new, workers, pool)


def _run_queue(root, project, draft, out, base, seed, prompt_dir, image_engine,
               selections, resume, count, jobs, include_dependencies, invalidate,
               dry_run, state_detail, experimental_plain_prompt, max_new, workers, pool):
    """Render prepared stills in global dependency order and report the decision made per node.

    One invalidation rule covers everything: a cached render is reused only while the fingerprint
    of its actual inputs matches; a node that changed is re-rendered, and only then do its
    dependents re-evaluate their own inputs (a changed upstream does not pre-condemn them).
    Returns (images of the requested stills in editorial order, report).
    """
    if state_detail not in STATE_DETAILS:
        raise ValueError("state_detail must be compact or full")
    draft = Path(draft).resolve()
    prompt_dir = Path(prompt_dir).resolve() if prompt_dir else draft
    out = Path(out).resolve()
    packets = _packets_in_order(draft)
    if not packets:
        raise ValueError("No preview packets found in --draft")
    order = {s["id"]: i for i, s in enumerate(project.get("scenes") or [])}
    by_id = {s["id"]: s for s in project.get("scenes") or []}
    packets.sort(key=lambda item: _packet_sort_key(item, order, by_id))
    backend = iea.resolve_backend(project, image_engine)
    draft_index = {}
    for path, doc in packets:
        scene = by_id.get(doc["job"])
        if scene is None:
            raise ValueError(f"{path.name}: unknown Job {doc['job']}")
        key = doc.get("key") or _planned_key(root, project, doc["job"], doc["shot"],
                                             doc.get("moment") or "entry")
        if key in draft_index:
            raise ValueError(f"Duplicate packet for {key} in --draft")
        if packet(root, project, scene, doc["shot"], doc.get("moment", "entry"),
                  preview_key=key) != doc:
            raise ValueError(f"{path.stem}: preview source is stale against the current project; re-run prepare")
        draft_index[key] = (path, doc)
    draft_order = [doc.get("key") or _planned_key(root, project, doc["job"], doc["shot"],
                                                  doc.get("moment") or "entry")
                   for _, doc in packets]

    wanted = [k for k in draft_order if not jobs or draft_index[k][1]["job"] in jobs]
    unknown = sorted(set(jobs or []) - {doc["job"] for _, doc in packets})
    if unknown:
        raise ValueError(f"--jobs names Jobs that are not in --draft: {', '.join(unknown)}")
    if not wanted:
        raise ValueError("--jobs selected no packet")
    requested = set(wanted)
    forced = list(invalidate or [])
    for stem in forced:
        if stem not in draft_index:
            raise ValueError(f"--invalidate {stem}: no such packet in --draft")
        if stem not in requested:
            wanted.append(stem)

    nodes, edges = _project_graph(project, root)
    by_key = {n["key"]: n for n in nodes}
    by_job = {}
    for node in nodes:
        by_job.setdefault(node["job"], []).append(node)
    incoming = {}
    for edge in edges:
        incoming.setdefault(edge["target_key"], []).append(edge["source_key"])

    cache_memo, stale_packet = {}, set()

    def fresh_cache(key):
        """Existing render whose packet still equals the current one; None otherwise.

        A render whose saved packet no longer matches (the project or a reference changed after it
        was rendered) is remembered in stale_packet so the report can name the real reason.
        """
        if key in cache_memo:
            return cache_memo[key]
        cached = None
        if resume:
            found = _cached(out / key)
            if found is not None and isinstance(found["source"], dict) and isinstance(found["run"], dict):
                src = found["source"]
                scene = by_id.get(src.get("job"))
                src_key = src.get("key") or (_planned_key(root, project, src.get("job"), src.get("shot"),
                                                          src.get("moment") or "entry") if scene else None)
                if scene is not None and src_key == key:
                    try:
                        same = packet(root, project, scene, src["shot"], src.get("moment", "entry"),
                                      preview_key=key) == src
                    except (ValueError, KeyError, TypeError):
                        same = False
                    if same:
                        cached = found
                    else:
                        stale_packet.add(key)
        cache_memo[key] = cached
        return cached

    def available(key):
        return key in draft_index or fresh_cache(key) is not None

    def still_moment(key):
        """The instant a still really depicts: the moment of its packet (in --draft) or of its render."""
        if key in draft_index:
            return draft_index[key][1].get("moment") or "entry"
        cached = fresh_cache(key)
        return (cached["source"].get("moment") or "entry") if cached else None

    # Everything the requested stills need, directly or transitively. A still outside --draft can
    # only be reused from an earlier run; it is never rendered here.
    needed, standin, queue = [], {}, list(wanted)
    while queue:
        key = queue.pop(0)
        if key in needed:
            continue
        needed.append(key)
        if key not in draft_index:
            continue
        for row in _standin_requirements(project, key, draft_index[key][1], by_job, still_moment):
            standin.setdefault(key, []).append(row)
            if row["standin_key"] not in needed:
                queue.append(row["standin_key"])
        for source in incoming.get(key) or []:
            if source not in needed:
                queue.append(source)
    unreachable = [k for k in needed if not available(k)]
    if unreachable:
        raise ValueError("upstream stills needed by this run are neither in --draft nor reusable under "
                         "--out-dir: " + ", ".join(unreachable) + "; prepare and render them first")
    no_prompt = [k for k in needed if k in draft_index and not (prompt_dir / (k + ".txt")).is_file()]
    if no_prompt:
        raise ValueError("Missing still prompts (write one static image paragraph per packet): "
                         + ", ".join(k + ".txt" for k in no_prompt))
    extra = [{"source_key": row["standin_key"], "target_key": key, "inherit": [], "kind": "runtime_standin",
              "via": "runtime"} for key, rows in standin.items() for row in rows]
    keep = set(needed)
    sub_edges = [e for e in list(edges) + extra if e["source_key"] in keep and e["target_key"] in keep]
    ordered = sc.topological_order([by_key[k] for k in needed], sub_edges)

    if out.exists() and not resume:
        raise FileExistsError(out)
    # The output directory appears with the first render (render() creates it), so a run that stops
    # in planning — an --jobs guard, a missing prompt — leaves no empty directory behind.
    index, changed, report = {}, set(), {
        "dry_run": dry_run, "requested": list(wanted),
        "implicit": [k for k in ordered if k not in requested],
        "reuse": [], "reused_legacy": [], "rerender": [], "reselect": [], "pending": [],
        "dropped_dimensions": [], "state_unresolved": [], "state_assets_unbound": [],
        "repack_required": False, "review": []}
    active = {}

    def finish(key):
        active.pop(key).result()
        folder = out / key
        image = _selected_image(folder, read_json(folder / "preview-run.json"))
        if image is None:
            raise ValueError(f"{key}: rendered but no verified selected image")
        index[key] = (image, sha(image))

    for key in ordered:
        path, doc = draft_index.get(key, (None, None))
        child = out / key
        cached = fresh_cache(key)
        if doc is None:
            image = _selected_image(child, cached["run"])
            if image is None:
                raise ValueError(f"{key}: earlier render has no verified selected image; re-render it")
            index[key] = (image, sha(image))
            report["reuse"].append({"key": key, "reason": "rendered in an earlier run; reused as is"})
            continue

        def action_key(dep, _job=doc["job"], _shot=doc["shot"]):
            return _key(_job, _shot, ACTION_MOMENT_PREFIX + str(dep["moment_id"]))

        selected = (selections.get(key) if isinstance(selections, dict)
                    else selections if isinstance(selections, int) else None)
        needs = [(action_key(dep), f"action moment {dep.get('moment_id')}")
                 for dep in doc.get("action_dependencies") or []]
        needs += [(dep["source_key"], f"upstream still {dep['source_key']}")
                  for dep in doc.get("visual_dependencies") or [] if dep.get("passed", True)]
        needs += [(row["standin_key"], f"the {row['expected']} still of Job {row['source_job']} for runtime slot "
                  f"<Picture {row['slot']}>") for row in standin.get(key) or []]
        for source, _ in needs:
            if source in active:
                finish(source)
        waiting = [what for source, what in needs if source not in index]
        if waiting:
            if dry_run:
                report["pending"].append({"key": key, "reason": "waits for: " + "; ".join(waiting)})
                continue
            raise ValueError(f"{key}: upstream inputs are not available: " + "; ".join(waiting))
        dep_map = {str(dep["moment_id"]): index[action_key(dep)][0]
                   for dep in doc.get("action_dependencies") or []}
        vis_map = {dep["source_key"]: index[dep["source_key"]][0]
                   for dep in doc.get("visual_dependencies") or [] if dep.get("passed", True)}
        runtime_map = {(row["source_job"], row["mode"]): index[row["standin_key"]][0]
                       for row in standin.get(key) or []}
        request = _prepare_request(root, project, path, prompt_dir / f"{key}.txt", seed=seed, ratio=None,
                                   count=count, backend=backend, runtime_preview=runtime_map,
                                   dependency_images=dep_map, visual_images=vis_map,
                                   state_detail=state_detail,
                                   experimental_plain_prompt=experimental_plain_prompt)
        request["selected_candidate"] = selected
        for item in request["plan"]:
            for dropped in (item.get("dropped") or []) if item["kind"] == "dependency" else []:
                report["dropped_dimensions"].append({"key": key, "source_key": item.get("source_key"),
                                                     "dim": dropped["dim"], "reason": dropped["reason"]})
        state = request["state"]
        if isinstance(state, dict) and not state.get("resolved"):
            report["state_unresolved"].append(dict(state, key=key))
        report["state_assets_unbound"] += [dict(key=key, asset_id=a) for a in request["state_assets_unbound"]]

        reason = "director content or packet changed" if key in stale_packet else "no cached render"
        decision, legacy, image = "rerender", False, None
        if key in forced:
            reason = "explicit --invalidate"
        elif cached is not None:
            run = cached["run"]
            image = _selected_image(child, run)
            if run.get("experimental_plain_prompt"):
                reason = "cached render is an experimental plain-prompt render"
            elif image is None:
                reason = "selected candidate image is missing or its hash changed"
            elif "render_fingerprint" in run:
                if run["render_fingerprint"] == request["fingerprint"]:
                    decision = "reuse"
                else:
                    reason = _stale_reason(cached, run, request)
            else:
                # Receipt from before the continuity contract: no actual-input fingerprint exists, so
                # it is reused only under the checks that contract performed, and reported as such.
                dep_now = {str(dep["moment_id"]): index[action_key(dep)][1]
                           for dep in doc.get("action_dependencies") or []}
                dep_old = {str(d.get("moment_id")): d.get("sha256")
                           for d in run.get("action_dependency_inputs") or [] if isinstance(d, dict)}
                sub_now = {row["slot"]: index[row["standin_key"]][1] for row in standin.get(key) or []}
                sub_old = {s.get("slot"): s.get("sha256")
                           for s in run.get("runtime_preview_substitutions") or [] if isinstance(s, dict)}
                prompt_same = not run.get("still_prompt_sha256") or run["still_prompt_sha256"] == request["still_prompt_sha256"]
                if prompt_same and dep_now == dep_old and sub_now == sub_old:
                    decision, legacy = "reuse", True
                elif not prompt_same:
                    reason = "still prompt changed after the existing render"
                elif dep_now != dep_old:
                    reason = "upstream still changed"
                else:
                    reason = "runtime stand-in changed"
        if decision == "reuse" and selected is not None and \
                (cached["run"].get("selected_candidate") or {}).get("index") != selected:
            decision, reason = "reselect", f"candidate {selected} selected"
            rows = cached["run"].get("images") or []
            if not isinstance(selected, int) or not 1 <= selected <= len(rows):
                raise ValueError(f"{key}: --select must be 1..{len(rows)}")
            if dry_run:
                # Only reported: the receipt keeps its current selection, so the stills that depend on
                # this one cannot verify the new image yet and are reported as pending.
                report["reselect"].append({"key": key, "reason": reason})
                changed.add(key)
                continue
            image = _reselect_candidate(child, selected)
        if decision in ("reuse", "reselect"):
            report["reuse" if decision == "reuse" else "reselect"].append({"key": key, "reason": reason})
            if legacy:
                report["reused_legacy"].append(key)
            if decision == "reselect":
                changed.add(key)
        else:
            if dry_run:
                report["pending"].append({"key": key, "reason": reason})
                continue
            if jobs and key not in requested and not include_dependencies:
                raise ValueError(f"{key}: an upstream still outside --jobs must be re-rendered ({reason}); "
                                 "pass --include-dependencies to render it")
            if max_new is not None and (len(report["rerender"]) + 1) * (count or 1) > max_new:
                raise ValueError(f"{key}: 超过本次新增候选上限 {max_new}，已完成项可复用")
            if len(active) >= workers:
                # Release whichever submission finished first; waiting on the oldest
                # submission would stall behind a slow one (head-of-line blocking).
                from concurrent.futures import FIRST_COMPLETED, wait
                done, _ = wait(list(active.values()), return_when=FIRST_COMPLETED)
                finish(next(k for k, future in active.items() if future in done))
            active[key] = pool.submit(render, root, project, path, prompt_dir / f"{key}.txt", child, base, seed,
                   runtime_preview=runtime_map, image_engine=image_engine, selected_candidate=selected,
                   dependency_images=dep_map, visual_images=vis_map, count=count, state_detail=state_detail,
                   experimental_plain_prompt=experimental_plain_prompt, supersede=True)
            changed.add(key)
            report["rerender"].append({"key": key, "reason": reason})
            if workers == 1:
                finish(key)
            continue
        index[key] = (image, sha(image))
    for key in list(active):
        finish(key)
    review = changed | {e["target_key"] for e in sub_edges if e["source_key"] in changed}
    report["review"] = [k for k in ordered if k in review]
    report["repack_required"] = bool(changed)
    if not dry_run:
        out.mkdir(parents=True, exist_ok=True)
        (out / "render-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                 encoding="utf-8")
    return [index[k][0] for k in wanted if k in index], report


def render_all(root, project, draft, out, base=None, seed=336, prompt_dir=None,
               image_engine=None, selections=None, resume=False, count=None, **options):
    """Compatibility wrapper: the rendered stills of run_all(), without its report."""
    images, _ = run_all(root, project, draft, out, base, seed, prompt_dir, image_engine, selections,
                        resume, count, **options)
    return images


def _paste_grid(paths, target, columns, *, max_side=4096):
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise SystemExit("多格拼版需要 Pillow。请在当前 Python 环境安装 Pillow。") from exc
    if not paths or columns < 1 or columns > len(paths):
        raise ValueError("列数应介于 1 和图片数之间")
    with Image.open(paths[0]) as first:
        width, height = ImageOps.exif_transpose(first).size
    rows = (len(paths) + columns - 1) // columns
    scale = min(1, max_side / max(width * columns, height * rows))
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
    plan_only_manifest = doc.get("source") == "director_plan"
    lineart_manifest = doc.get("asset_kind") == LINEART_ASSET_KIND
    if lineart_manifest and doc.get("source") != "director_plan":
        issues.append({"code": "E_STORYBOARD_LINEART_INVALID",
                       "reason": "storyboard_lineart manifest must declare source=director_plan"})
    if project is None:
        try:
            if lineart_manifest and (root / "project.json").is_file():
                project = load_preview_project(root)
            else:
                project = (plan_preview_project(root) if plan_only_manifest
                           else load_preview_project(root))
        except (OSError, ValueError) as exc:
            return [{"code": "E_STORYBOARD_PREVIEW_INVALID", "reason": f"cannot read project.json: {exc}"}]
    if doc.get("purpose") != "preview_only":
        add("E_STORYBOARD_PREVIEW_INVALID", "manifest purpose must be preview_only")
    if doc.get("mode") != project.get("mode"):
        add("E_STORYBOARD_PREVIEW_INVALID", f"manifest mode {doc.get('mode')!r} does not match project mode")
    # v1 manifests (no content fingerprints) stay readable for facts, but cannot cover action
    # moments or prove director content; v2 separates content staleness from config staleness.
    legacy = str(doc.get("schema_version") or "") != "storyboard-preview/v2"
    if plan_only_manifest:
        current_project_sha = _plan_stamp(root)
        if doc.get("project_sha256") != current_project_sha:
            add("E_STORYBOARD_PREVIEW_STALE",
                "director plan changed after storyboard preview; re-run preview --execute or pack "
                "(unchanged stills are reused) to auto-register the current preview")
    else:
        try:
            current_project_sha = sha(root / "project.json")
        except OSError as exc:
            add("E_STORYBOARD_PREVIEW_INVALID", f"cannot hash project.json: {exc}")
            current_project_sha = None
        if current_project_sha and doc.get("project_sha256") != current_project_sha:
            add("E_STORYBOARD_PREVIEW_STALE",
                "project.json execution config changed after storyboard preview; re-run preview "
                "--execute or pack (unchanged stills are reused) to auto-register the current preview")
    try:
        expected_all = preview_items(root, project, doc)
    except (ValueError, KeyError, TypeError) as exc:
        add("E_STORYBOARD_PREVIEW_INVALID", f"cannot enumerate expected shots: {exc}")
        expected_all = []
    scenes_by_id = {s["id"]: s for s in project.get("scenes") or []}
    if legacy:
        plain_expected = [r for r in expected_all if r["action_moment"] is None]
        expected_keys = list(dict.fromkeys(r.get("base_key") or r["key"] for r in plain_expected))
        if any(r["action_moment"] is not None for r in expected_all):
            add("E_STORYBOARD_PREVIEW_COVERAGE",
                "action previsualization is declared; legacy storyboard-preview/v1 cannot cover action moments — "
                "re-prepare/render-all/pack")
        if len(expected_keys) != len(plain_expected):
            add("E_STORYBOARD_PREVIEW_COVERAGE",
                "declared runtime dependencies need multiple still moments for one Shot; "
                "legacy storyboard-preview/v1 cannot cover them — re-prepare/render-all/pack")
    else:
        expected_keys = [r["key"] for r in expected_all]
    shots = doc.get("shots")
    if not isinstance(shots, list):
        add("E_STORYBOARD_PREVIEW_INVALID", "manifest shots must be a list")
        shots = []
    found = []
    rows_by_key = {}
    lineart_assets = _lineart_asset_map(root) if lineart_manifest else {}
    rework = _lineart_rework(root) if lineart_manifest else {}
    for item in shots:
        if not isinstance(item, dict):
            add("E_STORYBOARD_PREVIEW_INVALID", "shot entry is not an object")
            continue
        try:
            key = (item.get("key") or _key(item.get("job"), item.get("shot"), item.get("moment"))
                   if lineart_manifest else
                   item.get("key") or _planned_key(root, project, item.get("job"), item.get("shot"),
                                                   item.get("moment")))
        except (ValueError, TypeError) as exc:
            add("E_STORYBOARD_PREVIEW_INVALID", f"invalid shot key: {exc}")
            continue
        if key in found:
            add("E_STORYBOARD_PREVIEW_COVERAGE", f"duplicate shot {key}")
        found.append(key)
        rows_by_key[key] = item
        if lineart_manifest:
            if (str(item.get("shot_id")), str(item.get("sha256"))) in rework:
                add("E_STORYBOARD_LINEART_REWORK", f"{key}: 画布已提出返修，回到导演计划核对并更新线稿")
            asset_id = item.get("asset_id")
            asset = lineart_assets.get(str(asset_id)) if asset_id else None
            if asset is None:
                add("E_STORYBOARD_LINEART_ASSET",
                    f"{key}: lineart asset {asset_id!r} is not registered as kind={LINEART_ASSET_KIND}")
            else:
                if item.get("asset_kind") != LINEART_ASSET_KIND:
                    add("E_STORYBOARD_LINEART_ASSET", f"{key}: row asset_kind must be {LINEART_ASSET_KIND}")
                if asset.get("path") != item.get("image") or asset.get("sha256") != item.get("sha256"):
                    add("E_STORYBOARD_LINEART_ASSET",
                        f"{key}: lineart row path/hash differs from assets/manifest.json ({asset_id})")
        try:
            image = (_lineart_asset_path(root, item.get("image")) if lineart_manifest
                     else _preview_path(root, item.get("image")))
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
        if lineart_manifest:
            if item.get("asset_kind") != LINEART_ASSET_KIND:
                add("E_STORYBOARD_LINEART_ASSET", f"{key}: not a storyboard_lineart row")
            if item.get("moment") not in (None, "entry", "mid", "exit"):
                add("E_STORYBOARD_LINEART_ASSET", f"{key}: lineart moment must be entry/mid/exit")
        for sub in item.get("runtime_preview_substitutions") or []:
            if lineart_manifest:
                add("E_STORYBOARD_LINEART_INVALID", f"{key}: lineart preview cannot carry runtime stand-ins")
                break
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
                shot_no = int(item.get("shot"))
                if lineart_manifest:
                    want_shot_id = _planned_lineart_shot_id(root, project, scene, shot_no)
                    if str(item.get("shot_id") or "") != want_shot_id:
                        add("E_STORYBOARD_LINEART_BINDING",
                            f"{key}: lineart shot_id {item.get('shot_id')!r} != planned {want_shot_id!r}")
                    keyframe_id = str(item.get("keyframe_id") or "")
                    if not keyframe_id:
                        add("E_STORYBOARD_LINEART_BINDING",
                            f"{key}: lineart row must declare the selected keyframe_id")
                    elif str(item.get("asset_id") or "") != f"LINEART-{keyframe_id}":
                        add("E_STORYBOARD_LINEART_BINDING",
                            f"{key}: lineart asset must be LINEART-{keyframe_id}, got {item.get('asset_id')!r}")
                    exp = next((r for r in expected_all if r.get("key") == key), {})
                    if exp:
                        bad = (str(item.get("keyframe_id") or "") != str(exp.get("keyframe_id") or "")
                               or str(item.get("shot_id") or "") != str(exp.get("shot_id") or "")
                               or str(item.get("purpose") or "") != str(exp.get("purpose") or "")
                               or str(item.get("why_text_insufficient") or "")
                               != str(exp.get("why_text_insufficient") or "")
                               or str(item.get("panels_sha256") or "") != str(exp.get("panels_sha256") or "")
                               or int(item.get("panel_count") or 0) != int(exp.get("panel_count") or 0))
                        try:
                            item_t = float(item.get("time_position_seconds"))
                            exp_t = float(exp.get("time_position_seconds"))
                            if abs(item_t - exp_t) > _LINEART_TIME_TOL:
                                bad = True
                        except (TypeError, ValueError):
                            bad = True
                        if str(item.get("moment") or "") != str(exp.get("moment") or ""):
                            bad = True
                        if bad:
                            add("E_STORYBOARD_LINEART_BINDING",
                                f"{key}: lineart row does not match the declared lineart_keyframes entry "
                                "(keyframe_id/shot_id/time_position/moment/purpose/why_text_insufficient/panels)")
                moment = item.get("moment") or "entry"
                fp_row = item
                if lineart_manifest:
                    exp_row = next((r for r in expected_all if r.get("key") == key), None)
                    fp_row = exp_row or item
                    moment = _lineart_fp_moment(fp_row)
                try:
                    current_fp = content_fingerprint(
                        root, project, scene, shot_no, moment,
                        plan_only=True if (lineart_manifest or plan_only_manifest) else None)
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
    # Continuity boards are review aids recorded only when they were produced; they never count as pages.
    for item in doc.get("continuity_boards") or []:
        if not isinstance(item, dict):
            add("E_STORYBOARD_PREVIEW_PAGES", "continuity board entry is not an object")
            continue
        try:
            board = _preview_path(root, item.get("file"))
        except (ValueError, OSError) as exc:
            add("E_STORYBOARD_PREVIEW_PAGES", f"continuity board: {exc}")
            continue
        if not board.is_file() or sha(board) != item.get("sha256"):
            add("E_STORYBOARD_PREVIEW_PAGES", f"continuity board missing or changed: {item.get('file')}")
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
            for message in _action_dependency_issues(root, key, row, rows_by_key):
                add("E_STORYBOARD_PREVIEW_ACTION", message)
            # Cross-Shot stills are reconciled the same way: plan vs receipt vs the packed upstream.
            for message in _visual_dependency_issues(root, key, row, rows_by_key):
                add("E_VISUAL_DEPENDENCY_STALE", message)
        _validate_action_montages(root, doc, expected_all, rows_by_key, add)
    if require_review:
        # Machine registration is the gate. Human/AI visual review is optional and
        # recorded separately; it is never required for build/generate.
        validation = doc.get("validation")
        if not isinstance(validation, dict) or validation.get("status") != "PASS":
            add("E_STORYBOARD_PREVIEW_NOT_REGISTERED",
                "missing machine validation receipt: run preview --execute or pack to auto-register "
                "the checked storyboard")
        else:
            if validation.get("kind") != "machine_check":
                add("E_STORYBOARD_PREVIEW_NOT_REGISTERED",
                    "storyboard validation kind must be machine_check")
            recorded = validation.get("project_sha256")
            if not recorded or recorded != doc.get("project_sha256"):
                add("E_STORYBOARD_PREVIEW_STALE",
                    "storyboard validation record belongs to another project revision; re-pack")
            if lineart_manifest:
                if validation.get("asset_kind") != LINEART_ASSET_KIND:
                    add("E_STORYBOARD_PREVIEW_NOT_REGISTERED",
                        "lineart validation must record asset_kind=storyboard_lineart; re-run lineart preview")
                checks = validation.get("checks") if isinstance(validation.get("checks"), list) else []
                for required in ("lineart_assets", "lineart_keyframes"):
                    if required not in checks:
                        add("E_STORYBOARD_PREVIEW_NOT_REGISTERED",
                            f"lineart validation is missing machine check {required}; re-run lineart preview")
        review = doc.get("review")
        if review is not None:
            if not isinstance(review, dict):
                add("E_STORYBOARD_PREVIEW_INVALID", "optional storyboard review record must be an object")
            else:
                if review.get("reviewer") not in ("user", "ai"):
                    add("E_STORYBOARD_PREVIEW_INVALID", "storyboard review reviewer must be user or ai")
                if not isinstance(review.get("status"), str) or not review.get("status").strip():
                    add("E_STORYBOARD_PREVIEW_INVALID", "storyboard review status is empty")
                authorization = review.get("ai_image_authorization")
                if review.get("reviewer") == "ai" and not (
                        isinstance(authorization, str) and authorization.strip()):
                    add("E_STORYBOARD_PREVIEW_INVALID", "AI review record missing ai_image_authorization")
                for field in ("reviewer", "notes", "at"):
                    value = review.get(field)
                    if not isinstance(value, str) or not value.strip():
                        add("E_STORYBOARD_PREVIEW_INVALID", f"storyboard review {field} is empty")
    return issues


def dance_preview_policy(root):
    """Dance MV visual previsualization policy declared in task/art-direction.json.

    Images are off by default. ``keyframe_only`` is the only image-bearing policy;
    it still requires explicit ``lineart_keyframes`` (whitebox) or an explicit still
    keyframe/action declaration before anything is requested. Missing block means
    no previsualization request.
    """
    path = Path(root) / "task" / "art-direction.json"
    if not path.is_file():
        return "none"
    doc = read_json(path)
    if not isinstance(doc, dict):
        raise ValueError("art-direction.json must be a JSON object")
    pv = doc.get("previsualization")
    if pv is None:
        return "none"
    if not isinstance(pv, dict):
        raise ValueError("art-direction.previsualization must be an object")
    policy = pv.get("policy", "none")
    if not isinstance(policy, str) or policy not in DANCE_PREVIEW_POLICIES:
        raise ValueError(f"invalid art-direction.previsualization.policy: {policy!r}; "
                         f"expected {', '.join(DANCE_PREVIEW_POLICIES)}")
    shots = pv.get("keyframe_shots", [])
    if not isinstance(shots, list) or not all(isinstance(x, str) and x.strip() for x in shots):
        raise ValueError("art-direction.previsualization.keyframe_shots must be a list of non-empty shot ids")
    if len(set(shots)) != len(shots):
        raise ValueError("art-direction.previsualization.keyframe_shots contains duplicates")
    pose = pv.get("pose_reference_shots", [])
    if not isinstance(pose, list) or not all(isinstance(x, str) and x.strip() for x in pose):
        raise ValueError("art-direction.previsualization.pose_reference_shots must be a list of non-empty shot ids")
    if len(set(pose)) != len(pose):
        raise ValueError("art-direction.previsualization.pose_reference_shots contains duplicates")
    if policy == "none" and (shots or pose):
        raise ValueError("art-direction.previsualization.policy 'none' cannot declare keyframe_shots "
                         "or pose_reference_shots")
    unknown = [x for x in pose if x not in shots]
    if unknown:
        raise ValueError("art-direction.previsualization.pose_reference_shots must be a subset of keyframe_shots; "
                         f"not selected as H3 keyframes: {unknown}")
    return policy


def dance_keyframe_shots(root):
    """Validated ``previsualization.keyframe_shots`` list (may be empty)."""
    dance_preview_policy(root)
    path = Path(root) / "task" / "art-direction.json"
    if not path.is_file():
        return []
    doc = read_json(path)
    pv = doc.get("previsualization") if isinstance(doc, dict) else None
    return list((pv or {}).get("keyframe_shots") or []) if isinstance(pv, dict) else []


def dance_pose_reference_shots(root):
    """Director-explicit pose-structure shot ids (subset of keyframe_shots; default empty)."""
    dance_preview_policy(root)
    path = Path(root) / "task" / "art-direction.json"
    if not path.is_file():
        return []
    doc = read_json(path)
    pv = doc.get("previsualization") if isinstance(doc, dict) else None
    return list((pv or {}).get("pose_reference_shots") or []) if isinstance(pv, dict) else []


def _has_required_action_previs(node):
    if isinstance(node, dict):
        ap = node.get("action_previsualization")
        if isinstance(ap, dict) and ap.get("status") == "required" and ap.get("moments"):
            return True
        return any(_has_required_action_previs(v) for v in node.values())
    if isinstance(node, list):
        return any(_has_required_action_previs(v) for v in node)
    return False


def preview_enforced(root, route):
    """Whether a preview receipt is gated: only explicit visual keyframe/action needs.

    Text-only direction is complete without images. A project is gated only when
    the director explicitly selected ``lineart_keyframes``, still ``keyframe_shots``
    or required ``action_previsualization`` moments.
    """
    root = Path(root)
    if route not in ("drama", "dance"):
        return False
    if route == "dance":
        dance_preview_policy(root)
        keyframes = dance_keyframe_shots(root)
    else:
        keyframes = []
    specs = lineart_keyframe_specs(root, {"mode": route})
    if specs or keyframes:
        return True
    plan_path = _director_plan_path(root, {"mode": route})
    if plan_path.is_file():
        try:
            doc = read_json(plan_path)
        except (OSError, ValueError):
            return False
        if _has_required_action_previs(doc):
            return True
    return False


def approved_errors(root):
    root = Path(root).resolve()
    path = root / APPROVED_PATH
    if not path.is_file():
        return [{"code": "E_STORYBOARD_PREVIEW_MISSING",
                 "reason": "声明的 lineart_keyframes / keyframe_shots / 动作预演需要 task/storyboard-preview.json；"
                           "先按显式关键帧登记资产再运行 image --project P preview --source auto。"
                           "没有显式关键帧时不要求任何图片。"}]
    if not path.resolve().is_relative_to(root):
        return [{"code": "E_STORYBOARD_PREVIEW_INVALID", "reason": "storyboard receipt escapes project"}]
    try:
        doc = read_json(path)
    except (OSError, ValueError) as exc:
        return [{"code": "E_STORYBOARD_PREVIEW_INVALID", "reason": f"cannot read storyboard receipt: {exc}"}]
    issues = validate_manifest(root, doc, require_review=True)
    if issues:
        return issues
    return keyframe_binding_errors(root)


def _storyboard_shot_lookup(root, project):
    """Map storyboard shot ids / stable keys to (job, numeric shot)."""
    root = Path(root).resolve()
    scenes = [s for s in (project.get("scenes") or []) if isinstance(s, dict)]
    by_id = {str(s.get("id")): s for s in scenes if s.get("id")}
    lookup = {}
    sb_path = root / "task" / "storyboard.json"
    if sb_path.is_file():
        try:
            sb = read_json(sb_path)
        except (OSError, ValueError):
            sb = {}
        try:
            jobs = dance_jobs.jobs_for_storyboard(sb) if isinstance(sb, dict) else []
        except dance_jobs.DanceJobsError:
            jobs = []
        for idx, desc in enumerate(jobs):
            job = str(desc.get("id") or "")
            if job not in by_id and idx < len(scenes):
                job = str(scenes[idx].get("id") or "")
            if not job:
                continue
            for pos, shot in enumerate(desc.get("shots") or [], 1):
                num = pos
                if desc.get("legacy_single_job"):
                    number = shot.get("shot_number", shot.get("number", pos))
                    if isinstance(number, bool) or not isinstance(number, (int, float, str)):
                        number = pos
                    try:
                        num = int(number)
                    except (TypeError, ValueError):
                        num = pos
                for ident in (shot.get("id"), shot.get("shot_id"), shot.get("key")):
                    if isinstance(ident, str) and ident.strip():
                        lookup[ident.strip()] = {"job": job, "shot": num}
                for ident in (f"{job}-SH{num:02d}", f"{job}-shot{num:02d}", f"{job}-{num}"):
                    lookup.setdefault(ident, {"job": job, "shot": num})
    return lookup, by_id


def _resolve_keyframe_shot(root, project, value):
    lookup, by_id = _storyboard_shot_lookup(root, project)
    if value in lookup:
        return dict(lookup[value])
    match = re.fullmatch(r"(.+?)-(?:SH|shot)?(\d+)", value, flags=re.I)
    if match and match.group(1) in by_id:
        return {"job": match.group(1), "shot": int(match.group(2))}
    raise ValueError(f"keyframe_shots references unknown shot id: {value!r}")


def _binding_error(reason):
    return {"code": "E_STORYBOARD_KEYFRAME_UNBOUND", "reason": reason}


def keyframe_binding_errors(root):
    """Verify declared keyframe_shots were actually registered and bound."""
    root = Path(root).resolve()
    shots = dance_keyframe_shots(root)
    if not shots:
        return []
    receipt_path = root / APPROVED_PATH
    if not receipt_path.is_file():
        return [_binding_error("keyframe_shots declared but registered storyboard preview is missing")]
    try:
        receipt = read_json(receipt_path)
        refmap = read_json(root / "task" / "reference-map.json")
        manifest = read_json(root / "assets" / "manifest.json")
    except (OSError, ValueError) as exc:
        return [_binding_error(f"cannot read keyframe binding records: {exc}")]
    if not isinstance(receipt, dict) or not isinstance(refmap, dict):
        return [_binding_error("storyboard preview/reference-map is invalid for keyframe binding")]
    bindings = receipt.get("keyframe_bindings")
    if not isinstance(bindings, list):
        return [_binding_error("registered storyboard preview has no keyframe_bindings; re-pack to register keyframe_shots")]
    by_shot = {str(b.get("shot_id")): b for b in bindings if isinstance(b, dict) and b.get("shot_id")}
    by_asset = {a.get("asset_id"): a for a in (refmap.get("assets") or []) if isinstance(a, dict) and a.get("asset_id")}
    manifest_by_id = {a.get("asset_id"): a for a in ((manifest or {}).get("assets") or [])
                      if isinstance(a, dict) and a.get("asset_id")}
    errors = []
    for shot_id in shots:
        binding = by_shot.get(shot_id)
        if binding is None:
            errors.append(_binding_error(f"keyframe shot {shot_id} is not registered by pack"))
            continue
        asset_id = binding.get("asset_id")
        if not asset_id or asset_id not in by_asset or asset_id not in manifest_by_id:
            errors.append(_binding_error(f"keyframe shot {shot_id} asset {asset_id!r} is not bound in reference-map/assets"))
            continue
        row = by_asset[asset_id]
        if row.get("source") != binding.get("source"):
            errors.append(_binding_error(f"keyframe shot {shot_id}: reference-map source differs from registered still"))
        scope = row.get("effective_scope") or [row.get("scope")]
        if str(binding.get("job")) not in {str(x).removeprefix("job:") for x in scope if x}:
            errors.append(_binding_error(f"keyframe shot {shot_id}: reference-map scope does not bind job {binding.get('job')}"))
        file_path = root / str(binding.get("source") or "")
        if not file_path.is_file() or sha(file_path) != binding.get("sha256"):
            errors.append(_binding_error(f"keyframe shot {shot_id}: registered asset file/hash is stale or missing"))
    return errors


def _next_picture_number(reference_map):
    used = []
    for asset in reference_map.get("assets") or []:
        if isinstance(asset, dict):
            m = re.fullmatch(r"<Picture\s+(\d+)>", str(asset.get("label") or ""), flags=re.I)
            if m:
                used.append(int(m.group(1)))
    for ref in reference_map.get("references") or []:
        if not isinstance(ref, dict):
            continue
        if isinstance(ref.get("picture"), int):
            used.append(ref["picture"])
        m = re.fullmatch(r"(?:picture_)?(\d+)", str(ref.get("slot") or ""), flags=re.I)
        if m:
            used.append(int(m.group(1)))
    return max(used, default=0) + 1


def _bind_approved_keyframes(root, doc, project, pack_rel):
    """Register machine-checked keyframe_shots as assets and bind soft references per Job."""
    root = Path(root).resolve()
    shots = dance_keyframe_shots(root)
    if not shots:
        return []
    import asset_manager
    rm_path = root / "task" / "reference-map.json"
    if rm_path.is_file():
        refmap = read_json(rm_path)
        if not isinstance(refmap, dict):
            raise ValueError("task/reference-map.json must be a JSON object")
    else:
        refmap = {"references": [], "assets": []}
    refmap.setdefault("references", [])
    refmap.setdefault("assets", [])
    if not isinstance(refmap["references"], list) or not isinstance(refmap["assets"], list):
        raise ValueError("task/reference-map.json references/assets must be lists")
    rows = [r for r in (doc.get("shots") or []) if isinstance(r, dict)]
    bindings = []
    changed = False
    pose_shots = set(dance_pose_reference_shots(root))
    for shot_id in shots:
        target = _resolve_keyframe_shot(root, project, shot_id)
        # Reference authority is a director decision, not list order: every
        # selected still defaults to composition-only. Only an explicitly
        # chosen pose_reference_shots entry carries pose_structure.
        pose_ref = shot_id in pose_shots
        matches = [r for r in rows
                   if str(r.get("job")) == target["job"] and int(r.get("shot")) == target["shot"]]
        if not matches:
            raise ValueError(f"keyframe shot {shot_id} has no registered storyboard still")
        row = next((r for r in matches if not r.get("moment")), matches[0])
        image_path = _preview_path(root, row.get("image"))
        if not image_path.is_file() or sha(image_path) != row.get("sha256"):
            raise ValueError(f"keyframe shot {shot_id} still missing or hash changed: {row.get('image')}")
        imported = asset_manager.import_file(
            root, image_path, kind="storyboard_keyframe",
            source_info={"type": "storyboard_keyframe", "preview_manifest": pack_rel,
                         "preview_key": row.get("key"), "shot_id": shot_id,
                         "preview_sha256": row.get("sha256")})
        asset = imported["asset"]
        existing = next((a for a in refmap["assets"]
                         if isinstance(a, dict) and a.get("asset_id") == asset["asset_id"]), None)
        if existing is None:
            label = f"<Picture {_next_picture_number(refmap)}>"
            scope_value = f"job:{target['job']}"
            asset_role = "pose_structure" if pose_ref else "camera_composition"
            asset_roles = (["pose_structure", "camera_composition"] if pose_ref
                           else ["camera_composition"])
            asset_controls = (["pose", "expression", "composition"] if pose_ref
                              else ["composition"])
            preserve = ([f"已登记分镜静帧 {shot_id} 的姿态、表情与构图"] if pose_ref
                        else [f"已登记分镜静帧 {shot_id} 的构图与摄影关系（不提供姿态约束）"])
            refmap["assets"].append({
                "label": label,
                "asset_id": asset["asset_id"],
                "source": asset["path"],
                "role": asset_role,
                "roles": asset_roles,
                "controls": asset_controls,
                "reference_mode": "pose_structure" if pose_ref else "composition_only",
                "preserve": preserve,
                "forbid": [
                    "覆盖人物身份、服装、场景或道具权威",
                    "充当首帧、尾帧或时间码关键帧",
                    "在未声明的 Job 生效",
                ],
                "scope": scope_value,
                "effective_scope": [scope_value],
            })
            refmap["references"].append({
                "id": "ref_kf_" + re.sub(r"[^A-Za-z0-9_-]+", "_", shot_id).strip("_").lower(),
                "slot": label.strip("<>").lower().replace(" ", "_"),
                "picture": int(re.search(r"(\d+)", label).group(1)),
                "file": asset["path"],
                "role": [asset_role],
                "scopes": [scope_value],
                "notes": (f"已登记分镜静帧 {shot_id}（{row.get('key')}）"
                          f"作为 {asset_role} 软参考；只绑定 {target['job']}；"
                          + ("本 Job 唯一姿态参考。" if pose_ref else
                             "只作构图参考，不叠加姿态约束；未按时间码绑定。")),
            })
            changed = True
        else:
            label = str(existing.get("label") or "")
        bindings.append({
            "shot_id": shot_id, "job": target["job"], "shot": target["shot"],
            "preview_key": row.get("key"), "moment": row.get("moment"),
            "image": row.get("image"), "sha256": row.get("sha256"),
            "asset_id": asset["asset_id"], "source": asset["path"], "label": label,
            "scope": f"job:{target['job']}",
            "reference_mode": "pose_structure" if pose_ref else "composition_only",
            "pose_reference": pose_ref,
        })
    if changed or not rm_path.is_file():
        rm_path.parent.mkdir(parents=True, exist_ok=True)
        rm_path.write_text(json.dumps(refmap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return bindings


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
    status = action_previs_status(ap, f"{scene.get('id')}: action_previsualization",
                                  block_unresolved=False)
    if status != "required":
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
    status = action_previs_status(ap, f"{scene.get('id')}: action_previsualization",
                                  block_unresolved=False)
    if status != "required":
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


def _render_integrity_issues(root, draft, key, run):
    """A rendered still whose recorded real inputs no longer match the files on disk.

    An old version kept after a failed re-render stays viewable, but the contract must still say
    that it no longer matches what is on disk now.
    """
    issues = []
    for item in (run.get("input_plan") if isinstance(run.get("input_plan"), list) else []):
        if not isinstance(item, dict) or not item.get("file"):
            continue
        path = Path(root) / item["file"]
        if not path.is_file() or sha(path) != item.get("sha256"):
            issues.append(f"E_VISUAL_RENDER_STALE: input <image{item.get('index')}> ({item.get('kind')}) of {key} "
                          "is missing or changed since it was rendered; re-run render-all --resume")
    prompt = Path(draft) / (key + ".txt")
    if prompt.is_file() and run.get("still_prompt_sha256") and sha(prompt) != run["still_prompt_sha256"]:
        issues.append(f"E_VISUAL_RENDER_STALE: still prompt of {key} changed after it was rendered; "
                      "re-run render-all --resume")
    return issues


def _action_dependency_issues(root, key, row, index):
    """Same-Shot action dependencies of one packed still vs the receipt and the packed upstream."""
    issues = []
    for dep in row.get("action_dependency_inputs") or []:
        if not isinstance(dep, dict):
            continue
        mid = str(dep.get("moment_id"))
        if (str(dep.get("upstream_job")) != str(row["job"])
                or int(dep.get("upstream_shot") or 1) != int(row["shot"])
                or str(dep.get("upstream_moment")) != ACTION_MOMENT_PREFIX + mid):
            issues.append(f"{key}: action dependency identity does not match {row['job']} shot {row['shot']} moment {mid}")
            continue
        try:
            path = _preview_path(root, dep.get("file"))
        except (ValueError, OSError) as exc:
            issues.append(f"{key}: action dependency image ({mid}): {exc}")
            continue
        if not path.is_file() or sha(path) != dep.get("sha256"):
            issues.append(f"{key}: action dependency image missing or hash mismatch ({mid})")
            continue
        up = index.get(_key(row["job"], row["shot"], ACTION_MOMENT_PREFIX + mid))
        if up is None or up.get("sha256") != dep.get("sha256"):
            issues.append(f"{key}: action dependency {mid} is stale or does not match the packed upstream "
                          "action-moment still")
    return issues


def _visual_dependency_issues(root, key, row, index):
    """Cross-Shot dependencies of one still: the plan, the receipt and the packed upstream must agree.

    Returns plain reasons; callers attach E_VISUAL_DEPENDENCY_STALE.
    """
    if row.get("dependency_inputs") is None:
        return []           # receipt from before the continuity contract: no cross-Shot dependency exists
    issues = []
    want = {str(d.get("source_key")): d for d in row.get("visual_dependencies") or [] if d.get("passed", True)}
    have = [d for d in row["dependency_inputs"] if isinstance(d, dict) and d.get("kind") == "visual"]
    keys = [str(d.get("source_key")) for d in have]
    missing = sorted(set(want) - set(keys))
    extra = sorted(set(keys) - set(want))
    duplicate = sorted({k for k in keys if keys.count(k) > 1})
    if missing or extra or duplicate:
        issues.append(f"{key}: visual dependency records do not match the plan "
                      f"(missing={missing} extra={extra} duplicate={duplicate}); re-render/pack")
    for dep in have:
        source = want.get(str(dep.get("source_key")))
        if source is None:
            continue
        if list(dep.get("inherit") or []) != list(source.get("inherit") or []):
            issues.append(f"{key}: upstream still {dep.get('source_key')} inherit={dep.get('inherit')!r} "
                          f"does not match plan inherit={source.get('inherit')!r}")
            continue
        try:
            path = _preview_path(root, dep.get("file"))
        except (ValueError, OSError) as exc:
            issues.append(f"{key}: upstream still {dep.get('source_key')} image: {exc}")
            continue
        if not path.is_file() or sha(path) != dep.get("sha256"):
            issues.append(f"{key}: upstream still {dep.get('source_key')} image missing or hash mismatch")
            continue
        up = index.get(str(dep.get("source_key")))
        if up is None or up.get("sha256") != dep.get("sha256"):
            issues.append(f"{key}: upstream still {dep.get('source_key')} no longer matches the packed still "
                          f"— re-render {key} after the upstream change")
    return issues


def pack(root, project, draft, renders, out, per_page=9, continuity_board=False):
    """Compose pure-image grid pages and the preview manifest in two phases.

    Phase 1 indexes every packed still (selected image, hash, receipt) without assuming any order;
    phase 2 verifies each dependency against that index, so an upstream still may sit in any Job or
    Shot and generation order never has to match editorial order.
    """
    root = Path(root).resolve()
    draft = Path(draft).resolve()
    renders = Path(renders).resolve()
    out = Path(out).resolve()
    preview_root = (root / "previews" / "storyboard").resolve()
    if not out.is_relative_to(preview_root) or out == preview_root:
        raise ValueError("--out-dir must be a new child directory of PROJECT/previews/storyboard")
    if out.exists():
        raise FileExistsError(out)
    if not 1 <= int(per_page) <= MAX_ACTION_PANELS:
        raise ValueError(f"--per-page must be 1..{MAX_ACTION_PANELS}")
    packets = _packets_in_order(draft)
    if not packets:
        raise ValueError("No preview packets found in --draft")
    order = {s["id"]: i for i, s in enumerate(project.get("scenes") or [])}
    by_id = {s["id"]: s for s in project.get("scenes") or []}
    packets.sort(key=lambda item: _packet_sort_key(item, order, by_id))
    shot_rows = []
    image_paths = []
    index = {}
    # ---- phase 1: index every still
    for path, saved in packets:
        scene = by_id.get(saved["job"])
        if scene is None:
            raise ValueError(f"{path.name}: unknown Job {saved['job']}")
        moment = saved.get("moment") or "entry"
        if not saved.get("content_fingerprint"):
            raise ValueError(f"{path.stem}: packet predates the content-fingerprint preview contract; re-prepare")
        # P0-E: 已渲染图绑定导演内容指纹；只重编号/挪绑定位置/重写正文措辞不算内容变化，
        # 可以复用同一张真实静帧重新 pack（机器检查通过后自动登记，无需人工确认）。动作、姿态、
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
        if run.get("experimental_plain_prompt"):
            raise ValueError(
                f"{path.stem}: E_STORYBOARD_PREVIEW_EXPERIMENTAL: this still was rendered without the "
                "compiler-owned reference authority (--experimental-plain-prompt); an experimental comparison "
                "still cannot satisfy the formal storyboard approval contract — re-render it normally")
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
        dep_recorded = [d for d in run.get("action_dependency_inputs") or [] if isinstance(d, dict)]
        dep_want = [str(d.get("moment_id")) for d in saved.get("action_dependencies") or []]
        dep_have = [str(d.get("moment_id")) for d in dep_recorded]
        if sorted(dep_want) != sorted(dep_have):
            raise ValueError(f"{path.stem}: action dependency inputs not fully recorded in preview-run")
        for message in _render_integrity_issues(root, draft, path.stem, run):
            raise ValueError(message)
        action = action_moment_spec(scene, saved["shot"], moment) if _is_action_moment(moment) else None
        key = saved.get("key") or _planned_key(root, project, saved["job"], saved["shot"], moment)
        expected_key = _planned_key(root, project, saved["job"], saved["shot"], moment)
        if key != expected_key:
            raise ValueError(f"{path.stem}: preview key {key} no longer matches planned key {expected_key}; re-prepare")
        row = {
            "key": key, "job": saved["job"], "shot": saved["shot"], "moment": moment,
            "action_moment": _action_identity(action) if action else None,
            "content_fingerprint": saved["content_fingerprint"],
            "image": image.relative_to(root).as_posix(), "sha256": sha(image),
            "runtime_preview_substitutions": run.get("runtime_preview_substitutions") or [],
            "action_dependency_inputs": dep_recorded,
        }
        if isinstance(run.get("dependency_inputs"), list):
            row["dependency_inputs"] = run.get("dependency_inputs") or []
        if isinstance(saved.get("visual_dependencies"), list):
            row["visual_dependencies"] = [
                {"source_key": d.get("source_key"), "passed": bool(d.get("passed", True)),
                 "inherit": list(d.get("inherit") or []),
                 "inherit_declared": list(d.get("inherit_declared") or d.get("inherit") or [])}
                for d in saved["visual_dependencies"] if isinstance(d, dict)]
        if key in index:
            raise ValueError(f"{path.stem}: duplicate still {key}")
        index[key] = row
        image_paths.append(image)
        shot_rows.append(row)
    # ---- phase 2: verify every dependency against the complete index
    for row in shot_rows:
        key = row["key"]
        for message in _action_dependency_issues(root, key, row, index):
            raise ValueError(message)
        for message in _visual_dependency_issues(root, key, row, index):
            raise ValueError(f"E_VISUAL_DEPENDENCY_STALE: {message}")
    try:
        from PIL import Image  # noqa: F401
    except ImportError as exc:
        raise SystemExit("多格拼版需要 Pillow。请在当前 Python 环境安装 Pillow。") from exc
    out.mkdir(parents=True, exist_ok=False)
    pages = []
    for pi in range(0, len(image_paths), int(per_page)):
        chunk = image_paths[pi:pi + int(per_page)]
        page_file = out / f"storyboard-{pi // int(per_page) + 1:02d}.png"
        _paste_grid(chunk, page_file, min(3, len(chunk)), max_side=2048)
        pages.append({
            "file": page_file.relative_to(root).as_posix(),
            "sha256": sha(page_file),
            "shots": [shot_rows[pi + j]["key"] for j in range(len(chunk))],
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
    # 连续性对照板（可选）：每条跨镜头依赖一行，左上游、右本镜，供用户看图核对跨镜头连续性。
    # 它只是审核辅助：不进 pages（pages 必须恰好覆盖每个镜头一次），也不进任何模型输入。
    continuity_boards = []
    if continuity_board:
        for row in shot_rows:
            key = row["key"]
            sources = [str(d.get("source_key")) for d in row.get("visual_dependencies") or []
                       if d.get("passed", True) and str(d.get("source_key")) in index]
            if not sources:
                continue
            board_file = out / f"continuity-{key}.png"
            _paste_grid([panel for source in sources
                         for panel in (root / index[source]["image"], root / row["image"])], board_file, 2)
            continuity_boards.append({
                "file": board_file.relative_to(root).as_posix(), "sha256": sha(board_file),
                "still": key, "upstream": sources,
                "layout": "one row per dependency: upstream still on the left, this still on the right"})
    manifest = {
        "schema_version": "storyboard-preview/v2",
        "purpose": "preview_only",
        "mode": project.get("mode"),
        "project_sha256": _project_stamp(root, project),
        "shots": shot_rows,
        "pages": pages,
        "action_montages": action_montages,
    }
    if project.get("_preview_plan_only"):
        manifest["source"] = "director_plan"
    if continuity_boards:
        manifest["continuity_boards"] = continuity_boards
    issues = validate_manifest(root, manifest, project=project)
    if issues:
        raise ValueError("; ".join(f"{i['code']}: {i['reason']}" for i in issues[:6]))
    pack_path = out / "pack.json"
    pack_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Machine checks passed: automatically register the current storyboard asset
    # and its optional keyframe bindings. Human visual review is never required.
    register_checked_preview(root, pack_path, project=project)
    return pack_path


MACHINE_CHECKS = (
    "manifest", "coverage", "content_fingerprint", "pages",
    "dependencies", "runtime_preview", "keyframe_bindings",
)
LINEART_MACHINE_CHECKS = MACHINE_CHECKS + ("lineart_assets", "lineart_keyframes")


def _atomic_write_json(path, doc):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def register_checked_preview(root, pack_path, project=None):
    """Auto-register a machine-checked storyboard pack as task/storyboard-preview.json.

    This is the only automatic writer of the gate receipt. Machine validation is
    recorded in ``validation``; any existing ``review`` is kept only for the same
    pack hash, and this function never creates or fabricates human review fields.
    """
    root = Path(root).resolve()
    pack_path = Path(pack_path).resolve()
    if not pack_path.is_file():
        raise ValueError(f"pack manifest not found: {pack_path}")
    if not pack_path.is_relative_to(root):
        raise ValueError("pack manifest must live inside the project")
    if project is None:
        project = load_preview_project(root)
    doc = read_json(pack_path)
    issues = validate_manifest(root, doc, project=project)
    if issues:
        raise ValueError("; ".join(f"{i['code']}: {i['reason']}" for i in issues[:6]))
    doc = dict(doc)
    pack_rel = pack_path.relative_to(root).as_posix()
    fingerprint = sha(pack_path)
    lineart_mode = doc.get("asset_kind") == LINEART_ASSET_KIND
    # Lineart is framing/staging control only, never a storyboard_keyframe or identity authority.
    bindings = [] if lineart_mode else _bind_approved_keyframes(root, doc, project, pack_rel)
    if bindings:
        doc["keyframe_bindings"] = bindings
    doc["source_pack"] = {"file": pack_rel, "sha256": fingerprint}
    doc["validation"] = {
        "status": "PASS",
        "kind": "machine_check",
        "checked_by": "storyboard_preview",
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "project_sha256": doc.get("project_sha256"),
        "asset_kind": LINEART_ASSET_KIND if lineart_mode else "image_still",
        "checks": list(LINEART_MACHINE_CHECKS if lineart_mode else MACHINE_CHECKS),
    }
    target = root / APPROVED_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    old = read_json(target) if target.is_file() else {}
    if (isinstance(old, dict)
            and (old.get("source_pack") or {}).get("sha256") == fingerprint
            and isinstance(old.get("review"), dict)):
        doc["review"] = old["review"]
    issues = validate_manifest(root, doc, project=project, require_review=True)
    if issues:
        raise ValueError("; ".join(f"{i['code']}: {i['reason']}" for i in issues[:6]))
    _atomic_write_json(target, doc)
    issues = keyframe_binding_errors(root)
    if issues:
        raise ValueError("; ".join(f"{i['code']}: {i['reason']}" for i in issues[:6]))
    return target


def approve(root, pack_path, reviewer, notes, *, ai_image_authorization=None):
    """Optionally record a user/AI visual review on an already machine-registered preview.

    No dialog, no prompt, and no blocking gate: the receipt is valid from machine checks alone.
    This only records an explicit reviewer statement; unattended flows never call it.
    """
    root = Path(root).resolve()
    pack_path = Path(pack_path).resolve()
    if not pack_path.is_file():
        raise ValueError(f"pack manifest not found: {pack_path}")
    if reviewer not in ("user", "ai"):
        raise ValueError("reviewer must be user or ai")
    if reviewer == "ai" and not (ai_image_authorization or "").strip():
        raise ValueError("AI 读图必须提供 --ai-image-authorization 并记录用户明确授权的范围")
    if not notes or not notes.strip():
        raise ValueError("--notes is required (record what you visually checked)")
    target = register_checked_preview(root, pack_path)
    project = load_preview_project(root)
    doc = read_json(target)
    doc["review"] = {"status": "PASS", "reviewer": reviewer.strip(),
                     **({"ai_image_authorization": ai_image_authorization.strip()} if reviewer == "ai" else {}),
                     "notes": notes.strip(),
                     "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    issues = validate_manifest(root, doc, project=project, require_review=True)
    if issues:
        raise ValueError("; ".join(f"{i['code']}: {i['reason']}" for i in issues[:6]))
    _atomic_write_json(target, doc)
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
    """--dependency-image KEY=PATH: KEY is a same-Shot moment id or an upstream packet stem."""
    out = {}
    for value in values or []:
        if "=" not in value:
            raise ValueError("--dependency-image must be MOMENT_ID=PATH or UPSTREAM_STEM=PATH")
        key, path = value.split("=", 1)
        if not key or not path:
            raise ValueError("--dependency-image must be MOMENT_ID=PATH or UPSTREAM_STEM=PATH")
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




def _release_idle_preview(base):
    """Delegate to the shared runtime: ask an idle local worker to unload models."""
    import resource_runtime
    return resource_runtime.release_comfyui_idle(base)


def lineart_stage(root, project=None, *, execute=False, per_page=9):
    """Compose a small set of explicitly selected multi-panel Cinematic Storyboard Lineart sheets.

    No image is required by default. Only director-selected ``lineart_keyframes``
    entries can request lineart; ordinary shots are handled by text direction and
    H3. ``execute`` only composes pages and auto-registers machine checks.
    """
    root = Path(root).resolve()
    if project is None:
        project = load_preview_project(root)
    if not 1 <= int(per_page) <= MAX_ACTION_PANELS:
        raise ValueError(f"--per-page must be 1..{MAX_ACTION_PANELS}")
    rows, missing = _lineart_plan_rows(root, project)
    if not rows and not missing:
        return {
            "source": "none", "shot_count": 0, "keyframe_count": 0, "stills": 0,
            "generated": False, "action": "NO_LINEART_SELECTED",
            "note": "No lineart keyframes were explicitly selected. The text director plan is "
                    "authoritative; do not generate images to prove visual planning.",
        }
    summary = {
        "source": LINEART_ASSET_KIND,
        "shot_count": len(rows) + len(missing),
        "keyframe_count": len(rows) + len(missing),
        "stills": 0,
        "lineart": [{"key": r.get("key") or _key(r["job"], r["shot"], r["moment"]),
                     "keyframe_id": r.get("keyframe_id"), "shot_id": r["shot_id"],
                     "time_position": r.get("time_position"),
                     "time_position_seconds": r.get("time_position_seconds"),
                     "shot_duration": r.get("shot_duration"), "moment": r.get("moment"),
                     "purpose": r.get("purpose"),
                     "why_text_insufficient": r.get("why_text_insufficient"),
                     "panel_count": r.get("panel_count"), "panels": r.get("panels"),
                     "asset_id": r["asset_id"], "file": r["image"], "sha256": r["sha256"],
                     "width": r.get("width"), "height": r.get("height")} for r in rows],
    }
    if rows:
        summary["picture_bindings"] = lineart_bindings(root, project, rows)
    if project.get("mode") == "drama":
        from drama_timeline import project_review_targets
        targets = project_review_targets(root)
        if targets:
            summary["shot_returns"] = targets["shot_returns"]
    if missing:
        return dict(summary, action="REPAIR_LINEART", generated=False, missing=missing,
                    note="Register the missing selected multi-panel storyboard sheets "
                         "(LINEART-<keyframe_id>) before composing the keyframe board.")
    if not execute:
        return dict(summary, action="READY_LINEART", generated=False,
                    note="Selected lineart keyframes are ready; run preview --source lineart --execute "
                         "to compose pages, register the receipt and build the canvas.")
    signature = ["storyboard_lineart", int(per_page), _plan_stamp(root),
                 [(r["key"], r["job"], r["shot"], r["asset_id"], r["sha256"],
                   r["content_fingerprint"]) for r in rows]]
    identity = hashlib.sha256(json.dumps(signature, sort_keys=True).encode("utf-8")).hexdigest()[:20]
    home = root / "previews" / "storyboard" / "lineart"
    target = home / ("board-" + identity)
    manifest_path = target / "pack.json"
    generated = False
    if not target.resolve().is_relative_to(root) or target.is_symlink():
        raise ValueError("Lineart output outside project or symlinked board")
    if target.exists() and manifest_path.exists():
        if not manifest_path.is_file() or validate_manifest(
                root, read_json(manifest_path), project=project):
            raise ValueError(f"Invalid existing lineart board: {target}. Remove it or use a new project revision.")
        # Auto-recovery: restore a missing/stale gate receipt from the valid board.
        register_checked_preview(root, manifest_path, project=project)
    else:
        home.mkdir(parents=True, exist_ok=True)
        # An interrupted compose has no pack.json. Only resume our own generated pages.
        target.mkdir(parents=True, exist_ok=True)
        if any(p.is_symlink() or not p.is_file() or not re.fullmatch(r"lineart-board-\d+\.png", p.name)
               for p in target.iterdir()):
            raise ValueError(f"Unexpected files in incomplete lineart board: {target}")
        pages = []
        for start in range(0, len(rows), int(per_page)):
            chunk = rows[start:start + int(per_page)]
            page_file = target / f"lineart-board-{start // int(per_page) + 1:02d}.png"
            _paste_grid([root / r["image"] for r in chunk], page_file, min(3, len(chunk)), max_side=2048)
            pages.append({
                "file": page_file.relative_to(root).as_posix(),
                "sha256": sha(page_file),
                "shots": [r.get("key") or _key(r["job"], r["shot"], r["moment"]) for r in chunk],
            })
        manifest = {
            "schema_version": "storyboard-preview/v2",
            "purpose": "preview_only",
            "source": "director_plan",
            "asset_kind": LINEART_ASSET_KIND,
            "mode": project.get("mode"),
            "project_sha256": _plan_stamp(root),
            "shots": rows,
            "pages": pages,
            "action_montages": [],
        }
        issues = validate_manifest(root, manifest, project=project)
        if issues:
            raise ValueError("; ".join(f"{i['code']}: {i['reason']}" for i in issues[:6]))
        _atomic_write_json(manifest_path, manifest)
        register_checked_preview(root, manifest_path, project=project)
        generated = True
    canvas = root / "previews" / "storyboard" / "review" / "storyboard-canvas.html"
    canvas_result = None
    try:
        import storyboard_canvas
        canvas_result = storyboard_canvas.build_canvas(root, out=canvas, pack=manifest_path, project=project)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        canvas_result = {"status": "NOT_RUN", "reason": str(exc)[:240]}
    board = read_json(manifest_path)
    if canvas_result.get("status") != "READY":
        return dict(summary, action="REPAIR_CANVAS", generated=generated, pack=str(manifest_path),
                    receipt=str(root / APPROVED_PATH), reason=canvas_result.get("reason"))
    return dict(summary, action="READY", generated=generated, pack=str(manifest_path),
                receipt=str(root / APPROVED_PATH), board=str(target),
                pages=[p["file"] for p in board.get("pages") or []],
                canvas=str(canvas), canvas_status=(canvas_result or {}).get("status"))


def lineart_render(root, project=None, *, prompt_dir, authorized=False, engine=None,
                   base=None, seed=336):
    """Draw missing explicitly selected multi-panel storyboard sheets via the local engine only.

    This is the only built-in executor for producing the declared lineart assets.
    It refuses to call any engine without explicit ``authorized=True`` or when the
    registered local backend is unavailable; it never falls back to cloud/remote
    image generation. The director/AI writes one prompt file per selected keyframe
    using skills/storyboard-lineart/references/prompt.md.
    """
    root = Path(root).resolve()
    if project is None:
        project = load_preview_project(root)
    specs = lineart_keyframe_specs(root, project)
    if not specs:
        return {"action": "NO_LINEART_SELECTED", "generated": False, "count": 0,
                "note": "No lineart_keyframes were explicitly selected; nothing to draw."}
    rows, missing = _lineart_plan_rows(root, project)
    missing_by_id = {str(m.get("keyframe_id")): m for m in missing}
    selected_missing = []
    blocked = []
    for spec in specs:
        miss = missing_by_id.get(spec["id"])
        if miss is None:
            continue  # already registered and current
        reason = str(miss.get("reason") or "")
        if reason.startswith("missing registered storyboard_lineart asset"):
            selected_missing.append(spec)
        else:
            blocked.append({"keyframe_id": spec["id"], "shot_id": spec["shot_id"], "reason": reason})
    if blocked:
        return {"action": "REPAIR_LINEART", "generated": False, "missing": blocked,
                "note": "Selected lineart asset exists but is stale/invalid/rework; resolve it before drawing."}
    if not selected_missing:
        return {"action": "READY_LINEART", "generated": False, "count": 0,
                "note": "All selected lineart keyframes are already registered; no engine call made."}
    pdir = Path(prompt_dir).expanduser()
    if not pdir.is_absolute():
        pdir = root / pdir
    pdir = pdir.resolve()
    selected_ids = [s["id"] for s in selected_missing]
    prompt_files = {}
    missing_prompts = []
    for spec in selected_missing:
        path = pdir / f"{spec['id']}.txt"
        if not path.is_file() or not path.read_text(encoding="utf-8-sig").strip():
            missing_prompts.append(path.name)
        else:
            prompt_files[spec["id"]] = path
    if missing_prompts:
        return {"action": "WRITE_LINEART_PROMPTS", "generated": False,
                "prompt_dir": str(pdir), "selected_ids": selected_ids,
                "missing_prompts": missing_prompts,
                "note": "Write one whitebox prompt file per selected keyframe, then rerun with --authorized."}
    if authorized is not True:
        return {"action": "AWAIT_IMAGE_AUTHORIZATION", "generated": False,
                "prompt_dir": str(pdir), "selected_ids": selected_ids,
                "note": "Explicit user authorization is required (--authorized); stopped before any engine call."}
    try:
        backend = iea.require_authorized_local_image(project, authorized=True, requested=engine)
    except (ValueError, OSError) as exc:
        return {"action": "BLOCKED_LOCAL_IMAGE", "generated": False, "code": "E_IMAGE_LOCAL_ONLY",
                "selected_ids": selected_ids, "reason": str(exc)[:300],
                "note": "No registered ready local image engine; stopped. No cloud/remote fallback."}
    ratio = str((project.get("output") or {}).get("aspect_ratio") or "16:9").split(" ", 1)[0]
    if ratio not in RATIOS:
        return {"action": "BLOCKED_LOCAL_IMAGE", "generated": False, "code": "E_LINEART_ASPECT",
                "selected_ids": selected_ids, "reason": f"unsupported aspect ratio {ratio!r}"}
    try:
        import asset_manager
    except ImportError as exc:
        return {"action": "BLOCKED_LOCAL_IMAGE", "generated": False, "code": "E_ASSET_MANAGER",
                "selected_ids": selected_ids, "reason": str(exc)[:200]}
    home = root / "previews" / "storyboard" / "lineart-render"
    if home.resolve().parent != (root / "previews" / "storyboard").resolve() and not home.resolve().is_relative_to(root):
        return {"action": "BLOCKED_LOCAL_IMAGE", "generated": False, "code": "E_LINEART_PATH",
                "reason": "lineart render directory escapes project"}
    home.mkdir(parents=True, exist_ok=True)
    if home.is_symlink():
        return {"action": "BLOCKED_LOCAL_IMAGE", "generated": False, "code": "E_LINEART_PATH",
                "reason": "lineart render directory is a symlink"}
    generated, failed = [], None
    for spec in selected_missing:
        kid = spec["id"]
        with tempfile.TemporaryDirectory(prefix=f"h3-lineart-{safe_id(kid)}-", dir=home) as tmp:
            stage = Path(tmp)
            prompt_file = prompt_files[kid]
            try:
                iea.render_preview(backend, prompt_file=prompt_file, out_dir=stage, references=[],
                                   seed=int(seed), aspect_ratio=RATIOS[ratio],
                                   workflow_out=stage / "image-workflow.api.json", base=base)
                images = []
                for p in sorted(stage.iterdir()):
                    if p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp") or not p.is_file():
                        continue
                    try:
                        if p.stat().st_size <= 0 or min(image_size(p)) < MIN_PREVIEW_SIDE:
                            continue
                    except (OSError, ValueError):
                        continue
                    images.append(p)
                if not images:
                    raise ValueError(f"local engine produced no usable image for {kid}")
                source = images[0]
                imported = asset_manager.import_file(
                    root, source, kind=LINEART_ASSET_KIND, asset_id=f"LINEART-{kid}",
                    source_info={"type": "local_cinematic_storyboard_lineart", "keyframe_id": kid,
                                 "shot_id": spec["shot_id"],
                                 "time_position": spec["time_position"],
                                 "time_position_seconds": spec["time_position_seconds"],
                                 "panel_count": spec["panel_count"],
                                 "panels_sha256": spec["panels_sha256"],
                                 "why_text_insufficient": spec["why_text_insufficient"],
                                 "prompt_file": str(prompt_file),
                                 "engine": backend.get("implementation_id")})
                asset = imported["asset"]
                if asset.get("asset_id") != f"LINEART-{kid}":
                    raise ValueError(f"duplicate image content already registered as {asset.get('asset_id')!r}; "
                                     f"cannot register it as LINEART-{kid}")
                generated.append({"keyframe_id": kid, "shot_id": spec["shot_id"],
                                  "asset_id": asset["asset_id"], "path": asset["path"],
                                  "sha256": asset["sha256"],
                                  "time_position": spec["time_position"],
                                  "time_position_seconds": spec["time_position_seconds"]})
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                failed = {"keyframe_id": kid, "reason": str(exc)[:300]}
                break
    if failed:
        return {"action": "REPAIR_LINEART", "generated": bool(generated), "generated_items": generated,
                "failed": failed, "engine": backend.get("implementation_id"),
                "note": "Local lineart render stopped on failure; no cloud/remote fallback."}
    return {"action": "READY_LINEART", "generated": True, "generated_items": generated,
            "engine": backend.get("implementation_id"), "prompt_dir": str(pdir),
            "next": "image --project P preview --source lineart --execute"}


def preview_stage(root, project=None, *, execute=False, selections=None, count=None, per_page=9,
                  max_new=None, release_idle=False, workers=1,
                  seed=336, continuity_board=False, moment=None, invalidate=None,
                  source="auto"):
    """Prepare all current stills, resume rendering, auto-pack and auto-register machine checks.

    ``moment``: None/"auto" plans each still's moment from declared runtime_refs
    dependencies (default hero; source Job entry/exit where a later Job consumes it).
    ``source``: "still" keeps the on-demand real still/keyframe preview flow; "lineart"
    composes only director-selected multi-panel Cinematic Storyboard Lineart sheets and never generates
    images. "auto" defaults to no image work: selected lineart keyframes are composed
    when all are registered; explicit still/action declarations return REQUIRE_STILL;
    otherwise returns NO_IMAGES_REQUIRED. No human confirmation is required.
    """
    root = Path(root).resolve()
    if project is None:
        project = load_preview_project(root)
    source = source or "auto"
    if source not in ("auto", "lineart", "still"):
        raise ValueError("--source must be auto, lineart or still")
    if source == "lineart":
        return lineart_stage(root, project, execute=execute, per_page=per_page)
    if source == "auto":
        # Explicit lineart keyframes are the only lineart entry point.
        if lineart_keyframe_specs(root, project):
            return lineart_stage(root, project, execute=execute, per_page=per_page)
        # Explicit still keyframes or action moments require the authorized real still flow.
        keyframes = dance_keyframe_shots(root) if project.get("mode") == "dance" else []
        moments = [m["id"] for scene in project.get("scenes") or [] for m in action_moments(scene)]
        if keyframes or moments:
            return {"action": "REQUIRE_STILL", "source": "image_still", "generated": False,
                    "stills": 0, "action_moments": moments, "keyframe_shots": keyframes,
                    "note": "Declared action moments/keyframes need preview --source still; "
                            "no image is generated automatically."}
        return {"action": "NO_IMAGES_REQUIRED", "source": "none", "generated": False,
                "stills": 0, "shot_count": 0,
                "note": "No explicit lineart keyframes, still keyframes or action moments declared. "
                        "Text director plan is authoritative; do not generate images."}
    if source == "still":
        return _preview_stage_still(
            root, project, execute=execute, selections=selections, count=count, per_page=per_page,
            max_new=max_new, release_idle=release_idle, workers=workers, seed=seed,
            continuity_board=continuity_board, moment=moment, invalidate=invalidate)


def _preview_stage_still(root, project, *, execute=False, selections=None, count=None, per_page=9,
                         max_new=None, release_idle=False, workers=1,
                         seed=336, continuity_board=False, moment=None, invalidate=None):
    if count is not None and not 1 <= count <= 8:
        raise ValueError("--count must be 1..8")
    if max_new is not None and max_new < 0:
        raise ValueError("--max-new must be non-negative")
    auto_moment = moment in (None, "auto")
    default_moment = "hero" if auto_moment else moment
    moment_plan = preview_moment_plan(root, project, default_moment) if auto_moment else None
    home = root / "previews/storyboard/production"
    renders = home / "renders"
    if not renders.resolve().is_relative_to(root):
        raise ValueError("Preview output outside project")
    home.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        fresh = Path(tmp) / "draft"
        rows = prepare(root, project, fresh, None, "all", default_moment, moment_by_key=moment_plan)
        identity = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()[:20]
        draft = home / ("draft-" + identity)
        if not draft.exists():
            # Reuse authored text only for identical packets with matching render receipts.
            previous = [d for d in home.glob("draft-*") if d.is_dir() and not d.is_symlink()]
            for name, _ in rows:
                key = Path(name).stem
                child = renders / key
                if not (child / "preview-run.json").is_file():
                    continue
                run = read_json(child / "preview-run.json")
                if not _selected_image(child, run):
                    continue
                for old in previous:
                    prompt = old / (key + ".txt")
                    if (not prompt.is_symlink() and prompt.is_file() and (old / name).is_file()
                            and sha(prompt) == run.get("still_prompt_sha256")
                            and sha(old / name) == sha(fresh / name)):
                        shutil.copyfile(prompt, fresh / prompt.name)
                        break
            fresh.rename(draft)
        elif (draft.is_symlink() or any(sha(draft / f.name) != sha(f) for f in fresh.iterdir())
              or {p.name for p, _ in _packets_in_order(draft)} != {name for name, _ in rows}):
            raise ValueError(f"Generated draft changed: {draft}. Restore original packets before resuming.")
    prompts = [(draft / name).with_suffix(".txt") for name, _ in rows]
    missing = [f.name for f in prompts if not f.is_file() or not f.read_text(encoding="utf-8-sig").strip()]
    result = {"source": "image_still", "draft": str(draft), "stills": len(rows), "missing": missing}
    if moment_plan is not None:
        result["moment_plan"] = moment_plan
    if project.get("mode") == "drama":
        from drama_timeline import project_review_targets
        targets = project_review_targets(root)
        if targets:
            result["shot_returns"] = targets["shot_returns"]
    result["candidate_limit"] = len(rows) * (count or 1)
    if missing:
        return dict(result, action="WRITE_STILL_PROMPTS", generated=False)
    options = dict(resume=True, selections=selections, count=count, seed=seed, workers=workers,
                   invalidate=invalidate or None)
    if execute and max_new is not None:
        _, estimate = run_all(root, project, draft, renders, dry_run=True, **options)
        upper = len(estimate["pending"]) * (count or 1)
        if upper > max_new:
            return dict(result, action="CHECK_IMAGE_BUDGET", generated=False, new_candidates_upper=upper,
                        max_new=max_new, plan=estimate)
    # This stage owns the local image submission and knows the next locked engine.
    release_idle = release_idle or (project.get("engine") == "tela"
                                    and (project.get("engine_lock") or {}).get("locked") is True)
    base = None
    if release_idle:
        import resource_runtime
        base = resource_runtime.comfyui_base()
    def render_batch():
        return run_all(root, project, draft, renders, base=base, dry_run=not execute,
                       max_new=max_new, **options)

    if execute and project.get("mode") == "drama" and (root / "task/capability-execution-receipt.json").is_file():
        from concurrent.futures import ThreadPoolExecutor
        from gate import capability_gate
        with ThreadPoolExecutor(max_workers=1) as checks:
            check = checks.submit(capability_gate, root, runtime=True)
            images, report = render_batch()
            issues = check.result()
        result["execution_inputs"] = {"status": "BLOCKED" if issues else "PASS",
                                      "issues": issues, "full_preflight": False}
    else:
        images, report = render_batch()
    if execute and release_idle and report["rerender"]:
        result["memory_release"] = _release_idle_preview(base)
    result["reused"] = len(report["reuse"]) + len(report["reselect"])
    result["new_candidates" if execute else "new_candidates_upper"] = (
        len(report["rerender" if execute else "pending"]) * (count or 1))
    if not execute:
        return dict(result, action="AWAIT_IMAGE_AUTHORIZATION", plan=report, generated=False)
    signature = [identity, _project_stamp(root, project), per_page, continuity_board, 2048,
                 [(sha(im), sha(renders / Path(name).stem / "preview-run.json"))
                  for im, (name, _) in zip(images, rows)]]
    key = hashlib.sha256(json.dumps(signature).encode()).hexdigest()[:20]
    target = home / ("board-" + key)
    manifest = target / "pack.json"
    if target.exists():
        if target.is_symlink() or not manifest.is_file() or validate_manifest(root, read_json(manifest), project=project):
            raise ValueError(f"Invalid existing board: {target}. Use pack with a new directory.")
        # Auto-recovery: a missing/stale gate receipt is restored from the valid existing pack.
        register_checked_preview(root, manifest, project=project)
    else:
        pack(root, project, draft, renders, target, per_page=per_page, continuity_board=continuity_board)
    action = ("REPAIR_EXECUTION_INPUTS" if result.get("execution_inputs", {}).get("issues")
              else "READY")
    return dict(result, action=action, pack=str(manifest), receipt=str(root / APPROVED_PATH),
                review=report["review"], generated=bool(report["rerender"]))


def main(argv=None):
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
    run.add_argument("--dependency-image", action="append", default=[], metavar="KEY=PATH",
                     help="Upstream still for a declared dependency: KEY is a same-Shot moment id or the "
                          "upstream packet stem of another Shot (e.g. S01-shot03)")
    run.add_argument("--state-detail", choices=STATE_DETAILS, default="compact",
                     help="How much of the director's world state is transcribed into the prompt")
    run.add_argument("--experimental-plain-prompt", action="store_true",
                     help="A/B comparison only: omit the compiler-owned reference authority. Such a render "
                          "is flagged in its receipt and cannot be packed or approved")
    batch = sub.add_parser("render-all", help="Render every prepared packet in dependency order")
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
                       help="Reuse each existing render under --out-dir whose actual inputs still match; "
                            "re-render only what changed (the previous version moves to _superseded)")
    batch.add_argument("--jobs", action="append", default=[], metavar="JOB",
                       help="Render only these Jobs; repeatable. Upstream stills they depend on are reused "
                            "or need --include-dependencies")
    batch.add_argument("--include-dependencies", action="store_true",
                       help="Also re-render upstream stills outside --jobs when they are no longer valid")
    batch.add_argument("--invalidate", action="append", default=[], metavar="STEM",
                       help="Force a re-render of one packet stem even if its inputs match; repeatable")
    batch.add_argument("--dry-run", action="store_true",
                       help="Print the per-node decision (reuse / rerender / reselect / pending) as JSON; "
                            "generate nothing and write nothing")
    batch.add_argument("--state-detail", choices=STATE_DETAILS, default="compact",
                       help="How much of the director's world state is transcribed into the prompt")
    batch.add_argument("--experimental-plain-prompt", action="store_true",
                       help="A/B comparison only: omit the compiler-owned reference authority. Such renders "
                            "are flagged in their receipts and cannot be packed or approved")
    pack_p = sub.add_parser("pack", help="Compose pure-image pages, validate machine checks and auto-register the preview")
    pack_p.add_argument("--draft", required=True, type=Path)
    pack_p.add_argument("--renders", required=True, type=Path)
    pack_p.add_argument("--per-page", type=int, default=9,
                        help="Still count per grid page (1-9); re-paging never generates images")
    pack_p.add_argument("--continuity-board", action="store_true",
                        help="Also write one upstream|this-still comparison image per cross-Shot dependency "
                             "(review aid only; not a page, not a model input)")
    app = sub.add_parser("approve", help="Optionally record a user/AI visual review; no dialog, not required by the gate")
    app.add_argument("--pack", required=True, type=Path)
    app.add_argument("--reviewer", choices=("user", "ai"), required=True)
    app.add_argument("--ai-image-authorization", help="用户明确要求 AI 查看这些预演图片的原话及范围")
    app.add_argument("--notes", required=True, help="What was visually checked in the pure-image grid pages")
    stage = sub.add_parser("preview", help="按显式关键帧/动作声明准备预演；无显式需求不生成图片；--execute 自动拼版、机器检查并登记（无需人工确认）")
    lr = sub.add_parser("lineart-render", help="仅用已授权本地引擎绘制显式选中的缺失多格 Cinematic Storyboard 序列；无授权或本地不可用直接停止")
    lr.add_argument("--prompt-dir", default="previews/storyboard/lineart-prompts",
                    help="Directory containing <keyframe_id>.txt multi-panel storyboard prompts for selected lineart_keyframes")
    lr.add_argument("--authorized", action="store_true", help="用户已明确授权本次本地生图；缺少则停止且不调用引擎")
    lr.add_argument("--image-engine", default=None, help="Registered local image backend (defaults to project declaration, then qwen)")
    lr.add_argument("--base", default=None, help="Optional local backend service endpoint; remote URLs are rejected")
    lr.add_argument("--seed", type=int, default=336)
    stage.add_argument("--execute", action="store_true", help="按任务授权执行本机预演、自动拼版与自动登记，无需等待额外人工确认")
    stage.add_argument("--source", choices=("auto", "lineart", "still"), default="auto",
                       help="auto: 默认不生图（只处理显式选中的关键帧）；lineart: 仅显式 lineart_keyframes；still: 显式请求真实静帧/动作预演")
    stage.add_argument("--seed", type=int, default=336)
    stage.add_argument("--moment", choices=("auto", "entry", "hero", "exit"), default="auto",
                       help="auto (default): derive per-still moments from runtime_refs dependencies; "
                            "entry/hero/exit: force one moment for every still")
    stage.add_argument("--select", action="append", default=[], metavar="STEM=N|N")
    stage.add_argument("--count", type=int)
    stage.add_argument("--workers", type=int, choices=(1, 2), default=1,
                       help="本机并发提交上限；默认 1 串行，仅实测有提速时再用 2（不保证 GPU 并行推理）")
    stage.add_argument("--max-new", type=int, help="限制本次新增预演候选数量，超出上限不提交")
    stage.add_argument("--release-idle", action="store_true", help="本机预演结束后向空闲 ComfyUI 请求卸载模型")
    stage.add_argument("--per-page", type=int, choices=range(1, MAX_ACTION_PANELS + 1), default=9)
    stage.add_argument("--continuity-board", action="store_true")
    stage.add_argument("--invalidate", action="append", default=[], metavar="STEM",
                       help="局部返修：强制重渲指定的预演包，可重复（如 SEG01-shot03）")
    canvas = sub.add_parser("canvas", help="生成本地无限画布审片与交互选图 HTML（不生成图片、不签发通过）")
    canvas.add_argument("--out", type=Path, default=None, help="HTML 输出路径；默认 PROJECT/previews/storyboard/review/storyboard-canvas.html")
    canvas.add_argument("--pack", type=Path, default=None, help="指定 pack.json；默认取最新 board-*/pack.json")
    apply_sel = sub.add_parser("apply-selection", help="应用画布导出的选择 JSON（更新候选选择、写入局部返修清单）")
    apply_sel.add_argument("--selection", required=True, type=Path)
    a = p.parse_args(argv)
    root = a.project.resolve()
    if a.command == "preview":
        try:
            project = load_preview_project(root)
            if not isinstance(project, dict) or project.get("mode") not in ("dance", "drama", "motion_transfer", "galgame"):
                raise ValueError("Unsupported project mode")
            result = preview_stage(root, project, execute=a.execute, seed=a.seed, moment=a.moment,
                                   max_new=a.max_new, release_idle=a.release_idle, workers=a.workers,
                                   count=a.count, selections=_select_arg(a.select), per_page=a.per_page,
                                   continuity_board=a.continuity_board, invalidate=a.invalidate,
                                   source=a.source)
        except (ValueError, KeyError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
            print(json.dumps({"action": "REPAIR_PREVIEW", "code": "E_IMAGE_PREVIEW",
                              "project": str(root), "reason": str(exc)}, ensure_ascii=False))
            return 2
        print(json.dumps(result, ensure_ascii=False))
        return 2 if result["action"] in ("CHECK_IMAGE_BUDGET", "REPAIR_EXECUTION_INPUTS",
                                         "REPAIR_LINEART", "REQUIRE_STILL", "REPAIR_CANVAS") else 0
    if a.command == "lineart-render":
        try:
            result = lineart_render(root, prompt_dir=a.prompt_dir, authorized=a.authorized,
                                    engine=a.image_engine, base=a.base, seed=a.seed)
        except (ValueError, KeyError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
            print(json.dumps({"action": "REPAIR_LINEART", "code": "E_IMAGE_LINEART",
                              "project": str(root), "reason": str(exc)}, ensure_ascii=False))
            return 2
        print(json.dumps(result, ensure_ascii=False))
        return 2 if result.get("action") in ("WRITE_LINEART_PROMPTS", "AWAIT_IMAGE_AUTHORIZATION",
                                             "BLOCKED_LOCAL_IMAGE", "REPAIR_LINEART") else 0
    project = load_preview_project(root)
    if project.get("mode") not in ("dance", "drama", "motion_transfer", "galgame"):
        p.error("This preview recipe supports dance, drama, motion_transfer and galgame")
    preview_root = (root / "previews" / "storyboard").resolve()
    out = a.out_dir.resolve() if a.out_dir else None
    if a.command in ("canvas", "apply-selection"):
        try:
            import storyboard_canvas
            if a.command == "canvas":
                result = storyboard_canvas.build_canvas(root, out=a.out, pack=a.pack, project=project)
            else:
                result = storyboard_canvas.apply_selection(root, a.selection)
        except (ValueError, KeyError, OSError, RuntimeError) as exc:
            print(json.dumps({"schema": "storyboard-canvas/v1", "status": "ERROR",
                              "reason": str(exc)}, ensure_ascii=False))
            return 2
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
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
               dependency_images=_dependency_arg(a.dependency_image), count=a.count,
               state_detail=a.state_detail, experimental_plain_prompt=a.experimental_plain_prompt)
    elif a.command == "render-all":
        _, report = run_all(root, project, a.draft, out, a.base, a.seed, a.prompt_dir,
                            image_engine=a.image_engine, selections=_select_arg(a.select),
                            resume=a.resume, count=a.count, jobs=a.jobs or None,
                            include_dependencies=a.include_dependencies, invalidate=a.invalidate or None,
                            dry_run=a.dry_run, state_detail=a.state_detail,
                            experimental_plain_prompt=a.experimental_plain_prompt)
        if a.dry_run:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(f"Rendered {len(report['requested'])} requested stills; reused {len(report['reuse'])}, "
                  f"re-rendered {len(report['rerender'])}, re-selected {len(report['reselect'])}; "
                  f"review {len(report['review'])} still(s): {out / 'render-report.json'}")
    elif a.command == "pack":
        manifest = pack(root, project, a.draft, a.renders, out, per_page=a.per_page,
                        continuity_board=a.continuity_board)
        print(manifest)
    else:
        print(approve(root, a.pack, a.reviewer, a.notes, ai_image_authorization=a.ai_image_authorization))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())