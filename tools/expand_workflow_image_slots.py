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
1-based Qwen autogrow). Injectors (Runner / make_workflow) fill slots from the
mapping's start_index.

Capacity review calls ``expansion_advice`` so that a unit whose continuity
inputs exceed the workflow's slots is told how to widen the workflow. Dropping
a continuity input to fit is never the remedy.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

H3_NODE = "MiniMaxH3ReferenceToVideo"
H3_MAX_SLOTS = 9
SLOT_FIELD = re.compile(r"(?:ref_images\.)?ref_image_(\d+)")


def wired_slots(graph, target_class=H3_NODE):
    """(reference node, sorted slot indices already wired); (None, None) if absent."""
    node = next((v for v in (graph or {}).values()
                 if isinstance(v, dict) and v.get("class_type") == target_class), None)
    if node is None:
        return None, None
    indices = set()
    for field in node.get("inputs") or {}:
        match = SLOT_FIELD.fullmatch(field)
        if match:
            indices.add(int(match[1]))
    return node, sorted(indices)


def expansion_advice(graph, engine, count, capacity):
    """How a unit with more pictures than workflow slots may be adapted legally."""
    if count > H3_MAX_SLOTS:
        return (f"{count} pictures exceed the {H3_NODE} maximum of {H3_MAX_SLOTS}; split the unit, or "
                "merge static references in the director design — dropping a continuity input to fit is not a fix")
    if engine != "comfyui":
        return (f"capacity {capacity} is fixed by the engine template; select a template with more image "
                "slots, or decide in the director design which references this unit needs — dropping a "
                "continuity input to fit is not a fix")
    node, indices = wired_slots(graph)
    if node is None:
        return (f"no {H3_NODE} node in the selected workflow, so it cannot take more pictures; select a "
                "multi-reference workflow — dropping a continuity input to fit is not a fix")
    need = count - len(indices)
    return (f"legal adaptation: widen the workflow by {need} slot(s) with "
            f"`python tools/expand_workflow_image_slots.py <workflow api json> --add {need} --out <derived json>`, "
            "register the derived workflow and rediscover — dropping a continuity input to fit is not a fix")


def expand_workflow(doc, add, *, target_class=H3_NODE, slot_prefix="ref_images.ref_image_",
                    start=0, max_slots=H3_MAX_SLOTS, scale=False):
    """Return (new workflow document, slots added). The input document is not modified."""
    if add < 1 or add > max_slots - start:
        raise ValueError(f"--add must be 1..{max_slots - start} (start={start}, max={max_slots})")
    doc = json.loads(json.dumps(doc))
    ref = next((k for k, v in doc.items()
                if isinstance(v, dict) and v.get("class_type") == target_class), None)
    if ref is None:
        raise ValueError(f"no {target_class} node found")

    existing = {int(k) for k in doc if k.isdigit()}
    next_id = max(existing) + 1
    wired = set()
    for f in doc[ref]["inputs"]:
        if f.startswith(slot_prefix):
            try:
                wired.add(int(f[len(slot_prefix):]))
            except ValueError:
                pass

    added = 0
    for i in range(start, max_slots):
        if i in wired:
            continue
        if added >= add:
            break
        src = str(next_id)
        next_id += 1
        doc[src] = {
            "inputs": {"image": f"ref_image_{i}.png"},
            "class_type": "LoadImage",
            "_meta": {"title": f"参考图 {i}", "cnr_id": "comfy-core", "ver": "0.33.0"},
        }
        out_id = src
        if scale:
            out_id = str(next_id)
            next_id += 1
            doc[out_id] = {
                "inputs": {"image": [src, 0], "upscale_method": "lanczos",
                           "megapixels": 1.0, "resolution_steps": 32},
                "class_type": "ImageScaleToTotalPixels",
                "_meta": {"title": f"参考图缩放 {i}", "cnr_id": "comfy-core", "ver": "0.33.0"},
            }
        doc[ref]["inputs"][f"{slot_prefix}{i}"] = [out_id, 0]
        added += 1
    return doc, added


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("workflow", help="API-format workflow JSON")
    ap.add_argument("--add", type=int, default=5, help="how many extra image slots to add")
    ap.add_argument("--out", required=True, help="output path (do NOT overwrite the original)")
    ap.add_argument("--target-class", default=H3_NODE,
                    help="class_type of the node owning the image slots")
    ap.add_argument("--slot-prefix", default="ref_images.ref_image_",
                    help="slot name prefix; slot = prefix + str(index)")
    ap.add_argument("--start", type=int, default=0,
                    help="first slot index to wire (0-based H3, 1-based Qwen autogrow)")
    ap.add_argument("--max-slots", type=int, default=H3_MAX_SLOTS,
                    help="total slot count of the target node")
    ap.add_argument("--scale", action="store_true",
                    help="insert an ImageScaleToTotalPixels chain per reference (Qwen)")
    a = ap.parse_args()

    try:
        doc, added = expand_workflow(json.loads(Path(a.workflow).read_text(encoding="utf-8")), a.add,
                                     target_class=a.target_class, slot_prefix=a.slot_prefix,
                                     start=a.start, max_slots=a.max_slots, scale=a.scale)
    except (OSError, ValueError) as exc:
        print(exc)
        return 2

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wired {added} slot(s) {a.slot_prefix}{a.start}.. on {a.target_class} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
