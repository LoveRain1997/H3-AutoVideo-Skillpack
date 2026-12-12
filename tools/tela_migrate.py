#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把一份 ComfyUI 工作流判成 Tela 迁移级别（M0–M4）。

只读：解析 workflow api.json 的节点 class_type，不改文件、不加载模型、不联网。

级别（越靠前越适合 Tela 主引擎）：

  M0  单个 H3 视频节点，文生/单参考                  → 直接迁，零改造
  M1  单个 H3 视频节点 + 多参考图/参考音频/首尾帧      → 直接迁，槽位够（默认 8 图 / 1 视频 / 1 音频）
  M2  多个 H3 生成节点串联（多段、多镜头）             → 拆段迁，一段一个 Tela 任务
  M3  H3 视频 + 非 H3 前后处理（控姿/插帧/超分/换脸）   → Hybrid：H3 段走 Tela，其余留 ComfyUI
  M4  核心模型不是 H3（MOSS / Krea / SDXL 等）         → 不迁，留 ComfyUI

用法：
  python tools/tela_migrate.py <workflow.api.json> [--json]
  python tools/tela_migrate.py --project <任务目录> [--json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SCHEMA = "tela-migration/1"

# 槽位上限来自 templates/tela/tela-video-ref2va.json。chain_last_frame 是旧版末期字段，
# 不再计入 Tela 新工程；旧工程按 generation-continuity-policy.md 迁移。
TELA_SLOTS = {"ref_image": 8, "ref_video": 1, "ref_audio": 1}

# class_type 关键词 → 归类。全部小写匹配。
# H3 生成节点必须同时满足「含 h3 系族名」与「含生成语义」，避免把 UNETLoader / MarkdownNote 这类算进去。
H3_FAMILY = ("minimax", "h3", "ref2va", "fl2va")
H3_GEN_WORDS = ("videotoimage", "imagetovideo", "tovideo", "ref2va", "fl2va", "sampler", "generate")
PREPOST_HINTS = {
    "controlnet": "控姿/控制网", "openpose": "姿态", "dwpose": "姿态", "depth": "深度",
    "rife": "插帧", "interp": "插帧", "esrgan": "超分", "seedvr": "超分/修复",
    "upscale": "超分", "insight": "换脸", "segment": "分割", "samseg": "分割",
    "inpaint": "重绘", "brush": "重绘",
}
OTHER_MODEL_HINTS = {
    "moss": "MOSS 图像/首帧", "krea": "Krea 生图", "flux": "Flux 生图",
    "sdxl": "SDXL 生图", "qwen-image": "Qwen 生图", "wanvideo": "Wan 视频", "wan2": "Wan 视频",
    "ltx": "LTX 视频", "hunyuan": "混元视频",
}
NEUTRAL_HINTS = ("vae", "clip", "lora", "loader", "note", "markdown", "encode", "decode",
                 "primitive", "noise", "scheduler", "guider", "switch", "attention",
                 "resolution", "clean", "combine", "mask", "latent", "batch", "save",
                 "preview", "empty", "conditioning", "sampler", "select", "shift", "unet", "guidance", "colormatch", "imagescale", "concat", "sigmas", "string", "qwen")


def load_workflow(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit(f"{path} 不是 ComfyUI API 工作流（顶层应为对象）")
    return data


def classify(nodes: list[tuple[str, str, str]]) -> dict:
    """nodes: [(node_id, class_type, title)]，返回分类结果。

    只看 class_type（title 只用于展示）：标题里写 "H3" 的备注/加载器不算生成节点。
    无法归类的节点进 unknown，不参与「混用」判定——否则任何自定义节点都会把 H3 工程判成 M4。
    """
    h3, prepost, other, unknown = [], [], [], []
    for nid, cls, title in nodes:
        low = cls.lower()
        if any(f in low for f in H3_FAMILY) and any(g in low for g in H3_GEN_WORDS):
            h3.append((nid, cls))
            continue
        hit_pp = next((v for k, v in PREPOST_HINTS.items() if k in low), None)
        if hit_pp:
            prepost.append((nid, cls, hit_pp))
            continue
        # 模型判定看 class_type + 权重文件名；参数节点（guidance/scale/sampler 等）先排除
        all_low = f"{cls} {title}".lower()
        hit_other = next((v for k, v in OTHER_MODEL_HINTS.items() if k in all_low), None)
        if hit_other and not any(k in low for k in
                                 ("guidance", "colormatch", "scale", "concat", "sigmas", "preview",
                                  "note", "markdown", "text", "string")):
            other.append((nid, cls, hit_other))
            continue
        if any(k in low for k in NEUTRAL_HINTS):
            continue
        unknown.append((nid, cls, "未识别节点"))

    reasons: list[str] = []
    if not h3:
        if other:
            reasons.append("没有 H3 生成节点：" + "、".join(sorted({o[2] for o in other})))
            return result("M4", reasons, False, h3, prepost, other, unknown,
                          ["这份工作流的核心不是 H3，留在 ComfyUI 跑。"])
        reasons.append("没有可识别的 H3 生成节点")
        return result("M4", reasons, False, h3, prepost, other, unknown,
                      ["确认 workflow 文件是否选对；自定义节点（unknown）需要人工看一眼。"])

    if other:
        reasons.append("核心模型混用：" + "、".join(sorted({o[2] for o in other})))
        return result("M4", reasons, False, h3, prepost, other, unknown,
                      ["Tela 只跑 H3；混用其它视频/图像主干时整条留在 ComfyUI，或用 Hybrid 拆开。"])

    if len(h3) > 1:
        reasons.append(f"检测到 {len(h3)} 个 H3 生成节点（多段/多镜头串联）")
        return result("M2", reasons, True, h3, prepost, other, unknown,
                      ["按节点顺序拆成多段，一段一个 Tela 任务；需要上一段身体状态时用 runtime_refs 显式截帧作普通参考图，不要用自动 chain_last_frame。",
                       "拆段后每段自成一条 job，提示词与参考图按段裁剪；同一任务长镜头用 windowed_long_video，跨 Job 同步音画延续才用 ComfyUI AddGuide。"])

    if prepost:
        reasons.append("H3 + 非 H3 前后处理：" + "、".join(sorted({p[2] for p in prepost})))
        return result("M3", reasons, True, h3, prepost, other, unknown,
                      ["Hybrid：H3 生成段交给 Tela（--ref 图片/视频 + 音频），",
                       "控姿/插帧/超分/换脸留在 ComfyUI，两段用中间 mp4 交接。"])

    reasons.append("单个 H3 生成节点，无额外前后处理")
    return result("M1", reasons, True, h3, prepost, other, unknown,
                  ["直接迁：把参考图/参考音频按 Tela 槽位排好（图片 ≤8、视频 1、音频 1）。",
                   "纯文生或单参考可直接用 M0 路径，无需扩槽。"])


def result(level, reasons, ready, h3, prepost, other, unknown, hints) -> dict:
    return {
        "schema": SCHEMA,
        "level": level,
        "tela_ready": ready,
        "reasons": reasons,
        "h3_nodes": [{"id": n[0], "class_type": n[1]} for n in h3],
        "prepost_nodes": [{"id": n[0], "class_type": n[1], "role": n[2]} for n in prepost],
        "other_nodes": [{"id": n[0], "class_type": n[1], "role": n[2]} for n in other],
        "unknown_nodes": [{"id": n[0], "class_type": n[1]} for n in unknown],
        "tela_slots": TELA_SLOTS,
        "hints": hints,
    }


MODEL_NAME_WORDS = ("moss", "krea", "flux", "wan", "sdxl", "seedvr", "h3", "ltx", "hunyuan")


def _model_names(node: dict, cls: str = "") -> str:
    """从 widgets_values 里抽出模型名（checkpoint / unet 文件名），只留命中的短名。

    很多 Neko 工作流靠 CheckpointLoaderSimple 的权重文件名区分模型，节点类型本身是通用的；
    不看这一层就会把「MOSS 首帧 + H3 视频」误判成纯 H3。
    VAE / CLIP / LoRA 加载器的文件名不算「核心模型」——它们常借别家的包，容易误伤。
    """
    if any(k in cls.lower() for k in ("vae", "clip", "lora", "note", "markdown", "text", "string")):
        return ""
    out: list[str] = []

    def walk(v, depth=0):
        if depth > 4:
            return
        if isinstance(v, str):
            if any(w in v.lower() for w in MODEL_NAME_WORDS):
                out.append(v.strip()[:80])
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x, depth + 1)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x, depth + 1)

    walk(node.get("widgets_values"))
    return " ".join(out[:3])


