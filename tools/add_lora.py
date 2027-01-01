#!/usr/bin/env python3
"""LoRA 写入器：导演决策校验 → 目标节点适配 → 写入 → 回读闭环。

两条入口:
1. 正式路径（Skill 默认）：`--decision task/lora_decision.json`
   写入器自己读已批准的条目与最终强度，**不接受**工作流阶段临时改选的 LoRA。
2. 开发调试：`--manual --lora X.safetensors --strength 0.8`（必须显式承认绕过授权门）。

支持的节点（按适配器分，不把参数混在一个 if/else 里）:
- `Power Lora Loader (rgthree)`：追加 `lora_N` 槽 / 同名则更新强度
- `LoraLoaderModelOnly`：插链或 `--replace`（不支持 CLIP 强度、不支持 on/off）
- `Lora Loader (LoraManager)`：写 `loras`（数组 / JSON 字符串 / `{"__value__": [...]}` 三种真机形态），
  新条目按真机字段 `name/strength/active/expanded/clipStrength/selected/locked` 落地，
  并同步 `text` 的 `<lora:...>` 语法（只动能对上条目的 token）
- `Lora Stacker (LoraManager)`：同上，并要求下游唯一 Loader
- `WanVideo Lora Select (LoraManager)`：同上，不支持独立 CLIP 强度
文本来源型（Text Loader / From Text）与动态型（Pool / Randomizer / Cycler）本轮只识别不写入。

纪律:
- 重复判定按文件路径/文件名，不按展示名；同名不同路径 → 歧义停止；
- 同一文件已在 Stack 或 Loader 另一处 → 重复来源停止，不双重加载；
- 只改目标节点的目标字段，已有条目的未知字段（`lbw`/`curve` 等）原样保留；
- 写盘后重新解析逐项比对，不一致即失败，绝不假定成功；
- 不做 UI 格式写入（UI `widgets_values` 与 API `inputs` 是两套序列化）。

用法:
  python tools/add_lora.py workflow.api.json --decision task/lora_decision.json \\
      --loras-dir D:/ComfyUI/models/loras --node 56 --out workflow.lora.json
  python tools/add_lora.py workflow.api.json --manual --lora DANCE.safetensors \\
      --strength 1.0 --out workflow.new.json
退出码: 0 成功且回读一致；1 拒绝写入或回读不一致；2 输入/参数错误。
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lora_decision import load_decision, resolve_model_dir, validate  # noqa: E402
from lora_payload import (  # noqa: E402
    LM_CYCLER, LM_LOADER, LM_POOL, LM_RANDOMIZER, LM_SAVE_IMAGE, LM_STACKER,
    LM_TEXT_LOADER, LM_WAN_SELECT, LM_WAN_TEXT, find_payload, item_active,
    item_name, new_item, store_payload, strength_keys, sync_text,
)

POWER_LOADER = "Power Lora Loader (rgthree)"
MODEL_ONLY = "LoraLoaderModelOnly"
SAVE_CLASSES = ("SaveVideo", "SaveImage", "VHS_VideoCombine", "CreateVideo",
                LM_SAVE_IMAGE, "SaveImageAdvanced",
                # 预览节点在 ComfyUI 里也是输出节点；只挂预览的分支也算在链上
                "PreviewImage", "PreviewAny", "PreviewAudio",
                "ModelPreviewOverrideKJ", "NF_PreviewSelector")
UNSUPPORTED = {
    LM_TEXT_LOADER: "上游 STRING 源，本轮只识别不写入（P1）",
    LM_WAN_TEXT: "上游 STRING 源，本轮只识别不写入（P1）",
    LM_POOL: "动态 LoRA 池，本轮只读（P2）",
    LM_RANDOMIZER: "动态随机，本轮只读（P2）",
    LM_CYCLER: "动态轮换，本轮只读（P2）",
}


class WriteError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def fail(msg: str, code: int = 1) -> None:
    raise SystemExit(msg if code == 1 else f"{msg}")


LORA_EXT_RE = re.compile(r"\.(safetensors|ckpt|pt|pth|bin)$", re.IGNORECASE)


def lm_name(name: str) -> str:
    """LoraManager UI 里的名字不带扩展名（真机示例：`illustrious_all_rated_v1`）。

    决策里的 `lora_file` 是真实文件名，写入前按插件习惯去掉扩展名，保留目录。
    """
    return LORA_EXT_RE.sub("", str(name or "").strip().replace("\\", "/"))


def base_name(name: str) -> str:
    return norm_name(str(name or "").replace("\\", "/").rsplit("/", 1)[-1])


def norm_name(name: str) -> str:
    """比较用的规范化：路径分隔符、大小写、模型扩展名都不算差异。

    扩展名是同一个文件的不同存放形式（rgthree 带扩展名，LoraManager 不带），
    带不带都不该导致"同一 LoRA 被当成两条"而重复加载。
    """
    return LORA_EXT_RE.sub("", str(name or "").strip().replace("\\", "/").casefold())


def path_key(name: str, loras_dir: Path | None, sha256: str | None = None) -> str:
    if sha256:
        return f"sha256:{sha256}"
    rel = str(name or "").replace("\\", "/").strip()
    if loras_dir and rel and not Path(rel).is_absolute():
        rel = f"{Path(loras_dir).as_posix().rstrip('/')}/{rel}"
    return norm_name(rel)


def fnum(v, default=None):
    if isinstance(v, bool):
        return default
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.strip())
        except ValueError:
            return default
    return default


@dataclass
class LoraEntry:
    name: str
    model_strength: float
    clip_strength: float | None = None
    active: bool = True
    source: str = "manual"
    sha256: str | None = None
    key: str = ""
    trigger_words: list = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.key:
            self.key = norm_name(self.name)

    def snapshot(self) -> dict:
        clip = None if self.clip_strength is None else round(float(self.clip_strength), 6)
        return {"name": norm_name(self.name),
                "model_strength": round(float(self.model_strength), 6),
                "clip_strength": clip, "active": bool(self.active)}


def snap(entries: list[LoraEntry]) -> list[dict]:
    return sorted((e.snapshot() for e in entries), key=lambda d: (d["name"], d["model_strength"]))


# ---------------------------------------------------------------- 适配器

class Adapter:
    classes: tuple[str, ...] = ()
    supports_clip = True
    supports_toggle = True
    multi = True
    label = ""

    def read(self, node: dict) -> list[LoraEntry]:
        raise NotImplementedError

    def apply(self, node: dict, entry: LoraEntry, graph: dict | None = None) -> str:
        raise NotImplementedError


def _find_duplicate(entries: list[LoraEntry], entry: LoraEntry) -> LoraEntry | None:
    for e in entries:
        if e.key == entry.key:
            return e
        if base_name(e.name) != base_name(entry.name):
            continue
        if norm_name(e.name) == norm_name(entry.name):
            return e
        raise WriteError(
            "DUPLICATE_AMBIGUOUS",
            f"同名不同路径：已在用 {e.name!r}，待写入 {entry.name!r}；"
            f"不按展示名合并，请先人工确认是同一个文件")
    return None


class RgthreeAdapter(Adapter):
    classes = (POWER_LOADER,)
    label = "rgthree 多槽"

    def _slots(self, node: dict) -> dict:
        return {k: v for k, v in (node.get("inputs") or {}).items()
                if k.startswith("lora_") and isinstance(v, dict)}

    def read(self, node: dict) -> list[LoraEntry]:
        out = []
        for k, v in self._slots(node).items():
            name = v.get("lora")
            if not isinstance(name, str) or not name:
                continue
            out.append(LoraEntry(name=name, model_strength=fnum(v.get("strength"), 1.0),
                                 clip_strength=fnum(v.get("strengthTwo")),
                                 active=bool(v.get("on", True)), source=f"slot {k}"))
        return out

    def apply(self, node: dict, entry: LoraEntry, graph: dict | None = None) -> str:
        inputs = node.setdefault("inputs", {})
        slots = self._slots(node)
        current = self.read(node)
        dup = _find_duplicate(current, entry)
        if dup:
            clip = entry.clip_strength if entry.clip_strength is not None else entry.model_strength
            for k, v in slots.items():
                if norm_name(v.get("lora")) == norm_name(dup.name):
                    v["strength"] = entry.model_strength
                    # clip=null 表示"跟随模型强度"：必须显式写回，否则旧 CLIP 值会残留，
                    # 最终状态与用户批准的决策不一致。
                    v["strengthTwo"] = clip
                    v["on"] = entry.active
                    return (f"node 已有 {k}（{dup.name}）：更新强度为 "
                            f"{entry.model_strength}/clip={clip}，on={entry.active}")
            raise WriteError("DUPLICATE_AMBIGUOUS",
                             f"按路径判定 {entry.name!r} 已存在，但槽位名称不一致，停止写入")
        idx = 0
        for k in slots:
            try:
                idx = max(idx, int(k[len("lora_"):]))
            except ValueError:
                continue
        slot = f"lora_{idx + 1}"
        item = {"on": entry.active, "lora": entry.name, "strength": entry.model_strength}
        if entry.clip_strength is not None:
            item["strengthTwo"] = entry.clip_strength
        inputs[slot] = item
        return f"追加 {slot} = {json.dumps(item, ensure_ascii=False)}"


class ModelOnlyAdapter(Adapter):
    classes = (MODEL_ONLY,)
    supports_clip = False
    supports_toggle = False
    multi = False
    label = "单 LoRA 模型节点"

    def read(self, node: dict) -> list[LoraEntry]:
        inputs = node.get("inputs") or {}
        name = inputs.get("lora_name")
        if not isinstance(name, str) or not name:
            return []
        return [LoraEntry(name=name, model_strength=fnum(inputs.get("strength_model"), 1.0))]

    def apply(self, node: dict, entry: LoraEntry, graph: dict | None = None) -> str:
        raise WriteError("INTERNAL", "ModelOnlyAdapter.apply 由 write_model_only 处理")


class LoraManagerPayloadAdapter(Adapter):
    """LoraManager 系节点：`loras` 三种真机形态都认，写回保持原形态。

    序列化与字段依据 `tools/lora_payload.py` 顶部的真机校准说明。
    """

    supports_clip = True

    def __init__(self, class_name: str):
        self.classes = (class_name,)
        self.label = class_name

    def _payload(self, node: dict):
        p = find_payload(node)
        inputs = node.get("inputs") or {}
        if p is None:
            raise WriteError(
                "TARGET_SCHEMA_UNKNOWN",
                f"{node.get('class_type')} 找不到可解析的 LoRA 列表字段（现有键："
                f"{', '.join(inputs) or '无'}）；结构与本工具认知不符，停止写入")
        if not p.items:
            # `loras` 是空列表、但另一个字段里躺着 LoRA 列表：说明 UI→API 的 widget
            # 映射错位（老工作流/插件版本不同步）。此时追加会覆盖掉原有 LoRA。
            for key, val in inputs.items():
                if key == p.key:
                    continue
                alt = find_payload({"inputs": {key: val}})
                if alt and alt.items:
                    raise WriteError(
                        "TARGET_SCHEMA_AMBIGUOUS",
                        f"{node.get('class_type')} 的 `{p.key}` 为空，但 `{key}` 里有 "
                        f"{len(alt.items)} 条 LoRA 列表；这是导出的 widget 映射错位，"
                        f"继续写会丢掉原有 LoRA。请在 ComfyUI 里重新 Export (API) 后再写")
        return p

    def read(self, node: dict) -> list[LoraEntry]:
        p = find_payload(node)
        if p is None:
            return []
        mk, ck = strength_keys(p.items)
        out = []
        for item in p.items:
            if not isinstance(item, dict) or item.get("_isDummy"):
                continue
            name = item_name(item)
            if not name:
                continue
            out.append(LoraEntry(name=name, model_strength=fnum(item.get(mk), 1.0),
                                 clip_strength=fnum(item.get(ck)),
                                 active=item_active(item)))
        return out

    def apply(self, node: dict, entry: LoraEntry, graph: dict | None = None) -> str:
        p = self._payload(node)
        mk, ck = strength_keys(p.items)
        dup = _find_duplicate(self.read(node), entry)
        if dup:
            for item in p.items:
                if not isinstance(item, dict) or item.get("_isDummy"):
                    continue
                if norm_name(item_name(item)) != norm_name(dup.name):
                    continue
                clip = (entry.clip_strength if entry.clip_strength is not None
                        else entry.model_strength)
                item[mk] = entry.model_strength
                item[ck] = clip          # null=跟随模型强度，必须写回，不能沿用旧值
                item["active"] = entry.active
                store_payload(node, p)
                return self._finish(
                    node, p.items,
                    f"{p.key} 中已有 {dup.name}：更新为 strength={entry.model_strength}"
                    f"/clip={clip}，active={entry.active}")
        template = next((x for x in p.items
                         if isinstance(x, dict) and not x.get("_isDummy")), None)
        item = new_item(template, lm_name(entry.name), entry.model_strength,
                        entry.clip_strength, entry.active)
        p.items.append(item)
        store_payload(node, p)
        return self._finish(
            node, p.items,
            f"{p.key} 追加 {json.dumps(item, ensure_ascii=False)}（共 {len(p.items)} 条）")

    @staticmethod
    def _finish(node: dict, items: list, msg: str) -> str:
        notes = sync_text(node, items)
        return msg + ("；" + "；".join(notes) if notes else "")


class StackerAdapter(LoraManagerPayloadAdapter):
    supports_clip = True

    def __init__(self) -> None:
        super().__init__(LM_STACKER)


class WanSelectAdapter(LoraManagerPayloadAdapter):
    supports_clip = False

    def __init__(self) -> None:
        super().__init__(LM_WAN_SELECT)


ADAPTERS: list[Adapter] = [RgthreeAdapter(), ModelOnlyAdapter(),
                           LoraManagerPayloadAdapter(LM_LOADER),
                           StackerAdapter(), WanSelectAdapter()]


def adapter_for(node: dict) -> Adapter | None:
    ct = node.get("class_type")
    for a in ADAPTERS:
        if ct in a.classes:
            return a
    return None


def consumer_edges(graph: dict, nid: str) -> list[tuple[str, str]]:
    out = []
    for other, node in graph.items():
        for field, val in (node.get("inputs") or {}).items():
            if isinstance(val, list) and len(val) == 2 and str(val[0]) == nid:
                out.append((other, field))
    return out


# ---------------------------------------------------------------- 目标与结构

def load_graph(path: str) -> dict:
    p = Path(path)
    if not p.is_file():
        raise WriteError("INPUT_NOT_FOUND", f"工作流不存在：{p}")
    doc = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(doc, dict) and isinstance(doc.get("nodes"), list):
        raise WriteError("UI_FORMAT",
                         "这是界面格式工作流——先跑 tools/workflow-tools/ui_to_api.py 转成 API 格式")
    if not (isinstance(doc, dict) and doc
            and all(isinstance(v, dict) and "class_type" in v for v in doc.values())):
        raise WriteError("NOT_API_GRAPH", "工作流必须是 API 格式（{nid:{class_type,...}}）")
    return doc


def reachable(graph: dict) -> set[str]:
    outs = [k for k, v in graph.items() if v.get("class_type") in SAVE_CLASSES]
    seen, stack = set(), list(outs)
    while stack:
        k = stack.pop()
        if k in seen:
            continue
        seen.add(k)
        for v in (graph[k].get("inputs") or {}).values():
            if isinstance(v, list) and len(v) == 2 and str(v[0]) in graph:
                stack.append(str(v[0]))
    return seen


def resolve_target(graph: dict, node_id: str | None) -> tuple[str, Adapter]:
    candidates = [(nid, adapter_for(n)) for nid, n in graph.items() if adapter_for(n)]
    unsupported = {nid: ct for nid, n in graph.items()
                   if (ct := n.get("class_type")) in UNSUPPORTED}
    if node_id:
        nid = str(node_id)
        node = graph.get(nid)
        if not node:
            raise WriteError("TARGET_NOT_FOUND", f"--node {nid} 不在工作流里")
        ct = node.get("class_type")
        if ct in UNSUPPORTED:
            raise WriteError("TARGET_UNSUPPORTED", f"{nid} 是 {ct}：{UNSUPPORTED[ct]}")
        ad = adapter_for(node)
        if not ad:
            known = sorted({a.classes[0] for a in ADAPTERS})
            raise WriteError("TARGET_UNSUPPORTED",
                             f"{nid} 是 {ct}，不是可写 LoRA 节点（支持：{', '.join(known)}）")
    else:
        if not candidates:
            extra = "；另有只读节点：" + "、".join(f"{k}={v}" for k, v in unsupported.items()) \
                if unsupported else ""
            raise WriteError("NO_TARGET",
                             "工作流里没有可写 LoRA 节点（rgthree / LoraLoaderModelOnly / "
                             "LoraManager Loader-Stacker-WanSelect）" + extra)
        if len(candidates) > 1:
            listing = "\n".join(f"  node {k}: {c}" for k, c in candidates)
            raise WriteError("MULTI_TARGET",
                             f"发现 {len(candidates)} 个 LoRA 节点，请用 --node 指定：\n{listing}")
        nid, ad = candidates[0]
        assert ad is not None
    if nid not in reachable(graph):
        raise WriteError("TARGET_UNREACHABLE",
                         f"节点 {nid} 不在输出链上，写入不会生效（接到采样/输出链后再写）")
    return nid, ad


def check_structure(graph: dict, nid: str, adapter: Adapter) -> None:
    ct = graph[nid].get("class_type")
    if ct != LM_STACKER:
        return
    edges = consumer_edges(graph, nid)
    if not edges:
        raise WriteError("STACK_ORPHAN", f"{nid} 是 Lora Stacker，但没有任何下游消费者")
    targets = {e[0] for e in edges}
    if len(targets) > 1:
        raise WriteError("STACK_MULTI_CONSUMER",
                         f"{nid} 的 LORA_STACK 接到 {len(targets)} 个下游 "
                         f"({', '.join(sorted(targets))})；改它会影响多条分支，拒绝自动写入")
    down = graph[next(iter(targets))]
    if down.get("class_type") not in (LM_LOADER, LM_STACKER):
        raise WriteError("STACK_WRONG_CONSUMER",
                         f"{nid} 的下游是 {down.get('class_type')}，不是 LoraManager Loader；"
                         f"LORA_STACK 接错节点时不应继续写")


def chain_duplicates(graph: dict, nid: str, entry: LoraEntry) -> None:
    """同一文件已在上下游另一处 → 拒绝，避免双重加载。"""
    root = graph[nid]
    neighbours: set[str] = {e[0] for e in consumer_edges(graph, nid)}
    stack = [str(v[0]) for v in (root.get("inputs") or {}).values()
             if isinstance(v, list) and len(v) == 2 and str(v[0]) in graph]
    seen = set()
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        neighbours.add(cur)
        for v in (graph[cur].get("inputs") or {}).values():
            if isinstance(v, list) and len(v) == 2 and str(v[0]) in graph:
                stack.append(str(v[0]))
    for other in neighbours:
        ad = adapter_for(graph[other])
        if not ad:
            continue
        for e in ad.read(graph[other]):
            if e.key == entry.key or norm_name(e.name) == norm_name(entry.name):
                raise WriteError(
                    "DUPLICATE_CHAIN",
                    f"{entry.name!r} 已在 node {other}（{graph[other].get('class_type')}）加载；"
                    f"Stack+Loader 双重加载会叠加强度，先人工确认")


# ---------------------------------------------------------------- 写入

def write_model_only(graph: dict, nid: str, entry: LoraEntry, replace: bool) -> str:
    node = graph[nid]
    inputs = node.setdefault("inputs", {})
    if replace:
        old = inputs.get("lora_name")
        inputs["lora_name"], inputs["strength_model"] = entry.name, entry.model_strength
        return f"node {nid} 替换 lora_name：{old} -> {entry.name}（strength_model={entry.model_strength}）"
    next_id = max((int(k) for k in graph if str(k).isdigit()), default=0) + 1
    new_id = str(next_id)
    consumers = []
    for other, field in consumer_edges(graph, nid):
        val = graph[other]["inputs"][field]
        if val[1] == 0:
            consumers.append(f"{other}.{field}")
            graph[other]["inputs"][field] = [new_id, 0]
    graph[new_id] = {"class_type": MODEL_ONLY,
                     "inputs": {"model": [nid, 0], "lora_name": entry.name,
                                "strength_model": entry.model_strength},
                     "_meta": {"title": f"LoRA 追加 {entry.name}"}}
    chain = "、".join(consumers) or "（无下游——新节点暂不接入主链，请人工检查）"
    return (f"插入 node {new_id}（{MODEL_ONLY}）串在 node {nid} 之后，原下游 {chain} 已改接；"
            f"lora={entry.name} strength={entry.model_strength}")


def apply_entries(graph: dict, nid: str, adapter: Adapter,
                  entries: list[LoraEntry], replace: bool = False) -> list[str]:
    msgs = []
    if not adapter.multi and len(entries) > 1:
        raise WriteError(
            "TARGET_SINGLE_SLOT",
            f"{graph[nid].get('class_type')} 只能承载一个 LoRA；"
            f"多条请改用 Power Lora Loader 或 LoraManager Loader")
    for entry in entries:
        if not adapter.supports_clip and entry.clip_strength is not None \
                and abs(entry.clip_strength - entry.model_strength) > 1e-9:
            raise WriteError(
                "TARGET_NO_CLIP",
                f"{graph[nid].get('class_type')} 不支持独立 CLIP 强度"
                f"（决策里 clip={entry.clip_strength}，model={entry.model_strength}）；"
                f"不能假装已应用，请改决策或换节点")
        if not adapter.supports_toggle and not entry.active:
            raise WriteError("TARGET_NO_TOGGLE",
                             f"{graph[nid].get('class_type')} 没有 on/off；禁用项请直接从决策里删掉")
        chain_duplicates(graph, nid, entry)
        if isinstance(adapter, ModelOnlyAdapter):
            msgs.append(write_model_only(graph, nid, entry, replace))
        else:
            msgs.append(f"node {nid}（{adapter.label}）：" + adapter.apply(graph[nid], entry, graph))
    return msgs


def read_state(graph: dict) -> dict[str, list[dict]]:
    state = {}
    for nid, node in graph.items():
        ad = adapter_for(node)
        if ad:
            state[nid] = snap(ad.read(node))
    return state


def diff_state(expected: dict, actual: dict) -> list[str]:
    out = []
    for nid in sorted(set(expected) | set(actual)):
        e, a = expected.get(nid), actual.get(nid)
        if e == a:
            continue
        if e is None:
            out.append(f"node {nid}: 多出 LoRA 状态 {a}")
        elif a is None:
            out.append(f"node {nid}: LoRA 状态消失（原 {e}）")
        else:
            out.append(f"node {nid}: 不一致 期望={e} 实际={a}")
    return out


def dangling(graph: dict) -> set[str]:
    bad = set()
    for nid, node in graph.items():
        for field, val in (node.get("inputs") or {}).items():
            if isinstance(val, list) and len(val) == 2 and isinstance(val[0], str):
                if val[0] not in graph:
                    bad.add(f"{nid}.{field}->{val[0]}")
    return bad


def trigger_report(graph: dict, entries: list[LoraEntry]) -> list[str]:
    texts = []
    for node in graph.values():
        ct = str(node.get("class_type") or "")
        if "CLIPTextEncode" not in ct and "TextEncode" not in ct:
            continue
        for key in ("text", "prompt", "string"):
            val = (node.get("inputs") or {}).get(key)
            if isinstance(val, str):
                texts.append(val)
    blob = "\n".join(texts).casefold()
    lines = []
    for e in entries:
        words = getattr(e, "trigger_words", None) or []
        if not words:
            continue
        hit = [w for w in words if w.casefold() in blob]
        miss = [w for w in words if w.casefold() not in blob]
        if hit:
            lines.append(f"触发词已在提示词中：{', '.join(hit)}（不重复注入）")
        if miss:
            lines.append(f"触发词未出现在任何文本节点：{', '.join(miss)}"
                         f"（本工具不自动注入，需在提示词阶段处理）")
    return lines


# ---------------------------------------------------------------- 入口

def collect_entries(args) -> tuple[list[LoraEntry], list[str]]:
    notes: list[str] = []
    if args.decision:
        dec = load_decision(Path(args.decision))
        root = resolve_model_dir(dec, Path(args.loras_dir) if args.loras_dir else None)
        problems = validate(dec, Path(args.loras_dir) if args.loras_dir else None,
                            require_files=True)
        if problems:
            detail = "\n".join(
                f"  - {p.code}{(' [' + p.entry + ']') if p.entry else ''} {p.message}"
                for p in problems)
            raise WriteError("DECISION_REJECTED",
                             f"{args.decision} 未通过授权校验：\n{detail}")
        entries = []
        for req in dec.requests():
            entry = LoraEntry(name=req.lora_file, model_strength=float(req.model_strength),
                              clip_strength=req.clip_strength,
                              source=f"{args.decision}#{req.entry_id}",
                              sha256=req.sha256)
            entry.trigger_words = req.trigger_words  # 只做提示词核对，不注入
            entry.key = path_key(req.lora_file, root, req.sha256)
            entries.append(entry)
        notes.append(f"授权来源：{args.decision}（{len(entries)} 条启用）")
        return entries, notes
    if not args.lora:
        raise WriteError("NO_INPUT", "需要 --decision（正式）或 --manual --lora（调试）")
    if not args.manual:
        raise WriteError(
            "DECISION_GATE",
            "手动 --lora 必须加 --manual 显式承认绕过 lora_decision 授权门")
    strength = fnum(args.strength)
    if strength is None:
        raise WriteError("BAD_STRENGTH", f"--strength={args.strength!r} 不是数字")
    entry = LoraEntry(name=args.lora, model_strength=strength,
                      clip_strength=fnum(args.clip_strength),
                      active=not args.off, source="manual")
    entry.key = path_key(args.lora, Path(args.loras_dir) if args.loras_dir else None)
    notes.append("手动模式：绕过 lora_decision 授权门（仅限调试）")
    return [entry], notes


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workflow", help="API 格式工作流 JSON")
    ap.add_argument("--out", required=True, help="输出路径（禁止覆盖原文件）")
    ap.add_argument("--decision", help="task/lora_decision.json（正式入口，唯一授权来源）")
    ap.add_argument("--runtime-record",
                    help="lora-runtime/v1 兼容记录；给出时状态必须是 VERIFIED / COMPATIBLE_PRUNED")
    ap.add_argument("--loras-dir", help="核对 lora_file 是否存在、按路径判重")
    ap.add_argument("--manual", action="store_true", help="显式进入调试模式（绕过决策门）")
    ap.add_argument("--lora", help="调试模式：LoRA 文件名")
    ap.add_argument("--strength", type=float, default=1.0, help="调试模式：模型强度")
    ap.add_argument("--clip-strength", type=float, default=None, help="调试模式：CLIP 强度")
    ap.add_argument("--off", action="store_true", help="调试模式：预登记但禁用")
    ap.add_argument("--node", help="目标节点 id；多候选时必须指定")
    ap.add_argument("--replace", action="store_true",
                    help="仅 LoraLoaderModelOnly：替换现有 lora_name 而非插链")
    ap.add_argument("--dry-run", action="store_true", help="只报告计划，不写盘")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    if a.decision and a.lora:
        print("ERROR: --decision 与 --lora 不能同时给（授权来源必须唯一）")
        return 2
    if Path(a.out).resolve() == Path(a.workflow).resolve():
        print("ERROR: --out 不能与输入文件相同（禁止覆盖原工作流）")
        return 2

    try:
        graph = load_graph(a.workflow)
        entries, notes = collect_entries(a)
        if a.runtime_record:
            import lora_compat
            rec = json.loads(Path(a.runtime_record).read_text(encoding="utf-8"))
            ok, status = lora_compat.can_write(rec)
            if not ok:
                raise WriteError(
                    "LORA_RUNTIME_REJECTED",
                    f"{a.runtime_record} 状态 {status}：宿主层未通过，禁止写入；"
                    "先用 lora_compat/lora_prune 生成可加载的派生记录")
        nid, adapter = resolve_target(graph, a.node)
        if a.replace and not isinstance(adapter, ModelOnlyAdapter):
            raise WriteError("REPLACE_UNSUPPORTED",
                             f"--replace 只对 {MODEL_ONLY} 有意义；"
                             f"{adapter.label} 是多槽节点，直接追加/更新即可")
        check_structure(graph, nid, adapter)
        before = read_state(graph)
        work = copy.deepcopy(graph) if a.dry_run else graph
        msgs = apply_entries(work, nid, adapter, entries, replace=a.replace)

        expected = read_state(work)
        created = sorted(set(expected) - set(before))
        for new_id in created:
            node = work.get(new_id) or {}
            if node.get("class_type") != MODEL_ONLY:
                raise WriteError("UNEXPECTED_NODE",
                                 f"写入过程新增了非预期节点 {new_id}（{node.get('class_type')}）")
        for other in before:
            if other != nid and before[other] != expected.get(other):
                raise WriteError("COLLATERAL_CHANGE",
                                 f"非目标节点 {other} 的 LoRA 状态被改动，已中止")

        report = list(notes) + msgs + trigger_report(work, entries)
        if a.dry_run:
            if a.json:
                print(json.dumps({"status": "dry_run", "node": nid,
                                  "adapter": adapter.label, "messages": report},
                                 ensure_ascii=False, indent=2))
            else:
                for line in report:
                    print(f"  [PLAN] {line}")
                print("[DRY-RUN] 未写盘")
            return 0

        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(graph, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        actual_state = read_state(json.loads(out.read_text(encoding="utf-8")))
        delta = diff_state(expected, actual_state)
        if delta:
            raise WriteError("READBACK_MISMATCH",
                             "回读与目标状态不一致（不假定写入成功）：\n  " + "\n  ".join(delta))
        new_bad = dangling(json.loads(out.read_text(encoding="utf-8"))) - dangling(graph)
        if new_bad:
            raise WriteError("READBACK_DANGLING", f"写入后新增悬空引用：{sorted(new_bad)}")

        if a.json:
            print(json.dumps({"status": "ok", "node": nid, "adapter": adapter.label,
                              "out": str(out), "messages": report},
                             ensure_ascii=False, indent=2))
        else:
            for line in report:
                print(f"[OK] {line}")
            print(f"[VERIFY] 回读一致：{len(entries)} 条 LoRA，"
                  f"{len(actual_state)} 个 LoRA 节点状态未漂移；无新增悬空引用")
            print(f"     -> {out}")
            print("提醒：LoRA 选用与强度必须来自导演在设计完成后记录的 task/lora_decision.json；"
                  "触发词由提示词阶段处理，本工具不自动注入")
        return 0
    except WriteError as e:
        print(f"ERROR {e.code}: {e.message}")
        return 2 if e.code in ("INPUT_NOT_FOUND", "UI_FORMAT", "NOT_API_GRAPH") else 1
    except (OSError, ValueError) as e:
        print(f"ERROR INPUT: {e}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
