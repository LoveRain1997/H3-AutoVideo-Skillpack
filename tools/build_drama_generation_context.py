#!/usr/bin/env python3
"""Compile per-scene generation contexts for the drama route.

The creative AI that writes H3 prompts must know WHY a design exists, what
authority it rests on and what will be checked - not just receive the raw
director plan. This tool compiles that context from the two authorities:

  python tools/build_drama_generation_context.py \
      task/director_plan.json task/drama_contract.json \
      --out task/drama_generation_context [--scene SC01] [--json]

Output: one ``scene_<id>.json`` per scene with eight fixed sections:
  1 user_intent          - verbatim requests, immutable conditions, priority order
  2 sources              - authority vs reference material covering this scene
  3 dramatic_purpose     - beats, causal chain, power relation, art direction
  4 characters_assets    - character/subject/ref-slot mapping and state locks
  5 technique_decisions  - knowledge decisions cited by this scene's shots
  6 performance_timeline - per Job: locked lines + actor/performance/reaction events
  7 camera_timeline      - per Job: camera/composition events + shot camera fields
  8 acceptance           - hard requirements / quality goals / suggestions / failure

Sections 6-7 carry ONLY screen-executable content. Rule ids, decision-card
names and review vocabulary stay in sections 1-5 and 8 - they must reach the
model as context, but never leak into the H3 body itself.

Exit codes: 0 ok; 1 compile error (missing authority, scene without jobs, ...).
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

CONTEXT_SCHEMA = "drama-generation-context/v1"
SECTIONS = ("user_intent", "sources", "dramatic_purpose", "characters_assets",
            "technique_decisions", "performance_timeline", "camera_timeline",
            "acceptance")


def _s(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def _sha256(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _scene_characters(scene: dict, contract: dict) -> list[dict]:
    """Characters that actually appear in this scene (beats goals / blocking)."""
    present: set[str] = set()
    for b in scene.get("beats") or []:
        goals = b.get("goals") or {}
        if isinstance(goals, dict):
            present.update(str(k) for k in goals)
    blocking = scene.get("blocking") or {}
    for p in blocking.get("positions") or []:
        if isinstance(p, dict) and _s(p.get("who")):
            present.add(_s(p["who"]))
    for m in blocking.get("movements") or []:
        if isinstance(m, dict) and _s(m.get("who")):
            present.add(_s(m["who"]))
    out = []
    for c in contract.get("characters") or []:
        if _s(c.get("character_id")) in present:
            out.append(c)
    # a character present in the scene but missing from the contract is a
    # contract gap - reported, not silently dropped.
    missing = sorted(present - {_s(c.get("character_id")) for c in contract.get("characters") or []})
    if missing:
        out.append({"_unanchored": missing})
    return out


def _scene_decisions(scene: dict, plan: dict) -> list[dict]:
    """knowledge_decisions cited by this scene's shots (technique_refs)."""
    refs: list[str] = []
    for sh in scene.get("shots") or []:
        refs += [r for r in (sh.get("technique_refs") or []) if isinstance(r, str)]
    if not refs:
        return []
    by_id = {_s(d.get("id")): d for d in (plan.get("knowledge_decisions") or [])}
    out, unknown = [], sorted({r for r in refs if r not in by_id})
    for rid in dict.fromkeys(refs):
        if rid in by_id:
            out.append(by_id[rid])
    if unknown:
        out.append({"_unresolved_refs": unknown})
    return out


def _job_performance(job: dict) -> dict:
    tl = job.get("timeline") or {}
    return {
        "job_id": job.get("id"),
        "seconds": job.get("seconds"),
        "lines": job.get("lines") or [],
        "actor_events": tl.get("actor_events") or [],
        "performance_events": tl.get("performance_events") or [],
        "reaction_events": tl.get("reaction_events") or [],
    }


def _job_camera(job: dict, shots_by_id: dict) -> dict:
    tl = job.get("timeline") or {}
    cam = {
        "job_id": job.get("id"),
        "seconds": job.get("seconds"),
        "camera_events": tl.get("camera_events") or [],
        "composition_events": tl.get("composition_events") or [],
    }
    shot = shots_by_id.get(_s(job.get("shot_id")))
    if shot:
        cam["shot_design"] = {k: shot.get(k) for k in
                              ("size", "position", "lens", "camera_path",
                               "camera_motivation", "recomposition", "pov") if shot.get(k)}
    return cam


