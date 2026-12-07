#!/usr/bin/env python3
"""Validate task/reference-map.json independently of the composition checker.

The composition checker only verifies the `source` block embedded in each motion.
It never looks at the reference map, so a map can point at a missing file, reuse a
picture number, or claim a scope no segment has. Those are exactly the failures
that only surface at generation time, when it is too late to fix cheaply.

What is checked:
  * file exists (relative to the project root), picture numbers are unique;
  * role is one of the reference roles, scope covers real segments;
  * every <Picture N> in `assets` has a `references` entry and vice versa;
  * two pictures claiming the same exclusive role over overlapping scopes;
  * picture_subject_map points at declared pictures/subjects;
  * with --prompts: every <Picture N> used in the prompts is declared, and every
    declared picture is actually used (a declared-but-unused reference is a
    licence nobody exercises, which the map should record as role=style at most).

Usage:
  python tools/validate_dance_references.py --map task/reference-map.json
  python tools/validate_dance_references.py --map task/reference-map.json \
      --composition task/dance-composition.json --prompts docs/03_prompts.md --root .
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROLES = {"identity_costume", "world_master", "environment", "pose_structure",
         "camera_composition", "style", "prop", "previous_segment_frame"}
# Roles that may legitimately be split across several pictures for different
# segments. Two identity anchors over the same segment is a real conflict.
EXCLUSIVE = {"identity_costume", "pose_structure", "camera_composition",
             "previous_segment_frame"}
LABEL = re.compile(r"<Picture\s+(\d+)>", re.I)
SEG = re.compile(r"SEG(\d{1,3})", re.I)


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def segment_ids(composition: dict | None) -> list[str]:
    if not composition:
        return []
    return [str(seg.get("id")) for seg in composition.get("segments") or [] if seg.get("id")]


def expand_scope(scope: str) -> set[int]:
    """'SEG01, SEG19' / 'SEG02-SEG18' / '全片' -> set of segment numbers."""
    text = str(scope or "")
    out: set[int] = set()
    for match in re.finditer(r"SEG(\d{1,3})\s*[-–~至]\s*(?:SEG)?(\d{1,3})", text, re.I):
        lo, hi = sorted((int(match.group(1)), int(match.group(2))))
        out.update(range(lo, hi + 1))
    remainder = re.sub(r"SEG(\d{1,3})\s*[-–~至]\s*(?:SEG)?(\d{1,3})", " ", text, flags=re.I)
    out.update(int(m) for m in SEG.findall(remainder))
    if "全片" in text:
        out.update(range(1, 100))
    return out


def check(doc: dict, root: Path, composition: dict | None = None,
          prompts: str | None = None) -> list[str]:
    errs: list[str] = []
    refs = doc.get("references")
    assets = doc.get("assets")
    if not isinstance(refs, list) or not refs:
        errs.append("MAP: references must be a non-empty list")
        refs = []
    if not isinstance(assets, list) or not assets:
        errs.append("MAP: assets must be a non-empty list")

    seg_ids = segment_ids(composition)
    known = {int(s[3:]) for s in seg_ids if s.upper().startswith("SEG") and s[3:].isdigit()}

    seen_pictures: dict[int, dict] = {}
    files: dict[int, str] = {}
    for index, ref in enumerate(refs):
        where = f"references[{index}]"
        picture = ref.get("picture")
        if not isinstance(picture, int) or picture < 1:
            errs.append(f"PICTURE: {where}.picture must be an integer >= 1")
            continue
        if picture in seen_pictures:
            errs.append(f"PICTURE-DUP: <Picture {picture}> declared twice")
        seen_pictures[picture] = ref
        role = ref.get("role")
        if role not in ROLES:
            errs.append(f"ROLE: {where}.role={role!r} is not a reference role")
        file = str(ref.get("file") or "")
        if not file:
            errs.append(f"FILE: {where}.file is empty")
        elif not (root / file).exists():
            errs.append(f"FILE-MISSING: {where}.file {file!r} does not exist under {root}")
        files[picture] = file
        scopes = ref.get("scopes")
        if not isinstance(scopes, list) or not scopes:
            errs.append(f"SCOPE: {where}.scopes must be a non-empty list")
            continue
        covered: set[int] = set()
        for scope in scopes:
            covered |= expand_scope(scope)
        if known and not covered:
            errs.append(f"SCOPE-EMPTY: {where}.scopes {scopes!r} names no SEGxx")
        if known and covered - known:
            errs.append(f"SCOPE-UNKNOWN: {where}.scopes covers {sorted(covered - known)} "
                        "which no segment in the composition has")

    # same exclusive role on overlapping scopes = two anchors fighting for one body
    items = list(seen_pictures.items())
    for i, (pa, a) in enumerate(items):
        for pb, b in items[i + 1:]:
            if a.get("role") != b.get("role") or a.get("role") not in EXCLUSIVE:
                continue
            sa = set().union(*(expand_scope(s) for s in a.get("scopes") or [])) if a.get("scopes") else set()
            sb = set().union(*(expand_scope(s) for s in b.get("scopes") or [])) if b.get("scopes") else set()
            overlap = sa & sb
            if overlap:
                errs.append(f"ROLE-CONFLICT: <Picture {pa}> and <Picture {pb}> both claim "
                            f"{a.get('role')} on segments {sorted(overlap)}")

    assets_by_picture: dict[int, dict] = {}
    labels_seen: set[str] = set()
    for index, asset in enumerate(assets or []):
        where = f"assets[{index}]"
        label = str(asset.get("label") or "")
        if not label:
            errs.append(f"ASSET-LABEL: {where}.label is empty")
            continue
        if label in labels_seen:
            errs.append(f"ASSET-DUP: label {label} appears twice")
        labels_seen.add(label)
        for key in ("controls", "preserve", "forbid"):
            value = asset.get(key)
            if not isinstance(value, list) or not value:
                errs.append(f"ASSET-{key.upper()}: {label}.{key} must be a non-empty list")
        source = str(asset.get("source") or "")
        if not source:
            errs.append(f"ASSET-SOURCE: {label}.source is empty")
        elif not (root / source).exists():
            errs.append(f"ASSET-FILE-MISSING: {label}.source {source!r} does not exist")
        if not str(asset.get("scope") or "").strip():
            errs.append(f"ASSET-SCOPE: {label}.scope is empty")
        match = LABEL.fullmatch(label)
        if match:
            assets_by_picture[int(match.group(1))] = asset
            if int(match.group(1)) not in seen_pictures:
                errs.append(f"ASSET-ORPHAN: {label} has no references[] entry")
            elif (root / source).exists() and files.get(int(match.group(1))) != source:
                errs.append(f"ASSET-SOURCE-DRIFT: {label}.source {source!r} != "
                            f"references file {files.get(int(match.group(1)))!r}")
    for picture in seen_pictures:
        if picture not in assets_by_picture:
            errs.append(f"ASSET-MISSING: <Picture {picture}> has no assets[] row")

    subjects = {str(s.get("id")) for s in doc.get("subjects") or [] if s.get("id")}
    for label, subject in (doc.get("picture_subject_map") or {}).items():
        match = LABEL.fullmatch(str(label))
        if not match or int(match.group(1)) not in seen_pictures:
            errs.append(f"SUBJECT-MAP: {label} is not a declared picture")
        if subjects and str(subject) not in subjects:
            errs.append(f"SUBJECT-MAP: {label} maps to unknown {subject}")

    if prompts is not None:
        used = {int(m) for m in LABEL.findall(prompts)}
        for picture in sorted(used - set(seen_pictures)):
            errs.append(f"PROMPT-UNDECLARED: <Picture {picture}> is used in prompts but absent from the map")
        for picture in sorted(set(seen_pictures) - used):
            errs.append(f"PROMPT-UNUSED: <Picture {picture}> is declared but never used in prompts")
    return errs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="validate a dance reference map")
    parser.add_argument("--map", required=True, help="task/reference-map.json")
    parser.add_argument("--composition", help="task/dance-composition.json (to check scope coverage)")
    parser.add_argument("--prompts", help="prompt markdown (to check declared vs used pictures)")
    parser.add_argument("--root", default=".", help="project root for relative file paths")
    args = parser.parse_args(argv)

    map_path = Path(args.map)
    root = Path(args.root).resolve()
    if not args.root or args.root == ".":
        root = map_path.resolve().parent.parent
    if not map_path.exists():
        print(f"MISSING: {map_path}")
        return 2
    composition = load_json(Path(args.composition)) if args.composition else None
    prompts = Path(args.prompts).read_text(encoding="utf-8") if args.prompts else None
    errs = check(load_json(map_path), root, composition, prompts)
    if errs:
        print(f"DANCE REFERENCES FAIL ({len(errs)} error(s))")
        for err in errs:
            print(f"  ERROR {err}")
        return 1
    print("DANCE REFERENCES OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
