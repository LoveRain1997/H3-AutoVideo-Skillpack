#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Resolve the top director's creative intent from existing route masters.

No new required project file is introduced. The shared optional contract
`schema: director-intent/v1` may be embedded in any existing route master:

  drama            task/drama/drama-plan.json          top-level / episode_engine director_intent
  dance            task/art-direction.json             top-level director_intent
  motion_transfer  master/transfer-plan.json           top-level director_intent
                   master/motion-sequence.json         fallback location
  galgame          task/galgame/story-master.json      top-level director_intent
  music            task/music/music-plan.json          top-level director_intent
                   music-plan.json                     standalone music workspace fallback

An embedded intent may also declare `serves` (business inheritance): when the
music director writes for dance, drama, galgame or motion transfer, `serves`
names the upstream route whose director-intent the specialist work must
implement without rewriting. `resolve_for_project("music")` then attaches the
upstream resolution under `inherited` (with pin status), so downstream model
adapters and review read one inherited decision instead of two opinions.

Older masters without the explicit block are resolved from route-specific
declared fields (drama episode_engine style/rhythm, dance art-direction
treatment, motion transfer authority/claims, galgame visual style + adaptation
policy, music plan style/tempo/goal fields). If no decision exists, the result
is explicitly `declared: false` / strategy `undecided`; this helper never
invents a default aesthetic, rhythm or genre. A present but unreadable/invalid
master is an error, never silently downgraded to undeclared.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

SCHEMA = "director-intent/v1"
RESOLUTION_SCHEMA = "director-intent-resolution/v1"
UNDECLARED_STRATEGY = "undecided"
ROUTE_SEPARATORS = ("/", ":", "-", ".")

ROUTE_MASTERS = {
    "drama": ("task/drama/drama-plan.json",),
    "dance": ("task/art-direction.json",),
    "motion_transfer": ("master/transfer-plan.json", "master/motion-sequence.json"),
    "galgame": ("task/galgame/story-master.json",),
    # Music is both a standalone route (no video project required) and a
    # specialist layer serving dance/drama/galgame. The workspace fallback lets
    # a standalone song folder carry its plan without any project scaffold.
    "music": ("task/music/music-plan.json", "music-plan.json"),
}


class DirectorIntentError(ValueError):
    """Structured error for unreadable, invalid, mismatched or stale intent data."""

    def __init__(self, code: str, message: str, path: str | None = None):
        self.code = code
        self.path = path
        self.message = message
        super().__init__(message)

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message,
                **({"path": self.path} if self.path else {})}


def _canonical(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _nonempty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _has_value(value) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return len(value) > 0
    if isinstance(value, list):
        return any(_has_value(v) for v in value)
    return value is not None and value is not False


def _text(value) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (dict, list)) and value:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return ""


def _validate_descriptive_entries(value, at: str) -> None:
    """Validate the open descriptive shape used by rhythmic/visual direction.

    Accepts a non-empty string, or an array of non-empty strings / non-empty objects.
    It intentionally does not force fixed action counts or closed style values.
    """
    if _nonempty_str(value):
        return
    if isinstance(value, dict) and value:
        return
    if isinstance(value, list) and value and all(
            _nonempty_str(item)
            or (isinstance(item, dict) and bool(item))
            for item in value):
        return
    raise DirectorIntentError(
        "E_DIRECTOR_INTENT_INVALID",
        f"{at} 必须是非空字符串、非空对象，或由非空字符串/非空对象组成的非空数组")


def _validate_reference_inputs(rows, where: str) -> None:
    if not isinstance(rows, list):
        raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                  f"{where}.reference_inputs 必须是数组")
    for idx, row in enumerate(rows):
        at = f"{where}.reference_inputs[{idx}]"
        if not isinstance(row, dict):
            raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID", f"{at} 必须是对象")
        for key in ("reference_id", "source_type"):
            if not _nonempty_str(row.get(key)):
                raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                          f"{at}.{key} 必须是非空字符串")
        scope = row.get("authority_scope")
        if scope is not None:
            if isinstance(scope, str):
                if not scope.strip():
                    raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                              f"{at}.authority_scope 不能为空")
            elif isinstance(scope, list):
                if not scope or any(not _nonempty_str(x) for x in scope):
                    raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                              f"{at}.authority_scope 必须是非空字符串数组")
            else:
                raise DirectorIntentError(
                    "E_DIRECTOR_INTENT_INVALID",
                    f"{at}.authority_scope 必须是字符串或非空字符串数组")
        targets = row.get("applicable_targets")
        if targets is not None and (
                not isinstance(targets, list) or not targets
                or any(not _nonempty_str(x) for x in targets)):
            raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                      f"{at}.applicable_targets 必须是非空字符串数组")
        for key in ("confidence", "adaptation_status", "adopted_reason", "rejected_reason"):
            if key in row and not isinstance(row.get(key), str):
                raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                          f"{at}.{key} 必须是字符串")


def _brief_doc(root, rel, issues):
    path = root / rel
    if not path.is_file():
        return {}
    try:
        if not path.resolve().is_relative_to(root):
            raise ValueError("路径超出工程")
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(doc, dict):
            raise ValueError("应为 JSON 对象")
        return doc
    except (OSError, ValueError, RuntimeError) as exc:
        issues.append(f"{rel}：{exc}")
        return {}


