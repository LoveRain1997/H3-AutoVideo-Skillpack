#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H3 任务构建模板（从 skill 的 templates/build.py 原样复制到 task/build.py，禁止手改）。

架构边界
- 本脚本只做「把 AI 已经定好的配置落盘 + 静态校验」，不做任何创作决策。
- 输入：task/build-config.json（AI 写）以及它引用的文件
        （提示词、导演计划 / 切段清单 / 分段计划、API 工作流、参考图、音频切片）。
- 输出：workflow*.api.json、project.json、execution-policy.json、全部提示词合并.md，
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
    python task/build.py [--config task/build-config.json] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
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
SCENE_KEY_ORDER = ("id", "prompt", "seconds", "shots", "ref_assets", "ref_files", "audio_file",
                   "lyrics_file", "lyrics_reviewed", "video_ref", "source_start", "source_range",
                   "video_workflow", "video_map", "seed", "file")
SCENE_FIXED = frozenset(("id", "prompt", "seconds", "file"))      # 只由装配逻辑决定
SCENE_SETTABLE = frozenset(SCENE_KEY_ORDER) - SCENE_FIXED         # defaults / when / derive / overrides 可写
OUTPUT_CLASSES = ("SaveVideo", "SaveImage", "SaveAnimatedWEBP", "SaveAnimatedPNG",
                  "SaveAUDIO", "VHS_VideoCombine")
TELA_OUTPUT_CLASSES = ("TelaVideo", "TelaImage")   # Tela 单节点参数模板的节点类型（engine=tela）
ENGINES = ("comfyui", "tela")
SKILLPACK_URL = "skillpack://"                    # workflows[].source 引用包内文件的写法
PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)(?::([A-Za-z_][A-Za-z0-9_]*))?\}")
PIC_REF = re.compile(r"<Picture\s*(\d+)>", re.I)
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

def find_skillpack_root(cfg: dict) -> Path:
    """校验器在 skill 仓库里。顺序：配置 > 环境变量 > DSH skill 目录的标记文件。"""
    dirs: list[Path] = []
    if cfg.get("skillpack_root"):
        dirs.append(Path(cfg["skillpack_root"]))
    if os.environ.get("H3_SKILLPACK_ROOT"):
        dirs.append(Path(os.environ["H3_SKILLPACK_ROOT"]))
    home = Path.home()
    skill_roots = [home / ".dsh" / "skills"]
    for env in ("DSH_SKILLS_DIR", "DSH_SKILL_ROOT", "DSH_HOME"):
        if os.environ.get(env):
            skill_roots.append(Path(os.environ[env]) / "skills")
    for sr in skill_roots:
        mark = sr / "h3-autovideo-skillpack" / "SKILLPACK_ROOT"
        if mark.is_file():
            p = Path(mark.read_text(encoding="utf-8").strip())
            if p.is_dir():
                dirs.append(p)
    for d in dirs:
        if (d / "tools" / "validate_prompts.py").is_file():
            return d
    raise BuildError(
        "找不到 skill 仓库（需要其中的 tools/validate_prompts.py）。"
        "请在 build-config.json 里写 skillpack_root，或设置环境变量 H3_SKILLPACK_ROOT，"
        "指向含 runner/ 与 tools/ 的仓库根目录")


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


def prepare_workflows(cfg: dict, root: Path):
    """返回 (graphs, writes, notes)。graphs: {文件名: 处理后的图}；writes: {Path: 文本}。"""
    graphs, writes, notes = {}, {}, []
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
        graph = json.loads(json.dumps(base))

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

def read_prompt(path: Path, sid: str) -> str:
    """只取分隔标记之后的英文正文；标记之前的中文设计说明不进提示词。"""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise BuildError(f"段 {sid} 的提示词文件不存在：{path}")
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
        for scene in doc.get("scenes") or []:
            for jb in scene.get("jobs") or []:
                # drama-director-plan/v1 uses job_id/duration_seconds; legacy
                # v1-v3 plans used id/seconds - both shapes are read here.
                items.append({"id": jb.get("job_id") or jb.get("id"),
                              "seconds": jb.get("duration_seconds", jb.get("seconds")),
                              "shots": int(jb.get("shots", 1) or 1)})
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


