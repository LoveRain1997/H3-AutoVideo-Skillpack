# -*- coding: utf-8 -*-
"""
separate_voice.py — 本地 demucs 人声分离：htdemucs → vocals.wav → 16k mono。

不调用云端；模型首次运行由 demucs 自动下载。输出 sep_result.json 记录模型、设备、
输入、输出与命令，便于复现。

用法：
  python separate_voice.py --audio song.mp3 --out-wav voice_16k.wav
  python separate_voice.py --audio song.mp3 --out-wav voice_16k.wav --model htdemucs --device cpu
  python separate_voice.py --audio song.mp3 --out-wav voice_16k.wav --workdir stems --keep-stems
"""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FFMPEG_FALLBACK = []
FFPROBE_FALLBACK = []


def which(name, fallback):
    p = shutil.which(name)
    if p:
        return p
    for c in fallback:
        if c and os.path.exists(c):
            return c
    return None


def probe_duration(path):
    fp = which("ffprobe", FFPROBE_FALLBACK)
    if not fp:
        return None
    r = subprocess.run([fp, "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=noprint_wrappers=1:nokey=1", path],
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        return None
    try:
        return round(float((r.stdout or "").strip()), 3)
    except ValueError:
        return None


def separate_to_wav(audio, out_wav, model="htdemucs", device="cpu", shifts=1,
                    overlap=0.25, jobs=0, workdir=None, keep_stems=False,
                    timeout=0):
    """本地 demucs 分离人声，返回 16k mono wav 路径。"""
    if importlib.util.find_spec("demucs") is None:
        raise RuntimeError("未安装 demucs。请先运行：pip install demucs")

    audio = os.path.abspath(audio)
    out_wav = os.path.abspath(out_wav)
    if not os.path.exists(audio):
        raise FileNotFoundError(f"找不到音频：{audio}")
    os.makedirs(os.path.dirname(out_wav) or ".", exist_ok=True)

    temp_dir = None
    if workdir:
        workdir = os.path.abspath(workdir)
        os.makedirs(workdir, exist_ok=True)
    else:
        temp_dir = tempfile.mkdtemp(prefix="demucs_", dir=os.path.dirname(out_wav) or ".")
        workdir = temp_dir

    cmd = [sys.executable, "-m", "demucs", "--two-stems", "vocals",
           "-n", model, "-o", workdir]
    if device:
        cmd += ["-d", device]
    if shifts and int(shifts) > 1:
        cmd += ["--shifts", str(int(shifts))]
    if overlap is not None:
        cmd += ["--overlap", str(float(overlap))]
    if jobs and int(jobs) > 0:
        cmd += ["-j", str(int(jobs))]
    cmd.append(audio)

    print("本地 demucs 分离：model=%s device=%s" % (model, device))
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=(timeout or None))
    except subprocess.TimeoutExpired:
        raise RuntimeError("demucs 超时：%ss" % timeout)
    if r.returncode != 0:
        raise RuntimeError("demucs 失败：\n" + ((r.stderr or r.stdout or "")[-1600:]))

    candidates = sorted(Path(workdir).rglob("vocals.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not candidates:
        raise RuntimeError("demucs 未产出 vocals.wav：%s" % workdir)
    vocals = candidates[0]

    ff = which("ffmpeg", FFMPEG_FALLBACK)
    if not ff:
        raise RuntimeError("未找到 ffmpeg，请安装后加入 PATH，或在脚本顶部 FFMPEG_FALLBACK 追加绝对路径")
    subprocess.run([ff, "-y", "-v", "error", "-i", str(vocals), "-ac", "1", "-ar", "16000",
                    out_wav], check=True)

    sep = {
        "engine": "demucs",
        "model": model,
        "device": device,
        "source": audio,
        "voice_wav": out_wav,
        "vocals": str(vocals),
        "duration": probe_duration(out_wav),
        "workdir": workdir if (keep_stems or not temp_dir) else None,
        "command": cmd,
    }
    out_dir = os.path.dirname(out_wav) or "."
    with open(os.path.join(out_dir, "sep_result.json"), "w", encoding="utf-8") as f:
        json.dump(sep, f, ensure_ascii=False, indent=2)

    if temp_dir and not keep_stems:
        shutil.rmtree(temp_dir, ignore_errors=True)

    print("已生成本地人声 16k mono:", out_wav)
    return out_wav


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True)
    ap.add_argument("--out-wav", required=True, help="16k mono 输出 wav 路径")
    ap.add_argument("--model", default="htdemucs", help="demucs 模型（默认 htdemucs）")
    ap.add_argument("--device", default="cpu", help="cpu | cuda | mps")
    ap.add_argument("--shifts", type=int, default=1, help="demucs shifts；1 为默认速度")
    ap.add_argument("--overlap", type=float, default=0.25)
    ap.add_argument("--jobs", type=int, default=0, help="并行任务数；0 为 demucs 默认")
    ap.add_argument("--workdir", default="", help="保留分轨的目录；留空则用临时目录并在完成后清理")
    ap.add_argument("--keep-stems", action="store_true", help="保留 workdir 中的全部分轨")
    ap.add_argument("--timeout", type=int, default=0, help="超时秒数；0 为不限制")
    args = ap.parse_args()

    separate_to_wav(
        args.audio, args.out_wav,
        model=args.model, device=args.device, shifts=args.shifts,
        overlap=args.overlap, jobs=args.jobs, workdir=args.workdir or None,
        keep_stems=args.keep_stems, timeout=args.timeout,
    )


if __name__ == "__main__":
    main()
