#!/usr/bin/env python3
"""Hard validator for a drama director plan (task/director_plan.json).

The drama-director skill separates three layers - Scene (dramatic unit),
Shot (one real camera shot), Job (one H3 generation of at most 15s). This
tool keeps that plan honest.

  python tools/validate_drama_plan.py find <keyword> [keyword ...] [--group POW] [--limit 20]
      Search the rule index (skills/drama-director/references/rule-index.json);
      prints id, source line and the verbatim rule.

  python tools/validate_drama_plan.py check <director_plan.json> [--project project.json] [--json] [--finalize]
      Errors (exit 1): missing or contradictory structure, a Job carrying more
      than one shot without the fixed-duration exception, unresolved rule ids,
      a director review that is not 10/10 with evidence, broken hand-offs,
      mismatch against project.json.
      Warnings: deviations from the default shot budget without a written
      reason. Fix the plan (or justify it) - do not weaken this file.
      [--finalize] writes status="final" back into the plan file when the
      check passes with knowledge_status=available, so "final" is never
      hand-written before a check has run.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
INDEX = REPO_ROOT / "skills" / "drama-director" / "references" / "rule-index.json"

SCHEMA_ID = "director-plan/v1"
REVIEW_ITEMS = ["戏剧动机", "摄影机动机", "人物调度", "信息层次", "景别变化",
                "剪辑语义", "动作连续性", "节奏呼吸", "时间预算", "分段连续性"]
FILM_TYPES = ("A", "B", "C", "dialogue")
RHYTHM_ROLES = ("establish", "sustain", "observe", "emphasize", "pause")
CAPACITY_KEYS = ("performance", "action", "dialogue", "camera_move", "reaction")
HANDOFF_KEYS = ("character_state", "camera_state", "movement_direction")
SHOT_REF = re.compile(r"\[Shot\s*(\d+)\]", re.I)
H3_MARKER = "## H3 BODY"

# Defaults, not dead rules: a deviation is a warning until a budget_note explains it.
DEFAULT_BUDGET = {
    "max_job_seconds": 15.0,     # H3 generation capacity per Job
    "scene_seconds": 15.0,       # default dramatic unit the budget below applies to
    "events_per_scene": 1,
    "turns_per_scene": 1,
    "shots_per_scene": [2, 3],
    "shot_seconds": [3.0, 6.0],
    "pause_seconds": [1.0, 2.0],
}
MAX_EXCEPTION_SHOTS = 3          # only for a fixed-duration workflow


# ---------------------------------------------------------------- lookup

def load_index() -> dict:
    if not INDEX.exists():
        raise FileNotFoundError(
            f"rule index missing: {INDEX} (run tools/build_drama_rule_index.py)")
    return json.loads(INDEX.read_text(encoding="utf-8"))


def find(keywords: list[str], group: str | None = None, limit: int = 20) -> list[dict]:
    index = load_index()
    kws = [k.lower() for k in keywords]
    out = []
    for r in index["rules"]:
        hay = " ".join([r["id"], r.get("rule", ""), r.get("technique", ""),
                        r.get("source_episode", ""), r.get("group_name", ""),
                        r.get("section", "")]).lower()
        if group and r.get("group", "").lower() != group.lower():
            continue
        if all(k in hay for k in kws):
            out.append(r)
    return out[:limit]


def print_rules(rules: list[dict]) -> None:
    if not rules:
        print("(no rule matches)")
        return
    for r in rules:
        tail = ""
        if r.get("technique"):
            tail = f"  ——{r['technique']}"
            if r.get("source_episode"):
                tail += f"（{r['source_episode']}）"
        where = r.get("group") or r.get("section", "")
        print(f"{r['id']}  L{r['line']}  [{where}]  {r['rule']}{tail}")


# ---------------------------------------------------------------- helpers

def _s(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _close(a: float, b: float, tol: float) -> bool:
    return abs(a - b) <= tol


def budget_of(plan: dict) -> dict:
    b = dict(DEFAULT_BUDGET)
    for k, v in (plan.get("budget") or {}).items():
        if k in b:
            b[k] = v
    return b


def collect_rule_ids(plan: dict) -> list[str]:
    ids: list[str] = []
    for sc in plan.get("scenes") or []:
        for mv in ((sc.get("blocking") or {}).get("movements") or []):
            ids += [x for x in (mv.get("rule_ids") or []) if isinstance(x, str)]
        ids += [x for x in ((sc.get("grammar") or {}).get("rule_ids") or []) if isinstance(x, str)]
        for sh in sc.get("shots") or []:
            ids += [x for x in (sh.get("rule_ids") or []) if isinstance(x, str)]
    return ids


def max_job_seconds(plan: dict) -> tuple[float, list[str]]:
    """(limit, errors): the workflow's duration capability bounds every Job."""
    errs: list[str] = []
    cap = plan.get("duration_capability") or {}
    status = cap.get("status", "adjustable")
    limit = budget_of(plan)["max_job_seconds"]
    if status == "fixed":
        fixed = _num(cap.get("fixed_seconds"))
        if fixed is None or fixed <= 0:
            errs.append("duration_capability: status=fixed needs a positive fixed_seconds")
        else:
            limit = fixed
    elif status == "adjustable":
        mx = _num(cap.get("max_seconds"))
        if mx is not None and mx > 0:
            limit = min(limit, mx)
    else:
        errs.append(f"duration_capability.status must be adjustable or fixed, got {status!r}")
    if limit > DEFAULT_BUDGET["max_job_seconds"] + 1e-9:
        errs.append(f"duration_capability: {limit}s exceeds the H3 Job capacity of "
                    f"{DEFAULT_BUDGET['max_job_seconds']:g}s")
    return limit, errs


