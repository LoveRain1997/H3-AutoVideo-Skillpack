#!/usr/bin/env python3
"""sampling.sigma_schedule —— Sigma 采样策略的发现、校验与展开（sigma-schedule/v1）。

这条能力链解决的事实缺口（2026-12-15 取证，见 references/capability-abstraction/
workflow-parameter-gap-report.md）：
  * ComfyUI 图里 Sigma 采样路径由「ComfySwitchNode + PrimitiveBoolean」在两条
    BasicScheduler 路径之间切换：on_false = 直连调度器；on_true = beta 调度器接
    ExtendIntermediateSigmas 扩展。
  * 节点号在 UI→API 转换、复制、续接链启停后会变——本工具**按结构发现拓扑**，
    不依赖固定节点号；发现结果连同工作流签名一起写进 trace，签名不匹配即拒绝。
  * 策略语义（direct / extended / custom）在能力层声明；节点映射由本工具解析；
    参数合法性由本工具校验；最终穿透由 gen_build_config 落进 workflows[].set_inputs
    并可复核。

校验层（每层独立报错，不允许静默丢弃）：
  capability   采样策略能力是否已注册（capability-catalog）
  catalog      参数是否已登记进参数目录（parameter_catalog.CF_NODE_PARAMS）
  topology     工作流是否真的存在 sigma 切换结构（按类与连线，不按节点号）
  range        参数类型与数值范围（数值正负、类型，不猜枚举）
  switch       策略与开关值一致（direct→False / extended→True）
  propagation  展开结果确实进入了 build-config 的 set_inputs

用法：
  python tools/sigma_schedule.py discover --workflow x.api.json --json
  python tools/sigma_schedule.py expand --workflow x.api.json --profile extended --json
  python tools/sigma_schedule.py check --project <proj> --json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CATALOG_PATH = REPO / "core" / "abstraction" / "capability-catalog.json"
CAPABILITY_ID = "sampling.sigma_schedule"
SCHEMA_ID = "sigma-schedule/v1"

# ---------------------------------------------------------------- 观测事实
# 默认值来源：templates/dance-default-workflow/工作流-ui.json 逐节点取证
# （#167/#177 simple/20 直连；#200 beta/12 + #201 扩展[2, 0.75, 0, linear]；
#   #203 beta/8 + #204 扩展；#161 PrimitiveBoolean=True 选 on_true 路径）。
# 这些是「真实模板观测值」，不是编造的枚举。

PROFILES: dict[str, dict] = {
    "direct": {
        "label": "直连调度路径（on_false）",
        "switch_value": False,
        "main": {"scheduler": "simple", "steps": 20, "denoise": 1.0},
        "extend": None,
        "continuation": {"scheduler": "simple", "steps": 20, "denoise": 1.0},
        "continuation_extend": None,
    },
    "extended": {
        "label": "beta 调度 + 中间 Sigma 扩展（on_true）",
        "switch_value": True,
        "main": {"scheduler": "beta", "steps": 12, "denoise": 1.0},
        "extend": {"steps": 2, "start_at_sigma": 0.75, "end_at_sigma": 0.0,
                   "spacing": "linear"},
        "continuation": {"scheduler": "beta", "steps": 8, "denoise": 1.0},
        "continuation_extend": {"steps": 2, "start_at_sigma": 0.75, "end_at_sigma": 0.0,
                                "spacing": "linear"},
    },
}

# 合法域：来自 ComfyUI 上游 BasicScheduler / ExtendIntermediateSigmas 的定义
# （0.47.3–0.50.0 同一子集；自定义节点注入的枚举不算上游合法域）。
NODE_DOMAINS = {
    "BasicScheduler": {
        "scheduler": {"type": "enum", "options": [
            "simple", "sgm_uniform", "karras", "exponential", "ddim_uniform",
            "beta", "normal", "linear_quadratic", "kl_optimal"]},
        "steps": {"type": "int", "min": 1, "max": 10000},
        "denoise": {"type": "float", "min": 0.0, "max": 1.0},
    },
    "ExtendIntermediateSigmas": {
        "steps": {"type": "int", "min": 1, "max": 100},
        "start_at_sigma": {"type": "float", "min": -1.0, "max": 20000.0},
        "end_at_sigma": {"type": "float", "min": 0.0, "max": 20000.0},
        "spacing": {"type": "enum", "options": ["linear", "cosine", "sine"]},
    },
    "ComfySwitchNode": {
        "switch": {"type": "bool"},
        # on_false / on_true 是 lazy=true：执行时只求值被选中的分支。
        # 这是"未选中分支不会执行"的运行时权威证据（S1）。
        "lazy_branches": True,
    },
}
NODE_DOMAIN_SOURCE = ("ComfyUI 0.50.0 upstream built-in schema "
                      "(identical BasicScheduler/ExtendIntermediateSigmas subset since 0.47.3)")


def _combo_options(spec):
    """Extract enum options from ComfyUI V1/V3 object_info input spec."""
    if not isinstance(spec, list) or not spec:
        return None
    head = spec[0]
    if isinstance(head, list):
        return [str(x) for x in head]
    if isinstance(head, str) and head.upper() == "COMBO":
        meta = spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
        opts = meta.get("options")
        if isinstance(opts, list):
            return [str(x.get("key") if isinstance(x, dict) else x) for x in opts]
    return None


def _int_or_float_bounds(spec):
    if not isinstance(spec, list) or len(spec) < 2:
        return None
    head = spec[0]
    meta = spec[1] if isinstance(spec[1], dict) else {}
    if head == "INT":
        return {"type": "int", "min": meta.get("min", 0), "max": meta.get("max", 10000)}
    if head == "FLOAT":
        return {"type": "float", "min": meta.get("min", 0.0), "max": meta.get("max", 1.0)}
    return None


def domains_from_object_info(object_info: dict) -> dict:
    """Build runtime NODE_DOMAINS overlay from a live ComfyUI /object_info payload.

    Accepts either the full mapping or a single-node payload.  Unknown fields
    keep the built-in snapshot so live refresh never removes a valid domain.
    """
    out = {k: {f: dict(v) if isinstance(v, dict) else v for f, v in d.items()}
           for k, d in NODE_DOMAINS.items()}
    if not isinstance(object_info, dict):
        return out
    for cls in ("BasicScheduler", "ExtendIntermediateSigmas"):
        info = object_info.get(cls)
        if not isinstance(info, dict):
            continue
        inp = info.get("input") if isinstance(info, dict) else None
        if not isinstance(inp, dict):
            continue
        req = inp.get("required") or {}
        opt = inp.get("optional") or {}
        merged = {**req, **opt}
        for field in ("scheduler", "spacing"):
            if field in merged:
                options = _combo_options(merged[field])
                if options:
                    out[cls].setdefault(field, {"type": "enum"})["options"] = options
        for field in ("steps", "denoise", "start_at_sigma", "end_at_sigma"):
            if field in merged:
                bounds = _int_or_float_bounds(merged[field])
                if bounds:
                    out[cls][field] = bounds
    return out

# 模板观测值（用于 default，不作为合法域）
OBSERVED_SCHEDULERS = ("simple", "beta")
OBSERVED_SPACING = ("linear",)

# 重要耦合事实（2026-12-15 精确核对）：
# #161 PrimitiveBoolean 同时驱动 #159（主 Sigma）、#160（UNET / Turbo LoRA 模型）、
# #175（续接 Sigma，bypass）。因此它**不是纯 Sigma 开关**。
# 本工具因此只覆盖「当前已选路径」的参数值，绝不自动写控制变量、更不宣称高/低动态
# 策略可直接由导演切换。切换必须先在真实工作流中解耦，或由用户明确接受模型路线同切。

# 参数账本核对表：BasicScheduler 3 字段 + ExtendIntermediateSigmas 4 字段
# （与 tools/parameter_catalog.py 的 CF_NODE_PARAMS 同源核对，不复制正则）
SCHED_FIELDS = ("scheduler", "steps", "denoise")
EXTEND_FIELDS = ("steps", "start_at_sigma", "end_at_sigma", "spacing")


class SigmaError(ValueError):
    """拓扑不符 / 参数非法 / 策略不可用。message 列表以 [layer] 前缀分层。"""


# ---------------------------------------------------------------- 工作流读取

def _is_api_graph(wf: dict) -> bool:
    return isinstance(wf, dict) and "nodes" not in wf and all(
        isinstance(v, dict) and "class_type" in v for v in wf.values())


def _is_ui_graph(wf: dict) -> bool:
    return isinstance(wf, dict) and isinstance(wf.get("nodes"), list)


def load_workflow(path: Path | str) -> tuple[dict, str]:
    """读工作流，返回 (graph, fmt)。UI 图会转成 API 视图以便统一处理。"""
    p = Path(path)
    if not p.is_file():
        raise SigmaError(f"[topology] 工作流文件不存在：{p}")
    try:
        raw = json.loads(p.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise SigmaError(f"[topology] 工作流文件不是合法 JSON：{p}（{exc}）") from exc
    if _is_api_graph(raw):
        return raw, "api"
    if _is_ui_graph(raw):
        return ui_to_api_view(raw), "ui"
    raise SigmaError("[topology] 无法识别的工作流格式（既不是 API 图也不是 UI 图）")


# UI widget_values → API inputs 字段名。只登记本工作流涉及且已从 /object_info
# 核对过的节点；其余节点保留 ^widgets 原始标记，不猜字段名。
WIDGET_FIELD_ORDER = {
    "BasicScheduler": ("scheduler", "steps", "denoise"),
    "ExtendIntermediateSigmas": ("steps", "start_at_sigma", "end_at_sigma", "spacing"),
    "PrimitiveBoolean": ("value",),
}


def ui_to_api_view(ui: dict) -> dict:
    """把 ComfyUI UI 图转成「节点号 → {class_type, inputs}」的最小视图。

    已核对节点的 widget_values 按字段顺序展开成 API inputs（parameter_ledger.verify
    要求 mapping.field 必须是真实 input 名）；其余节点保留 ^widgets 标记。
    这不是完整 UI→API 转换器（完整转换走 cf-workflow-analyzer）。
    bypass（mode=4）节点仍保留，带 _bypass 标记供发现层区分主链/续接链。
    """
    nodes = {n["id"]: n for n in ui["nodes"]}
    links = {l[0]: l for l in ui.get("links", [])}

    def resolve_input(link):
        # UI 图：input.link 是连线 id（int）；API 图里我们不经过这里
        l = links.get(link) if isinstance(link, int) else None
        if not l:
            return None
        return (str(l[1]), l[2])

    view: dict[str, dict] = {}
    for nid, n in nodes.items():
        cls = n.get("type")
        if not cls or cls == "Reroute":
            continue
        inputs: dict = {}
        widgets = n.get("widgets_values")
        if isinstance(widgets, list) and widgets:
            order = WIDGET_FIELD_ORDER.get(cls)
            if order and len(order) == len(widgets):
                for key, val in zip(order, widgets):
                    inputs[key] = val
            else:
                inputs["^widgets"] = widgets
        for i in n.get("inputs", []):
            ref = resolve_input(i.get("link"))
            if ref is not None:
                inputs[i["name"]] = list(ref)
        entry = {"class_type": cls, "inputs": inputs}
        if n.get("mode") == 4:
            entry["_bypass"] = True
        view[str(nid)] = entry
    return view


def graph_signature(graph: dict) -> str:
    """规范化拓扑签名：节点类型 + 连线结构（**不含节点号**）。

    节点号在 UI→API 转换/复制后会变，所以签名按结构角色表达：
      * nodes：每个节点的类类型（按类分组计数，不按 id 排序）；
      * edges：每条连线表达为「源类.输出槽 → 目标类.输入名」，去重排序；
      * sigma_facts：sigma 链的类级模式（Switch 的两个分支类、采样器类）。
    这样连线变化（例如 #201→#159 断开）必然改变签名，而单纯重编号不变。
    """
    node_classes = sorted(str(v.get("class_type", "")) for v in graph.values())

    # 同类节点实例区分符（P1 碰撞修复）：
    # 若图里有多个同类节点，仅用「源类→目标类.字段」无法区分它们互换连线的情形
    # （实测 #159/#175 两个 ComfySwitchNode 互换 on_true 来源时签名不变）。
    # 用每个节点「上游类序列 + 下游类序列」作为结构身份，同类内按该身份排序编号，
    # 边表达为 源(类#序号)[槽]→目标(类#序号).字段。全部按类/角色构造，不含节点号。
    def ref_class(ref):
        if not isinstance(ref, list) or len(ref) < 2:
            return None
        return (graph.get(str(ref[0])) or {}).get("class_type")

    def structural_id(nid: str) -> tuple:
        node = graph[nid]
        upstream = sorted({ref_class(v) or "?" for k, v in (node.get("inputs") or {}).items()
                           if not k.startswith("^") and ref_class(v)})
        downstream = []
        for other in graph.values():
            for k, v in (other.get("inputs") or {}).items():
                if isinstance(v, list) and len(v) >= 2 and str(v[0]) == nid:
                    downstream.append(str(other.get("class_type", "")) + "." + k)
        return (tuple(upstream), tuple(sorted(downstream)))

    by_class: dict[str, list[str]] = {}
    for nid, node in graph.items():
        by_class.setdefault(str(node.get("class_type", "")), []).append(nid)
    role: dict[str, str] = {}
    for cls, ids in by_class.items():
        if len(ids) == 1:
            role[ids[0]] = cls
        else:
            ordered = sorted(ids, key=lambda n: (structural_id(n), int(n) if str(n).isdigit() else 0))
            for idx, nid in enumerate(ordered):
                role[nid] = f"{cls}#{idx}"

    edges = set()
    for nid, node in graph.items():
        dst = role[nid]
        for field, ref in (node.get("inputs") or {}).items():
            src_cls = ref_class(ref)
            if src_cls and not field.startswith("^"):
                src_id = str(ref[0])
                slot = ref[1] if len(ref) > 1 else 0
                edges.add(f"{role.get(src_id, src_cls)}[{slot}]->{dst}.{field}")
    sigma_facts = []
    for nid, node in graph.items():
        if node.get("class_type") != "ComfySwitchNode":
            continue
        branches = sorted({ref_class(v) or "?" for k, v in (node.get("inputs") or {}).items()
                           if not k.startswith("^") and ref_class(v)})
        sigma_facts.append(f"{role[nid]}({','.join(branches)})")
    payload = json.dumps({
        "nodes": node_classes,
        "edges": sorted(edges),
        "sigma_facts": sorted(sigma_facts),
    }, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- 结构发现

def _input_ref(node_entry: dict, name: str) -> tuple[str, int] | None:
    v = (node_entry.get("inputs") or {}).get(name)
    if isinstance(v, list) and len(v) >= 2:
        return (str(v[0]), int(v[1]))
    return None


def discover(graph: dict, *, target_sampler: str | None = None) -> list[dict]:
    """按结构发现全部 sigma 采样链。

    判定标准（与节点号无关）：
      链 = 一个 ComfySwitchNode，其一个输入来自 BasicScheduler（直连路径）、
      另一个来自 ExtendIntermediateSigmas（扩展路径），且输出接到某个
      SamplerCustomAdvanced 的 sigmas 槽。

    target_sampler 必须在歧义判定**之前**参与：
      * 指定且唯一匹配一条未 bypass 链 → 该链标 main，其余候选降级；
      * 指定但目标不存在或已 bypass → 报错；
      * 未指定且只有一条到输出的未 bypass 链 → 自动选中；
      * 未指定且多条到输出的未 bypass 链 → 报错，不按发现顺序隐式取第一条。
    """
    chains: list[dict] = []
    for nid, node in graph.items():
        cls = node.get("class_type")
        if cls != "ComfySwitchNode":
            continue
        inputs = node.get("inputs") or {}
        sig_inputs = {k: v for k, v in inputs.items()
                      if _ref_class(graph, v) == "ExtendIntermediateSigmas"}
        if not sig_inputs:
            continue
        # on_true 槽：接扩展节点的输入名（UI 图叫 on_true，API 图常见 slot 名 1/2）
        extend_ref = next(iter(sig_inputs.values()))
        extend_id = str(extend_ref[0])
        # on_false 槽：接 BasicScheduler 的输入
        direct_ref, direct_name = None, None
        for name, v in inputs.items():
            if _ref_class(graph, v) == "BasicScheduler":
                direct_ref, direct_name = v, name
                break
        if direct_ref is None:
            continue
        direct_id = str(direct_ref[0])
        # 扩展节点的上游调度器
        upstream = _input_ref(graph[extend_id], _sigma_upstream_field(graph, extend_id))
        extend_scheduler_id = str(upstream[0]) if upstream else None
        # 开关控制变量
        ctrl = next((v for k, v in inputs.items()
                     if _ref_class(graph, v) in ("PrimitiveBoolean",)), None)
        # 输出是否接到采样器，采样器是否在输出路径上
        sampler_id, is_output = _sampler_downstream(graph, nid)
        chains.append({
            "switch_id": nid,
            "switch_input_direct": direct_name,
            "switch_input_extend": next(iter(sig_inputs.keys())),
            "direct_scheduler_id": direct_id,
            "extend_id": extend_id,
            "extend_scheduler_id": extend_scheduler_id,
            "control_id": str(ctrl[0]) if ctrl else None,
            "sampler_id": sampler_id,
            "is_output_path": is_output,
            "bypassed": bool(node.get("_bypass")),
        })
    if not chains:
        raise SigmaError("[topology] 图中没有发现 sigma 切换链（ComfySwitchNode + "
                         "BasicScheduler/ExtendIntermediateSigmas 结构）；"
                         "本工作流可能不是 H3 采样结构，拒绝套用 sigma 策略")
    # 角色判定（P2）：显式目标优先于"到输出"的隐式判定。
    active_output = [c for c in chains if not c["bypassed"] and c["is_output_path"]]
    if target_sampler is not None:
        matched = [c for c in chains
                   if str(c.get("sampler_id")) == str(target_sampler)]
        if not matched:
            raise SigmaError(f"[topology] target_sampler={target_sampler!r} "
                             "没有对应任何 sigma 链")
        if matched[0]["bypassed"]:
            raise SigmaError(f"[topology] target_sampler={target_sampler!r} "
                             "所在链处于 bypass，不能作为目标；不是有效生成路径")
        chosen = matched[0]
    else:
        if len(active_output) > 1:
            ids = ", ".join(f"#{c['switch_id']}" for c in active_output)
            raise SigmaError(
                "[topology] 检测到多条未 bypass 且均到达输出节点的 sigma 链："
                f"{ids}。无法判定哪条是导演目标；必须显式指定 target_sampler，"
                "不会按发现顺序隐式取第一条。")
        if not active_output:
            raise SigmaError("[topology] 没有到输出节点的未 bypass sigma 链；"
                             "拒绝在残缺拓扑上套用 sigma 策略")
        chosen = active_output[0]
    for c in chains:
        if c is chosen:
            c["role"] = "main"
        elif c["bypassed"]:
            c["role"] = "continuation"
        else:
            c["role"] = "candidate"
    return chains


def select_main_chain(chains: list[dict], *, target_sampler: str | None = None) -> dict:
    """从已消歧的 chains 里取唯一 main（discover 已完成判定）。

    保留 target_sampler 参数作防御性一致校验：若调用方传了目标但链上 main
    与之不符，说明调用顺序错乱，报错而不是静默接受。
    """
    mains = [c for c in chains if c["role"] == "main"]
    if len(mains) != 1:
        raise SigmaError(f"[topology] discover 后应恰有一条 main，实际 {len(mains)} 条；"
                         "调用顺序错误或拓扑变更")
    if target_sampler is not None and str(mains[0].get("sampler_id")) != str(target_sampler):
        raise SigmaError("[topology] target_sampler 与 discover 选中的 main 不一致；"
                         "必须在 discover 时传入同一目标")
    return mains[0]


def _ref_class(graph: dict, ref) -> str | None:
    if not isinstance(ref, list) or len(ref) < 2:
        return None
    node = graph.get(str(ref[0]))
    return (node or {}).get("class_type")


def detect_control_coupling(graph: dict, chains: list[dict]) -> list[dict]:
    """[switch] 检测 sigma 控制变量是否还控制非 sigma 分支（模型/LoRA）。

    当前模板中 #161 同时驱动 #159/#160/#175；#160 在基础 UNET 与 Turbo LoRA
    之间选择。把该变量暴露为"Sigma 开关"会让导演改 Sigma 时连带改模型路线。
    """
    controls = {c["control_id"] for c in chains if c.get("control_id")}
    sigma_switches = {c["switch_id"] for c in chains}
    coupled: list[dict] = []
    for nid, node in graph.items():
        if node.get("class_type") != "ComfySwitchNode" or nid in sigma_switches:
            continue
        ref = _input_ref(node, "switch")
        if ref is None or str(ref[0]) not in controls:
            continue
        branches = sorted({_ref_class(graph, v) or "?"
                           for k, v in (node.get("inputs") or {}).items()
                           if k != "switch"})
        coupled.append({
            "switch_id": nid,
            "control_id": str(ref[0]),
            "branch_types": branches,
            "semantic": "model_or_lora_path" if any(
                b in ("UNETLoader", "LoraLoaderModelOnly", "LoraLoader")
                for b in branches) else "unknown_non_sigma",
        })
    return coupled


def current_switch_value(graph: dict, chain: dict) -> bool | None:
    """读取工作流当前的控制变量值；读不到返回 None（不得猜测）。"""
    sw = graph.get(chain.get("switch_id") or "", {})
    inline = (sw.get("inputs") or {}).get("switch")
    if isinstance(inline, bool):
        return inline
    ctrl = graph.get(chain.get("control_id") or "", {})
    inputs = ctrl.get("inputs") or {}
    widgets = inputs.get("^widgets")
    if isinstance(widgets, list) and widgets and isinstance(widgets[0], bool):
        return widgets[0]
    for v in inputs.values():
        if isinstance(v, bool):
            return v
    return None


def _sigma_upstream_field(graph: dict, extend_id: str) -> str:
    """ExtendIntermediateSigmas 的 SIGMAS 上游输入名（API 图常见 sigmas）。"""
    inputs = graph.get(extend_id, {}).get("inputs") or {}
    for name, v in inputs.items():
        if _ref_class(graph, v) == "BasicScheduler":
            return name
    return "sigmas"


def _sampler_downstream(graph: dict, switch_id: str) -> tuple[str | None, bool]:
    """找吃这个开关输出的采样器，并判断采样器是否在到输出节点的路径上。"""
    sampler_id = None
    for nid, node in graph.items():
        if node.get("class_type") != "SamplerCustomAdvanced":
            continue
        for v in (node.get("inputs") or {}).values():
            if isinstance(v, list) and len(v) >= 2 and str(v[0]) == switch_id:
                sampler_id = nid
                break
        if sampler_id:
            break
    if sampler_id is None:
        return None, False
    return sampler_id, _reaches_output(graph, sampler_id)


def _reaches_output(graph: dict, start: str) -> bool:
    output_classes = {"SaveVideo", "SaveImage", "VHS_VideoCombine",
                      "TelaVideo", "TelaImage", "easy showAnything"}
    seen, stack = set(), [start]
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        node = graph.get(cur) or {}
        if node.get("class_type") in output_classes:
            return True
        for nid, node2 in graph.items():
            for v in (node2.get("inputs") or {}).values():
                if isinstance(v, list) and len(v) >= 2 and str(v[0]) == cur:
                    stack.append(nid)
    return False


# ---------------------------------------------------------------- 校验

def check_capability_registered() -> None:
    """[capability] 能力目录必须注册了 sampling.sigma_schedule。"""
    try:
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise SigmaError(f"[capability] 能力目录不可读：{exc}") from exc
    ids = {c.get("id")
           for cat in catalog.get("categories", [])
           for c in cat.get("capabilities", [])}
    if CAPABILITY_ID not in ids:
        raise SigmaError(f"[capability] 能力 {CAPABILITY_ID} 未注册进能力目录；"
                         "导演不能表达未注册的能力")
    impls = [i for i in catalog.get("implementations", [])
             if i.get("capability_id") == CAPABILITY_ID]
    if not impls:
        raise SigmaError(f"[capability] 能力 {CAPABILITY_ID} 没有任何已注册实现")


def check_parameter_catalog() -> None:
    """[catalog] 参数目录必须登记了 ExtendIntermediateSigmas 全部字段。"""
    sys.path.insert(0, str(REPO / "tools"))
    import parameter_catalog as pc  # noqa: PLC0415
    fields = {f for f, *_ in pc.CF_NODE_PARAMS.get("ExtendIntermediateSigmas", [])}
    missing = [f for f in EXTEND_FIELDS if f not in fields]
    if missing:
        raise SigmaError(f"[catalog] 参数目录缺少 ExtendIntermediateSigmas 字段：{missing}")
    bfields = {f for f, *_ in pc.CF_NODE_PARAMS.get("BasicScheduler", [])}
    bmissing = [f for f in SCHED_FIELDS if f not in bfields]
    if bmissing:
        raise SigmaError(f"[catalog] 参数目录缺少 BasicScheduler 字段：{bmissing}")


def check_topology(chains: list[dict]) -> None:
    """[topology] 每条链的角色节点必须齐全、控制变量必须存在。"""
    for c in chains:
        missing = [k for k in ("switch_id", "direct_scheduler_id", "extend_id",
                               "extend_scheduler_id", "control_id")
                   if not c.get(k)]
        if missing:
            raise SigmaError(f"[topology] sigma 链（switch={c.get('switch_id')}）"
                             f"缺少角色节点：{missing}；拓扑与已验证结构不符，拒绝套用")


def _check_values(label: str, sched: dict, extend: dict | None,
                  domains: dict | None = None) -> list[str]:
    """[range] 按真实节点定义（ComfyUI /object_info）校验类型与取值域。"""
    errs: list[str] = []
    dom = domains or NODE_DOMAINS
    dom_s = dom["BasicScheduler"]
    dom_e = dom["ExtendIntermediateSigmas"]
    sch = sched.get("scheduler")
    opts = dom_s["scheduler"]["options"]
    if not isinstance(sch, str) or not sch.strip():
        errs.append(f"{label}.scheduler 必须是非空字符串，得到 {sch!r}")
    elif sch not in opts:
        errs.append(f"{label}.scheduler={sch!r} 不在节点合法枚举 {opts} 中")
    steps = sched.get("steps")
    if (not isinstance(steps, int) or isinstance(steps, bool)
            or not (dom_s["steps"]["min"] <= steps <= dom_s["steps"]["max"])):
        errs.append(f"{label}.steps 必须是 "
                    f"{dom_s['steps']['min']}..{dom_s['steps']['max']} 的整数，得到 {steps!r}")
    den = sched.get("denoise")
    if (not isinstance(den, (int, float)) or isinstance(den, bool)
            or not (dom_s["denoise"]["min"] <= den <= dom_s["denoise"]["max"])):
        errs.append(f"{label}.denoise 必须是 "
                    f"{dom_s['denoise']['min']}..{dom_s['denoise']['max']} 数值，得到 {den!r}")
    if extend is not None:
        es = extend.get("steps")
        if (not isinstance(es, int) or isinstance(es, bool)
                or not (dom_e["steps"]["min"] <= es <= dom_e["steps"]["max"])):
            errs.append(f"{label}.extend.steps 必须是 "
                        f"{dom_e['steps']['min']}..{dom_e['steps']['max']} 的整数，得到 {es!r}")
        s0 = extend.get("start_at_sigma")
        if (not isinstance(s0, (int, float)) or isinstance(s0, bool)
                or not (dom_e["start_at_sigma"]["min"] <= s0
                        <= dom_e["start_at_sigma"]["max"])):
            errs.append(f"{label}.extend.start_at_sigma 必须 ∈ "
                        f"[{dom_e['start_at_sigma']['min']}, "
                        f"{dom_e['start_at_sigma']['max']}]，得到 {s0!r}")
        s1 = extend.get("end_at_sigma")
        if (not isinstance(s1, (int, float)) or isinstance(s1, bool)
                or not (dom_e["end_at_sigma"]["min"] <= s1
                        <= dom_e["end_at_sigma"]["max"])):
            errs.append(f"{label}.extend.end_at_sigma 必须 ∈ "
                        f"[{dom_e['end_at_sigma']['min']}, "
                        f"{dom_e['end_at_sigma']['max']}]，得到 {s1!r}")
        # 注意：节点定义没有 start/end 的大小约束。-1.0 是 start_at_sigma 的
        # 合法哨兵值，不得凭经验加 s0>=s1 之类的自造规则（文档 S3 禁止）。
        sp = extend.get("spacing")
        sopts = dom_e["spacing"]["options"]
        if not isinstance(sp, str) or not sp.strip():
            errs.append(f"{label}.extend.spacing 必须是非空字符串，得到 {sp!r}")
        elif sp not in sopts:
            errs.append(f"{label}.extend.spacing={sp!r} 不在节点合法枚举 {sopts} 中")
    return errs


def check_strategy(profile_name: str, overrides: dict | None = None,
                   domains: dict | None = None) -> dict:
    """[switch]/[range] 解析策略为具体参数集，非法即报错。返回合并后的有效参数。"""
    base = PROFILES.get(profile_name)
    if base is None:
        raise SigmaError(
            f"[range] 未知 sigma 策略 {profile_name!r}；可用：{list(PROFILES)}")
    eff = {
        "switch_value": base["switch_value"],
        "main": dict(base["main"]),
        "extend": dict(base["extend"]) if base["extend"] else None,
        "continuation": dict(base["continuation"]),
        "continuation_extend": (dict(base["continuation_extend"])
                                if base["continuation_extend"] else None),
    }
    for key, sub in (("main", "main"), ("extend", "extend"),
                     ("continuation", "continuation"),
                     ("continuation_extend", "continuation_extend")):
        if overrides and overrides.get(key) is not None:
            if not isinstance(overrides[key], dict):
                raise SigmaError(f"[range] 自定义 {key} 必须是对象")
            if eff[sub] is None and overrides[key]:
                raise SigmaError(f"[range] 策略 {profile_name} 的 {key} 路径不存在，"
                                 "不接受覆盖（换策略而不是硬塞参数）")
            eff[sub] = {**(eff[sub] or {}), **overrides[key]}
    errs = _check_values("main", eff["main"], eff["extend"], domains)
    if eff["continuation"]:
        errs += _check_values("continuation", eff["continuation"],
                              eff["continuation_extend"], domains)
    if errs:
        raise SigmaError("; ".join(errs))
    return eff


# ---------------------------------------------------------------- 展开

def expand(workflow_path: Path | str, profile: str,
           overrides: dict | None = None,
           check_layers: bool = True,
           target_sampler: str | None = None,
           domains: dict | None = None) -> dict:
    """把策略展开为 set_inputs 补丁 + 全链校验 trace。

    返回 {"set_inputs": {节点号: {字段: 值}}, "trace": {...}}；
    校验失败抛 SigmaError（分层前缀），绝不静默丢弃。
    target_sampler：多链工作流显式指定目标采样器节点号，避免默认取第一条。
    """
    trace: dict = {"schema": SCHEMA_ID, "profile": profile}
    if check_layers_enabled():
        check_capability_registered()
        check_parameter_catalog()
    graph, fmt = load_workflow(workflow_path)
    trace["workflow_format"] = fmt
    trace["graph_signature"] = graph_signature(graph)
    chains = discover(graph, target_sampler=target_sampler)
    check_topology(chains)
    eff = check_strategy(profile, overrides, domains=domains)
    main_chain = select_main_chain(chains, target_sampler=target_sampler)
    trace["target_sampler"] = target_sampler or str(main_chain["sampler_id"])
    cont_chains = [c for c in chains if c["role"] == "continuation" and not c["bypassed"]]

    # ---- [switch] 耦合保护：绝不把 #161 当成纯 Sigma 开关 --------------------
    # 控制变量若同时驱动模型/LoRA Switch，自动切换会连带改变模型路线。
    # 默认只接受"策略与当前活动路径一致"的请求；要切换必须显式确认耦合。
    coupling = detect_control_coupling(graph, chains)
    current = current_switch_value(graph, main_chain)
    trace["control_coupling"] = coupling
    trace["current_switch_value"] = current
    trace["control_exposed"] = False
    wanted = eff["switch_value"]
    if current is None:
        raise SigmaError("[switch] 无法从工作流读取当前 sigma 控制变量值；"
                         "拒绝在未知状态下套用策略（不猜开关）")
    if current != wanted:
        if coupling:
            coupled_desc = ", ".join(
                f"#{c['switch_id']}({c['semantic']}: {c['branch_types']})"
                for c in coupling)
            raise SigmaError(
                f"[switch] 当前活动 sigma 路径为 "
                f"{'on_true/extended' if current else 'on_false/direct'}，"
                f"策略 {profile!r} 需要切换控制变量，但该变量同时控制非 sigma 分支："
                f"{coupled_desc}。自动切换会连带改变模型/LoRA 路线，禁止。"
                "必须先在真实工作流中解耦控制信号（使本检测为空），再申请该策略；"
                "是否让模型路线随 Sigma 一起切换属于用户产品决策，不得由 AI 或配置静默替代。")
        trace["switch_change_requires_user_review"] = True

    patches: dict[str, dict] = {}

    # 控制变量处理：
    # * 有耦合 → 不写任何开关值（即使显式确认，也只写参数，拓扑改变须人工改图）；
    # * 无耦合且策略与当前一致 → 不写（无需改）；
    # * 无耦合且不一致 → 写开关（唯一允许程序化切换的情况）。
    if not coupling and current != wanted:
        sw_inline = (graph.get(main_chain["switch_id"], {}).get("inputs") or {}).get("switch")
        if isinstance(sw_inline, bool):
            patches.setdefault(str(main_chain["switch_id"]), {})["switch"] = wanted
        elif main_chain["control_id"]:
            ctrl_inputs = graph.get(main_chain["control_id"], {}).get("inputs") or {}
            field = next((k for k, v in ctrl_inputs.items()
                          if isinstance(v, bool) and not k.startswith("^")),
                         "^widgets[0]" if fmt == "ui" else "value")
            if field == "^widgets[0]":
                patches.setdefault(str(main_chain["control_id"]), {})["^widgets"] = [wanted]
            else:
                patches.setdefault(str(main_chain["control_id"]), {})[field] = wanted
        trace["control_written"] = True
    else:
        trace["control_written"] = False

    def sched_patch(node_id: str, values: dict) -> None:
        patch = patches.setdefault(str(node_id), {})
        for f in SCHED_FIELDS:
            if f in values:
                patch[f] = values[f]

    def extend_patch(node_id: str, values: dict) -> None:
        patch = patches.setdefault(str(node_id), {})
        for f in EXTEND_FIELDS:
            if f in values:
                patch[f] = values[f]

    # 独立开关若已切换，写目标路径而不是旧路径；耦合开关仍在上方拒绝。
    if wanted and eff["extend"]:
        sched_patch(main_chain["extend_scheduler_id"], eff["main"])
        extend_patch(main_chain["extend_id"], eff["extend"])
    elif not wanted:
        sched_patch(main_chain["direct_scheduler_id"], eff["main"])
    for c in cont_chains:
        if current and eff["continuation_extend"]:
            sched_patch(c["extend_scheduler_id"], eff["continuation"])
            extend_patch(c["extend_id"], eff["continuation_extend"])
        elif eff["continuation"]:
            sched_patch(c["direct_scheduler_id"], eff["continuation"])

    trace["chains"] = [{k: c.get(k) for k in ("role", "switch_id",
                                              "direct_scheduler_id", "extend_id",
                                              "extend_scheduler_id", "control_id",
                                              "sampler_id", "bypassed")}
                       for c in chains]
    trace["capability"] = CAPABILITY_ID
    trace["switch_value"] = eff["switch_value"]
    return {"set_inputs": patches, "trace": trace}


def ledger(workflow_path: Path | str, profile: str,
           overrides: dict | None = None,
           target_sampler: str | None = None,
           domains: dict | None = None) -> dict:
    """把策略生成 parameter-ledger/v1 片段（definitions + project 层）。

    mapping 来自结构发现（不猜节点号）；build 期会用 parameter_ledger.verify
    再核对一次节点/字段真实存在，两层校验互为独立证据。
    target_sampler：多链工作流显式指定目标采样器节点号。
    """
    if check_layers_enabled():
        check_capability_registered()
        check_parameter_catalog()
    graph, fmt = load_workflow(workflow_path)
    chains = discover(graph, target_sampler=target_sampler)
    check_topology(chains)
    eff = check_strategy(profile, overrides, domains=domains)
    main_chain = select_main_chain(chains, target_sampler=target_sampler)
    coupling = detect_control_coupling(graph, chains)
    current = current_switch_value(graph, main_chain)
    if current is None:
        raise SigmaError("[switch] 无法从工作流读取当前 sigma 控制变量值；拒绝生成映射")
    if current != eff["switch_value"]:
        raise SigmaError("[switch] 账本不写开关；先派生并验证目标整套工作流（含模型/LoRA），"
                         "再按真实活动路径生成映射")
    # 活动路径节点（按当前开关值，而不是策略期望值）
    if current and eff["extend"]:
        sched_node = main_chain["extend_scheduler_id"]
        extend_node = main_chain["extend_id"]
    elif not current:
        sched_node = main_chain["direct_scheduler_id"]
        extend_node = None
    else:
        raise SigmaError("[switch] 当前活动路径为扩展，但策略未提供扩展参数；"
                         "拒绝生成不完整映射")

    dom = domains or NODE_DOMAINS
    ds = dom["BasicScheduler"]
    de = dom["ExtendIntermediateSigmas"]
    defs: dict[str, dict] = {
        "sigma.main.scheduler": {
            "label": "Sigma 主链调度器", "engine": "comfyui", "type": "enum",
            "options": list(ds["scheduler"]["options"]),
            "mapping": {"node": sched_node, "field": "scheduler"},
        },
        "sigma.main.steps": {
            "label": "Sigma 主链步数", "engine": "comfyui", "type": "int",
            "range": {"min": ds["steps"]["min"], "max": ds["steps"]["max"]},
            "mapping": {"node": sched_node, "field": "steps"},
        },
        "sigma.main.denoise": {
            "label": "Sigma 主链去噪", "engine": "comfyui", "type": "float",
            "range": {"min": ds["denoise"]["min"], "max": ds["denoise"]["max"]},
            "mapping": {"node": sched_node, "field": "denoise"},
        },
    }
    project: dict[str, dict] = {
        "sigma.main.scheduler": {"value": eff["main"]["scheduler"]},
        "sigma.main.steps": {"value": eff["main"]["steps"]},
        "sigma.main.denoise": {"value": eff["main"]["denoise"]},
    }
    if extend_node:
        defs["sigma.main.extend.steps"] = {
            "label": "Sigma 扩展步数", "engine": "comfyui", "type": "int",
            "range": {"min": de["steps"]["min"], "max": de["steps"]["max"]},
            "mapping": {"node": extend_node, "field": "steps"},
        }
        defs["sigma.main.extend.start_at_sigma"] = {
            "label": "Sigma 扩展起始点", "engine": "comfyui", "type": "float",
            "range": {"min": de["start_at_sigma"]["min"],
                      "max": de["start_at_sigma"]["max"]},
            "mapping": {"node": extend_node, "field": "start_at_sigma"},
        }
        defs["sigma.main.extend.end_at_sigma"] = {
            "label": "Sigma 扩展结束点", "engine": "comfyui", "type": "float",
            "range": {"min": de["end_at_sigma"]["min"],
                      "max": de["end_at_sigma"]["max"]},
            "mapping": {"node": extend_node, "field": "end_at_sigma"},
        }
        defs["sigma.main.extend.spacing"] = {
            "label": "Sigma 扩展分布", "engine": "comfyui", "type": "enum",
            "options": list(de["spacing"]["options"]),
            "mapping": {"node": extend_node, "field": "spacing"},
        }
        for f in EXTEND_FIELDS:
            project[f"sigma.main.extend.{f}"] = {"value": eff["extend"][f]}
    # 控制变量不进账本：#161 同时驱动模型/LoRA Switch，不得暴露成"Sigma 开关"。
    # 拓扑解耦后若需要独立 sigma 控制信号，必须以新工作流原件重新发现并单独验证。
    return {
        "schema_version": "parameter-ledger/v1",
        "definitions": defs,
        "project": project,
        "sigma_trace": {
            "schema": SCHEMA_ID, "profile": profile,
            "graph_signature": graph_signature(graph),
            "workflow_format": fmt,
            "capability": CAPABILITY_ID,
            "current_switch_value": current,
            "control_coupling": coupling,
            "control_exposed": False,
            "target_sampler": target_sampler or str(main_chain["sampler_id"]),
            "control_note": "控制变量同时驱动非 sigma Switch，未解耦前不作为可覆盖参数暴露",
        },
    }


def check_layers_enabled() -> bool:
    """能力/目录两层校验默认开启；测试可用环境变量关掉以测隔离行为。"""
    import os  # noqa: PLC0415
    return os.environ.get("H3_SIGMA_SKIP_LAYERS") != "1"




def verify_propagation(cfg: dict, expected: dict) -> list[str]:
    """[propagation] 校验展开结果确实进入了 build-config 的 video workflows[].set_inputs。"""
    errs: list[str] = []
    video_files = {w.get("file") for w in cfg.get("workflows", [])
                   if isinstance(w, dict) and w.get("file")}
    target = None
    for w in cfg.get("workflows", []):
        if isinstance(w, dict) and w.get("file") == cfg.get("video_workflow"):
            target = w
            break
    if target is None and cfg.get("workflows"):
        target = cfg["workflows"][0]
    if target is None:
        return ["[propagation] build-config 没有 workflows 条目可承载 sigma 补丁"]
    actual = target.get("set_inputs") or {}
    exp = expected.get("set_inputs") or {}
    for nid, fields in exp.items():
        got = actual.get(nid)
        if not isinstance(got, dict):
            errs.append(f"[propagation] set_inputs 缺少节点 {nid}（目标 workflow="
                        f"{target.get('file')}；已声明文件={sorted(video_files)}）")
            continue
        for f, v in fields.items():
            if got.get(f) != v:
                errs.append(f"[propagation] 节点 {nid}.{f} 期望 {v!r}，实际 {got.get(f)!r}")
    return errs


# ---------------------------------------------------------------- CLI

def _cmd_discover(args) -> int:
    graph, fmt = load_workflow(args.workflow)
    chains = discover(graph, target_sampler=getattr(args, "target_sampler", None))
    out = {"schema": SCHEMA_ID, "workflow_format": fmt,
           "graph_signature": graph_signature(graph), "chains": chains}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def _cmd_expand(args) -> int:
    overrides = json.loads(args.overrides) if args.overrides else None
    result = expand(args.workflow, args.profile, overrides,
                    target_sampler=getattr(args, "target_sampler", None),
                    domains=live_domains(getattr(args, "server", None)))
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


def _cmd_ledger(args) -> int:
    overrides = json.loads(args.overrides) if args.overrides else None
    result = ledger(args.workflow, args.profile, overrides,
                    target_sampler=getattr(args, "target_sampler", None),
                    domains=live_domains(getattr(args, "server", None)))
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


def live_domains(server: str | None) -> dict | None:
    """Fetch live /object_info from a ComfyUI server and merge domains; None on failure."""
    if not server:
        return None
    try:
        import cf_http
        info = cf_http.request_json(str(server), "/object_info", timeout=5)
        return domains_from_object_info(info if isinstance(info, dict) else {})
    except Exception:
        return None


def _cmd_check(args) -> int:
    errors: list[str] = []
    try:
        check_capability_registered()
        check_parameter_catalog()
    except SigmaError as exc:
        errors.append(str(exc))
    live = live_domains(getattr(args, "server", None))
    root = Path(args.project).expanduser().resolve() if args.project else None
    if root is not None:
        cfg_path = root / "task" / "build-config.json"
        if cfg_path.is_file():
            cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
            sigma = (cfg.get("sampling") or {}).get("sigma_schedule")
            if sigma:
                try:
                    eff = check_strategy(sigma.get("profile", ""),
                                         sigma.get("overrides"), domains=live)
                    wf_file = cfg.get("video_workflow") or (
                        cfg.get("workflows") or [{}])[0].get("file")
                    wf_path = root / "workflows" / str(wf_file)
                    if not wf_path.is_file():
                        wf_path = root / str(wf_file)
                    if wf_path.is_file():
                        result = expand(wf_path, sigma.get("profile", ""),
                                        sigma.get("overrides"), domains=live)
                        errors += verify_propagation(cfg, result)
                    else:
                        errors.append(f"[topology] 视频工作流文件不存在：{wf_path}")
                except SigmaError as exc:
                    errors.append(str(exc))
            else:
                print("build-config 未声明 sampling.sigma_schedule；跳过工程级检查")
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False, indent=1))
        return 1
    print(json.dumps({"ok": True}, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Sigma 采样策略发现/校验/展开")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("discover", help="按结构发现 sigma 链")
    d.add_argument("--workflow", required=True)
    d.add_argument("--target-sampler", help="多链工作流显式指定目标采样器节点号")
    d.set_defaults(func=_cmd_discover)
    e = sub.add_parser("expand", help="把策略展开为 set_inputs 补丁")
    e.add_argument("--workflow", required=True)
    e.add_argument("--profile", required=True, choices=sorted(PROFILES))
    e.add_argument("--overrides", help="JSON：{main:{},extend:{},continuation:{}}")
    e.add_argument("--target-sampler", help="多链工作流显式指定目标采样器节点号")
    e.add_argument("--server", help="可选：从在线 ComfyUI /object_info 刷新枚举/范围域")
    e.set_defaults(func=_cmd_expand)
    lg = sub.add_parser("ledger", help="生成 parameter-ledger 片段（含发现映射）")
    lg.add_argument("--workflow", required=True)
    lg.add_argument("--profile", required=True, choices=sorted(PROFILES))
    lg.add_argument("--overrides", help="JSON：{main:{},extend:{},continuation:{}}")
    lg.add_argument("--target-sampler", help="多链工作流显式指定目标采样器节点号")
    lg.add_argument("--server", help="可选：从在线 ComfyUI /object_info 刷新枚举/范围域")
    lg.set_defaults(func=_cmd_ledger)
    c = sub.add_parser("check", help="校验能力注册/参数目录/工程穿透")
    c.add_argument("--project")
    c.add_argument("--server", help="可选：从在线 ComfyUI /object_info 刷新枚举/范围域")
    c.set_defaults(func=_cmd_check)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
