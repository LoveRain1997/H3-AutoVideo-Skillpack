"""图片任务的引擎中立契约。

背景：Galgame 的 `galgame_launcher.py` 会被复制进生成工程单文件运行（不依赖仓库），
所以它必须自带一份 ComfyUI 实现。这带来一个隐患——出图协议被锁死在这份副本里，
将来接 Tela 图片链时要改两处。

这里的做法不是强行共享代码（会破坏单文件部署），而是把「一个图片任务客户端必须
具备什么」定成契约，由测试同时锁住 galgame 副本与将来的 Tela 实现。换引擎时只要
实现同一组方法、通过同一份测试，调用方不用动。
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

# 契约方法：submit 提交图 → wait 等结果 → download 落盘；upload_image 处理参考图；
# health 用于生成前判断引擎在不在。
REQUIRED_METHODS = ("submit", "wait", "upload_image", "download", "health")


@runtime_checkable
class ImageTaskClient(Protocol):
    """一个图片任务客户端。实现方可以是 ComfyUI，也可以是 Tela。"""

    def health(self) -> bool:
        """引擎是否可用。不抛异常，只回布尔。"""

    def submit(self, graph: dict) -> str:
        """提交一份图片任务图，返回任务 id。"""

    def wait(self, task_id: str) -> dict:
        """阻塞到任务完成，返回 outputs；失败要抛异常而不是返回空。"""

    def upload_image(self, path: Path) -> str:
        """上传参考图，返回引擎侧可引用的文件名。"""

    def download(self, info: dict, target: Path) -> None:
        """把 outputs 里的图片落到 target；内容不是真图片必须报错。"""


def image_engine_of(project: dict) -> str:
    """工程声明的图片引擎。没声明按 comfyui——当前唯一可跑的图片链路。"""
    declared = str((project or {}).get("image_engine") or "").strip().lower()
    return declared if declared in ("comfyui", "tela") else "comfyui"
