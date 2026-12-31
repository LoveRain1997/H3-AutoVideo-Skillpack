"""Project song-clock events into dance shots. No audio inference or prose scoring."""
import hashlib
import json
import math
import re
from pathlib import Path

from h3_rules import syntax


def _key(text):
    return "".join(c for c in text if c.isalnum()).lower()


def _read(root, rel):
    path = (root / rel).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"歌词依据越界 {rel}")
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"{rel} 须为对象")
    return data


def cuts_source(root):
    """Prefer the canonical file even when it is empty or invalid. Never mix two versions."""
    return next((p for p in (root / "task/cuts_manifest.json", root / "task/audio_cuts/cuts_manifest.json")
                 if p.is_file()), None)


def track_path(root, rel, expected=None):
    """Resolve explicit files first. A relocated bare cut requires matching content evidence."""
    if not rel:
        return None
    root = Path(root).resolve()
    for p in (root / rel, root / "task" / rel):
        if p.is_file():
            return p if p.resolve().is_relative_to(root) else None
    if expected and Path(rel).name == str(rel):
        candidate = (root / "task/audio_cuts" / rel).resolve()
        if (candidate.is_relative_to(root) and candidate.is_file()
                and hashlib.sha256(candidate.read_bytes()).hexdigest() == expected):
            return candidate
    return None


def _wav_info(path):
    import wave
    try:
        with wave.open(str(path), "rb") as w:
            return w.getnframes(), w.getframerate(), w.getnchannels()
    except (wave.Error, OSError, EOFError):
        return None


def music_handoff(*, original):
    """One music-to-picture handoff for pre-project direction and project resumption."""
    source = ("按综合稿设计原创词曲与音乐生成请求，先预览。授权后生成、试听、选定并登记母带。保留原声时只提备选。"
              if original else "核对用户指定的真实母带与版本。缺原声时保留待补，不用新歌替代。")
    out = {
        "sequence": [
            {"step": "brief", "action": "先定观看体验、动作主线、声画关系与首尾。区分用户锁定时位和可调动机，图片造型可并行设计。"},
            {"step": "master", "action": source},
            {"step": "listen", "action": "听成曲，区分规则拍网、实际起音、乐句伸缩和换气。对齐实唱歌词，标出要跟唱与让给表情的位置。"},
            {"step": "rehearse", "action": "按乐句连排身体和镜头。锁定动作与音乐冲突先修可调的一侧，两侧都锁定才回报冲突。"},
            {"step": "h3", "action": "按终稿分镜和实际音图素材编译，复核口型、母带回铺与交付帧。"},
        ],
        "timing": "按实测母带首拍和乐句编舞。唱句用核准的歌词时间轴与局部 singing_cues，笑、换气和闭口可留空。",
        "cuts": "用 tools/audio-lyric-splitter/scripts/cut_by_lyrics.py 预览切点。实唱用校准 SRT，确认无唱词用 --instrumental。"
                "task/cuts_manifest.json 的原曲、切片与 Job 共用一条时间轴。",
        "picture": "H3 声音条件与最终音轨分开决策。核对实际请求中的音频条件、图片槽和唱句。"
                   "静音画面仍可用声驱，成片回铺同源母带。禁用声音输入时不承诺同步。",
        "verified_content": False,
    }
    if original:
        out["music_source"] = "audio music-source --project P --id <已登记音乐ID> --target dance"
        out["before_use"] = "按实际音乐适配卡先试听核对并经 audio register 登记，候选不能直接送 H3。"
    return out


