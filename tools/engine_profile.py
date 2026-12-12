#!/usr/bin/env python3
"""引擎字段归一化与冲突检测（engine-profile/v1）。

把历史上混在一起的 ``engine`` / ``image_engine`` 拆成四个语义字段：

- video_engine        视频生成后端：comfyui / tela
- image_source_engine 角色图、场景图等图像资产的默认来源
- model_template      实际视频模板标识
- lora_decision       LoRA 授权文件路径

只做字段归一化、迁移和冲突检测，不启动模型、不读写工作流。
"""
from __future__ import annotations

from pathlib import Path

SCHEMA = "engine-profile/v1"
VIDEO_ENGINES = ("comfyui", "tela")
IMAGE_ENGINES = ("comfyui", "qwen2.1", "tela", "external", "unknown")


class EngineProfileError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def _clean(value) -> str:
    return str(value or "").strip().lower()


def _template_for(video_engine: str, engines: dict, project: dict) -> str:
    explicit = str(engines.get("model_template") or "").strip()
    if explicit:
        return explicit
    if video_engine == "tela":
        return "tela-video-ref2va"
    workflow = str(project.get("video_workflow") or "").strip()
    if workflow:
        return "comfyui:" + Path(workflow).name
    return "unknown"


def normalize(project: dict, *, require_image: bool = False) -> dict:
    """返回归一化后的 profile；不修改输入。"""
    if not isinstance(project, dict):
        raise EngineProfileError("E_ENGINE_PROFILE_MISSING", "project 必须是对象")
    engines = project.get("engines") if isinstance(project.get("engines"), dict) else {}
    legacy_video = _clean(project.get("engine"))
    declared_video = _clean(engines.get("video_engine"))
    if legacy_video and declared_video and legacy_video != declared_video:
        raise EngineProfileError(
            "E_ENGINE_FIELD_COLLISION",
            f"engine={legacy_video!r} 与 engines.video_engine={declared_video!r} 不一致",
        )
    video_engine = declared_video or legacy_video
    if video_engine not in VIDEO_ENGINES:
        raise EngineProfileError(
            "E_ENGINE_PROFILE_MISSING",
            "必须显式声明 engine 或 engines.video_engine 为 comfyui / tela",
        )

    declared_image = engines.get("image_source_engine")
    image_engine = _clean(declared_image) if declared_image is not None else _clean(project.get("image_engine"))
    if not image_engine:
        image_engine = "unknown"
    if image_engine not in IMAGE_ENGINES:
        raise EngineProfileError(
            "E_ENGINE_PROFILE_MISSING",
            f"engines.image_source_engine={image_engine!r} 非法",
        )
    if require_image and image_engine == "unknown":
        raise EngineProfileError(
            "E_IMAGE_ENGINE_UNDECLARED",
            "需要生成图像但未声明 engines.image_source_engine；不得用视频引擎兜底",
        )

    model_template = _template_for(video_engine, engines, project)
    lora_decision = str(engines.get("lora_decision") or "task/lora_decision.json").strip()
    out = {
        "schema": SCHEMA,
        "video_engine": video_engine,
        "image_source_engine": image_engine,
        "model_template": model_template,
        "lora_decision": lora_decision,
    }
    return {"engines": out, "aliases": {"engine": video_engine, "image_engine": image_engine}}


def apply(project: dict, *, require_image: bool = False) -> dict:
    """把归一化结果写回 project（同时保留旧别名，0.18 再移除）。"""
    resolved = normalize(project, require_image=require_image)
    project["engines"] = dict(resolved["engines"])
    project["engine"] = resolved["engines"]["video_engine"]
    project["image_engine"] = resolved["engines"]["image_source_engine"]
    return project


def validate_model_template(project: dict) -> list[str]:
    """模板标识必须与视频后端一致；返回错误列表。"""
    try:
        resolved = normalize(project)["engines"]
    except EngineProfileError as exc:
        return [str(exc)]
    template = str(resolved["model_template"])
    engine = resolved["video_engine"]
    errors: list[str] = []
    if engine == "tela" and not (template.startswith("tela-video-")
                                 or template.startswith("tela:")):
        errors.append(
            f"E_MODEL_TEMPLATE_MISMATCH: tela 工程的 model_template={template!r}，"
            "应为 tela-video-<ref2va|fl2va|i2va|l2va> 或 tela:<模板标识>"
        )
    if engine == "comfyui" and template != "unknown" and not template.startswith("comfyui:"):
        errors.append(
            f"E_MODEL_TEMPLATE_MISMATCH: comfyui 工程的 model_template={template!r}，"
            "应为 comfyui:<workflow 文件名> 或 unknown"
        )
    return errors
