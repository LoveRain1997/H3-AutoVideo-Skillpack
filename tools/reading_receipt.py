# -*- coding: utf-8 -*-
"""Stage source identity registration for the current Skillpack.

This is not evidence of reading comprehension, creative application or review.
Only the current progressive receipt is produced or accepted.
"""
from __future__ import annotations

from functools import lru_cache
import json
import os
import re
import tempfile
from pathlib import Path

from runtime_paths import local_now as now, sha256_bytes as _sha


REPO = Path(__file__).resolve().parents[1]
CONTRACT_REL = "core/quality/route-reading-contract.json"
RECEIPT_REL = Path("task") / "reading-receipt.json"
SCHEMA = "reading-receipt/v2"


def _normalized(path: Path) -> tuple[bytes, int]:
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return data, len(data.decode("utf-8").splitlines())


def _atomic_write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".reading-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


@lru_cache(maxsize=4)
def _parsed(source: bytes):
    """Read-only in-process metadata. The bytes are the cache key, never mtime alone."""
    return json.loads(source)


def load_contract() -> dict:
    return json.loads((REPO / CONTRACT_REL).read_bytes())


def contract_sha256() -> str:
    data, _ = _normalized(REPO / CONTRACT_REL)
    return _sha(data)


def route_director(route: str) -> str:
    units = _parsed((REPO / "core/quality/route-units.json").read_bytes())
    return units["routes"][route]["director"]


def _route_contract_payload(route: str) -> dict:
    """The slice of the reading contract that actually governs one route.

    A change to another route's file list or detail sources must not force a
    reload of this route's sources.  Shared tables (platforms, stage policy)
    stay inside the slice because they apply to every route.
    """
    doc = load_contract()
    entry = (doc.get("routes") or {}).get(route) or {}
    prog = doc.get("progressive") or {}
    paths = {item.get("path") for item in (entry.get("files") or [])
             if isinstance(item, dict) and item.get("path")}
    sliced: dict = {}
    for key, val in prog.items():
        if isinstance(val, dict):
            if key == "stages":
                sliced[key] = {name: sorted(set(files) & paths) for name, files in val.items()}
            elif key == "lookup_only":
                sliced[key] = {p: v for p, v in val.items() if p in paths}
            elif key == "detail_sources":
                sliced[key] = {p: rows for p, rows in val.items() if p in paths}
            elif key == "platforms":
                sliced[key] = val
            elif key == "standalone_routes":
                continue
            else:
                sliced[key] = {
                    name: item for name, item in val.items()
                    if not isinstance(item, dict) or not item.get("routes")
                    or route in item.get("routes")}
        elif isinstance(val, list):
            filtered = []
            for item in val:
                if isinstance(item, dict):
                    if item.get("path") in paths:
                        filtered.append(item)
                elif item in paths:
                    filtered.append(item)
            sliced[key] = filtered
        else:
            sliced[key] = val
    return {"route": entry, "director": route_director(route), "progressive": sliced}


def route_contract_sha256(route: str) -> str:
    payload = json.dumps(_route_contract_payload(route), ensure_ascii=False,
                         sort_keys=True, separators=(",", ":")).encode("utf-8")
    return _sha(payload)


def required_files(route: str) -> list[dict]:
    doc = load_contract()
    route_doc = (doc.get("routes") or {}).get(route) or {}
    return list(route_doc.get("files") or [])


def detect_task_type(root: Path, route: str) -> str:
    for rel, key in (("task/creative_context.json", "task_type"),
                     ("project.manifest.json", "task_type"),
                     ("project.json", "task_type")):
        p = root / rel
        if not p.is_file():
            continue
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        task = doc.get("task") if rel == "task/creative_context.json" else None
        value = task.get(key) if isinstance(task, dict) else doc.get(key)
        if isinstance(value, str) and value:
            return value
    return {"dance": "full_music_mv", "drama": "episode",
            "motion_transfer": "full_source_motion_sequence"}.get(route, "UNKNOWN")


STAGES = ("intake", "design", "prompts", "capability", "build", "preflight")
STAGED_SCHEMA = SCHEMA


def locked_platform(root):
    """Use the shared declaration reader; narrow only for a confirmed current lock."""
    import engine_lock
    return engine_lock.inspect_sources(
        project=root / "project.json",
        build_config=root / "task/build-config.json",
        creative_context=root / "task/creative_context.json",
        require_locked=True)


SCOPE_ORDER = ("design_only", "prompts", "build", "generate")


def delivery_scope(root):
    """Read the single authoritative delivery_scope from project.manifest.json."""
    declarations, reasons = {}, []
    rel = "project.manifest.json"
    path = root / rel
    if path.is_file():
        try:
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(doc, dict):
                raise ValueError("expected object")
            if "delivery_scope" not in doc:
                reasons.append(f"{rel}: missing delivery_scope")
            else:
                value = doc["delivery_scope"]
                if value not in SCOPE_ORDER:
                    reasons.append(f"{rel}:delivery_scope: invalid delivery_scope")
                else:
                    declarations[f"{rel}:delivery_scope"] = value
        except (OSError, ValueError):
            reasons.append(f"{rel}: unreadable scope declaration")
    values = set(declarations.values())
    if len(values) > 1:
        reasons.append("conflicting delivery_scope declarations")
    if reasons or len(values) != 1:
        return {"scope": "unknown", "declarations": declarations, "reasons": reasons}
    return {"scope": next(iter(values)), "declarations": declarations, "reasons": []}


def query_scope(info, requested=None, *, require_declared=False):
    """A temporary query may narrow, never extend, a declared project scope."""
    declared = info["scope"]
    if info["reasons"]:
        raise ValueError("Resolve project delivery_scope declarations: " + "; ".join(info["reasons"]))
    if requested is not None and requested not in SCOPE_ORDER:
        raise ValueError("invalid requested delivery_scope")
    if declared == "unknown":
        if require_declared:
            raise ValueError("Declare project delivery_scope before task next")
        return requested or declared
    if requested is not None and SCOPE_ORDER.index(requested) > SCOPE_ORDER.index(declared):
        raise ValueError(f"Requested scope {requested} exceeds declared scope {declared}; update the project declaration after user agreement")
    return requested or declared


def require_scope(root, required):
    """Validate the current declared delivery ceiling, not user authorization."""
    return query_scope(delivery_scope(Path(root).resolve()), required, require_declared=True)


def execution_scope(*, build_only=False, generate_only=False, dry_run=False, build_args=None):
    """Same scope for foreground and queued project execution plans."""
    if build_only and generate_only:
        raise ValueError("--build-only and --generate-only are mutually exclusive")
    if generate_only:
        # The official execution preflight belongs to the generate scope.
        return "generate"
    return "build" if build_only or dry_run or "--dry-run" in (build_args or []) else "generate"