def design_inputs(root, context, task_type):
    """Verify only declared performance inputs. Do not score a dance or infer intent from prose."""
    errors = []
    root = Path(root).resolve()
    try:
        task = context.get("task") or {}
        kind = task.get("task_type") or task_type
        if kind == "image_analysis_only":
            return []
        board = _read(root, "task/storyboard.json")
        sources = context.get("sources") or []
        if any(s.get("kind") == "image" for s in sources):
            refs = _read(root, "task/reference-map.json")
            if not refs.get("references"):
                errors.append(("reference_map", "E_DANCE_IMAGE_BINDING", "先分配已登记图片的权责，核对角色、场景与起态"))
            elif board.get("segments"):
                import dance_jobs
                import review_coverage
                jobs = dance_jobs.jobs_for_storyboard(board)
                _, problems = review_coverage.dance_reference_preview(root, jobs)
                errors.extend(("reference_map", "E_DANCE_IMAGE_BINDING", str(p)) for p in problems)
        singing = board.get("singing") in ("full", "selected")
        if kind == "silent_choreography":
            if singing:
                errors.append(("storyboard", "E_DANCE_CLOCK_CONFLICT", "无音乐编舞与已选演唱事件冲突，请核对任务类型"))
            return errors
        use = ((context.get("participation") or {}).get("audio") or {}).get("participation")
        if kind == "music_only" and use == "reference_only":
            if singing:
                errors.append(("storyboard", "E_DANCE_CLOCK_CONFLICT", "仅参考音乐不提供实唱时钟，核对演唱模式"))
            return errors
        if kind not in ("music_only", "full_music_mv") and not singing:
            return errors
        analysis = _read(root, "task/music-analysis.json")
        aid = analysis.get("audio_source_id")
        master = [s for s in sources if s.get("kind") == "audio" and s.get("source_id") == aid]
        if (analysis.get("analysis_scope") != "full" or analysis.get("analysis_status") not in ("complete", "partial")
                or not (analysis.get("full_analysis") or {}).get("section_readings")
                or not aid or len(master) != 1):
            errors.append(("music_analysis", "E_DANCE_MUSIC_SOURCE",
                           "按已登记母带实听分析，核对 audio_source_id、analysis_status、full_analysis.section_readings"))
        manifest_path = cuts_source(root)
        manifest = _read(root, manifest_path.relative_to(root)) if manifest_path else {}
        full_analysis = analysis.get("full_analysis") if isinstance(analysis.get("full_analysis"), dict) else {}
        if (manifest_path and analysis.get("analysis_scope") == "full"
                and analysis.get("analysis_status") in ("complete", "partial")):
            recorded = full_analysis.get("cuts_manifest_sha256")
            current = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
            if recorded and recorded != current:
                errors.append(("music_analysis", "E_DANCE_MUSIC_SOURCE",
                               "music-analysis 与当前 cuts_manifest 不一致，按新母带重做分析并重排受影响镜头"))
            elif analysis.get("analysis_status") == "complete" and not recorded:
                errors.append(("music_analysis", "E_DANCE_MUSIC_SOURCE",
                               "complete 分析须记录 cuts_manifest_sha256，重做当前母带实测分析"))
        cuts = manifest.get("segments") or []
        if not cuts or len(cuts) != len(board.get("segments", [])):
            errors.append(("cuts_manifest", "E_DANCE_MUSIC_CUTS", "实测母带切片与分镜乐段应一一对应"))
            return errors
        snapshots = {s["source_id"]: s["locked_snapshot"]["source_sha256"]
                     for s in (context.get("computed") or {}).get("source_integrity", [])}
        source_sha = snapshots.get(aid)
        digest = (manifest.get("meta") or {}).get("source_sha256")
        if source_sha and digest and digest != source_sha:
            errors.append(("cuts_manifest", "E_DANCE_MUSIC_SOURCE", "音乐切片来源与实听母带不一致，重新切片"))
        if singing and not any(c.get("lyric_events") for c in cuts):
            errors.append(("cuts_manifest", "E_DANCE_VOCAL_TIMING", "跟唱须先校准实唱歌词时位 lyric_events"))
        import dance_jobs
        previous_end = None
        for n, (cut, segment) in enumerate(zip(cuts, board["segments"]), 1):
            path = track_path(root, cut.get("audio_file") or cut.get("file"), cut.get("audio_sha256"))
            key = cut.get("mix_cut_key") or cut.get("cut_key")
            if (source_sha and ((key and key[0] != source_sha) or (not digest and not key))) or (
                    not path or not path.stat().st_size or (cut.get("audio_sha256")
                    and hashlib.sha256(path.read_bytes()).hexdigest() != cut["audio_sha256"])):
                errors.append(("cuts_manifest", "E_DANCE_MUSIC_CUTS", f"第 {n} 段音频缺失、变更或来源不一致"))
            length = float(cut["end"]) - float(cut["start"])
            if (not math.isfinite(length) or length <= 0 or float(cut["start"]) < 0
                    or (previous_end is not None and abs(float(cut["start"]) - previous_end) > dance_jobs.TOL)
                    or not dance_jobs.cut_matches(cut, n, segment["id"])
                    or abs(length - float(segment["seconds"])) > .0011):
                errors.append(("cuts_manifest", "E_DANCE_MUSIC_CUTS", f"第 {n} 段时位与分镜乐段不一致"))
            previous_end = float(cut["end"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        errors.append(("creative_context", "E_DANCE_INPUT", f"核对编舞素材及时间依据：{exc}"))
    return errors


def planning_audio(root, engine):
    """Project declared music roles before authoring. No inference from pixels or filenames."""
    root = Path(root).resolve()
    board = _read(root, "task/storyboard.json")
    path = cuts_source(root)
    manifest = _read(root, path.relative_to(root)) if path else {}
    cuts = manifest.get("segments", [])
    mode = board.get("singing")
    analysis = _read(root, "task/music-analysis.json")
    context = _read(root, "task/creative_context.json")
    task = (context.get("task") or {}).get("task_type")
    if task == "music_only" and ((context.get("participation") or {}).get("audio") or {}).get("participation") == "reference_only":
        return {"clock": "performance", "analysis_status": analysis.get("analysis_status"),
                "advice": "音乐仅供参考，沿用参考分析，不据此生成唱句或绑定切片。"}
    if task == "silent_choreography":
        return {"clock": "performance", "singing": mode, "advice": "明确无音乐，按表演时钟试演，不虚构拍网或口型。"}
    if not cuts:
        commissioned = (root / "task/music/music-plan.json").is_file()
        if commissioned or task in ("music_only", "full_music_mv") or mode in ("selected", "full") or analysis.get("analysis_scope") == "full":
            return {"status": "NEEDS_TIMING", "singing": mode,
                    "analysis_status": analysis.get("analysis_status"),
                    **music_handoff(original=commissioned)}
    role = (manifest.get("meta") or {}).get("driver_role", "unspecified")
    lyric_segments = sum(bool(c.get("lyric_events") or c.get("lyrics")) for c in cuts)
    drivers = sum(bool(c.get("audio_driver_file")) for c in cuts)
    clock = {key: sum(len(c.get(key) or []) for c in cuts) for key in ("beats", "onset_candidates", "lyric_events")}
    if not (mode or lyric_segments or drivers or any(clock.values())):
        return None
    if drivers and engine == "tela":
        advice = "Tela 当前不支持双轨。保持引擎锁，核对已批准的单轨或后期方案。"
    elif mode == "none":
        advice = "原唱作画外配乐。对照歌词重叠镜头，试演视线、呼吸和全身动力。"
        if lyric_segments and (drivers != len(cuts) or role not in ("instrumental", "rhythm")):
            advice += "核对人声误驱风险；双轨 CF 可用同源伴奏驱动，母带交付。"
    elif mode in ("selected", "full"):
        advice = "按唱句起点、持续时间和换气排镜，核对口型可见性与声源。人声条件不保证逐字同步。"
    elif not lyric_segments:
        advice = "区分实听乐句、起音与推算网格。无歌词按音乐动机排舞；缺歌词证据不能推断纯器乐。"
    else:
        advice = "原唱由谁发声？先决定画外配乐、局部演唱或全唱，再安排表演与切镜。"
    if mode in ("selected", "full") and not clock["lyric_events"]:
        advice = "先校准实唱歌词时间轴。缺少 lyric_events，不能按推算鼓点分配口型。"
    return {"singing": mode, "event_counts": clock, "analysis_status": analysis.get("analysis_status"),
            "lyric_segments": lyric_segments, "driver_segments": drivers,
            "driver_role": role, "advice": advice, "verified_content": False}


def music_window(job, cuts, sections):
    """Project audio evidence into one Job. Cuts own time, section readings own interpretation."""
    start, end = job["start"], job["end"]
    n = job["segment_index"]
    if n > len(cuts):
        return {"status": "CHECK_CUT_BINDING"}
    cut = cuts[n-1]
    if (cut.get("seg", n) != n or cut.get("id", job["segment_id"]) not in (job["segment_id"], f"S{n:02d}")
            or ("start" in cut and "end" in cut
                and abs(cut["end"] - cut["start"] - job["segment"].get("seconds", end)) > .0011)):
        return {"status": "CHECK_CUT_BINDING"}
    result = {}
    for key, label, attribute in (("beats", "grid_s", "accent"), ("onset_candidates", "onsets_s", "strength")):
        # A boundary event belongs only to the incoming Job.
        points = [[round(row["local"] - start, 4), row.get(attribute)]
                  for row in cut.get(key) or [] if isinstance(row, dict)
                  and isinstance(row.get("local"), (int, float)) and start <= row["local"] < end]
        if points:
            result[label] = points
    lines = [{"line": i, "text": row.get("text"),
              "job_s": [round(max(start, a)-start, 4), round(min(end, b)-start, 4)],
              "continues_in": a < start, "continues_out": b > end}
             for i, row in enumerate(cut.get("lyric_events") or [], 1)
             if isinstance(row, dict) and isinstance(row.get("local_start"), (int, float))
             and isinstance(row.get("local_end"), (int, float))
             for a, b in [(row["local_start"], row["local_end"])] if a < end and b > start]
    if lines:
        result["vocal_lines"] = lines
    for section in sections:
        for span in section.get("manifest_ranges") or []:
            if span.get("segment_id") != job["segment_id"]:
                continue
            a, b = max(start, span.get("local_start", 0)), min(end, span.get("local_end", end))
            if b > a:
                result.setdefault("phrases", []).append({
                    **{k: section[k] for k in ("id", "label", "interpretation", "energy") if k in section},
                    "job_s": [round(a-start, 4), round(b-start, 4)]})
    return result


class MusicAlignmentFallbackError(ValueError):
    """Final delivery is an uncalibrated fallback preview, not an aligned master."""


def _alignment_is_verified(summary):
    return (isinstance(summary, dict)
            and summary.get("status") == "aligned"
            and not summary.get("unverified_jobs")
            and not summary.get("fallback_used"))


def _alignment_fallback_message(summary):
    jobs = [str(j) for j in (summary.get("unverified_jobs") or []) if j]
    reason = str(summary.get("reason") or "").strip()
    detail = "未校准 Job：" + "、".join(jobs) if jobs else "Job 级音频校准未全部通过"
    if reason:
        detail += "；" + reason
    return (detail + "。当前成片使用原始分段与原生音轨回退，仅可作为未校准预览，"
            "不能作为已同步成片通过最终验收；请按 runs/<run_id>/alignment 记录复核画面，"
            "或重新生成/对齐后再交付。")


def master_filters(spans, index=0):
    import dance_jobs
    ranges = dance_jobs.master_ranges(spans)
    filters = [f"[{index}:a]atrim=start={a:.9f}:end={b:.9f},asetpts=PTS-STARTPTS[a{i}]"
               for i, (a, b) in enumerate(ranges)]
    filters.append("".join(f"[a{i}]" for i in range(len(ranges))) +
                   f"concat=n={len(ranges)}:v=0:a=1[a]")
    return filters


def mixed_master(root, source, spans, cues, scratch):
    """Rebuild from the uncompressed cuts and approved layers for merge and final verification."""
    import audio_production as audio
    bed = Path(scratch) / "bed.wav"
    audio.ff("-i", source, "-filter_complex", ";".join(master_filters(spans)), "-map", "[a]",
             "-ar", audio.RATE, "-ac", 2, "-c:a", "pcm_s16le", bed)
    count = audio.frame(sum(b - a for a, b in spans))
    return audio.layer_mix(root, bed, count, cues, Path(scratch) / "stems")


def _master_evidence(root, scenes, product, cues=()):
    """Compare decoded audio, not AAC bytes, against the same source intervals as merge."""
    from array import array
    import subprocess
    import dance_jobs
    problems, spans, source = dance_jobs.master_timeline(root, scenes, final=True)
    if problems or not spans or not source:
        raise ValueError("；".join(problems) or "缺少可追溯的母带切片，不能验证音乐交付")
    filters = master_filters(spans)

    def decode(path, args):
        result = subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", str(path),
                                 *args, "-ar", "8000", "-ac", "2", "-f", "s16le", "-"],
                                capture_output=True, check=True, timeout=180)
        return array("h", result.stdout)

    if cues:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            expected = decode(mixed_master(root, source, spans, cues, tmp), ["-map", "0:a:0"])
    else:
        expected = decode(source, ["-filter_complex", ";".join(filters), "-map", "[a]"])
    actual = decode(product, ["-map", "0:a:0"])
    elapsed = sum(b - a for a, b in spans)
    if (not expected or not actual or abs(len(expected) / 16000 - elapsed) > .025
            or abs(len(actual) / 16000 - elapsed) > .055):
        raise ValueError("母带切片或交付音轨的实际可解码长度不符")
    # AAC is lossy. Check local windows so a substituted section cannot hide in a long song.
    for start in range(0, min(len(expected), len(actual)), 16000):
        ref = expected[start:start+16000]
        got = actual[start:start+len(ref)]
        energy = sum(x*x for x in ref[:len(got)])
        error = sum((x-y)**2 for x, y in zip(ref, got))
        if error > max(64**2 * len(got), .10 * energy):
            raise ValueError(f"交付音轨在 {start/16000:g}s 附近与原始母带切片不符，复核来源、偏移和混音")
    return elapsed


