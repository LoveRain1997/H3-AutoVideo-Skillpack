"""Project the existing Scene clock to the actual Ref2VA input contract."""

from collections import Counter
import json
from pathlib import Path
import re
import sys

TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
from h3_rules.drama import _job_window
from h3_rules.syntax import TIME_RE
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
    try:
        from asset_requirements import derive_job_reference_ids
        derived = derive_job_reference_ids(plan, doc)
    except Exception:
        derived = {}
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
    # Per-Job scene view roles declared at Shot level (Shot.scene_views); a Job
    # only receives the scene reference views its own Shots ask for (default master).
    scene_views = {}
    for scene in plan.get("scenes", []):
        shots = scene.get("shots") or []
        by_id = {str(s.get("shot_id")): s for s in shots
                 if isinstance(s, dict) and s.get("shot_id")}
        jobs = scene.get("jobs") or []
        for job in jobs:
            jid = job.get("job_id")
            if not jid:
                continue
            refs = [str(s) for s in job.get("shot_refs", []) if isinstance(s, str)]
            covered = [by_id[r] for r in refs if r in by_id]
            if not covered and len(jobs) == 1:
                covered = [s for s in shots if isinstance(s, dict)]
            tokens = set()
            for shot in covered:
                declared = shot.get("scene_views") or ["master"]
                tokens.update(str(v) for v in declared if isinstance(v, str) and v)
            scene_views[jid] = sorted(tokens or ["master"])
    return dict(doc, assets=assets, _drama_visible=visibility(plan), _drama_scope=scopes,
                _drama_reference_jobs=inferred, _drama_scene_views=scene_views)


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
                    "asset_id",
                    "manifest_id",
                    "state_key",
                    "state_asset_ids",
                    "role",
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


def _strip_timestamp(text):
    return _TS_PREFIX.sub("", str(text or "")).strip()


def _leading_ts_ms(text):
    match = re.match(r"^[ \t]*At[ \t]+(\d{1,2}):(\d{2})\.(\d{3})\b", str(text or ""))
    if not match:
        return None
    return (int(match.group(1)) * 60 + int(match.group(2))) * 1000 + int(match.group(3))


def _compile_shots(body, scene, job):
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
    cuts = [(None, None)]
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
    last = 0
    for n, index in enumerate(headers):
        out.extend(lines[last:index])
        match = re.match(r"^([ \t]*)\[Shot[ \t]+\d+\][ \t]*(.*)$", lines[index])
        lead, rest = match.groups()
        rest = rest.strip()
        next_header = headers[n + 1] if n + 1 < len(headers) else len(lines)
        follow = lines[index + 1] if index + 1 < next_header else ""
        if n == 0:
            # The first header has no cut timestamp. Keep timed events on
            # their own line, including speech starting at the first frame.
            next_index = index + 1
            opening = rest or follow
            if (_leading_ts_ms(opening) == 0
                    and not re.search(r"<d>|\(S\d+\)", opening)):
                if not rest:
                    next_index += 1
                rest = _strip_timestamp(opening)
            separator = "\n" if TIME_RE.search(rest) or _leading_ts_ms(rest) is not None else " "
            out.append(f"{lead}[Shot 1]" + (separator + rest if rest else ""))
        else:
            cut, cut_ms = cuts[n]
            desc = _strip_timestamp(rest)
            next_index = index + 1
            # Absorb a separate timestamp line only when it is this shot's own
            # declared cut. Later timed dialogue events must keep their timecode.
            if (not desc and follow and _leading_ts_ms(follow) == cut_ms):
                desc = _strip_timestamp(follow)
                next_index = index + 2
            out.append(f"{lead}[Shot {n + 1}] At {cut}," + (f" {desc}" if desc else ""))
        last = next_index
    out.extend(lines[last:])
    return _replace_section(body, "detailed_description", "\n".join(out))


def _retention_word(row):
    role = str(row.get("role") or "").lower()
    if any(key in role for key in ("storyboard", "lineart", "blueprint", "planning")):
        return "weak_reference"
    if any(key in role for key in ("identity", "costume", "character", "subject")):
        return "fully_preserved"
    if any(key in role for key in ("scene", "location", "background", "world")):
        return "partially_preserved"
    return "weak_reference"


