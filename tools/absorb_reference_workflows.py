#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把一份「参考工作流库」（UI 格式的 ComfyUI 工作流目录）吸收成结构化目录。

用途：别的工程里已经调通的工作流是最可靠的参数来源——底模、LoRA、步数、SigmaShift、
画幅、帧数、参考视频加载参数都在里面。本工具只做**只读**提取，不改参考库、不联网：

  python tools/absorb_reference_workflows.py --root <工作流目录> \
      --out references/reference-workflows.json --md references/reference-workflows.md

输出：
  * JSON：schema `reference-workflows/1`，每条含 family / models / loras / sampling /
    size / video_loader / ref_slots / features / node_types / migrate；
  * Markdown：人读的一张表 + 每个工作流的要点。

迁移建议（和 tools/tela_migrate.py 的 M0–M4 同义，但这里只判「能不能直接搬到 Tela」）：
  direct  —— H3 Ref2VA 一条链，没有额外后处理 → 可直接换 Tela 模板
  hybrid  —— H3 之后还挂插帧/超分/控姿 → 需要 Hybrid 执行器
  cf_only —— 不含 H3（MOSS / Krea 生图等）→ 留在 ComfyUI
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

BASE_TYPES = {
    "UNETLoader", "CLIPLoader", "VAELoader", "LoraLoaderModelOnly", "Power Lora Loader (rgthree)",
    "BasicScheduler", "KSamplerSelect", "BasicGuider", "SamplerCustomAdvanced", "RandomNoise",
    "VAEDecode", "VAEDecodeTiled", "VAEDecodeAudio", "CreateVideo", "SaveVideo", "VHS_VideoCombine",
    "VHS_LoadVideo", "LoadImage", "LoadAudio", "LoadAudioUI",
    "PrimitiveInt", "PrimitiveFloat", "PrimitiveString", "PrimitiveStringMultiline", "PrimitiveBoolean",
    "ResolutionSelector", "ComfyMathExpression", "ComfySwitchNode", "ModelAttentionBackend",
    "easy cleanGpuUsed", "MarkdownNote", "Note", "PreviewImage", "ImageResize+", "ImageScale",
    "ExtendIntermediateSigmas", "MiniMaxH3SigmaShift", "MiniMaxH3ImageToVideo",
    "MiniMaxH3AddGuide", "MiniMaxH3ReferenceToVideo", "MiniMaxH3MemoryEfficientSageAttentionPatch",
    "MiniMaxH3ImageToVideoLatent", "MiniMaxH3JointAVLatent",
}

FEATURES = [
    ("h3", r"MiniMaxH3"),
    ("depth_control", r"Depth|DWPose|ControlNet|Pose"),
    ("upscale", r"SeedVR2|Upscal"),
    ("interp", r"RIFE|GIMM|VFI|Interpolat"),
    ("image_model", r"MOSS|Krea"),
    ("audio", r"LoadAudio|Audio"),
    ("face_detail", r"FaceRefine|face"),
]

LORA_TURBO = re.compile(r"turbo|8step|4step|dmd|lightning", re.I)


def widgets_of(node):
    w = node.get("widgets_values")
    if isinstance(w, dict):
        return w
    if isinstance(w, list):
        return {f"w{i}": v for i, v in enumerate(w)}
    return {}


def first_scalar(node, keys=("unet_name", "clip_name", "vae_name", "lora_name", "model_name")):
    w = widgets_of(node)
    if isinstance(node.get("widgets_values"), list):
        for v in node["widgets_values"]:
            if isinstance(v, str) and (v.endswith(".safetensors") or v.endswith(".pt")
                                       or v.endswith(".ckpt") or v.endswith(".pth")):
                return v
    for k in keys:
        if k in w:
            return w[k]
    return None


