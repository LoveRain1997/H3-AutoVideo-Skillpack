# -*- coding: utf-8 -*-
"""Artifact contract discovery, deterministic scaffolding and local validation.

Authority is never duplicated here: artifact entries come from
``core/quality/route-units.json``, field definitions from the referenced JSON
Schemas, template shells from ``dance-quality-system/templates`` and
``templates/prompt-audit.template.md``, and validation reuses
``check_deliverables.schema_check`` / ``h3_rules.prompt_contract``.

Scaffolds never invent creative facts: unknown fields stay absent and are listed
under ``missing_facts`` so the author fills them.
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))

ROUTES = ("dance", "drama", "motion_transfer", "galgame")
AUTHORITY = {"ai_authored": "creative_source", "generated": "derived",
             "review_output": "review", "runtime_output": "runtime",
             "legacy": "legacy_compat"}
STAGE_BY_SCOPE = {"design_only": "design", "prompts": "prompts",
                  "build": "build", "generate": "build"}

TEMPLATES = {
    ("dance", "dance_composition"): "dance-quality-system/templates/composition.template.json",
    ("dance", "storyboard"): "dance-quality-system/templates/storyboard.template.json",
}


def load_contract() -> dict:
    return json.loads((REPO / "core/quality/route-units.json").read_text(encoding="utf-8"))


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def detect_route(root: Path) -> str | None:
    return detect_route_source(root)[0]


def detect_route_source(root: Path):
    root = Path(root)
    for rel, key in (("project.manifest.json", "mode"), ("project.json", "mode"),
                     ("task/creative_context.json", "route"), ("task/build-config.json", "mode")):
        doc = _read_json(root / rel)
        if isinstance(doc, dict) and str(doc.get(key) or "") in ROUTES:
            return str(doc[key]), f"{rel}.{key}"
    return None, "未声明"


def detect_scope(root: Path, default: str = "prompts") -> str:
    root = Path(root)
    doc = _read_json(root / "project.manifest.json")
    if isinstance(doc, dict):
        value = doc.get("delivery_scope")
        if value in ("design_only", "prompts", "build", "generate"):
            return value
    return default


def project_facts(root: Path, route: str) -> dict:
    """Deterministic facts already present in the project.  Missing stays missing."""
    root = Path(root)
    facts: dict = {"route": route}
    for rel in ("project.json", "project.manifest.json"):
        doc = _read_json(root / rel)
        if not isinstance(doc, dict):
            continue
        for key in ("project_id", "id", "title", "task_type", "delivery_scope"):
            value = doc.get(key)
            if value not in (None, "") and key not in facts:
                facts[key] = value
        if isinstance(doc.get("project"), dict):
            for key in ("id", "title"):
                value = doc["project"].get(key)
                if value not in (None, "") and key not in facts:
                    facts[key] = value
    cc = _read_json(root / "task/creative_context.json")
    if isinstance(cc, dict):
        task = cc.get("task") if isinstance(cc.get("task"), dict) else {}
        if task.get("task_type") and "task_type" not in facts:
            facts["task_type"] = task["task_type"]
        for req in cc.get("user_requirements") or []:
            if isinstance(req, dict) and req.get("statement"):
                facts.setdefault("user_requirements", []).append(req["statement"])
    music = _read_json(root / "task/music-analysis.json")
    if isinstance(music, dict):
        audio = {}
        for key in ("bpm", "duration_seconds", "duration", "sample_rate",
                    "first_downbeat_sec", "beat_sec", "bar_sec", "file", "audio_file"):
            if key in music and music[key] not in (None, ""):
                audio[key] = music[key]
        if audio:
            facts["audio"] = audio
    cuts = _read_json(root / "task/cuts_manifest.json")
    if isinstance(cuts, dict) and isinstance(cuts.get("segments"), list):
        facts["cut_count"] = len(cuts["segments"])
    return facts


def _schema_for(schema_rel: str | None) -> dict | None:
    if not schema_rel:
        return None
    doc = _read_json(REPO / schema_rel)
    return doc if isinstance(doc, dict) else None


def _resolve_ref(schema: dict, root_schema: dict) -> dict:
    seen = set()
    while isinstance(schema, dict) and "$ref" in schema:
        ref = schema["$ref"]
        if not ref.startswith("#/") or ref in seen:
            break
        seen.add(ref)
        node = root_schema
        for part in ref[2:].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            node = node.get(part) if isinstance(node, dict) else None
        if not isinstance(node, dict):
            break
        merged = dict(node)
        merged.update({k: v for k, v in schema.items() if k != "$ref"})
        schema = merged
    return schema


def summarize_schema(schema: dict | None, *, max_depth: int = 3) -> dict | None:
    """Field contract summary: required, types, enums, nested object shapes."""
    if not isinstance(schema, dict):
        return None

    def walk(node, depth):
        node = _resolve_ref(node, schema)
        if not isinstance(node, dict):
            return {}
        out: dict = {"type": node.get("type")}
        for key in ("enum", "const", "default", "minimum", "maximum",
                    "minItems", "maxItems", "minLength", "format", "description"):
            if key in node:
                out[key] = node[key]
        if isinstance(node.get("required"), list):
            out["required"] = list(node["required"])
        props = node.get("properties")
        if isinstance(props, dict):
            out["properties"] = {}
            for name, sub in props.items():
                if depth <= 0:
                    out["properties"][name] = {"type": (sub or {}).get("type") if isinstance(sub, dict) else None}
                    continue
                out["properties"][name] = walk(sub, depth - 1)
        items = node.get("items")
        if isinstance(items, dict):
            out["items"] = walk(items, depth - 1)
        for comb in ("oneOf", "anyOf", "allOf"):
            if isinstance(node.get(comb), list):
                out[comb] = [walk(x, depth - 1) for x in node[comb][:8]]
        return out

    return walk(schema, max_depth)


def _context_fields(root: Path, route: str, scope: str, facts: dict) -> dict:
    root = Path(root)
    task_type = facts.get("task_type")
    has_images = (root / "task/reference-map.json").is_file() or bool(
        (facts.get("user_reference_images") or []))
    shared = (root / "task/common/reference-registry.json").is_file()
    cap = _read_json(root / "task/common/capability-registry.json") or {}
    caps = cap.get("capabilities") if isinstance(cap, dict) else None
    if isinstance(caps, dict):
        caps = list(caps.values())
    # 第三方支持即默认可用；仅当登记里明确全部不支持才为 false。
    if not caps:
        claims = True
    else:
        claims = any(isinstance(c, dict) and str(c.get("status") or "supported").lower()
                     not in ("unsupported", "unavailable", "denied") for c in caps)
    plan = _read_json(root / "task/drama/drama-plan.json") if route == "drama" else {}
    return {
        "task": {"route": route, "task_type": task_type, "delivery_scope": scope},
        "sources": {"has_user_reference_material": bool(has_images)},
        "review": {"ran": (root / "task/reviews/receipt.json").is_file()
                   or any((root / "task/reviews/prompt-review-calls").glob("*.json"))},
        "capability": {"claims_verified": bool(claims)},
        "shared_core": {"used": shared},
        "canon": {"registration_required": shared or (root / "task/drama/canon").exists()},
        "drama_plan": {"review_refs": bool(isinstance(plan, dict) and plan.get("review_refs"))},
        "story_master": {"exists": (root / "task/galgame/story-master.json").is_file()},
        "galgame_assets": {"exists": (root / "task/galgame/assets.json").is_file()},
        "renpy_script": {"exists": (root / "game/script.rpy").is_file()},
        "delivery": {"scope": "visual_complete" if scope in ("build", "generate") else "text_playable"},
        "project": {"has_major_tradeoff": (root / "task/common/decisions.jsonl").is_file()},
        "participation": {},
    }


def _requirement_of(entry: dict, scope: str, fields: dict) -> str:
    import condition_ast as ca
    state, req = ca.requirement_state(entry, fields, scope)
    if state == "NOT_IN_SCOPE":
        return "NOT_IN_SCOPE"
    return req


def _current_state(root: Path, spec: str) -> dict:
    root = Path(root)
    if not spec:
        return {"exists": False}
    if "*" in spec:
        files = sorted(root.glob(spec))
        return {"exists": bool(files), "files": [p.relative_to(root).as_posix() for p in files][:64]}
    path = root / spec
    return {"exists": path.exists(), "is_dir": path.is_dir()}


def describe_artifact(root: Path, route: str, artifact_id: str, *,
                      scope: str | None = None, facts: dict | None = None,
                      contract: dict | None = None) -> dict:
    root = Path(root)
    if route not in ROUTES:
        raise ValueError("unknown route: " + str(route))
    contract = contract or load_contract()
    entries = contract["routes"][route].get("artifact_contract", {})
    if artifact_id not in entries:
        raise ValueError(f"unknown artifact {artifact_id!r} for route {route}")
    entry = entries[artifact_id]
    scope = scope or detect_scope(root)
    facts = facts if facts is not None else project_facts(root, route)
    fields = _context_fields(root, route, scope, facts)
    schema = _schema_for(entry.get("schema"))
    template = TEMPLATES.get((route, artifact_id))
    descriptor = {
        "artifact_id": artifact_id,
        "route": route,
        "path": entry.get("path"),
        "type": entry.get("type"),
        "authority": AUTHORITY.get(entry.get("type"), entry.get("type")),
        "scope": scope,
        "required_by": STAGE_BY_SCOPE.get(scope),
        "required_scopes": entry.get("required_scopes") or [],
        "requirement": _requirement_of(entry, scope, fields),
        "producer": entry.get("producer"),
        "schema_path": entry.get("schema"),
        "depends_on": entry.get("depends_on") or [],
        "consumers": entry.get("consumers") or [],
        "count_source": entry.get("count_source"),
        "freshness_rule": entry.get("freshness_rule"),
        "filename_pattern": entry.get("filename_pattern"),
        "completion_rule": entry.get("completion_rule"),
        "note": entry.get("note"),
        "template": template if template and (REPO / template).is_file() else None,
        "validation": {
            "schema": bool(entry.get("schema")),
            "cross_reference": route == "dance" and artifact_id in ("dance_composition", "storyboard"),
            "prompt_contract": artifact_id == "prompts",
        },
        "schema": summarize_schema(schema),
        "current": _current_state(root, entry.get("path") or ""),
    }
    if route == "dance" and artifact_id == "dance_composition":
        descriptor["available_resources"] = available_resources(root, route)
    return descriptor


def describe_route(root: Path, route: str, *, scope: str | None = None,
                   stage: str | None = None, contract: dict | None = None) -> dict:
    """All artifacts for a route under the current project state and delivery scope."""
    root = Path(root)
    if route not in ROUTES:
        raise ValueError("unknown route: " + str(route))
    contract = contract or load_contract()
    scope = scope or detect_scope(root)
    facts = project_facts(root, route)
    entries = contract["routes"][route].get("artifact_contract", {})
    rows = []
    for aid in entries:
        row = describe_artifact(root, route, aid, scope=scope, facts=facts, contract=contract)
        if stage:
            row["in_scope_of_stage"] = row["requirement"] not in ("NOT_IN_SCOPE", "NOT_APPLICABLE")
        rows.append(row)
    return {"route": route, "scope": scope, "facts_known": sorted(facts.keys()),
            "artifact_count": len(rows), "artifacts": rows}


def available_resources(root: Path, route: str) -> dict:
    """Legal library IDs sourced from the existing registry/catalogs, not a new list."""
    root = Path(root)
    out: dict = {"route": route}
    if route != "dance":
        return out
    import importlib.util
    checker_path = REPO / "dance-quality-system/check_composition.py"
    spec = importlib.util.spec_from_file_location("_h3_check_composition", checker_path)
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    try:
        lines = checker.load_library(checker.DEFAULT_LIBRARY)
        entries, problems, counts = checker.build_registry(lines, checker.CATALOG_DIR)
    except (OSError, ValueError) as exc:
        return {"route": route, "state": "UNAVAILABLE", "reason": str(exc)}
    routine_ids = [{"id": e["id"], "name": e["name"]} for e in entries.values()
                   if e.get("catalog") == "routine-catalog.md"]
    out["routine_ids"] = routine_ids
    out["catalog_state"] = "VALID" if not [p for p in problems if p.get("level") == "ERROR"] else "INVALID"
    out["motion_chain_catalog"] = {
        "source": "references/source-library/dance-motion-chain-h3-Rev1.14.md",
        "catalog": "dance-quality-system/catalogs/motion-catalog.md",
        "entry_count": counts.get("原编号", 0) + counts.get("索引别名", 0),
        "query": f'python scripts/h3av.py knowledge search --project "{root}" --motion <ID|动作机制>',
    }
    out["original_choreography"] = {
        "allowed": True,
        "rule": "动作库是知识来源而非创作权限；原创动作不填库内 chain/routine_id，"
                "引用不存在的库编号会被 ROUTINE-UNKNOWN 拦截；可在 gaps[] 登记知识缺口。",
    }
    out["camera_catalog"] = {
        "source": "dance-quality-system/catalogs/camera-catalog.md",
        "query": "python dance-quality-system/check_composition.py find <关键词> --catalog camera-catalog.md",
    }
    return out


def _walk_todos(value, path="$") -> list[str]:
    out: list[str] = []
    if isinstance(value, dict):
        for key, sub in value.items():
            out.extend(_walk_todos(sub, f"{path}.{key}"))
    elif isinstance(value, list):
        for i, sub in enumerate(value):
            out.extend(_walk_todos(sub, f"{path}[{i}]"))
    elif isinstance(value, str) and "TODO" in value:
        out.append(path)
    return out


def _fill_creative_template(doc: dict, route: str, artifact_id: str, facts: dict) -> tuple[dict, list[str]]:
    """Fill only deterministic facts into the existing template; never invent art."""
    doc = copy.deepcopy(doc)
    filled: list[str] = []
    audio = facts.get("audio") or {}
    if artifact_id == "dance_composition":
        work = doc.setdefault("work", {})
        if facts.get("project_id") or facts.get("id"):
            work["id"] = facts.get("project_id") or facts.get("id")
            filled.append("work.id")
        if facts.get("title"):
            work["title"] = facts["title"]
            filled.append("work.title")
        # Template sample numbers must never masquerade as measured facts.
        if isinstance(audio.get("bpm"), (int, float)):
            work["bpm"] = audio["bpm"]
            filled.append("work.bpm")
        else:
            work["bpm"] = None
        duration = audio.get("duration_seconds", audio.get("duration"))
        if isinstance(duration, (int, float)):
            work["duration_seconds"] = duration
            filled.append("work.duration_seconds")
        else:
            work["duration_seconds"] = None
        music = work.get("music") if isinstance(work.get("music"), dict) else {}
        if audio.get("file") or audio.get("audio_file"):
            music["file"] = audio.get("file") or audio.get("audio_file")
            filled.append("work.music.file")
        else:
            music["file"] = None
        author = doc.setdefault("author", {})
        if facts.get("author_id"):
            author["id"] = facts["author_id"]
            filled.append("author.id")
    elif artifact_id == "storyboard":
        comp = facts.get("composition_path")
        if comp:
            doc["composition"] = comp
            filled.append("composition")
    return doc, filled


def _skeleton_from_schema(schema: dict, root_schema: dict | None = None) -> tuple[dict, list[str]]:
    """Minimal dict built from const/default fields; required unknown fields reported."""
    root_schema = root_schema or schema
    node = _resolve_ref(schema, root_schema)
    doc: dict = {}
    missing: list[str] = []
    if not isinstance(node, dict) or node.get("type") != "object":
        return doc, missing
    required = set(node.get("required") or [])
    props = node.get("properties") or {}
    for name, raw in props.items():
        sub = _resolve_ref(raw, root_schema) if isinstance(raw, dict) else {}
        if "const" in sub:
            doc[name] = sub["const"]
        elif "default" in sub and sub.get("type") == "object":
            doc[name] = copy.deepcopy(sub["default"])
        elif sub.get("type") == "object" and isinstance(sub.get("properties"), dict):
            child, child_missing = _skeleton_from_schema(sub, root_schema)
            if child or (name in required and not child_missing):
                doc[name] = child
            missing.extend(f"{name}.{m}" for m in child_missing)
            continue
        elif "default" in sub:
            doc[name] = sub["default"]
        elif name in required:
            missing.append(name)
    for name in sorted(required - set(doc)):
        if name not in missing:
            missing.append(name)
    return doc, missing


def _drama_skeleton(schema, root, facts):
    """One editable scene, no invented performance. Optional rows stay outside the draft."""
    from datetime import datetime, timezone
    rows, choices = {}, {}

    def shape(raw, path):
        node = _resolve_ref(raw, schema)
        for key in ("const", "default"):
            if key in node:
                return copy.deepcopy(node[key])
        if "enum" in node:
            choices[path] = node["enum"]
        if node.get("type") == "array":
            item = node.get("items", {})
            example = shape(item, path + "[]")
            count = node.get("minItems", 0)
            if not count and isinstance(example, dict):
                rows[path] = example
            return [copy.deepcopy(example) for _ in range(count)]
        if node.get("type") == "object":
            props = node.get("properties", {})
            fields = list(node.get("required", []))
            if "shot_id" in fields:
                fields += [k for k in ("scene_start", "scene_end") if k in props and k not in fields]
            return {k: shape(props.get(k, {}), path + "." + k) for k in fields}
        return None

    doc = shape(schema, "$")
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    project_id = facts.get("project_id") or facts.get("id")
    doc.update(plan_version=1, status="draft", created_at=stamp, updated_at=stamp)
    if project_id:
        doc.update(project_id=str(project_id), plan_id="DRP-" + str(project_id))
    for name, rel in (("contract_ref", "task/common/user-contract.json"), ("canon_ref", "task/common/canon.md"),
                      ("reference_registry_ref", "task/reference-map.json"), ("asset_registry_ref", "assets/manifest.json")):
        if (root / rel).is_file():
            doc[name] = rel
    scene = doc["scenes"][0]
    scene["scene_id"] = "SC01"
    if not scene.get("shots"):
        scene["shots"] = [{}]
    if not scene.get("jobs"):
        scene["jobs"] = [{}]
    scene["shots"][0].update(shot_id="SC01-SH01", scene_start=0)
    scene["jobs"][0].update(job_id="JOB-01", scene_time_range=[0, None], shot_refs=["SC01-SH01"])
    for name in ("cameraDesign", "cameraEvent", "actorEvent", "dialogueEvent", "soundEvent"):
        props = schema["definitions"][name]["properties"]
        rows[name] = {k: shape(v, name + "." + k) for k, v in props.items()}
    for echo in ("character_id", "text"):
        rows["dialogueEvent"].pop(echo, None)
    line = schema["properties"]["dialogue_lines"]["items"]
    rows["dialogueLine"] = {k: shape(v, "dialogueLine." + k) for k, v in line["properties"].items()}
    missing = []
    def collect(value, path):
        if value is None:
            missing.append(path)
        elif isinstance(value, dict):
            for key, child in value.items():
                collect(child, path + "." + key)
        elif isinstance(value, list):
            for i, child in enumerate(value):
                collect(child, f"{path}[{i}]")
    collect(doc, "$")
    return doc, missing, {"row_templates": rows, "allowed_values": choices,
            "guidance": "台词正文、角色和声线只写在 dialogue_lines，发声事件用 line_id 安排时间与动作。空值待创作，不能直接验收。"}


def schema_enums_note_needed(hints):
    return isinstance(hints.get("allowed_values"), dict) and bool(hints["allowed_values"])


def _collect_schema_enums(node, root_schema, path, out, active=None, depth=0):
    """Collect every enum in a schema (including optional objects and array items) by $ path."""
    if not isinstance(node, dict) or depth > 20:
        return
    active = active if active is not None else set()
    if id(node) in active:
        return
    if "$ref" in node:
        resolved = _resolve_ref(node, root_schema)
        if isinstance(resolved, dict):
            _collect_schema_enums(resolved, root_schema, path, out, active, depth + 1)
    for comb in ("allOf", "anyOf", "oneOf"):
        for sub in node.get(comb) or []:
            if isinstance(sub, dict):
                _collect_schema_enums(sub, root_schema, path, out, active, depth + 1)
    if isinstance(node.get("enum"), list) and node["enum"]:
        vals = [v for v in node["enum"] if v is None or isinstance(v, (str, int, float, bool))]
        if vals and path not in out:
            out[path] = vals
    active.add(id(node))
    try:
        props = node.get("properties")
        if isinstance(props, dict):
            for name, sub in props.items():
                _collect_schema_enums(sub, root_schema, f"{path}.{name}", out, active, depth + 1)
        if node.get("type") == "array" and isinstance(node.get("items"), dict):
            _collect_schema_enums(node["items"], root_schema, path + "[]", out, active, depth + 1)
    finally:
        active.discard(id(node))


def scaffold_artifact(root: Path, route: str, artifact_id: str, *,
                      scope: str | None = None) -> dict:
    """Deterministic shell in the artifact's declared format.

    Returns ``content`` plus explicit ``missing_facts`` (creative fields the AI
    must author) and ``deterministic_facts_filled``.  Never writes files.
    """
    root = Path(root)
    descriptor = describe_artifact(root, route, artifact_id, scope=scope)
    if descriptor.get("authority") == "legacy_compat" and not (root / descriptor["path"]).is_file():
        raise ValueError(
            f"{route}/{artifact_id} 是 legacy 兼容产物，新工程不再生成；"
            "编舞与摄影设计写 task/director-manuscript.md，执行时间轴写 task/storyboard.json")
    facts = project_facts(root, route)
    if route == "galgame" and artifact_id == "renpy_script":
        import galgame_renpy as gr
        story = gr.load_story_master(root)
        if isinstance(story, dict):
            assets = gr.load_project(root) if (root / gr.ASSETS_REL).is_file() else None
            content = gr.starter_script(root, story=story, assets=assets)
            note = "按 story-master 路由图与场景 beats 生成的初始 game/script.rpy 骨架；对白、演出与分支由导演改写，改后跑 h3av galgame check/lint。"
        else:
            content = ('label start:\n    "TODO: 按 task/galgame/story-master.json 编写 Ren\'Py 剧情"\n    return\n')
            note = "缺少 task/galgame/story-master.json，仅给出最小入口骨架。"
        return {"artifact_id": artifact_id, "route": route, "path": descriptor["path"],
                "format": "renpy", "template": None, "authority": descriptor["authority"],
                "deterministic_facts_filled": [], "missing_facts": ["script_body"],
                "content": content, "note": note}
    fmt = "markdown" if str(descriptor["path"] or "").endswith((".md", ".txt")) else "json"
    template = descriptor.get("template")
    hints = {}
    filled: list[str] = []
    missing: list[str] = []
    if template:
        raw = REPO / template
        if fmt == "json":
            base = _read_json(raw)
            if not isinstance(base, dict):
                raise ValueError(f"template unreadable: {template}")
            if artifact_id == "dance_composition":
                facts.setdefault("composition_path", descriptor["path"])
            doc, filled = _fill_creative_template(base, route, artifact_id, facts)
            missing = _walk_todos(doc)
            if artifact_id == "dance_composition":
                work = doc.get("work") or {}
                for key in ("bpm", "duration_seconds"):
                    if work.get(key) is None:
                        missing.append("work." + key)
                if isinstance(work.get("music"), dict) and work["music"].get("file") is None:
                    missing.append("work.music.file")
            content = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
        else:
            content = raw.read_text(encoding="utf-8")
            missing = [label for label in ("审计对象", "审计对象 SHA256", "审计依据",
                                           "审计依据 SHA256", "审计方式", "评审调用",
                                           "评审请求 SHA256", "G1 结论", "G2 结论", "G3 结论")
                       if f"{label}：" in content and "<" in content.split(f"{label}：", 1)[1].splitlines()[0]]
    else:
        schema_rel = descriptor.get("schema_path")
        schema = _schema_for(schema_rel)
        if not isinstance(schema, dict):
            content = json.dumps({"schema_version": None,
                                  "_note": f"no schema or template for {route}/{artifact_id}"},
                                 ensure_ascii=False, indent=2) + "\n"
            missing = ["schema_unavailable"]
        else:
            node = _resolve_ref(schema, schema)
            if route == "drama" and artifact_id == "drama_plan":
                doc, missing, hints = _drama_skeleton(schema, root, facts)
                filled = [k for k, v in doc.items() if v is not None and not isinstance(v, (list, dict))]
            else:
                doc, missing = _skeleton_from_schema(schema, schema)
            props = (node or {}).get("properties") or {}
            if isinstance(props.get("schema_version"), dict):
                doc["schema_version"] = props["schema_version"].get("const",
                                                                     props["schema_version"].get("default"))
            all_enums = {}
            _collect_schema_enums(_resolve_ref(schema, schema), schema, "$", all_enums)
            hints["allowed_values"] = {**all_enums, **(hints.get("allowed_values") or {})}
            content = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    return {"artifact_id": artifact_id, "route": route, "path": descriptor["path"],
            "format": fmt, "template": template,
            "authority": descriptor["authority"],
            "deterministic_facts_filled": filled,
            "missing_facts": sorted(set(missing)),
            "content": content, **({"allowed_values_note": "allowed_values 给出 Schema 全部枚举的 $ 路径（含可选对象与数组 [] 项）；落笔前先查此处，不要猜枚举值。"} if schema_enums_note_needed(hints) else {}), **hints,
            "note": "仅填充工程中已存在的确定性事实；missing_facts 是仍需作者/导演编写的创意或事实字段，"
                    "不得用空泛内容或虚构数值通过 schema。"}


def validate_artifact(root: Path, route: str, artifact_id: str, *,
                      path: Path | None = None, scope: str | None = None) -> dict:
    """Local, read-only validation of one artifact (schema + existing checkers)."""
    root = Path(root).resolve()
    import check_deliverables as cd
    from h3_rules import prompt_contract
    descriptor = describe_artifact(root, route, artifact_id, scope=scope)
    rel = descriptor["path"]
    issues: list[dict] = []
    if path is not None:
        target = Path(path).resolve()
        rel = target.relative_to(root).as_posix() if target.is_relative_to(root) else str(path)
    else:
        if "*" in rel:
            candidates = sorted(root.glob(rel))
            target = candidates[0] if candidates else None
        else:
            target = root / rel
    if target is None or not target.exists():
        issues.append({"code": "E_ARTIFACT_MISSING", "path": rel, "reason": "artifact not present",
                       "repair_class": "requires_author", "validator": "contract_service"})
        return {"artifact_id": artifact_id, "route": route, "path": rel,
                "state": "MISSING", "issues": issues, "full_gate": False}
    if descriptor.get("schema_path") and target.suffix == ".json" and target.is_file():
        st, schema_errors = cd.schema_check(target, descriptor["schema_path"])
        if st == "UNAVAILABLE":
            return {"artifact_id": artifact_id, "route": route, "path": rel,
                    "state": "NOT_RUN", "issues": [{
                        "code": "E_SCHEMA_UNAVAILABLE", "path": rel,
                        "reason": schema_errors[0]["message"] if schema_errors else "schema unavailable",
                        "repair_class": "requires_dependency", "validator": "schema_check"}],
                    "full_gate": False}
        if st == "INVALID":
            for err in schema_errors:
                issues.append({"code": "E_SCHEMA_INVALID", "path": rel,
                               "location": {"json_path": err["path"]},
                               **{k: err[k] for k in ("actual_type","expected_type","allowed_values") if k in err},
                               "reason": err["message"],
                               "repair_class": "requires_author", "validator": "schema_check"})
    if route == "dance" and artifact_id in ("dance_composition", "storyboard"):
        comp = target if artifact_id == "dance_composition" else root / "task/dance-composition.json"
        sb = target if artifact_id == "storyboard" else root / "task/storyboard.json"
        if comp.is_file() and sb.is_file():
            cmd = [sys.executable, "-I", "-X", "utf8", str(REPO / "dance-quality-system/check_composition.py"),
                   "check", str(comp), "--storyboard", str(sb), "--json"]
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            try:
                doc = json.loads(proc.stdout or "{}")
            except ValueError:
                doc = {}
            for row in doc.get("issues") or []:
                issues.append({"code": row.get("code", "E_COMPOSITION"),
                               "path": rel, "reason": row.get("message", ""),
                               "where": row.get("where"),
                               "repair_class": "requires_author",
                               "validator": "check_composition"})
            if proc.returncode not in (0, 1):
                return {"artifact_id": artifact_id, "route": route, "path": rel,
                        "state": "NOT_RUN", "issues": issues + [{
                            "code": "E_CHECKER_NOT_RUN", "path": rel,
                            "reason": (proc.stderr or "")[-400:],
                            "repair_class": "requires_dependency", "validator": "check_composition"}],
                        "full_gate": False}
    if route == "galgame" and artifact_id in ("renpy_script", "galgame_assets"):
        import galgame_renpy as gr
        try:
            if artifact_id == "galgame_assets":
                proj = gr.load_project(root) if (root / gr.ASSETS_REL).is_file() else None
                errs = gr.asset_kind_checks(proj) if proj is not None else []
            else:
                errs = gr.static_check(root, filled=False).get("errors", [])
            for err in errs:
                issues.append({"code": "GALGAME_RENPY_STATIC_FAILED", "path": rel, "reason": err,
                               "repair_class": "requires_author", "validator": "galgame_renpy"})
        except Exception as exc:  # noqa: BLE001
            issues.append({"code": "E_STATIC_CHECK_FAILED", "path": rel,
                           "reason": f"Ren'Py 工程静态检查无法执行：{exc}",
                           "repair_class": "requires_author", "validator": "galgame_renpy"})
    if artifact_id == "prompts":
        if path is not None:
            return validate_prompt_file(root, route, target)
        plan = _read_json(root / "task/drama/drama-plan.json") if route == "drama" else None
        issues.extend(issue.as_dict() for issue in prompt_contract.validate_design(root, route, plan=plan))
    state = "PASS" if not issues else "BLOCKED"
    return {"artifact_id": artifact_id, "route": route, "path": rel, "state": state,
            "issues": issues, "full_gate": False,
            "note": "局部校验不写 gate-status.json，不签发全局 PASS。"}


def validate_prompt_draft(route: str, target: Path, *, mode: str | None = None,
                          duration: float | None = None) -> dict:
    """Projectless raw H3 body draft audit; reuses official section/shot/field-family rules, never writes files."""
    from h3_rules import drama, prompt_contract
    target = Path(target).resolve()
    try:
        text = target.read_text(encoding="utf-8-sig")
    except OSError as exc:
        return {"scope": "draft_file", "file": str(target), "state": "BLOCKED",
                "issues": [{"code": "E_PROMPT_UNREADABLE", "path": str(target), "reason": str(exc)}],
                "notes": [], "full_gate": False}
    pc = prompt_contract.load_route_contract(route) if route else None
    marker = pc.marker if pc is not None else "## H3 BODY"
    parsed = prompt_contract.parse_prompt(text, marker=marker)
    body = (parsed.body or text).strip()
    mode_norm = (mode or "").strip().lower()
    canon_modes = {"ref2va": "Ref2VA", "t2va": "T2VA", "i2va": "I2VA", "fl2va": "FL2VA", "l2va": "L2VA"}
    m_canon = canon_modes.get(mode_norm, "")
    if mode and not m_canon:
        return {"scope": "draft_file", "file": str(target), "state": "BLOCKED",
                "issues": [{"code": "E_MODE_UNKNOWN", "path": str(target),
                            "reason": f"未知 mode {mode!r}，可选 Ref2VA/T2VA/I2VA/FL2VA/L2VA"}],
                "notes": [], "full_gate": False}
    loc = target.name
    issues, notes = [], []
    has_ref_fields = "subject_definitions:" in body or "retention_analysis:" in body
    is_ref = (m_canon == "Ref2VA") if m_canon else has_ref_fields
    is_integrated = (bool(m_canon) and m_canon != "Ref2VA") if m_canon else ("integrated_multimodal_description:" in body)
    mode_source = "explicit" if m_canon else ("inferred" if (is_ref or is_integrated) else "unspecified")
    if is_ref:
        aud = drama.Audit()
        drama.audit_ref_sections(body, aud, loc)
        issues.extend({"code": e["code"], "path": loc, "reason": e["msg"], "severity": "ERROR"} for e in aud.errors)
        notes.extend({"code": n["code"], "path": loc, "reason": n["msg"], "severity": "NOTE"} for n in aud.notes)
    elif is_integrated:
        if has_ref_fields:
            issues.append({"code": "E_MODE_FIELD_MIX", "path": loc,
                           "reason": f"{m_canon or 'integrated 模式'} 不得混写 subject_definitions / retention_analysis 字段",
                           "severity": "ERROR"})
        if "integrated_multimodal_description:" not in body:
            issues.append({"code": "E_MODE_FIELD_MIX", "path": loc,
                           "reason": "缺少 integrated_multimodal_description 字段", "severity": "ERROR"})
    else:
        notes.append({"code": "N_DRAFT_MODE_UNSPECIFIED", "path": loc,
                      "reason": "未识别 Ref2VA 或 integrated 字段族；可传 --mode 指定模式后重查字段结构", "severity": "NOTE"})
    video_like = bool(m_canon) or "[Shot" in body or is_ref or is_integrated
    if video_like and ("[Shot" in body or m_canon):
        aud_s = drama.Audit()
        drama.audit_shot_syntax(body, {}, float(duration or 0), aud_s, loc)
        issues.extend({"code": e["code"], "path": loc, "reason": e["msg"], "severity": "ERROR"} for e in aud_s.errors)
        notes.extend({"code": n["code"], "path": loc, "reason": n["msg"], "severity": "NOTE"} for n in aud_s.notes)
    inferred = mode_source == "inferred"
    out = {"scope": "draft_file", "file": str(target),
           "state": "PASS" if not issues else "BLOCKED",
           "mode": m_canon or ("Ref2VA" if is_ref else ("integrated" if is_integrated else "")),
           "mode_source": mode_source,
           "duration": duration, "issues": issues, "notes": notes, "full_gate": False,
           "note": "草稿纯正文格式审计（复用官方字段族/六段/[Shot]时间码规则），不查工程资产绑定、不签发正式提示词 PASS、不写任何文件。"}
    if inferred:
        out["formal_mode_note"] = ("本次 mode 由草稿字段推断，只用于结构审计；正式 Job 可由导演显式声明 h3_mode，"
                                   "未声明时按真实绑定输入与所选 Provider 模式确定，不以草稿推断结果硬改设计。")
    return out


def validate_prompt_file(root: Path, route: str, target: Path, *, index: int | None = None) -> dict:
    """Validate one prompt file: marker/body + shot contract (if applicable)."""
    root = Path(root).resolve()
    target = Path(target).resolve()
    from h3_rules import prompt_contract
    pc = prompt_contract.load_route_contract(route)
    if pc is None:
        return {"state": "NOT_RUN", "file": str(target),
                "issues": [{"code": "E_PROMPT_CONTRACT_MISSING", "path": str(target),
                            "reason": f"route-units 缺少 {route}.artifact_contract.prompts",
                            "repair_class": "requires_dependency", "validator": "prompt_contract"}],
                "full_gate": False}
    rel = target.relative_to(root).as_posix() if target.is_relative_to(root) else str(target)
    issues = [issue.as_dict() for issue in prompt_contract.validate_file(target, pc)]
    rx = prompt_contract._number_re(pc.filename_pattern)
    m = rx.match(rel)
    if m:
        idx = int(m.group(1))
        for issue in prompt_contract.validate_prompt_shots(target, idx, route, root):
            issues.append(issue.as_dict())
    elif route in ("dance", "drama"):
        issues.append({"code": "E_PROMPT_NAME", "path": rel,
                       "reason": f"{rel} 不符合契约 {pc.filename_pattern}",
                       "repair_class": "deterministic_rename", "validator": "prompt_contract"})
    return {"scope": "file", "file": rel, "state": "PASS" if not issues else "BLOCKED",
            "issues": issues, "full_gate": False,
            "note": "局部单文件检查不写 gate-status.json，不签发全局 PASS。"}