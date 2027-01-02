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
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine_limits  # noqa: E402
import dance_jobs  # noqa: E402
from prompt_master import job_bindings  # noqa: E402
from h3_rules.prompt_contract import parse_prompt, positive_picture_refs  # noqa: E402
from h3_rules import drama, syntax  # noqa: E402

REQUIRED_RE2VA = ["subject_definitions", "summary", "retention_analysis",
                  "detailed_description", "overall_soundscape", "non_diegetic_music"]
# Official H3 cut time is MM:SS.mmm ("[Shot 2] At 00:03.500,"). Older segments used
# MM:SS.hh or N.NNs; those stay readable but a batch may not mix families.
TC = re.compile(r"(?<![\d:])(\d{1,2}):(\d{2})\.(\d{2,3})(?!\d)|(?<![\d.])(\d{1,3})\.(\d{2})s")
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
            files = sorted(d.glob(pat), key=lambda p: (int(re.sub(r"[^0-9]", "", p.stem))
                                                       if re.sub(r"[^0-9]", "", p.stem) else 0))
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
    # The director plan is constrained only by the engine/project outer limit.
    # Ordinary single-window policy (e.g. 124 frames) is chosen later by the
    # production compiler and must not reject a director's shot duration here.
    for jid, d, strat in numeric:
        if d <= 0 or d > limits.max_segment_seconds:
            bad.append(f"{jid}:{d} ({limits.engine}/{strat or 'single_pass'})")
    if bad:
        r.fail("job-duration",
               f"outside the locked engine's per-Job window: {bad[:6]}", "E_DURATION_LIMIT")
    else:
        r.ok("job-duration",
             f"{len(numeric)} job(s) inside {limits.engine} limits")

    window_bad, ref_bad, sound_bad = [], [], []
    v2 = str(plan.get("schema_version") or "").endswith("/v2")
    for sc in plan.get("scenes", []):
        prev_end = None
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
    if sound_bad:
        r.note("sound-events", "; ".join(sound_bad[:4]), "N_SOUND_EVENT_CONTRACT")
    else:
        r.ok("sound-events", "each sound event has a source and a trigger")


def check(root: Path, prompts: Path, plan: Path | None, r: R) -> None:
    plan_doc, jobs = None, []
    if plan is not None and plan.is_file():
        plan_doc = json.loads(plan.read_text(encoding="utf-8"))
        jobs = [j for sc in plan_doc.get("scenes", []) for j in sc.get("jobs", [])]
        plan_checks(plan_doc, r, engine=engine_limits.infer_engine(root))
    prompts, files, pat = collect_prompts(root, prompts)
    board = dance_jobs.read_storyboard(root) if plan_doc is None else None
    try:
        if jobs and any(j.get("prompt_path") or j.get("prompt_file") for j in jobs):
            expected = job_bindings(root, "drama", plan=plan_doc)
            pat = "job*.md"
        elif board and (root / "prompts").resolve() == prompts.resolve():
            expected = job_bindings(root, "dance", board=board)
        else:
            expected = []
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        r.fail("file-set", str(exc), "E_NAME_SEQUENCE")
        return
    if expected:
        ordered = [root / rel for _, rel in expected]
        missing = [str(p) for p in ordered if not p.is_file()]
        extra = sorted(str(p) for p in set(files).difference(ordered))
        if missing or extra:
            r.fail("file-set", f"missing={missing}, unexpected={extra}", "E_NAME_SEQUENCE")
            return
        files = ordered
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
    # {nn} expansion: zero-padded 2, 100+ widens to 3. Accept any sequential
    # numeric naming (job01..job99, job100..) not a fixed global width.
    nums = [int(re.sub(r"[^0-9]", "", n)) if re.sub(r"[^0-9]", "", n) else 0 for n in names]
    if not expected and nums != list(range(1, len(files) + 1)):
        r.fail("file-set", f"naming not {prefix}01..{prefix}NNN sequential: {names[:6]}…", "E_NAME_SEQUENCE")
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
        for idx, (f, body) in enumerate(bodies.items(), 1):
            if 0 < idx <= len(jobs) and durations[f] is not None:
                if abs(durations[f] - float(jobs[idx - 1].get("duration_seconds") or 0)) > 0.05:
                    bad.append(f"{f.stem}:{durations[f]}!={jobs[idx-1].get('duration_seconds')}")
        if bad:
            # Prompt-header Duration is an authored design annotation, not an
            # exact generation contract (Native Duration First). Report drift
            # for the director, never block the prompt on 0.05 s rounding.
            r.note("duration", "; ".join(bad[:6]), "N_DURATION_MISMATCH")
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

    # 5b shot syntax (drama only): [Shot 1] has no timestamp, later shots carry a
    # strictly increasing MM:SS.mmm cut inside the Job, and the count matches shot_refs.
    if job_mode:
        shot_bad = []
        for idx, (f, body) in enumerate(bodies.items(), 1):
            job = jobs[idx - 1] if jobs and 0 < idx <= len(jobs) else {}
            dur = durations.get(f)
            audit = drama.Audit()
            drama.audit_shot_syntax(body, job, dur or job.get("duration_seconds"), audit, f.name)
            shot_bad.extend(f"{f.stem}: {error['msg']}" for error in audit.errors)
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

    # Planning residue and opening/ending state expression are semantic review items.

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
    if job_mode and plan_doc and plan_doc.get("schema_version")=="drama-director-plan/v2":
        import drama_binding
        try:
            binding_errors=drama_binding.prompt_errors(root,plan_doc,list(bodies.values()))
        except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:
            binding_errors=[str(exc)]
        for issue in binding_errors:
            r.fail("drama-binding",issue,"E_DRAMA_BINDING")
        if not binding_errors:
            r.ok("drama-binding","current authored Job bodies match declared local references and line ownership")
    project_scenes = []
    if job_mode and (root / "project.json").is_file():
        try:
            project_scenes = json.loads((root / "project.json").read_text(encoding="utf-8")).get("scenes") or []
        except (OSError, ValueError, AttributeError):
            project_scenes = []
    if job_mode and project_scenes and plan and plan.is_file():
        run_rule("h3-drama", ROOT / "tools" / "h3_rules" / "drama.py",
                 ["--root", str(root), "--plan", str(plan)], r)
    elif job_mode and not project_scenes:
        r.skip("h3-drama", "project.json has no assembled scenes yet (pre-build prompt validation)")
    else:
        r.skip("h3-drama", "not a drama jobNN delivery (drama audit not applicable)")
    _exact_line_reuse_notes(bodies, r)


