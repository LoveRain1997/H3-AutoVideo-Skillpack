# -*- coding: utf-8 -*-
"""Generation-unit mapping between director Shot timelines and execution windows.

R1 keeps exactly one Shot timeline (Segment/Scene clock).  A Shot may declare
optional ``generation_units``: ordered, contiguous, shot-local action phases.
Python validates those ranges and computes exact global/job-local intervals; it
never invents artistic phases or turns windows into new Shots.

When a Shot is split into several Jobs and declares no explicit phases, this
module derives execution intervals from the Job windows and records them as
implicit units (``action_phase`` stays ``None``), so the Shot identity and the
global clock remain intact.  Explicit units are authoritative for phase names;
Jobs may still carry one or more units per window.
"""
from __future__ import annotations

import math

SCHEMA_VERSION = "generation-unit-map/v1"
TOL = 0.011


class GenerationUnitError(ValueError):
    """Structural error in a Shot's generation_units declaration."""


def _num(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def shot_unit_errors(shot, shot_id, duration, *, tol=TOL):
    """Return structural errors for one Shot's optional generation_units."""
    errors = []
    raw = shot.get("generation_units") if isinstance(shot, dict) else None
    if raw in (None, []):
        return errors
    if not isinstance(raw, list):
        return [f"{shot_id}: generation_units 必须是非空数组"]
    if not _num(duration) or duration <= 0:
        return [f"{shot_id}: Shot 时长必须为正，才能声明 generation_units"]
    prev = 0.0
    seen = set()
    for index, unit in enumerate(raw, 1):
        where = f"{shot_id}/generation_units[{index}]"
        if not isinstance(unit, dict):
            errors.append(f"{where}: 必须是对象")
            continue
        uid = unit.get("id")
        if not isinstance(uid, str) or not uid.strip():
            errors.append(f"{where}: 缺少非空 unit id")
        elif uid.strip() in seen:
            errors.append(f"{where}: 重复的 unit id {uid.strip()!r}")
        else:
            seen.add(uid.strip())
        start, end = unit.get("start"), unit.get("end")
        if not _num(start) or not _num(end) or float(end) <= float(start) or float(start) < -tol:
            errors.append(f"{where}: start/end 必须为有限正时长且 start >= 0")
            continue
        if float(start) < prev - tol:
            errors.append(f"{where}: 与上一动作阶段重叠或顺序错误")
        elif abs(float(start) - prev) > tol:
            errors.append(
                f"{where}: 未从 0 起连续覆盖 Shot，start={start} 与上一阶段 end={prev} 不衔接")
        if float(end) > float(duration) + tol:
            errors.append(f"{where}: end={end} 超出 Shot 时长 {duration}")
        prev = float(end)
        phase = unit.get("action_phase")
        if phase is not None and (not isinstance(phase, str) or not phase.strip()):
            errors.append(f"{where}: action_phase 必须是非空字符串或省略")
    if not errors and abs(prev - float(duration)) > tol:
        errors.append(
            f"{shot_id}: generation_units 必须连续覆盖整个 Shot {duration}s，实际结束于 {prev}s")
    return errors


def normalized_shot_units(shot, shot_id, duration, *, tol=TOL):
    """Return normalized shot-local units; absent declaration means one unit."""
    errors = shot_unit_errors(shot, shot_id, duration, tol=tol)
    if errors:
        raise GenerationUnitError("；".join(errors))
    raw = shot.get("generation_units") if isinstance(shot, dict) else None
    if raw in (None, []):
        return [{
            "id": f"{shot_id}-U01",
            "unit_id": f"{shot_id}-U01",
            "unit_index": 1,
            "start": 0.0,
            "end": float(duration),
            "duration": float(duration),
            "action_phase": None,
            "implicit": True,
            "derived_from": "shot",
        }]
    out = []
    for index, unit in enumerate(raw, 1):
        start, end = float(unit["start"]), float(unit["end"])
        uid = unit["id"].strip()
        out.append({
            "id": uid,
            "unit_id": uid,
            "unit_index": index,
            "start": start,
            "end": end,
            "duration": round(end - start, 6),
            "action_phase": (unit.get("action_phase").strip()
                             if isinstance(unit.get("action_phase"), str) else None),
            "implicit": False,
            "derived_from": "declared",
        })
    return out


def _job_ranges(jobs, scene_id=None):
    ranges = []
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        if scene_id is not None and str(job.get("scene_id") or "") != str(scene_id):
            continue
        jid = job.get("id") or job.get("job_id")
        if not isinstance(jid, str) or not jid.strip():
            continue
        start = job.get("start")
        end = job.get("end")
        if scene_id is not None and "scene_time_range" in job:
            pair = job.get("scene_time_range")
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                start, end = pair
        if not _num(start) or not _num(end) or float(end) <= float(start):
            continue
        ranges.append((jid.strip(), float(start), float(end)))
    return ranges


def _bind_jobs(unit_start, unit_end, job_ranges, *, offset=0.0, tol=TOL):
    bindings = []
    local_start = unit_start - offset
    local_end = unit_end - offset
    for jid, jstart, jend in job_ranges:
        overlap_start = max(local_start, jstart)
        overlap_end = min(local_end, jend)
        if overlap_end - overlap_start <= tol:
            continue
        bindings.append({
            "job_id": jid,
            "job_local_start": round(overlap_start - jstart, 6),
            "job_local_end": round(overlap_end - jstart, 6),
            "scene_or_segment_start": round(overlap_start, 6),
            "scene_or_segment_end": round(overlap_end, 6),
            "covers_unit": (jstart <= local_start + tol and jend >= local_end - tol),
        })
    return bindings


def compile_dance_board(board, jobs=None):
    """Compile a dance storyboard into a Shot -> Generation Unit map.

    ``jobs`` are optional ``dance_jobs.jobs_for_storyboard`` descriptors; when
    given, each unit carries its Job bindings.  Segment offsets are preserved
    so the map never loses the global timeline.
    """
    if not isinstance(board, dict) or not isinstance(board.get("segments"), list):
        raise GenerationUnitError("storyboard 缺少 segments")
    job_by_segment = {}
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        sid = str(job.get("segment_id") or "")
        if not sid:
            continue
        job_by_segment.setdefault(sid, []).append({
            "id": str(job.get("id")),
            "start": float(job.get("start")),
            "end": float(job.get("end")),
        })
    shots_out = []
    offset = 0.0
    for seg_index, seg in enumerate(board["segments"], 1):
        if not isinstance(seg, dict):
            continue
        seg_id = str(seg.get("id") or f"SEG{seg_index:02d}")
        seg_shots = [s for s in (seg.get("shots") or []) if isinstance(s, dict)]
        seg_seconds = seg.get("seconds")
        if _num(seg_seconds) and float(seg_seconds) > 0:
            seg_len = float(seg_seconds)
        elif seg_shots:
            seg_len = max(float(s.get("end") or 0) for s in seg_shots)
        else:
            seg_len = 0.0
        seg_job_ranges = _job_ranges(job_by_segment.get(seg_id) or [])
        for shot in seg_shots:
            sid = str(shot.get("id") or "").strip()
            start, end = shot.get("start"), shot.get("end")
            if not sid or not _num(start) or not _num(end) or float(end) <= float(start):
                raise GenerationUnitError(f"{seg_id}: Shot 缺少有效 id/start/end")
            duration = float(end) - float(start)
            units = normalized_shot_units(shot, sid, duration)
            shot_start = offset + float(start)
            unit_rows = []
            for unit in units:
                gstart = shot_start + unit["start"]
                gend = shot_start + unit["end"]
                row = dict(unit)
                row.update({
                    "shot_id": sid,
                    "segment_id": seg_id,
                    "shot_local_start": round(unit["start"], 6),
                    "shot_local_end": round(unit["end"], 6),
                    "segment_start": round(offset + float(start) + unit["start"], 6),
                    "segment_end": round(offset + float(start) + unit["end"], 6),
                    "global_start": round(gstart, 6),
                    "global_end": round(gend, 6),
                })
                if jobs is not None:
                    row["jobs"] = _bind_jobs(gstart, gend, seg_job_ranges, offset=offset)
                unit_rows.append(row)
            shots_out.append({
                "shot_id": sid,
                "segment_id": seg_id,
                "global_start": round(shot_start, 6),
                "global_end": round(shot_start + duration, 6),
                "duration": round(duration, 6),
                "generation_units": unit_rows,
            })
        offset += seg_len
    return {
        "schema": SCHEMA_VERSION,
        "route": "dance",
        "timebase": "segment",
        "shots": shots_out,
        "generation_unit_count": sum(len(s["generation_units"]) for s in shots_out),
    }


def _scene_jobs(scene):
    out = []
    for job in scene.get("jobs") or []:
        if not isinstance(job, dict):
            continue
        jid = job.get("job_id")
        pair = job.get("scene_time_range")
        if not isinstance(jid, str) or not jid.strip():
            continue
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            continue
        if not _num(pair[0]) or not _num(pair[1]) or float(pair[1]) <= float(pair[0]):
            continue
        out.append((jid.strip(), float(pair[0]), float(pair[1])))
    return out


def _split_drama_shot_by_jobs(shot_id, shot_start, shot_end, job_ranges, *, tol=TOL):
    """Deterministic execution slices when the director declared no phases."""
    slices = []
    for jid, jstart, jend in sorted(job_ranges, key=lambda row: row[1]):
        overlap_start = max(shot_start, jstart)
        overlap_end = min(shot_end, jend)
        if overlap_end - overlap_start <= tol:
            continue
        uid = f"{shot_id}-U{len(slices) + 1:02d}"
        slices.append({
            "id": uid,
            "unit_id": uid,
            "unit_index": len(slices) + 1,
            "start": round(overlap_start - shot_start, 6),
            "end": round(overlap_end - shot_start, 6),
            "duration": round(overlap_end - overlap_start, 6),
            "action_phase": None,
            "implicit": True,
            "derived_from": "job_window",
        })
    if not slices:
        uid = f"{shot_id}-U01"
        return [{
            "id": uid,
            "unit_id": uid,
            "unit_index": 1,
            "start": 0.0,
            "end": round(shot_end - shot_start, 6),
            "duration": round(shot_end - shot_start, 6),
            "action_phase": None,
            "implicit": True,
            "derived_from": "shot",
        }]
    return slices


def drama_generation_unit_errors(plan):
    """Structural errors for explicit generation_units in a drama plan."""
    errors = []
    for scene in plan.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        scene_id = str(scene.get("scene_id") or "?")
        for shot in scene.get("shots") or []:
            if not isinstance(shot, dict):
                continue
            shot_id = str(shot.get("shot_id") or "?")
            start, end = shot.get("scene_start"), shot.get("scene_end")
            if not _num(start) or not _num(end) or float(end) <= float(start):
                continue
            for message in shot_unit_errors(shot, shot_id, float(end) - float(start)):
                errors.append({"path": f"{scene_id}/{shot_id}/generation_units",
                               "message": message})
    return errors


def compile_drama_plan(plan, jobs=None):
    """Compile a v2 drama plan into a Shot -> Generation Unit map.

    Explicit ``generation_units`` are used when present.  Without them, a Shot
    spanning several Jobs is sliced deterministically at Job boundaries so the
    map reflects real execution windows; shot_id and Scene/Epsiode clocks are
    never rewritten.  Jobs remain execution containers and may cover one or
    more units.
    """
    if not isinstance(plan, dict) or not isinstance(plan.get("scenes"), list):
        raise GenerationUnitError("drama plan 缺少 scenes")
    shots_out = []
    scene_offset = 0.0
    job_index = {}
    for job in jobs or []:
        if isinstance(job, dict) and str(job.get("scene_id") or ""):
            job_index.setdefault(str(job["scene_id"]), []).append(job)
    for scene in plan["scenes"]:
        if not isinstance(scene, dict):
            continue
        scene_id = str(scene.get("scene_id") or "")
        ranges = _scene_jobs(scene)
        scene_jobs = job_index.get(scene_id)
        scene_ranges = _job_ranges(scene_jobs or []) if scene_jobs is not None else ranges
        scene_job_ranges = _job_ranges([{
            "job_id": j.get("job_id"),
            "scene_time_range": j.get("scene_time_range"),
        } for j in (scene_jobs or []) if isinstance(j, dict)]) if scene_jobs is not None else scene_ranges
        scene_shots = [s for s in (scene.get("shots") or []) if isinstance(s, dict)]
        if scene_shots and _num(scene_shots[-1].get("scene_end")):
            scene_len = float(scene_shots[-1]["scene_end"])
        elif ranges:
            scene_len = max(end for _, _, end in ranges)
        else:
            scene_len = 0.0
        for shot in scene_shots:
            shot_id = str(shot.get("shot_id") or "").strip()
            start, end = shot.get("scene_start"), shot.get("scene_end")
            if not shot_id or not _num(start) or not _num(end) or float(end) <= float(start):
                raise GenerationUnitError(f"{scene_id}: Shot 缺少有效 shot_id/scene_start/scene_end")
            duration = float(end) - float(start)
            raw = shot.get("generation_units")
            if raw not in (None, []):
                units = normalized_shot_units(shot, shot_id, duration)
                for unit in units:
                    unit["derived_from"] = "declared"
            else:
                units = _split_drama_shot_by_jobs(shot_id, float(start), float(end), scene_ranges)
            shot_global_start = scene_offset + float(start)
            unit_rows = []
            for unit in units:
                gstart = scene_offset + float(start) + unit["start"]
                gend = scene_offset + float(start) + unit["end"]
                row = dict(unit)
                row.update({
                    "shot_id": shot_id,
                    "scene_id": scene_id,
                    "shot_local_start": round(unit["start"], 6),
                    "shot_local_end": round(unit["end"], 6),
                    "scene_start": round(float(start) + unit["start"], 6),
                    "scene_end": round(float(start) + unit["end"], 6),
                    "global_start": round(gstart, 6),
                    "global_end": round(gend, 6),
                })
                if scene_jobs is not None:
                    row["jobs"] = _bind_jobs(gstart, gend, scene_job_ranges, offset=scene_offset)
                else:
                    row["jobs"] = _bind_jobs(gstart, gend, scene_ranges, offset=scene_offset)
                unit_rows.append(row)
            shots_out.append({
                "shot_id": shot_id,
                "scene_id": scene_id,
                "scene_start": round(float(start), 6),
                "scene_end": round(float(end), 6),
                "global_start": round(shot_global_start, 6),
                "global_end": round(scene_offset + float(end), 6),
                "duration": round(duration, 6),
                "generation_units": unit_rows,
            })
        scene_offset += scene_len
    return {
        "schema": SCHEMA_VERSION,
        "route": "drama",
        "timebase": "scene",
        "shots": shots_out,
        "generation_unit_count": sum(len(s["generation_units"]) for s in shots_out),
    }