# -*- coding: utf-8 -*-
"""Stable design-identity binding shared by the Runner, build and director map.

The digest describes the creative inputs that produced one generated Job.  It is
recorded at completion time in ``.run_state.json`` so a later reuse check can
prove that the video was generated from the same design that is being reused.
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


def _ref_hashes(root: Path, scene: dict) -> dict:
    values = {}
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
            values[f"{field}:{value}"] = _sha_file(root / value)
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
    shots = []
    if job:
        for shot in job.get("shots") or []:
            if not isinstance(shot, dict):
                continue
            normalized = {k: v for k, v in shot.items()
                          if k not in ("id", "continued_from", "continues_as",
                                       "shot_number", "number")}
            shots.append(normalized)
    return {
        "route": "dance",
        "job_id": job_id,
        "prompt": scene.get("prompt") or "",
        "prompt_file_sha256": prompt_file_sha,
        "seconds": scene.get("seconds"),
        "ref_hashes": _ref_hashes(root, scene),
        "audio_sha256": _file_hash(root, scene.get("audio_file"),
                                   field="audio_file", job_id=job_id),
        "audio_driver_sha256": _file_hash(root, scene.get("audio_driver_file"),
                                          field="audio_driver_file", job_id=job_id),
        "first_frame_sha256": _file_hash(root, scene.get("first_frame"),
                                         field="first_frame", job_id=job_id),
        "last_frame_sha256": _file_hash(root, scene.get("last_frame"),
                                        field="last_frame", job_id=job_id),
        "render_strategy": scene.get("render_strategy"),
        "window_plan": scene.get("window_plan"),
        "storyboard_shots": shots or None,
    }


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
        shots.append({k: v for k, v in shot.items() if k != "shot_id"})
    job_fields = {k: v for k, v in found_job.items()
                  if k not in ("job_id", "shot_id", "shot_refs")}
    payload = {
        "route": "drama",
        "job_id": job_id,
        "scene_id": found_scene.get("scene_id"),
        "scene_fields": {k: found_scene.get(k) for k in
                         ("location_asset_id", "dramatic_change", "starting_state",
                          "ending_state", "blocking", "scene_timeline")},
        "job": job_fields,
        "storyboard_shots": shots or None,
    }
    if isinstance(project, dict) and project.get("scenes"):
        scenes = _scene_by_id(project, job_id=job_id)
        scene = scenes.get(job_id)
        if scene is not None:
            payload.update({
                "prompt": scene.get("prompt") or "",
                "seconds": scene.get("seconds"),
                "ref_hashes": _ref_hashes(root, scene),
                "audio_sha256": _file_hash(root, scene.get("audio_file"),
                                           field="audio_file", job_id=job_id),
                "first_frame_sha256": _file_hash(root, scene.get("first_frame"),
                                                 field="first_frame", job_id=job_id),
                "last_frame_sha256": _file_hash(root, scene.get("last_frame"),
                                                field="last_frame", job_id=job_id),
            })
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