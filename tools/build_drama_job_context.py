#!/usr/bin/env python3
"""Compile the minimal sufficient generation context for drama Jobs.

  python tools/build_drama_job_context.py <drama-plan.json> --job S01 \
      [--project <creative_project.json>] [--out <path>] [--no-capability-gate]
  python tools/build_drama_job_context.py <drama-plan.json> --all-jobs
      # every Job in one call -> task/generation/contexts/<JOB>.json

The context carries ONLY what the current shot needs plus the cross-shot
continuity state - never the whole project's characters or research material:

  - user hard constraints and creative freedom (from the user contract)
  - the scene(s)/beats the job's shot draws on
  - characters/assets actually in frame, with their asset/reference ids
  - the Job's event tracks, sliced from the Scene's authoritative scene_timeline
    and shifted to Job-local seconds (seven tracks, sound_events included)
  - the sound contract: voice profiles of everyone who speaks or is in frame,
    the Scene's audio direction, and the audio handoff in/out
  - handoff in/out
  - H3 mode allowance: mode + duration limit read from the plan/job
    (max_duration comes only from a verified registry record, when found)
  - the job's acceptance criteria
  - sha256 of plan / contract / canon / reference registry / asset registry

Capability status and user approval are recorded as facts in the context and
printed once; this tool never blocks on them (REVIEW_POLICY.md: the user's
confirmation is the only gate).

Exit codes: 0 = compiled, 1 = job not found or plan unreadable, 2 = usage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path


def sha256_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def resolve(root: Path, rel: str | None) -> Path | None:
    if not rel:
        return None
    p = Path(rel)
    return p if p.is_absolute() else root / p


def _read_json_or_none(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _capability(root: Path, mode, engine) -> dict:
    """Look up video.h3.<mode> in the capability registry. Returns a factual record:
    status is verified / <declared status> / unregistered. Never a gate."""
    cap_id = f"video.h3.{str(mode).lower()}" if mode else None
    caps = (_read_json_or_none(root / "task/common/capability-registry.json") or {}).get("capabilities")
    records = ([dict(v, capability_id=k) for k, v in caps.items() if isinstance(v, dict)]
               if isinstance(caps, dict) else [c for c in (caps or []) if isinstance(c, dict)])
    hit = None
    for rec in records:
        if cap_id and rec.get("capability_id") == cap_id:
            provider = str(rec.get("provider", "")).lower()
            if not engine or not provider or provider == str(engine).lower():
                hit = rec
                break
    if hit is None:
        return {"required_capability_id": cap_id, "provider": engine, "status": "unregistered",
                "max_duration_seconds": None}
    verified = hit.get("status") == "verified"
    return {"required_capability_id": cap_id, "provider": engine,
            "status": str(hit.get("status") or "unregistered"),
            "max_duration_seconds": hit.get("limits", {}).get("max_duration_seconds") if verified else None}


def _approval(root: Path, plan_path: Path) -> str:
    """confirmed / stale / none, from task/approval.json {artifact, sha256}."""
    doc = _read_json_or_none(root / "task/approval.json")
    if not isinstance(doc, dict):
        return "none"
    artifact = Path(str(doc.get("artifact") or "").replace("\\", "/")).name
    if artifact == plan_path.name and doc.get("sha256") == sha256_file(plan_path):
        return "confirmed"
    return "stale"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("plan", help="path to drama-plan.json")
    parser.add_argument("--job", default=None, help="job_id to compile, e.g. S01")
    parser.add_argument("--all-jobs", action="store_true",
                        help="compile every Job in one call into task/generation/contexts/<JOB>.json")
    parser.add_argument("--project", default=None, help="creative_project.json for extra registration")
    parser.add_argument("--out", default=None, help="output path (default: stdout; with --all-jobs: "
                                                    "task/generation/contexts/<JOB>.json)")
    args = parser.parse_args(argv)
    if not args.job and not args.all_jobs:
        parser.error("pass --job <JOB> or --all-jobs")
    if args.all_jobs and args.out:
        parser.error("--all-jobs writes one file per Job; do not pass --out")

    if args.all_jobs:
        plan_path = Path(args.plan).resolve()
        try:
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"ERROR: cannot read plan: {exc}", file=sys.stderr)
            return 1
        job_ids = [j.get("job_id") for sc in plan.get("scenes", []) for j in sc.get("jobs", [])]
        if not job_ids:
            print("ERROR: plan has no jobs", file=sys.stderr)
            return 1
        ctx_dir = plan_path.parent.parent.parent / "task/generation/contexts"
        extra = ["--project", args.project] if args.project else []
        results = {jid: main([str(plan_path), "--job", jid, "--out", str(ctx_dir / f"{jid}.json"), *extra])
                   for jid in job_ids}
        failed = {j: rc for j, rc in results.items() if rc != 0}
        print(f"COMPILE-JOBS {'FAIL' if failed else 'OK'}: {len(results) - len(failed)}/{len(results)} "
              f"contexts -> {ctx_dir}" + (f"; failed: {failed}" if failed else ""))
        return 1 if failed else 0

    plan_path = Path(args.plan).resolve()
    root = plan_path.parent.parent.parent  # <root>/task/drama/plan.json -> <root>
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot read plan: {exc}", file=sys.stderr)
        return 1

    scene = job = shot = None
    for sc in plan.get("scenes", []):
        for j in sc.get("jobs", []):
            if j.get("job_id") == args.job:
                scene, job = sc, j
                break
        if job:
            break
    if job is None:
        print(f"ERROR: job {args.job!r} not found in plan", file=sys.stderr)
        return 1
    # v2: a Job may carry several real shots (shot_refs); v1/migrated plans carry shot_id.
    # Keep the director's shot_refs order - it is the playback order inside the Job.
    shot_ids = _job_shot_ids(job)
    shots = _job_shots(scene, shot_ids)
    shot = shots[0] if shots else None

    # One clock per Scene. The Job-local timeline is derived by slicing the Scene
    # timeline, never maintained as a second hand-written axis.
    start, end, window_source = _job_scene_window(scene, job)
    dur = float(job.get("duration_seconds") or 0)
    timeline, timeline_source, timeline_conflicts = _job_timeline(scene, job, start, end)
    if timeline_source == "job_local" and _scene_timeline(scene):
        print(f"NOTE {args.job}: scene_timeline exists but this Job still carries a hand-written "
              "timeline; the Job copy is used (migrate to scene-only events)", file=sys.stderr)
    if timeline_conflicts:
        print(f"NOTE {args.job}: timeline split detected between scene_timeline and job.timeline: "
              f"{', '.join(timeline_conflicts[:4])}", file=sys.stderr)

    # characters/assets actually in frame (union of shot composition, timeline, handoffs)
    frame_chars: list[str] = []
    for ev in [e for t in ("actor_events", "performance_events", "dialogue_events", "reaction_events")
               for e in timeline.get(t, [])]:
        cid = ev.get("character_id")
        if cid and cid not in frame_chars:
            frame_chars.append(cid)
    for c in (job.get("handoff_in", {}).get("characters", [])
              + job.get("handoff_out", {}).get("characters", [])):
        cid = c.get("character_id")
        if cid and cid not in frame_chars:
            frame_chars.append(cid)
    for sh in shots:
        for cid in (sh.get("composition") or {}).get("frame_subjects", []):
            if cid not in frame_chars:
                frame_chars.append(cid)

    # character states from the story model, only for characters in frame
    states = [cs for cs in plan.get("story_model", {}).get("character_states", [])
              if cs.get("character_id") in frame_chars]

    # canonical dialogue lines used by this job; text stays in one place only.
    # A line that began before this Job's window is NOT re-sent in full: two
    # independent H3 generations would both speak the same sentence.
    dialogue_events = timeline.get("dialogue_events", [])
    entering_ids = {e.get("line_id") for e in dialogue_events if e.get("enters_mid_event")}
    line_ids = {e.get("line_id") for e in dialogue_events if e.get("line_id")} - entering_ids
    lines = [ln for ln in plan.get("dialogue_lines", []) if ln.get("line_id") in line_ids]
    continuing = [{"line_id": ln.get("line_id"), "character_id": ln.get("character_id"),
                   "voice_profile_id": ln.get("voice_profile_id"),
                   "rule": "本句在上一 Job 已开始；不要在这里从头重说，按导演接缝处理"}
                  for ln in plan.get("dialogue_lines", []) if ln.get("line_id") in entering_ids]

    # voice identity crosses Jobs; (S1)/(S2) are per-prompt speaker ids
    voice_ids = {ln.get("voice_profile_id") for ln in lines if ln.get("voice_profile_id")}
    voice_ids |= {c.get("voice_profile_id") for c in continuing if c.get("voice_profile_id")}
    voice_profiles = [v for v in plan.get("voice_profiles", [])
                      if v.get("voice_id") in voice_ids
                      or (not voice_ids and v.get("character_id") in frame_chars)]

    # H3 capability: derived from the STRUCTURED h3_mode only (video.h3.<mode>).
    # Status and duration limit are facts copied from the registry; nothing here decides
    # whether the Job may be generated.
    mode = job.get("h3_mode")
    context_doc = _read_json_or_none(root / "task/creative_context.json") or {}
    project_doc = _read_json_or_none(root / "project.json") or {}
    engine = ((context_doc.get("execution") or {}).get("engine") or project_doc.get("engine")
              or (args.project and (_read_json_or_none(Path(args.project)) or {}).get("engine")))
    capability = _capability(root, mode, engine)
    approval = _approval(root, plan_path)
    print(f"NOTE {args.job}: capability {capability['required_capability_id']} "
          f"status={capability['status']} provider={engine}; plan approval={approval} "
          "(facts for the director and the user, not a gate)", file=sys.stderr)

    # beats overlapping this job's window on the SCENE clock. Beat time_hint is
    # scene-local, so a job-local [0, dur] comparison silently picks the wrong beat
    # for every job after the first. Prefer an explicit job.scene_time_range; fall
    # back to the sum of previous job durations and mark the context as legacy.
    beat_refs = job.get("beat_refs")
    beats = []
    for b in scene.get("beats", []):
        if isinstance(beat_refs, list) and beat_refs:
            if b.get("beat_id") in beat_refs:
                beats.append(b)
            continue
        th = b.get("time_hint") or {}
        if not th or (th.get("start", 0) < end and th.get("end", end) > start):
            beats.append(b)

    # referenced assets in frame (props etc.)
    asset_refs: list[str] = []
    for src in ([scene.get("location_asset_id")]
                + [p.get("asset_id") for p in scene.get("blocking", {}).get("prop_states", [])]
                + [p.get("asset_id") for p in job.get("handoff_in", {}).get("props", [])]
                + [p.get("asset_id") for p in job.get("handoff_out", {}).get("props", [])]):
        if src and src not in asset_refs:
            asset_refs.append(src)

    input_hashes = {}
    for key, rel in (("plan", str(plan_path)), ("contract", plan.get("contract_ref")),
                     ("canon", plan.get("canon_ref")),
                     ("reference_registry", plan.get("reference_registry_ref")),
                     ("asset_registry", plan.get("asset_registry_ref"))):
        p = Path(rel) if key == "plan" else resolve(root, rel)
        if p and p.is_file():
            input_hashes[key] = sha256_file(p)

    contract = _contract(root, plan)
    context = {
        "schema_version": "drama-job-context/v1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "plan_ref": str(plan_path),
        "plan_id": plan.get("plan_id"),
        "plan_status": plan.get("status"),
        "plan_version": plan.get("plan_version"),
        "job_id": job.get("job_id"),
        "shot_refs": shot_ids,
        "shot_id": job.get("shot_id") or (shot_ids[0] if shot_ids else None),
        "scene_id": scene.get("scene_id"),
        "duration_seconds": dur,
        "job_scene_time_range": {"start": start, "end": end, "source": window_source},
        "timeline_source": timeline_source,
        "timeline_conflicts": timeline_conflicts,
        "beat_refs": beat_refs if isinstance(beat_refs, list) else [],
        "h3_mode": mode,
        "h3_limits": {"max_duration_seconds": capability["max_duration_seconds"]},
        "capability": capability,
        "plan_approval": approval,
        "user_contract": {
            "hard_constraints": [
                c if isinstance(c, dict) else {"kind": "hard", "text": str(c)}
                for c in contract.get("constraints", [])
                if not isinstance(c, dict) or c.get("kind") == "hard"
            ],
            "creative_freedom": contract.get("creative_freedom", []),
        },
        "directorial_thesis": plan.get("directorial_thesis", {}),
        "scene_dramatic_change": scene.get("dramatic_change"),
        "audience_state": scene.get("audience_state", {}),
        "characters_in_frame": frame_chars,
        "character_states": states,
        "assets_in_frame": asset_refs,
        "beats": beats,
        "shot_design": shot,
        "shot_designs": shots,
        "timeline": timeline,
        "timebase": {
            "job_local_seconds": ["timeline", "sound_events", "dialogue_events"],
            "scene_seconds": ["job_scene_time_range", "beats", "shot_designs",
                              "shot_design.scene_start", "shot_design.scene_end", "audio_direction"],
            "note": "timeline/声音事件是 Job 本地 [0, duration)；beats、shot_designs、"
                    "job_scene_time_range、audio_direction 保持 Scene 时钟，不换算。",
        },
        "sound_events": timeline.get("sound_events", []),
        "audio_direction": scene.get("audio_direction", {}),
        "dialogue_lines": lines,
        "dialogue_lines_continuing": continuing,
        "voice_profiles": voice_profiles,
        "audio_handoff_in": (job.get("handoff_in") or {}).get("audio", {}),
        "audio_handoff_out": (job.get("handoff_out") or {}).get("audio", {}),
        "handoff_in": job.get("handoff_in", {}),
        "handoff_out": job.get("handoff_out", {}),
        "acceptance": job.get("acceptance", []),
        "input_hashes": input_hashes,
    }

    payload = json.dumps(context, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload, encoding="utf-8")
        print(f"compiled job {args.job} -> {out_path} ({len(payload)} bytes)")
    else:
        print(payload, end="")
    return 0


TRACKS = ("actor_events", "performance_events", "dialogue_events", "reaction_events",
          "camera_events", "composition_events", "sound_events")


def _job_shot_ids(job: dict) -> list[str]:
    """Real shots carried by one generation. v2 writes shot_refs; v1 wrote shot_id."""
    refs = job.get("shot_refs")
    if isinstance(refs, list) and refs:
        return [str(x) for x in refs]
    sid = job.get("shot_id")
    return [str(sid)] if sid else []


def _scene_timeline(scene: dict) -> dict | None:
    tl = scene.get("scene_timeline")
    return tl if isinstance(tl, dict) else None


def _slice_events(events, start: float, end: float) -> list[dict]:
    """Events overlapping [start, end) on the Scene clock -> Job-local [0, dur)."""
    out: list[dict] = []
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        s, e = ev.get("start"), ev.get("end")
        if not isinstance(s, (int, float)) or not isinstance(e, (int, float)):
            continue
        if e <= start or s >= end:
            continue
        item = dict(ev)
        item["scene_start"] = round(float(s), 3)
        item["scene_end"] = round(float(e), 3)
        item["start"] = round(max(float(s), start) - start, 3)
        item["end"] = round(min(float(e), end) - start, 3)
        # The event exists on both sides of the cut. `enters_mid_event` says it began
        # before this Job, so the Job must not speak/perform it again in full.
        item["carries_across_cut"] = float(s) < start - 1e-6 or float(e) > end + 1e-6
        item["enters_mid_event"] = float(s) < start - 1e-6
        if item["end"] <= 0:
            continue
        out.append(item)
    out.sort(key=lambda x: (x["start"], x["end"], str(x.get("event_id", ""))))
    return out


def _timeline_diff(sliced: dict, job_timeline: dict | None, offset: float) -> list[str]:
    """Compare the derived slice with a hand-written Job timeline (migration aid)."""
    if not isinstance(job_timeline, dict):
        return []
    diffs: list[str] = []
    for track in TRACKS:
        written = {e.get("event_id"): e for e in (job_timeline.get(track) or [])
                   if isinstance(e, dict) and e.get("event_id")}
        for ev in sliced.get(track, []):
            other = written.get(ev.get("event_id"))
            if not other:
                continue
            for key in ("start", "end"):
                a, b = float(ev[key]), float(other.get(key, 0)) + offset
                if abs(a - b) > 0.05:
                    diffs.append(f"{track}.{ev['event_id']}.{key} {a:.2f}!={b:.2f}")
    return diffs


def _job_timeline(scene: dict, job: dict, start: float, end: float) -> tuple[dict, str, list[str]]:
    """Return (timeline, source, conflicts).

    scene_timeline present -> slice it (the authoritative path). Otherwise the
    hand-written Job timeline is used and the context says so honestly.
    """
    st = _scene_timeline(scene)
    if st is not None:
        sliced = {t: _slice_events(st.get(t), start, end) for t in TRACKS}
        return sliced, "scene", _timeline_diff(sliced, job.get("timeline"), start)
    written = job.get("timeline") if isinstance(job.get("timeline"), dict) else {}
    return {t: list(written.get(t) or []) for t in TRACKS}, "job_local", []


def _job_shots(scene: dict, shot_ids: list[str]) -> list[dict]:
    """Shots in the director's playback order (shot_refs), not scene list order."""
    by_id = {sh.get("shot_id"): sh for sh in scene.get("shots", [])}
    return [by_id[sid] for sid in shot_ids if sid in by_id]


def _job_scene_window(scene: dict, job: dict) -> tuple[float, float, str]:
    """Return the job's [start, end) on the scene clock and where it came from.

    Declared `scene_time_range` wins. Legacy plans without it are derived from the
    sum of preceding job durations, but the context says so instead of pretending
    the value was verified.
    """
    dur = float(job.get("duration_seconds") or 0)
    rng = job.get("scene_time_range")
    if (isinstance(rng, list) and len(rng) == 2
            and all(isinstance(v, (int, float)) and v >= 0 for v in rng)
            and rng[0] < rng[1]):
        return float(rng[0]), float(rng[1]), "declared"
    offset = 0.0
    for other in scene.get("jobs", []):
        if other is job:
            break
        offset += float(other.get("duration_seconds") or 0)
    return offset, offset + dur, "legacy_derived"


def _contract(root: Path, plan: dict) -> dict:
    p = resolve(root, plan.get("contract_ref"))
    if p and p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return {}


if __name__ == "__main__":
    sys.exit(main())

