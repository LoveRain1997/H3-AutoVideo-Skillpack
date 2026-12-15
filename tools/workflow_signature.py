#!/usr/bin/env python3
"""通用工作流规范化图签名（canonical_workflow_graph v1）。

与 Sigma 路径签名（tools/sigma_schedule.py::graph_signature）分工：
两者共享"规范化拓扑"思想（类类型 + 连线 + 同类实例消歧、不含节点号），
但这是**通用全图签名**，额外纳入执行语义事实：

  纳入（结构 / 执行语义）：
    * 节点类类型（含同类实例消歧编号）
    * 连线：源(类#实例)[输出槽] → 目标(类#实例).输入名
    * bypass 状态（mode=4 / _bypass 标记）
    * 有效 Switch 分支选择（PrimitiveBoolean.value 等静态开关值）

  排除（动态执行参数，归参数账本管）：
    * Prompt 文本、Seed、steps、denoise、LoRA 权重等
    * 节点号、UI 坐标、备注

用途：Workflow Profile 图签名、派生产物验证（validate_derived_artifact）。
Sigma 工具如需子图范围签名，用 scope="sigma_relevant_subgraph" 预留位，
不得反过来把本函数的 full 范围当 Sigma 路径签名用。
"""
from __future__ import annotations

import hashlib
import json

SCOPES = ("full_executable_graph", "sigma_relevant_subgraph")

# 执行语义静态值白名单：(class_type, input_field)。这些标量值进入签名；
# 其余标量输入（prompt/seed/steps/...）一律排除，避免合法 Job 参数变化
# 被误判成工作流结构变化。
STATIC_VALUE_FIELDS = {
    ("PrimitiveBoolean", "value"),
    ("ComfySwitchNode", "switch"),
}


def canonicalize_graph(graph: dict, *, scope: str = "full_executable_graph") -> dict:
    """把 API 视图图（节点号 → {class_type, inputs, _bypass?}）规范化为可哈希载荷。"""
    if scope not in SCOPES:
        raise ValueError(f"未知签名 scope：{scope!r}；可用：{SCOPES}")

    ids = list(graph.keys())

    def upstream(nid: str) -> list:
        seq = []
        for field, ref in sorted((graph[nid].get("inputs") or {}).items()):
            if isinstance(ref, list) and len(ref) >= 2 and str(ref[0]) in graph:
                seq.append((field, graph[str(ref[0])].get("class_type", "")))
        return seq

    def downstream(nid: str) -> list:
        seq = []
        for oid in sorted(ids):
            on = graph[oid]
            for field, ref in sorted((on.get("inputs") or {}).items()):
                if isinstance(ref, list) and len(ref) >= 2 and str(ref[0]) == nid:
                    seq.append((field, on.get("class_type", "")))
        return seq

    def static_values(nid: str) -> dict:
        cls = graph[nid].get("class_type", "")
        vals = {}
        for field, v in sorted((graph[nid].get("inputs") or {}).items()):
            if (cls, field) in STATIC_VALUE_FIELDS and not isinstance(v, list):
                vals[field] = v
        return vals

    # 同类实例消歧：按 (上游类序列, 下游类序列, bypass, 静态开关值) 排序编号。
    # 结构互换可识别（与 Sigma P1 碰撞修复同一思路），重编号不变。
    keys: dict[str, tuple] = {}
    for nid in ids:
        n = graph[nid]
        keys[nid] = (upstream(nid), downstream(nid),
                     bool(n.get("_bypass")), static_values(nid))
    index: dict[str, int] = {}
    by_class: dict[str, list[str]] = {}
    for nid in sorted(ids):
        by_class.setdefault(graph[nid].get("class_type", ""), []).append(nid)
    for cls, members in by_class.items():
        for i, nid in enumerate(sorted(members, key=lambda x: json.dumps(
                keys[x], ensure_ascii=False, sort_keys=True, default=str))):
            index[nid] = i

    nodes = []
    for nid in sorted(ids):
        n = graph[nid]
        nodes.append({
            "id": f"{n.get('class_type', '')}#{index[nid]}",
            "bypass": bool(n.get("_bypass")),
            "static": keys[nid][3],
        })
    edges = []
    for nid in sorted(ids):
        dst = graph[nid]
        for field, ref in sorted((dst.get("inputs") or {}).items()):
            if not isinstance(ref, list) or len(ref) < 2 or str(ref[0]) not in graph:
                continue
            src = graph[str(ref[0])]
            edges.append({
                "src": f"{src.get('class_type', '')}#{index[str(ref[0])]}",
                "slot": ref[1],
                "dst": f"{dst.get('class_type', '')}#{index[nid]}",
                "field": field,
            })
    return {"nodes": sorted(nodes, key=lambda x: x["id"]),
            "edges": sorted(edges, key=lambda x: (x["src"], x["dst"], x["field"]))}


def graph_signature(graph: dict, *, scope: str = "full_executable_graph") -> str:
    """规范化图签名（16 位十六进制）。同一图重编号不变；bypass/开关/连线变化必变。"""
    payload = json.dumps({"scope": scope, "graph": canonicalize_graph(graph, scope=scope)},
                         ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
