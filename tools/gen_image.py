#!/usr/bin/env python3
"""Qwen2.1 image generation via ComfyUI (img2img / txt2img).

Mode semantics (user rule 2026-12-05):
  - txt2img: image inputs fully disabled -> switch_15 = true (EmptyLatentImage)
    and the reference chain is unwired (images.image_1 popped) so the shipped
    LoadImage stub never executes
  - img2img: images passed; prompt refers to them as 图1/图2/... (Picture 1/2/...)
    -> switch_15 = false (TextEncodeQwenImage21 ref latent)
The prompt is written to TextEncodeQwenImage21.prompt (a widget of the UI base,
restored by ui_to_api) — node 16 in the UI is only the 看图生文 aux chain and
does not feed the encoder.

No bundled API template exists (user rule 2026-12-06: the UI workflow is the
single authority; API files are per-task products, never maintained copies).
This tool converts the bundled UI base with ui_to_api on the fly, then wires
one LoadImage -> ImageScaleToTotalPixels chain per --image into the
TextEncodeQwenImage21 autogrow slots (images.image_1..16, 1-based).

Usage:
  python tools/gen_image.py --prompt "..." --out-dir out/
  python tools/gen_image.py --prompt "...把图1的角色换成..." --image 图1.png [--image 图2.png ...]
  python tools/gen_image.py --prompt "..." --steps 10 --seed 123
  python tools/gen_image.py --export-txt2img --out task/workflows/image.api.json
    (derive a text-to-image API from the bundled base for galgame anchor images;
     no image needed -> switch_15 = true)
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import shutil
import sys
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools" / "workflow-tools"))
from ui_to_api import ui_to_api  # noqa: E402

TEMPLATE_UI = REPO / "templates" / "qwen21-image" / "qwen21-图生图-ui.json"
NODE_IMG1 = "14"    # LoadImage -> ImageScaleToTotalPixels 6 -> images.image_1
NODE_SCALE1 = "6"
NODE_ENCODER = "9"  # TextEncodeQwenImage21: prompt/negative_prompt 为 widget，images.image_1..16 autogrow（1-based）
NODE_SWITCH = "15"  # false=img2img(TextEncodeQwenImage21 ref latent) true=txt2img(EmptyLatentImage)
NODE_SEED = "27"    # Seed (rgthree): -1 = random
NODE_SIGMAS = "30"  # ManualSigmas: step count = comma count - 1
MAX_REFS = 16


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


def load_base_graph() -> dict:
    """UI base -> API graph on the fly; no maintained API copies."""
    api, warns = ui_to_api(json.loads(TEMPLATE_UI.read_text(encoding="utf-8")))
    if not api:
        raise SystemExit("UI base converted to an empty graph")
    for w in warns:
        print(f"  (convert) {w}")
    return api


def wire_reference(graph: dict, index: int, filename: str) -> None:
    """Wire reference number `index` (1-based) into images.image_{index}:
    the first reference reuses the shipped 14->6 chain, later ones get their
    own LoadImage -> ImageScaleToTotalPixels chain (per-task expansion)."""
    enc = graph.setdefault(NODE_ENCODER, {"class_type": "TextEncodeQwenImage21", "inputs": {}})
    slot = f"images.image_{index}"
    if index == 1:
        graph[NODE_IMG1]["inputs"]["image"] = filename
        enc["inputs"][slot] = [NODE_SCALE1, 0]
        return
    next_id = max(int(k) for k in graph if k.isdigit()) + 1
    nid, sid = str(next_id), str(next_id + 1)
    graph[nid] = {"class_type": "LoadImage",
                  "inputs": {"image": filename},
                  "_meta": {"title": f"参考图 {index}"}}
    graph[sid] = {"class_type": "ImageScaleToTotalPixels",
                  "inputs": {"image": [nid, 0], "upscale_method": "lanczos",
                             "megapixels": 1.0, "unique_id": 32},
                  "_meta": {"title": f"参考图缩放 {index}"}}
    enc["inputs"][slot] = [sid, 0]


def unwire_reference_chain(graph: dict) -> None:
    """摘除 images.image_1 连线：14→6 变不可达，ComfyUI 部分执行不跑 LoadImage，
    底料里作者本机的桩图名不再触发「文件不存在」。文生图两种形态都靠这一步。"""
    graph[NODE_ENCODER].setdefault("inputs", {}).pop("images.image_1", None)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt")
    ap.add_argument("--image", action="append",
                    help="reference image (repeatable, up to 16); presence switches to img2img")
    ap.add_argument("--out-dir", default="gen_images")
    ap.add_argument("--base", default="http://127.0.0.1:8188")
    ap.add_argument("--seed", type=int, default=-1)
    ap.add_argument("--steps", type=int, default=10)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--export-txt2img", action="store_true",
                    help="with --out: write a text-to-image API workflow, no generation")
    a = ap.parse_args()

    graph = load_base_graph()
    enc = graph.setdefault(NODE_ENCODER, {"class_type": "TextEncodeQwenImage21", "inputs": {}})
    if a.export_txt2img:
        if a.out_dir == "gen_images":
            raise SystemExit("--export-txt2img needs --out <path>")
        graph[NODE_SWITCH]["inputs"]["switch"] = True  # EmptyLatentImage branch
        unwire_reference_chain(graph)
        enc["inputs"].setdefault("prompt", "")  # workflow_map 校验需要该字段存在
        dest = Path(a.out_dir)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(graph, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"text-to-image API written: {dest} (switch_15=true, reference chain unwired)")
        return 0

    if not a.prompt:
        raise SystemExit("--prompt is required unless --export-txt2img is used")
    imgs = [Path(p) for p in (a.image or [])]
    if len(imgs) > MAX_REFS:
        raise SystemExit(f"max {MAX_REFS} reference images")

    mode_img2img = bool(imgs)
    graph[NODE_SWITCH]["inputs"]["switch"] = not mode_img2img
    enc["inputs"]["prompt"] = a.prompt
    graph[NODE_SEED]["inputs"]["seed"] = a.seed
    sig = graph[NODE_SIGMAS]["inputs"].get("sigmas")
    if not isinstance(sig, str):
        raise SystemExit("ManualSigmas 缺少 sigmas 字段——UI 底料需带 widgets_values_named")
    sig = sig.split(",")
    if len(sig) - 1 != a.steps and 0 < a.steps <= 30:
        # turbo sigmas are fixed-curve; regenerate evenly-shaped 10-step default only
        if a.steps != 10:
            raise SystemExit("turbo workflow ships a 10-step ManualSigmas curve; "
                             "custom step counts need a matching sigma curve (leave --steps unset)")
    if not mode_img2img:
        unwire_reference_chain(graph)
    for i, img in enumerate(imgs, start=1):
        name = upload_image(a.base, img)
        if mode_img2img:
            wire_reference(graph, i, name)
    for n in graph.values():
        # UI 底稿的 filename_prefix 带 %date:...% 模板，只在网页端展开；API 提交时按当前
        # 时间展开并追加种子，否则每次运行覆盖同一输出文件，history 各段指向同一张图
        if n.get("class_type") == "SaveImage":
            fp = n["inputs"].get("filename_prefix", "qw21")
            fp = re.sub(r"%date:[^%]*%", datetime.now().strftime("%Y%m%d%H%M%S"), fp)
            n["inputs"]["filename_prefix"] = f"{fp}_s{a.seed}"

    pid = post(a.base + "/prompt", {"prompt": graph, "client_id": "gen-image"})["prompt_id"]
    print(f"submitted {pid} (mode={'img2img' if mode_img2img else 'txt2img'}, refs={len(imgs)})")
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
