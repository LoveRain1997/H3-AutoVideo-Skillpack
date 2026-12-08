#!/usr/bin/env python3
"""Validator for the AI-native drama director plan (drama-director-plan/v1).

  python tools/validate_drama_director_plan.py check <drama-plan.json> \
      [--root <project root>] [--json]

Checks (per spec section 5.10):
  1. structure/enums (schema draft-07 conformance is asserted in tests)
  2. ID uniqueness: scene / beat / shot / job / event / line
  3. reference completeness: canon / asset / reference / line / beat / shot / job
  4. timeline windows: [start, end) within job duration
  5. camera trigger: event exists, movement does not start before the trigger
     (anticipatory requires an explicit reason), locked vs moving field contracts
  6. handoff: consecutive jobs in a scene must hand off; semantic key mismatch
     is reported for reviewer confirmation
  7. approval: approved requires reviews + input hashes; stale contract hash blocks

Error families: E_SCHEMA_* / E_REF_* / E_TIME_* / E_AUTH_* / E_APPROVAL_* (blocking),
W_CAMERA_* (structural completeness of a moving/locked camera), N_* (facts for the reviewer:
handoff diffs, empty beats, missing docs). Exit 0 = pass, 1 = errors, 2 = usage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = "drama-director-plan/v1"
TRACKS = ["actor_events", "performance_events", "dialogue_events",
          "reaction_events", "camera_events", "composition_events"]
H3_MODES = ("T2VA", "I2VA", "FL2VA", "L2VA", "Ref2VA")


class Report:
    def __init__(self) -> None:
        self.errors: list[dict] = []
        self.warnings: list[dict] = []
        self.notes: list[dict] = []

    def error(self, code: str, path: str, message: str) -> None:
        self.errors.append({"code": code, "path": path, "message": message})

    def warn(self, code: str, path: str, message: str) -> None:
        self.warnings.append({"code": code, "path": path, "message": message})

    def note(self, code: str, path: str, message: str) -> None:
        """A fact the reviewer should read. Not a defect, not a deduction."""
        self.notes.append({"code": code, "path": path, "message": message})


def load(path: Path, report: Report, where: str):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        report.note("N_AUTH_DOC_ABSENT", where, f"authority doc not found, checks skipped: {path}")
    except json.JSONDecodeError as exc:
        report.error("E_SCHEMA_JSON", where, f"{path}: invalid JSON ({exc})")
    return None



ID_LIKE = re.compile(r"^(AST|LOC|PROP|CHR)-")


def collect_asset_ids(reg: dict, report: "Report") -> tuple[set[str], dict[str, str]]:
    """Read both registry shapes: canonical assets[] and grouped characters/locations/props.

    Returns (all_ids, {location_id: location_id}). A registry that yields no ids is a
    blocking error: silently skipping every asset check is how LOC-A-YARD used to pass.
    """
    ids: set[str] = set()
    locs: dict[str, str] = {}
    if isinstance(reg.get("assets"), list):
        for a in reg["assets"]:
            aid = a.get("asset_id")
            if not isinstance(aid, str) or not aid:
                continue
            ids.add(aid)
            if a.get("kind") in ("location", "scene", "place"):
                locs[aid] = aid
        return ids, locs
    for group, kind in (("characters", "character"), ("locations", "location"), ("props", "prop")):
        for a in reg.get(group) or []:
            if not isinstance(a, dict):
                continue
            aid = a.get("asset_id")
            if not isinstance(aid, str) or not aid:
                continue
            ids.add(aid)
            if kind == "location" or a.get("kind") in ("location", "scene", "place"):
                locs[aid] = aid
    if not ids:
        report.error("E_ASSET_REGISTRY_SHAPE", "asset_registry_ref",
                     "registry parsed to zero asset ids; expected assets[] or "
                     "characters/locations/props arrays (asset checks cannot be skipped)")
    return ids, locs

def collect_events(job: dict) -> list[dict]:
    out = []
    for track in TRACKS:
        out.extend(job.get("timeline", {}).get(track, []))
    return out


def check_plan(plan: dict, report: Report, root: Path) -> None:
    if plan.get("schema_version") != SCHEMA_VERSION:
        report.error("E_SCHEMA_VERSION", "schema_version",
                     f"expected {SCHEMA_VERSION!r}, got {plan.get('schema_version')!r}")
    for f in ("plan_id", "project_id"):
        if not isinstance(plan.get(f), str) or not plan[f].strip():
            report.error("E_SCHEMA_REQUIRED", f, f"{f} must be a non-empty string")
    if not isinstance(plan.get("plan_version"), int) or plan["plan_version"] < 1:
        report.error("E_SCHEMA_REQUIRED", "plan_version", "must be an integer >= 1")
    thesis = plan.get("directorial_thesis", {})
    for f in ("audience_experience", "dramatic_focus", "visual_principle"):
        if not isinstance(thesis.get(f), str) or not thesis[f].strip():
            report.error("E_SCHEMA_REQUIRED", f"directorial_thesis.{f}",
                         "director's thesis must state what the audience experiences")

    # ---- ID uniqueness (global across the plan) ----
    line_ids = {ln.get("line_id") for ln in plan.get("dialogue_lines", [])}
    seen_line: set[str] = set()
    for i, ln in enumerate(plan.get("dialogue_lines", [])):
        loc = f"dialogue_lines[{i}]"
        lid = ln.get("line_id")
        if lid in seen_line:
            report.error("E_ID_DUPLICATE", loc, f"duplicate line_id {lid!r}")
        seen_line.add(lid)
        if not isinstance(ln.get("text"), str) or not ln["text"].strip():
            report.error("E_SCHEMA_REQUIRED", f"{loc}.text", "line text must be non-empty")

    seen_scene: set[str] = set()
    all_shots: dict[str, str] = {}
    all_jobs: dict[str, str] = {}
    all_beats: set[str] = set()
    canon_ids: set[str] = set()
    ref_ids: set[str] = set()
    asset_ids: set[str] = set()

    # ---- authority docs (optional; skip related checks when absent) ----
    def authority_doc(ref_key: str):
        rel = plan.get(ref_key)
        if not isinstance(rel, str) or not rel.strip():
            return None
        p = Path(rel)
        if p.is_absolute():
            return load(p, report, ref_key)
        return load(root / rel, report, ref_key)

    canon = authority_doc("canon_ref")
    if isinstance(canon, dict):
        canon_ids = {e.get("canon_id") for e in canon.get("entries", []) if e.get("canon_id")}
    refs = authority_doc("reference_registry_ref")
    if isinstance(refs, dict):
        ref_ids = {r.get("reference_id") for r in refs.get("references", []) if r.get("reference_id")}
    assets = authority_doc("asset_registry_ref")
    location_ids: dict[str, str] = {}
    if isinstance(assets, dict):
        asset_ids, location_ids = collect_asset_ids(assets, report)
        if not asset_ids:
            asset_ids = set()

    def need_canon(ids: list | None, loc: str, kind: str) -> None:
        for j, cid in enumerate(ids or []):
            if canon_ids and cid not in canon_ids:
                report.error("E_REF_UNRESOLVED", f"{loc}[{j}]", f"{kind} cites unknown canon_id {cid!r}")

    def need_ref(ids: list | None, loc: str) -> None:
        for j, rid in enumerate(ids or []):
            if ref_ids and rid not in ref_ids:
                report.error("E_REF_UNRESOLVED", f"{loc}[{j}]", f"unknown reference_id {rid!r}")

    def resolve_id(aid: str) -> str | None:
        """Exact match first; then suffix alias so PROP-A-BREAD resolves to AST-A-BREAD and
        gets a warning instead of a fake pass. Returns the canonical id or None."""
        if aid in asset_ids:
            return aid
        token = aid.split("-", 1)[1] if "-" in aid else aid
        for known in asset_ids:
            if known.split("-", 1)[1:] and known.split("-", 1)[1] == token:
                return known
        return None

    def need_asset(aid, loc: str) -> None:
        if isinstance(aid, dict):
            aid = aid.get("asset_id") or aid.get("prop_id") or aid.get("id")
        if not isinstance(aid, str) or not aid.strip():
            report.error("E_SCHEMA_REQUIRED", loc,
                         "asset reference must carry asset_id / prop_id (got "
                         f"{type(aid).__name__}: {aid!r})")
            return
        hit = resolve_id(aid)
        if hit is None and asset_ids:
            report.error("E_REF_UNRESOLVED", loc, f"unknown asset_id {aid!r}")
        elif hit and hit != aid:
            report.warn("W_ASSET_ID_ALIAS", loc,
                        f"{aid!r} resolves only by suffix to registry id {hit!r}; "
                        "the plan should cite the registry id verbatim")

    def need_space(space, scene_aid, loc: str) -> None:
        """blocking.space_id used to be unvalidated: LOC-A-YARD passed while the registry
        only knows AST-A-*. Any id-shaped value must resolve; free-form names are notes."""
        if not isinstance(space, str) or not space.strip():
            return
        if not ID_LIKE.match(space):
            report.note("N_SPACE_FREEFORM", loc,
                        f"space_id {space!r} is not id-shaped; register it as a location asset to make it checkable")
            return
        hit = resolve_id(space)
        if location_ids and hit is None:
            report.error("E_SPACE_NOT_REGISTERED", loc,
                         f"space_id {space!r} is not a registered location asset "
                         f"(known: {', '.join(sorted(location_ids)) or 'none'})")
        elif hit != space:
            report.warn("W_SPACE_ID_ALIAS", loc,
                        f"space_id {space!r} resolves only by suffix to {hit!r}; cite the registry id")
        canonical_scene = resolve_id(scene_aid) if isinstance(scene_aid, str) else None
        if hit and canonical_scene and hit != canonical_scene:
            report.warn("W_SPACE_SCENE_MISMATCH", loc,
                        f"blocking space {space} differs from scene location {scene_aid}; "
                        "state why in axis_definition")

    for i, scene in enumerate(plan.get("scenes", [])):
        loc = f"scenes[{i}]"
        sid = scene.get("scene_id")
        if sid in seen_scene:
            report.error("E_ID_DUPLICATE", loc, f"duplicate scene_id {sid!r}")
        seen_scene.add(sid)
        if not isinstance(scene.get("dramatic_change"), str) or not scene["dramatic_change"].strip():
            report.error("E_SCHEMA_REQUIRED", f"{loc}.dramatic_change",
                         "a scene must state the concrete change it completes")
        need_asset(scene.get("location_asset_id"), f"{loc}.location_asset_id")
        need_space((scene.get("blocking") or {}).get("space_id"),
                   scene.get("location_asset_id"), f"{loc}.blocking.space_id")

        aud = scene.get("audience_state", {})
        if not aud.get("attention_target"):
            report.error("E_SCHEMA_REQUIRED", f"{loc}.audience_state.attention_target",
                         "audience_state must declare where attention should be")

        # 画面美术是提示词层的唯一基调来源：缺项的 scene 会让每一镜各自发明打光
        art = scene.get("art_direction") or {}
        for channel in ("lighting", "color", "depth", "texture", "mood"):
            if not str(art.get(channel) or "").strip():
                report.error("E_ART_MISSING", f"{loc}.art_direction.{channel}",
                             f"scene {sid} must declare art channel {channel!r} "
                             "(lighting/color/depth/texture/mood) before any prompt is written")

        scene_beats = set()
        for k, beat in enumerate(scene.get("beats", [])):
            bloc = f"{loc}.beats[{k}]"
            bid = beat.get("beat_id")
            if bid in all_beats:
                report.error("E_ID_DUPLICATE", bloc, f"duplicate beat_id {bid!r}")
            all_beats.add(bid)
            scene_beats.add(bid)
            for dr in beat.get("dialogue_refs", []):
                if dr not in seen_line:
                    report.error("E_REF_UNRESOLVED", f"{bloc}.dialogue_refs", f"unknown line_id {dr!r}")
            need_canon(beat.get("evidence_refs"), f"{bloc}.evidence_refs", "beat")
            if not beat.get("visible_actions") and not beat.get("dialogue_refs"):
                report.note("N_BEAT_NOT_VISIBLE", bloc,
                            f"beat {bid} has neither visible actions nor dialogue; verify it is realizable on screen")

        blocking = scene.get("blocking", {})
        for k, mv in enumerate(blocking.get("movements", [])):
            mloc = f"{loc}.blocking.movements[{k}]"
            if mv.get("trigger_beat") not in scene_beats:
                report.error("E_REF_UNRESOLVED", mloc,
                             f"movement {mv.get('movement_id')} triggers on unknown beat {mv.get('trigger_beat')!r}")
            if not mv.get("purpose"):
                report.error("E_SCHEMA_REQUIRED", f"{mloc}.purpose",
                             "every movement needs a scene-specific purpose (no 'approach = intimacy' defaults)")
        for k, ps in enumerate(blocking.get("prop_states", [])):
            need_asset(ps.get("asset_id"), f"{loc}.blocking.prop_states[{k}].asset_id")

        scene_shots: set[str] = set()
        for k, shot in enumerate(scene.get("shots", [])):
            sloc = f"{loc}.shots[{k}]"
            shid = shot.get("shot_id")
            if shid in all_shots:
                report.error("E_ID_DUPLICATE", sloc, f"duplicate shot_id {shid!r}")
            all_shots[shid] = sid
            scene_shots.add(shid)
            if not str(shid).startswith(str(sid)):
                report.error("E_SCHEMA_ID", sloc, f"shot {shid} does not belong to scene {sid}")
            need_ref(shot.get("reference_ids"), f"{sloc}.reference_ids")
            de = shot.get("duration_estimate", {})
            if not (0 < de.get("min", 0) <= de.get("target", 0) <= de.get("max", 0)):
                report.error("E_SCHEMA_DURATION", f"{sloc}.duration_estimate",
                             "duration_estimate must satisfy 0 < min <= target <= max")
            cd = shot.get("camera_design", {})
            if cd.get("mode") == "moving":
                for f in ("path", "motivation", "final_composition"):
                    if not cd.get(f):
                        report.warn("W_CAMERA_INCOMPLETE", f"{sloc}.camera_design",
                                    f"moving camera missing {f!r}")
                if cd.get("trigger", {}).get("relation") == "anticipatory" \
                        and not cd["trigger"].get("anticipation_reason"):
                    report.warn("W_CAMERA_ANTICIPATORY", f"{sloc}.camera_design.trigger",
                                "anticipatory movement without a stated audience purpose")
            elif cd.get("mode") == "locked" and cd.get("path"):
                report.warn("W_CAMERA_LOCKED_PATH", f"{sloc}.camera_design",
                            "locked camera must not declare a path")

        scene_jobs: list[dict] = []
        scene_offset = 0.0
        for k, job in enumerate(scene.get("jobs", [])):
            jloc = f"{loc}.jobs[{k}]"
            jid = job.get("job_id")
            if jid in all_jobs:
                report.error("E_ID_DUPLICATE", jloc, f"duplicate job_id {jid!r}")
            all_jobs[jid] = sid
            scene_jobs.append(job)
            if job.get("shot_id") not in scene_shots:
                report.error("E_REF_UNRESOLVED", f"{jloc}.shot_id",
                             f"job {jid} cites shot {job.get('shot_id')!r} not in scene {sid}")
            need_ref(job.get("reference_ids"), f"{jloc}.reference_ids")
            if not job.get("acceptance"):
                report.error("E_SCHEMA_REQUIRED", f"{jloc}.acceptance",
                             f"job {jid} needs verifiable acceptance criteria")

            # 模式必须显式声明：它决定提示词字段族，缺省时下游只能猜
            mode = str(job.get("h3_mode") or "").strip()
            if not mode:
                report.error("E_H3_MODE_MISSING", f"{jloc}.h3_mode",
                             f"job {jid} must declare h3_mode ({' / '.join(H3_MODES)})")
            elif mode not in H3_MODES:
                report.error("E_H3_MODE_UNKNOWN", f"{jloc}.h3_mode",
                             f"job {jid} h3_mode {mode!r} is not one of {' / '.join(H3_MODES)}")

            # 交接不能是空壳：四个语义键全空等于没有交接，提示词只能自己编开头结尾
            for key in ("handoff_in", "handoff_out"):
                h = job.get(key) or {}
                if not any(h.get(f) for f in ("characters", "props", "camera", "world")):
                    report.error("E_HANDOFF_EMPTY_SHELL", f"{jloc}.{key}",
                                 f"job {jid} {key} carries no state; fill characters/props/camera/world")
                if not str(h.get("prompt_anchor") or "").strip():
                    report.error("E_HANDOFF_ANCHOR", f"{jloc}.{key}.prompt_anchor",
                                 f"job {jid} {key} needs an English prompt_anchor the body repeats verbatim")

            dur = job.get("duration_seconds", 0)
            rng = job.get("scene_time_range")
            if rng is None:
                report.note("N_LEGACY_TIMEBASE", f"{jloc}.scene_time_range",
                            f"job {jid} has no explicit scene_time_range; legacy compilers will derive it "
                            "from job order and may select the wrong Beat")
                scene_offset += dur if isinstance(dur, (int, float)) else 0.0
            elif (not isinstance(rng, list) or len(rng) != 2
                  or not all(isinstance(v, (int, float)) and v >= 0 for v in rng)
                  or not rng[0] < rng[1]):
                report.error("E_TIMEBASE_FORM", f"{jloc}.scene_time_range",
                             f"scene_time_range must be [start, end) with 0 <= start < end, got {rng!r}")
            else:
                start, end = float(rng[0]), float(rng[1])
                if isinstance(dur, (int, float)) and abs((end - start) - dur) > 0.05:
                    report.error("E_TIMEBASE_DURATION", f"{jloc}.scene_time_range",
                                 f"range length {end - start:g}s must equal duration_seconds {dur:g}s")
                if start < scene_offset - 0.05:
                    report.error("E_TIMEBASE_OVERLAP", f"{jloc}.scene_time_range",
                                 f"job starts at {start:g}s but the previous job ends at {scene_offset:g}s")
                elif start > scene_offset + 0.05:
                    report.note("N_TIMEBASE_GAP", f"{jloc}.scene_time_range",
                                f"{scene_offset:g}–{start:g}s is unassigned inside the scene")
                scene_offset = max(scene_offset, end)

            beat_refs = job.get("beat_refs")
            if beat_refs is not None:
                if not isinstance(beat_refs, list) or not beat_refs:
                    report.error("E_BEAT_REFS", f"{jloc}.beat_refs", "beat_refs must be a non-empty list when present")
                else:
                    for j, bref in enumerate(beat_refs):
                        if bref not in scene_beats:
                            report.error("E_REF_UNRESOLVED", f"{jloc}.beat_refs[{j}]",
                                         f"unknown beat {bref!r} in scene {sid}")
            seen_ev: set[str] = set()
            for track in TRACKS:
                for m, ev in enumerate(job.get("timeline", {}).get(track, [])):
                    eloc = f"{jloc}.timeline.{track}[{m}]"
                    eid = ev.get("event_id")
                    if eid in seen_ev:
                        report.error("E_ID_DUPLICATE", eloc, f"duplicate event_id {eid!r}")
                    seen_ev.add(eid)
                    s, e = ev.get("start"), ev.get("end")
                    if not isinstance(s, (int, float)) or not isinstance(e, (int, float)) \
                            or s < 0 or e <= s:
                        report.error("E_TIME_WINDOW", eloc, f"invalid window [{s}, {e})")
                    elif e > dur:
                        report.error("E_TIME_BEYOND_JOB", eloc,
                                     f"event end {e} exceeds job duration {dur}")
                    if track == "dialogue_events":
                        lid = ev.get("line_id")
                        auth_line = next((ln for ln in plan["dialogue_lines"]
                                          if ln["line_id"] == lid), None)
                        if lid not in seen_line:
                            report.error("E_REF_UNRESOLVED", eloc, f"unknown line_id {lid!r}")
                        else:
                            if isinstance(ev.get("character_id"), str) and auth_line \
                                    and ev["character_id"] != auth_line.get("character_id"):
                                report.error("E_DIALOGUE_SPEAKER_MISMATCH", eloc,
                                             f"event speaker {ev['character_id']!r} != line owner "
                                             f"{auth_line.get('character_id')!r} for {lid}")
                            if isinstance(ev.get("text"), str) and ev["text"]:
                                auth = auth_line.get("text") if auth_line else None
                                if auth is not None and ev["text"] != auth:
                                    report.error("E_AUTH_LINE_TEXT_CONFLICT", eloc,
                                                 f"event text differs from the single authority line {lid}")
                        # 台词密度（字/秒）不由脚本判定：说得多快、值不值得说，是评审的判断。
                    if track in ("performance_events", "reaction_events") and ev.get("trigger_ref") \
                            and ev["trigger_ref"] not in seen_ev and ev["trigger_ref"] not in all_beats:
                        report.error("E_REF_UNRESOLVED", eloc,
                                     f"trigger_ref {ev['trigger_ref']!r} not found in job events or beats")
                    if track == "camera_events":
                        if ev.get("mode") == "moving":
                            for f in ("start_position", "path", "end_position", "motivation", "final_composition"):
                                if not ev.get(f):
                                    report.warn("W_CAMERA_INCOMPLETE", eloc, f"moving camera missing {f!r}")
                            tref = ev.get("trigger_ref")
                            if tref and tref not in seen_ev and tref not in all_beats:
                                report.error("E_REF_UNRESOLVED", eloc,
                                             f"camera trigger_ref {tref!r} not found in job events or beats")
                            tt = ev.get("trigger_time")
                            if isinstance(s, (int, float)) and isinstance(tt, (int, float)):
                                if s < tt and ev.get("trigger_relation") != "anticipatory":
                                    report.error("E_TIME_CAMERA_BEFORE_TRIGGER", eloc,
                                                 f"camera starts at {s} before trigger at {tt}; "
                                                 "use trigger_relation=anticipatory with a reason")
                                if s < tt and ev.get("trigger_relation") == "anticipatory" \
                                        and not ev.get("anticipation_reason"):
                                    report.warn("W_CAMERA_ANTICIPATORY", eloc,
                                                "anticipatory movement without a stated reason")
                        elif ev.get("mode") == "locked":
                            if ev.get("path"):
                                report.warn("W_CAMERA_LOCKED_PATH", eloc, "locked camera must not declare a path")
                            if not ev.get("locked_rationale"):
                                report.warn("W_CAMERA_INCOMPLETE", eloc,
                                            "locked camera needs a locked_rationale stating what the audience sees")

        # ---- handoff between consecutive jobs in this scene ----
        for a, b in zip(scene_jobs, scene_jobs[1:]):
            out, inn = a.get("handoff_out") or {}, b.get("handoff_in") or {}
            if not out:
                report.error("E_HANDOFF_MISSING", f"{a.get('job_id')}.handoff_out",
                             f"job {a.get('job_id')} hands over to {b.get('job_id')} with an empty handoff_out")
                continue
            if not inn:
                report.error("E_HANDOFF_MISSING", f"{b.get('job_id')}.handoff_in",
                             f"job {b.get('job_id')} receives from {a.get('job_id')} with an empty handoff_in")
                continue
            ao = str(out.get("prompt_anchor") or "").strip()
            ai = str(inn.get("prompt_anchor") or "").strip()
            if ao and ai and ao != ai:
                report.error("E_HANDOFF_ANCHOR_MISMATCH", f"{b.get('job_id')}.handoff_in.prompt_anchor",
                             f"{a.get('job_id')}.handoff_out.prompt_anchor {ao!r} != {b.get('job_id')} "
                             f"handoff_in.prompt_anchor {ai!r}; the cut must repeat one state")
            out_chars = {c.get("character_id"): c for c in out.get("characters", [])}
            in_chars = {c.get("character_id"): c for c in inn.get("characters", [])}
            if out_chars.keys() != in_chars.keys():
                report.note("N_HANDOFF_DIFF", f"{b.get('job_id')}.handoff_in.characters",
                            f"character set differs from {a.get('job_id')} handoff_out: "
                            f"{sorted(out_chars)} -> {sorted(in_chars)}")
            for cid in out_chars.keys() & in_chars.keys():
                for field in ("position", "orientation", "pose", "gaze", "motion"):
                    a_val = out_chars[cid].get(field)
                    b_val = in_chars[cid].get(field)
                    if a_val != b_val:
                        report.note("N_HANDOFF_DIFF", f"{b.get('job_id')}.handoff_in.characters",
                                    f"{cid} {field} differs across handoff: {a_val!r} -> {b_val!r}")
            out_props = {p.get("asset_id"): p for p in out.get("props", [])}
            in_props = {p.get("asset_id"): p for p in inn.get("props", [])}
            for aid in out_props.keys() & in_props.keys():
                for field in ("state", "holder", "location"):
                    a_val = out_props[aid].get(field)
                    b_val = in_props[aid].get(field)
                    if a_val != b_val:
                        report.note("N_HANDOFF_DIFF", f"{b.get('job_id')}.handoff_in.props",
                                    f"prop {aid} {field} differs across handoff: {a_val!r} -> {b_val!r}")
            out_cam = out.get("camera") or {}
            in_cam = inn.get("camera") or {}
            for field in ("position", "orientation", "movement"):
                if out_cam.get(field) != in_cam.get(field):
                    report.note("N_HANDOFF_DIFF", f"{b.get('job_id')}.handoff_in.camera",
                                f"camera {field} differs across handoff: "
                                f"{out_cam.get(field)!r} -> {in_cam.get(field)!r}")
            out_world = out.get("world") or {}
            in_world = inn.get("world") or {}
            if out_world.get("location_asset_id") != in_world.get("location_asset_id"):
                report.note("N_HANDOFF_DIFF", f"{b.get('job_id')}.handoff_in.world",
                            "world location changes across handoff; declare it as a boundary, not a silent cut")
            for p in inn.get("props", []):
                need_asset(p.get("asset_id"), f"{b.get('job_id')}.handoff_in.props")

    # ---- approval gate ----
    if plan.get("status") == "approved":
        if not plan.get("review_refs"):
            report.error("E_APPROVAL_NO_REVIEW", "review_refs",
                         "a plan cannot be approved without review references")
        hashes = plan.get("input_hashes") or {}
        if not hashes:
            report.error("E_APPROVAL_NO_INPUT_HASHES", "input_hashes",
                         "approved plans must record input hashes")
        else:
            contract_rel = plan.get("contract_ref")
            recorded = hashes.get("contract")
            if contract_rel and recorded:
                contract_path = Path(contract_rel)
                contract_path = contract_path if contract_path.is_absolute() else root / contract_path
                if contract_path.is_file():
                    actual = hashlib.sha256(contract_path.read_bytes()).hexdigest()
                    if actual != recorded:
                        report.error("E_AUTH_STALE_CONTRACT", "input_hashes.contract",
                                     "user contract changed after this plan was compiled; re-review required")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("check", help="validate a drama director plan")
    p.add_argument("plan", help="path to drama-plan.json")
    p.add_argument("--root", default=None,
                   help="project root for resolving *_ref paths (default: two levels above the plan file)")
    p.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    plan_path = Path(args.plan).resolve()
    root = Path(args.root).resolve() if args.root else plan_path.parent.parent.parent
    report = Report()
    plan = load(plan_path, report, "plan")
    if isinstance(plan, dict):
        check_plan(plan, report, root)

    if args.as_json:
        out = {
            "status": "PASS" if not report.errors else "FAIL",
            "errors": report.errors,
            "warnings": report.warnings,
            "notes": report.notes,
            "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for e in report.errors:
            print(f"ERROR  {e['code']:<32} {e['path']}: {e['message']}")
        for w in report.warnings:
            print(f"WARN   {w['code']:<32} {w['path']}: {w['message']}")
        for n in report.notes:
            print(f"NOTE   {n['code']:<32} {n['path']}: {n['message']}")
        if not report.errors:
            print("OK - drama director plan valid"
                  + (f" ({len(report.warnings)} warning(s), {len(report.notes)} note(s))"
                     if report.warnings or report.notes else ""))
    return 0 if not report.errors else 1


if __name__ == "__main__":
    sys.exit(main())
