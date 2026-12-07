# -*- coding: utf-8 -*-
"""ComfyUI 界面格式工作流 -> API 格式（独立工具，无外部依赖）。

用途：用户把普通 Ctrl+S 保存的界面格式 JSON（{nodes:[...], links:[...]}) 当成
API 格式发来时，用本工具自动纠正为 POST /prompt 可用的 API 图。转换语义与
ComfyUI 前端导出行为对齐：
- 嵌套子图递归展开（SubgraphInputNode(-10)/SubgraphOutputNode(-20) 伪节点桥接）；
- 实例 widget 槽位按子图输入类型（INT/FLOAT/STRING/COMBO/BOOLEAN）计数——
  已转连线的槽位仍占位（COMBO 名错位是最常见事故）；
- bypass(mode=4) 穿透：同类型连线透传；无同类型连线 = 边死亡，下游可选输入省略；
- MarkdownNote/Note 剪除；从输出节点反推可达集，孤儿节点剪除。

注意：bypass 状态的 LoadImage 不产生参考图槽位——需要参考图生效时，
必须先在 ComfyUI 里解除 bypass 再重新导出/转换。
"""

from __future__ import annotations

import json
from typing import Any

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


def _cli() -> None:
    """CLI：ui_to_api.py <界面格式.json> [-o 输出.json] —— 用户发错格式时自动纠正。"""
    import argparse, sys
    ap = argparse.ArgumentParser(description="ComfyUI 界面格式工作流 -> API 格式")
    ap.add_argument("input")
    ap.add_argument("-o", "--out", help="输出路径（缺省=输入名 + .api.json）")
    a = ap.parse_args()
    doc = json.load(open(a.input, encoding="utf-8"))
    if not is_ui_format(doc):
        print("[OK] 已是 API 格式，无需转换")
        sys.exit(0)
    api, warns = ui_to_api(doc)
    out = a.out or (a.input.rsplit(".", 1)[0] + ".api.json")
    json.dump(api, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"[OK] 转换完成：{len(api)} 节点 -> {out}")
    for w in warns:
        print("  [warn]", w)
    if not any(v["class_type"] in PRODUCT_OUTPUT_CLASSES for v in api.values()):
        print("  [!] 转换结果没有产物节点（SaveVideo/SaveImage 等）——只有预览节点时不会落盘，"
              "提交后拿不到文件。请让用户在 ComfyUI 里补保存节点后重新导出。")
        sys.exit(2)


if __name__ == "__main__":
    _cli()
