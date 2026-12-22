# -*- coding: utf-8 -*-
"""Deterministic maps between director design and generated Jobs.

This module only resolves declared design facts against existing project files:
storyboard Shot Timeline -> Job generation windows -> prompt/local Shot anchors ->
visual-storyboard stills -> generated scene outputs. It also checks structural
continuity declarations (time adjacency, cross-Job continuation links, visual
dependency graph) and whether an explicitly declared reused old Job still matches
the current Job's creative design and the source output bytes.

It never judges visual quality and never signs a film review.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import dance_jobs
import storyboard_preview as sp

SCHEMA = "director-map/v1"
REUSE_SCHEMA = "segment-reuse/v1"
STATE_FILE = ".run_state.json"
REUSE_PATH = "task/segment-reuse.json"
MAP_PATH = "task/director-map.json"
TOL = 0.011
CUT_TOLERANCE_S = 0.5
DURATION_TOLERANCE_S = 0.15


def _sha_file(path):
    path = Path(path)
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_json(path):
    path = Path(path)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _round(value):
    return round(float(value), 3) if _num(value) else None


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value):
    return "sha256:" + hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _scene_by_id(project):
    return {str(s.get("id")): s for s in (project.get("scenes") or [])
            if isinstance(s, dict) and s.get("id") is not None}


def _resolve_project_arg(root, value):
    if not isinstance(value, str) or not value.strip():
        return None
    raw = Path(value).expanduser()
    path = raw if raw.is_absolute() else (Path(root) / raw)
    if path.is_file() and path.name == "project.json":
        path = path.parent
    return path.resolve()


def _state_entry(state, job_id):
    entry = (state or {}).get("scene:" + str(job_id))
    return entry if isinstance(entry, dict) else {}


def _output_status(root, project, state, job_id):
    scene = _scene_by_id(project).get(str(job_id)) or {}
    entry = _state_entry(state, job_id)
    raw_file = entry.get("file") or scene.get("file") or f"segments/{job_id}.mp4"
    path = Path(str(raw_file))
    path = path if path.is_absolute() else Path(root) / path
    status = entry.get("status") or ("not_started" if not path.is_file() else "present_unrecorded")
    actual_sha = _sha_file(path)
    recorded_sha = entry.get("output_sha256")
    if status == "completed":
        verified = bool(actual_sha and recorded_sha and actual_sha == recorded_sha)
    else:
        verified = False
    return {
        "status": status,
        "file": str(path),
        "exists": path.is_file(),
        "sha256": actual_sha,
        "recorded_sha256": recorded_sha,
        "output_ok": verified,
    }


def _asset_file_map(project):
    mapping = {}
    for item in project.get("assets") or []:
        if not isinstance(item, dict):
            continue
        aid = item.get("id")
        file_value = item.get("file") or item.get("path")
        if aid and isinstance(file_value, str) and file_value:
            mapping[str(aid)] = file_value
    return mapping


def _ref_hashes(root, project, scene):
    files = []
    for value in scene.get("ref_files") or []:
        if isinstance(value, str) and value:
            files.append(_sha_file(Path(root) / value))
    assets = _asset_file_map(project)
    for aid in scene.get("ref_assets") or []:
        path = assets.get(str(aid))
        files.append(_sha_file(Path(root) / path) if path else "missing")
    return files


def _job_design_payload(root, project, job_id, board=None):
    """Creative inputs that must match before an old generated Job may be reused."""
    root = Path(root).resolve()
    scenes = _scene_by_id(project)
    scene = scenes.get(str(job_id))
    if not scene:
        return None, None
    if board is None:
        board = dance_jobs.read_storyboard(root)
    job = dance_jobs.job_by_id(board, str(job_id)) if board else None
    prompt_file = job.get("prompt_file") if job else None
    prompt_file_sha = _sha_file(root / prompt_file) if prompt_file else None
    shots = []
    if job:
        for shot in job.get("shots") or []:
            if not isinstance(shot, dict):
                continue
            normalized = {k: v for k, v in shot.items()
                          if k not in ("id", "continued_from", "continues_as", "shot_number", "number")}
            shots.append(normalized)
    payload = {
        "prompt": scene.get("prompt") or "",
        "prompt_file_sha256": prompt_file_sha,
        "seconds": scene.get("seconds"),
        "ref_hashes": _ref_hashes(root, project, scene),
        "audio_sha256": _sha_file(root / str(scene["audio_file"])) if scene.get("audio_file") else None,
        "audio_driver_sha256": (_sha_file(root / str(scene["audio_driver_file"]))
                                if scene.get("audio_driver_file") else None),
        "first_frame_sha256": (_sha_file(root / str(scene["first_frame"]))
                               if scene.get("first_frame") else None),
        "last_frame_sha256": (_sha_file(root / str(scene["last_frame"]))
                              if scene.get("last_frame") else None),
        "render_strategy": scene.get("render_strategy"),
        "window_plan": scene.get("window_plan"),
        "storyboard_shots": shots or None,
    }
    return payload, _digest(payload)


def job_design_digest(root, project, job_id):
    """Stable digest of one Job's creative inputs (current project or old project)."""
    payload, digest = _job_design_payload(Path(root).resolve(), project, str(job_id))
    return digest, payload


