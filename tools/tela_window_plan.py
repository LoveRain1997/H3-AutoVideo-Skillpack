#!/usr/bin/env python3
"""Tela Long Video 窗口规划（tela-window-plan/v1）。

原则：窗口数由代码从最终帧数与窗口参数计算，AI 不手填 expected_windows。
plan 只做算术。probe 和 advise 只在规划及执行阶段调用，不加载模型。
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import threading
import tempfile

GRID = 17
BASE = 5
MIN_WINDOW_FRAMES = 39
TELA_PROFILES = Path(__file__).resolve().parents[1] / "templates" / "tela" / "profiles.json"


def production_policy() -> dict:
    """One production-window policy source: profiles.json single_pass_policy."""
    try:
        doc = json.loads(TELA_PROFILES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return ((doc.get("vram_guidance") or {}).get("single_pass_policy") or {})


def production_fps() -> int:
    return int(production_policy().get("fps") or 24)


def ordinary_single_pass_seconds(fps: int | None = None) -> float:
    """Regular single-pass production ceiling in seconds (not an engine limit).

    The ceiling is evaluated against the authored target duration; the legal
    frame count is rounded up onto the 17j+5 grid (15 s at 24 fps -> 362 frames).
    """
    return float(production_policy().get("ordinary_single_pass_max_seconds") or 15)


def ordinary_single_pass_frames(fps: int | None = None) -> int:
    """Grid-legal ceiling for the ordinary single-pass production window."""
    fps = int(fps or production_fps())
    n = max(5, int(math.ceil(ordinary_single_pass_seconds(fps) * fps)))
    return max(MIN_WINDOW_FRAMES, ((n - BASE + GRID - 1) // GRID) * GRID + BASE)


def production_limit_for(strategy: str | None, fps: int | None = None, *,
                         max_segment_seconds: float | None = None) -> float:
    """Duration bound for the production-selected render strategy.

    Ordinary single_pass is bounded by the 15 s target duration; Tela's 651
    frame engine boundary is a provider capability, not a creative target.
    windowed_long_video and multi_shot are both multi-window production forms:
    the former windows one uninterrupted shot, the latter renders storyboard
    shots separately and stitches them, so the Job bound is the segment cap.
    """
    if str(strategy or "") in ("windowed_long_video", "multi_shot"):
        cap = max_segment_seconds
        if cap is None:
            cap = float(production_policy().get("max_segment_seconds") or 600)
        return float(cap)
    return ordinary_single_pass_seconds(fps)


_POLICY = production_policy()
DEFAULT_FPS = production_fps()
SINGLE_PASS_MAX_FRAMES = int(_POLICY.get("single_pass_frames") or 651)  # Provider sampling boundary
ORDINARY_SINGLE_PASS_MAX_FRAMES = ordinary_single_pass_frames()         # Production window policy
DEFAULT_WINDOW_FRAMES = int(_POLICY.get("recommended_short_window_frames")
                            or _POLICY.get("default_window_frames") or 124)
DEFAULT_OVERLAP = int(_POLICY.get("default_overlap") or 22)
DEFAULT_BLEND = "warmup:4:5"
DEFAULT_ROPE = "global"
BLENDS = ("warmup:4:5", "pin", "pin:carry", "average")
ZERO_HISTORY_ONLY = ("warmup:4:5", "average")
ALL_SAMPLER = ("pin", "pin:carry")
# Tela 0.6.1 的 0-history 采样器（可与全部 window-blend 同用）；其余为 1–2 历史槽，
# 分窗只允许 pin / pin:carry。heun / dpm2 / ddim 在 0.6.x 已不存在，不再列入。
ZERO_HISTORY_SAMPLERS = ("lcm", "euler", "euler_ancestral")
STRATEGIES = ("single_pass", "windowed_long_video", "multi_shot", "addguide_chain")


def frames_from_seconds(seconds: float, fps: int | None = None) -> int:
    n = max(5, int(math.ceil(float(seconds) * float(fps or production_fps()))))
    return max(5, math.ceil((n - BASE) / GRID) * GRID + BASE)


def seconds_from_frames(frames: int, fps: int | None = None) -> float:
    return round(float(frames) / float(fps or production_fps()), 3)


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


def plan(*, seconds: float, fps: int | None = None, render_strategy: str = "",
         frames: int | None = None, overlap: int | None = None,
         blend: str | None = None, rope: str | None = None,
         guided: bool = False, extend: bool = False) -> dict:
    """生成可写入 project.json 的段级窗口计划。

    ``render_strategy`` 是导演/配置已确定的执行策略；空值只在 ≤15 秒的
    普通单窗范围内作为兼容默认，超过常规单窗上限必须显式选择
    windowed_long_video，不能仅凭时长替导演决定策略。
    """
    fps = int(fps or production_fps())
    total = frames_from_seconds(seconds, fps)
    strategy = str(render_strategy or "").strip().lower()
    if strategy not in ("", "single_pass", "windowed_long_video"):
        raise ValueError(f"窗口规划不支持 render_strategy={strategy!r}")
    if not strategy:
        strategy = strategy_for(total, "", None, SINGLE_PASS_MAX_FRAMES)
        if not strategy:
            raise ValueError(
                f"{seconds:g}s / {total} 帧超过常规单窗 {ordinary_single_pass_seconds(fps):g}s；"
                "请由导演显式选择 windowed_long_video（或拆分镜头），不能用时长自动决定策略")
    if strategy == "single_pass":
        if total > SINGLE_PASS_MAX_FRAMES:
            raise ValueError(
                f"single_pass 只支持 ≤{SINGLE_PASS_MAX_FRAMES} 帧"
                f"（{seconds:g}s 实际 {total} 帧）；"
                "超过请显式用 windowed_long_video，仍在同一个 Job 内滚动窗口")
        if not extend and float(seconds) > ordinary_single_pass_seconds(fps) + 1e-6:
            raise ValueError(
                f"普通单窗 single_pass 上限 {ordinary_single_pass_seconds(fps):g}s；"
                f"{seconds:g}s 请由导演显式选择 windowed_long_video，或拆分镜头")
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
    if (wf - ov) % GRID:
        raise ValueError("窗口步长必须为 17 的倍数，避免引擎取整导致提示词错位")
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
        if "||" in prompt:
            errs.append("single_pass 不接受多窗提示词")
        if type(p.get("total_frames")) is int and grid_ok(p.get("frames")) and p["frames"] < p["total_frames"]:
            errs.append("single_pass 窗口未覆盖整个 Job")
        exp = p.get("expected_windows", 1)
        if exp != 1:
            errs.append(f"single_pass 的 expected_windows 必须为 1，实际 {exp}")
        if p.get("overlap"):
            errs.append("single_pass 不应设置 window overlap")
        if "frames" in p and not grid_ok(p["frames"]):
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
    elif grid_ok(frames) and (frames - ov) % GRID:
        errs.append("窗口步长必须为 17 的倍数")
    blend = str(p.get("blend") or "")
    if blend not in BLENDS:
        errs.append(f"window blend={blend!r} 非法；只认 {' / '.join(BLENDS)}")
    if sampler:
        s = str(sampler).lower()
        zero_history = s in ZERO_HISTORY_SAMPLERS
        if blend in ZERO_HISTORY_ONLY and not zero_history:
            errs.append(f"blend={blend} 只支持 0-history sampler，当前 sampler={sampler!r}")
        if blend in ALL_SAMPLER and not zero_history:
            pass                     # pin 全 sampler 支持
    if str(p.get("rope") or "global") not in ("global", "local"):
        errs.append("window rope 只能是 global / local")
    if (type(total) is int and total > 0 and grid_ok(frames)
            and type(ov) is int and 0 < ov < frames):
        want = window_count(total, frames, ov)
        if want < 2:
            errs.append("windowed_long_video 必须实际生成至少两个窗口")
        got = p.get("expected_windows")
        if got != want:
            errs.append(f"expected_windows={got!r} 与计算值 {want} 不一致"
                        f"（total={total}, frames={frames}, overlap={ov}）")
        if "||" in str(prompt or "") and any(not x.strip() for x in str(prompt).split("||")):
            errs.append("窗口 prompt 存在空块：每个 || 分隔出的窗口都必须有正文")
        parts = [" ".join(x.split()) for x in str(prompt or "").split("||")]
        if any(a and a == b for a, b in zip(parts, parts[1:])):
            errs.append("相邻窗口正文完全重复，请保留重叠动作并写出新增时段")
        blocks = prompt_block_count(prompt)
        if blocks != want:
            errs.append(f"窗口 prompt blocks={blocks} 与窗口数 {want} 不一致；"
                        "必须一窗一块，禁止多写让末块重复或整段复制")
    return errs


# ---------------------------------------------------------------- R3 提示词区间编译
# 只做机械切分：AI 仍写完整 Shot 的 H3 正文，Python 按真实窗口/区间取用带时间码的正文段，
# 不改写动作、摄影或人物描述，也不根据词义猜测归属。

PROMPT_COMPILATION_SCHEMA = "tela-window-prompt-compilation/v1"
_TIME_MARK = re.compile(
    r"(?i)(?:(?P<label>Start state|Handoff|REFERENCE AUTHORITY)\s*:\s*)?"
    r"(?:(?P<pre>At|From)\s+)?"
    r"(?<![\d:])(?P<m1>\d{1,2}):(?P<s1>\d{2})(?:\.(?P<f1>\d{1,3}))?(?![\d:])"
    r"(?:\s+to\s+(?<![\d:])(?P<m2>\d{1,2}):(?P<s2>\d{2})(?:\.(?P<f2>\d{1,3}))?(?![\d:]))?"
)


def _tc_seconds(minutes: str, seconds: str, fraction: str | None) -> float:
    frac = str(fraction or "").ljust(3, "0")[:3]
    return int(minutes) * 60 + int(seconds) + (int(frac) / 1000.0 if frac else 0.0)


def _parse_timecoded_prompt(prompt: str, total_seconds: float) -> dict:
    """Split a full-shot H3 prompt into time-addressed prose units.

    An H3 prompt has global fields (references, look, sound/music) and one
    timecoded ``detailed_description`` / ``integrated_multimodal_description``.
    Global fields before and after the description are kept in every block; the
    preamble inside the description (camera setup, ``[Shot 1]``) is shared too.
    A timecode starts a prose unit; ``At MM:SS.mmm`` lasts until the next
    timecode, ``From ... to ...`` uses its declared interval. No text is rewritten.
    """
    text = str(prompt or "").replace("\r\n", "\n").replace("\r", "\n")
    field_names = ("subject_definitions", "summary", "retention_analysis",
                   "detailed_description", "integrated_multimodal_description",
                   "overall_soundscape", "non_diegetic_music")
    field_re = re.compile(r"(?im)^[ \t]*(%s)[ \t]*:" % "|".join(field_names))
    desc_re = re.compile(r"(?im)^[ \t]*(detailed_description|integrated_multimodal_description)[ \t]*:[ \t]*")
    prefix, suffix = "", ""
    desc_match = desc_re.search(text)
    if desc_match:
        section_start = desc_match.end()
        tail = text[section_start:]
        next_field = field_re.search(tail)
        if next_field:
            section_end = section_start + next_field.start()
            suffix = text[section_end:].strip()
        else:
            section_end = len(text)
        prefix = text[:section_start].rstrip()
        section = text[section_start:section_end]
    else:
        section = text
    marks = list(_TIME_MARK.finditer(section))
    if not marks:
        raise ValueError(
            "完整 Shot 提示词没有时间码，无法按生成区间编译局部提示词；"
            "请用标准 H3 时间码（At MM:SS.mmm / From MM:SS.mmm to MM:SS.mmm）写清动作阶段")
    if re.search(r"\[Shot\s+([2-9]|\d{2,})\b", section, re.I):
        raise ValueError("windowed_long_video 只编译单一不中断 Shot；多镜头 Job 应使用 single_pass/剪辑拆分")
    local_preamble = section[:marks[0].start()].strip()
    first_prefix = ""
    # A label such as "Start state:" belongs to the first timecoded unit, not repeated globally.
    label = re.search(r"((?:Start state|Handoff|REFERENCE AUTHORITY)\s*:\s*)$", local_preamble, re.I)
    if label:
        first_prefix = label.group(1)
        local_preamble = local_preamble[:label.start()].rstrip()
    preamble = "\n".join(part for part in (prefix, local_preamble) if part.strip()).strip()
    if not re.search(r"\[Shot\s+1\]", preamble, re.I):
        preamble = ("[Shot 1]\n" + preamble).strip()
    units = []
    for index, mark in enumerate(marks):
        end_pos = marks[index + 1].start() if index + 1 < len(marks) else len(section)
        unit_text = section[mark.start():end_pos].strip()
        if index == 0 and first_prefix:
            unit_text = first_prefix + unit_text
        start = _tc_seconds(mark.group("m1"), mark.group("s1"), mark.group("f1"))
        explicit_end = (_tc_seconds(mark.group("m2"), mark.group("s2"), mark.group("f2"))
                        if mark.group("m2") is not None else None)
        if explicit_end is not None and explicit_end <= start:
            raise ValueError(f"提示词时间区间无效：{mark.group(0)!r}")
        if start >= total_seconds + 0.05:
            raise ValueError(f"提示词时间码 {start:.3f}s 超出当前生成区间 {total_seconds:.3f}s")
        units.append({"start": start, "end": explicit_end, "text": unit_text,
                      "explicit_interval": explicit_end is not None})
    for i, unit in enumerate(units):
        if unit["end"] is None:
            later = next((u["start"] for u in units[i + 1:] if u["start"] > unit["start"]), None)
            unit["end"] = later if later is not None else max(total_seconds, unit["start"])
    return {"preamble": preamble, "suffix": suffix, "units": units}


def compile_prompt_blocks(prompt: str, windows: list[dict], *, fps: int | None = None,
                          total_seconds: float | None = None) -> dict:
    """Compile one full-shot timecoded prompt into one valid local prompt per interval.

    ``windows`` items need ``start_frame`` / ``end_frame`` (end exclusive) and may
    carry ``block``. The compiler selects every timecoded unit intersecting the
    interval, keeps the shared global preamble/suffix in every block, and joins
    blocks with Tela's ``||`` protocol. It never invents or rewrites action prose.
    """
    if not isinstance(windows, list) or not windows:
        raise ValueError("没有生成区间，无法编译局部提示词")
    fps = int(fps or production_fps())
    total_frames = max(int(w.get("end_frame") or 0) for w in windows)
    total = float(total_seconds if total_seconds is not None else total_frames / float(fps))
    parsed = _parse_timecoded_prompt(prompt, total)
    preamble, suffix, units = parsed["preamble"], parsed["suffix"], parsed["units"]
    blocks, rows, prev_ids = [], [], None
    for index, win in enumerate(windows, 1):
        start_frame = int(win.get("start_frame") if win.get("start_frame") is not None else 0)
        end_frame = int(win.get("end_frame") if win.get("end_frame") is not None else 0)
        if end_frame <= start_frame:
            raise ValueError(f"第 {index} 个生成区间无效：[{start_frame}, {end_frame})")
        win_start, win_end = start_frame / float(fps), end_frame / float(fps)
        selected = []
        for uid, unit in enumerate(units):
            # half-open overlap, plus events exactly at the window start
            if unit["start"] < win_end - 1e-9 and (
                    unit["end"] > win_start + 1e-9
                    or (unit["start"] >= win_start - 1e-9 and unit["start"] < win_end - 1e-9)):
                selected.append(uid)
        if not selected:
            raise ValueError(
                f"第 {index} 个生成区间 {win_start:.3f}s–{win_end:.3f}s 没有可用的时间码正文段；"
                "请在完整 Shot 提示词中为该时段写出动作阶段")
        if prev_ids is not None:
            prev_end_frame = int(windows[index - 2].get("end_frame") or 0)
            prev_end = prev_end_frame / float(fps)
            new_ids = [uid for uid in selected if uid not in prev_ids
                       and units[uid]["start"] < win_end - 1e-9
                       and units[uid]["end"] > prev_end - 1e-9]
            if not new_ids:
                raise ValueError(
                    f"第 {index} 个窗口相对上一窗口没有新增时间码正文段（窗口 {win_start:.3f}s–{win_end:.3f}s）；"
                    "完整 Shot 提示词必须为新增时段写清推进动作，不能整段复制")
        body = "\n".join(
            part for part in [preamble] + [units[uid]["text"] for uid in selected] + [suffix]
            if part.strip()).strip()
        if "||" in body:
            raise ValueError("被编译的完整 Shot 提示词不能预先包含 ||；如已手工分块请直接作为预编译 prompt 使用")
        if blocks and body == blocks[-1]:
            raise ValueError(f"第 {index} 个窗口提示词与上一窗口完全相同；请为新增时段补充动作")
        blocks.append(body)
        rows.append({
            "block": index,
            "start_frame": start_frame,
            "end_frame": end_frame,
            "start_s": round(win_start, 5),
            "end_s": round(win_end, 5),
            "unit_indices": selected,
            "unit_starts_s": [round(units[uid]["start"], 5) for uid in selected],
            "chars": len(body),
        })
        prev_ids = set(selected)
    return {
        "schema": PROMPT_COMPILATION_SCHEMA,
        "mode": "compiled_from_full_shot",
        "prompt": " || ".join(blocks),
        "blocks": rows,
        "window_count": len(blocks),
        "preamble_chars": len(preamble),
        "source_chars": len(str(prompt or "")),
    }


def compile_window_prompts(prompt: str, plan_doc: dict, *, fps: int | None = None) -> dict:
    """Compile a full-shot prompt into Tela window prompt blocks for a validated plan."""
    fps = int(fps or production_fps())
    p = plan_doc if isinstance(plan_doc, dict) else {}
    if str(p.get("render_strategy") or "") != "windowed_long_video":
        raise ValueError("compile_window_prompts 只处理 windowed_long_video 窗口计划")
    total_frames = int(p.get("total_frames") or 0)
    if total_frames <= 0:
        raise ValueError("window_plan 缺有效 total_frames")
    wins = intervals(p, fps)
    result = compile_prompt_blocks(prompt, wins, fps=fps,
                                   total_seconds=total_frames / float(fps))
    errs = validate_plan(p, prompt=result["prompt"], engine="tela",
                         transport="cli", strategy="windowed_long_video")
    if errs:
        raise ValueError("；".join(errs))
    for row, win in zip(result["blocks"], wins):
        row["repeat_frames"] = win.get("repeat_frames")
        row["advance_frames"] = win.get("advance_frames")
        row["advance_start_s"] = win.get("advance_start_s")
    return result


def prompt_matches_compiled(source_body: str, scene: dict, *, fps: int | None = None) -> bool:
    """Whether a project scene prompt is the deterministic compilation of source_body."""
    fps = int(fps or production_fps())
    source = str(source_body or "")
    compiled = str((scene or {}).get("prompt") or "")
    if str((scene or {}).get("render_strategy") or "") != "windowed_long_video":
        return source == compiled
    plan_doc = (scene or {}).get("window_plan")
    if not isinstance(plan_doc, dict) or fps <= 0:
        return False
    try:
        if source == compiled:
            return not validate_plan(plan_doc, prompt=compiled, engine="tela",
                                     transport="cli", strategy="windowed_long_video")
        return compile_window_prompts(source, plan_doc, fps=fps)["prompt"] == compiled
    except (TypeError, ValueError):
        return False


def alternative_window_plan(seconds: float, fps: int | None = None, *,
                            guided: bool = False) -> dict | None:
    """Return a real multi-window alternative, or None when only single_pass exists.

    A 12 s (or 8–10 s) single-shot can be generated either in one pass or as
    overlapping windows. That is a director choice, not a Python default.
    """
    try:
        planned = plan(seconds=seconds, fps=fps, render_strategy="windowed_long_video",
                       guided=guided)
    except ValueError:
        return None
    return planned if planned.get("expected_windows", 1) >= 2 else None


def strategy_for(total, declared="", request=None, capacity=SINGLE_PASS_MAX_FRAMES):
    """Return only an explicit or unambiguous execution strategy.

    Explicit declarations are preserved. A window_plan request means
    windowed_long_video. An empty declaration falls back to single_pass only
    when no multi-window alternative exists (a short clip that fits one
    window); when both single_pass and windowed_long_video are feasible the
    function returns "" so the director must choose.
    """
    if declared:
        return str(declared).strip().lower()
    if request:
        return "windowed_long_video"
    fps = production_fps()
    limit = int(total) if total is not None else 0
    if limit <= ordinary_single_pass_frames(fps):
        if alternative_window_plan(seconds_from_frames(limit, fps), fps) is None:
            return "single_pass"
        return ""
    return ""


def intervals(p, fps):
    """Frame ranges are end-exclusive. The final window is flush with the end."""
    total, width = p["total_frames"], p["frames"]
    stride = width - p["overlap"]
    starts = [max(0, min(i * stride, total - width)) for i in range(p["expected_windows"])]
    rows = []
    previous = 0
    for index, start in enumerate(starts, 1):
        end = min(total, start + width)
        # The shared interval can exceed the requested overlap on the final window.
        rows.append(dict(block=index, start_frame=start, end_frame=end,
                         start_s=round(start/fps, 5), end_s=round(end/fps, 5),
                         repeat_frames=[start, previous], advance_frames=[previous, end],
                         advance_start_s=round(previous/fps, 5)))
        previous = end
    return rows


def probe():
    import resource_runtime
    import tela_env
    report = resource_runtime.probe_gpu()
    host = {"gpu": resource_runtime.primary_gpu(report),
            "gpus": report.get("devices") or [],
            "gpu_status": report.get("status") or "UNKNOWN",
            "gpu_probe_error": report.get("error"),
            "ram_gib": tela_env.host_ram_gb() or None,
            "media": {k: bool(shutil.which(k)) for k in ("ffmpeg", "ffprobe")}}
    return host


def history_path(key):
    return Path(os.getenv("H3AV_HOME") or Path.home() / ".h3-autovideo") / "renders" / (key + ".json")


class DevicePeak:
    """Sample device-wide memory during the actual CLI child, never on cache hits."""
    def __init__(self, gpu):
        self.gpu = gpu
        self.peak = None
        self.stop = threading.Event()

    def sample(self):
        while not self.stop.is_set():
            current = probe().get("gpu")
            if current and all(current[k] == self.gpu[k] for k in ("name", "driver", "total_mb")):
                used = current["total_mb"] - current["free_mb"]
                self.peak = max(self.peak or 0, used)
            self.stop.wait(2)

    def __enter__(self):
        self.worker = threading.Thread(target=self.sample, daemon=True)
        self.worker.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.worker.join(timeout=5)


def recent(key):
    try:
        doc = json.loads(history_path(key).read_text(encoding="utf8"))
        if not isinstance(doc, dict):
            return []
        rows = doc.get("samples", [doc])
        return [r for r in rows if isinstance(r, dict)
                and r.get("outcome") in ("ok", "oom", "error")
                and grid_ok(r.get("frames")) and r["frames"] <= SINGLE_PASS_MAX_FRAMES
                and type(r.get("free_mb")) is int and r["free_mb"] >= 0
                and all(type(r.get(k)) in (float, int) and math.isfinite(r[k]) and r[k] >= 0
                        for k in ("timestamp", "elapsed_s"))
                and 0 <= time.time() - r["timestamp"] < 30*86400][-20:]
    except (OSError, TypeError, ValueError, OverflowError):
        return []


def record(key, plan, outcome, elapsed, free_mb, peak=None):
    if not key or outcome not in ("ok", "oom", "error"):
        return
    path = history_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = recent(key)[-19:]
    rows.append(dict(outcome=outcome, frames=plan["frames"], free_mb=free_mb,
                     elapsed_s=round(elapsed, 3), timestamp=time.time(),
                     device_peak_mb=peak, windows=plan.get("expected_windows", 1)))
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        out.write(json.dumps({"samples": rows}).encode())
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def performance(rows):
    ok = [r for r in rows if r["outcome"] == "ok"]
    peaks = [r["device_peak_mb"] for r in rows if type(r.get("device_peak_mb")) is int]
    return dict(attempts=len(rows), successes=len(ok), oom=sum(r["outcome"] == "oom" for r in rows),
                success_rate=round(len(ok)/len(rows), 3),
                mean_success_s=round(sum(r["elapsed_s"] for r in ok)/len(ok), 3) if ok else None,
                sampled_device_peak_mb=max(peaks, default=None))


# Estimated free MiB per weighted megapixel, single-pass cap, window width.
RESOURCE_CANDIDATES = ((24000, 481, 141), (14000, 328, 124), (10000, 209, 107), (0, 124, 90))


def advise(host, output, scene, req, transport, version, policy):
    gpu = host.get("gpu")
    fps = int(output.get("fps") or production_fps())
    sec = float(scene["seconds"])
    total = frames_from_seconds(sec, fps)
    mp = (int(output["width"]) * int(output["height"]) / 1e6
          if output.get("width") and output.get("height") else float(output.get("megapixels") or 0))
    refs = len(scene.get("ref_files") or []) + len(scene.get("ref_assets") or [])
    guided = bool(scene.get("video_ref") or scene.get("video_refs"))
    audio = bool(scene.get("audio_file"))
    extend = bool(scene.get("extend_from"))
    if extend:
        total = next_grid(round(sec * fps) + (22 if audio else 39))
    key = None
    prior = None
    cap = SINGLE_PASS_MAX_FRAMES
    wf = DEFAULT_WINDOW_FRAMES
    reason = "unknown_resources"
    if gpu and mp > 0 and math.isfinite(mp) and req.get("checkpoint") and transport == "cli":
        # Heuristic candidates only. Free memory is transient and never part of the decision digest.
        spec = [gpu["name"], gpu["driver"], gpu["total_mb"], version, req, mp,
                output.get("aspect_ratio"), fps, total, refs, guided, audio, policy, RESOURCE_CANDIDATES]
        if extend:
            spec.append("tela_extend")
        key = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()
        load = max(.5, mp) * (1 + .05 * max(0, refs-1) + .15 * guided + .03 * audio)
        if "dit=bf16" in str(req.get("quant")).lower():
            load *= 1.5
        if isinstance(req.get("lora"), list):
            load *= 1 + .05 * max(0, len(req["lora"])-1)
        budget = gpu["free_mb"] / load
        _, cap, wf = next(row for row in RESOURCE_CANDIDATES if budget >= row[0])
        reason = "estimated"
    rows = recent(key) if key else []
    window_success = None
    for old in reversed(rows):
        if old["outcome"] == "oom" and gpu["free_mb"] <= old["free_mb"]:
            if window_success and window_success["frames"] < old["frames"]:
                cap = wf = window_success["frames"]
                reason, prior = "previous_window_success", window_success
                break
            cap = min(cap, old["frames"] - GRID)
            wf = min(wf, cap)
            reason, prior = "previous_oom", old
            break
        if old["outcome"] == "ok" and gpu["free_mb"] >= old["free_mb"]:
            if (old.get("windows", 1) != 1 or old["frames"] < total
                    or total > ordinary_single_pass_frames(fps)):
                if window_success is None and old["frames"] < total:
                    window_success = old
                continue
            cap = wf = old["frames"]
            reason, prior = "previous_success", old
            break
    if window_success and prior is None and total > cap:
        wf = window_success["frames"]
        reason, prior = "previous_window_success", window_success
    result = dict(basis=reason, previous=prior, performance=performance(rows) if rows else None, estimated_single_frames=cap if key else None,
                  total_frames=total, transport=transport, history_key=key)
    # Peak is device-wide and sampled, so only use it to flag headroom risk.
    for sample in reversed(rows):
        peak = sample.get("device_peak_mb")
        if sample["outcome"] == "ok" and sample["frames"] in (wf, total) and type(peak) is int:
            growth = max(0, peak - (gpu["total_mb"] - sample["free_mb"]))
            result["observed_growth_mb"] = growth
            if growth >= gpu["free_mb"]:
                result["peak_warning"] = "当前可用显存不超过上次采样的整卡占用增量，请先复核"
            break
    if cap < MIN_WINDOW_FRAMES:
        return dict(result, action="review_memory")
    if extend:
        if transport != "cli" or fps != 24 or total > SINGLE_PASS_MAX_FRAMES:
            return dict(result, action="review_strategy")
        return dict(result, scene_override={"render_strategy": "single_pass", "extend_from": scene["extend_from"]},
                    action="review_memory" if total > cap else "verify_host" if not key else "review_before_build")
    declared = scene.get("render_strategy")
    request = scene.get("window_plan") or {}
    # Engine-supported single_pass is the default.  Memory estimates and old
    # OOM samples only raise a review risk; they never rewrite the strategy.
    strategy = strategy_for(total, declared, request)
    # Both single_pass and windowed_long_video are viable: this is a real director
    # choice, not a duration rule. Return review_strategy with no silent override.
    if not declared and not request and strategy != "windowed_long_video":
        wf_candidate = choose_window_frames(total)
        if window_count(total, wf_candidate, DEFAULT_OVERLAP) >= 2:
            result["options"] = ["single_pass", "windowed_long_video"]
            result["suggested_strategy"] = "requires_director_choice"
            return dict(result, action="review_strategy")
    if declared and strategy == "windowed_long_video" and not request.get("frames"):
        wf = choose_window_frames(total)  # Mirror the existing explicit build default.
    warnings = []
    if not key and not declared and not request and total <= ordinary_single_pass_frames(fps):
        warnings.append("普通单窗（≤15s）生成，主机容量未知；由导演确认是否改用多窗")
    if strategy == "single_pass" and cap < total:
        warnings.append(
            f"显存风险提示：容量估算约 {cap} 帧 < 实际 {total} 帧；不自动拆窗。"
            "需要规避风险时由导演显式声明 windowed_long_video，"
            "或实际 OOM 后按失败记录重新决策")
        result["risk"] = "memory_budget"
        result["suggested_strategy"] = "windowed_long_video"
    if warnings:
        result["warning"] = "；".join(warnings)
    if strategy == "windowed_long_video" and transport != "cli":
        return dict(result, action="requires_cli")
    if strategy not in ("single_pass", "windowed_long_video") or (
            strategy == "single_pass" and total > ordinary_single_pass_frames(fps)):
        return dict(result, action="review_strategy")
    sampler = str(req.get("sampler") or "").lower()
    p = plan(seconds=sec, fps=fps, render_strategy=strategy, guided=guided,
                frames=request.get("frames", wf), overlap=request.get("overlap"),
                rope=request.get("rope"), blend=request.get("blend") or
                (None if sampler in ZERO_HISTORY_SAMPLERS else "pin"))
    if strategy == "windowed_long_video" and p["expected_windows"] < 2:
        return dict(result, action="review_strategy")
    override = {"render_strategy": strategy}
    if strategy == "windowed_long_video":
        override["window_plan"] = {k: p[k] for k in ("frames", "overlap", "blend", "rope")}
    if result.get("peak_warning"):
        result["warning"] = (
            (result.get("warning", "") + "；") if result.get("warning") else ""
        ) + result.pop("peak_warning")
    blocks = intervals(p, fps)
    for block in blocks:
        block["advance_start_s"] = min(sec, block["advance_start_s"])
        block["action_end_s"] = min(sec, block["end_s"])
    risk = (p["frames"] > cap or (gpu is not None and (
        gpu["free_mb"] < 4096 or result.get("observed_growth_mb", 0) >= gpu["free_mb"])))
    return dict(result, scene_override=override, prompt_windows=blocks,
                action="review_memory" if risk else
                "verify_host" if not key else "review_before_build")


def extend_plan(scenes, scene, fps, transport):
    """Compute Tela cross-Job --extend bridge parameters.

    Default mode is media-tail bridging; the Runner sets plan["latent"]=True when the
    scene declares latent_extend: true (video.latent_extend) to pass a real source
    .safetensors latent instead. Neither mode mixes with windows or hard keyframes.
    """
    ids = [item["id"] for item in scenes]
    i = ids.index(scene["id"])
    if not i or scene.get("extend_from") != ids[i-1]:
        raise ValueError("Extend 只能引用紧邻上一段")
    prev = scenes[i-1]
    if (not scene.get("shot_id") or prev.get("shot_id") != scene["shot_id"]
            or any(s.get("shots", 1) != 1 for s in (prev, scene))
            or scene.get("continuity_mode") not in (None, "same_shot_continuation")):
        raise ValueError("Extend 必须是同一镜头连续动作")
    if transport != "cli" or fps != 24:
        raise ValueError("Extend 当前仅接入 Tela CLI 24fps")
    if (scene.get("render_strategy") not in (None, "", "single_pass")
            or (scene.get("window_plan") or {}).get("render_strategy", "single_pass") != "single_pass"
            or any(scene.get(k) for k in ("first_frame", "last_frame", "pins", "addguide", "video_ref", "video_refs"))):
        raise ValueError("Extend 不与分窗、硬关键帧或其他视频引导混用")
    # Locked video+audio uses 39+51k. Forced audio has its own clock.
    forced = bool(scene.get("audio_file"))
    overlap = 22 if forced else 39
    before = sum(float(s["seconds"]) for s in scenes[:i-1])
    boundary = before + float(prev["seconds"])
    end = round(boundary * fps) - round(before * fps)
    keep = round((boundary + float(scene["seconds"])) * fps) - round(boundary * fps)
    total = next_grid(keep + overlap)
    if end < overlap or keep < 1 or total > SINGLE_PASS_MAX_FRAMES:
        raise ValueError("Extend 源尾不足或含重叠的总帧数越界，请重新比较同 Job 分窗与分段方案")
    return dict(source_job=prev["id"], source_start=end-overlap, overlap=overlap,
                keep=keep, render_frames=total, fps=fps, forced=forced)
