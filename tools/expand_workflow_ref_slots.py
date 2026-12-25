#!/usr/bin/env python3
"""Wire missing H3 Ref2VA reference-video / reference-audio slots in a ComfyUI API workflow.

H3's ``MiniMaxH3ReferenceToVideo`` optional inputs are autogrow: an API export only
contains a slot when it was connected in the UI.  A workflow exported for image-only
use therefore silently lacks ``ref_videos.ref_video_0`` / ``ref_audios.ref_audio_0``.
Run this before generation whenever the project declares video/audio references.

Usage:
  python tools/expand_workflow_ref_slots.py workflow.api.json --videos 1 --audios 1 --out workflow_refs.api.json

Adds one VHS_LoadVideo per missing video slot and one LoadAudio per missing audio slot;
already wired slots are kept untouched.  H3 node limit is 3 video slots and 3 audio slots.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

H3_NODE = "MiniMaxH3ReferenceToVideo"
MAX_SLOTS = 3
VIDEO_FIELD = "ref_videos.ref_video_{i}"
AUDIO_FIELD = "ref_audios.ref_audio_{i}"
WIRED_VIDEO = re.compile(r"ref_videos\.ref_video_(\d+)$")
WIRED_AUDIO = re.compile(r"ref_audios\.ref_audio_(\d+)$")

VHS_DEFAULTS = {
    "video": "example.mp4",
    "force_rate": 24,
    "custom_width": 448,
    "custom_height": 800,
    "frame_load_cap": 0,
    "skip_first_frames": 0,
    "select_every_nth": 1,
    "format": "None",
}


def wired_indices(inputs, pattern):
    return {int(m[1]) for k in (inputs or {}) if (m := pattern.fullmatch(k))}


def ensure_slots(doc, videos=0, audios=0, *, target_class=H3_NODE):
    """Return (new document, changes). Existing wired slots are preserved."""
    if videos < 0 or videos > MAX_SLOTS:
        raise ValueError(f"--videos must be 0..{MAX_SLOTS}")
    if audios < 0 or audios > MAX_SLOTS:
        raise ValueError(f"--audios must be 0..{MAX_SLOTS}")
    doc = json.loads(json.dumps(doc))
    ref = next((k for k, v in doc.items()
                if isinstance(v, dict) and v.get("class_type") == target_class), None)
    if ref is None:
        raise ValueError(f"no {target_class} node found")
    ins = doc[ref].setdefault("inputs", {})
    v_wired = wired_indices(ins, WIRED_VIDEO)
    a_wired = wired_indices(ins, WIRED_AUDIO)
    next_id = max([int(k) for k in doc if str(k).isdigit()] or [0]) + 1
    changes = []

    for i in range(videos):
        if i in v_wired:
            continue
        nid = str(next_id)
        next_id += 1
        doc[nid] = {
            "class_type": "VHS_LoadVideo",
            "inputs": dict(VHS_DEFAULTS),
            "_meta": {"title": f"参考视频 {i}"},
        }
        ins[VIDEO_FIELD.format(i=i)] = [nid, 0]
        changes.append(f"added {VIDEO_FIELD.format(i=i)} <- VHS_LoadVideo#{nid}")

    for i in range(audios):
        if i in a_wired:
            continue
        nid = str(next_id)
        next_id += 1
        doc[nid] = {
            "class_type": "LoadAudio",
            "inputs": {"audio": "example.wav"},
            "_meta": {"title": f"参考音频 {i}"},
        }
        ins[AUDIO_FIELD.format(i=i)] = [nid, 0]
        changes.append(f"added {AUDIO_FIELD.format(i=i)} <- LoadAudio#{nid}")

    return doc, changes


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("workflow", help="API-format workflow JSON")
    ap.add_argument("--videos", type=int, default=0, help="required video reference slots (0..3)")
    ap.add_argument("--audios", type=int, default=0, help="required audio reference slots (0..3)")
    ap.add_argument("--out", required=True, help="output path (do NOT overwrite the original)")
    ap.add_argument("--target-class", default=H3_NODE)
    a = ap.parse_args()

    try:
        doc, changes = ensure_slots(json.loads(Path(a.workflow).read_text(encoding="utf-8")),
                                    a.videos, a.audios, target_class=a.target_class)
    except (OSError, ValueError) as exc:
        print(exc)
        return 2

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if changes:
        print("\n".join(changes))
    else:
        print("all requested reference slots already wired")
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())