def parse_ui(doc):
    nodes = [n for n in (doc.get("nodes") or []) if isinstance(n, dict)]
    types = [str(n.get("type") or "") for n in nodes]
    info = {
        "title": None,
        "family": None,
        "unet": [], "clip": [], "vae": [],
        "loras": [],
        "sampling": {},
        "size": {},
        "video_loader": [],
        "ref_slots": {},
        "node_types": sorted(set(t for t in types if t and t not in BASE_TYPES)),
    }
    for n in nodes:
        t = str(n.get("type") or "")
        w = widgets_of(n)
        if t == "UNETLoader":
            name = first_scalar(n, ("unet_name",))
            if name:
                info["unet"].append({"file": name, "weight_dtype": w.get("w1")})
        elif t == "CLIPLoader":
            name = first_scalar(n, ("clip_name",))
            if name:
                info["clip"].append({"file": name, "type": w.get("w1")})
        elif t == "VAELoader":
            name = first_scalar(n, ("vae_name",))
            if name:
                info["vae"].append(name)
        elif t in ("LoraLoaderModelOnly", "LoraLoader", "Power Lora Loader (rgthree)"):
            if t == "Power Lora Loader (rgthree)":
                if isinstance(n.get("widgets_values"), list):
                    for v in n["widgets_values"]:
                        if isinstance(v, dict) and v.get("lora"):
                            info["loras"].append({"file": v.get("lora"),
                                                  "strength": v.get("strength")})
            else:
                name = first_scalar(n, ("lora_name",))
                if name:
                    info["loras"].append({"file": name,
                                          "strength": w.get("w1", w.get("strength_model"))})
        elif t == "KSampler" or t == "KSamplerAdvanced":
            wl = n.get("widgets_values")
            if isinstance(wl, list) and len(wl) >= 7:
                info["sampling"]["steps"] = wl[2]
                info["sampling"]["cfg"] = wl[3]
                info["sampling"]["sampler"] = wl[4]
                info["sampling"]["scheduler"] = wl[5]
                info["sampling"]["denoise"] = wl[6]
        elif t == "BasicScheduler":
            info["sampling"]["steps"] = w.get("w1", w.get("steps"))
            info["sampling"]["scheduler"] = w.get("w0", w.get("scheduler"))
            info["sampling"]["denoise"] = w.get("w2", w.get("denoise"))
        elif t == "KSamplerSelect":
            info["sampling"]["sampler"] = w.get("w0", w.get("sampler_name"))
        elif t == "MiniMaxH3SigmaShift":
            info["sampling"]["sigma_shift"] = {"video": w.get("w0"), "audio": w.get("w1")}
        elif t == "ResolutionSelector":
            info["size"]["aspect_ratio"] = w.get("w0")
            info["size"]["megapixels"] = w.get("w1")
            info["size"]["multiple"] = w.get("w2")
        elif t in ("PrimitiveInt", "PrimitiveFloat") and isinstance(n.get("widgets_values"), list):
            vals = [v for v in n["widgets_values"] if isinstance(v, (int, float))]
            if vals:
                info["size"].setdefault("numbers", []).append(vals[0])
        elif t == "VHS_LoadVideo":
            d = widgets_of(n)
            info["video_loader"].append({
                "force_rate": d.get("force_rate"),
                "custom_width": d.get("custom_width"),
                "custom_height": d.get("custom_height"),
                "frame_load_cap": d.get("frame_load_cap"),
                "skip_first_frames": d.get("skip_first_frames"),
                "select_every_nth": d.get("select_every_nth"),
                "format": d.get("format"),
            })
        elif t.endswith("ReferenceToVideo") or t.endswith("ImageToVideo"):
            # ref2va 的 widgets 是 [prompt, width, height, length, ref_image_size]
            wl = n.get("widgets_values")
            if isinstance(wl, list) and len(wl) >= 4:
                nums = [v for v in wl if isinstance(v, (int, float))]
                if len(nums) >= 3:
                    info["size"].setdefault("w", nums[0])
                    info["size"].setdefault("h", nums[1])
                    info["size"].setdefault("length", nums[2])
            ins = [i.get("name") for i in (n.get("inputs") or [])]
            info["ref_slots"]["images"] = len([x for x in ins if "ref_image" in x])
            info["ref_slots"]["videos"] = len([x for x in ins if "ref_video_" in x])
            info["ref_slots"]["audios"] = len([x for x in ins if "ref_audio" in x])
        elif t in ("MarkdownNote", "Note") and not info["title"]:
            txt = str((n.get("widgets_values") or [""])[0] if isinstance(n.get("widgets_values"), list)
                      else "")
            for line in txt.splitlines():
                line = line.strip().lstrip("#-* ").strip()
                if line and len(line) > 2:
                    info["title"] = line[:80]
                    break
    if info["size"].get("length"):
        info["size"]["seconds"] = round(float(info["size"]["length"]) / 24.0, 2)
    feats = []
    model_text = " ".join([u["file"] or "" for u in info["unet"]]
                          + [c["file"] or "" for c in info["clip"]]
                          + list(info["vae"])
                          + [l["file"] or "" for l in info["loras"]])
    all_text = " ".join(types) + " " + model_text
    for name, pat in FEATURES:
        if re.search(pat, all_text):
            feats.append(name)
    info["features"] = feats
    if "turbo" in all_text.lower() or any(LORA_TURBO.search(l["file"] or "") for l in info["loras"]):
        info["features"].append("fast_lora")
    # 族：H3 优先（06-02 是 MOSS 首帧 + H3，算 mixed）；没有 H3 才看生图 / 超分
    has_h3 = "MiniMaxH3" in " ".join(types)
    has_img = re.search(r"MOSS|Krea", model_text, re.I)
    has_up = re.search(r"SeedVR2", model_text, re.I)
    if has_h3 and has_img:
        info["family"] = "mixed"
    elif has_h3:
        info["family"] = "h3"
    elif has_img and re.search(r"krea", model_text, re.I):
        info["family"] = "krea"
    elif has_img:
        info["family"] = "moss"
    elif has_up:
        info["family"] = "upscale"
    else:
        info["family"] = "other"
    h3_only = info["family"] in ("h3", "mixed")
    info["migrate"] = ("direct" if info["family"] == "h3"
                       and not {"upscale", "interp", "depth_control"} & set(feats)
                       else "hybrid" if h3_only and not has_img
                       else "cf_only")
    return info


