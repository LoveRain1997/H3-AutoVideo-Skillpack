#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H3 共享任务构建器（由 Skillpack 统一维护，直接对显式工程根运行，禁止复制进工程）。

架构边界
- 本脚本只做「把 AI 已经定好的配置落盘 + 静态校验」，不做任何创作决策。
- 输入：task/build-config.json（AI 写）以及它引用的文件
        （提示词、导演计划 / 切段清单 / 分段计划、API 工作流、参考图、音频切片）。
- 输出：workflow*.api.json、project.json、execution-policy.json，
        以及 variants 声明的试片工程文件（project_<name>.json）。
- 不负责：工作流拓扑编辑（加节点、补连线由 AI 直接编辑 API 文件后落盘）、修改提示词、
          启动服务、提交生成、复制或修改 run_all.py。

执行引擎
- build-config 的 engine 缺省 comfyui（工作流 = ComfyUI API 图，要分析节点与映射）。
- engine=tela 时工作流是包内的 Tela 单节点参数模板（templates/tela/），workflows[].source
  可写 skillpack://templates/tela/<文件> 直接引用；节点号固定来自模板文件，不需要分析，
  改参数用 set_inputs。两种引擎只有 engine、模板、映射不同，段规则与提示词通用。

诚实失败
- 映射与节点号必须由 AI 分析工作流后写进配置。本脚本遇到不存在的节点、字段、文件直接失败，
  不猜测、不兜底。所有检查先在内存里跑完，全部通过后才写文件。

用法
    python templates/build.py --project-root <工程根> [--config task/build-config.json] [--dry-run]
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import copy
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCHEMA_ID = "build-config/v1"
MARKER = "## H3 BODY"
MODES = ("dance", "drama", "motion_transfer")
DEFAULT_SOURCE_FILES = {
    "director_plan": "task/drama/drama-plan.json",
    "cuts_manifest": "task/cuts_manifest.json",
    "segment_plan": "task/segment-plan.json",
}
# project.json.scenes[] 里 Runner 认可的键；其余键写进去 Runner 也不会读，直接拒绝
SCENE_KEY_ORDER = ("id", "prompt", "seconds", "shots", "shot_id", "ref_assets", "ref_files",
                   "ref_modifiers", "audio_file", "audio_driver_file", "voice_references", "lyrics_file", "lyrics_reviewed", "lines", "video_ref", "addguide", "extend_from",
                   "latent_extend", "prefix_noise_aug", "video_refs", "source_start", "source_range",
                   "generation_strategy", "first_frame", "last_frame", "pins", "keyframe_until",
                   "render_strategy", "storyboard", "window_plan", "action_previsualization", "visual_dependencies",
                   "video_workflow", "video_map", "seed", "megapixels", "file", "parameters")
SCENE_FIXED = frozenset(("id", "prompt", "seconds", "file", "pins"))      # 只由装配逻辑决定
# 只给构建期读、不写进 project.json 的段级键（写进去 Runner 也不读）：
# shot_execution 按 Job 决定，构建时读 scenes.overrides.<段 id>，作为真实执行策略和导演上下文，不改写正文。
# action_previsualization 则相反：由导演母稿的 Shot 推导出来，写进 project.json 作为正式编译/生成输入，
# 但不允许在 build-config 里手写（母稿是唯一权威）。
# visual_dependencies 同理：导演母稿的 visual_continuity 编译成 Job 节点身份后写入，供正式编译与参考绑定读。
# continuity_contract 只由统一生成意图编译器读取（高层次的“同镜连续/切镜意图”），
# 不写进 project.json，避免变成 Runner 未消费的伪配置。
SCENE_BUILD_ONLY = frozenset(("shot_execution", "action_previsualization", "visual_dependencies", "continuity_contract"))
SCENE_SETTABLE = frozenset(SCENE_KEY_ORDER) - SCENE_FIXED - frozenset(("parameters",)) - SCENE_BUILD_ONLY
OUTPUT_CLASSES = ("SaveVideo", "SaveImage", "SaveAnimatedWEBP", "SaveAnimatedPNG",
                  "SaveAUDIO", "VHS_VideoCombine")
TELA_OUTPUT_CLASSES = ("TelaVideo", "TelaImage")   # Tela 单节点参数模板的节点类型（engine=tela）
ENGINES = ("comfyui", "tela")
SKILLPACK_URL = "skillpack://"                    # workflows[].source 引用包内文件的写法
PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)(?::([A-Za-z_][A-Za-z0-9_]*))?\}")


def _nn_name(idx: int) -> str:
    """{nn} expansion: zero-padded 2 for 1..99; 100+ widens naturally to 3."""
    return f"{idx:02d}"


PIC_REF = re.compile(r"<Picture\s*(\d+)>", re.I)
_NEGATION_TAIL = re.compile(
    r"(?:不要|不得|禁止|避免|不引用|不使用|不能|"
    r"do not|don't|does not|doesn't|never|without|no|not)\s*(?:\w+\s*){0,2}$",
    re.I)


def positive_picture_refs(text: str) -> list[int]:
    """Return only affirmative ``<Picture N>`` references.

    Prompt tags are not a reference declaration: a sentence such as
    “不要引用 <Picture 2>” or “Do not use <Picture 2>” must not make the
    builder think there are two input images.  We inspect the clause before
    each tag (same sentence / line, up to punctuation) and skip negated ones.
    """
    out: list[int] = []
    for m in PIC_REF.finditer(str(text or "")):
        prefix = str(text or "")[max(0, m.start() - 48):m.start()]
        clause = re.split(r"[。！？；;，,\n.!?]", prefix)[-1].strip()
        if _NEGATION_TAIL.search(clause):
            continue
        out.append(int(m.group(1)))
    return out
# 清晰度档 → MP 值（R1）：档位是「向导层确认后写进配置」的结果，模板据此推 MP，再过能力门控。
# custom 档不给推算值，必须显式写 megapixels，或同时写 width 与 height。
QUALITY_MP = {"preview": 0.3, "standard": 0.8, "high": 1.2}
QUALITY_PROFILES = ("preview", "standard", "high", "custom")
# 运行层参数（R2/R3/R4）：段范围 / 段间休息 / 完成后关机。Runner 侧同名键，
# 生效优先级统一为「启动参数 > 本块配置 > 包默认值」。
RUNTIME_KEYS = ("segments", "rest", "shutdown")
# 画幅 / 清晰度在映射里的落点：任一被映射即视为「分辨率已接线」（R1）
RESOLUTION_MAP_KEYS = ("aspect_ratio", "megapixels", "width", "height")


class BuildError(Exception):
    """致命错误：带上下文，直接终止构建。"""


def read_json(path: Path, label: str):
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise BuildError(f"{label} 不存在：{path}")
    except OSError as e:
        raise BuildError(f"{label} 读取失败：{e}")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise BuildError(f"{label} 不是合法 JSON（第 {e.lineno} 行第 {e.colno} 列）：{e.msg}")


def is_api_graph(doc) -> bool:
    """API 格式 = {"节点号": {"class_type": ..., "inputs": {...}}}；界面格式（nodes/links）不算。"""
    return (isinstance(doc, dict) and bool(doc)
            and all(isinstance(v, dict) and isinstance(v.get("class_type"), str) for v in doc.values()))


def is_tela_template(graph) -> bool:
    """Tela 模板 = 恰好一个 Tela 节点；对 ComfyUI 工作流恒为 False。"""
    return (isinstance(graph, dict) and len(graph) == 1
            and isinstance(next(iter(graph.values())), dict)
            and next(iter(graph.values())).get("class_type") in TELA_OUTPUT_CLASSES)


def tela_image_slots(graph) -> int:
    """Tela 模板里参考图槽（ref_image_0, ref_image_1, ...）的数量。"""
    inputs = next(iter(graph.values())).get("inputs") or {}
    return sum(1 for k in inputs if k.startswith("ref_image_") and k[len("ref_image_"):].isdigit())


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def fail_list(title: str, errs: list) -> None:
    if errs:
        raise BuildError("\n  - ".join([title] + [str(e) for e in errs]))


# ---------------------------------------------------------------- skill 仓库定位

def find_skillpack_root(cfg: dict | None = None) -> Path:
    """Build is shared from the Skillpack; resolve validators from this script's repo."""
    root = Path(__file__).resolve().parent.parent
    if not (root / "tools" / "final_format.py").is_file():
        raise BuildError("找不到 Skillpack 校验器 tools/final_format.py；请从 Skillpack 的 templates/build.py 运行")
    return root


def engine_max_segment_seconds(cfg: dict, engine: str) -> int:
    """工程级最长单 Job 时长：Tela 以 profiles.json 为唯一事实源，不接受旧模板的 15。

    ComfyUI 的普通单次上限仍是 15 秒（在策略层校验）；同一 Job 内用
    MiniMaxH3ContextWindows 的 windowed_long_video 可到 600 秒工程防呆上限。
    旧 ComfyUI 示例里的 max_segment_seconds=15 不能提前切碎窗口化长镜头。
    """
    if engine == "tela":
        path = find_skillpack_root(cfg) / "templates" / "tela" / "profiles.json"
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise BuildError(f"Tela 能力档案不可读：{path}（{exc}）") from exc
        cap = doc.get("max_segment_seconds")
        policy = doc.get("single_pass_policy")
        if not isinstance(policy, dict):
            policy = (doc.get("vram_guidance") or {}).get("single_pass_policy")
        if cap is None and isinstance(policy, dict):
            cap = policy.get("max_segment_seconds")
        if not isinstance(cap, (int, float)) or isinstance(cap, bool) or cap <= 0:
            raise BuildError(f"Tela 能力档案缺有效 max_segment_seconds：{path}")
        return int(cap)
    el = load_repo_module(find_skillpack_root(cfg), "engine_limits")
    return int(el.limits_for("comfyui").max_segment_seconds)


# ---------------------------------------------------------------- 工作流文件

def validate_graph(graph: dict, label: str) -> list[str]:
    """引用完整性：所有连线 [节点号, 槽] 都必须指向存在的节点。"""
    errs = []
    for nid, node in graph.items():
        if not isinstance(node, dict) or "class_type" not in node:
            errs.append(f"{label}: 节点 {nid} 缺少 class_type")
            continue
        for f, v in (node.get("inputs") or {}).items():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and isinstance(v[1], int):
                if v[0] not in graph:
                    errs.append(f"{label}: {nid}.{f} -> 不存在的节点 {v[0]}")
    return errs


_MODULES = {}


def load_repo_module(repo: Path, name: str):
    """从 skill 仓库加载一个 tools/ 模块（连续性能力合同、参数账本）。

    这两个模块属于 skill 的能力，不复制进工程：工程里只留产物（合同 + 生效快照）。
    `name` may be a package-relative path such as ``h3_rules/prompt_contract``.
    """
    rel = name.replace(".", "/")
    path = Path(repo) / "tools" / f"{rel}.py"
    if not path.is_file():
        raise BuildError(f"skill 仓库里找不到 tools/{rel}.py（{path}）")
    path = path.resolve()
    source = path.read_bytes()
    digest = hashlib.sha256(source).digest()
    prior = _MODULES.get(path)
    if prior and prior[0] == digest:
        return prior[1]
    mod_name = "_h3_" + rel.replace("/", "_")
    spec = importlib.util.spec_from_file_location(mod_name, path)
    mod = importlib.util.module_from_spec(spec)
    # dataclasses resolves annotations through sys.modules[cls.__module__];
    # a module executed without registration crashes at @dataclass time.
    sys.modules[mod_name] = mod
    try:
        exec(compile(source, str(path), "exec", dont_inherit=True), mod.__dict__)
    except BaseException:
        sys.modules.pop(mod_name, None)
        raise
    _MODULES[path] = (digest, mod)
    return mod


def load_skill_module(cfg: dict, name: str):
    return load_repo_module(find_skillpack_root(cfg), name)


def scene_param_block(params: dict) -> dict:
    """段级生效参数：只留有映射的（没映射的写了也不生效，不进工程）。"""
    out = {}
    for pid, e in (params or {}).items():
        mp = e.get("mapping")
        if not mp:
            continue
        out[pid] = {"value": e.get("value"), "mapping": mp, "source": e.get("source")}
    return out


def segment_parameter_scope(segments_total: int, segments_with_overrides: int) -> dict:
    """段级参数的覆盖声明：为空时也要说明为什么为空，别让审查看成缺口。"""
    n = int(segments_with_overrides or 0)
    total = int(segments_total or 0)
    return {
        "mode": "per_job" if n else "none",
        "jobs_with_overrides": n,
        "jobs_total": total,
        "note": ("段级 parameters 只收有节点映射的段级覆盖；为空表示本工程没有段级可配项"
                 if not n else
                 "仅列出有段级覆盖的段；其余段沿用工程层参数"),
    }


def _scene_declares_external_video(sc: dict) -> bool:
    """段是否真的绑定外部参考视频（AddGuide 的上一段产物不算 ref_videos 参考视频）。"""
    refs = sc.get("video_refs")
    if isinstance(refs, list) and any(str(x).strip() for x in refs):
        return True
    if isinstance(refs, str) and refs.strip():
        return True
    if str(sc.get("guide_video") or "").strip():
        return True
    ref = str(sc.get("video_ref") or "").strip().replace("\\", "/")
    if not ref:
        return False
    if sc.get("addguide") and ref.startswith("segments/"):
        return False
    return True


def _declares_external_video(cfg: dict, root: Path) -> bool:
    """工程是否真的声明了外部参考视频；仅有 source_start/end 的离线翻拍不算。"""
    if str(cfg.get("source_video") or "").strip():
        return True
    for key in ("video_ref", "video_refs", "guide_video"):
        val = cfg.get(key)
        if isinstance(val, list) and any(str(x).strip() for x in val):
            return True
        if isinstance(val, str) and val.strip():
            return True
    sc_cfg = cfg.get("scenes")
    if not isinstance(sc_cfg, dict):
        return False
    items = []
    if sc_cfg.get("from") == "list":
        items.extend(sc_cfg.get("list") or [])
    else:
        try:
            items.extend(load_scene_sources(cfg, root) or [])
        except BuildError:
            pass
    items.extend((sc_cfg.get("overrides") or {}).values())
    for item in items:
        if isinstance(item, dict) and _scene_declares_external_video(item):
            return True
    return False


def prepare_workflows(cfg: dict, root: Path, *, scenes=None):
    """返回 (graphs, writes, notes)。graphs: {文件名: 处理后的图}；writes: {Path: 文本}。"""
    graphs, writes, notes = {}, {}, []
    needs_external_video = _declares_external_video(cfg, root)
    for i, wf in enumerate(cfg.get("workflows") or []):
        label = f"workflows[{i}]"
        if not wf.get("file"):
            raise BuildError(f"{label} 缺少 file")
        target = root / wf["file"]
        source = str(wf.get("source") or "")
        if source.startswith(SKILLPACK_URL):
            # skillpack:// 直接引用包内文件（如 Tela 模板）：配置里不出现任何机器路径
            base = read_json(find_skillpack_root(cfg) / source[len(SKILLPACK_URL):], f"{label}.source")
        elif source:
            sp = Path(source)
            base = read_json(sp if sp.is_absolute() else root / sp, f"{label}.source")
        else:
            base = read_json(target, f"{label}.file（未给 source，要求该文件已由 AI 定制并落盘）")
        if not is_api_graph(base):
            if isinstance(base, dict) and ("nodes" in base or "links" in base):
                raise BuildError(f"{label}: 这是界面格式工作流，请在 ComfyUI 用 Export (API) 重导")
            raise BuildError(f"{label}: 不是 API 格式工作流")
        graph = copy.deepcopy(base)

        for nid in wf.get("remove_nodes") or []:
            if str(nid) not in graph:
                raise BuildError(f"{label}.remove_nodes: 节点 {nid} 不存在")
            graph.pop(str(nid))
        for nid, fields in (wf.get("set_inputs") or {}).items():
            node = graph.get(str(nid))
            if node is None:
                raise BuildError(f"{label}.set_inputs: 节点 {nid} 不存在")
            node.setdefault("inputs", {})
            for field, value in (fields or {}).items():
                if field not in node["inputs"]:
                    notes.append(f"{label}: 节点 {nid} 新建了输入键 {field}")
                node["inputs"][field] = value

        names = {wf["file"], *(wf.get("aliases") or [])}
        if scenes and not is_tela_template(graph) and (cfg.get("video_map") or {}).get("audio_input"):
            jobs = [s for s in scenes if (s.get("video_workflow") or cfg.get("video_workflow")) in names]
            audio = load_skill_module(cfg, "audio_binding")
            change = audio.bind_single_track(graph, cfg["video_map"], jobs)
            if change:
                notes.append(f"{label}: {change}")

        # 动作迁移/翻拍（含 dance 融合直传）只有在实际使用本工作流的 Job 声明了外部参考视频
        # （source_video、video_ref、video_refs、guide_video）时才需要 ref_videos 槽。
        # 纯参考图翻拍不补空 VHS：空槽既会在提交时解码失败，也会污染 capability discovery 与执行回执。
        if scenes is not None:
            jobs_for_wf = [s for s in scenes
                           if (s.get("video_workflow") or cfg.get("video_workflow")) in names]
            wf_video_jobs = [s for s in jobs_for_wf if _scene_declares_external_video(s)]
            wf_needs_external_video = bool(wf_video_jobs)
        else:
            wf_video_jobs = []
            wf_needs_external_video = needs_external_video
        if (cfg.get("mode") in ("motion_transfer", "dance") and not is_tela_template(graph)
                and wf_needs_external_video):
            h3_id = next((k for k, v in graph.items()
                          if isinstance(v, dict) and v.get("class_type") == "MiniMaxH3ReferenceToVideo"), None)
            if h3_id:
                h3_ins = graph[h3_id].setdefault("inputs", {})
                existing = h3_ins.get("ref_videos.ref_video_0")
                if not (isinstance(existing, list) and existing and str(existing[0]) in graph):
                    vid = str(max([int(k) for k in graph if str(k).isdigit()] + [0]) + 1)
                    graph[vid] = {"class_type": "VHS_LoadVideo", "inputs": {
                        "video": "", "force_rate": 24, "custom_width": 448,
                        "custom_height": 800, "frame_load_cap": 0,
                        "skip_first_frames": 0, "select_every_nth": 1, "format": "None"}}
                    h3_ins["ref_videos.ref_video_0"] = [vid, 0]
                    existing = [vid, 0]
                    notes.append(f"{label}: mode={cfg.get('mode')} 已声明参考视频，自动补 ref_videos.ref_video_0 ← VHS_LoadVideo#{vid}")
                if scenes is not None:
                    for job in wf_video_jobs:
                        job_vm = job.get("video_map")
                        if job_vm is None:
                            job_vm = {}
                            job["video_map"] = job_vm
                        if isinstance(job_vm, dict) and not job_vm.get("video_input"):
                            job_vm["video_input"] = {"node": str(existing[0]), "field": "video"}
                            notes.append(f"{label}: {job.get('id')} 自动补 video_input → 节点 {existing[0]}")
                else:
                    vm = cfg.get("video_map")
                    if isinstance(vm, dict) and not vm.get("video_input"):
                        vm["video_input"] = {"node": str(existing[0]), "field": "video"}
                        notes.append(f"{label}: video_map 自动补 video_input → 节点 {existing[0]}")

        errs = validate_graph(graph, label)
        if "expect_output" in wf:
            out = str(wf["expect_output"])
            node = graph.get(out)
            if node is None:
                errs.append(f"{label}: expect_output 指向的节点 {out} 不存在")
            elif node.get("class_type") not in OUTPUT_CLASSES + TELA_OUTPUT_CLASSES:
                errs.append(f"{label}: 节点 {out} 是 {node.get('class_type')}，不是输出节点")
            elif not is_tela_template(graph):
                # Tela 模板单节点即输入即输出，没有“全图唯一落盘节点”可查
                savers = [k for k, v in graph.items()
                          if v.get("class_type") in ("SaveVideo", "SaveImage")
                          or (v.get("class_type") == "VHS_VideoCombine"
                              and (v.get("inputs") or {}).get("save_output") is not False)]
                if savers != [out]:
                    errs.append(f"{label}: 落盘输出节点应为 [{out}]，实际 {savers}")
        fail_list(f"{label} 静态校验失败：", errs)

        graphs[wf["file"]] = graph
        text = dumps(graph)
        if wf.get("source") or graph != base or wf.get("aliases"):
            writes[target] = text
        else:
            notes.append(f"{label}: {wf['file']} 原样使用，未改写")
        for alias in wf.get("aliases") or []:
            graphs[alias] = graph
            writes[root / alias] = text
    return graphs, writes, notes


def check_map_against_graph(mp, graph: dict, label: str, errs: list[str]) -> None:
    """等价于 Runner 的 resolve_node，提前到构建期；另查参考图槽是否真的存在。"""
    if not isinstance(mp, dict):
        errs.append(f"{label} 应为对象")
        return
    for key, spec in mp.items():
        if key.endswith("_input_slots"):
            # Runner 的多槽形式：每槽一个独立加载节点（[{node, field, match?}, ...]），
            # 按语义 match 取图而不是按顺序。逐槽校验节点存在即可。
            if not isinstance(spec, list) or not spec:
                errs.append(f"{label}.{key} 应为非空数组")
                continue
            for i, slot in enumerate(spec):
                if not isinstance(slot, dict) or slot.get("node") is None:
                    errs.append(f"{label}.{key}[{i}] 缺少 node")
                    continue
                node = str(slot["node"])
                if node not in graph:
                    errs.append(f"{label}.{key}[{i}]: 节点 {node} 不在对应的工作流里")
            continue
        if not isinstance(spec, dict):
            errs.append(f"{label}.{key} 应为对象")
            continue
        if key.endswith("_output"):
            out = spec.get("node")
            if out is None:
                errs.append(f"{label}.{key} 缺少 node")
            elif str(out) not in graph:
                errs.append(f"{label}.{key}: 节点 {out} 不在对应的工作流里")
            elif graph[str(out)].get("class_type") not in OUTPUT_CLASSES + TELA_OUTPUT_CLASSES:
                errs.append(f"{label}.{key}: 节点 {out} 是 {graph[str(out)].get('class_type')}，不是输出节点")
            continue
        node = spec.get("node")
        if node is None:
            errs.append(f"{label}.{key} 缺少 node")
            continue
        node = str(node)
        if node not in graph:
            errs.append(f"{label}.{key}: 节点 {node} 不在对应的工作流里")
            continue
        inputs = graph[node].get("inputs") or {}
        field = spec.get("field")
        start = int(spec.get("start_index") or 0)
        if field and field.replace("{i}", str(start)) not in inputs:
            errs.append(f"{label}.{key}: 节点 {node} 没有输入字段 {field}（现有：{sorted(inputs)}）")
        ph = spec.get("placeholder_field")
        if ph and "{i}" in ph and ph.replace("{i}", str(start)) not in inputs:
            errs.append(f"{label}.{key}: 节点 {node} 没有槽 {ph}（start_index={start}）；"
                        "Runner 遇到不存在的槽会静默丢弃参考输入")
        if ph and not field and key in ("image_input", "audio_input", "video_input"):
            errs.append(f"{label}.{key}: 给了 placeholder_field 却没有 field；"
                        f"请写成与槽同名的 field（如 ref_images.ref_image_{{i}}）")


# ---------------------------------------------------------------- 段装配

