# -*- coding: utf-8 -*-
"""Resolve storyboard Segments into engine Jobs without conflating the two.

A musical Segment keeps one authoritative Shot Timeline and one audio cut.
Most segments compile to one engine Job (legacy, id = SEGnn). When a director
needs finer generation windows, the segment may declare ``jobs[]``: an ordered,
contiguous partition of its shots. Each Job becomes one generated Scene with
its own local ``[Shot 1..N]`` prompt and an audio slice of the segment cut.

Legacy storyboards without ``jobs[]`` return one Job whose id is the segment id,
so existing projects and prompt files stay unchanged.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

JOB_ID_RE = re.compile(r"^SEG\d{2,}-J\d{2,}$")
TOL = 0.011


class DanceJobsError(ValueError):
    """Structural Job partition error; surfaced as a build/config error."""


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _shot_ids(shots, *, strict=True):
    out = []
    for shot in shots:
        sid = shot.get("id") if isinstance(shot, dict) else None
        if not isinstance(sid, str) or not sid.strip():
            if strict:
                raise DanceJobsError("storyboard shot 缺少 id")
            out.append(str(sid or ""))
            continue
        out.append(sid.strip())
    return out


def _check_timeline(shots, seg_id, seconds):
    if not shots:
        raise DanceJobsError(f"{seg_id}: shots 不能为空")
    prev_end = 0.0
    for shot in shots:
        sid = str(shot.get("id") or "?")
        start, end = shot.get("start"), shot.get("end")
        if not _num(start) or not _num(end) or end <= start:
            raise DanceJobsError(f"{sid}: start/end 必须为有限正时长")
        if abs(float(start) - prev_end) > TOL:
            raise DanceJobsError(
                f"{sid}: 多 Job 段落要求 shots 从 0 起连续覆盖到段尾，"
                f"当前 start={start} 与上一镜 end={prev_end} 不衔接")
        prev_end = float(end)
    if not _num(seconds) or abs(prev_end - float(seconds)) > TOL:
        raise DanceJobsError(
            f"{seg_id}: 多 Job 段落要求 shots 连续覆盖全段 {seconds}s，实际结束于 {prev_end}s")


def _legacy_job(seg, seg_index, shots, seconds):
    seg_id = str(seg.get("id") or f"SEG{seg_index:02d}")
    return {
        "id": seg_id,
        "segment_id": seg_id,
        "segment_index": seg_index,
        "job_index": 1,
        "legacy_single_job": True,
        "prompt_file": f"prompts/seg{seg_index:02d}.md",
        "shots": shots,
        "shot_ids": _shot_ids(shots, strict=False),
        "start": 0.0,
        "end": float(seconds),
        "seconds": float(seconds),
        "raw": None,
        "continuity_mode": str(seg.get("continuity_mode") or "") or None,
        "entry_preparation": seg.get("entry_preparation"),
        "action_previsualization": seg.get("action_previsualization"),
        "visual_dependencies": seg.get("visual_dependencies"),
        "generation_strategy": None,
        "segment": seg,
    }


def _phrase_continuity_declared(job, first_shot):
    """Whether the next Job declares a continuity mechanism for a split phrase.

    This only checks the declaration; real state inputs are verified by
    entry_preparation.seam_errors at build/run time. A hard cut alone does not
    carry phrase motion across a generation boundary.
    """
    if str(first_shot.get("continued_from") or "").strip():
        return True
    mode = str(job.get("continuity_mode") or "").strip()
    if mode in ("same_shot_continuation", "same_scene_new_angle", "reaction_shot"):
        return True
    entry = job.get("entry_preparation")
    method = entry.get("method") if isinstance(entry, dict) else None
    return isinstance(method, str) and bool(method.strip())


def _phrase_seam(prev_job, next_job, *, scope):
    """Detect a dance phrase split by a Job boundary; return a note when declared.

    Raising is reserved for the necessary execution condition being absent: the
    next Job declares no continuity mechanism at all. Once declared, the seam is
    left to entry_preparation's real-input checks rather than blocked here.
    """
    prev_last = prev_job["shots"][-1]
    next_first = next_job["shots"][0]
    phrase_a = str(prev_last.get("dance_phrase_id") or "").strip()
    phrase_b = str(next_first.get("dance_phrase_id") or "").strip()
    if not (phrase_a and phrase_b and phrase_a == phrase_b):
        return None
    if _phrase_continuity_declared(next_job, next_first):
        return {
            "phrase_id": phrase_a,
            "from_job": prev_job["id"],
            "to_job": next_job["id"],
            "scope": scope,
            "advisory": ("prefer one continuous Job for the full phrase; split kept because the next Job "
                         "declares a continuity mechanism; real state input is validated by entry_preparation"),
        }
    raise DanceJobsError(
        f"{scope}: Job 边界 {prev_job['id']}→{next_job['id']} 切断了同一舞句 "
        f"dance_phrase_id={phrase_a!r}。先考虑用一个连续 Job 承载完整舞句；"
        f"确需拆分时，在 {next_job['id']} 声明真实连续性承接（continuity_mode / "
        "entry_preparation / continued_from），由 entry_preparation 校验实际状态输入，"
        "只有无法提供必要执行条件时才阻断")


def jobs_for_segment(seg, seg_index):
    """Return the ordered Job descriptors for one dance storyboard segment."""
    if not isinstance(seg, dict):
        raise DanceJobsError(f"storyboard 第 {seg_index} 段不是对象")
    seg_id = str(seg.get("id") or "").strip()
    if not seg_id:
        raise DanceJobsError(f"storyboard 第 {seg_index} 段缺少 id")
    shots = [s for s in (seg.get("shots") or []) if isinstance(s, dict)]
    secs = seg.get("seconds")
    if not _num(secs) or secs <= 0:
        seconds = sum(float(s.get("end") or 0) - float(s.get("start") or 0) for s in shots)
    else:
        seconds = float(secs)
    raw_jobs = seg.get("jobs")
    if raw_jobs in (None, []):
        # Legacy projects may omit seconds or use incomplete fixture timelines; keep old tolerance.
        return [_legacy_job(seg, seg_index, copy.deepcopy(shots), seconds)]
    if not isinstance(raw_jobs, list) or not raw_jobs:
        raise DanceJobsError(f"{seg_id}: jobs 必须是非空数组")
    if not shots:
        raise DanceJobsError(f"{seg_id}: shots 不能为空")
    if seconds <= 0:
        raise DanceJobsError(f"{seg_id}: seconds 必须为正")
    if seg.get("action_previsualization") is not None:
        raise DanceJobsError(f"{seg_id}: 多 Job 段落的 action_previsualization 必须下沉到具体 jobs[] 条目，使用 Job 内镜号")
    if seg.get("visual_dependencies"):
        raise DanceJobsError(f"{seg_id}: 多 Job 段落的 visual_dependencies 必须下沉到具体 jobs[] 条目，使用 Job 内镜号")
    _check_timeline(shots, seg_id, seconds)
    order = _shot_ids(shots)
    by_id = {str(s.get("id")).strip(): s for s in shots}
    seen = []
    out = []
    for jidx, raw in enumerate(raw_jobs, 1):
        if not isinstance(raw, dict):
            raise DanceJobsError(f"{seg_id}: jobs[{jidx}] 不是对象")
        jid = str(raw.get("id") or "").strip()
        want_id = f"{seg_id}-J{jidx:02d}"
        if not jid:
            raise DanceJobsError(f"{seg_id}: jobs[{jidx}] 缺少 id（应为 {want_id}）")
        if jid != want_id:
            raise DanceJobsError(f"{seg_id}: jobs[{jidx}].id={jid!r} 必须为 {want_id!r}")
        if not JOB_ID_RE.fullmatch(jid):
            raise DanceJobsError(f"{jid}: Job id 不合规")
        raw_shots = raw.get("shots")
        if not isinstance(raw_shots, list) or not raw_shots:
            raise DanceJobsError(f"{jid}: job.shots 必须是非空 shot id 数组")
        if not all(isinstance(x, str) and x.strip() for x in raw_shots):
            raise DanceJobsError(f"{jid}: job.shots 只能填写 storyboard shot id")
        local = []
        for sid in (x.strip() for x in raw_shots):
            if sid not in by_id:
                raise DanceJobsError(f"{jid}: job.shots 引用了不存在的镜头 {sid}")
            local.append(sid)
        seen.extend(local)
        prompt_file = str(raw.get("prompt_file") or f"prompts/seg{seg_index:02d}-j{jidx:02d}.md")
        want_prompt = f"prompts/seg{seg_index:02d}-j{jidx:02d}.md"
        if prompt_file != want_prompt:
            raise DanceJobsError(f"{jid}: prompt_file 由段号与 Job 序号决定，应为 {want_prompt}")
        first, last = by_id[local[0]], by_id[local[-1]]
        start, end = float(first.get("start")), float(last.get("end"))
        seconds_job = end - start
        if "seconds" in raw and (not _num(raw["seconds"])
                                 or abs(float(raw["seconds"]) - seconds_job) > TOL):
            raise DanceJobsError(f"{jid}: seconds={raw.get('seconds')} 与镜头时间轴 {seconds_job:.3f}s 不符")
        if "continuity_mode" in raw and raw["continuity_mode"] is not None \
                and not isinstance(raw["continuity_mode"], str):
            raise DanceJobsError(f"{jid}: continuity_mode 必须是字符串")
        job_shots = [copy.deepcopy(by_id[x]) for x in local]
        out.append({
            "id": jid,
            "segment_id": seg_id,
            "segment_index": seg_index,
            "job_index": jidx,
            "legacy_single_job": False,
            "prompt_file": prompt_file,
            "shots": job_shots,
            "shot_ids": local,
            "start": start,
            "end": end,
            "seconds": seconds_job,
            "raw": raw,
            "continuity_mode": raw.get("continuity_mode"),
            "entry_preparation": raw.get("entry_preparation"),
            "action_previsualization": raw.get("action_previsualization"),
            "visual_dependencies": raw.get("visual_dependencies"),
            "generation_strategy": raw.get("generation_strategy"),
            "segment": seg,
        })
    if seen != order:
        missing = [x for x in order if x not in seen]
        dup = sorted({x for x in seen if seen.count(x) > 1})
        raise DanceJobsError(
            f"{seg_id}: jobs[].shots 必须按时间轴顺序恰好分区覆盖全部镜头；"
            f"缺失={missing}，重复={dup}")
    # A phrase crossing a Job boundary is a directing decision, not a structural
    # syntax error. Prefer one continuous Job; when the director keeps the split,
    # require a declared continuity mechanism so the existing entry_preparation
    # checks can verify a real state input at build/run time. Never invent state
    # from the phrase id itself, and never rely on Job ids to detect the seam.
    for prev_job, next_job in zip(out, out[1:]):
        note = _phrase_seam(prev_job, next_job, scope=seg_id)
        if note:
            next_job.setdefault("phrase_split_boundaries", []).append(note)
    return out


def jobs_for_storyboard(board):
    """Flatten all segment jobs in editorial order, validating unique job ids."""
    if not isinstance(board, dict) or not isinstance(board.get("segments"), list):
        raise DanceJobsError("storyboard 缺少 segments")
    flat = []
    seen = set()
    for idx, seg in enumerate(board["segments"], 1):
        for job in jobs_for_segment(seg, idx):
            if job["id"] in seen:
                raise DanceJobsError(f"重复的 Job id: {job['id']}")
            seen.add(job["id"])
            if flat and flat[-1].get("segment_index") != job.get("segment_index"):
                note = _phrase_seam(flat[-1], job, scope=f"{flat[-1]['segment_id']}→{job['segment_id']}")
                if note:
                    job.setdefault("phrase_split_boundaries", []).append(note)
            flat.append(job)
    return flat


def has_explicit_jobs(board):
    return isinstance(board, dict) and any(
        isinstance(seg, dict) and bool(seg.get("jobs"))
        for seg in (board.get("segments") or []))


def read_storyboard(root):
    path = Path(root) / "task" / "storyboard.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def jobs_for_root(root):
    board = read_storyboard(root)
    if not board:
        return []
    return jobs_for_storyboard(board)


def job_for_prompt(root, path):
    """Resolve a prompt file path to its Job descriptor (or None)."""
    root = Path(root).resolve()
    try:
        rel = Path(path).resolve().relative_to(root).as_posix()
    except (OSError, ValueError):
        return None
    try:
        jobs = jobs_for_root(root)
    except DanceJobsError:
        return None
    for job in jobs:
        if job["prompt_file"] == rel:
            return job
    return None


def job_by_id(board, job_id):
    for job in jobs_for_storyboard(board):
        if job["id"] == job_id:
            return job
    return None


def segment_for_scene_id(board, scene_id):
    """Return (segment, job) for a generated scene id in dance projects."""
    sid = str(scene_id or "")
    segments = board.get("segments") or [] if isinstance(board, dict) else []
    explicit = has_explicit_jobs(board)
    for idx, seg in enumerate(segments, 1):
        if not isinstance(seg, dict):
            continue
        if str(seg.get("id")) == sid:
            jobs = jobs_for_segment(seg, idx)
            if len(jobs) == 1 and jobs[0]["legacy_single_job"]:
                return seg, jobs[0]
            # A segment id used as a scene in an explicit-jobs project is stale.
            return seg, None
        if explicit:
            for job in jobs_for_segment(seg, idx):
                if job["id"] == sid:
                    return seg, job
    return None, None
