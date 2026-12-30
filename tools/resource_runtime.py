"""Shared runtime resource coordination: GPU leases, device probing, backend services.

Used by both the standalone Audio Runtime (tools/audio_batch.py, tools/audio_production.py)
and the video Runner (runner/run_all.py), so audio and video backends coordinate through
the same cross-process mechanism. No scheduler platform, no third-party dependency:

* Device probe: `nvidia-smi` CSV (multi-GPU aware, honours CUDA_VISIBLE_DEVICES). Missing
  or failing probe reports UNKNOWN instead of guessing; no NVIDIA GPU reports UNAVAILABLE.
* GPU lease: one OS file lock per device under `$H3AV_HOME/leases/`. Validity is the OS
  lock held by a live process, not a PID number, so PID reuse cannot keep a stale lease
  alive: after a crash the OS releases the lock and the next caller reclaims the file.
* Policies: AUTO / WAIT / FAIL_FAST / PARALLEL (env H3AV_RESOURCE_POLICY). PARALLEL skips
  the exclusive lease but still performs the memory check and records evidence.
* Service lifecycle: ACE `ps --json` is the only status probe (never `list`/`show`, which
  auto-start the service). External services are recorded and left running; a service
  started by this process is stopped after the batch unless kept by policy
  (`H3AV_KEEP_ACE_SERVICE=1`). Tela/ComfyUI servers are external and never closed here.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

import runtime_paths

POLICIES = ("auto", "wait", "fail_fast", "parallel")
LEGACY_POLICY_ALIASES = {"automatic": "auto", "fail-fast": "fail_fast", "waiting": "wait"}

WARMUP_NOTE = "ACE 服务由本次调用自动拉起时，预热时间无法从首次推理耗时中单独拆出；见 warmup_inference_seconds"


def home():
    return Path(os.environ.get("H3AV_HOME") or Path.home() / ".h3-autovideo")


def leases_dir():
    path = home() / "leases"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_policy(value=None):
    raw = value if value is not None else os.environ.get("H3AV_RESOURCE_POLICY")
    policy = str(raw or "auto").strip().lower()
    policy = LEGACY_POLICY_ALIASES.get(policy, policy)
    if policy not in POLICIES:
        raise ValueError(f"资源策略只能是 {' / '.join(POLICIES)}，实际 {raw!r}")
    return policy


def _visible_indices():
    raw = os.environ.get("CUDA_VISIBLE_DEVICES")
    if raw is None:
        return None
    items = [part.strip() for part in raw.split(",") if part.strip()]
    return set(items)


def probe_gpu():
    """Read-only GPU probe. Returns {status, devices, error}. Never starts a model."""
    if os.getenv("H3AV_DISABLE_TELA_PROBE"):
        return {"status": "UNKNOWN", "devices": [], "error": "H3AV_DISABLE_TELA_PROBE 已设置，未探测"}
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {"status": "UNAVAILABLE", "devices": [], "error": "未找到 nvidia-smi（非 NVIDIA 或无驱动）"}
    try:
        out = subprocess.check_output(
            [exe, "--query-gpu=index,name,driver_version,memory.total,memory.free",
             "--format=csv,noheader,nounits"],
            timeout=4, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace",
        )
    except Exception as exc:
        return {"status": "UNKNOWN", "devices": [], "error": f"{type(exc).__name__}: {exc}"[:200]}
    import csv as _csv

    try:
        rows = list(_csv.reader(out.splitlines(), skipinitialspace=True))
    except _csv.Error as exc:
        return {"status": "UNKNOWN", "devices": [], "error": f"nvidia-smi 输出无法解析：{exc}"}
    visible = _visible_indices()
    devices = []
    for row in rows:
        if not row:
            continue
        if visible is not None and (row[0].strip() not in visible):
            continue
        if len(row) != 5:
            continue
        index, name, driver, total, free = (part.strip() for part in row)
        try:
            total_mb, free_mb = int(total), int(free)
        except ValueError:
            continue
        if total_mb <= 0 or not 0 <= free_mb <= total_mb:
            continue
        devices.append({"index": index, "name": name, "driver": driver,
                        "total_mb": total_mb, "free_mb": free_mb})
    if not devices:
        return {"status": "UNAVAILABLE", "devices": [], "error": "未发现可见 NVIDIA GPU"}
    status = "AVAILABLE" if any(d["free_mb"] > 0 for d in devices) else "BUSY"
    return {"status": status, "devices": devices, "error": None}


def primary_gpu(probe=None):
    """Single-GPU compatibility view used by tela_window_plan."""
    report = probe if probe is not None else probe_gpu()
    devices = report.get("devices") or []
    if not devices:
        return None
    wanted = os.environ.get("H3AV_GPU_DEVICE")
    if wanted is not None:
        for device in devices:
            if str(device.get("index")) == str(wanted):
                return dict(device)
    if len(devices) == 1:
        chosen = devices[0]
    else:
        chosen = max(devices, key=lambda d: d.get("free_mb", 0))
    return {k: chosen[k] for k in ("name", "driver", "total_mb", "free_mb")}


def _normalize_probe(gpu):
    """Accept None, tela_window_plan probe result, single device dict or device list."""
    if gpu is None:
        return probe_gpu()
    if isinstance(gpu, dict):
        if "devices" in gpu:
            return {"status": gpu.get("status", "UNKNOWN"),
                    "devices": list(gpu.get("devices") or []),
                    "error": gpu.get("error")}
        if "gpu" in gpu:
            inner = gpu.get("gpu")
            if inner is None:
                return {"status": "UNKNOWN", "devices": [], "error": gpu.get("error") or "未探测到 GPU"}
            return _normalize_probe(inner)
        if "free_mb" in gpu:
            total = gpu.get("total_mb")
            free = gpu.get("free_mb")
            device = {
                "index": str(gpu.get("index", 0)),
                "name": gpu.get("name") or "unknown",
                "driver": gpu.get("driver"),
                "total_mb": total,
                "free_mb": int(free) if isinstance(free, (int, float)) else None,
                "source": "provided",
            }
            return {"status": "AVAILABLE", "devices": [device], "error": None}
    if isinstance(gpu, list):
        return {"status": "AVAILABLE" if gpu else "UNKNOWN", "devices": list(gpu), "error": None}
    return {"status": "UNKNOWN", "devices": [], "error": f"无法识别的 GPU 探测结果：{type(gpu).__name__}"}


def select_device(devices, min_free_mb=0, wanted=None):
    """Pick one device (most free first). Returns (device|None, reason|None)."""
    candidates, reason = _candidate_devices(devices, min_free_mb, wanted)
    if reason is not None:
        return None, reason
    return (candidates[0] if candidates else None), None


def _candidate_devices(devices, min_free_mb=0, wanted=None):
    if not devices:
        if min_free_mb:
            return [], f"无法确认显存满足 {min_free_mb} MiB（未探测到 NVIDIA GPU 或探测失败）"
        return [], None
    if wanted is not None:
        match = [d for d in devices if str(d.get("index")) == str(wanted)]
        if not match:
            return [], f"指定 GPU 设备 {wanted} 不在可见设备中"
        device = match[0]
        free = device.get("free_mb")
        if min_free_mb and (free is None or free < min_free_mb):
            return [], f"显存不足：GPU {device.get('index')} 可用 {free} MiB，需要 {min_free_mb} MiB"
        return [device], None
    if min_free_mb:
        candidates = [d for d in devices if isinstance(d.get("free_mb"), (int, float))
                      and d["free_mb"] >= min_free_mb]
        if not candidates:
            best = max((d.get("free_mb") or 0 for d in devices), default=0)
            return [], f"显存不足：需要 {min_free_mb} MiB，可见 GPU 最大可用 {best} MiB"
    else:
        candidates = list(devices)
    return sorted(candidates, key=lambda d: d.get("free_mb") or 0, reverse=True), None


LOCK_OFFSET = 4096  # metadata occupies [0, LOCK_OFFSET); the OS lock sits on byte LOCK_OFFSET
                    # so Windows byte-range locking never blocks reading lease metadata.


def _read_metadata(path):
    """Read only the metadata region (never the locked padding byte)."""
    try:
        # Unbuffered read of exactly the metadata region: a buffered 8 KiB read would
        # cross byte LOCK_OFFSET and Windows byte-range locks reject that read.
        with Path(path).open("rb", buffering=0) as handle:
            raw = handle.read(LOCK_OFFSET).decode("utf-8", "replace").strip()
        return json.loads(raw) if raw else None
    except (OSError, ValueError):
        return None


class _LeaseFile:
    """Cross-process exclusive lock whose validity is the OS lock, not a PID."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = None
        self.previous = None

    def try_acquire(self, metadata):
        handle = self.path.open("a+b")
        try:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            if size < LOCK_OFFSET + 1:
                handle.write(b" " * (LOCK_OFFSET + 1 - size))
                handle.flush()
            if os.name == "nt":
                import msvcrt

                handle.seek(LOCK_OFFSET)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            self.previous = _read_metadata(self.path)
            return False
        self.lock = handle
        self.previous = _read_metadata(self.path)
        payload = json.dumps(metadata, ensure_ascii=False).encode("utf-8")
        if len(payload) > LOCK_OFFSET:
            payload = payload[:LOCK_OFFSET]
        handle.seek(0)
        handle.truncate()
        handle.write(payload)
        handle.write(b" " * (LOCK_OFFSET + 1 - len(payload)))
        handle.flush()
        return True

    def release(self):
        handle, self.lock = self.lock, None
        if handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(LOCK_OFFSET)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def _lease_name(device):
    if device and device.get("index") is not None:
        return f"gpu-{device['index']}.lock"
    return "gpu-any.lock"