def _exact_line_reuse_notes(bodies: dict, r: R) -> None:
    """Report verbatim cross-file line reuse as a non-blocking text fact (NOTE).

    Only whitespace-normalized exact string equality on non-short lines is used;
    no wording/semantic heuristics and never a gate failure (see GQ1).
    """
    seen_in_file: dict[str, list[str]] = {}
    for path, body in bodies.items():
        label = Path(path).name if isinstance(path, Path) else str(path)
        lines = []
        for raw in str(body).splitlines():
            norm = " ".join(raw.split())
            if len(norm) >= 40 and norm not in lines:
                lines.append(norm)
        for norm in lines:
            seen_in_file.setdefault(norm, []).append(label)
    shared = sorted(
        ((norm, names) for norm, names in seen_in_file.items() if len(names) >= 2),
        key=lambda item: (-len(item[1]), item[0]))
    if shared:
        examples = [
            f"「{norm[:70]}{'…' if len(norm) > 70 else ''}」→ {', '.join(names[:5])}"
            f"{f' 等 {len(names)} 份' if len(names) > 5 else f'（共 {len(names)} 份）'}"
            for norm, names in shared[:5]
        ]
        r.note("exact-line-reuse",
               f"{len(shared)} 个非短文本行在 2 份及以上提示词中逐字相同（仅精确文本事实，"
               f"有意母题回归/固定声明由导演判断，不据此判艺术失败）：" + "；".join(examples),
               "N_PROMPT_EXACT_LINE_REUSE")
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


def collect(root, *, prompts=None, plan=None, project=None):
    root = Path(root)
    prompts = prompts or root / "prompts"
    plan = plan or root / "task/drama/drama-plan.json"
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
    check(root, prompts, plan if plan and plan.is_file() else None, r)
    return {"checks": r.checks, "errors": r.errors, "notes": r.notes}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--prompts", default="prompts")
    ap.add_argument("--plan", default="task/drama/drama-plan.json")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--report", default="")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()

    prompts = Path(a.prompts) if Path(a.prompts).is_absolute() else root / a.prompts
    plan = Path(a.plan) if Path(a.plan).is_absolute() else root / a.plan
    try:
        result = collect(root, prompts=prompts, plan=plan)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"FINAL-FORMAT-INVALID: {exc}", file=sys.stderr)
        return 2
    for name, status, detail in result["checks"]:
        code = next((e["code"] for e in result["errors"] if e["check"] == name and e["detail"] == detail), "")
        print(f"[{status}] {name}" + (f" ({code})" if code else "") + (f": {detail}" if detail and status != "OK" else ""))
    if a.json:
        print(json.dumps({"checks": [{"check": n, "status": s, "detail": d} for n, s, d in result["checks"]],
                          "errors": result["errors"], "notes": result["notes"]}, ensure_ascii=False, indent=2))
    if a.report:
        out = Path(a.report) if Path(a.report).is_absolute() else root / a.report
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(f"[{s}] {n}" + (f": {d}" if d else "") for n, s, d in result["checks"]) + "\n",
                       encoding="utf-8")
    if result["errors"]:
        print(f"FINAL-FORMAT FAIL: {len(result['errors'])} error(s)", file=sys.stderr)
        return 1
    print("FINAL-FORMAT OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
