#!/usr/bin/env python3
"""Enable the continuation chain of a UI-format workflow and export it as API.

The bundled default workflow carries two chains controlled by an rgthree
"Fast Groups Bypasser" node (id 198): group「首段」(first segment, active) and
group「续接」(continuation, bypassed). Toggling the group in the ComfyUI UI
flips every node's mode 0<->4. This tool replicates that toggle headlessly:
activate one group, bypass the other, then convert the UI graph to API via
the Runner's embedded converter.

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
        # pick the LEAF output inside the group: prefer VHS_VideoCombine then
        # SaveVideo; a CreateVideo feeding another output is not a leaf.
        by_type: dict[str, list[int]] = {}
        for oid in outputs:
            if oid in members:
                by_type.setdefault(nodes[oid].get("type"), []).append(oid)
        leaf = (by_type.get("VHS_VideoCombine") or by_type.get("SaveVideo")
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
        bypassed = [n for n in outputs if nodes[n].get("mode") == 4]
        if len(bypassed) != 1:
            print(f"cannot auto-detect: bypassed outputs = {bypassed}; use --group or --output")
            return 2
        activate = {bypassed[0]}
        deactivate = set()

    target = next(iter(activate))
    if target not in nodes:
        print(f"output node {target} not found")
        return 2

    # reverse-reachability from the target output
    reach: set[int] = set()
    stack = [target]
    while stack:
        nid = stack.pop()
        if nid in reach:
            continue
        reach.add(nid)
        for inp in nodes[nid].get("inputs", []):
            lid = inp.get("link")
            if lid in links:
                src = links[lid][1]
                if src not in reach:
                    stack.append(src)

    enabled = 0
    for n in reach:
        if nodes[n].get("mode") == 4:
            nodes[n]["mode"] = 0
            enabled += 1
    # Deactivate other chains' outputs; the converter's orphan pruning removes
    # the rest of the inactive chain automatically (no group mirroring needed).
    disabled = 0
    for oid in outputs:
        if oid != target and nodes[oid].get("mode") == 0:
            nodes[oid]["mode"] = 4
            disabled += 1

    api, warns = runner.ui_to_api(doc)
    if not any(v.get("class_type") in runner.OUTPUT_CLASSES for v in api.values()):
        print("converted graph has no output node - aborting")
        return 2
    out = Path(a.out)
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
