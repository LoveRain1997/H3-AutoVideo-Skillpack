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
      timeline windows/references/sync violations (v3), mismatch against
      project.json.
      Warnings are descriptive signals only (e.g. a legacy capacity breakdown
      that does not sum up) - rhythm, beat density, shot counts, pause ratios,
      silence length and line style are creative decisions the validator does
      NOT judge. Fix real errors; do not weaken this file.
      [--finalize] writes status="final" back into the plan file when the
      check passes with knowledge_status=available, so "final" is never
      hand-written before a check has run.

  python tools/validate_drama_plan.py score <director_plan.json> [--project project.json] [--json]
      Hard gates G1-G8 plus the D1-D8 hundred-point drama scorecard
      (references/drama-scorecard.md). verdict: approve / approve_with_notes /
      rework_pacing / rework_beats / blocked. Any unresolved structural error
      blocks; rework_* exits non-zero so automation cannot mistake them for
      a pass.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
INDEX = REPO_ROOT / "skills" / "drama-director" / "references" / "rule-index.json"

# Version dispatch: v1 (original), v2 (+knowledge_decisions), v3 (+timeline).
# check_plan reads all three; knowledge_check applies to v2+; timeline
# checks apply to v3. Old plans migrate forward; nothing here rewrites them.
KNOWN_SCHEMAS = ("director-plan/v1", "director-plan/v2", "director-plan/v3")
REVIEW_ITEMS = ["戏剧动机", "摄影机动机", "人物调度", "信息层次", "景别变化",
                "剪辑语义", "动作连续性", "节奏呼吸", "时间预算", "分段连续性"]
# Weak relevance check: which evidence object types each review item may cite.
# A shot id carries camera/framing; a scene id carries blocking/information;
# a job id carries continuity/time. This is a soft signal, not a hard gate.
REVIEW_EVIDENCE_KINDS = {
    "戏剧动机": {"scene", "shot", "job"},
    "摄影机动机": {"shot", "job"},
    "人物调度": {"scene", "job", "shot"},
    "信息层次": {"scene", "shot", "job"},
    "景别变化": {"shot", "job"},
    "剪辑语义": {"shot", "job"},
    "动作连续性": {"job", "shot"},
    "节奏呼吸": {"shot", "job"},
    "时间预算": {"job"},
    "分段连续性": {"job"},
}
FILM_TYPES = ("A", "B", "C", "dialogue")
RHYTHM_ROLES = ("establish", "sustain", "observe", "emphasize", "pause")
CAPACITY_KEYS = ("performance", "action", "dialogue", "camera_move", "reaction")
HANDOFF_KEYS = ("character_state", "camera_state", "movement_direction")
# Extended continuity state (optional but, once filled, must match across Jobs).
HANDOFF_OPTIONAL_KEYS = ("knowledge_state", "prop_state", "emotional_state")
LINE_FIELDS = ("speaker", "language", "text")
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
    "dialogue_chars_per_second": 4.0,
    "min_beat_seconds": 1.5,
    "max_beat_seconds": 6.0,
    "pause_ratio_min": 0.10,
    "pause_ratio_max": 0.40,
}
MAX_EXCEPTION_SHOTS = 3          # only for a fixed-duration workflow
# Spoken-word budget: CJK counts per character, Latin/script words per second.
LATIN_WORDS_PER_SECOND = 2.5

# Script-craft signals are AI-review material, not validator warnings: silence
# length, line fragments and exposition wording are creative decisions. The
# only structural emptiness this tool flags is a Job with nothing visible at all.
SILENCE_WARN_SECONDS = 8.0    # a Job shorter than this may legitimately be a breath

# Dialogue/performance synchronization modes (v3 timeline): the declared
# relation between a performance event and its line is machine-checkable.
SYNC_MODES = ("overlap", "line_leads", "action_leads", "after_action", "speech_only")
TRACK_KEYS = ("actor_events", "performance_events", "reaction_events",
              "camera_events", "composition_events")


def _line_chars(text) -> int:
    """Speaking length of a locked line: letters and digits count, punctuation does not."""
    return sum(1 for ch in str(text or "") if ch.isalnum())

# Rhythm preference tiers are descriptive reference ranges for the AI review
# (see references/drama-scorecard.md); the validator only rejects invalid values.
VALID_RHYTHM = ("fast_conflict", "standard", "slow_mood", "auto")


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


def _evidence_kind(e: str) -> str:
    """Classify a review evidence id: shot / scene / job / unknown."""
    if "-SH" in e:
        return "shot"
    if re.match(r"^SC\d+", e):
        return "scene"
    if re.match(r"^S\d+", e):
        return "job"
    return "unknown"


def _close(a: float, b: float, tol: float) -> bool:
    return abs(a - b) <= tol


def _spoken_seconds(text: str, cps: float) -> float:
    """Estimate spoken duration: CJK per character, other scripts per word."""
    if not isinstance(text, str) or not text.strip():
        return 0.0
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    words = len(re.findall(r"[A-Za-zÀ-ž0-9']+", text))
    return cjk / cps + words / LATIN_WORDS_PER_SECOND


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


