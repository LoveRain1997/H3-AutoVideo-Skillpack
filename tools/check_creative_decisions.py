#!/usr/bin/env python3
"""Check the director creative-decision record (task/creative_decisions.json).

Rule of the layer (user, 2026-12-07): every creative option must be *considered*
on every project, but only *executed* when it earns an artistic or technical
gain. A `not_use` is therefore as mandatory as a `use` - it must carry a reason.
Nothing in the record may be silent.

Checks are deliberately about decisions, not about taste:
  * five families present: boundaries / reference_frames / visual_effects /
    lora / workflow_capability;
  * every segment boundary has a transition decision AND an AddGuide decision,
    each with a non-empty reason;
  * `use` decisions must be backed by a reference/capability that exists;
  * the four outcome values are `use` / `not_use` / `unsupported` /
    `needs_user_confirmation` - no invented fifth state;
  * summary counts must equal what the record actually says.

Usage:
  python tools/check_creative_decisions.py --decisions task/creative_decisions.json
  python tools/check_creative_decisions.py --decisions task/creative_decisions.json --project project.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DECISIONS = {"use", "not_use", "unsupported", "needs_user_confirmation"}
PLACEHOLDERS = {"", "n/a", "na", "none", "null", "-", "无", "待定", "tbd", "todo"}
FAMILIES = ("boundaries", "reference_frames", "visual_effects", "lora", "workflow_capability")
TRANSITION_TYPES = {"full_body_handoff", "local_detail_match", "camera_reset", "occlusion", "hard_cut", "none"}
EFFECTS = {"none", "motion_blur", "speed_ramp", "particles", "light_bloom", "depth_of_field", "style_grade", "transition_fx", "other"}
PURPOSES = {"full_body_continuation", "local_detail_relay", "visual_consistency", "addguide_guide"}
SOURCES = {"previous_tail_frame", "previous_near_tail_frame", "adjacent_keyframes_composite",
           "reference_map_image", "workflow_guide_video", "none"}
IMPLEMENTATIONS = {"workflow_native", "post", "unsupported", "n/a"}


def _reason_ok(value) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip().lower()
    return len(text) >= 6 and text not in PLACEHOLDERS


def _scene_ids(project: dict) -> list[str]:
    out = []
    for sc in project.get("scenes") or []:
        sid = sc.get("id")
        if sid:
            out.append(str(sid))
    return out


def check(doc: dict, project: dict | None = None) -> list[str]:
    errs: list[str] = []
    if doc.get("schema_version") != 1:
        errs.append("SCHEMA: schema_version must be 1")
    if doc.get("mode") not in ("dance", "drama"):
        errs.append("SCHEMA: mode must be 'dance' or 'drama'")

    # 1. every family must exist and be non-empty: a family that is absent is
    #    indistinguishable from a family nobody thought about. `boundaries` may
    #    be empty only for a genuine single-segment project (no boundary exists).
    seg_ids = _scene_ids(project) if project else []
    for fam in FAMILIES:
        val = doc.get(fam)
        if not isinstance(val, list):
            errs.append(f"FAMILY-MISSING: {fam} must be a list "
                        "(absent = never considered; use not_use with a reason instead)")
            continue
        if not val and not (fam == "boundaries" and project and len(seg_ids) < 2):
            errs.append(f"FAMILY-EMPTY: {fam} is empty "
                        "(absent = never considered; use not_use with a reason instead)")

    policy = doc.get("policy") or {}
    if policy.get("mandatory_consideration") is not True:
        errs.append("POLICY: policy.mandatory_consideration must be true "
                    "(consideration is mandatory, execution is not)")

    boundaries = doc.get("boundaries") or []
    seen_pairs: set[tuple[str, str]] = set()

    for i, b in enumerate(boundaries, 1):
        tag = f"boundaries[{i}]"
        frm, to = str(b.get("from") or ""), str(b.get("to") or "")
        if not frm or not to:
            errs.append(f"{tag}: from/to are required")
        pair = (frm, to)
        if pair in seen_pairs:
            errs.append(f"{tag}: duplicate boundary {frm}->{to}")
        seen_pairs.add(pair)

        tr = b.get("transition") or {}
        if tr.get("decision") not in DECISIONS:
            errs.append(f"{tag}.transition: decision must be one of {sorted(DECISIONS)}")
        if tr.get("type") not in TRANSITION_TYPES:
            errs.append(f"{tag}.transition: type must be one of {sorted(TRANSITION_TYPES)}")
        if not _reason_ok(tr.get("reason")):
            errs.append(f"{tag}.transition: reason missing or placeholder "
                        "(a declined transition needs its reason as much as a used one)")
        if tr.get("decision") == "use":
            refs = [str(x) for x in (tr.get("continuity_reference") or [])]
            if not refs or refs == ["none"]:
                errs.append(f"{tag}.transition: use requires continuity_reference "
                            "(what is actually carried across)")
            if tr.get("type") == "full_body_handoff":
                ok = any(
                    str(r.get("segment")) == to
                    and r.get("purpose") == "full_body_continuation"
                    and r.get("decision") == "use"
                    for r in (doc.get("reference_frames") or [])
                )
                if not ok:
                    errs.append(f"{tag}: full_body_handoff needs a reference_frames entry "
                                f"(segment={to}, purpose=full_body_continuation, decision=use)")

        ag = b.get("addguide") or {}
        if ag.get("decision") not in DECISIONS:
            errs.append(f"{tag}.addguide: decision must be one of {sorted(DECISIONS)}")
        if not _reason_ok(ag.get("reason")):
            errs.append(f"{tag}.addguide: reason missing or placeholder")
        if ag.get("decision") == "use":
            caps = {str(c.get("feature")): c for c in (doc.get("workflow_capability") or [])}
            if not (caps.get("addguide") or {}).get("available"):
                errs.append(f"{tag}.addguide: use but workflow_capability has no available addguide entry")
            ok = any(
                str(r.get("segment")) == to and r.get("purpose") == "addguide_guide"
                for r in (doc.get("reference_frames") or [])
            )
            if not ok:
                errs.append(f"{tag}.addguide: use needs a reference_frames entry "
                            f"(segment={to}, purpose=addguide_guide)")

    # AddGuide budget: at most 3 consecutive addguide segments (h3-multimodal-prompt §6.1).
    ordered = [b for b in boundaries if (b.get("addguide") or {}).get("decision") == "use"]
    ordered.sort(key=lambda b: seg_ids.index(str(b.get("to"))) if str(b.get("to")) in seg_ids else 10**6)
    run = 0
    for b in ordered:
        run += 1
        if run > 3:
            errs.append(f"ADDGUIDE-BUDGET: more than 3 consecutive AddGuide boundaries "
                        f"near {b.get('from')}->{b.get('to')}; break with an independent segment")
            break

    if seg_ids:
        pairs_needed = set(zip(seg_ids, seg_ids[1:]))
        missing = sorted(pairs_needed - seen_pairs)
        if missing:
            errs.append(f"COVERAGE: {len(missing)} segment boundary(ies) have no decision: "
                        + ", ".join(f"{a}->{b}" for a, b in missing))

    # 2. reference frames: distinguish full-body continuation, local-detail relay,
    #    visual consistency and AddGuide guide frames. They are not interchangeable.
    for i, r in enumerate(doc.get("reference_frames") or [], 1):
        tag = f"reference_frames[{i}]"
        if r.get("purpose") not in PURPOSES:
            errs.append(f"{tag}: purpose must be one of {sorted(PURPOSES)}")
        if r.get("source") not in SOURCES:
            errs.append(f"{tag}: source must be one of {sorted(SOURCES)}")
        if r.get("decision") not in DECISIONS:
            errs.append(f"{tag}: decision must be one of {sorted(DECISIONS)}")
        if not _reason_ok(r.get("reason")):
            errs.append(f"{tag}: reason missing or placeholder")
        if r.get("purpose") == "full_body_continuation" and r.get("decision") == "use":
            if r.get("source") not in ("previous_tail_frame", "previous_near_tail_frame"):
                errs.append(f"{tag}: full-body continuation must come from the previous tail frame")
        if r.get("purpose") == "local_detail_relay" and r.get("decision") == "use" and not r.get("detail_target"):
            errs.append(f"{tag}: local_detail_relay needs detail_target (hand / hair / hem ...)")
        if seg_ids and str(r.get("segment")) not in seg_ids:
            errs.append(f"{tag}: segment {r.get('segment')!r} is not in project scenes")

    # 3. visual effects: considered per project, refined per segment/shot when used.
    for i, e in enumerate(doc.get("visual_effects") or [], 1):
        tag = f"visual_effects[{i}]"
        if e.get("effect") not in EFFECTS:
            errs.append(f"{tag}: effect must be one of {sorted(EFFECTS)}")
        if e.get("decision") not in DECISIONS:
            errs.append(f"{tag}: decision must be one of {sorted(DECISIONS)}")
        if not _reason_ok(e.get("reason")):
            errs.append(f"{tag}: reason missing or placeholder")
        if e.get("decision") == "use":
            if e.get("effect") == "none":
                errs.append(f"{tag}: decision=use with effect=none is contradictory")
            if e.get("implementation") not in IMPLEMENTATIONS or e.get("implementation") == "n/a":
                errs.append(f"{tag}: use needs implementation (workflow_native / post)")
            if e.get("implementation") == "unsupported":
                errs.append(f"{tag}: use with implementation=unsupported - record it as decision=unsupported")
        if e.get("decision") == "unsupported" and not (e.get("capability_ref") or _reason_ok(e.get("reason"))):
            errs.append(f"{tag}: unsupported needs capability_ref or an explicit reason")
        if seg_ids and str(e.get("segment")) not in seg_ids:
            errs.append(f"{tag}: segment {e.get('segment')!r} is not in project scenes")

    # 4. LoRA: capability is not design. A used LoRA needs the user's sign-off.
    for i, l in enumerate(doc.get("lora") or [], 1):
        tag = f"lora[{i}]"
        if l.get("decision") not in DECISIONS:
            errs.append(f"{tag}: decision must be one of {sorted(DECISIONS)}")
        if not _reason_ok(l.get("reason")):
            errs.append(f"{tag}: reason missing or placeholder "
                        "(not using a LoRA also needs the reason: base model / reference already sufficient?)")
        if l.get("decision") == "use":
            if l.get("user_confirmed") is not True:
                errs.append(f"{tag}: user_confirmed must be true before a LoRA is written")
            if not (l.get("candidate") or l.get("lora_decision_ref")):
                errs.append(f"{tag}: use needs candidate (LoRA file) or lora_decision_ref")
            if not l.get("effect_goal"):
                errs.append(f"{tag}: use needs effect_goal (what visual goal it serves)")

    # 5. workflow capability: an unavailable capability must be named as such,
    #    never silently replaced by a hack in the prompt body.
    for i, c in enumerate(doc.get("workflow_capability") or [], 1):
        tag = f"workflow_capability[{i}]"
        if not isinstance(c.get("available"), bool):
            errs.append(f"{tag}: available must be true/false")
        if not _reason_ok(c.get("evidence")):
            errs.append(f"{tag}: evidence missing (workflow node / analysis ref)")

    # 6. summary must not drift from the body.
    counts = {k: 0 for k in DECISIONS}
    for fam in ("boundaries", "reference_frames", "visual_effects", "lora"):
        for item in doc.get(fam) or []:
            if fam == "boundaries":
                for key in ("transition", "addguide"):
                    d = (item.get(key) or {}).get("decision")
                    if d in counts:
                        counts[d] += 1
            else:
                d = item.get("decision")
                if d in counts:
                    counts[d] += 1
    summary = doc.get("summary") or {}
    for k, n in counts.items():
        if summary.get(k) != n:
            errs.append(f"SUMMARY: {k} says {summary.get(k)!r} but the record has {n}")

    return errs


def main() -> int:
    ap = argparse.ArgumentParser(description="check task/creative_decisions.json")
    ap.add_argument("--decisions", required=True)
    ap.add_argument("--project", default=None, help="project.json; enables boundary coverage checks")
    args = ap.parse_args()

    path = Path(args.decisions)
    if not path.is_file():
        print(f"CREATIVE-DECISIONS-MISSING: {path} not found")
        return 2
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as ex:
        print(f"CREATIVE-DECISIONS-INVALID: cannot parse {path}: {ex}")
        return 2

    project = None
    if args.project:
        pp = Path(args.project)
        if not pp.is_file():
            print(f"PROJECT-MISSING: {pp} not found")
            return 2
        project = json.loads(pp.read_text(encoding="utf-8"))

    errs = check(doc, project)
    if errs:
        print(f"CREATIVE DECISIONS FAILED ({len(errs)} issue(s))")
        for e in errs:
            print("  - " + e)
        return 1
    print("CREATIVE DECISIONS OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
