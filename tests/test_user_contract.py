"""Creative OS Core - user contract checks (via validate_project_state)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests.creative_os_support import (  # noqa: E402
    codes, run_tool, scaffold_project, validate_project_state,
)

VPS = validate_project_state


def check(root: Path) -> dict:
    task = root / "task"
    code, out, _ = run_tool(VPS, "check", str(task / "creative_project.json"), "--json")
    return {"code": code, "report": json.loads(out)}


def edit_contract(root: Path, mutate) -> None:
    path = root / "task" / "common" / "user-contract.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    mutate(doc)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def test_valid_contract_passes(tmp_path):
    scaffold_project(tmp_path)
    assert check(tmp_path)["code"] == 0


def test_duplicate_constraint_ids_rejected(tmp_path):
    scaffold_project(tmp_path)
    edit_contract(tmp_path, lambda d: d["constraints"].append(
        dict(d["constraints"][0], statement="另一条")))
    result = check(tmp_path)
    assert codes(result["report"], "E_ID_DUPLICATE")


def test_unknown_constraint_kind_rejected(tmp_path):
    scaffold_project(tmp_path)
    edit_contract(tmp_path, lambda d: d["constraints"][0].update(kind="nice_to_have"))
    result = check(tmp_path)
    assert codes(result["report"], "E_SCHEMA_ENUM")


def test_hard_constraint_without_failure_condition_warns(tmp_path):
    scaffold_project(tmp_path)
    edit_contract(tmp_path, lambda d: d["constraints"][0].pop("failure_condition"))
    result = check(tmp_path)
    assert result["code"] == 0
    assert any(w["code"] == "W_HARD_NO_FAILURE_CONDITION" for w in result["report"]["warnings"])


def test_bad_contract_version_rejected(tmp_path):
    scaffold_project(tmp_path)
    edit_contract(tmp_path, lambda d: d.update(contract_version=0))
    result = check(tmp_path)
    assert codes(result["report"], "E_SCHEMA_VERSION")


def test_verbatim_requests_are_kept_verbatim(tmp_path):
    scaffold_project(tmp_path)
    doc = json.loads((tmp_path / "task/common/user-contract.json").read_text(encoding="utf-8"))
    assert doc["verbatim_requests"][0]["text"] == "图1背景必须保留"
