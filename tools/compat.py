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

# ---- Tela ----
TELA_MIN = (0, 4, 31)            # 当前 Runner 依赖的 /v1/videos 异步任务流
TELA_TESTED = (0, 5, 26)         # 本包实际验证过的基线（RTX 5080 真实推理验证）
TELA_FEATURE_FLOORS = (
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
