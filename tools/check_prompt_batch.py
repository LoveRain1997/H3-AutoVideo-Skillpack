"""Prompt batch completeness gate - route aware (SEG / JOB / SCENE).

Usage: python -I -X utf8 -B tools/check_prompt_batch.py <project-root>

Route detection: task/creative_context.json.route -> task/build-config.json.mode
-> legacy filename fallback. Dance/motion_transfer use SEG files, drama uses JOB
files, galgame uses SCENE files. Expected counts come from the route's plan:
  - dance / motion_transfer: cuts_manifest.json or project.json (legacy)
  - drama: task/drama/drama-plan.json jobs[]
  - galgame: task/galgame/story-master.json scene_count / route_graph nodes

Other checks: ids unique and present, version identical to the master,
duration within tolerance (video routes only), prompts newer than the master,
'## H3 BODY' marker (video routes), compile_status.json consistency.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

FRONT = re.compile(r"^---\s*$(.*?)^---\s*$", re.S | re.M)
VERSION = re.compile(r"(?m)^version:\s*(\S+)\s*$")
DURATION = re.compile(r"(?m)^duration_audio:\s*([0-9.]+)\s*$")
SEGMENT = re.compile(r"(?m)^segment:\s*(\S+)\s*$")
MASTER_BY_ROUTE = {
    "dance": "task/master-prompt.md",
    "drama": "task/episode-master.md",
    "motion_transfer": "task/transfer-master.md",
    "galgame": "task/story-master.md",
}
PATTERN_BY_ROUTE = {
    "dance": ("seg*.md", "SEG*.md"),
    "motion_transfer": ("seg*.md", "SEG*.md", "MT*.md"),
    "drama": ("job*.md", "JOB*.md"),
    "galgame": ("scene*.md", "SCENE*.md"),
}


def _route(root: Path) -> str | None:
    ctx = root / "task" / "creative_context.json"
    if ctx.is_file():
        try:
            r = json.loads(ctx.read_text(encoding="utf-8")).get("route")
        except (json.JSONDecodeError, OSError):
            r = None
        if r in MASTER_BY_ROUTE:
            return r
    cfg = root / "task" / "build-config.json"
    if cfg.is_file():
        try:
            m = json.loads(cfg.read_text(encoding="utf-8")).get("mode")
        except (json.JSONDecodeError, OSError):
            m = None
        if m in MASTER_BY_ROUTE:
            return m
    prompts = root / "prompts"
    if prompts.is_dir():
        for route, patterns in PATTERN_BY_ROUTE.items():
            for pattern in patterns:
                if any(prompts.glob(pattern)):
                    return route
    return None


def _expected_segments(root: Path, route: str | None) -> list[tuple[str, float]]:
    if route == "drama":
        plan = root / "task" / "drama" / "drama-plan.json"
        if plan.is_file():
            doc = json.loads(plan.read_text(encoding="utf-8"))
            jobs = [j for sc in doc.get("scenes", []) for j in sc.get("jobs", [])]
            return [(j.get("job_id"), float(j.get("duration_seconds") or 0)) for j in jobs]
    if route == "galgame":
        story = root / "task" / "galgame" / "story-master.json"
        if story.is_file():
            doc = json.loads(story.read_text(encoding="utf-8"))
            count = doc.get("scene_count") or len(doc.get("route_graph", {}).get("nodes") or [])
            return [(f"SCENE{i:02d}", 0.0) for i in range(1, int(count) + 1)]
    manifest = root / "task" / "cuts_manifest.json"
    if manifest.is_file():
        data = json.loads(manifest.read_text(encoding="utf-8"))
        return [(f"SEG{s['seg']:02d}", float(s["length"])) for s in data["segments"]]
    project = root / "project.json"
    if project.is_file():
        data = json.loads(project.read_text(encoding="utf-8"))
        scenes = data.get("scenes") if isinstance(data, dict) else data
        return [(s["id"], float(s["seconds"])) for s in scenes]
    return []


def check(root: Path, prompts_dir: Path) -> tuple[bool, list[str]]:
    errs: list[str] = []
    route = _route(root)
    expected = _expected_segments(root, route)
    patterns = PATTERN_BY_ROUTE.get(route or "dance", ("seg*.md",))
    files = sorted({f for pattern in patterns for f in prompts_dir.glob(pattern)})
    if len(files) != len(expected):
        errs.append(f"段数不符：应为 {len(expected)}，实际 {len(files)}（route={route}）")

    master_rel = MASTER_BY_ROUTE.get(route or "dance", "task/master-prompt.md")
    master = root / master_rel
    if not master.is_file():
        return False, [f"缺母稿：{master_rel} 是分段提示词的唯一版本源"]
    mver = VERSION.search(master.read_text(encoding="utf-8", errors="ignore")[:2000])
    if not mver:
        errs.append(f"{master.name}: 缺 version 行，无法锁定批次版本")
    mtime = master.stat().st_mtime

    want = {seg: dur for seg, dur in expected}
    seen: set[str] = set()
    video_route = route != "galgame"
    for f in files:
        text = f.read_text(encoding="utf-8", errors="ignore")
        head = FRONT.search(text)
        front = head.group(1) if head else ""
        seg_val = SEGMENT.search(front).group(1) if front and SEGMENT.search(front) else None
        if video_route and not seg_val:
            errs.append(f"{f.name}: front-matter 缺 segment")
            continue
        if seg_val:
            if seg_val in seen:
                errs.append(f"{f.name}: 段号重复 {seg_val}")
            seen.add(seg_val)
            if seg_val not in want:
                errs.append(f"{f.name}: 段号 {seg_val} 不在计划里")
                continue
        dur = DURATION.search(front) if front else None
        if video_route:
            if not dur:
                errs.append(f"{f.name}: 缺 duration_audio")
            elif seg_val in want:
                got, exp = float(dur.group(1)), want[seg_val]
                if exp and abs(got - exp) > 0.01:
                    errs.append(f"{f.name}: duration_audio {got} 与计划 {exp} 不符")
        ver = VERSION.search(text[:2000])
        if not ver:
            errs.append(f"{f.name}: 缺 version")
        elif mver and ver.group(1) != mver.group(1):
            errs.append(f"{f.name}: version {ver.group(1)} ≠ 母稿 {mver.group(1)}（新旧混版）")
        if f.stat().st_mtime < mtime - 1:
            errs.append(f"{f.name}: 比母稿旧，疑似旧稿未重写")
        if video_route and "## H3 BODY" not in text:
            errs.append(f"{f.name}: 缺 '## H3 BODY' 标记")

    if video_route:
        missing = sorted(set(want) - seen)
        if missing:
            errs.append("缺段：" + ", ".join(missing))

    status_file = root / "task" / "compile_status.json"
    if status_file.is_file():
        try:
            st = json.loads(status_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            errs.append("compile_status.json 不是合法 JSON")
        else:
            items = st.get("segments") or []
            by_seg = {i.get("seg"): i for i in items if isinstance(i, dict)}
            for seg in want:
                entry = by_seg.get(seg)
                if not entry:
                    errs.append(f"compile_status: 缺 {seg}")
                    continue
                if entry.get("status") != "ok":
                    errs.append(f"compile_status: {seg} 状态 {entry.get('status')}，整批标记 INCOMPLETE")
                if mver and entry.get("version") != mver.group(1):
                    errs.append(f"compile_status: {seg} 版本与母稿不一致")
    return (not errs), errs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", nargs="?", help="项目根目录（默认当前目录）")
    args = ap.parse_args(argv)
    root = Path(args.root or ".").expanduser().resolve()
    prompts_dir = root / "prompts"
    if not prompts_dir.is_dir():
        print("PROMPT-BATCH OK 没有分段提示词，跳过")
        return 0
    ok, errs = check(root, prompts_dir)
    if ok:
        print("PROMPT-BATCH OK 全部分段与母稿同版本、段号与时长一致")
        return 0
    print("PROMPT-BATCH FAIL")
    for e in errs:
        print("  - " + e)
    return 1


if __name__ == "__main__":
    sys.exit(main())