# ---------------------------------------------------------------- check

def check_plan(plan_path: Path, project_path: Path | None = None) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except Exception as ex:
        return [f"PLAN-PARSE: cannot parse {plan_path}: {ex}"], []
    if not isinstance(plan, dict) or plan.get("schema") != SCHEMA_ID:
        return [f"PLAN-SCHEMA: expected \"schema\": \"{SCHEMA_ID}\""], []

    budget = budget_of(plan)
    job_limit, cap_errs = max_job_seconds(plan)
    errs += cap_errs
    status_fixed = (plan.get("duration_capability") or {}).get("status") == "fixed"

    scenes = plan.get("scenes") or []
    if not scenes:
        return ["SCENE-EMPTY: the plan has no scenes"], []

    shot_ids: set[str] = set()
    scene_ids: set[str] = set()
    job_ids: set[str] = set()
    shot_cover: dict[str, list[tuple[float, float]]] = {}
    jobs_by_scene: dict[str, list[dict]] = {}
    total_jobs = sum(len(sc.get("jobs") or []) for sc in scenes)
    seen_jobs = 0

    for sc in scenes:
        sid = _s(sc.get("id")) or "?"
        if sid in scene_ids:
            errs.append(f"SCENE-ID-DUP: {sid}")
        scene_ids.add(sid)

        # SD1 dramatic beats
        beats = sc.get("beats") or []
        if not beats:
            errs.append(f"{sid}: BEAT-MISSING: a scene needs at least one dramatic beat")
        for b in beats:
            if not _s(b.get("event")) or not _s(b.get("conflict")):
                errs.append(f"{sid}: BEAT-FIELD: every beat needs event and conflict")
                break
        turns = sum(1 for b in beats if _s(b.get("emotional_turn")))

        # SD2 blocking
        blocking = sc.get("blocking") or {}
        if not (blocking.get("positions") or []):
            errs.append(f"{sid}: BLOCKING-MISSING: no initial positions for the characters")

        # SD3 grammar
        g = sc.get("grammar") or {}
        if g.get("film_type") not in FILM_TYPES:
            errs.append(f"{sid}: GRAMMAR-TYPE: film_type must be one of {FILM_TYPES}")
        if not _s(g.get("reason")):
            errs.append(f"{sid}: GRAMMAR-REASON: why this film type is missing")
        if not (g.get("alternatives") or []):
            errs.append(f"{sid}: GRAMMAR-ALTERNATIVES: name at least one film type you rejected")

        # SD4 shots
        shots = sc.get("shots") or []
        if not shots:
            errs.append(f"{sid}: SHOT-EMPTY: a scene needs at least one shot")
        scene_seconds = 0.0
        scene_note = _s(sc.get("budget_note"))
        for sh in shots:
            hid = _s(sh.get("id")) or f"{sid}-SH?"
            if hid in shot_ids:
                errs.append(f"SHOT-ID-DUP: {hid}")
            shot_ids.add(hid)
            if sh.get("rhythm_role") not in RHYTHM_ROLES:
                errs.append(f"{hid}: SHOT-ENUM: rhythm_role must be one of {RHYTHM_ROLES}")
            if sh.get("pov", "objective") not in ("objective", "subjective"):
                errs.append(f"{hid}: SHOT-ENUM: pov must be objective or subjective")
            for key, label in (("dramatic_motivation", "what this shot solves"),
                               ("camera_motivation", "its single camera motive (or MOVEMENT: none)"),
                               ("position", "camera position"), ("camera_path", "camera path"),
                               ("cut_in_reason", "why we cut in here"),
                               ("cut_out_reason", "why we leave this shot")):
                if not _s(sh.get(key)):
                    errs.append(f"{hid}: SHOT-FIELD: {key} is empty ({label})")
            dt = sh.get("delete_test") or {}
            verdict = dt.get("verdict")
            if verdict not in ("keep", "cut"):
                errs.append(f"{hid}: DELETE-TEST: verdict must be keep or cut")
            if not _s(dt.get("answer")):
                errs.append(f"{hid}: DELETE-TEST: answer what the audience loses if this shot is removed")
            est = _num(sh.get("estimated_seconds"))
            if est is None or est <= 0:
                errs.append(f"{hid}: SHOT-SECONDS: estimated_seconds must be positive")
                est = 0.0
            shot_cover[hid] = []
            scene_seconds += est
            note = _s(sh.get("budget_note"))
            lo, hi = (budget["pause_seconds"] if sh.get("rhythm_role") == "pause"
                      else budget["shot_seconds"])
            if not note and not (lo <= est <= hi):
                warns.append(f"{hid}: {est:g}s is outside the default "
                             f"{'pause' if sh.get('rhythm_role') == 'pause' else 'shot'} range "
                             f"{lo:g}-{hi:g}s - add budget_note with the dramatic reason")

        if shots and not scene_note:
            lo_n, hi_n = budget["shots_per_scene"]
            if scene_seconds <= budget["scene_seconds"] + 1e-9 and not (lo_n <= len(shots) <= hi_n):
                warns.append(f"{sid}: {len(shots)} shots in {scene_seconds:g}s is outside the default "
                             f"{lo_n}-{hi_n} - add scene budget_note with the dramatic reason")
            if turns > budget["turns_per_scene"]:
                warns.append(f"{sid}: {turns} emotional turns exceeds the default "
                             f"{budget['turns_per_scene']} - add scene budget_note")

        # SD5 jobs
        scene_jobs = []
        for jb in sc.get("jobs") or []:
            jid = _s(jb.get("id")) or f"{sid}-JOB?"
            if jid in job_ids:
                errs.append(f"JOB-ID-DUP: {jid}")
            job_ids.add(jid)
            seen_jobs += 1
            seconds = _num(jb.get("seconds"))
            refs = [x for x in (jb.get("shot_ids") or []) if isinstance(x, str)]
            if not refs and _s(jb.get("shot_id")):
                refs = [_s(jb["shot_id"])]
            count = jb.get("shots", 1)
            for rid in refs:
                if rid not in shot_ids:
                    errs.append(f"{jid}: JOB-SHOT-UNKNOWN: {rid} is not a shot of this plan")
            if not refs:
                errs.append(f"{jid}: JOB-SHOT-UNKNOWN: the Job references no shot")
                continue
            if int(count) != len(refs):
                errs.append(f"{jid}: JOB-SHOTS: shots={count} but {len(refs)} shot id(s) listed")
            if len(refs) > 1:
                if not status_fixed:
                    errs.append(f"{jid}: JOB-MULTI-SHOT: one Job carries one real Shot; several shots "
                                "are allowed only for a fixed-duration workflow "
                                "(duration_capability.status=fixed)")
                if len(refs) > MAX_EXCEPTION_SHOTS:
                    errs.append(f"{jid}: JOB-MULTI-SHOT: at most {MAX_EXCEPTION_SHOTS} shots per "
                                "exception Job")
                if not _s(jb.get("exception_reason")):
                    errs.append(f"{jid}: JOB-MULTI-SHOT: exception_reason is empty")
            else:
                if _s(jb.get("exception_reason")):
                    errs.append(f"{jid}: JOB-MULTI-SHOT: exception_reason set on a single-shot Job")

            if seconds is None:
                errs.append(f"{jid}: JOB-SECONDS: seconds must be a number")
                seconds = 0.0
            elif not (0.5 <= seconds <= job_limit + 1e-9):
                errs.append(f"{jid}: JOB-SECONDS: {seconds:g}s is outside 0.5-{job_limit:g}s")

            cap = jb.get("capacity") or {}
            parts = [_num(cap.get(k)) for k in CAPACITY_KEYS]
            if any(p is None or p < 0 for p in parts):
                errs.append(f"{jid}: JOB-CAPACITY: needs non-negative numbers for {', '.join(CAPACITY_KEYS)}")
            elif seconds and not _close(sum(parts), seconds, 0.5):
                errs.append(f"{jid}: JOB-CAPACITY: {sum(parts):g}s budgeted but the Job is {seconds:g}s "
                            "- split at a dramatic node or re-budget, never compress")

            span = jb.get("shot_span")
            if len(refs) == 1:
                est = _num(next(sh.get("estimated_seconds") for sh in shots
                                if _s(sh.get("id")) == refs[0])) if refs[0] in shot_cover else None
                if not (isinstance(span, list) and len(span) == 2
                        and _num(span[0]) is not None and _num(span[1]) is not None):
                    errs.append(f"{jid}: JOB-SPAN: shot_span must be [start, end] inside the shot")
                else:
                    a, b = float(span[0]), float(span[1])
                    if not _close(b - a, seconds, 0.05):
                        errs.append(f"{jid}: JOB-SPAN: span lasts {b - a:g}s but seconds is {seconds:g}s")
                    if a < -1e-9 or (est is not None and b > est + 0.05):
                        errs.append(f"{jid}: JOB-SPAN: [{a:g}, {b:g}] lies outside the shot "
                                    f"(0-{(est or 0):g}s)")
                    else:
                        shot_cover[refs[0]].append((a, b))
            else:
                total = sum(_num(next((sh.get("estimated_seconds") for sh in shots
                                      if _s(sh.get("id")) == rid), None)) or 0.0 for rid in refs)
                if not _close(total, seconds, 0.25):
                    errs.append(f"{jid}: JOB-SPAN: the {len(refs)} shots last {total:g}s in total "
                                f"but the Job is {seconds:g}s")
                for rid in refs:
                    shot_cover[rid].append((0.0, total))

            hin = jb.get("handoff_in") or {}
            hout = jb.get("handoff_out") or {}
            for k in HANDOFF_KEYS:
                if not _s(hin.get(k)) and not (len(scene_jobs) == 0):
                    errs.append(f"{jid}: HANDOFF-IN: handoff_in.{k} is empty")
            scene_jobs.append({"id": jid, "refs": refs, "span": span, "seconds": seconds,
                               "hout": {k: _s(hout.get(k)) for k in HANDOFF_KEYS},
                               "hin": {k: _s(hin.get(k)) for k in HANDOFF_KEYS}})
        jobs_by_scene[sid] = scene_jobs

    if total_jobs == 0:
        errs.append("JOB-EMPTY: the plan has no Jobs")

    # every kept shot is fully covered by contiguous Jobs
    for hid, spans in shot_cover.items():
        if not spans:
            continue
        spans = sorted(spans)
        for (a1, b1), (a2, _b2) in zip(spans, spans[1:]):
            if not _close(b1, a2, 0.05):
                errs.append(f"{hid}: SHOT-COVERAGE: Jobs do not join up ({b1:g}s vs {a2:g}s)")
    for sc in scenes:
        for sh in sc.get("shots") or []:
            hid = _s(sh.get("id"))
            verdict = (sh.get("delete_test") or {}).get("verdict")
            if verdict == "cut" and shot_cover.get(hid):
                errs.append(f"{hid}: DELETE-TEST: verdict is cut but a Job still generates it")
            if verdict == "keep" and not shot_cover.get(hid):
                errs.append(f"{hid}: SHOT-UNCOVERED: no Job generates this shot")

    # continuity between consecutive Jobs
    for si, sc in enumerate(scenes):
        sid = _s(sc.get("id"))
        jobs = sorted(jobs_by_scene.get(sid, []), key=lambda j: (j["span"][0] if isinstance(j["span"], list) else 0))
        last_overall = si == len(scenes) - 1
        for i, jb in enumerate(jobs):
            last_in_scene = i == len(jobs) - 1
            if not (last_in_scene and last_overall):
                for k in HANDOFF_KEYS:
                    if not jb["hout"][k]:
                        errs.append(f"{jb['id']}: HANDOFF-OUT: handoff_out.{k} is empty "
                                    "(the next Job inherits this state)")
            if last_in_scene:
                continue
            nxt = jobs[i + 1]
            if len(jb["refs"]) == 1 and len(nxt["refs"]) == 1 and jb["refs"] == nxt["refs"]:
                if not _s((sc.get("jobs") or [])[0].get("x")) and not any(
                        _s(j.get("split_reason")) for j in sc.get("jobs") or [] if j.get("id") == jb["id"]):
                    errs.append(f"{jb['id']}: JOB-SPLIT: this shot continues in {nxt['id']} "
                                "- split_reason is empty")
                for k in HANDOFF_KEYS:
                    if jb["hout"][k] != nxt["hin"][k]:
                        errs.append(f"{nxt['id']}: HANDOFF-MISMATCH: {k} differs from "
                                    f"{jb['id']} handoff_out (a split shot must continue, not reset)")

    # SD6 director review: 10 items, all pass, each with evidence
    review = plan.get("review") or []
    names = [_s(r.get("item")) for r in review]
    for item in REVIEW_ITEMS:
        if names.count(item) != 1:
            errs.append(f"REVIEW-ITEM: {item} must appear exactly once "
                        f"(found {names.count(item)} time(s))")
    for r in review:
        item = _s(r.get("item"))
        if r.get("verdict") != "pass":
            errs.append(f"REVIEW-VERDICT: {item} is {r.get('verdict')!r} - the plan is not approved")
        ev = [e for e in (r.get("evidence") or []) if isinstance(e, str)]
        if not ev:
            errs.append(f"REVIEW-EVIDENCE: {item} has no evidence (shot, scene or job ids)")
        for e in ev:
            if e not in shot_ids and e not in scene_ids and e not in job_ids:
                errs.append(f"REVIEW-EVIDENCE: {item} cites unknown id {e}")
        if not _s(r.get("notes")):
            errs.append(f"REVIEW-NOTES: {item} has no notes")

    if plan.get("status") == "final" and plan.get("knowledge_status") != "available":
        errs.append("KNOWLEDGE: status=final needs knowledge_status=available; without the rule "
                    "library only unverified_draft is allowed")

    ids = collect_rule_ids(plan)
    if ids:
        try:
            index = load_index()
        except FileNotFoundError as ex:
            errs.append(f"RULE-ID: {ex}")
        else:
            known = {r["id"] for r in index["rules"]}
            for rid in ids:
                if rid not in known:
                    errs.append(f"RULE-ID: {rid} is not in the rule index")

    if project_path is not None:
        errs += check_project(plan, project_path, job_limit)
    return errs, warns


