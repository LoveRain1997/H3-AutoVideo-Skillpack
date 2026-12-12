#!/usr/bin/env python3
"""引擎锁定与双引擎能力快照（engine-lock/v1）。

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
    # v1 兼容词
    "locked", "legacy_engine_unconfirmed",
)
RUNNABLE_STATUSES = ("READY", "CONFIRMED", "locked")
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
            "windowed": True,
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
            "window_latent_carry": "single long-video render only",
            "native_av_latent_continuation": False,
            "addguide_chain": False,
            "multi_shot": True,
        },
        "render_strategies": ["single_pass", "windowed_long_video", "multi_shot"],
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
    if who in ("legacy_default", "legacy"):
        return "LEGACY_DEFAULT", "LEGACY_ENGINE_UNCONFIRMED", False
    return "CAPABILITY_ROUTE", "PROVISIONAL", False


def build_lock(engine: str, *, selected_by: str = "user",
               reason: str = "", capability: dict | None = None,
               workflow_path: str | Path | None = None,
               engine_version: str = "") -> dict:
    """构造一条 engine-lock/v2 记录（同时保留 v1 兼容字段）。"""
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
    """把已有 PROVISIONAL / LEGACY 锁推进到可执行的 CONFIRMED。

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


def legacy_lock(engine: str, *, reason: str = "legacy project: no user selection record") -> dict:
    engine = normalize_engine(engine)
    return {
        "schema": SCHEMA_V2,
        "policy_version": LEGACY_POLICY_VERSION,
        "engine": engine,
        "locked": False,
        "selected_by": "legacy_default",
        "selected_at": None,
        "reason": reason,
        "capability_snapshot_sha256": None,
        "workflow_sha256": None,
        "engine_version": "",
        "status": "LEGACY_ENGINE_UNCONFIRMED",
        "authority": "LEGACY_DEFAULT",
        "protected": False,
        "probe": {"state": "NOT_RUN", "checked_at": None, "result": None, "evidence": [],
                  "engine_version": "", "capability_snapshot_sha256": None},
        "previous_engine": None,
        "decision_reason": None,
        "history": [],
    }


def migrate_lock(lock: dict | None, *, engine: str | None = None) -> dict:
    """v1 → v2 只读迁移；已经是 v2 的原样返回（补默认字段）。

    映射遵循设计文档：user → CONFIRMED/protected；capability → PROVISIONAL；
    legacy → LEGACY_ENGINE_UNCONFIRMED。不得把历史默认值伪装成用户确认。
    """
    src = dict(lock or {})
    if str(src.get("schema") or "") == SCHEMA_V2:
        out = src
        out.setdefault("authority", _v2_authority(str(out.get("selected_by") or ""))[0])
        out.setdefault("protected", str(out.get("authority")) == "USER_EXPLICIT")
        out.setdefault("probe", {"state": "NOT_RUN", "checked_at": None, "result": None,
                                 "evidence": [], "engine_version": out.get("engine_version") or "",
                                 "capability_snapshot_sha256": out.get("capability_snapshot_sha256")})
        out.setdefault("history", [])
        return out

    selected_by = str(src.get("selected_by") or "").strip().lower()
    legacy_status = str(src.get("status") or "").strip().lower()
    if not src:
        authority, status, protected = "LEGACY_DEFAULT", "UNRESOLVED", False
    elif legacy_status == "legacy_engine_unconfirmed" or selected_by == "legacy_default":
        authority, status, protected = "LEGACY_DEFAULT", "LEGACY_ENGINE_UNCONFIRMED", False
    elif selected_by in ("user", "user_explicit"):
        authority, status, protected = "USER_EXPLICIT", "CONFIRMED", True
    elif bool(src.get("locked")):
        authority, status, protected = "CAPABILITY_ROUTE", "PROVISIONAL", False
    else:
        authority, status, protected = "LEGACY_DEFAULT", "UNRESOLVED", False

    eng = normalize_engine(src.get("engine") or engine or "comfyui")
    out = {
        "schema": SCHEMA_V2,
        "policy_version": src.get("policy_version") or LEGACY_POLICY_VERSION,
        "engine": eng,
        "locked": status in RUNNABLE_STATUSES,
        "selected_by": src.get("selected_by") or "legacy_default",
        "selected_at": src.get("selected_at"),
        "reason": src.get("reason") or "",
        "capability_snapshot_sha256": src.get("capability_snapshot_sha256"),
        "workflow_sha256": src.get("workflow_sha256"),
        "engine_version": src.get("engine_version") or "",
        "status": status,
        "authority": authority,
        "protected": protected,
        "probe": {
            "state": "NOT_RUN",
            "checked_at": None,
            "result": None,
            "evidence": [],
            "engine_version": src.get("engine_version") or "",
            "capability_snapshot_sha256": src.get("capability_snapshot_sha256"),
        },
        "previous_engine": None,
        "decision_reason": None,
        "history": [],
    }
    return out


