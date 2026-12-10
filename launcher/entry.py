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

冻结后的运行时协议：

- EXE 是**启动器**，不是 Python 解释器。它先解析 Skillpack 根与真实 Python，
  再用 `python <scripts/h3av.py | scripts/h3av_ui.py> ...` 委派执行。
- 根按 `H3_SKILLPACK_ROOT` → EXE 所在目录（及上级）→ 源码位置解析。
- CLI、构建脚本、Runner 始终从磁盘上的 Skillpack 读，不内嵌进 EXE；
  因此升级 Skillpack 不用重打 EXE，也不会封成脱离仓库的黑盒。
- 需要本机 Python 3.9+；可用 `H3AV_PYTHON` 指定解释器。
- `H3AutoVideo.exe __runtime` 打印自检信息（根 / Python / 各入口是否存在）。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT_MARKERS = ("scripts/h3av.py", "tools/final_format.py")


def _looks_like_root(p: Path) -> bool:
    try:
        return all((p / m).is_file() for m in ROOT_MARKERS)
    except OSError:
        return False


def _candidate_roots() -> list[Path]:
    out: list[Path] = []
    env = os.environ.get("H3_SKILLPACK_ROOT")
    if env:
        out.append(Path(env))
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        out += [exe_dir, exe_dir.parent, exe_dir.parent.parent, Path.cwd()]
    here = Path(__file__).resolve()
    out += [here.parents[1], Path.cwd()]
    return out


def _root() -> Path:
    for c in _candidate_roots():
        if _looks_like_root(c):
            return c.resolve()
    raise RuntimeError(
        "找不到 Skillpack 根（需要 scripts/h3av.py 与 tools/final_format.py）。"
        "把 H3AutoVideo.exe 放在 Skillpack 根目录，或设置 H3_SKILLPACK_ROOT；"
        f"当前尝试：{', '.join(str(c) for c in _candidate_roots())}")


def _python() -> list[str]:
    """真实 Python 命令前缀；冻结时绝不返回 EXE 自身。"""
    env = os.environ.get("H3AV_PYTHON")
    if env:
        p = Path(env)
        if p.is_file():
            return [str(p)]
        found = shutil.which(env)
        if found:
            return [found]
        raise RuntimeError(f"H3AV_PYTHON 指向的 Python 不存在：{env}")
    if not getattr(sys, "frozen", False) and Path(sys.executable).is_file():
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
        "装好 Python 并加入 PATH，或用 H3AV_PYTHON 指向 python.exe。")


ROOT = _root()


def _env() -> dict:
    env = dict(os.environ)
    env["H3_SKILLPACK_ROOT"] = str(ROOT)
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def _hide_console() -> None:
    """GUI 模式下关掉启动壳自己的控制台黑框。

    只在 Windows + 冻结后的 EXE 里做：源码运行（python launcher/entry.py）时不调用，
    免得把自己终端关掉。CLI 模式也绝不调用——命令行的 stdout 要留给调用方读取。
    """
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return
    try:
        import ctypes
        ctypes.windll.kernel32.FreeConsole()
    except Exception:                                   # noqa: BLE001 - 隐藏失败不影响功能
        pass


def _gui_python() -> list[str]:
    """GUI 模式用的解释器：优先同目录的 pythonw.exe（无窗口），找不到退回普通 python。

    用户用 H3AV_PYTHON 显式指定的解释器同样按同目录换 pythonw；这样 GUI 不会
    因为派生了一个 console 子进程又弹出第二个黑框。退回 python 时 GUI 仍可用，
    只是可能见到一个控制台窗口——不假装成功，行为如实。
    """
    cmd = _python()
    if os.name != "nt" or not cmd:
        return cmd
    exe = Path(cmd[0])
    if exe.name.lower() in ("pythonw.exe", "pythonw"):
        return cmd
    w = exe.with_name("pythonw.exe")
    if w.is_file():
        return [str(w), *cmd[1:]]
    return cmd


def _run(script: Path, args: list[str], *, gui: bool = False) -> int:
    cmd = [*( _gui_python() if gui else _python()), str(script), *args]
    if gui:
        _hide_console()
    return subprocess.call(cmd, env=_env())


def _runtime_report() -> int:
    try:
        python = _python()
    except RuntimeError as e:
        python, err = [], str(e)
    else:
        err = ""
    cli = ROOT / "scripts" / "h3av.py"
    print(json.dumps({
        "frozen": bool(getattr(sys, "frozen", False)),
        "executable": sys.executable,
        "root": str(ROOT),
        "python": python,
        "python_error": err,
        "cli": str(cli),
        "cli_exists": cli.is_file(),
        "project_cli_exists": (ROOT / "tools" / "project_cli.py").is_file(),
        "runner_exists": (ROOT / "runner" / "run_all.py").is_file(),
    }, ensure_ascii=False, indent=2))
    return 0 if python else 2


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    os.environ["H3_SKILLPACK_ROOT"] = str(ROOT)
    if args[:1] == ["__runtime"]:
        return _runtime_report()
    if not args:
        return _run(ROOT / "scripts" / "h3av_ui.py", [], gui=True)
    if args[0] in ("--gui", "gui"):
        return _run(ROOT / "scripts" / "h3av_ui.py", args[1:], gui=True)
    return _run(ROOT / "scripts" / "h3av.py", args)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    try:
        raise SystemExit(main())
    except RuntimeError as e:
        print(f"ERROR {e}", file=sys.stderr)
        raise SystemExit(2)