def check_project(plan: dict, project_path: Path, job_limit: float) -> list[str]:
    """The plan's Jobs must be exactly project.json scenes[] (the Runner contract)."""
    errs: list[str] = []
    try:
        proj = json.loads(project_path.read_text(encoding="utf-8"))
    except Exception as ex:
        return [f"PROJECT: cannot parse {project_path}: {ex}"]
    if (proj.get("mode") or "") != "drama":
        errs.append("PROJECT: mode must be drama for a director plan")
    jobs = { _s(j.get("id")): j for sc in plan.get("scenes") or [] for j in sc.get("jobs") or []}
    scenes = proj.get("scenes") or []
    pids = [_s(sc.get("id")) for sc in scenes]
    if sorted(pids) != sorted(jobs):
        errs.append(f"PROJECT: scenes[] ids {sorted(pids)} do not match plan Jobs {sorted(jobs)}")
    for sc in scenes:
        pid = _s(sc.get("id"))
        jb = jobs.get(pid)
        if not jb:
            continue
        ps, js = _num(sc.get("seconds")), _num(jb.get("seconds"))
        if ps is not None and js is not None and not _close(ps, js, 0.05):
            errs.append(f"PROJECT: {pid} seconds={ps:g} but the plan Job is {js:g}s")
        declared = int(sc.get("shots") or 1)
        if declared != int(jb.get("shots", 1)):
            errs.append(f"PROJECT: {pid} shots={declared} but the plan says {jb.get('shots', 1)}")
        if _num(sc.get("seconds")) is not None and sc["seconds"] > job_limit + 1e-9:
            errs.append(f"PROJECT: {pid} seconds={sc['seconds']:g}s exceeds the Job limit {job_limit:g}s")
        body = sc.get("prompt", "") or ""
        if H3_MARKER in body:
            body = body.split(H3_MARKER, 1)[1]
        used = [int(n) for n in SHOT_REF.findall(body)]
        if used and max(used) > declared:
            errs.append(f"PROJECT: {pid}: H3 BODY uses [Shot {max(used)}] but the Job declares "
                        f"{declared} shot(s)")
    return errs


