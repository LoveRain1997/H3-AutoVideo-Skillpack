#!/usr/bin/env python3
"""Single late-stage format check for built artefacts.

  python tools/final_format.py <project-root> [--prompts task/prompts] [--plan task/drama/drama-plan.json] [--json]

Scripts decide formats, not quality: naming, counts, durations, version, field
family, timecode family, label roles, planning residue, entry/outgoing states,
image-engine provenance. "Is the shot beautiful" is the independent review's job.

Exit 0 = all checks OK or SKIP; 1 = at least one error; 2 = usage.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

REQUIRED_RE2VA = ["subject_definitions", "summary", "retention_analysis",
                  "detailed_description", "overall_soundscape", "non_diegetic_music"]
FILLER = ["cinematic", "cinematic look", "film-like", "hollywood", "氛围感", "电影感", "高级质感"]
RESIDUE = [r"\bDR-\d", r"\bDC-\d\d", r"\b\d{1,3}\s*(?:°|deg|degrees)\b", r"\bdecision card\b"]
ENTRY = re.compile(r"\b(INITIAL REFERENCE|CONTINUOUS HANDOFF|REFERENCE RESET|VISUAL RE-ANCHOR)\b", re.I)
TC = re.compile(r"(?<![\d:])(\d{1,2}):(\d{2})\.(\d{2})|(?<![\d.])(\d{1,3})\.(\d{2})s")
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

    def skip(self, name, detail):
        self.checks.append((name, "SKIP", detail))


def body_of(text: str) -> str:
    """Everything after the '## H3 BODY' marker; the whole file when absent."""
    m = re.search(r"^##\s*H3 BODY.*$", text, re.M)
    return text[m.end():] if m else text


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


def check(root: Path, prompts: Path, plan: Path | None, r: R) -> None:
    prompts, files, pat = collect_prompts(root, prompts)
    if not files:
        if plan is not None and plan.is_file():
            r.fail("file-set", f"plan exists but no segNN.md / jobNN.md under {prompts}",
                   "E_DELIVERY_MISSING")
        else:
            r.skip("file-set", f"no segNN.md / jobNN.md under {prompts}")
        return
    job_mode = pat == "job*.md"
    plan_doc, jobs = None, []
    if plan and plan.is_file():
        plan_doc = json.loads(plan.read_text(encoding="utf-8"))
        jobs = [j for sc in plan_doc.get("scenes", []) for j in sc.get("jobs", [])]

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

    bodies = {f: body_of(f.read_text(encoding="utf-8")) for f in files}
    versions = {header_value(bodies[f] if False else f.read_text(encoding="utf-8"), "version") for f in files}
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

    # 4 field family
    family_bad = []
    for f, body in bodies.items():
        found = [m.group(1) for m in SECT.finditer(body)]
        job = jobs[int(re.sub(r"[^0-9]", "", f.stem)) - 1] if jobs and int(re.sub(r"[^0-9]", "", f.stem)) <= len(jobs) else {}
        mode = str(job.get("h3_mode") or "")
        if mode.startswith("Ref2VA"):
            if found != REQUIRED_RE2VA:
                family_bad.append(f"{f.stem}: sections {found}")
        elif "integrated_multimodal_description" not in body:
            family_bad.append(f"{f.stem}: missing integrated_multimodal_description")
    if family_bad:
        r.fail("field-family", "; ".join(family_bad[:4]), "E_FIELD_CONTRACT")
    else:
        r.ok("field-family", "one family per prompt")

    # 5 timecode family
    tc_bad, fams = [], set()
    for f, body in bodies.items():
        for mm in TC.finditer(body):
            fams.add("mm:ss.hh" if mm.group(1) else "N.NNs")
            if mm.group(1) and int(mm.group(2)) >= 60:
                tc_bad.append(f"{f.stem}: illegal seconds {mm.group(0)}")
            if mm.group(4) and durations.get(f) and float(mm.group(0)[:-1]) > durations[f] + 0.01:
                tc_bad.append(f"{f.stem}: {mm.group(0)} beyond segment {durations[f]}s")
    if len(fams) > 1:
        tc_bad.append(f"mixed families {sorted(fams)}")
    if tc_bad:
        r.fail("timecode", "; ".join(tc_bad[:4]), "E_TIMECODE")
    else:
        r.ok("timecode", next(iter(fams), "none"))

    # 6 label roles — a role is declared when the label is introduced inside
    # subject_definitions (identity/world/light authority all live there).
    label_bad = []
    for f, body in bodies.items():
        head = re.search(r"^subject_definitions:(.*?)^(?:summary|retention_analysis|"
                         r"integrated_multimodal_description):", body, re.M | re.S)
        declared = set(re.findall(r"<Picture (\d+)>", head.group(1))) if head else set()
        used = set(re.findall(r"<Picture (\d+)>", body))
        if used - declared:
            label_bad.append(f"{f.stem}: used but not introduced in subject_definitions: "
                             f"{sorted(used - declared, key=int)}")
        subs = set(re.findall(r"<Subject (\d+)>", body))
        if len(subs) > 1 and not re.search(r"<Subject 2>( is| supplies| —)", body):
            label_bad.append(f"{f.stem}: multiple subjects without a role for <Subject 2>")
    if label_bad:
        r.fail("labels", "; ".join(label_bad[:4]), "E_LABEL_ROLE")
    else:
        r.ok("labels", "roles defined once")

    # 7 planning residue & filler
    residue = []
    for f, body in bodies.items():
        for pat in RESIDUE:
            if re.search(pat, body):
                residue.append(f"{f.stem}: {pat}")
        low = body.lower()
        for word in FILLER:
            if word in low:
                residue.append(f"{f.stem}: filler {word!r}")
    if residue:
        r.fail("residue", "; ".join(residue[:5]), "E_PLANNING_RESIDUE")
    else:
        r.ok("residue", "clean")

    # 8 entry / outgoing state
    state_bad = [f.stem for f, body in bodies.items()
                 if not ENTRY.search(body) or not re.search(r"\b(close|closes|settles|ends)\b", body[-1200:], re.I)]
    if state_bad:
        r.fail("entry-exit", f"missing entry declaration or outgoing state: {state_bad[:5]}", "E_STATE_DECL")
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
            r.fail("image-engine", f"missing/invalid engine or sha256: {bad[:6]}", "E_IMAGE_ENGINE_UNSPECIFIED")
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
    if (root / "project.json").is_file() and plan and plan.is_file():
        run_rule("h3-drama", ROOT / "tools" / "h3_rules" / "drama.py",
                 ["--root", str(root), "--plan", str(plan)], r)
    else:
        r.skip("h3-drama", "no project.json / plan (drama audit not applicable)")


def _rel(root: Path, p: Path) -> str:
    try:
        return p.relative_to(root).as_posix()
    except ValueError:
        return str(p)


def run_rule(name: str, script: Path, args: list[str], r: R) -> None:
    if not script.is_file():
        r.skip(name, f"rule module missing: {script.name}")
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--prompts", default="task/prompts")
    ap.add_argument("--plan", default="task/drama/drama-plan.json")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--report", default="")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    prompts = Path(a.prompts) if Path(a.prompts).is_absolute() else root / a.prompts
    plan = Path(a.plan) if Path(a.plan).is_absolute() else root / a.plan
    r = R()
    try:
        check(root, prompts, plan if plan.is_file() else None, r)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"FINAL-FORMAT-INVALID: {exc}", file=sys.stderr)
        return 2
    for name, status, detail in r.checks:
        code = next((e["code"] for e in r.errors if e["check"] == name), "")
        print(f"[{status}] {name}" + (f" ({code})" if code else "") + (f": {detail}" if detail and status != "OK" else ""))
    if a.json:
        print(json.dumps({"checks": [{"check": n, "status": s, "detail": d} for n, s, d in r.checks],
                          "errors": r.errors}, ensure_ascii=False, indent=2))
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
