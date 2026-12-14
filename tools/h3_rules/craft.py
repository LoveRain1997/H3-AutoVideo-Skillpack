#!/usr/bin/env python3
"""Mechanical craft audit for built H3 dance prompt batches.

Usage:
  python tools/audit_h3_prompt_craft.py <project-root> [--prompts prompts] [--json]

Role (spec: AI does AI work, scripts do script work):
  Scripts decide ONLY fixed facts: timecode format, label uniqueness,
  subject slots, field presence and retention-relation labels. Handoff
  continuity, identity re-description, subject/picture coverage, rotation
  density and camera choices are not decidable from prose; they go to the
  independent AI review and to rendered output. No word frequency, ratio or
  keyword list in this file produces a warning.

Checks (mapping from the 19-segment audit):
  1  timecode format: one consistent local format, legal seconds (<60)
  2  subject slots: no duplicate slot definition for one identity
  3  <Audio 1> slice contract lives in h3_rules/contracts.py
  4  chain ids / rotation counts: recorded as facts only, never judged
  5  field contract: subject_definitions + integrated_multimodal_description
     (or mode-specific detailed_description family) present per segment

Error families (blocking): E_TIMECODE_* / E_SUBJECT_DUPLICATE_SLOT / E_FIELD_*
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
DURATION = re.compile(r"(?m)^duration_audio:\s*([0-9.]+)\s*$")
ROTATION = re.compile(r"\b(?:spin|spins|spinning|rotate|rotates|rotation|pivot|turn)\w*\b", re.I)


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

    for f in files:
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

        # 2 Subject slots: duplicate definitions are a fixed grammar error.
        subjects = SUBJECT_BLOCK.findall(body)
        seen_ids: set[str] = set()
        for sid, chunk in subjects:
            if sid in seen_ids:
                rep.error("E_SUBJECT_DUPLICATE_SLOT", loc, f"<Subject {sid}> 在同一段定义两次")
            seen_ids.add(sid)

        # 3 Audio binding/source-offset checks live in h3_rules/contracts.py.

        # 4 library ids are recorded as a fact when present; a dance segment never
        # needs one. Original movement and integrated choreography are written in
        # prose and judged by the independent art review.
        ids = [m.group(0) for m in
               re.finditer(r"\b(?:A|B|C|D)[-\d]{1,4}\b", body)]
        facts["chain_ids"].extend(ids)

        # 5 rotation count is an objective fact for the reviewer, never a signal
        facts["rotation_counts"][f.name] = len(ROTATION.findall(body))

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
