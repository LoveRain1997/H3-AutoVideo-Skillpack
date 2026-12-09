#!/usr/bin/env python3
"""Extract ordinary continuity references from the EARLY part of a segment.

Policy: normal continuity uses at most 2 stills from the previous segment's
early part (around 10% / 30% of duration). It never uses the last frame. These
stills enter the next segment as ordinary <Picture N>, carrying space, set
dressing, light direction, colour relationship and blocking — not camera,
framing, pose, support or momentum.

Usage:
  python tools/extract_early_refs.py segments/S01.mp4 --out-dir reference/continuity
  python tools/extract_early_refs.py segments/S01.mp4 --out-dir reference/continuity --count 1
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

RATIOS = (0.10, 0.30)          # early samples; the last frame is deliberately absent


def duration_seconds(path: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise SystemExit("ffprobe not found in PATH")
    r = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration",
                        "-of", "json", str(path)], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"ffprobe failed: {r.stderr[-600:]}")
    try:
        return float(json.loads(r.stdout)["format"]["duration"])
    except (KeyError, TypeError, ValueError):
        raise SystemExit(f"cannot read duration: {path}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract early continuity references (max 2)")
    ap.add_argument("video", help="previous segment video, e.g. segments/S01.mp4")
    ap.add_argument("--out-dir", default="reference/continuity")
    ap.add_argument("--count", type=int, default=2, choices=(1, 2),
                    help="policy allows at most 2 early frames")
    ap.add_argument("--prefix", default="", help="default: video stem")
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()

    src = Path(args.video)
    if not src.is_file():
        raise SystemExit(f"video not found: {src}")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = args.prefix or src.stem
    dur = duration_seconds(src)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("ffmpeg not found in PATH")

    made = []
    for i, ratio in enumerate(RATIOS[:args.count], 1):
        dst = out_dir / f"{prefix}_early{i:02d}.png"
        if dst.exists() and not args.overwrite:
            raise SystemExit(f"refusing to overwrite {dst}; pass --overwrite")
        # -ss before -i is fast seek; one frame is enough.
        r = subprocess.run([ffmpeg, "-v", "error", "-y", "-ss", f"{dur * ratio:.3f}",
                            "-i", str(src), "-frames:v", "1", str(dst)],
                           capture_output=True, text=True)
        if r.returncode != 0 or not dst.is_file() or dst.stat().st_size < 512:
            raise SystemExit(f"extract failed at {ratio:.0%}: {r.stderr[-600:]}")
        made.append({"picture_role": "previous_segment_early_frame",
                     "at_seconds": round(dur * ratio, 3),
                     "file": str(dst)})
    print(json.dumps({"source": str(src), "duration": round(dur, 3),
                      "references": made}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
