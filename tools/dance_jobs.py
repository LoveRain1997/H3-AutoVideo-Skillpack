# -*- coding: utf-8 -*-
"""Resolve storyboard Segments into engine Jobs without conflating the two.

A musical Segment keeps one authoritative Shot Timeline and one audio cut.
Most segments compile to one engine Job (legacy, id = SEGnn). When a director
needs finer generation windows, the segment may declare ``jobs[]``: an ordered,
contiguous coverage of its shots. A Shot may additionally declare
``generation_units`` (shot-local, contiguous action phases); a Job may select a
subset of those units with ``unit_refs`` so one Shot can map to several
execution units while keeping its single Shot id and the Segment clock.
Older ``jobs[].shots`` without ``unit_refs`` keep their whole-shot partition.

Each Job becomes one generated Scene with its own local ``[Shot 1..N]`` prompt
and an audio slice of the segment cut. Legacy storyboards without ``jobs[]``
return one Job whose id is the segment id, so existing projects and prompt
files stay unchanged.
"""
from __future__ import annotations

import copy
import json
import math
import re
from pathlib import Path

import generation_units as gu

JOB_ID_RE = re.compile(r"^SEG\d{2,}-J\d{2,}$")
TOL = 0.011


class DanceJobsError(ValueError):
    """Structural Job partition error; surfaced as a build/config error."""


_TIME_RANGE = re.compile(
    r"(?<![\d.:])(?:(\d{1,2}):)?(\d+(?:\.\d+)?)\s*s?\s*[-–—~～]\s*(?:(\d{1,2}):)?(\d+(?:\.\d+)?)")


def _source_interval(text, *, phase=False):
    matches = [_TIME_RANGE.match(text)] if phase else _TIME_RANGE.finditer(text)
    for match in matches:
        if not match:
            continue
        left, a, right, b = match.groups()
        # Ignore bare number pairs (dates, counts, title numbers).
        suffix = text[match.end():].lstrip()
        if not (left or right or suffix.startswith(("s", "秒")) or (phase and suffix.startswith(("]", "）", ")")))):
            continue
        start = int(left or 0) * 60 + float(a)
        end = int(right or 0) * 60 + float(b)
        if left and right is None and float(b) < 60:
            end += int(left) * 60
        if end > start:
            return start, end
    return None


def search_tempo(project):
    """Use the measured work tempo before choreography exists. No guessed default."""
    if project:
        task = Path(project) / "task"
        for name, fields in (("music-analysis.json", ("full_analysis", "tempo")),
                             ("dance-composition.json", ("work",))):
            path = task / name
            if not path.is_file():
                continue
            obj = json.loads(path.read_text(encoding="utf-8-sig"))
            for field in fields:
                obj = obj.get(field) if isinstance(obj, dict) else None
            value = obj.get("bpm") if isinstance(obj, dict) else None
            if _num(value) and math.isfinite(value) and value > 0:
                return value, name
    return None, None


def chain_timing(title, body):
    """Keep decomposition, source footage and the target musical clock distinct."""
    match = re.search(r"(\d+(?:\.\d+)?)(?:\s*[-–—~～]\s*(\d+(?:\.\d+)?))?\s*拍", title)
    beats = (float(match[1]), float(match[2] or match[1])) if match else None
    source, phases = None, []
    for line in body.splitlines():
        if re.match(r"^\s*[-*]?\s*来源\s*[:：]", line):
            source = _source_interval(line)
        if re.match(r"^\s*[-*]?\s*分解\s*[:：]", line):
            for part in re.finditer(r"(拍[\d.]+(?:[-–—~～][\d.]+)?)\s*(?:技术峰值\s*=\s*)?[\[（(]?\s*", line):
                if interval := _source_interval(line[part.end():], phase=True):
                    phases.append([part[1], round(interval[1] - interval[0], 4)])
    return {"beats": beats, "source_seconds": round(source[1] - source[0], 4) if source else None,
            "loop": "循环" in title or "持续层" in title, "phase_durations_s": phases}