def read_prompt(path: Path, sid: str, contract_mod=None) -> str:
    """只取分隔标记之后的英文正文；标记之前的中文设计说明不进提示词。

    Marker parsing is shared with design/prompts gates: `## H3 BODYtypo` and
    duplicate markers are rejected here, not accepted by a substring split.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise BuildError(f"段 {sid} 的提示词文件不存在：{path}")
    if contract_mod is not None:
        parsed = contract_mod.parse_prompt(text)
        errors = [i for i in parsed.issues if i.severity == "ERROR"]
        if errors:
            raise BuildError(f"段 {sid} 的提示词 {path.name}：" +
                             "；".join(i.message for i in errors))
        return parsed.body
    if MARKER not in text:
        raise BuildError(f"段 {sid} 的提示词 {path.name} 缺少 '{MARKER}' 分隔标记")
    rest = text.split(MARKER, 1)[1]
    rest = rest.split("\n", 1)[1] if "\n" in rest else rest
    return rest.strip()


def resolve(value, variables: dict, label: str, errs: list[str]):
    """解析 {field} 与 {basename:field} 两种占位符；其余类型原样返回。"""
    if isinstance(value, dict):
        return {k: resolve(v, variables, label, errs) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, variables, label, errs) for v in value]
    if not isinstance(value, str):
        return value

    def sub(m):
        name, bname = m.group(1), m.group(2)
        if name == "i":
            return m.group(0)  # Runner's slot index, expanded at submit time
        src = variables.get(bname if bname is not None else name)
        if src is None:
            errs.append(f"{label}: 占位符 {m.group(0)} 引用的字段不存在")
            return m.group(0)
        return Path(str(src)).name if bname is not None else str(src)

    return PLACEHOLDER.sub(sub, value)


def rule_matches(rule: dict, item: dict) -> bool:
    if "id_in" in rule and item.get("id") not in rule["id_in"]:
        return False
    if "field" in rule:
        actual = item.get(rule["field"])
        if "equals" in rule and actual != rule["equals"]:
            return False
        if "not_equals" in rule and actual == rule["not_equals"]:
            return False
        if "in" in rule and actual not in rule["in"]:
            return False
        if "not_in" in rule and actual in rule["not_in"]:
            return False
        if not any(k in rule for k in ("equals", "not_equals", "in", "not_in")) and not actual:
            return False      # 只写 field：该字段为真即命中
    return True


_JOB_H3_MODES = ("ref2va", "i2va", "l2va", "fl2va")


def _job_generation_strategy(jb: dict, shots: dict, job_id) -> dict | None:
    """Job → scene 的 generation_strategy：优先 job.h3_mode，其次镜头级声明。

    Job 是一个执行单元，一个 Job 只能渲染一种模式；job.h3_mode 与镜头声明
    同时存在时必须一致，否则说明导演计划自相矛盾。
    """
    declared = str(jb.get("h3_mode") or "").strip().lower()
    refs = [s for s in (jb.get("shot_refs") or []) if s in shots]
    if not refs and jb.get("shot_id") in shots:
        refs = [jb.get("shot_id")]
    from_shots: dict[str, list[str]] = {}
    for sid in refs:
        gs = shots[sid].get("generation_strategy")
        if isinstance(gs, dict) and gs.get("mode"):
            m = str(gs["mode"]).strip().lower()
            from_shots.setdefault(m, []).append(sid)
    if len(from_shots) > 1:
        raise BuildError(
            f"Job {job_id} 覆盖的镜头生成模式不一致："
            + "、".join(f"{m}({','.join(v)})" for m, v in from_shots.items())
            + "。一个 Job 只能一种模式，按模式拆 Job。")
    shot_mode = next(iter(from_shots), "")
    if declared and shot_mode and declared != shot_mode:
        raise BuildError(
            f"Job {job_id}: h3_mode={declared!r} 与镜头声明的 {shot_mode!r} 不一致——"
            "两者指同一件事，只能留一个说法。")
    mode = declared or shot_mode
    if not mode:
        return None
    if mode not in _JOB_H3_MODES:
        raise BuildError(f"Job {job_id}: 未知生成模式 {mode!r}，只认 {'/'.join(_JOB_H3_MODES)}")
    if len(refs) == 1:
        gs = shots[refs[0]].get("generation_strategy")
        if isinstance(gs, dict) and str(gs.get("mode") or "").strip().lower() == mode:
            out = {key: value for key, value in gs.items() if key != "rationale"}
            out["mode"] = mode      # 统一小写，后续模板选择只认小写
            return out          # 单镜头 Job：保留执行策略，不带艺术 rationale
    # 多镜头共用一 Job：只有模式有意义，首尾帧是镜头级的，不能合并
    return {"mode": mode}


ACTION_PREVIS_PURPOSES = ("preparation", "windup", "dash", "weapon_contact", "contact",
                          "impact_reaction", "recoil", "recovery", "disengage", "reposition",
                          "reacquire", "cast_release", "false_finish", "finish", "other")
ACTION_DELIVERY_CONTROLS = ("storyboard_panels", "reference_images")
ACTION_PREVIS_STATUSES = ("required", "not_required", "unresolved")
ACTION_MOMENT_INHERIT = ("pose", "blocking", "equipment", "damage", "environment", "camera")


def _job_action_previsualization(jb: dict, shots: dict, job_id, j_start: float,
                                 j_end: float, shot_index: dict | None = None) -> dict | None:
    """Job 覆盖镜头的 action_previsualization → project.json 段级字段。

    导演在 drama-plan 的 Shot 上声明复杂动作的关键状态；构建期只做算术与结构核对
    （moment id 唯一、scene_time 落在 Scene 时钟的本 Job 区间与镜头区间内；
    status=required 时必须有 reason / moments / delivery / required_model_input=true，
    status=not_required 不得带 moments/delivery（reason 可省略），
    status=unresolved 阻断正式编译）。
    不按关键词判断动作复杂度，也不固定张数——动作节点数量由导演决定；
    节点超过九格时由导演按 Scene 时钟顺序把动作分解宫格拆成多张正式 action_storyboard 资产。
    depends_on 项二选一：{moment_id, inherit} 是同 Shot 的动作依赖，原样归一化；
    {source, inherit} 是跨 Shot / 跨 Job 的上游静帧，用全计划镜头索引换算成 Job 节点身份后
    存进该节点的 visual_depends_on（不动 depends_on 的既有存储形态，旧工程零迁移）。
    """
    order = [s for s in (jb.get("shot_refs") or []) if s in shots]
    if not order and jb.get("shot_id") in shots:
        order = [jb.get("shot_id")]
    rows: list[dict] = []
    reasons: list[str] = []
    required = False
    controls: list[str] = []
    needs_input = False
    for shot_no, sid in enumerate(order, 1):
        shot = shots.get(sid) or {}
        ap = shot.get("action_previsualization")
        if ap is None:
            continue
        if not isinstance(ap, dict):
            raise BuildError(f"Job {job_id}: 镜头 {sid} 的 action_previsualization 必须是对象")
        status = ap.get("status")
        if status not in ACTION_PREVIS_STATUSES:
            raise BuildError(
                f"Job {job_id}: 镜头 {sid} 的 action_previsualization 缺少有效 status，"
                f"只能是 {' / '.join(ACTION_PREVIS_STATUSES)}（实际 {status!r}）")
        reason = str(ap.get("reason") or "").strip()
        if status == "unresolved":
            raise BuildError(
                f"Job {job_id}: 镜头 {sid} 的 action_previsualization.status=unresolved，"
                "正式编译前必须先决定 required 或 not_required")
        moments = ap.get("moments")
        if moments is None:
            moments = []
        if not isinstance(moments, list):
            raise BuildError(f"Job {job_id}: 镜头 {sid} 的 action_previsualization.moments 必须是数组")
        d = ap.get("delivery")
        if d is not None and not isinstance(d, dict):
            raise BuildError(f"Job {job_id}: 镜头 {sid} 的 action_previsualization.delivery 必须是对象")
        if status == "not_required":
            if moments:
                raise BuildError(
                    f"Job {job_id}: 镜头 {sid} 的 action_previsualization.status=not_required "
                    "不得声明 moments")
            if d is not None:
                raise BuildError(
                    f"Job {job_id}: 镜头 {sid} 的 action_previsualization.status=not_required "
                    "不得声明 delivery")
            continue
        if not moments:
            raise BuildError(
                f"Job {job_id}: 镜头 {sid} 的 action_previsualization.status=required 但没有任何 moments")
        if not reason:
            raise BuildError(
                f"Job {job_id}: 镜头 {sid} 的 action_previsualization.status=required 时必须写 reason")
        if d is not None:
            control = str(d.get("control") or "")
            if control not in ACTION_DELIVERY_CONTROLS:
                raise BuildError(f"Job {job_id}: 镜头 {sid} 的动作预演 delivery.control 只能是 "
                                 + " / ".join(ACTION_DELIVERY_CONTROLS))
            if not isinstance(d.get("required_model_input"), bool):
                raise BuildError(f"Job {job_id}: 镜头 {sid} 的 delivery.required_model_input 必须是布尔值")
            if d.get("required_model_input") is not True:
                raise BuildError(
                    f"Job {job_id}: 镜头 {sid} 的 action_previsualization.status=required 时 "
                    "delivery.required_model_input 必须为 true（复杂动作必须进入实际模型输入）")
        if d is None:
            raise BuildError(
                f"Job {job_id}: 镜头 {sid} 的 action_previsualization.status=required 时必须写 delivery")
        reasons.append(reason)
        required = True
        moment_delivery = ({"control": str(d.get("control")),
                            "required_model_input": bool(d.get("required_model_input"))}
                           if d is not None else None)
        if moment_delivery:
            controls.append(moment_delivery["control"])
            needs_input = needs_input or moment_delivery["required_model_input"]
        s_start, s_end = shot.get("scene_start"), shot.get("scene_end")
        seen: set[str] = set()
        ordered = sorted(
            moments,
            key=lambda m: (float((m or {}).get("scene_time", 0)) if isinstance(m, dict) else 0.0,
                           str((m or {}).get("id") or "") if isinstance(m, dict) else ""))
        for m in ordered:
            if not isinstance(m, dict):
                raise BuildError(f"Job {job_id}: 镜头 {sid} 的 action_previsualization.moments 项必须是对象")
            mid = str(m.get("id") or "").strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,24}", mid):
                raise BuildError(f"Job {job_id}: 镜头 {sid} 的动作节点 id 非法：{m.get('id')!r}")
            if mid in seen:
                raise BuildError(f"Job {job_id}: 镜头 {sid} 的动作节点 id 重复：{mid}")
            seen.add(mid)
            t = m.get("scene_time")
            if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t) or t < 0:
                raise BuildError(f"Job {job_id}: 镜头 {sid} 动作节点 {mid} 的 scene_time 必须是非负秒数")
            t = float(t)
            if not (j_start - 1e-6 <= t <= j_end + 1e-6):
                raise BuildError(f"Job {job_id}: 镜头 {sid} 动作节点 {mid} 的 scene_time={t:g} "
                                 f"不在本 Job 的 Scene 时间范围 [{j_start:g}, {j_end:g}]")
            if isinstance(s_start, (int, float)) and not isinstance(s_start, bool) and t < float(s_start) - 1e-6:
                raise BuildError(f"Job {job_id}: 镜头 {sid} 动作节点 {mid} 的 scene_time={t:g} 早于镜头起点 {s_start:g}")
            if isinstance(s_end, (int, float)) and not isinstance(s_end, bool) and t > float(s_end) + 1e-6:
                raise BuildError(f"Job {job_id}: 镜头 {sid} 动作节点 {mid} 的 scene_time={t:g} 晚于镜头终点 {s_end:g}")
            purpose = str(m.get("purpose") or "").strip()
            if purpose not in ACTION_PREVIS_PURPOSES:
                raise BuildError(f"Job {job_id}: 镜头 {sid} 动作节点 {mid} 的 purpose={purpose!r} 不在允许清单 "
                                 + " / ".join(ACTION_PREVIS_PURPOSES))
            row = {"id": mid, "shot": shot_no, "scene_time": round(t, 3),
                   "job_local_time": round(t - j_start, 3), "purpose": purpose}
            if str(m.get("note") or "").strip():
                row["note"] = str(m["note"]).strip()
            for key in ("state_ref", "camera_ref"):
                if str(m.get(key) or "").strip():
                    row[key] = str(m[key]).strip()
            if m.get("depends_on") is not None:
                deps = m.get("depends_on")
                if not isinstance(deps, list):
                    raise BuildError(f"Job {job_id}: 镜头 {sid} 动作节点 {mid} 的 depends_on 必须是数组")
                norm, visual = [], []
                for dep in deps:
                    if isinstance(dep, str):
                        dep = {"moment_id": dep}
                    if not isinstance(dep, dict):
                        raise BuildError(f"Job {job_id}: 镜头 {sid} 动作节点 {mid} 的 depends_on 项必须是对象")
                    where = f"Job {job_id}: 镜头 {sid} 动作节点 {mid}"
                    if dep.get("source") is not None:
                        # 跨 Shot / 跨 Job 的上游静帧：换算成 Job 节点身份，与同 Shot 的 moment_id 依赖分开存放
                        if shot_index is None:
                            raise BuildError(f"{where}: 跨镜头依赖只能在导演母稿里声明（需要全计划的镜头索引）")
                        visual.append({
                            "source": _resolve_dependency_source(dep["source"], job_id, shot_no, shot_index, where),
                            "inherit": _visual_inherit(dep.get("inherit"), where)})
                        continue
                    if not str(dep.get("moment_id") or "").strip():
                        raise BuildError(f"Job {job_id}: 镜头 {sid} 动作节点 {mid} 的 depends_on 项必须含 moment_id 或 source")
                    inherit = dep.get("inherit") or []
                    if not isinstance(inherit, list) or any(x not in ACTION_MOMENT_INHERIT for x in inherit):
                        raise BuildError(f"Job {job_id}: 镜头 {sid} 动作节点 {mid} 的 inherit 只能取 "
                                         + " / ".join(ACTION_MOMENT_INHERIT))
                    norm.append({"moment_id": str(dep["moment_id"]).strip(),
                                 "inherit": list(dict.fromkeys(inherit))})
                if norm:
                    row["depends_on"] = norm
                if visual:
                    row["visual_depends_on"] = visual
            if moment_delivery:
                row["delivery"] = dict(moment_delivery)
            rows.append(row)
        shot_rows = [r for r in rows if r["shot"] == shot_no]
        by_id = {r["id"]: r for r in shot_rows}
        edges = {}
        for r in shot_rows:
            edges[r["id"]] = []
            for dep in r.get("depends_on") or []:
                did = dep["moment_id"]
                if did not in by_id:
                    raise BuildError(f"Job {job_id}: 镜头 {sid} 动作节点 {r['id']} 依赖未知节点 {did!r}")
                if did == r["id"]:
                    raise BuildError(f"Job {job_id}: 镜头 {sid} 动作节点 {r['id']} 不能依赖自身")
                if by_id[did]["scene_time"] > r["scene_time"] + 1e-6:
                    raise BuildError(f"Job {job_id}: 镜头 {sid} 动作节点 {r['id']} 依赖未来节点 {did}"
                                     "（依赖必须更早或同时刻）")
                edges[r["id"]].append(did)
        state, done = {}, set()

        def _visit(node):
            if state.get(node) == 1:
                raise BuildError(f"Job {job_id}: 镜头 {sid} 动作节点依赖存在循环（{node}）")
            if node in done:
                return
            state[node] = 1
            for nxt in edges.get(node, []):
                _visit(nxt)
            state[node] = 2
            done.add(node)
        for node in edges:
            _visit(node)
    if not rows:
        return None
    rows.sort(key=lambda r: (r["shot"], r["scene_time"], r["id"]))
    control = "storyboard_panels" if "storyboard_panels" in controls or not controls else controls[0]
    return {"status": "required",
            "required": required,
            "reason": "; ".join(dict.fromkeys(reasons)),
            "delivery": {"control": control, "required_model_input": needs_input},
            "moments": rows}


def _visual_inherit(inherit, where: str) -> list:
    """跨镜头依赖继承的动态维度：与动作依赖同一份六维清单；至少写一项（没有维度的上游图不该进输入）。"""
    if not isinstance(inherit, list) or any(x not in ACTION_MOMENT_INHERIT for x in inherit):
        raise BuildError(f"{where}: inherit 只能取 {' / '.join(ACTION_MOMENT_INHERIT)}")
    out = list(dict.fromkeys(inherit))
    if not out:
        raise BuildError(f"{where}: 跨镜头依赖必须至少写一个继承维度")
    return out


def _plan_shot_index(doc: dict) -> dict:
    """shot_id -> [{scene_id, job_id, shot_no, shot}]，覆盖整份计划。

    重名的 shot_id 保留多条，由 source.scene_id 消歧；shot_no 是该 Shot 在所属 Job 内的序号，
    与 project.json 里 [Shot N] 的编号同一口径。
    """
    index: dict = {}
    for scene in doc.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        shots = {s.get("shot_id"): s for s in (scene.get("shots") or [])
                 if isinstance(s, dict) and s.get("shot_id")}
        for jb in scene.get("jobs") or []:
            if not isinstance(jb, dict):
                continue
            refs = [r for r in (jb.get("shot_refs") or []) if r in shots]
            if not refs and jb.get("shot_id") in shots:
                refs = [jb.get("shot_id")]
            job_id = jb.get("job_id") or jb.get("id")
            for shot_no, sid in enumerate(refs, 1):
                index.setdefault(sid, []).append({"scene_id": scene.get("scene_id"), "job_id": job_id,
                                                  "shot_no": shot_no, "shot": shots[sid]})
    return index


def _resolve_dependency_source(source, job_id, shot_no, index: dict, where: str) -> dict:
    """导演寻址 {scene_id?, shot_id, moment?} → Job 节点身份 {job_id, shot, moment}。

    普通 Shot 每个只有一张镜头级静帧：不写 moment 就是它；具体时刻只接受 action:<id>。
    entry / hero / exit 没有图可指，直接拒绝并指引，不猜。
    """
    if not isinstance(source, dict) or not str(source.get("shot_id") or "").strip():
        raise BuildError(f"{where}: 跨镜头依赖的 source 必须是对象并写 shot_id")
    sid = str(source["shot_id"]).strip()
    rows = index.get(sid) or []
    if not rows:
        raise BuildError(f"{where}: 依赖的镜头 {sid!r} 不在导演计划里")
    scene_id = str(source.get("scene_id") or "").strip()
    if scene_id:
        rows = [r for r in rows if str(r.get("scene_id")) == scene_id]
        if not rows:
            raise BuildError(f"{where}: 镜头 {sid!r} 不在 Scene {scene_id!r} 里")
    if len(rows) > 1:
        raise BuildError(f"{where}: 镜头 {sid!r} 在多个 Scene 里重名"
                         f"（{sorted(str(r.get('scene_id')) for r in rows)}），source 必须写 scene_id")
    row = rows[0]
    if row["job_id"] == job_id and row["shot_no"] == shot_no:
        raise BuildError(f"{where}: 节点不能依赖自己所在的 Shot（同 Shot 内的动作依赖请写 moment_id）")
    shot = row["shot"] if isinstance(row["shot"], dict) else {}
    ap = shot.get("action_previsualization")
    moments = ap.get("moments") if isinstance(ap, dict) else None
    declared = {str(m.get("id")) for m in (moments or []) if isinstance(m, dict) and m.get("id")}
    out = {"job_id": row["job_id"], "shot": row["shot_no"], "moment": None, "source_shot_id": sid}
    if row.get("scene_id") is not None:
        out["source_scene_id"] = row["scene_id"]
    moment = source.get("moment")
    if moment in (None, ""):
        if declared:
            raise BuildError(f"{where}: 镜头 {sid!r} 是动作镜头，没有镜头级静帧；"
                             "请写 moment: action:<id> 指向它的某个动作时刻")
        return out
    moment = str(moment).strip()
    if not moment.startswith("action:") or moment[len("action:"):] not in declared:
        raise BuildError(f"{where}: source.moment={moment!r} 无图可指。普通 Shot 每个只有一张镜头级静帧，"
                         f"不写 moment 表示它；具体时刻只接受 action:<id>（该镜头已声明：{sorted(declared)}）")
    out["moment"] = moment
    return out


def _job_visual_dependencies(scene: dict, jb: dict, shots: dict, job_id, index: dict) -> list[dict] | None:
    """Job 覆盖镜头的 visual_continuity → project.json 段级 visual_dependencies。

    state_ref 必须是本 Scene 已登记的状态快照；still_time 必须落在本 Shot 的 Scene 时间区间内。
    依赖图本身（未知节点、成环）在全部段装配完后用共享模块统一校验。
    """
    order = [s for s in (jb.get("shot_refs") or []) if s in shots]
    if not order and jb.get("shot_id") in shots:
        order = [jb.get("shot_id")]
    blocking = scene.get("blocking") if isinstance(scene.get("blocking"), dict) else {}
    timeline = blocking.get("state_timeline")
    states = ({str(s.get("state_id")) for s in timeline if isinstance(s, dict)}
              if isinstance(timeline, list) else set())
    out: list[dict] = []
    for shot_no, sid in enumerate(order, 1):
        shot = shots.get(sid) or {}
        vc = shot.get("visual_continuity")
        if vc is None:
            continue
        if not isinstance(vc, dict):
            raise BuildError(f"Job {job_id}: 镜头 {sid} 的 visual_continuity 必须是对象")
        where = f"Job {job_id}: 镜头 {sid} visual_continuity"
        block: dict = {"shot": shot_no}
        if vc.get("state_ref") is not None:
            state_ref = str(vc["state_ref"]).strip()
            if states and state_ref not in states:
                raise BuildError(f"{where}: state_ref {state_ref!r} 不在本 Scene 的 blocking.state_timeline 里")
            block["state_ref"] = state_ref
        if vc.get("still_time") is not None:
            raw = vc["still_time"]
            if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw) or raw < 0:
                raise BuildError(f"{where}: still_time 必须是非负秒数（Scene 时钟），实际 {raw!r}")
            lo = shot.get("scene_start")
            hi = shot.get("scene_end")
            lo = float(lo) if isinstance(lo, (int, float)) and not isinstance(lo, bool) else None
            hi = float(hi) if isinstance(hi, (int, float)) and not isinstance(hi, bool) else None
            if (lo is not None and raw < lo - 1e-6) or (hi is not None and raw > hi + 1e-6):
                raise BuildError(f"{where}: still_time={float(raw):g} 不在本 Shot 的 Scene 时间区间 "
                                 f"[{lo}, {hi}] 内")
            block["still_time"] = round(float(raw), 3)
        deps_in = vc.get("depends_on")
        if deps_in is None:
            deps_in = []
        if not isinstance(deps_in, list):
            raise BuildError(f"{where}: depends_on 必须是数组")
        deps = []
        for dep in deps_in:
            if not isinstance(dep, dict):
                raise BuildError(f"{where}: depends_on 项必须是对象")
            deps.append({"source": _resolve_dependency_source(dep.get("source"), job_id, shot_no, index, where),
                         "inherit": _visual_inherit(dep.get("inherit"), where)})
        if deps:
            block["depends_on"] = deps
        if len(block) > 1:
            out.append(block)
    return out or None


def _dialogue_line_index(doc: dict, scene: dict) -> dict:
    """line_id -> 台词正文。兼容顶层 dialogue_lines 与 scene.dialogue_lines。"""
    out = {}
    for src in (doc.get("dialogue_lines") or [], scene.get("dialogue_lines") or []):
        for line in src or []:
            if not isinstance(line, dict):
                continue
            lid = str(line.get("line_id") or "").strip()
            text = str(line.get("text") or "").strip()
            if lid and text:
                out[lid] = line
    return out


def _scene_dialogue_events(scene: dict) -> list[dict]:
    """scene 的台词事件。v2 放在 scene_timeline.dialogue_events，旧稿也可能直接挂 scene。"""
    timeline = scene.get("scene_timeline") or {}
    events = timeline.get("dialogue_events")
    if not isinstance(events, list):
        events = scene.get("dialogue_events") or []
    return [e for e in events if isinstance(e, dict)]


def _job_dialogue_lines(doc: dict, scene: dict, start: float, end: float) -> list[dict]:
    """把 scene 级台词事件裁进当前 Job，转成 Runner 的 scene.lines（Job 内相对秒）。

    drama-plan/v2 的 dialogue_events 时间相对 Scene；Job 只承载 scene_time_range
    的一段时，必须减去 Job 起点，否则字幕会整体错位到下一段。
    """
    index = _dialogue_line_index(doc, scene)
    out = []
    for ev in _scene_dialogue_events(scene):
        try:
            a = float(ev.get("start"))
            b = float(ev.get("end"))
        except (TypeError, ValueError):
            continue
        if b <= start or a >= end:
            continue
        lid = str(ev.get("line_id") or "").strip()
        line = index.get(lid) or {}
        text = str(line.get("text") or ev.get("text") or "").strip()
        if not text:
            continue
        item = {
            "text": text,
            "in": round(max(0.0, a - start), 3),
            "out": round(min(end, b) - start, 3),
        }
        if lid:
            item["line_id"] = lid
        speaker = line.get("character_id") or ev.get("character_id")
        if speaker:
            item["speaker"] = speaker
        language = line.get("language")
        if language:
            item["language"] = language
        face_visible = line.get("face_visible")
        if isinstance(face_visible, bool):
            item["face_visible"] = face_visible
        out.append(item)
    out.sort(key=lambda x: (x["in"], x["out"]))
    return out


def load_scene_sources(cfg: dict, root: Path) -> list[dict]:
    """三种来源统一成「带 id 与 seconds 的字典列表」；段上的其他字段留给 when / derive 使用。"""
    sc = cfg.get("scenes") or {}
    src = sc.get("from")
    if src == "list":
        return [dict(x) for x in (sc.get("list") or [])]
    if src not in DEFAULT_SOURCE_FILES:
        raise BuildError("scenes.from 必须是 director_plan / cuts_manifest / segment_plan / list")
    doc = read_json(root / (sc.get("file") or DEFAULT_SOURCE_FILES[src]), "scenes.file")
    if src == "director_plan":
        items = []
        # 两遍编译：先收齐全计划的 Shot → Job 映射，跨 Shot / 跨 Job 的依赖才能换算成节点身份
        shot_index = _plan_shot_index(doc)
        for scene in doc.get("scenes") or []:
            shots = {s.get("shot_id"): s for s in (scene.get("shots") or [])
                     if isinstance(s, dict) and s.get("shot_id")}
            for jb in scene.get("jobs") or []:
                # drama-director-plan/v1 and v2 use job_id/duration_seconds; legacy
                # v1-v3 plans used id/seconds - both shapes are read here.
                sec_val = jb.get("duration_seconds") if jb.get("duration_seconds") is not None else jb.get("seconds")
                if sec_val is None:
                    span = jb.get("scene_time_range")
                    if isinstance(span, (list, tuple)) and len(span) == 2 \
                            and all(isinstance(v, (int, float)) for v in span) and span[1] > span[0]:
                        sec_val = float(span[1]) - float(span[0])
                refs0 = [str(r) for r in (jb.get("shot_refs") or [])]
                if sec_val is None and refs0:
                    chosen = [shots[r] for r in refs0 if r in shots]
                    durs = [(float(s["scene_end"]) - float(s["scene_start"])) for s in chosen
                            if isinstance(s.get("scene_start"), (int, float))
                            and isinstance(s.get("scene_end"), (int, float)) and s["scene_end"] > s["scene_start"]]
                    if durs:
                        sec_val = sum(durs)
                item = {"id": jb.get("job_id") or jb.get("id"),
                        "seconds": sec_val,
                        "shots": len(jb.get("shot_refs") or []) or int(jb.get("shots", 1) or 1)}
                pf = jb.get("prompt_path") or jb.get("prompt_file")
                if pf:
                    item["prompt_file"] = str(pf)
                item["continuity_mode"] = jb.get("continuity_mode")
                refs = jb.get("shot_refs") or []
                if item["shots"] == 1 and len(refs) <= 1:
                    item["shot_id"] = refs[0] if refs else jb.get("shot_id")
                if refs:
                    # 构建末尾的全图校验按导演声明的镜头数取节点；不落到 project.json。
                    item["_shot_numbers"] = list(range(1, len(refs) + 1))
                for k in ("render_strategy", "window_plan", "extend_from"):
                    if jb.get(k) is not None:
                        item[k] = jb.get(k)
                gs = _job_generation_strategy(jb, shots, item["id"])
                if gs:
                    item["generation_strategy"] = gs
                # 字幕只从已写的台词事件取，不做 ASR、不猜说话人。
                rng = jb.get("scene_time_range")
                try:
                    j_start = float(rng[0]) if isinstance(rng, (list, tuple)) and len(rng) >= 2 else 0.0
                    j_end = float(rng[1]) if isinstance(rng, (list, tuple)) and len(rng) >= 2 else 0.0
                except (TypeError, ValueError):
                    j_start, j_end = 0.0, 0.0
                if j_end <= j_start:
                    dur = item.get("seconds")
                    j_end = j_start + (float(dur) if isinstance(dur, (int, float)) else 0.0)
                lines = _job_dialogue_lines(doc, scene, j_start, j_end)
                if lines:
                    item["lines"] = lines
                action_previs = _job_action_previsualization(jb, shots, item["id"], j_start, j_end,
                                                              shot_index=shot_index)
                if action_previs:
                    item["action_previsualization"] = action_previs
                visual = _job_visual_dependencies(scene, jb, shots, item["id"], shot_index)
                if visual:
                    item["visual_dependencies"] = visual
                items.append(item)
        return items
    raw = (doc.get("segments") or []) if isinstance(doc, dict) else doc   # 切段清单有两种历史形态
    items = []
    for n, s in enumerate(raw, 1):
        it = dict(s)
        if not it.get("id"):
            it["id"] = (sc.get("id_format") or "S{:02d}").format(n)
        if "seconds" not in it and "start" in it and "end" in it:
            it["seconds"] = it["end"] - it["start"]
        items.append(it)
    return items


def assemble_scenes(cfg: dict, root: Path, *, source_items=None) -> list[dict]:
    sc = cfg.get("scenes") or {}
    if not isinstance(sc, dict):
        raise BuildError("scenes 应为对象")
    items = load_scene_sources(cfg, root) if source_items is None else [dict(row) for row in source_items]
    if not items:
        raise BuildError("scenes 为空：没有可生成的段")
    mode = cfg.get("mode")
    prompt_file = sc.get("prompt_file") or ("prompts/job{nn}.md" if mode == "drama" else "prompts/seg{nn}.md")
    try:
        prompt_contract = load_repo_module(find_skillpack_root(cfg),
                                           "h3_rules/prompt_contract")
    except BuildError:
        prompt_contract = None
    drama_prompt_pairs = {}
    drama_compile_body = None
    if mode == "drama":
        try:
            import drama_binding
            drama_compile_body = drama_binding.compile_prompt_body
            plan_doc = read_json(root / "task/drama/drama-plan.json", "drama-plan")
            for sc_row in plan_doc.get("scenes") or []:
                for jb_row in (sc_row.get("jobs") or []):
                    if isinstance(jb_row, dict) and jb_row.get("job_id"):
                        drama_prompt_pairs[str(jb_row["job_id"])] = (sc_row, jb_row)
        except Exception:
            drama_prompt_pairs = {}
            drama_compile_body = None
    errs: list[str] = []
    scenes = []
    shot_numbers = {}
    for idx, it in enumerate(items, 1):
        sid = it.get("id")
        if not sid or not isinstance(sid, str):
            raise BuildError(f"第 {idx} 个来源段缺少字符串 id：{it}")
        declared = it.pop("_shot_numbers", None)
        if declared:
            shot_numbers[sid] = declared
        label = f"段 {sid}"
        variables = {**it, "id": sid, "index": idx, "nn": _nn_name(idx),
                     "prev_id": items[idx - 2].get("id", "") if idx > 1 else ""}
        if not isinstance(it.get("seconds"), (int, float)) or isinstance(it.get("seconds"), bool):
            errs.append(f"{label}: seconds 不是数字（{it.get('seconds')!r}）")
        scene = {"id": sid, "seconds": it.get("seconds")}
        for k in ("render_strategy", "window_plan", "extend_from", "latent_extend",
                  "prefix_noise_aug", "storyboard", "ref_modifiers"):
            if it.get(k) is not None:
                scene[k] = it.get(k)
        if it.get("shot_id") and isinstance(it["shot_id"], str):
            scene["shot_id"] = it["shot_id"]
        if mode in ("dance", "drama") and type(it.get("shots")) is int:
            scene["shots"] = int(it["shots"])
        if isinstance(it.get("action_previsualization"), dict):
            if mode == "drama":
                scene["action_previsualization"] = it["action_previsualization"]
            else:
                # Shared action-previsualization contract for dance / motion_transfer / galgame:
                # validate with the same builder rules instead of restricting it to drama.
                ap_in = it["action_previsualization"]
                built_ap = _job_action_previsualization(
                    {"shot_refs": ["__scene__"]}, {"__scene__": {"action_previsualization": ap_in}},
                    sid, 0.0, float(it.get("seconds") or 0))
                if built_ap:
                    by_mid = {str(m.get("id")): m for m in (ap_in.get("moments") or [])
                              if isinstance(m, dict) and m.get("id")}
                    for row in built_ap.get("moments") or []:
                        src_m = by_mid.get(row["id"]) or {}
                        if src_m.get("shot") not in (None, ""):
                            row["shot"] = int(src_m["shot"])
                    scene["action_previsualization"] = built_ap
        if isinstance(it.get("visual_dependencies"), list) and it["visual_dependencies"]:
            # 编译后的跨镜头静帧依赖：短剧来自导演母稿，其他路线可在 list 段项里直接写 Job/Shot 寻址；
            # 两种来源都在装配末尾用共享模块做同一份图校验。
            scene["visual_dependencies"] = it["visual_dependencies"]
        try:
            item_prompt = str(it.get("prompt_path") or it.get("prompt_file") or prompt_file)
            scene["prompt"] = read_prompt(
                root / resolve(item_prompt, variables, label, errs), sid, prompt_contract)
            pair = drama_prompt_pairs.get(sid)
            if mode == "drama" and pair is not None and drama_compile_body is not None:
                # Pure in-memory timecode compilation; source prompts/*.md is never written.
                scene["prompt"] = drama_compile_body(scene["prompt"], scene=pair[0], job=pair[1], rows=None)
        except (BuildError, ValueError) as e:
            errs.append(str(e))
            scene["prompt"] = ""

        def put(key, value, where):
            if key in SCENE_BUILD_ONLY:
                return                     # 构建期自己读，不落到 project.json
            if key not in SCENE_SETTABLE:
                errs.append(f"{label}: {where} 不允许写键 {key}（可写：{sorted(SCENE_SETTABLE)}）")
                return
            scene[key] = resolve(value, variables, f"{label}（{where}）", errs)

        if sc.get("from") == "list":            # 显式列表：段上自带的合法字段直接并入
            for k in SCENE_SETTABLE:
                if k in it:
                    put(k, it[k], "list")
        for k, v in (sc.get("defaults") or {}).items():
            put(k, v, "defaults")
        for rule in sc.get("when") or []:
            if not isinstance(rule.get("set"), dict):
                errs.append(f"{label}: when 规则缺少 set 对象")
                continue
            if rule_matches(rule, it):
                for k, v in rule["set"].items():
                    put(k, v, "when")
        for k, v in (sc.get("derive") or {}).items():
            put(k, v, "derive")
        seq = sc.get("seed_sequence")
        if seq and "seed" not in scene:
            scene["seed"] = int(seq.get("start", 336)) + int(seq.get("step", 1)) * (idx - 1)
        for k, v in ((sc.get("overrides") or {}).get(sid) or {}).items():
            put(k, v, "overrides")
        preference = _scene_continuity_contract(cfg, sid).get("generation_preference")
        if (scene.get("extend_from") or scene.get("addguide")
                or preference in ("tela_extend", "addguide_chain", "add_guide")):
            if it.get("continuity_mode") not in (None, "same_shot_continuation"):
                errs.append(f"{sid}: Extend / AddGuide 不能覆盖导演指定的切镜")
        scene["file"] = f"segments/{sid}.mp4"
        scenes.append({k: scene[k] for k in SCENE_KEY_ORDER if k in scene})
    ids = [s["id"] for s in scenes]
    if len(set(ids)) != len(ids):
        errs.append(f"段 id 重复：{sorted({i for i in ids if ids.count(i) > 1})}")
    if not errs and any(s.get("visual_dependencies") for s in scenes):
        # 跨镜头静帧依赖的全图校验（未知节点、成环、维度越界）：与正式分镜/关键帧依赖共用同一个共享模块
        try:
            continuity = load_skill_module(cfg, "storyboard_continuity")
        except BuildError as e:
            errs.append(str(e))
        else:
            for s in scenes:
                shot_numbers.setdefault(s["id"], range(1, int(s.get("shots") or 1) + 1))
            errs.extend(f"视觉依赖：{msg}" for msg in continuity.compiled_errors(scenes, shot_numbers))
    fail_list("段装配失败：", errs)
    return scenes


# ---------------------------------------------------------------- 工程文件

def resolve_output(out: dict, caps: dict = None) -> dict:
    """output 落盘前的解析（R1）：清晰度档 → MP 值，并补来源标注（R7）。

    档位与显式 megapixels 只能留一个：两个都写且不一致即报错，不静默取其一。
    """
    o = dict(out or {})
    qp = o.get("quality_profile")
    if isinstance(o.get("megapixels"), str):
        if o["megapixels"].strip().lower() != "auto":
            raise BuildError(f"output.megapixels 只能是数字或 'auto'，实际 {o['megapixels']!r}")
        o["megapixels"] = "auto"
    if qp is not None:
        qp = str(qp).strip().lower()
        if qp not in QUALITY_PROFILES:
            raise BuildError(f"output.quality_profile 只能是 {' / '.join(QUALITY_PROFILES)}，实际 {qp!r}")
        o["quality_profile"] = qp
        mp = o.get("megapixels")
        if mp == "auto":
            raise BuildError("output.quality_profile 与 output.megapixels=auto 只能留一个（档位本身会推算 MP）")
        if qp == "custom":
            if mp is None and not (o.get("width") and o.get("height")):
                raise BuildError("output.quality_profile=custom：必须显式写 megapixels，"
                                 "或同时写 width 与 height（custom 档不推算）")
        else:
            want = QUALITY_MP[qp]
            if mp is None:
                o["megapixels"] = want
            else:
                try:
                    same = abs(float(mp) - want) < 1e-9
                except (TypeError, ValueError):
                    raise BuildError(f"output.megapixels 应为数字，实际 {mp!r}")
                if not same:
                    raise BuildError(f"output.quality_profile={qp} 对应 {want}MP，"
                                     f"但 output.megapixels={mp}——两者只能留一个")
    # 来源标注（R7）：配置里没写的按事实补上——声明了的算向导层确认，没声明的算工作流默认
    caps = caps or {}
    src = dict(o.get("sources") or {})
    for k in ("aspect_ratio", "megapixels"):
        if k not in src:
            src[k] = "user" if o.get(k) is not None else "workflow_default"
    if "fps" not in src:
        fixed = str((caps.get("fps") or {}).get("status") or "").lower() == "fixed"
        src["fps"] = "workflow_fixed" if fixed else (
            "user" if o.get("fps") is not None else "workflow_default")
    if "align" not in src:
        src["align"] = "package_default"
    if src:
        o["sources"] = src
    return o


def resolve_runtime(cfg: dict, scenes: list[dict]) -> dict:
    """运行层参数落盘（R2/R3/R4）：段范围 / 段间休息 / 完成后关机。

    这里只做类型、取值与段 id 核对；真正的生效在 Runner（启动参数 > 本块配置 > 包默认值）。
    """
    rt = cfg.get("runtime") or {}
    if not isinstance(rt, dict):
        raise BuildError("runtime 应为对象")
    unknown = [k for k in rt if k not in RUNTIME_KEYS and k != "sources"]
    if unknown:
        raise BuildError(f"runtime 里有 Runner 不读的键：{unknown}（只认 {' / '.join(RUNTIME_KEYS)}）")
    ids = [s["id"] for s in scenes]

    seg = rt.get("segments") or {}
    if not isinstance(seg, dict):
        raise BuildError("runtime.segments 应为对象")
    for k in seg:
        if k not in ("from", "to", "only"):
            raise BuildError(f"runtime.segments 里有 Runner 不读的键：{k}（只认 from / to / only）")
    only = seg.get("only") or []
    if isinstance(only, str):
        only = [x.strip() for x in only.split(",") if x.strip()]
    if not isinstance(only, list):
        raise BuildError("runtime.segments.only 应为字符串列表")
    for name in ("from", "to"):
        v = seg.get(name)
        if v is not None and v not in ids:
            raise BuildError(f"runtime.segments.{name}={v!r} 不是工程里的段（现有段：{ids}）")
    missing = [x for x in only if x not in ids]
    if missing:
        raise BuildError(f"runtime.segments.only 引用了不存在的段：{missing}（现有段：{ids}）")

    rest = rt.get("rest") or {}
    if not isinstance(rest, dict):
        raise BuildError("runtime.rest 应为对象")
    for k in rest:
        if k not in ("every", "minutes"):
            raise BuildError(f"runtime.rest 里有 Runner 不读的键：{k}（只认 every / minutes）")
    every = rest.get("every", 0)   # 包默认：不歇；显式写 every>0 才开启
    minutes = rest.get("minutes", 10)
    for label, v in (("runtime.rest.every", every), ("runtime.rest.minutes", minutes)):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise BuildError(f"{label} 应为数字，实际 {v!r}")
        if v < 0:
            raise BuildError(f"{label} 不能为负，实际 {v}")
    if every and not minutes:
        raise BuildError("runtime.rest：every>0 时 minutes 必须大于 0")

    shut = rt.get("shutdown") or {}
    if not isinstance(shut, dict):
        raise BuildError("runtime.shutdown 应为对象")
    for k in shut:
        if k not in ("enabled", "delay_s"):
            raise BuildError(f"runtime.shutdown 里有 Runner 不读的键：{k}（只认 enabled / delay_s）")
    if "enabled" in shut and not isinstance(shut["enabled"], bool):
        raise BuildError(f"runtime.shutdown.enabled 应为布尔，实际 {shut['enabled']!r}")
    delay = shut.get("delay_s", 60)
    if isinstance(delay, bool) or not isinstance(delay, (int, float)) or delay < 0:
        raise BuildError(f"runtime.shutdown.delay_s 应为不小于 0 的数字，实际 {delay!r}")

    out = {
        "segments": {"from": seg.get("from"), "to": seg.get("to"), "only": list(only)},
        "rest": {"every": int(every), "minutes": int(minutes)},
        "shutdown": {"enabled": bool(shut.get("enabled", False)), "delay_s": int(delay)},
        "sources": {"segments": "config" if (only or seg.get("from") or seg.get("to")) else "package_default",
                    "rest_every": "config" if "every" in rest else "package_default",
                    "rest_minutes": "config" if "minutes" in rest else "package_default",
                    "shutdown": "config" if "enabled" in shut else "package_default",
                    "shutdown_delay": "config" if "delay_s" in shut else "package_default"},
    }
    return out


def _scene_continuity_contract(cfg: dict, sid: str) -> dict:
    """Read high-level director continuity intent without turning it into raw frame params."""
    sc = cfg.get("scenes") if isinstance(cfg.get("scenes"), dict) else {}
    blocks = []
    if isinstance(sc.get("defaults"), dict):
        blocks.append(sc["defaults"])
    if sc.get("from") == "list":
        item = next((x for x in (sc.get("list") or []) if isinstance(x, dict) and str(x.get("id")) == str(sid)), None)
        if isinstance(item, dict):
            blocks.append(item)
    if isinstance(sc.get("derive"), dict):
        blocks.append(sc["derive"])
    ov = (sc.get("overrides") or {}).get(sid)
    if isinstance(ov, dict):
        blocks.append(ov)
    contract = None
    for block in blocks:
        value = block.get("continuity_contract")
        if isinstance(value, dict):
            contract = dict(value)
    return contract or {}


def apply_window_plans(cfg: dict, project: dict, notes: list[str]) -> None:
    """按所选引擎给每个 Job 定 render_strategy / window_plan。

    - 镜头时长与生成策略由导演决定；Python 只做技术可行性校验、帧数计算与窗口编译，不按时长替导演改写。
    - CF：普通单次生成 ≤15 s；同一不中断长镜头用 windowed_long_video（ComfyUI ≥0.44 内置
      MiniMaxH3ContextWindows 同 Job 窗口化，Runner 自动插入节点），或拆 ≤15 s Job 接通 addguide_chain。
    - Tela：普通单窗 single_pass 生产上限 15 s（按目标秒数判断，合法帧数上取到 17j+5 网格，
      24 fps 的 15 s = 362 帧；124 帧/约 5 秒是短窗口质量参考，不是镜头时长模板）。
      超过 15 s 必须由导演显式选择 windowed_long_video 或拆分镜头；651 帧/27.125 s 只是引擎技术边界。
      支持 1.5 s 快切到 15 s 单窗、12 s 主动多窗以及不等长镜头；禁止按时长自动决定艺术结构。
    - 实际传入 Video 参考（video_ref / video_refs / source_video）的单次生成上限 10 s；
      仅图片、首尾帧或仅做离线分析的源视频不受此专项限制。
    - continuity_contract.generation_preference 只作为高层意图读取：导演已声明的策略优先，
      不覆盖显式策略；自动只补底层帧数/重叠/桥接技术参数。
    """
    engine = str(project.get("engine") or "").strip().lower()
    repo = find_skillpack_root(cfg)
    tw = load_repo_module(repo, "tela_window_plan")
    cw = load_repo_module(repo, "cf_window_plan")
    fps = int((project.get("output") or {}).get("fps") or 24)
    transport = str((cfg.get("execution_policy") or {}).get("tela_transport") or "cli").lower()
    errs: list[str] = []
    scenes = project.get("scenes") or []
    gs = load_repo_module(repo, "generation_strategy")
    contracts = [_scene_continuity_contract(cfg, sc.get("id")) for sc in scenes]
    # Resolve incoming bridges before choosing a window plan for the source Job.
    for idx, (sc, contract) in enumerate(zip(scenes, contracts)):
        pref = str(contract.get("generation_preference") or "").strip().lower()
        if not (pref in ("tela_extend", "addguide_chain", "add_guide")
                or sc.get("extend_from") or sc.get("addguide")):
            continue
        prev = scenes[idx - 1] if idx else None
        if not prev or not gs.same_shot_bridge(
                {**prev, "continuity_contract": contracts[idx - 1]},
                {**sc, "continuity_contract": contract}):
            errs.append(f"段 {sc.get('id')}: Extend / AddGuide 必须接紧邻同一 Shot，不能跨剪辑点")
            continue
        if pref == "tela_extend" and engine == "tela":
            sc.setdefault("extend_from", prev["id"])
        if pref in ("addguide_chain", "add_guide") and engine == "comfyui":
            sc["addguide"] = True
            sc.setdefault("video_ref", f"segments/{prev['id']}.mp4")
    extend_sources = {str(s.get("extend_from")) for s in scenes if s.get("extend_from")}
    for idx, (sc, contract) in enumerate(zip(scenes, contracts)):
        sid = sc.get("id", "?")
        pref = str(contract.get("generation_preference") or "").strip().lower()
        if pref in ("addguide_chain", "add_guide") and engine == "tela":
            errs.append(f"段 {sid}: continuity_contract 要求 AddGuide，但 Tela 不支持；"
                        "同一 Job 长镜头请用 windowed_long_video")
        if pref == "tela_extend" and engine == "comfyui":
            errs.append(f"段 {sid}: continuity_contract 要求 tela_extend，ComfyUI 不支持；"
                        "CF 长镜头请用 windowed_long_video（同 Job 窗口化），"
                        "或拆同一 Shot 的 ≤15s Job 并接通 AddGuide")
        if not sc.get("render_strategy"):
            declared = gs.declared_render_strategy(
                sc, {"continuity_contract": contract})
            if declared:
                sc["render_strategy"] = declared
        strategy = str(sc.get("render_strategy") or "").strip().lower()
        sec = float(sc.get("seconds") or 0)
        extend_scene = bool(sc.get("extend_from")) or str(sid) in extend_sources
        has_video_ref = bool(sc.get("video_ref") or sc.get("video_refs") or sc.get("guide_video")
                             or (project.get("source_video") and not sc.get("video_ref")))
        internal_bridge = (sc.get("addguide") and idx > 0
                           and sc.get("video_ref") == f"segments/{scenes[idx-1]['id']}.mp4"
                           and not (sc.get("video_refs") or sc.get("guide_video") or project.get("source_video")))
        if has_video_ref and sec > 10.0 + 0.000001 and not internal_bridge and "extend_from" not in sc:
            errs.append(f"段 {sid}: 实际传入 Video 参考的单次生成上限 10 s；当前 {sec:g}s。"
                        "请将 Video 参考片段剪到 ≤10 s，或改用图片参考/首尾帧/仅分析源视频")
        if "extend_from" in sc:
            if engine != "tela" or project.get("source_video") or sc.get("window_plan"):
                errs.append(f"段 {sid}: Extend 仅允许独立 Tela CLI 单窗，不接其他视频或窗口请求")
                continue
            try:
                bridge = tw.extend_plan(project["scenes"], sc, fps, transport)
                notes.append(f"段 {sid}: Tela Extend {bridge}")
                if not strategy:
                    strategy = "single_pass"
                    sc["render_strategy"] = strategy
            except ValueError as exc:
                errs.append(f"段 {sid}: {exc}")
                continue
        if engine == "comfyui":
            if strategy not in ("", "single_pass", "windowed_long_video", "addguide_chain"):
                errs.append(f"段 {sid}: ComfyUI 不支持 render_strategy={strategy!r}")
            if sc.get("addguide"):
                if strategy == "windowed_long_video":
                    errs.append(f"段 {sid}: addguide 与 windowed_long_video 互斥；"
                                "同一 Job 已声明上下文窗口化，不能再叠加跨 Job 引导")
                strategy = "addguide_chain"
            elif strategy == "addguide_chain":
                errs.append(f"段 {sid}: addguide_chain 必须真的写 addguide: true 并接通 AddGuide")
            strategy = strategy or "single_pass"
            if strategy == "windowed_long_video":
                wp = sc.get("window_plan") if isinstance(sc.get("window_plan"), dict) else {}
                try:
                    planned = cw.plan(
                        seconds=sec, fps=fps, render_strategy="windowed_long_video",
                        frames=wp.get("frames"), overlap=wp.get("overlap"),
                        sequential_steps=wp.get("sequential_steps"),
                        carry_frames=wp.get("carry_frames"),
                        fuse_method=wp.get("fuse_method"), freenoise=wp.get("freenoise"),
                    )
                except ValueError as exc:
                    errs.append(f"段 {sid}: CF 窗口规划失败——{exc}")
                    sc["render_strategy"] = strategy
                    continue
                if wp.get("total_frames") not in (None, planned["total_frames"]):
                    errs.append(
                        f"段 {sid}: window_plan.total_frames={wp.get('total_frames')} 与按时长换算 "
                        f"{planned['total_frames']} 不一致")
                errs.extend(f"段 {sid}: {e}" for e in cw.validate_plan(
                    planned, engine="comfyui", seconds=sec, fps=fps))
                sc["render_strategy"] = "windowed_long_video"
                sc["window_plan"] = planned
                notes.append(
                    f"段 {sid}: ComfyUI 同 Job 窗口化 {planned['expected_windows']} 窗"
                    f"（context_length={planned['frames']}，context_overlap={planned['overlap']}，"
                    "Runner 自动插入 MiniMaxH3ContextWindows）")
                continue
            if strategy == "single_pass" and sc.get("window_plan"):
                errs.append(f"段 {sid}: single_pass 不应带 window_plan；"
                            "要同 Job 分窗请显式 render_strategy=windowed_long_video")
            if strategy in ("single_pass", "addguide_chain") and sec > 15.0 + 1e-6:
                errs.append(
                    f"段 {sid}: {sec:g}s 超过 ComfyUI 普通单窗口 15 s 能力；"
                    "同一不中断长镜头请声明 render_strategy=windowed_long_video"
                    "（ComfyUI ≥0.44 内置 MiniMaxH3ContextWindows，自动同 Job 窗口化），"
                    "或拆同一 Shot 的 ≤15s Job 并接通 addguide_chain")
            sc["render_strategy"] = strategy
            continue

        if strategy == "addguide_chain":
            errs.append(f"段 {sid}: addguide_chain 只允许 ComfyUI；Tela 用 windowed_long_video")
        if sc.get("addguide"):
            errs.append(f"段 {sid}: Tela 不支持 MiniMaxH3AddGuide；改用 windowed_long_video 或普通参考图")
        if strategy not in ("", "single_pass", "windowed_long_video", "multi_shot"):
            errs.append(f"段 {sid}: 未知 render_strategy={strategy!r}")
            continue
        if strategy == "multi_shot":
            # --shots storyboard 由 Runner 消费；这里只登记策略，不把多镜误当成窗口化。
            sc["render_strategy"] = strategy
            notes.append(f"段 {sid}: multi_shot 走 Tela --shots storyboard，各 shot 单独渲染后拼接，不是一镜到底窗口化")
            continue
        wp = sc.get("window_plan") if isinstance(sc.get("window_plan"), dict) else {}
        if not strategy and not extend_scene and sec > tw.ordinary_single_pass_seconds(fps) + 0.000001:
            errs.append(f"段 {sid}: {sec:g}s 超过 Tela 常规单窗上限 {tw.ordinary_single_pass_seconds(fps):g}s；"
                        "请由导演显式选择 windowed_long_video 或拆分镜头，不能由时长自动决定策略")
            continue
        if not strategy and not extend_scene:
            alternative = tw.alternative_window_plan(
                sec, fps, guided=bool(sc.get("video_ref") or sc.get("video_refs")
                                      or (cfg.get("source_video") and not sc.get("video_ref"))))
            if alternative:
                errs.append(
                    f"段 {sid}: Tela {sec:g}s 同时存在 single_pass 与 windowed_long_video 两个可行策略"
                    f"（windowed 约 {alternative['expected_windows']} 窗）；请导演按本镜头连续性需求显式选择 "
                    "render_strategy 或优先在 storyboard 声明 continuity_contract.generation_preference"
                    "（有真实切点时按镜头拆分）；scenes.overrides 仅作单段执行覆盖，"
                    "勿用全片同一策略一刀切消报错，不能由 Python 默认 single_pass")
                continue
        if extend_scene and not strategy:
            strategy = "single_pass"
        strategy = tw.strategy_for(tw.frames_from_seconds(sec, fps), strategy, wp)
        if strategy == "single_pass" and wp:
            errs.append(f"段 {sid}: single_pass 不应带 window_plan；要分窗请显式 windowed_long_video")
        try:
            planned = tw.plan(
                seconds=sec, fps=fps, render_strategy=strategy,
                frames=wp.get("frames"), overlap=wp.get("overlap"),
                blend=wp.get("blend"), rope=wp.get("rope"),
                guided=bool(sc.get("video_ref") or sc.get("video_refs")
                            or (cfg.get("source_video") and not sc.get("video_ref"))),
                extend=extend_scene)
        except ValueError as exc:
            errs.append(f"段 {sid}: 窗口规划失败——{exc}")
            continue
        if strategy == "single_pass" and planned["total_frames"] > tw.SINGLE_PASS_MAX_FRAMES and not extend_scene:
            errs.append(f"段 {sid}: {sec:g}s / {planned['total_frames']} 帧超过 Tela 引擎单次采样硬边界 "
                        f"{tw.SINGLE_PASS_MAX_FRAMES} 帧（{tw.SINGLE_PASS_MAX_FRAMES / float(fps):g}s）；"
                        "请由导演显式选择 windowed_long_video 连续窗口生成或拆分镜头")
        sc["render_strategy"] = planned["render_strategy"]
        sc["window_plan"] = planned
        if planned["render_strategy"] == "windowed_long_video":
            raw_prompt = str(sc.get("prompt") or "")
            if "||" not in raw_prompt:
                try:
                    compiled = tw.compile_window_prompts(raw_prompt, planned, fps=fps)
                    sc["prompt"] = compiled["prompt"]
                    sc["source_prompt"] = raw_prompt
                    if cfg.get("mode") == "drama":
                        project.setdefault("_dialogue_source_prompts", {})[sid] = raw_prompt
                    project.setdefault("prompt_compilation", {})[sid] = {
                        k: v for k, v in compiled.items() if k != "prompt"
                    }
                    notes.append(f"段 {sid}: 按 {compiled['window_count']} 个实际窗口编译局部提示词"
                                 f"（共享 preamble {compiled['preamble_chars']} 字符）")
                except ValueError as exc:
                    errs.append(f"段 {sid}: 逐窗提示词编译失败——{exc}")
            else:
                project.setdefault("prompt_compilation", {})[sid] = {
                    "schema": tw.PROMPT_COMPILATION_SCHEMA,
                    "mode": "precompiled_prompt_blocks",
                    "window_count": tw.prompt_block_count(raw_prompt),
                }
        errs.extend(f"段 {sid}: {e}" for e in tw.validate_plan(
            planned, prompt=sc.get("prompt") or "", engine="tela",
            transport=transport, strategy=planned["render_strategy"]))
    fail_list("引擎执行策略校验失败：", errs)


def build_project(cfg: dict, scenes: list[dict], engine: str | None = None) -> dict:
    """工程执行配置。engine 由调用方解析后传入（能力门控路由的结果）。

    直接调用本函数时也必须给出 engine；新工程不再缺省成 ComfyUI。
    缺 engine 或写 auto 都直接失败，能力路由必须在外层先完成并锁定。
    """
    mode = cfg.get("mode")
    engine = str(engine or cfg.get("engine") or "").strip().lower()
    if not engine:
        raise BuildError("新工程缺 engine：必须先确认并锁定 comfyui / tela，不得默认 ComfyUI")
    if engine == "auto":
        raise BuildError("engine=auto 必须先经过能力确认并锁定成具体引擎，构建期不再自动路由")
    if engine not in ENGINES:
        raise BuildError(f"engine 只能是 comfyui 或 tela，实际 {engine!r}")
    for key in ("video_workflow", "video_map"):
        if not cfg.get(key):
            raise BuildError(f"配置缺少 {key}")
    for key in ("video_map", "image_map"):
        if not isinstance(cfg.get(key) or {}, dict):
            raise BuildError(f"{key} 应为对象")
    features = {"music_sync": mode == "dance", "dance_choreography": mode == "dance",
                "dialogue_lipsync": False,
                "subtitles": False}
    for k, v in (cfg.get("features") or {}).items():
        if isinstance(v, bool):
            features[k] = v
    project = {"mode": mode}
    # 引擎选择一次写死进工程配置：Runner、engine_views 都读同一个值，
    # 不再出现「配置说 auto、运行时各自猜」的情况。
    project["engine"] = engine
    for key in ("server", "timeout_s", "poll_s", "source_video"):
        if key in cfg:
            project[key] = cfg[key]
    if engine == "tela":
        # Tela 用专属地址字段；server 只留给旧工程的迁移期 fallback
        project["tela_server"] = (cfg.get("tela_server") or cfg.get("server")
                                  or "http://127.0.0.1:8791")
    project["image_workflow"] = cfg.get("image_workflow", "")
    project["video_workflow"] = cfg["video_workflow"]
    project["image_map"] = cfg.get("image_map") or {}
    project["video_map"] = cfg["video_map"]
    project["defaults"] = cfg.get("defaults") or {}
    project["output"] = resolve_output(cfg.get("output") or {}, cfg.get("capabilities") or {})
    if mode == "drama":
        features["subtitles"] = False
    project["features"] = features
    if isinstance(cfg.get("postprocess"), dict):
        project["postprocess"] = cfg["postprocess"]
    project["capabilities"] = cfg.get("capabilities") or {}
    project["user_options"] = cfg.get("user_options") or {}
    project["assets"] = cfg.get("assets") or []
    # 时长上限由引擎事实决定，不由旧模板里的 15 决定。Tela windowed 单 Job
    # 可到 600 秒；把 15 写进 capabilities 会让下游（以及 AI 自己）再次把它
    # 当成引擎上限，正是这次 13 段切片的直接原因。
    max_seg = engine_max_segment_seconds(cfg, engine)
    project["max_segment_seconds"] = max_seg
    caps = dict(project["capabilities"]) if isinstance(project["capabilities"], dict) else {}
    duration = dict(caps.get("duration") or {})
    duration["max_seconds"] = max_seg
    caps["duration"] = duration
    project["capabilities"] = caps
    project["scenes"] = scenes
    project["merged_file"] = cfg.get("merged_file", "output/merged.mp4")
    project["runtime"] = resolve_runtime(cfg, scenes)
    for k, v in (cfg.get("extra_project_keys") or {}).items():
        if k in project:
            raise BuildError(f"extra_project_keys 里的 {k} 已由模板生成，请在对应配置项里改")
        project[k] = v
    return project


def _link_node(value):
    """API 图里的连线统一成节点 id；不是连线就返回 None。"""
    if isinstance(value, (list, tuple)) and value and isinstance(value[0], (str, int)):
        return str(value[0])
    return None


def _upstream_classes(graph: dict, node_id: str, seen=None) -> set[str]:
    """向上游遍历，收集会碰到的节点 class_type；用于判断引导帧来自视频还是静态图。"""
    seen = seen or set()
    if node_id in seen or node_id not in graph:
        return set()
    seen.add(node_id)
    node = graph[node_id] or {}
    out = {str(node.get("class_type") or "")}
    for v in (node.get("inputs") or {}).values():
        up = _link_node(v)
        if up:
            out |= _upstream_classes(graph, up, seen)
    return out


def _upstream_nodes(graph: dict, node_id: str, seen=None) -> dict[str, dict]:
    """向上游遍历，返回 id→node，用于检查引导帧的取帧/加噪链。"""
    seen = seen or set()
    if node_id in seen or node_id not in graph:
        return {}
    seen.add(node_id)
    node = graph[node_id] or {}
    out = {str(node_id): node}
    for v in (node.get("inputs") or {}).values():
        up = _link_node(v)
        if up:
            out.update(_upstream_nodes(graph, up, seen))
    return out


GUIDE_SEQ_MIN_FRAMES = 22


def _int_literal(value):
    """只认字面量整数；连到 PrimitiveInt 的输入返回 None（无法在构建期断言）。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and float(value).is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def _guide_frame_chain_errors(graph: dict, nodes: dict[str, dict], image_link: str,
                             label: str, aid: str) -> list[str]:
    """引导帧必须是「上一段尾部 ≥22 帧序列 + 加噪」，不是一张尾帧也不是 5 帧。

    官方长视频工作流的写法是 VHS_LoadVideo → GetImageRangeFromBatch[-1,22]
    → ImageAddNoise(0.2–0.5) → AddGuide.image。只喂单帧/5 帧时批次会被 17k+5 网格
    压到最小档，模型在接缝处重新起姿；不加噪则帧复制的高光过渡偏亮偏油。
    """
    errs: list[str] = []
    frames = 0
    range_found = False
    for nid, n in nodes.items():
        ct = str((n or {}).get("class_type") or "")
        ins = (n or {}).get("inputs") or {}
        if "GetImageRangeFromBatch" in ct:
            range_found = True
            nf = _int_literal(ins.get("num_frames"))
            if nf is not None:
                frames = max(frames, nf)
            if _int_literal(ins.get("start_index")) != -1:
                errs.append(f"{label}: AddGuide#{aid} 必须取源段尾部 start_index=-1")
        elif "VHS_LoadVideo" in ct:
            if any(_int_literal(ins.get(k, 0)) != 0 for k in ("frame_load_cap", "skip_first_frames")):
                errs.append(f"{label}: AddGuide#{aid} 必须加载完整源段后取尾")
    if frames < GUIDE_SEQ_MIN_FRAMES:
        got = f"取到 {frames} 帧" if frames else "没有可判定的帧数"
        errs.append(
            f"{label}: MiniMaxH3AddGuide#{aid} 的引导帧不足 {GUIDE_SEQ_MIN_FRAMES} 帧（{got}）；"
            f"image 链要用 VHS_LoadVideo 载上一段尾部 {GUIDE_SEQ_MIN_FRAMES} 帧，"
            f"再经 GetImageRangeFromBatch(start_index=-1, num_frames={GUIDE_SEQ_MIN_FRAMES})。"
            "只喂一张尾帧或 5 帧会在 17k+5 网格上被压到最小档，接缝处重新起姿"
            "（references/generation-continuity-policy.md §5）")
    short_caps = []
    for nid, n in nodes.items():
        if "VHS_LoadVideo" not in str((n or {}).get("class_type") or ""):
            continue
        cap = _int_literal(((n or {}).get("inputs") or {}).get("frame_load_cap"))
        if cap and 0 < cap < GUIDE_SEQ_MIN_FRAMES:
            short_caps.append(f"{nid}={cap}")
    if short_caps:
        errs.append(
            f"{label}: MiniMaxH3AddGuide#{aid} 的 VHS_LoadVideo 只载了 {', '.join(short_caps)} 帧，"
            f"尾部再取 {GUIDE_SEQ_MIN_FRAMES} 帧也是空的；把 frame_load_cap 设为 0（整段解码）"
            "再用取帧节点取尾")
    if not any("ImageAddNoise" in str((n or {}).get("class_type") or "") for n in nodes.values()):
        errs.append(
            f"{label}: MiniMaxH3AddGuide#{aid} 的引导帧没有过 ImageAddNoise（建议 strength 0.2–0.5）；"
            "纯帧复制的高光过渡偏亮偏油，接缝会显脏。看得到的上游："
            f"{sorted({str((n or {}).get('class_type') or '') for n in nodes.values()})}")
    if not range_found:
        errs.append(
            f"{label}: MiniMaxH3AddGuide#{aid} 的引导链没有 GetImageRangeFromBatch；"
            f"尾 {GUIDE_SEQ_MIN_FRAMES} 帧要由取帧节点取出（start_index=-1），"
            "不要指望 VHS 的 skip 参数自己凑对你的段长（R-005）")
    return errs


