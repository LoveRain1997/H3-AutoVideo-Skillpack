"""Project the existing Scene clock to the actual Ref2VA input contract."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
from h3_rules.drama import _job_window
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
            selected[job["job_id"]] = list(job.get("reference_ids") or [])
    # Job reference_ids is derived mechanically from director design and asset
    # relationships; legacy hand-written ids remain as an additional declaration.
    from asset_requirements import _job_views, derive_job_reference_ids
    views = _job_views(plan)
    explicit_identity = any(v["identity_selection"] for v in views.values())
    derived = derive_job_reference_ids(plan, doc, views=views)
    for jid, ids in derived.items():
        if jid not in selected:
            continue
        merged = list(selected[jid])
        for rid in ids:
            if rid not in merged:
                merged.append(rid)
        selected[jid] = merged
    # Legacy prose is not a selector. Join by unique source and role, never by
    # stripping REF-/CHAR- prefixes or guessing IDs from natural language.
    def link(row, field):
        return (str(row.get(field) or "").replace("\\", "/"), row.get("role"))
    references = [row for row in doc.get("references", []) if isinstance(row, dict)]
    candidates = Counter(link(row, "source") for row in assets if isinstance(row.get("role"), str))
    inferred = {}
    for i, asset in enumerate(assets):
        role = asset.get("role")
        reusable = (explicit_identity and isinstance(role, str) and role.startswith("identity")
                    and asset.get("character_id") and not asset.get("keyframe_control")
                    and asset.get("effective_scope") in (["all"], ["全片"], ["*"]))
        if not isinstance(role, str) or (asset.get("effective_scope") and not reusable):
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
        if reusable:
            # Narrow only this execution view, leaving the registered asset reusable.
            assets[i] = dict(asset, effective_scope=jobs, scope=jobs)
        elif jobs:
            inferred[i] = jobs
    # Per-Job scene view roles explicitly declared at Shot/Job level (scene_views);
    # never inject a default master view when the director did not declare it.
    scene_views = {}
    for scene in plan.get("scenes", []) or []:
        shots = scene.get("shots") or []
        by_id = {str(s.get("shot_id")): s for s in shots
                 if isinstance(s, dict) and s.get("shot_id")}
        jobs = scene.get("jobs") or []
        for job in jobs:
            jid = job.get("job_id")
            if not jid:
                continue
            refs = [str(s) for s in (job.get("shot_refs") or []) if isinstance(s, str)]
            covered = [by_id[r] for r in refs if r in by_id]
            if not covered and len(jobs) == 1:
                covered = [s for s in shots if isinstance(s, dict)]
            tokens = set()
            declared_job = job.get("scene_views") or []
            if isinstance(declared_job, list):
                tokens.update(str(v) for v in declared_job if isinstance(v, str) and v)
            for shot in covered:
                declared = shot.get("scene_views") or []
                if isinstance(declared, list):
                    tokens.update(str(v) for v in declared if isinstance(v, str) and v)
            scene_views[jid] = sorted(tokens)
    return dict(doc, assets=assets, _drama_visible=visibility(plan), _drama_scope=scopes,
                _drama_reference_jobs=inferred, _drama_scene_views=scene_views)


def read_plan(root):
    return json.loads((root / PLAN).read_text(encoding="utf-8-sig"))


def preview(root, plan, *, include_frame_conditions=False):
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
    scenes = [
        {"id": j["job_id"],
         "seconds": j.get("duration_seconds") if j.get("duration_seconds") is not None
         else j.get("seconds")}
        for s in plan.get("scenes") or [] for j in (s.get("jobs") or [])
    ]
    resolved, errors = build.resolve_reference_plan(
        scoped(doc, plan), scenes, engine or "comfyui", {}, root, preview=True
    )
    fields = (
        "picture_label",
        "file",
        "asset_id",
        "manifest_id",
        "state_key",
        "state_asset_ids",
        "role",
        "roles",
        "controls",
        "preserve",
        "forbid",
        "authority_dimensions",
        "character_id",
        "subject_binding",
        "type",
        "status",
        "source_job",
        "capture",
        "authority",
        "inherit_camera",
        "view_role",
        "view_id",
        "temporal_role",
        "keyframe_control",
    )

    def row(e):
        return {k: e[k] for k in fields if e.get(k) not in (None, "")}

    out = {
        jid: [row(e) for e in entries
              if Path(e["file"]).suffix.lower() not in build.NON_IMAGE_REF_EXTS]
        for jid, entries in resolved["slots"].items()
    }
    if include_frame_conditions:
        for jid, entries in (resolved.get("frame_conditions") or {}).items():
            out.setdefault(jid, []).extend(
                row(e) for e in entries
                if Path(e["file"]).suffix.lower() not in build.NON_IMAGE_REF_EXTS)
    return out, errors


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


def speaker_slots(events, lines):
    """Voice order in this Job, including a line already sounding at the cut."""
    slots = {}
    # Clipped events can share local t=0 with a new line. Use the original
    # clock and the same tie-break in both prompt and context compilation.
    for ev in sorted(events, key=lambda e: (e.get("scene_start", e.get("start", 0)),
                                            str(e.get("event_id", "")))):
        cid = (lines.get(ev.get("line_id")) or {}).get("character_id") or ev.get("character_id")
        if cid:
            slots.setdefault(cid, len(slots) + 1)
    return slots


def _job_dialogue(scene, job):
    start, end = _job_window(scene, job)
    events = (scene.get("scene_timeline") or {}).get("dialogue_events") or []
    return [ev for ev in events if isinstance(ev.get("start"), (int, float))
            and (start <= ev["start"] < end or ev["start"] < start < (ev.get("end") or 0))]


def dialogue_errors(scene, job, lines, body, rows=()):
    from h3_rules.drama import D_BLOCK, expected_lines, norm_speech

    errors = []
    residue = sorted(set(re.findall(r"\{(?:V|L)\}", body)))
    if residue:
        errors.append(f"E_DRAMA_PLACEHOLDER 未展开 {residue}，请用本 Job 的台词与声线原文。")
    if not scene.get("scene_timeline") or not isinstance(
        scene["scene_timeline"].get("dialogue_events"), list
    ):
        return errors
    for language, _text in D_BLOCK.findall(body):
        if not language.strip():
            errors.append("E_DRAMA_LANGUAGE dialogue tag is missing its authored language")
    expected = expected_lines(scene, job, lines)

    def lexical(text):
        return not re.fullmatch(r"[（\[【][^）\]】]*[）\]】]", text.strip())

    want = Counter(
        norm_speech(line["text"]) for line in expected.values() if lexical(line["text"])
    )
    got = Counter(norm_speech(t) for _, t in D_BLOCK.findall(body) if lexical(t))
    if got != want:
        errors.append(
            f"E_DRAMA_SPEECH expected line IDs {list(expected)}, missing {dict(want - got)}, extra {dict(got - want)}"
        )
    # Only bind an explicit single-speaker tag attached directly to a dialogue
    # block. Natural prose, collective voices and ambiguous cues stay with review.
    slots = speaker_slots(_job_dialogue(scene, job), lines)
    available = Counter((norm_speech(line["text"]), slots.get(line.get("character_id")))
                        for line in expected.values() if lexical(line["text"]))
    owners = {}
    for row in rows:
        if row.get("subject_binding") and row.get("character_id"):
            owners.setdefault(row["subject_binding"], set()).add(row["character_id"])
    by_slot = {slot: cid for cid, slot in slots.items()}
    for block in D_BLOCK.finditer(body):
        text = norm_speech(block[2])
        if text not in want:
            continue
        tag = re.search(r"(?:(<Subject \d+>)[ \t]+)?\(S(\d+)\)\s*(?:speaks\s*)?[:：]?\s*$",
                        body[max(0, block.start()-64):block.start()])
        if not tag:
            continue
        subject, slot = tag[1], int(tag[2])
        if subject in owners and slot in by_slot and by_slot[slot] not in owners[subject]:
            errors.append(f"E_DRAMA_SPEAKER {subject} 绑定 {sorted(owners[subject])}，"
                          f"与 (S{slot}) 的角色 {by_slot[slot]} 不符")
        key = (text, slot)
        if not available[key] and (text, None) not in available:
            ids = [lid for lid, line in expected.items() if norm_speech(line["text"]) == text]
            errors.append(f"E_DRAMA_SPEAKER (S{slot}) 与 {ids} 的 speaker_bindings 不符")
        else:
            available[key] -= 1
    return errors


def action_binding_errors(root, project=None):
    """Verify required action_storyboard references entered real model input slots.

    Facts only: compiled <Picture N>/input_slot, actual file and hash, not a
    first/last frame, not a native pin. No preview receipt, approval stamp or
    duplicate second ledger is consulted; the bound asset itself is authority.
    """
    root = Path(root).resolve()
    if project is None:
        try:
            project = json.loads((root / "project.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            return [{"code": "E_ACTION_REF_INVALID", "reason": f"cannot read project.json: {exc}"}]

    def required_moments(scene):
        ap = scene.get("action_previsualization")
        if not isinstance(ap, dict) or ap.get("status") != "required":
            return []
        delivery = ap.get("delivery") if isinstance(ap.get("delivery"), dict) else {}
        out = []
        for m in ap.get("moments") or []:
            if not isinstance(m, dict):
                continue
            md = m.get("delivery") if isinstance(m.get("delivery"), dict) else {}
            need = md.get("required_model_input", delivery.get("required_model_input", False))
            if need:
                out.append(m)
        return out

    need_scenes = [s for s in (project.get("scenes") or [])
                   if isinstance(s, dict) and required_moments(s)]
    if not need_scenes:
        return []
    issues = []

    def add(code, reason):
        issues.append({"code": code, "reason": reason})

    res_name = (project.get("reference_resolution") or {}).get("file")
    resolution = None
    if not res_name:
        add("E_ACTION_REF_MISSING",
            "project.json has no reference_resolution file; cannot verify action storyboard input slots")
    else:
        rp = root / res_name
        if not rp.is_file():
            add("E_ACTION_REF_MISSING", f"reference-resolution missing: {res_name}")
        else:
            try:
                resolution = json.loads(rp.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError) as exc:
                add("E_ACTION_REF_INVALID", f"reference-resolution unreadable: {exc}")
    segments = (resolution or {}).get("segments") if isinstance(resolution, dict) else {}
    segments = segments if isinstance(segments, dict) else {}
    manifest_path = root / "assets" / "manifest.json"
    manifest_by_id = {}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig")) if manifest_path.is_file() else {}
        manifest_by_id = {str(a.get("asset_id")): a for a in (manifest.get("assets") or [])
                          if isinstance(a, dict) and a.get("asset_id")}
    except (OSError, ValueError):
        manifest_by_id = {}

    def is_action(entry):
        if not isinstance(entry, dict):
            return False
        roles = {entry.get("role"), *(entry.get("roles") or [])}
        return "action_storyboard" in roles

    for scene in need_scenes:
        sid = str(scene.get("id"))
        entries = (segments.get(sid) or {}).get("references") or []
        entries = entries if isinstance(entries, list) else []
        acts = [e for e in entries if is_action(e)]
        if not acts:
            add("E_ACTION_REF_MISSING",
                f"段 {sid}: complex action storyboard reference is not bound into model input "
                "(action_previsualization requires action_storyboard, but reference-resolution has none); "
                "generate or reuse an action breakdown sheet, register it through the asset mechanism "
                "as an action_storyboard reference, then rebuild")
            continue
        ref_files_list = [str(x) for x in (scene.get("ref_files") or [])]
        ref_files = set(ref_files_list)
        pins = scene.get("pins") if isinstance(scene.get("pins"), list) else None
        for e in acts:
            aid = e.get("asset_id") or e.get("picture_label") or "<action_storyboard>"
            label = str(e.get("picture_label") or "")
            if not re.fullmatch(r"<Picture\s+\d+>", label):
                add("E_ACTION_REF_INPUT",
                    f"段 {sid}: action storyboard reference {aid} has no compiled <Picture N> label "
                    f"(got {label or 'none'})")
            if not str(e.get("input_slot") or "").strip():
                add("E_ACTION_REF_INPUT",
                    f"段 {sid}: action storyboard reference {aid} has no compiled input_slot")
            if e.get("status") == "pending" or not e.get("file"):
                add("E_ACTION_REF_INPUT",
                    f"段 {sid}: action storyboard reference {aid} must be a real static image, not a pending slot")
                continue
            if e.get("keyframe_control") == "native_keyframe":
                add("E_ACTION_REF_INPUT",
                    f"段 {sid}: action storyboard reference {aid} cannot be native_keyframe")
            ef = str(e["file"])
            if ef in (str(scene.get("first_frame") or ""), str(scene.get("last_frame") or "")):
                add("E_ACTION_REF_INPUT",
                    f"段 {sid}: action storyboard reference {aid} cannot occupy first_frame/last_frame")
            if ef not in ref_files:
                add("E_ACTION_REF_INPUT",
                    f"段 {sid}: action storyboard reference {aid} is not in this scene's ref_files "
                    "(it will not be uploaded to the model input)")
            elif pins:
                slot_i = ref_files_list.index(ef)
                if slot_i < len(pins) and str(pins[slot_i]).strip().lower() not in ("none", "", "null"):
                    add("E_ACTION_REF_INPUT",
                        f"段 {sid}: action storyboard reference {aid} ({ef}) is written as native "
                        f"pin={pins[slot_i]!r}; action storyboard may only be a soft reference")
            p = root / ef
            if not p.is_file():
                add("E_ACTION_REF_MISSING",
                    f"段 {sid}: action storyboard reference file missing: {e['file']}")
                continue
            try:
                actual = hashlib.sha256(p.read_bytes()).hexdigest()
            except OSError as exc:
                add("E_ACTION_REF_MISSING", f"段 {sid}: cannot read action storyboard reference {ef}: {exc}")
                continue
            if e.get("file_sha256") and e.get("file_sha256") != actual:
                add("E_ACTION_REF_INVALID",
                    f"段 {sid}: action storyboard reference {aid} file hash differs from reference-resolution "
                    f"({e['file']}); rebuild reference-resolution")
            asset = manifest_by_id.get(str(e.get("asset_id") or ""))
            if asset and asset.get("sha256") and asset.get("sha256") != actual:
                add("E_ACTION_REF_INVALID",
                    f"段 {sid}: action storyboard reference {aid} file differs from registered asset "
                    "manifest hash")
    return issues


def build_dialogue_errors(plan, scenes, entries_by_seg=None):
    """Validate the actual compiled body against its Job, even without pictures."""
    from drama_timeline import dialogue_binding_errors
    from h3_rules.syntax import parse_subjects
    if plan.get("schema_version") != "drama-director-plan/v2":
        return []
    errors = [f"{row['path']}: {row['message']}" for row in dialogue_binding_errors(plan)]
    lines = {row["line_id"]: row for row in plan.get("dialogue_lines", [])}
    jobs = {job["job_id"]: (scene, job) for scene in plan["scenes"] for job in scene["jobs"]}
    for compiled in scenes:
        jid = compiled["id"]
        if jid not in jobs:
            errors.append(f"{jid}: task/drama/drama-plan.json 缺少对应 Job")
            continue
        scene, job = jobs[jid]
        body = compiled.get("prompt") or ""
        rows = (entries_by_seg or {}).get(jid) or []
        errors.extend(f"{jid}: {issue}" for issue in dialogue_errors(scene, job, lines, body, rows))
        subjects = parse_subjects(body)
        if subjects.undefined_refs or subjects.duplicates:
            errors.append(f"{jid}: E_LABEL_ROLE undefined Subject {subjects.undefined_refs}, "
                          f"duplicate {subjects.duplicates}")
    return errors


_SECTION_NAMES = ("subject_definitions", "summary", "retention_analysis",
                  "detailed_description", "integrated_multimodal_description",
                  "overall_soundscape", "non_diegetic_music")
_SECTION_RE = re.compile(
    r"(?m)^[ \t]*(" + "|".join(_SECTION_NAMES) + r")[ \t]*[:：][ \t]*")
_TS_PREFIX = re.compile(r"^[ \t]*At[ \t]+\d{1,2}:\d{2}\.\d{3}[ \t]*[,;:—-]?[ \t]*")


def _section(body, name):
    matches = list(_SECTION_RE.finditer(body))
    for i, match in enumerate(matches):
        if match.group(1) != name:
            continue
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        return body[match.end():end].strip("\n")
    return None


def _replace_section(body, name, content):
    matches = list(_SECTION_RE.finditer(body))
    for i, match in enumerate(matches):
        if match.group(1) != name:
            continue
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        prefix = body[:match.end()].rstrip(" \t")
        suffix = body[end:]
        return prefix + "\n" + content.strip("\n") + ("\n" if suffix else "") + suffix
    return body


def _h3_time(seconds):
    ms = int(round(float(seconds) * 1000))
    return f"{ms // 60000:02d}:{(ms % 60000) // 1000:02d}.{ms % 1000:03d}"


def _compile_shots(body, scene, job):
    """Write the canonical Scene-clock time on existing Shot headers only.

    Never merges lines, rewrites prose, strips authored text, or adds a shot.
    If the author already wrote the correct timestamp, the header is unchanged.
    """
    detail = _section(body, "detailed_description")
    if detail is None:
        return body
    from build_drama_job_context import _job_shot_ids, _job_shots
    shots = _job_shots(scene, _job_shot_ids(job))
    if not shots:
        return body
    lines = detail.splitlines()
    headers = [i for i, line in enumerate(lines)
               if re.match(r"^[ \t]*\[Shot[ \t]+\d+\]", line)]
    if len(headers) != len(shots):
        return body
    start, _end = _job_window(scene, job)
    jid = str(job.get("job_id") or "?")
    cuts = [("00:00.000", 0)]
    previous_ms = 0
    for n, shot in enumerate(shots[1:], 1):
        scene_start = shot.get("scene_start")
        if not isinstance(scene_start, (int, float)) or isinstance(scene_start, bool):
            sid = shot.get("shot_id") or f"#{n + 1}"
            raise ValueError(f"{jid}: shot {sid} has no numeric scene_start; cannot compile shot timecode")
        cut = float(scene_start) - start
        cut_ms = int(round(cut * 1000))
        if cut_ms <= previous_ms:
            sid = shot.get("shot_id") or f"#{n + 1}"
            raise ValueError(f"{jid}: shot {sid} cut {cut:.3f}s must be strictly positive and increasing")
        cuts.append((_h3_time(cut), cut_ms))
        previous_ms = cut_ms
    out = []
    for i, line in enumerate(lines):
        if i not in headers:
            out.append(line)
            continue
        n = headers.index(i)
        match = re.match(r"^([ \t]*\[Shot[ \t]+\d+\])[ \t]*(.*)$", line)
        header, rest = match.groups()
        cut, cut_ms = cuts[n]
        if n == 0:
            # H3 native syntax: Shot 1 has no cut timestamp. A leading zero
            # timestamp with plain prose is the old cut prefix and is removed;
            # a timed event (speaker/dialogue or non-zero clock) is authored
            # content and moves verbatim to its own line.
            lead = re.match(r"^At[ \t]+(\d{1,2}):(\d{2})\.(\d{3})[ \t]*[,;:—-]?[ \t]*", rest)
            lead_ms = ((int(lead.group(1)) * 60 + int(lead.group(2))) * 1000
                       + int(lead.group(3))) if lead else None
            if lead_ms == 0 and not re.search(r"<d>|\(S\d+\)", rest):
                prose = rest[lead.end():]
                out.append(header + (f" {prose}" if prose else ""))
            elif _TS_PREFIX.match(rest) or re.search(r"\bAt[ \t]+\d", rest):
                out.append(header)
                out.append(rest)
            else:
                out.append(header + (f" {rest}" if rest else ""))
            continue
        # Later Shot headers carry their Scene-clock cut time. Only that leading
        # timestamp token is normalized; the remaining authored prose is verbatim.
        prose = _TS_PREFIX.sub("", rest, count=1).lstrip()
        out.append(f"{header} At {cut}," + (f" {prose}" if prose else ""))
    return _replace_section(body, "detailed_description", "\n".join(out))


def _ensure_picture_sections(body, rows):
    """Bind explicit subject labels to actual Picture slots only.

    Slot mapping is mechanical and allowed; inventing descriptions or
    retention verdicts for a missing author line is artistic placeholder
    generation and is deliberately left to the prompt audit.
    """
    if not rows:
        return body
    section = "subject_definitions"
    text = _section(body, section)
    if text is None:
        return body
    present = set(positive_picture_refs(text))
    missing = [i for i in range(1, len(rows) + 1) if i not in present]
    if not missing:
        return body
    lines = text.splitlines()
    changed = False
    for i in missing:
        row = rows[i - 1]
        binding = row.get("subject_binding")
        if not binding:
            continue
        ref = f"<Picture {i}>"
        index = next((k for k, line in enumerate(lines)
                      if re.match(rf"^[ \t]*{re.escape(str(binding))}(?=\s|[:：—-]|$)", line)), None)
        if index is not None:
            lines[index] = lines[index].rstrip() + f" {ref}"
        else:
            lines.append(f"{binding}: {ref}")
        changed = True
    return _replace_section(body, section, "\n".join(lines)) if changed else body


def compile_prompt_body(body, *, scene, job, rows=None, lines_map=None, profiles=None):
    """Compile only execution facts: Scene-clock Shot timecodes and mechanical
    subject-label to Picture-slot binding. Dialogue, voice prose, performance,
    continuity, compression and stylistic structure are authored by the AI in
    the native H3 prompt, never inserted or rewritten here."""
    body = _compile_shots(body, scene, job)
    if str(job.get("h3_mode") or "") == "Ref2VA":
        body = _ensure_picture_sections(body, rows or [])
    return body


def job_prompt_rel(job, fallback_index):
    """Resolve a job's source prompt path (explicit prompt_path/prompt_file or jobNN default)."""
    rel = ((job or {}).get("prompt_path") or (job or {}).get("prompt_file")
           or f"prompts/job{int(fallback_index):02d}.md")
    rel = str(rel).strip().replace("\\", "/")
    p = Path(rel)
    if not rel or p.is_absolute() or ".." in p.parts or re.match(r"^[A-Za-z]:", rel):
        raise ValueError(f"非法 prompt_file 相对路径：{rel!r}")
    return p.as_posix()


