"""ComfyUI ``MiniMaxH3ContextWindows`` same-Job windowed long-take planning.

ComfyUI 0.44+ ships the built-in model patch node ``MiniMaxH3ContextWindows``
(``comfy_extras/nodes_context_windows.py``).  It samples one Job in overlapping
context windows (``context_length`` / ``context_overlap`` on the 17j+5 frame
grid, defaults 124 / 39).  ComfyUI 0.48 added ``sequential_steps`` and
``carry_frames`` for sequential window continuation before the joint finish.

This module computes the deterministic plan written to a scene's
``window_plan`` and validates it.  It does NOT decide art/story structure and
does NOT require manual frame parameters from the director.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
for _p in (str(REPO / "tools"), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import engine_limits as el  # noqa: E402
import tela_window_plan as tw  # noqa: E402

SCHEMA = "cf-window-plan/v1"
ENGINE = "comfyui"
NODE_CLASS = "MiniMaxH3ContextWindows"
GRID = tw.GRID            # 17
BASE = tw.BASE            # 5
MIN_WINDOW_FRAMES = 22    # node context_length min=22 (=17*1+5)
MIN_OVERLAP_FRAMES = 5    # node context_overlap min=5 (=17*0+5)
DEFAULT_WINDOW_FRAMES = 124
DEFAULT_OVERLAP = 39
DEFAULT_SEQUENTIAL_STEPS = 0
DEFAULT_CARRY_FRAMES = 5
DEFAULT_FUSE_METHOD = "pyramid"
DEFAULT_FREENOISE = True
MAX_WINDOW_FRAMES = 16388  # large upper bound; validator only checks grid/positive
SEQUENTIAL_FIELDS = ("sequential_steps", "carry_frames")

frames_from_seconds = tw.frames_from_seconds
seconds_from_frames = tw.seconds_from_frames


def grid5_ok(frames) -> bool:
    return (isinstance(frames, int) and not isinstance(frames, bool)
            and frames >= MIN_OVERLAP_FRAMES and frames % GRID == BASE)


def grid_ok(frames) -> bool:
    return grid5_ok(frames) and frames >= MIN_WINDOW_FRAMES


def overlap_ok(overlap, frames) -> bool:
    return (grid5_ok(overlap) and overlap < frames
            and (frames - overlap) % GRID == 0)


def window_count(total_frames: int, window_frames: int, overlap: int) -> int:
    return tw.window_count(total_frames, window_frames, overlap)


def intervals(total_frames: int, window_frames: int, overlap: int) -> list[dict]:
    """Actual same-Job windows: 1-based block, frame span and seconds (24fps defaults)."""
    total = int(total_frames)
    wf = int(window_frames)
    ov = int(overlap)
    stride = wf - ov
    if stride <= 0:
        raise ValueError("context_overlap 必须小于 context_length")
    starts: list[int] = [0]
    if total > wf:
        while starts[-1] + wf < total:
            starts.append(starts[-1] + stride)
        if starts[-1] + wf > total:
            starts[-1] = max(0, total - wf)
    out: list[dict] = []
    for i, start in enumerate(starts, 1):
        end = min(total, start + wf)
        out.append({"block": i, "start_frame": start, "end_frame": end})
    return out


def _normalize_frames(value, default: int) -> int:
    if value is None:
        return int(default)
    if isinstance(value, bool) or not isinstance(value, int):
        try:
            value = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"窗口帧数必须是整数，得到 {value!r}") from exc
    return int(value)


def plan(*, seconds: float, fps: int | None = None, render_strategy: str = "",
         frames: int | None = None, overlap: int | None = None,
         sequential_steps: int | None = None, carry_frames: int | None = None,
         fuse_method: str | None = None, freenoise: bool | None = None,
         split_conds_to_windows: bool | None = None) -> dict:
    """Build a deterministic ComfyUI window plan for one Job.

    ``render_strategy`` empty defaults to single_pass only when ``seconds`` fits
    the ordinary ComfyUI single-window limit; longer shots must explicitly ask
    for ``windowed_long_video`` (same rule as Tela: Python never decides the
    art structure from duration alone).
    """
    fps = int(fps or 24)
    total = frames_from_seconds(seconds, fps)
    strategy = str(render_strategy or "").strip().lower()
    limits = el.limits_for(ENGINE)
    if strategy not in ("", "single_pass", "windowed_long_video"):
        raise ValueError(f"窗口规划不支持 render_strategy={strategy!r}")
    if not strategy:
        if float(seconds) > float(limits.single_pass_seconds) + 1e-6:
            raise ValueError(
                f"{seconds:g}s 超过 ComfyUI 普通单窗上限 {limits.single_pass_seconds:g}s；"
                "请由导演显式选择 windowed_long_video（同 Job 窗口化）或拆分镜头")
        strategy = "single_pass"
    if strategy == "single_pass":
        if float(seconds) > float(limits.single_pass_seconds) + 1e-6:
            raise ValueError(
                f"ComfyUI single_pass 上限 {limits.single_pass_seconds:g}s；"
                f"{seconds:g}s 请显式选择 windowed_long_video（同 Job 窗口化）")
        return {
            "schema": SCHEMA,
            "engine": ENGINE,
            "node_class": NODE_CLASS,
            "render_strategy": "single_pass",
            "total_frames": total,
            "frames": total,
            "overlap": 0,
            "sequential_steps": 0,
            "carry_frames": 0,
            "fuse_method": str(fuse_method or DEFAULT_FUSE_METHOD),
            "freenoise": bool(DEFAULT_FREENOISE if freenoise is None else freenoise),
            "expected_windows": 1,
            "duration_seconds": seconds_from_frames(total, fps),
            "windows": [{"block": 1, "start_frame": 0, "end_frame": total}],
        }
    if float(seconds) > float(limits.max_segment_seconds) + 1e-6:
        raise ValueError(
            f"{seconds:g}s 超过 ComfyUI windowed_long_video 工程上限 "
            f"{limits.max_segment_seconds:g}s")
    wf = _normalize_frames(frames, DEFAULT_WINDOW_FRAMES)
    ov = _normalize_frames(overlap, DEFAULT_OVERLAP)
    if not grid_ok(wf):
        raise ValueError(
            f"context_length={wf} 不符合 H3 17j+5 网格（最小 {MIN_WINDOW_FRAMES}，"
            "如 22/39/56/107/124/141/…）")
    if not overlap_ok(ov, wf):
        raise ValueError(
            f"context_overlap={ov} 必须是 17j+5（最小 {MIN_OVERLAP_FRAMES}）且小于 "
            f"context_length={wf}；窗口步长必须是 17 的倍数")
    seq = _normalize_frames(sequential_steps if sequential_steps is not None
                            else DEFAULT_SEQUENTIAL_STEPS, DEFAULT_SEQUENTIAL_STEPS)
    if seq < 0 or seq > 10000:
        raise ValueError(f"sequential_steps={seq} 越界（0..10000）；0=联合采样，>0=逐窗前 N 步续接")
    carry = _normalize_frames(carry_frames if carry_frames is not None
                              else DEFAULT_CARRY_FRAMES, DEFAULT_CARRY_FRAMES)
    if not grid5_ok(carry):
        raise ValueError(f"carry_frames={carry} 不符合 17j+5 网格（最小 {MIN_OVERLAP_FRAMES} 且 ≥5）")
    fuse = str(fuse_method or DEFAULT_FUSE_METHOD)
    if fuse not in ("pyramid", "overlap", "ease_in", "ease_out", "linear"):
        # ComfyUI ContextFuseMethods list is broad; accept any non-empty string,
        # only reject obviously empty values.  Keep unknown values for live
        # engine validation instead of inventing a local whitelist.
        if not fuse.strip():
            raise ValueError("fuse_method 不能为空")
    expected = window_count(total, wf, ov)
    if expected < 2:
        raise ValueError(
            f"Job {seconds:g}s / {total} 帧按 context_length={wf} 只产生 1 个窗口；"
            "单窗请用 single_pass，或把同 Shot 合并为一个长 Job")
    return {
        "schema": SCHEMA,
        "engine": ENGINE,
        "node_class": NODE_CLASS,
        "render_strategy": "windowed_long_video",
        "total_frames": total,
        "frames": wf,
        "overlap": ov,
        "sequential_steps": seq,
        "carry_frames": carry,
        "fuse_method": fuse,
        "freenoise": bool(DEFAULT_FREENOISE if freenoise is None else freenoise),
        "split_conds_to_windows": bool(split_conds_to_windows or False),
        "expected_windows": expected,
        "duration_seconds": seconds_from_frames(total, fps),
        "windows": intervals(total, wf, ov),
    }


def validate_plan(plan_doc: dict, *, engine: str = ENGINE,
                  seconds: float | None = None, fps: int | None = None,
                  strategy: str | None = None) -> list[str]:
    """Validate a CF window plan; [] means the plan contract holds."""
    errs: list[str] = []
    if engine != ENGINE:
        if plan_doc:
            errs.append("ComfyUI window_plan 只允许 engine=comfyui")
        return errs
    p = plan_doc if isinstance(plan_doc, dict) else {}
    st = str(strategy or p.get("render_strategy") or "").strip().lower()
    if st not in ("single_pass", "windowed_long_video"):
        errs.append(f"ComfyUI 段 render_strategy 只能是 single_pass / windowed_long_video，实际 {st!r}")
        return errs
    if st == "single_pass":
        if p.get("expected_windows", 1) != 1:
            errs.append(f"single_pass 的 expected_windows 必须为 1，实际 {p.get('expected_windows')}")
        if p.get("overlap"):
            errs.append("single_pass 不应设置 context_overlap")
        return errs
    frames = p.get("frames")
    if not grid_ok(frames):
        errs.append(f"windowed_long_video 的 context_length={frames!r} 不符合 17j+5 网格"
                    f"（最小 {MIN_WINDOW_FRAMES}）")
    total = p.get("total_frames")
    if not isinstance(total, int) or isinstance(total, bool) or total <= 0:
        errs.append("windowed_long_video 缺有效 total_frames")
    ov = p.get("overlap")
    if not isinstance(ov, int) or isinstance(ov, bool) or ov < MIN_OVERLAP_FRAMES:
        errs.append(f"windowed_long_video 的 context_overlap 必须 ≥{MIN_OVERLAP_FRAMES}")
    elif isinstance(frames, int) and not overlap_ok(ov, frames):
        errs.append(f"context_overlap={ov} 与 context_length={frames} 不满足 17j+5 网格或越界")
    for key, lo, hi in (("sequential_steps", 0, 10000), ("carry_frames", MIN_OVERLAP_FRAMES, 10000)):
        v = p.get(key)
        if v is None:
            continue
        if not isinstance(v, int) or isinstance(v, bool) or not (lo <= v <= hi):
            errs.append(f"{key}={v!r} 越界（{lo}..{hi}）")
        elif key == "carry_frames" and not grid5_ok(v):
            errs.append(f"carry_frames={v} 不符合 17j+5 网格")
    if not str(p.get("fuse_method") or "").strip():
        errs.append("windowed_long_video 缺 fuse_method")
    if isinstance(frames, int) and isinstance(ov, int) and grid_ok(frames) and overlap_ok(ov, frames):
        if isinstance(total, int) and total > 0:
            want = window_count(total, frames, ov)
            if want < 2:
                errs.append("windowed_long_video 必须实际生成至少两个窗口")
            got = p.get("expected_windows")
            if got != want:
                errs.append(f"expected_windows={got!r} 与计算值 {want} 不一致"
                            f"（total={total}, frames={frames}, overlap={ov}）")
            windows = p.get("windows")
            if isinstance(windows, list) and len(windows) != want:
                errs.append(f"windows 列表长度 {len(windows)} 与窗口数 {want} 不一致")
    if seconds is not None and fps is not None and isinstance(total, int):
        want_total = frames_from_seconds(seconds, fps)
        if total != want_total:
            errs.append(f"total_frames={total} 与实际时长换算 {want_total} 不一致")
    return errs
