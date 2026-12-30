"""成片技术审查：把「实际视频里有什么」抽成可复核证据，替代提示词正则。

产出：
  review/film-review.json   机读事实（时长 / 分辨率 / 音频 / 切点 / 字幕 / 告警）
  review/film-review.md     技术事实与可选人工审查说明
  review/contact-sheet.jpg  可选人工抽帧联系表（不进入 AI 上下文）
  review/subtitles.srt      容器内字幕（若有）

它不判断「演得好不好」；默认只提取实际技术事实，
不允许拿提示词结构检查冒充成片验收。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import os
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))
import runtime_paths  # noqa: E402

SCHEMA = "film-review/v1"
CUE_RE = re.compile(
    r"(?P<start>\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(?P<end>\d{2}:\d{2}:\d{2},\d{3})")
TAG_RE = re.compile(r"<[^>]+>")


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise SystemExit("ERROR: 需要 ffmpeg 在 PATH 中")
    return exe


def ffprobe() -> str:
    exe = shutil.which("ffprobe")
    if not exe:
        raise SystemExit("ERROR: 需要 ffprobe 在 PATH 中")
    return exe


def probe(video: Path) -> dict:
    r = run([ffprobe(), "-v", "error", "-show_format", "-show_streams", "-of", "json", str(video)])
    if r.returncode != 0:
        raise SystemExit(f"ERROR: ffprobe 失败：{(r.stderr or '')[-500:]}")
    doc = json.loads(r.stdout or "{}")
    streams = doc.get("streams") or []
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    subs = [s for s in streams if s.get("codec_type") == "subtitle"]
    rate = str(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate") or "0/1")
    try:
        num, den = rate.split("/")
        fps = float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    return {
        "duration_s": round(float(doc.get("format", {}).get("duration") or 0), 3),
        "size_bytes": int(doc.get("format", {}).get("size") or video.stat().st_size),
        "format": doc.get("format", {}).get("format_name"),
        "video": {
            "codec": video_stream.get("codec_name"),
            "width": video_stream.get("width"),
            "height": video_stream.get("height"),
            "fps": round(fps, 3),
            "frames": int(video_stream.get("nb_frames") or 0) or None,
            "pix_fmt": video_stream.get("pix_fmt"),
        },
        "audio": None if not audio_stream else {
            "codec": audio_stream.get("codec_name"),
            "sample_rate": audio_stream.get("sample_rate"),
            "channels": audio_stream.get("channels"),
        },
        "subtitle_streams": [{
            "codec": s.get("codec_name"),
            "language": (s.get("tags") or {}).get("language"),
            "title": (s.get("tags") or {}).get("title"),
        } for s in subs],
    }


def scene_cuts(video: Path, threshold: float = 0.30) -> list[dict]:
    vf = f"select=gt(scene\\,{threshold:.2f}),showinfo"
    r = run([ffmpeg(), "-v", "info", "-i", str(video), "-an", "-vf", vf, "-f", "null", "-"])
    cuts = []
    for line in (r.stderr or "").splitlines():
        m = re.search(r"pts_time:([0-9.]+)", line)
        if not m:
            continue
        t = round(float(m.group(1)), 3)
        if not cuts or abs(t - cuts[-1]["t"]) > 0.04:
            cuts.append({"t": t})
    return cuts


def make_contact_sheet(video: Path, out: Path, duration: float, count: int = 9) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    span = max(0.25, float(duration or 0) / max(1, count))
    cols = 3
    rows = max(1, (count + cols - 1) // cols)
    vf = (f"fps=1/{span:.4f},scale=360:-2,"
          f"tile={cols}x{rows}:padding=6:margin=6:color=0x111111")
    r = run([ffmpeg(), "-v", "error", "-y", "-i", str(video), "-vf", vf,
             "-frames:v", "1", "-q:v", "3", str(out)])
    if r.returncode != 0 or not out.is_file():
        raise SystemExit(f"ERROR: 联系表生成失败：{(r.stderr or '')[-500:]}")
    return out


def _ffmpeg_error(proc, label):
    raise SystemExit(f"ERROR: {label}生成失败：{(proc.stderr or '')[-500:]}")


def make_frame_sheet(video: Path, out: Path, frame_numbers: list[int], *, scale: int = 360) -> Path:
    """Exact frame-number contact sheet (max 9 cells, 3 columns)."""
    frames = sorted(set(int(n) for n in frame_numbers if int(n) >= 0))[:9]
    if not frames:
        raise ValueError("frame sheet requires at least one frame")
    out.parent.mkdir(parents=True, exist_ok=True)
    cols = 3
    rows = max(1, (len(frames) + cols - 1) // cols)
    expr = "+".join(f"eq(n\\,{n})" for n in frames)
    vf = (f"select='{expr}',scale={scale}:-2,"
          f"tile={cols}x{rows}:padding=6:margin=6:color=0x111111")
    proc = run([ffmpeg(), "-v", "error", "-y", "-i", str(video), "-an", "-vf", vf,
                "-frames:v", "1", "-q:v", "3", str(out)])
    if proc.returncode != 0 or not out.is_file():
        _ffmpeg_error(proc, "定点联系表")
    return out


def make_dense_sheets(video: Path, out_dir: Path, label: str, start: float, end: float,
                      fps_out: float = 4.0, *, duration: float = 0.0) -> list[dict]:
    """Local dense contact sheets (4fps default), max 9 cells per image."""
    start = max(0.0, float(start))
    end = min(float(duration), float(end)) if duration > 0 else float(end)
    if end <= start:
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    step = 9.0 / max(0.1, float(fps_out))
    rows = []
    cursor = start
    index = 1
    while cursor < end - 0.02:
        span = min(step, end - cursor)
        out = out_dir / f"dense-{label}-{index:02d}.jpg"
        vf = (f"fps={fps_out:.3f},scale=360:-2,"
              "tile=3x3:padding=6:margin=6:color=0x111111")
        proc = run([ffmpeg(), "-v", "error", "-y", "-ss", f"{cursor:.4f}",
                    "-t", f"{span:.4f}", "-i", str(video), "-an", "-vf", vf,
                    "-frames:v", "1", "-q:v", "3", str(out)])
        if proc.returncode == 0 and out.is_file():
            rows.append({"file": str(out), "start": round(cursor, 3),
                         "end": round(min(end, cursor + span), 3),
                         "fps": float(fps_out)})
        cursor += span
        index += 1
    return rows


def generation_intent_binding(project: Path, route: str, current: dict) -> dict:
    """Compare the review-time current master intent with the intent recorded
    when the project's completed segments were generated (runner .run_state.json).

    This reuses the existing generation state/provenance instead of adding a
    separate gate: if the master changed after generation, review can only bind
    to the current master, not prove the old video was generated from it.
    """
    state_path = Path(project) / ".run_state.json"
    if not state_path.is_file():
        return {"state": "NOT_RECORDED", "reason": "缺少 .run_state.json 生成状态"}
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"state": "NOT_RECORDED", "reason": f"生成状态无法读取：{exc}"}
    if not isinstance(state, dict):
        return {"state": "NOT_RECORDED", "reason": "生成状态格式无效"}
    completed = [e for e in state.values()
                 if isinstance(e, dict) and e.get("status") == "completed"]
    recorded = []
    for entry in completed:
        prov = entry.get("director_intent")
        if not isinstance(prov, dict):
            continue
        recorded.append({
            "route": prov.get("route"),
            "declared": prov.get("declared"),
            "master_path": prov.get("master_path"),
            "intent_sha256": prov.get("intent_sha256"),
            "intent_dependency_sha256": prov.get("intent_dependency_sha256"),
            "source": prov.get("source"),
        })
    if not recorded:
        return {"state": "NOT_RECORDED",
                "completed_segments": len(completed),
                "reason": "生成时未记录导演意图来源（旧版 Runner 生成）"}
    mismatches = []
    for row in recorded:
        own_diff = row.get("intent_sha256") != current.get("intent_sha256")
        dep_diff = (route == "music" and row.get("intent_dependency_sha256")
                    != current.get("intent_dependency_sha256"))
        if own_diff or dep_diff:
            mismatches.append(row)
    if mismatches:
        return {"state": "MISMATCH",
                "completed_segments": len(completed),
                "recorded": recorded,
                "current_intent_sha256": current.get("intent_sha256"),
                "current_intent_dependency_sha256": current.get("intent_dependency_sha256"),
                "reason": "成片生成后当前母稿导演意图已变化；旧视频不能证明按当前意图生成，"
                          "需按当前母稿重新生成或重新确认生成来源"}
    state_label = "MATCH" if len(recorded) == len(completed) else "PARTIAL"
    return {"state": state_label, "completed_segments": len(completed),
            "recorded": recorded, "current_intent_sha256": current.get("intent_sha256"),
            "current_intent_dependency_sha256": current.get("intent_dependency_sha256")}


def resolve_review_intent(payload: dict, *, route: str | None = None,
                          project: Path | str | None = None) -> tuple[dict, dict]:
    """Validate an intent/resolution payload and optionally bind it to the current master.

    A resolution file is never trusted at face value: its internal fingerprint and
    derived fields are recomputed. With `project`, it must also equal the current
    master's resolved intent, which rejects stale snapshots.
    """
    import director_intent as di
    if not isinstance(payload, dict):
        raise ValueError("导演意图载荷必须是 JSON 对象")
    inner = payload
    source_label = "payload"
    if "director_intent" in payload and payload.get("schema") != di.RESOLUTION_SCHEMA \
            and payload.get("schema") != di.SCHEMA:
        inner = payload.get("director_intent")
        source_label = "embedded"
        if not isinstance(inner, dict):
            raise ValueError("director_intent 字段必须是对象")
    if inner.get("schema") == di.RESOLUTION_SCHEMA:
        intent = di.verify_resolution(inner, expected_route=route)
    elif inner.get("schema") == di.SCHEMA:
        intent = di.resolve_inline(inner, route=route)
    else:
        raise ValueError(f"需要 {di.RESOLUTION_SCHEMA} 或 {di.SCHEMA}")
    if project is not None:
        fresh = di.verify_resolution_fresh(intent, Path(project), route or intent["route"])
        gen = generation_intent_binding(Path(project), route or intent["route"], fresh)
        if gen["state"] == "MISMATCH":
            raise ValueError(gen["reason"])
        binding = {
            "state": "VERIFIED_AGAINST_MASTER",
            "route": fresh["route"],
            "master_path": fresh.get("master_path"),
            "intent_sha256": fresh["intent_sha256"],
            "intent_dependency_sha256": fresh.get("intent_dependency_sha256"),
            "source": source_label,
            "generation_intent": gen,
        }
        return fresh, binding
    binding = {
        "state": "VERIFIED_INTERNAL_ONLY",
        "route": intent["route"],
        "master_path": intent.get("master_path"),
        "intent_sha256": intent["intent_sha256"],
        "freshness": "NOT_CHECKED",
        "source": source_label,
    }
    return intent, binding


def build_visual_evidence(video: Path, out_dir: Path, facts: dict,
                          timeline: dict | None = None) -> dict:
    """Deterministic layered frame extraction from a director timeline.

    Python/FFmpeg only extracts and records arithmetic time differences.
    Whether a time offset hurts the creative goal is always left to the
    independent reviewer; this function never marks a film pass or fail.
    """
    out_dir = out_dir / "visual-evidence"
    out_dir.mkdir(parents=True, exist_ok=True)
    fps = float((facts.get("video") or {}).get("fps") or 24)
    duration = float(facts.get("duration_s") or 0)
    total = max(1, int((facts.get("video") or {}).get("frames") or round(duration * fps)))
    source_frames = list(range(0, total, max(1, int(round(fps)))))
    if (timeline or {}).get("route") != "drama":
        source_frames = source_frames[:200]
    overview = []
    for chunk_at in range(0, len(source_frames), 9):
        chunk = source_frames[chunk_at:chunk_at + 9]
        out = out_dir / f"overview-1fps-{chunk_at // 9 + 1:02d}.jpg"
        make_frame_sheet(video, out, chunk)
        overview.append({"file": str(out), "times": [round(n / fps, 3) for n in chunk]})
    first_last = out_dir / "first-last.jpg"
    make_frame_sheet(video, first_last, [0, total - 1], scale=360)
    points = []
    for item in (timeline or {}).get("points") or []:
        if not isinstance(item, dict):
            continue
        t = item.get("t", item.get("time"))
        if not isinstance(t, (int, float)) or isinstance(t, bool):
            continue
        t = max(0.0, min(max(0.0, duration - 1.0 / fps), float(t)))
        frame = min(total - 1, max(0, int(round(t * fps))))
        safe = re.sub(r"[^A-Za-z0-9_-]+", "_", str(item.get("label") or "point"))[:40]
        out = out_dir / f"point-{len(points) + 1:02d}-{safe}.jpg"
        make_frame_sheet(video, out, [frame])
        row = {"label": item.get("label"), "file": str(out), "requested_t": float(t),
               "frame": frame, "actual_t": round(frame / fps, 6)}
        if isinstance(item.get("source_t"), (int, float)) and not isinstance(item.get("source_t"), bool):
            row["source_t"] = float(item["source_t"])
            row["delta_s"] = round(frame / fps - float(item["source_t"]), 3)
            if isinstance(item.get("source_frame"), int) and item.get("source_fps"):
                row["source_delta_s"] = round(frame / float(item["source_fps"]) - item["source_frame"] / float(item["source_fps"]), 3)
        points.append(row)
    dense = []
    for i, item in enumerate((timeline or {}).get("dense") or [], 1):
        if not isinstance(item, dict):
            continue
        start, end = item.get("start"), item.get("end")
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
            continue
        label = re.sub(r"[^A-Za-z0-9_-]+", "_", str(item.get("label") or i))[:24]
        sheets = make_dense_sheets(video, out_dir, label, float(start), float(end),
                                   float(item.get("fps") or 4.0), duration=duration)
        dense.append({"label": item.get("label"), "requested_start": start,
                      "requested_end": end, "fps": float(item.get("fps") or 4.0),
                      "sheets": sheets})
    route = (timeline or {}).get("route") or (timeline or {}).get("task_type")
    focus = (timeline or {}).get("review_focus") or []
    intent = (timeline or {}).get("director_intent")
    return {
        "schema": "visual-evidence/v1",
        "generated_by": "python+ffmpeg (deterministic frame extraction)",
        "assessment": "not_run",
        "note": "脚本只抽帧并计算时间差；是否影响创作目标由独立评审对照导演意图判断，脚本不自动判艺术不合格",
        "video_fps": fps,
        "video_duration_s": duration,
        "video_frames": total,
        "route": route,
        "review_focus": focus,
        "director_intent": intent,
        "director_intent_sha256": (intent or {}).get("intent_sha256") if isinstance(intent, dict) else None,
        "director_intent_binding": (timeline or {}).get("director_intent_binding"),
        "overview_1fps": overview,
        "first_last": {"file": str(first_last), "first_frame": 0,
                       "last_frame": total - 1,
                       "last_frame_t": round((total - 1) / fps, 6)},
        "timeline_points": points,
        "dense_segments": dense,
    }


def make_subtitle_band(video: Path, out: Path, duration: float, count: int = 9) -> Path:
    """底部字幕带联系表：烧录字幕没有容器流时，导演仍能检查字号/换行/遮挡。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    span = max(0.25, float(duration or 0) / max(1, count))
    vf = (f"fps=1/{span:.4f},crop=iw:ih*0.30:0:ih*0.70,scale=640:-2,"
          f"tile=2x{max(1, (count + 1) // 2)}:padding=4:margin=4:color=0x111111")
    r = run([ffmpeg(), "-v", "error", "-y", "-i", str(video), "-vf", vf,
             "-frames:v", "1", "-q:v", "3", str(out)])
    if r.returncode != 0 or not out.is_file():
        raise SystemExit(f"ERROR: 字幕带生成失败：{(r.stderr or '')[-500:]}")
    return out


