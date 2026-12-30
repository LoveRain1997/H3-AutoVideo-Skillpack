# -*- coding: utf-8 -*-
"""Deterministic maps between director design and generated Jobs.

The same execution mapping serves the dance/MV and short-drama routes.  Route
adapters read their own director plan, while Shot/Job/Reference/Timeline/output
facts share one schema and one set of structural checks.

This module only resolves declared facts against existing project files; it
never judges visual quality, never infers Shot implementation from a Job output
hash, and never signs a film review.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import dance_jobs
import design_binding
import generation_units as gu
import storyboard_preview as sp

SCHEMA = "director-map/v1"
REUSE_SCHEMA = "segment-reuse/v1"
STATE_FILE = ".run_state.json"
REUSE_PATH = "task/segment-reuse.json"
MAP_PATH = "task/director-map.json"
DRAMA_PLAN_PATH = "task/drama/drama-plan.json"
TOL = 0.011
CUT_TOLERANCE_S = 0.5
DURATION_TOLERANCE_S = 0.15

TRANSITION_KINDS = (
    "hard_cut",
    "soft_dissolve",
    "occlusion_transition",
    "continuous_camera",
    "within_shot_reframe",
    "long_take_phase",
    "other",
)


def _sha_file(path):
    if not path:
        return None
    path = Path(path)
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_json(path):
    path = Path(path)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _round(value):
    return round(float(value), 3) if _num(value) else None


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value):
    return "sha256:" + hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _scene_by_id(project):
    scenes = (project or {}).get("scenes") or []
    if isinstance(scenes, dict):
        return {str(k): v for k, v in scenes.items() if isinstance(v, dict)}
    return {str(s.get("id")): s for s in scenes
            if isinstance(s, dict) and s.get("id") is not None}


def _resolve_project_arg(root, value):
    if not isinstance(value, str) or not value.strip():
        return None
    raw = Path(value).expanduser()
    path = raw if raw.is_absolute() else (Path(root) / raw)
    if path.is_file() and path.name == "project.json":
        path = path.parent
    return path.resolve()


def _resolve_route(root, project=None, route=None):
    if route in ("dance", "drama"):
        return route
    if isinstance(project, dict):
        value = project.get("mode") or project.get("route") or project.get("template")
        if value in ("dance", "drama"):
            return value
    if (Path(root) / DRAMA_PLAN_PATH).is_file() and not (Path(root) / "task/storyboard.json").is_file():
        return "drama"
    return "dance"


def _state_entry(state, job_id):
    entry = (state or {}).get("scene:" + str(job_id))
    return entry if isinstance(entry, dict) else {}


def _output_status(root, project, state, job_id):
    scene = _scene_by_id(project).get(str(job_id)) or {}
    entry = _state_entry(state, job_id)
    raw_file = entry.get("file") or scene.get("file") or f"segments/{job_id}.mp4"
    path = Path(str(raw_file))
    path = path if path.is_absolute() else Path(root) / path
    status = entry.get("status") or ("not_started" if not path.is_file() else "present_unrecorded")
    actual_sha = _sha_file(path)
    recorded_sha = entry.get("output_sha256")
    verified = bool(status == "completed" and actual_sha and recorded_sha
                    and actual_sha == recorded_sha)
    return {
        "status": status,
        "file": str(path),
        "exists": path.is_file(),
        "sha256": actual_sha,
        "recorded_sha256": recorded_sha,
        "output_ok": verified,
        "design_digest_at_completion": entry.get("design_digest"),
    }


def _visual_dependency_report(root, project):
    if not isinstance(project, dict) or not project.get("scenes"):
        return {"node_count": 0, "edge_count": 0, "edges": [], "issues": []}
    try:
        import storyboard_continuity as sc
        scenes = project.get("scenes") or []
        edges, errors = sc.resolve_edges(scenes, strict=False)
        graph_issues = sc.validate_graph(sc.collect_nodes(scenes), edges)
        errors = list(errors or []) + [f"{i.get('code')}: {i.get('reason')}" for i in graph_issues]
        return {
            "node_count": len(sc.collect_nodes(scenes)),
            "edge_count": len(edges),
            "edges": [{"source": e["source_key"], "target": e["target_key"],
                       "inherit": e["inherit"], "kind": e["kind"]} for e in edges],
            "issues": [{"code": "E_CONTINUITY_VISUAL_DEPENDENCY", "reason": str(err),
                        "stage": "design"} for err in errors],
        }
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        return {"node_count": 0, "edge_count": 0, "edges": [],
                "issues": [{"code": "E_CONTINUITY_VISUAL_DEPENDENCY", "reason": str(exc),
                            "stage": "design"}]}


def _prompt_report(root, job):
    """Anchor check for a dance Job prompt file (route adapter helper)."""
    path = Path(root) / job["prompt_file"]
    job_id = str(job["id"])
    issues = []
    if not path.is_file():
        issues.append({"code": "E_MAP_PROMPT_MISSING", "job_id": job_id,
                       "path": job["prompt_file"], "stage": "prompts",
                       "reason": f"{job_id}: 提示词文件不存在 {job['prompt_file']}"})
        return {"file": job["prompt_file"], "present": False, "sha256": None,
                "anchors": [], "missing_anchors": list(range(1, len(job["shots"]) + 1)),
                "extra_anchors": []}, issues
    try:
        text = path.read_text(encoding="utf-8")
        _, blocks = sp.shot_blocks(text)
        anchors = {int(k): v.get("start") for k, v in blocks.items()}
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        anchors = {}
        issues.append({"code": "E_MAP_PROMPT_INVALID", "job_id": job_id,
                       "path": job["prompt_file"], "stage": "prompts",
                       "reason": f"{job_id}: 提示词镜头锚点无法解析：{exc}"})
    want = list(range(1, len(job["shots"]) + 1))
    missing = [n for n in want if n not in anchors]
    extra = [n for n in sorted(anchors) if n not in want]
    if missing:
        issues.append({"code": "E_MAP_PROMPT_COVERAGE", "job_id": job_id,
                       "path": job["prompt_file"], "missing_anchors": missing,
                       "stage": "prompts",
                       "reason": f"{job_id}: 计划 {len(want)} 镜但提示词缺少 [Shot N]：{missing}"})
    if extra:
        issues.append({"code": "E_MAP_PROMPT_COVERAGE", "job_id": job_id,
                       "path": job["prompt_file"], "extra_anchors": extra,
                       "stage": "prompts",
                       "reason": f"{job_id}: 提示词多出未映射的 [Shot N]：{extra}"})
    return {
        "file": job["prompt_file"],
        "present": True,
        "sha256": _sha_file(path),
        "anchors": [{"local_shot": n, "start": anchors[n]} for n in sorted(anchors)],
        "missing_anchors": missing,
        "extra_anchors": extra,
    }, issues


def _preview_snapshot(root, project):
    """Read/validate the approved visual-storyboard receipt once per command."""
    receipt_path = Path(root) / "task/storyboard-preview.json"
    snapshot = {
        "path": "task/storyboard-preview.json",
        "present": receipt_path.is_file(),
        "approved": False,
        "enforced": True,
        "selection_mode": "full_plan",
        "manifest_issues": [],
        "approval_blockers": [],
        "expected": [],
        "expected_by_job": {},
        "rows_by_key": {},
        "plan_only": False,
        "load_error": None,
    }
    doc = None
    if receipt_path.is_file():
        try:
            doc = json.loads(receipt_path.read_text(encoding="utf-8-sig"))
            if not isinstance(doc, dict):
                raise ValueError("回执必须为对象")
        except (OSError, ValueError) as exc:
            snapshot["approval_blockers"] = [{"code": "E_MAP_PREVIEW_INVALID", "stage": "build",
                                              "reason": f"task/storyboard-preview.json 不可读：{exc}"}]
    else:
        route = str((project or {}).get("mode") or "")
        try:
            enforced = sp.preview_enforced(root, route)
        except (OSError, ValueError, TypeError):
            enforced = True
        if not enforced:
            snapshot["enforced"] = False
            snapshot["approved"] = True
            return snapshot
        snapshot["approval_blockers"] = [{"code": "E_MAP_PREVIEW_MISSING", "stage": "build",
                                          "reason": "缺少 lineart_keyframes / keyframe_shots / 动作预演所需的 task/storyboard-preview.json 回执"}]
    try:
        if isinstance(doc, dict) and doc.get("asset_kind") == sp.LINEART_ASSET_KIND:
            snapshot["selection_mode"] = "keyframe_only"
        elif doc is None:
            try:
                if sp.lineart_keyframe_specs(root, project):
                    snapshot["selection_mode"] = "keyframe_only"
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                pass
        expected = (sp.lineart_preview_items(root, project)
                    if snapshot["selection_mode"] == "keyframe_only"
                    else sp.preview_items(root, project, doc)) if isinstance(project, dict) else []
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        expected = []
        snapshot["load_error"] = f"expected_items 失败：{exc}"
        snapshot["manifest_issues"].append({
            "code": "E_MAP_PREVIEW_EXPECTED", "stage": "build",
            "reason": f"无法枚举视觉分镜预期镜头：{exc}"})
    snapshot["expected"] = expected
    by_job = {}
    for item in expected:
        by_job.setdefault(str(item.get("job")), []).append(item)
    snapshot["expected_by_job"] = by_job
    if snapshot["approval_blockers"]:
        snapshot["manifest_issues"].extend(snapshot["approval_blockers"])
        return snapshot
    snapshot["plan_only"] = doc.get("source") == "director_plan"
    validation = sp.validate_manifest(Path(root), doc, project, require_review=True)
    manifest_issues = list(validation)
    snapshot["manifest_issues"].extend({
        "code": i.get("code") or "E_MAP_PREVIEW", "stage": "build",
        "source": "storyboard_preview.validate_manifest",
        "reason": i.get("reason") or ""} for i in manifest_issues)
    approval_blockers = list(validation)
    if not validation:
        try:
            approval_blockers = sp.keyframe_binding_errors(Path(root))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            approval_blockers = [{"code": "E_MAP_PREVIEW_KEYFRAME",
                                  "stage": "build",
                                  "reason": f"关键帧绑定校验失败：{exc}"}]
        for issue in approval_blockers:
            snapshot["manifest_issues"].append({
                "code": issue.get("code") or "E_MAP_PREVIEW_KEYFRAME",
                "stage": "build", "source": "storyboard_preview.keyframe_binding",
                "reason": issue.get("reason") or ""})
    snapshot["approval_blockers"] = approval_blockers
    snapshot["approved"] = not approval_blockers
    rows_by_key = {}
    for item in doc.get("shots") or []:
        if not isinstance(item, dict):
            continue
        key = item.get("key")
        if not isinstance(key, str) and item.get("job") is not None \
                and isinstance(item.get("shot"), (int, str)):
            try:
                key = sp._key(str(item["job"]), int(item["shot"]), item.get("moment"))
            except (TypeError, ValueError):
                key = None
        if isinstance(key, str):
            rows_by_key[key] = item
    snapshot["rows_by_key"] = rows_by_key
    return snapshot


def _shot_visual_state(root, project, scene, row, shot_number, moment, *, plan_only=False):
    """Classify one required preview still: CURRENT / STALE / UNVERIFIED / MISSING."""
    if row is None:
        return {"state": "MISSING", "current": False, "file_ok": False,
                "fingerprint_ok": None, "image": None, "sha256": None,
                "reason": "receipt has no row for required key"}
    image = row.get("image")
    image_path = Path(root) / image if isinstance(image, str) else None
    if image_path is None or not image_path.is_file():
        return {"state": "MISSING", "current": False, "file_ok": False,
                "fingerprint_ok": None, "image": image, "sha256": row.get("sha256"),
                "reason": "image missing"}
    file_ok = _sha_file(image_path) == row.get("sha256")
    if not file_ok:
        return {"state": "STALE", "current": False, "file_ok": False,
                "fingerprint_ok": None, "image": image, "sha256": row.get("sha256"),
                "reason": "image hash mismatch"}
    recorded_fp = row.get("content_fingerprint")
    if not recorded_fp:
        return {"state": "UNVERIFIED", "current": False, "file_ok": True,
                "fingerprint_ok": None, "image": image, "sha256": row.get("sha256"),
                "reason": "content_fingerprint is absent; still cannot be proven current"}
    actual_moment = row.get("moment") or moment or "entry"
    try:
        current_fp = sp.content_fingerprint(Path(root), project, scene,
                                            int(shot_number), actual_moment,
                                            plan_only=True if plan_only else None)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        return {"state": "UNVERIFIED", "current": False, "file_ok": True,
                "fingerprint_ok": None, "image": image, "sha256": row.get("sha256"),
                "reason": f"current content fingerprint cannot be resolved: {exc}"}
    if current_fp != recorded_fp:
        return {"state": "STALE", "current": False, "file_ok": True,
                "fingerprint_ok": False, "image": image, "sha256": row.get("sha256"),
                "reason": "content fingerprint changed"}
    return {"state": "CURRENT", "current": True, "file_ok": True,
            "fingerprint_ok": True, "image": image, "sha256": row.get("sha256"),
            "reason": None}


def _preview_report(root, project, snapshot, job, scene):
    """Per-Job rows from the preloaded visual-storyboard snapshot."""
    if not snapshot.get("enforced", True):
        return {
            "present": False, "approved": True, "authoritative": True,
            "coverage_mode": "text_only", "still_rows": [], "required_keys": [],
            "missing_still_shots": [], "missing_keys": [], "unverified_keys": [],
            "stale_keys": [], "incomplete_shots": [], "complete": True, "issues": [],
        }
    jid = str(job["id"])
    required = snapshot["expected_by_job"].get(jid) or []
    authoritative = bool(snapshot["approved"] and not snapshot["manifest_issues"])
    rows_by_key = snapshot["rows_by_key"]
    still_rows = []
    missing_keys, unverified_keys, stale_keys = [], [], []
    incomplete_shots = set()
    missing_shots = set()
    by_shot = {}
    for item in required:
        key = item["key"]
        local_shot = int(item["shot"])
        shot_obj = job["shots"][local_shot - 1] if 1 <= local_shot <= len(job["shots"]) else {}
        shot_id = str(shot_obj.get("id") or f"{jid}-SH{local_shot:02d}")
        moment = item.get("moment")
        text_moment = moment or "entry"
        base = _shot_visual_state(root, project, scene, rows_by_key.get(key),
                                  local_shot, text_moment,
                                  plan_only=bool(snapshot.get("plan_only")))
        if scene is None and base["state"] == "UNVERIFIED":
            base["state"] = "UNVERIFIED"
        row = {
            "key": key,
            "job_id": jid,
            "shot_id": shot_id,
            "local_shot": local_shot,
            "moment": moment,
            "required": True,
            "file": base.get("image"),
            "sha256": base.get("sha256"),
            "file_ok": base.get("file_ok"),
            "fingerprint_ok": base.get("fingerprint_ok"),
            "state": base["state"],
            "current": base["current"],
            "reason": base.get("reason"),
        }
        still_rows.append(row)
        by_shot.setdefault(local_shot, []).append(row)
        if base["state"] == "MISSING":
            missing_keys.append(key)
            missing_shots.add(shot_id)
        elif base["state"] == "UNVERIFIED":
            unverified_keys.append(key)
        elif base["state"] == "STALE":
            stale_keys.append(key)
    for local_shot, rows in by_shot.items():
        if not all(r["state"] == "CURRENT" for r in rows):
            incomplete_shots.add(job["shots"][local_shot - 1].get("id"))
    # Shots with zero expected items are incomplete by definition in the legacy full-plan
    # still flow. In keyframe_only mode only director-selected lineart keyframes are required:
    # ordinary shots without selection are complete text direction and must not be flagged.
    keyframe_only = snapshot.get("selection_mode") == "keyframe_only"
    if not keyframe_only:
        for local_shot, shot in enumerate(job["shots"], 1):
            if local_shot not in by_shot:
                incomplete_shots.add(shot.get("id") or f"{jid}-SH{local_shot:02d}")
                missing_shots.add(shot.get("id") or f"{jid}-SH{local_shot:02d}")
    job_issues = []
    if not required and not keyframe_only:
        job_issues.append({"code": "E_MAP_VISUAL_MISSING", "job_id": jid,
                           "stage": "build",
                           "reason": f"{jid}: 视觉分镜没有枚举到任何必填静帧"})
    for row in still_rows:
        if row["state"] == "CURRENT":
            continue
        code = {
            "MISSING": "E_MAP_VISUAL_MISSING",
            "UNVERIFIED": "E_MAP_VISUAL_UNVERIFIED",
            "STALE": "E_MAP_VISUAL_STALE",
        }[row["state"]]
        job_issues.append({
            "code": code, "job_id": jid, "shot_id": row["shot_id"],
            "key": row["key"], "moment": row["moment"], "stage": "build",
            "reason": f"{jid}: {row['shot_id']} 视觉静帧 {row['state']}: {row['reason']}"})
    missing_shot_ids = [s.get("id") for s in job["shots"]
                        if s.get("id") in missing_shots]
    return {
        "present": snapshot["present"],
        "approved": snapshot["approved"],
        "authoritative": authoritative,
        "coverage_mode": "expected_items",
        "still_rows": still_rows,
        "required_keys": [r["key"] for r in still_rows],
        "missing_still_shots": missing_shot_ids,
        "missing_keys": missing_keys,
        "unverified_keys": unverified_keys,
        "stale_keys": stale_keys,
        "incomplete_shots": [s for s in (r.get("id") for r in job["shots"])
                             if s and s in incomplete_shots],
        "complete": (authoritative and all(r["state"] == "CURRENT" for r in still_rows))
                    if keyframe_only else (bool(required) and authoritative)
                    and all(r["state"] == "CURRENT" for r in still_rows),
        "issues": job_issues,
    }


def _reuse_scope(root):
    path = Path(root) / REUSE_PATH
    if not path.is_file():
        return {"declared": [], "issues": [], "file": REUSE_PATH, "present": False}
    doc = _read_json(path)
    if not isinstance(doc, dict) or not isinstance(doc.get("reused"), list):
        return {"declared": [], "issues": [{
            "code": "E_REUSE_INVALID", "stage": "build",
            "reason": f"{REUSE_PATH} 必须为对象且包含 reused 数组"}],
            "file": REUSE_PATH, "present": True}
    issues, rows = [], []
    counts = {}
    for idx, raw in enumerate(doc["reused"], 1):
        if not isinstance(raw, dict):
            issues.append({"code": "E_REUSE_INVALID", "stage": "build",
                           "reason": f"reused[{idx}] 不是对象"})
            continue
        row = {"job_id": raw.get("job_id"), "source_project": raw.get("source_project"),
               "source_job": raw.get("source_job"), "status": "NOT_RUN", "issues": []}
        rows.append(row)
        if row["job_id"] is not None:
            counts[str(row["job_id"])] = counts.get(str(row["job_id"]), 0) + 1
    for row in rows:
        if row.get("job_id") is not None and counts.get(str(row["job_id"]), 0) > 1:
            issue = {"code": "E_REUSE_DUPLICATE_JOB", "job_id": str(row["job_id"]),
                     "stage": "build",
                     "reason": f"同一 Job {row['job_id']} 被重复声明复用，必须只保留一个来源"}
            row["status"] = "INVALID"
            row["issues"] = [issue]
            issues.append(issue)
    return {"declared": rows, "issues": issues, "file": REUSE_PATH, "present": True}


def _check_reuse(root, project, jobs, *, route="dance", current_digests=None,
                 board=None, drama_plan=None):
    doc = _reuse_scope(root)
    issues = list(doc["issues"])
    by_id = {str(j.get("id") or j.get("job_id")): j for j in jobs
             if (j.get("id") is not None or j.get("job_id") is not None)}
    current_state = _read_json(Path(root) / STATE_FILE) or {}
    source_cache = {}
    for row in doc["declared"]:
        if row.get("status") == "INVALID":
            continue
        local_issues = []
        target_id = str(row.get("job_id") or "")
        source_id = str(row.get("source_job") or "")
        if target_id not in by_id:
            local_issues.append({"code": "E_REUSE_UNKNOWN_JOB", "job_id": target_id,
                                 "stage": "build",
                                 "reason": f"reused job_id={target_id!r} 不在当前 Job 列表中"})
        src_root = _resolve_project_arg(root, row.get("source_project"))
        cache_key = str(src_root) if src_root else None
        if cache_key not in source_cache:
            src_project = _read_json(src_root / "project.json") if src_root else None
            src_state = _read_json(src_root / STATE_FILE) if src_root else {}
            src_route = _resolve_route(src_root, src_project) if src_root else route
            src_board = dance_jobs.read_storyboard(src_root) if (src_root and src_route == "dance") else None
            src_drama = _read_json(src_root / DRAMA_PLAN_PATH) if (src_root and src_route == "drama") else None
            source_cache[cache_key] = {
                "project": src_project, "state": src_state, "route": src_route,
                "board": src_board, "drama_plan": src_drama,
                "scenes": _scene_by_id(src_project) if isinstance(src_project, dict) else {},
                "digests": {},
            }
        cached = source_cache[cache_key]
        src_project = cached["project"]
        if not isinstance(src_project, dict) and not (src_root and cached["route"] == "drama"
                                                      and isinstance(cached["drama_plan"], dict)):
            local_issues.append({"code": "E_REUSE_SOURCE_MISSING", "job_id": target_id,
                                 "stage": "build",
                                 "reason": f"{target_id}: 旧工程不可读：{row.get('source_project')!r}"})
        if not source_id:
            local_issues.append({"code": "E_REUSE_INVALID", "job_id": target_id,
                                 "stage": "build", "reason": f"{target_id}: 缺少 source_job"})
        if local_issues:
            row["status"] = "INVALID"
            row["issues"] = local_issues
            issues.extend(local_issues)
            continue
        if current_digests is not None and target_id in current_digests:
            current_digest = current_digests.get(target_id)
        else:
            try:
                current_digest, _ = design_binding.job_design_digest(
                    root, project, target_id, route=route,
                    board=board, drama_plan=drama_plan)
            except design_binding.DesignBindingError as exc:
                current_digest = None
                current_err = exc.as_issue()
                local_issues.append({"code": "E_REUSE_CURRENT_UNAVAILABLE",
                                     "job_id": target_id, "stage": "build",
                                     "reason": f"{target_id}: 当前工程设计不可解析：{exc.reason}",
                                     "cause": current_err})
        if source_id not in cached["digests"]:
            try:
                src_digest, _ = design_binding.job_design_digest(
                    src_root, src_project or {"mode": cached["route"]}, source_id,
                    route=cached["route"], board=cached["board"],
                    drama_plan=cached["drama_plan"])
                cached["digests"][source_id] = (src_digest, None)
            except design_binding.DesignBindingError as exc:
                cached["digests"][source_id] = (None, exc.as_issue())
        source_digest, source_err = cached["digests"][source_id]
        row["design_digest_current"] = current_digest
        row["design_digest_source"] = source_digest
        if current_digest is None and not any(i["code"] == "E_REUSE_CURRENT_UNAVAILABLE"
                                              for i in local_issues):
            local_issues.append({"code": "E_REUSE_CURRENT_UNAVAILABLE", "job_id": target_id,
                                 "stage": "build",
                                 "reason": f"{target_id}: 当前工程不可解析该 Job 的设计"})
        if source_digest is None:
            local_issues.append({"code": "E_REUSE_SOURCE_UNAVAILABLE", "job_id": target_id,
                                 "stage": "build",
                                 "reason": f"{target_id}: 旧工程没有 Job {source_id!r} 的可解析设计",
                                 "cause": source_err})
        if current_digest and source_digest and current_digest != source_digest:
            local_issues.append({
                "code": "E_REUSE_DESIGN_CHANGED", "job_id": target_id,
                "stage": "build",
                "reason": f"{target_id}: 当前设计指纹与旧段 {source_id} 不一致，旧视频不能作为当前设计产物复用"})
        src_state = cached["state"]
        src_entry = _state_entry(src_state, source_id)
        src_scene = cached["scenes"].get(source_id) or {}
        src_file = src_entry.get("file") or src_scene.get("file") or f"segments/{source_id}.mp4"
        src_path = Path(str(src_file))
        src_path = src_path if src_path.is_absolute() else src_root / src_path
        src_actual = _sha_file(src_path)
        src_recorded = src_entry.get("output_sha256")
        if src_entry.get("status") == "completed" and src_recorded and src_recorded != src_actual:
            # The source project changed the old design after generation; a matching
            # current-vs-source design fingerprint is still not a generation-time binding.
            local_issues.append({
                "code": "E_REUSE_SOURCE_OUTPUT_MISMATCH", "job_id": target_id,
                "stage": "build",
                "reason": f"{target_id}: 旧段 {source_id} 文件与完成记录哈希不一致"})
        generated_digest = src_entry.get("design_digest")
        row["source_output"] = str(src_path)
        row["source_output_sha256"] = src_actual
        row["source_generation_design_digest"] = generated_digest
        if src_entry.get("status") != "completed" or src_actual is None:
            local_issues.append({"code": "E_REUSE_SOURCE_MISSING", "job_id": target_id,
                                 "stage": "build",
                                 "reason": f"{target_id}: 旧段 {source_id} 没有完成记录或其产物文件缺失"})
        elif not src_recorded or src_recorded != src_actual:
            local_issues.append({"code": "E_REUSE_SOURCE_CORRUPT", "job_id": target_id,
                                 "stage": "build",
                                 "reason": f"{target_id}: 旧段 {source_id} 产物字节与完成记录不符"})
        if not generated_digest:
            local_issues.append({
                "code": "E_REUSE_SOURCE_UNBOUND", "job_id": target_id,
                "source_job": source_id, "stage": "build",
                "reason": (f"{target_id}: 旧段 {source_id} 完成记录没有生成时的 design_digest，"
                           "无法证明视频由当前设计生成；必须重新生成或补充可验证的绑定")})
        elif current_digest and generated_digest != current_digest:
            local_issues.append({
                "code": "E_REUSE_SOURCE_DESIGN_CHANGED", "job_id": target_id,
                "source_job": source_id, "stage": "build",
                "reason": (f"{target_id}: 旧段 {source_id} 生成时设计指纹与当前设计不同；"
                           "旧工程后续修改设计不能把旧视频洗成当前设计产物")})
        elif source_digest and generated_digest != source_digest:
            local_issues.append({
                "code": "E_REUSE_SOURCE_DESIGN_CHANGED", "job_id": target_id,
                "source_job": source_id, "stage": "build",
                "reason": f"{target_id}: 旧段 {source_id} 完成记录指纹与旧工程当前设计不一致"})
        current_scene = _scene_by_id(project).get(target_id) or {}
        cur_file = current_scene.get("file") or f"segments/{target_id}.mp4"
        cur_path = Path(str(cur_file))
        cur_path = cur_path if cur_path.is_absolute() else Path(root) / cur_path
        cur_actual = _sha_file(cur_path)
        row["current_output"] = str(cur_path)
        row["current_output_sha256"] = cur_actual
        if local_issues:
            row["status"] = "INVALID"
        elif cur_actual is None:
            row["status"] = "VALID_NOT_MATERIALIZED"
        elif src_actual and cur_actual == src_actual:
            cur_entry = _state_entry(current_state, target_id)
            cur_binding = cur_entry.get("design_digest")
            if cur_binding and current_digest and cur_binding != current_digest:
                local_issues.append({
                    "code": "E_REUSE_OUTPUT_MISMATCH", "job_id": target_id,
                    "stage": "build",
                    "reason": f"{target_id}: 当前完成记录绑定的设计指纹不是当前设计"})
                row["status"] = "INVALID"
            elif cur_entry.get("status") == "completed" and cur_entry.get("output_sha256") \
                    and cur_entry.get("output_sha256") != src_actual:
                local_issues.append({"code": "E_REUSE_OUTPUT_MISMATCH", "job_id": target_id,
                                     "stage": "build",
                                     "reason": f"{target_id}: 当前完成记录哈希不是该旧段产物"})
                row["status"] = "INVALID"
            else:
                row["status"] = "VALID_MATERIALIZED"
        else:
            local_issues.append({"code": "E_REUSE_OUTPUT_MISMATCH", "job_id": target_id,
                                 "stage": "build",
                                 "reason": f"{target_id}: 当前段文件与旧段产物字节不同，不能声称复用该旧段"})
            row["status"] = "INVALID"
        row["issues"] = local_issues
        issues.extend(local_issues)
    doc["issues"] = issues
    return doc


def _continuity(root, project, jobs, shot_rows, *, route="dance"):
    issues = []
    ordered = [row for row in shot_rows if row.get("shot_order") is not None]
    ordered.sort(key=lambda r: r["shot_order"])
    by_shot_id = {}
    by_shot_rows = {}
    for row in ordered:
        by_shot_id.setdefault(row["shot_id"], row)
        by_shot_rows.setdefault(row["shot_id"], []).append(row)

    def _shot_field(sid, field):
        return next((r.get(field) for r in by_shot_rows.get(sid, [])
                     if r.get(field) not in (None, "")), None)
    boundaries = []
    for idx, (prev, cur) in enumerate(zip(ordered, ordered[1:]), 1):
        same_shot_units = prev["shot_id"] == cur["shot_id"]
        continued = bool(cur.get("continued_from"))
        boundary = {
            "index": idx,
            "from": prev["shot_id"],
            "to": cur["shot_id"],
            "same_job": prev["job_id"] == cur["job_id"],
            "same_shot_units": same_shot_units,
            "continued": continued,
            "from_end_state": prev.get("state", {}).get("end_state"),
            "from_handoff_point": prev.get("state", {}).get("handoff_point"),
            "to_start_state": cur.get("state", {}).get("start_state"),
            "to_transition_in": cur.get("transition_in"),
            "to_transition_note": cur.get("transition_note"),
            "to_transition_kind": cur.get("transition_kind"),
            "to_cut_reason_in": cur.get("cut_reason_in"),
        }
        boundaries.append(boundary)
        if route == "dance" and not same_shot_units and not continued \
                and cur.get("transition_in") is None and not cur.get("cut_reason_in"):
            issues.append({"code": "E_CONTINUITY_TRANSITION", "shot_id": cur["shot_id"],
                           "from": prev["shot_id"], "stage": "design",
                           "reason": f"{cur['shot_id']}: 非首镜既非跨段延续，也没有声明入点转场或切镜理由"})
    if route == "dance":
        for idx, row in enumerate(ordered):
            first_of_shot = idx == 0 or ordered[idx - 1]["shot_id"] != row["shot_id"]
            last_of_shot = idx == len(ordered) - 1 or ordered[idx + 1]["shot_id"] != row["shot_id"]
            prev = next((r for r in reversed(ordered[:idx]) if r["shot_id"] != row["shot_id"]), None)
            nxt = next((r for r in ordered[idx + 1:] if r["shot_id"] != row["shot_id"]), None)
            # A cross-shot link lives on the first/last execution slice of a Shot;
            # internal generation-unit boundaries stay within the same Shot id.
            cfrom = row.get("continued_from") if first_of_shot else None
            cas = row.get("continues_as") if last_of_shot else None
            if cfrom:
                target = by_shot_id.get(cfrom)
                if not target or not prev or target["shot_id"] != prev["shot_id"]:
                    issues.append({"code": "E_CONTINUITY_LINK", "shot_id": row["shot_id"],
                                   "stage": "design",
                                   "reason": f"{row['shot_id']}: continued_from={cfrom} 不是紧邻上一镜"})
                else:
                    if prev["job_id"] == row["job_id"]:
                        issues.append({"code": "E_CONTINUITY_LINK", "shot_id": row["shot_id"],
                                       "stage": "design",
                                       "reason": f"{row['shot_id']}: continued_from 应跨生成 Job，而不是同一 Job 内部"})
                    if row.get("local_shot") != 1:
                        issues.append({"code": "E_CONTINUITY_LINK", "shot_id": row["shot_id"],
                                       "stage": "design",
                                       "reason": f"{row['shot_id']}: continued_from 必须落在 Job 的首镜"})
                    if _shot_field(cfrom, "continues_as") != row["shot_id"]:
                        issues.append({"code": "E_CONTINUITY_LINK", "shot_id": row["shot_id"],
                                       "stage": "design",
                                       "reason": f"{row['shot_id']}: {cfrom} 的 continues_as 未互指本镜"})
            if cas:
                target = by_shot_id.get(cas)
                if not target or not nxt or target["shot_id"] != nxt["shot_id"]:
                    issues.append({"code": "E_CONTINUITY_LINK", "shot_id": row["shot_id"],
                                   "stage": "design",
                                   "reason": f"{row['shot_id']}: continues_as={cas} 不是紧邻下一镜"})
                else:
                    if nxt["job_id"] == row["job_id"]:
                        issues.append({"code": "E_CONTINUITY_LINK", "shot_id": row["shot_id"],
                                       "stage": "design",
                                       "reason": f"{row['shot_id']}: continues_as 应跨生成 Job，而不是同一 Job 内部"})
                    if row.get("local_shot") != row.get("job_last_shot"):
                        issues.append({"code": "E_CONTINUITY_LINK", "shot_id": row["shot_id"],
                                       "stage": "design",
                                       "reason": f"{row['shot_id']}: continues_as 必须从 Job 的末镜出发"})
                    if _shot_field(cas, "continued_from") != row["shot_id"]:
                        issues.append({"code": "E_CONTINUITY_LINK", "shot_id": row["shot_id"],
                                       "stage": "design",
                                       "reason": f"{row['shot_id']}: {cas} 的 continued_from 未互指本镜"})
    visual = _visual_dependency_report(root, project) if project else {
        "node_count": 0, "edge_count": 0, "edges": [], "issues": []}
    issues.extend(visual.pop("issues", []))
    return {"boundaries": boundaries, "visual_dependencies": visual, "issues": issues}


def _job_row_common(jid, segment_id, planned_start, planned_end, planned_seconds,
                    scene, prompt_report, preview, output, digest, issues, **extra):
    row = {
        "job_id": jid,
        "segment_id": segment_id,
        "legacy_single_job": bool(extra.get("legacy_single_job")),
        "prompt_file": prompt_report.get("file"),
        "prompt": prompt_report,
        "visual_storyboard": {k: v for k, v in preview.items() if k != "issues"},
        "planned_start": _round(planned_start),
        "planned_end": _round(planned_end),
        "planned_seconds": _round(planned_seconds),
        "scene_present": scene is not None,
        "authorities": {
            "ref_files": list(scene.get("ref_files") or []) if scene else [],
            "ref_assets": list(scene.get("ref_assets") or []) if scene else [],
            "first_frame": scene.get("first_frame") if scene else None,
            "last_frame": scene.get("last_frame") if scene else None,
            "audio_file": scene.get("audio_file") if scene else None,
        },
        "output": output,
        "design_digest": digest,
        "issues": issues,
    }
    row.update(extra)
    return row


def _shot_row_common(order, shot_id, segment_id, jid, local_shot, job_last_shot,
                     local_start, local_end, job_start, global_start, global_end,
                     prompt_file, prompt_anchor, preview_shot, keyframe,
                     output, state, transition_in, transition_note, cut_reason_in,
                     continued_from, continues_as, *, generation_strategy=None,
                     transition_kind=None, extra=None):
    stills = [r for r in preview_shot.get("stills", [])]
    complete = bool(stills) and all(s.get("current") for s in stills) \
        and bool(preview_shot.get("authoritative")) and bool(preview_shot.get("approved"))
    row = {
        "shot_order": order,
        "shot_id": shot_id,
        "segment_id": segment_id,
        "job_id": jid,
        "local_shot": local_shot,
        "job_last_shot": job_last_shot,
        "shot_start": _round(local_start),
        "shot_end": _round(local_end),
        "job_start": _round(job_start),
        "global_start": _round(global_start),
        "global_end": _round(global_end),
        "prompt_file": prompt_file,
        "prompt_anchor": prompt_anchor,
        "visual": {
            "required": True,
            "approved": bool(preview_shot.get("approved")),
            "stills": stills,
            "complete": complete,
            "incomplete_shots": preview_shot.get("incomplete_shots") or [],
        },
        "keyframe_selected": bool(keyframe),
        "generation_job": jid,
        "generation_binding": "job_output",
        "shot_output_verified": False,
        "generation_output": dict(output, job_id=jid, counts_as_shot_output=False,
                                  note="Job 产物完整只说明该 Job 文件存在且哈希匹配；"
                                       "不能证明本 Shot 已出现在成片中。"),
        "state": state,
        "generation_strategy": generation_strategy,
        "transition_in": transition_in,
        "transition_note": transition_note,
        "cut_reason_in": cut_reason_in,
        "transition_kind": transition_kind,
        "continued_from": continued_from,
        "continues_as": continues_as,
    }
    if extra:
        row.update(extra)
    return row


def _shot_visual_for_shot(preview, local_shot, shot_id, authoritative):
    stills = [r for r in preview.get("still_rows", []) if r.get("local_shot") == local_shot]
    return {
        "stills": stills,
        "approved": bool(preview.get("approved")),
        "authoritative": authoritative,
        "incomplete_shots": preview.get("incomplete_shots") or [],
    }




def _build_dance_map(root, project, *, project_present=True):
    issues = []
    board = dance_jobs.read_storyboard(root)
    if not isinstance(board, dict):
        return {"schema": SCHEMA, "route": "dance", "status": "NOT_RUN",
                "issues": [{"code": "E_MAP_STORYBOARD", "stage": "design",
                            "reason": "task/storyboard.json 不可读"}],
                "shots": [], "jobs": [], "summary": {"route": "dance", "shots": 0, "jobs": 0}}
    try:
        jobs = dance_jobs.jobs_for_storyboard(board)
    except dance_jobs.DanceJobsError as exc:
        return {"schema": SCHEMA, "route": "dance", "status": "BLOCKED",
                "issues": [{"code": "E_MAP_STORYBOARD", "stage": "design", "reason": str(exc)}],
                "shots": [], "jobs": [], "summary": {"route": "dance", "shots": 0, "jobs": 0}}
    scenes = _scene_by_id(project)
    state = _read_json(root / STATE_FILE) or {}
    if not isinstance(state, dict):
        state = {}
    try:
        keyframe_shots = set(sp.dance_keyframe_shots(root))
    except (OSError, ValueError, TypeError):
        keyframe_shots = set()
        issues.append({"code": "E_MAP_ART_DIRECTION", "stage": "build",
                       "reason": "task/art-direction.json 的 previsualization 声明无效"})
    snapshot = _preview_snapshot(root, project) if project_present else {
        "present": False, "approved": False, "manifest_issues": [], "approval_blockers": [],
        "expected_by_job": {}, "rows_by_key": {}, "expected": [], "load_error": None}
    if project_present:
        issues.extend(snapshot["manifest_issues"])
    segment_offsets = {}
    cursor = 0.0
    for seg in board.get("segments") or []:
        if not isinstance(seg, dict) or not seg.get("id"):
            continue
        segment_offsets[str(seg["id"])] = cursor
        if _num(seg.get("seconds")):
            cursor += float(seg["seconds"])
    shot_rows = []
    job_rows = []
    order = 0
    current_digests = {}
    for job in jobs:
        jid = str(job["id"])
        scene = scenes.get(jid)
        job_issues = []
        if scene is None and project_present:
            job_issues.append({"code": "E_MAP_SCENE_MISSING", "job_id": jid, "stage": "build",
                               "reason": f"{jid}: project.json 中没有对应生成 Scene"})
        prompt_report, prompt_issues = _prompt_report(root, job)
        preview = (_preview_report(root, project, snapshot, job, scene)
                   if project_present else {
                       "present": False, "approved": False, "authoritative": False,
                       "still_rows": [], "required_keys": [], "missing_still_shots":
                           [s.get("id") for s in job["shots"]], "missing_keys": [],
                       "unverified_keys": [], "stale_keys": [], "incomplete_shots":
                           [s.get("id") for s in job["shots"]], "complete": False,
                       "issues": [{"code": "E_MAP_PREVIEW_MISSING", "job_id": jid,
                                   "stage": "build",
                                   "reason": f"{jid}: project.json 未生成，无法验证视觉分镜"}]})
        job_issues.extend(prompt_issues + preview["issues"])
        output = _output_status(root, project, state, jid)
        if output.get("status") == "completed" and not output.get("output_ok"):
            job_issues.append({"code": "E_MAP_OUTPUT_CORRUPT", "job_id": jid,
                               "stage": "generate",
                               "reason": f"{jid}: 完成记录存在但产物缺失或哈希不符"})
        try:
            digest, _ = design_binding.job_design_digest(root, project, jid,
                                                         route="dance", board=board)
        except design_binding.DesignBindingError as exc:
            digest = None
            issue = exc.as_issue()
            issue["job_id"] = jid
            issue["stage"] = "build"
            issue["code"] = "E_MAP_DESIGN_DIGEST"
            job_issues.append(issue)
        current_digests[jid] = digest
        job_start = float(job["start"])
        segment_id = job["segment_id"]
        segment_start = segment_offsets.get(str(segment_id), 0.0)
        job_row = _job_row_common(
            jid, segment_id, segment_start + job_start, segment_start + float(job["end"]),
            job["seconds"], scene, prompt_report, preview, output, digest, job_issues,
            legacy_single_job=bool(job.get("legacy_single_job")),
            route="dance")
        job_rows.append(job_row)
        issues.extend(job_issues)
        local_count = len(job["shots"])
        windows_by_local = {int(w.get("local_shot") or 0): w
                            for w in (job.get("shot_windows") or [])
                            if isinstance(w, dict)}
        job_units_by_id = {str(u.get("unit_id") or ""): u
                           for u in (job.get("generation_units") or [])
                           if isinstance(u, dict)}
        for local, shot in enumerate(job["shots"], 1):
            order += 1
            shot_id = str(shot.get("id") or f"{jid}-SH{local:02d}")
            start, end = shot.get("start"), shot.get("end")
            window = windows_by_local.get(local) or {}
            if window:
                local_start = window.get("local_start")
                local_end = window.get("local_end")
                gstart = segment_start + float(window["global_start"])
                gend = segment_start + float(window["global_end"])
            else:
                local_start = (float(start) - job_start) if _num(start) else None
                local_end = (float(end) - job_start) if _num(end) else None
                gstart = segment_start + float(start) if _num(start) else None
                gend = segment_start + float(end) if _num(end) else None
            window_units = [job_units_by_id[uid] for uid in (window.get("unit_ids") or [])
                            if uid in job_units_by_id]
            preview_shot = _shot_visual_for_shot(preview, local, shot_id,
                                                 preview.get("authoritative", False))
            shot_rows.append(_shot_row_common(
                order, shot_id, segment_id, jid, local, local_count,
                local_start, local_end, job_start, gstart, gend,
                prompt_report.get("file"),
                next((a for a in prompt_report.get("anchors", [])
                      if a.get("local_shot") == local), None),
                preview_shot, shot_id in keyframe_shots, output,
                {"start_state": shot.get("start_state"),
                 "end_state": shot.get("end_state"),
                 "handoff_point": shot.get("handoff_point"),
                 "subject": shot.get("subject"),
                 "dancer_space": shot.get("dancer_space")},
                shot.get("transition_in"), shot.get("transition_note"),
                shot.get("cut_reason_in"), shot.get("continued_from"),
                shot.get("continues_as"),
                generation_strategy=shot.get("generation_strategy"),
                transition_kind=shot.get("transition_kind"),
                extra={"generation_unit_ids": [u.get("unit_id") for u in window_units],
                       "generation_units": window_units,
                       "shot_window": window or None}))
    continuity = _continuity(root, project, jobs, shot_rows, route="dance")
    issues.extend(continuity.get("issues") or [])
    reuse = _check_reuse(root, project, jobs, route="dance",
                         current_digests=current_digests, board=board)
    issues.extend(reuse.get("issues") or [])
    return _assemble_map(root, "dance", project_present, job_rows, shot_rows,
                         continuity, reuse, issues)


def _drama_prompt_report(root, project, job, shot_count):
    jid = str(job.get("job_id"))
    scene = _scene_by_id(project).get(jid) if isinstance(project, dict) else None
    if scene is None:
        return {"file": None, "present": False, "sha256": None, "anchors": [],
                "missing_anchors": [], "extra_anchors": []}, []
    prompt = scene.get("prompt") or ""
    try:
        _, blocks = sp.shot_blocks(prompt)
        anchors = {int(k): v.get("start") for k, v in blocks.items()}
    except (ValueError, TypeError, AttributeError):
        anchors = {}
    want = list(range(1, max(1, int(shot_count)) + 1))
    missing = [n for n in want if n not in anchors]
    extra = [n for n in sorted(anchors) if n not in want]
    issues = []
    if missing and prompt:
        issues.append({"code": "E_MAP_PROMPT_COVERAGE", "job_id": jid, "stage": "prompts",
                       "reason": f"{jid}: project Scene 提示词缺少 [Shot N]：{missing}"})
    if extra:
        issues.append({"code": "E_MAP_PROMPT_COVERAGE", "job_id": jid, "stage": "prompts",
                       "reason": f"{jid}: project Scene 提示词多出未映射的 [Shot N]：{extra}"})
    return {
        "file": None, "present": bool(prompt), "sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        if prompt else None,
        "anchors": [{"local_shot": n, "start": anchors[n]} for n in sorted(anchors)],
        "missing_anchors": missing, "extra_anchors": extra,
    }, issues


def _build_drama_map(root, project, *, project_present=True):
    plan = _read_json(Path(root) / DRAMA_PLAN_PATH)
    if not isinstance(plan, dict):
        return {"schema": SCHEMA, "route": "drama", "status": "NOT_RUN",
                "issues": [{"code": "E_MAP_DRAMA_PLAN", "stage": "design",
                            "reason": f"{DRAMA_PLAN_PATH} 不可读"}],
                "shots": [], "jobs": [], "summary": {"route": "drama", "shots": 0, "jobs": 0}}
    scenes = _scene_by_id(project)
    state = _read_json(root / STATE_FILE) or {}
    if not isinstance(state, dict):
        state = {}
    snapshot = _preview_snapshot(root, project) if project_present else {
        "present": False, "approved": False, "manifest_issues": [], "approval_blockers": [],
        "expected_by_job": {}, "rows_by_key": {}, "expected": [], "load_error": None}
    issues = []
    if project_present:
        issues.extend(snapshot["manifest_issues"])
    job_rows, shot_rows = [], []
    order = 0
    current_digests = {}
    all_jobs = []
    scene_offsets = {}
    cursor = 0.0
    try:
        unit_doc = gu.compile_drama_plan(plan)
        units_by_shot = {(str(row.get("scene_id")), str(row.get("shot_id"))):
                         row.get("generation_units") or []
                         for row in unit_doc.get("shots") or []}
    except gu.GenerationUnitError as exc:
        units_by_shot = {}
        issues.append({"code": "E_MAP_GENERATION_UNITS", "stage": "design",
                       "reason": str(exc)})
    for scene in plan.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        sid = str(scene.get("scene_id") or "")
        scene_offsets[sid] = cursor
        scene_shots = sorted(
            [s for s in scene.get("shots") or [] if isinstance(s, dict)
             and s.get("shot_id") is not None and _num(s.get("scene_start"))],
            key=lambda s: float(s.get("scene_start")))
        scene_jobs = [j for j in scene.get("jobs") or [] if isinstance(j, dict)
                      and j.get("job_id") is not None]
        scene_end = max([float(s.get("scene_end")) for s in scene_shots
                         if _num(s.get("scene_end"))] or
                        [float(rng[1]) for j in scene_jobs
                         for rng in [j.get("scene_time_range")]
                         if isinstance(rng, list) and len(rng) == 2 and _num(rng[1])]
                        or [cursor])
        # Map each director Shot to the Jobs covering it.
        bindings = {}
        job_rows_by_id = {}
        for jpos, job in enumerate(scene_jobs, 1):
            jid = str(job.get("job_id"))
            all_jobs.append(job)
            refs = [str(x) for x in (job.get("shot_refs") or []) if isinstance(x, str) and x]
            if not refs and job.get("shot_id"):
                refs = [str(job["shot_id"])]
            rng = job.get("scene_time_range")
            if isinstance(rng, list) and len(rng) == 2 and _num(rng[0]) and _num(rng[1]):
                jstart, jend = float(rng[0]), float(rng[1])
            else:
                jstart = min([float(s.get("scene_start")) for s in scene_shots
                              if str(s.get("shot_id")) in refs] or
                             [float(job.get("duration_seconds") or 0.0)])
                jend = jstart + float(job.get("duration_seconds") or 0.0)
            scene_obj = scenes.get(jid)
            job_issues = []
            if scene_obj is None and project_present:
                job_issues.append({"code": "E_MAP_SCENE_MISSING", "job_id": jid,
                                   "stage": "build",
                                   "reason": f"{jid}: project.json 中没有对应生成 Scene"})
            prompt_report, prompt_issues = _drama_prompt_report(
                root, project, job, len(refs) or 1)
            job_issues.extend(prompt_issues)
            preview = (_preview_report(root, project, snapshot,
                                      {"id": jid, "shots": [{"id": r} for r in refs]},
                                      scene_obj)
                       if project_present else {
                           "present": False, "approved": False, "authoritative": False,
                           "still_rows": [], "required_keys": [], "missing_still_shots": refs,
                           "missing_keys": [], "unverified_keys": [], "stale_keys": [],
                           "incomplete_shots": refs, "complete": False, "issues": []})
            job_issues.extend(preview["issues"])
            output = _output_status(root, project, state, jid)
            if output.get("status") == "completed" and not output.get("output_ok"):
                job_issues.append({"code": "E_MAP_OUTPUT_CORRUPT", "job_id": jid,
                                   "stage": "generate",
                                   "reason": f"{jid}: 完成记录存在但产物缺失或哈希不符"})
            try:
                digest, _ = design_binding.job_design_digest(
                    root, project, jid, route="drama", drama_plan=plan)
            except design_binding.DesignBindingError as exc:
                digest = None
                issue = exc.as_issue()
                issue["job_id"] = jid
                issue["stage"] = "build"
                issue["code"] = "E_MAP_DESIGN_DIGEST"
                job_issues.append(issue)
            current_digests[jid] = digest
            row = _job_row_common(
                jid, sid, scene_offsets[sid] + jstart, scene_offsets[sid] + jend,
                jend - jstart, scene_obj, prompt_report, preview, output, digest,
                job_issues, legacy_single_job=False, route="drama",
                shot_refs=refs, h3_mode=job.get("h3_mode"),
                continuity_mode=job.get("continuity_mode"),
                seam_method=job.get("seam_method"),
                handoff_in=job.get("handoff_in"), handoff_out=job.get("handoff_out"))
            job_rows.append(row)
            job_rows_by_id[jid] = row
            issues.extend(job_issues)
            for ref in refs:
                bindings.setdefault(ref, []).append({
                    "job_id": jid,
                    "local_shot": refs.index(ref) + 1,
                    "planned_start": row["planned_start"],
                    "planned_end": row["planned_end"],
                    "output_ok": bool(output.get("output_ok")),
                    "design_digest": digest,
                })
        # One row per director Shot; Jobs covering that Shot stay in job_bindings.
        for shot in scene_shots:
            order += 1
            shot_id = str(shot.get("shot_id"))
            start, end = shot.get("scene_start"), shot.get("scene_end")
            gstart = scene_offsets[sid] + float(start) if _num(start) else None
            gend = scene_offsets[sid] + float(end) if _num(end) else None
            shot_bindings = bindings.get(shot_id) or []
            primary_job = shot_bindings[0]["job_id"] if shot_bindings else None
            primary_job_row = job_rows_by_id.get(primary_job) or {}
            output = primary_job_row.get("output") or {
                "status": "unbound", "file": None, "exists": False,
                "sha256": None, "recorded_sha256": None, "output_ok": False}
            # The Job already resolved its full preview once, including all local Shots.
            preview_full = primary_job_row.get("visual_storyboard") or {}
            local_shot = shot_bindings[0]["local_shot"] if shot_bindings else 1
            preview_shot = _shot_visual_for_shot(
                preview_full, local_shot, shot_id,
                preview_full.get("authoritative", False))
            strategy = []
            for binding in shot_bindings:
                job = next((j for j in scene_jobs
                            if str(j.get("job_id")) == binding["job_id"]), {})
                strategy.append({"job_id": binding["job_id"],
                                 "h3_mode": job.get("h3_mode"),
                                 "seam_method": job.get("seam_method"),
                                 "continuity_mode": job.get("continuity_mode")})
            shot_rows.append(_shot_row_common(
                order, shot_id, sid, primary_job,
                local_shot, len(shot_bindings) or 1,
                (float(start) - float(shot_bindings[0]["planned_start"] - scene_offsets[sid]))
                if shot_bindings and _num(start) else None,
                (float(end) - float(shot_bindings[0]["planned_start"] - scene_offsets[sid]))
                if shot_bindings and _num(end) else None,
                float(shot_bindings[0]["planned_start"] - scene_offsets[sid])
                if shot_bindings else None,
                gstart, gend, None,
                next((a for a in (primary_job_row.get("prompt") or {}).get("anchors", [])
                      if a.get("local_shot") == local_shot), None),
                preview_shot, False, output,
                {"start_state": scene.get("starting_state"),
                 "end_state": scene.get("ending_state"),
                 "handoff_point": shot.get("handoff_out"),
                 "subject": shot.get("composition", {}).get("frame_subjects")
                 if isinstance(shot.get("composition"), dict) else None,
                 "dancer_space": None},
                shot.get("cut_in_reason"), shot.get("cut_out_reason"), None,
                None, None, generation_strategy=strategy,
                transition_kind=shot.get("transition_kind"),
                extra={"job_bindings": shot_bindings,
                       "composition": shot.get("composition"),
                       "camera_design": shot.get("camera_design"),
                       "edit_relation": shot.get("edit_relation"),
                       "generation_units": units_by_shot.get((sid, shot_id), []),
                       "generation_unit_ids": [u.get("unit_id")
                                               for u in units_by_shot.get((sid, shot_id), [])]}))
        cursor += scene_end
    continuity = _continuity(root, project, all_jobs, shot_rows, route="drama")
    # Drama Job handoff chain is a structured state handoff fact.
    handoff_boundaries = []
    ordered_jobs = [j for j in job_rows if j.get("route") == "drama"]
    for prev, nxt in zip(ordered_jobs, ordered_jobs[1:]):
        if prev.get("segment_id") != nxt.get("segment_id"):
            continue
        out_handoff = prev.get("handoff_out") if isinstance(prev.get("handoff_out"), dict) else None
        in_handoff = nxt.get("handoff_in") if isinstance(nxt.get("handoff_in"), dict) else None
        out_id = (out_handoff or {}).get("state_id")
        in_id = (in_handoff or {}).get("state_id")
        declared_link = bool(out_handoff) and bool(in_handoff)
        matches = (_canonical(out_handoff) == _canonical(in_handoff)
                   if declared_link else None)
        record = {"from_job": prev.get("job_id"), "to_job": nxt.get("job_id"),
                  "from_state": out_id, "to_state": in_id,
                  "declared_link": declared_link, "fields_match": matches}
        handoff_boundaries.append(record)
        if declared_link and (not matches or (out_id and in_id and out_id != in_id)):
            issue = {"code": "E_CONTINUITY_JOB_HANDOFF", "from_job": prev.get("job_id"),
                     "to_job": nxt.get("job_id"), "stage": "design",
                     "reason": f"{prev.get('job_id')}→{nxt.get('job_id')} "
                               "handoff_out 与下一 Job handoff_in 的结构化状态不一致"}
            continuity["issues"].append(issue)
            issues.append(issue)
    continuity["job_handoffs"] = handoff_boundaries
    issues.extend(continuity.get("issues") or [])
    reuse = _check_reuse(root, project, all_jobs, route="drama",
                         current_digests=current_digests, drama_plan=plan)
    issues.extend(reuse.get("issues") or [])
    return _assemble_map(root, "drama", project_present, job_rows, shot_rows,
                         continuity, reuse, issues)


def _assemble_map(root, route, project_present, job_rows, shot_rows, continuity,
                  reuse, issues):
    summary = {
        "route": route,
        "project_present": project_present,
        "jobs": len(job_rows),
        "shots": len({r.get("shot_id") for r in shot_rows}),
        "shot_execution_slices": len(shot_rows),
        "generation_units": sum(len(r.get("generation_units") or [])
                                for r in shot_rows),
        "shots_with_prompt_anchor": sum(1 for r in shot_rows if r.get("prompt_anchor")),
        "jobs_with_valid_output": sum(
            1 for j in job_rows if (j.get("output") or {}).get("output_ok")),
        "shots_with_output_binding": sum(
            1 for r in shot_rows
            if (r.get("generation_output") or {}).get("output_ok")),
        "shots_with_visual_evidence": 0,
        "shots_verified": 0,
        "shots_with_current_storyboard_stills": sum(
            1 for r in shot_rows if r["visual"]["stills"]
            and all(s.get("state") == "CURRENT" for s in r["visual"]["stills"])),
        "shots_with_approved_storyboard": sum(
            1 for r in shot_rows if r["visual"].get("complete")),
        "continuity_boundaries": len(continuity.get("boundaries") or []),
        "reused_jobs": len(reuse.get("declared") or []),
        "issues": len(issues),
        "note": ("Job 产物完整只证明 Job 文件与哈希一致，不等同于逐镜实现；"
                 "shots_verified / shots_with_visual_evidence 只有实际逐镜看片/抽帧验收后"
                 "才可更新，本模块不签发视觉通过结论。"),
    }
    status = "BLOCKED" if issues else "MAPPED"
    return {
        "schema": SCHEMA,
        "route": route,
        "status": status,
        "project_present": project_present,
        "project_sha256": _sha_file(Path(root) / "project.json"),
        "storyboard_sha256": _sha_file(Path(root) / "task/storyboard.json")
        if route == "dance" else _sha_file(Path(root) / DRAMA_PLAN_PATH),
        "jobs": job_rows,
        "shots": shot_rows,
        "continuity": continuity,
        "reuse": reuse,
        "issues": issues,
        "summary": summary,
    }


def build_director_map(root, project=None, route=None):
    root = Path(root).resolve()
    if project is not None and not isinstance(project, dict):
        project = None
    project_present = isinstance(project, dict)
    if not project_present:
        project = _read_json(root / "project.json")
        project_present = isinstance(project, dict)
    route = _resolve_route(root, project, route)
    if route == "drama":
        return _build_drama_map(root, project if project_present else {"mode": "drama"},
                                project_present=project_present)
    if not project_present:
        # Storyboard-only mapping still works before build creates project.json.
        project = {"mode": "dance", "scenes": []}
    return _build_dance_map(root, project, project_present=project_present)


def job_design_digest(root, project, job_id, *, route=None, board=None, drama_plan=None):
    """Shared Job creative-design digest (kept as public director_map API)."""
    route = route or _resolve_route(root, project)
    return design_binding.job_design_digest(root, project, job_id, route=route,
                                            board=board, drama_plan=drama_plan)


def write_map(root, doc):
    path = Path(root) / MAP_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    return path


def stage_probe(root, route=None, stage=None, *, write=False):
    """Automatic mechanical probe attached by the existing stage controller."""
    root = Path(root).resolve()
    stage = stage or "design"
    doc = build_director_map(root, route=route)
    if write and doc.get("schema") == SCHEMA and doc.get("status") != "NOT_RUN":
        write_map(root, doc)
    issues = doc.get("issues") or []
    prefix = {
        "design": ("E_MAP_PROJECT", "E_MAP_STORYBOARD", "E_MAP_DRAMA_PLAN",
                   "E_CONTINUITY_", "E_MAP_SCENE_MISSING", "E_DESIGN_"),
        "prompts": ("E_MAP_PROMPT_", "E_MAP_DESIGN_DIGEST"),
        "build": ("E_MAP_PREVIEW", "E_MAP_VISUAL_", "E_MAP_ART_DIRECTION",
                  "E_REUSE_", "E_MAP_DESIGN_DIGEST"),
        "generate": ("E_MAP_OUTPUT_", "E_MAP_DESIGN_DIGEST", "E_MAP_SCENE_MISSING"),
        "preflight": ("E_MAP_PREVIEW", "E_MAP_VISUAL_", "E_MAP_OUTPUT_",
                      "E_REUSE_", "E_MAP_DESIGN_DIGEST"),
        "review": ("",),
        "final": ("",),
    }.get(stage, ("",))
    focused = [i for i in issues
               if not prefix or not prefix[0]
               or str(i.get("code") or "").startswith(prefix)]
    return {
        "schema": "director-map-stage-probe/v1",
        "route": doc.get("route") or _resolve_route(root, None, route),
        "stage": stage,
        "map_status": doc.get("status"),
        "map_path": MAP_PATH if write and doc.get("status") != "NOT_RUN" else None,
        "summary": doc.get("summary") or {},
        **({"job_ids": [j["job_id"] for j in doc.get("jobs", []) if j.get("job_id")]}
           if doc.get("route") == "dance" and stage == "prompts" else {}),
        "stage_issues": focused,
        "issues": issues,
    }


def _cut_kind(cur):
    if cur.get("continued_from"):
        return "continuous_handoff"
    kind = cur.get("transition_kind")
    if isinstance(kind, str) and kind.strip():
        return kind.strip()
    return "unclassified"


def reconcile_film(root, facts, cuts, *, project=None, tolerance=CUT_TOLERANCE_S, route=None):
    """Compare planned hard-cut anchors with detector candidates (evidence only)."""
    doc = build_director_map(root, project=project, route=route)
    if doc.get("status") == "NOT_RUN" or not doc.get("shots"):
        return {"schema": "dance-film-reconciliation/v1", "route": doc.get("route"),
                "status": "NOT_RUN",
                "reason": "; ".join(i.get("reason") for i in doc.get("issues") or []),
                "note": "没有可对账的导演分镜或工程；不签发任何结论"}
    shots = sorted(doc["shots"], key=lambda r: r["shot_order"])
    planned_hard_cuts, soft_transitions, unclassified, handoffs = [], [], [], []
    playback = []
    for prev, cur in zip(shots, shots[1:]):
        if cur.get("global_start") is None:
            continue
        same_take = (doc.get("route") == "dance" and prev["shot_id"] == cur["shot_id"]
                     and prev["job_id"] != cur["job_id"])
        kind = "continuous_handoff" if same_take else _cut_kind(cur)
        if doc.get("route") == "dance" and prev["job_id"] != cur["job_id"]:
            playback.append({"from_job": prev["job_id"], "to_job": cur["job_id"],
                             "planned_t": cur["global_start"], "transition_kind": kind})
        boundary = {
            "t": cur["global_start"], "before": prev["shot_id"],
            "after": cur["shot_id"], "same_job": prev["job_id"] == cur["job_id"],
            "transition_kind": kind,
        }
        if kind == "continuous_handoff":
            handoffs.append({**boundary, "transition_kind": "continuous_handoff"})
        elif kind == "hard_cut":
            planned_hard_cuts.append(boundary)
        elif kind == "unclassified":
            unclassified.append(boundary)
        else:
            soft_transitions.append(boundary)
    detected = []
    for cut in cuts or []:
        if isinstance(cut, dict) and _num(cut.get("t")):
            detected.append(float(cut["t"]))
        elif _num(cut):
            detected.append(float(cut))
    detected = sorted(detected)
    used = set()
    comparisons = []
    for planned in planned_hard_cuts:
        candidates = [(abs(t - planned["t"]), idx, t) for idx, t in enumerate(detected)
                      if idx not in used and abs(t - planned["t"]) <= tolerance]
        if candidates:
            delta, idx, match_t = min(candidates)
            used.add(idx)
            comparisons.append({**planned, "matched": True, "detected_t": match_t,
                                "delta_s": round(match_t - planned["t"], 3)})
        else:
            nearest = min(((abs(t - planned["t"]), t) for t in detected), default=None)
            comparisons.append({**planned, "matched": False, "detected_t": None,
                                "delta_s": None,
                                "nearest_detected_t": nearest[1] if nearest else None,
                                "nearest_delta_s": round(nearest[0], 3) if nearest else None})
    unmatched = [{"t": t, "reason": "no planned hard cut within tolerance"}
                 for idx, t in enumerate(detected) if idx not in used]
    duration_s = (facts or {}).get("duration_s")
    planned_duration = shots[-1].get("global_end")
    duration_delta = (round(float(duration_s) - float(planned_duration), 3)
                      if _num(duration_s) and _num(planned_duration) else None)
    return {
        "schema": "dance-film-reconciliation/v1",
        "route": doc.get("route"),
        "status": "EVIDENCE_ONLY",
        "note": ("只把明确声明 transition_kind=hard_cut 的边界当作计划硬切；叠化、遮挡转场、"
                 "连续运镜、镜内构图变化和长镜头内部阶段单列，不用于切点对账；未声明类型的"
                 "边界归 unclassified，不按硬切猜测。自动切点候选只作结构证据，不判断作品"
                 "通过或失败，也不替代人工看片。"),
        "tolerance_s": float(tolerance),
        "planned_duration_s": planned_duration,
        "actual_duration_s": duration_s,
        "duration_delta_s": duration_delta,
        "duration_within_tolerance": (abs(duration_delta) <= DURATION_TOLERANCE_S
                                      if duration_delta is not None else None),
        "planned_cut_count": len(planned_hard_cuts),
        "planned_hard_cut_count": len(planned_hard_cuts),
        "planned_soft_transition_count": len(soft_transitions),
        "unclassified_boundary_count": len(unclassified),
        "continuous_boundary_count": len(handoffs),
        "detected_cut_count": len(detected),
        "matched_count": sum(1 for c in comparisons if c["matched"]),
        "missing_candidates": [c for c in comparisons if not c["matched"]],
        "unplanned_candidates": unmatched,
        "cuts": comparisons,
        "planned_soft_transitions": soft_transitions,
        "unclassified_boundaries": unclassified,
        "continuous_boundaries": handoffs,
        **({"job_playback": playback} if doc.get("route") == "dance" else {}),
        "jobs": [{"job_id": j["job_id"], "planned_seconds": j.get("planned_seconds"),
                  "output_ok": bool((j.get("output") or {}).get("output_ok")),
                  "output_status": (j.get("output") or {}).get("status")}
                 for j in doc.get("jobs") or []],
        "map_issues": doc.get("issues") or [],
    }