def main(argv=None):
    ap = argparse.ArgumentParser(description="吸收参考工作流库（只读）")
    ap.add_argument("--root", required=True, help="参考工作流目录（含 ui 格式 .json）")
    ap.add_argument("--out", default="", help="输出 JSON（缺省不写）")
    ap.add_argument("--md", default="", help="输出 Markdown（缺省不写）")
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 个（调试用）")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    files = sorted(p for p in root.rglob("*.json") if p.is_file())
    if args.limit:
        files = files[:args.limit]
    items = []
    for f in files:
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, ValueError) as ex:
            items.append({"file": str(f.relative_to(root)), "error": f"读取失败：{ex}"})
            continue
        if "nodes" not in doc:
            items.append({"file": str(f.relative_to(root)), "error": "不是 UI 格式（无 nodes）"})
            continue
        info = parse_ui(doc)
        info["file"] = str(f.relative_to(root))
        info["dir"] = f.parent.name
        items.append(info)

    # 生成机目录路径不入库：只记来源类别与重跑命令，--root 由使用者自行给出。
    data = {"schema": "reference-workflows/1",
            "source": "本地 ComfyUI UI 格式参考工作流目录（只读提取；生成机路径不入库）",
            "regenerate": "python tools/absorb_reference_workflows.py --root <工作流目录> --out <json>",
            "count": len(items), "items": items}
    if args.out:
        Path(args.out).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.md:
        write_md(Path(args.md), data)
    ok = [i for i in items if not i.get("error")]
    print(f"{len(items)} 个文件，{len(ok)} 个解析成功；"
          f"direct={sum(1 for i in ok if i.get('migrate') == 'direct')} "
          f"hybrid={sum(1 for i in ok if i.get('migrate') == 'hybrid')} "
          f"cf_only={sum(1 for i in ok if i.get('migrate') == 'cf_only')}")
    return 0


