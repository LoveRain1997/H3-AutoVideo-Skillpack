#!/usr/bin/env python3
"""Mechanical craft audit for built H3 dance prompt batches.

Usage:
  python tools/audit_h3_prompt_craft.py <project-root> [--prompts prompts] [--json]

Role (spec: AI does AI work, scripts do script work):
  Scripts decide ONLY what is decidable from text: timecode format, label
  uniqueness, declared audio slices, chain-id presence, structural diversity
  signals (rotation / locked-camera counts), continuity declarations and
  reference-authority wording. Whether a move is beautiful, whether a camera
  move is inspired, whether a figure-eight has the right body mechanics - those
  go to the independent AI review (tests/cases.json craft cases), NOT here.

Checks (mapping from the 19-segment audit):
  1  timecode format: one consistent local format, legal seconds (<60)
  2  subject slots: no second Subject declared as "same identity", no duplicate
     picture-slot anchors for one identity
  3  <Audio 1> slice: exact segment-local scope declared when a slice is used
  4  chain ids: declared origin id per Hero Chain (when a composition is present)
  5  hero-chain mechanics: preparation / drive / recovery words present
  6  rotation repetition: consecutive high-rotation segments flagged
  7  locked-camera ratio: reported as a review signal, never a hard gate
  8  cross-segment handoff: exit/entry state declared between consecutive segments
  9  environment authority: excessive re-description of picture-owned world
 10  field contract: subject_definitions + integrated_multimodal_description
     (or mode-specific detailed_description family) present per segment

Error families (blocking): E_TIMECODE_* / E_SUBJECT_* / E_AUDIO_* / E_FIELD_*
Warnings (reviewer input): W_CHAIN_* / W_HERO_* / W_DIVERSITY_* / W_CAMERA_* /
W_HANDOFF_* / W_AUTHORITY_*
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

H3_MARKER = "## H3 BODY"
FRONT = re.compile(r"^---\s*$(.*?)^---\s*$", re.S | re.M)
# local timecode families: 0:00.0 (mm:ss.s) vs 2.50s (seconds). Never mix.
CLOCK_MMSS = re.compile(r"(?<![\w.])(\d{1,2}):(\d{2}(?:\.\d+)?)")
CLOCK_SEC = re.compile(r"(?<![\w:])(\d+(?:\.\d+)?)\s*s\b", re.I)
SUBJECT_BLOCK = re.compile(r"<Subject\s*(\d+)>:[ \t]*\r?\n(.*?)(?=<Subject\s*\d+>:|\n[A-Za-z][A-Za-z_ ]*:[ \t]*\r?\n|\Z)", re.S | re.I)
SAME_IDENTITY = re.compile(r"same identity (?:as|of) <Subject\s*\d+>", re.I)
PICTURE_REF = re.compile(r"<Picture\s*(\d+)>", re.I)
DURATION = re.compile(r"(?m)^duration_audio:\s*([0-9.]+)\s*$")
ROTATION = re.compile(r"\b(?:spin|spins|spinning|rotate|rotates|rotation|pivot|turn)\w*\b", re.I)
LOCKED = re.compile(r"\bfully locked\b|\bstatic(?:ally)? locked\b|\blocked off\b", re.I)
HERO_PARTS = {
    "preparation": re.compile(r"\b(?:prepare|preparation|shift (?:weight|onto)|gather|wind up)\b", re.I),
    "drive": re.compile(r"\b(?:drive|expand|extend|sweep|project|release|accelerate)\b", re.I),
    "recovery": re.compile(r"\b(?:recover|settle|decelerate|brake|absorb|return)\b", re.I),
}
WORLD_WORDS = re.compile(r"\b(?:wet ruins?|cold light|dark sky|dark ground|rain|ruined banners?)\b", re.I)
COMPOSITION_SCHEMA = re.compile(r"^(?:A|B|C|D)[-\d]")


class Report:
    def __init__(self):
        self.errors: list[dict] = []
        self.warnings: list[dict] = []

    def error(self, code, path, msg):
        self.errors.append({"code": code, "path": path, "message": msg})

    def warn(self, code, path, msg):
        self.warnings.append({"code": code, "path": path, "message": msg})


def body_of(text: str) -> str:
    return text.split(H3_MARKER, 1)[1] if H3_MARKER in text else text


def parse_front(text: str) -> dict:
    m = FRONT.search(text)
    if not m:
        return {}
    out = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def audit(root: Path, prompts_dir: Path, rep: Report) -> dict:
    files = sorted([p for p in prompts_dir.glob("seg*.md")
                    if re.fullmatch(r"seg\d{2}\.md", p.name, re.I)])
    facts = {"segments": len(files), "total_seconds": 0.0,
             "locked_segments": 0, "rotation_counts": {}, "timecode_styles": Counter(),
             "chain_ids": [], "missing_chain_segments": []}
    if not files:
        rep.error("E_FIELD_NO_SEGMENTS", str(prompts_dir), "没有 segNN.md，无法做工艺审查")
        return facts

    prev_exit: str | None = None
    world_hits = Counter()
    for idx, f in enumerate(files, 1):
        text = f.read_text(encoding="utf-8", errors="ignore")
        body = body_of(text)
        front = parse_front(text)
        dur = float(front.get("duration_audio") or 0)
        facts["total_seconds"] += dur
        loc = f"{f.name}"

        # 1 timecodes - inspect the action timeline only (detailed_description
        # block), not soundscape/music prose where "2.5s" is a legitimate note.
        # isolate the action-timeline block without regex escape pitfalls
        clock_text = ""
        if "detailed_description:" in body:
            tail = body.split("detailed_description:", 1)[1]
            for stopper in ("overall_soundscape:", "non_diegetic_music:",
                            "subject_definitions:", "retention_analysis:"):
                if stopper in tail:
                    tail = tail.split(stopper, 1)[0]
            clock_text = tail
        mmss = CLOCK_MMSS.findall(clock_text)
        secs = CLOCK_SEC.findall(clock_text)
        if mmss and secs:
            rep.error("E_TIMECODE_MIXED", loc,
                      "时间码混用分秒与秒格式；全稿统一为 00:00.00 或 0.00s")
        style = "mmss" if mmss else ("sec" if secs else "none")
        facts["timecode_styles"][style] += 1
        for minute, second in mmss:
            if float(second) >= 60:
                rep.error("E_TIMECODE_ILLEGAL", loc,
                          f"{minute}:{second} 不是合法分秒（秒部分 >=60）；秒值请写成 {minute}.{second}s")
            elif dur and (int(minute) * 60 + float(second)) > dur + 0.05:
                rep.error("E_TIMECODE_BEYOND_SEGMENT", loc,
                          f"{minute}:{second} 超过 duration_audio={dur}s")
        for s in secs:
            if dur and float(s) > dur + 0.05:
                rep.error("E_TIMECODE_BEYOND_SEGMENT", loc,
                          f"{s}s 超过 duration_audio={dur}s")

        # 2 Subject slots
        subjects = SUBJECT_BLOCK.findall(body)
        seen_ids: set[str] = set()
        for sid, chunk in subjects:
            if sid in seen_ids:
                rep.error("E_SUBJECT_DUPLICATE_SLOT", loc, f"<Subject {sid}> 在同一段定义两次")
            seen_ids.add(sid)
            if SAME_IDENTITY.search(chunk):
                rep.error("E_SUBJECT_SAME_IDENTITY", loc,
                          f"<Subject {sid}> 声明与另一个 Subject 同一身份；"
                          "同一人物不得因新增服饰参考图而增加 Subject 槽位")
        pics = set(PICTURE_REF.findall(body))
        if len(subjects) > 1 and len(pics) == 1 and len(subjects) > 1:
            rep.warn("W_AUTHORITY_MULTI_SUBJECT", loc,
                     f"多个 Subject 但只引用一张 <Picture>；确认画像中确有对应人数（§5 多人物锚定）")

        # 3 Audio slice scope
        if "<Audio 1>" in body:
            audio_lines = [ln.strip() for ln in body.splitlines() if "<Audio 1>" in ln]
            # a real slice names concrete timestamps, e.g. "from 12.40s to 25.78s";
            # "from the first frame to the last" is not slice information
            scope_ok = any(re.search(
                r"(?:from|start(?:ing)? at)\s+\d+(?:\.\d+)?\s*s\b[^\n]{0,40}?"
                r"(?:to|end(?:ing)? at|until)\s+\d+(?:\.\d+)?\s*s\b",
                ln, re.I) or re.search(r"\d+(?:\.\d+)?\s*s\s*[-–]\s*\d+(?:\.\d+)?\s*s", ln, re.I)
                for ln in audio_lines)
            if not scope_ok:
                rep.error("E_AUDIO_SLICE_MISSING", loc,
                          "<Audio 1> 未声明本段精确切片范围（如 from 12.4s to 25.8s）；"
                          "全曲 1:1 复用也必须写明本段占用的时间窗")

        # 4/5 hero chain evidence (noun ids + mechanism vocabulary)
        ids = [m.group(0) for m in
               re.finditer(r"\b(?:A|B|C|D)[-\d]{1,4}\b", body)]
        facts["chain_ids"].extend(ids)
        if not ids and not COMPOSITION_SCHEMA.search(text):
            facts["missing_chain_segments"].append(f.name)
            rep.warn("W_CHAIN_ID_MISSING", loc,
                     "本段没有可追溯的动作链编号；从 Rev.1.14 选取对应 Hero Chain 并记录来源")
        if ids:
            missing_parts = [name for name, pat in HERO_PARTS.items()
                             if not pat.search(body)]
            if len(missing_parts) >= 2:
                rep.warn("W_HERO_MECHANICS", loc,
                         f"Hero Chain 缺少机制环节：{', '.join(missing_parts)}"
                         "（准备/发力/恢复要可见，不能只写结果姿势）")

        # 6 rotation repetition
        n_rot = len(ROTATION.findall(body))
        facts["rotation_counts"][f.name] = n_rot
        if idx > 1 and n_rot >= 2 and facts["rotation_counts"].get(files[idx - 2].name, 0) >= 2:
            rep.warn("W_DIVERSITY_ROTATION", loc,
                     "连续两段都以多次旋转为主；改用脚步驱动/躯干波浪/低位地面动作的组合")

        # 7 camera richness signal (never blocking)
        is_locked = bool(LOCKED.search(body))
        if is_locked:
            facts["locked_segments"] += 1
        camera_blocks = [ln for ln in body.splitlines() if ln.strip().startswith("Camera:")]
        if camera_blocks and not re.search(r"\b(?:track|dolly|slide|push|pull|arc|crane|rise|descen|follow|reveal|shift)\w*",
                                           camera_blocks[0], re.I):
            rep.warn("W_CAMERA_NO_MOTIVE", loc,
                     "Camera 描述只有机位没有运动/动机；如叙事需要请写明观察立场与运动触发")

        # 8 cross-segment handoff declaration
        has_exit = bool(re.search(r"\b(?:exit state|ending state|handoff_out|end position|final pose)\b", body, re.I))
        if idx > 1 and not has_exit:
            rep.warn("W_HANDOFF_MISSING", loc,
                     "本段未声明入口/出口姿态；上段结尾到下段开头必须有可执行的身体状态交接")
        if idx > 1 and prev_exit and not re.search(r"\b(?:enter|entry|start|begin|continue from)\b", body[:600], re.I):
            rep.warn("W_HANDOFF_ENTRY", loc, "段首未声明从上段出口状态进入的方式")
        if has_exit:
            prev_exit = f"declared@{f.name}"

        # 9 environment authority
        world_hits.update(w.lower() for w in WORLD_WORDS.findall(body))
        authority = re.search(r"fully_preserved:[^\n]*", body, re.I)
        if authority and len(WORLD_WORDS.findall(body)) > 3:
            rep.warn("W_AUTHORITY_REDESCRIBE", loc,
                     "已声明 Picture 1 完全保留环境，又在正文反复重写天气/光线/背景；"
                     "改为尊重原图，不为每段重新定义世界")

    # 10 field contract summary
    if sum(1 for f in files for ln in f.read_text(encoding="utf-8", errors="ignore").splitlines()
           if ln.strip().startswith("integrated_multimodal_description:")) == 0:
        if all("subject_definitions:" in f.read_text(encoding="utf-8", errors="ignore") for f in files):
            rep.warn("W_FIELD_FAMILY", "batch",
                     "全稿使用 subject_definitions + summary + detailed_description 家族；"
                     "非 Ref2VA 模式需要 integrated_multimodal_description（模式专属二选一）")

    # batch-level diversity signals
    total = len(files)
    if total:
        ratio = facts["locked_segments"] / total
        if ratio > 0.5:
            rep.warn("W_CAMERA_LOCKED_RATIO", "batch",
                     f"{facts['locked_segments']}/{total} 段为锁定镜头；"
                     "镜头丰富度交独立评审判断，不凭锁机位数量自动扣分")
    for word, n in world_hits.most_common(3):
        if n > total * 0.6:
            rep.warn("W_AUTHORITY_REPETITION", "batch",
                     f"环境词 {word!r} 在 {n}/{total} 段重复出现；检查是否在用文字重建 Picture 1 的世界")

    facts["timecode_styles"] = dict(facts["timecode_styles"])
    return facts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", nargs="?", default=".", help="project root")
    ap.add_argument("--prompts", default="prompts", help="prompt directory relative to root")
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args(argv)
    root = Path(args.root).expanduser().resolve()
    prompts = Path(args.prompts)
    if not prompts.is_absolute():
        prompts = root / prompts
    rep = Report()
    facts = audit(root, prompts, rep)

    if args.as_json:
        print(json.dumps({"status": "FAIL" if rep.errors else "PASS",
                          "facts": facts, "errors": rep.errors, "warnings": rep.warnings,
                          "checked_at": datetime.now().astimezone().isoformat(timespec="seconds")},
                         ensure_ascii=False, indent=2))
    else:
        for e in rep.errors:
            print(f"ERROR  {e['code']:<28} {e['path']}: {e['message']}")
        for w in rep.warnings:
            print(f"WARN   {w['code']:<28} {w['path']}: {w['message']}")
        if not rep.errors:
            print(f"CRAFT-MECHANICAL OK {facts['segments']} segments, "
                  f"{facts['total_seconds']:.2f}s, {len(rep.warnings)} review signal(s)")
    return 0 if not rep.errors else 1


if __name__ == "__main__":
    sys.exit(main())
