"""drama-director-plan/v1: validator, context compiler, migration - Task 3 tests
and the six drama eval scenarios (spec section 5.10 checklist + section 8.1)."""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests.drama_support import (  # noqa: E402
    contract_hash, sample_plan, sample_v3_plan, write_contract, write_plan,
)


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"_t3_{name}", REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"_t3_{name}"] = mod
    spec.loader.exec_module(mod)
    return mod


VDP = _load("validate_drama_director_plan")
BJC = _load("build_drama_job_context")
MIG = _load("migrate_legacy_plans")
CONS = _load("check_drama_consistency")


def run_check(root: Path, plan_path: Path, *extra: str) -> dict:
    code, out, _ = _run(VDP, "check", str(plan_path), "--root", str(root), "--json", *extra)
    return {"code": code, "report": json.loads(out)}


def _run(mod, *argv: str):
    import contextlib
    import io
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = mod.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def codes(report: dict, prefix: str) -> list[dict]:
    return [e for e in report.get("errors", []) if e["code"].startswith(prefix)]


def warns(report: dict, prefix: str) -> list[dict]:
    return [w for w in report.get("warnings", []) if w["code"].startswith(prefix)]


def notes(report: dict, prefix: str) -> list[dict]:
    return [n for n in report.get("notes", []) if n["code"].startswith(prefix)]


@pytest.fixture()
def project(tmp_path):
    write_contract(tmp_path)
    plan = sample_plan()
    path = write_plan(tmp_path, plan)
    return tmp_path, path, plan


# ---------------------------------------------------------------- happy paths

def test_valid_plan_passes(project):
    root, path, plan = project
    result = run_check(root, path)
    assert result["code"] == 0, result["report"]["errors"]


