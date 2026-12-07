#!/usr/bin/env python3
"""Add a LoRA to a ComfyUI API-format workflow (all bundled bases supported).

Two LoRA mechanisms exist across the shipped bases; the tool auto-detects the
target node (or takes --node):

1. `Power Lora Loader (rgthree)` — qwen image base (node 3), drama base (node 239).
   Server side (rgthree py/power_lora_loader.py `load_loras(**kwargs)`) accepts ANY
   `lora_*` key with {"on", "lora", "strength"[, "strengthTwo"]} — no slot limit.
   → append `lora_{max+1}`.
2. `LoraLoaderModelOnly` — dance base (node 169), drama base (node 169).
   One lora per node → default inserts a new node chained after it (all consumers
   of [nid,0] rewired); `--replace` swaps the existing lora instead.

Decision gate: which LoRA and what strength must come from the user-approved
`task/lora_decision.json` (LORA_DECISION.md) — this tool only writes the entry.

Usage:
  python tools/add_lora.py task/image.api.json --lora 电影感loraV1.0正式版.safetensors \
      --strength 0.8 --out task/image.api.new.json
  python tools/add_lora.py task/video_first.api.json --lora DANCE-minimax-h3.safetensors \
      --strength 1.0 --node 169 --out task/video_first.api.new.json
  python tools/add_lora.py task/image.api.json --lora xxx.safetensors --off \
      --out task/image.api.new.json   # 预登记但禁用（on=false）
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

POWER_LOADER = "Power Lora Loader (rgthree)"
MODEL_ONLY = "LoraLoaderModelOnly"
LORA_CLASSES = (POWER_LOADER, MODEL_ONLY)


def fail(msg: str) -> None:
    raise SystemExit(msg)


def load_graph(path: str) -> dict:
    p = Path(path)
    if not p.is_file():
        fail(f"工作流不存在：{p}")
    doc = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(doc, dict) and isinstance(doc.get("nodes"), list):
        fail("这是 UI 格式工作流——先跑 tools/workflow-tools/ui_to_api.py 转成 API 格式再加 LoRA")
    if not (isinstance(doc, dict) and doc
            and all(isinstance(v, dict) and "class_type" in v for v in doc.values())):
        fail("工作流必须是 ComfyUI API 格式（{nid:{class_type,...}}）")
    return doc


def find_targets(graph: dict, node_id: str | None) -> tuple[str, str]:
    """返回 (nid, class_type)。--node 显式指定；否则自动发现，多于一个候选时报错列出。"""
    if node_id:
        nid = str(node_id)
        node = graph.get(nid)
        if not node:
            fail(f"--node {nid} 不在工作流里")
        if node.get("class_type") not in LORA_CLASSES:
            fail(f"节点 {nid} 是 {node.get('class_type')}，不是可加 LoRA 的节点（{', '.join(LORA_CLASSES)}）")
        return nid, node["class_type"]
    hits = [(k, v["class_type"]) for k, v in graph.items()
            if v.get("class_type") in LORA_CLASSES]
    if not hits:
        fail("工作流里没有 Power Lora Loader (rgthree) / LoraLoaderModelOnly 节点；"
             "如需新增 LoRA 节点请先在 ComfyUI 里加好再转换")
    if len(hits) > 1:
        listing = "\n".join(f"  node {k}: {c}" for k, c in hits)
        fail(f"发现 {len(hits)} 个 LoRA 节点，请用 --node 指定：\n{listing}")
    return hits[0]


def append_power_lora(graph: dict, nid: str, name: str, strength: float,
                      clip_strength: float | None, on: bool) -> str:
    inputs = graph[nid].setdefault("inputs", {})
    idx = 0
    for k, v in inputs.items():
        if k.startswith("lora_"):
            try:
                idx = max(idx, int(k[len("lora_"):]))
            except ValueError:
                pass
    entry = {"on": on, "lora": name, "strength": strength}
    if clip_strength is not None:
        entry["strengthTwo"] = clip_strength
    slot = f"lora_{idx + 1}"
    inputs[slot] = entry
    return f"node {nid} 追加 {slot} = {json.dumps(entry, ensure_ascii=False)}"


def insert_model_only(graph: dict, nid: str, name: str, strength: float,
                      replace: bool) -> str:
    node = graph[nid]
    inputs = node.setdefault("inputs", {})
    if replace:
        old = inputs.get("lora_name")
        inputs["lora_name"], inputs["strength_model"] = name, strength
        return f"node {nid} 替换 lora_name：{old} -> {name}（strength_model={strength}）"
    next_id = max((int(k) for k in graph if k.isdigit()), default=0) + 1
    new_id = str(next_id)
    consumers = []
    for k, v in graph.items():
        for field, val in (v.get("inputs") or {}).items():
            if isinstance(val, list) and len(val) == 2 and val[0] == nid and val[1] == 0:
                consumers.append(f"{k}.{field}")
                v["inputs"][field] = [new_id, 0]
    graph[new_id] = {"class_type": MODEL_ONLY,
                     "inputs": {"model": [nid, 0], "lora_name": name,
                                "strength_model": strength},
                     "_meta": {"title": f"LoRA 追加 {name}"}}
    chain = "、".join(consumers) or "（无下游——新节点暂不接入主链，请人工检查）"
    return (f"插入 node {new_id}（{MODEL_ONLY}）串在 node {nid} 之后，"
            f"原下游 {chain} 已改接新节点；lora={name} strength={strength}")


def lora_state(graph: dict) -> dict[str, dict]:
    """统一的 LoRA 状态表示（契约 §3 闭环）：名称 / 启用 / 模型强度 / CLIP 强度 / 触发词。"""
    state: dict[str, dict] = {}
    for nid, node in graph.items():
        ct = node.get("class_type")
        inputs = node.get("inputs") or {}
        if ct == POWER_LOADER:
            for k, v in inputs.items():
                if k.startswith("lora_") and isinstance(v, dict):
                    state[f"{nid}.{k}"] = {
                        "name": v.get("lora"),
                        "on": bool(v.get("on", True)),
                        "model_strength": v.get("strength"),
                        "clip_strength": v.get("strengthTwo"),
                        "trigger": v.get("trigger_words") or v.get("triggerWords"),
                    }
        elif ct in (MODEL_ONLY, "LoraLoader"):
            if inputs.get("lora_name"):
                state[f"{nid}.self"] = {
                    "name": inputs.get("lora_name"),
                    "on": True,
                    "model_strength": inputs.get("strength_model"),
                    "clip_strength": inputs.get("strength_clip"),
                    "trigger": None,
                }
    return state


def dangling_refs(graph: dict) -> list[str]:
    bad = []
    for nid, node in graph.items():
        for field, val in (node.get("inputs") or {}).items():
            if isinstance(val, list) and len(val) == 2 and isinstance(val[0], str):
                if val[0] not in graph:
                    bad.append(f"{nid}.{field} -> {val[0]}")
    return bad


def diff_state(expected: dict, actual: dict) -> list[str]:
    lines = []
    for key in sorted(set(expected) | set(actual)):
        e, a = expected.get(key), actual.get(key)
        if e == a:
            continue
        if e is None:
            lines.append(f"{key}: 写盘后多出 {a}")
        elif a is None:
            lines.append(f"{key}: 写盘后消失（原为 {e}）")
        else:
            delta = {k: (e.get(k), a.get(k)) for k in set(e) | set(a) if e.get(k) != a.get(k)}
            lines.append(f"{key}: 字段不一致 {delta}")
    return lines


def verify_closure(out_path: Path, expected: dict, preexisting: set[str]) -> None:
    """重新解析落盘文件，与写入前的目标状态逐项比对；不一致即失败，不假定修改成功。"""
    try:
        written = json.loads(out_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        fail(f"闭环校验失败：重新读取 {out_path} 出错：{e}")
    actual = lora_state(written)
    delta = diff_state(expected, actual)
    if delta:
        fail("闭环校验失败——落盘结果与目标状态不一致（请勿假定修改成功）：\n  "
             + "\n  ".join(delta))
    new_bad = [d for d in dangling_refs(written) if d not in preexisting]
    if new_bad:
        fail("闭环校验失败——写入后新增悬空引用：\n  " + "\n  ".join(new_bad))
    print(f"[VERIFY] 闭环通过：{len(actual)} 个 LoRA 槽位与目标状态一致，"
          f"未新增悬空引用")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("workflow", help="API 格式工作流 JSON")
    ap.add_argument("--lora", required=True,
                    help="LoRA 文件名（相对 ComfyUI models/loras 目录）")
    ap.add_argument("--out", required=True, help="输出路径（禁止覆盖原文件）")
    ap.add_argument("--strength", type=float, default=1.0,
                    help="模型强度（默认 1.0；实际取值须来自同名 json 建议区间或用户指定，见 LORA_DECISION.md）")
    ap.add_argument("--clip-strength", type=float, default=None,
                    help="仅 Power Lora Loader：CLIP 强度（strengthTwo），不传则与模型强度一致")
    ap.add_argument("--off", action="store_true", help="写入禁用条目（on=false，仅 Power Lora Loader）")
    ap.add_argument("--node", help="目标节点 id；缺省自动发现")
    ap.add_argument("--replace", action="store_true",
                    help="仅 LoraLoaderModelOnly：替换现有 lora_name 而不是插入新节点")
    a = ap.parse_args()

    if Path(a.out).resolve() == Path(a.workflow).resolve():
        fail("--out 不能与输入文件相同（禁止覆盖原工作流）")
    graph = load_graph(a.workflow)
    nid, cls = find_targets(graph, a.node)

    if cls == POWER_LOADER:
        if a.replace:
            fail("Power Lora Loader 用追加制（多槽并存），不需要 --replace")
        existing = [v.get("lora") for v in (graph[nid].get("inputs") or {}).values()
                    if isinstance(v, dict)]
        if a.lora in existing:
            print(f"[WARN] 节点 {nid} 已有同名 LoRA {a.lora}，将追加重复槽位（请确认不是误操作）")
        msg = append_power_lora(graph, nid, a.lora, a.strength, a.clip_strength,
                                on=not a.off)
    else:
        if a.off:
            fail("LoraLoaderModelOnly 没有 on/off 开关；不启用就别写入，或改用 Power Lora Loader")
        msg = insert_model_only(graph, nid, a.lora, a.strength, a.replace)

    expected = lora_state(graph)
    preexisting = set(dangling_refs(graph))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(graph, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] {msg}")
    verify_closure(out, expected, preexisting)
    print(f"     -> {out}")
    print("提醒：LoRA 选用与强度须先过 LORA_DECISION.md 用户确认门（同名 json 建议区间），再写入工作流")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
