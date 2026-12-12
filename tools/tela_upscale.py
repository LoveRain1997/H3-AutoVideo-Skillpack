#!/usr/bin/env python3
"""Tela 官方超分执行层（standalone，不依赖生成通道）。

只允许 Tela 原生 `--upscaler`：RelayVSR / SeedVR2 / SeedVR2-7B。
不识别、不调用任何本地第三方超分工具；版本低于 0.5.19 时硬失败。

默认 dry-run：只打印将要执行的命令。只有显式 `--execute` 才真正跑。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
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
) -> dict:
    src = Path(input_path).expanduser().resolve()
    dst = Path(output_path).expanduser().resolve()
    if not src.is_file():
        raise UpscaleError(f"输入视频不存在：{src}")
    bin_path = _env_tela_bin(tela_bin)
    ver = ensure_supported(bin_path)
    if dst.exists():
        raise UpscaleError(f"拒绝覆盖已有输出：{dst}")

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
            raise UpscaleError(f"Tela 超分失败（退出码 {proc.returncode}）：{tail}")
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
    ap.add_argument("--execute", action="store_true", help="真正执行；缺省只打印命令")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--timeout", type=int, default=7200)
    a = ap.parse_args(argv)

    src = Path(a.input).expanduser()
    out = Path(a.output).expanduser() if a.output else src.with_name(
        f"{src.stem}_upscaled_x{a.scale:g}{src.suffix or '.mp4'}"
    )
    try:
        rep = run_upscale(
            src, out, route=a.route, scale=a.scale, tela_bin=a.tela_bin,
            execute=a.execute, timeout_s=a.timeout,
            models_dir=a.models or os.environ.get("TELA_MODELS") or None,
        )
    except UpscaleError as exc:
        if a.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps({"ok": True, **rep}, ensure_ascii=False, indent=2))
    else:
        print(" ".join(rep["command"]))
        if not rep["executed"]:
            print("dry-run；加 --execute 才会执行。")
        else:
            print(f"完成：{rep['output']}（{rep['bytes']} bytes）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