def _decision_summary(root, issues):
    """History informs the director. A decision record never grants authorization."""
    rel = "task/common/decisions.jsonl"
    path = root / rel
    if not path.is_file():
        return {}
    latest = {}
    try:
        if not path.resolve().is_relative_to(root):
            raise ValueError("路径超出工程")
        with path.open(encoding="utf-8-sig") as stream:
            for n, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    if not isinstance(row, dict) or not isinstance(row.get("decision_id"), str):
                        raise ValueError("缺 decision_id")
                    key = row["decision_id"]
                    latest.pop(key, None)
                    if row.get("status") == "superseded":
                        continue
                    if row.get("status") not in ("accepted", "deferred", "rejected"):
                        raise ValueError("无效的 status")
                    latest[key] = {k: row[k] for k in (
                        "decision_id", "domain", "status", "question", "chosen", "reason_summary",
                        "tradeoffs", "approved_by") if k in row}
                except ValueError as exc:
                    raise ValueError(f"第 {n} 行 {exc}") from exc
    except (OSError, ValueError, RuntimeError) as exc:
        issues.append(f"{rel}：{exc}，先核对记录，勿据残缺历史推定结论")
        return {}
    if not latest:
        return {}
    return {"source": rel, "recent": list(latest.values())[-5:], "record_count": len(latest)}


def creative_handoff(route, *, story_source=None, stage=None, design_verified=False, issues=()):
    """Project the existing walk, not a parallel stage machine or an approval."""
    draft = stage is None
    # Prompts may resume from an earlier design check. The current gate takes precedence.
    blocked = {i.get("artifact_id") for i in issues}
    codes = {i.get("code") for i in issues}
    unbound = draft or "reference_map" in blocked or "E_ASSET_IDENTITY_GAP" in codes
    design_verified = bool(not draft and design_verified and not unbound
                           and not blocked.intersection({"creative_context", "music_analysis", "cuts_manifest",
                                                         "art_direction", "storyboard", "dance_composition",
                                                         "drama_plan", "lyric_analysis", "motion_sequence",
                                                         "transfer_plan"})
                           and not codes.intersection({"E_CONTRACT_NOT_RUN", "E_STAGE_CHECK_NOT_RUN"}))
    ready = design_verified and stage == "prompts"
    now = ("story_intake" if story_source == "undecided" else "story_seed" if story_source == "seed"
           else "brief") if draft else stage
    view = {"now": now, "design_ready": bool(design_verified), "h3_prompt_ready": ready,
            "assets": "UNBOUND" if unbound else "SEE_REFERENCE_MAP",
            "director_draft": "由导演按用户锁定项与母稿讲清表演动机、镜头起落、时位、连续性与未验证项。"}
    if route == "dance":
        view["director_draft"] += "按实曲乐句或已明确的无音乐表演时钟串联重心、手部接触、屏幕方向、唱句和跨镜动势。"
        if draft or stage == "design":
            view["parallel_design"] = ["音乐来源与实听依据", "角色、场景、起态与可用构图"]
    elif route == "galgame":
        view["director_draft"] += "按故事母稿讲清分支因果、节点演出、角色状态承接与场景图像提示词。"
    elif route == "music":
        view["director_draft"] += "按歌曲或配乐目标讲清风格年代参照、曲式与编曲、歌词与声音设计及平台提示词。"
    if ready:
        view["handoff"] = "先展示同源自然语言导演稿，再由导演按实际分镜、音轨和图槽写模型正文。工程检查不代表艺术验收。"
    if issues:
        view["pending"] = list(dict.fromkeys(i["code"] for i in issues if i.get("code")))[:8]
    return view