def active_leases():
    """Read-only summary of lease files (metadata only; never blocks callers)."""
    folder = home() / "leases"
    if not folder.is_dir():
        return []
    rows = []
    for path in sorted(folder.glob("*.lock")):
        rows.append({"file": str(path), "metadata": _read_metadata(path) or {}})
    return rows


@contextmanager
def acquire_lease(backend, *, job="", policy=None, min_free_mb=0, wait_seconds=None,
                  gpu=None, device=None, poll_interval=0.5):
    policy_name = normalize_policy(policy)
    if wait_seconds is None:
        raw_wait = os.environ.get("H3AV_GPU_WAIT_S")
        wait_seconds = float(raw_wait) if raw_wait not in (None, "") else 0.0
    wait_seconds = max(0.0, float(wait_seconds))
    if int(min_free_mb) < 0:
        raise ValueError("显存下限不能为负")
    min_free_mb = int(min_free_mb or 0)
    started = time.monotonic()
    waited = False
    lock_handle = None
    reason = None
    while True:
        probe_now = _normalize_probe(gpu)
        devices = probe_now.get("devices") or []
        candidates, reason = _candidate_devices(devices, min_free_mb, device)
        lease_meta = None
        chosen = None
        if reason is None:
            if policy_name == "parallel":
                chosen = candidates[0] if candidates else None
            else:
                for candidate in candidates:
                    lock_path = leases_dir() / _lease_name(candidate)
                    handle = _LeaseFile(lock_path)
                    meta = {
                        "token": uuid.uuid4().hex,
                        "pid": os.getpid(),
                        "backend": backend,
                        "job": str(job),
                        "device": candidate.get("index") if candidate else None,
                        "device_name": candidate.get("name") if candidate else None,
                        "acquired_at": _now(),
                    }
                    if handle.try_acquire(meta):
                        chosen = candidate
                        lock_handle = handle
                        lease_meta = {
                            "path": str(lock_path), "token": meta["token"],
                            "stale_recovered": handle.previous is not None,
                            "stale_previous": handle.previous,
                        }
                        reason = None
                        break
                    previous = handle.previous
                    holder = None
                    if previous:
                        holder = {k: previous.get(k) for k in ("pid", "backend", "job")}
                    reason = f"GPU 资源被其他任务占用（{lock_path.name}，持有者 {holder}）"
        if reason is None:
            break
        elapsed = time.monotonic() - started
        if policy_name == "fail_fast" or wait_seconds <= 0 or elapsed >= wait_seconds:
            raise ValueError(reason + (f"（已等待 {elapsed:.1f}s）" if elapsed > 0 else ""))
        waited = True
        time.sleep(min(poll_interval, max(0.01, wait_seconds - elapsed)))
    evidence = {
        "backend": backend,
        "policy": policy_name,
        "min_free_mb": min_free_mb,
        "acquired": True,
        "waited": waited,
        "waited_seconds": round(time.monotonic() - started, 3),
        "device": chosen.get("index") if chosen else None,
        "device_name": chosen.get("name") if chosen else None,
        "gpu_status": probe_now.get("status"),
        "gpu_probe_error": probe_now.get("error"),
        "exclusive": policy_name != "parallel",
        "lease": lease_meta,
        "acquired_at": _now(),
    }
    try:
        yield evidence
    finally:
        evidence["released_at"] = _now()
        evidence["gpu_after"] = primary_gpu(probe_now)
        if lock_handle is not None:
            lock_handle.release()
            evidence["lease"]["released"] = True


