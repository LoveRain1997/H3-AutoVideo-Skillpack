#!/usr/bin/env python3
"""DICI capability catalog and resolver (capability-catalog/v1).

Director intent -> capability request -> registered implementation. This module
does not choose models, engine templates, workflow nodes, or creative content.
It only answers: which registered skill/script can honour this request, and what
is missing if none can.
"""
from __future__ import annotations

import argparse
import shutil
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "core" / "abstraction" / "capability-catalog.json"
REQUEST_SCHEMA = ROOT / "core" / "schemas" / "capability-request.schema.json"
RESOLUTION_SCHEMA = ROOT / "core" / "schemas" / "capability-resolution.schema.json"
CATALOG_SCHEMA = ROOT / "core" / "schemas" / "capability-catalog.schema.json"

STATUS_VALUES = {
    "technical": {"native", "derived", "limited", "unsupported", "unknown"},
    "evidence": {"documented", "source_verified", "none"},
    "executable": {"ready", "needs_derivation", "unavailable", "unknown"},
    "policy": {"allowed", "denied", "unconfirmed"},
}
NECESSITY = {"hard", "preferred", "optional"}

# Engine-specific condition capabilities.  The request stays engine-neutral;
# the resolver projects it onto the locked engine's continuity facts.
_ENGINE_CAPABILITY_REQUIREMENTS = {
    "video.condition.first_frame": ("first_frame_binding",),
    "video.condition.last_frame": ("last_frame_binding",),
    "video.condition.timed_keyframe": ("timed_keyframe_binding",),
    "video.condition.audio_reference": ("audio_reference_binding",),
    "video.condition.runtime_ref": ("frame_reference_chain",),
    "video.continuity.long_shot": (),
    "video.h3.i2va": ("first_frame_binding",),
    "video.h3.l2va": ("last_frame_binding",),
    "video.h3.fl2va": ("first_frame_binding", "last_frame_binding"),
}
ENGINE_VALUES = {"comfyui", "tela"}

# Layered capability discovery by creative domain. Classifies capabilities by their
# catalog identity (never by matching user brief keywords). Four layers:
# domain -> creative problems -> candidate capabilities & owner skills -> full SKILL.md on demand.
DOMAIN_NAVIGATION = (
    ("音乐与声音设计",
     ["作品情绪与节奏基调如何建立", "对白/内心独白/环境声/音效/音乐如何分工", "音色锁定与情绪表演如何分离",
      "对白或歌唱的声线、口型与表演如何由模型原生完成"],
     ["creative.music_direction", "creative.music_analysis", "audio.music_generation",
      "audio.voice_generation", "audio.sfx_generation", "audio.audio_processing",
      "video.condition.audio_reference", "video.h3.native_dialogue_performance"]),
    ("摄影与空间调度",
     ["景别、机位、构图与人物距离如何表达关系", "固定机位还是运动镜头更有表现力", "多人站位、遮挡与视线如何调度"],
     ["creative.camera_design"]),
    ("角色、场景与视觉参考",
     ["人物身份与服装如何跨镜头稳定", "环境与道具外观如何统一", "多张参考图各自控制什么维度"],
     ["visual.asset_inventory", "visual.identity_anchor", "visual.multi_view_identity", "visual.scene_anchor",
      "visual.prop_anchor", "visual.image_generation", "visual.image_editing", "reference.authority_mapping",
      "reference.lora_adapter", "analysis.image_analysis"]),
    ("关键帧、分镜与动作预演",
     ["开场或结尾画面需要精确落点吗", "复杂调度是否需要视觉辅助", "镜头中段姿态如何控制"],
     ["visual.opening_hero_keyframe", "visual.storyboard_lineart", "video.condition.first_frame",
      "video.condition.last_frame", "video.condition.timed_keyframe", "video.condition.soft_reference",
      "video.condition.runtime_ref"]),
    ("编舞、动作与表演",
     ["动作如何形成母题、发展与变奏", "源视频动作如何保留并替换人物", "人物行为动机与微表情如何设计"],
     ["creative.dance_choreography", "motion.motion_extraction", "motion.motion_transfer",
      "creative.video_reverse", "creative.story_development", "video.condition.motion_reference_mitigation"]),
    ("剪辑、节奏与连续生成",
     ["独立短镜头还是一镜到底", "单镜头跨窗口或跨段如何承接", "快慢切与音乐重音如何配合",
      "生成画面与原始音乐时长或局部节奏不一致时如何有限校准"],
     ["creative.segment_planning", "video.continuity.long_shot",
      "post.audio_video_alignment", "post.merge", "post.subtitle", "post.upscale"]),
)
# Stage applicability for domain navigation (never filtered by user keywords). Keyframe/lineart
# preproduction is decided in design and executed via capability mapping, not newly spawned at prompts.
DOMAIN_STAGES = {
    "音乐与声音设计": ("design", "prompts", "capability"),
    "摄影与空间调度": ("design", "prompts"),
    "角色、场景与视觉参考": ("design", "prompts", "capability"),
    "关键帧、分镜与动作预演": ("design", "capability"),
    "编舞、动作与表演": ("design", "prompts"),
    "剪辑、节奏与连续生成": ("design", "prompts", "capability"),
}
_ENGINEERING_PREREQUISITES = {
    "model.route_selection", "execution.video_generation", "execution.config_generate",
    "execution.workflow_analysis", "execution.capability_evidence",
}


class CatalogError(ValueError):
    """Catalog is structurally invalid."""


def load_catalog(path: Path | str = CATALOG_PATH) -> dict:
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != "capability-catalog/v1":
        raise CatalogError(f"{path}: schema must be capability-catalog/v1")
    if not data.get("version"):
        raise CatalogError(f"{path}: version is required")
    return data


def index_catalog(catalog: dict) -> dict:
    caps: dict[str, dict] = {}
    for category in catalog.get("categories") or []:
        for cap in category.get("capabilities") or []:
            cid = str(cap.get("id") or "")
            if not cid:
                raise CatalogError("capability without id")
            if cid in caps:
                raise CatalogError(f"duplicate capability id: {cid}")
            item = dict(cap)
            item["category"] = category.get("id")
            caps[cid] = item
    skills: dict[str, dict] = {}
    for skill in catalog.get("skills") or []:
        sid = str(skill.get("id") or "")
        if not sid:
            raise CatalogError("skill without id")
        if sid in skills:
            raise CatalogError(f"duplicate skill id: {sid}")
        skills[sid] = skill
    impls: dict[str, list[dict]] = {}
    seen: set[str] = set()
    for impl in catalog.get("implementations") or []:
        iid = str(impl.get("id") or "")
        if not iid:
            raise CatalogError("implementation without id")
        if iid in seen:
            raise CatalogError(f"duplicate implementation id: {iid}")
        seen.add(iid)
        cid = str(impl.get("capability_id") or "")
        if cid not in caps:
            raise CatalogError(f"{iid}: unknown capability_id {cid}")
        impls.setdefault(cid, []).append(impl)
    for cid in caps:
        if cid not in impls:
            raise CatalogError(f"{cid}: no registered implementation")
    for cid, items in impls.items():
        items.sort(key=lambda x: (int(x.get("priority", 100)), str(x.get("id"))))
    interfaces = {}
    for cid, cap in caps.items():
        key = cap.get("interface_id")
        if key:
            if key in interfaces or key in caps:
                raise CatalogError(f"duplicate interface id: {key}")
            interfaces[key] = cid
    return {"capabilities": caps, "skills": skills, "implementations": impls, "interfaces": interfaces}


def stage_opportunities(plan: dict, root: Path, *, catalog=None, repo=ROOT) -> dict:
    """Project a lightweight navigation view from existing registered capabilities.

    Scope and engine hints are not resolution, execution proof, or a new
    requirement list. Keep candidates from other engines visible as contrasts.
    """
    root, repo = Path(root), Path(repo)
    stage, route = plan["stage"], plan["route"]
    engine = plan.get("platform", {}).get("engine")
    index = index_catalog(catalog if catalog is not None else load_catalog(repo / "core/abstraction/capability-catalog.json"))
    units = json.loads((repo / "core/quality/route-units.json").read_text(encoding="utf-8"))
    owners = set(units["routes"].get(route, {}).get("skills", []))
    source_paths = {row["path"] for row in plan["current"] + plan["on_demand"]}
    owners.update(sid for sid, skill in index["skills"].items() if skill.get("path") in source_paths)
    # Read explicit requests only; an absent request is not proof of an
    # omitted creative decision, and a recorded request is not an approval.
    req_path = root / "task/capability-requests.json"
    requests, request_state, request_error = [], "NOT_RECORDED", None
    if req_path.is_file():
        try:
            doc = load_requests(req_path)
            for row in doc["requests"]:
                if not isinstance(row, dict) or not isinstance(row.get("capability_id"), str):
                    raise ValueError("invalid request row")
                if not isinstance(row.get("requirements", {}), dict):
                    raise ValueError("invalid request requirements")
                requests.append({"capability_id": row["capability_id"], "request_id": row.get("request_id"),
                                 "necessity": row.get("necessity"), "scope": row.get("scope") or {},
                                 "document_job_id": doc.get("job_id"),
                                 "implementation_id": (row.get("requirements") or {}).get("implementation_id")})
            request_state = "RECORDED_UNVERIFIED"
        except (OSError, ValueError, TypeError) as exc:
            requests, request_state, request_error = [], "UNREADABLE", str(exc)
    for row in requests:
        row["capability_id"] = index["interfaces"].get(row["capability_id"], row["capability_id"])
    declared = {row["capability_id"] for row in requests}
    all_route_skills = {sid for spec in units["routes"].values() for sid in spec.get("skills") or []}
    groups = {"route_professional": [], "cross_domain": [], "implementation_options": []}
    for cid, cap in index["capabilities"].items():
        category = cap["category"]
        impls = index["implementations"][cid]
        cap_owners = set(cap.get("owner_skills") or [])
        owner_route_match = bool(cap_owners & owners)
        owner_types = {index["skills"].get(owner, {}).get("type") for owner in cap_owners}
        route_bound = bool(cap_owners) and cap_owners <= all_route_skills
        if category == "creative":
            if owner_route_match:
                group = "route_professional"
            elif cid.startswith("creative.director_plan_"):
                # Another route's top-level director plan is not a cross-domain commission.
                continue
            elif owner_types <= {"orchestrator"}:
                continue
            elif owner_types & {"director", "functional"} or cid in declared:
                # Discovery only: a director may commission another domain's
                # professional capability without changing the primary route.
                group = "cross_domain"
            else:
                continue
        elif category == "visual" or cid == "reference.authority_mapping":
            group = "cross_domain"
        elif category == "execution":
            # Route-bound execution capabilities (e.g. a runtime or H3 mode)
            # stay hidden from routes that do not own that skill.
            if route_bound and not owner_route_match:
                continue
            group = "implementation_options"
        elif category in ("reference", "post", "audio", "analysis", "motion"):
            group = "implementation_options"
        elif cid in declared:
            group = "implementation_options"
        else:
            continue
        implementations = []
        for impl in impls:
            engines = impl.get("engines") or []
            relation = ("ENGINE_UNCONFIRMED" if engine not in ENGINE_VALUES else
                        "OTHER_ENGINE" if engines and engine not in engines else
                        "DECLARED_ENGINE_MATCH" if engines else "ENGINE_NOT_RESTRICTED_IN_CATALOG")
            implementations.append({"id": impl["id"], "path": impl.get("path"),
                                    "provider": impl.get("provider"),
                                    "engines": engines, "engine_relation": relation,
                                    "catalog_status": impl.get("status"),
                                    "requires_capabilities": impl.get("requires_capabilities") or [],
                                    "conflicts_with": impl.get("conflicts_with") or [],
                                    "approval_required": bool(impl.get("approval_required"))})
        groups[group].append({"id": cid, "label": cap.get("label"), "purpose": cap.get("summary"),
                              "owner_skills": cap.get("owner_skills") or [],
                              "catalog_default_necessity": cap.get("default_necessity"),
                              "request_state": "RECORDED_UNVERIFIED" if cid in declared else
                                  ("UNKNOWN" if request_state == "UNREADABLE" else "NOT_RECORDED"),
                              "implementations": implementations})
    visible_rows = {row["id"]: row for rows in groups.values() for row in rows}
    domains = []
    for domain_name, problems, cap_ids in DOMAIN_NAVIGATION:
        allowed_stages = DOMAIN_STAGES.get(domain_name)
        if allowed_stages and stage not in allowed_stages:
            continue
        rows = [visible_rows[cid] for cid in cap_ids if cid in visible_rows]
        if not rows:
            continue
        domains.append({
            "domain": domain_name,
            "problems": list(problems),
            "candidates": [{"id": r["id"], "label": r["label"],
                            "owner_skills": list(r["owner_skills"] or [])} for r in rows],
            "detail_hint": "owner_skills 非空时读其对应 SKILL.md 获取适用/不适用与组合方式；"
                           "owner_skills 为空或查实现/provider/资源前提时运行 h3av capability list --id <能力ID>",
        })
    return {"stage": stage, "route": route, "locked_engine": engine,
            "director": units["routes"].get(route, {}).get("director"),
            "status": "NAVIGATION_ONLY", "groups": groups, "domains": domains,
            "request_state": request_state, "request_error": request_error, "recorded_requests": requests,
            "unregistered_request_ids": sorted(declared - set(index["capabilities"])),
            "decision_sources": {rel: ("PRESENT_UNVERIFIED" if (root / rel).is_file() else "NOT_RECORDED")
                                 for rel in ("task/capability-discovery.json", "task/capability-decisions.json",
                                             "task/capability-execution-receipt.json")}}


