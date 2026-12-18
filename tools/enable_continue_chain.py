#!/usr/bin/env python3
"""Enable the continuation chain of a UI-format workflow and export it as API.

The bundled default workflow carries two chains controlled by an rgthree
"Fast Groups Bypasser" node (id 198): group「首段」(first segment, active) and
group「续接」(continuation, bypassed). Toggling the group in the ComfyUI UI
flips every node's mode 0<->4. This tool replicates that toggle headlessly:
activate one group, bypass the other, then convert the UI graph to API via
the Runner's embedded converter. On the way out it adds the two guide-frame
nodes the official long-video workflow uses (see wire_guide_frame_chain).

Usage:
  python tools/enable_continue_chain.py <ui.json> --group 续接 --out <api.json>
  python tools/enable_continue_chain.py <ui.json> --output NODE_ID --out <api.json>

--group wins over --output. Node membership is decided by position inside the
group's bounding box (same rule rgthree uses).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "runner"))
import run_all as runner  # noqa: E402  (uses embedded ui_to_api)

OUTPUT_TYPES = ("VHS_VideoCombine", "SaveVideo", "CreateVideo", "SaveImage")


def group_members(doc: dict, title: str) -> set[int]:
    members: set[int] = set()
    for g in doc.get("groups", []):
        if g.get("title") != title:
            continue
        bx, by, bw, bh = g["bounding"]
        for n in doc["nodes"]:
            x, y = n.get("pos", [0, 0])
            if bx <= x <= bx + bw and by <= y <= by + bh:
                members.add(n["id"])
    return members



def upstream_ids(nodes, links, target):
    seen, stack = set(), [target]
    while stack:
        node = stack.pop()
        if node in seen or node not in nodes:
            continue
        seen.add(node)
        for port in nodes[node].get("inputs", []):
            if port.get("link") in links:
                stack.append(links[port["link"]][1])
    return seen


def auto_output(nodes, links, outputs):
    candidates = []
    for oid in outputs:
        if nodes[oid]["type"] not in ("SaveVideo", "VHS_VideoCombine"):
            continue
        chain = upstream_ids(nodes, links, oid)
        if any(nodes[k]["type"] == "MiniMaxH3AddGuide" for k in chain):
            candidates.append(oid)
    saves = [n for n in candidates if nodes[n]["type"] == "SaveVideo"]
    if len(candidates) > 1 and len(saves) == 1:
        # Prefer a native SaveVideo only when both exports share the same sampler.
        paths = [{k for k in upstream_ids(nodes, links, n) if "Sampler" in nodes[k]["type"]}
                 for n in candidates]
        if paths[0] and all(path == paths[0] for path in paths):
            return saves
    return candidates


def bind_models(nodes, links, target):
    """Only reuse a unique active MODEL feeding the same consumer type."""
    def model_edge(link):
        ports = nodes[link[1]].get("outputs") or []
        return 0 <= link[2] < len(ports) and ports[link[2]].get("type") == "MODEL"
    reach = upstream_ids(nodes, links, target)
    for edge in links.values():
        if edge[3] not in reach or edge[-1] != "MODEL" or model_edge(edge):
            continue
        consumer = nodes[edge[3]]["type"]
        sources = {(v[1], v[2]) for v in links.values() if v[-1] == "MODEL"
                   and nodes[v[3]]["type"] == consumer and v[4] == edge[4]
                   and nodes[v[3]].get("mode", 0) == 0 and model_edge(v)
                   and nodes[v[1]].get("mode", 0) == 0}
        if len(sources) != 1:
            raise ValueError(f"{consumer}#{edge[3]} 无法唯一绑定真实 MODEL")
        edge[1], edge[2] = sources.pop()
        print(f"MODEL {edge[1]} → {consumer}#{edge[3]}")


def guide_map(api):
    from capability_decision import _upstream
    outputs = [k for k, v in api.items() if v["class_type"] == "SaveVideo"]
    if len(outputs) != 1:
        raise ValueError("需要唯一 SaveVideo 输出")
    active, unknown = _upstream(api, outputs[0])
    samplers = [n for n in active if api[n]["class_type"] in
                ("SamplerCustomAdvanced", "SamplerCustom", "KSampler", "KSamplerAdvanced")]
    guides = {k for n in samplers for k in _upstream(api, n)[0]
              if api[k]["class_type"] == "MiniMaxH3AddGuide"}
    if unknown or len(guides) != 1:
        raise ValueError("保存路径无法确认唯一 AddGuide 与采样器")
    guide = api[guides.pop()]["inputs"]
    if guide.get("frame_idx") != 0:
        raise ValueError("同镜头续接要求 frame_idx=0")
    upstream, unknown = _upstream(api, guide["image"][0])
    loaders = [n for n in upstream if api[n]["class_type"].startswith("VHS_LoadVideo")
               and "video" in api[n]["inputs"]]
    if unknown or len(loaders) != 1:
        raise ValueError("无法确定唯一的引导视频输入")
    return {"video_input": {"node": loaders[0], "field": "video"},
            "video_output": {"node": outputs[0]}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("workflow", help="UI-format workflow JSON (nodes/links)")
    ap.add_argument("--group", help="group title to ACTIVATE (e.g. 续接); the other "
                                    "output-bearing groups get bypassed")
    ap.add_argument("--output", type=int, help="output node id of the continuation chain")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    doc = json.loads(Path(a.workflow).read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in doc["nodes"]}
    links = {l[0]: l for l in doc.get("links", [])}

    outputs = [n["id"] for n in doc["nodes"] if n.get("type") in OUTPUT_TYPES]
    members = None
    if a.group:
        members = group_members(doc, a.group)
        if not members:
            print(f"group {a.group!r} not found or empty")
            return 2
        # pick the LEAF output inside the group: SaveVideo first (videos key is
        # the only accepted product kind since 2026-12-06); VHS_VideoCombine
        # (gifs key) is a legacy fallback for bases that ship no SaveVideo.
        by_type: dict[str, list[int]] = {}
        for oid in outputs:
            if oid in members:
                by_type.setdefault(nodes[oid].get("type"), []).append(oid)
        leaf = (by_type.get("SaveVideo") or by_type.get("VHS_VideoCombine")
                or by_type.get("SaveImage") or [])
        if not leaf:
            print(f"no leaf output inside group {a.group!r}; outputs in group={sorted(by_type.items())}")
            return 2
        activate = {leaf[0]}
        deactivate = set()
    elif a.output is not None:
        activate = {a.output}
        deactivate = set()
    else:
        bypassed = auto_output(nodes, links, outputs)
        if len(bypassed) != 1:
            print(f"cannot auto-detect: AddGuide outputs = {bypassed}; use --group or --output")
            return 2
        activate = {bypassed[0]}
        deactivate = set()

    target = next(iter(activate))
    if target not in nodes:
        print(f"output node {target} not found")
        return 2

    try:
        bind_models(nodes, links, target)
    except ValueError as exc:
        print(exc)
        return 3
    reach = upstream_ids(nodes, links, target)

    enabled = 0
    for n in reach:
        if nodes[n].get("mode") == 4:
            nodes[n]["mode"] = 0
            enabled += 1
    # Deactivate other chains' outputs; the converter's orphan pruning removes
    # the rest of the inactive chain automatically (no group mirroring needed).
    disabled = 0
    for oid in outputs:
        if oid in reach:
            continue  # 启用链上的输出类节点（如链内 CreateVideo）不能反手旁路
        if oid != target and nodes[oid].get("mode") == 0:
            nodes[oid]["mode"] = 4
            disabled += 1

    api, warns = runner.ui_to_api(doc)
    if not any(v.get("class_type") in runner.OUTPUT_CLASSES for v in api.values()):
        print("converted graph has no output node - aborting")
        return 2
    # 引导帧（2026-12-15）：补官方长视频的两个节点——取上一段尾 22 帧 + 加噪。
    # 底稿续接组原来只挂了单帧/几帧，这里直接补进图里，不另加命令行开关。
    for c in runner.wire_guide_frame_chain(api):
        print(f"  引导帧: {c}")
    # AddGuide 不能只是“节点存在”：必须接到实际 guider/sampler，且 image 来自视频。
    guide_errs = runner.addguide_wiring_errors(api, "续接链")
    if guide_errs:
        print("AddGuide 未真正接通，拒绝写出可运行工作流：")
        for e in guide_errs:
            print("  -", e)
        return 3
    # SaveVideo 契约加固（2026-12-06）：
    # 1) 启用的 VHS_LoadVideo 统一 format=None（AnimateDiff 默认是隐患）
    # 2) 链上残留的 VHS_VideoCombine（gifs 键，Runner 不接受）整体替换为
    #    CreateVideo + SaveVideo（videos 键）——两条默认底稿的续接组叶子都是 VHS
    fixed_lv = 0
    for v in api.values():
        if v.get("class_type") == "VHS_LoadVideo":
            ins = v.get("inputs", {})
            if ins.get("format") not in (None, "video"):
                ins["format"] = "None"
                fixed_lv += 1
    swapped = []
    for nid, v in list(api.items()):
        if v.get("class_type") != "VHS_VideoCombine":
            continue
        ins = v.get("inputs", {})
        cv_id = f"{nid}_cv"
        sv_id = f"{nid}_sv"
        api[cv_id] = {"class_type": "CreateVideo", "inputs": {
            "images": ins.get("images"), "audio": ins.get("audio"),
            "fps": ins.get("frame_rate", 24), "bit_depth": 8,
            "color_space": "sRGB", "chroma_subsampling": "auto", "codec": "none"}}
        api[sv_id] = {"class_type": "SaveVideo", "inputs": {
            "video": [cv_id, 0],
            "filename_prefix": ins.get("filename_prefix") or "h3_continue"}}
        del api[nid]
        swapped.append(f"{nid} -> {cv_id}+{sv_id}")
    for s in swapped:
        print(f"  SaveVideo 契约: VHS_VideoCombine {s}")
    try:
        mapping = guide_map(api)
    except ValueError as exc:
        print(exc)
        return 3
    print("video_map patch " + json.dumps(mapping))
    out = Path(a.out)
    if out.resolve() == Path(a.workflow).resolve():
        print("派生工作流不能覆盖原图")
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(api, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    cts = {}
    for v in api.values():
        cts[v.get("class_type")] = cts.get(v.get("class_type"), 0) + 1
    print(f"enabled {enabled} bypassed nodes on the chain, disabled {disabled} other-chain nodes")
    print(f"API nodes: {len(api)} | key nodes:")
    for k in ("MiniMaxH3AddGuide", "VHS_LoadVideo", "MiniMaxH3ReferenceToVideo",
              "LoadImage", "LoadAudio", "VHS_VideoCombine"):
        if k in cts:
            print(f"  {k}: {cts[k]}")
    print(f"warnings: {len(warns)}")
    for w in warns[:8]:
        print("  ", w[:120])
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())