#!/usr/bin/env python3
"""LoRA 宿主层能力判定（lora-runtime/v1）。

判定链：LoRA 文件 → 引擎版本/二进制身份 → 宿主层注册表 → 目标模块 →
checkpoint/quant/load_mode → 实际加载。只做静态判定，不加载权重。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "lora-runtime/v1"
PROFILES = Path(__file__).resolve().parents[1] / "templates" / "tela" / "profiles.json"
STATUSES = ("VERIFIED", "UNSUPPORTED_TARGET", "COMPATIBLE_PRUNED",
            "UNVERIFIED_RUNTIME", "LOAD_FAILED")


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def load_host_registry(path: str | Path | None = None) -> dict:
    p = Path(path) if path else PROFILES
    doc = json.loads(p.read_text(encoding="utf-8"))
    reg = doc.get("lora_host_linears") if isinstance(doc, dict) else None
    if not isinstance(reg, dict) or not isinstance(reg.get("versions"), dict):
        raise ValueError("profiles.json 缺 lora_host_linears.versions")
    return reg


def registry_sha256(registry: dict) -> str:
    raw = json.dumps(registry, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _match(pattern: str, target: str) -> bool:
    if target == pattern:
        return True
    base = pattern[:-1] if pattern.endswith("*") else pattern
    return target.startswith(base)


def target_supported(version: str, target: str, *, registry: dict | None = None) -> dict:
    reg = registry or load_host_registry()
    versions = reg["versions"]
    if version not in versions:
        return {"target": target, "supported": False,
                "reason": f"Tela {version} 未登记宿主层注册表"}
    row = versions[version]
    layers = {
        "recognized": any(_match(p, target) for p in row.get("recognized_tensor_prefixes", [])),
        "registered": any(_match(p, target) for p in row.get("registered_host_linears", [])),
        "handler": any(_match(p, target) for p in row.get("implemented_load_handlers", [])),
    }
    return {"target": target, "supported": all(layers.values()), "layers": layers}


def evaluate(*, version: str, target_prefixes: list[str], lora_path: str = "",
             lora_sha256: str = "", binary_sha256: str = "",
             checkpoint_sha256: str = "", quant: str = "", load_mode: str = "branch",
             registry: dict | None = None, pruned: bool = False,
             render_succeeded: bool = False) -> dict:
    reg = registry or load_host_registry()
    unsupported = [t for t in target_prefixes if not target_supported(version, t, registry=reg)["supported"]]
    if unsupported and not pruned:
        status = "UNSUPPORTED_TARGET"
    elif unsupported and pruned:
        # 剪枝版仍需实机加载；静态只到 COMPATIBLE_PRUNED
        status = "COMPATIBLE_PRUNED"
    elif not binary_sha256:
        status = "UNVERIFIED_RUNTIME"
    elif render_succeeded:
        status = "VERIFIED"
    else:
        status = "UNVERIFIED_RUNTIME"
    return {
        "schema": SCHEMA,
        "lora": {
            "path": lora_path,
            "sha256": lora_sha256 or None,
            "target_prefixes": list(target_prefixes),
        },
        "engine": {
            "name": "tela",
            "version": version,
            "binary_path": "",
            "binary_sha256": binary_sha256 or None,
            "host_linear_registry_sha256": registry_sha256(reg),
        },
        "checkpoint": {"path": "", "sha256": checkpoint_sha256 or None},
        "quant": quant,
        "load_mode": load_mode,
        "status": status,
        "unsupported_targets": unsupported,
        "pruned": bool(pruned),
        "evidence": [],
        "checked_at": _now(),
    }


def can_write(record: dict) -> tuple[bool, str]:
    """add_lora 写入前的唯一放行判断。"""
    status = str((record or {}).get("status") or "")
    if status in ("VERIFIED", "COMPATIBLE_PRUNED"):
        return True, status
    return False, status or "UNVERIFIED_RUNTIME"
