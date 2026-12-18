#!/usr/bin/env python3
"""Optional Qwen storyboard preview. Read the built project; never edit video assets."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

REPO = Path(__file__).resolve().parents[1]
FIELDS = re.compile(r"(?im)^\s*(subject_definitions|summary|retention_analysis|detailed_description|integrated_multimodal_description|overall_soundscape|non_diegetic_music)\s*[:：][ \t]*")
SHOTS = re.compile(r"(?m)^\s*\[Shot\s+(\d+)\][ \t]*([^\n]*)")
RATIOS = {"1:1": "1:1 (Square)", "3:2": "3:2 (Photo)", "4:3": "4:3 (Standard)",
          "16:9": "16:9 (Widescreen)", "21:9": "21:9 (Ultrawide)",
          "2:3": "2:3 (Portrait Photo)", "3:4": "3:4 (Portrait Standard)",
          "9:16": "9:16 (Portrait Widescreen)"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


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
    """Follow Runner's ordering, including the reference-resolution override."""
    resolution_file = (project.get("reference_resolution") or {}).get("file")
    if resolution_file:
        resolution = root / resolution_file
        entries = ((read_json(resolution).get("segments") or {}).get(scene["id"]) or {}).get("references") or []
        if any(e.get("status") == "pending" for e in entries):
            raise ValueError(f"{scene['id']}: runtime reference pending; no invented frame or slot substitution")
        paths = list(scene.get("ref_files") or [])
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
        raise ValueError("Current Qwen workflow has at most 16 reference slots; do not silently truncate")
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
            "instruction": "Director: choose the requested instant within this shot (entry=start, hero=one important pose, exit=end). Read the existing storyboard/plan and reference-map. Write one continuous static Qwen image paragraph: reference authority, visible pose and relative positions, expression, framing, camera position/height/direction, light and composition. Use <image1> etc. in original input order (or <Picture N>, which the compiler converts). Resolve Subject identities in natural language. No temporal choreography, audio, dialogue, lyrics, camera paths or internal labels. If ambiguous, resolve with the director before rendering. Do not invent identity, costume, set or focal length."}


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
            rows.append((f"{safe_id(jid)}-shot{n:02d}.json", packet(root, project, scene, n, moment)))
    out.mkdir(parents=True, exist_ok=False)
    for name, row in rows:
        (out / name).write_text(json.dumps(row, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raw = "\n\n".join(v for v in (row["subject_definitions"], row["retention_analysis"], row["shot_source"]["source"]) if v)
        (out / name.replace(".json", ".raw.txt")).write_text(raw, encoding="utf-8")
    return rows


def render(root, project, path, prompt_path, out, base, seed, ratio=None):
    saved = read_json(path)
    scene = next(s for s in project["scenes"] if s["id"] == saved["job"])
    current = packet(root, project, scene, saved["shot"], saved.get("moment", "entry"))
    if current != saved:
        raise ValueError("Preview source changed; rebuild/prepare and re-review")
    if current["native_frames"]:
        raise ValueError("Native first/last-frame route: review the existing authoritative frame(s); separate explicit preview binding required")
    prompt = compile_image_prompt(prompt_path.read_text(encoding="utf-8-sig"), len(current["references"]))
    ratio = ratio or current["ratio"]
    if ratio not in RATIOS:
        raise ValueError("Specify the intended image aspect ratio explicitly")
    if seed < 0:
        raise ValueError("Use a fixed nonnegative preview seed")
    out.mkdir(parents=True, exist_ok=False)
    (out / "source.json").write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "image-prompt.txt").write_text(prompt, encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="h3-preview-") as temp:
        args = [sys.executable, str(REPO / "tools/gen_image.py"), "--prompt-file", str((out / "image-prompt.txt").resolve()),
                "--out-dir", str(out.resolve()), "--base", base, "--seed", str(seed),
                "--canvas-empty", "--aspect-ratio", RATIOS[ratio],
                "--workflow-out", str((out / "image-workflow.api.json").resolve())]
        for ref in current["references"]:
            src = root / ref["file"]
            dst = Path(temp) / f"preview_{uuid.uuid4().hex}_{ref['slot']}{src.suffix.lower()}"
            shutil.copyfile(src, dst)
            if sha(dst) != ref["sha256"]:
                raise ValueError("Reference changed while staging")
            args += ["--image", str(dst)]
        subprocess.run(args, check=True)
    images = [{"file": p.name, "sha256": sha(p)} for p in sorted(out.iterdir())
              if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and p.stat().st_size]
    if not images:
        raise ValueError("No nonempty image output")
    (out / "preview-run.json").write_text(json.dumps({"purpose": "preview_only", "seed": seed,
        "aspect_ratio": ratio, "workflow_sha256": sha(out / "image-workflow.api.json"),
        "image_prompt_sha256": sha(out / "image-prompt.txt"),
        "images": images}, indent=2), encoding="utf-8")


def grid(paths, out, columns):
    """Compose approved stills in editorial order without changing source pixels on disk."""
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
    board = Image.new("RGB", (columns*w, rows*h), "#161b22")
    for i, path in enumerate(paths):
        with Image.open(path) as image:
            tile = ImageOps.exif_transpose(image).convert("RGB")
            tile.thumbnail((w, h), Image.Resampling.LANCZOS)
            board.paste(tile, (i % columns*w + (w-tile.width)//2, i//columns*h + (h-tile.height)//2))
    out.mkdir(parents=True, exist_ok=False)
    board.save(out / "storyboard.png")
    return out / "storyboard.png"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", required=True, type=Path)
    p.add_argument("--out-dir", required=True, type=Path, help="New directory; never overwrite existing previews")
    sub = p.add_subparsers(dest="command", required=True)
    board = sub.add_parser("grid", help="按叙事顺序拼接已有预演图，不调用模型")
    board.add_argument("--frames", nargs="+", type=Path, required=True)
    board.add_argument("--columns", type=int, default=3)
    prep = sub.add_parser("prepare", help="Extract source packets only; no GPU or network")
    prep.add_argument("--job", action="append")
    prep.add_argument("--shot", default="1", help="Shot number or all")
    prep.add_argument("--moment", choices=("entry", "hero", "exit"), default="entry", help="Internal frame selection only; not model syntax")
    run = sub.add_parser("render", help="Explicit image generation after user approval")
    run.add_argument("--packet", required=True, type=Path)
    run.add_argument("--prompt-file", required=True, type=Path)
    run.add_argument("--base", required=True, help="Approved running Qwen ComfyUI endpoint")
    run.add_argument("--seed", type=int, default=336)
    run.add_argument("--aspect-ratio", choices=list(RATIOS))
    a = p.parse_args()
    root = a.project.resolve()
    project = read_json(root / "project.json")
    out = a.out_dir.resolve()
    preview_root = (root / "previews" / "storyboard").resolve()
    if not out.is_relative_to(preview_root) or out == preview_root:
        p.error("--out-dir must be a new child directory of PROJECT/previews/storyboard")
    if project.get("mode") not in ("dance", "drama"):
        p.error("This optional preview recipe currently supports dance and drama")
    if a.command == "grid":
        print(grid(a.frames, out, a.columns))
    elif a.command == "prepare":
        rows = prepare(root, project, out, a.job, a.shot, a.moment)
        print(f"Prepared {len(rows)} preview source packets; no images generated")
    else:
        render(root, project, a.packet, a.prompt_file, out, a.base, a.seed, a.aspect_ratio)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
