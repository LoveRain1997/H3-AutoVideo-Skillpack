#!/usr/bin/env python3
"""Check the director creative-decision record (task/creative_decisions.json).

Rule of the layer (v2, 2026-12-08): a decision must be *executable* when used, not
*documented* when declined. `not_use` needs no written reason - forcing one produced
formal filler, not thought. What still matters: a `use` must point at a real
reference/capability, an `unsupported` must name its blocker, and the summary must
match the body. Families may be absent; absence is not a defect.

Checks are deliberately about determinism, not taste:
  * outcome values are `use` / `not_use` / `unsupported` / `needs_user_confirmation`;
  * every segment boundary that has a decision must be structured (from/to, type);
  * `use` decisions must be backed by a reference/capability that exists;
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


def _needs_reason(decision) -> bool:
    """v2: declining an option needs no written reason; using it does."""
    return decision != "not_use"


def _scene_ids(project: dict) -> list[str]:
    out = []
    for sc in project.get("scenes") or []:
        sid = sc.get("id")
        if sid:
            out.append(str(sid))
    return out


def _evidence_problem(evidence, strict: bool, available: bool = True) -> str | None:
    """A capability claim must point at a real Graph node, not read like evidence."""
    if isinstance(evidence, str):
        if not _reason_ok(evidence):
            return "evidence is empty or a placeholder"
        return ("evidence is legacy free text; use {workflow, sha256, node_id, class_type, "
                "active, reachable, consumer_path} for a verifiable Graph claim") if strict else None
    if not isinstance(evidence, dict):
        return "evidence must be a string (legacy) or a structured Graph reference"
    required = ("workflow", "sha256", "node_id", "class_type", "active", "reachable", "consumer_path")
    missing = [k for k in required if k not in evidence]
    if missing:
        return f"structured evidence missing {missing}"
    if not str(evidence.get("workflow")).strip():
        return "evidence.workflow is empty"
    import re as _re
    if not _re.fullmatch(r"[0-9a-fA-F]{64}", str(evidence.get("sha256") or "")):
        return "evidence.sha256 must be a 64-hex Graph hash"
    if not str(evidence.get("node_id")).strip() or not str(evidence.get("class_type")).strip():
        return "evidence.node_id / class_type must be non-empty"
    if evidence.get("active") is not True:
        return "evidence node must be active"
    if available and evidence.get("reachable") is not True:
        return "evidence node must be reachable from the output chain"
    if not available and evidence.get("reachable") is True:
        return "an unavailable capability must not point at a reachable node"
    path = evidence.get("consumer_path")
    if not isinstance(path, list) or not path or not all(isinstance(p, str) and p.strip() for p in path):
        return "evidence.consumer_path must list the nodes that consume this capability"
    return None


def check(doc: dict, project: dict | None = None, strict: bool = False) -> list[str]:
    errs: list[str] = []
    if doc.get("schema_version") != 1:
        errs.append("SCHEMA: schema_version must be 1")
    if doc.get("mode") not in ("dance", "drama"):
        errs.append("SCHEMA: mode must be 'dance' or 'drama'")

    # 1. A family may be absent: the record is a design document, not a form.
    #    What is checked below is the structure of what *is* recorded.
    seg_ids = _scene_ids(project) if project else []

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
        if _needs_reason(tr.get("decision")) and not _reason_ok(tr.get("reason")):
            errs.append(f"{tag}.transition: use/unsupported needs a reason")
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
        if _needs_reason(ag.get("decision")) and not _reason_ok(ag.get("reason")):
            errs.append(f"{tag}.addguide: use/unsupported needs a reason")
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

    # AddGuide budget: at most 3 CONSECUTIVE addguide boundaries
    # (h3-multimodal-prompt §6.1). Scan the full boundary sequence: a not_use,
    # unsupported or needs_user_confirmation boundary breaks the run.
    ordered = sorted(boundaries,
                     key=lambda b: seg_ids.index(str(b.get("to"))) if str(b.get("to")) in seg_ids else 10**6)
    run = 0
    for b in ordered:
        if (b.get("addguide") or {}).get("decision") == "use":
            run += 1
        else:
            run = 0
        if run > 3:
            errs.append(f"ADDGUIDE-BUDGET: more than 3 consecutive AddGuide boundaries "
                        f"ending at {b.get('from')}->{b.get('to')}; break with an independent segment")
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
        if _needs_reason(r.get("decision")) and not _reason_ok(r.get("reason")):
            errs.append(f"{tag}: use/unsupported needs a reason")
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
        if _needs_reason(e.get("decision")) and not _reason_ok(e.get("reason")):
            errs.append(f"{tag}: use/unsupported needs a reason")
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
        if _needs_reason(l.get("decision")) and not _reason_ok(l.get("reason")):
            errs.append(f"{tag}: use/unsupported needs a reason")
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
        problem = _evidence_problem(c.get("evidence"), strict, bool(c.get("available")))
        if problem:
            errs.append(f"{tag}: {problem}")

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
    ap.add_argument("--strict", action="store_true",
                    help="reject legacy free-text capability evidence; require Graph node references")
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

    errs = check(doc, project, strict=args.strict)
    if errs:
        print(f"CREATIVE DECISIONS FAILED ({len(errs)} issue(s))")
        for e in errs:
            print("  - " + e)
        return 1
    print("CREATIVE DECISIONS OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