def lock_status(lock: dict | None) -> str:
    return str(migrate_lock(lock).get("status") or "UNRESOLVED")


def can_run(lock: dict | None, *, allow_provisional: bool = False) -> tuple[bool, str]:
    """Runner 的唯一放行判断。"""
    doc = migrate_lock(lock)
    status = str(doc.get("status") or "UNRESOLVED")
    if status in RUNNABLE_STATUSES:
        return True, status
    if status == "PROVISIONAL" and allow_provisional:
        return True, status
    return False, status



def _load(path: str | Path | None) -> dict:
    if not path:
        return {}
    p = Path(path)
    if not p.is_file():
        return {}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return doc if isinstance(doc, dict) else {}


def _execution_engine(context: dict) -> str:
    ex = context.get("execution") if isinstance(context.get("execution"), dict) else {}
    return str(ex.get("engine") or "").strip().lower()


def _execution_lock(context: dict) -> dict:
    ex = context.get("execution") if isinstance(context.get("execution"), dict) else {}
    lock = ex.get("engine_lock") if isinstance(ex.get("engine_lock"), dict) else {}
    return lock


def validate_sources(*, project: str | Path | None = None,
                     build_config: str | Path | None = None,
                     creative_context: str | Path | None = None,
                     require_locked: bool = False) -> list[str]:
    """对账设计 / 构建 / 运行三处引擎声明。

    返回错误列表；空列表表示一致。``project.json`` 是唯一运行权威：
    如果它缺失 engine，直接报错，不再默认 ComfyUI。
    """
    errors: list[str] = []
    proj = _load(project)
    cfg = _load(build_config)
    ctx = _load(creative_context)

    pe = str(proj.get("engine") or "").strip().lower()
    ce = str(cfg.get("engine") or "").strip().lower()
    xe = _execution_engine(ctx)
    if not pe:
        errors.append("project.json 缺 engine：运行权威必须明确写 comfyui / tela")
    elif pe not in ENGINES:
        errors.append(f"project.json.engine={pe!r} 非法")
    if ce and ce not in ENGINES + ("auto",):
        errors.append(f"build-config.json.engine={ce!r} 非法")
    if ce == "auto":
        errors.append("build-config.json.engine=auto 未解析成具体引擎：构建前必须先锁定")
    if xe and xe not in ENGINES:
        errors.append(f"creative_context.execution.engine={xe!r} 非法")

    values = [v for v in (pe, ce, xe) if v]
    if len(set(values)) > 1:
        errors.append("引擎声明不一致：creative_context="
                      f"{xe or '-'} / build-config={ce or '-'} / project={pe or '-'}；"
                      "不得中途换引擎，必须新建项目重新做能力分析与导演设计")

    lock = proj.get("engine_lock") if isinstance(proj.get("engine_lock"), dict) else {}
    if require_locked and pe:
        if not lock:
            errors.append("project.json 缺 engine_lock：旧工程需先确认引擎并锁定")
        else:
            doc = migrate_lock(lock, engine=pe)
            if str(doc.get("schema") or "") not in (SCHEMA_V1, SCHEMA_V2):
                errors.append("project.json.engine_lock.schema 应为 engine-lock/v1 或 v2")
            ok, status = can_run(doc)
            if not ok:
                errors.append("project.json.engine_lock 未达到可执行状态："
                              f"当前 {status}；需要 CONFIRMED/READY（PROVISIONAL 只能设计/试片）")
    return errors


def attach_to_project(project: dict, lock: dict) -> dict:
    """把锁定记录写进 project.json；同时保留顶层 engine。"""
    if not isinstance(project, dict):
        raise ValueError("project 必须是对象")
    engine = normalize_engine(project.get("engine") or lock.get("engine"))
    project["engine"] = engine
    project["engine_lock"] = dict(lock or {})
    project["engine_lock"].pop("engine", None)
    return project


def attach_to_context(context: dict, lock: dict) -> dict:
    """把锁定记录写进 creative_context.execution（保留其他执行字段）。"""
    if not isinstance(context, dict):
        raise ValueError("context 必须是对象")
    execution = context.get("execution") if isinstance(context.get("execution"), dict) else {}
    execution["engine"] = normalize_engine(lock.get("engine") or execution.get("engine"))
    execution["engine_locked"] = bool(lock.get("locked"))
    execution["engine_selected_by"] = lock.get("selected_by") or ""
    execution["capability_snapshot_sha256"] = lock.get("capability_snapshot_sha256")
    execution["workflow_sha256"] = lock.get("workflow_sha256")
    execution["engine_lock"] = {k: v for k, v in lock.items() if k != "engine"}
    context["execution"] = execution
    return context
