#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""image_engine_guard.py —— 图片引擎归属与溯源校验（可并入 gate.py）

规则（三条，全部可机器判定）：
  E_IMAGE_ENGINE_UNSPECIFIED  资产图没有 engine 字段（谁出的图不可查）
  E_IMAGE_ENGINE_UNKNOWN       engine.name 不在允许集合内
  W_IMAGE_MIXED_ENGINE         同一工程出现两个图引擎，且 engine_policy 未声明

用法:
  python tools/image_engine_guard.py <项目目录> [--json]
退出码: 0 无 error；1 有 error。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ALLOWED = {"comfyui", "comfyui+qwen2.1", "qwen2.1"}
VIDEO_ALLOWED = {"tela", "tela+h3-ref2va"}


def load(p: str):
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def collect(project: str):
    refs = load(os.path.join(project, "task", "common", "reference-registry.json")) or {}
    assets = load(os.path.join(project, "task", "common", "asset-registry.json")) or {}
    rows = []
    for r in refs.get("references", []):
        rows.append({"id": r.get("reference_id"), "file": r.get("file"), "engine": r.get("engine")})
    for group in ("characters", "locations", "props"):
        for item in assets.get(group, []):
            img = item.get("image") or {}
            if img:
                rows.append({"id": item.get("asset_id"), "file": img.get("path"), "engine": img.get("engine")})
    return refs, rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    refs, rows = collect(a.project)

    errors, warns = [], []
    names = set()
    for r in rows:
        eng = r.get("engine")
        if not eng or not eng.get("name"):
            errors.append({"code": "E_IMAGE_ENGINE_UNSPECIFIED", "target": r["id"], "file": r["file"],
                           "fix": "补 engine{name,version,checkpoint,seed,size,steps}"})
            continue
        n = str(eng.get("name")).strip().lower()
        names.add(n)
        if n not in ALLOWED:
            errors.append({"code": "E_IMAGE_ENGINE_UNKNOWN", "target": r["id"], "engine": n,
                           "fix": f"允许集合：{sorted(ALLOWED)}"})

    policy = (refs.get("engine_policy") or {})
    declared = str(policy.get("image", "")).strip().lower()
    if len(names) > 1 and not declared:
        warns.append({"code": "W_IMAGE_MIXED_ENGINE", "engines": sorted(names),
                      "fix": "在 reference-registry.json 写 engine_policy.image 声明唯一图引擎"})
    if declared and len(names) > 1 and declared not in names:
        warns.append({"code": "W_IMAGE_MIXED_ENGINE", "engines": sorted(names), "declared": declared,
                      "fix": "声明与实测不一致，二选一"})

    out = {"schema": "image-engine-guard/v1", "rows": len(rows), "errors": errors, "warnings": warns,
           "ok": not errors}
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(f"检查 {len(rows)} 条图片记录：error {len(errors)} / warning {len(warns)}")
        for e in errors:
            print(f"  ERROR {e['code']} {e.get('target')} {e.get('file') or e.get('engine')}")
        for w in warns:
            print(f"  WARN  {w['code']} {w.get('engines')}")
        print("RESULT OK" if not errors else "RESULT FAIL")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
