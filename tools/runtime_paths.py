#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""冻结启动壳与源码共用的运行时协议（只做定位与命令拼装，不执行业务）。

规则：

1. **Skillpack 根不是 __file__**：优先 `H3_SKILLPACK_ROOT`（必须真的是仓库根），
   其次源码位置；冻结后按 EXE 所在目录向上找，找不到就明确报错，不猜。
2. **冻结后 EXE 不是 Python 解释器**：`sys.executable` 是启动壳本身。
   启动任何脚本都要先解析真实 Python（`H3AV_PYTHON` > 工程 .venv > PATH），
   再执行 `python <script>`；绝不写 `H3AutoVideo.exe <script>`。
3. **外部 Skillpack 不打包进 EXE**：CLI / 构建 / Runner 始终从磁盘读，
   升级 Skillpack 不用重打 EXE。
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ROOT_MARKERS = ("scripts/h3av.py", "tools/final_format.py")


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def looks_like_root(path: Path | str | None) -> bool:
    if not path:
        return False
    p = Path(path)
    try:
        return all((p / m).is_file() for m in ROOT_MARKERS)
    except OSError:
        return False


def resolve_root(anchor: Path | str | None = None) -> Path:
    """返回 Skillpack 根。环境变量优先（含多副本/移动安装），其次 anchor 与源码位置。"""
    env = os.environ.get("H3_SKILLPACK_ROOT")
    if env and looks_like_root(env):
        return Path(env).resolve()

    cands: list[Path] = []
    if anchor:
        cands.append(Path(anchor))
    if is_frozen():
        exe_dir = Path(sys.executable).resolve().parent
        cands += [exe_dir, exe_dir.parent, exe_dir.parent.parent, Path.cwd()]
    else:
        here = Path(__file__).resolve()
        cands += [here.parents[1], Path.cwd()]
    for c in cands:
        if looks_like_root(c):
            return Path(c).resolve()

    raise RuntimeError(
        "找不到 Skillpack 根（需要 scripts/h3av.py 与 tools/final_format.py）。"
        "把 H3AutoVideo.exe 放在 Skillpack 根目录，或设置 H3_SKILLPACK_ROOT；"
        f"当前尝试：{', '.join(str(c) for c in cands)}")


def find_python(cwd: Path | str | None = None) -> list[str]:
    """真实 Python 命令前缀（不含脚本）。

    冻结壳的 sys.executable 是 EXE，不能返回它。顺序：
    `H3AV_PYTHON`（路径或命令名）> 工程 `.venv` > 源码环境的 sys.executable > PATH。
    """
    env = os.environ.get("H3AV_PYTHON")
    if env:
        p = Path(env)
        if p.is_file():
            return [str(p)]
        found = shutil.which(env)
        if found:
            return [found]
        raise RuntimeError(f"H3AV_PYTHON 指向的 Python 不存在：{env}")

    if cwd:
        venv = Path(cwd) / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
        if venv.is_file():
            return [str(venv)]

    if not is_frozen() and Path(sys.executable).is_file():
        return [sys.executable]

    for name in ("python", "python3"):
        found = shutil.which(name)
        if found:
            return [found]
    if os.name == "nt":
        found = shutil.which("py")
        if found:
            return [found, "-3"]
    raise RuntimeError(
        "冻结启动壳需要本机 Python 3.9+ 来执行 Skillpack 的 CLI / 构建 / Runner。"
        "装好 Python 并加入 PATH，或用 H3AV_PYTHON 指向 python.exe。"
        "EXE 只是启动器，不内嵌 Python 运行时。")


def py_cmd(script: Path | str, python: str | None = None,
           cwd: Path | str | None = None) -> list[str]:
    """启动一个 Python 脚本：[真实 python, script]。"""
    if python:
        base = [str(python)]
    else:
        base = find_python(cwd)
    return [*base, str(Path(script))]


def gate_python_state(cwd: Path | str | None = None) -> dict:
    """Probe the interpreter that will really execute the project, not its parent."""
    import subprocess
    cmd = find_python(cwd)
    probe = "import jsonschema; import json; print(jsonschema.Draft202012Validator.__name__)"
    result = subprocess.run([*cmd, "-c", probe], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=30)
    requirements = resolve_root() / "config" / "requirements-gate.txt"
    install = [*cmd, "-m", "pip", "install", "-r", str(requirements)]
    return {"ok": result.returncode == 0, "python": cmd, "install": install,
            "detail": result.stderr.strip()[-1000:]}


def prepare_gate_python(cwd: Path | str, *, install_project_only: bool = False) -> dict:
    """Never install into a host/explicit Python. An actual task may repair its own venv."""
    import subprocess
    state = gate_python_state(cwd)
    if state["ok"] or not install_project_only or os.environ.get("H3AV_PYTHON"):
        return state
    local = Path(cwd) / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
    # Do not resolve symlinks: POSIX venv/bin/python commonly links to the host executable.
    if not local.is_file() or Path(state["python"][0]).absolute() != local.absolute():
        return state
    result = subprocess.run(state["install"], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=300)
    if result.returncode:
        state["detail"] = result.stderr[-1500:]
        return state
    return gate_python_state(cwd)
