#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H3 AutoVideo —— 舞蹈 / 短剧统一单文件 Runner（无第三方依赖，无交互任务执行）。

用法：
    python run_all.py                       # 全自动：资产图 → 分段视频 → 合成视频
    python run_all.py --check               # 只校验配置与映射，不发请求
    python run_all.py --base-url http://x   # 显式指定 ComfyUI 地址（最高优先级）
    python run_all.py --only-assets / --only-videos
    python run_all.py --no-interactive      # 服务发现失败时不询问，直接报错
    python run_all.py --silent              # 静默模式（等价 --no-interactive），供 AI 直接启动
    python run_all.py --from-seg S03 --to-seg S07   # 只跑第 3 到第 7 段（段范围）
    python run_all.py --segments S01,S05    # 只跑指定的几段
    python run_all.py --rest-every 3 --rest-minutes 10   # 每 3 段释放显存休息 10 分钟
    python run_all.py --shutdown            # 全部目标段完成且合并产物就绪后关机（默认关）

运行层参数（段范围 / 休息 / 关机 / 画幅 / 清晰度）的优先级统一为：
    启动参数 > project.json 的 runtime > 包默认值。
运行层参数不参与段指纹，段范围只决定本次提交哪几段，不改段上的提示词 / 参考图 / 音频 / 时长。

业务模式由当前编译后的 project.json 声明；视频生成受当前阶段及能力合同约束。
ComfyUI 使用用户提供或包内派生的实际 API 图。

执行引擎由已确认的 project.json.engine 决定（--engine 仅用于核对，不能覆盖）：
    comfyui  模板 = ComfyUI API 工作流，节点执行交给 ComfyUI HTTP 服务端
    tela     模板 = 单节点 Tela 参数模板（templates/tela/），由 TelaClient 转成 tela 请求
预检、指纹、状态机、续跑、合成对两个引擎完全一样；只有「怎么把填好值的模板交出去」不同。
"""
from __future__ import annotations

from typing import Any

import argparse
import array
import base64
import copy
import hashlib
import json
import math
import statistics
import mimetypes
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

def _early_project_root(argv):
    for i, item in enumerate(argv):
        if item == "--project-root" and i + 1 < len(argv):
            return argv[i + 1]
        if item.startswith("--project-root="):
            return item.split("=", 1)[1]
    return None


BASE = Path(os.environ.get("H3AV_PROJECT_ROOT") or _early_project_root(sys.argv)
            or Path(__file__).resolve().parent).expanduser().resolve()
SKILLPACK_ROOT = Path(__file__).resolve().parents[1]
STATE_FILE = BASE / ".run_state.json"
# Generation-time director intent provenance, stamped into .run_state.json so
# film review can distinguish "intent used at generation" from "current master".
_GEN_INTENT_PROVENANCE = None
LOG_FILE = BASE / "run.log"
POLICY_FILE = BASE / "execution-policy.json"


def log(msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception as ex:
        try:
            print(f"[log unavailable: {type(ex).__name__}: {ex}] {line}",
                  file=sys.stderr, flush=True)
        except Exception:
            pass


def fail(msg: str) -> None:
    log("ERROR " + msg)
    raise RuntimeError(msg)


class EngineJobGone(RuntimeError):
    """任务在引擎服务端已不存在（服务重启 / 队列清理 / history 过期），产物从未落盘：
    重新提交不会重复烧显卡。CF 与 Tela 共用这一信号；run_one 凭 lost=True 写回可自愈状态，
    下次运行自动重投该段，而不是中止整条流水线。"""
    lost = True


class TaskStopped(Exception):
    """TaskController 的 stop 请求：在段边界退出，不伪装成生成失败。"""


def _task_state_file() -> Path | None:
    raw = os.environ.get("H3AV_TASK_STATE")
    return Path(raw) if raw else None


def _atomic_write_text(path: Path, text: str, *, encoding: str = "utf-8",
                       newline: str | None = None) -> None:
    """同目录进程唯一临时文件 + 原子替换，失败时不留下半截目标文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp",
                                    dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline=newline) as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass


def _write_json_atomic(path: Path, data, *, indent: int = 2, default=None) -> None:
    _atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=indent, default=default) + "\n")


def _task_update(**fields) -> None:
    """只更新 TaskController 给的状态文件；没有 task 环境时是 no-op。"""
    path = _task_state_file()
    if not path or not path.is_file():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    data.update(fields)
    data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    try:
        _atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8", newline="\n")
    except OSError as exc:
        print(f"[task-state] update failed: {exc}", file=sys.stderr)


def _task_segment(segment_id: str, **fields) -> None:
    """Merge per-segment lifecycle facts into the task state file (no-op without task)."""
    path = _task_state_file()
    if not path or not path.is_file() or not segment_id:
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    segments = data.setdefault("segments", {})
    if not isinstance(segments, dict):
        segments = {}
        data["segments"] = segments
    old = segments.get(segment_id) if isinstance(segments.get(segment_id), dict) else {}
    old.update(fields)
    old["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    segments[segment_id] = old
    data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    try:
        _atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8", newline="\n")
    except OSError as exc:
        print(f"[task-state] segment update failed: {exc}", file=sys.stderr)


def _control_action() -> str:
    raw = os.environ.get("H3AV_CONTROL_FILE")
    if not raw:
        return "run"
    try:
        data = json.loads(Path(raw).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "run"
    action = str(data.get("action") or "run")
    return action if action in ("run", "pause", "stop") else "run"


def _wait_for_control() -> None:
    """段边界控制：pause 停在这里等 resume，stop 抛 TaskStopped。

    只在段与段之间检查，不在一次提交中途挂起进程——暂停也要让当前段完整落盘，
    否则会留下半截产物和无法解释的队列状态。
    """
    if not os.environ.get("H3AV_CONTROL_FILE"):
        return
    paused = False
    while True:
        action = _control_action()
        if action == "stop":
            _task_update(state="stopping", phase="stopping")
            raise TaskStopped()
        if action == "pause":
            if not paused:
                log("收到暂停请求：当前段完成后停在段边界，等待继续")
                _task_update(state="paused", phase="paused")
                paused = True
            time.sleep(0.5)
            continue
        if paused:
            log("收到继续请求：从段边界继续")
            _task_update(state="running", phase="running")
        return



# ---- Generation environment: resolve centrally, never install in Runner ----
def bootstrap_environment() -> None:
    root = SKILLPACK_ROOT
    sys.path.insert(0, str(root / "tools"))
    import runtime_paths
    state = runtime_paths.execution_environment(BASE, root=root, prepare=False)
    if not state["ok"]:
        fail("生成环境未就绪：" + state["detail"])
    target = state["python"]
    # Do not resolve venv symlinks: the lexical interpreter path determines sys.prefix.
    if len(target) == 1 and os.path.normcase(os.path.abspath(sys.executable)) == os.path.normcase(os.path.abspath(target[0])):
        return
    probe = subprocess.run([*target, "-I", "-c", "import sys;print(sys.executable)"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    if probe.returncode:
        fail("生成解释器解析失败：" + probe.stderr)
    if os.path.normcase(os.path.abspath(sys.executable)) == os.path.normcase(os.path.abspath(probe.stdout.strip())):
        return
    cmd = [*target, "-I", "-X", "utf8", str(Path(__file__).resolve()), *sys.argv[1:]]
    log("切换到已验证的生成解释器 " + probe.stdout.strip())
    sys.exit(subprocess.run(cmd, env={**os.environ, "H3_SKILLPACK_ROOT": str(root)}).returncode)


# ---- UI→API 通用转换（用户发错工作流格式时自动纠正） ----
# ---- UI→API 通用转换器（自 h3_shared/work# ---- UI→API 通用转换器（与 tools/workflow-tools/ui_to_api.py 保持一致）----
SKIP_TYPES = ("MarkdownNote", "Note")
WIDGET_TYPES = ("INT", "FLOAT", "STRING", "COMBO", "BOOLEAN", "NUMBER")
# 产物类（真正落盘）：CLI 的"有没有产物"只认这一组
PRODUCT_OUTPUT_CLASSES = ("SaveVideo", "SaveImage", "VHS_VideoCombine", "SaveAUDIO",
                          "SaveWEBM", "SaveAnimatedWEBP", "SaveAnimatedPNG",
                          "Save Image (LoraManager)", "SaveImageAdvanced")
# 预览类在 ComfyUI 里也是 output_node；漏掉会让整张图在孤儿剪除阶段被清空
# （nunchaku 示例只有 PreviewImage）
PREVIEW_OUTPUT_CLASSES = ("PreviewImage", "PreviewAny", "PreviewAudio",
                          "ModelPreviewOverrideKJ", "NF_PreviewSelector")
OUTPUT_CLASSES = PRODUCT_OUTPUT_CLASSES + PREVIEW_OUTPUT_CLASSES
# UI 专用 widget（按钮/分隔条/预览/前端种子控制），前端 API 导出也不包含它们
UI_ONLY_WIDGETS = ("divider", "➕", "🎲", "upload", "videopreview",
                   "control_after_generate", "USE_LAST_SEED")


def _is_ui_only_widget(name: str) -> bool:
    if "HeaderWidget" in name:
        return True
    return name.startswith(UI_ONLY_WIDGETS)


def _type_ok(declared, value) -> bool:
    """名字型 widget 值是否与 INPUT_TYPES 声明的类型相符。

    老工作流的 `widgets_values_named` 可能按旧版 widget 顺序写入（例如把
    `merge_loras` 存成了 LoRA 语法字符串）。类型不符就不能采信，否则会把
    值搬到错误的输入上。
    """
    if value is None:
        return True
    t = str(declared or "").upper()
    if t == "BOOLEAN":
        return isinstance(value, bool)
    if t in ("INT", "FLOAT", "NUMBER"):
        # 前端有些开关型 widget 声明成 INT 却存 bool（LoraManager Save Image 的
        # webp_method/jpeg_subsampling），值本身没歧义，不能当错位处理。
        return isinstance(value, (int, float))
    if t == "STRING":
        return isinstance(value, str)
    if t in ("AUTOCOMPLETE_TEXT_LORAS",):
        return isinstance(value, str)
    if t == "LORAS":
        return (isinstance(value, list)
                or (isinstance(value, dict) and isinstance(value.get("__value__"), list))
                or isinstance(value, str))
    return True


def _restore_named_widgets(node: dict, inputs: dict) -> list[str]:
    """纯 widget 节点（widget 未转连线、无 inputs 条目）的值不会被上面循环发出，
    服务端会落到类默认值——UNET/CLIP/VAE 文件名、LoRA 清单、prompt 全丢。
    这里按前端导出语义补回 widgets_values_named 里缺失的键；已连线/已发出的键不动。"""
    named = node.get("widgets_values_named")
    if not isinstance(named, dict):
        return []
    restored = []
    for k, v in named.items():
        if k in inputs or _is_ui_only_widget(k) or v is None:
            continue
        inputs[k] = v
        restored.append(k)
    return restored


def is_ui_format(doc: Any) -> bool:
    """ComfyUI 界面格式侦测：{nodes:[…], links:[…]}（API 格式是 {nid:{…}} 字典）。"""
    return (isinstance(doc, dict) and isinstance(doc.get("nodes"), list)
            and "links" in doc)


class _Scope:
    __slots__ = ("prefix", "nodes", "links", "io_in", "io_out", "children")

    def __init__(self, prefix, nodes, links, io_in, io_out):
        self.prefix = prefix          # 顶层 ''，子图 '71_' 等
        self.nodes = nodes            # id -> raw node
        self.links = links            # lid -> (o, osl, t, tsl, typ)
        self.io_in = io_in            # None 或 [('const',v)|('edge',pscope,o,osl,typ)|(None,)]
        self.io_out = io_out          # None 或 {slot:(origin_id, origin_slot)}
        self.children = {}            # inst_nid -> _Scope


def _norm_links(raw):
    out = {}
    for l in raw:
        if isinstance(l, list):
            lid, o, osl, t, tsl, typ = l[:6]
        else:
            lid = l["id"]; o = l["origin_id"]; osl = l["origin_slot"]
            t = l["target_id"]; tsl = l["target_slot"]; typ = l.get("type")
        out[lid] = (o, osl, t, tsl, typ)
    return out


def _build_scope(parent: _Scope, inst_node: dict, prefix: str,
                 subgraphs: dict, warns: list) -> _Scope:
    sg = subgraphs[inst_node["type"]]
    links = _norm_links(sg.get("links", []))
    nodes = {n["id"]: n for n in sg.get("nodes", [])}
    sg_inputs = sg.get("inputs", [])
    inst_inputs = inst_node.get("inputs", [])
    inst_by_name = {i["name"]: i for i in inst_inputs}
    wv = inst_node.get("widgets_values") or []
    io_in, wi = [], 0
    for sg_in in sg_inputs:
        ii = inst_by_name.get(sg_in["name"])
        if ii is None:
            io_in.append((None,)); continue
        if ii.get("link") is not None:
            if str(sg_in.get("type")) in WIDGET_TYPES:
                wi += 1  # 已连线 widget 仍占槽位（值被连线覆盖）
            o, osl, _, _, typ = parent.links[ii["link"]]
            io_in.append(("edge", parent, o, osl, typ))
        elif str(sg_in.get("type")) in WIDGET_TYPES:
            io_in.append(("const", wv[wi] if wi < len(wv) else None))
            wi += 1
        else:
            io_in.append((None,))
    if wi != len(wv):
        warns.append(f"子图实例 {inst_node.get('id')} widget 值 {len(wv)} / 消费 {wi}（已按结构对齐）")
    io_out = {}
    for lid, (o, osl, t, tsl, typ) in links.items():
        if t == -20:
            io_out[tsl] = (o, osl)
    return _Scope(prefix, nodes, links, io_in, io_out)


def _resolve(scope: _Scope, nid, slot, typ=None, seen=(), subgraphs: dict | None = None):
    """输出 (nid,slot) 的值 → ('const',v) | ('ref', flat_id, flat_slot) | None。"""
    subgraphs = subgraphs or {}
    key = (id(scope), nid, slot)
    if key in seen:
        return None
    if nid == -10:
        if scope.io_in is None or slot >= len(scope.io_in):
            return None
        spec = scope.io_in[slot]
        if spec[0] == "const":
            return ("const", spec[1])
        if spec[0] == "edge":
            _, ps, o, osl, t = spec
            return _resolve(ps, o, osl, t, seen + (key,), subgraphs)
        return None
    node = scope.nodes.get(nid)
    if node is None:
        return None
    t = node.get("type")
    if t in subgraphs:  # 嵌套实例：取其子 scope 的 io_out
        child = scope.children.get(nid)
        if child is None:
            child = _build_scope(scope, node, scope.prefix + str(nid) + "_",
                                 subgraphs, _scope_warns)
            scope.children[nid] = child
        src = child.io_out.get(slot)
        if not src:
            return None
        return _resolve(child, src[0], src[1], typ, seen + (key,), subgraphs)
    if node.get("mode") == 4:  # bypass 穿透
        for inp in node.get("inputs", []):
            if (typ is None or inp.get("type") == typ) and inp.get("link") is not None:
                o, osl, _, _, _ = scope.links[inp["link"]]
                return _resolve(scope, o, osl, typ, seen + (key,), subgraphs)
        return None
    if node.get("type") == "Reroute":  # 前端接线柱：后端没有这个节点，必须穿透
        for inp in node.get("inputs", []):
            if inp.get("link") is not None:
                o, osl, _, _, t2 = scope.links[inp["link"]]
                return _resolve(scope, o, osl, t2 or typ, seen + (key,), subgraphs)
        return None
    return ("ref", scope.prefix + str(nid), slot)


_scope_warns: list = []


def ui_to_api(doc: dict) -> tuple[dict, list[str]]:
    """界面格式 → API 图。返回 (api_graph, warnings)。"""
    global _scope_warns
    _scope_warns = warns = []
    subgraphs = {sg["id"]: sg for sg in
                 (doc.get("definitions") or {}).get("subgraphs", [])}

    top_nodes = {}
    for n in doc.get("nodes", []):
        n = dict(n)
        top_nodes[n["id"]] = n
    top = _Scope("", top_nodes, _norm_links(doc.get("links", [])), None, None)

    # 收集全部 scope（含嵌套）
    all_scopes = [top]
    stack = [top]
    while stack:
        s = stack.pop()
        for inid, inode in s.nodes.items():
            if inode.get("type") in subgraphs:
                if inid not in s.children:
                    s.children[inid] = _build_scope(s, inode, s.prefix + str(inid) + "_",
                                                    subgraphs, warns)
                stack.append(s.children[inid])
                if s.children[inid] not in all_scopes:
                    all_scopes.append(s.children[inid])

    api: dict = {}
    for s in all_scopes:
        for nid, node in s.nodes.items():
            if nid in (-10, -20) or node.get("type") in subgraphs \
                    or node.get("type") in SKIP_TYPES or node.get("type") == "Reroute" \
                    or node.get("mode") == 4:
                continue
            fid = s.prefix + str(nid)
            entry = {"class_type": node.get("type"), "inputs": {}}
            wv = node.get("widgets_values") or []
            wv_dict = isinstance(wv, dict)   # 新版 ComfyUI：按 widget 名索引
            # 前端还会存一份按名字索引的 widget 值；LoraManager 的 autocomplete 隐藏
            # widget 不占 inputs 槽位，纯按位置会整体错位（loras 拿到 text 的字符串）。
            wv_named = node.get("widgets_values_named")
            wv_named = wv_named if isinstance(wv_named, dict) else None
            wi = 0
            for i, inp in enumerate(node.get("inputs", [])):
                fname = inp.get("name")
                if inp.get("link") is not None:
                    o, osl, _, _, typ = s.links[inp["link"]]
                    r = _resolve(s, o, osl, typ, subgraphs=subgraphs)
                    if r is None:
                        warns.append(f"{fid}.{fname} 源头为空（bypass 死边），已省略")
                    elif r[0] == "ref":
                        entry["inputs"][fname] = [r[1], r[2]]
                    else:
                        entry["inputs"][fname] = r[1]
                elif inp.get("widget") is not None:
                    v = None
                    named_v = wv_named.get(fname) if wv_named is not None else None
                    if named_v is not None and _type_ok(inp.get("type"), named_v):
                        v = named_v
                    else:
                        v = wv.get(fname) if wv_dict else (wv[wi] if wi < len(wv) else None)
                        if named_v is not None:
                            warns.append(
                                f"{fid}.{fname} 的名字型 widget 值与声明类型 "
                                f"{inp.get('type')} 不符，已退回按位置取值；"
                                f"该文件可能与当前插件版本不同步，建议在 ComfyUI 重新 Export (API)")
                    wi += 1
                    if v is not None:
                        entry["inputs"][fname] = v
            for k in _restore_named_widgets(node, entry["inputs"]):
                warns.append(f"{fid}.{k} 纯 widget 值已按 UI 底料补回，请对照 API 导出确认")
            api[fid] = entry

    # 孤儿剪除：从输出节点反推可达集
    out_nodes = {k for k, v in api.items() if v["class_type"] in OUTPUT_CLASSES}
    reach, stack2 = set(), list(out_nodes)
    while stack2:
        k = stack2.pop()
        if k in reach:
            continue
        reach.add(k)
        for v in (api[k].get("inputs") or {}).values():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                stack2.append(v[0])
    for k in sorted(set(api) - reach):
        api.pop(k)
    # 断链检测：剪除/省略后仍被存活节点引用的 id（典型 GetNode/SetNode 全局虚拟节点）
    dangling = {}
    for k, node in api.items():
        for field, v in (node.get("inputs") or {}).items():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and v[0] not in api:
                dangling.setdefault(k, []).append(f"{field}→{v[0]}")
    for k, refs in sorted(dangling.items()):
        warns.append(f"[BROKEN REF] 节点 {k} 引用了转换后不存在的节点：{', '.join(refs[:8])}；"
                     f"常见于 GetNode/SetNode 全局虚拟节点，转换产物不可用，请让用户重导无虚拟节点的版本")
    # 虚拟/自定义节点残留：ComfyUI 服务端没有 GetNode/SetNode 这类全局信号节点，
    # 它们只能在 UI 运行时由扩展解析。转换产物里残留会直接导致 POST /prompt 400。
    VIRTUAL = {"GetNode", "SetNode", "Reroute", "Note", "MarkdownNote"}
    virtual = [k for k, n in api.items() if n.get("class_type") in VIRTUAL]
    if virtual:
        warns.append(f"[VIRTUAL NODE] 转换产物残留 {len(virtual)} 个 UI 专用/虚拟节点："
                     f"{', '.join(virtual[:8])}（如 GetNode/SetNode）；这些节点在 ComfyUI 执行图里不存在，"
                     f"提交会被拒或断链。请让用户在 ComfyUI 里展开虚拟链路后重新 Export (API)，"
                     f"不要直接用这份产物")
    warns.extend(_scope_warns)
    # 去重（保序）：嵌套展开/bypass 诊断在同形节点上可能重复
    seen_w, uniq = set(), []
    for w in warns:
        if w not in seen_w:
            seen_w.add(w)
            uniq.append(w)
    return api, uniq

def load_json(path):
    p = Path(path)
    if not p.is_absolute():
        p = BASE / p
    if not p.is_file():
        fail(f"文件不存在：{p}")
    return json.loads(p.read_text(encoding="utf-8"))


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def record_input_file_deps(deps: dict, paths) -> None:
    """写进 .run_state.json 的输入文件依赖：人物/场景/状态图、首尾帧、音频、外部引导视频。

    文件键以 ``file:`` 开头（工程内为相对路径），与上游段产物哈希共用现有 deps 字段。
    segments/ 下的产物由 scene 依赖记录，不在这里重复；缺失或空路径不记。
    """
    base = BASE.resolve()
    segment_dir = (BASE / "segments").resolve()
    for raw in paths:
        if not raw:
            continue
        path = Path(raw)
        if not path.is_absolute():
            path = BASE / path
        try:
            path = path.resolve()
        except OSError:
            continue
        if not path.is_file() or path.parent == segment_dir:
            continue
        try:
            key = "file:" + path.relative_to(base).as_posix()
        except ValueError:
            key = "file:" + path.as_posix()
        deps[key] = sha256_file(path)


def _asset_resolver_mod():
    """Load the shared asset resolver from the Skillpack (same authority as Build)."""
    tools_dir = str(SKILLPACK_ROOT / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    try:
        import asset_resolver
        return asset_resolver
    except ImportError:
        return None


def load_workflow(path):
    doc = load_json(path)
    if is_ui_format(doc):
        log(f"工作流是界面格式，自动转换：{path}")
        api, warns = ui_to_api(doc)
        for w in warns:
            log("  [工作流警告] " + w)
        if not any(v.get("class_type") in PRODUCT_OUTPUT_CLASSES for v in api.values()):
            fail(f"工作流 {path} 转换后没有保存/产物节点——请在 ComfyUI 里补保存节点后重导出")
        return api
    if not isinstance(doc, dict) or not all(
            isinstance(v, dict) and "class_type" in v for v in doc.values()):
        fail(f"工作流 {path} 既不是 API 格式也不是可识别的界面格式")
    return doc


def resolve_node(graph, map_item, label):
    if not isinstance(map_item, dict) or not map_item.get("node"):
        fail(f"project.json 缺少映射：{label}")
    nid = str(map_item["node"])
    if nid not in graph:
        fail(f"映射 {label} 指向节点 {nid}，但工作流里没有该节点")
    field = map_item.get("field")
    if field:
        # 多参考槽占位符字段（ref_image_{i}）：按 start_index 探测首个槽（默认 0）
        probe = field.replace("{i}", str(map_item.get("start_index") or 0)) if "{i}" in field else field
        if probe not in (graph[nid].get("inputs") or {}):
            fail(f"映射 {label} 指向 {nid}.{field}，字段不存在；"
                 f"现有：{list((graph[nid].get('inputs') or {}).keys())}")
    return nid, field


def frames_from_seconds(seconds, fps, transform="seconds_to_frames_17k5"):
    n = max(5, int(math.ceil(float(seconds) * float(fps))))
    if transform == "seconds_to_frames_17k5":
        n = max(5, math.ceil((n - 5) / 17) * 17 + 5)
    return n


# 参考视频统一输入上限：单条不能超过 10 秒（超过就吃显存且模型只吃有效窗口）。
# 翻拍直传、动作迁移、融合切片都走同一上限；多段先拆成每段 ≤10 秒。
CF_MAX_GUIDE_SECONDS = 10.0
TELA_GUIDE_POLICY = "max_10s"


def max_guide_frames(fps=24):
    total = int(round(CF_MAX_GUIDE_SECONDS * float(fps)))
    return max(5, ((total - 5) // 17) * 17 + 5)


def guide_frames(seconds, fps=24):
    """本段 guide 的目标帧数，按 10 秒上限截断。"""
    return min(frames_from_seconds(seconds, fps), max_guide_frames(fps))


def guide_total_seconds(paths):
    """按各文件自身的帧率折算，缺证据返回 None。"""
    total = 0.0
    for p in paths:
        rate, n, _ = tela_probe_video(Path(p))
        if not rate or not n:
            return None
        total += n / rate
    return total


def parse_aspect(value):
    """'9:16 (Portrait)' / '16:9' / 1.777 → (w, h)；无法解析返回 None。"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return (float(value), 1.0)
    m = re.match(r"\s*(\d+(?:\.\d+)?)\s*[:：]\s*(\d+(?:\.\d+)?)", str(value))
    if m and float(m.group(2)) > 0:
        return float(m.group(1)), float(m.group(2))
    return None


def resolve_size(defaults, align=16):
    """比例+MP 推导最终宽高；显式 width/height 优先。返回 (w,h) 或 None。

    megapixels 可能是 "auto"（智能清晰度，由 Runner 按实际 Job 解析）：这里不猜，
    交给调用方用该段解析后的每段默认值（scene_output_defaults）再算。
    """
    w, h = defaults.get("width"), defaults.get("height")
    if w and h:
        return int(w), int(h)
    ar = parse_aspect(defaults.get("aspect_ratio"))
    mp = defaults.get("megapixels")
    try:
        mp = float(mp)
    except (TypeError, ValueError):
        return None
    if not ar or mp <= 0:
        return None
    a = max(1, int(align or 16))
    rw, rh = float(ar[0]) / float(ar[1]), mp * 1_000_000
    w = max(a, int(round((rh * rw) ** 0.5 / a) * a))
    h = max(a, int(round((rh / rw) ** 0.5 / a) * a))
    return w, h


def scene_output_defaults(base_defaults, res):
    """每段实际输出默认值：把统一解析器（resolution_policy）的该段结果叠加到工程默认上。

    - workflow_fixed：工作流自己定尺寸，保持原样；
    - 旧工程 output.megapixels 为数字且 defaults 已写死宽高：保持旧行为（宽高不变）；
    - 其余（智能 / 本次全局 / 本次单段 / 工程单段）：宽高由该段最终 MP + 画幅重新推导。
    """
    d = dict(base_defaults or {})
    if res is None or getattr(res, "source", "") == "workflow_fixed":
        return d
    d["megapixels"] = res.megapixels
    legacy_fixed = bool(d.get("width") and d.get("height")) and res.source == "project_global"
    if not legacy_fixed and res.width and res.height:
        d["width"], d["height"] = res.width, res.height
    return d


_RESOLUTION_HW = "unset"


def resolution_hardware():
    """硬件探针（复用 tela_window_plan.probe → resource_runtime.probe_gpu）；失败给 None（保守档）。"""
    global _RESOLUTION_HW
    if _RESOLUTION_HW == "unset":
        try:
            import tela_window_plan as _tw
            host = _tw.probe()
            _RESOLUTION_HW = host if isinstance(host, dict) else None
        except Exception:
            _RESOLUTION_HW = None
    return _RESOLUTION_HW


def resolve_scene_resolutions(engine, cfg, scenes, runtime_options, hardware):
    """逐 Job 解析清晰度（唯一解析器 resolution_policy.resolve_generation_resolution）。"""
    import resolution_policy as rp
    caps = cfg.get("capabilities") or {}
    out = {}
    for sc in scenes:
        try:
            out[sc["id"]] = rp.resolve_generation_resolution(
                engine=engine, job=sc, project=cfg, runtime_options=runtime_options,
                hardware=hardware, workflow_capabilities=caps)
        except rp.ResolutionError as exc:
            fail(f"视频段 {sc.get('id')} 清晰度解析失败：{exc}")
    # 依赖链尺寸兼容（Extend 依赖源段 latent/帧链）：同一依赖组解析为兼容分辨率，
    # 不机械地逐 Job 独立选。普通硬切镜头不受此限制。
    by_id = {str(sc.get("id")): sc for sc in scenes}
    for sc in scenes:
        src_id = sc.get("extend_from")
        if not src_id or str(src_id) not in out or sc["id"] not in out:
            continue
        a, b = out[str(src_id)], out[sc["id"]]
        if abs(a.megapixels - b.megapixels) < 1e-9:
            continue
        a_fixed = a.source != "auto"
        b_fixed = b.source != "auto"
        if a_fixed and b_fixed:
            fail(f"Extend 依赖链尺寸不兼容：{src_id}={a.megapixels:g}MP 与 {sc['id']}={b.megapixels:g}MP "
                 f"都是固定清晰度，无法在同一依赖链内保持一致")
        if b_fixed and not a_fixed:
            out[str(src_id)] = rp.ResolutionResult(
                b.megapixels, b.width, b.height, a.source, a.allow_fallback, a.tier)
            log(f"Extend 依赖组 {src_id}←{sc['id']}：源段 {src_id} 的智能清晰度采用依赖段的固定值 "
                f"{b.megapixels:g}MP 以保持尺寸兼容")
        else:
            out[sc["id"]] = rp.ResolutionResult(
                a.megapixels, a.width, a.height, b.source, b.allow_fallback, b.tier)
            log(f"Extend 依赖组 {src_id}←{sc['id']}：{sc['id']} 采用源段 {src_id} 的 "
                f"{a.megapixels:g}MP 以保持尺寸兼容")
    return out


def make_combo_lookup(object_info_fn, cache=None):
    """COMBO 语义适配：Runner 内部声明码（如 9:16）→ 工作流里声明的完整枚举标签
    （如 '9:16 (Portrait Widescreen)'）。object_info_fn(class_type) 返回
    /object_info/<class> 的 JSON。无法判定或探测失败时原样放行，交给 CF 的
    node_errors 兜底；声明值与所有选项都前缀不匹配时提前报错并列出可选项。"""
    cache = {} if cache is None else cache

    def lookup(class_type, field, v):
        try:
            info = cache.get(class_type)
            if info is None:
                info = cache[class_type] = object_info_fn(class_type)
            spec = ((((info or {}).get(class_type) or {}).get("input") or {})
                    .get("required", {}).get(field))
            options = None
            if isinstance(spec, (list, tuple)) and spec and isinstance(spec[0], (list, tuple)):
                options = spec[0]
            if not options:
                return v
            opts = [str(o) for o in options]
            if v in opts:
                return v
            hits = [o for o in opts if o.startswith(v)]
            if len(hits) == 1:
                return hits[0]
            raise ValueError(
                f"{class_type}.{field}: 声明值 {v!r} 在该 COMBO 里无唯一前缀匹配"
                f"（可选项：{opts}）")
        except ValueError:
            raise
        except Exception:
            return v
    return lookup


def _next_api_node_id(graph):
    nums = [int(k) for k in graph if str(k).isdigit()]
    return str(max(nums) + 1 if nums else len(graph) + 1)


def _find_model_guider(graph):
    for nid, node in graph.items():
        if node.get("class_type") == "BasicGuider" and isinstance((node.get("inputs") or {}).get("model"), list):
            return nid, node
    for nid, node in graph.items():
        cls = str(node.get("class_type") or "")
        if "guider" in cls.lower() and isinstance((node.get("inputs") or {}).get("model"), list):
            return nid, node
    return None, None


def _insert_model_patch(graph, class_type, inputs):
    """Insert a ComfyUI model-patch node right before the Guider.model input."""
    _, guider = _find_model_guider(graph)
    if guider is None:
        fail(f"无法注入 {class_type}：工作流里没有带 model 输入的 BasicGuider / Guider 节点")
    link = guider["inputs"]["model"]
    if not (isinstance(link, list) and len(link) == 2):
        fail(f"无法注入 {class_type}：Guider.model 不是 [节点号, 槽位] 连线（{link!r}）")
    nid = _next_api_node_id(graph)
    graph[nid] = {"class_type": class_type,
                  "inputs": {"model": [str(link[0]), int(link[1])], **inputs}}
    guider["inputs"]["model"] = [nid, 0]
    return nid


def _context_window_node_inputs(spec):
    cw = dict(spec or {})
    frames = cw.get("frames", cw.get("context_length"))
    overlap = cw.get("overlap", cw.get("context_overlap"))
    ins = {
        "context_length": int(frames if frames is not None else 124),
        "context_overlap": int(overlap if overlap is not None else 39),
        "fuse_method": str(cw.get("fuse_method") or "pyramid"),
        "freenoise": bool(cw.get("freenoise", True)),
        "split_conds_to_windows": bool(cw.get("split_conds_to_windows", False)),
    }
    # 旧版 ComfyUI (<0.48) 的节点 schema 没有这两个字段：只有在调用方确认支持
    # 或规划显式要求时才发送，避免给旧 schema 塞未知输入。
    for key in ("sequential_steps", "carry_frames"):
        if cw.get(key) is not None and ("send_sequential" not in cw or cw.get("send_sequential")):
            ins[key] = int(cw[key])
    return ins


def _inject_cf_render_patches(graph, context_windows=None, sparse_attention=None):
    inserted = []
    if isinstance(context_windows, dict) and context_windows.get("enabled", True):
        nid = _insert_model_patch(graph, "MiniMaxH3ContextWindows",
                                  _context_window_node_inputs(context_windows))
        inserted.append({"class_type": "MiniMaxH3ContextWindows", "node": nid})
    if sparse_attention:
        import cf_optimizations as cfo
        if isinstance(sparse_attention, dict) and isinstance(sparse_attention.get("inputs"), dict):
            decision = sparse_attention
        else:
            decision = cfo.resolve(sparse_attention)
        if decision.get("available") and decision.get("allowed"):
            nid = _insert_model_patch(graph, cfo.NODE_CLASS, dict(decision["inputs"]))
            inserted.append({"class_type": cfo.NODE_CLASS, "node": nid,
                             "selection": decision.get("selection")})
    return inserted


def _cf_node_schema(client, cls):
    """Live /object_info schema for a built-in CF node (cached per client)."""
    cache = getattr(client, "_cf_node_schema_cache", None)
    if not isinstance(cache, dict):
        cache = {}
        setattr(client, "_cf_node_schema_cache", cache)
    if cls in cache:
        return cache[cls]
    info = None
    try:
        info = client.object_info(cls)
    except Exception:
        info = None
    if isinstance(info, dict) and cls in info and isinstance(info[cls], dict):
        info = info[cls]
    keys = None
    if isinstance(info, dict) and isinstance(info.get("input"), dict):
        inp = info["input"]
        req = inp.get("required") or {}
        opt = inp.get("optional") or {}
        if isinstance(req, dict) and isinstance(opt, dict):
            keys = set(req) | set(opt) or None
    schema = {"present": bool(isinstance(info, dict) and info),
              "keys": keys, "info": info if isinstance(info, dict) else None}
    cache[cls] = schema
    return schema


def _resolve_cf_window_render_spec(client, context_windows, key="run"):
    """Filter a CF window plan to the live node schema (old builds degrade cleanly)."""
    cw = dict(context_windows or {})
    if not cw:
        return None
    schema = _cf_node_schema(client, "MiniMaxH3ContextWindows")
    if schema["info"] is not None and not schema["present"]:
        fail(f"{key}: 当前 ComfyUI 没有内置 MiniMaxH3ContextWindows 节点（需要 ComfyUI ≥0.44）；"
             "请升级 ComfyUI，或改用拆 Job + addguide_chain")
    keys = schema["keys"]
    if keys is not None and not {"context_length", "context_overlap"} <= keys:
        fail(f"{key}: MiniMaxH3ContextWindows 缺少 context_length/context_overlap 输入，无法同 Job 窗口化")
    want_seq = (cw.get("sequential_steps") not in (None, 0)
                or cw.get("carry_frames") not in (None, 5))
    if keys is not None and not {"sequential_steps", "carry_frames"} <= keys:
        if want_seq:
            log(f"警告：{key} 当前 ComfyUI MiniMaxH3ContextWindows 不支持 "
                "sequential_steps/carry_frames（<0.48）；按旧 schema 用联合采样窗口执行")
        cw.pop("sequential_steps", None)
        cw.pop("carry_frames", None)
        cw["send_sequential"] = False
    elif keys is None:
        # 无法确认 live schema：默认视为支持；非默认顺序参数才发送，旧版默认字段可被忽略/回退
        cw["send_sequential"] = bool(want_seq)
    else:
        cw["send_sequential"] = True
    return cw


def _resolve_cf_sparse(client, sparse_attention, key="run"):
    if not sparse_attention:
        return None
    import cf_optimizations as cfo
    schema = _cf_node_schema(client, cfo.NODE_CLASS)
    if schema["info"] is not None and not schema["present"]:
        fail(f"{key}: 当前 ComfyUI 没有 BlockSparseAttention 节点（需要 ComfyUI ≥0.35）")
    decision = cfo.resolve(sparse_attention, node_info=schema["info"])
    if not decision.get("available") or not decision.get("allowed"):
        fail(f"{key}: 稀疏注意力不可用：{decision.get('reason')}")
    if schema["keys"] is not None:
        decision["inputs"] = {k: v for k, v in decision["inputs"].items()
                              if k in schema["keys"] or "." in k}
    return decision


def render(graph, mapping, *, prompt=None, seed=None, seconds=None,
           width=None, height=None, fps=24, refs=None, audio=None, audio_driver=None,
           voice_refs=None,
           source_video=None,
           video_refs=None, chain_image=None, first_frame=None, last_frame=None,
           guide_has_audio=False, combo_lookup=None, pins=None, keyframe_until=None,
           context_windows=None, sparse_attention=None, canvas=None, mask=None, denoise=None,
           **output_cfg):
    g = copy.deepcopy(graph)
    defaults = {"prompt": prompt, "seed": seed, "seconds": seconds,
                "width": width, "height": height, "fps": fps, "audio": audio,
                "audio_driver": audio_driver,
                "voice_refs": [str(v) for v in (voice_refs or []) if v],
                "source_video": source_video, "chain_image": chain_image,
                "first_frame": first_frame, "last_frame": last_frame,
                "pins": pins, "keyframe_until": keyframe_until,
                "video_refs": [str(v) for v in (video_refs or [])],
                "canvas": canvas, "mask": mask, "denoise": denoise}
    for k in ("aspect_ratio", "megapixels", "profile", "quality_profile", "align"):
        if output_cfg.get(k) is not None:
            defaults[k] = output_cfg[k]
    # 给出 aspect_ratio+megapixels 但未给宽高时，推导出 width/height（供普通 width/height 映射直接使用）
    if not defaults.get("width") or not defaults.get("height"):
        size = resolve_size(defaults, defaults.get("align", 16))
        if size:
            defaults["width"], defaults["height"] = size

    def value_for(spec, key):
        src = spec.get("source", key)
        if src not in defaults or defaults[src] is None:
            return None
        v = defaults[src]
        t = spec.get("transform", "none")
        if t in ("aspect_mp_to_width", "aspect_mp_to_height"):
            size = resolve_size(defaults, spec.get("align", defaults.get("align", 16)))
            if not size:
                return None
            return size[0] if t.endswith("width") else size[1]
        if t == "seconds_to_frames_17k5":
            return frames_from_seconds(v, fps)
        if t == "str":
            return str(v)
        if t == "int":
            return int(v)
        return v

    # 单槽 image_input（无 placeholder_field）消费 refs[0]；多槽键从 refs[1:] 起注入，
    # 与 galgame make_workflow 的语义一致（第一张走底料既有链，附加图走动态槽）
    im0 = (mapping or {}).get("image_input")
    reserve_first = (isinstance(im0, dict) and im0.get("node")
                     and not im0.get("placeholder_field"))
    link_keys = {"guide_link", "audio_link", "guide_audio_link", "chain_input",
                 "image_input_slots", "video_input_slots", "audio_input_slots",
                 "voice_reference_link", "voice_reference_slots"}
    for key, spec in (mapping or {}).items():
        if key.endswith("_output") or key.endswith("_input") or key in link_keys:
            continue
        if not isinstance(spec, dict) or "node" not in spec:
            continue
        nid, field = resolve_node(g, spec, key)
        if field is None:
            continue
        if spec.get("placeholder_field"):
            ph = spec["placeholder_field"]
            start = int(spec.get("start_index") or 0)
            slot_refs = (refs or [])[1:] if reserve_first else (refs or [])
            available = [ph.replace("{i}", str(start + i)) for i in range(start, start + 16)
                         if ph.replace("{i}", str(start + i)) in (g[nid].get("inputs") or {})]
            if len(slot_refs) > len(available):
                fail(f"{key} 占位槽只有 {len(available)} 个（{ph}），但本次需要注入 "
                     f"{len(slot_refs)} 个输入——多出的输入会被静默丢弃；"
                     "请先扩槽（expand_workflow_image_slots）或换槽数足够的模板")
            for i, ref in enumerate(slot_refs):
                f = ph.replace("{i}", str(start + i))
                if f in (g[nid].get("inputs") or {}):
                    g[nid]["inputs"][f] = ref
            for i in range(start + len(slot_refs), start + 16):
                f = ph.replace("{i}", str(i))
                if f in (g[nid].get("inputs") or {}):
                    g[nid]["inputs"].pop(f, None)
            continue
        v = value_for(spec, key)
        if v is not None:
            if combo_lookup is not None and isinstance(v, str):
                v = combo_lookup(g[nid].get("class_type"), field, v)
            g[nid]["inputs"][field] = v
    # 音频：通过映射注入 CF input 目录里的文件名（需 execution-policy.comfy_input_dir）
    if audio and (mapping or {}).get("audio_input"):
        nid, field = resolve_node(g, mapping["audio_input"], "audio_input")
        g[nid]["inputs"][field or "audio"] = audio
    # 独立驱动：第二个 LoadAudio 只接 H3 的 ref_audio_0；成片音频仍由 audio_input 的节点输出。
    if audio_driver and (mapping or {}).get("audio_driver_input"):
        nid, field = resolve_node(g, mapping["audio_driver_input"], "audio_driver_input")
        g[nid]["inputs"][field or "audio"] = audio_driver
    # 续接末帧（CF 的 AddGuide.image 槽）：图片先落到 CF input 目录，这里只写文件名
    if chain_image and (mapping or {}).get("chain_input"):
        nid, field = resolve_node(g, mapping["chain_input"], "chain_input")
        g[nid]["inputs"][field or "image"] = chain_image
    # 视频参考（motion_transfer）：动作迁移工作流把参考视频注入 H3 的 ref_videos.ref_video_0。
    # 视频必须先上传到 CF input 目录（与音频同机制），这里只写映射字段。
    vi = (mapping or {}).get("video_input")
    if vi and isinstance(vi, dict) and vi.get("node"):
        src = vi.get("source", "source_video")
        ph = vi.get("placeholder_field")
        vals = defaults.get(src) if src in defaults else None
        if vals in (None, "", []) and defaults.get("source_video"):
            vals = defaults["source_video"]                 # 退回顶层 source_video
        if ph and "{i}" in ph:
            # 多引导视频（Ref2VA 多 <Video N>）：按槽序逐位注入，多余槽摘除
            seq = [str(x) for x in (vals if isinstance(vals, list) else [vals]) if x]
            nid, _ = resolve_node(g, vi, "video_input")
            ins = g[nid].setdefault("inputs", {})
            for i, name in enumerate(seq):
                f = ph.replace("{i}", str(i))
                if f in ins:
                    ins[f] = name
            for i in range(len(seq), len(seq) + 8):
                ins.pop(ph.replace("{i}", str(i)), None)
        else:
            video_name = vals[0] if isinstance(vals, list) and vals else vals
            if video_name:
                nid, field = resolve_node(g, vi, "video_input")
                ins = g[nid]["inputs"]
                ins[field or "ref_videos.ref_video_0"] = video_name
                # 直接写 VHS 节点时也补加载参数（等价于 video_input_slots 的归一）
                for key, val in (("rate_field", fps), ("width_field", defaults.get("width")),
                                 ("height_field", defaults.get("height"))):
                    if vi.get(key) and val:
                        ins[vi[key]] = val
                if vi.get("cap_field"):
                    ins[vi["cap_field"]] = guide_frames(defaults.get("seconds") or 5,
                                                        defaults.get("fps") or 24)
    # 多引导视频的另一种接线：每条 guide 一个独立加载节点（ComfyUI 的 VHS_LoadVideo）。
    # video_input_slots 是 [{node, field}, ...]，按顺序把 video_refs 的名字写进各自的加载节点。
    vss = (mapping or {}).get("video_input_slots")
    if isinstance(vss, list) and vss:
        seq = [str(x) for x in (video_refs or []) if x]
        if len(seq) > len(vss):
            fail(f"video_input_slots 只给了 {len(vss)} 个加载槽，但本段有 {len(seq)} 条引导视频")
        for i, name in enumerate(seq):
            slot = vss[i]
            if not isinstance(slot, dict) or not slot.get("node"):
                fail(f"video_input_slots 第 {i + 1} 项缺少 node")
            nid, field = resolve_node(g, slot, "video_input_slots")
            ins = g[nid]["inputs"]
            ins[field or "video"] = name
            # VHS_LoadVideo 的加载参数等价于 Tela 侧的 guide 归一化：不设就会把整段原片
            # （任意帧率/分辨率/长度）直接喂给 Ref2VA，帧数不在 17k+5 上会被裁掉动作。
            for key, val in (("rate_field", fps), ("width_field", defaults.get("width")),
                             ("height_field", defaults.get("height"))):
                if slot.get(key) and val:
                    ins[slot[key]] = val
            if slot.get("cap_field"):
                ins[slot["cap_field"]] = guide_frames(defaults.get("seconds") or 5,
                                                      defaults.get("fps") or 24)
        # 只接本次真正有素材的 guide：Ref2VA 的 ref_videos 是 autogrow，
        # 空加载节点一接线就会被执行（video="" → cv 打不开），所以没素材的槽要摘链。
    gl = (mapping or {}).get("guide_link")
    if isinstance(gl, dict) and gl.get("node"):
        nid = str(gl["node"])
        if nid not in g:
            fail(f"guide_link 指向节点 {nid}，工作流里没有这个节点")
        field = str(gl.get("field") or "ref_videos.ref_video_{i}")
        ins = g[nid]["inputs"]
        slots = vss if (isinstance(vss, list) and vss) else (
            [{"node": str(vi.get("node"))}] if isinstance(vi, dict) and vi.get("node") else [])
        # 动作迁移（video_input 直接写第 1 个 VHS）与 guide 槽共用同一个节点时，
        # seq 为空不代表没有动作参考——保留第 1 槽的链，别把它摘掉。
        vi_direct = (vi or {}).get("node") if isinstance(vi, dict) else None
        keep_first = bool(source_video) and bool(vi_direct) \
            and bool(slots) and str(vi_direct) == str(slots[0].get("node"))
        prefix = field.split("{i}")[0]
        keep = set()
        for i, slot in enumerate(slots):
            f = field.replace("{i}", str(i))
            if i < len([x for x in (video_refs or []) if x]) or (i == 0 and keep_first):
                ins[f] = [slot["node"], 0]
                keep.add(f)
        for key in list(ins.keys()):
            if key.startswith(prefix) and key not in keep:
                ins.pop(key, None)
    # 音频参考（CF 的 ref_audios）：LoadAudio 节点只在本段真有音频时接线，
    # 否则空路径会被执行；guide 自带音轨时把 VHS 的 AUDIO 输出接到 ref_video_audios。
    als = (mapping or {}).get("audio_input_slots")
    alk = (mapping or {}).get("audio_link")
    if isinstance(als, list) and als and isinstance(alk, dict) and alk.get("node"):
        aid = str(alk["node"])
        if aid not in g:
            fail(f"audio_link 指向节点 {aid}，工作流里没有这个节点")
        afield = str(alk.get("field") or "ref_audios.ref_audio_0")
        ins = g[aid]["inputs"]
        if audio:
            slot = als[0]
            nid, field = resolve_node(g, slot, "audio_input_slots")
            g[nid]["inputs"][field or "audio"] = audio
            ins[afield] = [str(slot["node"]), 0]
        else:
            ins.pop(afield, None)
    gal = (mapping or {}).get("guide_audio_link")
    if isinstance(gal, dict) and gal.get("node"):
        gid = str(gal["node"])
        if gid not in g:
            fail(f"guide_audio_link 指向节点 {gid}，工作流里没有这个节点")
        gfield = str(gal.get("field") or "ref_video_audios.ref_video_audio_0")
        ins = g[gid]["inputs"]
        slots = vss if (isinstance(vss, list) and vss) else (
            [{"node": str(vi.get("node"))}] if isinstance(vi, dict) and vi.get("node") else [])
        if guide_has_audio and slots:
            ins[gfield] = [str(slots[0]["node"]), 2]
        else:
            ins.pop(gfield, None)
    # 音色参考（H3 Native Performance First）：只锁角色声学身份，不是交付音轨。
    # Tela 走独立 --ref 音频槽 + 显式 --audio generate；ComfyUI 动态建 LoadAudio
    # 接到 H3 的 ref_audios.ref_audio_{i}，不与成片 mux 的 audio_input 混用。
    vrefs = [str(x) for x in (voice_refs or []) if x]
    tela_nodes = [k for k, v in g.items() if (v or {}).get("class_type") in TELA_CLASSES]
    if vrefs and len(tela_nodes) == 1:
        g[tela_nodes[0]].setdefault("inputs", {})["voice_reference_files"] = list(vrefs)
    else:
        vrl = (mapping or {}).get("voice_reference_link")
        if vrefs and not (isinstance(vrl, dict) and vrl.get("node")):
            h3nodes = [k for k, v in g.items()
                       if (v or {}).get("class_type") == "MiniMaxH3ReferenceToVideo"]
            if len(h3nodes) == 1:
                vrl = {"node": h3nodes[0], "field": "ref_audios.ref_audio_{i}"}
            else:
                fail("本段配置了音色参考，但视频工作流无法唯一确定 H3 节点"
                     f"（MiniMaxH3ReferenceToVideo 数量={len(h3nodes)}）；"
                     "请在 video_map.voice_reference_link 显式指定 node/field")
        if vrefs and isinstance(vrl, dict) and vrl.get("node"):
            hid = str(vrl["node"])
            if hid not in g:
                fail(f"voice_reference_link 指向节点 {hid}，工作流里没有这个节点")
            hins = g[hid].setdefault("inputs", {})
            tpl = str(vrl.get("field") or "ref_audios.ref_audio_{i}")
            slots = (mapping or {}).get("voice_reference_slots")
            keep = set()
            for i, name in enumerate(vrefs):
                if isinstance(slots, list) and i < len(slots) and isinstance(slots[i], dict) and slots[i].get("node"):
                    slot = slots[i]
                    nid, lfield = resolve_node(g, slot, "voice_reference_slots")
                else:
                    nid = f"voice_ref_load_{i}"
                    while nid in g:
                        nid += "_x"
                    g[nid] = {"class_type": "LoadAudio", "inputs": {}}
                    lfield = "audio"
                g[nid].setdefault("inputs", {})[lfield or "audio"] = name
                hins[tpl.replace("{i}", str(i))] = [str(nid), 0]
                keep.add(tpl.replace("{i}", str(i)))
            prefix = tpl.split("{i}")[0]
            for key in list(hins.keys()):
                if key.startswith(prefix) and key not in keep:
                    hins.pop(key, None)
    has_slots = isinstance((mapping or {}).get("image_input_slots"), list) \
        and bool((mapping or {}).get("image_input_slots"))
    if refs and not has_slots:
        im = (mapping or {}).get("image_input")
        if isinstance(im, dict) and im.get("node"):
            nid, field = resolve_node(g, im, "image_input")
            ph = im.get("placeholder_field")
            if ph and "{i}" in ph:
                # 多槽逐位注入：refs 逐槽填槽名（槽号从 start_index 起，默认 0），多余槽摘除
                start = int(im.get("start_index") or 0)
                available = [ph.replace("{i}", str(start + i)) for i in range(start, start + 16)
                             if ph.replace("{i}", str(start + i)) in (g[nid].get("inputs") or {})]
                if len(refs) > len(available):
                    fail(f"image_input 占位槽只有 {len(available)} 个（{ph}），但本次需要注入 "
                         f"{len(refs)} 张参考图——多出的参考图会被静默丢弃；"
                         "请先扩槽（expand_workflow_image_slots）或换槽数足够的模板")
                for i, ref in enumerate(refs):
                    f = ph.replace("{i}", str(start + i))
                    if f in (g[nid].get("inputs") or {}):
                        g[nid]["inputs"][f] = ref
                for i in range(start + len(refs), start + 16):
                    f = ph.replace("{i}", str(i))
                    if f in (g[nid].get("inputs") or {}):
                        g[nid]["inputs"].pop(f, None)
            else:
                # 单槽吃 refs[0]；更多张图由 image_input_slots 映射承接（galgame/qwen 路线）
                if len(refs) > 1 and not mapping.get("image_input_slots"):
                    fail(f"工作流只有单参考槽（{nid}.{field or 'image'}），"
                         f"但本次给了 {len(refs)} 张参考图——请改用含多槽（image_input_slots）的工作流")
                g[nid]["inputs"][field or "image"] = refs[0]
        else:
            # Never infer slots from LoadImage traversal order: node order differs
            # between graphs and silently swaps identity/environment references.
            li = [k for k, v in g.items() if v.get("class_type") == "LoadImage"]
            fail(f"参考图没有显式 image_input 映射，拒绝按 LoadImage 遍历序灌槽（节点：{li or '无'}）；"
                 "请在 project.json 的 workflows[].mapping.image_input 写 node/field，"
                 "多图再用 image_input_slots 逐槽绑定")
    # 多图、每张图一个独立加载节点（CF 的 LoadImage 链）：image_input_slots = [{node, field}, ...]
    # 槽可带 match（参考图路径里的稳定片段，如 "chars/C01"），按语义取图而不是按顺序——
    # 段的 ref_files 顺序会随镜头变化，按序灌槽会把人物锚点灌进场景槽。
    iss = (mapping or {}).get("image_input_slots")
    if isinstance(iss, list) and iss:
        pool = [str(x) for x in (refs or []) if x]
        for i, slot in enumerate(iss):
            if not isinstance(slot, dict) or not slot.get("node"):
                fail(f"image_input_slots 第 {i + 1} 项缺少 node")
            resolve_node(g, slot, "image_input_slots")
        # Shared resolver: Windows compares case-insensitively, POSIX case-sensitively;
        # supports {node, field, asset_id} as well as legacy {node, field, match}.
        resolver = _asset_resolver_mod()
        if resolver is None:
            fail("缺少共享资产解析器 tools/asset_resolver.py，拒绝按旧式文件名匹配灌槽")
        resolved = resolver.resolve_image_slots(mapping, pool)
        if resolved["errors"]:
            fail(resolver.format_errors(resolved["errors"]))
        for b in resolved["bindings"]:
            nid, field = resolve_node(g, {"node": b["node"], "field": b.get("field")}, "image_input_slots")
            g[nid]["inputs"][field or "image"] = b["ref"]
    if context_windows or sparse_attention:
        _inject_cf_render_patches(g, context_windows=context_windows,
                                  sparse_attention=sparse_attention)
    return g


def validate_media_file(target, filename, kind="images"):
    """产物有效性：≥512B；视频/动图必须 ffprobe 可解码。ComfyUI 下载与 Tela 两条通道共用。"""
    target = Path(target)
    if target.stat().st_size < 512:
        fail(f"下载产物过小（{target.stat().st_size}B），判为无效：{filename}")
    if kind in ("videos", "gifs"):
        fp = shutil.which("ffprobe")
        if fp:
            r = subprocess.run(
                [fp, "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=codec_type", "-of", "json", str(target)],
                capture_output=True, text=True)
            try:
                ok = '"codec_type": "video"' in (r.stdout or "")
            except Exception:
                ok = False
            if not ok:
                fail(f"下载文件不是可解码视频（{filename}）——拒绝写成视频产物")


class CFProgressWS:
    """CF /ws?clientId=… 推来的真实 progress（采样步数）；标准库最小实现，只接收。"""
    def __init__(self, base, client_id, timeout=8):
        p = urllib.parse.urlparse(base)
        host, port = p.hostname or "127.0.0.1", p.port or 8188
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        path = p.path.rstrip("/") + "/ws?clientId=" + urllib.parse.quote(client_id)
        req = (f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\n"
               f"Upgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            c = self.sock.recv(4096)
            if not c:
                raise RuntimeError("CF WebSocket 握手无响应")
            buf += c
        if b"101" not in buf.split(b"\r\n")[0]:
            raise RuntimeError("CF WebSocket 握手失败：" + buf[:200].decode("utf-8", "replace"))
        self.buf = buf.split(b"\r\n\r\n", 1)[1]

    def _recv_exact(self, n):
        while len(self.buf) < n:
            c = self.sock.recv(65536)
            if not c:
                raise EOFError("CF WebSocket 断开")
            self.buf += c
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def poll(self, seconds=1.0):
        events = []
        deadline = time.time() + seconds
        while time.time() < deadline:
            try:
                h = self._recv_exact(2)
                opcode, length = h[0] & 0x0f, h[1] & 0x7f
                if length == 126:
                    length = struct.unpack(">H", self._recv_exact(2))[0]
                elif length == 127:
                    length = struct.unpack(">Q", self._recv_exact(8))[0]
                payload = self._recv_exact(length)
                if opcode == 1:
                    msg = json.loads(payload.decode("utf-8", "replace"))
                    if msg.get("type") == "progress":
                        d = msg.get("data", {})
                        events.append((str(d.get("node", "?")), d.get("value", 0),
                                       d.get("max", 0), d.get("prompt_id", "")))
            except socket.timeout:
                break
            except (EOFError, OSError):
                break
        return events

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


class ComfyClient:
    def __init__(self, base_url, timeout_s=3600, poll_s=2.0):
        self.base = str(base_url).rstrip("/")
        # None / 0 = 不设等待上限；Tela 子类默认 None，ComfyUI 仍保留 3600。
        self.timeout_s = float(timeout_s) if timeout_s else None
        self.poll_s = float(poll_s)
        self.client_id = uuid.uuid4().hex
        # ComfyUI 0.50 要求 /api 前缀（无前缀路由发 deprecated 警告，旧版无 /api）；
        # cf_http 先试 /api 再回退裸路由，并记住本连接该用哪一种。
        self._cf_http_state = {"legacy": False}

    def _open_request(self, request, *, timeout):
        if getattr(self, "_local_images", False):
            from local_image import open_local
            return open_local(request, timeout=timeout)
        return urllib.request.urlopen(request, timeout=timeout)

    def _cf_bytes(self, path, *, method="GET", params=None, data=None,
                  headers=None, timeout=60):
        import cf_http
        return cf_http.request_bytes(
            self.base, path, params=params, data=data, method=method,
            headers=headers, timeout=timeout, opener=self._open_request,
            state=self._cf_http_state)

    def _get(self, path, params=None, binary=False, timeout=60, headers=None):
        raw = self._cf_bytes(path, params=params, headers=headers, timeout=timeout)
        return raw if binary else json.loads(raw.decode("utf-8"))

    def _post(self, path, payload, headers=None, timeout=120):
        body = json.dumps(payload).encode("utf-8")
        try:
            raw = self._cf_bytes(
                path, method="POST", data=body, timeout=timeout,
                headers={"Content-Type": "application/json", **(headers or {})})
            return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            fail(f"POST {path} 失败（HTTP {e.code}）："
                 f"{e.read().decode('utf-8', 'replace')[:1500]}")

    def health(self):
        try:
            self._get("/system_stats", timeout=3)
            return True
        except Exception:
            return False

    def free_memory(self, unload_models=True):
        """释放显存：ComfyUI 的 POST /free（请求体 unload_models + free_memory）。
        端点见 ComfyUI server.py 的 @routes.post("/free")；服务端在队列空闲时执行卸载。
        返回 True=指令已下达；False=端点不可用（调用方退化为纯等待）。"""
        body = json.dumps({"unload_models": bool(unload_models), "free_memory": True}).encode("utf-8")
        try:
            self._cf_bytes("/free", method="POST", data=body, timeout=30,
                           headers={"Content-Type": "application/json"})
            return True
        except Exception:
            return False

    def object_info(self, node_class):
        """/object_info/<class>：该节点的输入定义与 options。
        用来参考运行实例的输入列表（注意：该列表有缓存，可能不含刚拷进去的文件）。
        拿不到就返回 None（调用方按「无法确认」处理，不当成实例不可见）。"""
        try:
            return self._get("/object_info/" + urllib.parse.quote(str(node_class)), timeout=20)
        except Exception:
            return None

    def input_has_file(self, filename):
        """实例的 input 目录里有没有这个文件。

        用 GET /view?filename=…&type=input 探：这个端点按实例自己的 input 目录解析路径，
        找得到就返回文件内容，找不到返回 404——比 /object_info 的 options 可靠
        （后者是建 schema 时的快照，有缓存）。

        返回 True=看得见 / False=看不见 / None=无法确认（端点异常，不当成看不见）。
        """
        try:
            self._cf_bytes("/view", params={"filename": str(filename), "type": "input"},
                           timeout=20)
            return True
        except urllib.error.HTTPError as e:
            return False if e.code == 404 else None
        except Exception:
            return None

    def upload(self, file_path):
        fp = Path(file_path)
        boundary = "----wb" + uuid.uuid4().hex
        ctype = mimetypes.guess_type(fp.name)[0] or "application/octet-stream"
        body = (f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="image"; filename="{fp.name}"\r\n'
                f"Content-Type: {ctype}\r\n\r\n").encode("utf-8") + fp.read_bytes() + (
                f"\r\n--{boundary}\r\n"
                f'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n'
                f"--{boundary}--\r\n").encode("utf-8")
        try:
            raw = self._cf_bytes(
                "/upload/image", method="POST", data=body, timeout=120,
                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
            out = json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            fail(f"上传失败 {fp.name}（HTTP {e.code}）："
                 f"{e.read().decode('utf-8', 'replace')[:800]}")
        if not out.get("name"):
            fail(f"上传 {fp.name} 后 CF 未返回文件名：{out}")
        if not hasattr(self, "_uploads"):
            self._uploads = []
        self._uploads.append({"source_file": str(fp.resolve()), "submitted_file": str(out["name"]),
                              "sha256": hashlib.sha256(fp.read_bytes()).hexdigest()})
        return out["name"]

    def submit(self, graph):
        payload = {"prompt": graph, "client_id": self.client_id}
        out = self._post("/prompt", payload)
        if out.get("node_errors"):
            fail(f"CF 拒绝工作流（node_errors 原样透出）："
                 f"{json.dumps(out['node_errors'], ensure_ascii=False)[:1500]}")
        pid = out.get("prompt_id")
        if not pid:
            fail(f"CF 未返回 prompt_id：{json.dumps(out, ensure_ascii=False)[:800]}")
        self.last_request = {
            "engine": "comfyui", "transport": "http", "endpoint": "/prompt",
            "payload": payload, "prompt_id": pid,
            "uploads": list(getattr(self, "_uploads", [])),
        }
        return pid

    def history(self, pid):
        h = self._get(f"/history/{urllib.parse.quote(pid)}")
        if not h:
            return None
        return h.get(pid)          # 严格按请求的 prompt_id 取，绝不回退取第一条

    def reclaim(self, pid):
        """上次提交 / 等待中断的任务若仍在 CF 服务端，返回归一化任务卡供 run_one 续等；
        CF 重启过或队列被清理导致任务不在了 → None，run_one 据此自动重投（不会重复烧显卡，
        因为产物从未落盘）。与 TelaClient.reclaim 同契约。"""
        try:
            item = self.history(pid)
        except Exception:
            item = None
        if isinstance(item, dict) and item:
            st = ((item.get("status") or {}).get("status_str")
                  or (item.get("status") or {}).get("status") or "")
            if st in ("error", "failed"):
                return {"status": "failed", "error": item.get("status")}
            if item.get("outputs") and st in ("success", "completed"):
                return {"status": "completed"}
            return {"status": "in_progress"}   # history 有条目但还没产出：仍在跑
        try:
            q = self._get("/queue", timeout=5)
            in_queue = any(len(it) > 1 and it[1] == pid
                           for it in (q.get("queue_running", []) + q.get("queue_pending", [])))
            if in_queue:
                return {"status": "queued"}
        except Exception:
            pass
        return None

    def wait(self, pid):
        """完成判定用 /history；进度用 CF WebSocket 的真实 progress（采样步数），不是本地心跳。"""
        t0 = time.time()
        ws = None
        try:
            try:
                ws = CFProgressWS(self.base, self.client_id)
            except Exception as e:
                log(f"（CF WebSocket 不可用，退化为空心等待：{e}）")
            while True:
                if ws:
                    for node, value, maximum, wpid in ws.poll(1.0):
                        if wpid and wpid != pid:
                            continue
                        if maximum:
                            log(f"  CF进度 node={node} step={value}/{maximum} ({100*value/maximum:.0f}%)")
                        else:
                            log(f"  CF进度 node={node} value={value}")
                else:
                    time.sleep(1.0)
                item = self.history(pid)
                if item:
                    st = ((item.get("status") or {}).get("status_str")
                          or (item.get("status") or {}).get("status") or "")
                    if st in ("error", "failed"):
                        fail(f"CF 执行出错（{pid}）："
                             f"{json.dumps(item.get('status'), ensure_ascii=False)[:1200]}")
                    if item.get("outputs") and st in ("success", "completed"):
                        return item["outputs"]
                    if st in ("success", "completed") and not item.get("outputs"):
                        fail(f"CF 报完成但 outputs 为空（{pid}）——输出节点可能悬空，拒绝当成功")
                elapsed = int(time.time() - t0)
                if elapsed >= 60 and not item and elapsed % 30 == 0:
                    try:
                        q = self._get("/queue", timeout=5)
                        in_queue = any(len(it) > 1 and it[1] == pid
                                       for it in (q.get("queue_running", []) + q.get("queue_pending", [])))
                        if not in_queue:
                            raise EngineJobGone(
                                f"CF 队列和 history 都找不到 {pid}（CF 重启过或任务已被清理）；"
                                f"产物从未落盘，自动重新提交该段")
                    except RuntimeError:
                        raise
                    except Exception:
                        pass
                if self.timeout_s is not None and elapsed > self.timeout_s:
                    fail(f"等待 CF 超时（{pid}，{self.timeout_s:.0f}s）")
        finally:
            if ws:
                ws.close()

    def download(self, info, target, kind="images"):
        filename = info.get("filename")
        if not filename:
            fail(f"产物缺 filename：{json.dumps(info, ensure_ascii=False)[:400]}")
        data = self._get("/view", {"filename": filename,
                                   "subfolder": info.get("subfolder", ""),
                                   "type": info.get("type", "output")}, binary=True)
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        validate_media_file(target, filename, kind)

    @staticmethod
    def _video_from_images(items):
        # ComfyUI 0.46 SaveVideo 把 mp4 放在 images，metadata.kind=video
        for it in items or []:
            if (it.get("metadata") or {}).get("kind") == "video":
                return it
        return None

    def pick_output(self, outputs, node_id=None, kinds=("images",)):
        def pick_from(node):
            # 视频段 kinds=("videos",)：images 里的 video 项同样算视频产物
            if "videos" in kinds or "gifs" in kinds:
                v = self._video_from_images(node.get("images"))
                if v:
                    return v
            for k in kinds:
                if node.get(k):
                    return node[k][0]
            return None
        if node_id:
            node = outputs.get(str(node_id)) or {}
            first = pick_from(node)
            if first:
                return first
            fail(f"输出节点 {node_id} 没有 {kinds} 产物；"
                 f"实际输出：{json.dumps(node, ensure_ascii=False)[:600]}")
        for node in outputs.values():
            first = pick_from(node)
            if first:
                return first
        for node in outputs.values():
            for k in kinds:
                if node.get(k):
                    return node[k][0]
        fail(f"history outputs 无可用产物：{json.dumps(outputs, ensure_ascii=False)[:800]}")


def discover_base_url(cli_url, interactive=True, project_server=None):
    """优先级：CLI > 环境变量 > project.json.server > execution-policy.json > 本机探测 > 交互输入。"""
    if cli_url:
        c = ComfyClient(cli_url)
        if not c.health():
            fail(f"--base-url 指定的服务不可达：{cli_url}")
        log("使用命令行指定的 ComfyUI 地址：" + cli_url)
        return cli_url, c
    policy = {}
    if POLICY_FILE.is_file():
        try:
            policy = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
        except Exception:
            policy = {}
    candidates = []
    env_url = os.environ.get("COMFYUI_BASE_URL")
    if env_url:
        env_url = env_url.rstrip("/")
        if ComfyClient(env_url).health():
            log("使用环境变量 COMFYUI_BASE_URL：" + env_url)
            return env_url, ComfyClient(env_url)
        log(f"环境变量地址不可达（{env_url}），继续尝试其他来源")
    for u in ([str(project_server).rstrip("/")] if project_server else []) \
            + ([str(policy["base_url"]).rstrip("/")] if policy.get("base_url") else []) \
            + [str(x).rstrip("/") for x in (policy.get("extra_candidates") or [])] \
            + ["http://127.0.0.1:8188", "http://localhost:8188"]:
        # localhost 与 127.0.0.1 是同一本机服务，按规范化去重
        key = u.replace("http://localhost:", "http://127.0.0.1:")
        if key not in [x.replace("http://localhost:", "http://127.0.0.1:") for x in candidates]:
            candidates.append(u)
    # 条件允许时从本机 CF 进程参数找自定义端口（不扫局域网）
    try:
        if os.name == "nt":
            out = subprocess.run(["wmic", "process", "where", "name like '%python%'",
                                  "get", "commandline"], capture_output=True, text=True,
                                 timeout=5).stdout
        else:
            out = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True,
                                 timeout=5).stdout
        import re
        for port in set(re.findall(r"--port[= ]+(\d{4,5})", out)):
            u = "http://127.0.0.1:" + port
            if u.replace("http://localhost:", "http://127.0.0.1:") not in [
                    x.replace("http://localhost:", "http://127.0.0.1:") for x in candidates]:
                candidates.append(u)
    except Exception:
        pass
    found = []
    for u in candidates:
        if ComfyClient(u).health():
            found.append(u)
            log("发现可用服务：" + u)
    if len(found) == 1:
        chosen = found[0]
    elif len(found) > 1:
        if not interactive or not sys.stdin.isatty():
            fail(f"发现多个服务：{found}；请用 --base-url 指定其一")
        print("发现多个可用 ComfyUI 服务：")
        for i, u in enumerate(found, 1):
            print(f"  [{i}] {u}")
        try:
            idx = int(input("请选择服务 [1-%d]：" % len(found)).strip()) - 1
            chosen = found[idx]
        except Exception:
            fail("选择无效")
    else:
        if not interactive or not sys.stdin.isatty():
            fail("未发现 ComfyUI 服务；请用 --base-url 指定地址"
                 "（或设置 COMFYUI_BASE_URL）")
        print("=" * 48 + "\n        未发现 ComfyUI 服务\n" + "=" * 48)
        chosen = input("请输入 ComfyUI 地址（如 http://127.0.0.1:8188）：\n> ").strip().rstrip("/")
        if not chosen.startswith("http://") and not chosen.startswith("https://"):
            fail("地址必须以 http:// 或 https:// 开头")
        if not ComfyClient(chosen).health():
            fail("输入的地址连通性测试失败：" + chosen)
    policy.update({"base_url": chosen, "auto_discovery": True, "interactive_fallback": True})
    try:
        _write_json_atomic(POLICY_FILE, policy, indent=1)
    except Exception as e:
        log(f"（地址保存失败，不影响本次执行）：{e}")
    return chosen, ComfyClient(chosen)


# ======================================================================
# Tela 引擎胶水层（project.json 的 engine=tela）
#
# Tela 模板 = 单节点参数模板，与 ComfyUI API 格式同构：
#     {"1": {"class_type": "TelaVideo" | "TelaImage", "inputs": {<Tela 参数名>: <值>}}}
# inputs 的键就是 Tela 自己的请求字段 / 引擎选项，原样交出去；只有下面四族由现有映射填充：
#     ref_image_{i}      参考图槽（<Picture i+1>）          image_input + placeholder_field
#     ref_video_0        引导视频（<Video 1>）                video_input → field=ref_video_0
#     chain_last_frame   【旧版】续接源视频取末帧作最后一张参考图；已废弃，构建期拒绝新工程使用
#     ref_audio_0        外部音频文件                        audio_input
# 所以 load_workflow / resolve_node / render / 指纹 / 状态机 / 段级覆盖全部复用。
# 两条通道：tela serve（HTTP /v1/*，缺省）与 tela render（一次性子进程）。
# ======================================================================
ENGINES = ("comfyui", "tela")
TELA_VIDEO_CLASS = "TelaVideo"
TELA_IMAGE_CLASS = "TelaImage"
TELA_CLASSES = (TELA_VIDEO_CLASS, TELA_IMAGE_CLASS)
TELA_AUDIO_MODES = ("forced", "generate", "none")
TELA_GUIDE = "TELA_SETUP_GUIDE.md"
# Tela 按扩展名认参考输入（parse_ref_spec）；不在表里的扩展名会被直接拒绝
TELA_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
TELA_VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".avi")
TELA_AUDIO_EXTS = (".wav", ".mp3", ".flac", ".ogg", ".m4a")
# 模板 inputs 里属于 HTTP 请求一等字段的键；不在表里的键走 options（"key=value"）。
# window_frames / window_overlap / window_rope / window_blend 故意不在表里：实测 tela serve
# 只认 serve 启动时的同名参数，HTTP 请求级传了会被静默忽略（328 帧照样切 6 窗）。窗口参数
# 一律写 execution-policy.json 的 tela_serve_args；server 通道从 serve 启动参数生效，cli 通道
# 由 TelaCliClient 取出同样两项追加到 `tela render`（render 自己认 --window-frames/--window-rope）。
TELA_JSON_FIELDS = frozenset((
    "prompt_neg", "cfg", "sampler", "steps", "seed", "size", "width", "height", "frames",
    "crf", "pix_fmt", "preset", "first_frame", "last_frame", "image_vae", "ref_mask",
    "canvas", "mask", "denoise",
    "ref_cache", "remake", "pins", "keyframe_until", "vram_budget", "dwd_adapter"))

# ---- TELA_LONG_VIDEO_POLICY ----
# Engine sampling boundary and production window policy are owned by
# tools/tela_window_plan.py + templates/tela/profiles.json; Runner only reads
# them. 651/124/39/600 are not maintained as separate literals here.
OOM_PATTERNS = ("out of memory", "outofmemory", "allocation failed", "failed to allocate",
                "vram budget", "not enough memory", "显存不足", "内存不足", "cuda error")


def tela_serve_args(policy):
    return str((policy or {}).get("tela_serve_args") or "")


def _serve_arg(args, flag):
    """从 tela_serve_args 里取一个启动参数值（支持 --flag value 与 --flag=value）。"""
    m = re.search(rf"{re.escape(flag)}(?:=|\s+)\"?([^\s\"]+)\"?", str(args or ""))
    return m.group(1) if m else None


def tela_window_args(args):
    """返回 (window_frames, window_rope)：int（缺省/非法时是原字符串或 None）。"""
    raw = _serve_arg(args, "--window-frames")
    frames = None
    if raw is not None:
        if raw.strip().lower() in ("0", "auto"):
            frames = raw.strip().lower()          # 交给门禁判错，不在这里吞掉
        else:
            try:
                frames = int(raw)
            except ValueError:
                frames = raw
    return frames, _serve_arg(args, "--window-rope")


def tela_required_window_frames(scenes, fps=24):
    """本工程 single_pass 段需要的最小窗口帧数（按真实段长 + 17j+5 网格）。"""
    import tela_window_plan as tw
    need = tw.MIN_WINDOW_FRAMES
    for sc in scenes or []:
        if str(sc.get("render_strategy") or "single_pass") != "single_pass":
            continue
        try:
            n = frames_from_seconds(sc.get("seconds", 0), fps)
        except (TypeError, ValueError, AttributeError):
            continue
        need = max(need, int(n))
    return need


def tela_single_pass_problems(policy, scenes, fps=24):
    """Tela 单次生成段的静态门禁；windowed_long_video 段由窗口计划单独校验。

    返回空列表 = 合同成立。CLI 通道不需要 serve 启动参数；server 通道才要求
    serve 启动参数覆盖本工程所有 single_pass 段。
    """
    import tela_window_plan as tw
    out, args = [], tela_serve_args(policy)
    transport = str((policy or {}).get("tela_transport") or "cli").lower()
    sampling = tw.SINGLE_PASS_MAX_FRAMES
    singles = [sc for sc in (scenes or [])
               if str(sc.get("render_strategy") or "single_pass") == "single_pass"]
    if not singles:
        return out
    need = tela_required_window_frames(singles, fps)
    for sc in singles:
        try:
            n = frames_from_seconds(sc.get("seconds", 0), fps)
        except (TypeError, ValueError, AttributeError):
            continue
        # 15s ordinary 只是默认生产策略目标；导演显式 single_pass 只要不超过引擎单次采样
        # 能力边界（sampling）就允许执行，不由生产窗口默认值反向截断或改写策略。
        if n > sampling:
            out.append(f"视频段 {sc.get('id', '?')}: single_pass 需要 {n} 帧，超过上游单次采样能力边界 "
                       f"{sampling} 帧；请在导演母稿确认后改用 windowed_long_video 或跨 Job 续接")
    if transport != "server":
        return out
    frames, rope = tela_window_args(args)
    if not args:
        out.append(f"tela_transport=server 时 execution-policy.json 缺 tela_serve_args："
                   f"serve 启动参数里要写 \"--window-frames {need} --window-rope global\"")
    elif frames is None:
        out.append(f"tela_serve_args 缺 --window-frames：本工程 single_pass 段需要 {need} 帧")
    elif isinstance(frames, str):
        out.append(f"tela_serve_args 的 --window-frames={frames!r} 不是正整数；本工程写 {need}")
    elif frames < need:
        out.append(f"tela_serve_args 的 --window-frames={frames} 小于本工程所需 {need} 帧；改成 {need}")
    if rope is None:
        out.append("tela_serve_args 缺 --window-rope：server 通道必须写 global")
    elif rope.strip().lower() != "global":
        out.append(f"tela_serve_args 的 --window-rope={rope} 不允许；同一连续动作要求 global")
    return out


def tela_window_log_verdict(text, expected=1):
    """读 Tela 日志里的 windows=N，核对是否等于构建期计算的 expected_windows。

    返回 (ok, detail, observed)。没有窗口记录时 observed=None：
    single_pass 可视为旧版单次采样通过；windowed 任务则必须是 UNVERIFIED，不能假装 PASS。
    """
    counts = [int(m.group(1)) for m in re.finditer(r"\bwindows\s*=\s*(\d+)", text or "", re.I)]
    if counts:
        saved = max(counts)
        return saved == int(expected), f"日志 windows={saved}（预期 {int(expected)}）", saved
    if re.search(r"context_window", text or "", re.I):
        return False, "日志出现 context_window 但读不到窗口数，无法确认", None
    if int(expected) > 1:
        return False, f"预期 windows={int(expected)}，但日志没有窗口统计（UNVERIFIED）", None
    return True, "无分窗记录（视为单次采样）", None


def tela_oom_hint(err):
    """爆显存 = 真实失败：把处理顺序写给用户，绝不用切窗/缩规格掩盖。"""
    if not any(p in str(err or "").lower() for p in OOM_PATTERNS):
        return ""
    return ("\n【显存不足】请先核实真实显存与失败阶段，释放占用后复核。"
            "\n  运行 capability render-plan --project P 查看当前候选与历史 OOM。"
            "\n  修改窗口需同步提示词块并重新审核构建。不会自动切窗、切换引擎或降低画质。")



def tela_log_path(server_url, policy=None):
    """tela serve 日志路径：policy.tela_server_log > 按端口推导（与启动器同名规则）。"""
    explicit = (policy or {}).get("tela_server_log")
    if explicit:
        return Path(str(explicit))
    try:
        port = urllib.parse.urlparse(str(server_url or "")).port or 8791
    except ValueError:
        port = 8791
    return BASE / ("tela-server.log" if port == 8791 else f"tela-server-{port}.log")


class TelaWindowMonitor:
    """窗口运行期验证：只读 tela serve 日志的新增行，不信任配置文件。

    实际 windows 数必须等于构建期计算的 expected_windows；single_pass 预期 1，
    windowed_long_video 预期 N。拿不到窗口统计时是 UNVERIFIED，不当作 PASS。"""

    def __init__(self, path, expected=1):
        self.path = Path(path)
        self.expected = int(expected or 1)
        self.offset = self.path.stat().st_size if self.path.is_file() else None

    def check(self, label, target=None):
        if self.offset is None:
            fail(f"无法验证窗口数：找不到 tela serve 日志 {self.path}。"
                 f"外接服务请把 execution-policy.json 的 tela_server_log 指到它的日志")
        try:
            size = self.path.stat().st_size
        except OSError as e:
            fail(f"无法验证窗口数：读不到 {self.path}（{e}）")
        if size < self.offset:                 # 日志被轮转/重建：从头再读
            self.offset = 0
        with self.path.open("rb") as f:
            f.seek(self.offset)
            chunk = f.read(size - self.offset).decode("utf-8", "replace")
        self.offset = size
        ok, detail, _ = tela_window_log_verdict(chunk, self.expected)
        if not ok:
            moved = ""
            tp = Path(target) if target else None
            if tp and tp.is_file():
                bad = tp.with_name(tp.stem + ".badwindows" + tp.suffix)
                try:
                    os.replace(str(tp), str(bad))
                    moved = f"；该产物已移出正式路径（{bad.name}），禁止进入合成"
                except OSError:
                    moved = "；该产物仍在正式路径，请手工删除后再跑"
            fail(f"窗口合同不一致：{label} {detail}。该段不判完成{moved}。"
                 f"核对 render_strategy / window_plan，修好后加 --retry-failed 重跑")
        log(f"  窗口数已验证：{label}（{detail}）")


def is_tela_template(graph):
    return (isinstance(graph, dict) and len(graph) == 1
            and next(iter(graph.values())).get("class_type") in TELA_CLASSES)


def tela_graph_node(graph, label):
    """Tela 模板必须恰好是一个 Tela 节点；返回 (节点号, 节点)。"""
    nodes = list(graph.items()) if isinstance(graph, dict) else []
    if len(nodes) != 1 or nodes[0][1].get("class_type") not in TELA_CLASSES:
        got = [n.get("class_type") for _, n in nodes][:6]
        fail(f"{label}：engine=tela 要求模板恰好是一个 Tela 节点（{' / '.join(TELA_CLASSES)}），"
             f"实际是 {len(nodes)} 个节点 {got}——ComfyUI 工作流不能用于 Tela，"
             f"请改用 templates/tela/ 下的模板")
    return str(nodes[0][0]), nodes[0][1]


def tela_slot_keys(inputs, prefix="ref_image_"):
    """取出一族槽键并按槽号排序（ref_image_0, ref_image_1, ...）。"""
    keys = []
    for k in (inputs or {}):
        if k.startswith(prefix) and k[len(prefix):].isdigit():
            keys.append((int(k[len(prefix):]), k))
    return [k for _, k in sorted(keys)]


def tela_version_tuple(v):
    """'0.5.4' → (0, 5, 4)；取不到返回 ()。"""
    m = re.findall(r"\d+", str(v or ""))
    return tuple(int(x) for x in m[:3]) if m else ()


def tela_supports_multi_guide(v):
    """单请求多引导视频（<Video 1..K>）从 0.4.36 起支持；旧版只能一条。"""
    t = tela_version_tuple(v)
    return bool(t) and t >= (0, 4, 36)


# 兼容性口径与 tools/compat.py 保持一致（Runner 会被复制进工程，不能反向依赖仓库）；
# tests/test_compat.py 校验两处常量不漂移。
TELA_MIN_VERSION = (0, 4, 31)
TELA_BASELINE_VERSION = (0, 6, 1)
TELA_FEATURE_FLOORS = (
    ((0, 6, 1), "首尾帧与 --ref 图片/视频、--refmod 及不冲突 --pins 组合（碰撞帧号快速失败）"),
    ((0, 6, 0), "Latent Extend（.safetensors 续接 + --decode=off + tela decode）、"
                "--prefix-noise-aug、--residency keep|park、--one-shot、--ram-budget、"
                "TELA_HOST_PIN_LIMIT_MB、--ref :w<range> 窗口作用域 / :prompt 纯提示参考 / --prompt-refs"),
    ((0, 5, 26), "serve 按需加载/空闲卸载 --start-free / --idle-unload-seconds、SM120 NVFP4/FP8 内核"),
    ((0, 5, 24), "Spectral speed --spectral speed / NVENC --video-codec h264_nvenc --video-preset"),
    ((0, 5, 24), "LiteCa 步缓存 --step-cache liteca（10+ 步确定性 ODE）"),
    ((0, 5, 23), "Spectral Tracing 粗到细 DCT 采样 --spectral on|speed"),
    ((0, 5, 22), "可选 FP16 视频解码 vae-video-dec=fp16"),
    ((0, 4, 36), "单请求多 guide 槽（guide_mode=slots）"),
    ((0, 5, 0), "tela serve --api-key / TELA_API_KEY"),
    ((0, 5, 0), "文本量化 text=auto / nvfp4 / nvfp4a8"),
)


TELA_UNSUPPORTED_CC = frozenset((75, 80))


def tela_gpu_state(gpu: dict) -> tuple[str, str]:
    """(state, message)：supported / untested / unsupported / unavailable。

    与 tools/tela_env.py 同一口径：doctor 只给 supported/untested，sm_75/sm_80 按官方
    README 额外判死；缺 support 的旧版 doctor 不凭空放行。
    """
    if not gpu.get("ok"):
        return "unavailable", f"CUDA 不可用：{gpu.get('name') or '未检测到显卡'}"
    cc = gpu.get("cc")
    name = gpu.get("name") or "未识别显卡"
    support = str(gpu.get("support") or "").strip().lower()
    arch = f"sm_{cc}" if cc is not None else "未知架构"
    if support in ("unsupported", "not_supported") or cc in TELA_UNSUPPORTED_CC:
        return "unsupported", (f"Tela 不支持 {name}（{arch}）：官方只支持 RTX 30/40/50 与指定数据中心卡，"
                               f"sm_75 / sm_80 明确排除；CUDA 可用不等于 Tela 能跑")
    return "supported", ""


def tela_gpu_gate(gpu: dict, channel: str) -> None:
    """Runner 的硬件门禁：明确不支持直接停；未测试只警告，不伪装成已验证。"""
    state, msg = tela_gpu_state(gpu)
    if state == "unsupported":
        fail(f"Tela 硬件不兼容（{channel}）：{msg}")
    if state == "untested":
        log(f"Tela 硬件警告（{channel}）：{msg}")


def tela_compat(version) -> tuple[list[str], list[str]]:
    """返回 (阻断项, 提示项)。只判版本，不启动、不下载。"""
    v = tela_version_tuple(version)
    if not v:
        return [], ["读不到 Tela 版本：按最低兼容 "
                    f"{'.'.join(map(str, TELA_MIN_VERSION))} 处理，不阻断"]
    block: list[str] = []
    notes = [f"Tela {'.'.join(map(str, v))}：最低版本 "
             f"{'.'.join(map(str, TELA_MIN_VERSION))}，能力对照基线 "
             f"{'.'.join(map(str, TELA_BASELINE_VERSION))}；第三方支持即默认可用"]
    if v < TELA_MIN_VERSION:
        block.append(f"Tela {'.'.join(map(str, v))} 低于最低支持 "
                     f"{'.'.join(map(str, TELA_MIN_VERSION))}：/v1/videos 异步任务流可能不可用，先升级")
    for floor, what in TELA_FEATURE_FLOORS:
        if v < floor:
            notes.append(f"Tela {'.'.join(map(str, v))} 不支持 {what}（需要 "
                         f"{'.'.join(map(str, floor))}+）")
    return block, notes


def tela_guide_capacity(graph):
    """模板里 ref_video_* 槽数（原始模板，不含运行时摘槽）。"""
    nid, node = tela_graph_node(graph, "Tela 模板")
    return len(tela_slot_keys((node.get("inputs") or {}), "ref_video_"))


def tela_opt_str(v):
    """模板值 → 命令行 / options 用的字符串。"""
    if isinstance(v, bool):
        return "on" if v else "off"
    return str(v)


_TELA_REF_MOD_RE = re.compile(
    r"^(?:w\d+(?:-\d+)?(?:,\d+)*|prompt|match|max|\d+(?:\.\d+)?mp|\d+x\d+)$", re.I)


def tela_split_mask(spec):
    """拆出 --mask 的修饰后缀：:invert / :grow=<px> / :feather=<px>。"""
    s = str(spec)
    mods = []
    while True:
        head, sep, tail = s.rpartition(":")
        if not (sep and tail and "/" not in tail and "\\" not in tail):
            break
        if not re.match(r"^(?:invert|grow=\d+|feather=\d+)$", tail, re.I):
            break
        mods.insert(0, tail)
        s = head
    return s, ":".join(mods)


def tela_split_ref(path):
    """拆出 --ref 的修饰后缀：:WxH / :Xmp / :match / :max / :w<spec> / :prompt（Tela 0.6.x）。

    修饰串整段留在返回值第二项（按原顺序以冒号连接），注入路径时原样拼回；
    冒号必须在最后一个路径分隔符之后，盘符冒号与文件名里的冒号不算。
    """
    s = str(path)
    mods = []
    while True:
        head, sep, tail = s.rpartition(":")
        if not (sep and tail and "/" not in tail and "\\" not in tail):
            break
        if not _TELA_REF_MOD_RE.match(tail):
            break
        mods.insert(0, tail)
        s = head
    return s, ":".join(mods)


def tela_check_ext(path, label, exts, pre):
    """参考输入的扩展名必须在 Tela 认的清单里，否则 Tela 连任务都不收。"""
    ext = Path(str(path)).suffix.lower()
    if ext not in exts:
        pre.append(f"{label} 的扩展名 {ext or '（无）'} Tela 不认（{' '.join(exts)}）：{path}")


def tela_probe_video(path):
    """ffprobe 读引导视频的 (fps, 帧数, 有无音轨)；读不到返回 (None, None, None)。"""
    fp = shutil.which("ffprobe")
    if not fp:
        return None, None, None
    try:
        r = subprocess.run([fp, "-v", "error", "-show_entries",
                            "stream=codec_type,r_frame_rate,nb_frames,duration:format=duration",
                            "-of", "json", str(path)], capture_output=True, text=True, timeout=60)
        doc = json.loads(r.stdout or "{}")
    except Exception:
        return None, None, None
    fps = frames = None
    has_audio = False
    for st in doc.get("streams") or []:
        if st.get("codec_type") == "audio":
            has_audio = True
        elif st.get("codec_type") == "video" and fps is None:
            num, _, den = str(st.get("r_frame_rate") or "").partition("/")
            try:
                fps = float(num) / float(den or 1) if num else None
            except (ValueError, ZeroDivisionError):
                fps = None
            dur = st.get("duration") or (doc.get("format") or {}).get("duration")
            try:
                frames = (int(st["nb_frames"]) if str(st.get("nb_frames", "")).isdigit()
                          else int(round(float(dur) * fps)) if dur and fps else None)
            except (ValueError, TypeError):
                frames = None
    return fps, frames, has_audio


def tela_check_guide(label, path, frames, graph, pre):
    """引导视频（<Video 1>）的约束：必须 24 fps（Tela 硬约束）；比本段长时只按开头几帧做动作
    （Tela 没有起点偏移）；模板 audio=forced 时它必须带音轨。"""
    fps, n, has_audio = tela_probe_video(path)
    if fps is None:
        log(f"（读不到 {Path(path).name} 的帧率：无法核对引导视频是否 24 fps，交给 tela 判定）")
    elif abs(fps - 24) > 1e-3:
        pre.append(f"{label}：引导视频是 {fps:g} fps，Tela 要求 24 fps——"
                   f"先用 ffmpeg 把它转成 24 fps 再做 video_ref：{path}")
    elif not n or n / fps > CF_MAX_GUIDE_SECONDS:
        pre.append(f"{label}：引导视频帧数未知或超出 {CF_MAX_GUIDE_SECONDS:g}s，先核实并切片：{path}")
    elif n > frames:
        log(f"（注意 {label}：引导视频 {n} 帧比本段的 {frames} 帧长，Tela 只按它开头的 {frames} 帧做动作；"
            f"要做后面那段动作，先按 source_range 剪出对应的引导片段）")
    _, node = tela_graph_node(graph, label)
    if str((node.get("inputs") or {}).get("audio") or "") == "forced" and fps is not None and not has_audio:
        pre.append(f"{label}：模板 audio=forced 要用引导视频的音轨，但 {Path(path).name} 没有音轨——"
                   f"把模板 audio 改成 generate，或换带音轨的引导视频")


def cf_check_guide(label, path, seconds, pre):
    """参考视频的硬约束：24 fps、2–10 s、至少 5 帧。
    超过 10 s 直接拦下——参考视频是「一段连续动作」，Runner 不做自动截断，
    否则被截掉的后半段动作不会生效、用户却以为已经迁移了。"""
    fps, n, _ = tela_probe_video(path)
    if fps is None:
        log(f"（读不到 {Path(path).name} 的帧率：无法核对 CF 引导视频是否 24 fps，交给工作流判定）")
        return
    if abs(fps - 24) > 1e-3:
        pre.append(f"{label}：引导视频是 {fps:g} fps，H3 参考视频要求 24 fps——"
                   f"先转码再用：{path}")
    if n:
        dur = n / 24.0
        if dur < 2:
            pre.append(f"{label}：引导视频 {n} 帧（约 {dur:.1f}s）太短——H3 参考视频至少要 2 s：{path}")
        elif dur > CF_MAX_GUIDE_SECONDS:
            pre.append(f"{label}：引导视频 {n} 帧（约 {dur:.1f}s）超过单条 {CF_MAX_GUIDE_SECONDS:g}s 上限——"
                       f"先剪到 ≤{CF_MAX_GUIDE_SECONDS:g}s 再用（Runner 不自动截断）：{path}")
        if n < 5:
            pre.append(f"{label}：引导视频只有 {n} 帧，H3 参考视频至少要 5 帧（约 0.2 s）")


def tela_sampling_inputs(inputs):
    """Tela replays options in order. A later steps option clears explicit knots."""
    ins = dict(inputs)
    knots = ins.get("knots")
    if knots in (None, "", []):
        return ins
    if not isinstance(knots, str):
        raise ValueError("Tela knots 需要逗号分隔的采样节点")
    try:
        values = [float(v) for v in knots.split(",")]
    except ValueError as exc:
        raise ValueError("Tela knots 中有无效数字") from exc
    if (len(values) < 2 or not all(0 <= v <= 1 for v in values)
            or any(a <= b for a, b in zip(values, values[1:]))):
        raise ValueError("Tela knots 至少需要两个 [0,1] 内严格递减的节点")
    steps = ins.pop("steps", None)
    if steps not in (None, "", 0, len(values) - 1, str(len(values) - 1)):
        raise ValueError(f"Tela steps={steps} 与 knots 的 {len(values)-1} 个区间不符。"
                         "请匹配步数和曲线，或清空 knots 以使用 steps + shift 自动调度")
    return ins


def tela_build(graph, stage, chain_frame):
    """把填好值的 Tela 节点转成统一请求。stage(path) 把本机文件换成 Tela 可读的安全路径；
    chain_frame(path) 取续接末帧。返回 dict：
      kind / nid     video | image；模板节点号
      prompt         提示词正文
      body           tela serve 的 JSON（图片通道再补 response_format）
      argv           tela render 的参数表（不含子命令、--prompt、--ref、--audio、-o）
      refs           图片 / 视频参考输入，顺序 = 参考图 → 续接末帧 → Video
      inputs         [(提示词里的叫法, 来源文件名)]，提示词编号以它为准
      audio_file     外部音频的安全路径（没有则 None）
      audio_mode     模板的 audio 模式词（没有则 ""）
    """
    nid, node = tela_graph_node(graph, "Tela 模板")
    ins = tela_sampling_inputs(node.get("inputs") or {})
    kind = "image" if node["class_type"] == TELA_IMAGE_CLASS else "video"
    pictures = [ins.pop(k) for k in tela_slot_keys(ins) if ins.get(k)]
    gkeys = tela_slot_keys(ins, "ref_video_")
    guides = [str(ins[k]) for k in gkeys if ins.get(k)]
    for k in gkeys:
        ins.pop(k, None)
    chain = str(ins.pop("chain_last_frame", "") or "")
    audio_file = str(ins.pop("ref_audio_0", "") or "")
    voice_refs_raw = ins.pop("voice_reference_files", None) or []
    if not isinstance(voice_refs_raw, list):
        voice_refs_raw = [voice_refs_raw]
    prompt = str(ins.pop("prompt", "") or "")

    def safe(spec):
        path, size = tela_split_ref(spec)
        return stage(path) + (":" + size if size else "")

    def keyframe(spec):
        """first_frame / last_frame 的来源：图片原样暂存；视频（上一段产物）取末帧。"""
        path, _ = tela_split_ref(str(spec))
        if Path(path).suffix.lower() in TELA_VIDEO_EXTS:
            return chain_frame(path)
        return stage(path)

    refs, names = [safe(p) for p in pictures], [Path(tela_split_ref(p)[0]).name for p in pictures]
    if chain:
        # 官方 I2V 配方：首帧当参考图并按画布尺寸送入（--ref start.png:WxH --size WxH），
        # 这里是它的续接版——上一段末帧排在角色参考图之后，成为最后一张 <Picture N>
        w, h = ins.get("width"), ins.get("height")
        size = (f":{int(w)}x{int(h)}"
                if isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0 else "")
        refs.append(chain_frame(chain) + size)
        names.append(Path(tela_split_ref(chain)[0]).name + " 末帧")
    if guides:
        for gvid in guides:
            refs.append(stage(gvid))
            names.append(Path(tela_split_ref(gvid)[0]).name)
    audio_safe = stage(audio_file) if audio_file else None
    voice_safe = [stage(str(p)) for p in voice_refs_raw if p]
    if audio_safe and voice_safe:
        fail("同一段不能同时配置交付音轨 audio_file 与音色参考 voice_references："
             "音色参考只锁身份，正式对白必须由 H3 原生生成")
    n_pic = len(pictures) + bool(chain)
    labels = []
    for i in range(1, len(refs) + 1):
        if i <= n_pic:
            labels.append(f"<Picture {i}>")
        else:
            labels.append(f"<Video {i - n_pic}>")
    for i, vsafe in enumerate(voice_safe, 1):
        refs.append(vsafe)
        labels.append(f"<Audio {i}>")
        names.append(Path(str(voice_refs_raw[i - 1])).name)
    if audio_safe:
        labels.append(f"<Audio {len(voice_safe) + 1}>")
        names.append(Path(audio_file).name)
    inputs = list(zip(labels, names))
    body, argv, audio_mode = {"prompt": prompt}, [], ""
    for key in sorted(ins):
        v = ins[key]
        if v is None or v == "" or (key == "steps" and not v):
            continue                                  # 空值不下发，交给 Tela 自己的缺省
        if key == "audio":
            if str(v) not in TELA_AUDIO_MODES:
                fail("Tela 模板的 audio 只能是 forced / generate / none；"
                     "外部音频文件请用 audio_input 映射到 ref_audio_0")
            audio_mode = str(v)
            body["audio"] = audio_mode
            continue
        if key == "lora":
            specs = [str(s) for s in (v if isinstance(v, list) else [v]) if s]
            # 第一条 lora= 就会清掉预置缺省（apply_lora），none 写法照样可用
            body.setdefault("options", []).extend("lora=" + s for s in specs)
            argv += [x for s in specs for x in ("--lora", s)]
            continue
        if key == "quant":
            parts = [t.strip() for t in str(v).split(",") if t.strip()]
            body["quant"] = ",".join(parts)
            argv += [x for t in parts for x in ("--quant", t)]
            continue
        if key == "checkpoint":
            # 两个接口都用 model 选权重（apply_model_field → checkpoint= 选项）；
            # 不给 model 时 tela serve 会用预置的缺省权重，那不是模板声明的这份
            body["model"] = str(v)
            argv += ["--checkpoint", str(v)]
            continue
        if key in ("canvas", "mask"):
            path, mods = (tela_split_ref(v) if key == "canvas" else tela_split_mask(v))
            v = stage(path) + (":" + mods if mods else "")
            body[key] = v
            argv += ["--" + key, v]
            continue
        if key in ("first_frame", "last_frame"):
            v = keyframe(v)
            body[key] = v
            argv += ["--" + key.replace("_", "-"), v]
            continue
        values = v if isinstance(v, list) else [v]
        if key in TELA_JSON_FIELDS and not isinstance(v, list):
            body[key] = v
        else:
            body.setdefault("options", []).extend(f"{key}={tela_opt_str(x)}" for x in values)
        argv += [x for item in values for x in ("--" + key.replace("_", "-"), tela_opt_str(item))]
    # HTTP 的 audio 键只收模式词；独立音频文件（音色参考或外部音轨）放进 refs。
    # 音色参考必须显式 generate：Tela 单音频且未声明 --audio 时缺省可能按 forced 处理。
    if voice_safe and not audio_safe:
        audio_mode = "generate"
        body["audio"] = "generate"
        if "--audio" in argv:
            ai = argv.index("--audio")
            del argv[ai:ai + 2]
    body["refs"] = refs + ([audio_safe] if audio_safe else [])
    return {"nid": nid, "kind": kind, "prompt": prompt, "body": body, "argv": argv,
            "refs": refs, "inputs": inputs, "audio_file": audio_safe,
            "voice_refs": voice_safe, "audio_mode": audio_mode}


def tela_fp16_decoder(quant, version):
    if "vae-video-dec=fp16" not in [part.strip() for part in quant.split(",")]:
        return None
    if tela_version_tuple(version) < (0, 5, 22):
        fail("vae-video-dec=fp16 需要确认目标 Tela 版本至少为 0.5.22，请核对实际 CLI 或服务端版本")
    return "minimax_h3_video_vae_fp16.safetensors"


def tela_needs(graphs):
    """模板需要的权重：checkpoint、LoRA、DWD Adapter、量化串。"""
    ckpts, loras, adapters, quant = [], [], [], ""
    for g in graphs:
        if not g:
            continue
        _, node = tela_graph_node(g, "Tela 模板")
        ins = node.get("inputs") or {}
        ck = str(ins.get("checkpoint") or "")
        if ck and ck not in ckpts:
            ckpts.append(ck)
        specs = ins.get("lora") or []
        for spec in (specs if isinstance(specs, list) else [specs]):
            name = str(spec).split(":")[0]
            if name and name != "none" and name not in loras:
                loras.append(name)
        dwd = str(ins.get("dwd_adapter") or "")
        if dwd and dwd not in adapters:
            adapters.append(dwd)
        quant += str(ins.get("quant") or "") + ","
    return ckpts, loras, adapters, quant


def tela_format_tag(text):
    """从权重名/量化串取格式标签，用于 checkpoint 与 quant 的自洽核对。
    只认明确 token；取不到返回空串（不判、不猜）。"""
    t = str(text or "").lower()
    m = re.search(r"dit=([a-z0-9]+)", t)   # 只认 dit 段：vae-video-dec=int8 不参与 DiT 格式判定
    if m:
        t = m.group(1)
    for tag, pats in (("NVFP4", ("nvfp4", "fp4")),
                      ("W6A8", ("w6a8",)),
                      ("INT8", ("int8", "w8a")),
                      ("INT4", ("int4", "w4a")),
                      ("BF16", ("bf16",))):
        if any(p in t for p in pats):
            return tag
    return ""


def tela_check_quant_pair(ckpts, quant, label="模板"):
    """checkpoint 与 DiT 量化必须成对：INT8 权重配 NVFP4 量化这类错配在提交前拦下。"""
    q_tag = tela_format_tag(quant)
    if not q_tag:
        return
    for c in ckpts:
        c_tag = tela_format_tag(c)
        if c_tag and c_tag != q_tag:
            fail(f"{label}的 checkpoint {c} 是 {c_tag}，但 quant={quant} 属于 {q_tag}；"
                 f"checkpoint 与 quant 必须成对统一，不能只改一个")


def tela_local_weight_file(name):
    """显式写出的本机权重路径存在时直接认（模型清单只作推荐，不做白名单）。"""
    s = str(name or "").strip()
    if not s or not (Path(s).is_absolute() or "/" in s or "\\" in s):
        return False
    try:
        return Path(s).expanduser().is_file()
    except OSError:
        return False


def tela_quant_pairs(graphs):
    """每个模板自己的 (checkpoint, quant) 对。

    一个工程可以同时有视频模板（dit=int8）与图片模板（dit=bf16）：把两份 quant
    串拼成一条再去对整张权重表，会把「图片方向正确」误判成「视频方向错配」。
    """
    pairs = []
    for g in graphs:
        if not g:
            continue
        try:
            _, node = tela_graph_node(g, "Tela 模板")
        except Exception:
            continue
        ins = node.get("inputs") or {}
        ck = str(ins.get("checkpoint") or "")
        if ck:
            pairs.append((ck, str(ins.get("quant") or "")))
    return pairs


def _short_path(path):
    """Windows 8.3 短路径（ADMINI~1 这种）：中文用户名 / 中文目录下也能拿到纯 ASCII 路径。
    卷上禁用了 8.3 名时返回的还是原名，由调用方判断是否 ASCII。"""
    if os.name != "nt":
        return ""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        return buf.value if ctypes.GetShortPathNameW(str(path), buf, 1024) else ""
    except Exception:
        return ""


def tela_workdir(policy):
    """Tela 工作目录（输入暂存、续接帧、提示词文件、产物落地）。必须是纯 ASCII 路径：
    Tela 是窄字符入口，Windows 下非 ASCII 路径不可靠。优先 execution-policy.json 的 tela_workdir。"""
    cands = [Path(policy["tela_workdir"])] if policy.get("tela_workdir") else []
    cands += [BASE / ".tela-work", Path(tempfile.gettempdir()) / "h3-tela-work"]
    for c in cands:
        try:
            c.mkdir(parents=True, exist_ok=True)
            r = c.resolve()
        except Exception:
            continue
        if str(r).isascii():
            return r
        short = _short_path(r)                    # 非 ASCII 时再试一次短路径
        if short and short.isascii() and Path(short).is_dir():
            return Path(short)
    fail("找不到纯 ASCII 的 Tela 工作目录（Tela 是窄字符入口，非 ASCII 路径不可靠）："
         "请在 execution-policy.json 里把 tela_workdir 设成一个纯 ASCII 路径")


class TelaJobGone(EngineJobGone):
    """历史兼容名：语义等同引擎通用的 EngineJobGone（见定义处）。"""


class TelaClient(ComfyClient):
    """tela serve 通道（HTTP /v1/*）。方法面与 ComfyClient 相同：run_one 不需要知道引擎。"""
    transport = "server"

    def __init__(self, base_url, workdir, timeout_s=None, poll_s=2.0):
        super().__init__(base_url, timeout_s=timeout_s, poll_s=poll_s)
        self.workdir = Path(workdir)
        self._jobs = {}                    # 任务号 → 请求（图片任务是同步接口，没有服务端任务号）
        self._img_seq = 0
        self._version = None               # 服务端版本（首次 health 时取，用于能力判定）
        self.tela_version = ()             # 供 Tela 0.5.23+ 优化项按版本裁决
        self.optimizations = {}            # execution-policy.json 的 tela_* 优化开关
        self.optimization_skips = {}       # job 级跳过说明，避免每次重复刷日志
        self.window_frames = 0             # server 启动参数/CLI 命令行的 --window-frames；>0 时 spectral 禁用

    def _http_ref(self, spec, mask_hint=False):
        """本机参考文件转 data URI：0.5.22+ 的 HTTP 接口默认拒绝服务端本地路径。"""
        text = str(spec)
        if text.startswith(("data:", "http://", "https://")):
            return text
        path, size = (tela_split_mask(text) if mask_hint else tela_split_ref(text))
        p = Path(path)
        if not p.is_file() and mask_hint:
            path, size = tela_split_ref(text)
            p = Path(path)
        if not p.is_file():
            return text
        mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        encoded = base64.b64encode(p.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{encoded}" + (":" + size if size else "")

    def _optimize_graph(self, graph):
        """按版本/渲染形态补 Tela 0.5.23+ 优化参数，返回 (graph 副本, 实际补的项)。"""
        try:
            import tela_optimizations as topt
        except Exception:
            return graph, {}
        g = copy.deepcopy(graph)
        nid, node = tela_graph_node(g, "Tela 模板")
        ins = node.get("inputs") or {}
        kind = "image" if node["class_type"] == TELA_IMAGE_CLASS else "video"
        windowed = bool((getattr(self, "expected_windows", 1) or 1) > 1
                        or int(getattr(self, "window_overlap", 0) or 0) > 0
                        or str(getattr(self, "window_blend", "") or ""))
        wf = getattr(self, "window_frames", 0)
        wf_active = (wf is None
                     or (isinstance(wf, (int, float)) and not isinstance(wf, bool) and wf > 0)
                     or (isinstance(wf, str) and wf.strip().lower() not in ("", "0", "off", "none")))
        if self.transport == "cli" and not windowed:
            # CLI 单窗/单次任务会在 submit 里省略 --window-frames，可解锁 spectral。
            wf_active = False
        applied, _notes = topt.resolve(
            ins, kind=kind, version=getattr(self, "tela_version", ()),
            policy=getattr(self, "optimizations", None) or {},
            windowed=windowed, window_blend=getattr(self, "window_blend", "") or "",
            window_frames_active=wf_active,
            extend=bool(getattr(self, "extend_plan", None) or getattr(self, "extend_source", None)))
        added = {k: v for k, v in applied.items() if not (k in ins and ins.get(k) not in (None, "", 0, False))}
        if added:
            node["inputs"] = dict(ins, **added)
            log("Tela 优化：" + "，".join(f"{k}={v}" for k, v in sorted(added.items())))
        return g, added

    def _auth(self, headers=None):
        """tela 0.5.x 起 `serve --api-key` / `TELA_API_KEY` 会拦下所有 /v1/* 路由：
        启动器拉起的 serve 会继承同一个环境变量，所以客户端也按它带 Bearer。"""
        key = os.environ.get("TELA_API_KEY") or ""
        merged = dict(headers or {})
        if key:
            merged.setdefault("Authorization", "Bearer " + key)
        return merged

    def _get(self, path, params=None, binary=False, timeout=60, headers=None):
        return super()._get(path, params=params, binary=binary, timeout=timeout,
                            headers=self._auth(headers))

    def _post(self, path, payload, headers=None, timeout=120):
        return super()._post(path, payload, headers=self._auth(headers), timeout=timeout)

    def version(self):
        """服务端版本字符串（如 "0.5.4"）；取不到返回 ""。多 guide 支持靠它判定。"""
        if self._version is None:
            try:
                self._version = str(self._get("/health", timeout=5).get("version") or "")
            except Exception:
                return ""
        return self._version

    @staticmethod
    def _sid(jid):
        """任务号 = 模板节点号 + '~' + 通道内任务号；续跑时据此知道产物该挂在哪个节点下。"""
        jid = str(jid)
        return jid.split("~", 1)[1] if "~" in jid else jid

    @staticmethod
    def _log_inputs(req):
        """每个 <Picture N> / <Video 1> / <Audio 1> 对应哪个文件，写进 run.log：提示词里的编号以它为准。"""
        if req["inputs"]:
            log("  Tela 输入：" + "，".join(f"{a}={b}" for a, b in req["inputs"]))

    # ---- 文件暂存 ----
    @staticmethod
    def _file_key(path):
        st = Path(path).stat()
        return hashlib.sha1(f"{Path(path).name}|{st.st_size}|{st.st_mtime_ns}"
                            .encode("utf-8")).hexdigest()[:16]

    def _stage_path(self, path):
        """非 ASCII 路径复制进工作目录；ASCII 路径原样交给 Tela。"""
        src = Path(path)
        if not src.is_file():
            fail(f"Tela 输入文件不存在：{src}")
        abs_ = src.resolve()
        if str(abs_).isascii():
            return abs_.as_posix()
        dst = self.workdir / "in" / (self._file_key(abs_) + abs_.suffix.lower())
        if not dst.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(abs_, dst)
        self._preprocess.append({"kind": "stage_copy", "source_file": abs_.as_posix(),
                                 "submitted_file": dst.as_posix(),
                                 "source_sha256": hashlib.sha256(abs_.read_bytes()).hexdigest(),
                                 "submitted_sha256": hashlib.sha256(dst.read_bytes()).hexdigest()})
        return dst.as_posix()

    def _chain_frame(self, path):
        """续接：取上一段视频的末帧，作为最后一张 <Picture N>（Ref2VA 的首帧接续）。需要 ffmpeg。"""
        src = Path(path)
        if not src.is_file():
            fail(f"续接源视频不存在：{src}（续接段依赖前一段的产物：先跑完前一段，"
                 f"或等主工程产出后再跑变体）")
        ff = shutil.which("ffmpeg")
        if not ff:
            fail("续接需要 ffmpeg 提取上一段的末帧，但 PATH 里没有 ffmpeg")
        dst = self.workdir / "chain" / (self._file_key(src.resolve()) + ".png")
        if not dst.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(f".{dst.stem}.{os.getpid()}.tmp.png")
            # 只解码最后一秒；-update 1 让每帧覆盖同一个文件，落盘的就是末帧
            r = subprocess.run([ff, "-v", "error", "-y", "-sseof", "-1", "-i", str(src),
                                "-update", "1", str(tmp)], capture_output=True, text=True)
            if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size < 512:
                fail(f"提取续接末帧失败：{src.name}：{(r.stderr or '')[-600:]}")
            os.replace(tmp, dst)
        self._preprocess.append({"kind": "derived_last_frame", "source_file": src.resolve().as_posix(),
                                 "submitted_file": dst.as_posix(),
                                 "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
                                 "submitted_sha256": hashlib.sha256(dst.read_bytes()).hexdigest()})
        return dst.as_posix()

    # ---- 请求准备 ----
    def _prepare(self, graph):
        self._preprocess = []
        graph, applied = self._optimize_graph(graph)
        req = tela_build(graph, self._stage_path, self._chain_frame)
        req["optimizations"] = applied
        tag = hashlib.sha1(json.dumps(req["body"], sort_keys=True, ensure_ascii=False)
                           .encode("utf-8")).hexdigest()[:12] + f"-{len(self._jobs):04d}"
        out = self.workdir / "out" / (tag + (".png" if req["kind"] == "image" else ".mp4"))
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists():
            out.unlink()                  # Tela 对已存在的 -o 目标会改名避让，绝不复用旧文件
        req["tag"], req["out"] = tag, out
        if self.transport == "server":
            body = req["body"]
            # serve 启动时已经固定权重与量化；0.5.22+ 的 HTTP 接口会把请求里的
            # quant/model 当成 job 级选项而拒绝，这里不重复下发。
            body.pop("quant", None)
            if isinstance(body.get("refs"), list):
                body["refs"] = [self._http_ref(x) for x in body["refs"]]
            for key in ("first_frame", "last_frame"):
                if body.get(key):
                    body[key] = self._http_ref(body[key])
            for key in ("canvas", "mask"):
                if body.get(key):
                    body[key] = self._http_ref(body[key], mask_hint=(key == "mask"))
        return req

    @staticmethod
    def _outputs(job):
        key = "images" if job["kind"] == "image" else "videos"
        return {str(job["nid"]): {key: [{"filename": str(job["out"]),
                                         "subfolder": "", "type": "tela"}]}}

    # ---- ComfyClient 方法面 ----
    def health(self):
        try:
            return self._get("/health", timeout=3).get("status") == "ok"
        except Exception:
            return False

    def upload(self, file_path):
        return str(Path(file_path).resolve())      # Tela 读本机文件；暂存在提交时按需进行

    def models(self):
        out = self._get("/v1/models", timeout=30)
        return [str(x.get("id")) for x in (out.get("data") or []) if isinstance(x, dict)]

    def submit(self, graph):
        req = self._prepare(graph)
        self._log_inputs(req)
        sent_body, endpoint = req["body"], "/v1/videos"
        if req["kind"] == "video":
            out = self._post("/v1/videos", req["body"])
            jid = out.get("id")
            if not jid:
                fail(f"tela 未返回任务 id：{json.dumps(out, ensure_ascii=False)[:800]}")
        else:
            sent_body = dict(req["body"], response_format="b64_json")
            endpoint = "/v1/images/edits" if (
                req["body"].get("refs") or req["body"].get("canvas") or req["body"].get("mask")
            ) else "/v1/images/generations"
            out = self._post(endpoint, sent_body, timeout=self.timeout_s)   # 图片接口同步：渲染多久等多久
            data = (out.get("data") or [{}])[0]
            if not data.get("b64_json"):
                fail(f"tela 图片接口没有返回 b64_json：{json.dumps(out, ensure_ascii=False)[:600]}")
            req["out"].write_bytes(base64.b64decode(data["b64_json"]))
            self._img_seq += 1
            jid = f"img-{self._img_seq}"
        full = f"{req['nid']}~{jid}"
        self._jobs[full] = req
        self._record_request(req, endpoint=endpoint, prompt_id=full, extra_payload=sent_body)
        return full

    def _record_request(self, req, *, endpoint, prompt_id, extra_payload=None):
        refs = list(req.get("refs") or [])
        ref_i = 0
        audio_i = 0
        voice_list = list(req.get("voice_refs") or [])
        details = []
        preprocess = list(getattr(self, "_preprocess", []))
        for label, name in req.get("inputs") or []:
            if str(label).startswith("<Picture") or str(label).startswith("<Video"):
                raw = refs[ref_i] if ref_i < len(refs) else str(name)
                ref_i += 1
                try:
                    submitted = tela_split_ref(raw)[0]
                except Exception:
                    submitted = str(raw)
            elif str(label).startswith("<Audio"):
                if audio_i < len(voice_list):
                    raw = voice_list[audio_i]
                    audio_i += 1
                    try:
                        submitted = tela_split_ref(raw)[0]
                    except Exception:
                        submitted = str(raw)
                else:
                    submitted = str(req.get("audio_file") or name)
            else:
                submitted = str(name)
            source = next((pp.get("source_file") for pp in preprocess
                           if pp.get("submitted_file") == submitted), submitted)
            details.append({"label": str(label), "control": "reference",
                            "source_file": source, "submitted_file": submitted,
                            "sha256": hashlib.sha256(Path(submitted).read_bytes()).hexdigest()
                            if Path(submitted).is_file() else None})
        for key, control in (("first_frame", "first_frame"), ("last_frame", "last_frame")):
            val = (req.get("body") or {}).get(key)
            if val:
                try:
                    submitted = tela_split_ref(str(val))[0]
                except Exception:
                    submitted = str(val)
                source = next((pp.get("source_file") for pp in preprocess
                               if pp.get("submitted_file") == submitted), submitted)
                details.append({"label": key, "control": control, "source_file": source,
                                "submitted_file": submitted,
                                "sha256": hashlib.sha256(Path(submitted).read_bytes()).hexdigest()
                                if Path(submitted).is_file() else None})
        payload = dict(req.get("body") or {}) if extra_payload is None else extra_payload
        self.last_request = {
            "engine": "tela", "transport": self.transport, "endpoint": endpoint,
            "payload": payload, "prompt": req.get("prompt", ""), "prompt_id": prompt_id,
            "pins": (req.get("body") or {}).get("pins"),
            "inputs_detail": details,
            "preprocess": preprocess,
        }

    def reclaim(self, jid):
        """上次提交 / 等待中断的任务若仍在服务端，返回它的任务卡：
        run_one 据此续等取回，而不是把同一段再提交一遍。"""
        try:
            return self.history(jid)
        except Exception:
            return None

    def history(self, jid):
        sid = self._sid(jid)
        if sid.startswith("img-"):
            # 图片是同步接口：结果在 submit 返回前就已落盘；进程若在那之前中断，结果找不回
            if jid not in self._jobs:
                return {"status": "failed",
                        "error": {"message": "同步图片任务的结果没有落盘（上次进程在取回结果前中断）"}}
            return {"status": "completed"}
        try:
            return self._get(f"/v1/videos/{urllib.parse.quote(sid)}", timeout=30)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None              # 查不到就是查不到（tela serve 重启过或任务已被清理）
            fail(f"GET /v1/videos/{sid} 失败（HTTP {e.code}）："
                 f"{e.read().decode('utf-8', 'replace')[:800]}")

    def wait(self, jid):
        job = self._jobs.get(jid)
        if job is None:                  # 续跑：上个进程提交的视频任务，这里只缺落盘位置
            if self._sid(jid).startswith("img-"):
                fail(f"tela 图片任务 {jid} 的结果没有落盘——重跑脚本会自动重试该段"
                     f"（一键启动脚本已自动带 --retry-failed；直接调 Runner 静默代跑时手动加）")
            job = self._jobs[jid] = {"nid": str(jid).split("~", 1)[0], "kind": "video",
                                     "out": self.workdir / "out" / (self._sid(jid) + ".mp4")}
        if job["kind"] == "image":
            return self._outputs(job)
        sid = self._sid(jid)
        t0, last = time.time(), -1
        while True:
            st = self.history(jid)
            if st is None:
                # 服务端已经没有这个任务：产物从未落盘，重投不会重复烧显卡（run_one 据此自动重投）
                log(f"ERROR tela 队列里找不到 {sid}（tela serve 重启过或任务已被清理）")
                raise TelaJobGone(f"tela 队列里找不到 {sid}（tela serve 重启过或任务已被清理）")
            status = str(st.get("status") or "")
            pct = st.get("progress")
            if isinstance(pct, int) and pct != last and (status != "in_progress" or pct - last >= 5):
                last = pct
                log(f"  tela进度 {sid} {status} {pct}%")
            if status == "completed":
                data = self._get(f"/v1/videos/{urllib.parse.quote(sid)}/content", binary=True)
                if len(data) < 512:
                    fail(f"tela 产物过小（{len(data)}B），判为无效：{sid}")
                job["out"].write_bytes(data)
                try:
                    self._delete(sid)    # 取回即清理服务端临时文件
                except Exception:
                    pass
                return self._outputs(job)
            if status == "failed":
                err = (st.get("error") or {}).get("message") or json.dumps(st, ensure_ascii=False)[:600]
                fail(f"tela 执行出错（{sid}）：{err}{tela_oom_hint(err)}")
            if self.timeout_s is not None and time.time() - t0 > self.timeout_s:
                fail(f"等待 tela 超时（{sid}，{self.timeout_s:g}s）{self._cancel(sid)}")
            time.sleep(self.poll_s)

    def _delete(self, sid):
        req = urllib.request.Request(self.base + f"/v1/videos/{urllib.parse.quote(sid)}",
                                     headers=self._auth(), method="DELETE")
        with self._open_request(req, timeout=30) as r:
            r.read()

    def _cancel(self, sid):
        """等待超时后试着删掉服务端任务，只报告事实：还在排队的删得掉，进行中的 tela 拒绝删除。"""
        try:
            self._delete(sid)
            return ("；它当时还在排队，已从 tela 队列删除——重跑脚本会自动重试该段"
                    "（一键启动脚本已自动带 --retry-failed；直接调 Runner 静默代跑时手动加）")
        except urllib.error.HTTPError as e:
            if e.code == 409:
                return ("；它正在 tela 上执行、无法取消——等它结束后重跑脚本会直接取回结果，"
                        "不必重新提交")
            return ""
        except Exception:
            return ""

    def download(self, info, target, kind="images"):
        src = Path(info.get("filename") or "")
        if not src.is_file():
            fail(f"Tela 产物不在暂存目录：{src}")
        validate_media_file(src, src.name, kind)
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(target))   # 校验通过才落为正式产物（产物即完成判据）

    def check_models(self, graphs):
        """权重在场核对（不静默换模型）：缺什么就列什么，并指向安装指南。"""
        # /health 只给显卡名，不给 support；同机有 tela 可执行文件时用 doctor 补硬件门禁。
        tela_bin = getattr(self, "tela_bin", "") or ""
        if tela_bin:
            rep = TelaCliClient(tela_bin, self.workdir).doctor()
            if rep:
                tela_gpu_gate(rep.get("gpu") or {}, "server 通道")
            else:
                log("Tela 硬件门禁：tela doctor 没有返回报告，无法确认显卡 support；按原配置继续")
        else:
            log("Tela 硬件门禁：server 通道 /health 不含 support 字段，且没有 TEL_BIN 可跑 doctor；"
                "同机部署建议设置 TELA_BIN 以便启动前核对")
        ckpts, loras, adapters, quant = tela_needs(graphs)
        if not ckpts:
            return
        # 视频模板与图片模板各有自己的 DiT 量化（int8 / bf16）：逐模板成对核对，
        # 不能把两份 quant 串拼成一条再去对整张权重表。
        for ck, q in (tela_quant_pairs(graphs) or [(None, quant)]):
            tela_check_quant_pair([ck] if ck else ckpts, q, "serve 通道")

        def stem(n):
            return n[:-12] if n.endswith(".safetensors") else n
        if "vae-video-dec=fp16" in quant:
            decoder = tela_fp16_decoder(quant, self.version())
            if decoder:
                log(f"请核对服务端 vae/{decoder}，/v1/models 无法证明解码权重在场")
        installed = self.models()
        missing = [c for c in ckpts
                   if not tela_local_weight_file(c)
                   and stem(c) not in {stem(x) for x in installed}]
        if missing:
            fail(f"tela serve 没有安装模板需要的权重：{missing}；已安装：{installed or '（无）'}。"
                 f"下载见 {TELA_GUIDE}（下载前先征得用户确认）")
        if loras:
            log(f"（LoRA 是否就位无法经 HTTP 核对，提交前请确认 loras/ 里有：{loras}）")
        if adapters:
            log(f"（DWD Adapter 是否就位无法经 HTTP 核对，提交前请确认模型目录里有：{adapters}）")



def _bridge_media(source, target, start, count, audio, fps=24):
    """Select the same half-open interval on the video and audio clocks."""
    rate, frames, sound = tela_probe_video(source)
    if rate != fps or frames is None or frames < start + count or (audio and not sound):
        fail(f"Extend 输入帧率、长度或音轨不匹配: {source}")
    args = ["ffmpeg", "-v", "error", "-y", "-i", str(source), "-map", "0:v:0",
            "-vf", f"trim=start_frame={start}:end_frame={start+count},setpts=PTS-STARTPTS",
            "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p"]
    if audio:
        args += ["-map", "0:a:0", "-af",
                 f"atrim=start={start/fps:.9f}:end={(start+count)/fps:.9f},asetpts=PTS-STARTPTS",
                 "-c:a", "aac", "-ar", "48000", "-ac", "2"]
    else:
        args += ["-an"]
    subprocess.run(args + [str(target)], check=True, timeout=300)
    if tela_probe_video(target) != (fps, count, audio):
        fail("Extend 裁剪后视频规格不匹配")
    if audio:
        duration = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "a:0",
            "-show_entries", "stream=duration", "-of", "csv=p=0", str(target)], timeout=30)
        if abs(float(duration) - count/fps) > 1/fps:
            fail("Extend 裁剪后音轨与帧数不一致")


def concat_extended(outputs, merged, scenes, all_scenes):
    import tela_window_plan as tw
    with tempfile.TemporaryDirectory(prefix="h3-join-") as tmp:
        parts = list(outputs)
        for i, sc in enumerate(scenes):
            if not sc.get("extend_from"):
                continue
            plan = tw.extend_plan(all_scenes, sc, 24, "cli")
            end = plan["source_start"] + plan["overlap"]
            src = parts[i-1]
            if tela_probe_video(src)[1] != end:
                parts[i-1] = Path(tmp) / f"{i}.mp4"
                _bridge_media(src, parts[i-1], 0, end, True)
        return make_concat(parts, merged, target_fps=24, tela=True)


def delivery_trim_plan(cfg, scenes):
    """Return the delivered per-segment frame budget derived by gen_build_config.

    target_seconds / trim_frames are per-segment delivery budgets. Generation
    files stay intact for audit/retry; each segment is trimmed to its own budget
    before concatenation, so a multi-segment film keeps every internal boundary
    on the delivery clock instead of trimming only the tail of the merged film.
    """
    post = cfg.get("postprocess") if isinstance(cfg.get("postprocess"), dict) else {}
    if post.get("trim_to_target") is not True:
        return None
    rows = post.get("segments") if isinstance(post.get("segments"), dict) else {}
    fps = None
    gen_total = trim_total = 0
    parts = []
    for sc in scenes:
        row = rows.get(str(sc.get("id")))
        if not isinstance(row, dict):
            return None
        r_fps = int(row.get("generation_fps") or 0)
        gen_frames = int(row.get("generation_frames") or 0)
        trim_frames = row.get("trim_frames")
        if r_fps <= 0 or gen_frames <= 0 or not isinstance(trim_frames, int) or trim_frames <= 0:
            return None
        if fps is None:
            fps = r_fps
        elif fps != r_fps:
            return None
        keep_frames = min(trim_frames, gen_frames)
        gen_total += gen_frames
        trim_total += keep_frames
        parts.append({"id": sc.get("id"), "generation_frames": gen_frames,
                      "trim_frames": keep_frames, "frames": keep_frames,
                      "target_seconds": row.get("target_seconds")})
    if not fps or trim_total >= gen_total:
        return None
    return {"fps": fps, "frames": trim_total, "seconds": round(trim_total / fps, 6),
            "source_frames": gen_total, "segments": parts}


def export_episodes(master, groups, cfg, segment_outputs=None):
    """Split the final master on actual media time, not on a preset frame budget."""
    ids = [jid for jobs in groups.values() for jid in jobs]
    if ids != [sc["id"] for sc in cfg["scenes"]]:
        fail("分集顺序与实际生成任务不一致")
    fps, total, _ = tela_probe_video(master)
    if not fps or not total:
        fail("分集导出无法读取成片帧数/帧率")
    budgets = (cfg.get("postprocess") or {}).get("segments") or {}
    use_budget = (
        not segment_outputs
        and (cfg.get("postprocess") or {}).get("trim_to_target") is True
        and all(isinstance((budgets.get(jid) or {}).get("trim_frames"), int)
                and (budgets.get(jid) or {}).get("generation_fps") == fps for jid in ids)
    )
    lengths = {}
    if use_budget:
        lengths = {eid: sum(budgets[j]["trim_frames"] for j in jobs)
                   for eid, jobs in groups.items()}
        if sum(lengths.values()) != total:
            fail("分集交付帧数与全片不符")
    else:
        # Native Duration First: probe the concrete files that formed the master.
        paths = list(segment_outputs or [])
        if len(paths) != len(ids):
            paths = []
            for sc in cfg["scenes"]:
                rel = sc.get("file") or f"segments/{sc['id']}.mp4"
                paths.append(BASE / rel)
        seconds = {}
        total_seconds = 0.0
        for jid, path in zip(ids, paths):
            p = Path(path)
            if not p.is_file():
                fail(f"分集导出缺少实际分段文件：{p}")
            rate, frames, _ = tela_probe_video(p)
            if not rate or not frames:
                fail(f"分集导出无法读取分段媒体事实：{p}")
            seconds[jid] = frames / rate
            total_seconds += seconds[jid]
        if total_seconds <= 0:
            fail("分集导出无法计算实际分段时长")
        cumulative = 0.0
        prev_frame = 0
        for eid, jobs in groups.items():
            cumulative += sum(seconds[j] for j in jobs)
            if abs(cumulative - total_seconds) <= 1e-6:
                boundary = total
            else:
                boundary = int(round(cumulative / total_seconds * total))
            boundary = max(prev_frame, min(total, boundary))
            lengths[eid] = boundary - prev_frame
            prev_frame = boundary
        if prev_frame != total:
            # Rounding must never drop or duplicate a tail frame.
            if lengths and prev_frame < total:
                last_key = next(reversed(lengths))
                lengths[last_key] += total - prev_frame
            elif prev_frame > total:
                fail("分集边界超出成片帧数")
        if sum(lengths.values()) != total:
            fail("分集实际帧数与全片不符")
    rows = []
    start = 0
    for eid, frames in lengths.items():
        rel = f"output/{eid}.mp4"
        out = BASE / rel
        if out.resolve() != BASE.resolve() / rel or out.resolve() == master.resolve():
            fail("分集路径重定向或与全片冲突")
        _trim_video_to_frames(master, out, frames, fps, start=start)
        rows.append({"episode_id": eid, "file": rel, "sha256": sha256_file(out),
                     "start_frame": start, "frames": frames, "fps": fps, "jobs": groups[eid]})
        start += frames
    return rows


def _trim_video_to_frames(src: Path, out: Path, frames: int, fps: int, *, start=0) -> Path:
    src = Path(src)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    seconds = frames / fps
    seek = ["-ss", f"{start / fps:.9f}"] if start else []
    args = ["ffmpeg", "-v", "error", "-y", *seek, "-i", str(src),
            "-map", "0:v:0", "-map", "0:a:0?",
            "-frames:v", str(frames), "-t", f"{seconds:.6f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-r", str(fps), "-c:a", "aac", "-ar", "48000", "-ac", "2",
            # Keep MP4 edit-list boundaries exact for both video frames and audio samples.
            "-movie_timescale", str(math.lcm(48000, int(fps))),
            "-movflags", "+faststart", str(out)]
    proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not out.is_file() or out.stat().st_size < 1024:
        fail("交付裁切失败：" + (proc.stderr or "")[-500:])
    rate, got_frames, _ = tela_probe_video(out)
    if rate != fps or got_frames != frames:
        fail(f"交付裁切后帧数不符：期望 {frames} 帧/{fps}fps，实际 {got_frames} 帧/{rate}fps")
    return out


def audio_tail_activity(samples, sr: int, cut_seconds: float, speech_windows=None) -> dict:
    """Return whether the 300ms before a tail trim cuts through a known speech window.

    Speech activity is structural metadata from the dialogue/audio plan
    (``speech_windows``: ``[[start_seconds, end_seconds], ...]``).  RMS is only
    used as an absolute audibility floor inside such a window; without speech
    metadata a loud music tail is never guessed to be dialogue.
    """
    if not samples or sr <= 0:
        return {"available": False, "active": False}
    if speech_windows is None:
        return {"available": True, "active": False, "basis": "no_speech_window_metadata",
                "tail_db": None, "baseline_db": None}
    cut_idx = min(len(samples), max(0, int(round(cut_seconds * sr))))
    tail = samples[max(0, cut_idx - int(sr * 0.30)):cut_idx]
    if not tail:
        return {"available": False, "active": False}
    tail_rms = math.sqrt(sum(float(v) * v for v in tail) / len(tail)) / 32768.0
    tail_db = 20 * math.log10(tail_rms + 1e-9)
    in_speech = False
    for w in speech_windows or []:
        try:
            a, b = float(w[0]), float(w[1])
        except (TypeError, ValueError, IndexError):
            continue
        if a <= cut_seconds <= b + 1e-6:
            in_speech = True
            break
    active = bool(in_speech and tail_db > -38.0)
    return {
        "available": True,
        "active": active,
        "basis": "speech_window_metadata",
        "speech_at_cut": in_speech,
        "tail_db": round(tail_db, 2),
        "baseline_db": None,
    }


def _video_audio_tail_activity(src: Path, cut_seconds: float, speech_windows=None) -> dict:
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(src), "-vn", "-ac", "1",
         "-ar", "16000", "-f", "s16le", "-"],
        capture_output=True,
    )
    if proc.returncode != 0 or not proc.stdout:
        return {"available": False, "active": False}
    samples = array.array("h")
    samples.frombytes(proc.stdout[: len(proc.stdout) // 2 * 2])
    if sys.byteorder == "big":
        samples.byteswap()
    return audio_tail_activity(samples, 16000, cut_seconds, speech_windows)


def _guard_delivery_audio_cut(src: Path, cut_seconds: float, label: str, speech_windows=None) -> None:
    activity = _video_audio_tail_activity(src, cut_seconds, speech_windows)
    if activity.get("active"):
        fail(
            f"交付裁切会切断仍在持续的语音：{label} 裁点 {cut_seconds:.3f}s 前 300ms "
            f"RMS {activity['tail_db']:.1f}dB。请重新分配该段时长、前移/拆分台词，"
            "重新构建并复核有效尾帧；不得静默裁掉尾音。"
        )




def trim_delivery_segments(outputs, plan: dict, workdir: Path, *, guard_audio_cut: bool = True) -> list[Path]:
    """Trim every segment to its own delivery budget before concatenation."""
    parts = plan.get("segments") or []
    if len(parts) != len(outputs):
        fail(f"交付裁切段数不符：计划 {len(parts)} 段，实际 {len(outputs)} 段")
    fps = int(plan["fps"])
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    trimmed = []
    for idx, (src, row) in enumerate(zip(outputs, parts), 1):
        frames = int(row.get("frames") or row.get("trim_frames") or 0)
        gen_frames = int(row.get("generation_frames") or 0)
        if frames <= 0:
            fail(f"交付裁切段 {row.get('id') or idx} 缺少有效目标帧数")
        if gen_frames and frames >= gen_frames:
            trimmed.append(Path(src))
            continue
        out = workdir / f"{idx:02d}_{row.get('id') or 'seg'}.mp4"
        if guard_audio_cut:
            _guard_delivery_audio_cut(
                Path(src), frames / fps, str(row.get("id") or f"段 {idx:02d}"),
                row.get("speech_windows") or row.get("dialogue_windows"),
            )
        _trim_video_to_frames(Path(src), out, frames, fps)
        log(f"分段交付裁切：{row.get('id') or Path(src).name} → {frames} 帧/{frames / fps:g}s ("
            f"生成 {gen_frames or '?'} 帧)")
        trimmed.append(out)
    return trimmed


def _bridge_args(req, args, plan, source):
    n = plan["overlap"]
    forced = plan["forced"]
    if bool(req["audio_file"]) != forced or (not forced and req["audio_mode"] != "generate"):
        fail("Extend 需要生成音频或已绑定的分段音频")
    if any(k in args for k in ("--extend", "--dub", "--canvas", "--spectral")):
        fail("Extend 与模板参数冲突")
    if plan.get("latent"):
        latent = Path(source)
        if not latent.is_file() or latent.suffix.lower() != ".safetensors":
            fail(f"Latent Extend 需要源段 latent.safetensors：{latent}")
        clip_spec = latent.as_posix()
    else:
        clip = req["out"].with_suffix(".bridge.mp4")
        _bridge_media(source, clip, plan["source_start"], n, not forced)
        clip_spec = clip.as_posix()
    for flag in ("--frames", "--window-frames"):
        if args.count(flag) != 1:
            fail(f"Extend 缺少唯一的 {flag}")
        args[args.index(flag)+1] = str(plan["render_frames"])
    args += ["--extend", f"{clip_spec}:{n}" + (":no-audio" if forced else "")]
    if forced:
        padded = req["out"].with_suffix(".wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(req["audio_file"]),
                        "-af", f"aresample=48000,adelay={n*2000}S:all=1,apad",
                        "-t", str(plan["render_frames"]/24), "-ac", "2", str(padded)],
                       check=True, timeout=120)
        req["audio_file"] = padded.as_posix()


class TelaCliClient(TelaClient):
    """tela render 通道：每个任务一个子进程，不需要常驻服务。渲染失败不算传输失败——
    同样落 failed 状态：交互运行 / 一键启动脚本（自动注入 --retry-failed）会重投，
    直接调 Runner 的静默代跑才需显式开关，与 ComfyUI 通道的纪律一致。"""
    transport = "cli"

    def __init__(self, tela_bin, workdir, timeout_s=None, poll_s=2.0, models_dir=None,
                 window_frames=None, window_rope=None, window_overlap=None,
                 window_blend=None, expected_windows=1):
        super().__init__("http://tela.invalid", workdir, timeout_s=timeout_s, poll_s=poll_s)
        self.device_meter = None
        self.tela_bin = str(tela_bin)
        self.models_dir = str(models_dir) if models_dir else ""
        # 0.6.1 生产链可选执行形态：--shots storyboard、latent 续接（--decode off + tela decode）
        self.storyboard = None
        self.emit_latent = False
        self.latent_target = None
        # `tela render` 原生支持 per-Job 窗口参数；single_pass / windowed 都落到命令行。
        import tela_window_plan as tw
        self.window_frames = (int(window_frames) if isinstance(window_frames, int)
                              and not isinstance(window_frames, bool) and window_frames > 0
                              else tw.SINGLE_PASS_MAX_FRAMES)
        self.window_rope = str(window_rope or "global")
        self.window_overlap = (int(window_overlap)
                               if isinstance(window_overlap, int) and window_overlap > 0 else 0)
        self.window_blend = str(window_blend or "")
        self.expected_windows = int(expected_windows or 1)

    def set_window_plan(self, plan: dict | None):
        p = plan if isinstance(plan, dict) else {}
        frames = p.get("frames")
        if isinstance(frames, int) and not isinstance(frames, bool) and frames > 0:
            self.window_frames = frames
        self.window_rope = str(p.get("rope") or self.window_rope or "global")
        self.window_overlap = int(p.get("overlap") or 0)
        self.window_blend = str(p.get("blend") or "")
        self.expected_windows = int(p.get("expected_windows") or 1)

    def _render_attempts(self, args, out):
        rc, stdout, lines = self._run(args, timeout=self.timeout_s)
        diagnostic = "\n".join([stdout or "", *lines]).lower()
        self.render_oom = bool(rc) and any(p in diagnostic for p in (
            "out of memory", "outofmemory", "cuda_error_out_of_memory", "显存不足", "显存溢出"))
        return rc, stdout, lines

    def _run(self, args, timeout=None, echo=True):
        """跑一次 tela，返回 (退出码, stdout, stderr 行)。stderr 逐行转进 run.log（Tela 的日志只在 stderr）。"""
        env = os.environ.copy()
        env["NO_COLOR"] = "1"             # 纯文本日志；预览 HUD 只在终端上才开
        if self.models_dir:
            env["TELA_MODELS"] = self.models_dir
        try:
            proc = subprocess.Popen([self.tela_bin, *args], stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        except OSError as e:
            fail(f"启动 tela 失败（{self.tela_bin}）：{e}；安装见 {TELA_GUIDE}")
        out, lines = [], []

        def pump(pipe, sink, loud):
            for raw in pipe:
                line = raw.decode("utf-8", "replace").rstrip()
                if line.strip():
                    sink.append(line)
                    if loud:
                        log("  tela| " + line[:300])
        threads = [threading.Thread(target=pump, args=(proc.stdout, out, False), daemon=True),
                   threading.Thread(target=pump, args=(proc.stderr, lines, echo), daemon=True)]
        for t in threads:
            t.start()
        try:
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self._kill(proc)
            fail(f"tela 超时未结束（{timeout:g}s），已终止子进程")
        except BaseException:
            self._kill(proc)                   # Ctrl+C / 被清理时不留孤儿进程占着显卡
            raise
        for t in threads:
            t.join(5)
        return rc, "\n".join(out), lines

    @staticmethod
    def _kill(proc):
        """超时 / 被清理时收掉子进程：Windows 上连进程树一起（tela 还会再拉 ffmpeg），不留孤儿占显卡。"""
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
        try:
            proc.kill()
        except OSError:
            pass                              # 已经被 taskkill 收掉了
        proc.wait()

    def health(self):
        rc, _, _ = self._run(["--version"], timeout=60, echo=False)
        return rc == 0

    def version(self):
        rc, out, _ = self._run(["--version"], timeout=60, echo=False)
        return tela_version_tuple(out) if rc == 0 else ()

    def doctor(self):
        """tela doctor --json 的报告；拿不到（退出码非 0 或不是 JSON）返回 None。"""
        rc, out, lines = self._run(["doctor", "--json"], timeout=180, echo=False)
        text = out if "{" in out else "\n".join(lines)
        a, b = text.find("{"), text.rfind("}")
        if rc != 0 or a < 0 or b <= a:
            if lines:
                log("  tela| " + lines[-1][:300])
            return None
        try:
            return json.loads(text[a:b + 1])
        except ValueError:
            return None

    def submit(self, graph):
        req = self._prepare(graph)
        self._log_inputs(req)
        prompt_file = self.workdir / "prompts" / (req["tag"] + ".txt")
        prompt_file.parent.mkdir(parents=True, exist_ok=True)
        prompt_file.write_bytes(req["prompt"].encode("utf-8"))   # @file：不受命令行长度与编码影响
        argv_text = " ".join(str(x) for x in (req.get("argv") or []))
        omit_window = ("--spectral" in argv_text and self.expected_windows <= 1
                       and self.window_overlap <= 0 and not self.window_blend)
        if omit_window:
            # Tela 的 --spectral 不能与 --window-frames 共存；单次生成直接省略窗口参数。
            args = ["render", "--window-rope", self.window_rope]
        else:
            args = ["render", "--window-frames", str(self.window_frames),
                    "--window-rope", self.window_rope]
            if self.window_overlap > 0:
                args += ["--window-overlap", str(self.window_overlap)]
            if self.window_blend:
                args += ["--window-blend", self.window_blend]
        args += req["argv"]
        bridge = getattr(self, "extend_plan", None)
        if bridge:
            _bridge_args(req, args, bridge, self.extend_source)
        for ref in req["refs"]:
            args += ["--ref", ref]
        if req["audio_file"]:
            args += ["--audio", req["audio_file"]]
        elif req["audio_mode"]:
            args += ["--audio", req["audio_mode"]]
        storyboard = getattr(self, "storyboard", None)
        if storyboard:
            args += ["--shots", "@" + Path(storyboard).as_posix()]
        else:
            args += ["--prompt", "@" + prompt_file.as_posix()]
        final_out = req["out"]
        emit_latent = bool(getattr(self, "emit_latent", False))
        latent_out = None
        if emit_latent:
            latent_out = final_out.with_suffix(".safetensors")
            if latent_out.exists():
                latent_out.unlink()
            args += ["--decode", "off"]
        args += ["-o", (latent_out or final_out).as_posix()]
        jid = f"{req['nid']}~cli-{req['tag']}"
        self._record_request(req, endpoint="tela render", prompt_id=jid,
                             extra_payload={"argv": list(args),
                                            "prompt_file": prompt_file.as_posix(),
                                            "prompt_file_sha256": sha256_file(prompt_file),
                                            "storyboard": Path(storyboard).as_posix() if storyboard else None,
                                            "emit_latent": emit_latent,
                                            "refs": req["refs"], "body": req.get("body") or {}})
        self.render_started = time.monotonic()
        self.render_oom = False
        try:
            if self.device_meter:
                with self.device_meter:
                    rc, stdout, lines = self._render_attempts(args, latent_out or final_out)
            else:
                rc, stdout, lines = self._render_attempts(args, latent_out or final_out)
        finally:
            self.render_elapsed = time.monotonic() - self.render_started
        actual_out = latent_out or final_out
        # cli 通道核对实际窗口数：single_pass 预期 1，windowed 预期 N。
        ok, detail, _ = tela_window_log_verdict("\n".join(lines), self.expected_windows)
        if self.render_oom:
            req["error"] = f"tela render 退出码 {rc}，显存不足" + tela_oom_hint("out of memory")
        elif not ok and not emit_latent:
            extra = ""
            if self.window_overlap:
                extra += f" --window-overlap {self.window_overlap}"
            if self.window_blend:
                extra += f" --window-blend {self.window_blend}"
            req["error"] = (f"窗口策略核对失败（cli 通道）：{detail}——tela render 已带 "
                            f"--window-frames {self.window_frames}{extra} "
                            f"--window-rope {self.window_rope}；"
                            f"该段不判完成，先核对 window_plan 与 Tela 版本，不要切引擎。")
        elif rc != 0:
            last = (lines[-1] if lines else '（无输出）')[:600]
            req["error"] = f"tela render 退出码 {rc}：{last}{tela_oom_hint(last)}"
        elif not actual_out.is_file() or actual_out.stat().st_size < 512:
            req["error"] = f"tela render 没有产出有效文件（退出码 0，产物 {actual_out.name} 缺失或过小）"
        else:
            if emit_latent:
                dec_args = ["decode", latent_out.as_posix(), "-o", final_out.as_posix()]
                if self.models_dir:
                    dec_args += ["--models", self.models_dir]
                rc2, _out2, lines2 = self._run(dec_args, timeout=self.timeout_s)
                if rc2 != 0 or not final_out.is_file() or final_out.stat().st_size < 512:
                    req["error"] = (f"tela decode 失败（退出码 {rc2}）："
                                    f"{(lines2[-1] if lines2 else '')[:500]}")
                    self._jobs[jid] = req
                    return jid
                target = getattr(self, "latent_target", None)
                if target:
                    target = Path(target)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(latent_out, target)
                req["out"] = final_out
                out = final_out
            else:
                out = final_out
            if bridge:
                if not re.search(r"extend[^\n]*\bcount=1\b", "\n".join([stdout or "", *lines]), re.I):
                    fail("未取得 Tela extend count=1 日志，不能确认续接")
                trimmed = out.with_suffix(".new.mp4")
                if tela_probe_video(out)[1] != bridge["render_frames"]:
                    fail("Extend 实际生成长度与计划不一致")
                _bridge_media(out, trimmed, bridge["overlap"], bridge["keep"], True)
                os.replace(trimmed, out)
            log("  tela 完成：" + " | ".join(x for x in lines
                                           if x.startswith(("clip ", "saved ")))[-300:])
        self._jobs[jid] = req
        return jid

    def history(self, jid):
        return None                       # 一次性进程没有服务端任务；结果只在本进程内存里

    def reclaim(self, jid):
        return None                       # 一次性进程没有服务端任务：中断的渲染靠重跑自动重试

    def wait(self, jid):
        job = self._jobs.get(jid)
        if job is None:
            fail(f"tela 渲染子进程已结束但结果没有落盘（{jid}）——上次进程在取回结果前中断；"
                 f"一键启动脚本会自动重试该段（直接调 Runner 静默代跑时手动加 --retry-failed）")
        if job.get("error"):
            fail(job["error"])
        return self._outputs(job)

    def check_models(self, graphs):
        ckpts, loras, adapters, quant = tela_needs(graphs)
        rep = self.doctor()
        if rep is None:
            fail("tela doctor 没有返回报告（无法核对显卡与权重）；请手动运行 tela doctor 排查")
        gpu, models, media = rep.get("gpu") or {}, rep.get("models") or {}, rep.get("media") or {}
        cc = gpu.get("cc")
        if not gpu.get("ok"):
            fail(f"tela doctor 报告 CUDA 不可用：{gpu.get('name') or '未检测到显卡'}")
        tela_gpu_gate(gpu, "cli 通道")
        if any(t in (quant + " ".join(ckpts)).lower() for t in ("nvfp4", "fp4")) \
                and cc not in (120, 121):
            fail(f"模板用的是 NVFP4 权重/量化，只能在 sm_120 / sm_121（RTX 50 系）上跑，"
                 f"本机是 sm_{cc}（{gpu.get('name')}）；请改用 INT4 模板与权重（见 {TELA_GUIDE}）")
        # 视频与图片模板各配各的 DiT 量化：逐对检查（见 tela_quant_pairs 的说明）
        for ck, q in (tela_quant_pairs(graphs) or [(None, quant)]):
            tela_check_quant_pair([ck] if ck else ckpts, q, "cli 通道")
        roots, seen = [], set()
        for cand in [str(r.get("path") or "") for r in (models.get("roots") or [])
                     if isinstance(r, dict) and r.get("exists")] + [str(models.get("dir") or "")]:
            if not cand:
                continue
            key = os.path.normcase(os.path.abspath(cand))
            if key not in seen:
                seen.add(key)
                roots.append(Path(cand))
        if not any(r.is_dir() for r in roots):
            fail(f"tela 没有找到模型目录（doctor 报告 models.dir={models.get('dir')!r}）；"
                 f"按 {TELA_GUIDE} 建目录或设置 TELA_MODELS")
        # 按子目录分开核对：跨目录合并会让放错目录的权重被当成已安装。
        have = {d: set() for d in ("diffusion_models", "loras", "text_encoders", "vae")}
        for r in roots:
            if not r.is_dir():
                continue
            for d in have:
                sub = r / d
                if sub.is_dir():
                    have[d].update(p.name for p in sub.iterdir() if p.is_file())
        missing = [(n, "diffusion_models") for n in ckpts
                   if not tela_local_weight_file(n) and n not in have["diffusion_models"]] + \
                  [(n, "loras") for n in loras
                   if not tela_local_weight_file(n) and n not in have["loras"]] + \
                  [(n, "（模型目录 / DWD Adapter）") for n in adapters
                   if not tela_local_weight_file(n)
                   and not any((r / n).is_file() or (r / "loras" / n).is_file() for r in roots)]
        decoder = tela_fp16_decoder(quant, rep.get("version"))
        if decoder and decoder not in have["vae"]:
            missing.append((decoder, "vae"))
        if missing:
            listed = "、".join(n + "（放 " + d + "/）" for n, d in missing)
            where = "、".join(str(r) for r in roots)
            fail(f"模型目录 {where} 缺少模板需要的权重：{listed}；"
                 f"下载见 {TELA_GUIDE}（下载前先征得用户确认）")
        for tool in ("ffmpeg", "ffprobe"):
            if not media.get(tool):
                fail(f"tela doctor 报告没有找到 {tool}；Tela 写出视频需要它在 PATH 上")


def tela_nvfp4_task_mismatch(ins, ckpt):
    """NVFP4 专用权重与任务类型不匹配时返回原因（None = 合法）。

    ref2va-nvfp4 只覆盖纯 Ref2VA；fl2va-nvfp4 只覆盖首/尾帧路线。
    0.6.1 起首尾帧可与参考图同用，所以 fl2va-nvfp4 带首/尾帧又带 ref_image_* 是合法组合；
    只有缺首/尾帧的纯多参考图才算 Ref2VA 任务。"""
    lowck = str(ckpt or "").lower()
    is_fl2va = ("first_frame" in (ins or {}) or "last_frame" in (ins or {}))
    is_ref2va = ("ref_image_0" in (ins or {}) or "chain_last_frame" in (ins or {}))
    if is_fl2va and lowck.endswith("ref2va-nvfp4.safetensors"):
        return (f"{ckpt} 只支持 Ref2VA，不能跑首帧/首尾帧（FL2VA）；"
                f"改成 minimax-h3-fl2va-nvfp4.safetensors，"
                f"或官方 INT8 权重 minimax_h3_fl2va_pruned_int8_convrot.safetensors + LightX2V 8-step LoRA")
    if is_ref2va and not is_fl2va and lowck.endswith("fl2va-nvfp4.safetensors"):
        return (f"{ckpt} 只支持 FL2VA 首/尾帧路线，不能跑纯多参考图 Ref2VA；"
                f"改成 minimax-h3-ref2va-nvfp4.safetensors，"
                f"或官方 INT8 权重 minimax_h3_ref2va_pruned_int8_convrot.safetensors")
    return None


def tela_storyboard_path(scene, base=None):
    """Resolve scene.storyboard (path or inline JSON) to (path, inline_doc)."""
    raw = scene.get("storyboard")
    if isinstance(raw, str) and raw.strip():
        p = Path(raw.strip())
        if not p.is_absolute():
            p = (base or BASE) / p
        return p, None
    if isinstance(raw, (list, dict)):
        return None, raw
    return None, None


def tela_storyboard_errors(scene, base=None):
    """Static contract check for Tela --shots storyboard; no engine launch."""
    raw = scene.get("storyboard")
    if raw in (None, "", [], {}):
        return ["render_strategy=multi_shot 需要 storyboard（路径或内联 JSON）——"
                "Tela --shots 不接受空分镜"]
    path, inline = tela_storyboard_path(scene, base)
    doc = inline
    if path is not None:
        if not path.is_file():
            return [f"storyboard 文件不存在：{path}"]
        try:
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            return [f"storyboard 不是合法 JSON：{exc}"]
    shots = doc if isinstance(doc, list) else ((doc or {}).get("shots") if isinstance(doc, dict) else None)
    if not isinstance(shots, list) or not shots:
        return ["storyboard 根必须是 shots 数组或 {\"shots\": [...]}，且至少 1 个 shot"]
    errs = []
    if len(shots) > 64:
        errs.append(f"storyboard 有 {len(shots)} 个 shot，超过 Tela 单次 64 个上限")
    for i, shot in enumerate(shots, 1):
        if not isinstance(shot, dict):
            errs.append(f"storyboard shot#{i} 不是对象")
            continue
        if not str(shot.get("prompt") or "").strip():
            errs.append(f"storyboard shot#{i} 缺少必填 prompt")
        if "frames" in shot and (not isinstance(shot["frames"], int) or isinstance(shot["frames"], bool)
                                 or shot["frames"] < 1):
            errs.append(f"storyboard shot#{i} frames 必须是正整数")
        if "seconds" in shot and (not isinstance(shot["seconds"], (int, float))
                                  or isinstance(shot["seconds"], bool) or shot["seconds"] <= 0):
            errs.append(f"storyboard shot#{i} seconds 必须是正数")
        if "chain" in shot and not isinstance(shot["chain"], bool):
            errs.append(f"storyboard shot#{i} chain 必须是布尔值")
        for k in ("ref", "refs", "first_frame", "last_frame", "refmod", "refmods"):
            if k in shot and shot[k] not in (None, "", [], {}):
                if not isinstance(shot[k], (str, list, dict)):
                    errs.append(f"storyboard shot#{i} {k} 类型不合法")
    return errs


def tela_preflight(label, graph, mapping, *, prompt, seed, seconds, n_refs, has_audio,
                   has_video, later_ids, defaults, pre, video_ref=None, warn=None,
                   pins=None, keyframe_until=None, first_frame=None, last_frame=None,
                   has_voice_refs=False, canvas=None, mask=None, denoise=None):
    """Tela 静态预检：用占位输入把模板渲染一遍，核对 Tela 的硬约束——宽高 32 对齐、
    帧在 17k+5 网格上、参考图不超槽、首尾帧/Pins 帧号冲突（Tela 0.6.1 首尾帧可与参考图组合）、音频模式与输入相符、
    预量化权重上的 LoRA 必须 :branch。只收集错误，不发请求。video_ref 是本段真实的
    参考视频路径（续接依赖从它读，占位输入里没有段号）。
    warn 是提醒通道：NVFP4 专用权重与任务类型不匹配只提醒，不阻断（用户 2026-12-09 定）。"""
    # 模板的槽位容量要在注入前数：注入会把多余的槽位摘掉，之后数就只剩“用到的”槽
    try:
        _, raw = tela_graph_node(graph, label)
        raw_ins = raw.get("inputs") or {}
        cap_video_slots = len(tela_slot_keys(raw_ins, "ref_video_"))
    except Exception:
        cap_video_slots = 1
    try:
        g = render(graph, mapping, prompt=prompt or "x", seed=seed, seconds=seconds,
                   refs=[f"ref{i}" for i in range(n_refs)], pins=pins, keyframe_until=keyframe_until,
                   first_frame="first.png" if first_frame else None,
                   last_frame="last.png" if last_frame else None,
                   canvas=canvas, mask=mask, denoise=denoise,
                   audio="audio.mp3" if has_audio else None,
                   voice_refs=["voice.wav"] if has_voice_refs else None,
                   source_video="ref.mp4" if has_video else None,
                   width=defaults.get("width"), height=defaults.get("height"),
                   fps=defaults.get("fps", 24),
                   **{k: defaults[k] for k in
                      ("aspect_ratio", "megapixels", "profile", "quality_profile", "align")
                      if k in defaults})
        _, node = tela_graph_node(g, label)
        ins = tela_sampling_inputs(node.get("inputs") or {})
        if pins is not None and str(ins.get("pins") or "") != str(pins):
            pre.append(f"{label}：Job pins 未映射到实际 Tela 输入")
        if keyframe_until is not None and ins.get("keyframe_until") != keyframe_until:
            pre.append(f"{label}：Job keyframe_until 未映射到实际 Tela 输入")
    except Exception as ex:
        pre.append(f"{label}：Tela 模板渲染失败：{ex}")
        return
    # 模板层写 window_* 也是无效的：tela serve 只认自己的启动参数，请求里传了会被静默忽略
    for k in sorted(x for x in ins if str(x).startswith("window_")):
        pre.append(f"{label}：模板里写了 {k}——窗口参数只认 tela serve 启动参数，"
                   f"请求级 window_* 会被静默忽略；从模板删掉，"
                   f"统一写 execution-policy.json 的 tela_serve_args")
    is_image = node["class_type"] == TELA_IMAGE_CLASS
    fr = ins.get("frames")
    if is_image:
        if fr not in (None, 1):
            pre.append(f"{label}：图片模板的 frames 必须是 1，实际 {fr}")
    elif not isinstance(fr, int) or isinstance(fr, bool) or fr < 5 or (fr - 5) % 17:
        pre.append(f"{label}：视频帧数必须是 17k+5 网格值且 ≥5（Tela 会把非网格值向上取整，"
                   f"段长就不受控），实际 {fr}；给 seconds 映射配 transform=seconds_to_frames_17k5")
    for k in ("width", "height"):
        v = ins.get(k)
        if v is not None and (not isinstance(v, int) or isinstance(v, bool) or v <= 0 or v % 32):
            pre.append(f"{label}：{k}={v} 必须是 32 的正倍数（Tela 硬约束）；"
                       f"在 output 里设 align=32 并映射 {k}")
    slots = tela_slot_keys(ins)
    used = [k for k in slots if ins.get(k)]
    if len(used) < n_refs:
        pre.append(f"{label}：本段 {n_refs} 张参考图，模板只接住 {len(used)} 张（共 {len(slots)} 槽）"
                   f"——多出的图会被静默丢弃。先做合法适配：用 set_inputs 给模板加槽，或换槽数更多的模板；"
                   "不得为迁就槽位删掉承接上一段的输入")
    gkeys = tela_slot_keys(ins, "ref_video_")
    guides = [ins[k] for k in gkeys if ins.get(k)]
    guide = guides[0] if guides else None
    chain = ins.get("chain_last_frame")
    if guides and chain:
        pre.append(f"{label}：video_input 只能指向 ref_video_*（动作引导）或 chain_last_frame（续接）之一")
    want_videos = int(has_video) if not isinstance(has_video, bool) else int(bool(has_video))
    if want_videos and not guides and not chain:
        pre.append(f"{label}：本段有 video_ref / source_video，但模板没有接住"
                   f"（video_input 未映射到 ref_video_* 或 chain_last_frame）")
    if want_videos and cap_video_slots < 1:
        pre.append(f"{label}：本段 {want_videos} 个引导视频，但模板没有 ref_video 槽"
                   f"——video_input 指向的字段接不住视频；改映射或给模板加槽")
    if not want_videos and (guides or chain):
        pre.append(f"{label}：模板里有视频输入，但本段没有 video_ref / source_video")
    # Tela 0.6.1：--first-frame / --last-frame 可与 --ref 图片/视频、--refmod 及不冲突帧号的
    # --pins 组合；只有与首帧（帧号 0）或末帧（frames-1）碰撞的 pins 才会被官方拒绝。
    has_first, has_last = bool(ins.get("first_frame")), bool(ins.get("last_frame"))
    pins = str(ins.get("pins") or "").strip().lower()
    if pins and pins not in ("off", "none"):
        pin_tokens = pins.replace(",", " ").split()
        n_pins = len(pin_tokens)
        n_ref_imgs = len(used) + bool(chain)
        if n_pins != n_ref_imgs:
            pre.append(f"{label}：模板 pins 给了 {n_pins} 个帧号，但本段有 {n_ref_imgs} 张参考图——"
                       f"Tela 要求每张参考图一个帧号（pins 把参考图钉成关键帧）；"
                       f"要用末帧续接就不给角色参考图，只留上一段末帧")
        for tok in pin_tokens:
            if tok in ("none", ""):
                continue
            try:
                idx = int(tok)
            except ValueError:
                pre.append(f"{label}：pins 帧号 {tok!r} 既不是整数也不是 none")
                continue
            if has_first and idx == 0:
                pre.append(f"{label}：first_frame 与 pins 帧号 0 冲突（Tela 要求起点唯一）")
            if has_last and isinstance(fr, int) and idx == fr - 1:
                pre.append(f"{label}：last_frame 与 pins 帧号 {idx}（最后一帧）冲突")
    if chain:
        dep = Path(str(video_ref or chain)).stem
        if dep in set(later_ids or ()):
            pre.append(f"{label}：续接依赖 {Path(str(video_ref or chain)).name}，但段 {dep} 排在本段之后——"
                       f"续接段只能接在它前面已产出的段上")
    audio_file, mode = ins.get("ref_audio_0"), ins.get("audio")
    if mode not in (None, "") and str(mode) not in TELA_AUDIO_MODES:
        pre.append(f"{label}：模板 audio={mode!r} 不是 forced / generate / none")
    if audio_file and mode == "none":
        pre.append(f"{label}：本段配了 audio_file，但模板 audio=none（Tela 不会出声）；"
                   f"把模板 audio 改成 generate，或去掉该段音频")
    if mode == "forced" and not guide and not audio_file and not has_voice_refs:
        pre.append(f"{label}：模板 audio=forced 需要 <Video 1> 的音轨，但本段既无引导视频也无外部音频；"
                   f"改成 generate")
    ckpt = str(ins.get("checkpoint") or "")
    if not ckpt:
        pre.append(f"{label}：Tela 模板缺 checkpoint")
    # NVFP4 是「一任务一份」的专用权重：ref2va-nvfp4 只跑 Ref2VA，fl2va-nvfp4 只跑 FL2VA，
    # 两者不可互换（int8 混合主干才是两份能力都覆盖的那一款）。这里只提醒，不阻断任务。
    mismatch = tela_nvfp4_task_mismatch(ins, ckpt)
    if mismatch:
        msg = f"{label}：{mismatch}"
        (warn if warn is not None else pre).append(msg)
    # Same precision rule as effective_job.tela_mode_allowed; standalone Runner
    # must not mistake VAE quantization for DiT precision.
    name = ckpt.replace("\\", "/").rsplit("/", 1)[-1].lower()
    dit = " ".join(part.split("=", 1)[1].strip().lower() for part in str(ins.get("quant") or "").split(",")
                   if "=" in part and part.split("=", 1)[0].strip().lower() == "dit")
    marker = name + " " + dit
    low = any(t in marker for t in ("nvfp4", "int4", "fp4", "w4a", "w6a", "w4a16", "awq", "gptq", "fp8"))
    explicit = low or any(t in marker for t in ("int8", "bf16"))
    specs = ins.get("lora") or []
    if not isinstance(specs, list):
        specs = [specs]
    specs = [s for s in specs if s and str(s).strip().lower() != "none"]
    for spec in specs:
        if low and not str(spec).lower().endswith((":branch", ":ref")):
            pre.append(f"{label}：INT4/NVFP4 等低位主干（{ckpt}）上的 LoRA 只能用 :branch 或 :ref：{spec}")
        elif explicit and not str(spec).lower().endswith((":fold", ":branch", ":ref")):
            pre.append(f"{label}：INT8/BF16 权重（{ckpt}）上的 LoRA 只能用 :fold / :branch / :ref：{spec}")
    # 6 步 lcm 要蒸馏 LoRA 是 Ref2VA 视频主干的纪律。首尾帧族（FL2VA / I2VA / L2VA）
    # 走官方 FL2VA 8-step（euler+knots+LightX2V LoRA）或 25 步 base（euler 无 LoRA），
    # 不再按单帧或双帧模板一刀切。
    is_frame_route = ("first_frame" in ins or "last_frame" in ins)
    if not is_image and not is_frame_route \
            and str(ins.get("sampler") or "lcm") == "lcm" and not specs:
        pre.append(f"{label}：6 步 lcm 必须配蒸馏 LoRA（Tela 纪律）；去掉 LoRA 就把 sampler "
                   f"改成 euler 并给 knots")


def _report_tela_compat(version, source: str) -> None:
    """版本提示只影响“说清楚”，低于最低支持才阻断。"""
    block, notes = tela_compat(version)
    for n in notes:
        log(f"Tela 兼容性（{source}）：{n}")
    if block:
        fail("Tela 版本不满足本包最低要求：" + "；".join(block) + f"（安装见 {TELA_GUIDE}）")


def discover_tela(cli_url, project, policy, timeout_s=None, poll_s=None):
    """Tela 通道由 execution-policy.json 的 tela_transport 决定：server（tela serve）| cli（缺省，tela render）。

    地址优先级（低→高）：默认 127.0.0.1:8791 < 仅原生旧 Tela 工程的
    policy.base_url / project.server < policy.tela_base_url < project.tela_server
    < TELA_BASE_URL < --base-url。
    ComfyUI 工程切到 Tela 时忽略它的 base_url / server：那是 ComfyUI 的地址。
    可执行文件：execution-policy.json.tela_bin > TELA_BIN > PATH。
    timeout_s / poll_s 取自 project.json；Tela 缺省不设等待上限（timeout_s=None），
    ComfyUI 仍保留 3600 秒。显式写正数才设上限。"""
    transport = str(policy.get("tela_transport") or "cli").strip().lower()
    if transport not in ("server", "cli"):
        fail(f"execution-policy.json 的 tela_transport 只能是 server 或 cli，实际 {transport!r}")
    tela_bin = policy.get("tela_bin") or os.environ.get("TELA_BIN") or shutil.which("tela")
    workdir = tela_workdir(policy)
    timing = {}
    if timeout_s:
        timing["timeout_s"] = float(timeout_s)
    if poll_s:
        timing["poll_s"] = float(poll_s)
    if transport == "cli":
        if not tela_bin:
            fail("engine=tela 且 tela_transport=cli，但找不到 tela 可执行文件：请设置环境变量 TELA_BIN "
                 "或 execution-policy.json 的 tela_bin（安装见 " + TELA_GUIDE + "）")
        log(f"Tela 通道：cli（{tela_bin}）")
        frames, rope = tela_window_args(tela_serve_args(policy))
        client = TelaCliClient(tela_bin, workdir,
                               models_dir=policy.get("tela_models"),
                               window_frames=frames, window_rope=rope, **timing)
        _ver = client.version()
        _report_tela_compat(_ver, "cli")
        client.tela_version = tela_version_tuple(_ver)
        client.optimizations = policy
        return "cli:" + str(tela_bin), client
    # project 允许是 project.json 的 dict，也兼容旧调用直接传 server 字符串。
    if isinstance(project, dict):
        proj_engine = str(project.get("engine") or "").strip().lower()
        proj_tela_server = project.get("tela_server")
        legacy_server = project.get("server")
    else:
        proj_engine = ""
        proj_tela_server = None
        legacy_server = project
    allow_legacy = (proj_engine == "tela") or (not isinstance(project, dict))
    cands = [cli_url, os.environ.get("TELA_BASE_URL"), proj_tela_server,
             policy.get("tela_base_url")]
    if allow_legacy:
        cands += [legacy_server, policy.get("base_url")]
    base = next((str(c).rstrip("/") for c in cands if c), "http://127.0.0.1:8791")
    client = TelaClient(base, workdir, **timing)
    client.window_frames = tela_window_args(tela_serve_args(policy))[0]   # None=未知，按启用保护
    client.tela_bin = policy.get("tela_bin") or os.environ.get("TELA_BIN") or shutil.which("tela")
    if not client.health():
        fail(f"tela serve 不可达：{base}。请先启动 tela serve（任务目录的一键启动会代劳），"
             f"或把 execution-policy.json 的 tela_transport 设成 cli；安装与权重见 {TELA_GUIDE}")
    log("Tela 通道：server（" + base + "）")
    _ver = client.version()
    _report_tela_compat(_ver, "server")
    client.tela_version = tela_version_tuple(_ver)
    client.optimizations = policy
    return base, client


class State:
    """状态：not_submitted / intent / submitted / completed / failed / unknown。"""
    def __init__(self):
        self.data = {}
        if STATE_FILE.is_file():
            try:
                self.data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            except Exception:
                # fail closed：状态损坏时保留现场并拒绝执行（防止重复提交已跑任务）
                bad = STATE_FILE.with_suffix(".corrupt.json")
                shutil.copy2(STATE_FILE, bad)
                fail(f"状态文件损坏，已备份到 {bad} 并停止执行——"
                     f"请人工确认引擎侧的任务记录（CF /history 或 tela /v1/videos）后，"
                     f"删除 .run_state.json 再续跑")

    def save(self):
        _atomic_write_text(STATE_FILE, json.dumps(self.data, ensure_ascii=False, indent=1))

    def entry(self, key, fp):
        e = self.data.get(key)
        return e if e and e.get("fingerprint") == fp else None

    def set(self, key, fp, status, **kw):
        if _GEN_INTENT_PROVENANCE is not None and "director_intent" not in kw:
            kw["director_intent"] = _GEN_INTENT_PROVENANCE
        self.data[key] = {"fingerprint": fp, "status": status,
                          "time": time.strftime("%Y-%m-%d %H:%M:%S"), **kw}
        self.save()


def prepare_guide(paths, out, *, fps=24, width=None, height=None, frames=None,
                  nth=1, keep_audio=True, drop_audio=False,
                  max_seconds=CF_MAX_GUIDE_SECONDS):
    """把一条或多条参考视频归一成**一条**可以直接喂 Tela 的 guide。

    这一步对齐的是 ComfyUI 参考库里 `VHS_LoadVideo` 的加载参数（neko 的 H3 动作迁移
    工作流用的是 `force_rate=24 / custom_width / custom_height / frame_load_cap /
    skip_first_frames / select_every_nth`）。Tela 没有这些参数，只能在提交前用 ffmpeg
    做同样的归一，否则动作参考会带自己的画幅、帧率和多余长度进来。

      frames  目标帧数（=本段秒数×24，按 17k+5 网格）；None 表示不裁长度
      段级参考已切好，从文件首帧读。source_start 仅记录原片位置。
      nth     每 N 帧取 1（对应 select_every_nth；动作参考 60fps 时用它降帧）

    音轨：动作迁移段常把模板设成 `audio=forced`（吃引导视频的原音）。全部有音轨 →
    音轨跟画面一起接（48k stereo）；全部没有 → 只处理画面；一有一无 → 报错，
    不允许静默丢掉某一段的声。返回归一后的路径。
    """
    srcs = [Path(p) for p in paths if p]
    if not srcs:
        return None
    ff = shutil.which("ffmpeg")
    if not ff:
        fail("参考视频归一需要 ffmpeg（Tela 没有 VHS_LoadVideo 那套加载参数），"
             "但 PATH 里没有 ffmpeg")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    w, h = (width or 672), (height or 1184)
    # 参考视频单条硬上限 10 s；所有引擎、翻拍直传与动作迁移取同一上限。
    # 不做静默截断——截掉的后半段动作不会生效，用户会误以为「动作迁移没起作用」。
    probes = [tela_probe_video(p) for p in srcs]
    durations = []
    for src, (rate, count, _) in zip(srcs, probes):
        if not rate or not count:
            fail(f"无法核实参考视频时长：{src.name}")
        durations.append(count / rate)
    if max_seconds is not None and sum(durations) > float(max_seconds) + 1e-8:
        fail(f"参考视频合计 {sum(durations):.3f}s，超过单槽 {float(max_seconds):g}s 上限，请先切片")
    has_audio = [bool(p[2]) for p in probes]
    audio_mode = 0 if (drop_audio or not keep_audio or not any(has_audio)) else 1
    if audio_mode and not all(has_audio):
        missing = [p.name for p, a in zip(srcs, has_audio) if not a]
        fail(f"参考视频的音轨不一致：{missing} 没有音轨。请先统一（把它们的音轨补成静音，"
             f"或全部去掉音轨再把模板 audio 改成 generate），否则会静默丢掉一段的声")
    vf = (f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=decrease,"
          f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1")
    if nth and int(nth) > 1:
        vf += f",select=not(mod(n\\,{int(nth)}))"
    # 逐段归一成参数完全一致的中间文件，再拼——两段直接进 concat filter 时
    # scale/pad 与帧率不同会让 concat 输出非单调时间戳（播放卡死）。
    parts = []
    tmpdir = out.parent / (out.stem + ".parts")
    tmpdir.mkdir(parents=True, exist_ok=True)
    # 裁长度只能对最终结果裁：逐段裁会让每段都留满 frames，拼起来翻倍。
    per_part_frames = frames if len(srcs) == 1 else None
    # 源比目标长时明确说一句：静默截断会让用户以为「后面的动作没生效」。
    if frames:
        total_src = sum(durations) * float(fps) / max(int(nth or 1), 1)
        if total_src > float(frames):
            log(f"  参考视频合计 {total_src:.0f} 帧（约 {total_src / float(fps):.1f}s），"
                f"按上限裁到 {int(frames)} 帧（约 {float(frames) / float(fps):.1f}s）"
                f"——后面那段动作不会出现在本段")
    try:
        for i, src in enumerate(srcs):
            part = tmpdir / f"{i:02d}.mp4"
            cmd = [ff, "-y", "-v", "error"]
            cmd += ["-i", str(src), "-vf", vf, "-c:v", "libx264", "-crf", "16",
                    "-pix_fmt", "yuv420p"]
            if per_part_frames:
                cmd += ["-frames:v", str(int(per_part_frames))]
            if audio_mode:
                cmd += ["-af", "aresample=48000,aformat=channel_layouts=stereo",
                        "-c:a", "aac", "-b:a", "192k"]
            else:
                cmd += ["-an"]
            cmd += [str(part)]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0 or not part.is_file():
                fail(f"参考视频归一失败（{src.name}）：{(r.stderr or '')[-1000:]}")
            parts.append(part)
        if len(parts) == 1:
            os.replace(str(parts[0]), str(out))
            return out
        chains, labels = [], []
        for i, _ in enumerate(parts):
            chains.append(f"[{i}:v]null[v{i}]")
            if audio_mode:
                chains.append(f"[{i}:a]anull[a{i}]")
            labels.append(f"[v{i}]" + (f"[a{i}]" if audio_mode else ""))
        flt = ";".join(chains) + ";" + "".join(labels) + \
            f"concat=n={len(parts)}:v=1:a={audio_mode}[v]" + ("[a]" if audio_mode else "")
        cmd = [ff, "-y", "-v", "error"]
        for p in parts:
            cmd += ["-i", str(p)]
        cmd += ["-filter_complex", flt, "-map", "[v]"]
        if audio_mode:
            cmd += ["-map", "[a]", "-c:a", "aac", "-b:a", "192k"]
        else:
            cmd += ["-an"]
        cmd += ["-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p"]
        if frames:
            cmd += ["-frames:v", str(int(frames))]
        cmd += [str(out)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0 or not out.is_file():
            fail(f"参考视频拼接失败（{len(parts)} 段 → {out.name}）：{(r.stderr or '')[-1200:]}")
        return out
    finally:
        for p in parts:
            p.unlink(missing_ok=True)
        try:
            tmpdir.rmdir()
        except OSError:
            pass


def tela_guide_binding_count(mode, count, capacity, version):
    """Resolve real guide topology. Never downgrade requested slots to concat."""
    if count < 1:
        return 0
    if mode not in ("single", "concat", "slots"):
        raise ValueError(f"unknown guide_mode={mode!r}")
    if count > 1 and mode == "single":
        raise ValueError("multiple guides require explicit guide_mode=concat or slots")
    if mode == "slots" and count > 1:
        if not tela_supports_multi_guide(version):
            raise ValueError(f"guide_mode=slots needs verified Tela >=0.4.36; actual {version or 'unknown'}")
        if capacity < count:
            raise ValueError(f"guide_mode=slots requests {count} distinct guides, but workflow has {capacity} slots")
        return count
    if capacity < 1:
        raise ValueError("workflow has no guide video input slot")
    return 1


def guide_label_errors(prompt, slot_count):
    """Only check the numeric H3 media-control tags against real input slots.
    No required words, no natural-language substitution or judgment.
    """
    used = {int(n) for n in re.findall(r"<Video\s+(\d+)>", str(prompt or ""), re.I)}
    invalid = sorted(n for n in used if not 1 <= n <= slot_count)
    if not invalid:
        return []
    return [f"Video tags {invalid} exceed the {slot_count} actual guide slots; "
            "the director must author against the real binding (concat = one Video slot). "
            "Runner does not rewrite prompt tags."]


def subtitle_enabled(cfg: dict) -> bool:
    """Legacy auto-burn flags never apply to drama masters."""
    return (str(cfg.get("mode") or "").strip().lower() not in ("", "drama")
            and (cfg.get("features") or {}).get("subtitles") is True)


def _probe_video_meta(path) -> dict:
    """→ {duration, width, height}；读不到的项为 None。"""
    streams, duration = _merge_streams(path)
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    return {"duration": duration, "width": video.get("width"), "height": video.get("height")}


def _fmt_srt_time(seconds: float) -> str:
    ms = max(0, int(round(float(seconds) * 1000)))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1_000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_ass_time(seconds: float) -> str:
    cs = max(0, int(round(float(seconds) * 100)))
    h, cs = divmod(cs, 360_000)
    m, cs = divmod(cs, 6_000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _wrap_subtitle(text: str, limit: int) -> list[str]:
    """按标点/空格尽量在字边界断行；超长台词继续切行，绝不丢字。"""
    text = " ".join(str(text).split())
    if not text:
        return []
    if len(text) <= limit:
        return [text]
    lines, rest = [], text
    punct = "，。！？；、,.!?; "
    while len(rest) > limit:
        cut = limit
        for i in range(limit, max(1, limit // 2), -1):
            if rest[i - 1] in punct:
                cut = i
                break
        piece = rest[:cut].strip()
        if piece:
            lines.append(piece)
        rest = rest[cut:].strip()
    if rest:
        lines.append(rest)
    return lines


def _ass_escape(text: str) -> str:
    return str(text).replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")


def collect_subtitle_cues(cfg: dict, scenes: list, outputs: list) -> list[dict]:
    """把每个 Job 的 scene.lines 转成全片绝对时间字幕。

    scene.lines 的 in/out 是段内相对秒；这里按实际产物时长累加偏移，不能按
    project.json 的 seconds 估，否则合并后字幕会逐段漂移。
    """
    cues: list[dict] = []
    offset = 0.0
    for sc, path in zip(scenes or [], outputs or []):
        lines = sc.get("lines") or []
        meta = _probe_video_meta(path) if path else {}
        dur = meta.get("duration")
        if not isinstance(dur, (int, float)) or dur <= 0:
            try:
                dur = float(sc.get("seconds"))
            except (TypeError, ValueError):
                dur = 0.0
        if dur <= 0:
            continue
        cursor = 0.0
        for line in lines:
            if not isinstance(line, dict):
                continue
            text = " ".join(str(line.get("text") or "").split())
            if not text:
                continue
            try:
                a = float(line.get("in", cursor))
            except (TypeError, ValueError):
                a = cursor
            try:
                b = float(line["out"]) if "out" in line else a + max(0.8, len(text) / 5.0)
            except (TypeError, ValueError):
                b = a + max(0.8, len(text) / 5.0)
            a = max(0.0, min(a, dur - 0.05))
            b = max(a + 0.3, min(b, dur))
            if b <= a:
                continue
            cues.append({
                "start": offset + a,
                "end": offset + b,
                "text": text,
                "speaker": line.get("speaker"),
                "scene": sc.get("id"),
                "line_id": line.get("line_id"),
            })
            cursor = b
        offset += dur
    cues.sort(key=lambda x: (x["start"], x["end"]))
    return cues


def write_subtitle_files(cues: list[dict], directory, width: int, height: int) -> tuple[Path, Path]:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    srt_path = directory / "subtitles.srt"
    ass_path = directory / "subtitles.ass"

    srt = []
    for i, cue in enumerate(cues, 1):
        text = "\n".join(_wrap_subtitle(cue["text"], 18))
        srt.append(f"{i}\n{_fmt_srt_time(cue['start'])} --> {_fmt_srt_time(cue['end'])}\n{text}\n")
    srt_path.write_text("\n".join(srt), encoding="utf-8-sig")

    size = max(24, int(round(height * 0.048)))
    outline = max(2, int(round(size * 0.08)))
    margin_v = max(24, int(round(height * 0.06)))
    ass = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,Microsoft YaHei,{size},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,"
        f"0,0,0,0,100,100,0,0,1,{outline},0,2,60,60,{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for cue in cues:
        text = r"\N".join(_wrap_subtitle(cue["text"], 18))
        ass.append(
            f"Dialogue: 0,{_fmt_ass_time(cue['start'])},{_fmt_ass_time(cue['end'])},"
            f"Default,,0,0,0,,{_ass_escape(text)}"
        )
    ass_path.write_text("\n".join(ass) + "\n", encoding="utf-8")
    return srt_path, ass_path


def burn_subtitle_file(video: Path, ass: Path, out: Path) -> tuple[bool, str]:
    ff = shutil.which("ffmpeg")
    if not ff:
        return False, "PATH 里没有 ffmpeg"
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ff, "-y", "-v", "error", "-i", str(video),
        "-vf", f"subtitles={ass.name}",
        "-map", "0:v:0", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-movflags", "+faststart", str(out),
    ]
    r = subprocess.run(cmd, cwd=str(ass.parent), capture_output=True, text=True)
    if r.returncode != 0:
        return False, (r.stderr or "ffmpeg 烧录失败").strip()[-1200:]
    return out.is_file() and out.stat().st_size > 512, "" if out.is_file() else "没有产出文件"


def apply_subtitles(cfg: dict, scenes: list, outputs: list, video: Path) -> dict:
    """非短剧显式启用时：生成 SRT/ASS 并烧一份 `.subtitled.mp4`；失败保留干净成片。"""
    if not subtitle_enabled(cfg):
        return {"enabled": False, "status": "disabled"}
    cues = collect_subtitle_cues(cfg, scenes, outputs)
    if not cues:
        log("字幕：已启用，但本片没有 scene.lines 台词，跳过烧录")
        return {"enabled": True, "status": "no_dialogue", "cue_count": 0}

    meta = _probe_video_meta(video)
    width, height = meta.get("width"), meta.get("height")
    if not width or not height:
        log("字幕：读不到成片分辨率，跳过烧录（SRT/ASS 未生成）")
        return {"enabled": True, "status": "no_video_size", "cue_count": len(cues)}

    srt_path, ass_path = write_subtitle_files(cues, video.parent, int(width), int(height))
    base_stem = video.stem
    if base_stem.endswith(".subtitled"):
        base_stem = base_stem[:-len(".subtitled")]
    out = video.with_name(f"{base_stem}.subtitled{video.suffix}")
    if out == video:
        out = video.with_name(f"{base_stem}.subtitled2{video.suffix}")

    ok, err = burn_subtitle_file(video, ass_path, out)
    if not ok:
        log(f"字幕：烧录失败，保留干净成片；SRT/ASS 已生成：{err}")
        return {
            "enabled": True, "status": "failed", "cue_count": len(cues),
            "srt": srt_path.name, "ass": ass_path.name, "error": err,
        }
    log(f"字幕：{len(cues)} 条 -> {_rel_to_base(out).as_posix()}")
    return {
        "enabled": True, "status": "burned", "cue_count": len(cues),
        "srt": srt_path.name, "ass": ass_path.name,
        "output": _rel_to_base(out).as_posix(),
    }


def _merge_streams(path):
    fp = shutil.which("ffprobe")
    if not fp:
        return [], None
    result = subprocess.run([fp, "-v", "error", "-show_streams", "-show_data_hash", "sha256",
                             "-show_entries", "format=duration", "-of", "json", str(path)],
                            capture_output=True, encoding="utf-8", errors="replace")
    try:
        doc = json.loads(result.stdout)
        streams = doc["streams"]
        duration = doc.get("format", {}).get("duration")
        return streams, float(duration) if duration else None
    except (KeyError, TypeError, ValueError):
        return [], None


def _copyable_tela_streams(groups, fps):
    """Only join matching CFR tracks with the same codec initialization and clock."""
    signature = None
    for streams in groups:
        if [s.get("codec_type") for s in streams] not in (["video"], ["video", "audio"]):
            return False
        v = streams[0]
        if (v.get("codec_name") != "h264" or v.get("pix_fmt") != "yuv420p"
                or v.get("r_frame_rate") != f"{fps}/1" or v.get("avg_frame_rate") != f"{fps}/1"
                or not v.get("time_base") or not v.get("extradata_hash") or v.get("side_data_list")):
            return False
        current = [(s.get("codec_name"), s.get("time_base"), s.get("extradata_hash"),
                    s.get("width"), s.get("height")) for s in streams]
        if signature is not None and signature != current:
            return False
        signature = current
        try:
            frames = int(v["nb_frames"])
            if frames <= 0 or abs(float(v["duration"]) - frames / fps) > 0.00001:
                return False
            if any(float(s["start_time"]) != 0 for s in streams):
                return False
            if len(streams) == 2 and (streams[1].get("codec_name") != "aac"
                    or abs(float(streams[1]["duration"]) - frames / fps) > 1 / fps):
                return False
        except (ValueError, KeyError, TypeError):
            return False
    return bool(groups)


def _copy_tela_video(ff, outputs, merged, groups, fps):
    # Keep AAC priming out of the video timeline. Decode each audio track separately.
    count = sum(int(g[0]["nb_frames"]) for g in groups)
    with tempfile.TemporaryDirectory(dir=merged.parent) as tmp:
        dest = Path(tmp) / "merged.mp4"
        if len(outputs) == 1 and len(groups[0]) == 2:
            shutil.copyfile(outputs[0], dest)
        else:
            listing = Path(tmp) / "segments.ffconcat"
            lines, audio, filters = [], [], []
            for idx, (path, streams) in enumerate(zip(outputs, groups)):
                name = Path(path).resolve().as_posix()
                if "\n" in name or "\r" in name:
                    return False
                name = name.replace("'", "'\\''")
                span = int(streams[0]["nb_frames"]) / fps
                lines += [f"file 'file:{name}'", f"duration {span:.9f}"]
                if len(streams) == 2:
                    audio += ["-i", str(path)]
                    filters.append(f"[{idx+1}:a]asetpts=PTS-STARTPTS,apad,atrim=duration={span:.9f}[a{idx}]")
            listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
            if audio:
                labels = "".join(f"[a{i}]" for i in range(len(groups)))
                filters.append(f"{labels}concat=n={len(groups)}:v=0:a=1[a]")
                audio += ["-filter_complex", ";".join(filters), "-map", "0:v:0", "-map", "[a]"]
            else:
                audio = ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                         "-map", "0:v:0", "-map", "1:a", "-t", f"{count/fps:.9f}"]
            result = subprocess.run([ff, "-v", "warning", "-xerror", "-copyts", "-f", "concat", "-safe", "0",
                                     "-auto_convert", "0", "-i", str(listing), *audio,
                                     "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                                     "-movflags", "+faststart", str(dest)],
                                    capture_output=True, encoding="utf-8", errors="replace")
            if result.returncode or "non-monoton" in result.stderr.lower():
                log(f"Tela 视频流复制失败，回退重编码：{result.stderr[-400:]}")
                return False
        streams, _ = _merge_streams(dest)
        if (len(streams) != 2 or not _copyable_tela_streams([streams], fps)
                or int(streams[0]["nb_frames"]) != count
                or streams[0]["extradata_hash"] != groups[0][0]["extradata_hash"]):
            log("Tela 复制结果的流参数、帧数或时长异常，回退重编码")
            return False
        dest.replace(merged)
    log(f"合成视频完成：{merged}（Tela 视频流未重编码，{count} 帧，{fps}fps）")
    return True


def music_master_static_problems(scenes, *, manifest_path=None):
    import dance_jobs
    return dance_jobs.master_timeline(BASE, scenes, manifest_path=manifest_path)


def merge_music_master(outputs, merged, scenes, cfg, *, tela=False, performance=None):
    """Use the declared cut manifest, never infer music intervals from render lengths."""
    manifest = BASE / "task" / "cuts_manifest.json"
    if not manifest.is_file():
        log("舞蹈合成：缺少 cuts_manifest.json，保留原分段音轨；无缝音乐未验证")
        if tela and any(sc.get("extend_from") for sc in scenes):
            return concat_extended(outputs, merged, scenes, cfg["scenes"])
        return make_concat(outputs, merged, tela=tela)
    try:
        doc = json.loads(manifest.read_text(encoding="utf-8-sig"))
        source = Path(doc["meta"]["source"])
        source = source if source.is_absolute() else BASE / source
        cuts = doc["segments"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        fail(f"E_MASTER_MANIFEST_INVALID: {exc}")
    problems, spans, source = music_master_static_problems(scenes, manifest_path=manifest)
    if problems:
        fail("舞蹈母带合成无法验证：" + "；".join(problems[:4]))
    if len(outputs) != len(spans):
        fail(f"E_MASTER_OUTPUT_COUNT: 生成段数 {len(outputs)} 与母带切片数 {len(spans)} 不一致")
    if not source.is_file():
        fail(f"E_MASTER_SOURCE_MISSING: 原始音乐不存在：{doc.get('meta', {}).get('source')}")
    ff = shutil.which("ffmpeg")
    if not ff:
        fail("母带合成需要 ffmpeg")
    fps = int((cfg.get("output") or {}).get("fps") or (cfg.get("defaults") or {}).get("fps") or 24)
    if fps <= 0:
        fail("母带合成 FPS 非法")
    merged = Path(merged)
    merged.parent.mkdir(parents=True, exist_ok=True)
    if any(Path(p).resolve() == merged.resolve() for p in [*outputs, source]):
        fail("合成输出不能覆盖输入")
    inputs, filters, labels, tracks = [], [], [], []
    elapsed, previous = 0.0, 0
    for i, (p, (start, end)) in enumerate(zip(outputs, spans)):
        elapsed += end - start
        boundary = round(elapsed * fps)
        frames = boundary - previous
        if tela and (scenes[i].get("extend_from") or
                     (i+1 < len(scenes) and scenes[i+1].get("extend_from"))):
            import tela_window_plan as tw
            follower = scenes[i] if scenes[i].get("extend_from") else scenes[i+1]
            ext = tw.extend_plan(cfg["scenes"], follower, fps, "cli")
            expected = ext["keep"] if follower is scenes[i] else ext["source_start"] + ext["overlap"]
            if frames != expected:
                fail(f"E_MASTER_EXTEND_BOUNDARY: 母带切点与 Extend 重叠区不一致（{frames} != {expected}），请按音乐时间轴复核分段后重新构建")
        previous = boundary
        streams, _ = _merge_streams(p)
        v = next((s for s in streams if s.get("codec_type") == "video"), {})
        try:
            available = float(v["duration"])
        except (KeyError, ValueError, TypeError):
            fail(f"无法验证视频流时长：{p}")
        try:
            available_frames = int(v.get("nb_frames") or 0)
        except (TypeError, ValueError):
            available_frames = 0
        enough = (available_frames >= frames) if available_frames > 0 else (available + 0.00001 >= frames / fps)
        if frames <= 0 or not enough:
            fail(f"E_MASTER_FRAME_SHORTAGE: 视频段不足目标交付帧数（需 {frames} 帧，实际 {available:g}s/{available_frames or '?'} 帧），不能静默补帧：{p}")
        if v.get("nb_frames") == str(frames):
            tracks.append([v])
        inputs += ["-i", str(p)]
        filters.append(f"[{i}:v]setpts=PTS-STARTPTS,fps={fps},trim=end_frame={frames},setpts=PTS-STARTPTS,format=yuv420p[v{i}]")
        labels.append(f"[v{i}]")
    filters.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0[v]")
    import dance_singing
    video_filter_count = len(filters)
    aidx = len(outputs)
    with tempfile.TemporaryDirectory(dir=merged.parent) as tmp:
        if performance:
            import audio_production
            try:
                audio_production.check_performance_clock(performance, [b - a for a, b in spans], fps)
                if performance["cues"]:
                    source = dance_singing.mixed_master(BASE, source, spans, performance["cues"], tmp)
                    spans = [(0, elapsed)]
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                fail(f"表演声音母带合成失败: {exc}")
        inputs += ["-i", str(source)]
        filters.extend(dance_singing.master_filters(spans, aidx))
        dest = Path(tmp) / "master.mp4"
        if len(tracks) == len(outputs) and _copyable_tela_streams(tracks, fps):
            video = Path(tmp) / "picture.mp4"
            if _copy_tela_video(ff, outputs, video, tracks, fps):
                graph = ";".join(filters[video_filter_count:]).replace(f"[{aidx}:a]", "[1:a]")
                copy_result = subprocess.run([ff, "-v", "error", "-xerror", "-i", str(video),
                    "-i", str(source), "-filter_complex", graph, "-map", "0:v:0", "-map", "[a]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                    str(dest)], capture_output=True)
                if not copy_result.returncode:
                    result_tracks, _ = _merge_streams(dest)
                    if (_copyable_tela_streams([result_tracks], fps) and len(result_tracks) == 2
                            and int(result_tracks[0]["nb_frames"]) == previous
                            and abs(float(result_tracks[1]["duration"]) - elapsed) <= .025):
                        dest.replace(merged)
                        log(f"母带合成完成，复制视频流 {previous} 帧")
                        return True
        result = subprocess.run([ff, "-y", *inputs, "-filter_complex", ";".join(filters),
                                 "-map", "[v]", "-map", "[a]", "-c:v", "libx264",
                                 "-r", str(fps), "-preset", "medium", "-crf", "16" if tela else "20",
                                 "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                                 str(dest)], capture_output=True, text=True)
        if result.returncode or not dest.is_file():
            fail(f"母带合成失败：{(result.stderr or '')[-1200:]}")
        streams, _ = _merge_streams(dest)
        try:
            v = next(s for s in streams if s.get("codec_type") == "video")
            a = next(s for s in streams if s.get("codec_type") == "audio")
            if (int(v["nb_frames"]) != previous or abs(float(a["duration"]) - elapsed) > 0.025
                    or abs(float(v["duration"]) - previous/fps) > .001
                    or any(abs(float(s["start_time"])) > .001 for s in (v, a))):
                raise ValueError(f"交付帧数或音频时长不一致 {previous} {elapsed} {v.get('nb_frames')} {v.get('duration')} {a.get('duration')}")
        except (StopIteration, KeyError, ValueError, TypeError) as exc:
            fail(f"母带合成验证失败：{exc}")
        dest.replace(merged)
    log(f"舞蹈母带合成完成：{merged}，{previous} 帧，原始音乐 {elapsed:.3f}s")
    return True


def make_concat(outputs, merged, target_fps=None, *, tela=False):
    """Compatible Tela clips retain their video stream. Normalize mixed clips via filters."""
    if not outputs:
        fail("没有可合成的视频段")
    ff = shutil.which("ffmpeg")
    if not ff:
        log("未找到 ffmpeg：跳过合并（分段视频已交付）；安装 ffmpeg 并重跑即可")
        return False
    merged = Path(merged)
    merged.parent.mkdir(parents=True, exist_ok=True)

    probes = [_merge_streams(path) for path in outputs]
    groups = [streams for streams, _ in probes]
    videos = [next((s for s in streams if s.get("codec_type") == "video"), {}) for streams in groups]
    try:
        num, _, den = videos[0].get("r_frame_rate", "24/1").partition("/")
        fps = float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        fps = 24
    fps = max(1, round(float(target_fps or fps or 24)))
    sizes = [(v["width"], v["height"], Path(p).name) for p, v in zip(outputs, videos)
             if v.get("width") and v.get("height")]
    # 混合清晰度成片统一：不同生成任务可用不同 MP，但最终拼接必须是统一画幅/宽高/FPS/编码。
    # 交付尺寸取所有段中面积最大的那一段；其余段等比缩放并居中补边（不裁切、不拉伸，
    # 也不为了统一成片尺寸反向强制所有原生生成任务用同一个 MP）。
    delivery_size = None
    if sizes:
        delivery_size = max(((w, h) for w, h, _ in sizes), key=lambda wh: wh[0] * wh[1])
        if len({(w, h) for w, h, _ in sizes}) > 1:
            log("成片统一输出尺寸："
                + "、".join(f"{n} {w}×{h}" for w, h, n in sizes)
                + f" → {delivery_size[0]}×{delivery_size[1]}（等比缩放 + 居中补边）")

    if any(Path(p).resolve() == merged.resolve() for p in outputs):
        fail("合并路径不能覆盖输入分段")
    if tela and merged.suffix.lower() == ".mp4" and all(Path(p).suffix.lower() == ".mp4" for p in outputs):
        if _copyable_tela_streams(groups, fps) and _copy_tela_video(ff, outputs, merged, groups, fps):
            return True
        log("Tela 未满足视频流直接复制条件，统一帧率并重编码")

    crf = "16" if tela else "20"
    # 分段输入先排完（序号 0..n-1），补静音的 lavfi 源统一排在它们之后（序号 n..）：
    # 滤镜图按这个序号写，lavfi 源若夹在分段中间追加，序号就会错位（无声段后面还有段时必炸）
    inputs, silent, chains, pairs = [], [], [], ""
    n_silent = 0
    elapsed = 0.0
    delivered = 0
    for idx, p in enumerate(outputs):
        inputs += ["-i", str(p)]
        streams, dur = probes[idx]
        has_audio = not streams or any(s.get("codec_type") == "audio" for s in streams)
        # 以视频流的时间轴累计取整，输入帧数不能直接按目标帧率解释。
        video = videos[idx]
        seconds = None
        try:
            seconds = float(video.get("duration") or 0)
        except (TypeError, ValueError):
            pass
        if not seconds or seconds <= 0:
            for field in ("avg_frame_rate", "r_frame_rate"):
                try:
                    num, _, den = str(video.get(field)).partition("/")
                    seconds = int(video["nb_frames"]) * float(den or 1) / float(num)
                    if seconds > 0:
                        break
                except (KeyError, TypeError, ValueError, ZeroDivisionError):
                    continue
        seconds = seconds if seconds and seconds > 0 else dur
        span, vtrim = None, ""
        if seconds and seconds > 0:
            elapsed += seconds
            nf = round(elapsed * fps) - delivered
            if nf < 1:
                fail(f"分段不足一个目标帧：{p}")
            delivered += nf
            span = f"{nf / fps:.9f}"
            vtrim = f"tpad=stop_mode=clone:stop=1,trim=end_frame={nf},"
        _fit = ""
        if delivery_size and videos[idx].get("width") and videos[idx].get("height") \
                and (videos[idx]["width"], videos[idx]["height"]) != delivery_size:
            _dw, _dh = delivery_size
            _fit = (f"scale={_dw}:{_dh}:force_original_aspect_ratio=decrease:flags=lanczos,"
                    f"pad={_dw}:{_dh}:(ow-iw)/2:(oh-ih)/2:color=black,")
        chains.append(f"[{idx}:v]setpts=PTS-STARTPTS,fps={fps},{_fit}{vtrim}format=yuv420p,setpts=PTS-STARTPTS[v{idx}]")
        if has_audio:
            af = "aresample=44100"
            if span:
                af += f",apad,atrim=0:{span},asetpts=PTS-STARTPTS"
            chains.append(f"[{idx}:a]{af}[a{idx}]")
            pairs += f"[v{idx}][a{idx}]"
        else:
            # 缺音轨的段补一路静音源（每段独立一路，输出仍带音轨）。静音长度必须等于该段时长：
            # concat 的每一段取其中最长的流，静音给长了合并结果就会被拖长
            sid = len(outputs) + n_silent
            n_silent += 1
            if not span:
                fail(f"无法确定静音段时长，不能合并：{p}")
            silent += ["-f", "lavfi", "-t", span, "-i", "anullsrc=r=44100:cl=stereo"]
            chains.append(f"[{sid}:a]atrim=0:{span},aresample=44100,asetpts=PTS-STARTPTS[a{idx}]")
            pairs += f"[v{idx}][a{idx}]"
    fc = ";".join(chains) + ";" + pairs + \
        f"concat=n={len(outputs)}:v=1:a=1[v][a]"
    r = subprocess.run([ff, "-y", *inputs, *silent, "-filter_complex", fc,
                        "-map", "[v]", "-map", "[a]",
                        "-r", str(fps), "-fps_mode", "cfr",
                        "-c:v", "libx264", "-preset", "medium", "-crf", crf,
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                        "-movflags", "+faststart", str(merged)],
                       capture_output=True, text=True)
    if r.returncode != 0 or not merged.is_file() or merged.stat().st_size < 1024:
        fail(f"ffmpeg 合成失败：{(r.stderr or '')[-1200:]}")
    log(f"合成视频完成：{merged}（{merged.stat().st_size} bytes，统一 {fps:g}fps 重编码，CRF {crf}）")
    return True


def _cap(caps, key, field=None):
    v = caps.get(key) or {}
    return v.get(field) if field else v


def check_capabilities(cfg, pre, warn=None):
    """用户选项与工作流真实能力的一致性检查（P0）：不匹配必须在预检中指名，不静默替换。

    `range.max` 是硬范围；`recommended_max` 只是显存建议值，超过时进入 warn，
    仍按用户选择执行。Tela 的 1.0MP 属于后者，不能当成引擎上限。
    """
    if warn is None:
        warn = []
    caps = cfg.get("capabilities") or {}
    out = {**(cfg.get("defaults") or {}), **(cfg.get("output") or {})}
    ar = out.get("aspect_ratio")
    ar_values = _cap(caps, "aspect_ratio", "values") or []
    if ar and ar_values and ar not in ar_values:
        pre.append(f"画幅 {ar} 不在工作流实际支持值 {ar_values} 中；"
                   f"请用实际 combo 中的值或让 AI 推荐最接近项")
    mp = out.get("megapixels")
    mp_values = _cap(caps, "megapixels", "values") or []
    mp_range = _cap(caps, "megapixels", "range") or {}
    if isinstance(mp, str) and mp.strip().lower() == "auto":
        mp = None              # 智能清晰度：逐 Job 解析后由解析器按真实值核对，不是固定值
    if mp is not None:
        if mp_values and float(mp) not in [float(x) for x in mp_values]:
            pre.append(f"清晰度 {mp}MP 不在工作流允许值 {mp_values} 中")
        elif mp_range:
            lo, hi = mp_range.get("min"), mp_range.get("max")
            if (lo is not None and float(mp) < float(lo)) or (hi is not None and float(mp) > float(hi)):
                pre.append(f"清晰度 {mp}MP 越界（工作流范围 {mp_range}）")
        rec = _cap(caps, "megapixels", "recommended_max")
        if rec is not None and float(mp) > float(rec):
            basis = _cap(caps, "megapixels", "recommended_basis") or ""
            warn.append(f"清晰度 {mp}MP 超过 {rec}MP 的显存建议值"
                        + (f"（{basis}）" if basis else "")
                        + "；按用户选择继续，OOM 会原样报错，不自动降档")
    fps = out.get("fps")
    fps_values = _cap(caps, "fps", "values") or []
    if fps is not None and fps_values and int(fps) not in [int(x) for x in fps_values]:
        pre.append(f"FPS {fps} 不在工作流允许值 {fps_values} 中")
    if any(sc.get("audio_file") for sc in (cfg.get("scenes") or [])) \
            and caps.get("audio_input") == "unsupported":
        pre.append("工作流不支持音频输入，但有段配置了 audio_file；"
                   "请更换工作流或去掉音频（不静默忽略）")
    feats = cfg.get("features") or {}
    uo = cfg.get("user_options") or {}
    if (feats.get("dialogue_lipsync")
            or str(uo.get("lipsync_policy") or "").lower() not in ("", "none", "off", "false")) \
            and caps.get("dialogue_audio") == "unsupported":
        pre.append("用户要求对白/口型，但工作流不支持音频生成；"
                   "提示词请求不等于工作流能力，请更换工作流或关闭该选项")


def ref2va_guide_capacity(graph):
    """H3 Ref2VA 的参考视频是 autogrow 的 IMAGE 槽（`ref_videos.ref_video_k`，min 0 / max 3）：
    没连线时这些键根本不出现在 inputs 里，光看键名会误判成"节点不支持视频"。
    返回 (已接槽数, 节点上限)；找不到 Ref2VA 节点时返回 (None, None)。"""
    if not isinstance(graph, dict):
        return None, None
    for node in graph.values():
        if "MiniMaxH3ReferenceToVideo" not in str((node or {}).get("class_type") or ""):
            continue
        ins = node.get("inputs") or {}
        used = len([k for k in ins if re.match(r"ref_videos\.ref_video_\d+$", k)])
        return used, 3
    return None, None


def _api_link_node(value):
    if isinstance(value, (list, tuple)) and value and isinstance(value[0], (str, int)):
        return str(value[0])
    return None


def _api_upstream_classes(graph, node_id, seen=None):
    seen = seen or set()
    if node_id in seen or node_id not in graph:
        return set()
    seen.add(node_id)
    node = graph.get(node_id) or {}
    out = {str(node.get("class_type") or "")}
    for v in (node.get("inputs") or {}).values():
        up = _api_link_node(v)
        if up:
            out |= _api_upstream_classes(graph, up, seen)
    return out


def _api_upstream_nodes(graph, node_id, seen=None):
    seen = seen or set()
    if node_id in seen or node_id not in graph:
        return {}
    seen.add(node_id)
    node = graph.get(node_id) or {}
    out = {str(node_id): node}
    for v in (node.get("inputs") or {}).values():
        up = _api_link_node(v)
        if up:
            out.update(_api_upstream_nodes(graph, up, seen))
    return out


GUIDE_SEQ_MIN_FRAMES = 22


def _api_int_literal(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and float(value).is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def _guide_frame_chain_errors(nodes, label, aid):
    """引导帧必须是上一段尾部 ≥22 帧序列并过加噪；单帧或 5 帧在 17k+5 网格上会被压到最小档。"""
    errs = []
    frames = 0
    range_found = False
    for nid, n in (nodes or {}).items():
        ct = str((n or {}).get("class_type") or "")
        ins = (n or {}).get("inputs") or {}
        if "GetImageRangeFromBatch" in ct:
            range_found = True
            nf = _api_int_literal(ins.get("num_frames"))
            if nf is not None:
                frames = max(frames, nf)
            if _api_int_literal(ins.get("start_index")) != -1:
                errs.append(f"{label}: AddGuide#{aid} 必须取源段尾部 start_index=-1")
        elif "VHS_LoadVideo" in ct:
            if any(_api_int_literal(ins.get(k, 0)) != 0 for k in ("frame_load_cap", "skip_first_frames")):
                errs.append(f"{label}: AddGuide#{aid} 必须加载完整源段后取尾")
    if frames < GUIDE_SEQ_MIN_FRAMES:
        got = f"取到 {frames} 帧" if frames else "没有可判定的帧数"
        errs.append(f"{label}: AddGuide#{aid} 的引导帧不足 {GUIDE_SEQ_MIN_FRAMES} 帧（{got}）；"
                    f"要用 VHS_LoadVideo 载上一段尾部 {GUIDE_SEQ_MIN_FRAMES} 帧再经 "
                    f"GetImageRangeFromBatch(-1, {GUIDE_SEQ_MIN_FRAMES})")
    short_caps = []
    for nid, n in (nodes or {}).items():
        if "VHS_LoadVideo" not in str((n or {}).get("class_type") or ""):
            continue
        cap = _api_int_literal(((n or {}).get("inputs") or {}).get("frame_load_cap"))
        if cap and 0 < cap < GUIDE_SEQ_MIN_FRAMES:
            short_caps.append(f"{nid}={cap}")
    if short_caps:
        errs.append(f"{label}: VHS_LoadVideo 只载了 {', '.join(short_caps)} 帧，"
                    f"尾部再取 {GUIDE_SEQ_MIN_FRAMES} 帧也是空的；把 frame_load_cap 设为 0"
                    "（整段解码）再用取帧节点取尾")
    if not any("ImageAddNoise" in str((n or {}).get("class_type") or "") for n in (nodes or {}).values()):
        errs.append(f"{label}: AddGuide#{aid} 的引导帧没有过 ImageAddNoise（0.2–0.5）；"
                    "纯帧复制的接缝会偏亮偏油")
    if not range_found:
        errs.append(f"{label}: AddGuide#{aid} 的引导链没有 GetImageRangeFromBatch；"
                    f"尾 {GUIDE_SEQ_MIN_FRAMES} 帧必须由取帧节点取出（start_index=-1）")
    return errs


def wire_guide_frame_chain(graph, num_frames=None, seed=567, strength=0.5):
    """把 AddGuide 的 image 链改写成「上一段尾部 N 帧 + 加噪」，返回改动说明。

    官方长视频口径：VHS_LoadVideo（整段解码）→ GetImageRangeFromBatch(start=-1, N)
    → ImageAddNoise(0.2–0.5) → AddGuide.image。这里只做结构改写，不动 VHS 的
    skip/cap（那两个参数一动就变成裁头，不是取尾）。改不动时返回空列表，交给
    addguide_wiring_errors 报错，不猜结构。
    """
    frames = int(num_frames or GUIDE_SEQ_MIN_FRAMES)
    changed = []
    guides = [nid for nid, n in (graph or {}).items()
              if "MiniMaxH3AddGuide" in str((n or {}).get("class_type") or "")]
    for aid in guides:
        ins = (graph.get(aid) or {}).setdefault("inputs", {})
        src = _api_link_node(ins.get("image"))
        if not src or src not in graph:
            continue
        nodes = _api_upstream_nodes(graph, src)
        if not any("VHS_LoadVideo" in str((n or {}).get("class_type") or "")
                   for n in nodes.values()):
            continue                      # 图片输入不是视频引导，交给校验报错
        leaf = src
        if "ImageAddNoise" in str((graph.get(leaf) or {}).get("class_type") or ""):
            up = _api_link_node(((graph.get(leaf) or {}).get("inputs") or {}).get("image"))
            if not up or up not in graph:
                continue
            leaf = up
        if "GetImageRangeFromBatch" in str((graph.get(leaf) or {}).get("class_type") or ""):
            rng = leaf
            graph[rng].setdefault("inputs", {})
            graph[rng]["inputs"]["start_index"] = -1
            graph[rng]["inputs"]["num_frames"] = frames
        else:
            rng = f"{leaf}_rng"
            graph[rng] = {"class_type": "GetImageRangeFromBatch",
                          "inputs": {"images": [leaf, 0], "start_index": -1,
                                     "num_frames": frames}}
            changed.append(f"新增取帧节点 {rng}（-{frames} 帧）")
        noise = f"{rng}_noise"
        if "ImageAddNoise" in str((graph.get(noise) or {}).get("class_type") or ""):
            graph[noise]["inputs"] = {"image": [rng, 0], "seed": seed, "strength": strength}
        else:
            graph[noise] = {"class_type": "ImageAddNoise",
                            "inputs": {"image": [rng, 0], "seed": seed, "strength": strength}}
            changed.append(f"新增加噪节点 {noise}（seed {seed} / strength {strength}）")
        if ins.get("image") != [noise, 0]:
            ins["image"] = [noise, 0]
            changed.append(f"AddGuide#{aid}.image → {noise}")
        # VHS 要是被截成几帧，取尾就取空了：引导链上的解码节点一律整段解码
        for nid, n in nodes.items():
            if "VHS_LoadVideo" not in str((n or {}).get("class_type") or ""):
                continue
            vins = graph[nid].setdefault("inputs", {})
            if vins.get("format") in ("AnimateDiff", "video"):
                vins["format"] = "None"
            cap = _api_int_literal(vins.get("frame_load_cap"))
            skip = _api_int_literal(vins.get("skip_first_frames"))
            touched = False
            if cap is not None and cap != 0:
                vins["frame_load_cap"] = 0
                touched = True
            if skip:
                vins["skip_first_frames"] = 0
                touched = True
            if touched:
                changed.append(f"VHS#{nid} 整段解码（frame_load_cap 0 / skip 0）")
    return changed


def addguide_wiring_errors(graph, label):
    """确认 AddGuide 不是旁路节点：conditioning 进实际 guider/sampler，image 上游来自视频。"""
    if not isinstance(graph, dict) or not graph:
        return [f"{label}: 读不到工作流 API 图，无法确认 AddGuide 是否接通"]
    errs = []
    guides = [nid for nid, n in graph.items()
              if "MiniMaxH3AddGuide" in str((n or {}).get("class_type") or "")]
    if not guides:
        return [f"{label}: 工作流没有 MiniMaxH3AddGuide（或节点被 bypass 未导出）；"
                "当前工作流不支持真正的连续镜头引导，不能写 addguide: true"]
    for aid in guides:
        bg = [nid for nid, n in graph.items()
              if _api_link_node((((n or {}).get("inputs") or {}).get("conditioning"))) == aid
              and "BasicGuider" in str((n or {}).get("class_type") or "")]
        if not bg:
            errs.append(f"{label}: MiniMaxH3AddGuide#{aid} 的 CONDITIONING 没有接到 BasicGuider，"
                        "当前是旁路/孤立节点")
            continue
        for bid in bg:
            sampler = [nid for nid, n in graph.items()
                       if _api_link_node((((n or {}).get("inputs") or {}).get("guider"))) == bid
                       and ("Sampler" in str((n or {}).get("class_type") or "")
                            or "Guider" in str((n or {}).get("class_type") or ""))]
            if not sampler:
                errs.append(f"{label}: BasicGuider#{bid} 没有接到采样器，AddGuide 不会进入成片")
        image_link = _api_link_node(((graph.get(aid) or {}).get("inputs") or {}).get("image"))
        if not image_link:
            errs.append(f"{label}: MiniMaxH3AddGuide#{aid} 的 image 没有接线")
        else:
            up = _api_upstream_classes(graph, image_link)
            if not any("VHS_LoadVideo" in c for c in up):
                errs.append(f"{label}: AddGuide#{aid} 的 image 上游没有 VHS_LoadVideo；"
                            "这看起来是末帧图片输入，不是真正的视频引导")
            else:
                errs.extend(_guide_frame_chain_errors(
                    _api_upstream_nodes(graph, image_link), label, aid))
    return errs


def detect_mode(cfg):
    m = str(cfg.get("mode") or "").strip().lower()
    if m in ("hybrid", "dance+drama", "drama+dance"):
        fail("mode 不接受 hybrid；请写 mode=drama + features.music_sync=true"
             "（或 mode=dance + features 开关）")
    if m in ("dance", "drama", "motion_transfer"):
        return m                         # 显式 mode 永不被素材特征覆盖
    scenes = cfg.get("scenes") or []
    assets = cfg.get("assets") or []
    # 有参考视频且无音频/资产 → 动作迁移优先（不能被下面的音频/资产分支吃掉）
    if any(s.get("video_ref") for s in scenes) or cfg.get("source_video"):
        if not (any(s.get("audio_file") for s in scenes) or cfg.get("music") or cfg.get("lyrics_file")):
            return "motion_transfer"
    if any(s.get("audio_file") for s in scenes) or cfg.get("music") or cfg.get("lyrics_file"):
        return "dance"
    if any(a.get("kind") in ("character", "scene", "prop") for a in assets):
        return "drama"
    fail("无法自动判断意图（dance/drama/motion_transfer）——请让外部 AI 在 project.json 里写 mode 字段")


def resolve_features(cfg, mode):
    f = {"music_sync": mode == "dance",
         "dance_choreography": mode == "dance",
         "dialogue_lipsync": False,
         "subtitles": False}
    for k in f:
        v = (cfg.get("features") or {}).get(k)
        if isinstance(v, bool):
            f[k] = v
    if str(mode).strip().lower() == "drama":
        f["subtitles"] = False
    return f


# Set by run_one on each call; the rest gate counts only real submissions.
LAST_RUN_SKIPPED = False

# 交互运行（用户亲手敲 run_all.py / 双击一键启动.bat）本身就是重跑意图：
# failed 段自动允许重试。一键启动脚本（含 --silent / --detach）会固定注入
# --retry-failed，用户不需要追加恢复参数；只有直接调 Runner 且静默代跑时才需显式开关。
INTERACTIVE_RUN = True


def _capture_request_evidence(client, key, run_id, prompt, refs, first_frame, last_frame,
                              pins, mapping, output_node, prompt_id, graph,
                              audio=None, audio_driver=None,
                              audio_source=None, audio_driver_source=None):
    """R08: persist what this submission actually sent and bind it by SHA256."""
    snap = getattr(client, "last_request", None)
    if not isinstance(snap, dict):
        return None
    try:
        import engine_request_evidence as ere
    except ImportError:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        import engine_request_evidence as ere
    engine = snap.get("engine") or ("tela" if isinstance(client, TelaClient) else "comfyui")
    inputs, preprocess, chain = [], [], []
    if engine == "comfyui":
        wanted = {str(r) for r in [*(refs or []), first_frame, last_frame] if r}
        uploads_used = [u for u in (snap.get("uploads") or [])
                        if str(u.get("submitted_file")) in wanted]
        by_sub = {str(u.get("submitted_file")): u for u in uploads_used}
        for i, ref in enumerate(refs or []):
            rec = by_sub.get(str(ref)) or {}
            inputs.append({"label": f"<Picture {i + 1}>", "control": "reference",
                           "submitted_file": str(ref),
                           "source_file": rec.get("source_file") or str(ref),
                           "sha256": rec.get("sha256") or ere.sha256_file(ref)})
        for keyc, val in (("first_frame", first_frame), ("last_frame", last_frame)):
            if val:
                rec = by_sub.get(str(val)) or {}
                inputs.append({"label": keyc, "control": keyc,
                               "source_file": rec.get("source_file") or str(val),
                               "submitted_file": str(val),
                               "sha256": rec.get("sha256") or ere.sha256_file(val)})
        preprocess = [{"kind": "upload", "source_file": u.get("source_file"),
                       "submitted_file": u.get("submitted_file"),
                       "source_sha256": u.get("sha256"), "submitted_sha256": u.get("sha256"),
                       "sha256": u.get("sha256")} for u in uploads_used]
        for label, control, submitted, source in (
                ("<Audio 1>", "audio", audio, audio_source),
                ("Audio Driver", "audio_driver", audio_driver, audio_driver_source)):
            if not source:
                continue
            digest = ere.sha256_file(source)
            inputs.append({"label": label, "control": control,
                           "submitted_file": str(submitted or Path(source).name),
                           "source_file": str(source), "sha256": digest})
            preprocess.append({"kind": "audio_copy", "source_file": str(source),
                               "submitted_file": str(submitted or Path(source).name),
                               "source_sha256": digest,
                               "submitted_sha256": digest, "sha256": digest})
        graph_actual = (snap.get("payload") or {}).get("prompt") or graph
        out_id = (mapping.get(output_node) or {}).get("node")
        chain = ere.comfy_output_chain(graph_actual, out_id)
    else:
        inputs = snap.get("inputs_detail") or []
        preprocess = snap.get("preprocess") or []
    doc = ere.build_evidence(
        BASE, job_key=key, run_id=run_id, engine=engine, transport=snap.get("transport"),
        endpoint=snap.get("endpoint"), payload=snap.get("payload"),
        prompt=snap.get("prompt") or prompt, prompt_id=prompt_id, inputs=inputs,
        pins=(pins if pins is not None else snap.get("pins")), preprocessing=preprocess,
        output_chain=chain, mapping=mapping)
    return ere.write_evidence(BASE, run_id, key, doc)


def _scene_design_binding(key):
    """Record the Job creative-design digest at completion time.

    The digest is computed from the project's current design inputs before the
    scene is generated.  A later reuse check compares this completion-time
    binding with the current design, so editing an old project's design after
    the video was made can no longer launder the old video as the new design.
    """
    jid = key.split(":", 1)[1] if ":" in key else key
    project_path = BASE / "project.json"
    if not project_path.is_file():
        return None, f"project.json 不存在：{project_path}"
    try:
        project = json.loads(project_path.read_text(encoding="utf-8-sig"))
        if not isinstance(project, dict):
            return None, "project.json 必须为对象"
        import design_binding
        route = project.get("mode") or project.get("route")
        digest, _ = design_binding.job_design_digest(
            BASE, project, jid, route=route)
        return digest, None
    except Exception as exc:  # recorded as an explicit unbound reason; never silent
        return None, f"{type(exc).__name__}: {exc}"


def dance_music_sync_scenes(cfg, scenes):
    """Dance scenes whose final music is the declared cuts-manifest master."""
    features = cfg.get("features") or {}
    mode = cfg.get("mode") or cfg.get("route")
    return bool(
        mode == "dance"
        and features.get("music_sync") is True
        and not features.get("dialogue_lipsync")
        and scenes
        and all(isinstance(sc, dict) and sc.get("audio_file") and not sc.get("lines")
                for sc in scenes)
    )


def raw_clock_issue(path, budget):
    """Validate a real generation file without treating request frames as an exact contract.

    H3 output length is an observed fact.  Every reusable file must probe as
    a decodable video stream; when an explicit delivery trim budget is active
    it must also contain at least the requested trim frames.  Exact
    frame/fps equality is never required from the raw model output.
    """
    need = None
    if isinstance(budget, dict):
        raw_need = budget.get("trim_frames")
        if (isinstance(raw_need, int) and not isinstance(raw_need, bool)
                and raw_need > 0):
            need = raw_need
    try:
        fps, frames, _ = tela_probe_video(path)
    except Exception as exc:
        return f"{path} 无法探测视频流：{exc}"
    if not fps or not frames or frames <= 0:
        return f"{path} 无法读取有效视频流（文件缺失、损坏或不可解码）"
    if need is not None and frames < need:
        return (f"{path} 实测 {frames} 帧/{fps:g}fps，少于显式交付裁切所需 "
                f"{need} 帧；请调整裁切策略或重新生成")
    return None


def resume_conflicts(cfg, scenes, state):
    """Inspect existing segment files before a full resume can move or submit anything."""
    post = cfg.get("postprocess") or {}
    # Legacy trim budgets must not be reactivated for Dance music sync; raw
    # segments are judged by decodability and re-aligned by the current run.
    budgets = ({} if dance_music_sync_scenes(cfg, scenes)
               else ((post.get("segments") or {}) if post.get("trim_to_target") else {}))
    issues = []
    for sc in scenes:
        sid = sc["id"]
        row = state.get("scene:" + sid) or {}
        path = BASE / (sc.get("file") or f"segments/{sid}.mp4")
        if not path.is_file():
            if row.get("status") == "completed":
                issues.append(f"{sid} 标记完成但文件缺失：{path}")
        elif row.get("status") == "completed" and not sc.get("extend_from"):
            if reason := raw_clock_issue(path, budgets.get(sid)):
                issues.append(f"{sid} {reason}")
    return issues


def run_one(key, *, graph, mapping, client, state, fingerprint, target,
            prompt, seed, seconds, refs, audio=None, audio_driver=None,
            voice_refs=None,
            audio_source=None, audio_driver_source=None, source_video=None, video_refs=None,
            chain_image=None, first_frame=None, last_frame=None, guide_has_audio=False,
            kinds=("images",), node_key="image_output", retry_failed=False, run_id=None,
            pins=None, keyframe_until=None, addguide=False, deps=None,
            protect_existing=False, force=False, frame_budget=None,
            context_windows=None, sparse_attention=None, canvas=None, mask=None, denoise=None):
    global LAST_RUN_SKIPPED
    LAST_RUN_SKIPPED = False
    target = Path(target)
    if not target.is_absolute():
        target = BASE / target
    plan_sha = None
    if key.startswith("scene:") and (BASE / "task/shot-spec.json").is_file():
        lock_file = BASE / "task/source-plan-lock.json"
        if lock_file.is_file():
            lock = load_json(lock_file)
            plan_sha = (lock.get("job_sha256") or {}).get(key.split(":", 1)[1])
            if not plan_sha:
                fail(f"{key} 未绑定当前源计划，重新编译后再执行")
    record = {"deps": dict(deps)} if deps else {}   # 这段用的是哪一版上游产物
    if plan_sha:
        record["source_plan_lock_sha256"] = plan_sha
    e = state.entry(key, fingerprint)
    raw = state.data.get(key) or {}
    if key.startswith("scene:"):
        changed = raw.get("fingerprint") != fingerprint or res_changed(raw) or (
            plan_sha and raw.get("source_plan_lock_sha256") != plan_sha)
        if raw.get("status") in ("submitted", "unknown", "intent") and (changed or force):
            fail(f"{key} 上次提交尚未核实，先核对引擎任务 {raw.get('prompt_id')}，不能直接覆盖提交")
        if protect_existing and not force and changed and target.is_file():
            fail(f"{key} 当前输入与旧视频来源不一致，未归档或重投。核对后用 --segments {key[6:]} 定向重跑")
    if target.is_file() and target.stat().st_size > 512 and raw.get("output_sha256"):
        if sha256_file(target) != raw["output_sha256"]:
            if protect_existing:
                fail(f"{key} 旧片与完成记录哈希不符，保留现场。核对后定向 --segments {key[6:]} 重跑")
            quarantine = target.with_name(f"{target.stem}.corrupt{target.suffix}")
            if quarantine.exists():
                quarantine = target.with_name(
                    f"{target.stem}.corrupt-{int(time.time())}{target.suffix}")
            try:
                os.replace(str(target), str(quarantine))
            except OSError as ex:
                fail(f"{key} 产物校验失败且无法隔离损坏文件：{ex}；{target}")
            log(f"{key} 已有产物 SHA256 与完成记录不符（截断/损坏），已隔离为 "
                f"{quarantine.name}，不登记为可复用，重新生成")
            state.set(key, fingerprint, "failed", pre_submit=True,
                      error="output integrity check failed: sha256 mismatch")
            e = state.entry(key, fingerprint)
    # 视频复用必须有当前配置的完成记录；文件存在不能证明是当前配置的产物。
    # 无来源记录的视频先保留并提示显式重跑，不冒充完成；用户提供的资产保持原语义。
    if target.is_file() and target.stat().st_size > 512:
        # R1：画幅 / 清晰度 / FPS 变了，这一段必须重跑——旧产物的分辨率与当前配置不一致，
        # 混着合成会得到分辨率不统一的片。
        raw = state.data.get(key) or {}
        old_res, cur_res = raw.get("res_sig"), res_signature()
        # 改了有效配置（模型 / LoRA / 采样 / 提示词 / 参考图……）也必须重跑：
        # 旧产物对应的是上一份配置，不能当成这次配置的结果继续用。
        # 规格《H3 生成工程系统改造方案》P0：改参数后不许再跳过旧视频。
        changed = bool(raw.get("fingerprint")) and raw.get("fingerprint") != fingerprint
        if key.startswith("scene:") and not raw.get("fingerprint") and not force:
            fail(f"{key} 已有视频但没有生成来源指纹：{target}；"
                 "不能确认与当前配置一致。核对旧任务后，对该段使用 --force-rerun（先备份再生成）。")
        if force or res_changed(raw):
            try:
                bak = backup_product(target)
            except OSError as ex:
                fail(f"{key} 旧产物备份失败：{ex}；保留现场，不覆盖。")
            if not bak:
                fail(f"{key} 旧产物备份失败：{target}；保留现场，不覆盖。")
            log(f"{key} 强制重跑或画幅/清晰度已变（{json.dumps(old_res, ensure_ascii=False)} → "
                f"{json.dumps(cur_res, ensure_ascii=False)}），这一段重跑"
                + (f"；旧产物备份为 {bak.name}" if bak else ""))
        elif changed:
            old_run = raw.get("run_id") or f"seg-{str(raw.get('fingerprint'))[:8]}"
            try:
                arch = archive_product(target, old_run)
            except OSError as ex:
                fail(f"{key} 旧产物归档失败：{ex}；保留现场，不覆盖。")
            if not arch:
                fail(f"{key} 旧产物归档失败：{target}；保留现场，不覆盖。")
            log(f"{key} 的有效配置已变（指纹 {str(raw.get('fingerprint'))[:8]} → "
                f"{str(fingerprint)[:8]}），按新配置重新生成这一段"
                + f"；旧产物已归档到 {RUNS_DIRNAME}/{old_run}/")
        elif plan_sha and raw.get("source_plan_lock_sha256") != plan_sha:
            old_run = raw.get("run_id") or "legacy-before-source-plan-lock"
            try:
                arch = archive_product(target, old_run)
            except OSError as ex:
                fail(f"{key} 旧产物归档失败：{ex}；保留现场，不覆盖。")
            if not arch:
                fail(f"{key} 旧产物归档失败：{target}；保留现场，不覆盖。")
            log(f"{key} 缺少当前源计划锁绑定（旧产物生成于 shot-spec 源计划之前或锁已更新），"
                f"不登记为有效产物；旧产物已归档到 {RUNS_DIRNAME}/{old_run}/，按当前源计划重新生成")
        elif key.startswith("scene:") and raw.get("status") != "completed":
            log(f"{key} 有文件但状态为 {raw.get('status')!r}；走现有任务恢复/失败处理，不直接认定完成")
        else:
            if not protect_existing and (reason := raw_clock_issue(target, frame_budget)):
                fail(f"{key} {reason}；请核对后定向 --force-rerun")
            log(f"跳过已完成 {key}")
            LAST_RUN_SKIPPED = True
            return target
    # 引擎侧任务核对（CF 与 Tela 两个通道都实现 reclaim，契约一致）：
    #   上次提交后进程中断 → 任务还在就续等；任务没了（服务重启 / 清理）才自动重投
    #   上次等待超时 → 任务还在（甚至已跑完）就取回；已被删掉才自动重投
    reclaim = getattr(client, "reclaim", None)
    if e and reclaim and e.get("prompt_id") and not e.get("pre_submit") and not e.get("lost"):
        if e["status"] == "submitted":
            card = reclaim(e["prompt_id"])
            if card is None:
                if protect_existing:
                    fail(f"{key} 上次提交未找回，保留 submitted。核对引擎队列和归档后用 --segments {key[6:]} 定向恢复")
                log(f"{key} 上次提交的任务已不在引擎服务端（服务重启过或被清理），自动重新提交")
                state.set(key, fingerprint, "failed", lost=True, prompt_id=e["prompt_id"],
                          error="job lost on engine side")
                e = state.entry(key, fingerprint)
            elif isinstance(card, dict) and card.get("status") == "failed":
                err = card.get("error")
                err = err if isinstance(err, str) else json.dumps(err, ensure_ascii=False)
                if protect_existing:
                    fail(f"{key} 上次提交在引擎侧已失败，保留 submitted。核对失败原因后用 --segments {key[6:]} 定向恢复")
                log(f"{key} 上次提交在引擎侧已失败（{err[:160]}），状态转为 failed")
                state.set(key, fingerprint, "failed", prompt_id=e["prompt_id"],
                          error="reclaimed failed: " + err[:460])
                e = state.entry(key, fingerprint)
        elif e["status"] == "failed":
            card = reclaim(e["prompt_id"])
            if isinstance(card, dict) and card.get("status") in ("queued", "in_progress", "completed"):
                log(f"{key} 上次的任务仍在引擎服务端（{card.get('status')}）——续等取回，不重复提交")
                e = dict(e, status="submitted")
            elif card is None and any(t in str(e.get("error")) for t in
                                      ("等待 tela 超时", "等待 CF 超时")):
                log(f"{key} 上次超时的任务已不在引擎服务端，自动重新提交")
                state.set(key, fingerprint, "failed", lost=True, prompt_id=e["prompt_id"],
                          error=e.get("error"))
                e = state.entry(key, fingerprint)
    if e and e["status"] == "unknown":
        fail(f"{key} 处于 unknown（提交结果不确定，禁止盲目重投）；"
             f"请查引擎侧的任务记录（CF /history 或 tela /v1/videos）或手动确认后清理该状态")
    if e and e["status"] == "failed" and e.get("pre_submit") and not retry_failed:
        # 提交前失败（如 HTTP 400 模型未加载）：从未进 CF 队列，直接自动重试。
        log(f"{key} 上次在提交前失败（未进入 CF 队列），自动重试")
    elif e and e["status"] == "failed" and e.get("lost") and not retry_failed:
        log(f"{key} 上次的任务已不在引擎服务端，自动重新提交")
    elif e and e["status"] == "failed" and not retry_failed:
        # 传输层断连（本地等待进程被清理/网络抖动）不是确定性失败：
        # CF 侧若有该 prompt_id 的 history 则拒绝盲投；若无则允许自动重新提交。
        # 确定性失败（服务端已判失败，任务必然不在跑）：交互运行即用户重跑意图，
        # 自动重试；一键启动脚本（含 --silent/--detach）会固定注入 --retry-failed，
# 只有直接调 Runner 的静默代跑才需显式开关。
        err = str(e.get("error", ""))
        transport = any(x in err for x in ("10054", "Connection", "connection", "remote host",
                                           "远程主机", "timed out", "timeout", "Timeout"))
        if transport:
            old_pid = e.get("prompt_id")
            if old_pid and client.history(old_pid):
                fail(f"{key} 上次断线但 CF 仍有该任务（{old_pid}）——"
                     f"请等它跑完或人工确认后清理状态，避免重复提交")
            log(f"{key} 上次为传输层断连（{err[:80]}），CF 无该任务，自动重新提交")
        elif INTERACTIVE_RUN:
            # 用户亲手启动 = 明确的重跑/续跑意图，不需要再记住旗标。
            log(f"{key} 上次为确定性错误（{err[:80]}）；交互运行视为用户重跑意图，自动重试")
        else:
            fail(f"{key} 上次是确定性错误（{err[:160]}）——"
                 f"一键启动脚本会自动带 --retry-failed 重试；"
                 f"若直接调用 Runner 静默代跑，确认修复后补 --retry-failed 重跑该段")
    if e and e["status"] == "intent":
        if protect_existing:
            fail(f"{key} 上次提交未返回任务编号，先核对队列，再用 --segments {key[6:]} 定向恢复")
        # 历史遗留的 intent（无 prompt_id = 提交未成功返回）：自愈重试，
        # 不再让用户手删 .run_state.json。新代码已保证 submit 失败写 failed，
        # 所以此分支只处理旧版本留下的状态。
        log(f"{key} 上次留在 intent（无 prompt_id），判定未成功提交，自动重试")
        e = None                     # 必须先清空，再进入下面的 render + submit
    import resource_runtime

    engine_name = "tela" if isinstance(client, TelaClient) else "comfyui"
    with resource_runtime.guard_generation(engine_name, client, key) as lease:
        log(f"{key} 资源协调：backend={lease['backend']} policy={lease['policy']} "
            f"device={lease.get('device')} 等待={lease.get('waited_seconds')}s "
            f"服务归属={lease['service'].get('ownership')} 释放={lease['service'].get('release_action')}")
        client.last_resource = lease
        ev_rel = (e or {}).get("request_evidence")
        if e and e["status"] == "submitted" and e.get("prompt_id"):
            log(f"{key} 已提交，查询 /history 续等：{e['prompt_id']}")
            pid = e["prompt_id"]
            if key.startswith("scene:"):
                _task_segment(key.split(":", 1)[1], status="SUBMITTED", prompt_id=pid)
        else:
            if engine_name == "comfyui":
                if first_frame:
                    first_frame = client.upload(first_frame)
                if last_frame:
                    last_frame = client.upload(last_frame)
                if context_windows:
                    context_windows = _resolve_cf_window_render_spec(client, context_windows, key)
                if sparse_attention:
                    sparse_attention = _resolve_cf_sparse(client, sparse_attention, key)
            g = render(graph, mapping, prompt=prompt, seed=seed, seconds=seconds,
                       refs=refs, audio=audio, audio_driver=audio_driver,
                       voice_refs=voice_refs,
                       source_video=source_video, video_refs=video_refs,
                       chain_image=chain_image, first_frame=first_frame, last_frame=last_frame,
                       guide_has_audio=guide_has_audio, pins=pins, keyframe_until=keyframe_until,
                       context_windows=context_windows, sparse_attention=sparse_attention,
                       canvas=canvas, mask=mask, denoise=denoise,
                       combo_lookup=make_combo_lookup(client.object_info),
                       width=(cfg_defaults.get("width")), height=(cfg_defaults.get("height")),
                       fps=cfg_defaults.get("fps", 24),
                       **{k: cfg_defaults[k] for k in
                          ("aspect_ratio", "megapixels", "profile", "quality_profile", "align")
                          if k in cfg_defaults})
            # 提交意图与提交动作放进同一个 try：submit 失败时把 intent 收敛为
            # failed，绝不留下永久卡死的 intent（教训：HTTP 400 失败后 intent
            # 残留，禁止重投，用户只能手删 .run_state.json）。
            if addguide:
                source = (mapping.get("video_input") or {}).get("node")
                loader = g.get(str(source), {})
                if "VHS_LoadVideo" not in loader.get("class_type", ""):
                    fail(f"{key}: AddGuide 未绑定视频加载节点")
                # render() applies the ordinary guide cap. A continuation must see the real tail.
                loader["inputs"].update(frame_load_cap=0, skip_first_frames=0)
                problems = addguide_wiring_errors(g, key)
                if problems:
                    fail("；".join(problems))
            if key.startswith("scene:") and engine_name == "comfyui":
                import engine_request_evidence as ere
                problems = ere.cf_binding_errors(g, mapping, prompt, refs)
                if problems:
                    fail(f"{key}: " + "；".join(problems))
            state.set(key, fingerprint, "intent", **record)    # 先持久化提交意图
            if key.startswith("scene:"):
                _task_segment(key.split(":", 1)[1], status="RUNNING")
            try:
                pid = client.submit(g)                       # 再提交
            except Exception as ex:
                # pre_submit=True 表示从未进入 CF 队列，无重复提交风险 →
                # 下次直接自动重试，不需要用户记住 --retry-failed。
                state.set(key, fingerprint, "failed",
                          error="submit failed: " + str(ex)[:460], pre_submit=True)
                if key.startswith("scene:"):
                    _task_segment(key.split(":", 1)[1], status="FAILED",
                                  error="submit failed: " + str(ex)[:300])
                raise
            try:
                ev_rel = _capture_request_evidence(
                    client, key, run_id, prompt, refs, first_frame, last_frame, pins,
                    mapping, node_key, pid, g,
                    audio=audio, audio_driver=audio_driver,
                    audio_source=audio_source, audio_driver_source=audio_driver_source)
            except Exception as ex:
                log(f"警告：{key} 请求边界证据写入失败：{ex}")
                ev_rel = None
            state.set(key, fingerprint, "submitted", prompt_id=pid,
                      request_evidence=ev_rel, **record)  # 再写回 id
            if key.startswith("scene:"):
                _task_segment(key.split(":", 1)[1], status="SUBMITTED", prompt_id=pid)
            log(f"{key} 已提交：{pid}")
        if key.startswith("scene:") and not ev_rel:
            raise RuntimeError(f"{key} 已提交 {pid}，缺少请求证据，保留任务 ID 并阻止交付")
        try:
            outs = client.wait(pid)
            info = client.pick_output(outs, (mapping.get(node_key) or {}).get("node"), kinds=kinds)
            # Never truncate the visible product or its hard-linked run history.
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=target.parent, prefix=".download-") as staging:
                candidate = Path(staging) / target.name
                client.download(info, candidate, kind=kinds[0])
                if reason := raw_clock_issue(candidate, frame_budget):
                    raise RuntimeError(f"{key} {reason}，未替换原片")
                out_sha = sha256_file(candidate)
                os.replace(candidate, target)
            if ev_rel:
                try:
                    try:
                        import engine_request_evidence as ere
                    except ImportError:
                        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
                        import engine_request_evidence as ere
                    ere.finalize_evidence(BASE, ev_rel, output_file=target, output_sha256=out_sha)
                except Exception as ex:
                    if key.startswith("scene:"):
                        raise RuntimeError(f"{key} 请求证据收尾失败：{ex}") from ex
                    log(f"警告：{key} 请求边界证据收尾失败：{ex}")
            if key.startswith("scene:"):
                design_digest, design_error = _scene_design_binding(key)
                record["design_digest"] = design_digest
                if design_error:
                    record["design_binding_error"] = design_error
            state.set(key, fingerprint, "completed", file=str(target), prompt_id=pid,
                      request_evidence=ev_rel, output_sha256=out_sha,
                      res_sig=res_signature(), run_id=run_id, **record)
            if key.startswith("scene:"):
                _task_segment(key.split(":", 1)[1], status="COMPLETED",
                              prompt_id=pid, product=str(target))
            log(f"{key} 完成：{target}")
            return target
        except Exception as ex:
            state.set(key, fingerprint, "failed", error=str(ex)[:500], prompt_id=pid,
                      request_evidence=ev_rel,
                      **({"lost": True} if getattr(ex, "lost", False) else {}))
            if key.startswith("scene:"):
                # A wait timeout is NOT a generation failure: keep prompt_id and mark
                # UNKNOWN so status/resume can reconcile with the engine, never blind resubmit.
                err_text = str(ex)
                is_timeout = any(t in err_text.lower() for t in ("超时", "timeout", "timed out"))
                is_lost = bool(getattr(ex, "lost", False))
                _task_segment(key.split(":", 1)[1],
                              status="UNKNOWN" if is_timeout else
                                     ("INTERRUPTED" if is_lost else "FAILED"),
                              prompt_id=pid, error=err_text[:300])
            raise


cfg_defaults = {}


# ---------------------------------------------------------------- 运行层参数（R2 / R3 / R4 / R6 / R7）
# 包默认值：段范围=全部段；休息=默认关闭（every=0，只有显式 --rest-every 或 runtime.rest.every>0 才启用）；完成后关机=关。
# 优先级统一为：启动参数 > project.json 的 runtime > 包默认值。
# 运行层参数绝不并进 cfg_defaults：cfg_defaults 参与段指纹，并进去会让没跑的段全部重跑。
RUNTIME_DEFAULTS = {
    "segments": {"from": None, "to": None, "only": []},
    "rest": {"every": 0, "minutes": 10},
    "shutdown": {"enabled": False, "delay_s": 60},
}


def _runtime_int(value, label, minimum=None):
    """运行层整数参数：非数字直接报错，不静默取默认。"""
    if isinstance(value, bool):
        fail(f"{label} 必须是数字，实际 {value!r}")
    try:
        n = int(float(value))
    except (TypeError, ValueError):
        fail(f"{label} 必须是数字，实际 {value!r}")
    if minimum is not None and n < minimum:
        fail(f"{label} 不能小于 {minimum}，实际 {n}")
    return n


def resolve_runtime(cfg, args):
    """运行层参数定值。返回 (runtime, sources)；sources 逐键标注来源。

    来源取值：cli（启动参数）/ config（project.json 的 runtime）/ package_default（包默认）。
    """
    rt = cfg.get("runtime") or {}
    if not isinstance(rt, dict):
        fail("project.json 的 runtime 应为对象")
    seg_cfg = rt.get("segments") or {}
    rest_cfg = rt.get("rest") or {}
    shut_cfg = rt.get("shutdown") or {}
    for name, blob in (("segments", seg_cfg), ("rest", rest_cfg), ("shutdown", shut_cfg)):
        if not isinstance(blob, dict):
            fail(f"project.json 的 runtime.{name} 应为对象")

    sources = {}

    # --- 段范围（R2）：--segments > --from-seg/--to-seg > 配置 > 全部段 ---
    only = seg_cfg.get("only") or []
    if isinstance(only, str):
        only = [x.strip() for x in only.split(",") if x.strip()]
    seg_from, seg_to = seg_cfg.get("from"), seg_cfg.get("to")
    if args.segments:
        only = [x.strip() for x in str(args.segments).split(",") if x.strip()]
        if not only:
            fail("--segments 给了空的段列表")
        if args.from_seg or args.to_seg:
            log("警告：--segments 与 --from-seg/--to-seg 同时给出，按 --segments 执行")
        sources["segments"] = "cli"
    elif args.from_seg or args.to_seg:
        only = []
        seg_from = args.from_seg or seg_from
        seg_to = args.to_seg or seg_to
        sources["segments"] = "cli"
    elif only or seg_from or seg_to:
        sources["segments"] = "config"
    else:
        sources["segments"] = "package_default"
    if not isinstance(only, list):
        fail("runtime.segments.only 应为字符串列表")

    # --- 段间休息（R3）：包默认关闭（every=0）；只有显式 --rest-every / --rest-minutes
    #     或工程 runtime.rest.every>0 才启用 ---
    sources["rest_every"] = sources["rest_minutes"] = "package_default"
    rest_every = RUNTIME_DEFAULTS["rest"]["every"]
    rest_minutes = RUNTIME_DEFAULTS["rest"]["minutes"]
    if "every" in rest_cfg:
        rest_every = _runtime_int(rest_cfg["every"], "runtime.rest.every", 0)
        sources["rest_every"] = "config"
    if "minutes" in rest_cfg:
        rest_minutes = _runtime_int(rest_cfg["minutes"], "runtime.rest.minutes", 0)
        sources["rest_minutes"] = "config"
    if args.rest_every is not None:
        rest_every = _runtime_int(args.rest_every, "--rest-every", 0)
        sources["rest_every"] = "cli"
    if getattr(args, "no_rest", False):
        rest_every = 0
        sources["rest_every"] = "cli"
    if args.rest_minutes is not None:
        rest_minutes = _runtime_int(args.rest_minutes, "--rest-minutes", 0)
        sources["rest_minutes"] = "cli"
    if rest_every and not rest_minutes:
        fail("runtime.rest：every>0 时 minutes 必须大于 0")

    # --- 完成后关机（R4）：默认关；--silent 下只有显式开启才触发 ---
    shutdown = bool(shut_cfg.get("enabled", RUNTIME_DEFAULTS["shutdown"]["enabled"]))
    sources["shutdown"] = "config" if "enabled" in shut_cfg else "package_default"
    shutdown_delay = _runtime_int(shut_cfg.get("delay_s", RUNTIME_DEFAULTS["shutdown"]["delay_s"]),
                                  "runtime.shutdown.delay_s", 0)
    sources["shutdown_delay"] = "config" if "delay_s" in shut_cfg else "package_default"
    if args.shutdown:
        shutdown, sources["shutdown"] = True, "cli"
    elif args.no_shutdown:
        shutdown, sources["shutdown"] = False, "cli"
    if args.shutdown_delay is not None:
        shutdown_delay = _runtime_int(args.shutdown_delay, "--shutdown-delay", 0)
        sources["shutdown_delay"] = "cli"

    runtime = {
        "segments": {"from": seg_from, "to": seg_to, "only": only},
        "rest": {"every": rest_every, "minutes": rest_minutes},
        "shutdown": {"enabled": shutdown, "delay_s": shutdown_delay},
        "sources": sources,
    }
    return runtime, sources


def select_scenes(scenes, spec, strict=True):
    """按运行层段范围筛出本次提交集合。

    段范围只决定提交集合，不改变段上的提示词 / 参考图 / 音频 / 时长。
    strict=True（启动参数给的段 id）遇到不存在的段直接报错；False（配置里的）
    只丢掉不存在的并记一行——变体工程里本来就可能没有配置里的某些段。
    """
    ids = [sc.get("id") for sc in scenes]
    only = spec.get("only") or []
    if only:
        unknown = [x for x in only if x not in ids]
        if unknown:
            if strict:
                fail(f"段范围引用了不存在的段：{unknown}（工程里共 {len(ids)} 段）")
            log(f"段范围里的 {unknown} 不在本工程内（工程共 {len(ids)} 段），已忽略")
            only = [x for x in only if x in ids]
        keep = {x for x in only}
        return [sc for sc in scenes if sc["id"] in keep]
    frm, to = spec.get("from"), spec.get("to")
    if frm is None and to is None:
        return list(scenes)
    lo, hi = 0, len(scenes) - 1
    if frm is not None:
        if frm not in ids:
            if strict:
                fail(f"起始段 {frm!r} 不在工程里（现有段：{ids}）")
            log(f"起始段 {frm!r} 不在本工程内，已忽略")
            frm = None
    if to is not None:
        if to not in ids:
            if strict:
                fail(f"结束段 {to!r} 不在工程里（现有段：{ids}）")
            log(f"结束段 {to!r} 不在本工程内，已忽略")
            to = None
    if frm is None and to is None:
        return list(scenes)
    if frm is not None:
        lo = ids.index(frm)
    if to is not None:
        hi = ids.index(to)
    if lo > hi:
        fail(f"段范围为空：起始段 {frm!r} 排在结束段 {to!r} 之后")
    return scenes[lo:hi + 1]


def engine_free_memory(client, engine):
    """按引擎能力释放显存。ComfyUI 走 POST /free（unload_models + free_memory）；
    不支持该端点的引擎返回 False，调用方退化为纯等待。"""
    if engine != "comfyui":
        return False
    fn = getattr(client, "free_memory", None)
    if fn is None:
        return False
    try:
        return bool(fn())
    except Exception:
        return False


def take_rest(client, engine, minutes, rest_no, trigger_sid):
    """段间休息：先释放显存，再等待 M 分钟。只落在段与段之间，不打断已提交的任务。"""
    log(f"第 {rest_no} 次休息：段 {trigger_sid} 完成后暂停提交，释放显存并等待 {minutes:g} 分钟")
    freed = engine_free_memory(client, engine)
    log("  显存释放：" + ("已下达 free/unload 指令" if freed
                          else "该引擎没有 free/unload 端点，退化为纯等待"))
    deadline = time.time() + minutes * 60
    while True:
        left = deadline - time.time()
        if left <= 0:
            break
        time.sleep(min(60.0, left))
    log(f"  休息结束（第 {rest_no} 次，共等待 {minutes:g} 分钟）")


def schedule_shutdown(delay_s):
    """Windows 关机：shutdown /s /t <秒>。执行前留痕。非 Windows 只记日志不执行。"""
    if os.name != "nt":
        log("非 Windows 环境：已跳过自动关机")
        return False
    marker = BASE / "shutdown-requested.txt"
    try:
        marker.write_text(
            f"requested_at={time.strftime('%Y-%m-%d %H:%M:%S')}\ndelay_s={delay_s}\n",
            encoding="utf-8")
    except Exception:
        marker = None
    log(f"全部目标段成功、合并产物就绪：执行关机（{delay_s} 秒后关机"
        + (f"，留痕 {marker.name}" if marker else "") + "）")
    try:
        subprocess.run(["shutdown", "/s", "/t", str(int(delay_s))], check=False)
    except Exception as ex:
        log(f"关机命令执行失败：{ex}")
        return False
    return True


def probe_input_dir(input_dir):
    """输入目录探针：目录必须存在且可写。返回 (ok, 说明)。"""
    if input_dir is None:
        return False, "未配置 comfy_input_dir"
    d = Path(input_dir)
    if not d.is_dir():
        return False, f"输入目录不存在：{d}"
    probe = d / f".h3_input_probe.{os.getpid()}.tmp"
    try:
        probe.write_bytes(b"ok")
        probe.unlink()
    except Exception as ex:
        return False, f"输入目录不可写：{d}（{ex}）"
    return True, f"输入目录可用：{d}"


def object_info_options(info, node_class, field):
    """从 /object_info 里挖出某节点某输入字段的 options 列表；挖不到返回 None。"""
    node = (info or {}).get(node_class) or {}
    req = ((node.get("input") or {}).get("required") or {})
    spec = req.get(field)
    if isinstance(spec, list) and len(spec) > 1 and isinstance(spec[1], dict):
        opts = spec[1].get("options")
        if isinstance(opts, list):
            return [str(x) for x in opts]
    return None


def instance_input_options(client, graph, node_id, field):
    """取运行实例该节点该字段的输入列表（options）；取不到返回 None（无法确认，不误判实例不可见）。"""
    if not (node_id and field and graph):
        return None
    node = graph.get(str(node_id)) or {}
    if field not in (node.get("inputs") or {}):
        return None            # 多槽的点号路径等取不到，按「无法确认」处理
    cls = node.get("class_type")
    if not cls:
        return None
    info = client.object_info(cls)
    if not isinstance(info, dict) or cls not in info:
        return None
    return object_info_options(info, cls, field)


def dep_segment_id(ref):
    """从 video_ref 解析出依赖的段 id；只认 segments/<id>.mp4 这种段产物形态，其他返回 None。"""
    s = str(ref or "").replace("\\", "/")
    m = re.search(r"(?:^|/)segments/([A-Za-z0-9_\-]+)\.(?:mp4|mov|webm|mkv)$", s)
    return m.group(1) if m else None




def res_signature():
    """分辨率相关的配置签名（R1）：画幅 / 清晰度 / 宽高 / FPS 变了，这一段必须重跑。

    与其余参数不同：这些变了，旧产物的分辨率就和当前配置不一致，合成会得到不统一的片。
    """
    return {k: cfg_defaults.get(k)
            for k in ("aspect_ratio", "megapixels", "width", "height", "fps")}


def res_changed(entry):
    """这一段的分辨率配置是否变过（变过就必须重跑）。旧状态没有 res_sig 时按「没变」处理。"""
    old = (entry or {}).get("res_sig")
    cur = res_signature()
    return bool(old and cur and old != cur)


def backup_product(target):
    """把已有产物复制备份成 <名>.prev<后缀>，返回备份路径；没有产物返回 None。"""
    tp = Path(target)
    tp = tp if tp.is_absolute() else BASE / tp
    if not tp.is_file():
        return None
    bak = tp.with_name(tp.stem + ".prev" + tp.suffix)
    try:
        if bak.exists():
            bak = tp.with_name(f"{tp.stem}.prev-{time.time_ns()}{tp.suffix}")
        shutil.copy2(tp, bak)
    except OSError as ex:
        raise OSError(f"无法备份 {tp} -> {bak}: {ex}") from ex
    return bak


# ---------------------------------------------------------------- Run 目录
# 规格：《H3 生成工程系统改造方案》§八「历史不覆盖」——每次改配置产生独立 Run，
# 旧视频、旧日志、旧参数都留着；CF 与 Tela 的产物各归各的 Run，不互相覆盖。

RUNS_DIRNAME = "runs"
RUNTIME_REF_DIR_NAME = "runtime_refs"   # 与 build.py 的 RUNTIME_REF_DIR 一致


def compute_run_id(engine: str, cfg: dict) -> str:
    """Run 标识 = 引擎 + 工程配置指纹。

    配置指纹覆盖整个 project.json 与参数账本快照：改任何一处参数（模型 / LoRA /
    采样 / 段覆盖）指纹就变 → 新 Run；原样重跑指纹不变 → 还是同一个 Run（可续跑）。
    """
    payload = {"engine": engine, "config": config_fingerprint(cfg)}
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:8]
    return f"{engine}-{digest}"


def config_fingerprint(cfg: dict) -> str:
    """工程配置指纹：project.json 全量 + 参数账本快照（若有）。"""
    from engine_request_evidence import config_fingerprint as effective_fingerprint
    return effective_fingerprint(BASE, cfg)


def run_dir(run_id: str) -> Path:
    return BASE / RUNS_DIRNAME / str(run_id)


def _rel_to_base(path: Path) -> Path:
    try:
        return path.relative_to(BASE)
    except ValueError:
        return Path(path.name)


def archive_product(target, run_id: str):
    """将旧产物备份到**它自己那个 Run** 的目录（不删、不覆盖）。"""
    tp = Path(target)
    tp = tp if tp.is_absolute() else BASE / tp
    if not tp.is_file():
        return None
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", str(run_id)):
        raise OSError("旧产物记录的 run_id 非法")
    dst = run_dir(run_id) / _rel_to_base(tp)
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            if dst.samefile(tp):
                return dst
            dst = dst.with_name(f"{dst.stem}.{time.time_ns()}{dst.suffix}")
        shutil.copy2(tp, dst)
    except OSError as ex:
        raise OSError(f"无法归档 {tp} -> {dst}: {ex}") from ex
    return dst


def link_into_run(target, run_id: str):
    """把本次产物挂进 Run 目录：同盘硬链接优先（不占第二份空间），失败再复制。"""
    tp = Path(target)
    tp = tp if tp.is_absolute() else BASE / tp
    if not tp.is_file():
        return None
    dst = run_dir(run_id) / _rel_to_base(tp)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        return dst
    try:
        os.link(str(tp), str(dst))
    except Exception:
        try:
            shutil.copy2(str(tp), str(dst))
        except Exception:
            return None
    return dst


def apply_scene_parameters(graph: dict, params: dict, label: str) -> list[str]:
    """把段级参数覆盖（参数账本的 Job 层）写进这一段自己的工作流副本。

    映射由构建期的参数账本给出（节点号 + 字段），这里逐条核对：节点不在、字段不在
    就直接报错——参数账本说的映射必须落在真实工作流上，不能有写了不生效的隐藏参数。
    """
    changed: list[str] = []
    for pid, spec in sorted((params or {}).items()):
        if not isinstance(spec, dict):
            continue
        mapping = spec.get("mapping") or {}
        node = str(mapping.get("node") or "")
        field = mapping.get("field")
        if not node or not field:
            fail(f"视频段 {label} 的参数 {pid} 没有映射（节点号 + 字段），无法生效；"
                 f"请在构建配置里补 mapping")
        node_obj = graph.get(node)
        if node_obj is None:
            fail(f"视频段 {label} 的参数 {pid} 指向节点 {node}，但工作流里没有这个节点")
        inputs = node_obj.get("inputs")
        if not isinstance(inputs, dict):
            inputs = {}
            node_obj["inputs"] = inputs
        if field not in inputs:
            fail(f"视频段 {label} 的参数 {pid} 指向节点 {node} 的输入 {field}，"
                 f"但该节点没有这个输入")
        inputs[field] = spec.get("value")
        changed.append(f"{node}.{field}")
    return changed


def scene_param_hash(sc: dict) -> str | None:
    """段级参数的指纹：参数一变，这一段的段指纹就变（否则改了参数还沿用旧产物）。"""
    params = sc.get("parameters") or {}
    if not params:
        return None
    return hashlib.sha256(
        json.dumps(params, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:16]


def delivery_scope(cfg, scenes):
    expected = [s["id"] for s in cfg.get("scenes", [])]
    selected = [s["id"] for s in scenes]
    full = bool(expected) and expected == selected
    missing = [sid for sid in expected if sid not in selected]
    path = Path(cfg.get("merged_file") or "output/merged.mp4")
    if not full:
        token = hashlib.sha256(json.dumps(selected).encode()).hexdigest()[:16]
        path = Path("output/partial") / token / "preview.mp4"
        if (BASE / path).resolve() != BASE.resolve() / path:
            fail("局部预览路径不能重定向")
        if (BASE / path).resolve() == (BASE / (cfg.get("merged_file") or "output/merged.mp4")).resolve():
            fail("局部预览与正式成片路径冲突")
    return dict(scope="full" if full else "partial", selected=selected, missing=missing,
                expected_count=len(expected), target=path.as_posix())


def media_facts(path) -> dict | None:
    """Actual media facts for a generated or delivered file (Native Duration First)."""
    if not path or not Path(path).is_file():
        return None
    try:
        streams, _ = _merge_streams(path)
    except Exception:
        return None
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video:
        return None
    def _float(value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
    def _int(value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    return {
        "duration": _float(video.get("duration")),
        "frames": _int(video.get("nb_frames")),
        "fps": video.get("avg_frame_rate") or video.get("r_frame_rate"),
        "start_time": _float(video.get("start_time")),
        "has_audio": audio is not None,
        "audio_duration": _float(audio.get("duration")) if audio else None,
        "sha256": sha256_file(path),
    }


def build_alignment_summary(run_segments, *, job_alignment_mode, alignment_ok,
                            job_alignment_expected, alignment_problems=None,
                            alignment_skip_reason=""):
    """Summarize Job alignment facts for run.json and final gate review."""
    if not (job_alignment_expected or job_alignment_mode):
        return None
    rows = []
    for seg in run_segments:
        meta = seg.get("audio_alignment") if isinstance(seg.get("audio_alignment"), dict) else {}
        status = str(meta.get("status") or ("not_run" if not meta else "unverified"))
        rows.append({
            "job_id": seg.get("id"),
            "status": status,
            "record": meta.get("record"),
            "aligned_product": meta.get("aligned_product"),
            "matched_events": meta.get("matched_events"),
            "confidence": meta.get("confidence"),
            "speed_min": meta.get("speed_min"),
            "speed_max": meta.get("speed_max"),
            "visual_review_required": bool(meta.get("visual_review_required")),
            "reason": meta.get("reason"),
        })
    unverified = [row["job_id"] for row in rows if row["status"] != "aligned"]
    verified = bool(job_alignment_mode and alignment_ok and rows and not unverified)
    if not verified:
        if alignment_problems:
            fallback_reason = "；".join(alignment_problems[:3])
        elif not job_alignment_mode:
            fallback_reason = alignment_skip_reason or "Job 级音频校准未启用"
        elif unverified:
            fallback_reason = "；".join([
                f"{row['job_id']}:{row['status']}"
                + (f"({row['reason']})" if row.get("reason") else "")
                for row in rows if row["status"] != "aligned"][:4])
        else:
            fallback_reason = "Job 级音频校准未全部通过"
    else:
        fallback_reason = None
    for row in rows:
        row["used_for_delivery"] = bool(verified and row["status"] == "aligned")
    return {
        "mode": "job_audio_alignment",
        "status": "aligned" if verified else "fallback",
        "aligned_jobs": [row["job_id"] for row in rows if row["status"] == "aligned"],
        "unverified_jobs": unverified,
        "visual_review_jobs": [row["job_id"] for row in rows if row["visual_review_required"]],
        "fallback": None if verified else "raw_outputs",
        "fallback_used": not verified,
        "review_required": not verified,
        "reason": fallback_reason,
        "jobs": rows,
    }


def write_run_manifest(run_id: str, engine: str, cfg: dict, segments: list[dict],
                       merged: str | None = None,
                       upscale: dict | None = None,
                       subtitles: dict | None = None,
                       trim: dict | None = None,
                       audio_alignment: dict | None = None) -> Path:
    """写 Run 清单：这次跑的是什么配置、每段的指纹与产物。"""
    d = run_dir(run_id)
    d.mkdir(parents=True, exist_ok=True)
    manifest = {
        "run_id": run_id,
        "engine": engine,
        "engine_lock": cfg.get("engine_lock"),
        "tela_version": (cfg.get("engine_lock") or {}).get("engine_version")
        if isinstance(cfg.get("engine_lock"), dict) else None,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "config_sha256": config_fingerprint(cfg),
        "segments": segments,
        "delivery": delivery_scope(cfg, segments),
        "merged_file": merged,
        "upscale": upscale,
        "subtitles": subtitles,
        "trim": trim,
        "audio_alignment": audio_alignment,
        "parameter_snapshot": "parameter-snapshot.json"
        if (BASE / "parameter-snapshot.json").is_file() else None,
    }
    path = d / "run.json"
    _write_json_atomic(path, manifest)
    return path


def check_reference_resolution(cfg: dict, scenes: list, pre: list) -> None:
    """参考清单一致性：构建期已展开的 reference-resolution.json 是唯一权威。

    构建期把继承结果写进了每段的 ref_files；这里只核对顺序没被手改乱，
    不再由 Runner 二次推断参考图（不遍历 LoadImage、不抽上一段末帧）。
    旧工程没有这份文件时跳过，行为与从前一致。
    """
    rr = cfg.get("reference_resolution") or {}
    name = rr.get("file") if isinstance(rr, dict) else None
    def pending_paths(sc):
        return [str(f) for f in (sc.get("ref_files") or [])
                if str(f).replace(chr(92), "/").startswith(RUNTIME_REF_DIR_NAME + "/")]
    if not name:
        for sc in scenes:
            if pending_paths(sc):
                pre.append(f"{sc.get('id')}: runtime_refs 缺少 reference-resolution 声明")
        return
    path = Path(name) if Path(name).is_absolute() else BASE / name
    if not path.is_file():
        pre.append(f"参考清单缺失：project.json 指向 {name}，但文件不存在（重新跑 task/build.py）")
        return
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        pre.append(f"参考清单 {name} 读取失败：{e}")
        return
    if not isinstance(doc, dict) or doc.get("schema") != "reference-resolution/v1" or not isinstance(doc.get("segments"), dict):
        pre.append(f"参考清单 {name} 结构无效")
        return
    segs = doc["segments"]
    for sc in scenes:
        sid = sc.get("id")
        entries = (segs.get(sid) or {}).get("references") or []
        pending = [e for e in entries if e.get("status") == "pending"]
        if any(e.get("type") != "generated_video_frame" for e in pending):
            pre.append(f"{sid}: 未知 PENDING 参考类型")
        declared = [e.get("file") for e in pending if e.get("type") == "generated_video_frame"]
        if len(declared) != len(set(declared)) or sorted(str(f) for f in declared) != sorted(pending_paths(sc)):
            pre.append(f"{sid}: runtime_refs 占位路径与 PENDING 清单不一致")
        if cfg.get("mode")=="drama":
            for row in pending:
                if (BASE / row["file"]).exists():
                    pre.append(f"{sid}: E_DRAMA_PENDING_FILE {row['file']} 是运行时槽，不得放置占位文件；先移出工程并重新构建")
        want = [str(e.get("file")) for e in entries if e.get("file")]
        have = [str(x) for x in (sc.get("ref_files") or [])]
        idx = 0
        for f in have:
            if idx < len(want) and f == want[idx]:
                idx += 1
        if idx != len(want) or (cfg.get("mode")=="drama" and want and (have != want or sc.get("ref_assets"))):
            pre.append(f"视频段 {sid} 的 ref_files 与 {name} 的参考清单不一致："
                       f"清单 {want} / 实际 {have}——参考图由构建期决定，"
                       f"改参考请改 task/reference-map.json 后重新构建")
    # Shared action-reference fact contract: use the same validator as
    # tools/check_deliverables.py. It checks compiled <Picture N> / input_slot,
    # ref_files, soft-reference pins and real file/hash without any preview receipt.
    try:
        import drama_binding as _db
        for issue in _db.action_binding_errors(BASE, cfg):
            pre.append(f"{issue.get('code', 'E_ACTION_REF')}: {issue.get('reason', '')}")
    except Exception as exc:
        pre.append(f"E_ACTION_REF_CHECK: action reference check unavailable ({type(exc).__name__}: {exc})")


def render_timeline_grid(product: Path, target: Path, points, ff, probe):
    """One ordinary reference image from explicit source-local times.

    No recognition, pose inference, automatic time selection or frame locking.
    Source aspect ratio is preserved, each panel's longest side <= 512 px.
    """
    if (not isinstance(points, list) or not 1 <= len(points) <= 9
            or any(isinstance(v, bool) or not isinstance(v, (int, float))
                   or not math.isfinite(v) or v < 0 for v in points)
            or any(b <= a for a, b in zip(points, points[1:]))):
        raise ValueError("timeline_grid requires 1–9 strictly increasing finite seconds")
    result = subprocess.run([probe, "-v", "error", "-select_streams", "v:0",
                             "-show_entries", "stream=width,height,duration:format=duration",
                             "-of", "json", str(product)], capture_output=True, text=True)
    if result.returncode:
        raise ValueError("source video probe failed: " + result.stderr[-500:])
    doc = json.loads(result.stdout)
    stream = doc["streams"][0]
    duration = float(stream.get("duration") if stream.get("duration") not in (None, "N/A")
                     else doc["format"]["duration"])
    if not math.isfinite(duration) or any(t >= duration for t in points):
        raise ValueError(f"timeline_grid time outside actual source duration {duration:g}s")
    w, h = int(stream["width"]), int(stream["height"])
    if w <= 0 or h <= 0:
        raise ValueError("invalid source image dimensions")
    if len(points) > 1:
        scale = min(1.0, 512 / max(w, h))
        w, h = max(2, int(w * scale) // 2 * 2), max(2, int(h * scale) // 2 * 2)
    cols = min(3, math.ceil(math.sqrt(len(points))))
    rows = math.ceil(len(points) / cols)
    target.parent.mkdir(parents=True, exist_ok=True)
    def execute(args):
        proc = subprocess.run([ff, "-v", "error", "-y", *args], capture_output=True, text=True)
        if proc.returncode:
            raise ValueError("timeline_grid ffmpeg failed: " + proc.stderr[-800:])
    with tempfile.TemporaryDirectory(prefix="grid-", dir=target.parent) as folder:
        frames = []
        for i, at in enumerate(points):
            path = Path(folder) / f"{i:02d}.png"
            execute(["-ss", str(at), "-i", str(product), "-map", "0:v:0",
                     "-frames:v", "1",
                     *(["-vf", f"scale={w}:{h},setsar=1"] if len(points) > 1 else []),
                     "-threads", "1", "-update", "1", str(path)])
            if not path.is_file() or path.stat().st_size == 0:
                raise ValueError(f"timeline_grid source frame unavailable at {at:g}s")
            frames.append(path)
        if len(frames) == 1:
            shutil.copyfile(frames[0], target)
        else:
            args = []
            for path in frames:
                args += ["-i", str(path)]
            labels = "".join(f"[{i}:v]" for i in range(len(frames)))
            layout = "|".join(f"{(i % cols) * w}_{(i // cols) * h}" for i in range(len(frames)))
            # Pad the final row, not repeat frames to fill a 3x3 quota.
            graph = (f"{labels}xstack=inputs={len(frames)}:layout={layout}:fill=black,"
                     f"pad={cols*w}:{rows*h}:0:0:black")
            execute(args + ["-filter_complex_threads", "1", "-filter_complex", graph,
                            "-frames:v", "1", "-threads", "1", "-update", "1", str(target)])
    if not target.is_file() or target.stat().st_size == 0:
        raise ValueError("timeline_grid output missing")
    return target


def confirmation_plan_snapshot(mode):
    """Load only the active drama route, once; retain exact source bytes."""
    if mode != "drama":
        return None, None, {}
    path = BASE / "task/drama/drama-plan.json"
    if not path.is_file():
        return path, None, {}
    raw = path.read_bytes()
    plan = json.loads(raw.decode("utf-8-sig"))
    required = {}
    for scene in plan.get("scenes", []):
        jobs = scene.get("jobs", [])
        for idx, job in enumerate(jobs):
            if (job.get("continuity_anchor") or {}).get("require_user_source_confirmation") is True:
                required[str(job["job_id"])] = jobs[idx - 1].get("job_id") if idx else None
    return path, hashlib.sha256(raw).hexdigest(), required


def check_execution_snapshot(path, digest):
    if path is None:
        return
    actual = sha256_file(path) if path.is_file() else None
    if actual != digest:
        fail(f"运行期间设计或参考清单发生变化：{path}；请停止并重新构建")


def check_user_source_confirmation(sc, rr_doc, state, rr_path, rr_digest, plan_snapshot):
    """Opt-in user approval, independent of AI/image review and ordinary refs."""
    sid = str(sc["id"])
    req = ((rr_doc or {}).get("segments", {}).get(sid) or {}).get("continuity") or {}
    compiled = req.get("user_source_confirmation_required") is True
    plan_path, plan_digest, required = plan_snapshot
    check_execution_snapshot(plan_path, plan_digest)
    check_execution_snapshot(rr_path, rr_digest)
    planned = sid in required
    source = required.get(sid)
    if not planned and not compiled:
        return
    if not planned or not compiled or not source or source != req.get("source_job") or not rr_path or not plan_digest:
        fail(f"{sid}: 用户源视频确认声明与构建清单不一致，请重新构建")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", sid):
        fail("invalid confirmation target Job ID")
    item = state.data.get("scene:" + str(source)) or {}
    product = BASE / str(item.get("file") or "")
    if item.get("status") != "completed" or not product.is_file():
        fail(f"{sid}: 用户确认所需源段 {source} 尚未生成")
    receipt_path = BASE / "review/seams" / f"{sid}.json"
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        confirmation = receipt.get("user_source_confirmation") or {}
        expected = {"schema": "film-seam/v1", "source_job": source, "target_job": sid,
                    "source_sha256": sha256_file(product), "plan_sha256": plan_digest,
                    "reference_resolution_sha256": rr_digest}
        valid = (all(receipt.get(k) == v for k, v in expected.items())
                 and confirmation.get("status") == "confirmed"
                 and confirmation.get("source_sha256") == expected["source_sha256"]
                 and bool(str(confirmation.get("reason") or "").strip()))
    except (OSError, ValueError, TypeError, AttributeError):
        valid = False
    if not valid:
        fail(f"{sid}: 等待用户明确确认源段 {source}（缺少或已过期的确认回执）。"
             f"请用 film-review seam --project <项目> --job {sid} 准备证据；"
             "用户查看实际源视频后，以 --confirm-source <源SHA256> --reason <用户确认依据> 记录，再续跑。"
             "AI 不得代签；普通段无此要求。")


def runtime_slot_mapping(mapping, sc, uploaded):
    """Translate exact runtime placeholder names after capture and upload, per job."""
    slots = mapping.get("image_input_slots")
    if not slots:
        return mapping
    resolver = _asset_resolver_mod()
    if resolver is None:
        fail("运行时截图缺少共享资产解析器")

    def key(path):
        return resolver.path_key(Path(str(path).replace(chr(92), "/")).name)

    aliases = {}
    offset = len(sc.get("ref_assets") or [])
    for i, ref in enumerate(sc.get("ref_files") or []):
        if str(ref).replace(chr(92), "/").startswith(RUNTIME_REF_DIR_NAME + "/"):
            if key(ref) in aliases:
                fail(f"运行时截图占位文件名重复: {ref}")
            aliases[key(ref)] = Path(str(uploaded[offset + i]).replace(chr(92), "/")).name
    if not aliases:
        return mapping
    bound = []
    for slot in slots:
        if isinstance(slot, dict) and not slot.get("asset_id"):
            name = aliases.get(key(str(slot.get("match") or "").strip()))
            if name:
                slot = {**slot, "match": name}
        bound.append(slot)
    return {**mapping, "image_input_slots": bound}


def resolve_runtime_refs(sc: dict, rr_doc: dict | None, state: "State",
                         run_id: str, deps: dict | None = None) -> list[str]:
    """把构建期预留的运行时参考帧占位项物化成真实图片路径。

    只按 reference-resolution.json 的显式声明执行，Runner 不推断该截哪一帧：
      - 源 Job 必须已完成且有产物；文件名带源产物 sha256 前缀 → 源一重跑旧图自动过期；
      - capture.mode=start / end / seconds / timeline_grid 决定 ffmpeg 取帧/拼图方式；
      - 截图落到当前 Run 的 runtime_refs/，校验非空且 FFmpeg 可解码；
      - 可选来源缺失也不静默压缩 Picture/pins 槽序；先修订参考计划。

    返回本段最终可用的参考图路径列表（占位路径被替换为截图路径）。
    ``deps`` 若给出，则记下 {源 Job: 源产物 sha256}：这段是用哪一版上游做出来的。
    """
    sid = str(sc.get("id"))
    ref_files = [str(p) for p in (sc.get("ref_files") or [])]
    placeholders = [f for f in ref_files if f.replace(chr(92), "/").startswith(RUNTIME_REF_DIR_NAME + "/")]
    if not rr_doc:
        if placeholders:
            fail(f"{sid}: runtime_refs 缺少有效参考清单")
        return ref_files
    entries = ((rr_doc.get("segments") or {}).get(sid) or {}).get("references") or []
    pending = [e for e in entries
               if e.get("status") == "pending"
               and e.get("type") in ("generated_video_frame",)]
    if sorted(placeholders) != sorted(str(e.get("file")) for e in pending):
        fail(f"{sid}: runtime_refs 占位路径与 PENDING 声明不一致")
    if not pending:
        return ref_files
    grids = [e for e in pending if (e.get("capture") or {}).get("mode") == "timeline_grid"]
    if len(grids) > 1:
        fail(f"{sid}: 每个目标段最多一张时间轴参考拼图")
    count = 0
    for e in pending:
        cap = e.get("capture") or {}
        if cap.get("mode") == "timeline_grid":
            points = cap.get("points")
            if (not isinstance(points, list) or not 1 <= len(points) <= 9
                    or any(isinstance(t, bool) or not isinstance(t, (int, float))
                           or not math.isfinite(t) or t < 0 for t in points)
                    or any(b <= a for a, b in zip(points, points[1:]))):
                fail(f"{sid}: 无效 timeline_grid 时间点")
            count += len(points)
        else:
            count += 1
    if count > 9:
        fail(f"{sid}: 运行时截图总数超过9")
    ordered = list(sc.get("ref_assets") or []) + ref_files
    pin_values = str(sc.get("pins") or "").split(",")
    declared_files = [e.get("file") for e in pending]
    if len(set(declared_files)) != len(declared_files):
        fail(f"{sid}: 运行时参考声明重复")
    for e in pending:
        path = e.get("file")
        if not isinstance(path, str) or ref_files.count(path) != 1:
            fail(f"{sid}: 运行时参考必须唯一绑定实际图片输入槽")
        native = e.get("pin_start") is True
        if native and ((e.get("capture") or {}).get("mode") != "end"
                       or e.get("required") is not True or e.get("inherit_camera") is not True):
            fail(f"{sid}: native pin_start 声明不完整")
        if path in (sc.get("first_frame"), sc.get("last_frame")):
            fail(f"{sid}: runtime_refs 不得直接绑定独立首尾帧槽")
        if sc.get("pins"):
            if len(pin_values) != len(ordered):
                fail(f"{sid}: pins 与图片槽数不一致")
            value = pin_values[ordered.index(path)].strip().lower()
            if not native and value != "none":
                fail(f"{sid}: 普通运行时参考不得绑定原生 pins")
            if native and value != "0":
                fail(f"{sid}: native pin_start 必须绑定第0帧")
        elif native:
            fail(f"{sid}: native pin_start 缺少实际 pins 绑定")

    ff = shutil.which("ffmpeg")
    probe = shutil.which("ffprobe")

    def _probe_ok(path: Path) -> bool:
        if not ff or not path.is_file() or path.stat().st_size == 0:
            return False
        result = subprocess.run([ff, "-v", "error", "-xerror", "-i", str(path),
                                 "-map", "0:v:0", "-frames:v", "1", "-f", "null", "-"],
                                capture_output=True, text=True)
        return result.returncode == 0

    out = []
    for ref in ref_files:
        match = next((e for e in pending if e.get("file") == ref), None)
        if match is None:
            out.append(ref)
            continue
        src_job = str(match.get("source_job") or "")
        required = bool(match.get("required", True))
        # run_one stores videos under scene:<id>, not bare segment IDs.
        record = state.data.get("scene:" + src_job)
        if not isinstance(record, dict) or record.get("status") != "completed":
            record = None
        product = Path(record["file"]) if record and record.get("file") else None
        if product is None or not product.is_absolute():
            product = (BASE / product) if product else None
        if not product or not product.is_file():
            msg = (f"运行时参考帧 {sid}/{match.get('asset_id')} 依赖源 Job {src_job}，"
                   f"但源段尚未产出可用视频（state 无 completed 产物）")
            if required:
                fail(msg + "——先跑完源段；未声明运行时参考帧的段不受影响")
            fail(msg + "；可选帧缺失也不能静默压缩 Picture/pins 槽序，请调整参考计划并重新构建")
        if not ff or not probe:
            fail("运行时参考帧需要 ffmpeg 和 ffprobe；不能未经解码核验宣称截图有效")
        # 源产物哈希入文件名：源段重跑 → 哈希变 → 旧截图不再命中，自动重新截取。
        try:
            src_hash = sha256_file(product)
        except OSError as e:
            fail(f"运行时参考帧无法读取源产物哈希：{product}：{e}")
        if record.get("output_sha256") and src_hash != record["output_sha256"]:
            fail(f"运行时参考帧 {sid} ← {src_job}：源视频与完成记录 output_sha256 不符，"
                 "请先恢复对应版本或重新生成源段")
        if deps is not None:
            deps[src_job] = src_hash
        cap = match.get("capture") or {}
        mode = str(cap.get("mode") or "end")
        if mode not in ("start", "end", "seconds", "timeline_grid"):
            fail(f"未知运行时截图模式 {mode}")
        if mode == "timeline_grid" and (match.get("pin_start") or match.get("inherit_camera")):
            fail("时间轴拼图只能绑定普通软参考，不允许钉帧或继承机位")
        cap_dir = run_dir(run_id) / RUNTIME_REF_DIR_NAME
        # A slot, exact timestamp and source bytes form the cache identity.
        capture_key = json.dumps({"capture_version": 2, "capture": cap, "slot": match.get("asset_id"),
                                  "source_sha256": src_hash}, sort_keys=True, ensure_ascii=False)
        cache_key = __import__("hashlib").sha256(capture_key.encode("utf-8")).hexdigest()
        dst = cap_dir / f"{sid}_{src_job}_{mode}_{cache_key}.png"
        if not dst.is_file() or not _probe_ok(dst):
            cap_dir.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(f".{dst.stem}.{os.getpid()}.tmp.png")
            tmp.unlink(missing_ok=True)
            if mode == "timeline_grid":
                try:
                    render_timeline_grid(product, tmp, cap.get("points"), ff, probe)
                except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
                    tmp.unlink(missing_ok=True)
                    fail(f"时间轴参考拼图失败 {sid} ← {src_job}: {exc}")
                cmd = None
            elif mode == "start":
                cmd = [ff, "-v", "error", "-y", "-i", str(product),
                       "-frames:v", "1", "-update", "1", str(tmp)]
            elif mode == "seconds":
                at = cap.get("seconds")
                cmd = [ff, "-v", "error", "-y", "-ss", f"{at:g}", "-i", str(product),
                       "-frames:v", "1", "-update", "1", str(tmp)]
            else:  # end：只解码最后一秒，-update 1 让每帧覆盖同一文件，落盘即末帧
                cmd = [ff, "-v", "error", "-y", "-sseof", "-1", "-i", str(product),
                       "-update", "1", str(tmp)]
            r = subprocess.run(cmd, capture_output=True, text=True) if cmd else None
            if (r and r.returncode != 0) or not _probe_ok(tmp):
                fail(f"运行时参考帧截图失败（{sid} ← {src_job}, mode={mode}）："
                     f"{((r.stderr or '') if r else '')[-600:]}")
            os.replace(tmp, dst)
        if not _probe_ok(dst):
            fail(f"运行时参考帧截图无效（FFmpeg 解码失败）：{dst}")
        log(f"运行时参考帧 {sid} ← {src_job}（{mode}）：{dst.name} "
            f"（源哈希 {src_hash}，注入 {match.get('input_slot') or match.get('picture_label')}）")
        out.append(str(dst))
    return out


def check_slots(sid, mapping, *, has_refs, has_audio, has_video,
                has_audio_driver=False,
                label="视频段", map_name="video_map"):
    """提交前的输入槽位完整性校验（R5）：映射了槽位却拿不到值 = 空槽，硬失败并点名槽位。

    只对 ComfyUI 路线生效：ComfyUI 的 LoadImage / LoadAudio / VHS_LoadVideo 槽位里放的是
    文件名，留空等于沿用 API 文件里的旧文件（拿错参考图 / 拿错音频）。
    Tela 模板的同名槽缺省就是空串（= 本段不提供），留空无害，不拦。

    多槽映射（placeholder_field）允许本段没有素材：渲染时空槽会被摘掉，不留悬空输入。
    """
    for slot, value, what in (("image_input", has_refs, "参考图"),
                              ("audio_input", has_audio, "音频"),
                              ("audio_driver_input", has_audio_driver, "独立驱动音频"),
                              ("video_input", has_video, "参考/引导视频")):
        spec = mapping.get(slot)
        if not (isinstance(spec, dict) and spec.get("node")):
            continue
        if value:
            continue
        if spec.get("placeholder_field"):
            continue          # 多槽设计：空槽在渲染时会被摘掉
        fail(f"{label} {sid} 的 {map_name} 映射了 {slot}（{what}槽），但本段没有对应的{what}——"
             f"槽位会是空的，提交出去的工作流会沿用工作流里的旧值。"
             f"请给本段补上{what}，或从 {map_name} 里去掉 {slot} 映射")


def _engine_permit_gate(engine: str, project: Path, *, skillpack_root: Path | None = None) -> None:
    """Runner 自己也要认引擎策略：工程目录里的 run_all.py 可以直接被执行，
    不能只靠上层 CLI 拦。缺失策略 = 历史工程放行；有策略但门禁不可用 = 拒绝，
    绝不在「读不懂策略」的情况下继续跑生成。
    """
    if not (project / "engine-policy.json").is_file():
        return
    import importlib.util as _ilu
    gate_file = (skillpack_root or SKILLPACK_ROOT) / "tools" / "engine_retire_gate.py"
    if not gate_file.is_file():
        fail("工程声明了 engine-policy.json，但找不到 tools/engine_retire_gate.py，"
             "无法确认执行许可")
    spec = _ilu.spec_from_file_location("_h3av_engine_retire_gate", gate_file)
    mod = _ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    permit = mod.enforce(project, engine=engine)
    if not permit.get("allowed"):
        fail(f"{permit.get('code')}（引擎 {engine} / 阶段 {permit.get('stage')}）："
             f"{permit.get('reason')}\n  → {permit.get('action') or '见 core/quality/engine-retirement.md'}")


def validate_engine_lock(cfg: dict, requested: str = "") -> tuple[str, list[str]]:
    """Runtime view must carry a current confirmed lock, never a legacy bypass."""
    if not isinstance(cfg, dict):
        fail("project.json 不是对象")
    pe = str(cfg.get("engine") or "").strip().lower()
    if pe not in ENGINES:
        fail("project.json.engine 必须明确为 comfyui / tela")
    req = str(requested or "").strip().lower()
    if req and req != pe:
        fail(f"--engine={req} 与 project.json.engine={pe} 不一致；不得中途切换引擎")
    lock = cfg.get("engine_lock")
    if not isinstance(lock, dict) or lock.get("engine") != pe:
        fail("运行配置缺少与实际引擎一致的 engine_lock")
    if (lock.get("schema") != "engine-lock/v2" or lock.get("policy_version") != "engine-lock-policy/v2"
            or lock.get("status") not in ("CONFIRMED", "READY")
            or lock.get("locked") is not True or lock.get("protected") is not True
            or lock.get("authority") not in ("USER_EXPLICIT", "CAPABILITY_ROUTE")):
        fail("当前引擎锁未确认；先用 project engine confirm 确认原引擎并重新构建")
    return pe, []


def _load_tela_upscale():
    """官方超分模块与 Runner 同属 Skillpack tools。"""
    tools_dir = str(SKILLPACK_ROOT / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    try:
        import tela_upscale  # type: ignore
    except Exception as exc:  # noqa: BLE001
        fail(f"找不到官方超分执行层 tools/tela_upscale.py：{exc}")
    return tela_upscale


def resolve_upscale_settings(args, policy: dict) -> dict | None:
    """优先级：CLI --upscale > execution-policy.json.upscale > 默认关闭。"""
    base = dict((policy or {}).get("upscale") or {})
    enabled = bool(base.get("enabled", False))
    route = str(base.get("route") or "relayvsr").strip().lower()
    scale = float(base.get("scale") or 2.0)
    if getattr(args, "upscale", None) is not None:
        if args.upscale == "off":
            enabled = False
        else:
            enabled = True
            route = str(args.upscale)
    if getattr(args, "upscale_scale", None) is not None:
        scale = float(args.upscale_scale)
    if not enabled:
        return None
    if route not in ("relayvsr", "seedvr2", "seedvr2-7b"):
        fail(f"未知官方超分路线 {route!r}；只认 relayvsr / seedvr2 / seedvr2-7b")
    if scale < 1.0 or scale > 4.0:
        fail(f"--upscale-scale 必须在 1.0–4.0，实际 {scale:g}")
    return {"enabled": True, "route": route, "scale": scale}


def _upscale_output_path(merged: Path, route: str, scale: float) -> Path:
    stem = f"{merged.stem}_{route}_x{scale:g}"
    out = merged.with_name(stem + merged.suffix)
    n = 2
    while out.exists():
        out = merged.with_name(f"{stem}_{n}{merged.suffix}")
        n += 1
    return out


def run_upscale_stage(merged: Path, settings: dict, policy: dict, client) -> dict:
    """合并后用 Tela 官方 --upscaler 出片；任何失败都中止，不静默退回本地工具。"""
    mod = _load_tela_upscale()
    tela_bin = (getattr(client, "tela_bin", "") or policy.get("tela_bin")
                or os.environ.get("TELA_BIN") or shutil.which("tela") or "")
    models_dir = (policy.get("tela_models") or getattr(client, "tela_models", "")
                  or os.environ.get("TELA_MODELS") or None)
    out = _upscale_output_path(merged, settings["route"], settings["scale"])
    log(f"官方超分：{settings['route']} x{settings['scale']:g} -> {out}")
    try:
        rep = mod.run_upscale(
            merged, out, route=settings["route"], scale=settings["scale"],
            tela_bin=tela_bin, execute=True, models_dir=models_dir,
        )
    except mod.UpscaleError as exc:
        fail(f"官方超分失败：{exc}")
    log(f"官方超分完成：{out}（{rep.get('bytes', 0)} bytes，"
        f"Tela {rep.get('tela_version')}）")
    return rep


def write_last_run(cfg: dict, defaults: dict, size, engine: str,
                   runtime: dict, sources: dict, plan: dict | None = None) -> None:
    """把本次真实生效的运行参数落到 task/last-run.json。

    CLI 覆盖（--aspect-ratio / --megapixels）只改了内存 cfg，过去不落盘，
    于是 project.json 仍写 1.0MP、成片却是 0.8MP。这里记录 effective output，
    project show / 审片都读同一份，不再让声明值和实际值各说各话。
    """
    out = {k: defaults.get(k) for k in
           ("aspect_ratio", "megapixels", "width", "height", "fps", "align",
            "profile", "quality_profile") if defaults.get(k) is not None}
    if size:
        out["width"], out["height"] = size
    out["sources"] = dict((cfg.get("output") or {}).get("sources") or {})
    doc = {
        "schema": "last-run/v1",
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "engine": engine,
        "output": out,
        "runtime": {"selected": runtime, "sources": sources},
    }
    if plan is not None:
        doc["execution"] = plan
        doc["delivery"] = dict(delivery_scope(cfg, plan["jobs"]), status="pending")
    task = BASE / "task"
    task.mkdir(parents=True, exist_ok=True)
    _write_json_atomic(task / "last-run.json", doc, default=str)


def verify_skill_preflight():
    managed = ("project.manifest.json", "task/reading-receipt.json", "task/capability-requests.json")
    if not any((BASE / name).is_file() for name in managed):
        return
    root = SKILLPACK_ROOT
    os.environ["H3_SKILLPACK_ROOT"] = str(root)
    tools_dir = str(root / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    try:
        import runtime_paths
    except ImportError:
        runtime_paths = None
    entry = root / "scripts/h3av.py"
    # Direct Runner invocations share the authorized preparation path; --check is read-only.
    flag = "--preflight-only" if "--check" in sys.argv else "--prepare-only"
    command = [sys.executable, "-I", "-X", "utf8", str(entry), "run", "--project", str(BASE),
               flag, "--", *sys.argv[1:]]
    if runtime_paths is not None:
        timeout = runtime_paths.preflight_timeout()
    else:
        try:
            timeout = float(os.environ.get("H3AV_PREFLIGHT_TIMEOUT_S", "1800") or 0)
        except (TypeError, ValueError):
            timeout = 1800.0
        if not (timeout > 0 and timeout < float("inf")):
            timeout = 1800.0
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True
    gate = subprocess.Popen(command, cwd=BASE, **kwargs)
    try:
        if runtime_paths is not None:
            returncode = runtime_paths.wait_process_tree(gate, timeout)
        else:
            returncode = gate.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        if runtime_paths is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(gate.pid), "/T", "/F"], capture_output=True)
            else:
                import signal
                try:
                    os.killpg(gate.pid, signal.SIGKILL)
                except OSError:
                    gate.kill()
            gate.wait()
        fail("Skill 执行条件预检超时；已终止预检子进程树")
    if returncode:
        fail("Skill 执行条件未通过，按上方提示修复后重试")


def _test_mp_label() -> str:
    """测试模式清晰度文案从统一策略常量读取，不在 CLI 文案里复制数值。"""
    tools_dir = str(Path(__file__).resolve().parents[1] / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import resolution_policy
    return f"{resolution_policy.TEST_MEGAPIXELS:g}MP"


def runner_parser():
    ap = argparse.ArgumentParser(
        description="H3 AutoVideo 单文件 Runner（舞蹈/短剧统一）",
        allow_abbrev=False,
    )
    ap.add_argument("--check", action="store_true")
    # Internal entry ownership marker: only h3av's control-layer preflight
    # passes this after it has already invoked this Runner for --check.
    ap.add_argument("--_h3av-preflighted", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--only-assets", action="store_true")
    ap.add_argument("--only-videos", action="store_true")
    ap.add_argument("--base-url")
    ap.add_argument("--engine", choices=ENGINES,
                    help="兼容参数：只允许与 project.json.engine 相同；不再覆盖引擎")
    ap.add_argument("--no-interactive", action="store_true")
    ap.add_argument("--silent", action="store_true",
                    help="静默模式（等价 --no-interactive）：服务发现失败不询问；供 AI 直接启动")
    ap.add_argument("--retry-failed", action="store_true",
                    help="显式允许重投上次 failed 的段（一键启动脚本每次都会自动注入；"
                         "直接调用 Runner 的静默代跑才需手动指定）")
    ap.add_argument("--project-root", default=os.environ.get("H3AV_PROJECT_ROOT") or str(BASE),
                    help="目标工程根目录（共享 Runner 直接读取显式工程根）")
    ap.add_argument("--config", default="project.json")
    # 运行层参数（段范围 / 休息 / 关机 / 画幅 / 清晰度）：启动参数 > project.json 的 runtime > 包默认
    ap.add_argument("--from-seg", metavar="ID",
                    help="起始段 id（含）；与 --to-seg 一起用表示段范围")
    ap.add_argument("--to-seg", metavar="ID",
                    help="结束段 id（含）")
    ap.add_argument("--segments", "--only", dest="segments", metavar="ID[,ID...]",
                    help="只跑这几段（逗号分隔）；优先于 --from-seg/--to-seg。"
                         "--only 为旧启动器的兼容别名，新脚本请用 --segments")
    ap.add_argument("--force-rerun", action="store_true",
                    help="强制重跑选中的段：先备份，下载并核验后再替换")
    ap.add_argument("--rest-every", type=int, metavar="N",
                    help="每 N 段休息一次并释放显存（缺省 0=关闭；设 3 则第 1 次休息在 S03 完成后）")
    ap.add_argument("--rest-minutes", type=int, metavar="M",
                    help="每次休息等待分钟数（缺省 10）")
    ap.add_argument("--no-rest", action="store_true",
                    help="本次运行跳过全部段间休息（覆盖工程 runtime.rest 与 --rest-every）")
    ap.add_argument("--shutdown", action="store_true",
                    help="全部目标段成功且合并产物就绪后关机（缺省关）")
    ap.add_argument("--no-shutdown", action="store_true",
                    help="完成后不关机（覆盖配置里的开启）")
    ap.add_argument("--shutdown-delay", type=int, metavar="SEC",
                    help="关机前延时多少秒（缺省 60）")
    ap.add_argument("--aspect-ratio", metavar="RATIO",
                    help="覆盖画幅（如 9:16）；改动会改变段指纹并触发重跑")
    ap.add_argument("--megapixels", metavar="MP",
                    help="本次运行全局固定清晰度（MP 数值如 1.0；auto=强制智能清晰度）。"
                         "缺省=智能清晰度/工程设置；改动会改变段指纹并触发重跑")
    ap.add_argument("--segment-mp", action="append", metavar="SEG=MP",
                    help="本次运行单段清晰度覆盖，可重复或逗号分隔（如 --segment-mp S03=1.5 --segment-mp S08=0.8）；"
                         "优先级高于 --megapixels 与工程单段设置")
    ap.add_argument("--test-mode", action="store_true",
                    help=f"低成本生成测试：全部任务固定 {_test_mp_label()}（覆盖所有清晰度设置；不改变时长/FPS/提示词/采样），"
                         "固定值不自动降档")
    ap.add_argument("--upscale", choices=("off", "relayvsr", "seedvr2", "seedvr2-7b"),
                    default=None,
                    help="合并后用 Tela 官方 --upscaler 出片；缺省跟随 execution-policy，默认关闭")
    ap.add_argument("--upscale-scale", type=float, metavar="N",
                    help="官方超分倍率（1.0–4.0，默认 2.0）")
    return ap


def resolve_execution_plan(cfg, policy, args):
    """Resolve the same per-launch choices for inspection and execution, without starting services."""
    if args.only_assets and args.only_videos:
        fail("--only-assets 与 --only-videos 互斥")
    if args.engine and args.engine != cfg.get("engine"):
        fail(f"--engine={args.engine} 与 project.json.engine={cfg.get('engine')} 不一致。项目锁定后不得运行时切换引擎，请新建项目。")
    output = dict(cfg.get("output") or {})
    sources = dict(output.get("sources") or {})
    if args.aspect_ratio is not None:
        output["aspect_ratio"] = args.aspect_ratio
        sources["aspect_ratio"] = "cli"
    mp_override = None
    if args.megapixels is not None:
        raw_mp = str(args.megapixels).strip()
        if raw_mp.lower() == "auto":
            output["megapixels"] = "auto"
            sources["megapixels"] = "cli"
            mp_override = "auto"
        else:
            try:
                mp_override = float(raw_mp)
            except (TypeError, ValueError):
                fail("--megapixels 只接受大于零的有限数值或 auto")
            if not math.isfinite(mp_override) or mp_override <= 0:
                fail("--megapixels 必须是大于零的有限数值")
            output["megapixels"] = mp_override
            sources["megapixels"] = "cli"
    # 单段清晰度覆盖：与统一解析器同一套语法；未知段 id 直接报错（不静默忽略）
    try:
        import resolution_policy as rp
        segment_megapixels = rp.parse_segment_mp_specs(getattr(args, "segment_mp", None))
    except Exception as exc:
        fail(f"--segment-mp 非法：{exc}")
    known_ids = {str(s.get("id")) for s in (cfg.get("scenes") or []) if isinstance(s, dict)}
    unknown = sorted(set(segment_megapixels) - known_ids)
    if unknown:
        fail(f"--segment-mp 引用了不存在的段：{unknown}（现有段：{sorted(known_ids)}）")
    resolution_options = {
        "test_mode": bool(getattr(args, "test_mode", False)),
        "megapixels": mp_override,
        "segment_megapixels": segment_megapixels,
    }
    defaults = dict(cfg.get("defaults") or {})
    settings = {}
    for key in ("aspect_ratio", "megapixels", "width", "height", "fps", "align",
                "profile", "quality_profile"):
        if output.get(key) is not None:
            defaults[key] = output[key]
            source = sources.get(key) or "output"
        else:
            source = "defaults"
        if defaults.get(key) is not None:
            settings[key] = {"value": defaults[key], "source": source}

    runtime, rt_sources = resolve_runtime(cfg, args)
    scenes = select_scenes(cfg.get("scenes") or [], runtime["segments"],
                           strict=rt_sources["segments"] == "cli")
    upscale = resolve_upscale_settings(args, policy)
    if upscale and cfg.get("engine") != "tela":
        fail("官方超分只支持 Tela；当前工程引擎是 "
             f"{cfg.get('engine')}。改用 Tela 工程，或加 --upscale off 关闭超分")
    return {
        "config": args.config, "engine": cfg.get("engine"), "settings": settings,
        "runtime": runtime, "runtime_sources": rt_sources, "upscale": upscale,
        "resolution": resolution_options,
        "scope": "assets" if args.only_assets else "videos" if args.only_videos else "all",
        "jobs": [{"id": sc.get("id"), "seconds": sc.get("seconds"),
                  "workflow": sc.get("video_workflow") or cfg.get("video_workflow"),
                  "strategy": sc.get("generation_strategy") or sc.get("render_strategy"),
                  "parameters": sc.get("parameters") or {}} for sc in scenes],
    }


def main():
    global cfg_defaults
    _task_update(phase="preflight")
    args = runner_parser().parse_args()
    cfg = load_json(args.config)
    # execution-policy 是运行期事实（Tela 通道、窗口参数、ComfyUI 输入目录），
    # 预检和正式生成都必须读同一份；必须在任何 preflight 分支之前加载。
    policy = {}
    if POLICY_FILE.is_file():
        try:
            policy = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
        except Exception:
            policy = {}
    plan = resolve_execution_plan(cfg, policy, args)
    upscale_settings = plan["upscale"]
    if (plan.get("resolution") or {}).get("test_mode") and upscale_settings:
        log(f"测试模式（统一 {_test_mp_label()}）：跳过高成本超分辨率处理")
        upscale_settings = None
    if upscale_settings:
        log(f"官方超分已开启：{upscale_settings['route']} x{upscale_settings['scale']:g}")
    if args.aspect_ratio or args.megapixels is not None:
        output = dict(cfg.get("output") or {})
        sources = dict(output.get("sources") or {})
        for key, setting in plan["settings"].items():
            if setting["source"] == "cli":
                output[key] = setting["value"]
                sources[key] = "cli"
        cfg["output"] = {**output, "sources": sources}
        log(f"启动参数覆盖输出配置：画幅={output.get('aspect_ratio')} / MP={output.get('megapixels')}")
    engine, _ = validate_engine_lock(cfg, args.engine)
    # All current video runs need scope, stage sources and actual execution evidence,
    # including direct invocation of the project-local Runner.
    try:
        repo = SKILLPACK_ROOT
        tools_dir = str(repo / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        _engine_permit_gate(engine, BASE, skillpack_root=repo)
        import reading_receipt as reading
        import capability_decision as cd
        reading.require_scope(BASE, "generate")
        route = detect_mode(cfg)
        global _GEN_INTENT_PROVENANCE
        try:
            import director_intent as di
            res = di.resolve_for_project(BASE, route)
            _GEN_INTENT_PROVENANCE = {
                "schema": "generation-intent-provenance/v1",
                "route": route,
                "declared": bool(res.get("declared")),
                "master_path": res.get("master_path"),
                "intent_sha256": res.get("intent_sha256"),
                "intent_dependency_sha256": res.get("intent_dependency_sha256"),
                "source": res.get("source"),
                "strategy": res.get("strategy"),
            }
        except Exception as exc:
            _GEN_INTENT_PROVENANCE = {
                "schema": "generation-intent-provenance/v1",
                "route": route, "state": "UNRESOLVED", "error": str(exc),
            }
        platform = reading.locked_platform(BASE)
        if platform["engine"] != engine:
            raise ValueError("current project engine lock is unconfirmed or inconsistent: " +
                             "; ".join(platform["reasons"]))
        issues = list(cd.verify_receipt(BASE, args.config))
        import check_deliverables as review_gate
        issues.extend(f"{row['code']}: {row['reason']}" for row in review_gate.review_execution_errors(BASE, route))
        import entry_preparation as ep
        issues.extend(ep.binding_errors(BASE, route, cfg, allow_subset=True))
        if route == "motion_transfer" or any((BASE / path).is_file() for path in (
                "task/shot-spec.json", "task/shot_spec.json", "task/source-plan-lock.json")):
            import source_timeline as stl
            issues.extend(f"{row['code']}: {row['reason']}" for row in stl.lock_issues(BASE, engine=engine, scenes=cfg.get('scenes') or []))
    except Exception as exc:
        issues = [f"execution contract unavailable: {exc}"]
    if issues:
        fail("\n".join(issues))
    if upscale_settings and engine != "tela":
        fail("官方超分只支持 Tela；当前工程引擎是 "
             f"{engine}。改用 Tela 工程，或加 --upscale off 关闭超分")
    # Run 标识：引擎 + 工程配置指纹。同一份配置重复跑 = 同一个 Run（可续跑）；
    # 改了任何参数 = 新 Run，产物各归各的目录，旧产物不覆盖（规格 §八「历史不覆盖」）。
    run_id = compute_run_id(engine, cfg)
    _task_update(run_id=run_id, runner="runner/run_all.py")
    log(f"Run 标识：{run_id}")
    mode = detect_mode(cfg)
    features = resolve_features(cfg, mode)
    # output 是统一输出配置；只并入与渲染相关的键，避免 sources 等元数据污染指纹
    out_cfg = {k: v["value"] for k, v in plan["settings"].items()}
    cfg_defaults = {**(cfg.get("defaults") or {}), **out_cfg}
    assets, scenes = cfg.get("assets") or [], cfg.get("scenes") or []
    img_map, vid_map = cfg.get("image_map") or {}, cfg.get("video_map") or {}
    if not assets and not scenes:
        fail("project.json 的 assets / scenes 都为空")
    # 运行层参数定值（段范围 / 休息 / 关机），并据此筛出本次提交集合
    runtime, rt_sources = plan["runtime"], plan["runtime_sources"]
    all_scenes = list(scenes)
    total_scenes = len(scenes)
    selected_ids = {job["id"] for job in plan["jobs"]}
    scenes = [sc for sc in scenes if sc["id"] in selected_ids]
    log(f"执行配置 {args.config} ｜ 引擎 {engine} ｜ 输出 {json.dumps(out_cfg, ensure_ascii=False)}")
    log("输出来源 " + json.dumps((cfg.get("output") or {}).get("sources") or {}, ensure_ascii=False))
    log("运行层参数：" + json.dumps(runtime, ensure_ascii=False))
    log("运行层来源 " + json.dumps(rt_sources, ensure_ascii=False))
    for scene in scenes:
        workflow = scene.get("video_workflow") or cfg.get("video_workflow")
        log(f"  {scene.get('id')} ｜ {scene.get('seconds')} 秒 ｜ 工作流 {workflow}")
    # 清晰度属于工程执行参数：Runner 逐 Job 调唯一解析器（resolution_policy），
    # 不让 AI / 启动器 / 构建器各算一套。测试模式覆盖一切；固定值不自动降档。
    import resolution_policy as rp
    resolution_options = dict(plan.get("resolution") or {})
    res_hardware = None if resolution_options.get("test_mode") else resolution_hardware()
    scene_resolutions = resolve_scene_resolutions(engine, cfg, scenes, resolution_options, res_hardware)
    for sc in scenes:
        r = scene_resolutions[sc["id"]]
        size_txt = f"{r.width}×{r.height}" if (r.width and r.height) else "宽高由工作流决定"
        log(f"  清晰度 {sc['id']}：{r.megapixels:g}MP（{r.source}"
            + (f"·{r.tier}" if r.tier else "") + f"）{size_txt}"
            + ("｜资源不足时可自动降档" if r.allow_fallback else "｜固定值，不自动降档"))
    if len(scenes) != total_scenes:
        log(f"段范围：本次只提交 {len(scenes)}/{total_scenes} 段"
            f"（{'、'.join(sc['id'] for sc in scenes)}；来源 {rt_sources['segments']}）")
    if assets and (not img_map.get("prompt") or not img_map.get("image_output")):
        fail("image_map.prompt / image_map.image_output 映射不全")
    if scenes and (not vid_map.get("prompt") or not vid_map.get("video_output")):
        fail("video_map.prompt / video_map.video_output 映射不全")

    # 每段可用不同 API：scene.video_workflow / scene.video_map 覆盖顶层默认
    # 典型场景：单图段 / 双图变装段 / 参考视频段 / 带特殊开关或 LoRA 的段
    def scene_wf_path(sc):
        return sc.get("video_workflow") or cfg.get("video_workflow")

    def scene_map(sc):
        """Effective map: top-level video_map overlaid by the scene override.

        Scene overrides may carry only image slots or only one audio slot.  Returning
        the override verbatim silently drops top-level audio mappings; merge instead.
        """
        return {**vid_map, **(sc.get("video_map") or {})}

    img_graph = load_workflow(cfg["image_workflow"]) if assets else None
    vid_graphs = {}
    if scenes:
        for sc in scenes:
            p = scene_wf_path(sc)
            if not p:
                fail(f"视频段 {sc['id']} 没有 video_workflow（顶层与段级均未配置）")
            if p not in vid_graphs:
                vid_graphs[p] = load_workflow(p)
    vid_graph = next(iter(vid_graphs.values()), None)   # 仅用于日志展示
    for graph, mp, label in ((img_graph, img_map, "image_map"),):
        if not graph:
            continue
        for key, spec in mp.items():
            if isinstance(spec, dict) and ("node" in spec or key.endswith("_output")):
                resolve_node(graph, spec, f"{label}.{key}")
    # 动态接线类映射（guide_link / audio_link / *_slots / chain_input）的字段可能是
    # Ref2VA 的 autogrow 槽或运行时才建的键，不在这里按静态字段核对。
    link_keys = {"guide_link", "audio_link", "guide_audio_link", "chain_input",
                 "image_input_slots", "video_input_slots", "audio_input_slots",
                 "voice_reference_link", "voice_reference_slots"}
    for sc in scenes:
        g, mp = vid_graphs[scene_wf_path(sc)], scene_map(sc)
        for key, spec in mp.items():
            if key in link_keys:
                continue
            if isinstance(spec, dict) and ("node" in spec or key.endswith("_output")):
                resolve_node(g, spec, f"scene:{sc['id']}.video_map.{key}")
    # 段级参数覆盖（参数账本的 Job 层）：有覆盖的段拿一份自己的工作流副本，
    # 互不影响——S09 换 LoRA 不会把 S08 的模型也换掉。
    scene_graphs = {}
    for sc in scenes:
        params = sc.get("parameters") or {}
        if not params:
            continue
        g = json.loads(json.dumps(vid_graphs[scene_wf_path(sc)]))
        apply_scene_parameters(g, params, sc["id"])
        scene_graphs[sc["id"]] = g

    def sg(sc):
        """这一段实际要提交的工作流：有段级参数就用它自己的副本。"""
        return scene_graphs.get(sc.get("id")) or vid_graphs[scene_wf_path(sc)]

    # 引擎与模板必须对得上：Tela 模板只能走 Tela，ComfyUI 工作流只能走 ComfyUI（不猜、不转换）
    for name, g in ([("image_workflow", img_graph)] if img_graph else []) + list(vid_graphs.items()):
        if engine == "tela" and not is_tela_template(g):
            fail(f"project.json 写了 engine=tela，但 {name} 不是 Tela 模板；"
                 f"请改用 templates/tela/ 下的单节点模板")
        if engine != "tela" and any(v.get("class_type") in TELA_CLASSES for v in g.values()):
            fail(f"{name} 是 Tela 模板，但 engine={engine}；请在 build-config 里写 engine=tela")

    # ---------- 提交前全量预检（P1-03）：一次收集所有错误，不跑到中途才报 ----------
    pre = []
    audio_diags = []
    try:
        import audio_binding as audio_mod
    except Exception as exc:
        audio_mod = None
        pre.append(f"双音轨事实解析器不可用（audio_binding）：{exc}")
    warns = []
    defined_assets = {a["id"] for a in assets}
    for a in assets:
        if not (a.get("prompt") or "").strip():
            pre.append(f"资产 {a['id']} prompt 为空")
        for r in a.get("refs") or []:
            if not (BASE / r).is_file():
                pre.append(f"资产 {a['id']} 参考图不存在：{r}")
        canvas_v, mask_v, den_v = a.get("canvas"), a.get("mask"), a.get("denoise")
        if canvas_v or mask_v or den_v is not None:
            if not canvas_v:
                pre.append(f"资产 {a['id']} 使用 Inpaint 必须提供 canvas（Tela --mask/--denoise 都要求 --canvas）")
            if not mask_v:
                pre.append(f"资产 {a['id']} 使用 Inpaint 必须提供 mask（白=重绘、黑=保留；亮度假定，忽略 alpha）")
            if canvas_v:
                cp = Path(str(canvas_v)); cp = cp if cp.is_absolute() else BASE / cp
                if not cp.is_file():
                    pre.append(f"资产 {a['id']} Inpaint canvas 不存在：{canvas_v}")
            if mask_v:
                mp_path, _ = tela_split_mask(mask_v)
                mp = Path(mp_path); mp = mp if mp.is_absolute() else BASE / mp
                if not mp.is_file():
                    pre.append(f"资产 {a['id']} Inpaint mask 不存在：{mask_v}")
            if den_v is not None:
                if isinstance(den_v, bool) or not isinstance(den_v, (int, float)) or not (0 <= den_v <= 1):
                    pre.append(f"资产 {a['id']} Inpaint denoise 必须是 0..1 数值，实际 {den_v!r}")
    asset_paths = {}
    asset_requests = {}
    from asset_canvas import asset_request
    for a in assets:
        p = Path(a.get("file") or f"assets/{a.get('kind', 'asset')}/{a['id']}.png")
        asset_paths[a["id"]] = p if p.is_absolute() else BASE / p
        try:
            asset_requests[a["id"]] = asset_request(img_graph, img_map, a)
        except ValueError as exc:
            # Existing files used only as references need no image-generation graph.
            if not args.only_videos and not asset_paths[a["id"]].is_file():
                pre.append(f"资产 {a['id']}：{exc}")
            asset_requests[a["id"]] = (img_graph, img_map)
    for sc in scenes:
        if args.only_assets:
            continue                     # 视频阶段本次不跑，跳过视频预检
        sid = sc["id"]
        r_mp = scene_resolutions.get(sid)
        if r_mp is not None:
            rec = _cap(cfg.get("capabilities") or {}, "megapixels", "recommended_max")
            if rec is not None and r_mp.megapixels > float(rec):
                warns.append(f"视频段 {sid}: 清晰度 {r_mp.megapixels:g}MP 超过 {rec}MP 推荐值"
                             f"（来源 {r_mp.source}）；按该值继续"
                             + ("，资源不足时自动降档" if r_mp.allow_fallback else "，不自动降档"))
        smap = scene_map(sc)
        if not smap.get("prompt") or not smap.get("video_output"):
            pre.append(f"视频段 {sid} 的 video_map.prompt / video_output 映射不全")
        if not (sc.get("prompt") or "").strip() and not (
                str(sc.get("render_strategy") or "").strip().lower() == "multi_shot"
                and sc.get("storyboard")):
            pre.append(f"视频段 {sid} prompt 为空")
        sec = sc.get("seconds")
        if engine == "tela":
            import tela_window_plan as tw
            import engine_limits as _el
            seg_limit = _el.limits_for("tela").max_segment_seconds
            ordinary_frames = tw.ordinary_single_pass_frames()
            sampling_frames = tw.SINGLE_PASS_MAX_FRAMES
        else:
            import engine_limits as _el
            seg_limit = float(_el.limits_for("comfyui").max_segment_seconds)
        if sec is None or not (0.4 < float(sec) <= seg_limit):
            pre.append(f"视频段 {sid} seconds={sec} 越界（(0.4, {seg_limit:g}]）")
        if engine == "tela":
            st = str(sc.get("render_strategy") or "single_pass")
            total = frames_from_seconds(sec or 0, cfg_defaults.get("fps") or 24)
            if sc.get("extend_from"):
                try:
                    tw.extend_plan(all_scenes, sc, int(cfg_defaults.get("fps") or 24),
                                   policy.get("tela_transport", "cli"))
                    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
                        pre.append(f"{sid}: Extend 需要 ffmpeg 和 ffprobe")
                    if sc["extend_from"] not in selected_ids:
                        pre.append(f"{sid}: 请将 Extend 依赖 {sc['extend_from']} 纳入本次范围以核对复用指纹")
                except ValueError as exc:
                    pre.append(f"{sid}: {exc}")
            if sc.get("latent_extend"):
                if not sc.get("extend_from"):
                    pre.append(f"视频段 {sid}: latent_extend 必须配合 extend_from 紧邻上一段")
                if str((policy or {}).get("tela_transport") or "cli") != "cli":
                    pre.append(f"视频段 {sid}: latent_extend 需要 tela_transport=cli（--decode off + tela decode）")
            if sc.get("prefix_noise_aug") is not None:
                pna = sc.get("prefix_noise_aug")
                if isinstance(pna, bool) or not isinstance(pna, (int, float)) or not (0 <= pna <= 0.5):
                    pre.append(f"视频段 {sid}: prefix_noise_aug 必须是 0..0.5 数值，实际 {pna!r}")
                if not (sc.get("extend_from") or sc.get("pins")):
                    pre.append(f"视频段 {sid}: prefix_noise_aug 只作用于 --extend 或 pins 前缀条件")
            wp = sc.get("window_plan") or {}
            if wp:
                if wp.get("total_frames") != total or wp.get("render_strategy") != st:
                    pre.append(f"{sid}: 窗口计划与实际时长或策略不一致")
                sampler = (tela_graph_node(sg(sc), sid)[1].get("inputs") or {}).get("sampler")
                pre.extend(f"{sid}: {msg}" for msg in tw.validate_plan(
                    wp, prompt=sc.get("prompt") or "", sampler=sampler, strategy=st,
                    transport=policy.get("tela_transport", "cli")))
            if st == "single_pass":
                if total > sampling_frames:
                    pre.append(f"视频段 {sid}: single_pass 需要 {total} 帧，超过引擎单次采样能力边界 "
                               f"{sampling_frames} 帧；单窗无法一次采样，请由导演确认 windowed_long_video 或续接策略")
            elif st == "windowed_long_video":
                wp = sc.get("window_plan") if isinstance(sc.get("window_plan"), dict) else {}
                if str((policy or {}).get("tela_transport") or "cli") != "cli":
                    pre.append(f"视频段 {sid}: windowed_long_video 目前只支持 tela_transport=cli；"
                               "HTTP 请求级 window_* 会被 serve 忽略")
                frames_w, ov = wp.get("frames"), wp.get("overlap")
                if not isinstance(frames_w, int) or frames_w < tw.MIN_WINDOW_FRAMES \
                        or frames_w % 17 != 5:
                    pre.append(f"视频段 {sid}: window_plan.frames={frames_w!r} 不符合 17j+5 网格")
                if not isinstance(ov, int) or ov <= 0:
                    pre.append(f"视频段 {sid}: window_plan.overlap 必须是正整数（不允许 0）")
                elif isinstance(frames_w, int) and ov >= frames_w:
                    pre.append(f"视频段 {sid}: window_plan.overlap 必须小于 frames")
                if isinstance(frames_w, int) and isinstance(ov, int) and 0 < ov < frames_w:
                    want = 1 if total <= frames_w else 1 + math.ceil((total - frames_w) / (frames_w - ov))
                    if wp.get("expected_windows") != want:
                        pre.append(f"视频段 {sid}: expected_windows={wp.get('expected_windows')!r} "
                                   f"与计算的 {want} 不一致")
                    blocks = len([x for x in str(sc.get("prompt") or "").split("||") if x.strip()])
                    if blocks != want:
                        pre.append(f"视频段 {sid}: prompt 有 {blocks} 个 || 窗口块，应为 {want}；"
                                   "窗口块数需与窗口计划一致")
            elif st == "multi_shot":
                pre.extend(f"{sid}: {e}" for e in tela_storyboard_errors(sc, BASE))
                if str((policy or {}).get("tela_transport") or "cli") != "cli":
                    pre.append(f"视频段 {sid}: multi_shot 需要 tela_transport=cli（--shots storyboard）")
                if sec is None or float(sec) <= 0:
                    pre.append(f"视频段 {sid}: multi_shot 需要正数 seconds 作为段时长声明")
            else:
                pre.append(f"视频段 {sid}: 未知 render_strategy={st!r}")
        elif engine == "comfyui":
            import cf_window_plan as cw
            st = str(sc.get("render_strategy")
                     or ("addguide_chain" if sc.get("addguide") else "single_pass")).strip().lower()
            if sc.get("addguide"):
                st = "addguide_chain"
            fps_pf = int(cfg_defaults.get("fps") or 24)
            if st not in ("single_pass", "windowed_long_video", "addguide_chain"):
                pre.append(f"视频段 {sid}: ComfyUI 不支持 render_strategy={st!r}")
            elif st == "windowed_long_video":
                if sc.get("addguide"):
                    pre.append(f"视频段 {sid}: addguide 与 windowed_long_video 互斥")
                wp = sc.get("window_plan") if isinstance(sc.get("window_plan"), dict) else {}
                try:
                    planned = cw.plan(
                        seconds=float(sec or 0), fps=fps_pf,
                        render_strategy="windowed_long_video",
                        frames=wp.get("frames"), overlap=wp.get("overlap"),
                        sequential_steps=wp.get("sequential_steps"),
                        carry_frames=wp.get("carry_frames"),
                        fuse_method=wp.get("fuse_method"), freenoise=wp.get("freenoise"))
                except ValueError as exc:
                    pre.append(f"视频段 {sid}: ComfyUI 窗口规划失败——{exc}")
                else:
                    if wp and wp.get("total_frames") not in (None, planned["total_frames"]):
                        pre.append(f"视频段 {sid}: window_plan.total_frames 与实际时长不一致")
                    pre.extend(f"视频段 {sid}: {m}" for m in cw.validate_plan(
                        planned, engine="comfyui", seconds=float(sec or 0), fps=fps_pf, strategy=st))
            elif float(sec or 0) > _el.limits_for("comfyui").limit_for("single_pass") + 1e-6:
                pre.append(
                    f"视频段 {sid}: {float(sec or 0):g}s 超过 ComfyUI 单次生成 15 s 能力边界；"
                    "可在保持导演镜头不变的前提下声明 render_strategy=windowed_long_video（同 Job 技术窗口），"
                    "或由导演显式选择跨 Job 的连续续接机制；不会自动改动镜头切分")
        import engine_request_evidence as ere
        budget = ere.picture_budget(sg(sc), engine, scene_map(sc),
                                    len(sc.get("ref_assets") or []) + len(sc.get("ref_files") or []))
        if budget["state"] == "overflow":
            pre.append(f"{sid}: {budget['selected']} 张参考图超出当前工作流 {budget['capacity']} 槽")
        for r in sc.get("ref_assets") or []:
            if r not in defined_assets:
                pre.append(f"视频段 {sid} 引用未定义资产 {r}")
            elif not asset_paths[r].is_file() and (args.only_videos or not assets):
                # 全量运行时资产会在本run先生成，不视为错误；仅在资产阶段被跳过时拦截
                pre.append(f"视频段 {sid} 引用资产 {r}，图片不存在（先跑资产阶段）")
        for rf in sc.get("ref_files") or []:
            if str(rf).replace(chr(92), "/").startswith(RUNTIME_REF_DIR_NAME + "/"):
                continue  # check_reference_resolution verifies the pending slot below.
            rp = Path(str(rf))
            rp = rp if rp.is_absolute() else BASE / rp
            if not rp.is_file() or rp.stat().st_size == 0:
                pre.append(f"视频段 {sid} 参考图缺失或为空：{rf}（补齐已绑定的资产文件，或修改绑定/能力策略）")
        for key in ("first_frame", "last_frame"):
            fp = sc.get(key)
            if not fp:
                continue
            p = Path(str(fp))
            p = p if p.is_absolute() else BASE / p
            if not p.is_file() or p.stat().st_size == 0:
                pre.append(f"视频段 {sid} 的 {key} 缺失或为空：{fp}（补齐已绑定的资产文件，或修改绑定/能力策略）")
            elif engine == "tela":
                tela_check_ext(str(fp), f"视频段 {sid} 的 {key}", TELA_IMAGE_EXTS, pre)
        project_seg_ids = {str(s.get("id")) for s in all_scenes if isinstance(s, dict) and s.get("id")}
        vref_src = sc.get("video_ref") or cfg.get("source_video")
        if vref_src:
            dep_id = dep_segment_id(vref_src)
            if not (dep_id and dep_id in project_seg_ids):
                vp = Path(str(vref_src))
                vp = vp if vp.is_absolute() else BASE / vp
                if not vp.is_file() or vp.stat().st_size == 0:
                    pre.append(f"视频段 {sid} 绑定的参考/源视频缺失或为空：{vref_src}"
                               "（补齐已绑定的资产文件，或修改绑定/能力策略）")
        for k, vref_item in enumerate(sc.get("video_refs") or []):
            if not vref_item:
                continue
            vp = Path(str(vref_item))
            vp = vp if vp.is_absolute() else BASE / vp
            if not vp.is_file() or vp.stat().st_size == 0:
                pre.append(f"视频段 {sid} 的 video_refs[{k}] 缺失或为空：{vref_item}"
                           "（补齐已绑定的资产文件，或修改绑定/能力策略）")
        if sc.get("audio_file") and not (BASE / sc["audio_file"]).is_file():
            pre.append(f"视频段 {sid} 音频不存在：{sc['audio_file']}")
        if sc.get("audio_driver_file"):
            if not (BASE / sc["audio_driver_file"]).is_file():
                pre.append(f"视频段 {sid} 独立驱动音频不存在：{sc['audio_driver_file']}")
            if (sc.get("audio_file")
                    and Path(str(sc["audio_file"])).name == Path(str(sc["audio_driver_file"])).name):
                pre.append(f"视频段 {sid}: audio_file 与 audio_driver_file 文件名相同，CF input 目录会互相覆盖")
        elif (scene_map(sc) or {}).get("audio_driver_input"):
            pre.append(f"视频段 {sid}: video_map 映射了 audio_driver_input，但本段没有 audio_driver_file")
        if audio_mod is not None and (sc.get("audio_file") or sc.get("audio_driver_file")):
            ctx = audio_mod.resolve_audio_context(sc, scene_map(sc), sg(sc), engine)
            audio_diags.extend(ctx.diagnostics("preflight", sid))
    pre.extend(audio_mod.format_aggregated(audio_diags) if audio_mod is not None else [])
    check_reference_resolution(cfg, cfg.get("scenes") or [], pre)
    check_capabilities(cfg, pre, warns)          # 用户选项 vs 工作流真实能力（P0）
    # 单条参考：默认只允许 1 条；多条必须显式 concat（合计 ≤10 s）或 slots，预检就拦下
    for sc in scenes:
        vids = [p for p in sc.get("video_refs") or [] if p]
        if len(vids) > 1:
            gmode = str((scene_map(sc) or {}).get("guide_mode") or sc.get("guide_mode")
                        or cfg.get("guide_mode") or "single")
            if gmode not in ("concat", "slots"):
                pre.append(f"视频段 {sc['id']}：配了 {len(vids)} 条参考视频，当前 guide_mode 只接 1 条"
                           f"（单条 ≤{CF_MAX_GUIDE_SECONDS:g} s）——多槽输入请显式设 guide_mode=\"slots\"，"
                           f"连续片段拼接设 guide_mode=\"concat\"（合计 ≤{CF_MAX_GUIDE_SECONDS:g} s）；是否调整镜头由导演决定")
    if engine != "tela":
        # CF 侧引导视频：媒体约束 + 工作流到底接了几条 ref_videos 槽（autogrow 不连线就不存在）
        for sc in scenes:
            if args.only_assets or not sc.get("video_refs"):
                continue
            used, cap = ref2va_guide_capacity(sg(sc))
            vids = [p for p in sc.get("video_refs") or [] if p]
            if cap == 0 or (cap is not None and len(vids) > cap):
                pre.append(f"视频段 {sc['id']}：要喂 {len(vids)} 条引导视频，但工作流的 "
                           f"Ref2VA 只接了 {cap} 个 ref_videos 槽——先给工作流补 VHS_LoadVideo "
                           f"并连到 ref_videos.ref_video_k（节点上限 3）")
            for k, vp in enumerate(vids):
                p = BASE / vp
                if p.is_file():
                    cf_check_guide(f"视频段 {sc['id']} 引导视频 {k + 1}", p, sc.get("seconds"), pre)
    if engine == "tela":
        import tela_window_plan as tw
        import engine_limits as _el
        # Tela 按扩展名认输入：不认识的扩展名连任务都不收，提交前先拦下
        for a in assets:
            for r in a.get("refs") or []:
                tela_check_ext(r, f"资产 {a['id']} 参考图", TELA_IMAGE_EXTS, pre)
        for sc in scenes:
            if args.only_assets:
                continue
            for r in sc.get("ref_files") or []:
                tela_check_ext(r, f"视频段 {sc['id']} 参考图", TELA_IMAGE_EXTS, pre)
            if sc.get("audio_file"):
                tela_check_ext(sc["audio_file"], f"视频段 {sc['id']} 音频", TELA_AUDIO_EXTS, pre)
            if sc.get("video_ref") or cfg.get("source_video"):
                vref = sc.get("video_ref") or cfg.get("source_video")
                tela_check_ext(vref, f"视频段 {sc['id']} 参考视频", TELA_VIDEO_EXTS, pre)
                if (BASE / vref).is_file() and (scene_map(sc).get("video_input") or {}).get("field") == "ref_video_0":
                    tela_check_guide(f"视频段 {sc['id']}", BASE / vref,
                                     frames_from_seconds(sc.get("seconds", 10), cfg_defaults.get("fps", 24)),
                                     sg(sc), pre)
            # 多引导视频：每个都要过 24fps / 扩展名 / 模板槽位核对
            vin = scene_map(sc).get("video_input") or {}
            for k, vp in enumerate(sc.get("video_refs") or []):
                tela_check_ext(vp, f"视频段 {sc['id']} 引导视频 {k + 1}", TELA_VIDEO_EXTS, pre)
                if (BASE / vp).is_file():
                    tela_check_guide(f"视频段 {sc['id']} 引导视频 {k + 1}", BASE / vp,
                                     frames_from_seconds(sc.get("seconds", 10), cfg_defaults.get("fps", 24)),
                                     sg(sc), pre)
        # Tela 静态预检：把每个资产/每段的模板用占位输入渲染一遍，核对 Tela 的硬约束
        for a in assets:
            tela_preflight(f"资产 {a['id']}", *asset_requests[a["id"]], prompt=a.get("prompt", ""),
                           seed=a.get("seed", cfg_defaults.get("seed")), seconds=None,
                           n_refs=len(a.get("refs") or []), has_audio=False, has_video=False,
                           later_ids=(), defaults=cfg_defaults, pre=pre, warn=warns,
                           canvas=a.get("canvas"), mask=a.get("mask"), denoise=a.get("denoise"))
        ids = [sc["id"] for sc in scenes]
        for idx, sc in enumerate(scenes):
            if args.only_assets:
                continue
            # 窗口参数只能写在 execution-policy.json 的 tela_serve_args（serve 启动参数）；
            # 工程/段上写 window_* 会被 tela serve 静默忽略，导致“以为单窗、实际 6 窗”。
            # 段上的 window_plan 是构建期计划，不是请求字段；真正禁止的是把
            # window_frames / window_overlap / window_blend / window_rope 手塞进段里。
            bad = sorted(k for k in sc
                         if k in ("window_frames", "window_overlap", "window_blend",
                                  "window_rope", "window_latent_carry"))
            if bad:
                pre.append(f"视频段 {sc['id']}：{'/'.join(bad)} 是 serve 启动参数，"
                           f"写在工程里无效（tela serve 忽略请求级 window_*，画面仍按窗口切），"
                           f"请移进 execution-policy.json 的 tela_serve_args，"
                           f"例如 \"--window-frames {tw.SINGLE_PASS_MAX_FRAMES} --window-rope global\"")
            tela_preflight(f"视频段 {sc['id']}", sg(sc), scene_map(sc),
                           prompt=sc.get("prompt", ""),
                           seed=sc.get("seed", cfg_defaults.get("seed")),
                           seconds=sc.get("seconds", 10),
                           n_refs=len(sc.get("ref_assets") or []) + len(sc.get("ref_files") or []),
                           has_audio=bool(sc.get("audio_file")),
                           has_video=(1 if (sc.get("video_ref") or cfg.get("source_video")) else 0)
                                     + len(sc.get("video_refs") or []),
                           later_ids=ids[idx + 1:],
                           defaults=scene_output_defaults(cfg_defaults, scene_resolutions.get(sc["id"])),
                           pre=pre,
                           video_ref=sc.get("video_ref") or cfg.get("source_video"),
                           pins=sc.get("pins"), keyframe_until=sc.get("keyframe_until"),
                           first_frame=sc.get("first_frame"), last_frame=sc.get("last_frame"), warn=warns,
                           has_voice_refs=bool(sc.get("voice_references")))

        # ---- Tela 长视频窗口合同静态门禁 ----
        # 段长上限只是工程防呆；single_pass 的普通生产窗口由 tela_window_plan
        # 统一选择，windowed_long_video 是同一 Job 内滚动窗口。
        tela_seg_limit = _el.limits_for("tela").max_segment_seconds
        for sc in scenes:
            try:
                sec = float(sc.get("seconds", 0))
            except (TypeError, ValueError):
                continue
            if sec > tela_seg_limit + 1e-6:
                pre.append(f"视频段 {sc['id']}：{sec:g}s 超过工程防呆上限 {tela_seg_limit}s——"
                           f"先确认这是否真是单 Job 长镜头；不要用独立段伪装成一镜到底")
        for k in sorted(x for x in cfg if str(x).startswith("window_")):
            pre.append(f"工程根上写了 {k}：窗口参数只认 execution-policy.json 的 tela_serve_args，删掉这里")
        # 同一类任务共用一份 checkpoint：视频组里混 NVFP4 ref2va + fl2va 必然有一边跑错。
        # 视频与图片是两条主干（serve 按请求切模型，cli 每任务独立进程），组间不同不算错。
        ck_used = {"video": set(), "image": set()}
        for g in [img_graph] + list((vid_graphs or {}).values()):
            if not g:
                continue
            try:
                _, node = tela_graph_node(g, "Tela 模板")
            except Exception:
                continue
            kind = "image" if node.get("class_type") == TELA_IMAGE_CLASS else "video"
            c = str((node.get("inputs") or {}).get("checkpoint") or "")
            if c:
                ck_used[kind].add(c)
        for kind, label in (("video", "视频"), ("image", "图片")):
            if len(ck_used[kind]) > 1:
                warns.append(f"工程里用了多份 Tela {label} checkpoint（"
                             + "、".join(sorted(ck_used[kind])) + "）：按 Job 切换模型会让 "
                             "Runner 在段边界重载权重；确认 task/model-plan.json 已写明每段理由，"
                             "且显存/加载时间可接受。若同一段混用多份权重，仍需拆段")
        if not args.only_assets:
            pol = {}
            if POLICY_FILE.is_file():
                try:
                    pol = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
                except Exception:
                    pol = {}
            pre.extend(tela_single_pass_problems(pol, scenes, cfg_defaults.get("fps", 24)))

    size = resolve_size(cfg_defaults, cfg_defaults.get("align", 16))
    # 参考视频归一用的画布：优先本段最终宽高，避免把 224×416 的参考放大到 672×1184 再缩回去
    # （逐段实际画布在视频循环内按该段解析后的清晰度重算）
    guide_w, guide_h = (size[0], size[1]) if size else (cfg_defaults.get("width"),
                                                        cfg_defaults.get("height"))
    _auto_mp = isinstance(cfg_defaults.get("megapixels"), str) \
        and str(cfg_defaults.get("megapixels")).strip().lower() == "auto"
    log(f"输出配置：比例={cfg_defaults.get('aspect_ratio') or '工作流固定/未指定'}"
        f" / MP={'auto（逐 Job 智能解析）' if _auto_mp else (cfg_defaults.get('megapixels') or '固定宽高')}"
        f" / 最终宽高={'逐 Job 解析' if _auto_mp else (f'{size[0]}×{size[1]}' if size else '无法推导')}"
        f" / FPS={cfg_defaults.get('fps', 24)}")
    if warns:
        for w in warns:
            log("提醒（不阻断）：" + w)
    # ---------- Dry Compile：用 Runner 真实 render / 证据构造逻辑离线构建目标请求 ----------
    # 不启动引擎、不提交任务；等价于正式提交前的最后一次"真实请求"验证。
    if not args.only_assets and scenes:
        # 输出路径冲突：同一批目标段不允许写同一个产物文件。
        seen_targets: dict[str, str] = {}
        for sc in scenes:
            target = str(sc.get("file") or f"segments/{sc['id']}.mp4")
            key = os.path.normcase(os.path.abspath(str(BASE / target)))
            if key in seen_targets:
                pre.append(f"输出路径冲突：段 {sc['id']} 与 {seen_targets[key]} 都写 {target}")
            else:
                seen_targets[key] = str(sc["id"])
        if engine != "tela":
            model_cfg = BASE / "extra_model_paths.yaml"
            if not model_cfg.is_file():
                pre.append("缺少 extra_model_paths.yaml；模型路径未验证，不能输出 PREFLIGHT PASS")
            else:
                try:
                    import validate_extra_model_paths as model_gate
                except Exception as exc:
                    pre.append(f"模型路径校验器不可用：{exc}")
                else:
                    checked_graphs = list(vid_graphs.items())
                    if img_graph and not args.only_videos:
                        checked_graphs.append(("image_workflow", img_graph))
                    seen_model_issues: set[tuple[str, str]] = set()
                    for wf_name, wf_graph in checked_graphs:
                        try:
                            issues_m = model_gate.check_workflow_models(model_cfg, wf_graph)
                        except RuntimeError as exc:
                            warns.append(f"{wf_name}: [MODEL_PATH_UNVERIFIED] {exc}")
                            continue
                        except Exception as exc:
                            pre.append(f"模型路径验证失败（{wf_name}）：{exc}")
                            continue
                        for issue in issues_m:
                            sig = (issue.code, issue.message)
                            if sig in seen_model_issues:
                                continue
                            seen_model_issues.add(sig)
                            if issue.severity == "warning":
                                warns.append(f"{wf_name}: [{issue.code}] {issue.message}")
                            else:
                                pre.append(f"模型路径预检（{wf_name}）[{issue.code}] {issue.message}")
        import engine_request_evidence as ere_dry
        for sc in scenes:
            sid = sc["id"]
            smap = scene_map(sc)
            prompt_dry = str(sc.get("prompt") or "")
            if not prompt_dry.strip():
                continue
            ref_paths = []
            for aid in sc.get("ref_assets") or []:
                p = asset_paths.get(aid)
                if p is not None:
                    ref_paths.append(p)
            for rf in sc.get("ref_files") or []:
                p = Path(str(rf))
                ref_paths.append(p if p.is_absolute() else BASE / p)
            if engine == "tela":
                ref_vals = [str(p) for p in ref_paths]
                af = sc.get("audio_file")
                audio_val = str(BASE / af) if af else None
                adf = sc.get("audio_driver_file")
                driver_val = str(BASE / adf) if adf else None
                vf = sc.get("video_ref") or cfg.get("source_video")
                video_val = str(BASE / vf) if vf else None
                video_vals = [str(BASE / str(v)) for v in (sc.get("video_refs") or [])] or None
                first_val = str(BASE / str(sc["first_frame"])) if sc.get("first_frame") else None
                last_val = str(BASE / str(sc["last_frame"])) if sc.get("last_frame") else None
            else:
                ref_vals = [Path(str(p)).name for p in ref_paths]
                af = sc.get("audio_file")
                audio_val = Path(str(af)).name if af else None
                adf = sc.get("audio_driver_file")
                driver_val = Path(str(adf)).name if adf else None
                vf = sc.get("video_ref") or cfg.get("source_video")
                video_val = Path(str(vf)).name if vf else None
                video_vals = [f"{sid}_guide.mp4"] if sc.get("video_refs") else None
                first_val = Path(str(sc["first_frame"])).name if sc.get("first_frame") else None
                last_val = Path(str(sc["last_frame"])).name if sc.get("last_frame") else None
            try:
                d_dry = scene_output_defaults(cfg_defaults, scene_resolutions.get(sid))
                g_dry = render(sg(sc), smap, prompt=prompt_dry,
                               seed=sc.get("seed", cfg_defaults.get("seed")),
                               seconds=sc.get("seconds", 10), refs=ref_vals,
                               audio=audio_val, audio_driver=driver_val,
                               source_video=video_val, video_refs=video_vals,
                               first_frame=first_val, last_frame=last_val,
                               guide_has_audio=False, pins=sc.get("pins"),
                               keyframe_until=sc.get("keyframe_until"),
                               width=d_dry.get("width"),
                               height=d_dry.get("height"),
                               fps=d_dry.get("fps", 24),
                               **{k: d_dry[k] for k in
                                  ("aspect_ratio", "megapixels", "profile", "quality_profile", "align")
                                  if k in d_dry})
            except Exception as exc:
                pre.append(f"Dry Compile 失败（{sid}）：{exc}")
                continue
            if engine != "tela":
                try:
                    problems_dry = ere_dry.cf_binding_errors(g_dry, smap, prompt_dry, ref_vals)
                except Exception as exc:
                    problems_dry = [f"请求绑定证据无法构造：{exc}"]
                for problem in problems_dry:
                    pre.append(f"Dry Compile 绑定失败（{sid}）：{problem}")
            log(f"  Dry Compile OK：{sid}（{len(g_dry)} 节点，{len(ref_vals)} 参考图）")
    if (not args.only_assets and mode == "dance" and features.get("music_sync")
            and not features.get("dialogue_lipsync") and scenes
            and all(sc.get("audio_file") and not sc.get("lines") for sc in scenes)):
        master_problems, _, _ = music_master_static_problems(scenes)
        pre.extend(master_problems)
    performance = {}
    if not args.only_assets and mode in ("dance", "motion_transfer"):
        import audio_production as performance_audio
        try:
            performance = performance_audio.verified_performance(BASE, mode, all_scenes, cfg)
        except (OSError, ValueError, KeyError) as exc:
            pre.append(f"表演声音: {exc}")
    if pre:
        fail("预检失败（" + str(len(pre)) + " 项）：\n  - " + "\n  - ".join(pre[:12]))

    log(f"意图={mode}；功能开关={json.dumps(features, ensure_ascii=False)}"
        f"；资产 {len(assets)} 项、视频 {len(scenes)} 段"
        f"（图 {len(img_graph or {})} 节点 / 视频 {len(vid_graphs)} 份 API、"
        f"{sum(len(g) for g in vid_graphs.values())} 节点）")

    protect_existing = not args.force_rerun and rt_sources.get("segments") != "cli" and len(scenes) == total_scenes
    if protect_existing and not args.only_assets:
        from run_dependencies import load_state_checked
        existing, state_error = load_state_checked(BASE)
        if state_error:
            fail(state_error)
        if existing and (conflicts := resume_conflicts(cfg, scenes, existing)):
            fail("续跑前发现旧产物与当前计划不一致，未提交。核对归档或用 --segments 指定需重跑的段：\n"
                 + "\n".join(conflicts))
    if args.check:
        return

    write_last_run(cfg, cfg_defaults, size, engine, runtime, rt_sources, plan)
    noninteractive = args.silent or args.no_interactive
    global INTERACTIVE_RUN
    INTERACTIVE_RUN = not noninteractive
    monitor = None
    if engine == "tela":
        import tela_window_plan as tw
        import platform_readiness as pr
        resource_policy = load_json(repo / "templates/tela/profiles.json")["vram_guidance"]["single_pass_policy"]
        server, client = discover_tela(args.base_url, cfg, policy,
                                       timeout_s=cfg.get("timeout_s"), poll_s=cfg.get("poll_s"))
        if any(sc.get("extend_from") for sc in scenes):
            if not isinstance(client, TelaCliClient) or client.version() < (0, 5, 22):
                fail("Extend 需要 Tela CLI 0.5.22+")
        client.check_models([img_graph] + [sg(sc) for sc in scenes])   # use effective Job graphs, not base templates
        # 运行期单窗验证：只信 tela serve 日志，不信配置。cli 通道在 TelaCliClient 内部验证。
        if not isinstance(client, TelaCliClient):
            monitor = TelaWindowMonitor(tela_log_path(server, policy))
            log(f"单窗验证器就位：{monitor.path}")
    else:
        server, client = discover_base_url(args.base_url, interactive=not noninteractive,
                                           project_server=cfg.get("server"))
        log("ComfyUI 服务：" + server)
        if cd.managed(BASE):
            import platform_readiness as pr
            facts = pr.probe_cf(server, getter=lambda base, path: client._get(path, timeout=15))
            if not facts.get("object_info"):
                fail("CF 平台证据未知：实际连接的实例未返回 /object_info；不能跳过节点与模型依赖检查")
            jobs_to_check = [(str(sc["id"]), sg(sc)) for sc in scenes]
            if img_graph:
                jobs_to_check.append(("image_workflow", img_graph))
            blockers = []
            for label, graph in jobs_to_check:
                outcome = pr.assess_cf(pr.requirements_for_graph(graph, "comfyui"), facts)
                blockers.extend(f"{label}: {x}" for x in outcome["blockers"])
                for x in outcome["unknowns"]:
                    log(f"CF 平台证据未覆盖（仍需服务提交验证）{label}: {x}")
            if blockers:
                fail("CF 实际实例不满足提交图依赖：\n  - " + "\n  - ".join(blockers))
            log("CF 实际实例：已核对提交图节点类型及关键模型/采样 COMBO；不代表出片已验证")
    state = State()
    # 上游重跑后，下游要等自己再次运行才会发现已过期；先按运行记录把过期段点名。
    from run_dependencies import describe, stale_units
    _known_units = {str(sc.get("id")) for sc in scenes}
    _stale = stale_units(state.data, BASE, _known_units)
    if _stale:
        _selected = {str(sc.get("id")) for sc in scenes}
        _outside = [row["id"] for row in _stale if row["id"] not in _selected]
        log("上游产物已变化，下列段仍是按旧上游生成的，需要重新生成：")
        for _line in describe(_stale):
            log("  - " + _line)
        if _outside:
            log("  其中不在本次运行范围内、本次不会被更新：" + "、".join(_outside)
                + "；交付前须把它们纳入运行")
    # 运行时参考帧的权威声明：构建期写下的 reference-resolution.json（只读）。
    # 缺失时 resolve_runtime_refs 自然退化为空操作，旧工程行为不变。
    rr_doc = None
    rr_digest = None
    _rr_path = None
    plan_snapshot = confirmation_plan_snapshot(mode)
    groups = {}
    if mode == "drama" and plan_snapshot[1]:
        from drama_timeline import episode_jobs
        groups = episode_jobs(load_json(plan_snapshot[0]))
    _rr = (cfg.get("reference_resolution") or {}).get("file")
    if _rr:
        _rr_path = Path(_rr) if Path(_rr).is_absolute() else BASE / _rr
        try:
            rr_raw = _rr_path.read_bytes()
            rr_digest = hashlib.sha256(rr_raw).hexdigest()
            rr_doc = json.loads(rr_raw.decode("utf-8-sig"))
        except (OSError, ValueError) as exc:
            fail(f"运行时参考清单读取失败：{_rr_path}：{exc}")
        rr_errors = []
        check_reference_resolution(cfg, scenes, rr_errors)
        check_execution_snapshot(_rr_path, rr_digest)
        if rr_errors:
            fail("\n".join(rr_errors))
    outputs = []
    delivery_outputs = []
    run_segments = []
    job_alignment_mode = False
    alignment_targets = {}
    alignment_ok = True
    alignment_problems = []
    alignment_skip_reason = ""
    music_sync_requested = dance_music_sync_scenes(cfg, scenes)
    job_alignment_expected = bool(
        music_sync_requested
        and not any(sc.get("extend_from") or sc.get("addguide") for sc in scenes))
    if job_alignment_expected:
        problems, spans, _alignment_source = music_master_static_problems(scenes)
        alignment_problems = problems
        if problems:
            alignment_skip_reason = "；".join(problems[:3])
            log("Job 音频校准未启用：" + alignment_skip_reason)
        elif len(spans) != len(scenes):
            alignment_skip_reason = "音乐切片与选中 Job 不一一对应"
            log("Job 音频校准未启用：" + alignment_skip_reason)
        else:
            align_fps = float((cfg.get("output") or {}).get("fps") or cfg_defaults.get("fps") or 24)
            elapsed = 0.0
            previous = 0
            for sc, (start, end) in zip(scenes, spans):
                elapsed += end - start
                boundary = int(round(elapsed * align_fps))
                frames = boundary - previous
                previous = boundary
                alignment_targets[sc["id"]] = {"frames": frames, "span": [start, end]}
            job_alignment_mode = bool(alignment_targets and align_fps > 0)
            if not job_alignment_mode:
                alignment_skip_reason = "目标帧数或输出帧率非法"
            if job_alignment_mode:
                try:
                    import job_audio_alignment as _jaa
                except ImportError:
                    sys.path.insert(0, str(SKILLPACK_ROOT / "tools"))
                    import job_audio_alignment as _jaa

    def _fp(payload):
        return hashlib.sha256(json.dumps(payload, sort_keys=True,
                                         ensure_ascii=False).encode()).hexdigest()
    map_hash = hashlib.sha256(json.dumps(
        {"img": img_map, "defaults": cfg_defaults},
        sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    wf_hash = sha256_file(BASE / (cfg["image_workflow"] if not Path(cfg["image_workflow"]).is_absolute()
                                  else cfg["image_workflow"])) if assets else "none"

    def _sha_wf(p):
        fp = Path(p)
        return sha256_file(fp if fp.is_absolute() else BASE / fp)

    # 每段用自己的 API + 映射算指纹：换 API / 改映射都会触发该段重跑
    def scene_hashes(sc):
        sh = _sha_wf(scene_wf_path(sc))
        mh = hashlib.sha256(json.dumps(
            {"vid": scene_map(sc), "defaults": cfg_defaults},
            sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        return sh, mh

    if assets and not args.only_videos:
        from local_image import check_graph, local_url
        for graph, _ in asset_requests.values():
            check_graph(graph, tela=engine == "tela")
        if not isinstance(client, TelaCliClient):
            client.base = local_url(client.base)
            client._local_images = True
    if not args.only_videos:
        _task_update(phase="assets")
        for a in assets:
            _wait_for_control()
            aid = a["id"]
            ref_files = [BASE / r for r in (a.get("refs") or [])]
            canvas_file = None
            mask_file = None
            if a.get("canvas"):
                cp = Path(str(a["canvas"]))
                canvas_file = cp if cp.is_absolute() else BASE / cp
            if a.get("mask"):
                mp_path, _ = tela_split_mask(a["mask"])
                mp = Path(mp_path)
                mask_file = mp if mp.is_absolute() else BASE / mp
            fp = _fp({"wf": wf_hash, "map": map_hash,
                      "prompt": a.get("prompt"), "seed": a.get("seed", cfg_defaults.get("seed")),
                      "w": cfg_defaults.get("width"), "h": cfg_defaults.get("height"),
                      "ar": cfg_defaults.get("aspect_ratio"), "mp": cfg_defaults.get("megapixels"),
                      "align": cfg_defaults.get("align"), "fps": cfg_defaults.get("fps"),
                      "canvas": a.get("canvas"), "mask": a.get("mask"), "denoise": a.get("denoise"),
                      "canvas_sha": sha256_file(canvas_file) if canvas_file and canvas_file.is_file() else None,
                      "mask_sha": sha256_file(mask_file) if mask_file and mask_file.is_file() else None,
                      "refs": [sha256_file(p) for p in ref_files if Path(p).is_file()]})
            target = a.get("file") or f"assets/{a.get('kind', 'asset')}/{aid}.png"
            # 资产参考图与视频段一致：必须上传到 CF input（本地路径远端不可见）
            ref_uploads = [client.upload(p) for p in ref_files] if ref_files else None
            # R5：映射了参考图槽却没给参考图 = 空槽，硬失败并点名
            if engine == "comfyui":
                check_slots(aid, img_map, has_refs=bool(ref_files),
                            has_audio=False, has_video=False, label="资产", map_name="image_map")
            asset_graph, asset_map = asset_requests[aid]
            run_one("asset:" + aid, graph=asset_graph, mapping=asset_map, client=client,
                    state=state, fingerprint=fp, target=target, prompt=a.get("prompt", ""),
                    seed=a.get("seed", cfg_defaults.get("seed", 336)), seconds=None,
                    refs=ref_uploads, kinds=("images",), node_key="image_output",
                    canvas=(str(canvas_file) if canvas_file else None),
                    mask=(str(a["mask"]) if a.get("mask") else None),
                    denoise=a.get("denoise"),
                    retry_failed=args.retry_failed, run_id=run_id)

    if not args.only_assets:
        _task_update(phase="videos")
        asset_files = {}
        for a in assets:
            p = asset_paths[a["id"]]
            if p.is_file():
                asset_files[a["id"]] = p
        input_dir = None
        if policy.get("comfy_input_dir"):
            input_dir = Path(policy["comfy_input_dir"])
            # R6：启动前探针——input 目录必须存在且可写；它必须是运行实例真实读取的目录
            ok, why = probe_input_dir(input_dir)
            if not ok:
                fail(f"输入目录探针失败：{why}。"
                     f"execution-policy.json 的 comfy_input_dir 必须指向运行实例真实读取的 "
                     f"input 目录（工程目录下的 input 即可，靠启动器的 --input-directory 对齐）")
            log("输入目录探针：" + why)
        elif engine == "comfyui":
            # 政策没写就与启动器保持一致：都用工程目录下的 input（素材不落 ComfyUI 安装目录）
            input_dir = BASE / "input"
            try:
                input_dir.mkdir(parents=True, exist_ok=True)
                ok, why = probe_input_dir(input_dir)
                log("输入目录探针（缺省）：" + why)
            except Exception:
                input_dir = None
        done_since_rest = 0
        rest_no = 0
        project_defaults = dict(cfg_defaults)
        for sc_idx, sc in enumerate(scenes):
            _wait_for_control()
            sid = sc["id"]
            # 该段自己的清晰度（唯一解析器逐 Job 的结果）进入本段渲染默认值；
            # 全局 cfg_defaults 仅在工程级日志/资产阶段使用，不参与分段提交。
            active_res = scene_resolutions.get(sid)
            cfg_defaults = scene_output_defaults(project_defaults, active_res)
            _sc_size = resolve_size(cfg_defaults, cfg_defaults.get("align", 16))
            if _sc_size:
                guide_w, guide_h = _sc_size
            else:
                guide_w, guide_h = cfg_defaults.get("width"), cfg_defaults.get("height")
            check_user_source_confirmation(sc, rr_doc, state, _rr_path, rr_digest, plan_snapshot)
            # 每段把构建期算好的窗口计划交给 CLI；窗口数写进 monitor 的预期值。
            tela_plan = sc.get("window_plan") if isinstance(sc.get("window_plan"), dict) else {}
            if engine == "tela":
                if hasattr(client, "set_window_plan"):
                    if not tela_plan:
                        tela_plan = {"frames": max(tw.MIN_WINDOW_FRAMES, frames_from_seconds(sc.get("seconds", 10), cfg_defaults.get("fps", 24))),
                                     "overlap": 0, "rope": "global", "expected_windows": 1,
                                     "render_strategy": "single_pass"}
                    if sc.get("extend_from"):
                        ext = tw.extend_plan(all_scenes, sc, int(cfg_defaults.get("fps") or 24), "cli")
                        tela_plan = dict(tela_plan, frames=ext["render_frames"], total_frames=ext["render_frames"],
                                         extend_overlap=ext["overlap"])
                    client.set_window_plan(tela_plan)
                if monitor:
                    monitor.expected = int(tela_plan.get("expected_windows") or 1)
            cf_windows = None
            cf_sparse = None
            if engine == "comfyui":
                if str(sc.get("render_strategy") or "").strip().lower() == "windowed_long_video":
                    import cf_window_plan as cw
                    ref = sc.get("window_plan") if isinstance(sc.get("window_plan"), dict) else {}
                    try:
                        cf_windows = cw.plan(
                            seconds=float(sc.get("seconds", 10)),
                            fps=int(cfg_defaults.get("fps") or 24),
                            render_strategy="windowed_long_video",
                            frames=ref.get("frames"), overlap=ref.get("overlap"),
                            sequential_steps=ref.get("sequential_steps"),
                            carry_frames=ref.get("carry_frames"),
                            fuse_method=ref.get("fuse_method"), freenoise=ref.get("freenoise"))
                    except ValueError as exc:
                        fail(f"视频段 {sid}: ComfyUI 窗口规划失败——{exc}")
                    if ref and ref.get("total_frames") not in (None, cf_windows["total_frames"]):
                        fail(f"视频段 {sid}: window_plan.total_frames 与实际时长不一致；请重建工程")
                sparse_req = sc.get("sparse_attention") if sc.get("sparse_attention") is not None \
                    else cfg.get("sparse_attention")
                if sparse_req:
                    cf_sparse = sparse_req
            smap = scene_map(sc)
            bridge = None
            deps = {}     # {上游段: 产物 sha256}——这段是用哪一版上游做出来的，随运行记录落盘
            if isinstance(client, TelaCliClient):
                client.extend_plan = None
                client.storyboard = None
                client.emit_latent = False
                client.latent_target = None
            if sc.get("extend_from"):
                bridge = tw.extend_plan(all_scenes, sc, int(cfg_defaults.get("fps") or 24), "cli")
                if not outputs or not sc_idx or scenes[sc_idx-1]["id"] != bridge["source_job"]:
                    fail("Extend 缺少已核验的紧邻源段")
                src_product = Path(outputs[-1])
                if sc.get("latent_extend"):
                    latent_src = src_product.with_suffix(".latent.safetensors")
                    if not isinstance(client, TelaCliClient) or not latent_src.is_file():
                        fail(f"视频段 {sid}: latent_extend 需要紧邻源段的 latent.safetensors（{latent_src}）；"
                             "缺失说明源段未以 --decode off 产出，不能伪装 latent 续接")
                    client.extend_source = latent_src
                    bridge = dict(bridge, latent=True)
                    deps[bridge["source_job"]] = sha256_file(latent_src)
                else:
                    client.extend_source = src_product
                    deps[bridge["source_job"]] = sha256_file(src_product)
                client.extend_plan = bridge
                log(f"{sid} Extend {bridge}")
            run_graph = sg(sc)
            if isinstance(client, TelaCliClient):
                if str(sc.get("render_strategy") or "").strip().lower() == "multi_shot":
                    sp, inline_doc = tela_storyboard_path(sc, BASE)
                    if inline_doc is not None:
                        sp = BASE / "task" / "storyboards" / f"{sid}.json"
                        sp.parent.mkdir(parents=True, exist_ok=True)
                        sp.write_text(json.dumps(inline_doc, ensure_ascii=False, indent=2), encoding="utf-8")
                    if not sp or not sp.is_file():
                        fail(f"视频段 {sid}: multi_shot storyboard 不存在")
                    client.storyboard = str(sp)
                need_latent = (
                    sc_idx + 1 < len(scenes)
                    and bool(scenes[sc_idx + 1].get("latent_extend"))
                    and scenes[sc_idx + 1].get("extend_from") == sid
                )
                if need_latent:
                    tgt_rel = sc.get("file") or f"segments/{sid}.mp4"
                    tp = Path(tgt_rel)
                    tp = tp if tp.is_absolute() else BASE / tp
                    client.emit_latent = True
                    client.latent_target = tp.with_suffix(".latent.safetensors")
            if sc.get("prefix_noise_aug") is not None:
                run_graph = json.loads(json.dumps(run_graph))
                nid_pna, node_pna = tela_graph_node(run_graph, sid)
                node_pna.setdefault("inputs", {})["prefix_noise_aug"] = float(sc["prefix_noise_aug"])
            static_ref_paths = [asset_files[r] for r in (sc.get("ref_assets") or [])] \
                + [BASE / p for p in (sc.get("ref_files") or [])]
            ref_paths = list(static_ref_paths)
            # 首尾帧是 Job 级独立槽，不在 ref_files 里。Tela 的 I2VA/L2VA/FL2VA
            # 模板靠这两个字段；不接线就会「有声明、实际按纯提示词生成」。
            first_img = last_img = None
            if sc.get("first_frame"):
                first_img = Path(str(sc["first_frame"]))
                first_img = first_img if first_img.is_absolute() else BASE / first_img
                if not first_img.is_file():
                    fail(f"视频段 {sid} 的首帧不存在：{sc['first_frame']}")
            if sc.get("last_frame"):
                last_img = Path(str(sc["last_frame"]))
                last_img = last_img if last_img.is_absolute() else BASE / last_img
                if not last_img.is_file():
                    fail(f"视频段 {sid} 的末帧不存在：{sc['last_frame']}")
            # 运行时参考帧：把构建期预留的 pending 占位路径替换为真实截图。
            # 只在声明了 runtime_refs 的段产生对源 Job 的依赖；其余段原样通过。
            if rr_doc:
                # Visual review is never an execution prerequisite. Actual source
                # availability, extraction, slot binding and fingerprints remain mandatory.
                _resolved = resolve_runtime_refs(sc, rr_doc, state, run_id, deps)
                ref_paths = [asset_files[r] for r in (sc.get("ref_assets") or [])] + [Path(p) if Path(p).is_absolute() else BASE / p for p in _resolved]
            if mode=="drama" and "subject_definitions:" in str(sc.get("prompt") or ""):
                import drama_binding
                entries=((rr_doc or {}).get("segments",{}).get(sid) or {}).get("references") or []
                problems=drama_binding.picture_errors(sc["prompt"],len(ref_paths),entries)
                if problems:
                    fail(f"{sid}: " + "; ".join(problems))
            af = BASE / sc["audio_file"] if sc.get("audio_file") else None
            adf = BASE / sc["audio_driver_file"] if sc.get("audio_driver_file") else None
            vref_meta = sc.get("voice_references") or []
            vref_paths = []
            for row in vref_meta:
                if not isinstance(row, dict) or not row.get("file"):
                    fail(f"视频段 {sid} 的 voice_references 条目缺少 file")
                vp = Path(str(row["file"]))
                vp = vp if vp.is_absolute() else BASE / vp
                if not vp.is_file():
                    fail(f"视频段 {sid} 的音色参考音频不存在：{row['file']}")
                vref_paths.append(vp)
            if vref_paths and af is not None:
                fail(f"视频段 {sid} 同时配置了交付音轨 audio_file 与音色参考 voice_references；"
                     "音色参考只锁声纹身份，正式对白必须由 H3 原生生成，不允许外部音轨混入")
            if vref_paths:
                import re as _re
                labels = sorted({int(m.group(1)) for m in
                                 _re.finditer(r"<Audio\s+(\d+)>", str(sc.get("prompt") or ""))})
                expected = list(range(1, len(vref_paths) + 1))
                if labels != expected:
                    fail(f"视频段 {sid} 配置了 {len(vref_paths)} 条音色参考，"
                         f"但提示词引用的音频槽为 {labels or '无'}（应为 {expected}）")
            if adf is not None:
                if engine != "comfyui":
                    fail(f"视频段 {sid} 配置了 audio_driver_file，但当前引擎是 {engine}；"
                         f"独立音轨驱动目前只支持 ComfyUI 双 LoadAudio")
                if not adf.is_file():
                    fail(f"视频段 {sid} 的独立驱动音频不存在：{sc['audio_driver_file']}")
                if af is not None and af.name == adf.name:
                    fail(f"视频段 {sid} 的 audio_file 与 audio_driver_file 文件名相同（{af.name}），"
                         f"复制到 CF input 目录会互相覆盖；请使用不同文件名")
            # motion_transfer：动作参考视频上传到 CF input 目录（与音频同机制）
            vf = BASE / (sc.get("video_ref") or cfg.get("source_video") or "") \
                if (sc.get("video_ref") or cfg.get("source_video")) else None
            if sc.get("video_ref") and vf is not None and vf.is_file():
                # 引导视频指向别的段的产物（segments/<段>.mp4）时，同样记下用的是哪一版。
                deps.setdefault(Path(str(sc["video_ref"])).stem, sha256_file(vf))
            # Ref2VA 多引导视频：video_refs 是段级数组，按模板槽序逐位注入 <Video N>
            extra_vids = [BASE / str(p) for p in (sc.get("video_refs") or []) if p]
            for p in extra_vids:
                if not p.is_file():
                    fail(f"视频段 {sid} 的引导视频不存在：{p}")
            # R5：提交前的输入槽位与续接完整性校验——缺依赖先阻断并点名，不静默用空参考提交
            # （先判后传：别把参考图白传一遍再失败）
            if engine == "comfyui":
                check_slots(sid, smap, has_refs=bool(ref_paths),
                            has_audio=af is not None, has_audio_driver=adf is not None,
                            has_video=vf is not None)
            if sc.get("audio_file") or sc.get("audio_driver_file"):
                import audio_binding as runtime_audio_mod
                audio_ctx = runtime_audio_mod.resolve_audio_context(sc, smap, sg(sc), engine)
                audio_issues = runtime_audio_mod.format_aggregated(
                    audio_ctx.diagnostics("runtime_preflight", sid))
                if audio_issues:
                    fail("\n".join(audio_issues))
            if sc.get("video_ref") and not (smap.get("video_input") or {}).get("node"):
                fail(f"视频段 {sid} 有 video_ref={sc['video_ref']}，但 video_map 没有 video_input 映射——"
                     f"参考视频不会注入，提交出去是空参考。普通动作引导请补 video_input；"
                     f"段间连续请显式 addguide: true 并把前一段视频接到 AddGuide 链。"
                     f"chain_input（上一段末帧图片）已废弃。")
            for fslot in ("first_frame", "last_frame"):
                if sc.get(fslot) and not (smap.get(fslot) or {}).get("node"):
                    fail(f"视频段 {sid} 有 {fslot}={sc.get(fslot)}，但当前 video_map 没有 {fslot} 映射——"
                         f"这张条件图会被静默忽略，提交出去等于没有首/尾帧锚定。"
                         f"给模板/工作流补 {fslot} 槽并映射，或检查 generation_strategy.mode。")
            if sc.get("addguide"):
                if engine != "comfyui":
                    fail(f"视频段 {sid} 写了 addguide: true，但当前引擎是 {engine}；"
                         f"Tela 没有 MiniMaxH3AddGuide：单一任务长镜头请用 "
                         f"render_strategy=windowed_long_video，跨 Job 同步音画延续才改用 ComfyUI。")
                addguide_errs = addguide_wiring_errors(sg(sc),
                                                       f"视频段 {sid}")
                if addguide_errs:
                    fail("；".join(addguide_errs))
            record_input_file_deps(deps, [*static_ref_paths, first_img, last_img, af, adf, *vref_paths, vf, *extra_vids])
            # Tela 0.6.x 参考修饰后缀（段级 ref_modifiers，与参考图顺序一一对应）：
            # 例如 "w0:prompt" = 只作用于窗口 0 + 纯提示参考；"0.92mp:prompt" = 面积上限 + 纯提示参考；
            # "match" / "max" 为 Tela 面积约束。只对 Tela 引擎生效，空位写 ""。
            ref_mods_raw = sc.get("ref_modifiers") or []
            if ref_mods_raw and engine != "tela":
                fail(f"视频段 {sid} 写了 ref_modifiers，但当前引擎是 {engine}：只有 Tela 0.6.x 的 --ref 支持这些后缀")
            if ref_mods_raw and not isinstance(ref_mods_raw, list):
                fail(f"视频段 {sid} 的 ref_modifiers 必须是数组，与参考图顺序一一对应")
            ref_mods = [str(x or "").strip().strip(":") for x in ref_mods_raw]
            if len(ref_mods) > len(ref_paths):
                fail(f"视频段 {sid} 的 ref_modifiers 有 {len(ref_mods)} 项，多于本段 {len(ref_paths)} 张参考图")
            if ref_mods and (tela_version or (0, 0, 0)) < (0, 6, 0) \
                    and any(any(t in m.lower() for t in ("prompt", "match", "max")) or m.lower().startswith("w")
                            for m in ref_mods):
                fail(f"视频段 {sid} 的 ref_modifiers 需要 Tela 0.6.0+：当前 {tela_version or '未知版本'}；"
                     "只有 :WxH / :Xmp 尺寸后缀在旧版可用")
            # 后缀规则（Tela 0.6.x）：:WxH / :Xmp / :match / :max / :w<spec> / :prompt，可组合。<Picture K>
            # 编号仍按 refs 顺序，后缀不改变编号。cli 通道由 tela_build 的 tela_split_ref 原样拆分再拼回。
            _tver = tuple(getattr(client, "tela_version", ()) or ())
            for _i, _m in enumerate(ref_mods):
                if _m and _i < len(ref_paths):
                    _toks = [t for t in _m.split(":") if t]
                    for _tok in _toks:
                        if not _TELA_REF_MOD_RE.match(_tok):
                            fail(f"视频段 {sid} 第 {_i + 1} 张参考图的 ref_modifiers 含非法修饰 {_tok!r}；"
                                 "只认 :WxH / :Xmp / :match / :max / :w<spec> / :prompt")
                    _p = str(ref_paths[_i])
                    _is_audio = Path(_p).suffix.lower() in (".wav", ".mp3", ".flac", ".ogg", ".m4a")
                    if _is_audio and any(t.lower() in ("prompt", "match", "max") or t.lower().startswith("w")
                                         for t in _toks):
                        fail(f"视频段 {sid} 第 {_i + 1} 张参考是音频：Tela 不接受音频的 :prompt / :match / :max / :w<spec>")
                    if _tver and _tver < (0, 6, 0) and any(
                            t.lower() in ("prompt", "match", "max") or t.lower().startswith("w") for t in _toks):
                        fail(f"视频段 {sid} 的 ref_modifiers={_m!r} 需要 Tela 0.6.0+（当前 "
                             f"{'.'.join(map(str, _tver))}）；旧版只认 :WxH / :Xmp")
            refs = [client.upload(p) for p in ref_paths]
            if engine == "tela" and any(ref_mods):
                if isinstance(client, TelaCliClient):
                    refs = [str(r) + (":" + ref_mods[i] if i < len(ref_mods) and ref_mods[i] else "")
                            for i, r in enumerate(refs)]
                else:
                    fail(f"视频段 {sid} 的 ref_modifiers 只在 Tela cli 通道生效；server 通道的 HTTP 请求不支持参考修饰后缀")
            if rr_doc and refs:
                smap = runtime_slot_mapping(smap, sc, refs)
            audio_name = None
            if af is not None:
                if engine == "tela":
                    audio_name = str(af)       # Tela 读本机文件：给绝对路径，由 TelaClient 暂存
                else:
                    if not input_dir or not input_dir.is_dir():
                        fail(f"视频段 {sid} 有音频，但 execution-policy.json 未配置有效的 "
                             f"comfy_input_dir（CF 的 input 目录），无法注入音频")
                    shutil.copy2(af, input_dir / af.name)
                    audio_name = af.name
                    # R6：确认运行实例真的看得见这个切片。
                    # 权威判据是 /view?type=input（按实例自己的 input 目录解析路径）；
                    # /object_info 的 options 只是建 schema 时的快照，有缓存，只作参考。
                    seen = client.input_has_file(audio_name)
                    if seen is False:
                        fail(f"视频段 {sid} 的音频切片 {audio_name} 已复制进 {input_dir}，"
                             f"但运行实例的 input 目录里没有它——comfy_input_dir 不是该实例真实读取的 "
                             f"input 目录")
                    if seen is None:
                        log(f"  提示：无法确认运行实例是否看得见 {audio_name}（/view 探测失败）")
                    else:
                        opts = instance_input_options(client, sg(sc),
                                                       (smap.get("audio_input") or {}).get("node"),
                                                       (smap.get("audio_input") or {}).get("field"))
                        if opts is not None and audio_name not in opts:
                            log(f"  提示：{audio_name} 不在实例的输入列表里（该列表有缓存，"
                                f"不影响本次提交）")
            driver_name = None
            if adf is not None:
                if not input_dir or not input_dir.is_dir():
                    fail(f"视频段 {sid} 有独立驱动音频，但 execution-policy.json 未配置有效的 "
                         f"comfy_input_dir（CF 的 input 目录），无法注入音频")
                shutil.copy2(adf, input_dir / adf.name)
                driver_name = adf.name
                seen = client.input_has_file(driver_name)
                if seen is False:
                    fail(f"视频段 {sid} 的独立驱动切片 {driver_name} 已复制进 {input_dir}，"
                         f"但运行实例的 input 目录里没有它——comfy_input_dir 不是该实例真实读取的 "
                         f"input 目录")
                if seen is None:
                    log(f"  提示：无法确认运行实例是否看得见 {driver_name}（/view 探测失败）")
                else:
                    opts = instance_input_options(client, sg(sc),
                                                   (smap.get("audio_driver_input") or {}).get("node"),
                                                   (smap.get("audio_driver_input") or {}).get("field"))
                    if opts is not None and driver_name not in opts:
                        log(f"  提示：{driver_name} 不在实例的输入列表里（该列表有缓存，"
                            f"不影响本次提交）")
                log(f"  {sid} 双音轨：成片音轨 {audio_name or '（无）'} / H3 独立驱动 {driver_name}")
            voice_ref_names = []
            if vref_paths:
                if engine == "tela":
                    voice_ref_names = [str(p) for p in vref_paths]
                else:
                    if not input_dir or not input_dir.is_dir():
                        fail(f"视频段 {sid} 有音色参考，但 execution-policy.json 未配置有效的 "
                             "comfy_input_dir（CF 的 input 目录），无法注入音色参考")
                    for vp in vref_paths:
                        vname = vp.name
                        if vname in (audio_name, driver_name):
                            fail(f"视频段 {sid} 的音色参考 {vname} 与现有音频重名，会互相覆盖；"
                                 "请使用不同文件名")
                        shutil.copy2(vp, input_dir / vname)
                        seen = client.input_has_file(vname)
                        if seen is False:
                            fail(f"视频段 {sid} 的音色参考 {vname} 已复制进 {input_dir}，"
                                 "但运行实例的 input 目录里没有它——comfy_input_dir 不是该实例真实读取的 input 目录")
                        voice_ref_names.append(vname)
                    log(f"  {sid} 音色参考（仅身份，不作音轨）：{', '.join(voice_ref_names)}")
            video_name = None
            chain_image = None
            guide_has_audio = False
            tela_vids = []
            if vf is not None:
                if not vf.is_file():
                    dep = dep_segment_id(sc.get("video_ref"))
                    if dep:
                        fail(f"视频段 {sid} 的续接依赖断点：段 {dep} 的产物 "
                             f"{sc.get('video_ref')} 不存在——先跑完段 {dep}，"
                             f"或把它一并纳入本次段范围")
                    fail(f"视频段 {sid} 的动作参考视频不存在：{vf}")
                if engine == "tela":
                    video_name = str(vf)       # 引导视频 / 续接源：TelaClient 按模板字段决定用法
                else:
                    dep = dep_segment_id(sc.get("video_ref"))
                    cim = (scene_map(sc) or {}).get("chain_input")
                    if isinstance(cim, dict) and cim.get("node"):
                        if sc.get("addguide") and dep:
                            fail(f"视频段 {sid} 写了 addguide: true，但 video_map 还在用 chain_input "
                                 f"（上一段末帧图片）。AddGuide 必须把前一段视频送进 video_input 的 "
                                 f"VHS_LoadVideo 链，不再抽末帧；旧 chain_last_frame / chain_input 需要迁移。")
                        fail(f"视频段 {sid} 的 chain_input（自动上一段末帧图片）已废弃："
                             f"需要身体状态时用 reference-map.per_segment.runtime_refs 显式截帧作普通参考；"
                             f"CF 跨 Job 连续长镜头用 addguide + video_input，"
                             f"Tela 同一任务长镜头用 render_strategy=windowed_long_video。"
                             f"旧工程按 references/generation-continuity-policy.md 迁移。")
                    if sc.get("addguide") and not dep:
                        fail(f"视频段 {sid} 写了 addguide: true，但 video_ref 不是本工程上一段产物"
                             f"（实际 {sc.get('video_ref')!r}）；AddGuide 只能接同一不中断镜头的前一段。")
                    if not input_dir or not input_dir.is_dir():
                        fail(f"视频段 {sid} 有动作参考视频，但 execution-policy.json 未配置有效的 "
                             f"comfy_input_dir（CF 的 input 目录），无法注入 ref_videos")
                    shutil.copy2(vf, input_dir / vf.name)
                    video_name = vf.name
                    # R6：同音频，探实例的 input 目录里看不看得见这个视频
                    if client.input_has_file(video_name) is False:
                        fail(f"视频段 {sid} 的动作参考视频 {video_name} 已复制进 {input_dir}，"
                             f"但运行实例的 input 目录里没有它——comfy_input_dir 不是该实例真实读取的 "
                             f"input 目录")
            if engine == "tela":
                # 动作参考（单条 video_ref 指向 ref_video / 或多条 video_refs）先归一再送：
                # Tela 没有 VHS_LoadVideo 那套加载参数，画布/帧率/裁切只能在这里补。
                vfield = str((smap.get("video_input") or {}).get("field") or "")
                guides = []
                if vf is not None and vf.is_file() and vfield.startswith("ref_video"):
                    guides.append(vf)
                guides += list(extra_vids)
                if guides:
                    # 参考视频输入统一限 10 秒：翻拍直传与动作迁移同一条上限，
                    # 先剪成合规片段再提交；超时不静默截掉后半段。
                    gframes = frames_from_seconds(sc.get("seconds", 10), cfg_defaults.get("fps", 24))
                    graph_now = sg(sc)
                    cap = tela_guide_capacity(graph_now)
                    gmode = str((smap or {}).get("guide_mode") or sc.get("guide_mode")
                                or cfg.get("guide_mode") or "single")
                    # 单条参考：默认只允许 1 条。多条不拼、不静默丢弃——先让用户选一条或拆段；
                    # 确认同一动作的连续片段要接成一条时才显式 guide_mode=concat。
                    # 单条参考视频硬上限 10 秒；多条仅在显式 slots / concat 选项下处理。
                    if len(guides) > 1 and gmode != "slots":
                        if gmode != "concat":
                            fail(f"视频段 {sid}：配了 {len(guides)} 条参考视频，当前 guide_mode={gmode!r} 只接 1 条。"
                                 "这是输入槽配置而非拆镜理由：多条引导视频各占一个槽请显式设 guide_mode=\"slots\"（受实际槽数限制），"
                                 "同一动作连续片段拼接请显式设 guide_mode=\"concat\"；是否调整镜头由导演决定")

                    try:
                        ver = client.version() if hasattr(client, "version") else ""
                    except Exception:
                        ver = ""
                    try:
                        guide_slots = tela_guide_binding_count(gmode, len(guides), cap, ver)
                    except ValueError as exc:
                        fail(f"视频段 {sid}：{exc}")
                    label_issues = guide_label_errors(sc.get("prompt"), guide_slots)
                    if label_issues:
                        fail(f"视频段 {sid}：" + "；".join(label_issues))
                    multi = guide_slots > 1
                    if multi:
                        # 0.4.36+ 单请求就能带多条 guide（<Video 1..K>）：不再拼，逐条归一后占 ref_video_0..K
                        amode = str((tela_graph_node(graph_now, "Tela 模板")[1].get("inputs") or {}).get("audio") or "")
                        if amode == "forced" and not audio_name:
                            fail(f"视频段 {sid}：模板 audio=forced 且配了 {len(guides)} 条引导视频，"
                                 f"Tela 要求这种组合必须另给一条独立音频（audio_input/ref_audio_0）。"
                                 f"要么给独立音频，要么把 audio 改成 generate/none，要么只留 1 条 guide")
                        tela_vids = []
                        for gi, gp in enumerate(guides):
                            one = BASE / "guides" / f"{sid}_guide{gi + 1}.mp4"
                            tela_vids.append(str(prepare_guide(
                                [gp], one, fps=cfg_defaults.get("fps") or 24,
                                width=guide_w,
                                height=guide_h,
                                frames=gframes,
                                nth=sc.get("frame_step") or 1, max_seconds=CF_MAX_GUIDE_SECONDS)))
                        if vfield.startswith("ref_video"):
                            video_name = tela_vids[0]
                        log(f"  Tela {ver} 支持单请求多引导视频：{len(guides)} 条分别归一为 "
                            f"{', '.join(Path(v).name for v in tela_vids)}（各 {gframes} 帧）")
                    else:
                        prepared = prepare_guide(
                            guides, BASE / "guides" / f"{sid}_guide.mp4",
                            fps=cfg_defaults.get("fps") or 24,
                            width=guide_w, height=guide_h,
                            frames=gframes,
                            nth=sc.get("frame_step") or 1, max_seconds=CF_MAX_GUIDE_SECONDS)
                        tela_vids = [str(prepared)]
                        if vfield.startswith("ref_video"):
                            video_name = str(prepared)
                        if len(guides) > 1:
                            log(f"  guide_mode=concat（显式）：{len(guides)} 段参考"
                                f"已按顺序拼成 1 条 → {Path(prepared).name}")
                        else:
                            log(f"  参考视频已归一为 {Path(prepared).name}"
                                f"（{gframes} 帧 / {guide_w}×{guide_h}"
                                f" / {cfg_defaults.get('fps', 24)}fps）")
            if extra_vids and engine != "tela":
                if not input_dir or not input_dir.is_dir():
                    fail(f"视频段 {sid} 有多个引导视频，但 execution-policy.json 未配置有效的 "
                         f"comfy_input_dir（CF 的 input 目录）")
                # CF 端有没有 guide 槽完全看用户工作流：没有映射或字段不存在就明确报错，
                # 不能把文件复制进去当成功（那会静默丢动作参考）。
                vmap = scene_map(sc).get("video_input")
                vss = scene_map(sc).get("video_input_slots")
                if not vmap and not (isinstance(vss, list) and vss):
                    fail(f"视频段 {sid} 配了 video_refs，但工作流既没有 video_input 也没有 "
                         f"video_input_slots 映射——H3 Ref2VA 的 ref_videos 是 IMAGE 帧序列槽，"
                         f"必须先加 LoadVideo 之类的加载节点把帧喂到 ref_videos.ref_video_k，"
                         f"再在 video_map 里指向它；或者改用 Tela 引擎")
                if vmap:
                    resolve_node(sg(sc), vmap, f"视频段 {sid} 的 video_input")
                gmode = str((scene_map(sc) or {}).get("guide_mode") or sc.get("guide_mode")
                            or cfg.get("guide_mode") or "single")
                # 与 Tela 同一条规则：默认只允许 1 条参考视频；多条不静默拼接，
                # 除非显式 guide_mode=concat 且合计 ≤10 s。
                if len(extra_vids) > 1:
                    if gmode == "slots":
                        fail(f"视频段 {sid}：guide_mode=slots 且配了 {len(extra_vids)} 条引导视频；"
                             f"当前 CF 工作流 slots 约束只接了 1 个引导槽。请在工作流确认可增加槽位后扩展，"
                             f"或由导演决定是否保留多参考输入；启动器/Runner 不自动改动镜头结构")
                    if gmode != "concat":
                        fail(f"视频段 {sid}：配了 {len(extra_vids)} 条参考视频，当前 guide_mode={gmode!r} 只接 1 条"
                             f"（单条 ≤{CF_MAX_GUIDE_SECONDS:g} s）。多槽输入请设 guide_mode=\"slots\"（受实际工作流槽位限制），"
                             f"连续片段拼接设 guide_mode=\"concat\"（合计 ≤{CF_MAX_GUIDE_SECONDS:g} s）")
                    total = guide_total_seconds(extra_vids)
                    if total is None or total > CF_MAX_GUIDE_SECONDS:
                        fail(f"视频段 {sid}：guide_mode=concat 但 {len(extra_vids)} 段参考合计"
                             f"{'读不到时长' if total is None else f'{total:.1f}s'}，"
                             f"超过单条 {CF_MAX_GUIDE_SECONDS:g} s 上限——先剪短或拆段")
                tela_vids = []
                gframes = guide_frames(sc.get("seconds", 10), cfg_defaults.get("fps", 24))
                # CF 侧也先归一（24fps / 本段画布 / 帧数），始终只占 1 个 ref_video 槽。
                prepared = prepare_guide(
                    list(extra_vids), BASE / "guides" / f"{sid}_guide.mp4",
                    fps=cfg_defaults.get("fps") or 24,
                    width=guide_w, height=guide_h,
                    frames=gframes,
                    nth=sc.get("frame_step") or 1)
                shutil.copy2(prepared, input_dir / prepared.name)
                tela_vids = [prepared.name]
                guide_has_audio = bool(tela_probe_video(prepared)[2])
                if len(extra_vids) > 1:
                    log(f"  CF guide_mode=concat（显式）：{len(extra_vids)} 段参考"
                        f"已拼成 1 条 → {prepared.name}（{gframes} 帧）")
                else:
                    log(f"  CF 参考视频已归一 → {prepared.name}（{gframes} 帧，≤10 s）")
            # 指纹只含本段真正使用的输入（P1-04/T13/T14）；API 与映射按段计算。
            # 清晰度降档后 cfg_defaults 改变 → 指纹随之改变，旧失败产物不会被误复用。
            def _scene_fp():
                swf_hash, smap_hash = scene_hashes(sc)
                return _fp({"wf": swf_hash, "map": smap_hash,
                      "prompt": sc.get("prompt"), "seconds": sc.get("seconds"),
                      "seed": sc.get("seed", cfg_defaults.get("seed")),
                      "w": cfg_defaults.get("width"), "h": cfg_defaults.get("height"),
                      "ar": cfg_defaults.get("aspect_ratio"), "mp": cfg_defaults.get("megapixels"),
                      "align": cfg_defaults.get("align"), "fps": cfg_defaults.get("fps"),
                      "refs": [sha256_file(p) for p in ref_paths],
                      "pins": sc.get("pins"), "keyframe_until": sc.get("keyframe_until"),
                      "first_frame": sha256_file(first_img) if first_img else None,
                      "last_frame": sha256_file(last_img) if last_img else None,
                      "audio": sha256_file(af) if af else None,
                      "audio_driver": sha256_file(adf) if adf else None,
                      "voice_refs": [sha256_file(p) for p in vref_paths] or None,
                      "video_refs": [sha256_file(p) for p in extra_vids] or None,
                      "video_ref": sha256_file(vf) if vf is not None else None,
                      "params": scene_param_hash(sc),
                      **({"extend": bridge, "extend_sha256": sha256_file(client.extend_source)} if bridge else {}),
                      **({"guide_tail": 2} if sc.get("addguide") else {}),
                      **({"window_plan": tela_plan} if engine == "tela" else {}),
                      **({"window_plan": cf_windows} if cf_windows else {}),
                      **({"sparse_attention": cf_sparse} if cf_sparse else {}),
                      **({"guide_processing": {
                          "mode": str(smap.get("guide_mode") or sc.get("guide_mode") or cfg.get("guide_mode") or "single"),
                          "source_start": sc.get("source_start") or 0,
                          **({"clip_start_frame": 0} if engine != "tela" and extra_vids and sc.get("source_start") else {}),
                          "frame_step": sc.get("frame_step") or 1,
                          "guide_has_audio": guide_has_audio,
                          "normalized_inputs": len(tela_vids),
                          **({"guide_prompt_policy": "authored-v2"} if engine == "tela" and
                             (len(extra_vids) > 1 or (extra_vids and vf is not None)) else {}),
                      }} if vf is not None or extra_vids else {})})
            fp = _scene_fp()
            target = sc.get("file") or f"segments/{sid}.mp4"
            # P0-04：视频任务只接受 SaveVideo 的 videos 产物；工作流用 SaveVideo 保证
            # 产物键统一（VHS_VideoCombine 的 gifs 键不在接受范围，绝不回退 images）
            kinds = ("videos",)
            # Submit the authored prompt; real guide labels were validated before normalization.
            s_prompt = sc.get("prompt", "")
            history_key = None
            if engine == "tela" and isinstance(client, TelaCliClient):
                host = tw.probe()
                rec = tw.advise(host, cfg_defaults, {**sc, "video_ref": bool(vf)},
                                pr.requirements_for_graph(sg(sc), engine), "cli",
                                cfg["engine_lock"].get("engine_version"), resource_policy)
                history_key = rec["history_key"]
                client.device_meter = tw.DevicePeak(host["gpu"]) if history_key else None
                client.render_elapsed = None
                log(f"{sid} 显存复核 {host['gpu']} / {rec['basis']} / {rec['action']}，沿用已审核窗口")

            def feedback(outcome):
                if history_key and not LAST_RUN_SKIPPED and client.render_elapsed is not None:
                    try:
                        tw.record(history_key, tela_plan, outcome, client.render_elapsed,
                                  host["gpu"]["free_mb"], client.device_meter.peak)
                    except (OSError, KeyError) as exc:
                        log(f"显存经验记录未写入 {exc}")

            fb_used = 0
            retry_flag = args.retry_failed
            cur_res = active_res
            while True:
                try:
                    p = run_one("scene:" + sid, graph=run_graph,
                            mapping=smap, client=client,
                            state=state, fingerprint=fp, target=target, prompt=s_prompt,
                            seed=sc.get("seed", cfg_defaults.get("seed", 336)),
                            seconds=sc.get("seconds", 10), refs=refs, audio=audio_name,
                            audio_driver=driver_name,
                            voice_refs=voice_ref_names or None,
                            audio_source=str(af) if af is not None else None,
                            audio_driver_source=str(adf) if adf is not None else None,
                            source_video=video_name, video_refs=tela_vids or None,
                            chain_image=chain_image, first_frame=first_img,
                            last_frame=last_img, guide_has_audio=guide_has_audio,
                            pins=sc.get("pins"), keyframe_until=sc.get("keyframe_until"),
                            kinds=kinds, node_key="video_output", addguide=sc.get("addguide", False),
                            retry_failed=retry_flag, protect_existing=protect_existing, force=args.force_rerun,
                            frame_budget=((cfg.get("postprocess") or {}).get("segments") or {}).get(sid)
                            if ((cfg.get("postprocess") or {}).get("trim_to_target")
                                and not music_sync_requested and not bridge) else None,
                            run_id=run_id, deps=deps or None,
                            context_windows=cf_windows, sparse_attention=cf_sparse)
                    break
                except Exception as exc:
                    # 只有明确的资源不足才允许清晰度降档；且只有智能清晰度（allow_fallback）
                    # 才降档。固定值 / 测试模式 / 工作流固定尺寸绝不静默改 MP；模型缺失、
                    # 参数错误、工作流错误、服务断开同样原样失败。
                    is_oom = bool(getattr(client, "render_oom", False)) or rp.is_resource_error(str(exc))
                    if not is_oom:
                        feedback("error")
                        raise
                    nxt = (rp.next_fallback(cur_res.megapixels)
                           if cur_res is not None and cur_res.allow_fallback
                           and fb_used < rp.MAX_FALLBACK_RETRIES else None)
                    if nxt is None:
                        feedback("oom")
                        raise
                    fb_used += 1
                    _align = int(cfg_defaults.get("align") or (32 if engine == "tela" else 16))
                    _wh = rp.derive_size(nxt, cfg_defaults.get("aspect_ratio"), _align)
                    new_res = rp.ResolutionResult(
                        megapixels=nxt, width=_wh[0] if _wh else None,
                        height=_wh[1] if _wh else None,
                        source=cur_res.source, allow_fallback=True, tier=cur_res.tier)
                    log(f"视频段 {sid} 资源不足：智能清晰度自动降档 "
                        f"{cur_res.megapixels:g}MP → {nxt:g}MP 重试（{fb_used}/{rp.MAX_FALLBACK_RETRIES}）；"
                        "Prompt / Seed / FPS / 时长 / 参考 / 采样路线保持不变")
                    cur_res = new_res
                    cfg_defaults = scene_output_defaults(project_defaults, cur_res)
                    if _wh:
                        guide_w, guide_h = _wh
                    fp = _scene_fp()
                    retry_flag = True
                    continue
            if isinstance(client, TelaCliClient):
                client.storyboard = None
                client.emit_latent = False
                client.latent_target = None
            feedback("ok")
            if monitor and not LAST_RUN_SKIPPED:
                monitor.check(f"视频段 {sid}", p)
            outputs.append(p)
            delivery_p = p
            alignment_meta = None
            if p and Path(p).is_file():
                link_into_run(p, run_id)
            if job_alignment_mode and p and Path(p).is_file():
                target_alignment = alignment_targets.get(sid)
                ref_audio = BASE / str(sc.get("audio_file") or "")
                if target_alignment and target_alignment.get("frames", 0) > 0 and ref_audio.is_file():
                    aligned_dir = run_dir(run_id) / "aligned"
                    record_dir = run_dir(run_id) / "alignment"
                    aligned_path = aligned_dir / f"{sid}.mp4"
                    record_path = record_dir / f"{sid}.json"
                    rec = _jaa.align_and_retime_job(
                        p, ref_audio, aligned_path,
                        target_frames=int(target_alignment["frames"]),
                        fps=float(align_fps),
                        record_path=record_path, job_id=sid,
                    )
                    status = (rec.get("alignment") or {}).get("status")
                    al = rec.get("alignment") or {}
                    rt = rec.get("retiming") or {}
                    reason = al.get("error") or "；".join(rt.get("reasons") or [])
                    alignment_meta = {
                        "status": status,
                        "matched_events": al.get("matched_events"),
                        "confidence": al.get("confidence"),
                        "speed_min": rt.get("speed_min"),
                        "speed_max": rt.get("speed_max"),
                        "visual_review_required": bool(rt.get("visual_review_required")),
                        "reason": reason or None,
                        "record": _rel_to_base(record_path).as_posix() if record_path.is_file() else None,
                        "aligned_product": _rel_to_base(aligned_path).as_posix()
                        if status == "aligned" and aligned_path.is_file() else None,
                        "used_for_delivery": bool(job_alignment_mode and alignment_ok
                                                  and status == "aligned" and aligned_path.is_file()),
                    }
                    if status == "aligned" and aligned_path.is_file():
                        delivery_p = aligned_path
                        log(f"{sid} Job 音频校准完成：{rt.get('speed_min')}–{rt.get('speed_max')}×，"
                            f"{rt.get('output_frames')} 帧/{rt.get('fps')}fps"
                            + ("，需画面复核" if rt.get("visual_review_required") else ""))
                    else:
                        alignment_ok = False
                        alignment_meta["used_for_delivery"] = False
                        log(f"{sid} Job 音频校准未执行，保留原片：{status}"
                            + (f"（{reason}）" if reason else ""))
                else:
                    alignment_ok = False
                    log(f"{sid} Job 音频校准跳过：缺少音乐切片或目标帧数")
            delivery_outputs.append(delivery_p)
            _done_state = state.entry("scene:" + sid, fp) or {}
            run_segments.append({"id": sid, "fingerprint": fp, "product": str(p),
                                  "delivery_product": str(delivery_p),
                                  "generation_facts": media_facts(p),
                                  "delivery_facts": media_facts(delivery_p),
                                  "resolution": (cur_res.as_dict() if cur_res is not None else None),
                                  "audio_alignment": alignment_meta,
                                  "render_strategy": sc.get("render_strategy"),
                                  "window_plan": sc.get("window_plan"),
                                  "request_evidence": _done_state.get("request_evidence"),
                                  "output_sha256": _done_state.get("output_sha256"),
                                  "skipped": bool(LAST_RUN_SKIPPED)})
            # R3：段间休息——只数本次真正提交并等待的段。跳过已完成段不推进计数：
            # 重启续跑时若把跳过段也算进去，第一段刚跳过就会触发休息（2026-12-06 实测）。
            rest_every = runtime["rest"]["every"]
            if rest_every and not LAST_RUN_SKIPPED:
                done_since_rest += 1
                if done_since_rest >= rest_every and sc_idx + 1 < len(scenes):
                    rest_no += 1
                    take_rest(client, engine, runtime["rest"]["minutes"], rest_no, sid)
                    done_since_rest = 0

    merged_ready = False
    merged_rel = None
    upscale_meta = None
    subtitle_meta = None
    trim_meta = None
    trim_plan = None
    if outputs and not args.only_assets:
        _task_update(phase="merge")
        if len(scenes) != total_scenes:
            log(f"注意：本次只跑了 {len(scenes)}/{total_scenes} 段，"
                f"合并产物只含选中的这几段")
        delivery = delivery_scope(cfg, scenes)
        merged_path = BASE / delivery["target"]
        if len(outputs) != len(scenes) or not all(Path(p).is_file() for p in outputs):
            fail("合并前核对失败：产物与本次选段不一致")
        if len(delivery_outputs) != len(scenes) or not all(Path(p).is_file() for p in delivery_outputs):
            fail("合并前核对失败：校准后的交付分段不完整")
        has_extend = engine == "tela" and any(sc.get("extend_from") for sc in scenes)
        # Dance music sync owns delivery via Job alignment / music master;
        # never reactivate a legacy trim budget from an older project config.
        trim_plan = None if (has_extend or job_alignment_mode or music_sync_requested) else delivery_trim_plan(cfg, scenes)
        trim_tmp = None
        merge_outputs = delivery_outputs if (job_alignment_mode and alignment_ok) else outputs
        music_master = music_sync_requested
        master_replaces_audio = music_master and (BASE / "task" / "cuts_manifest.json").is_file()
        if performance and len(scenes) == total_scenes and job_alignment_mode and not alignment_ok:
            fail("音频校准未通过，不能按设计时间轴叠加表演声音")
        try:
            if trim_plan:
                _task_update(phase="trim")
                trim_tmp = tempfile.TemporaryDirectory(prefix="h3-trim-")
                merge_outputs = trim_delivery_segments(
                    outputs, trim_plan, Path(trim_tmp.name),
                    guard_audio_cut=not master_replaces_audio,
                )
            if music_master and (not job_alignment_mode or alignment_ok):
                merged_ready = merge_music_master(
                    merge_outputs, merged_path, scenes, cfg, tela=engine == "tela",
                    performance=performance if len(scenes) == total_scenes else None)
            elif music_master:
                # A Job whose audio alignment was unreliable must not be forced
                # through the music-span trim either; keep its real picture and
                # let the director review the unreconciled preview.
                log("Job 音频校准未全部通过：跳过音乐母带强制对齐，按原生分段合片")
                if has_extend:
                    merged_ready = concat_extended(merge_outputs, merged_path, scenes, all_scenes)
                else:
                    merged_ready = make_concat(merge_outputs, merged_path, tela=engine == "tela")
            elif has_extend:
                merged_ready = concat_extended(merge_outputs, merged_path, scenes, all_scenes)
            else:
                merged_ready = make_concat(merge_outputs, merged_path, tela=engine == "tela")
        finally:
            if trim_tmp:
                trim_tmp.cleanup()
        if merged_ready:
            _plan_path = BASE / "task/execution-plan.json"
            if _plan_path.is_file():
                import source_timeline as _stl
                _mfps, _mframes, _ = tela_probe_video(merged_path)
                _audio = next((s for s in _merge_streams(merged_path)[0] if s.get("codec_type") == "audio"), None)
                _edl_issues = _stl.delivery_merge_issues(
                    load_json(_plan_path), [sc.get("id") for sc in scenes],
                    fps=_mfps, frames=_mframes, audio_seconds=_audio.get("duration", "unknown") if _audio else None,
                    seconds=(_mframes / _mfps if _mframes and _mfps else None),
                    full_scope=(len(scenes) == total_scenes),
                    native_duration=(trim_plan is None))
                if _edl_issues:
                    fail("成片与执行计划 EDL 不一致：" + "；".join(
                        f"{i['code']}: {i['reason']}" for i in _edl_issues))
                if len(scenes) == total_scenes:
                    log(f"EDL 成片核对通过：{_mframes} 帧 / {_mfps:g}fps")
        if merged_ready and trim_plan:
            rate, got_frames, _ = tela_probe_video(merged_path)
            if rate != int(trim_plan["fps"]) or got_frames != int(trim_plan["frames"]):
                fail(f"分段裁切后合并帧数不符：期望 {trim_plan['frames']} 帧/{trim_plan['fps']}fps，"
                     f"实际 {got_frames} 帧/{rate}fps")
            trim_meta = {
                "status": "trimmed",
                "mode": "per_segment",
                "source_file": _rel_to_base(merged_path).as_posix(),
                "output_rel": _rel_to_base(merged_path).as_posix(),
                **{k: v for k, v in trim_plan.items() if k != "segments"},
                "segments": trim_plan["segments"],
            }
        if merged_ready and performance and len(scenes) == total_scenes and not master_replaces_audio:
            try:
                rate, _, _ = tela_probe_video(merged_path)
                durations = ([s["frames"] / trim_plan["fps"] for s in trim_plan["segments"]]
                             if trim_plan else [(s.get("delivery_facts") or {}).get("duration")
                                                for s in run_segments])
                performance_audio.check_performance_clock(performance, durations, rate)
                performance_audio.mix_performance(BASE, merged_path, performance)
            except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                fail(f"表演声音交付失败: {exc}")
        if not merged_ready and (upscale_settings or subtitle_enabled(cfg)):
            fail("合并未完成，无法执行后续超分或字幕处理")
    if merged_ready:
        final_path = merged_path
        if upscale_settings:
            _task_update(phase="upscale")
            upscale_meta = run_upscale_stage(merged_path, upscale_settings, policy, client)
            upscale_meta["merged_file"] = _rel_to_base(merged_path).as_posix()
            upscale_meta["output_rel"] = _rel_to_base(Path(upscale_meta["output"])).as_posix()
            final_path = Path(upscale_meta["output"])
        if subtitle_enabled(cfg):
            _task_update(phase="subtitles")
            effective_delivery_outputs = (delivery_outputs if (not job_alignment_mode or alignment_ok)
                                           else outputs)
            subtitle_meta = apply_subtitles(cfg, scenes, effective_delivery_outputs, final_path)
            if subtitle_meta.get("status") == "burned" and subtitle_meta.get("output"):
                final_path = BASE / subtitle_meta["output"]
        link_into_run(final_path, run_id)
        merged_rel = _rel_to_base(final_path).as_posix()
    if job_alignment_mode and not alignment_ok:
        for seg in run_segments:
            seg["delivery_product"] = seg.get("product")
            seg["delivery_facts"] = seg.get("generation_facts")
            if isinstance(seg.get("audio_alignment"), dict):
                seg["audio_alignment"]["fallback"] = "raw_outputs"
                seg["audio_alignment"]["used_for_delivery"] = False
    alignment_summary = build_alignment_summary(
        run_segments,
        job_alignment_mode=job_alignment_mode,
        alignment_ok=alignment_ok,
        job_alignment_expected=job_alignment_expected,
        alignment_problems=alignment_problems,
        alignment_skip_reason=alignment_skip_reason)
    write_run_manifest(run_id, engine, cfg, run_segments, merged_rel,
                       upscale=upscale_meta, subtitles=subtitle_meta, trim=trim_meta,
                       audio_alignment=alignment_summary)
    if run_segments:
        import engine_request_evidence as ere
        proof = ere.verify_run_evidence(BASE, run_id)
        if not proof["ok"]:
            fail("请求证据不完整，不能交付 " + " | ".join(proof["issues"]))
    if merged_ready and merged_rel:
        receipt = BASE / "task/last-run.json"
        last = load_json(receipt)
        if last.get("execution") != json.loads(json.dumps(plan, default=str)):
            fail("执行期间 last-run.json 已变化，拒绝签发交付记录")
        if groups and last["delivery"]["scope"] == "full":
            check_execution_snapshot(*plan_snapshot[:2])
            effective_export_outputs = (delivery_outputs if (not job_alignment_mode or alignment_ok)
                                        else outputs)
            last["delivery"]["episodes"] = export_episodes(
                final_path, groups, cfg,
                segment_outputs=None if trim_plan or performance.get("cues") else effective_export_outputs)
        last["delivery"].update(
            run_id=run_id, status="merged", file=merged_rel, sha256=sha256_file(final_path),
            audio_alignment=alignment_summary)
        _atomic_write_text(receipt, json.dumps(last, ensure_ascii=False, indent=2))
    _task_update(state="completed", phase="done")
    log(f"Run 清单：{RUNS_DIRNAME}/{run_id}/run.json")
    if not args.only_assets and len(scenes) != total_scenes:
        log(f"局部运行结束，不能交付全片。预览：{merged_rel or '未合并'}。"
            "请清除段范围，按全段运行以复核指纹、复用有效段并重新合成。")
    else:
        log("生成结束。成片仍需 film-review 和 task advance 最终验收。")
    # R4：完成后关机——默认关；只在全部目标段成功 + 合并产物就绪后触发
    if runtime["shutdown"]["enabled"]:
        if not merged_ready:
            log("已跳过自动关机：本次没有生成合并产物（合并产物未就绪）")
        else:
            log(f"关机开关来源：{rt_sources['shutdown']}")
            schedule_shutdown(runtime["shutdown"]["delay_s"])


if __name__ == "__main__":
    try:
        if "--help" in sys.argv or "-h" in sys.argv:
            runner_parser().parse_args()
            sys.exit(0)
        # The internal marker only suppresses recursive preflight for the
        # read-only --check child launched by h3av.  Public Runner launches
        # (and any real generation) always pass through control-layer preflight.
        internal_check = "--_h3av-preflighted" in sys.argv and "--check" in sys.argv
        if not internal_check:
            verify_skill_preflight()
        bootstrap_environment()
        main()
    except TaskStopped:
        log("收到停止请求：已在段边界退出，当前段产物保留")
        _task_update(state="cancelled", phase="done")
        sys.exit(130)
    except Exception as e:
        log(f"流水线中止：{type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        _task_update(state="failed", phase="done", error=str(e))
        sys.exit(1)
