#!/usr/bin/env python3
"""Describe the CURRENT generation plan from on-disk project config only.

No LLM, no prompt re-analysis, no network. This is the single source for both
the AI's final delivery summary and the launcher's startup display.

Usage:
  python tools/describe_generation.py <project-root> [--out-dir <dir>] [--json]

Outputs:
  generation-profile.json   structured plan for launchers / later scripts
  生成方案说明.md            one-page human-readable summary

Status vocabulary is deliberately four-valued; never collapse "configured"
into "verified":
  configured  - written in the workflow / project config
  on_disk     - the named file exists in a model directory
  service     - the engine reports the node / model as available
  verified    - a real render record proves the combination ran
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MODEL_LOADERS = {
    "UNETLoader": ("unet_name", "main_model"),
    "CheckpointLoaderSimple": ("ckpt_name", "main_model"),
    "CLIPLoader": ("clip_name", "text_encoder"),
    "DualCLIPLoader": ("clip_name", "text_encoder"),
    "TripleCLIPLoader": ("clip_name", "text_encoder"),
    "VAELoader": ("vae_name", "vae"),
    "LoraLoader": ("lora_name", "lora"),
    "LoraLoaderModelOnly": ("lora_name", "lora"),
}


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def reachable_ids(graph: dict) -> set[str]:
    """Nodes that actually feed an output - mirrors verify_workflow_inputs."""
    outs = [n for n, v in graph.items() if v.get("class_type") in ("SaveVideo", "SaveImage", "SaveAudio")
            or v.get("outputs")]
    seen: set[str] = set()
    stack = list(outs)
    while stack:
        cur = str(stack.pop())
        if cur in seen or cur not in graph:
            continue
        seen.add(cur)
        node = graph[cur]
        for inp in (node.get("inputs") or {}).values():
            if isinstance(inp, list) and inp and isinstance(inp[0], str):
                stack.append(inp[0])
    return seen


def models_from_workflow(graph: dict) -> list[dict]:
    live = reachable_ids(graph)
    out = []
    for nid, node in graph.items():
        cls = node.get("class_type")
        if cls not in MODEL_LOADERS or nid not in live:
            continue
        field, role = MODEL_LOADERS[cls]
        name = (node.get("inputs") or {}).get(field)
        if isinstance(name, list):
            continue
        entry = {"node": nid, "loader": cls, "role": role, "name": str(name) if name else None}
        if cls in ("CLIPLoader", "DualCLIPLoader", "TripleCLIPLoader"):
            entry["role"] = "text_encoder"
        if cls == "LoraLoader" and isinstance((node.get("inputs") or {}).get("strength_model"), (int, float)):
            entry["strength"] = (node["inputs"])["strength_model"]
        out.append(entry)
    return out


def find_on_disk(root: Path, name: str | None) -> str:
    if not name:
        return "not_configured"
    for d in ("models", "models/diffusion_models", "models/loras", "models/clip",
              "models/text_encoders", "models/vae", "loras", "diffusion_models"):
        if (root / d / name).is_file():
            return "on_disk"
    return "not_found"


def lora_usage(name: str | None) -> str:
    """Usage text comes from the sidecar metadata, never from the requested strength."""
    if not name:
        return ""
    try:
        sys.path.insert(0, str(REPO / "tools"))
        from lora_metadata import read_lora  # type: ignore
        meta = read_lora(name)
        if isinstance(meta, dict):
            return str(meta.get("usage") or meta.get("description") or "")
    except Exception:
        pass
    return ""


def collect(root: Path) -> dict:
    project = read_json(root / "project.json") or read_json(root / "project.tela.json")
    policy = read_json(root / "execution-policy.json")
    engine = str(project.get("engine") or "comfyui").lower()
    profile = {
        "schema": "generation-profile/v1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "engine": engine,
        "execution": {
            "channel": str(policy.get("tela_transport") or ("server" if engine == "tela" else "comfyui")),
            "workflow": None,
            "source": "on-disk project.json / execution-policy.json / workflow api",
        },
        "models": [], "inputs": {}, "output": {}, "environment": {},
        "status_note": "configured/on_disk/service/verified are separate facts; "
                       "this tool never upgrades file presence to a verified render.",
    }

    wf = root / "workflow.api.json"
    if engine == "tela":
        wf = root / "project.tela.json" if (root / "project.tela.json").is_file() else root / "workflow.api.json"
    if wf.is_file():
        graph = read_json(wf)
        profile["execution"]["workflow"] = wf.name
        for entry in models_from_workflow(graph):
            entry["status"] = find_on_disk(root, entry.get("name"))
            if entry["role"] == "lora":
                entry["usage"] = lora_usage(entry.get("name"))
                entry["strength_source"] = "workflow" if "strength" in entry else "not_declared"
            profile["models"].append(entry)

    if engine == "tela":
        profile["execution"]["checkpoint"] = project.get("checkpoint") or project.get("tela_checkpoint")
        profile["execution"]["quant"] = project.get("quant") or project.get("tela_quant")
        profile["execution"]["vram_budget"] = policy.get("tela_vram_budget")
        profile["execution"]["text_quant"] = policy.get("tela_text_quant")
        profile["execution"]["single_pass"] = policy.get("tela_serve_args") or ""
        profile["environment"]["vram_detected"] = bool(policy.get("tela_vram_detected"))

    scenes = project.get("scenes") or []
    profile["output"]["segments"] = len(scenes)
    profile["output"]["segment_ids"] = [s.get("id") for s in scenes if isinstance(s, dict)]
    if scenes:
        first = scenes[0] if isinstance(scenes[0], dict) else {}
        profile["output"]["seconds_per_segment"] = first.get("seconds")
        profile["output"]["resolution"] = first.get("resolution") or project.get("resolution")
        profile["output"]["fps"] = first.get("fps") or project.get("fps")
    profile["inputs"] = {
        "reference_images": [s.get("ref_files") for s in scenes if isinstance(s, dict) and s.get("ref_files")],
        "audio_files": [s.get("audio_file") for s in scenes if isinstance(s, dict) and s.get("audio_file")],
        "guide_videos": [s.get("video_ref") or s.get("video_input") for s in scenes
                         if isinstance(s, dict) and (s.get("video_ref") or s.get("video_input"))],
    }
    profile["environment"]["service_visible"] = "not_checked"
    profile["environment"]["render_verified"] = "not_checked"
    return profile


def markdown(p: dict) -> str:
    ex = p["execution"]
    lines = ["# 生成方案说明", "", f"- 生成时间：{p['generated_at']}",
             f"- 引擎：{p['engine']} · 工作流：{ex.get('workflow') or '未找到'} · 通道：{ex['channel']}",
             "- 数据来源：项目已落盘配置（不重新分析提示词，不调用模型）", ""]
    if ex.get("checkpoint"):
        lines += [f"- 主权重：{ex['checkpoint']} · 量化 {ex.get('quant') or '未声明'}",
                  f"- 显存预算：{ex.get('vram_budget') or 'auto'} · 文本量化：{ex.get('text_quant') or '默认'}",
                  f"- 显存已检测：{'是' if p['environment'].get('vram_detected') else '未知（不猜测档位）'}", ""]
    lines += ["## 模型与 LoRA", ""]
    if not p["models"]:
        lines.append("（工作流中未找到可识别的 Loader 节点）")
    for m in p["models"]:
        role = m["role"]
        detail = f" · 强度 {m['strength']}（来自工作流）" if "strength" in m else ""
        usage = f" · 用途：{m['usage']}" if m.get("usage") else ""
        lines.append(f"- [{role}] {m.get('name') or '未命名'} — 状态 {m['status']}（配置指定 / 磁盘在场）{detail}{usage}")
    lines += ["", "## 输入素材", ""]
    for k, v in p["inputs"].items():
        vals = [x for x in v if x]
        lines.append(f"- {k}: {', '.join(str(x) for x in vals) if vals else '本任务未配置'}")
    o = p["output"]
    lines += ["", "## 输出规格", "",
              f"- 段数：{o.get('segments', 0)} · 段 id：{', '.join(str(x) for x in (o.get('segment_ids') or [])) or '未记录'}",
              f"- 单段时长：{o.get('seconds_per_segment') or '按段配置'}s",
              f"- 分辨率：{o.get('resolution') or '按工程配置'} · FPS：{o.get('fps') or '按工程配置'}",
              "", "## 状态说明", "",
              "- 配置指定：工作流写入该模型；磁盘在场：文件存在；服务可见：引擎可识别；实测通过：有真实生成记录。",
              "- 本说明只核到「配置指定 / 磁盘在场」；服务可见与实测通过由启动预检和生成记录补充，"
              "不把存在文件说成已成功加载。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", help="project root")
    ap.add_argument("--out-dir", default=None, help="output dir (default: project root)")
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args(argv)
    root = Path(args.root).expanduser().resolve()
    out = Path(args.out_dir).resolve() if args.out_dir else root
    out.mkdir(parents=True, exist_ok=True)
    p = collect(root)
    (out / "generation-profile.json").write_text(
        json.dumps(p, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "生成方案说明.md").write_text(markdown(p), encoding="utf-8")
    if args.as_json:
        print(json.dumps(p, ensure_ascii=False, indent=2))
    else:
        print(f"GENERATION PROFILE {p['engine']}: {len(p['models'])} model(s) -> "
              f"{out / 'generation-profile.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
