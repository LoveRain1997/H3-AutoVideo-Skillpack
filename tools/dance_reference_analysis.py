"""Deterministic reference-video evidence extractor for Dance Director 2.1.

This tool only extracts facts and candidates from an optional reference video:
source metadata, scene-score cut candidates, auditable frame samples and an
extracted audio track for reuse by music analysis. It never invents shot intent,
motion events, camera grammar or performance judgements; the AI director fills
those after reviewing the sampled evidence.

Output is a single ``reference-analysis/v1`` container stored as
``task/reference-analysis.json`` (one file, optional, only when a reference
video exists). Its ``references[]`` array can hold one or more reference
videos without creating parallel files. It is evidence, not directorial
authority: adoption boundaries are declared in ``reference-map.json``
``creative_direction`` (legacy projects: director-intent ``reference_inputs``).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

SCHEMA = "reference-analysis/v1"
DEFAULT_SCENE_THRESHOLD = 0.30
DEFAULT_MIN_CUT_GAP = 0.20
DEFAULT_GRID_FPS = 1.0
DEFAULT_FRAME_WIDTH = 640
OBSERVATIONS = ("motion_events", "camera_grammar", "performance_events", "visual_rhythm")


class ReferenceAnalysisError(RuntimeError):
    pass


def _run(cmd: list[str], *, text: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=text, encoding="utf-8" if text else None,
                          errors="replace" if text else None, check=False)


def _require(binary: str) -> str:
    path = shutil.which(binary)
    if not path:
        raise ReferenceAnalysisError(f"缺少可执行文件：{binary}")
    return path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_fraction(value) -> float | None:
    if not isinstance(value, str) or not value.strip():
        return None
    if "/" in value:
        num, _, den = value.partition("/")
        try:
            n, d = float(num), float(den)
            return round(n / d, 3) if d else None
        except ValueError:
            return None
    try:
        return round(float(value), 3)
    except ValueError:
        return None


def probe_video(video: Path) -> dict:
    ffprobe = _require("ffprobe")
    proc = _run([
        ffprobe, "-v", "error", "-show_entries",
        "format=duration,size:stream=index,codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate",
        "-of", "json", str(video),
    ])
    if proc.returncode != 0:
        raise ReferenceAnalysisError(f"ffprobe 失败：{proc.stderr.strip()}")
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise ReferenceAnalysisError(f"ffprobe 输出不是 JSON：{exc}") from exc
    streams = data.get("streams") or []
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video_stream is None:
        raise ReferenceAnalysisError("输入文件没有视频流")
    fmt = data.get("format") or {}
    try:
        duration = round(float(fmt.get("duration")), 3)
    except (TypeError, ValueError):
        raise ReferenceAnalysisError("ffprobe 未返回有效时长")
    return {
        "path": str(video),
        "sha256": sha256_file(video),
        "duration_seconds": duration,
        "width": int(video_stream.get("width") or 0),
        "height": int(video_stream.get("height") or 0),
        "fps": _parse_fraction(video_stream.get("avg_frame_rate"))
        or _parse_fraction(video_stream.get("r_frame_rate")),
        "video_codec": video_stream.get("codec_name"),
        "has_audio": audio_stream is not None,
        "audio_codec": audio_stream.get("codec_name") if audio_stream else None,
    }


_TIME_RE = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")
_SCORE_RE = re.compile(r"lavfi\.scene_score=([0-9]+(?:\.[0-9]+)?)")


def parse_scene_metadata(output: str) -> list[dict]:
    """Parse ffmpeg metadata=print output into time/score candidates."""
    rows: list[dict] = []
    pending_time: float | None = None
    for raw in (output or "").splitlines():
        line = raw.strip()
        time_match = _TIME_RE.search(line)
        if time_match:
            pending_time = float(time_match.group(1))
            continue
        score_match = _SCORE_RE.search(line)
        if score_match and pending_time is not None:
            rows.append({"time": round(pending_time, 3),
                         "scene_score": round(float(score_match.group(1)), 6)})
            pending_time = None
    return rows


def detect_scene_candidates(video: Path, threshold: float) -> list[dict]:
    ffmpeg = _require("ffmpeg")
    proc = _run([
        ffmpeg, "-hide_banner", "-v", "error", "-i", str(video),
        "-vf", f"select='gt(scene,{threshold})',metadata=print:file=-",
        "-an", "-f", "null", "-",
    ])
    if proc.returncode != 0:
        raise ReferenceAnalysisError(f"ffmpeg 场景检测失败：{proc.stderr.strip()}")
    return parse_scene_metadata(proc.stdout or "")


def build_cut_map(detected: list[dict], duration: float, threshold: float,
                  min_gap: float = DEFAULT_MIN_CUT_GAP) -> list[dict]:
    """Turn scene-score candidates into an auditable candidate cut map.

    Cuts within min_gap keep the highest score, and boundaries at 0/duration
    always exist so the map covers the whole reference.
    """
    ordered = sorted(
        (row for row in detected
         if 0.0 < float(row.get("time", 0.0)) < duration - 1e-3),
        key=lambda row: (float(row["time"]), -float(row["scene_score"])),
    )
    merged: list[dict] = []
    for row in ordered:
        if merged and float(row["time"]) - float(merged[-1]["time"]) < min_gap:
            if float(row["scene_score"]) > float(merged[-1]["scene_score"]):
                merged[-1] = row
            continue
        merged.append(row)
    boundaries = [0.0] + [round(float(row["time"]), 3) for row in merged] + [round(duration, 3)]
    entries: list[dict] = []
    score_by_time = {round(float(row["time"]), 3): float(row["scene_score"]) for row in merged}
    for idx in range(len(boundaries) - 1):
        start = boundaries[idx]
        end = boundaries[idx + 1]
        if end - start < 1e-3:
            continue
        entry = {
            "cut_id": f"C{len(entries) + 1:03d}",
            "start_time": round(start, 3),
            "end_time": round(end, 3),
            "duration": round(end - start, 3),
            "review_status": "unreviewed_candidate",
            "evidence_refs": [],
        }
        if idx > 0:
            score = score_by_time.get(round(start, 3))
            entry["scene_score"] = score
            entry["evidence_refs"].append(
                f"ffmpeg scene_score={round(score or 0.0, 4)} > {threshold} at {round(start, 3)}s")
        else:
            entry["evidence_refs"].append("reference start boundary 0.0s")
        entries.append(entry)
    return entries


def _relative_posix(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def extract_audio(video: Path, audio_path: Path) -> dict:
    ffmpeg = _require("ffmpeg")
    audio_path.parent.mkdir(parents=True, exist_ok=True)
    proc = _run([
        ffmpeg, "-hide_banner", "-v", "error", "-y", "-i", str(video),
        "-vn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", str(audio_path),
    ])
    if proc.returncode != 0:
        raise ReferenceAnalysisError(f"音频抽取失败：{proc.stderr.strip()}")
    return {
        "path": audio_path.resolve().as_posix(),
        "sha256": sha256_file(audio_path),
        "sample_rate": 48000,
        "channels": 2,
        "note": "供 music-analysis 复用；本工具不解释节拍或音乐结构。",
    }


def _extract_frame(video: Path, timestamp: float, target: Path, width: int) -> bool:
    ffmpeg = _require("ffmpeg")
    target.parent.mkdir(parents=True, exist_ok=True)
    proc = _run([
        ffmpeg, "-hide_banner", "-v", "error", "-y",
        "-ss", f"{max(0.0, timestamp):.3f}", "-i", str(video),
        "-frames:v", "1", "-vf", f"scale={int(width)}:-2", "-q:v", "3", str(target),
    ])
    return proc.returncode == 0 and target.exists() and target.stat().st_size > 0


def extract_grid_frames(video: Path, duration: float, frames_dir: Path, base_dir: Path,
                         grid_fps: float, width: int) -> list[dict]:
    ffmpeg = _require("ffmpeg")
    frames_dir.mkdir(parents=True, exist_ok=True)
    pattern = frames_dir / "grid_%04d.jpg"
    proc = _run([
        ffmpeg, "-hide_banner", "-v", "error", "-y", "-i", str(video),
        "-vf", f"fps={grid_fps},scale={int(width)}:-2", "-q:v", "3", str(pattern),
    ])
    if proc.returncode != 0:
        raise ReferenceAnalysisError(f"网格抽帧失败：{proc.stderr.strip()}")
    files = sorted(frames_dir.glob("grid_*.jpg"))
    rows = []
    for idx, file in enumerate(files):
        timestamp = round(idx / grid_fps, 3)
        if timestamp >= duration + 1e-3:
            break
        rows.append({
            "time": timestamp,
            "kind": "grid",
            "path": _relative_posix(file, base_dir),
        })
    return rows


def extract_boundary_frames(video: Path, cuts: list[dict], frames_dir: Path, base_dir: Path,
                            width: int, pad: float = 0.10) -> list[dict]:
    rows: list[dict] = []
    seen: list[float] = []
    for cut in cuts:
        for kind, time in (("cut_before", cut["start_time"] - pad),
                           ("cut_after", cut["start_time"] + pad)):
            if kind == "cut_before" and cut["start_time"] <= 0.001:
                continue
            time = round(max(0.0, min(time, max(0.0, cut["end_time"] - 0.001))), 3)
            if any(abs(time - old) < 0.04 for old in seen):
                continue
            seen.append(time)
            target = frames_dir / f"boundary_{len(rows) + 1:04d}_{time:.3f}s.jpg"
            if not _extract_frame(video, time, target, width):
                rows.append({
                    "time": time,
                    "kind": kind,
                    "cut_id": cut["cut_id"],
                    "path": None,
                    "error": "frame extraction failed",
                })
                continue
            rows.append({
                "time": time,
                "kind": kind,
                "cut_id": cut["cut_id"],
                "path": _relative_posix(target, base_dir),
            })
    return rows


def analyze_reference(video: Path, *, reference_id: str = "ref_video_01",
                      out_path: Path | None = None,
                      scene_threshold: float = DEFAULT_SCENE_THRESHOLD,
                      min_cut_gap: float = DEFAULT_MIN_CUT_GAP,
                      grid_fps: float = DEFAULT_GRID_FPS,
                      frame_width: int = DEFAULT_FRAME_WIDTH,
                      extract_frames: bool = True,
                      extract_audio_track: bool = True) -> dict:
    video = video.resolve()
    if not video.is_file():
        raise ReferenceAnalysisError(f"参考视频不存在：{video}")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", reference_id):
        raise ReferenceAnalysisError("reference_id 须使用 creative_context 中的 source_id")
    source = probe_video(video)
    if out_path:
        for prior in load_reference_container(out_path).get("references", []):
            if prior.get("reference_id") == reference_id and (
                    prior.get("analysis_status") == "director_reviewed" or any(
                        prior.get("analysis", {}).get(k) for k in OBSERVATIONS)):
                if prior["source"]["sha256"] == source["sha256"]:
                    return prior
                raise ReferenceAnalysisError("已审参考源发生变化；先在母稿撤销该条审看结论再重新抽取")
    base_dir = out_path.resolve().parent if out_path else Path.cwd()
    assets_dir = base_dir / "reference_assets" / reference_id
    detected = detect_scene_candidates(video, scene_threshold)
    cuts = build_cut_map(detected, source["duration_seconds"], scene_threshold, min_cut_gap)

    audio_info = None
    if extract_audio_track and source["has_audio"]:
        audio_info = extract_audio(video, assets_dir / "reference_audio.wav")
        if audio_info:
            audio_info["path"] = _relative_posix(Path(audio_info["path"]), base_dir)

    grid_frames: list[dict] = []
    boundary_frames: list[dict] = []
    if extract_frames:
        frames_dir = assets_dir / "frames"
        grid_frames = extract_grid_frames(video, source["duration_seconds"], frames_dir,
                                          base_dir, grid_fps, frame_width)
        boundary_frames = extract_boundary_frames(video, cuts, frames_dir, base_dir, frame_width)

    gaps = [
        "motion_events: 需导演查看抽帧后填写动作事件/发力/峰值/停顿与证据时间",
        "camera_grammar: 需导演查看抽帧后填写景别/机位/运动/构图",
        "performance_events: 需导演查看抽帧后填写表演情绪/关系/能量变化",
        "visual_rhythm: 需结合 music-analysis 与 Motion Event Map 归因节奏组织",
        "cut_map: 当前仅 scene-score 候选边界；镜头意图、景别与是否保留需导演复审",
    ]
    result = {
        "reference_id": reference_id.strip(),
        "source_type": "video",
        "source": source,
        "analysis_status": "deterministic_candidates_only",
        "authority_note": "参考分析仅为证据；采信范围、适配状态与拒绝理由由 reference-map.creative_direction.reference_inputs 声明（旧工程兼容 director-intent 块），不自动覆盖人物/服装/场景权威。",
        "analysis": {
            "cut_map": cuts,
            "motion_events": [],
            "camera_grammar": [],
            "performance_events": [],
            "visual_rhythm": [],
        },
        "sampling": {
            "grid_fps": grid_fps,
            "frame_width": frame_width,
            "grid_frames": grid_frames,
            "boundary_frames": boundary_frames,
        },
        "audio": audio_info,
        "gaps": gaps,
    }
    if out_path is not None:
        save_reference(out_path.resolve(), result)
    return result


def load_reference_container(path: Path) -> dict:
    if not path.is_file():
        return {"schema": SCHEMA, "references": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ReferenceAnalysisError(f"已有参考分析文件不是合法 JSON：{exc}") from exc
    if (not isinstance(data, dict) or data.get("schema") != SCHEMA
            or not isinstance(data.get("references"), list)):
        raise ReferenceAnalysisError(
            f"已有参考分析文件不是 {SCHEMA} 容器：{path}")
    return data


def save_reference(path: Path, entry: dict) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    container = load_reference_container(path)
    references = [row for row in container["references"]
                  if isinstance(row, dict) and row.get("reference_id") != entry["reference_id"]]
    references.append(entry)
    container["references"] = references
    path.write_text(json.dumps(container, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return container


def _read(root, name):
    path = root / "task" / name
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"task/{name} 必须为对象")
    return data


def _rows(items):
    return [r for r in items if isinstance(r, dict)] if isinstance(items, list) else []


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _interval(event, duration):
    start, end = event.get("start"), event.get("end")
    return all(type(v) in (float, int) and math.isfinite(v) for v in (start, end, duration)) and (
        0 <= start < end <= duration)


def _observations(ref, issues):
    rid = ref["reference_id"]
    events = []
    for key in OBSERVATIONS:
        for event in _rows(ref["analysis"].get(key)):
            if not _interval(event, ref["source"]["duration_seconds"]) or not _text(event.get("observation")):
                issues.append(f"{rid}.{key}: 需要源片范围内的 start、end 和实看 observation")
                continue
            if "transition" in event and (not isinstance(event["transition"], dict) or not all(
                    _text(event["transition"].get(k)) for k in ("before", "trigger", "after"))):
                issues.append(f"{rid}.{key}: 转换须保留 before、trigger、after")
            if "applicable_targets" in event and (
                    not isinstance(event["applicable_targets"], list) or not event["applicable_targets"]
                    or not all(_text(t) for t in event["applicable_targets"])):
                issues.append(f"{rid}.{key}: applicable_targets 须为非空 Job 或 Shot ID 数组")
                continue
            fields = ("start", "end", "observation", "transition", "applicable_targets")
            events.append({"kind": key, **{k: event[k] for k in fields if k in event}})
    if not events or ref.get("analysis_status") != "director_reviewed":
        issues.append(f"{rid}: 候选切点不代表已审看；回填带时间的采用维度，实看后标 director_reviewed")
    return events


def annotate(container, op):
    """Edit only the authored dimensions of an extracted source in a design transaction."""
    if set(op) != {"op", "reference_id", "analysis"} or container.get("schema") != SCHEMA:
        raise ValueError("annotate_reference 只接受 reference_id 和 analysis")
    rows = [r for r in _rows(container.get("references")) if r.get("reference_id") == op["reference_id"]]
    if len(rows) != 1:
        raise ValueError("先抽取唯一的 reference_id，不能用设计操作伪造视频来源")
    updates = op["analysis"]
    if not isinstance(updates, dict) or not updates or set(updates) - set(OBSERVATIONS):
        raise ValueError(f"analysis 只可回填 {OBSERVATIONS}")
    ref = rows[0]
    for key, values in updates.items():
        if values != _rows(values):
            raise ValueError(f"{key} 必须是事件对象数组")
        ref["analysis"][key] = values
    # This is a director's observation, never an independent approval.
    ref["analysis_status"] = "director_reviewed"
    issues = []
    _observations(ref, issues)
    if issues:
        raise ValueError("；".join(issues))
    ref["gaps"] = [g for g in ref.get("gaps", []) if not any(
        g.startswith(key + ":") and values for key, values in updates.items())]


def _job_music(sections, job):
    """Use the target clock. A source observation may inspire more than one phrase."""
    matched = []
    for section in sections:
        ranges = [r for r in _rows(section.get("manifest_ranges"))
                  if r.get("segment_id") == job["segment_id"] and
                  r.get("local_start", 0) < job["end"] and r.get("local_end", job["end"]) > job["start"]]
        if ranges:
            matched.append({**section, "manifest_ranges": ranges})
    return matched


def creative_direction(root):
    """Reference take/adaptation boundaries from the reference contract.

    New projects write ``creative_direction`` in task/reference-map.json; only
    legacy projects without a director manuscript may still carry the old
    art-direction ``director_intent`` block. Never read both.
    """
    root = Path(root)
    refs = _read(root, "reference-map.json")
    block = refs.get("creative_direction") if isinstance(refs, dict) else None
    if isinstance(block, dict) and block:
        return {k: block[k] for k in ("creative_mode", "reference_inputs") if k in block}
    if (root / "task/director-manuscript.md").is_file():
        return {}
    art = _read(root, "art-direction.json")
    intent = art.get("director_intent") if isinstance(art, dict) else None
    return intent if isinstance(intent, dict) else {}


def direction(root, *, context=None, jobs=None):
    """Join authored choices to source observations. No file writes or inferred intent."""
    root = Path(root)
    issues, local, clips, advisory = [], {}, {}, []
    out = {"issues": issues, "advisory": advisory, "by_job": local, "clips": clips}
    try:
        ctx = context if context is not None else _read(root, "creative_context.json")
        intent = creative_direction(root)
        requested = [r for r in _rows(ctx.get("user_requirements")) if r.get("kind") == "require_reference_fusion"]
        mode = intent.get("creative_mode")
        path = root / "task/reference-analysis.json"
        choices = [r for r in _rows(intent.get("reference_inputs")) if r.get("source_type") == "video"]
        out["mode"] = mode
        out["fusion"] = fusion = bool(requested or mode == "fusion")
        if not fusion and not path.is_file() and not (mode == "reference_assisted" and choices):
            return out
        if not fusion and mode not in ("reference_assisted", "original"):
            advisory.append("已有参考分析；取舍以导演母稿与真实引用绑定为准，可在 reference-map.creative_direction 或母稿注明模式")
        if mode == "original" and not fusion and not choices:
            return out
        if fusion and mode not in ("fusion", None):
            advisory.append("声明了融合来源需求；当前 creative_mode 非 fusion（以实际绑定与母稿为准）")
        if jobs is None:
            import dance_jobs
            jobs = dance_jobs.jobs_for_root(root)
        sources = _rows(ctx.get("sources"))
        videos = {r["source_id"] for r in sources if r.get("kind") == "video"}
        for req in requested:
            unknown = set(req.get("source_ids") or []) - {r["source_id"] for r in sources}
            if unknown:
                issues.append(f"融合需求引用未登记来源 {sorted(unknown)}")
        snapshots = {r["source_id"]: r["locked_snapshot"]["source_sha256"]
                     for r in _rows((ctx.get("computed") or {}).get("source_integrity"))}
        music = _read(root, "music-analysis.json") if fusion else {}
        sections = _rows((music.get("full_analysis") or {}).get("section_readings"))
        if fusion:
            out["music"] = {k: music.get(k) for k in ("audio_source_id", "analysis_status")}
            out["music"]["sections"] = [s["id"] for s in sections]
            if (music.get("analysis_status") not in ("complete", "partial") or not sections
                    or music.get("audio_source_id") not in {r["source_id"] for r in sources if r.get("kind") == "audio"}):
                advisory.append("目标音频 section 映射未填写完整；未显式绑定音频来源时不从参考视频猜配乐")
        refs = _rows(load_reference_container(path)["references"])
        inputs = {r["reference_id"]: r for r in choices}
        evidence = {r["reference_id"]: r for r in refs}
        if len(inputs) != len(choices) or len(evidence) != len(refs):
            issues.append("reference_inputs 或 reference-analysis 中的 reference_id 重复")
        if fusion and not videos:
            issues.append("creative_context.sources 缺少用于融合的 video 来源")
        out["references"] = sorted(set(inputs) | set(evidence) | videos)
        brief = out["observations"] = {}
        for rid in out["references"]:
            choice, ref = inputs.get(rid), evidence.get(rid)
            if not choice:
                advisory.append(f"{rid}: 参考分析已存在，未在 reference_inputs 重复登记取舍说明")
                continue
            if fusion and videos and rid not in videos and rid in {r.get("reference_id") for r in refs if r.get("source_id") not in videos}:
                advisory.append(f"{rid}: reference_id 关联来源未列入 creative_context.sources 视频")
            if mode == "original" and choice.get("adaptation_status") not in ("rejected", None):
                advisory.append(f"{rid}: creative_mode 为 original 但 reference_inputs 标记了非舍弃项")
            if choice.get("adaptation_status") == "rejected":
                if choice.get("clips") or choice.get("applicable_targets"):
                    issues.append(f"{rid}: 标记为舍弃的参考不能同时绑定目标镜头或视频切片")
                continue
            if not ref:
                issues.append(f"{rid}: 缺 task/reference-analysis.json 的视频证据，先抽取再审看")
                continue
            source = ref["source"]
            if (not re.fullmatch("[a-f0-9]{64}", source.get("sha256", "")) or
                    (fusion and rid not in snapshots) or
                    (rid in snapshots and snapshots[rid] != source["sha256"])):
                issues.append(f"{rid}: 参考分析与当前视频指纹不符，重新提取并复核")
            events = _observations(ref, issues)
            if events and ref.get("analysis_status") == "director_reviewed":
                brief[rid] = events[0]["observation"][:120]
            if not choice.get("authority_scope"):
                advisory.append(f"{rid}: 未声明 authority_scope 限定引用维度（默认仅作视觉参考，需明确权责时补充）")
            targets = set(choice.get("applicable_targets") or [])
            matched = [j for j in jobs if targets.intersection([j["id"], *j["shot_ids"]])]
            known = {k for j in matched for k in [j["id"], *j["shot_ids"]]}
            if targets - known:
                issues.append(f"{rid}: applicable_targets 含不存在的 Job 或 Shot ID：{sorted(targets - known)}")
            for event in events:
                if targets and not set(event.get("applicable_targets") or []) <= targets:
                    issues.append(f"{rid}: 事件的 applicable_targets 超出声明的目标范围")
            for j in matched:
                selected = [k for k in (j["id"], *j["shot_ids"]) if k in targets]
                observations = [e for e in events if not e.get("applicable_targets")
                                or set(selected).intersection(e["applicable_targets"])]
                if not observations:
                    issues.append(f"{rid}: {j['id']} 缺对应源事件")
                phrases = _job_music(sections, j)
                if fusion and not phrases and (choice.get("clips") or choice.get("fusion_direct")):
                    issues.append(f"{rid}: 声明直传参考切片的 music-analysis 区间未覆盖 {j['id']}")
                local.setdefault(j["id"], []).append({
                    "reference_id": rid, "observations": observations, "scope": choice.get("authority_scope"),
                    "application": choice.get("adopted_reason"), "exclude": choice.get("rejected_reason"),
                    "targets": selected, "music": phrases, "input": "analysis_only"})
            for clip in choice.get("clips", []):
                jid = clip.get("job_id")
                if (jid not in {j["id"] for j in matched} or jid in clips or not _text(clip.get("file"))
                        or not _interval(clip, source["duration_seconds"])):
                    issues.append(f"{rid}: clips 必须按已采纳 Job 绑定唯一切片文件和有效源区间")
                    continue
                if not fusion or clip["end"] - clip["start"] > 10 or not any(
                        e["start"] < clip["end"] and e["end"] > clip["start"]
                        for e in local[jid][-1]["observations"]):
                    issues.append(f"{rid}: {jid} 融合直传须截取相关事件，最多 10 秒")
                    continue
                clips[jid] = {**clip, "source_sha256": source["sha256"]}
                local[jid][-1].update(input="direct_clip", source_range=[clip["start"], clip["end"]])
    except (ReferenceAnalysisError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        issues.append(f"请修正参考分析、导演意图或分镜结构：{exc}")
    return out


def input_errors(root, project, plan):
    """Check actual video bindings separately from unlimited offline source duration."""
    if not plan.get("fusion"):
        return []
    root = Path(root).resolve()
    errors = []
    if any(project.get(k) for k in ("source_video", "video_ref", "video_refs", "guide_video")):
        errors.append("fusion 不允许全局注入视频；按 Job 明确授权 clips")
    scenes = _rows(project.get("scenes"))
    missing = set(plan["clips"]) - {s.get("id") for s in scenes}
    if missing:
        errors.append(f"未编译已授权切片的 Job {sorted(missing)}")
    for index, scene in enumerate(scenes):
        jid = scene.get("id")
        clip = plan["clips"].get(jid)
        ref = str(scene.get("video_ref") or "").replace("\\", "/")
        if scene.get("video_refs") or scene.get("guide_video") or scene.get("source_video"):
            errors.append(f"{jid}: 只能使用对应 clips 声明的 video_ref")
        if not clip:
            if ref and not (scene.get("addguide") and index and
                            ref == f"segments/{scenes[index - 1].get('id')}.mp4"):
                errors.append(f"{jid}: 参考仅供分析，禁止注入未授权 video_ref")
            continue
        file = (root / ref).resolve()
        if ref != clip["file"] or not file.is_relative_to(root) or not file.is_file():
            errors.append(f"{jid}: video_ref 必须匹配工程内已授权切片 {clip['file']}")
            continue
        try:
            media = probe_video(file)
            if (media["sha256"] == clip["source_sha256"] or media["duration_seconds"] > 10
                    or abs(media["duration_seconds"] - (clip["end"] - clip["start"])) > 0.05):
                errors.append(f"{jid}: 需独立切片，时长须匹配源区间且不超过 10 秒")
        except (OSError, ReferenceAnalysisError) as exc:
            errors.append(f"{jid}: 无法验证视频切片 {exc}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dance Director 2.1 参考视频确定性证据抽取")
    parser.add_argument("video", help="参考视频路径")
    parser.add_argument("--out", required=True, help="输出 JSON 路径（通常 task/reference-analysis.json）")
    parser.add_argument("--reference-id", default="ref_video_01")
    parser.add_argument("--scene-threshold", type=float, default=DEFAULT_SCENE_THRESHOLD)
    parser.add_argument("--min-cut-gap", type=float, default=DEFAULT_MIN_CUT_GAP)
    parser.add_argument("--grid-fps", type=float, default=DEFAULT_GRID_FPS)
    parser.add_argument("--frame-width", type=int, default=DEFAULT_FRAME_WIDTH)
    parser.add_argument("--no-frames", action="store_true", help="只分析元数据与候选切点，不抽帧")
    parser.add_argument("--no-audio", action="store_true", help="不抽取参考音轨")
    args = parser.parse_args(argv)
    try:
        result = analyze_reference(
            Path(args.video), reference_id=args.reference_id, out_path=Path(args.out),
            scene_threshold=args.scene_threshold, min_cut_gap=args.min_cut_gap,
            grid_fps=args.grid_fps, frame_width=args.frame_width,
            extract_frames=not args.no_frames, extract_audio_track=not args.no_audio,
        )
    except ReferenceAnalysisError as exc:
        print(json.dumps({"error": {"code": "E_REFERENCE_ANALYSIS", "message": str(exc)}},
                         ensure_ascii=False, indent=2), file=sys.stderr)
        return 2
    print(json.dumps({
        "schema": SCHEMA,
        "reference_id": result["reference_id"],
        "out": str(Path(args.out).resolve()),
        "cut_candidates": len(result["analysis"]["cut_map"]),
        "grid_frames": len(result["sampling"]["grid_frames"]),
        "boundary_frames": len(result["sampling"]["boundary_frames"]),
        "audio_extracted": bool(result.get("audio")),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())