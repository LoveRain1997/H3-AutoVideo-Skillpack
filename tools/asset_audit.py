#!/usr/bin/env python3
"""资产链确定性审计：角色/场景/道具图 → reference-map → project.assets → 段引用。

只检查「登记与文件是否一致」，不评价美术，不生成图片。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

PROJECT = "project.json"
REFERENCE_MAP = "task/reference-map.json"
KINDS = {"character", "scene", "prop", "asset"}


def _load(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve(root: Path, raw: str) -> Path:
    p = Path(str(raw))
    return p if p.is_absolute() else root / p


def audit(root: Path) -> dict:
    root = root.resolve()
    project = _load(root / PROJECT)
    rmap = _load(root / REFERENCE_MAP)
    errors: list[dict] = []
    warnings: list[dict] = []
    if not (root / PROJECT).is_file():
        errors.append({"code": "E_PROJECT_MISSING", "asset": "project",
                       "message": f"缺少 {PROJECT}"})
    if not (root / REFERENCE_MAP).is_file():
        errors.append({"code": "E_REFERENCE_MAP_MISSING", "asset": "reference-map",
                       "message": f"缺少 {REFERENCE_MAP}"})
    assets = [a for a in (project.get("assets") or []) if isinstance(a, dict)]
    by_id = {str(a.get("id")): a for a in assets if a.get("id")}

    image_facts = []
    for a in assets:
        aid = str(a.get("id") or "?")
        kind = str(a.get("kind") or "")
        if kind not in KINDS:
            errors.append({"code": "E_ASSET_KIND", "asset": aid,
                           "message": f"kind 非法：{kind!r}"})
        raw = str(a.get("file") or "")
        if not raw:
            if kind in ("character", "scene", "prop"):
                warnings.append({"code": "W_ASSET_MISSING_FILE", "asset": aid,
                                 "message": "资产尚未生成文件；生成后必须回填 file/sha256"})
            continue
        p = _resolve(root, raw)
        if not p.is_file():
            errors.append({"code": "E_ASSET_FILE_MISSING", "asset": aid,
                           "message": f"file 不存在：{raw}"})
            continue
        fact = {"asset": aid, "role": a.get("asset_role") or a.get("role") or kind,
                "file": raw, "width": None, "height": None}
        try:
            from PIL import Image
            with Image.open(p) as im:
                fact["width"], fact["height"] = im.size
        except (ImportError, OSError, ValueError) as exc:
            fact["unverified"] = str(exc)
        image_facts.append(fact)
        want = str(a.get("sha256") or "")
        if want and _sha256(p) != want:
            errors.append({"code": "E_ASSET_SHA_MISMATCH", "asset": aid,
                           "message": f"sha256 与文件不一致：{raw}"})

    ref_assets = [a for a in (rmap.get("assets") or []) if isinstance(a, dict)]
    ref_by_label = {str(a.get("label")): a for a in ref_assets if a.get("label")}
    for a in ref_assets:
        label = str(a.get("label") or "?")
        source = str(a.get("source") or "")
        if not source:
            errors.append({"code": "E_REF_SOURCE_MISSING", "asset": label,
                           "message": "reference-map 资产缺 source"})
            continue
        if not _resolve(root, source).is_file():
            errors.append({"code": "E_REF_FILE_MISSING", "asset": label,
                           "message": f"source 不存在：{source}"})
        if str(a.get("role") or "") == "opening_hero_keyframe":
            scopes = a.get("effective_scope") or a.get("scope")
            bits = list(scopes) if isinstance(scopes, (list, tuple, set)) else [scopes]
            if any(str(x or "").strip() in ("", "all", "*", "全片") for x in bits):
                errors.append({"code": "E_OPENING_SCOPE_ALL", "asset": label,
                               "message": "开场姿态权不能写 all/全片；身份权另登记一条"})

    scenes = [s for s in (project.get("scenes") or []) if isinstance(s, dict)]
    for sc in scenes:
        sid = str(sc.get("id") or "?")
        for aid in sc.get("ref_assets") or []:
            if str(aid) not in by_id:
                errors.append({"code": "E_SCENE_ASSET_UNKNOWN", "scene": sid,
                               "message": f"ref_assets 引用了 project.assets 中不存在的 {aid}"})
        for raw in sc.get("ref_files") or []:
            if not _resolve(root, str(raw)).is_file():
                errors.append({"code": "E_SCENE_REF_MISSING", "scene": sid,
                               "message": f"ref_files 文件不存在：{raw}"})
        first = str(sc.get("first_frame") or "")
        if first:
            if not _resolve(root, first).is_file():
                errors.append({"code": "E_SCENE_FIRST_FRAME_MISSING", "scene": sid,
                               "message": f"first_frame 不存在：{first}"})
            opening = [a for a in ref_assets
                       if str(a.get("role") or "") == "opening_hero_keyframe"
                       and str(a.get("keyframe_control") or "") == "native_keyframe"
                       and _resolve(root, str(a.get("source") or "")) == _resolve(root, first)]
            if not opening:
                warnings.append({"code": "W_FIRST_FRAME_NOT_OPENING", "scene": sid,
                                 "message": "first_frame 未在 reference-map 登记为 opening_hero_keyframe"})

    return {"schema": "asset-audit/v1", "root": str(root),
            "errors": errors, "warnings": warnings, "images": image_facts,
            "counts": {"project_assets": len(assets), "reference_assets": len(ref_assets),
                       "scenes": len(scenes)}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=".")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true",
                    help="warnings 也算失败（资产阶段完成时使用）")
    args = ap.parse_args(argv)
    out = audit(Path(args.root))
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for e in out["errors"]:
            print(f"ERROR {e['code']} {e.get('asset') or e.get('scene')}: {e['message']}")
        for w in out["warnings"]:
            print(f"WARN  {w['code']} {w.get('asset') or w.get('scene')}: {w['message']}")
        blocked = bool(out["errors"]) or (args.strict and bool(out["warnings"]))
        print(f"ASSET AUDIT {'BLOCKED' if blocked else 'OK'}："
              f"{len(out['errors'])} error / {len(out['warnings'])} warning")
    return 1 if out["errors"] or (args.strict and out["warnings"]) else 0


if __name__ == "__main__":
    sys.exit(main())
