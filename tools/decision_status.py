#!/usr/bin/env python3
"""决策与资产状态投影（decision-status/v1）。

只读聚合：creative_decisions / lora_decision / asset-usage / previews /
P4 approval，输出统一 overall。任何 SKIPPED / DEFERRED / PENDING / NOT_RUN
不得被投影成 PASS 或 DONE。
"""
from __future__ import annotations

import json
from pathlib import Path

SCHEMA = "decision-status/v1"


def _load(path) -> dict:
    if not path:
        return {}
    p = Path(path)
    if not p.is_file():
        return {}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except Exception:
        return {}


def _lora_status(root: Path) -> dict:
    doc = _load(root / "task" / "lora_decision.json")
    items = doc.get("loras") if isinstance(doc.get("loras"), list) else []
    counts = {"APPLIED": 0, "SKIPPED": 0, "DEFERRED": 0}
    for item in items:
        if not isinstance(item, dict):
            continue
        decision = str(item.get("decision") or "").lower()
        status = str(item.get("execution_status") or "").upper()
        if not status:
            status = {"enable": "APPLIED", "disable": "SKIPPED"}.get(decision, "DEFERRED")
        counts[status if status in counts else "DEFERRED"] += 1
    return counts


def _scene_status(root: Path) -> dict:
    doc = _load(root / "task" / "asset-usage.json")
    counts = {"ATTACHED": 0, "NOT_USED": 0, "PENDING": 0}
    for row in doc.get("assets") or []:
        if isinstance(row, dict):
            status = str(row.get("status") or "PENDING").upper()
            counts[status if status in counts else "PENDING"] += 1
    return counts


def _preview_status(root: Path, cfg: dict) -> dict:
    counts = {"PASSED": 0, "FAILED": 0, "NOT_RUN": 0}
    for variant in cfg.get("variants") or []:
        if not isinstance(variant, dict):
            continue
        status = str(variant.get("status") or "NOT_RUN").upper()
        counts[status if status in counts else "NOT_RUN"] += 1
    return counts


def _p4_status(root: Path) -> str:
    doc = _load(root / "task" / "approval.json")
    status = str(doc.get("status") or "").upper()
    if status in ("APPROVED", "PENDING", "REJECTED"):
        return status
    if doc.get("artifact") and doc.get("sha256"):
        return "APPROVED"
    return "PENDING"


def build(root: str | Path) -> dict:
    root = Path(root)
    lora = _lora_status(root)
    scene = _scene_status(root)
    preview = _preview_status(root, _load(root / "task" / "build-config.json"))
    p4 = _p4_status(root)
    if p4 == "REJECTED" or preview["FAILED"]:
        overall = "FAIL"
    elif p4 != "APPROVED" or lora["DEFERRED"] or scene["PENDING"]:
        overall = "BLOCKED" if p4 != "APPROVED" else "PENDING"
    elif preview["NOT_RUN"]:
        overall = "PENDING"
    elif lora["SKIPPED"] or scene["NOT_USED"]:
        overall = "PASS_WITH_SKIPS"
    else:
        overall = "PASS"
    return {
        "schema": SCHEMA,
        "lora": lora,
        "scene_assets": scene,
        "previews": preview,
        "p4_approval": p4,
        "overall": overall,
    }


def write(root: str | Path) -> Path:
    root = Path(root)
    doc = build(root)
    path = root / "task" / "decision-status.json"
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path
