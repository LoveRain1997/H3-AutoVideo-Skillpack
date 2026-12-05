#!/usr/bin/env python3
"""One-pass workflow analyzer: produces a decision draft, not a full report.

Feeds workflow-to-api.md step 2. AI reviews the draft and only reads the raw
JSON further when the draft flags ambiguity. Stdlib only.

Usage:
  python tools/analyze_workflow.py <workflow.json> [--out draft.md]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

OUTPUT_TYPES = {"SaveVideo", "SaveImage", "VHS_VideoCombine", "CreateVideo"}
INPUT_SLOT_TYPES = {"LoadImage": "image", "LoadAudio": "audio",
                    "VHS_LoadVideo": "video", "LoadVideo": "video"}
LORA_TYPES = {"LoraLoader", "LoraLoaderModelOnly", "Power Lora Loader"}
SWITCH_TYPES = {"ComfySwitchNode"}
GROW_PREFIX = ("ref_images.ref_image_", "ref_videos.ref_video_",
               "ref_audios.ref_audio_", "ref_video_audio_")


def classify_lora(name: str) -> str:
    n = (name or "").lower()
    if any(k in n for k in ("turbo", "4step", "lightning", "lcm", "accel")):
        return "acceleration(default keep)"
    return "effect(ask user)"


def analyze_ui(doc: dict) -> dict:
    nodes = {n["id"]: n for n in doc["nodes"]}
    links = {l[0]: l for l in doc.get("links", [])}
    out = {"format": "ui", "node_count": len(nodes)}
    # input/output/lora/switch nodes
    slots, outputs, loras, switches = [], [], [], []
    for n in doc["nodes"]:
        t = n.get("type", "")
        if t in INPUT_SLOT_TYPES:
            wv = n.get("widgets_values") or []
            fname = next((x for x in wv if isinstance(x, str) and "." in x), None)
            slots.append({"id": n["id"], "kind": INPUT_SLOT_TYPES[t],
                          "mode": n.get("mode"), "file": fname})
        elif t in OUTPUT_TYPES:
            outputs.append({"id": n["id"], "type": t, "mode": n.get("mode")})
        elif t in LORA_TYPES:
            wv = json.dumps(n.get("widgets_values") or [], ensure_ascii=False)
            m = re.findall(r'"([^"]+\.(?:safetensors|pt))"', wv)
            loras.append({"id": n["id"], "type": t,
                          "strength": _lora_strength(wv),
                          "file": m[0] if m else None,
                          "class": classify_lora(m[0] if m else "")})
        elif t in SWITCH_TYPES:
            ctrl = _switch_control(n, nodes, links)
            switches.append({"id": n["id"], "controls": ctrl})
        elif t == "Fast Groups Bypasser":
            switches.append({"id": n["id"], "type": "rgthree-group-toggle",
                             "groups": _rgthree_groups(n)})
    out.update({**_grow_slots(doc["nodes"], links), **_groups(doc, nodes),
                **_chains(outputs, nodes, links)})
    out["input_slots"] = slots
    out["outputs"] = outputs
    out["loras"] = loras
    out["switches"] = switches
    notes = [n for n in doc["nodes"] if n.get("type") == "MarkdownNote"]
    out["author_notes"] = len(notes)
    return out


def _lora_strength(wv: str) -> float | None:
    m = re.search(r'"strength_model":\s*([\d.]+)', wv) or re.search(r'(\d+\.?\d*),\s*\d+\.?\d*\]', wv)
    return float(m.group(1)) if m else None


def _switch_control(n: dict, nodes: dict, links: dict) -> list[str]:
    """Follow bool sources feeding this switch and read both branch targets."""
    res = []
    for inp in n.get("inputs", []):
        lid = inp.get("link")
        if lid in links:
            src = nodes.get(links[lid][1], {})
            res.append(f"{inp.get('name')}<-{src.get('type')}#{src.get('id')}mode={src.get('mode')}")
    return res


def _rgthree_groups(n: dict) -> list[dict]:
    wv = n.get("widgets_values") or []
    groups = []
    for item in wv if isinstance(wv, list) else []:
        if isinstance(item, dict):
            groups.append({"title": item.get("title"), "on": item.get("on")})
        elif isinstance(item, str):
            groups.append({"title": item.split()[0] if item else item, "raw": True})
    return groups


def _grow_slots(ui_nodes: list[dict], links: dict) -> dict:
    """Count wired ref_image/ref_video/ref_audio slots on grow-type nodes."""
    res = {}
    for n in ui_nodes:
        wired = {}
        for inp in n.get("inputs", []):
            nm = inp.get("name", "")
            for p in GROW_PREFIX:
                if nm.startswith(p.split(".", 1)[-1].split("_0")[0] + "_") and re.search(r"_(\d+)$", nm):
                    idx = int(re.search(r"_(\d+)$", nm).group(1))
                    wired.setdefault(p, set()).add(idx if inp.get("link") is not None else -1 - idx)
        if wired:
            res[f"{n.get('type')}#{n['id']}"] = {
                p: {"wired": sorted(i for i in s if i >= 0),
                    "capacity_hint": max(s) + 1 if s else 0}
                for p, s in wired.items()}
    return {"grow_slots": res} if res else {}


def _groups(doc: dict, nodes: dict) -> dict:
    groups = []
    for g in doc.get("groups", []):
        b = g.get("bounding", [0, 0, 0, 0])
        members = [n["id"] for n in doc["nodes"]
                   if b[0] <= n.get("pos", [0, 0])[0] <= b[0] + b[2]
                   and b[1] <= n.get("pos", [0, 0])[1] <= b[1] + b[3]]
        bypassed = sum(1 for m in members if nodes[m].get("mode") == 4)
        groups.append({"title": g.get("title"), "members": len(members),
                       "bypassed": bypassed,
                       "state": "bypassed" if bypassed == len(members) and members else
                                ("active" if bypassed == 0 else "mixed")})
    return {"groups": groups}


def _chains(outputs: list[dict], nodes: dict, links: dict) -> dict:
    chains = []
    for o in outputs:
        reach, stack = set(), [o["id"]]
        while stack:
            nid = stack.pop()
            if nid in reach:
                continue
            reach.add(nid)
            for inp in nodes[nid].get("inputs", []):
                lid = inp.get("link")
                if lid in links and links[lid][1] not in reach:
                    stack.append(links[lid][1])
        has_cont = any(nodes[m].get("type") == "MiniMaxH3AddGuide" for m in reach)
        chains.append({"output": o["id"], "type": o["type"], "mode": o["mode"],
                       "nodes_in_chain": len(reach),
                       "kind": "continuation" if has_cont else "first/independent"})
    return {"chains": chains}


def analyze_api(doc: dict) -> dict:
    out = {"format": "api", "node_count": len(doc)}
    slots = [{"id": k, "kind": INPUT_SLOT_TYPES[v.get("class_type")],
              "file": (v.get("inputs") or {}).get("image") or (v.get("inputs") or {}).get("audio")
                      or (v.get("inputs") or {}).get("video")}
             for k, v in doc.items() if v.get("class_type") in INPUT_SLOT_TYPES]
    outputs = [{"id": k, "type": v.get("class_type")}
               for k, v in doc.items() if v.get("class_type") in OUTPUT_TYPES]
    loras = [{"id": k, "file": (v.get("inputs") or {}).get("lora_name"),
              "strength": (v.get("inputs") or {}).get("strength_model"),
              "class": classify_lora((v.get("inputs") or {}).get("lora_name"))}
             for k, v in doc.items() if v.get("class_type") in LORA_TYPES]
    grow = {}
    for k, v in doc.items():
        for f, val in (v.get("inputs") or {}).items():
            for p in GROW_PREFIX:
                if f.startswith(p) and re.search(r"_(\d+)$", f):
                    grow.setdefault(f"{v.get('class_type')}#{k}", {}).setdefault(p, []).append(f)
    out.update(input_slots=slots, outputs=outputs, loras=loras)
    if grow:
        out["grow_slots"] = grow
    return out


def suggestions(r: dict) -> list[str]:
    s = []
    chains = r.get("chains") or []
    if r["format"] == "ui":
        for g in r.get("groups", []):
            if g["state"] == "bypassed" and g["title"]:
                s.append(f"group '{g['title']}' fully bypassed -> enable via enable_continue_chain.py --group {g['title']}")
        cont = [c for c in chains if c["kind"] == "continuation" and c["mode"] == 4]
        if cont:
            leaf = next((c for c in cont if c["type"] == "VHS_VideoCombine"), cont[0])
            s.append(f"continuation chain bypassed (output {leaf['output']}) -> enable_continue_chain.py --output {leaf['output']}")
    elif not r.get("outputs"):
        s.append("no output node in API -> BLOCK: user must add output node in ComfyUI and re-export")
    imgs = [x for x in r.get("input_slots", []) if x["kind"] == "image" and x.get("mode") != 4]
    if len(imgs) <= 1:
        s.append(f"only {len(imgs)} active image slot -> expand_workflow_image_slots.py --add N if multi-image needed")
    for l in r.get("loras", []):
        if str(l.get("class", "")).startswith("effect"):
            s.append(f"effect LoRA {l.get('file')} -> ask user whether to disable")
    return s


def render(r: dict) -> str:
    L = [f"# workflow draft: {r['format']} format, {r['node_count']} nodes", ""]
    for c in r.get("chains", []):
        L.append(f"- chain: output {c['output']} ({c['type']}, mode={c.get('mode')}) "
                 f"-> {c['kind']}, {c['nodes_in_chain']} nodes")
    for g in r.get("groups", []):
        L.append(f"- group '{g['title']}': {g['members']} members, {g['bypassed']} bypassed [{g['state']}]")
    for s in r.get("input_slots", []):
        L.append(f"- input {s['kind']} node {s['id']} file={s.get('file')} mode={s.get('mode')}")
    for l in r.get("loras", []):
        L.append(f"- lora node {l['id']}: {l.get('file')} strength={l.get('strength')} [{l.get('class')}]")
    for sw in r.get("switches", []):
        L.append(f"- switch node {sw['id']}: {json.dumps(sw.get('controls') or sw.get('groups'), ensure_ascii=False)[:160]}")
    gs = r.get("grow_slots") or {}
    for k, v in gs.items():
        L.append(f"- grow slots {k}: {json.dumps(v, ensure_ascii=False)[:200]}")
    if r.get("author_notes"):
        L.append(f"- author MarkdownNotes: {r['author_notes']} (READ THEM - may contain usage constraints)")
    L += ["", "## suggested actions (AI reviews, do not blind-apply)"]
    s = suggestions(r)
    L += [f"- {x}" for x in s] if s else ["- none"]
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("workflow")
    ap.add_argument("--out", help="write markdown draft here (default stdout)")
    a = ap.parse_args()
    doc = json.loads(Path(a.workflow).read_text(encoding="utf-8"))
    r = analyze_ui(doc) if "nodes" in doc else analyze_api(doc)
    md = render(r)
    if a.out:
        Path(a.out).write_text(md, encoding="utf-8")
        print(f"written {a.out}")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
