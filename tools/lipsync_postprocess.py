"""Prepare and run dedicated lip-sync postprocess for selected singing shots.

The H3 global audio condition does not guarantee phoneme-level mouth sync.  This
tool only prepares/runs the per-shot postprocess layer; it never claims a run
when the external engine or models are missing.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_video(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,r_frame_rate,nb_frames", "-show_entries", "format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8")
    if out.returncode:
        raise SystemExit(f"ffprobe 失败：{out.stderr[-300:]}")
    data = json.loads(out.stdout)
    stream = data["streams"][0]
    num, den = stream.get("r_frame_rate", "24/1").split("/")
    fps = float(num) / float(den)
    frames = stream.get("nb_frames")
    if not frames or str(frames).isdigit() is False:
        frames = round(float(data["format"]["duration"]) * fps)
    return {"width": int(stream["width"]), "height": int(stream["height"]),
            "fps": fps, "frames": int(frames), "duration": float(data["format"]["duration"])}


def wav_rate(path):
    import wave
    with wave.open(str(path), "rb") as w:
        return w.getframerate(), w.getnframes()


def _read_json(path, default=None):
    if not path.is_file():
        return {} if default is None else default
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _key(text):
    return "".join(c for c in str(text) if c.isalnum()).lower()


def _cue_window(cut, cue, aligned):
    events = cut.get("lyric_events") or []
    line = cue.get("line")
    if not isinstance(line, int) or not 1 <= line <= len(events):
        return None
    event = events[line - 1]
    start, end = event["local_start"], event["local_end"]
    fragment = cue.get("text")
    if not fragment:
        return start, end
    line_key, part_key = _key(event["text"]), _key(fragment)
    if not part_key or part_key not in line_key:
        return start, end
    if line_key == part_key:
        return start, end
    offset = line_key.find(part_key)
    rows = [r for r in aligned if _key(r.get("text")) == line_key
            and r.get("start") is not None and abs(r["start"] - event["global_start"]) <= 0.001]
    if line_key.find(part_key) == line_key.rfind(part_key) and len(rows) == 1:
        chars = rows[0].get("chars") or event.get("chars") or []
        if len(chars) == len(line_key):
            window = chars[offset:offset + len(part_key)]
            if all(isinstance(c, list) and len(c) == 2 for c in window):
                return window[0][0] - cut["start"], window[-1][1] - cut["start"]
    return start, end


def resolve_engine(args):
    app_dir = Path(args.facefusion_dir).expanduser() if args.facefusion_dir else None
    if app_dir is None:
        env = os.environ.get("FACEFUSION_DIR")
        app_dir = Path(env) if env else Path(r"D:\Users\Administrator\StudioProjects\facefusion")
    script = app_dir / "facefusion.py"
    python = args.facefusion_python or sys.executable
    missing = []
    if not script.is_file():
        missing.append(f"FaceFusion 入口不存在：{script}")
    model = args.model or "edtalk_256"
    model_hits = []
    assets = app_dir / ".assets" / "models"
    if assets.is_dir():
        model_hits = [p for p in assets.rglob("*") if p.is_file() and model.lower().split("_")[0] in p.name.lower()]
    if not model_hits:
        missing.append(f"FaceFusion 模型缺失：{model}（{assets}）")
    probe = subprocess.run([python, "-c", "import cv2, onnxruntime"], capture_output=True, text=True)
    if probe.returncode:
        missing.append(f"FaceFusion Python 依赖缺失（cv2/onnxruntime）：{probe.stderr.strip()[-200:]}")
    return {"name": "facefusion", "dir": str(app_dir), "script": str(script),
            "python": python, "processor": "lip_syncer", "model": model,
            "weight": float(args.weight), "extra_args": list(args.extra_arg or []),
            "missing": missing, "ready": not missing}


def build_plan(root, video, engine, pad):
    board = _read_json(root / "task/storyboard.json")
    manifest = _read_json(root / "task/cuts_manifest.json")
    if board.get("singing") not in ("selected", "full"):
        raise SystemExit("storyboard.singing 不是 selected/full，没有专用口型镜头")
    cuts = manifest.get("segments") or []
    srt = (manifest.get("meta") or {}).get("srt") or "lyrics_aligned.srt"
    aligned = _read_json(root / "task" / (Path(srt).stem + ".align.json")).get("rows", [])
    info = probe_video(video)
    fps = info["fps"]
    driver = root / (manifest.get("meta", {}).get("driver_source") or "assets/audio/_vocals48k.wav")
    if not driver.is_file():
        raise SystemExit(f"干声驱动音频不存在：{driver}")
    sr, _ = wav_rate(driver)
    shots = []
    for n, seg in enumerate(board.get("segments") or [], 1):
        cut = cuts[n - 1] if n <= len(cuts) else {}
        seg_start = float(cut.get("start", sum(float(s.get("seconds") or 0)
                                               for s in (board.get("segments") or [])[:n - 1])))
        for shot_no, shot in enumerate(seg.get("shots") or [], 1):
            for cue in shot.get("singing_cues") or []:
                win = _cue_window(cut, cue, aligned)
                if not win:
                    continue
                cue_s, cue_e = win
                local_s = max(float(shot["start"]), cue_s - pad)
                local_e = min(float(shot["end"]), cue_e + pad)
                if local_e - local_s < 0.25:
                    continue
                sf, ef = int(round((seg_start + local_s) * fps)), int(round((seg_start + local_e) * fps))
                if ef <= sf or ef > info["frames"] + 1:
                    raise SystemExit(f"{seg['id']} Shot {shot_no} 窗口越界：{sf}-{ef}")
                shots.append({
                    "id": f"{seg['id']}-SH{shot_no:02d}",
                    "segment": seg["id"], "shot": shot_no,
                    "line": cue.get("line"), "text": cue.get("text") or "",
                    "local_start": round(local_s, 6), "local_end": round(local_e, 6),
                    "global_start": round(seg_start + local_s, 6),
                    "global_end": round(seg_start + local_e, 6),
                    "start_frame": sf, "end_frame": ef, "frames": ef - sf,
                    "audio_start_sample": round((seg_start + local_s) * sr),
                    "audio_end_sample": round((seg_start + local_e) * sr),
                })
    plan = {
        "schema": "lipsync-plan/v1",
        "project": str(root),
        "source_video": str(video.relative_to(root)).replace("\\", "/") if video.is_relative_to(root) else str(video),
        "source_video_sha256": sha256_file(video),
        "video": {**info, "fps": round(fps, 6)},
        "audio_driver": str(driver.relative_to(root)).replace("\\", "/") if driver.is_relative_to(root) else str(driver),
        "audio_driver_sha256": sha256_file(driver),
        "audio_delivery": str(root / (manifest.get("meta", {}).get("source") or "assets/audio/Get Gone.m4a")),
        "audio_sample_rate": sr,
        "engine": engine,
        "status": "ready" if engine["ready"] else "prepared_blocked",
        "shots": shots,
    }
    return plan


def _run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise RuntimeError(f"命令失败：{' '.join(map(str, cmd))}\n{r.stderr[-600:]}")
    return r


def prepare_clips(root, plan):
    video = root / plan["source_video"] if not Path(plan["source_video"]).is_absolute() else Path(plan["source_video"])
    driver = root / plan["audio_driver"] if not Path(plan["audio_driver"]).is_absolute() else Path(plan["audio_driver"])
    outdir = root / "output/lipsync"
    indir = outdir / "inputs"
    indir.mkdir(parents=True, exist_ok=True)
    fps = plan["video"]["fps"]
    sr = plan["audio_sample_rate"]
    for shot in plan["shots"]:
        stem = shot["id"].lower()
        clip = indir / f"{stem}.mp4"
        audio = indir / f"{stem}.wav"
        _run(["ffmpeg", "-y", "-v", "error", "-ss", f"{shot['start_frame'] / fps:.6f}",
              "-i", str(video), "-frames:v", str(shot["frames"]), "-an", "-r", f"{fps}",
              "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p",
              str(clip)])
        _run(["ffmpeg", "-y", "-v", "error", "-i", str(driver), "-af",
              f"atrim=start_sample={shot['audio_start_sample']}:end_sample={shot['audio_end_sample']},asetpts=PTS-STARTPTS",
              "-ar", str(sr), "-ac", "2", "-c:a", "pcm_s16le", str(audio)])
        shot["clip_in"] = str(clip.relative_to(root)).replace("\\", "/")
        shot["audio_in"] = str(audio.relative_to(root)).replace("\\", "/")
        shot["clip_in_sha256"] = sha256_file(clip)
        shot["audio_in_sha256"] = sha256_file(audio)
    plan["status"] = "ready" if plan["engine"]["ready"] else "prepared_blocked"
    return plan


def _encode_part(video, start_frame, frames, fps, dst):
    _run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start_frame / fps:.6f}",
          "-i", str(video), "-frames:v", str(frames), "-an", "-r", f"{fps}",
          "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p",
          str(dst)])


def assemble_video(root, plan):
    """Replace only lip-sync windows in the source video and keep its audio stream."""
    video = root / plan["source_video"] if not Path(plan["source_video"]).is_absolute() else Path(plan["source_video"])
    outdir = root / "output/lipsync"
    parts_dir = outdir / "parts"
    if parts_dir.is_dir():
        shutil.rmtree(parts_dir)
    parts_dir.mkdir(parents=True, exist_ok=True)
    fps, total = plan["video"]["fps"], plan["video"]["frames"]
    shots = sorted(plan["shots"], key=lambda s: s["start_frame"])
    parts, cursor = [], 0
    for shot in shots:
        if shot["start_frame"] > cursor:
            dst = parts_dir / f"gap_{cursor:06d}.mp4"
            _encode_part(video, cursor, shot["start_frame"] - cursor, fps, dst)
            parts.append(dst)
        clip = root / shot["clip_out"]
        got = probe_video(clip)
        if got["frames"] != shot["frames"]:
            raise RuntimeError(f"{shot['id']} 输出帧数 {got['frames']} != {shot['frames']}")
        dst = parts_dir / f"lip_{shot['start_frame']:06d}.mp4"
        _encode_part(clip, 0, shot["frames"], fps, dst)
        parts.append(dst)
        cursor = shot["end_frame"]
    if cursor < total:
        dst = parts_dir / f"gap_{cursor:06d}.mp4"
        _encode_part(video, cursor, total - cursor, fps, dst)
        parts.append(dst)
    if not parts:
        raise RuntimeError("lipsync_plan 没有可拼装的镜头")
    listing = parts_dir / "concat.txt"
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    video_only = parts_dir / "video_only.mp4"
    _run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
          "-c", "copy", str(video_only)])
    final = outdir / "merged_lipsynced.mp4"
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(video_only), "-i", str(video),
          "-map", "0:v:0", "-map", "1:a:0?", "-c:v", "copy", "-c:a", "copy",
          str(final)])
    got = probe_video(final)
    if abs(got["frames"] - total) > 1:
        raise RuntimeError(f"拼装成片帧数 {got['frames']} != 源视频 {total}")
    plan["output_video"] = str(final.relative_to(root)).replace("\\", "/")
    plan["output_video_sha256"] = sha256_file(final)
    plan["status"] = "completed"
    return plan


def run_engine(root, plan):
    eng = plan["engine"]
    if not eng.get("ready"):
        print("LIPSYNC BLOCKED: " + "；".join(eng.get("missing") or ["未知缺失"]), file=sys.stderr)
        return 3
    outdir = root / "output/lipsync"
    for shot in plan["shots"]:
        clip_in = root / shot["clip_in"]
        audio_in = root / shot["audio_in"]
        clip_out = outdir / "lipsynced" / f"{shot['id'].lower()}.mp4"
        clip_out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [eng["python"], eng["script"], "headless-run", "-s", str(audio_in), "-t", str(clip_in),
               "-o", str(clip_out), "--processors", eng["processor"],
               "--lip-syncer-model", eng["model"], "--lip-syncer-weight", str(eng["weight"]),
               *eng.get("extra_args", [])]
        _run(cmd, cwd=eng["dir"])
        got = probe_video(clip_out)
        if got["frames"] != shot["frames"]:
            raise RuntimeError(f"{shot['id']} lip-sync 输出帧数 {got['frames']} != 输入 {shot['frames']}")
        shot["clip_out"] = str(clip_out.relative_to(root)).replace("\\", "/")
        shot["clip_out_sha256"] = sha256_file(clip_out)
    assemble_video(root, plan)
    return 0


def main():
    ap = argparse.ArgumentParser(description="选唱歌句镜头的专用 lip-sync 后处理：方案、切片与引擎运行")
    ap.add_argument("command", choices=["plan", "prepare", "run", "check"])
    ap.add_argument("--project", required=True)
    ap.add_argument("--video", help="输入视频（默认 output/merged.mp4）")
    ap.add_argument("--facefusion-dir")
    ap.add_argument("--facefusion-python")
    ap.add_argument("--model", default="edtalk_256")
    ap.add_argument("--weight", type=float, default=0.5)
    ap.add_argument("--pad", type=float, default=0.2)
    ap.add_argument("--extra-arg", action="append", default=[])
    args = ap.parse_args()
    root = Path(args.project).expanduser().resolve()
    plan_path = root / "task/lipsync_plan.json"
    if args.command == "check":
        plan = _read_json(plan_path)
        if plan.get("schema") != "lipsync-plan/v1":
            print("LIPSYNC CHECK FAILED: task/lipsync_plan.json 缺失或 schema 不符", file=sys.stderr)
            return 1
        bad = []
        for shot in plan.get("shots", []):
            for key in ("clip_in", "audio_in"):
                if not shot.get(key) or not (root / shot[key]).is_file():
                    bad.append(f"{shot['id']} 缺少 {key}")
            if not shot.get("clip_out") or not (root / shot["clip_out"]).is_file():
                bad.append(f"{shot['id']} 尚未运行 lip-sync（状态 {plan.get('status')}）")
        if plan.get("status") == "completed":
            ov = plan.get("output_video")
            if not ov or not (root / ov).is_file():
                bad.append(f"lip-sync 状态 completed 但缺少拼装成片 {ov}")
            if ov and plan.get("output_video_sha256") and (root / ov).is_file() and sha256_file(root / ov) != plan["output_video_sha256"]:
                bad.append(f"{ov} 与 lip-sync 计划记录的哈希不一致")
        if bad:
            print("LIPSYNC CHECK: " + "；".join(bad[:12]), file=sys.stderr)
            return 1
        print(f"LIPSYNC CHECK OK: {len(plan['shots'])} shots, status={plan.get('status')}")
        return 0
    video = Path(args.video).expanduser() if args.video else root / "output/merged.mp4"
    if not video.is_absolute():
        video = (root / video).resolve()
    if args.command == "run":
        plan = _read_json(plan_path)
        if plan.get("schema") != "lipsync-plan/v1":
            raise SystemExit("先执行 prepare 生成 task/lipsync_plan.json")
        code = run_engine(root, plan)
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return code
    engine = resolve_engine(args)
    plan = build_plan(root, video, engine, args.pad)
    if args.command == "prepare":
        plan = prepare_clips(root, plan)
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"LIPSYNC {args.command.upper()}: {len(plan['shots'])} shots, status={plan['status']}")
    if engine.get("missing"):
        print("missing: " + "；".join(engine["missing"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())