def check_timeline(jid: str, job: dict, seconds: float) -> list[str]:
    """G3/G4/G5/G7/G8 structural checks on a v3 Job timeline.

    Python only verifies what is reliably decidable: window legality, reference
    existence, declared sync-mode window relations, camera-event structure and
    trigger time relations. Whether a camera move is beautiful, a silence is
    worth it or a line is well written belongs to the AI director review.
    """
    errs: list[str] = []
    tl = job.get("timeline") or {}
    lines: dict[str, dict] = {}
    for i, ln in enumerate(job.get("lines") or []):
        if isinstance(ln, dict):
            lines[_s(ln.get("id")) or f"L{i + 1}"] = ln

    def _win(ev: dict) -> tuple[float, float] | None:
        i, o = _num(ev.get("in")), _num(ev.get("out"))
        return (i, o) if i is not None and o is not None else None

    tracks: dict[str, list] = {}
    all_ids: dict[str, tuple[str, dict]] = {}
    for key in TRACK_KEYS:
        evs = tl.get(key) or []
        if not isinstance(evs, list):
            errs.append(f"{jid}: TL-TYPE: timeline.{key} must be an array")
            evs = []
        tracks[key] = evs
        for ev in evs:
            if not isinstance(ev, dict):
                errs.append(f"{jid}: TL-EVENT: {key} entries must be objects")
                continue
            eid = _s(ev.get("id"))
            if not eid:
                errs.append(f"{jid}: TL-EVENT: {key} entry missing id")
                continue
            if eid in all_ids:
                errs.append(f"{jid}: TL-EVENT: duplicate event id {eid}")
            all_ids[eid] = (key, ev)
            w = _win(ev)
            if w is None:
                errs.append(f"{jid}: TL-WINDOW: event {eid} needs numeric in/out")
            else:
                i, o = w
                if o <= i:
                    errs.append(f"{jid}: TL-WINDOW: event {eid} window is non-increasing")
                elif i < -1e-9 or o > seconds + 1e-9:
                    errs.append(f"{jid}: TL-WINDOW: event {eid} [{i:g}, {o:g}] lies outside the "
                                f"Job (0-{seconds:g}s)")

    # G4: every reference must resolve inside the same Job.
    for key in ("performance_events", "reaction_events", "camera_events"):
        for ev in tracks[key]:
            if not isinstance(ev, dict):
                continue
            trig = _s(ev.get("trigger_event_id"))
            if trig and trig not in all_ids:
                errs.append(f"{jid}: TL-REF: {ev.get('id', '?')}: trigger_event_id {trig!r} "
                            "does not exist in this Job's timeline")
    for ev in tracks["performance_events"]:
        if isinstance(ev, dict) and _s(ev.get("line_id")) and _s(ev.get("line_id")) not in lines:
            errs.append(f"{jid}: TL-REF: {ev.get('id', '?')}: line_id {_s(ev.get('line_id'))!r} "
                        "is not a locked line of this Job")

    # G5: the declared sync relation must hold on the actual windows.
    for ev in tracks["performance_events"]:
        if not isinstance(ev, dict) or not _s(ev.get("line_id")):
            continue
        eid = _s(ev.get("id")) or "?"
        lid = _s(ev.get("line_id"))
        mode = _s(ev.get("sync_mode"))
        if mode not in SYNC_MODES:
            errs.append(f"{jid}: TL-SYNC: {eid}: sync_mode {mode!r} must be one of {SYNC_MODES}")
            continue
        ln = lines.get(lid)
        w = _win(ev)
        if ln is None or w is None:
            continue
        li, lo = _num(ln.get("in")), _num(ln.get("out"))
        if li is None or lo is None:
            errs.append(f"{jid}: TL-SYNC: {eid}: line {lid} has no in/out to sync against")
            continue
        ei, eo = w
        if mode == "overlap" and not (ei < lo and li < eo):
            errs.append(f"{jid}: TL-SYNC: {eid} declares overlap with {lid} but the windows "
                        "do not intersect")
        elif mode == "line_leads" and not (li <= ei + 1e-9):
            errs.append(f"{jid}: TL-SYNC: {eid} declares line_leads but the action starts "
                        "before the line")
        elif mode == "action_leads" and not (ei <= li + 1e-9):
            errs.append(f"{jid}: TL-SYNC: {eid} declares action_leads but the line starts "
                        "before the action")
        elif mode == "after_action" and not (eo <= li + 1e-9):
            errs.append(f"{jid}: TL-SYNC: {eid} declares after_action but the action is "
                        "still running when the line starts")
        # speech_only carries no window relation to verify.

    # G7: camera-event structure. A locked camera is a legitimate, complete
    # design - it is never penalised for not moving.
    for ev in tracks["camera_events"]:
        if not isinstance(ev, dict):
            continue
        cid = _s(ev.get("id")) or "?"
        mode = _s(ev.get("mode")) or "locked"
        if mode not in ("locked", "moving"):
            errs.append(f"{jid}: CAM-EVENT: {cid}: mode must be locked or moving")
        w = _win(ev)
        if w is None:
            errs.append(f"{jid}: CAM-EVENT: {cid} needs numeric in/out")
        if mode == "moving":
            for f in ("start_position", "path", "end_position"):
                if not _s(ev.get(f)):
                    errs.append(f"{jid}: CAM-EVENT: {cid}: a moving camera needs {f}")
            if not _s(ev.get("motivation")) and not _s(ev.get("trigger_event_id")):
                errs.append(f"{jid}: CAM-EVENT: {cid}: a camera move must cite a triggering "
                            "event or state its motivation")

    # G8: actor-camera joint traceability - the trigger must exist (checked
    # above) and must actually precede or accompany the response in time.
    for key in ("reaction_events", "camera_events"):
        for ev in tracks[key]:
            if not isinstance(ev, dict):
                continue
            trig = _s(ev.get("trigger_event_id"))
            if not trig or trig not in all_ids:
                continue
            w = _win(ev)
            tw = _win(all_ids[trig][1])
            if w and tw and tw[0] > w[1] + 1e-9:
                errs.append(f"{jid}: CAM-REF: {ev.get('id', '?')} is triggered by {trig} but the "
                            "trigger starts after the response has already ended")
    return errs