def addguide_policy_errors(scene: dict, scenes: list[dict], label: str) -> list[str]:
    """AddGuide 的合同：同一无切镜连续镜头（共享 shot_id）+ 工程内前段真实视频媒体条件。

    与 addguide_wiring_errors() 分工：那个查「工作流接通没有」，这个查「合同允不允许」。
    两者都过，才允许一段 AddGuide 说明书成立。AddGuide 用于跨任务媒体条件续接
    （分阶段生成反馈迭代或基于已有媒体延长），不按镜头总秒数设人为门槛。
    """
    errs: list[str] = []
    sc = scene or {}
    sid = str(sc.get("id") or "?")
    w = f"{label} 段 {sid}"
    shot_id = str(sc.get("shot_id") or "").strip()
    if not shot_id:
        errs.append(f"{w}: addguide 段必须写 shot_id——同一不中断镜头拆出的各 Job 共享同一个 "
                    "shot_id（references/generation-continuity-policy.md 情况 B）。"
                    "普通连续性不接上一段视频。")
        return errs
    total = 0.0
    for x in scenes or []:
        if str((x or {}).get("shot_id") or "").strip() != shot_id:
            continue
        sec = (x or {}).get("seconds")
        if isinstance(sec, (int, float)) and not isinstance(sec, bool):
            total += float(sec)
    ref_norm = str(sc.get("video_ref") or "").replace("\\", "/")
    m_prev = re.fullmatch(r"segments/(.+)\.mp4", ref_norm)
    if not m_prev:
        errs.append(
            f"{w}: addguide 必须写 video_ref='segments/<前段ID>.mp4' 指向工程内前段真实视频媒体，"
            "不能用文字描述或普通静态参考图冒充媒体条件续接")
        return errs
    prev_id = m_prev.group(1)
    prev_scene = next((x for x in (scenes or []) if (x or {}).get("id") == prev_id), None)
    prev_shot = str((prev_scene or {}).get("shot_id") or "").strip()
    if prev_scene is None:
        errs.append(f"{w}: addguide 的 video_ref 指向 {prev_id}，但工程里没有这个段")
    elif not prev_shot:
        errs.append(f"{w}: addguide 引导段 {prev_id} 没有写 shot_id，无法证明两者是同一不中断镜头")
    elif prev_shot != shot_id:
        errs.append(f"{w}: addguide 跨镜头使用（本段 shot_id={shot_id}，"
                    f"引导段 {prev_id} shot_id={prev_shot}）；只允许同一不中断镜头内部衔接")
    return errs


def addguide_wiring_errors(graph: dict | None, label: str) -> list[str]:
    """AddGuide 不是「节点存在」就算数：必须未旁路、conditioning 接到实际 guider，且 image 来自视频。"""
    if not isinstance(graph, dict) or not graph:
        return [f"{label}: 读不到工作流 API 图，无法确认 AddGuide 是否接通"]
    errs: list[str] = []
    guides = [nid for nid, n in graph.items()
              if "MiniMaxH3AddGuide" in str((n or {}).get("class_type") or "")]
    if not guides:
        return [f"{label}: 工作流没有 MiniMaxH3AddGuide（或该节点被 bypass 未导出）；"
                "当前工作流不支持真正的连续镜头引导，不能写 addguide: true"]
    for aid in guides:
        in_use = [nid for nid, n in graph.items()
                  if _link_node(((n or {}).get("inputs") or {}).get("conditioning")) == aid
                  and "BasicGuider" in str((n or {}).get("class_type") or "")]
        if not in_use:
            errs.append(f"{label}: MiniMaxH3AddGuide#{aid} 的 CONDITIONING 没有接到任何 BasicGuider，"
                        "当前只是旁路/孤立节点，不能算连续引导")
            continue
        for bid in in_use:
            sampler = [nid for nid, n in graph.items()
                       if _link_node(((n or {}).get("inputs") or {}).get("guider")) == bid
                       and ("Sampler" in str((n or {}).get("class_type") or "")
                            or "Guider" in str((n or {}).get("class_type") or ""))]
            if not sampler:
                errs.append(f"{label}: BasicGuider#{bid} 没有接到实际采样器，AddGuide 不会进入成片")
        image_link = _link_node(((graph.get(aid) or {}).get("inputs") or {}).get("image"))
        if not image_link:
            errs.append(f"{label}: MiniMaxH3AddGuide#{aid} 的 image 没有接线")
        else:
            up = _upstream_classes(graph, image_link)
            if not any("VHS_LoadVideo" in c for c in up):
                errs.append(f"{label}: MiniMaxH3AddGuide#{aid} 的 image 上游没有 VHS_LoadVideo "
                            f"（实际上游：{sorted(c for c in up if c)}）；这看起来是末帧图片输入，"
                            "不是真正接通的视频引导")
            else:
                errs.extend(_guide_frame_chain_errors(
                    graph, _upstream_nodes(graph, image_link), image_link, label, aid))
    if not any("MiniMaxH3ReferenceToVideo" in str((n or {}).get("class_type") or "")
               for n in graph.values()):
        errs.append(f"{label}: 工作流缺少 MiniMaxH3ReferenceToVideo，AddGuide 无法形成 H3 引导条件")
    return errs


def _empty_video_slot_errors(graph: dict | None, video_map: dict | None,
                             has_external_video: bool, where: str) -> list[str]:
    """H3 ref_videos 若接的是空 VHS_LoadVideo，且没有可注入的视频源，运行必然解码失败。"""
    if not isinstance(graph, dict):
        return []
    errs: list[str] = []
    vm = video_map if isinstance(video_map, dict) else {}
    vi = vm.get("video_input")
    vi_node = str(vi.get("node")) if isinstance(vi, dict) and vi.get("node") is not None else ""
    vi_field = str(vi.get("field") or "") if isinstance(vi, dict) else ""
    for nid, node in graph.items():
        if "MiniMaxH3ReferenceToVideo" not in str((node or {}).get("class_type") or ""):
            continue
        for key, value in ((node or {}).get("inputs") or {}).items():
            if not str(key).startswith("ref_videos.ref_video_"):
                continue
            link = _link_node(value)
            if not link:
                continue
            src = graph.get(link) or {}
            if "VHS_LoadVideo" not in str((src or {}).get("class_type") or ""):
                continue
            if str(((src or {}).get("inputs") or {}).get("video") or "").strip():
                continue
            mapped = (vi_node == link and vi_field == "video")
            if mapped and has_external_video:
                continue
            why = ("本段/工程没有声明 video_ref、video_refs、guide_video 或 source_video"
                   if not has_external_video else
                   "video_map.video_input 没有指向这个加载节点")
            errs.append(
                f"{where}: [E_EMPTY_VIDEO_SLOT] 工作流把空 VHS_LoadVideo#{link} 接到了 "
                f"MiniMaxH3ReferenceToVideo 的 {key}，但{why}；空槽提交时会报 "
                "input could not be loaded with cv。请删除空 VHS 节点及其 ref_videos 输入，"
                "或声明真实源视频并把 video_map.video_input 指向该节点")
    return errs


