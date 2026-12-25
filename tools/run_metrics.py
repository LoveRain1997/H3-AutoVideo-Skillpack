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
ROTATE_BYTES = 2 * 1024 * 1024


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
        if path.is_file() and path.stat().st_size >= ROTATE_BYTES:
            path.replace(path.with_suffix(".jsonl.1"))
        with path.open("ab") as stream:
            stream.write((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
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
           "local_blocked": 0, "tokens": None, "by_event": {}}
    from collections import deque
    tail = deque(maxlen=MAX_ROWS)
    for source in (path.with_suffix(".jsonl.1"), path):
        if source.is_file():
            with source.open(encoding="utf-8", errors="replace") as stream:
                tail.extend(stream)
    intervals = {}
    out.update(source_bytes=0, repeated_source_bytes=0)
    for line in tail:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        ev = str(row.get("event") or "unknown")
        out["events"][ev] = out["events"].get(ev, 0) + 1
        rows = []
        if isinstance(row.get("source_intervals"), list):
            rows.extend(row["source_intervals"])
        elif ev == "reading_page" and row.get("view") == "source":
            rows.append(row)
        for item in rows:
            if not isinstance(item, dict):
                continue
            path = item.get("path")
            digest = item.get("source_sha256") or item.get("sha256")
            start = item.get("byte_start")
            end = item.get("byte_end")
            if not isinstance(path, str) or not isinstance(digest, str):
                continue
            if not isinstance(start, int) or not isinstance(end, int) or end <= start:
                continue
            size = end - start
            intervals.setdefault((path, digest), []).append((start, end))
            out["source_bytes"] += size
        try:
            elapsed = int(row.get("wall_ms") or 0)
            size = int(row.get("bytes_out") or 0)
        except (TypeError, ValueError, OverflowError):
            continue
        bucket = out["by_event"].setdefault(ev, {"wall_ms": 0, "bytes_out": 0, "failures": 0})
        bucket["wall_ms"] += elapsed
        bucket["bytes_out"] += size
        bucket["failures"] += int(bool(row.get("exit_code")))
        out["wall_ms"] += elapsed
        out["bytes_read"] += size
        out["cache_hits"] += 1 if row.get("cache_hit") else 0
        for key in ("schema_hits", "schema_misses"):
            if isinstance(row.get(key), int):
                bucket[key] = bucket.get(key, 0) + row[key]
        out["local_blocked"] += 1 if row.get("state") == "BLOCKED" else 0
    covered = 0
    for spans in intervals.values():
        cursor = None
        for start, end in sorted(spans):
            if cursor is None or start > cursor:
                covered += end - start
                cursor = end
            elif end > cursor:
                covered += end - cursor
                cursor = end
    out["repeated_source_bytes"] = out["source_bytes"] - covered
    return out

def repo_budget(repo):
    """Offline inventory. Counts are maintenance signals, not release quotas."""
    import ast
    from collections import Counter
    repo = Path(repo)
    contract = json.loads((repo / "core/quality/route-units.json").read_text(encoding="utf8"))
    artifact_types = {route: dict(Counter(entry["type"] for entry in unit["artifact_contract"].values()))
                      for route, unit in contract["routes"].items()}
    modules = []
    for folder in ("scripts", "tools", "runner", "templates", "dance-quality-system"):
        for source in sorted((repo / folder).rglob("*.py")):
            if any(part.startswith(".") or part == "__pycache__" for part in source.relative_to(repo).parts):
                continue
            text = source.read_text(encoding="utf-8-sig")
            tree = ast.parse(text, filename=str(source))
            nodes = list(ast.walk(tree))
            modules.append({"path": source.relative_to(repo).as_posix(), "lines": len(text.splitlines()),
                            "functions": sum(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) for node in nodes),
                            "process_calls": sum(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                                                 and isinstance(node.func.value, ast.Name)
                                                 and node.func.value.id == "subprocess" for node in nodes),
                            "silent_handlers": sum(isinstance(node, ast.ExceptHandler) and len(node.body) == 1
                                                   and isinstance(node.body[0], ast.Pass) for node in nodes)})
    return {"artifacts_by_type": artifact_types, "scripts": len(modules),
            "totals": {k: sum(row[k] for row in modules)
                       for k in ("lines", "functions", "process_calls", "silent_handlers")},
            "largest": sorted(modules, key=lambda row: -row["lines"])[:10]}