# ---------------------------------------------------------------- check

def check_plan(plan_path: Path, project_path: Path | None = None) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except Exception as ex:
        return [f"PLAN-PARSE: cannot parse {plan_path}: {ex}"], []
    if not isinstance(plan, dict) or plan.get("schema") not in KNOWN_SCHEMAS:
        return [f"PLAN-SCHEMA: \"schema\" must be one of {', '.join(KNOWN_SCHEMAS)}"], []
    plan_is_v3 = plan.get("schema") == "director-plan/v3"

    budget = budget_of(plan)
    rhythm = _s(plan.get("rhythm_preference")) or "auto"
    if rhythm not in VALID_RHYTHM:
        errs.append(f"RHYTHM: rhythm_preference {rhythm!r} must be one of {VALID_RHYTHM}")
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
    job_order: list[str] = []
    job_seconds: list[float] = []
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
            # Shot length / count / pause ratio / beat density / rhythm tier are
            # descriptive statistics, NOT quality gates: a one-take scene, dense
            # montage, long gazes and fast cutting are all legitimate designs.
            # Judging them belongs to the independent AI director review.

        # Scene statistics (beats, turns, shots, pause ratio, rhythm tier) are
        # reported for the independent AI review to interpret - the validator
        # does not judge whether a scene has "too many" beats or "too little"
        # pause. One scene can hold one core event with many action beats.

        # SD5 jobs
        scene_jobs = []
        shots_by_id = {_s(sh.get("id")): sh for sh in shots}
        for jb in sc.get("jobs") or []:
            jid = _s(jb.get("id")) or f"{sid}-JOB?"
            if jid in job_ids:
                errs.append(f"JOB-ID-DUP: {jid}")
            job_ids.add(jid)
            job_order.append(jid)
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
            job_seconds.append(seconds)

            # Legacy capacity breakdown (v1/v2): descriptive, not a gate. Real
            # performance overlaps (an actor walks while speaking while the camera
            # follows); the additive five-capacity model is retired. The physical
            # limits are speech time and Job duration, checked below and in v3
            # via the timeline.
            cap = jb.get("capacity") or {}
            parts = [_num(cap.get(k)) for k in CAPACITY_KEYS]
            cap_declared = any(p is not None for p in parts)
            if cap_declared and any(p is None or p < 0 for p in parts):
                errs.append(f"{jid}: JOB-CAPACITY: needs non-negative numbers for {', '.join(CAPACITY_KEYS)}")
            elif cap_declared and seconds and not _close(sum(parts), seconds, 0.5):
                warns.append(f"{jid}: JOB-CAPACITY-DESCRIPTOR: capacity sums to {sum(parts):g}s but the "
                             f"Job is {seconds:g}s - the breakdown is descriptive (tracks may overlap)")

            # SD5 dialogue: locked lines; in v3 the dialogue time track is the
            # single authority for when speech happens.
            lines = jb.get("lines") or []
            if not isinstance(lines, list):
                errs.append(f"{jid}: JOB-LINES: lines must be an array")
                lines = []
            spoken = 0.0
            for ln in lines:
                if not isinstance(ln, dict):
                    errs.append(f"{jid}: JOB-LINE: each line must be an object")
                    continue
                if plan_is_v3 and not _s(ln.get("id")):
                    errs.append(f"{jid}: JOB-LINE-ID: v3 lines need an id (timeline events cite it)")
                for f in LINE_FIELDS:
                    if not _s(ln.get(f)):
                        errs.append(f"{jid}: JOB-LINE: line missing {f}")
                sp = _spoken_seconds(ln.get("text", ""), budget["dialogue_chars_per_second"])
                spoken += sp
                li, lo = _num(ln.get("in")), _num(ln.get("out"))
                if li is not None and lo is not None and lo <= li:
                    errs.append(f"{jid}: JOB-LINE: line time window [in, out] is non-increasing")
                if plan_is_v3:
                    if li is None or lo is None:
                        errs.append(f"{jid}: JOB-LINE-WINDOW: v3 lines need in/out - the dialogue "
                                    "track is the single time authority")
                    else:
                        if li < -1e-9 or lo > seconds + 1e-9:
                            errs.append(f"{jid}: JOB-LINE-WINDOW: [{li:g}, {lo:g}] lies outside the "
                                        f"Job (0-{seconds:g}s)")
                        elif lo - li + 0.5 < sp:
                            errs.append(f"{jid}: JOB-LINE-WINDOW: the line needs ~{sp:g}s of speech "
                                        f"but its window is only {lo - li:g}s")
            dialogue_cap = _num(cap.get("dialogue")) or 0.0
            if not plan_is_v3:
                if lines and spoken > dialogue_cap + 0.5:
                    errs.append(f"{jid}: DIALOGUE-OVERLOAD: lines need ~{spoken:g}s but dialogue capacity "
                                f"is {dialogue_cap:g}s - cut repetition or split a Job, never speed up")
                elif dialogue_cap > 0.5 and not lines:
                    warns.append(f"{jid}: DIALOGUE-UNBUDGETED: {dialogue_cap:g}s dialogue capacity has no "
                                 "locked line - add the verbatim line or lower the dialogue budget")

            # Visible-event check (structural): a non-pause Job must plan something
            # visible - speech, action, performance, reaction or timeline events.
            # Silence itself is never a defect; whether a silence is dramatically
            # worth it is judged by the independent AI review, not here.
            shot = shots_by_id.get(refs[0]) if len(refs) == 1 else None
            shot_role = _s(shot.get("rhythm_role")) if shot else None
            perf = _num(cap.get("performance")) or 0.0
            act = _num(cap.get("action")) or 0.0
            rea = _num(cap.get("reaction")) or 0.0
            tl = jb.get("timeline") if isinstance(jb.get("timeline"), dict) else {}
            tl_events = sum(len(tl.get(k) or []) for k in TRACK_KEYS) if tl else 0
            if shot_role != "pause" and not lines and not tl_events:
                if (seconds or 0.0) >= SILENCE_WARN_SECONDS and act == 0 and perf == 0 and rea == 0:
                    warns.append(f"{jid}: RHY-EMPTY-JOB: {seconds:g}s with no dialogue, no timeline "
                                 "events and no performance/action/reaction budget - nothing visible "
                                 "is planned; name the visible event or make it a pause shot")

            # v3 timeline: windows, references, sync modes, camera structure.
            if isinstance(jb.get("timeline"), dict):
                errs += check_timeline(jid, jb, seconds)
            if plan_is_v3 and not isinstance(jb.get("timeline"), dict):
                errs.append(f"{jid}: TL-MISSING: director-plan/v3 requires a timeline on every Job")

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
                               "hin": {k: _s(hin.get(k)) for k in HANDOFF_KEYS},
                               "hout_opt": {k: _s(hout.get(k)) for k in HANDOFF_OPTIONAL_KEYS},
                               "hin_opt": {k: _s(hin.get(k)) for k in HANDOFF_OPTIONAL_KEYS}})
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
                if not any(_s(j.get("split_reason")) for j in sc.get("jobs") or []
                           if j.get("id") == jb["id"]):
                    errs.append(f"{jb['id']}: JOB-SPLIT: this shot continues in {nxt['id']} "
                                "- split_reason is empty")
                for k in HANDOFF_KEYS:
                    if jb["hout"][k] != nxt["hin"][k]:
                        errs.append(f"{nxt['id']}: HANDOFF-MISMATCH: {k} differs from "
                                    f"{jb['id']} handoff_out (a split shot must continue, not reset)")
            # Optional extended state: once carried, it must not reset or silently change.
            for k in HANDOFF_OPTIONAL_KEYS:
                if jb["hout_opt"].get(k) and nxt["hin_opt"].get(k):
                    if jb["hout_opt"][k] != nxt["hin_opt"][k]:
                        errs.append(f"{nxt['id']}: HANDOFF-MISMATCH: {k} differs from "
                                    f"{jb['id']} handoff_out")
                elif jb["hout_opt"].get(k) and not nxt["hin_opt"].get(k):
                    warns.append(f"{nxt['id']}: HANDOFF-OPTIONAL: {k} was carried out by "
                                 f"{jb['id']} but is missing on entry")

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
        note = _s(r.get("notes"))
        if not note:
            errs.append(f"REVIEW-NOTES: {item} has no notes")
        elif len(note) < 8:
            warns.append(f"REVIEW-NOTES-WEAK: {item} notes are too short to evidence the review")
        expected = REVIEW_EVIDENCE_KINDS.get(item)
        if expected and ev:
            kinds = {_evidence_kind(e) for e in ev}
            if not (kinds & expected):
                warns.append(f"REVIEW-EVIDENCE-WEAK: {item} evidence type {sorted(kinds)} "
                             f"does not match the review dimension {sorted(expected)}")

    # Foreshadow ledger (P1-7): cited ids must exist; the plant must precede the payoff.
    for fs in plan.get("foreshadows") or []:
        fid = _s(fs.get("id")) or "?"
        planted = _s(fs.get("planted"))
        payoff = _s(fs.get("payoff"))
        for role, ref in (("planted", planted), ("payoff", payoff)):
            if ref and ref not in shot_ids and ref not in scene_ids and ref not in job_ids:
                errs.append(f"FORESHADOW-UNKNOWN: {fid} {role} cites unknown id {ref}")
        if planted and payoff:
            p_idx = job_order.index(planted) if planted in job_order else -1
            o_idx = job_order.index(payoff) if payoff in job_order else -1
            if p_idx >= 0 and o_idx >= 0 and p_idx > o_idx:
                warns.append(f"FORESHADOW-ORDER: {fid} planted after its payoff; "
                              "the setup must appear before the reveal")

    # Duration packing (soft): 15s is the generation ceiling, not a target length.
    # If every Job sits at the top of the range the plan is likely over-packed;
    # length must follow the performance/action/dialogue/camera/reaction budget.
    if len(job_seconds) >= 2 and all(s >= 14.5 for s in job_seconds):
        warns.append("JOB-DURATION-PACKED: every Job runs near the 15s ceiling; length should be "
                      "derived from scene content, not topped up to 15s - split or trim where a "
                      "beat does not justify the time")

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


