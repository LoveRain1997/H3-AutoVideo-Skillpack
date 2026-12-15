#!/usr/bin/env python3
"""通用工作流规范化图签名（canonical_workflow_graph v2）。

与 Sigma 路径签名（tools/sigma_schedule.py::graph_signature）分工：
两者共享"规范化拓扑"思想，但这是**通用全图签名**，v2 采用
Weisfeiler-Lehman 式迭代细化 + 颜色组表示：

  * 节点初始颜色 = (类类型, bypass, 静态开关值)；
  * 每轮按邻居颜色细化：入边 (字段, 槽, 源颜色) + 出边 (目标颜色, 字段, 源槽)；
  * 迭代到分区稳定为止；
  * 载荷只含**颜色组计数**与**颜色间边多重集**——不出现节点号、
    不用节点 ID 做任何排序，因此对**任意**节点重编号稳定（不只是 +100）。

结构可区分的节点经细化后颜色不同（互换连线必变签名）；
真正同构的节点共享颜色（互换是自同构，签名不变）。

  纳入：类类型 / 连线 / bypass / 有效 Switch 分支值（STATIC_VALUE_FIELDS）
  排除：prompt/seed/steps 等动态参数、节点号、UI 坐标、备注

scope="sigma_relevant_subgraph" 为预留位：**未实现前直接拒绝**，
不得静默签全图（v1 评审指出的假实现问题）。
"""
from __future__ import annotations

import hashlib
import json

SCOPES = ("full_executable_graph", "sigma_relevant_subgraph")

# 执行语义静态值白名单：(class_type, input_field)。这些标量值进入颜色；
# 其余标量输入（prompt/seed/steps/...）一律排除。
STATIC_VALUE_FIELDS = {
    ("PrimitiveBoolean", "value"),
    ("ComfySwitchNode", "switch"),
}


def _color(seed: object) -> str:
    return hashlib.sha256(
        json.dumps(seed, ensure_ascii=False, sort_keys=True, default=str)
        .encode("utf-8")).hexdigest()


def canonicalize_graph(graph: dict, *, scope: str = "full_executable_graph") -> dict:
    """把 API 视图图（节点号 → {class_type, inputs, _bypass?}）规范化为可哈希载荷。

    返回 {"node_colors": [...], "edges": [...]}——全部由颜色串与结构标签构成，
    不含节点 ID。
    """
    if scope == "sigma_relevant_subgraph":
        raise NotImplementedError(
            "sigma_relevant_subgraph 范围尚未实现；不得静默按全图签名。"
            "Sigma 路径请继续用 tools/sigma_schedule.py::graph_signature")
    if scope not in SCOPES:
        raise ValueError(f"未知签名 scope：{scope!r}；可用：{SCOPES}")

    ids = list(graph.keys())
    # 初始颜色：类类型 + bypass + 静态开关值
    colors: dict[str, str] = {}
    for nid in ids:
        n = graph[nid]
        cls = n.get("class_type", "")
        static = {f: v for f, v in sorted((n.get("inputs") or {}).items())
                  if (cls, f) in STATIC_VALUE_FIELDS and not isinstance(v, list)}
        colors[nid] = _color([cls, bool(n.get("_bypass")), static])

    # 邻接（由 inputs 连线派生）：incoming[nid] = [(field, slot, src_id)]，
    # outgoing[src] = [(dst_id, field, slot)]
    incoming: dict[str, list] = {nid: [] for nid in ids}
    outgoing: dict[str, list] = {nid: [] for nid in ids}
    for nid in ids:
        for field, ref in sorted((graph[nid].get("inputs") or {}).items()):
            if isinstance(ref, list) and len(ref) >= 2 and str(ref[0]) in graph:
                src = str(ref[0])
                slot = ref[1] if len(ref) > 1 else 0
                incoming[nid].append((field, slot, src))
                outgoing[src].append((nid, field, slot))

    # WL 式迭代细化，直到分区数稳定（最多 len(ids) 轮）
    prev_count = len({colors[nid] for nid in ids})
    for _ in range(max(len(ids), 1)):
        new_colors = {}
        for nid in ids:
            ins = sorted((f, s, colors[src]) for f, s, src in incoming[nid])
            outs = sorted((colors[dst], f, s) for dst, f, s in outgoing[nid])
            new_colors[nid] = _color([colors[nid], ins, outs])
        colors = new_colors
        count = len({colors[nid] for nid in ids})
        if count == prev_count:
            break
        prev_count = count

    # 载荷：颜色组计数 + 颜色间边多重集（无节点号、无 ID 排序）
    node_colors: dict[str, int] = {}
    for nid in ids:
        node_colors[colors[nid]] = node_colors.get(colors[nid], 0) + 1
    edges = []
    for nid in ids:
        for field, slot, src in incoming[nid]:
            edges.append([colors[src], slot, colors[nid], field])
    return {
        "node_colors": sorted(node_colors.items()),
        "edges": sorted(edges),
    }


def graph_signature(graph: dict, *, scope: str = "full_executable_graph") -> str:
    """规范化图签名（完整 64 位十六进制，不截断）。任意节点重编号不变。"""
    payload = json.dumps({"scope": scope, "graph": canonicalize_graph(graph, scope=scope)},
                         ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
