#!/usr/bin/env python3
"""引擎锁定与双引擎能力快照（engine-lock/v2）。

本模块只回答三件事：

1. 一个工程在设计阶段锁定了哪个引擎，依据是什么；
2. 该引擎在**当时**的真实能力边界是什么（能力快照 + hash）；
3. creative_context / build-config / project.json 三处分歧时，谁错。

它不启动模型、不探测服务、不加载权重。能力快照里的 ``documented`` 项只代表
上游文档已写明；``verified`` 必须在确实跑过对应探测后才能写入。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_V1 = "engine-lock/v1"
SCHEMA_V2 = "engine-lock/v2"
SCHEMA = SCHEMA_V2
POLICY_VERSION = "engine-lock-policy/v2"
LEGACY_POLICY_VERSION = "engine-lock-policy/v1"
ENGINES = ("comfyui", "tela")
LOCK_STATUSES = (
    "UNRESOLVED", "PROVISIONAL", "BUILD_PROBE", "READY", "CONFIRMED",
    "BLOCKED", "ALTERNATIVE_REVIEW", "LEGACY_ENGINE_UNCONFIRMED",
)
RUNNABLE_STATUSES = ("READY", "CONFIRMED")
RENDER_STRATEGIES = ("single_pass", "windowed_long_video", "multi_shot", "addguide_chain")
TELA_FRAME_GRID = 17
TELA_FRAME_BASE = 5
TELA_MIN_WINDOW_FRAMES = 39
TELA_SINGLE_PASS_FRAMES = 651
TELA_SINGLE_PASS_SECONDS = 27.1
CF_DEFAULT_MAX_SECONDS = 15


def json_sha256(value) -> str:
    """稳定序列化后的 sha256；不依赖 dict 插入顺序。"""
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def file_sha256(path: str | Path | None) -> str | None:
    if not path:
        return None
    p = Path(path)
    if not p.is_file():
        return None
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def normalize_engine(value) -> str:
    engine = str(value or "").strip().lower()
    if engine not in ENGINES:
        raise ValueError(f"engine 只能是 {' / '.join(ENGINES)}，实际 {value!r}")
    return engine


def capability_snapshot(engine: str, *, engine_version: str = "",
                         tela_transport: str = "cli") -> dict:
    """当前 Skillpack 对所选引擎的能力快照。

    这是导演在写 Scene / Shot / Job 之前必须读到的那张图。Tela 的长视频能力
    来自上游 ``skills/tela/tasks/minimax-h3/long-video.md``；这里不把 15 秒
    写成 Tela 的上限。
    """
    engine = normalize_engine(engine)
    if engine == "comfyui":
        return {
            "schema": "engine-capability-snapshot/v1",
            "engine": "comfyui",
            "engine_version": engine_version or "workflow-defined",
            "status": "documented",
            "duration": {
                "default_max_seconds": CF_DEFAULT_MAX_SECONDS,
                "single_job": True,
                "windowed": False,
                "source": "current packaged H3 workflows; a specific workflow may differ and must be re-read",
            },
            "continuity": {
                "single_job_single_take": True,
                "addguide_chain": True,
                "window_latent_carry": False,
                "native_av_latent_continuation": "workflow-dependent",
            },
            "render_strategies": ["single_pass", "addguide_chain", "multi_shot"],
        }
    return {
        "schema": "engine-capability-snapshot/v1",
        "engine": "tela",
        "engine_version": engine_version or "documented-only",
        "status": "documented",
        "duration": {
            "single_pass_max_frames": TELA_SINGLE_PASS_FRAMES,
            "single_pass_max_seconds": TELA_SINGLE_PASS_SECONDS,
            "single_pass_note": "651 frames / 27.1 s is an upstream Spark capability point, not a guarantee on every GPU/resolution/weight combination",
            "windowed": tela_transport == "cli",
            "windowed_max_seconds": None,
            "source": "tela skills/tela/tasks/minimax-h3/long-video.md",
        },
        "window": {
            "frame_grid": "17j+5",
            "min_frames": TELA_MIN_WINDOW_FRAMES,
            "examples": [90, 107, 124, 141],
            "blends": ["warmup:4:5", "pin", "pin:carry", "average"],
            "zero_history_only_blends": ["warmup:4:5", "average"],
            "all_sampler_blends": ["pin", "pin:carry"],
            "rope": ["global", "local"],
            "default_rope": "global",
            "prompt_separator": " || ",
        },
        "transport": {
            "preferred": "cli",
            "chosen": tela_transport,
            "http_request_window_fields": "ignored by current tela serve; do not pretend per-job window_* works over HTTP",
        },
        "continuity": {
            "single_job_single_take": True,
            "window_latent_carry": "single long-video render only" if tela_transport == "cli" else False,
            "native_av_latent_continuation": False,
            "addguide_chain": False,
            "multi_shot": False,
        },
        "render_strategies": ["single_pass"] + (["windowed_long_video"] if tela_transport == "cli" else []),
    }


def frame_grid_ok(frames: int) -> bool:
    return isinstance(frames, int) and not isinstance(frames, bool) \
        and frames >= TELA_MIN_WINDOW_FRAMES and frames % TELA_FRAME_GRID == TELA_FRAME_BASE


def pass_version() -> str:
    return POLICY_VERSION


def _v2_authority(selected_by: str) -> tuple[str, str, bool]:
    """把调用方语义映射到 v2 的 authority / status / protected。"""
    who = str(selected_by or "").strip().lower()
    if who in ("user", "user_explicit", "cli:--yes", "explicit_user_lock", "explicit", "config_explicit"):
        return "USER_EXPLICIT", "CONFIRMED", True
    if who in ("capability_route_accepted", "capability_route_confirmed"):
        return "CAPABILITY_ROUTE", "CONFIRMED", True
    if who in ("build", "build_probe", "probe"):
        return "BUILD_PROBE", "BUILD_PROBE", False
    return "CAPABILITY_ROUTE", "PROVISIONAL", False


def build_lock(engine: str, *, selected_by: str = "user",
               reason: str = "", capability: dict | None = None,
               workflow_path: str | Path | None = None,
               engine_version: str = "") -> dict:
    """构造当前 engine-lock/v2 记录。"""
    engine = normalize_engine(engine)
    cap = capability if isinstance(capability, dict) else capability_snapshot(
        engine, engine_version=engine_version)
    authority, status, protected = _v2_authority(selected_by)
    return {
        "schema": SCHEMA_V2,
        "policy_version": POLICY_VERSION,
        "engine": engine,
        "locked": status in RUNNABLE_STATUSES,
        "selected_by": selected_by,
        "selected_at": now_iso(),
        "reason": reason,
        "capability_snapshot_sha256": json_sha256(cap),
        "workflow_sha256": file_sha256(workflow_path) if engine == "comfyui" else None,
        "engine_version": cap.get("engine_version") or engine_version or "",
        "status": status,
        "authority": authority,
        "protected": protected,
        "probe": {
            "state": "NOT_RUN",
            "checked_at": None,
            "result": None,
            "evidence": [],
            "engine_version": cap.get("engine_version") or engine_version or "",
            "capability_snapshot_sha256": json_sha256(cap),
        },
        "previous_engine": None,
        "decision_reason": None,
        "history": [],
    }


def confirm_lock(lock: dict | None, *, engine: str,
                 selected_by: str = "capability_route_confirmed",
                 reason: str = "", capability: dict | None = None,
                 workflow_path: str | Path | None = None,
                 engine_version: str = "") -> dict:
    """把当前 PROVISIONAL 锁推进到可执行的 CONFIRMED。

    这是用户显式确认能力路由的唯一写入口：authority 保持 CAPABILITY_ROUTE，
    不伪装成 USER_EXPLICIT；旧状态、旧 probe 与 history 原样保留并追加一条
    from → CONFIRMED 记录，供后续审计。
    """
    engine = normalize_engine(engine)
    old = migrate_lock(lock, engine=engine)
    old_status = str(old.get("status") or "UNRESOLVED")
    new = build_lock(engine, selected_by=selected_by, reason=reason,
                     capability=capability, workflow_path=workflow_path,
                     engine_version=engine_version)
    prev = str(old.get("engine") or "").strip().lower()
    new["previous_engine"] = prev if prev in ENGINES and prev != engine else old.get("previous_engine")
    new["decision_reason"] = reason or old.get("decision_reason")
    old_probe = old.get("probe") if isinstance(old.get("probe"), dict) else None
    if old_probe:
        new["probe"] = dict(old_probe)
    new["history"] = list(old.get("history") or [])
    if old_status not in RUNNABLE_STATUSES:
        new["history"].append({
            "from": old_status,
            "to": "CONFIRMED",
            "at": new["selected_at"],
            "by": selected_by,
            "probe": None,
            "reason": reason or "用户确认接受能力路由",
        })
    return new


def migrate_lock(lock: dict | None, *, engine: str | None = None) -> dict:
    """Current-lock normalization for existing callers; no historical conversion."""
    if not lock:
        return {}
    if not isinstance(lock, dict) or lock.get("schema") != SCHEMA_V2:
        raise ValueError("only engine-lock/v2 is supported; create a current project")
    out = dict(lock)
    if engine:
        expected = normalize_engine(engine)
        if out.get("engine") not in (None, expected):
            raise ValueError("engine lock differs from declared engine; switching is forbidden")
        out["engine"] = expected
    return out


def lock_status(lock: dict | None) -> str:
    if not isinstance(lock, dict) or lock.get("schema") != SCHEMA_V2:
        return "UNRESOLVED"
    return str(lock.get("status") or "UNRESOLVED")


def can_run(lock: dict | None) -> tuple[bool, str]:
    """Only an explicit current confirmed/ready lock is runnable."""
    status = lock_status(lock)
    return (isinstance(lock, dict) and lock.get("schema") == SCHEMA_V2
            and lock.get("policy_version") == POLICY_VERSION
            and lock.get("engine") in ENGINES
            and isinstance(lock.get("selected_by"), str) and bool(lock["selected_by"].strip())
            and lock.get("locked") is True and lock.get("protected") is True
            and lock.get("authority") in ("USER_EXPLICIT", "CAPABILITY_ROUTE")
            and status in RUNNABLE_STATUSES), status


def inspect_sources(*, project: str | Path | None = None,
                    build_config: str | Path | None = None,
                    creative_context: str | Path | None = None,
                    require_locked: bool = False) -> dict:
    """Read declarations once. Missing optional context differs from corrupt context."""
    errors: list[str] = []
    declarations = {}
    locations = []
    for name, raw in (("project.json", project), ("build-config.json", build_config),
                      ("creative_context.execution", creative_context)):
        if raw is None:
            continue
        path = Path(raw)
        if not path.exists():
            if name == "project.json" or (require_locked and name == "build-config.json"):
                errors.append(f"{name}: missing")
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(doc, dict):
                raise ValueError("expected object")
            if name == "creative_context.execution":
                if "execution" not in doc or doc["execution"] is None:
                    continue
                doc = doc["execution"]
                if not isinstance(doc, dict):
                    raise ValueError("execution must be an object")
                if not doc:
                    continue
            locations.append((name, doc))
            lock = doc.get("engine_lock")
            if lock is not None and not isinstance(lock, dict):
                errors.append(f"{name}.engine_lock: expected object")
                lock = {}
            for key, value in (("engine", doc.get("engine")),
                               ("engine_lock.engine", (lock or {}).get("engine"))):
                if value is None or value == "":
                    continue
                if isinstance(value, str) and value.strip().lower() in ENGINES:
                    declarations[f"{name}:{key}"] = value.strip().lower()
                elif key == "engine" and value == "auto" and not require_locked:
                    # Still an unresolved selection, never an executable engine.
                    continue
                else:
                    errors.append(f"{name}:{key}: invalid or unresolved engine {value!r}")
        except (OSError, ValueError) as exc:
            errors.append(f"{name}: unreadable declaration: {exc}")
    values = set(declarations.values())
    if len(values) > 1:
        errors.append("引擎声明冲突；恢复原选择，不允许中途切换：" + str(declarations))
    selected = next(iter(values)) if len(values) == 1 else None
    pe = declarations.get("project.json:engine")
    if project is not None and not pe and (require_locked or locations):
        errors.append("project.json.engine 必须明确为 comfyui / tela")
    if require_locked:
        for name, doc in locations:
            lock = doc.get("engine_lock")
            ok, status = can_run(lock)
            if not ok:
                errors.append(f"{name}.engine_lock 必须为当前 v2 CONFIRMED/READY；当前 {status}")
            if not pe or declarations.get(f"{name}:engine") != pe:
                errors.append(f"{name}.engine 未明确绑定当前引擎")
            if not pe or declarations.get(f"{name}:engine_lock.engine") != pe:
                errors.append(f"{name}.engine_lock.engine 与运行引擎不一致")
            if ("engine_locked" in doc or name == "creative_context.execution") and doc.get("engine_locked") is not True:
                errors.append(f"{name}.engine_locked 必须为 true")
    return {"engine": (pe if project is not None else selected) if not errors else "unknown",
            "declarations": declarations, "reasons": errors}


def validate_sources(*, project: str | Path | None = None,
                     build_config: str | Path | None = None,
                     creative_context: str | Path | None = None,
                     require_locked: bool = False) -> list[str]:
    """Compatibility name for current callers; use the single declaration reader."""
    return inspect_sources(project=project, build_config=build_config,
                           creative_context=creative_context,
                           require_locked=require_locked)["reasons"]


def attach_to_project(project: dict, lock: dict) -> dict:
    """把锁定记录写进 project.json；同时保留顶层 engine。"""
    if not isinstance(project, dict):
        raise ValueError("project 必须是对象")
    engine = normalize_engine(lock.get("engine"))
    if project.get("engine") not in (None, "", "auto", engine):
        raise ValueError("project engine differs from lock; switching is forbidden")
    project["engine"] = engine
    project["engine_lock"] = dict(lock)
    return project


def attach_to_context(context: dict, lock: dict) -> dict:
    """把锁定记录写进 creative_context.execution（保留其他执行字段）。"""
    if not isinstance(context, dict):
        raise ValueError("context 必须是对象")
    execution = context.get("execution") if isinstance(context.get("execution"), dict) else {}
    engine = normalize_engine(lock.get("engine"))
    if execution.get("engine") not in (None, "", "auto", engine):
        raise ValueError("creative context engine differs from lock; switching is forbidden")
    execution["engine"] = engine
    execution["engine_locked"] = bool(lock.get("locked"))
    execution["engine_selected_by"] = lock.get("selected_by") or ""
    execution["capability_snapshot_sha256"] = lock.get("capability_snapshot_sha256")
    execution["workflow_sha256"] = lock.get("workflow_sha256")
    execution["engine_lock"] = dict(lock, engine=execution["engine"])
    context["execution"] = execution
    return context