# ---------------------------------------------------------------- scoring

SCORE_DIMS = [
    ("D1", "戏剧因果与节拍", 20),
    ("D2", "开场钩子与结尾卡点", 15),
    ("D3", "人物目标与认知状态", 15),
    ("D4", "调度与权力关系", 12),
    ("D5", "镜头动机与删镜测试", 12),
    ("D6", "时间预算与节奏呼吸", 13),
    ("D7", "对白口型与声音分层", 8),
    ("D8", "连续性与资产锁定", 5),
]

# Hard gates: an error carrying any of these prefixes blocks shipping outright.
# G1 data integrity / G2 technical capacity / G3 timeline integrity /
# G4 event references / G5 dialogue sync / G6 shot continuity /
# G7 camera structure / G8 actor-camera joint traceability.
GATE_PREFIXES = {
    "G1": ["PLAN-SCHEMA", "KNOWLEDGE", "SCENE-EMPTY", "REVIEW-", "SCENE-ID-DUP",
           "SHOT-ID-DUP", "JOB-ID-DUP", "BEAT-", "SHOT-EMPTY", "JOB-EMPTY",
           "GRAMMAR-", "BLOCKING-", "JOB-SPAN", "SHOT-COVERAGE", "SHOT-UNCOVERED",
           "DELETE-TEST", "PROJECT", "FORESHADOW-UNKNOWN", "RULE-ID", "TL-MISSING",
           "TL-TYPE", "TL-EVENT", "RHY-EMPTY-JOB"],
    "G2": ["JOB-MULTI-SHOT", "JOB-SECONDS", "duration_capability"],
    "G3": ["TL-WINDOW", "JOB-LINE-WINDOW", "JOB-LINE-TIME", "JOB-LINE-ID"],
    "G4": ["TL-REF"],
    "G5": ["TL-SYNC", "DIALOGUE-OVERLOAD", "JOB-LINE"],
    "G6": ["HANDOFF"],
    "G7": ["CAM-EVENT"],
    "G8": ["CAM-REF"],
}


