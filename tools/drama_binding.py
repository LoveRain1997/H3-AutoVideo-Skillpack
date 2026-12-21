"""Project the existing Scene clock to the actual Ref2VA input contract."""

from collections import Counter
import json
from pathlib import Path
import re
import sys

TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
from h3_rules.prompt_contract import positive_picture_refs

PLAN = "task/drama/drama-plan.json"


def visibility(plan):
    from build_drama_job_context import (
        _job_shots,
        _job_shot_ids,
        _job_timeline,
        job_visibility,
    )

    result = {}
    for scene in plan.get("scenes", []):
        for job in scene.get("jobs", []):
            if job.get("h3_mode") != "Ref2VA" or not job.get("scene_time_range"):
                continue
            a, b = job["scene_time_range"]
            shots = _job_shots(scene, _job_shot_ids(job))
            if not shots or any(
                "frame_subjects" not in s.get("composition", {}) for s in shots
            ):
                continue
            tracks, _, _ = _job_timeline(scene, job, a, b)
            rows = job_visibility(shots, tracks, a, b)
            if rows:
                result[job["job_id"]] = sorted(
                    {c for row in rows for c in row["frame_subjects"]}
                )
    return result


def scoped(doc, plan):
    # Internal projection only. Never trust a serialized visibility hint.
    owners = {
        c.get("character_id") for c in plan.get("characters", []) if isinstance(c, dict)
    }
    owners.update(line.get("character_id") for line in plan.get("dialogue_lines", []))
    assets = []
    for item in doc.get("assets", []):
        if (
            not item.get("character_id")
            and item.get("asset_id") in owners
            and item.get("asset_id")
        ):
            item = dict(item, character_id=item["asset_id"])
        assets.append(item)
    scopes, selected = {}, {}
    for scene in plan.get("scenes", []):
        for job in scene.get("jobs", []):
            if not job.get("job_id"):
                continue
            refs = [f"shot:{s}" for s in job.get("shot_refs", []) if isinstance(s, str)]
            if scene.get("scene_id"):
                refs.append("scene:" + scene["scene_id"])
            scopes[job["job_id"]] = refs
            selected[job["job_id"]] = job.get("reference_ids") or []
    # Legacy prose is not a selector. Join by unique source and role, never by
    # stripping REF-/CHAR- prefixes or guessing IDs from natural language.
    def link(row, field):
        return (str(row.get(field) or "").replace("\\", "/"), row.get("role"))
    references = [row for row in doc.get("references", []) if isinstance(row, dict)]
    candidates = Counter(link(row, "source") for row in assets if isinstance(row.get("role"), str))
    inferred = {}
    for i, asset in enumerate(assets):
        if asset.get("effective_scope") or not isinstance(asset.get("role"), str):
            continue
        key = link(asset, "source")
        if not key[0] or candidates[key] != 1:
            continue
        matches = [x for x in references if link(x, "file") == key and x.get("id")]
        if len(matches) != 1:
            continue
        ref = matches[0]
        declared = ref.get("scopes") or []
        jobs = []
        for jid, ids in selected.items():
            if ref["id"] not in ids:
                continue
            tokens = {"all", "全片", "*", jid, "job:" + jid, *scopes[jid]}
            tokens.update(tag.split(":", 1)[1] for tag in scopes[jid])
            if not declared or tokens.intersection(declared):
                jobs.append(jid)
        if jobs:
            inferred[i] = jobs
    return dict(doc, assets=assets, _drama_visible=visibility(plan), _drama_scope=scopes,
                _drama_reference_jobs=inferred)


def read_plan(root):
    return json.loads((root / PLAN).read_text(encoding="utf-8-sig"))