def check_music_duration(cfg, product, delivery=None, *, root):
    """A fallback preview is never a verified music master."""
    import subprocess

    features = cfg.get("features") or {}
    scenes = cfg.get("scenes") or []
    summary = delivery.get("audio_alignment") if isinstance(delivery, dict) else None
    if isinstance(summary, dict) and not _alignment_is_verified(summary):
        raise MusicAlignmentFallbackError(_alignment_fallback_message(summary))
    if (not features.get("music_sync", True) or features.get("dialogue_lipsync")
            or not scenes or not all(s.get("audio_file") and not s.get("lines") for s in scenes)):
        return
    import audio_production as audio
    spec = audio.verified_performance(Path(root), "dance", scenes, cfg)
    expected = _master_evidence(Path(root), scenes, product, spec.get("cues", ()))
    fps = float((cfg.get("output") or {}).get("fps") or (cfg.get("defaults") or {}).get("fps") or 24)
    result = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                             "stream=codec_type,duration,start_time", "-of", "json", str(product)],
                            capture_output=True, check=True, timeout=30)
    streams = json.loads(result.stdout)["streams"]
    for kind in ("video", "audio"):
        duration = next((s.get("duration") for s in streams if s.get("codec_type") == kind), None)
        if duration in (None, "N/A"):
            raise ValueError(f"无法核验 {kind} 流时长")
        start = next(s.get("start_time", 0) for s in streams if s.get("codec_type") == kind)
        if not abs(float(start)) <= .025:
            raise ValueError(f"{kind} 流未从母带起点开始")
        actual = float(duration)
        if not (fps > 0 and expected > 0 and abs(actual - expected) <= 1 / fps + .025):
            raise ValueError(f"{kind} 实测 {actual:.3f}s，母带切片 {expected:.3f}s。按切片边界裁去各段余帧并合成母带，禁止直接拼接。")