def _plan_scan(plan: dict) -> dict:
    """Light structural facts reused by the scoring deductions."""
    facts = {"beats_no_goals": 0, "movements_no_meaning": 0, "no_axis": 0,
             "lines_no_face": 0, "jobs_with_lines": 0, "handoff_knowledge": 0,
             "handoff_emotion": 0, "beats_with_hook": 0, "beats_total": 0}
    for sc in plan.get("scenes") or []:
        for b in sc.get("beats") or []:
            facts["beats_total"] += 1
            if not (b.get("goals") or {}):
                facts["beats_no_goals"] += 1
            if _s(b.get("hook")):
                facts["beats_with_hook"] += 1
        blocking = sc.get("blocking") or {}
        if not _s(blocking.get("axis")):
            facts["no_axis"] += 1
        for mv in blocking.get("movements") or []:
            if not _s(mv.get("meaning")):
                facts["movements_no_meaning"] += 1
        for jb in sc.get("jobs") or []:
            lines = jb.get("lines") or []
            if lines:
                facts["jobs_with_lines"] += 1
                if not any(ln.get("face_visible") is True for ln in lines if isinstance(ln, dict)):
                    facts["lines_no_face"] += 1
            for hf in (jb.get("handoff_in") or {}, jb.get("handoff_out") or {}):
                if _s(hf.get("knowledge_state")):
                    facts["handoff_knowledge"] += 1
                if _s(hf.get("emotional_state")):
                    facts["handoff_emotion"] += 1
    return facts


