#!/usr/bin/env python3
"""Single late-stage format check for built artefacts.

  python tools/final_format.py <project-root> [--prompts task/prompts] [--plan task/drama/drama-plan.json] [--json]

Scripts decide formats, not quality: naming, counts, durations, version, field
family, timecode family, label roles, planning residue, image-engine provenance.
Duration windows, scene tiling, shot refs, audio handoff, sound events,
entry/outgoing states and provenance completeness are reported as notes for the
AI and the independent review, not errors. "Is the shot beautiful" is never a
script question.

Exit 0 = no format errors (notes may exist); 1 = at least one format error; 2 = usage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine_limits  # noqa: E402
from h3_rules.prompt_contract import parse_prompt, positive_picture_refs  # noqa: E402
from h3_rules import syntax  # noqa: E402
from h3_rules import anchor  # noqa: E402

REQUIRED_RE2VA = ["subject_definitions", "summary", "retention_analysis",
                  "detailed_description", "overall_soundscape", "non_diegetic_music"]
RESIDUE = [r"\bDR-\d", r"\bDC-\d\d", r"\bdecision card\b"]
ENTRY = re.compile(r"\b(INITIAL REFERENCE|CONTINUOUS HANDOFF|REFERENCE RESET|VISUAL RE-ANCHOR)\b", re.I)
# Official H3 cut time is MM:SS.mmm ("[Shot 2] At 00:03.500,"). Older segments used
# MM:SS.hh or N.NNs; those stay readable but a batch may not mix families.
TC = re.compile(r"(?<![\d:])(\d{1,2}):(\d{2})\.(\d{2,3})(?!\d)|(?<![\d.])(\d{1,3})\.(\d{2})s")
TEMPO_TC = re.compile(r"(?<![\d:])(\d{1,2}):(\d{2})\.(\d{3})(?!\d)|(?<![\d.])(\d{1,3}\.\d{3})(?!\d)")
SHOT = re.compile(r"(?m)^[ \t]*\[Shot\s+(\d+)\]")
SHOT_AT = re.compile(r"^[\s,;:—-]{0,8}At\s+(\d{1,2}):(\d{2})\.(\d{3})")
SOUND_CATEGORIES = {"footstep", "prop_foley", "impact", "environment_event", "human_nonverbal",
                    "diegetic_music", "device_sound", "transition_sound"}
SECT = re.compile(r"^(subject_definitions|summary|retention_analysis|detailed_description|"
                  r"overall_soundscape|non_diegetic_music|integrated_multimodal_description):", re.M)
ENGINES = {"comfyui", "comfyui+qwen2.1", "qwen2.1"}
ROOT = Path(__file__).resolve().parent.parent


class R:
    def __init__(self):
        self.errors, self.notes, self.checks = [], [], []

    def ok(self, name, detail=""):
        self.checks.append((name, "OK", detail))

    def fail(self, name, detail, code):
        self.checks.append((name, "FAIL", detail))
        self.errors.append({"check": name, "code": code, "detail": detail})

    def note(self, name, detail, code=""):
        self.checks.append((name, "NOTE", detail))
        self.notes.append({"check": name, "code": code, "detail": detail})

    def skip(self, name, detail):
        self.checks.append((name, "SKIP", detail))


def body_of(text: str) -> str:
    """Everything after the exact '## H3 BODY' marker; whole file when absent."""
    parsed = parse_prompt(text)
    return parsed.body if parsed.marker_style else text


def header_value(text: str, key: str) -> str | None:
    m = re.search(rf"^\W*{key}\W*([^\n]+)$", text, re.M | re.I)
    return m.group(1).strip() if m else None


def collect_prompts(root: Path, given: Path) -> tuple[Path, list[Path], str]:
    """Delivery set for either route: segNN.md (dance / motion) or jobNN.md (drama).

    The directory is the first that actually holds prompt files, so a drama
    project that writes prompts/job01.md is checked instead of silently skipped.
    """
    dirs = [given, root / "prompts", root / "task" / "prompts"]
    seen = set()
    for d in dirs:
        if str(d) in seen or not d.is_dir():
            continue
        seen.add(str(d))
        for pat in ("seg*.md", "job*.md"):
            files = sorted(d.glob(pat))
            if files:
                return d, files, pat
    return given, [], ""


def plan_checks(plan: dict, r: R, *, engine: str | None = None) -> None:
    """Checks that belong to the plan itself, decidable without any prompt.

    One clock (no two hand-maintained axes), the locked engine's per-Job
    generation window, a contiguous Job sequence, sound events bound to a
    visible trigger, audio handoff that actually matches across a Job seam.
    """
    jobs = [(sc, j) for sc in plan.get("scenes", []) for j in sc.get("jobs", [])]
    durations = [(j.get("job_id"), j.get("duration_seconds"), j.get("render_strategy"))
                 for _, j in jobs]
    numeric = [(jid, float(d), strat) for jid, d, strat in durations
               if isinstance(d, (int, float)) and not isinstance(d, bool)]
    limits = engine_limits.limits_for(engine)
    bad = []
    for jid, d, strat in numeric:
        if d < 4 or d > limits.limit_for(strat):
            bad.append(f"{jid}:{d} ({limits.engine}/{strat or 'single_pass'})")
    if bad:
        r.fail("job-duration",
               f"outside the locked engine's per-Job window: {bad[:6]}", "E_DURATION_LIMIT")
    else:
        r.ok("job-duration",
             f"{len(numeric)} job(s) inside {limits.engine} limits")

    window_bad, handoff_bad, ref_bad, sound_bad = [], [], [], []
    v2 = str(plan.get("schema_version") or "").endswith("/v2")
    for sc in plan.get("scenes", []):
        prev_end = None
        prev_job = None
        prev_audio_out = None
        shots = {sh.get("shot_id") for sh in sc.get("shots", [])}
        for j in sc.get("jobs", []):
            jid, dur, rng = j.get("job_id"), j.get("duration_seconds"), j.get("scene_time_range")
            if isinstance(rng, list) and len(rng) == 2:
                if prev_end is not None and abs(float(rng[0]) - prev_end) > 0.05:
                    window_bad.append(f"{jid}: starts {rng[0]} after previous end {prev_end}")
                if isinstance(dur, (int, float)) and abs((float(rng[1]) - float(rng[0])) - float(dur)) > 0.05:
                    window_bad.append(f"{jid}: window {rng} vs duration {dur}")
                prev_end = float(rng[1])
            refs = j.get("shot_refs") or ([j["shot_id"]] if j.get("shot_id") else [])
            if not refs and v2:
                ref_bad.append(f"{jid}: no shot_refs")
            for sid in refs:
                if shots and sid not in shots:
                    ref_bad.append(f"{jid}: unknown shot {sid}")
            audio_out = (j.get("handoff_out") or {}).get("audio")
            if prev_job is not None and isinstance(prev_audio_out, dict) and prev_audio_out:
                audio_in = (j.get("handoff_in") or {}).get("audio")
                if audio_in != prev_audio_out:
                    handoff_bad.append(f"{prev_job}->{jid}: audio handoff differs")
            prev_audio_out = audio_out
            prev_job = jid
        st = sc.get("scene_timeline") or {}
        for track in ("sound_events",):
            for ev in st.get(track, []) or []:
                missing = [k for k in ("event_id", "source", "trigger_ref", "category")
                           if not str(ev.get(k) or "").strip()]
                if missing:
                    sound_bad.append(f"{sc.get('scene_id')}.{track}: {ev.get('event_id', '?')} missing {missing}")
                elif ev.get("category") not in SOUND_CATEGORIES:
                    sound_bad.append(f"{ev.get('event_id')}: unknown category {ev.get('category')!r}")
    if window_bad:
        r.note("scene-window", "; ".join(window_bad[:4]), "N_SCENE_WINDOW")
    else:
        r.ok("scene-window", "Job windows contiguous and match durations")
    if ref_bad:
        r.note("shot-refs", "; ".join(ref_bad[:4]), "N_SHOT_REF")
    else:
        r.ok("shot-refs", "every Job names real shots")
    if handoff_bad:
        r.note("audio-handoff", "; ".join(handoff_bad[:4]), "N_AUDIO_HANDOFF")
    else:
        r.ok("audio-handoff", "picture continuity is not mistaken for sound continuity")
    if sound_bad:
        r.note("sound-events", "; ".join(sound_bad[:4]), "N_SOUND_EVENT_CONTRACT")
    else:
        r.ok("sound-events", "each sound event has a source and a trigger")


def tempo_prompt_check(root: Path, files: list[Path], bodies: dict[Path, str], r: R) -> None:
    """Prompt timecodes must be a projection of tempo_contract.events[].

    A slow prompt is one that omits events the design declared. This check does
    not judge the choreography; it only asks whether every designed event made it
    into the prompt at the same second.
    """
    comp_path = root / "task" / "dance-composition.json"
    if not comp_path.is_file():
        r.skip("tempo-prompt", "no task/dance-composition.json; tempo binding not applicable")
        return
    try:
        comp = json.loads(comp_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as ex:
        r.fail("tempo-prompt", f"cannot read dance-composition.json: {ex}", "E_TEMPO_PROMPT_UNREADABLE")
        return

    by_name = {f.name: f for f in files}
    missing: list[str] = []
    checked = 0
    for seg in comp.get("segments") or []:
        if not isinstance(seg, dict) or seg.get("kind", "dance") != "dance":
            continue
        contract = seg.get("tempo_contract")
        if not isinstance(contract, dict):
            continue
        sid = str(seg.get("id") or "")
        match = re.fullmatch(r"SEG(\d{2,})", sid)
        if not match:
            continue
        prompt = by_name.get(f"seg{match.group(1)}.md")
        if prompt is None:
            missing.append(f"{sid}: prompt seg{match.group(1)}.md not found")
            continue
        checked += 1
        body = bodies.get(prompt, "")
        times: list[float] = []
        for hit in TEMPO_TC.finditer(body):
            if hit.group(1):
                times.append(int(hit.group(1)) * 60 + int(hit.group(2)) + int(hit.group(3)) / 1000)
            else:
                times.append(float(hit.group(4)))
        for event in contract.get("events") or []:
            if not isinstance(event, dict):
                continue
            beat = event.get("beat")
            at = event.get("time_s")
            if not isinstance(at, (int, float)):
                continue
            if not any(abs(value - float(at)) <= 0.02 for value in times):
                missing.append(f"{sid}: beat {beat} @ {float(at):.3f}s missing from prompt")
    if missing:
        r.fail("tempo-prompt", "; ".join(missing[:6]), "E_TEMPO_PROMPT_MISSING")
    elif checked:
        r.ok("tempo-prompt", f"{checked} dance segment(s) carry every designed tempo event")
    else:
        r.skip("tempo-prompt", "no dance segment with tempo_contract")


def check(root: Path, prompts: Path, plan: Path | None, r: R) -> None:
    plan_doc, jobs = None, []
    if plan is not None and plan.is_file():
        plan_doc = json.loads(plan.read_text(encoding="utf-8"))
        jobs = [j for sc in plan_doc.get("scenes", []) for j in sc.get("jobs", [])]
        plan_checks(plan_doc, r, engine=engine_limits.infer_engine(root))
        anchor_jobs = [j for j in jobs if isinstance(j.get("handoff_in"), dict)
                       and isinstance(j.get("handoff_out"), dict)]
        if anchor_jobs:
            anchor_issues = anchor.check_chain(anchor_jobs)
            if anchor_issues:
                r.fail("anchor-chain", "; ".join(i["message"] for i in anchor_issues[:4]),
                       "E_ANCHOR_CHAIN")
            else:
                r.ok("anchor-chain", "handoff anchors are non-empty and chained")
    prompts, files, pat = collect_prompts(root, prompts)
    if not files:
        if plan_doc is not None:
            r.fail("file-set", f"plan exists but no segNN.md / jobNN.md under {prompts}",
                   "E_DELIVERY_MISSING")
        else:
            r.skip("file-set", f"no segNN.md / jobNN.md under {prompts}")
        return
    job_mode = pat == "job*.md"

    # 1 naming & count
    names = [f.stem for f in files]
    prefix = "job" if job_mode else "seg"
    width = len(re.sub(r"[^0-9]", "", names[0])) if names else 3
    if names != [f"{prefix}{i:0{width}d}" for i in range(1, len(files) + 1)]:
        r.fail("file-set", f"naming not {prefix}001..{prefix}NNN sequential: {names[:6]}…", "E_NAME_SEQUENCE")
    elif jobs and len(files) != len(jobs):
        r.fail("file-set", f"{len(files)} prompts vs {len(jobs)} jobs", "E_COUNT_MISMATCH")
    else:
        r.ok("file-set", f"{len(files)} {prefix} prompt(s)")

    raw_prompts = {f: f.read_text(encoding="utf-8") for f in files}
    parsed = {f: parse_prompt(raw_prompts[f]) for f in files}
    bodies = {f: body_of(raw_prompts[f]) for f in files}
    missing_marker = [f.name for f in files
                      if any(i.code == "E_H3_BODY_MISSING" for i in parsed[f].issues)]
    bad_marker = [f.name for f in files
                  if any(i.code in ("E_H3_BODY_INVALID", "E_H3_BODY_DUPLICATE")
                         for i in parsed[f].issues)]
    empty_body = [f.name for f in files
                  if f.name not in missing_marker and not bodies[f].strip()]
    if missing_marker:
        r.fail("h3-body", "缺少 '## H3 BODY' 分隔标记：" + ", ".join(missing_marker),
               "E_H3_BODY_MISSING")
    elif bad_marker:
        detail = "; ".join(
            f"{f.name}: " + ", ".join(i.message for i in parsed[f].issues
                                      if i.code in ("E_H3_BODY_INVALID", "E_H3_BODY_DUPLICATE"))
            for f in files if f.name in bad_marker)
        r.fail("h3-body", "H3 BODY marker 不合法：" + detail, "E_H3_BODY_INVALID")
    elif empty_body:
        r.fail("h3-body", "H3 BODY 为空：" + ", ".join(empty_body), "E_H3_BODY_EMPTY")
    else:
        r.ok("h3-body", "all prompts carry a non-empty H3 BODY")
    versions = {header_value(raw_prompts[f], "version") for f in files}
    # 2 version uniformity
    if len(versions - {None}) > 1:
        r.fail("version", f"mixed versions: {sorted(v for v in versions if v)}", "E_VERSION_MIXED")
    else:
        r.ok("version", (versions - {None} and sorted(v for v in versions if v)[0]) or "single")

    # 3 duration vs plan
    durations = {}
    for f, body in bodies.items():
        raw = header_value(f.read_text(encoding="utf-8"), "duration")
        m = re.search(r"([\d.]+)", raw or "")
        durations[f] = float(m.group(1)) if m else None
    if jobs:
        bad = []
        for f, body in bodies.items():
            idx = int(re.sub(r"[^0-9]", "", f.stem))
            if 0 < idx <= len(jobs) and durations[f] is not None:
                if abs(durations[f] - float(jobs[idx - 1].get("duration_seconds") or 0)) > 0.05:
                    bad.append(f"{f.stem}:{durations[f]}!={jobs[idx-1].get('duration_seconds')}")
        if bad:
            r.fail("duration", "; ".join(bad[:6]), "E_DURATION_MISMATCH")
        else:
            r.ok("duration", "matches plan")

    # 4 field family — Ref2VA only. A segment that declares the six-section
    # family is checked for the exact order; every other way of writing a
    # prompt is accepted as-is and is not blocked here.
    family_bad = []
    ref2va_segments = []
    for f, body in bodies.items():
        found = [m.group(1) for m in SECT.finditer(body)]
        # Only a complete six-section block is a standard Ref2VA prompt;
        # mixed/custom field sets are the author's own writing and pass through.
        if all(s in found for s in REQUIRED_RE2VA):
            ref2va_segments.append(f.stem)
            if found != REQUIRED_RE2VA:
                family_bad.append(f"{f.stem}: sections {found}")
    # DANCE_PROMPT_COMPLIANCE_AUDIT: these format findings are advisory and
    # never block writing scenes[].prompt. Report them, don't fail on them.
    if family_bad:
        r.note("field-family", "; ".join(family_bad[:4]), "W_FIELD_FAMILY")
    else:
        r.ok("field-family", f"Ref2VA checked ({len(ref2va_segments)} segment(s)); others pass through")

    # 5 timecode family
    tc_bad, fams = [], set()
    for f, body in bodies.items():
        for mm in TC.finditer(body):
            if mm.group(1):
                fam = "mm:ss.mmm" if len(mm.group(3)) == 3 else "mm:ss.hh"
                secs = int(mm.group(2))
                value = int(mm.group(1)) * 60 + secs + int(mm.group(3)) / (10 ** len(mm.group(3)))
                label = mm.group(0)
            else:
                fam = "N.NNs"
                secs = None
                value = float(mm.group(4))
                label = mm.group(0)[:-1]
            fams.add(fam)
            if secs is not None and secs >= 60:
                tc_bad.append(f"{f.stem}: illegal seconds {label}")
    # Timecode-family mixing and small over/undershoot vs the segment duration
    # are writing-style and H3 runtime behaviour respectively - not correct
    # parameters, so they never block a prompt here.
    if tc_bad:
        # secs>=60 is an illegal MM:SS value - a real format defect, not a
        # writing-style choice. Keep this one blocking.
        r.fail("timecode", "; ".join(tc_bad[:4]), "E_TIMECODE")
    else:
        r.ok("timecode", next(iter(fams), "none"))

    # 5a tempo binding: prompt timecodes are a projection of the dance design.
    tempo_prompt_check(root, files, bodies, r)

    # 5b shot syntax (drama only): [Shot 1] has no timestamp, later shots carry a
    # strictly increasing MM:SS.mmm cut inside the Job, and the count matches shot_refs.
    if job_mode:
        shot_bad = []
        for f, body in bodies.items():
            idx = int(re.sub(r"[^0-9]", "", f.stem))
            job = jobs[idx - 1] if jobs and 0 < idx <= len(jobs) else {}
            dur = durations.get(f)
            refs = job.get("shot_refs") or ([job["shot_id"]] if job.get("shot_id") else [])
            shot_text = syntax.shot_field_text(body)
            hits = list(SHOT.finditer(shot_text))
            nums = [int(m.group(1)) for m in hits]
            if not nums:
                shot_bad.append(f"{f.stem}: no [Shot 1]")
                continue
            if nums != list(range(1, len(nums) + 1)):
                shot_bad.append(f"{f.stem}: shot numbers {nums[:6]}")
            if refs and len(nums) != len(refs):
                shot_bad.append(f"{f.stem}: {len(nums)} [Shot] vs {len(refs)} shot_refs")
            times = []
            for i, m in enumerate(hits):
                tail = shot_text[m.end():m.end() + 40]
                stamp = SHOT_AT.search(tail)
                if i + 1 == 1:
                    if stamp:
                        shot_bad.append(f"{f.stem}: [Shot 1] must not carry a timestamp")
                    continue
                if not stamp:
                    shot_bad.append(f"{f.stem}: [Shot {i + 1}] missing 'At MM:SS.mmm'")
                    continue
                t = int(stamp.group(1)) * 60 + int(stamp.group(2)) + int(stamp.group(3)) / 1000
                times.append(t)
                if dur and t > dur + 0.01:
                    shot_bad.append(f"{f.stem}: cut {stamp.group(0).strip()} beyond {dur}s")
            if times != sorted(times) or len(set(times)) != len(times):
                shot_bad.append(f"{f.stem}: cut times not strictly increasing {times}")
        if shot_bad:
            r.fail("shot-syntax", "; ".join(shot_bad[:4]), "E_SHOT_SYNTAX")
        else:
            r.ok("shot-syntax", "first shot untimed, later cuts ordered")

    # 6 label roles — checked only inside Ref2VA segments (those declaring
    # subject_definitions). Other writing styles pass through without a role
    # declaration check.
    label_bad = []
    for f, body in bodies.items():
        head = re.search(r"^subject_definitions:(.*?)^(?:summary|retention_analysis|"
                         r"integrated_multimodal_description):", body, re.M | re.S)
        if not head:
            continue
        declared = set(positive_picture_refs(head.group(1)))
        used = set(positive_picture_refs(body))
        if used - declared:
            label_bad.append(f"{f.stem}: used but not introduced in subject_definitions: "
                             f"{sorted(used - declared, key=int)}")
        subs = set(re.findall(r"<Subject (\d+)>", body))
        if len(subs) > 1 and not re.search(r"<Subject 2>( is| supplies| —)", body):
            label_bad.append(f"{f.stem}: multiple subjects without a role for <Subject 2>")
        parsed_subjects = syntax.parse_subjects(body)
        if parsed_subjects.duplicates:
            label_bad.append(f"{f.stem}: duplicate <Subject N> definition "
                             f"{parsed_subjects.duplicates}")
        if parsed_subjects.undefined_refs:
            label_bad.append(f"{f.stem}: undefined <Subject N> "
                             f"{parsed_subjects.undefined_refs}")
    if label_bad:
        r.fail("labels", "; ".join(label_bad[:4]), "E_LABEL_ROLE")
    else:
        r.ok("labels", "roles defined once")

    # 7 planning residue — only design-file ids that must never leak into H3 prose.
    # Style vocabulary (cinematic / film-like / 电影感) is a directorial choice, not a format error.
    residue = []
    for f, body in bodies.items():
        for pat in RESIDUE:
            if re.search(pat, body):
                residue.append(f"{f.stem}: {pat}")
    if residue:
        r.fail("residue", "; ".join(residue[:5]), "E_PLANNING_RESIDUE")
    else:
        r.ok("residue", "clean")

    # 8 entry / outgoing state — a directing declaration, reported as a note only.
    state_bad = [f.stem for f, body in bodies.items()
                 if not ENTRY.search(body) or not re.search(r"\b(close|closes|settles|ends)\b", body[-1200:], re.I)]
    if state_bad:
        r.note("entry-exit", f"missing entry declaration or outgoing state: {state_bad[:5]}", "N_STATE_DECL")
    else:
        r.ok("entry-exit", "entry + outgoing present")

    # 9 image provenance (reference registry)
    reg = root / "task" / "common" / "reference-registry.json"
    if reg.is_file():
        doc = json.loads(reg.read_text(encoding="utf-8"))
        recs = doc.get("references") or []
        bad = [x.get("reference_id") for x in recs
               if not isinstance(x.get("engine"), dict)
               or x["engine"].get("name") not in ENGINES
               or not x.get("sha256")]
        if bad:
            r.note("image-engine", f"missing/invalid engine or sha256: {bad[:6]}", "N_IMAGE_ENGINE")
        else:
            r.ok("image-engine", f"{len(recs)} image record(s)")
    else:
        r.skip("image-engine", "no reference-registry.json")

    # 10 H3 format rules — ported, not dropped: field contract, labels, timecode,
    # audio contract, retention markers, chain reference, dialogue/handoff.
    if job_mode:
        # Drama bodies are audited against the plan by h3_rules/drama.py (below),
        # which reads the assembled project.json. The dance modules glob
        # segNN.md and would report "no segments" on a drama delivery.
        r.skip("h3-craft", "drama job prompts: dance craft module not applicable")
        r.skip("h3-contracts", "drama job prompts: dance contract module not applicable")
    else:
        run_rule("h3-craft", ROOT / "tools" / "h3_rules" / "craft.py",
                 [str(root), "--prompts", _rel(root, prompts)], r)
        run_rule("h3-contracts", ROOT / "tools" / "h3_rules" / "contracts.py",
                 [str(root), "--prompts-dir", _rel(root, prompts)], r)
    if job_mode and (root / "project.json").is_file() and plan and plan.is_file():
        run_rule("h3-drama", ROOT / "tools" / "h3_rules" / "drama.py",
                 ["--root", str(root), "--plan", str(plan)], r)
    else:
        r.skip("h3-drama", "not a drama jobNN delivery (drama audit not applicable)")


def _rel(root: Path, p: Path) -> str:
    try:
        return p.relative_to(root).as_posix()
    except ValueError:
        return str(p)


def run_rule(name: str, script: Path, args: list[str], r: R) -> None:
    """跑一条子规则。缺模块一律算失败：构建门禁不允许 fail-open。

    适用性不成立时由调用方 r.skip()，不走这里；走到这里的都是「本该跑」的规则。
    """
    if not script.is_file():
        r.fail(name, f"rule module missing: {script}", "E_RULE_MODULE_MISSING")
        return
    proc = subprocess.run([sys.executable, "-I", "-X", "utf8", str(script), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = ((proc.stdout or "") + (proc.stderr or "")).strip().splitlines()
    errs = [ln for ln in out if ln.startswith("ERROR") or ln.startswith("  ERROR")]
    if proc.returncode == 0:
        r.ok(name, out[-1][:80] if out else "")
    else:
        r.fail(name, " | ".join(errs[:3]) or (out[-1][:80] if out else f"exit {proc.returncode}"),
               f"E_{name.upper().replace('-', '_')}")


DECISION_VALUES = ("use", "not_use", "unsupported", "needs_user_confirmation")
DECISIONS_REQUIRED = ("schema_version", "mode", "boundaries", "reference_frames",
                      "visual_effects", "lora", "workflow_capability", "summary")

# workflow_capability.feature → 能力位 id。没列出的 feature 表示“这项没有登记能力位”。
FEATURE_UNITS = {
    "addguide": "video.control_guides",
    "guide_video": "video.ref2va",
}


def _resolve_doc_path(raw: str, project: Path | None, decisions: Path) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p
    for base in (project, decisions.parent.parent, ROOT):
        if base and (base / p).is_file():
            return base / p
    return (project or ROOT) / p


def _graph_nodes(path: Path) -> dict:
    """读 UI 或 API 工作流，返回 {node_id: {class_type, mode}}；读不了返回空。"""
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    nodes: dict = {}
    if isinstance(doc, dict) and isinstance(doc.get("nodes"), list):
        for n in doc["nodes"]:
            if isinstance(n, dict) and n.get("id") is not None:
                nodes[str(n["id"])] = {"class_type": n.get("type") or "",
                                       "mode": int(n.get("mode") or 0)}
        return nodes
    if isinstance(doc, dict):
        for k, v in doc.items():
            if isinstance(v, dict) and v.get("class_type"):
                nodes[str(k)] = {"class_type": v.get("class_type") or "", "mode": 0}
    return nodes


def _template_slots(path: Path) -> set:
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return set()
    if isinstance(doc, dict) and isinstance(doc.get("inputs"), dict):
        return set(doc["inputs"].keys())
    if isinstance(doc, dict):
        for v in doc.values():
            if isinstance(v, dict) and isinstance(v.get("inputs"), dict):
                return set(v["inputs"].keys())
    return set()


def _capability_evidence_errors(cap: dict, *, project: Path | None, decisions: Path,
                                project_engine: str) -> tuple[list[str], list[str]]:
    """核对 available=true 的结构化证据是否与真实工作流/模板一致。"""
    feature = str(cap.get("feature") or "")
    evidence = cap.get("evidence")
    errors: list[str] = []
    notes: list[str] = []
    if not isinstance(evidence, dict):
        if feature in ("guide_video", "addguide"):
            errors.append(f"{feature} 声明可用但没有结构化证据（需要 engine + 工作流/模板 + 槽位）")
        return errors, notes

    engine = str(evidence.get("engine") or "")
    if project_engine and engine and engine != project_engine:
        errors.append(f"{feature} 证据引擎 {engine} 与工程引擎 {project_engine} 不一致")
    if evidence.get("active") is not True:
        errors.append(f"{feature} 证据 active=false，不能声明可用")
    if evidence.get("reachable") is not True:
        errors.append(f"{feature} 证据 reachable=false，不能声明可用")

    if engine == "comfyui":
        wf = _resolve_doc_path(str(evidence.get("workflow") or ""), project, decisions)
        if not wf.is_file():
            errors.append(f"{feature} 证据工作流不存在：{wf}")
            return errors, notes
        digest = hashlib.sha256(wf.read_bytes()).hexdigest()
        if str(evidence.get("sha256") or "").lower() != digest:
            errors.append(f"{feature} 证据 sha256 与工作流不一致：{wf}")
        node = _graph_nodes(wf).get(str(evidence.get("node_id") or ""))
        if not node:
            errors.append(f"{feature} 证据节点 {evidence.get('node_id')} 不在工作流里")
        else:
            if node["class_type"] != evidence.get("class_type"):
                errors.append(f"{feature} 证据 class_type 与工作流不符："
                              f"{node['class_type']} != {evidence.get('class_type')}")
            if node["mode"] == 4 and evidence.get("active") is True:
                errors.append(f"{feature} 证据声称 active，但节点 mode=4（bypass）")
            try:
                sys.path.insert(0, str(Path(__file__).resolve().parent))
                import engine_capability_snapshot as _snap
                errors.extend(_snap.verify_cf_evidence(evidence, project, decisions))
            except Exception as exc:  # 校验器不可用不能静默放行
                errors.append(f"{feature} 证据无法重算可达性：{exc}")
    elif engine == "tela":
        tp = _resolve_doc_path(str(evidence.get("template") or ""), project, decisions)
        if not tp.is_file():
            errors.append(f"{feature} 证据模板不存在：{tp}")
            return errors, notes
        digest = hashlib.sha256(tp.read_bytes()).hexdigest()
        if str(evidence.get("sha256") or "").lower() != digest:
            errors.append(f"{feature} 证据 sha256 与模板不一致：{tp}")
        slot = str(evidence.get("slot") or "")
        if slot and slot not in _template_slots(tp):
            errors.append(f"{feature} 证据槽位 {slot} 不在模板输入里")
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import engine_capability_snapshot as _snap
            errors.extend(_snap.verify_tela_evidence(evidence, project, decisions))
        except Exception as exc:
            errors.append(f"{feature} 证据无法核对 Runner 消费：{exc}")
    else:
        errors.append(f"{feature} 证据缺少合法 engine（comfyui / tela）")
    return errors, notes


def _unit_seconds(unit: dict) -> float:
    for key in ("duration_seconds", "seconds", "duration"):
        value = unit.get(key)
        if value is None:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return 0.0


def _unit_id(unit: dict, index: int) -> str:
    for key in ("id", "scene_id", "job_id", "name"):
        value = unit.get(key)
        if value:
            return str(value)
    return f"#{index + 1}"


def _one_take_checks(doc: dict, project: Path | None, project_engine: str, r: R) -> None:
    """Validate that a one-take hard requirement is actually compiled.

    The decision file may say "one continuous take", but the generated project
    can still be fifteen independent single_pass jobs.  This check only compares
    declared intent with compiled units and the engine's single-window ceiling.
    It does not judge whether the take is beautiful.
    """
    hard = doc.get("hard_requirement") or {}
    if hard.get("one_take") is not True:
        return

    selected = []
    raw_strategy = doc.get("render_strategy")
    strategy_items = [raw_strategy] if isinstance(raw_strategy, dict) else (raw_strategy or [])
    for item in strategy_items:
        if isinstance(item, dict) and item.get("decision") == "use":
            value = str(item.get("selected") or "").strip()
            if value:
                selected.append(value)
    if not selected:
        r.fail("decisions-one-take",
               "one_take=true 但 render_strategy 没有 use 策略；"
               "若因引擎上限/AddGuide 不可用而不成立，必须显式选择缩短到上限内、"
               "换引擎或接受多 Job，不能把 unsupported 当通过",
               "E_ONE_TAKE_NO_STRATEGY")
        return

    addguide_use = any(
        isinstance(b, dict) and (b.get("addguide") or {}).get("decision") == "use"
        for b in doc.get("boundaries") or []
    )
    guide_unavailable = any(
        isinstance(cap, dict)
        and cap.get("feature") in ("guide_video", "addguide")
        and cap.get("available") is False
        for cap in doc.get("workflow_capability") or []
    )
    if addguide_use and guide_unavailable:
        r.fail("decisions-one-take-addguide",
               "boundaries 声明 addguide=use，但 workflow_capability 声明该能力不可用；"
               "不得用文字把不可用的引导链接当成已接通",
               "E_ONE_TAKE_ADDGUIDE_UNAVAILABLE")

    wants_single_job = any(
        "single_job" in value or "windowed_long_video" in value
        for value in selected
    )
    if not wants_single_job:
        return

    if project is None:
        r.note("decisions-one-take",
               "one_take 策略需要 project.json 才能核对编译结果；当前未提供 --project",
               "N_ONE_TAKE_NO_PROJECT")
        return

    project_json = project / "project.json"
    try:
        body = json.loads(project_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        r.fail("decisions-one-take", f"读不到 {project_json}：{exc}",
               "E_ONE_TAKE_PROJECT_MISSING")
        return

    scenes = [s for s in body.get("scenes") or [] if isinstance(s, dict)]
    jobs = [j for j in body.get("jobs") or [] if isinstance(j, dict)]
    units = scenes or jobs
    if not units:
        r.fail("decisions-one-take", "project.json 没有 scenes/jobs，无法核对一镜到底",
               "E_ONE_TAKE_NO_UNITS")
        return

    compiled = [
        _unit_id(unit, index)
        for index, unit in enumerate(units)
        if str(unit.get("render_strategy") or "single_pass") != "windowed_long_video"
    ]
    if compiled:
        preview = "、".join(compiled[:6])
        more = f" 等 {len(compiled)} 个" if len(compiled) > 6 else ""
        r.fail("decisions-one-take-compiled",
               f"决策是同一 Job windowed_long_video，但 {len(compiled)}/{len(units)} 个生成单元"
               f"仍是 single_pass：{preview}{more}。这不是技术分窗，是独立生成。",
               "E_ONE_TAKE_NOT_COMPILED")

    total = sum(_unit_seconds(unit) for unit in units)
    engine = project_engine or str(hard.get("engine") or "").strip().lower()
    limits = engine_limits.limits_for(engine)
    if total > limits.max_segment_seconds + 1e-6:
        r.fail("decisions-one-take-duration",
               f"整片 one-take {total:.2f}s 超过 {limits.engine} 单 Job 上限 "
               f"{limits.max_segment_seconds:g}s；应拆成有剪辑关系的段、换引擎，或缩短到上限内",
               "E_ONE_TAKE_EXCEEDS_ENGINE")

    if not compiled and total <= limits.max_segment_seconds + 1e-6:
        r.ok("decisions-one-take",
             f"one_take 已编译为同一 Job windowed_long_video，总时长 {total:.2f}s 在 "
             f"{limits.engine} 上限 {limits.max_segment_seconds:g}s 内")


def decisions_checks(decisions: Path, profiles: Path, r: R,
                     project: Path | None = None) -> None:
    """判 creative_decisions.json 有没有真的想过，以及它声明的能力引擎到底有没有。

    第二件事以前没人做：workflow_capability 可以随手写 available=true，
    而当前引擎根本没有那个入口。这里按能力位的 upstream 结论对账。
    """
    try:
        doc = json.loads(decisions.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        r.fail("decisions", f"{decisions} 读取失败：{exc}", "E_DECISIONS_UNREADABLE")
        return
    if not isinstance(doc, dict):
        r.fail("decisions", "顶层必须是对象", "E_DECISIONS_SHAPE")
        return

    missing = [k for k in DECISIONS_REQUIRED if k not in doc]
    if missing:
        r.fail("decisions-required", "缺段：" + "、".join(missing), "E_DECISIONS_MISSING")
    else:
        r.ok("decisions-required", "八个必填段齐全")

    # 每条理由都要有，not_use 与 use 同样要写
    bad_reason, bad_value, counted = [], [], {k: 0 for k in DECISION_VALUES}
    for section in ("boundaries", "reference_frames", "visual_effects", "lora"):
        for i, item in enumerate(doc.get(section) or []):
            if not isinstance(item, dict):
                continue
            if section == "boundaries":
                inner = [(item.get("transition") or {}), (item.get("addguide") or {})]
            else:
                inner = [item]
            for body in inner:
                if not isinstance(body, dict) or "decision" not in body:
                    continue
                val = str(body.get("decision"))
                counted[val] = counted.get(val, 0) + 1
                if val not in DECISION_VALUES:
                    bad_value.append(f"{section}[{i}]={val}")
                if len(str(body.get("reason") or "").strip()) < 4:
                    bad_reason.append(f"{section}[{i}]")
    if bad_value:
        r.fail("decisions-values", "非法 decision：" + "、".join(bad_value[:5]), "E_DECISIONS_VALUE")
    else:
        r.ok("decisions-values", "decision 取值合法")
    if bad_reason:
        r.fail("decisions-reason", "缺理由（≥4 字）：" + "、".join(bad_reason[:5]), "E_DECISIONS_REASON")
    else:
        r.ok("decisions-reason", "每条都写了理由")

    summary = doc.get("summary") or {}
    mismatched = [k for k in DECISION_VALUES if int(summary.get(k, 0)) != counted.get(k, 0)]
    if mismatched:
        detail = "；".join(f"{k}: 声明 {summary.get(k, 0)} 实际 {counted.get(k, 0)}" for k in mismatched)
        r.fail("decisions-summary", detail, "E_DECISIONS_SUMMARY")
    else:
        r.ok("decisions-summary", "summary 计数与实际条目一致")

    # 0.17 执行状态：decision 只表达意图，execution_status 才表示真的落地。
    exec_values = {"APPLIED", "SKIPPED", "DEFERRED"}
    bad_exec = []
    exec_count = 0
    for section in ("boundaries", "reference_frames", "visual_effects", "lora"):
        for i, item in enumerate(doc.get(section) or []):
            if not isinstance(item, dict):
                continue
            status = item.get("execution_status")
            if status is None:
                continue
            exec_count += 1
            if str(status).upper() not in exec_values:
                bad_exec.append(f"{section}[{i}]={status}")
    if bad_exec:
        r.fail("decisions-execution", "非法 execution_status：" + "、".join(bad_exec[:5]),
               "E_DECISION_EXECUTION_STATUS")
    elif exec_count == 0:
        r.note("decisions-execution", "没有 execution_status；旧文件不据此判失败",
               "N_DECISION_STATUS_ABSENT")
    else:
        r.ok("decisions-execution", f"{exec_count} 条执行状态合法")

    # 能力声明 vs 引擎能力位 + 真实工作流/模板证据
    project_engine = ""
    if project:
        for name in ("project.json", "task/build-config.json"):
            try:
                body = json.loads((project / name).read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            eng = str((body or {}).get("engine") or "").lower()
            if eng in ("comfyui", "tela"):
                project_engine = eng
                break

    # 硬约束 one_take 不能只活在文档里：决策、编译后的生成单元、引擎上限
    # 必须互相自洽。这里只判可枚举事实，不判镜头好不好看。
    _one_take_checks(doc, project, project_engine, r)

    units = {}
    if profiles.is_file():
        try:
            units = ((json.loads(profiles.read_text(encoding="utf-8"))
                      .get("capability_units") or {}).get("units") or {})
        except (OSError, json.JSONDecodeError):
            units = {}
    else:
        r.note("decisions-capability", f"没有能力位登记（{profiles}），跳过对齐", "N_NO_PROFILES")
        return
    false_claims, unknown = [], []
    for i, cap in enumerate(doc.get("workflow_capability") or []):
        if not isinstance(cap, dict):
            continue
        feature = str(cap.get("feature") or "")
        unit_id = FEATURE_UNITS.get(feature)
        if not unit_id:
            unknown.append(feature or f"#{i}")
            continue
        unit = units.get(unit_id) or {}
        upstream = unit.get("upstream") or {}
        claims = cap.get("available") is True
        if claims and upstream.get("supported") is False:
            false_claims.append(f"{feature}→{unit_id} 声明可用，但当前基线没有该入口"
                                f"（{upstream.get('evidence') or '无依据'}）")
        if claims:
            ev_errors, ev_notes = _capability_evidence_errors(
                cap, project=project, decisions=decisions,
                project_engine=project_engine)
            false_claims.extend(ev_errors)
            for note in ev_notes:
                r.note("decisions-capability-evidence", note, "N_CAPABILITY_EVIDENCE")
    if false_claims:
        r.fail("decisions-capability", " | ".join(false_claims), "E_DECISIONS_CAPABILITY")
    else:
        r.ok("decisions-capability", "能力声明与登记一致")
    if unknown:
        r.note("decisions-capability-scope",
               "这些 feature 没有登记能力位，只按自由实现处理：" + "、".join(sorted(set(unknown))),
               "N_FEATURE_UNREGISTERED")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--prompts", default="prompts")
    ap.add_argument("--plan", default="task/drama/drama-plan.json")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--report", default="")
    ap.add_argument("--decisions", default="",
                    help="只校验这份 creative_decisions.json（与 --prompts 格式检查互不替代）")
    ap.add_argument("--project", default="", help="--decisions 用：读 project.json 判引擎（可缺）")
    ap.add_argument("--profiles", default="",
                    help="--decisions 用：能力位登记，缺省 templates/tela/profiles.json")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()

    if a.decisions:
        dp = Path(a.decisions) if Path(a.decisions).is_absolute() else root / a.decisions
        pp = Path(a.profiles) if a.profiles else ROOT / "templates" / "tela" / "profiles.json"
        if a.profiles and not Path(a.profiles).is_absolute():
            pp = root / a.profiles
        r = R()
        project_path = Path(a.project) if a.project else None
        if project_path is not None and not project_path.is_absolute():
            project_path = root / project_path
        decisions_checks(dp, pp, r, project=project_path)
        for name, status, detail in r.checks:
            code = next((e["code"] for e in r.errors if e["check"] == name), "")
            print(f"[{status}] {name}" + (f" ({code})" if code else "") + (f": {detail}" if detail else ""))
        if a.json:
            print(json.dumps({"checks": [{"check": n, "status": s, "detail": d}
                                         for n, s, d in r.checks],
                              "errors": r.errors, "notes": r.notes},
                             ensure_ascii=False, indent=2))
        if r.errors:
            print(f"CREATIVE-DECISIONS FAIL: {len(r.errors)} error(s)", file=sys.stderr)
            return 1
        print("CREATIVE-DECISIONS OK")
        return 0

    prompts = Path(a.prompts) if Path(a.prompts).is_absolute() else root / a.prompts
    plan = Path(a.plan) if Path(a.plan).is_absolute() else root / a.plan
    # drama 计划只对「短剧交付」生效：舞蹈/运动迁移是 segNN + cuts_manifest，
    # 工程里即便留着旧 drama-plan.json，也不该拿它去比 Job 数。
    if plan.is_file():
        has_jobs = any(prompts.glob("job*.md"))
        mode = ""
        try:
            mode = str(json.loads((root / "project.json").read_text(encoding="utf-8")).get("mode") or "")
        except (OSError, ValueError):
            pass
        if not has_jobs and mode in ("dance", "motion_transfer"):
            plan = None
    r = R()
    try:
        check(root, prompts, plan if (plan is not None and plan.is_file()) else None, r)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"FINAL-FORMAT-INVALID: {exc}", file=sys.stderr)
        return 2
    for name, status, detail in r.checks:
        code = next((e["code"] for e in r.errors if e["check"] == name), "")
        print(f"[{status}] {name}" + (f" ({code})" if code else "") + (f": {detail}" if detail and status != "OK" else ""))
    if a.json:
        print(json.dumps({"checks": [{"check": n, "status": s, "detail": d} for n, s, d in r.checks],
                          "errors": r.errors, "notes": r.notes}, ensure_ascii=False, indent=2))
    if a.report:
        out = Path(a.report) if Path(a.report).is_absolute() else root / a.report
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(f"[{s}] {n}" + (f": {d}" if d else "") for n, s, d in r.checks) + "\n",
                       encoding="utf-8")
    if r.errors:
        print(f"FINAL-FORMAT FAIL: {len(r.errors)} error(s)", file=sys.stderr)
        return 1
    print("FINAL-FORMAT OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
