#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared asset identity, path canonicalization and image-slot resolution.

This module is the single deterministic authority for:
  - mapping an asset id to its registered path (assets/manifest.json is authoritative);
  - resolving on-disk path spelling (Windows case-insensitive, POSIX case-sensitive);
  - resolving image_input_slots by asset_id (preferred) or legacy match;
  - detecting ambiguous ids, conflicting records and unresolved slots.

It never renames or deletes user files and never changes image content.
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import time
from pathlib import Path

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")


class AssetError(ValueError):
    pass


def _diag(code: str, detail: str, **extra) -> dict:
    data = {"code": code, "detail": detail}
    data.update({k: v for k, v in extra.items() if v is not None})
    return data


def path_semantics() -> str:
    return "windows_ci" if os.name == "nt" else "posix_cs"


def path_key(value: str) -> str:
    """Comparison key for the running platform. Never used on POSIX to fold case."""
    s = str(value).replace("\\", "/")
    return s.casefold() if os.name == "nt" else s


def _rel_posix(root: Path, target: Path) -> str | None:
    try:
        return target.resolve().relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        try:
            return os.path.relpath(str(target), str(root)).replace("\\", "/")
        except ValueError:
            return None


def _walk_case_insensitive(abs_path: Path) -> tuple[Path | None, bool, list[str]]:
    """Resolve actual on-disk spelling. Returns (canonical, case_mismatch, ambiguous_names)."""
    parts = list(abs_path.parts)
    anchor = abs_path.anchor
    if parts and parts[0] == anchor:
        parts = parts[1:]
    cur = Path(anchor) if anchor else Path(".")
    mismatch = False
    ambiguous: list[str] = []
    for part in parts:
        if part in ("", "."):
            continue
        if part == "..":
            cur = cur.parent
            continue
        try:
            entries = list(cur.iterdir())
        except OSError:
            return None, mismatch, ambiguous
        exact_hits = [e for e in entries if e.name == part]
        if len(exact_hits) == 1:
            cur = exact_hits[0]
            continue
        hits = [e for e in entries if e.name.casefold() == part.casefold()]
        if len(hits) > 1:
            ambiguous.extend(str(h) for h in hits)
            return None, mismatch, ambiguous
        if len(hits) == 1:
            cur = hits[0]
            mismatch = True
            continue
        return None, mismatch, ambiguous
    return cur, mismatch, ambiguous


def canonicalize_path(root: Path, raw: str, *, must_exist: bool = True) -> dict:
    """Resolve one path relative to root without changing disk state.

    Returns a dict with: ok, exists, input, path (project-relative when inside),
    absolute, canonical, case_mismatch, code, detail.
    """
    root = Path(root).resolve()
    raw_s = str(raw or "").strip()
    base = {
        "ok": False, "exists": False, "input": raw_s, "path": raw_s.replace("\\", "/"),
        "absolute": None, "canonical": None, "case_mismatch": False,
        "code": None, "detail": "",
    }
    if not raw_s:
        base.update(code="E_ASSET_PATH_MISSING", detail="empty asset path")
        return base
    p = Path(raw_s).expanduser()
    abs_path = Path(os.path.abspath(str(p if p.is_absolute() else root / p)))
    canonical = abs_path
    case_mismatch = False
    if os.name == "nt":
        canonical, case_mismatch, ambiguous = _walk_case_insensitive(abs_path)
        if ambiguous:
            base.update(code="E_ASSET_ID_AMBIGUOUS",
                        detail=f"路径规范化后存在多个候选：{ambiguous}",
                        absolute=str(abs_path))
            return base
        if canonical is None:
            if must_exist:
                base.update(code="E_ASSET_PATH_MISSING",
                            detail=f"资产文件不存在：{raw_s}", absolute=str(abs_path))
                return base
            canonical = abs_path
    else:
        if not abs_path.exists():
            # POSIX stays case-sensitive: report the likely case typo but do not accept it.
            parent = abs_path.parent
            hits = []
            try:
                if parent.is_dir():
                    hits = [e for e in parent.iterdir()
                            if e.name.casefold() == abs_path.name.casefold()
                            and e.name != abs_path.name]
            except OSError:
                pass
            if hits:
                base.update(code="E_ASSET_PATH_CASE_MISMATCH",
                            detail=(f"路径大小写与磁盘不一致（POSIX 区分大小写）：{raw_s} "
                                    f"≠ {hits[0].name}"),
                            absolute=str(abs_path))
                return base
            if must_exist:
                base.update(code="E_ASSET_PATH_MISSING",
                            detail=f"资产文件不存在：{raw_s}", absolute=str(abs_path))
                return base
    exists = canonical.exists()
    if must_exist and not exists:
        base.update(code="E_ASSET_PATH_MISSING", detail=f"资产文件不存在：{raw_s}",
                    absolute=str(canonical))
        return base
    rel = _rel_posix(root, canonical)
    base.update(ok=True, exists=exists, absolute=str(canonical),
                canonical=rel if rel is not None else str(canonical),
                path=rel if rel is not None else str(canonical),
                case_mismatch=case_mismatch,
                code="E_ASSET_PATH_CASE_MISMATCH" if case_mismatch else None,
                detail=("路径大小写已规范到磁盘真实拼写" if case_mismatch else ""))
    return base


