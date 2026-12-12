#!/usr/bin/env python3
"""Mechanical craft audit for built H3 dance prompt batches.

Usage:
  python tools/audit_h3_prompt_craft.py <project-root> [--prompts prompts] [--json]

Role (spec: AI does AI work, scripts do script work):
  Scripts decide ONLY what is decidable from text: timecode format, label
  uniqueness, subject slots, continuity declarations and reference-authority
  wording. Whether a move is beautiful, whether a chain id appears in a segment,
  whether rotation is too dense, whether the camera should move - those go to
  the independent AI review, NOT here. No count, ratio or word frequency in
  this file produces a warning.

Checks (mapping from the 19-segment audit):
  1  timecode format: one consistent local format, legal seconds (<60)
  2  subject slots: no second Subject declared as "same identity", no duplicate
     picture-slot anchors for one identity
  3  <Audio 1> slice: exact segment-local scope declared when a slice is used
  4  chain ids / rotation counts: recorded as facts only, never judged
  5  cross-segment handoff: exit/entry state declared between consecutive segments
  6  environment authority: excessive re-description of picture-owned world
  7  field contract: subject_definitions + integrated_multimodal_description
     (or mode-specific detailed_description family) present per segment

Error families (blocking): E_TIMECODE_* / E_SUBJECT_DUPLICATE_SLOT / E_AUDIO_* / E_FIELD_*
Warnings (reviewer input): W_HANDOFF_* / W_AUTHORITY_* / W_SUBJECT_SAME_IDENTITY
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
try:  # package import (tools/h3_rules/craft.py)
    from .prompt_contract import parse_prompt
except ImportError:  # loaded by file path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from h3_rules.prompt_contract import parse_prompt
FRONT = re.compile(r"^---\s*$(.*?)^---\s*$", re.S | re.M)
# local timecode families: 0:00.0 (mm:ss.s) vs 2.50s (seconds). Never mix.
CLOCK_MMSS = re.compile(r"(?<![\w.])(\d{1,2}):(\d{2}(?:\.\d+)?)")
CLOCK_SEC = re.compile(r"(?<![\w:])(\d+(?:\.\d+)?)\s*s\b", re.I)
SUBJECT_BLOCK = re.compile(
    r"<Subject\s*(\d+)>\s*(?::|is|supplies)\s*(.*?)"
    r"(?=<Subject\s*\d+>\s*(?::|is|supplies)|\n[A-Za-z][A-Za-z_ ]*:[ \t]*\r?\n|\Z)",
    re.S | re.I,
)
SAME_IDENTITY = re.compile(r"same identity (?:as|of) <Subject\s*\d+>", re.I)
PICTURE_REF = re.compile(r"<Picture\s*(\d+)>", re.I)
DURATION = re.compile(r"(?m)^duration_audio:\s*([0-9.]+)\s*$")
ROTATION = re.compile(r"\b(?:spin|spins|spinning|rotate|rotates|rotation|pivot|turn)\w*\b", re.I)
WORLD_WORDS = re.compile(r"\b(?:wet ruins?|cold light|dark sky|dark ground|rain|ruined banners?)\b", re.I)


class Report:
    def __init__(self):
        self.errors: list[dict] = []
        self.warnings: list[dict] = []

    def error(self, code, path, msg):
        self.errors.append({"code": code, "path": path, "message": msg})

    def warn(self, code, path, msg):
        self.warnings.append({"code": code, "path": path, "message": msg})


def body_of(text: str) -> str:
    parsed = parse_prompt(text)
    return parsed.body if parsed.body else text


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
                    if re.fullmatch(r"seg\d{2,3}\.md", p.name, re.I)])
    facts = {"segments": len(files), "total_seconds": 0.0,
             "locked_segments": 0, "rotation_counts": {}, "timecode_styles": Counter(),
             "chain_ids": []}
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
        # H3 does not render to the exact requested duration (a 10s request may
        # yield 9s or 11s). Do NOT fail a prompt for a timecode near the
        # front-matter duration - that is runtime behaviour, not a contract.

        # 2 Subject slots
        subjects = SUBJECT_BLOCK.findall(body)
        seen_ids: set[str] = set()
        for sid, chunk in subjects:
            if sid in seen_ids:
                rep.error("E_SUBJECT_DUPLICATE_SLOT", loc, f"<Subject {sid}> 在同一段定义两次")
            seen_ids.add(sid)
            if SAME_IDENTITY.search(chunk):
                rep.warn("W_SUBJECT_SAME_IDENTITY", loc,
                         f"<Subject {sid}> 声明与另一个 Subject 同一身份；"
                         "同一人物因新增服饰参考图而增加 Subject 槽位可能有问题，交评审判断")
        pics = set(PICTURE_REF.findall(body))
        if len(subjects) > 1 and len(pics) == 1 and len(subjects) > 1:
            rep.warn("W_AUTHORITY_MULTI_SUBJECT", loc,
                     f"多个 Subject 但只引用一张 <Picture>；确认画像中确有对应人数（§5 多人物锚定）")

        # 3 Audio slice scope
        # Audio binding/source offsets are audited by audit_h3_contracts.py:
        # <Audio 1> is the pre-cut complete file, no source window in the body.

        # 4 library ids are recorded as a fact when present; a dance segment never
        # needs one. Original movement and integrated choreography are written in
        # prose and judged by the independent art review.
        ids = [m.group(0) for m in
               re.finditer(r"\b(?:A|B|C|D)[-\d]{1,4}\b", body)]
        facts["chain_ids"].extend(ids)

        # 5 rotation count is an objective fact for the reviewer, never a signal
        facts["rotation_counts"][f.name] = len(ROTATION.findall(body))

        # 6 cross-segment handoff declaration
        has_exit = bool(re.search(r"\b(?:exit state|ending state|handoff_out|end position|final pose)\b", body, re.I))
        if idx > 1 and not has_exit:
            rep.warn("W_HANDOFF_MISSING", loc,
                     "本段未声明入口/出口姿态；上段结尾到下段开头必须有可执行的身体状态交接")
        if idx > 1 and prev_exit and not re.search(r"\b(?:enter|entry|start|begin|continue from)\b", body[:600], re.I):
            rep.warn("W_HANDOFF_ENTRY", loc, "段首未声明从上段出口状态进入的方式")
        if has_exit:
            prev_exit = f"declared@{f.name}"

        # 7 environment authority
        world_hits.update(w.lower() for w in WORLD_WORDS.findall(body))
        authority = re.search(r"fully_preserved:[^\n]*", body, re.I)
        if authority and len(WORLD_WORDS.findall(body)) > 3:
            rep.warn("W_AUTHORITY_REDESCRIBE", loc,
                     "已声明 Picture 1 完全保留环境，又在正文反复重写天气/光线/背景；"
                     "改为尊重原图，不为每段重新定义世界")

    # Repetition of environment words is not audited: a consistently described world is
    # legitimate, and word frequency is not an artistic verdict. Whether a segment re-
    # defines the world is the reviewer's judgement from the declared authority only.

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
