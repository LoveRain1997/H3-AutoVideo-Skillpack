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
import importlib.util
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
    "LoraLoaderBypassModelOnly": ("lora_name", "lora"),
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


def default_config(root: Path) -> str:
    main = read_json(root / "project.json")
    tela = isinstance(main, dict) and main.get("engine") == "tela"
    if (root / "project.tela.json").is_file() and (tela or not (root / "project.json").is_file()):
        return "project.tela.json"
    return "project.json"


def package_runner():
    """Load package rules without bootstrapping a run or opening a project log."""
    path = Path(__file__).resolve().parents[1] / "runner/run_all.py"
    spec = importlib.util.spec_from_file_location("_h3_preview_runner", path)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    return runner


def resolve_launch(root: Path, config=None, run_args=()):
    runner = package_runner()
    warnings = []
    runner.log = warnings.append
    args = runner.runner_parser().parse_args(run_args)
    explicit = any(x == "--config" or x.startswith("--config=") for x in run_args)
    if explicit and config and config != args.config:
        raise ValueError("预览配置与启动参数 --config 冲突")
    args.config = args.config if explicit else config or default_config(root)
    project = read_json(root / args.config)
    if not isinstance(project, dict) or not project:
        raise ValueError(f"无法读取工程配置 {args.config}")
    policy = read_json(root / "execution-policy.json")
    try:
        plan = runner.resolve_execution_plan(project, policy, args)
    except (RuntimeError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"无法解析启动方案：{exc}") from exc
    # Same geometry as the Runner. Workflow overrides and final encoders can differ.
    values = {k: item["value"] for k, item in plan["settings"].items()}
    try:
        size = runner.resolve_size(values, values.get("align") or 16)
    except (TypeError, ValueError, ArithmeticError):
        size = None
    if size:
        plan["estimated_size"] = {"width": size[0], "height": size[1]}
    # 每段实际清晰度由唯一解析器给出（与 Runner 完全同源）；预览/Studio 只展示，不自行计算。
    engine = str(project.get("engine") or "").lower()
    per_job = {}
    try:
        hw = runner.resolution_hardware()
        per_job = runner.resolve_scene_resolutions(
            engine, project, [s for s in (project.get("scenes") or []) if isinstance(s, dict)],
            plan.get("resolution") or {}, hw)
    except Exception as exc:
        warnings.append(f"清晰度解析不可用：{exc}")
    for job in plan["jobs"]:
        r = per_job.get(job["id"])
        if r is not None:
            job["megapixels"] = r.megapixels
            job["resolution_source"] = r.source
            job["width"], job["height"] = r.width, r.height
    plan["resolutions"] = {sid: r.as_dict() for sid, r in per_job.items()}
    if "estimated_size" not in plan and per_job:
        first = next(iter(per_job.values()))
        if first.width and first.height:
            plan["estimated_size"] = {"width": first.width, "height": first.height}
    plan["warnings"] = warnings
    return project, policy, plan


def collect(root: Path, config: str | None = None, run_args=()) -> dict:
    project, policy, plan = resolve_launch(root, config, run_args)
    config = plan["config"]
    engine = str(project.get("engine") or "未声明").lower()
    channel = (policy.get("tela_transport") or "cli") if engine == "tela" else engine
    ids = {job["id"] for job in plan["jobs"]}
    scenes = [sc for sc in project.get("scenes") or [] if sc.get("id") in ids]
    resolution = read_json(root / "task/capability-resolution.json")
    if not isinstance(resolution, dict) or resolution.get("engine") not in (None, engine):
        resolution = {}
    profile = {
        "schema": "generation-profile/v1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "engine": engine,
        "execution": {
            **plan,
            "channel": channel,
            "engine_lock": project.get("engine_lock") or {},
            "capability_snapshot": resolution.get("requests") or [],
            "workflow": None,
            "source": f"on-disk {config} / execution-policy.json / workflow api",
        },
        "models": [], "inputs": {}, "output": {}, "environment": {},
        "status_note": "configured/on_disk/service/verified are separate facts; "
                       "this tool never upgrades file presence to a verified render.",
    }

    workflows = list(dict.fromkeys(j["workflow"] for j in profile["execution"]["jobs"] if j["workflow"]))
    if not workflows:
        workflows = [project.get("video_workflow") or "workflow.api.json"]
    profile["execution"]["workflow"] = ", ".join(
        wf if (root / wf).is_file() else f"{wf}（缺失）" for wf in workflows)
    for workflow in workflows:
        graph = read_json(root / workflow)
        if not isinstance(graph, dict):
            continue
        nodes = {k: v for k, v in graph.items() if isinstance(v, dict)}
        for entry in models_from_workflow(nodes):
            entry["workflow"] = workflow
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

    profile["output"]["segments"] = len(scenes)
    profile["output"]["segment_ids"] = [s.get("id") for s in scenes if isinstance(s, dict)]
    if scenes:
        first = scenes[0]
        durations = {sc.get("seconds") for sc in scenes}
        profile["output"]["seconds_per_segment"] = first.get("seconds") if len(durations) == 1 else None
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


def launch_summary(ex: dict) -> list[str]:
    rt = ex["runtime"]
    src = ex["runtime_sources"]
    rest = rt["rest"]
    shutdown = rt["shutdown"]
    ids = "、".join(str(job["id"]) for job in ex["jobs"]) or "无"
    scope = {"assets": "仅素材", "videos": "仅视频", "all": "素材与视频"}[ex["scope"]]
    if ex["scope"] == "assets":
        ids = "本次不提交视频"
    settings = " · ".join(f"{k}={v['value']}（{v['source']}）" for k, v in ex["settings"].items())
    pause = f"每 {rest['every']} 段休息 {rest['minutes']} 分钟" if rest["every"] else "不休息"
    power = f"成功后 {shutdown['delay_s']} 秒关机" if shutdown["enabled"] else "不关机"
    upscale = ex["upscale"]
    scale = f"{upscale['route']} ×{upscale['scale']:g}" if upscale else "关闭"
    return [f"- {scope} · 段范围 {ids}（{src['segments']}）",
            f"- 输出 {settings or '未声明'}",
            f"- {pause}（{src['rest_every']}） · {power}（{src['shutdown']}） · 超分 {scale}",
            *[f"- 提醒 {w}" for w in ex["warnings"]]]