def finalize(plan_path: Path, project_path: Path | None) -> int:
    """Promote a plan to status=final in place after a passing check.

    Only the status value is rewritten; the rest of the file keeps its
    formatting. A plan whose rule library is unavailable is never promoted:
    without the decision cards only unverified_draft is allowed.
    """
    raw = plan_path.read_bytes()
    plan = json.loads(raw.decode("utf-8"))
    if plan.get("knowledge_status") != "available":
        print("FINALIZE SKIPPED: knowledge_status is not 'available'; status left unchanged")
        return 0
    if plan.get("status") == "final":
        print("FINALIZE: status is already final")
        return 0
    new_text, n = re.subn(r'("status"\s*:\s*)"[A-Za-z_]+"', r'\1"final"', raw.decode("utf-8"), count=1)
    if n != 1 or json.loads(new_text).get("status") != "final":
        print("FINALIZE FAILED: could not locate the top-level status field")
        return 1
    plan_path.write_bytes(new_text.encode("utf-8"))
    errs, _warns = check_plan(plan_path, project_path)  # verify the promotion, do not assume it
    if errs:
        plan_path.write_bytes(raw)
        print("FINALIZE FAILED after writing; original restored: " + "; ".join(errs[:5]))
        return 1
    print(f"FINALIZE OK: status=final written to {plan_path}")
    return 0


