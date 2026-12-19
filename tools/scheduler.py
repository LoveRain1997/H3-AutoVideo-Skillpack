# -*- coding: utf-8 -*-
"""Optional parallel scheduler for independent deterministic tasks.

Single-process execution is the default and always sufficient; this helper is
an opt-in speed-up for tasks with no direct dependency on each other (e.g. local
checks of separate files).  A failing task never cancels unrelated tasks.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor


def run(tasks: list[tuple[str, callable]], *, workers: int | None = None,
        parallel: bool = False) -> dict[str, dict]:
    """Run independent named tasks; return {name: {"ok": bool, "value": ..., "error": ...}}."""
    names = [name for name, _ in tasks]
    if len(set(names)) != len(names):
        raise ValueError("task names must be unique")
    if not parallel or len(tasks) <= 1:
        results = {}
        for name, fn in tasks:
            try:
                results[name] = {"ok": True, "value": fn(), "error": None}
            except Exception as exc:  # noqa: BLE001 - surfaced to caller per task
                results[name] = {"ok": False, "value": None, "error": str(exc)}
        return results
    results = {}
    count = workers or min(4, len(tasks))
    with ThreadPoolExecutor(max_workers=count) as pool:
        futures = {pool.submit(fn): name for name, fn in tasks}
        for future, name in futures.items():
            try:
                results[name] = {"ok": True, "value": future.result(), "error": None}
            except Exception as exc:  # noqa: BLE001
                results[name] = {"ok": False, "value": None, "error": str(exc)}
    return results