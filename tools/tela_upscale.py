#!/usr/bin/env python3
"""Tela 官方超分执行层（standalone，不依赖生成通道）。

只允许 Tela 原生 `--upscaler`：RelayVSR / SeedVR2 / SeedVR2-7B。
不识别、不调用任何本地第三方超分工具；版本低于 0.5.19 时硬失败。

默认 dry-run：只打印将要执行的命令。只有显式 `--execute` 才真正跑。

分段放大：Tela 独立超分会把整段输出帧缓存在主机内存里（每帧 RGB 8bit）。
估算帧缓冲超过可用内存一半时，按源视频关键帧（无损流拷贝）切段逐段调用同一
条 Tela 命令，全部完成后再 concat 回原音频并核对帧数；关键帧过稀导致单段
仍超限时退到精确帧边界的重编码切段。
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MIN_TELA_VERSION = (0, 5, 19)
# 官方 --upscaler 的通用修饰符；三条路线都接受，不能只登记路线专属项。
COMMON_MODIFIERS = ("vae", "quant", "seed")
ROUTES = {
    "relayvsr": {
        "aliases": ("relayvsr", "relayvsr-x2", "relayvsr-x4"),
        "default_scale": 2.0,
        "supports_video": True,
        "supports_image": True,
        "modifiers": COMMON_MODIFIERS + ("detail", "interval"),
    },
    "seedvr2": {
        "aliases": ("seedvr2", "seedvr2-3b"),
        "default_scale": 2.0,
        "supports_video": True,
        "supports_image": True,
        "modifiers": COMMON_MODIFIERS + ("color-fix", "batch", "overlap",
                                         "tile", "tile-overlap", "noise"),
    },
    "seedvr2-7b": {
        "aliases": ("seedvr2-7b",),
        "default_scale": 2.0,
        "supports_video": True,
        "supports_image": True,
        "modifiers": COMMON_MODIFIERS + ("color-fix", "batch", "overlap",
                                         "tile", "tile-overlap", "noise"),
    },
}

# 帧缓冲预算默认占可用主机内存的比例（留一半给操作系统、输入帧和编解码器）。
DEFAULT_RAM_FRACTION = 0.5
# 关键帧粒度不够时，重编码切段允许触到的硬上限比例。
HARD_RAM_FRACTION = 0.8
# 实测 SeedVR2 3B INT8 4K（2162×3848）独立超分：150 帧一跑，Tela 进程峰值工作集约 30GB，
# 即约 200MB/帧 ≈ RGB24 单帧字节数（24.9MB）的 8 倍（引导帧、缩放假帧、编解码缓冲都在内）。
# 内存估算必须按这个实测系数，而不是只算输出 RGB 帧本身，否则会低估到 OOM。
FRAME_MEM_FACTOR = 8
VIDEO_SUFFIXES = (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi")


class UpscaleError(RuntimeError):
    pass


def _env_tela_bin(explicit: str = "") -> str:
    for cand in (explicit, os.environ.get("TELA_BIN", ""), shutil.which("tela") or ""):
        if cand and Path(cand).is_file():
            return str(Path(cand))
    raise UpscaleError(
        "找不到 Tela 可执行文件。设置 TELA_BIN，或用 --tela-bin 指定；"
        "安装见 TELA_SETUP_GUIDE.md。官方超分不会回退到本地第三方工具。"
    )


def tela_version(tela_bin: str) -> tuple[int, int, int]:
    try:
        out = subprocess.run(
            [tela_bin, "--version"],
            capture_output=True, text=True, timeout=30,
        )
    except Exception as exc:  # noqa: BLE001 - actionable boundary
        raise UpscaleError(f"无法读取 Tela 版本：{exc}") from exc
    text = (out.stdout or "") + "\n" + (out.stderr or "")
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
    if not m:
        raise UpscaleError(f"无法解析 Tela 版本输出：{text.strip()[:300]}")
    return tuple(int(x) for x in m.groups())  # type: ignore[return-value]


def ensure_supported(tela_bin: str) -> tuple[int, int, int]:
    ver = tela_version(tela_bin)
    if ver < MIN_TELA_VERSION:
        need = ".".join(str(x) for x in MIN_TELA_VERSION)
        got = ".".join(str(x) for x in ver)
        raise UpscaleError(
            f"Tela {got} 不支持官方 --upscaler，最低需要 {need}。"
            "请升级 Tela 后重跑；不会调用本地第三方超分替代。"
        )
    return ver


def _route_spec(route: str, scale: float, extra: dict | None = None) -> str:
    if route not in ROUTES:
        raise UpscaleError(f"未知官方超分路线 {route!r}；只认 {', '.join(ROUTES)}")
    if scale < 1.0 or scale > 4.0:
        raise UpscaleError("--scale 必须在 1.0–4.0 之间")
    spec = f"{route}:x{scale:g}"
    for key, value in (extra or {}).items():
        if value is None or value == "":
            continue
        if key not in ROUTES[route]["modifiers"]:
            raise UpscaleError(f"{route} 不支持修饰符 :{key}")
        spec += f":{key}={value}"
    return spec


def build_upscale_command(
    tela_bin: str,
    input_path: str | Path,
    output_path: str | Path,
    *,
    route: str = "relayvsr",
    scale: float = 2.0,
    extra: dict | None = None,
    models_dir: str | Path | None = None,
) -> list[str]:
    spec = _route_spec(route, scale, extra)
    cmd = [str(tela_bin), "render"]
    if models_dir:
        # 与 serve/render 同一套模型根：否则超分器权重会去 ~/.tela/models 找，
        # 用户把权重放在 ComfyUI/TELA_MODELS 时就会“命令对了、模型找不到”。
        cmd += ["--models", str(models_dir)]
    cmd += ["-i", str(input_path), "--upscaler", spec, "-o", str(output_path)]
    return cmd


def _ascii_workdir() -> Path:
    candidates = [
        os.environ.get("TELA_WORKDIR", ""),
        (str(Path.home() / "tela-work") if str(Path.home()).isascii() else ""),
        r"C:\tela-work" if os.name == "nt" else "/tmp/tela-work",
    ]
    for raw in candidates:
        if not raw:
            continue
        p = Path(raw)
        if str(p).isascii():
            p.mkdir(parents=True, exist_ok=True)
            return p
    raise UpscaleError("找不到纯 ASCII 的 Tela 工作目录；请设置 TELA_WORKDIR")


def _needs_ascii_copy(path: Path) -> bool:
    return not str(path.resolve()).isascii()


def _hint_for_failure(tail: str) -> str:
    """把 Tela 的典型报错翻译成可执行的下一步（只做精确子串匹配）。"""
    if "unrecognized --upscaler checkpoint" in (tail or ""):
        return ("提示：该 checkpoint 不是 Tela 认可的转换版——SeedVR2 需带 "
                "positive_conditioning / negative_conditioning 张量（用 Comfy-Org/SeedVR2 的 "
                "seedvr2_3b_int8_convrot.safetensors + vae/seedvr2_ema_vae_fp16.safetensors），"
                "见 TELA_SETUP_GUIDE.md §4「可选：独立超分权重」。")
    return ""


# ---------------------------------------------------------------------------
# 主机内存与分段规划
# ---------------------------------------------------------------------------

def _memory_status() -> tuple[int | None, int | None]:
    """(总物理内存, 可用物理内存)，字节；拿不到返回 (None, None)。"""
    try:
        if os.name == "nt":
            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            st = _MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return int(st.ullTotalPhys), int(st.ullAvailPhys)
            return None, None
        total = int(os.sysconf("SC_PHYS_PAGES")) * int(os.sysconf("SC_PAGE_SIZE"))
        avail = int(os.sysconf("SC_AVPHYS_PAGES")) * int(os.sysconf("SC_PAGE_SIZE"))
        return total, avail
    except Exception:  # noqa: BLE001 - best effort probe
        return None, None


def available_ram_bytes() -> int | None:
    """当前可用物理内存（字节）；拿不到时返回 None。"""
    return _memory_status()[1]


def total_ram_bytes() -> int | None:
    """总物理内存（字节）；拿不到时返回 None。"""
    return _memory_status()[0]


def _tool(name: str, env_var: str) -> str:
    explicit = os.environ.get(env_var, "")
    if explicit and Path(explicit).is_file():
        return explicit
    found = shutil.which(name) or (shutil.which(name + ".exe") if os.name == "nt" else None)
    if found:
        return found
    raise UpscaleError(f"找不到 {name}（设置 {env_var} 或加入 PATH）")


def _parse_rate(raw: str) -> float:
    try:
        if "/" in raw:
            num, den = raw.split("/", 1)
            den_f = float(den)
            return float(num) / den_f if den_f else 0.0
        return float(raw)
    except Exception:  # noqa: BLE001
        return 0.0


def probe_video(path: str | Path) -> dict:
    """用 ffprobe 读视频宽高、帧率、总帧数。"""
    ffprobe = _tool("ffprobe", "TELA_FFPROBE")
    proc = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,nb_frames",
         "-of", "json", str(path)],
        capture_output=True, text=True, timeout=120,
    )
    if proc.returncode != 0:
        raise UpscaleError(f"ffprobe 读取失败：{(proc.stderr or '').strip()[:300]}")
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams") or []
    if not streams:
        raise UpscaleError(f"输入里没有视频流：{path}")
    s = streams[0]
    fps = _parse_rate(str(s.get("r_frame_rate", "0/1")))
    frames = int(s.get("nb_frames") or 0)
    if frames <= 0:
        # 容器没写 nb_frames 时读取包数（只读，不修改文件）。
        proc2 = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0", "-count_packets",
             "-show_entries", "stream=nb_read_packets", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=300,
        )
        try:
            frames = int((json.loads(proc2.stdout or "{}").get("streams") or [{}])[0]
                         .get("nb_read_packets") or 0)
        except Exception:  # noqa: BLE001
            frames = 0
    return {"width": int(s.get("width") or 0), "height": int(s.get("height") or 0),
            "fps": fps, "frames": frames}


def probe_keyframes(path: str | Path) -> list[float]:
    """返回源视频关键帧的 pts_time（秒，升序）。"""
    ffprobe = _tool("ffprobe", "TELA_FFPROBE")
    proc = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey",
         "-show_entries", "frame=pts_time", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, timeout=120,
    )
    if proc.returncode != 0:
        return []
    times = []
    for line in (proc.stdout or "").splitlines():
        raw = line.strip().strip(",")
        if not raw or raw == "N/A":
            continue
        try:
            times.append(float(raw))
        except ValueError:
            continue
    return sorted(t for t in times if t >= 0.0)


def _out_dim(src: int, scale: float) -> int:
    # Tela 输出对齐到偶数，估算按同样的口径取整。
    n = int(round(src * scale))
    return max(2, n - (n % 2))


def _has_audio(path: str | Path) -> bool:
    try:
        ffprobe = _tool("ffprobe", "TELA_FFPROBE")
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "a", "-show_entries",
             "stream=codec_type", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=60,
        )
        return "audio" in (proc.stdout or "")
    except Exception:  # noqa: BLE001
        return False


def plan_video_segments(
    input_path: str | Path,
    scale: float,
    *,
    max_buffer_bytes: int | None = None,
    segment_seconds: float | None = None,
    ram_fraction: float = DEFAULT_RAM_FRACTION,
) -> dict:
    """决定是否需要分段，并给出切点（关键帧优先）。

    - segment_seconds 显式给出：按该时长规划分段（仍优先关键帧无损切）。
    - 否则按「单次 Tela 内存估算 = 总帧数 × 输出宽 × 输出高 × 3 字节 × FRAME_MEM_FACTOR」
      与总物理内存 × ram_fraction 比较；超了才分段，没超返回 needed=False。
    """
    info = probe_video(input_path)
    frames = info["frames"]
    fps = info["fps"] or 24.0
    out_w = _out_dim(info["width"], scale)
    out_h = _out_dim(info["height"], scale)
    per_frame = out_w * out_h * 3 * FRAME_MEM_FACTOR
    estimated = per_frame * max(frames, 0)
    # 按总物理内存取预算，而不是瞬时可用内存：
    # 同一台机器上可能已经有另一个 Tela/ComfyUI 在跑，瞬时可用内存会把切段切得过碎。
    basis = total_ram_bytes() or available_ram_bytes()
    budget = max_buffer_bytes
    if budget is None:
        budget = int(basis * ram_fraction) if basis else None
    hard = max_buffer_bytes if max_buffer_bytes is not None else (
        int(basis * HARD_RAM_FRACTION) if basis else None)

    plan = {
        "needed": False,
        "width": info["width"], "height": info["height"], "frames": frames,
        "fps": fps, "out_width": out_w, "out_height": out_h,
        "per_frame_bytes": per_frame, "estimated_bytes": estimated,
        "ram_budget_bytes": budget, "split_mode": None, "keyframes": 0,
        "segments": [],
    }
    if frames <= 1 or per_frame <= 0:
        return plan

    target_frames = 0
    if segment_seconds and segment_seconds > 0:
        target_frames = max(1, int(round(fps * segment_seconds)))
    elif budget and estimated > budget:
        target_frames = max(1, budget // per_frame)
    if target_frames <= 0 or target_frames >= frames:
        return plan

    kf_times = probe_keyframes(input_path)
    kf_frames = sorted({int(round(t * fps)) for t in kf_times
                        if 0 <= int(round(t * fps)) < frames})
    if not kf_frames or kf_frames[0] != 0:
        kf_frames = [0] + [k for k in kf_frames if k > 0]

    # 1) 关键帧无损切：从上一个切点开始累计，遇到第一个累计帧数 >= target 的关键帧就切。
    bounds = [0]
    last = 0
    for k in kf_frames[1:]:
        if k - last >= target_frames:
            bounds.append(k)
            last = k
    if last != frames:
        bounds.append(frames)

    split_mode = "copy"
    # 关键帧太稀（某段仍超过硬上限）→ 退到精确帧边界重编码切。
    if hard and max(b - a for a, b in zip(bounds, bounds[1:])) * per_frame > hard:
        split_mode = "reencode"
        bounds = list(range(0, frames, target_frames))
        if bounds[-1] != frames:
            bounds.append(frames)

    segments = []
    for i, (a, b) in enumerate(zip(bounds, bounds[1:]), start=1):
        segments.append({
            "index": i,
            "start_frame": a,
            "frames": b - a,
            "start_time": round(a / fps, 6),
            "duration": round((b - a) / fps, 6),
        })
    plan.update({
        "needed": len(segments) > 1,
        "split_mode": split_mode,
        "keyframes": len(kf_frames),
        "target_frames": target_frames,
        "segments": segments,
    })
    return plan


def _run_ffmpeg(args: list[str], timeout: int = 3600) -> None:
    ffmpeg = _tool("ffmpeg", "TELA_FFMPEG")
    proc = subprocess.run([ffmpeg, "-y", "-v", "error", *args],
                          capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        tail = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()[-600:]
        raise UpscaleError(f"ffmpeg 失败（退出码 {proc.returncode}）：{tail}")


def _extract_segment(src: Path, dst: Path, seg: dict, split_mode: str) -> None:
    base = ["-ss", f"{seg['start_time']:.6f}", "-i", str(src), "-frames:v", str(seg["frames"]),
            "-map", "0:v:0", "-an"]
    if split_mode == "copy":
        _run_ffmpeg([*base, "-c", "copy", "-avoid_negative_ts", "make_zero", str(dst)])
    else:
        # 关键帧过稀时的兜底：近似无损重编码，边界精确到帧。
        _run_ffmpeg([*base, "-c:v", "libx264", "-crf", "10", "-preset", "veryfast",
                     "-pix_fmt", "yuv420p", str(dst)])


def run_segmented_upscale(
    input_path: str | Path,
    output_path: str | Path,
    plan: dict,
    *,
    route: str = "relayvsr",
    scale: float = 2.0,
    tela_bin: str = "",
    extra: dict | None = None,
    execute: bool = False,
    timeout_s: int = 7200,
    models_dir: str | Path | None = None,
) -> dict:
    """按 plan 切段→逐段调用 Tela 官方超分→concat 回原音频→核对帧数。"""
    src = Path(input_path).expanduser().resolve()
    dst = Path(output_path).expanduser().resolve()
    tela = _env_tela_bin(tela_bin)
    ver = ensure_supported(tela)
    if dst.exists():
        raise UpscaleError(f"拒绝覆盖已有输出：{dst}")
    segments = plan.get("segments") or []
    if len(segments) <= 1:
        raise UpscaleError("分段计划为空或只有一段，不需要分段执行")

    work = Path(tempfile.mkdtemp(prefix="h3av-seg-", dir=_ascii_workdir()))
    suffix = src.suffix or ".mp4"
    seg_reports = []
    cmds = []
    t0 = time.monotonic()
    try:
        seg_files = []
        for seg in segments:
            seg_in = work / f"seg_{seg['index']:03d}{suffix}"
            seg_out = work / f"seg_{seg['index']:03d}_up{suffix}"
            cmd = build_upscale_command(tela, seg_in, seg_out, route=route, scale=scale,
                                        extra=extra, models_dir=models_dir)
            cmds.append(cmd)
            seg_reports.append({
                "index": seg["index"], "start_frame": seg["start_frame"],
                "frames": seg["frames"], "start_time": seg["start_time"],
                "duration": seg["duration"], "command": cmd,
            })
            if not execute:
                continue
            _extract_segment(src, seg_in, seg, plan.get("split_mode") or "copy")
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
            tail = "\n".join(((proc.stdout or "") + "\n" + (proc.stderr or "")).strip().splitlines()[-20:])
            if proc.returncode != 0:
                hint = _hint_for_failure(tail)
                raise UpscaleError(
                    f"第 {seg['index']}/{len(segments)} 段 Tela 超分失败（退出码 {proc.returncode}）：{tail}"
                    + (f"\n{hint}" if hint else ""))
            if not seg_out.is_file() or seg_out.stat().st_size < 1024:
                raise UpscaleError(f"第 {seg['index']}/{len(segments)} 段未产出有效文件：{seg_out}")
            seg_files.append(seg_out)
            seg_reports[-1].update({"ok": True, "bytes": seg_out.stat().st_size,
                                    "elapsed_s": round(time.monotonic() - t0, 1)})

        base_report = {
            "route": route, "scale": scale, "tela_bin": tela,
            "tela_version": ".".join(str(x) for x in ver),
            "input": str(src), "output": str(dst),
            "command": cmds[0] if cmds else [],
            "dry_run": not execute, "executed": False, "returncode": None,
            "ascii_copy_required": _needs_ascii_copy(src) or _needs_ascii_copy(dst),
            "segmented": True, "split_mode": plan.get("split_mode"),
            "segment_count": len(segments),
            "estimated_bytes": plan.get("estimated_bytes"),
            "ram_budget_bytes": plan.get("ram_budget_bytes"),
            "segments": seg_reports,
        }
        if not execute:
            return base_report

        # concat 视频 + 原音频
        list_path = work / "concat_list.txt"
        list_path.write_text(
            "".join(f"file '{p.as_posix()}'\n" for p in seg_files), encoding="ascii")
        tmp_out = work / f"final{suffix}"
        audio_args = ["-map", "1:a:0?"] if _has_audio(src) else []
        mux = ["-f", "concat", "-safe", "0", "-i", str(list_path), "-i", str(src),
               "-map", "0:v:0", *audio_args, "-c", "copy"]
        if suffix.lower() in (".mp4", ".mov", ".m4v"):
            mux += ["-movflags", "+faststart"]
        _run_ffmpeg([*mux, str(tmp_out)])

        # 帧数核对：各段产出帧数之和必须等于源总帧数
        total = plan.get("frames") or 0
        got = 0
        try:
            for p in seg_files:
                got += int(probe_video(p)["frames"] or 0)
        except Exception:  # noqa: BLE001 - fall back to container probe of final
            got = 0
        if total and got and got != total:
            raise UpscaleError(f"分段拼接帧数不一致：{got} != 源 {total}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(tmp_out, dst)
        base_report.update({
            "executed": True, "returncode": 0, "bytes": dst.stat().st_size,
            "concat_command": ["ffmpeg", *mux, str(tmp_out)],
            "frames_checked": got or None,
            "elapsed_s": round(time.monotonic() - t0, 1),
        })
        return base_report
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_upscale(
    input_path: str | Path,
    output_path: str | Path,
    *,
    route: str = "relayvsr",
    scale: float = 2.0,
    tela_bin: str = "",
    extra: dict | None = None,
    execute: bool = False,
    timeout_s: int = 7200,
    models_dir: str | Path | None = None,
    auto_segment: bool = True,
    segment_seconds: float | None = None,
    max_buffer_bytes: int | None = None,
) -> dict:
    src = Path(input_path).expanduser().resolve()
    dst = Path(output_path).expanduser().resolve()
    if not src.is_file():
        raise UpscaleError(f"输入视频不存在：{src}")
    bin_path = _env_tela_bin(tela_bin)
    ver = ensure_supported(bin_path)
    if dst.exists():
        raise UpscaleError(f"拒绝覆盖已有输出：{dst}")

    # 长片/高倍率时的分段放大：避免 Tela 把整段输出帧缓存在主机内存里爆掉。
    if (auto_segment or segment_seconds) and src.suffix.lower() in VIDEO_SUFFIXES:
        try:
            plan = plan_video_segments(src, scale, segment_seconds=segment_seconds,
                                       max_buffer_bytes=max_buffer_bytes)
        except UpscaleError:
            plan = None
        if plan and plan.get("needed"):
            return run_segmented_upscale(
                src, dst, plan, route=route, scale=scale, tela_bin=bin_path,
                extra=extra, execute=execute, timeout_s=timeout_s, models_dir=models_dir)

    work = None
    run_src, run_dst = src, dst
    ascii_copy = _needs_ascii_copy(src) or _needs_ascii_copy(dst)
    if execute and ascii_copy:
        work = Path(tempfile.mkdtemp(prefix="h3av-up-", dir=_ascii_workdir()))
        run_src = work / ("input" + (src.suffix or ".mp4"))
        run_dst = work / ("output" + (dst.suffix or ".mp4"))
        shutil.copy2(src, run_src)

    cmd = build_upscale_command(
        bin_path, run_src, run_dst, route=route, scale=scale, extra=extra,
        models_dir=models_dir,
    )
    result = {
        "route": route,
        "scale": scale,
        "tela_bin": bin_path,
        "tela_version": ".".join(str(x) for x in ver),
        "input": str(src),
        "output": str(dst),
        "command": cmd,
        "dry_run": not execute,
        "executed": False,
        "returncode": None,
        "ascii_copy_required": ascii_copy,
        "segmented": False,
    }
    if not execute:
        # dry-run 不复制大文件；execute 时才会把非 ASCII 路径换成临时 ASCII 工作目录。
        return result

    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
        tail = "\n".join(((proc.stdout or "") + "\n" + (proc.stderr or "")).strip().splitlines()[-20:])
        result["returncode"] = proc.returncode
        result["log_tail"] = tail
        if proc.returncode != 0:
            hint = _hint_for_failure(tail)
            raise UpscaleError(f"Tela 超分失败（退出码 {proc.returncode}）：{tail}"
                               + (f"\n{hint}" if hint else ""))
        if not run_dst.is_file() or run_dst.stat().st_size < 1024:
            raise UpscaleError(f"Tela 超分未产出有效文件：{run_dst}")
        if run_dst != dst:
            shutil.copy2(run_dst, dst)
        result["executed"] = True
        result["bytes"] = dst.stat().st_size
        return result
    except subprocess.TimeoutExpired as exc:
        raise UpscaleError(f"Tela 超分超时（{timeout_s}s）：{cmd}") from exc
    finally:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Tela 官方超分（默认 dry-run）")
    ap.add_argument("--input", required=True, help="输入视频或图片")
    ap.add_argument("--output", default="", help="输出文件；缺省在输入旁加 _upscaled_xN")
    ap.add_argument("--route", choices=tuple(ROUTES), default="relayvsr")
    ap.add_argument("--scale", type=float, default=2.0)
    ap.add_argument("--tela-bin", default="")
    ap.add_argument("--models", default="", help="Tela 模型根（diffusion_models/vae/...）；缺省读 TELA_MODELS")
    ap.add_argument("--extra", action="append", default=[], metavar="KEY=VALUE",
                    help="官方修饰符，如 detail=1.0、interval=15、color-fix=lab")
    ap.add_argument("--segment-seconds", type=float, default=0.0,
                    help="分段放大目标时长（秒）；0=按可用内存自动判断是否需要分段")
    ap.add_argument("--no-segment", action="store_true", help="关闭自动分段放大")
    ap.add_argument("--execute", action="store_true", help="真正执行；缺省只打印命令")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--timeout", type=int, default=7200)
    a = ap.parse_args(argv)

    src = Path(a.input).expanduser()
    out = Path(a.output).expanduser() if a.output else src.with_name(
        f"{src.stem}_upscaled_x{a.scale:g}{src.suffix or '.mp4'}"
    )
    extra = {}
    for item in a.extra or []:
        if "=" not in item:
            print(f"FAIL --extra 需要 key=value：{item}", file=sys.stderr)
            return 2
        key, value = item.split("=", 1)
        extra[key.strip()] = value.strip()
    try:
        rep = run_upscale(
            src, out, route=a.route, scale=a.scale, tela_bin=a.tela_bin,
            extra=extra, execute=a.execute, timeout_s=a.timeout,
            models_dir=a.models or os.environ.get("TELA_MODELS") or None,
            auto_segment=not a.no_segment,
            segment_seconds=a.segment_seconds or None,
        )
    except UpscaleError as exc:
        if a.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps({"ok": True, **rep}, ensure_ascii=False, indent=2))
    elif rep.get("segmented") or rep.get("segments"):
        print(f"分段放大：{rep.get('segment_count') or len(rep.get('segments') or [])} 段"
              f"（切法 {rep.get('split_mode')}，估算帧缓冲 "
              f"{(rep.get('estimated_bytes') or 0) / (1 << 30):.1f} GiB，预算 "
              f"{(rep.get('ram_budget_bytes') or 0) / (1 << 30):.1f} GiB）")
        for seg in rep.get("segments") or []:
            print(f"  段 {seg['index']}: 起始帧 {seg['start_frame']} / {seg['frames']} 帧"
                  f" @ {seg['start_time']}s")
            print("    " + " ".join(seg.get("command") or []))
        if not rep.get("executed"):
            print("dry-run；加 --execute 才会执行。")
        else:
            print(f"完成：{rep['output']}（{rep['bytes']} bytes）")
    else:
        print(" ".join(rep["command"]))
        print("dry-run；加 --execute 才会执行。" if not rep["executed"]
              else f"完成：{rep['output']}（{rep['bytes']} bytes）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())