def _prompt_report(root, job):
    path = Path(root) / job["prompt_file"]
    issues = []
    if not path.is_file():
        issues.append({"code": "E_MAP_PROMPT_MISSING",
                       "reason": f"{job['id']}: 提示词文件不存在 {job['prompt_file']}"})
        return {"file": job["prompt_file"], "present": False, "sha256": None,
                "anchors": [], "missing_anchors": list(range(1, len(job["shots"]) + 1)),
                "extra_anchors": []}, issues
    text = path.read_text(encoding="utf-8")
    anchors = {}
    try:
        _, blocks = sp.shot_blocks(text)
        anchors = {int(k): v.get("start") for k, v in blocks.items()}
    except (ValueError, TypeError, AttributeError) as exc:
        issues.append({"code": "E_MAP_PROMPT_INVALID",
                       "reason": f"{job['id']}: 提示词镜头锚点无法解析：{exc}"})
    want = list(range(1, len(job["shots"]) + 1))
    missing = [n for n in want if n not in anchors]
    extra = [n for n in sorted(anchors) if n not in want]
    if missing:
        issues.append({"code": "E_MAP_PROMPT_COVERAGE",
                       "reason": f"{job['id']}: 计划 {len(want)} 镜但提示词缺少 [Shot N]：{missing}"})
    if extra:
        issues.append({"code": "E_MAP_PROMPT_COVERAGE",
                       "reason": f"{job['id']}: 提示词多出未映射的 [Shot N]：{extra}"})
    return {
        "file": job["prompt_file"],
        "present": True,
        "sha256": _sha_file(path),
        "anchors": [{"local_shot": n, "start": anchors[n]} for n in sorted(anchors)],
        "missing_anchors": missing,
        "extra_anchors": extra,
    }, issues


