#!/usr/bin/env python3
"""场景资产使用缺口（asset-usage/v1）。

只回答“登记的场景资产有没有被实际挂进对应 Scene/Job 的 ref_files”。
不决定导演要不要用某个场景。
"""
from __future__ import annotations

import json
from pathlib import Path

SCHEMA = "asset-usage/v1"


def _load(path) -> dict:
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


def _registered(reference_map: dict) -> dict[str, dict]:
    out = {}
    for item in reference_map.get("assets") or []:
        if isinstance(item, dict) and item.get("asset_id"):
            out[str(item["asset_id"])] = item
    return out


def _attached(resolution: dict) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    segments = resolution.get("segments") if isinstance(resolution.get("segments"), dict) else {}
    for seg_id, seg in segments.items():
        for ref in (seg or {}).get("references") or []:
            if not isinstance(ref, dict):
                continue
            key = str(ref.get("asset_id") or ref.get("file") or "")
            if key:
                out.setdefault(key, []).append(str(seg_id))
    return out


def build(*, plan: dict, reference_map: dict, resolution: dict | None = None,
          project: dict | None = None) -> dict:
    registered = _registered(reference_map or {})
    attached = _attached(resolution or {})
    required: dict[str, list[str]] = {}
    for scene in (plan or {}).get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        aid = scene.get("location_asset_id")
        if aid:
            required.setdefault(str(aid), []).append(str(scene.get("id") or ""))
    rows = []
    for aid, meta in registered.items():
        segs = attached.get(aid, [])
        need = required.get(aid, [])
        if segs:
            status, reason = "ATTACHED", None
        elif need:
            status, reason = "PENDING", "location_asset_id 要求使用，但未进入任何 ref_files"
        else:
            status, reason = "NOT_USED", meta.get("reason") or "no shot in this episode uses it"
        rows.append({
            "asset_id": aid,
            "registered": True,
            "required_by": need,
            "attached_segments": segs,
            "status": status,
            "reason": reason,
        })
    for aid, need in required.items():
        if aid not in registered:
            rows.append({
                "asset_id": aid,
                "registered": False,
                "required_by": need,
                "attached_segments": [],
                "status": "PENDING",
                "reason": "location_asset_id 指向的资产未在 reference-map 登记",
            })
    return {"schema": SCHEMA, "assets": rows}


def errors(report: dict) -> list[dict]:
    issues = []
    for row in (report or {}).get("assets") or []:
        if row.get("status") == "PENDING":
            issues.append({"code": "E_SCENE_ASSET_UNATTACHED",
                           "asset_id": row.get("asset_id"), "message": row.get("reason")})
        elif row.get("status") == "NOT_USED" and not row.get("reason"):
            issues.append({"code": "E_ASSET_NOT_USED_REASON_MISSING",
                           "asset_id": row.get("asset_id"), "message": "NOT_USED 缺 reason"})
    return issues
