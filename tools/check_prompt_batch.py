"""分段产物完整性硬门：防新旧混版、防漏写。

用法: python -I -X utf8 -B tools/check_prompt_batch.py <项目根>

检查：
1. 段数与 cuts_manifest（或 project.json）一致；
2. 段号 SEG01…SEGN 连续、唯一；
3. 每份提示词与母稿的 version 完全一致（母稿必须是唯一版本源）；
4. 每份 duration_audio 与切片时长一致（±0.01s）；
5. 每份都晚于母稿（防止旧稿混入）；
6. 每份都带 `## H3 BODY` 分隔标记；
7. 若有 task/compile_status.json，则每段状态必须 ok 且版本一致。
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
PROMPT = re.compile(r"(?m)^prompt:\s*(\S+)\s*$")


def expected_segments(root: Path) -> list[tuple[str, float]]:
    manifest = root / "task" / "cuts_manifest.json"
    if manifest.is_file():
        data = json.loads(manifest.read_text(encoding="utf-8"))
        return [(f"SEG{s['seg']:02d}", float(s["length"])) for s in data["segments"]]
    project = root / "project.json"
    data = json.loads(project.read_text(encoding="utf-8"))
    scenes = data.get("scenes") if isinstance(data, dict) else data
    return [(s["id"], float(s["seconds"])) for s in scenes]


def master_file(root: Path) -> Path | None:
    for rel in ("task/master-prompt.md", "task/episode-master.md",
                "task/transfer-master.md", "task/story-master.md"):
        p = root / rel
        if p.is_file():
            return p
    return None


def check(root: Path, prompts_dir: Path) -> tuple[bool, list[str]]:
    errs: list[str] = []
    expected = expected_segments(root)
    files = sorted(prompts_dir.glob("seg*.md"))
    if len(files) != len(expected):
        errs.append(f"段数不符：应为 {len(expected)}，实际 {len(files)}")

    master = master_file(root)
    if master is None:
        return False, ["缺母稿：分段提示词没有唯一版本源"]
    mver = VERSION.search(master.read_text(encoding="utf-8", errors="ignore")[:2000])
    if not mver:
        errs.append(f"{master.name}: 缺 version 行，无法锁定批次版本")
    mtime = master.stat().st_mtime

    want = {seg: dur for seg, dur in expected}
    seen: set[str] = set()
    for f in files:
        text = f.read_text(encoding="utf-8", errors="ignore")
        head = FRONT.search(text)
        front = head.group(1) if head else ""
        seg_val = SEGMENT.search(front).group(1) if front and SEGMENT.search(front) else None
        if not seg_val:
            errs.append(f"{f.name}: front-matter 缺 segment")
            continue
        if seg_val in seen:
            errs.append(f"{f.name}: 段号重复 {seg_val}")
        seen.add(seg_val)
        if seg_val not in want:
            errs.append(f"{f.name}: 段号 {seg_val} 不在 manifest 里")
            continue
        dur = DURATION.search(front)
        if not dur:
            errs.append(f"{f.name}: 缺 duration_audio")
        else:
            got, exp = float(dur.group(1)), want[seg_val]
            if abs(got - exp) > 0.01:
                errs.append(f"{f.name}: duration_audio {got} 与切片 {exp} 不符")
        ver = VERSION.search(text[:2000])
        if not ver:
            errs.append(f"{f.name}: 缺 version")
        elif mver and ver.group(1) != mver.group(1):
            errs.append(f"{f.name}: version {ver.group(1)} ≠ 母稿 {mver.group(1)}（新旧混版）")
        if f.stat().st_mtime < mtime - 1:
            errs.append(f"{f.name}: 比母稿旧，疑似旧稿未重写")
        if "## H3 BODY" not in text:
            errs.append(f"{f.name}: 缺 '## H3 BODY' 标记")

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


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("用法: check_prompt_batch.py <项目根>")
        return 2
    root = Path(argv[1]).expanduser().resolve()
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
    sys.exit(main(sys.argv))
