#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""版本兼容性矩阵（唯一事实来源：脚本、探针、CLI 都读这里）。

这里只回答“这个版本能不能用、哪些能力不可用”，不做安装、不下载、不改配置。
新增兼容判断时先改本文件，再让调用方展示，避免三处各写一套版本号。
"""
from __future__ import annotations

import re
from pathlib import Path

# ---- Python ----
PYTHON_MIN = (3, 9)
PYTHON_TESTED_MAX = (3, 13)      # 本包在 3.13 上跑全量回归

# ---- ComfyUI ----
COMFYUI_MIN = (0, 44, 0)         # MiniMaxH3ContextWindows 同 Job 窗口化最低版本
COMFYUI_LEGACY_SUPPORTED = (0, 47, 3)  # 旧版兼容基线（无 /api 前缀、无顺序窗口字段）
COMFYUI_TESTED = (0, 50, 0)      # 本包实际验证过的基线（0.50.0 / 0.5）
COMFYUI_FEATURE_FLOORS = (
    ((0, 50, 0), "统一 /api 前缀路由（Client 自动回退无前缀旧版）与 spark-attn 稀疏注意力 / "
                 "sink_conditioning=text_and_audio；MLP chunking 降低 H3 显存峰值"),
    ((0, 48, 0), "MiniMaxH3ContextWindows 的 sequential_steps / carry_frames（顺序窗口续接）"),
    ((0, 44, 0), "MiniMaxH3ContextWindows：同一 Job 内 17j+5 重叠上下文窗口长镜头"),
)

# ---- Tela ----
TELA_MIN = (0, 4, 31)            # 当前 Runner 依赖的 /v1/videos 异步任务流
TELA_TESTED = (0, 6, 1)          # 本包实际验证过的基线（Tela 0.6.1 / ABI v5）
TELA_FEATURE_FLOORS = (
    ((0, 6, 1), "首尾帧与 --ref 图片/视频、--refmod 及不冲突 --pins 组合（碰撞帧号快速失败）"),
    ((0, 6, 0), "Latent Extend（.safetensors 续接 + --decode=off + tela decode）、"
                "--prefix-noise-aug、--residency keep|park、--one-shot、--ram-budget、"
                "TELA_HOST_PIN_LIMIT_MB、--ref :w<range> 窗口作用域 / :prompt 纯提示参考 / --prompt-refs"),
    ((0, 5, 26), "serve 按需加载/空闲卸载 --start-free / --idle-unload-seconds、SM120 NVFP4/FP8 内核"),
    ((0, 5, 24), "Spectral speed --spectral speed / NVENC --video-codec h264_nvenc --video-preset"),
    ((0, 5, 24), "LiteCa 步缓存 --step-cache liteca（10+ 步确定性 ODE）"),
    ((0, 5, 23), "Spectral Tracing 粗到细 DCT 采样 --spectral on|speed"),
    ((0, 5, 22), "可选 FP16 视频解码 vae-video-dec=fp16"),
    ((0, 4, 36), "单请求多 guide 槽（guide_mode=slots）"),
    ((0, 5, 0), "tela serve --api-key / TELA_API_KEY"),
    ((0, 5, 0), "文本量化 text=auto / nvfp4 / nvfp4a8"),
)

_VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_BUILD_DIR_RE = re.compile(r"^tela-v(\d+)\.(\d+)\.(\d+)$")


def version_tuple(text) -> tuple[int, ...]:
    """从任意版本文本取前三段数字；取不到返回 ()。"""
    m = _VERSION_RE.search(str(text or ""))
    return tuple(int(x) for x in m.groups()) if m else ()


def version_text(v) -> str:
    return ".".join(str(x) for x in v) if v else "未知"


def tela_version_from_path(path: Path | str | None) -> tuple[int, ...]:
    """从 `.../build/tela-v0.5.4/bin/tela.exe` 的目录名取版本，不启动进程。"""
    if not path:
        return ()
    p = Path(path)
    for parent in (p.parent.parent, p.parent):
        m = _BUILD_DIR_RE.match(parent.name)
        if m:
            return tuple(int(x) for x in m.groups())
    return ()


def python_status(version_info=None) -> dict:
    """Python 版本判断。version_info 缺省用当前解释器。"""
    import sys
    vi = version_info or sys.version_info
    if isinstance(vi, tuple):
        cur = tuple(vi[:3]) + (0,) * (3 - len(vi[:3]))
    else:
        cur = (vi.major, vi.minor, getattr(vi, "micro", 0))
    out = {"version": ".".join(map(str, cur)), "state": "ok", "blocking": False, "notes": []}
    if cur[:2] < PYTHON_MIN:
        out.update(state="unsupported", blocking=True)
        out["notes"].append(f"Python {out['version']} 低于最低要求 "
                            f"{version_text(PYTHON_MIN)}：Runner 与构建脚本需要 3.9+")
    elif cur[:2] > PYTHON_TESTED_MAX:
        out["state"] = "untested"
        out["notes"].append(f"Python {out['version']} 高于本包验证上限 "
                            f"{version_text(PYTHON_TESTED_MAX)}：标准库与 venv 行为未验证，"
                            f"出错先换 {version_text(PYTHON_TESTED_MAX)}")
    return out


def tela_status(version, path: Path | str | None = None) -> dict:
    """Tela 版本判断：blocking 只给低于最低支持的版本，其余是提示。"""
    v = tuple(version) if version else tela_version_from_path(path)
    out = {"version": version_text(v), "state": "unknown", "blocking": False,
           "min": version_text(TELA_MIN), "tested": version_text(TELA_TESTED),
           "notes": []}
    if not v:
        out["notes"].append("读不到 Tela 版本（安装路径不含 tela-vX.Y.Z）：按最低兼容 "
                            f"{version_text(TELA_MIN)} 处理，不阻断；跑 `tela --version` 可确认")
        return out
    if v < TELA_MIN:
        out.update(state="below_min", blocking=True)
        out["notes"].append(f"Tela {out['version']} 低于本包最低支持 {out['min']}："
                            "Runner 的 /v1/videos 异步任务流可能不可用，先升级再生成")
        return out
    if v > TELA_TESTED:
        out["state"] = "newer_untested"
        out["notes"].append(f"Tela {out['version']} 高于本包验证基线 {out['tested']}："
                            "接口未验证，先用 tools/engine_smoke_matrix.py 真跑一遍再批量生成")
    else:
        out["state"] = "tested" if v == TELA_TESTED else "supported"
        out["notes"].append(f"Tela {out['version']} 在本包支持范围内（验证基线 {out['tested']}）")
    for floor, what in TELA_FEATURE_FLOORS:
        if v < floor:
            out["notes"].append(f"Tela {out['version']} 不支持：{what}（需要 "
                                f"{version_text(floor)}+）")
    return out


def comfyui_status(version) -> dict:
    """ComfyUI 版本判断：旧版与更新版都默认可通过，能力缺口按特性下限提示。

    升级策略：默认直接按已验证可用处理；唯一硬约束是显存路径（超过 16 GB
    的提案由创作/资源层降档到窗口化或分块），不在版本层阻断。
    """
    v = tuple(version) if version else version_tuple(version)
    out = {"version": version_text(v), "state": "verified_default", "blocking": False,
           "min": version_text(COMFYUI_MIN), "legacy": version_text(COMFYUI_LEGACY_SUPPORTED),
           "tested": version_text(COMFYUI_TESTED), "notes": []}
    if not v:
        out["state"] = "unknown"
        out["notes"].append("读不到 ComfyUI 版本：默认按已验证可用处理；"
                            "旧版无 /api 前缀时 Client 自动回退，缺新节点时按运行时提示降级")
        return out
    if v == COMFYUI_TESTED:
        out["state"] = "tested"
        out["notes"].append(f"ComfyUI {out['version']} 即本包验证基线")
        return out
    if v > COMFYUI_TESTED:
        out["state"] = "verified_default"
        out["notes"].append(f"ComfyUI {out['version']} 高于验证基线 {out['tested']}："
                            "默认直接按已验证可用处理，不要求额外门禁或逐项确认；"
                            "仅当单 Job 方案需要超过 16 GB 显存时走窗口化/降档")
        return out
    if v < COMFYUI_MIN:
        out["state"] = "legacy_partial"
        out["notes"].append(f"ComfyUI {out['version']} 低于同 Job 窗口化节点下限 "
                            f"{out['min']}：单次生成与旧工作流继续兼容；"
                            "windowed_long_video 需升级（或改用拆 Job + addguide_chain）")
    elif v < COMFYUI_LEGACY_SUPPORTED:
        out["state"] = "legacy_supported"
        out["notes"].append(f"ComfyUI {out['version']} 在旧版兼容范围内："
                            "Client 自动回退无 /api 前缀的 REST 路由")
    else:
        out["state"] = "supported"
        out["notes"].append(f"ComfyUI {out['version']} 在支持范围内（验证基线 {out['tested']}）")
    for floor, what in COMFYUI_FEATURE_FLOORS:
        if v < floor:
            out["notes"].append(f"ComfyUI {out['version']} 不支持：{what}（需要 "
                                f"{version_text(floor)}+；缺字段时自动按旧 schema 降级）")
    return out