def score_plan(plan: dict, errs: list[str], warns: list[str]) -> dict:
    dims = {code: {"score": maxv, "max": maxv, "deductions": []}
            for code, _name, maxv in SCORE_DIMS}

    def deduct(code: str, pts: float, reason: str) -> None:
        d = dims[code]
        d["score"] = max(0, round(d["score"] - pts, 1))
        d["deductions"].append(reason)

    err_text = "\n".join(errs)
    warn_text = "\n".join(warns)
    f = _plan_scan(plan)

    # D1 dramatic causality & beats
    if "BEAT-MISSING" in err_text or "BEAT-FIELD" in err_text:
        deduct("D1", 4, "节拍缺事件或冲突")
    if f["beats_total"] and f["beats_no_goals"]:
        deduct("D1", 2, f"{f['beats_no_goals']} 个节拍缺各方目标")

    # D2 hook & cliffhanger
    if f["beats_total"] and not f["beats_with_hook"]:
        deduct("D2", 3, "无开场钩子标记（首拍未进入冲突/异常/关键台词）")
    if "HANDOFF-OUT" in err_text:
        deduct("D2", 4, "段尾交接状态缺失，落点未悬置")

    # D3 desire & knowledge state
    if f["beats_no_goals"]:
        deduct("D3", 3, "角色目标/动机未写明")
    if f["handoff_knowledge"] == 0:
        deduct("D3", 2, "交接未带角色认知状态（知道/误解什么）")
    if f["handoff_emotion"] == 0:
        deduct("D3", 2, "交接未带情绪状态")

    # D4 blocking & power
    if f["no_axis"]:
        deduct("D4", 2, "未建立对话轴线")
    if f["movements_no_meaning"]:
        deduct("D4", 2, "存在无含义走位")

    # D5 shot motivation & delete test
    if "SHOT-FIELD" in err_text:
        deduct("D5", 3, "镜头缺戏剧/摄影机动机或机位")
    if "DELETE-TEST" in err_text:
        deduct("D5", 3, "删镜测试未通过或无答案")

    # D6 time budget & rhythm breathing: only physical feasibility is machine-
    # judged; pause ratios, beat density and line style are creative decisions.
    if "DIALOGUE-OVERLOAD" in err_text:
        deduct("D6", 5, "台词超对白容量（赶语速）")
    if "DIALOGUE-UNBUDGETED" in warn_text:
        deduct("D6", 2, "对白容量无锁定台词（空转/虚报）")

    # D7 dialogue, lip-sync, sound layering
    if "JOB-LINE" in err_text:
        deduct("D7", 2, "台词缺说话人/语言/文本")
    if f["lines_no_face"]:
        deduct("D7", 1, "有台词 Job 未标注说话者面部是否可见")

    # D8 continuity & asset lock
    if "HANDOFF-MISMATCH" in err_text:
        deduct("D8", 2, "跨 Job 交接状态不一致（重置/漂移）")
    if "HANDOFF-OPTIONAL" in warn_text:
        deduct("D8", 1, "延伸交接状态在后续 Job 丢失")

    total = round(sum(d["score"] for d in dims.values()), 1)
    gates = {}
    for gate, prefixes in GATE_PREFIXES.items():
        gates[gate] = "pass" if not any(p in err_text for p in prefixes) else "fail"
    # Any unresolved structural error blocks - the gate list above is a report
    # of the well-known families, but nothing that fails check_plan may pass
    # scoring ("approve" on a plan with errors would be a lie).
    blocked = any(v == "fail" for v in gates.values()) or bool(errs)

    if blocked:
        verdict = "blocked"
    elif total >= 90:
        verdict = "approve"
    elif total >= 80:
        verdict = "approve_with_notes"
    elif total >= 70:
        verdict = "rework_pacing"
    else:
        verdict = "rework_beats"

    return {
        "gates": gates,
        "dimensions": {code: {"score": d["score"], "max": d["max"],
                              "name": name, "deductions": d["deductions"]}
                       for code, name, _max in SCORE_DIMS for d in [dims[code]]},
        "total": total,
        "verdict": verdict,
        "blocking": [e for e in errs],
        "warnings": warns,
    }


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