def preview(root, plan):
    """Use the real compiler even before project.json exists. No crops or file writes."""
    if str(TOOLS.parent) not in sys.path:
        sys.path.insert(0, str(TOOLS.parent))
    from templates import build

    try:
        doc = build.load_reference_map(root)
    except build.BuildError as exc:
        raise ValueError(str(exc)) from exc
    if not doc or not (doc.get("assets") or doc.get("per_segment")):
        return {}, []
    cfg = root / "task/build-config.json"
    engine = (
        json.loads(cfg.read_text(encoding="utf-8-sig")).get("engine")
        if cfg.exists()
        else None
    )
    scenes = [{"id": j["job_id"]} for s in plan["scenes"] for j in s["jobs"]]
    resolved, errors = build.resolve_reference_plan(
        scoped(doc, plan), scenes, engine or "comfyui", {}, root, preview=True
    )
    return {
        jid: [
            {
                k: e[k]
                for k in (
                    "picture_label",
                    "file",
                    "role",
                    "character_id",
                    "subject_binding",
                    "type",
                    "status",
                    "source_job",
                    "capture",
                    "authority",
                    "inherit_camera",
                )
                if e.get(k) not in (None, "")
            }
            for e in entries
            if Path(e["file"]).suffix.lower() not in build.NON_IMAGE_REF_EXTS
        ]
        for jid, entries in resolved["slots"].items()
    }, errors


_FIELD_NAMES = (
    "subject_definitions",
    "summary",
    "retention_analysis",
    "detailed_description",
    "integrated_multimodal_description",
    "overall_soundscape",
    "non_diegetic_music",
)


def _field(body, name):
    match = re.search(rf"(?m)^\s*{name}\s*[:：]\s*", body)
    if not match:
        return ""
    rest = body[match.end():]
    names = "|".join(n for n in _FIELD_NAMES if n != name)
    stop = re.search(rf"(?m)^\s*(?:{names})\s*[:：]", rest)
    return rest[:stop.start()] if stop else rest


def picture_errors(body, count, rows):
    head = _field(body, "subject_definitions")
    retention = _field(body, "retention_analysis")
    errors = []
    expected = set(range(1, count + 1))
    for section, text in (
        ("subject_definitions", head),
        ("retention_analysis", retention),
    ):
        got = set(positive_picture_refs(text))
        if got != expected:
            errors.append(
                f"E_DRAMA_PICTURE {section}: expected {sorted(expected)}, got {sorted(got)}"
            )
    extra = set(positive_picture_refs(body)) - expected
    if extra:
        errors.append(f"E_DRAMA_PICTURE unknown slots {sorted(extra)}")
    for i, row in enumerate(rows, 1):
        if row.get("status") == "pending" and not row.get("authority"):
            errors.append(
                f"E_DRAMA_RUNTIME_AUTHORITY Picture {i} needs explicit authority"
            )
        subject = row.get("subject_binding")
        if subject:
            definitions = re.split(r"(?m)(?=^\s*<Subject \d+>\s*[:：])", head)
            if not any(
                str(subject) in d and i in positive_picture_refs(d) for d in definitions
            ):
                errors.append(f"E_DRAMA_SUBJECT Picture {i} must bind {subject}")
    return errors


def dialogue_errors(scene, job, lines, body):
    from h3_rules.drama import D_BLOCK, expected_lines, norm_speech

    if not scene.get("scene_timeline") or not isinstance(
        scene["scene_timeline"].get("dialogue_events"), list
    ):
        return []
    expected = expected_lines(scene, job, lines)

    def lexical(text):
        return not re.fullmatch(r"[（\[【][^）\]】]*[）\]】]", text.strip())

    want = Counter(
        norm_speech(line["text"]) for line in expected.values() if lexical(line["text"])
    )
    got = Counter(norm_speech(t) for _, t in D_BLOCK.findall(body) if lexical(t))
    if got != want:
        return [
            f"E_DRAMA_SPEECH expected line IDs {list(expected)}, missing {dict(want - got)}, extra {dict(got - want)}"
        ]
    return []


def prompt_errors(root, plan, bodies):
    slots, errors = preview(root, plan)
    lines = {line["line_id"]: line for line in plan.get("dialogue_lines", [])}
    jobs = [(s, j) for s in plan["scenes"] for j in s["jobs"]]
    for (scene, job), body in zip(jobs, bodies):
        jid = job["job_id"]
        issues = dialogue_errors(scene, job, lines, body)
        if job.get("h3_mode") == "Ref2VA" and jid in slots:
            rows = slots[jid]
            issues += picture_errors(body, len(rows), rows)
        errors.extend(f"{jid}: {error}" for error in issues)
    return errors