def canonical_ref_path(root: Path, raw: str) -> str:
    """Best-effort canonical spelling for a project path; keeps input if unresolved."""
    res = canonicalize_path(root, raw, must_exist=False)
    if res["exists"] and res.get("canonical"):
        return str(res["canonical"])
    return str(raw or "").replace("\\", "/")


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig")), None
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError) as exc:
        return None, str(exc)


def reference_map_path(root: Path) -> Path | None:
    for rel in ("task/reference-map.json", "reference-map.json"):
        p = Path(root) / rel
        if p.is_file():
            return p
    return None


class AssetRegistry:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.assets: dict[str, dict] = {}
        self.alias_paths: set[str] = set()
        self.issues: list[dict] = []
        self.repairs: list[dict] = []
        self._load()

    def _add_issue(self, code: str, detail: str, **extra) -> None:
        self.issues.append(_diag(code, detail, **extra))

    def _register(self, asset_id: str, rel: str, origin: str) -> None:
        resolved = canonicalize_path(self.root, rel, must_exist=False)
        canonical = str(resolved.get("canonical") or rel).replace("\\", "/")
        if resolved.get("case_mismatch") and resolved.get("exists"):
            self.repairs.append({"kind": "asset_path_case", "asset_id": asset_id,
                                 "from": rel, "to": canonical, "source": origin})
        if resolved.get("code") == "E_ASSET_ID_AMBIGUOUS":
            self._add_issue("E_ASSET_ID_AMBIGUOUS", resolved["detail"],
                            asset_id=asset_id, source=origin)
            return
        if not resolved.get("exists"):
            self._add_issue("E_ASSET_PATH_MISSING", resolved.get("detail") or f"资产不存在：{rel}",
                            asset_id=asset_id, path=rel, source=origin)
        old = self.assets.get(asset_id)
        if old is not None:
            same = path_key(old["path"]) == path_key(canonical) or path_key(old["canonical"]) == path_key(str(resolved.get("absolute") or canonical))
            if not same:
                self._add_issue("E_ASSET_SOURCE_CONFLICT",
                                f"资产 {asset_id} 在 {old['source']} 与 {origin} 指向不同路径："
                                f"{old['path']} ≠ {canonical}",
                                asset_id=asset_id, paths=[old["path"], canonical])
            return
        if asset_id:
            self.assets[asset_id] = {"asset_id": asset_id, "path": canonical,
                                     "canonical": str(resolved.get("absolute") or canonical),
                                     "exists": bool(resolved.get("exists")),
                                     "source": origin, "case_mismatch": bool(resolved.get("case_mismatch"))}
        if canonical:
            self.alias_paths.add(path_key(canonical))

    def _load(self) -> None:
        manifest_path = self.root / "assets" / "manifest.json"
        manifest, err = _read_json(manifest_path)
        if err:
            self._add_issue("E_ASSET_SOURCE_CONFLICT", f"资产清单无法解析：{err}",
                            path="assets/manifest.json")
        if isinstance(manifest, dict):
            rows = manifest.get("assets") or []
        elif isinstance(manifest, list):
            rows = manifest
        else:
            rows = []
        seen_ids: dict[str, str] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            aid = str(row.get("asset_id") or row.get("id") or "").strip()
            rel = row.get("path") or row.get("file") or ""
            if not aid or not isinstance(rel, str) or not rel:
                continue
            key = aid.casefold()
            if key in seen_ids and path_key(seen_ids[key]) != path_key(rel):
                self._add_issue("E_ASSET_ID_AMBIGUOUS",
                                f"assets/manifest.json 中资产 {aid} 出现多次且路径不同",
                                asset_id=aid, paths=[seen_ids[key], rel])
                continue
            seen_ids[key] = rel
            self._register(aid, rel, "assets/manifest.json")
        ref_path = reference_map_path(self.root)
        ref_doc, ref_err = _read_json(ref_path) if ref_path else (None, None)
        if ref_err:
            self._add_issue("E_ASSET_SOURCE_CONFLICT", f"参考映射无法解析：{ref_err}",
                            path=str(ref_path.relative_to(self.root)).replace("\\", "/"))
        if isinstance(ref_doc, dict):
            for row in ref_doc.get("references") or []:
                if not isinstance(row, dict):
                    continue
                aid = str(row.get("asset_id") or row.get("id") or "").strip()
                rel = row.get("file") or row.get("path") or ""
                if aid and isinstance(rel, str) and rel:
                    self._register(aid, rel, ref_path.name if ref_path else "reference-map.json")
            for row in ref_doc.get("assets") or []:
                if not isinstance(row, dict):
                    continue
                aid = str(row.get("asset_id") or row.get("id") or "").strip()
                rel = row.get("source") if isinstance(row.get("source"), str) else (
                    row.get("file") or row.get("path") or "")
                if aid and isinstance(rel, str) and rel:
                    self._register(aid, rel, f"{ref_path.name}:assets" if ref_path else "reference-map.json")

    def resolve_id(self, asset_id: str) -> dict | None:
        if asset_id in self.assets:
            return self.assets[asset_id]
        key = str(asset_id).casefold()
        matches = [v for k, v in self.assets.items() if k.casefold() == key]
        if len(matches) > 1:
            self._add_issue("E_ASSET_ID_AMBIGUOUS",
                            f"资产 ID {asset_id} 存在大小写冲突的多个登记", asset_id=asset_id)
            return None
        return matches[0] if matches else None