def _status_from_bytes(raw):
    return json.loads(raw)


def ace_service_status(exe):
    """ACE service status via `ps --json` only (never list/show; no auto-start)."""
    try:
        raw = subprocess.check_output([str(exe), "ps", "--json"], timeout=15,
                                      stderr=subprocess.DEVNULL)
        data = _status_from_bytes(raw)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return {"status": "UNKNOWN", "host": None, "evidence": f"{type(exc).__name__}: {exc}"[:200]}
    running = data.get("running") if isinstance(data, dict) else None
    if running is True:
        return {"status": "RUNNING", "host": data.get("host"), "evidence": "ps --json running=true"}
    if running is False:
        return {"status": "STOPPED", "host": data.get("host"), "evidence": "ps --json running=false"}
    return {"status": "UNKNOWN", "host": data.get("host") if isinstance(data, dict) else None,
            "evidence": "ps --json 未给出 running 布尔值"}


def _ace_ps_raw(exe):
    """Legacy compatible raw ps call (kept for session evidence ordering)."""
    return json.loads(subprocess.check_output([str(exe), "ps", "--json"], timeout=15))


@contextmanager
def ace_session(job, *, keep=None):
    """ACE service lifecycle: reuse external service, stop only what this call started."""
    service = {
        "backend": "ace",
        "ownership": "unknown",
        "started_before": "unknown",
        "service_started_by_skill": False,
        "gpu_device": None,
        "wait_seconds": None,
        "warmup_seconds": None,
        "warmup_inference_seconds": None,
        "warmup_note": WARMUP_NOTE,
        "inference_seconds": None,
        "release_policy": "keep" if (os.environ.get("H3AV_KEEP_ACE_SERVICE") == "1" if keep is None else keep) else "stop_if_started",
        "release_action": "none",
        "end_status": "unknown",
        "error": None,
        "started_at": _now(),
    }
    job["service"] = service
    if job.get("backend") != "ace" or os.getenv("ACEMUSIC_HOST"):
        service.update(ownership="external-host-env", started_before="external",
                       release_action="none_external_env", end_status="external")
        yield
        return
    import ace_adapter
    exe = str(ace_adapter.executable(Path(job["base"])))
    keep_service = (os.environ.get("H3AV_KEEP_ACE_SERVICE") == "1") if keep is None else bool(keep)
    service["release_policy"] = "keep" if keep_service else "stop_if_started"
    try:
        state0 = _ace_ps_raw(exe)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        service.update(ownership="unknown", started_before="unknown",
                       release_action="probe_failed", error=f"{type(exc).__name__}: {exc}"[:200])
        yield
        return
    running0 = state0.get("running")
    if running0 is False:
        started_here = True
    elif running0 is True:
        started_here = False
    else:
        started_here = None
    service.update(
        ownership="skill" if started_here else ("external" if started_here is False else "unknown"),
        started_before="stopped" if started_here else ("running" if running0 is True else "unknown"),
        service_started_by_skill=bool(started_here),
        gpu_device=state0.get("gpu_device") or state0.get("device"),
        host=state0.get("host"),
    )
    try:
        yield
    except BaseException as exc:
        if not service.get("error"):
            service["error"] = f"{type(exc).__name__}: {exc}"[:300]
        raise
    finally:
        if started_here:
            if keep_service:
                service.update(release_action="kept_by_policy", end_status="running")
            else:
                try:
                    state = _ace_ps_raw(exe)
                except (OSError, subprocess.SubprocessError, ValueError) as exc:
                    service.update(release_action="status_probe_failed", end_status="unknown",
                                   error=service.get("error") or f"{type(exc).__name__}: {exc}"[:200])
                else:
                    running = state.get("running")
                    if running and not state.get("busy") and not state.get("generating"):
                        subprocess.run([exe, "service", "stop", "--json"], check=True, timeout=90,
                                       stdout=subprocess.DEVNULL)
                        service.update(release_action="stopped", end_status="stopped",
                                       stopped_at=_now())
                    elif running:
                        service.update(release_action="busy_not_stopped", end_status="running")
                    else:
                        service.update(release_action="not_running", end_status="stopped")
        else:
            service["release_action"] = "none_external" if started_here is False else "none_unknown"
            service["end_status"] = "running" if started_here is False else "unknown"
        service["ended_at"] = _now()