def _multi_job_audio_errors(root, board, cuts, scenes):
    """Verify the parent track, requested Job interval and actual compiled bytes independently."""
    import dance_jobs
    errors = []
    try:
        jobs = dance_jobs.jobs_for_storyboard(board)
    except dance_jobs.DanceJobsError as exc:
        return [str(exc)]
    if [s.get("id") for s in scenes] != [j["id"] for j in jobs]:
        return ["实际工程 Job 顺序或数量与分镜不一致"]
    slices = (_read(root, "task/segment-plan.json").get("generated_from") or {}).get("audio_slices") or {}
    by_seg = {}
    for job in jobs:
        by_seg.setdefault(job["segment_id"], []).append(job)
    scene_by_id = {str(s.get("id")): s for s in scenes if isinstance(s, dict)}
    for n, seg in enumerate(board["segments"]):
        sid = str(seg.get("id"))
        cut = cuts[n]
        audio = cut.get("audio_file") or cut.get("file")
        manifest_driver = cut.get("audio_driver_file")
        tracks = {}
        for field, raw, key in (("audio_file", audio, "audio_sha256"),
                                ("audio_driver_file", manifest_driver, "audio_driver_sha256")):
            if not raw:
                continue
            source = track_path(root, raw, cut.get(key))
            if not source or not source.stat().st_size:
                errors.append(f"{sid} {field} 不存在或越界")
                continue
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            if cut.get(key) and cut[key] != digest:
                errors.append(f"{sid} {field} 与审核的切段不同")
            tracks[field] = (source.resolve().relative_to(root).as_posix(), digest)
        for job in by_seg.get(sid, []):
            jid = job["id"]
            scene = scene_by_id.get(jid)
            if scene is None:
                errors.append(f"{jid} 缺实际工程场景")
                continue
            actual = scene.get("audio_file")
            needs_audio = bool(audio or manifest_driver or cut.get("lyric_events")
                               or any(s.get("singing_cues") for s in (seg.get("shots") or [])))
            if needs_audio and (not audio or not actual):
                errors.append(f"{jid} 缺交付音轨")
            delivery_only = (job.get("raw") or {}).get("audio_input_mode") == "delivery_only"
            actual_driver = scene.get("audio_driver_file")
            if delivery_only and (actual_driver or (scene.get("video_map") or {}).get("audio_driver_input")):
                errors.append(f"{jid} delivery_only 与独立驱动轨冲突")
            for field in ("audio_file", "audio_driver_file"):
                if field == "audio_driver_file" and delivery_only:
                    continue
                raw = scene.get(field)
                if bool(raw) != (field in tracks):
                    errors.append(f"{jid} {field} 与切片清单不一致")
                    continue
                if not raw:
                    continue
                target = (root / raw).resolve()
                parent, digest = tracks[field]
                expected = dance_jobs.job_track(parent, job, field)
                if expected != parent:
                    binding = slices.get(expected)
                    spec = dance_jobs.slice_inputs(digest, job)
                    if not isinstance(binding, dict) or any(binding.get(k) != v for k, v in spec.items()):
                        errors.append(f"{jid} {field} 缺当前时段的切片依据，请重新编译")
                        continue
                    digest = binding.get("sha256")
                if (not target.is_relative_to(root) or not target.is_file() or not target.stat().st_size
                        or target != (root / expected).resolve()
                        or hashlib.sha256(target.read_bytes()).hexdigest() != digest):
                    errors.append(f"{jid} {field} 与当前时段的切片不符")
            if actual and actual_driver and (root / actual).resolve() == (root / actual_driver).resolve():
                errors.append(f"{jid} 独立驱动轨与成片音轨指向同一文件")
    prev_end = None
    for cut in cuts:
        if "start_sample" not in cut or "end_sample" not in cut:
            prev_end = None
            continue
        if cut["end_sample"] - cut["start_sample"] != cut.get("samples", cut["end_sample"] - cut["start_sample"]):
            errors.append(f"段 {cut.get('id', '?')} 起止样本与 samples 不一致")
        if prev_end is not None and cut["start_sample"] != prev_end:
            errors.append(f"段 {cut.get('id', '?')} 样本起点 {cut['start_sample']} 与前段终点 {prev_end} 不连续")
        prev_end = cut["end_sample"]
    return errors


