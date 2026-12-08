"""Independent-session behavior-case packet tests (never claim a case passed)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("run_behavior_cases", REPO / "tools" / "run_behavior_cases.py")
TOOL = importlib.util.module_from_spec(spec)
sys.modules["run_behavior_cases"] = TOOL
spec.loader.exec_module(TOOL)


def test_list_all_cases():
    assert TOOL.main(["list"]) == 0


def test_packets_are_not_run_verdicts(tmp_path):
    assert TOOL.main(["packets", "--out", str(tmp_path)]) == 0
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert all(c["status"] == "NOT_RUN" for c in manifest["cases"])
    assert len(manifest["cases"]) >= 20
    first = manifest["cases"][0]
    d = Path(first["packet"]).parent
    verdict = json.loads((d / "verdict.template.json").read_text(encoding="utf-8"))
    assert verdict["status"] == "NOT_RUN"
    assert all(v["verdict"] == "UNVERIFIED" for v in verdict["requirements"])
    assert verdict["session"]["independent"] is False


def test_independence_rules_present(tmp_path):
    TOOL.main(["packets", "--out", str(tmp_path), "--category", "whole_work_creation"])
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["cases"]) == 6
    contract = json.loads((Path(manifest["cases"][0]["packet"]).parent / "contract.json")
                          .read_text(encoding="utf-8"))
    assert any("Do NOT read any self-review" in r for r in contract["independence_rules"])