def specialist_details(route, parent, policy=None):
    """The existing reading contract owns the specialist's applicable detail files."""
    if policy is None:
        policy = load_contract().get("progressive", {})
    return [row["path"] for row in policy.get("detail_sources", {}).get(parent, [])
            if not row.get("routes") or route in row["routes"]]


STANDALONE_SKILLS = ("intent-router", "story-developer", "asset-art-director",
                     "galgame-director", "creative-orchestrator", "music-director")


def standalone_routes(policy=None):
    """Standalone (non-video-project) routes declared by the reading contract."""
    if policy is None:
        policy = load_contract().get("progressive", {})
    rows = policy.get("standalone_routes") or {}
    return {route: spec["skill"] for route, spec in rows.items()
            if isinstance(spec, dict) and spec.get("skill") in STANDALONE_SKILLS}


def standalone_plan(skill, route=None, *, include_writing=True, excluded=()):
    """Reference-only view; never creates an H3 project or stage receipt."""
    if skill not in STANDALONE_SKILLS:
        raise ValueError("unsupported standalone specialist")
    parent = f"skills/{skill}/SKILL.md"
    import knowledge_architecture as ka
    policy = load_contract()
    plan = {"route": route or skill, "director": skill, "stage": "reference",
            "current": [{"path": parent, "why": "核心入口"}],
            "on_demand": [{"path": path, "why": "适用专业原文", "detail_for": parent}
                          for path in specialist_details(skill, parent, policy["progressive"])],
            "deferred": [], "excluded": []}
    rule = policy["progressive"]["writing_briefs"]
    if skill in rule["routes"] and rule["entry"] not in excluded:
        path = ka.entry_paths(ka.entries(policy)[rule["entry"]])[0]
        plan["on_demand"].append({"path": path, "why": "按需查阅改稿、只审与保留示例"})
        if include_writing:
            plan["writing"] = ka.writing_brief(skill, contract=policy)
    return plan


def search_aliases(section, query):
    """Literal aliases for locating a passage only. No inference about creative intent."""
    return [alias for line in section.splitlines() if line.startswith("检索用语：")
            for alias in line.removeprefix("检索用语：").split("、") if alias and alias in query]


