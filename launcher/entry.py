#!/usr/bin/env python3
"""H3AutoVideo 单入口：不带参数开工程台，带参数走命令行（AI 可直接调用）。

这一个入口同时服务三种用法：

    H3AutoVideo                     # 打开工程台（Tkinter）
    H3AutoVideo --project D:\\p      # 工程台直接选中某个工程
    H3AutoVideo project run D:\\p    # 无人值守：构建 + 生成
    H3AutoVideo project create ...  # 新建工程骨架
    H3AutoVideo --version           # 版本与仓库地址

打包成 exe（可选，需要本机有 PyInstaller）：

    python tools/build_launcher_exe.py

打包只包启动壳，不内嵌 Python 运行时以外的东西：CLI、构建脚本、Runner
仍然从 Skillpack 目录读，工程目录与安装目录保持分离。
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _export_root() -> None:
    """打包后仍让子进程找到 Skillpack（H3_SKILLPACK_ROOT 优先，其次本文件位置）。"""
    import os
    os.environ.setdefault("H3_SKILLPACK_ROOT", str(REPO))


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    _export_root()
    if str(REPO / "scripts") not in sys.path:
        sys.path.insert(0, str(REPO / "scripts"))
    if not args:
        import h3av_ui
        return h3av_ui.main([])
    if args[0] in ("--gui", "gui"):
        import h3av_ui
        return h3av_ui.main(args[1:])
    import h3av
    sys.argv = [str(Path(__file__).resolve()), *args]
    return h3av.main()


if __name__ == "__main__":
    raise SystemExit(main())
