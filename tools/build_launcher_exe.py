#!/usr/bin/env python3
"""把单入口打包成 H3AutoVideo.exe（可选，需要本机已装 PyInstaller）。

    python tools/build_launcher_exe.py [--onefile] [--out DIST]

生成物只是启动壳：无参数打开工程台，带参数转成 CLI（AI 可直接调用）。
CLI、构建脚本、Runner 仍从 Skillpack 目录读，不内嵌成黑盒。
没装 PyInstaller 时明确失败并给出安装命令，不伪造产物。
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="打包 H3AutoVideo.exe（启动壳）")
    ap.add_argument("--onefile", action="store_true", help="单文件模式（启动慢一点）")
    ap.add_argument("--out", default=str(REPO / "dist"), help="输出目录")
    a = ap.parse_args(argv)
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("FAIL 缺 PyInstaller。先装：python -m pip install pyinstaller", file=sys.stderr)
        return 2
    entry = REPO / "launcher" / "entry.py"
    if not entry.is_file():
        print(f"FAIL 缺少入口：{entry}", file=sys.stderr)
        return 2
    out = Path(a.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--name", "H3AutoVideo", "--distpath", str(out),
           "--workpath", str(out / "build"), "--specpath", str(out)]
    cmd.append("--onefile" if a.onefile else "--onedir")
    cmd.append(str(entry))
    print("运行：", " ".join(cmd))
    code = subprocess.call(cmd, cwd=str(REPO))
    if code != 0:
        print("FAIL PyInstaller 打包失败（看上面的日志）", file=sys.stderr)
        return code
    print(f"OK 已输出到 {out}（无参数开工程台，带参数走 CLI）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