def assemble_scenes(cfg: dict, root: Path) -> list[dict]:
    sc = cfg.get("scenes") or {}
    if not isinstance(sc, dict):
        raise BuildError("scenes 应为对象")
    items = load_scene_sources(cfg, root)
    if not items:
        raise BuildError("scenes 为空：没有可生成的段")
    mode = cfg.get("mode")
    prompt_file = sc.get("prompt_file") or "prompts/seg{nn}.md"
    errs: list[str] = []
    scenes = []
    for idx, it in enumerate(items, 1):
        sid = it.get("id")
        if not sid or not isinstance(sid, str):
            raise BuildError(f"第 {idx} 个来源段缺少字符串 id：{it}")
        label = f"段 {sid}"
        variables = {**it, "id": sid, "index": idx, "nn": f"{idx:02d}",
                     "prev_id": items[idx - 2].get("id", "") if idx > 1 else ""}
        if not isinstance(it.get("seconds"), (int, float)) or isinstance(it.get("seconds"), bool):
            errs.append(f"{label}: seconds 不是数字（{it.get('seconds')!r}）")
        scene = {"id": sid, "seconds": it.get("seconds")}
        if mode == "drama" and "shots" in it:
            scene["shots"] = int(it["shots"])
        try:
            scene["prompt"] = read_prompt(root / resolve(prompt_file, variables, label, errs), sid)
        except BuildError as e:
            errs.append(str(e))
            scene["prompt"] = ""

        def put(key, value, where):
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
        scene["file"] = f"segments/{sid}.mp4"
        scenes.append({k: scene[k] for k in SCENE_KEY_ORDER if k in scene})
    ids = [s["id"] for s in scenes]
    if len(set(ids)) != len(ids):
        errs.append(f"段 id 重复：{sorted({i for i in ids if ids.count(i) > 1})}")
    fail_list("段装配失败：", errs)
    return scenes


# ---------------------------------------------------------------- 工程文件

def resolve_output(out: dict, caps: dict = None) -> dict:
    """output 落盘前的解析（R1）：清晰度档 → MP 值，并补来源标注（R7）。

    档位与显式 megapixels 只能留一个：两个都写且不一致即报错，不静默取其一。
    """
    o = dict(out or {})
    qp = o.get("quality_profile")
    if qp is not None:
        qp = str(qp).strip().lower()
        if qp not in QUALITY_PROFILES:
            raise BuildError(f"output.quality_profile 只能是 {' / '.join(QUALITY_PROFILES)}，实际 {qp!r}")
        o["quality_profile"] = qp
        mp = o.get("megapixels")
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
    every = rest.get("every", 3)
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


def build_project(cfg: dict, scenes: list[dict]) -> dict:
    mode = cfg.get("mode")
    engine = cfg.get("engine") or "comfyui"
    if engine not in ENGINES:
        raise BuildError(f"engine 只能是 comfyui 或 tela，实际 {engine!r}")
    for key in ("video_workflow", "video_map"):
        if not cfg.get(key):
            raise BuildError(f"配置缺少 {key}")
    for key in ("video_map", "image_map"):
        if not isinstance(cfg.get(key) or {}, dict):
            raise BuildError(f"{key} 应为对象")
    features = {"music_sync": mode == "dance", "dance_choreography": mode == "dance",
                "dialogue_lipsync": False}          # 与 Runner 的 resolve_features 同默认值
    for k, v in (cfg.get("features") or {}).items():
        if isinstance(v, bool):
            features[k] = v
    project = {"mode": mode}
    if engine != "comfyui":
        project["engine"] = engine                  # 缺省引擎不写进 project.json（Runner 同样缺省 comfyui）
    for key in ("server", "timeout_s", "poll_s", "source_video"):
        if key in cfg:
            project[key] = cfg[key]
    project["image_workflow"] = cfg.get("image_workflow", "")
    project["video_workflow"] = cfg["video_workflow"]
    project["image_map"] = cfg.get("image_map") or {}
    project["video_map"] = cfg["video_map"]
    project["defaults"] = cfg.get("defaults") or {}
    project["output"] = resolve_output(cfg.get("output") or {}, cfg.get("capabilities") or {})
    project["features"] = features
    project["capabilities"] = cfg.get("capabilities") or {}
    project["user_options"] = cfg.get("user_options") or {}
    project["assets"] = cfg.get("assets") or []
    for key in ("max_segment_seconds",):
        if key in cfg:
            project[key] = cfg[key]
    project["scenes"] = scenes
    project["merged_file"] = cfg.get("merged_file", "output/merged.mp4")
    project["runtime"] = resolve_runtime(cfg, scenes)
    for k, v in (cfg.get("extra_project_keys") or {}).items():
        if k in project:
            raise BuildError(f"extra_project_keys 里的 {k} 已由模板生成，请在对应配置项里改")
        project[k] = v
    return project


