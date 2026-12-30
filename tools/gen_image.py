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
each --image into the TextEncodeQwenImage21 autogrow slots
(images.image_1..16, 1-based): image 1 reuses the template chain
(LoadImage -> ImageScaleToTotalPixels), image 2+ are raw LoadImage, matching the
workflow; encoder vae comes from the template itself.

Usage:
  python tools/gen_image.py --prompt "..." --out-dir out/
  python tools/gen_image.py --prompt "...把图1的角色换成..." --image 图1.png [--image 图2.png ...]
  python tools/gen_image.py --asset-role character_sheet --prompt-file sheet.txt --image 角色图.png --out-dir assets/char/
    (角色设定板：左大特写 + 正/侧/背全身三视图，默认 2560x1440；写法见 skills/asset-art-director/references/character-design-sheet.md)
  python tools/gen_image.py --prompt "..." --seed 123
  python tools/gen_image.py --asset-role character_sheet --prompt-file sheet.txt --seed 100 --count 4 --out-dir assets/char/
    (batch candidates: 4 images with seeds 100..103; pick one by explicit review/--select, never auto-pick semantics)
  python tools/gen_image.py --prompt-file still.txt --image ref.png --canvas-empty --aspect-ratio "9:16 (Portrait Widescreen)"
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
sys.path.insert(0, str(REPO / "tools"))
from local_image import local_url, open_local, check_graph
from asset_canvas import SPACE_ROLES, SHOT_ROLES, SHEET_ROLES, set_native_size, purpose_size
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
    with open_local(req, timeout=120) as r:
        return json.loads(r.read().decode())


def get_json(url: str) -> dict:
    with open_local(url, timeout=60) as r:
        return json.loads(r.read().decode())


