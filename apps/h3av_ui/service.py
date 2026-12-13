"""Tkinter 工程台的后端：所有动作都经命令行。

规格第八条原则：**CLI 是唯一执行入口**——桌面工程台只管理项目、配置与
产物，真正的构建与生成仍然走 CLI。所以这个模块只做一件事：把命令行跑起来、
把它的输出读回来；界面层不碰任何生成逻辑。

为什么单独分一层：
- 界面只依赖这一层的返回值；
- 这一层不 import 任何界面框架，所以没有 Tkinter 也能测它（tests/test_h3av_ui.py）；
- 换界面（Tkinter / 别的壳）不用改这一层。

用法：
    svc = H3avService()
    svc.list_projects()
    svc.set_parameter("E:/work/proj", "sampler.cfg", "1.2", layer="project")
    for kind, line in svc.build("E:/work/proj", dry_run=True):
        print(kind, line)
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import Iterator

_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _hidden_kwargs() -> dict:
    """Windows 下 CLI 子进程不弹黑框；非 Windows 返回空。"""
    return {"creationflags": _CREATE_NO_WINDOW} if _CREATE_NO_WINDOW else {}

def _repo_root() -> Path:
    """`H3_SKILLPACK_ROOT`（校验过）优先；冻结后本文件在打包目录，不能代表仓库。"""
    env = os.environ.get("H3_SKILLPACK_ROOT")
    if env and (Path(env) / "scripts" / "h3av.py").is_file() \
            and (Path(env) / "tools" / "final_format.py").is_file():
        return Path(env).resolve()
    return Path(__file__).resolve().parents[2]


REPO = _repo_root()
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))
import runtime_paths  # noqa: E402  （冻结运行时协议：EXE 不能当 Python 用）


def projects_home() -> Path:
    """新建工程的默认父目录（与 Skillpack 安装目录分离）。"""
    return Path(os.environ.get("H3AV_PROJECTS_HOME") or (Path.home() / "H3Projects"))


class CliError(RuntimeError):
    """命令行没跑通：退出码 + 人话错误 + 原始 stderr。"""

    def __init__(self, code: int, message: str, stderr: str = ""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.stderr = stderr


class H3avService:
    """命令行后端。界面拿到的全是它的返回值，看不到 subprocess。"""

    def __init__(self, repo: Path | None = None, python: str | None = None,
                 timeout: int = 900):
        self.repo = Path(repo or REPO).resolve()
        self.python = python          # None = 运行时解析真实 Python（冻结后不能用 EXE）
        self.timeout = timeout
        self.cli = self.repo / "scripts" / "h3av.py"
        # 源码与冻结启动壳一致：[真实 python, h3av.py, ...]
        self._prefix = runtime_paths.py_cmd(self.cli, python=self.python)[:-1]

    # ---------------------------------------------------------------- 底层

    def _env(self) -> dict:
        env = dict(os.environ)
        env.setdefault("PYTHONUTF8", "1")
        env.setdefault("PYTHONIOENCODING", "utf-8")
        env["H3AV_BOOTSTRAP_DONE"] = "1"
        env["H3_SKILLPACK_ROOT"] = str(self.repo)
        return env

    def _run(self, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [*self._prefix, str(self.cli), *args], cwd=str(cwd) if cwd else None,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=self._env(), timeout=self.timeout, **_hidden_kwargs())

    def run_json(self, *args: str) -> dict:
        """跑一条命令并解析它的 JSON 输出（所有命令都有 --json）。"""
        proc = self._run([*args, "--json"])
        out = (proc.stdout or "").strip()
        if proc.returncode != 0:
            raise CliError(proc.returncode,
                           (proc.stderr or out or f"命令失败：{' '.join(args)}").strip()[:500],
                           proc.stderr or "")
        try:
            return json.loads(out) if out else {}
        except ValueError as ex:
            raise CliError(proc.returncode, f"命令输出不是 JSON：{ex}", out[:500]) from ex

    def stream(self, args: list[str], cwd: Path | None = None) -> Iterator[tuple[str, str]]:
        """跑一条长命令，逐行吐 (stdout|stderr, 行)。

        stdout/stderr 必须并行消费：先阻塞读 stdout 再读 stderr，子进程写满 stderr
        管道（Windows 约 64KB）就会卡死，长构建/生成日志正好容易触发。
        """
        proc = subprocess.Popen(
            [*self._prefix, *args], cwd=str(cwd) if cwd else None,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", env=self._env(), bufsize=1,
            **_hidden_kwargs())
        lines: queue.Queue = queue.Queue()

        def pump(pipe, tag: str) -> None:
            try:
                for line in iter(pipe.readline, ""):
                    lines.put((tag, line.rstrip("\n")))
            finally:
                try:
                    pipe.close()
                except Exception:
                    pass
                lines.put((None, None))

        assert proc.stdout is not None and proc.stderr is not None
        readers = [threading.Thread(target=pump, args=(proc.stdout, "out"), daemon=True),
                   threading.Thread(target=pump, args=(proc.stderr, "err"), daemon=True)]
        for t in readers:
            t.start()
        try:
            alive = len(readers)
            while alive:
                tag, line = lines.get()
                if tag is None:
                    alive -= 1
                    continue
                yield tag, line
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=30)

    # ---------------------------------------------------------------- 项目

    def list_projects(self) -> list[dict]:
        return self.run_json("project", "list").get("projects") or []

    def add_project(self, path: str) -> dict:
        return self.run_json("project", "add", str(path)).get("project") or {}

    def create_project(self, *, directory: str | None = None, name: str | None = None,
                       template: str = "dance", projects_home: str | None = None,
                       force: bool = False, engine: str = "auto") -> dict:
        """新建工程骨架并登记（走 `project create`，界面不自己写文件）。

        engine=auto 由 CLI 在建工程时探测一次并写死；comfyui/tela 是显式选择，
        UI 不自己判断能力，显式 tela 不可用时 CLI 直接失败并带回原因。
        """
        args = ["project", "create"]
        if directory:
            args.append(str(directory))
        if name:
            args += ["--name", str(name)]
        args += ["--template", template]
        if engine:
            args += ["--engine", str(engine)]
        if projects_home:
            args += ["--projects-home", str(projects_home)]
        if force:
            args.append("--force")
        return self.run_json(*args)

    def run_project(self, path: str, *, dry_run: bool = False) -> Iterator[tuple[str, str]]:
        """无人值守「构建 + 生成」：与项目目录里的 H3AutoVideo.bat 同一入口。"""
        yield from self.stream([str(self.cli), "project", "run", str(path)]
                               + (["--dry-run"] if dry_run else []))

    def remove_project(self, path: str) -> dict:
        return self.run_json("project", "remove", str(path))

    def show_project(self, path: str) -> dict:
        return self.run_json("project", "show", str(path))

    def read_resolution(self, path: str) -> dict:
        """构建期写下的 reference-resolution.json（只读产物，界面不重新解析）。"""
        return self.run_json("project", "resolution", str(path))

    # ---------------------------------------------------------------- 引擎

    def engine_list(self, project: str) -> dict:
        """只读检查两份引擎视图；不写 engine-views.json。"""
        return self.run_json("project", "engine", "list", str(project))

    def engine_validate(self, project: str, engine: str) -> dict:
        """校验目标引擎。退出码 2 也带回报告，界面要显示问题而不是只弹失败。"""
        proc = self._run(["project", "engine", "validate", str(project),
                          "--engine", str(engine), "--json"])
        out = (proc.stdout or "").strip()
        try:
            report = json.loads(out) if out else {}
        except ValueError:
            report = {}
        if not isinstance(report, dict) or not report:
            raise CliError(proc.returncode,
                           (proc.stderr or out or "引擎校验没有返回报告").strip()[:500],
                           proc.stderr or "")
        return report

    def engine_derive(self, project: str, engine: str, *, force: bool = False,
                      checkpoint: str = "", quant: str = "") -> dict:
        args = ["project", "engine", "derive", str(project), "--to", str(engine)]
        if force:
            args.append("--force")
        if checkpoint:
            args += ["--checkpoint", str(checkpoint)]
        if quant:
            args += ["--quant", str(quant)]
        return self.run_json(*args)

    def engine_switch(self, project: str, engine: str, *, force: bool = False,
                      checkpoint: str = "", quant: str = "") -> dict:
        args = ["project", "engine", "switch", str(project), "--to", str(engine)]
        if force:
            args.append("--force")
        if checkpoint:
            args += ["--checkpoint", str(checkpoint)]
        if quant:
            args += ["--quant", str(quant)]
        return self.run_json(*args)

    def engine_refresh_route(self, project: str, *, apply: bool = False) -> dict:
        """重检引擎能力门（P8-A refresh）。默认只报告；apply=True 才写配置。

        路由判定全部在 CLI 里，UI 只负责展示和二次确认，不复制能力逻辑。
        """
        args = ["project", "engine", "refresh", str(project)]
        if apply:
            args.append("--yes")
        return self.run_json(*args)

    def engines_scan(self, project: str | None = None, *,
                     probe_runtime: bool = True) -> dict:
        """扫描本机 ComfyUI / Tela；找不到也返回结果，不抛异常。"""
        args = ["engines", "scan"]
        if project:
            args += ["--project", str(project)]
        if not probe_runtime:
            args.append("--no-runtime")
        return self.run_json(*args)

    def engines_set_paths(self, *, comfyui_root: str | None = None,
                          tela_bin: str | None = None,
                          tela_models: str | None = None) -> dict:
        """保存用户在文件浏览器里选中的路径；只写 H3AV_HOME 下的配置。"""
        args = ["engines", "set"]
        if comfyui_root is not None:
            args += ["--comfyui-root", str(comfyui_root)]
        if tela_bin is not None:
            args += ["--tela-bin", str(tela_bin)]
        if tela_models is not None:
            args += ["--tela-models", str(tela_models)]
        return self.run_json(*args)

    # ---------------------------------------------------------------- 配置

    def config_layers(self, project: str) -> dict:
        return self.run_json("config", "layers", str(project)).get("layers") or {}

    def config_show(self, project: str, job: str | None = None) -> dict:
        args = ["config", "show", str(project)]
        if job:
            args += ["--job", job]
        return self.run_json(*args)

    def set_parameter(self, project: str, parameter: str, value: str, *,
                      layer: str = "project", job: str | None = None,
                      run: str | None = None, engine: str | None = None,
                      from_seg: str = "", to_seg: str = "",
                      force: bool = False) -> dict:
        args = ["config", "set", str(project), parameter, str(value), "--layer", layer]
        if job:
            args += ["--job", job]
        if run:
            args += ["--run", run]
        if engine:
            args += ["--engine", engine]
        if from_seg:
            args += ["--from", str(from_seg)]
        if to_seg:
            args += ["--to", str(to_seg)]
        if force:
            args += ["--force"]
        return self.run_json(*args)

    def set_control(self, project: str, control: str, value: str, *,
                    layer: str = "project", job: str | None = None) -> dict:
        """工程策略控制项的正式写入接口（走 config set，不需要 --force）。"""
        return self.set_parameter(project, control, value, layer=layer, job=job)

    def unset_parameter(self, project: str, parameter: str, *,
                        layer: str = "project", job: str | None = None,
                        run: str | None = None, engine: str | None = None) -> dict:
        args = ["config", "unset", str(project), parameter, "--layer", layer]
        if job:
            args += ["--job", job]
        if run:
            args += ["--run", run]
        if engine:
            args += ["--engine", engine]
        return self.run_json(*args)

    # ---------------------------------------------------------------- 目录

    def list_parameters(self, project: str | None = None,
                        engine: str | None = None) -> dict:
        args = ["params", "list"]
        if project:
            args += ["--project", str(project)]
        if engine:
            args += ["--engine", engine]
        return self.run_json(*args)

    def check_parameters(self, project: str) -> dict:
        return self.run_json("params", "check", "--project", str(project))

    def list_models(self, engine: str | None = None,
                    project: str | None = None) -> dict:
        args = ["models", "list"]
        if engine:
            args += ["--engine", engine]
        if project:
            args += ["--project", str(project)]
        return self.run_json(*args)

    # ---------------------------------------------------------------- 任务

    def list_tasks(self, project: str) -> list[dict]:
        """工程任务列表；界面只读状态，启动/暂停/停止都走 CLI。"""
        return self.run_json("task", "list", str(project)).get("tasks") or []

    def task_status(self, project: str, task_id: str | None = None) -> dict:
        args = ["task", "status", str(project)]
        if task_id:
            args += ["--id", str(task_id)]
        return self.run_json(*args)

    def task_start(self, project: str, *, segments: str = "",
                   from_seg: str = "", to_seg: str = "",
                   build_only: bool = False, generate_only: bool = False,
                   dry_run: bool = False) -> dict:
        args = ["task", "start", str(project)]
        if segments:
            args += ["--segments", str(segments)]
        if from_seg:
            args += ["--from", str(from_seg)]
        if to_seg:
            args += ["--to", str(to_seg)]
        if build_only:
            args.append("--build-only")
        if generate_only:
            args.append("--generate-only")
        if dry_run:
            args.append("--dry-run")
        return self.run_json(*args)

    def task_rerun(self, project: str, *, segments: str = "",
                   from_seg: str = "", to_seg: str = "",
                   purge: bool = False, dry_run: bool = False) -> dict:
        args = ["task", "rerun", str(project)]
        if segments:
            args += ["--segments", str(segments)]
        if from_seg:
            args += ["--from", str(from_seg)]
        if to_seg:
            args += ["--to", str(to_seg)]
        if purge:
            args.append("--purge")
        if dry_run:
            args.append("--dry-run")
        return self.run_json(*args)

    def task_control(self, project: str, action: str, *,
                     task_id: str | None = None) -> dict:
        if action not in ("pause", "resume", "stop"):
            raise CliError(2, f"未知任务动作：{action}")
        args = ["task", action, str(project)]
        if task_id:
            args += ["--id", str(task_id)]
        return self.run_json(*args)

    def task_logs(self, project: str, task_id: str | None = None,
                  lines: int = 120) -> list[str]:
        args = ["task", "logs", str(project), "--lines", str(int(lines))]
        if task_id:
            args += ["--id", str(task_id)]
        return self.run_json(*args).get("lines") or []

    # ---------------------------------------------------------------- 成片预览与播放

    def playback_timeline(self, project: str, write: bool = False) -> dict:
        """把已完成段合成一条可连续播放的 preview.mp4（原子替换，不覆盖正在播放的文件）。"""
        args = ["project", "playback", "timeline", str(project)]
        if write:
            args.append("--write")
        return self.run_json(*args)

    def playback_capability(self) -> dict:
        """播放器后端能力：mpv（可暂停/进度）或系统播放器（如实降级）。"""
        return self.run_json("project", "playback", "capability")

    def playback_open(self, project: str, file: str | None = None) -> dict:
        args = ["project", "playback", "open", str(project)]
        if file:
            args += ["--file", str(file)]
        return self.run_json(*args)

    def playback_control(self, action: str, arg: str | None = None) -> dict:
        args = ["project", "playback", "control", action]
        if arg is not None:
            args += ["--arg", str(arg)]
        return self.run_json(*args)

    # ---------------------------------------------------------------- 执行

    def build(self, project: str, dry_run: bool = False) -> Iterator[tuple[str, str]]:
        """跑工程的构建（task/build.py）。构建写工程文件，生成走 run_all.py。"""
        root = Path(project).resolve()
        script = root / "task" / "build.py"
        if not script.is_file():
            raise CliError(2, f"工程里没有 task/build.py：{root}")
        self._require_engine_permit(root)
        args = [str(script)] + (["--dry-run"] if dry_run else [])
        yield from self.stream(args, cwd=root)

    def generate(self, project: str, extra: list[str] | None = None) -> Iterator[tuple[str, str]]:
        """跑工程的生成（run_all.py）。"""
        root = Path(project).resolve()
        script = root / "run_all.py"
        if not script.is_file():
            raise CliError(2, f"工程里没有 run_all.py：{root}")
        self._require_engine_permit(root)
        yield from self.stream([str(script), *(extra or [])], cwd=root)

    @staticmethod
    def _require_engine_permit(root: Path) -> None:
        """工程台不是后门：执行前必须过同一套引擎许可守卫。"""
        try:
            import engine_retire_gate
        except Exception as exc:  # noqa: BLE001 — 守卫不可用且工程有策略时不能盲跑
            if (root / "engine-policy.json").is_file():
                raise CliError(3, f"引擎许可守卫不可用，拒绝执行：{exc}") from exc
            return
        permit = engine_retire_gate.enforce(root)
        if not permit["allowed"]:
            raise CliError(3, f"{permit['code']}（{permit['engine']}）：{permit['reason']}")