def _replace_h3_body(text, compiled_body):
    marker = re.search(r"(?m)^## H3 BODY[ \t]*$", text)
    if not marker or len(re.findall(r"(?m)^## H3 BODY[ \t]*$", text)) != 1:
        return text
    return text[:marker.end()].rstrip("\n") + "\n" + compiled_body.strip("\n") + "\n"


def compile_job_prompt_text(text, *, scene, job, rows=None, lines_map=None, profiles=None):
    """Pure full-markdown compilation. Locates ## H3 BODY, compiles only execution fields."""
    marker = re.search(r"(?m)^## H3 BODY[ \t]*$", text)
    if not marker or len(re.findall(r"(?m)^## H3 BODY[ \t]*$", text)) != 1:
        return text
    body = text[marker.end():].strip("\n")
    compiled_body = compile_prompt_body(body, scene=scene, job=job, rows=rows,
                                        lines_map=lines_map, profiles=profiles)
    return _replace_h3_body(text, compiled_body)


COMPILED_PROMPTS_DIR = "task/generation/compiled-prompts"


def compile_project_prompts(root):
    """Write derived compiled prompt copies under task/generation/compiled-prompts/.

    Source prompts/*.md authored by the AI are never modified in place.
    """
    root = Path(root).resolve()
    plan_path = root / PLAN
    if not plan_path.is_file():
        return {"jobs": 0, "changed": []}
    plan = read_plan(root)
    if not plan.get("scenes"):
        return {"jobs": 0, "changed": []}
    from drama_timeline import dialogue_binding_errors
    conflicts = dialogue_binding_errors(plan)
    if conflicts:
        raise ValueError("; ".join(f"{item['path']}: {item['message']}" for item in conflicts))
    from artifact_compiler import _atomic_commit
    outputs, result = prompt_changes(root, plan, preview(root, plan))
    _atomic_commit(root, outputs)
    return result


