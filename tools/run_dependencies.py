# -*- coding: utf-8 -*-
"""Which finished units no longer match the upstream products they were made from.

Reads only the Runner's own run record (``.run_state.json``) and the products on
disk. No new ledger: the Runner writes ``deps`` — the sha256 of every upstream
product a unit was made from — into that unit's record, and this module compares
those hashes with the products as they are now. A unit's fingerprint covers the
files it actually read, so it is regenerated once it runs again; until then
nothing on disk says it is out of date. That is what this module reports.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

STATE_FILE = ".run_state.json"


def _sha(path):
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def load_state(root):
    path = Path(root) / STATE_FILE
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


def stale_units(state, root):
    """Finished units whose recorded upstream inputs differ from the products now on disk.

    Each row is ``{"id", "sources", "via"}``: ``sources`` lists the upstream
    units whose product changed (``from``, the hash ``used``, the hash ``current``);
    ``via`` lists upstream units that are themselves stale, so this unit goes
    stale as soon as they are regenerated. Units made before ``deps`` was
    recorded cannot be judged and are left out.
    """
    root = Path(root)
    done = {key.split(":", 1)[1]: entry for key, entry in (state or {}).items()
            if key.startswith("scene:") and isinstance(entry, dict) and entry.get("status") == "completed"}
    current = {}
    for sid, entry in done.items():
        product = entry.get("file")
        path = Path(product) if product else None
        if path is not None and not path.is_absolute():
            path = root / path
        current[sid] = _sha(path) if path is not None else None

    def deps_of(entry):
        deps = entry.get("deps")
        return deps if isinstance(deps, dict) else {}

    stale = {}
    for sid, entry in done.items():
        changed = [{"from": src, "used": str(used), "current": current[src]}
                   for src, used in deps_of(entry).items()
                   if src in current and current[src] != used]
        if changed:
            stale[sid] = {"id": sid, "sources": changed, "via": []}
    grew = True
    while grew:
        grew = False
        for sid, entry in done.items():
            if sid in stale:
                continue
            feeders = sorted(src for src in deps_of(entry) if src in stale)
            if feeders:
                stale[sid] = {"id": sid, "sources": [], "via": feeders}
                grew = True
    return sorted(stale.values(), key=lambda row: (not row["sources"], str(row["id"])))


def describe(rows):
    """One line per stale unit, naming what changed or what will change upstream."""
    lines = []
    for row in rows:
        if row["sources"]:
            why = "上游 " + "/".join(s["from"] for s in row["sources"]) + " 已变"
        else:
            why = "经 " + "/".join(row["via"]) + " 间接受影响"
        lines.append(f"{row['id']}（{why}）")
    return lines