def timing_view(entry, bpm=None):
    """Reference clocks only. No capacity estimate or recommended duration."""
    view = {k: entry[k] for k in ("beats", "source_seconds", "loop", "phase_durations_s")
            if entry.get(k)}
    if _num(bpm) and math.isfinite(bpm) and bpm > 0 and view.get("beats"):
        view["bpm"] = bpm
        view["beat_projection_s"] = [round(n * 60 / bpm, 4) for n in view["beats"]]
    return view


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


def _segment_units(shots, *, tolerate_invalid=False, fallback_seconds=0.0):
    """Build ordered Shot-local generation units in Segment-clock coordinates."""
    ordered, by_shot = [], {}
    for shot in shots:
        sid = str(shot.get("id") or "").strip() or "?"
        start, end = shot.get("start"), shot.get("end")
        if not _num(start) or not _num(end) or float(end) <= float(start):
            if not tolerate_invalid:
                raise DanceJobsError(f"{sid}: start/end 必须为有限正时长")
            start_f, end_f = 0.0, max(float(fallback_seconds), 0.0)
            units = [{
                "id": f"{sid}-U01", "unit_index": 1, "start": 0.0, "end": end_f,
                "duration": round(end_f, 6), "action_phase": None, "implicit": True,
                "derived_from": "legacy_fixture",
            }]
        else:
            start_f, end_f = float(start), float(end)
            try:
                units = gu.normalized_shot_units(shot, sid, end_f - start_f)
            except gu.GenerationUnitError as exc:
                raise DanceJobsError(str(exc)) from exc
        rows = []
        for unit in units:
            row = dict(unit)
            row.update({
                "unit_id": unit["id"],
                "shot_id": sid,
                "segment_start": round(start_f + unit["start"], 6),
                "segment_end": round(start_f + unit["end"], 6),
                "shot_start": round(start_f, 6),
                "shot_end": round(end_f, 6),
            })
            rows.append(row)
            ordered.append(row)
        by_shot[sid] = rows
    return ordered, by_shot


def _job_view(jid, seg_id, seg_index, job_index, prompt_file, raw, unit_list,
              by_id, start, end, seconds_job, *, legacy=False, segment=None):
    """Compile one Job descriptor with unit/shot-window mapping kept explicit."""
    unique_ids = []
    for unit in unit_list:
        if unit["shot_id"] not in unique_ids:
            unique_ids.append(unit["shot_id"])
    job_shots = [copy.deepcopy(by_id[sid]) for sid in unique_ids] if by_id else []
    windows, units_out = [], []
    current_id, current_group = None, []
    for unit in unit_list:
        if unit["shot_id"] != current_id:
            if current_group:
                windows.append(current_group)
            current_id, current_group = unit["shot_id"], []
        current_group.append(unit)
    if current_group:
        windows.append(current_group)
    shot_windows = []
    for local_shot, group in enumerate(windows, 1):
        sid = group[0]["shot_id"]
        wstart = min(u["segment_start"] for u in group)
        wend = max(u["segment_end"] for u in group)
        shot_windows.append({
            "shot_id": sid,
            "local_shot": local_shot,
            "job_start": round(start, 6),
            "job_end": round(end, 6),
            "shot_start": round(group[0]["shot_start"], 6),
            "shot_end": round(group[0]["shot_end"], 6),
            "local_start": round(wstart - start, 6),
            "local_end": round(wend - start, 6),
            "global_start": round(wstart, 6),
            "global_end": round(wend, 6),
            "unit_ids": [u["unit_id"] for u in group],
            "partial_shot": bool(wstart > group[0]["shot_start"] + TOL
                                 or wend < group[0]["shot_end"] - TOL),
        })
    for unit in unit_list:
        row = {k: v for k, v in unit.items() if k not in ("jobs",)}
        row["job_local_start"] = round(unit["segment_start"] - start, 6)
        row["job_local_end"] = round(unit["segment_end"] - start, 6)
        units_out.append(row)
    descriptor = {
        "id": jid,
        "segment_id": seg_id,
        "segment_index": seg_index,
        "job_index": job_index,
        "legacy_single_job": legacy,
        "prompt_file": prompt_file,
        "shots": job_shots,
        "shot_ids": unique_ids,
        "unit_ids": [u["unit_id"] for u in unit_list],
        "generation_units": units_out,
        "shot_windows": shot_windows,
        "start": round(start, 6),
        "end": round(end, 6),
        "seconds": round(seconds_job, 6),
        "raw": raw,
        "continuity_mode": (raw.get("continuity_mode") if isinstance(raw, dict) else None),
        "entry_preparation": (raw.get("entry_preparation") if isinstance(raw, dict) else None),
        "action_previsualization": (raw.get("action_previsualization") if isinstance(raw, dict) else None),
        "visual_dependencies": (raw.get("visual_dependencies") if isinstance(raw, dict) else None),
        "generation_strategy": (raw.get("generation_strategy") if isinstance(raw, dict) else None),
        "segment": segment,
    }
    if legacy:
        descriptor["continuity_mode"] = str(segment.get("continuity_mode") or "") or None
        descriptor["entry_preparation"] = segment.get("entry_preparation")
        descriptor["action_previsualization"] = segment.get("action_previsualization")
        descriptor["visual_dependencies"] = segment.get("visual_dependencies")
    return descriptor