def audio_implementation(capability_id=None, *, backend=None, features=(), operation="render", catalog=None, model_id=None):
    """Resolve a local adapter contract, never grant execution or claim runtime availability."""
    if not capability_id and not backend:
        raise ValueError("需明确 --capability 或 --backend")
    entries = index_catalog(catalog if catalog is not None else load_catalog())["implementations"]
    candidates = (row for cid, rows in entries.items() if cid.startswith("audio.")
                  and (not capability_id or cid == capability_id) for row in rows)
    return _audio_choice(candidates, capability_id, operation, backend, model_id, features)


def _audio_choice(candidates, capability_id, operation, backend=None, model_id=None, features=()):
    options = [row for row in candidates if row.get("adapter", {}).get("operation") == operation
               and (not backend or backend == row["provider"])
               and (not model_id or model_id == row["adapter"]["model_id"])
               and row["status"]["policy"] != "denied"
               and row["status"]["technical"] != "unsupported"
               and row["status"]["executable"] != "unavailable"
               and set(features) <= set(row["adapter"]["supported_features"])]
    if not options:
        raise ValueError(f"本地声音能力不支持该请求：{capability_id} / {backend} / {list(features)}")
    return min(options, key=lambda row: (row["priority"], row["id"]))


def _capability_technical_check(cap_ids, index):
    """Validate technical availability, conflicts and prerequisites for explicitly chosen capabilities.

    Never judges artistic suitability. Engineering prerequisites are marked so the AI knows
    CLI build/run supplies them; real capability gaps surface alternatives from the catalog.
    """
    pending = []
    selected_set = set(cap_ids)
    conflicts, missing, alternatives, audio_engines, unavailable = [], [], [], {}, []
    provider_knowledge = {}
    impls = index["implementations"]
    for cid in cap_ids:
        cap = index["capabilities"].get(cid)
        if not cap:
            continue
        usable = [row for row in impls.get(cid, [])
                  if row.get("status", {}).get("policy") != "denied"
                  and row.get("status", {}).get("technical") != "unsupported"
                  and row.get("status", {}).get("executable") != "unavailable"]
        if cap.get("owner_skills") and usable:
            refs = []
            for row in usable:
                item = {"implementation": row.get("id"), "provider": row.get("provider")}
                if row.get("notes"):
                    item["notes"] = row["notes"]
                adapter = row.get("adapter") or {}
                if adapter.get("direction_source"):
                    item["direction_reference"] = {
                        "path": adapter["direction_source"],
                        "locator": adapter.get("direction_locator"),
                    }
                refs.append(item)
            provider_knowledge[cid] = {"owner_skills": list(cap.get("owner_skills") or []),
                                       "implementations": refs}
        if not usable:
            unavailable.append(cid)
            fb = cap.get("fallback_capability")
            if fb and fb in index["capabilities"]:
                alternatives.append({"capability_id": cid, "fallback_capability": fb,
                                     "label": index["capabilities"][fb].get("label")})
        viable = []
        issues = []
        for row in usable:
            row_conflicts = []
            for other in row.get("conflicts_with") or []:
                other_cap = index["interfaces"].get(other, other)
                if other.startswith("impl."):
                    match = next((r["capability_id"] for rows in impls.values() for r in rows
                                  if r["id"] == other), other)
                    other_cap = match
                if other_cap in selected_set:
                    row_conflicts.append({"capability_id": cid, "implementation": row["id"],
                                      "conflicts_with": other_cap, "reason": row.get("notes") or "登记实现互斥"})
            req_missing = []
            for r in (row.get("requires_capabilities") or []):
                rcap = index["interfaces"].get(r, r)
                if rcap not in selected_set and rcap not in _ENGINEERING_PREREQUISITES and r not in _ENGINEERING_PREREQUISITES:
                    req_missing.append(rcap)
            if not row_conflicts and not req_missing:
                viable.append(row)
            else:
                issues.append((row, row_conflicts, req_missing))
        if not viable:
            for row, row_conflicts, req_missing in issues:
                conflicts.extend(row_conflicts)
                if req_missing:
                    missing.append({"capability_id": cid, "implementation": row["id"],
                                    "non_auto_requires": req_missing})
        elif not _pick_usable([r for r in viable if not r.get("approval_required")])[0]:
            pending.append(cid)
        if cid.startswith("audio."):
            try:
                operations = {r["adapter"]["operation"] for r in viable if r.get("adapter")}
                if len(operations) != 1:
                    raise ValueError(f"{cid} 无唯一可用音频操作，请核对登记实现")
                operation = operations.pop()
                chosen = _audio_choice(viable, cid, operation)
                entry = {
                    "operation": operation, "selected_provider": chosen["provider"], "selected_model": chosen["adapter"].get("model_id"),
                    "registered_options": sorted({r["provider"] for r in impls.get(cid, [])
                                                  if r.get("status", {}).get("policy") != "denied"}),
                    "note": "业务声明能力 ID 即可；换引擎只改适配层选择，H3 原生对白不被外部 TTS 默认覆盖。",
                }
                if chosen["adapter"].get("direction_source"):
                    entry["direction_reference"] = {
                        "path": chosen["adapter"]["direction_source"],
                        "locator": chosen["adapter"].get("direction_locator"),
                    }
                audio_engines[cid] = entry
            except ValueError as exc:
                if cid not in unavailable:
                    unavailable.append(cid)
                audio_engines[cid] = {"status": "NO_LOCAL_IMPLEMENTATION", "reason": str(exc)}
    return {"status": "OK" if not conflicts and not unavailable and not missing else "TECHNICAL_GAPS",
            "artistic_choice": "BY_AI_DIRECTOR", "conflicts": conflicts,
            "scope": "catalog_only", "execution": "NOT_RUN",
            "needs_confirmation": [cid for cid in pending if cid not in unavailable],
            "unavailable_capabilities": unavailable, "alternatives": alternatives,
            "missing_prerequisites": missing, "audio_implementations": audio_engines,
            "provider_knowledge": provider_knowledge}