def audio_errors(root):
    """Require the compiled delivery/driver tracks to match the reviewed cut, even after an override."""
    root = Path(root).resolve()
    board = _read(root, "task/storyboard.json")
    cuts = _read(root, "task/cuts_manifest.json").get("segments") or []
    scenes = _read(root, "project.json").get("scenes") or []
    if not cuts and board.get("singing") not in ("selected", "full") and not any(
            item.get("audio_driver_file") for item in scenes):
        return []
    if len(cuts) != len(board.get("segments", [])):
        return ["分镜与实际音频切片段数不一致"]
    try:
        import dance_jobs
        jobs = dance_jobs.jobs_for_storyboard(board)
    except Exception as exc:
        return [f"storyboard Job 划分无效：{exc}"]
    if any(not job.get("legacy_single_job") for job in jobs):
        return _multi_job_audio_errors(root, board, cuts, scenes)
    if len(cuts) != len(scenes):
        return ["分镜、实际工程与音频切片段数不一致"]
    errors = []
    for n, seg in enumerate(board["segments"]):
        cut = cuts[n]
        scene = scenes[n]
        # 双音轨：只要 cuts_manifest 或 project 任一侧声明了独立驱动，两路都必须可核对。
        manifest_driver = cut.get("audio_driver_file")
        actual_driver = scene.get("audio_driver_file")
        if manifest_driver or actual_driver:
            if not manifest_driver or not actual_driver:
                errors.append(f"{seg['id']} 独立驱动轨缺失：cuts_manifest 与 project 的 audio_driver_file 必须同时声明")
            else:
                source = track_path(root, manifest_driver, cut.get("audio_driver_sha256"))
                target = (root / actual_driver).resolve()
                if (not source or not source.resolve().is_relative_to(root) or not target.is_relative_to(root)
                        or not target.is_file() or not target.stat().st_size):
                    errors.append(f"{seg['id']} 独立驱动轨不存在或越界")
                else:
                    digest = hashlib.sha256(source.read_bytes()).hexdigest()
                    if (cut.get("audio_driver_sha256", digest) != digest or
                            (source.resolve() != target and
                             hashlib.sha256(target.read_bytes()).hexdigest() != digest)):
                        errors.append(f"{seg['id']} 实际独立驱动轨与审核的切段不同")
                    if scene.get("audio_file") and target == (root / scene["audio_file"]).resolve():
                        errors.append(f"{seg['id']} 独立驱动轨与成片音轨指向同一文件，双音轨未分开")
                    info = _wav_info(target)
                    if not info:
                        errors.append(f"{seg['id']} 独立驱动轨必须是 PCM WAV 以便采样级核对")
                    else:
                        frames, rate, _channels = info
                        want_sr = cut.get("sample_rate")
                        want_samples = cut.get("audio_driver_samples", cut.get("samples"))
                        if want_sr is not None and rate != want_sr:
                            errors.append(f"{seg['id']} 独立驱动采样率 {rate} 与清单 {want_sr} 不一致")
                        if want_samples is not None and frames != want_samples:
                            errors.append(f"{seg['id']} 独立驱动采样数 {frames} 与清单 {want_samples} 不一致")
                        if ("audio_driver_start_sample" in cut and "start_sample" in cut
                                and cut["audio_driver_start_sample"] != cut["start_sample"]):
                            errors.append(f"{seg['id']} 独立驱动起点样本与成片音轨不一致")
                        delivery = (root / scene["audio_file"]).resolve() if scene.get("audio_file") else None
                        if delivery is not None and delivery.is_relative_to(root) and delivery.suffix.lower() == ".wav":
                            dinfo = _wav_info(delivery)
                            if not dinfo:
                                errors.append(f"{seg['id']} 成片音轨不是可解析的 PCM WAV")
                            elif dinfo[0] != frames or dinfo[1] != rate:
                                errors.append(f"{seg['id']} 成片音轨与独立驱动的采样数/采样率不一致")
        audio = cut.get("audio_file") or cut.get("file")
        # A time-only legacy manifest may describe a silent dance. Once a cut
        # declares a track, check its binding even during instrumental breaks.
        if not (audio or manifest_driver or actual_driver or
                (board.get("singing") == "full" and cut.get("lyric_events")) or
                any(s.get("singing_cues") for s in seg["shots"])):
            continue
        actual = scene.get("audio_file")
        if not audio or not actual or scene["id"] != seg["id"]:
            errors.append(f"{seg['id']} 缺交付音轨或段号不一致")
            continue
        source = track_path(root, audio, cut.get("audio_sha256"))
        target = (root / actual).resolve()
        if (not source or not source.resolve().is_relative_to(root) or not target.is_relative_to(root)
                or not target.is_file() or not target.stat().st_size):
            errors.append(f"{seg['id']} 交付音轨不存在或越界")
            continue
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if (cut.get("audio_sha256", digest) != digest or
                (source.resolve() != target and hashlib.sha256(target.read_bytes()).hexdigest() != digest)):
            errors.append(f"{seg['id']} 实际音轨与审核的切段不同，须核对音源并重新对齐")
    prev_end = None
    for cut in cuts:
        if "start_sample" not in cut or "end_sample" not in cut:
            prev_end = None
            continue
        if cut["end_sample"] - cut["start_sample"] != cut.get("samples", cut["end_sample"] - cut["start_sample"]):
            errors.append(f"段 {cut.get('id', '?')} 起止样本与 samples 不一致")
        if prev_end is not None and cut["start_sample"] != prev_end:
            errors.append(f"段 {cut.get('id', '?')} 样本起点 {cut['start_sample']} 与前段终点 {prev_end} 不连续")
        prev_end = cut["end_sample"]
    return errors


