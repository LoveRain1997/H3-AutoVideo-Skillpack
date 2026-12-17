"""Offline Tela 16 GB calibration plan and evidence checks. Never submit a render."""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import secrets
import shutil
import subprocess
import sys


CASES = {"base": "基线", "1p2mp": "1.2 MP", "decode-fp16": "FP16 解码", "spark-off": "关闭 Spark"}


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    h = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def text_hash(value):
    return sha256(value.encode("utf-8")).hexdigest()


def plan(repo, cfg, seed):
    if not 1 <= seed <= 4294967295:
        raise ValueError("请用非零固定 seed（1 至 4294967295）。Tela 0.5.22 CLI 会随机化 0。")
    if cfg.get("engine") != "tela" or not cfg.get("scenes"):
        raise ValueError("需要已有分段的 Tela project.json")
    runner = runpy.run_path(str(repo / "runner/run_all.py"))
    frames = runner["frames_from_seconds"](2, 24)
    ref = load(repo / "templates/tela/profiles.json")["official_defaults"]["ref2va"]
    tier = ref["tiers"]["nvfp4_16gb"]
    jobs = cfg["scenes"]
    longest = max(jobs, key=lambda j: float(j["seconds"]))
    cases = {}
    for name in CASES:
        mp = 1.2 if name == "1p2mp" else 1.0
        w, h = runner["resolve_size"]({"megapixels": mp, "aspect_ratio": "9:16"}, align=32)
        cases[name] = dict(width=w, height=h, frames=frames, seed=seed, model=tier["checkpoint"],
                           quant=tier["quant"].replace("dec=int8", "dec=fp16") if name == "decode-fp16" else tier["quant"],
                           lora=tier["lora"], spark="off" if name == "spark-off" else "on",
                           audio="forced" if jobs[0].get("audio_file") else "generate",
                           crf=16, pix_fmt="yuv420p", fps=24,
                           **{k: ref[k] for k in ("steps", "cfg", "sampler", "shift", "knots")})
    return {"profile": "Blackwell 16GB · Tela 0.5.22 · NVFP4 Ref2VA", "cases": cases,
            "first_job": jobs[0]["id"], "comparison_frames": 24, "audio_cut_s": 2.4,
            "project_checkpoint": cfg.get("tela_checkpoint"), "project_quant": cfg.get("tela_quant"),
            "longest": {"id": longest["id"], "requested_seconds": longest["seconds"],
                        "frames": runner["frames_from_seconds"](longest["seconds"], 24)},
            "execution": "NOT_RUN", "calibration_only": True, "requirements": [
                "确认用户授权、GPU 空闲、引擎锁、能力决策、LoRA 授权、权重、执行回执和 preflight",
                "用 resolve-ref2va 核实 16GB NVFP4 档。不同主干需独立构建并验证，不覆盖原工程",
                "复用首段实际提示词和参考图，固定非零 seed。临时目录 single_pass，OOM 记录失败",
                "原生 56 帧载入检查，比较同一秒，最长段和合并版另验。不可由性能推断画质"]}


def media(path):
    proc = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                           "-show_streams", "-show_entries", "format_tags=comment",
                           "-of", "json", str(path)], capture_output=True, timeout=45)
    if proc.returncode:
        raise ValueError("ffprobe 无法读取 " + path.name)
    doc = json.loads(proc.stdout)
    streams = doc["streams"]
    video = next(s for s in streams if s["codec_type"] == "video")
    audio = next((s for s in streams if s["codec_type"] == "audio"), {})
    meta = json.loads(doc.get("format", {}).get("tags", {}).get("comment") or "{}")
    if not isinstance(meta, dict):
        raise ValueError("没有可核验的 Tela 元数据")
    spec = {k: video.get(k) for k in ("width", "height", "avg_frame_rate", "r_frame_rate",
                                        "nb_frames", "duration", "codec_name", "pix_fmt", "start_time")}
    spec["audio"] = {k: audio.get(k) for k in ("codec_name", "sample_rate", "channels", "duration", "start_time")}
    return meta, spec


def log_facts(log):
    def find(pattern):
        m = re.search(pattern, log)
        return m.group(1).strip() if m else None
    perf = find(r"\[tela:perf\] ([^\r\n]+)") or ""
    return {"gpu": find(r"gpu\s+([^|\n]+)\|"), "attention": find(r"attention\s+([^\n]+)"),
            "decoder": find(r"decode video_vae: .*?\(ViT3DDecoder (\w+)\)"),
            "schedule": find(r"schedule source=([^\n]+)"), "audio": find(r"audio_refs ([^\n]+)"),
            "window": find(r"window: ([^\n]+)"), "lora": find(r"LoRAs\s+([^\n]+)"),
            "perf": {k: float(v) for k, v in re.findall(r"\b(total|dit|enc|vae|peak_vram)=([\d.]+)", perf)},
            "oom": bool(re.search(r"\bOOM\b|out of memory|cudaErrorMemoryAllocation", log, re.I))}


