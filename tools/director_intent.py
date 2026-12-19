#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Resolve the top director's creative intent from existing route masters.

No new required project file is introduced. The shared optional contract
`schema: director-intent/v1` may be embedded in any existing route master:

  drama            task/drama/drama-plan.json          top-level director_intent
  dance            task/art-direction.json             top-level director_intent
  motion_transfer  master/transfer-plan.json           top-level director_intent
                   master/motion-sequence.json         fallback location
  galgame          task/galgame/story-master.json      top-level director_intent

Older masters without the explicit block are resolved from route-specific
declared fields (drama episode_engine style/rhythm, dance art-direction
treatment, galgame visual style + adaptation policy). If no decision exists,
the result is explicitly `declared: false` / strategy `undecided`; this helper
never invents a default aesthetic or rhythm.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

SCHEMA = "director-intent/v1"
UNDECLARED_STRATEGY = "undecided"

ROUTE_MASTERS = {
    "drama": ("task/drama/drama-plan.json",),
    "dance": ("task/art-direction.json",),
    "motion_transfer": ("master/transfer-plan.json", "master/motion-sequence.json"),
    "galgame": ("task/galgame/story-master.json",),
}


def _canonical(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _has_value(value) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return any(_has_value(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_value(v) for v in value)
    return value is not None and value is not False


def _text(value) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (dict, list)) and value:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return ""


def validate_embedded_intent(raw, where: str = "director_intent") -> dict:
    """Validate the structural contract only; never judge artistic content."""
    if not isinstance(raw, dict):
        raise ValueError(f"{where} 必须是对象")
    if raw.get("schema") != SCHEMA:
        raise ValueError(f"{where}.schema 必须为 {SCHEMA}")
    missing = [key for key in ("task_type", "creative_goal", "style_brief")
               if not _has_value(raw.get(key))]
    if missing:
        raise ValueError(f"{where} 缺少必需字段：{', '.join(missing)}")
    if "rhythm" in raw and not isinstance(raw.get("rhythm"), dict):
        raise ValueError(f"{where}.rhythm 必须是对象")
    for key in ("creative_priorities", "review_focus"):
        if key in raw and (not isinstance(raw.get(key), list)
                           or any(not isinstance(x, str) or not x.strip() for x in raw[key])):
            raise ValueError(f"{where}.{key} 必须是非空字符串数组")
    return copy.deepcopy(raw)


def _normalize_explicit(raw: dict | None) -> dict | None:
    if raw is None:
        return None
    intent = validate_embedded_intent(raw)
    rhythm = intent.get("rhythm") or {}
    strategy = _text(rhythm.get("strategy")) or "declared_in_intent"
    style_brief = intent.get("style_brief")
    rationale = _text(rhythm.get("rationale")) or _text(rhythm.get("progression"))
    return {
        "intent": intent,
        "strategy": strategy,
        "style_brief_text": _text(style_brief),
        "direction": rationale or _text(intent.get("execution_intent")) or _text(style_brief),
        "review_focus": [x.strip() for x in (intent.get("review_focus") or []) if x.strip()],
    }


def _legacy_drama(plan: dict) -> dict | None:
    engine = plan.get("episode_engine") if isinstance(plan.get("episode_engine"), dict) else {}
    rhythm = _text(engine.get("rhythm_preference"))
    style_brief = _text(engine.get("style_brief"))
    if not rhythm and not style_brief:
        return None
    thesis = plan.get("directorial_thesis") if isinstance(plan.get("directorial_thesis"), dict) else {}
    goal = next((_text(thesis.get(k)) for k in ("thesis", "premise", "logline", "visual_principle")
                 if _text(thesis.get(k))), "")
    intent = {
        "schema": SCHEMA,
        "task_type": "drama",
        "creative_goal": goal or "由短剧导演计划声明（见 style_brief 与 directorial_thesis）",
        "style_brief": style_brief or rhythm,
        "rhythm": {
            "strategy": rhythm or "declared_in_style_brief",
            **({"rationale": style_brief} if style_brief else {}),
        },
        "execution_intent": {},
        "creative_priorities": [],
        "review_focus": [],
        "legacy_source": "episode_engine",
    }
    return _normalize_explicit(intent)


DANCE_FIELDS = (
    "visual_thesis", "type_contract", "audience_experience", "core_emotion",
    "performance_grammar", "camera_language", "editing_grammar",
    "sound_dramaturgy", "music_dramaturgy", "choreographic_arc",
    "visual_motif", "spatial_design",
)


def _legacy_dance(art: dict) -> dict | None:
    style_brief = {k: art[k] for k in DANCE_FIELDS if _text(art.get(k))}
    if not style_brief:
        return None
    goal = next((_text(art.get(k)) for k in ("type_contract", "audience_experience",
                                             "visual_thesis", "core_emotion") if _text(art.get(k))), "")
    rhythm = {"strategy": "declared_in_art_direction"}
    if _text(art.get("editing_grammar")):
        rhythm["rationale"] = _text(art.get("editing_grammar"))
    elif _text(art.get("music_dramaturgy")):
        rhythm["rationale"] = _text(art.get("music_dramaturgy"))
    execution = {k: art[k] for k in ("performance", "camera", "editing", "sound") if _text(art.get(k))}
    camera = art.get("camera_language")
    if isinstance(camera, dict):
        camera = "；".join(_text(v) for v in camera.values() if _text(v))
    if _text(camera):
        execution["camera"] = camera
    for src, dst in (("performance_grammar", "performance"), ("editing_grammar", "editing"),
                     ("sound_dramaturgy", "sound")):
        if _text(art.get(src)):
            execution[dst] = art[src]
    intent = {
        "schema": SCHEMA,
        "task_type": "dance",
        "creative_goal": goal or "由艺术构思声明",
        "style_brief": style_brief,
        "rhythm": rhythm,
        "execution_intent": execution,
        "creative_priorities": [],
        "review_focus": [],
        "legacy_source": "art-direction",
    }
    return _normalize_explicit(intent)


def _legacy_galgame(story: dict) -> dict | None:
    constraints = story.get("constraints") if isinstance(story.get("constraints"), dict) else {}
    source = story.get("source") if isinstance(story.get("source"), dict) else {}
    visual_style = _text(constraints.get("visual_style"))
    policy = _text(source.get("adaptation_policy"))
    if not visual_style and not policy:
        return None
    style_brief = {k: v for k, v in (
        ("visual_style", visual_style),
        ("palette", _text(constraints.get("palette"))),
        ("adaptation_policy", policy),
    ) if v}
    intent = {
        "schema": SCHEMA,
        "task_type": "galgame",
        "creative_goal": _text(source.get("title")) or "由视觉小说故事母稿声明",
        "style_brief": style_brief,
        "rhythm": {"strategy": "declared_in_story_master"},
        "execution_intent": {},
        "creative_priorities": [],
        "review_focus": [],
        "legacy_source": "story-master",
    }
    return _normalize_explicit(intent)


LEGACY_RESOLVERS = {
    "drama": _legacy_drama,
    "dance": _legacy_dance,
    "galgame": _legacy_galgame,
}


def resolve_from_master(route: str, master: dict | None, master_path: str) -> dict:
    if route not in ROUTE_MASTERS:
        raise ValueError(f"未知业务路线：{route}")
    raw = None
    if isinstance(master, dict):
        raw = master.get("director_intent")
        if raw is None and route == "drama":
            engine = master.get("episode_engine")
            if isinstance(engine, dict):
                raw = engine.get("director_intent")
    if raw is not None:
        normalized = _normalize_explicit(raw)
        source = "director_intent"
    else:
        resolver = LEGACY_RESOLVERS.get(route)
        normalized = resolver(master) if resolver and isinstance(master, dict) else None
        source = "legacy_fields" if normalized else "undeclared"
    if normalized:
        intent = normalized["intent"]
        fingerprint = hashlib.sha256(_canonical({
            "route": route,
            "source": source,
            "intent": intent,
        })).hexdigest()
        return {
            "schema": "director-intent-resolution/v1",
            "route": route,
            "master_path": master_path,
            "declared": True,
            "source": source,
            "strategy": normalized["strategy"],
            "direction": normalized["direction"],
            "style_brief_text": normalized["style_brief_text"],
            "review_focus": normalized["review_focus"],
            "intent": intent,
            "intent_sha256": fingerprint,
        }
    fingerprint = hashlib.sha256(_canonical({"route": route, "declared": False})).hexdigest()
    return {
        "schema": "director-intent-resolution/v1",
        "route": route,
        "master_path": master_path,
        "declared": False,
        "source": "undeclared",
        "strategy": UNDECLARED_STRATEGY,
        "direction": "",
        "style_brief_text": "",
        "review_focus": [],
        "intent": None,
        "intent_sha256": fingerprint,
    }


def resolve_inline(raw: dict, route: str | None = None, master_path: str = "inline") -> dict:
    """Resolve a standalone director-intent/v1 object with the same fingerprint contract."""
    normalized = _normalize_explicit(raw)
    if not normalized:
        raise ValueError("empty director intent")
    intent = normalized["intent"]
    return {
        "schema": "director-intent-resolution/v1",
        "route": route or intent.get("task_type"),
        "master_path": master_path,
        "declared": True,
        "source": "director_intent",
        "strategy": normalized["strategy"],
        "direction": normalized["direction"],
        "style_brief_text": normalized["style_brief_text"],
        "review_focus": normalized["review_focus"],
        "intent": intent,
        "intent_sha256": hashlib.sha256(_canonical({
            "route": route or intent.get("task_type"),
            "source": "director_intent",
            "intent": intent,
        })).hexdigest(),
    }


def resolve_for_plan(plan: dict, route: str = "drama") -> dict:
    return resolve_from_master(route, plan, ROUTE_MASTERS[route][0])


def resolve_for_project(project: Path, route: str) -> dict:
    if route not in ROUTE_MASTERS:
        raise ValueError(f"未知业务路线：{route}")
    project = Path(project)
    fallback = None
    for rel in ROUTE_MASTERS[route]:
        path = project / rel
        if not path.is_file():
            if fallback is None:
                fallback = rel
            continue
        try:
            master = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            master = None
        if isinstance(master, dict) and master.get("director_intent") is not None:
            return resolve_from_master(route, master, rel)
        if fallback is None or fallback == rel:
            fallback = rel
            if route != "motion_transfer":
                return resolve_from_master(route, master if isinstance(master, dict) else None, rel)
    return resolve_from_master(route, None, fallback or ROUTE_MASTERS[route][0])


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Resolve director_intent from an existing route master (read-only)")
    ap.add_argument("--project", required=True, type=Path)
    ap.add_argument("--route", required=True, choices=sorted(ROUTE_MASTERS))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    result = resolve_for_project(args.project, args.route)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"{args.route}: declared={result['declared']} source={result['source']} "
              f"strategy={result['strategy']} intent_sha256={result['intent_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())