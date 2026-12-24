#!/usr/bin/env python3
"""Offline dialogue-audio completeness audit for drama projects.

Checks two independent things:
1. final video transcript against the plan's expected dialogue lines (local Whisper;
   never downloads a model or calls an online service);
2. speech energy at internal Job boundaries (catches tail trims that slice a line).

Exit code: 0 = VERIFIED, 1 = FAILED, 2 = NOT_RUN (missing local ASR/dependency).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
import wave
from difflib import SequenceMatcher
from pathlib import Path

SCHEMA = "dialogue-audio-audit/v1"
SAMPLE_RATE = 16000
TAIL_ACTIVE_DB = -38.0
RELATIVE_ACTIVE_DB = 10.0


def _punct_free(text: str) -> str:
    return "".join(ch for ch in str(text or "") if ch.isalnum())


def _tokens(text: str) -> list[str]:
    raw = _punct_free(text)
    if not raw:
        return []
    try:
        from pypinyin import lazy_pinyin  # type: ignore
        out: list[str] = []
        for ch in raw:
            if "\u4e00" <= ch <= "\u9fff":
                syl = lazy_pinyin(ch)
                out.append((syl[0] if syl else ch).lower())
            else:
                out.append(ch.lower())
        return out
    except Exception:
        return [ch.lower() for ch in raw]


def match_line(expected: str, transcript: str) -> dict:
    """Fuzzy-match an expected line inside a job transcript.

    Homophones pass via pinyin, but the final syllable must still be present so
    a line cut before its last word cannot hide behind a high whole-line score.
    """
    exp = _tokens(expected)
    heard = _tokens(transcript)
    if not exp:
        return {"status": "FAIL", "reason": "EMPTY_EXPECTED_LINE", "score": 0.0,
                "final_syllable_present": False, "heard": ""}
    if not heard:
        return {"status": "FAIL", "reason": "NO_TRANSCRIPT", "score": 0.0,
                "final_syllable_present": False, "heard": ""}
    best = (0.0, 0, 0)
    min_len = max(1, len(exp) - 3)
    max_len = min(len(heard), len(exp) + 3)
    for size in range(min_len, max_len + 1):
        for start in range(0, len(heard) - size + 1):
            window = heard[start:start + size]
            score = SequenceMatcher(None, exp, window, autojunk=False).ratio()
            final_bonus = 0.04 if window and window[-1] == exp[-1] else 0.0
            if score + final_bonus > best[0]:
                best = (score + final_bonus, start, start + size)
    score, start, stop = best
    window = heard[start:stop]
    final_ok = bool(window) and window[-1] == exp[-1]
    if not final_ok:
        status, reason = "FAIL", "LAST_SYLLABLE_MISSING"
    elif score < 0.72:
        status, reason = "FAIL", "TRANSCRIPT_MISMATCH"
    else:
        status, reason = "PASS", ""
    return {
        "status": status,
        "reason": reason,
        "score": round(min(1.0, score), 3),
        "final_syllable_present": final_ok,
        "heard": "".join(window),
    }


def _db(samples: list[int]) -> float:
    if not samples:
        return -120.0
    rms = math.sqrt(sum(float(v) * v for v in samples) / len(samples)) / 32768.0
    return 20 * math.log10(rms + 1e-9)


def boundary_activity(samples: list[int], sr: int, time_s: float) -> dict:
    hop = max(1, int(sr * 0.05))
    levels = [_db(samples[i:i + hop]) for i in range(0, len(samples) - hop + 1, hop)]
    baseline = statistics.median(levels) if levels else -120.0
    cut = min(len(samples), max(0, int(round(time_s * sr))))
    tail = samples[max(0, cut - int(sr * 0.15)):cut]
    head = samples[cut:min(len(samples), cut + int(sr * 0.10))]
    tail_db, head_db = _db(tail), _db(head)
    active = (
        tail_db > TAIL_ACTIVE_DB
        and tail_db > baseline + RELATIVE_ACTIVE_DB
        and tail_db > head_db + 6.0
    )
    return {
        "time_s": round(time_s, 3),
        "tail_db": round(tail_db, 2),
        "head_db": round(head_db, 2),
        "baseline_db": round(baseline, 2),
        "status": "FAIL" if active else "PASS",
        "reason": "BOUNDARY_SPEECH_CUT" if active else "",
    }


def _extract_wav(video: Path) -> tuple[list[int], int]:
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1",
         "-ar", str(SAMPLE_RATE), "-f", "s16le", "-"],
        capture_output=True,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError("ffmpeg audio extraction failed: " + proc.stderr.decode("utf-8", "ignore")[-400:])
    import array
    samples = array.array("h")
    samples.frombytes(proc.stdout[: len(proc.stdout) // 2 * 2])
    if sys.byteorder == "big":
        samples.byteswap()
    return list(samples), SAMPLE_RATE


def _load_local_whisper(model_name: str):
    cache = Path(os.environ.get("WHISPER_CACHE", Path.home() / ".cache" / "whisper"))
    model_path = cache / f"{model_name}.pt"
    if not model_path.is_file():
        return None
    import whisper  # type: ignore
    return whisper.load_model(str(model_path), device="cpu")


def _transcribe_samples(model, samples: list[int], sr: int) -> str:
    import numpy as np
    audio = np.asarray(samples, dtype=np.float32) / 32768.0
    if sr != SAMPLE_RATE:
        raise RuntimeError("unexpected sample rate")
    result = model.transcribe(
        audio, language="zh", fp16=False, condition_on_previous_text=False,
        verbose=False,
    )
    return str(result.get("text") or "").strip()


def _plan_lines(plan: dict) -> list[dict]:
    lines = {line["line_id"]: line for line in plan.get("dialogue_lines", [])}
    out = []
    for scene in plan.get("scenes", []):
        for ev in (scene.get("scene_timeline") or {}).get("dialogue_events", []):
            line = lines.get(ev.get("line_id")) or {}
            out.append({
                "line_id": ev.get("line_id"),
                "character_id": ev.get("character_id") or line.get("character_id"),
                "text": line.get("text") or ev.get("text") or "",
                "start": float(ev.get("start", 0.0)),
                "end": float(ev.get("end", 0.0)),
            })
    out.sort(key=lambda row: row["start"])
    return out


def _plan_boundaries(plan: dict, duration_s: float) -> list[float]:
    ranges = []
    for scene in plan.get("scenes", []):
        ranges.extend(j.get("scene_time_range") or [] for j in scene.get("jobs", []))
    boundaries = sorted({float(r[1]) for r in ranges if len(r) == 2})
    return [t for t in boundaries if 0.0 < t < duration_s - 0.05]


def audit(root: Path, video: Path, model_name: str, boundaries: list[float] | None) -> dict:
    plan_path = root / "task" / "drama" / "drama-plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    samples, sr = _extract_wav(video)
    duration_s = len(samples) / sr
    bounds = boundaries if boundaries is not None else _plan_boundaries(plan, duration_s)
    sha = hashlib.sha256(video.read_bytes()).hexdigest()
    line_rows = _plan_lines(plan)

    report = {
        "schema": SCHEMA,
        "video": str(video),
        "video_sha256": sha,
        "duration_s": round(duration_s, 3),
        "asr": {"engine": "local_whisper", "model": model_name, "offline": True},
        "boundaries": [round(t, 3) for t in bounds],
        "boundary_checks": [],
        "dialogue_lines": [],
        "summary": {},
    }

    for t in bounds:
        report["boundary_checks"].append(boundary_activity(samples, sr, t))

    model = _load_local_whisper(model_name)
    if model is None:
        report["summary"] = {
            "dialogue_text": "NOT_RUN",
            "boundary_integrity": (
                "FAIL" if any(r["status"] == "FAIL" for r in report["boundary_checks"]) else "PASS"
            ),
            "DIALOGUE_AUDIO_COMPLETENESS": "NOT_RUN",
            "reason": f"local Whisper model {model_name}.pt not found; no download attempted",
        }
        return report

    job_ranges = []
    job_ids = []
    for scene in plan.get("scenes", []):
        for job in scene.get("jobs", []):
            rng = job.get("scene_time_range") or []
            if len(rng) == 2:
                job_ranges.append((float(rng[0]), float(rng[1])))
                job_ids.append(job.get("job_id"))
    # Audit uses the actual video boundaries supplied/planned; pair them in order.
    if len(bounds) == 0:
        bounds = [duration_s]
    boundaries_full = [0.0] + list(bounds) + [duration_s]
    for idx, line in enumerate(line_rows):
        mid = (line["start"] + line["end"]) / 2.0
        job_idx = 0
        for j, (a, b) in enumerate(job_ranges):
            if a <= mid <= b:
                job_idx = j
                break
        line["job_idx"] = job_idx
    transcript_by_job = {}
    unique_jobs = sorted({line["job_idx"] for line in line_rows})
    for j in unique_jobs:
        if j + 1 >= len(boundaries_full):
            continue
        a, b = boundaries_full[j], boundaries_full[j + 1]
        if b <= a:
            continue
        transcript_by_job[j] = _transcribe_samples(
            model, samples[int(a * sr):int(b * sr)], sr
        )
    for line in line_rows:
        heard = transcript_by_job.get(line["job_idx"], "")
        match = match_line(line["text"], heard)
        report["dialogue_lines"].append({
            "line_id": line["line_id"],
            "character_id": line["character_id"],
            "text": line["text"],
            "job_id": job_ids[line["job_idx"]] if line["job_idx"] < len(job_ids) else None,
            "status": match["status"],
            "reason": match["reason"],
            "match_score": match["score"],
            "final_syllable_present": match["final_syllable_present"],
            "heard": match["heard"],
            "job_transcript": heard,
        })

    failed_lines = [r["line_id"] for r in report["dialogue_lines"] if r["status"] != "PASS"]
    failed_bounds = [r["time_s"] for r in report["boundary_checks"] if r["status"] != "PASS"]
    ok = not failed_lines and not failed_bounds
    report["summary"] = {
        "dialogue_text": "PASS" if not failed_lines else "FAIL",
        "boundary_integrity": "PASS" if not failed_bounds else "FAIL",
        "DIALOGUE_AUDIO_COMPLETENESS": "VERIFIED" if ok else "FAILED",
        "checked_lines": len(report["dialogue_lines"]),
        "failed_lines": failed_lines,
        "failed_boundaries_s": failed_bounds,
    }
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", help="drama project root")
    ap.add_argument("--video", default="output/merged.mp4")
    ap.add_argument("--model", default="small", help="local whisper model name (cache only)")
    ap.add_argument("--boundaries", default="", help="comma-separated actual Job boundaries in seconds")
    ap.add_argument("--out", default="review/dialogue-audio-audit.json")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    video = Path(args.video)
    if not video.is_absolute():
        video = root / video
    boundaries = None
    if args.boundaries.strip():
        boundaries = [float(x) for x in args.boundaries.split(",") if x.strip()]
    report = audit(root, video, args.model, boundaries)
    out = Path(args.out)
    if not out.is_absolute():
        out = root / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = report["summary"]
    print(json.dumps(summary, ensure_ascii=False))
    print(f"wrote {out}")
    status = summary.get("DIALOGUE_AUDIO_COMPLETENESS")
    return 0 if status == "VERIFIED" else (2 if status == "NOT_RUN" else 1)


if __name__ == "__main__":
    sys.exit(main())