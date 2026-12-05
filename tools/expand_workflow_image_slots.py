#!/usr/bin/env python3
"""Add extra LoadImage nodes to a ComfyUI API workflow and wire them into
MiniMaxH3ReferenceToVideo's ref_image_N slots.

Usage:
  python tools/expand_workflow_image_slots.py <api.json> --add 5 --out <new.json>

The default workflow ships with only ref_image_0 connected. This tool adds
LoadImage nodes (137 is the existing one) and wires ref_image_1..N,
so Runner's auto-scan injection can use up to 1+N reference images.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

MAX_SLOTS = 9  # MiniMaxH3ReferenceToVideo exposes ref_image_0 .. ref_image_8


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("workflow", help="API-format workflow JSON")
    ap.add_argument("--add", type=int, default=5, help="how many extra image slots to add")
    ap.add_argument("--out", required=True, help="output path (do NOT overwrite the original)")
    a = ap.parse_args()
    if a.add < 1 or a.add > MAX_SLOTS - 1:
        print(f"--add must be 1..{MAX_SLOTS - 1}")
        return 2

    p = Path(a.workflow)
    doc = json.loads(p.read_text(encoding="utf-8"))
    ref = next((k for k, v in doc.items()
                if v.get("class_type") == "MiniMaxH3ReferenceToVideo"), None)
    if ref is None:
        print("no MiniMaxH3ReferenceToVideo node found")
        return 2

    existing = {int(k) for k in doc if k.isdigit()}
    load_ids = [k for k, v in doc.items() if v.get("class_type") == "LoadImage"]
    next_id = max(existing) + 1

    # find which ref_image_N are already wired
    wired = set()
    for f in doc[ref]["inputs"]:
        if f.startswith("ref_images.ref_image_"):
            try:
                wired.add(int(f.rsplit("_", 1)[1]))
            except ValueError:
                pass

    added = 0
    for i in range(1, MAX_SLOTS):
        if i in wired:
            continue
        if added >= a.add:
            break
        nid = str(next_id)
        next_id += 1
        doc[nid] = {
            "inputs": {"image": f"ref_image_{i}.png"},
            "class_type": "LoadImage",
            "_meta": {"title": f"参考图 {i}", "cnr_id": "comfy-core", "ver": "0.33.0"},
        }
        doc[ref]["inputs"][f"ref_images.ref_image_{i}"] = [nid, 0]
        added += 1

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    wired_now = set()
    for f in doc[ref]["inputs"]:
        if f.startswith("ref_images.ref_image_"):
            try:
                wired_now.add(int(f.rsplit("_", 1)[1]))
            except ValueError:
                pass
    print(f"added {added} image slot(s); total LoadImage={len(load_ids)+added}; "
          f"ref slots wired={sorted(wired_now)}")
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
