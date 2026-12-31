# -*- coding: utf-8 -*-
"""Stable execution-identity binding shared by Runner, build and director map.

The digest describes the real inputs that produce one generated Job: the
native prompt, duration, actual reference/media hashes, first/last frame,
audio inputs, generation mode, window plan and execution parameters.  Art
prose in the director manuscript is intentionally outside this hash; changing
story wording must not invalidate a generated clip unless the *execution*
prompt or inputs changed.

Only the Python standard library is used: ``templates/build.py`` ships this
module into every project directory and ``runner/run_all.py`` imports it from
``tools/design_binding.py``.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import dance_jobs


class DesignBindingError(ValueError):
    """Structured failure while computing a Job design binding."""

    def __init__(self, code: str, reason: str, *, job_id=None, path=None):
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.job_id = job_id
        self.path = str(path) if path is not None else None

    def as_issue(self) -> dict:
        issue = {"code": self.code, "reason": self.reason}
        if self.job_id is not None:
            issue["job_id"] = str(self.job_id)
        if self.path is not None:
            issue["path"] = self.path
        return issue


def _sha_file(path: Path | None) -> str | None:
    if not path:
        return None
    path = Path(path)
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _read_json(path: Path, *, code: str, job_id=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise DesignBindingError(code, f"读取失败：文件不存在 {path}",
                                 job_id=job_id, path=path) from exc
    except OSError as exc:
        raise DesignBindingError(code, f"读取失败：{path}：{exc}",
                                 job_id=job_id, path=path) from exc
    except (ValueError, UnicodeError) as exc:
        raise DesignBindingError(code, f"格式错误：{path}：{exc}",
                                 job_id=job_id, path=path) from exc


def _scene_by_id(project: dict, *, job_id=None) -> dict:
    scenes = project.get("scenes") if isinstance(project, dict) else None
    if isinstance(scenes, dict):
        return dict(scenes)
    if not isinstance(scenes, list):
        raise DesignBindingError("E_DESIGN_PROJECT", "project.json scenes 缺失或格式错误",
                                 job_id=job_id, path="project.json")
    out = {}
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            raise DesignBindingError("E_DESIGN_PROJECT", f"scenes[{index}] 不是对象",
                                     job_id=job_id, path="project.json")
        key = scene.get("id")
        if key is not None:
            out[str(key)] = scene
    return out


def _ref_hashes(root: Path, scene: dict) -> list[dict]:
    """Ordered reference bindings; order determines Picture/Video slots."""
    values = []
    for field in ("ref_files", "ref_assets"):
        raw = scene.get(field)
        if raw is None:
            continue
        if not isinstance(raw, list):
            raise DesignBindingError("E_DESIGN_REFS", f"scene.{field} 不是数组",
                                     job_id=scene.get("id"), path="project.json")
        for value in raw:
            if not isinstance(value, str) or not value:
                raise DesignBindingError("E_DESIGN_REFS", f"scene.{field} 含非字符串条目",
                                         job_id=scene.get("id"), path="project.json")
            values.append({"field": field, "value": value, "sha256": _sha_file(root / value)})
    return values


def _file_hash(root: Path, value, *, field: str, job_id):
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise DesignBindingError("E_DESIGN_FIELD", f"scene.{field} 不是文件路径",
                                 job_id=job_id, path="project.json")
    path = root / value
    if not path.is_file():
        raise DesignBindingError("E_DESIGN_FILE_MISSING",
                                 f"scene.{field} 指向的文件不存在：{value}",
                                 job_id=job_id, path=value)
    try:
        return _sha_file(path)
    except OSError as exc:
        raise DesignBindingError("E_DESIGN_FILE_READ",
                                 f"scene.{field} 读取失败：{value}：{exc}",
                                 job_id=job_id, path=value) from exc


def _optional_file_hash(root: Path, value):
    if not isinstance(value, str) or not value:
        return None
    try:
        return _sha_file(root / value)
    except OSError:
        return None


def _execution_strategy(value):
    """Only execution choices, never the artistic rationale prose."""
    if not isinstance(value, dict):
        return value
    out = {key: value[key] for key in ("mode", "motion_bridge") if key in value}
    keyframes = value.get("keyframes")
    if isinstance(keyframes, dict):
        out["keyframes"] = {
            side: {k: row[k] for k in ("source", "asset_id") if k in row}
            for side, row in keyframes.items() if isinstance(row, dict)
        }
    return out


def _execution_shot_ids(value):
    if not isinstance(value, list):
        return None
    result = []
    for item in value:
        if isinstance(item, dict):
            result.append(item.get("shot_id") or item.get("id"))
        elif isinstance(item, str):
            result.append(item)
    return result


def _execution_shots(root: Path, scene: dict, job_id: str) -> dict:
    video_refs = scene.get("video_refs")
    if isinstance(video_refs, list):
        video_refs = [
            {"value": item, "sha256": _optional_file_hash(root, item)}
            if isinstance(item, str) else item
            for item in video_refs
        ]
    return {
        "prompt": scene.get("prompt") or "",
        "seconds": scene.get("seconds"),
        "shot_id": scene.get("shot_id"),
        "shots": _execution_shot_ids(scene.get("shots")),
        "ref_hashes": _ref_hashes(root, scene),
        "audio_sha256": _file_hash(root, scene.get("audio_file"),
                                   field="audio_file", job_id=job_id),
        "audio_driver_sha256": _file_hash(root, scene.get("audio_driver_file"),
                                          field="audio_driver_file", job_id=job_id),
        "first_frame_sha256": _file_hash(root, scene.get("first_frame"),
                                         field="first_frame", job_id=job_id),
        "last_frame_sha256": _file_hash(root, scene.get("last_frame"),
                                        field="last_frame", job_id=job_id),
        "lyrics_sha256": _optional_file_hash(root, scene.get("lyrics_file")),
        "voice_references": scene.get("voice_references"),
        "lyrics_reviewed": scene.get("lyrics_reviewed"),
        "lines": scene.get("lines"),
        "video_ref": scene.get("video_ref"),
        "video_ref_sha256": _optional_file_hash(root, scene.get("video_ref")),
        "video_refs": video_refs,
        "addguide": scene.get("addguide"),
        "extend_from": scene.get("extend_from"),
        "video_workflow": scene.get("video_workflow"),
        "generation_strategy": _execution_strategy(scene.get("generation_strategy")),
        "render_strategy": scene.get("render_strategy"),
        "window_plan": scene.get("window_plan"),
        "continuity_mode": scene.get("continuity_mode"),
        "continuity_anchor": scene.get("continuity_anchor"),
        "continuity_contract": scene.get("continuity_contract"),
        "action_previsualization": scene.get("action_previsualization"),
        "visual_dependencies": scene.get("visual_dependencies"),
        "seed": scene.get("seed"),
        "parameters": scene.get("parameters"),
    }


def _project_execution(root: Path, project: dict | None) -> dict:
    project = project if isinstance(project, dict) else {}
    result = {}
    for key in ("engine", "video_workflow", "video_map", "defaults", "loras",
                "models", "model_plan", "output"):
        if key in project:
            result[key] = project.get(key)
    source_video = project.get("source_video")
    if source_video:
        result["source_video"] = source_video
        result["source_video_sha256"] = _optional_file_hash(root, source_video)
    return result


def _execution_storyboard_shots(job) -> list[dict] | None:
    if not isinstance(job, dict):
        return None
    out = []
    for shot in job.get("shots") or []:
        if not isinstance(shot, dict):
            continue
        out.append({
            key: shot[key] for key in (
                "id", "shot_id", "start", "end", "seconds", "prompt_file",
                "generation_strategy", "visual_dependencies", "generation_units",
                "action_previsualization", "reference_ids", "motion_refs", "audio_refs",
            ) if key in shot
        })
        if "generation_strategy" in out[-1]:
            out[-1]["generation_strategy"] = _execution_strategy(out[-1]["generation_strategy"])
    return out or None


def _drama_plan_execution(found_job: dict, shots: list[dict]) -> dict:
    job_keys = (
        "scene_time_range", "duration_seconds", "h3_mode", "continuity_mode",
        "continuity_anchor", "seam_method", "generation_strategy", "render_strategy",
        "window_plan", "shot_refs",
    )
    shot_keys = (
        "shot_id", "scene_start", "scene_end", "generation_strategy",
        "reference_ids", "scene_views",
    )
    result = {
        "job_execution": {k: found_job.get(k) for k in job_keys if k in found_job},
        "shot_execution": [
            {k: shot.get(k) for k in shot_keys if k in shot}
            for shot in shots
        ],
    }
    if "generation_strategy" in result["job_execution"]:
        result["job_execution"]["generation_strategy"] = _execution_strategy(
            result["job_execution"]["generation_strategy"])
    for row in result["shot_execution"]:
        if "generation_strategy" in row:
            row["generation_strategy"] = _execution_strategy(row["generation_strategy"])
    return result


def _dance_payload(root: Path, project: dict, job_id: str, board=None) -> dict:
    scenes = _scene_by_id(project, job_id=job_id)
    scene = scenes.get(job_id)
    if scene is None:
        raise DesignBindingError("E_DESIGN_SCENE_MISSING",
                                 f"project.json 中没有对应生成 Scene：{job_id}",
                                 job_id=job_id, path="project.json")
    if board is None:
        board_path = root / "task/storyboard.json"
        board = _read_json(board_path, code="E_DESIGN_STORYBOARD", job_id=job_id)
        if not isinstance(board, dict):
            raise DesignBindingError("E_DESIGN_STORYBOARD",
                                     "task/storyboard.json 必须为对象",
                                     job_id=job_id, path=board_path)
    try:
        job = dance_jobs.job_by_id(board, job_id)
    except dance_jobs.DanceJobsError as exc:
        raise DesignBindingError("E_DESIGN_STORYBOARD",
                                 f"task/storyboard.json 解析失败：{exc}",
                                 job_id=job_id, path="task/storyboard.json") from exc
    prompt_file = job.get("prompt_file") if job else None
    prompt_file_sha = _sha_file(root / prompt_file) if prompt_file else None
    payload = {
        "route": "dance",
        "job_id": job_id,
        "prompt_file_sha256": prompt_file_sha,
        "storyboard_shots": _execution_storyboard_shots(job),
    }
    payload.update(_execution_shots(root, scene, job_id))
    payload["project_execution"] = _project_execution(root, project)
    return payload


def _drama_payload(root: Path, project: dict | None, job_id: str, plan=None) -> dict:
    if plan is None:
        plan_path = root / "task/drama/drama-plan.json"
        plan = _read_json(plan_path, code="E_DESIGN_DRAMA_PLAN", job_id=job_id)
        if not isinstance(plan, dict):
            raise DesignBindingError("E_DESIGN_DRAMA_PLAN",
                                     "task/drama/drama-plan.json 必须为对象",
                                     job_id=job_id, path=plan_path)
    found_scene = found_job = None
    for scene in plan.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        for job in scene.get("jobs") or []:
            if isinstance(job, dict) and str(job.get("job_id")) == job_id:
                found_scene, found_job = scene, job
                break
        if found_job is not None:
            break
    if found_job is None:
        raise DesignBindingError("E_DESIGN_DRAMA_JOB",
                                 f"drama-plan.json 中没有 Job：{job_id}",
                                 job_id=job_id, path="task/drama/drama-plan.json")
    refs = [str(x) for x in found_job.get("shot_refs") or []
            if isinstance(x, str) and x]
    shots_by_id = {str(s.get("shot_id")): s for s in found_scene.get("shots") or []
                   if isinstance(s, dict) and s.get("shot_id")}
    shots = []
    for ref in refs:
        shot = shots_by_id.get(ref)
        if shot is None:
            raise DesignBindingError("E_DESIGN_DRAMA_SHOT",
                                     f"{job_id} 引用不存在的 Shot：{ref}",
                                     job_id=job_id, path="task/drama/drama-plan.json")
        shots.append(shot)
    payload = {
        "route": "drama",
        "job_id": job_id,
        "scene_id": found_scene.get("scene_id"),
        "plan_execution": _drama_plan_execution(found_job, shots),
    }
    if isinstance(project, dict) and project.get("scenes"):
        scenes = _scene_by_id(project, job_id=job_id)
        scene = scenes.get(job_id)
        if scene is not None:
            payload.update(_execution_shots(root, scene, job_id))
            payload["project_execution"] = _project_execution(root, project)
    return payload


def job_design_payload(root, project, job_id, *, route=None, board=None, drama_plan=None):
    root = Path(root).resolve()
    job_id = str(job_id)
    route = route or (project or {}).get("mode") or (project or {}).get("route")
    if route == "drama":
        return _drama_payload(root, project, job_id, plan=drama_plan)
    return _dance_payload(root, project or {}, job_id, board=board)


def job_design_digest(root, project, job_id, *, route=None, board=None, drama_plan=None):
    payload = job_design_payload(root, project, job_id, route=route,
                                 board=board, drama_plan=drama_plan)
    return _digest(payload), payload
