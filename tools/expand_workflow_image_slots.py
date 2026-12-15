#!/usr/bin/env python3
"""Add extra LoadImage nodes to a ComfyUI API workflow and wire them into a
multi-slot image input (autogrow or fixed-N).

Usage:
  python tools/expand_workflow_image_slots.py <api.json> --add 5 --out <new.json>
  # Qwen image-to-image (autogrow, 1-based slots, each image scaled):
  python tools/expand_workflow_image_slots.py <api.json> --add 2 --out new.json \
      --target-class TextEncodeQwenImage21 --slot-prefix "images.image_" \
      --start 1 --max-slots 16 --scale

The default (no target options) targets MiniMaxH3ReferenceToVideo's
ref_images.ref_image_0..8, as shipped by the dance default workflow.

Slot wiring follows the task's declared inputs: each reference gets its own
enabled LoadImage chain; the slot pattern starts at --start (0-based H3,
1-based Qwen autogrow). Injectors (Runner / make_workflow) fill slots from
the mapping's start_index.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("workflow", help="API-format workflow JSON")
    ap.add_argument("--add", type=int, default=5, help="how many extra image slots to add")
    ap.add_argument("--out", required=True, help="output path (do NOT overwrite the original)")
    ap.add_argument("--target-class", default="MiniMaxH3ReferenceToVideo",
                    help="class_type of the node owning the image slots")
    ap.add_argument("--slot-prefix", default="ref_images.ref_image_",
                    help="slot name prefix; slot = prefix + str(index)")
    ap.add_argument("--start", type=int, default=0,
                    help="first slot index to wire (0-based H3, 1-based Qwen autogrow)")
    ap.add_argument("--max-slots", type=int, default=9,
                    help="total slot count of the target node")
    ap.add_argument("--scale", action="store_true",
                    help="insert an ImageScaleToTotalPixels chain per reference (Qwen)")
    a = ap.parse_args()

    if a.add < 1 or a.add > a.max_slots - a.start:
        print(f"--add must be 1..{a.max_slots - a.start} (start={a.start}, max={a.max_slots})")
        return 2

    p = Path(a.workflow)
    doc = json.loads(p.read_text(encoding="utf-8"))
    ref = next((k for k, v in doc.items()
                if isinstance(v, dict) and v.get("class_type") == a.target_class), None)
    if ref is None:
        print(f"no {a.target_class} node found")
        return 2

    existing = {int(k) for k in doc if k.isdigit()}
    next_id = max(existing) + 1

    wired = set()
    for f in doc[ref]["inputs"]:
        if f.startswith(a.slot_prefix):
            try:
                wired.add(int(f[len(a.slot_prefix):]))
            except ValueError:
                pass

    added = 0
    for i in range(a.start, a.max_slots):
        if i in wired:
            continue
        if added >= a.add:
            break
        src = str(next_id)
        next_id += 1
        doc[src] = {
            "inputs": {"image": f"ref_image_{i}.png"},
            "class_type": "LoadImage",
            "_meta": {"title": f"参考图 {i}", "cnr_id": "comfy-core", "ver": "0.33.0"},
        }
        out_id = src
        if a.scale:
            out_id = str(next_id)
            next_id += 1
            doc[out_id] = {
                "inputs": {"image": [src, 0], "upscale_method": "lanczos",
                           "megapixels": 1.0, "resolution_steps": 32},
                "class_type": "ImageScaleToTotalPixels",
                "_meta": {"title": f"参考图缩放 {i}", "cnr_id": "comfy-core", "ver": "0.33.0"},
            }
        doc[ref]["inputs"][f"{a.slot_prefix}{i}"] = [out_id, 0]
        added += 1

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wired {added} slot(s) {a.slot_prefix}{a.start}.. on {a.target_class} (node {ref}) -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