def h3_rows(data):
    out = []
    for i in data["items"]:
        if i.get("error") or i.get("family") not in ("h3", "mixed"):
            continue
        s = i.get("size") or {}
        sam = i.get("sampling") or {}
        lo = "、".join(f"{Path(l['file']).name}@{l.get('strength')}" for l in (i.get("loras") or [])) or "—"
        unet = "、".join(Path(u["file"]).name for u in (i.get("unet") or [])) or "—"
        shift = (sam.get("sigma_shift") or {}).get("video")
        slots = i.get("ref_slots") or {}
        vl = (i.get("video_loader") or [{}])[0]
        vl_txt = (f"{vl.get('frame_load_cap')}f / skip {vl.get('skip_first_frames')} / "
                  f"每 {vl.get('select_every_nth')} 取 1 / {vl.get('force_rate')}fps") if vl else "—"
        res = f"{s['w']}×{s['h']}" if s.get("w") and s.get("h") else (f"{s['megapixels']} MP" if s.get("megapixels") else "—")
        out.append(f"| `{Path(i['file']).name}` | {unet} | {lo} | "
                   f"{sam.get('steps')}步{' / ' + str(shift) if shift else ''} | "
                   f"{res}{' / ' + str(s.get('length')) + 'f' if s.get('length') else ''} | "
                   f"{slots.get('images')} / {slots.get('videos')} / {slots.get('audios')} | "
                   f"{vl_txt} | {i.get('migrate')} |")
    return out or ["| — | — | — | — | — | — | — | — |"]


def write_md(path: Path, data):
    rows = []
    for i in data["items"]:
        if i.get("error"):
            rows.append(f"| `{i['file']}` | — | {i['error']} | — | — | — |")
            continue
        s = i.get("size") or {}
        unet = "、".join(Path(u["file"]).name for u in (i.get("unet") or [])) or "—"
        sam = i.get("sampling") or {}
        steps = sam.get("steps")
        ss = (sam.get("sigma_shift") or {}).get("video")
        if s.get("w") and s.get("h"):
            res = f"{s['w']}×{s['h']}"
        elif s.get("megapixels"):
            res = f"{s['megapixels']} MP"
        else:
            res = "—"
        frames = s.get("length")
        vl = (i.get("video_loader") or [{}])[0]
        vl_txt = (f"{vl.get('frame_load_cap')}f / skip {vl.get('skip_first_frames')} / "
                  f"每 {vl.get('select_every_nth')} 取 1") if vl else "—"
        rows.append(f"| `{i['file']}` | {i.get('family')} | {unet} | "
                    f"{steps}步{' / shift ' + str(ss) if ss else ''} | {res}{' / ' + str(frames) + 'f' if frames else ''} | "
                    f"{vl_txt} | {i.get('migrate')} |")
    body = [
        "# 参考工作流库（自动提取）",
        "",
        f"> 来源：{data.get('source', '本地参考工作流目录')}，共 {data['count']} 份。只读提取，不改参考库。",
        "> 重跑：`python tools/absorb_reference_workflows.py --root <工作流目录> --out <json> --md <md>`",
        "",
        "| 工作流 | 族 | 底模 | 采样 | 画幅 / 帧数 | 视频加载 | 迁移建议 |",
        "|---|---|---|---|---|---|---|",
        *rows,
        "",
        "## H3 一族的逐条取值（动作迁移/参考视频的关键参数）",
        "",
        "| 工作流 | 底模 | LoRA | 步数 / shift | 画幅 / 帧 | 参考槽（图/视频/音） | 视频加载 | 迁移 |",
        "|---|---|---|---|---|---|---|---|",
        *h3_rows(data),
        "",
        "## 关键要点",
        "",
        "- **视频加载参数是动作迁移的唯一事实来源**：`force_rate=24`、`custom_width/height`、"
        "`frame_load_cap`（帧数=秒数×24）、`skip_first_frames`、`select_every_nth`。"
        "ComfyUI 靠 `VHS_LoadVideo` 在加载阶段就归一；Tela 没有这些参数，必须由 Runner 用 ffmpeg 先做同样的归一。",
        "- **H3 一族的迁移建议**：只有 Ref2VA 一条链 → `direct`（可直接换 Tela 模板）；"
        "后面挂插帧/超分/控姿 → `hybrid`（需要 Hybrid 执行器）。",
        "- **非 H3 一族**（MOSS / Krea 生图、SeedVR2 超分）→ `cf_only`，Tela 没有对应能力。",
    ]
    path.write_text("\n".join(body) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