def precheck(project: dict, graphs: dict, root: Path, label: str, produced=None) -> list[str]:
    """Runner 提交前预检的同款规则，提前到构建期；另加 Runner 会静默放过的情况。

    produced: 这些路径视为「运行时会由本工程的其他段产出」，可以暂不存在；缺省按 scenes 推算。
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
    engine = project.get("engine") or "comfyui"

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

    def must_exist(rel, where):
        p = Path(rel)
        if not (p if p.is_absolute() else root / p).is_file():
            errs.append(f"{label}: {where} 文件不存在：{rel}")

    maxs = float(project.get("max_segment_seconds", 15) or 15)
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
    for sc in scenes:
        sid = sc.get("id", "?")
        w = f"{label} 段 {sid}"
        sec = sc.get("seconds")
        if not isinstance(sec, (int, float)) or isinstance(sec, bool) or not (0.4 < float(sec) <= maxs):
            errs.append(f"{w}: seconds={sec!r} 越界（应在 (0.4, {maxs:g}] 内）")
        if not str(sc.get("prompt") or "").strip():
            errs.append(f"{w}: prompt 为空")
        refs = list(sc.get("ref_assets") or [])
        for r in refs:
            if r not in asset_ids:
                errs.append(f"{w}: 引用了未定义的资产 {r}")
        files = list(sc.get("ref_files") or [])
        for f in files:
            must_exist(f, f"段 {sid}.ref_files")
        for key in ("audio_file", "lyrics_file"):
            if sc.get(key):
                must_exist(sc[key], f"段 {sid}.{key}")
        ref = sc.get("video_ref")
        if ref and not (root / ref).is_file() and ref not in produced:
            errs.append(f"{w}: video_ref 文件不存在，也不是本工程内其他段的产物：{ref}")
        if sc.get("audio_file") and caps.get("audio_input") == "unsupported":
            errs.append(f"{w}: 配置了 audio_file，但 capabilities.audio_input 是 unsupported")
        if sc.get("video_workflow"):
            g = graph_for(sc["video_workflow"], f"段 {sid}.video_workflow")
            mp = sc.get("video_map") or vm
            if g is not None:
                if not mp.get("prompt") or not mp.get("video_output"):
                    errs.append(f"{w}: 段级 video_map 必须含 prompt 与 video_output")
                check_map_against_graph(mp, g, f"{label} 段 {sid}.video_map", errs)
                check_res_wiring(f"段 {sid}.video_map", mp, g)
        elif sc.get("video_map") and top_graph:
            check_map_against_graph(sc["video_map"], top_graph, f"{label} 段 {sid}.video_map", errs)
            check_res_wiring(f"段 {sid}.video_map", sc["video_map"], top_graph)
        n_pics = len(files) + len(refs)
        vi = (sc.get("video_map") or vm).get("video_input")
        if engine == "tela" and (sc.get("video_ref") or project.get("source_video")) \
                and isinstance(vi, dict) and vi.get("field") == "chain_last_frame":
            n_pics += 1      # Tela 续接段：上一段末帧是最后一张 <Picture N>（与 validate_prompts 同口径）
        used = [int(n) for n in PIC_REF.findall(sc.get("prompt") or "")]
        if used and max(used) > n_pics:
            errs.append(f"{w}: 提示词引用了 <Picture {max(used)}>，但参考图只有 {len(files) + len(refs)} 张")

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
                            f"参考图槽——多出的图会被静默丢弃；减少参考图，或用 set_inputs 给模板加槽")

    ar_vals = (caps.get("aspect_ratio") or {}).get("values") or []
    if out.get("aspect_ratio") and ar_vals and out["aspect_ratio"] not in ar_vals:
        errs.append(f"{label}: 画幅 {out['aspect_ratio']} 不在工作流支持值 {ar_vals} 中")
    mp_val = out.get("megapixels")
    mp_caps = caps.get("megapixels") or {}
    if mp_val is not None:
        if mp_caps.get("values") and float(mp_val) not in [float(x) for x in mp_caps["values"]]:
            errs.append(f"{label}: 清晰度 {mp_val}MP 不在工作流允许值 {mp_caps['values']} 中")
        rng = mp_caps.get("range") or {}
        if rng and ((rng.get("min") is not None and float(mp_val) < float(rng["min"]))
                    or (rng.get("max") is not None and float(mp_val) > float(rng["max"]))):
            errs.append(f"{label}: 清晰度 {mp_val}MP 越界（工作流范围 {rng}）")
    fps_vals = (caps.get("fps") or {}).get("values") or []
    if out.get("fps") is not None and fps_vals and int(out["fps"]) not in [int(x) for x in fps_vals]:
        errs.append(f"{label}: FPS {out['fps']} 不在工作流允许值 {fps_vals} 中")
    lipsync = bool((project.get("features") or {}).get("dialogue_lipsync")) or str(
        (project.get("user_options") or {}).get("lipsync_policy") or "").lower() not in ("", "none", "off", "false")
    if lipsync and caps.get("dialogue_audio") == "unsupported":
        errs.append(f"{label}: 要求对白/口型，但工作流不支持音频生成（capabilities.dialogue_audio=unsupported）")
    return errs


def build_variants(cfg: dict, project: dict, graphs: dict, root: Path):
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
        inside = {f"segments/{x['id']}.mp4" for x in vp["scenes"]}
        deps = [f"段 {s['id']} 的 video_ref 依赖变体之外的段产物 {s['video_ref']}；"
                f"把它依赖的段也加进 only，或等主工程跑出该段后再跑变体"
                for s in vp["scenes"]
                if s.get("video_ref") and not (root / s["video_ref"]).is_file() and s["video_ref"] not in inside]
        fail_list(f"variants[{name}] 预检失败：",
                  precheck(vp, graphs, root, f"variants[{name}]", produced=produced) + deps)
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
    default_wf = cfg.get("video_workflow") or "workflow.api.json"
    plans = [("top", default_wf, cfg.get("video_map") or {})]
    for sc in scenes:
        vm = sc.get("video_map") or {}
        if vm:
            plans.append((sc.get("id"), sc.get("video_workflow") or default_wf, vm))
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
    # Ship the model-path gate with the task so a standalone task directory can
    # run it (start_gen.ps1 invokes it with the ComfyUI Python before main.py).
    gate_src = tools / "validate_extra_model_paths.py"
    gate_dst = root / "tools" / "validate_extra_model_paths.py"
    if not gate_src.is_file():
        raise BuildError(f"缺失启动门禁工具: {gate_src}")
    gate_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(gate_src, gate_dst)
    print(f"  复制启动门禁: {gate_dst.relative_to(root)}")
    cmds = [("validate_prompts.py project.json",
             [sys.executable, str(tools / "validate_prompts.py"), str(root / "project.json")])]
    # Director creative decisions (references/creative-decisions.md). Checked when
    # present so a written record can never ship half-filled; absence keeps legacy
    # projects building, but G4.5/G5 of dance-director requires the record.
    creative = root / "task" / "creative_decisions.json"
    if creative.is_file():
        cmds.append(("check_creative_decisions.py",
                     [sys.executable, str(tools / "check_creative_decisions.py"),
                      "--decisions", str(creative), "--project", str(root / "project.json")]))
    # Build-time lint: placeholders only; full YAML/schema/dir check runs at
    # start time via the ComfyUI Python (it owns PyYAML).
    model_cfg = root / "extra_model_paths.yaml"
    if model_cfg.is_file():
        cmds.append(("validate_extra_model_paths.py --lint-only",
                     [sys.executable, str(gate_dst), str(model_cfg), "--lint-only"]))
    if cfg.get("mode") == "drama":
        plan = root / ((cfg.get("scenes") or {}).get("file") or DEFAULT_SOURCE_FILES["director_plan"])
        if not plan.is_file() and (root / "task/director_plan.json").is_file():
            raise BuildError(
                "检测到旧版 task/director_plan.json（v1-v3）：旧计划合同已停用。"
                "先运行 python tools/migrate_legacy_plans.py migrate 迁移到 "
                "task/drama/drama-plan.json 并重新过导演评审，再构建。")
        if not plan.is_file():
            raise BuildError("mode=drama 缺少导演计划: %s" % plan)
        cmds.append(("validate_drama_director_plan.py check %s" % plan.name,
                     [sys.executable, str(tools / "validate_drama_director_plan.py"), "check",
                      str(plan), "--root", str(root)]))
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    for title, cmd in cmds:
        print(f"  运行 {title}")
        r = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
        for line in ((r.stdout or "") + (r.stderr or "")).strip().splitlines():
            print("    " + line)
        if r.returncode != 0:
            raise BuildError("构建失败：校验器报告了违规，按上面的提示改配置或提示词后重跑")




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
    # Probe resolves workflow paths relative to --project's directory, so the
    # temporary file must live in the task root (not the system temp dir).
    tmp_project = root / ".tela-model-gate-project.json"
    tmp_project.write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
    # The probe reads each scene's video_workflow from the project dir; stage
    # only those workflow files from `writes` (no project.json/policy yet).
    staged = []
    for path, text in writes.items():
        if path.suffix == ".json" and path.name != "project.json" \
           and path.name != ".tela-model-gate-project.json" and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            staged.append(path)
    try:
        cmd.append(str(tmp_project))
        policy_path = root / "execution-policy.json"
        if policy_path.is_file():
            try:
                models = (json.loads(policy_path.read_text(encoding="utf-8")) or {}).get("tela_models")
            except (OSError, ValueError):
                models = None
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
    finally:
        tmp_project.unlink(missing_ok=True)
        for path in staged:
            path.unlink(missing_ok=True)

def main() -> int:
    ap = argparse.ArgumentParser(description="H3 任务构建模板：把 build-config.json 落成工程文件并校验")
    ap.add_argument("--config", default="task/build-config.json")
    ap.add_argument("--dry-run", action="store_true", help="只校验和打印计划，不写任何文件")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    root = Path(__file__).resolve().parent.parent
    try:
        cfg = read_json(root / args.config, "--config")
        if not isinstance(cfg, dict) or cfg.get("schema") != SCHEMA_ID:
            raise BuildError(f"--config 应为对象，且 schema 为 \"{SCHEMA_ID}\"")
        if cfg.get("mode") not in MODES:
            raise BuildError(f"mode 必须是 {' / '.join(MODES)}，实际 {cfg.get('mode')!r}")

        graphs, writes, notes = prepare_workflows(cfg, root)
        scenes = assemble_scenes(cfg, root)
        project = build_project(cfg, scenes)
        if project.get("engine") == "tela":
            # Effective checkpoint for `tela serve --checkpoint`: take it from
            # each task's Tela template graph, then apply set_inputs overrides.
            cps = set()
            for w in (cfg.get("workflows") or []):
                if not isinstance(w, dict):
                    continue
                ov = ((w.get("set_inputs") or {}).get("1") or {}).get("checkpoint")
                g = graphs.get(w.get("file")) or {}
                base_cp = (((g.get("1") or {}).get("inputs") or {}).get("checkpoint"))
                cp = ov or base_cp
                if cp:
                    cps.add(str(cp))
            if len(cps) > 1:
                raise BuildError("同一任务出现多个不兼容 Tela 主干 checkpoint："
                                 + "、".join(sorted(cps)) + "；请统一模板/set_inputs")
            if cps:
                project["tela_checkpoint"] = sorted(cps)[0]
        fail_list("预检失败：", precheck(project, graphs, root, "project"))
        variants = build_variants(cfg, project, graphs, root)

        copies = []
        for c in cfg.get("copy") or []:
            try:
                found = sorted(p for p in root.glob(c["from"]) if p.is_file())
            except (ValueError, NotImplementedError) as e:
                raise BuildError(f"copy 的 from 不合法（{c['from']}）：{e}")
            if not found:
                raise BuildError(f"copy 没有匹配到文件：{c['from']}")
            copies += [(p, root / c["to"] / p.name) for p in found]

        writes[root / "project.json"] = dumps(project)
        for path, vp in variants:
            writes[path] = dumps(vp)
        if project.get("engine") == "tela":
            # Tela：地址是 tela serve 的监听地址；可执行文件与工作目录由本机环境决定，
            # 用 tools/tela_env.py check 探测后填写，不要照抄任何机器路径
            policy = {"base_url": "http://127.0.0.1:8765", "interactive_fallback": False,
                      "tela_transport": "server", "tela_bin": "", "tela_workdir": "",
                      "tela_models": ""}
        else:
            policy = {"base_url": "http://127.0.0.1:8188", "auto_discovery": True,
                      "interactive_fallback": True, "extra_candidates": [],
                      "comfy_input_dir": "", "comfy_output_dir": ""}
        policy.update(cfg.get("execution_policy") or {})
        writes[root / "execution-policy.json"] = dumps(policy)
        writes[root / cfg.get("prompts_merged_file", "全部提示词合并.md")] = "\n\n---\n\n".join(
            f"## {s['id']} · {s['seconds']:g}s\n\n{s['prompt']}" for s in scenes)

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
        print("BUILD OK")
        return 0
    except BuildError as e:
        print("BUILD FAILED: " + str(e))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
