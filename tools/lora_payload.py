#!/usr/bin/env python3
"""LoraManager `LORAS` 负载的读写（唯一实现，供校验器与写入器共用）。

字段与序列化依据（真机校准，插件 0.8.30）:
- `py/nodes/lora_loader.py`、`lora_stacker.py`、`wanvideo_lora_select.py` 的 `INPUT_TYPES`
  都把 `loras` 声明为 `("LORAS", {})`，必需项还有 `text`（`AUTOCOMPLETE_TEXT_LORAS`）；
- `py/nodes/utils.py::get_loras_list` 接受两种运行时形态：
  `[...]`（旧）与 `{"__value__": [...]}`（新前端 V3 widget）；
- 条目字段：`name` / `strength` / `clipStrength` / `active`（**缺省 False，即不参与加载**）
  / `expanded` / `selected` / `locked`，可选 `lbw`、`curve`、`_isDummy`；
- `text` 只承载 `<lora:name:strength[:clip]>` 语法，执行时 Loader 直接丢弃（`del text`），
  但 UI 靠它显示，所以列表变了要同步，且不能把普通提示词当语法改写。

这里只做纯结构解析，不判断"该不该写"。
"""
from __future__ import annotations

import copy
import json
import re

LM_LOADER = "Lora Loader (LoraManager)"
LM_STACKER = "Lora Stacker (LoraManager)"
LM_WAN_SELECT = "WanVideo Lora Select (LoraManager)"
LM_TEXT_LOADER = "LoRA Text Loader (LoraManager)"
LM_WAN_TEXT = "WanVideo Lora Select From Text (LoraManager)"
LM_POOL = "Lora Pool (LoraManager)"
LM_RANDOMIZER = "Lora Randomizer (LoraManager)"
LM_CYCLER = "Lora Cycler (LoraManager)"
LM_SAVE_IMAGE = "Save Image (LoraManager)"

# 直接带 LORAS 列表、可安全写 `loras` 的节点
PAYLOAD_CLASSES = (LM_LOADER, LM_STACKER, LM_WAN_SELECT)

# 真机条目字段（新条目按这个顺序落地，和 UI 序列化一致）
ITEM_KEYS = ("name", "strength", "active", "expanded", "clipStrength",
             "selected", "locked")
# 行级配置：复制模板条目时必须剔除，否则新行会继承别人的权重曲线/分块配置
ROW_CONFIG_KEYS = ("lbw", "curve", "_isDummy")
NAME_KEYS = ("name", "lora", "lora_name", "file")
MODEL_KEY_CANDIDATES = ("strength", "strength_model", "weight")
CLIP_KEY_CANDIDATES = ("clipStrength", "strength_clip", "clip_strength")

SYNTAX_RE = re.compile(
    r"<lora:([^:>]+):([^:>]+)(?::([-\d.]+))?(?::(LBW=[^>]+))?>", re.IGNORECASE)


class PayloadError(Exception):
    pass


class Payload:
    """一个节点的 `loras` 负载：保留原始序列化形态，写回时原样还原。"""

    __slots__ = ("key", "fmt", "items", "container")

    def __init__(self, key: str, fmt: str, items: list, container: dict | None = None):
        self.key = key
        self.fmt = fmt              # list | json | value | json_value
        self.items = items
        self.container = container


def _parse_raw(raw) -> tuple[str, list, dict | None] | None:
    if isinstance(raw, list):
        return "list", raw, None
    if isinstance(raw, dict):
        if isinstance(raw.get("__value__"), list):
            return "value", raw["__value__"], raw
        return None
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except ValueError:
            return None
        if isinstance(data, list):
            return "json", data, None
        if isinstance(data, dict) and isinstance(data.get("__value__"), list):
            return "json_value", data["__value__"], data
        return None
    return None


def find_payload(node: dict) -> Payload | None:
    """找节点里的 LoRA 列表；找不到/结构不认识返回 None（由调用方决定报错）。"""
    inputs = node.get("inputs") or {}
    keys = ["loras"] + [k for k in inputs if k != "loras"]
    for key in keys:
        if key not in inputs:
            continue
        parsed = _parse_raw(inputs[key])
        if parsed:
            fmt, items, container = parsed
            return Payload(key, fmt, items, container)
    return None


def store_payload(node: dict, payload: Payload) -> None:
    inputs = node.setdefault("inputs", {})
    if payload.fmt == "list":
        inputs[payload.key] = payload.items
    elif payload.fmt == "json":
        inputs[payload.key] = json.dumps(payload.items, ensure_ascii=False)
    else:
        container = payload.container if payload.container is not None else {}
        container["__value__"] = payload.items
        payload.container = container
        if payload.fmt == "value":
            inputs[payload.key] = container
        else:
            inputs[payload.key] = json.dumps(container, ensure_ascii=False)


def item_name(item: dict) -> str:
    for k in NAME_KEYS:
        v = item.get(k)
        if isinstance(v, str) and v:
            return v
    return ""


def strength_keys(items: list[dict]) -> tuple[str, str]:
    """按已有条目推断本版本字段名；空列表用真机默认 `strength` / `clipStrength`。"""
    model_key, clip_key = "strength", "clipStrength"
    sample = next((x for x in items if isinstance(x, dict)), None)
    if sample:
        for cand in MODEL_KEY_CANDIDATES:
            if cand in sample:
                model_key = cand
                break
        for cand in CLIP_KEY_CANDIDATES:
            if cand in sample:
                clip_key = cand
                break
    return model_key, clip_key


