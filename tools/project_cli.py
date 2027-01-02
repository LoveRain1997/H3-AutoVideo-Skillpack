#!/usr/bin/env python3
"""项目与配置管理 CLI（规格 P1 的「完整 CLI 项目和配置管理接口」）。

规格第八条原则：**CLI 是唯一执行入口**。真正的构建与生成走 CLI 与构建脚本，
这里提供的接口必须是：

- 非交互：每条命令都能在无人值守下跑完，不问问题；
- 可机器读：每条命令都有 `--json`；
- 只读优先：只有 `config set` / `config unset` / `project add` / `project remove`
  会写文件，其余全是只读。

命令：
    project list                列出已登记的工程
    project add <dir>           登记一个工程（读它的 project.json）
    project remove <dir>        从登记里去掉（不删工程文件）
    project show <dir>          工程状态：引擎 / 段 / 产物 / 参数快照
    project engine list/validate/derive          工程级引擎视图与校验
    project engine refresh [--yes]               重检能力门；确认后才更新引擎配置与证据
    project engine confirm                       确认原引擎；未选择的新工程可首次明确锁定，不可切换
    注：已撤销 switch 子命令；已锁定工程不可中途切换引擎，要换请新建项目
    project backup/restore/inspect  工程完整备份、还原与清单检查
    assets add/list/remove      工程素材库（本地文件 / URL）
    task start/list/status/pause/resume/stop  工程任务生命周期
    config show <dir>           四层配置 + 本次生效参数
    config layers <dir>         每层原始声明
    config get <dir> <参数 id>   某个参数当前值与来源
    config set <dir> <参数 id> <值>  在某一层改一个参数
    config unset <dir> <参数 id>    把某一层的某个参数删掉
    models list                 模型 / LoRA 清单
    params list                 参数描述目录
    params check                账本 × 目录 的兼容性检查

用法：
    python scripts/h3av.py project list
    python scripts/h3av.py config set E:/work/proj sampler.cfg 1.2 --layer project
    python scripts/h3av.py config set E:/work/proj lora.pika_h3_flex_ref2va_v1_bf16.strength 0.75 --layer job --job S09
    python scripts/h3av.py params check --project E:/work/proj --json
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import tempfile
from datetime import datetime
from pathlib import Path


def _json_cli_value(text: str):
    """解析可选的 JSON 参数：支持行内 JSON 或 @文件路径；空串返回 None。"""
    import json
    raw = (text or "").strip()
    if not raw:
        return None
    if raw.startswith("@"):
        raw = Path(raw[1:]).read_text(encoding="utf-8")
    return json.loads(raw)


def _repo_root() -> Path:
    """冻结壳与源码共用：`H3_SKILLPACK_ROOT`（校验过）优先，其次本文件位置。

    本模块由 scripts/h3av.py 按路径动态加载；冻结后 __file__ 在打包目录里，
    不能用来推模板与启动脚本的位置。
    """
    env = os.environ.get("H3_SKILLPACK_ROOT")
    if env and (Path(env) / "scripts" / "h3av.py").is_file() \
            and (Path(env) / "tools" / "final_format.py").is_file():
        return Path(env).resolve()
    return Path(__file__).resolve().parents[1]


REPO = _repo_root()
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import runtime_paths  # noqa: E402  （tools/runtime_paths.py：冻结运行时协议）
from runtime_paths import utc_now as now  # noqa: E402
import engine_views  # noqa: E402  （engine-views/v1：工程级引擎视图）
import engine_lock  # noqa: E402  （engine-lock/v2：项目引擎锁定）
import asset_manager  # noqa: E402  （asset-manifest/v1：工程素材库）
import project_backup  # noqa: E402  （h3av-project-backup/v1：工程备份）
import task_control  # noqa: E402  （task-state/v1：工程任务生命周期）

LAYERS = ("project", "target", "job", "run")
TEMPLATES = ("dance", "drama", "motion_transfer")
def projects_home() -> Path:
    """新建工程的默认父目录（与 Skillpack 安装目录分离，可换盘）。"""
    return Path(os.environ.get("H3AV_PROJECTS_HOME") or (Path.home() / "H3Projects"))


def data_home() -> Path:
    """用户数据目录（每次现读环境变量：测试与多实例要能各自隔离）。"""
    return Path(os.environ.get("H3AV_HOME") or (Path.home() / ".h3-autovideo"))


def registry_path() -> Path:
    return data_home() / "projects" / "registry.json"


# ---------------------------------------------------------------- 基础工具


def load_sibling(name: str):
    return importlib.import_module(name)


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def write_json_atomic(path: Path, obj) -> None:
    """原子写：先写临时文件再替换，中途失败不会留下半截配置。"""
    path = Path(path)
    text = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    runtime_paths.atomic_write_if_changed(path, text)


def parse_value(raw: str):
    """命令行上的值：能当 JSON 就当 JSON（数字 / 布尔 / 数组），否则按字符串。"""
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def emit(args, payload: dict, lines: list[str]) -> None:
    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for line in lines:
            print(line)


# ---------------------------------------------------------------- 工程登记


def registry_load() -> dict:
    data = read_json(registry_path(), {}) or {}
    data.setdefault("schema", 1)
    data.setdefault("projects", [])
    return data


def registry_save(data: dict) -> None:
    write_json_atomic(registry_path(), data)


def project_path(arg: str) -> Path:
    return Path(arg).expanduser().resolve()


def project_state(path: Path) -> dict:
    """工程现状：只读工程目录里的产物文件，不改任何东西。"""
    project = read_json(path / "project.json", {}) or {}
    views_index = read_json(path / engine_views.INDEX_NAME, {}) or {}
    active_view = str(views_index.get("active_engine") or "").strip().lower()
    engine = active_view if active_view in engine_views.ENGINES else None
    if not engine:
        engine = project.get("engine")
    if not engine:
        cfg = read_json(path / "task" / "build-config.json", {}) or {}
        engine = cfg.get("engine")
    if not engine:
        engine = (project.get("engine_policy") or {}).get("preference")
    state = {
        "path": str(path),
        "name": project.get("name") or path.name,
        "engine": engine,
        "engine_views": str(path / engine_views.INDEX_NAME)
        if (path / engine_views.INDEX_NAME).is_file() else "",
        "exists": (path / "project.json").is_file(),
        "scenes": len(project.get("scenes") or []),
        "segments": [],
        "runs": [],
        "has_parameter_snapshot": (path / "parameter-snapshot.json").is_file(),
        "has_parameter_catalog": (path / "parameter-catalog.json").is_file(),
        "has_model_catalog": (path / "model-catalog.json").is_file(),
    }
    out = project.get("output") if isinstance(project.get("output"), dict) else {}
    if out:
        state["output"] = {k: out.get(k) for k in
                           ("aspect_ratio", "megapixels", "width", "height", "fps",
                            "align", "quality_profile") if out.get(k) is not None}
        state["output_sources"] = dict(out.get("sources") or {})
        src = state["output_sources"]
        state["output_warnings"] = [
            f"{k} 来自 {v}，不是用户显式选择"
            for k, v in src.items()
            if v in ("workflow_default", "package_default")
        ]
    last = read_json(path / "task" / "last-run.json", {}) or {}
    if isinstance(last, dict) and last:
        state["last_run"] = last
        eff = last.get("output") if isinstance(last.get("output"), dict) else {}
        if eff:
            state["effective_output"] = eff
    seg_dir = path / "segments"
    if seg_dir.is_dir():
        state["segments"] = sorted(p.name for p in seg_dir.glob("*.mp4"))
    run_dir = path / "runs"
    if run_dir.is_dir():
        state["runs"] = sorted(p.name for p in run_dir.iterdir()
                               if p.is_dir() and not p.name.startswith("reset-"))
    return state


def cmd_project_list(args) -> int:
    reg = registry_load()
    rows = []
    lines = []
    for item in reg.get("projects") or []:
        p = Path(item.get("path") or "")
        alive = p.is_dir()
        state = project_state(p) if alive else {}
        row = {**item, "exists": alive}
        if state.get("engine"):
            row["engine"] = state["engine"]
        if state.get("scenes") is not None:
            row["scenes"] = state["scenes"]
        rows.append(row)
        lines.append(f"  [{'在' if alive else '失'}] {item.get('name') or p.name}"
                     f"｜引擎 {row.get('engine') or '-'}"
                     f"｜段 {row.get('scenes', 0)}"
                     f"｜{p}")
    if not rows:
        lines.append("（还没有登记的工程）")
    emit(args, {"projects": rows}, ["已登记工程："] + lines)
    return 0


def register_project(path: Path) -> dict:
    """把工程写进登记表（幂等）。只记路径与状态，不动工程文件。"""
    state = project_state(path)
    reg = registry_load()
    rows = reg.get("projects") or []
    entry = None
    for item in rows:
        if Path(item.get("path") or "").resolve() == path:
            entry = item
            break
    if entry is None:
        entry = {"path": str(path), "added_at": now()}
        rows.append(entry)
    entry.update({
        "name": state["name"],
        "engine": state["engine"],
        "scenes": state["scenes"],
        "last_seen": now(),
    })
    reg["projects"] = rows
    registry_save(reg)
    return entry


def _route_engine_for_new_project(template: str, engine: str = "auto", workflow=None) -> dict:
    """新工程引擎路由（用户指定 > 自带工作流 > 能力路由 > 包默认）。

    用户自带 ComfyUI 工作流（create --workflow FILE）即 comfyui 建项，与
    --engine tela 冲突时失败；显式 comfyui 不探测；显式 tela 仍要过四道门，
    不可用时返回 error，由 create 明确失败而不是建一个跑不起来的工程。auto
    只在既无用户引擎也无工作流时按包默认/能力路由选，并落 PROVISIONAL 锁。
    探测模块不可用时也不假装通过，写明原因。
    """
    requested = str(engine or "auto").strip().lower()
    default_warning = ""
    if workflow:
        if requested == "tela":
            return {"schema": "engine-route/v1", "engine": "",
                    "source": "workflow_conflict",
                    "reasons": ["用户自带 ComfyUI 工作流，与 --engine tela 冲突"],
                    "warnings": [], "gates": {}, "tela_ready": None,
                    "ask_user": False,
                    "error": "自带 ComfyUI 工作流不能按 Tela 建项；去掉 --engine tela，或改用 --engine comfyui"}
        return {"schema": "engine-route/v1", "engine": "comfyui",
                "source": "user_workflow",
                "reasons": ["用户自带 ComfyUI 工作流，按 comfyui 建项并锁定"],
                "warnings": [], "gates": {}, "tela_ready": None,
                "ask_user": False, "error": ""}
    if requested == "comfyui":
        return {"schema": "engine-route/v1", "engine": "comfyui",
                "source": "explicit", "reasons": ["创建时显式指定 comfyui，不探测"],
                "warnings": [], "gates": {}, "tela_ready": None,
                "ask_user": False, "error": ""}
    if requested == "auto":
        # 包默认引擎（config/project-defaults.json: default_engine）。
        # 只作用于“新建工程”；已有工程刷新/重检仍走各自的引擎锁与能力路由。
        try:
            defaults = json.loads(
                (REPO / "config" / "project-defaults.json").read_text(encoding="utf-8"))
            if str(defaults.get("default_engine") or "").strip().lower() == "comfyui":
                return {"schema": "engine-route/v1", "engine": "comfyui",
                        "source": "package_default",
                        "reasons": ["包默认视频引擎为 ComfyUI（config/project-defaults.json）"],
                        "warnings": [], "gates": {}, "tela_ready": None,
                        "ask_user": False, "error": ""}
        except Exception as exc:  # noqa: BLE001 — 配置损坏时落回能力路由，但留下可见原因
            default_warning = (
                f"包默认引擎配置不可读，已按能力路由继续：{type(exc).__name__}: {exc}")
    cfg = {"mode": template, "engine": "auto" if requested not in ("tela",) else "tela"}
    try:
        import engine_capability
        route = engine_capability.route_new_project(cfg, REPO)
        if default_warning:
            route["warnings"] = [*(route.get("warnings") or []), default_warning]
        if requested == "auto" and route.get("engine") == "tela" and not route.get("error"):
            route["warnings"] = [*(route.get("warnings") or []),
                "本次既未指定 --engine 也未给 --workflow，按包默认/能力路由选为 tela"
                "（PROVISIONAL 锁，构建前须 project engine confirm）。用户指定了 ComfyUI "
                "或自带工作流时，新建工程用 --engine comfyui / --workflow 文件直接锁定"]
        return route
    except Exception as exc:  # noqa: BLE001 — 能力模块坏了也要留下可读原因
        reason = f"能力探测不可用（{type(exc).__name__}: {exc}）"
        if requested == "tela":
            return {"schema": "engine-route/v1", "engine": "",
                    "source": "capability_unavailable",
                    "reasons": [reason + "，无法验证显式 tela"],
                    "warnings": [], "gates": {}, "tela_ready": None,
                    "ask_user": True, "error": reason + "，不能按显式 tela 建工程"}
        return {"schema": "engine-route/v1", "engine": "comfyui",
                "source": "capability_unavailable",
                "reasons": [reason + "，按 ComfyUI 建工程"],
                "warnings": [], "gates": {}, "tela_ready": None,
                "ask_user": False, "error": ""}


def cmd_project_create(args):
    return create_project(args.dir, template=args.template, name=args.name, base_dir=args.projects_home,
                          force=args.force, no_register=args.no_register, scope=args.scope,
                          episodes=getattr(args, "episodes", None),
                          engine=getattr(args, "engine", "auto"), accept_route=getattr(args, "accept_route", False),
                          workflow=getattr(args, "workflow", None),
                          report=lambda data, lines: emit(args, data, lines))


def _graph_upstream(graph: dict, start: str) -> set[str]:
    seen: set[str] = set()
    stack = [str(start)]
    while stack:
        nid = stack.pop()
        if nid in seen or nid not in graph:
            continue
        seen.add(nid)
        for value in (graph[nid].get("inputs") or {}).values():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) \
                    and value[0] in graph:
                stack.append(value[0])
    return seen


def _alloc_node_ids(graph: dict, preferred: tuple[str, ...]) -> list[str]:
    used = {str(k) for k in graph}
    out: list[str] = []
    for wanted in preferred:
        if wanted not in used:
            used.add(wanted)
            out.append(wanted)
            continue
        n = max([int(k) for k in used if str(k).isdigit()] + [0]) + 1
        while str(n) in used:
            n += 1
        used.add(str(n))
        out.append(str(n))
    return out


def _default_comfy_workflow(template: str, pkg: dict) -> tuple[dict, dict]:
    """从包内 UI 基线派生可执行 API 图：SaveVideo 落盘 + LoadAudio 同时接交付音轨与 H3 参考。"""
    tpl_dir = "dance" if template == "motion_transfer" else template
    ui_path = REPO / "templates" / f"{tpl_dir}-default-workflow" / "工作流-ui.json"
    if not ui_path.is_file():
        raise ValueError(f"缺少默认工作流模板：{ui_path}")
    spec = importlib.util.spec_from_file_location(
        "h3av_ui_to_api", REPO / "tools" / "workflow-tools" / "ui_to_api.py")
    if spec is None or spec.loader is None:
        raise ValueError("ui_to_api.py 不可用")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ui = read_json(ui_path, None)
    if not isinstance(ui, dict):
        raise ValueError(f"无法读取默认工作流模板：{ui_path}")
    graph, _warnings = mod.ui_to_api(ui)
    graph = {str(k): copy.deepcopy(v) for k, v in graph.items() if isinstance(v, dict)}
    outputs = [k for k, v in graph.items()
               if v.get("class_type") in ("VHS_VideoCombine", "SaveVideo")
               and (v.get("inputs") or {}).get("save_output", True) is not False]
    if len(outputs) != 1:
        raise ValueError(f"默认工作流应有唯一落盘节点，实际 {outputs}")
    old_out = outputs[0]
    old_inputs = graph[old_out].get("inputs") or {}
    if graph[old_out].get("class_type") == "VHS_VideoCombine":
        images_src = old_inputs.get("images")
    else:
        video_link = old_inputs.get("video")
        if not (isinstance(video_link, list) and video_link and video_link[0] in graph):
            raise ValueError("默认工作流 SaveVideo 缺少 CreateVideo 输入")
        images_src = (graph[video_link[0]].get("inputs") or {}).get("images")
    if not (isinstance(images_src, list) and images_src and images_src[0] in graph):
        raise ValueError("默认工作流缺少可接到落盘输出的图像节点")
    reachable = _graph_upstream(graph, str(images_src[0]))
    conditions = [k for k in reachable
                  if graph[k].get("class_type") in ("MiniMaxH3ReferenceToVideo", "MiniMaxH3ImageToVideo")]
    if len(conditions) != 1:
        raise ValueError(f"默认工作流应有一个 H3 条件节点，实际 {conditions}")
    cond_id = conditions[0]
    cond_inputs = graph[cond_id].setdefault("inputs", {})
    prompt_link = cond_inputs.get("prompt")
    if not (isinstance(prompt_link, list) and prompt_link and str(prompt_link[0]) in graph):
        raise ValueError("默认工作流缺少显式提示词节点")
    prompt_node = str(prompt_link[0])
    prompt_field = next((f for f in ("value", "text", "prompt")
                         if f in (graph[prompt_node].get("inputs") or {})), None)
    if not prompt_field:
        raise ValueError("默认工作流提示词节点没有可映射字段")
    images = [k for k in reachable if graph[k].get("class_type") == "LoadImage"]
    if len(images) != 1:
        raise ValueError(f"默认工作流应有一个基线 LoadImage，实际 {images}")
    image_id = images[0]
    noise = [k for k in reachable if graph[k].get("class_type") == "RandomNoise"]
    noise_id = noise[0] if noise else None
    resolutions = [k for k in reachable if graph[k].get("class_type") == "ResolutionSelector"]
    res_id = resolutions[0] if resolutions else None
    seconds_id = None
    length_link = cond_inputs.get("length")
    if isinstance(length_link, list) and length_link and str(length_link[0]) in graph:
        for value in (graph[str(length_link[0])].get("inputs") or {}).values():
            if isinstance(value, list) and value and str(value[0]) in graph \
                    and graph[str(value[0])].get("class_type") == "PrimitiveFloat":
                seconds_id = str(value[0])
                break
    if seconds_id is None:
        floats = [k for k in _graph_upstream(graph, cond_id)
                  if graph[k].get("class_type") == "PrimitiveFloat"]
        seconds_id = floats[0] if floats else None
    save_id, create_id, audio_id = _alloc_node_ids(graph, ("92", "130", "155"))
    fps = int(pkg.get("fps") or 24)
    graph[create_id] = {"class_type": "CreateVideo", "inputs": {
        "images": [str(images_src[0]), images_src[1]], "audio": [audio_id, 0], "fps": fps,
        "bit_depth": 8, "color_space": "sRGB", "chroma_subsampling": "auto", "codec": "none"}}
    graph[save_id] = {"class_type": "SaveVideo", "inputs": {
        "video": [create_id, 0], "filename_prefix": "video/MiniMax_H3",
        "format": "auto", "codec": "auto", "format.codec": "auto"}}
    graph[audio_id] = {"class_type": "LoadAudio", "inputs": {"audio": ""}}
    cond_inputs["ref_audios.ref_audio_0"] = [audio_id, 0]
    # H3 Ref2VA 的 ref_videos 是 autogrow 可选输入：UI 底稿里 VHS_LoadVideo#154
    # 处于 bypass，导出成 API 时整条链会被裁掉。动作迁移/翻拍必吃参考视频，
    # 这里按模板显式补回 ref_videos.ref_video_0 + VHS_LoadVideo，避免运行期才报缺槽。
    motion_video_id = None
    if template == "motion_transfer":
        motion_video_id = _alloc_node_ids(graph, ("154",))[0]
        graph[motion_video_id] = {"class_type": "VHS_LoadVideo", "inputs": {
            "video": "", "force_rate": fps, "custom_width": 448, "custom_height": 800,
            "frame_load_cap": 0, "skip_first_frames": 0, "select_every_nth": 1,
            "format": "None"}}
        cond_inputs["ref_videos.ref_video_0"] = [motion_video_id, 0]
    graph[prompt_node].setdefault("inputs", {})[prompt_field] = ""
    graph[image_id].setdefault("inputs", {})["image"] = ""
    if noise_id:
        graph[noise_id].setdefault("inputs", {})["noise_seed"] = int(pkg.get("default_seed") or 336)
    if seconds_id:
        target = (pkg.get("segment_seconds") or {}).get("target") or 12.5
        graph[seconds_id].setdefault("inputs", {})["value"] = float(target)
    output_defaults = pkg.get("output") if isinstance(pkg.get("output"), dict) else {}
    if res_id:
        res_inputs = graph[res_id].setdefault("inputs", {})
        if output_defaults.get("aspect_ratio"):
            res_inputs["aspect_ratio"] = output_defaults["aspect_ratio"]
        if output_defaults.get("megapixels") is not None:
            res_inputs["megapixels"] = output_defaults["megapixels"]
    keep = _graph_upstream(graph, save_id)
    graph = {k: graph[k] for k in sorted(
        (k for k in graph if k in keep),
        key=lambda k: (0, int(k)) if str(k).isdigit() else (1, str(k)))}
    video_map: dict = {
        "prompt": {"node": prompt_node, "field": prompt_field},
        "image_input": {"node": image_id, "field": "image"},
        "audio_input": {"node": audio_id, "field": "audio"},
        "video_output": {"node": save_id},
    }
    if motion_video_id:
        video_map["video_input"] = {"node": motion_video_id, "field": "video"}
    if noise_id:
        video_map["seed"] = {"node": noise_id, "field": "noise_seed"}
    if seconds_id:
        video_map["seconds"] = {"node": seconds_id, "field": "value"}
    if res_id:
        video_map["aspect_ratio"] = {"node": res_id, "field": "aspect_ratio"}
        video_map["megapixels"] = {"node": res_id, "field": "megapixels"}
    return graph, video_map


def _comfy_models_root(pkg: dict) -> tuple[Path | None, bool]:
    """选本机装了默认 H3 主模型的那个 models 目录，避免把空目录写进 extra_model_paths.yaml。"""
    required = next((str(m.get("file") or "")
                     for m in (pkg.get("cf_video") or {}).get("models") or []
                     if isinstance(m, dict) and m.get("role") == "unet"), "")
    candidates: list[Path] = []
    for key in ("COMFYUI_MODELS_DIR", "COMFYUI_MODELS", "H3_CF_MODELS"):
        if os.environ.get(key):
            candidates.append(Path(os.environ[key]).expanduser())
    fallback = None

    def check(cand: Path):
        nonlocal fallback
        models = cand if cand.name.lower() == "models" else cand / "models"
        if not models.is_dir():
            return None
        if fallback is None:
            fallback = models
        if required and any((models / sub / required).is_file()
                            for sub in ("diffusion_models", "unet")):
            return models, True
        return None
    for cand in candidates:
        hit = check(cand)
        if hit:
            return hit
    try:
        import engine_scan
        for raw in engine_scan._comfy_candidates():
            hit = check(Path(raw))
            if hit:
                return hit
    except Exception:
        pass
    return fallback, False


def _write_extra_model_paths(root: Path, pkg: dict) -> dict:
    src = REPO / "templates" / "extra_model_paths.yaml"
    text = src.read_text(encoding="utf-8")
    models, matched = _comfy_models_root(pkg)
    if models is not None:
        text = re.sub(r"(?m)^  base_path:.*$", f"  base_path: {models.as_posix()}", text, count=1)
    (root / "extra_model_paths.yaml").write_text(text, encoding="utf-8")
    return {"path": "extra_model_paths.yaml", "models_root": str(models) if models else None,
            "default_model_found": matched, "placeholder": not matched}


def create_project(directory, *, template, name, scope, engine, report, base_dir=None,
                   force=False, no_register=False, accept_route=False, episodes=None,
                   workflow=None):
    """新建工程骨架：建必需目录、写最小配置与 manifest、登记；共享脚本不复制进工程。

    workflow：用户自带的 ComfyUI API 工作流文件；给出即按 comfyui 建项并写
    用户显式锁，与 --engine tela 冲突时失败（不靠事后提醒纠偏）。
    """
    template = str(template or "dance")
    if episodes is not None and (template != "drama" or type(episodes) is not int or episodes < 1):
        print("FAIL --episodes 仅用于短剧，集数须为正整数", file=sys.stderr)
        return 2
    if template not in TEMPLATES:
        print(f"FAIL 未知模板 {template!r}（可选：{' / '.join(TEMPLATES)}）", file=sys.stderr)
        return 2
    name = (name or "").strip()
    if directory:
        root = Path(directory).expanduser()
        if not root.is_absolute():
            root = Path.cwd() / root
        root = root.resolve()
        name = name or root.name
    else:
        if not name:
            print("FAIL 需要 --name（或在 --dir 里给出目录）", file=sys.stderr)
            return 2
        base = Path(base_dir).expanduser() if base_dir else projects_home()
        root = (base / name).resolve()
    if root.exists() and any(root.iterdir()) and not force:
        print(f"FAIL 目录非空：{root}\n  换一个目录，或确认后用 --force", file=sys.stderr)
        return 2

    if (root / "project.manifest.json").exists() or (root / "project.json").exists():
        print(f"FAIL 已有工程：{root}；create 只用于新工程", file=sys.stderr)
        return 2
    # --force allows preexisting input files, not overwriting a partial scaffold.
    reserved = ["project.manifest.json", "project.json", "task/build-config.json"]
    for rel in reserved:
        dst = root / rel
        if dst.exists() or dst.is_symlink():
            print(f"FAIL 工程预留文件已存在：{dst}；保留原文件，先核对或换目录", file=sys.stderr)
            return 2
    workflow_file = None
    if workflow:
        wf = Path(str(workflow)).expanduser()
        if not wf.is_absolute():
            wf = Path.cwd() / wf
        wf = wf.resolve()
        if not wf.is_file():
            print(f"FAIL --workflow 文件不存在：{wf}", file=sys.stderr)
            return 2
        try:
            wf_graph = json.loads(wf.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            print(f"FAIL --workflow 不是合法 JSON：{exc}", file=sys.stderr)
            return 2
        if not isinstance(wf_graph, dict) or not wf_graph:
            print("FAIL --workflow 需要 ComfyUI API 工作流（节点 id → 节点的 JSON 对象）", file=sys.stderr)
            return 2
        workflow_file = wf
    scope = scope
    requested_engine = str(engine or "auto").lower()
    accept_route = bool(accept_route)
    if accept_route and workflow_file is not None:
        print("FAIL --accept-route 只用于既未指定引擎也未自带工作流时接受能力路由；"
              "自带工作流按 comfyui 直接锁定", file=sys.stderr)
        return 2
    # Design/prompts do not require installed runtime or an environment probe.
    if scope in ("design_only", "prompts") and not accept_route:
        if workflow_file is not None and requested_engine == "tela":
            print("FAIL 自带 ComfyUI 工作流不能按 Tela 建项；去掉 --engine tela 或改用 --engine comfyui",
                  file=sys.stderr)
            return 2
        explicit = requested_engine in ("comfyui", "tela")
        named = "comfyui" if workflow_file is not None else (requested_engine if explicit else None)
        route = {"schema": "engine-route/v1", "engine": named,
                 "source": ("user_workflow" if workflow_file is not None else "explicit") if named
                 else "deferred_by_scope",
                 "reasons": (["用户自带 ComfyUI 工作流，按 comfyui 建项并锁定"]
                             if workflow_file is not None else ["仅创作交付，不探测本机运行环境"]),
                 "warnings": [], "gates": {}, "tela_ready": None, "ask_user": False}
    else:
        route = _route_engine_for_new_project(template, requested_engine, workflow=workflow_file)
    if accept_route:
        if requested_engine != "auto":
            print("FAIL --accept-route 只能与 --engine auto 一起用；"
                  "显式指定引擎请直接用 --engine comfyui|tela", file=sys.stderr)
            return 2
        if not route.get("engine"):
            print(f"FAIL 能力路由没有可用引擎，无法锁定：{route.get('error') or '能力门未过'}",
                  file=sys.stderr)
            report({"path": str(root), "ok": False, "route": route},
                 ["FAIL 能力路由不可用，未创建工程"])
            return 2
        route = dict(route)
        route["source"] = "capability_route_accepted"
        route["reasons"] = ["能力门路由已由用户授权锁定"] + list(route.get("reasons") or [])
    if not route.get("engine") and requested_engine in ("comfyui", "tela"):
        print(f"FAIL 无法按显式 {requested_engine} 建工程：{route.get('error') or '能力门未过'}",
              file=sys.stderr)
        report({"path": str(root), "ok": False, "route": route},
             [f"FAIL 引擎 {requested_engine} 不可用，未创建工程"])
        return 2

    created: list[str] = []
    for d in ("task", "prompts"):
        (root / d).mkdir(parents=True, exist_ok=True)
        created.append(d + "/")

    prompt_file = "prompts/job{nn}.md" if template == "drama" else "prompts/seg{nn}.md"
    scenes = ({"from": "director_plan", "file": "task/drama/drama-plan.json",
               "prompt_file": prompt_file}
              if template == "drama" else
              {"from": "segment_plan", "file": "task/segment-plan.json",
               "prompt_file": prompt_file})
    # 新工程默认引擎 = Capability-aware Tela-first：能力门全过写 tela，否则写 comfyui，
    # 两者都不可用则不擅自决定（留空，由下一步检查要求用户拍板）。判定结果连同理由
    # 一起写进配置，后续构建与 Runner 都读同一个已经写死的值。
    cfg = {
        "schema": "build-config/v1",
        "name": name,
        "mode": template,
        "workflows": [],
        "scenes": scenes,
    }
    # 包默认值必须真的落进工程；否则 project create 不写 output，构建会静默继承
    # Tela 模板的 832x480 横屏。这里只填 aspect/megapixels，来源明确标 package_default。
    pkg = read_json(REPO / "config" / "project-defaults.json", {}) or {}
    pkg_output = {k: pkg[k] for k in ("aspect_ratio", "megapixels") if pkg.get(k) is not None}
    if pkg_output:
        pkg_output["sources"] = {k: "package_default" for k in pkg_output}
        cfg["output"] = pkg_output
    if route.get("engine"):
        cfg["engine"] = route["engine"]
        cap = engine_lock.capability_snapshot(route["engine"])
        cfg["engine_selected_by"] = str(route.get("source") or "user")
        cfg["engine_lock"] = engine_lock.build_lock(
            route["engine"], selected_by=str(route.get("source") or "user"),
            reason="；".join(route.get("reasons") or []) or "engine confirmed at project creation",
            capability=cap)
    cfg["engine_route"] = {k: route.get(k) for k in
                           ("schema", "engine", "source", "reasons", "warnings",
                            "gates", "tela_ready", "ask_user")}
    comfy_setup = None
    if cfg.get("engine") == "comfyui":
        if workflow_file is not None:
            # 用户自带工作流：原样收进工程，节点映射留给工作流分析，不套包内默认图。
            write_json_atomic(root / "workflow.api.json",
                              json.loads(workflow_file.read_text(encoding="utf-8-sig")))
            created.append("workflow.api.json")
            cfg["workflows"] = [{"file": "workflow.api.json", "source": "user_input"}]
            cfg["video_workflow"] = "workflow.api.json"
            model_paths = _write_extra_model_paths(root, pkg)
            created.append("extra_model_paths.yaml")
            comfy_setup = {"workflow": "workflow.api.json", "video_map": None,
                           "user_supplied": True, "extra_model_paths": model_paths}
        else:
            try:
                graph, video_map = _default_comfy_workflow(template, pkg)
            except (ValueError, OSError, KeyError, TypeError) as exc:
                print(f"FAIL 无法生成 ComfyUI 默认工作流：{exc}", file=sys.stderr)
                return 2
            write_json_atomic(root / "workflow.api.json", graph)
            created.append("workflow.api.json")
            cfg["workflows"] = [{"file": "workflow.api.json",
                                 "expect_output": video_map["video_output"]["node"]}]
            cfg["video_workflow"] = "workflow.api.json"
            cfg["video_map"] = video_map
            model_paths = _write_extra_model_paths(root, pkg)
            created.append("extra_model_paths.yaml")
            comfy_setup = {"workflow": "workflow.api.json", "video_map": video_map,
                           "extra_model_paths": model_paths}
    write_json_atomic(root / "task" / "build-config.json", cfg)
    created.append("task/build-config.json")

    # 工程骨架：启动器、project show / add / engine confirm、备份都先认 project.json。
    # 旧实现只写 build-config，新工程在第一次 build 前根本没有 project.json，
    # 一键启动会报“不是工程目录”。这里写最小 project/v1，后续 build 仍会覆盖为
    # 完整编译结果；已有 project.json 的工程不覆盖。
    project_path = root / "project.json"
    if not project_path.is_file():
        skeleton = {
            "schema": "project/v1",
            "name": name,
            "mode": template,
            "engine": cfg.get("engine"),
            "engine_policy": {"preference": cfg.get("engine")} if cfg.get("engine") else {},
            "engine_route": cfg.get("engine_route") or {},
            "workflows": copy.deepcopy(cfg.get("workflows") or []),
            "video_workflow": cfg.get("video_workflow"),
            "video_map": copy.deepcopy(cfg.get("video_map") or {}),
            "scenes": [],
            "output": cfg.get("output") or {},
        }
        if isinstance(cfg.get("engine_lock"), dict):
            engine_lock.attach_to_project(skeleton, cfg["engine_lock"])
        write_json_atomic(project_path, skeleton)
        created.append("project.json")

    # 统一工作区生命周期：project create 也建立 project.manifest.json（不再只由
    # project_workspace.py init 建）。已有 manifest 的旧工程不覆盖，保留其输入登记
    # 与用户确认记录；新工程从 initialized 起步，由后续阶段推进 status。
    manifest_path = root / "project.manifest.json"
    if not manifest_path.is_file():
        stamp = now()
        project_id = root.name
        if not re.fullmatch(r"[0-9]{8}_(dance|drama|motion_transfer|galgame|image_only)_[a-z0-9_]+_v[0-9]{2}",
                            project_id):
            slug = re.sub(r"[^a-z0-9_]+", "_", root.name.lower()).strip("_") or "project"
            project_id = f"{datetime.now().strftime('%Y%m%d')}_{template}_{slug}_v01"
        write_json_atomic(manifest_path, {
            "manifest_version": 1,
            **({"series": {"episode_count": episodes}} if episodes else {}),
            "delivery_scope": scope,
            "project_id": project_id,
            "display_name": name,
            "mode": template,
            "created_at": stamp,
            "updated_at": stamp,
            "project_root": ".",
            "status": "initialized",
            "source_inputs": ([{"kind": "comfyui_workflow", "file": "workflow.api.json",
                                "origin": "user_supplied", "readonly": True}]
                              if workflow_file is not None else []),
            "artifacts": [],
            "current_stage": "P0",
            "last_run_id": None,
            "parent_project_id": None,
            "user_confirmations": [],
        })
        created.append("project.manifest.json")

    entry = None
    if not no_register:
        entry = register_project(root)
    next_lines = [
        f"已新建工程: {root}",
        f"  模板 {template}｜引擎 {cfg.get('engine') or '待指定'}"
        f"（{route.get('source')}）｜登记 {'是' if entry else '否'}",
    ]
    if scope in ("build", "generate") and engine_lock.lock_status(cfg.get("engine_lock")) not in ("CONFIRMED", "READY"):
        next_lines.append("  [WARN] 正式构建/生成前须确认引擎锁")
    if comfy_setup and comfy_setup["extra_model_paths"].get("placeholder"):
        next_lines.append("  [WARN] 未找到装有默认 H3 模型的 ComfyUI models 目录；"
                          "extra_model_paths.yaml 仍是占位路径，预检会阻断")
    if workflow_file is not None:
        next_lines.append("  自带工作流已收为 workflow.api.json；先用 workflow 分析得到节点映射，写入 "
                          "video_map 后再构建")
    next_lines.append(f'  下一步：python scripts/h3av.py task next "{root}" --json')
    payload = {"project": entry or {"path": str(root), "name": name},
               "path": str(root), "created": created, "delivery_scope": scope,
               "engine_lock_status": engine_lock.lock_status(cfg.get("engine_lock"))}
    if comfy_setup:
        payload["comfy_setup"] = comfy_setup
    report(payload, next_lines)
    return 0


def cmd_project_prepare(args) -> int:
    root = project_path(args.dir)
    if not root.is_dir():
        print(f"FAIL 目录不存在: {root}", file=sys.stderr)
        return 2
    result = project_prepare(root, plan=args.plan, segments=getattr(args, "segments", None),
                             from_seg=getattr(args, "from_seg", None), to_seg=getattr(args, "to_seg", None))
    status = result["status"]
    steps, auto_repairs, issues = result["steps"], result["auto_repairs"], result["issues"]
    lines = [f"工程准备状态：{status}"]
    for s in steps:
        lines.append(f"  [{s['step']}] {s['status']} (exit={s.get('code')})")
    for r in auto_repairs:
        lines.append(f"  AUTO_REPAIRED {r.get('kind')}: {r.get('from')} → {r.get('to')}")
    for i in issues[:8]:
        lines.append(f"  - [{i.get('code')}] {i.get('reason')}")
    emit(args, result, lines)
    return 0 if status == "READY" else 3


def project_prepare(root, *, plan=False, segments=None, from_seg=None, to_seg=None):
    """Prepare a project without launching an engine or authorizing review."""
    import capability_engine
    import gate
    root = Path(root).resolve()
    import asset_resolver
    import project_backup
    apply = not plan
    steps: list[dict] = []
    auto_repairs: list[dict] = []
    issues: list[dict] = []
    result = {"schema": "h3av-project-prepare/v1", "project": str(root),
              "status": "READY", "applied": apply, "steps": steps,
              "auto_repairs": auto_repairs, "issues": issues,
              "next_action": "READY"}

    def finish(status: str, next_action: str) -> dict:
        result["status"] = status
        result["next_action"] = next_action
        return result

    # 2) 资产路径大小写与 manifest/reference-map 冲突检查；可证明等价的大小写修正自动落盘。
    asset_plan = asset_resolver.canonicalize_project_paths(root, apply=False, include_design=False)
    repairs = asset_plan.get("repairs") or []
    assets_applied = False
    if apply and repairs and not asset_plan.get("conflicts"):
        txn = "prepare-" + __import__("time").strftime("%Y%m%d-%H%M%S")
        for rel in ("assets/manifest.json",):
            p = root / rel
            if p.is_file():
                try:
                    project_backup.backup_file(root, p, txn)
                except OSError:
                    pass
        applied_assets = asset_resolver.canonicalize_project_paths(root, apply=True, include_design=False)
        assets_applied = applied_assets["applied"]
        repairs = applied_assets.get("repairs") or []
        asset_plan["conflicts"] = applied_assets.get("conflicts") or asset_plan.get("conflicts") or []
    for r in repairs:
        r2 = dict(r)
        r2["kind"] = "asset_path_case"
        r2.setdefault("semantic_changed", False)
        auto_repairs.append(r2)
    steps.append({"step": "canonicalize_assets", "status": "repaired" if assets_applied else "planned" if repairs else "clean",
                  "repairs": len(repairs), "conflicts": asset_plan.get("conflicts") or []})
    for conflict in asset_plan.get("conflicts") or []:
        issues.append({"code": conflict.get("code") or "E_ASSET_SOURCE_CONFLICT",
                       "reason": conflict.get("detail"), "action": "修正 manifest / reference-map 冲突后重试"})

    if not apply:
        result["planned"] = {"asset_repairs": repairs}
        return finish("SYSTEM_BLOCKED" if issues else "USER_DECISION_REQUIRED",
                      "SYSTEM_BLOCKED" if issues else "USER_DECISION_REQUIRED")
    if issues:
        return finish("SYSTEM_BLOCKED", "SYSTEM_BLOCKED")

    def record(step, doc):
        ok = doc["status"] == "PASS"
        steps.append({"step": step, "status": "ok" if ok else "blocked",
                      "code": 0 if ok else doc.get("exit_code", 3 if doc["status"] == "NOT_RUN" else 1),
                      "detail": json.dumps(doc, ensure_ascii=False)[-2000:]})
        return ok

    cap = capability_engine.sync(root)
    if not record("capability_sync", cap):
        needs_decision = bool(cap.get("next"))
        status = "USER_DECISION_REQUIRED" if needs_decision else "SYSTEM_BLOCKED"
        issues.append({"code": "E_CAPABILITY_DECISION_REQUIRED" if needs_decision else "E_CAPABILITY_SYNC_FAILED",
                       "reason": str(cap.get("issues") or cap.get("root_causes"))[:600],
                       "action": cap.get("next") or "查看 capability sync 输出"})
        return finish(status, status)

    route = gate.gate_detect_route(root)[0]

    def blocked(doc, fallback):
        issues.extend(doc.get("issues") or [{"code": fallback, "reason": str(doc.get("hints") or doc["status"]),
                                             "action": "按诊断修复后重试"}])
        codes = {i["code"] for i in issues}
        if codes & {"E_CAPABILITY_DECISION_BLOCKED", "E_DELIVERY_SCOPE_BLOCKED", "E_ENGINE_LOCK_REQUIRED"}:
            status = "USER_DECISION_REQUIRED"
        else:
            status = "SYSTEM_BLOCKED"
        return finish(status, status)

    build = gate.build_project(root, route=route, timeout=420)
    if not record("build", build):
        return blocked(build, "E_BUILD_FAILED")
    extra = []
    for flag, value in (("--segments", segments), ("--from-seg", from_seg), ("--to-seg", to_seg)):
        if value:
            extra.extend([flag, str(value)])
    pre = gate.run_project(root, route=route, extra=extra, preflight_only=True, timeout=420)
    if not record("preflight_dry_compile", pre):
        return blocked(pre, "E_PREFLIGHT_BLOCKED")
    result["preflight"] = pre
    return finish("READY", "READY")


def cmd_project_run(args) -> int:
    """无人值守跑一个工程：默认「构建 + 生成」，供 AI / 脚本直接调用。

    退出码即结论：0 全过；非 0 表示构建或生成失败（不吞错、不交互）。

    引擎许可在这里也要拦一次：`project run` 是 SKILL.md 里对外的正式执行入口，
    后台任务最终都落到这条路径。只在 h3av build/run 上加守卫，
    等于给 project run 留了后门。
    """
    root = project_path(args.dir)
    if not root.is_dir():
        print(f"FAIL 目录不存在: {root}", file=sys.stderr)
        return 2
    import reading_receipt as reading
    try:
        required = reading.execution_scope(build_only=args.build_only, generate_only=args.generate_only,
                                           dry_run=args.dry_run, build_args=args.build_arg)
        reading.require_scope(root, required)
    except ValueError as exc:
        emit(args, {"path": str(root), "ok": False, "code": "E_DELIVERY_SCOPE_BLOCKED",
                    "reason": str(exc)}, [f"BLOCKED E_DELIVERY_SCOPE_BLOCKED: {exc}"])
        return 3
    import engine_retire_gate  # 延迟导入：保持 tools 目录可独立运行
    permit = engine_retire_gate.enforce(root)
    if not permit["allowed"]:
        print(f"BLOCKED {permit['code']}（引擎 {permit['engine']}）：{permit['reason']}",
              file=sys.stderr)
        if permit.get("action"):
            print(f"  → {permit['action']}", file=sys.stderr)
        emit(args, {"path": str(root), "ok": False, "blocked": permit},
             [f"BLOCKED {permit['code']}（{permit['stage']} / {permit['engine']}）"])
        return 3
    entry = runtime_paths.py_cmd(REPO / "scripts/h3av.py", cwd=root)
    common = ["--project", str(root)]
    dry_run = args.dry_run or "--dry-run" in (args.build_arg or [])
    plan = []
    if not args.generate_only:
        build_args = list(args.build_arg or [])
        if args.dry_run:
            build_args.append("--dry-run")
        plan.append(("build", entry + ["build", *common, "--", *build_args]))
    if args.generate_only and dry_run:
        plan.append(("preflight", entry + ["run", *common, "--preflight-only",
                                           "--", *(args.run_arg or [])]))
    elif not args.build_only and not dry_run:
        generate_cmd = ["run", *common]
        if getattr(args, "detach", False):
            generate_cmd.append("--detach")
        elif getattr(args, "wait", False):
            generate_cmd.append("--wait")
        generate_cmd += ["--", *(args.run_arg or [])]
        plan.append(("generate", entry + generate_cmd))

    print("执行路径 " + " → ".join(label for label, _ in plan)
          + ("（试跑，到此结束）" if dry_run else ""), flush=True)
    results = []
    for label, cmd in plan:
        print(f"[{label}] {' '.join(cmd)}", flush=True)
        proc = subprocess.run(cmd, cwd=str(root), text=True, encoding="utf-8",
                              errors="replace")
        results.append({"step": label, "code": proc.returncode})
        if proc.returncode != 0:
            emit(args, {"path": str(root), "ok": False, "steps": results},
                 [f"FAIL {label} 退出码 {proc.returncode}（工程 {root}）"])
            return proc.returncode
    report = {"path": str(root), "ok": True, "steps": results}
    if any(step == "generate" for step, _ in plan):
        report.update(delivery_verified=False, next_action="task advance",
                      next_command=["task", "advance", str(root), "--json"])
        message = f"生成命令已返回，尚未确认交付。请执行 task advance 核对运行与成片审核：{root}"
    else:
        message = f"OK 构建或预检结束：{root}"
    emit(args, report, [message])
    return 0


def cmd_project_add(args) -> int:
    path = project_path(args.dir)
    if not path.is_dir():
        print(f"FAIL 目录不存在: {path}", file=sys.stderr)
        return 2
    entry = register_project(path)
    emit(args, {"project": entry},
         [f"已登记: {path}", f"  名称 {entry['name']}｜引擎 {entry['engine']}｜段 {entry['scenes']}"])
    return 0


def cmd_project_remove(args) -> int:
    path = project_path(args.dir)
    reg = registry_load()
    rows = reg.get("projects") or []
    keep = [i for i in rows if Path(i.get("path") or "").resolve() != path]
    if len(keep) == len(rows):
        print(f"FAIL 登记里没有这个工程: {path}", file=sys.stderr)
        return 2
    reg["projects"] = keep
    registry_save(reg)
    emit(args, {"removed": str(path)}, [f"已从登记里去掉（工程文件未动）: {path}"])
    return 0


def cmd_project_playback(args) -> int:
    """成片预览：调用 tools/playback_manager.py（CLI 是唯一执行入口，UI 不拼命令）。"""
    pm = load_sibling("playback_manager")
    if args.playback_cmd == "timeline":
        doc = pm.build_timeline(project_path(args.dir), write=args.write)
    elif args.playback_cmd == "capability":
        doc = pm.capability()
    elif args.playback_cmd == "open":
        doc = pm.open_preview(project_path(args.dir), args.file)
    else:
        doc = pm.control(args.action, args.arg)
    print(json.dumps(doc, ensure_ascii=False))
    return 0 if doc.get("ok") else 1


def cmd_project_resolution(args) -> int:
    """读构建期写下的 reference-resolution.json（只读产物，不重新解析参考）。"""
    path = project_path(args.dir)
    doc = read_json(path / "reference-resolution.json", None)
    if not isinstance(doc, dict):
        print(f"FAIL 这个工程还没构建出 reference-resolution.json：{path}", file=sys.stderr)
        return 2
    segs = doc.get("segments") or {}
    lines = [f"参考解析（{doc.get('engine')}）· {len(segs)} 段"
             f"· 槽位上限 {doc.get('slot_limit') or '不限'}"
             f"· 旧参考说明开关 {'开' if (doc.get('reference_assist') or {}).get('enabled') else '关'}（兼容字段，不注入正文）"]
    for sid, body in segs.items():
        take = body.get("shot_execution") or {}
        lines.append(f"  {sid}｜继承链 {'→'.join(body.get('inherit_chain') or []) or '（独立）'}"
                     f"｜镜头 {take.get('mode') or 'normal'}"
                     f"{'（旧产物曾注入，请复核正文）' if take.get('injected') else '（导演正文）'}")
        for ref in body.get("references") or []:
            src = ref.get("inherited_from") or "本段"
            crop = ref.get("crop")
            tail = f"｜裁剪 {crop['width']}×{crop['height']}@{crop['left']},{crop['top']}" if crop else ""
            lines.append(f"    {ref.get('picture_label')} {ref.get('file')}"
                         f"｜{ref.get('role')}｜槽 {ref.get('input_slot')}｜来源 {src}{tail}")
    emit(args, doc, lines)
    return 0


def cmd_project_show(args) -> int:
    path = project_path(args.dir)
    if not (path / "project.json").is_file():
        print(f"FAIL 不是工程目录（没有 project.json）：{path}", file=sys.stderr)
        return 2
    state = project_state(path)
    project = read_json(path / "project.json", {}) or {}
    state["project"] = {
        "engine": project.get("engine"),
        "engine_policy": project.get("engine_policy"),
        "continuity_capabilities": project.get("continuity_capabilities"),
        "parameter_snapshot": project.get("parameter_snapshot"),
    }
    lines = [
        f"工程 {state['name']}｜{path}",
        f"  引擎 {state['engine'] or '-'}｜段 {state['scenes']}｜"
        f"产物 {len(state['segments'])} 段｜run {len(state['runs'])} 个",
        f"  参数快照 {'有' if state['has_parameter_snapshot'] else '无'}"
        f"｜参数目录 {'有' if state['has_parameter_catalog'] else '无'}"
        f"｜模型清单 {'有' if state['has_model_catalog'] else '无'}",
    ]
    if state["runs"]:
        lines.append("  run：" + "、".join(state["runs"]))
    out = state.get("output") or {}
    if out:
        ar = out.get("aspect_ratio") or "-"
        mp = out.get("megapixels")
        wh = f"{out.get('width')}×{out.get('height')}" if out.get("width") and out.get("height") else ""
        src = state.get("output_sources") or {}
        src_text = "、".join(f"{k}={v}" for k, v in src.items()) or "-"
        lines.append(f"  输出 {ar}｜{mp if mp is not None else '-'}MP"
                     f"{('｜' + wh) if wh else ''}｜来源 {src_text}")
        for w in state.get("output_warnings") or []:
            lines.append(f"  ! {w}")
    eff = state.get("effective_output") or {}
    if eff:
        ar = eff.get("aspect_ratio") or "-"
        mp = eff.get("megapixels")
        wh = f"{eff.get('width')}×{eff.get('height')}" if eff.get("width") and eff.get("height") else ""
        src = eff.get("sources") or {}
        src_text = "、".join(f"{k}={v}" for k, v in src.items()) or "-"
        lines.append(f"  上次运行生效 {ar}｜{mp if mp is not None else '-'}MP"
                     f"{('｜' + wh) if wh else ''}｜来源 {src_text}")
        if (out.get("megapixels") != eff.get("megapixels")
                or (out.get("width"), out.get("height")) != (eff.get("width"), eff.get("height"))):
            lines.append("  ! 工程声明与上次运行不同：以上次运行为准；"
                         "要改工程声明请显式重写 project.json.output")
    emit(args, state, lines)
    return 0


# ---------------------------------------------------------------- 配置读写


def config_path(project: Path, args) -> Path:
    rel = getattr(args, "config", None) or "task/build-config.json"
    return project / rel


def load_config(project: Path, args) -> tuple[Path, dict]:
    path = config_path(project, args)
    cfg = read_json(path)
    if not isinstance(cfg, dict):
        raise FileNotFoundError(f"读不到工程配置: {path}")
    return path, cfg


def project_engine(project: Path, cfg: dict, args) -> str:
    if getattr(args, "engine", None):
        return str(args.engine)
    project_json = read_json(project / "project.json", {}) or {}
    if project_json.get("engine"):
        return str(project_json["engine"])
    if cfg.get("engine"):
        return str(cfg["engine"])
    return "comfyui"


def project_graph(project: Path, cfg: dict, job_id=None) -> dict:
    """工程的视频工作流（真实文件）：读不到就返回空 dict。"""
    from describe_generation import default_config
    project_json = read_json(project / default_config(project), {}) or {}
    scene = next((sc for sc in project_json.get("scenes", []) if job_id and sc.get("id") == job_id), {})
    name = scene.get("video_workflow") or project_json.get("video_workflow") or cfg.get("video_workflow")
    if not name:
        return {}
    doc = read_json(project / name, None)
    return doc if isinstance(doc, dict) else {}


def resolve_ledger(project: Path, cfg: dict, engine: str, *, job_id=None, run_id=None):
    """按四层解析出本次生效参数（参数账本是唯一权威）。"""
    led = load_sibling("parameter_ledger")
    ledger = cfg.get("parameters")
    if not isinstance(ledger, dict):
        ledger = {"schema_version": "parameter-ledger/v1"}
    graph = project_graph(project, cfg, job_id)
    resolved = led.resolve(ledger, engine, job_id=job_id, run_id=run_id, graph=graph)
    issues = led.verify(resolved, graph, engine)
    return led, resolved, issues


def catalog_for(project: Path, cfg: dict, engine: str, *, selected_graph=None) -> dict:
    """工程的参数目录：有 parameter-catalog.json 就用它，否则现算一份。

    工程策略控制项（reference_assist / shot_execution）的当前值来自配置本身，
    不来自工作流节点——它们不是引擎参数。
    """
    doc = read_json(project / "parameter-catalog.json", None)
    if (selected_graph is None and isinstance(doc, dict) and doc.get("parameters")
            and doc.get("engine", engine) == engine):
        cat = doc
        # 模型清单只作推荐：磁盘上新增的自定义模型不能因旧目录缓存而被判未安装。
        try:
            pc = load_sibling("parameter_catalog")
            mc = load_sibling("model_catalog")
            models = mc.build_catalog(engines=(engine,), project_dir=project)
            graph = project_graph(project, cfg)
            template_inputs = {}
            if engine == "tela" and graph:
                node = next(iter(graph.values()))
                template_inputs = node.get("inputs") or {}
            fresh = pc.build_parameter_catalog(
                models, engine=engine, template_inputs=template_inputs,
                graph=graph if engine != "tela" else None,
                definitions=(cfg.get("parameters") or {}).get("definitions"))
            fresh_options = {e.get("parameter_id"): e.get("options")
                             for e in fresh.get("parameters") or []
                             if e.get("parameter_id") is not None and e.get("options") is not None}
            for e in cat.get("parameters") or []:
                pid = e.get("parameter_id")
                if pid in fresh_options:
                    e["options"] = fresh_options[pid]
            if isinstance(fresh.get("model"), dict):
                cat["model"] = fresh["model"]
        except Exception:
            pass  # 刷新失败不破坏旧目录：参数校验仍会按已有目录与真实路径判断
    else:
        pc = load_sibling("parameter_catalog")
        mc = load_sibling("model_catalog")
        models = mc.build_catalog(engines=(engine,), project_dir=project)
        graph = project_graph(project, cfg) if selected_graph is None else selected_graph
        template_inputs = {}
        if engine == "tela" and graph:
            node = next(iter(graph.values()))
            template_inputs = node.get("inputs") or {}
        definitions = (cfg.get("parameters") or {}).get("definitions")
        cat = pc.build_parameter_catalog(models, engine=engine,
                                         template_inputs=template_inputs,
                                         graph=graph if engine != "tela" else None,
                                         definitions=definitions)
    for c in cat.get("project_controls") or []:
        value, source = control_value(cfg, c.get("control_id"))
        c["value"], c["source"] = value, source
    return cat


def known_parameter(catalog: dict, pid: str) -> bool:
    """参数 id 在目录里吗。

    两种 id 都认：目录自己的 id（cf.node.167.steps）与账本里用的 id
    （sampler.steps，目录条目上有 ledger_id 时才认）；工程策略控制项
    （reference_assist.enabled / shot_execution.mode）也算目录内的合法 id。
    """
    for e in catalog.get("parameters") or []:
        if e.get("parameter_id") == pid:
            return True
        if e.get("ledger_id") == pid:
            return True
    for c in catalog.get("project_controls") or []:
        if c.get("control_id") == pid:
            return True
    stem = pid.split(".", 1)[1].rsplit(".", 1)[0] if pid.startswith("lora.") else None
    if stem:
        pool = catalog.get("loras") or []
        if not pool:
            return True          # 本机没探到 LoRA 目录 → 无法核对，放行（写的时候再问文件名）
        return any(l.get("parameter_id") == f"lora.{stem}" for l in pool)
    return False


def control_of(catalog: dict, pid: str) -> dict | None:
    for c in catalog.get("project_controls") or []:
        if c.get("control_id") == pid:
            return c
    return None


def control_value(cfg: dict, pid: str, *, job: str | None = None) -> tuple[object, str]:
    """控制项当前生效值 + 来源层（job / project / default）。"""
    if pid == "reference_assist.enabled":
        block = cfg.get("reference_assist")
        if isinstance(block, dict) and "enabled" in block:
            return bool(block.get("enabled")), "project"
        return False, "default"
    if pid == "shot_execution.mode":
        if job:
            ov = ((cfg.get("scenes") or {}).get("overrides") or {}).get(job)
            raw = ov.get("shot_execution") if isinstance(ov, dict) else None
            if isinstance(raw, str) and raw.strip():
                return raw.strip(), "job"
            if isinstance(raw, dict) and raw.get("mode"):
                return str(raw["mode"]), "job"
        block = cfg.get("shot_execution")
        if isinstance(block, dict) and block.get("mode"):
            return str(block["mode"]), "project"
        if isinstance(block, str) and block.strip():
            return block.strip(), "project"
        return "normal", "default"
    return None, "default"


def _coerce_control(control: dict, value):
    """控制项的值域校验：布尔只收 true/false，枚举只收 enum 内的值。"""
    cid = control["control_id"]
    if control.get("type") == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in ("true", "1", "yes", "on"):
            return True
        if isinstance(value, str) and value.strip().lower() in ("false", "0", "no", "off"):
            return False
        raise ValueError(f"{cid} 只接受 true / false，收到 {value!r}")
    enum = control.get("enum") or []
    text = str(value).strip()
    if enum and text not in enum:
        raise ValueError(f"{cid} 只接受 {' / '.join(enum)}，收到 {value!r}")
    return text


def project_job_ids(project_dir: Path) -> list[str] | None:
    """project.json 里真实存在的段 id；读不到就返回 None（不拦，只跳过校验）。"""
    p = Path(project_dir) / "project.json"
    if not p.is_file():
        return None
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ids = [str(s.get("id")) for s in doc.get("scenes") or [] if s.get("id")]
    return ids or None


def _select_job_range(ids: list[str], from_seg: str, to_seg: str) -> list[str]:
    """按段 id 里的数字取闭区间；不写 S 前缀也能用 3 / 7。"""
    def number(text: str):
        found = re.search(r"\d+", str(text or ""))
        return int(found.group()) if found else None

    start, end = number(from_seg), number(to_seg)
    out = []
    for sid in ids:
        value = number(sid)
        if value is None:
            continue
        if start is not None and value < start:
            continue
        if end is not None and value > end:
            continue
        out.append(sid)
    return out


def _set_control(cfg: dict, pid: str, value, *, engine: str, layer: str,
                 job: str | None = None, project_dir: Path | None = None) -> dict:
    """把控制项写进它真正的归属块：工程级进顶层块，Job 级进 scenes.overrides。"""
    if pid == "reference_assist.enabled":
        if layer != "project":
            raise ValueError("reference_assist.enabled 是工程级开关，只能写到 project 层")
        block = cfg.get("reference_assist")
        if not isinstance(block, dict):
            block = {}
        block["enabled"] = _coerce_control({"control_id": pid, "type": "bool"}, value)
        cfg["reference_assist"] = block
        return {pid: block["enabled"]}
    if pid == "shot_execution.mode":
        mode = _coerce_control({"control_id": pid, "enum": ["normal", "single_take"]}, value)
        if engine == "tela":
            raise ValueError("Tela 没有一镜到底能力：shot_execution 只在 ComfyUI 工程可用")
        if layer == "job":
            if not job:
                raise ValueError("Job 级一镜到底必须给 --job <段 id>")
            ids = project_job_ids(project_dir) if project_dir else None
            if ids is not None and job not in ids:
                shown = ", ".join(ids[:8]) + ("…" if len(ids) > 8 else "")
                raise ValueError(f"段 {job} 不在 project.json 里（实际段：{shown}）；"
                                 f"段级覆盖只对真实存在的段生效，写不存在的段等于没写")
            scenes = cfg.get("scenes")
            if not isinstance(scenes, dict):
                raise ValueError("这个工程的配置里没有 scenes 块，无法写段级镜头执行方式")
            overrides = scenes.get("overrides")
            if not isinstance(overrides, dict):
                overrides = {}
            body = overrides.get(job)
            if not isinstance(body, dict):
                body = {}
            if mode == "normal":
                body.pop("shot_execution", None)      # normal 就是默认值，不占位
                if not body:
                    overrides.pop(job, None)
                else:
                    overrides[job] = body
            else:
                body["shot_execution"] = {"mode": mode}
                overrides[job] = body
            scenes["overrides"] = overrides
            cfg["scenes"] = scenes
            return {pid: mode, "job": job}
        if layer != "project":
            raise ValueError("shot_execution.mode 的工程默认值只能写到 project 层；"
                             "只想改某一段请加 --layer job --job <段 id>")
        block = cfg.get("shot_execution")
        if not isinstance(block, dict):
            block = {}
        block["mode"] = mode
        cfg["shot_execution"] = block
        return {pid: mode}
    raise ValueError(f"未知控制项 {pid}")


def layer_bucket(cfg: dict, layer: str, *, engine: str, job_id=None, run_id=None) -> dict:
    """拿到（并按需创建）某一层的字典。"""
    params = cfg.setdefault("parameters", {})
    params.setdefault("schema_version", "parameter-ledger/v1")
    if layer == "project":
        return params.setdefault("project", {})
    if layer == "target":
        return params.setdefault("targets", {}).setdefault(engine, {})
    if layer == "job":
        if not job_id:
            raise ValueError("写 job 层必须给 --job <段 id>")
        return params.setdefault("jobs", {}).setdefault(job_id, {})
    if layer == "run":
        if not run_id:
            raise ValueError("写 run 层必须给 --run <run id>")
        return params.setdefault("runs", {}).setdefault(run_id, {})
    raise ValueError(f"未知层: {layer}")


def effective_lora_set(project: Path, cfg: dict, engine: str, *, job_id=None, run_id=None):
    """当前这一层看到的 LoRA 集合（stem → 对象）。"""
    led, resolved, _ = resolve_ledger(project, cfg, engine, job_id=job_id, run_id=run_id)
    out = {}
    for lora in resolved.get("loras") or []:
        out[led._lora_stem(lora.get("file"))] = dict(lora)
    return out


def cmd_config_show(args) -> int:
    project = project_path(args.dir)
    path, cfg = load_config(project, args)
    engine = project_engine(project, cfg, args)
    led, resolved, issues = resolve_ledger(project, cfg, engine, job_id=args.job)
    params = resolved.get("params") or {}
    rows = []
    lines = [f"工程 {project.name}｜引擎 {engine}｜配置 {path}"]
    for pid, entry in sorted(params.items()):
        if pid.endswith(".spec"):
            continue
        mp = entry.get("mapping") or {}
        where = f"{mp.get('node')}.{mp.get('field')}" if mp else "无映射"
        rows.append({"parameter_id": pid, "value": entry.get("value"),
                     "source": entry.get("source"), "mapping": mp or None})
        lines.append(f"  {pid} = {entry.get('value')!r}｜来源 {entry.get('source')}｜{where}")
    payload = {"engine": engine, "config": str(path), "params": rows,
               "layers": layers_of(cfg), "issues": issues}
    emit(args, payload, lines)
    return 1 if [i for i in issues if i.get("level") == "error"] else 0


def layers_of(cfg: dict) -> dict:
    params = cfg.get("parameters") or {}
    return {
        "project": params.get("project") or {},
        "targets": params.get("targets") or {},
        "jobs": params.get("jobs") or {},
        "runs": params.get("runs") or {},
    }


def cmd_config_layers(args) -> int:
    project = project_path(args.dir)
    path, cfg = load_config(project, args)
    layers = layers_of(cfg)
    lines = [f"工程 {project.name}｜配置 {path}", "四层覆盖（Run > Job > Target > 项目默认 > 引擎默认）："]
    for name in ("project", "targets", "jobs", "runs"):
        body = layers[name]
        if name == "targets":
            for engine, sub in (body or {}).items():
                lines.append(f"  target[{engine}]：{json.dumps(sub, ensure_ascii=False)}")
            if not body:
                lines.append("  target：（空）")
        elif name in ("jobs", "runs"):
            for key, sub in (body or {}).items():
                lines.append(f"  {name[:-1]}[{key}]：{json.dumps(sub, ensure_ascii=False)}")
            if not body:
                lines.append(f"  {name[:-1]}：（空）")
        else:
            lines.append(f"  {name}：{json.dumps(body, ensure_ascii=False)}")
    emit(args, {"layers": layers}, lines)
    return 0


def cmd_config_get(args) -> int:
    project = project_path(args.dir)
    path, cfg = load_config(project, args)
    if args.parameter in ("output.megapixels", "output.aspect_ratio"):
        field = args.parameter.split(".")[1]
        value = (cfg.get("output") or {}).get(field)
        emit(args, dict(parameter_id=args.parameter, value=value, config=str(path)),
             [f"{args.parameter} = {value!r} ({path})"])
        return 0
    engine = project_engine(project, cfg, args)
    catalog = catalog_for(project, cfg, engine)
    if control_of(catalog, args.parameter):
        value, source = control_value(cfg, args.parameter, job=args.job)
        payload = {"parameter_id": args.parameter, "value": value, "source": source,
                   "control": True, "job": args.job}
        emit(args, payload, [f"{args.parameter} = {value!r}｜来源 {source}（工程策略控制项）"])
        return 0
    led, resolved, _ = resolve_ledger(project, cfg, engine, job_id=args.job)
    entry = (resolved.get("params") or {}).get(args.parameter)
    if entry is None:
        print(f"FAIL 参数不存在: {args.parameter}", file=sys.stderr)
        return 2
    payload = {"parameter_id": args.parameter, "value": entry.get("value"),
               "source": entry.get("source"), "mapping": entry.get("mapping"),
               "note": entry.get("note")}
    emit(args, payload, [f"{args.parameter} = {entry.get('value')!r}"
                         f"｜来源 {entry.get('source')}｜映射 {entry.get('mapping')}"])
    return 0


def cmd_config_set(args):
    return set_parameter(args.dir, args.parameter, args.value, layer=args.layer, job_id=args.job,
                         run_id=args.run, preview=args.preview, force=args.force, options=args,
                         from_seg=args.from_seg, to_seg=args.to_seg,
                         report=lambda data, lines: emit(args, data, lines))


def set_parameter(directory, parameter, raw_value, *, layer, job_id=None, run_id=None, options=None,
                  prepare=None, preview=False, force=False, from_seg="", to_seg="", report=None):
    project = project_path(directory)
    path, cfg = load_config(project, options)
    engine = project_engine(project, cfg, options)
    pid = parameter
    value = parse_value(raw_value)
    if pid in ("output.aspect_ratio", "output.megapixels"):
        import gen_build_config as gen
        if layer != "project" or job_id or run_id or from_seg or to_seg:
            raise ValueError("output 只能在工程层设置")
        field = pid.split(".")[1]
        out = cfg.setdefault("output", {})
        if any(out.get(k) is not None for k in ("width", "height")) or (
                field == "megapixels" and out.get("quality_profile")):
            raise ValueError("存在固定宽高或清晰度档，先在 task/build-config.json 解决冲突")
        before = out.get(field)
        if field == "aspect_ratio":
            caps = gen.output_contract({**cfg, "engine": engine, "output": {}})
            options = caps["supported_ratios"]
            matches = [s for s in options if value in (s, s.split()[0])]
            if len(matches) != 1:
                raise ValueError(f"请先确认实际工作流画幅，候选 {options}")
            value = matches[0]
        elif isinstance(value, str) and value.strip().lower() == "auto":
            value = "auto"
        elif value is None or isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise ValueError("megapixels 需要大于零的数值或 auto（智能清晰度）")
        out[field] = value
        out.setdefault("sources", {})[field] = "user"
        gen.output_contract({**cfg, "engine": engine})
        if not preview:
            write_json_atomic(path, cfg)
        report(dict(parameter_id=pid, before=before, value=value, preview=preview,
                        config=str(path)), [f"{pid}: {before} → {value}", "预览，未写入" if preview else "请重新核对导演设计、能力决策并构建"])
        return 0
    job_graph = project_graph(project, cfg, job_id) if job_id else None
    catalog = catalog_for(project, cfg, engine, selected_graph=job_graph)

    if not force:
        if not known_parameter(catalog, pid):
            if pid == "shot_execution.mode" and engine == "tela":
                print("FAIL Tela 没有一镜到底能力：shot_execution 只在 ComfyUI 工程可用。",
                      file=sys.stderr)
                return 2
            print(f"FAIL 参数 {pid} 不在 {engine} 的参数目录里；"
                  f"用 params list 看可改的参数，或加 --force 强写。", file=sys.stderr)
            return 2

    entry = next((e for e in catalog.get("parameters", [])
                  if pid in (e["parameter_id"], e.get("ledger_id"))), {})
    pid = entry.get("ledger_id") or pid
    if entry and not force:
        if entry.get("addressable") is False:
            raise ValueError(f"{pid} 没有可写的账本映射。请查看 params show 的可改项")
        if entry.get("type") == "bool" and not isinstance(value, bool):
            raise ValueError(f"{pid} 需要 true 或 false")
        # A workflow may serialize cfg, strength or denoise as 1 even for float inputs.
        field = (entry.get("mapping") or {}).get("field")
        if field in ("steps", "seed", "noise_seed", "width", "height") and type(value) is not int:
            raise ValueError(f"{pid} 需要整数")
        if entry.get("type") in ("int", "float") and type(value) not in (int, float):
            raise ValueError(f"{pid} 需要数值")
        if entry.get("scope") and layer not in entry["scope"]:
            raise ValueError(f"{pid} 只能在 {entry['scope']} 层修改")
        if entry.get("enum") and value not in entry["enum"]:
            raise ValueError(f"{pid} 可选 {entry['enum']}")
        limits = entry.get("range")
        if isinstance(limits, dict) and isinstance(value, (int, float)):
            if (limits.get("min") is not None and value < limits["min"]
                    or limits.get("max") is not None and value > limits["max"]):
                raise ValueError(f"{pid} 超出范围 {limits}")
    if layer == "job" and job_id:
        ids = project_job_ids(project)
        if ids and job_id not in ids:
            raise ValueError(f"段 {job_id} 不在 project.json，可选 {', '.join(ids)}")

    original = copy.deepcopy(cfg) if preview else None

    def effective(config, job):
        if control_of(catalog, pid):
            current, source = control_value(config, pid, job=job)
        else:
            _, resolved, _ = resolve_ledger(project, config, engine, job_id=job, run_id=run_id)
            param = resolved["params"].get(pid) or {}
            current, source = param.get("value"), param.get("source")
        return {"value": current, "source": source}

    def save_or_preview(segments):
        if prepare:
            prepare(cfg)
            return False
        if not preview:
            write_json_atomic(path, cfg)
            return True
        impact = parameter_impact(entry) if entry else ["重新构建"]
        changes = []
        lines = [f"仅预览 · {pid} · {layer} · 修改影响 {'、'.join(impact)}"]
        for job in segments or [None]:
            before = effective(original, job)
            after = effective(cfg, job)
            changes.append({"job": job, "before": before, "after": after})
            lines.append(f"  {job or '工程'} {before['value']!r}（{before['source']}）"
                         f" → {after['value']!r}（{after['source']}）")
        report({"preview": True, "parameter_id": pid, "value": value, "changes": changes,
                    "layer": layer, "segments": segments, "impact": impact}, lines)
        return False

    control = control_of(catalog, pid)
    if control is not None:
        if from_seg or to_seg:
            raise ValueError("工程策略控制项请用 --job 指定单段")
        try:
            changed = _set_control(cfg, pid, value, engine=engine, layer=layer,
                                   job=job_id, project_dir=project)
        except ValueError as ex:
            print(f"FAIL {ex}", file=sys.stderr)
            return 2
        if not save_or_preview([job_id] if job_id else []):
            return 0
        report({"project": str(project), "config": str(path), "control": True,
                    "layer": layer, "changed": changed},
             [f"已写入 {path}（{layer} 层·工程策略控制项）"]
             + [f"  {k} = {v!r}" for k, v in changed.items()])
        return 0

    from_seg = from_seg or ""
    to_seg = to_seg or ""
    if from_seg or to_seg:
        if layer != "job":
            print("FAIL 批量段范围只能配合 --layer job 使用", file=sys.stderr)
            return 2
        if job_id:
            print("FAIL 批量段范围和 --job 不能同时给", file=sys.stderr)
            return 2
        ids = project_job_ids(project) or []
        selected = _select_job_range(ids, from_seg, to_seg)
        if not selected:
            print(f"FAIL 没有匹配的段：{from_seg or '开头'} ~ {to_seg or '结尾'}"
                  f"（工程段：{', '.join(ids[:8])}{'…' if len(ids) > 8 else ''}）",
                  file=sys.stderr)
            return 2
        changed = {}
        for sid in selected:
            if pid.startswith("lora."):
                changed.update(_set_lora(project, cfg, engine, pid, value,
                                         layer="job", job_id=sid))
            else:
                layer_bucket(cfg, "job", engine=engine, job_id=sid)[pid] = value
        if not save_or_preview(selected):
            return 0
        report({"project": str(project), "config": str(path), "layer": "job",
                    "segments": selected, "changed": changed},
             [f"已写入 {path}（{len(selected)} 个段）"]
             + [f"  段 {sid}：{pid} = {value!r}" for sid in selected])
        return 0

    if pid.startswith("lora."):
        changed = _set_lora(project, cfg, engine, pid, value,
                            layer=layer, job_id=job_id, run_id=run_id)
    else:
        bucket = layer_bucket(cfg, layer, engine=engine,
                              job_id=job_id, run_id=run_id)
        bucket[pid] = value
        changed = {pid: value}
    if not save_or_preview([job_id] if job_id else []):
        return 0
    report({"project": str(project), "config": str(path),
                "layer": layer, "changed": changed},
         [f"已写入 {path}（{layer} 层）"] + [f"  {k} = {v!r}" for k, v in changed.items()])
    return 0


def _set_lora(project: Path, cfg: dict, engine: str, pid: str, value,
              *, layer: str, job_id=None, run_id=None) -> dict:
    """改 LoRA 的字段：把该层看到的完整集合写回该层的 loras 列表。

    写平铺键（lora.<stem>.strength）只在 LoRA 已经在集合里时生效；
    不在集合里就把它加进去——否则改了等于没改。
    """
    pc = load_sibling("parameter_catalog")
    parts = pid.split(".")
    if len(parts) < 3:
        raise ValueError(f"LoRA 参数要写成 lora.<文件 stem>.<字段>，收到 {pid}")
    stem = ".".join(parts[1:-1])
    field = parts[-1]
    if field not in ("strength", "mode", "enabled", "file"):
        raise ValueError(f"LoRA 只能改 strength / mode / enabled / file，收到 {field}")

    current = effective_lora_set(project, cfg, engine, job_id=job_id, run_id=run_id)
    catalog = catalog_for(project, cfg, engine)
    files = {l.get("parameter_id"): l.get("file") for l in catalog.get("loras") or []}
    entry = current.get(stem)
    if entry is None:
        file = files.get(f"lora.{stem}")
        if not file:
            raise ValueError(f"清单里没有 lora.{stem}：本机没探到这个名字的 LoRA。"
                             f"先装权重（装完重跑一次目录），或用 params list 看有哪些。")
        entry = {"file": file, "strength": None, "mode": None, "enabled": True}
        current[stem] = entry
    entry[field] = value
    if field == "file":
        entry["file"] = value

    bucket = layer_bucket(cfg, layer, engine=engine, job_id=job_id, run_id=run_id)
    loras = []
    for key, item in current.items():
        if not item.get("enabled", True):
            continue
        row = {"file": item.get("file")}
        if item.get("strength") is not None:
            row["strength"] = item["strength"]
        if item.get("mode") is not None:
            row["mode"] = item["mode"]
        loras.append(row)
    bucket["loras"] = loras
    return {pid: value}


def cmd_config_unset(args) -> int:
    project = project_path(args.dir)
    path, cfg = load_config(project, args)
    engine = project_engine(project, cfg, args)
    bucket = layer_bucket(cfg, args.layer, engine=engine,
                          job_id=args.job, run_id=args.run)
    removed = bucket.pop(args.parameter, None)
    if removed is None and args.parameter.startswith("lora."):
        loras = bucket.get("loras") or []
        keep = [l for l in loras
                if pc_stem(l.get("file")) != args.parameter.split(".")[1].rsplit(".", 1)[0]]
        if len(keep) != len(loras):
            removed = True
            bucket["loras"] = keep
    write_json_atomic(path, cfg)
    emit(args, {"project": str(project), "removed": args.parameter},
         [f"已从 {args.layer} 层删除 {args.parameter}"
          + ("（本来就没有）" if removed is None else "")])
    return 0


def cmd_config_generate(args) -> int:
    """从工程事实生成 build-config；默认只检查，--write 才落盘。"""
    project = project_path(args.dir)
    gen = load_sibling("gen_build_config")
    try:
        result = gen.generate(project, write=bool(getattr(args, "write", False)),
                              preflight=bool(getattr(args, "preflight", False)),
                              reset_workflows=bool(getattr(args, "reset_workflows", False)))
    except gen.GenError as exc:
        emit(args, {"ok": False, "project": str(project), "error": str(exc)},
             ["CONFIG CHECK FAILED", str(exc)])
        return 1
    lines = [("CONFIG CHECK OK" if result["ok"] else "CONFIG PREFLIGHT FAILED"),
             f"  工程 {project.name}｜段数 {len(result['trace']['segments'])}"]
    for s in result["trace"]["segments"]:
        lines.append(f"  {s['id']}: {s['seconds']:g}s  audio={s['audio_file'] or '（无）'}")
    if result.get("written"):
        lines.append("  写入：" + ", ".join(result["written"]))
    for w in result["warnings"]:
        lines.append("  note: " + w)
    if result.get("preflight"):
        lines.append(f"  preflight exit={result['preflight']['code']}")
    emit(args, result, lines)
    return 0 if result["ok"] else 1


def pc_stem(file: str) -> str:
    return load_sibling("parameter_ledger")._lora_stem(file)


# ---------------------------------------------------------------- 模型与参数


def cmd_models_list(args) -> int:
    project = project_path(args.project) if args.project else None
    mc = load_sibling("model_catalog")
    engines = (args.engine,) if args.engine else ("comfyui", "tela")
    cat = mc.build_catalog(engines=engines, project_dir=project,
                           models_dir=args.models)
    emit(args, cat, mc.summarize(cat).splitlines())
    return 0


def parameter_impact(entry):
    effects = []
    for field, label in (("requires_rebuild", "重新构建"), ("requires_model_reload", "重载模型"),
                         ("requires_regenerate", "重新生成")):
        if entry.get(field):
            effects.append(label)
    return effects



def edit_source(project, job, key):
    """Only edit a unique, project-local build source."""
    config = project / "task/build-config.json"
    if config.resolve() != config:
        raise ValueError("配置路径不能重定向")
    if key == "rhythm_preference":
        plan = project / "task/drama/drama-plan.json"
        if plan.resolve() != plan:
            raise ValueError("导演计划路径不能重定向")
        return plan
    if key != "prompt":
        return config
    builder = load_sibling("gen_build_config")
    cfg = read_json(config) or {}
    scenes = cfg.get("scenes") or {}
    if not isinstance(scenes, dict):
        raise ValueError("缺少分段来源")
    plan = scenes.get("file")
    if plan and not (project / plan).resolve().is_relative_to(project):
        raise ValueError("分段计划越界")
    try:
        items, _, _ = builder.collect_segments(project, cfg)
    except builder.GenError as exc:
        raise ValueError(str(exc)) from exc
    pattern = scenes.get("prompt_file") or "prompts/seg{nn}.md"
    if "{" in re.sub(r"\{(nn|id|index)\}", "", pattern):
        raise ValueError("暂不支持此提示词模板")
    paths = []
    for i, item in enumerate(items, 1):
        item_pattern = str(item.get("prompt_file") or pattern)
        if "{" in re.sub(r"\{(nn|id|index)\}", "", item_pattern):
            raise ValueError("暂不支持此提示词模板")
        paths.append(project / item_pattern.format(nn=f"{i:02d}", index=i, id=item["id"]))
    matches = [p for p, item in zip(paths, items) if item["id"] == job]
    if len(matches) != 1:
        raise ValueError("无法唯一定位分段")
    path = matches[0]
    if (path.resolve() != path or not path.is_relative_to(project / "prompts")
            or path.suffix.lower() != ".md" or ":" in path.name
            or sum(p.resolve() == path for p in paths) != 1):
        raise ValueError("提示词必须是 prompts 下独立的 Markdown 文件")
    return path


def replace_source(path, data, expected):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_bytes(data)
        if (path.read_bytes() if path.exists() else None) != expected:
            raise ValueError("源文件已变化，请重新打开")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def cmd_project_edit(args):
    from h3_rules.prompt_contract import parse_prompt
    request = json.load(sys.stdin)
    if not isinstance(request, dict):
        raise ValueError("需要 JSON 对象")
    if request.get("action") == "list":
        emit(args, {"parameters": parameter_view(args.dir, job_id=args.job, collect=True)}, [])
        return 0
    action = request.get("action")
    key = request.get("key")
    if not isinstance(key, str) or not key:
        raise ValueError("缺少参数名")
    project = project_path(args.dir).resolve()
    path = edit_source(project, args.job, key)
    raw = path.read_bytes()
    relative = path.relative_to(project).as_posix()
    def revision(data):
        return hashlib.sha256(json.dumps([relative, args.job, key]).encode() + data).hexdigest()
    current = revision(raw)
    if action != "read" and current != request.get("revision"):
        raise ValueError("文件或分段映射已变化，请重新打开")
    result = {"path": relative, "revision": current}
    folder = project / "task/.studio-undo"
    if folder.resolve() != folder:
        raise ValueError("撤销目录不能重定向")
    backup = folder / (current + ".bak")
    if action == "undo":
        if backup.resolve() != backup:
            raise ValueError("撤销文件路径异常")
        old = backup.read_bytes()
        if revision(old) != request.get("before"):
            raise ValueError("撤销记录不匹配")
        replace_source(path, old, raw)
        result["revision"] = revision(old)
    else:
        draft = request.get("value", "")
        if not isinstance(draft, str):
            raise ValueError("请输入文本")
        if key == "rhythm_preference":
            import build_drama_job_context as compiler
            di = compiler.director_intent
            plan = json.loads(raw.decode("utf-8-sig"))
            if not isinstance(plan, dict):
                raise ValueError("短剧导演计划必须是 JSON 对象")
            explicit = di.explicit_intent("drama", plan)
            if explicit is None and not isinstance(plan.get("episode_engine"), dict):
                raise ValueError("需要已有的 v2 短剧导演计划")
            style = compiler.director_style(plan)
            choices = {r["label"]: r for r in compiler.rhythm_options()["options"]}
            labels = [compiler.UNDECIDED_LABEL, *choices]
            if style["label"] not in labels:
                labels.insert(1, style["label"])
            result.update(value=style["label"], options=labels, direction=style["direction"],
                          declared=style["declared"], source=style["source"],
                          intent_sha256=style["intent_sha256"],
                          note="也可直接输入自定义或混合策略文本；程序不会代选默认审美。"
                               + (" 当前由显式 director_intent 为唯一权威。" if explicit is not None else ""))
            if action != "read":
                draft = draft.strip()
                if not draft:
                    raise ValueError("节奏策略不能为空")
                if explicit is not None:
                    if not isinstance(explicit, dict):
                        raise ValueError("director_intent 必须是对象")
                    if draft == compiler.UNDECIDED_LABEL:
                        di.set_explicit_rhythm(explicit, None)
                    elif draft in choices:
                        row = choices[draft]
                        di.set_explicit_rhythm(explicit, row["key"], row["direction"])
                    else:
                        di.set_explicit_rhythm(explicit, draft)
                else:
                    engine = plan["episode_engine"]
                    if draft == compiler.UNDECIDED_LABEL:
                        engine.pop(key, None)
                    elif draft in choices:
                        engine[key] = choices[draft]["key"]
                    else:
                        engine[key] = draft
                new_style = compiler.director_style(plan)
                if new_style["label"] not in labels:
                    labels.insert(1, new_style["label"])
                result.update(value=new_style["label"], options=labels,
                              direction=(new_style["direction"] if new_style["label"] != compiler.UNDECIDED_LABEL
                                         else "由总导演结合作品决定"),
                              declared=new_style["declared"], source=new_style["source"],
                              intent_sha256=new_style["intent_sha256"])
                text = json.dumps(plan, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        elif key == "prompt":
            result["value"] = raw.decode("utf-8-sig").replace("\r\n", "\n")
            text = draft.replace("\r\n", "\n")
            if action != "read":
                parsed = parse_prompt(text)
                errors = [i.message for i in parsed.issues if i.severity == "ERROR"]
                if errors or not parsed.body.strip():
                    raise ValueError("；".join(errors) or "H3 BODY 为空")
        else:
            rows = parameter_view(project, job_id=args.job, collect=True)
            row = next((r for r in rows if r["key"] == key and r["job_editable"]), None)
            if not row:
                raise ValueError("此参数不可按段修改")
            options = row.get("enum") or row.get("options") or []
            result.update(value=row["value"], options=options)
            if action != "read":
                raw_value = draft.strip()
                value = parse_value(raw_value)
                if not raw_value or (options and value not in options):
                    raise ValueError("请输入目录允许的值")
                if row["type"] == "string" and not isinstance(value, str):
                    raise ValueError("需要文本值")
                if row["type"] == "float" and (type(value) not in (int, float) or not math.isfinite(value)):
                    raise ValueError("需要有限数值")
                if row["type"] == "int" and type(value) is not int:
                    raise ValueError("需要整数")
                if key == "sampler.steps" and value < 1:
                    raise ValueError("步数必须为正")
                configs = []
                if set_parameter(project, key, raw_value, layer="job", job_id=args.job, preview=True, prepare=configs.append) or not configs:
                    raise ValueError("参数校验失败")
                text = json.dumps(configs[0], ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if action in ("preview", "save"):
            if edit_source(project, args.job, key) != path:
                raise ValueError("分段映射已变化，请重新打开")
            if b"\r\n" in raw:
                text = text.replace("\n", "\r\n")
            data = text.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")
            if raw == data:
                raise ValueError("内容未变化")
            result["preview"] = revision(data)
            if action == "save":
                if request.get("preview") != revision(data):
                    raise ValueError("请重新校验当前内容")
                folder.mkdir(exist_ok=True)
                backup = folder / (revision(data) + ".bak")
                if backup.is_symlink():
                    raise ValueError("撤销文件路径异常")
                replace_source(backup, raw, backup.read_bytes() if backup.exists() else None)
                replace_source(path, data, raw)
                result.update(before=current, revision=revision(data))
        elif action != "read":
            raise ValueError("未知编辑操作")
    emit(args, result, [relative])
    return 0


def cmd_params_show(args):
    data, lines = parameter_view(args.project, job_id=args.job, run_id=args.run, parameter=args.parameter, options=args)
    emit(args, data, lines)
    return 0


def parameter_view(directory, *, job_id=None, run_id=None, parameter=None, options=None, collect=False):
    """Compare editable source settings with the compiled Job and workflow."""
    project = project_path(directory)
    path, cfg = load_config(project, options)
    from describe_generation import default_config
    config = default_config(project)
    compiled = read_json(project / config, {}) or {}
    engine = compiled.get("engine") or cfg.get("engine")
    if engine not in ("comfyui", "tela"):
        raise ValueError("请先确定工程引擎")
    jobs = {sc["id"]: sc for sc in compiled.get("scenes", []) if sc.get("id")}
    if job_id and job_id not in jobs:
        raise ValueError(f"工程没有段 {job_id}，可选 {', '.join(jobs)}")
    scene = jobs.get(job_id, {})
    workflow = scene.get("video_workflow") or compiled.get("video_workflow") or cfg.get("video_workflow")
    graph = project_graph(project, cfg, job_id)
    ledger = load_sibling("parameter_ledger")
    resolved = ledger.resolve(cfg.get("parameters") or {}, engine, graph=graph,
                              job_id=job_id, run_id=run_id)
    alternate = bool(job_id) or config != "project.json"
    catalog = catalog_for(project, cfg, engine, selected_graph=graph if alternate else None)
    pc = load_sibling("parameter_catalog")
    pc.overlay_resolved(catalog, resolved)
    rows = []
    lines = [f"参数中心 · {engine} · {job_id or '工程'} · {workflow or '工作流未编译'}",
             f"配置 {path} → {config}"]
    for entry in catalog.get("parameters", []):
        pid = entry.get("ledger_id") or entry["parameter_id"]
        if parameter and parameter not in (pid, entry["parameter_id"]):
            continue
        mapping = entry.get("mapping") or {}
        inputs = ledger.node_inputs(graph, mapping.get("node")) or {}
        field = mapping.get("field")
        override = (scene.get("parameters") or {}).get(pid) or {}
        available = field in inputs
        if override.get("mapping") and override["mapping"] != mapping:
            override = {}
        actual = override.get("value", inputs.get(field)) if available else None
        editable = bool(entry.get("addressable") and available)
        value = entry.get("value")
        source = entry.get("source")
        if pid not in resolved["params"] and available:
            value, source = actual, override.get("source", "workflow")
        row = dict(entry, key=pid, value=value, source=source, editable=editable,
                   compiled_value=actual, compiled_available=available,
                   differs=available and value != actual, impact=parameter_impact(entry))
        rows.append(row)
    for control in catalog.get("project_controls") or []:
        pid = control["control_id"]
        if parameter and pid != parameter:
            continue
        value, source = control_value(cfg, pid, job=job_id)
        rows.append(dict(control, key=pid, value=value, source=source, editable=True,
                         impact=["重新构建"], compiled_available=False))
    if parameter and not rows:
        raise ValueError(f"目录中没有参数 {parameter}")
    for row in rows:
        allowed = row.get("enum") or row.get("options") or row.get("range")
        scope = "/".join(row["scope"]) if row["editable"] else "只读"
        lines.append(f"{row['key']} · {row.get('label', '')} = {row['value']!r}（{row['source']}）")
        detail = f"  {row.get('type')} · {scope}"
        if row.get("compiled_available"):
            detail += f" · 已编译 {row['compiled_value']!r}"
            if row["differs"]:
                detail += "（与当前配置不同）"
        if allowed:
            detail += f" · 可选 {allowed}"
        if row["impact"]:
            detail += " · " + "、".join(row["impact"])
        lines.append(detail)
        if parameter:
            lines.extend(f"  {note}" for note in (row.get("compatibility") or {}).get("notes", []))
    for lora in catalog.get("loras", []):
        if not parameter and lora.get("enabled"):
            lines.append(f"LoRA {lora['file']} · 强度 {lora['strength']['value']} · 模式 {lora['mode']['value']}")
    lines.append(f'试改命令 python scripts/h3av.py config set "{project}" 参数名 值 --preview'
                 + (f" --layer job --job {job_id}" if job_id else ""))
    if run_id:
        lines.append("run 层仅展示指定运行编号的账本解析，是否实际生效请核对运行记录。")
    if collect:
        for item in catalog.get("loras", []):
            if item.get("enabled") and item.get("registered") and item.get("installed"):
                rows.append(dict(key=item["parameter_id"] + ".strength", label="LoRA · " + item["file"],
                                 editable=True, type="float", scope=["job"], **item["strength"]))
        for row in rows:
            row["job_editable"] = bool(
                row.get("editable") and "job" in (row.get("scope") or [])
                and row.get("type") in ("int", "float", "bool", "string")
                and row["key"] not in ("engine.prompt", "engine.prompt_neg"))
            if engine == "tela" and row["key"] == "sampler.spark" and not row.get("options"):
                row["options"] = ["on", "off"]
        return rows
    return ({"engine": engine, "job": job_id, "run": run_id, "config": config,
                "workflow": workflow, "parameters": rows, "loras": catalog.get("loras", [])}, lines)


def cmd_params_list(args) -> int:
    project = project_path(args.project) if args.project else None
    engine = args.engine
    if project and not engine:
        _, cfg = load_config(project, args)
        engine = project_engine(project, cfg, args)
    engine = engine or "tela"
    if project:
        _, cfg = load_config(project, args)
        cat = catalog_for(project, cfg, engine)
    else:
        pc = load_sibling("parameter_catalog")
        mc = load_sibling("model_catalog")
        models = mc.build_catalog(engines=(engine,))
        cat = pc.build_parameter_catalog(models, engine=engine)
    lines = [f"参数目录（{cat.get('schema_version')}）· 引擎 {cat.get('engine')}"
             f"· {len(cat.get('parameters') or [])} 个参数"
             f"· {len(cat.get('loras') or [])} 个 LoRA"]
    for e in cat.get("parameters") or []:
        mp = e.get("mapping") or {}
        where = f"→ {mp.get('node')}.{mp.get('field')}" if mp else "→ 无映射"
        extra = ""
        if e.get("options"):
            extra = f"｜可选 {len(e['options'])} 项"
        if e.get("enum"):
            extra = f"｜枚举 {'/'.join(e['enum'])}"
        lines.append(f"  - {e['parameter_id']} = {e.get('value')!r}（{e.get('type')}）"
                     f" 来源 {e.get('source')} {where}{extra}")
    controls = cat.get("project_controls") or []
    if controls:
        lines.append(f"  · 工程策略控制项 {len(controls)} 个（不是引擎节点参数）")
    for c in controls:
        enum = f"｜枚举 {'/'.join(c['enum'])}" if c.get("enum") else ""
        lines.append(f"  - {c['control_id']} = {c.get('value')!r}（{c.get('type')}）"
                     f" 来源 {c.get('source')}｜可改层 {'/'.join(c.get('scope') or [])}{enum}")
    emit(args, cat, lines)
    return 0


def cmd_params_check(args) -> int:
    project = project_path(args.project) if args.project else None
    if not project:
        print("FAIL params check 需要 --project <工程目录>", file=sys.stderr)
        return 2
    _, cfg = load_config(project, args)
    engine = args.engine or project_engine(project, cfg, args)
    led, resolved, issues = resolve_ledger(project, cfg, engine, job_id=args.job)
    pc = load_sibling("parameter_catalog")
    mc = load_sibling("model_catalog")
    models = mc.build_catalog(engines=(engine,), project_dir=project)
    catalog = catalog_for(project, cfg, engine)
    pc.overlay_resolved(catalog, resolved)
    issues = list(issues) + pc.validate_against_catalog(resolved.get("params") or {}, catalog)
    model = resolved.get("model") or {}
    issues += mc.check_compatibility(
        model.get("checkpoint"), model.get("quant"),
        resolved.get("loras") or [],
        # The ledger already checks sampler compatibility using the actual graph;
        # do not reapply the generic LCM rule to FL2VA or CF here.
        catalog=models, engine=engine)
    errors = [i for i in issues if i.get("level") == "error"]
    warns = [i for i in issues if i.get("level") == "warning"]
    lines = [f"检查 {project.name}｜引擎 {engine}"]
    for i in issues:
        lines.append(f"  [{i.get('level')}] {i.get('code')}：{i.get('message')}")
    lines.append(f"  结论：{len(errors)} 个错误，{len(warns)} 个警告")
    emit(args, {"project": str(project), "engine": engine,
                "issues": issues, "errors": len(errors), "warnings": len(warns)}, lines)
    return 1 if errors else 0


# ---------------------------------------------------------------- 入口


def cmd_project_engine_list(args) -> int:
    root = project_path(args.dir)
    index = engine_views.inspect(root)
    emit(args, index, engine_views.summarize(index))
    return 0


def cmd_project_engine_validate(args) -> int:
    root = project_path(args.dir)
    report = engine_views.validate(root, args.engine)
    lines = [f"{'OK' if report['ok'] else 'FAIL'} {args.engine}"
             f"｜{report.get('config') or '-'}"]
    for item in report.get("issues") or []:
        lines.append(f"  [error] {item['code']} {item['message']}")
    for item in report.get("warnings") or []:
        lines.append(f"  [warn] {item['code']} {item['message']}")
    emit(args, report, lines)
    return 0 if report["ok"] else 2


def cmd_project_engine_derive(args) -> int:
    root = project_path(args.dir)
    index = engine_views.derive(root, args.to, REPO, force=args.force,
                                checkpoint=args.checkpoint, quant=args.quant)
    emit(args, index, engine_views.summarize(index))
    return 0


# ---------------------------------------------------------------- 路由 refresh

ROUTE_HISTORY_REL = Path("task") / "engine-route" / "history.json"


def _write_json_pair(files: list[tuple[Path, dict]]) -> None:
    """两份配置一起写：任一份失败就回滚，避免只更新一半。"""
    backups: list[tuple[Path, bytes | None]] = []
    for path, _ in files:
        backups.append((path, path.read_bytes() if path.is_file() else None))
    try:
        for path, obj in files:
            write_json_atomic(path, obj)
    except Exception:
        for path, raw in backups:
            try:
                if raw is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(raw)
            except OSError:
                pass
        raise


def _engine_declarations(root: Path) -> dict:
    """Collect existing engine choices before any engine confirmation or refresh."""
    result = {}
    for rel in ("project.json", "task/build-config.json", "task/creative_context.json"):
        path = root / rel
        if not path.is_file():
            continue
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(doc, dict):
            raise ValueError(f"{rel}: expected object")
        if rel.endswith("creative_context.json"):
            doc = doc.get("execution") or {}
        if not isinstance(doc, dict):
            raise ValueError(f"{rel}: invalid execution declaration")
        lock = doc.get("engine_lock") or {}
        if not isinstance(lock, dict):
            raise ValueError(f"{rel}: invalid engine_lock")
        for key, raw in (("engine", doc.get("engine")), ("engine_lock.engine", lock.get("engine"))):
            value = str(raw or "").strip().lower()
            if value in engine_lock.ENGINES:
                result[f"{rel}:{key}"] = value
            elif value not in ("", "auto", "unknown"):
                raise ValueError(f"{rel}:{key}: invalid engine {value!r}")
    return result


def refresh_project_engine(root: Path, *, apply: bool = False,
                           facts: dict | None = None) -> dict:
    """重检四道门，给出推荐引擎；只有 apply=True（用户确认）才改配置。

    证据：确认写入时把「变更前后 + 四门结果 + 理由」追加到
    `task/engine-route/history.json`。未确认/取消/无变化都不写任何文件。
    """
    cfg_path = root / "task" / "build-config.json"
    cfg = read_json(cfg_path)
    if not isinstance(cfg, dict):
        raise FileNotFoundError(f"读不到工程配置: {cfg_path}")
    proj_path = root / "project.json"
    old_proj = read_json(proj_path, {}) or {}
    old_declared = str(cfg.get("engine") or "").strip().lower()
    old_engine = old_declared if old_declared in ("comfyui", "tela") else \
        str(old_proj.get("engine") or "").strip().lower()
    declarations = _engine_declarations(root)
    engines = set(declarations.values())
    if len(engines) > 1:
        raise ValueError("conflicting engine declarations; reconcile original choice, never switch: " + str(declarations))
    old_engine = next(iter(engines), "")
    lock = old_proj.get("engine_lock") if isinstance(old_proj.get("engine_lock"), dict) else {}
    old_status = engine_lock.lock_status(lock)
    if old_engine:
        return {
            "schema": "engine-refresh/v1", "project": str(root), "mode": cfg.get("mode") or "dance",
            "old_engine": old_engine, "old_declared": old_declared or "(未声明)",
            "recommended": old_engine, "changed": False, "applied": False,
            "lock_changed": False, "requires_rebuild": False, "gates": {}, "tela_ready": None,
            "reasons": ["项目已有明确 engine；refresh 不再按本机能力重新推荐"],
            "warnings": [], "error": "engine_locked" if old_status in ("CONFIRMED", "READY") else "engine_already_selected",
            "message": "项目已有引擎选择；未确认时用 project engine confirm 确认同一引擎。要换引擎请新建项目。",
        }

    if old_proj.get("scenes") or (root / "task/capability-execution-receipt.json").exists():
        raise ValueError("cannot select an initial engine for a compiled project; recover its original engine")
    mode = cfg.get("mode") or old_proj.get("mode") or "dance"
    capability = load_sibling("engine_capability")
    doc = capability.route_new_project({"mode": mode, "engine": "auto"}, REPO,
                                       facts=facts, ensure_missing=False)
    report = {
        "schema": "engine-refresh/v1", "project": str(root), "mode": mode,
        "old_engine": old_engine, "old_declared": old_declared or "(未声明)",
        "recommended": doc.get("engine") or "", "changed": False,
        "applied": False, "lock_changed": False, "requires_rebuild": False,
        "gates": doc.get("gates") or {}, "tela_ready": doc.get("tela_ready"),
        "reasons": doc.get("reasons") or [], "warnings": list(doc.get("warnings") or []),
        "error": doc.get("error") or "",
    }
    if not doc.get("engine"):
        report["error"] = report["error"] or "能力路由没有可用引擎，未修改任何配置"
        return report
    report["changed"] = report["recommended"] != old_engine
    report["needs_confirmation"] = old_status not in ("CONFIRMED", "READY")
    if not apply:
        report["message"] = ("未确认：只报告推荐，不修改配置。确认引擎与锁请加 --yes"
                             if report["needs_confirmation"] or report["changed"]
                             else "与当前引擎一致，无需修改")
        return report

    new_cfg = dict(cfg)
    new_cfg["engine"] = report["recommended"]
    new_cfg["engine_route"] = doc
    new_cfg["engine_selected_by"] = "capability_route_confirmed"
    new_cfg["engine_lock"] = engine_lock.confirm_lock(
        lock, engine=report["recommended"],
        selected_by="capability_route_confirmed",
        reason="用户通过 project engine refresh --yes 确认能力路由",
        capability=engine_lock.capability_snapshot(report["recommended"]))
    files: list[tuple[Path, dict]] = [(cfg_path, new_cfg)]
    new_proj = None
    if old_proj:
        new_proj = dict(old_proj)
        new_proj["engine"] = report["recommended"]
        new_proj["engine_route"] = doc
        engine_lock.attach_to_project(new_proj, new_cfg["engine_lock"])
        policy = dict(new_proj.get("engine_policy") or {})
        policy["preference"] = report["recommended"]
        policy["fallback"] = "none"
        policy["allow_automatic_fallback"] = False
        new_proj["engine_policy"] = policy
        files.append((proj_path, new_proj))
    # engine-views.json 的 active_engine 必须跟配置一起改，否则 project run
    # 会按旧 active_engine 选 --config，出现「配置说 tela、实际跑 comfyui」。
    index_path = root / engine_views.INDEX_NAME
    index_doc = read_json(index_path, None)
    if isinstance(index_doc, dict):
        index_doc = dict(index_doc)
        index_doc["active_engine"] = report["recommended"]
        files.append((index_path, index_doc))

    _write_json_pair(files)
    history = read_json(root / ROUTE_HISTORY_REL, {}) or {}
    if not isinstance(history, dict):
        history = {}
    history.setdefault("schema", "engine-route-history/v1")
    history.setdefault("entries", [])
    history["entries"].append({
        "at": now(), "mode": mode,
        "before": {"engine": old_engine, "declared": old_declared or None,
                   "status": old_status,
                   "config_engine": cfg.get("engine"),
                   "project_engine": old_proj.get("engine")},
        "after": {"engine": report["recommended"],
                  "status": new_cfg["engine_lock"].get("status"),
                  "config_engine": new_cfg.get("engine"),
                  "project_engine": (new_proj.get("engine") if old_proj else None)},
        "source": doc.get("source"), "gates": doc.get("gates") or {},
        "tela_ready": doc.get("tela_ready"), "reasons": doc.get("reasons") or [],
        "warnings": doc.get("warnings") or [], "confirmed_by": "cli:--yes",
    })
    write_json_atomic(root / ROUTE_HISTORY_REL, history)

    report.update({"applied": True, "lock_changed": True,
                   "requires_rebuild": bool(report["changed"]),
                   "history": str(root / ROUTE_HISTORY_REL),
                   "warnings": report["warnings"] + [
                       "引擎锁已确认为 CONFIRMED；"
                       + ("配置与 active_engine 已同步更新，执行配置/视图内容要等下次构建刷新，"
                          "在此之前不要直接生成" if report["changed"]
                          else "引擎未变，但锁状态已从自动路由提升为可执行")]})
    return report


def confirm_project_engine(root: Path, *, reason: str = "", requested_engine: str | None = None) -> dict:
    """把自动路由留下的 PROVISIONAL 锁提升为可执行的 CONFIRMED。

    只能由用户显式调用（CLI 子命令本身就是确认动作）。Tela 会重新跑四道
    能力门；能力已不满足时拒绝确认，不用旧快照冒充当前可用。写入
    build-config.json / project.json / creative_context.json 三处锁，并追加
    路由历史，避免构建、运行、设计三份账本各说各话。
    """
    cfg_path = root / "task" / "build-config.json"
    proj_path = root / "project.json"
    cfg = read_json(cfg_path, {}) or {}
    proj = read_json(proj_path, {}) or {}
    if not isinstance(cfg, dict) or not cfg:
        return {"schema": "engine-confirm/v1", "project": str(root), "ok": False,
                "error": "build_config_missing", "message": f"读不到工程配置: {cfg_path}"}
    declarations = _engine_declarations(root)
    engines = set(declarations.values())
    if len(engines) > 1:
        return {"schema": "engine-confirm/v1", "project": str(root), "ok": False,
                "error": "engine_conflict", "declarations": declarations,
                "message": "引擎声明冲突；恢复原选择，不允许中途切换"}
    existing = next(iter(engines), None)
    if requested_engine and requested_engine not in engine_lock.ENGINES:
        raise ValueError("invalid requested engine")
    if existing and requested_engine and requested_engine != existing:
        return {"schema": "engine-confirm/v1", "project": str(root), "ok": False,
                "error": "engine_switch_forbidden", "engine": existing,
                "message": "已有引擎选择，不能换引擎；另建工程"}
    engine = existing or requested_engine
    initial = existing is None
    if engine not in engine_lock.ENGINES:
        return {"schema": "engine-confirm/v1", "project": str(root), "ok": False,
                "error": "engine_unresolved",
                "message": "工程尚未选择引擎；用户确认后加 --engine comfyui 或 --engine tela 首次锁定"}
    if initial and (not proj_path.is_file() or not (root / "project.manifest.json").is_file()
                    or proj.get("scenes") or (root / "task/capability-execution-receipt.json").exists()
                    or (root / "task/capability-discovery.json").exists()):
        return {"schema": "engine-confirm/v1", "project": str(root), "ok": False,
                "error": "initial_selection_not_safe",
                "message": "只允许尚未选择引擎的新工程骨架首次锁定；已有执行证据须恢复原引擎"}
    old_lock = proj.get("engine_lock") if isinstance(proj.get("engine_lock"), dict) else {}
    if not old_lock and isinstance(cfg.get("engine_lock"), dict):
        old_lock = cfg["engine_lock"]
    old_status = engine_lock.lock_status(old_lock)
    if not initial and engine_lock.can_run(old_lock)[0] and old_lock.get("engine") == engine:
        report = engine_lock.inspect_sources(project=proj_path, build_config=cfg_path,
                                             creative_context=root / "task/creative_context.json",
                                             require_locked=True)
        if report["engine"] != engine:
            return {"schema": "engine-confirm/v1", "project": str(root), "ok": False,
                    "error": "engine_lock_inconsistent", "engine": engine,
                    "reasons": report["reasons"],
                    "message": "已有确认锁，但其他声明缺失或无效；恢复原锁记录，不得重新选择引擎"}
        return {"schema": "engine-confirm/v1", "project": str(root), "ok": True,
                "changed": False, "engine": engine, "status": old_status,
                "message": "工程各处引擎锁已确认，无需重复确认"}

    gates: dict = {}
    warnings: list[str] = []
    if engine == "tela":
        try:
            import engine_capability
            mode = str(cfg.get("mode") or proj.get("mode") or "dance")
            facts = engine_capability.collect_facts(REPO, mode, ensure_missing=False)
            gate_doc = engine_capability.evaluate_gates(facts)
            gates = gate_doc.get("gates") or {}
            if not gate_doc.get("tela_ready") and not facts.get("probe_disabled"):
                failed = [f"{k}: {v.get('reason') or '未通过'}"
                          for k, v in gates.items() if not v.get("ok")]
                return {"schema": "engine-confirm/v1", "project": str(root), "ok": False,
                        "engine": engine, "status": old_status, "gates": gates,
                        "error": "tela_not_ready",
                        "message": "Tela 当前能力门未通过，不能确认锁定：" + "；".join(failed)
                                   + "。请修复 Tela 后重试，或新建工程改用 ComfyUI"}
            if facts.get("probe_disabled"):
                warnings.append("H3AV_DISABLE_TELA_PROBE=1：Tela 能力未验证，按声明确认")
        except Exception as exc:  # noqa: BLE001 — 探测坏了不能假装通过
            return {"schema": "engine-confirm/v1", "project": str(root), "ok": False,
                    "engine": engine, "status": old_status,
                    "error": "capability_unavailable",
                    "message": f"无法验证 Tela 能力（{type(exc).__name__}: {exc}），不能确认锁定"}

    cap = engine_lock.capability_snapshot(
        engine, engine_version=str(old_lock.get("engine_version") or ""))
    selected_by = "user_explicit" if initial else "capability_route_confirmed"
    lock = (engine_lock.build_lock(engine, selected_by=selected_by,
                                   reason=reason or "用户首次明确选择引擎", capability=cap)
            if initial else engine_lock.confirm_lock(
                old_lock, engine=engine, selected_by=selected_by,
                reason=reason or "用户确认原引擎选择；不代表生成授权", capability=cap))
    cfg["engine"] = engine
    cfg["engine_selected_by"] = selected_by
    cfg["engine_lock"] = lock
    if initial:
        cfg["engine_route"] = {"schema": "engine-route/v1", "engine": engine,
                               "source": selected_by, "reasons": [lock["reason"]],
                               "gates": gates, "warnings": warnings, "ask_user": False}
    files: list[tuple[Path, dict]] = [(cfg_path, cfg)]
    if proj_path.is_file() and isinstance(proj, dict) and proj:
        proj["engine"] = engine
        engine_lock.attach_to_project(proj, lock)
        if initial:
            proj["engine_route"] = cfg["engine_route"]
            proj["engine_policy"] = {"preference": engine, "fallback": "none",
                                     "allow_automatic_fallback": False}
        files.append((proj_path, proj))

    _write_json_pair(files)

    history_path = root / ROUTE_HISTORY_REL
    history = read_json(history_path, {}) or {}
    if not isinstance(history, dict):
        history = {}
    history.setdefault("schema", "engine-route-history/v1")
    history.setdefault("entries", [])
    history["entries"].append({
        "at": now(), "mode": cfg.get("mode") or proj.get("mode") or "dance",
        "before": {"engine": existing, "status": old_status,
                   "selected_by": old_lock.get("selected_by")},
        "after": {"engine": engine, "status": lock.get("status"),
                  "selected_by": lock.get("selected_by")},
        "source": selected_by,
        "gates": gates, "tela_ready": all(v.get("ok") for v in gates.values()) if gates else None,
        "reasons": [lock["reason"]], "warnings": warnings,
        "confirmed_by": "cli:project-engine-confirm",
    })
    write_json_atomic(history_path, history)
    return {"schema": "engine-confirm/v1", "project": str(root), "ok": True,
            "changed": True, "engine": engine, "status": lock.get("status"),
            "gates": gates, "warnings": warnings,
            "history": str(history_path),
            "message": "引擎锁已确认；正式生成前仍需完成构建与阶段门禁"}


def cmd_project_engine_confirm(args) -> int:
    root = project_path(args.dir)
    report = confirm_project_engine(root, reason=str(args.reason or ""), requested_engine=args.engine)
    lines = [f"引擎确认｜{root.name}"]
    if report.get("ok"):
        lines += [f"  引擎：{report.get('engine')}",
                  f"  锁状态：{report.get('status')}",
                  f"  变更：{'是' if report.get('changed') else '否'}"]
        for name, gate in (report.get("gates") or {}).items():
            lines.append(f"  [{'ok' if gate.get('ok') else 'fail'}] {name}"
                         f"：{gate.get('detail') or gate.get('reason') or '-'}")
        for warn in report.get("warnings") or []:
            lines.append(f"  [warn] {warn}")
    else:
        lines.append(f"  [error] {report.get('error')}：{report.get('message')}")
        for name, gate in (report.get("gates") or {}).items():
            lines.append(f"  [{'ok' if gate.get('ok') else 'fail'}] {name}"
                         f"：{gate.get('detail') or gate.get('reason') or '-'}")
    emit(args, report, lines)
    return 0 if report.get("ok") else 2


def cmd_project_engine_refresh(args) -> int:
    root = project_path(args.dir)
    report = refresh_project_engine(root, apply=bool(args.yes))
    gates = report.get("gates") or {}
    lines = [
        f"引擎 refresh｜{root.name}",
        f"  原引擎 {report['old_engine']}（{report['old_declared']}）"
        f" → 推荐 {report['recommended'] or '无'}",
    ]
    for name in ("runtime", "hardware", "weights", "templates"):
        g = gates.get(name) or {}
        lines.append(f"  [{'ok' if g.get('ok') else 'fail'}] {name}"
                     f"：{g.get('detail') or g.get('reason') or '-'}")
    for why in report.get("reasons") or []:
        lines.append(f"  · {why}")
    if report.get("error"):
        lines.append(f"  [error] {report['error']}")
    elif report.get("applied"):
        if report.get("changed"):
            lines.append(f"  结论：已更新配置并确认引擎锁（history {report.get('history')}），请重新构建")
        else:
            lines.append(f"  结论：引擎未变，锁已确认为 CONFIRMED（history {report.get('history')}）")
    elif report.get("needs_confirmation"):
        lines.append("  结论：引擎锁仍是自动路由结果；确认请加 --yes")
    elif not report["changed"]:
        lines.append("  结论：与当前引擎一致，无需修改")
    else:
        lines.append("  结论：仅报告，未修改。确认变更请加 --yes")
    for warn in report.get("warnings") or []:
        lines.append(f"  [warn] {warn}")
    emit(args, report, lines)
    return 0 if not report.get("error") else 3


def cmd_engines(args) -> int:
    """扫描本机出片工具；找不到也返回 JSON，不抛异常。"""
    scan = load_sibling("engine_scan")
    if getattr(args, "engines_cmd", "") == "set":
        data = scan.save_config(comfyui_root=getattr(args, "comfyui_root", None),
                                tela_bin=getattr(args, "tela_bin", None),
                                tela_models=getattr(args, "tela_models", None))
        lines = [f"已保存到 {scan.config_file()}"]
        for key in ("comfyui_root", "tela_bin", "tela_models"):
            lines.append(f"  {key} = {data.get(key) or '（未设置）'}")
        emit(args, data, lines)
        return 0
    result = scan.scan(getattr(args, "project", None),
                       probe_runtime=not getattr(args, "no_runtime", False))
    emit(args, result, scan.summarize(result))
    return 0


def cmd_project_backup(args) -> int:
    root = project_path(args.dir)
    result = project_backup.backup(root, out=args.out,
                                   include_cache=args.include_cache,
                                   allow_running=args.allow_running)
    lines = [f"OK 备份 {result['files']} 个文件 -> {result['backup']}"]
    lines += ["  " + x for x in project_backup.summarize_manifest(result["manifest"])]
    emit(args, result, lines)
    return 0


def cmd_project_restore(args) -> int:
    result = project_backup.restore(Path(args.archive), Path(args.to),
                                    force=args.force)
    if not args.no_register:
        register_project(Path(result["restored"]))
    lines = [f"OK 还原 {result['files']} 个文件 -> {result['restored']}"]
    if not args.no_register:
        lines.append("  已重新登记工程")
    emit(args, result, lines)
    return 0


def cmd_project_inspect(args) -> int:
    result = project_backup.inspect(Path(args.archive))
    lines = [f"备份 {result['files']} 个文件｜{result['backup']}"]
    lines += ["  " + x for x in project_backup.summarize_manifest(result["manifest"])]
    emit(args, result, lines)
    return 0


def cmd_assets(args) -> int:
    project = project_path(args.dir)
    if not any((project / rel).is_file() for rel in (
            "project.json", "task/build-config.json",
            "task/drama/drama-plan.json", "task/common/asset-registry.json")):
        raise ValueError(f"不是工程目录（缺 project.json）：{project}")
    if args.sub == "needs":
        import asset_requirements
        plan = asset_requirements.load_plan(project, args.plan)
        doc = asset_requirements.summary(project, plan)
        summary = doc.get("summary") or {}
        lines = [
            f"资产需求 {doc['status']}｜需求 {summary.get('required', 0)}"
            f"｜已覆盖 {summary.get('covered', 0)}｜缺口 {summary.get('gaps', 0)}"
            f"（生成 {summary.get('needs_generation', 0)} / 复核 {summary.get('needs_review', 0)}）"
        ]
        for req in doc.get("requirements") or []:
            if req.get("status") == "covered":
                lines.append(f"  OK  {req['requirement_id']} -> {', '.join(req.get('matched_asset_ids') or [])}")
                for warn in req.get("derived_changed") or []:
                    lines.append(
                        f"      注意：{warn.get('asset_id')} 派生自 {warn.get('derived_from')}，"
                        f"该来源内容已变化；请导演判断此视角是否仍适用（不自动废弃）。")
            else:
                detail = req.get("gap") or "gap"
                if req.get("gap_detail"):
                    detail += " [" + ", ".join(req["gap_detail"][:4]) + "]"
                lines.append(f"  GAP {req['requirement_id']} ({req['kind']} -> {req.get('asset_id')}) "
                             f"[{req.get('action')}] {detail}")
                if req.get("prompt_file"):
                    lines.append(f"      提示词：{req['prompt_file']}")
        emit(args, doc, lines)
        return 0
    if args.sub == "fulfill":
        import asset_requirements
        plan = asset_requirements.load_plan(project, args.plan) if args.plan else None
        dims = [x.strip() for x in (args.dimensions or "").split(",") if x.strip()]
        jobs = [x.strip() for x in (args.jobs or "").split(",") if x.strip()]
        viewpoint = _json_cli_value(getattr(args, "viewpoint", ""))
        result = asset_requirements.fulfill(
            project, args.requirement, args.file,
            asset_id=args.asset_id or None, role=args.role or None,
            dimensions=dims or None, controls=args.control or None,
            preserve=args.preserve or None, forbid=args.forbid or None,
            approve=args.approve, jobs=jobs or None, plan=plan,
            view_role=getattr(args, "view_role", "") or None,
            view_id=getattr(args, "view_id", "") or None,
            viewpoint=viewpoint)
        asset = result["asset"]
        ref = result["reference_map"]
        lines = [f"OK {asset['asset_id']} -> {asset['path']} ({asset['asset_type']}, {asset['approval'].get('status')})",
                 f"  参考图槽位 {ref['label']} · {ref['role']} · scope={ref['effective_scope']}"]
        if asset.get("view_role"):
            lines.append("  场景视角 " + str(asset["view_role"])
                         + (f":{asset['view_id']}" if asset.get("view_id") else ""))
        if not args.approve:
            lines.append("  当前为 draft 登记；需要 approved 状态的资产再用 fulfill --approve 登记（不存在预览确认阶段）。")
        emit(args, result, lines)
        return 0
    if args.sub == "reclassify-view":
        import asset_requirements
        plan = asset_requirements.load_plan(project, args.plan) if args.plan else None
        viewpoint = _json_cli_value(getattr(args, "viewpoint", ""))
        result = asset_requirements.reclassify_view(
            project, args.asset_id, args.view_role,
            view_id=getattr(args, "view_id", "") or None,
            viewpoint=viewpoint, plan=plan)
        emit(args, result, [
            f"OK {result['asset_id']} view_role={result['view_role']}"
            + (f":{result['view_id']}" if result.get("view_id") else "")
            + "（asset_id、文件与哈希保持不变）"])
        return 0
    if args.sub == "produce":
        import asset_requirements
        plan = asset_requirements.load_plan(project, args.plan)
        doc = asset_requirements.summary(project, plan)
        req = next((r for r in doc.get("requirements") or []
                    if r.get("requirement_id") == args.requirement or
                    (r.get("asset_id") == args.requirement and r.get("kind") in ("character_state", "prop_state"))),
                   None)
        if req is None:
            raise ValueError(f"unknown asset requirement: {args.requirement!r}")
        prompt_rel = args.prompt_file or req.get("prompt_file")
        if not prompt_rel:
            raise ValueError(f"requirement {args.requirement} has no prompt file; pass --prompt-file")
        prompt_path = Path(prompt_rel).expanduser()
        if not prompt_path.is_absolute():
            prompt_path = project / prompt_path
        if not prompt_path.is_file() or not prompt_path.read_text(encoding="utf-8-sig").strip():
            raise ValueError(f"生图提示词不存在或为空：{prompt_path}（先按资产设计写好提示词）")
        refs = []
        for image in list(args.image or []) + list(req.get("reference_images") or []):
            p = Path(image).expanduser()
            if not p.is_absolute():
                p = project / p
            if not p.is_file():
                raise ValueError(f"参考图不存在：{image}")
            rel = str(p.resolve())
            if rel not in refs:
                refs.append(rel)
        if len(refs) > 16:
            raise ValueError("参考图最多 16 张")
        if req.get("depends_on_requirement_id") and not req.get("reference_images"):
            raise ValueError(
                f"{req['requirement_id']} 需从主视角参考派生，但 {req['depends_on_requirement_id']} 尚未有已登记资产；"
                "请先完成并 fulfill 主视角，再生成反打/补充视角")
        # production_authorized_by_default 是唯一默认授权策略权威；其余视角/道具/状态图需显式授权。
        default_authorized = asset_requirements.production_authorized_by_default(
            req.get("kind"), req.get("view_role"))
        if not args.authorized and not args.dry_run and not default_authorized:
            raise ValueError("已显式投影的角色身份图与显式声明的关键帧/分镜按默认授权策略处理；场景视角图（含主视角/反打/补充）及道具/状态图需在授权范围内传 --authorized")
        out_dir = args.out_dir or f"assets/candidates/{asset_requirements.prompt_slug(req['requirement_id'])}"
        argv = ["--prompt-file", str(prompt_path), "--out-dir", out_dir,
                "--asset-role", args.asset_role or req.get("asset_role") or "character_sheet",
                "--count", str(args.count)]
        if args.seed is not None:
            argv += ["--seed", str(args.seed)]
        if args.base:
            argv += ["--base", args.base]
        if args.timeout is not None:
            argv += ["--timeout", str(args.timeout)]
        if args.canvas_empty:
            argv.append("--canvas-empty")
        aspect = args.aspect_ratio
        if not aspect and req.get("asset_role") in ("shot_entry", "shot_exit", "still_keyframe",
                                                     "storyboard_lineart", "action_storyboard"):
            project_doc = read_json(project / "project.json", {}) or {}
            aspect = (project_doc.get("output") or {}).get("aspect_ratio")
        if aspect:
            argv += ["--aspect-ratio", aspect]
        if args.workflow_out:
            argv += ["--workflow-out", args.workflow_out]
        for image in refs:
            argv += ["--image", image]
        view_args = ""
        if req.get("view_role"):
            view_args = f' --view-role {req["view_role"]}'
            if req.get("view_id"):
                view_args += f' --view-id {req["view_id"]}'
        payload = {
            "schema_version": "drama-asset-production-command/v1",
            "status": "DRY_RUN" if args.dry_run else "GENERATING",
            "requirement": req,
            "argv": argv,
            "authorized": bool(args.authorized) or default_authorized,
            "authorized_by_default": default_authorized,
            "dry_run": bool(args.dry_run),
            "next": (f'"{sys.executable}" "{REPO / "scripts/h3av.py"}" assets fulfill "{project}" '
                     f'--requirement "{req["requirement_id"]}" --file "<PRODUCED_IMAGE>"{view_args} --approve'),
        }
        if args.dry_run:
            hint = ("本项需求默认自动生成：去掉 --dry-run 即可直接执行；选定图后用 assets fulfill 登记绑定。"
                    if default_authorized else
                    "确认用户授权后加 --authorized 执行；选定图后用 assets fulfill 登记绑定。")
            emit(args, payload, ["DRY_RUN 未生成：" + json.dumps(argv, ensure_ascii=False), hint])
            return 0
        import gen_image
        rc = gen_image.main(argv)
        payload.update(status="GENERATED" if rc == 0 else "FAILED", returncode=rc,
                       candidates_dir=str(Path(out_dir) if Path(out_dir).is_absolute() else project / out_dir))
        emit(args, payload, [f"生成结束（rc={rc}）：{payload['candidates_dir']}",
                             f"选定后用：{payload['next']}"])
        return rc
    if args.sub == "add":
        if args.file:
            result = asset_manager.import_file(
                project, Path(args.file), kind=args.kind, asset_id=args.asset_id)
        else:
            result = asset_manager.import_url(
                project, args.url, kind=args.kind, asset_id=args.asset_id,
                max_bytes=max(1, args.max_mb) * 1024 * 1024)
        asset = result["asset"]
        suffix = "（已存在，复用）" if result.get("duplicate") else ""
        emit(args, result,
             [f"OK {asset['asset_id']} {asset['kind']} -> {asset['path']}{suffix}"])
        return 0
    if args.sub == "list":
        assets = asset_manager.list_assets(project)
        lines = [f"素材 {len(assets)} 个｜{project}"]
        for item in assets:
            lines.append(f"  {item['asset_id']}｜{item['kind']}｜{item['path']}"
                         f"｜{item.get('size', 0)} B")
        emit(args, {"schema_version": asset_manager.SCHEMA_VERSION,
                    "assets": assets}, lines)
        return 0
    result = asset_manager.remove_asset(project, args.asset_id,
                                        delete_file=args.delete_file)
    emit(args, result,
         [f"已移除 {args.asset_id}"
          + ("，并删除实体文件" if result["deleted_file"] else "")])
    return 0


def _repair_navigation(doc, plan, command, qproject):
    """Use actual checker issues to locate repairs; never declare an AI review done."""
    accessible = {row["path"] for row in plan["current"] + plan["on_demand"]}
    stage = plan["stage"]
    rows = []
    for issue in doc["issues"]:
        code = issue["code"]
        sources = []
        if issue.get("schema_path"):
            sources.append(issue["schema_path"])
        if code.startswith("E_CAPABILITY_"):
            sources.extend(["references/generation-strategy-guide.md", "core/abstraction/capability-catalog.json"])
            repair = "核对实际 Job 请求、真实引擎/工作流文件及绑定；修复真实技术输入后由 task advance 自动刷新能力派生快照，不要手工改哈希或决策 JSON。"
        elif code.startswith(("E_SHOT_", "E_DIALOGUE_", "E_CONTINUITY_")):
            sources.extend(["core/quality/h3-prompt-integrity.md", "references/generation-continuity-policy.md"])
            repair = "从实际导演时间轴与参考权责回查，不为通过格式检查擅自改创作设计。"
        elif code.endswith("_NOT_RUN") or code in ("E_GATE_DEPS_MISSING", "E_SCHEMA_UNAVAILABLE"):
            repair = "检查未完成；恢复依赖、检查器或输入后重新检查，不得放行。"
        else:
            repair = issue["action"]
            if issue.get("artifact_id"):
                sources.append("core/quality/route-units.json")
        refs = []
        for path in dict.fromkeys(sources):
            if not (REPO / path).is_file():
                continue
            ref = {"path": path}
            if path in accessible and plan.get("route") == "galgame":
                ref["read_outline"] = f'{command} reading page --skill galgame-director --path "{path}" --outline'
            elif path in accessible:
                ref["read_outline"] = (f'{command} reading page --project {qproject} '
                                       f'--stage {stage} --path "{path}" --outline')
            else:
                ref["note"] = "直接打开仓库原文；不冒充当前阶段阅读页。"
            refs.append(ref)
        rows.append({"code": code, "artifact_path": issue.get("artifact_path", issue.get("path")),
                     "field_path": issue.get("field_path"), "reason": issue["reason"],
                     "producer": issue.get("producer"), "repair": repair, "sources": refs})
    return {"status": "REPAIR_GUIDANCE_ONLY", "items": rows,
            "recheck": doc["next_query"], "note": "只读修复导航，不自动改产物、审批、哈希或导演取舍。"}


RECOVERY_VALUE_BYTES = 16384
RECOVERY_FILE_BYTES = 2 * 1024 * 1024


def recovery_context(project: Path, route, *, max_bytes=RECOVERY_VALUE_BYTES):
    """Read-only projection of project authority; no second state store.

    Project declarations are not verified simply because they were recovered.
    Large sections are linked at their real paths rather than silently summarized.
    No source media, private library, arbitrary paths or conversation history is read.
    """
    if not 1 <= max_bytes <= RECOVERY_VALUE_BYTES:
        raise ValueError("invalid recovery byte budget")
    project = Path(project).resolve()
    sections, problems = {}, []
    used = 0

    def load(rel, *, jsonl=False):
        path = project / rel
        try:
            path.resolve().relative_to(project)
            if not path.exists():
                return "ABSENT", None
            if not path.is_file():
                raise ValueError("expected a project file")
            with path.open("rb") as fh:
                raw = fh.read(RECOVERY_FILE_BYTES + 1)
            if len(raw) > RECOVERY_FILE_BYTES:
                return "REQUIRES_READ", None
            text = raw.decode("utf-8-sig")
            value = ([json.loads(line) for line in text.splitlines() if line.strip()]
                     if jsonl else json.loads(text))
            if not jsonl and not isinstance(value, dict):
                raise ValueError("expected JSON object")
            return "RECORDED_UNVERIFIED", value
        except (OSError, ValueError, TypeError) as exc:
            problems.append({"path": rel, "reason": str(exc)})
            return "UNREADABLE", None

    def section(name, rel, field, state, value, *, array=False):
        nonlocal used
        row = {"path": rel, "field": field, "state": state}
        if state == "RECORDED_UNVERIFIED":
            if value is None:
                row["state"] = "NOT_DECLARED"
            elif array and not isinstance(value, list):
                row["state"] = "UNREADABLE"
                problems.append({"path": rel, "reason": f"{field}: expected array"})
            else:
                size = len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
                if size <= max_bytes - used:
                    row["value"] = value
                    used += size
                    if isinstance(value, list) and not value:
                        row["state"] = "EMPTY_DECLARATION"
                else:
                    row["state"] = "REQUIRES_READ"
                    if isinstance(value, list):
                        row["record_count"] = len(value)
        sections[name] = row

    cc_rel = "task/creative_context.json"
    mf_rel = "project.manifest.json"
    cc_state, cc = load(cc_rel)
    mf_state, mf = load(mf_rel)
    cc, mf = cc or {}, mf or {}
    # Exact requirement statements/evidence have first claim on the budget.
    # Empty/missing requirements do not prove the user had no requirements.
    section("user_requirements", cc_rel, "/user_requirements", cc_state,
            cc.get("user_requirements"), array=True)
    section("task_declaration", cc_rel, "/task", cc_state, cc.get("task"))
    section("participation", cc_rel, "/participation", cc_state, cc.get("participation"))
    section("source_declarations", cc_rel, "/sources", cc_state, cc.get("sources"))
    identity = {key: mf[key] for key in ("project_id", "display_name", "mode", "delivery_scope",
                                       "parent_project_id") if key in mf}
    section("project_identity", mf_rel, "identity fields", mf_state, identity)
    section("historical_confirmations", mf_rel, "/user_confirmations", mf_state,
            mf.get("user_confirmations"), array=True)
    section("source_inputs", mf_rel, "/source_inputs", mf_state, mf.get("source_inputs"), array=True)
    lock = (cc.get("computed") or {}).get("lock") if isinstance(cc.get("computed"), dict) else None
    section("recorded_context_lock", cc_rel, "/computed/lock", cc_state, lock)
    for name, rel, jsonl in (
        ("major_decisions", "task/common/decisions.jsonl", True),
    ):
        state, value = load(rel, jsonl=jsonl)
        section(name, rel, "entire file", state, value, array=jsonl)

    # Index only registered route artifacts. Do not infer authority from a
    # random filename or recurse into user assets. Existence is not validity.
    contract = json.loads((REPO / "core/quality/route-units.json").read_text(encoding="utf-8"))
    entries = contract["routes"].get(route, {}).get("artifact_contract", {})
    artifacts = []
    for aid, entry in entries.items():
        rel = entry.get("path", "")
        if not rel or aid in ("creative_context", "decisions"):
            continue
        if route == "galgame" and aid == "canon_ledger":
            artifacts.append({"artifact_id": aid, "path": "task/galgame/story-master.json",
                              "field": "/source/canon_ledger", "state": "INDIRECT_READ_REQUIRED",
                              "type": entry.get("type"), "schema": entry.get("schema"),
                              "depends_on": entry.get("depends_on", [])})
            continue
        path = project / rel
        try:
            path.resolve().relative_to(project)
            if "*" in rel or "<JOB>" in rel:
                state = "PATTERN_READ_REQUIRED"
            elif path.is_file() or path.is_dir():
                state = "PRESENT_UNVERIFIED"
            else:
                state = "ABSENT"
        except (OSError, ValueError):
            state = "UNREADABLE"
        artifacts.append({"artifact_id": aid, "path": rel, "state": state,
                          "type": entry.get("type"), "schema": entry.get("schema"),
                          "depends_on": entry.get("depends_on", [])})
    required_reads = [{"path": row["path"], "field": row["field"], "reason": row["state"]}
                      for row in sections.values() if row["state"] in ("REQUIRES_READ", "UNREADABLE")]
    return {"status": "PARTIAL" if required_reads or problems else "PROJECT_DECLARATIONS",
            "sections": sections, "artifacts": artifacts, "required_reads": required_reads,
            "problems": problems, "value_bytes": used, "value_byte_budget": max_bytes}


def _drama_audio_probe(project):
    """Run read-only audio direction/timing/produce preview for task advance context."""
    plan_path = Path(project) / "task/drama/drama-plan.json"
    if not plan_path.is_file():
        return {"status": "NOT_READY", "reason": "missing task/drama/drama-plan.json"}
    try:
        import audio_production as ap
        plan = ap.read(plan_path)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return {"status": "NOT_RUN", "reason": f"drama plan unreadable: {exc}"[:240]}
    result = {"status": "READ", "engine": None, "contract": None,
              "direct": None, "timing": None, "produce": None}
    try:
        import contract_service as cs
        validated = cs.validate_artifact(project, "drama", "drama_plan")
        validated_issues = validated.get("issues") or []
        result["contract"] = {
            "state": validated.get("state"),
            "issue_count": len(validated_issues),
            "issues": [{k: row.get(k) for k in ("code", "path", "reason") if row.get(k) is not None}
                       for row in validated_issues[:4]],
        }
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        result["contract"] = {"state": "NOT_RUN", "reason": str(exc)[:240]}
    try:
        direct = ap.direct(project, plan)
        result["engine"] = direct.get("engine")
        result["direct"] = {
            "strategy": direct.get("strategy"),
            "explicit": direct.get("explicit"),
            "transport": direct.get("transport"),
            "unbound_lines": direct.get("unbound_lines", []),
            "voices": direct.get("voices", []),
            "layers": direct.get("layers", []),
            "next_step": direct.get("next_step"),
        }
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        result["direct"] = {"status": "NOT_RUN", "reason": str(exc)[:240]}
    try:
        timing = ap.timing(project, plan)
        result["timing"] = {
            "needs_revision": bool(timing.get("needs_revision")),
            "lines": [{k: row.get(k) for k in
                       ("line_id", "status", "scene_id", "event_id", "delta_seconds") if row.get(k) is not None}
                      for row in timing.get("lines", [])],
        }
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError) as exc:
        result["timing"] = {"status": "NOT_RUN", "reason": str(exc)[:240]}
    try:
        import audio_batch
        produce = audio_batch.produce(project, argparse.Namespace(
            min_free_mb=0, backend=[], execute=False))
        result["produce"] = {
            "status": produce.get("status"),
            "queue_order": produce.get("queue_order", []),
            "unique_pending": produce.get("unique_pending", 0),
            "items": [{k: row.get(k) for k in
                       ("kind", "backend", "line", "event", "status", "error") if row.get(k) is not None}
                      for row in produce.get("items", [])],
        }
    except (OSError, ValueError, TypeError, KeyError) as exc:
        result["produce"] = {"status": "NOT_RUN", "reason": str(exc)[:240]}
    return result




def _capability_sync_probe(project):
    """Refresh capability facts/config after decisions exist; never invent decisions."""
    project = Path(project)
    if not (project / "task/capability-requests.json").is_file():
        return {"status": "NOT_READY", "reason": "missing task/capability-requests.json"}
    try:
        import capability_engine as ce
        synced = ce.sync(project, generate_config=True)
    except Exception as exc:  # noqa: BLE001 — probe must never crash task advance on GenError
        return {"status": "NOT_RUN", "reason": str(exc)[:300]}
    issues = synced.get("issues") or []
    summary = {key: synced.get(key) for key in
               ("status", "updated", "discovery_sha256", "summary", "root_causes", "next")
               if synced.get(key) is not None}
    summary["issue_count"] = len(issues)
    summary_issues = []
    for row in issues[:4]:
        if isinstance(row, dict):
            summary_issues.append({"code": row.get("code"),
                                   "reason": str(row.get("reason") or row)[:220]})
        else:
            summary_issues.append(str(row)[:220])
    summary["issues"] = summary_issues
    return summary


def _attach_recovery(project, doc, lines, metadata_only, section, brief, as_json):
    if (metadata_only or section not in (None, "recovery")
            or (brief and not section)):
        return
    try:
        result = recovery_context(project, doc.get("route"))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        result = {"status": "NOT_RUN", "note": str(exc)}
    doc["recovery_context"] = result
    if not as_json:
        note = result.get("note")
        lines.append("工程恢复：" + result["status"] + (" — " + note if note else ""))
        for name, row in result.get("sections", {}).items():
            lines.append(f"  {name} · {row['path']} · {row['state']}")
            if "value" in row:
                lines.append(json.dumps(row["value"], ensure_ascii=False))
        for row in result.get("artifacts", []):
            lines.append(f"  {row['artifact_id']} · {row['path']} · {row['state']}")


def _next_payload(doc, section, brief):
    """Put action and bounded retrieval instructions before large evidence objects."""
    commands = doc.get("commands") or {}
    context = doc.get("stage_context") or {}
    recovery = doc.get("recovery_context") or {}
    query = doc.get("next_query")
    section_queries = {key: query + " --section " + key for key in
                       ("recovery", "sources", "repair", "capabilities", "review")} if query else {}
    head = {
        "action": doc.get("action"), "route": doc.get("route"), "stage": doc.get("stage"),
        "scope": doc.get("delivery_scope"), "director": doc.get("director"),
        **({"writing": doc["writing"]} if doc.get("writing") and (brief or section == "capabilities") else {}),
        **({"creative_handoff": doc["creative_handoff"]} if doc.get("creative_handoff") else {}),
        **({"creative_brief": doc["creative_brief"]} if doc.get("creative_brief") else {}),
        **({"performance_audio": doc["performance_audio"]} if doc.get("performance_audio") else {}),
        "required_outputs": doc.get("required_outputs", []),
        "issues": [{"code": x.get("code"), "path": x.get("path")} for x in doc.get("issues", [])[:6]],
        "more_issues": max(0, len(doc.get("issues", [])) - 6),
        "recovery_status": recovery.get("status"),
        "required_recovery_reads": list(dict.fromkeys(x["path"] for x in recovery.get("required_reads", []))),
        "source_status": context.get("status"),
        "current_sources": [x["path"] for x in doc.get("materials", [])],
        "focus_sources": [x["path"] for x in doc.get("focus_sources", [])],
        "incomplete_sources": context.get("incomplete_sources", []),
        "commands": {k: commands[k] for k in ("reading_plan", "knowledge_browse", "dance_job", "drama_job",
                                             "segment_context", "scene_context", "capabilities", "check", "recheck",
                                             "dance_seams", "film_review", "merged_seams")
                     if k in commands},
        "section_queries": section_queries,
        "read_source": commands.get("read_source"),
        "action_detail": {k: doc[k] for k in ("guide", "status_commands", "note") if k in doc},
        **({"asset_production": doc["asset_production"]} if "asset_production" in doc else {}),
        **({"audio_direction": doc["audio_direction"]} if "audio_direction" in doc else {}),
        **({"delivery": doc["delivery"]} if "delivery" in doc else {}),
        "semantic_review": doc.get("semantic_review_head"),
        "decision_context": doc.get("decision_context"),
        "decision_commands": {k: commands[k] for k in ("confirm_existing", "first_selection_examples",
                             "build_after_fix", "preflight_after_fix", "audit_basis", "prompt_review_request", "picture_budget") if k in commands},
    }
    # Compact arrays are intentionally emitted on one physical line each in the
    # head, so tools with head_limit=80 see the whole navigation, not half a list.
    section_keys = {
        "recovery": ("recovery_context",),
        "sources": ("stage_context", "materials", "focus_sources", "reference_materials", "commands"),
        "repair": ("issues", "repair_context", "asset_production", "hints", "advisories", "guide",
                   "scope_declarations", "engine_declarations", "tasks", "status_commands", "note", "commands", "design_authoring"),
        "capabilities": ("creative_handoff", "creative_brief", "director_decisions", "asset_production", "audio_direction", "design_authoring", "performance_audio", "drama_direction", "director_opportunities", "decision_context", "knowledge_navigation", "commands"),
        "review": ("semantic_review", "commands"),
    }
    if section:
        doc = {k: doc[k] for k in ("route", "stage", "action", "delivery_scope", *section_keys[section]) if k in doc}
    # Keep each context object in its canonical place only: when a section body
    # is requested, drop the duplicate from agent_head; when full JSON is
    # returned, drop the duplicate from the body and keep the canonical copy in
    # agent_head. Brief head-only responses keep the head copy and omit the body.
    context_keys = ("writing", "creative_handoff", "creative_brief", "performance_audio",
                    "asset_production", "audio_direction", "delivery")
    if section:
        head = {k: v for k, v in head.items()
                if not (k in context_keys and k in doc and doc.get(k) == v)}
    if brief and not section:
        head.pop("decision_commands")
        head.pop("section_queries")
        head["issues"] = [{k: x[k] for k in ("code", "path", "reason", "action") if k in x}
                          for x in doc.get("issues", [])[:6]]
        head["commands"] = {k: v for k, v in head["commands"].items()
                            if k in ("reading_plan", "dance_job", "drama_job", "segment_context",
                                     "scene_context", "recheck", "merged_seams")}
        head["expand"] = "--details | --section recovery|sources|repair|capabilities|review"
        head["recovery_status"] = "ON_DEMAND"
        head["source_status"] = "ON_DEMAND"
        return {"agent_head": head}
    if not brief:
        doc = {k: v for k, v in doc.items()
               if not (k in context_keys and k in head and doc.get(k) == head.get(k))}
    return {"agent_head": head, **doc}


def _print_next(args, project):
    lines = []
    section = args.section
    brief = args.brief and not section
    payload = next_action(project, args.scope, section=section, brief=brief, details=args.details,
                          metadata_only=args.metadata_only, text_lines=None if args.json else lines)
    if brief and not section:
        print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
        return
    doc = dict(payload)
    head = doc.pop("agent_head")
    if args.json:
        # Keep ordinary JSON compatibility; only the head is compact.
        body = json.dumps(doc, ensure_ascii=False, indent=2)
        front = ",\n".join("    " + json.dumps(k, ensure_ascii=False) + ": " +
                            json.dumps(v, ensure_ascii=False) for k, v in head.items())
        print("{\n  \"agent_head\": {\n" + front + "\n  }" +
              (",\n" + body[2:] if len(doc) else "\n}"))
    else:
        print(json.dumps(head, ensure_ascii=False))
        if section:
            print(json.dumps(doc, ensure_ascii=False, indent=2))
        else:
            for line in lines:
                print(line)


def _design_exception_issue(exc):
    """Separate mechanical failures from authoring/input decisions."""
    issue = {"code": "E_DESIGN_TRANSACTION", "reason": str(exc)[:900]}
    if isinstance(exc, (OSError, json.JSONDecodeError, UnicodeDecodeError,
                        RuntimeError, KeyError, AttributeError, TypeError)):
        issue.update(mechanical=True, repair_class="mechanical")
    elif isinstance(exc, ValueError):
        attached = getattr(exc, "issues", []) or []
        if attached and all(item.get("repair_class") == "requires_dependency" for item in attached):
            issue["repair_class"] = "requires_dependency"
    return issue


def _design_transaction(project, route, file, plan, ops=None):
    import artifact_compiler
    data = {}
    if file:
        data = json.load(sys.stdin) if file == "-" else json.loads(Path(file).read_text(encoding="utf-8-sig"))
    if ops:
        parsed = []
        for raw in ops:
            item = json.loads(raw) if isinstance(raw, str) else raw
            if not isinstance(item, dict) or item.get("op") not in ("set", "bind_asset"):
                raise ValueError("--op 每项须为 set 或 bind_asset 的 JSON 对象")
            parsed.append(item)
        merged = list(data.get("operations") or [])
        data["operations"] = merged + parsed
    return artifact_compiler.apply_design(project, route, data, write=not plan, normalize=True)


def cmd_project_apply(args):
    import contract_service
    project = project_path(args.dir).resolve(strict=True)
    try:
        if not args.file and not getattr(args, "op", None):
            raise ValueError("project apply 需要 --file 或至少一个 --op")
        if task_control.active_tasks(project):
            raise ValueError("active task; inspect task status before editing")
        route = contract_service.detect_route(project)
        if route not in contract_service.ROUTES:
            raise ValueError("unknown route")
        changes = _design_transaction(project, route, args.file, args.plan, ops=getattr(args, "op", None))
    except (KeyError, ValueError, TypeError, AttributeError, RuntimeError, OSError) as exc:
        issue = _design_exception_issue(exc)
        raw_issues = getattr(exc, "issues", []) or []
        summary = [{"path": x.get("path"), "message": x.get("message"),
                    **({"allowed_values": x["allowed_values"]} if "allowed_values" in x else {})}
                   for x in raw_issues[:20] if isinstance(x, dict)]
        payload = {"status": "BLOCKED", "code": issue["code"], "reason": issue["reason"],
                   **({"mechanical": True} if issue.get("mechanical") else {})}
        if summary:
            payload.update(error_count=len(raw_issues), error_summary=summary,
                           how_to_patch="改少量已有字段用 project apply <P> --op '{\"op\":\"set\",\"target\":\"drama_plan\",\"selector\":{\"shot_id\":\"...\"},\"field\":\"a.b\",\"value\":...}' 局部补丁（先加 --plan 预演），不要写 Python 重提整稿。")
        if getattr(args, "details", False):
            payload["issues"] = raw_issues
        print(json.dumps(payload, ensure_ascii=False))
        return 1
    print(json.dumps({"status": "PLANNED" if args.plan else "APPLIED", "route": route,
                      "full_gate": False, **changes}, ensure_ascii=False))
    return 0


def _video_generation_completion(project, route):
    """Detect generation/synthesis completion from run state and delivery evidence.

    This only proves the current planned segments and full merged output exist
    and still match their recorded hashes.  It is not final acceptance: final
    review, request evidence and deliverable contracts are evaluated by the
    final gate before task advance may report COMPLETED.  Per-job reuse is kept
    valid by relying on the runner's existing job fingerprints/state and the
    current full-run delivery record instead of requiring every historical job
    manifest to share one whole-project config hash.
    """
    if route not in ("dance", "drama", "motion_transfer"):
        return None
    project = Path(project).resolve()
    project_file = project / "project.json"
    last_file = project / "task/last-run.json"
    if not project_file.is_file() or not last_file.is_file():
        return None
    try:
        cfg = json.loads(project_file.read_text(encoding="utf-8-sig"))
        last = json.loads(last_file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(cfg, dict) or not isinstance(cfg.get("scenes"), list):
        return None
    scenes = [str(scene.get("id")) for scene in cfg["scenes"]
              if isinstance(scene, dict) and scene.get("id")]
    if not scenes or len(set(scenes)) != len(cfg["scenes"]):
        return None

    def run_manifest(run_id):
        if not isinstance(run_id, str) or not run_id or run_id in (".", "..") or any(c in run_id for c in "/\\:"):
            return None
        try:
            path = (project / "runs" / run_id / "run.json").resolve()
        except (OSError, ValueError, RuntimeError):
            return None
        if not path.is_relative_to(project / "runs"):
            return None
        doc = read_json(path)
        return doc if isinstance(doc, dict) and doc.get("run_id") == run_id else None

    from run_dependencies import load_state_checked, stale_units, verified_product, verified_delivery
    state, state_error = load_state_checked(project)
    if state_error:
        return None
    completed = {key.split(":", 1)[1]: entry for key, entry in state.items()
                 if key.startswith("scene:") and isinstance(entry, dict)
                 and entry.get("status") == "completed"}
    if set(completed) != set(scenes):
        return None
    checked_runs = set()
    for sid in scenes:
        entry = completed[sid]
        rid = entry.get("run_id")
        if not isinstance(rid, str) or (rid not in checked_runs and not run_manifest(rid)):
            return None
        checked_runs.add(rid)
        if verified_product(project, {"file": entry.get("file"), "sha256": entry.get("output_sha256")}) is None:
            return None
    if stale_units(state, project, set(scenes)):
        return None
    delivery = last.get("delivery") if isinstance(last, dict) else None
    if verified_delivery(project, cfg, delivery) is None:
        return None
    run_id = delivery.get("run_id")
    manifest = run_manifest(run_id)
    from engine_request_evidence import config_fingerprint
    try:
        if not manifest or manifest.get("config_sha256") != config_fingerprint(project, cfg, last):
            return None
    except (OSError, AttributeError, TypeError, KeyError):
        return None
    return {"status": "GENERATION_COMPLETE", "scope": "full", "run_id": run_id,
            "file": Path(str(delivery["file"])).as_posix(),
            "sha256": delivery["sha256"],
            "config_sha256": manifest.get("config_sha256"),
            "segments": scenes}


def _finalize_video_delivery(project, route, completion, *, no_write, task_type):
    """Evaluate the existing final gate; generation completion alone never yields COMPLETED.

    When the film is generated but part of quality acceptance could not be observed on this host,
    an existing receipt that explicitly records `unverified_scope` (with zero open defects and matching
    artifact hashes) supports honest DELIVER with `acceptance_complete=False` — never a faked `verified`.
    """
    import gate as cli
    import review_receipt as rr
    final_result = cli.check_stage(project, "final", route=route,
                                   no_write=no_write, task_type=task_type)
    if final_result["status"] == "PASS":
        partial = rr.partial_delivery_receipt(project)
        delivery = dict(completion, status="COMPLETED")
        out = {"stage": "final", "action": "DELIVER",
               "delivery": delivery, "verified_add": "final"}
        # Full acceptance (partial is None because dims.complete is True) and partial acceptance
        # both read the single dimension authority; never rewrite complete=True into partial.
        dims = partial["dimensions"] if partial is not None else rr.final_acceptance_dimensions(
            project, rr.inspect_review_state(project))
        if partial is not None or dims.get("state") in ("ACCEPTED", "USER_SKIPPED"):
            delivery["acceptance"] = {k: dims[k] for k in
                                      ("state", "visual", "artistic", "unverified_scope", "evidence_reviewed")}
            delivery["acceptance_complete"] = dims["complete"]
            if not dims["complete"] and dims["unverified_scope"]:
                delivery["acceptance_note"] = (
                    "成片已生成并交付；以下质量范围本次未验证，交付说明须如实告知用户：" +
                    "、".join(dims["unverified_scope"]))
        return out
    reported = final_result.get("issues") or [cli._gate_not_run(
        "E_STAGE_CHECK_NOT_RUN" if final_result["status"] == "NOT_RUN"
        else "E_FINAL_ACCEPTANCE_BLOCKED",
        "scripts/h3av.py", "final: checker returned no issue details")]
    review_prefixes = ("E_FINAL_", "E_FILM_DIRECTOR_INTENT_")
    review_related = [
        issue for issue in reported
        if str(issue.get("code", "")).startswith(review_prefixes)
        or issue.get("artifact_id") in ("review_receipt", "final-review", "final-acceptance",
                                        "film-review", "film-director-intent")
    ]
    out = {"stage": "final", "status": final_result.get("status"),
           "issues": reported, "hints": final_result.get("hints", []),
           "advisories": final_result.get("advisories", []),
           "generation": completion}
    unobserved_codes = {"E_FINAL_VISUAL_NOT_VERIFIED", "E_FINAL_ACCEPTANCE_NOT_RUN"}
    reported_codes = {str(i.get("code", "")) for i in reported}
    partial = rr.partial_delivery_receipt(project) if (
        reported_codes and reported_codes <= unobserved_codes) else None
    if partial is not None:
        dims = partial["dimensions"]
        delivery = dict(completion, status="COMPLETED", acceptance_complete=False,
                        acceptance={"state": dims["state"], "visual": dims["visual"],
                                    "artistic": dims["artistic"],
                                    "unverified_scope": dims["unverified_scope"],
                                    "evidence_reviewed": dims["evidence_reviewed"]},
                        acceptance_note=(
                            "成片已生成并交付，但部分质量未完整验收（未验证范围：" +
                            "、".join(dims["unverified_scope"]) +
                            "）；已如实记录于既有验收回执，不伪造视觉或听觉通过。"))
        return {"stage": "final", "action": "DELIVER", "delivery": delivery,
                "status": final_result.get("status"), "unverified_scope": dims["unverified_scope"]}
    if final_result["status"] == "NOT_RUN":
        out["action"] = "RESOLVE_DEPENDENCIES"
    elif reported and len(review_related) == len(reported):
        out["action"] = "PERFORM_SEMANTIC_REVIEW"
        out["semantic_review_head"] = {
            "status": "REVIEW_REQUIRED",
            "evidence_dir": "task/reviews/",
            "review_policy": "film_acceptance",
            "reviewer_mode": "independent",
            "issues": [{"code": x.get("code"), "reason": x.get("reason")}
                       for x in reported[:6]]}
    else:
        out["action"] = "REPAIR"
    return out


_BASE_ADVANCE_STOP_REASONS = {
    "DELIVER": "COMPLETED", "PLAN": "PLANNED",
    "REVIEW_EXECUTION_AUTHORIZATION": "NEEDS_USER_AUTHORIZATION",
    "DECLARE_SCOPE": "NEEDS_USER_AUTHORIZATION", "INSPECT_RUNNING_TASK": "NEEDS_USER_AUTHORIZATION",
    "CONFIRM_ENGINE": "NEEDS_USER_AUTHORIZATION", "RESOLVE_ENGINE": "NEEDS_USER_AUTHORIZATION",
    "PREPARE_AUTHORIZATION": "NEEDS_USER_AUTHORIZATION",
    "PRODUCE_ASSETS": "NEEDS_ASSET_PRODUCTION",
    "RESOLVE_DEPENDENCIES": "NEEDS_DEPENDENCY",
    "RESOLVE_CAPABILITIES": "NEEDS_CREATIVE_DECISION", "REBUILD": "NEEDS_DEPENDENCY",
    "PERFORM_SEMANTIC_REVIEW": "NEEDS_SEMANTIC_REVIEW",
    "ROUTE": "NEEDS_CREATIVE_DECISION", "REPAIR": "NEEDS_CREATIVE_DECISION",
    "INTERNAL_ERROR": "INTERNAL_ERROR",
}

_ADVANCE_OBJECTIVES = {
    "NEEDS_CREATIVE_DESIGN": "完成当前阶段的创作设计，并提交到业务母稿",
    "NEEDS_PROMPT_AUTHORING": "编写或修复当前阶段提示词，并提交到业务母稿",
    "NEEDS_CREATIVE_DECISION": "处理当前创作上下文中的决策，并提交需要的设计输入",
    "NEEDS_SEMANTIC_REVIEW": "核验成片与交付证据",
    "NEEDS_USER_AUTHORIZATION": "向用户取得明确授权或确认",
    "NEEDS_ASSET_PRODUCTION": "按 asset_production 缺口生成并登记绑定缺失视觉资产，再重新推进",
    "NEEDS_DEPENDENCY": "解决依赖、能力或构建阻断后再推进",
    "INTERNAL_ERROR": "修复工程内部错误后重试",
}


def _asset_production_probe(project, *, plan_doc=None):
    """Project derived drama asset requirements into an action payload.

    Returns None when there is no drama plan or no gaps. When gaps exist the
    payload carries one production/fulfill command per requirement so the
    director can write the prompt, produce the asset, then register it before
    prompt authoring or build.
    """
    import asset_requirements
    project = Path(project).resolve()
    try:
        plan_doc = plan_doc if plan_doc is not None else asset_requirements.load_plan(project)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    try:
        doc = asset_requirements.summary(project, plan_doc)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return {"status": "ERROR", "error": f"{type(exc).__name__}: {exc}"[:300]}
    if doc.get("status") != "NEEDS_PRODUCTION":
        return None
    command = f'"{sys.executable}" "{REPO / "scripts/h3av.py"}"'
    qproject = f'"{project}"'
    gaps = []
    for gap in doc.get("gaps") or []:
        row = {k: gap.get(k) for k in (
            "requirement_id", "kind", "owner_id", "asset_id", "state_key", "why",
            "jobs", "scenes", "shots", "reference_role", "asset_kind", "asset_role",
            "authority_dimensions", "reference_images", "gap", "gap_detail", "action",
            "prompt_file", "view_role", "view_id", "viewpoint", "depends_on_requirement_id",
            "derived_changed",
            "moment_ids", "panels",
        ) if gap.get(k) not in (None, "", [])}
        req_id = gap["requirement_id"]
        auto = asset_requirements.production_authorized_by_default(gap.get("kind"), gap.get("view_role"))
        row["auto_produce"] = auto
        view_args = ""
        if gap.get("view_role"):
            view_args = f' --view-role {gap["view_role"]}'
            if gap.get("view_id"):
                view_args += f' --view-id {gap["view_id"]}'
        if gap.get("prompt_file"):
            auth = "" if auto else " --authorized"
            row["produce_command"] = (
                f'{command} assets produce {qproject} --requirement "{req_id}" '
                f'--prompt-file "{gap["prompt_file"]}"{auth}'
            ).rstrip()
            row["fulfill_command"] = (
                f'{command} assets fulfill {qproject} --requirement "{req_id}" '
                f'--file "<GENERATED_IMAGE>"{view_args} --approve'
            )
        gaps.append(row)
    return {
        "schema_version": doc.get("schema_version"),
        "status": "NEEDS_PRODUCTION",
        "summary": doc.get("summary"),
        "requirements": gaps,
        "registry": doc.get("registry"),
        "reference_map": doc.get("reference_map"),
        "commands": {
            "needs": f"{command} assets needs {qproject}",
            "job_context": f'{command} knowledge context --project {qproject} --job "<JOB>"',
            "fulfill": f"{command} assets fulfill {qproject} --requirement \"<REQUIREMENT>\" --file \"<IMAGE>\" --approve",
        },
        "note": ("需要核对台词、构图和交接时用 job_context 读取上下文。资产缺口保留，不代表正式提示词通过。正式制作时选定资产，"
                 "再用 assets fulfill 登记并绑定到参考图权责；已有角色身份资产跨集复用，不重复生成。"
                 "按各项 auto_produce 判断默认授权。为 false 时仅在用户已授权范围内传 --authorized。"
                 "reference_ids 由设计自动派生，无需手工维护。"),
    }


def _advance_result(doc, details):
    if not details:
        # 默认精简模式：就地压缩 doc 中的大对象，使下方 output 与 advance_stage 随后组装的 task
        # 共享紧凑摘要（保留路径、状态、计数与前若干条目的 code/reason/action）；--details 完整返回。
        assets = doc.get("asset_production")
        if isinstance(assets, dict) and isinstance(assets.get("requirements"), list):
            reqs = assets["requirements"]
            slim_reqs = [{k: str(row[k])[:160] for k in (
                "requirement_id", "kind", "owner_id", "asset_id", "gap", "state", "status",
                "prompt_file", "reason", "action") if row.get(k) not in (None, "")}
                for row in reqs[:4] if isinstance(row, dict)]
            slim_assets = {k: assets[k] for k in ("schema_version", "status", "summary", "advisory") if k in assets}
            slim_assets["requirements_count"] = len(reqs)
            slim_assets["requirements"] = slim_reqs
            if isinstance(assets.get("commands"), dict) and assets["commands"].get("needs"):
                slim_assets["commands"] = {"needs": assets["commands"]["needs"]}
            slim_assets["note"] = "仅列前 4 项资产缺口摘要；完整生成命令与缺口明细请加 --details 或运行 h3av assets needs。"
            doc["asset_production"] = slim_assets
        audio = doc.get("audio_direction")
        if isinstance(audio, dict) and isinstance(audio.get("auto"), dict):
            auto = audio["auto"]
            auto_brief = {k: auto[k] for k in ("status", "engine") if k in auto}
            contract = auto.get("contract") if isinstance(auto.get("contract"), dict) else {}
            auto_brief["contract"] = {k: contract[k] for k in ("state", "status", "issue_count") if k in contract}
            direct = auto.get("direct") if isinstance(auto.get("direct"), dict) else {}
            if direct.get("next_step"):
                auto_brief["next_step"] = str(direct["next_step"])[:200]
            produce = auto.get("produce") if isinstance(auto.get("produce"), dict) else {}
            auto_brief["produce"] = {k: produce[k] for k in ("status", "unique_pending") if k in produce}
            slim_audio = {k: audio[k] for k in ("draft",) if audio.get(k)}
            slim_audio["auto"] = auto_brief
            choices = audio.get("design_choices")
            if isinstance(choices, dict) and choices.get("audio_strategy"):
                slim_audio["design_choices"] = {"audio_strategy": choices["audio_strategy"]}
            doc["audio_direction"] = slim_audio
    action = doc["action"]
    stage = doc.get("stage")
    issues = list(doc.get("issues", []))
    reason = _BASE_ADVANCE_STOP_REASONS.get(action)
    if reason is None:
        reason = "INTERNAL_ERROR"
        issues.append({"code": "E_ADVANCE_ACTION_UNCLASSIFIED",
                       "reason": f"task advance has no stop-reason mapping for action {action!r}"})
    if action == "REPAIR":
        if any(i.get("mechanical") for i in issues):
            reason = "INTERNAL_ERROR"
        elif issues and all(str(i.get("repair_class") or "") == "requires_dependency" for i in issues):
            reason = "NEEDS_DEPENDENCY"
        elif stage == "prompts" and any(
                i.get("artifact_id") == "prompts" or str(i.get("path", "")).startswith("prompts/") for i in issues):
            reason = "NEEDS_PROMPT_AUTHORING"
        elif any(i.get("code") == "E_ARTIFACT_MISSING" for i in issues):
            reason = "NEEDS_PROMPT_AUTHORING" if stage == "prompts" else "NEEDS_CREATIVE_DESIGN"
    groups = {}
    for issue in issues:
        key = (issue.get("code"), issue.get("artifact_id") or issue.get("path"))
        if key not in groups:
            groups[key] = {k: str(issue[k])[:480] for k in ("code", "artifact_id", "path", "reason", "action", "location")
                           if issue.get(k)}
            groups[key]["count"] = 0
        groups[key]["count"] += 1
    output = {k: doc[k] for k in ("route", "director", "stage", "delivery_scope", "verified", "changes",
                                    "registered", "derived", "status", "delivery", "asset_production") if k in doc}
    if "verified" in output:
        output["engineering_verified"] = output.pop("verified")
    output["readiness_note"] = (
        "engineering_verified 只表示工程合同、真实绑定与技术门禁通过；不代表导演设计、"
        "创作质量或成片已经就绪或验收，生成前仍须完成导演判断与用户授权。")
    output.update(stop_reason=reason, action=action, issue_count=len(issues),
                  issues=issues if details or any(i.get("code") in ("E_DESIGN_TRANSACTION", "E_ADVANCE_ACTION_UNCLASSIFIED")
                                                  for i in issues)
                  else list(groups.values())[:6])
    if reason not in ("COMPLETED", "PLANNED"):
        output["query"] = doc["next_query"]
    return output


def _director_decision_focus(doc, contract=None, details=False):
    """Project existing route policy and selected sources without reading their bodies.

    Design questions are retrieved only via capabilities or details. CAP01-CAP08 are scoped to
    the H3 video routes; standalone Galgame uses its own scene/asset/audio
    questions and never receives video Job/LoRA prompts. Route-specific and
    general questions stay available on demand with `details=True`; prompts/build
    keep their stage-scoped rows because those directly govern that work.
    """
    import knowledge_architecture as ka
    route, stage = doc.get("route"), doc.get("stage")
    if not route or not stage:
        return None
    policy = ka.progressive(contract)
    registry = policy["director_decisions"]
    rows = {} if route == "galgame" else dict(registry["video"].get(stage, {}))
    rows.update(registry.get(route, {}).get(stage, {}))
    if not rows:
        return None
    specialized_count = 0
    if stage == "design" and route != "galgame":
        core = {key: value for key, value in rows.items() if key.startswith("CAP")}
        specialized = {key: value for key, value in rows.items() if key not in core}
        specialized_count = len(specialized)
        rows = rows if details else core
    focus = {
        "route": route, "stage": stage,
        "states": ["DECIDED", "NOT_APPLICABLE", "UNRESOLVED"],
        "instruction": (
            "AI 在 task/director-manuscript.md 用自然语言完成整片与镜头设计（唯一艺术权威）；"
            "关键能力（CAP01–CAP08 对应的长镜头、首尾帧、重绘起始状态、Ref2VA/FL2VA 路线、动作迁移、"
            "身份与背景锁定、音乐驱动、反打视角）在母稿、完整镜头时间轴、原生提示词与真实资产绑定中体现真实选择；"
            "L4 生产层只执行、不重新导演。不要求决策理由 JSON、逐项评分、decisions.jsonl 或满足率证明。"
            "技术边界事实：Provider 不支持的能力不可用，不得伪造支持；windowed_long_video 是已选连续长镜头的生产技术窗口；"
            "task advance/build/preflight PASS 只证明工程合同与真实绑定成立，不等于导演设计或成片质量已验收。"
        ),
        "items": [{"id": key, "scope": scope, "question": question, "write_to": target}
                  for key, (scope, question, target) in rows.items()],
    }
    if stage == "design" and specialized_count:
        focus["specialized_available"] = specialized_count
        focus["specialized_expand"] = "task next --section capabilities --details（仅在作品实际涉及相关专项时展开）"
    if stage == "design":
        from review_coverage import shot_direction
        if questions := shot_direction(route):
            focus["shot_direction"] = questions
        nav = doc.get("knowledge_navigation") or {}
        blocked = {path for eid in nav.get("excluded", [])
                   for path in ka.entry_paths(policy["knowledge_entries"].get(eid, {}))}
        sources = {}
        for entry in nav.get("selected", []):
            paths = [f["path"] for f in entry["files"] if f["path"] not in blocked]
            if paths and entry["id"] not in nav.get("excluded", []):
                sources[entry["id"]] = paths
        if sources:
            focus["selected_sources"] = sources
    return focus


def _advance_task_context(doc, details=False):
    """Project the completed walk without running stage checks twice."""
    keys = ("stage", "action", "required_outputs", "commands", "decision_context",
            "auto_mechanics", "audio_direction", "performance_audio",
            "semantic_review_head", "status_commands", "note", "tasks", "engine_declarations",
            "asset_production", "writing", "creative_brief", "creative_handoff")
    task = {k: doc[k] for k in keys if doc.get(k)}
    focus = doc.get("director_decisions")
    if not focus and (details or doc.get("stage") != "design"):
        focus = _director_decision_focus(doc, details=details)
    if focus:
        task["director_decisions"] = focus
    for key, source in (("current_sources", "materials"), ("focus_sources", "focus_sources")):
        task[key] = [item["path"] for item in doc.get(source, [])]
    if doc.get("materials"):
        task["commands"]["sources"] = doc["next_query"] + " --section sources"
    if details:
        for key in ("repair_context", "director_opportunities", "drama_direction", "stage_context"):
            if key in doc:
                task[key] = doc[key]
    elif "drama_direction" in doc:
        guidance = doc["drama_direction"]
        task["drama_direction"] = {
            "decisions": guidance.get("decisions", []),
            "chapters": {eid: [c["path"], c["locator"]] for eid, c in guidance.get("chapters", {}).items()},
            "query": doc["next_query"] + " --section capabilities",
            **{k: guidance[k] for k in ("status", "reason", "intake", "requirement_kinds",
                                       "action_requirements") if k in guidance}}
    return task


def _task_knowledge_text_bytes(task):
    if not isinstance(task, dict):
        return 0
    total = 0
    guidance = task.get("drama_direction") or {}
    for key in ("practice", "excerpts"):
        value = guidance.get(key)
        if isinstance(value, dict):
            total += sum(len(str(text).encode("utf-8")) for text in value.values())
    return total


def _print_advance(args, project, metric=None):
    output = advance_stage(project, args.until, args.file, args.plan, args.refresh_sources,
                           args.prepare, scope=args.scope, details=args.details, metric=metric)
    reason = output["stop_reason"]
    rendered = json.dumps(output, ensure_ascii=False, separators=(",", ":"))
    if metric is not None:
        metric.update(bytes_out=len(rendered.encode("utf-8")), stop_reason=reason,
                            stage=output.get("stage"), issue_count=output["issue_count"], route=output.get("route"))
        task = output.get("task")
        if isinstance(task, dict):
            metric.update(task_bytes=len(json.dumps(task, ensure_ascii=False, separators=(",", ":")).encode("utf-8")),
                          knowledge_text_bytes=_task_knowledge_text_bytes(task))
        if "check_deliverables" in sys.modules:
            cache = sys.modules["check_deliverables"]._pure_schema_errors.cache_info()
            metric.update(schema_hits=cache.hits, schema_misses=cache.misses)
    print(rendered)
    return 3 if reason == "INTERNAL_ERROR" or output.get("status") == "NOT_RUN" else (
        0 if reason in ("COMPLETED", "PLANNED") else 1)


def _refresh_registered(project, route, through):
    import reading_receipt as reading
    receipt = project / reading.RECEIPT_REL
    if not receipt.is_file():
        return []
    doc = json.loads(receipt.read_text(encoding="utf-8"))
    task_type = reading.detect_task_type(project, route)
    if (doc.get("route"), doc.get("task_type"), doc.get("schema_version")) != (route, task_type, reading.SCHEMA):
        raise ValueError("receipt belongs to a different task; inspect before resetting intake")
    identity = reading._identity(route, task_type)
    existing = doc.get("stages", {})
    updates = {}
    for stage in reading.STAGES[:reading.STAGES.index(through) + 1]:
        if stage not in existing:
            break
        updates[stage] = reading.stage_record(project, route, stage)
    changed = [s for s in updates if updates[s] != existing[s]]
    # Never migrate unrelated or unregistered stages to a changed route contract.
    if not reading._identity_compatible(doc, identity):
        existing = {}
        changed = list(updates)
    if changed:
        reading._atomic_write(receipt, {**identity, "generated_at": reading.now(),
                                        "stages": {**existing, **updates}})
    return changed


def next_action(project, scope=None, *, section=None, brief=False, details=False, metadata_only=False, text_lines=None):
    """Inspect only. Presentation options never enable writes."""
    return _walk(Path(project), write=False, requested_scope=scope, section=section, brief=brief, details=details,
                 metadata_only=metadata_only, text_lines=text_lines)


def advance_stage(project, until=None, file=None, plan=False, refresh_sources=False, prepare=False,
                  *, scope=None, details=False, metric=None):
    doc = _walk(Path(project), write=not plan, requested_scope=scope, until=until, file=file,
                plan=plan, refresh_sources=refresh_sources, prepare=prepare, details=details,
                metric=metric)
    output = _advance_result(doc, details)
    if output["stop_reason"] == "COMPLETED" and doc.get("writing"):
        output["writing"] = doc["writing"]
    if output["stop_reason"] not in ("COMPLETED", "PLANNED"):
        task = _advance_task_context(doc, details)
        task["objective"] = _ADVANCE_OBJECTIVES.get(output["stop_reason"], "按当前动作完成下一步")
        output["task"] = task
    return output


def _resume_walk_stage(project, route, limit):
    """Resume from the last recorded gate stage when design inputs are unchanged."""
    import reading_receipt as reading
    if route == "galgame" or limit not in reading.STAGES:
        return "design"
    path = Path(project) / "task/gate-status.json"
    if not path.is_file():
        return "design"
    try:
        status = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "design"
    if not isinstance(status, dict) or status.get("schema_version") != "gate-status/v3":
        return "design"
    if status.get("route") not in (None, route):
        return "design"
    contract = status.get("contract") or {}
    last = contract.get("stage")
    if last not in ("prompts", "build", "preflight"):
        return "design"
    evidence = contract.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        return "design"
    for row in evidence:
        if not isinstance(row, dict):
            return "design"
        if str(row.get("artifact_id") or "") in ("prompts", "job_contexts", "gate_status"):
            continue
        if row.get("artifact_state") not in ("VALID", "PRESENT", "NOT_APPLICABLE"):
            return "design"
        rel = str(row.get("path") or "")
        if not rel:
            continue
        target = Path(project) / rel
        saved = row.get("artifact_sha256")
        if target.is_dir():
            continue
        if not target.is_file():
            if saved is not None:
                return "design"
            continue
        try:
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
        except OSError:
            return "design"
        if saved != digest:
            return "design"
    start = "capability" if last in ("build", "preflight") else "prompts"
    if start not in reading.STAGES or reading.STAGES.index(start) > reading.STAGES.index(limit):
        return "design"
    return start


_DERIVED_PLAN_PATH = {
    "dance": "task/storyboard.json",
    "drama": "task/drama/drama-plan.json",
    "motion_transfer": "master/transfer-plan.json",
}


def _strip_bookkeeping_text(text):
    """Drop clauses that instruct manual hash/discover/resolve/decisions bookkeeping."""
    parts = re.split(r"(?<=；)|(?<=;)|(?<=。)", str(text or ""))
    kept = []
    for part in parts:
        low = part.lower()
        if any(tok in low for tok in (
                "capability discover", "capability resolve", "capability sync",
                "decisions-check", "discovery_sha256", "boundary_tradeoff")):
            continue
        if "recompute" in low and ("hash" in low or "sha256" in low):
            continue
        kept.append(part)
    out = "".join(kept).strip(" ;；")
    out = re.sub(r"\brediscover\b", "rebuild", out, flags=re.I)
    return out


def _advance_actionable_issues(issues, project=None):
    """Surface root causes and director-facing actions, never manual hash/bookkeeping loops."""
    import entry_preparation as ep
    out = []
    for raw in issues or []:
        row = dict(raw) if isinstance(raw, dict) else {"code": "E_STAGE_ISSUE", "reason": str(raw)}
        code = str(row.get("code") or "E_STAGE_ISSUE")
        path = str(row.get("path") or "")
        aid = str(row.get("artifact_id") or "")
        reason = str(row.get("reason") or row.get("message") or "").strip()
        act = str(row.get("action") or "").strip()
        blob = f"{reason} {act}"
        low_blob = blob.lower()

        is_ep = code == "E_ENTRY_PREPARATION" or aid == "entry_preparation"
        seam_tokens = ("continued_from", "inherit_state", "same_shot", "continuity_reference",
                       "addguide", "extend_from", "当前镜头声明依赖前序", "前序状态", "接缝", "连续",
                       "state input", "前序媒体", "状态载体")
        is_seam = (is_ep and any(t in (blob + reason) for t in seam_tokens)) or any(
            t in blob for t in ("continued_from", "inherit_state", "continues work state", "continues the same shot"))

        is_derived = (aid in ("job_contexts", "segment_plan")
                      or code in ("E_DERIVED_PLAN_MISSING", "E_DERIVED_PLAN_INVALID")
                      or (code == "E_FRESHNESS" and any(
                          t in low_blob for t in ("contexts", "segment-plan", "segment_plan", "job_contexts")))
                      or (aid == "prompts" and "job_contexts" in low_blob))
        is_cap_bookkeeping = (
            code in ("E_CAPABILITY_DISCOVERY_STALE", "E_CAPABILITY_RESOLUTION_STALE", "E_CAPABILITY_DECISION_STALE")
            or any(t in low_blob for t in ("capability discover", "capability resolve", "capability sync",
                                           "decisions-check", "discovery_sha256")))
        is_receipt = ("receipt" in low_blob and any(
            t in low_blob for t in ("receipt missing", "receipt input", "receipt policy", "receipt changed",
                                    "receipt execution", "receipt output")))

        if is_seam:
            clean = _strip_bookkeeping_text(reason).replace(ep.SEAM_GUIDANCE, "").strip(" ;；。")
            row["reason"] = ep.SEAM_GUIDANCE + (" 具体原因：" + clean if clean else "")
            row["action"] = "由导演确认硬切还是连续生成，修改镜头关系或绑定真实前序媒体后重跑 task advance"
            row.setdefault("repair_class", "requires_author")
        elif is_derived:
            clean = _strip_bookkeeping_text(reason)
            for phrase in ("rerun the compiler", "recompile", "重新运行编译器"):
                clean = re.sub(phrase, "由 advance 自动重编译", clean, flags=re.I)
            row["reason"] = "派生执行文件（segment-plan / job_contexts）与当前权威母稿未同步（advance 已自动重编译）。" + (
                clean if clean else "请检查权威母稿结构是否可被编译器正常解析。")
            row["action"] = "核对权威母稿（storyboard / drama-plan / transfer-plan）结构后重跑 task advance 自动派生，勿手改派生 JSON 或哈希"
            row.setdefault("repair_class", "requires_author")
        elif is_cap_bookkeeping:
            clean = _strip_bookkeeping_text(reason)
            if "未通过" not in clean and not clean.startswith("E_CAPABILITY"):
                clean = "能力执行环境/配置技术检查未完全对齐：" + clean
            row["reason"] = "能力技术检查在自动同步派生快照后仍有残留问题：" + (clean or "请检查引擎锁定与工作流文件配置。")
            row["action"] = "核对 task/build-config.json 的引擎、工作流路径与输入参数等真实技术配置后重跑 task advance（派生哈希自动刷新）"
            if row.get("path") == "task/capability-decisions.json":
                row["path"] = "task/build-config.json"
            row["repair_class"] = row.get("repair_class") if row.get("repair_class") == "requires_dependency" else "requires_author"
        elif is_receipt:
            clean = _strip_bookkeeping_text(reason)
            row["reason"] = "编译产物或执行回执（task/capability-execution-receipt.json）缺失或与当前输入不一致：" + clean
            row["action"] = f"运行 h3av build --project \"{project or '.'}\" 重新编译生成 project.json 与执行回执后重跑 task advance（勿手改回执或哈希）"
            row["repair_class"] = "requires_author"
        else:
            clean = _strip_bookkeeping_text(reason)
            row["reason"] = clean or reason
            if any(t in act.lower() for t in ("discovery_sha256", "boundary_tradeoff", "capability discover",
                                               "capability resolve", "decisions-check")):
                row["action"] = "修复上述真实输入或结构问题后重跑 task advance（派生文件与哈希由系统自动刷新）"
        if "reason" not in row or not row["reason"]:
            row["reason"] = str(raw)
        row.setdefault("code", code)
        out.append(row)
    return out


def _refresh_derived_contracts(project, route, stage, *, prepare_only=False):
    """Refresh segment-plan / job_contexts / execution contracts from the authoritative plan.

    Source prompts are never written (include_prompts=False). build-config is also
    refreshed at build/preflight once prompts are present and engine is locked.
    Returns (ok, issues, derived_status).
    """
    import artifact_compiler
    project = Path(project)
    plan_path = _DERIVED_PLAN_PATH.get(route, "task/storyboard.json")
    issues = []
    derived_status = None
    try:
        derived = artifact_compiler.compile_target(
            project, route, include_prompts=False, prepare_only=prepare_only)
        derived_status = derived.get("status")
        if derived_status not in ("COMPILED", "UNCHANGED"):
            raw_issues = derived.get("issues") or []
            for item in raw_issues:
                row = dict(item) if isinstance(item, dict) else {"reason": str(item)}
                orig_code = str(row.get("code") or "")
                row["code"] = ("E_DERIVED_PLAN_MISSING" if orig_code == "E_ARTIFACT_MISSING"
                               else orig_code if orig_code else "E_DERIVED_PLAN_INVALID")
                row["artifact_id"] = row.get("artifact_id") or Path(plan_path).stem
                row["path"] = row.get("path") or plan_path
                detail = str(row.get("reason") or row.get("message") or item)
                if row["code"] == "E_DERIVED_PLAN_MISSING":
                    row["reason"] = f"缺少权威设计计划或输入文件，无法派生 segment-plan/job_contexts：{detail}"
                else:
                    row["reason"] = f"派生执行合同未能从当前权威母稿生成，请修正母稿结构/引用（非哈希问题）：{detail}"
                row["action"] = "修正权威母稿（storyboard / drama-plan / transfer-plan）后重跑 task advance 自动派生"
                row["repair_class"] = "requires_author"
                issues.append(row)
            if not issues:
                issues.append({
                    "code": "E_DERIVED_PLAN_INVALID", "path": plan_path,
                    "reason": f"派生执行合同编译返回 {derived_status}，请检查权威母稿是否完整且可编译。",
                    "action": "补全权威母稿后重跑 task advance", "repair_class": "requires_author",
                })
    except Exception as exc:  # noqa: BLE001 — surface GenError / compiler errors as actionable issues
        issues.append({
            "code": "E_DERIVED_PLAN_INVALID", "path": plan_path,
            "reason": f"派生执行合同自动编译失败（{type(exc).__name__}）：{exc}。请检查母稿结构/引用是否有效。",
            "action": "修正权威母稿后重跑 task advance（派生文件由系统自动生成）",
            "repair_class": "requires_author",
        })

    if (not issues and not prepare_only and stage in ("build", "preflight")
            and (project / "task/build-config.json").is_file()):
        import gen_build_config as gen
        try:
            gen.generate(project, write=True)
        except gen.GenError as exc:
            text = str(exc)
            # Missing/unparseable prompts at build/preflight are reported precisely by stage prompt checks.
            if not ("提示词" in text and ("不存在" in text or "空文件" in text)):
                issues.append({
                    "code": "E_DERIVED_PLAN_INVALID", "path": "task/build-config.json",
                    "reason": f"从当前母稿自动刷新派生构建配置失败：{text}。请修正母稿或引擎/段参数声明（勿手改派生哈希）。",
                    "action": "修正母稿或 task/build-config.json 源参数后重跑 task advance",
                    "repair_class": "requires_author",
                })
        except (OSError, ValueError, KeyError, TypeError) as exc:
            issues.append({
                "code": "E_DERIVED_PLAN_INVALID", "path": "task/build-config.json",
                "reason": f"刷新派生构建配置异常（{type(exc).__name__}）：{exc}",
                "action": "核对 task/build-config.json 源参数与权威母稿后重跑 task advance",
                "repair_class": "requires_author",
            })
    return (not issues), issues, derived_status


def _walk(project, *, write, requested_scope, until=None, file=None, plan=False, refresh_sources=False,
          prepare=False, section=None, brief=False, metadata_only=False, text_lines=None, details=False,
          metric=None):
    import reading_receipt as reading
    import gate as cli
    project = Path(project).resolve()
    as_json = text_lines is None

    def present(doc, lines):
        if text_lines is not None:
            text_lines.extend(lines)
        return _next_payload(doc, section, brief)

    route, source = cli.gate_detect_route(project)
    command = f'"{sys.executable}" "{REPO / "scripts/h3av.py"}"'
    qproject = f'"{project}"'
    query = f'{command} task next {qproject} --json'
    if requested_scope:
        query += f" --scope {requested_scope}"
    doc = {"route": route, "route_source": source, "verified": [], "issues": [], "next_query": query}

    def _mark(bucket, key, started):
        if metric is not None:
            metric.setdefault(bucket, {})[key] = round((time.perf_counter() - started) * 1000, 1)

    game = route == "galgame"
    contract = reading.load_contract()
    video_routes = contract["routes"]
    if (write or plan) and route not in video_routes and not game:
        return dict(doc, action="ROUTE")
    if route not in video_routes and not game:
        doc.update(action="ROUTE", stage="intake", guide="skills/intent-router/SKILL.md")
        lines = ["先确认业务路线，见 skills/intent-router/SKILL.md"]
        _attach_recovery(project, doc, lines, metadata_only, section, brief, as_json)
        return present(doc, lines)

    scope_info = reading.delivery_scope(project)
    doc["declared_scope"] = scope_info["scope"]
    try:
        scope = reading.query_scope(scope_info, requested_scope, require_declared=True)
    except ValueError as exc:
        doc.update(action="DECLARE_SCOPE", stage="intake", delivery_scope=scope_info["scope"],
                   requested_scope=requested_scope, scope_declarations=scope_info["declarations"],
                   issues=[{"code": "E_DELIVERY_SCOPE_CONFLICT", "reason": str(exc),
                            "action": "Confirm the requested deliverable with the user and reconcile existing project declarations; scope is not generation authorization."}])
        if write or plan:
            return doc
        lines = [str(exc)]
        _attach_recovery(project, doc, lines, metadata_only, section, brief, as_json)
        return present(doc, lines)
    stop = {"design_only": "design", "prompts": "prompts", "build": "build", "generate": "preflight"}
    doc["delivery_scope"] = scope
    doc["reading_mode"] = "on_demand"
    doc["next_query"] = f'{command} task next {qproject} --scope {scope} --json'
    active = task_control.active_tasks(project)
    if active:
        tasks = [{"task_id": row.get("task_id"), "state": row.get("state"),
                  "phase": row.get("phase"), "alive": task_control.pid_alive(row.get("pid"))}
                 for row in active]
        doc.update(action="INSPECT_RUNNING_TASK", stage="execution", tasks=tasks,
                   status_commands=[f'{command} task status {qproject} --id "{row["task_id"]}" --json'
                                    for row in tasks],
                   note="Active or stale task records require inspection before edits, rebuild or duplicate launch. "
                        "This query does not resume, stop, reset or declare completion.")
        if write or plan:
            return doc
        lines = ["已有活动任务记录；先查 task status/logs，不自动重启或清除状态"] + doc["status_commands"]
        _attach_recovery(project, doc, lines, metadata_only, section, brief, as_json)
        return present(doc, lines)
    limit = stop[scope]
    if game:
        limit = {"design_only": "design", "prompts": "prompts", "build": "build", "generate": "final"}[scope]
    if write or plan:
        if until == "final" and not game:
            return dict(doc, action="REPAIR", stage="design", issues=[
                {"code": "E_STAGE_UNSUPPORTED",
                 "reason": "--until final 仅用于 Galgame；视频路线使用 design / prompts / capability / build / preflight。"}])
        doc["director"] = reading.route_director(route)
        game_stages = ("design", "prompts", "build", "final")
        if game and (prepare or refresh_sources or until in ("preflight", "capability", "intake")):
            return dict(doc, action="REPAIR", stage="design", issues=[
                {"code": "E_GALGAME_STAGE", "reason": "视觉小说独立运行，不使用视频预检或阶段回执。用 --until design / prompts / build / final。"}])
        if until and game:
            if until not in game_stages:
                return dict(doc, action="REPAIR", stage="design", issues=[
                    {"code": "E_GALGAME_STAGE", "reason": "未知的 Galgame 阶段：" + str(until)}])
            if game_stages.index(until) < game_stages.index(limit):
                limit = until
        elif until and (limit == "final" or reading.STAGES.index(until) < reading.STAGES.index(limit)):
            limit = until
        doc["stage"] = "design"
        if prepare and limit != "preflight":
            return dict(doc, action="DECLARE_SCOPE", issues=[
                {"code": "E_DELIVERY_SCOPE_BLOCKED", "reason": "--prepare requires generate scope and preflight limit"}])
        try:
            doc["changes"] = _design_transaction(project, route, file, plan)
            if plan:
                return dict(doc, action="PLAN")
            if refresh_sources:
                doc["registered"] = _refresh_registered(project, route, limit)
        except (OSError, ValueError, KeyError, AttributeError, TypeError, RuntimeError) as exc:
            issue = _design_exception_issue(exc)
            return dict(doc, action="REPAIR", issues=[issue, *getattr(exc, "issues", [])])
    if route == "drama":
        doc["design_authoring"] = {
            "scaffold": f"{command} contract scaffold --project {qproject} --artifact drama_plan",
            "patch_field": f'{command} project apply {qproject} --plan --op \'{{"op":"set","target":"drama_plan","selector":{{"shot_id":"<SHOT_ID>"}},"field":"<点号字段>","value":<新值>}}\'',
            "note": "改少量已有字段优先用 project apply --op 局部补丁（operations set），校验通过去掉 --plan 落盘；不要写 Python 深拷贝重提整稿。"
                    "剧情、表演与调度写在自然语言导演母稿和 H3 原生提示词；drama-plan.json 只写最小执行合同，state_timeline 仅登记需要真实参考图绑定的稳定视觉状态资产，不自动展开文字状态草稿。",
        }
        doc["audio_direction"] = {
            "draft": "task/drama/drama-plan.json",
            "scaffold": f"{command} contract scaffold --project {qproject} --artifact drama_plan",
            "validate": f"{command} contract validate --project {qproject} --artifact drama_plan",
            "direct": f"{command} audio direct --project {qproject}",
            "produce": f"{command} audio produce --project {qproject}",
            "timing": f"{command} audio timing --project {qproject}",
        }
    task_type = reading.detect_task_type(project, route) if not game else None
    build_checks = None
    format_result = None
    resume_stage = "design"
    if write and not plan and not game and not refresh_sources and not prepare and file is None:
        resume_stage = _resume_walk_stage(project, route, limit)
        if metric is not None and resume_stage != "design":
            metric["resumed_from"] = resume_stage
    for stage in (("design", "prompts", "build", "final") if game else reading.STAGES):
        if not game and stage != "intake" and reading.STAGES.index(stage) < reading.STAGES.index(resume_stage):
            continue
        doc["stage"] = stage
        if stage == "capability":
            platform = reading.locked_platform(project)
            if platform["engine"] == "unknown":
                try:
                    choices = _engine_declarations(project)
                    distinct = set(choices.values())
                    code = "E_ENGINE_DECLARATION_CONFLICT" if len(distinct) > 1 else "E_ENGINE_LOCK_REQUIRED"
                    reason = "; ".join(platform["reasons"]) or "engine is not confirmed"
                except (OSError, ValueError) as exc:
                    choices, code, reason = {}, "E_ENGINE_DECLARATION_INVALID", str(exc)
                doc.update(action="CONFIRM_ENGINE", engine_declarations=choices,
                           issues=[{"code": code, "reason": reason,
                                    "action": "Resolve original engine declarations. Confirm the same selected engine; "
                                              "only a never-selected project can use --engine to choose for the first time."}])
                break
        if stage == "intake":
            if limit == stage:
                doc.update(action="DELIVER")
                break
            continue
        if stage == "capability" and write and prepare:
            result = project_prepare(project)
            if result["status"] != "READY":
                doc.update(action={"USER_DECISION_REQUIRED": "PREPARE_AUTHORIZATION",
                                   "CREATIVE_DECISION_REQUIRED": "REPAIR"}.get(result.get("status"), "RESOLVE_DEPENDENCIES"),
                           issues=result.get("issues") or [])
                break
            # READY includes preflight. Resume the same delivery check as normal advance.
            doc["stage"] = stage = "preflight"
            doc["verified"].extend(["capability", "build"])
        elif stage == "capability":
            if write and not prepare and (project / "task/capability-requests.json").is_file():
                t0 = time.perf_counter()
                sync_info = _capability_sync_probe(project)
                doc.setdefault("auto_mechanics", {})["capability_sync"] = sync_info
                _mark("probes_ms", "capability_sync", t0)
                if sync_info.get("status") == "NOT_RUN":
                    doc.setdefault("advisories", []).append(
                        "能力派生同步未执行完成：" + str(sync_info.get("reason") or "")[:200]
                        + "（不手改哈希；随后仍按真实技术门禁检查，若因提示词未齐导致，将在 prompts 产物检查中给出具体文件）")
            t0 = time.perf_counter()
            issues = cli.capability_gate(project)
            _mark("stages_ms", "capability", t0)
            if issues:
                reported = _advance_actionable_issues(issues, project)
                doc.update(action="REPAIR", issues=reported)
                break
        else:
            # Refresh deterministic derived contracts before checking so resuming past design
            # never fails solely on stale/missing segment-plan or job_contexts.
            if write and not game and stage in ("prompts", "capability", "build", "preflight"):
                t0 = time.perf_counter()
                ok, derive_issues, derived_status = _refresh_derived_contracts(
                    project, route, stage,
                    prepare_only=(route == "motion_transfer" and stage == "prompts"))
                _mark("context_ms", "artifact_compile", t0)
                if derived_status:
                    doc["derived"] = derived_status
                if not ok:
                    doc.update(action="REPAIR", stage=stage,
                               issues=_advance_actionable_issues(derive_issues, project))
                    break
            if stage == "build" and not game and limit == "preflight":
                if format_result is None and route != "galgame":
                    format_result = cli._gate_format_check(project)
                build_checks = cli.build_and_preflight(project, route, not write, task_type,
                                                       format_result=format_result)
            t0 = time.perf_counter()
            if build_checks is not None:
                result = next(build_checks)
            else:
                if (format_result is None and route != "galgame"
                        and stage in ("prompts", "build", "preflight", "final")):
                    format_result = cli._gate_format_check(project)
                result = cli.check_stage(project, stage, route=route, no_write=not write,
                                         task_type=task_type, format_result=format_result)
            _mark("stages_ms", stage, t0)
            if result["status"] != "PASS":
                reported = result.get("issues") or [cli._gate_not_run(
                    "E_STAGE_CHECK_NOT_RUN" if result["status"] == "NOT_RUN" else "E_STAGE_BLOCKED",
                    "scripts/h3av.py", f"{stage}: checker returned no issue details")]
                reported = _advance_actionable_issues(reported, project)
                action = "RESOLVE_DEPENDENCIES" if result.get("status") == "NOT_RUN" else "REPAIR"
                doc.update(action=action,
                           issues=reported, status=result.get("status"),
                           hints=result.get("hints", []), advisories=result.get("advisories", []))
                break
            if stage == "build" and not game:
                issues = cli.capability_gate(project, runtime=True)
                if issues:
                    doc.update(action="REBUILD", issues=_advance_actionable_issues(issues, project))
                    break
        doc["verified"].append(stage)
        if route == "drama" and stage == "design":
            t0 = time.perf_counter()
            probe = _asset_production_probe(project, plan_doc=read_json(project / "task/drama/drama-plan.json", None))
            _mark("probes_ms", "asset_production", t0)
            if probe and probe.get("status") == "NEEDS_PRODUCTION":
                probe["advisory"] = True
                probe["note"] = (
                    "非阻断资产缺口参考：资产声明/角色出场不等于强制生图，文字描述可直接生成；"
                    "是否生成身份/场景/道具参考图由导演按需决定，task advance 不因此停止。"
                    "只有 Job 明确绑定且缺失的文件会在 build/preflight 被真实文件检查拦截。")
                doc["asset_production"] = probe
                doc.setdefault("advisories", []).append(
                    "存在视觉资产声明缺口（参考图尚未生产），仅作导演按需参考，不阻断 task advance。")
        if write and not game and ((stage == "design" and limit != "design") or (
                route == "motion_transfer" and stage == "prompts"
                and limit in ("capability", "build", "preflight"))):
            t0 = time.perf_counter()
            ok, derive_issues, derived_status = _refresh_derived_contracts(
                project, route, stage,
                prepare_only=(route == "motion_transfer" and stage == "design"))
            _mark("context_ms", "artifact_compile", t0)
            if derived_status:
                doc["derived"] = derived_status
            if not ok:
                doc.update(action="REPAIR", issues=_advance_actionable_issues(derive_issues, project))
                break
        if stage == limit:
            completion = None
            if stage == "preflight" and not game and scope == "generate":
                completion = _video_generation_completion(project, route)
            if completion:
                # Generation and full-film merge are complete, but delivery is
                # only accepted by the existing final gate (visual review,
                # acceptance, request evidence and deliverable consistency).
                transition = _finalize_video_delivery(
                    project, route, completion,
                    no_write=not write, task_type=task_type)
                verified_add = transition.pop("verified_add", None)
                doc.update(transition)
                if verified_add and verified_add not in doc["verified"]:
                    doc["verified"].append(verified_add)
                break
            doc["action"] = "REVIEW_EXECUTION_AUTHORIZATION" if limit == "preflight" else "DELIVER"
            break

    # Do not revalidate a broken plan or expand audio queues before its repair.
    broken_plan = any(i.get("artifact_id") == "drama_plan" and i.get("code") in
                      ("E_SCHEMA_INVALID", "E_ARTIFACT_MISSING") for i in doc["issues"])
    audio_requested = bool(details) or (
        stage in ("design", "prompts")
        and (write or (not brief and not metadata_only and section in (None, "capabilities"))))
    if route == "drama" and not broken_plan and audio_requested:
        t0 = time.perf_counter()
        doc["audio_direction"]["auto"] = _drama_audio_probe(project)
        _mark("probes_ms", "drama_audio_probe", t0)
        t0 = time.perf_counter()
        from drama_timeline import design_choices, project_review_targets
        targets = project_review_targets(project)
        if targets:
            platform = reading.locked_platform(project)
            try:
                cfg = read_json(project / "task/build-config.json", {}) or {}
                transport = (cfg.get("execution_policy") or {}).get("tela_transport", "cli")
            except (ValueError, AttributeError, OSError):
                transport = None
            doc["audio_direction"]["design_choices"] = design_choices(targets, platform["engine"], transport)
        _mark("probes_ms", "drama_audio_choices", t0)
    if not plan and not metadata_only and (doc.get("stage") == "final" or doc["action"] == "DELIVER"):
        import knowledge_architecture as ka
        excluded = ka.resolve(route, root=project, contract=contract)["states"]["excluded"]
        guide = ka.writing_brief(route, "final", excluded=excluded, contract=contract)
        if guide:
            doc["writing"] = guide
    if plan or (write and doc["action"] == "DELIVER"):
        return doc
    if not game and doc["stage"] == "final" and doc.get("generation"):
        doc["commands"] = {"film_review": f'{command} film-review "{project / doc["generation"]["file"]}" --project {qproject} --route {route} --out "{project / "review"}"'}
        if len(doc["generation"].get("segments") or []) > 1:
            doc["commands"]["merged_seams"] = (
                f'{command} film-review seam --route {route} --project {qproject} --job all --merged')
        doc["required_outputs"] = ["task/reviews/receipt.json"]
        if write:
            return doc
    stage = doc["stage"]
    if doc.get("action") == "DELIVER" and doc.get("delivery"):
        delivery = doc["delivery"]
        lines.append(f"生成与合成已完成：{delivery.get('file')}（sha256 {str(delivery.get('sha256'))[:12]}…，"
                     f"{len(delivery.get('segments') or [])} 段）")
        return present(doc, lines)
    if game:
        skill = reading.route_director(route)
        navigation = (reading.knowledge_browse(route, stage, root=project, contract=contract)
                      if stage in ("design", "prompts") else None)
        plan = reading.standalone_plan(skill, route=route, include_writing=bool(navigation) and not metadata_only,
                                       excluded=navigation["states"]["excluded"] if navigation else ())
        plan.update(stage=stage, platform={"engine": "not_applicable"})
        if navigation:
            plan["knowledge_navigation"] = navigation
    else:
        t0 = time.perf_counter()
        plan = reading.reading_plan(project, route, "preflight" if stage == "final" else stage, scope,
                                    include_writing=not metadata_only,
                                    include_navigation=details or section == "capabilities")
        _mark("context_ms", "reading_plan", t0)
    if plan.get("writing"):
        doc["writing"] = plan["writing"]
    doc["platform"] = plan["platform"]
    doc["director"] = plan.get("director")
    doc["materials"] = plan["current"]
    doc["reference_materials"] = plan["on_demand"]
    doc["focus_sources"] = plan.get("focus_sources", [])
    if not metadata_only and stage in ("intake", "design", "prompts") and section in (None, "capabilities"):
        import director_intent
        doc["creative_brief"] = director_intent.creative_brief(project, route)
        if route in ("drama", "dance", "motion_transfer"):
            doc["creative_handoff"] = director_intent.creative_handoff(
                route, stage=stage, design_verified=stage == "prompts" and (
                    "design" in doc["verified"] or resume_stage == "prompts"), issues=doc["issues"])
    if route == "dance" and stage in ("design", "prompts"):
        import dance_singing
        try:
            doc["performance_audio"] = dance_singing.planning_audio(project, plan["platform"]["engine"])
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            doc["performance_audio"] = {"status": "NOT_RUN", "reason": str(exc)[:200]}
    if route in ("dance", "motion_transfer") and audio_requested:
        from audio_production import performance_events
        status = doc.get("performance_audio") or {}
        try:
            if events := performance_events(project, route):
                status["timed_layers"] = {
                    "execution": "NOT_RUN", "events": len(events),
                    "unbound_post": [event["event_id"] for event in events
                                     if event["production"] == "post" and not event.get("audio_asset_id")],
                    "guide": "skills/h3-multimodal-prompt/references/sound-and-language.md"}
        except (OSError, ValueError) as exc:
            status["timed_layers"] = {"execution": "NOT_RUN", "error": str(exc)}
        if status:
            doc["performance_audio"] = status
    brief = brief and not section
    include_full = not brief and not section
    if not metadata_only and (section == "sources" or (write and details)):
        try:
            doc["stage_context"] = reading.stage_context(plan)
        except (OSError, ValueError, TypeError) as exc:
            doc["stage_context"] = {"status": "NOT_RUN", "source_pages": [],
                                    "note": f"阶段原文未成功取得：{exc}；不得当成已读"}
            doc["issues"].append({"code": "E_STAGE_CONTEXT_UNAVAILABLE", "reason": str(exc),
                                  "action": "修复源文件或使用 reading plan/page 后重新查询"})
    source_stage = plan["stage"]
    doc["commands"] = {
        **doc.get("commands", {}),
        "reading_plan": f'{command} reading plan --project {qproject} --stage {source_stage}',
        "read_source": f'{command} reading page --project {qproject} --stage {source_stage} --path "<PATH>" --text --max-lines 60',
        "recheck": doc["next_query"],
    }
    if route == "dance" and stage in ("generate", "final"):
        doc["commands"]["dance_seams"] = f'{command} film-review seam --route dance --project {qproject} --job all'
    if game:
        galgame_outputs = ["task/galgame/assets.json", "task/galgame/story-master.json", "game/script.rpy"]
        doc["commands"].update(reading_plan=f"{command} reading plan --skill {skill}",
                               read_source=f'{command} reading page --skill {skill} --path "<PATH>" --text --max-lines 60',
                               galgame_check=f"{command} galgame check --project {qproject}",
                               galgame_lint=f"{command} galgame lint --project {qproject}")
        if stage in ("prompts", "build", "final"):
            doc["commands"].update(galgame_run=f"{command} galgame run --project {qproject}",
                                   galgame_build=f"{command} galgame build --project {qproject}",
                                   galgame_web_build=f"{command} galgame web-build --project {qproject}")
    for page in doc.get("stage_context", {}).get("source_pages", []):
        if page.get("next_cursor"):
            page["continue_command"] = (doc["commands"]["read_source"].replace("<PATH>", page["path"])
                                        + f' --cursor "{page["next_cursor"]}"')
    if (route == "drama" and stage in ("intake", "design", "prompts")
            and not metadata_only and (write or details or section == "capabilities")):
        import knowledge_architecture as ka
        t0 = time.perf_counter()
        try:
            doc["drama_direction"] = ka.drama_guidance(project)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            doc["drama_direction"] = {"status": "NOT_READY", "reason": str(exc)[:240]}
        _mark("context_ms", "drama_guidance", t0)
    if stage in ("design", "prompts"):
        if not metadata_only:
            doc["commands"]["capabilities"] = doc["next_query"] + " --section capabilities"
            context = f'{command} knowledge context --project {qproject}'
            if route == "drama":
                doc["commands"]["drama_job"] = context + ' --job "<JOB>"'
            elif route == "motion_transfer":
                doc["commands"]["segment_context"] = context + ' --shot "<SEGMENT_ID>"'
            elif route == "galgame":
                doc["commands"]["scene_context"] = context + ' --shot "<SCENE_ID>"'
        if route == "motion_transfer" and stage == "design":
            doc["commands"]["source_plan"] = f'python tools/source_timeline.py plan --project {qproject}'
        if plan.get("knowledge_navigation") and (details or section == "capabilities"):
            doc["knowledge_navigation"] = plan["knowledge_navigation"]
        doc["commands"]["knowledge_browse"] = f"{command} knowledge browse --route {route} --stage {stage}"
        if route == "dance" and stage == "design":
            doc["commands"]["dance_job"] = f'{command} knowledge context --project {qproject} --job "<JOB>"'
    if (details or section == "capabilities") and stage in ("design", "prompts", "capability") \
            and doc["action"] not in ("DELIVER", "REVIEW_EXECUTION_AUTHORIZATION") \
            and not metadata_only:
        try:
            import capability_engine as ce
            opportunities = ce.stage_opportunities(plan, project, repo=REPO)
            doc["director_opportunities"] = opportunities
            if isinstance(doc.get("creative_brief"), dict):
                doc["creative_brief"]["cross_domain_navigation"] = ce.compact_navigation(opportunities)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            doc["director_opportunities"] = {"status": "NOT_RUN", "note": str(exc)}
    if section == "review" and stage in ("prompts", "capability", "build", "preflight"):
        doc["commands"]["audit_basis"] = f'{command} audit-basis --project {qproject}'
        doc["semantic_review"] = {
            "required": False,
            "reviewer_mode": "independent",
            "review_policy": "art_director_review",
            "review_scope": "story_branches_assets_prompts" if route == "galgame" else "full_creative_chain",
            "review_evidence_dir": "task/reviews/prompt-review-calls/",
            "review_status": "NOT_RUN",
            "requires_markdown_report": False,
            "review_inputs": (["story_master", "assets", "renpy_script", "prompts"] if route == "galgame"
                              else ["transfer_plan", "motion_sequence", "handoffs", "prompts"] if route == "motion_transfer"
                              else ["director_plan", "storyboard", "performance_design",
                                    "choreography" if route == "dance" else "dialogue_performance",
                                    "prompts", "references", "handoffs"]),
            "rules": ["core/quality/art-director-review.md",
                      "core/quality/prompt-self-audit.md",
                      "core/quality/director-sovereignty.md"],
            "supports_incremental": route in ("dance", "drama"),
            "visual_access": False,
            "host_transport": "host_native_session",
            "external_cli": "forbidden",
            "allow_self_review": False,
            "fallback_status": "NOT_RUN",
            "blocking_severities": ["BLOCKER", "MAJOR"],
        }
    if "semantic_review" in doc:
        doc["semantic_review"].update(
            review_profile=route,
            independent_only=True,
            review_object="full_creative_work")
        import review_receipt
        command_key = "review_host" if review_receipt.review_policy() == "signed" else "review_native"
        entry = "host --signed" if command_key == "review_host" else "audit --project " + qproject + " --native CREATOR_SESSION"
        doc["commands"][command_key] = f"{command} review {entry}"
    if route in ("dance", "drama", "motion_transfer") and stage in ("design", "prompts"):
        doc["commands"]["picture_budget"] = (
            f'{command} capability context --project {qproject} --job "<JOB>" --section conditions')
    if stage in ("design", "prompts", "build", "preflight", "final"):
        doc["commands"]["check"] = f'{command} check --project {qproject} --stage {stage} --json --no-write'
    if doc["action"] == "CONFIRM_ENGINE":
        doc["commands"]["confirm_existing"] = f'{command} project engine confirm {qproject}'
        if not doc.get("engine_declarations") and doc["issues"][0]["code"] == "E_ENGINE_LOCK_REQUIRED":
            doc["commands"]["first_selection_examples"] = [
                f'{command} project engine confirm {qproject} --engine {name}'
                for name in engine_lock.ENGINES]
    if stage == "build" and not game:
        doc["commands"]["build_after_fix"] = f'{command} build --project {qproject}'
    if stage == "preflight":
        doc["commands"]["preflight_after_fix"] = f'{command} run --project {qproject} --preflight-only'
    if stage == "capability":
        doc["decision_context"] = {
            "command": f'{command} capability context --project {qproject}',
            "prerequisites": ["authoritative Job plan", "locked engine", "draft task/build-config.json",
                              "task/capability-requests.json"],
        }
    if doc["issues"] and (details or section == "repair") and (include_full or section == "repair"):
        doc["repair_context"] = _repair_navigation(doc, plan, command, qproject)
    doc["required_outputs"] = {
        "intake": ["project.manifest.json"], "design": cli.GATE_PLAN_CANDIDATES[route],
        "prompts": [cli.GATE_PROMPT_PATTERN[route]],
        "capability": ["task/director-manuscript.md"],
        "build": galgame_outputs if game else ["project.json", "task/capability-execution-receipt.json"],
        "preflight": ["project.json"], "final": galgame_outputs if game else ["task/reviews/receipt.json"],
    }[stage]
    if route in ("drama", "dance", "motion_transfer") and (project / "task/edit/edit-plan.json").is_file():
        doc.setdefault("audio_direction", {})["edit"] = f"{command} edit check --project {qproject}"
    if not metadata_only and (details or section == "capabilities" or (write and stage != "design")):
        t0 = time.perf_counter()
        focus = _director_decision_focus(doc, contract, details=details)
        _mark("context_ms", "director_decisions", t0)
        if focus:
            doc["director_decisions"] = focus
    if write:
        return doc
    if brief or section:
        if section == "recovery":
            _attach_recovery(project, doc, [], metadata_only, section, brief, as_json)
        if brief:
            doc["commands"]["recheck"] = doc["next_query"] + " --brief"
        return present(doc, [])
    lines = [f"{route} · {scope} · {stage} → {doc['action']}",
             "已核对工程门禁（不代表导演设计、创作质量或成片就绪） " + (", ".join(doc["verified"]) or "无"),
             "阶段关键产物（不是完整合同清单） " + ", ".join(doc["required_outputs"])]
    lines.extend(f"  {item['path']} · {item.get('why', '')}" for item in doc["materials"])
    if doc.get("reference_materials"):
        lines.append(f"  按需原文 {len(doc['reference_materials'])} 项；reading plan --details / page 查阅")
        if not details:
            doc.pop("reference_materials")
    opportunities = doc.get("director_opportunities")
    if opportunities and not as_json:
        note = opportunities.get("note")
        lines.append("导演能力导航：" + opportunities["status"] + (" — " + note if note else ""))
        for group, rows in opportunities.get("groups", {}).items():
            lines.append("  " + group)
            lines.extend(f"    {row['id']} · {row['purpose']} · {row['request_state']}" for row in rows)
    if doc.get("decision_context"):
        lines.append("  决策总览 " + doc["decision_context"]["command"])
    lines.extend(f"  {issue['code']} · {issue['reason']} · {issue['action']}" for issue in doc["issues"])
    for repair in doc.get("repair_context", {}).get("items", []):
        lines.append(f"  修复依据 {repair['code']} · {repair['artifact_path']} · {repair['repair']}")
        for ref in repair["sources"]:
            lines.append("    " + ref.get("read_outline", ref["path"]))
    lines.extend(doc.get("hints", []))
    if doc.get("note"):
        lines.append(doc["note"])
    context = doc.get("stage_context")
    if context and not as_json:
        lines.append("阶段原文：" + context["status"] + " — " + context["note"])
        for page in context["source_pages"]:
            lines.extend([f"--- {page['path']} · {page['start_line']}–{page['end_line']} ---", page["text"]])
            if page.get("continue_command"):
                lines.append("续读：" + page["continue_command"])
    if doc.get("semantic_review"):
        review = doc["semantic_review"]
        lines.append(f"艺术审核：{review.get('review_policy')} · {review.get('reviewer_mode')} · "
                     f"{review.get('review_status')} · {review.get('review_artifact')}")
    if doc.get("semantic_review_head"):
        head = doc["semantic_review_head"]
        lines.append(f"待审回执：{head.get('receipt')} · {head.get('status')} · {head.get('review_policy')}")
    lines.append("重新查询：" + doc["next_query"])
    if doc.get("audio_direction") and not as_json:
        lines.extend(doc["audio_direction"][k] for k in ("scaffold", "validate", "direct", "produce", "timing")
                     if k in doc["audio_direction"])
    _attach_recovery(project, doc, lines, metadata_only, section, brief, as_json)
    return present(doc, lines)


def cmd_task(args) -> int:
    project = project_path(args.dir)
    if args.task_cmd == "advance":
        # --scope 归一为 --until 阶段上限（--until 优先），并清空 args.scope 避免误作 delivery_scope 触发冲突。
        scope_to_until = {
            "design": "design", "design_only": "design", "prompts": "prompts",
            "capability": "capability", "build": "build", "preflight": "preflight",
            "final": "final", "generate": "preflight",
        }
        raw_scope = getattr(args, "scope", None)
        if not args.until and raw_scope in scope_to_until:
            args.until = scope_to_until[raw_scope]
        args.scope = None
        if getattr(args, "brief", False):
            args.details = False
        if not project.is_dir():
            raise ValueError("project not found")
        import run_metrics
        if args.plan:
            return _print_advance(args, project)
        with run_metrics.timed(project, "task_advance", until=args.until) as metric:
            code = _print_advance(args, project, metric)
            metric["exit_code"] = code
            return code
    if args.task_cmd == "next":
        if not project.is_dir():
            raise ValueError(f"工程目录不存在：{project}")
        _print_next(args, project)
        return 0
    if args.task_cmd == "split-prompts":
        if not project.is_dir():
            raise ValueError(f"工程目录不存在：{project}")
        import prompt_master
        try:
            doc = prompt_master.split_master(
                project, master_rel=args.master or prompt_master.MASTER_REL,
                force=args.force, check=args.check)
        except prompt_master.PromptMasterError as exc:
            emit(args, {"status": "BLOCKED", "reason": str(exc)}, [f"BLOCKED  {exc}"])
            return 1
        lines = [
            f"提示词母文件拆分：{doc['status']}｜母文件 {doc['master']}｜Job {doc['jobs']}",
            f"  本次写入 {len(doc['written'])}｜未变化 {len(doc['unchanged'])}｜冲突 {len(doc['conflicts'])}",
        ]
        if doc["written"]:
            lines.append("  写入：" + ", ".join(doc["written"]))
        if doc["conflicts"]:
            lines.append("  冲突（需核对后 --force 覆盖）：" + ", ".join(doc["conflicts"]))
        emit(args, doc, lines)
        return 0 if doc["status"] in ("SPLIT", "IN_SYNC") else 1
    if args.task_cmd == "reconcile":
        if not project.is_dir():
            raise ValueError(f"工程目录不存在：{project}")
        import director_map
        doc = director_map.build_director_map(project)
        if args.write:
            director_map.write_map(project, doc)
        summary = doc.get("summary") or {}
        lines = [
            f"导演对账：{doc.get('status')}｜路线 {doc.get('route')}｜镜头 {summary.get('shots', 0)}｜"
            f"提示词锚点 {summary.get('shots_with_prompt_anchor', 0)}｜"
            f"有效 Job 输出 {summary.get('jobs_with_valid_output', 0)}｜"
            f"绑定生成文件的镜头 {summary.get('shots_with_output_binding', 0)}｜"
            f"已逐镜验证 {summary.get('shots_verified', 0)}｜问题 {len(doc.get('issues') or [])}",
            *[f"  - {i.get('code')}: {i.get('reason')}" for i in (doc.get("issues") or [])[:20]],
        ]
        if args.write:
            lines.append(f"已写入 {director_map.MAP_PATH}")
        emit(args, doc, lines)
        return 0 if doc.get("status") == "MAPPED" else 1
    if not (project / "project.json").is_file():
        raise ValueError(f"不是工程目录（缺 project.json）：{project}")
    sub = args.task_cmd
    if sub == "start":
        result = task_control.start_task(
            project, task_id=args.task_id,
            build_only=args.build_only, generate_only=args.generate_only,
            dry_run=args.dry_run, build_args=args.build_arg,
            run_args=args.run_arg, segments=args.segments,
            from_seg=args.from_seg, to_seg=args.to_seg)
        lines = [f"OK 任务已启动 {result['task_id']}",
                 f"  状态 {result['state']}｜日志 {result['log']}",
                 f"  查看 python scripts/h3av.py task status {project} --id {result['task_id']}"]
        emit(args, result, lines)
        return 0
    if sub == "list":
        rows = task_control.list_tasks(project)
        lines = [f"任务 {len(rows)} 个｜{project}"]
        for row in rows:
            lines.append(f"  {row.get('task_id')}｜{row.get('state')}｜"
                         f"{row.get('phase')}｜pid={row.get('pid') or '-'}")
        emit(args, {"tasks": rows}, lines)
        return 0
    if sub == "status":
        result = (task_control.monitor_task(project, args.task_id) if args.monitor
                  else task_control.status_payload(project, args.task_id))
        lines = [f"{result['task_id']}｜{result['state']}｜{result['phase']}"
                 f"｜pid={result.get('pid') or '-'}｜alive={result['alive']}"]
        if result.get("attention"):
            lines.append("  [注意] " + result["attention"])
        lines.append(f"  日志 {result['log_path']}")
        emit(args, result, lines)
        return 0
    if sub == "logs":
        lines = task_control.tail_log(project, args.task_id, args.lines)
        emit(args, {"lines": lines}, ["".join(lines).rstrip("\n")] if lines else ["（没有日志）"])
        return 0
    if sub == "rerun":
        result = task_control.rerun_task(
            project, segments=args.segments, from_seg=args.from_seg,
            to_seg=args.to_seg, purge=args.purge, dry_run=args.dry_run)
        if result.get("dry_run"):
            lines = [result.get("message") or "将归档旧产物并启动整片重跑"]
            reset = result.get("reset") or {}
            if reset.get("would_remove"):
                lines.append("  将移出：" + "、".join(reset["would_remove"]))
        else:
            lines = [f"OK 重跑已启动 {result['task_id']}（{result.get('scope', '全片')}）"]
            reset = result.get("reset") or {}
            if reset.get("archive"):
                lines.append("  旧产物归档 " + reset["archive"])
            lines.append(f"  查看 python scripts/h3av.py task status {project} --id {result['task_id']}")
        emit(args, result, lines)
        return 0
    if sub == "reset":
        result = task_control.reset_task(
            project, purge=args.purge, keep_state=args.keep_state,
            keep_log=args.keep_log, dry_run=args.dry_run)
        if result.get("dry_run"):
            lines = ["将移出：" + ("、".join(result["would_remove"]) or "无")]
        elif result["removed"]:
            lines = [f"已处理 {len(result['removed'])} 个旧文件",
                     "  归档 " + (result.get("archive") or "（已直接删除）")]
        else:
            lines = [result.get("message") or "没有需要 reset 的旧产物"]
        emit(args, result, lines)
        return 0
    action = {"pause": "pause", "resume": "run", "stop": "stop"}[sub]
    result = task_control.request_control(project, args.task_id, action, expected=args.expect)
    emit(args, result,
         [f"OK {sub} 已请求：{result['task_id']} -> {result['state']}",
          "  暂停/停止都在当前段结束后生效，不是进程挂起"])
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="H3 工程与配置管理（CLI 唯一执行入口）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add_json(p):
        p.add_argument("--json", action="store_true", help="机器可读输出")
        return p

    p = add_json(sub.add_parser("project", help="工程登记与状态"))
    psub = p.add_subparsers(dest="sub", required=True)
    batch = add_json(psub.add_parser(
        "apply", help="按合同批量校验与提交设计源（支持全量 --file 或局部 --op set 补丁），绝不签发审核"))
    batch.add_argument("dir")
    batch.add_argument("--file", help="事务 JSON 文件或 - 表示 stdin（只给 --op 时可省略）")
    batch.add_argument("--op", action="append", default=[],
                       help='追加一条局部 operations 补丁 JSON，可重复；例：{"op":"set","target":"drama_plan","selector":{"shot_id":"SH01"},"field":"camera.movement","value":"slow push in"}（field 须为已存在点号字段，selector 支持 shot_id/segment_id/scene_id/line_id/motion_id）')
    batch.add_argument("--plan", action="store_true", help="只预演校验不写盘")
    batch.add_argument("--details", action="store_true", help="出错时附带完整 issues（默认只给前 20 条摘要）")
    pe = add_json(psub.add_parser("edit", help="从标准输入读取 JSON，校验、保存或撤销分段源文件修改"))
    pe.add_argument("dir")
    pe.add_argument("--job", required=True)
    add_json(psub.add_parser("list", help="列出已登记工程"))
    pa = add_json(psub.add_parser("add", help="登记工程"))
    pa.add_argument("dir")
    pcr = add_json(psub.add_parser("create", help="新建工程骨架并登记"))
    pcr.add_argument("dir", nargs="?", help="目标目录（省略则用默认父目录 + --name）")
    pcr.add_argument("--name", help="工程名（默认取目录名）")
    pcr.add_argument("--template", default="dance", choices=TEMPLATES, help="工程模板")
    pcr.add_argument("--episodes", type=int, help="多集短剧总集数，共用一份母稿和资产")
    pcr.add_argument("--scope", choices=("design_only", "prompts", "build", "generate"),
                     default="prompts", help="交付范围；默认提示词，不授予生成权限")
    pcr.add_argument("--engine", default="auto", choices=("auto", "comfyui", "tela"),
                     help="comfyui/tela 为显式指定；auto 按包默认 default_engine 或本机能力门路由"
                          "（未显式接受路由时为 PROVISIONAL 锁）。用户指定了引擎时直接传对应值")
    pcr.add_argument("--workflow",
                     help="用户自带的 ComfyUI API 工作流文件：给出即按 comfyui 建项并写用户显式锁，"
                          "原样收为 workflow.api.json；与 --engine tela 冲突")
    pcr.add_argument("--accept-route", action="store_true",
                     help="与 --engine auto 同用：接受能力门路由并写成 CONFIRMED 锁定，"
                          "账本记为 capability_route_accepted，不冒充用户显式指定")
    pcr.add_argument("--projects-home", help="默认父目录（缺省 $H3AV_PROJECTS_HOME 或 ~/H3Projects）")
    pcr.add_argument("--force", action="store_true", help="允许已有素材的非空目录；不覆盖预留工程文件")
    pcr.add_argument("--no-register", action="store_true", help="只建目录不登记")
    for _name, _help in (("prepare", "统一工程准备：同步→资产→能力/回执→Build→Dry Preflight（不生成）"),
                         ("reconcile", "prepare 的别名：统一工程恢复入口（不生成）")):
        pprep = add_json(psub.add_parser(_name, help=_help))
        pprep.add_argument("dir")
        pprep.add_argument("--segments", help="目标段（如 SEG05,SEG06）")
        pprep.add_argument("--from-seg", dest="from_seg")
        pprep.add_argument("--to-seg", dest="to_seg")
        pprep.add_argument("--plan", action="store_true", help="只输出计划，不写文件、不构建")
    prun = add_json(psub.add_parser("run", help="无人值守跑工程（默认 构建 + 生成）"))
    prun.add_argument("dir")
    prun.add_argument("--dry-run", action="store_true", help="只试构建，配合 --generate-only 只做预检，均不调用 Runner")
    prun.add_argument("--build-only", action="store_true", help="只构建")
    prun.add_argument("--generate-only", action="store_true", help="只生成（跳过构建）")
    prun.add_argument("--detach", action="store_true",
                      help="生成阶段提交后立即返回，任务在系统级独立进程继续；日志 run.log、pid 写 run.pid（非交互环境默认开启）")
    prun.add_argument("--wait", "--no-detach", dest="wait", action="store_true",
                      help="强制前台等待生成完成（交互终端默认；agent/管道默认后台）")
    prun.add_argument("--build-arg", action="append", default=[], help="透传给共享 templates/build.py")
    prun.add_argument("--run-arg", action="append", default=[], help="透传给共享 runner/run_all.py")
    pr = add_json(psub.add_parser("remove", help="从登记里去掉"))
    pr.add_argument("dir")
    ps = add_json(psub.add_parser("show", help="工程状态"))
    ps.add_argument("dir")
    pres = add_json(psub.add_parser("resolution", help="读构建期参考解析清单"))
    pres.add_argument("dir")
    pe = add_json(psub.add_parser("engine", help="工程级引擎视图：列出 / 校验 / 派生；不切换引擎"))
    pesub = pe.add_subparsers(dest="engine_cmd", required=True)
    pel = add_json(pesub.add_parser("list", help="列出 ComfyUI / Tela 视图与当前引擎"))
    pel.add_argument("dir")
    pev = add_json(pesub.add_parser("validate", help="校验目标引擎视图"))
    pev.add_argument("dir")
    pev.add_argument("--engine", required=True, choices=list(engine_views.ENGINES))
    ped = add_json(pesub.add_parser("derive", help="派生目标视图，不改当前引擎"))
    ped.add_argument("dir")
    ped.add_argument("--to", required=True, choices=list(engine_views.ENGINES))
    ped.add_argument("--force", action="store_true", help="强制重建 Tela 视图")
    ped.add_argument("--checkpoint", default="", help="显式 Tela 权重文件名")
    ped.add_argument("--quant", default="", help="与 checkpoint 成对的量化")
    per = add_json(pesub.add_parser("refresh", help="重检能力门，确认后更新工程引擎"))
    per.add_argument("dir")
    per.add_argument("--yes", action="store_true",
                     help="确认变更并写入配置（缺省只报告，不改任何文件）")
    pec = add_json(pesub.add_parser("confirm", help="确认原引擎；未选择的新工程可首次明确锁定，不可切换"))
    pec.add_argument("dir")
    pec.add_argument("--engine", choices=list(engine_lock.ENGINES), help="仅首次明确选择，或核对原引擎")
    pec.add_argument("--reason", default="", help="写入锁历史的确认理由")
    pb = add_json(psub.add_parser("backup", help="完整备份工程为 ZIP"))
    pb.add_argument("dir")
    pb.add_argument("--out", help="输出 ZIP（缺省写到工程同级的 backups 命名）")
    pb.add_argument("--include-cache", action="store_true", help="同时备份预览缓存")
    pb.add_argument("--allow-running", action="store_true",
                    help="允许生成任务未结束时记录运行中快照")
    pr = add_json(psub.add_parser("restore", help="从工程备份还原到新目录"))
    pr.add_argument("archive")
    pr.add_argument("--to", required=True, help="还原目标目录")
    pr.add_argument("--force", action="store_true", help="目标非空时覆盖同名文件")
    pr.add_argument("--no-register", action="store_true", help="还原后不登记工程")
    pi = add_json(psub.add_parser("inspect", help="查看备份清单与完整性"))
    pi.add_argument("archive")

    pb = add_json(psub.add_parser("playback", help="成片预览：统一时间线 + 播放器控制"))
    pbs = pb.add_subparsers(dest="playback_cmd", required=True)
    ptl = add_json(pbs.add_parser("timeline", help="合成连续预览 preview.mp4"))
    ptl.add_argument("dir", help="工程目录")
    ptl.add_argument("--write", action="store_true", help="写出 preview-timeline.json")
    add_json(pbs.add_parser("capability", help="播放器后端能力（mpv / 系统）"))
    pop = add_json(pbs.add_parser("open", help="打开单文件时间线连续播放"))
    pop.add_argument("dir", help="工程目录")
    pop.add_argument("--file", help="preview.mp4 / preview.next.mp4")
    pctl = add_json(pbs.add_parser("control", help="播放/暂停/继续/停止/进度/清空"))
    pctl.add_argument("action", choices=("play", "pause", "resume", "stop", "seek", "clear"))
    pctl.add_argument("--arg", help="seek 秒数")

    c = add_json(sub.add_parser("config", help="配置读写"))
    csub = c.add_subparsers(dest="sub", required=True)
    cg = add_json(csub.add_parser("generate", help="从工程事实生成 task/build-config.json（禁止复制示例）"))
    cg.add_argument("dir", help="工程目录")
    cg.add_argument("--write", action="store_true", help="写入配置与 build-config.source.json；默认只检查")
    cg.add_argument("--preflight", action="store_true", help="写入后运行共享 templates/build.py --dry-run")
    cg.add_argument("--reset-workflows", action="store_true",
                    help="危险：丢弃现有 workflows[].set_inputs / 额外 workflow，按模板重建")
    cs = add_json(csub.add_parser("show", help="四层配置 + 生效参数"))
    cs.add_argument("dir")
    cs.add_argument("--job", help="按段解析（写 job 层时必填）")
    cs.add_argument("--config", help="配置相对路径（默认 task/build-config.json）")
    cl = add_json(csub.add_parser("layers", help="每层原始声明"))
    cl.add_argument("dir")
    cl.add_argument("--config", help="配置相对路径（默认 task/build-config.json）")
    cg = add_json(csub.add_parser("get", help="读一个参数"))
    cg.add_argument("dir")
    cg.add_argument("parameter")
    cg.add_argument("--job", help="按段解析")
    cg.add_argument("--config", help="配置相对路径（默认 task/build-config.json）")
    cst = add_json(csub.add_parser("set", help="改一个参数"))
    cst.add_argument("dir")
    cst.add_argument("parameter")
    cst.add_argument("value")
    cst.add_argument("--layer", choices=list(LAYERS), default="project")
    cst.add_argument("--job", help="job 层要写段 id")
    cst.add_argument("--run", help="run 层要写 run id")
    cst.add_argument("--engine", choices=["comfyui", "tela"], help="target 层用哪个引擎")
    cst.add_argument("--from", "--from-seg", dest="from_seg",
                     help="job 层批量写：起始段，如 3 或 S03")
    cst.add_argument("--to", "--to-seg", dest="to_seg",
                     help="job 层批量写：结束段，如 7 或 S07")
    cst.add_argument("--config", help="配置相对路径（默认 task/build-config.json）")
    cst.add_argument("--preview", action="store_true", help="只预览变更，不保存配置")
    cst.add_argument("--force", action="store_true", help="目录里没有也强写")
    cu = add_json(csub.add_parser("unset", help="删一个参数"))
    cu.add_argument("dir")
    cu.add_argument("parameter")
    cu.add_argument("--layer", choices=list(LAYERS), default="project")
    cu.add_argument("--job")
    cu.add_argument("--run")
    cu.add_argument("--engine", choices=["comfyui", "tela"])
    cu.add_argument("--config", help="配置相对路径（默认 task/build-config.json）")

    m = add_json(sub.add_parser("models", help="模型 / LoRA 清单"))
    msub = m.add_subparsers(dest="sub", required=True)
    ml = add_json(msub.add_parser("list", help="列清单"))
    ml.add_argument("--engine", choices=["comfyui", "tela"])
    ml.add_argument("--project", help="工程目录（读 extra_model_paths.yaml）")
    ml.add_argument("--models", help="Tela 模型目录")

    pa = add_json(sub.add_parser("params", help="参数目录与检查"))
    pasub = pa.add_subparsers(dest="sub", required=True)
    show = add_json(pasub.add_parser("show", help="参数中心：来源、可改层、编译值与修改影响"))
    show.add_argument("--project", required=True)
    show.add_argument("--job", help="段编号")
    show.add_argument("--run", help="按运行编号查看账本覆盖")
    show.add_argument("--parameter", help="只查看指定参数")
    show.add_argument("--config", help="构建配置相对路径")
    pl = add_json(pasub.add_parser("list", help="列参数"))
    pl.add_argument("--project", help="工程目录")
    pl.add_argument("--engine", choices=["comfyui", "tela"])
    pl.add_argument("--config", help="配置相对路径（默认 task/build-config.json）")
    pc = add_json(pasub.add_parser("check", help="账本 × 目录 兼容性检查"))
    pc.add_argument("--project", help="工程目录")
    pc.add_argument("--engine", choices=["comfyui", "tela"])
    pc.add_argument("--job", help="按段检查")
    pc.add_argument("--config", help="配置相对路径（默认 task/build-config.json）")

    ass = add_json(sub.add_parser("assets", help="工程素材库：导入 / 列出 / 移除"))
    asub = ass.add_subparsers(dest="sub", required=True)
    aa = add_json(asub.add_parser("add", help="导入本地文件或 URL"))
    aa.add_argument("dir")
    src = aa.add_mutually_exclusive_group(required=True)
    src.add_argument("--file")
    src.add_argument("--url")
    aa.add_argument("--kind", default="", help="素材用途，如 reference_image")
    aa.add_argument("--id", dest="asset_id", default="")
    aa.add_argument("--max-mb", type=int, default=512)
    al = add_json(asub.add_parser("list", help="列出素材"))
    al.add_argument("dir")
    ar = add_json(asub.add_parser("remove", help="从清单移除素材"))
    ar.add_argument("dir")
    ar.add_argument("--id", dest="asset_id", required=True)
    ar.add_argument("--delete-file", action="store_true")
    an = add_json(asub.add_parser("needs", help="从短剧导演设计推导视觉资产需求与缺口（只读）"))
    an.add_argument("dir")
    an.add_argument("--plan", help="drama plan 路径（默认 task/drama/drama-plan.json）")
    af = add_json(asub.add_parser("fulfill", help="登记选定资产并自动绑定参考图权责与槽位"))
    af.add_argument("dir")
    af.add_argument("--requirement", required=True)
    af.add_argument("--file", required=True)
    af.add_argument("--asset-id", default="")
    af.add_argument("--role", default="")
    af.add_argument("--dimensions", default="", help="逗号分隔的权威维度")
    af.add_argument("--control", action="append", help="controls 文本，可重复")
    af.add_argument("--preserve", action="append", help="preserve 文本，可重复")
    af.add_argument("--forbid", action="append", help="forbid 文本，可重复")
    af.add_argument("--jobs", default="", help="逗号分隔 Job id；默认采用需求推导的出场 Job")
    af.add_argument("--approve", action="store_true", help="标记 approval=approved；未确认外观时不要加")
    af.add_argument("--view-role", choices=("master", "reverse", "supplement"), default="",
                    help="场景环境资产的视角职责；通常省略，沿用需求推导出的视角")
    af.add_argument("--view-id", default="", help="supplement 视角的编号（仅 view_role=supplement）")
    af.add_argument("--viewpoint", default="", help="视角说明 JSON（camera_position/look_direction/coverage）或 @文件")
    af.add_argument("--plan", help="drama plan 路径")
    arv = add_json(asub.add_parser("reclassify-view", help="纠正已登记场景资产的视角职责（不改 asset_id/文件/哈希）"))
    arv.add_argument("dir")
    arv.add_argument("--asset-id", required=True)
    arv.add_argument("--view-role", required=True, choices=("master", "reverse", "supplement"))
    arv.add_argument("--view-id", default="", help="supplement 视角的编号（仅 view_role=supplement）")
    arv.add_argument("--viewpoint", default="", help="视角说明 JSON 或 @文件")
    arv.add_argument("--plan", help="drama plan 路径")
    apr = add_json(asub.add_parser("produce", help="按需求调用现有生图链生成缺失资产候选"))
    apr.add_argument("dir")
    apr.add_argument("--requirement", required=True)
    apr.add_argument("--prompt-file", help="生图提示词文件；默认 assets/prompts/<slug>.txt")
    apr.add_argument("--image", action="append", help="额外参考图，可重复；默认附需求派生的母版参考图")
    apr.add_argument("--out-dir", default="")
    apr.add_argument("--asset-role", default="")
    apr.add_argument("--count", type=int, default=1)
    apr.add_argument("--seed", type=int)
    apr.add_argument("--base")
    apr.add_argument("--timeout", type=int)
    apr.add_argument("--canvas-empty", action="store_true")
    apr.add_argument("--aspect-ratio")
    apr.add_argument("--workflow-out")
    apr.add_argument("--authorized", action="store_true", help="已取得用户明确同意生成图像")
    apr.add_argument("--dry-run", action="store_true", help="只打印将执行的命令，不生成")
    apr.add_argument("--plan", help="drama plan 路径")

    t = add_json(sub.add_parser("task", help="工程任务生命周期"))
    tsub = t.add_subparsers(dest="task_cmd", required=True)
    advance = add_json(tsub.add_parser("advance", help="按工程交付上限推进到指定阶段，不启动引擎"))
    advance.add_argument("dir")
    advance.add_argument("--until", choices=("design", "prompts", "capability", "build", "preflight", "final"))
    advance.add_argument("--file", help="可选批量设计输入或 - 表示 stdin")
    advance.add_argument("--plan", action="store_true", help="仅预览设计变更，不写工程")
    advance.add_argument("--refresh-sources", action="store_true", help="仅刷新已登记阶段的来源身份，不证明理解或审核")
    advance.add_argument("--prepare", action="store_true", help="generate 范围内显式执行工程准备与预检，不生成")
    advance.add_argument("--details", action="store_true")
    advance.add_argument("--scope", choices=("design", "design_only", "prompts", "capability", "build",
                                             "preflight", "final", "generate"),
                         help="--until 的兼容别名（design_only→design，generate→preflight，不触发 GPU 生成）；与 --until 同传时 --until 优先")
    advance.add_argument("--brief", action="store_true",
                         help="默认精简输出的显式别名，可与 --json 同传（--details 单独使用时展开完整明细）")
    tsp = add_json(tsub.add_parser("split-prompts", help="将逐 Job 追加完成的 prompts/prompts-master.md 切分为声明的独立提示词文件"))
    tsp.add_argument("dir")
    tsp.add_argument("--master", help="母文件相对路径，默认 prompts/prompts-master.md")
    tsp.add_argument("--force", action="store_true", help="目标提示词已存在且内容不同时允许覆盖")
    tsp.add_argument("--check", action="store_true", help="只核对母文件与目标提示词是否一致，不写盘")
    trc = add_json(tsub.add_parser("reconcile", help="导演镜头→Job/提示词/分镜静帧/生成输出对账（不签发通过）"))
    trc.add_argument("dir")
    trc.add_argument("--write", action="store_true", help="写入 task/director-map.json")
    tn = add_json(tsub.add_parser("next", help="按工程事实查询下一步，不写文件、不启动任务"))
    tn.add_argument("dir")
    tn.add_argument("--scope", choices=("design_only", "prompts", "build", "generate"))
    tn.add_argument("--section", choices=("recovery", "sources", "repair", "capabilities", "review"),
                    help="只输出指定上下文分区与首屏导航；不代替阅读或授权")
    view = tn.add_mutually_exclusive_group()
    view.add_argument("--brief", action="store_true", help="仅首屏指引，含分区查询方式")
    view.add_argument("--details", action="store_true", help="展开完整资料、能力与导演决策问题")
    tn.add_argument("--metadata-only", action="store_true", help="只查询阶段状态和导航，不返回核心正文、工程恢复内容（非阅读）")
    ts = add_json(tsub.add_parser("start", help="后台启动构建/生成任务"))
    ts.add_argument("dir")
    ts.add_argument("--id", dest="task_id")
    tg = ts.add_mutually_exclusive_group()
    tg.add_argument("--build-only", action="store_true")
    tg.add_argument("--generate-only", action="store_true")
    ts.add_argument("--dry-run", action="store_true")
    ts.add_argument("--build-arg", action="append", default=[])
    ts.add_argument("--run-arg", action="append", default=[])
    ts.add_argument("--segments", help="只跑这些段，如 1,5 或 S01,S05")
    ts.add_argument("--from", "--from-seg", dest="from_seg",
                    help="起始段，如 3 或 S03")
    ts.add_argument("--to", "--to-seg", dest="to_seg",
                    help="结束段，如 7 或 S07")
    tl = add_json(tsub.add_parser("list", help="列出工程任务"))
    tl.add_argument("dir")
    tt = add_json(tsub.add_parser("status", help="查看任务状态"))
    tt.add_argument("dir")
    tt.add_argument("--id", dest="task_id")
    tt.add_argument("--monitor", action="store_true", help="指定 ID 查看状态、可用操作与最近日志")
    for name, help_text in (("pause", "请求在当前段结束后暂停"),
                            ("resume", "继续运行"),
                            ("stop", "请求在当前段结束后停止")):
        tp = add_json(tsub.add_parser(name, help=help_text))
        tp.add_argument("dir")
        tp.add_argument("--id", dest="task_id")
        tp.add_argument("--expect", help="仅当监视快照仍有效时请求操作")
    tlog = add_json(tsub.add_parser("logs", help="查看任务日志尾部"))
    tlog.add_argument("dir")
    tlog.add_argument("--id", dest="task_id")
    tlog.add_argument("--lines", type=int, default=30)
    tr = add_json(tsub.add_parser("reset", help="归档或清除旧产物，准备从零重跑"))
    tr.add_argument("dir")
    tr.add_argument("--purge", action="store_true", help="直接删除，不归档")
    tr.add_argument("--keep-state", action="store_true", help="保留 .run_state.json")
    tr.add_argument("--keep-log", action="store_true", help="保留旧 run.log")
    tr.add_argument("--dry-run", action="store_true")
    trr = add_json(tsub.add_parser("rerun", help="一键重跑：整片或指定段"))
    trr.add_argument("dir")
    trr.add_argument("--segments", help="只重跑这些段，如 1,5 或 S01,S05")
    trr.add_argument("--from", "--from-seg", dest="from_seg",
                     help="起始段，如 3 或 S03")
    trr.add_argument("--to", "--to-seg", dest="to_seg",
                     help="结束段，如 7 或 S07")
    trr.add_argument("--purge", action="store_true", help="整片重跑时直接删除旧文件")
    trr.add_argument("--dry-run", action="store_true")

    en = add_json(sub.add_parser("engines", help="扫描本机 ComfyUI / Tela 与模型"))
    ensub = en.add_subparsers(dest="engines_cmd", required=True)
    esc = add_json(ensub.add_parser("scan", help="自动扫描安装位置、模型与 LoRA"))
    esc.add_argument("--project", help="工程目录（读它的 extra_model_paths.yaml）")
    esc.add_argument("--no-runtime", action="store_true", help="不探测 8188 / 8791 服务")
    ese = add_json(ensub.add_parser("set", help="保存用户选择的路径"))
    ese.add_argument("--comfyui-root", help="ComfyUI 安装目录（含 models）")
    ese.add_argument("--tela-bin", help="tela 可执行文件")
    ese.add_argument("--tela-models", help="Tela 模型目录")

    return ap


def main(argv=None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    try:
        if args.cmd == "project":
            return {"apply": cmd_project_apply, "edit": cmd_project_edit, "list": cmd_project_list, "add": cmd_project_add,
                    "create": cmd_project_create, "run": cmd_project_run,
                    "prepare": cmd_project_prepare,
                    "reconcile": cmd_project_prepare,
                    "remove": cmd_project_remove, "show": cmd_project_show,
                    "resolution": cmd_project_resolution,
                    "playback": cmd_project_playback,
                    "backup": cmd_project_backup,
                    "restore": cmd_project_restore,
                    "inspect": cmd_project_inspect,
                    "engine": lambda a: {
                        "list": cmd_project_engine_list,
                        "validate": cmd_project_engine_validate,
                        "derive": cmd_project_engine_derive,
                        "refresh": cmd_project_engine_refresh,
                        "confirm": cmd_project_engine_confirm,
                    }[a.engine_cmd](a)}[args.sub](args)
        if args.cmd == "config":
            return {"show": cmd_config_show, "layers": cmd_config_layers,
                    "get": cmd_config_get, "set": cmd_config_set,
                    "generate": cmd_config_generate,
                    "unset": cmd_config_unset}[args.sub](args)
        if args.cmd == "models":
            return cmd_models_list(args)
        if args.cmd == "params":
            return {"show": cmd_params_show, "list": cmd_params_list, "check": cmd_params_check}[args.sub](args)
        if args.cmd == "assets":
            return cmd_assets(args)
        if args.cmd == "task":
            return cmd_task(args)
        if args.cmd == "engines":
            return cmd_engines(args)
        return 2
    except (OSError, ValueError) as ex:
        print(f"FAIL {ex}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raise SystemExit(main())