def creative_brief(root, route, *, handoff=False, local=False):
    """Project existing authorities without creating a questionnaire or a second master."""
    root = Path(root).resolve()
    issues = []
    brief = {}
    ctx = _brief_doc(root, "task/creative_context.json", issues)
    requirements = ctx.get("user_requirements", [])
    if not isinstance(requirements, list) or not all(isinstance(r, dict) for r in requirements):
        issues.append("task/creative_context.json#user_requirements 应为对象数组")
    elif requirements:
        brief["requirements"] = [{k: r[k] for k in ("requirement_id", "kind", "statement", "source_ids")
                                  if k in r} for r in requirements]
        brief["source"] = "task/creative_context.json#user_requirements"
    rel = "task/common/user-contract.json"
    contract = _brief_doc(root, rel, issues)
    if contract:
        keys = ("constraints", "approval_gates", "adaptation_policy") if local else (
            "goal", "constraints", "quality_goals", "preferences", "creative_freedom",
            "adaptation_policy", "approval_gates", "accepted_tradeoffs", "open_questions")
        brief["user_contract"] = {"source": rel, **{k: contract[k] for k in keys if contract.get(k)}}
        if contract.get("verbatim_requests"):
            brief["user_contract"]["original"] = rel + "#verbatim_requests"
    if local:
        if issues:
            brief["unresolved"] = issues
        return brief
    if history := _decision_summary(root, issues):
        brief["decision_history"] = history
    if route in ROUTE_MASTERS:
        try:
            resolved = resolve_for_project(root, route)
            brief["master"] = resolved["master_path"]
            if intent := resolved.get("intent"):
                brief["director_intent"] = {"source": resolved["source"], **{
                    k: intent[k] for k in ("creative_goal", "style_brief", "creative_mode", "creative_priorities")
                    if intent.get(k)}}
                if refs := intent.get("reference_inputs"):
                    brief["director_intent"]["reference_inputs"] = [
                        {k: row[k] for k in ("reference_id", "source_type", "authority_scope",
                                             "adaptation_status") if k in row}
                        for row in refs if isinstance(row, dict)]
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            issues.append(f"核对导演母稿：{exc}")
    brief["instruction"] = (
        "沿用已定方向，不重启访谈。逐段落实用户锁定项、参考权责与母稿取舍；冲突只退回受影响决定。"
        "先看 cross_domain_navigation 候选导航，只补真正影响当前设计且已落实的跨领域缺口，不把候选当清单。"
        if handoff else
        "创意推敲见 references/creator-interview-protocol.md §2A。先按 intent-router 单输入创作升级入口完成入口判断，"
        "先看 cross_domain_navigation 候选导航（不是清单，按需选，简单作品可零跨领域调度），"
        "查已授权素材、历史与能力，评估音乐、人物/场景资产、分镜预演与 H3 模式的实际需要（不虚构授权或素材）。"
        "从具体证据提出更有表现力的方向，权衡观众体验与代价。明确或可自决就推进，"
        "仅必要时问一个最影响方向的上游选择并附推荐。创意取舍写入所属母稿，留具体调度给导演。")
    if history or contract:
        brief["instruction"] += "提问前按来源核对历史与原话，已答不重问。导演选择和历史记录不授予执行权限。"
    try:
        roles = {s["source_id"]: [s["kind"], s.get("role")] for s in ctx.get("sources") or []
                 if isinstance(s, dict) and s.get("kind") in ("image", "video", "audio", "script", "lyrics")}
        if roles:
            brief["material_roles"] = dict(list(roles.items())[:16])
            if len(roles) > 16:
                brief["all_sources"] = "task/creative_context.json#sources"
        if route == "dance" and not handoff:
            import dance_reference_analysis as dra
            plan = dra.direction(root, context=ctx)
            videos = [sid for sid, (kind, _) in roles.items() if kind == "video"]
            if videos or plan.get("fusion") or plan.get("references") or plan["issues"]:
                brief["decision"] = ("按目标乐句重组参考表演与原创舞句用 fusion；只借鉴用 reference_assisted；"
                                     "源片时间轴保真走 motion_transfer。先读 core/quality/mv-directing.md §1A，实看后用 annotate_reference 回填。")
                brief.update({k: plan[k] for k in ("mode", "music") if plan.get(k)})
                if plan.get("observations"):
                    brief["examples_from_analysis"] = dict(list(plan["observations"].items())[:4])
                    brief["all_observations"] = "task/reference-analysis.json#references"
                if plan["issues"]:
                    issues.extend(plan["issues"][:6])
    except (OSError, ValueError, AttributeError, TypeError, KeyError) as exc:
        issues.append(f"核对素材来源：{exc}")
    if issues:
        brief["unresolved"] = issues
    return brief