def verify(meta, spec, facts, expected):
    errors = []
    def require(ok, name):
        if not ok:
            errors.append(name)
    for key in ("model", "width", "height", "frames", "cfg", "crf", "seed"):
        require(meta.get(key) == expected[key], key)
    require(meta.get("tela_version") == "0.5.22", "tela_version")
    options = meta.get("options", [])
    for key in ("sampler", "shift", "knots", "lora", "spark", "quant"):
        values = [x.split("=", 1)[1] for x in options if x.startswith(key + "=")]
        require(values == (expected[key].split(",") if key == "quant" else [expected[key]]), key)
    require(all(x == "steps=6" for x in options if x.startswith("steps=")), "steps")
    require("explicit --knots steps=6 shift=6/3" in (facts["schedule"] or ""), "effective_schedule")
    require("1.0 branch" in (facts["lora"] or ""), "branch")
    require(facts["decoder"] == expected["quant"].split("dec=")[-1], "decoder")
    require((facts["attention"] or "").startswith("Spark" if expected["spark"] == "on" else "dense"), "attention")
    require("rendering single-pass" in (facts["window"] or ""), "single_pass")
    require(not facts["oom"], "OOM")
    require(bool(re.search(r"sm_12[01], (15|16)\.", facts["gpu"] or "")), "gpu")
    require((spec["width"], spec["height"]) == (expected["width"], expected["height"]), "size")
    require(spec["avg_frame_rate"] == spec["r_frame_rate"] == "24/1" and int(spec["nb_frames"]) == expected["frames"]
            and abs(float(spec["duration"]) - expected["frames"]/24) < .001, "timing")
    require(spec["codec_name"] == "h264" and spec["pix_fmt"] == "yuv420p", "encoding")
    audio = spec["audio"]
    require((audio["codec_name"], audio["sample_rate"], audio["channels"]) == ("aac", "48000", 2)
            and abs(float(audio["duration"]) - float(spec["duration"])) <= 1/24, "audio_stream")
    if expected["audio"] == "forced":
        require("count=1 mode=forced" in (facts["audio"] or ""), "audio_mode")
    return errors


def invariant(meta):
    # Preserve every other option, including reference order. Only remove the three trial axes.
    common = {k: v for k, v in meta.items() if k not in ("width", "height", "size", "options", "seed")}
    common["options"] = [x for x in meta.get("options", [])
                         if not x.startswith(("spark=", "quant=vae-video-dec="))]
    return text_hash(json.dumps(common, sort_keys=True))


def artifact(path, expected, inputs, measurements):
    log_path = path.with_name("render_" + path.stem[len("nvfp4_"):] + ".log")
    row = {"file": str(path), "log": str(log_path), "exit_code": None, "wall_s": None, "errors": []}
    try:
        log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
        facts = log_facts(log)
        row.update(facts)
        if not path.is_file():
            row["errors"].append("OOM" if facts["oom"] else "MISSING_OUTPUT")
            return row
        sha = digest(path)
        row.update(sha256=sha, bytes=path.stat().st_size)
        measurement = measurements.get(sha, {})
        row.update({k: measurement.get(k) for k in ("wall_s", "exit_code")})
        meta, spec = media(path)
        prompt = text_hash(meta.get("prompt", ""))
        row.update(spec=spec, seed=meta.get("seed"), version=meta.get("tela_version"),
                   prompt_sha256=prompt, invariant_sha256=invariant(meta), options=meta.get("options"))
        errors = row["errors"]
        errors.extend(verify(meta, spec, facts, expected))
        if prompt != inputs["prompt_sha256"]:
            errors.append("PROJECT_PROMPT_MISMATCH")
        if not log or not re.search(r"out=[^\r\n]*[\\/]" + re.escape(path.name) + r"(?:\s|$)", log):
            errors.append("LOG_UNBOUND")
        if row["exit_code"] not in (0, None):
            errors.append("RENDER_FAILED")
        if [Path(x).resolve() for x in meta.get("refs", [])] != inputs["paths"]:
            errors.append("REF_BINDING")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, StopIteration, subprocess.TimeoutExpired) as exc:
        row["errors"].append("UNVERIFIED " + str(exc))
    return row