def creative_call(route, request, selected, *, delivery=None, music_source=None, story_source=None, proposal_only=False):
    """Deliver capability info, validate explicit choices and hand off to the host AI's direction.

    Never maps brief words to artistic choices (lineart, LoRA, keyframes, camera style or cases).
    `--use` accepts registered Skill IDs or capability IDs; explicit capability IDs get a
    technical check (availability, conflicts, prerequisites and alternatives).
    """
    if not request.strip():
        raise ValueError("需要本轮创作原话或简短委托")
    units = json.loads((ROOT / "core/quality/route-units.json").read_text(encoding="utf-8"))
    spec = units["routes"].get(route)
    import reading_receipt as rr
    standalone = rr.standalone_routes()
    if spec is None and route not in standalone:
        raise ValueError("--brief 创作试排指定 --route " + " / ".join(
            list(units["routes"]) + sorted(k for k in standalone if k not in units["routes"]))
                         + "。未定路线先用 knowledge browse 浏览，独立任务查 skills/intent-router/SKILL.md")
    if spec is not None:
        director = spec["director"]
        route_skills = list(spec.get("skills") or [])
    else:
        director = standalone[route]
        route_skills = [director]
    h3_prompt = "h3-multimodal-prompt" in route_skills
    registry = load_catalog(CATALOG_PATH)
    index = index_catalog(registry)
    catalog = index["skills"]
    raw_selected = list(dict.fromkeys(index["interfaces"].get(s, s) for s in selected or []))
    cap_selected = [x for x in raw_selected if x not in catalog and x in index["capabilities"]]
    unknown = [x for x in raw_selected if x not in catalog and x not in index["capabilities"]]
    if unknown:
        raise ValueError("未登记的专业入口或能力 ID：" + ", ".join(sorted(unknown)))
    selected = [s for s in raw_selected if s in catalog]
    # Resolve only explicitly requested work. Shared owners are consumers, not assignments.
    for cid in cap_selected:
        cap = index["capabilities"][cid]
        owners = cap.get("owner_skills") or []
        providers = {i["provider"] for i in index["implementations"][cid]
                     if i["kind"] == "skill" and i["provider"] in owners}
        if len(providers) == 1:
            selected.append(providers.pop())
        elif len(owners) == 1 and {"generated_image", "music_candidate"}.intersection(cap.get("produces", [])):
            selected.append(owners[0])
    # The adapter consumes verified API graph facts. Analysis alone never schedules adaptation.
    if "workflow-adapter" in selected:
        selected = [name for name in selected if name != "cf-workflow-analyzer"]
        selected.insert(selected.index("workflow-adapter"), "cf-workflow-analyzer")
    # A route lists available specialties. Do not assign every owner in the route.
    selected = list(dict.fromkeys(selected))
    if music_source is not None and (route != "dance" or music_source not in {"original", "existing", "none"}):
        raise ValueError("--music-source original / existing / none 仅用于舞蹈试排")
    if route == "dance":
        if music_source is None:
            if "music-director" in selected:
                music_source = "original"
            elif "music-analysis" in selected:
                music_source = "existing"
        if ((music_source != "original" and "music-director" in selected)
                or (music_source == "none" and "music-analysis" in selected)):
            raise ValueError("音乐来源与选用的专业能力冲突，不能替换原声或跳过实测")
        if music_source in {"original", "existing"}:
            selected.append("music-director" if music_source == "original" else "music-analysis")
    if story_source not in (None, "undecided", "seed", "screenplay", "none"):
        raise ValueError("未知故事来源")
    if "story-developer" in selected and story_source in ("screenplay", "none"):
        raise ValueError("故事开发与已声明的故事来源冲突")
    if story_source is None:
        story_source = "seed" if "story-developer" in selected else "none"
    story = story_source in ("seed", "undecided")
    tasks = list(dict.fromkeys((["story-developer"] if story else []) + [director, *selected]))

    def step(name):
        skill = catalog[name]
        if not (ROOT / skill["path"]).is_file():
            raise ValueError("专业入口不可读：" + skill["path"])
        return {"skill": name, "read": skill["path"], "returns": skill["output_contract"]}
    # `planned` lists only explicitly selected specialties and real technical
    # prerequisites. It preserves selection order and never assigns choreography,
    # camera or reference specialties the director AI did not choose.
    order = [k for k in tasks if k != "h3-multimodal-prompt"]
    # A projectless request contains no completed design, verified media or approved bindings.
    current = "story-developer" if story else director
    unresolved = route == "dance" and music_source is None
    import director_intent
    status = ("NEEDS_STORY_DECISION" if story_source == "undecided" else
              "NEEDS_MUSIC_DECISION" if unresolved else "DESIGN_ONLY")
    full_nav = compact_navigation(stage_opportunities(
        {"stage": "design", "route": route, "platform": {}, "current": [], "on_demand": []}, ROOT,
        catalog=registry))
    # Default creative_call gives only domain + problem overview; capability IDs and owner skills
    # expand per domain via `h3av capability list --domain` so overview stays small and non-prescriptive.
    slim_nav = {
        "status": full_nav["status"],
        "note": "概览只列领域与创作问题；用 h3av capability list --domain \"<领域>\" 展开候选能力，再 --id <ID> 查详情。",
        "domains": [{"domain": d["domain"], "problems": d["problems"]} for d in full_nav["domains"]],
    }
    out = {"route": route, "director": director, "status": status, "story_source": story_source,
           "execution": "NOT_RUN", **director_intent.creative_handoff(route, story_source=story_source),
           "request": request, "assignments": [step(current)],
           "planned": [step(k) for k in order if k != current],
           "planned_note": "按所选入口列出，不是强制排程；阅读与执行顺序由 AI 按作品目标决定。",
           "capability_navigation": slim_nav,
           "problem_index": {"path": "references/KNOWLEDGE_INDEX.md", "section": "## 0. 分析问题入口（先问问题，再读原文）",
                             "how_to_read": "h3av knowledge chapter --path <文件> --locator <章节标题> 取对应章节正文"},
           "discovery": {
               "basis": "catalog_only_not_semantic_retrieval",
               "note": "同一目录对所有 brief 相同；本命令不做关键词召回。已知方法直接读权威章节，"
                       "开放问题用 knowledge search --semantic 分别发现候选并核对适用条件，"
                       "把结论写进母稿与原生提示词；不要因为目录列出就全部加载。"}}
    if proposal_only:
        out["proposal_only"] = True
        out["status"] = "PROPOSAL_ONLY" if out["status"] == "DESIGN_ONLY" else out["status"]
    if cap_selected:
        out["technical_check"] = _capability_technical_check(cap_selected, index)
        if out["technical_check"]["status"] != "OK":
            out["status_note"] = "technical_check 列出缺失依赖、实现冲突和可用选项；不得擅自替换锁定路线。"
    if route == "dance":
        out["music_source"] = music_source or "undecided"
        out["clock"] = "performance" if music_source == "none" else "unverified"
    if "analysis.image_analysis" in cap_selected:
        out["image_analysis"] = {"source": "IMAGE_GEN.md", "execution": "NOT_RUN"}
    if "asset-art-director" in tasks and (
            "asset-art-director" in raw_selected or "analysis.image_analysis" not in cap_selected
            or any("generated_image" in index["capabilities"][cid].get("produces", []) for cid in cap_selected)):
        out["images"] = {"source": "IMAGE_GEN.md", "method": "local_only"}
    if "music-director" in tasks:
        music = audio_implementation("audio.music_generation", catalog=registry)
        adapter = music["adapter"]
        out["music"] = {"capability_id": music["capability_id"], "provider": music["provider"],
                        "plan": "task/music/music-plan.json", "serves": route}
        if route == "dance":
            out["music"]["after_master"] = {
                "read": catalog["music-analysis"]["path"],
                "when": "实际母带可用后，先实测乐句、节拍、留白和唱句，再细排舞句与口型。"}
        if adapter.get("direction_source"):
            out["music"]["adapter"] = adapter["direction_source"]
            out["music"]["direction_reference"] = {"path": adapter["direction_source"],
                                                   "locator": adapter["direction_locator"]}
    if route == "dance" and "music-analysis" in tasks:
        out["performance_audio"] = {"verified_content": False, "now": out["now"],
                                    "music_read": catalog["music-analysis"]["path"]}
    if delivery is not None:
        if not h3_prompt:
            raise ValueError("--delivery 仅用于 H3 视频路线试排")
        import gen_build_config
        size, rate, frames = delivery
        import re
        if not re.fullmatch(r"[1-9][0-9]*x[1-9][0-9]*", size) or int(rate) <= 0 or int(frames) <= 0:
            raise ValueError("--delivery 需要 宽x高 整数帧率 总帧数")
        fps, count = int(rate), int(frames)
        seconds = count / fps
        # One continuous take for comparison only. Real compilation uses actual Job boundaries.
        cfg = {"mode": route, "defaults": {"fps": 24},
               "postprocess": {"trim_to_target": True}}
        gen_build_config.apply_time_budget(cfg, [{"id": "take", "seconds": seconds}], {}, [])
        budget = cfg["postprocess"]["segments"]["take"]
        out["delivery"] = {"size": size, "fps": fps, "frames": count, "seconds": seconds,
                           "single_take_24fps_estimate": budget,
                           "note": "整帧交付目标。24fps 仅试算，实际画幅、生成网格和音画时钟按锁定引擎复核。"
                                   "试算中的裁切仅为网格对照，默认遵循 Native Duration First；"
                                   "如需后期适配，按原速对齐母带，核验实际尺寸、帧数和尾帧；不自动许可插帧或改速。"}
    return out


def compact_navigation(opportunities):
    """Project candidate navigation for the default task context without treating it as requirements."""
    rows = ((opportunities or {}).get("groups") or {}).get("cross_domain") or []
    candidates = [
        {"id": row.get("id"), "label": row.get("label"),
         "owner_skills": list(row.get("owner_skills") or [])}
        for row in rows if isinstance(row, dict) and row.get("id")
    ]
    domains = [
        {"domain": d["domain"], "problems": list(d.get("problems") or []),
         "capability_ids": [c["id"] for c in d.get("candidates") or []]}
        for d in (opportunities or {}).get("domains") or []
        if isinstance(d, dict) and d.get("domain")
    ]
    return {
        "status": "NAVIGATION_ONLY",
        "note": "这是当前路线的通用能力目录，不随具体 brief 变化，不是需求清单，也不是对本次需求的召回结论；"
                "也不代替创意构思：可先由 AI 把作品目标拆成创作问题，再按文案、素材与作品目标只选实际需要的能力，"
                "也可反向查看这些能力能打开什么艺术可能，但不为用能力而用能力；"
                "不需要就不加载，简单作品可零跨领域调度；不授予生成或执行权限。"
                "展开具体使用说明：owner_skills 非空时读其 SKILL.md，或统一运行 h3av capability list --id <ID> 查实现与详情。",
        "candidates": candidates,
        "domains": domains,
    }


def validate_catalog(catalog: dict, root: Path | None = None, strict_paths: bool = True) -> list[str]:
    """Return warnings; raise CatalogError on hard structural errors."""
    root = Path(root or ROOT)
    index = index_catalog(catalog)
    warnings: list[str] = []
    for cid, cap in index["capabilities"].items():
        fallback = cap.get("fallback_capability")
        if fallback and fallback not in index["capabilities"]:
            raise CatalogError(f"{cid}: unknown fallback_capability {fallback}")
        for owner in cap.get("owner_skills") or []:
            if owner not in index["skills"]:
                raise CatalogError(f"{cid}: unknown owner_skill {owner}")
    for sid, skill in index["skills"].items():
        if skill.get("type") not in {"director", "functional", "orchestrator", "adapter"}:
            raise CatalogError(f"{sid}: invalid skill.type")
        for cid in skill.get("capabilities") or []:
            if cid not in index["capabilities"]:
                raise CatalogError(f"{sid}: unknown capability {cid}")
        path = skill.get("path")
        if path and strict_paths and not (root / path).exists():
            warnings.append(f"{sid}: skill path missing: {path}")
    for cid, items in index["implementations"].items():
        for impl in items:
            engines = impl.get("engines") or []
            if not isinstance(engines, list) or set(engines) - ENGINE_VALUES:
                raise CatalogError(f"{impl.get('id')}: invalid implementation engines")
            for field in ("requires_capabilities", "conflicts_with"):
                values = impl.get(field) or []
                if not isinstance(values, list) or set(values) - set(index["capabilities"]) or cid in values:
                    raise CatalogError(f"{impl.get('id')}: invalid {field}")
            status = impl.get("status") or {}
            for dim, allowed in STATUS_VALUES.items():
                value = status.get(dim)
                if value not in allowed:
                    raise CatalogError(f"{impl.get('id')}: invalid status.{dim}={value!r}")
            path = impl.get("path")
            if path and strict_paths and not (root / path).exists():
                warnings.append(f"{impl.get('id')}: implementation path missing: {path}")
    return warnings