def precheck(project: dict, graphs: dict, root: Path, label: str, produced=None, *, cfg: dict) -> list[str]:
    """Runner 提交前预检的同款规则，提前到构建期；另加 Runner 会静默放过的情况。

    produced: 这些路径视为「运行时会由本工程的其他段产出」，可以暂不存在；缺省按 scenes 推算。
    cfg: 必填的工程源配置；用于定位 Skillpack 根目录和加载共享模块，禁止传空字典代替。
    """
    errs: list[str] = []
    assets = project.get("assets") or []
    scenes = project.get("scenes") or []
    im, vm = project.get("image_map") or {}, project.get("video_map") or {}
    caps = project.get("capabilities") or {}
    out = {**(project.get("defaults") or {}), **(project.get("output") or {})}
    if not assets and not scenes:
        errs.append(f"{label}: assets 与 scenes 都为空")
    if assets and (not im.get("prompt") or not im.get("image_output")):
        errs.append(f"{label}: assets 非空，但 image_map 缺少 prompt 或 image_output")
    if scenes and (not vm.get("prompt") or not vm.get("video_output")):
        errs.append(f"{label}: video_map 缺少 prompt 或 video_output")
    engine = str(project.get("engine") or "").strip().lower()
    if engine not in ENGINES:
        errs.append(f"{label}: project.engine 未声明或非法（{engine or '空'}）；"
                    "引擎必须在创建时确认并锁定，不在预检阶段默认 comfyui")
        return errs

    def engine_ok(name, g):
        """引擎与模板必须对得上：Tela 模板只能走 engine=tela，ComfyUI 工作流不能用于 Tela。"""
        tela = is_tela_template(g)
        if engine == "tela" and not tela:
            errs.append(f"{label}: {name} 不是 Tela 模板（engine=tela 要求恰好一个 "
                        f"{' / '.join(TELA_OUTPUT_CLASSES)} 节点）；ComfyUI 工作流不能用于 Tela")
            return False
        if engine != "tela" and any(v.get("class_type") in TELA_OUTPUT_CLASSES for v in g.values()):
            errs.append(f"{label}: {name} 是 Tela 模板，但 engine={engine}；"
                        f"要用 Tela 请在配置里写 engine=tela")
            return False
        return True

    def graph_for(name, where):
        if not name:
            errs.append(f"{label}: {where} 没有指定工作流文件")
            return None
        if name in graphs:
            return graphs[name] if engine_ok(name, graphs[name]) else None
        p = root / name
        if not p.is_file():
            errs.append(f"{label}: {where} 指向的工作流文件不存在：{name}")
            return None
        try:
            g = read_json(p, f"{label}: {where}")
        except BuildError as e:
            errs.append(str(e))
            return None
        if not is_api_graph(g):
            errs.append(f"{label}: {where} 指向的 {name} 不是 API 格式工作流")
            return None
        return g if engine_ok(name, g) else None

    def must_exist(rel, where, allow=None):
        # allow=produced：这些路径在 precheck 阶段还没落地，但 copy 段会在下面写出，
        # 不能因为「现在不在盘上」就把新工程判死。
        if allow and str(rel) in allow:
            return
        p = Path(rel)
        if not (p if p.is_absolute() else root / p).is_file():
            errs.append(f"{label}: {where} 文件不存在：{rel}")

    # 15 秒只是 ComfyUI 当前打包工作流的单 Job 能力边界；Tela 的 single-pass
    # 可到 651 帧（约 27.1 s），windowed 还可更长。这里只做工程级上界，真正
    # 的引擎 / 策略校验在 apply_window_plans() 里完成。
    maxs = float(project.get("max_segment_seconds", 600) or 600)
    engine_max = 600.0
    maxs = min(maxs, engine_max) if project.get("max_segment_seconds") else engine_max
    if engine == "comfyui" and any(
            str(sc.get("render_strategy") or "").strip().lower() == "windowed_long_video"
            for sc in scenes):
        # 旧 ComfyUI 工程里遗留的 max_segment_seconds=15 不能把窗口化长镜头切碎。
        maxs = max(maxs, engine_max)
    if project.get("image_workflow"):
        check_map_against_graph(im, graph_for(project["image_workflow"], "image_workflow") or {},
                                f"{label}.image_map", errs)
    top_graph = graph_for(project.get("video_workflow"), "video_workflow")
    if top_graph:
        check_map_against_graph(vm, top_graph, f"{label}.video_map", errs)

    def check_res_wiring(where, mp, g):
        """声明了画幅 / 清晰度就必须接到工作流的分辨率节点（R1）：不接 = 改了配置也没效果。

        只有工作流里真的存在可设分辨率的节点（inputs 里有 aspect_ratio / megapixels 字段）
        才判为「本该接线却没接」；工作流分辨率固定时不算错。
        """
        if not g or not (out.get("aspect_ratio") or out.get("megapixels")):
            return
        if any(k in mp for k in RESOLUTION_MAP_KEYS):
            return
        settable = [(nid, n.get("class_type")) for nid, n in g.items()
                    if any(f in (n.get("inputs") or {}) for f in ("aspect_ratio", "megapixels"))]
        if not settable:
            return
        nid, cls = settable[0]
        errs.append(f"{label} {where}: output 声明了画幅 / 清晰度，但 video_map 没有接到分辨率节点"
                    f"（工作流节点 {nid}（{cls}）有 aspect_ratio / megapixels 输入，没人注入）——"
                    f"请在 video_map 里加 aspect_ratio / megapixels（或 width / height）映射，"
                    f"或删掉 output 里的画幅 / 清晰度声明以沿用工作流默认")

    check_res_wiring("video_map", vm, top_graph)

    asset_ids = {a.get("id") for a in assets}
    for a in assets:
        if not str(a.get("prompt") or "").strip():
            errs.append(f"{label}: 资产 {a.get('id')} 的 prompt 为空")
        for r in a.get("refs") or []:
            must_exist(r, f"资产 {a.get('id')}.refs")

    if produced is None:
        produced = {f"segments/{x.get('id')}.mp4" for x in scenes}
    audio_mod = load_skill_module(cfg, "audio_binding")
    ej = load_skill_module(cfg, "effective_job")
    asset_mod = load_skill_module(cfg, "asset_resolver")
    audio_diags = []
    for sc in scenes:
        sid = sc.get("id", "?")
        w = f"{label} 段 {sid}"
        sec = sc.get("seconds")
        if not isinstance(sec, (int, float)) or isinstance(sec, bool) or not (0.4 < float(sec) <= maxs):
            errs.append(f"{w}: seconds={sec!r} 越界（应在 (0.4, {maxs:g}] 内）")
        if not str(sc.get("prompt") or "").strip() and not (
                str(sc.get("render_strategy") or "").strip().lower() == "multi_shot"
                and sc.get("storyboard")):
            errs.append(f"{w}: prompt 为空")
        refs = list(sc.get("ref_assets") or [])
        for r in refs:
            if r not in asset_ids:
                errs.append(f"{w}: 引用了未定义的资产 {r}")
        files = list(sc.get("ref_files") or [])
        for f in files:
            must_exist(f, f"段 {sid}.ref_files", allow=produced)
        for key in ("audio_file", "audio_driver_file", "lyrics_file"):
            if sc.get(key):
                must_exist(sc[key], f"段 {sid}.{key}", allow=produced)
        for i, row in enumerate(sc.get("voice_references") or [], 1):
            if not isinstance(row, dict) or not row.get("file"):
                errs.append(f"{w}: voice_references[{i}] 缺少 file")
            else:
                must_exist(row["file"], f"段 {sid}.voice_references[{i}].file", allow=produced)
        ref = sc.get("video_ref")
        if ref and not (root / ref).is_file() and ref not in produced:
            errs.append(f"{w}: video_ref 文件不存在，也不是本工程内其他段的产物：{ref}")
        is_prev_product = bool(ref) and str(ref).replace("\\", "/").startswith("segments/")
        if is_prev_product and not sc.get("addguide"):
            errs.append(f"{w}: video_ref 指向上一段产物（{ref}），但本段没有写 addguide: true。"
                        "普通连续性不接上一段视频：需要身体状态时用 reference-map.per_segment.runtime_refs "
                        "显式截 start/end/seconds 作普通参考图；"
                        "只有 >15 秒同一不中断镜头才允许显式 AddGuide。未声明的旧续接字段需要迁移。")
        if sc.get("addguide") and not ref:
            errs.append(f"{w}: 写了 addguide: true 但没有 video_ref（要接哪一段的视频？）")
        if sc.get("addguide") and engine == "tela":
            errs.append(f"{w}: Tela 不支持 MiniMaxH3AddGuide。单一任务内的长镜头改用 "
                        "render_strategy=windowed_long_video；跨 Job 同步音画延续才改用 ComfyUI；"
                        "普通连续性用前部普通参考图。")
        if sc.get("addguide"):
            # 政策合同（generation-continuity-policy.md 情况 B）与接线检查在同一处落地：
            # 接线通过 ≠ 合同成立：还必须「同一无切镜 shot_id | video_ref 指向工程内前段真实视频」。
            errs.extend(addguide_policy_errors(sc, scenes, w))
        for k, vref in enumerate(sc.get("video_refs") or []):
            must_exist(vref, f"段 {sid}.video_refs[{k}]")
        if sc.get("audio_file") and caps.get("audio_input") == "unsupported":
            errs.append(f"{w}: 配置了 audio_file，但 capabilities.audio_input 是 unsupported")
        scene_graph = graph_for(sc.get("video_workflow") or project.get("video_workflow"), f"段 {sid}")
        effective_scene_graph = scene_graph
        if scene_graph is not None and sc.get("parameters"):
            try:
                effective_scene_graph = ej.apply_patch(scene_graph, sc.get("parameters") or {})
            except Exception as exc:
                errs.append(f"{w}: 段级生效参数无法应用到工作流：{exc}")
        mp_eff = audio_mod.merge_video_map(vm, sc.get("video_map"))
        has_external_video = (
            bool(str(project.get("source_video") or "").strip())
            or _scene_declares_external_video(sc)
        )
        if effective_scene_graph is not None:
            errs.extend(_empty_video_slot_errors(
                effective_scene_graph, mp_eff, has_external_video, w))
        if scene_graph is not None:
            a_ctx = audio_mod.resolve_audio_context(sc, mp_eff, effective_scene_graph, engine)
            audio_diags.extend(a_ctx.diagnostics("build_config", sid))
        if sc.get("addguide") and effective_scene_graph is not None:
            errs.extend(addguide_wiring_errors(effective_scene_graph, f"{label} 段 {sid}"))
        if sc.get("video_workflow"):
            g = effective_scene_graph
            if g is not None:
                if not mp_eff.get("prompt") or not mp_eff.get("video_output"):
                    errs.append(f"{w}: 段级 video_map 必须含 prompt 与 video_output")
                check_map_against_graph(mp_eff, g, f"{label} 段 {sid}.video_map", errs)
                check_res_wiring(f"段 {sid}.video_map", mp_eff, g)
        elif sc.get("video_map") and top_graph:
            map_graph = effective_scene_graph if effective_scene_graph is not None else top_graph
            check_map_against_graph(mp_eff, map_graph, f"{label} 段 {sid}.video_map", errs)
            check_res_wiring(f"段 {sid}.video_map", mp_eff, map_graph)
        for fslot in ("first_frame", "last_frame"):
            if sc.get(fslot) and not (isinstance(mp_eff.get(fslot), dict) and mp_eff[fslot].get("node")):
                errs.append(f"{w}: 段有 {fslot}={sc.get(fslot)}，但 video_map 没有映射 {fslot} 槽——"
                            f"提交时这张图会被静默忽略。给模板/工作流补 {fslot} 输入槽并在 video_map 里映射，"
                            "或检查 generation_strategy.mode 是否设成了对应首尾帧模式")
        n_pics = len(files) + len(refs)
        vi = mp_eff.get("video_input")
        if isinstance(vi, dict) and vi.get("field") == "chain_last_frame":
            errs.append(f"{w}: video_map.video_input 不能指向自动末帧图片槽；"
                        "需要身体状态时用 reference-map.per_segment.runtime_refs 显式截帧作普通参考，"
                        "真正连续长镜头请显式 addguide + 视频引导。")
        used = positive_picture_refs(sc.get("prompt") or "")
        if used and max(used) > n_pics:
            errs.append(f"{w}: 提示词引用了 <Picture {max(used)}>，但参考图只有 {len(files) + len(refs)} 张")
        # 与 Runner 使用同一资产解析器：Windows 大小写不敏感、POSIX 敏感，
        # 支持槽位 asset_id 与旧式 match；把参考图槽位错误提前到 Build 预检。
        if mp_eff.get("image_input_slots"):
            slot_refs = []
            for f in files:
                res_f = asset_mod.canonicalize_path(root, f, must_exist=False)
                slot_refs.append(str(res_f.get("canonical") if res_f.get("exists") else f))
            slot_res = asset_mod.resolve_image_slots(mp_eff, slot_refs, root=root)
            for err in slot_res.get("errors") or []:
                errs.append(f"{w}: 参考图槽位绑定失败 [{err.get('code')}] {err.get('detail')}")
    errs.extend(audio_mod.format_aggregated(audio_diags))

    if engine == "tela":
        # Tela 的两条硬约束提前到构建期（其余由 Runner --check 用渲染后的模板核对）
        out_early = {**(project.get("defaults") or {}), **(project.get("output") or {})}
        if (vm.get("width") or vm.get("height")) and int(out_early.get("align") or 16) % 32:
            errs.append(f"{label}: engine=tela 且映射了 width/height 时，output.align 必须是 32 的倍数"
                        f"（Tela 的宽高硬约束），实际 {out_early.get('align')}")
        for sc in scenes:
            g = graph_for(sc.get("video_workflow") or project.get("video_workflow"),
                          f"段 {sc.get('id')}")
            if g is None:
                continue
            n = len(sc.get("ref_assets") or []) + len(sc.get("ref_files") or [])
            slots = tela_image_slots(g)
            if n > slots:
                errs.append(f"{label} 段 {sc.get('id')}: {n} 张参考图超过 Tela 模板的 {slots} 个"
                            f"参考图槽——多出的图会被引擎静默丢弃。先做合法适配：用 set_inputs 给模板加槽，"
                            "或换槽数更多的官方模板；槽位仍不够时在导演设计层合并静态参考。"
                            "不得为迁就槽位删掉承接上一段的输入")

    ar_vals = (caps.get("aspect_ratio") or {}).get("values") or []
    if out.get("aspect_ratio") and ar_vals and out["aspect_ratio"] not in ar_vals:
        errs.append(f"{label}: 画幅 {out['aspect_ratio']} 不在工作流支持值 {ar_vals} 中")
    mp_val = out.get("megapixels")
    mp_caps = caps.get("megapixels") or {}
    if mp_val is not None and not (isinstance(mp_val, str) and mp_val.strip().lower() == "auto"):
        if mp_caps.get("values") and float(mp_val) not in [float(x) for x in mp_caps["values"]]:
            errs.append(f"{label}: 清晰度 {mp_val}MP 不在工作流允许值 {mp_caps['values']} 中")
        rng = mp_caps.get("range") or {}
        if rng and ((rng.get("min") is not None and float(mp_val) < float(rng["min"]))
                    or (rng.get("max") is not None and float(mp_val) > float(rng["max"]))):
            errs.append(f"{label}: 清晰度 {mp_val}MP 越界（工作流范围 {rng}）")
    for sc_mp in (s.get("megapixels") for s in scenes):
        if sc_mp is not None and not (isinstance(sc_mp, str) and sc_mp.strip().lower() == "auto"):
            rng = mp_caps.get("range") or {}
            if mp_caps.get("values") and float(sc_mp) not in [float(x) for x in mp_caps["values"]]:
                errs.append(f"{label}: 段清晰度 {sc_mp}MP 不在工作流允许值 {mp_caps['values']} 中")
            elif rng and ((rng.get("min") is not None and float(sc_mp) < float(rng["min"]))
                          or (rng.get("max") is not None and float(sc_mp) > float(rng["max"]))):
                errs.append(f"{label}: 段清晰度 {sc_mp}MP 越界（工作流范围 {rng}）")
    fps_vals = (caps.get("fps") or {}).get("values") or []
    if out.get("fps") is not None and fps_vals and int(out["fps"]) not in [int(x) for x in fps_vals]:
        errs.append(f"{label}: FPS {out['fps']} 不在工作流允许值 {fps_vals} 中")
    lipsync = bool((project.get("features") or {}).get("dialogue_lipsync")) or str(
        (project.get("user_options") or {}).get("lipsync_policy") or "").lower() not in ("", "none", "off", "false")
    if lipsync and caps.get("dialogue_audio") == "unsupported":
        errs.append(f"{label}: 要求对白/口型，但工作流不支持音频生成（capabilities.dialogue_audio=unsupported）")
    return errs


def precheck_warnings(project: dict, graphs: dict, root: Path, label: str) -> list[str]:
    """Non-blocking capability warnings that must not become silent facts.

    A template default is not an engine limit.  The same values are allowed, but
    the user must see that they were inherited and that high megapixels carry a
    VRAM risk.  These warnings never fail a build.
    """
    warns: list[str] = []
    out = {**(project.get("defaults") or {}), **(project.get("output") or {})}
    caps = project.get("capabilities") or {}
    mp = out.get("megapixels")
    rec = (caps.get("megapixels") or {}).get("recommended_max")
    if mp is not None and rec is not None and not (isinstance(mp, str) and mp.strip().lower() == "auto"):
        try:
            if float(mp) > float(rec):
                basis = (caps.get("megapixels") or {}).get("recommended_basis") or ""
                warns.append(
                    f"{label}: 清晰度 {mp}MP 超过 {rec}MP 的推荐值"
                    + (f"（{basis}）" if basis else "")
                    + "；按用户固定值继续，资源不足时不自动降档")
        except (TypeError, ValueError):
            pass
    sources = (out.get("sources") or {}) if isinstance(out.get("sources"), dict) else {}
    ar = out.get("aspect_ratio")
    if not ar:
        warns.append(f"{label}: output.aspect_ratio 未声明；将沿用工作流/模板默认画幅")
    elif sources.get("aspect_ratio") == "workflow_default":
        warns.append(f"{label}: 画幅 {ar} 来自工作流默认，不是导演/用户选择")
    elif sources.get("aspect_ratio") == "package_default":
        warns.append(f"{label}: 画幅 {ar} 来自包默认；如与故事画幅不同请显式覆盖")
    return warns


# ---------------------------------------------------------------- 参考增强 / 段级参考继承

REFERENCE_MAP_FILE = "task/reference-map.json"
# reference-map 里除图片以外的素材扩展名：它们各有自己的输入通道（video_input / audio_input），
# 绝不能进 ref_files——Runner 会把 ref_files 全部当图片槽上传，Tela 直接按扩展名拒绝。
NON_IMAGE_REF_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".avi",
                      ".wav", ".mp3", ".flac", ".ogg", ".m4a")
REFERENCE_RESOLUTION_FILE = "reference-resolution.json"
CROPPED_DIR = "refs/cropped"      # 裁剪副本落盘位置；原图永不修改
CROP_KEYS = ("left", "top", "width", "height")
REF_MARK = "=== REFERENCE ASSIST (script-generated; do not edit by hand) ==="
TAKE_MARK = "=== SINGLE-TAKE CONSTRAINT (script-generated; do not edit by hand) ==="
KEYFRAME_MARK = "=== KEYFRAME TEMPORAL BINDING (script-generated; do not edit by hand) ==="
KEYFRAME_FIELDS = ("shot_id", "character_id", "instance_id", "subject_binding",
                   "keyframe_order", "time_position", "temporal_role")
KEYFRAME_CONTROLS = ("native_keyframe", "reference_images", "storyboard_panels")
KEYFRAME_TEMPORAL_ROLES = ("opening_keyframe", "start", "intermediate",
                           "action_peak", "end")
INSTANCE_KINDS = ("primary", "reflection", "screen", "photo",
                  "flashback_self", "clone", "disguise_double")
ALL_SCOPE = ("全片", "all", "*", "")
ACTION_REF_ROLE = "action_storyboard"
ACTION_REF_CONTROLS = ("storyboard_panels", "reference_images")


def is_action_ref(entry: dict) -> bool:
    """动作分镜参考（action_storyboard）：软参考，只提供身体力学/间距/兵器轨迹/接触关系/反应姿态。

    它不是身份、服装、场景权威，也不是原生首帧/时间关键帧；解析、继承与门禁按这个
    事实区分，不靠文件名或目录猜。
    """
    if not isinstance(entry, dict):
        return False
    if str(entry.get("role") or "").strip() == ACTION_REF_ROLE:
        return True
    roles = entry.get("roles")
    return isinstance(roles, (list, tuple)) and any(str(r).strip() == ACTION_REF_ROLE for r in roles)


def _action_ref_errors(entries: list[dict], sid: str) -> list[str]:
    errs: list[str] = []
    for e in entries:
        if not is_action_ref(e):
            continue
        aid = e.get("asset_id") or e.get("file") or "<action_storyboard>"
        if not e.get("controls") or not e.get("forbid"):
            errs.append(f"段 {sid}: 动作分镜参考 {aid} 必须同时声明 controls 与 forbid"
                        "（有限权责：只提供动作/接触关系，不覆盖身份/服装/场景权威）")
        control = str(e.get("keyframe_control") or "")
        if control not in ACTION_REF_CONTROLS:
            errs.append(f"段 {sid}: 动作分镜参考 {aid} 必须声明 keyframe_control=storyboard_panels"
                        f" 或 reference_images（实际 {control or '未声明'}）")
        if str(e.get("temporal_role") or "") == "opening_keyframe" or control == "native_keyframe":
            errs.append(f"段 {sid}: 动作分镜参考 {aid} 不是首帧/原生关键帧，"
                        "不能使用 opening_keyframe 或 native_keyframe")
        bad = [k for k in ("shot_id", "instance_id", "keyframe_order", "time_position",
                           "temporal_role") if e.get(k) not in (None, "")]
        if bad:
            errs.append(f"段 {sid}: 动作分镜参考 {aid} 不是角色时间关键帧，不能声明 {', '.join(bad)}")
        suffix = Path(str(e.get("file") or "")).suffix.lower()
        if not suffix or suffix in NON_IMAGE_REF_EXTS:
            errs.append(f"段 {sid}: 动作分镜参考 {aid} 必须是图片文件，实际 {e.get('file')!r}")
    return errs


def _scope_hits(scope: str, sid: str, index: int) -> bool:
    """assets[].scope 的匹配：全片 / 段 id / 序号 / 数字区间。

    区间写法（`S01-S19`、`S01~S19`、`1-19`）必须认：真实舞蹈工程就是这么写
    「主角参考覆盖全片」的，不认会被静默跳过，那一段就丢了身份锚点而不报错。
    """
    s = str(scope or "").strip()
    if s in ALL_SCOPE:
        return True
    parts = [p.strip() for p in re.split(r"[,，/\s]+", s) if p.strip()]
    parts = [p[4:] if p.lower().startswith("job:") else p for p in parts]
    if sid in parts or str(index) in parts:
        return True
    here = re.search(r"(\d+)$", sid)
    for p in parts:
        # A split Job is one identifier, never a segment number range.
        if re.fullmatch(r"SEG\d+-J\d+", p, re.I):
            continue
        m = re.fullmatch(r"[A-Za-z]*(\d+)\s*[-~—–]\s*[A-Za-z]*(\d+)", p)
        if m and here:
            lo, hi = sorted((int(m.group(1)), int(m.group(2))))
            if lo <= int(here.group(1)) <= hi:
                return True
    return False


def _scope_hits_value(value, sid: str, index: int) -> bool:
    """assets[].scope (string) or effective_scope (list of strings)."""
    if isinstance(value, (list, tuple, set)):
        return any(_scope_hits(str(v), sid, index) for v in value)
    return _scope_hits(str(value or ""), sid, index)


def _comfy_slot_label(scene_map: dict, i: int) -> str:
    """ComfyUI 的图片输入槽：按真实映射的节点号 + 字段给出（字段里 {i} 就地展开）。"""
    slots = (scene_map or {}).get("image_input_slots")
    if isinstance(slots, list):
        if i >= len(slots) or not isinstance(slots[i], dict):
            return ""
        return f"{slots[i].get('node')}:{slots[i].get('field') or 'image'}"
    ii = (scene_map or {}).get("image_input")
    if not isinstance(ii, dict):
        return ""
    node = ii.get("node")
    field = str(ii.get("placeholder_field") or ii.get("field") or "image")
    if "{i}" in field:
        field = field.replace("{i}", str(i + int(ii.get("start_index") or 0)))
    elif i:
        field = f"{field}_{i}"
    return f"{node}:{field}"


def load_reference_map(root: Path) -> dict | None:
    p = root / REFERENCE_MAP_FILE
    if not p.is_file():
        return None
    doc = read_json(p, REFERENCE_MAP_FILE)
    if not isinstance(doc, dict):
        raise BuildError(f"{REFERENCE_MAP_FILE} 应为对象")
    return doc


def _map_assets(doc: dict) -> dict:
    """assets 以 label 建索引；label 就是提示词标签（<Picture 1> 等）。

    同一个标签可以出现多次——不同段用同一编号指不同的图（例如 S13 的
    `<Picture 2>` 是第二人物，其它段的 `<Picture 2>` 是主角）。以前按 label
    直接覆盖，后登记的赢，先前那张就凭空消失：S13 的身份锚点因此丢失而不报错。
    重复时改用 `label#2`、`label#3` 作键，按 label 精确查仍是第一条。
    """
    out: dict = {}
    seen: dict = {}
    for a in doc.get("assets") or []:
        if not isinstance(a, dict) or not a.get("label"):
            continue
        key = str(a["label"])
        if key in out:
            seen[key] = seen.get(key, 1) + 1
            key = f"{key}#{seen[key]}"
        out[key] = a
    return out


def _label_sort_key(label: str) -> tuple:
    """<Picture 12> 排在 <Picture 2> 之后；<Picture 2>#3 排在 <Picture 2> 之后。
    非 Picture 标签按原文排，保持稳定。"""
    m = re.fullmatch(r"<(\w+)\s+(\d+)((?:#\d+)?)>", str(label or "").strip(), re.I)
    if not m:
        return (1, 0, 0, str(label))
    dup = int(m.group(3)[1:]) if m.group(3) else 0
    return (0, int(m.group(2)), dup, m.group(1).lower())


def _canonical_label(value) -> str:
    """Canonical spelling for Picture/Subject/Audio/Video labels.

    Handles full-width brackets, missing angle brackets, extra spaces and case
    differences (``picture 2`` -> ``<Picture 2>``).  It deliberately does not
    rewrite arbitrary prose labels.
    """
    s = str(value or "").strip()
    s = s.replace("＜", "<").replace("＞", ">")
    s = re.sub(r"\s+", " ", s)
    m = re.fullmatch(r"<?\s*(picture|subject|audio|video)\s+(\d+)\s*>?", s, re.I)
    if m:
        return f"<{m.group(1).title()} {int(m.group(2))}>"
    return s


def _label_lookup(labels: dict, lab, sid: str, where: str, errs: list[str]):
    """Resolve a per-segment add/remove label without silent misses.

    Exact label wins (including duplicate ``#2`` keys).  Otherwise the
    canonical spelling is resolved; multiple matches are ambiguous and must be
    written exactly, never picked by array order.
    """
    raw = str(lab)
    if raw in labels:
        return labels[raw], raw
    canon = _canonical_label(raw)
    hits = [k for k in labels if _canonical_label(k.split("#", 1)[0]) == canon]
    if len(hits) == 1:
        return labels[hits[0]], hits[0]
    if len(hits) > 1:
        errs.append(f"段 {sid}: {where} 的标签 {lab!r} 命中多个登记项 "
                    f"{sorted(hits)}；请写精确 label，含重复项 #2/#3")
        return None, raw
    errs.append(f"段 {sid}: {where} 引用了未登记的素材 {lab!r}"
                f"（可登记在 {REFERENCE_MAP_FILE} 的 assets）")
    return None, raw


def _per_segment_declared(per_seg: dict, sid: str, idx: int, errs: list[str]):
    """Return the effective per_segment block for one segment.

    Exact key has priority.  Without an exact key, exactly one range key
    (``S02-S15`` / ``S02~S15`` / ``2-15``) may match.  Overlapping ranges are an
    error, not a "last key wins" merge: the old code silently ignored ranges
    because it used ``per_seg.get(sid)``.
    """
    if sid in per_seg:
        return per_seg.get(sid)
    hits = [k for k in per_seg
            if k != sid and _scope_hits(str(k), sid, idx + 1)]
    if not hits:
        return None
    if len(hits) > 1:
        errs.append(f"段 {sid}: per_segment 同时命中多个范围键 {sorted(hits)}；"
                    "请拆成互不重叠的范围或写 exact 段键")
        return None
    return per_seg.get(hits[0])


def _entry_from_asset(a: dict, key: str = "") -> dict:
    raw_role = a.get("role")
    role = raw_role if isinstance(raw_role, str) and raw_role.strip() else ""
    roles = [str(r) for r in (a.get("roles") or []) if str(r).strip()]
    if not role:
        role = roles[0] if roles else "identity_costume"
    return {
        "asset_id": str(key or a.get("label") or ""),  # map key for inheritance
        "manifest_id": a.get("asset_id"),
        "file": str(a.get("source") or ""),
        "source": str(a.get("source") or ""),
        "role": role,
        "roles": roles,
        "controls": list(a.get("controls") or []),
        "preserve": list(a.get("preserve") or []),
        "forbid": list(a.get("forbid") or []),
        "character_id": str(a.get("character_id") or ""),
        "state_key": str(a.get("state_key") or ""),
        **({"view_role": a.get("view_role")} if a.get("view_role") else {}),
        **({"view_id": a.get("view_id")} if a.get("view_role") == "supplement" and a.get("view_id") else {}),
        **({"viewpoint": a.get("viewpoint")} if a.get("viewpoint") else {}),
        "authority_dimensions": list(a.get("authority_dimensions") or []),
        "crop": a.get("crop"),
        "shot_id": a.get("shot_id"),
        "instance_id": a.get("instance_id"),
        "instance_kind": a.get("instance_kind"),
        "subject_binding": a.get("subject_binding"),
        "keyframe_order": a.get("keyframe_order"),
        "time_position": a.get("time_position"),
        "temporal_role": a.get("temporal_role"),
        **({"keyframe_control": a.get("keyframe_control")}
           if a.get("keyframe_control") else {}),
        **({"state_asset_ids": list(a.get("state_asset_ids") or [])}
           if a.get("state_asset_ids") else {}),
    }


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _crop_area(raw) -> tuple[dict | None, str]:
    """校验 crop 声明：整数像素、以原图左上角为原点、宽高为正。"""
    if raw is None:
        return None, ""
    if not isinstance(raw, dict):
        return None, "crop 应为对象 {left, top, width, height}"
    area = {}
    for k in CROP_KEYS:
        v = raw.get(k)
        if isinstance(v, bool) or not isinstance(v, int):
            return None, f"crop.{k} 必须是整数像素，收到 {v!r}"
        if k in ("left", "top") and v < 0:
            return None, f"crop.{k} 不能为负（原点在左上角），收到 {v}"
        area[k] = v
    if area["width"] <= 0 or area["height"] <= 0:
        return None, f"crop.width / crop.height 必须为正，收到 {area['width']}×{area['height']}"
    return area, ""


def _crop_cache_ok(path: Path, width: int, height: int, image_mod) -> bool:
    """缓存文件是否可用：能打开、结构完整、尺寸与声明区域一致。

    只判断「文件存在」会让中断留下的半截 PNG 被当成有效缓存。
    """
    try:
        with image_mod.open(path) as im:
            im.verify()                       # 校验结构，不解码像素
        with image_mod.open(path) as im:
            return tuple(im.size) == (int(width), int(height))
    except Exception:                         # noqa: BLE001  坏文件一律当未命中
        return False


def _materialize_crop(e: dict, root: Path, *, preview=False) -> str:
    """按声明裁出确定性副本；返回错误文本（空串=成功或未声明）。

    规则：不裁剪的图完全不依赖 Pillow；声明了 crop 才要求 Pillow，缺了就失败，
    绝不把原图冒充裁剪结果。缓存键 = 原图内容哈希 + 区域，重建不重复裁剪。
    """
    raw = e.get("crop")
    if not raw:
        return ""
    src_rel = str(e.get("source") or e.get("file") or "")
    src = Path(src_rel)
    if not src.is_absolute():
        src = root / src
    if not src.is_file():
        return f"素材 {e['asset_id']}: 要裁剪的原图不存在 {src_rel}"
    area, why = _crop_area(raw)
    if area is None:
        return f"素材 {e['asset_id']}: {why}"
    try:
        from PIL import Image          # noqa: PLC0415  只有真裁时才需要
    except Exception:                  # noqa: BLE001
        return (f"素材 {e['asset_id']}: 声明了 crop，但本机没有 Pillow，无法确定性裁剪；"
                f"pip install pillow，或改用已裁好的整图")
    with Image.open(src) as im:
        w, h = im.size
        right, bottom = area["left"] + area["width"], area["top"] + area["height"]
        if right > w or bottom > h:
            return (f"素材 {e['asset_id']}: crop 越界——原图 {w}×{h}，"
                    f"区域 left={area['left']} top={area['top']} "
                    f"{area['width']}×{area['height']} 右下角到 ({right},{bottom})")
        src_hash = _sha256_file(src)
        out_dir = root / CROPPED_DIR
        name = (f"{src.stem}_{src_hash[:8]}_"
                f"{area['left']}_{area['top']}_{area['width']}x{area['height']}.png")
        out = out_dir / name
        if preview:
            e.update(file=out.relative_to(root).as_posix(), crop=dict(area), source_sha256=src_hash, _preview_crop=True)
            return ""
        if not out.is_file() or not _crop_cache_ok(out, area["width"], area["height"], Image):
            if out.is_file():                   # 损坏/尺寸不符的缓存不认，重裁覆盖
                try:
                    out.unlink()
                except OSError:
                    pass
            out_dir.mkdir(parents=True, exist_ok=True)
            im.convert("RGBA").crop((area["left"], area["top"], right, bottom)).save(out, "PNG")
    e["file"] = out.relative_to(root).as_posix()
    e["crop"] = dict(area)
    e["source_sha256"] = src_hash
    e["file_sha256"] = _sha256_file(out)
    return ""


