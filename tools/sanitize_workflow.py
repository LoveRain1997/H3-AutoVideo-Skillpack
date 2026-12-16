#!/usr/bin/env python3
"""工作流公开分发前的脱敏审计：自动处理可判定的部分，其余列"需用户确认"。

契约：references/workflow-preflight-contract.md（§4 同源纪律）

自动处理（可在报告中逐条回溯）:
- 绝对路径擦除：Windows 盘符 / UNC / Linux-macOS 常见根目录 → 只保留文件名；
- 私有 LoRA 剔除：rgthree 多槽（API 的 `lora_N` 与界面格式的 `widgets_values` 槽）
  按名单删除，README 与提示词正文不受影响。

只报告、不擅自改（避免把用户作品改成别的东西）:
- 原生 `LoraLoader*` 的私有 LoRA（删节点会断链，改名需人确认）；
- `LoadImage` / `LoadAudio` / `VHS_LoadVideo` 引用的本地素材；
- 控姿 / Depth / 骨骼类开关处于开启状态（暴露个人工作习惯）；
- LoraManager 文本清单里出现的私有 LoRA。

用法:
  python tools/sanitize_workflow.py 工作流.json --out 公开发布.json \\
      --private-lora 私有模型v3.safetensors --report 脱敏报告.json
退出码: 0 可发布（无可疑项）/ 1 有需确认项 / 2 输入或参数错误。
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import lora_payload as lp

WIN_PATH = re.compile(r"[A-Za-z]:\\[^\r\n\"'`<>|]+")
UNC_PATH = re.compile(r"\\\\[^\\\s\"'`]+\\[^\r\n\"'`<>|]+")
POSIX_PATH = re.compile(r"(?<![\w:/])/(?:Users|home|mnt|Volumes|opt|root|data)/[^\r\n\"'`<>|]+")
PATH_RULES = ((WIN_PATH, "windows_path"), (UNC_PATH, "unc_path"), (POSIX_PATH, "posix_path"))

POWER_LOADER = "Power Lora Loader (rgthree)"
NATIVE_LORAS = ("LoraLoader", "LoraLoaderModelOnly", "LoraLoaderBypassModelOnly")
# LoraManager 全家族：凡是能带 `loras` 列表或 `text` LoRA 语法的都算
LM_CLASSES = (lp.LM_LOADER, lp.LM_STACKER, lp.LM_WAN_SELECT,
              lp.LM_TEXT_LOADER, lp.LM_WAN_TEXT,
              lp.LM_POOL, lp.LM_RANDOMIZER, lp.LM_CYCLER, lp.LM_SAVE_IMAGE)
MEDIA_CLASSES = {"LoadImage": ("image", "example.png"),
                 "LoadAudio": ("audio", "example.wav"),
                 "VHS_LoadVideo": ("video", "example.mp4")}
GATE_WORDS = ("骨骼", "控姿", "depth", "pose")
PATH_SCRUB_SKIP = {"CLIPTextEncode": ("text",), "PrimitiveStringMultiline": ("value",)}


def basename(raw: str) -> str:
    parts = [p for p in re.split(r"[\\/]+", raw) if p]
    return parts[-1] if parts else raw


def scrub_paths(value: str) -> tuple[str, list[str]]:
    hits: list[str] = []
    out = value
    for rx, kind in PATH_RULES:
        def repl(m, kind=kind):
            hits.append(kind)
            return basename(m.group(0))
        out = rx.sub(repl, out)
    return out, hits


class Report:
    def __init__(self) -> None:
        self.auto: list[dict] = []
        self.confirm: list[dict] = []
        self.skipped: list[dict] = []

    def add_auto(self, where: str, rule: str, before, after) -> None:
        self.auto.append({"where": where, "rule": rule,
                          "before": before, "after": after})

    def add_confirm(self, where: str, rule: str, detail: str, action: str) -> None:
        self.confirm.append({"where": where, "rule": rule,
                             "detail": detail, "action": action})

    def as_dict(self) -> dict:
        return {"auto_changed": self.auto, "needs_user_confirm": self.confirm,
                "skipped": self.skipped,
                "summary": {"auto_changed": len(self.auto),
                            "needs_user_confirm": len(self.confirm),
                            "skipped": len(self.skipped)}}


def scrub_tree(node, where: str, report: Report, skip_keys: set[str], path: str = ""):
    """递归擦除字符串里的绝对路径；prompt 类字段按 skip_keys 豁免。"""
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            child_where = f"{where}.{k}" if where else k
            if k in skip_keys:
                out[k] = v
                continue
            out[k] = scrub_tree(v, child_where, report, skip_keys)
        return out
    if isinstance(node, list):
        return [scrub_tree(v, f"{where}[{i}]", report, skip_keys) for i, v in enumerate(node)]
    if isinstance(node, str):
        new, hits = scrub_paths(node)
        if hits:
            report.add_auto(where or path, hits[0], node, new)
        return new
    return node


def is_api(doc) -> bool:
    return (isinstance(doc, dict) and doc and isinstance(doc.get("nodes"), list) is False
            and all(isinstance(v, dict) and "class_type" in v for v in doc.values()))


def node_title(node: dict) -> str:
    meta = node.get("_meta") or {}
    return str(node.get("title") or node.get("type") or meta.get("title") or "")


MODEL_EXTS = (".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".sft")


def norm_lora(name: str) -> str:
    """比对 LoRA 身份用：取 basename、去扩展名、casefold。

    真实工作流里的写法五花八门（`a/b.safetensors`、`b`、`<lora:b:0.8>`），
    只按原样字符串比会漏；sanitize 的语义是"宁可多报让人确认"，所以按身份归一。
    """
    n = basename(str(name or "").strip()).casefold()
    for ext in MODEL_EXTS:
        if n.endswith(ext):
            return n[: -len(ext)]
    return n


def private_set(names: list[str]) -> set[str]:
    return {k for k in (norm_lora(n) for n in names) if k}


def is_private(name: str, private: set[str]) -> bool:
    return bool(private) and norm_lora(name) in private


def lora_names(node: dict) -> list[str]:
    """节点里真正会加载的 LoRA 名：`loras` 负载优先，再补 `text` 的语法 token。"""
    names: list[str] = []
    payload = lp.find_payload(node)
    if payload:
        names += [lp.item_name(x) for x in payload.items
                  if isinstance(x, dict) and not x.get("_isDummy")]
    text = (node.get("inputs") or {}).get("text")
    if isinstance(text, str):
        names += [m.group(1) for m in lp.SYNTAX_RE.finditer(text)]
    return [n for n in dict.fromkeys(names) if n]


def ui_lora_names(values) -> list[str]:
    """UI 工作流的 widgets_values 里捞 LoRA 名（列表条目 + `<lora:...>` 文本）。"""
    names: list[str] = []

    def walk(v) -> None:
        if isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, dict):
            hit = next((v[k] for k in lp.NAME_KEYS if isinstance(v.get(k), str) and v[k]), "")
            if hit:
                names.append(hit)
            else:
                for x in v.values():
                    walk(x)
        elif isinstance(v, str):
            names.extend(m.group(1) for m in lp.SYNTAX_RE.finditer(v))

    walk(values)
    return [n for n in dict.fromkeys(names) if n]


def scrub_api_node(node: dict, where: str, report: Report) -> None:
    """按节点擦路径；提示词类字段豁免（避免把画面描述改坏）。"""
    skip = set(PATH_SCRUB_SKIP.get(node.get("class_type"), ()))
    inputs = node.get("inputs")
    if isinstance(inputs, dict):
        for k, v in list(inputs.items()):
            if k in skip:
                continue
            inputs[k] = scrub_tree(v, f"{where}.{k}", report, set())
    rest = {k: v for k, v in node.items() if k != "inputs"}
    cleaned = scrub_tree(rest, where, report, set())
    node.clear()
    node.update(cleaned)
    if isinstance(inputs, dict):
        node["inputs"] = inputs


def handle_api(doc: dict, private: set[str], reset_media: bool, report: Report) -> dict:
    for nid, node in list(doc.items()):
        ct = node.get("class_type")
        if not isinstance(node.get("inputs"), dict):
            node["inputs"] = {}
        inputs = node["inputs"]
        where = f"node {nid} ({ct})"

        if ct == POWER_LOADER:
            for k in [k for k in inputs if k.startswith("lora_")]:
                entry = inputs[k]
                if isinstance(entry, dict) and is_private(entry.get("lora"), private):
                    report.add_auto(f"{where}.{k}", "private_lora", entry.get("lora"), "（已删除槽位）")
                    inputs.pop(k, None)
        elif ct in NATIVE_LORAS:
            if is_private(inputs.get("lora_name"), private):
                report.add_confirm(where, "private_lora_native",
                                   f"lora_name={inputs.get('lora_name')}",
                                   "换成本地已公开的 LoRA，或 --placeholder-lora 用占位名替换")
        elif ct in LM_CLASSES:
            hits = [n for n in lora_names(node) if is_private(n, private)]
            if hits:
                report.add_confirm(where, "private_lora_lora_manager",
                                   f"加载列表含私有 LoRA：{', '.join(hits)}",
                                   "人工清理 `loras` 列表与 `text` 语法（本工具不擅自删除 LoraManager 条目）")
        elif ct in MEDIA_CLASSES:
            field, placeholder = MEDIA_CLASSES[ct]
            val = inputs.get(field)
            if isinstance(val, str) and val and not val.lower().startswith("example."):
                if reset_media:
                    inputs[field] = placeholder
                    report.add_auto(f"{where}.{field}", "local_media", val, placeholder)
                else:
                    report.add_confirm(where, "local_media", f"{field}={val}",
                                       f"改成 {placeholder} 或 --reset-media 自动重置")
        elif ct == "PrimitiveBoolean" and inputs.get("value") is True:
            if any(w in node_title(node).casefold() for w in GATE_WORDS):
                report.add_confirm(where, "gate_switch_on",
                                   f'开关 "{node_title(node)}" 处于开启状态',
                                   "发布前确认是否应默认关闭")
        scrub_api_node(node, where, report)
    return doc


def handle_ui(doc: dict, private: set[str], reset_media: bool, report: Report) -> dict:
    for node in doc.get("nodes", []) or []:
        nid = node.get("id")
        ct = node.get("type")
        wv = node.get("widgets_values")
        where = f"node {nid} ({ct})"
        if ct == POWER_LOADER and isinstance(wv, list):
            kept = []
            for item in wv:
                if isinstance(item, dict) and is_private(item.get("lora"), private):
                    report.add_auto(f"{where}.widgets_values", "private_lora_slot",
                                    item.get("lora"), "（已删除槽位）")
                    continue
                kept.append(item)
            node["widgets_values"] = kept
        elif ct in NATIVE_LORAS and isinstance(wv, list) and wv:
            if is_private(wv[0], private):
                report.add_confirm(where, "private_lora_native", f"widgets_values[0]={wv[0]}",
                                   "换成本地已公开的 LoRA")
        elif ct in LM_CLASSES and isinstance(wv, (list, dict)):
            hits = [n for n in ui_lora_names(wv) if is_private(n, private)]
            if hits:
                report.add_confirm(where, "private_lora_lora_manager",
                                   f"widgets_values 含私有 LoRA：{', '.join(hits)}",
                                   "人工清理列表与 text 语法")
        elif ct in MEDIA_CLASSES:
            field, placeholder = MEDIA_CLASSES[ct]
            if ct == "VHS_LoadVideo" and isinstance(wv, dict):
                val = wv.get(field)
                if isinstance(val, str) and val and not val.lower().startswith("example."):
                    if reset_media:
                        wv[field] = placeholder
                        report.add_auto(f"{where}.{field}", "local_media", val, placeholder)
                    else:
                        report.add_confirm(where, "local_media", f"{field}={val}",
                                           f"改成 {placeholder} 或 --reset-media")
            elif isinstance(wv, list) and wv and isinstance(wv[0], str):
                val = wv[0]
                if val and not val.lower().startswith("example."):
                    if reset_media:
                        wv[0] = placeholder
                        report.add_auto(f"{where}.{field}", "local_media", val, placeholder)
                    else:
                        report.add_confirm(where, "local_media", f"{field}={val}",
                                           f"改成 {placeholder} 或 --reset-media")
        elif ct == "PrimitiveBoolean" and isinstance(wv, list) and wv and wv[0] is True:
            if any(w in node_title(node).casefold() for w in GATE_WORDS):
                report.add_confirm(where, "gate_switch_on",
                                   f'开关 "{node_title(node)}" 处于开启状态',
                                   "发布前确认是否应默认关闭")
    return scrub_tree(doc, "", report, set())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workflow", help="API 或界面格式工作流 json")
    ap.add_argument("--out", required=True, help="脱敏后的输出（禁止覆盖原文件）")
    ap.add_argument("--private-lora", action="append", default=[],
                    help="私有 LoRA 文件名，可多次给")
    ap.add_argument("--private-lora-file", help="每行一个私有 LoRA 名单")
    ap.add_argument("--reset-media", action="store_true",
                    help="把本地素材引用自动重置为 example.*（默认只报告）")
    ap.add_argument("--report", help="把差异报告写到这个 json")
    a = ap.parse_args()

    src, dst = Path(a.workflow), Path(a.out)
    if src.resolve() == dst.resolve():
        print("ERROR: --out 不能与输入相同（禁止覆盖原工作流）")
        return 2
    try:
        doc = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"ERROR: 读取 {src} 失败：{e}")
        return 2

    names = list(a.private_lora)
    if a.private_lora_file:
        try:
            names += [ln.strip() for ln in Path(a.private_lora_file).read_text(
                encoding="utf-8").splitlines() if ln.strip()]
        except OSError as e:
            print(f"ERROR: 读取名单失败：{e}")
            return 2
    private = private_set(names)

    report = Report()
    if is_api(doc):
        clean = handle_api(doc, private, a.reset_media, report)
        fmt = "api"
    elif isinstance(doc, dict) and isinstance(doc.get("nodes"), list):
        clean = handle_ui(doc, private, a.reset_media, report)
        fmt = "ui"
    else:
        print("ERROR: 既不是 API 格式也不是界面格式工作流")
        return 2

    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(clean, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    payload = report.as_dict()
    payload["format"] = fmt
    payload["input"] = str(src)
    payload["output"] = str(dst)
    if a.report:
        Path(a.report).parent.mkdir(parents=True, exist_ok=True)
        Path(a.report).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")

    print(f"[sanitize] {fmt} 格式 → {dst}")
    print(f"  自动处理 {len(report.auto)} 项，需用户确认 {len(report.confirm)} 项")
    for item in report.confirm:
        print(f"  - 需确认 [{item['rule']}] {item['where']}: {item['detail']}")
    return 1 if report.confirm else 0


if __name__ == "__main__":
    raise SystemExit(main())