def knowledge_browse(route=None, stage="design", policy=None, root=None, contract=None,
                     resolved=None, *, around=None, depth=1):
    """Index-level navigation with four knowledge states; never body text.

    L0/L1 are the route's required contract/director layer, L2 techniques are
    conditional (available by default), L3 style/case knowledge is isolated by
    default and only becomes ``selected`` through a project knowledge_policy.
    """
    import knowledge_architecture as ka
    contract = contract if contract is not None else load_contract()
    policy = policy if policy is not None else contract.get("progressive", {})
    standalone = standalone_routes(policy)
    if route is not None and route not in contract.get("routes", {}) and route not in standalone:
        raise ValueError("unknown video route: " + route)
    if stage not in STAGES:
        raise ValueError("unknown stage: " + stage)
    arch = policy.get("knowledge_architecture", {})
    kres = resolved or ka.resolve(route, root=root, contract=contract)
    ents = policy.get("knowledge_entries", {})
    out = {"route": route, "stage": stage,
           "layers": arch.get("layers", {}), "states_definition": arch.get("states", {}),
           "precedence": arch.get("precedence", []),
           "precedence_rule": arch.get("precedence_rule", ""),
           "index": ka.INDEX_REL, "index_rule": arch.get("index_rule", ""),
           "policy": kres.get("policy"), "issues": kres.get("issues", []),
           "libraries": [], "conditional_techniques": [], "isolated": [],
           "selected": [], "excluded": [], "motion": None, "shared_cases": [],
           "method": "navigation_only",
           "state_note": kres.get("state_note", ""),
           "honesty_boundary": kres.get("honesty_boundary", ""),
           "note": "本导航给紧凑知识目录（含首文件 path 与 when_hint）；适用/排除全条件与协同/失败说明用 --around 展开，"
                   "正文用 knowledge chapter 按需读取，不在目录阶段通读全文。"
                   "分类仅导航，不是动作白名单；不强制全读、跨族配额或额外回执。"}
    if route in standalone:
        out["standalone_skill"] = standalone[route]
        lookup = (f'也可用 knowledge search --library {route} "术语" 定位章节。'
                  if route in policy.get("knowledge_libraries", {}) else "")
        out["note"] = (f"独立路线按需读取原文。使用 reading page --skill {standalone[route]} --path PATH。"
                       f"{lookup}不建视频工程，不进入视频阶段回执。")
    out["states"] = {k: kres["states"][k] for k in ("required", "selected", "available", "excluded")}
    if around is not None:
        seeds = []
        for item in around:
            seeds.extend(p.strip() for p in str(item).split(",") if p.strip())
        nb = ka.related_neighbors(seeds, route=route, root=root, depth=depth,
                                  contract=contract, resolved=kres)
        return {
            "mode": "relation_neighbors", "route": route, "stage": stage, "around": nb["seeds"],
            "precedence": arch.get("precedence", []),
            "relation_kinds": arch.get("relation_kinds", {}),
            "relation_expansion": nb,
            "excluded_count": len(kres["states"]["excluded"]),
            "note": "仅按导演选定的种子知识展开创作关系邻域（自动过滤 excluded / incompatible / 未打包 L3）；"
                    "候选不是需求清单，读原文用 knowledge chapter，采用到镜头仍需 knowledge_policy.select 授权。",
        }
    out["related_map"] = ka.browse_relation_map(kres["entry_states"], contract=contract)
    out["related_hint"] = ("related_map 是紧凑关联索引（知识 ID 与精确章节指针），带来源与取舍说明的候选列表用 --around 展开；"
                           "已按当前四态与路线过滤；要拿带来源与取舍说明的候选列表用 knowledge browse --route R --around <知识ID...>，"
                           "正文统一用 knowledge chapter 按需读取。")
    if stage not in ("design", "prompts"):
        out["note"] = "此阶段以 reading plan 的执行合同为准；创作探索可查 design/prompts。"
        return out

    # Route default navigation: only L1 libraries marked default_navigation.
    for name, lib in policy.get("knowledge_libraries", {}).items():
        if route and lib.get("routes") and route not in lib["routes"]:
            continue
        if not lib.get("default_navigation", True):
            continue
        out["libraries"].append({"name": name, "layer": lib.get("layer", "L1"),
                                 "purpose": lib.get("purpose", ""),
                                 "files": lib["files"]})
    # Library isolation is default loading order, not capability isolation: a
    # route keeps its own default navigation, while other route libraries stay
    # listed as on-demand cross-route retrieval (e.g. a drama director who
    # decides on an original song can find music knowledge without switching
    # the project route).
    cross = [{"name": name, "layer": lib.get("layer", "L1"), "purpose": lib.get("purpose", ""),
              "files": lib["files"], "routes": lib.get("routes") or []}
             for name, lib in policy.get("knowledge_libraries", {}).items()
             if route and lib.get("default_navigation", True)
             and lib.get("routes") and route not in lib["routes"]]
    if cross:
        out["cross_route_libraries"] = cross
        out["cross_route_note"] = ("不属于当前路线的默认导航；需要其它领域创作时可按需检索"
                                   "（knowledge search --library NAME \"术语\"）或交给对应专业导演，"
                                   "不改变当前工程主业务路线，也不要求默认加载。")
    for eid in sorted(ents):
        entry = ents[eid]
        routes = entry.get("routes") or []
        if route and routes and route not in routes:
            continue
        view = ka.entry_view(eid, entry, kres["entry_states"].get(eid, ""))
        files = view.get("files") or []
        compact = {"id": eid, "title": view.get("title", ""), "layer": view.get("layer", ""),
                   "state": view.get("state", ""), "status": view.get("status", ""),
                   "capability": view.get("capability", ""),
                   "path": files[0].get("path") if files else None}
        if isinstance(view.get("load_when"), list) and view["load_when"]:
            compact["when_hint"] = view["load_when"][0]
        if entry.get("layer") == "L2":
            out["conditional_techniques"].append(compact)
        elif entry.get("layer") == "L3":
            out["isolated"].append({k: compact[k] for k in ("id", "title", "layer", "state", "status", "capability")})
            if entry.get("case"):
                out["shared_cases"].append({
                    "id": eid, "title": view["title"], "state": view["state"],
                    "status": view["status"], "paths": ka.entry_paths(entry)})
    out["selected"] = [ka.entry_view(eid, ents[eid], "selected") for eid in kres["states"]["selected"]]
    out["excluded"] = list(kres["states"]["excluded"])
    if route in (None, "dance", "motion_transfer"):
        out["motion"] = {"path": "references/source-library/dance-motion-chain-h3-Rev1.14.md",
                         "purpose": "跨族身体机制、完整动作链和摄影范本；按音乐和身体任务组合、变奏",
                         "navigation": "reading page --outline；knowledge search --project P --motion ID/动作机制"}
    # Creative discovery is optional navigation, never a receipt or judgement.
    if route in ("motion_transfer", "galgame"):
        path, locator = {
            "motion_transfer": ("skills/video-reverse/references/source-evidence.md",
                                "### 翻拍与动作迁移：先做二选一"),
            "galgame": ("skills/galgame-director/references/canon-and-routes.md",
                        "### 3. 路线图与节点设计"),
        }[route]
        out["creative_exploration"] = {"practice": [{"path": path, "locator": locator}]}
    if route in (None, "dance", "drama"):
        if route == "dance":
            from review_coverage import dance_questions
        out["creative_exploration"] = {
            "method": "references/film-directing-knowledge/DIRECTING.md",
            "locator": "## 5A. 艺术构思：从效果倒推、试演、再取舍（dance / drama）",
            "questions": (
                list(dance_questions().values())
                if route == "dance" else
                ["哪个行为或声音让观众改变对人物的理解？", "看说话者还是倾听者，提前知道还是延迟揭示？"]
                if route == "drama" else
                ["观众应感知何种变化？", "哪种身体、表演、摄影或声音机制能实现它？"]
            ),
            "compare": "关键段先比较持续观看与切换视点对动作或信息的得失。意图确定后再分配 Job。",
            "problem_index": "references/KNOWLEDGE_INDEX.md",
            "discover_hint": "按当前创作问题查 KNOWLEDGE_INDEX.md §0 问题入口表或 knowledge browse 的 L2 分类，"
                             "选定后用 knowledge chapter 读取对应章节；knowledge search 只用于已知名称的技术、动作或案例定位。",
            "note": "按实际目标探索，不增加创作产物或审美门禁。"
        }
    out["next"] = ("本导航已包含索引入口与四态；L2 技法按镜头需要在 knowledge_policy.select 选择，"
                   "L3 风格/案例默认隔离、明确需要才选择；项目镜头用 knowledge_refs 声明本镜所用知识，"
                   "用 knowledge context --project P 查看注入结果，knowledge check 核对排除与授权。"
                   "确定创作问题后先看 references/KNOWLEDGE_INDEX.md §0 问题入口表并用 knowledge chapter 取对应章节；"
                   "仅当已知具体技术或案例名称时才用 knowledge search 检索。")
    if (stage in ("design", "prompts") and route in ("dance", "drama", "motion_transfer")
            and kres["entry_states"].get("L1.camera_directing") in ("required", "available", "selected")):
        out["creative_exploration"]["camera"] = {
            "path": "references/physical-camera-and-movement.md", "locator": "## 物理机位与人物朝向",
            "query": ('knowledge search ' + ('--project P ' if root else '') +
                      '--library camera "<已知机位或运镜名称>"'),
            "apply": "遇到机位、朝向或运动表达问题时按本节试演人物与机位路径；选定的起幅、触发、光轴、空间参照、落幅写回原镜头设计。固定机位也是合法选择。"}
    return out