def _span(event, fragment, aligned):
    """Only claim a character window when its source, occurrence and clock agree."""
    start, end = event["global_start"], event["global_end"]
    line, part = _key(event["text"]), _key(fragment)
    if not part or part not in line:
        raise ValueError("口型片段不在指定歌词中")
    if line == part:
        return start, end, "line"
    offset = line.find(part)
    rows = [r for r in aligned if _key(r["text"]) == line and r.get("start") is not None
            and abs(r["start"] - start) <= .001 and r.get("end") is not None and abs(r["end"] - end) <= .001]
    if line.rfind(part) == offset:
        chars = (rows[0].get("chars") if len(rows) == 1 else event.get("chars")) or []
        if len(chars) == len(line):
            window = chars[offset:offset + len(part)]
            if all(isinstance(c, list) and len(c) == 2 and start-.001 <= c[0] <= c[1] <= end+.001
                   for c in window) and all(a[0] <= b[0] for a, b in zip(window, window[1:])):
                return window[0][0], window[-1][1], "aligned_chars"
    return start, end, "line_only"


def _shot_at(shots, t):
    return next((i for i, s in enumerate(shots, 1) if s["start"] <= t < s["end"]), None)


def _prompt_cues(body):
    text = syntax.shot_field_text(body)
    shots = syntax.parse_shots(text).shots
    lines = text.splitlines()
    for i, shot in enumerate(shots):
        stop = shots[i+1].line-1 if i+1 < len(shots) else len(lines)
        for lyric in re.findall(r"<d>\s*\[[^\]]+\]\s*(.*?)</d>", "\n".join(lines[shot.line-1:stop]), re.S):
            yield shot.number, lyric.strip()


