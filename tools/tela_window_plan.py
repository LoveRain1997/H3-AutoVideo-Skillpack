#!/usr/bin/env python3
"""Tela Long Video 窗口规划（tela-window-plan/v1）。

原则：窗口数由代码从最终帧数与窗口参数计算，AI 不手填 expected_windows。
本模块不启动 Tela、不加载权重，只做纯算术与合同校验。
"""
from __future__ import annotations

import math
import re

GRID = 17
BASE = 5
MIN_WINDOW_FRAMES = 39
SINGLE_PASS_MAX_FRAMES = 651
DEFAULT_WINDOW_FRAMES = 124
DEFAULT_OVERLAP = 22
DEFAULT_BLEND = "warmup:4:5"
DEFAULT_ROPE = "global"
BLENDS = ("warmup:4:5", "pin", "pin:carry", "average")
ZERO_HISTORY_ONLY = ("warmup:4:5", "average")
ALL_SAMPLER = ("pin", "pin:carry")
STRATEGIES = ("single_pass", "windowed_long_video", "multi_shot", "addguide_chain")


def frames_from_seconds(seconds: float, fps: int = 24) -> int:
    n = max(5, int(math.ceil(float(seconds) * float(fps))))
    return max(5, math.ceil((n - BASE) / GRID) * GRID + BASE)


def seconds_from_frames(frames: int, fps: int = 24) -> float:
    return round(float(frames) / float(fps), 3)


def grid_ok(frames: int) -> bool:
    return isinstance(frames, int) and not isinstance(frames, bool) \
        and frames >= MIN_WINDOW_FRAMES and frames % GRID == BASE


