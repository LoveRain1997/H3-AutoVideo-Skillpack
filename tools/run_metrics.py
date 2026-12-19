# -*- coding: utf-8 -*-
"""Lightweight local execution metrics (JSONL, best-effort, never blocking).

Records only deterministic engineering measurements:
wall time, bytes read, repeat reads, gate/local failures, cache hits, rework.
AI token usage is not available to local scripts and is recorded as null.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

METRICS_REL = "task/metrics.jsonl"
MAX_ROWS = 4000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record(root, event: str, **fields) -> None:
    try:
        root = Path(root)
        if not root.is_dir():
            return
        path = root / METRICS_REL
        row = {"ts": _now(), "event": event, "tokens": None}
        row.update(fields)
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = []
        if path.is_file():
            lines = path.read_text(encoding="utf-8").splitlines()
        lines.append(json.dumps(row, ensure_ascii=False))
        if len(lines) > MAX_ROWS:
            lines = lines[-MAX_ROWS:]
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


class timed:
    """Context manager yielding a dict to attach fields; records wall_ms on exit."""

    def __init__(self, root, event: str, **fields):
        self.root, self.event, self.fields = root, event, fields
        self.started = time.perf_counter()

    def __enter__(self):
        return self.fields

    def __exit__(self, *exc):
        self.fields.setdefault("wall_ms", int((time.perf_counter() - self.started) * 1000))
        record(self.root, self.event, **self.fields)
        return False


def summary(root) -> dict:
    path = Path(root) / METRICS_REL
    out = {"events": {}, "wall_ms": 0, "bytes_read": 0, "cache_hits": 0,
           "local_blocked": 0, "tokens": None}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        ev = row.get("event") or "unknown"
        out["events"][ev] = out["events"].get(ev, 0) + 1
        out["wall_ms"] += int(row.get("wall_ms") or 0)
        out["bytes_read"] += int(row.get("bytes_out") or 0)
        out["cache_hits"] += 1 if row.get("cache_hit") else 0
        out["local_blocked"] += 1 if row.get("state") == "BLOCKED" else 0
    return out