def test_schema_conformance(project):
    jsonschema = pytest.importorskip("jsonschema")
    root, path, plan = project
    schema = json.loads((REPO / "schemas" / "drama-director-plan-v1.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(plan, schema)


# ---------------------------------------------------------------- 6 evals

def test_eval_1_locked_and_silent_scene_passes_without_movement(project):
    """Eval: fixed camera + silent close-up must pass with zero camera warnings."""
    root, path, plan = project
    result = run_check(root, path)
    assert result["code"] == 0
    assert not warns(result["report"], "W_CAMERA"), \
        "fixed/silent design must not be penalised"


def test_eval_2_camera_early_start_rejected_anticipatory_allowed(project):
    """Eval: camera moving before trigger is rejected unless anticipatory with reason."""
    root, path, _ = project
    plan = sample_plan()
    cam = plan["scenes"][0]["jobs"][0]["timeline"]["camera_events"][0]
    cam["mode"] = "moving"
    cam["start"] = 0.5
    cam["end"] = 7.0
    cam["trigger_ref"] = "ACT-01"
    cam["trigger_time"] = 2.0
    cam.update({"start_position": "桌外侧双人中景", "path": "沿桌边侧移接近CHAR-A",
                "end_position": "CHAR-A斜侧近景", "motivation": "注意力转到反应",
                "final_composition": "CHAR-A面部为主"})
    path2 = write_plan(root, plan)
    result = run_check(root, path2)
    assert codes(result["report"], "E_TIME_CAMERA_BEFORE_TRIGGER")
    # anticipatory variant without a reason: still legal (no error) but flagged
    cam["trigger_relation"] = "anticipatory"
    path3 = write_plan(root, plan)
    result = run_check(root, path3)
    assert result["code"] == 0
    assert warns(result["report"], "W_CAMERA_ANTICIPATORY")
    # with an explicit audience purpose it is fully accepted, no warning
    cam["anticipation_reason"] = "让观众预感到运动即将发生"
    path4 = write_plan(root, plan)
    result = run_check(root, path4)
    assert result["code"] == 0
    assert not warns(result["report"], "W_CAMERA_ANTICIPATORY")


def test_eval_3_overlap_dialogue_and_performance_legal(project):
    """Eval: performance/dialogue/reaction tracks overlap freely (no capacity sums)."""
    root, path, _ = project
    result = run_check(root, path)  # sample plan: PERF 1.4-4.0 overlaps DIA 2.0-4.8
    assert result["code"] == 0
    assert not codes(result["report"], "E_TIME")


def test_eval_4_event_beyond_job_duration_rejected(project):
    """Eval: any event ending past the job duration is a hard error."""
    root, path, _ = project
    plan = sample_plan()
    plan["scenes"][0]["jobs"][0]["timeline"]["composition_events"][0]["end"] = 15.0
    path2 = write_plan(root, plan)
    result = run_check(root, path2)
    assert codes(result["report"], "E_TIME_BEYOND_JOB")


def test_eval_5_handoff_chain_enforced(project):
    """Eval: consecutive jobs must hand off; semantic drift is reviewer-flagged."""
    root, path, _ = project
    plan = sample_plan()
    plan["scenes"][0]["jobs"][1]["handoff_in"] = {}
    path2 = write_plan(root, plan)
    result = run_check(root, path2)
    assert codes(result["report"], "E_HANDOFF_MISSING")
    plan = sample_plan()
    plan["scenes"][0]["jobs"][1]["handoff_in"]["characters"] = \
        [{"character_id": "CHAR-A", "position": "门边"}]  # drift vs handoff_out
    path3 = write_plan(root, plan)
    result = run_check(root, path3)
    assert result["code"] == 0
    assert notes(result["report"], "N_HANDOFF_DIFF")


def test_eval_6_approval_requires_review_and_fresh_contract(project):
    """Eval: approved without reviews or with a stale contract hash cannot pass."""
    root, path, _ = project
    plan = sample_plan(status="approved")
    path2 = write_plan(root, plan)
    result = run_check(root, path2)
    assert codes(result["report"], "E_APPROVAL_NO_REVIEW")
    plan["review_refs"] = ["REV-001"]
    plan["input_hashes"] = {"contract": contract_hash(root)}
    path3 = write_plan(root, plan)
    result = run_check(root, path3)
    assert result["code"] == 0
    # stale contract (user changed it after approval) blocks
    write_contract(root, constraints=[])
    result = run_check(root, path3)
    assert codes(result["report"], "E_AUTH_STALE_CONTRACT")


# ---------------------------------------------------------------- other checks

def test_duplicate_ids_rejected(project):
    root, path, _ = project
    plan = sample_plan()
    plan["scenes"][0]["jobs"][1]["job_id"] = "S01"
    path2 = write_plan(root, plan)
    result = run_check(root, path2)
    assert codes(result["report"], "E_ID_DUPLICATE")


def test_dialogue_text_conflict_rejected(project):
    root, path, _ = project
    plan = sample_plan()
    plan["scenes"][0]["jobs"][0]["timeline"]["dialogue_events"][0]["text"] = "另一句台词"
    path2 = write_plan(root, plan)
    result = run_check(root, path2)
    assert codes(result["report"], "E_AUTH_LINE_TEXT_CONFLICT")


def test_short_dialogue_window_is_a_note_free_pass(project):
    """GQ1: chars-per-second is not a quality verdict. A dense line passes the contract."""
    root, path, _ = project
    plan = sample_plan()
    plan["scenes"][0]["jobs"][0]["timeline"]["dialogue_events"][0]["end"] = 3.0  # 8 chars in 1s
    path2 = write_plan(root, plan)
    result = run_check(root, path2)
    assert result["code"] == 0
    assert not warns(result["report"], "W_DIALOGUE")


def test_locked_camera_with_path_warns(project):
    root, path, _ = project
    plan = sample_plan()
    plan["scenes"][0]["jobs"][0]["timeline"]["camera_events"][0]["path"] = "不该有路径"
    path2 = write_plan(root, plan)
    result = run_check(root, path2)
    assert warns(result["report"], "W_CAMERA_LOCKED_PATH")


def test_job_citing_foreign_scene_shot_rejected(project):
    root, path, _ = project
    plan = sample_plan()
    plan["scenes"][0]["jobs"][0]["shot_id"] = "SC99-SH01"
    path2 = write_plan(root, plan)
    result = run_check(root, path2)
    assert codes(result["report"], "E_REF_UNRESOLVED")


# ---------------------------------------------------------------- context compiler

def test_job_context_compiles_minimal_sufficient(project):
    root, path, _ = project
    out = root / "task" / "generation" / "contexts" / "S01.json"
    code, out_text, _ = _run(BJC, str(path), "--no-capability-gate", "--job", "S01", "--out", str(out))
    assert code == 0
    ctx = json.loads(out.read_text(encoding="utf-8"))
    assert ctx["job_id"] == "S01" and ctx["scene_id"] == "SC01"
    assert ctx["user_contract"]["hard_constraints"][0]["id"] == "HC-01"
    assert "允许导演自主设计分镜和表演" in ctx["user_contract"]["creative_freedom"]
    assert {e["event_id"] for e in ctx["timeline"]["actor_events"]} == {"ACT-01"}
    assert ctx["dialogue_lines"][0]["text"] == "你从哪里拿到的？"
    assert ctx["handoff_out"]["camera"]["movement"] == "已停止"
    assert ctx["acceptance"] and ctx["input_hashes"]["plan"]
    assert set(ctx["characters_in_frame"]) >= {"CHAR-A", "CHAR-B"}


def test_job_context_unknown_job_fails(project):
    root, path, _ = project
    code, _, err = _run(BJC, str(path), "--no-capability-gate", "--job", "NOPE")
    assert code == 1 and "not found" in err


# ---------------------------------------------------------------- migration

def test_migrate_v3_dry_run_writes_nothing(tmp_path):
    src = tmp_path / "legacy.json"
    src.write_text(json.dumps(sample_v3_plan(), ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "task" / "drama" / "drama-plan.json"
    code, out_text, _ = _run(MIG, "migrate", str(src), "--out", str(out), "--dry-run")
    assert code == 0
    report = json.loads(out_text)
    assert report["counts"]["dropped"] == 0
    assert not out.exists(), "dry-run must not write"


def test_migrate_v3_full(tmp_path):
    src = tmp_path / "legacy.json"
    src.write_text(json.dumps(sample_v3_plan(), ensure_ascii=False), encoding="utf-8")
    before = src.read_bytes()
    out = tmp_path / "task" / "drama" / "drama-plan.json"
    report_path = tmp_path / "migration-report.json"
    code, out_text, _ = _run(MIG, "migrate", str(src), "--out", str(out), "--report", str(report_path))
    assert code == 0
    assert src.read_bytes() == before, "input must stay untouched"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["counts"]["dropped"] == 0
    plan = json.loads(out.read_text(encoding="utf-8"))
    assert plan["schema_version"] == "drama-director-plan/v1"
    assert plan["status"] == "needs_review", "legacy approve is never carried over"
    assert plan["scenes"][0]["scene_id"] == "SC01"
    assert plan["scenes"][0]["jobs"][0]["job_id"] == "S01"
    assert plan["scenes"][0]["shots"][0]["shot_id"] == "SC01-SH01"
    assert plan["dialogue_lines"][0]["text"] == "你从哪里拿到的？"
    assert plan["legacy_decisions"], "knowledge_decisions kept as history"
    assert plan["legacy_unmapped"]["source_version"] == "director-plan/v3"
    # timeline mapped directly, no capacity sums
    tl = plan["scenes"][0]["jobs"][0]["timeline"]
    assert tl["actor_events"][0]["event_id"] == "ACT-01"
    assert tl["dialogue_events"][0]["line_id"] == plan["dialogue_lines"][0]["line_id"]


def test_consistency_report_marks_context_stale_after_plan_edit(project, tmp_path):
    root, path, plan = project
    ctx_dir = root / "task" / "drama" / "contexts"
    # draft plan + bypass: the context compiles but is flagged, not FRESH
    code, _, err = _run(BJC, str(path), "--no-capability-gate", "--job", "S01", "--out", str(ctx_dir / "S01.json"))
    assert code == 0, err
    args = ("--root", str(root), "--plan", "task/drama/drama-plan.json",
            "--context-dir", "task/drama/contexts", "--json")
    code, out, err = _run(CONS, *args)
    assert code == 1, err
    assert json.loads(out)["counts"]["CAPABILITY_BYPASSED"] == 1

    plan["plan_version"] = 2
    path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    code, out, err = _run(CONS, *args)
    assert code == 1
    assert json.loads(out)["counts"]["STALE"] == 1


def test_migrate_refuses_overwrite_and_self_target(tmp_path):
    src = tmp_path / "legacy.json"
    src.write_text(json.dumps(sample_v3_plan(), ensure_ascii=False), encoding="utf-8")
    code, _, err = _run(MIG, "migrate", str(src), "--out", str(src))
    assert code == 2 and "differ" in err
    out = tmp_path / "plan.json"
    out.write_text("{}", encoding="utf-8")
    code, _, err = _run(MIG, "migrate", str(src), "--out", str(out))
    assert code == 1 and "overwrite" in err


def test_dialogue_event_speaker_must_match_the_authority_line(project):
    root, path, plan = project
    plan["scenes"][0]["jobs"][0]["timeline"]["dialogue_events"][0]["character_id"] = "CHAR-B"
    path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    result = run_check(root, path)
    assert codes(result["report"], "E_DIALOGUE_SPEAKER_MISMATCH"), result["report"]


def test_scene_time_range_overlap_is_an_error(project):
    root, path, plan = project
    plan["scenes"][0]["jobs"][1]["scene_time_range"] = [8.0, 14.0]
    path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    result = run_check(root, path)
    assert codes(result["report"], "E_TIMEBASE_OVERLAP"), result["report"]


def test_context_selects_beats_on_the_scene_clock(project):
    root, path, plan = project
    code, out, err = _run(BJC, str(path), "--no-capability-gate", "--job", "S02")
    assert code == 0, err
    ctx = json.loads(out)
    assert ctx["job_scene_time_range"] == {"start": 12.4, "end": 18.4, "source": "declared"}
    assert ctx["beats"] == [], "SC01-BEAT-01 ends at 3.8s; a late job must not inherit it"
    code, out, err = _run(BJC, str(path), "--no-capability-gate", "--job", "S01")
    ctx = json.loads(out)
    assert [b["beat_id"] for b in ctx["beats"]] == ["SC01-BEAT-01"]


def test_context_marks_legacy_timebase_and_still_skips_early_beats(project):
    root, path, plan = project
    for job in plan["scenes"][0]["jobs"]:
        job.pop("scene_time_range", None)
        job.pop("beat_refs", None)
    path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    code, out, err = _run(BJC, str(path), "--no-capability-gate", "--job", "S02")
    assert code == 0, err
    ctx = json.loads(out)
    assert ctx["job_scene_time_range"] == {"start": 12.4, "end": 18.4, "source": "legacy_derived"}
    assert ctx["beats"] == []
    result = run_check(root, path)
    assert notes(result["report"], "N_LEGACY_TIMEBASE")