def project(root, board, bodies=None, *, only=None):
    try:
        return _project(root, board, bodies, only)
    except (TypeError, KeyError, IndexError, AttributeError, OSError, ArithmeticError) as exc:
        raise ValueError(f"歌词时钟或镜头字段不完整 {exc}") from exc


def _event_on_clock(event, cut):
    origin = cut["start"]
    return (all(math.isfinite(event[k]) and abs(event[k]+origin-event[g]) <= .0011
                for k, g in (("local_start", "global_start"), ("local_end", "global_end")))
            and 0 <= event["local_start"] < event["local_end"] <= cut["end"]-origin+.0011)


def _project(root, board, bodies, only):
    """Shared projection for authoring, local validation, independent review and Runner."""
    root = Path(root).resolve()
    mode = board.get("singing")
    segments = board.get("segments", [])
    declared = any(s.get("singing_cues") for seg in segments for s in seg["shots"])
    if mode not in (None, "none", "selected", "full"):
        raise ValueError("storyboard.singing 须为 none / selected / full")
    manifest = _read(root, "task/cuts_manifest.json")
    cuts = manifest.get("segments", [])
    role = (manifest.get("meta") or {}).get("driver_role") or "unspecified"
    exposure = []
    for n, seg in enumerate(segments, 1):
        if (only is not None and only != n) or n > len(cuts):
            continue
        cut = cuts[n-1]
        for number, shot in enumerate(seg["shots"], 1):
            lines = [i for i, event in enumerate(cut.get("lyric_events") or [], 1)
                     if event.get("local_start") is not None and event.get("local_end") is not None
                     and event["local_start"] < shot.get("end", 0)
                     and event["local_end"] > shot.get("start", 0)]
            if lines:
                exposure.append({"segment": seg["id"], "shot": number, "lines": lines,
                                 "size": shot.get("size"),
                                 "driver": role if cut.get("audio_driver_file") else "delivery_or_unknown"})
    driver_facts = {"driver_role": role, "driver_sha256": (manifest.get("meta") or {}).get("driver_sha256"),
                    "source_sha256": (manifest.get("meta") or {}).get("source_sha256"),
                    "tracks": [{k: c.get(k) for k in ("id", "seg", "start", "end", "file", "audio_file",
                               "start_sample", "end_sample", "sample_rate", "samples",
                               "audio_driver_file", "audio_driver_sha256",
                               "audio_sha256", "audio_driver_start_sample", "audio_driver_samples",
                               "lyric_events")} for c in cuts]}
    if mode == "none" and not declared:
        errors = []
        if cuts and len(cuts) != len(segments):
            errors.append("cuts_manifest 与 storyboard 段数不一致")
        for n, (seg, cut) in enumerate(zip(segments, cuts), 1):
            if only is not None and only != n:
                continue
            events = cut.get("lyric_events") or []
            if "start" in cut and "end" in cut:
                if abs(cut["end"] - cut["start"] - seg["seconds"]) > .0011:
                    errors.append(f"{seg['id']} 音轨时长与分镜不一致")
                for i, event in enumerate(events, 1):
                    if not _event_on_clock(event, cut):
                        errors.append(f"{seg['id']} 歌词 {i} 全局与段内时间不一致")
            body = (bodies or {}).get(n)
            for _shot, text in (_prompt_cues(body) if body else []):
                key = _key(text)
                if key and any(key in _key(event["text"]) for event in events):
                    errors.append(f"{seg['id']} singing=none 但正文含原唱歌词唱句 <d>")
        warnings = []
        if exposure:
            warnings.append("纯舞与原唱时段重叠。核对表演者是否会被读作演唱，按舞句选择表情、视线和身体覆盖。")
            if any(r["driver"] not in ("instrumental", "rhythm") for r in exposure):
                warnings.append("人声条件可能诱发表演歧义。可评估同源伴奏驱动，原混音交付；声明不证明已去除人声。")
        return {"policy": "none", "cues": [], "errors": errors, "warnings": warnings,
                "vocal_overlap": exposure,
                "source_sha256": hashlib.sha256(json.dumps(driver_facts, sort_keys=True).encode()).hexdigest()}
    if not declared and mode is None and not any(c.get("lyric_events") for c in cuts):
        return {}
    srt = (manifest.get("meta") or {}).get("srt") or "lyrics_aligned.srt"
    stem = Path(srt).stem
    aligned = _read(root, f"task/{stem}.align.json").get("rows", [])
    errors, cues, warnings = [], [], []
    if declared and mode != "selected":
        errors.append("singing_cues 仅用于 storyboard.singing=selected")
    if mode and len(cuts) != len(segments):
        errors.append("cuts_manifest 与 storyboard 段数不一致")
    if mode == "selected" and not declared:
        errors.append("selected 需要在实际起唱镜声明 singing_cues")
    facts = []
    for n, seg in enumerate(segments, 1):
        if only is not None and n != only:
            continue
        sid, shots = seg["id"], seg["shots"]
        cut = cuts[n-1] if n <= len(cuts) else {}
        events = cut.get("lyric_events") or []
        origin = cut.get("start", 0)
        facts.append({k: cut.get(k) for k in ("id", "seg", "start", "end", "audio_file", "file",
                                             "audio_sha256", "lyric_events")})
        if mode and "start" in cut and n > 1 and n <= len(cuts) and abs(cut["start"] - cuts[n-2]["end"]) > .0011:
            errors.append(f"{sid} 音轨时间窗与前段不连续")
        if mode == "full" and cut.get("lyrics") and len(events) != len(cut["lyrics"]):
            errors.append(f"{sid} 歌词与已对齐事件数量不一致")
        if mode and (cut.get("seg", n) != n or cut.get("id", sid) not in (sid, f"S{n:02d}")
                     or "start" not in cut or "end" not in cut
                     or abs(cut["end"] - origin - seg["seconds"]) > .0011):
            errors.append(f"{sid} 歌词段号或切割时间窗不符")
        for i, e in enumerate(events, 1):
            if not _event_on_clock(e, cut):
                errors.append(f"{sid} 歌词 {i} 全局与段内时间不一致")
        selected = [(i, c["line"], c.get("text")) for i, shot in enumerate(shots, 1)
                    for c in shot.get("singing_cues", [])]
        if mode == "full":
            selected = [(_shot_at(shots, e["local_start"]), i, None) for i, e in enumerate(events, 1)]
        body = (bodies or {}).get(n)
        actual = list(_prompt_cues(body)) if body is not None else []
        prompt_shots = syntax.parse_shots(syntax.shot_field_text(body)).shots if body else []
        boundaries = [0] + [s.timestamp_ms / 1000 for s in prompt_shots[1:] if s.timestamp_ms is not None]
        boundaries.append(seg.get("seconds", 0))
        if mode is None:
            # Legacy <d> may be speech. Only diagnose uniquely identifiable song fragments.
            selected = []
            for shot, text in actual:
                matches = [i for i, e in enumerate(events, 1) if _key(text) and _key(text) in _key(e["text"])]
                if len(matches) == 1:
                    selected.append((shot, matches[0], text))
                else:
                    warnings.append(f"{sid} Shot {shot} 发声用途或同词出现位置不明确，须人工核对")
        expected = []
        for shot, number, fragment in selected:
            if type(number) is not int or not 1 <= number <= len(events):
                errors.append(f"{sid} 无对应歌词 {number}")
                continue
            event = events[number-1]
            text = event["text"] if fragment is None else fragment
            try:
                a, b, precision = _span(event, text, aligned)
            except ValueError as exc:
                errors.append(f"{sid} 歌词 {number} {exc}")
                continue
            lo, hi = round(a-origin, 3), round(b-origin, 3)
            first = _shot_at(shots, lo)
            crossed = [j for j, s in enumerate(shots, 1) if s["start"] < hi and s["end"] > lo]
            cue = dict(segment=sid, line=number, text=text, precision=precision, local=[lo, hi],
                       global_seconds=[round(a, 3), round(b, 3)], shot=shot, overlaps=crossed)
            if body and len(boundaries) == len(prompt_shots)+1 and shot and 1 <= shot <= len(prompt_shots):
                begin, finish = boundaries[shot-1:shot+1]
                cue["prompt_window"] = [begin, finish]
                if hi <= begin or lo >= finish or (mode and precision != "line_only" and lo < begin):
                    errors.append(f"{sid} 歌词 {number} 与正文 Shot {shot} 时间 {begin}–{finish}s 不符")
            cues.append(cue)
            if precision == "line_only":
                warnings.append(f"{sid} 歌词 {number} 只有整句范围，片段起点待核")
            if shot not in crossed or (precision != "line_only" and shot != first):
                msg = f"{sid} 歌词 {number} 段内 {lo}–{hi}s 与 Shot {shot} 不符，核对 Shot {crossed}"
                (errors if mode else warnings).append(msg)
            if len(crossed) > 1:
                warnings.append(f"{sid} 歌词 {number} 跨镜 {crossed}，核对续唱或有意切离")
            expected.append((shot, _key(text)))
        if mode and len(selected) != len(set(selected)):
            errors.append(f"{sid} 同一唱句重复声明")
        if body is not None and mode in ("selected", "full"):
            for shot, text in actual:
                if (_key(text) and any(_key(text) in _key(event["text"]) for event in events)
                        and (shot, _key(text)) not in expected):
                    warnings.append(f"{sid} Shot {shot} 出现未分配的歌词同文发声，核对表演对白或误唱")
        if body is not None and mode in ("selected", "full") and expected:
            authored = [(shot, _key(text)) for shot, text in actual]
            # Permit unrelated spoken dialogue. Require ordered, distinct singing blocks.
            it = iter(authored)
            for pair in expected:
                if not any(item == pair for item in it):
                    errors.append(f"{sid} Shot {pair[0]} 缺少对应唱句 <d> 或顺序不符")
            if any(authored.count(pair) > expected.count(pair) for pair in set(expected)):
                errors.append(f"{sid} 重复起唱，核对跨镜接续")
    if only is None and mode == "full" and not cues:
        errors.append("full 缺少带时钟的 lyric_events")
    if cues and role in ("instrumental", "rhythm"):
        warnings.append("唱句与非人声驱动声明并存，核对实际驱动及后期对齐安排。")
    return {"policy": mode or "legacy", "cues": cues, "errors": errors, "warnings": warnings,
            "vocal_overlap": exposure,
            "source_sha256": hashlib.sha256(json.dumps([facts, aligned, driver_facts], ensure_ascii=False, sort_keys=True,
                                                       separators=(",", ":")).encode()).hexdigest()}