def load_registry(root: Path) -> AssetRegistry:
    return AssetRegistry(root)


def _pool_entries(refs: list[str] | None) -> list[str]:
    return [str(r) for r in (refs or []) if str(r or "").strip()]


def resolve_image_slots(mapping: dict | None, refs: list[str] | None, *,
                        root: Path | None = None,
                        registry: AssetRegistry | None = None) -> dict:
    """Resolve image_input_slots against the actual reference pool.

    Returns {"bindings": [...], "errors": [...]}. Each binding is
    {"index", "node", "field", "ref", "by": "asset_id"|"match", "value"}.
    Legacy `match` keeps its meaning and uses platform-aware comparison
    (Windows case-insensitive, POSIX case-sensitive).
    """
    slots = (mapping or {}).get("image_input_slots")
    pool = _pool_entries(refs)
    bindings: list[dict] = []
    errors: list[dict] = []
    if not isinstance(slots, list) or not slots:
        return {"bindings": bindings, "errors": errors}
    if registry is None and root is not None:
        registry = load_registry(root)

    def add_error(code: str, detail: str, *, index: int, slot: dict, **extra) -> None:
        errors.append(_diag(code, detail, index=index, node=str(slot.get("node") or ""),
                            field=str(slot.get("field") or "image"), **extra))

    for i, slot in enumerate(slots):
        if not isinstance(slot, dict) or not slot.get("node"):
            errors.append(_diag("E_ASSET_SLOT_UNRESOLVED",
                                f"image_input_slots 第 {i + 1} 项缺少 node", index=i))
            continue
        aid = str(slot.get("asset_id") or "").strip()
        pat = str(slot.get("match") or "").strip()
        if not aid and not pat:
            continue
        hit = None
        if aid:
            if registry is None:
                add_error("E_ASSET_SLOT_UNRESOLVED",
                          f"槽位 {slot.get('node')}.{slot.get('field', 'image')} 使用 asset_id={aid}，"
                          "但当前没有资产注册表（缺少工程根或 manifest）",
                          index=i, slot=slot, asset_id=aid)
                continue
            rec = registry.resolve_id(aid)
            if rec is None:
                # resolve_id may have recorded an ambiguity issue; surface it as slot failure.
                add_error("E_ASSET_SLOT_UNRESOLVED",
                          f"槽位引用的资产 ID {aid} 未登记", index=i, slot=slot, asset_id=aid)
                continue
            target_keys = {path_key(rec["path"]), path_key(Path(rec["path"]).name),
                           path_key(str(rec.get("canonical") or ""))}
            hits = [r for r in pool if path_key(r) in target_keys
                    or path_key(Path(r.replace("\\", "/")).name) == path_key(Path(rec["path"]).name)]
            if not hits:
                add_error("E_ASSET_SLOT_UNRESOLVED",
                          f"槽位要求 asset_id={aid}（{rec['path']}），但本段参考图里没有：{pool}",
                          index=i, slot=slot, asset_id=aid, expected=rec["path"])
                continue
            hit, by, value = hits[0], "asset_id", aid
        else:
            pat_norm = pat.replace("\\", "/")
            if pat_norm.lower().endswith(IMAGE_EXTS):
                want = path_key(Path(pat_norm).name)
                hits = [r for r in pool
                        if path_key(Path(r.replace("\\", "/")).name) == want]
            else:
                needle = path_key(pat_norm)
                hits = [r for r in pool if needle in path_key(r.replace("\\", "/"))]
            # Deduplicate identical pool entries while preserving order.
            hits = list(dict.fromkeys(hits))
            if not hits:
                add_error("E_ASSET_SLOT_UNRESOLVED",
                          f"第 {i + 1} 个槽要求参考图路径含“{pat}”，但本段参考图里没有：{pool}",
                          index=i, slot=slot, match=pat)
                continue
            if len(hits) > 1:
                add_error("E_ASSET_ID_AMBIGUOUS",
                          f"第 {i + 1} 个槽的匹配“{pat}”命中多张参考图，无法唯一绑定：{hits}",
                          index=i, slot=slot, match=pat, candidates=hits)
                continue
            hit, by, value = hits[0], "match", pat
        bindings.append({"index": i, "node": str(slot["node"]),
                         "field": str(slot.get("field") or "image"),
                         "ref": hit, "by": by, "value": value})
    return {"bindings": bindings, "errors": errors}