def _ensure_picture_sections(body, rows):
    if not rows:
        return body
    results = {}
    for section in ("subject_definitions", "retention_analysis"):
        text = _section(body, section)
        if text is None:
            results[section] = None
            continue
        present = set(positive_picture_refs(text))
        missing = [i for i in range(1, len(rows) + 1) if i not in present]
        if not missing:
            results[section] = text
            continue
        if section == "subject_definitions":
            lines = text.splitlines()
            for i in missing:
                row = rows[i - 1]
                ref = f"<Picture {i}>"
                binding = row.get("subject_binding")
                if binding:
                    index = next((k for k, line in enumerate(lines)
                                  if re.match(rf"^[ \t]*{re.escape(str(binding))}(?=\s|[:：—-]|$)", line)), None)
                    if index is not None:
                        lines[index] = lines[index].rstrip() + f" {ref}"
                    else:
                        lines.append(f"{binding}: {ref}")
                else:
                    lines.append(f"{ref} — reference.")
            results[section] = "\n".join(lines)
        else:
            lines = text.splitlines()
            for i in missing:
                row = rows[i - 1]
                who = row.get("subject_binding")
                label = f"{who} <Picture {i}>" if who else f"<Picture {i}>"
                lines.append(f"{label} — {_retention_word(row)}.")
            results[section] = "\n".join(lines)
    for section, text in results.items():
        if text is not None and text != _section(body, section):
            body = _replace_section(body, section, text)
    return body


def _compile_dialogue_and_voice(body, scene, job, rows, lines_map, profiles):
    from h3_rules.drama import D_BLOCK, expected_lines, norm_speech
    if not lines_map:
        return body
    target = ("detailed_description" if _section(body, "detailed_description") is not None
              else "integrated_multimodal_description")
    target_text = _section(body, target)
    if target_text is None:
        return body
    expected = expected_lines(scene, job, lines_map)
    if not expected:
        return body
    start, _ = _job_window(scene, job)
    events = _job_dialogue(scene, job)
    slots = speaker_slots(events, lines_map)
    subjects = {}
    for row in rows or []:
        cid = row.get("character_id")
        if cid and row.get("subject_binding") and cid not in subjects:
            subjects[cid] = row["subject_binding"]
    from build_drama_job_context import _job_shot_ids, _job_shots
    shots = _job_shots(scene, _job_shot_ids(job))
    headers = list(re.finditer(r"(?m)^[ \t]*\[Shot[ \t]+\d+\]", target_text))
    additions = {}
    speaker_roster = []
    voice_additions = []
    voiced_descriptions = set()
    haystack = " ".join(body.split()).casefold()
    present = Counter(norm_speech(text) for _, text in D_BLOCK.findall(body))
    event_by_line = {e.get("line_id"): e for e in events}
    for line_id in sorted(expected, key=lambda lid: event_by_line.get(lid, {}).get("start", 0)):
        line = expected[line_id]
        text = str(line.get("text") or "")
        if not text or re.fullmatch(r"[（\[【][^）\]】]*[）\]】]", text.strip()):
            continue
        cid = line.get("character_id")
        slot = slots.get(cid) or 1
        speaker = f"(S{slot})"
        subject = subjects.get(cid)
        who = f"{subject} {speaker}" if subject else speaker
        if present[norm_speech(text)]:
            present[norm_speech(text)] -= 1
        else:
            profile = profiles.get(line.get("voice_profile_id")) or {}
            language = line.get("language") or profile.get("language") or "Chinese"
            event = event_by_line.get(line_id)
            sentence = f"{who} speaks: <d>[{language}] {text}</d>"
            if event is not None:
                sentence = f"At {_h3_time(float(event['start']) - start)}, {sentence}"
            offset = len(target_text)
            if len(shots) > 1 and target == "detailed_description":
                matches = [n for n, shot in enumerate(shots) if event is not None
                           and shot.get("scene_start", start) <= event["start"] < shot.get("scene_end", start)]
                if len(headers) != len(shots) or len(matches) != 1:
                    raise ValueError(f"{job.get('job_id')}/{line_id}: 无法唯一定位台词所属 Shot，核对分镜时间和正文镜号。")
                if matches[0] + 1 < len(headers):
                    offset = headers[matches[0]+1].start()
            additions.setdefault(offset, []).append(sentence)
        profile = profiles.get(line.get("voice_profile_id")) or {}
        description = profile.get("voice_description")
        if isinstance(description, str) and description.strip():
            wording = " ".join(description.split()).rstrip(".。").casefold()
            if wording and not re.search(r"(?<!\w)" + re.escape(wording) + r"(?!\w)", haystack):
                if description not in voiced_descriptions:
                    voiced_descriptions.add(description)
                    voice_additions.append((who, description))
        if not any(item[0] == who for item in speaker_roster):
            speaker_roster.append((who,))
    if additions:
        for offset in sorted(additions, reverse=True):
            suffix = target_text[offset:]
            target_text = (target_text[:offset].rstrip() + "\n" + "\n".join(additions[offset])
                           + ("\n" + suffix if suffix else ""))
        body = _replace_section(body, target, target_text)
    if voice_additions:
        section = "subject_definitions" if _section(body, "subject_definitions") is not None else target
        text = _section(body, section) or ""
        extra = [f"{who} voice: {desc}" for who, desc in voice_additions]
        body = _replace_section(body, section, text.rstrip() + ("\n" if text.strip() else "") + "\n".join(extra))
    if expected and not re.search(r"\(S\d+\)", body):
        section = "subject_definitions" if _section(body, "subject_definitions") is not None else target
        text = _section(body, section) or ""
        roster = [f"{who} — speaker." for (who,) in speaker_roster]
        body = _replace_section(body, section, text.rstrip() + ("\n" if text.strip() else "") + "\n".join(roster))
    return body


