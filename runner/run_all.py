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

意图由 AI 判断并写进 project.json 的 mode（dance / drama）；缺失时脚本按素材特征推断。
工作流永远是用户自带的 API 参数模板——节点执行交给 ComfyUI HTTP 服务端。
"""
from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import json
import mimetypes
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE_FILE = BASE / ".run_state.json"
LOG_FILE = BASE / "run.log"
POLICY_FILE = BASE / "execution-policy.json"


def log(msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def fail(msg: str) -> None:
    log("ERROR " + msg)
    raise RuntimeError(msg)


# ---- 环境自举（必须在任何第三方导入之前；本脚本自身只用标准库） ----
def bootstrap_environment() -> None:
    if sys.version_info < (3, 9):
        fail("需要 Python 3.9+，当前 " + sys.version.split()[0])
    if os.environ.get("H3AV_BOOTSTRAP_DONE") == "1":
        return
    venv = BASE / ".venv"
    vpy = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    try:
        if not vpy.exists():
            log("创建项目虚拟环境 .venv ...")
            import venv as _venv
            _venv.create(str(venv), with_pip=True)
    except Exception as e:
        fail(f"创建 .venv 失败（不修改系统 Python）：{e}")

    # 只安装实际需要的依赖；基础与 ASR 分开，版本固定由 requirements 文件决定
    def _deps(path):
        if not path.is_file():
            return []
        return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.lstrip().startswith("#")]

    need_asr = False
    cfg = BASE / "project.json"
    if cfg.is_file():
        try:
            doc = json.loads(cfg.read_text(encoding="utf-8"))
            need_asr = bool(doc.get("asr")) and not any(
                s.get("lyrics_file") for s in (doc.get("scenes") or []))
        except Exception:
            pass
    for req, needed, tag in ((BASE / "requirements-runner.txt", True, "runner"),
                             (BASE / "requirements-asr.txt", need_asr, "ASR")):
        pkgs = _deps(req)
        if not needed or not pkgs:
            continue
        stamp = BASE / f".deps_{tag}.stamp"
        digest = hashlib.sha256(req.read_bytes()).hexdigest()
        if stamp.is_file() and stamp.read_text(encoding="utf-8").strip() == digest:
            continue
        log(f"安装 {tag} 依赖：{', '.join(pkgs)}（项目 .venv，不碰系统 Python）")
        r = subprocess.run([str(vpy), "-m", "pip", "install", "-r", str(req)],
                           capture_output=True, text=True)
        (BASE / f".pip_{tag}.log").write_text(r.stdout + "\n" + r.stderr, encoding="utf-8")
        if r.returncode != 0:
            fail(f"{tag} 依赖安装失败：{r.stderr[-1200:]}"
                 f"（完整日志：{BASE / f'.pip_{tag}.log'}）；停止提交任务")
        stamp.write_text(digest, encoding="utf-8")

    # 切到项目 .venv 解释器（标记防重入）
    if Path(sys.executable).resolve() != vpy.resolve():
        env = os.environ.copy()
        env["H3AV_BOOTSTRAP_DONE"] = "1"
        log("切换到项目 .venv 解释器")
        os.execve(str(vpy), [str(vpy), str(Path(__file__).resolve())] + sys.argv[1:], env)


# ---- UI→API 通用转换（用户发错工作流格式时自动纠正） ----
# ---- UI→API 通用转换器（自 h3_shared/workflow_convert.py）----

import json
from typing import Any

SKIP_TYPES = ("MarkdownNote", "Note")
WIDGET_TYPES = ("INT", "FLOAT", "STRING", "COMBO", "BOOLEAN", "NUMBER")
OUTPUT_CLASSES = ("SaveVideo", "SaveImage", "VHS_VideoCombine", "SaveAUDIO",
                  "SaveWEBM", "SaveAnimatedWEBP", "SaveAnimatedPNG")
# UI 专用 widget（按钮/分隔条/预览/前端种子控制），前端 API 导出也不包含它们
UI_ONLY_WIDGETS = ("divider", "➕", "🎲", "upload", "videopreview",
                   "control_after_generate", "USE_LAST_SEED")


def _is_ui_only_widget(name: str) -> bool:
    if "HeaderWidget" in name:
        return True
    return name.startswith(UI_ONLY_WIDGETS)


def _restore_named_widgets(node: dict, inputs: dict) -> list[str]:
    """纯 widget 节点（widget 未转连线、无 inputs 条目）的值不会被上面循环发出，
    服务端会落到类默认值——UNET/CLIP/VAE 文件名、LoRA 清单、prompt 全丢。
    按前端导出语义补回 widgets_values_named 里缺失的键；已连线/已发出的键不动。
    与 tools/workflow-tools/ui_to_api.py 保持一致（tests/test_runner_ui_to_api.py 校验）。"""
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
                    or node.get("type") in SKIP_TYPES or node.get("mode") == 4:
                continue
            fid = s.prefix + str(nid)
            entry = {"class_type": node.get("type"), "inputs": {}}
            wv = node.get("widgets_values") or []
            wv_dict = isinstance(wv, dict)   # 新版 ComfyUI：widget 按字段名索引（不是顺序）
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
                    v = wv.get(fname) if wv_dict else (wv[wi] if wi < len(wv) else None)
                    wi += 1
                    if v is not None:
                        entry["inputs"][fname] = v
            for k in _restore_named_widgets(node, entry["inputs"]):
                warns.append(f"{fid}.{k} 纯 widget 值已按 UI 底料补回：{str(entry['inputs'][k])[:60]}")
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
    # 断链检测：剪除后仍被存活节点引用的 id（典型 GetNode/SetNode）
    dangling = {}
    for k, node in api.items():
        for field, v in (node.get("inputs") or {}).items():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and v[0] not in api:
                dangling.setdefault(k, []).append(f"{field}→{v[0]}")
    for k, refs in sorted(dangling.items()):
        warns.append(f"[BROKEN REF] 节点 {k} 引用了转换后不存在的节点：{', '.join(refs[:8])}；"
                     f"常见于 GetNode/SetNode 全局虚拟节点，转换产物不可用，请让用户重导无虚拟节点的版本")
    # 虚拟节点残留：ComfyUI 服务端没有 GetNode/SetNode，残留会导致 POST /prompt 400
    VIRTUAL = {"GetNode", "SetNode", "Reroute", "Note", "MarkdownNote"}
    virtual = [k for k, n in api.items() if n.get("class_type") in VIRTUAL]
    if virtual:
        warns.append(f"[VIRTUAL NODE] 转换产物残留 {len(virtual)} 个 UI 专用/虚拟节点："
                     f"{', '.join(virtual[:8])}（如 GetNode/SetNode）；请让用户在 ComfyUI 里展开虚拟链路后重新导出")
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


def load_workflow(path):
    doc = load_json(path)
    if is_ui_format(doc):
        log(f"工作流是界面格式，自动转换：{path}")
        api, warns = ui_to_api(doc)
        for w in warns:
            log("  [工作流警告] " + w)
        if not any(v.get("class_type") in OUTPUT_CLASSES for v in api.values()):
            fail(f"工作流 {path} 转换后没有输出节点——请在 ComfyUI 里补保存节点后重导出")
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
    n = max(5, int(round(float(seconds) * float(fps))))
    if transform == "seconds_to_frames_17k5":
        n = max(5, round((n - 5) / 17) * 17 + 5)
    return n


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
    """比例+MP 推导最终宽高；显式 width/height 优先。返回 (w,h) 或 None。"""
    w, h = defaults.get("width"), defaults.get("height")
    if w and h:
        return int(w), int(h)
    ar = parse_aspect(defaults.get("aspect_ratio"))
    mp = defaults.get("megapixels")
    if not ar or not mp or float(mp) <= 0:
        return None
    a = max(1, int(align or 16))
    rw, rh = float(ar[0]) / float(ar[1]), float(mp) * 1_000_000
    w = max(a, int(round((rh * rw) ** 0.5 / a) * a))
    h = max(a, int(round((rh / rw) ** 0.5 / a) * a))
    return w, h


def render(graph, mapping, *, prompt=None, seed=None, seconds=None,
           width=None, height=None, fps=24, refs=None, audio=None, source_video=None, **output_cfg):
    g = copy.deepcopy(graph)
    defaults = {"prompt": prompt, "seed": seed, "seconds": seconds,
                "width": width, "height": height, "fps": fps, "audio": audio,
                "source_video": source_video}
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
    for key, spec in (mapping or {}).items():
        if key.endswith("_output") or key.endswith("_input"):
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
            g[nid]["inputs"][field] = v
    # 音频：通过映射注入 CF input 目录里的文件名（需 execution-policy.comfy_input_dir）
    if audio and (mapping or {}).get("audio_input"):
        nid, field = resolve_node(g, mapping["audio_input"], "audio_input")
        g[nid]["inputs"][field or "audio"] = audio
    # 视频参考（motion_transfer）：动作迁移工作流把参考视频注入 H3 的 ref_videos.ref_video_0。
    # 视频必须先上传到 CF input 目录（与音频同机制），这里只写映射字段。
    vi = (mapping or {}).get("video_input")
    if vi and isinstance(vi, dict) and vi.get("node"):
        src = vi.get("source", "source_video")
        video_name = defaults.get(src) or defaults.get("source_video")
        if video_name:
            nid, field = resolve_node(g, vi, "video_input")
            g[nid]["inputs"][field or "ref_videos.ref_video_0"] = video_name
    if refs:
        im = (mapping or {}).get("image_input")
        if isinstance(im, dict) and im.get("node"):
            nid, field = resolve_node(g, im, "image_input")
            ph = im.get("placeholder_field")
            if ph and "{i}" in ph:
                # 多槽逐位注入：refs 逐槽填槽名（槽号从 start_index 起，默认 0），多余槽摘除
                start = int(im.get("start_index") or 0)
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
            li = [k for k, v in g.items() if v.get("class_type") == "LoadImage"]
            for i, nid in enumerate(li[:len(refs)]):
                g[nid]["inputs"]["image"] = refs[i]
            if len(refs) > len(li):
                fail(f"需要 {len(refs)} 张参考图，但工作流只有 {len(li)} 个 LoadImage；"
                     f"请在 image_input 里用 placeholder_field 指定多槽")
    return g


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
        self.timeout_s = float(timeout_s)
        self.poll_s = float(poll_s)
        self.client_id = uuid.uuid4().hex

    def _get(self, path, params=None, binary=False, timeout=60):
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.read() if binary else json.loads(r.read().decode("utf-8"))

    def _post(self, path, payload, headers=None):
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=body, method="POST",
                                     headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            fail(f"POST {path} 失败（HTTP {e.code}）："
                 f"{e.read().decode('utf-8', 'replace')[:1500]}")

    def health(self):
        try:
            self._get("/system_stats", timeout=3)
            return True
        except Exception:
            return False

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
        req = urllib.request.Request(self.base + "/upload/image", data=body, method="POST",
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                out = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            fail(f"上传失败 {fp.name}（HTTP {e.code}）："
                 f"{e.read().decode('utf-8', 'replace')[:800]}")
        if not out.get("name"):
            fail(f"上传 {fp.name} 后 CF 未返回文件名：{out}")
        return out["name"]

    def submit(self, graph):
        out = self._post("/prompt", {"prompt": graph, "client_id": self.client_id})
        if out.get("node_errors"):
            fail(f"CF 拒绝工作流（node_errors 原样透出）："
                 f"{json.dumps(out['node_errors'], ensure_ascii=False)[:1500]}")
        pid = out.get("prompt_id")
        if not pid:
            fail(f"CF 未返回 prompt_id：{json.dumps(out, ensure_ascii=False)[:800]}")
        return pid

    def history(self, pid):
        h = self._get(f"/history/{urllib.parse.quote(pid)}")
        if not h:
            return None
        return h.get(pid)          # 严格按请求的 prompt_id 取，绝不回退取第一条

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
                            fail(f"CF 队列和 history 都找不到 {pid}（可能 CF 重启过，任务已丢失）；"
                                 f"重跑脚本会自动重新提交该段")
                    except RuntimeError:
                        raise
                    except Exception:
                        pass
                if elapsed > self.timeout_s:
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
        POLICY_FILE.write_text(json.dumps(policy, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:
        log(f"（地址保存失败，不影响本次执行）：{e}")
    return chosen, ComfyClient(chosen)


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
                     f"请人工确认 CF /history 后删除 .run_state.json 再续跑")

    def save(self):
        tmp = STATE_FILE.with_suffix(".tmp")          # 原子替换（T15）
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, STATE_FILE)

    def entry(self, key, fp):
        e = self.data.get(key)
        return e if e and e.get("fingerprint") == fp else None

    def set(self, key, fp, status, **kw):
        self.data[key] = {"fingerprint": fp, "status": status,
                          "time": time.strftime("%Y-%m-%d %H:%M:%S"), **kw}
        self.save()


def make_concat(outputs, merged, target_fps=None):
    """合并分段视频。H3 各链路出片帧率可能不一致（首段 24fps / 续接 15.5fps），
    concat demuxer 直拼混参数流会产生非单调 DTS（播放卡死）。这里统一走
    concat filter：逐段 fps 归一到首段帧率后重编码；缺音轨的段自动补静音。"""
    if not outputs:
        fail("没有可合成的视频段")
    ff = shutil.which("ffmpeg")
    if not ff:
        log("未找到 ffmpeg：跳过合并（分段视频已交付）；安装 ffmpeg 并重跑即可")
        return False
    merged = Path(merged)
    merged.parent.mkdir(parents=True, exist_ok=True)

    def _probe(path):
        fp = shutil.which("ffprobe")
        if not fp:
            return None, True
        r = subprocess.run(
            [fp, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=r_frame_rate:format=duration",
             "-of", "json", str(path)], capture_output=True, text=True)
        fps = None
        try:
            st = json.loads(r.stdout or "{}").get("streams", [{}])[0]
            num, _, den = str(st.get("r_frame_rate", "24/1")).partition("/")
            fps = float(num) / float(den or 1) if den else float(num)
        except Exception:
            fps = None
        r2 = subprocess.run(
            [fp, "-v", "error", "-select_streams", "a:0",
             "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True)
        has_audio = "audio" in (r2.stdout or "")
        return fps, has_audio

    fps, _ = _probe(Path(outputs[0]))
    if not fps or fps <= 0:
        fps = 24.0
    if target_fps:
        fps = float(target_fps)
    fps = round(fps)

    inputs, chains, pairs = [], [], ""
    n_silent = 0
    for idx, p in enumerate(outputs):
        inputs += ["-i", str(p)]
        _, has_audio = _probe(Path(p))
        chains.append(f"[{idx}:v]fps={fps},format=yuv420p,setpts=PTS-STARTPTS[v{idx}]")
        if has_audio:
            chains.append(f"[{idx}:a]aresample=44100[a{idx}]")
            pairs += f"[v{idx}][a{idx}]"
        else:
            # 缺音轨的段补一路静音源（每段独立一路，输出仍带音轨）
            sid = len(outputs) + n_silent
            n_silent += 1
            inputs += ["-f", "lavfi", "-t", "3600", "-i", "anullsrc=r=44100:cl=stereo"]
            chains.append(f"[{sid}:a]atrim=0:3600,aresample=44100[a{idx}]")
            pairs += f"[v{idx}][a{idx}]"
    fc = ";".join(chains) + ";" + pairs + \
        f"concat=n={len(outputs)}:v=1:a=1[v][a]"
    r = subprocess.run([ff, "-y", *inputs, "-filter_complex", fc,
                        "-map", "[v]", "-map", "[a]",
                        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                        "-movflags", "+faststart", str(merged)],
                       capture_output=True, text=True)
    if r.returncode != 0 or not merged.is_file() or merged.stat().st_size < 1024:
        fail(f"ffmpeg 合成失败：{(r.stderr or '')[-1200:]}")
    log(f"合成视频完成：{merged}（{merged.stat().st_size} bytes，统一 {fps:g}fps 重编码）")
    return True


def _cap(caps, key, field=None):
    v = caps.get(key) or {}
    return v.get(field) if field else v


def check_capabilities(cfg, pre):
    """用户选项与工作流真实能力的一致性检查（P0）：不匹配必须在预检中指名，不静默替换。"""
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
    if mp is not None:
        if mp_values and float(mp) not in [float(x) for x in mp_values]:
            pre.append(f"清晰度 {mp}MP 不在工作流允许值 {mp_values} 中")
        elif mp_range:
            lo, hi = mp_range.get("min"), mp_range.get("max")
            if (lo is not None and float(mp) < float(lo)) or (hi is not None and float(mp) > float(hi)):
                pre.append(f"清晰度 {mp}MP 越界（工作流范围 {mp_range}）")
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


def write_capability_report(cfg, out, size):
    """生成用户能看懂的工作流能力清单（可调/固定/不明/不支持）。"""
    caps = cfg.get("capabilities") or {}

    def state(key, field=None):
        v = _cap(caps, key, field)
        if not isinstance(v, str):         # 缺失/未知/非字符串值一律如实标为「无法从工作流确认」
            return None
        return {"adjustable": "可调", "fixed": "固定", "supported": "支持",
                "unsupported": "不支持", "unknown": None}.get(v, v)

    def line(name, status, text):
        return f"| {name} | {status or '无法从工作流确认'} | {text} |"

    ar_values = _cap(caps, "aspect_ratio", "values") or []
    mp_values = _cap(caps, "megapixels", "values") or []
    fps_values = _cap(caps, "fps", "values") or []
    slots = caps.get("image_slots")
    maxsec = _cap(caps, "duration", "max_seconds")
    lines = [
        "# 工作流能力清单（用户可见）",
        "",
        "> 本清单由 project.json.capabilities 中的工作流真实约束生成；未提供或无法确认的项显示「无法从工作流确认」。",
        "> 不支持的选项不会展示为可执行；「创作建议」不是工作流能力。",
        "",
        "| 用户功能 | 状态 | 本次可用值 / 文案 |",
        "|---|---|---|",
        line("画幅比例", state("aspect_ratio", "status"),
             "、".join(ar_values) if ar_values else (out.get("aspect_ratio") or "由工作流固定或未确认")),
        line("清晰度", state("megapixels", "status"),
             ("、".join(str(x) for x in mp_values) + " MP") if mp_values
             else (f"{out.get('megapixels')} MP" if out.get("megapixels") else "由工作流固定或未确认")),
        line("帧率", state("fps", "status"),
             ("、".join(str(x) for x in fps_values) + "fps") if fps_values
             else (f"{out.get('fps', 24)}fps（当前规则默认）")),
        line("参考图片", f"支持 {slots} 槽" if isinstance(slots, int) else None,
             "槽位角色由 reference-map 定义；仅槽位数来自工作流"),
        line("音频输入", state("audio_input"), "是否可注入音乐/原音"),
        line("时长", state("duration", "status"), f"单段上限 {maxsec}s" if maxsec else "按工作流约束"),
        line("字幕", state("subtitles"), "当前 Runner 无字幕输出契约，不承诺字幕"),
        line("角色对白生成", state("dialogue_audio"), "仅确实有音频生成路径时开放"),
        "",
        "## 本次输出解析",
        "",
        f"- 发布用途/画幅档：{out.get('profile') or '未指定'}"
        f"（比例 {out.get('aspect_ratio') or '未指定'}）",
        f"- 清晰度档：{out.get('quality_profile') or '未指定'}"
        f"（{out.get('megapixels') or '固定宽高'}）",
        f"- 推导并对齐后的最终宽×高：{f'{size[0]}×{size[1]}' if size else '无法推导（工作流固定或未确认）'}",
        f"- FPS：{out.get('fps', 24)}（{_cap(caps, 'fps', 'status') or '未确认来源'}）",
        f"- 值来源：{json.dumps(out.get('sources') or {}, ensure_ascii=False)}",
        "",
    ]
    (BASE / "workflow-capability.md").write_text("\n".join(lines), encoding="utf-8")
    log("已生成用户可读能力清单：workflow-capability.md")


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
         "dialogue_lipsync": False}
    for k in f:
        v = (cfg.get("features") or {}).get(k)
        if isinstance(v, bool):
            f[k] = v
    return f


def run_one(key, *, graph, mapping, client, state, fingerprint, target,
            prompt, seed, seconds, refs, audio=None, source_video=None, kinds=("images",),
            node_key="image_output", retry_failed=False):
    target = Path(target)
    if not target.is_absolute():
        target = BASE / target
    e = state.entry(key, fingerprint)
    # 以实际产物文件为完成判据（状态文件丢失/损坏也能续传，不重复提交烧显存）
    if target.is_file() and target.stat().st_size > 512:
        if e and e.get("fingerprint") != fingerprint:
            log(f"跳过已完成 {key}（配置已变但产物仍在；要重跑请删该产物文件）")
        else:
            log(f"跳过已完成 {key}")
        return target
    if e and e["status"] == "unknown":
        fail(f"{key} 处于 unknown（提交结果不确定，禁止盲目重投）；"
             f"请查 CF /history 或手动确认后清理该状态")
    if e and e["status"] == "failed" and e.get("pre_submit") and not retry_failed:
        # 提交前失败（如 HTTP 400 模型未加载）：从未进 CF 队列，直接自动重试。
        log(f"{key} 上次在提交前失败（未进入 CF 队列），自动重试")
    elif e and e["status"] == "failed" and not retry_failed:
        # 传输层断连（本地等待进程被清理/网络抖动）不是确定性失败：
        # CF 侧若有该 prompt_id 的 history 则拒绝盲投；若无则允许自动重新提交。
        err = str(e.get("error", ""))
        transport = any(x in err for x in ("10054", "Connection", "connection", "remote host",
                                           "远程主机", "timed out", "timeout", "Timeout"))
        if not transport:
            fail(f"{key} 上次是确定性错误（{err[:160]}）——确认已修复后加 --retry-failed 重跑该段")
        old_pid = e.get("prompt_id")
        if old_pid and client.history(old_pid):
            fail(f"{key} 上次断线但 CF 仍有该任务（{old_pid}）——"
                 f"请等它跑完或人工确认后清理状态，避免重复提交")
        log(f"{key} 上次为传输层断连（{err[:80]}），CF 无该任务，自动重新提交")
    if e and e["status"] == "submitted" and e.get("prompt_id"):
        log(f"{key} 已提交，查询 /history 续等：{e['prompt_id']}")
        pid = e["prompt_id"]
    elif e and e["status"] == "intent":
        # 历史遗留的 intent（无 prompt_id = 提交未成功返回）：自愈重试，
        # 不再让用户手删 .run_state.json。新代码已保证 submit 失败写 failed，
        # 所以此分支只处理旧版本留下的状态。
        log(f"{key} 上次留在 intent（无 prompt_id），判定未成功提交，自动重试")
    else:
        g = render(graph, mapping, prompt=prompt, seed=seed, seconds=seconds,
                   refs=refs, audio=audio, source_video=source_video,
                   width=(cfg_defaults.get("width")), height=(cfg_defaults.get("height")),
                   fps=cfg_defaults.get("fps", 24),
                   **{k: cfg_defaults[k] for k in
                      ("aspect_ratio", "megapixels", "profile", "quality_profile", "align")
                      if k in cfg_defaults})
        # 提交意图与提交动作放进同一个 try：submit 失败时把 intent 收敛为
        # failed，绝不留下永久卡死的 intent（教训：HTTP 400 失败后 intent
        # 残留，禁止重投，用户只能手删 .run_state.json）。
        state.set(key, fingerprint, "intent")            # 先持久化提交意图
        try:
            pid = client.submit(g)                       # 再提交
        except Exception as ex:
            # pre_submit=True 表示从未进入 CF 队列，无重复提交风险 →
            # 下次直接自动重试，不需要用户记住 --retry-failed。
            state.set(key, fingerprint, "failed",
                      error="submit failed: " + str(ex)[:460], pre_submit=True)
            raise
        state.set(key, fingerprint, "submitted", prompt_id=pid)  # 再写回 id
        log(f"{key} 已提交：{pid}")
    try:
        outs = client.wait(pid)
        info = client.pick_output(outs, (mapping.get(node_key) or {}).get("node"), kinds=kinds)
        client.download(info, target, kind=kinds[0])
        state.set(key, fingerprint, "completed", file=str(target), prompt_id=pid)
        log(f"{key} 完成：{target}")
        return target
    except Exception as ex:
        state.set(key, fingerprint, "failed", error=str(ex)[:500], prompt_id=pid)
        raise


cfg_defaults = {}


def main():
    global cfg_defaults
    ap = argparse.ArgumentParser(description="H3 AutoVideo 单文件 Runner（舞蹈/短剧统一）")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--only-assets", action="store_true")
    ap.add_argument("--only-videos", action="store_true")
    ap.add_argument("--base-url")
    ap.add_argument("--no-interactive", action="store_true")
    ap.add_argument("--silent", action="store_true",
                    help="静默模式（等价 --no-interactive）：服务发现失败不询问；供 AI 直接启动")
    ap.add_argument("--retry-failed", action="store_true",
                    help="上次 failed 的段确认修复后允许重新提交")
    ap.add_argument("--config", default="project.json")
    args = ap.parse_args()
    if args.only_assets and args.only_videos:          # 互斥（T15/8.8）
        fail("--only-assets 与 --only-videos 互斥；同时给出将什么都不做")

    cfg = load_json(args.config)
    mode = detect_mode(cfg)
    features = resolve_features(cfg, mode)
    # output 是统一输出配置；只并入与渲染相关的键，避免 sources 等元数据污染指纹
    out_cfg = {k: v for k, v in (cfg.get("output") or {}).items()
               if k in ("aspect_ratio", "megapixels", "width", "height", "fps",
                        "align", "profile", "quality_profile") and v is not None}
    cfg_defaults = {**(cfg.get("defaults") or {}), **out_cfg}
    assets, scenes = cfg.get("assets") or [], cfg.get("scenes") or []
    img_map, vid_map = cfg.get("image_map") or {}, cfg.get("video_map") or {}
    if not assets and not scenes:
        fail("project.json 的 assets / scenes 都为空")
    if assets and (not img_map.get("prompt") or not img_map.get("image_output")):
        fail("image_map.prompt / image_map.image_output 映射不全")
    if scenes and (not vid_map.get("prompt") or not vid_map.get("video_output")):
        fail("video_map.prompt / video_map.video_output 映射不全")

    # 每段可用不同 API：scene.video_workflow / scene.video_map 覆盖顶层默认
    # 典型场景：单图段 / 双图变装段 / 参考视频段 / 带特殊开关或 LoRA 的段
    def scene_wf_path(sc):
        return sc.get("video_workflow") or cfg.get("video_workflow")

    def scene_map(sc):
        return sc.get("video_map") or vid_map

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
    for sc in scenes:
        g, mp = vid_graphs[scene_wf_path(sc)], scene_map(sc)
        for key, spec in mp.items():
            if isinstance(spec, dict) and ("node" in spec or key.endswith("_output")):
                resolve_node(g, spec, f"scene:{sc['id']}.video_map.{key}")

    # ---------- 提交前全量预检（P1-03）：一次收集所有错误，不跑到中途才报 ----------
    pre = []
    defined_assets = {a["id"] for a in assets}
    for a in assets:
        if not (a.get("prompt") or "").strip():
            pre.append(f"资产 {a['id']} prompt 为空")
        for r in a.get("refs") or []:
            if not (BASE / r).is_file():
                pre.append(f"资产 {a['id']} 参考图不存在：{r}")
    asset_paths = {}
    for a in assets:
        p = Path(a.get("file") or f"assets/{a.get('kind', 'asset')}/{a['id']}.png")
        asset_paths[a["id"]] = p if p.is_absolute() else BASE / p
    for sc in scenes:
        if args.only_assets:
            continue                     # 视频阶段本次不跑，跳过视频预检
        sid = sc["id"]
        smap = scene_map(sc)
        if not smap.get("prompt") or not smap.get("video_output"):
            pre.append(f"视频段 {sid} 的 video_map.prompt / video_output 映射不全")
        if not (sc.get("prompt") or "").strip():
            pre.append(f"视频段 {sid} prompt 为空")
        sec = sc.get("seconds")
        if sec is None or not (0.4 < float(sec) <= float(cfg.get("max_segment_seconds", 15))):
            pre.append(f"视频段 {sid} seconds={sec} 越界（(0.4, {cfg.get('max_segment_seconds', 15)}]）")
        for r in sc.get("ref_assets") or []:
            if r not in defined_assets:
                pre.append(f"视频段 {sid} 引用未定义资产 {r}")
            elif not asset_paths[r].is_file() and (args.only_videos or not assets):
                # 全量运行时资产会在本run先生成，不视为错误；仅在资产阶段被跳过时拦截
                pre.append(f"视频段 {sid} 引用资产 {r}，图片不存在（先跑资产阶段）")
        for rf in sc.get("ref_files") or []:
            if not (BASE / rf).is_file():
                pre.append(f"视频段 {sid} 参考图不存在：{rf}")
        if sc.get("audio_file") and not (BASE / sc["audio_file"]).is_file():
            pre.append(f"视频段 {sid} 音频不存在：{sc['audio_file']}")
    check_capabilities(cfg, pre)          # 用户选项 vs 工作流真实能力（P0）

    size = resolve_size(cfg_defaults, cfg_defaults.get("align", 16))
    write_capability_report(cfg, cfg_defaults, size)
    log(f"输出配置：比例={cfg_defaults.get('aspect_ratio') or '工作流固定/未指定'}"
        f" / MP={cfg_defaults.get('megapixels') or '固定宽高'}"
        f" / 最终宽高={f'{size[0]}×{size[1]}' if size else '无法推导'}"
        f" / FPS={cfg_defaults.get('fps', 24)}")
    if pre:
        fail("预检失败（" + str(len(pre)) + " 项）：\n  - " + "\n  - ".join(pre[:12]))

    log(f"意图={mode}；功能开关={json.dumps(features, ensure_ascii=False)}"
        f"；资产 {len(assets)} 项、视频 {len(scenes)} 段"
        f"（图 {len(img_graph or {})} 节点 / 视频 {len(vid_graphs)} 份 API、"
        f"{sum(len(g) for g in vid_graphs.values())} 节点）")
    if args.check:
        return

    noninteractive = args.silent or args.no_interactive
    server, client = discover_base_url(args.base_url, interactive=not noninteractive,
                                       project_server=cfg.get("server"))
    log("ComfyUI 服务：" + server)
    state = State()
    outputs = []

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

    if not args.only_videos:
        for a in assets:
            aid = a["id"]
            ref_files = [BASE / r for r in (a.get("refs") or [])]
            fp = _fp({"wf": wf_hash, "map": map_hash,
                      "prompt": a.get("prompt"), "seed": a.get("seed", cfg_defaults.get("seed")),
                      "w": cfg_defaults.get("width"), "h": cfg_defaults.get("height"),
                      "ar": cfg_defaults.get("aspect_ratio"), "mp": cfg_defaults.get("megapixels"),
                      "align": cfg_defaults.get("align"), "fps": cfg_defaults.get("fps"),
                      "refs": [sha256_file(p) for p in ref_files if Path(p).is_file()]})
            target = a.get("file") or f"assets/{a.get('kind', 'asset')}/{aid}.png"
            # 资产参考图与视频段一致：必须上传到 CF input（本地路径远端不可见）
            ref_uploads = [client.upload(p) for p in ref_files] if ref_files else None
            run_one("asset:" + aid, graph=img_graph, mapping=img_map, client=client,
                    state=state, fingerprint=fp, target=target, prompt=a.get("prompt", ""),
                    seed=a.get("seed", cfg_defaults.get("seed", 336)), seconds=None,
                    refs=ref_uploads, kinds=("images",), node_key="image_output",
                    retry_failed=args.retry_failed)

    if not args.only_assets:
        asset_files = {}
        for a in assets:
            p = asset_paths[a["id"]]
            if p.is_file():
                asset_files[a["id"]] = p
        input_dir = None
        policy = json.loads(POLICY_FILE.read_text(encoding="utf-8")) if POLICY_FILE.is_file() else {}
        if policy.get("comfy_input_dir"):
            input_dir = Path(policy["comfy_input_dir"])
        for sc in scenes:
            sid = sc["id"]
            ref_paths = [asset_files[r] for r in (sc.get("ref_assets") or [])] \
                + [BASE / p for p in (sc.get("ref_files") or [])]
            refs = [client.upload(p) for p in ref_paths]
            audio_name = None
            af = BASE / sc["audio_file"] if sc.get("audio_file") else None
            if af is not None:
                if not input_dir or not input_dir.is_dir():
                    fail(f"视频段 {sid} 有音频，但 execution-policy.json 未配置有效的 "
                         f"comfy_input_dir（CF 的 input 目录），无法注入音频")
                shutil.copy2(af, input_dir / af.name)
                audio_name = af.name
            # motion_transfer：动作参考视频上传到 CF input 目录（与音频同机制）
            vf = BASE / (sc.get("video_ref") or cfg.get("source_video") or "") \
                if (sc.get("video_ref") or cfg.get("source_video")) else None
            video_name = None
            if vf is not None:
                if not vf.is_file():
                    fail(f"视频段 {sid} 的动作参考视频不存在：{vf}")
                if not input_dir or not input_dir.is_dir():
                    fail(f"视频段 {sid} 有动作参考视频，但 execution-policy.json 未配置有效的 "
                         f"comfy_input_dir（CF 的 input 目录），无法注入 ref_videos")
                shutil.copy2(vf, input_dir / vf.name)
                video_name = vf.name
            # 指纹只含本段真正使用的输入（P1-04/T13/T14）；API 与映射按段计算
            swf_hash, smap_hash = scene_hashes(sc)
            fp = _fp({"wf": swf_hash, "map": smap_hash,
                      "prompt": sc.get("prompt"), "seconds": sc.get("seconds"),
                      "seed": sc.get("seed", cfg_defaults.get("seed")),
                      "w": cfg_defaults.get("width"), "h": cfg_defaults.get("height"),
                      "ar": cfg_defaults.get("aspect_ratio"), "mp": cfg_defaults.get("megapixels"),
                      "align": cfg_defaults.get("align"), "fps": cfg_defaults.get("fps"),
                      "refs": [sha256_file(p) for p in ref_paths],
                      "audio": sha256_file(af) if af else None,
                      "video_ref": sha256_file(vf) if vf is not None else None})
            target = sc.get("file") or f"segments/{sid}.mp4"
            # P0-04：视频任务只接受 SaveVideo 的 videos 产物；工作流用 SaveVideo 保证
            # 产物键统一（VHS_VideoCombine 的 gifs 键不在接受范围，绝不回退 images）
            kinds = ("videos",)
            p = run_one("scene:" + sid, graph=vid_graphs[scene_wf_path(sc)],
                        mapping=scene_map(sc), client=client,
                        state=state, fingerprint=fp, target=target, prompt=sc.get("prompt", ""),
                        seed=sc.get("seed", cfg_defaults.get("seed", 336)),
                        seconds=sc.get("seconds", 10), refs=refs, audio=audio_name,
                        source_video=video_name,
                        kinds=kinds, node_key="video_output", retry_failed=args.retry_failed)
            outputs.append(p)

    if outputs and not args.only_assets:
        make_concat(outputs, BASE / (cfg.get("merged_file") or "output/merged.mp4"))
    log("全部完成。")


if __name__ == "__main__":
    try:
        bootstrap_environment()
        main()
    except Exception as e:
        log(f"流水线中止：{type(e).__name__}: {e}")
        sys.exit(1)