def knowledge_check(plan: dict) -> tuple[list[str], list[str]]:
    """Semantic knowledge-adaptation gate (v2 plans). This is NOT a director
    quality score and NOT a finished-film verdict - it only checks that knowledge
    decisions are traceable, compared against a baseline and mapped to shots."""
    errs, warns = [], []
    if plan.get("schema") not in ("director-plan/v2", "director-plan/v3"):
        return errs, ["knowledge-check skipped: plan schema is not director-plan/v2 or /v3"]
    decisions = plan.get("knowledge_decisions") or []
    if not decisions:
        warns.append("no knowledge_decisions; baseline-only plans are allowed (legacy_untraced)")
    index = json.loads(INDEX.read_text(encoding="utf-8")) if INDEX.is_file() else {}
    known = {r.get("id") for r in index.get("rules", [])}
    scenes = {s.get("id") for s in plan.get("scenes", [])}
    shots = {sh.get("id") for s in plan.get("scenes", []) for sh in (s.get("shots") or [])}
    beats = {b.get("id") for s in plan.get("scenes", []) for b in (s.get("beats") or [])}
    targets = shots | beats
    for d in decisions:
        did = d.get("id", "?")
        if d.get("scene_id") not in scenes:
            errs.append(f"{did}: scene_id {d.get('scene_id')!r} not in plan")
        if not d.get("dramatic_question"):
            errs.append(f"{did}: missing dramatic_question (knowledge must follow a director question)")
        if not d.get("baseline"):
            errs.append(f"{did}: missing baseline (must compare against not-using-technique)")
        cands = d.get("candidates") or []
        if len(cands) < 1:
            errs.append(f"{did}: no candidates")
        for c in cands:
            ref, fit = c.get("ref"), c.get("fit")
            if fit not in ("direct", "adapted", "inspiration_only", "rejected", "not_used", "unverified"):
                errs.append(f"{did}: unknown fit {fit!r}")
            if fit == "direct":
                if not c.get("source_file") or not c.get("source_locator"):
                    errs.append(f"{did}: direct requires source_file + source_locator")
                if ref not in known:
                    errs.append(f"{did}: direct ref {ref!r} not in rule-index")
            if ref == "none" and fit != "not_used":
                errs.append(f"{did}: baseline candidate none must be not_used")
        selected = d.get("selected") or []
        if not selected and any(c.get("fit") in ("direct", "adapted") for c in cands):
            errs.append(f"{did}: candidates marked direct/adapted but nothing selected")
        for ref in selected:
            if ref not in {c.get("ref") for c in cands if c.get("fit") in ("direct", "adapted")}:
                errs.append(f"{did}: selected {ref!r} is not a direct/adapted candidate")
        for tgt in d.get("execution_target") or []:
            if tgt not in targets:
                errs.append(f"{did}: execution_target {tgt!r} is not a Beat/Shot id in plan")
        if d.get("review_status") in ("independent_approved", "revise", "blocked") and \
           d.get("migration_status") == "legacy_untraced":
            errs.append(f"{did}: legacy_untraced decision cannot carry an independent review verdict")
    # Shot technique_refs must resolve to decisions
    for d in decisions:
        for tgt in d.get("execution_target") or []:
            pass
    for s in plan.get("scenes", []):
        for sh in (s.get("shots") or []):
            for ref in sh.get("technique_refs") or []:
                if ref not in {d.get("id") for d in decisions}:
                    errs.append(f"{sh.get('id', '?')}: technique_ref {ref!r} not in knowledge_decisions")
    return errs, warns


REVIEW10 = ["戏剧推进", "人物目标", "表演因果", "台词动作同步", "人物空间调度",
            "摄影机调度", "景别与剪辑", "信息释放", "连续性与资产", "H3 可执行性"]
_SEV_ORDER = {"critical": 3, "major": 2, "minor": 1, "optional": 0}