def external_service_evidence(backend, client=None):
    """Service ownership record for backends whose service is external or ephemeral."""
    if backend == "tela":
        transport = getattr(client, "transport", "")
        if transport == "cli":
            return {
                "backend": "tela", "ownership": "ephemeral_child",
                "started_before": "stopped", "service_started_by_skill": True,
                "gpu_device": None, "wait_seconds": None, "warmup_seconds": None,
                "inference_seconds": None, "release_policy": "child_exit",
                "release_action": "child_exited", "end_status": "stopped", "error": None,
                "note": "tela render 每任务一次性子进程，随任务结束退出；无长期服务",
            }
        return {
            "backend": "tela", "ownership": "external", "started_before": "running",
            "service_started_by_skill": False, "gpu_device": None, "wait_seconds": None,
            "warmup_seconds": None, "inference_seconds": None, "release_policy": "leave_external",
            "release_action": "none_external", "end_status": "running", "error": None,
            "note": "tela serve 由用户/启动器拥有，本层只复用和记录，不关闭",
        }
    return {
        "backend": backend, "ownership": "external", "started_before": "running",
        "service_started_by_skill": False, "gpu_device": None, "wait_seconds": None,
        "warmup_seconds": None, "inference_seconds": None, "release_policy": "leave_external",
        "release_action": "none_external", "end_status": "running", "error": None,
        "note": "服务由用户拥有，本层只复用和记录，不关闭",
    }


