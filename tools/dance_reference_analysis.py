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
authority: adoption boundaries are declared in director intent
``reference_inputs``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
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
    if not reference_id.strip():
        raise ReferenceAnalysisError("reference_id 不能为空")
    source = probe_video(video)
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
        "authority_note": "参考分析仅为证据；采信范围、适配状态与拒绝理由由 director-intent.reference_inputs 声明，不自动覆盖人物/服装/场景权威。",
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