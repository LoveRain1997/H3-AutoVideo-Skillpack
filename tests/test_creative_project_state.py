"""Creative OS Core - project index + initializer tests (Task 1)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests.creative_os_support import (  # noqa: E402
    codes, init_creative_project as INIT, run_tool, sample_project_index,
    scaffold_project, validate_project_state,
)

VPS = validate_project_state


def check_index(root: Path, index: dict, *extra: str) -> dict:
    path = root / "task" / "creative_project.json"
    path.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    code, out, _ = run_tool(VPS, "check", str(path), "--json")
    return {"code": code, "report": json.loads(out)}


def test_initialized_skeleton_passes(tmp_path):
    task = scaffold_project(tmp_path)
    code, out, _ = run_tool(VPS, "check", str(task / "creative_project.json"), "--json")
    report = json.loads(out)
    assert code == 0, report["errors"]
    assert report["status"] == "PASS"


def test_init_tool_dry_run_then_create(tmp_path):
    root = tmp_path / "proj"
    code, out, _ = run_tool(
        INIT,
        "--root", str(root), "--domain", "drama",
        "--supporting-domains", "asset,audio", "--title", "Episode 01", "--dry-run")
    assert code == 0 and "DRY-RUN" in out
    assert not (root / "task").exists(), "dry-run must not create anything"

    code, out, _ = run_tool(
        INIT,
        "--root", str(root), "--domain", "drama",
        "--supporting-domains", "asset,audio", "--title", "Episode 01")
    assert code == 0 and "PRJ-" in out
    assert (root / "task" / "creative_project.json").is_file()

    # The generated skeleton must validate clean out of the box.
    code, out, _ = run_tool(VPS, "check", str(root / "task" / "creative_project.json"), "--json")
    report = json.loads(out)
    assert code == 0, report["errors"]


def test_init_refuses_existing_project(tmp_path):
    root = tmp_path / "proj"
    argv = ["--root", str(root), "--domain", "drama", "--title", "X"]
    run_tool(INIT, *argv)
    code, _, err = run_tool(
        INIT, *argv)
    assert code == 1 and "refusing" in err


def test_primary_domain_in_supporting_rejected(tmp_path):
    scaffold_project(tmp_path, with_samples=False)
    index = sample_project_index(supporting_domains=["drama", "asset"])
    result = check_index(tmp_path, index)
    assert codes(result["report"], "E_SCHEMA_DOMAIN"), result["report"]


def test_duplicate_supporting_domains_rejected(tmp_path):
    scaffold_project(tmp_path, with_samples=False)
    index = sample_project_index(supporting_domains=["asset", "asset"])
    result = check_index(tmp_path, index)
    assert codes(result["report"], "E_SCHEMA_DOMAIN")


def test_unknown_status_rejected(tmp_path):
    scaffold_project(tmp_path, with_samples=False)
    index = sample_project_index(status="done_deal")
    result = check_index(tmp_path, index)
    assert codes(result["report"], "E_SCHEMA_ENUM")


def test_missing_registered_path_rejected(tmp_path):
    task = scaffold_project(tmp_path, with_samples=False)
    (task / "common" / "canon.json").unlink()
    code, out, _ = run_tool(VPS, "check", str(task / "creative_project.json"), "--json")
    report = json.loads(out)
    assert code == 1
    assert codes(report, "E_REF_MISSING_FILE")


def test_absolute_registered_path_rejected(tmp_path):
    task = scaffold_project(tmp_path, with_samples=False)
    index = sample_project_index()
    index["authorities"]["canon"] = str(tmp_path / "abs" / "canon.json")
    result = check_index(tmp_path, index)
    assert codes(result["report"], "E_SCHEMA_PATH")


def test_updated_before_created_rejected(tmp_path):
    scaffold_project(tmp_path, with_samples=False)
    index = sample_project_index(created_at="2026-12-07T12:00:00+08:00",
                                 updated_at="2026-12-07T10:00:00+08:00")
    result = check_index(tmp_path, index)
    assert codes(result["report"], "E_TIME_ORDER")


def test_bad_timestamp_format_rejected(tmp_path):
    scaffold_project(tmp_path, with_samples=False)
    index = sample_project_index(updated_at="2026/12/07 10:00")
    result = check_index(tmp_path, index)
    assert codes(result["report"], "E_TIME_FORMAT")


def test_domain_plan_registered_without_canon_warns(tmp_path):
    task = scaffold_project(tmp_path, with_samples=False)
    index = sample_project_index(domain_plans={"drama": "task/drama/drama-plan.json"})
    index["authorities"]["canon"] = None
    (task / "drama").mkdir()
    (task / "drama" / "drama-plan.json").write_text("{}", encoding="utf-8")
    result = check_index(tmp_path, index)
    assert result["code"] == 0
    assert any(n["code"] == "N_PLAN_WITHOUT_CANON" for n in result["report"]["notes"])


def test_story_master_canon_must_match_registered_authority(tmp_path):
    """story-master 与 creative_project 都登记账本时，必须指同一份文件。"""
    task = scaffold_project(tmp_path, with_samples=False)
    (task / "galgame").mkdir()
    (task / "galgame" / "ledger.json").write_text(
        json.dumps({"schema_version": "canon/v1", "entries": []}), encoding="utf-8")
    (task / "galgame" / "story-master.json").write_text(json.dumps({
        "schema_version": "galgame-story-master/v1",
        "source": {"title": "原文", "canon_ledger": "task/galgame/ledger.json",
                   "adaptation_policy": "strict"},
    }, ensure_ascii=False), encoding="utf-8")
    result = check_index(tmp_path, sample_project_index())
    assert codes(result["report"], "E_CANON_AUTHORITY_DIVERGES"), result["report"]

    # 指同一份文件就放行
    index = sample_project_index()
    index["authorities"]["canon"] = "task/galgame/ledger.json"
    assert check_index(tmp_path, index)["code"] == 0


def test_text_report_and_exit_codes(tmp_path):
    task = scaffold_project(tmp_path, with_samples=False)
    code, out, _ = run_tool(VPS, "check", str(task / "creative_project.json"))
    assert code == 0 and out.startswith("OK")
    (task / "common" / "canon.json").unlink()
    code, out, _ = run_tool(VPS, "check", str(task / "creative_project.json"))
    assert code == 1 and "ERROR" in out