def _preview_report(root, project, job, scene):
    """Per-Job rows from the visual storyboard manifest plus stale/missing facts."""
    manifest_path = Path(root) / "task/storyboard-preview.json"
    doc = _read_json(manifest_path)
    if not isinstance(doc, dict):
        return {"present": False, "approved": False, "still_rows": [],
                "missing_still_shots": [s.get("id") for s in job["shots"]],
                "stale_shots": [], "issues": [{
                    "code": "E_MAP_PREVIEW_MISSING",
                    "reason": f"{job['id']}: 缺少 task/storyboard-preview.json 视觉分镜预演回执"}]}
    manifest_issues = sp.validate_manifest(Path(root), doc, project)
    job_issues = [{"code": "E_MAP_PREVIEW",
                   "reason": f"{job['id']}: {i.get('code')}: {i.get('reason')}"}
                  for i in manifest_issues
                  if str(job["id"]) in str(i.get("reason") or "")]
    approved_errors = sp.approved_errors(Path(root))
    approved = not approved_errors
    rows_by_shot = {}
    for item in doc.get("shots") or []:
        if not isinstance(item, dict) or str(item.get("job")) != str(job["id"]):
            continue
        try:
            number = int(item.get("shot"))
        except (TypeError, ValueError):
            continue
        rows_by_shot.setdefault(number, []).append(item)
    still_rows, missing, stale = [], [], []
    for pos, shot in enumerate(job["shots"], 1):
        items = rows_by_shot.get(pos) or []
        if not items:
            missing.append(shot.get("id") or f"{job['id']}-shot{pos:02d}")
            continue
        for item in items:
            image = item.get("image")
            image_path = Path(root) / image if isinstance(image, str) else None
            file_ok = bool(image_path and image_path.is_file()
                           and _sha_file(image_path) == item.get("sha256"))
            moment = item.get("moment") or "entry"
            current_fp = None
            if scene is not None:
                try:
                    current_fp = sp.content_fingerprint(Path(root), project, scene, pos, moment)
                except (ValueError, KeyError, TypeError, AttributeError, OSError):
                    current_fp = None
            recorded_fp = item.get("content_fingerprint")
            fingerprint_ok = bool(current_fp and recorded_fp and current_fp == recorded_fp) \
                if recorded_fp is not None else None
            good = file_ok and fingerprint_ok is not False
            if not good:
                stale.append({"shot_id": shot.get("id"), "local_shot": pos,
                              "file": image, "reason": "image missing/hash mismatch"
                              if not file_ok else "content fingerprint changed"})
            still_rows.append({
                "shot_id": shot.get("id"),
                "local_shot": pos,
                "moment": moment,
                "file": image,
                "sha256": item.get("sha256"),
                "file_ok": file_ok,
                "fingerprint_ok": fingerprint_ok,
                "current": good,
            })
    if not job_issues:
        if missing:
            job_issues.append({"code": "E_MAP_VISUAL_MISSING",
                               "reason": f"{job['id']}: 视觉分镜缺少镜头静帧：{missing}"})
        for row in stale:
            job_issues.append({"code": "E_MAP_VISUAL_STALE",
                               "reason": f"{job['id']}: {row['shot_id']} 视觉静帧失效：{row['reason']}"})
    return {
        "present": True,
        "approved": approved,
        "still_rows": still_rows,
        "missing_still_shots": missing,
        "stale_shots": stale,
        "issues": job_issues,
    }


def _reuse_scope(root):
    path = Path(root) / REUSE_PATH
    if not path.is_file():
        return {"declared": [], "issues": [], "file": REUSE_PATH, "present": False}
    doc = _read_json(path)
    if not isinstance(doc, dict) or not isinstance(doc.get("reused"), list):
        return {"declared": [], "issues": [{
            "code": "E_REUSE_INVALID",
            "reason": f"{REUSE_PATH} 必须为对象且包含 reused 数组"}],
            "file": REUSE_PATH, "present": True}
    issues, rows = [], []
    for idx, raw in enumerate(doc["reused"], 1):
        if not isinstance(raw, dict):
            issues.append({"code": "E_REUSE_INVALID", "reason": f"reused[{idx}] 不是对象"})
            continue
        row = {"job_id": raw.get("job_id"), "source_project": raw.get("source_project"),
               "source_job": raw.get("source_job"), "status": "NOT_RUN", "issues": []}
        rows.append(row)
    return {"declared": rows, "issues": issues, "file": REUSE_PATH, "present": True}