def compile_prompt_body(body, *, scene, job, rows=None, lines_map=None, profiles=None):
    """Compile only deterministic prompt facts; never rewrite artistic prose."""
    body = _compile_shots(body, scene, job)
    if str(job.get("h3_mode") or "") == "Ref2VA":
        body = _ensure_picture_sections(body, rows or [])
    body = _compile_dialogue_and_voice(body, scene, job, rows or [],
                                       lines_map or {}, profiles or {})
    return body


def compile_project_prompts(root):
    """Compile existing prompts/jobNN.md files in place from the drama plan."""
    root = Path(root).resolve()
    plan_path = root / PLAN
    if not plan_path.is_file():
        return {"jobs": 0, "changed": []}
    plan = read_plan(root)
    if plan.get("schema_version") != "drama-director-plan/v2":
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
    """Stage deterministic changes only. A later error cannot leave a half-written batch."""
    slots, issues = pictures
    outputs = {}
    lines_map = {line["line_id"]: line for line in plan.get("dialogue_lines", [])
                 if isinstance(line, dict) and line.get("line_id")}
    profiles = {profile["voice_id"]: profile for profile in plan.get("voice_profiles", [])
                if isinstance(profile, dict) and profile.get("voice_id")}
    changed, total = [], 0
    for scene in plan.get("scenes", []):
        for job in scene.get("jobs", []):
            total += 1
            jid = job.get("job_id")
            path = root / f"prompts/job{total:02d}.md"
            if not jid or not path.is_file():
                continue
            if issues:
                raise ValueError("参考绑定未完成：" + "; ".join(map(str, issues)))
            if not path.resolve().is_relative_to(root) or path.is_symlink():
                raise ValueError(f"{jid}: 非工程提示词文件 {path}")
            text = path.read_text(encoding="utf-8-sig")
            marker = re.search(r"(?m)^## H3 BODY[ \t]*$", text)
            if not marker or len(re.findall(r"(?m)^## H3 BODY[ \t]*$", text)) != 1:
                continue
            body = text[marker.end():].strip("\n")
            compiled = compile_prompt_body(body, scene=scene, job=job,
                                           rows=slots.get(jid) or [],
                                           lines_map=lines_map, profiles=profiles)
            errors = dialogue_errors(scene, job, lines_map, compiled, slots.get(jid) or [])
            if errors:
                raise ValueError(f"{jid} ({path.name}): " + "; ".join(errors))
            if compiled != body:
                content = text[:marker.end()].rstrip("\n") + "\n" + compiled.strip("\n") + "\n"
                outputs[path.relative_to(root).as_posix()] = content.encode("utf-8")
                changed.append(jid)
    return outputs, {"jobs": total, "changed": changed}


def prompt_errors(root, plan, bodies):
    slots, errors = preview(root, plan)
    lines = {line["line_id"]: line for line in plan.get("dialogue_lines", [])}
    jobs = [(s, j) for s in plan["scenes"] for j in s["jobs"]]
    for (scene, job), body in zip(jobs, bodies):
        jid = job["job_id"]
        issues = dialogue_errors(scene, job, lines, body, slots.get(jid) or [])
        if job.get("h3_mode") == "Ref2VA" and jid in slots:
            rows = slots[jid]
            issues += picture_errors(body, len(rows), rows)
        errors.extend(f"{jid}: {error}" for error in issues)
    return errors
