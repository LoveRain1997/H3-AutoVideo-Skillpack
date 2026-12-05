#!/usr/bin/env python3
"""Hard validator for built project.json prompts.

Design goal: turn the 'remember to self-check' rules in
DANCE_PROMPT_COMPLIANCE_AUDIT.md into code that FAILS THE BUILD.
Run automatically from task/build.py; exit code != 0 means the project is
not shippable. Do not weaken these checks to silence a failure - fix the
prompt instead.

mode=drama adds a gate (skills/drama-director): the project must carry an
approved director plan (task/director_plan.json next to project.json, or
--director-plan PATH) and every Job must hold one real Shot.

Usage:
  python tools/validate_prompts.py [project.json ...] [--director-plan PATH]
"""
from __future__ import annotations

import importlib.util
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
    ("NUMERIC-CAMERA-ANGLE", re.compile(
        r"(?:CAMERA|SHOT|gimbal|dolly|slider|truck|orbit|pedestal)[^\n]{0,120}?\b(?:45|90|180)\s*(?:-|\s)?degrees?\b|"
        r"\b(?:45|90|180)\s*(?:-|\s)?degrees?\b[^\n]{0,60}?(?:camera|shot|lens|orbit)",
        re.I),
     "NO DEGREE LAW applies to CAMERA geometry only; body angles from the motion library "
     "(e.g. 'twisting her torso 45 degrees', 'kicks one leg to 120 degrees') are legitimate "
     "body mechanics and must NOT be banned"),
    ("VIDEO1-LEAK", re.compile(r"<Video\s*1>", re.I),
     "stale <Video 1> tag from an obsolete template"),
    ("LIGHT-BURST", re.compile(r"burst of scattered light|scattered light", re.I),
     "ad-hoc VFX in costume transition; use pure occlusion reveal"),
]

# Picture slots must be defined whenever referenced, and must not be
# referenced in a segment whose reference-map says that slot holds another image.
PIC_REF = re.compile(r"<Picture\s*(\d+)>", re.I)
SHOT_REF = re.compile(r"\[Shot\s*(\d+)\]", re.I)
CJK = re.compile(r"[\u4e00-\u9fff]")
H3_MARKER = "## H3 BODY"


def _h3_body(prompt: str) -> str:
    return prompt.split(H3_MARKER, 1)[1] if H3_MARKER in prompt else prompt


RESET_PAT = re.compile(r"\bREFERENCE\s+RESET\b", re.I)
HANDOFF_PAT = re.compile(r"\b(?:CONTINUOUS\s+HANDOFF|VISUAL\s+RE-ANCHOR)\b", re.I)


def _entry_state_gate(data: dict) -> list[str]:
    """A segment with video_ref (guide-frame continuation) must inherit its previous
    visible out-state. A REFERENCE RESET prompt fights the workflow's pixel guide frames
    and produces disconnected segments (user rule 2026-12-06)."""
    errs: list[str] = []
    for sc in data.get("scenes") or []:
        sid = sc.get("id", "?")
        if not sc.get("video_ref"):
            continue
        body = _h3_body(sc.get("prompt", "") or "")
        # only the opening of detailed_description counts as the entry state;
        # a handoff note buried after the Shots is too late (model already
        # established the world from the reference by then).
        detail = body.split("detailed_description:", 1)
        head = detail[1][:300] if len(detail) > 1 else body[:300]
        if RESET_PAT.search(head):
            errs.append(f"{sid}: ENTRY-RESET-WITH-VIDEO-REF -> segment has video_ref "
                        f"(guide-frame continuation) but declares REFERENCE RESET at its entry; "
                        "use CONTINUOUS HANDOFF or clear video_ref and use the first-frame workflow")
        if not HANDOFF_PAT.search(head):
            errs.append(f"{sid}: ENTRY-STATE-MISSING -> segment has video_ref but no "
                        "CONTINUOUS HANDOFF / VISUAL RE-ANCHOR entry line at the top of "
                        "detailed_description (a note at the end does not count)")
    # Reverse direction: a segment WITHOUT video_ref has no guide-frame chain.
    # It cannot claim a seamless pose handoff (user rule 2026-12-06: without a
    # continuation chain, do NOT design seamless mode) unless it explicitly
    # declares VISUAL RE-ANCHOR + BODY HANDOFF, which re-anchors from images.
    for sc in data.get("scenes") or []:
        sid = sc.get("id", "?")
        if sc.get("video_ref"):
            continue
        body = _h3_body(sc.get("prompt", "") or "")
        detail = body.split("detailed_description:", 1)
        head = detail[1][:300] if len(detail) > 1 else body[:300]
        if re.search(r"\bCONTINUOUS\s+HANDOFF\b", head) and not re.search(r"VISUAL\s+RE-ANCHOR", head):
            errs.append(f"{sid}: ENTRY-HANDOFF-WITHOUT-CHAIN -> segment declares CONTINUOUS HANDOFF "
                        "but has no video_ref (no native continuation chain). Without a chain, "
                        "use REFERENCE RESET / VISUAL RE-ANCHOR + BODY HANDOFF and change camera")
    # Continuation budget: max 3 consecutive video_ref segments.
    run: list[str] = []
    for sc in data.get("scenes") or []:
        if sc.get("video_ref"):
            run.append(sc.get("id", "?"))
        else:
            if len(run) > 3:
                errs.append(f"CONTINUATION-BUDGET: {len(run)} consecutive video_ref segments "
                            f"({','.join(run)}) exceeds the native 3-segment budget; break with a reset")
            run = []
    if len(run) > 3:
        errs.append(f"CONTINUATION-BUDGET: {len(run)} consecutive video_ref segments "
                    f"({','.join(run)}) exceeds the native 3-segment budget; break with a reset")
    return errs