def _check_reuse(root, project, jobs):
    doc = _reuse_scope(root)
    issues = list(doc["issues"])
    by_id = {str(j["id"]): j for j in jobs}
    for row in doc["declared"]:
        local_issues = []
        target_id = str(row.get("job_id") or "")
        source_id = str(row.get("source_job") or "")
        if target_id not in by_id:
            local_issues.append({"code": "E_REUSE_UNKNOWN_JOB",
                                 "reason": f"reused job_id={target_id!r} 不在当前 Job 列表中"})
        src_root = _resolve_project_arg(root, row.get("source_project"))
        src_project = _read_json(src_root / "project.json") if src_root else None
        if not isinstance(src_project, dict):
            local_issues.append({"code": "E_REUSE_SOURCE_MISSING",
                                 "reason": f"{target_id}: 旧工程不可读：{row.get('source_project')!r}"})
        if not source_id:
            local_issues.append({"code": "E_REUSE_INVALID", "reason": f"{target_id}: 缺少 source_job"})
        row["status"] = "INVALID" if local_issues else "CHECKING"
        if local_issues:
            row["issues"] = local_issues
            issues.extend(local_issues)
            continue
        current_digest, _ = job_design_digest(root, project, target_id)
        source_digest, _ = job_design_digest(src_root, src_project, source_id)
        row["design_digest_current"] = current_digest
        row["design_digest_source"] = source_digest
        if not current_digest:
            local_issues.append({"code": "E_REUSE_CURRENT_UNAVAILABLE",
                                 "reason": f"{target_id}: 当前工程不可解析该 Job 的设计"})
        if not source_digest:
            local_issues.append({"code": "E_REUSE_SOURCE_UNAVAILABLE",
                                 "reason": f"{target_id}: 旧工程没有 Job {source_id!r} 的可解析设计"})
        if not local_issues and current_digest != source_digest:
            local_issues.append({
                "code": "E_REUSE_DESIGN_CHANGED",
                "reason": f"{target_id}: 当前设计指纹与旧段 {source_id} 不一致，旧视频不能作为当前设计产物复用"})
        src_state = _read_json(src_root / STATE_FILE) if src_root else {}
        src_entry = _state_entry(src_state, source_id)
        src_scene = _scene_by_id(src_project).get(source_id) or {}
        src_file = src_entry.get("file") or src_scene.get("file") or f"segments/{source_id}.mp4"
        src_path = Path(str(src_file))
        src_path = src_path if src_path.is_absolute() else src_root / src_path
        src_actual = _sha_file(src_path)
        src_recorded = src_entry.get("output_sha256")
        row["source_output"] = str(src_path)
        row["source_output_sha256"] = src_actual
        if src_entry.get("status") != "completed" or src_actual is None:
            local_issues.append({"code": "E_REUSE_SOURCE_MISSING",
                                 "reason": f"{target_id}: 旧段 {source_id} 没有完成记录或其产物文件缺失"})
        elif not src_recorded or src_recorded != src_actual:
            local_issues.append({"code": "E_REUSE_SOURCE_CORRUPT",
                                 "reason": f"{target_id}: 旧段 {source_id} 产物字节与完成记录不符"})
        current_scene = _scene_by_id(project).get(target_id) or {}
        cur_file = current_scene.get("file") or f"segments/{target_id}.mp4"
        cur_path = Path(str(cur_file))
        cur_path = cur_path if cur_path.is_absolute() else Path(root) / cur_path
        cur_actual = _sha_file(cur_path)
        row["current_output"] = str(cur_path)
        row["current_output_sha256"] = cur_actual
        if local_issues:
            row["status"] = "INVALID"
        elif cur_actual is None:
            row["status"] = "VALID_NOT_MATERIALIZED"
        elif src_actual and cur_actual == src_actual:
            cur_entry = _state_entry(_read_json(Path(root) / STATE_FILE), target_id)
            if cur_entry.get("status") == "completed" and cur_entry.get("output_sha256") \
                    and cur_entry.get("output_sha256") != src_actual:
                local_issues.append({"code": "E_REUSE_OUTPUT_MISMATCH",
                                     "reason": f"{target_id}: 当前完成记录哈希不是该旧段产物"})
                row["status"] = "INVALID"
            else:
                row["status"] = "VALID_MATERIALIZED"
        else:
            local_issues.append({"code": "E_REUSE_OUTPUT_MISMATCH",
                                 "reason": f"{target_id}: 当前段文件与旧段产物字节不同，不能声称复用该旧段"})
            row["status"] = "INVALID"
        row["issues"] = local_issues
        issues.extend(local_issues)
    doc["issues"] = issues
    return doc