def compile_context(plan_path: Path, contract_path: Path) -> tuple[list[dict], list[str]]:
    """Return (contexts, errors). One context per scene, in plan order."""
    errs: list[str] = []
    try:
        plan = load_json(plan_path)
    except Exception as ex:
        return [], [f"PLAN: cannot parse {plan_path}: {ex}"]
    try:
        contract = load_json(contract_path)
    except Exception as ex:
        return [], [f"CONTRACT: cannot parse {contract_path}: {ex}"]
    if (contract.get("schema") or "") != "drama-contract/v1":
        return [], [f"CONTRACT: expected drama-contract/v1, got {contract.get('schema')!r}"]
    if (plan.get("mode") or "") != "drama":
        errs.append("PLAN: mode is not drama")
    scenes = plan.get("scenes") or []
    if not scenes:
        return [], ["PLAN: no scenes"]

    ui = contract.get("user_intent") or {}
    priority = contract.get("constraint_priority") or []
    if not priority:
        errs.append("CONTRACT: constraint_priority is empty - the generation AI "
                    "cannot resolve conflicts without a priority order")
    acceptance = contract.get("acceptance") or {}
    for key in ("hard_requirements", "quality_goals", "suggestions", "failure_conditions"):
        if not acceptance.get(key):
            errs.append(f"CONTRACT: acceptance.{key} is empty")

    shots_by_id = {_s(sh.get("id")): sh for sc in scenes for sh in (sc.get("shots") or [])}
    src_by_cover: dict[str, list[dict]] = {}
    for src in contract.get("sources") or []:
        for cover in src.get("covers") or []:
            src_by_cover.setdefault(_s(cover), []).append(src)

    contexts = []
    for sc in scenes:
        sid = _s(sc.get("id")) or "?"
        jobs = sc.get("jobs") or []
        if not jobs:
            errs.append(f"{sid}: scene has no Jobs - nothing to generate")
        jobs_sorted = sorted(jobs, key=lambda j: (j.get("shot_span") or [0, 0])[0]
                             if isinstance(j.get("shot_span"), list) else 0)
        # Section 3 requires real dramatic purpose material.
        if not (sc.get("beats") or []):
            errs.append(f"{sid}: scene has no beats - dramatic purpose section would be empty")
        if not _s(sc.get("id")):
            errs.append(f"{sid}: scene id missing")

        # A locked line cited by a timeline event must exist in the same Job.
        for jb in jobs:
            tl = jb.get("timeline") or {}
            line_ids = {_s(ln.get("id")) for ln in (jb.get("lines") or []) if isinstance(ln, dict)}
            for ev in (tl.get("performance_events") or []):
                lid = _s(ev.get("line_id")) if isinstance(ev, dict) else ""
                if lid and lid not in line_ids:
                    errs.append(f"{jb.get('id', '?')}: performance event {ev.get('id', '?')} cites "
                                f"line {lid!r} which is not a locked line of this Job")

        scene_srcs = src_by_cover.get(sid, [])
        context = {
            "schema": CONTEXT_SCHEMA,
            "scene_id": sid,
            "generated_from": {
                "director_plan": str(plan_path),
                "drama_contract": str(contract_path),
                "plan_sha256": _sha256(plan_path),
                "contract_sha256": _sha256(contract_path),
            },
            "user_intent": {
                "verbatim_requests": ui.get("verbatim_requests") or [],
                "adaptation_fidelity": ui.get("adaptation_fidelity"),
                "immutable_conditions": ui.get("immutable_conditions") or [],
                "creative_freedom": ui.get("creative_freedom") or [],
                "constraint_priority": priority,
            },
            "sources": {
                "scene_sources": scene_srcs,
                "plan_source": plan.get("source") or {},
                "segment_ids": sc.get("segment_ids") or [],
            },
            "dramatic_purpose": {
                "title": sc.get("title"),
                "beats": sc.get("beats") or [],
                "grammar": sc.get("grammar") or {},
                "blocking": sc.get("blocking") or {},
                "art_direction": sc.get("art_direction") or {},
            },
            "characters_assets": {
                "characters": _scene_characters(sc, contract),
                "scene_assets": [a for a in (contract.get("scene_assets") or [])
                                 if _s(a.get("scene_id")) == sid],
                "props": contract.get("props") or [],
            },
            "technique_decisions": {
                "authority": (contract.get("technique_authority") or {}).get("source"),
                "decisions": _scene_decisions(sc, plan),
                "rule": "技法依据只进上下文；DR-* 编号、卡片名、报告编号不进 H3 正文。",
            },
            "performance_timeline": [_job_performance(jb) for jb in jobs_sorted],
            "camera_timeline": [_job_camera(jb, shots_by_id) for jb in jobs_sorted],
            "acceptance": {
                **acceptance,
                "execution_notes": [
                    "Before composing the H3 prompt, read the complete generation context, "
                    "source authority, approved directing decisions, synchronized performance "
                    "and camera timeline, and acceptance criteria. The prompt must realize "
                    "these decisions as visible and executable screen behavior. Do not "
                    "replace missing design details with generic cinematic language. "
                    "Preserve user constraints and source facts above optional creative conventions.",
                    "依据与正文分离：本文件的技法依据与验收标准供理解与执行；H3 正文只保留画面、"
                    "人物行为、摄影机行为、台词与声音描述。",
                ],
            },
        }
        missing = [k for k, v in context.items() if k not in ("schema", "scene_id", "generated_from")
                   and (v is None or v == {} or v == [])]
        if missing:
            errs.append(f"{sid}: context sections empty or missing: {', '.join(missing)}")
        contexts.append(context)
    return contexts, errs


def main() -> int:
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    pos = [a for i, a in enumerate(args)
           if not a.startswith("--") and (i == 0 or args[i - 1] != "--out")]
    if len(pos) < 2:
        print("usage: build_drama_generation_context.py <director_plan.json> "
              "<drama_contract.json> --out <dir> [--scene SC01] [--json]")
        return 2
    plan_path, contract_path = Path(pos[0]), Path(pos[1])
    out_dir = None
    if "--out" in args:
        i = args.index("--out")
        if i + 1 < len(args):
            out_dir = Path(args[i + 1])
    only_scene = args[args.index("--scene") + 1] if "--scene" in args and args.index("--scene") + 1 < len(args) else None

    contexts, errs = compile_context(plan_path, contract_path)
    if only_scene:
        contexts = [c for c in contexts if c["scene_id"] == only_scene]
        if not contexts:
            errs.append(f"--scene {only_scene}: no such scene in the plan")

    if out_dir and not errs:
        out_dir.mkdir(parents=True, exist_ok=True)
        for c in contexts:
            out = out_dir / f"scene_{c['scene_id']}.json"
            out.write_text(json.dumps(c, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"CONTEXT OK: {len(contexts)} scene file(s) -> {out_dir}")
        return 0
    if errs:
        for e in errs:
            print("  - " + e)
        print("CONTEXT FAILED")
        return 1
    print(json.dumps(contexts, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