@contextmanager
def guard_generation(backend, client, job):
    """Runner-side guard: same GPU lease + service ownership evidence as audio runtime."""
    with acquire_lease(backend, job=job, gpu=None) as lease:
        started = time.monotonic()
        started_at = _now()
        service = external_service_evidence(backend, client)
        service["started_at"] = started_at
        service["gpu_device"] = lease.get("device")
        service["wait_seconds"] = lease.get("waited_seconds")
        lease["service"] = service
        try:
            yield lease
        except BaseException as exc:
            service["error"] = f"{type(exc).__name__}: {exc}"[:300]
            service["end_status"] = "failed"
            raise
        finally:
            elapsed = round(time.monotonic() - started, 3)
            service["inference_seconds"] = elapsed
            if service.get("end_status") != "failed":
                service["end_status"] = service.get("end_status") or "completed"
            service["ended_at"] = _now()
            lease["elapsed_seconds"] = elapsed


def bind_service_gpu(service, resource):
    """Bind a service record to the physical GPU lease without hiding symbolic reports.

    ACE `ps --json` often reports device="cuda" (a logical name). For a service this
    call started, the launch environment is pinned to the leased physical device, so
    that device is authoritative; the raw report is kept as gpu_device_reported.
    An externally started service cannot be bound this way and stays unverified.
    """
    if not isinstance(service, dict):
        return service
    device = resource.get("device") if isinstance(resource, dict) else None
    device = str(device) if device is not None else None
    reported = service.get("gpu_device")
    if device is not None and reported is not None and str(reported) != device:
        service["gpu_device_reported"] = reported
    if service.get("service_started_by_skill") and device is not None:
        service["gpu_device"] = device
        service["gpu_device_verified"] = True
    else:
        if device is not None and reported is None:
            service["gpu_device"] = device
        if reported is not None or device is not None:
            service["gpu_device_verified"] = False
    return service