def _validate_with_schema(document: dict, schema_path: Path) -> None:
    try:
        import jsonschema
    except Exception:
        return
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.validate(document, schema)


def load_requests(path: Path | str) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        data = {"schema": "capability-request/v1", "requests": data}
    if not isinstance(data, dict):
        raise ValueError("request file must be an object or an array of requests")
    if data.get("schema") != "capability-request/v1":
        raise ValueError("request file schema must be capability-request/v1")
    if not isinstance(data.get("requests"), list) or not data["requests"]:
        raise ValueError("request file must contain a non-empty requests array")
    return data


def _pick_usable(items: list[dict]) -> tuple[dict | None, list[dict]]:
    """第三方支持即默认可用；仅明确 denied / unsupported / unavailable 不进入候选。"""
    usable = []
    for impl in items:
        status = impl.get("status") or {}
        if status.get("policy") == "denied" or status.get("technical") == "unsupported" \
                or status.get("executable") == "unavailable":
            continue
        usable.append(impl)
    return (usable[0] if usable else None), usable[1:]


def _selected(impl: dict) -> dict:
    status = impl.get("status") or {}
    return {
        "implementation_id": impl.get("id"),
        "kind": impl.get("kind"),
        "provider": impl.get("provider"),
        "path": impl.get("path"),
        "status": {dim: status.get(dim) for dim in STATUS_VALUES},
        "approval_required": bool(impl.get("approval_required")),
    }


