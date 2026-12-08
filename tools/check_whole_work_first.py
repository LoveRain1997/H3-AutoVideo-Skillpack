"""Whole-Work-First gate: the master must exist BEFORE segmented prompts.

Usage:
    python -I -X utf8 -B tools/check_whole_work_first.py <project-root>

Route detection order (never guess from file names when a route is declared):
  1. task/creative_context.json -> route
  2. task/build-config.json -> mode
  3. legacy fallback: prompt file-name patterns (reported as such)

Checks:
  - dance / drama / motion_transfer: master exists, has >=3 timecodes and covers
    0 .. total (from cuts_manifest.json / project.json);
  - galgame: story-master.json declares a full story arc with branches and the
    scene master exists - video duration rules do not apply to a story arc.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

MASTER_BY_ROUTE = {
    "dance": "task/master-prompt.md",
    "drama": "task/episode-master.md",
    "motion_transfer": "task/transfer-master.md",
    "galgame": "task/story-master.md",
}
LEGACY_PROMPT_GLOBS = {
    "dance": ("seg*.md",),
    "motion_transfer": ("seg*.md",),
    "drama": ("job*.md",),
    "galgame": ("scene*.md",),
}
TIME_RE = re.compile(r"(?<!\d)(\d{1,2}):(\d{2})(?:[.:](\d{1,2}))?")
TOLERANCE = 1.5


def _timecodes(text: str) -> list[float]:
    out = []
    for h_or_m, m_or_s, frac in TIME_RE.findall(text):
        value = int(h_or_m) * 60 + int(m_or_s)
        if frac:
            value += int(frac) / (10 ** len(frac))
        out.append(value)
    return out


def _declared_route(root: Path) -> str | None:
    ctx = root / "task" / "creative_context.json"
    if ctx.is_file():
        try:
            route = json.loads(ctx.read_text(encoding="utf-8")).get("route")
        except (json.JSONDecodeError, OSError):
            route = None
        if route in MASTER_BY_ROUTE:
            return route
    cfg = root / "task" / "build-config.json"
    if cfg.is_file():
        try:
            mode = json.loads(cfg.read_text(encoding="utf-8")).get("mode")
        except (json.JSONDecodeError, OSError):
            mode = None
        if mode in MASTER_BY_ROUTE:
            return mode
    return None


def detect_route(root: Path) -> tuple[str | None, str]:
    declared = _declared_route(root)
    if declared:
        return declared, "declared"
    prompts = root / "prompts"
    if prompts.is_dir():
        for route, globs in LEGACY_PROMPT_GLOBS.items():
            for pattern in globs:
                if any(prompts.glob(pattern)):
                    return route, "legacy-filename-fallback"
    return None, "none"


def _total_seconds(root: Path) -> float | None:
    manifest = root / "task" / "cuts_manifest.json"
    if manifest.is_file():
        try:
            meta = json.loads(manifest.read_text(encoding="utf-8")).get("meta", {})
            total = meta.get("total_duration")
            if isinstance(total, (int, float)) and total > 0:
                return float(total)
        except json.JSONDecodeError:
            pass
    project = root / "project.json"
    if project.is_file():
        try:
            data = json.loads(project.read_text(encoding="utf-8"))
            scenes = data.get("scenes") if isinstance(data, dict) else data
            if isinstance(scenes, list) and scenes:
                return sum(float(s.get("seconds") or 0) for s in scenes) or None
        except json.JSONDecodeError:
            pass
    return None


def _check_galgame(root: Path) -> tuple[bool, str]:
    story = root / "task" / "galgame" / "story-master.json"
    if not story.is_file():
        return False, "galgame: 缺 task/galgame/story-master.json（完整剧情弧设计）"
    try:
        data = json.loads(story.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return False, f"galgame: story-master.json 不是合法 JSON ({exc})"
    graph = data.get("route_graph") or {}
    branches = graph.get("branches") or []
    if not branches:
        return False, "galgame: route_graph.branches 为空，未形成有实际意义的选择分支"
    scenes = data.get("scene_count") or len(graph.get("nodes") or [])
    if not scenes or scenes < 2:
        return False, "galgame: 剧情弧不足 2 个 Scene，不是完整章节/弧"
    master = root / "task" / "story-master.md"
    if master.is_file() and "version:" not in master.read_text(encoding="utf-8", errors="ignore"):
        return False, "galgame: story-master.md 缺 version，无法锁定批次"
    return True, f"galgame: 剧情弧 {scenes} Scene / {len(branches)} 分支，OK"


def check(root: Path) -> tuple[bool, str]:
    route, source = detect_route(root)
    if route is None:
        return True, "没有分段提示词，无需母稿"
    if route == "galgame":
        return _check_galgame(root)
    rel_master = MASTER_BY_ROUTE[route]
    master = root / rel_master
    if not master.is_file():
        return False, f"{route}: 已有分段提示词但缺母稿 {rel_master}"
    text = master.read_text(encoding="utf-8", errors="ignore")
    marks = _timecodes(text)
    if len(marks) < 3:
        return False, f"{rel_master}: 时间码不足 3 处，疑似摘要壳子"
    total = _total_seconds(root)
    if total is None:
        return False, f"{rel_master}: 无法从 cuts_manifest/project.json 得到作品总时长"
    start, end = min(marks), max(marks)
    if start > TOLERANCE:
        return False, f"{rel_master}: 时间轴起点 {start:.2f}s，未从 0 开始"
    if end < total - TOLERANCE:
        return False, f"{rel_master}: 时间轴只到 {end:.2f}s，作品总长 {total:.2f}s，未覆盖全片"
    detail = " (route 来源: 文件名兜底)" if source == "legacy-filename-fallback" else ""
    return True, f"{route}: 母稿覆盖 0–{end:.2f}s / 总长 {total:.2f}s，OK{detail}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", nargs="?", help="项目根目录（默认当前目录）")
    args = ap.parse_args(argv)
    root = Path(args.root or ".").expanduser().resolve()
    ok, msg = check(root)
    print(("WHOLE-WORK-FIRST OK " if ok else "WHOLE-WORK-FIRST FAIL ") + msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