def reading_plan(root, route, stage, scope=None, *, include_writing=True):
    files = required_files(route)
    if not files or stage not in STAGES:
        raise ValueError("unsupported reading route or stage")
    platform = locked_platform(root)
    scope_info = delivery_scope(root)
    # Diagnostic plans remain available for damaged projects. They cannot
    # narrow ambiguous inputs or authorize stage registration.
    scope = ("unknown" if scope is None and scope_info["reasons"]
             else query_scope(scope_info, scope))
    contract_doc = _parsed((REPO / CONTRACT_REL).read_bytes())
    policy = contract_doc.get("progressive", {})
    import knowledge_architecture as ka
    kres = ka.resolve(route, root=root, contract=contract_doc)
    ents = policy.get("knowledge_entries", {})
    platforms = policy.get("platforms", {})
    stages = {key: set(policy.get("stages", {}).get(key, [])) for key in STAGES}
    on_demand = set(policy.get("on_demand", []))
    assigned = set().union(*stages.values(), platforms.values(), on_demand)
    stages["design"] = {item["path"] for item in files if item["path"] not in assigned}
    stages["design"].update(("core/quality/whole-work-first.md", "skills/reference-mapper/SKILL.md",
                             "LORA_DECISION.md",
                             "references/generation-continuity-policy.md"))
    stages["preflight"].update(platforms.values())
    stages["build"].update(platforms.values())
    stages["capability"].update(platforms.values())
    detail_parents = {}
    focus = {}
    for parent in policy.get("detail_sources", {}):
        parent_stages = [key for key, paths in stages.items() if parent in paths]
        if not parent_stages:
            continue
        for rel in specialist_details(route, parent, policy):
            if rel in detail_parents or any(rel in paths for paths in stages.values()):
                raise ValueError(f"duplicate detail source: {rel}")
            detail_parents[rel] = parent
            for row in policy["detail_sources"][parent]:
                if stage in policy.get("lookup_only", {}).get(parent, []):
                    continue
                if row.get("focus_knowledge") and row["focus_knowledge"] not in kres["states"]["selected"]:
                    continue
                if row["path"] == rel and stage in row.get("focus_stages", []) and (
                        not row.get("focus_routes") or route in row["focus_routes"]):
                    focus[rel] = row.get("focus_why", "Read the applicable specialist rules before acting.")
            for key in parent_stages:
                stages[key].add(rel)
    excluded_paths = set()
    for eid in kres["states"]["excluded"]:
        excluded_paths.update(ka.entry_paths(ents.get(eid, {})))
    # Default route navigation = L1 libraries only.  L2 stays available (index
    # only) and L3 stays isolated unless the project explicitly selected it.
    knowledge_paths = set()
    for library in policy.get("knowledge_libraries", {}).values():
        if library.get("routes") and route not in library["routes"]:
            continue
        if not library.get("default_navigation", True):
            continue
        knowledge_paths.update(f for f in library["files"] if f not in excluded_paths)
    selected_paths = {}
    for eid in kres["states"]["selected"]:
        for rel in ka.entry_paths(ents.get(eid, {})):
            if rel not in excluded_paths:
                selected_paths[rel] = eid
    knowledge_paths.update(selected_paths)
    navigation = knowledge_browse(route, stage, policy, root=root,
                                  contract=contract_doc, resolved=kres)
    # The artistic method is an applicable focus source, not a gate or full-library load.
    # Surface it in the first-screen reading plan before an open creative task is designed.
    creative = navigation.get("creative_exploration", {})
    if stage == "design" and route in ("dance", "drama") and creative.get("method") in knowledge_paths:
        focus[creative["method"]] = "读取 §5A：从目标观看效果探索、比较和试演；按具体创作问题应用，不设候选配额。"
    for key in ("design", "prompts"):
        stages[key].update(knowledge_paths)
    by_path = {item["path"]: item["why"] for item in files}
    for rel in sorted(set().union(*stages.values())):
        if rel not in by_path:
            by_path[rel] = "阶段参考"
    for rel in policy.get("on_demand", []):
        by_path.setdefault(rel, "按需专业知识：按当前创作问题检索或阅读，不作为阶段必读")
    director = route_director(route)
    plan = {"route": route, "director": director, "stage": stage, "delivery_scope": scope, "platform": platform,
            "declared_scope": scope_info["scope"], "scope_reasons": scope_info["reasons"],
            "current": [], "deferred": [], "on_demand": [], "excluded": []}
    for rel, why in by_path.items():
        applicable = [key for key in STAGES if rel in stages[key]]
        record = {"path": rel, "why": why, "stages": applicable}
        if rel in detail_parents:
            record["detail_for"] = detail_parents[rel]
            record["why"] = "专业原文：按实际任务读取适用条款"
        if rel in platforms.values() and platform["engine"] != "unknown" and rel != platforms[platform["engine"]]:
            bucket = "excluded"
        elif scope == "design_only" and stage == "prompts":
            bucket = "deferred"
        elif scope in ("design_only", "prompts") and set(applicable) <= {"capability", "build", "preflight"}:
            bucket = "deferred"
        elif rel in detail_parents:
            bucket = "on_demand" if stage in applicable else "deferred"
        elif stage in applicable and stage in policy.get("lookup_only", {}).get(rel, []):
            bucket = "on_demand"
            record["bind_source"] = True
            if rel.endswith("/SKILL.md"):
                record["why"] += f"。由 {director} 按需查阅，写回同一母稿"
            if rel == "IMAGE_GEN.md" and route == "drama" and scope == "generate":
                focus[rel] = "存在显式正式视觉资产声明时进入本地通用资产生成并自动登记绑定，用户不查看也不阻断推进"
        elif rel in excluded_paths:
            bucket = "excluded"
            record["knowledge_state"] = "excluded"
            record["why"] = "knowledge_policy 排除或 L3 默认隔离：不得主动加载"
        elif rel in knowledge_paths:
            bucket = "on_demand" if stage in applicable else "deferred"
            if rel in selected_paths:
                record["knowledge_state"] = "selected"
                record["knowledge_entry"] = selected_paths[rel]
                record["why"] = (f"已选知识（{selected_paths[rel]}）：仅在声明的镜头/意图中加载；"
                                 "未声明该知识的镜头不注入")
            else:
                record["knowledge_state"] = "required"
                record["why"] = "当前路线 L1 导演知识：按导演问题检索，不默认全文注入"
        elif rel in policy.get("on_demand", []):
            bucket = "on_demand"
        else:
            bucket = "current" if stage in applicable else "deferred"
        plan[bucket].append(record)
    plan["focus_sources"] = [{"path": row["path"], "why": focus[row["path"]]}
                             for row in plan["on_demand"] if row["path"] in focus]
    plan["knowledge"] = {
        "index": ka.INDEX_REL, "policy": kres["policy"],
        "states": {k: kres["states"][k] for k in ("required", "selected", "available", "excluded")},
        "issues": kres["issues"], "precedence": kres["precedence"],
        "state_note": kres["state_note"],
        "honesty_boundary": kres["honesty_boundary"],
    }
    if stage == "design" and route == "dance" and creative:
        available = {row["path"] for row in plan["on_demand"]} - excluded_paths
        camera = creative.get("camera") or {}
        creative["practice"] = [
            {"path": path, "locator": locator}
            for path, locator in (
                ("skills/dance-choreography/references/composition-workflow.md", "### 从动作发展出舞句"),
                (camera.get("path"), camera.get("locator")),
            ) if path in available]
    if stage in ("design", "prompts") and not (scope == "design_only" and stage == "prompts"):
        plan["knowledge_navigation"] = navigation
        rule = policy["writing_briefs"]
        if rule["entry"] not in kres["states"]["excluded"]:
            source = ka.entry_paths(ents[rule["entry"]])[0]
            if not any(row["path"] == source for row in plan["on_demand"]):
                plan["on_demand"].append({"path": source, "why": "改稿与保留边界，按需查阅"})
            if include_writing:
                plan["writing"] = ka.writing_brief(route, stage, contract=contract_doc)
    return plan


