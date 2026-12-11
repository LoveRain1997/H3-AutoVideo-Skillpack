# -*- coding: utf-8 -*-
"""引擎退役门禁回归：证明「缺证据不能退役」这条性质在任何路径上都不漏。

这些用例全部不启动模型、不联网：业务证据读离线矩阵结果，旧工程在副本上派生，
备份还原只做 zip 与磁盘校验。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
H3AV = REPO / "scripts" / "h3av.py"

# 设计文档 P3 的四条业务线：舞蹈 / 短剧 / 动作迁移 / Galgame。
# 不是「路线 × 交付形态」的七项清单——那会把文档没要求的形态也算成退役前置。
FULL = ["dance:full_mv", "drama:single", "drama:series", "motion_transfer:full",
        "galgame:full", "image_only:image", "design_only:design"]


def h3av(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-X", "utf8", str(H3AV), *args],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", cwd=str(REPO))


def evidence_doc(project: Path, kind: str) -> dict:
    return json.loads((project / "task" / "engine-retirement" / f"evidence-{kind}.json")
                      .read_text(encoding="utf-8"))


def make_project(root: Path, *, engine: str = "comfyui", default: str = "comfyui") -> Path:
    p = root / "proj"
    p.mkdir(parents=True)
    (p / "project.json").write_text(json.dumps({
        "name": "retire_case", "engine": engine, "mode": "drama",
        "video_workflow": "wf.api.json",
    }, ensure_ascii=False), encoding="utf-8")
    (p / "wf.api.json").write_text(json.dumps({
        "1": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"prompt": "x", "seed": 1}},
    }), encoding="utf-8")
    (p / "engine-policy.json").write_text(json.dumps({
        "schema": "engine-policy/v1", "stage": "parallel",
        "default_engine": default, "history": [],
    }, ensure_ascii=False), encoding="utf-8")
    return p


def make_matrix(root: Path, names: list[str], ok: bool = True) -> Path:
    f = root / "matrix.json"
    f.write_text(json.dumps({"schema": "matrix-result/v1",
                             "cases": [{"name": n, "ok": ok} for n in names]},
                            ensure_ascii=False), encoding="utf-8")
    return f


def collect_all(project: Path, matrix: Path) -> None:
    assert h3av("engines", "retire", "evidence", "--project", str(project),
                "--kind", "business_regression", "--matrix", str(matrix)).returncode == 0
    assert h3av("engines", "retire", "evidence", "--project", str(project),
                "--kind", "legacy_import", "--source", str(project)).returncode == 0
    assert h3av("engines", "retire", "evidence", "--project", str(project),
                "--kind", "backup_restore").returncode == 0


# ---------------------------------------------------------------- 缺证据
def test_no_evidence_is_not_run_never_pass(tmp_path):
    p = make_project(tmp_path)
    r = h3av("engines", "retire", "check", "--project", str(p), "--json")
    assert r.returncode == 3, r.stdout + r.stderr
    doc = json.loads(r.stdout)
    assert doc["state"] == "RETIRE_NOT_RUN"
    assert doc["next_action"] == "RESOLVE_DEPENDENCIES"
    assert set(doc["missing_evidence"]) == {"business_regression", "legacy_import", "backup_restore"}
    assert all(c["status"] == "NOT_RUN" for c in doc["checks"])


def test_not_run_blocks_stage_advance(tmp_path):
    p = make_project(tmp_path)
    r = h3av("engines", "retire", "stage", "--project", str(p), "--to", "converge", "--confirmed")
    assert r.returncode == 3
    assert json.loads((p / "engine-policy.json").read_text(encoding="utf-8"))["stage"] == "parallel"


# ---------------------------------------------------------------- 业务覆盖
def test_partial_coverage_is_blocked(tmp_path):
    p = make_project(tmp_path)
    m = make_matrix(tmp_path, ["dance:full_mv", "drama:single"])
    assert h3av("engines", "retire", "evidence", "--project", str(p),
                "--kind", "business_regression", "--matrix", str(m)).returncode == 1
    doc = evidence_doc(p, "business_regression")
    assert doc["passed"] is False
    assert "motion_transfer:full" in doc["detail"]["missing"]
    assert "galgame:full" in doc["detail"]["missing"]


def test_failed_case_is_blocked_even_if_named(tmp_path):
    p = make_project(tmp_path)
    m = make_matrix(tmp_path, FULL, ok=False)
    assert h3av("engines", "retire", "evidence", "--project", str(p),
                "--kind", "business_regression", "--matrix", str(m)).returncode == 1
    doc = evidence_doc(p, "business_regression")
    assert doc["passed"] is False
    assert doc["detail"]["failed"]


def test_full_coverage_passes(tmp_path):
    p = make_project(tmp_path)
    m = make_matrix(tmp_path, FULL)
    assert h3av("engines", "retire", "evidence", "--project", str(p),
                "--kind", "business_regression", "--matrix", str(m)).returncode == 0
    assert evidence_doc(p, "business_regression")["passed"] is True


def _raw_matrix(root: Path, cases: list[dict]) -> Path:
    f = root / "matrix_raw.json"
    f.write_text(json.dumps({"schema": "matrix-result/v1", "cases": cases},
                            ensure_ascii=False), encoding="utf-8")
    return f


def test_case_without_ok_is_not_a_pass(tmp_path):
    """只写用例名、不写结论的清单不能退役引擎。"""
    p = make_project(tmp_path)
    m = _raw_matrix(tmp_path, [{"name": n} for n in FULL])
    assert h3av("engines", "retire", "evidence", "--project", str(p),
                "--kind", "business_regression", "--matrix", str(m)).returncode == 1
    doc = evidence_doc(p, "business_regression")
    assert doc["passed"] is False
    assert doc["detail"]["unverified"]


def test_case_not_actually_run_is_not_a_pass(tmp_path):
    """槽位存在（run=false）不等于业务跑通。"""
    p = make_project(tmp_path)
    m = _raw_matrix(tmp_path, [{"name": n, "ok": True, "run": False} for n in FULL])
    assert h3av("engines", "retire", "evidence", "--project", str(p),
                "--kind", "business_regression", "--matrix", str(m)).returncode == 1
    doc = evidence_doc(p, "business_regression")
    assert doc["passed"] is False
    assert len(doc["detail"]["unverified"]) == len(FULL)


def test_case_explicitly_run_and_ok_passes(tmp_path):
    p = make_project(tmp_path)
    m = _raw_matrix(tmp_path, [{"name": n, "ok": True, "run": True} for n in FULL])
    assert h3av("engines", "retire", "evidence", "--project", str(p),
                "--kind", "business_regression", "--matrix", str(m)).returncode == 0
    assert evidence_doc(p, "business_regression")["passed"] is True


# ---------------------------------------------------------------- 过期
def test_source_change_makes_evidence_stale(tmp_path):
    p = make_project(tmp_path)
    collect_all(p, make_matrix(tmp_path, FULL))
    assert h3av("engines", "retire", "check", "--project", str(p)).returncode == 0

    (p / "project.json").write_text(json.dumps({
        "name": "retire_case", "engine": "comfyui", "mode": "drama",
        "video_workflow": "wf.api.json", "note": "changed",
    }, ensure_ascii=False), encoding="utf-8")

    r = h3av("engines", "retire", "check", "--project", str(p), "--json")
    assert r.returncode == 1
    doc = json.loads(r.stdout)
    stale = [c for c in doc["checks"] if c.get("code") == "E_RETIRE_EVIDENCE_STALE"]
    assert stale, doc["checks"]


# ---------------------------------------------------------------- 自指死锁
def test_backup_evidence_does_not_self_expire(tmp_path):
    """证据不能把门禁自己的元数据当输入，否则每写一次状态就自证过期。"""
    p = make_project(tmp_path)
    assert h3av("engines", "retire", "evidence", "--project", str(p),
                "--kind", "backup_restore").returncode == 0
    doc = evidence_doc(p, "backup_restore")
    paths = {row["path"] for row in doc["inputs"]}
    assert not any(str(x).startswith("task/engine-retirement/") for x in paths)
    assert "project.json" in paths

    assert h3av("engines", "retire", "check", "--project", str(p),
                "--to", "converge", "--no-write").returncode == 3
    again = evidence_doc(p, "backup_restore")
    assert again["inputs"] == doc["inputs"]


# ---------------------------------------------------------------- 阶段机
def test_full_evidence_reaches_pass_and_advances(tmp_path):
    p = make_project(tmp_path, default="tela")
    collect_all(p, make_matrix(tmp_path, FULL))
    r = h3av("engines", "retire", "check", "--project", str(p), "--to", "converge", "--json")
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(r.stdout)["state"] == "RETIRE_PASS"

    assert h3av("engines", "retire", "stage", "--project", str(p),
                "--to", "converge", "--confirmed").returncode == 0
    assert json.loads((p / "engine-policy.json").read_text(encoding="utf-8"))["stage"] == "converge"


def test_cannot_skip_converge(tmp_path):
    p = make_project(tmp_path, default="tela")
    collect_all(p, make_matrix(tmp_path, FULL))
    r = h3av("engines", "retire", "stage", "--project", str(p),
             "--to", "retired", "--confirmed")
    assert r.returncode == 2
    assert json.loads((p / "engine-policy.json").read_text(encoding="utf-8"))["stage"] == "parallel"


def test_cannot_retire_default_engine(tmp_path):
    p = make_project(tmp_path, default="comfyui")
    collect_all(p, make_matrix(tmp_path, FULL))
    assert h3av("engines", "retire", "stage", "--project", str(p),
                "--to", "converge", "--confirmed").returncode == 0
    r = h3av("engines", "retire", "stage", "--project", str(p),
             "--to", "retired", "--retire", "comfyui", "--confirmed")
    assert r.returncode == 2
    assert "默认引擎" in (r.stderr + r.stdout)
    assert json.loads((p / "engine-policy.json").read_text(encoding="utf-8"))["stage"] == "converge"


def test_rollback_needs_reason_and_restores_parallel(tmp_path):
    p = make_project(tmp_path, default="tela")
    collect_all(p, make_matrix(tmp_path, FULL))
    assert h3av("engines", "retire", "stage", "--project", str(p),
                "--to", "converge", "--confirmed").returncode == 0
    assert h3av("engines", "retire", "stage", "--project", str(p),
                "--to", "parallel", "--rollback").returncode == 2
    assert h3av("engines", "retire", "stage", "--project", str(p),
                "--to", "parallel", "--rollback", "--reason", "证据不足").returncode == 0
    doc = json.loads((p / "engine-policy.json").read_text(encoding="utf-8"))
    assert doc["stage"] == "parallel"
    assert doc["history"][-1]["by"] == "rollback"


# ---------------------------------------------------------------- 契约
def test_result_matches_schema(tmp_path):
    jsonschema = __import__("jsonschema")
    schema = json.loads((REPO / "core" / "schemas" /
                         "engine-retirement-result.schema.json").read_text(encoding="utf-8"))
    p = make_project(tmp_path)
    r = h3av("engines", "retire", "check", "--project", str(p), "--json")
    jsonschema.validate(json.loads(r.stdout), schema)


def test_policy_matches_schema_after_advance(tmp_path):
    jsonschema = __import__("jsonschema")
    schema = json.loads((REPO / "core" / "schemas" /
                         "engine-policy.schema.json").read_text(encoding="utf-8"))
    p = make_project(tmp_path, default="tela")
    collect_all(p, make_matrix(tmp_path, FULL))
    h3av("engines", "retire", "stage", "--project", str(p), "--to", "converge", "--confirmed")
    jsonschema.validate(json.loads((p / "engine-policy.json").read_text(encoding="utf-8")), schema)


def test_check_stage_retire_routes_to_gate(tmp_path):
    p = make_project(tmp_path)
    r = h3av("check", "--project", str(p), "--stage", "retire", "--json")
    assert r.returncode == 3
    assert json.loads(r.stdout)["schema_version"] == "engine-retirement-result/v1"


def test_missing_policy_defaults_to_tela(tmp_path):
    """没有 engine-policy.json 时，缺省执行引擎必须是 tela。

    缺省写 comfyui 会让「CF 退役」只在一个带策略文件的工程里成立：新工程与
    无策略工程仍被当成 CF 工程，退役等于没做。stage 仍是 parallel，不放行任何拦截。
    """
    p = make_project(tmp_path)
    (p / "engine-policy.json").unlink()
    r = h3av("engines", "retire", "status", "--project", str(p), "--json")
    doc = json.loads(r.stdout)
    assert doc["policy"]["default_engine"] == "tela"
    assert doc["policy"]["stage"] == "parallel"


# ---------------------------------------------------------------- 执行层强制
def _set_policy(p: Path, **kw) -> None:
    doc = {"schema": "engine-policy/v1", "stage": "parallel",
           "default_engine": "comfyui", "history": []}
    doc.update(kw)
    (p / "engine-policy.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def _issue_codes(r: subprocess.CompletedProcess) -> list[str]:
    try:
        return [i.get("code", "") for i in json.loads(r.stdout).get("issues", [])]
    except ValueError:
        return []


def test_converge_blocks_non_default_engine_at_build(tmp_path):
    p = make_project(tmp_path, engine="comfyui")
    _set_policy(p, stage="converge", default_engine="tela")
    r = h3av("build", "--project", str(p), "--json")
    assert r.returncode == 1
    assert "E_ENGINE_NOT_PRIMARY" in _issue_codes(r), r.stdout


def test_converge_allows_explicit_legacy_engine(tmp_path):
    p = make_project(tmp_path, engine="comfyui")
    _set_policy(p, stage="converge", default_engine="tela")
    r = h3av("build", "--project", str(p), "--json", "--allow-legacy-engine")
    # 守卫放行后才会走到合同层；此时应当报产物缺失，而不是引擎不允许
    assert "E_ENGINE_NOT_PRIMARY" not in _issue_codes(r), r.stdout


def test_retired_blocks_generation_without_bypass(tmp_path):
    p = make_project(tmp_path, engine="comfyui")
    _set_policy(p, stage="retired", default_engine="tela", retired_engines=["comfyui"])
    for extra in ([], ["--allow-legacy-engine"]):
        r = h3av("run", "--project", str(p), "--json", *extra)
        assert r.returncode == 1
        assert "E_ENGINE_RETIRED" in _issue_codes(r), (extra, r.stdout)


def test_default_engine_still_runs_when_retired(tmp_path):
    p = make_project(tmp_path, engine="tela")
    _set_policy(p, stage="retired", default_engine="tela", retired_engines=["comfyui"])
    r = h3av("run", "--project", str(p), "--json")
    assert "E_ENGINE_RETIRED" not in _issue_codes(r), r.stdout


def test_absent_policy_keeps_legacy_projects_working(tmp_path):
    p = make_project(tmp_path, engine="comfyui")
    (p / "engine-policy.json").unlink()
    r = h3av("build", "--project", str(p), "--json")
    assert not any(c.startswith("E_ENGINE_") for c in _issue_codes(r)), r.stdout


def test_parallel_policy_does_not_block(tmp_path):
    p = make_project(tmp_path, engine="comfyui")
    _set_policy(p, stage="parallel", default_engine="tela")
    r = h3av("run", "--project", str(p), "--json")
    assert not any(c.startswith("E_ENGINE_") for c in _issue_codes(r)), r.stdout


# ---------------------------------------------------------------- 双引擎
def test_dual_engine_reports_missing_view(tmp_path):
    p = make_project(tmp_path)
    r = h3av("engines", "retire", "status", "--project", str(p), "--json")
    assert r.returncode == 0
    m = subprocess.run([sys.executable, "-X", "utf8",
                        str(REPO / "tools" / "engine_smoke_matrix.py"),
                        "--project", str(p), "--engines", "tela,comfyui"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    doc = json.loads(m.stdout)
    assert doc["schema"] == "matrix-result/v1"
    cases = {c["engine"]: c for c in doc["cases"]}
    assert cases["tela"]["view_present"] is False
    assert cases["tela"]["ok"] is False
    assert cases["comfyui"]["run"] is False
    assert m.returncode == 1