RUNTIME_REF_DIR = "runtime_refs"     # 运行时截图落盘位置（相对工程根 / 当前 Run）
RUNTIME_REF_TYPES = ("generated_video_frame",)


def _temporal_binding(entry):
    # character_id is required to validate a keyframe, never enough to declare one.
    if is_action_ref(entry):
        return False
    if any(entry.get(k) not in (None, "") for k in
           ("shot_id", "instance_id", "instance_kind", "keyframe_order",
            "time_position", "temporal_role", "keyframe_control")):
        return True
    return bool(entry.get("subject_binding") and not (
        entry.get("character_id") and entry.get("role") == "identity_costume"))


def _static_only(entries: list[dict]) -> list[dict]:
    """继承只带静态参考图：运行时参考帧与时间关键帧都不自动传给下一段。

    运行时参考帧只在声明它的段存在，否则未声明的段会被无故串到上一段的
    源 Job 依赖链上。时间关键帧（shot_id / temporal_role / keyframe_control）
    绑定的是某个镜头的时刻，继承成下一段的普通参考会把旧镜头状态当成新人物；
    要复用就在下一段显式重新登记。
    """
    keep: list[dict] = []
    for e in entries:
        if e.get("status") == "pending" and e.get("type") in RUNTIME_REF_TYPES:
            continue
        if is_action_ref(e):
            # 动作分镜参考绑定的是某个具体动作事件/Job；继承成下一段的常驻 Picture 会
            # 把旧动作板当成新镜头的姿态指令，要复用请在下一段显式登记或 add。
            continue
        if _temporal_binding(e):
            continue
        keep.append(dict(e))
    return keep


def _runtime_ref_entries(declared, scenes: list, idx: int, sid: str,
                         input_slot_fn) -> tuple[list[dict], list[str]]:
    """把 per_segment[sid].runtime_refs 展开成"占位参考项"。

    设计阶段只声明槽位和来源，图片还不存在：file 是运行期将生成的约定路径，
    status=pending。构建器只验证槽位/依赖声明是否合法，不要求文件存在——
    静态参考图缺文件仍然照常报错。Runner 按这里的声明在运行时截图注入。
    """
    errs: list[str] = []
    out: list[dict] = []
    raw = declared.get("runtime_refs") if isinstance(declared, dict) else None
    if not raw:
        return out, errs
    if not isinstance(raw, list):
        return out, [f"段 {sid}: runtime_refs 必须是数组"]
    order = [str(s.get("id")) for s in scenes]
    for n, spec in enumerate(raw):
        if not isinstance(spec, dict):
            errs.append(f"段 {sid}: runtime_refs[{n}] 必须是对象")
            continue
        src = str(spec.get("source_job") or "")
        if src not in order or order.index(src) >= idx:
            errs.append(f"段 {sid}: runtime_refs[{n}].source_job={src!r} 必须指向更前面的段")
            continue
        typ = str(spec.get("source_type") or "generated_video_frame")
        if typ not in RUNTIME_REF_TYPES:
            errs.append(f"段 {sid}: runtime_refs[{n}].source_type 只能是 "
                        f"{' / '.join(RUNTIME_REF_TYPES)}，收到 {typ!r}")
            continue
        cap = spec.get("capture") if isinstance(spec.get("capture"), dict) else {}
        mode = str(cap.get("mode") or "end")
        if mode not in ("start", "end", "seconds", "timeline_grid"):
            errs.append(f"段 {sid}: runtime_refs[{n}].capture.mode 只能是 start / end / seconds / timeline_grid")
            continue
        at = cap.get("seconds")
        if mode == "seconds":
            duration = scenes[order.index(src)].get("seconds")
            if (isinstance(at, bool) or not isinstance(at, (int, float)) or not math.isfinite(at)
                    or at < 0 or isinstance(duration, bool) or not isinstance(duration, (int, float))
                    or not math.isfinite(duration) or at >= duration):
                errs.append(f"段 {sid}: runtime_refs[{n}].capture.seconds 必须在源 Job 时间范围 [0,{duration})")
                continue
        points = cap.get("points")
        if mode == "timeline_grid":
            duration = scenes[order.index(src)].get("seconds")
            if (not isinstance(points, list) or not 1 <= len(points) <= 9
                    or any(isinstance(v, bool) or not isinstance(v, (int, float))
                           or not math.isfinite(v) or v < 0 for v in points)
                    or any(b <= a for a, b in zip(points, points[1:]))
                    or not isinstance(duration, (int, float)) or not math.isfinite(duration)
                    or any(v >= duration for v in points)):
                errs.append(f"段 {sid}: timeline_grid 需要1–9个严格升序的源 Job 本地秒数，范围 [0,{duration})")
                continue
            if "seconds" in cap or spec.get("pin_start") or spec.get("inherit_camera"):
                errs.append(f"段 {sid}: timeline_grid 只能普通软参考，禁止 pin_start、继承机位或混用 seconds")
                continue
            if any(e["capture"]["mode"] == "timeline_grid" for e in out):
                errs.append(f"段 {sid}: 每个目标段最多一张时间轴参考拼图（最多9格）")
                continue
        elif points is not None:
            errs.append(f"段 {sid}: capture.points 仅用于 timeline_grid")
            continue
        explicit_label = str(spec.get("picture_label") or "").strip()
        label = explicit_label or f"<Picture runtime_{src}_{n + 1}>"
        if spec.get("pin_start") and (mode != "end" or spec.get("required", True) is not True
                                      or spec.get("inherit_camera") is not True):
            errs.append(f"段 {sid}: pin_start 要求必需的上一段末帧并明确继承机位")
            continue
        out.append({
            "asset_id": str(spec.get("slot") or f"runtime_{src}_{n + 1}"),
            "file": f"{RUNTIME_REF_DIR}/{sid}_{src}_{n + 1}.png",
            "source": f"runtime:{src}",
            "role": "runtime_frame",
            "picture_label": label,
            "_declared_picture_label": explicit_label,   # 仅校验导演显式写出的标签
            "type": typ,
            "status": "pending",
            "source_job": src,
            "capture": {"mode": mode, **({"seconds": at} if mode == "seconds" else {}),
                        **({"points": points} if mode == "timeline_grid" else {})},
            "authority": list(spec.get("authority") or []),
            "inherit_camera": bool(spec.get("inherit_camera", False)),
            "required": bool(spec.get("required", True)),
            "pin_start": bool(spec.get("pin_start", False)),
            "_runtime_input_slot": input_slot_fn(len(out)),
        })
    capture_count = sum(len(e["capture"]["points"]) if e["capture"]["mode"] == "timeline_grid"
                        else 1 for e in out)
    if capture_count > 9:
        errs.append(f"段 {sid}: 运行时截图总数 {capture_count} 超过9；缩减为有意义的时间点")
    return out, errs


def _keyframe_index(entries: list[dict], sid: str) -> tuple[list[dict], list[str]]:
    """Validate temporal keyframes and summarise them as same-person groups.

    A keyframe count never creates a character. Entries that declare any
    keyframe field must declare the full binding; multiple primary instances of
    one character in one shot are an error unless a non-primary instance_kind
    (reflection/screen/photo/...) explains the second visible instance.
    """
    errs: list[str] = []
    marked = [e for e in entries if _temporal_binding(e)]
    if not marked:
        return [], errs

    for e in marked:
        aid = e.get("asset_id") or e.get("picture_label")
        missing = [k for k in KEYFRAME_FIELDS if e.get(k) in (None, "")]
        if missing:
            errs.append(f"段 {sid}: 关键帧 {aid} 缺少 {', '.join(missing)}；"
                        "关键帧必须同时绑定 shot/character/instance/subject/order/time/role")
            continue
        order = e.get("keyframe_order")
        if isinstance(order, bool) or not isinstance(order, int) or order < 1:
            errs.append(f"段 {sid}: 关键帧 {aid} 的 keyframe_order 必须是 >=1 的整数")
        pos = e.get("time_position")
        if isinstance(pos, bool) or not isinstance(pos, (int, float)) or not 0 <= pos <= 1:
            errs.append(f"段 {sid}: 关键帧 {aid} 的 time_position 必须在 0..1")
        if e.get("temporal_role") not in KEYFRAME_TEMPORAL_ROLES:
            errs.append(f"段 {sid}: 关键帧 {aid} 的 temporal_role 非法")
        if e.get("temporal_role") == "opening_keyframe":
            if order != 1:
                errs.append(f"段 {sid}: 开场关键帧 {aid} 必须是 keyframe_order=1")
            if pos != 0:
                errs.append(f"段 {sid}: 开场关键帧 {aid} 的 time_position 必须是 0")
        if e.get("keyframe_control") not in KEYFRAME_CONTROLS:
            errs.append(f"段 {sid}: 关键帧 {aid} 的 keyframe_control 只能是 "
                        f"{' / '.join(KEYFRAME_CONTROLS)}")
        if e.get("instance_kind") and e.get("instance_kind") not in INSTANCE_KINDS:
            errs.append(f"段 {sid}: 关键帧 {aid} 的 instance_kind 非法")

    groups: dict[tuple[str, str], list[dict]] = {}
    for e in marked:
        if any(e.get(k) in (None, "") for k in KEYFRAME_FIELDS):
            continue
        groups.setdefault((str(e["shot_id"]), str(e["character_id"])), []).append(e)

    summary: list[dict] = []
    for (shot_id, cid), items in groups.items():
        subjects = {str(x.get("subject_binding")) for x in items}
        if len(subjects) > 1:
            errs.append(f"段 {sid}: 镜头 {shot_id} 的角色 {cid} 被绑定到多个 Subject "
                        f"{sorted(subjects)}；同一角色同一镜头必须复用同一个 Subject")
        orders = [x.get("keyframe_order") for x in items]
        if len(orders) != len(set(orders)):
            errs.append(f"段 {sid}: 镜头 {shot_id} 的角色 {cid} 的 keyframe_order 重复")
        times = [round(float(x.get("time_position")), 6) for x in items]
        if len(times) != len(set(times)):
            errs.append(f"段 {sid}: 镜头 {shot_id} 的角色 {cid} 的 time_position 重复")
        controls = {x.get("keyframe_control") or "reference_images" for x in items}
        if len(controls) > 1:
            errs.append(f"段 {sid}: 镜头 {shot_id} 的角色 {cid} 混用了多种 keyframe_control "
                        f"{sorted(controls)}；同一组关键帧只能声明一种真实输入机制")

        by_instance: dict[str, list[dict]] = {}
        for x in items:
            by_instance.setdefault(str(x["instance_id"]), []).append(x)
        kinds = {inst: {str(x.get("instance_kind") or "primary") for x in xs}
                 for inst, xs in by_instance.items()}
        for inst, ks in kinds.items():
            if len(ks) > 1:
                errs.append(f"段 {sid}: 镜头 {shot_id} 的实例 {inst} 声明了多个 instance_kind "
                            f"{sorted(ks)}")
        primaries = [inst for inst, ks in kinds.items() if "primary" in ks]
        if len(primaries) > 1:
            errs.append(f"段 {sid}: 镜头 {shot_id} 的角色 {cid} 有多个 primary 可见实例 "
                        f"{sorted(primaries)}；单人镜头只能有一个真实身体，"
                        "分身/镜像/屏幕/照片必须写非 primary 的 instance_kind")
        if len(by_instance) > 1 and any(
                not x.get("instance_kind") for xs in by_instance.values() for x in xs):
            errs.append(f"段 {sid}: 镜头 {shot_id} 的角色 {cid} 出现多个实例，"
                        "但并非每个关键帧都声明 instance_kind")

        ordered = sorted(items, key=lambda x: (x.get("keyframe_order") or 0,
                                               x.get("time_position") or 0))
        summary.append({
            "shot_id": shot_id,
            "character_id": cid,
            "subject_binding": ordered[0].get("subject_binding"),
            "instance_ids": sorted(by_instance),
            "instance_kinds": {k: sorted(v)[0] for k, v in kinds.items()},
            "primary_instance": primaries[0] if primaries else None,
            "control": sorted(controls)[0] if len(controls) == 1 else None,
            "keyframes": [{
                "asset_id": x.get("asset_id"),
                "picture_label": x.get("picture_label"),
                "keyframe_order": x.get("keyframe_order"),
                "time_position": x.get("time_position"),
                "temporal_role": x.get("temporal_role"),
                "instance_id": x.get("instance_id"),
            } for x in ordered],
        })
    return summary, errs


def resolve_reference_plan(doc: dict | None, scenes: list, engine_name: str,
                           wf_graph: dict, root: Path, *, preview=False,
                           asset_mod=None) -> tuple[dict, list[str]]:
    """把 reference-map 的段级继承展开成每段的最终参考清单。

    默认规则（定稿）：未在 per_segment 声明的段，自动继承上一段的清单；
    inherit_from=null 解除继承，字符串则指定来源段；add/remove 在结果上调整。
    继承的是配置与图片，不读任何视频，也不产生段间 Job 依赖。
    """
    errs: list[str] = []
    labels = _map_assets(doc or {})
    visible = (doc or {}).get("_drama_visible", {})
    drama_scope = (doc or {}).get("_drama_scope", {})
    scene_views = (doc or {}).get("_drama_scene_views", {})
    matched_labels = set()
    per_seg = ((doc or {}).get("per_segment") or {})
    order = [str(s.get("id")) for s in scenes]
    for i, jobs in (doc or {}).get("_drama_reference_jobs", {}).items():
        asset = doc["assets"][i]
        original = asset.get("scope")
        if asset.get("effective_scope") or not original or any(
                _scope_hits_value(original, sid, n) or original in drama_scope.get(sid, ())
                for n, sid in enumerate(order, 1)):
            continue
        for label, entry in labels.items():
            if entry is asset:
                labels[label] = dict(asset, effective_scope=jobs)
    slot_limit = tela_image_slots(wf_graph) if engine_name == "tela" and wf_graph else 0
    plan, prev_entries, chain_of = {}, [], {}
    keyframe_groups: dict[str, list[dict]] = {}
    frame_conditions: dict[str, list[dict]] = {}

    for idx, sc in enumerate(scenes):
        sid = str(sc.get("id"))
        declared = _per_segment_declared(per_seg, sid, idx, errs)
        if isinstance(declared, dict) and "inherit_from" in declared:
            src = declared.get("inherit_from")
            if src is None:
                base, chain = [], []
            else:
                src = str(src)
                if src not in order:
                    errs.append(f"段 {sid}: per_segment.inherit_from 指向不存在的段 {src}")
                    base, chain = [], []
                elif order.index(src) >= idx:
                    errs.append(f"段 {sid}: per_segment.inherit_from={src} 必须来自更前面的段")
                    base, chain = [], []
                else:
                    base = _static_only(plan[src])
                    chain = chain_of[src] + [src]
        elif idx == 0:
            base, chain = [], []
        else:
            base = _static_only(prev_entries)            # 默认自动继承上一段（只带静态图）
            chain = chain_of.get(order[idx - 1], []) + [order[idx - 1]] if base else []

        def allowed(entry):
            cid = entry.get("character_id")
            # 身份职责族：role 或 roles[] 任一以 identity 开头即视为身份权威。
            # 只认 identity_costume 会让自造拼写（如 "identity"）或多职责数组
            # （identity 不在首位）绕过画内可见性过滤，把场外角色图级联进每个 Job。
            declared = [str(entry.get("role") or "")] + [str(r) for r in (entry.get("roles") or [])]
            is_identity = any(r.startswith("identity") for r in declared)
            return not (sid in visible and cid and is_identity
                        and not entry.get("keyframe_control") and cid not in visible[sid])
        def in_scope(asset):
            scope = asset.get("effective_scope") or asset.get("scope")
            if _scope_hits_value(scope, sid, idx + 1):
                return True
            values = scope if isinstance(scope, list) else [scope]
            return any(v in drama_scope.get(sid, ()) for v in values)

        # 场景视角过滤：Shot/Job.scene_views 显式声明的视角决定本 Job 拿哪张场景参考；
        # 未声明时不默认注入 master 环境图（非 drama 未走 scoped 时保持原行为）。
        has_view_scope = isinstance(scene_views, dict) and sid in scene_views
        allowed_views = set(scene_views.get(sid) or []) if has_view_scope else set()
        def view_ok(entry):
            role = entry.get("view_role")
            if not role or not has_view_scope:
                return True
            token = f"supplement:{entry.get('view_id') or ''}" if role == "supplement" else str(role)
            return token in allowed_views

        base = [e for e in base if allowed(e) and view_ok(e) and not (
            drama_scope and labels.get(e["asset_id"], {}).get("effective_scope")
            and not in_scope(labels[e["asset_id"]]))]
        # 项目基线：scope 命中全片/本段的素材，接在继承结果之后，不重复注入。
        # 有 crop 的素材还没物化，file 仍是原图路径——这时只按素材标识去重，
        # 否则同一原图的两个区域会被当成同一张图合并掉。
        have_ids = {e["asset_id"] for e in base}
        have_files = {e["file"] for e in base}
        baseline = []
        # 按标签编号遍历而非 assets 声明序：Picture 编号必须只取决于标签本身，
        # 否则同一份 reference-map 打乱 assets 数组顺序会让每个 Job 的 <Picture N>
        # 重排，构建不可复现。绑定（图↔角色）本就与顺序无关，这里让编号也无关。
        for lab, a in sorted(labels.items(), key=lambda kv: _label_sort_key(kv[0])):
            # 音轨也登记在 assets 里（<Audio 1>），但它不是图片参考：
            # 注进来会被当成 <Picture N> 去校验图片存在性，报「参考图不存在 xxx.mp3」。
            # 音频走 video_map.audio_input 那条独立通道。
            if str(lab).lower().startswith("<audio"):
                continue
            if not in_scope(a):
                continue
            matched_labels.add(lab)
            e = _entry_from_asset(a, lab)
            if not view_ok(e):
                continue
            if not allowed(e) or not e["file"] or e["asset_id"] in have_ids:
                continue
            if not e.get("crop") and e["file"] in have_files:
                continue
            baseline.append(e)
            have_ids.add(e["asset_id"])
            have_files.add(e["file"])
        entries = base + baseline

        # 同一角色同一维度只能有一个当前权威图；两个都声称时报告并停下，
        # 不按数组顺序或 Picture 编号自动裁决。旧 reference-map 没有这些字段时
        # 不进入此检查，保持兼容。
        claimed: dict[tuple[str, str], str] = {}
        for e in entries:
            cid = e.get("character_id")
            if not cid:
                continue
            for dim in e.get("authority_dimensions") or []:
                key = (str(cid), str(dim))
                prev = claimed.get(key)
                if prev and prev != e["asset_id"]:
                    errs.append(
                        f"段 {sid}: 角色 {cid} 的权威维度 {dim!r} 同时由 {prev} 与 "
                        f"{e['asset_id']} 声称；请删掉一个、缩窄 effective_scope 或写 forbid，"
                        "不要按顺序自动选一个")
                else:
                    claimed[key] = e["asset_id"]

        # 运行时参考帧占位：与静态图一起排 Picture 编号 / 输入槽，但不要求图片现在存在。
        # 依赖只落在显式声明的段上：其它段照旧独立，不串成一条长链。
        runtime_entries, rt_errs = _runtime_ref_entries(
            declared, scenes, idx, sid,
            lambda i: (f"ref_image_{i}" if engine_name == "tela" else
                       _comfy_slot_label((sc.get("video_map") or
                                          (doc or {}).get("_video_map") or {}), i)))
        errs.extend(rt_errs)
        entries = entries + runtime_entries

        if isinstance(declared, dict):
            for lab in declared.get("add") or []:
                a, key = _label_lookup(labels, lab, sid, "per_segment.add", errs)
                if a is None:
                    continue
                matched_labels.add(key)
                e = _entry_from_asset(a, key)
                if e["asset_id"] not in {x["asset_id"] for x in entries}:
                    entries.append(e)
            for lab in declared.get("remove") or []:
                a, key = _label_lookup(labels, lab, sid, "per_segment.remove", errs)
                if a is None:
                    continue
                entries = [x for x in entries if x["asset_id"] != key]

        for entry in entries:
            if not allowed(entry):
                errs.append(f"{sid}: E_DRAMA_OFFSCREEN explicit identity {entry['character_id']} outside visibility")
        # 裁剪物化：同一原图的两个区域 → 两个不同副本文件，因此不会被下面的文件去重合并
        for e in entries:
            if not e.get("crop"):
                continue
            cur = Path(e.get("file") or "")
            if e.get("file_sha256") and (cur if cur.is_absolute() else root / cur).is_file():
                continue                                   # 继承来的副本还在，直接用
            if preview and e.get("_preview_crop"):
                continue
            why = _materialize_crop(e, root, preview=preview)
            if why:
                errs.append(why)

        # 去重（同一最终文件只注入一次），保序；原生开场首帧优先保留，
        # 否则同文件的全片身份图会先占位，把 first_frame 条件吞掉。
        entries.sort(key=lambda e: 0 if (
            str(e.get("temporal_role") or "") == "opening_keyframe"
            and str(e.get("keyframe_control") or "") == "native_keyframe") else 1)
        seen, uniq = set(), []
        for e in entries:
            if not e["file"] or e["file"] in seen:
                continue
            seen.add(e["file"])
            uniq.append(e)

        # 原生开场关键帧是 first_frame 条件，不占普通 Picture 槽，也不进 ref_files。
        # 先对全集跑一次关键帧校验（开场必须是 order=1/position=0），再拆出槽位清单。
        _, opening_errs = _keyframe_index(uniq, sid)
        errs.extend(opening_errs)
        errs.extend(_action_ref_errors(uniq, sid))
        opening_frames = [e for e in uniq
                          if str(e.get("temporal_role") or "") == "opening_keyframe"
                          and str(e.get("keyframe_control") or "") == "native_keyframe"]
        slot_entries = [e for e in uniq if id(e) not in {id(x) for x in opening_frames}]
        # 0.6.1 起 Tela 首尾帧可与普通参考图组合（官方 i2v.md）：开场/首尾帧只进帧条件槽，
        # 其余参考图照常占 Picture 槽；碰撞（pins 帧号 0 或 frames-1）由 runner 预检拦截。
        for e in opening_frames:
            e["picture_label"] = "first_frame"
            e["input_slot"] = "first_frame"
        frame_conditions[sid] = opening_frames

        # 槽位与标签重排：Picture 编号必须与真实输入顺序一致
        for i, e in enumerate(slot_entries):
            e["picture_label"] = f"<Picture {i + 1}>"
            if engine_name == "tela":
                e["input_slot"] = f"ref_image_{i}"
            else:
                e["input_slot"] = _comfy_slot_label((sc.get("video_map") or
                                                     (doc or {}).get("_video_map") or {}), i)
            origin = "project" if e in baseline else None
            if origin is None:
                for src_sid in reversed(chain):
                    if any(x["file"] == e["file"] for x in plan.get(src_sid, [])):
                        origin = src_sid
                        break
            e["inherited_from"] = origin
            e.pop("_runtime_input_slot", None)   # 内部临时字段，不写进参考清单
            declared = e.pop("_declared_picture_label", None)
            if declared and e.get("status") == "pending" and declared != e["picture_label"]:
                errs.append(f"段 {sid}: runtime_refs 声明的 {declared} 与实际槽位顺序 "
                            f"{e['picture_label']} 不符——<Picture N> 必须按真实输入顺序编号，"
                            f"请改声明或调整该段静态参考图数量")

        if slot_limit and len(slot_entries) > slot_limit:
            errs.append(f"段 {sid}: 最终参考图 {len(slot_entries)} 张，超过当前模板的 {slot_limit} 个参考槽"
                        "——多出的图会被引擎静默丢弃。先做合法适配：ComfyUI 用 "
                        "tools/expand_workflow_image_slots.py 扩槽（节点上限 9）并登记派生工作流，"
                        "Tela 用 set_inputs 加槽或换槽数更多的模板；仍不够时在导演设计层合并静态参考。"
                        "不得为迁就槽位删掉承接上一段的输入")
        kf_groups, kf_errs = _keyframe_index(slot_entries, sid)
        errs.extend(kf_errs)
        keyframe_groups[sid] = kf_groups
        plan[sid] = slot_entries
        chain_of[sid] = chain
        prev_entries = slot_entries

    if drama_scope:
        for label, asset in labels.items():
            if label in matched_labels or not label.lower().startswith("<picture"):
                continue
            scope = asset.get("effective_scope") or asset.get("scope")
            if scope:
                errs.append(f"E_REFERENCE_SCOPE task/reference-map.json {label} ({asset.get('asset_id')}): "
                            f"{scope!r} 未命中任何 Job。请填写 effective_scope（Job ID 列表、scene:场景ID、"
                            f"shot:镜头ID）或 per_segment.<Job>.add。当前 Job: {order}")
    # 同一镜头跨段的同一角色仍须保持同一个 Subject；关键帧不能被下一段当成新人物。
    seen_shot_subject: dict[tuple[str, str], str] = {}
    for sid, groups in keyframe_groups.items():
        for g in groups:
            key = (g["shot_id"], g["character_id"])
            prev = seen_shot_subject.get(key)
            if prev and prev != g["subject_binding"]:
                errs.append(f"段 {sid}: 镜头 {g['shot_id']} 的角色 {g['character_id']} "
                            f"跨段 Subject 从 {prev} 变成 {g['subject_binding']}；"
                            "同一连续镜头必须复用同一 Subject")
            else:
                seen_shot_subject[key] = g["subject_binding"]

    # 存在性检查：继承过来的静态图要真实存在，缺图就地报出，不留给 Runner 才发现。
    # runtime_generated_frame 是构建期预留的空槽：图片要等源 Job 跑完才截图生成，
    # 此处只校验声明（来源段/槽位/capture），不要求文件存在——静态图缺文件仍然报错。
    for sid, entries in plan.items():
        for e in entries + (frame_conditions.get(sid) or []):
            if e.get("status") == "pending" and e.get("type") in RUNTIME_REF_TYPES:
                if sid in visible and (root / e["file"]).exists():
                    errs.append(f"{sid}: E_DRAMA_PENDING_FILE {e['file']} 是逻辑槽，禁止放置占位文件")
                continue
            if preview and e.get("_preview_crop"):
                continue
            p = Path(e["file"])
            if not p.is_absolute():
                p = root / p
            if not p.is_file():
                errs.append(f"段 {sid}: 参考图不存在 {e['file']}（素材 {e['asset_id']}）")
                continue
            if asset_mod is not None:
                canon = asset_mod.canonicalize_path(root, e["file"], must_exist=False)
                if canon.get("exists") and canon.get("canonical"):
                    e["file"] = str(canon["canonical"])
                    p = Path(e["file"])
                    if not p.is_absolute():
                        p = root / p
            if (is_action_ref(e) or "camera_composition" in [e.get("role"), *(e.get("roles") or [])]) and not e.get("file_sha256"):
                # 动作分镜参考必须能核验真实图片内容（与批准的分镜宫格哈希对照）
                e["file_sha256"] = _sha256_file(p)
    return {"slots": plan, "chains": chain_of, "slot_limit": slot_limit,
            "keyframe_groups": keyframe_groups, "frame_conditions": frame_conditions}, errs


def _job_take_mode(cfg: dict, sid: str, default: str,
                   default_source: str = "default") -> tuple[str, str]:
    """本段的一镜到底模式与来源：段覆盖 > 工程默认 > 缺省 normal。

    来源由「配置里到底有没有写」决定，不由值是否等于 normal 反推：
    工程显式写 normal 也要记成 project。
    """
    ov = ((cfg.get("scenes") or {}).get("overrides") or {}).get(sid)
    raw = ov.get("shot_execution") if isinstance(ov, dict) else None
    if isinstance(raw, str) and raw.strip():
        return raw.strip().lower(), "job"
    if isinstance(raw, dict) and raw.get("mode"):
        return str(raw["mode"]).strip().lower(), "job"
    return default, default_source


def _reject_take_outside_overrides(cfg: dict) -> None:
    """一镜到底是逐 Job 的设计决定：写在 defaults / derive / when 里没有段级语义。"""
    sc = cfg.get("scenes") or {}
    for where in ("defaults", "derive"):
        if isinstance(sc.get(where), dict) and "shot_execution" in sc[where]:
            raise BuildError(f"shot_execution 不能写在 scenes.{where}：一镜到底按 Job 决定，"
                             f"请写到 scenes.overrides.<段 id>.shot_execution")
    for i, rule in enumerate(sc.get("when") or []):
        if isinstance(rule, dict) and "shot_execution" in (rule.get("set") or {}):
            raise BuildError(f"shot_execution 不能写在 scenes.when[{i}].set：一镜到底按 Job 决定，"
                             f"请写到 scenes.overrides.<段 id>.shot_execution")


def _native_keyframe_evidence_errors(doc: dict | None, project: dict,
                                     job_caps: dict | None = None) -> list[str]:
    """native_keyframe 是能力声明，不是提示词开关。

    只有当前引擎的真实输入槽/模板被 continuity_capability 判定为原生时间码关键帧，
    才允许 reference-map 里写 native_keyframe。否则构建失败，避免只改提示词
    就宣称 hard temporal control。
    """
    if not doc:
        return []
    caps = ((project.get("continuity_capabilities") or {}).get("capabilities") or {})
    cap = caps.get("image_keyframe") or {}
    provider = str(cap.get("provider") or "").lower()
    native_markers = ("native", "timecode", "timecoded", "temporal_keyframe",
                      "temporal keyframe")
    native_ok = bool(cap.get("available")) and bool(cap.get("allowed")) and \
        any(m in provider for m in native_markers)
    first_frame_ok = bool(cap.get("available")) and bool(cap.get("allowed")) and \
        ("first_frame" in provider or "first frame" in provider)
    errors = []
    for asset in doc.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        if str(asset.get("keyframe_control") or "") != "native_keyframe":
            continue
        label = asset.get("label") or asset.get("source") or "<unknown>"
        if str(asset.get("temporal_role") or "") == "opening_keyframe":
            ok, evidence = first_frame_ok, provider
            if job_caps:
                scope = asset.get("effective_scope") or asset.get("scope")
                hits = [sc["id"] for i, sc in enumerate(project["scenes"], 1)
                        if _scope_hits_value(scope, sc["id"], i)]
                if len(hits) != 1:
                    errors.append(f"{label}: 开场关键帧作用域不唯一 {hits}")
                    continue
                if hits[0] in job_caps:
                    actual = job_caps[hits[0]]
                    evidence = str(actual.get("provider") or "").lower()
                    ok = actual.get("available") and actual.get("allowed") and (
                        "first_frame" in evidence or "first frame" in evidence)
            if not ok:
                errors.append(
                    f"{label} 是开场关键帧并声明 native_keyframe，但当前引擎的真实能力是 "
                    f"{evidence or '未检测到首帧输入'}；没有 first_frame 条件槽，"
                    "不能把它写成硬首帧。请改 reference_images，或换到真正接住 "
                    "first_frame 的 FL2VA / I2VA / L2VA 路线。")
            continue
        if not native_ok:
            errors.append(
                f"{label} 声明 keyframe_control=native_keyframe，但当前引擎的真实能力是 "
                f"{provider or '未检测到关键帧输入'}；没有原生时间码关键帧输入槽，"
                "不能把它写成 hard temporal control。请改 reference_images，"
                "或换到已验证支持原生时间码关键帧的引擎/工作流。")
    return errors