def extract_subtitles(video: Path, out: Path) -> Path | None:
    if not out.parent.is_dir():
        out.parent.mkdir(parents=True, exist_ok=True)
    r = run([ffmpeg(), "-v", "error", "-y", "-i", str(video), "-map", "0:s:0", str(out)])
    if r.returncode != 0 or not out.is_file() or out.stat().st_size < 8:
        return None
    return out


def srt_time(value: str) -> float:
    h, m, rest = value.split(":")
    s, ms = rest.split(",")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def visual_width(text: str) -> float:
    """CJK 按 1，拉丁/数字按 0.5；只用于行长和 CPS 告警。"""
    total = 0.0
    for ch in text:
        total += 1.0 if ord(ch) > 0x2E7F else 0.5
    return total


def parse_srt(path: Path) -> dict:
    text = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
    blocks = re.split(r"\n\s*\n", text)
    cues = []
    for block in blocks:
        lines = [x.strip() for x in block.splitlines() if x.strip()]
        if not lines:
            continue
        at = next((i for i, x in enumerate(lines) if CUE_RE.search(x)), None)
        if at is None:
            continue
        m = CUE_RE.search(lines[at])
        body = [TAG_RE.sub("", x).strip() for x in lines[at + 1:] if TAG_RE.sub("", x).strip()]
        if not body:
            continue
        cues.append({
            "start": srt_time(m.group("start")),
            "end": srt_time(m.group("end")),
            "lines": body,
            "text": "\n".join(body),
        })
    return {"cues": cues}


