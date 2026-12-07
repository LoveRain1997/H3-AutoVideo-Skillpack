"""validate_prompts.py mode=drama gate: plan presence, legacy fail-closed, approval."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests.drama_support import (  # noqa: E402
    contract_hash, sample_plan, write_contract, write_plan,
)


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"_vg_{name}", REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"_vg_{name}"] = mod
    spec.loader.exec_module(mod)
    return mod


VP = _load("validate_prompts")


def make_project(root: Path, shots: int = 1) -> Path:
    doc = {
        "mode": "drama",
        "engine": "comfyui",
        "scenes": [{"id": "S01", "seconds": 12.4, "shots": shots,
                     "prompt": "Night office. <Picture 1> ## H3 BODY\nShe holds the folder."}],
    }
    p = root / "project.json"
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return p


def errs_of(root: Path) -> list[str]:
    return VP.validate(root / "project.json")


def test_missing_plan_fails(tmp_path):
    make_project(tmp_path)
    assert any("DRAMA-PLAN-MISSING" in e for e in errs_of(tmp_path))


def test_legacy_plan_fails_closed(tmp_path):
    make_project(tmp_path)
    legacy = tmp_path / "task" / "director_plan.json"
    legacy.parent.mkdir(parents=True)
    legacy.write_text(json.dumps({"schema": "director-plan/v3", "scenes": []}), encoding="utf-8")
    assert any("DRAMA-PLAN-LEGACY" in e for e in errs_of(tmp_path))


def test_unapproved_plan_fails(tmp_path):
    make_project(tmp_path)
    write_contract(tmp_path)
    write_plan(tmp_path, sample_plan())  # status=draft
    assert any("DRAMA-PLAN-NOT-APPROVED" in e for e in errs_of(tmp_path))


def test_approved_valid_plan_has_no_plan_errors(tmp_path):
    make_project(tmp_path)
    write_contract(tmp_path)
    plan = sample_plan(status="approved", review_refs=["REV-001"],
                       input_hashes={"contract": contract_hash(tmp_path)})
    write_plan(tmp_path, plan)
    errs = errs_of(tmp_path)
    assert not any(e.startswith("DRAMA-PLAN-") for e in errs), errs