def _legacy_job(seg, seg_index, shots, seconds):
    seg_id = str(seg.get("id") or f"SEG{seg_index:02d}")
    descriptor = {
        "id": seg_id,
        "segment_id": seg_id,
        "segment_index": seg_index,
        "job_index": 1,
        "legacy_single_job": True,
        "prompt_file": f"prompts/seg{seg_index:02d}.md",
        "shots": shots,
        "shot_ids": _shot_ids(shots, strict=False),
        "unit_ids": [],
        "generation_units": [],
        "shot_windows": [],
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
    # Incomplete legacy fixtures may omit shot ids/times; keep them readable and
    # only attach unit windows when the Shot timeline is actually usable.
    usable = bool(shots) and all(
        isinstance(s, dict) and str(s.get("id") or "").strip()
        and _num(s.get("start")) and _num(s.get("end")) and float(s["end"]) > float(s["start"])
        for s in shots)
    if usable and len({str(s.get("id")).strip() for s in shots}) == len(shots):
        try:
            ordered_units, _ = _segment_units(shots)
            by_id = {str(s.get("id")).strip(): s for s in shots}
            view = _job_view(
                seg_id, seg_id, seg_index, 1, f"prompts/seg{seg_index:02d}.md", None,
                ordered_units, by_id, 0.0, float(seconds), float(seconds),
                legacy=True, segment=seg)
            descriptor.update({
                "shot_ids": view["shot_ids"],
                "unit_ids": view["unit_ids"],
                "generation_units": view["generation_units"],
                "shot_windows": view["shot_windows"],
            })
        except DanceJobsError:
            pass
    return descriptor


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
    # Legacy segments can predate the Shot timeline. Missing IDs do not prove a shared Shot.
    if not prev_job["shots"] or not next_job["shots"]:
        return None
    prev_last = prev_job["shots"][-1]
    next_first = next_job["shots"][0]
    if prev_last.get("id") and str(prev_last["id"]) == str(next_first.get("id") or ""):
        # Same Shot across a Job boundary: this is an execution-unit split, not
        # a new editorial Shot. R1 only records the mapping; the concrete
        # continuation adapter is selected and validated by the build layer.
        return {
            "kind": "same_shot_generation_units",
            "shot_id": str(next_first.get("id")),
            "from_job": prev_job["id"],
            "to_job": next_job["id"],
            "scope": scope,
            "advisory": ("same Shot split into multiple execution units; keep one Shot id and "
                         "resolve continuity through the build/entry-preparation layer"),
        }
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
    ordered_units, units_by_shot = _segment_units(shots)
    all_unit_ids = [u["unit_id"] for u in ordered_units]
    unit_pos = {uid: index for index, uid in enumerate(all_unit_ids)}
    covered = []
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
        local_shots = []
        for sid in (x.strip() for x in raw_shots):
            if sid not in by_id:
                raise DanceJobsError(f"{jid}: job.shots 引用了不存在的镜头 {sid}")
            local_shots.append(sid)
        raw_unit_refs = raw.get("unit_refs")
        if raw_unit_refs is not None:
            if not isinstance(raw_unit_refs, list) or not raw_unit_refs:
                raise DanceJobsError(f"{jid}: unit_refs 必须是非空生成单元 id 数组")
            if not all(isinstance(x, str) and x.strip() for x in raw_unit_refs):
                raise DanceJobsError(f"{jid}: unit_refs 只能填写 generation_units 的 unit id")
            refs = [x.strip() for x in raw_unit_refs]
            if len(set(refs)) != len(refs):
                raise DanceJobsError(f"{jid}: unit_refs 不能重复")
            for uid in refs:
                if uid not in unit_pos:
                    raise DanceJobsError(f"{jid}: unit_refs 引用了不存在的生成单元 {uid}")
            indices = [unit_pos[uid] for uid in refs]
            if indices != list(range(indices[0], indices[0] + len(indices))):
                raise DanceJobsError(f"{jid}: unit_refs 必须按时间轴顺序连续引用生成单元")
            unit_list = [ordered_units[i] for i in indices]
            derived = []
            for unit in unit_list:
                if unit["shot_id"] not in derived:
                    derived.append(unit["shot_id"])
            if local_shots != derived:
                raise DanceJobsError(
                    f"{jid}: job.shots={local_shots} 与 unit_refs 覆盖的镜头顺序 {derived} 不一致")
        else:
            unit_list = []
            for sid in local_shots:
                unit_list.extend(units_by_shot[sid])
        covered.extend(u["unit_id"] for u in unit_list)
        if not unit_list:
            raise DanceJobsError(f"{jid}: Job 没有覆盖任何生成单元")
        start = min(u["segment_start"] for u in unit_list)
        end = max(u["segment_end"] for u in unit_list)
        seconds_job = end - start
        prompt_file = str(raw.get("prompt_file") or f"prompts/seg{seg_index:02d}-j{jidx:02d}.md")
        want_prompt = f"prompts/seg{seg_index:02d}-j{jidx:02d}.md"
        if prompt_file != want_prompt:
            raise DanceJobsError(f"{jid}: prompt_file 由段号与 Job 序号决定，应为 {want_prompt}")
        if "seconds" in raw and (not _num(raw["seconds"])
                                 or abs(float(raw["seconds"]) - seconds_job) > TOL):
            raise DanceJobsError(f"{jid}: seconds={raw.get('seconds')} 与镜头时间轴 {seconds_job:.3f}s 不符")
        if "continuity_mode" in raw and raw["continuity_mode"] is not None \
                and not isinstance(raw["continuity_mode"], str):
            raise DanceJobsError(f"{jid}: continuity_mode 必须是字符串")
        out.append(_job_view(
            jid, seg_id, seg_index, jidx, prompt_file, raw, unit_list, by_id,
            start, end, seconds_job, segment=seg))
    if covered != all_unit_ids:
        covered_set = set(covered)
        missing_shots = []
        for sid in order:
            missing_units = [u["unit_id"] for u in units_by_shot[sid] if u["unit_id"] not in covered_set]
            if missing_units:
                missing_shots.append(sid)
        dup = sorted({uid for uid in covered if covered.count(uid) > 1})
        raise DanceJobsError(
            f"{seg_id}: jobs[].shots/unit_refs 必须按时间轴顺序恰好分区覆盖全部镜头与生成单元；"
            f"缺失镜头={missing_shots}，重复单元={dup}")
    # A phrase crossing a Job boundary is a directing decision, not a structural
    # syntax error. Prefer one continuous Job; when the director keeps the split,
    # require a declared continuity mechanism so the existing entry_preparation
    # checks can verify a real state input at build/run time. Never invent state
    # from the phrase id itself, and never rely on Job ids to detect the seam.
    for prev_job, next_job in zip(out, out[1:]):
        note = _phrase_seam(prev_job, next_job, scope=seg_id)
        if note:
            key = ("generation_unit_boundaries" if note.get("kind") == "same_shot_generation_units"
                   else "phrase_split_boundaries")
            next_job.setdefault(key, []).append(note)
    return out


def slice_name(source, job_id, suffix=""):
    src = Path(source)
    return f"{src.stem}-{job_id.lower()}{suffix}{src.suffix.lower()}"


def cut_matches(cut, index, sid):
    """The splitter numbers cuts from one. Older plans also carry the segment ID."""
    accepted = {sid}
    if sid == f"SEG{index:02d}":
        accepted.update((str(index), f"S{index:02d}"))
    return isinstance(cut, dict) and all(str(cut[k]) in accepted
                                       for k in ("id", "seg", "segment_id") if k in cut)


def job_track(source, job, field="audio_file"):
    """Project a track onto the same Job window for compilation, preflight and merge."""
    if (abs(job["start"]) <= TOL and abs(job["seconds"] - float(job["segment"]["seconds"])) <= TOL):
        return source
    suffix = "-driver" if field == "audio_driver_file" else ""
    return "task/audio_cuts/" + slice_name(source, job["id"], suffix)


def slice_inputs(source_sha, job):
    return {"source_sha256": source_sha, "start": round(job["start"], 6),
            "seconds": round(job["seconds"], 6)}


def split_master_cuts(board, cuts):
    """Bind sliced Job audio to its absolute interval within the parent cut."""
    if not has_explicit_jobs(board):
        return {}
    if len(cuts) != len(board["segments"]):
        raise DanceJobsError("舞蹈分镜与母带切段数量不一致")
    result = {}
    for job in jobs_for_storyboard(board):
        index = job["segment_index"]
        cut = cuts[index - 1]
        if not cut_matches(cut, index, job["segment_id"]):
            raise DanceJobsError(f"{job['id']}: 母带切段顺序不一致")
        start, end = float(cut["start"]), float(cut["end"])
        if abs((end - start) - float(job["segment"]["seconds"])) > TOL:
            raise DanceJobsError(f"{job['id']}: 母带与分镜时长冲突")
        source = cut.get("audio_file") or cut.get("file")
        if not source:
            raise DanceJobsError(f"{job['id']}: 母带切段缺音轨")
        result[job["id"]] = dict(file=Path(job_track(source, job)).name,
                                 start=start + job["start"], end=start + job["end"])
    return result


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
                    key = ("generation_unit_boundaries"
                           if note.get("kind") == "same_shot_generation_units"
                           else "phrase_split_boundaries")
                    job.setdefault(key, []).append(note)
            flat.append(job)
    return flat


def motion_windows(job, segment, bpm):
    """Intersect written motion ranges, actual Job windows and Shots. Never restart at a cut."""
    windows = {w["shot_id"]: w for w in job["shot_windows"]}
    motions = {m["id"]: m for m in segment.get("motions") or [] if isinstance(m, dict) and m.get("id")}
    rows = []
    for shot in job["shots"]:
        window = windows.get(shot.get("id"), {})
        start = window.get("global_start", shot.get("start"))
        end = window.get("global_end", shot.get("end"))
        if not (_num(start) and _num(end)):
            continue
        for mid in shot.get("motion_refs") or []:
            motion = motions.get(mid) if isinstance(mid, str) else None
            span = (motion or {}).get("range")
            if not isinstance(span, (list, tuple)) or len(span) != 2 or not all(map(_num, span)):
                continue
            a, b = max(start, span[0], job["start"]), min(end, span[1], job["end"])
            if b <= a:
                continue
            row = {"shot_id": shot.get("id"), "motion_id": mid,
                   "job_s": [round(t - job["start"], 6) for t in (a, b)],
                   "elapsed_motion_s": [round(t - span[0], 6) for t in (a, b)],
                   "continues_in": a > span[0] + TOL, "continues_out": b < span[1] - TOL}
            if _num(bpm) and math.isfinite(bpm) and bpm > 0:
                row["span_beats"] = round((b - a) * bpm / 60, 3)
            rows.append(row)
    return rows


def local_design(job, composition_segment):
    """One authored slice shared by the writer, the reviewer and review invalidation."""
    segment = job["segment"]
    if not job["legacy_single_job"]:
        segment = {**segment, "shots": job["shots"], "jobs": [job["raw"]]}
        # A continuous shot may straddle multiple Jobs. Keep its original clock
        # and supply the actual local range rather than renumbering the shot.
        segment["shot_windows"] = job["shot_windows"]
        if composition_segment and isinstance(composition_segment.get("motions"), list):
            refs = {ref for shot in job["shots"] for ref in shot.get("motion_refs") or []
                    if isinstance(ref, str)}
            motions = [m for m in composition_segment["motions"]
                       if isinstance(m, dict) and m.get("id") in refs]
            if refs and refs <= {m.get("id") for m in motions}:
                composition_segment = {**composition_segment, "motions": motions}
    result = {"storyboard_segment": segment}
    if composition_segment:
        result["dance_composition_segment"] = composition_segment
    return result


def design_by_prompt(jobs, composition, *, timing=False):
    """Bind by real prompt file and segment ID, including segNN-jMM.md."""
    segments = (composition or {}).get("segments") or []
    by_id = {s["id"]: s for s in segments if isinstance(s, dict) and s.get("id")}
    result = {}
    library = None
    for job in jobs:
        segment = by_id.get(job["segment_id"])
        if not by_id and job["segment_index"] <= len(segments):
            segment = segments[job["segment_index"] - 1]
        design = result[job["prompt_file"]] = local_design(job, segment)
        if timing and segment:
            grid, work = segment.get("tempo_contract"), composition.get("work")
            bpm = next((g["bpm"] for g in (grid, work) if isinstance(g, dict)
                        and _num(g.get("bpm")) and g["bpm"] > 0), None)
            if rows := motion_windows(job, segment, bpm):
                design["motion_windows"] = rows
            if isinstance(grid, dict) and isinstance(grid.get("events"), list):
                # A cue exactly on a cut belongs to the incoming Job.
                cues = [{"job_s": round(e["time_s"] - job["start"], 6),
                         **{k: e[k] for k in ("beat", "focus", "body") if k in e}}
                        for e in grid["events"] if isinstance(e, dict) and _num(e.get("time_s"))
                        and job["start"] <= e["time_s"]
                        and (e["time_s"] < job["end"] or
                             e["time_s"] == job["end"] == job["segment"].get("seconds"))]
                if cues:
                    design["music_cues"] = cues
            local = design["dance_composition_segment"]
            chains = {m["chain"] for m in local.get("motions") or []
                      if isinstance(m, dict) and isinstance(m.get("chain"), str) and m["chain"]}
            if chains:
                import reading_receipt as rr
                if library is None:
                    library = rr.motion_library_index()
                design["chain_timing"] = {cid: timing_view(rr.motion_timing(library, cid), bpm)
                                          for cid in sorted(chains) if cid in library[4]}
    return result


def phrase_neighbors(jobs, designs, index):
    """Read the two sides of a Job in playback order, including partial Shots."""
    neighbors = {}
    for side, i, pos in (("previous", index - 1, -1), ("next", index + 1, 0)):
        if not 0 <= i < len(jobs) or not jobs[i]["shots"]:
            continue
        job = jobs[i]
        shot = job["shots"][pos]
        design = designs[job["prompt_file"]]
        edge = {"job_id": job["id"], "prompt_file": job["prompt_file"],
                **{k: shot[k] for k in ("id", "dance_phrase_id", "motion_refs", "motion_detail",
                                        "visible_action_focus", "camera", "size", "transition_kind",
                                        "cut_reason_in", "cut_reason_out", "transition_note",
                                        "dancer_space", "handoff_point", "start_state", "end_state") if k in shot}}
        if job["shot_windows"]:
            w = job["shot_windows"][pos]
            edge["shot_window_s"] = [w["global_start"], w["global_end"]]
            # The pose at the end of the full Shot may be several Jobs away.
            if w["global_start"] > w["shot_start"] + TOL:
                edge.pop("start_state", None)
            if w["global_end"] < w["shot_end"] - TOL:
                edge.pop("end_state", None)
                edge.pop("handoff_point", None)
        if job["generation_units"]:
            if phase := job["generation_units"][pos].get("action_phase"):
                edge["action_phase"] = phase
        motions = {m["id"]: m for m in design.get("dance_composition_segment", {}).get("motions") or []
                   if isinstance(m, dict) and isinstance(m.get("id"), str)}
        at = job["seconds"] if side == "previous" else 0
        edge["motions_at_cut"] = [
            {**row, **{k: motions[row["motion_id"]][k] for k in ("description", "chain")
                       if k in motions[row["motion_id"]]}}
            for row in design.get("motion_windows", [])
            if row["shot_id"] == shot.get("id") and abs(row["job_s"][pos] - at) <= TOL]
        if cues := design.get("music_cues"):
            edge["nearest_cue"] = min(cues, key=lambda c: abs(c["job_s"] - at))
        neighbors[side] = edge
    return neighbors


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


def _master_hash(source):
    import hashlib
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def master_ranges(spans):
    # Merge adjacent source intervals before decoding audio, avoiding internal codec seams.
    ranges = []
    for start, end in spans:
        if ranges and abs(ranges[-1][1] - start) <= 0.000001:
            ranges[-1] = (ranges[-1][0], end)
        else:
            ranges.append((start, end))
    return ranges


def master_timeline(root, scenes, *, manifest_path=None, final=False):
    """Checks that do not depend on generated videos; shared by preflight and merge."""
    manifest = Path(manifest_path) if manifest_path else root / "task" / "cuts_manifest.json"
    if not manifest.is_file():
        return [], [], None
    try:
        doc = json.loads(manifest.read_text(encoding="utf-8-sig"))
        meta = doc["meta"]
        cuts = doc["segments"]
        if not isinstance(meta, dict) or not isinstance(cuts, list):
            raise TypeError("meta/segments 结构非法")
        raw_source = meta["source"]
        if not isinstance(raw_source, str) or not raw_source.strip():
            raise ValueError("meta.source 为空")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [f"E_MASTER_MANIFEST_INVALID: {manifest.name}: {exc}"], [], None
    source = Path(raw_source)
    source = source if source.is_absolute() else root / source
    hashes = {str(meta["source_sha256"])} - {"None", ""} if meta.get("source_sha256") else set()
    for cut in cuts:
        if not isinstance(cut, dict):
            continue
        key = cut.get("mix_cut_key") or cut.get("cut_key")
        if isinstance(key, list) and key and isinstance(key[0], str):
            hashes.add(key[0])
    if not source.is_file() and Path(raw_source).name == raw_source and hashes:
        source = root / "assets" / "audio" / source.name
    problems = []
    if not source.is_file():
        problems.append(f"E_MASTER_SOURCE_MISSING: 原始音乐不存在：{raw_source}")
    elif final and not hashes:
        problems.append("E_MASTER_SOURCE_HASH_MISSING: 缺少原始音乐来源指纹")
    elif hashes and hashes != {_master_hash(source)}:
        problems.append(f"E_MASTER_SOURCE_HASH_MISMATCH: 原始音乐与切片来源摘要不一致：{raw_source}")
    split_cuts = {}
    if (manifest.parent / "storyboard.json").is_file():
        try:
            board = json.loads((manifest.parent / "storyboard.json").read_text(encoding="utf-8-sig"))
            split_cuts = split_master_cuts(board, cuts)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return [f"E_MASTER_CUT_BINDING: {exc}"], [], source
    spans = []
    for sc in scenes:
        sid = sc.get("id")
        audio = sc.get("audio_file")
        matches = []
        if audio:
            for cut in ([split_cuts[sid]] if sid in split_cuts else ([] if split_cuts else cuts)):
                track = (cut.get("audio_file") or cut.get("file")) if isinstance(cut, dict) else None
                if isinstance(track, str) and Path(track).name == Path(audio).name:
                    matches.append(cut)
        if len(matches) != 1:
            problems.append(f"E_MASTER_CUT_BINDING: {sid} 音频切片无法唯一绑定（命中 {len(matches)} 个）")
            continue
        cut = matches[0]
        try:
            start, end = float(cut["start"]), float(cut["end"])
        except (KeyError, TypeError, ValueError):
            problems.append(f"E_MASTER_CUT_RANGE: {sid} 切片缺少合法 start/end")
            continue
        if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start:
            problems.append(f"E_MASTER_CUT_RANGE: {sid} 音乐时间区间非法（{start}, {end}）")
            continue
        if final:
            spans.append((start, end))
            continue
        try:
            planned = float(sc["seconds"])
        except (KeyError, TypeError, ValueError):
            problems.append(f"E_MASTER_CUT_DURATION: {sid} 计划时长缺失或非法")
            continue
        span = end - start
        if abs(planned - span) > 0.05:
            problems.append(f"E_MASTER_CUT_DURATION: {sid} 计划时长 {planned:g}s 与音乐切片 {span:.3f}s 不一致")
            continue
        spans.append((start, end))
    return problems, spans, source
