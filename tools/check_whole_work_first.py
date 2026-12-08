"""Whole-Work-First 硬门：先有母稿，再有分段提示词。

用法:
    python -I -X utf8 -B tools/check_whole_work_first.py <项目根>

判定:
1. 项目里已有分段提示词目录 prompts/ → 必须有对应母稿文件；
2. 母稿的时间轴必须覆盖全片/全集：起点 ≈ 0，终点 ≈ 作品总时长；
3. 母稿不许是目录/摘要壳子：正文至少 3 个时间码。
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
PROMPT_GLOBS = {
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


def detect_route(root: Path) -> str | None:
    prompts = root / "prompts"
    if not prompts.is_dir():
        return None
    for route, globs in PROMPT_GLOBS.items():
        for pattern in globs:
            if any(prompts.glob(pattern)):
                return route
    return None


def check(root: Path) -> tuple[bool, str]:
    route = detect_route(root)
    if route is None:
        return True, "没有分段提示词，无需母稿"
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
    return True, f"{route}: 母稿覆盖 0–{end:.2f}s / 总长 {total:.2f}s，OK"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("用法: check_whole_work_first.py <项目根>")
        return 2
    root = Path(argv[1]).expanduser().resolve()
    ok, msg = check(root)
    print(("WHOLE-WORK-FIRST OK " if ok else "WHOLE-WORK-FIRST FAIL ") + msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
