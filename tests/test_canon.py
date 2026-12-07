"""Creative OS Core - canon checks (via validate_project_state)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests.creative_os_support import (  # noqa: E402
    codes, empty_canon, run_tool, scaffold_project, sample_canon, validate_project_state,
)

VPS = validate_project_state


def check(root: Path) -> dict:
    task = root / "task"
    code, out, _ = run_tool(VPS, "check", str(task / "creative_project.json"), "--json")
    return {"code": code, "report": json.loads(out)}


def write_canon(root: Path, entries: list[dict]) -> None:
    path = root / "task" / "common" / "canon.json"
    path.write_text(json.dumps({"schema_version": "canon/v1", "entries": entries},
                               ensure_ascii=False, indent=2), encoding="utf-8")


def test_valid_canon_passes(tmp_path):
    scaffold_project(tmp_path)
    assert check(tmp_path)["code"] == 0


def test_source_fact_without_evidence_rejected(tmp_path):
    scaffold_project(tmp_path)
    entry = sample_canon()["entries"][0]
    entry["source_refs"] = []
    write_canon(tmp_path, [entry])
    result = check(tmp_path)
    assert codes(result["report"], "E_AUTH_FACT_WITHOUT_EVIDENCE")


def test_inference_stays_flagged_not_factual(tmp_path):
    scaffold_project(tmp_path)
    entries = sample_canon()["entries"]
    assert entries[1]["epistemic_status"] == "safe_inference"
    assert check(tmp_path)["code"] == 0, "safe_inference without refs is legal (but flagged)"


def test_canon_citing_unknown_source_rejected(tmp_path):
    scaffold_project(tmp_path)
    entry = sample_canon()["entries"][0]
    entry["source_refs"] = [{"source_id": "SRC-999"}]
    write_canon(tmp_path, [entry])
    result = check(tmp_path)
    assert codes(result["report"], "E_REF_UNRESOLVED")


def test_duplicate_canon_ids_rejected(tmp_path):
    scaffold_project(tmp_path)
    entries = sample_canon()["entries"]
    entries[1]["canon_id"] = entries[0]["canon_id"]
    write_canon(tmp_path, entries)
    result = check(tmp_path)
    assert codes(result["report"], "E_ID_DUPLICATE")


def test_supersedes_unknown_target_rejected(tmp_path):
    scaffold_project(tmp_path)
    entries = sample_canon()["entries"]
    entries[0]["supersedes"] = ["CAN-999"]
    write_canon(tmp_path, entries)
    result = check(tmp_path)
    assert codes(result["report"], "E_REF_UNRESOLVED")


def test_superseded_chain_keeps_history(tmp_path):
    scaffold_project(tmp_path)
    entries = sample_canon()["entries"]
    corrected = dict(entries[0], canon_id="CAN-003",
                     claim="角色A知道信件已被替换", epistemic_status="user_fact",
                     supersedes=["CAN-001"])
    entries[0]["status"] = "superseded"
    write_canon(tmp_path, entries + [corrected])
    assert check(tmp_path)["code"] == 0
    assert entries[0]["status"] == "superseded", "superseded entries are kept, never deleted"


def test_empty_canon_passes(tmp_path):
    scaffold_project(tmp_path, with_samples=False)
    write_canon(tmp_path, [])
    assert check(tmp_path)["code"] == 0