def _visual_dependency_report(root, project):
    try:
        import storyboard_continuity as sc
        scenes = project.get("scenes") or []
        edges, errors = sc.resolve_edges(scenes, strict=False)
        graph_issues = sc.validate_graph(sc.collect_nodes(scenes), edges)
        errors = list(errors or []) + [f"{i.get('code')}: {i.get('reason')}" for i in graph_issues]
        return {
            "node_count": len(sc.collect_nodes(scenes)),
            "edge_count": len(edges),
            "edges": [{"source": e["source_key"], "target": e["target_key"],
                       "inherit": e["inherit"], "kind": e["kind"]} for e in edges],
            "issues": [{"code": "E_CONTINUITY_VISUAL_DEPENDENCY", "reason": str(err)}
                       for err in errors],
        }
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        return {"node_count": 0, "edge_count": 0, "edges": [],
                "issues": [{"code": "E_CONTINUITY_VISUAL_DEPENDENCY", "reason": str(exc)}]}


def _continuity(root, project, jobs, shot_rows):
    issues = []
    ordered = [row for row in shot_rows if row.get("shot_order") is not None]
    ordered.sort(key=lambda r: r["shot_order"])
    by_shot_id = {row["shot_id"]: row for row in ordered}
    boundaries = []
    for idx, (prev, cur) in enumerate(zip(ordered, ordered[1:]), 1):
        continued = bool(cur.get("continued_from"))
        boundary = {
            "index": idx,
            "from": prev["shot_id"],
            "to": cur["shot_id"],
            "same_job": prev["job_id"] == cur["job_id"],
            "continued": continued,
            "from_end_state": prev.get("state", {}).get("end_state"),
            "from_handoff_point": prev.get("state", {}).get("handoff_point"),
            "to_start_state": cur.get("state", {}).get("start_state"),
            "to_transition_in": cur.get("transition_in"),
            "to_transition_note": cur.get("transition_note"),
            "to_cut_reason_in": cur.get("cut_reason_in"),
        }
        boundaries.append(boundary)
        if not continued and cur.get("transition_in") is None and not cur.get("cut_reason_in"):
            issues.append({"code": "E_CONTINUITY_TRANSITION",
                           "reason": f"{cur['shot_id']}: 非首镜既非跨段延续，也没有声明入点转场或切镜理由"})
    for idx, row in enumerate(ordered):
        prev = ordered[idx - 1] if idx > 0 else None
        nxt = ordered[idx + 1] if idx + 1 < len(ordered) else None
        cfrom = row.get("continued_from")
        cas = row.get("continues_as")
        if cfrom:
            target = by_shot_id.get(cfrom)
            if not target or not prev or target["shot_id"] != prev["shot_id"]:
                issues.append({"code": "E_CONTINUITY_LINK",
                               "reason": f"{row['shot_id']}: continued_from={cfrom} 不是紧邻上一镜"})
            else:
                if target["job_id"] == row["job_id"]:
                    issues.append({"code": "E_CONTINUITY_LINK",
                                   "reason": f"{row['shot_id']}: continued_from 应跨生成 Job，而不是同一 Job 内部"})
                if row.get("local_shot") != 1:
                    issues.append({"code": "E_CONTINUITY_LINK",
                                   "reason": f"{row['shot_id']}: continued_from 必须落在 Job 的首镜"})
                if target.get("continues_as") != row["shot_id"]:
                    issues.append({"code": "E_CONTINUITY_LINK",
                                   "reason": f"{row['shot_id']}: {cfrom} 的 continues_as 未互指本镜"})
        if cas:
            target = by_shot_id.get(cas)
            if not target or not nxt or target["shot_id"] != nxt["shot_id"]:
                issues.append({"code": "E_CONTINUITY_LINK",
                               "reason": f"{row['shot_id']}: continues_as={cas} 不是紧邻下一镜"})
            else:
                if target["job_id"] == row["job_id"]:
                    issues.append({"code": "E_CONTINUITY_LINK",
                                   "reason": f"{row['shot_id']}: continues_as 应跨生成 Job，而不是同一 Job 内部"})
                if row.get("local_shot") != row.get("job_last_shot"):
                    issues.append({"code": "E_CONTINUITY_LINK",
                                   "reason": f"{row['shot_id']}: continues_as 必须从 Job 的末镜出发"})
                if target.get("continued_from") != row["shot_id"]:
                    issues.append({"code": "E_CONTINUITY_LINK",
                                   "reason": f"{row['shot_id']}: {cas} 的 continued_from 未互指本镜"})
    visual = _visual_dependency_report(root, project) if project else {
        "node_count": 0, "edge_count": 0, "edges": [], "issues": []}
    issues.extend(visual.pop("issues", []))
    return {"boundaries": boundaries, "visual_dependencies": visual, "issues": issues}


