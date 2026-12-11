# -*- coding: utf-8 -*-
"""Read-only execution evidence for gate-status/v3.

The gate only records what local files prove:
- completed task + the same run manifest + merged output -> GENERATED
- failed task -> FAILED
- no run, but a compiled capability snapshot -> READY
- everything else -> NOT_RUN (never infer success from a stale file)

`task-state.run_id` is the binding key.  The old implementation selected the
latest task and the latest run independently, which could pair two different
runs.  A run manifest that does not carry the task's run_id is not evidence.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

RUNS = "runs"
CAPABILITY_REL = "task/compiled-execution-context.json"
RUN_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
DEFAULT_RUNNER = "runner/run_all.py"


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _sha(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    except OSError:
        return None


def _rel(root: Path, value) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    path = Path(value)
    if not path.is_absolute():
        path = root / path
    try:
        resolved = path.resolve()
        return resolved.relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        return None


def _iso_mtime(path: Path) -> str | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).astimezone() \
            .isoformat(timespec="seconds")
    except OSError:
        return None


def _latest_task(root: Path) -> tuple[Path, dict] | None:
    rows = []
    for path in (root / RUNS).glob("*/task-state.json"):
        doc = _load(path)
        if isinstance(doc, dict):
            stamp = str(doc.get("finished_at") or doc.get("updated_at")
                        or doc.get("created_at") or "")
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            rows.append((stamp, mtime, path, doc))
    if not rows:
        return None
    rows.sort(key=lambda r: (r[0], r[1]))
    _, _, path, doc = rows[-1]
    return path, doc


def _find_run(root: Path, run_id: str) -> dict | None:
    """Find the run manifest that actually carries this run_id."""
    if not RUN_ID_RE.fullmatch(run_id):
        return None
    exact = root / RUNS / run_id / "run.json"
    doc = _load(exact) if exact.is_file() else None
    if isinstance(doc, dict) and str(doc.get("run_id") or "") == run_id:
        return doc
    for path in (root / RUNS).glob("*/run.json"):
        doc = _load(path)
        if isinstance(doc, dict) and str(doc.get("run_id") or "") == run_id:
            return doc
    return None


def _project_json(root: Path) -> dict:
    doc = _load(root / "project.json")
    return doc if isinstance(doc, dict) else {}


def _model(project: dict) -> str:
    for value in (
        project.get("checkpoint"),
        ((project.get("pipeline") or {}).get("engine") or {}).get("checkpoint"),
        ((project.get("model") or {}).get("checkpoint")),
    ):
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _ready(root: Path) -> dict | None:
    path = root / CAPABILITY_REL
    if not path.is_file():
        return None
    doc = _load(path)
    if not isinstance(doc, dict) or doc.get("snapshot_type") != "compiled-execution-context/v1":
        return None
    project = _project_json(root)
    engine = str((doc.get("project") or {}).get("engine") or "").lower()
    model = _model(project)
    mode = str(project.get("mode") or "")
    if not mode:
        cfg = _load(root / "task" / "build-config.json")
        if isinstance(cfg, dict):
            mode = str(cfg.get("task_mode") or cfg.get("mode") or "")
    if engine not in ("comfyui", "tela") or not model or not mode:
        return None
    digest = _sha(path)
    verified_at = _iso_mtime(path)
    if not digest or not verified_at:
        return None
    return {"state": "READY", "evidence": {
        "capability_snapshot_sha256": digest,
        "engine": engine,
        "model": model,
        "mode": mode,
        "verified_at": verified_at,
    }}


def read_execution(root: str | Path) -> dict:
    root = Path(root).resolve()
    task = _latest_task(root)
    if task is None:
        return _ready(root) or {"state": "NOT_RUN", "evidence": {}}
    _, ts = task
    state = str(ts.get("state") or "")
    run_id = str(ts.get("run_id") or ts.get("task_id") or "")
    runner = str(ts.get("runner") or DEFAULT_RUNNER)
    run = _find_run(root, run_id) if run_id else None
    if state == "failed":
        failed_at = ts.get("finished_at") or ts.get("updated_at")
        if run_id and runner and failed_at:
            return {"state": "FAILED", "evidence": {
                "run_id": run_id,
                "runner": runner,
                "error": str(ts.get("error") or "task failed")[:2000],
                "failed_at": failed_at,
            }}
        return {"state": "NOT_RUN", "evidence": {}}
    if state != "completed":
        return {"state": "NOT_RUN", "evidence": {}}
    if not isinstance(run, dict) or str(run.get("run_id") or "") != run_id:
        return {"state": "NOT_RUN", "evidence": {}}
    merged = _rel(root, run.get("merged_file"))
    if not merged or not (root / merged).is_file():
        return {"state": "NOT_RUN", "evidence": {}}
    started = ts.get("started_at")
    finished = ts.get("finished_at")
    digest = _sha(root / merged)
    if not run_id or not runner or not started or not finished or not digest:
        return {"state": "NOT_RUN", "evidence": {}}
    return {"state": "GENERATED", "evidence": {
        "run_id": run_id,
        "runner": runner,
        "outputs": [{"path": merged, "sha256": digest}],
        "started_at": started,
        "finished_at": finished,
    }}
