#!/usr/bin/env python3
"""Compiled execution-capability context for one project (P8-D2).

This tool does **not** define capabilities. It reads the existing sources:
  - project.json / task/build-config.json (fixed engine + workflow pointer)
  - the actual ComfyUI workflow or Tela template
  - continuity_capability.py (continuity-capability/v1)
  - templates/tela/profiles.json (upstream registration)
  - runner/run_all.py paths (video_input / AddGuide wiring)
and compiles a read-only snapshot for AI context.

Hard rules:
  - missing engine/workflow/parse error => `unknown`, never default comfyui
  - `available` requires the actual workflow/template and the Runner path
  - bypassed node with a real derivation tool => `available_after_derivation`
  - `allowed` is kept separate from capability status
  - snapshot is not persisted into project.json and is not a new registry
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import continuity_capability as cc  # noqa: E402

SCHEMA = "compiled-execution-context/v1"
STATUSES = ("available", "available_after_derivation", "unavailable", "unknown")
CONTINUITY_IDS = cc.CAPABILITY_IDS
CF_GUIDE_HINT = "MiniMaxH3ReferenceToVideo"
CF_LOADER_HINT = "VHS_LoadVideo"
CF_ADDGUIDE = "MiniMaxH3AddGuide"
TELA_VIDEO_CLASS = "TelaVideo"


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig")), ""
    except FileNotFoundError:
        return None, f"文件不存在：{path}"
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"读取失败：{path}（{exc}）"


def _sha(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _fact(namespace: str, cid: str, status: str, *, allowed=None,
          verification="static_evidence", evidence=None, reason="",
          derivation=None, scope="") -> dict:
    assert status in STATUSES, status
    out = {"namespace": namespace, "id": cid, "status": status,
           "allowed": allowed, "verification_level": verification,
           "evidence": list(evidence or []), "reason": reason}
    if derivation:
        out["derivation"] = derivation
    if scope:
        out["scope"] = scope
    return out


def _graph_kind(graph: dict) -> str:
    if isinstance(graph, dict) and isinstance(graph.get("nodes"), list):
        return "ui"
    return "api"


def _ui_mode_map(graph: dict) -> dict:
    return {str(n.get("id")): int(n.get("mode") or 0)
            for n in (graph.get("nodes") or []) if isinstance(n, dict)}


def _api_node_map(graph: dict) -> dict:
    return {str(k): v for k, v in graph.items()
            if isinstance(v, dict) and v.get("class_type")}


def _node_map(graph: dict) -> dict:
    if _graph_kind(graph) == "api":
        return _api_node_map(graph)
    return {str(n.get("id")): {"class_type": n.get("type") or "",
                               "mode": int(n.get("mode") or 0)}
            for n in (graph.get("nodes") or []) if isinstance(n, dict)}


def _links_of(graph: dict) -> list[tuple[str, str]]:
    """Return (from_node, to_node) edges for UI or API graph."""
    edges: list[tuple[str, str]] = []
    if _graph_kind(graph) == "ui":
        for lnk in graph.get("links") or []:
            if isinstance(lnk, list) and len(lnk) >= 4:
                edges.append((str(lnk[1]), str(lnk[3])))
        return edges
    for nid, node in _api_node_map(graph).items():
        ins = node.get("inputs") or {}
        if not isinstance(ins, dict):
            continue
        for v in ins.values():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], (str, int)):
                edges.append((str(v[0]), str(nid)))
    return edges


def _path_connected(graph: dict, path: list[str]) -> bool:
    """Every consecutive pair in path must be a real edge."""
    if len(path) < 2:
        return False
    edges = set(_links_of(graph))
    return all((str(a), str(b)) in edges for a, b in zip(path, path[1:]))


def _reaches_output(graph: dict, start: str) -> tuple[bool, str]:
    nodes = cc._nodes_of(graph)
    ok, sink = cc._reaches_output(graph, str(start), nodes)
    return bool(ok), str(sink or "")


def _cf_guide_edges(graph: dict, h3: list[str], loaders: list[str]) -> set[tuple[str, str]]:
    """真实 loader→H3 连线；不是「两个节点都在」就算接通。"""
    h3s, loads = set(h3), set(loaders)
    if _graph_kind(graph) == "api":
        out = set()
        for nid in h3:
            inputs = (graph.get(nid) or {}).get("inputs") or {}
            for key, val in inputs.items():
                if not str(key).startswith("ref_videos"):
                    continue
                if isinstance(val, list) and len(val) == 2 and str(val[0]) in loads:
                    out.add((str(val[0]), nid))
        return out
    return {(a, b) for a, b in _links_of(graph) if a in loads and b in h3s}


def _cf_video_mapping(graph: dict, loaders: list[str],
                      video_map: dict | None) -> tuple[list[dict], list[str]]:
    """工程映射是否真的把源视频交给这些 loader。

    只认 Runner 会消费的两种写法：video_input / video_input_slots。
    节点必须就是 loader；字段必须真实存在于该 loader 的输入里。
    """
    nodes = {n["id"]: n for n in cc._nodes_of(graph)}
    loads = set(loaders)
    valid: list[dict] = []
    issues: list[str] = []
    vm = (video_map or {}).get("video_input")
    if isinstance(vm, dict) and vm.get("node"):
        nid = str(vm.get("node"))
        field = str(vm.get("field") or "video")
        ph = str(vm.get("placeholder_field") or "")
        if nid not in loads:
            issues.append(f"video_input.node={nid} 不是视频加载节点")
        elif ph and "{i}" in ph:
            expanded = [ph.replace("{i}", str(i)) for i in range(8)]
            hit = next((f for f in expanded
                        if f in (nodes.get(nid) or {}).get("keys", set())), "")
            if hit:
                valid.append({"node": nid, "field": hit})
            else:
                issues.append(f"video_input.placeholder_field={ph} 展开后没有字段存在于节点 {nid}")
        elif field in (nodes.get(nid) or {}).get("keys", set()):
            valid.append({"node": nid, "field": field})
        else:
            issues.append(f"video_input.field={field} 不在节点 {nid} 的输入里")
    slots = (video_map or {}).get("video_input_slots")
    if isinstance(slots, list):
        for i, slot in enumerate(slots):
            if not isinstance(slot, dict) or not slot.get("node"):
                issues.append(f"video_input_slots[{i}] 缺少 node")
                continue
            nid = str(slot["node"])
            field = str(slot.get("field") or "video")
            if nid not in loads:
                issues.append(f"video_input_slots[{i}].node={nid} 不是视频加载节点")
            elif field not in (nodes.get(nid) or {}).get("keys", set()):
                issues.append(f"video_input_slots[{i}].field={field} 不在节点 {nid} 的输入里")
            else:
                valid.append({"node": nid, "field": field})
    return valid, issues


def _cf_guide_status(graph: dict, label: str, video_map: dict | None = None) -> dict:
    nodes = _node_map(graph)
    h3 = [nid for nid, n in nodes.items()
          if CF_GUIDE_HINT in str(n.get("class_type") or "")]
    if not h3:
        return _fact("creative-decision-feature", "guide_video", "unavailable",
                     evidence=[f"{label}: 没有 {CF_GUIDE_HINT}"],
                     reason="当前工作流没有 H3 Ref2VA 节点，视频参考引导不可用")
    loaders = [nid for nid, n in nodes.items()
               if CF_LOADER_HINT in str(n.get("class_type") or "")]
    if not loaders:
        return _fact("creative-decision-feature", "guide_video", "unavailable",
                     evidence=[f"{label}: {CF_GUIDE_HINT} 存在，但没有 {CF_LOADER_HINT}"],
                     reason="没有视频解码加载节点，ref_videos 没有帧序列来源")
    wired = _cf_guide_edges(graph, h3, loaders)
    if not wired:
        return _fact("creative-decision-feature", "guide_video", "unavailable",
                     evidence=[f"{label}: loader 与 H3 ref_videos 之间没有真实连线"],
                     reason="节点存在但未接到 ref_videos，不能算可用")
    active = [a for a, _ in wired if int(nodes[a].get("mode") or 0) == 0]
    bypassed = [a for a, _ in wired if int(nodes[a].get("mode") or 0) != 0]
    if not any(_reaches_output(graph, h3id)[0] for h3id in h3):
        return _fact("creative-decision-feature", "guide_video", "unavailable",
                     allowed=True,
                     evidence=[f"{label}: {CF_LOADER_HINT}→{CF_GUIDE_HINT} 已接，但 H3 不在输出链"],
                     reason="参考视频帧没有进入生成输出链，节点存在也不能算可用")
    mapped, map_issues = _cf_video_mapping(graph, loaders, video_map)
    wired_ids = {a for a, _ in wired}
    mapped = [m for m in mapped if str(m.get("node") or "") in wired_ids]
    if active and mapped:
        return _fact("creative-decision-feature", "guide_video", "available",
                     allowed=True, verification="runner_path_confirmed",
                     evidence=[f"{label}: {CF_LOADER_HINT} 节点 {','.join(active)} active",
                               f"H3 节点 {','.join(h3)} 有 ref_videos 输入",
                               "video_map 映射：" + json.dumps(mapped, ensure_ascii=False)],
                     reason="视频加载节点 active，工程映射指向该节点，Runner 可注入帧序列")
    if active and not mapped:
        return _fact(
            "creative-decision-feature", "guide_video", "available_after_derivation",
            allowed=True, evidence=[f"{label}: loader active，但工程没有有效 video_input 映射"]
            + map_issues[:3],
            reason="工作流路径存在，但当前工程没有声明 Runner 注入映射；补映射后才可用",
            derivation={
                "method": "在 task/build-config.json 的 video_map 增加 video_input"
                          "（node=当前 VHS_LoadVideo，field=video，source=source_video）",
                "preconditions": ["映射节点必须是当前工作流里的 VHS_LoadVideo",
                                  "字段必须存在于该节点 inputs",
                                  "loader 到 H3 ref_videos 的连线不变"],
                "validation": ["重新运行本快照，guide_video 应为 available",
                               "用 run_all.py --check 预检 video_input 映射"],
            })
    if bypassed:
        return _fact(
            "creative-decision-feature", "guide_video", "available_after_derivation",
            allowed=True, evidence=[f"{label}: {CF_LOADER_HINT} 节点 {','.join(bypassed)} mode=4"]
            + (["已有映射：" + json.dumps(mapped, ensure_ascii=False)] if mapped else map_issues[:2]),
            reason="默认工作流视频加载链被 bypass；派生启用且映射有效后才可用",
            derivation={
                "method": "复制当前工作流，把 VHS_LoadVideo 对应节点 mode 置 0，"
                          "保持 ref_videos.ref_video_0 连线，重新导出 API；"
                          "并在 video_map.video_input 指向该节点",
                "preconditions": ["节点 id 与 class_type 不变",
                                  "video_map/video_input 指向该加载节点，field 存在于节点 inputs",
                                  "ref_videos.ref_video_0 连线仍指向 H3 节点"],
                "validation": ["重新运行本快照，guide_video 应为 available",
                               "用 run_all.py --check 预检 video_input 映射"],
            })
    return _fact("creative-decision-feature", "guide_video", "unknown",
                 evidence=[f"{label}: 无法判断加载节点状态"],
                 reason="工作流解析不完整，不能判定可用或不可用")


def _addguide_errors(graph: dict, label: str) -> list[str]:
    """复用 Runner 的接线检查；UI 图先转 API，不按节点名猜。"""
    sys.path.insert(0, str(REPO / "runner"))
    try:
        import run_all as runner
        api = graph
        if _graph_kind(graph) == "ui":
            api, _ = runner.ui_to_api(graph)
        return runner.addguide_wiring_errors(api, label)
    except Exception as exc:
        return [f"{label}: 无法核对 AddGuide 接线（{exc}）"]


def _cf_addguide_status(graph: dict, label: str) -> dict:
    nodes = _node_map(graph)
    guides = [nid for nid, n in nodes.items()
              if CF_ADDGUIDE in str(n.get("class_type") or "")]
    if not guides:
        return _fact("creative-decision-feature", "addguide", "unavailable",
                     allowed=False, evidence=[f"{label}: 没有 {CF_ADDGUIDE}"],
                     reason="当前工作流没有 AddGuide 节点")
    active = [nid for nid in guides if int(nodes[nid].get("mode") or 0) == 0]
    bypassed = [nid for nid in guides if int(nodes[nid].get("mode") or 0) != 0]
    if active:
        errs = _addguide_errors(graph, label)
        if errs:
            return _fact("creative-decision-feature", "addguide", "unavailable",
                         allowed=True, evidence=errs[:3],
                         reason="AddGuide 节点 active，但没有接到 BasicGuider/采样器或视频上游，不能算可用")
        return _fact("creative-decision-feature", "addguide", "available",
                     allowed=None, verification="static_evidence",
                     evidence=[f"{label}: {CF_ADDGUIDE} 节点 {','.join(active)} active",
                               "Runner addguide_wiring_errors 通过"],
                     reason="AddGuide 已进入实际 guider/sampler 路径；跨段仍受 shot_id/时长政策约束")
    if bypassed:
        tool = REPO / "tools" / "enable_continue_chain.py"
        if not tool.is_file():
            return _fact("creative-decision-feature", "addguide", "unknown",
                         allowed=None,
                         evidence=[f"{label}: 节点 {','.join(bypassed)} bypass；无派生工具"],
                         reason="AddGuide 被 bypass，且找不到可执行的派生方案，不能猜测可用")
        return _fact(
            "creative-decision-feature", "addguide", "available_after_derivation",
            allowed=None, evidence=[f"{label}: {CF_ADDGUIDE} 节点 {','.join(bypassed)} mode=4"],
            reason="默认续接链被 bypass；已有派生工具可启用并验证接线",
            derivation={
                "method": "python tools/enable_continue_chain.py <workflow-ui.json> "
                          "--group 续接 --out <workflow.api.json>",
                "preconditions": ["工作流仍含续接分组与 MiniMaxH3AddGuide",
                                  "派生输出通过 runner.addguide_wiring_errors()"],
                "validation": ["重新运行本快照，addguide 应为 available",
                               "构建期 addguide 政策检查同一 shot_id/时长"],
            })
    return _fact("creative-decision-feature", "addguide", "unknown",
                 allowed=None, evidence=[f"{label}: 无法判断 AddGuide 状态"],
                 reason="工作流解析不完整，不能判定可用或不可用")


def _tela_facts(template: dict, label: str, profiles: dict,
                video_map: dict | None = None) -> list[dict]:
    ins = {}
    for v in template.values():
        if isinstance(v, dict) and isinstance(v.get("inputs"), dict):
            ins = v["inputs"]
            break
    facts = []
    video_slots = [k for k in ins if str(k).startswith("ref_video_")]
    video_slot = bool(video_slots)
    vm = (video_map or {}).get("video_input") or {}
    node_id = str(vm.get("node") or "")
    field = str(vm.get("field") or "")
    node_inputs = ((template.get(node_id) or {}).get("inputs")
                   if isinstance(template.get(node_id), dict) else None)
    node_ok = isinstance(node_inputs, dict)
    field_ok = bool(field) and field in (node_inputs or {}) and field.startswith("ref_video_")
    runner_consumes = video_slot and node_ok and field_ok
    if runner_consumes:
        facts.append(_fact("creative-decision-feature", "guide_video", "available",
                           allowed=True, verification="runner_path_confirmed",
                           evidence=[f"{label}: 模板节点 {node_id} 含槽 {field}",
                                     "runner/run_all.py: video_input → ref_video_*"],
                           reason="模板实际节点/槽位与 Runner 注入路径同时成立"))
    elif video_slot:
        issues = []
        if not node_ok:
            issues.append(f"video_input.node={node_id or '缺失'} 不是模板实际节点")
        if node_ok and not field_ok:
            issues.append(f"video_input.field={field or '缺失'} 不在节点 {node_id} 的输入里")
        facts.append(_fact("creative-decision-feature", "guide_video", "unknown",
                           allowed=None, evidence=[f"{label}: 模板含 {','.join(video_slots)}"]
                           + issues,
                           reason="模板有槽，但工程映射没有精确指向实际节点与槽位，不能判可用"))
    else:
        facts.append(_fact("creative-decision-feature", "guide_video", "unavailable",
                           allowed=False, evidence=[f"{label}: 模板无 ref_video_0"],
                           reason="当前 Tela 模板没有视频参考槽"))

    units = ((profiles or {}).get("capability_units") or {}).get("units") or {}
    cg = units.get("video.control_guides") or {}
    upstream = cg.get("upstream") or {}
    if upstream.get("supported") is False:
        facts.append(_fact("creative-decision-feature", "addguide", "unavailable",
                           allowed=False, evidence=[str(upstream.get("evidence") or "")],
                           reason="当前 Tela 基线没有 --guides；--refmod 不是引导视频"))
    elif "guides" in ins:
        facts.append(_fact("creative-decision-feature", "addguide", "unknown",
                           allowed=None, verification="static_evidence",
                           evidence=[f"{label}: 模板含 guides 槽"],
                           reason="模板有 guides 槽，但 Runner 无 guides 注入路径，不能判可用"))
    else:
        facts.append(_fact("creative-decision-feature", "addguide", "unavailable",
                           allowed=False, evidence=[f"{label}: 模板无 guides 槽",
                                                    "runner/run_all.py: 无 guides 通道"],
                           reason="Tela 没有等价 AddGuide 控制链"))

    if "lora" in ins:
        facts.append(_fact("creative-decision-feature", "lora_slots", "available",
                           allowed=True, verification="static_evidence",
                           evidence=[f"{label}: 模板 lora 槽"], reason="模板消费 lora 列表"))
    else:
        facts.append(_fact("creative-decision-feature", "lora_slots", "unavailable",
                           allowed=False, evidence=[f"{label}: 模板无 lora 槽"],
                           reason="模板没有 LoRA 输入槽"))
    return facts


def _cf_feature_facts(graph: dict, label: str,
                      video_map: dict | None = None) -> list[dict]:
    facts = [_cf_guide_status(graph, label, video_map), _cf_addguide_status(graph, label)]
    nodes = _node_map(graph)
    lora = [nid for nid, n in nodes.items()
            if "lora" in str(n.get("class_type") or "").lower()]
    live = [nid for nid in lora
            if int(nodes[nid].get("mode") or 0) == 0 and _reaches_output(graph, nid)[0]]
    if live:
        facts.append(_fact("creative-decision-feature", "lora_slots", "available",
                           allowed=True, verification="static_evidence",
                           evidence=[f"{label}: LoRA 节点 {','.join(live)} active 且在输出链"],
                           reason="LoRA 节点进入生成路径；具体模型与强度仍走 LoRA 决策制度"))
    elif lora:
        facts.append(_fact("creative-decision-feature", "lora_slots", "unknown",
                           allowed=None,
                           evidence=[f"{label}: 发现 LoRA 节点 {','.join(lora)}，但未接入输出链"],
                           reason="节点存在不等于 LoRA 真正生效，不能对导演宣称可加载任意 LoRA"))
    else:
        facts.append(_fact("creative-decision-feature", "lora_slots", "unavailable",
                           allowed=False, evidence=[f"{label}: 没有 LoRA 节点"],
                           reason="工作流没有 LoRA 节点"))
    return facts


def _continuity_facts(engine: str, graph, template, label: str, ok: bool) -> list[dict]:
    if not ok:
        return [_fact("continuity-capability/v1", cid, "unknown", allowed=None,
                      evidence=[], reason="工作流/模板输入不完整，不能按空图判不可用",
                      scope=label) for cid in CONTINUITY_IDS]
    if engine == "tela":
        inputs = {}
        for v in (template or {}).values():
            if isinstance(v, dict) and isinstance(v.get("inputs"), dict):
                inputs = v["inputs"]
                break
        doc = cc.compute_capabilities("tela", template_inputs=inputs,
                                      workflow_label=label)
    else:
        doc = cc.compute_capabilities("comfyui", graph=graph, workflow_label=label)
    out = []
    caps = doc.get("capabilities") or {}
    for cid in CONTINUITY_IDS:
        cap = caps.get(cid) or {}
        status = "available" if cap.get("available") else "unavailable"
        out.append(_fact("continuity-capability/v1", cid, status,
                         allowed=bool(cap.get("allowed")),
                         verification="static_evidence",
                         evidence=cap.get("evidence") or [],
                         reason=cap.get("reason") or "", scope=label))
    return out


def _workflow_business(cfg: dict, workflows: list[dict], top: str) -> list[str]:
    """把 build-config 里真实的段级工作流选择挂回 workflows[]。

    build-config 合同只在 scenes.overrides.<sid>.video_workflow 写段级选择；
    workflows[] 本身没有 mode/scene_id 字段。这里不发明关联系统，只读取
    已有选择并把无法判断的情况写成 unknown。
    """
    by_declared = {str(wf.get("declared") or ""): wf for wf in workflows}
    diagnostics: list[str] = []
    top_wf = by_declared.get(top)

    def bind(declared: str, sid: str, source: str) -> None:
        wf = by_declared.get(declared)
        if not wf:
            diagnostics.append(
                f"{source} 的 {sid} 指向未在 workflows[] 声明的工作流：{declared}；"
                "该段工作流归属 unknown")
            return
        biz = wf.setdefault("business", {})
        ids = biz.setdefault("segment_ids", [])
        if sid not in ids:
            ids.append(sid)
        biz.setdefault("selection_source", source)

    scenes = cfg.get("scenes") if isinstance(cfg.get("scenes"), dict) else {}
    overrides = scenes.get("overrides") if isinstance(scenes.get("overrides"), dict) else {}
    for sid, ov in overrides.items():
        if isinstance(ov, dict) and ov.get("video_workflow"):
            bind(str(ov["video_workflow"]), str(sid), "scenes.overrides")
    for row in scenes.get("list") or []:
        if isinstance(row, dict) and row.get("video_workflow"):
            bind(str(row["video_workflow"]), str(row.get("id") or "?"), "scenes.list")
    default_wf = (scenes.get("defaults") or {}).get("video_workflow") \
        if isinstance(scenes.get("defaults"), dict) else None
    if default_wf:
        bind(str(default_wf), "*", "scenes.defaults")

    if top_wf:
        biz = top_wf.setdefault("business", {})
        biz.setdefault("role", "default_video_workflow")
    elif len(workflows) > 1:
        for wf in workflows:
            wf.setdefault("business", {}).setdefault("selection", "unknown")
        diagnostics.append("工程有多份工作流但没有 video_workflow 默认选择；"
                           "不得把多份工作流能力取并集，须按段确认")
    return diagnostics


def _project_facts(project: Path) -> tuple[dict, list[dict]]:
    """Read engine/workflows without rerouting; return (sources, workflow entries)."""
    proj, perr = _read_json(project / "project.json")
    cfg, cerr = _read_json(project / "task" / "build-config.json")
    proj = proj if isinstance(proj, dict) else {}
    cfg = cfg if isinstance(cfg, dict) else {}
    engine = str(proj.get("engine") or cfg.get("engine") or "").lower()
    source = "project.json" if proj.get("engine") else (
        "task/build-config.json" if cfg.get("engine") else "")
    pe = str(proj.get("engine") or "").lower()
    ce = str(cfg.get("engine") or "").lower()
    if pe in ("comfyui", "tela") and ce in ("comfyui", "tela") and pe != ce:
        engine = ""
        source = ""
        conflict = f"project.json engine={pe} 与 build-config engine={ce} 矛盾；不得默认任一引擎"
    else:
        conflict = ""
    diagnostics = []
    if conflict:
        diagnostics.append(conflict)
    if engine not in ("comfyui", "tela"):
        if perr:
            diagnostics.append(perr)
        if cerr:
            diagnostics.append(cerr)
        diagnostics.append("工程没有固定 engine；不得默认 comfyui")
        return {"engine": "", "engine_source": "", "diagnostics": diagnostics}, []

    workflows = []
    wfs = cfg.get("workflows") if isinstance(cfg.get("workflows"), list) else []
    for i, wf in enumerate(wfs):
        if not isinstance(wf, dict):
            continue
        raw = str(wf.get("file") or "")
        if raw:
            business = {k: wf[k] for k in
                        ("mode", "task_mode", "scene_id", "scene_ids",
                         "job_id", "job_ids", "segment_id", "segment_ids")
                        if k in wf}
            workflows.append({"label": f"workflows[{i}]", "path": project / raw,
                              "declared": raw, "business": business,
                              "source": wf.get("source")})
    top = str(proj.get("video_workflow") or cfg.get("video_workflow") or "")
    if not workflows and top:
        workflows.append({"label": "video_workflow", "path": project / top,
                          "declared": top, "business": {"role": "video_workflow"},
                          "source": ""})
    if not workflows:
        diagnostics.append("工程没有声明实际工作流；不得用包内默认模板冒充")
    diagnostics += _workflow_business(cfg, workflows, top)
    return {"engine": engine, "engine_source": source,
            "project": str(project), "video_map": proj.get("video_map") or {},
            "diagnostics": diagnostics}, workflows


def collect(project: Path, repo: Path = REPO) -> dict:
    project = Path(project).resolve()
    sources, workflows = _project_facts(project)
    engine = sources.get("engine") or ""
    facts: list[dict] = []
    diagnostics = list(sources.pop("diagnostics", []))
    profiles_doc = {}
    profiles_path = repo / "templates" / "tela" / "profiles.json"
    if profiles_path.is_file():
        profiles_doc, _ = _read_json(profiles_path)

    if not engine:
        facts = [_fact("continuity-capability/v1", cid, "unknown", allowed=None,
                       reason="工程引擎缺失，不能默认 comfyui", scope="project")
                 for cid in CONTINUITY_IDS]
        facts += [_fact("creative-decision-feature", fid, "unknown", allowed=None,
                        reason="工程引擎缺失，不能默认 comfyui", scope="project")
                  for fid in ("guide_video", "addguide", "lora_slots")]
        return {"snapshot_type": SCHEMA, "project": {"engine": "", "engine_source": ""},
                "sources": {"profiles": {"path": str(profiles_path),
                                          "sha256": _sha(profiles_path)}},
                "facts": facts, "diagnostics": diagnostics}

    for wf in workflows:
        path = Path(wf["path"])
        label = wf["label"]
        doc, err = _read_json(path)
        if err or not isinstance(doc, dict):
            diagnostics.append(err or f"{label}: 工作流不是对象")
            facts += [_fact("continuity-capability/v1", cid, "unknown", allowed=None,
                            reason=err or "工作流解析失败", scope=label)
                      for cid in CONTINUITY_IDS]
            facts += [_fact("creative-decision-feature", fid, "unknown", allowed=None,
                            reason=err or "工作流解析失败", scope=label)
                      for fid in ("guide_video", "addguide", "lora_slots")]
            continue
        if engine == "comfyui":
            facts += [{**f, "scope": label}
                      for f in _cf_feature_facts(doc, label, sources.get("video_map"))]
            facts += _continuity_facts("comfyui", doc, None, label, True)
        else:
            facts += [{**f, "scope": label}
                      for f in _tela_facts(doc, label, profiles_doc,
                                           sources.get("video_map"))]
            facts += _continuity_facts("tela", None, doc, label, True)

    if not workflows:
        for scope in ("project",):
            facts += [_fact("continuity-capability/v1", cid, "unknown", allowed=None,
                            reason="工程未声明实际工作流", scope=scope)
                      for cid in CONTINUITY_IDS]

    source_docs = {"profiles": {"path": str(profiles_path),
                                 "sha256": _sha(profiles_path),
                                 "status": "verified" if profiles_doc else "missing"},
                   "project": {"path": str(project / "project.json"),
                               "sha256": _sha(project / "project.json")},
                   "build_config": {"path": str(project / "task" / "build-config.json"),
                                    "sha256": _sha(project / "task" / "build-config.json")},
                   "policy": {"path": str(REPO / "references" / "generation-continuity-policy.md"),
                              "sha256": _sha(REPO / "references" / "generation-continuity-policy.md")}}
    wf_sources = []
    for wf in workflows:
        p = Path(wf["path"])
        wf_sources.append({"label": wf["label"], "path": str(p), "sha256": _sha(p),
                           "status": "verified" if p.is_file() else "missing",
                           "business": wf.get("business") or {},
                           "source": wf.get("source") or ""})
    source_docs["workflows"] = wf_sources
    source_docs["continuity"] = {"schema_version": "continuity-capability/v1",
                                 "source": "tools/continuity_capability.py",
                                 "sha256": _sha(REPO / "tools" / "continuity_capability.py")}
    source_docs["snapshot_compiler"] = {
        "path": str(REPO / "tools" / "engine_capability_snapshot.py"),
        "sha256": _sha(REPO / "tools" / "engine_capability_snapshot.py")}
    source_docs["derivation_tools"] = [
        {"path": str(REPO / "tools" / "enable_continue_chain.py"),
         "sha256": _sha(REPO / "tools" / "enable_continue_chain.py")},
    ]
    source_docs["runner"] = {"source": "runner/run_all.py",
                             "sha256": _sha(REPO / "runner" / "run_all.py"),
                             "status": "inspected"}
    return {"snapshot_type": SCHEMA,
            "project": {"engine": engine, "engine_source": sources.get("engine_source")},
            "sources": source_docs, "facts": facts,
            "diagnostics": [d for d in diagnostics if d]}


def revalidate(snapshot: dict, project: Path | None = None) -> dict:
    """消费旧快照前重算全部来源指纹；变化的作用域一律降为 unknown。

    快照本身不是权威：调用方拿到快照后必须先过这一关，再交给导演上下文。
    project 只在快照缺少配置路径时用于补定位，不能改写快照结论。
    """
    import copy
    doc = copy.deepcopy(snapshot)
    sources = doc.get("sources") or {}
    engine = str((doc.get("project") or {}).get("engine") or "")
    stale_scopes: dict[str, str] = {}
    notes: list[str] = []

    def changed(key: str, fallback: Path | None, label: str,
                preferred: Path | None = None) -> bool:
        src = sources.get(key) or {}
        p = Path(str(preferred or src.get("path") or fallback or ""))
        old = str(src.get("sha256") or "")
        if not str(p) or not p.is_file():
            if not old:
                return False          # 可选来源本来就没有指纹，不因此判过期
            notes.append(f"{label}已不存在：{p}")
            return True
        if not old:
            notes.append(f"{label} 在采样时缺失、现在出现：{p}")
            return True
        if _sha(p) != old:
            notes.append(f"{label} SHA256 已变化：{p}")
            return True
        return False

    project_changed = changed(
        "project", (project / "project.json") if project else None, "project.json",
        (project / "project.json") if project else None)
    build_changed = changed(
        "build_config", (project / "task" / "build-config.json") if project else None,
        "build-config.json",
        (project / "task" / "build-config.json") if project else None)
    profiles_changed = changed("profiles", None, "profiles.json")
    runner_changed = changed("runner", REPO / "runner" / "run_all.py", "runner/run_all.py")
    continuity_changed = changed(
        "continuity", REPO / "tools" / "continuity_capability.py",
        "continuity_capability.py")
    policy_changed = changed(
        "policy", REPO / "references" / "generation-continuity-policy.md",
        "generation-continuity-policy.md")
    compiler_changed = changed(
        "snapshot_compiler", REPO / "tools" / "engine_capability_snapshot.py",
        "engine_capability_snapshot.py")
    derivation_changed = False
    for tool in sources.get("derivation_tools") or []:
        p = Path(str(tool.get("path") or ""))
        old = str(tool.get("sha256") or "")
        if p.is_file() and old and _sha(p) != old:
            notes.append(f"派生工具已变化：{p}")
            derivation_changed = True
        elif old and not p.is_file():
            notes.append(f"派生工具已不存在：{p}")
            derivation_changed = True

    for wf in sources.get("workflows") or []:
        label = str(wf.get("label") or "")
        p = Path(str(wf.get("path") or ""))
        if not p.is_file():
            stale_scopes[label] = f"工作流已不存在：{p}"
        elif wf.get("sha256") and _sha(p) != wf.get("sha256"):
            stale_scopes[label] = f"工作流 SHA256 已变化：{p}"

    if not (project_changed or build_changed or profiles_changed or runner_changed
            or continuity_changed or policy_changed or compiler_changed
            or derivation_changed or stale_scopes):
        return doc

    for f in doc.get("facts") or []:
        namespace = str(f.get("namespace") or "")
        scope = str(f.get("scope") or "")
        why = ""
        if compiler_changed:
            why = "快照编译器已变化，旧计算结果必须重新采集"
        elif derivation_changed and (f.get("derivation")
                                     or f.get("status") == "available_after_derivation"):
            why = "派生工具已变化，旧派生方法必须重新验证"
        elif project_changed or build_changed:
            why = "工程配置已变化，必须重新采集"
        elif scope in stale_scopes:
            why = stale_scopes[scope]
        elif continuity_changed and namespace == "continuity-capability/v1":
            why = "连续性能力合同代码已变化，必须重新计算"
        elif policy_changed and namespace == "continuity-capability/v1":
            why = "连续性政策已变化，allowed 必须重新判断"
        elif profiles_changed and namespace == "creative-decision-feature" \
                and engine == "tela":
            why = "profiles.json 已变化，上游登记必须重新核对"
        elif runner_changed and (namespace == "creative-decision-feature"
                                 or f.get("verification_level") == "runner_path_confirmed"):
            why = "Runner 注入/消费路径已变化，必须重新核对"
        if why:
            f["status"] = "unknown"
            f["allowed"] = None
            f["reason"] = why + "；不能沿用旧结论"
            f.pop("derivation", None)
    doc.setdefault("diagnostics", []).extend(notes + list(stale_scopes.values()))
    return doc


def verify_tela_evidence(evidence: dict, project: Path | None, decisions: Path) -> list[str]:
    """模板有槽还不够：Runner 必须真的消费这个字段。"""
    from final_format import _resolve_doc_path, _template_slots
    tp = _resolve_doc_path(str(evidence.get("template") or ""), project, decisions)
    doc, err = _read_json(tp)
    if err or not isinstance(doc, dict):
        return [f"模板不可读：{tp}（{err}）"]
    slot = str(evidence.get("slot") or "")
    if not slot:
        return ["Tela 证据缺少 slot"]
    if slot not in _template_slots(tp):
        return [f"Tela 模板没有槽位 {slot}"]
    sys.path.insert(0, str(REPO / "runner"))
    try:
        import run_all as runner
        consumed = set(runner.TELA_JSON_FIELDS)
    except Exception as exc:
        return [f"无法读取 Runner 消费表：{exc}"]
    consumed |= {"lora", "chain_last_frame"}
    if slot.startswith(("ref_image_", "ref_video_", "ref_audio_")) or slot in ("audio",):
        # 这些槽由 image_input / video_input / audio_input 分支注入，不是 JSON 一等字段
        consumed.add(slot)
    if slot not in consumed:
        return [f"Runner 不消费 Tela 槽位 {slot}，模板有槽也不能算可用"]
    return []


def verify_cf_evidence(evidence: dict, project: Path | None, decisions: Path) -> list[str]:
    """Recompute reachability/consumer_path from the graph, not the claim."""
    from final_format import _graph_nodes, _resolve_doc_path
    wf = _resolve_doc_path(str(evidence.get("workflow") or ""), project, decisions)
    doc, err = _read_json(wf)
    if err or not isinstance(doc, dict):
        return [f"工作流不可读：{wf}（{err}）"]
    nodes = _graph_nodes(wf)
    nid = str(evidence.get("node_id") or "")
    if nid not in nodes:
        return [f"节点 {nid} 不在工作流里"]
    errors = []
    path = [str(x) for x in (evidence.get("consumer_path") or [])]
    if path:
        if not _path_connected(doc, path):
            errors.append("consumer_path 不是真实连通路径：" + "→".join(path))
        if path[0] != nid:
            errors.append(f"consumer_path 起点 {path[0]} 与 node_id {nid} 不一致")
        last_cls = str((nodes.get(path[-1]) or {}).get("class_type") or "")
        ok, sink = _reaches_output(doc, path[-1])
        if not ok and not re.search(r"(save|preview|combine|output)", last_cls, re.I):
            errors.append("consumer_path 末端没有走到输出/采样链")
    else:
        errors.append("缺少 consumer_path，无法证明消费路径")
    ok, sink = _reaches_output(doc, nid)
    if not ok:
        errors.append("节点下游没有走到输出/采样链，reachable 不能为 true")
    return errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="编译当前工程的能力事实快照（只读）")
    ap.add_argument("project")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", help="可选：写出快照副本用于审计（不写回工程配置）")
    a = ap.parse_args(argv)
    doc = collect(Path(a.project), REPO)
    text = json.dumps(doc, ensure_ascii=False, indent=2)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
