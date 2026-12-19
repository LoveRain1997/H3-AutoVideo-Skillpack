#!/usr/bin/env python3
"""Real-image storyboard preview through the registered image-engine adapter.

Reads the built project and never edits formal video assets. Rendering resolves
the project's registered `visual.image_generation` backend; Qwen is one
implementation, not a hardcoded requirement.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import tempfile
import uuid
from datetime import datetime, timezone

REPO = Path(__file__).resolve().parents[1]
import sys  # noqa: E402
sys.path.insert(0, str(REPO / "tools"))
import image_engine_adapter as iea  # noqa: E402
FIELDS = re.compile(r"(?im)^\s*(subject_definitions|summary|retention_analysis|detailed_description|integrated_multimodal_description|overall_soundscape|non_diegetic_music)\s*[:：][ \t]*")
SHOTS = re.compile(r"(?m)^\s*\[Shot\s+(\d+)\][ \t]*([^\n]*)")
RATIOS = {"1:1": "1:1 (Square)", "3:2": "3:2 (Photo)", "4:3": "4:3 (Standard)",
          "16:9": "16:9 (Widescreen)", "21:9": "21:9 (Ultrawide)",
          "2:3": "2:3 (Portrait Photo)", "3:4": "3:4 (Portrait Standard)",
          "9:16": "9:16 (Portrait Widescreen)"}
MIN_PREVIEW_SIDE = 256
APPROVED_PATH = Path("task") / "storyboard-preview.json"


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def sha(path):
    with Path(path).open("rb") as f:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def image_size(path):
    """Return (width, height) using only the file header; never load pixels."""
    path = Path(path)
    with path.open("rb") as f:
        head = f.read(32)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            if len(head) < 24 or head[12:16] != b"IHDR":
                raise ValueError("invalid PNG header")
            return struct.unpack(">II", head[16:24])
        if head[:2] == b"\xff\xd8":
            f.seek(2)
            data = f.read()
            i = 0
            while i + 3 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                i += 2
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    continue
                if i + 2 > len(data):
                    break
                seglen = struct.unpack(">H", data[i:i + 2])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    if i + 7 > len(data):
                        break
                    h, w = struct.unpack(">HH", data[i + 3:i + 7])
                    return w, h
                i += max(2, seglen)
            raise ValueError("invalid JPEG header")
        if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            chunk = head[12:16]
            if chunk == b"VP8X" and len(head) >= 30:
                return (int.from_bytes(head[24:27], "little") + 1,
                        int.from_bytes(head[27:30], "little") + 1)
        raise ValueError("unsupported or truncated image header")


def _key(job, shot):
    return f"{safe_id(job)}-shot{int(shot):02d}"


def split_prompt(body):
    heads = list(FIELDS.finditer(body))
    return {m.group(1).lower(): body[m.end():heads[i+1].start() if i+1 < len(heads) else len(body)].strip()
            for i, m in enumerate(heads)}


def shot_blocks(body):
    fields = split_prompt(body)
    visual = fields.get("detailed_description") or fields.get("integrated_multimodal_description")
    if not visual:
        raise ValueError("Missing H3 visual field; rebuild from the authoritative prompt")
    marks = list(SHOTS.finditer(visual))
    if not marks:
        return fields, {1: {"start": "segment entry", "source": visual}}
    out = {}
    for i, m in enumerate(marks):
        n = int(m.group(1))
        if n in out:
            raise ValueError(f"Duplicate Shot {n}")
        out[n] = {"start": m.group(2).strip() or ("segment entry" if n == 1 else "see source"),
                  "source": visual[m.start():marks[i+1].start() if i+1 < len(marks) else len(visual)].strip()}
    return fields, out


def ref_paths(root, project, scene):
    """Follow Runner's ordering, including the reference-resolution override.

    Pending runtime refs (previous generated video frames) have no real file before
    video generation.  They remain explicit preview_pending slots; render() requires
    an explicit preview-only stand-in and records it without editing formal refs.
    """
    resolution_file = (project.get("reference_resolution") or {}).get("file")
    if resolution_file:
        resolution = root / resolution_file
        entries = ((read_json(resolution).get("segments") or {}).get(scene["id"]) or {}).get("references") or []
        paths = list(scene.get("ref_files") or [])
        if entries:
            refs = []
            for i, entry in enumerate(entries, 1):
                if entry.get("status") == "pending":
                    refs.append({"slot": i, "status": "preview_pending",
                                 "source_job": entry.get("source_job"),
                                 "file": None, "sha256": None,
                                 "role": entry.get("role"),
                                 "capture": entry.get("capture") or {"mode": "end"},
                                 "authority": entry.get("authority") or [],
                                 "inherit_camera": bool(entry.get("inherit_camera"))})
                    continue
                name = entry.get("file") or (paths[i - 1] if i - 1 < len(paths) else None)
                if not name:
                    raise ValueError(f"{scene['id']}: reference slot {i} has no file")
                path = root / name
                if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".bmp") or not path.is_file():
                    raise ValueError(f"{scene['id']}: image slot {i} missing or not an image: {name}")
                refs.append({"slot": i, "file": str(name), "sha256": sha(path)})
            if len(refs) > 16:
                raise ValueError("Preview image backend supports at most 16 reference slots; do not silently truncate")
            return refs
    else:
        assets = {a["id"]: a for a in project.get("assets") or []}
        paths = []
        for aid in scene.get("ref_assets") or []:
            asset = assets.get(aid)
            if asset is None:
                raise ValueError(f"{scene['id']}: unknown asset {aid}")
            paths.append(asset.get("file") or f"assets/{asset.get('kind', 'asset')}/{aid}.png")
        paths.extend(scene.get("ref_files") or [])
    if len(paths) > 16:
        raise ValueError("Preview image backend supports at most 16 reference slots; do not silently truncate")
    refs = []
    for i, name in enumerate(paths, 1):
        path = root / name
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".bmp") or not path.is_file():
            raise ValueError(f"{scene['id']}: image slot {i} missing or not an image: {name}")
        refs.append({"slot": i, "file": str(name), "sha256": sha(path)})
    return refs


def packet(root, project, scene, number, moment="entry"):
    if moment not in ("entry", "hero", "exit"):
        raise ValueError("Unknown preview moment")
    fields, shots = shot_blocks(scene["prompt"])
    if number not in shots:
        raise ValueError(f"{scene['id']}: no Shot {number}")
    refmap = root / "task/reference-map.json"
    resolution_file = (project.get("reference_resolution") or {}).get("file")
    ratio = (scene.get("output") or {}).get("aspect_ratio") or (project.get("output") or {}).get("aspect_ratio")
    ratio = str(ratio or "").split(" ", 1)[0]
    return {"purpose": "preview_only", "job": scene["id"], "shot": number, "moment": moment,
            "prompt_sha256": hashlib.sha256(scene["prompt"].encode()).hexdigest(),
            "reference_map_sha256": sha(refmap) if refmap.is_file() else None,
            "reference_resolution_sha256": sha(root / resolution_file) if resolution_file else None,
            "ratio": ratio, "references": ref_paths(root, project, scene),
            "native_frames": {k: {"file": scene[k], "sha256": sha(root / scene[k])} for k in ("first_frame", "last_frame") if scene.get(k)},
            "subject_definitions": fields.get("subject_definitions", ""),
            "retention_analysis": fields.get("retention_analysis", ""),
            "shot_source": shots[number],
            "instruction": "Director: choose the requested instant within this shot (entry=start, hero=one important pose, exit=end). Read the existing storyboard/plan and reference-map. Write one continuous static image prompt paragraph: reference authority, visible pose and relative positions, expression, framing, camera position/height/direction, light and composition. Use <image1> etc. in original input order (or <Picture N>, which the compiler converts). Resolve Subject identities in natural language. No temporal choreography, audio, dialogue, lyrics, camera paths or internal labels. If ambiguous, resolve with the director before rendering. Do not invent identity, costume, set or focal length."}


def expected_shots(project):
    rows = []
    for scene in project.get("scenes") or []:
        _, shots = shot_blocks(scene["prompt"])
        for n in sorted(shots):
            rows.append({"job": scene["id"], "shot": n, "key": _key(scene["id"], n)})
    return rows


def compile_image_prompt(text, count):
    """Compile an AI-authored static description; do not infer pose/camera from verbs."""
    text = re.sub(r"<Picture\s+(\d+)>", lambda m: f"<image{int(m.group(1))}>", text, flags=re.I)
    if re.search(r"<\/?(?:Subject\b|Audio\b|Video\b|d(?:\s|>))|\[Shot\s+\d+\]|\b(?:ENTRY|HERO|EXIT)\s*:", text, re.I) or FIELDS.search(text):
        raise ValueError("Unconverted H3/internal structure: supply one static natural-language image description")
    for match in re.finditer(r"<image(\d+)>", text, re.I):
        if not 1 <= int(match.group(1)) <= count:
            raise ValueError(f"Unbound image reference {match.group(0)}")
    text = re.sub(r"<image(\d+)>", lambda m: f"<image{int(m.group(1))}>", text, flags=re.I)
    text = " ".join(text.split())
    if not text:
        raise ValueError("Supply the director's reviewed static image prompt")
    return text


def safe_id(value):
    if not re.fullmatch(r"[A-Za-z0-9._-]+", value) or value in (".", ".."):
        raise ValueError(f"Unsafe Job id: {value!r}")
    return value


def prepare(root, project, out, jobs, shot, moment="entry"):
    scenes = project.get("scenes") or []
    by_id = {s["id"]: s for s in scenes}
    chosen = jobs or list(by_id)
    if not chosen or len(by_id) != len(scenes) or len(set(chosen)) != len(chosen):
        raise ValueError("Empty or duplicate Job list")
    rows = []
    for jid in chosen:
        scene = by_id[jid]
        numbers = list(shot_blocks(scene["prompt"])[1]) if shot == "all" else [int(shot)]
        for n in numbers:
            rows.append((f"{_key(jid, n)}.json", packet(root, project, scene, n, moment)))
    out.mkdir(parents=True, exist_ok=False)
    for name, row in rows:
        (out / name).write_text(json.dumps(row, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raw = "\n\n".join(v for v in (row["subject_definitions"], row["retention_analysis"], row["shot_source"]["source"]) if v)
        (out / name.replace(".json", ".raw.txt")).write_text(raw, encoding="utf-8")
    return rows


def render(root, project, path, prompt_path, out, base=None, seed=336, ratio=None,
           runtime_preview=None, image_engine=None):
    saved = read_json(path)
    scene = next(s for s in project["scenes"] if s["id"] == saved["job"])
    current = packet(root, project, scene, saved["shot"], saved.get("moment", "entry"))
    if current != saved:
        raise ValueError("Preview source changed; rebuild/prepare and re-review")
    prompt = compile_image_prompt(prompt_path.read_text(encoding="utf-8-sig"), len(current["references"]))
    ratio = ratio or current["ratio"]
    if ratio not in RATIOS:
        raise ValueError("Specify the intended image aspect ratio explicitly")
    if seed < 0:
        raise ValueError("Use a fixed nonnegative preview seed")
    backend = iea.resolve_backend(project, image_engine)
    out.mkdir(parents=True, exist_ok=False)
    (out / "source.json").write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "image-prompt.txt").write_text(prompt, encoding="utf-8")
    substitutions = []
    staged_refs = []
    with tempfile.TemporaryDirectory(prefix="h3-preview-") as temp:
        for ref in current["references"]:
            if ref.get("status") == "preview_pending":
                source_job = ref.get("source_job")
                mode = (ref.get("capture") or {}).get("mode") or "end"
                substitute = ((runtime_preview or {}).get((source_job, mode))
                              or (runtime_preview or {}).get(source_job))
                if not substitute:
                    raise ValueError(
                        f"{scene['id']}: runtime slot <Picture {ref['slot']}> needs preview-only stand-in "
                        f"from {source_job}; supply --runtime-preview {source_job}=PATH or run render-all in Job order")
                src = Path(substitute).resolve()
                if not src.is_file():
                    raise ValueError(f"{scene['id']}: runtime preview stand-in missing: {src}")
                if not src.is_relative_to((root / "previews" / "storyboard").resolve()):
                    raise ValueError(f"{scene['id']}: runtime preview stand-in must be an earlier storyboard preview "
                                     "under previews/storyboard")
                try:
                    src_rel = str(src.relative_to(root))
                except ValueError:
                    src_rel = str(src)
                substitutions.append({"slot": ref["slot"], "source_job": source_job,
                                      "capture": ref.get("capture"), "file": src_rel,
                                      "sha256": sha(src), "purpose": "preview_only_runtime_standin"})
            else:
                src = root / ref["file"]
            dst = Path(temp) / f"preview_{uuid.uuid4().hex}_{ref['slot']}{src.suffix.lower()}"
            shutil.copyfile(src, dst)
            if sha(dst) != ref["sha256"]:
                raise ValueError("Reference changed while staging")
            staged_refs.append({"slot": ref["slot"], "file": dst})
        workflow_out = out / "image-workflow.api.json"
        iea.render_preview(backend, prompt_file=out / "image-prompt.txt", out_dir=out,
                           references=staged_refs, seed=seed, aspect_ratio=RATIOS[ratio],
                           workflow_out=workflow_out, base=base)
    images = [{"file": p.name, "sha256": sha(p)} for p in sorted(out.iterdir())
              if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and p.stat().st_size]
    if not images:
        raise ValueError("No nonempty image output")
    for item in images:
        w, h = image_size(out / item["file"])
        if min(w, h) < MIN_PREVIEW_SIDE:
            raise ValueError(f"Preview image too small ({w}x{h}); placeholder output is not a storyboard still")
    workflow = workflow_out if workflow_out.is_file() else out / "render-request.json"
    (out / "preview-run.json").write_text(json.dumps({"purpose": "preview_only", "seed": seed,
        "aspect_ratio": ratio,
        "engine": backend["engine"],
        "implementation_id": backend["implementation_id"],
        "workflow_sha256": sha(workflow) if workflow.is_file() else None,
        "image_prompt_sha256": sha(out / "image-prompt.txt"),
        "runtime_preview_substitutions": substitutions,
        "images": images}, indent=2), encoding="utf-8")


def _packets_in_order(draft):
    project_packets = []
    for path in sorted(Path(draft).glob("*.json")):
        doc = read_json(path)
        if doc.get("purpose") != "preview_only" or "job" not in doc or "shot" not in doc:
            continue
        project_packets.append((path, doc))
    return project_packets


def render_all(root, project, draft, out, base=None, seed=336, prompt_dir=None,
               image_engine=None):
    draft = Path(draft).resolve()
    prompt_dir = Path(prompt_dir).resolve() if prompt_dir else draft
    packets = _packets_in_order(draft)
    if not packets:
        raise ValueError("No preview packets found in --draft")
    order = {s["id"]: i for i, s in enumerate(project.get("scenes") or [])}
    packets.sort(key=lambda item: (order.get(item[1]["job"], 10**9), int(item[1]["shot"])))
    missing = [p for p, _ in packets if not (prompt_dir / (p.stem + ".txt")).is_file()]
    if missing:
        raise ValueError("Missing still prompts (write one static image paragraph per packet): "
                         + ", ".join(p.stem + ".txt" for p in missing))
    out = Path(out).resolve()
    if out.exists():
        raise FileExistsError(out)
    seen_jobs = set()
    for path, doc in packets:
        for ref in doc.get("references") or []:
            if ref.get("status") == "preview_pending":
                source_job = ref.get("source_job")
                if source_job not in seen_jobs and source_job != doc["job"]:
                    raise ValueError(f"{path.stem}: pending runtime slot needs preview from {source_job}; "
                                     "include that earlier Job in this render-all or render it first")
        seen_jobs.add(doc["job"])
    runtime_map = {}
    rendered = []
    for path, doc in packets:
        child = out / path.stem
        render(root, project, path, prompt_dir / (path.stem + ".txt"), child, base, seed,
               runtime_preview=runtime_map, image_engine=image_engine)
        run = read_json(child / "preview-run.json")
        image = child / run["images"][0]["file"]
        job = doc["job"]
        runtime_map.setdefault((job, "start"), image)
        runtime_map[(job, "end")] = image
        runtime_map[job] = image
        rendered.append(image)
    return rendered


def _paste_grid(paths, target, columns):
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise SystemExit("多格拼版需要 Pillow。请在当前 Python 环境安装 Pillow。") from exc
    if not paths or columns < 1 or columns > len(paths):
        raise ValueError("列数应介于 1 和图片数之间")
    with Image.open(paths[0]) as first:
        width, height = ImageOps.exif_transpose(first).size
    rows = (len(paths) + columns - 1) // columns
    scale = min(1, 4096 / max(width * columns, height * rows))
    w, h = max(1, int(width * scale)), max(1, int(height * scale))
    board = Image.new("RGB", (columns * w, rows * h), "#161b22")
    for i, path in enumerate(paths):
        with Image.open(path) as image:
            tile = ImageOps.exif_transpose(image).convert("RGB")
            tile.thumbnail((w, h), Image.Resampling.LANCZOS)
            board.paste(tile, (i % columns * w + (w - tile.width) // 2, i // columns * h + (h - tile.height) // 2))
    target.parent.mkdir(parents=True, exist_ok=True)
    board.save(target)
    return target


def grid(paths, out, columns):
    """Compose approved stills in editorial order without changing source pixels on disk."""
    out.mkdir(parents=True, exist_ok=False)
    _paste_grid(paths, out / "storyboard.png", columns)
    return out / "storyboard.png"


def _preview_path(root, value):
    if not isinstance(value, str) or not value:
        raise ValueError("empty preview file path")
    path = (root / value).resolve()
    preview_root = (root / "previews" / "storyboard").resolve()
    if not path.is_relative_to(preview_root):
        raise ValueError("preview image must live under previews/storyboard")
    return path


def validate_manifest(root, doc, project=None, require_review=False):
    root = Path(root).resolve()
    issues = []

    def add(code, reason):
        issues.append({"code": code, "reason": reason})

    if not isinstance(doc, dict):
        return [{"code": "E_STORYBOARD_PREVIEW_INVALID", "reason": "manifest is not a JSON object"}]
    if project is None:
        try:
            project = read_json(root / "project.json")
        except (OSError, ValueError) as exc:
            return [{"code": "E_STORYBOARD_PREVIEW_INVALID", "reason": f"cannot read project.json: {exc}"}]
    if doc.get("purpose") != "preview_only":
        add("E_STORYBOARD_PREVIEW_INVALID", "manifest purpose must be preview_only")
    if doc.get("mode") != project.get("mode"):
        add("E_STORYBOARD_PREVIEW_INVALID", f"manifest mode {doc.get('mode')!r} does not match project mode")
    try:
        current_project_sha = sha(root / "project.json")
    except OSError as exc:
        add("E_STORYBOARD_PREVIEW_INVALID", f"cannot hash project.json: {exc}")
        current_project_sha = None
    if current_project_sha and doc.get("project_sha256") != current_project_sha:
        add("E_STORYBOARD_PREVIEW_STALE", "project.json changed after storyboard preview; re-prepare/render-all/pack/approve")
    try:
        expected = expected_shots(project)
    except (ValueError, KeyError, TypeError) as exc:
        add("E_STORYBOARD_PREVIEW_INVALID", f"cannot enumerate expected shots: {exc}")
        expected = []
    expected_keys = [row["key"] for row in expected]
    shots = doc.get("shots")
    if not isinstance(shots, list):
        add("E_STORYBOARD_PREVIEW_INVALID", "manifest shots must be a list")
        shots = []
    found = []
    for item in shots:
        if not isinstance(item, dict):
            add("E_STORYBOARD_PREVIEW_INVALID", "shot entry is not an object")
            continue
        try:
            key = _key(item.get("job"), item.get("shot"))
        except (ValueError, TypeError) as exc:
            add("E_STORYBOARD_PREVIEW_INVALID", f"invalid shot key: {exc}")
            continue
        if key in found:
            add("E_STORYBOARD_PREVIEW_COVERAGE", f"duplicate shot {key}")
        found.append(key)
        try:
            image = _preview_path(root, item.get("image"))
        except (ValueError, OSError) as exc:
            add("E_STORYBOARD_PREVIEW_IMAGE", f"{key}: {exc}")
            continue
        if not image.is_file():
            add("E_STORYBOARD_PREVIEW_IMAGE", f"{key}: image missing: {item.get('image')}")
            continue
        try:
            if sha(image) != item.get("sha256"):
                add("E_STORYBOARD_PREVIEW_IMAGE", f"{key}: image hash mismatch")
            w, h = image_size(image)
            if min(w, h) < MIN_PREVIEW_SIDE:
                add("E_STORYBOARD_PREVIEW_IMAGE", f"{key}: image too small ({w}x{h}); placeholder is not a still")
        except (OSError, ValueError) as exc:
            add("E_STORYBOARD_PREVIEW_IMAGE", f"{key}: {exc}")
        for sub in item.get("runtime_preview_substitutions") or []:
            if not isinstance(sub, dict):
                add("E_STORYBOARD_PREVIEW_IMAGE", f"{key}: invalid runtime preview substitution")
                continue
            try:
                sub_path = _preview_path(root, sub.get("file"))
            except (ValueError, OSError) as exc:
                add("E_STORYBOARD_PREVIEW_IMAGE", f"{key}: runtime preview stand-in: {exc}")
                continue
            if not sub_path.is_file() or sha(sub_path) != sub.get("sha256"):
                add("E_STORYBOARD_PREVIEW_IMAGE",
                    f"{key}: runtime preview stand-in missing or hash mismatch: {sub.get('file')}")
    missing = [k for k in expected_keys if k not in found]
    extra = [k for k in found if k not in expected_keys]
    if missing or extra:
        add("E_STORYBOARD_PREVIEW_COVERAGE",
            f"shot coverage mismatch; missing={missing[:8]} extra={extra[:8]}")
    pages = doc.get("pages")
    if not isinstance(pages, list) or not pages:
        add("E_STORYBOARD_PREVIEW_PAGES", "manifest pages must be a nonempty list")
        pages = []
    page_order = []
    for item in pages:
        if not isinstance(item, dict):
            add("E_STORYBOARD_PREVIEW_PAGES", "page entry is not an object")
            continue
        try:
            page = _preview_path(root, item.get("file"))
        except (ValueError, OSError) as exc:
            add("E_STORYBOARD_PREVIEW_PAGES", str(exc))
            continue
        if not page.is_file():
            add("E_STORYBOARD_PREVIEW_PAGES", f"page missing: {item.get('file')}")
            continue
        try:
            if sha(page) != item.get("sha256"):
                add("E_STORYBOARD_PREVIEW_PAGES", f"page hash mismatch: {item.get('file')}")
            w, h = image_size(page)
            if min(w, h) < MIN_PREVIEW_SIDE:
                add("E_STORYBOARD_PREVIEW_PAGES", f"page too small ({w}x{h}): {item.get('file')}")
        except (OSError, ValueError) as exc:
            add("E_STORYBOARD_PREVIEW_PAGES", f"{item.get('file')}: {exc}")
        page_shots = item.get("shots")
        if not isinstance(page_shots, list) or not page_shots:
            add("E_STORYBOARD_PREVIEW_PAGES", f"page declares no shots: {item.get('file')}")
        else:
            page_order.extend(str(s) for s in page_shots)
    if pages and page_order != expected_keys:
        add("E_STORYBOARD_PREVIEW_PAGES",
            "grid pages must list every expected shot exactly once in editorial order")
    if require_review:
        review = doc.get("review")
        if not isinstance(review, dict):
            add("E_STORYBOARD_PREVIEW_NOT_APPROVED",
                "missing review receipt: view the pure-image grid pages, then run storyboard_preview.py approve")
        else:
            if review.get("status") != "PASS":
                add("E_STORYBOARD_PREVIEW_NOT_APPROVED",
                    f"storyboard review status is {review.get('status')!r}, not PASS")
            for field in ("reviewer", "notes", "at"):
                value = review.get(field)
                if not isinstance(value, str) or not value.strip():
                    add("E_STORYBOARD_PREVIEW_NOT_APPROVED", f"storyboard review {field} is empty")
    return issues


def approved_errors(root):
    root = Path(root).resolve()
    path = root / APPROVED_PATH
    if not path.is_file():
        return [{"code": "E_STORYBOARD_PREVIEW_MISSING",
                 "reason": "drama build/generate requires task/storyboard-preview.json; "
                           "prepare/render-all/pack the real image storyboard, inspect grids, then approve"}]
    if not path.resolve().is_relative_to(root):
        return [{"code": "E_STORYBOARD_PREVIEW_INVALID", "reason": "storyboard receipt escapes project"}]
    try:
        doc = read_json(path)
    except (OSError, ValueError) as exc:
        return [{"code": "E_STORYBOARD_PREVIEW_INVALID", "reason": f"cannot read storyboard receipt: {exc}"}]
    return validate_manifest(root, doc, require_review=True)


def pack(root, project, draft, renders, out):
    root = Path(root).resolve()
    draft = Path(draft).resolve()
    renders = Path(renders).resolve()
    out = Path(out).resolve()
    preview_root = (root / "previews" / "storyboard").resolve()
    if not out.is_relative_to(preview_root) or out == preview_root:
        raise ValueError("--out-dir must be a new child directory of PROJECT/previews/storyboard")
    if out.exists():
        raise FileExistsError(out)
    packets = _packets_in_order(draft)
    if not packets:
        raise ValueError("No preview packets found in --draft")
    order = {s["id"]: i for i, s in enumerate(project.get("scenes") or [])}
    packets.sort(key=lambda item: (order.get(item[1]["job"], 10**9), int(item[1]["shot"])))
    by_id = {s["id"]: s for s in project.get("scenes") or []}
    shot_rows = []
    image_paths = []
    for path, saved in packets:
        scene = by_id.get(saved["job"])
        if scene is None:
            raise ValueError(f"{path.name}: unknown Job {saved['job']}")
        current = packet(root, project, scene, saved["shot"], saved.get("moment", "entry"))
        if current != saved:
            raise ValueError(f"{path.stem}: packet is stale against current project.json; re-prepare")
        child = renders / path.stem
        source = child / "source.json"
        run_path = child / "preview-run.json"
        if not source.is_file() or not run_path.is_file():
            raise ValueError(f"{path.stem}: missing rendered preview under {child}")
        if read_json(source) != saved:
            raise ValueError(f"{path.stem}: render source does not match packet")
        run = read_json(run_path)
        if run.get("purpose") != "preview_only" or not run.get("images"):
            raise ValueError(f"{path.stem}: invalid preview-run receipt")
        image = child / run["images"][0]["file"]
        if not image.is_file() or sha(image) != run["images"][0].get("sha256"):
            raise ValueError(f"{path.stem}: rendered image missing or hash mismatch")
        w, h = image_size(image)
        if min(w, h) < MIN_PREVIEW_SIDE:
            raise ValueError(f"{path.stem}: rendered image too small ({w}x{h})")
        pending_slots = [r["slot"] for r in saved.get("references") or [] if r.get("status") == "preview_pending"]
        recorded_slots = [s.get("slot") for s in run.get("runtime_preview_substitutions") or []]
        if sorted(pending_slots) != sorted(recorded_slots):
            raise ValueError(f"{path.stem}: pending runtime preview stand-ins not fully recorded")
        for sub in run.get("runtime_preview_substitutions") or []:
            sub_path = _preview_path(root, sub.get("file"))
            if not sub_path.is_file() or sha(sub_path) != sub.get("sha256"):
                raise ValueError(f"{path.stem}: runtime preview stand-in missing or hash mismatch")
        image_paths.append(image)
        shot_rows.append({
            "job": saved["job"], "shot": saved["shot"], "moment": saved.get("moment"),
            "image": image.relative_to(root).as_posix(), "sha256": sha(image),
            "runtime_preview_substitutions": run.get("runtime_preview_substitutions") or [],
        })
    try:
        from PIL import Image  # noqa: F401
    except ImportError as exc:
        raise SystemExit("多格拼版需要 Pillow。请在当前 Python 环境安装 Pillow。") from exc
    out.mkdir(parents=True, exist_ok=False)
    pages = []
    per_page = 9
    for pi in range(0, len(image_paths), per_page):
        chunk = image_paths[pi:pi + per_page]
        page_file = out / f"storyboard-{pi // per_page + 1:02d}.png"
        _paste_grid(chunk, page_file, 3)
        pages.append({
            "file": page_file.relative_to(root).as_posix(),
            "sha256": sha(page_file),
            "shots": [_key(shot_rows[pi + j]["job"], shot_rows[pi + j]["shot"]) for j in range(len(chunk))],
        })
    manifest = {
        "schema_version": "storyboard-preview/v1",
        "purpose": "preview_only",
        "mode": project.get("mode"),
        "project_sha256": sha(root / "project.json"),
        "shots": shot_rows,
        "pages": pages,
    }
    issues = validate_manifest(root, manifest, project=project)
    if issues:
        raise ValueError("; ".join(f"{i['code']}: {i['reason']}" for i in issues[:6]))
    (out / "pack.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out / "pack.json"


def approve(root, pack_path, reviewer, notes):
    root = Path(root).resolve()
    pack_path = Path(pack_path).resolve()
    if not pack_path.is_file():
        raise ValueError(f"pack manifest not found: {pack_path}")
    if not reviewer or not reviewer.strip():
        raise ValueError("--reviewer is required")
    if not notes or not notes.strip():
        raise ValueError("--notes is required (record what you visually checked)")
    doc = read_json(pack_path)
    project = read_json(root / "project.json")
    issues = validate_manifest(root, doc, project=project)
    if issues:
        raise ValueError("; ".join(f"{i['code']}: {i['reason']}" for i in issues[:6]))
    doc = dict(doc)
    try:
        pack_rel = pack_path.relative_to(root).as_posix()
    except ValueError:
        pack_rel = str(pack_path)
    doc["source_pack"] = {"file": pack_rel, "sha256": sha(pack_path)}
    doc["review"] = {"status": "PASS", "reviewer": reviewer.strip(),
                     "notes": notes.strip(),
                     "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    issues = validate_manifest(root, doc, project=project, require_review=True)
    if issues:
        raise ValueError("; ".join(f"{i['code']}: {i['reason']}" for i in issues[:6]))
    target = root / APPROVED_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def _runtime_arg(values):
    out = {}
    for value in values or []:
        if "=" not in value:
            raise ValueError("--runtime-preview must be JOB=PATH")
        key, path = value.split("=", 1)
        if not key or not path:
            raise ValueError("--runtime-preview must be JOB=PATH")
        out[key] = Path(path).resolve()
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", required=True, type=Path)
    p.add_argument("--out-dir", type=Path, help="New child directory of PROJECT/previews/storyboard")
    sub = p.add_subparsers(dest="command", required=True)
    board = sub.add_parser("grid", help="按叙事顺序拼接已有预演图，不调用模型")
    board.add_argument("--frames", nargs="+", type=Path, required=True)
    board.add_argument("--columns", type=int, default=3)
    prep = sub.add_parser("prepare", help="Extract source packets only; no GPU or network")
    prep.add_argument("--job", action="append")
    prep.add_argument("--shot", default="1", help="Shot number or all")
    prep.add_argument("--moment", choices=("entry", "hero", "exit"), default="entry", help="Internal frame selection only; not model syntax")
    run = sub.add_parser("render", help="Explicit image generation for one packet")
    run.add_argument("--packet", required=True, type=Path)
    run.add_argument("--prompt-file", required=True, type=Path)
    run.add_argument("--base", default=None, help="Optional backend service endpoint; Qwen defaults to localhost:8188")
    run.add_argument("--image-engine", default=None,
                     help="Registered image backend (defaults to project declaration, then qwen)")
    run.add_argument("--seed", type=int, default=336)
    run.add_argument("--aspect-ratio", choices=list(RATIOS))
    run.add_argument("--runtime-preview", action="append", default=[], metavar="JOB=PATH",
                     help="Preview-only stand-in for a pending runtime reference slot")
    batch = sub.add_parser("render-all", help="Render every prepared packet in Job/Shot order")
    batch.add_argument("--draft", required=True, type=Path)
    batch.add_argument("--prompt-dir", type=Path, help="Directory with <packet-stem>.txt; default --draft")
    batch.add_argument("--base", default=None, help="Optional backend service endpoint; Qwen defaults to localhost:8188")
    batch.add_argument("--image-engine", default=None,
                       help="Registered image backend (defaults to project declaration, then qwen)")
    batch.add_argument("--seed", type=int, default=336)
    pack_p = sub.add_parser("pack", help="Compose pure-image grid pages and the preview manifest")
    pack_p.add_argument("--draft", required=True, type=Path)
    pack_p.add_argument("--renders", required=True, type=Path)
    app = sub.add_parser("approve", help="Record human/director visual confirmation of a generated pack")
    app.add_argument("--pack", required=True, type=Path)
    app.add_argument("--reviewer", required=True)
    app.add_argument("--notes", required=True, help="What was visually checked in the pure-image grid pages")
    a = p.parse_args()
    root = a.project.resolve()
    project = read_json(root / "project.json")
    if project.get("mode") not in ("dance", "drama"):
        p.error("This preview recipe currently supports dance and drama")
    preview_root = (root / "previews" / "storyboard").resolve()
    out = a.out_dir.resolve() if a.out_dir else None
    if a.command in ("grid", "prepare", "render", "render-all", "pack"):
        if out is None:
            p.error("--out-dir is required for this command")
        if not out.is_relative_to(preview_root) or out == preview_root:
            p.error("--out-dir must be a new child directory of PROJECT/previews/storyboard")
    if a.command == "grid":
        print(grid(a.frames, out, a.columns))
    elif a.command == "prepare":
        rows = prepare(root, project, out, a.job, a.shot, a.moment)
        print(f"Prepared {len(rows)} preview source packets; no images generated")
    elif a.command == "render":
        render(root, project, a.packet, a.prompt_file, out, a.base, a.seed, a.aspect_ratio,
               runtime_preview=_runtime_arg(a.runtime_preview), image_engine=a.image_engine)
    elif a.command == "render-all":
        images = render_all(root, project, a.draft, out, a.base, a.seed, a.prompt_dir,
                            image_engine=a.image_engine)
        print(f"Rendered {len(images)} preview stills")
    elif a.command == "pack":
        manifest = pack(root, project, a.draft, a.renders, out)
        print(manifest)
    else:
        print(approve(root, a.pack, a.reviewer, a.notes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())