def collect(repo, root, samples, seed, measurements=None):
    cfg = load(root / "project.json")
    matrix = plan(repo, cfg, seed)
    first = cfg["scenes"][0]
    refs = [(root / x).resolve() for x in first.get("ref_files", [])]
    audio = samples / "audio_2s.wav" if first.get("audio_file") else None
    paths = ([audio] if audio else []) + refs
    inputs = {"prompt_sha256": text_hash(first["prompt"]), "paths": paths,
              "hashes_at_inspection": {str(x): digest(x) if x.is_file() else None for x in paths}}
    if audio:
        source = root / first["audio_file"]
        inputs["source_audio_sha256"] = digest(source) if source.is_file() else None
    record = Path(measurements) if measurements else samples / "measurements.json"
    declared = load(record) if measurements or record.exists() else {}
    runs = declared.get("runs", {})
    rows = {key: artifact(samples / f"nvfp4_{key}.mp4", expected, inputs, runs)
            for key, expected in matrix["cases"].items()}
    del inputs["paths"]
    inputs["historical_hashes_verified"] = declared.get("input_hashes") == inputs["hashes_at_inspection"]
    baseline = rows["base"]
    for row in rows.values():
        if row.get("invariant_sha256") != baseline.get("invariant_sha256"):
            row["errors"].append("OTHER_CHANGES")
        if row.get("gpu") != baseline.get("gpu"):
            row["errors"].append("GPU_CHANGED")
    issues = sorted({e for row in rows.values() for e in row["errors"]})
    if len({r.get("seed") for r in rows.values()}) != 1:
        issues.append("SEED_MISMATCH")
    if not refs or not all(inputs["hashes_at_inspection"].values()):
        issues.append("INPUT_FILES_MISSING")
    if any(r["exit_code"] is None for r in rows.values()):
        issues.append("EXIT_CODE_UNKNOWN")
    if not inputs["historical_hashes_verified"]:
        issues.append("HISTORICAL_INPUT_HASHES_UNVERIFIED")
    return {"schema": "tela-quality-probe/v1", "test_id": samples.name,
            "checked_at": datetime.now(timezone.utc).isoformat(), "project": str(root),
            "declared_environment": {k: declared.get(k) for k in ("date", "skill_version", "commit", "driver")},
            "plan": matrix, "inputs": inputs, "samples": rows,
            "comparison": "UNVERIFIED" if issues else "MATCHED", "issues": issues,
            "review": {"visual": "NOT_REVIEWED", "longest": "UNVERIFIED", "merged": "UNVERIFIED",
                       "conclusion": None, "limitations": "短样片仅用于技术核对，性能和文件大小不代表画质。"}}


def export(report, dest, root):
    if dest == root or any(dest.is_relative_to(root / folder) for folder in ("segments", "output", "runs")):
        raise ValueError("探测报告请放独立目录，禁止写入正式产物路径")
    dest.mkdir(parents=True, exist_ok=False)
    if all("spec" in r and r["spec"]["nb_frames"] == "56" for r in report["samples"].values()):
        keys = list(CASES)
        secrets.SystemRandom().shuffle(keys)
        for label, key in zip("ABCD", keys):
            row = report["samples"][key]
            shutil.copyfile(row["file"], dest / f"{label}.mp4")
            row["blind_id"] = label
        status = "对照条件未满足，仅可观察" if report["issues"] else "参数核对一致，待人工评审"
        html = Path(__file__).with_name("tela_quality_review.html").read_text(encoding="utf8")
        (dest / "index.html").write_text(html.replace("{{status}}", status), encoding="utf8")
    (dest / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")


def main(args, repo):
    root = Path(args.project).resolve()
    try:
        if not args.samples:
            if args.out or args.measurements:
                raise ValueError("--out / --measurements 需要指定 --samples 样片目录")
            data = plan(repo, load(root / "project.json"), args.seed)
        else:
            if not shutil.which("ffprobe"):
                raise ValueError("需要 FFprobe，请检查 FFmpeg 安装和 PATH")
            samples = Path(args.samples).resolve()
            data = collect(repo, root, samples, args.seed, args.measurements)
            if args.out:
                export(data, Path(args.out).resolve(), root)
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 1 if data.get("issues") else 0
    except (ValueError, OSError, TypeError, KeyError, AttributeError, IndexError) as exc:
        print(f"画质探测失败，检查工程、素材与独立输出目录。{exc}", file=sys.stderr)
        return 2