def source_index(plan, root=None):
    """Only applicable primary and focus sources. No registration or presumed understanding."""
    stored = {}
    if root and (Path(root) / RECEIPT_REL).is_file():
        try:
            receipt = json.loads((Path(root) / RECEIPT_REL).read_bytes())
            if receipt.get("route") == plan["route"]:
                stage = receipt["stages"][plan["stage"]]
                stored = {r["path"]: r["sha256"] for group in ("files", "detail_sources")
                          for r in stage.get(group, [])}
        except (KeyError, ValueError, AttributeError, TypeError):
            stored = {}
    rows = []
    for row in plan["current"] + plan.get("focus_sources", []):
        path = row["path"]
        source = (REPO / path).resolve()
        source.relative_to(REPO.resolve())
        data, lines = _normalized(source)
        digest = _sha(data)
        rows.append({"path": path, "sha256": digest, "lines": lines, "bytes": len(data),
                     "state": ("UNREGISTERED" if path not in stored else
                               "UNCHANGED" if stored[path] == digest else "CHANGED")})
    return {"route": plan["route"], "stage": plan["stage"], "director": plan.get("director"),
            "sources": rows, "text_provided": False}


def _outline(lines):
    return list(_heading_index(tuple(lines)))


@lru_cache(maxsize=16)
def _heading_index(lines):
    """Map ATX headings to inclusive source ranges, skipping fenced examples."""
    headings, stack = [], []
    fence = None
    for number, raw in enumerate(lines, 1):
        line = raw.decode("utf8").strip()
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]):
                fence = None
            continue
        marker = re.match(r"`{3,}|~{3,}", line)
        if marker:
            fence = marker.group()
            continue
        match = re.match(r"(#{1,6})\s+(.+)", line)
        if match:
            level = len(match[1])
            while stack and stack[-1][0] >= level:
                stack.pop()[1][1] = number - 1
            entry = [number, len(lines), line]
            stack.append((level, entry))
            headings.append(entry)
    if lines and (not headings or headings[0][0] > 1):
        headings.insert(0, [1, headings[0][0]-1 if headings else len(lines), "正文开头"])
    return tuple(f"{start}-{end} {title}\n".encode() for start, end, title in headings)


def motion_library_index():
    """Exact source ranges shared by retrieval and review; never select choreography."""
    source = "references/source-library/dance-motion-chain-h3-Rev1.14.md"
    catalog = json.loads((REPO / "dance-quality-system/catalogs/provenance.json").read_text(encoding="utf-8"))
    entries = {**catalog["motion-catalog.md"], **catalog["motion-catalog.k.md"]}
    data, _ = _normalized(REPO / source)
    lines = data.splitlines(keepends=True)
    ranges = {}
    for row in _outline(lines):
        span, heading = row.decode().split(" ", 1)
        match = re.match(r"### (\S+)\s", heading)
        if match and match[1] in entries:
            key = match[1]
            if key in ranges:
                raise ValueError(f"duplicate motion anchor: {key}")
            ranges[key] = tuple(map(int, span.split("-")))
    if ranges.keys() != entries.keys():
        raise ValueError("motion catalog and source headings disagree")
    return source, data, lines, entries, ranges


def motion_timing(library, cid):
    """Parse only the selected library section, including time codes beyond the excerpt."""
    import dance_jobs
    _, _, lines, entries, ranges = library
    start, end = ranges[cid]
    return dance_jobs.chain_timing(entries[cid]["name"], b"".join(lines[start-1:end]).decode("utf-8"))


def adopted_motion_sources(composition, *, include_text=False):
    """Project explicit chain references from the authored composition only.

    Candidate IDs and original choreography are not adopted library entries.
    No aesthetic judgement, required adoption count, or proof of comprehension.
    """
    used = {}
    for segment in composition.get("segments", []):
        for motion in segment.get("motions", []):
            cid = motion.get("chain")
            if isinstance(cid, str) and cid:
                used.setdefault(cid, []).append({"segment_id": segment.get("id"),
                                                 "motion_id": motion.get("id")})
    for cid in (composition.get("floor_layer") or {}).get("chains", []):
        if isinstance(cid, str) and cid:
            used.setdefault(cid, []).append({"scope": "floor_layer"})
    if not used:
        return []
    source, _, lines, entries, ranges = motion_library_index()
    result = []
    for cid, locations in sorted(used.items()):
        row = {"chain_id": cid, "path": source, "used_at": locations}
        if cid not in ranges:
            result.append({**row, "state": "UNRESOLVED"})
            continue
        start, end = ranges[cid]
        raw = b"".join(lines[start-1:end])
        row.update(state="AVAILABLE", name=entries[cid]["name"], start_line=start,
                   end_line=end, entry_sha256=_sha(raw))
        if include_text:
            row["text"] = raw.decode("utf-8")
        result.append(row)
    return result


def reading_page(plan, path, start=1, end=None, max_bytes=8192, max_lines=100, cursor=None, *, outline=False, section=None):
    """Read a bounded UTF-8 slice. Cursors bind the normalized file, range and route."""
    allowed = {item["path"] for key in ("current", "on_demand") for item in plan[key]}
    if path not in allowed:
        raise ValueError("path is outside this stage or route")
    source = (REPO / path).resolve()
    source.relative_to(REPO.resolve())
    data, _ = _normalized(source)
    lines = data.splitlines(keepends=True)
    if not 1 <= max_bytes <= 65536 or not 1 <= max_lines <= 1000:
        raise ValueError("max-bytes must be 1..65536 and max-lines 1..1000")
    identity = _sha(data)
    binding = _sha(json.dumps([plan["route"], plan["stage"], path, identity]).encode())
    if section:
        if outline or cursor or start != 1 or end is not None:
            raise ValueError("section conflicts with outline, cursor or range")
        matches = []
        for entry in _outline(lines):
            span, title = entry.decode("utf8").strip().split(" ", 1)
            if title == section or title.lstrip("# ") == section:
                matches.append(tuple(map(int, span.split("-"))))
        if len(matches) != 1:
            raise ValueError("section missing or ambiguous; use --outline and an explicit range")
        start, end = matches[0]
    if outline:
        lines = _outline(lines)
        binding = _sha(("outline:" + binding).encode())
    offset = 0
    if cursor:
        token, line, stop, pos = cursor.split(":")
        if token != binding or start != 1 or end is not None:
            raise ValueError("stale cursor or conflicting range")
        start, end, offset = int(line), int(stop), int(pos)
    end = len(lines) if end is None else end
    if not 1 <= start <= end <= len(lines) or not 0 <= offset < len(lines[start-1]):
        raise ValueError("invalid reading range")
    lines[start-1][:offset].decode("utf8")
    byte_start = sum(len(part) for part in lines[:start-1]) + offset
    # If a complete preceding section fits, leave the next heading for its own page.
    # Long opening sections still use byte-exact cursors, including inside one line.
    cutoff = min(end, start + max_lines - 1)
    if not outline and not offset and path.endswith(".md"):
        consumed = 0
        boundary = None
        for pos in range(start, cutoff + 1):
            if pos > start and lines[pos-1].startswith(b"#") and consumed >= max_bytes // 2:
                boundary = pos - 1
            consumed += len(lines[pos-1])
            if consumed > max_bytes:
                if boundary:
                    cutoff = boundary
                break
    page = bytearray()
    line = start
    while line <= cutoff and len(page) < max_bytes:
        remaining = lines[line-1][offset:]
        chunk = remaining[:max_bytes-len(page)].decode("utf8", errors="ignore").encode("utf8")
        page.extend(chunk)
        if len(chunk) < len(remaining):
            offset += len(chunk)
            break
        offset = 0
        line += 1
    if not page:
        raise ValueError("byte budget cannot fit the next UTF-8 character")
    next_cursor = f"{binding}:{line}:{end}:{offset}" if line <= end else None
    return {"path": path, "sha256": identity, "view": "outline" if outline else "source",
            "total_lines": len(lines), "start_line": start,
            "end_line": line if offset else line-1, "range_end": end, "bytes": len(page),
            "byte_start": None if outline else byte_start,
            "byte_end": None if outline else byte_start + len(page),
            "text": page.decode("utf8"), "next_cursor": next_cursor, "range_complete": not next_cursor,
            "remaining_lines": max(0, end-line+1)}