def _dance_gate(project_path: Path, data: dict) -> list[str]:
    """mode=dance must execute the choreography selection step (dance-choreography skill).

    Hard rule 2026-12-03 (user-confirmed cross-segment repetition incident):
    every chain comes from dance-motion-chain-h3-Rev1.14.md, no used chain may
    be reused, and the selection must be recorded in task/choreography.json.
    This gate only enforces that the step happened (file exists + used_chains
    non-empty + no duplicate ids); textual provenance stays a human audit.
    """
    errs: list[str] = []
    path = project_path.parent / "task" / "choreography.json"
    if not path.exists():
        errs.append(f"DANCE-CHOREO-MISSING: mode=dance needs {path} "
                    "(skills/dance-choreography: select chains from the source library "
                    "before writing prompts)")
        return errs
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as ex:
        errs.append(f"DANCE-CHOREO-INVALID: cannot parse {path}: {ex}")
        return errs
    used = doc.get("used_chains")
    if not isinstance(used, list) or not used:
        errs.append(f"DANCE-CHOREO-EMPTY: {path}.used_chains is missing or empty - "
                    "each segment must declare its selected chain id")
        return errs
    ids = []
    for entry in used:
        cid = entry.get("id") if isinstance(entry, dict) else entry
        if cid is None:
            errs.append(f"DANCE-CHOREO-BAD-ENTRY: {path}.used_chains contains an entry without id")
        else:
            ids.append(str(cid))
    dupes = sorted({x for x in ids if ids.count(x) > 1})
    if dupes:
        errs.append(f"DANCE-CHOREO-REUSE: duplicate chain id(s) {dupes} in {path} - "
                    "a used chain must never be selected again")
    return errs


def _drama_gate(project_path: Path, data: dict, director_plan: Path | None) -> list[str]:
    """A drama project is only shippable with an approved director plan and one Shot per Job."""
    errs: list[str] = []
    for sc in data.get("scenes") or []:
        sid = sc.get("id", "?")
        declared = int(sc.get("shots") or 1)
        used = [int(n) for n in SHOT_REF.findall(_h3_body(sc.get("prompt", "") or ""))]
        if used and max(used) > declared:
            errs.append(
                f"{sid}: DRAMA-MULTI-SHOT -> '[Shot {max(used)}]' but the Job declares "
                f"{declared} shot(s); one Job carries one real Shot - split it, or record "
                "the fixed-duration exception in task/director_plan.json")
    plan_path = director_plan
    if plan_path is None:
        plan_path = project_path.parent / "task" / "director_plan.json"
    if not Path(plan_path).exists():
        errs.append(f"DRAMA-PLAN-MISSING: mode=drama needs {plan_path} "
                    "(skills/drama-director) before any prompt is final")
        return errs
    try:
        here = Path(__file__).resolve().parent / "validate_drama_plan.py"
        spec = importlib.util.spec_from_file_location("validate_drama_plan", here)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        plan_errs, plan_warns = mod.check_plan(Path(plan_path), Path(project_path))
    except Exception as ex:  # the gate must fail closed, never pass silently
        errs.append(f"DRAMA-PLAN-CHECK: cannot run the director plan check: {ex}")
    else:
        errs.extend(plan_errs)
        if not plan_errs:
            try:
                plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
                result = mod.score_plan(plan, plan_errs, plan_warns)
            except Exception as ex:
                errs.append(f"DRAMA-PLAN-SCORE: cannot score the director plan: {ex}")
            else:
                verdict = result.get("verdict")
                if verdict == "blocked":
                    errs.append("DRAMA-PLAN-BLOCKED: director plan failed a hard gate; "
                                "rework before final prompts")
                elif verdict in ("rework_pacing", "rework_beats"):
                    errs.append(f"DRAMA-PLAN-REWORK: director plan verdict {verdict} "
                                f"(total {result.get('total')}/100); fix pacing/beats before final prompts")
    return errs


def validate(path: Path, director_plan: Path | None = None) -> list[str]:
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
        has_audio = bool(sc.get("audio_file"))
        if has_audio and "<Audio 1>" not in body:
            errs.append(f"{sid}: segment has audio_file but no <Audio 1> binding in H3 BODY")

    if (data.get("mode") or "") == "dance":
        errs.extend(_dance_gate(path, data))
        errs.extend(_entry_state_gate(data))
    if (data.get("mode") or "") == "drama":
        errs.extend(_drama_gate(path, data, director_plan))

    return errs


def main() -> int:
    argv = sys.argv[1:]
    director_plan: Path | None = None
    if "--director-plan" in argv:
        i = argv.index("--director-plan")
        if i + 1 >= len(argv):
            print("--director-plan needs a path")
            return 2
        director_plan = Path(argv[i + 1])
        del argv[i:i + 2]
    targets = [Path(a) for a in argv] or [Path("project.json")]
    all_errs: list[str] = []
    for p in targets:
        if not p.exists():
            all_errs.append(f"missing file: {p}")
            continue
        all_errs.extend(validate(p, director_plan))
    if all_errs:
        print("PROMPT VALIDATION FAILED")
        for e in all_errs:
            print("  - " + e)
        return 1
    print(f"PROMPT VALIDATION OK ({len(targets)} file(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