def apply_opening_first_frames(project: dict, root: Path) -> list[str]:
    """把 reference-map 的开场英雄关键帧自动接成开场 Job 的真实首帧。

    这不是「登记了就自动变成首帧」的隐式魔法，而是确定性接线：
    - 只有 temporal_role=opening_keyframe 且 keyframe_control=native_keyframe 的资产；
    - 它必须在 effective_scope 中精确绑定一个 Job；写 all/全片直接失败；
    - 目标 Job 的模式必须真有 first_frame 槽（Tela: i2va/fl2va）；
    - 同一文件不再重复塞进普通 ref_files，避免首帧 + 参考图同用；
    - generation_strategy.keyframes.first 同步补齐 source/owner，避免两处说法不一致。
    软参考（reference_images）不进入这里，仍按普通 Picture 走。
    """
    doc = load_reference_map(root)
    if not doc:
        return []
    scenes = [sc for sc in (project.get("scenes") or []) if isinstance(sc, dict)]
    by_id = {str(sc.get("id")): sc for sc in scenes}
    index_of = {str(sc.get("id")): i + 1 for i, sc in enumerate(scenes)}
    chosen: dict[str, dict] = {}
    errors: list[str] = []
    notes: list[str] = []
    for asset in doc.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        is_opening = (str(asset.get("role") or "") == "opening_hero_keyframe"
                      or str(asset.get("temporal_role") or "") == "opening_keyframe")
        if not is_opening:
            continue
        label = asset.get("label") or asset.get("source") or "<unknown>"
        control = str(asset.get("keyframe_control") or "reference_images")
        if control not in ("native_keyframe", "reference_images"):
            errors.append(f"{label}: 开场英雄关键帧只能写 native_keyframe 或 reference_images，"
                          f"实际 {control!r}")
            continue
        scope = asset.get("effective_scope") or asset.get("scope")
        scope_bits = list(scope) if isinstance(scope, (list, tuple, set)) else [scope]
        if any(str(x or "").strip() in ALL_SCOPE for x in scope_bits):
            errors.append(f"{label}: 开场姿态/构图权不能写 all/全片——"
                          "身份/外观可以 all，开场特写必须绑定具体 Job（如 job:S01）")
            continue
        hits = [sid for sid in by_id
                if _scope_hits_value(scope, sid, index_of[sid])]
        if len(hits) != 1:
            errors.append(f"{label}: 开场英雄关键帧必须精确绑定一个 Job，"
                          f"实际命中 {hits or '无'}；写 job:S01 或 S01")
            continue
        sid = hits[0]
        if sid in chosen:
            errors.append(f"{label}: 段 {sid} 已有开场英雄关键帧 "
                          f"{chosen[sid].get('label')}，不能一张开场图接两个首帧")
            continue
        chosen[sid] = asset
        if control != "native_keyframe":
            continue
        sc = by_id[sid]
        file = str(asset.get("source") or "")
        if not file:
            errors.append(f"{label}: 原生开场关键帧缺 source 文件")
            continue
        if str(project.get("engine") or "").lower() == "tela":
            mode = tela_mode_of(project, sc)
            if mode not in ("i2va", "fl2va"):
                errors.append(
                    f"{label}: Tela 模式 {mode} 没有 first_frame 槽，不能把开场图当硬首帧；"
                    "请把该 Job 改成 i2va/fl2va，或把 keyframe_control 改为 reference_images")
                continue
        current = str(sc.get("first_frame") or "")
        if current and os.path.normcase(os.path.normpath(current)) != \
                os.path.normcase(os.path.normpath(file)):
            errors.append(f"{label}: 段 {sid} 已声明 first_frame={current}，"
                          f"与开场图 {file} 冲突；只能保留一个首帧权威")
            continue
        sc["first_frame"] = file
        gs = sc.get("generation_strategy")
        gs = dict(gs) if isinstance(gs, dict) else {}
        kf = gs.get("keyframes")
        kf = dict(kf) if isinstance(kf, dict) else {}
        first = kf.get("first")
        first = dict(first) if isinstance(first, dict) else {}
        old_asset = str(first.get("asset_id") or "")
        if old_asset and old_asset != str(asset.get("label") or asset.get("asset_id") or ""):
            errors.append(f"{label}: 段 {sid} 的 generation_strategy.keyframes.first "
                          f"已指向 {old_asset}，与开场图冲突")
            continue
        first.update({"source": "asset",
                      "asset_id": str(asset.get("label") or asset.get("asset_id") or label),
                      "owner": str(asset.get("character_id") or asset.get("owner") or "opening_hero_keyframe")})
        kf["first"] = first
        gs["keyframes"] = kf
        sc["generation_strategy"] = gs
        # 开场图同时是普通参考之一时只保留 first_frame 条件，从 ref_files 移除以免重复送一遍；
        # 其余参考图照常送（0.6.1 起可与首帧同用）。
        before = list(sc.get("ref_files") or [])
        sc["ref_files"] = [x for x in before
                           if os.path.normcase(os.path.normpath(str(x))) !=
                           os.path.normcase(os.path.normpath(file))]
        if len(sc["ref_files"]) != len(before):
            notes.append(f"段 {sid}: 开场图 {file} 已作为原生首帧，移出普通参考列表")
        notes.append(f"段 {sid}: 开场英雄关键帧已自动接成 first_frame（{file}）")
    if errors:
        raise BuildError("开场英雄关键帧接线失败：\n" + "\n".join(f"  - {e}" for e in errors))
    return notes


def _tela_frames_for(seconds, fps: float) -> int:
    """与 Runner 的 seconds_to_frames_17k5 完全一致：17 帧网格 + 5。"""
    n = max(5, int(round(float(seconds or 0) * float(fps or 24))))
    return max(5, round((n - 5) / 17) * 17 + 5)


def _tela_native_pins(sc: dict, entries: list[dict], project: dict) -> str:
    """把 native_keyframe 的 time_position 编译成 Tela `--pins` 帧号串。

    Tela 的 pins 是「每张 --ref 图一个帧号」：有真实帧号的参考图被钉成
    时间码关键帧，其余写 none 当普通角色/场景参考。Ref2VA 与 FL2VA/I2VA/L2VA
    四个模板都带 ref_image_* 与 pins 槽，都可生成；帧条件（硬首/尾帧）不占
    Picture 槽，也不写进 pins 串（opening_keyframe 在此跳过）。
    """
    if tela_mode_of(project, sc) not in ("ref2va", "fl2va", "i2va", "l2va"):
        return ""
    by_asset: dict[str, dict] = {}
    by_file: dict[str, dict] = {}
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        if e.get("pin_start"):
            e = {**e, "time_position": 0.0}
        elif str(e.get("keyframe_control") or "") != "native_keyframe":
            continue
        if str(e.get("temporal_role") or "") == "opening_keyframe":
            continue
        if e.get("asset_id"):
            by_asset[str(e["asset_id"])] = e
        if e.get("file"):
            by_file[os.path.normcase(os.path.normpath(str(e["file"])))] = e

    ordered: list[dict | None] = []
    for aid in sc.get("ref_assets") or []:
        ordered.append(by_asset.get(str(aid)))
    for f in sc.get("ref_files") or []:
        ordered.append(by_file.get(os.path.normcase(os.path.normpath(str(f)))))
    if not any(e is not None for e in ordered):
        return ""

    fps = (project.get("defaults") or {}).get("fps") \
        or (project.get("output") or {}).get("fps") or 24
    frames = _tela_frames_for(sc.get("seconds"), fps)
    pins: list[str] = []
    for e in ordered:
        pos = e.get("time_position") if isinstance(e, dict) else None
        if isinstance(pos, bool) or not isinstance(pos, (int, float)):
            pins.append("none")
            continue
        idx = int(round(max(0.0, min(1.0, float(pos))) * (frames - 1)))
        pins.append(str(idx))
    return ",".join(pins) if any(p != "none" for p in pins) else ""


def apply_reference_resolution(cfg: dict, project: dict, root: Path, engine_name: str,
                               wf_graph: dict, writes: dict, graphs=None) -> list[str]:
    """构建期：展开段级参考继承 → 写 reference-resolution.json；保留 AI 正文不变。"""
    notes: list[str] = []
    assist = cfg.get("reference_assist") or {}
    assist_on = bool(isinstance(assist, dict) and assist.get("enabled"))
    se = cfg.get("shot_execution") if isinstance(cfg.get("shot_execution"), dict) else {}
    se_explicit = bool(str(se.get("mode") or "").strip())
    default_mode = str(se.get("mode") or "normal").strip().lower()
    default_source = "project" if se_explicit else "default"

    if default_mode not in ("normal", "single_take"):
        raise BuildError(f"shot_execution.mode 只能是 normal / single_take，实际 {default_mode!r}")
    _reject_take_outside_overrides(cfg)
    # Tela 也能做不中断长镜头：一个 Job 单次生成（≤27.1 s）或 windowed_long_video。
    # 这里不再把 single_take 判成 ComfyUI 专属；真正的执行策略在窗口规划里校验。

    scenes = project.get("scenes") or []
    take_of: dict[str, tuple[str, str]] = {}
    for sc in scenes:
        sid = str(sc.get("id"))
        mode, src = _job_take_mode(cfg, sid, default_mode, default_source)
        if mode not in ("normal", "single_take"):
            raise BuildError(f"段 {sid}: shot_execution.mode 只能是 normal / single_take，实际 {mode!r}")
        take_of[sid] = (mode, src)

    orphans = sorted(k for k in (((cfg.get("scenes") or {}).get("overrides") or {}))
                     if k not in take_of)
    if orphans:
        notes.append("段级覆盖指向不存在的段，已忽略：" + ", ".join(orphans[:8])
                     + ("…" if len(orphans) > 8 else ""))

    doc = load_reference_map(root)
    seam_module = None
    seam_requirements = {}
    drama_plan = None
    if cfg.get("mode") == "drama":
        seam_module = load_skill_module(cfg, "drama_state")
        binding = load_skill_module(cfg, "drama_binding")
        try:
            if not (root / binding.PLAN).is_file():
                raise ValueError("E_DRAMA_PLAN_MISSING: 缺少 task/drama/drama-plan.json")
            drama_plan = binding.read_plan(root)
            seam_requirements = seam_module.requirements_from_plan(drama_plan)
            if doc is not None:
                doc = binding.scoped(doc, drama_plan)
        except (ValueError, KeyError, OSError, TypeError) as exc:
            raise BuildError(f"短剧持续状态/接缝设计未就绪：{exc}") from exc
    if seam_requirements and doc is None:
        doc = {}
    job_caps = {}
    if engine_name == "comfyui" and graphs is not None:
        for sc in project.get("scenes", []):
            name = sc.get("video_workflow")
            if not sc.get("first_frame") or not name or name == project.get("video_workflow"):
                continue
            graph = graphs.get(name)
            if graph is None:
                graph = read_json(root / name, f"段 {sc['id']} 的工作流")
            contract = load_skill_module(cfg, "continuity_capability").compute_capabilities(
                engine_name, graph=graph, workflow_label=name)
            job_caps[sc["id"]] = contract["capabilities"]["image_keyframe"]
    native_errs = _native_keyframe_evidence_errors(doc, project, job_caps)
    if native_errs:
        raise BuildError("原生关键帧能力声明不成立：\n"
                         + "\n".join(f"  - {e}" for e in native_errs))
    entries_by_seg = {}
    frames_by_seg = {}

    if doc is not None:
        doc = dict(doc)
        doc["_video_map"] = project.get("video_map")
        asset_mod = load_skill_module(cfg, "asset_resolver")
        plan, errs = resolve_reference_plan(doc, scenes, engine_name, wf_graph, root,
                                            asset_mod=asset_mod)
        fail_list("参考继承解析失败：", errs)
        entries_by_seg = plan["slots"]
        frames_by_seg = plan.get("frame_conditions") or {}
        def res_entry(e):
            return {k: v for k, v in {
                "asset_id": e.get("manifest_id") or e["asset_id"],
                "file": e["file"],
                "source": e.get("source") or e["file"],
                "crop": e.get("crop"),
                "source_sha256": e.get("source_sha256"),
                "file_sha256": e.get("file_sha256"),
                "role": e["role"],
                "roles": e.get("roles") or None,
                "controls": e.get("controls") or None,
                "preserve": e.get("preserve") or None,
                "forbid": e.get("forbid") or None,
                "character_id": e.get("character_id"),
                "state_key": e.get("state_key") or None,
                "authority_dimensions": e.get("authority_dimensions") or None,
                "picture_label": e["picture_label"],
                "input_slot": e["input_slot"],
                "inherited_from": e.get("inherited_from"),
                "type": e.get("type"),
                "status": e.get("status"),
                "source_job": e.get("source_job"),
                "capture": e.get("capture"),
                "authority": e.get("authority"),
                "inherit_camera": e.get("inherit_camera"),
                "required": e.get("required"),
                "pin_start": e.get("pin_start"),
                "shot_id": e.get("shot_id"),
                "instance_id": e.get("instance_id"),
                "instance_kind": e.get("instance_kind"),
                "subject_binding": e.get("subject_binding"),
                "keyframe_order": e.get("keyframe_order"),
                "time_position": e.get("time_position"),
                "temporal_role": e.get("temporal_role"),
                "keyframe_control": e.get("keyframe_control"),
                "state_asset_ids": e.get("state_asset_ids") or None,
            }.items() if v is not None}

        def is_pic(e):
            # references 是"参考图解析"，与 project.json 的 ref_files 一一对应；
            # 视频/音频走 video_input / audio_input，列在这里会让 Runner 的
            # 「ref_files 与参考清单一致」预检永远对不上。它们单独记在 media_refs。
            return Path(str(e.get("file") or "")).suffix.lower() not in NON_IMAGE_REF_EXTS

        resolution = {
            "schema": "reference-resolution/v1",
            "engine": engine_name,
            "slot_limit": plan["slot_limit"] or None,
            "reference_assist": {"enabled": assist_on},
            "segments": {
                sid: {
                    "inherit_chain": plan["chains"].get(sid) or [],
                    **({"continuity": seam_requirements[sid]} if sid in seam_requirements else {}),
                    "shot_execution": {
                        "mode": take_of.get(sid, ("normal", "default"))[0],
                        "source": take_of.get(sid, ("normal", "default"))[1],
                        "injected": False,
                    },
                    "references": [res_entry(e) for e in entries if is_pic(e)],
                    "frame_conditions": [res_entry(e) for e in
                                         (frames_by_seg.get(sid) or [])],
                    "media_refs": [res_entry(e) for e in entries if not is_pic(e)],
                    "keyframe_groups": plan.get("keyframe_groups", {}).get(sid) or [],
                }
                for sid, entries in entries_by_seg.items()
            },
        }
        writes[root / REFERENCE_RESOLUTION_FILE] = dumps(resolution)
        project["reference_resolution"] = {"file": REFERENCE_RESOLUTION_FILE,
                                           "engine": engine_name,
                                           "segments": len(entries_by_seg)}
        notes.append(f"参考继承已展开：{len(entries_by_seg)} 段，清单写到 {REFERENCE_RESOLUTION_FILE}")
        for sc in scenes:
            sid = str(sc.get("id"))
            ap = sc.get("action_previsualization")
            if not isinstance(ap, dict):
                continue
            entries = entries_by_seg.get(sid) or []
            need = [m for m in ap.get("moments") or []
                    if isinstance(m, dict)
                    and bool((m.get("delivery") or ap.get("delivery") or {}).get("required_model_input"))]
            if need and not any(is_action_ref(e) for e in entries):
                notes.append(f"段 {sid}: 复杂动作分镜参考尚未绑定（{len(need)} 个动作节点要求 "
                             "action_storyboard 进入模型输入）；把动作分解宫格作为正式资产登记为 "
                             "action_storyboard 参考后做最终 build（check/run 前会阻断缺失）")

    if drama_plan is not None:
        # 窗口化提示词编译后，同一句台词会按窗口重叠区重复出现在多个 || 块里；
        # 对白计数必须针对作者原始单段提示词，不能把合法重叠当成台词重复。
        source_prompts = project.pop("_dialogue_source_prompts", {}) or {}
        validation_scenes = [
            {**sc, "prompt": source_prompts.get(str(sc.get("id")), sc.get("prompt") or "")}
            for sc in scenes
        ]
        fail_list("短剧对白与实际 Job 不一致", binding.build_dialogue_errors(drama_plan, validation_scenes, entries_by_seg))

    for sc in scenes:
        sid = str(sc.get("id"))
        entries = entries_by_seg.get(sid) or []
        take_mode, _src = take_of.get(sid, ("normal", "default"))
        # The original authored H3 body is authoritative. Do not rewrite it.
        if any(mark in str(sc.get("prompt") or "") for mark in (REF_MARK, TAKE_MARK, KEYFRAME_MARK)):
            notes.append(f"段 {sid}: 原始正文包含旧版自动说明标记；请由导演核对并按需改写，不自动修改正文")

        # 继承来的图要真正进入本段的输入列表，Runner 才能上传（不动 ref_assets：那是资产生成）
        # 视频/音频素材也登记在 reference-map 里，但它们走 video_input / audio_input，
        # 塞进 ref_files 会被当成图片槽上传（Tela 直接拒 .mp4）。
        if entries:
            have = list(sc.get("ref_files") or [])
            for e in entries:
                f = str(e.get("file") or "")
                if Path(f).suffix.lower() in NON_IMAGE_REF_EXTS:
                    continue
                if f not in have:
                    have.append(f)
            if have:
                sc["ref_files"] = have

        pin_entries = [e for e in entries if e.get("pin_start")]
        if pin_entries and (engine_name != "tela" or tela_mode_of(project, sc) != "ref2va"):
            raise BuildError(f"段 {sid}: runtime pin_start 只支持实际 Tela Ref2VA 路线")
        if pin_entries and (len(pin_entries) != 1 or sid not in seam_requirements or
                            seam_requirements[sid]["anchor"].get("method") != "native_start"):
            raise BuildError(f"段 {sid}: runtime pin_start 必须唯一并与短剧同镜头 native_start 决策一致")
        if engine_name == "tela":
            pins = _tela_native_pins(sc, entries, project)
            if pins:
                sc["pins"] = pins
                notes.append(f"段 {sid}: native_keyframe 已编译成 Tela pins={pins}")

        soft_runtime = [e for e in entries if e.get("type") in RUNTIME_REF_TYPES and not e.get("pin_start")]
        if soft_runtime and sc.get("pins"):
            ordered = list(sc.get("ref_assets") or []) + list(sc.get("ref_files") or [])
            pin_values = str(sc["pins"]).split(",")
            if len(pin_values) != len(ordered) or any(
                    e["file"] not in ordered or pin_values[ordered.index(e["file"])].strip().lower() != "none" for e in soft_runtime):
                raise BuildError(f"段 {sid}: 普通 runtime_refs 在实际 pins 中必须为 none")
        if any(e["file"] in (sc.get("first_frame"), sc.get("last_frame")) for e in entries if e.get("type") in RUNTIME_REF_TYPES):
            raise BuildError(f"段 {sid}: runtime_refs 不得直接绑定独立原生首尾帧槽")
        if sid in seam_requirements:
            issues = seam_module.binding_errors(seam_requirements[sid], sc, entries,
                                                frames_by_seg.get(sid) or [], engine_name, compiled=True)
            fail_list(f"段 {sid}: 导演连续性需求未绑定真实输入：", issues)
        if (cfg.get("mode")=="drama" and doc and sid in doc.get("_drama_visible", {})
                and (doc.get("assets") or entries)):
            images = [e for e in entries if is_pic(e)]
            ordered = list(sc.get("ref_assets") or []) + list(sc.get("ref_files") or [])
            if ordered != [e["file"] for e in images]:
                raise BuildError(f"{sid}: E_DRAMA_REF_ORDER 逐段输入与解析清单不同，请移除额外覆盖")
            fail_list(f"{sid}: 请按局部槽位重写提示词",binding.picture_errors(sc["prompt"],len(images),images))
        # Real slots, pins, timing and execution strategy are already resolved.
        # The director reads reference-resolution/plan and writes any natural-language constraints.
    return notes


def build_variants(cfg: dict, project: dict, graphs: dict, root: Path, extra_produced=None):
    """试片：只含指定段的工程文件，配合 run_all.py --config <file> 使用。"""
    out = []
    for v in cfg.get("variants") or []:
        name = v.get("name")
        if not name:
            raise BuildError("variants 里的每一项都需要 name")
        only = v.get("only") or []
        ids = [s["id"] for s in project["scenes"]]
        missing = [x for x in only if x not in ids]
        if not only or missing:
            raise BuildError(f"variants[{name}]: only 为空或引用了不存在的段 {missing}")
        vp = dict(project)
        vp["scenes"] = [s for s in project["scenes"] if s["id"] in only]
        # 变体本身就是「只跑这些段」：运行层的段范围要跟着收窄，
        # 否则 Runner 会拿主工程的段 id 去变体里找（找不到）
        rt = dict(vp.get("runtime") or {})
        if rt:
            rt["segments"] = {"from": None, "to": None,
                              "only": [x for x in (rt.get("segments") or {}).get("only") or []
                                       if x in only]}
            vp["runtime"] = rt
        if v.get("merged_file"):
            vp["merged_file"] = v["merged_file"]
        produced = {f"segments/{x['id']}.mp4" for x in project["scenes"]}
        # copy 段会在主流程下面把音频等文件推到位：变体只跑其中几段，同样不能把这些文件
        # 当成缺失。extra_produced 就是主流程算出的 copy 目标集合。
        produced |= set(extra_produced or ())
        inside = {f"segments/{x['id']}.mp4" for x in vp["scenes"]}
        deps = [f"段 {s['id']} 的 video_ref 依赖变体之外的段产物 {s['video_ref']}；"
                f"把它依赖的段也加进 only，或等主工程跑出该段后再跑变体"
                for s in vp["scenes"]
                if s.get("video_ref") and not (root / s["video_ref"]).is_file() and s["video_ref"] not in inside]
        fail_list(f"variants[{name}] 预检失败：",
                  precheck(vp, graphs, root, f"variants[{name}]", produced=produced, cfg=cfg) + deps)
        out.append((root / (v.get("file") or f"project_{name}.json"), vp))
    return out


# ---------------------------------------------------------------- 主流程

def check_workflow_inputs(cfg: dict, root: Path, scenes: list[dict]) -> None:
    """P6 输入消费门禁：声明的输入必须真实被工作流输出链消费。

    三类实锤断链（全部来自真实运行事故，2026-12-06）：
    1. 孤儿 Load 节点——声明的输入不在输出链上（产物用不到，运行时因文件缺失炸段）
    2. 悬空引用——输入指向不存在的节点（摘节点漏摘输入 → 运行时 KeyError）
    3. 映射错位——audio/video/image_input 指向不存在的节点或类型不符
    """
    LOAD = {"LoadImage", "LoadAudio", "VHS_LoadVideo"}
    expect = {"audio_input": "LoadAudio", "video_input": "VHS_LoadVideo",
              "image_input": "LoadImage"}
    OUT = ("SaveVideo", "SaveImage", "VHS_VideoCombine")
    cache: dict = {}

    def load_graph(name: str):
        if name not in cache:
            try:
                cache[name] = read_json(root / name, name)
            except BuildError:
                cache[name] = None
        return cache[name]

    errs: list[str] = []
    audio_mod = load_skill_module(cfg, "audio_binding")
    default_wf = cfg.get("video_workflow") or "workflow.api.json"
    top_vm = cfg.get("video_map") or {}
    plans = [("top", default_wf, top_vm)]
    for sc in scenes:
        plans.append((sc.get("id"), sc.get("video_workflow") or default_wf,
                      audio_mod.merge_video_map(top_vm, sc.get("video_map"))))
    seen_plans = set()
    for sid, wf, vm in plans:
        key = (wf, json.dumps(vm, sort_keys=True))
        if key in seen_plans:
            continue
        seen_plans.add(key)
        g = load_graph(wf)
        if g is None:
            errs.append(f"{sid}: 工作流 {wf} 无法加载")
            continue
        if is_tela_template(g):
            # Tela 模板没有图可走：输入即输出。只查 *_input 映射是否指向 Tela 节点（槽是否存在 precheck 已查）
            for k, m in vm.items():
                if k in expect and isinstance(m, dict) and str(m.get("node")) not in g:
                    errs.append(f"{sid}: {k} 映射节点 {m.get('node')} 不存在于 {wf}")
            continue
        if not any(v.get("class_type") in OUT for v in g.values()):
            continue          # 非 API 图/占位文件不检查
        reach: set = set()
        stack = [k for k, v in g.items() if v.get("class_type") in OUT]
        while stack:
            k = stack.pop()
            if k in reach:
                continue
            reach.add(k)
            for v in (g[k].get("inputs") or {}).values():
                if isinstance(v, list) and len(v) == 2 and str(v[0]) in g:
                    stack.append(str(v[0]))
        for nid, n in g.items():
            for k, v in (n.get("inputs") or {}).items():
                if isinstance(v, list) and len(v) == 2 and str(v[0]) not in g:
                    errs.append(f"{wf}: {nid}.{k} 悬空引用 -> [{v[0]},{v[1]}]（节点不存在）")
        for nid, n in g.items():
            if n.get("class_type") in LOAD and nid not in reach:
                errs.append(f"{wf}: 孤儿输入节点 {nid} ({n['class_type']}) 不在输出链上"
                            f"——声明的输入没人用")
        for k, m in vm.items():
            if k not in expect or not isinstance(m, dict):
                continue
            node = str(m.get("node"))
            n = g.get(node)
            if n is None:
                errs.append(f"{sid}: {k} 映射节点 {node} 不存在于 {wf}")
                continue
            cls = n.get("class_type")
            if cls != expect[k] and "ReferenceToVideo" not in cls:
                errs.append(f"{sid}: {k} 映射节点 {node} 类型 {cls} ≠ {expect[k]}")
            elif node not in reach:
                errs.append(f"{sid}: {k} 映射节点 {node} 不在输出链上（映射无效）")
    if errs:
        raise BuildError("输入消费检查失败（" + str(len(errs)) + " 项）：\n  - "
                         + "\n  - ".join(errs[:12]))


def run_validators(cfg: dict, repo: Path, root: Path) -> None:
    """构建末尾必须过校验器；找不到校验器或缺文件都算构建失败，不跳过。"""
    tools = repo / "tools"
    gate_src = tools / "validate_extra_model_paths.py"
    if not gate_src.is_file():
        raise BuildError(f"缺失启动门禁工具: {gate_src}")
    cmds = []
    # 构建后只保留一道格式检查：final_format.py。语义质量归 AI 评审，不在这里猜。
    fmt = tools / "final_format.py"
    if not fmt.is_file():
        raise BuildError(f"缺失格式校验器（构建门禁不允许跳过）: {fmt}")
    prompts_dir = root / "task" / "prompts"
    if not prompts_dir.is_dir():
        prompts_dir = root / "prompts"
    if not prompts_dir.is_dir():
        raise BuildError("缺失提示词目录（task/prompts 或 prompts/）：格式校验无法执行"
                         "（构建门禁不允许跳过）")
    cmds.append(("final_format.py",
                 [sys.executable, str(fmt), str(root), "--prompts",
                  prompts_dir.relative_to(root).as_posix()]))
    # Build-time lint: placeholders only; full YAML/schema/dir check runs at
    # start time via the ComfyUI Python (it owns PyYAML).
    model_cfg = root / "extra_model_paths.yaml"
    if model_cfg.is_file():
        cmds.append(("validate_extra_model_paths.py --lint-only",
                     [sys.executable, str(gate_src), str(model_cfg), "--lint-only"]))
    if cfg.get("mode") == "drama":
        plan = root / ((cfg.get("scenes") or {}).get("file") or DEFAULT_SOURCE_FILES["director_plan"])
        if not plan.is_file():
            raise BuildError("mode=drama 缺少导演计划: %s" % plan)
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    for title, cmd in cmds:
        print(f"  运行 {title}")
        r = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
        for line in ((r.stdout or "") + (r.stderr or "")).strip().splitlines():
            print("    " + line)
        if r.returncode != 0:
            raise BuildError("构建失败：校验器报告了违规，按上面的提示改配置或提示词后重跑")




# ---------------------------------------------------------------- 双引擎（ComfyUI + Tela）

TELA_PROJECT_NAME = "project.tela.json"

# Tela 模板都是单节点（node "1"）。map 的键沿用 ComfyUI 工程声明过的那套，
# 只映射 Tela 真实存在的槽；多余的键不进请求，避免把 ComfyUI 专用输入塞给 Tela。
TELA_VIDEO_MAP = {
    "prompt": {"node": "1", "field": "prompt"},
    "prompt_neg": {"node": "1", "field": "prompt_neg"},
    "seed": {"node": "1", "field": "seed"},
    "seconds": {"node": "1", "field": "frames", "source": "seconds",
                "transform": "seconds_to_frames_17k5"},
    "width": {"node": "1", "field": "width"},
    "height": {"node": "1", "field": "height"},
    "image_input": {"node": "1", "field": "ref_image_{i}", "placeholder_field": "ref_image_{i}"},
    "audio_input": {"node": "1", "field": "ref_audio_0"},
    "pins": {"node": "1", "field": "pins", "source": "pins"},
    "keyframe_until": {"node": "1", "field": "keyframe_until", "source": "keyframe_until"},
    "video_input": {"node": "1", "field": "ref_video_0"},
    "video_output": {"node": "1"},
}
# 图片出图走 H3-Image 主干，不借视频主干凑 frames=1：
# 借道（tela-image.json 的 ref_image_* 是 Ref2VA 参考槽）出来的图既不能当 H3-Image
# 文生图已验证，也没法在 16 GB 卡上按图片主干的显存曲线跑。
# 这份表与 templates/tela/profiles.json 的 image.t2i / image.i2i 登记一致（测试锁死）。
TELA_IMAGE_TEMPLATES = {
    "t2i": "image/h3-image-t2i.json",     # 没有参考图
    "i2i": "image/h3-image-i2i.json",     # 有参考图（1–4 槽）
    "inpaint": "image/h3-image-inpaint.json",  # canvas + mask + denoise 局部重绘
}
TELA_IMAGE_WEIGHT = {
    "checkpoint": "minimax_h3_image_pruned_bf16.safetensors",
    "quant": "dit=bf16,vae-video-dec=int8",
}
TELA_IMAGE_MAP = {
    "prompt": {"node": "1", "field": "prompt"},
    "prompt_neg": {"node": "1", "field": "prompt_neg"},
    "seed": {"node": "1", "field": "seed"},
    "width": {"node": "1", "field": "width"},
    "height": {"node": "1", "field": "height"},
    "canvas": {"node": "1", "field": "canvas"},
    "mask": {"node": "1", "field": "mask"},
    "denoise": {"node": "1", "field": "denoise"},
    "image_input": {"node": "1", "field": "ref_image_{i}", "placeholder_field": "ref_image_{i}"},
    "image_output": {"node": "1"},
}

# 视频生成模式 → 模板文件。四种模式共用同一个 TelaVideo 节点，
# 区别只在帧槽：Ref2VA 用参考图/音频/引导视频，I2VA/L2VA/FL2VA 用首帧/末帧。
TELA_VIDEO_MODES = {
    "ref2va": "tela-video-ref2va.json",
    "i2va": "tela-video-i2va.json",
    "l2va": "tela-video-l2va.json",
    "fl2va": "tela-video-fl2va.json",
}
# 帧条件模式各自带的帧槽。Ref2VA 没有帧槽，走 TELA_VIDEO_MAP。
TELA_FRAME_SLOTS = {
    "i2va": ("first_frame",),
    "l2va": ("last_frame",),
    "fl2va": ("first_frame", "last_frame"),
}


def _filter_tela_map(full: dict, source_map: dict) -> dict:
    return {k: dict(v) for k, v in full.items() if k in (source_map or {})}


def _tela_needs_audio(project: dict) -> bool:
    """工程是否需要给 Tela 送外部音频（模板有 ref_audio_0）。"""
    feats = project.get("features") or {}
    if feats.get("dialogue_lipsync") or feats.get("music_sync"):
        return True
    for sc in project.get("scenes") or []:
        if isinstance(sc, dict) and (sc.get("audio_file") or any(
                k in sc for k in ("audio", "audio_files", "voice", "tts"))):
            return True
    return False


def _tela_needs_video_input(project: dict) -> bool:
    """工程是否要用引导视频（模板只有 ref_video_0..N）。"""
    if project.get("source_video"):
        return True
    for sc in project.get("scenes") or []:
        if isinstance(sc, dict) and any(k in sc for k in
                                        ("video_ref", "video_refs", "guide_video", "source_range")):
            return True
    return False


def _tela_declared_mode(obj) -> str:
    """只从 generation_strategy.mode 取生成模式；没有返回空串。

    不要读裸 `mode`：scene 上那个字段是业务类型（drama / dance / galgame），
    与 Tela 的生成模式（ref2va / i2va / l2va / fl2va）不是一回事。
    """
    if not isinstance(obj, dict):
        return ""
    gs = obj.get("generation_strategy")
    if isinstance(gs, dict):
        return str(gs.get("mode") or "").strip().lower()
    return ""


def tela_mode_of(project: dict, scene: dict | None = None) -> str:
    """按 scene → 工程级 → ref2va 的顺序定生成模式。

    未知模式直接报错，不静默回落：把 FL2VA 镜头错跑成 Ref2VA，产物看着能出、
    画面却是错的，比构建期失败更难发现。
    """
    mode = _tela_declared_mode(scene) or _tela_declared_mode(project) or "ref2va"
    if mode not in TELA_VIDEO_MODES:
        raise BuildError(
            f"未知的生成模式 {mode!r}：只认 {'/'.join(TELA_VIDEO_MODES)}。"
            "模式名写错不能靠回落 Ref2VA 掩盖。")
    return mode


