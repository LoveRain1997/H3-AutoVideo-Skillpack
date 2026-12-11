# -*- coding: utf-8 -*-
"""Read-only execution evidence for gate-status/v3.

The gate only records what the local task state and run manifest prove:
- completed task + run.json + merged output -> GENERATED
- failed task -> FAILED
- everything else -> NOT_RUN (never infer a successful run from a stale file)
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

RUNS = "runs"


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


def _latest_task(root: Path) -> tuple[Path, dict] | None:
    rows = []
    for path in (root / RUNS).glob("*/task-state.json"):
        doc = _load(path)
        if isinstance(doc, dict):
            stamp = str(doc.get("finished_at") or doc.get("updated_at")
                        or doc.get("created_at") or "")
            rows.append((stamp, path.stat().st_mtime, path, doc))
    if not rows:
        return None
    rows.sort(key=lambda r: (r[0], r[1]))
    _, _, path, doc = rows[-1]
    return path, doc


def _latest_run(root: Path) -> dict | None:
    rows = []
    for path in (root / RUNS).glob("*/run.json"):
        doc = _load(path)
        if isinstance(doc, dict):
            rows.append((path.stat().st_mtime, doc))
    if not rows:
        return None
    rows.sort(key=lambda r: r[0])
    return rows[-1][1]


def read_execution(root: str | Path) -> dict:
    root = Path(root).resolve()
    task = _latest_task(root)
    run = _latest_run(root) or {}
    if task is None:
        return {"state": "NOT_RUN", "evidence": {}}
    _, ts = task
    state = str(ts.get("state") or "")
    run_id = str(run.get("run_id") or ts.get("task_id") or "")
    runner = "runner/run_all.py"
    if state == "failed":
        failed_at = ts.get("finished_at") or ts.get("updated_at")
        if run_id and failed_at:
            return {"state": "FAILED", "evidence": {
                "run_id": run_id,
                "runner": runner,
                "error": str(ts.get("error") or "task failed")[:2000],
                "failed_at": failed_at,
            }}
        return {"state": "NOT_RUN", "evidence": {}}
    if state != "completed":
        return {"state": "NOT_RUN", "evidence": {}}
    merged = _rel(root, run.get("merged_file")) if run else None
    if not merged or not (root / merged).is_file():
        return {"state": "NOT_RUN", "evidence": {}}
    started = ts.get("started_at")
    finished = ts.get("finished_at")
    digest = _sha(root / merged)
    if not run_id or not started or not finished or not digest:
        return {"state": "NOT_RUN", "evidence": {}}
    return {"state": "GENERATED", "evidence": {
        "run_id": run_id,
        "runner": runner,
        "outputs": [{"path": merged, "sha256": digest}],
        "started_at": started,
        "finished_at": finished,
    }}