def next_grid(frames: int, minimum: int = MIN_WINDOW_FRAMES) -> int:
    n = max(int(minimum), int(frames))
    if n <= minimum:
        return minimum
    return ((n - BASE + GRID - 1) // GRID) * GRID + BASE


def window_count(total_frames: int, window_frames: int, overlap: int) -> int:
    if total_frames <= window_frames:
        return 1
    stride = window_frames - overlap
    if stride <= 0:
        raise ValueError("window overlap 必须小于 window frames")
    return 1 + math.ceil((total_frames - window_frames) / stride)


def choose_window_frames(total_frames: int) -> int:
    """长视频默认窗口：优先 124 帧；极短则取能覆盖整段的网格值。"""
    if total_frames <= DEFAULT_WINDOW_FRAMES:
        return next_grid(total_frames)
    return DEFAULT_WINDOW_FRAMES


def plan(*, seconds: float, fps: int = 24, render_strategy: str = "",
         frames: int | None = None, overlap: int | None = None,
         blend: str | None = None, rope: str | None = None,
         guided: bool = False) -> dict:
    """生成可写入 project.json 的段级窗口计划。

    ``render_strategy`` 为空时按真实帧数选择：≤651 帧 single_pass，否则 windowed。
    """
    total = frames_from_seconds(seconds, fps)
    strategy = str(render_strategy or "").strip().lower()
    if strategy not in ("", "single_pass", "windowed_long_video"):
        raise ValueError(f"窗口规划不支持 render_strategy={strategy!r}")
    if not strategy:
        strategy = "single_pass" if total <= SINGLE_PASS_MAX_FRAMES else "windowed_long_video"
    if strategy == "single_pass":
        if total > SINGLE_PASS_MAX_FRAMES:
            raise ValueError(
                f"single_pass 只支持 ≤{SINGLE_PASS_MAX_FRAMES} 帧"
                f"（{seconds:g}s 实际 {total} 帧）；"
                "超过请显式用 windowed_long_video，仍在同一个 Job 内滚动窗口")
        wf = next_grid(total)
        return {
            "schema": "tela-window-plan/v1",
            "render_strategy": "single_pass",
            "total_frames": total,
            "frames": wf,
            "overlap": 0,
            "blend": None,
            "rope": str(rope or DEFAULT_ROPE),
            "expected_windows": 1,
            "duration_seconds": seconds_from_frames(total, fps),
        }
    wf = int(frames) if frames is not None else choose_window_frames(total)
    if not grid_ok(wf):
        raise ValueError(f"window frames={wf} 不符合 Tela 17j+5 网格（最小 {MIN_WINDOW_FRAMES}）")
    ov = int(overlap if overlap is not None else DEFAULT_OVERLAP)
    if ov <= 0:
        raise ValueError("windowed_long_video 不允许 overlap=0：接缝必须由真实重叠处理")
    if ov >= wf:
        raise ValueError(f"window overlap={ov} 必须小于 window frames={wf}")
    b = str(blend or ("average" if guided else DEFAULT_BLEND))
    if b not in BLENDS:
        raise ValueError(f"未知 window blend={b!r}；只认 {' / '.join(BLENDS)}")
    r = str(rope or DEFAULT_ROPE)
    if r not in ("global", "local"):
        raise ValueError("window rope 只能是 global / local")
    return {
        "schema": "tela-window-plan/v1",
        "render_strategy": "windowed_long_video",
        "total_frames": total,
        "frames": wf,
        "overlap": ov,
        "blend": b,
        "rope": r,
        "expected_windows": window_count(total, wf, ov),
        "duration_seconds": seconds_from_frames(total, fps),
    }


def prompt_block_count(prompt: str) -> int:
    """Tela 用 || 分隔窗口 prompt blocks；空段不算。

    分隔符允许有/无空格、单行或换行：`" || "` 和 `"||\\n"` 都算同一分隔，
    先找带空格的形式会把 12 个换行分隔误数成 3 块。
    """
    text = str(prompt or "")
    return len([x for x in re.split(r"\s*\|\|\s*", text) if x.strip()]) or 1


def validate_plan(plan_doc: dict, *, prompt: str = "", sampler: str = "",
                  engine: str = "tela", transport: str = "cli",
                  strategy: str = "") -> list[str]:
    """检查窗口计划与任务实际配置是否一致；空列表 = 合同成立。"""
    errs: list[str] = []
    if engine != "tela":
        if plan_doc or strategy in ("windowed_long_video",):
            errs.append("window_plan / windowed_long_video 只允许 engine=tela")
        return errs
    p = plan_doc if isinstance(plan_doc, dict) else {}
    st = str(strategy or p.get("render_strategy") or "").strip().lower()
    if st not in ("single_pass", "windowed_long_video"):
        errs.append(f"Tela 段 render_strategy 只能是 single_pass / windowed_long_video，实际 {st!r}")
        return errs
    if transport == "server" and st == "windowed_long_video":
        errs.append("当前 tela serve 的 HTTP 请求级 window_* 会被忽略；"
                    "windowed_long_video 第一阶段只允许 tela_transport=cli")
    if st == "single_pass":
        exp = int(p.get("expected_windows") or 1)
        if exp != 1:
            errs.append(f"single_pass 的 expected_windows 必须为 1，实际 {exp}")
        if p.get("overlap"):
            errs.append("single_pass 不应设置 window overlap")
        if p.get("frames") and not grid_ok(int(p["frames"])):
            errs.append(f"single_pass window frames={p['frames']} 不符合 17j+5 网格")
        return errs

    frames = p.get("frames")
    if not isinstance(frames, int) or isinstance(frames, bool) or not grid_ok(frames):
        errs.append(f"windowed_long_video 的 window frames={frames!r} 不符合 17j+5 网格"
                    f"（最小 {MIN_WINDOW_FRAMES}）")
    total = p.get("total_frames")
    if not isinstance(total, int) or isinstance(total, bool) or total <= 0:
        errs.append("windowed_long_video 缺有效 total_frames")
    ov = p.get("overlap")
    if not isinstance(ov, int) or isinstance(ov, bool) or ov <= 0:
        errs.append("windowed_long_video 的 overlap 必须是正整数（不允许 0）")
    elif isinstance(frames, int) and ov >= frames:
        errs.append("windowed_long_video 的 overlap 必须小于 window frames")
    blend = str(p.get("blend") or "")
    if blend not in BLENDS:
        errs.append(f"window blend={blend!r} 非法；只认 {' / '.join(BLENDS)}")
    if sampler:
        s = str(sampler).lower()
        zero_history = any(x in s for x in ("euler", "heun", "dpm2", "ddim", "lcm", "unipc"))
        if blend in ZERO_HISTORY_ONLY and not zero_history:
            errs.append(f"blend={blend} 只支持 0-history sampler，当前 sampler={sampler!r}")
        if blend in ALL_SAMPLER and not zero_history:
            pass                     # pin 全 sampler 支持
    if str(p.get("rope") or "global") not in ("global", "local"):
        errs.append("window rope 只能是 global / local")
    if (type(total) is int and total > 0 and grid_ok(frames)
            and type(ov) is int and 0 < ov < frames):
        want = window_count(total, frames, ov)
        got = p.get("expected_windows")
        if got != want:
            errs.append(f"expected_windows={got!r} 与计算值 {want} 不一致"
                        f"（total={total}, frames={frames}, overlap={ov}）")
        if "||" in str(prompt or "") and any(not x.strip() for x in str(prompt).split("||")):
            errs.append("窗口 prompt 存在空块：每个 || 分隔出的窗口都必须有正文")
        blocks = prompt_block_count(prompt)
        if blocks != want:
            errs.append(f"窗口 prompt blocks={blocks} 与窗口数 {want} 不一致；"
                        "必须一窗一块，禁止多写让末块重复或整段复制")
    return errs