def _tela_frame_map_for(mode: str) -> dict:
    """I2VA / L2VA / FL2VA 的 map：映射该模板真实存在的槽。

    Tela 0.6.1 起首尾帧可与参考图、不冲突的 pins 组合，三个首尾帧模板都带
    ref_image_0..7 槽（<Picture K> 从 1 起编号，首/尾帧是无标签关键帧，不占号）。
    """
    out = {k: dict(TELA_VIDEO_MAP[k])
           for k in ("prompt", "prompt_neg", "seed", "seconds", "width",
                     "height", "image_input", "pins", "keyframe_until", "video_output")}
    for slot in TELA_FRAME_SLOTS.get(mode, ()):
        out[slot] = {"node": "1", "field": slot, "source": slot}
    return out


def _check_generation_strategy(sc: dict, mode: str, where: str) -> None:
    """模式与关键帧声明必须自洽。

    keyframes 只记录来源与权责（谁提供、算谁的），实际图片路径必须写在段字段
    first_frame / last_frame 上——两处都写才说明导演真的定了这两帧。
    """
    gs = sc.get("generation_strategy")
    gs = gs if isinstance(gs, dict) else {}
    kf = gs.get("keyframes") if isinstance(gs.get("keyframes"), dict) else {}
    slots = set(TELA_FRAME_SLOTS.get(mode, ()))
    declared = set()
    if isinstance(kf.get("first"), dict):
        declared.add("first_frame")
    if isinstance(kf.get("last"), dict):
        declared.add("last_frame")
    missing = slots - declared
    extra = declared - slots
    if missing:
        raise BuildError(
            f"{where}: 模式 {mode} 必须声明 generation_strategy.keyframes."
            + "/".join(sorted(missing)) + " 的来源与权责（source/owner）。")
    if extra:
        raise BuildError(
            f"{where}: 模式 {mode} 不使用 {'/'.join(sorted(extra))}，keyframes 里却声明了"
            "——要两端锁定请改 fl2va，否则删掉该声明。")
    for slot in sorted(slots):
        if not sc.get(slot):
            raise BuildError(
                f"{where}: 模式 {mode} 的 {slot} 为空。keyframes 只记录来源与权责，"
                f"实际图片路径必须写在段字段 {slot} 上。")


def tela_video_map_for(project: dict, source_map: dict | None = None,
                       mode: str = "ref2va") -> dict:
    """Tela 视频 map：以模板槽位为准，不以 ComfyUI 的 map 为准。

    旧工程的 video_map 可能只有 prompt / seed / seconds / video_output（参考图靠
    LoadImage 遍历序灌槽），直接取交集会把 image_input、width、height 丢掉，
    Runner 随即拒绝渲染。Tela 模板是固定的单节点，这些槽恒定存在，所以恒给；
    只有音频与引导视频这两个可选槽按工程实际需要决定。
    """
    if mode != "ref2va":
        return _tela_frame_map_for(mode)
    src = source_map if source_map is not None else (project.get("video_map") or {})
    out = {k: dict(TELA_VIDEO_MAP[k])
           for k in ("prompt", "prompt_neg", "seed", "seconds", "width", "height",
                     "image_input", "pins", "video_output") if k in TELA_VIDEO_MAP}
    if "keyframe_until" in src or any(
            sc.get("keyframe_until") is not None for sc in project.get("scenes") or []):
        out["keyframe_until"] = dict(TELA_VIDEO_MAP["keyframe_until"])
    if "audio_input" in src or _tela_needs_audio(project):
        out["audio_input"] = dict(TELA_VIDEO_MAP["audio_input"])
    if "video_input" in src or _tela_needs_video_input(project):
        vi = dict(TELA_VIDEO_MAP["video_input"])      # node 固定为 Tela 单节点模板的 "1"
        explicit = src.get("video_input") if isinstance(src.get("video_input"), dict) else None
        asked = str((explicit or {}).get("field") or "")
        multi = any(isinstance(x, dict) and x.get("video_refs")
                    for x in (project.get("scenes") or []))
        if multi or asked.startswith("ref_video_{"):
            # Ref2VA 多引导视频：按槽序族注入 ref_video_0..N（模板有 4 个视频槽）
            vi.update({"field": "ref_video_0", "placeholder_field": "ref_video_{i}",
                       "source": (explicit or {}).get("source") or "video_refs"})
        elif "chain_last_frame" in asked:
            raise BuildError("Tela 的自动末帧图片槽不可用：需要上一段身体状态时，"
                             "在 reference-map.per_segment.runtime_refs 显式截 start/end/seconds，"
                             "作普通参考图；单一任务长镜头用 render_strategy=windowed_long_video，"
                             "跨 Job 同步音画延续才用 ComfyUI 的 MiniMaxH3AddGuide。"
                             "旧工程按 references/generation-continuity-policy.md 迁移。")
        elif "ref_video" in asked:
            # 动作迁移/编舞复刻：引导视频必须进 ref_video_0。
            # 不能因为顶层没写 source_video 就把 segments/*.mp4 改判成续接末帧。
            vi["field"] = "ref_video_0"
            vi["source"] = (explicit or {}).get("source") or "source_video"
        else:
            # 没有显式 video_input：video_ref 只能是外部引导视频。Tela 没有 AddGuide，
            # 不再把“上一段产物”自动解释成末帧续接；普通连续性改用前部普通参考图。
            vi["field"] = "ref_video_0"
            vi["source"] = "source_video"
        out["video_input"] = vi
    return out


def probe_tela_available(repo: Path) -> dict:
    """本机装了 Tela 才探测，返回 resolve-ref2va 的结果并加 installed。

    没装返回 {"installed": False, ...}；探测失败也不抛错——ComfyUI 构建不因
    Tela 缺席而失败。
    """
    probe = repo / "tools" / "tela_env.py"
    if not probe.is_file():
        return {"installed": False, "reason": "找不到 tools/tela_env.py"}
    if os.environ.get("H3AV_DISABLE_TELA_PROBE"):
        return {"installed": False, "reason": "H3AV_DISABLE_TELA_PROBE=1（显式关闭探测）"}
    if not (os.environ.get("TELA_BIN") or shutil.which("tela")):
        return {"installed": False, "reason": "PATH 与 TELA_BIN 都没有 tela"}
    cmd = [sys.executable, str(probe), "resolve-ref2va", "--json"]
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"installed": True, "ok": False, "error": f"探针运行失败：{e}"}
    txt = (r.stdout or "").strip()
    a, b = txt.find("{"), txt.rfind("}")
    if a < 0 or b <= a:
        return {"installed": True, "ok": False, "error": "探针没有返回 JSON"}
    try:
        data = json.loads(txt[a:b + 1])
    except ValueError as e:
        return {"installed": True, "ok": False, "error": f"探针 JSON 非法：{e}"}
    data["installed"] = True
    return data


