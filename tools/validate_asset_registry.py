#!/usr/bin/env python3
"""Validator for the shared asset registry (Creative OS Core).

  python tools/validate_asset_registry.py check <asset-registry.json> \
      [--reference-registry reference-registry.json] [--root <project root>] [--json]

Checks: unique ids, canonical/variant consistency (no cycles, canonical root
reachable), approval state of canonical anchors, reference resolution, file
existence and sha256 match. Hash/path mismatches make the asset stale - the
validator reports them as blocking errors instead of letting them silently pass.

Error families:
  E_SCHEMA_*    structural/enum violations
  E_ID_*        duplicate asset ids
  E_REF_*       variant/refs point to unknown objects
  E_CYCLE_*     variant_of chain contains a cycle or never reaches a canonical root
  E_APPROVAL_*  canonical anchor without approved state
  E_FILE_*      registered asset file missing on disk
  E_HASH_*      declared sha256 does not match the file on disk
  W_*           warnings (do not block)
  N_*           notes: facts for the reviewer, no verdict

Exit codes: 0 = pass, 1 = errors found, 2 = usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = "asset-registry/v1"
SHA = re.compile(r"^[0-9a-f]{64}$")


class Report:
    def __init__(self) -> None:
        self.errors: list[dict] = []
        self.warnings: list[dict] = []
        self.notes: list[dict] = []

    def error(self, code: str, path: str, message: str) -> None:
        self.errors.append({"code": code, "path": path, "message": message})

    def warn(self, code: str, path: str, message: str) -> None:
        self.warnings.append({"code": code, "path": path, "message": message})

    def note(self, code: str, path: str, message: str) -> None:
        """A fact for the reviewer; not a defect and not a deduction."""
        self.notes.append({"code": code, "path": path, "message": message})


def load_json(path: Path, report: Report, where: str):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        report.error("E_REF_MISSING_FILE", where, f"file not found: {path}")
    except json.JSONDecodeError as exc:
        report.error("E_SCHEMA_JSON", where, f"{path}: invalid JSON ({exc})")
    return None


def check_registry(data, report: Report, root: Path, ref_ids: set[str] | None) -> None:
    if data.get("schema_version") != SCHEMA_VERSION:
        report.error("E_SCHEMA_VERSION", "schema_version",
                     f"expected {SCHEMA_VERSION!r}, got {data.get('schema_version')!r}")
    assets = data.get("assets")
    if not isinstance(assets, list):
        report.error("E_SCHEMA_TYPE", "assets", "assets must be an array")
        return

    by_id: dict[str, dict] = {}
    for i, asset in enumerate(assets):
        loc = f"assets[{i}]"
        aid = asset.get("asset_id")
        if not isinstance(aid, str) or not re.fullmatch(r"AST-[A-Za-z0-9-]+", aid):
            report.error("E_SCHEMA_ID", loc, f"asset_id must match AST-..., got {aid!r}")
            continue
        if aid in by_id:
            report.error("E_ID_DUPLICATE", loc, f"duplicate asset_id {aid!r}")
        by_id[aid] = asset

        if asset.get("canonical"):
            if asset.get("canonical_asset_id") is not None or asset.get("variant_of") is not None:
                report.error("E_SCHEMA_CANONICAL", f"{loc}",
                             f"canonical asset {aid} must have canonical_asset_id=null and variant_of=null")
            if asset.get("approval", {}).get("status") != "approved":
                report.error("E_APPROVAL_NOT_APPROVED", f"{loc}.approval",
                             f"canonical anchor {aid} requires approval.status=approved before it can be referenced by plans")
        if asset.get("status") == "stale":
            report.note("N_STALE_ASSET", loc, f"asset {aid} is marked stale; it must not be used silently")
        if asset.get("immutable_dimensions") and asset.get("mutable_dimensions"):
            overlap = set(asset["immutable_dimensions"]) & set(asset["mutable_dimensions"])
            if overlap:
                report.error("E_SCHEMA_DIMENSIONS", f"{loc}",
                             f"dimensions declared both immutable and mutable: {sorted(overlap)}")

    # variant chain integrity: variant_of must exist; walk up to a canonical root; detect cycles.
    for i, asset in enumerate(assets):
        aid = asset.get("asset_id")
        if asset.get("variant_of") is None:
            continue
        loc = f"assets[{i}]"
        parent_id = asset["variant_of"]
        if parent_id not in by_id:
            report.error("E_REF_UNRESOLVED", loc, f"{aid}: variant_of points to unknown asset {parent_id!r}")
            continue
        seen = {aid}
        cur = parent_id
        reached_canonical = False
        while True:
            if cur in seen:
                report.error("E_CYCLE_VARIANT", loc, f"{aid}: variant_of chain contains a cycle at {cur!r}")
                break
            seen.add(cur)
            parent = by_id.get(cur)
            if parent is None:
                report.error("E_REF_UNRESOLVED", loc, f"{aid}: variant_of chain hits unknown asset {cur!r}")
                break
            if parent.get("canonical"):
                reached_canonical = True
                break
            nxt = parent.get("variant_of")
            if nxt is None:
                report.error("E_CYCLE_NO_ROOT", loc,
                             f"{aid}: variant_of chain ends at non-canonical asset {cur!r} without a canonical root")
                break
            cur = nxt
        if reached_canonical and not asset.get("canonical"):
            root_id = cur
            if asset.get("canonical_asset_id") not in (None, root_id):
                report.error("E_REF_MISMATCH", loc,
                             f"{aid}: canonical_asset_id {asset.get('canonical_asset_id')!r} does not match the canonical root {root_id!r}")

    # file existence + hash + reference resolution
    for i, asset in enumerate(assets):
        loc = f"assets[{i}]"
        rel = asset.get("path")
        f = None
        if isinstance(rel, str) and rel.strip():
            p = Path(rel)
            if p.is_absolute() or ".." in p.parts:
                report.error("E_SCHEMA_PATH", f"{loc}.path",
                             f"path must be relative to the project root, got {rel!r}")
            else:
                f = root / p
                if not f.exists():
                    report.error("E_FILE_MISSING", f"{loc}.path", f"asset file does not exist: {rel}")
        else:
            report.error("E_SCHEMA_REQUIRED", f"{loc}.path", "path must be a non-empty string")
        sha = asset.get("sha256")
        if sha is not None:
            if not SHA.fullmatch(sha):
                report.error("E_SCHEMA_HASH", f"{loc}.sha256", "sha256 must be 64 lowercase hex chars")
            elif f is not None and f.is_file():
                actual = hashlib.sha256(f.read_bytes()).hexdigest()
                if actual != sha:
                    report.error("E_HASH_MISMATCH", f"{loc}.sha256",
                                 f"declared sha256 does not match file content: {rel} (asset becomes stale)")
        if ref_ids is not None:
            for j, rid in enumerate(asset.get("refs", [])):
                if rid not in ref_ids:
                    report.error("E_REF_UNRESOLVED", f"{loc}.refs[{j}]",
                                 f"asset cites unknown reference_id {rid!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_check = sub.add_parser("check", help="validate an asset registry")
    p_check.add_argument("registry", help="path to asset-registry.json")
    p_check.add_argument("--reference-registry", dest="ref_registry", default=None,
                         help="path to reference-registry.json for refs[] resolution")
    p_check.add_argument("--root", default=None,
                         help="project root for resolving relative asset paths "
                              "(default: the directory three levels above the registry file)")
    p_check.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    reg_path = Path(args.registry).resolve()
    root = Path(args.root).resolve() if args.root else reg_path.parent.parent.parent
    report = Report()

    ref_ids: set[str] | None = None
    if args.ref_registry:
        refs_doc = load_json(Path(args.ref_registry).resolve(), report, "--reference-registry")
        if isinstance(refs_doc, dict):
            ref_ids = {r.get("reference_id") for r in refs_doc.get("references", [])
                       if isinstance(r, dict)}

    data = load_json(reg_path, report, "registry")
    if isinstance(data, dict):
        check_registry(data, report, root, ref_ids)

    if args.as_json:
        out = {
            "status": "PASS" if not report.errors else "FAIL",
            "errors": report.errors,
            "warnings": report.warnings,
            "notes": report.notes,
            "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for e in report.errors:
            print(f"ERROR  {e['code']:<26} {e['path']}: {e['message']}")
        for w in report.warnings:
            print(f"WARN   {w['code']:<26} {w['path']}: {w['message']}")
        for n in report.notes:
            print(f"NOTE   {n['code']:<26} {n['path']}: {n['message']}")
        if not report.errors:
            print("OK - asset registry valid" + (f" ({len(report.warnings)} warning(s))" if report.warnings else ""))
    return 0 if not report.errors else 1


if __name__ == "__main__":
    sys.exit(main())
