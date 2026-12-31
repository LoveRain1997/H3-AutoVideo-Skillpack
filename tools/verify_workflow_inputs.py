#!/usr/bin/env python3
"""工作流提交前校验（preflight）：只发现与建议，不修改工作流。

契约：references/workflow-preflight-contract.md

事实源分工（哪一项该信谁）:
- 执行图（本文件入参，必须 API 格式）→ 实际执行哪些节点（输出节点反向可达）
- 可选 --ui（原始界面格式）→ bypass / mute 状态、真实节点 id
- 可选 --server → 节点是否注册、节点输入 schema 与合法 COMBO
- 可选 --models-root / --extra-model-paths → 模型文件是否存在

三类硬性检查（全部来自真实运行事故）:
1. 孤儿节点：Load*/audio 链不被任何输出节点可达——声明了输入但产物根本用不到；
2. 悬空引用：某输入指向图中不存在的节点 id（摘节点时漏摘输入 → 运行时 KeyError）；
3. 映射错位：project.json / video_map 指向的节点不存在、类型不符或不在输出链。

本分支新增（见契约 §4）:
- 活动状态分级 ACTIVE / BYPASSED / MUTED / UNREACHABLE，缺失只对 ACTIVE 判 error；
- COMBO 分层匹配：一致 / 归一化 / 唯一建议 / 歧义 / 非法，**任何值都不静默替换**；
- 节点注册性（/object_info）与模型文件依赖（本地库 + 六级匹配）；
- 离线降级：拿不到事实源时报"未验证"，不报"缺失"。

用法:
  python tools/verify_workflow_inputs.py <workflow.api.json> \\
      [--map project.json] [--ui 工作流-ui.json] \\
      [--server http://127.0.0.1:8188] \\
      [--models-root D:/ComfyUI/models] [--extra-model-paths extra_model_paths.yaml] \\
      [--json] [--strict] [--require-live] [--require-models]

`--require-live` / `--require-models` 是发布门：不接受"未验证"降级，缺事实源直接报 error
（`LIVE_REQUIRED` / `SERVER_UNREACHABLE` / `MODELS_REQUIRED` / `MODEL_INDEX_UNAVAILABLE`）。

退出码: 0 通过（可含 warning）；1 有 error；2 工具/输入故障。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lora_payload import (  # noqa: E402
    LM_SAVE_IMAGE, PAYLOAD_CLASSES, find_payload, item_active, item_name,
    strength_keys,
)

# 产物节点（真的落盘）与预览节点（ComfyUI 也当输出执行）要分开：
# 可达性算两者，但"有没有产物"只认产物节点——只有 Preview 的图跑完不产出文件。
PRODUCT_CLASSES = ("SaveVideo", "SaveImage", "VHS_VideoCombine", "CreateVideo",
                  LM_SAVE_IMAGE, "SaveImageAdvanced")
PREVIEW_CLASSES = ("PreviewImage", "PreviewAny", "PreviewAudio",
                   "ModelPreviewOverrideKJ", "NF_PreviewSelector")
OUTPUT_CLASSES = PRODUCT_CLASSES + PREVIEW_CLASSES
LOAD_TYPES = {"LoadImage": "image", "LoadAudio": "audio", "VHS_LoadVideo": "video"}
MAP_EXPECT = {"audio_input": "LoadAudio", "video_input": "VHS_LoadVideo",
              "image_input": "LoadImage"}
CONTROL_WORDS = {"fixed", "increment", "decrement", "randomize"}
TELA_CLASSES = ("TelaVideo", "TelaImage")     # Tela 单节点参数模板（engine=tela）

# UI 专用/虚拟节点：转换产物里残留会直接导致 POST /prompt 400
VIRTUAL_CLASSES = {"Note", "MarkdownNote", "Reroute", "PrimitiveNode",
                   "GetNode", "SetNode", "Label (rgthree)"}

# 模型槽位：class_type → [(字段, models 子目录)]
MODEL_SLOTS = {
    "UNETLoader": [("unet_name", "diffusion_models")],
    "CheckpointLoaderSimple": [("ckpt_name", "checkpoints")],
    "CLIPLoader": [("clip_name", "text_encoders")],
    "DualCLIPLoader": [("clip_name1", "text_encoders"), ("clip_name2", "text_encoders")],
    "VAELoader": [("vae_name", "vae")],
    "LoraLoader": [("lora_name", "loras")],
    "LoraLoaderModelOnly": [("lora_name", "loras")],
    "LoraLoaderBypassModelOnly": [("lora_name", "loras")],
    "Checkpoint Loader (LoraManager)": [("ckpt_name", "checkpoints")],
    "Unet Loader (LoraManager)": [("unet_name", "diffusion_models")],
    "UpscaleModelLoader": [("model_name", "upscale_models")],
    "FrameInterpolationModelLoader": [("model_name", "upscale_models")],
    "ControlNetLoader": [("control_net_name", "controlnet")],
    "CLIPVisionLoader": [("clip_name", "clip_vision")],
}
CATEGORY_ALIASES = {
    "diffusion_models": ("diffusion_models", "unet"),
    "checkpoints": ("checkpoints",),
    "text_encoders": ("text_encoders", "clip"),
    "vae": ("vae",),
    "loras": ("loras",),
    "upscale_models": ("upscale_models", "upscale"),
    "controlnet": ("controlnet",),
    "clip_vision": ("clip_vision",),
}
MODEL_EXT_RE = re.compile(r"\.(safetensors|ckpt|pt|pth|bin|gguf|onnx|sft)$", re.I)

# 这些字段不参与 COMBO 校验：媒体文件由本机素材决定，模型文件由本地库检查，
# 拿实例的 input 目录清单去比对会误报（也避免模糊匹配换掉用户指定的模型）。
SKIP_COMBO_FIELDS = {
    ("LoadImage", "image"), ("LoadAudio", "audio"), ("VHS_LoadVideo", "video"),
}
SKIP_COMBO_FIELDS |= {(ct, fld) for ct, slots in MODEL_SLOTS.items() for fld, _ in slots}

# 离线 schema：只放"能确认取值集合"的字段，宁可少放也不误报
OFFLINE_COMBOS = {
    "ResolutionSelector": {
        "aspect_ratio": ["1:1", "2:3", "3:2", "3:4", "4:3", "9:16", "16:9", "21:9"],
    },
}
OFFLINE_COMBO_NOTE = "离线表（ResolutionSelector.aspect_ratio 仅校验比例前缀）"

ERROR = "error"
WARNING = "warning"
INFO = "info"      # 规范化命中：记录但不影响退出码（--strict 也不计）


@dataclass
class Issue:
    code: str
    severity: str
    message: str
    location: str = ""
    hint: str = ""

    def as_dict(self) -> dict:
        return {"code": self.code, "severity": self.severity,
                "location": self.location, "message": self.message,
                "hint": self.hint}

    def line(self) -> str:
        head = f"[{self.severity}] {self.code}"
        where = f" {self.location}" if self.location else ""
        tail = f" → {self.hint}" if self.hint else ""
        return f"{head}{where} {self.message}{tail}"


@dataclass
class Context:
    """一次校验的共享事实源与结果。"""
    graph: dict
    reach: set = field(default_factory=set)
    ui_modes: dict = field(default_factory=dict)
    ui_ids: set = field(default_factory=set)
    object_info: dict | None = None
    server_failed: bool = False
    model_index: dict | None = None
    model_source_tried: bool = False
    model_notes: list = field(default_factory=list)
    require_live: bool = False        # 必须拿到 /object_info，不接受离线降级
    require_models: bool = False      # 必须建立模型索引，不接受"未验证"
    issues: list = field(default_factory=list)
    notes: list = field(default_factory=list)      # 覆盖率说明，不计入 issue/退出码

    def note(self, msg: str) -> None:
        self.notes.append(msg)

    def add(self, code: str, severity: str, message: str,
            location: str = "", hint: str = "") -> None:
        self.issues.append(Issue(code, severity, message, location, hint))


# ---------------------------------------------------------------- 基础读取

def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def is_tela_template(g: dict) -> bool:
    """Tela 模板恰好是一个 Tela 节点：没有图可走，输入即输出。"""
    return (isinstance(g, dict) and len(g) == 1
            and isinstance(next(iter(g.values())), dict)
            and next(iter(g.values())).get("class_type") in TELA_CLASSES)


def is_api_graph(doc) -> bool:
    return (isinstance(doc, dict) and bool(doc)
            and all(isinstance(v, dict) and "class_type" in v for v in doc.values()))


def output_ids(g: dict) -> list[str]:
    return [k for k, v in g.items() if v.get("class_type") in OUTPUT_CLASSES]


def reachable(g: dict) -> set[str]:
    seen, stack = set(), list(output_ids(g))
    while stack:
        k = stack.pop()
        if k in seen:
            continue
        seen.add(k)
        for v in (g[k].get("inputs") or {}).values():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                if v[0] in g:
                    stack.append(v[0])
    return seen


def load_ui_modes(path: Path) -> tuple[dict[str, str], set[str]]:
    """界面格式图的 (bypass/mute 状态, 全部顶层 id)。只对顶层 id 有效。"""
    doc = read_json(path)
    modes: dict[str, str] = {}
    ids: set[str] = set()
    for n in doc.get("nodes", []) or []:
        nid = str(n.get("id"))
        ids.add(nid)
        if n.get("mode") == 4:
            modes[nid] = "BYPASSED"
        elif n.get("mode") == 2:
            modes[nid] = "MUTED"
    return modes, ids


@dataclass(frozen=True)
class NodeState:
    """活跃状态与可达性分开表示：混成一个字段会在子图展平后被迫说谎。

    - activation: ACTIVE / BYPASSED / MUTED / UNKNOWN（是否真的参与生成）
    - reachability: REACHABLE / UNREACHABLE / UNKNOWN（是否在输出链上）
    - source: ui / api_graph / unknown（这个判断是从哪来的）
    """
    activation: str
    reachability: str
    source: str

    @property
    def hard(self) -> bool:
        """只有确认 ACTIVE 才按硬错误处理；UNKNOWN 一律保守降级为 warning。"""
        return self.activation == "ACTIVE"


def state(activation: str, reachability: str | None = None, source: str = "api_graph") -> NodeState:
    """便捷构造（测试与内部用）。"""
    if reachability is None:
        reachability = "UNREACHABLE" if activation in ("UNREACHABLE", "BYPASSED", "MUTED") \
            else "REACHABLE"
    return NodeState(activation, reachability, source)


def norm_state(v) -> NodeState:
    """接受 NodeState 或旧的字符串写法（ACTIVE / BYPASSED / MUTED / UNREACHABLE）。"""
    if isinstance(v, NodeState):
        return v
    if isinstance(v, str):
        if v in ("BYPASSED", "MUTED"):
            return NodeState(v, "UNREACHABLE", "ui")
        if v == "UNREACHABLE":
            return NodeState(v, "UNREACHABLE", "api_graph")
        if v == "UNKNOWN":
            return NodeState(v, "UNKNOWN", "unknown")
        return NodeState("ACTIVE", "REACHABLE", "api_graph")
    return NodeState("UNKNOWN", "UNKNOWN", "unknown")


def node_states(ctx: Context) -> dict[str, NodeState]:
    states: dict[str, NodeState] = {}
    for nid in ctx.graph:
        reach = "REACHABLE" if nid in ctx.reach else "UNREACHABLE"
        if not ctx.ui_ids:
            states[nid] = NodeState("ACTIVE" if reach == "REACHABLE" else "UNREACHABLE",
                                    reach, "api_graph")
            continue
        ui = ctx.ui_modes.get(nid)
        if ui in ("BYPASSED", "MUTED"):
            states[nid] = NodeState(ui, reach, "ui")
            continue
        if nid in ctx.ui_ids:
            states[nid] = NodeState("ACTIVE" if reach == "REACHABLE" else "UNREACHABLE",
                                    reach, "ui")
            continue
        # 子图展平后 id 是 <实例id>_<内部id>，与 UI 顶层 id 对不上：可达性能算，
        # bypass/mute 不能确认，标 UNKNOWN，不冒充已知。
        states[nid] = NodeState("UNKNOWN" if "_" in nid else
                                ("ACTIVE" if reach == "REACHABLE" else "UNREACHABLE"),
                                reach, "unknown" if "_" in nid else "api_graph")
    return states


# ---------------------------------------------------------------- 事实源

def fetch_object_info(server: str) -> dict:
    import cf_http
    return cf_http.request_json(str(server), "/object_info", timeout=20)


def combo_options(spec) -> list[str] | None:
    """从 object_info 的输入规格里取 COMBO 选项（兼容裸列表与 V3 ["COMBO",{options}]）。"""
    if not isinstance(spec, list) or not spec:
        return None
    head = spec[0]
    if isinstance(head, list):
        return [str(x) for x in head]
    if isinstance(head, str) and head.upper() in ("COMBO", "COMFY_DYNAMICCOMBO_V3", "DYNAMICCOMBO"):
        meta = spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
        opts = meta.get("options")
        if isinstance(opts, list):
            return [str(x.get("key") if isinstance(x, dict) else x) for x in opts]
    return None


def norm_value(s: str) -> str:
    t = str(s).strip().casefold()
    t = t.replace("：", ":").replace("（", "(").replace("）", ")")
    t = re.sub(r"\s+", " ", t)
    return t


def match_combo(value: str, options: list[str]) -> tuple[str, str | None]:
    """返回 (级别, 建议值)。级别: exact / normalized / suggestion / ambiguous / invalid。"""
    if value in options:
        return "exact", value
    nv = norm_value(value)
    hits = [o for o in options if norm_value(o) == nv]
    if len(hits) == 1:
        return "normalized", hits[0]
    if len(hits) > 1:
        return "ambiguous", None
    if nv:
        sub = [o for o in options if nv in norm_value(o) or norm_value(o) in nv]
        if len(sub) == 1:
            return "suggestion", sub[0]
        if len(sub) > 1:
            return "ambiguous", None
    return "invalid", None


def build_model_index(roots: list[Path]) -> dict[str, set[str]]:
    """按 models 子目录建索引：category → 相对路径集合（posix 分隔）。"""
    idx = {k: set() for k in CATEGORY_ALIASES}
    for root in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        for cat, dirs in CATEGORY_ALIASES.items():
            for d in dirs:
                base = root / d
                if not base.is_dir() and root.name == d:
                    base = root
                if not base.is_dir():
                    continue
                for p in base.rglob("*"):
                    if p.is_file():
                        try:
                            idx[cat].add(p.relative_to(base).as_posix())
                        except ValueError:
                            continue
    return idx


def roots_from_extra_paths(path: Path) -> tuple[list[Path] | None, str | None]:
    """解析 extra_model_paths.yaml 的目录项。返回 (roots, err)，err 说明为什么没解析成。"""
    try:
        import yaml
    except ImportError:
        return None, "no_pyyaml"
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError) as e:      # yaml.YAMLError 是 ValueError 子类
        return None, f"yaml_error: {e}"
    if not isinstance(doc, dict):
        return None, "yaml_error: 顶层不是映射"
    roots: list[Path] = []
    for _, conf in doc.items():
        if not isinstance(conf, dict):
            continue
        base = conf.get("base_path")
        for key, val in conf.items():
            if key == "base_path" or not isinstance(val, str):
                continue
            p = Path(val)
            if not p.is_absolute() and isinstance(base, str):
                p = Path(base) / val
            roots.append(p)
    if not roots:
        return None, "yaml_error: 没有可用的目录项"
    return roots, None


def norm_model(s: str) -> str:
    return str(s).strip().replace("\\", "/").lstrip("./").casefold()


def model_stem(s: str) -> str:
    return MODEL_EXT_RE.sub("", norm_model(s).rsplit("/", 1)[-1])


def match_model(target: str, pool: set[str]) -> tuple[str, str | None]:
    """六级匹配：exact → normalized → 去扩展名 → basename → stem → 包含式。"""
    if target in pool:
        return "exact", target
    nt = norm_model(target)
    for c in pool:
        if norm_model(c) == nt:
            return "normalized", c
    hits = [c for c in pool if MODEL_EXT_RE.sub("", norm_model(c)) == MODEL_EXT_RE.sub("", nt)]
    if len(hits) == 1:
        return "suggestion", hits[0]
    if len(hits) > 1:
        return "ambiguous", None
    base = nt.rsplit("/", 1)[-1]
    hits = [c for c in pool if norm_model(c).rsplit("/", 1)[-1] == base]
    if len(hits) == 1:
        return "suggestion", hits[0]
    if len(hits) > 1:
        return "ambiguous", None
    stem = model_stem(target)
    hits = [c for c in pool if model_stem(c) == stem]
    if len(hits) == 1:
        return "suggestion", hits[0]
    if len(hits) > 1:
        return "ambiguous", None
    if len(stem) >= 3:
        hits = [c for c in pool if stem in model_stem(c) or model_stem(c) in stem]
        if len(hits) == 1:
            return "suggestion", hits[0]
        if len(hits) > 1:
            return "ambiguous", None
    return "missing", None


# ---------------------------------------------------------------- 检查项

def product_nodes(g: dict) -> list[str]:
    return [nid for nid, v in g.items() if v.get("class_type") in PRODUCT_CLASSES]


def usable_product(g: dict) -> list[str]:
    """真正能落盘的产物节点：至少有一条可解析的上游连接。

    只有类名不算数——`SaveVideo` 挂在图上但没接任何输入，等于没接主链，
    发布出去的包仍然只有预览效果。
    """
    out = []
    for nid in product_nodes(g):
        links = [v for v in (g[nid].get("inputs") or {}).values()
                 if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str)]
        if links and all(link[0] in g for link in links):
            out.append(nid)
    return out


def has_product(g: dict) -> bool:
    return bool(usable_product(g))


def check_structure(ctx: Context) -> None:
    g = ctx.graph
    if not product_nodes(g):
        ctx.add("NO_OUTPUT", ERROR, "执行图里没有产物节点（SaveVideo/SaveImage/"
                "VHS_VideoCombine/CreateVideo/Save Image (LoraManager)/SaveImageAdvanced）"
                "——只有预览节点时不落盘",
                hint="回 ComfyUI 补输出节点后重新 Export (API)")
    elif not has_product(g):
        ctx.add("PRODUCT_OUTPUT_UNCONNECTED", ERROR,
                "有产物节点但没有任何一条可解析的上游连接（孤立 Save 不算产物）",
                location=", ".join(f"node {n}" for n in product_nodes(g)),
                hint="把产物节点接到真正的图像/视频输出，或删掉这个孤立节点")
    for nid, node in g.items():
        ct = node.get("class_type")
        if ct in VIRTUAL_CLASSES:
            ctx.add("VIRTUAL_NODE", ERROR,
                    f"残留 UI 专用/虚拟节点 {ct}，提交会被拒或断链", location=f"node {nid}",
                    hint="在 ComfyUI 里展开虚拟链路后重新 Export (API)")
    for nid, node in g.items():
        for k, v in (node.get("inputs") or {}).items():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                if v[0] not in g:
                    ctx.add("DANGLING_REF", ERROR, f"引用了不存在的节点 {v[0]}",
                            location=f"node {nid}.{k}",
                            hint="摘节点时漏摘输入，补齐节点或删掉该输入")


def check_inputs(ctx: Context, states: dict[str, NodeState]) -> None:
    g = ctx.graph
    for nid, node in g.items():
        ct = node.get("class_type")
        if ct in LOAD_TYPES and nid not in ctx.reach:
            st = norm_state(states.get(nid) or "UNREACHABLE")
            # 无 --ui / 子图对不上时按最坏情况判 error；确认 bypass/mute 后降为 warning
            sev = WARNING if st.activation in ("BYPASSED", "MUTED") else ERROR
            ctx.add("ORPHAN_INPUT", sev,
                    f"{ct} 不在输出链上——声明了输入但产物用不到",
                    location=f"node {nid} ({st.activation}/{st.reachability})",
                    hint="接回消费链路，或把该输入从 project.json 移除")


def check_map(ctx: Context, project: Path, wf_name: str) -> None:
    p = read_json(project)
    maps: dict[str, dict] = {}
    default_wf = p.get("video_workflow") or "workflow.api.json"
    top = p.get("video_map") or {}
    for k in MAP_EXPECT:
        if k in top:
            maps[f"top.{k}"] = top[k]
    for sc in p.get("scenes", []) or []:
        sc_wf = sc.get("video_workflow") or default_wf
        same = (sc_wf == wf_name
                or {sc_wf, wf_name} == {"workflow.api.json", default_wf})
        if not same:
            continue
        vm = sc.get("video_map") or {}
        for k in MAP_EXPECT:
            if k in vm:
                maps[f"{sc.get('id')}.{k}"] = vm[k]
    for where, m in maps.items():
        kind = where.rsplit(".", 1)[1]
        node = str(m.get("node"))
        expect = MAP_EXPECT[kind]
        n = ctx.graph.get(node)
        if n is None:
            ctx.add("MAP_NODE_MISSING", ERROR, f"映射指向的节点 {node} 不存在",
                    location=where, hint="重新选择输入节点")
        elif n.get("class_type") != expect:
            ctx.add("MAP_TYPE_MISMATCH", ERROR,
                    f"节点 {node} 是 {n.get('class_type')}，期望 {expect}",
                    location=where, hint="映射与工作流不匹配，换成正确的输入节点")
        elif node not in ctx.reach:
            ctx.add("MAP_UNREACHABLE", ERROR,
                    f"节点 {node} 不在输出链上，映射无效",
                    location=where, hint="接回输出链，或改用活跃节点")


def check_nodes_registered(ctx: Context, states: dict[str, NodeState]) -> None:
    if ctx.object_info is None:
        ctx.note("未连 ComfyUI 实例：节点注册性与输入合法值未验证"
                 "（启动实例后加 --server http://127.0.0.1:8188 复核）")
        return
    for nid, node in ctx.graph.items():
        ct = node.get("class_type")
        if ct not in ctx.object_info:
            st = norm_state(states.get(nid) or "ACTIVE")
            ctx.add("NODE_NOT_REGISTERED", ERROR if st.hard else WARNING,
                    f"节点类型 {ct} 不在当前实例的 /object_info 里",
                    location=f"node {nid} ({st.activation}/{st.reachability}, {st.source})",
                    hint="安装提供该节点的自定义节点插件，或让用户重导不含该节点的工作流")


def check_combos(ctx: Context, states: dict[str, NodeState]) -> None:
    offline_used = False
    unverified: list[str] = []
    for nid, node in ctx.graph.items():
        st = norm_state(states.get(nid))
        if st.activation != "ACTIVE":
            continue          # 非活跃/未知节点不影响本次执行，不产生噪声
        ct = node.get("class_type")
        inputs = node.get("inputs") or {}
        for k, v in inputs.items():
            if isinstance(v, (list, dict)):
                continue      # 连线 / 复合槽位（rgthree lora_N 等），不是标量取值
            if (ct, k) in SKIP_COMBO_FIELDS:
                continue      # 素材/模型文件由各自检查负责，不被 COMBO 误杀
            if isinstance(v, str) and v in CONTROL_WORDS:
                ctx.add("CONTROL_WORD_RESIDUE", ERROR,
                        f"残留控制字 {v!r}，应为数值或合法选项",
                        location=f"node {nid}.{ct}.{k}")
                continue
            spec = None
            opts = None
            if ctx.object_info is not None:
                node_spec = (ctx.object_info.get(ct) or {}).get("input") or {}
                spec = (node_spec.get("required") or {}).get(k)
                if spec is None:
                    spec = (node_spec.get("optional") or {}).get(k)
                opts = combo_options(spec) if spec is not None else None
            else:
                off = (OFFLINE_COMBOS.get(ct) or {}).get(k)
                if off:
                    opts = off
                    offline_used = True
                    if isinstance(v, str) and not any(
                            v.split(" ")[0].split("(")[0].strip() == o for o in off):
                        ctx.add("COMBO_INVALID", ERROR,
                                f"值 {v!r} 不在离线表比例集合 {off} 内",
                                location=f"node {nid}.{ct}.{k}")
                    continue
                unverified.append(f"{nid}.{k}")
            if not opts or v is None:
                continue
            level, suggest = match_combo(str(v), opts)
            if level == "exact":
                continue
            if level == "normalized":
                ctx.add("COMBO_SUGGESTION", INFO,
                        f"值 {v!r} 与实例选项 {suggest!r} 仅归一化一致（大小写/空白/括号差异）",
                        location=f"node {nid}.{ct}.{k}", hint="已通过，未改动原值")
            elif level == "suggestion":
                ctx.add("COMBO_SUGGESTION", WARNING,
                        f"值 {v!r} 不在选项内，唯一候选为 {suggest!r}",
                        location=f"node {nid}.{ct}.{k}",
                        hint="需人工确认后另行修改，校验器不改值")
            elif level == "ambiguous":
                ctx.add("COMBO_AMBIGUOUS", WARNING,
                        f"值 {v!r} 不在选项内，且存在多个相近候选",
                        location=f"node {nid}.{ct}.{k}",
                        hint="人工从 /object_info 选项里选定，不要自动替换")
            else:
                ctx.add("COMBO_INVALID", ERROR,
                        f"值 {v!r} 不在合法选项内，且无候选",
                        location=f"node {nid}.{ct}.{k}",
                        hint="按当前实例的选项改写（模型文件类字段请核对是否缺模型）")
    if ctx.object_info is None and unverified:
        note = f"；{OFFLINE_COMBO_NOTE}已生效" if offline_used else ""
        ctx.note(f"{len(unverified)} 个 COMBO 字段未验证（无 /object_info）{note}："
                 + ", ".join(unverified[:5]))


def model_deps(g: dict) -> list[dict]:
    deps: list[dict] = []
    for nid, node in g.items():
        ct = node.get("class_type")
        inputs = node.get("inputs") or {}
        for fld, cat in MODEL_SLOTS.get(ct, []):
            val = inputs.get(fld)
            if isinstance(val, str) and val.strip():
                deps.append({"node": nid, "class": ct, "field": fld,
                             "file": val.strip(), "category": cat})
        if ct == "Power Lora Loader (rgthree)":
            for k, v in inputs.items():
                if k.startswith("lora_") and isinstance(v, dict):
                    name = v.get("lora")
                    if isinstance(name, str) and name.strip():
                        deps.append({"node": nid, "class": ct, "field": k,
                                     "file": name.strip(), "category": "loras",
                                     "on": bool(v.get("on", True))})
        elif ct in PAYLOAD_CLASSES:
            # LoraManager 的 LORAS 列表（数组 / JSON 字符串 / {"__value__":[...]}）：
            # 条目名不带扩展名，交给 match_model 的去扩展名档匹配。
            p = find_payload(node)
            if p is None:
                continue
            mk, _ = strength_keys(p.items)
            for idx, item in enumerate(p.items):
                if not isinstance(item, dict) or item.get("_isDummy"):
                    continue
                name = item_name(item)
                if not name.strip():
                    continue
                deps.append({"node": nid, "class": ct, "field": f"{p.key}[{idx}]",
                             "file": name.strip(), "category": "loras",
                             "on": bool(item_active(item)),
                             "strength": item.get(mk)})
    return deps


def check_models(ctx: Context, states: dict[str, NodeState]) -> None:
    deps = model_deps(ctx.graph)
    if not deps:
        return
    if ctx.model_index is None:
        if not ctx.model_source_tried:
            ctx.note(f"{len(deps)} 个模型依赖未验证（未提供模型目录；"
                     f"加 --models-root D:/ComfyUI/models 或 --extra-model-paths）")
        return
    for d in deps:
        if d.get("on") is False:
            continue                      # 显式禁用的 rgthree 槽不算依赖
        st = norm_state(states.get(d["node"]) or "ACTIVE")
        active = st.hard
        sev = ERROR if active else WARNING
        pool = ctx.model_index.get(d["category"], set())
        level, hit = match_model(d["file"], pool)
        where = f"node {d['node']}.{d['field']} ({st.activation}/{st.reachability})"
        if level in ("exact", "normalized"):
            continue
        if level == "suggestion":
            code = "MODEL_SUGGESTION" if active else "MODEL_POTENTIAL_MISSING"
            ctx.add(code, WARNING,
                    f"{d['category']} 模型 {d['file']!r} 未精确命中，唯一候选 {hit!r}",
                    location=where, hint="确认后把工作流里的文件名改成候选，或补装该文件")
        elif level == "ambiguous":
            ctx.add("MODEL_AMBIGUOUS", WARNING,
                    f"{d['category']} 模型 {d['file']!r} 命中多个候选，无法判定",
                    location=where, hint="人工从本地库选定")
        elif level == "no_index":
            continue
        else:
            code = "MODEL_MISSING" if active else "MODEL_POTENTIAL_MISSING"
            ctx.add(code, sev,
                    f"{d['category']} 模型 {d['file']!r} 在本地库中找不到",
                    location=where,
                    hint="下载到 models/" + CATEGORY_ALIASES[d["category"]][0]
                         + "，或改用已有文件")


# ---------------------------------------------------------------- 主流程

def check(path: Path, map_path: Path | None = None, server: str | None = None,
          ui_path: Path | None = None, models_root: list[Path] | None = None,
          extra_paths: Path | None = None, require_live: bool = False,
          require_models: bool = False) -> tuple[list[Issue], Context | None]:
    doc = read_json(path)
    if not is_api_graph(doc):
        return [Issue("NOT_API_GRAPH", ERROR,
                      "入参不是 API 格式执行图（顶层应为 {id:{class_type,...}}）",
                      hint="先跑 tools/workflow-tools/ui_to_api.py 转换")], None

    ctx = Context(graph=doc, require_live=require_live, require_models=require_models)
    ctx.reach = reachable(doc)
    if ui_path:
        try:
            ctx.ui_modes, ctx.ui_ids = load_ui_modes(ui_path)
        except (OSError, ValueError) as e:
            ctx.add("ACTIVITY_UNVERIFIED", WARNING, f"--ui 读取失败：{e}")
    else:
        ambiguous = bool(model_deps(doc)) or any(
            node.get("class_type") in LOAD_TYPES and nid not in ctx.reach
            for nid, node in doc.items())
        if ambiguous:
            ctx.note("未提供 --ui：bypass/mute 无法判别，缺失类问题按可达性保守判定"
                     "（发布前用界面格式图加 --ui 复核）")
    if server:
        try:
            ctx.object_info = fetch_object_info(server)
        except Exception as e:  # noqa: BLE001  网络/HTTP 细节不重要，统一降级
            ctx.server_failed = True
            ctx.add("SERVER_UNREACHABLE", ERROR if require_live else WARNING,
                    f"object_info 拉取失败（{server}）：{e}",
                    hint=("--require-live：不接受离线降级，先启动 ComfyUI 再校验"
                          if require_live else "已降级离线校验"))
    elif require_live:
        ctx.add("LIVE_REQUIRED", ERROR, "要求在线校验（--require-live）但没给 --server",
                hint="加 --server http://127.0.0.1:8188，让节点注册与 COMBO 有权威来源")

    roots: list[Path] = list(models_root or [])
    if extra_paths:
        ctx.model_source_tried = True
        parsed, err = roots_from_extra_paths(extra_paths)
        if parsed is None:
            reason = ("缺 PyYAML（ComfyUI 自带环境里有）" if err == "no_pyyaml"
                      else f"解析失败：{err}")
            ctx.add("MODEL_INDEX_UNAVAILABLE", ERROR if require_models else WARNING,
                    f"extra_model_paths.yaml {reason}",
                    hint="改用 --models-root 直接给目录")
        else:
            roots.extend(parsed)
    if roots:
        ctx.model_index = build_model_index(roots)
        if require_models and not any(ctx.model_index.values()):
            ctx.add("MODELS_REQUIRED", ERROR,
                    "给了模型目录但索引为空（目录里没有文件）",
                    hint="确认 --models-root 指向 ComfyUI 的 models 根目录，"
                         "或补装模型后再校验")
    elif require_models:
        ctx.add("MODELS_REQUIRED", ERROR,
                "要求模型校验（--require-models）但没给 --models-root / --extra-model-paths",
                hint="加 --models-root D:/ComfyUI/models")

    states = node_states(ctx)
    unknown = sorted(nid for nid, st in states.items() if st.activation == "UNKNOWN")
    if unknown:
        ctx.note(f"{len(unknown)} 个节点无法判定 bypass/mute（子图展平后 id 与界面图对不上）："
                 + ", ".join(unknown[:5]) + "；这些节点按 UNKNOWN 保守处理，不冒充已知")
    check_structure(ctx)
    check_inputs(ctx, states)
    if map_path:
        check_map(ctx, map_path, path.name)
    check_nodes_registered(ctx, states)
    check_combos(ctx, states)
    check_models(ctx, states)
    return ctx.issues, ctx


def render(issues: list[Issue], name: str, strict: bool = False) -> tuple[str, int]:
    errors = [i for i in issues if i.severity == ERROR]
    warns = [i for i in issues if i.severity == WARNING]
    infos = [i for i in issues if i.severity == INFO]
    if issues:
        lines = [f"ISSUES ({len(issues)}) — {len(errors)} error / {len(warns)} warning"
                 + (f" / {len(infos)} info" if infos else "") + ":"]
        lines += [" - " + i.line() for i in issues]
        code = 1 if errors or (strict and warns) else 0
        return "\n".join(lines), code
    return f"CLEAN: {name} 提交前校验通过（0 issue）", 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workflow", help="API 格式工作流 json")
    ap.add_argument("--map", help="project.json（校验 audio/video/image_input 映射）")
    ap.add_argument("--ui", help="原始界面格式工作流 json（读 bypass/mute 状态）")
    ap.add_argument("--server", help="运行中的 ComfyUI（拉 /object_info 校验节点与 COMBO）")
    ap.add_argument("--models-root", action="append", default=[],
                    help="ComfyUI models 根目录，可多次给（校验模型文件是否存在）")
    ap.add_argument("--extra-model-paths", help="extra_model_paths.yaml（自动展开模型目录）")
    ap.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    ap.add_argument("--strict", action="store_true", help="warning 也视为不通过")
    ap.add_argument("--require-live", action="store_true",
                    help="必须有 --server 且 /object_info 拉取成功，否则报 LIVE_REQUIRED / "
                         "SERVER_UNREACHABLE(error)；用于 CI/发布门")
    ap.add_argument("--require-models", action="store_true",
                    help="必须给出可用模型目录并建立索引，否则报 MODELS_REQUIRED(error)")
    a = ap.parse_args()

    try:
        doc = read_json(Path(a.workflow))
    except (OSError, ValueError) as e:
        print(f"ISSUES (1):\n - [error] IO_UNREADABLE 读取 {a.workflow} 失败: {e}")
        return 2
    if is_tela_template(doc):
        msg = (f"SKIP: {Path(a.workflow).name} 是 Tela 单节点模板，没有图可走；"
               f"它的硬约束由 Runner --check 核对")
        if a.json:
            print(json.dumps({"status": "skip", "reason": msg}, ensure_ascii=False))
        else:
            print(msg)
        return 0
    if not is_api_graph(doc):
        print("ISSUES (1):\n - [error] NOT_API_GRAPH 入参不是 API 格式执行图"
              "（顶层应为 {id:{class_type,...}}） → 先跑 tools/workflow-tools/ui_to_api.py 转换")
        return 2

    try:
        issues, ctx = check(Path(a.workflow), Path(a.map) if a.map else None, a.server,
                            Path(a.ui) if a.ui else None,
                            [Path(p) for p in a.models_root],
                            Path(a.extra_model_paths) if a.extra_model_paths else None,
                            require_live=a.require_live,
                            require_models=a.require_models)
    except (OSError, ValueError) as e:
        print(f"ISSUES (1):\n - [error] IO_UNREADABLE 校验过程失败: {e}")
        return 2

    name = Path(a.workflow).name
    if a.json:
        errors = sum(1 for i in issues if i.severity == ERROR)
        warns = sum(1 for i in issues if i.severity == WARNING)
        infos = sum(1 for i in issues if i.severity == INFO)
        failed = bool(errors) or (a.strict and bool(warns))
        print(json.dumps({"file": name, "status": "fail" if failed else "pass",
                          "strict": a.strict,
                          "require_live": a.require_live,
                          "require_models": a.require_models,
                          "summary": {"error": errors, "warning": warns, "info": infos},
                          "notes": ctx.notes if ctx else [],
                          "states": ({nid: {"activation": st.activation,
                                            "reachability": st.reachability,
                                            "source": st.source}
                                      for nid, st in node_states(ctx).items()} if ctx else {}),
                          "issues": [i.as_dict() for i in issues]},
                         ensure_ascii=False, indent=2))
        return 1 if failed else 0

    text, code = render(issues, name, a.strict)
    print(text)
    for note in (ctx.notes if ctx else []):
        print(f"NOTE: {note}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