def validate_embedded_intent(raw, where: str = "director_intent") -> dict:
    """Validate the structural contract only; never judge artistic content.

    Mirrors schemas/director-intent-v1.schema.json: required field presence,
    JSON types, minLength/minProperties and nested field constraints.
    """
    if not isinstance(raw, dict):
        raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID", f"{where} 必须是对象")
    if raw.get("schema") != SCHEMA:
        raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                  f"{where}.schema 必须为 {SCHEMA}")
    if not _nonempty_str(raw.get("task_type")):
        raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                  f"{where}.task_type 必须是非空字符串")
    for key in ("creative_goal", "style_brief"):
        value = raw.get(key)
        if isinstance(value, str):
            if not value.strip():
                raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                          f"{where}.{key} 不能为空")
        elif isinstance(value, dict):
            if not value:
                raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                          f"{where}.{key} 对象不能为空")
        else:
            raise DirectorIntentError(
                "E_DIRECTOR_INTENT_INVALID",
                f"{where}.{key} 必须是字符串或非空对象")
    if "creative_mode" in raw:
        mode = raw.get("creative_mode")
        if mode not in ("original", "reference_assisted", "fusion"):
            raise DirectorIntentError(
                "E_DIRECTOR_INTENT_INVALID",
                f"{where}.creative_mode 必须是 original、reference_assisted 或 fusion")
    if "dance_intent" in raw:
        dance = raw.get("dance_intent")
        if not isinstance(dance, dict):
            raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                      f"{where}.dance_intent 必须是对象")
        for key in ("primary_style", "artistic_thesis", "performance_character"):
            if key in dance and not _nonempty_str(dance.get(key)):
                raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                          f"{where}.dance_intent.{key} 必须是非空字符串")
        if "secondary_styles" in dance and (
                not isinstance(dance.get("secondary_styles"), list)
                or any(not _nonempty_str(x) for x in dance.get("secondary_styles"))):
            raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                      f"{where}.dance_intent.secondary_styles 必须是非空字符串数组")
    for block, fields in (
            ("rhythmic_direction",
             ("density_development", "body_language_priorities", "contrast_strategy")),
            ("visual_direction",
             ("camera_language", "editing_language", "shot_rhythm"))):
        if block not in raw:
            continue
        value = raw.get(block)
        if not isinstance(value, dict):
            raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                      f"{where}.{block} 必须是对象")
        for key in fields:
            if key in value:
                _validate_descriptive_entries(value.get(key), f"{where}.{block}.{key}")
    if "reference_inputs" in raw:
        _validate_reference_inputs(raw.get("reference_inputs"), where)
    if "rhythm" in raw:
        rhythm = raw.get("rhythm")
        if not isinstance(rhythm, dict):
            raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                      f"{where}.rhythm 必须是对象")
        if "strategy" in rhythm and not _nonempty_str(rhythm.get("strategy")):
            raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                      f"{where}.rhythm.strategy 必须是非空字符串")
        for key in ("rationale", "progression"):
            if key in rhythm and not isinstance(rhythm.get(key), str):
                raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                          f"{where}.rhythm.{key} 必须是字符串")
        if "intentional_pauses" in rhythm and not isinstance(
                rhythm.get("intentional_pauses"), (bool, str)):
            raise DirectorIntentError(
                "E_DIRECTOR_INTENT_INVALID",
                f"{where}.rhythm.intentional_pauses 必须是布尔值或字符串")
    if "execution_intent" in raw and not isinstance(raw.get("execution_intent"), dict):
        raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                  f"{where}.execution_intent 必须是对象")
    for key in ("creative_priorities", "review_focus"):
        if key in raw:
            rows = raw.get(key)
            if (not isinstance(rows, list)
                    or any(not _nonempty_str(x) for x in rows)):
                raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                          f"{where}.{key} 必须是非空字符串数组")
    if "scoped_exceptions" in raw:
        rows = raw.get("scoped_exceptions")
        if not isinstance(rows, list):
            raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                      f"{where}.scoped_exceptions 必须是数组")
        for idx, row in enumerate(rows):
            at = f"{where}.scoped_exceptions[{idx}]"
            if not isinstance(row, dict):
                raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID", f"{at} 必须是对象")
            extra = set(row) - {"scope", "override", "authority", "source", "reason"}
            if extra:
                raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                          f"{at} 含未知字段：{sorted(extra)}")
            scope = row.get("scope")
            if (not isinstance(scope, list) or not scope
                    or any(not _nonempty_str(x) for x in scope)):
                raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                          f"{at}.scope 必须是非空字符串数组")
            if len({str(x).strip() for x in scope}) != len(scope):
                raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                          f"{at}.scope 不能有重复项")
            override = row.get("override")
            if not (_nonempty_str(override)
                    or (isinstance(override, dict) and bool(override))):
                raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                          f"{at}.override 必须是非空字符串或非空对象")
            for key in ("authority", "source"):
                if not _nonempty_str(row.get(key)):
                    raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                              f"{at}.{key} 必须是非空可追溯字符串")
            if "reason" in row and not isinstance(row.get("reason"), str):
                raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                          f"{at}.reason 必须是字符串")
    if "serves" in raw:
        serves = raw.get("serves")
        if not isinstance(serves, dict):
            raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                      f"{where}.serves 必须是对象")
        if "route" in serves and not _nonempty_str(serves.get("route")):
            raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                      f"{where}.serves.route 必须是非空字符串")
        if "scope" in serves and not isinstance(serves.get("scope"), str):
            raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                      f"{where}.serves.scope 必须是字符串")
        for key in ("relationship", "authorization"):
            if key in serves and not isinstance(serves.get(key), str):
                raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                          f"{where}.serves.{key} 必须是字符串")
        pin = serves.get("intent_sha256")
        if pin is not None and (not isinstance(pin, str) or len(pin) != 64
                                or any(c not in "0123456789abcdef" for c in pin)):
            raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID",
                                      f"{where}.serves.intent_sha256 必须是 64 位小写十六进制")
    return copy.deepcopy(raw)


def _route_for_task_type(task_type) -> str | None:
    if not isinstance(task_type, str):
        return None
    value = task_type.strip()
    for route in sorted(ROUTE_MASTERS, key=len, reverse=True):
        if value == route:
            return route
        if any(value.startswith(route + sep) for sep in ROUTE_SEPARATORS):
            return route
    # A project may use its canonical business task type instead of a route prefix.
    from contract_service import load_contract
    owners = [owner for owner, types in load_contract()["task_types"].items()
              if owner in ROUTE_MASTERS and value in types]
    return owners[0] if len(owners) == 1 else None


def validate_route_match(intent: dict, route: str, where: str = "director_intent") -> None:
    if route not in ROUTE_MASTERS:
        raise DirectorIntentError("E_ROUTE_UNKNOWN", f"未知业务路线：{route}")
    task_type = intent.get("task_type")
    if _route_for_task_type(task_type) != route:
        raise DirectorIntentError(
            "E_DIRECTOR_INTENT_ROUTE_MISMATCH",
            f"{where}.task_type={task_type!r} 不属于业务路线 {route!r}；"
            f"应为 {route}、其 route-units.task_types 登记类型，或以 {route}/、{route}:、{route}-、{route}. 开头的子类型")