def _resolution_policy():
    tools_dir = str(Path(__file__).resolve().parents[1] / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import resolution_policy
    return resolution_policy


def _tela_recommended_max():
    return _resolution_policy().recommended_max("tela")


def _tela_recommended_note():
    return _resolution_policy().recommended_note("tela")


def tela_capabilities() -> dict:
    """TelaVideo 单节点模板的静态能力（与 ComfyUI 工作流能力无关，只描述模板本身）。

    不写进视图时 Runner 的能力清单全是「无法从工作流确认」，看起来什么都不支持；
    Tela 模板是固定的单节点，这些值可以静态确定。
    """
    return {
        "image_slots": 8,
        # 模板 ref_video_0..3 共 4 槽；Tela 0.4.36+ 一次请求就能带多条 guide（<Video 1..K>），
        # 0.4.31 及以下只能 1 条，Runner 按服务端 /health 版本决定「分槽直送」还是「拼成一条」
        "guide_videos": 4,
        "audio_input": "supported",
        "aspect_ratio": {"status": "adjustable"},
        # 清晰度默认由 Python 按实际生成任务时长自动计算（智能清晰度）；推荐上限与档位
        # 只在 Tela 的 Provider Profile 维护，这里从 Profile 派生，不硬编码。
        # 硬约束只有宽高 32 倍数、帧数网格和模板槽位。
        "megapixels": {"status": "adjustable",
                       "range": {"min": 0.1, "step": 0.01},
                       "recommended_max": _tela_recommended_max(),
                       "recommended_basis": _tela_recommended_note()},
        "fps": {"status": "fixed", "values": [24]},
        "duration": {"status": "adjustable", "max_seconds": 27.1,
                     "single_pass_frames": 651, "windowed_long_video": True},
        "subtitles": "supported",
        "dialogue_audio": "supported",
    }


def video_job_spec(project: dict, tela_view: dict | None) -> dict:
    """引擎中立的任务规格：只写「要什么」，不写「哪个节点」。

    Runner 的 project.json 带节点号、字段名这类引擎私有信息；这份 spec 是给引擎对照/迁移、
    换实现、外部排队系统看的。**不含提示词正文**，只留字符数，避免规格文件外泄内容。
    """
    out = project.get("output") or {}
    features = project.get("features") or {}
    source_video = project.get("source_video") or ""
    jobs, req = [], set()
    for s in project.get("scenes") or []:
        video_ref = s.get("video_ref") or source_video or ""
        audio = [s["audio_file"]] if s.get("audio_file") else (s.get("audio") or s.get("audio_files") or [])
        job = {"id": s.get("id"), "seconds": s.get("seconds"),
               "render_strategy": s.get("render_strategy"),
               "window_plan": s.get("window_plan"),
               "prompt_chars": len(str(s.get("prompt") or "")),
               "ref_images": s.get("ref_files") or [],
               "ref_video": video_ref,
               "audio": audio, "seed": s.get("seed"),
               "output": s.get("file")}
        jobs.append(job)
        if job["ref_images"]:
            req.add("ref_image")
        if video_ref:
            if s.get("addguide"):
                req.add("addguide")
            else:
                req.add("ref_video")
        if audio:
            req.add("audio")
    if features.get("music_sync") or features.get("dialogue_lipsync"):
        req.add("audio")
    if project.get("source_video"):
        req.add("ref_video")
    engines = {"comfyui": {"config": "project.json",
                           "workflow": project.get("video_workflow") or ""}}
    # 原生 Tela 工程没有 tela_view（它就是 Tela），引擎指针对自己
    tela_ckpt = (tela_view or {}).get("checkpoint") or project.get("tela_checkpoint")
    if tela_ckpt:
        engines["tela"] = {"config": "project.json" if project.get("engine") == "tela" else TELA_PROJECT_NAME,
                           "workflow": project.get("video_workflow") if project.get("engine") == "tela"
                                       else "tela/workflow_tela_ref2va.api.json",
                           "checkpoint": tela_ckpt,
                           "quant": (tela_view or {}).get("quant") or project.get("tela_quant"),
                           "vram_budget": (tela_view or {}).get("vram_budget")}
    policy = project.get("engine_policy") or {}
    return {
        "schema": "video-job-spec/1",
        "mode": project.get("mode"),
        "engine": {"preference": policy.get("preference"),
                   "fallback": policy.get("fallback"),
                   "hybrid": bool(policy.get("allow_hybrid_pipeline"))},
        "output": {"aspect_ratio": out.get("aspect_ratio"), "megapixels": out.get("megapixels"),
                   "fps": out.get("fps"), "align": out.get("align")},
        "requires": sorted(req),
        "jobs": jobs,
        "engines": engines,
    }


def resolve_engine_route(cfg: dict, root: Path) -> dict:
    """决定这个工程用哪个引擎，并把结论（含理由与能力门）交给 build_project。

    规则（Capability-aware Tela-first，见 tools/engine_capability.py）：
    - `engine: comfyui` / `tela` 显式声明 → 跟随；tela 仍要过四道门，失败即报错；
    - `engine: auto` → 构建期拒绝：引擎必须在导演设计前由用户确认并锁定；
    - 没写 engine → 仅允许保留已有 `project.json.engine`；没有旧工程则报错。
    """
    declared = str(cfg.get("engine") or "").strip().lower()
    if declared == "auto":
        raise BuildError("engine=auto 不再允许：请先确认 ComfyUI / Tela，把 engine 写成具体值并锁定")
    if declared and declared not in ENGINES:
        raise BuildError(f"engine 只能是 comfyui 或 tela，实际 {declared!r}")
    explicit = cfg.get("engine_policy") if isinstance(cfg.get("engine_policy"), dict) else {}
    pref = str(explicit.get("preference") or "").strip().lower()
    if pref and pref not in ENGINES:
        raise BuildError(f"engine_policy.preference 只能是 comfyui / tela，实际 {pref!r}")
    if declared == "comfyui" or (not declared and pref == "comfyui"):
        # 显式 ComfyUI 不需要探测：本机默认工作流即可构建。
        return {"schema": "engine-route/v1", "engine": "comfyui", "source": "explicit",
                "reasons": ["配置显式声明 engine=comfyui"], "warnings": [],
                "gates": {}, "tela_ready": None, "ask_user": False, "error": ""}
    # 已有工程：构建配置没写 engine 时，保留 project.json 的声明，不重新路由。
    if not declared and pref not in ENGINES:
        try:
            old = read_json(root / "project.json", "project.json")
        except BuildError:
            old = {}
        old = old if isinstance(old, dict) else {}
        old_engine = str(old.get("engine") or "").strip().lower()
        if old_engine in ENGINES:
            return {"schema": "engine-route/v1", "engine": old_engine,
                    "source": "existing_project",
                    "reasons": [f"已有工程声明 engine={old_engine}：保留，不重新路由"],
                    "warnings": [], "gates": {}, "tela_ready": None,
                    "ask_user": False, "error": ""}
    if not declared and pref not in ENGINES:
        raise BuildError("新工程缺 engine：请先确认 ComfyUI / Tela 并写入 build-config.json；"
                         "构建期不再默认 ComfyUI，也不自动按本机安装情况替用户选择")
    if declared == "tela" or pref == "tela":
        try:
            mod = load_repo_module(find_skillpack_root(cfg), "engine_capability")
        except BuildError as exc:
            raise BuildError(f"无法验证显式指定的 Tela 能力：{exc}。"
                             "请修好 Skillpack 或改用 engine=comfyui") from exc
        route_cfg = dict(cfg)
        if not declared:
            route_cfg["engine"] = pref
        doc = mod.route_new_project(route_cfg, find_skillpack_root(cfg),
                                    ensure_missing=False)
        if doc.get("error"):
            raise BuildError(doc["error"])
        if not doc.get("engine"):
            raise BuildError("Tela 能力门未通过：" + "；".join(doc.get("reasons") or []))
        return doc
    # declared == comfyui 已在上面返回；这里只剩异常状态。
    raise BuildError(f"无法决定引擎：engine={declared!r} / preference={pref!r}")


def engine_policy_for(project: dict, tela_view: dict | None, cfg: dict) -> dict:
    """引擎策略：首选引擎、备用去处与自动回退的边界。

    首选引擎来自 **已经解析好的工程配置**（project.engine），不在这里二次判断：
    「哪个引擎该当默认」是构建前的能力路由问题，这里只描述切换与回退边界。
    - 引擎锁定后不允许中途切换，因此 fallback 恒为 none、allow_automatic_fallback 恒为 false；
    - Tela 二进制、视图或权重缺失一律报错，由用户新建项目重新选引擎，不静默换引擎出片；
    - 工程是否已退役由 engine-policy.json + engine_permit_gate 决定，与本函数无关。
    """
    declared = str(cfg.get("engine") or "").strip().lower()
    pref = str(project.get("engine") or "").strip().lower()
    if pref not in ENGINES:
        raise BuildError("project.engine 未声明：引擎必须在创建时确认并锁定，构建不再默认 comfyui")
    explicit = cfg.get("engine_policy") if isinstance(cfg.get("engine_policy"), dict) else {}
    policy = {
        "preference": pref,
        "fallback": "none",
        "allow_automatic_fallback": False,
        "allow_hybrid_pipeline": False,
        "preserve_legacy_engine": bool(declared in ENGINES and declared == pref),
    }
    policy.update({k: v for k, v in explicit.items() if k in policy})
    return policy


def apply_tela_weight(vid: dict, tela: dict, tpl_over: dict | None = None) -> None:
    """把检查点/量化/LoRA 模式写进 Tela 模板；LoRA 必须跟权重格式一起切换。"""
    tpl_over = tpl_over or {}
    ins = vid["1"]["inputs"]
    ins["checkpoint"] = tpl_over.get("checkpoint") or tela["checkpoint"]
    ins["quant"] = tpl_over.get("quant") or tela["quant"]
    if "lora" not in tpl_over:
        lora = tela.get("lora")
        if lora:
            ins["lora"] = [lora] if isinstance(lora, str) else list(lora)
        elif "lora" in tela:
            # 显式 checkpoint 没带 LoRA 时必须清掉模板里的旧 LoRA：
            # 否则 INT8 的 :fold 会被套到 NVFP4（只接受 :branch）上。
            ins.pop("lora", None)


def _tela_graph_mode(graph: dict) -> str:
    ins = ((graph.get("1") or {}).get("inputs") or {})
    if "first_frame" in ins and "last_frame" in ins:
        return "fl2va"
    if "first_frame" in ins:
        return "i2va"
    if "last_frame" in ins:
        return "l2va"
    if any(str(k).startswith("ref_image_") for k in ins):
        return "ref2va"
    return ""


def _model_plan_template_modes(root: Path, repo: Path) -> dict[str, str]:
    """从 task/model-plan.json 读每个 Job 的模板模式（profile.template_mode）。

    这是执行层与 AI 决策层的对齐点：model-plan 已经选了 FL2VA / I2VA / L2VA，
    构建就不能因为 job.h3_mode 缺失而回落 Ref2VA。只有文件不存在时返回空；
    文件存在但读取、目录或字段解析失败时直接失败，不在这里吞掉。
    """
    path = root / "task" / "model-plan.json"
    if not path.is_file():
        return {}
    try:
        mp = load_repo_module(repo, "model_plan")
        plan = mp.read_json(path)
        catalog = mp.load_catalog(repo)
        profiles = mp.profile_map(catalog)
        default = plan.get("project_default") or {}
        out: dict[str, str] = {}
        for jid, raw in (plan.get("jobs") or {}).items():
            sel = {**default, **(raw or {})}
            pid = str(sel.get("profile_id") or "")
            prof = profiles.get(pid) or {}
            mode = str(prof.get("template_mode") or prof.get("base_mode") or "").lower()
            if mode:
                out[str(jid)] = mode
        if default:
            pid = str(default.get("profile_id") or "")
            prof = profiles.get(pid) or {}
            mode = str(prof.get("template_mode") or prof.get("base_mode") or "").lower()
            if mode:
                out.setdefault("__default__", mode)
        return out
    except BuildError:
        raise
    except Exception as exc:
        raise BuildError(
            f"读取 task/model-plan.json 的模板模式失败：{type(exc).__name__}: {exc}") from exc


def tela_mode_graph(mode: str, top_graph: dict, graphs: dict, cfg: dict, repo: Path) -> dict:
    """Materialize one native mode without copying another mode's sampler/LoRA/slots."""
    name = f"tela/workflow_tela_{mode}.api.json"
    if name in graphs:
        graph = copy.deepcopy(graphs[name])
        if _tela_graph_mode(graph) != mode:
            raise BuildError(f"{name} 与声明的 {mode} 槽位不一致")
    elif _tela_graph_mode(top_graph) == mode:
        graph = copy.deepcopy(top_graph)
    else:
        graph = read_json(repo / "templates" / "tela" / TELA_VIDEO_MODES[mode], f"Tela {mode} 模板")
        top_ins = top_graph["1"]["inputs"]
        ins = graph["1"]["inputs"]
        # Shared explicitly chosen base weights; a model-plan can override them
        # per Job via the ledger. Only genuinely common output/runtime settings copy.
        for key in ("checkpoint", "quant", "crf", "pix_fmt", "spark"):
            if key in top_ins:
                ins[key] = top_ins[key]
    graph["1"]["inputs"].setdefault("lora", [])
    return graph


def stage_tela_native_modes(project: dict, root: Path, cfg: dict, graphs: dict,
                            writes: dict, repo: Path) -> list[str]:
    """原生 engine=tela 工程：按每个 Job 的 generation_strategy.mode 准备模板。

    先读 `task/model-plan.json` 的 profile.template_mode：Job 没写 `h3_mode` 时用
    AI 已选的模式补齐；两边都写了但不一致则构建失败。之后再按模式准备
    「一模式一份模板 + 段级 video_workflow/video_map」。
    """
    notes: list[str] = []
    mp_modes = _model_plan_template_modes(root, repo)
    for sc in project.get("scenes") or []:
        if not isinstance(sc, dict):
            continue
        sid = str(sc.get("id") or "")
        declared_mode = _tela_declared_mode(sc)
        plan_mode = mp_modes.get(sid) or mp_modes.get("__default__", "")
        if declared_mode and plan_mode and declared_mode != plan_mode:
            raise BuildError(
                f"段 {sid}: generation_strategy.mode={declared_mode!r} 与 model-plan "
                f"profile.template_mode={plan_mode!r} 不一致——模型决策和模板选择只能留一个说法。")
        if not declared_mode and plan_mode:
            gs = dict(sc.get("generation_strategy") or {})
            gs["mode"] = plan_mode
            sc["generation_strategy"] = gs
            notes.append(f"段 {sid}: 按 model-plan 补 generation_strategy.mode={plan_mode}")
    declared = {_tela_declared_mode(project)}
    declared.update(_tela_declared_mode(sc) for sc in (project.get("scenes") or [])
                    if isinstance(sc, dict))
    declared.discard("")
    if not declared:
        # 没有 generation_strategy 的旧工程保持原行为：只读顶层模板，
        # 让 precheck 继续按原始 video_map 报「字段不存在」，不在这里静默重写。
        return notes
    modes_used: list[str] = []
    for sc in project.get("scenes") or []:
        if isinstance(sc, dict):
            mode = tela_mode_of(project, sc)
            if mode not in modes_used:
                modes_used.append(mode)
    default_mode = tela_mode_of(project)
    if not _tela_declared_mode(project) and modes_used:
        default_mode = mp_modes.get("__default__") or modes_used[0]
    if default_mode not in modes_used:
        modes_used.insert(0, default_mode)

    top_name = str(project.get("video_workflow") or "")
    top_graph = graphs.get(top_name) or {}
    if not top_graph or not is_tela_template(top_graph):
        # 顶层不是 Tela 模板：让后面的 precheck 报原始错误，
        # 不在这里用 checkpoint 缺失掩盖「ComfyUI 工作流不能用于 Tela」。
        return notes
    top_ins = ((top_graph.get("1") or {}).get("inputs") or {})
    tela = {"checkpoint": top_ins.get("checkpoint"), "quant": top_ins.get("quant")}
    if not tela["checkpoint"] or not tela["quant"]:
        raise BuildError("原生 Tela 工程缺少顶层模板的 checkpoint / quant，无法按 Job 切换生成模式")
    vid_by_mode: dict[str, tuple[dict, str]] = {}
    for mode in modes_used:
        name = f"tela/workflow_tela_{mode}.api.json"
        graph = tela_mode_graph(mode, top_graph, graphs, cfg, repo)
        graphs[name] = graph
        writes[root / name] = dumps(graph)
        vid_by_mode[mode] = (graph, name)

    _, top_name_for_mode = vid_by_mode[default_mode]
    project["video_workflow"] = top_name_for_mode
    project["video_map"] = tela_video_map_for(
        project, project.get("video_map") or {}, mode=default_mode)
    project["tela_checkpoint"] = tela["checkpoint"]
    project["tela_quant"] = tela["quant"]
    for sc in project.get("scenes") or []:
        if not isinstance(sc, dict):
            continue
        mode = tela_mode_of(project, sc)
        _check_generation_strategy(sc, mode, f"段 {sc.get('id')}")
        sc["video_workflow"] = vid_by_mode[mode][1]
        sc["video_map"] = tela_video_map_for(
            project, sc.get("video_map") or {}, mode=mode)
    if len(modes_used) > 1:
        notes.append("原生 Tela 多模式：已按 Job 生成 "
                     + "、".join(vid_by_mode[m][1] for m in modes_used))
    return notes


def stage_tela_dual_engine(project: dict, root: Path, writes: dict,
                           repo: Path, tela: dict, ledger_cfg: dict | None = None,
                           overrides: dict | None = None) -> list[str]:
    """在 ComfyUI 工程里补一份完整自洽的 Tela 视图。

    主 project.json 保持 ComfyUI 语义不变，只记录指针与 checkpoint/quant；
    该 Tela 视图仅供结构对照/历史迁移观察，运行时仍以 project.json.engine 为准，
    不会因为存在视图就自动切换。两份都出自同一次 build，
    因此 serve 的 --checkpoint/--quant 与 Runner 请求不会指向两套东西。

    overrides 是 build-config 里 workflows[].set_inputs 的单节点覆盖（形如
    {"1": {"audio": "forced"}}）：它不是 ComfyUI 节点映射，而是模板参数，
    例如舞蹈原曲必须 audio=forced 才不会被模型另生成一条音轨。
    """
    notes: list[str] = []
    # 一个工程可能混用多种生成模式（例如 Ref2VA 主体 + FL2VA 转场镜头）。
    # 每种用到的模式产一份模板文件，scene 的 video_workflow 指向自己那份；
    # 顶层 video_workflow 指向工程默认模式那份。
    modes_used: list[str] = []
    for sc in project.get("scenes") or []:
        if isinstance(sc, dict):
            m = tela_mode_of(project, sc)
            if m not in modes_used:
                modes_used.append(m)
    default_mode = tela_mode_of(project)
    if not _tela_declared_mode(project) and modes_used:
        default_mode = modes_used[0]
    if default_mode not in modes_used:
        modes_used.insert(0, default_mode)

    # Tela 视图的参数账本按 Tela 解析（映射落到 Tela 单节点模板的槽位），
    # 不能沿用 ComfyUI 的节点映射——两套引擎的节点号不是一回事。
    tela_ledger = None
    if isinstance(ledger_cfg, dict):
        tela_ledger = load_repo_module(repo, "parameter_ledger")

    vid_by_mode: dict[str, tuple[dict, str]] = {}
    tpl_over = (overrides or {}).get("1") or {}
    for mode in modes_used:
        tpl = TELA_VIDEO_MODES[mode]
        vid = read_json(repo / "templates" / "tela" / tpl, f"Tela 视频模板 {tpl}")
        # 模板参数覆盖（audio / spark / cfg / prompt_neg …）先落，再定 checkpoint/quant：
        # 覆盖里显式给了权重就以它为准，否则用工程级（tela）那份。
        for k, v in tpl_over.items():
            if k not in ("checkpoint", "quant"):
                vid["1"]["inputs"][k] = v
        apply_tela_weight(vid, tela, tpl_over)
        if tela_ledger is not None:
            r_tela = tela_ledger.resolve(ledger_cfg, "tela", graph=vid)
            errs_t = [i for i in tela_ledger.verify(r_tela, vid, "tela") if i["level"] == "error"]
            if errs_t:
                raise BuildError(f"Tela 视图参数账本校验失败（{mode}）：\n"
                                 + "\n".join(f"  [{i['code']}] {i['message']}" for i in errs_t))
            tela_ledger.apply_to_graph(r_tela, vid, "tela")
        name = f"tela/workflow_tela_{mode}.api.json"
        writes[root / name] = dumps(vid)
        vid_by_mode[mode] = (vid, name)

    vid, vid_name = vid_by_mode[default_mode]

    tela_project = json.loads(dumps(project))
    tela_project["engine"] = "tela"
    tela_project["engine_policy"] = {"preference": "tela", "fallback": "none",
                                     "allow_automatic_fallback": False,
                                     "allow_hybrid_pipeline": False,
                                     "preserve_legacy_engine": False}
    # 账本可能改过 Tela 模板的 checkpoint / quant（model 与 LoRA 是账本对象）。
    # serve 装的权重必须与请求里用的完全一致：这里以**改完的模板**为准回填，
    # 不然 serve 装 A、请求发 B，跑到一半才炸。
    t_ins = (vid.get("1") or {}).get("inputs") or {}
    tela_project["tela_checkpoint"] = t_ins.get("checkpoint") or tela["checkpoint"]
    tela_project["tela_quant"] = t_ins.get("quant") or tela["quant"]
    tela_project["tela_server"] = "http://127.0.0.1:8791"
    tela_project.pop("server", None)
    tela_project["video_workflow"] = vid_name
    tela_project["video_map"] = tela_video_map_for(project, mode=default_mode)
    # 视图用自己的模板能力，不继承 ComfyUI 工作流那套（两者不是同一张图）。
    tela_project["capabilities"] = tela_capabilities()
    dropped = sorted(set(project.get("video_map") or {})
                     - set(tela_project["video_map"])
                     - {"aspect_ratio", "megapixels"})   # 这两个由 output 推导成 width/height
    if dropped:
        notes.append("Tela 视图未映射的 video_map 键（Tela 模板没有对应槽）：" + "、".join(dropped))

    img_name = ""
    if project.get("image_workflow"):
        # 登记里的模板才是权威：profile 写的是 H3-Image 主干模板，就按它出图。
        # 有参考图用 i2i（ref_image_0..3 是 H3-Image 的图生图槽），没有用 t2i；
        # 两者都不复用视频主干——权重、vae 与显存曲线都不是一回事。
        im_map_tela = _filter_tela_map(TELA_IMAGE_MAP, project.get("image_map") or {})
        if im_map_tela.get("canvas") or im_map_tela.get("mask"):
            image_kind = "inpaint"
        elif im_map_tela.get("image_input"):
            image_kind = "i2i"
        else:
            image_kind = "t2i"
        img_tpl = TELA_IMAGE_TEMPLATES[image_kind]
        img = read_json(repo / "templates" / "tela" / img_tpl, f"Tela 图片模板 {img_tpl}")
        img["1"]["inputs"].update(TELA_IMAGE_WEIGHT)
        img_name = "tela/workflow_tela_image.api.json"
        writes[root / img_name] = dumps(img)
        tela_project["image_workflow"] = img_name
        tela_project["image_map"] = im_map_tela
        tela_project["tela_image_checkpoint"] = TELA_IMAGE_WEIGHT["checkpoint"]
        tela_project["tela_image_quant"] = TELA_IMAGE_WEIGHT["quant"]
    else:
        tela_project["image_workflow"] = ""
        tela_project["image_map"] = {}
        tela_project.pop("tela_image_checkpoint", None)
        tela_project.pop("tela_image_quant", None)

    # 段级 API 覆盖在 Tela 侧统一收敛到同一张单节点模板：Tela 用段内参数区分，
    # 不是用不同工作流。留着 ComfyUI 的路径会让 Runner 预检直接拒绝。
    for sc in tela_project.get("scenes") or []:
        if not isinstance(sc, dict):
            continue
        sc_mode = tela_mode_of(project, sc)
        _check_generation_strategy(sc, sc_mode, f"段 {sc.get('id')}")
        sc_vid, sc_vid_name = vid_by_mode[sc_mode]
        # 无条件写：段与顶层模式不同时必须指向自己那份模板，
        # 靠继承顶层会让 FL2VA 镜头按 Ref2VA 的槽位跑。
        sc["video_workflow"] = sc_vid_name
        sc["video_map"] = tela_video_map_for(project, sc.get("video_map") or {},
                                             mode=sc_mode)
        if sc.get("image_workflow"):
            sc["image_workflow"] = img_name
        # 段级参数：Tela 视图重新按 Tela 解析；ComfyUI 的节点映射在 Tela 模板里不存在，
        # 直接带过去 Runner 会报「节点不存在」。
        if tela_ledger is not None:
            rj = tela_ledger.resolve(ledger_cfg, "tela", job_id=sc.get("id"), graph=sc_vid)
            sc_params = scene_param_block(rj.get("params") or {})
            if sc_params:
                sc["parameters"] = sc_params
            else:
                sc.pop("parameters", None)

    if tela_project.get("tela_checkpoint") != tela["checkpoint"]:
        # 账本指定了别的 checkpoint：按同一套权重门禁核对它真的在模型目录里。
        # 不让「serve 装 A、请求发 B」这种错配溜到运行时才炸。
        check_tela_models_before_writing(tela_project, repo, root, writes)
    writes[root / TELA_PROJECT_NAME] = dumps(tela_project)
    project["tela_enabled"] = True
    project["tela_project"] = TELA_PROJECT_NAME
    project["tela_checkpoint"] = tela["checkpoint"]
    project["tela_quant"] = tela["quant"]
    return notes


def check_tela_models_before_writing(project: dict, repo: Path, root: Path, writes: dict) -> None:
    """Gate 2/3: for engine=tela, probe the actual weights BEFORE any task file
    is written, so a build failure never leaves a runnable-looking task behind.
    Gate 1 is the AI's pre-generation tela_env.py check; Gate 3 is
    Runner.check_models() after the service starts. --project makes the probe
    check only the templates this task really uses."""
    if project.get("engine") != "tela":
        return
    probe = repo / "tools" / "tela_env.py"
    if not probe.is_file():
        raise BuildError(f"tela 任务缺少模型门禁探针: {probe}")
    cmd = [sys.executable, str(probe), "check", "--project"]
    # Probe an isolated shadow of the exact pending graphs; never read yesterday's
    # workflow in place of a pending write, and never modify live files for dry-run.
    with tempfile.TemporaryDirectory(prefix="h3av-tela-probe-") as tmp:
        shadow = Path(tmp)
        shadow_project = copy.deepcopy(project)
        names = {}
        def stage(obj, field):
            value = obj.get(field)
            if not value:
                return
            path = root / value
            if value not in names:
                name = f"workflow-{len(names)}.json"
                names[value] = name
                data = writes[path] if path in writes else path.read_text(encoding="utf-8-sig")
                (shadow / name).write_text(data, encoding="utf-8")
            obj[field] = names[value]
        stage(shadow_project, "video_workflow")
        if shadow_project.get("assets"):
            stage(shadow_project, "image_workflow")
        for sc in shadow_project.get("scenes") or []:
            stage(sc, "video_workflow")
        tmp_project = shadow / "project.json"
        tmp_project.write_text(json.dumps(shadow_project, ensure_ascii=False), encoding="utf-8")
        cmd.append(str(tmp_project))
        # 本次 build 新生成的 policy 优先于磁盘上的旧 policy：否则 build 期门禁
        # 与真正写进工程的配置不是同一份。没有本次字段时再回落旧 policy / TELA_MODELS。
        models = None
        pending = writes.get(root / "execution-policy.json")
        if pending:
            try:
                models = (json.loads(pending) or {}).get("tela_models")
            except ValueError:
                models = None
        if not models:
            policy_path = root / "execution-policy.json"
            if policy_path.is_file():
                try:
                    models = (json.loads(policy_path.read_text(encoding="utf-8")) or {}).get("tela_models")
                except (OSError, ValueError):
                    models = None
        if not models:
            models = os.environ.get("TELA_MODELS")
        if models:
            cmd += ["--models", str(models)]
        print("  运行 tela_env.py check（Tela 模型硬门禁，写出前）")
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
        r = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
        for line in ((r.stdout or "") + (r.stderr or "")).strip().splitlines():
            print("    " + line)
        if r.returncode != 0:
            raise BuildError(
                "Tela 构建失败：模型门禁未通过（缺权重或环境未就绪）。"
                "按上面的缺失清单与下载命令在用户同意后安装；"
                "或用 execution-policy.json 的 tela_models / tela_serve_args 指向正确目录与权重。"
                "不生成一份看似完整但无法运行的任务。")

def engine_permit_gate(root: Path, engine: str) -> None:
    """构建层也要认引擎策略：直接执行共享 build.py 不能绕开退役检查。"""
    if not (root / "engine-policy.json").is_file():
        return
    gate = Path(__file__).resolve().parent.parent / "tools" / "engine_retire_gate.py"
    if not gate.is_file():
        raise BuildError("工程声明了 engine-policy.json，但找不到 tools/engine_retire_gate.py")
    spec = importlib.util.spec_from_file_location("_h3av_engine_retire_gate", gate)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    permit = mod.enforce(root, engine=engine)
    if not permit.get("allowed"):
        raise BuildError(f"{permit.get('code')}：{permit.get('reason')}（引擎 {engine}）")


def main() -> int:
    ap = argparse.ArgumentParser(description="H3 共享任务构建器：把 build-config.json 落成工程文件并校验")
    ap.add_argument("--project-root", default=os.environ.get("H3AV_PROJECT_ROOT") or ".",
                    help="目标工程根目录（默认环境变量 H3AV_PROJECT_ROOT 或当前目录）")
    ap.add_argument("--config", default="task/build-config.json")
    ap.add_argument("--dry-run", action="store_true", help="只校验和打印计划，不写任何文件")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    root = Path(args.project_root).expanduser().resolve()
    try:
        cfg = read_json(root / args.config, "--config")
        if not isinstance(cfg, dict) or cfg.get("schema") != SCHEMA_ID:
            raise BuildError(f"--config 应为对象，且 schema 为 \"{SCHEMA_ID}\"")
        if cfg.get("mode") not in MODES:
            raise BuildError(f"mode 必须是 {' / '.join(MODES)}，实际 {cfg.get('mode')!r}")
        _declared = str(cfg.get("engine") or "").strip().lower()
        if _declared == "auto":
            raise BuildError("engine=auto 不再允许：请先锁定 ComfyUI / Tela")
        if _declared and _declared not in ENGINES:
            raise BuildError(f"engine 只能是 comfyui 或 tela，实际 {_declared!r}")
        # 已有工程可缺 engine（由 project.json 保留）；新工程缺 engine 会在路由处报错。
        engine_permit_gate(root, _declared)
        # All current video builds use the same gate even if called directly.
        # No missing-marker fallback to an unmanaged video build.
        if (root / args.config).resolve() != (root / "task/build-config.json").resolve():
            raise BuildError("DICI decisions require task/build-config.json")
        repo = find_skillpack_root(cfg)
        entry = repo / "scripts/h3av.py"
        gate = subprocess.run([sys.executable, str(entry), "build", "--project", str(root),
                               "--preflight-only"], cwd=root)
        if gate.returncode:
            raise BuildError("Skill 编译条件未通过，按上方提示修复后重试")
        sys.path.insert(0, str(repo / "tools"))
        import capability_decision as decision_gate
        issues = decision_gate.verify(root)
        if issues:
            raise BuildError("\n".join(issues))

        # Resolve model bindings before assembly, otherwise workflow/first_frame/last_frame
        # from model-plan arrive after project.scenes has already been frozen.
        mp_res = None
        model_plan_path = root / "task" / "model-plan.json"
        if model_plan_path.is_file():
            repo = find_skillpack_root(cfg)
            mp = load_repo_module(repo, "model_plan")
            try:
                mp_cat = mp.load_catalog(repo)
                mp_issues = mp.catalog_errors(mp_cat)
                if mp_issues:
                    raise BuildError("模型方案目录不成立：" + json.dumps(mp_issues, ensure_ascii=False))
                mp_res = mp.resolve_plan(mp.read_json(model_plan_path), mp_cat,
                                         engine=_declared or None,
                                         scene_ids=[str(s.get("id")) for s in load_scene_sources(cfg, root)])
                cfg = mp.apply_to_build_config(cfg, mp_res)
            except Exception as exc:
                raise BuildError(f"model-plan 校验/绑定失败：{exc}") from exc
        scenes = assemble_scenes(cfg, root)
        graphs, writes, notes = prepare_workflows(cfg, root, scenes=scenes)
        if cfg.get("mode") == "motion_transfer":
            import source_timeline
            source_errors = source_timeline.lock_issues(root, engine=_declared, scenes=scenes)
            if source_errors:
                raise BuildError("\n".join(f"{row['code']}: {row['reason']}" for row in source_errors))
        route = resolve_engine_route(cfg, root)
        project = build_project(cfg, scenes, engine=route.get("engine"))
        if cfg.get("mode") == "dance":
            refs = load_skill_module(cfg, "dance_reference_analysis")
            direction = refs.direction(root)
            fail_list("E_REFERENCE_DIRECTION", direction["issues"])
            fail_list("E_REFERENCE_VIDEO_INPUT", refs.input_errors(root, project, direction))
        # 0.17：引擎语义拆分。旧 engine / image_engine 仍写回，但 engines 是读优先权威。
        profile_mod = load_repo_module(find_skillpack_root(cfg), "engine_profile")
        profile_mod.apply(project, require_image=False)
        apply_window_plans(cfg, project, notes)
        # 开场英雄关键帧必须在 Tela 模式校验之前接线：否则 i2va/fl2va 会先因为
        # first_frame 为空而失败，模型层也看不到真实的开场首帧。
        notes.extend(apply_opening_first_frames(project, root))
        if str(project.get("engine") or "").lower() == "tela":
            notes.extend(stage_tela_native_modes(
                project, root, cfg, graphs, writes, find_skillpack_root(cfg)))
        # Current build copies the confirmed decision; it never synthesizes one.
        lock_mod = load_repo_module(find_skillpack_root(cfg), "engine_lock")
        engine_name0 = str(project.get("engine") or "").strip().lower()
        cfg_lock = cfg.get("engine_lock")
        if not lock_mod.can_run(cfg_lock)[0] or cfg_lock.get("engine") != engine_name0:
            raise BuildError("build-config.json.engine_lock 必须是当前引擎已确认的 v2 锁")
        lock = dict(cfg_lock)
        lock_mod.attach_to_project(project, lock)

        ctx_path = root / "task" / "creative_context.json"
        if ctx_path.is_file():
            try:
                ctx = read_json(ctx_path, "task/creative_context.json")
            except BuildError:
                ctx = {}
            ctx = ctx if isinstance(ctx, dict) else {}
            ex = ctx.get("execution") if isinstance(ctx.get("execution"), dict) else {}
            ctx_engine = str(ex.get("engine") or "").strip().lower()
            if ctx_engine and ctx_engine != engine_name0:
                raise BuildError(
                    f"creative_context.execution.engine={ctx_engine} 与 project.engine={engine_name0} "
                    "不一致：引擎在项目锁定后不得切换；请新建项目并重新做能力分析与导演设计")
            if ctx:
                lock_mod.attach_to_context(ctx, dict(lock, engine=engine_name0))
                writes[ctx_path] = dumps(ctx)
        project["engine_route"] = {k: route.get(k) for k in
                                   ("schema", "engine", "source", "reasons", "warnings",
                                    "gates", "tela_ready")}
        for line in route.get("reasons") or []:
            notes.append("引擎路由：" + line)
        for line in route.get("warnings") or []:
            notes.append("引擎路由警告：" + line)
        if project.get("engine") == "tela":
            # multi-checkpoint 守卫在 model-plan 解析之前执行：此时 project["model_plan"]
            # 还没赋值，不能用它判断。以 task/model-plan.json 是否存在为准。
            has_model_plan = (root / "task" / "model-plan.json").is_file()
            # Effective checkpoint/quant for `tela serve --checkpoint/--quant`.
            # 视频与图片本来就是两条主干（同一个 serve 按请求切模型，见
            # core/quality/tela-compat-matrix.md 矩阵 A），所以按节点类型分组核对：
            # 组内必须唯一，组间允许不同。合成一张表再要求唯一，会把「图片主干
            # 与视频主干不同」当成配置错误。
            cps, quantifiers = {}, {}
            for w in (cfg.get("workflows") or []):
                if not isinstance(w, dict):
                    continue
                ov = (w.get("set_inputs") or {}).get("1") or {}
                g = graphs.get(w.get("file")) or {}
                node = g.get("1") or {}
                ins = node.get("inputs") or {}
                kind = "image" if node.get("class_type") == "TelaImage" else "video"
                cp = ov.get("checkpoint") or ins.get("checkpoint")
                q = ov.get("quant") or ins.get("quant")
                if cp:
                    cps.setdefault(kind, set()).add(str(cp))
                if q:
                    quantifiers.setdefault(kind, set()).add(str(q))
            for kind, label in (("video", "视频"), ("image", "图片")):
                if len(cps.get(kind) or ()) > 1:
                    if has_model_plan:
                        notes.append(f"Tela {label}使用了多份 checkpoint，已由 model-plan "
                                     "按 Job 声明切换：" + "、".join(sorted(cps[kind])))
                    else:
                        raise BuildError(f"同一任务出现多个不兼容 Tela {label}主干 checkpoint："
                                         + "、".join(sorted(cps[kind])) + "；请统一模板/set_inputs，"
                                         "或在 task/model-plan.json 里按 Job 声明切换理由")
                if len(quantifiers.get(kind) or ()) > 1:
                    if has_model_plan:
                        notes.append(f"Tela {label}使用了多组 DiT 量化，已由 model-plan "
                                     "按 Job 声明切换：" + "、".join(sorted(quantifiers[kind])))
                    else:
                        raise BuildError(f"同一任务出现多个不兼容 Tela {label} DiT 量化："
                                         + "、".join(sorted(quantifiers[kind]))
                                         + "；checkpoint 与 quant 必须成对统一，不能只改其中一个")
            if cps.get("video"):
                project["tela_checkpoint"] = sorted(cps["video"])[0]
            if quantifiers.get("video"):
                project["tela_quant"] = sorted(quantifiers["video"])[0]
            if cps.get("image"):
                project["tela_image_checkpoint"] = sorted(cps["image"])[0]
            if quantifiers.get("image"):
                project["tela_image_quant"] = sorted(quantifiers["image"])[0]
        # ---- 连续性能力合同（规格 P0-1）--------------------------------------------
        # 五个能力标识逐条给出「引擎是否具备 / 合同是否允许 / 证据 / 缺什么」。
        # 工程声明了要哪种连续性却拿不到 → 构建失败，绝不静默换个弱能力顶替。
        engine_name = str(project.get("engine") or "").strip().lower()
        if engine_name not in ENGINES:
            raise BuildError("project.engine 未声明或非法；连续性能力合同无法在缺省引擎上计算")
        wf_name = str(project.get("video_workflow") or "")
        wf_graph = graphs.get(wf_name) or {}
        cont = load_skill_module(cfg, "continuity_capability")
        t_inputs = ((wf_graph.get("1") or {}).get("inputs") or {}) if engine_name == "tela" else None
        contract = cont.compute_capabilities(engine_name, graph=wf_graph,
                                            template_inputs=t_inputs,
                                            workflow_label=wf_name or None,
                                            transport=(cfg.get("execution_policy") or {}).get("tela_transport", "cli"))
        requested = list((cfg.get("continuity") or {}).get("request") or [])
        notices = cont.check_request(requested, contract)
        contract["notices"] = notices
        bad = [n for n in notices if n["level"] == "error"]
        if bad:
            raise BuildError("连续性请求无法满足：\n"
                             + "\n".join(f"  [{n['code']}] {n['message']}" for n in bad))
        project["continuity_capabilities"] = contract
        for n in notices:
            if n["level"] == "info":
                notes.append(f"连续性能力 {n.get('capability')}：{n['message']}")

        # ---- 参考增强与段级参考继承（配置继承，不产生产物依赖）-----------------------
        # 三件事严格分开：参考图增强（配置能力）/ 关键帧参考（槽位）/ 一镜到底（镜头设计）。
        # 继承只在配置层展开：段 N 默认继承段 N-1 的参考清单，下游可 add/remove/解除继承；
        # 自动末帧链不在这里发生；需要上一段身体状态时，用显式 runtime_refs 截帧（见连续性政策）。
        # ---- AI 模型决策（model-plan）---------------------------------------------
        # 项目锁引擎，不锁模型：AI 在 task/model-plan.json 里按 Job 选 Profile；这里只做
        # 确定性校验并把 checkpoint / quant / adapter / sampler 合并进参数账本。
        repo = find_skillpack_root(cfg)
        if mp_res is not None:
            if mp_res["engine"] != engine_name:
                raise BuildError("model-plan 与实际引擎不一致")
            writes[root / "model-plan-resolution.json"] = dumps(mp_res)
            project["model_plan"] = {
                "file": "model-plan-resolution.json",
                "engine": engine_name,
                "project_default": (mp_res.get("project_default") or {}).get("profile_id"),
                "jobs": {jid: {"profile_id": r.get("profile_id"),
                               "engine_status": r.get("engine_status")}
                         for jid, r in (mp_res.get("jobs") or {}).items()},
            }
            # 硬首帧不仅要求工作流有槽，还要求选中的模型 Profile 真能接住首帧。
            # 只查工作流会把「模板有 first_frame、模型路线却是 Ref2VA」放过去。
            default_res = mp_res.get("project_default") or {}
            for sc in project.get("scenes") or []:
                if not sc.get("first_frame"):
                    continue
                res = (mp_res.get("jobs") or {}).get(str(sc.get("id"))) or default_res
                cap = (res.get("capabilities") or {}).get("first_frame_anchor")
                if cap is not None and str(cap) != "native":
                    raise BuildError(
                        f"段 {sc.get('id')}: 已声明 first_frame，但 model-plan 选的 "
                        f"{res.get('profile_id')} 的 first_frame_anchor={cap!r}，"
                        "不是 native；请换 fl2va/i2va 的原生首帧 Profile，"
                        "或把开场图改成普通参考图")
            default_id = (mp_res.get("project_default") or {}).get("profile_id")
            override_ids = list((mp_res.get("jobs") or {}).keys())
            notes.append(
                f"模型决策：项目默认 {default_id or '未指定'}；"
                + (f"Job 单独覆盖 {', '.join(override_ids)}" if override_ids else "无 Job 单独覆盖")
            )
        notes.extend(apply_reference_resolution(cfg, project, root, engine_name, wf_graph, writes, graphs))
        # Validate the actual resolved input order, not merely declared image roles.
        import entry_preparation as ep
        rr = writes.get(root / REFERENCE_RESOLUTION_FILE)
        fail_list("首帧准备实际绑定失败：",
                  ep.binding_errors(root, cfg["mode"], project,
                                    resolution=json.loads(rr) if rr else None))

        # ---- 全参数账本（规格 P0-2）------------------------------------------------
        # 四层覆盖（Run > Job > Target > 项目默认 > 引擎默认）解析成「本次实际生效参数」，
        # 落到真实工作流上，并写出生效快照；映射对不上真实节点/字段 → 构建失败。
        ledger_cfg = cfg.get("parameters")
        resolved = None
        seg_with = 0
        if isinstance(ledger_cfg, dict):
            pl = load_skill_module(cfg, "parameter_ledger")
            ej = load_skill_module(cfg, "effective_job")
            job_snapshots = {}
            # Resolve all Jobs before mutating any shared/base graph.
            for sc in project.get("scenes") or []:
                jid = str(sc.get("id"))
                job_wf = sc.get("video_workflow") or wf_name
                job_graph = graphs.get(job_wf)
                if job_graph is None and job_wf and job_wf != wf_name:
                    job_graph = read_json(root / job_wf, f"段 {jid} 的工作流")
                try:
                    compiled = ej.compile_job(pl, ledger_cfg, engine_name, jid, job_graph,
                                              strict=decision_gate is not None)
                    profile = ((mp_res.get("jobs") or {}).get(jid) or mp_res.get("project_default")) if mp_res else None
                    if engine_name == "tela":
                        binding_issues = ej.tela_profile_errors(profile, compiled["graph"])
                        if binding_issues:
                            raise ValueError("; ".join(binding_issues))
                except Exception as exc:
                    raise BuildError(f"段 {jid} ({job_wf}) 参数编译失败：{exc}") from exc
                sc_params = compiled["parameters"]
                if sc_params:
                    sc["parameters"] = sc_params
                    seg_with += 1
                else:
                    sc.pop("parameters", None)
                job_snapshots[jid] = {"workflow": job_wf, "parameters": sc_params,
                                      "effective_sha256": ej.effective_fingerprint(sc_params),
                                      "issues": compiled["issues"]}
            try:
                base_parameters = ej.compile_job(pl, ledger_cfg, engine_name, None, wf_graph,
                                                 strict=decision_gate is not None)
            except Exception as exc:
                raise BuildError(f"项目默认参数编译失败：{exc}") from exc
            resolved, issues = base_parameters["resolved"], base_parameters["issues"]
            new_graph = base_parameters["graph"]
            changed = [f"{row['mapping']['node']}.{row['mapping']['field']}"
                       for row in base_parameters["parameters"].values()
                       if wf_graph[str(row["mapping"]["node"])]["inputs"][row["mapping"]["field"]] != row["value"]]
            if new_graph != wf_graph and wf_name:
                wf_graph.clear()
                wf_graph.update(new_graph)
                writes[root / wf_name] = dumps(wf_graph)
                for wf in cfg.get("workflows") or []:
                    if wf.get("file") == wf_name:
                        for alias in wf.get("aliases") or []:
                            writes[root / alias] = dumps(wf_graph)
            if engine_name == "tela":
                ins = wf_graph["1"]["inputs"]
                project["tela_checkpoint"] = ins.get("checkpoint")
                project["tela_quant"] = ins.get("quant")
            snap = pl.snapshot(resolved, engine_name, issues=issues, changed=changed)
            snap["jobs"] = job_snapshots
            writes[root / "parameter-snapshot.json"] = dumps(snap)
            project["parameter_snapshot"] = {
                "file": "parameter-snapshot.json",
                "effective_sha256": snap.get("effective_sha256"),
                "params": {pid: {"value": e.get("value"), "source": e.get("source")}
                           for pid, e in (snap.get("params") or {}).items()},
            }

        # ---- 模型 / LoRA 清单与动态参数描述（规格 P1）--------------------------
        # 目录来自真实来源，一处都不猜：Tela = 包内单节点模板的真实输入槽 + 本机
        # 已装权重；ComfyUI = 真实 API 工作流里的 Loader / 采样节点 + 本机模型目录。
        # 账本里的参数逐条对目录：未知参数 → 警告；值不在已装清单 / 枚举之外 → 构建失败。
        repo = find_skillpack_root(cfg)
        mc = load_repo_module(repo, "model_catalog")
        pc = load_repo_module(repo, "parameter_catalog")
        models_cat = mc.build_catalog(
            engines=(engine_name,),
            project_dir=root,
            models_dir=(cfg.get("execution_policy") or {}).get("tela_models") or None)
        definitions = (ledger_cfg or {}).get("definitions") if isinstance(ledger_cfg, dict) else None
        catalog = pc.build_parameter_catalog(
            models_cat, engine=engine_name,
            template_inputs=t_inputs if engine_name == "tela" else None,
            graph=wf_graph if engine_name != "tela" else None,
            definitions=definitions)
        if resolved:
            pc.overlay_resolved(catalog, resolved)
        cat_issues = pc.validate_against_catalog((resolved or {}).get("params") or {}, catalog)
        cat_errs = [i for i in cat_issues if i["level"] == "error"]
        if cat_errs:
            raise BuildError("参数与目录不一致：\n"
                             + "\n".join(f"  [{i['code']}] {i['message']}" for i in cat_errs))
        for i in cat_issues:
            if i["level"] == "warning":
                notes.append(f"参数目录：{i['message']}")
        writes[root / "parameter-catalog.json"] = dumps(catalog)
        writes[root / "model-catalog.json"] = dumps(models_cat)
        project["parameter_catalog"] = {
            "file": "parameter-catalog.json",
            "engine": engine_name,
            "parameters": len(catalog.get("parameters") or []),
            "loras": len(catalog.get("loras") or []),
            # 段级 parameters 只收「有节点映射的 Job 覆盖」。工作流没有可配枚举节点
            # 或全片同值时，段级自然为空——这是「无处可填」，不是账本缺失，写清楚免得被当缺口。
            "segment_parameters": segment_parameter_scope(
                len(project.get("scenes") or []), seg_with),
        }
        project["model_catalog"] = {"file": "model-catalog.json", "engine": engine_name}

        # copy 必须先算出来：它写的目标文件在 precheck 眼里是「本工程会产出」的路径。
        # 反过来（先 precheck 后 copy）会让任何「音频放 task/、靠 copy 落进 segments/audio」
        # 的新工程首建就报 audio_file 文件不存在。
        copies = []
        for c in cfg.get("copy") or []:
            try:
                found = sorted(p for p in root.glob(c["from"]) if p.is_file())
            except (ValueError, NotImplementedError) as e:
                raise BuildError(f"copy 的 from 不合法（{c['from']}）：{e}")
            if not found:
                raise BuildError(f"copy 没有匹配到文件：{c['from']}")
            copies += [(p, root / c["to"] / p.name) for p in found]

        produced = {f"segments/{x.get('id')}.mp4" for x in project.get("scenes") or []}
        for _, dst in copies:
            try:
                produced.add(dst.relative_to(root).as_posix())
            except ValueError:
                produced.add(dst.as_posix())
        rr = writes.get(root / REFERENCE_RESOLUTION_FILE)
        if rr:
            produced.update(e["file"] for row in json.loads(rr)["segments"].values()
                            for e in row["references"] if e.get("status") == "pending"
                            and e.get("type") == "generated_video_frame")
        pre_warns = precheck_warnings(project, graphs, root, "project")
        for w in pre_warns:
            print(f"WARN {w}")
        notes.extend(f"预检提示：{w}" for w in pre_warns)
        fail_list("预检失败：", precheck(project, graphs, root, "project", produced=produced, cfg=cfg))
        variants = build_variants(cfg, project, graphs, root, extra_produced=produced)

        # ComfyUI 工程：本机装了 Tela 就顺带把 Tela 方案补齐，产出同时兼容两种引擎。
        tela_view = None
        if project.get("engine") != "tela" and decision_gate is None:
            # Legacy, unmanaged export only. A managed DICI project is locked to
            # its selected engine; do not emit an unreviewed alternate engine view.
            pack = find_skillpack_root(cfg)
            tela_probe = probe_tela_available(pack)
            if tela_probe.get("ok"):
                # 模板参数覆盖只认单工作流工程：多份 workflows 各自的 set_inputs
                # 落到同一份单节点模板上会互相覆盖，那属于没定义的行为。
                wfs = [w for w in (cfg.get("workflows") or []) if isinstance(w, dict)]
                over = (wfs[0].get("set_inputs") or {}) if len(wfs) == 1 else {}
                notes.extend(stage_tela_dual_engine(project, root, writes, pack, tela_probe,
                                                   ledger_cfg=cfg.get("parameters"),
                                                   overrides=over))
                tela_view = tela_probe
                print(f"  检测到 Tela 可用：已同时生成 {TELA_PROJECT_NAME}"
                      f"（checkpoint={tela_probe['checkpoint']} / quant={tela_probe['quant']}）")
            elif tela_probe.get("installed"):
                notes.append("检测到 Tela 已安装，但没有可自动选用的 Ref2VA 权重，未生成 Tela 视图："
                             + str(tela_probe.get("error") or "见 tools/tela_env.py resolve-ref2va"))
            else:
                notes.append("未检测到 Tela（" + str(tela_probe.get("reason")) + "），只生成 ComfyUI 方案")
        project["engine_policy"] = engine_policy_for(project, tela_view, cfg)
        writes[root / "project.json"] = dumps(project)
        writes[root / "video-job-spec.json"] = dumps(video_job_spec(project, tela_view))
        for path, vp in variants:
            writes[path] = dumps(vp)
        if project.get("engine") == "tela":
            # Tela：地址是 tela serve 的监听地址；可执行文件与工作目录由本机环境决定，
            # 用 tools/tela_env.py check 探测后填写，不要照抄任何机器路径
            windowed = [sc for sc in (project.get("scenes") or [])
                        if (sc.get("render_strategy") == "windowed_long_video")]
            if windowed:
                # per-Job 窗口参数走 CLI；server 通道无法按请求生效，execution-policy 不伪装。
                serve_args = ""
            else:
                # server 通道只能 single_pass：启动参数取本工程最长段的真实帧数，
                # 缺 window_plan 时按 17j+5 网格现算，不再回落到历史 384 帧。
                tw = load_repo_module(find_skillpack_root(cfg), "tela_window_plan")
                fps = int((project.get("output") or {}).get("fps") or 24)

                def _needed_frames(sc: dict) -> int:
                    wp = sc.get("window_plan") if isinstance(sc.get("window_plan"), dict) else {}
                    if wp.get("frames"):
                        return int(wp["frames"])
                    try:
                        return tw.frames_from_seconds(float(sc.get("seconds") or 0), fps)
                    except (TypeError, ValueError):
                        return tw.SINGLE_PASS_MAX_FRAMES

                max_frames = max([_needed_frames(sc) for sc in (project.get("scenes") or [])]
                                 or [tw.SINGLE_PASS_MAX_FRAMES])
                serve_args = f"--window-frames {max_frames} --window-rope global --allow-local-paths"
            policy = {"tela_base_url": "http://127.0.0.1:8791", "base_url": "",
                      "interactive_fallback": False,
                      # 默认 cli：一图一段一进程，同步返回，不需要预先起 tela serve。
                      # 默认 server 会让新工程第一次跑就失败（tela serve 不可达），
                      # 2026-12-11 在 motion_transfer 工程实测踩到；需要常驻服务时
                      # 在 build-config.execution_policy 里显式写 server。
                      "tela_transport": "cli",
                      "tela_bin": os.environ.get("TELA_BIN", ""), "tela_workdir": "",
                      # 窗口参数按本工程真实 Job 计划生成；windowed 工程的逐 Job 参数由
                      # Runner 追加到 `tela render`，不写 serve 启动参数冒充生效。
                      "tela_serve_args": serve_args,
                      "tela_vram_budget": (tela_view or {}).get("vram_budget") or "auto",
                      "tela_text_quant": (tela_view or {}).get("tela_text_quant") or "",
                      "tela_vram_detected": bool((tela_view or {}).get("vram_detected")),
                      # 官方超分：默认关闭；开启后由 Runner 在合并完成后调用 Tela --upscaler。
                      "upscale": {"enabled": False, "route": "relayvsr", "scale": 2.0},
                      # Tela 0.5.23+ 优化默认交给 Runner 按版本/镜头形态裁决；off 可逐项关闭。
                      "tela_spectral": "auto",
                      "tela_step_cache": "auto",
                      "tela_video_codec": "auto",
                      "tela_video_preset": "p4",
                      "tela_models": ""}
        else:
            policy = {"base_url": "http://127.0.0.1:8188", "auto_discovery": True,
                      "interactive_fallback": True, "extra_candidates": [],
                      "comfy_input_dir": "", "comfy_output_dir": "",
                      "upscale": {"enabled": False, "route": "relayvsr", "scale": 2.0}}
            if tela_view:
                # Tela 地址与 ComfyUI base_url 分开：Tela 视图不能继承 8188。
                policy.update({"tela_base_url": "http://127.0.0.1:8791",
                               "tela_transport": "cli",
                               "tela_bin": os.environ.get("TELA_BIN", ""),
                               "tela_serve_args": "--window-frames 362 --window-rope global --allow-local-paths",
                               "tela_vram_budget": (tela_view or {}).get("vram_budget") or "auto",
                               "tela_text_quant": (tela_view or {}).get("tela_text_quant") or "",
                               "tela_spectral": "auto",
                               "tela_step_cache": "auto",
                               "tela_video_codec": "auto",
                               "tela_video_preset": "p4",
                               "tela_models": tela_view.get("models_dir") or "",
                               "tela_project": TELA_PROJECT_NAME})
        policy.update(cfg.get("execution_policy") or {})
        # 示例里 tela_bin 故意留空（机器路径不进仓库），所以「留空」必须回落到
        # TELA_BIN，而不是把空串当成结论写进 policy —— 否则 cli 通道永远找不到二进制。
        if policy.get("tela_transport") == "cli" and not policy.get("tela_bin"):
            policy["tela_bin"] = os.environ.get("TELA_BIN", "")
        writes[root / "execution-policy.json"] = dumps(policy)

        if decision_gate is not None:
            issues = decision_gate.check_compiled(root, project, graphs, writes)
            if issues:
                raise BuildError("\n".join(issues))
            try:
                writes[root / decision_gate.RECEIPT] = dumps(decision_gate.make_receipt(root, writes, graphs, copies))
            except Exception as exc:
                raise BuildError(f"capability execution receipt: {exc}") from exc
        for n in notes:
            print("  note: " + n)
        check_tela_models_before_writing(project, find_skillpack_root(cfg), root, writes)
        print(f"  段 {len(scenes)} 个，共 {sum(float(s['seconds']) for s in scenes):g}s："
              + "、".join(f"{s['id']}={s['seconds']:g}s" for s in scenes))
        print(f"  将写入 {len(writes)} 个文件，复制 {len(copies)} 个文件")
        for p in writes:
            print("    " + p.relative_to(root).as_posix())
        for src, dst in copies:
            print(f"    {src.relative_to(root).as_posix()} -> {dst.relative_to(root).as_posix()}")
        if args.dry_run:
            print("DRY-RUN OK: 未写入任何文件")
            return 0

        # 运行层校验必须在写盘后做（校验器读 project.json），但失败时不能留下
        # 一份“看起来可启动”的工程：先备份所有目标文件，任一校验失败即整体回滚。
        targets = list(writes.keys()) + [dst for _, dst in copies]
        backup: dict[Path, bytes | None] = {
            p: (p.read_bytes() if p.is_file() else None) for p in targets
        }
        try:
            for src, dst in copies:
                if src.resolve() == dst.resolve():
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(src.read_bytes())
            for path, text in writes.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                with open(path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(text)
            check_workflow_inputs(cfg, root, scenes)
            run_validators(cfg, find_skillpack_root(cfg), root)
            # Human-readable summaries stay on demand (CLI) and are not project artifacts.
        except BaseException:
            for path, old in backup.items():
                if old is None:
                    path.unlink(missing_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(old)
            print("BUILD ROLLED BACK: 校验失败，已恢复构建前的工程文件")
            raise
        print("BUILD OK")
        return 0
    except BuildError as e:
        print("BUILD FAILED: " + str(e))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
