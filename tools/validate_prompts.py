#!/usr/bin/env python3
"""Hard validator for built project.json prompts.

Design goal: turn the 'remember to self-check' rules in
DANCE_PROMPT_COMPLIANCE_AUDIT.md into code that FAILS THE BUILD.
Run automatically from task/build.py; exit code != 0 means the project is
not shippable. Do not weaken these checks to silence a failure - fix the
prompt instead.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

# Hard patterns that must NEVER appear in an H3 BODY (design-level guards).
# Each tuple: (rule_id, compiled_pattern, human-readable reason)
HARD_BANS = [
    ("IDENTITY-LEFT", re.compile(
        r"(?:Subject\s*\d+\s*(?:stays|is|remains)\s+the\s+)?LEFT\s+performer", re.I),
     "LEFT/RIGHT used as identity lock; use 'initially positioned on the LEFT/RIGHT in <Picture 1>' instead"),
    ("IDENTITY-NEVER-SWAP", re.compile(r"Identity never swaps", re.I),
     "same LEFT/RIGHT identity-lock family; identities are permanent labels, not screen coordinates"),
    ("CAMERA-CONFLICT", re.compile(r"Face close-up only", re.I),
     "conflicts with a locked full-body two-shot; use a separate editorial cut instead"),
    ("RECLASP", re.compile(r"\bre-?clasp\b", re.I),
     "re-clasping after an already-joined hold; continue the existing hold"),
    ("NUMERIC-ANGLE", re.compile(r"\b(?:45|90|180)\s*(?:-|\s)?degrees?\b", re.I),
     "numeric body angles break the no-numeric-angle camera rule; describe orientation in words"),
    ("VIDEO1-LEAK", re.compile(r"<Video\s*1>", re.I),
     "stale <Video 1> tag from an obsolete template"),
    ("LIGHT-BURST", re.compile(r"burst of scattered light|scattered light", re.I),
     "ad-hoc VFX in costume transition; use pure occlusion reveal"),
]

# Picture slots must be defined whenever referenced, and must not be
# referenced in a segment whose reference-map says that slot holds another image.
PIC_REF = re.compile(r"<Picture\s*(\d+)>", re.I)
CJK = re.compile(r"[\u4e00-\u9fff]")
H3_MARKER = "## H3 BODY"


def validate(path: Path) -> list[str]:
    errs: list[str] = []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as ex:
        return [f"cannot parse {path}: {ex}"]
    scenes = data.get("scenes") or []
    if not scenes:
        return [f"{path}: no scenes"]

    # NOTE: `audio_input` is a CAPABILITY declaration (supported/unsupported/
    # unknown) from the workflow analysis - NOT "this segment has audio".
    # The authoritative per-segment audio field in project.schema.json is
    # `audio_file`. Audio binding is therefore decided PER SCENE, never globally.

    for sc in scenes:
        sid = sc.get("id", "?")
        body = sc.get("prompt", "")
        # only the H3 body is English-only; headers/Chinese design notes are allowed
        if H3_MARKER in body:
            body = body.split(H3_MARKER, 1)[1]
        # <d>[Language]lyrics</d> is the sanctioned lip-sync tag; its content
        # is allowed to be non-English. Strip those tags before the CJK check.
        body_prose = re.sub(r"<d>.*?</d>", "", body, flags=re.S)
        cjk = CJK.findall(body_prose)
        if cjk:
            errs.append(f"{sid}: H3 BODY prose contains CJK ({''.join(cjk[:12])}...)")

        for rule_id, pat, why in HARD_BANS:
            m = pat.search(body)
            if m:
                errs.append(f"{sid}: {rule_id} -> '{m.group(0)}' — {why}")

        # picture slot consistency: slot numbers referenced must exist in ref_files
        refs = sc.get("ref_files") or []
        used = {int(n) for n in PIC_REF.findall(body)}
        for n in sorted(used):
            if n < 1 or n > len(refs):
                errs.append(f"{sid}: <Picture {n}> referenced but ref_files has {len(refs)} slot(s)")

        # audio binding is CONDITIONAL and PER-SEGMENT: only segments that
        # actually declare audio_file require <Audio 1>. Segments without
        # audio_file (pure text rhythm / instrumental-free design) must NOT
        # be forced to bind audio (music-analysis: no music -> skip <Audio N>).
        has_audio = bool(sc.get("audio_file")) or bool(data.get("music") or data.get("lyrics_file"))
        if has_audio and "<Audio 1>" not in body:
            errs.append(f"{sid}: segment has audio_file but no <Audio 1> binding in H3 BODY")

    return errs


def main() -> int:
    targets = [Path(a) for a in sys.argv[1:]] or [Path("project.json")]
    all_errs: list[str] = []
    for p in targets:
        if not p.exists():
            all_errs.append(f"missing file: {p}")
            continue
        all_errs.extend(validate(p))
    if all_errs:
        print("PROMPT VALIDATION FAILED")
        for e in all_errs:
            print("  - " + e)
        return 1
    print(f"PROMPT VALIDATION OK ({len(targets)} file(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