def _normalize_explicit(raw: dict | None, route: str | None = None) -> dict | None:
    if raw is None:
        return None
    intent = validate_embedded_intent(raw)
    if route is not None:
        validate_route_match(intent, route)
    rhythm = intent.get("rhythm") if isinstance(intent.get("rhythm"), dict) else {}
    strategy = _text(rhythm.get("strategy")) or UNDECLARED_STRATEGY
    style_brief = intent.get("style_brief")
    rationale = _text(rhythm.get("rationale")) or _text(rhythm.get("progression"))
    return {
        "intent": intent,
        "strategy": strategy,
        "style_brief_text": _text(style_brief),
        "direction": rationale or _text(intent.get("execution_intent")) or _text(style_brief),
        "review_focus": [x.strip() for x in (intent.get("review_focus") or []) if x.strip()],
        "scoped_exceptions": copy.deepcopy(intent.get("scoped_exceptions") or []),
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
    return _normalize_explicit(intent, "drama")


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
    return _normalize_explicit(intent, "dance")


def _legacy_motion_transfer(master: dict) -> dict | None:
    """Derive intent from existing motion-sequence/transfer-plan creative fields."""
    schema = master.get("schema_version")
    authority = master.get("authority") if isinstance(master.get("authority"), dict) else None
    if authority is not None:
        style = {k: _text(authority.get(k)) for k in ("identity", "motion", "audio")
                 if _text(authority.get(k))}
        mode = _text(master.get("mode"))
        if mode:
            style["mode"] = mode
        if not style:
            return None
        execution = {k: v for k, v in style.items() if k != "mode"}
        if mode:
            execution["mode"] = mode
        intent = {
            "schema": SCHEMA, "task_type": "motion_transfer",
            "creative_goal": _text(master.get("unit")) or "由动作序列母稿声明",
            "style_brief": style,
            "rhythm": {"strategy": "declared_in_motion_sequence"},
            "execution_intent": execution,
            "creative_priorities": [], "review_focus": [],
            "legacy_source": "motion-sequence",
        }
        return _normalize_explicit(intent, "motion_transfer")

    segments = master.get("segments") if isinstance(master.get("segments"), list) else []
    claims = sorted({_text(seg.get("claim")) for seg in segments
                     if isinstance(seg, dict) and _text(seg.get("claim"))})
    if not claims:
        return None
    style = {"fidelity_claims": claims}
    if _text(master.get("unit")):
        style["unit"] = _text(master.get("unit"))
    output = master.get("output") if isinstance(master.get("output"), dict) else {}
    if output:
        style["output"] = {k: output[k] for k in ("aspect", "fps") if k in output}
    intent = {
        "schema": SCHEMA, "task_type": "motion_transfer",
        "creative_goal": _text(master.get("unit")) or "由动作迁移计划声明",
        "style_brief": style,
        "rhythm": {"strategy": "declared_in_transfer_plan"},
        "execution_intent": {"fidelity_claims": claims},
        "creative_priorities": [], "review_focus": [],
        "legacy_source": "transfer-plan",
    }
    return _normalize_explicit(intent, "motion_transfer")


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
    return _normalize_explicit(intent, "galgame")


MUSIC_STYLE_FIELDS = (
    "genre", "genre_blend", "style", "style_brief", "mood", "instrumentation",
    "vocal", "vocal_type", "vocal_direction", "language", "tempo", "bpm", "key",
    "time_signature", "meter", "groove",
)


def _str_list(value) -> list[str]:
    if isinstance(value, list) and all(isinstance(x, str) and x.strip() for x in value):
        return [x.strip() for x in value]
    return []


def _legacy_music(plan: dict) -> dict | None:
    """Derive intent only from fields the music plan actually declared."""
    style_brief = {k: plan[k] for k in MUSIC_STYLE_FIELDS if _has_value(plan.get(k))}
    goal = next((_text(plan.get(k)) for k in ("creative_goal", "goal", "purpose", "brief", "logline")
                 if _text(plan.get(k))), "")
    if not style_brief and not goal:
        return None
    legacy_rhythm = plan.get("rhythm")
    if isinstance(legacy_rhythm, dict):
        rhythm = copy.deepcopy(legacy_rhythm)
        if not _text(rhythm.get("strategy")):
            rhythm["strategy"] = "declared_in_music_plan"
    else:
        rhythm = {"strategy": (_text(legacy_rhythm) or _text(plan.get("tempo"))
                               or _text(plan.get("bpm")) or _text(plan.get("groove"))
                               or "declared_in_music_plan")}
    execution = {k: plan[k] for k in ("form", "structure", "sections", "arrangement",
                                     "production", "mix_intent", "delivery", "handoff")
                 if _has_value(plan.get(k))}
    intent = {
        "schema": SCHEMA,
        "task_type": "music",
        "creative_goal": goal or "由音乐计划声明（见 style_brief）",
        "style_brief": style_brief or goal,
        "rhythm": rhythm,
        "execution_intent": execution,
        "creative_priorities": _str_list(plan.get("creative_priorities")),
        "review_focus": _str_list(plan.get("review_focus")),
        "legacy_source": "music-plan",
    }
    if isinstance(plan.get("serves"), dict):
        intent["serves"] = copy.deepcopy(plan["serves"])
    return _normalize_explicit(intent, "music")


LEGACY_RESOLVERS = {
    "drama": _legacy_drama,
    "dance": _legacy_dance,
    "motion_transfer": _legacy_motion_transfer,
    "galgame": _legacy_galgame,
    "music": _legacy_music,
}


def explicit_intent(route: str, master: dict) -> dict | None:
    """Return the embedded raw director_intent object in its authoritative location."""
    if not isinstance(master, dict):
        return None
    raw = master.get("director_intent")
    if raw is not None:
        return raw
    if route == "drama" and isinstance(master.get("episode_engine"), dict):
        raw = master["episode_engine"].get("director_intent")
        if raw is not None:
            return raw
    return None


def set_explicit_rhythm(raw: dict, strategy: str | None, rationale: str | None = None) -> None:
    """Edit the authoritative explicit rhythm. strategy=None removes rhythm."""
    if not isinstance(raw, dict):
        raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID", "director_intent 必须是对象")
    if strategy is None:
        raw.pop("rhythm", None)
        return
    if not _nonempty_str(strategy):
        raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID", "rhythm.strategy 不能为空")
    rhythm = raw.get("rhythm")
    if not isinstance(rhythm, dict):
        rhythm = {}
        raw["rhythm"] = rhythm
    rhythm["strategy"] = strategy
    if rationale is None:
        rhythm.pop("rationale", None)
    else:
        rhythm["rationale"] = rationale


def _intent_fingerprint(route: str, source: str, intent: dict) -> str:
    return hashlib.sha256(_canonical({
        "route": route,
        "source": source,
        "intent": intent,
    })).hexdigest()


def _undeclared_fingerprint(route: str) -> str:
    return hashlib.sha256(_canonical({"route": route, "declared": False})).hexdigest()


def resolve_from_master(route: str, master: dict | None, master_path: str) -> dict:
    if route not in ROUTE_MASTERS:
        raise DirectorIntentError("E_ROUTE_UNKNOWN", f"未知业务路线：{route}")
    if master is not None and not isinstance(master, dict):
        raise DirectorIntentError("E_MASTER_INVALID", f"{master_path} 顶层必须是 JSON 对象",
                                  path=master_path)
    raw = explicit_intent(route, master) if master is not None else None
    if raw is not None:
        normalized = _normalize_explicit(raw, route)
        source = "director_intent"
    else:
        resolver = LEGACY_RESOLVERS.get(route)
        normalized = resolver(master) if resolver and isinstance(master, dict) else None
        source = "legacy_fields" if normalized else "undeclared"
    if normalized:
        intent = normalized["intent"]
        return {
            "schema": RESOLUTION_SCHEMA,
            "route": route,
            "master_path": master_path,
            "declared": True,
            "source": source,
            "strategy": normalized["strategy"],
            "direction": normalized["direction"],
            "style_brief_text": normalized["style_brief_text"],
            "review_focus": normalized["review_focus"],
            "intent": intent,
            "intent_sha256": _intent_fingerprint(route, source, intent),
        }
    return {
        "schema": RESOLUTION_SCHEMA,
        "route": route,
        "master_path": master_path,
        "declared": False,
        "source": "undeclared",
        "strategy": UNDECLARED_STRATEGY,
        "direction": "",
        "style_brief_text": "",
        "review_focus": [],
        "intent": None,
        "intent_sha256": _undeclared_fingerprint(route),
    }


def resolve_inline(raw: dict, route: str | None = None, master_path: str = "inline") -> dict:
    """Resolve a standalone director-intent/v1 object with the same fingerprint contract."""
    if not isinstance(raw, dict):
        raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID", "director intent 必须是对象")
    if route is None:
        route = _route_for_task_type(raw.get("task_type"))
        if route is None:
            raise DirectorIntentError(
                "E_DIRECTOR_INTENT_ROUTE_UNKNOWN",
                f"无法从 task_type={raw.get('task_type')!r} 判定业务路线")
    normalized = _normalize_explicit(raw, route)
    if not normalized:
        raise DirectorIntentError("E_DIRECTOR_INTENT_INVALID", "empty director intent")
    intent = normalized["intent"]
    return {
        "schema": RESOLUTION_SCHEMA,
        "route": route,
        "master_path": master_path,
        "declared": True,
        "source": "director_intent",
        "strategy": normalized["strategy"],
        "direction": normalized["direction"],
        "style_brief_text": normalized["style_brief_text"],
        "review_focus": normalized["review_focus"],
        "intent": intent,
        "intent_sha256": _intent_fingerprint(route, "director_intent", intent),
    }


def verify_resolution(doc: dict, expected_route: str | None = None) -> dict:
    """Reject invalid, internally inconsistent, forged or tampered resolution data."""
    if not isinstance(doc, dict) or doc.get("schema") != RESOLUTION_SCHEMA:
        raise DirectorIntentError("E_RESOLUTION_INVALID",
                                  f"需要 {RESOLUTION_SCHEMA} 解析对象")
    route = doc.get("route")
    if route not in ROUTE_MASTERS:
        raise DirectorIntentError("E_ROUTE_UNKNOWN", f"解析结果含未知业务路线：{route!r}")
    if expected_route is not None and route != expected_route:
        raise DirectorIntentError("E_DIRECTOR_INTENT_ROUTE_MISMATCH",
                                  f"解析结果路线 {route!r} 与期望路线 {expected_route!r} 不一致")
    declared = doc.get("declared")
    if not isinstance(declared, bool):
        raise DirectorIntentError("E_RESOLUTION_INVALID", "declared 必须是布尔值")
    source = doc.get("source")
    sha = doc.get("intent_sha256")
    if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
        raise DirectorIntentError("E_RESOLUTION_INVALID", "intent_sha256 必须是 64 位小写十六进制")
    if declared:
        intent = doc.get("intent")
        if not isinstance(intent, dict):
            raise DirectorIntentError("E_RESOLUTION_INVALID", "declared=true 时 intent 必须是对象")
        if source not in ("director_intent", "legacy_fields"):
            raise DirectorIntentError("E_RESOLUTION_INVALID",
                                      f"declared=true 时 source 非法：{source!r}")
        validate_embedded_intent(intent)
        validate_route_match(intent, route)
        actual = _intent_fingerprint(route, source, intent)
        if actual != sha:
            raise DirectorIntentError(
                "E_RESOLUTION_TAMPERED",
                f"导演意图解析结果指纹不匹配（过期、伪造或被修改）：记录={sha} 实际={actual}")
        normalized = _normalize_explicit(intent, route)
        expected = {
            "strategy": normalized["strategy"],
            "style_brief_text": normalized["style_brief_text"],
            "direction": normalized["direction"],
            "review_focus": normalized["review_focus"],
        }
        for key, value in expected.items():
            if doc.get(key) != value:
                raise DirectorIntentError(
                    "E_RESOLUTION_TAMPERED",
                    f"导演意图解析字段 {key} 与内嵌 intent 不一致（期望 {value!r}）")
    else:
        if source != "undeclared":
            raise DirectorIntentError("E_RESOLUTION_INVALID",
                                      f"declared=false 时 source 必须为 undeclared，得到 {source!r}")
        if doc.get("intent") is not None:
            raise DirectorIntentError("E_RESOLUTION_INVALID",
                                      "declared=false 时 intent 必须为 null")
        actual = _undeclared_fingerprint(route)
        if actual != sha:
            raise DirectorIntentError(
                "E_RESOLUTION_TAMPERED",
                f"未声明导演意图的解析结果指纹不匹配：记录={sha} 实际={actual}")
        for key, value in (("strategy", UNDECLARED_STRATEGY), ("direction", ""),
                           ("style_brief_text", ""), ("review_focus", [])):
            if doc.get(key) != value:
                raise DirectorIntentError(
                    "E_RESOLUTION_TAMPERED",
                    f"未声明解析字段 {key} 与声明状态不一致（期望 {value!r}）")
    if route == "music" and "intent_dependency_sha256" in doc:
        actual_dep = _music_intent_dependency(doc)
        if doc.get("intent_dependency_sha256") != actual_dep:
            raise DirectorIntentError(
                "E_RESOLUTION_TAMPERED",
                "音乐导演继承依赖指纹不匹配（过期、伪造或被修改）："
                f"记录={doc.get('intent_dependency_sha256')} 实际={actual_dep}")
    return copy.deepcopy(doc)


def verify_resolution_fresh(doc: dict, project: Path, route: str | None = None) -> dict:
    """Verify a resolution against the project's current authoritative master."""
    verified = verify_resolution(doc, expected_route=route)
    target_route = route or verified["route"]
    current = resolve_for_project(project, target_route)
    own_changed = current["intent_sha256"] != verified["intent_sha256"]
    dependency_changed = (target_route == "music"
                          and current.get("intent_dependency_sha256")
                          != verified.get("intent_dependency_sha256"))
    if own_changed or dependency_changed:
        detail = ("音乐导演继承的上游导演意图已变化；需重新判断现有音乐是否仍适用，不强制重新生成。"
                  if dependency_changed and not own_changed else
                  "导演意图解析结果已过期：与当前母稿解析的 intent_sha256 不一致 "
                  f"（解析={verified['intent_sha256']} 母稿={current['intent_sha256']}）")
        raise DirectorIntentError("E_DIRECTOR_INTENT_STALE", detail,
                                  path=current.get("master_path"))
    return current


def resolve_for_plan(plan: dict, route: str = "drama") -> dict:
    if route not in ROUTE_MASTERS:
        raise DirectorIntentError("E_ROUTE_UNKNOWN", f"未知业务路线：{route}")
    return resolve_from_master(route, plan, ROUTE_MASTERS[route][0])


def _inherited_intent(project: Path, intent: dict) -> dict | None:
    """Resolve an optional `serves` declaration against the upstream route master.

    A missing upstream declaration is reported as such, never replaced by a
    default. A pinned upstream fingerprint that no longer matches the current
    master marks the inheritance `stale_pin`; the specialist work is then out of
    date with the top director and must be revisited.
    """
    serves = intent.get("serves")
    if not isinstance(serves, dict):
        return None
    route = serves.get("route")
    if not _nonempty_str(route):
        return None
    pin = _text(serves.get("intent_sha256")) or None
    if route not in ROUTE_MASTERS or route == "music":
        return {"route": route, "status": "unsupported_upstream_route", "declared": False,
                "pin": pin, "intent_sha256": None}
    upstream = resolve_for_project(Path(project), route)
    if not upstream["declared"]:
        status = "upstream_undeclared"
    elif pin and pin != upstream["intent_sha256"]:
        status = "stale_pin"
    elif pin:
        status = "pinned"
    else:
        status = "inherited"
    row = {
        "route": route,
        "status": status,
        "declared": upstream["declared"],
        "source": upstream["source"],
        "master_path": upstream["master_path"],
        "strategy": upstream["strategy"],
        "direction": upstream["direction"],
        "style_brief_text": upstream["style_brief_text"],
        "review_focus": upstream["review_focus"],
        "intent_sha256": upstream["intent_sha256"],
        "pin": pin,
    }
    if _text(serves.get("scope")):
        row["scope"] = _text(serves.get("scope"))
    # relationship / authorization record an explicitly authorized artistic
    # stance (follow / counterpoint / contrast ...) so review does not treat
    # an authorized contrast against the picture as intent loss.
    for key in ("relationship", "authorization"):
        if _text(serves.get(key)):
            row[key] = _text(serves.get(key))
    # A stale pin asks for a re-check of the affected music design; it never
    # forces regeneration by itself.
    row["recheck_required"] = status == "stale_pin"
    return row


def _music_intent_dependency(resolved: dict) -> str:
    """Derived review dependency for music; never mutates the intent_sha256 definition.

    Standalone music has no upstream dependency. When `serves` is present, the
    upstream route status and fingerprint are folded into this separate digest so
    an upstream creative change invalidates music review freshness even though the
    music director's own design fingerprint is intentionally unchanged.
    """
    inherited = resolved.get("inherited") if isinstance(resolved.get("inherited"), dict) else None
    row = None
    if inherited is not None:
        row = {k: inherited.get(k) for k in (
            "route", "status", "declared", "source", "master_path", "intent_sha256",
            "pin", "scope", "relationship", "authorization", "recheck_required",
        ) if k in inherited}
    return hashlib.sha256(_canonical({
        "route": "music",
        "intent_sha256": resolved.get("intent_sha256"),
        "inherited": row,
    })).hexdigest()


def _with_inherited(project: Path, route: str, resolved: dict) -> dict:
    if route != "music":
        return resolved
    out = {**resolved}
    if resolved.get("declared"):
        inherited = _inherited_intent(project, resolved.get("intent") or {})
        if inherited is not None:
            out["inherited"] = inherited
    out["intent_dependency_sha256"] = _music_intent_dependency(out)
    return out


def resolve_for_project(project: Path, route: str) -> dict:
    if route not in ROUTE_MASTERS:
        raise DirectorIntentError("E_ROUTE_UNKNOWN", f"未知业务路线：{route}")
    project = Path(project)
    existing: list[tuple[str, dict]] = []
    for rel in ROUTE_MASTERS[route]:
        path = project / rel
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8-sig")
            master = json.loads(text)
        except (OSError, json.JSONDecodeError) as exc:
            raise DirectorIntentError(
                "E_MASTER_UNREADABLE",
                f"母稿存在但无法读取或 JSON 损坏：{rel}: {exc}", path=rel) from exc
        if not isinstance(master, dict):
            raise DirectorIntentError("E_MASTER_INVALID",
                                      f"母稿顶层必须是 JSON 对象：{rel}", path=rel)
        existing.append((rel, master))
    if not existing:
        return _with_inherited(project, route,
                               resolve_from_master(route, None, ROUTE_MASTERS[route][0]))
    # Authoritative precedence: an explicit director_intent in any route master
    # wins over legacy-derived fields in another master, regardless of file
    # order. Within the same tier, ROUTE_MASTERS order is authoritative (for
    # motion_transfer: transfer-plan before motion-sequence; for music:
    # task/music/music-plan.json before workspace music-plan.json).
    for rel, master in existing:
        if explicit_intent(route, master) is not None:
            try:
                resolved = resolve_from_master(route, master, rel)
            except DirectorIntentError as exc:
                raise DirectorIntentError(exc.code, str(exc),
                                          path=exc.path or rel) from exc
            return _with_inherited(project, route, resolved)
    last_undeclared = None
    for rel, master in existing:
        try:
            resolved = resolve_from_master(route, master, rel)
        except DirectorIntentError as exc:
            raise DirectorIntentError(exc.code, str(exc),
                                      path=exc.path or rel) from exc
        if resolved["declared"]:
            return _with_inherited(project, route, resolved)
        if last_undeclared is None:
            last_undeclared = resolved
    return _with_inherited(project, route, last_undeclared)


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Resolve director_intent from an existing route master (read-only)")
    ap.add_argument("--project", required=True, type=Path)
    ap.add_argument("--route", required=True, choices=sorted(ROUTE_MASTERS))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        result = resolve_for_project(args.project, args.route)
    except DirectorIntentError as exc:
        if args.json:
            print(json.dumps({"error": exc.as_dict()}, ensure_ascii=False, indent=2))
        else:
            print(f"ERROR {exc.code}: {exc}" + (f" ({exc.path})" if exc.path else ""))
        return 2
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"{args.route}: declared={result['declared']} source={result['source']} "
              f"strategy={result['strategy']} intent_sha256={result['intent_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
