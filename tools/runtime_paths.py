#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""冻结启动壳与源码共用的运行时协议（统一定位、依赖探测与执行环境准备，不执行业务）。

规则：

1. **Skillpack 根不是 __file__**：优先 `H3_SKILLPACK_ROOT`（必须真的是仓库根），
   其次源码位置；冻结后按 EXE 所在目录向上找，找不到就明确报错，不猜。
2. **冻结后 EXE 不是 Python 解释器**：`sys.executable` 是启动壳本身。
   启动任何脚本都要先解析真实 Python（控制层：`H3AV_PYTHON` > 当前 Python > PATH；生成层另行解析项目环境），
   再执行 `python <script>`；绝不写 `H3AutoVideo.exe <script>`。
3. **外部 Skillpack 不打包进 EXE**：CLI / 构建 / Runner 始终从磁盘读，
   升级 Skillpack 不用重打 EXE。
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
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
    for base in cands:
        for c in (base, base / "skillpack"):
            if looks_like_root(c):
                return Path(c).resolve()

    raise RuntimeError(
        "找不到 Skillpack 根（需要 scripts/h3av.py 与 tools/final_format.py）。"
        "把 H3AutoVideo.exe 放在 Skillpack 根目录，或设置 H3_SKILLPACK_ROOT；"
        f"当前尝试：{', '.join(str(c) for c in cands)}")


def find_python(cwd: Path | str | None = None) -> list[str]:
    """真实 Python 命令前缀（不含脚本）。

    冻结壳的 sys.executable 是 EXE，不能返回它。顺序：
    `H3AV_PYTHON`（路径或命令名）> 源码环境的 sys.executable > PATH。cwd 仅保留调用兼容，不选生成环境。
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

    # Only a nested portable Skillpack may discover the sibling runtime.
    try:
        root = resolve_root()
    except RuntimeError:
        root = None
    if is_frozen() and root is not None and root.name.lower() == "skillpack":
        portable = root.parent / "runtime" / "python"
        for candidate in (portable / "python.exe", portable / "bin" / "python3"):
            if candidate.is_file():
                return [str(candidate)]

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
    """Control-plane dependency check; never chooses or modifies the project venv."""
    import subprocess
    cmd = find_python()
    probe = subprocess.run([*cmd, "-I", "-c", "from jsonschema import Draft202012Validator"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=30)
    req = resolve_root() / "config/requirements-gate.txt"
    return {"ok": probe.returncode == 0, "python": cmd,
            "install": [*cmd, "-m", "pip", "install", "-r", str(req)],
            "detail": probe.stderr.strip()[-1000:]}


def project_python(project: Path) -> Path:
    return project / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")


def _execution_requirements(project: Path, root: Path) -> list[tuple[str, Path]]:
    import json
    cfg = json.loads((project / "project.json").read_text(encoding="utf-8-sig"))
    need_asr = bool(cfg.get("asr")) and not any(
        s.get("lyrics_file") for s in (cfg.get("scenes") or []))
    result = [("gate", root / "config/requirements-gate.txt")]
    for tag, filename, needed in (("runner", "requirements-runner.txt", True),
                                   ("ASR", "requirements-asr.txt", need_asr)):
        if needed:
            path = project / filename
            if not path.is_file():
                path = root / "config" / filename
            if path.is_file() and any(line.strip() and not line.lstrip().startswith("#")
                                      for line in path.read_text(encoding="utf-8").splitlines()):
                result.append((tag, path))
    return result


# Probe installed versions inside the selected interpreter; a stamp is not evidence.
_REQUIREMENT_PROBE = r"""
import sys, pathlib, importlib.metadata as md
from jsonschema import Draft202012Validator
try:
    from packaging.requirements import Requirement
except ImportError:
    from pip._vendor.packaging.requirements import Requirement
for filename in sys.argv[1:]:
    for line in pathlib.Path(filename).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        req = Requirement(line)
        if req.marker and not req.marker.evaluate():
            continue
        if req.url:
            raise ValueError("Cannot verify direct URL requirement: " + line)
        version = md.version(req.name)
        if req.specifier and not req.specifier.contains(version, prereleases=True):
            raise ValueError(line + " installed=" + version)