# ---------------------------------------------------------------- cli

def main() -> int:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 2
    cmd, rest = args[0], args[1:]

    def opt(name: str, default: str | None = None) -> str | None:
        if name in rest:
            i = rest.index(name)
            if i + 1 < len(rest):
                return rest[i + 1]
        return default

    pos = [a for i, a in enumerate(rest)
           if not a.startswith("--") and (i == 0 or rest[i - 1] not in ("--group", "--limit", "--project"))]

    if cmd == "find":
        group = opt("--group")
        try:
            limit = int(opt("--limit", "20"))
        except ValueError:
            limit = 20
        print_rules(find(pos, group, limit))
        return 0

    if cmd == "check":
        project = opt("--project")
        if not pos:
            print("usage: check <director_plan.json> [--project project.json] [--json] [--finalize]")
            return 2
        errs, warns = check_plan(Path(pos[0]), Path(project) if project else None)
        if "--json" in rest:
            print(json.dumps({"errors": errs, "warnings": warns}, ensure_ascii=False, indent=1))
        else:
            for w in warns:
                print("  WARN  " + w)
            for e in errs:
                print("  - " + e)
            if errs:
                print(f"DIRECTOR PLAN FAILED ({len(errs)} error(s), {len(warns)} warning(s))")
            else:
                print(f"DIRECTOR PLAN OK ({len(warns)} warning(s))")
        if errs:
            return 1
        if "--finalize" in rest:
            return finalize(Path(pos[0]), Path(project) if project else None)
        return 0

    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