def build_director_map(root, project=None):
    root = Path(root).resolve()
    issues = []
    project = project if isinstance(project, dict) else _read_json(root / "project.json")
    if not isinstance(project, dict):
        return {"schema": SCHEMA, "status": "NOT_RUN",
                "issues": [{"code": "E_MAP_PROJECT", "reason": "project.json 不可读"}],
                "shots": [], "jobs": [], "summary": {"shots": 0, "jobs": 0}}
    board = dance_jobs.read_storyboard(root)
    if not isinstance(board, dict):
        return {"schema": SCHEMA, "status": "NOT_RUN",
                "issues": [{"code": "E_MAP_STORYBOARD", "reason": "task/storyboard.json 不可读"}],
                "shots": [], "jobs": [], "summary": {"shots": 0, "jobs": 0}}
    try:
        jobs = dance_jobs.jobs_for_storyboard(board)
    except dance_jobs.DanceJobsError as exc:
        return {"schema": SCHEMA, "status": "BLOCKED",
                "issues": [{"code": "E_MAP_STORYBOARD", "reason": str(exc)}],
                "shots": [], "jobs": [], "summary": {"shots": 0, "jobs": 0}}
    scenes = _scene_by_id(project)
    state = _read_json(root / STATE_FILE) or {}
    try:
        keyframe_shots = set(sp.dance_keyframe_shots(root))
    except (OSError, ValueError, TypeError):
        keyframe_shots = set()
        issues.append({"code": "E_MAP_ART_DIRECTION",
                       "reason": "task/art-direction.json 的 previsualization 声明无效"})
    segment_offsets = {}
    cursor = 0.0
    for seg in board.get("segments") or []:
        if not isinstance(seg, dict) or not seg.get("id"):
            continue
        segment_offsets[str(seg["id"])] = cursor
        if _num(seg.get("seconds")):
            cursor += float(seg["seconds"])
    shot_rows = []
    job_rows = []
    order = 0
    for job in jobs:
        jid = str(job["id"])
        scene = scenes.get(jid)
        job_issues = []
        if scene is None:
            job_issues.append({"code": "E_MAP_SCENE_MISSING",
                               "reason": f"{jid}: project.json 中没有对应生成 Scene"})
        prompt_report, prompt_issues = _prompt_report(root, job)
        preview = _preview_report(root, project, job, scene)
        job_issues.extend(prompt_issues + preview["issues"])
        output = _output_status(root, project, state, jid)
        if output.get("status") == "completed" and not output.get("output_ok"):
            job_issues.append({"code": "E_MAP_OUTPUT_CORRUPT",
                               "reason": f"{jid}: 完成记录存在但产物缺失或哈希不符"})
        digest, _ = _job_design_digest_safe(root, project, jid)
        job_start = float(job["start"])
        segment_id = job["segment_id"]
        segment_start = segment_offsets.get(str(segment_id), 0.0)
        job_row = {
            "job_id": jid,
            "segment_id": segment_id,
            "legacy_single_job": bool(job.get("legacy_single_job")),
            "prompt_file": job["prompt_file"],
            "prompt": prompt_report,
            "visual_storyboard": {k: v for k, v in preview.items() if k != "issues"},
            "planned_start": _round(segment_start + job_start),
            "planned_end": _round(segment_start + float(job["end"])),
            "planned_seconds": _round(job["seconds"]),
            "scene_present": scene is not None,
            "authorities": {
                "ref_files": list(scene.get("ref_files") or []) if scene else [],
                "ref_assets": list(scene.get("ref_assets") or []) if scene else [],
                "first_frame": scene.get("first_frame") if scene else None,
                "last_frame": scene.get("last_frame") if scene else None,
                "audio_file": scene.get("audio_file") if scene else None,
            },
            "output": output,
            "design_digest": digest,
            "issues": job_issues,
        }
        job_rows.append(job_row)
        issues.extend(job_issues)
        local_count = len(job["shots"])
        for local, shot in enumerate(job["shots"], 1):
            order += 1
            shot_id = str(shot.get("id") or f"{jid}-SH{local:02d}")
            start, end = shot.get("start"), shot.get("end")
            local_start = (float(start) - job_start) if _num(start) else None
            local_end = (float(end) - job_start) if _num(end) else None
            gstart = segment_start + float(start) if _num(start) else None
            gend = segment_start + float(end) if _num(end) else None
            stills = [r for r in preview.get("still_rows", []) if r.get("local_shot") == local]
            shot_rows.append({
                "shot_order": order,
                "shot_id": shot_id,
                "segment_id": segment_id,
                "job_id": jid,
                "local_shot": local,
                "job_last_shot": local_count,
                "shot_start": _round(local_start),
                "shot_end": _round(local_end),
                "job_start": _round(job_start),
                "global_start": _round(gstart),
                "global_end": _round(gend),
                "prompt_file": job["prompt_file"],
                "prompt_anchor": next((a for a in prompt_report.get("anchors", [])
                                       if a.get("local_shot") == local), None),
                "visual": {
                    "required": True,
                    "approved": bool(preview.get("approved")),
                    "stills": stills,
                    "complete": bool(stills) and all(s.get("current") for s in stills)
                                and bool(preview.get("approved")),
                },
                "keyframe_selected": shot_id in keyframe_shots,
                "generation_job": jid,
                "generation_output": output,
                "state": {
                    "start_state": shot.get("start_state"),
                    "end_state": shot.get("end_state"),
                    "handoff_point": shot.get("handoff_point"),
                    "subject": shot.get("subject"),
                    "dancer_space": shot.get("dancer_space"),
                },
                "generation_strategy": shot.get("generation_strategy"),
                "transition_in": shot.get("transition_in"),
                "transition_note": shot.get("transition_note"),
                "cut_reason_in": shot.get("cut_reason_in"),
                "continued_from": shot.get("continued_from"),
                "continues_as": shot.get("continues_as"),
            })
    manifest_file = root / "task/storyboard-preview.json"
    if manifest_file.is_file():
        preview_blockers = sp.approved_errors(root)
        if preview_blockers:
            issues.append({"code": "E_MAP_PREVIEW_NOT_APPROVED",
                           "reason": "; ".join(f"{i.get('code')}: {i.get('reason')}"
                                               for i in preview_blockers[:6])})
    continuity = _continuity(root, project, jobs, shot_rows)
    issues.extend(continuity.get("issues") or [])
    reuse = _check_reuse(root, project, jobs)
    issues.extend(reuse.get("issues") or [])
    summary = {
        "jobs": len(job_rows),
        "shots": len(shot_rows),
        "shots_with_prompt_anchor": sum(1 for r in shot_rows if r.get("prompt_anchor")),
        "shots_with_current_visual": sum(
            1 for r in shot_rows if r["visual"]["stills"] and all(s.get("current") for s in r["visual"]["stills"])),
        "shots_with_output": sum(1 for r in shot_rows if r["generation_output"].get("output_ok")),
        "continuity_boundaries": len(continuity.get("boundaries") or []),
        "reused_jobs": len(reuse.get("declared") or []),
        "issues": len(issues),
    }
    status = "BLOCKED" if issues else "MAPPED"
    return {
        "schema": SCHEMA,
        "status": status,
        "project_sha256": _sha_file(root / "project.json"),
        "storyboard_sha256": _sha_file(root / "task/storyboard.json"),
        "jobs": job_rows,
        "shots": shot_rows,
        "continuity": continuity,
        "reuse": reuse,
        "issues": issues,
        "summary": summary,
    }


