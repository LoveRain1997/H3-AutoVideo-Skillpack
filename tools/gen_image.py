#!/usr/bin/env python3
"""Qwen2.1 image generation via ComfyUI (img2img / txt2img).

Mode semantics (user rule 2026-12-05):
  - txt2img: image inputs fully disabled -> switch_15 = true (EmptyLatentImage)
  - img2img: images passed; prompt refers to them as 图1/图2 (Picture 1/2)
    -> switch_15 = false (TextEncodeQwenImage21), images fill LoadImage 14 (+18)

Uses the bundled base template templates/qwen21-image/qwen21-图生图-api.json
(consistency LoRA only, strength 0.7).

Usage:
  python tools/gen_image.py --prompt "..." --out-dir out/
  python tools/gen_image.py --prompt "...把图1的角色换成..." --image 图1.png [--image 图2.png]
  python tools/gen_image.py --prompt "..." --steps 10 --seed 123
  python tools/gen_image.py --export-txt2img --out task/workflows/image.api.json
    (derive a text-to-image API from the bundled base for galgame anchor images;
     no image needed -> switch_15 = true)
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "qwen21-image" / "qwen21-图生图-api.json"
NODE_IMG1 = "14"   # LoadImage -> TextEncodeQwenImage21.images.image_1
NODE_IMG2 = "18"   # LoadImage -> images.image_2 (UI image-2 group member)
NODE_SWITCH = "15"  # false=img2img(TextEncodeQwenImage21) true=txt2img(EmptyLatentImage)
NODE_PROMPT = "16"  # PrimitiveStringMultiline
NODE_SEED = "27"    # Seed (rgthree): -1 = random
NODE_SIGMAS = "30"  # ManualSigmas: step count = comma count - 1


def post(url: str, payload: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())


def get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.loads(r.read().decode())


def upload_image(base: str, fp: Path) -> str:
    boundary = "----img" + uuid.uuid4().hex
    body = (f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="image"; filename="{fp.name}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + fp.read_bytes() + \
        (f"\r\n--{boundary}\r\n"
         f'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n'
         f"--{boundary}--\r\n").encode()
    req = urllib.request.Request(base + "/upload/image", data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        out = json.loads(r.read().decode())
    if not out.get("name"):
        raise SystemExit(f"upload failed: {out}")
    return out["name"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt")
    ap.add_argument("--image", action="append", help="reference image (repeatable, max 2); presence switches to img2img")
    ap.add_argument("--out-dir", default="gen_images")
    ap.add_argument("--base", default="http://127.0.0.1:8188")
    ap.add_argument("--seed", type=int, default=-1)
    ap.add_argument("--steps", type=int, default=10)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--export-txt2img", action="store_true",
                    help="with --out: write a text-to-image API workflow, no generation")
    a = ap.parse_args()

    graph_base = copy.deepcopy(json.loads(TEMPLATE.read_text(encoding="utf-8")))
    if a.export_txt2img:
        if a.out_dir == "gen_images":
            raise SystemExit("--export-txt2img needs --out <path>")
        graph_base[NODE_SWITCH]["inputs"]["switch"] = True  # EmptyLatentImage branch
        dest = Path(a.out_dir)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(graph_base, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"text-to-image API written: {dest} (switch_15=true, no image input)")
        return 0

    if not a.prompt:
        raise SystemExit("--prompt is required unless --export-txt2img is used")
    imgs = [Path(p) for p in (a.image or [])]
    if len(imgs) > 2:
        raise SystemExit("max 2 reference images (image_1/image_2)")
    graph = graph_base

    # mode: image inputs fully disabled = txt2img
    mode_img2img = bool(imgs)
    graph[NODE_SWITCH]["inputs"]["switch"] = not mode_img2img
    graph[NODE_PROMPT]["inputs"]["value"] = a.prompt
    graph[NODE_SEED]["inputs"]["seed"] = a.seed
    sig = graph[NODE_SIGMAS]["inputs"]["sigmas"].split(",")
    if len(sig) - 1 != a.steps and 0 < a.steps <= 30:
        # turbo sigmas are fixed-curve; regenerate evenly-shaped 10-step default only
        if a.steps != 10:
            raise SystemExit("turbo workflow ships a 10-step ManualSigmas curve; "
                             "custom step counts need a matching sigma curve (leave --steps unset)")
    for i, img in enumerate(imgs):
        name = upload_image(a.base, img)
        graph[NODE_IMG1 if i == 0 else NODE_IMG2]["inputs"]["image"] = name

    pid = post(a.base + "/prompt", {"prompt": graph, "client_id": "gen-image"})["prompt_id"]
    print(f"submitted {pid} (mode={'img2img' if mode_img2img else 'txt2img'})")
    t0 = time.time()
    while time.time() - t0 < a.timeout:
        h = get_json(a.base + f"/history/{urllib.parse.quote(pid)}")
        if pid in h:
            outs = h[pid].get("outputs", {})
            if outs or h[pid].get("status", {}).get("completed"):
                break
        time.sleep(2)
    else:
        raise SystemExit(f"timeout after {a.timeout}s; check {a.base}/history")
    outdir = Path(a.out_dir)
    outdir.mkdir(parents=True, exist_ok=True)
    saved = []
    for nid, o in outs.items():
        for im in o.get("images", []):
            q = urllib.parse.urlencode({"filename": im["filename"], "subfolder": im.get("subfolder", ""),
                                        "type": im.get("type", "output")})
            dest = outdir / im["filename"]
            with urllib.request.urlopen(f"{a.base}/view?{q}", timeout=120) as r, \
                    open(dest, "wb") as f:
                shutil.copyfileobj(r, f)
            saved.append(dest)
    if not saved:
        raise SystemExit(f"no images in history output: {json.dumps(outs)[:400]}")
    for s in saved:
        print(f"saved {s}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