def merge_receipt(folder, extra):
    """Attach resource/service evidence to an existing candidate receipt."""
    path = Path(folder) / "result.json"
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    data.update(extra)
    runtime_paths.atomic_write_if_changed(
        path, json.dumps(data, ensure_ascii=False, indent=2))
    return True


# Public alias used by audio_batch / audio_production / runner.
acquire = acquire_lease

COMFYUI_BASE_ENV = "H3AV_COMFYUI_BASE"
DEFAULT_COMFYUI_BASE = "http://127.0.0.1:8188"
PREVIEW_BOARD_REL = "task/storyboard-preview.json"


def comfyui_base():
    """Configured local image-worker endpoint; H3AV_COMFYUI_BASE overrides the loopback default."""
    return (os.environ.get(COMFYUI_BASE_ENV) or DEFAULT_COMFYUI_BASE).rstrip("/")


def release_comfyui_idle(base=None):
    """Ask an idle loopback ComfyUI to unload models and free memory (best-effort)."""
    import urllib.request
    from local_image import open_local
    base = (base or comfyui_base()).rstrip("/")
    try:
        with open_local(base + "/queue", timeout=5) as response:
            queue = json.load(response)
        if not isinstance(queue, dict) or queue.get("queue_running") != [] or queue.get("queue_pending") != []:
            return "SKIPPED_BUSY_OR_UNKNOWN"
        request = urllib.request.Request(base + "/free", data=b'{"unload_models":true,"free_memory":true}',
                                         headers={"Content-Type": "application/json"})
        with open_local(request, timeout=5):
            return "REQUESTED_CHECK_VRAM_BEFORE_VIDEO"
    except (OSError, ValueError) as exc:
        return f"NOT_CONFIRMED: {exc}"


def release_approved_preview(root, base=None):
    """Free the image worker for video only when its latest output is this project's approved preview.

    Best-effort ownership: the worker's history exposes no project id, so the decision is
    the intersection of the latest history file names with stills that the approved board
    lists and that still exist under this project. History/queue checks and /free are
    separate requests, so a concurrent submit can still slip in; the caller must confirm
    free memory grew before assuming the memory came back.
    """
    from local_image import open_local
    base = (base or comfyui_base()).rstrip("/")
    root = Path(root).resolve()
    try:
        board = json.loads((root / PREVIEW_BOARD_REL).read_text(encoding="utf-8-sig"))
        if not isinstance(board, dict) or (board.get("review") or {}).get("status") != "PASS":
            return "SKIPPED_NO_APPROVAL"
        board_dir = root / "previews/storyboard"
        names = set()
        for row in board.get("shots") or []:
            if not isinstance(row, dict) or not row.get("image"):
                continue
            local = (root / row["image"]).resolve()
            if local.is_relative_to(board_dir) and local.is_file():
                names.add(local.name)
        if not names:
            return "SKIPPED_NO_APPROVAL"
        with open_local(base + "/history?max_items=1", timeout=2) as response:
            history = json.load(response)
        if len(history) != 1:
            return "SKIPPED_NO_HISTORY"
        outputs = next(iter(history.values()))["outputs"]
        files = {row["filename"] for output in outputs.values() for row in output.get("images", [])}
        if not names.intersection(files):
            return "SKIPPED_UNRELATED"
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return "SKIPPED_UNAVAILABLE"
    return release_comfyui_idle(base)