STAGE_CONTEXT_BYTES = 32768
STAGE_CONTEXT_PAGE_BYTES = 8192


def stage_context(plan, max_bytes=STAGE_CONTEXT_BYTES):
    """Bounded verbatim current-stage context, not a receipt or reading proof.

    Prioritize compact specialist execution cards; reserve a share for every
    other current source. Long files retain exact cursor-based continuation.
    On-demand knowledge is never silently expanded into the packet.
    """
    if not 1 <= max_bytes <= STAGE_CONTEXT_BYTES:
        raise ValueError("stage context byte budget outside supported range")
    items = sorted(plan["current"], key=lambda item: (
        not item["path"].endswith("/SKILL.md"),))
    if len(items) * 4 > max_bytes:
        raise ValueError("stage context budget cannot expose every current source")
    pages = []
    used = 0
    reserve = min(1024, max_bytes // len(items)) if items else 0
    for index, item in enumerate(items):
        left = len(items) - index
        available = max_bytes - used
        # Give execution cards room to finish while preserving a useful
        # minimum for every remaining source. Other sources share the rest.
        share = (available - (left - 1) * reserve
                 if item["path"].endswith("/SKILL.md") else available // left)
        share = min(STAGE_CONTEXT_PAGE_BYTES, share)
        page = reading_page(plan, item["path"], max_bytes=share, max_lines=1000)
        pages.append({**page, "why": item["why"]})
        used += page["bytes"]
    incomplete = [page["path"] for page in pages if not page["range_complete"]]
    return {"route": plan["route"], "stage": plan["stage"],
            "status": "PARTIAL" if incomplete else "COMPLETE",
            "source_byte_budget": max_bytes, "source_bytes": used,
            "source_pages": pages, "incomplete_sources": incomplete,
            "note": "原文来自当前来源合同；PARTIAL 表示须按同路径及 next_cursor 续读。"
                    "COMPLETE 仅指当前核心正文输出完整，不代表已理解或应用；"
                    "专业详情和案例继续按任务读取。原文包本身不代表阅读回执、审核或执行授权。"
            }


def stage_record(root, route, stage, readings=None, *, _fingerprints=None):
    plan = reading_plan(root, route, stage)
    if plan["scope_reasons"] or plan["delivery_scope"] not in SCOPE_ORDER:
        raise ValueError("Declare a consistent project delivery_scope before registering sources: " + "; ".join(plan["scope_reasons"]))
    last = {"design_only": "design", "prompts": "prompts", "build": "build", "generate": "preflight"}[plan["delivery_scope"]]
    if STAGES.index(stage) > STAGES.index(last):
        raise ValueError("stage outside project delivery scope")
    entries, details = [], []
    for item in plan["current"] + [row for row in plan["on_demand"] if row.get("detail_for") or row.get("bind_source")]:
        path = (REPO / item["path"]).resolve()
        path.relative_to(REPO.resolve())
        # Reuse only within one cumulative verification; never cache across commands.
        # Content-producing calls read the actual text and do not use fingerprints.
        if readings is None and _fingerprints is not None and path in _fingerprints:
            digest, lines = _fingerprints[path]
        else:
            data, lines = _normalized(path)
            digest = _sha(data)
            if readings is None and _fingerprints is not None:
                _fingerprints[path] = (digest, lines)
        entry = {"path": item["path"], "sha256": digest, "total_lines": lines}
        if item.get("detail_for") or item.get("bind_source"):
            details.append(entry)
        else:
            entries.append(entry)
            if readings is not None:
                readings.append({**entry, "why": item["why"], "text": data.decode("utf8")})
    record = {"files": entries}
    if details:
        record["detail_sources"] = details
    if stage in ("build", "preflight", "capability"):
        record["engine"] = plan["platform"]["engine"]
    return record


def _identity(route: str, task_type: str) -> dict:
    return {"schema_version": SCHEMA, "route": route, "task_type": task_type,
            "contract_sha256": contract_sha256(),
            "route_contract_sha256": route_contract_sha256(route)}


def _identity_compatible(previous: dict, current: dict) -> bool:
    """A global contract change is migratable only when this route's slice is unchanged."""
    for key in ("schema_version", "route", "task_type"):
        if previous.get(key) != current[key]:
            return False
    if "route_contract_sha256" not in previous:
        return previous.get("contract_sha256") == current["contract_sha256"]
    return previous.get("route_contract_sha256") == current["route_contract_sha256"]


def open_changed(root, route, task_type, through):
    """Refresh registered stages together and deliver changed sources once, before resuming."""
    path = root / RECEIPT_REL
    previous = json.loads(path.read_text(encoding="utf8"))
    identity = _identity(route, task_type)
    if not _identity_compatible(previous, identity):
        raise ValueError("source receipt identity changed; use reading open --stage intake --reset")
    stages = previous["stages"]
    changes, delivered, fingerprints = {}, {}, {}
    for stage in STAGES[:STAGES.index(through)+1]:
        if not stages.get(stage):
            raise ValueError(f"unregistered {stage}: use reading open --stage {stage} first")
        record = stage_record(root, route, stage, _fingerprints=fingerprints)
        if not record["files"]:
            raise ValueError("stage outside project delivery scope")
        if record == stages[stage]:
            continue
        diff = changes[stage] = _record_diff(stages[stage], record)
        for row in record["files"] + record.get("detail_sources", []):
            rel = row["path"]
            if rel not in diff["added"] + diff["modified"] or rel in delivered:
                continue
            data, _ = _normalized(REPO / rel)
            if _sha(data) != row["sha256"]:
                raise ValueError(f"source changed during refresh: {rel}")
            delivered[rel] = {**row, "text": data.decode("utf8")}
        stages[stage] = record
    if changes:
        _atomic_write(path, {**identity, "generated_at": now(), "stages": stages})
    return {"status": "SOURCES_REGISTERED", "changed_stages": changes,
            "readings": list(delivered.values()), "note": "仅登记来源，按变化正文复核适用要求，不证明理解或审核"}


def open_stage(root, route, task_type, stage, *, readings=None, reset=False):
    path = root / RECEIPT_REL
    if reset and stage != "intake":
        raise ValueError("--reset is only valid at intake")
    previous = {} if reset or not path.exists() else json.loads(path.read_text(encoding="utf8"))
    identity = _identity(route, task_type)
    if previous:
        if not isinstance(previous, dict) or not _identity_compatible(previous, identity):
            raise ValueError("source receipt identity changed; use reading open --stage intake --reset")
    stages = previous.get("stages", {})
    if not isinstance(stages, dict):
        raise ValueError("invalid receipt stages; reset at intake")
    record = stage_record(root, route, stage, readings)
    if not record["files"]:
        raise ValueError("stage outside project delivery scope")
    # Preserve unrelated stages; every later check recomputes the cumulative source identities.
    if stages.get(stage) == record and not reset:
        return record
    stages[stage] = record
    _atomic_write(path, {**identity, "generated_at": now(), "stages": stages})
    return record


_SKILL_SOURCE_PREFIXES = ("skills/", "core/", "references/", "templates/", "SCHEMA", "AGENT_")


def _change_kind(path: str) -> str:
    return "skill_source" if str(path).startswith(_SKILL_SOURCE_PREFIXES) else "project_state"


def _record_diff(stored, current) -> dict:
    def index(rec):
        if not isinstance(rec, dict):
            return {}
        rows = list(rec.get("files") or []) + list(rec.get("detail_sources") or [])
        return {row["path"]: row.get("sha256") for row in rows if isinstance(row, dict) and "path" in row}

    old, new = index(stored), index(current)
    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    modified = sorted(p for p in set(old) & set(new) if old[p] != new[p])
    meta = []
    if isinstance(stored, dict) and isinstance(current, dict):
        for key in ("engine",):
            if stored.get(key) != current.get(key):
                meta.append(key)
    kinds: dict[str, list[str]] = {}
    for rel in modified + added + removed:
        kinds.setdefault(_change_kind(rel), []).append(rel)
    requires_reload = any(_change_kind(rel) == "skill_source" for rel in modified + added + removed)
    return {"added": added, "removed": removed, "modified": modified, "meta_changed": meta,
            "changed_kinds": kinds, "requires_source_reload": requires_reload,
            "requires_intake_reset": False}


def issues_through_stage(issues, stage):
    """Slice one cumulative verify_receipt result for an earlier stage.

    Non-stage issues (missing/unparseable receipt) apply to every stage.
    """
    limit = STAGES.index(stage) if stage in STAGES else len(STAGES)
    return [issue for issue in issues
            if issue.get("stage") not in STAGES or STAGES.index(issue["stage"]) <= limit]


def verify_stages(root, route, doc, stage):
    if stage is None:
        scope = reading_plan(root, route, "intake")["delivery_scope"]
        stage = {"design_only": "design", "prompts": "prompts", "build": "build"}.get(scope, "preflight")
    errors = []
    records = doc.get("stages")
    fingerprints = {}
    for key in STAGES[:STAGES.index(stage)+1]:
        current = stage_record(root, route, key, _fingerprints=fingerprints)
        stored = records.get(key) if isinstance(records, dict) else None
        if stored == current and current["files"]:
            continue
        changes = _record_diff(stored, current) if stored else {
            "added": [], "removed": [], "modified": [], "meta_changed": [],
            "changed_kinds": {}, "requires_source_reload": False,
            "requires_intake_reset": False, "stage_not_registered": True,
            "files": [r["path"] for r in current.get("files", [])]}
        if stored:
            reason = f"{key}: sources changed or outside scope"
        else:
            reason = f"{key}: missing or outside scope"
        errors.append({"code": "E_READING_STAGE_STALE" if stored else "E_READING_STAGE_MISSING",
                       "path": RECEIPT_REL.as_posix(), "stage": key, "reason": reason,
                       "changes": changes,
                       "requires_source_reload": changes["requires_source_reload"],
                       "requires_intake_reset": changes["requires_intake_reset"],
                       "action": f'python scripts/h3av.py reading open --project "{root}" --stage {key}'})
    if errors and all(e["code"] == "E_READING_STAGE_STALE" for e in errors):
        for error in errors:
            error["action"] = f'python scripts/h3av.py reading open --project "{root}" --stage {stage} --changed'
    return errors


def verify_receipt(root: str | Path, route: str,
                   task_type: str | None = None, *, stage=None) -> list[dict]:
    """Return current stage-source issues, never infer a legacy/full reading mode."""
    root = Path(root).resolve()
    path = root / RECEIPT_REL
    command = f'python scripts/h3av.py reading open --project "{root}" --stage intake'
    def issue(code, reason, action=None):
        return [{"code": code, "path": RECEIPT_REL.as_posix(), "reason": reason,
                 "action": action or command + " --reset"}]
    if not path.is_file():
        return issue("E_READING_RECEIPT_MISSING", "缺少阶段来源登记；登记不证明理解", command)
    try:
        doc = json.loads(path.read_bytes().decode("utf-8"))
        if not isinstance(doc, dict):
            raise ValueError("expected object")
    except (OSError, ValueError) as exc:
        return issue("E_READING_RECEIPT_PARSE", str(exc))
    current_task_type = task_type or detect_task_type(root, route)
    for key, expected, code in (("schema_version", SCHEMA, "SCHEMA"),
                                ("route", route, "ROUTE"),
                                ("task_type", current_task_type, "TASK_TYPE")):
        if doc.get(key) != expected:
            return issue("E_READING_RECEIPT_" + code, f"{key} differs from current source contract")
    current_contract = contract_sha256()
    if doc.get("contract_sha256") != current_contract:
        route_slice = route_contract_sha256(route)
        stored_slice = doc.get("route_contract_sha256")
        if not stored_slice or stored_slice != route_slice:
            return issue("E_READING_RECEIPT_STALE",
                         "contract_sha256 differs from current source contract for this route")
        # Global contract changed elsewhere; this route's slice is identical, so
        # the registered stage sources remain valid without a reload.
    try:
        return verify_stages(root, route, doc, stage)
    except (ValueError, OSError, AttributeError, TypeError) as exc:
        return issue("E_READING_STAGE_INVALID", str(exc),
                     "Resolve the current delivery_scope and source files, then run task next again.")


EXECUTION_CARD_BYTES = 4096


def stage_execution_card(plan, max_bytes=EXECUTION_CARD_BYTES):
    """First-entry packet: compact execution cards plus a full source index.

    Only core specialist cards (``*/SKILL.md`` among the current sources) are
    included verbatim, bounded by ``max_bytes``.  Everything else stays in the
    index and is fetched explicitly via ``reading page`` or ``reading open --context``.
    """
    if not 256 <= max_bytes <= STAGE_CONTEXT_BYTES:
        raise ValueError("execution card byte budget outside supported range")
    items = list(plan.get("current") or [])
    cards = [item for item in items if str(item.get("path", "")).endswith("/SKILL.md")]
    index = []
    for item in items:
        source = (REPO / item["path"]).resolve()
        source.relative_to(REPO.resolve())
        data, lines = _normalized(source)
        index.append({"path": item["path"], "why": item.get("why", ""),
                      "sha256": _sha(data), "total_lines": lines,
                      "bytes": len(data),
                      "card": item in cards})
    pages = []
    used = 0
    if cards:
        per = max(1, max_bytes // len(cards))
        for item in cards:
            share = min(per, max_bytes - used)
            if share < 128:
                break
            page = reading_page({"route": plan["route"], "stage": plan["stage"],
                                 "current": [item], "on_demand": []},
                                item["path"], max_bytes=share, max_lines=1000)
            pages.append({**page, "why": item.get("why", "")})
            used += page["bytes"]
    return {"status": "EXECUTION_CARD", "route": plan["route"], "stage": plan["stage"],
            "source_byte_budget": max_bytes, "source_bytes": used,
            "required_sections": len(items),
            "execution_cards": pages,
            "incomplete_cards": [p["path"] for p in pages if not p["range_complete"]],
            "sources_index": index,
            "focus_sources": plan.get("focus_sources", []),
            "knowledge_index": "references/KNOWLEDGE_INDEX.md",
            "knowledge_states": {k: (plan.get("knowledge", {}).get("states", {}) or {}).get(k, [])
                                 for k in ("selected", "excluded")},
            "pending_sections": [i["path"] for i in items
                                 if i["path"] not in {p["path"] for p in pages}],
            "note": "首次进入阶段的精简执行卡：仅含核心专业卡正文与当前来源索引。"
                    "其余规则用 reading page 按需读取，或用 reading open --context 获取限预算阶段正文包。"
                    "登记来源不代表已理解或已审核。"}


def reading_status(root, route, task_type=None, stage=None) -> dict:
    """Read-only summary of stage registration against current sources."""
    root = Path(root).resolve()
    path = root / RECEIPT_REL
    resolved_type = task_type or detect_task_type(root, route)
    out = {"status": "READY", "route": route, "stage": stage,
           "receipt": RECEIPT_REL.as_posix(), "required_sections": 0,
           "completed_sections": 0, "pending_sections": [], "changed_sections": []}
    plan = reading_plan(root, route, stage or "design")
    current = stage_record(root, route, stage or "design", _fingerprints={})
    out["required_sections"] = len(current["files"])
    if not path.is_file():
        out["status"] = "NO_RECEIPT"
        out["pending_sections"] = [r["path"] for r in current["files"]]
        return out
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        out["status"] = "UNREADABLE"
        return out
    doc_type = doc.get("task_type")
    issues = verify_receipt(root, route, doc_type, stage=stage)
    stored = (doc.get("stages") or {}).get(stage or "design") if isinstance(doc.get("stages"), dict) else None
    if stored:
        out["completed_sections"] = len(stored.get("files") or [])
    if issues:
        out["status"] = "STALE"
        out["issues"] = issues
        changed = []
        for row in issues:
            changed.extend((row.get("changes") or {}).get("modified", []))
            changed.extend((row.get("changes") or {}).get("added", []))
        out["changed_sections"] = sorted(set(changed))
        out["pending_sections"] = [r["path"] for r in current["files"]
                                   if r["path"] not in {e["path"] for e in (stored or {}).get("files", [])}]
        out["route_contract_unchanged"] = doc_type == resolved_type
    else:
        out["status"] = "READY"
    out["plan_delivery_scope"] = plan.get("delivery_scope")
    out["note"] = ("SOURCES_REGISTERED 只代表来源身份已登记，不证明已理解、应用或审核。"
                   "stage 参数为空时按当前阶段、否则 design 查询。")
    return out


def recovery_pointer(root, route) -> dict:
    """Persist nothing: read the existing project recovery context when available."""
    root = Path(root).resolve()
    out: dict = {"current_stage": None, "next_actions": [], "open_items": [], "active_tasks": []}
    runs = root / "runs"
    if runs.is_dir():
        states = sorted(runs.glob("*/task-state.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for path in states[:3]:
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(doc, dict):
                continue
            row = {"task_id": doc.get("task_id") or path.parent.name,
                   "state": doc.get("state"), "stage": doc.get("stage")}
            out["active_tasks"].append(row)
            if out["current_stage"] is None and row.get("stage"):
                out["current_stage"] = row["stage"]
            if not out["next_actions"] and isinstance(doc.get("next_actions"), list):
                out["next_actions"] = doc["next_actions"]
    manifest = root / "project.manifest.json"
    if manifest.is_file():
        try:
            doc = json.loads(manifest.read_text(encoding="utf-8"))
            out["current_stage"] = out["current_stage"] or doc.get("current_stage")
        except (OSError, ValueError):
            pass
    return out


def reading_resume(root, route, task_type=None, stage=None) -> dict:
    """Context-compaction recovery: task state, source identity summary, changed items.

    Never re-emits full document text; pending reads stay explicit pointers.
    """
    root = Path(root).resolve()
    status = reading_status(root, route, task_type, stage)
    pointer = recovery_pointer(root, route)
    out = {"status": status["status"], "route": route,
           "stage": stage or pointer.get("current_stage") or "design",
           "required_sections": status["required_sections"],
           "completed_sections": status["completed_sections"],
           "pending_sections": status["pending_sections"],
           "changed_sections": status["changed_sections"],
           "task_state": pointer,
           "issues": status.get("issues", []),
           "next": ("登记缺失或失效：运行 reading open --project P --stage STAGE；"
                    "再按需 reading page 读取 pending_sections 中的原文。"
                    if status["status"] != "READY" else
                    "来源登记有效；恢复创作只需按 pending_sections/实际任务读取必要原文，"
                    "无需重复阅读已登记的稳定文档。"),
           "note": "恢复摘要不包含完整规范正文；登记不证明理解或审核。"}
    return out
