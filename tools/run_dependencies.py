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
FILE_DEP_PREFIX = "file:"      # static input asset: path relative to project root, or absolute


def _dep_path(root, key):
    raw = key[len(FILE_DEP_PREFIX):]
    path = Path(raw)
    return path if path.is_absolute() else root / path


def _sha(path):
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
    except (OSError, ValueError):
        return None
    return digest.hexdigest()


def verified_product(root, record):
    """Only accept a non-empty project product matching the runner's own digest."""
    name = record.get("file")
    if not isinstance(name, str) or not name:
        return None
    try:
        path = (root / name).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file() or not path.stat().st_size:
            return None
        digest = _sha(path)
        return path if digest and digest == record.get("sha256") else None
    except (OSError, ValueError, RuntimeError):
        return None


def verified_delivery(root, cfg, delivery):
    """Use the same full-selection and merge checks for task advance and final."""
    if not isinstance(cfg, dict) or not isinstance(delivery, dict):
        return None
    if delivery.get("scope") != "full" or delivery.get("status") != "merged" or delivery.get("missing"):
        return None
    scenes = cfg.get("scenes")
    if not isinstance(scenes, list) or not scenes or not all(isinstance(s, dict) for s in scenes):
        return None
    if (delivery.get("selected") != [s.get("id") for s in scenes]
            or type(delivery.get("expected_count")) is not int or delivery["expected_count"] != len(scenes)):
        return None
    target = cfg.get("merged_file") or "output/merged.mp4"
    if not isinstance(target, str) or Path(str(delivery.get("file") or "")) != Path(target):
        return None
    return verified_product(root, delivery)


def load_state_checked(root):
    """Return (state, error). A missing file means no state; a corrupt file is an error,
    never indistinguishable from an empty state."""
    path = Path(root) / STATE_FILE
    if not path.is_file():
        return {}, None
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return {}, f"{STATE_FILE} 无法读取或解析：{exc}"
    if not isinstance(value, dict):
        return {}, f"{STATE_FILE} 不是 JSON 对象"
    for key, entry in value.items():
        if not key.startswith("scene:"):
            continue
        if not isinstance(entry, dict):
            return {}, f"{STATE_FILE} {key} 不是 JSON 对象"
        for field, expected in (("file", str), ("deps", dict)):
            if entry.get(field) is not None and not isinstance(entry[field], expected):
                return {}, f"{STATE_FILE} {key}.{field} 类型错误"
    return value, None


def load_state(root):
    return load_state_checked(root)[0]


def stale_units(state, root, known_units=None):
    """Finished units whose recorded upstream inputs cannot be trusted as current.

    Each row is ``{"id", "sources", "via"}``: ``sources`` lists the upstream units
    that changed (``from``, hash ``used``, hash ``current``), are no longer completed,
    or have lost their run record while still belonging to the work
    (``reason=record_missing``). ``via`` lists upstream units that are themselves
    stale, so this unit goes stale as soon as they are regenerated. Units made
    before ``deps`` was recorded cannot be judged and are left out.
    """
    root = Path(root)
    all_entries = {key.split(":", 1)[1]: entry for key, entry in (state or {}).items()
                   if key.startswith("scene:") and isinstance(entry, dict)}
    done = {sid: entry for sid, entry in all_entries.items() if entry.get("status") == "completed"}
    current = {}
    for sid, entry in done.items():
        product = entry.get("file")
        path = Path(product) if product else None
        if path is not None and not path.is_absolute():
            path = root / path
        current[sid] = _sha(path) if path is not None else None
    known = set(known_units) if known_units is not None else None

    def deps_of(entry):
        deps = entry.get("deps")
        return deps if isinstance(deps, dict) else {}

    stale = {}
    for sid, entry in done.items():
        changed = []
        for src, used in deps_of(entry).items():
            if src.startswith(FILE_DEP_PREFIX):
                now = _sha(_dep_path(root, src))
                if now != used:
                    changed.append({"from": src[len(FILE_DEP_PREFIX):], "used": str(used),
                                    "current": now,
                                    "reason": "asset_missing" if now is None else "asset_changed"})
                continue
            if src in current:
                if current[src] != used:
                    changed.append({"from": src, "used": str(used), "current": current[src]})
            elif src in all_entries:
                changed.append({"from": src, "used": str(used), "current": None,
                                "reason": "not_completed", "status": all_entries[src].get("status")})
            elif known is not None and src in known:
                changed.append({"from": src, "used": str(used), "current": None,
                                "reason": "record_missing"})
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
            labels = []
            for source in row["sources"]:
                reason = source.get("reason")
                if reason == "not_completed":
                    labels.append(f"{source['from']}（未完成/失败）")
                elif reason == "record_missing":
                    labels.append(f"{source['from']}（运行记录缺失）")
                elif reason == "asset_missing":
                    labels.append(f"{source['from']}（输入文件缺失）")
                elif reason == "asset_changed":
                    labels.append(f"{source['from']}（输入文件）")
                else:
                    labels.append(str(source["from"]))
            blocked = any(s.get("reason") in ("not_completed", "record_missing", "asset_missing")
                          for s in row["sources"])
            suffix = " 不可验证" if blocked else " 已变"
            why = "上游 " + "/".join(labels) + suffix
        else:
            why = "经 " + "/".join(row["via"]) + " 间接受影响"
        lines.append(f"{row['id']}（{why}）")
    return lines
