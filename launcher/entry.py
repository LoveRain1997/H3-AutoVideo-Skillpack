#!/usr/bin/env python3
"""H3AutoVideo 单入口：只走命令行，不再打开图形工程台。

用法：

    H3AutoVideo --help              # CLI 帮助（无参数也显示这个）
    H3AutoVideo project run D:\\p    # 无人值守：构建 + 生成
    H3AutoVideo project create ...  # 新建工程骨架
    H3AutoVideo --version           # 版本与仓库地址

人类交互入口是工程根/工程内的 `一键启动.bat`（交互式 CLI 菜单）。
本入口与 `H3AutoVideo.bat` 只负责把参数透传给 `scripts/h3av.py`。

打包成 exe（可选，需要本机有 PyInstaller）：

    python tools/build_launcher_exe.py

冻结后的运行时协议：

- EXE 是**启动器**，不是 Python 解释器。它先解析 Skillpack 根与真实 Python，
  再用 `python scripts/h3av.py ...` 委派执行。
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
        for base in (exe_dir, exe_dir.parent, exe_dir.parent.parent):
            out.extend([base, base / "skillpack"])
        out.extend([Path.cwd(), Path.cwd() / "skillpack"])
    here = Path(__file__).resolve()
    out += [here.parents[1], here.parents[1] / "skillpack", Path.cwd(), Path.cwd() / "skillpack"]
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
    if ROOT.name.lower() == "skillpack":
        portable = ROOT.parent / "runtime" / "python"
        for candidate in (portable / "python.exe", portable / "bin" / "python3"):
            if candidate.is_file():
                return [str(candidate)]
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
    # Only an actual portable installation supplies these defaults.
    if ROOT.name.lower() == "skillpack":
        base = ROOT.parent
        models = base / "models"
        if models.is_dir():
            if not any(env.get(k) for k in ("COMFYUI_MODELS_DIR", "COMFYUI_MODELS", "H3_CF_MODELS")):
                env["COMFYUI_MODELS_DIR"] = str(models)
            env.setdefault("TELA_MODELS", str(models))
        if (base / "ComfyUI" / "main.py").is_file():
            env.setdefault("COMFYUI_ROOT", str(base / "ComfyUI"))
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def _ensure_cli_stdio() -> None:
    """windowed EXE 在 CLI 模式下重建 stdout/stderr。

    PyInstaller 用 --noconsole 打包后是 GUI 子系统：没有控制台黑框，但 Python 的
    sys.stdout / sys.stderr 也是 None，print 会丢失。CLI 模式（__runtime / --version /
    project list / AI 调用）必须能输出，所以这里从 Windows 标准句柄重建它们：
    从终端调用时句柄指向继承的管道或控制台，capture_output 仍能读到。
    """
    if os.name != "nt":
        return
    try:
        import ctypes
        import msvcrt
        k32 = ctypes.windll.kernel32
        k32.GetStdHandle.restype = ctypes.c_void_p
        invalid = ctypes.c_void_p(-1).value
        for name, which in (("stdout", -11), ("stderr", -12)):  # STD_OUTPUT/ERROR_HANDLE
            cur = getattr(sys, name, None)
            if cur is not None and hasattr(cur, "write"):
                continue
            h = k32.GetStdHandle(which)
            if not h or h == invalid:
                continue
            fd = msvcrt.open_osfhandle(int(h), os.O_WRONLY)
            setattr(sys, name, os.fdopen(fd, "w", encoding="utf-8",
                                         errors="replace", buffering=1))
    except Exception:                                   # noqa: BLE001 - 重建失败不阻断 CLI
        pass


def _run(script: Path, args: list[str]) -> int:
    cmd = [*_python(), str(script), *args]
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return subprocess.call(cmd, env=_env())
    # 父进程是 windowed：fd 1/2 没有有效句柄，子进程继承不到。
    # 改成 PIPE 捕获，再由本进程写到 _ensure_cli_stdio 重建的 sys.stdout/stderr。
    proc = subprocess.run(cmd, env=_env(), stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE)
    def _forward(stream, data: bytes):
        if not data:
            return
        target = stream or getattr(sys, "__stdout__" if stream is sys.stdout else "__stderr__", None)
        if target is None:
            return
        try:
            buf = getattr(target, "buffer", None)
            if buf is not None:                        # 二进制写，保留原字节（JSON 中文不乱码）
                buf.write(data)
                buf.flush()
            else:
                target.write(data.decode("utf-8", "replace"))
                target.flush()
        except Exception:                               # noqa: BLE001 - 转发失败不掩盖退出码
            pass

    _forward(getattr(sys, "stdout", None), proc.stdout)
    _forward(getattr(sys, "stderr", None), proc.stderr)
    return proc.returncode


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
        _ensure_cli_stdio()
        return _runtime_report()
    if args[:1] in (["--gui"], ["gui"]):
        print("H3 工程台已移除；请用工程根/工程内的“一键启动.bat”，或直接调用 CLI。",
              file=sys.stderr)
        return 2
    if not args:
        args = ["--help"]
    # CLI 模式：windowed EXE 没有 stdout，先重建再派生，
    # 否则 --version / project list 等输出全丢（打包自检也读不到）。
    _ensure_cli_stdio()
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