def nodes_of(workflow: dict) -> list[tuple[str, str, str]]:
    """兼容两种格式：API（{id: {class_type}}）与 UI（{nodes: [{id, type, title}]}）。

    返回的 title 里会拼上权重文件名，只用于「模型混用」判定，不用于 H3 生成节点判定。
    """
    if isinstance(workflow.get("nodes"), list):
        out = []
        for n in workflow["nodes"]:
            if not isinstance(n, dict):
                continue
            cls = str(n.get("type") or "")
            if cls:
                title = " ".join(x for x in (str(n.get("title") or ""), _model_names(n, cls)) if x)
                out.append((str(n.get("id")), cls, title))
        return out
    nodes = []
    for nid, node in workflow.items():
        if not isinstance(node, dict):
            continue
        cls = str(node.get("class_type") or node.get("type") or "")
        title = " ".join(x for x in (str(node.get("_meta", {}).get("title") or ""),
                                     _model_names(node, cls)) if x)
        if cls:
            nodes.append((str(nid), cls, title))
    return nodes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="判断一份工作流适合怎么迁到 Tela（M0–M4）")
    ap.add_argument("workflow", nargs="?", help="workflow api.json 路径")
    ap.add_argument("--project", help="任务目录：从中读 project.json 的 video_workflow")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    a = ap.parse_args(argv)

    path = None
    if a.workflow:
        path = Path(a.workflow)
    elif a.project:
        root = Path(a.project)
        proj = json.loads((root / "project.json").read_text(encoding="utf-8"))
        name = proj.get("video_workflow") or proj.get("workflow") or ""
        if not name:
            print("project.json 里没有 video_workflow", file=sys.stderr)
            return 2
        path = root / name
    if not path or not path.exists():
        print(f"找不到工作流文件：{path}", file=sys.stderr)
        return 2

    res = classify(nodes_of(load_workflow(path)))
    res["workflow"] = str(path)
    if a.json:
        print(json.dumps(res, ensure_ascii=True, indent=2))
    else:
        print(f"迁移级别 : {res['level']}（可直接用 Tela：{'是' if res['tela_ready'] else '否'}）")
        print(f"工作流   : {path}")
        for r in res["reasons"]:
            print(f"  依据   : {r}")
        for h in res["hints"]:
            print(f"  建议   : {h}")
        if res["prepost_nodes"]:
            print("  非 H3 节点：" + "、".join(f"{n['id']}:{n['class_type']}" for n in res["prepost_nodes"]))
        if res["other_nodes"]:
            print("  其它模型：" + "、".join(f"{n['id']}:{n['class_type']}" for n in res["other_nodes"]))
        if res["unknown_nodes"]:
            print("  自定义节点：" + "、".join(f"{n['id']}:{n['class_type']}" for n in res["unknown_nodes"][:8])
                  + ("…" if len(res["unknown_nodes"]) > 8 else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