def prompt_changes(root, plan, pictures):
    """Stage derived compiled prompt copies (never source prompts/*.md).

    Pure and deterministic: validates dialogue bindings on the compiled result and
    stages all derived copies for atomic commit. Later error leaves no half batch.
    """
    slots, issues = pictures if pictures is not None else ({}, [])
    slots = slots or {}
    root = Path(root).resolve()
    outputs = {}
    lines_map = {line["line_id"]: line for line in plan.get("dialogue_lines") or []
                 if isinstance(line, dict) and line.get("line_id")}
    profiles = {profile["voice_id"]: profile for profile in plan.get("voice_profiles") or []
                if isinstance(profile, dict) and profile.get("voice_id")}
    all_jobs = [(s, j) for s in plan.get("scenes") or [] if isinstance(s, dict)
                for j in (s.get("jobs") or []) if isinstance(j, dict)]
    changed, total = [], 0
    for scene, job in all_jobs:
        total += 1
        jid = job.get("job_id")
        rel = job_prompt_rel(job, total)
        path = (root / rel).resolve()
        if not path.is_relative_to(root) or path.is_symlink():
            raise ValueError(f"{jid}: 非工程提示词文件 {path}")
        if not path.is_file():
            if job.get("prompt_path") or job.get("prompt_file"):
                raise ValueError(f"{jid}: 声明的提示词文件不存在 {rel}")
            continue
        if not jid:
            continue
        if issues and str(job.get("h3_mode") or "") == "Ref2VA":
            raise ValueError("参考绑定未完成：" + "; ".join(map(str, issues)))
        text = path.read_text(encoding="utf-8-sig")
        marker = re.search(r"(?m)^## H3 BODY[ \t]*$", text)
        if not marker or len(re.findall(r"(?m)^## H3 BODY[ \t]*$", text)) != 1:
            continue
        body = text[marker.end():].strip("\n")
        rows = slots.get(jid) or []
        compiled = compile_prompt_body(body, scene=scene, job=job,
                                       rows=rows, lines_map=lines_map, profiles=profiles)
        errors = dialogue_errors(scene, job, lines_map, compiled, rows)
        if errors:
            raise ValueError(f"{jid} ({Path(rel).name}): " + "; ".join(errors))
        content = _replace_h3_body(text, compiled)
        data = content.encode("utf-8")
        name = Path(rel).name
        out_rel = f"{COMPILED_PROMPTS_DIR}/{name}"
        if out_rel in outputs:
            out_rel = f"{COMPILED_PROMPTS_DIR}/{total:02d}-{name}"
        outputs[out_rel] = data
        derived = root / out_rel
        if not derived.is_file() or derived.read_bytes() != data:
            changed.append(jid)
    return outputs, {"jobs": total, "changed": changed}


def prompt_errors(root, plan, bodies):
    slots, errors = preview(root, plan)
    lines = {line["line_id"]: line for line in plan.get("dialogue_lines") or []
             if isinstance(line, dict) and line.get("line_id")}
    jobs = [(s, j) for s in plan.get("scenes") or [] for j in s.get("jobs") or []]
    for (scene, job), body in zip(jobs, bodies):
        jid = job["job_id"]
        issues = dialogue_errors(scene, job, lines, body, slots.get(jid) or [])
        if job.get("h3_mode") == "Ref2VA" and jid in slots:
            rows = slots[jid]
            issues += picture_errors(body, len(rows), rows)
        errors.extend(f"{jid}: {error}" for error in issues)
    return errors