def review_check(report: dict, plan_path: Path | None) -> tuple[list[str], list[str]]:
    """Structural gate on a drama-review report (drama-review/v1).

    Python checks format and consistency only: kinds, item coverage, evidence
    ids, severity/verdict coherence, the NOT_RUN rule for film reviews without
    a verified video, and the independence declaration. Whether the artistic
    judgements themselves are right is exactly what Python cannot know.
    """
    errs: list[str] = []
    warns: list[str] = []
    kind = _s(report.get("kind"))
    if kind not in ("plan_review", "prompt_review", "final_film_review"):
        errs.append(f"REVIEW-KIND: kind {report.get('kind')!r} must be "
                    "plan_review/prompt_review/final_film_review")
    reviewer = report.get("reviewer") or {}
    if reviewer.get("independent_of_generator") is not True:
        errs.append("REVIEW-INDEPENDENCE: reviewer.independent_of_generator must be true - "
                    "a generating model may never certify its own output")
    if not _s(reviewer.get("call_ref")):
        warns.append("REVIEW-AUDIT: no call_ref - the independence claim cannot be audited")

    items = report.get("items") or []
    if not items:
        errs.append("REVIEW-ITEMS: the report has no items")
    if kind == "prompt_review":
        names = [_s(i.get("item")) for i in items if isinstance(i, dict)]
        for want in REVIEW10:
            if names.count(want) != 1:
                errs.append(f"REVIEW-ITEM: {want} must appear exactly once (found {names.count(want)})")

    known: set[str] = set()
    if plan_path is not None:
        try:
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            for sc in plan.get("scenes") or []:
                if _s(sc.get("id")):
                    known.add(_s(sc["id"]))
                for b in sc.get("beats") or []:
                    if _s(b.get("id")):
                        known.add(_s(b["id"]))
                for sh in sc.get("shots") or []:
                    if _s(sh.get("id")):
                        known.add(_s(sh["id"]))
                for jb in sc.get("jobs") or []:
                    if _s(jb.get("id")):
                        known.add(_s(jb["id"]))
                    tl = jb.get("timeline") or {}
                    for key in TRACK_KEYS:
                        for ev in (tl.get(key) or []):
                            if isinstance(ev, dict) and _s(ev.get("id")):
                                known.add(_s(ev["id"]))
                    for ln in jb.get("lines") or []:
                        if isinstance(ln, dict) and _s(ln.get("id")):
                            known.add(_s(ln["id"]))
        except Exception as ex:
            errs.append(f"REVIEW-PLAN: cannot read {plan_path}: {ex}")

    worst: str | None = None
    has_video = bool((report.get("target") or {}).get("videos")) and report.get("video_verified") is True
    for it in items:
        if not isinstance(it, dict):
            errs.append("REVIEW-ITEM: entries must be objects")
            continue
        name = _s(it.get("item")) or "?"
        verdict = it.get("verdict")
        if verdict not in ("PASS", "ISSUE", "NOT_APPLICABLE", "NOT_RUN"):
            errs.append(f"REVIEW-VERDICT: {name}: {verdict!r} must be PASS/ISSUE/NOT_APPLICABLE/NOT_RUN")
            continue
        if verdict == "ISSUE":
            if not _s(it.get("problem")):
                errs.append(f"REVIEW-ISSUE: {name}: an ISSUE needs a problem description")
            sev = _s(it.get("severity"))
            if sev not in _SEV_ORDER:
                errs.append(f"REVIEW-ISSUE: {name}: severity must be critical/major/minor/optional")
            elif worst is None or _SEV_ORDER[sev] > _SEV_ORDER[worst]:
                worst = sev
        if verdict == "PASS" and not (it.get("evidence") or []):
            warns.append(f"REVIEW-EVIDENCE: {name}: PASS without cited evidence")
        for e in (it.get("evidence") or []):
            if known and e not in known:
                errs.append(f"REVIEW-EVIDENCE: {name}: unknown id {e}")

    if kind == "final_film_review" and not has_video:
        if any(isinstance(i, dict) and i.get("verdict") in ("PASS", "ISSUE") for i in items):
            errs.append("REVIEW-FILM: no verified video but items claim PASS/ISSUE - a film "
                        "review without the film must be NOT_RUN")
        if report.get("verdict") not in (None, "NOT_RUN"):
            errs.append("REVIEW-FILM: verdict must be NOT_RUN without a verified video")

    v = report.get("verdict")
    if v not in ("APPROVE", "REVISE", "BLOCKED", "NOT_RUN"):
        errs.append(f"REVIEW-VERDICT: top-level verdict {v!r} must be APPROVE/REVISE/BLOCKED/NOT_RUN")
    elif kind != "final_film_review" or has_video:
        if worst == "critical" and v != "BLOCKED":
            errs.append("REVIEW-VERDICT: critical issues require BLOCKED")
        elif worst == "major" and v not in ("REVISE", "BLOCKED"):
            errs.append("REVIEW-VERDICT: major issues require REVISE or BLOCKED")
        if v == "APPROVE" and worst in ("critical", "major"):
            errs.append(f"REVIEW-VERDICT: {worst} issues exist but the verdict is APPROVE")
    return errs, warns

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

    if cmd == "knowledge-check":
        if not pos:
            print("usage: knowledge-check <director_plan.json> [--json]")
            return 2
        p = Path(pos[0])
        plan = json.loads(p.read_text(encoding="utf-8"))
        errs, warns = knowledge_check(plan)
        if "--json" in rest:
            print(json.dumps({"errors": errs, "warnings": warns,
                              "scope": "semantic knowledge traceability (not director quality, not film verdict)"},
                             ensure_ascii=False, indent=1))
        else:
            for w in warns:
                print("  WARN  " + w)
            for e in errs:
                print("  - " + e)
            print(f"KNOWLEDGE CHECK {'FAILED' if errs else 'OK'} "
                  f"({len(errs)} error(s), {len(warns)} warning(s)) - not a director quality verdict")
        return 1 if errs else 0

    if cmd == "score":
        project = opt("--project")
        if not pos:
            print("usage: score <director_plan.json> [--project project.json] [--json]")
            return 2
        p = Path(pos[0])
        errs, warns = check_plan(p, Path(project) if project else None)
        plan = json.loads(p.read_text(encoding="utf-8"))
        result = score_plan(plan, errs, warns)
        if "--json" in rest:
            print(json.dumps(result, ensure_ascii=False, indent=1))
        else:
            for g, v in result["gates"].items():
                print(f"  GATE {g}: {v}")
            for code, d in result["dimensions"].items():
                print(f"  {code} {d['name']}: {d['score']}/{d['max']}")
                for ded in d["deductions"]:
                    print(f"      - {ded}")
            print(f"  TOTAL: {result['total']}/100  verdict: {result['verdict']}")
        return 1 if result["verdict"] in ("blocked", "rework_pacing", "rework_beats") else 0

    if cmd == "review-check":
        if not pos:
            print("usage: review-check <review.json> [--plan director_plan.json] [--json]")
            return 2
        try:
            report = json.loads(Path(pos[0]).read_text(encoding="utf-8"))
        except Exception as ex:
            print(f"REVIEW-PARSE: cannot parse {pos[0]}: {ex}")
            return 1
        plan = opt("--plan")
        errs, warns = review_check(report, Path(plan) if plan else None)
        if "--json" in rest:
            print(json.dumps({"errors": errs, "warnings": warns,
                              "scope": "report structure and consistency only - not an artistic verdict"},
                             ensure_ascii=False, indent=1))
        else:
            for w in warns:
                print("  WARN  " + w)
            for e in errs:
                print("  - " + e)
            print(f"REVIEW CHECK {'FAILED' if errs else 'OK'} "
                  f"({len(errs)} error(s), {len(warns)} warning(s)) - structure only")
        return 1 if errs else 0

    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
