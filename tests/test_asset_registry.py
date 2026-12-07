"""Creative OS Core - asset registry checks (canonical/variant/approval/hash)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests.creative_os_support import (  # noqa: E402
    codes, run_tool, sample_asset_registry, sample_reference_registry,
    scaffold_project, validate_asset_registry,
)

VAR = validate_asset_registry


def check(root: Path, extra: list[str] | None = None) -> dict:
    reg = root / "task" / "common" / "asset-registry.json"
    argv = ["check", str(reg), "--root", str(root), "--json"] + (extra or [])
    code, out, _ = run_tool(VAR, *argv)
    return {"code": code, "report": json.loads(out)}


def write_registry(root: Path, assets: list[dict]) -> None:
    path = root / "task" / "common" / "asset-registry.json"
    path.write_text(json.dumps({"schema_version": "asset-registry/v1", "assets": assets},
                               ensure_ascii=False, indent=2), encoding="utf-8")


def test_valid_registry_passes(tmp_path):
    scaffold_project(tmp_path)
    refs = tmp_path / "task" / "common" / "reference-registry.json"
    result = check(tmp_path, ["--reference-registry", str(refs)])
    assert result["code"] == 0, result["report"]["errors"]


def test_canonical_with_variant_pointer_rejected(tmp_path):
    scaffold_project(tmp_path)
    assets = sample_asset_registry(tmp_path)["assets"]
    assets[0]["variant_of"] = "AST-CHAR-A-SMILE"
    write_registry(tmp_path, assets)
    result = check(tmp_path)
    assert codes(result["report"], "E_SCHEMA_CANONICAL")


def test_variant_without_canonical_root_rejected(tmp_path):
    scaffold_project(tmp_path)
    assets = sample_asset_registry(tmp_path)["assets"]
    assets[0]["canonical"] = False  # root no longer canonical
    write_registry(tmp_path, assets)
    result = check(tmp_path)
    assert codes(result["report"], "E_CYCLE_NO_ROOT")


def test_variant_cycle_rejected(tmp_path):
    scaffold_project(tmp_path)
    assets = sample_asset_registry(tmp_path)["assets"]
    assets[0]["canonical"] = False
    assets[0]["variant_of"] = "AST-CHAR-A-SMILE"
    assets[1]["variant_of"] = "AST-CHAR-A-BASE"
    write_registry(tmp_path, assets)
    result = check(tmp_path)
    assert codes(result["report"], "E_CYCLE_VARIANT")


def test_variant_of_unknown_asset_rejected(tmp_path):
    scaffold_project(tmp_path)
    assets = sample_asset_registry(tmp_path)["assets"]
    assets[1]["variant_of"] = "AST-GHOST"
    write_registry(tmp_path, assets)
    result = check(tmp_path)
    assert codes(result["report"], "E_REF_UNRESOLVED")


def test_unapproved_canonical_anchor_rejected(tmp_path):
    scaffold_project(tmp_path)
    assets = sample_asset_registry(tmp_path)["assets"]
    assets[0]["approval"]["status"] = "draft"
    write_registry(tmp_path, assets)
    result = check(tmp_path)
    assert codes(result["report"], "E_APPROVAL_NOT_APPROVED")


def test_missing_asset_file_rejected(tmp_path):
    scaffold_project(tmp_path)
    assets = sample_asset_registry(tmp_path)["assets"]
    (tmp_path / assets[0]["path"]).unlink()
    result = check(tmp_path)
    assert codes(result["report"], "E_FILE_MISSING")


def test_hash_mismatch_rejected(tmp_path):
    scaffold_project(tmp_path)
    assets = sample_asset_registry(tmp_path)["assets"]
    (tmp_path / assets[0]["path"]).write_bytes(b"tampered")
    result = check(tmp_path)
    assert codes(result["report"], "E_HASH_MISMATCH")


def test_reference_resolution(tmp_path):
    scaffold_project(tmp_path)
    assets = sample_asset_registry(tmp_path)["assets"]
    assets[0]["refs"] = ["REF-999"]
    write_registry(tmp_path, assets)
    result = check(tmp_path, ["--reference-registry",
                              str(tmp_path / "task/common/reference-registry.json")])
    assert codes(result["report"], "E_REF_UNRESOLVED")


def test_stale_asset_warns_but_can_pass(tmp_path):
    scaffold_project(tmp_path)
    assets = sample_asset_registry(tmp_path)["assets"]
    assets[1]["status"] = "stale"
    write_registry(tmp_path, assets)
    result = check(tmp_path)
    assert result["code"] == 0
    assert any(w["code"] == "W_STALE_ASSET" for w in result["report"]["warnings"])


def test_immutable_mutable_overlap_rejected(tmp_path):
    scaffold_project(tmp_path)
    assets = sample_asset_registry(tmp_path)["assets"]
    assets[0]["mutable_dimensions"].append("identity")
    write_registry(tmp_path, assets)
    result = check(tmp_path)
    assert codes(result["report"], "E_SCHEMA_DIMENSIONS")
