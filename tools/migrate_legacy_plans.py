#!/usr/bin/env python3
"""One-way migration tool: legacy director-plan v1/v2/v3 -> drama-director-plan/v2.

  python tools/migrate_legacy_plans.py migrate <legacy-plan.json> \
      --out task/drama/drama-plan.json [--report migration-report.json] [--dry-run]

Contract (spec section 18):
  - the input file is READ-ONLY, never written or moved;
  - Scene/Shot/Job IDs are preserved when they already fit the patterns, otherwise
    renamed to the pattern and the original recorded in legacy_unmapped;
  - legacy knowledge_decisions become legacy_decisions (history only, never
    auto-promoted to approved decisions);
  - legacy grammar / rhythm / budget rules stay in legacy_unmapped for human
    judgement - they do not become creative constraints;
  - event times are lifted into one Scene clock (scene_timeline); Job-local
    timelines become derived, not a second hand-written axis;
  - missing audience/story/voice/audio models become explicit needs_review
    placeholders, never fabricated facts;
  - migrated plan status is always needs_review;
  - the report lists mapped / unmapped / needs_review / dropped; dropped == 0.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SUPPORTED = {"director-plan/v1", "director-plan/v2", "director-plan/v3"}
SHOT_PAT = re.compile(r"^SC\d+-SH\d+$")
BEAT_PAT = re.compile(r"^SC\d+-BEAT-\d+$")


class Migration:
    def __init__(self) -> None:
        self.mapped_list: list[str] = []
        self.unmapped_list: list[str] = []
        self.review_list: list[str] = []
        self.dropped: list[str] = []

    def add_mapped(self, path: str) -> None:
        self.mapped_list.append(path)

    def add_unmapped(self, path: str) -> None:
        self.unmapped_list.append(path)

    def add_review(self, path: str) -> None:
        self.review_list.append(path)


def rename_to_pattern(raw: str, pattern: re.Pattern, template: str, mig: Migration,
                      where: str) -> str:
    if raw and pattern.fullmatch(str(raw)):
        return str(raw)
    new_id = template
    mig.add_unmapped(f"{where}.id -> legacy_unmapped.id_map.{raw}")
    return new_id


def _mislabeled_v2_markers(old: dict) -> list[str]:
    """Detect legacy-shaped plans wearing a drama-director-plan/v2 label.

    These are plans whose schema_version claims v2 but whose structure predates
    the v2 contract (old audience_state field names, scene-level reveal_plan,
    non-CAN evidence refs, scene-scoped SNDx-yy event ids). They migrate like
    any other legacy input instead of being rejected outright; genuine v2 plans
    (no markers) are refused - they should be schema-validated, not migrated.
    """
    markers: list[str] = []
    for sc in old.get("scenes", []) or []:
        if isinstance(sc, dict):
            if sc.get("reveal_plan"):
                markers.append(f"{sc.get('scene_id')}: scene-level reveal_plan")
            aud = sc.get("audience_state") or {}
            if isinstance(aud, dict):
                for k in ("should_not_know", "attention_focus"):
                    if k in aud:
                        markers.append(f"{sc.get('scene_id')}: audience_state.{k}")
        st = (sc or {}).get("scene_timeline") or {}
        for track in ("sound_events",):
            for ev in st.get(track, []) or []:
                eid = str(ev.get("event_id") or "")
                if eid and not eid.startswith("SND-"):
                    markers.append(f"sound event {eid}")
        for b in (sc or {}).get("beats", []) or []:
            for ref in b.get("evidence_refs", []) or []:
                if isinstance(ref, str) and not ref.startswith("CAN-"):
                    markers.append(f"beat {b.get('beat_id')}: evidence {ref}")
                    break
    return markers[:8]


def migrate_plan(old: dict, mig: Migration) -> tuple[dict, dict]:
    version = old.get("schema") or old.get("schema_version")
    if version == "drama-director-plan/v1":
        import jsonschema

        schema = Path(__file__).resolve().parents[1] / "schemas/drama-director-plan-v1.schema.json"
        try:
            jsonschema.validate(old, json.loads(schema.read_text(encoding="utf8")))
        except jsonschema.ValidationError as exc:
            raise SystemExit(f"Invalid v1 plan at {exc.json_path}: {exc.message}") from exc
        plan = copy.deepcopy(old)
        plan["status"] = "needs_review"
        return upgrade_to_v2(plan, mig), {"source_version": version}
    mislabeled: list[str] = []
    if version not in SUPPORTED:
        if version == "drama-director-plan/v2":
            mislabeled = _mislabeled_v2_markers(old)
            if not mislabeled:
                raise SystemExit(
                    "ERROR: plan is already drama-director-plan/v2 and shows no legacy "
                    "markers; validate it against schemas/drama-plan-v2.schema.json "
                    "instead of migrating.")
        else:
            raise SystemExit(f"ERROR: unsupported plan version {version!r}; "
                             f"supported: {sorted(SUPPORTED)} + mislabeled drama-director-plan/v2")

    legacy_unmapped: dict = {"source_version": version, "id_map": {}}
    if mislabeled:
        mig.add_review("schema_version claims drama-director-plan/v2 but structure is legacy "
                       f"({len(mislabeled)} markers) - label/structure mismatch: "
                       + "; ".join(mislabeled[:3]))
    legacy_decisions = old.get("knowledge_decisions", [])
    if legacy_decisions:
        mig.add_unmapped("knowledge_decisions -> legacy_decisions (history only)")

    dialogue_lines: list[dict] = []
    line_counter = 0
    scenes_out: list[dict] = []

    for si, sc in enumerate(old.get("scenes", [])):
        scene_id = str(sc.get("id") or sc.get("scene_id") or f"SC{si + 1:02d}")
        scene_loc = f"scenes[{si}]"
        scene_unmapped: dict = {}
        for f in ("title", "segment_ids", "budget_note", "grammar", "art_direction",
                  "rhythm_preference"):
            if f in sc:
                scene_unmapped[f] = sc[f]
                mig.add_unmapped(f"{scene_loc}.{f}")
        if scene_unmapped:
            legacy_unmapped.setdefault("scenes", {})[scene_id] = scene_unmapped

        # ---- beats ----
        beats_out = []
        for bi, b in enumerate(sc.get("beats", [])):
            raw_bid = str(b.get("id") or f"BEAT-{bi + 1}")
            bid = raw_bid if BEAT_PAT.fullmatch(raw_bid) else f"{scene_id}-BEAT-{bi + 1:02d}"
            if bid != raw_bid:
                legacy_unmapped["id_map"][raw_bid] = bid
            beat_unmapped = {k: v for k, v in b.items()
                             if k not in ("id", "trigger", "info_reveal", "emotional_turn",
                                          "power_shift", "event", "conflict")}
            if beat_unmapped:
                legacy_unmapped.setdefault("beats", {})[bid] = beat_unmapped
                mig.add_unmapped(f"{scene_loc}.beats.{raw_bid}: extra fields -> legacy_unmapped.beats")
            beats_out.append({
                "beat_id": bid,
                "stimulus": b.get("trigger") or b.get("event") or "needs_review",
                "visible_actions": [],  # v3 beat actions are strings, not per-character
                "audience_information": {
                    "revealed": ([b["info_reveal"]] if isinstance(b.get("info_reveal"), str) else []),
                    "withheld": [],
                    "misdirection": [],
                },
                "state_change": {
                    "character": b.get("emotional_turn", "needs_review"),
                    "power": b.get("power_shift", "needs_review"),
                },
                "confidence": "low",
            })
            mig.add_mapped(f"{scene_loc}.beats.{raw_bid} -> {bid} (placeholders need director pass)")
            mig.add_review(f"{bid}: stimulus/state_change are placeholders; v3 fields kept in legacy_unmapped")

        # ---- shots ----
        shots_out = []
        shot_id_map: dict[str, str] = {}
        for ki, sh in enumerate(sc.get("shots", [])):
            raw_sid = str(sh.get("id") or f"SH-{ki + 1}")
            sid = raw_sid if SHOT_PAT.fullmatch(raw_sid) else f"{scene_id}-SH{ki + 1:02d}"
            shot_id_map[raw_sid] = sid
            if sid != raw_sid:
                legacy_unmapped["id_map"][raw_sid] = sid
            cam_path = sh.get("camera_path")
            mode = "moving" if cam_path else "locked"
            est = sh.get("estimated_seconds") or 5.0
            cam = {"mode": mode}
            if mode == "moving":
                cam.update({"path": cam_path, "motivation": sh.get("camera_motivation", "needs_review"),
                            "final_composition": "needs_review"})
            else:
                cam.update({"locked_rationale": sh.get("camera_motivation", "needs_review")})
            keep = {k: v for k, v in sh.items()
                    if k in ("audience_purpose", "sound_relation", "technique_refs",
                             "cut_in_reason", "cut_out_reason")}
            shot_unmapped = {k: v for k, v in sh.items()
                             if k not in keep and k != "id"}
            if shot_unmapped:
                legacy_unmapped.setdefault("shots", {})[sid] = shot_unmapped
                mig.add_unmapped(f"{scene_loc}.shots.{raw_sid}: extra fields -> legacy_unmapped.shots")
            shot_obj = {
                "shot_id": sid,
                "audience_purpose": sh.get("audience_purpose") or sh.get("dramatic_motivation") or "needs_review",
                "pov": {"type": "objective", "owner_character_id": None,
                        "reason": "needs_review: migrated from legacy plan"},
                "composition": {"shot_size": sh.get("size") or "needs_review",
                                "frame_subjects": ["needs_review"]},
                "camera_design": cam,
                "cut_in_reason": sh.get("cut_in_reason") or "needs_review",
                "cut_out_reason": sh.get("cut_out_reason") or "needs_review",
                "duration_estimate": {"min": est, "target": est, "max": est},
                "reference_ids": [],
                "technique_refs": keep.get("technique_refs", []),
            }
            if sh.get("sound_relation"):
                shot_obj["sound_relation"] = sh["sound_relation"]
            shots_out.append(shot_obj)
            mig.add_mapped(f"{scene_loc}.shots.{raw_sid} -> {sid}")
            mig.add_review(f"{sid}: composition/pov/duration are placeholders; rule_ids are legacy only")

        # ---- jobs ----
        jobs_out = []
        for ji, jb in enumerate(sc.get("jobs", [])):
            jid = str(jb.get("id") or f"S{ji + 1:02d}")
            raw_shot = jb.get("shot_id") or (jb.get("shot_ids") or [None])[0]
            sid_out = shot_id_map.get(str(raw_shot), str(raw_shot) if raw_shot else None)
            extra_shots = [s for s in (jb.get("shot_ids") or []) if str(s) != str(raw_shot)]
            if extra_shots:
                legacy_unmapped.setdefault("multi_shot_jobs", {})[jid] = extra_shots
                mig.add_unmapped(f"{scene_loc}.jobs.{jid}: multi-shot job; extra shots kept in legacy_unmapped")

            tl = jb.get("timeline", {}) or {}
            new_tl = {"actor_events": [], "performance_events": [], "dialogue_events": [],
                      "reaction_events": [], "camera_events": [], "composition_events": []}
            ev_unmapped: dict = {}
            dia = 0
            for track, target in (("actor_events", "actor_events"),
                                  ("performance_events", "performance_events"),
                                  ("reaction_events", "reaction_events"),
                                  ("camera_events", "camera_events"),
                                  ("composition_events", "composition_events")):
                for ev in tl.get(track, []):
                    new_ev: dict = {}
                    for k, v in ev.items():
                        if k == "id":
                            new_ev["event_id"] = v
                        elif k in ("start", "end", "character_id", "action", "visible_behavior",
                                   "behavior", "mode", "trigger_ref", "trigger_time", "path",
                                   "speed_profile", "motivation", "shot_size", "focus",
                                   "locked_rationale", "stimulus_ref"):
                            new_ev[k] = v
                        else:
                            ev_unmapped.setdefault(new_ev.get("event_id", track), {})[k] = v
                    new_ev.setdefault("event_id", f"{track}-{len(new_tl[target]) + 1}")
                    if target == "camera_events" and new_ev.get("mode") == "moving":
                        for f in ("start_position", "end_position", "final_composition"):
                            new_ev.setdefault(f, "needs_review")
                    new_tl[target].append(new_ev)
                    mig.add_mapped(f"{jid}.timeline.{track} -> {target}")
            # v3 dialogue lives in job.lines (single text authority) -> v1 lines + events
            for li, ln in enumerate(jb.get("lines", [])):
                line_counter += 1
                lid = f"LINE-{line_counter:03d}"
                dialogue_lines.append({
                    "line_id": lid,
                    "character_id": ln.get("speaker", "needs_review"),
                    "text": ln.get("text", ""),
                    "source_ref": f"legacy {version} job {jid} line {ln.get('id', li)}",
                })
                new_tl["dialogue_events"].append({
                    "event_id": f"DIA-{jid}-{li + 1:02d}",
                    "start": ln.get("in", 0), "end": ln.get("out", 0),
                    "line_id": lid, "character_id": ln.get("speaker", "needs_review"),
                })
                mig.add_mapped(f"{jid}.lines[{li}] -> dialogue_lines.{lid} (text verbatim)")
            if ev_unmapped:
                legacy_unmapped.setdefault("events", {})[jid] = ev_unmapped

            # handoff: v3 handoff is descriptive strings; v1 is structured -> placeholder
            def handoff_from_legacy(h: dict | None, where: str) -> dict:
                if not h:
                    return {}
                legacy_unmapped.setdefault("handoffs", {})[where] = h
                mig.add_unmapped(f"{where}: v3 descriptive handoff -> legacy_unmapped.handoffs")
                return {"characters": [{"character_id": "needs_review", "position": "needs_review"}],
                        "props": [], "camera": {}, "world": {}}

            jobs_out.append({
                "job_id": jid,
                "shot_id": sid_out,
                "duration_seconds": jb.get("seconds") or 0,
                "h3_mode": "needs_review",
                "timeline": new_tl,
                "handoff_in": handoff_from_legacy(jb.get("handoff_in"), f"{jid}.handoff_in"),
                "handoff_out": handoff_from_legacy(jb.get("handoff_out"), f"{jid}.handoff_out"),
                "reference_ids": [],
                "acceptance": ["needs_review: re-state acceptance under the new plan"],
            })
            mig.add_review(f"{jid}: h3_mode/acceptance/handoff are placeholders")

        scenes_out.append({
            "scene_id": scene_id,
            "source_segment_refs": sc.get("segment_ids", []),
            "dramatic_change": "needs_review",
            "starting_state": {}, "ending_state": {},
            "audience_state": {"knows": [], "suspects": [], "does_not_know": [],
                                "attention_target": "needs_review"},
            "beats": beats_out, "blocking": {}, "shots": shots_out, "jobs": jobs_out,
        })
        mig.add_review(f"{scene_id}: audience_state/dramatic_change are needs_review placeholders")

    if not scenes_out:
        mig.dropped.append("scenes: legacy plan has no scenes")

    plan_out = {
        "schema_version": "drama-director-plan/v2",
        "plan_id": "DRP-MIGRATED-" + datetime.now().strftime("%Y%m%d%H%M%S"),
        "project_id": "needs_review",
        "plan_version": 1,
        "status": "needs_review",
        "source_refs": [],
        "contract_ref": "task/common/user-contract.json",
        "canon_ref": "task/common/canon.json",
        "reference_registry_ref": "task/common/reference-registry.json",
        "asset_registry_ref": "task/common/asset-registry.json",
        "directorial_thesis": {
            "audience_experience": "needs_review: legacy plan predates the directorial thesis",
            "dramatic_focus": "needs_review",
            "visual_principle": "needs_review",
        },
        "story_model": {"central_conflict": "needs_review", "causal_chain": [],
                         "character_states": []},
        "scenes": scenes_out,
        "dialogue_lines": dialogue_lines,
        "decision_refs": [],
        "review_refs": [],
        "input_hashes": {},
        "legacy_unmapped": legacy_unmapped,
        "legacy_decisions": legacy_decisions,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    return plan_out, {"source_version": version}


def upgrade_to_v2(plan: dict, mig: Migration) -> dict:
    """Lift the migrated v1 plan onto the v2 contract without inventing content.

    Structural only: one Scene clock assembled from the old Job-local tracks,
    shot_refs, integer 4-600s Jobs, one voice registry entry per speaker and a
    placeholder audio direction the director must fill. Everything placed here
    as `needs_review` is reported, not silently accepted.
    """
    plan["schema_version"] = "drama-director-plan/v2"
    tracks = ("actor_events", "performance_events", "dialogue_events", "reaction_events",
              "camera_events", "composition_events")

    voices: dict[str, str] = {}
    for line in plan.get("dialogue_lines", []):
        cid = str(line.get("character_id") or "needs_review")
        line.setdefault("vocal_mode", "on_screen_dialogue")
        line.setdefault("face_visible", True)
        line.setdefault("delivery", {"emotion": "needs_review", "intensity": "medium",
                                     "pace": "measured", "breath": "controlled"})
        if cid not in voices:
            vid = f"VOICE-{len(voices) + 1:03d}"
            voices[cid] = vid
            plan.setdefault("voice_profiles", []).append({
                "voice_id": vid, "character_id": cid, "language": line.get("language") or "Chinese",
                "voice_description": "needs_review: voice identity, timbre and pace must be declared",
                "pitch": "medium", "speaking_rate": "measured",
            })
        line["voice_profile_id"] = voices[cid]
    plan.setdefault("voice_profiles", [])
    if voices:
        mig.add_review("dialogue_lines: vocal_mode/face_visible/delivery and voice_profiles are "
                       "placeholders - the director must declare how each line is performed")

    for scene in plan.get("scenes", []):
        scene_tl = {t: [] for t in tracks}
        scene_tl["sound_events"] = []
        offset = 0.0
        for job in scene.get("jobs", []):
            raw = float(job.get("duration_seconds") or 0)
            dur = max(4, min(600, int(round(raw)))) if raw else 4
            if abs(dur - raw) > 0.01:
                mig.add_review(f"{job.get('job_id')}: duration {raw} clamped to {dur}s "
                               "(check the selected workflow duration limit)")
            job["duration_seconds"] = dur
            job["scene_time_range"] = [round(offset, 3), round(offset + dur, 3)]
            job["shot_refs"] = [job["shot_id"]] if job.get("shot_id") else []
            for t in tracks:
                for ev in (job.get("timeline") or {}).get(t) or []:
                    e = dict(ev)
                    e["start"] = round(float(ev.get("start", 0)) + offset, 3)
                    e["end"] = round(float(ev.get("end", 0)) + offset, 3)
                    scene_tl[t].append(e)
            job.pop("timeline", None)
            offset += dur
        scene["scene_timeline"] = scene_tl
        scene["audio_direction"] = {
            "ambience_beds": [], "diegetic_music": [], "non_diegetic_score": {},
            "acoustic_space": "needs_review: room acoustics and off-screen sound direction",
            "mix_hierarchy": "needs_review: dialogue must sit in front of ambience and score",
            "silence_policy": "needs_review",
        }
        mig.add_review(f"{scene.get('scene_id')}: audio_direction and sound_events are empty - "
                       "sound design has to be written by the director")

        starts: dict[str, tuple[float, float]] = {}
        for job in scene.get("jobs", []):
            for sid in job["shot_refs"]:
                rng = job["scene_time_range"]
                lo, hi = starts.get(sid, (rng[0], rng[1]))
                starts[sid] = (min(lo, rng[0]), max(hi, rng[1]))
        for shot in scene.get("shots", []):
            rng = starts.get(shot.get("shot_id"))
            if rng:
                shot["scene_start"], shot["scene_end"] = rng
    return plan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("migrate", help="migrate a legacy plan (read-only input)")
    p.add_argument("input", help="legacy director-plan v1/v2/v3 JSON")
    p.add_argument("--out", required=True, help="output v2 plan path (must differ from input)")
    p.add_argument("--report", default=None, help="write the migration report JSON here")
    p.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    args = parser.parse_args(argv)

    in_path = Path(args.input).resolve()
    out_path = Path(args.out).resolve()
    if in_path == out_path:
        print("ERROR: --out must differ from the input (input is read-only)", file=sys.stderr)
        return 2
    try:
        old = json.loads(in_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot read input: {exc}", file=sys.stderr)
        return 1
    if out_path.exists():
        print(f"ERROR: refusing to overwrite existing file {out_path}", file=sys.stderr)
        return 1

    mig = Migration()
    plan, info = migrate_plan(old, mig)
    plan["input_hashes"] = {"legacy_plan": hashlib.sha256(in_path.read_bytes()).hexdigest()}
    report = {
        "schema": "drama-plan-migration-report/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "input": str(in_path),
        "input_sha256": plan["input_hashes"]["legacy_plan"],
        "output": str(out_path),
        "source_version": info["source_version"],
        "target_version": "drama-director-plan/v2",
        "counts": {"mapped": len(mig.mapped_list), "unmapped": len(mig.unmapped_list),
                    "needs_review": len(mig.review_list), "dropped": len(mig.dropped)},
        "mapped": mig.mapped_list, "unmapped": mig.unmapped_list,
        "needs_review": mig.review_list, "dropped": mig.dropped,
        "note": "migrated plan status=needs_review; it must pass a fresh director review "
                "before any approval. Legacy approve is NOT carried over.",
    }

    if args.dry_run:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    if mig.dropped:
        print("ERROR: migration produced dropped fields - refusing to write "
              "(spec requires dropped == 0):", file=sys.stderr)
        for d in mig.dropped:
            print(f"  dropped: {d}", file=sys.stderr)
        return 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8")
    print(json.dumps(report["counts"], ensure_ascii=False))
    print(f"migrated {info['source_version']} -> drama-director-plan/v2: {out_path}")
    print("status=needs_review - a fresh director review is required before approval")
    return 0


if __name__ == "__main__":
    sys.exit(main())