def subtitle_checks(doc: dict, orientation: str) -> tuple[dict, list[str]]:
    cues = doc.get("cues") or []
    warnings: list[str] = []
    line_limit = 20 if orientation == "portrait" else 42
    max_line = 0.0
    max_cps = 0.0
    short = 0
    long = 0
    overlaps = 0
    for i, c in enumerate(cues):
        dur = max(0.0, c["end"] - c["start"])
        for line in c["lines"]:
            max_line = max(max_line, visual_width(line))
            if visual_width(line) > line_limit:
                warnings.append(f"字幕 {i + 1} 行宽 {visual_width(line):.1f} > {line_limit}：{line[:28]}")
        if dur < 0.8:
            short += 1
            warnings.append(f"字幕 {i + 1} 时长 {dur:.2f}s < 0.8s")
        if dur > 7.0:
            long += 1
            warnings.append(f"字幕 {i + 1} 时长 {dur:.2f}s > 7s")
        cps = visual_width(c["text"]) / dur if dur > 0 else 999
        max_cps = max(max_cps, cps)
        if cps > 9.0:
            warnings.append(f"字幕 {i + 1} 阅读速度 {cps:.1f} 字/秒 > 9")
        if i and c["start"] < cues[i - 1]["end"] - 0.01:
            overlaps += 1
            warnings.append(f"字幕 {i} 与 {i + 1} 时间重叠")
    return {
        "cue_count": len(cues),
        "max_line_visual_width": round(max_line, 2),
        "line_limit": line_limit,
        "max_visual_cps": round(max_cps, 2),
        "short_cues": short,
        "long_cues": long,
        "overlaps": overlaps,
        "first_start": cues[0]["start"] if cues else None,
        "last_end": cues[-1]["end"] if cues else None,
    }, warnings


def drama_evidence(targets, cuts, duration):
    """Keep expected events separate from observations and avoid guessing edit offsets."""
    shots = targets["shots"]
    comparisons = []
    if (shots and len({x["scene_id"] for x in shots}) == 1
            and shots[0]["scene_start"] == 0 and shots[-1]["scene_end"] is not None
            and abs(shots[-1]["scene_end"] - duration) <= 0.05
            and len(cuts) == len(shots) - 1
            and all(a["scene_end"] == b["scene_start"] and b["scene_start"] is not None
                    for a, b in zip(shots, shots[1:]))):
        for shot, cut in zip(shots[1:], cuts):
            comparisons.append(dict(shot_id=shot["shot_id"], planned=shot["scene_start"],
                                    detected=cut["t"], delta_s=round(cut["t"] - shot["scene_start"], 4)))
    return dict(expected=targets, cut_candidates_by_order=comparisons,
                verification={k: "NOT_RUN" for k in ("dialogue_text", "speaker_identity",
                              "cue_timing", "unplanned_audio", "prop_continuity", "shot_similarity")})


