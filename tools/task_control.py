#!/usr/bin/env python3
"""工程任务生命周期（task-state/v1 + task-control/v1）。

TaskController 只负责**进程与状态**，不重新实现构建或生成：
  - 启动：派生一个后台 worker，worker 调 `project_cli.py project run`；
  - 状态：`runs/<task_id>/task-state.json` 是唯一状态源；
  - 暂停/继续/停止：写 `runs/<task_id>/control.json`，Runner 在段边界读取；
  - 日志：子进程 stdout/stderr 全量落到 `runs/<task_id>/task.log`。

设计边界：
  - 暂停不是挂起进程，而是让 Runner 在**当前段完成后**停在段边界；
  - 停止先写 stop 请求，Runner 在段边界退出；超过宽限期才终止进程树；
  - 不伪造“已暂停/已停止”：状态只反映 control 文件与真实进程。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))
import runtime_paths  # noqa: E402

STATE_SCHEMA = "task-state/v1"
CONTROL_SCHEMA = "task-control/v1"
RUNS = "runs"
ACTIVE_STATES = {"queued", "running", "pause_requested", "paused",
                 "stop_requested", "stopping"}
TERMINAL_STATES = {"completed", "failed", "cancelled", "lost"}
STOP_GRACE_S = 30.0
POLL_S = 0.5


class TaskError(ValueError):
    pass


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def _runs_dir(project: Path) -> Path:
    return project / RUNS


def task_dir(project: Path, task_id: str) -> Path:
    return _runs_dir(project) / task_id


def state_path(project: Path, task_id: str) -> Path:
    return task_dir(project, task_id) / "task-state.json"


def control_path(project: Path, task_id: str) -> Path:
    return task_dir(project, task_id) / "control.json"


def read_state(path: Path) -> dict:
    data = read_json(path)
    if not isinstance(data, dict) or data.get("schema") != STATE_SCHEMA:
        raise TaskError(f"不是合法的任务状态：{path}")
    return data


def update_state(path: Path, **fields) -> dict:
    data = read_state(path)
    data.update(fields)
    data["updated_at"] = now()
    write_json_atomic(path, data)
    return data


def write_control(project: Path, task_id: str, action: str) -> dict:
    if action not in ("run", "pause", "stop"):
        raise TaskError(f"未知控制动作：{action}")
    data = {"schema": CONTROL_SCHEMA, "action": action,
            "requested_at": now()}
    write_json_atomic(control_path(project, task_id), data)
    return data


def control_action(project: Path, task_id: str) -> str:
    data = read_json(control_path(project, task_id)) or {}
    action = str(data.get("action") or "run")
    return action if action in ("run", "pause", "stop") else "run"


def list_tasks(project: Path) -> list[dict]:
    root = _runs_dir(project)
    rows = []
    if root.is_dir():
        for folder in root.iterdir():
            state = folder / "task-state.json"
            if not folder.is_dir() or not state.is_file():
                continue
            data = read_json(state)
            if isinstance(data, dict):
                rows.append(data)
    rows.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
    return rows


def active_tasks(project: Path) -> list[dict]:
    return [t for t in list_tasks(project) if t.get("state") in ACTIVE_STATES]


def find_task(project: Path, task_id: str | None, *,
              active_only: bool = False) -> dict:
    rows = list_tasks(project)
    if task_id:
        for row in rows:
            if row.get("task_id") == task_id:
                return row
        raise TaskError(f"任务不存在：{task_id}")
    if active_only:
        rows = [t for t in rows if t.get("state") in ACTIVE_STATES]
        if not rows:
            raise TaskError("工程没有未结束任务")
    if not rows:
        raise TaskError("工程还没有任务")
    return rows[0]


def pid_alive(pid) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _new_task_id(project: Path) -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for _ in range(20):
        candidate = f"task-{stamp}-{uuid.uuid4().hex[:4]}"
        if not task_dir(project, candidate).exists():
            return candidate
    raise TaskError("无法生成唯一 task id")


def _spawn_worker(project: Path, state_file: Path) -> int:
    cmd = runtime_paths.py_cmd(Path(__file__).resolve(), cwd=project)
    cmd += ["__worker", str(state_file)]
    kwargs = {
        "cwd": str(project),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                                   | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
                                   | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(cmd, **kwargs)
    return int(proc.pid)


def _seg_id(value: str) -> str:
    """用户写 3 / S3 / S03 都归一成 S03；其他 id 原样保留。"""
    text = str(value or "").strip().upper()
    if re.fullmatch(r"\d+", text):
        return f"S{int(text):02d}"
    m = re.fullmatch(r"S(\d+)", text)
    if m:
        return f"S{int(m.group(1)):02d}"
    return text


def _seg_list(value: str) -> str:
    parts = [x.strip() for x in str(value or "").split(",") if x.strip()]
    return ",".join(_seg_id(x) for x in parts)


def _scope_label(segments: str = "", from_seg: str = "",
                 to_seg: str = "") -> str:
    def num(value: str) -> str:
        sid = _seg_id(value)
        return sid[1:].lstrip("0") or "0" if re.fullmatch(r"S\d+", sid) else sid

    if segments:
        return "第 " + "、".join(num(x) for x in _seg_list(segments).split(",")) + " 段"
    if from_seg and to_seg:
        return f"第 {num(from_seg)} 到第 {num(to_seg)} 段"
    if from_seg:
        return f"第 {num(from_seg)} 段起"
    if to_seg:
        return f"到第 {num(to_seg)} 段"
    return "全片"


def _initial_segments(project: Path, segments: str = "", from_seg: str = "",
                      to_seg: str = "") -> dict:
    """Seed per-segment task facts (PENDING/SKIPPED) from project.json scenes."""
    raw = read_json(project / "project.json", {}) or {}
    scenes = raw.get("scenes") if isinstance(raw, dict) else None
    if not isinstance(scenes, list):
        return {}
    ids = [str(s.get("id")) for s in scenes if isinstance(s, dict) and s.get("id")]

    def norm(v: str) -> str:
        text = str(v or "").strip().upper()
        m = re.fullmatch(r"(?:SEG|S)?0*(\d+)", text)
        return m.group(1) if m else text

    wanted: set[str] | None = None
    if segments:
        tokens = [norm(x) for x in str(segments).split(",") if x.strip()]
        wanted = {sid for sid in ids if norm(sid) in tokens}
    elif from_seg or to_seg:
        lo = norm(from_seg) if from_seg else None
        hi = norm(to_seg) if to_seg else None
        picked = []
        for sid in ids:
            n = norm(sid)
            if lo is not None and n.isdigit() and lo.isdigit() and int(n) < int(lo):
                continue
            if hi is not None and n.isdigit() and hi.isdigit() and int(n) > int(hi):
                continue
            picked.append(sid)
        wanted = set(picked)
    out = {}
    for sid in ids:
        out[sid] = {"status": "PENDING" if wanted is None or sid in wanted else "SKIPPED"}
    return out


def start_task(project: Path, *, task_id: str | None = None,
               build_only: bool = False, generate_only: bool = False,
               dry_run: bool = False, build_args: list[str] | None = None,
               run_args: list[str] | None = None,
               segments: str = "", from_seg: str = "",
               to_seg: str = "") -> dict:
    project = project.expanduser().resolve()
    if not (project / "project.json").is_file():
        raise TaskError(f"不是工程目录（缺 project.json）：{project}")
    import reading_receipt as reading
    try:
        required = reading.execution_scope(build_only=build_only, generate_only=generate_only,
                                           dry_run=dry_run, build_args=build_args)
        reading.require_scope(project, required)
    except ValueError as exc:
        raise TaskError(f"E_DELIVERY_SCOPE_BLOCKED: {exc}") from exc
    if active_tasks(project):
        ids = "、".join(str(t.get("task_id")) for t in active_tasks(project))
        raise TaskError(f"工程已有未结束任务：{ids}")
    # 后台任务不是旁路：起 worker 前先过引擎许可，别把注定 BLOCKED 的任务写进队列。
    import engine_retire_gate
    permit = engine_retire_gate.enforce(project)
    if not permit.get("allowed"):
        raise TaskError(f"{permit['code']}（引擎 {permit['engine']}）：{permit['reason']}")
    if task_id:
        if not task_id.replace("-", "").replace("_", "").isalnum():
            raise TaskError("task id 只允许字母、数字、短横线和下划线")
        if task_dir(project, task_id).exists():
            raise TaskError(f"task id 已存在：{task_id}")
    else:
        task_id = _new_task_id(project)
    if segments and (from_seg or to_seg):
        raise TaskError("--segments 与 --from/--to 不能同时用")

    # TaskController owns process lifecycle only; probe control Python, never install.
    gate_env = runtime_paths.gate_python_state()
    if not gate_env["ok"]:
        raise TaskError("E_SCHEMA_UNAVAILABLE: " + subprocess.list2cmdline(gate_env["install"])
                        + " | " + gate_env["detail"])
    folder = task_dir(project, task_id)
    log_file = folder / "task.log"
    folder.mkdir(parents=True, exist_ok=False)

    cmd = runtime_paths.py_cmd(ROOT / "tools" / "project_cli.py", cwd=project)
    cmd += ["project", "run", str(project)]
    if build_only:
        cmd.append("--build-only")
    if generate_only:
        cmd.append("--generate-only")
    if dry_run:
        cmd.append("--dry-run")
    for arg in build_args or []:
        cmd.append(f"--build-arg={arg}")
    extra = list(run_args or [])
    if segments:
        extra += ["--segments", _seg_list(segments)]
    if from_seg:
        extra += ["--from-seg", _seg_id(from_seg)]
    if to_seg:
        extra += ["--to-seg", _seg_id(to_seg)]
    if not any(str(a) in ("--silent", "--no-interactive") for a in extra):
        extra = ["--silent"] + extra
    for arg in extra:
        cmd.append(f"--run-arg={arg}")

    state = {
        "schema": STATE_SCHEMA,
        "task_id": task_id,
        "project": str(project),
        "state": "queued",
        "phase": "queued",
        "pid": None,
        "worker_pid": None,
        "created_at": now(),
        "started_at": None,
        "updated_at": now(),
        "finished_at": None,
        "exit_code": None,
        "error": None,
        "command": cmd,
        "log": log_file.relative_to(project).as_posix(),
        "control": control_path(project, task_id).relative_to(project).as_posix(),
        "segments": _initial_segments(project, segments, from_seg, to_seg),
    }
    write_json_atomic(folder / "task-state.json", state)
    write_control(project, task_id, "run")
    try:
        worker = _spawn_worker(project, folder / "task-state.json")
    except Exception as ex:
        state = {"state": "failed", "error": str(ex), "finished_at": now()}
        try:
            update_state(folder / "task-state.json", **state)
        except Exception as state_ex:
            print(f"# task {task_id} failed to persist spawn error: "
                  f"{type(state_ex).__name__}: {state_ex}; original={type(ex).__name__}: {ex}",
                  file=sys.stderr, flush=True)
        raise TaskError(f"启动任务 worker 失败：{ex}") from ex
    update_state(folder / "task-state.json", worker_pid=worker)
    return read_state(folder / "task-state.json")


def _kill_tree(pid: int) -> None:
    if not pid:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return
    try:
        os.killpg(pid, signal.SIGTERM)
    except OSError:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass


def _worker(state_file: Path) -> int:
    state = read_state(state_file)
    project = Path(state["project"]).resolve()
    task_id = state["task_id"]
    log_file = project / state["log"]
    log_file.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["H3AV_TASK_STATE"] = str(state_file)
    env["H3AV_CONTROL_FILE"] = str(project / state["control"])
    # Agent/detached mode owns its engine inside the detached worker session;
    # closing the AI console or a status-query timeout must not stop the engine.
    env["H3AV_TASK_OWN_ENGINE"] = "1"
    proc = None
    try:
        update_state(state_file, state="running", phase="starting",
                     started_at=now(), worker_pid=os.getpid())
        kwargs = {
            "cwd": str(project),
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "env": env,
            "bufsize": 1,
        }
        if os.name == "nt":
            kwargs["creationflags"] = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
                                       | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
        else:
            kwargs["start_new_session"] = True
        with log_file.open("a", encoding="utf-8", errors="replace", buffering=1) as log:
            log.write(f"# task {task_id} started {now()}\n")
            log.write("# " + " ".join(state["command"]) + "\n")
            proc = subprocess.Popen(state["command"], **kwargs)
            update_state(state_file, pid=int(proc.pid), phase="running")

            def pump(pipe, stream):
                try:
                    for line in pipe:
                        stream.write(line)
                except Exception:
                    pass

            reader = threading.Thread(target=pump, args=(proc.stdout, log), daemon=True)
            reader.start()
            stop_at = None
            while True:
                rc = proc.poll()
                if rc is not None:
                    break
                action = control_action(project, task_id)
                if action == "stop":
                    if stop_at is None:
                        stop_at = time.time()
                        update_state(state_file, state="stopping", phase="stopping")
                        log.write(f"# stop requested at {now()}，等待 Runner 在段边界退出\n")
                    elif time.time() - stop_at > STOP_GRACE_S:
                        log.write(f"# stop 超过 {STOP_GRACE_S:g}s，终止进程树\n")
                        _kill_tree(int(proc.pid))
                        try:
                            proc.wait(timeout=5)
                        except Exception:
                            try:
                                proc.kill()
                            except Exception:
                                pass
                        break
                elif action == "run" and stop_at is not None:
                    stop_at = None
                time.sleep(POLL_S)
            reader.join(timeout=5)
            rc = proc.wait()
            final = "completed" if rc == 0 else "failed"
            if stop_at is not None or rc in (130, -15, -9):
                final = "cancelled"
            update_state(state_file, state=final, phase="done", exit_code=rc,
                         finished_at=now())
            log.write(f"# task {task_id} {final} exit={rc} at {now()}\n")
        return 0 if final == "completed" else 1
    except Exception as ex:
        original = f"{type(ex).__name__}: {ex}"
        fallback_errors = []
        try:
            update_state(state_file, state="failed", phase="done", error=original,
                         finished_at=now())
        except Exception as state_ex:
            fallback_errors.append(f"state={type(state_ex).__name__}: {state_ex}")
        try:
            with log_file.open("a", encoding="utf-8", errors="replace") as log:
                log.write(f"# worker error: {original}\n")
        except Exception as log_ex:
            fallback_errors.append(f"log={type(log_ex).__name__}: {log_ex}")
        if fallback_errors:
            print(f"# task {task_id} worker failed: {original}; "
                  f"fallback errors: {'; '.join(fallback_errors)}",
                  file=sys.stderr, flush=True)
        if proc and proc.poll() is None:
            _kill_tree(int(proc.pid))
        return 1


def status_payload(project: Path, task_id: str | None = None) -> dict:
    state = find_task(project, task_id)
    path = state_path(project, state["task_id"])
    alive = pid_alive(state.get("pid")) if state.get("state") in ACTIVE_STATES else False
    attention = None
    if state.get("state") in ACTIVE_STATES and not alive:
        attention = "进程已退出但状态未落终态；可看 task.log 或再查一次"
    result = dict(state)
    result["alive"] = alive
    result["attention"] = attention
    result["state_path"] = str(path)
    result["log_path"] = str(project / state.get("log", ""))
    return result


def monitor_task(project: Path, task_id: str, *, with_log=True) -> dict:
    """Read a bounded snapshot and offer controls only for this live local task."""
    import hashlib
    if not task_id or not task_id.replace("-", "").replace("_", "").isalnum():
        raise TaskError("需要明确的合法任务 ID")
    project = project.resolve()
    folder = task_dir(project, task_id)
    state_file = state_path(project, task_id)
    control = control_path(project, task_id)
    log = folder / "task.log"
    for path in (folder, state_file, control, log):
        if path.resolve() != path:
            raise TaskError("任务路径发生重定向")
    state = read_state(state_file)
    if state.get("task_id") != task_id:
        raise TaskError("任务 ID 与目录不匹配")
    local = bool(state.get("project")) and Path(state["project"]).resolve() == project
    alive = local and state.get("state") in ACTIVE_STATES and pid_alive(state.get("pid"))
    note = ""
    if not local:
        note = "记录来自其他工程位置，只允许查看"
    elif not alive and state.get("state") in ACTIVE_STATES:
        note = "进程未运行或无法确认，已禁用控制"
    request = read_json(control, {}) or {}
    revision = hashlib.sha256(json.dumps([state, request], sort_keys=True).encode()).hexdigest()
    # Keep actual Runner state intact. Show pending requests until a boundary acknowledges them.
    if alive and isinstance(request, dict):
        action = request.get("action")
        if action == "stop" and state["state"] != "stopping":
            state["state"] = "stop_requested"
        elif action == "pause" and state["state"] == "running":
            state["state"] = "pause_requested"
        elif action == "run" and state["state"] == "paused":
            state["state"] = "resume_requested"
    actions = {"running": ["pause", "stop"], "paused": ["resume", "stop"],
               "pause_requested": ["stop"]}.get(state.get("state"), []) if alive else []
    tail = ""
    if with_log and log.is_file():
        with log.open("rb") as stream:
            stream.seek(max(0, stream.seek(0, 2) - 65536))
            tail = "\n".join(stream.read(65536).decode("utf-8", "replace").splitlines()[-80:])
    return dict(state, alive=alive, attention=note, actions=actions, tail=tail,
                log_path=str(log), state_path=str(state_file),
                revision=revision)


def request_control(project: Path, task_id: str | None, action: str, *, expected=None) -> dict:
    if expected is not None:
        state = monitor_task(project, task_id, with_log=False)
        if state["revision"] != expected or ("resume" if action == "run" else action) not in state["actions"]:
            raise TaskError("任务状态已变化或操作不可用，请刷新后确认")
    else:
        state = find_task(project, task_id, active_only=True)
    if state.get("state") in TERMINAL_STATES:
        raise TaskError(f"任务已结束：{state['task_id']}")
    write_control(project, state["task_id"], action)
    if expected is not None:
        # The Runner owns task-state.json and can finish while the user confirms.
        return monitor_task(project, task_id, with_log=False)
    field = {"pause": "pause_requested", "run": "running",
             "stop": "stop_requested"}[action]
    update_state(state_path(project, state["task_id"]), state=field)
    return read_state(state_path(project, state["task_id"]))


def reset_task(project: Path, *, purge: bool = False, keep_state: bool = False,
               keep_log: bool = False, dry_run: bool = False) -> dict:
    """把旧产物/日志/状态移出正式路径，让下一次运行真正从零开始。

    默认是**可恢复归档**：移到 `runs/reset-<时间戳>/`，不直接删除；
    `--purge` 才删除。`--keep-state` 保留 `.run_state.json`（只重跑缺失产物），
    `--keep-log` 保留旧 `run.log`。
    """
    project = project.expanduser().resolve()
    if not (project / "project.json").is_file():
        raise TaskError(f"不是工程目录（缺 project.json）：{project}")
    running = active_tasks(project)
    if running:
        ids = "、".join(str(t.get("task_id")) for t in running)
        raise TaskError(f"工程有未结束任务，拒绝 reset：{ids}")
    targets: list[Path] = []
    segments = project / "segments"
    if segments.is_dir():
        targets += sorted(p for p in segments.glob("*.mp4") if p.is_file())
    merged = project / "output" / "merged.mp4"
    if merged.is_file():
        targets.append(merged)
    old_log = project / "run.log"
    if old_log.is_file() and not keep_log:
        targets.append(old_log)
    old_state = project / ".run_state.json"
    if old_state.is_file() and not keep_state:
        targets.append(old_state)
    if not targets:
        return {"ok": True, "project": str(project), "removed": [],
                "archive": None, "purge": purge, "message": "没有需要 reset 的旧产物"}

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    archive = _runs_dir(project) / f"reset-{stamp}"
    if not purge:
        n = 1
        while archive.exists():
            archive = _runs_dir(project) / f"reset-{stamp}-{n}"
            n += 1
    plan = [str(p.relative_to(project)) for p in targets]
    if dry_run:
        return {"ok": True, "project": str(project), "removed": [],
                "would_remove": plan,
                "archive": None if purge else str(archive),
                "purge": purge, "dry_run": True}

    removed = []
    if purge:
        for path in targets:
            path.unlink()
            removed.append(str(path.relative_to(project)))
        return {"ok": True, "project": str(project), "removed": removed,
                "archive": None, "purge": True}

    for path in targets:
        rel = path.relative_to(project)
        dest = archive / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.replace(path, dest)
        removed.append(rel.as_posix())
    return {"ok": True, "project": str(project), "removed": removed,
            "archive": str(archive), "purge": False,
            "message": "旧产物已移出正式路径；下一次 project run 会重新生成"}


def rerun_task(project: Path, *, segments: str = "", from_seg: str = "",
               to_seg: str = "", purge: bool = False,
               dry_run: bool = False) -> dict:
    """用户级“重跑”入口：不再让用户组合 force-rerun / reset / 日志清理。

    - 不带段范围：归档旧产物、run.log、.run_state.json，然后构建+生成全片；
    - 带 --segments / --from-seg / --to-seg：只强制重跑这些段，保留其他段与状态；
    - --purge：整片重跑时直接删除旧文件，不归档；
    - --dry-run：只报告会做什么，不启动任务。
    """
    project = project.expanduser().resolve()
    if not (project / "project.json").is_file():
        raise TaskError(f"不是工程目录（缺 project.json）：{project}")
    running = active_tasks(project)
    if running:
        ids = "、".join(str(t.get("task_id")) for t in running)
        raise TaskError(f"工程有未结束任务，拒绝重跑：{ids}")
    if not dry_run:
        import reading_receipt as reading
        import engine_retire_gate
        try:
            reading.require_scope(project, "generate")
        except ValueError as exc:
            raise TaskError(f"E_DELIVERY_SCOPE_BLOCKED: {exc}") from exc
        permit = engine_retire_gate.enforce(project)
        if not permit.get("allowed"):
            raise TaskError(f"{permit['code']}: {permit['reason']}")
        # Check before reset, not after moving or deleting old outputs.
        # This validates compilation prerequisites, not the future build result.
        cmd = runtime_paths.py_cmd(ROOT / "scripts/h3av.py", cwd=project)
        proc = subprocess.run(cmd + ["build", "--project", str(project), "--preflight-only"],
                              cwd=project, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode:
            raise TaskError("rerun blocked before changing old outputs:\n" + (proc.stdout + proc.stderr)[-4000:])
    selected = bool(segments or from_seg or to_seg)
    if selected:
        if segments and (from_seg or to_seg):
            raise TaskError("--segments 与 --from/--to 不能同时用")
        if purge:
            raise TaskError("--purge 只用于整片重跑；只重跑部分段请直接指定段范围")
        if dry_run:
            return {"ok": True, "mode": "segments", "dry_run": True,
                    "segments": _seg_list(segments),
                    "from_seg": _seg_id(from_seg), "to_seg": _seg_id(to_seg),
                    "scope": _scope_label(segments, from_seg, to_seg),
                    "message": f"将强制重跑{_scope_label(segments, from_seg, to_seg)}，"
                               "旧产物备份为 .prev，其他段保留"}
        result = start_task(project, run_args=["--force-rerun", "--retry-failed"],
                            segments=segments, from_seg=from_seg,
                            to_seg=to_seg)
        result["mode"] = "segments"
        result["scope"] = _scope_label(segments, from_seg, to_seg)
        return result

    reset = reset_task(project, purge=purge, dry_run=dry_run)
    if dry_run:
        return {"ok": True, "mode": "all", "dry_run": True, "reset": reset,
                "scope": "全片"}
    result = start_task(project)
    result["mode"] = "all"
    result["scope"] = "全片"
    result["reset"] = reset
    return result


def tail_log(project: Path, task_id: str | None, lines: int = 30) -> list[str]:
    state = find_task(project, task_id)
    path = project / state.get("log", "")
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8", errors="replace") as f:
        return f.readlines()[-max(1, lines):]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="工程任务生命周期（task-state/v1）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("start", help="后台启动构建/生成任务")
    st.add_argument("project")
    st.add_argument("--id", dest="task_id")
    g = st.add_mutually_exclusive_group()
    g.add_argument("--build-only", action="store_true")
    g.add_argument("--generate-only", action="store_true")
    st.add_argument("--dry-run", action="store_true")
    st.add_argument("--build-arg", action="append", default=[])
    st.add_argument("--run-arg", action="append", default=[])
    st.add_argument("--segments", help="只跑这些段，如 1,5 或 S01,S05")
    st.add_argument("--from", "--from-seg", dest="from_seg",
                    help="起始段，如 3 或 S03")
    st.add_argument("--to", "--to-seg", dest="to_seg",
                    help="结束段，如 7 或 S07")
    st.add_argument("--json", action="store_true")
    ls = sub.add_parser("list", help="列出工程任务")
    ls.add_argument("project")
    ls.add_argument("--json", action="store_true")
    ss = sub.add_parser("status", help="查看任务状态")
    ss.add_argument("project")
    ss.add_argument("--id", dest="task_id")
    ss.add_argument("--json", action="store_true")
    for name, help_text in (("pause", "请求在当前段结束后暂停"),
                            ("resume", "继续运行"),
                            ("stop", "请求在当前段结束后停止")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("project")
        p.add_argument("--id", dest="task_id")
        p.add_argument("--json", action="store_true")
    rs = sub.add_parser("reset", help="归档或清除旧产物，准备从零重跑")
    rs.add_argument("project")
    rs.add_argument("--purge", action="store_true", help="直接删除，不归档")
    rs.add_argument("--keep-state", action="store_true", help="保留 .run_state.json")
    rs.add_argument("--keep-log", action="store_true", help="保留旧 run.log")
    rs.add_argument("--dry-run", action="store_true")
    rs.add_argument("--json", action="store_true")
    rr = sub.add_parser("rerun", help="一键重跑：整片或指定段")
    rr.add_argument("project")
    rr.add_argument("--segments", help="只重跑这些段，如 1,5 或 S01,S05")
    rr.add_argument("--from", "--from-seg", dest="from_seg",
                    help="起始段，如 3 或 S03")
    rr.add_argument("--to", "--to-seg", dest="to_seg",
                    help="结束段，如 7 或 S07")
    rr.add_argument("--purge", action="store_true", help="整片重跑时直接删除旧文件")
    rr.add_argument("--dry-run", action="store_true")
    rr.add_argument("--json", action="store_true")
    lg = sub.add_parser("logs", help="查看任务日志尾部")
    lg.add_argument("project")
    lg.add_argument("--id", dest="task_id")
    lg.add_argument("--lines", type=int, default=30)
    lg.add_argument("--json", action="store_true")
    # 内部 worker 入口，不对用户宣传
    wk = sub.add_parser("__worker")
    wk.add_argument("state_file")
    args = ap.parse_args(argv)

    if args.cmd == "__worker":
        return _worker(Path(args.state_file))
    project = Path(args.project).expanduser().resolve()
    try:
        if args.cmd == "start":
            result = start_task(project, task_id=args.task_id,
                                build_only=args.build_only,
                                generate_only=args.generate_only,
                                dry_run=args.dry_run,
                                build_args=args.build_arg, run_args=args.run_arg)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print(f"OK 任务已启动 {result['task_id']}")
                print(f"  状态 {result['state']}｜日志 {result['log']}")
                print(f"  查看 python scripts/h3av.py task status {project} --id {result['task_id']}")
            return 0
        if args.cmd == "list":
            rows = list_tasks(project)
            if args.json:
                print(json.dumps({"tasks": rows}, ensure_ascii=False, indent=2))
            else:
                if not rows:
                    print("（还没有任务）")
                for row in rows:
                    print(f"  {row.get('task_id')}｜{row.get('state')}｜"
                          f"{row.get('phase')}｜pid={row.get('pid') or '-'}")
            return 0
        if args.cmd == "status":
            result = status_payload(project, args.task_id)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print(f"{result['task_id']}｜{result['state']}｜{result['phase']}"
                      f"｜pid={result.get('pid') or '-'}｜alive={result['alive']}")
                if result.get("attention"):
                    print(f"  [注意] {result['attention']}")
                print(f"  日志 {result['log_path']}")
            return 0
        if args.cmd == "logs":
            lines = tail_log(project, args.task_id, args.lines)
            if args.json:
                print(json.dumps({"lines": lines}, ensure_ascii=False, indent=2))
            else:
                print("".join(lines), end="")
            return 0
        if args.cmd == "rerun":
            result = rerun_task(project, segments=args.segments,
                                from_seg=args.from_seg, to_seg=args.to_seg,
                                purge=args.purge, dry_run=args.dry_run)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            elif result.get("dry_run"):
                print(result.get("message") or "将归档旧产物并启动整片重跑")
            else:
                print(f"OK 重跑已启动 {result['task_id']}（{result.get('scope', '全片')}）")
            return 0
        if args.cmd == "reset":
            result = reset_task(project, purge=args.purge,
                                keep_state=args.keep_state,
                                keep_log=args.keep_log, dry_run=args.dry_run)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                if result.get("dry_run"):
                    print("将移出：" + ("、".join(result["would_remove"]) or "无"))
                elif result["removed"]:
                    print(f"已处理 {len(result['removed'])} 个旧文件")
                    print("  归档 " + (result.get("archive") or "（已直接删除）"))
                else:
                    print(result.get("message") or "没有需要 reset 的旧产物")
            return 0
        action = {"pause": "pause", "resume": "run", "stop": "stop"}[args.cmd]
        result = request_control(project, args.task_id, action)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"OK {args.cmd} 已请求：{result['task_id']} -> {result['state']}")
            print("  暂停/停止都在当前段结束后生效，不是进程挂起")
        return 0
    except (TaskError, OSError) as ex:
        print(f"FAIL {ex}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raise SystemExit(main())