def _load_asset_index(root: Path | str | None) -> tuple[dict[str, dict], bool]:
    """Read project asset registrations used to verify ``inputs.*.asset_id``.

    The authoritative local manifest is ``assets/manifest.json``
    (asset-manifest/v1).  Older project files put assets in
    ``project.json`` as ``assets[].id/file``.  Both are read without modifying
    anything.  The boolean says whether an asset registry was actually found,
    so an intentionally empty registry is still a verifiable registry.
    """
    if root is None:
        return {}, False
    root = Path(root)
    index: dict[str, dict] = {}
    available = False

    def add(item: dict) -> None:
        if not isinstance(item, dict):
            return
        aid = str(item.get("asset_id") or item.get("id") or "").strip()
        if aid:
            index[aid] = item

    manifest = root / "assets" / "manifest.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("asset manifest must be an object")
        available = True
        for item in data.get("assets") or []:
            add(item)
    except (OSError, ValueError, TypeError):
        pass

    project = root / "project.json"
    try:
        data = json.loads(project.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("project.json must be an object")
        if isinstance(data.get("assets"), list):
            available = True
            for item in data["assets"]:
                if isinstance(item, dict):
                    add({"asset_id": item.get("id"), "path": item.get("file"),
                         "kind": item.get("kind")})
    except (OSError, ValueError, TypeError):
        pass
    return index, available


def _iter_asset_refs(value: Any):
    """Yield every asset_ref-shaped dict under a request ``inputs`` object."""
    if isinstance(value, dict):
        if "asset_id" in value:
            yield value
            return
        for child in value.values():
            yield from _iter_asset_refs(child)
    elif isinstance(value, list):
        for child in value:
            yield from _iter_asset_refs(child)


def _is_remote_path(value: str) -> bool:
    return value.lower().startswith(("http://", "https://"))


def _check_input_assets(req: dict, root: Path | None,
                        asset_index: dict[str, dict],
                        asset_index_available: bool) -> tuple[list[str], list[str], list[str]]:
    """Validate declared input assets without guessing creative intent.

    - With a project root, a registered asset must exist and a declared path
      must resolve to a real file.  A required missing asset blocks the
      request; an optional one is a note.
    - Without any verification context, the resolver cannot claim the asset
      exists.  It emits ``asset_ref_unverified:<id>`` instead of silently
      returning satisfied with no warning.
    """
    problems: list[str] = []
    notes: list[str] = []
    warnings: list[str] = []

    for ref in _iter_asset_refs(req.get("inputs") or {}):
        aid = str(ref.get("asset_id") or "").strip()
        required = ref.get("required", True) is not False
        if not aid:
            code = "asset_ref_missing_asset_id"
            if required:
                problems.append(code)
            else:
                notes.append(f"可选资产引用没有 asset_id：{code}")
            continue

        entry = asset_index.get(aid)
        if entry and root and ref.get("path") and entry.get("path"):
            if (Path(root) / ref["path"]).resolve() != (Path(root) / entry["path"]).resolve():
                (problems if required else notes).append(f"asset_path_mismatch:{aid}")
                continue
        if asset_index_available and entry is None:
            exact = next((key for key in sorted(asset_index) if key.casefold() == aid.casefold()), None)
            if exact:
                code = f"asset_ref_case_mismatch:{aid}->{exact}"
                message = (f"资产引用 {aid} 与注册表精确 ID {exact} 仅大小写不同；"
                           f"请把 capability-requests.json / reference-map.json 中的 asset_id 改为 {exact}"
                           f"（不要猜测或改写 manifest；注册表 ID 是权威来源）")
            else:
                code = f"asset_ref_not_found:{aid}"
                message = (f"资产引用 {aid} 未登记；核对 task/reference-map.json 与 "
                           f"task/capability-requests.json 的 asset_id，再运行 assets add P --file 文件 --id {aid}")
            if required:
                problems.append(code)
                notes.append(message)
            else:
                notes.append(f"可选资产引用 {aid} 不在工程资产清单中；不阻断"
                             + (f"（精确 ID 是 {exact}）" if exact else ""))
            continue

        raw_path = str(ref.get("path") or (entry or {}).get("path")
                       or (entry or {}).get("file") or "").strip()
        if not raw_path:
            warning = f"asset_ref_unverified:{aid}"
            warnings.append(warning)
            notes.append(f"{aid} 已登记但没有可核验路径；{warning}")
            continue
        if _is_remote_path(raw_path):
            notes.append(f"{aid} 是远程引用，未做本地文件存在性检查")
            continue
        if root is None:
            warning = f"asset_ref_unverified:{aid}"
            warnings.append(warning)
            notes.append(f"解析时没有工程根目录，无法核验 {aid} 的文件；{warning}")
            continue

        path = Path(raw_path).expanduser()
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            code = f"asset_ref_file_missing:{aid}"
            if required:
                problems.append(code)
                notes.append(f"资产引用 {aid} 的文件不存在：{path}")
            else:
                notes.append(f"可选资产引用 {aid} 的文件不存在：{path}")
    return problems, notes, warnings


def _load_engine_facts(root: Path | str | None) -> tuple[str | None, dict | None]:
    """Read the locked engine and its continuity facts if they exist.

    DICI does not recompute workflow wiring.  It reads the facts already
    produced by ``continuity_capability`` / project creation.  Missing facts
    stay unknown; the resolver must not turn that into an optimistic
    engine-neutral "satisfied".
    """
    if root is None:
        return None, None
    root = Path(root)
    project_path = root / "project.json"
    try:
        project = json.loads(project_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        project = {}
    if not isinstance(project, dict):
        project = {}
    lock = project.get("engine_lock") if isinstance(project.get("engine_lock"), dict) else {}
    engine = str(project.get("engine") or lock.get("engine") or "").lower() or None
    continuity = project.get("continuity_capabilities")
    if continuity is None:
        cfg_path = root / "task" / "build-config.json"
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            cfg = {}
        if isinstance(cfg, dict):
            engine = engine or str(cfg.get("engine") or "").lower() or None
            lock = cfg.get("engine_lock") if isinstance(cfg.get("engine_lock"), dict) else {}
            engine = engine or str(lock.get("engine") or "").lower() or None
    return engine, continuity if isinstance(continuity, dict) else None


def _check_engine_requirements(req: dict, engine: str | None,
                               continuity: dict | None) -> tuple[list[str], list[str], list[str], list[str]]:
    """只在引擎明确声明不可用/不允许时阻断；缺事实按第三方支持默认放行，不要求验证记录。"""
    problems: list[str] = []
    unknowns: list[str] = []
    notes: list[str] = []
    warnings: list[str] = []
    cid = str(req.get("capability_id") or "")
    required = _ENGINE_CAPABILITY_REQUIREMENTS.get(cid, ())
    if not required:
        return problems, unknowns, notes, warnings
    if not engine:
        notes.append("未锁定引擎；相关能力按 Provider 支持默认放行，由实际生成引擎执行时决定")
        return problems, unknowns, notes, warnings

    caps = (continuity or {}).get("capabilities")
    if not isinstance(caps, dict):
        notes.append(f"引擎是 {engine}；未携带连续性事实，按 Provider 支持默认放行")
        return problems, unknowns, notes, warnings
    for name in required:
        cap = caps.get(name)
        if not isinstance(cap, dict):
            notes.append(f"连续性合同未登记 {name}；按 Provider 支持默认放行")
            continue
        if cap.get("available") is False:
            problems.append(f"engine_capability_unavailable:{name}")
            notes.append(f"{engine} 当前工作流不提供 {name}：{cap.get('reason') or '无原因记录'}")
        elif cap.get("allowed") is False:
            problems.append(f"engine_capability_not_allowed:{name}")
            notes.append(f"{engine} 能提供 {name}，但执行合同不允许：{cap.get('reason') or '无原因记录'}")
    return problems, unknowns, notes, warnings


def _authorized(root, req, impl) -> bool:
    """Only an explicit, request-bound user record can clear an approval gate."""
    if root is None:
        return False
    try:
        if __package__:
            from .capability_decision import digest
        else:
            from capability_decision import digest
        doc = json.loads((Path(root) / "task/capability-authorizations.json").read_text(encoding="utf-8-sig"))
        return doc.get("schema") == "capability-authorizations/v1" and any(
            row.get("request_id") == req.get("request_id") and
            row.get("implementation_id") == impl.get("id") and
            row.get("request_sha256") == digest(req) and row.get("approved") is True and
            bool(str(row.get("user_confirmation") or "").strip())
            for row in doc.get("authorizations") or [] if isinstance(row, dict))
    except (OSError, ValueError, TypeError, ImportError):
        return False


def _resolve_one(req: dict, catalog: dict, position: int,
                 root: Path | None = None, asset_index: dict[str, dict] | None = None,
                 asset_index_available: bool = False,
                 asset_warnings: list[str] | None = None,
                 engine: str | None = None, continuity: dict | None = None,
                 engine_warnings: list[str] | None = None) -> dict:
    index = index_catalog(catalog)
    cid = str(req.get("capability_id") or "")
    if cid in index["interfaces"]:
        cid = index["interfaces"][cid]
        req = {**req, "capability_id": cid}
    necessity = str(req.get("necessity") or "preferred")
    if necessity not in NECESSITY:
        raise ValueError(f"request {position}: invalid necessity {necessity!r}")
    request_id = str(req.get("request_id") or f"req-{position:02d}")
    notes: list[str] = []
    produced = list(req.get("outputs") or [])

    if cid not in index["capabilities"]:
        return {
            "request_id": request_id, "capability_id": cid, "necessity": necessity,
            "outcome": "unknown", "selected": None, "alternatives": [],
            "missing": ["capability_not_in_catalog"], "produced": produced,
            "notes": [f"能力目录没有登记 {cid}，不能推断其可用性"],
        }

    asset_problems, asset_notes, warnings = _check_input_assets(
        req, root, asset_index or {}, asset_index_available)
    engine_problems, engine_unknowns, engine_notes, engine_warns = _check_engine_requirements(
        req, engine, continuity)
    notes.extend(asset_notes)
    notes.extend(engine_notes)
    if asset_warnings is not None:
        asset_warnings.extend(warnings)
    if engine_warnings is not None:
        engine_warnings.extend(engine_warns)
    if asset_problems or engine_problems:
        missing = asset_problems + engine_problems
        return {
            "request_id": request_id, "capability_id": cid, "necessity": necessity,
            "outcome": "blocked", "selected": None, "alternatives": [],
            "missing": missing, "produced": produced,
            "notes": notes + ["硬输入或引擎能力未通过校验；不得当成能力已满足"],
        }
    if engine_unknowns:
        return {
            "request_id": request_id, "capability_id": cid, "necessity": necessity,
            "outcome": "unknown", "selected": None, "alternatives": [],
            "missing": engine_unknowns, "produced": produced,
            "notes": notes + ["引擎能力证据不足；不得当成能力已满足"],
        }

    all_items = index["implementations"].get(cid, [])
    requirements = req.get("requirements", {})
    if not isinstance(requirements, dict):
        raise ValueError(f"request {position}: requirements must be an object")
    pin = requirements.get("implementation_id")
    if pin is not None:
        all_items = [i for i in all_items if i["id"] == pin]
        if not all_items:
            return {"request_id": request_id, "capability_id": cid, "necessity": necessity,
                    "outcome": "blocked", "selected": None, "alternatives": [],
                    "missing": ["implementation_not_registered_for_capability"], "produced": produced,
                    "notes": [f"{pin} 不属于 {cid}，请核对 requirements.implementation_id"]}
    items = (all_items if not engine
             else [i for i in all_items if not i.get("engines") or engine in i["engines"]])
    if all_items and not items:
        return {"request_id": request_id, "capability_id": cid, "necessity": necessity,
                "outcome": "blocked", "selected": None,
                "alternatives": [], "missing": ["implementation_engine_incompatible"],
                "produced": produced, "notes": notes}
    chosen, rest = _pick_usable(items)
    if chosen:
        status = chosen.get("status") or {}
        outcome = "needs_confirmation" if chosen.get("approval_required") and not _authorized(root, req, chosen) else "satisfied"
        if status.get("technical") in {"derived", "limited"}:
            notes.append(f"{chosen.get('id')} 技术程度为 {status.get('technical')}；按该实现的限制执行，不得夸大")
        return {
            "request_id": request_id, "capability_id": cid, "necessity": necessity,
            "outcome": outcome, "selected": _selected(chosen),
            "alternatives": [str(x.get("id")) for x in rest],
            "missing": [], "produced": produced,
            "notes": notes + ([str(chosen.get("notes"))] if chosen.get("notes") else []),
        }

    fallback = index["capabilities"][cid].get("fallback_capability")
    allow_soft = bool((req.get("fallback") or {}).get("allow_soft_reference"))
    if pin is None and fallback and allow_soft and fallback in index["capabilities"]:
        fb_chosen, fb_rest = _pick_usable([i for i in index["implementations"].get(fallback, [])
                                            if not i.get("engines") or engine in i["engines"]])
        if fb_chosen:
            return {
                "request_id": request_id, "capability_id": cid, "necessity": necessity,
                "outcome": ("needs_confirmation" if fb_chosen.get("approval_required") and not _authorized(root, req, fb_chosen) else "degraded"), "selected": _selected(fb_chosen),
                "alternatives": [str(x.get("id")) for x in fb_rest],
                "missing": [], "produced": produced,
                "notes": [f"没有 ready 的 {cid}；导演允许软参考，降级使用 {fallback}。不得对用户声称已锁定硬要求。"],
            }

    derivable = [x for x in items if (x.get("status") or {}).get("executable") == "needs_derivation"]
    unconfirmed = [x for x in items if (x.get("status") or {}).get("policy") == "unconfirmed"]
    denied = [x for x in items if (x.get("status") or {}).get("policy") == "denied"]
    if unconfirmed and not derivable:
        return {
            "request_id": request_id, "capability_id": cid, "necessity": necessity,
            "outcome": "needs_confirmation", "selected": None,
            "alternatives": [str(x.get("id")) for x in items],
            "missing": [], "produced": produced,
            "notes": ["实现存在，但执行政策尚未确认；不得当成允许"],
        }
    missing = ["no_ready_implementation"]
    if derivable:
        missing = ["needs_derivation"]
        notes.append("存在派生路径，但当前不是 ready；硬要求不能被未派生的实现满足")
    if denied:
        missing = ["policy_denied"]
        notes.append("实现被政策禁止，即使技术上可行也不得采用")
    return {
        "request_id": request_id, "capability_id": cid, "necessity": necessity,
        "outcome": "blocked", "selected": None,
        "alternatives": [str(x.get("id")) for x in items],
        "missing": missing, "produced": produced, "notes": notes,
    }


def resolve(requests_doc: dict, catalog: dict, *,
            root: Path | str | None = None,
            asset_index: dict[str, dict] | None = None,
            engine: str | None = None,
            continuity: dict | None = None) -> dict:
    warnings = validate_catalog(catalog, strict_paths=False)
    root_path = Path(root) if root is not None else None
    index = dict(asset_index or {})
    index_available = bool(asset_index)
    if root_path is not None:
        loaded, loaded_available = _load_asset_index(root_path)
        index_available = index_available or loaded_available
        for aid, entry in loaded.items():
            index.setdefault(aid, entry)
        if engine is None or continuity is None:
            root_engine, root_continuity = _load_engine_facts(root_path)
            engine = engine or root_engine
            continuity = continuity if continuity is not None else root_continuity
    if engine is not None:
        engine = str(engine).lower()
        if engine not in ENGINE_VALUES:
            warnings.append(f"unknown_engine:{engine}")
    asset_warnings: list[str] = []
    engine_warnings: list[str] = []
    results = [_resolve_one(req, catalog, i + 1, root=root_path,
                            asset_index=index, asset_index_available=index_available,
                            asset_warnings=asset_warnings,
                            engine=engine, continuity=continuity,
                            engine_warnings=engine_warnings)
               for i, req in enumerate(requests_doc["requests"])]
    summary = {key: 0 for key in ("satisfied", "degraded", "blocked", "unknown", "needs_confirmation")}
    for item in results:
        summary[item["outcome"]] = summary.get(item["outcome"], 0) + 1
    summary["hard_blocked"] = any(
        item["necessity"] == "hard" and item["outcome"] != "satisfied"
        for item in results
    )
    warnings = warnings + list(dict.fromkeys(asset_warnings + engine_warnings))
    return {
        "schema": "capability-resolution/v1",
        "catalog_version": str(catalog.get("version")),
        "engine": engine,
        "project_id": requests_doc.get("project_id"),
        "job_id": requests_doc.get("job_id"),
        "requests": results,
        "summary": summary,
        "warnings": warnings,
    }


def write_json(path: Path | str, document: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def audit(catalog: dict, root: Path | str = ROOT) -> dict:
    """Inventory what is registered vs what exists on disk. Never edits anything."""
    root = Path(root)
    index = index_catalog(catalog)
    disk_skills = sorted(p.parent.name for p in (root / "skills").glob("*/SKILL.md"))
    disk_tools = sorted(str(p.relative_to(root)).replace("\\", "/")
                        for p in (root / "tools").rglob("*.py"))
    registered_tools: set[str] = set()
    for impl in catalog.get("implementations") or []:
        path = str(impl.get("path") or "")
        if path.startswith("tools/") and path.endswith(".py"):
            registered_tools.add(path)
    for skill in catalog.get("skills") or []:
        for dep in skill.get("script_dependencies") or []:
            if str(dep).startswith("tools/") and str(dep).endswith(".py"):
                registered_tools.add(str(dep))
    registered_skills = set(index["skills"])
    multi = {cid: len(items) for cid, items in index["implementations"].items() if len(items) > 1}
    return {
        "schema": "capability-audit/v1",
        "catalog_version": str(catalog.get("version")),
        "counts": {
            "capabilities": len(index["capabilities"]),
            "implementations": len(catalog.get("implementations") or []),
            "skills_registered": len(registered_skills),
            "skills_on_disk": len(disk_skills),
            "tools_registered": len(registered_tools),
            "tools_on_disk": len(disk_tools),
        },
        "unregistered_skills": sorted(set(disk_skills) - registered_skills),
        "missing_skill_paths": sorted(
            sid for sid, skill in index["skills"].items()
            if skill.get("path") and not (root / skill["path"]).exists()
        ),
        "unregistered_tools": sorted(set(disk_tools) - registered_tools),
        "multi_implementation_capabilities": dict(sorted(multi.items())),
        "non_script_capabilities": sorted(
            cid for cid in index["capabilities"]
            if not any((impl.get("kind") in {"script", "engine"})
                       for impl in index["implementations"].get(cid, []))
        ),
    }


def _cmd_check(args) -> int:
    catalog = load_catalog(args.catalog)
    warnings = validate_catalog(catalog, strict_paths=True)
    problems: list[str] = []
    try:
        _validate_with_schema(catalog, CATALOG_SCHEMA)
    except Exception as exc:  # noqa: BLE001
        problems.append(f"catalog schema invalid: {exc}")
    if args.request:
        try:
            doc = load_requests(args.request)
            _validate_with_schema(doc, REQUEST_SCHEMA)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"request invalid: {exc}")
    if args.strict and warnings:
        problems.extend(warnings)
    for warning in warnings:
        print(f"WARN {warning}")
    for problem in problems:
        print(f"ERROR {problem}", file=sys.stderr)
    if problems:
        return 1
    print(f"capability catalog: {len(index_catalog(catalog)['capabilities'])} capabilities, "
          f"{len(catalog.get('implementations') or [])} implementations, "
          f"{len(catalog.get('skills') or [])} skills")
    return 0


def _artifact_neighbors(index, selected):
    """One hop by exact artifact IDs. These links suggest reading, never add requirements."""
    by_role = {"consumes": {}, "produces": {}}
    for cid, cap in index["capabilities"].items():
        for item in (cap, *index["implementations"][cid]):
            for role, artifacts in by_role.items():
                for key in item.get(role) or ():
                    artifacts.setdefault(key, set()).add(cid)
    return {cid: {role: {key: sorted(others - {cid})
                         for key, users in by_role[role].items() if cid in users
                         and (others := by_role[opposite].get(key, set())) - {cid}}
                  for role, opposite in (("consumes", "produces"), ("produces", "consumes"))}
            for cid in selected}


def _cmd_list(args) -> int:
    catalog = load_catalog(args.catalog)
    index = index_catalog(catalog)
    ids = getattr(args, "ids", None)
    category_id = getattr(args, "category", None)
    domain_name = getattr(args, "domain", None)
    if domain_name:
        hit = next(((dn, probs, cids) for dn, probs, cids in DOMAIN_NAVIGATION if dn == domain_name), None)
        if hit is None:
            print("Unknown domain; choose from: " + " / ".join(dn for dn, _, _ in DOMAIN_NAVIGATION),
                  file=sys.stderr)
            return 2
        dn, probs, cids = hit
        caps = index["capabilities"]
        selected = []
        for cid in cids:
            cid = index["interfaces"].get(cid, cid)
            if cid in caps and cid not in selected:
                selected.append(cid)
        results = [{"id": cid, "summary": caps[cid].get("summary") or caps[cid].get("label") or "",
                    "owner_skills": list(caps[cid].get("owner_skills") or [])} for cid in selected]
        print(json.dumps({"view": "domain_capability_candidates", "domain": dn,
                          "problems": list(probs), "results": results,
                          "note": "候选能力概览，不是需求清单；用 h3av capability list --id <能力ID> 查实现、适用条件与技术细节。"},
                         ensure_ascii=False, indent=2))
        return 0
    if ids or category_id:
        caps = index["capabilities"]
        if ids:
            selected = list(dict.fromkeys(index["interfaces"].get(cid, cid) for cid in ids))
            unknown = [cid for cid in selected if cid not in caps]
            if unknown:
                # Tela Provider 能力单元（templates/tela/profiles.json）不是 DICI 目录条目：
                # `capability list --id video.latent_extend` 等必须能查到真实接线状态。
                profiles_path = Path(__file__).resolve().parents[1] / "templates" / "tela" / "profiles.json"
                units = {}
                if profiles_path.is_file():
                    data = json.loads(profiles_path.read_text(encoding="utf-8"))
                    units = ((data.get("capability_units") or {}).get("units") or {})
                tela_rows = []
                missing = []
                for cid in unknown:
                    unit = units.get(cid)
                    if not isinstance(unit, dict):
                        missing.append(cid)
                        continue
                    tela_rows.append({
                        "provider": "tela",
                        "capability": {
                            "id": cid,
                            "category": "provider.tela.capability_units",
                            "label": unit.get("task_mode") or cid,
                            "summary": unit.get("note") or "",
                            "status": unit.get("status"),
                            "upstream": unit.get("upstream") or {},
                            "workflow": unit.get("workflow"),
                            "consumed_by": unit.get("consumed_by") or [],
                        },
                        "implementations": [unit],
                    })
                if missing:
                    print("Unknown capability IDs: " + ", ".join(missing), file=sys.stderr)
                    return 2
                print(json.dumps({
                    "view": "provider_capability_lookup",
                    "catalog_version": catalog.get("version"),
                    "results": tela_rows,
                    "limits": "Provider capability metadata only; SUPPORTED means official upstream support + complete Skill wiring. "
                              "Runtime executability is checked by tela_env resolve / doctor, not by this listing.",
                }, ensure_ascii=False, indent=2))
                return 0
        else:
            selected = [cid for cid, cap in caps.items() if cap["category"] == category_id]
            if not selected:
                print("Unknown category: " + category_id, file=sys.stderr)
                return 2
        rows = []
        neighbors = _artifact_neighbors(index, selected) if ids else {}
        for cid in selected:
            cap = caps[cid]
            impls = index["implementations"][cid]
            dependencies = list(dict.fromkeys(index["interfaces"].get(dep, dep) for impl in impls
                                for dep in (impl.get("requires_capabilities") or [])))
            rows.append({"capability": cap, "implementations": impls,
                         **({"related_by_artifact": neighbors[cid]} if ids else {}),
                         "owner_skills": [index["skills"][sid] for sid in cap.get("owner_skills", [])
                                          if sid in index["skills"]],
                         "dependency_capabilities": [caps[dep] for dep in dependencies if dep in caps]})
        print(json.dumps({"view": "catalog_lookup", "catalog_version": catalog.get("version"),
                          "results": rows,
                          "limits": "Registered capability metadata only; not project compatibility, "
                                    "runtime availability, authorization or a selected joint implementation."},
                         ensure_ascii=False, indent=2))
        return 0
    if args.json:
        category_labels = {c.get("id"): c.get("label") for c in (catalog.get("categories") or [])
                           if isinstance(c, dict)}
        caps = index["capabilities"]
        capabilities = []
        for cid, cap in caps.items():
            impls = index["implementations"].get(cid) or []
            capabilities.append({
                "id": cid,
                "label": cap.get("label") or cid,
                "summary": cap.get("summary") or "",
                "category": cap.get("category"),
                "category_label": category_labels.get(cap.get("category")),
                "default_necessity": cap.get("default_necessity"),
                "owner_skills": list(cap.get("owner_skills") or []),
                "implementation_count": len(impls),
                "providers": sorted({str(i.get("provider")) for i in impls if i.get("provider")}),
            })
        payload = dict(catalog)
        payload.update({
            "view": "catalog_overview",
            "capability_count": len(capabilities),
            "implementation_count": len(catalog.get("implementations") or []),
            "capabilities": capabilities,
            "usage": f"顶层 capabilities 是可直接遍历的扁平能力列表（{len(capabilities)} 项）；按需用 capability list --domain <板块> 或 --id <能力ID> 查候选与实现细节。",
        })
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    print("产品支持能力（能力目录登记内容；不代表本机已安装或可执行——本机状态用 "
          "python scripts/h3av.py doctor / doctor --capability <分组>）")
    for category in catalog.get("categories") or []:
        print(f"\n[{category.get('id')}] {category.get('label')}")
        for cap in category.get("capabilities") or []:
            impls = index["implementations"].get(cap.get("id"), [])
            print(f"  {cap.get('id'):42s} {cap.get('label')}  (登记实现 {len(impls)})")
    return 0


def _cmd_resolve(args) -> int:
    catalog = load_catalog(args.catalog)
    requests_doc = load_requests(args.request)
    if args.strict:
        _validate_with_schema(requests_doc, REQUEST_SCHEMA)
    root = Path(args.project).expanduser().resolve() if args.project else None
    if root is None:
        request_path = Path(args.request).resolve()
        if request_path.parent.name == "task":
            root = request_path.parent.parent
    if root is not None and (root / "task/build-config.json").is_file():
        import capability_decision as cd
        if cd.read(root / "task/build-config.json").get("mode") in cd.VIDEO_MODES:
            result = cd.resolve_project(root, requests_doc, catalog)
        else:
            result = resolve(requests_doc, catalog, root=root)
    else:
        result = resolve(requests_doc, catalog, root=root)
    if args.out:
        write_json(args.out, result)
        print(f"wrote {args.out}")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.strict and result["summary"].get("hard_blocked"):
        return 1
    return 0


def _cmd_audit(args) -> int:
    catalog = load_catalog(args.catalog)
    report = audit(catalog, args.root or ROOT)
    if args.out:
        write_json(args.out, report)
    if args.json or args.out:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    counts = report["counts"]
    print(f"capabilities={counts['capabilities']} implementations={counts['implementations']} "
          f"skills={counts['skills_registered']}/{counts['skills_on_disk']} "
          f"tools={counts['tools_registered']}/{counts['tools_on_disk']}")
    for key in ("unregistered_skills", "missing_skill_paths", "multi_implementation_capabilities"):
        value = report[key]
        if value:
            print(f"{key}: {value}")
    return 0


def decision_context_view(result, args):
    """Read-only presentation of the same full discovery/resolution facts.

    No new decision state, candidate selection, or verification semantics.
    """
    root = Path(args.project).resolve()
    prefix = f'"{sys.executable}" "{ROOT / "scripts/h3av.py"}" capability --catalog "{Path(args.catalog).resolve()}" context --project "{root}"'
    if args.platform_report:
        prefix += f' --platform-report "{Path(args.platform_report).resolve()}"'
    jid = result.get("job_id")
    if jid is not None:
        prefix += f' --job "{jid}"'
    section = args.section
    base = {k: result[k] for k in ("view", "engine", "mode", "discovery_sha256", "required_axes", "platform_evidence") if k in result}
    if jid is None:
        if section:
            raise ValueError("--section requires --job")
        head = {**base, "job_ids": [row["job_id"] for row in result["jobs"]],
                "job_query": prefix + ' --job "<JOB>"',
                "blocker_count": len(result["project_blockers"]),
                "blocked_request_count": result.get("blocked_request_count", 0),
                "root_cause_count": len(result.get("root_causes") or []),
                "next": result["next"]}
    else:
        job = result["job"]
        review = job["strategy_review"]
        head = {**base, "job_id": jid, "expected": job["expected"],
                "picture_budget": job.get("picture_budget"),
                "render_advice": {k: v for k, v in (job.get("render_advice") or {}).items()
                                  if k != "prompt_windows"},
                "required_comparisons": review["required_comparisons"],
                "section_queries": {name: prefix + " --section " + name for name in
                                    ("model", "sampling", "conditions", "requests")},
                "next": result["next"]}
        if section:
            selected = {
                "model": {"models": review["models"], "other_models": review["other_models"],
                          "model_binding_errors": job["model_binding_errors"],
                          "selected_model": job.get("observed_model"), "declared_profile": job.get("model")},
                "sampling": {"sampling": review["sampling"], "shared_controls": review["shared_controls"],
                             "effective_parameters": job["effective_parameters"]},
                "conditions": {k: job.get(k) for k in ("workflow", "route_mode", "execution_conditions",
                              "picture_budget", "picture_assets", "picture_order", "picture_roles",
                              "continuity_review", "lora_review", "audio_file", "ref_files",
                              "render_strategy", "window_plan_request", "runtime_requirements")},
                "requests": {k: result[k] for k in ("requests", "resolution", "request_scopes",
                             "project_blockers", "resolution_warnings")},
            }[section]
            result = {**base, "job_id": jid, "section": section,
                      "questions": review["questions"], "knowledge": review["knowledge"],
                      "limits": review["limits"], "platform_snapshot": result["platform_snapshot"],
                      "host": result.get("host"), "render_advice": job.get("render_advice"),
                      **selected}
    return head, result


def _emit_decision_context(head, result):
    # First member is complete even if a tool cuts the following large body.
    # Keep legacy top-level keys for full queries.
    front = json.dumps(head, ensure_ascii=False)
    body = json.dumps(result, ensure_ascii=False, indent=2)
    print('{\n  "agent_head": ' + front + ',\n' + body[2:])


def _render_adviser(inventory, report=None):
    import capability_decision as cd
    import tela_window_plan as tw
    if inventory["engine"] == "tela":
        policy = cd.read(ROOT / "templates/tela/profiles.json")["vram_guidance"]["single_pass_policy"]
        host = tw.probe() if inventory["transport"] == "cli" else {"gpu": None, "source": "server"}
    else:
        host = {"devices": (report or {}).get("platform", {}).get("devices"),
                "media": {k: bool(shutil.which(k)) for k in ("ffmpeg", "ffprobe")},
                "source": "ComfyUI platform report" if report else "unknown"}

    def render(job):
        if inventory["engine"] == "comfyui":
            binding = job["execution_conditions"]["addguide_job_binding"]
            if job["seconds"] > 15:
                action = ("split_at_authored_cuts" if job["render_input"].get("shots", 1) > 1
                          else "plan_same_shot_chain")
                return {"action": action, "max_job_seconds": 15, "binding": binding}
            if (job["render_input"].get("addguide") or job.get("render_strategy") == "addguide_chain") and not binding.get("available"):
                return {"action": "repair_addguide", "binding": binding}
            return {"strategy": "addguide_chain" if binding.get("available") else "single_pass",
                    "binding": binding, "max_job_seconds": 15,
                    "action": "review_binding"}
        scene = {**job, **job["render_input"], "window_plan": job.get("window_plan_request")}
        if inventory["has_source_video"]:
            scene["video_ref"] = True
        try:
            rec = tw.advise(host, inventory["render_output"], scene, job["runtime_requirements"],
                            inventory["transport"], inventory["engine_version"], policy)
            rec.pop("history_key", None)
            return rec
        except (ValueError, TypeError, KeyError) as exc:
            return {"action": "repair_plan", "error": str(exc)}

    def advice(job):
        review = job.get("strategy_review") or {}
        route = review.get("director_route")
        rec = render(job)
        if route:
            rec["director"] = route
            rec["compare_continuity"] = review["required_comparisons"].get("continuity", [])
            if inventory["engine"] == "comfyui" and route["action"] == "verify_addguide_chain" and (
                    rec.get("strategy") == "single_pass"):
                rec.update(action="compare_addguide_with_anchor", candidate="addguide_chain")
        return rec

    return host, advice


def _cmd_render_plan(args):
    """Freeze only missing draft defaults, before prompt writing and DICI approval."""
    import capability_decision as cd
    import tempfile
    try:
        root = Path(args.project).resolve()
        path = root / "task/build-config.json"
        original = path.read_bytes()
        cfg = json.loads(original.decode("utf-8-sig"))
        inventory = cd.discover(root, load_catalog(args.catalog))
        host, advise = _render_adviser(inventory)
        plans = {}
        changed = []
        for jid, job in inventory["jobs"].items():
            if args.job and args.job != jid:
                continue
            rec = plans[jid] = advise(job)
            if (not args.write or inventory["engine"] != "tela" or job.get("render_strategy")
                    or job.get("window_plan_request") or rec["action"] != "review_before_build"
                    or rec.get("director", {}).get("action") in ("compare_one_job_with_anchored_jobs", "respect_cut")
                    or job.get("model_binding_errors") or job["render_input"].get("shots", 1) > 1):
                continue
            target = cfg["scenes"].setdefault("overrides", {}).setdefault(jid, {})
            if not {"render_strategy", "window_plan"}.intersection(target):
                target.update(rec["scene_override"])
                changed.append(jid)
        if not plans:
            raise ValueError("no matching Job")
        if changed:
            import engine_lock
            lock = cfg.get("engine_lock") or {}
            if not engine_lock.can_run(lock)[0] or lock.get("engine") != inventory["engine"]:
                raise ValueError("confirm the project engine before saving defaults")
            if (root / cd.RECEIPT).exists() or (root / cd.DECISIONS).exists():
                raise ValueError("existing decision or receipt: keep reviewed settings, use read-only recommendations")
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
                tmp = Path(out.name)
                out.write((json.dumps(cfg, ensure_ascii=False, indent=2) + "\n").encode())
            try:
                if path.read_bytes() != original:
                    raise ValueError("draft changed during planning")
                tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
        print(json.dumps({"host": host, "output_contract": inventory.get("output_contract"), "jobs": plans, "updated": changed,
                          "next": "author window blocks, then discover, resolve and review"}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        return 1


def _cmd_context(args) -> int:
    """Resolve the entire project, then present either its Job index or one Job."""
    import capability_decision as cd
    from reading_receipt import locked_platform
    try:
        root = Path(args.project).resolve()
        catalog = load_catalog(args.catalog)
        inventory = cd.discover(root, catalog)
        jobs = inventory["jobs"]
        jid = args.job
        if jid is not None and jid not in jobs:
            raise ValueError(f"unknown Job {jid}; choose one of {', '.join(jobs)}")
        lock = locked_platform(root)
        digest = cd.digest(inventory)
        report = None
        if args.platform_report:
            report = cd.read(Path(args.platform_report))
            if (report["schema"] != "capability-platform-report/v1"
                    or report["discovery_sha256"] != digest
                    or report["engine"] != inventory["engine"] or lock["engine"] != report["engine"]
                    or set(report["jobs"]) != set(jobs)):
                raise ValueError("stale platform report or unconfirmed engine")
            for key, job in jobs.items():
                platform = report["jobs"][key]
                if (platform["workflow"] != job["workflow"]
                        or platform["requirements"] != job["runtime_requirements"]):
                    raise ValueError(f"{key}: stale platform requirements")
        doc = load_requests(root / cd.REQUEST)
        resolved = cd.resolve_project(root, doc, catalog, inventory)
        if getattr(args, "decision_template", False):
            if jid or args.section:
                raise ValueError("--decision-template covers all Jobs; omit --job and --section")
            print(json.dumps(cd.decision_template(inventory), ensure_ascii=False, indent=2))
            return 0
        scopes = {req["request_id"]: list(cd.targets(req, doc, jobs)) for req in doc["requests"]}
        diagnosis = resolved.get("diagnosis") or []
        blocked = [{"request_id": row["request_id"], "capability_id": row["capability_id"],
                    "necessity": row["necessity"], "outcome": row["outcome"],
                    "jobs": scopes[row["request_id"]], "missing": row["missing"]}
                   for row in resolved["requests"]
                   if (row["necessity"] == "hard" and row["outcome"] != "satisfied")
                   or row["outcome"] == "needs_confirmation"]
        blocking_roots = [
            {"code": row["code"], "capability_id": row["capability_id"],
             "state": "ROOT_BLOCKED",
             "affected_count": len(row.get("affected_request_ids") or []),
             "affected_jobs": sorted({j for rid in (row.get("affected_request_ids") or [])
                                      for j in (scopes.get(rid) or [])}),
             "root_request_ids": row.get("root_request_ids") or [],
             "dependent_request_ids": row.get("dependent_request_ids") or [],
             "repair_target": row.get("repair_target"), "action": row.get("action")}
            for row in diagnosis
        ] if diagnosis else blocked
        result = {k: inventory[k] for k in ("engine", "mode", "required_axes", "verification",
                  "sigma_declaration", "authorization_sha256", "lora_decision_sha256")}
        result.update(engine_lock=lock, discovery_sha256=digest, project_summary=resolved["summary"],
                      root_causes=diagnosis,
                      project_blockers=blocking_roots,
                      blocked_request_count=len(blocked),
                      resolution_warnings=resolved["warnings"],
                      platform_evidence="supplied_snapshot_not_live" if report else "unknown",
                      limits=["A projection is not authorization, a live probe or an artistic decision.",
                              "Resolution includes all Jobs and cross-Job dependencies.",
                              "Changing the route, graph, request or parameters requires fresh discovery and resolution."])
        result["host"], advice = _render_adviser(inventory, report)
        def platform_for(key):
            return report["jobs"][key] if report else {"selected": {"state": "unknown"}}
        if jid is None:
            result.update(view="project_index", jobs=[
                {"job_id": key, "seconds": job["seconds"], "route_mode": job["route_mode"],
                 "render_advice": advice(job),
                 "expected": job["expected"], "has_audio": bool(job.get("audio_file")),
                 "reference_count": len(job.get("ref_files") or []),
                 "request_ids": [req_id for req_id, ids in scopes.items() if key in ids],
                 "required_comparisons": job["strategy_review"]["required_comparisons"],
                 "model_binding_errors": job.get("model_binding_errors", []),
                 "execution_conditions": {key: {"available": fact.get("available"), "reason": fact.get("reason")}
                                          for key, fact in (job.get("execution_conditions") or {}).items()},
                 "lora_review": {key: (job.get("lora_review") or {}).get(key)
                                 for key in ("state", "decision_status", "authorization_errors")},
                 "platform": platform_for(key)["selected"]}
                for key, job in jobs.items()],
                next="Inspect every actual Job using capability context --project PROJECT --job JOB; "
                     "use the same discovery hash across the batch. Record all eight axes and run decisions-check.")
        else:
            job = jobs[jid]
            review = job["strategy_review"]
            required = set(review["required_comparisons"]["model"]) | {job["expected"]["model"]}
            platform = platform_for(jid)
            candidates = platform.get("model_candidate_review", {})
            models = [{**row, "platform": candidates.get(row["id"], {"state": "unknown"})}
                      for row in review["models"] if row["id"] in required]
            # Keep excluded/other-route profiles visible without dumping their entire parameters.
            other_models = [{"id": row["id"], "state": row["state"], "mode": row.get("mode"),
                             "rejections": row.get("rejections", []),
                             "platform": candidates.get(row["id"], {"state": "unknown"})}
                            for row in review["models"] if row["id"] not in required]
            scoped = {req["request_id"]: req for req in doc["requests"] if jid in scopes[req["request_id"]]}
            result.update(view="job", job_id=jid,
                          job={**job, "render_advice": advice(job), "strategy_review": {**review, "models": models,
                                                         "other_models": other_models}},
                          platform_snapshot=platform["selected"], requests=list(scoped.values()),
                          resolution=[row for row in resolved["requests"] if row["request_id"] in scoped],
                          request_scopes={key: scopes[key] for key in scoped},
                          next="Compare all required IDs and assess other routes if the design requires a change; "
                               "inspect the full discovery for any omitted profile details. "
                               "Do not copy expected values before making the actual decision.")
        head, result = decision_context_view(result, args)
        _emit_decision_context(head, result)
        return 0
    except Exception as exc:
        print(json.dumps({"error": str(exc),
                          "next": "Confirm the authoritative Job plan, draft task/build-config.json and "
                                  "task/capability-requests.json; use the existing discovery and resolver. "
                                  "Do not fabricate inputs or change the engine to satisfy a query."}, ensure_ascii=False))
        return 1


def sync(root, *, catalog=None, generate_config=False, decisions_from=None):
    """Refresh machine facts only. Never transfer a decision to a changed discovery."""
    import capability_decision as cd
    import gen_build_config as gen
    import jsonschema
    root = Path(root).resolve()
    result = {"status": "BLOCKED", "updated": []}
    try:
        catalog = load_catalog(catalog or ROOT / "core/abstraction/capability-catalog.json")
        old_inventory = None
        if (root / cd.DISCOVERY).is_file():
            try:
                old_inventory = cd.read(root / cd.DISCOVERY)
            except (OSError, ValueError):
                old_inventory = None
        for attempt in range(2):
            inventory = cd.discover(root, catalog)
            if old_inventory is not None:
                old_jobs = old_inventory.get("jobs") or {}
                new_jobs = inventory.get("jobs") or {}
                changed = sorted(jid for jid in set(old_jobs) | set(new_jobs)
                                 if old_jobs.get(jid) != new_jobs.get(jid))
                result["changed_jobs"] = changed
                result["unchanged_jobs"] = sorted(set(new_jobs) - set(changed))
                result["non_job_changes"] = sorted(
                    key for key in set(old_inventory) | set(inventory)
                    if key != "jobs" and old_inventory.get(key) != inventory.get(key))
            doc = load_requests(root / cd.REQUEST)
            jsonschema.validate(doc, cd.read(REQUEST_SCHEMA))
            resolution = cd.resolve_project(root, doc, catalog, inventory)
            for rel, data in ((cd.DISCOVERY, inventory), (cd.RESOLUTION, resolution)):
                if not (root / rel).exists() or cd.read(root / rel) != data:
                    import runtime_paths
                    runtime_paths.atomic_write_if_changed(root / rel, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
                    result["updated"].append(str(rel))
            if not attempt and decisions_from is not None:
                # Never migrate old choices to a new snapshot. The author edits the generated
                # context template with its original digest intact, then submits it once.
                decisions = cd.read(Path(decisions_from))
                issues = cd.review_errors(inventory, decisions, doc, resolution)
                if issues or resolution["summary"].get("hard_blocked"):
                    result.update(issues=issues, root_causes=resolution.get("diagnosis") or [],
                                  next="重新获取 --decision-template 并核对变更目标，不改旧摘要")
                    break
                import runtime_paths
                if not (root / cd.DECISIONS).is_file() or cd.read(root / cd.DECISIONS) != decisions:
                    runtime_paths.atomic_write_if_changed(root / cd.DECISIONS,
                        json.dumps(decisions, ensure_ascii=False, indent=2) + "\n")
                    result["updated"].append(cd.DECISIONS)
            result.update(discovery_sha256=cd.digest(inventory), summary=resolution["summary"],
                          root_causes=resolution.get("diagnosis") or [])
            result["issues"] = cd.verify(root)
            if result["issues"] or resolution["summary"].get("hard_blocked"):
                if result.get("changed_jobs") is not None:
                    result["next"] = (
                        "核对请求与变更后候选；只对 changed_jobs / non_job_changes 重新做实际决策，"
                        "未变 Job 保留原决策，更新审计摘要后跑 decisions-check；不得只替换摘要")
                else:
                    result["next"] = "核对请求与变更后候选，重新确认受影响的决策，不可只替换摘要"
                break
            if attempt or not generate_config:
                result["status"] = "PASS"
                break
            gen.generate(root, write=True)
            result["updated"].append("task/build-config.json")
    except Exception as exc:
        result["issues"] = [str(exc)]
    return result


def _cmd_sync(args):
    result = sync(args.project, catalog=args.catalog, generate_config=args.generate_config,
                  decisions_from=getattr(args, "decisions_from", None))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["status"] != "PASS")


def _cmd_discover(args) -> int:
    import capability_decision as cd
    root = Path(args.project).resolve()
    try:
        inventory = cd.discover(root, load_catalog(args.catalog))
        out = Path(args.out) if args.out else root / cd.DISCOVERY
        write_json(out, inventory)
        print(json.dumps({"path": str(out), "discovery_sha256": cd.digest(inventory),
                          "jobs": list(inventory["jobs"])}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(f"BLOCKED capability discovery: {exc}")
        return 1


def _cmd_compile_plan(args):
    """Compile Shot → Generation Unit → Job execution candidates from real capability facts."""
    import generation_strategy as gs
    try:
        root = Path(args.project).expanduser().resolve()
        result = gs.compile_project(root, job_id=args.job, fps=args.fps)
        if args.out:
            out = Path(args.out).expanduser().resolve()
            write_json(out, result)
            print(json.dumps({"path": str(out), "schema": result.get("schema"),
                              "jobs": list(result.get("jobs") or {}),
                              "unsupported": len(result.get("unsupported") or []),
                              "summary": result.get("summary")},
                             ensure_ascii=False, indent=2))
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(f"BLOCKED generation compilation: {exc}")
        return 1


def _cmd_platform(args) -> int:
    import capability_decision as cd
    import platform_readiness as pr
    try:
        root = Path(args.project).expanduser().resolve()
        inventory = cd.discover(root, load_catalog(args.catalog))
        report = pr.inspect_project(root, inventory, base_url=args.base_url)
        report["discovery_sha256"] = cd.digest(inventory)
        if args.out:
            write_json(args.out, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        states = {job["selected"]["state"] for job in report["jobs"].values()}
        return 1 if "blocked" in states else 3 if "unknown" in states else 0
    except Exception as exc:
        print(json.dumps({"state": "unknown", "error": str(exc)}, ensure_ascii=False))
        return 3


def _cmd_decisions_check(args) -> int:
    import capability_decision as cd
    issues = cd.verify(Path(args.project))
    print(json.dumps({"status": "BLOCKED" if issues else "PASS", "issues": issues}, ensure_ascii=False, indent=2))
    return 1 if issues else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DICI capability catalog and resolver")
    parser.add_argument("--catalog", default=str(CATALOG_PATH))
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="validate catalog and optional request")
    check.add_argument("--request")
    check.add_argument("--strict", action="store_true")
    check.set_defaults(func=_cmd_check)

    listing = sub.add_parser("list", help="list capabilities and readiness")
    listing.add_argument("--json", action="store_true")
    selection = listing.add_mutually_exclusive_group()
    selection.add_argument("--id", dest="ids", action="append", help="Exact registered capability ID; repeat to inspect multiple IDs")
    selection.add_argument("--category", help="Registered category ID; return its detailed capability entries")
    selection.add_argument("--domain", help="Creative domain name from creative_call domains[].domain; return compact candidate IDs and owner skills")
    listing.set_defaults(func=_cmd_list)

    res = sub.add_parser("resolve", help="resolve capability requests")
    res.add_argument("--request", required=True)
    res.add_argument("--out")
    res.add_argument("--project", help="project root used to verify input asset refs")
    res.add_argument("--strict", action="store_true")
    res.set_defaults(func=_cmd_resolve)

    planning = sub.add_parser("render-plan", help="inspect host and propose per-Job render defaults")
    planning.add_argument("--project", required=True)
    planning.add_argument("--job")
    planning.add_argument("--write", action="store_true", help="fill missing Tela CLI draft overrides only")
    planning.set_defaults(func=_cmd_render_plan)
    compile_plan = sub.add_parser(
        "compile-plan", help="compile Shot -> Generation Unit -> Job execution candidates (no model run)")
    compile_plan.add_argument("--project", required=True)
    compile_plan.add_argument("--job")
    compile_plan.add_argument("--fps", type=int)
    compile_plan.add_argument("--out", help="optional path for the JSON compilation document")
    compile_plan.set_defaults(func=_cmd_compile_plan)
    context = sub.add_parser("context", help="read-only project index or per-Job decision context")
    context.add_argument("--project", required=True)
    context.add_argument("--job", help="Actual Job ID; omit for the whole project's compact index")
    context.add_argument("--platform-report")
    context.add_argument("--decision-template", action="store_true", help="输出决策模板：预填发现已证明的事实，创意轴留空，不写入或批准")
    context.add_argument("--section", choices=("model", "sampling", "conditions", "requests"),
                         help="read one Job decision domain; uses the same full discovery and resolution")
    context.set_defaults(func=_cmd_context)
    sync = sub.add_parser("sync", help="刷新发现与解析，核对已有审核，绝不自动签发决策")
    sync.add_argument("--project", required=True)
    sync.add_argument("--decisions-from", help="提交已填写的 --decision-template，原摘要须与本次发现一致")
    sync.add_argument("--generate-config", action="store_true", help="决策有效时生成配置并重新核对")
    sync.set_defaults(func=_cmd_sync)
    discovery = sub.add_parser("discover", help="inspect per-Job actual workflow/model/sampling candidates")
    discovery.add_argument("--project", required=True)
    discovery.add_argument("--out")
    discovery.set_defaults(func=_cmd_discover)

    platform = sub.add_parser("platform", help="read-only live platform evidence for draft Job combinations")
    platform.add_argument("--project", required=True)
    platform.add_argument("--base-url", help="explicit ComfyUI endpoint; no fallback to another server")
    platform.add_argument("--out", help="optional report path; not a mandatory director artifact")
    platform.set_defaults(func=_cmd_platform)

    review = sub.add_parser("decisions-check", help="verify current project decision coverage and freshness")
    review.add_argument("--project", required=True)
    review.set_defaults(func=_cmd_decisions_check)

    aud = sub.add_parser("audit", help="inventory registered capabilities vs skills/tools on disk")
    aud.add_argument("--root", default=str(ROOT))
    aud.add_argument("--json", action="store_true")
    aud.add_argument("--out")
    aud.set_defaults(func=_cmd_audit)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