def drama_checklist(evidence):
    targets = evidence["expected"]
    yield "## 短剧复核（以下为计划，内容未验证）"
    yield "按场内秒数复听句首句尾、空白段、画外归属和提示音。转写需区分带提示与裸听，音高不能证明身份。"
    for actor in targets["cross_job_voices"]:
        yield f"- 跨段对听 {actor['character_id']} {' / '.join(actor['jobs'])}：{', '.join(actor['line_ids'])}"
    for item in targets["dialogue"] + targets["sound_events"]:
        label = (f"{item['line_id']} {item['character_id']} {item['mode']} {item['text']}"
                 if "line_id" in item else f"{item['event_id']} {item['source']} {item['sync']}")
        yield f"- {item['scene_id']} {item['scene_time']} {label}"
    yield "对照参考权责检查新增物件、连线、文字和标记。回切对比构图和表演递进，区分有意复现与冻结。"
    for group in targets["shot_returns"]:
        yield "- 对照 " + " / ".join(group["shot_ids"])
    for cut in evidence["cut_candidates_by_order"]:
        yield f"- {cut['shot_id']} 入镜候选偏差 {cut['delta_s']:+.3f}s（按序匹配，需回看）"


def dance_checklist(review_doc):
    if not isinstance(review_doc, dict):
        return []
    if review_doc.get("status") == "NOT_RUN":
        return ["## 成片与导演设计对账", f"- 未执行：{review_doc.get('reason')}"]
    route = review_doc.get("route") or "dance"
    return [
        "## 成片与导演设计对账（结构证据，不是通过结论）",
        f"- 路线 {route}｜计划时长 {review_doc.get('planned_duration_s')}s / 实际 "
        f"{review_doc.get('actual_duration_s')}s（差 {review_doc.get('duration_delta_s')}s）",
        f"- 声明硬切 {review_doc.get('planned_hard_cut_count', review_doc.get('planned_cut_count'))} 个"
        f" / 软转场或连续边界 {review_doc.get('planned_soft_transition_count', 0)} 个"
        f" / 未声明类型 {review_doc.get('unclassified_boundary_count', 0)} 个"
        f" / 检测候选 {review_doc.get('detected_cut_count')} 个"
        f" / 容差内匹配 {review_doc.get('matched_count')} 个",
        *[f"- 未匹配声明硬切：{c['after']} @ {c['t']}s"
          + (f"（最近候选 {c.get('nearest_detected_t')}s，差 {c.get('nearest_delta_s')}s）"
             if c.get("nearest_detected_t") is not None else "")
          for c in review_doc.get("missing_candidates") or []],
        *[f"- 额外检测候选：{u['t']}s" for u in review_doc.get("unplanned_candidates") or []],
        f"- {review_doc.get('note')}",
        *[f"- 原速跨段回看 {pair['from_job']} → {pair['to_job']}，计划 {pair['planned_t']}s"
          f"（{pair['transition_kind']}）。" for pair in review_doc.get("job_playback", [])],
        *(["- 实看舞句的准备、重音、回收与段尾接续，区分换重和镜头平移。回看远景转侧脸、"
           "遮挡和脚部落地，核对身份、人数与服饰连续；只抽开头的短测未覆盖其余时刻。"]
          if route == "dance" else []),
    ]


