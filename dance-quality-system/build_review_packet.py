"""Build a compact review packet for G6.

The reviewer needs facts and readable design, not the full authoring artifacts.
This compresses composition + storyboard + segment plan + prompt camera lines
into one digest (roughly 1/8 of the source bytes) so a review session can start
reading immediately.

Usage:
  python -B dance-quality-system/build_review_packet.py \
    --composition task/dance-composition.json \
    --storyboard task/storyboard.json \
    --plan task/segment-plan.json \
    --prompts prompts \
    --out task/review-packet.md
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

CAM_WORDS = re.compile(
    r"[^.\n]*\b(camera|lens|tripod|push-in|pull-out|truck|arc|pan|tilt|pedestal|tracking|framing|angle)\b[^.\n]*\.",
    re.IGNORECASE,
)


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def clip(text, limit):
    if not text:
        return ""
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def beats_line(plan_seg, limit=15):
    beats = plan_seg.get("beats") or []
    picked = [
        f"k{b.get('k')} {b.get('local'):.3f} {b.get('accent')}"
        for b in beats
        if b.get("accent") in ("downbeat", "phrase")
    ]
    if not picked:
        picked = [f"k{b.get('k')} {b.get('local'):.3f}" for b in beats[:3]]
    return clip(" | ".join(picked[:limit]), 320)


def prompt_camera(prompts_dir: Path, plan_seg):
    name = plan_seg.get("prompt_file") or ""
    if not name:
        return ""
    path = prompts_dir.parent / name if (prompts_dir.parent / name).exists() else prompts_dir / Path(name).name
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    hits = [m.group(0).strip() for m in CAM_WORDS.finditer(text)]
    if not hits:
        return ""
    if len(hits) > 2:
        hits = hits[:2]
    return clip(" ".join(hits), 220)


def build(composition, storyboard, plan, prompts_dir):
    segs_c = {s["id"]: s for s in composition.get("segments", [])}
    segs_s = {s["id"]: s for s in storyboard.get("segments", [])}
    segs_p = {s["id"]: s for s in plan.get("segments", [])}

    bpm = (
        plan.get("bpm")
        or composition.get("bpm")
        or (composition.get("work") or {}).get("bpm")
        or "?"
    )

    out = []
    out.append("# REVIEW PACKET")
    out.append(
        f"segments={len(segs_c)}  bpm={bpm}  "
        f"permission={composition.get('permission', {}).get('level', '?')}"
    )
    out.append("")

    for sid in segs_c:
        c = segs_c[sid]
        s = segs_s.get(sid, {})
        p = segs_p.get(sid, {})
        shot = (s.get("shots") or [{}])[0]
        cam = shot.get("camera") or {}

        out.append(f"## {sid} | {c.get('seconds')}s | entry={c.get('entry')}")
        if p.get("handoff_in"):
            out.append(f"in : {clip(p['handoff_in'], 110)}")
        if p.get("handoff_out"):
            out.append(f"out: {clip(p['handoff_out'], 110)}")

        for m in c.get("motions", []):
            rng = m.get("range") or [None, None]
            out.append(
                f"act: {m.get('id')} {m.get('chain')} "
                f"{rng[0]}-{rng[1]} | {clip(m.get('description'), 90)}"
            )
        for h in c.get("holds", []):
            rng = h.get("range") or [None, None]
            out.append(f"hold: {h.get('id')} {rng[0]}-{rng[1]} | {clip(h.get('pose'), 90)}")

        if shot.get("music_event"):
            out.append(f"music: {clip(shot['music_event'], 120)}")
        bl = beats_line(p)
        if bl:
            out.append(f"beats: {bl}")

        if cam:
            out.append(
                "cam: vp={vp} | pos={pos} | geo={geo} | path={path} | end={end}".format(
                    vp=clip(cam.get("viewpoint"), 60),
                    pos=clip(cam.get("position"), 140),
                    geo=clip(cam.get("geometry"), 140),
                    path=clip(cam.get("path"), 140),
                    end=clip(cam.get("end_position"), 100),
                )
            )
            traj = cam.get("trajectory") or []
            if traj:
                items = [
                    f"{t.get('at')} ← {t.get('trigger_ref')}: {clip(t.get('behavior'), 60)} → {clip(t.get('end_framing'), 50)}"
                    for t in traj
                ]
                out.append("traj: " + clip(" ; ".join(items), 400))
            else:
                trig = cam.get("trigger_ref")
                out.append(f"traj: none | trigger={trig}")

        pc = prompt_camera(prompts_dir, p)
        if pc:
            out.append(f"prompt-cam: {pc}")
        out.append("")

    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="Build compact G6 review packet")
    ap.add_argument("--composition", required=True)
    ap.add_argument("--storyboard", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--prompts", default="prompts")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    composition = load(Path(args.composition))
    storyboard = load(Path(args.storyboard))
    plan = load(Path(args.plan))
    packet = build(composition, storyboard, plan, Path(args.prompts))

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(packet, encoding="utf-8")
    print(f"packet: {args.out} ({len(packet)} chars, {len(composition.get('segments', []))} segments)")


if __name__ == "__main__":
    main()
