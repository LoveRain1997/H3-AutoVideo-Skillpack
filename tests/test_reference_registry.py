"""Creative OS Core - reference registry per-dimension authority checks."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests.creative_os_support import (  # noqa: E402
    codes, empty_reference_registry, run_tool, sample_reference_registry,
    scaffold_project, validate_project_state,
)

VPS = validate_project_state


def check(root: Path) -> dict:
    task = root / "task"
    code, out, _ = run_tool(VPS, "check", str(task / "creative_project.json"), "--json")
    return {"code": code, "report": json.loads(out)}


def write_refs(root: Path, references: list[dict]) -> None:
    path = root / "task" / "common" / "reference-registry.json"
    path.write_text(json.dumps({"schema_version": "reference-registry/v1",
                                "references": references}, ensure_ascii=False, indent=2),
                    encoding="utf-8")


def test_valid_registry_passes(tmp_path):
    scaffold_project(tmp_path)
    assert check(tmp_path)["code"] == 0


def test_missing_authority_dimension_rejected(tmp_path):
    scaffold_project(tmp_path)
    ref = sample_reference_registry()["references"][0]
    del ref["authority"]["lighting"]
    write_refs(tmp_path, [ref])
    result = check(tmp_path)
    assert codes(result["report"], "E_SCHEMA_MISSING")


def test_invalid_authority_level_rejected(tmp_path):
    scaffold_project(tmp_path)
    ref = sample_reference_registry()["references"][0]
    ref["authority"]["lighting"] = "somewhat_important"
    write_refs(tmp_path, [ref])
    result = check(tmp_path)
    assert codes(result["report"], "E_SCHEMA_ENUM")


def test_reference_citing_unknown_source_rejected(tmp_path):
    scaffold_project(tmp_path)
    ref = sample_reference_registry()["references"][0]
    ref["source_id"] = "SRC-999"
    write_refs(tmp_path, [ref])
    result = check(tmp_path)
    assert codes(result["report"], "E_REF_UNRESOLVED")


def test_duplicate_reference_ids_rejected(tmp_path):
    scaffold_project(tmp_path)
    refs = sample_reference_registry()["references"]
    refs.append(json.loads(json.dumps(refs[0])))
    write_refs(tmp_path, refs)
    result = check(tmp_path)
    assert codes(result["report"], "E_ID_DUPLICATE")


def test_full_authority_dimensions_are_explicit(tmp_path):
    ref = sample_reference_registry()["references"][0]
    dims = ref["authority"]
    assert set(dims) == {"identity", "face", "hair", "costume", "body_proportion",
                         "pose", "action", "environment", "lighting", "color_palette",
                         "props", "camera", "composition", "style", "text_overlay"}
    assert dims["identity"] == "authoritative" and dims["pose"] == "reference_only"