def item_active(item: dict) -> bool:
    """真机缺省是 False：没有 active 字段的条目不会被加载。"""
    return item.get("active") is True


def read_items(node: dict) -> list[dict]:
    """返回"真正会被加载"的条目（跳过 _isDummy 占位行）。"""
    payload = find_payload(node)
    if not payload:
        return []
    return [x for x in payload.items
            if isinstance(x, dict) and not x.get("_isDummy")]


def new_item(template: dict | None, name: str, model_strength: float,
             clip_strength: float | None, active: bool) -> dict:
    """新条目 = 模板字段集合（保留插件私有键）+ 真机字段值。

    用模板而不是硬编码全字段，是为了在插件版本增删字段时跟住它的序列化，
    同时剔除行级配置（lbw/curve），避免新行继承别人的权重。
    """
    if template:
        item = {k: copy.deepcopy(v) for k, v in template.items()
                if k not in ROW_CONFIG_KEYS}
    else:
        item = {k: None for k in ITEM_KEYS}
    clip = model_strength if clip_strength is None else clip_strength
    item.update({"name": name, "strength": float(model_strength),
                 "clipStrength": float(clip), "active": bool(active)})
    item.setdefault("expanded", False)
    item.setdefault("selected", False)
    item.setdefault("locked", False)
    item["expanded"] = False
    item["selected"] = False
    return item


def _fmt_num(v: float) -> str:
    return ("%g" % float(v))


def syntax_token(name: str, model_strength: float, clip_strength: float | None) -> str:
    model = _fmt_num(model_strength)
    if clip_strength is not None and abs(float(clip_strength) - float(model_strength)) > 0.001:
        return f"<lora:{name}:{model}:{_fmt_num(clip_strength)}>"
    return f"<lora:{name}:{model}>"


def _norm(s: str) -> str:
    return str(s or "").strip().replace("\\", "/").casefold()


def _token_owner(name: str, items: list[dict]) -> list[dict]:
    """语法里的名字可能带/不带扩展名，按全名、basename 两档找条目。"""
    target = _norm(name)
    exact = [x for x in items if _norm(item_name(x)) == target]
    if exact:
        return exact
    base = target.rsplit("/", 1)[-1]
    return [x for x in items if _norm(item_name(x)).rsplit("/", 1)[-1] == base]


def sync_text(node: dict, items: list[dict]) -> list[str]:
    """把 `text` 的 LoRA 语法同步到列表（只在 text 本来就是纯 LoRA 语法时动手）。

    规则:
    - 只改能对上条目的 `<lora:...>` token，未知 token 原样保留；
    - 带 LBW 的 token 不动（LBW 不在本次写入范围）；
    - 条目的强度以列表为准，避免 UI 显示旧值；
    - text 里混入普通提示词 → 不动，只报告（绝不能把提示词按语法重写）。
    """
    inputs = node.get("inputs") or {}
    raw = inputs.get("text")
    if not isinstance(raw, str) or not raw.strip():
        # text 为空时，UI 上"列表有新条目但文本栏还是空"会让人以为没写进去。
        # 只用活动条目初始化，不让禁用项冒充生效。
        active = [x for x in items if isinstance(x, dict) and item_active(x)]
        if not active:
            return []
        mk, ck = strength_keys(items)
        tokens = []
        for item in active:
            try:
                model = float(item.get(mk))
            except (TypeError, ValueError):
                continue
            clip = item.get(ck)
            clip = float(clip) if isinstance(clip, (int, float)) else None
            tokens.append(syntax_token(item_name(item), model, clip))
        if not tokens:
            return []
        inputs["text"] = " ".join(tokens)
        return [f"text 原为空，已按活动列表初始化 {len(tokens)} 条 LoRA 语法"]
    matches = list(SYNTAX_RE.finditer(raw))
    rest = SYNTAX_RE.sub("", raw).strip()
    if not matches or rest:
        return [f"text 不是纯 LoRA 语法（残留 {rest[:40]!r}），未自动同步；"
                f"列表已更新，请在 UI 核对文本"]
    notes: list[str] = []
    out, cursor, used = [], 0, set()
    for m in matches:
        name, model_txt, clip_txt, lbw = m.group(1), m.group(2), m.group(3), m.group(4)
        owners = _token_owner(name, items)
        out.append(raw[cursor:m.start()])
        cursor = m.end()
        if lbw or not owners or len(owners) > 1:
            if not owners:
                notes.append(f"text 中的 LoRA {name!r} 不在列表里，已保留原文")
            out.append(m.group(0))
            continue
        item = owners[0]
        used.add(id(item))
        mk, ck = strength_keys(items)
        try:
            model = float(item.get(mk))
        except (TypeError, ValueError):
            out.append(m.group(0))
            continue
        clip = item.get(ck)
        clip = float(clip) if isinstance(clip, (int, float)) else None
        out.append(syntax_token(item_name(item) or name, model, clip))
    out.append(raw[cursor:])
    text = "".join(out)
    appended = 0
    for item in items:
        if id(item) in used or not item_active(item):
            continue
        name = item_name(item)
        mk, ck = strength_keys(items)
        try:
            model = float(item.get(mk))
        except (TypeError, ValueError):
            continue
        clip = item.get(ck)
        clip = float(clip) if isinstance(clip, (int, float)) else None
        text = f"{text.rstrip()} {syntax_token(name, model, clip)}".strip()
        appended += 1
    inputs["text"] = text
    if appended:
        notes.append(f"text 已追加 {appended} 条 LoRA 语法")
    return notes