def review(video: Path, out_dir: Path, *, expect_subtitles: bool = False,
           threshold: float = 0.30, export_visual_evidence: bool = False,
           timeline: dict | None = None, drama_targets=None,
           dance_project: Path | None = None, director_project: Path | None = None,
           director_route: str | None = None) -> dict:
    video = video.expanduser().resolve()
    if not video.is_file():
        raise SystemExit(f"ERROR: 视频不存在：{video}")
    out_dir = out_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    video_sha256 = _sha_file(video)
    facts = probe(video)
    orientation = ("portrait" if (facts["video"]["height"] or 0) > (facts["video"]["width"] or 0)
                   else "landscape")
    cuts = scene_cuts(video, threshold)
    sheet = make_contact_sheet(video, out_dir / "contact-sheet.jpg", facts["duration_s"], count=9) if export_visual_evidence else None
    band = make_subtitle_band(video, out_dir / "subtitle-band.jpg", facts["duration_s"], count=9) if export_visual_evidence else None
    visual_evidence = (build_visual_evidence(video, out_dir, facts, timeline)
                       if (timeline is not None or export_visual_evidence) else None)
    srt = extract_subtitles(video, out_dir / "subtitles.srt")
    sub_doc = parse_srt(srt) if srt else {"cues": []}
    sub_facts, warnings = subtitle_checks(sub_doc, orientation)
    errors: list[str] = []
    if expect_subtitles and not srt:
        warnings.append("要求字幕，但容器里没有字幕流；若字幕是烧录的，检查 subtitle-band.jpg 的字号/换行/遮挡/出画")
    if not facts["audio"]:
        warnings.append("没有音频流：若成片要求人声/音乐，这是硬缺口")
    if facts["duration_s"] <= 0:
        errors.append("时长为 0")
    if _sha_file(video) != video_sha256:
        raise ValueError("video changed during technical review; discard evidence and retry")
    result = {
        "schema": SCHEMA,
        "video": str(video),
        "video_sha256": video_sha256,
        "evidence_scope": "technical_only",
        "facts": facts,
        "orientation": orientation,
        "scene_cuts": cuts,
        "contact_sheet": str(sheet) if sheet else None,
        "subtitle_band": str(band) if band else None,
        "visual_evidence": visual_evidence,
        "visual_evidence_manifest": str(out_dir / "visual-evidence" / "manifest.json") if visual_evidence else None,
        "visual_verification": "not_run",
        "director_intent": (timeline or {}).get("director_intent"),
        "director_intent_sha256": ((timeline or {}).get("director_intent") or {}).get("intent_sha256")
        if isinstance((timeline or {}).get("director_intent"), dict) else None,
        "director_intent_binding": (timeline or {}).get("director_intent_binding"),
        "subtitles": {
            "stream_present": bool(srt),
            "file": str(srt) if srt else None,
            **sub_facts,
        },
        "warnings": warnings,
        "errors": errors,
        "review_required": [],
        "optional_human_review": [
            "看 contact-sheet.jpg：身份、脸、手、肢体、服装、道具是否漂移",
            "看 subtitle-band.jpg：烧录字幕的字号、换行、遮挡、出画、错别字",
            "按 scene_cuts 回看切点：动作是否断、机位是否跳、越轴是否成立",
            "听音频：人声是否可懂、口型是否对、音乐是否盖人声",
        ],
    }
    if drama_targets:
        result["drama_review"] = drama_evidence(drama_targets, cuts, facts["duration_s"])
    if dance_project is not None or director_project is not None:
        target_project = director_project if director_project is not None else dance_project
        try:
            import director_map
            mapped = director_map.reconcile_film(
                Path(target_project), facts, cuts, route=director_route)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            mapped = {
                "schema": "dance-film-reconciliation/v1", "status": "NOT_RUN",
                "reason": f"导演设计对账不可用：{exc}"}
        result["director_review"] = mapped
        if (mapped.get("route") or director_route or "dance") == "dance":
            result["dance_review"] = mapped
        else:
            result["drama_director_review"] = mapped
    if visual_evidence is not None:
        ev_path = out_dir / "visual-evidence" / "manifest.json"
        ev_path.write_text(json.dumps(visual_evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    receipt = out_dir / "film-review.json"
    runtime_paths.atomic_write_if_changed(
        receipt, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    md = [
        "# 成片审查证据",
        "",
        f"- 视频：`{video}`",
        f"- 视频 SHA256：`{video_sha256}`",
        "- 证据范围：技术检查；视觉未验证。视频字节改变后本回执失效。",
        f"- 时长：{facts['duration_s']}s；{facts['video']['width']}x{facts['video']['height']}；"
        f"{facts['video']['fps']}fps；音频：{'有' if facts['audio'] else '无'}",
        f"- 切点：{len(cuts)} 个" + ("（" + ", ".join(f"{c['t']}s" for c in cuts[:20]) + "）" if cuts else ""),
        f"- 联系表：`{sheet}`",
        f"- 底部字幕带：`{band}`",
        f"- 字幕：{'容器字幕 ' + str(sub_facts['cue_count']) + ' 条' if srt else '无容器字幕'}",
        *([f"- 分层视觉证据：`{out_dir / 'visual-evidence' / 'manifest.json'}`（1fps 概览/时间点/局部密帧/首末帧；仅抽帧，视觉未验证）"] if visual_evidence else []),
        *([f"- 导演意图：strategy={((timeline or {}).get('director_intent') or {}).get('strategy')}；"
           f"意图 SHA256=`{((timeline or {}).get('director_intent') or {}).get('intent_sha256')}`；"
           f"绑定状态={((timeline or {}).get('director_intent_binding') or {}).get('state')}；"
           "成片是否实现该意图由独立评审对照实际画面判断，本文件只提供证据"]
          if isinstance((timeline or {}).get("director_intent"), dict) else []),
        *(["- 已知 review_focus：" + "；".join(str(x) for x in (timeline or {}).get("review_focus") or [])]
          if (timeline or {}).get("review_focus") else []),
        "",
        *(drama_checklist(result["drama_review"]) if drama_targets else []),
        *dance_checklist(result.get("director_review") or result.get("dance_review")),
        "## 可选人工核对（视觉未验证，不要求 AI 读图）",
        "",
        *[f"- {x}" for x in result["optional_human_review"]],
        "",
        "## 机检告警",
        "",
        *([f"- {x}" for x in warnings] or ["- 无"]),
        "",
        "## 硬错误",
        "",
        *([f"- {x}" for x in errors] or ["- 无"]),
        "",
    ]
    (out_dir / "film-review.md").write_text("\n".join(md), encoding="utf-8")
    return result


def _sha_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _seam_frame(video, target, capture):
    mode = capture["mode"]
    if mode == "end":
        args = ["-sseof", "-1", "-i", str(video), "-update", "1"]
    else:
        args = (["-ss", str(capture["seconds"])] if mode == "seconds" else []) + [
            "-i", str(video), "-frames:v", "1", "-update", "1"]
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp.png")
    tmp.unlink(missing_ok=True)
    result = run([ffmpeg(), "-v", "error", "-y", *args, str(tmp)])
    if result.returncode or not tmp.is_file() or not tmp.stat().st_size:
        raise ValueError(f"抽帧失败 {video} {capture}: {result.stderr[-400:]}")
    check = run([ffmpeg(), "-v", "error", "-xerror", "-i", str(tmp),
                 "-map", "0:v:0", "-frames:v", "1", "-f", "null", "-"])
    if check.returncode:
        raise ValueError(f"无法解码抽取帧 {tmp}")
    tmp.replace(target)
    return target


def merged_seam_previews(root, target):
    """Cut contiguous audiovisual evidence from a bound full delivery, never from design seconds."""
    from fractions import Fraction
    import tempfile
    import engine_request_evidence as evidence

    root = Path(root).resolve()
    run_id, manifest, delivery = evidence.run_binding(root, final=True)
    import run_dependencies
    cfg = json.loads((root / "project.json").read_text(encoding="utf-8-sig"))
    master = run_dependencies.verified_delivery(root, cfg, delivery)
    if master is None:
        raise ValueError("合片已变更或交付不完整，无法沿用本次运行的接缝位置")
    dest = root / "review/seams"
    if dest.resolve() != dest or dest in master.parents:
        raise ValueError("接缝预览目录不合法")
    actual = probe(master)
    ids = delivery["selected"]
    if len(ids) < 2 or (target != "all" and target not in ids[1:]):
        raise ValueError("指定有上一段的目标 Job，或 --job all")
    trim = manifest.get("trim")
    if trim:
        if trim.get("mode") != "per_segment" or [s["id"] for s in trim["segments"]] != ids:
            raise ValueError("无法核实实际裁切顺序")
        parts = [(s["trim_frames"], trim["fps"]) for s in trim["segments"]]
    else:
        parts = [(s["delivery_facts"]["frames"], s["delivery_facts"]["fps"]) for s in manifest["segments"]]
    lengths = []
    for count, rate in parts:
        if type(count) is not int or count <= 0 or not rate:
            raise ValueError("缺少交付帧数或帧率")
        try:
            fps = Fraction(str(rate))
        except ZeroDivisionError as exc:
            raise ValueError("交付帧率无效") from exc
        if fps <= 0 or abs(float(fps) - actual["video"]["fps"]) > .001:
            raise ValueError("合片与交付帧率不同，不能推测变速后的接缝")
        lengths.append(count / fps)
    if sum(n for n, _ in parts) != actual["video"]["frames"]:
        raise ValueError("实际合片帧数与交付不符，不能按计划秒数替代")
    results, missing = {}, {}
    dest.mkdir(parents=True, exist_ok=True)
    clock = 0
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        for i, jid in enumerate(ids[1:], 1):
            clock += lengths[i - 1]
            if target not in ("all", jid):
                continue
            before, after = min(1, lengths[i - 1]), min(1, lengths[i])
            clip = Path(tmp) / f"merged-{i:04}.mp4"
            out = dest / clip.name
            proc = run([ffmpeg(), "-v", "error", "-ss", f"{float(clock-before):.9f}", "-i", str(master),
                        "-t", f"{float(before+after):.9f}", "-map", "0:v:0", "-map", "0:a:0?",
                        "-c:v", "libx264", "-c:a", "aac", str(clip)])
            if proc.returncode or not clip.is_file():
                missing[jid] = proc.stderr[-500:] or "未生成接缝预览"
                continue
            facts = probe(clip)
            if not facts["video"]["frames"] or (actual["audio"] and not facts["audio"]):
                missing[jid] = "预览缺画面或丢失合片音轨"
                continue
            os.replace(clip, out)
            results[jid] = {"from": ids[i-1], "to": jid, "file": str(out), "cut_s": float(clock),
                            "clip_cut_s": float(before), "has_audio": bool(facts["audio"])}
    return {"results": results, "unavailable": missing, "run_id": run_id,
            "source_sha256": delivery["sha256"], "visual_verification": "not_run", "audio_review": "not_run"}


def dance_seam_previews(root, target):
    """Play the actual last and first second together, using the Runner's retained frames."""
    import describe_generation as generation
    import director_map
    import tempfile

    root = Path(root).resolve()
    config = json.loads((root / generation.default_config(root)).read_text(encoding="utf-8-sig"))
    scenes = config["scenes"]
    jobs = director_map.build_director_map(root, project=config, route="dance").get("jobs") or []
    if len(jobs) < 2 or [j["job_id"] for j in jobs] != [s["id"] for s in scenes]:
        raise ValueError("需要按分镜顺序构建的相邻舞蹈 Job")
    if target != "all" and target not in [j["job_id"] for j in jobs[1:]]:
        raise ValueError("指定有上一段的目标 Job，或 --job all")
    extend = any(s.get("extend_from") for s in scenes)
    plan = None if extend else generation.package_runner().delivery_trim_plan(config, scenes)
    post = config.get("postprocess") or {}
    if not extend and post.get("trim_to_target") and not plan:
        rows = post.get("segments") or {}
        if any(not rows.get(sc["id"]) or rows[sc["id"]].get("trim_frames") !=
               rows[sc["id"]].get("generation_frames") for sc in scenes):
            raise ValueError("交付帧预算不完整，不能用原始尾帧代替裁切点")
    folder = root / "review/seams"
    if folder.resolve() != folder:
        raise ValueError("接缝预览目录不能重定向")
    results, missing = {}, {}
    for i, (left, right) in enumerate(zip(jobs, jobs[1:])):
        jid = right["job_id"]
        if target not in ("all", jid):
            continue
        try:
            if not re.fullmatch(r"[A-Za-z0-9_-]+", jid):
                raise ValueError("invalid Job ID")
            inputs, spans, rates, filters = [], [], [], []
            for side, job in enumerate((left, right)):
                output = job["output"]
                video = Path(output["file"]).resolve()
                if not video.is_relative_to(root) or not output["output_ok"]:
                    raise ValueError(f"{job['job_id']} 缺少与完成记录一致的分段")
                if not job.get("design_digest") or output["design_digest_at_completion"] != job["design_digest"]:
                    raise ValueError(f"{job['job_id']} 分段与当前设计未绑定或已过期")
                meta = probe(video)["video"]
                fps, count = meta["fps"], meta["frames"]
                if not count or not fps:
                    raise ValueError(f"{job['job_id']} 缺少实测帧数或帧率")
                keep = count
                if plan:
                    budget = plan["segments"][i+side]
                    need = int(budget.get("trim_frames") or 0)
                    if not count or need <= 0 or count < need:
                        raise ValueError(
                            f"{job['job_id']} 实际 {count} 帧不足显式裁切所需 {need} 帧")
                    # Preview the real boundary; explicit trim targets are not
                    # treated as the generation model's exact output contract.
                    keep = min(count, max(1, int(round(need * fps / plan["fps"]))))
                if extend and not side and scenes[i+1].get("extend_from"):
                    import tela_window_plan
                    link = tela_window_plan.extend_plan(scenes, scenes[i+1], 24, "cli")
                    keep = link["source_start"] + link["overlap"]
                    if fps != 24 or not 0 < keep <= count:
                        raise ValueError("实测分段无法覆盖 Extend 交接帧")
                a, b = (0, min(keep, round(fps))) if side else (max(0, keep-round(fps)), keep)
                rates.append(fps)
                inputs.extend(["-i", str(video)])
                spans.append({"job": job["job_id"], "frames": [a, b], "sha256": output["sha256"]})
                filters.append(f"[{side}:v:0]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS[v{side}]")
            if rates[0] != rates[1]:
                raise ValueError("相邻分段的实测帧率不一致")
            folder.mkdir(parents=True, exist_ok=True)
            out = folder / f"{jid}-motion.mp4"
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                clip = Path(tmp) / "preview.mp4"
                graph = ";".join([*filters, "[v0][v1]concat=n=2:v=1:a=0[v]"])
                proc = run([ffmpeg(), "-v", "error", *inputs, "-filter_complex", graph, "-map", "[v]",
                            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", str(clip)])
                if proc.returncode:
                    raise ValueError(proc.stderr[-400:])
                if probe(clip)["video"]["frames"] != sum(b-a for a, b in (s["frames"] for s in spans)):
                    raise ValueError("接缝片帧数不符")
                if any(_sha_file(Path(inputs[1+2*k])) != row["sha256"] for k, row in enumerate(spans)):
                    raise ValueError("抽取过程中源分段改变")
                clip.replace(out)
            results[jid] = {"file": str(out), "sources": spans, "fps": rates[0]}
        except (OSError, ValueError, KeyError, TypeError, SystemExit) as exc:
            missing[jid] = str(exc)
    return {"results": results, "unavailable": missing, "visual_verification": "not_run",
            "note": "无声原速，帧区间左闭右开。连看切点两侧的动力、摄影和停顿，再对母带复核完整舞句。"}


def review_seam(root, jid, record=None, reason=None, record_seam=None, confirm_source=None):
    """Actual source/target frames, not an automatic semantic verdict."""
    root = Path(root).resolve()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", jid):
        raise ValueError("invalid Job ID")
    plan_path = root / "task/drama/drama-plan.json"
    rr_path = root / "reference-resolution.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    rr = json.loads(rr_path.read_text(encoding="utf-8"))
    seg = (rr.get("segments") or {}).get(jid) or {}
    req = seg.get("continuity") or {}
    if not req:
        raise ValueError("Job has no compiled continuity requirement; build current plan first")
    src = req["source_job"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", src):
        raise ValueError("invalid source Job ID")
    state = json.loads((root / ".run_state.json").read_text(encoding="utf-8"))
    def product(job, required):
        item = state.get("scene:" + job) or {}
        path = root / str(item.get("file") or "")
        if item.get("status") == "completed" and path.is_file():
            return path
        if required:
            raise ValueError(f"source {job} has no completed output")
        return None
    source, target = product(src, True), product(jid, False)
    folder = root / "review/seams"
    folder.mkdir(parents=True, exist_ok=True)
    receipt = folder / f"{jid}.json"
    identity = {"schema": "film-seam/v1", "source_job": src, "target_job": jid,
                "source_sha256": _sha_file(source), "plan_sha256": _sha_file(plan_path),
                "reference_resolution_sha256": _sha_file(rr_path)}
    target_hash = _sha_file(target) if target else None
    previous = json.loads(receipt.read_text(encoding="utf-8")) if receipt.is_file() else {}
    current = all(previous.get(k) == v for k, v in identity.items())
    def valid_frames(rows):
        if not rows:
            return False
        for row in rows:
            path = (root / row["file"]).resolve()
            path.relative_to(folder.resolve())
            if not path.is_file() or _sha_file(path) != row["sha256"]:
                return False
        return True
    if record or record_seam or confirm_source:
        if not current or not valid_frames(previous.get("source_frames")):
            raise ValueError("evidence missing or stale: regenerate and inspect frames before recording")
        if not str(reason or "").strip():
            raise ValueError("record the actual observed state and reason")
        if record:
            previous.update(source_verdict=record, source_review_reason=reason)
            if record == "repair":
                previous.update(seam_verdict="not_run", user_source_confirmation=None)
        if confirm_source:
            if req.get("user_source_confirmation_required") is not True:
                raise ValueError("this Job has no explicit user confirmation requirement")
            if confirm_source != identity["source_sha256"]:
                raise ValueError("confirmed source SHA256 does not match current video")
            previous["user_source_confirmation"] = {"status": "confirmed",
                "source_sha256": confirm_source, "reason": reason}
        if record_seam:
            if not target or previous.get("target_sha256") != target_hash or not valid_frames(previous.get("target_frames")):
                raise ValueError("target evidence missing or stale: regenerate and inspect both sides")
            previous.update(seam_verdict=record_seam, seam_review_reason=reason)
        result = previous
    else:
        captures = []
        for ref in seg.get("references") or []:
            cap = ref.get("capture")
            if ref.get("source_job") == src and cap:
                candidates = ([{"mode": "seconds", "seconds": t} for t in cap.get("points", [])]
                              if cap.get("mode") == "timeline_grid" else [cap])
                for candidate in candidates:
                    if candidate not in captures and len(captures) < 9:
                        captures.append(candidate)
        if {"mode": "end"} not in captures and len(captures) < 9:
            captures.append({"mode": "end"})
        def frames(video, captures, prefix):
            rows = []
            for n, cap in enumerate(captures):
                path = _seam_frame(video, folder / f"{jid}-{prefix}-{n}.png", cap)
                rows.append({"file": path.relative_to(root).as_posix(), "sha256": _sha_file(path), "capture": cap})
            return rows
        # Preserve a valid source verdict only if the actual evidence bytes remain identical.
        source_rows = frames(source, captures, "source")
        target_rows = frames(target, [{"mode": "start"}], "target") if target else []
        preserve_source = current and previous.get("source_frames") == source_rows
        preserve_seam = preserve_source and previous.get("target_sha256") == target_hash and previous.get("target_frames") == target_rows
        from drama_state import project_handoffs
        projected = project_handoffs(plan)
        jobs = {j["job_id"]: j for scene in projected["scenes"] for j in scene["jobs"]}
        result = {**identity, "target_sha256": target_hash, "requirement": req,
                  "expected_source_end": jobs[src]["handoff_out"],
                  "expected_target_start": jobs[jid]["handoff_in"],
                  "source_frames": source_rows, "target_frames": target_rows,
                  "source_verdict": previous.get("source_verdict", "not_run") if preserve_source else "not_run",
                  "source_review_reason": previous.get("source_review_reason") if preserve_source else None,
                  "user_source_confirmation": previous.get("user_source_confirmation") if preserve_source else None,
                  "seam_verdict": previous.get("seam_verdict", "not_run") if preserve_seam else "not_run",
                  "seam_review_reason": previous.get("seam_review_reason") if preserve_seam else None,
                  "note": "Inspect frames against expected world state. New angle may differ in screen coordinates. Evidence is not a semantic pass; unseen state remains uncertain."}
    if (_sha_file(source) != identity["source_sha256"]
            or _sha_file(plan_path) != identity["plan_sha256"]
            or _sha_file(rr_path) != identity["reference_resolution_sha256"]
            or (target and _sha_file(target) != target_hash)):
        raise ValueError("source, target or design changed during seam review; evidence is stale")
    runtime_paths.atomic_write_if_changed(
        receipt, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "verify":
        ap = argparse.ArgumentParser(description="核对技术回执与当前视频字节，不执行视觉审核")
        ap.add_argument("video")
        ap.add_argument("--receipt", default="review/film-review.json")
        a = ap.parse_args(argv[1:])
        try:
            receipt = json.loads(Path(a.receipt).read_text(encoding="utf-8"))
            expected = receipt.get("video_sha256")
            if receipt.get("schema") != SCHEMA or not expected:
                raise ValueError("missing current-format video evidence")
            actual = _sha_file(Path(a.video))
        except (OSError, ValueError, AttributeError) as exc:
            print(json.dumps({"status": "NOT_RUN", "reason": str(exc)}))
            return 3
        current = actual == expected
        print(json.dumps({"status": "CURRENT" if current else "STALE",
                          "video_sha256": actual, "receipt_sha256": expected,
                          "scope": "technical_only", "visual_verification": "not_run"}))
        return 0 if current else 1
    if argv and argv[0] == "seam":
        ap = argparse.ArgumentParser(description="实际 Job 接缝证据和人工/AI 观察结论")
        ap.add_argument("--project", required=True)
        ap.add_argument("--job", required=True, help="target Job ID")
        ap.add_argument("--route", choices=("dance", "drama", "motion_transfer"), default="drama",
                        help="dance 按交付裁切点生成相邻分段原速预览，不登记评审结论")
        ap.add_argument("--merged", action="store_true", help="按本次完整交付帧数截取合片接缝，保留声音，不签发结论")
        group = ap.add_mutually_exclusive_group()
        group.add_argument("--record-source", choices=("accepted", "repair"))
        group.add_argument("--record-seam", choices=("accepted", "repair"))
        group.add_argument("--confirm-source", metavar="SOURCE_SHA256",
                           help="仅记录用户真实明确确认，不是 AI 视觉通过；必须匹配当前源视频哈希")
        ap.add_argument("--reason")
        a = ap.parse_args(argv[1:])
        try:
            if a.merged or a.route in ("dance", "motion_transfer"):
                if a.record_source or a.record_seam or a.confirm_source or a.reason:
                    raise ValueError("接缝预览不签发结论")
                preview = merged_seam_previews if a.merged or a.route == "motion_transfer" else dance_seam_previews
                result = preview(a.project, a.job)
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 2 if result["unavailable"] else 0
            if a.job == "all":
                if a.record_source or a.record_seam or a.confirm_source:
                    raise ValueError("record a verdict for one reviewed Job at a time")
                rr = json.loads((Path(a.project) / "reference-resolution.json").read_text(encoding="utf-8"))
                results, missing = {}, {}
                for jid, segment in (rr.get("segments") or {}).items():
                    if segment.get("continuity"):
                        try:
                            results[jid] = review_seam(a.project, jid)
                        except (OSError, ValueError, KeyError, TypeError) as exc:
                            missing[jid] = str(exc)
                print(json.dumps({"results": results, "unavailable": missing,
                                  "note": "Only evidence; never an automatic film pass"}, ensure_ascii=False, indent=2))
                return 2 if missing else 0
            print(json.dumps(review_seam(a.project, a.job, a.record_source, a.reason, a.record_seam, a.confirm_source), ensure_ascii=False, indent=2))
            return 0
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"SEAM REVIEW: {exc}", file=sys.stderr)
            return 2
    ap = argparse.ArgumentParser(description="成片技术审查证据包（不是提示词检查）")
    ap.add_argument("video")
    ap.add_argument("--out", default="review")
    ap.add_argument("--expect-subtitles", action="store_true")
    ap.add_argument("--threshold", type=float, default=0.30)
    ap.add_argument("--export-visual-evidence", action="store_true", help="可选人工查看用截图；不要求 AI 识图")
    ap.add_argument("--timeline", help="导演审片时间轴 JSON：points 定点、dense 局部 4fps 段、review_focus")
    ap.add_argument("--director-intent", help="导演意图解析 JSON（director-intent-resolution/v1 或 director-intent/v1）；校验指纹并合并 review_focus")
    ap.add_argument("--project", type=Path, help="项目根：按当前母稿解析并核对最新导演意图指纹（最终验收必须带）")
    ap.add_argument("--route", choices=("dance", "drama", "motion_transfer", "galgame"), help="业务路线；与 --project 配合绑定母稿")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    timeline = None
    if a.timeline:
        try:
            timeline = json.loads(Path(a.timeline).read_text(encoding="utf-8-sig"))
            if not isinstance(timeline, dict):
                raise ValueError("时间轴顶层必须是对象")
        except (OSError, ValueError) as exc:
            raise SystemExit(f"ERROR: 时间轴不可读：{exc}")
    try:
        import director_intent as di
        route = a.route or ((timeline or {}).get("route") or (timeline or {}).get("task_type"))
        intent = None
        binding = None
        if isinstance(timeline, dict) and timeline.get("director_intent") is not None:
            intent, binding = resolve_review_intent(timeline["director_intent"], route=route)
            old_sha = timeline.get("director_intent_sha256")
            if old_sha and old_sha != intent["intent_sha256"]:
                raise ValueError("时间轴 director_intent_sha256 与内嵌 intent 指纹不一致")
            route = route or intent["route"]
        if a.director_intent:
            doc = json.loads(Path(a.director_intent).read_text(encoding="utf-8-sig"))
            doc_intent, doc_binding = resolve_review_intent(doc, route=route)
            if intent is not None and intent["intent_sha256"] != doc_intent["intent_sha256"]:
                raise ValueError("时间轴中的 director_intent 与 --director-intent 不一致")
            intent, binding = doc_intent, doc_binding
            route = route or intent["route"]
        if a.project:
            if not route:
                raise ValueError("--project 需要 --route，或由时间轴/intent 提供业务路线")
            fresh = di.resolve_for_project(a.project, route)
            if intent is not None and (
                    intent["intent_sha256"] != fresh["intent_sha256"]
                    or (route == "music" and intent.get("intent_dependency_sha256")
                        != fresh.get("intent_dependency_sha256"))):
                raise ValueError(
                    "导演意图解析结果已过期或与当前母稿不一致："
                    f"解析={intent['intent_sha256']} 当前母稿={fresh['intent_sha256']}；请重新解析最新母稿")
            gen = generation_intent_binding(Path(a.project), route, fresh)
            if gen["state"] == "MISMATCH":
                raise ValueError(gen["reason"])
            intent = fresh
            binding = {
                "state": "VERIFIED_AGAINST_MASTER",
                "route": fresh["route"],
                "master_path": fresh.get("master_path"),
                "intent_sha256": fresh["intent_sha256"],
                "intent_dependency_sha256": fresh.get("intent_dependency_sha256"),
                "source": "master",
                "generation_intent": gen,
            }
        if intent is not None:
            timeline = dict(timeline or {})
            timeline["director_intent"] = intent
            timeline["director_intent_sha256"] = intent["intent_sha256"]
            timeline["director_intent_binding"] = binding
            timeline["route"] = route or intent.get("route")
            focus = list(intent.get("review_focus") or [])
            timeline["review_focus"] = list(dict.fromkeys([*focus, *(timeline.get("review_focus") or [])]))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"ERROR: 导演意图校验失败：{exc}")
    targets = None
    if a.project and route == "drama":
        from drama_timeline import project_review_targets
        targets = project_review_targets(Path(a.project))
        timeline = dict(timeline or {}, route="drama")
    result = review(Path(a.video), Path(a.out), drama_targets=targets,
                    expect_subtitles=a.expect_subtitles, threshold=a.threshold,
                    export_visual_evidence=a.export_visual_evidence, timeline=timeline,
                    director_project=Path(a.project) if a.project and route in ("dance", "drama") else None,
                    director_route=route if a.project and route in ("dance", "drama") else None)
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"FILM REVIEW: {result['facts']['duration_s']}s, "
              f"{len(result['scene_cuts'])} cuts, "
              f"{result['subtitles']['cue_count']} cues, "
              f"{len(result['warnings'])} warning(s), {len(result['errors'])} error(s)")
        print(f"证据目录：{Path(a.out).resolve()}")
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