def markdown(p: dict) -> str:
    ex = p["execution"]
    lines = ["# 生成方案说明", "", f"- 生成时间：{p['generated_at']}",
             f"- 引擎：{p['engine']} · 工作流：{ex.get('workflow') or '未找到'} · 通道：{ex['channel']}",
             "- 数据来源：项目已落盘配置（不重新分析提示词，不调用模型）", ""]
    lines.append(f"- 所选配置 {ex['config']} · 引擎锁 {ex['engine_lock'].get('status', '未记录')}")
    lines.extend(launch_summary(ex))
    lines.append("- 本次可改 --segments、--aspect-ratio、--megapixels、--segment-mp、--test-mode、--rest-every、--no-shutdown")
    if p["engine"] == "tela":
        lines.append("- Tela 超分可用 --upscale 调整，模型与量化随工程配置")
    lines.append("- 持久修改用 h3av config set，重新构建后生效。启动参数优先于工程设置。")
    if ex.get("checkpoint"):
        lines += [f"- 主权重：{ex['checkpoint']} · 量化 {ex.get('quant') or '未声明'}",
                  f"- 显存预算：{ex.get('vram_budget') or 'auto'} · 文本量化：{ex.get('text_quant') or '默认'}",
                  f"- 显存已检测：{'是' if p['environment'].get('vram_detected') else '未知（不猜测档位）'}", ""]
    lines += ["", "## 能力与执行路径（上次解析）", ""]
    if not ex["capability_snapshot"]:
        lines.append("暂无解析记录，执行前按能力请求重新核对。")
    for item in ex["capability_snapshot"]:
        impl = (item.get("selected") or {}).get("implementation_id") or "未选定"
        lines.append(f"- {item.get('capability_id')} · {item.get('necessity')} → {impl} · {item.get('outcome')}")
    lines += ["", "## 各段配置", ""]
    for job in ex["jobs"]:
        mp_txt = ""
        if job.get("megapixels") is not None:
            size_txt = f" {job.get('width')}×{job.get('height')}" if job.get("width") and job.get("height") else ""
            mp_txt = f" · 执行 {job['megapixels']:g}MP（{job.get('resolution_source') or 'auto'}）{size_txt}"
        lines.append(f"- {job['id']} · {job['seconds']}s · {job['workflow'] or '未声明工作流'}"
                     f" · 策略 {job['strategy'] or '未声明'}{mp_txt} · 覆盖 {job['parameters'] or '无'}")
    lines += ["", "## 模型与 LoRA", ""]
    if not p["models"]:
        lines.append("（工作流中未找到可识别的 Loader 节点）")
    for m in p["models"]:
        role = m["role"]
        detail = f" · 强度 {m['strength']}（来自工作流）" if "strength" in m else ""
        usage = f" · 用途：{m['usage']}" if m.get("usage") else ""
        lines.append(f"- [{role}] {m.get('name') or '未命名'} · {m['workflow']} · {m['status']}{detail}{usage}")
    lines += ["", "## 输入素材", ""]
    for k, v in p["inputs"].items():
        vals = [x for x in v if x]
        lines.append(f"- {k}: {', '.join(str(x) for x in vals) if vals else '本任务未配置'}")
    o = p["output"]
    lines += ["", "## 输出规格", "",
              f"- 段数：{o.get('segments', 0)} · 段 id：{', '.join(str(x) for x in (o.get('segment_ids') or [])) or '未记录'}",
              "- 单段时长：" + (f"{o['seconds_per_segment']}s" if o.get("seconds_per_segment") else "按段配置"),
              f"- 分辨率：{o.get('resolution') or '按工程配置'} · FPS：{o.get('fps') or '按工程配置'}",
              "", "## 状态说明", "",
              "- 配置指定：工作流写入该模型；磁盘在场：文件存在；服务可见：引擎可识别；实测通过：有真实生成记录。",
              "- 本说明只核到「配置指定 / 磁盘在场」；服务可见与实测通过由启动预检和生成记录补充，"
              "不把存在文件说成已成功加载。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", help="project root")
    ap.add_argument("--config", help="selected project configuration")
    ap.add_argument("--preview", action="store_true", help="只读预览，不写文件")
    ap.add_argument("--out-dir", default=None, help="output dir (default: project root)")
    ap.add_argument("--json", action="store_true", dest="as_json")
    ap.add_argument("--summary", action="store_true", help="只读启动摘要")
    argv = list(sys.argv[1:] if argv is None else argv)
    split = argv.index("--") if "--" in argv else len(argv)
    args = ap.parse_args(argv[:split])
    run_args = argv[split+1:]
    root = Path(args.root).expanduser().resolve()
    out = Path(args.out_dir).resolve() if args.out_dir else root
    try:
        if args.summary:
            _, _, plan = resolve_launch(root, args.config, run_args)
            print("\n".join(launch_summary(plan)))
            return 0
        p = collect(root, args.config, run_args)
    except ValueError as exc:
        ap.error(str(exc))
    if args.preview:
        print(json.dumps(p, ensure_ascii=False, indent=2) if args.as_json else markdown(p))
        return 0
    out.mkdir(parents=True, exist_ok=True)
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