def _job_design_digest_safe(root, project, job_id):
    try:
        return job_design_digest(root, project, job_id)
    except (OSError, ValueError, TypeError, KeyError):
        return None, None


def write_map(root, doc):
    path = Path(root) / MAP_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    return path


def reconcile_film(root, facts, cuts, *, project=None, tolerance=CUT_TOLERANCE_S):
    """Compare planned director cut anchors with detector candidates (evidence only)."""
    doc = build_director_map(root, project=project)
    if doc.get("status") == "NOT_RUN" or not doc.get("shots"):
        return {"schema": "dance-film-reconciliation/v1", "status": "NOT_RUN",
                "reason": "; ".join(i.get("reason") for i in doc.get("issues") or []),
                "note": "没有可对账的舞蹈分镜或工程；不签发任何结论"}
    shots = sorted(doc["shots"], key=lambda r: r["shot_order"])
    planned_cuts = []
    for prev, cur in zip(shots, shots[1:]):
        if cur.get("continued_from"):
            continue
        if cur.get("global_start") is None:
            continue
        planned_cuts.append({
            "t": cur["global_start"],
            "before": prev["shot_id"],
            "after": cur["shot_id"],
            "same_job": prev["job_id"] == cur["job_id"],
        })
    detected = []
    for cut in cuts or []:
        if isinstance(cut, dict) and _num(cut.get("t")):
            detected.append(float(cut["t"]))
        elif _num(cut):
            detected.append(float(cut))
    detected = sorted(detected)
    used = set()
    comparisons = []
    for planned in planned_cuts:
        candidates = [(abs(t - planned["t"]), idx, t) for idx, t in enumerate(detected)
                      if idx not in used and abs(t - planned["t"]) <= tolerance]
        if candidates:
            delta, idx, match_t = min(candidates)
            used.add(idx)
            comparisons.append({**planned, "matched": True, "detected_t": match_t,
                                "delta_s": round(match_t - planned["t"], 3)})
        else:
            nearest = min(((abs(t - planned["t"]), t) for t in detected), default=None)
            comparisons.append({**planned, "matched": False, "detected_t": None,
                                "delta_s": None,
                                "nearest_detected_t": nearest[1] if nearest else None,
                                "nearest_delta_s": round(nearest[0], 3) if nearest else None})
    unmatched = [{"t": t, "reason": "no planned cut within tolerance"}
                 for idx, t in enumerate(detected) if idx not in used]
    duration_s = (facts or {}).get("duration_s")
    planned_duration = shots[-1].get("global_end")
    duration_delta = (round(float(duration_s) - float(planned_duration), 3)
                      if _num(duration_s) and _num(planned_duration) else None)
    return {
        "schema": "dance-film-reconciliation/v1",
        "status": "EVIDENCE_ONLY",
        "note": ("计划切点与自动切点候选按时间容差匹配；闪白、快速运镜、遮挡和同机位切换可能造成"
                 "误检或漏检，本结果只作结构对账证据，不判断作品通过或失败，也不替代人工看片。"),
        "tolerance_s": float(tolerance),
        "planned_duration_s": planned_duration,
        "actual_duration_s": duration_s,
        "duration_delta_s": duration_delta,
        "duration_within_tolerance": (abs(duration_delta) <= DURATION_TOLERANCE_S
                                      if duration_delta is not None else None),
        "planned_cut_count": len(planned_cuts),
        "detected_cut_count": len(detected),
        "matched_count": sum(1 for c in comparisons if c["matched"]),
        "missing_candidates": [c for c in comparisons if not c["matched"]],
        "unplanned_candidates": unmatched,
        "cuts": comparisons,
        "jobs": [{"job_id": j["job_id"], "planned_seconds": j.get("planned_seconds"),
                  "output_ok": bool((j.get("output") or {}).get("output_ok")),
                  "output_status": (j.get("output") or {}).get("status")}
                 for j in doc.get("jobs") or []],
        "map_issues": doc.get("issues") or [],
    }