"""


def execution_environment(project: Path | str, *, prepare: bool = False,
                          root: Path | None = None) -> dict:
    """Single runtime authority. Read-only by default; install only in a project venv.
    Explicit H3AV_PYTHON is user-managed and never receives automatic installs.
    """
    import subprocess
    project = Path(project).resolve()
    root = resolve_root(root)
    reqs = _execution_requirements(project, root)
    explicit = bool(os.environ.get("H3AV_PYTHON"))
    local = project_python(project)
    cmd = find_python() if explicit else [str(local)]
    result = {"ok": False, "python": cmd, "source": "explicit" if explicit else "project_venv",
              "requirements": [str(p) for _, p in reqs], "detail": ""}
    def run(args, timeout=60):
        return subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout)
    if not explicit:
        folder = project / ".venv"
        if folder.is_symlink() or (folder.exists() and folder.resolve() != folder):
            raise ValueError("project .venv must not redirect outside the project")
        if not local.is_file():
            if not prepare:
                result["detail"] = "项目生成环境尚未准备；正式 run 或 run --prepare-only 会准备隔离环境，不启动模型。"
                return result
            proc = run([*find_python(), "-m", "venv", str(folder)], timeout=300)
            if proc.returncode or not local.is_file():
                result["detail"] = "创建项目 .venv 失败: " + proc.stderr[-1500:]
                return result
        if not (folder / "pyvenv.cfg").is_file():
            raise ValueError("project .venv lacks pyvenv.cfg; refusing automatic installation")
        # A venv/bin/python symlink is normal on POSIX; sys.prefix is the identity.
        # -I 会忽略 PYTHONIOENCODING，子进程按系统 locale 输出；父进程按 utf-8 解码，
        # 含中文的工程路径会被解码坏掉并误判环境不符。显式加 -X utf8 固定两侧编码。
        identity = run([*cmd, "-I", "-X", "utf8", "-c", "import sys;print(sys.prefix)"])
        if identity.returncode or Path(identity.stdout.strip()).resolve() != folder:
            raise ValueError("project .venv interpreter does not identify this environment")
    def probe():
        return run([*cmd, "-I", "-X", "utf8", "-c", _REQUIREMENT_PROBE, *[str(p) for _, p in reqs]])
    checked = probe()
    if checked.returncode and prepare and not explicit:
        for tag, path in reqs:
            proc = run([*cmd, "-m", "pip", "install", "-r", str(path)], timeout=300)
            (project / (".pip_" + tag + ".log")).write_text(
                proc.stdout + "\n" + proc.stderr, encoding="utf-8")
            if proc.returncode:
                result["detail"] = f"安装 {tag} 依赖失败: " + proc.stderr[-1500:]
                return result
        checked = probe()
    if checked.returncode:
        result["detail"] = checked.stderr[-1500:] + "\n" + "；".join(
            subprocess.list2cmdline([*cmd, "-m", "pip", "install", "-r", str(p)])
            for _, p in reqs)
        return result
    result["ok"] = True
    return result


def preflight_timeout(default: float = 1800.0) -> float:
    """Single authority for H3AV_PREFLIGHT_TIMEOUT_S parsing.

    Invalid, non-finite or non-positive values fall back to the default instead
    of silently disabling the timeout.
    """
    raw = os.environ.get("H3AV_PREFLIGHT_TIMEOUT_S", str(default))
    try:
        value = float(raw.strip() if isinstance(raw, str) else raw)
    except (TypeError, ValueError):
        return float(default)
    if not math.isfinite(value) or value <= 0:
        return float(default)
    return value


def terminate_process_tree(proc: subprocess.Popen, *, grace_seconds: float = 15.0) -> None:
    """Terminate a child and every descendant, then reap it."""
    if os.name == "nt":
        taskkill = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                                "System32", "taskkill.exe")
        subprocess.run([taskkill if os.path.isfile(taskkill) else "taskkill",
                        "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        import signal
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
    try:
        proc.wait(timeout=grace_seconds)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=grace_seconds)
        except subprocess.TimeoutExpired:
            pass


def wait_process_tree(proc: subprocess.Popen, timeout: float | None) -> int:
    """Wait for ``proc``; on timeout kill the whole tree and re-raise TimeoutExpired."""
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        terminate_process_tree(proc)
        raise


def atomic_write_if_changed(path: Path | str, data: bytes | str, *, encoding: str = "utf-8") -> bool:
    """Atomically replace ``path`` only when its bytes differ; return whether it wrote."""
    path = Path(path)
    payload = data.encode(encoding) if isinstance(data, str) else bytes(data)
    if path.is_file() and not path.is_symlink():
        try:
            if path.read_bytes() == payload:
                return False
        except OSError:
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload)
        os.replace(tmp_name, path)
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass
    return True


def read_json(path: Path | str, default=None, *, encoding: str = "utf-8"):
    try:
        return json.loads(Path(path).read_text(encoding=encoding))
    except (OSError, ValueError):
        return default


def write_json_atomic(path: Path | str, obj) -> None:
    atomic_write_if_changed(
        Path(path), json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def local_now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path | str) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