def upload_image(base: str, fp: Path) -> str:
    base = local_url(base)
    boundary = "----img" + uuid.uuid4().hex
    body = (f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="image"; filename="{fp.name}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + fp.read_bytes() + \
        (f"\r\n--{boundary}\r\n"
         f'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n'
         f"--{boundary}--\r\n").encode()
    req = urllib.request.Request(base + "/upload/image", data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with open_local(req, timeout=120) as r:
        out = json.loads(r.read().decode())
    if not out.get("name"):
        raise SystemExit(f"upload failed: {out}")
    return out["name"]


def ensure_encoder_vae(graph: dict) -> list[str]:
    """编码器必须吃 vae——它是参考图进条件的入口。

    UI 底稿的 430 号编码器有 `vae <- VAELoader` 这条线，旧模板转换会把它丢掉；
    缺线时参考图只剩 CLIP 侧弱提示，实测身份丢失（长出多余的角、换脸）。
    放在 load_base_graph 里做，所有入口（gen_image / gen_keyframe / 派生脚本）
    拿到的图都是接好的，调用方不需要知道这条线。
    """
    enc = graph.setdefault(NODE_ENCODER, {"class_type": "TextEncodeQwenImage21", "inputs": {}})
    if "vae" in enc.get("inputs", {}):
        return []
    vae_id = next((k for k, v in graph.items()
                   if isinstance(v, dict) and v.get("class_type") == "VAELoader"), None)
    if vae_id is None:
        return ["没有 VAELoader：编码器无法接 vae，参考图身份会丢"]
    enc["inputs"]["vae"] = [vae_id, 0]
    return [f"node {NODE_ENCODER} 补接 vae <- node {vae_id}（底稿转换丢失的参考图条件入口）"]


def load_base_graph() -> dict:
    """UI base -> API graph on the fly; no maintained API copies."""
    api, warns = ui_to_api(json.loads(TEMPLATE_UI.read_text(encoding="utf-8")))
    if not api:
        raise SystemExit("UI base converted to an empty graph")
    for w in warns:
        print(f"  (convert) {w}")
    for w in ensure_encoder_vae(api):
        print(f"  (convert) {w}")
    return api


def wire_reference(graph: dict, index: int, filename: str) -> None:
    """Wire reference number `index` (1-based) into images.image_{index}.

    接线形状照抄工作流本体，不另发明：第 1 张复用底稿的 14 -> 6 链，
    第 2 张起是 `LoadImage` 直连编码器（工作流里 image_2 就是原始 LoadImage，
    没有缩放节点）。自己给后续槽位补缩放链会和用户手跑的工作流不一致。
    """
    ensure_encoder_vae(graph)
    enc = graph.setdefault(NODE_ENCODER, {"class_type": "TextEncodeQwenImage21", "inputs": {}})
    slot = f"images.image_{index}"
    if index == 1:
        graph[NODE_IMG1]["inputs"]["image"] = filename
        enc["inputs"][slot] = [NODE_SCALE1, 0]
        return
    nid = str(max(int(k) for k in graph if k.isdigit()) + 1)
    graph[nid] = {"class_type": "LoadImage",
                  "inputs": {"image": filename},
                  "_meta": {"title": f"参考图 {index}"}}
    enc["inputs"][slot] = [nid, 0]


def unwire_reference_chain(graph: dict) -> None:
    """摘除 images.image_1 连线：14→6 变不可达，ComfyUI 部分执行不跑 LoadImage，
    底料里作者本机的桩图名不再触发「文件不存在」。文生图两种形态都靠这一步。"""
    graph[NODE_ENCODER].setdefault("inputs", {}).pop("images.image_1", None)


def configure_canvas(graph: dict, refs: bool, canvas_empty: bool = False,
                     aspect_ratio: str | None = None, asset_role: str | None = None) -> str:
    """Reference conditioning and initial latent are independent in the UI template."""
    if asset_role in SHOT_ROLES and not aspect_ratio:
        raise ValueError("镜头首尾帧需 --aspect-ratio 指定项目目标画幅")
    size = purpose_size({"asset_role": asset_role, "aspect_ratio": aspect_ratio})
    if size:
        set_native_size(graph, size)
        aspect_ratio = None
    empty = canvas_empty or not refs or asset_role in SPACE_ROLES + SHOT_ROLES
    graph[NODE_SWITCH]["inputs"]["switch"] = empty
    if not refs:
        unwire_reference_chain(graph)
    if aspect_ratio is not None:
        if not empty:
            raise ValueError("--aspect-ratio requires an empty canvas, not the reference latent")
        candidates = [n for n in graph.values() if n.get("class_type") == "ResolutionSelector"]
        if len(candidates) != 1 or "aspect_ratio" not in candidates[0]["inputs"]:
            raise ValueError("Cannot identify the template's unique ResolutionSelector")
        candidates[0]["inputs"]["aspect_ratio"] = aspect_ratio
    return "reference-conditioned-empty" if refs and empty else "img2img" if refs else "txt2img"


def fixed_steps(graph: dict, requested: int | None = None) -> int:
    sig = graph[NODE_SIGMAS]["inputs"].get("sigmas")
    if not isinstance(sig, str):
        raise ValueError("ManualSigmas has no fixed curve")
    values = [float(v) for v in sig.split(",")]
    if len(values) < 2:
        raise ValueError("ManualSigmas curve is empty")
    actual = len(values) - 1
    if requested is not None and requested != actual:
        raise ValueError(f"Template has {actual} fixed sampling steps; requested {requested}. Use matching curve.")
    return actual


def submit_and_save(base: str, graph: dict, outdir: Path, timeout: int) -> list[Path]:
    """Submit one API graph, wait for its history entry, download its images."""
    check_graph(graph)
    pid = post(base + "/prompt", {"prompt": graph, "client_id": "gen-image"})["prompt_id"]
    print(f"  prompt_id={pid}")
    t0 = time.time()
    while time.time() - t0 < timeout:
        h = get_json(base + f"/history/{urllib.parse.quote(pid)}")
        if pid in h:
            outs = h[pid].get("outputs", {})
            if outs or h[pid].get("status", {}).get("completed"):
                break
        time.sleep(2)
    else:
        raise SystemExit(f"timeout after {timeout}s; check {base}/history")
    outdir.mkdir(parents=True, exist_ok=True)
    saved = []
    for nid, o in outs.items():
        for im in o.get("images", []):
            q = urllib.parse.urlencode({"filename": im["filename"], "subfolder": im.get("subfolder", ""),
                                        "type": im.get("type", "output")})
            dest = outdir / Path(im["filename"]).name
            with open_local(f"{base}/view?{q}", timeout=120) as r, \
                    open(dest, "wb") as f:
                shutil.copyfileobj(r, f)
            saved.append(dest)
    if not saved:
        raise SystemExit(f"no images in history output: {json.dumps(outs)[:400]}")
    return saved


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    prompt_group = ap.add_mutually_exclusive_group()
    prompt_group.add_argument("--prompt")
    prompt_group.add_argument("--prompt-file", type=Path, help="UTF-8 image prompt; avoids shell quoting/length issues")
    ap.add_argument("--image", action="append",
                    help="reference image (repeatable, up to 16); presence switches to img2img")
    ap.add_argument("--out-dir", "--out", default="gen_images")
    ap.add_argument("--asset-role", choices=SPACE_ROLES + SHOT_ROLES + SHEET_ROLES + ("character", "face", "prop"),
                    help="Scene/background/ensemble/CG references default to 2560x1440; character_sheet/character_design/turnaround (三视图设定板) default to 2560x1440; character/face default to 1440x1440; prop defaults to 1440x1440. Shot frames need --aspect-ratio.")
    ap.add_argument("--canvas-empty", action="store_true", help="Keep reference conditioning but start from an empty latent")
    ap.add_argument("--aspect-ratio", help="ResolutionSelector native combo value; empty canvas only")
    ap.add_argument("--workflow-out", type=Path, help="Save exact submitted API graph for provenance")
    ap.add_argument("--base", default="http://127.0.0.1:8188")
    ap.add_argument("--seed", type=int, default=-1)
    ap.add_argument("--count", type=int, default=1,
                    help="Number of candidate images to generate (1-8); seed+i per candidate when --seed >= 0")
    ap.add_argument("--steps", type=int, help="Assert the template fixed curve step count; default reads the curve")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--export-txt2img", action="store_true",
                    help="with --out: write a text-to-image API workflow, no generation")
    a = ap.parse_args(argv)

    graph = load_base_graph()
    enc = graph.setdefault(NODE_ENCODER, {"class_type": "TextEncodeQwenImage21", "inputs": {}})
    if a.prompt_file:
        a.prompt = a.prompt_file.read_text(encoding="utf-8-sig")
    if a.export_txt2img:
        if a.image:
            raise SystemExit("--export-txt2img cannot represent --image references")
        if a.out_dir == "gen_images":
            raise SystemExit("--export-txt2img needs --out <path>")
        configure_canvas(graph, False, True, a.aspect_ratio, a.asset_role)
        enc["inputs"]["prompt"] = a.prompt or ""
        if a.seed >= 0:
            graph[NODE_SEED]["inputs"]["seed"] = a.seed
        if a.steps is not None:
            fixed_steps(graph, a.steps)
        dest = Path(a.out_dir)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(graph, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"text-to-image API written: {dest} (switch_15=true, reference chain unwired)")
        return 0

    a.base = local_url(a.base)
    check_graph(graph)
    if not a.prompt or not a.prompt.strip():
        raise SystemExit("--prompt or --prompt-file is required unless --export-txt2img is used")
    if not 1 <= a.count <= 8:
        raise SystemExit("--count must be 1..8")
    imgs = [Path(p) for p in (a.image or [])]
    if len(imgs) > MAX_REFS:
        raise SystemExit(f"max {MAX_REFS} reference images")

    if any(not img.is_file() for img in imgs):
        raise SystemExit("One or more reference images do not exist")
    mode = configure_canvas(graph, bool(imgs), a.canvas_empty, a.aspect_ratio, a.asset_role)
    steps = fixed_steps(graph, a.steps)
    enc["inputs"]["prompt"] = a.prompt
    uploaded = [upload_image(a.base, img) for img in imgs]
    outdir = Path(a.out_dir)
    saved: list[Path] = []
    for i in range(a.count):
        g = copy.deepcopy(graph)
        seed = a.seed + i if a.seed >= 0 else -1
        g[NODE_SEED]["inputs"]["seed"] = seed
        for slot, filename in enumerate(uploaded, start=1):
            wire_reference(g, slot, filename)
        for n in g.values():
            # UI 底稿的 filename_prefix 带 %date:...% 模板，只在网页端展开；API 提交时按当前
            # 时间展开并追加种子，否则每次运行覆盖同一输出文件，history 各段指向同一张图
            if n.get("class_type") == "SaveImage":
                fp = n["inputs"].get("filename_prefix", "qw21")
                fp = re.sub(r"%date:[^%]*%", datetime.now().strftime("%Y%m%d%H%M%S"), fp)
                n["inputs"]["filename_prefix"] = f"{fp}_s{seed}_{uuid.uuid4().hex[:8]}"
        if a.workflow_out:
            a.workflow_out.parent.mkdir(parents=True, exist_ok=True)
            target = (a.workflow_out if a.count == 1 else
                      a.workflow_out.with_name(f"{a.workflow_out.stem}-{i + 1:02d}{a.workflow_out.suffix}"))
            with target.open("x", encoding="utf-8") as f:
                json.dump(g, f, ensure_ascii=False, indent=2)
        print(f"submitted candidate {i + 1}/{a.count} (mode={mode}, refs={len(imgs)}, steps={steps}, seed={seed})")
        saved.extend(submit_and_save(a.base, g, outdir, a.timeout))
    for s in saved:
        print(f"saved {s}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
