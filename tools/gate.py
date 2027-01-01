#!/usr/bin/env python3
"""INTERNAL module - AI and Skills must call scripts/h3av.py instead.

Compatibility wrapper kept for existing workflows and humans:
  python tools/gate.py <project-root>                 # format only (unchanged)
  python tools/gate.py <project-root> --stage design|prompts|build|preflight|auto

Default (no --stage): runs tools/final_format.py and reports the positions of
JSON / field / timecode / label / naming problems. This is NOT a production
gate: it reads no contract, capability registry, plan approval or review status
and writes no state file.

--stage: routes to tools/check_deliverables.py, which executes
core/quality/route-units.json for the current delivery scope (artifact
presence, counts, schema, references, freshness, forbidden files) and writes
task/gate-status.json unless --no-write. See REVIEW_POLICY.md "产物合同层".

Unified public entry with stage gating and repair feedback:
  python scripts/h3av.py inspect|check|build|run --project <root> [--stage S] [--json]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

STAGES = ("design", "prompts", "build", "preflight", "auto")


import importlib
import re

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))
from contract_service import detect_route_source as gate_detect_route
from runtime_paths import read_json
from reading_receipt import detect_task_type as gate_detect_task_type


def load_tool(name):
    if not (REPO / "tools" / f"{name}.py").is_file():
        return None
    return importlib.import_module(name)


GATE_REQUIREMENTS = REPO / "config" / "requirements-gate.txt"
GATE_DEPS = (("jsonschema", "jsonschema"),)


def gate_deps_state() -> dict:
    missing = []
    for module, package in GATE_DEPS:
        try:
            importlib.import_module(module)
        except (ImportError, OSError):
            missing.append(package)
    return {
        "ok": not missing,
        "missing": missing,
        "requirements": str(GATE_REQUIREMENTS),
        "install": f"python -m pip install -r {GATE_REQUIREMENTS}",
    }

GATE_ROUTES = ("dance", "drama", "motion_transfer", "galgame")
GATE_STAGES = ("design", "prompts", "build", "preflight", "final")
GATE_RUNNER = REPO / "runner" / "run_all.py"

# 各路线的设计权威产物与提示词形态（探测用；权威定义在 route-units/v5）
GATE_PLAN_CANDIDATES = {
    "dance": ["task/storyboard.json", "task/segment-plan.json"],
    "drama": ["task/drama/drama-plan.json"],
    "motion_transfer": ["master/transfer-plan.json"],
    "galgame": ["task/galgame/story-master.json"],
}
GATE_PROMPT_PATTERN = {
    "dance": "prompts/seg*.md",
    "drama": "prompts/job*.md",
    "motion_transfer": "prompts/seg*.md",
    "galgame": "prompts/scene*.md",
}

# 每个错误码的修复动作（AI 修复闭环的指令部分）
GATE_ACTIONS = {
    "E_ARTIFACT_MISSING": ("CREATE_MISSING_ARTIFACT", "按 Reason 中的路径补齐该产物"),
    "E_COUNT_MISMATCH": ("ALIGN_PROMPT_COUNT", "按计划声明的数量补齐或删除提示词文件"),
    "E_PROMPT_NAMING": ("RENAME_PROMPTS", "重命名为 jobNN.md（drama 路线禁止 segNN.md）"),
    "E_FRESHNESS": ("RECOMPILE_CONTEXTS", "重新编译派生上下文，绑定当前 plan 哈希"),
    "E_FORBIDDEN_ARTIFACT": ("REMOVE_OR_REQUEST_APPROVAL", "删除该文件，或请求用户批准纳入产物合同"),
    "E_SCHEMA_INVALID": ("FIX_SCHEMA_FIELDS", "按 schema 修正字段后重跑"),
    "E_SCHEMA_UNAVAILABLE": ("INSTALL_GATE_DEPS", "安装 config/requirements-gate.txt 后重跑"),
    "E_SERIES_INCOMPLETE": ("DELIVER_EPISODES", "补齐登记范围内缺失的集，或修正 manifest.status"),
    "E_SERIES_EPISODE": ("DELIVER_EPISODE", "补齐该集 plan+prompts，或把 episodes[].status 改回 planned"),
    "E_CONTEXT_ROUTE": ("ALIGN_ROUTE", "task/creative_context.json 的 route 与当前路线不一致，修正后重跑"),
    "E_CONTEXT_PARSE": ("FIX_JSON", "修复该 JSON 的语法错误"),
    "E_COMPILED_PROMPT_DRIFT": ("REBUILD", "核对母稿中的段顺序、提示词绑定及正文，重新构建再预检"),
    "E_PLAN_PARSE": ("FIX_JSON", "修复该 JSON 的语法错误"),
    "E_DURATION_LIMIT": ("FIX_JOB_DURATION", "按已锁定引擎的单窗上限调整 Job 时长；Tela 超过 single_pass 时声明 windowed_long_video"),
    "E_SHOT_DESIGN_MISSING": ("WRITE_STORYBOARD", "按导演母稿与分镜落最小镜头执行时间轴 task/storyboard.json（storyboard/v2：镜头时间、生成单元、承接），再写提示词；Segment 是生成窗口，不是镜头"),
    "E_SHOT_FIRST_TS": ("FIX_SHOT_SYNTAX", "[Shot 1] 不写时间码；后续镜头用 'At MM:SS.mmm' 写切点"),
    "E_SHOT_SYNTAX": ("FIX_SHOT_SYNTAX", "首个镜头写 [Shot 1]，后续镜头写 [Shot N] At MM:SS.mmm"),
    "E_SHOT_SEQUENCE": ("FIX_SHOT_SYNTAX", "镜头编号从 1 连续递增"),
    "E_SHOT_ORDER": ("FIX_SHOT_SYNTAX", "切点时间码必须严格递增"),
    "E_SHOT_BEYOND": ("FIX_SHOT_SYNTAX", "切点必须落在本段时长内"),
    "E_ASSET_IDENTITY_GAP": ("PRODUCE_ASSETS",
        "h3av assets needs 查看缺口；按角色设计写生图提示词，assets produce 默认自动生成（无需 --authorized），"
        "assets fulfill --approve 登记绑定后重跑。画面内角色不得靠提示词文字描述脸"),
}
GATE_DEFAULT_ACTION = ("FIX_AND_RERUN", "按 Reason 修复后重跑本命令")

GATE_ACTIONS.setdefault(
    "E_GATE_DEPS_MISSING",
    ("INSTALL_GATE_DEPS", "按 Reason 里的命令装齐 gate 依赖后重跑"),
)
GATE_ACTIONS.setdefault(
    "E_MUSIC_ALIGNMENT_FALLBACK",
    ("REALIGN_OR_REVIEW_MUSIC", "当前成片是未校准回退预览；按 run/alignment 记录复核画面或重新对齐后再交付"),
)
GATE_ACTIONS.setdefault(
    "E_MUSIC_DURATION",
    ("REALIGN_MUSIC_TIMELINE", "核验已校准成片或母带的音画时间轴，修正后重新合成"),
)
GATE_ACTIONS.setdefault(
    "GALGAME_RENPY_STATIC_FAILED",
    ("FIX_RENPY_PROJECT", "按 Reason 修正 game/*.rpy 或 task/galgame/assets.json 后重跑 h3av check / h3av galgame check"),
)

NEXT_REPAIR = "REPAIR_AND_RERUN"
NEXT_PROCEED = "PROCEED_TO_NEXT_STAGE"
NEXT_DEPS = "RESOLVE_DEPENDENCIES"
# 空目录不是"缺依赖"：机器要看到的是"这里还没有工程"，否则它会去装依赖而不是建工程。
NEXT_PROJECT = "CREATE_PROJECT"

# 判定一个目录是不是工程：只看工程骨架标志，不看是否合法（合法性交给后面的合同层）。
GATE_PROJECT_MARKERS = ("project.json", "manifest.json", "task", "prompts", "master")


def gate_looks_like_project(root: Path) -> bool:
    return any((root / marker).exists() for marker in GATE_PROJECT_MARKERS)

_GATE_PATH_RE = re.compile(r"(?:task|prompts|master|workflows|project|schemas)[\w/\\.*<>\[\]-]*")

def gate_detect_stage(root: Path, route: str) -> tuple[str, str]:
    """按产物存在链推断建议阶段：design → prompts → preflight。"""
    plan = next((spec for spec in GATE_PLAN_CANDIDATES.get(route, []) if (root / spec).is_file()), None)
    if route == "dance" and plan == "task/storyboard.json":
        if not (root / "task/director-manuscript.md").is_file():
            return "design", "缺少舞蹈导演母稿 task/director-manuscript.md"
    if plan is None:
        return "design", "设计权威产物尚未产出"
    if route == "galgame":
        if (root / "game/script.rpy").is_file():
            return "final", "Ren'Py 剧情脚本 game/script.rpy 已产出，按实际交付范围复核 game/*.rpy、资产与 G10"
        return "prompts", "story-master 已产出，game/script.rpy 待编写"
    from prompt_master import job_bindings
    try:
        bindings = job_bindings(root, route)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        return "design", f"无法解析提示词清单（{plan}）：{exc}"
    if bindings:
        prompts = [root / rel for _, rel in bindings]
        missing = [p.name for p in prompts if not p.is_file()]
        if missing:
            return "prompts", f"缺少 {len(missing)} 份执行提示词：{', '.join(missing[:4])}"
    else:
        pat = GATE_PROMPT_PATTERN.get(route, "prompts/*.md")
        prompts = list((root / "prompts").glob(Path(pat).name))
    if not prompts:
        return "prompts", f"plan 在位（{plan}）但无提示词文件"
    if not (root / "project.json").is_file():
        return "prompts", "提示词在位，工程未编译（下一步是 h3av build）"
    return "preflight", "工程已编译，进入执行前检查"


def _gate_extract_path(detail: str, fallback: str) -> str:
    m = _GATE_PATH_RE.search(detail or "")
    return (m.group(0).rstrip(".,;:") if m else fallback)


GATE_REPAIR_CLASS = {
    "E_SHOT_FIRST_TS": "semantic_preserving",
    "E_SHOT_ORDER": "requires_author",
    "E_FRESHNESS": "deterministic_recompile",
    "E_PROMPT_NAMING": "deterministic_rename",
    "E_PROMPT_SEQUENCE": "deterministic_rename",
}


def _gate_issue_of(code: str, where: str, detail: str) -> dict:
    act, hint = GATE_ACTIONS.get(code, GATE_DEFAULT_ACTION)
    if code == "E_SCHEMA_INVALID" and detail.lstrip().startswith("$"):
        path = detail.split(":", 1)[0].strip()
    elif code == "E_SCHEMA_INVALID":
        path = where
    else:
        path = _gate_extract_path(detail, where)
    return {"code": code, "path": path,
            "reason": detail, "action": f"{act} — {hint}",
            "action_code": act,
            "repair_class": GATE_REPAIR_CLASS.get(code, "requires_author"),
            "validator": "h3av_gate"}


def _gate_not_run(code, where, detail):
    return {"code": code, "path": str(where), "reason": detail,
            "action": "RESTORE_CHECK_AND_RERUN — restore the actual checker/input; do not edit a verdict or hash to bypass it"}


def _drama_asset_gate(root: Path, route: str) -> tuple[list, list]:
    """资产声明/出场缺口只报非阻断建议，是否生图由导演按需决定（文字描述可直接生成）。

    Job 显式绑定的缺失文件（ref_files / ref_assets / runtime_refs / 派生首帧等）由
    build/preflight 的真实文件检查拦截（gen_build_config.validate_refs、
    check_compiled_inputs、entry_preparation 真实物化检查等）。
    只读现有登记，不写文件；探针失败也只降级为提示。"""
    if route != "drama":
        return [], []
    try:
        import asset_requirements
        doc = asset_requirements.summary(root)
    except Exception as exc:
        return [], [f"资产缺口探针未执行（{type(exc).__name__}: {str(exc)[:120]}），不影响文字提示生成；Job 显式绑定的缺失文件仍由真实文件检查拦截"]
    gaps = [g for g in (doc.get("gaps") or []) if isinstance(g, dict)
            and str(g.get("owner_id") or "") not in ("task-root", "task-root-hygiene")]
    if not gaps:
        return [], []
    counts: dict[str, int] = {}
    for g in gaps:
        kind = str(g.get("kind") or "asset")
        counts[kind] = counts.get(kind, 0) + 1
    identity_n = counts.get("character_identity", 0)
    summary = "、".join(f"{k}×{n}" for k, n in sorted(counts.items()))
    return [], [
        f"视觉资产缺口（非阻断建议，不拦截编译与生成）：{summary}"
        + (f"（其中出镜角色身份图缺口 {identity_n} 项）" if identity_n else "")
        + "。是否生成参考图由导演按需决定；Job 明确绑定的缺失文件会由构建/预检真实文件检查拦截。"
    ]


GATE_ACTIONS.setdefault(
    "E_BOUND_MEDIA_MISSING",
    ("BIND_OR_SUPPLY_REAL_MEDIA",
     "补齐已绑定的资产文件，或修改绑定/能力策略；Python 不自动替导演决定创作（不要删除镜头或伪造空文件）"),
)

_BM_GLOBAL_SCOPES = {"all", "全片", "*", "global"}
_BM_NULL_TOKENS = {"", "none", "auto", "default", "off", "false", "null", "无"}
_BM_FRAME_MODES = {"i2va": ("first_frame",), "l2va": ("last_frame",),
                   "fl2va": ("first_frame", "last_frame")}
_BM_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
_BM_AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac")


def _bm_json(path: Path):
    try:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    return {}


def _bm_norm(raw) -> str:
    s = str(raw or "").strip().replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s


def _bm_is_runtime(raw) -> bool:
    return _bm_norm(raw).startswith("runtime_refs/")


def _bm_nonempty(root: Path, raw) -> bool:
    if not isinstance(raw, str) or not raw.strip():
        return False
    try:
        p = Path(raw.strip())
        p = p if p.is_absolute() else root / p
        return p.is_file() and p.stat().st_size > 0
    except OSError:
        return False


def _bm_internal_product(raw, known_ids: set) -> bool:
    norm = _bm_norm(raw)
    m = re.search(r"(?:^|/)segments/([^/]+)\.(?:mp4|mov|webm|mkv)$", norm, re.IGNORECASE)
    return bool(m and m.group(1) in known_ids)


def _bm_scope_list(value) -> list[str]:
    out = []
    items = value if isinstance(value, (list, tuple, set)) else [value]
    for item in items:
        if isinstance(item, str) and item.strip():
            for part in item.split(","):
                if part.strip():
                    out.append(part.strip())
    return out


def _bm_issue(where: str, reason: str, stage: str, job_id=None) -> dict:
    act, hint = GATE_ACTIONS["E_BOUND_MEDIA_MISSING"]
    row = {"code": "E_BOUND_MEDIA_MISSING", "path": str(where), "reason": reason,
           "action": f"{act} — {hint}", "action_code": act,
           "repair_class": "requires_author", "validator": "bound_media_gate",
           "stage": stage}
    if job_id:
        row["job_id"] = job_id
    return row


def _bm_asset_catalog(root: Path, refmap: dict) -> list[dict]:
    rows: list[dict] = []

    def add(rec, kind):
        if isinstance(rec, dict):
            rows.append({"kind": kind, "rec": rec})

    for a in refmap.get("assets") or []:
        add(a, "ref_asset")
    for r in refmap.get("references") or []:
        add(r, "ref_item")
    manifest = _bm_json(root / "assets/manifest.json")
    if isinstance(manifest.get("by_id"), dict):
        for aid, rec in manifest["by_id"].items():
            if isinstance(rec, dict) and not rec.get("asset_id"):
                rec = {**rec, "asset_id": aid}
            add(rec, "manifest")
    for a in manifest.get("assets") or []:
        add(a, "manifest")
    reg = _bm_json(root / "task/common/asset-registry.json")
    for a in reg.get("assets") or []:
        add(a, "registry")
    for bucket in ("characters", "locations", "props"):
        for item in reg.get(bucket) or []:
            if isinstance(item, dict):
                img = item.get("image") if isinstance(item.get("image"), dict) else {}
                merged = dict(item)
                if not merged.get("path") and not merged.get("file"):
                    merged["path"] = img.get("path") or item.get("file")
                add(merged, "registry")
    return rows


def _bm_catalog_files(rec: dict, kind: str) -> list[str]:
    out = []
    keys = ("file", "source", "path") if kind != "ref_item" else ("file",)
    for k in keys:
        v = rec.get(k)
        if isinstance(v, str) and v.strip():
            out.append(v.strip())
            break
    return out


def _bm_resolve_binding(token: str, catalog: list[dict]) -> tuple[bool, list[str]]:
    """Resolve an explicit ID/asset label/character ID to bound file paths (exact ID first)."""
    exact, by_char = [], []
    for row in catalog:
        r = row["rec"]
        ids = {str(r.get(k)).strip() for k in ("asset_id", "id", "label", "reference_id", "reference") if r.get(k)}
        if token in ids:
            exact.append(row)
            continue
        for k in ("character_id", "owner_id"):
            if r.get(k) and str(r[k]).strip() == token:
                by_char.append(row)
                break
    chosen = exact or by_char
    files: list[str] = []
    for row in chosen:
        for f in _bm_catalog_files(row["rec"], row["kind"]):
            if f not in files:
                files.append(f)
    return (bool(chosen), files)


def bound_media_issues(root, route: str, stage: str = "build") -> list[dict]:
    """Hard-check ONLY explicitly declared/bound real media inputs at build/preflight.

    design / prompts never hard-block here. Theoretical asset gaps (state_timeline
    mentions, undeclared scene_views, plain T2VA/Ref2VA without explicit bindings)
    are never flagged. Runtime placeholders (runtime_refs/ and internal ungenerated
    segments/<id>.mp4 products) are produced during the run and are not required on disk.
    """
    if stage not in ("build", "preflight") or route == "galgame":
        return []
    root = Path(root)
    issues: list[dict] = []
    seen: set[tuple] = set()

    def report(where: str, reason: str, job_id=None, dedup_key=None):
        key = dedup_key if dedup_key is not None else (str(where), reason, str(job_id or ""))
        if key in seen:
            return
        seen.add(key)
        issues.append(_bm_issue(where, reason, stage, job_id))

    unit_dicts: dict[str, list[dict]] = {}
    unit_order: list[str] = []
    unit_meta: dict[str, dict] = {}
    unit_where: dict[str, str] = {}

    def add_unit(jid, data, *, where, shot_ids=(), segment_id=None, scene_id=None, prompt_rel=None):
        if not jid:
            return
        jid = str(jid)
        if jid not in unit_dicts:
            unit_dicts[jid] = []
            unit_meta[jid] = {"shot_ids": [], "segment_id": segment_id, "scene_id": scene_id}
            unit_where[jid] = where
            unit_order.append(jid)
        if data and isinstance(data, dict):
            unit_dicts[jid].append(data)
        meta = unit_meta[jid]
        for s in shot_ids or ():
            if s and str(s) not in meta["shot_ids"]:
                meta["shot_ids"].append(str(s))
        if segment_id and not meta.get("segment_id"):
            meta["segment_id"] = segment_id
        if scene_id and not meta.get("scene_id"):
            meta["scene_id"] = scene_id
        if prompt_rel and not meta.get("prompt_rel"):
            meta["prompt_rel"] = str(prompt_rel)

    def add_shots_to_unit(jid, shots):
        for s in shots or []:
            if isinstance(s, dict):
                unit_dicts[str(jid)].append(s)

    drama_plan = _bm_json(root / "task/drama/drama-plan.json")
    board = _bm_json(root / "task/storyboard.json")
    if isinstance(board, dict) and board.get("segments"):
        segs = [s for s in board.get("segments") or [] if isinstance(s, dict)]
        try:
            import dance_jobs
            djobs = dance_jobs.jobs_for_storyboard(board)
            for j in djobs:
                jid = str(j.get("id"))
                sids = j.get("shot_ids") or []
                add_unit(jid, j, where="task/storyboard.json", shot_ids=sids,
                         segment_id=j.get("segment_id"),
                         prompt_rel=j.get("prompt_file") or j.get("prompt_path"))
                add_shots_to_unit(jid, j.get("shots"))
        except Exception:
            for seg in segs:
                jobs = seg.get("jobs") if isinstance(seg.get("jobs"), list) else [seg]
                for jb in jobs:
                    if not isinstance(jb, dict):
                        continue
                    jid = str(jb.get("id") or jb.get("job_id") or seg.get("id") or "")
                    sids = jb.get("shot_ids") or [
                        s.get("id") for s in (jb.get("shots") or [])
                        if isinstance(s, dict) and s.get("id")]
                    add_unit(jid, jb, where="task/storyboard.json", shot_ids=sids,
                             segment_id=seg.get("id"),
                             prompt_rel=jb.get("prompt_file") or jb.get("prompt_path")
                             or seg.get("prompt_file"))
                    add_shots_to_unit(jid, jb.get("shots"))
    if isinstance(drama_plan, dict) and drama_plan.get("scenes"):
        drama_job_index = 0
        for scene in drama_plan.get("scenes") or []:
            if not isinstance(scene, dict):
                continue
            scid = scene.get("scene_id")
            shots_by_id = {str(s.get("shot_id")): s for s in (scene.get("shots") or [])
                           if isinstance(s, dict) and s.get("shot_id")}
            for jb in scene.get("jobs") or []:
                if not isinstance(jb, dict):
                    continue
                drama_job_index += 1
                jid = str(jb.get("job_id") or jb.get("id") or "")
                sids = list(jb.get("shot_refs") or ([jb["shot_id"]] if jb.get("shot_id") else []))
                add_unit(jid, jb, where="task/drama/drama-plan.json", shot_ids=sids,
                         segment_id=scid, scene_id=scid,
                         prompt_rel=jb.get("prompt_path") or jb.get("prompt_file")
                         or f"prompts/job{drama_job_index:02d}.md")
                for sid in sids:
                    if str(sid) in shots_by_id:
                        unit_dicts[jid].append(shots_by_id[str(sid)])
    tplan = _bm_json(root / "master/transfer-plan.json")
    for seg in (tplan.get("segments") or []) if isinstance(tplan, dict) else []:
        if isinstance(seg, dict) and (seg.get("id") or seg.get("segment_id")):
            add_unit(str(seg.get("id") or seg.get("segment_id")), seg,
                     where="master/transfer-plan.json",
                     shot_ids=seg.get("shot_ids") or [], segment_id=seg.get("id"))

    bcfg = _bm_json(root / "task/build-config.json")
    sc_cfg = bcfg.get("scenes") if isinstance(bcfg.get("scenes"), (dict, list)) else None
    global_file_dicts: list[tuple[str, dict]] = []
    if isinstance(sc_cfg, list):
        for item in sc_cfg:
            if isinstance(item, dict) and item.get("id"):
                add_unit(str(item["id"]), item, where="task/build-config.json",
                         shot_ids=item.get("shot_ids") or [])
    elif isinstance(sc_cfg, dict):
        for sid, ov in (sc_cfg.get("overrides") or {}).items():
            if isinstance(ov, dict):
                add_unit(str(sid), ov, where="task/build-config.json",
                         shot_ids=ov.get("shot_ids") or [])
        for item in sc_cfg.get("list") or []:
            if isinstance(item, dict) and item.get("id"):
                add_unit(str(item["id"]), item, where="task/build-config.json",
                         shot_ids=item.get("shot_ids") or [])
        for label, block in (("scenes.defaults", sc_cfg.get("defaults")),
                             ("scenes.derive", sc_cfg.get("derive"))):
            if isinstance(block, dict):
                global_file_dicts.append((f"task/build-config.json ({label})", block))
        for rule in sc_cfg.get("when") or []:
            if isinstance(rule, dict) and isinstance(rule.get("set"), dict):
                global_file_dicts.append(("task/build-config.json (scenes.when.set)", rule["set"]))

    proj = _bm_json(root / "project.json")
    if isinstance(proj.get("scenes"), list):
        for sc in proj["scenes"]:
            if isinstance(sc, dict) and sc.get("id"):
                add_unit(str(sc["id"]), sc, where="project.json",
                         shot_ids=sc.get("shot_ids") or [], segment_id=sc.get("segment_id"))

    refmap = _bm_json(root / "task/reference-map.json")
    if not isinstance(refmap, dict):
        refmap = {}
    per_segment = refmap.get("per_segment") if isinstance(refmap.get("per_segment"), dict) else {}
    for sid in per_segment:
        if str(sid) not in unit_dicts:
            add_unit(str(sid), None, where="task/reference-map.json")

    known_ids = set(unit_dicts.keys())
    known_lower = {k.lower() for k in known_ids}
    for jid, meta in unit_meta.items():
        if meta.get("segment_id"):
            known_ids.add(str(meta["segment_id"]))

    catalog = _bm_asset_catalog(root, refmap)
    refs_by_id = {str(r["id"]): r for r in (refmap.get("references") or [])
                  if isinstance(r, dict) and r.get("id")}
    assets_by_label: dict[str, list[dict]] = {}
    for a in refmap.get("assets") or []:
        if isinstance(a, dict) and a.get("label"):
            assets_by_label.setdefault(str(a["label"]), []).append(a)
    # Picture labels actually declared/bound in reference-map (runtime placeholders count as declared).
    declared_picture_labels: set[int] = set()
    for label in assets_by_label:
        m = re.match(r"<\s*Picture\s*(\d+)\s*>", str(label).strip(), re.I)
        if m:
            declared_picture_labels.add(int(m.group(1)))

    # Asset IDs that the Runner generates itself in the same run are not pre-existing files.
    run_generated_ids = {str(a.get("id") or a.get("asset_id")) for a in (proj.get("assets") or [])
                         if isinstance(a, dict) and (a.get("id") or a.get("asset_id"))}

    def check_path(raw, *, where, label, job_id=None):
        if not isinstance(raw, str) or not raw.strip():
            return
        norm = _bm_norm(raw)
        if _bm_is_runtime(norm):
            return
        if not _bm_nonempty(root, norm):
            abs_p = Path(norm) if Path(norm).is_absolute() else (root / norm)
            report(norm, f"{label}（{where}）绑定的媒体文件缺失或为空：{norm}"
                         f"（解析路径 {abs_p}）。补齐已绑定的资产文件，或修改绑定/能力策略。",
                   job_id, dedup_key=("file", norm, str(job_id or "-"), label))

    def check_video(raw, *, where, job_id=None, allow_internal=True):
        if not isinstance(raw, str) or not raw.strip():
            return
        norm = _bm_norm(raw)
        if _bm_is_runtime(norm):
            return
        if allow_internal and _bm_internal_product(norm, known_ids):
            return
        if not _bm_nonempty(root, norm):
            abs_p = Path(norm) if Path(norm).is_absolute() else (root / norm)
            report(norm, f"{where} 显式绑定的参考/源视频缺失或为空：{norm}（解析路径 {abs_p}）。"
                         "补齐已绑定的资产文件，或修改绑定/能力策略。",
                   job_id, dedup_key=("video", norm, str(job_id or "-")))

    def check_binding_token(tok, *, where, label, job_id=None):
        if isinstance(tok, dict):
            direct = tok.get("file") or tok.get("path") or tok.get("source")
            if isinstance(direct, str) and direct.strip():
                check_path(direct, where=where, label=label, job_id=job_id)
                return
            tok = tok.get("asset_id") or tok.get("id") or tok.get("character_id")
        if not isinstance(tok, str) or not tok.strip():
            return
        tok = tok.strip()
        if tok.lower() in _BM_NULL_TOKENS or _bm_is_runtime(tok):
            return
        norm = _bm_norm(tok)
        if ("/" in norm or "\\" in tok or norm.lower().endswith(_BM_IMAGE_EXTS)):
            check_path(tok, where=where, label=label, job_id=job_id)
            return
        found, files = _bm_resolve_binding(tok, catalog)
        if not found:
            if tok in run_generated_ids:
                return
            report(where, f"{label}（{where}）显式绑定的 ID {tok!r} 在 reference-map / manifest / "
                          "asset-registry 中无映射。补齐绑定映射与真实文件，或修改绑定。",
                   job_id, dedup_key=("unmapped", tok, label, str(job_id or "-")))
            return
        for f in files:
            if not _bm_is_runtime(f):
                check_path(f, where=where, label=f"{label} -> {tok}", job_id=job_id)

    def check_ref_ids(raw_ids, *, where, job_id=None):
        if not isinstance(raw_ids, list):
            return
        for rid in raw_ids:
            if not isinstance(rid, str) or not rid.strip():
                continue
            rid = rid.strip()
            if rid.lower() in _BM_NULL_TOKENS:
                continue
            ref = refs_by_id.get(rid)
            if ref is not None and ref.get("file"):
                check_path(ref["file"], where=where, label=f"reference_ids {rid}",
                           job_id=job_id)
            else:
                check_binding_token(rid, where=where, label=f"reference_ids {rid}",
                                    job_id=job_id)

    def check_holder_files(holder: dict, *, where, job_id=None):
        for f in holder.get("ref_files") or []:
            if isinstance(f, str):
                check_path(f, where=where, label="ref_files", job_id=job_id)
        for key in ("first_frame", "last_frame"):
            v = holder.get(key)
            if isinstance(v, str) and v.strip():
                check_path(v, where=where, label=key, job_id=job_id)
        for vkey in ("video_ref", "guide_video"):
            if holder.get(vkey):
                check_video(holder[vkey], where=where, job_id=job_id)
        if holder.get("video_refs"):
            for v in holder.get("video_refs") or []:
                check_video(v, where=where, job_id=job_id, allow_internal=False)
        ext = holder.get("extend_from")
        if isinstance(ext, str) and ext.strip():
            ext = ext.strip()
            norm = _bm_norm(ext)
            if norm.lower().endswith((".mp4", ".mov", ".webm", ".mkv", ".latent", ".safetensors")) or "/" in norm:
                check_video(norm, where=f"{where} extend_from", job_id=job_id, allow_internal=True)
            elif known_ids and ext not in known_ids and ext.lower() not in known_lower:
                report(where, f"{where} extend_from 绑定的前序段/Job ID {ext!r} 在本工程中无映射。",
                       job_id, dedup_key=("extend", ext, str(job_id or "-")))
        for id_key in ("identity_ref", "character_ref"):
            if id_key in holder and holder[id_key] is not None:
                vals = holder[id_key] if isinstance(holder[id_key], list) else [holder[id_key]]
                for v in vals:
                    check_binding_token(v, where=where, label=id_key, job_id=job_id)
        comp = holder.get("composition") if isinstance(holder.get("composition"), dict) else {}
        for id_key in ("identity_ref", "character_ref"):
            if id_key in comp and comp[id_key] is not None:
                vals = comp[id_key] if isinstance(comp[id_key], list) else [comp[id_key]]
                for v in vals:
                    check_binding_token(v, where=where, label=id_key, job_id=job_id)
        check_ref_ids(holder.get("reference_ids"), where=where, job_id=job_id)
        check_ref_ids(holder.get("reference_asset_ids"), where=where, job_id=job_id)

    for where, block in global_file_dicts:
        for f in block.get("ref_files") or []:
            if isinstance(f, str):
                check_path(f, where=where, label="ref_files")
    if isinstance(bcfg, dict) and bcfg.get("source_video"):
        check_video(bcfg["source_video"], where="task/build-config.json source_video", allow_internal=False)
    if isinstance(proj, dict) and proj.get("source_video"):
        check_video(proj["source_video"], where="project.json source_video", allow_internal=False)

    vr_top = refmap.get("video_ref")
    if isinstance(vr_top, dict):
        raw_v = vr_top.get("path") or vr_top.get("file")
        if raw_v:
            check_video(raw_v, where="task/reference-map.json video_ref")
        elif vr_top.get("asset_id"):
            found, files = _bm_resolve_binding(str(vr_top["asset_id"]), catalog)
            if not found:
                report("task/reference-map.json",
                       f"reference-map.video_ref 的 asset_id={vr_top['asset_id']!r} 在 manifest/reference-map 中无映射。")
            else:
                for f in files:
                    check_video(f, where="task/reference-map.json video_ref")

    derived_rids: dict[str, list[str]] = {}
    if route == "drama" and isinstance(drama_plan, dict) and drama_plan.get("scenes"):
        try:
            import asset_requirements as _areq
            derived_rids = _areq.derive_job_reference_ids(drama_plan, refmap) or {}
        except Exception:
            derived_rids = {}

    proj_gs = proj.get("generation_strategy") if isinstance(proj.get("generation_strategy"), dict) else {}
    proj_default_mode = str(proj_gs.get("mode") or "").strip().lower()

    for jid in unit_order:
        dicts = unit_dicts[jid]
        meta = unit_meta[jid]
        where = unit_where[jid]
        shot_ids = meta["shot_ids"]
        for d in dicts:
            check_holder_files(d, where=where, job_id=jid)

        modes = set()
        for d in dicts:
            if isinstance(d.get("h3_mode"), str) and d["h3_mode"].strip():
                modes.add(d["h3_mode"].strip().lower())
            gs = d.get("generation_strategy") if isinstance(d.get("generation_strategy"), dict) else {}
            if isinstance(gs.get("mode"), str) and gs["mode"].strip():
                modes.add(gs["mode"].strip().lower())
        if not modes and proj_default_mode:
            modes.add(proj_default_mode)
        has_first = any(isinstance(d.get("first_frame"), str) and d["first_frame"].strip()
                        for d in dicts)
        has_last = any(isinstance(d.get("last_frame"), str) and d["last_frame"].strip()
                       for d in dicts)
        kf_sources = {"first": False, "last": False}
        for d in dicts:
            gs = d.get("generation_strategy") if isinstance(d.get("generation_strategy"), dict) else {}
            kf = gs.get("keyframes") if isinstance(gs.get("keyframes"), dict) else {}
            for slot in ("first", "last"):
                spec = kf.get(slot)
                if not isinstance(spec, dict):
                    continue
                fpath = spec.get("file") or spec.get("path")
                if isinstance(fpath, str) and fpath.strip():
                    kf_sources[slot] = True
                    check_path(fpath, where=where, label=f"keyframes.{slot}", job_id=jid)
                elif str(spec.get("source") or "").strip().lower() in (
                        "prev_last_frame", "prev_frame", "runtime", "previous_output"):
                    kf_sources[slot] = True
        for m in sorted(modes & set(_BM_FRAME_MODES.keys())):
            for slot, present in (("first_frame", has_first), ("last_frame", has_last)):
                need = ((slot == "first_frame" and m in ("i2va", "fl2va"))
                        or (slot == "last_frame" and m in ("l2va", "fl2va")))
                if need and not present and not kf_sources["first" if slot == "first_frame" else "last"]:
                    report(where, f"{jid} 声明了生成模式 {m}，但 {slot} 绑定槽位为空，且没有可执行的运行时帧来源。"
                                  f"请在 {slot} 绑定真实存在的非空图片文件，或调整生成模式（由导演决定）。",
                           job_id=jid, dedup_key=("slot", jid, slot))

        ps = per_segment.get(jid)
        if isinstance(ps, dict):
            for spec in ps.get("runtime_refs") or []:
                if isinstance(spec, dict):
                    src_job = str(spec.get("source_job") or "").strip()
                    if src_job and known_ids and src_job not in known_ids:
                        report("task/reference-map.json",
                               f"per_segment[{jid}].runtime_refs 的 source_job={src_job!r} 指向不存在的段/Job ID。",
                               job_id=jid, dedup_key=("rr_src", jid, src_job))
            for lab in ps.get("add") or []:
                if not isinstance(lab, str) or not lab.strip():
                    continue
                lab = lab.strip()
                matched = assets_by_label.get(lab) or [
                    a for a in (refmap.get("assets") or [])
                    if isinstance(a, dict) and a.get("asset_id") and str(a["asset_id"]) == lab]
                if not matched:
                    found, files = _bm_resolve_binding(lab, catalog)
                    if found:
                        for f in files:
                            check_path(f, where="task/reference-map.json",
                                       label=f"per_segment[{jid}].add {lab}", job_id=jid)
                    else:
                        report("task/reference-map.json",
                               f"per_segment[{jid}].add 标签 {lab!r} 在 reference-map.assets 中无映射。",
                               job_id=jid, dedup_key=("add", jid, lab))
                else:
                    for a in matched:
                        raw_f = a.get("source") or a.get("file")
                        if raw_f and not str(a.get("label") or "").lower().startswith("<audio"):
                            check_path(raw_f, where="task/reference-map.json",
                                       label=f"per_segment[{jid}].add {lab}", job_id=jid)
                        elif a.get("asset_id"):
                            found, files = _bm_resolve_binding(str(a["asset_id"]), catalog)
                            if not found or not files:
                                report("task/reference-map.json",
                                       f"per_segment[{jid}].add 资产 {a['asset_id']!r} 无文件映射。",
                                       job_id=jid, dedup_key=("add_nf", jid, str(a["asset_id"])))
                            else:
                                for f in files:
                                    check_path(f, where="task/reference-map.json",
                                               label=f"per_segment[{jid}].add {lab}", job_id=jid)
            inh = ps.get("inherit_from")
            if isinstance(inh, str) and inh.strip() and known_ids and inh.strip() not in known_ids:
                report("task/reference-map.json",
                       f"per_segment[{jid}].inherit_from={inh!r} 指向不存在的段/Job ID。",
                       job_id=jid, dedup_key=("inh", jid, inh))

        for rid in derived_rids.get(jid) or []:
            ref = refs_by_id.get(str(rid))
            if ref is not None and ref.get("file"):
                check_path(ref["file"], where=where,
                           label=f"显式参考绑定 {rid}", job_id=jid)

        # Declared execution dependency: a prompt that references <Picture N>
        # chose that reference capability; at build/preflight every referenced
        # picture slot must map to a declared/bound reference-map asset.
        # Text-only prompts (no <Picture N>) stay non-blocking even without assets.
        prompt_rel = meta.get("prompt_rel")
        if prompt_rel and route in ("dance", "drama"):
            prompt_path = root / prompt_rel
            if prompt_path.is_file():
                try:
                    from h3_rules.prompt_contract import positive_picture_refs
                    prompt_text = prompt_path.read_text(encoding="utf-8-sig")
                    used_pics = sorted(set(positive_picture_refs(prompt_text)))
                except Exception:
                    used_pics = []
                for n in used_pics:
                    if n in declared_picture_labels:
                        continue
                    report(prompt_rel,
                           f"{jid} 的提示词引用了 <Picture {n}>，但工程没有绑定这个图片参考槽"
                           f"（task/reference-map.json 中没有 label=<Picture {n}> 的真实资产）。"
                           "导演若选择用参考图锁定身份/场景/关键帧，请先补齐并经 assets fulfill 绑定真实文件后重跑；"
                           "若改为纯文字描述，请修订提示词移除该引用（Python 不替导演编造槽位或改写正文）。",
                           job_id=jid, dedup_key=("picref", jid, n))

        job_tokens = {jid, f"job:{jid}", *(f"shot:{s}" for s in shot_ids), *shot_ids}
        if meta.get("scene_id"):
            job_tokens.add(f"scene:{meta['scene_id']}")
        if route != "drama":
            for ref in refs_by_id.values():
                f = ref.get("file")
                if not isinstance(f, str) or not f.strip() or _bm_is_runtime(f):
                    continue
                if Path(f).suffix.lower() in _BM_AUDIO_EXTS:
                    continue
                scopes = set(_bm_scope_list(ref.get("scopes")))
                if scopes & job_tokens or scopes & _BM_GLOBAL_SCOPES:
                    check_path(f, where="task/reference-map.json", label=f"references {ref.get('id')}",
                               job_id=jid)
            for a in refmap.get("assets") or []:
                if not isinstance(a, dict) or str(a.get("label") or "").lower().startswith("<audio"):
                    continue
                f = a.get("source") or a.get("file")
                if not isinstance(f, str) or not f.strip() or Path(f).suffix.lower() in _BM_AUDIO_EXTS:
                    continue
                scopes = set(_bm_scope_list(a.get("effective_scope") or a.get("scope")))
                if scopes and (scopes & job_tokens or scopes & _BM_GLOBAL_SCOPES):
                    check_path(f, where="task/reference-map.json",
                               label=f"reference-map.assets {a.get('asset_id') or a.get('label')}",
                               job_id=jid)

    if route in ("dance", "drama"):
        try:
            import entry_preparation as _ep
            for msg in _ep.design_errors(root, route, "build"):
                if isinstance(msg, str) and msg.strip():
                    key = ("ep", msg)
                    if key not in seen:
                        seen.add(key)
                        issues.append({
                            "code": "E_ENTRY_PREPARATION",
                            "path": "task/storyboard.json" if route == "dance" else "task/drama/drama-plan.json",
                            "reason": f"构建/预检入场物化检查未通过：{msg}",
                            "action": "补齐已绑定的派生入场媒体（original_file / prompt_file / image_file）并真实记录 materialization，或修改 entry_preparation 声明；Python 不自动替导演决定创作。",
                            "repair_class": "requires_author",
                            "validator": "entry_preparation",
                            "stage": stage,
                        })
        except Exception:
            pass
    return issues


def _gate_contract_issues(doc, route):
    """Attach registered artifact paths, retaining original check IDs and field pointers."""
    entries = json.loads((REPO / "core/quality/route-units.json").read_text(
        encoding="utf-8"))["routes"][route]["artifact_contract"]
    issues = []
    for row in doc["checks"]:
        if row.get("status") not in ("MISSING", "STALE", "BLOCKED", "FAIL", "NOT_RUN"):
            continue
        aid = row["check_id"]
        entry = entries.get(aid, {})
        detail = row.get("detail", "")
        issue = _gate_issue_of(row.get("code", "E_CONTRACT"), aid, detail)
        issue["artifact_id"] = aid
        if entry.get("path"):
            issue["artifact_path"] = entry["path"]
            if issue["code"] == "E_SCHEMA_INVALID" and detail.lstrip().startswith("$"):
                diagnostic = row.get("diagnostic", {})
                issue.update({k: v for k, v in diagnostic.items() if k != "path"})
                issue["field_path"] = diagnostic.get("path", issue["path"])
                issue["location"] = {"json_path": issue["field_path"]}
                issue["path"] = entry["path"]
        if entry.get("schema"):
            issue["schema_path"] = entry["schema"]
        if entry.get("producer"):
            issue["producer"] = entry["producer"]
        issues.append(issue)
    return issues


def _gate_contract_check(root, route, stage, no_write, *, task_type=None, on_record=None):
    try:
        import check_deliverables
        doc = check_deliverables.evaluate(root, route=route, stage=stage, task_type=task_type, no_write=no_write,
                                          on_record=on_record)
        issues = _gate_contract_issues(doc, route)
        if not doc["checks"] or any(row["status"] == "NOT_RUN" for row in doc["checks"]):
            raise ValueError("contract checker did not complete")
        status = {"CONTRACT_PASS": "PASS", "CONTRACT_BLOCKED": "BLOCKED"}[doc["state"]]
        if status == "BLOCKED" and not issues:
            issues.append(_gate_issue_of("E_CONTRACT", route, "contract blocked without detail"))
        if status == "PASS" and (issues or doc["errors"]):
            raise ValueError("inconsistent contract result")
    except (Exception, SystemExit) as exc:
        detail = str(exc)
        return "NOT_RUN", [_gate_not_run("E_CONTRACT_NOT_RUN", "tools/check_deliverables.py", detail)], [], {"detail": detail}
    advisories = [f"{n.get('code', 'N_?')} {n.get('where', '')}: {n.get('message', '')}".strip()
                  for n in doc.get("notes", [])]
    # Knowledge policy / shot-level authorization: factual contract checks only.
    try:
        import knowledge_architecture as ka
        k_issues = ka.check_project(root, route)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        k_issues = [{"code": "E_KNOWLEDGE_CHECK_ERROR", "path": "core/quality/route-reading-contract.json",
                     "reason": f"knowledge check failed: {exc}",
                     "action": "修复知识注册表/策略数据后重跑 check。",
                     "repair_class": "requires_dependency", "validator": "knowledge_architecture"}]
    if k_issues:
        issues.extend(k_issues)
        if status == "PASS":
            status = "BLOCKED"
    return status, issues, advisories, doc


def _gate_format_check(root):
    issues, lines = [], []
    incomplete = False
    decisions = root / "task/creative_decisions.json"
    import entry_preparation as _ep
    if decisions.is_file() and not _ep.legacy_decisions_active(root):
        decisions = None  # new projects keep seam facts on storyboard/drama-plan
    for name, path in [("FINAL-FORMAT", None), ("CREATIVE-DECISIONS", decisions)]:
        if path and not path.is_file():
            continue
        try:
            import final_format
            result = final_format.collect(root, decisions=path, project=root)
            errors = result["errors"]
            for row in errors:
                issues.append(_gate_issue_of(row["code"], row["check"], f"{row['check']}: {row['detail']}"))
            lines.append(f"{name} FAIL: {len(errors)} error(s)" if errors else f"{name} OK")
        except (Exception, SystemExit) as exc:
            incomplete = True
            issues.append(_gate_not_run("E_FORMAT_NOT_RUN", "tools/final_format.py", f"{name}: {exc}"))
    return ("NOT_RUN" if incomplete else "BLOCKED" if issues else "PASS"), issues, lines



def result(status, route, stage, issues, advisories, hints, next_action, next_stage):
    doc = dict(status=status, route=route, stage=stage, issues=issues, advisories=advisories,
               next_action=next_action)
    if hints:
        doc["hints"] = list(hints)
    if next_stage:
        doc["next_stage"] = next_stage
    return doc


def check_all(root, route):
    """Read-only diagnostics for the declared delivery, never an execution authorization."""
    import reading_receipt as reading
    if not route:
        return check_stage(root, "design")
    try:
        scope = reading.query_scope(reading.delivery_scope(root), require_declared=True)
    except ValueError as exc:
        return result("BLOCKED", route, "all", [_gate_issue_of(
            "E_DELIVERY_SCOPE_CONFLICT", "project.manifest.json", str(exc))], [], [], NEXT_REPAIR, None)
    stages = ["design"]
    if scope != "design_only":
        stages.append("prompts")
    if scope in ("build", "generate"):
        if route != "galgame":
            stages.append("capability")
        stages.append("build")
    if scope == "generate":
        if route != "galgame":
            stages.append("preflight")
        stages.append("final")
    task_type = gate_detect_task_type(root, route) if route != "galgame" else None
    states, issues, notes = {}, {}, []
    format_result = (_gate_format_check(root)
                     if route != "galgame" and any(
                         stage in ("prompts", "build", "preflight", "final") for stage in stages)
                     else None)
    pair = None
    for stage in stages:
        if stage == "capability":
            failures = capability_gate(root)
            report = dict(status="BLOCKED" if failures else "PASS", issues=failures, advisories=[])
        elif stage in ("build", "preflight") and "preflight" in stages:
            if pair is None:
                pair = build_and_preflight(root, route, True, task_type,
                                           format_result=format_result)
            report = next(pair)
        else:
            report = check_stage(root, stage, route=route, task_type=task_type,
                                 no_write=True,
                                 format_result=format_result)
        states[stage] = report["status"]
        notes.extend(report["advisories"])
        for issue in report["issues"]:
            key = tuple(issue.get(k) for k in ("code", "path", "field_path", "reason"))
            affected = issues.setdefault(key, dict(issue, stages=[]))["stages"]
            if stage not in affected:
                affected.append(stage)
    status = next((s for s in ("NOT_RUN", "BLOCKED") if s in states.values()), "PASS")
    return dict(result(status, route, "all", list(issues.values()), list(dict.fromkeys(notes)),
                       ["只读诊断，不签发执行授权"], NEXT_REPAIR if status != "PASS" else NEXT_PROCEED, None),
                stages=states, scope=scope)


def check_stage(root, stage=None, *, route=None, no_write=True, task_type=None,
                format_result=None):
    root = Path(root).resolve()
    route = route or gate_detect_route(root)[0]
    if not route:
        # 没有工程骨架 ≠ 缺依赖。先分辨这两件事，否则 agent 会去装依赖而不是建工程。
        if not gate_looks_like_project(root):
            return result(
                "NOT_RUN", None, stage or "-", [], [],
                [f'还没有工程：python tools/project_cli.py project create "{root}" --template <dance|drama|motion_transfer>'],
                NEXT_PROJECT, None)
        return result("NOT_RUN", None, stage or "-",
                          [], [], ["无法确定路线：请在 manifest/project.json 声明 mode，或用 --route 指定"],
                          NEXT_DEPS, None)
    stage = stage or gate_detect_stage(root, route)[0]

    return _evaluate_stage(root, route, stage, no_write, task_type,
                           format_result=format_result)


def build_and_preflight(root, route, no_write, task_type, *, format_result=None):
    """Consume in order without intervening edits. Only the build contract is shared."""
    records = []
    if format_result is None and route != "galgame":
        format_result = _gate_format_check(root)
    contract = _gate_contract_check(root, route, "build", no_write, task_type=task_type,
                                    on_record=records.append)
    build = _evaluate_stage(root, route, "build", no_write, task_type, contract,
                            format_result=format_result)
    yield build
    if not no_write and build["status"] != "PASS":
        return
    try:
        for record in records:
            record("preflight")
    except Exception as exc:
        contract = ("NOT_RUN", [_gate_not_run("E_CONTRACT_NOT_RUN", "tools/check_deliverables.py",
                                              str(exc))], [], {"detail": str(exc)})
    yield _evaluate_stage(root, route, "preflight", no_write, task_type, contract,
                          format_result=format_result)


def _evaluate_stage(root, route, stage, no_write, task_type, contract=None,
                    format_result=None):
    status, issues, advisories, extra = contract or _gate_contract_check(
        root, route, stage, no_write, task_type=task_type)
    issues = list(issues)
    extra_lines: list = []
    if route == "drama" and stage in ("design", "prompts", "final"):
        from drama_timeline import project_review_targets, review_notes
        targets = project_review_targets(root)
        if targets:
            advisories.extend(review_notes(targets))
    if route == "drama" and stage in ("prompts", "build", "preflight"):
        _, asset_advisories = _drama_asset_gate(root, route)
        advisories = list(advisories) + asset_advisories
    if route != "galgame" and stage in ("build", "preflight"):
        bm_issues = bound_media_issues(root, route, stage)
        if bm_issues:
            seen = {(i.get("code"), i.get("reason")) for i in issues if isinstance(i, dict)}
            fresh = [i for i in bm_issues if (i.get("code"), i.get("reason")) not in seen]
            if fresh:
                issues = list(issues) + fresh
                status = "BLOCKED"
    if isinstance(extra, dict) and extra.get("detail"):
        extra_lines.append(f"contract layer: {extra['detail']}")
    if route in ("dance", "drama", "motion_transfer"):
        if stage in ("preflight", "final") and (root / "project.json").is_file():
            import check_deliverables as cd
            compiled = cd.Result()
            cd.check_compiled_inputs(root, route, compiled)
            if compiled.errors:
                issues.extend(_gate_issue_of(e["code"], "project.json", e["detail"])
                              for e in compiled.errors)
                if status == "PASS":
                    status = "BLOCKED"
        if stage == "preflight" and route in ("dance", "drama", "motion_transfer"):
            # preflight checks technical capability environment/config and execution receipts.
            cap_issues = capability_gate(root)
            if cap_issues:
                for detail in cap_issues:
                    if isinstance(detail, dict):
                        issues.append(detail)
                    else:
                        issues.append(_gate_issue_of(
                            "E_CAPABILITY_PREFLIGHT", "task/build-config.json", str(detail)))
                status = "BLOCKED"
        if stage in ("preflight", "final") and (root / ".run_state.json").is_file():
            # 上游重跑后，下游在再次运行前不会自己发现已过期；按运行记录核对。
            from run_dependencies import describe, load_state_checked, stale_units
            state_doc, state_error = load_state_checked(root)
            known_units = _known_scene_ids(root)
            if state_error:
                if stage == "final":
                    issues = list(issues) + [_gate_issue_of("E_DEPENDENCY_STATE_CORRUPT", ".run_state.json",
                        state_error + "；不能把损坏的依赖记录当作没有依赖，先修复或重新完整运行再交付。")]
                    status = "BLOCKED"
                else:
                    advisories.append(state_error + "；依赖是否过期无法验证，交付前须修复或完整重跑。")
            else:
                stale = stale_units(state_doc, root, known_units)
                if stale:
                    names = "、".join(describe(stale))
                    if stage == "final":
                        issues = list(issues) + [_gate_issue_of("E_DEPENDENCY_STALE", ".run_state.json",
                            "这些段仍是用旧上游产物生成的，不能与新画面一起交付：" + names
                            + "。先运行它们或全段运行，再合成。")]
                        status = "BLOCKED"
                    else:
                        advisories.append("上游已变化，下列段需要重新生成（纳入运行范围才会更新）：" + names)
        if stage == "final":
            from run_dependencies import verified_delivery
            last_path = root / "task/last-run.json"
            last = read_json(last_path, encoding="utf-8-sig") if last_path.is_file() else {}
            delivery = last.get("delivery") if isinstance(last, dict) else None
            cfg = read_json(root / "project.json", encoding="utf-8-sig")
            movie = None
            if isinstance(delivery, dict) and delivery.get("scope") == "partial":
                issues = list(issues) + [_gate_issue_of("E_PARTIAL_DELIVERY", "task/last-run.json",
                    "最近只运行部分段，旧合并文件不能证明全片已更新。清除段范围后全段复核并合成。")]
                status = "BLOCKED"
            elif last_path.is_file() or (root / "project.json").is_file():
                movie = verified_delivery(root, cfg, delivery)
                if movie is None:
                    issues = list(issues) + [_gate_issue_of("E_DELIVERY_STALE", "task/last-run.json",
                        "全片交付记录与当前段序、段数、合并路径或文件摘要不符，核对运行状态并完成全段合成。")]
                    status = "BLOCKED"
            if route == "dance" and movie is not None:
                import dance_singing
                summary = (delivery.get("audio_alignment")
                           if isinstance(delivery, dict) else None)
                try:
                    dance_singing.check_music_duration(cfg, movie, delivery=delivery, root=root)
                except dance_singing.MusicAlignmentFallbackError as exc:
                    issues = list(issues) + [
                        _gate_issue_of("E_MUSIC_ALIGNMENT_FALLBACK", str(movie), str(exc))]
                    status = "BLOCKED"
                except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
                    issues = list(issues) + [_gate_issue_of("E_MUSIC_DURATION", str(movie), str(exc))]
                    status = "BLOCKED"
                else:
                    if (dance_singing._alignment_is_verified(summary)
                            and summary.get("visual_review_jobs")):
                        advisories.append(
                            "Job 音频校准已完成，但下列 Job 处于需画面复核的变速或节拍歧义区间："
                            + "、".join(str(x) for x in summary["visual_review_jobs"]))
        if stage in ("design", "prompts") and (root / "task/build-config.json").is_file():
            import gen_build_config as gen
            cfg = read_json(root / "task/build-config.json") or {}
            try:
                gen.apply_output_defaults(cfg, {}, [])
                output = gen.output_contract(cfg)
                extra_lines.append("写词前输出核对 " + json.dumps(output, ensure_ascii=False))
            except (ValueError, gen.GenError) as exc:
                issues = list(issues) + [_gate_issue_of("E_OUTPUT_CONTRACT", "task/build-config.json", str(exc))]
                status = "BLOCKED"
    if status == "NOT_RUN" and not gate_deps_state()["ok"]:
        deps = gate_deps_state()
        extra_lines.append(f"install gate deps: {deps['install']}")
        issues = list(issues) + [_gate_issue_of(
            "E_GATE_DEPS_MISSING", "gate-deps",
            f"缺门禁依赖 {', '.join(deps['missing'])}，合同层无法运行：{deps['install']}")]

    if route != "galgame" and stage in ("prompts", "build", "preflight", "final"):
        fs, fi, flines = format_result if format_result is not None else _gate_format_check(root)
        issues += fi
        extra_lines += flines
        if fs == "NOT_RUN":
            status = "NOT_RUN"
        elif fs == "BLOCKED" and status == "PASS":
            status = "BLOCKED"

    if route != "galgame" and stage == "build":
        extra_lines.append(
            "覆盖范围：check --stage build 只核对构建产物合同/哈希，不等于编译图拓扑已通过；"
            "真实图接线与双音轨绑定由 `h3av build` 的 check_compiled 及 Runner preflight 校验。"
            "执行 build 前先跑 `h3av diagnose --project <工程> --stage build`。")
    next_action = NEXT_PROCEED if status == "PASS" and not issues else NEXT_REPAIR
    if status == "NOT_RUN":
        next_action = NEXT_DEPS
    next_stage = None
    if status == "PASS" and stage != "final":
        if route == "galgame":
            next_stage = {"design": "prompts", "prompts": "build", "build": "final", "preflight": "final"}[stage]
        else:
            idx = GATE_STAGES.index(stage)
            next_stage = GATE_STAGES[idx + 1] if idx + 1 < len(GATE_STAGES) else "run"
    return result(status, route, stage, issues, advisories, extra_lines,
                      next_action, next_stage)


def _known_scene_ids(root):
    """Use compiled IDs first. Build config may describe a list, not an ID map."""
    for rel in ("project.json", "task/build-config.json"):
        doc = read_json(root / rel, encoding="utf-8-sig")
        scenes = doc.get("scenes") if isinstance(doc, dict) else None
        if isinstance(scenes, dict):
            if "from" not in scenes and "list" not in scenes:
                return set(scenes)
            scenes = scenes.get("list")
        if isinstance(scenes, list):
            return {str(s["id"]) for s in scenes if isinstance(s, dict) and s.get("id")}
    return None


def engine_policy_guard(root: Path) -> dict:
    """执行许可：engine-policy 说这个引擎此刻还能不能干活。

    没有这一层，converge/retired 只是文档状态，build/run 照样能起旧引擎。
    """
    mod = load_tool("engine_retire_gate")
    if mod is None:
        # 门禁模块缺失：未声明额外退役策略的工程按 parallel 走；
        # 但工程已经写了 engine-policy.json 时不能盲跑——读不懂策略就等于不能证明许可。
        if (root / "engine-policy.json").is_file():
            return {"allowed": False, "code": "E_ENGINE_POLICY_INVALID",
                    "reason": "工程声明了 engine-policy.json，但 engine_retire_gate 不可用，无法确认许可",
                    "action": "恢复 tools/engine_retire_gate.py 并重新核对策略"}
        return {"allowed": True, "code": "N_GUARD_UNAVAILABLE",
                "reason": "未声明 engine-policy，按 parallel 放行", "action": ""}
    return mod.enforce(root)


def forwarded_args(args):
    # argparse.REMAINDER retains the option separator.
    return args[1:] if args[:1] == ["--"] else args


def _execution_scope_issues(root: Path, required: str) -> list[dict]:
    try:
        import reading_receipt as reading
        reading.require_scope(root, required)
        return []
    except Exception as exc:
        return [{"code": "E_DELIVERY_SCOPE_BLOCKED", "path": "project.manifest.json",
                 "reason": str(exc),
                 "action": "Confirm the intended delivery scope and reconcile existing declarations; "
                           "scope alone is not execution authorization."}]


def _run_preflight_child(cmd, *, cwd, env, timeout):
    """Run a preflight child with captured output, timeout and process-tree cleanup."""
    kwargs = dict(cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                  text=True, encoding="utf-8", errors="replace")
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True
    import runtime_paths
    proc = subprocess.Popen(cmd, **kwargs)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        runtime_paths.terminate_process_tree(proc)
        try:
            proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
        raise
    return proc.returncode, out or "", err or ""


def capability_gate(root: Path, *, runtime: bool = False, config: str = "project.json") -> list[dict]:
    """Technical capability environment / graph / execution-input check (never decision JSON presence)."""
    try:
        import capability_decision as cd
        errors = cd.verify_receipt(root, config) if runtime else cd.verify(root)
    except Exception as exc:
        errors = [f"能力技术检查器异常：{exc}"]
    default_path = config if runtime else "task/build-config.json"
    issues: list[dict] = []
    for item in errors:
        if isinstance(item, dict):
            code = str(item.get("code") or "E_CAPABILITY_TECHNICAL_BLOCKED")
            message = str(item.get("message") or item.get("reason") or item).replace("DICI 硬要求未满足", "能力技术检查未通过")
            where = str(item.get("path") or (config if "receipt" in code.lower() or "receipt" in message.lower() else default_path))
        else:
            code = "E_CAPABILITY_TECHNICAL_BLOCKED"
            message = str(item).replace("DICI 硬要求未满足", "能力技术检查未通过").replace(
                "task/capability-decisions.json", default_path)
            where = config if ("receipt" in message.lower() or "project.json" in message) and runtime else default_path
        issue = _gate_issue_of(code, where, f"能力技术检查未通过：{message}")
        issue["path"] = where
        issue["action_code"] = "FIX_TECHNICAL_INPUTS"
        issue["action"] = ("FIX_TECHNICAL_INPUTS — 按技术原因修复引擎/工作流/输入或真实编译回执后重跑"
                           "（派生文件与哈希由编译器自动刷新，勿手改决策 JSON 或哈希）")
        issues.append(issue)
    return issues


def build_project(root, *, route=None, extra=(), preflight_only=False, timeout=None, notify=None):
    root = Path(root).resolve()
    route = route or gate_detect_route(root)[0]
    if not route:
        return result("NOT_RUN", None, "build", [], [], ["无法确定路线"], NEXT_DEPS, None)
    if route == "galgame":
        return result("NOT_RUN", route, "build", [], [],
                          ["galgame 路线不出 H3 视频工程，不使用 build/run；Ren'Py 工程用 `h3av galgame lint` / `h3av galgame build` / `h3av galgame run`"],
                          NEXT_DEPS, None)
    scope_issues = _execution_scope_issues(root, "build")
    if scope_issues:
        return result("BLOCKED", route, "build", scope_issues, [], [], NEXT_REPAIR, None)
    guard = engine_policy_guard(root)
    if not guard["allowed"]:
        return result("BLOCKED", route, "build",
                          [{"code": guard["code"], "path": "engine-policy.json",
                            "reason": guard["reason"], "action": guard["action"]}],
                          [], [f"BUILD_REFUSED: {guard['reason']}"], NEXT_REPAIR, None)
    cap_issues = capability_gate(root) if route in ("dance", "drama", "motion_transfer") else []
    if cap_issues:
        return result("BLOCKED", route, "build", cap_issues, [],
                          ["BUILD_REFUSED: 能力技术检查未通过，拒绝编译"], NEXT_REPAIR, None)
    bm_issues = bound_media_issues(root, route, "build")
    if bm_issues:
        return result("BLOCKED", route, "build", bm_issues, [],
                      ["BUILD_REFUSED: 显式绑定的媒体文件缺失/为空或绑定无映射；补齐已绑定文件或修改绑定"], NEXT_REPAIR, None)
    status, issues, advisories, _ = _gate_contract_check(
        root, route, "prompts", bool(preflight_only
                                    or "--dry-run" in forwarded_args(extra)))
    if status != "PASS":
        return result(status if status != "PASS" else "BLOCKED", route, "build",
                          issues, advisories,
                          ["BUILD_REFUSED: prompts 阶段门禁未通过，拒绝编译"], NEXT_REPAIR, None)
    # 资产声明缺口仅作非阻断建议；显式绑定的缺失文件由后续真实文件检查拦截。
    _, asset_advisories = _drama_asset_gate(root, route)
    advisories = advisories + asset_advisories
    build_py = REPO / "templates" / "build.py"
    if not build_py.is_file():
        return result("BLOCKED", route, "build",
                          [_gate_issue_of("E_ARTIFACT_MISSING", "templates/build.py",
                                          "Skillpack 共享构建器 templates/build.py 缺失")],
                          advisories, [], NEXT_REPAIR, None)
    if preflight_only:
        return result("PASS", route, "build", [], advisories,
                          ["仅验证编译条件"], NEXT_PROCEED, None)
    # Build must consume the current authoritative snapshot. Refresh derived build-config fields
    # (segment timing/postprocess trim budgets/audio cuts/prompt paths) before task/build.py runs,
    # so a storyboard or cuts_manifest update cannot leave stale trim plans or execution receipts.
    if route in ("dance", "drama", "motion_transfer") and (root / "task/build-config.json").is_file():
        import gen_build_config as gen
        try:
            gen.generate(root, write=True)
        except (gen.GenError, OSError, ValueError, KeyError, TypeError) as exc:
            return result("BLOCKED", route, "build",
                          [_gate_issue_of("E_BUILD_CONFIG_REFRESH", "task/build-config.json",
                                          f"无法从当前权威快照刷新构建配置：{exc}")],
                          advisories, ["BUILD_REFUSED: 构建配置派生失败，拒绝用旧配置编译"],
                          NEXT_REPAIR, None)
    if notify:
        notify("BUILDING", route, [])
    build_args = forwarded_args(extra)
    cmd = [sys.executable, "-I", "-X", "utf8", str(build_py),
           "--project-root", str(root), *build_args]
    env = {**os.environ, "H3_SKILLPACK_ROOT": str(REPO), "H3AV_PROJECT_ROOT": str(root)}
    try:
        if timeout is None:
            code = subprocess.run(cmd, cwd=root, env=env).returncode
            detail = ""
        else:
            code, out, err = _run_preflight_child(cmd, cwd=root, env=env, timeout=timeout)
            detail = (out + err)[-1600:]
    except (OSError, subprocess.TimeoutExpired) as exc:
        code, detail = 1, str(exc)
    if code:
        issue = _gate_issue_of("E_BUILD_FAILED", "templates/build.py", detail or f"exit {code}")
        return dict(result("BLOCKED", route, "build", [issue], advisories, [], NEXT_REPAIR, None), exit_code=code)
    if code == 0 and route in ("dance", "drama", "motion_transfer") and "--dry-run" not in build_args:
        issues = capability_gate(root, runtime=True)
        if issues:
            return result("BLOCKED", route, "build", issues, [],
                              ["BUILD_REFUSED: 执行回执或编译图输入技术检查未通过"], NEXT_REPAIR, None)
    return result("PASS", route, "build", [], advisories, [], NEXT_PROCEED, None)


def _spawn_detached_runner(root, cmd, env):
    """以系统级 detached 进程启动 Runner，返回 pid；日志写工程根 run.log。

    不依赖 agent 工具是否支持后台任务，也不受当前会话轮次结束影响。
    """
    root = Path(root).resolve()
    log = root / "run.log"
    kwargs = dict(cwd=str(root), env=env, stdin=subprocess.DEVNULL, close_fds=True)
    if os.name == "nt":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        kwargs["creationflags"] = flags
    else:
        kwargs["start_new_session"] = True
    handle = open(log, "ab")
    try:
        kwargs["stdout"] = handle
        kwargs["stderr"] = subprocess.STDOUT
        proc = subprocess.Popen(cmd, **kwargs)
    finally:
        handle.close()
    try:
        (root / "run.pid").write_text(str(proc.pid), encoding="ascii")
    except OSError:
        pass
    return proc.pid


def run_project(root, *, route=None, extra=(), preflight_only=False, prepare_only=False,
                timeout=None, notify=None, human=False, detach=False):
    root = Path(root).resolve()
    route = route or gate_detect_route(root)[0]
    if not route:
        return result("NOT_RUN", None, "preflight", [], [], ["无法确定路线"], NEXT_DEPS, None)
    if route == "galgame":
        return result("NOT_RUN", route, "preflight", [], [],
                          ["galgame 路线不使用视频 Runner；用 `h3av galgame lint` 检查、`h3av galgame run` 启动 Ren'Py 工程"], NEXT_DEPS, None)
    scope_issues = _execution_scope_issues(root, "generate")
    if scope_issues:
        return result("BLOCKED", route, "preflight", scope_issues, [], [], NEXT_REPAIR, None)
    guard = engine_policy_guard(root)
    if not guard["allowed"]:
        return result("BLOCKED", route, "preflight",
                          [{"code": guard["code"], "path": "engine-policy.json",
                            "reason": guard["reason"], "action": guard["action"]}],
                          [], [f"RUN_REFUSED: {guard['reason']}"], NEXT_REPAIR, None)
    import describe_generation
    runner_args = forwarded_args(extra)
    detach = bool(detach or "--detach" in runner_args)
    runner_args = [x for x in runner_args if x != "--detach"]
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--config")
    selected, _ = parser.parse_known_args(runner_args)
    config = selected.config or describe_generation.default_config(root)
    if not selected.config and config != "project.json":
        runner_args = [*runner_args, "--config", config]
    if config != "project.json":
        view = describe_generation.read_json(root / config)
        if not isinstance(view, dict) or not view or view.get("mode", route) != route:
            return result("BLOCKED", route, "preflight",
                              [_gate_issue_of("E_CONFIG_VIEW", config, "所选配置不可读或业务路线不一致")],
                              [], [], NEXT_REPAIR, None)
    cap_issues = capability_gate(root, runtime=True, config=config) if route in ("dance", "drama", "motion_transfer") else []
    if cap_issues:
        return result("BLOCKED", route, "preflight", cap_issues, [],
                          ["RUN_REFUSED: 能力技术检查未通过，拒绝执行"], NEXT_REPAIR, None)
    bm_issues = bound_media_issues(root, route, "preflight")
    if bm_issues:
        return result("BLOCKED", route, "preflight", bm_issues, [],
                      ["RUN_REFUSED: 显式绑定的媒体文件缺失/为空或绑定无映射；补齐已绑定文件或修改绑定"], NEXT_REPAIR, None)
    # 资产声明缺口仅作非阻断建议，不阻断预检/执行。
    _, asset_advisories = _drama_asset_gate(root, route)
    readonly = bool(preflight_only or "--check" in runner_args)
    status, issues, advisories, _ = _gate_contract_check(root, route, "preflight", readonly or prepare_only)
    advisories = list(advisories) + asset_advisories
    extra: list = []
    fs, fi, flines = _gate_format_check(root)
    issues += fi
    extra += flines
    if status != "PASS" or fs != "PASS" or issues:
        state = "NOT_RUN" if "NOT_RUN" in (status, fs) else "BLOCKED"
        return result(state, route, "preflight", issues, advisories,
                          extra + (["RUN_REFUSED: 执行前门禁未通过"] if human else []),
                          NEXT_REPAIR, None)
    shared_runner = REPO / "runner" / "run_all.py"
    if not shared_runner.is_file():
        return result("BLOCKED", route, "preflight",
                          [_gate_issue_of("E_PROJECT_RUNNER_MISSING", "runner/run_all.py",
                                          "Skillpack 共享 Runner runner/run_all.py 缺失")],
                          [], ["RUN_REFUSED: 恢复 runner/run_all.py 后重试"], NEXT_REPAIR, None)
    try:
        _, _, plan = describe_generation.resolve_launch(root, config, runner_args)
    except ValueError as exc:
        return result("BLOCKED", route, "preflight",
                          [_gate_issue_of("E_LAUNCH_ARGUMENT", config, str(exc))],
                          [], [], NEXT_REPAIR, None)
    summary = [f"执行配置 {config}", *describe_generation.launch_summary(plan)]
    if (root / "task/capability-requests.json").is_file():
        report = describe_generation.read_json(root / "task/capability-resolution.json")
        for item in report.get("requests", []):
            implementation = (item.get("selected") or {}).get("implementation_id") or "未选定"
            summary.append(f"{item['capability_id']} → {implementation} · {item['outcome']}")
    import runtime_paths
    try:
        env_state = runtime_paths.execution_environment(root, prepare=not readonly, root=REPO)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        return result("NOT_RUN", route, "preflight", [], advisories, [str(exc)], NEXT_DEPS, None)
    if not env_state["ok"]:
        return result("NOT_RUN", route, "preflight", [], advisories,
                          ["E_EXECUTION_ENVIRONMENT: " + env_state["detail"]], NEXT_DEPS, None)
    summary += ["生成解释器：" + subprocess.list2cmdline(env_state["python"])]
    if preflight_only or prepare_only:
        # Preflight PASS 必须覆盖真实启动条件：调用工程内 Runner 的 --check
        # （含模型路径、参考槽位绑定、双音轨与 Dry Compile），但不启动服务、不提交任务。
        # 显式内部标记声明入口所有权：Runner 仍执行自身运行时合同与 Dry Compile，
        # 但不再反向回调 h3av 公共 CLI。
        check_env = {**os.environ, "H3_SKILLPACK_ROOT": str(REPO), "H3AV_PROJECT_ROOT": str(root),
                     "H3AV_DRY_COMPILE": "1"}
        check_args = list(runner_args)
        if "--_h3av-preflighted" not in check_args:
            check_args = ["--_h3av-preflighted", *check_args]
        if "--check" not in check_args:
            check_args = ["--check", *check_args]
        check_cmd = [*env_state["python"], "-I", "-X", "utf8", str(shared_runner),
                     "--project-root", str(root), *check_args]
        timeout = min(timeout, runtime_paths.preflight_timeout()) if timeout else runtime_paths.preflight_timeout()
        try:
            proc_rc, proc_stdout, proc_stderr = _run_preflight_child(
                check_cmd, cwd=root, env=check_env, timeout=timeout)
        except subprocess.TimeoutExpired:
            return result("BLOCKED", route, "preflight", [{
                "code": "E_PREFLIGHT_TIMEOUT", "path": "run_all.py --check",
                "reason": f"Runner --check 超过 {timeout:g}s 未结束；已终止子进程树",
                "action": "查看日志定位卡点后重跑预检"}], [], [], "NEXT_REPAIR", None)
        combined = ((proc_stdout or "") + "\n" + (proc_stderr or "")).strip().splitlines()
        if proc_rc != 0:
            tail = [ln for ln in combined if ln.strip()][-12:]
            return result("BLOCKED", route, "preflight", [{
                "code": "E_PREFLIGHT_RUNNER_CHECK", "path": "run_all.py --check",
                "reason": "\n".join(tail), "action": "按 Dry Compile / 预检错误修复后重跑"}],
                [], [], "NEXT_REPAIR", None)
        dry_lines = [ln for ln in combined if "Dry Compile OK" in ln]
        return result("PASS", route, "preflight", [], advisories,
                          summary + dry_lines + [
                              "已完成离线预检与 Dry Compile；未启动引擎、未验证实时服务/显存，未提交任务"],
                          NEXT_PROCEED, None)
    if notify:
        notify("RUNNING", route, summary)
    cmd = [*env_state["python"], "-I", "-X", "utf8", str(shared_runner),
           "--project-root", str(root), *runner_args]
    own_engine = (os.environ.get("H3AV_TASK_OWN_ENGINE") == "1"
                  and (REPO / "templates" / "start_gen.ps1").is_file()
                  and not any(str(x) == "--base-url" or str(x).startswith("--base-url=")
                              for x in runner_args))
    shell = None
    if own_engine:
        # Detached Agent task: the worker owns a private engine process tree inside
        # its own detached session, so AI query timeouts never stop ComfyUI/Tela.
        import shutil
        shell = shutil.which("powershell") or shutil.which("pwsh")
        if shell:
            launch = [shell, "-NoProfile", "-ExecutionPolicy", "Bypass",
                      "-File", str(REPO / "templates" / "start_gen.ps1"),
                      "--project-root", str(root), *runner_args]
            if detach and "--detach" not in launch:
                launch.append("--detach")
            cmd = launch
    env = {**os.environ, "H3_SKILLPACK_ROOT": str(REPO), "H3AV_PROJECT_ROOT": str(root)}
    if detach and not readonly:
        if own_engine and shell:
            code = subprocess.run(cmd, cwd=root, env=env).returncode
            if code:
                return dict(result("BLOCKED", route, "preflight", [], advisories,
                                   [f"detached 启动器退出码 {code}"], NEXT_REPAIR, None), exit_code=code)
            return dict(result("PASS", route, "preflight", [], advisories,
                               summary + [f"已后台启动（启动器 detached）；日志：{root / 'run.log'}"],
                               NEXT_PROCEED, None), exit_code=0)
        pid = _spawn_detached_runner(root, cmd, env)
        return dict(result("PASS", route, "preflight", [], advisories,
                           summary + [f"已后台启动 pid={pid}；日志：{root / 'run.log'}"],
                           NEXT_PROCEED, None), exit_code=0)
    code = subprocess.run(cmd, cwd=root, env=env).returncode
    return dict(result("BLOCKED" if code else "PASS", route, "preflight", [], advisories,
                       [], NEXT_REPAIR if code else NEXT_PROCEED, None), exit_code=code)


def run_format(root, report=None):
    import final_format
    rows = final_format.collect(root)
    out = "\n".join(f"[{s}] {n}" + (f": {d}" if d else "") for n,s,d in rows["checks"])
    state = "FORMAT_ISSUES" if rows["errors"] else "FORMAT_OK"
    for line in out.splitlines():
        print("    " + line)
    print(f"FORMAT {state}")
    if report:
        (root / report).parent.mkdir(parents=True, exist_ok=True)
        (root / report).write_text(out + "\n", encoding="utf-8")
    return state, out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--report", default=None)
    ap.add_argument("--stage", choices=STAGES, default=None,
                    help="run the artifact-contract layer for this delivery stage")
    ap.add_argument("--no-write", action="store_true",
                    help="(with --stage) audit only, write no state files")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    if a.stage is not None:
        extra = []
        if a.no_write:
            extra.append("--no-write")
        if a.json:
            extra.append("--json")
        import check_deliverables
        return check_deliverables.main([str(root), "--stage", a.stage, *extra])
    state, _ = run_format(root, Path(a.report) if a.report else None)
    if a.json:
        print(json.dumps({"state": state}, ensure_ascii=False))
    return 0 if state == "FORMAT_OK" else 1


if __name__ == "__main__":
    sys.exit(main())
