#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Job-level audio alignment and local visual retiming (standard library only).

The H3 Job keeps its raw video.  This module compares the H3 native audio with
the original music slice for that Job, builds a constrained monotone time map,
and renders a calibrated copy whose duration matches the target music span.

It is a media-processing helper, not a director and not a second time system:
  - design time comes from the existing music slice / cut manifest;
  - generation facts come from probing the real H3 media;
  - the mapping is only applied when audio alignment is confident and speeds
    stay inside the configured safety range.  Otherwise the raw video is kept.
"""
from __future__ import annotations

import array
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_SAMPLE_RATE = 16000
DEFAULT_HOP_SECONDS = 0.02
DEFAULT_FRAME_SECONDS = 0.032
DEFAULT_MIN_CONFIDENCE = 0.55
DEFAULT_MIN_SPEED = 0.75
DEFAULT_MAX_SPEED = 1.15
DEFAULT_REVIEW_MIN_SPEED = 0.85
DEFAULT_KNOT_SECONDS = 0.20


def _run(cmd, *, timeout=300):
    proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace")[-800:]
        raise RuntimeError(f"command failed ({cmd[0]}): {err}")
    return proc.stdout


def _ffmpeg():
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found")
    return exe


def _ffprobe():
    exe = shutil.which("ffprobe")
    if not exe:
        raise RuntimeError("ffprobe not found")
    return exe


def probe_video(path) -> dict:
    """Return duration/fps/frame count from the real media stream."""
    out = _run([_ffprobe(), "-v", "error", "-show_entries",
                "stream=codec_type,start_time,r_frame_rate,avg_frame_rate,nb_frames,duration:format=duration",
                "-of", "json", str(path)])
    doc = json.loads(out.decode("utf-8", "replace"))
    streams = doc.get("streams") or []
    st = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    if not st:
        raise RuntimeError(f"no video stream: {path}")
    fps = 0.0
    for key in ("avg_frame_rate", "r_frame_rate"):
        raw = str(st.get(key) or "")
        if "/" in raw:
            num, den = raw.split("/", 1)
            try:
                if float(den) > 0:
                    fps = float(num) / float(den)
                    if fps > 0:
                        break
            except ValueError:
                pass
    duration = 0.0
    for raw in (st.get("duration"),):
        try:
            value = float(raw)
            if value > 0:
                duration = value
                break
        except (TypeError, ValueError):
            pass
    frames = None
    raw_frames = st.get("nb_frames")
    if str(raw_frames or "").isdigit():
        frames = int(raw_frames)
    if (frames is None or frames <= 0) and fps > 0 and duration > 0:
        frames = int(round(duration * fps))
    if not duration and frames and fps:
        duration = frames / fps
    return {"duration": duration, "fps": fps, "frames": frames,
            "video_start": _finite_number(st.get("start_time")),
            "audio_start": _finite_number(audio.get("start_time")),
            "audio_duration": _finite_number(audio.get("duration")),
            "width": st.get("width"), "height": st.get("height")}


def probe_audio_duration(path) -> float:
    out = _run([_ffprobe(), "-v", "error", "-select_streams", "a:0",
                "-show_entries", "stream=duration:format=duration", "-of", "json", str(path)])
    doc = json.loads(out.decode("utf-8", "replace"))
    streams = doc.get("streams") or []
    if not streams:
        raise RuntimeError(f"no audio stream: {path}")
    for raw in (streams[0].get("duration"), (doc.get("format") or {}).get("duration")):
        try:
            value = float(raw)
            if value > 0:
                return value
        except (TypeError, ValueError):
            pass
    return 0.0


def read_pcm_mono(path, sr=DEFAULT_SAMPLE_RATE) -> list[float]:
    """Decode any media file to mono float samples with ffmpeg; no third-party deps."""
    raw = _run([_ffmpeg(), "-v", "error", "-i", str(path), "-vn", "-ac", "1",
                "-ar", str(sr), "-f", "s16le", "pipe:1"])
    pcm = array.array("h")
    pcm.frombytes(raw[: len(raw) - (len(raw) % 2)])
    if sys.byteorder != "little":
        pcm.byteswap()
    return [v / 32768.0 for v in pcm]


def _fft(re, im):
    """In-place radix-2 FFT for a power-of-two frame."""
    n = len(re)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            re[i], re[j] = re[j], re[i]
            im[i], im[j] = im[j], im[i]
    length = 2
    while length <= n:
        ang = -2.0 * math.pi / length
        wlen_re, wlen_im = math.cos(ang), math.sin(ang)
        half = length >> 1
        for start in range(0, n, length):
            wr, wi = 1.0, 0.0
            for k in range(half):
                u_re, u_im = re[start + k], im[start + k]
                v_re = re[start + k + half] * wr - im[start + k + half] * wi
                v_im = re[start + k + half] * wi + im[start + k + half] * wr
                re[start + k], im[start + k] = u_re + v_re, u_im + v_im
                re[start + k + half], im[start + k + half] = u_re - v_re, u_im - v_im
                wr, wi = wr * wlen_re - wi * wlen_im, wr * wlen_im + wi * wlen_re
        length <<= 1


def onset_envelope(samples, sr=DEFAULT_SAMPLE_RATE,
                   hop_seconds=DEFAULT_HOP_SECONDS,
                   frame_seconds=DEFAULT_FRAME_SECONDS) -> list[float]:
    """Spectral-flux onset strength from multi-band log magnitude.

    The envelope is z-normalised so DTW compares rhythm shape, not loudness.
    """
    frame = 1 << max(7, int(round(frame_seconds * sr))).bit_length() - 1
    frame = max(256, min(2048, frame))
    hop = max(1, int(round(hop_seconds * sr)))
    if len(samples) < frame:
        return []
    window = [0.5 - 0.5 * math.cos(2.0 * math.pi * i / (frame - 1)) for i in range(frame)]
    # 10 bands across the audible lower/mid spectrum (bins 2..frame/2).
    edges = [2, 3, 4, 6, 8, 12, 18, 28, 44, 70, max(80, frame // 2)]
    bands = len(edges) - 1
    prev = None
    strengths = []
    pos = 0
    while pos + frame <= len(samples):
        re = [samples[pos + i] * window[i] for i in range(frame)]
        im = [0.0] * frame
        _fft(re, im)
        cur = []
        for b in range(bands):
            lo, hi = edges[b], min(edges[b + 1], frame // 2)
            acc = 0.0
            for k in range(lo, max(lo + 1, hi)):
                mag = math.hypot(re[k], im[k])
                acc += mag
            cur.append(math.log1p(acc / max(1, hi - lo)))
        if prev is None:
            strengths.append(0.0)
        else:
            flux = 0.0
            for b in range(bands):
                delta = cur[b] - prev[b]
                if delta > 0:
                    flux += delta
            strengths.append(flux)
        prev = cur
        pos += hop
    if not strengths:
        return []
    mean = sum(strengths) / len(strengths)
    var = sum((x - mean) ** 2 for x in strengths) / max(1, len(strengths) - 1)
    std = math.sqrt(var)
    if std <= 1e-9:
        return [0.0] * len(strengths)
    return [(x - mean) / std for x in strengths]


def _pearson(a, b):
    n = min(len(a), len(b))
    if n < 3:
        return 0.0
    ma, mb = sum(a[:n]) / n, sum(b[:n]) / n
    num = sum((a[i] - ma) * (b[i] - mb) for i in range(n))
    da = math.sqrt(sum((a[i] - ma) ** 2 for i in range(n)))
    db = math.sqrt(sum((b[i] - mb) ** 2 for i in range(n)))
    if da <= 1e-9 or db <= 1e-9:
        return 0.0
    return max(-1.0, min(1.0, num / (da * db)))


def _local_peaks(series, max_count=64):
    if len(series) < 3:
        return []
    mean = sum(series) / len(series)
    var = sum((x - mean) ** 2 for x in series) / max(1, len(series) - 1)
    threshold = mean + 0.35 * math.sqrt(var)
    peaks = []
    for i in range(1, len(series) - 1):
        if series[i] >= threshold and series[i] >= series[i - 1] and series[i] > series[i + 1]:
            peaks.append(i)
    if len(peaks) > max_count:
        peaks = sorted(sorted(peaks, key=lambda i: series[i], reverse=True)[:max_count])
    return peaks


def _finite_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _finite_series(series):
    return all(_finite_number(value) is not None for value in series)


def dtw_align_onsets(ref, src, fs=1.0 / DEFAULT_HOP_SECONDS,
                     max_band_ratio=0.22) -> dict:
    """Constrained DTW over onset envelopes; returns monotone path and confidence."""
    n, m = len(ref), len(src)
    fs = _finite_number(fs)
    max_band_ratio = _finite_number(max_band_ratio)
    if fs is None or fs <= 0 or max_band_ratio is None or max_band_ratio <= 0:
        raise ValueError("invalid DTW parameters")
    if n < 4 or m < 4:
        return {"path": [], "confidence": 0.0, "matched_events": 0,
                "reference_peaks": 0, "source_peaks": 0}
    if not _finite_series(ref) or not _finite_series(src):
        raise ValueError("onset envelope contains non-finite values")
    ref = [float(x) for x in ref]
    src = [float(x) for x in src]
    # Independent global lag search. Score full signals, including unmatched edges.
    # A repeating pulse train can have another convincing sync one beat away.
    limit = min(int(fs * 1.5), max(1, int(max(n, m) * max_band_ratio)))
    norm = math.sqrt(sum(v*v for v in ref) * sum(v*v for v in src))
    scores = []
    for lag in range(-limit, limit + 1):
        score = sum(ref[i]*src[i+lag] for i in range(max(0, -lag), min(n, m-lag)))
        scores.append((score/norm if norm else 0.0, lag))
    best_score, offset = max(scores, key=lambda pair: (pair[0], -abs(pair[1])))
    second = max((s for s, lag in scores if abs(lag-offset) >= .16*fs), default=0.0)
    ambiguous = best_score > 0 and second >= .90 * best_score
    # Band around the straight line keeps DTW bounded and prevents global jumps.
    margin = max(8, int(max(n, m) * max_band_ratio))
    inf = float("inf")
    prev = [inf] * (m + 1)
    cur = [inf] * (m + 1)
    back = [bytearray(m + 1) for _ in range(n + 1)]
    prev[0] = 0.0
    for i in range(1, n + 1):
        cur[:] = [inf] * (m + 1)
        center = (i - 1) * (m - 1) / max(1, n - 1)
        j0 = max(1, int(center) - margin + 1)
        j1 = min(m, int(center) + margin + 1)
        for j in range(j0, j1 + 1):
            cost = (ref[i - 1] - src[j - 1]) ** 2
            diag = prev[j - 1]
            up = prev[j] + 0.02   # skip a source frame
            left = cur[j - 1] + 0.02  # skip a reference frame
            best = diag
            choice = 0
            if up < best:
                best, choice = up, 1
            if left < best:
                best, choice = left, 2
            if best == inf:
                continue
            cur[j] = cost + best
            back[i][j] = choice
        prev, cur = cur, prev
    if prev[m] == inf:
        return {"path": [], "confidence": 0.0, "matched_events": 0}
    path = []
    i, j = n, m
    while i > 0 and j > 0:
        path.append((i - 1, j - 1))
        choice = back[i][j]
        if choice == 0:
            i -= 1
            j -= 1
        elif choice == 1:
            i -= 1
        else:
            j -= 1
    path.reverse()
    if not path:
        return {"path": [], "confidence": 0.0, "matched_events": 0}
    # Warp source onto reference clock, then measure onset-shape agreement.
    warped = [0.0] * n
    buckets = [[] for _ in range(n)]
    for i, j in path:
        buckets[i].append(j)
    for i in range(n):
        vals = buckets[i]
        warped[i] = sum(src[j] for j in vals) / len(vals) if vals else 0.0
    corr = _pearson(ref, warped)
    peaks_ref = _local_peaks(ref)
    peaks_src = _local_peaks(src)
    def pairs(project, tolerance):
        # One-to-one matching, never count the same source peak twice.
        p = hits = 0
        for i in peaks_ref:
            at = project(i)
            while p < len(peaks_src) and peaks_src[p] < at - tolerance:
                p += 1
            if p < len(peaks_src) and peaks_src[p] <= at + tolerance:
                hits += 1
                p += 1
        return hits

    matched = pairs(lambda i: sum(buckets[i])/len(buckets[i]), .10*fs)
    independent = pairs(lambda i: i + offset, .12*fs)
    coverage = matched / max(1, len(peaks_ref))
    precision = matched / max(1, len(peaks_src))
    confidence = min(max(0.0, corr), coverage, precision)
    return {"path": path, "confidence": round(confidence, 4), "warped_correlation": round(corr, 4),
            "matched_events": matched, "reference_peaks": len(peaks_ref),
            "reference_coverage": round(coverage, 4), "source_coverage": round(precision, 4),
            "offset_seconds": offset / fs, "offset_margin": round(best_score-second, 4),
            "ambiguous_offset": ambiguous, "independent_events": independent,
            "source_peaks": len(peaks_src)}


def _resample_path(path, n, m):
    """Build a monotone source-frame function j(i) from a DTW path."""
    if n <= 0 or m <= 0:
        return []
    if not path:
        return [i * (m - 1) / max(1, n - 1) for i in range(n)]
    j_at = [None] * n
    for i, j in path:
        if 0 <= i < n:
            if j_at[i] is None:
                j_at[i] = [j]
            else:
                j_at[i].append(j)
    vals = []
    last = 0
    for i in range(n):
        if j_at[i]:
            last = sum(j_at[i]) / len(j_at[i])
        vals.append(last)
    # Moving average smooths DTW jitter while retaining onset anchors.
    win = max(1, int(round(0.12 * 50)))
    smooth = []
    for i in range(n):
        lo, hi = max(0, i - win), min(n, i + win + 1)
        smooth.append(sum(vals[lo:hi]) / (hi - lo))
    # Force endpoints and monotonicity.
    smooth[0] = 0.0
    smooth[-1] = float(m - 1)
    for i in range(1, n):
        if smooth[i] < smooth[i - 1]:
            smooth[i] = smooth[i - 1]
        if smooth[i] > m - 1:
            smooth[i] = float(m - 1)
    return smooth


def build_time_mapping(alignment: dict, *, target_duration: float,
                       source_video_duration: float, source_audio_duration: float,
                       reference_audio_duration: float,
                       min_speed=DEFAULT_MIN_SPEED,
                       max_speed=DEFAULT_MAX_SPEED,
                       knot_seconds=DEFAULT_KNOT_SECONDS,
                       min_confidence=DEFAULT_MIN_CONFIDENCE,
                       min_deviation_seconds=0.08, audio_offset=0.0) -> dict:
    """Convert audio DTW into target-time -> source-video-time knots.

    The mapping is only accepted when confidence is adequate and every knot
    interval stays inside the speed safety range.
    """
    target_duration = _finite_number(target_duration)
    source_video_duration = _finite_number(source_video_duration)
    source_audio_duration = _finite_number(source_audio_duration)
    reference_audio_duration = _finite_number(reference_audio_duration)
    alignment = alignment if isinstance(alignment, dict) else {}
    confidence = _finite_number(alignment.get("confidence") or 0.0)
    min_speed = _finite_number(min_speed)
    max_speed = _finite_number(max_speed)
    knot_seconds = _finite_number(knot_seconds)
    min_confidence = _finite_number(min_confidence)
    min_deviation_seconds = _finite_number(min_deviation_seconds)
    out = {
        "status": "unverified",
        "confidence": round(confidence, 4) if confidence is not None else None,
        "matched_events": int((alignment or {}).get("matched_events") or 0),
        "reference_peaks": int((alignment or {}).get("reference_peaks") or 0),
        "source_peaks": int((alignment or {}).get("source_peaks") or 0),
        "source_duration": round(source_video_duration, 6) if source_video_duration is not None else None,
        "source_audio_duration": round(source_audio_duration, 6) if source_audio_duration is not None else None,
        "reference_audio_duration": round(reference_audio_duration, 6) if reference_audio_duration is not None else None,
        "target_duration": round(target_duration, 6) if target_duration is not None else None,
        "min_speed": min_speed,
        "max_speed": max_speed,
        "knots": [],
        "segments": [],
        "visual_review_required": False,
        "reasons": [],
    }
    if any(v is None or v <= 0 for v in (
            target_duration, source_video_duration, source_audio_duration,
            reference_audio_duration)):
        out["reasons"].append("invalid_media_duration")
        return out
    if any(v is None for v in (min_speed, max_speed, knot_seconds,
                               min_confidence, min_deviation_seconds)):
        out["reasons"].append("invalid_parameters")
        return out
    if (min_speed <= 0 or max_speed <= 0 or min_speed > max_speed
            or not (0 <= min_confidence <= 1) or knot_seconds <= 0
            or min_deviation_seconds < 0):
        out["reasons"].append("invalid_parameters")
        return out
    if confidence is None or not (0.0 <= confidence <= 1.0):
        out["reasons"].append("invalid_confidence")
        return out
    if confidence < min_confidence:
        out["reasons"].append(f"low_confidence:{confidence:.3f}<{min_confidence:.3f}")
        return out
    if "independent_events" in alignment:
        if (out["matched_events"] < 2 or alignment["independent_events"] < 2
                or alignment["independent_events"] < .4 * out["reference_peaks"]):
            out["reasons"].append("insufficient_independent_onsets")
            return out
    audio_offset = _finite_number(audio_offset)
    if audio_offset is None or audio_offset < -DEFAULT_HOP_SECONDS or audio_offset >= source_video_duration:
        out["reasons"].append("uncovered_audio_start")
        return out
    out["trim_start"] = max(0.0, audio_offset)
    available = source_video_duration - out["trim_start"]
    if source_audio_duration > available + 2 * DEFAULT_HOP_SECONDS:
        out["reasons"].append("uncovered_audio_end")
        return out
    source_video_duration = min(available, source_audio_duration)
    out["trailing_video"] = round(available - source_video_duration, 6)
    n_ref = len((alignment or {}).get("reference_envelope") or [])
    n_src = len((alignment or {}).get("source_envelope") or [])
    raw_path = (alignment or {}).get("path") or []
    if not raw_path or n_ref < 4 or n_src < 4:
        out["reasons"].append("empty_alignment_path")
        return out
    path = []
    last_i = last_j = -1
    for pair in raw_path:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            out["reasons"].append("invalid_alignment_path")
            return out
        try:
            i, j = int(pair[0]), int(pair[1])
        except (TypeError, ValueError):
            out["reasons"].append("invalid_alignment_path")
            return out
        if (i < 0 or i >= n_ref or j < 0 or j >= n_src
                or i < last_i or j < last_j
                or (i == last_i and j == last_j)):
            out["reasons"].append("invalid_alignment_path")
            return out
        path.append((i, j))
        last_i, last_j = i, j
    if path[0] != (0, 0) or path[-1] != (n_ref - 1, n_src - 1):
        out["reasons"].append("invalid_alignment_path")
        return out

    # Work on the common PTS interval. Never spread a silent video tail over a dance.
    j_of_i = _resample_path(path, n_ref, n_src)
    step_frames = max(1, int(round(knot_seconds * (n_ref-1) / reference_audio_duration)))
    sample_indices = list(range(0, n_ref, step_frames))
    if sample_indices[-1] != n_ref - 1:
        sample_indices.append(n_ref - 1)
    # Build the target->source curve as a baseline uniform stretch plus the
    # audio-derived deviation.  A tiny deviation is frame-quantisation noise
    # (e.g. H3 audio already matching the music slice); keep uniform speed then
    # instead of turning one-frame noise into a local speed spike.
    raw_knots = []
    for i in sample_indices:
        t_target = (i / max(1, n_ref - 1)) * target_duration
        t_src_audio = (j_of_i[i] / max(1, n_src - 1)) * source_audio_duration
        t_src_video = t_src_audio
        raw_knots.append((t_target, max(0.0, min(source_video_duration, t_src_video))))
    baseline_speed = source_video_duration / target_duration
    deviations = [s - t * baseline_speed for t, s in raw_knots]
    use_uniform = (max(abs(d) for d in deviations) < float(min_deviation_seconds))
    if use_uniform:
        knots = [
            {"target": 0.0, "source": 0.0},
            {"target": round(target_duration, 6),
             "source": round(source_video_duration, 6)},
        ]
    else:
        # Endpoint deviation is zero: both timelines start at 0 and end together.
        # Smooth interior deviations so local knots do not create speed steps.
        n_raw = len(raw_knots)
        smooth_dev = []
        rad = max(1, int(round(0.25 * n_ref / max(target_duration, 1e-6))))
        for idx in range(n_raw):
            lo, hi = max(0, idx - rad), min(n_raw, idx + rad + 1)
            smooth_dev.append(sum(deviations[lo:hi]) / (hi - lo))
        knots = []
        for idx, (t_target, _src) in enumerate(raw_knots):
            if idx == 0:
                knots.append({"target": 0.0, "source": 0.0})
                continue
            if idx == n_raw - 1:
                continue
            # taper deviation to zero at both ends so endpoints stay exact
            frac = t_target / target_duration
            taper = math.sin(math.pi * frac) ** 2
            src_video = t_target * baseline_speed + smooth_dev[idx] * taper
            src_video = max(0.0, min(source_video_duration, src_video))
            if knots and t_target <= knots[-1]["target"] + 1e-6:
                continue
            if src_video <= knots[-1]["source"] + 1e-6:
                continue
            knots.append({"target": round(t_target, 6), "source": round(src_video, 6)})
        knots.append({"target": round(target_duration, 6),
                      "source": round(source_video_duration, 6)})
    segments = []
    reasons = []
    raw_speeds = []
    for a, b in zip(knots, knots[1:]):
        dt = b["target"] - a["target"]
        ds = b["source"] - a["source"]
        if dt <= 1e-6 or ds <= 0:
            reasons.append("non_monotone_mapping")
            continue
        speed = ds / dt
        raw_speeds.append(speed)
        segments.append({
            "source_interval": [a["source"], b["source"]],
            "target_interval": [a["target"], b["target"]],
            "speed": round(speed, 5),
        })
        if speed < min_speed or speed > max_speed:
            reasons.append(f"speed_out_of_range:{speed:.3f}")
    out["knots"] = knots
    out["segments"] = segments
    if raw_speeds:
        out["speed_min"] = round(min(raw_speeds), 5)
        out["speed_max"] = round(max(raw_speeds), 5)
        # 0.75–0.85x is allowed only as a reviewed slowdown; it still renders
        # at normal playback speed otherwise, but the record asks for a look.
        jumps = [abs(a-b) for a, b in zip(raw_speeds, raw_speeds[1:])]
        out["max_speed_step"] = round(max(jumps, default=0), 5)
        out["visual_review_required"] = bool(min(raw_speeds) < DEFAULT_REVIEW_MIN_SPEED
                                              or alignment.get("ambiguous_offset") or out["max_speed_step"] > .1)
        if out["max_speed_step"] > .20:
            reasons.append("abrupt_speed_change")
        if alignment.get("ambiguous_offset") and not use_uniform:
            reasons.append("ambiguous_local_warp")
    if reasons:
        out["reasons"] = sorted(set(reasons))
        out["status"] = "needs_review"
        return out
    if not raw_speeds:
        out["reasons"] = ["non_monotone_mapping"]
        out["status"] = "needs_review"
        return out
    out["status"] = "aligned"
    return out


def _retime_filter(mapping: dict, fps: float):
    """Build an ffmpeg setpts expression using the inverse of target->source map."""
    fps = _finite_number(fps)
    if fps is None or fps <= 0:
        raise ValueError("fps must be positive")
    knots = mapping.get("knots") or []
    if len(knots) < 2:
        raise ValueError("mapping has fewer than two knots")
    # Inverse knots: output target time as a function of source input time.
    inv = []
    for knot in knots:
        if not isinstance(knot, dict):
            raise ValueError("invalid mapping knot")
        source = _finite_number(knot.get("source"))
        target = _finite_number(knot.get("target"))
        if source is None or target is None or source < 0 or target < 0:
            raise ValueError("mapping knot must be finite and non-negative")
        if inv and (source <= inv[-1][0] or target <= inv[-1][1]):
            raise ValueError("mapping knots must be strictly increasing")
        inv.append((source, target))
    if inv[0] != (0.0, 0.0):
        raise ValueError("mapping must start at source=target=0")
    expr = "%0.9f" % inv[-1][1]
    # Nested if from the last interval backwards; smooth linear per knot interval.
    for idx in range(len(inv) - 2, -1, -1):
        s0, t0 = inv[idx]
        s1, t1 = inv[idx + 1]
        a = (t1 - t0) / (s1 - s0)
        piece = f"({t0:.9f}+(T-{s0:.9f})*{a:.9f})"
        expr = f"if(lt(T,{s1:.9f}),{piece},{expr})"
    return f"setpts='({expr})/TB',fps={fps:g}"


def render_retimed_video(input_video, output_video, mapping: dict, *,
                         target_frames: int, fps: float,
                         crf: int = 18) -> dict:
    """Render a calibrated copy with ffmpeg; raw input is never modified."""
    if mapping.get("status") != "aligned":
        raise ValueError(f"mapping is not aligned: {mapping.get('status')}")
    if target_frames <= 0:
        raise ValueError("target_frames must be positive")
    out = Path(output_video)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = out.parent
    dest_tmp = out.with_name(out.name + ".tmp.mp4")
    start = mapping.get("trim_start", 0)
    stop = start + mapping["knots"][-1]["source"]
    vf = (f"setpts=PTS-STARTPTS,trim=start={start:.9f}:end={stop:.9f},setpts=PTS-STARTPTS,"
          + _retime_filter(mapping, fps))
    cmd = [_ffmpeg(), "-v", "error", "-y", "-i", str(input_video),
           "-vf", vf, "-frames:v", str(int(target_frames)), "-an",
           "-c:v", "libx264", "-preset", "medium", "-crf", str(int(crf)),
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dest_tmp)]
    try:
        _run(cmd, timeout=600)
        probed = probe_video(dest_tmp)
        if int(probed.get("frames") or 0) != int(target_frames):
            raise RuntimeError(
                f"retimed frame mismatch: expected {target_frames}, got {probed.get('frames')}")
        dest_tmp.replace(out)
        return probed
    finally:
        if dest_tmp.exists():
            try:
                dest_tmp.unlink()
            except OSError:
                pass


def sha256_file(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def align_and_retime_job(video_path, reference_audio_path, output_video_path, *,
                         target_frames: int | None = None,
                         fps: float | None = None,
                         reference_audio_duration: float | None = None,
                         min_confidence=DEFAULT_MIN_CONFIDENCE,
                         min_speed=DEFAULT_MIN_SPEED,
                         max_speed=DEFAULT_MAX_SPEED,
                         record_path=None,
                         job_id: str | None = None) -> dict:
    """Align one generated Job's native audio to its music slice and retime video.

    Returns a serializable record.  When status is not ``aligned``, no output
    video is written and the caller should keep the original Job file.
    """
    video_path = Path(video_path)
    reference_audio_path = Path(reference_audio_path)
    out_video = Path(output_video_path)
    record = {
        "job_id": job_id or video_path.stem,
        "source_video": str(video_path),
        "reference_audio": str(reference_audio_path),
        "source_audio": "h3_native_audio",
        "target_video": str(out_video),
        "alignment": {"status": "not_run", "matched_events": 0, "confidence": 0.0},
        "retiming": None,
        "source_video_sha256": sha256_file(video_path) if video_path.is_file() else None,
        "reference_audio_sha256": sha256_file(reference_audio_path) if reference_audio_path.is_file() else None,
    }
    try:
        if not video_path.is_file():
            raise RuntimeError("source video missing")
        if not reference_audio_path.is_file():
            raise RuntimeError("reference audio missing")
        if target_frames is not None:
            target_num = _finite_number(target_frames)
            if (isinstance(target_frames, bool) or target_num is None
                    or target_num <= 0 or target_num != int(target_num)):
                raise RuntimeError("target_frames must be a positive integer")
            target_frames = int(target_num)
        if fps is not None:
            fps_num = _finite_number(fps)
            if fps_num is None or fps_num <= 0:
                raise RuntimeError("fps must be positive")
            fps = fps_num
        if reference_audio_duration is not None:
            ref_duration_num = _finite_number(reference_audio_duration)
            if ref_duration_num is None or ref_duration_num <= 0:
                raise RuntimeError("reference audio duration must be positive")
            reference_audio_duration = ref_duration_num
        src_probe = probe_video(video_path)
        src_duration = float(src_probe.get("duration") or 0.0)
        src_fps = float(fps or src_probe.get("fps") or 24.0)
        if not math.isfinite(src_duration) or src_duration <= 0:
            raise RuntimeError("cannot probe source video duration")
        if not math.isfinite(src_fps) or src_fps <= 0:
            raise RuntimeError("cannot probe source video fps")
        src_audio = read_pcm_mono(video_path)
        if not src_audio:
            raise RuntimeError("source video has no decodable native audio")
        if any(src_probe.get(k) is None for k in ("video_start", "audio_start", "audio_duration")):
            raise RuntimeError("native stream PTS or audio duration unknown")
        offset = src_probe["audio_start"] - src_probe["video_start"]
        src_audio = src_audio[:round(src_probe["audio_duration"] * DEFAULT_SAMPLE_RATE)]
        src_audio_dur = len(src_audio) / DEFAULT_SAMPLE_RATE
        ref_audio = read_pcm_mono(reference_audio_path)
        if not ref_audio:
            raise RuntimeError("reference audio is empty")
        ref_dur = reference_audio_duration or (len(ref_audio) / DEFAULT_SAMPLE_RATE)
        if (not math.isfinite(src_audio_dur) or src_audio_dur <= 0
                or not math.isfinite(ref_dur) or ref_dur <= 0):
            raise RuntimeError("cannot determine audio durations")
        if target_frames is None:
            target_frames = max(1, int(round(ref_dur * src_fps)))
        target_dur = float(target_frames) / src_fps
        ref_on = onset_envelope(ref_audio)
        src_on = onset_envelope(src_audio)
        alignment = dtw_align_onsets(ref_on, src_on)
        alignment["reference_envelope"] = ref_on
        alignment["source_envelope"] = src_on
        dtw_path = [[int(i), int(j)] for i, j in (alignment.get("path") or [])]
        record["alignment"] = {
            "status": "matched" if alignment.get("confidence", 0) >= min_confidence else "low_confidence",
            "matched_events": int(alignment.get("matched_events") or 0),
            "confidence": round(float(alignment.get("confidence") or 0.0), 4),
            "reference_peaks": int(alignment.get("reference_peaks") or 0),
            "source_peaks": int(alignment.get("source_peaks") or 0),
            "onset_hop_seconds": DEFAULT_HOP_SECONDS,
            "dtw_path": dtw_path,
            **{k: alignment[k] for k in ("reference_coverage", "source_coverage", "independent_events",
               "warped_correlation", "ambiguous_offset", "offset_margin", "offset_seconds") if k in alignment},
        }
        mapping = build_time_mapping(
            alignment, target_duration=target_dur,
            source_video_duration=src_duration,
            source_audio_duration=src_audio_dur, audio_offset=offset,
            reference_audio_duration=ref_dur,
            min_confidence=min_confidence, min_speed=min_speed,
            max_speed=max_speed,
        )
        record["retiming"] = {
            "mode": "piecewise_smooth",
            "stream_offset": offset, "trim_start": mapping.get("trim_start"),
            "trailing_video": mapping.get("trailing_video"), "max_speed_step": mapping.get("max_speed_step"),
            "status": mapping["status"],
            "source_duration": mapping["source_duration"],
            "target_duration": mapping["target_duration"],
            "target_frames": int(target_frames),
            "fps": src_fps,
            "knots": mapping.get("knots") or [],
            "segments": mapping.get("segments") or [],
            "speed_min": mapping.get("speed_min"),
            "speed_max": mapping.get("speed_max"),
            "visual_review_required": bool(mapping.get("visual_review_required")),
            "reasons": mapping.get("reasons") or [],
        }
        if mapping["status"] != "aligned":
            record["alignment"]["status"] = mapping["status"]
            if record_path:
                Path(record_path).parent.mkdir(parents=True, exist_ok=True)
                Path(record_path).write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
            return record
        probed = render_retimed_video(video_path, out_video, mapping,
                                      target_frames=int(target_frames), fps=src_fps)
        record["alignment"]["status"] = "aligned"
        record["retiming"]["output_frames"] = int(probed.get("frames") or 0)
        record["retiming"]["output_duration"] = round(float(probed.get("duration") or 0.0), 6)
        record["output_sha256"] = sha256_file(out_video)
    except Exception as exc:  # keep raw job intact; caller records why alignment was skipped
        record["alignment"]["status"] = "error"
        record["alignment"]["error"] = f"{type(exc).__name__}: {exc}"
    if record_path:
        Path(record_path).parent.mkdir(parents=True, exist_ok=True)
        Path(record_path).write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8")
    return record
