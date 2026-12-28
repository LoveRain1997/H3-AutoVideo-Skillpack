"""Engine-specific duration limits, read from the Tela profiles authority.

One place decides how long a single generation window may be:
  * ComfyUI: 15 s per Job (packaged workflow limit).
  * Tela single_pass: 651 frames / 27.125 s at 24 fps.
  * Tela windowed_long_video: one Job of arbitrary window count; max_segment_seconds is a practical policy ceiling (600 s), not a 120 s engine limit.

Callers must not hardcode 15 s or 27.125 s again.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TELA_PROFILES = REPO / "templates" / "tela" / "profiles.json"

MIN_JOB_SECONDS = 0.4  # exclusive lower bound of the build contract
COMFYUI_SINGLE_PASS_SECONDS = 15.0
COMFYUI_MAX_SEGMENT_SECONDS = 15.0


@dataclass(frozen=True)
class EngineLimits:
    engine: str
    single_pass_seconds: float
    max_segment_seconds: float
    windowed: bool

    def limit_for(self, render_strategy: str | None = None) -> float:
        if self.engine == "tela" and str(render_strategy or "") == "windowed_long_video":
            return self.max_segment_seconds
        return self.single_pass_seconds


def tela_policy() -> dict:
    try:
        doc = json.loads(TELA_PROFILES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return ((doc.get("vram_guidance") or {}).get("single_pass_policy") or {})


def limits_for(engine: str | None) -> EngineLimits:
    engine = str(engine or "").strip().lower()
    if engine == "tela":
        policy = tela_policy()
        frames = int(policy.get("single_pass_frames") or 651)
        fps = int(policy.get("fps") or 24)
        single = float(policy.get("single_pass_seconds") or (frames / fps))
        return EngineLimits("tela", single,
                            float(policy.get("max_segment_seconds") or 600), True)
    return EngineLimits("comfyui", COMFYUI_SINGLE_PASS_SECONDS,
                        COMFYUI_MAX_SEGMENT_SECONDS, False)


def infer_engine(start: Path | None) -> str:
    """Read engine from the nearest project/build config; default ComfyUI.

    The composition checker is also used on standalone design files.  Only an
    explicit project fact may widen the limit; an absent fact keeps the old
    ComfyUI contract, never silently assumes Tela.
    """
    if start is None:
        return "comfyui"
    cur = start.resolve()
    if cur.is_file():
        cur = cur.parent
    for parent in (cur, *cur.parents):
        for name, key in (("project.json", "engine"),
                          ("task/build-config.json", "engine")):
            p = parent / name
            if not p.is_file():
                continue
            try:
                doc = json.loads(p.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            value = str(doc.get(key) or "").strip().lower()
            if value in ("comfyui", "tela"):
                return value
    return "comfyui"
