#!/usr/bin/env python3
"""Regression tests for validate_prompts.py audio binding (P0.1).

Run: python tests/test_validate_prompts_audio.py
Covers:
  1. segment has audio_file but no <Audio 1> -> FAIL
  2. no audio_file and no <Audio 1> -> PASS
  3. mixed segments (some with audio_file, some without) -> only audio segments checked
  4. audio_input=unsupported must NOT be treated as "no audio" (capability field,
     not audio presence) - real field is audio_file
  5. top-level music/lyrics_file must NOT force audio-less segments to bind
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "tools" / "validate_prompts.py"


def make_project(segments: list[dict], **top) -> dict:
    return {"scenes": [{"id": f"S{i+1:02d}", "prompt": "## H3 BODY\n" + p, **rest}
                       for i, (p, rest) in enumerate(segments)], **top}


def run_validator(data: dict) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "project.json"
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        r = subprocess.run([sys.executable, str(VALIDATOR), str(p)],
                           capture_output=True, text=True)
        return r.returncode, (r.stdout + r.stderr)


def main() -> int:
    fails = []

    # 1. audio_file present, no binding -> must fail, and name the segment
    rc, out = run_validator(make_project([
        ("Dance with full body movement.", {"audio_file": "cuts/s01.mp3"}),
    ]))
    if rc == 0 or "S01" not in out or "audio_file" not in out:
        fails.append("case1: audio_file without <Audio 1> should FAIL")

    # 2. no audio_file, no binding -> must pass
    rc, out = run_validator(make_project([
        ("Pure text rhythm movement.", {}),
    ]))
    if rc != 0:
        fails.append(f"case2: no audio_file should PASS, got: {out[:300]}")

    # 3. mixed: S01 with audio bound, S02 with audio unbound, S03 no audio unbound
    rc, out = run_validator(make_project([
        ("Moves.", {"audio_file": "cuts/s01.mp3", "prompt": "## H3 BODY\n<Audio 1> is the reference. Moves."}),
        ("Moves.", {"audio_file": "cuts/s02.mp3"}),
        ("Moves.", {}),
    ]))
    if rc == 0 or "S02" not in out or "S01" in out.split("S02")[0] or "S03" in out:
        fails.append(f"case3: mixed segments should flag only S02, got: {out[:400]}")

    # 4. audio_input=unsupported is a capability field and must not suppress
    #    a real audio_file binding requirement
    rc, out = run_validator(make_project([
        ("Moves.", {"audio_file": "cuts/s01.mp3", "audio_input": "unsupported"}),
    ]))
    if rc == 0 or "S01" not in out:
        fails.append("case4: audio_input=unsupported must not hide audio_file")

    # 5. TOP-LEVEL music/lyrics_file must NOT make audio-less segments require
    #    <Audio 1>. Audio binding is strictly per scenes[].audio_file.
    rc, out = run_validator(make_project([
        ("Moves.", {"audio_file": "cuts/s01.mp3",
                    "prompt": "## H3 BODY\n<Audio 1> is the reference. Moves."}),
        ("Moves.", {}),
    ], music="original.mp3", lyrics_file="song.srt"))
    if rc != 0 or "S02" in out:
        fails.append(f"case5: top-level music must not force S02 audio binding, got: {out[:400]}")

    if fails:
        print("TEST FAILED")
        for f in fails:
            print("  - " + f)
        return 1
    print("TEST OK: 5 audio-binding cases passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