def format_errors(errors: list[dict]) -> str:
    return "；".join(f"[{e.get('code')}] {e.get('detail')}" for e in errors)


def _atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp",
                                    dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        os.replace(tmp_name, path)
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass


def canonicalize_project_paths(root: Path, *, apply: bool = False, include_design=True) -> dict:
    """Repair only provable case-spelling differences in manifest/reference-map.

    Returns {"repairs": [...], "conflicts": [...], "applied": bool}. Never renames
    files or changes asset identity/content. The caller is responsible for backups.
    """
    root = Path(root).resolve()
    reg = load_registry(root)
    repairs: list[dict] = []
    by_id_new: dict[str, str] = {}
    for aid, rec in reg.assets.items():
        if rec.get("case_mismatch"):
            by_id_new[aid.casefold()] = rec["path"]
    # Even if registry already saw manifest clean, reference-map may spell it differently.
    manifest_path = root / "assets" / "manifest.json"
    manifest, _ = _read_json(manifest_path)
    changed_files: dict[Path, object] = {}

    def fix_rows(rows, getter):
        if not isinstance(rows, list):
            return
        for row in rows:
            if not isinstance(row, dict):
                continue
            for key in getter(row):
                val = row.get(key)
                if not isinstance(val, str) or not val.strip():
                    continue
                res = canonicalize_path(root, val, must_exist=False)
                if res.get("exists") and res.get("canonical") and str(res["canonical"]) != val.replace("\\", "/"):
                    repairs.append({"kind": "asset_path_case", "path": val,
                                    "canonical": res["canonical"], "field": key,
                                    "asset_id": row.get("asset_id") or row.get("id")})
                    row[key] = res["canonical"]

    if isinstance(manifest, dict):
        fix_rows(manifest.get("assets") or [], lambda r: ("path", "file"))
        changed_files[manifest_path] = manifest
    ref_path = reference_map_path(root)
    ref_doc, _ = _read_json(ref_path) if ref_path else (None, None)
    if include_design and isinstance(ref_doc, dict):
        fix_rows(ref_doc.get("references") or [], lambda r: ("file", "path"))
        fix_rows(ref_doc.get("assets") or [], lambda r: ("source", "file", "path"))
        changed_files[ref_path] = ref_doc
    if apply and repairs:
        for path, doc in changed_files.items():
            _atomic_write_json(path, doc)
    # Conflict diagnostics are always returned; caller decides whether to block.
    conflicts = [i for i in reg.issues if i.get("code") in (
        "E_ASSET_SOURCE_CONFLICT", "E_ASSET_ID_AMBIGUOUS", "E_ASSET_PATH_MISSING")]
    return {"repairs": repairs, "conflicts": conflicts, "applied": bool(apply and repairs),
            "path_semantics": path_semantics()}


def summarize(registry: AssetRegistry) -> dict:
    return {"assets": len(registry.assets), "issues": list(registry.issues),
            "repairs": list(registry.repairs), "path_semantics": path_semantics()}