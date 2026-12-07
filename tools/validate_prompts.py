#!/usr/bin/env python3
"""Hard validator for built project.json prompts.

Design goal: turn the 'remember to self-check' rules in
DANCE_PROMPT_COMPLIANCE_AUDIT.md into code that FAILS THE BUILD.
Run automatically from task/build.py; exit code != 0 means the project is
not shippable. Do not weaken these checks to silence a failure - fix the
prompt instead.

mode=drama adds a gate (skills/drama-director): the project must carry an
approved drama-director-plan/v1 (task/drama/drama-plan.json, or
--director-plan PATH; legacy task/director_plan.json is migration-only and
fails closed) and every Job must hold one real Shot.

engine=tela (templates/tela, see skills/python-script-generator/references/
tela-engine.md) changes what the Runner feeds the model, so two rules read the
engine: a continuation segment's previous-segment last frame is a real extra
<Picture N>, and <Video 1> is a real guide video on guided segments. ComfyUI
projects are validated exactly as before.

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
     "describe camera geometry in spatial words; body angles from the motion library "
     "(e.g. 'twisting her torso 45 degrees') belong to body mechanics"),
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


def _input_field(data: dict, sc: dict, key: str) -> str:
    """段的某个 *_input 映射落在模板的哪个字段（段级 video_map 优先于顶层）。"""
    m = sc.get("video_map") or data.get("video_map") or {}
    spec = m.get(key) if isinstance(m, dict) else None
    return str(spec.get("field") or "") if isinstance(spec, dict) else ""


def _tela_chain(data: dict, sc: dict) -> bool:
    """Tela 续接段：video_input 指向 chain_last_frame，上一段末帧是最后一张 <Picture N>。"""
    return (data.get("engine") == "tela"
            and bool(sc.get("video_ref") or data.get("source_video"))
            and _input_field(data, sc, "video_input") == "chain_last_frame")


def _tela_guide(data: dict, sc: dict) -> bool:
    """Tela 引导段：video_input 指向 ref_video_0，<Video 1> 是真实存在的引导视频。"""
    return (data.get("engine") == "tela"
            and bool(sc.get("video_ref") or data.get("source_video"))
            and _input_field(data, sc, "video_input") == "ref_video_0")


def _entry_state_gate(data: dict) -> list[str]:
    """Check that each segment's declared entry mode matches its workflow capability
    (video_ref = AddGuide frames available) and that the entry is stated at the top
    of detailed_description. See h3-multimodal-prompt §6.1 for the rule.

    On Tela a video_ref can also be a motion guide video (video_input ->
    ref_video_0): that is not a continuation, so it needs no handoff line and
    does not spend continuation budget."""
    errs: list[str] = []

    def chained(sc: dict) -> bool:
        return bool(sc.get("video_ref")) and not _tela_guide(data, sc)

    for sc in data.get("scenes") or []:
        sid = sc.get("id", "?")
        if not chained(sc):
            continue
        body = _h3_body(sc.get("prompt", "") or "")
        # only the opening of detailed_description counts as the entry state;
        # a handoff note buried after the Shots is too late (model already
        # established the world from the reference by then).
        detail = body.split("detailed_description:", 1)
        head = detail[1][:300] if len(detail) > 1 else body[:300]
        if RESET_PAT.search(head):
            errs.append(f"{sid}: ENTRY-RESET-WITH-VIDEO-REF -> segment has video_ref "
                        f"(AddGuide is active) but declares REFERENCE RESET at its entry; "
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
        if chained(sc):
            continue
        body = _h3_body(sc.get("prompt", "") or "")
        detail = body.split("detailed_description:", 1)
        head = detail[1][:300] if len(detail) > 1 else body[:300]
        if re.search(r"\bCONTINUOUS\s+HANDOFF\b", head) and not re.search(r"VISUAL\s+RE-ANCHOR", head):
            errs.append(f"{sid}: ENTRY-HANDOFF-WITHOUT-CHAIN -> segment declares CONTINUOUS HANDOFF "
                        "but has no video_ref (no AddGuide available). Without a chain, "
                        "use REFERENCE RESET / VISUAL RE-ANCHOR + BODY HANDOFF and change camera")
    # Continuation budget: max 3 consecutive video_ref segments.
    run: list[str] = []
    for sc in data.get("scenes") or []:
        if chained(sc):
            run.append(sc.get("id", "?"))
        else:
            if len(run) > 3:
                errs.append(f"ADDGUIDE-BUDGET: {len(run)} consecutive video_ref segments "
                            f"({','.join(run)}) exceeds the AddGuide 3-segment budget; break with a reset")
            run = []
    if len(run) > 3:
        errs.append(f"ADDGUIDE-BUDGET: {len(run)} consecutive video_ref segments "
                    f"({','.join(run)}) exceeds the AddGuide 3-segment budget; break with a reset")
    return errs


def _dance_gate(project_path: Path, data: dict) -> list[str]:
    """mode=dance must execute the choreography selection step (dance-choreography skill).

    Authority (2026-12-08, v2): `dance-composition.json` is the single choreography
    source. `choreography.json` is a read-only export of one release cycle and is
    only consulted when the composition file is absent, with a deprecation error.

    This gate only proves the step happened: the composition exists, every dance
    segment carries motions with a chain (or an authorized custom motion), and a
    chain is not silently reused. Provenance (library line, verbatim quote) is
    checked by dance-quality-system/check_composition.py, not here.
    """
    errs: list[str] = []
    root = project_path.parent
    composition = root / "task" / "dance-composition.json"
    if not composition.exists():
        composition = root / "task" / "dance" / "dance-composition.json"
    legacy = root / "task" / "choreography.json"

    if not composition.exists():
        if legacy.exists():
            errs.append(f"DANCE-CHOREO-LEGACY: {legacy} is a read-only export; the authoritative "
                        "source is dance-composition.json (skills/dance-choreography), which is missing")
        else:
            errs.append(f"DANCE-CHOREO-MISSING: mode=dance needs task/dance-composition.json "
                        "(skills/dance-choreography: select chains from the source library "
                        "before writing prompts)")
        return errs
    try:
        doc = json.loads(composition.read_text(encoding="utf-8"))
    except Exception as ex:
        errs.append(f"DANCE-CHOREO-INVALID: cannot parse {composition}: {ex}")
        return errs
    if doc.get("schema") != "dance-composition/v1":
        errs.append(f"DANCE-CHOREO-SCHEMA: {composition}.schema must be dance-composition/v1")
    segments = doc.get("segments")
    if not isinstance(segments, list) or not segments:
        errs.append(f"DANCE-CHOREO-EMPTY: {composition}.segments is missing or empty")
        return errs
    ids: list[str] = []
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        kind = seg.get("kind", "dance")
        motions = seg.get("motions") or []
        sid = seg.get("id", "?")
        if kind == "dance" and not motions:
            errs.append(f"DANCE-CHOREO-EMPTY-SEGMENT: {sid} has no motions")
            continue
        for motion in motions:
            if not isinstance(motion, dict):
                errs.append(f"DANCE-CHOREO-BAD-ENTRY: {sid} contains a motion that is not an object")
                continue
            chain = motion.get("chain")
            if motion.get("custom") is not None:
                continue
            if not isinstance(chain, str) or not chain:
                errs.append(f"DANCE-CHOREO-BAD-ENTRY: {sid}/{motion.get('id', '?')} has no chain")
                continue
            if motion.get("reprise_of"):
                continue
            ids.append(chain)
    dupes = sorted({x for x in ids if ids.count(x) > 1})
    if dupes:
        errs.append(f"DANCE-CHOREO-REUSE: chain id(s) {dupes} reused without reprise_of - "
                    "a repeated theme must declare reprise_of + variation + reason")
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
                "the fixed-duration exception in the director plan")
    plan_path = director_plan
    if plan_path is None:
        preferred = project_path.parent / "task" / "drama" / "drama-plan.json"
        legacy = project_path.parent / "task" / "director_plan.json"
        plan_path = preferred if preferred.exists() else legacy
    if not Path(plan_path).exists():
        errs.append(f"DRAMA-PLAN-MISSING: mode=drama needs {plan_path} "
                    "(skills/drama-director) before any prompt is final")
        return errs
    plan_path = Path(plan_path)
    if plan_path.name != "drama-plan.json":
        errs.append("DRAMA-PLAN-LEGACY: task/director_plan.json (v1-v3) is migration-only; "
                    "run 'python tools/migrate_legacy_plans.py migrate' and re-review "
                    "before final prompts (fail-closed, never silent)")
        return errs
    try:
        here = Path(__file__).resolve().parent / "validate_drama_director_plan.py"
        spec = importlib.util.spec_from_file_location("validate_drama_director_plan", here)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        report = mod.Report()
        root = project_path.parent
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        mod.check_plan(plan, report, root)
    except Exception as ex:  # the gate must fail closed, never pass silently
        errs.append(f"DRAMA-PLAN-CHECK: cannot run the director plan check: {ex}")
    else:
        for e in report.errors:
            errs.append(f"DRAMA-PLAN-{e['code']}: {e['path']}: {e['message']}")
        if plan.get("status") != "approved":
            errs.append(f"DRAMA-PLAN-NOT-APPROVED: plan status is {plan.get('status')!r}; "
                        "only an approved plan (independent review passed) ships prompts")
    return errs


def _creative_gate(project_path: Path, data: dict) -> list[str]:
    """If the project carries task/creative_decisions.json, it must be complete.

    Presence-triggered on purpose: legacy projects without the record keep
    building, but once a director writes the record it is fail-closed - a
    half-filled record is worse than none, because it looks considered.
    """
    path = project_path.parent / "task" / "creative_decisions.json"
    if not path.exists():
        return []
    try:
        here = Path(__file__).resolve().parent / "check_creative_decisions.py"
        spec = importlib.util.spec_from_file_location("check_creative_decisions", here)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        doc = json.loads(path.read_text(encoding="utf-8"))
        return [f"CREATIVE-DECISIONS: {e}" for e in mod.check(doc, data)]
    except Exception as ex:  # fail closed, never pass silently
        return [f"CREATIVE-DECISIONS-CHECK: cannot run the creative decision check: {ex}"]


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
            if rule_id == "VIDEO1-LEAK" and _tela_guide(data, sc):
                continue          # Tela 引导段：<Video 1> 指真实的引导视频，不是模板残留
            m = pat.search(body)
            if m:
                errs.append(f"{sid}: {rule_id} -> '{m.group(0)}' — {why}")

        # picture slot consistency: slot numbers referenced must exist in ref_files
        # (a Tela continuation segment has one more slot: the previous segment's last frame)
        refs = sc.get("ref_files") or []
        n_slots = len(refs) + (1 if _tela_chain(data, sc) else 0)
        used = {int(n) for n in PIC_REF.findall(body)}
        for n in sorted(used):
            if n < 1 or n > n_slots:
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
        errs.extend(_creative_gate(path, data))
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
