# -*- coding: utf-8 -*-
"""证据链治理：证据必须指向真实产物，覆盖范围必须如实记录。

两个真实缺口在这里被固定住：
  1. 只给矩阵算指纹 → 矩阵引用的视频/图片改了、删了，证据仍然是「有效 PASS」；
  2. Dance 只跑 14/19 段时，既不能被当成全集通过，也不能被判成执行失败。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
H3AV = REPO / "scripts" / "h3av.py"

FULL = ["dance:full_mv", "drama:single", "drama:series", "motion_transfer:full",
        "galgame:full", "image_only:image", "design_only:design"]


def h3av(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-X", "utf8", str(H3AV), *args],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", cwd=str(REPO))


def make_project(root: Path, *, engine: str = "tela") -> Path:
    p = root / "proj"
    (p / "task").mkdir(parents=True)
    (p / "project.json").write_text(json.dumps({
        "name": "scope_case", "engine": engine, "mode": "drama",
        "video_workflow": "wf.api.json",
    }, ensure_ascii=False), encoding="utf-8")
    (p / "wf.api.json").write_text(json.dumps({
        "1": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"prompt": "x", "seed": 1}},
    }), encoding="utf-8")
    (p / "engine-policy.json").write_text(json.dumps({
        "schema": "engine-policy/v1", "stage": "parallel", "default_engine": "tela",
        "history": [],
    }, ensure_ascii=False), encoding="utf-8")
    return p


def matrix(root: Path, cases: list[dict], name: str = "matrix.json") -> Path:
    f = root / name
    f.write_text(json.dumps({"schema": "matrix-result/v1", "cases": cases},
                            ensure_ascii=False), encoding="utf-8")
    return f


def full_cases(**dance_extra) -> list[dict]:
    cases = []
    for n in FULL:
        case = {"name": n, "ok": True, "run": True}
        if n == "dance:full_mv":
            case.update(dance_extra)
        if n in ("image_only:image", "design_only:design"):
            case.setdefault("execution_kind", "contract_only")
        cases.append(case)
    return cases


def collect(p: Path, m: Path) -> subprocess.CompletedProcess:
    return h3av("engines", "retire", "evidence", "--project", str(p),
                "--kind", "business_regression", "--matrix", str(m))


def evidence(p: Path) -> dict:
    return json.loads((p / "task" / "engine-retirement" /
                       "evidence-business_regression.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 部分覆盖
def test_partial_scope_without_acceptance_is_not_a_pass(tmp_path):
    p = make_project(tmp_path)
    m = matrix(tmp_path, full_cases(scope={"segments_done": 14, "segments_total": 19,
                                           "executed": "S01–S14"}))
    assert collect(p, m).returncode == 1
    doc = evidence(p)
    assert doc["passed"] is False
    assert "dance:full_mv" in doc["detail"]["unverified"]
    assert "acceptance" in doc["detail"]["reasons"]["dance:full_mv"]


def test_partial_scope_with_acceptance_passes_and_stays_partial(tmp_path):
    p = make_project(tmp_path)
    m = matrix(tmp_path, full_cases(
        scope={"segments_done": 14, "segments_total": 19, "executed": "S01–S14",
               "acceptance": {"accepted": True, "by": "user",
                              "at": "2026-12-11T18:00:00+08:00",
                              "note": "本轮只验 14 段"}}))
    assert collect(p, m).returncode == 0
    doc = evidence(p)
    sc = doc["detail"]["scopes"]["dance:full_mv"]
    assert sc["partial"] is True
    assert (sc["segments_done"], sc["segments_total"]) == (14, 19)
    assert sc["accepted_by"] == "user"
    # 覆盖点仍然是业务路线名，不是 "19/19"：不把部分覆盖冒充全集
    assert "dance:full_mv" in doc["coverage"]
    assert not any("/" in c for c in doc["coverage"])

    r = h3av("engines", "retire", "check", "--project", str(p), "--json", "--no-write")
    res = json.loads(r.stdout)
    assert any(n["code"] == "N_PARTIAL_SCOPE" for n in res["notes"]), res["notes"]


def test_full_scope_is_not_flagged_partial(tmp_path):
    p = make_project(tmp_path)
    m = matrix(tmp_path, full_cases(scope={"segments_done": 19, "segments_total": 19,
                                           "acceptance": {"accepted": True, "by": "user"}}))
    assert collect(p, m).returncode == 0
    sc = evidence(p)["detail"]["scopes"]["dance:full_mv"]
    assert sc["partial"] is False


def test_execution_kind_is_recorded(tmp_path):
    p = make_project(tmp_path)
    m = matrix(tmp_path, full_cases(execution_kind="engine_run"))
    assert collect(p, m).returncode == 0
    scopes = evidence(p)["detail"]["scopes"]
    assert scopes["design_only:design"]["execution_kind"] == "contract_only"
    assert scopes["dance:full_mv"]["execution_kind"] == "engine_run"


# ---------------------------------------------------------------- 真实产物
def test_declared_artifact_missing_is_unverified(tmp_path):
    p = make_project(tmp_path)
    m = matrix(tmp_path, full_cases(artifacts=["output/merged.mp4"]))
    assert collect(p, m).returncode == 1
    doc = evidence(p)
    assert "dance:full_mv" in doc["detail"]["unverified"]
    assert "产物缺失" in doc["detail"]["reasons"]["dance:full_mv"]


def test_artifact_is_hashed_into_evidence(tmp_path):
    p = make_project(tmp_path)
    (p / "output").mkdir()
    (p / "output" / "merged.mp4").write_bytes(b"fake-mp4")
    m = matrix(tmp_path, full_cases(artifacts=["output/merged.mp4"]))
    assert collect(p, m).returncode == 0
    doc = evidence(p)
    rows = {r["path"]: r for r in doc["inputs"]}
    assert "output/merged.mp4" in rows and rows["output/merged.mp4"]["sha256"]


def test_changed_artifact_makes_evidence_stale(tmp_path):
    p = make_project(tmp_path)
    (p / "output").mkdir()
    (p / "output" / "merged.mp4").write_bytes(b"fake-mp4")
    m = matrix(tmp_path, full_cases(artifacts=["output/merged.mp4"]))
    assert collect(p, m).returncode == 0
    (p / "output" / "merged.mp4").write_bytes(b"different-bytes")
    r = h3av("engines", "retire", "check", "--project", str(p), "--json", "--no-write")
    doc = json.loads(r.stdout)
    stale = [c for c in doc["checks"] if c.get("code") == "E_RETIRE_EVIDENCE_STALE"]
    assert stale, doc["checks"]


# ---------------------------------------------------------------- 旧工程依赖
def test_legacy_import_binds_whole_source_tree(tmp_path):
    p = make_project(tmp_path)
    assert h3av("engines", "retire", "evidence", "--project", str(p),
                "--kind", "legacy_import", "--source", str(p)).returncode == 0
    doc = json.loads((p / "task" / "engine-retirement" /
                      "evidence-legacy_import.json").read_text(encoding="utf-8"))
    rows = doc["inputs"]
    assert any(r.get("tree_sha256") for r in rows), rows
    assert doc["detail"]["source_tree"]["files"] >= 2

    (p / "wf.api.json").write_text(json.dumps({
        "1": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"prompt": "changed", "seed": 1}},
    }), encoding="utf-8")
    r = h3av("engines", "retire", "check", "--project", str(p), "--json", "--no-write")
    doc2 = json.loads(r.stdout)
    assert any(c.get("code") == "E_RETIRE_EVIDENCE_STALE" for c in doc2["checks"]), doc2["checks"]
