# -*- coding: utf-8 -*-
"""引擎策略的「损坏拒绝、缺失兼容」与全入口守卫回归。

背景（P6-A）：退役做成制度的前提是每条正式执行路径都过同一个守卫。
只测 `h3av run` 拒绝，证明不了 `project run`、后台任务、工程台、直接执行
run_all.py / task/build.py 不是后门；只测「没有策略文件时放行」，证明不了
「策略写坏了也放行」这个更危险的缺口不存在。

全部用例不启动模型、不联网：守卫在提交生成之前就返回。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
H3AV = REPO / "scripts" / "h3av.py"
sys.path.insert(0, str(REPO / "tools"))


def h3av(*args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, H3_SKILLPACK_ROOT=str(REPO))
    return subprocess.run([sys.executable, "-X", "utf8", str(H3AV), *args],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", cwd=str(REPO), env=env)


def make_project(root: Path, *, engine: str = "comfyui") -> Path:
    p = root / "proj"
    (p / "task").mkdir(parents=True)
    (p / "project.json").write_text(json.dumps({
        "name": "policy_case", "engine": engine, "mode": "drama",
        "video_workflow": "wf.api.json",
    }, ensure_ascii=False), encoding="utf-8")
    (p / "wf.api.json").write_text(json.dumps({
        "1": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"prompt": "x", "seed": 1}},
    }), encoding="utf-8")
    return p


def write_policy_raw(p: Path, text: str) -> None:
    (p / "engine-policy.json").write_text(text, encoding="utf-8")


def write_policy(p: Path, **kw) -> None:
    doc = {"schema": "engine-policy/v1", "stage": "parallel",
           "default_engine": "tela", "history": []}
    doc.update(kw)
    write_policy_raw(p, json.dumps(doc, ensure_ascii=False))


def _codes(r: subprocess.CompletedProcess) -> list[str]:
    try:
        return [i.get("code", "") for i in json.loads(r.stdout).get("issues", [])]
    except ValueError:
        return []


# ---------------------------------------------------------------- 损坏策略
BAD_POLICIES = {
    "not_json": "{ this is not json",
    "not_object": "[1, 2, 3]",
    "bad_stage": json.dumps({"schema": "engine-policy/v1", "stage": "retiring",
                             "default_engine": "tela"}),
    "bad_default": json.dumps({"schema": "engine-policy/v1", "stage": "parallel",
                               "default_engine": "sora"}),
    "retired_empty": json.dumps({"schema": "engine-policy/v1", "stage": "retired",
                                 "default_engine": "tela", "retired_engines": []}),
    "retired_default": json.dumps({"schema": "engine-policy/v1", "stage": "retired",
                                   "default_engine": "tela", "retired_engines": ["tela"]}),
    "retired_two": json.dumps({"schema": "engine-policy/v1", "stage": "retired",
                               "default_engine": "tela",
                               "retired_engines": ["comfyui", "tela"]}),
    "parallel_with_retired": json.dumps({"schema": "engine-policy/v1", "stage": "parallel",
                                         "default_engine": "tela",
                                         "retired_engines": ["comfyui"]}),
}


@pytest.mark.parametrize("label,text", sorted(BAD_POLICIES.items()))
def test_corrupt_policy_blocks_build(tmp_path, label, text):
    """策略存在但不可用 → 拒绝，绝不降级成 parallel 放行。"""
    p = make_project(tmp_path)
    write_policy_raw(p, text)
    r = h3av("build", "--project", str(p), "--json")
    assert r.returncode == 1, (label, r.stdout, r.stderr)
    assert "E_ENGINE_POLICY_INVALID" in _codes(r), (label, r.stdout)


@pytest.mark.parametrize("label,text", sorted(BAD_POLICIES.items()))
def test_corrupt_policy_blocks_run(tmp_path, label, text):
    p = make_project(tmp_path)
    write_policy_raw(p, text)
    r = h3av("run", "--project", str(p), "--json")
    assert r.returncode == 1, (label, r.stdout, r.stderr)
    assert "E_ENGINE_POLICY_INVALID" in _codes(r), (label, r.stdout)


def test_corrupt_policy_is_reported_by_status(tmp_path):
    p = make_project(tmp_path)
    write_policy_raw(p, "{ broken")
    doc = json.loads(h3av("engines", "retire", "status", "--project", str(p), "--json").stdout)
    assert doc["policy_valid"] is False
    assert doc["policy_errors"]


def test_corrupt_policy_blocks_check_and_advance(tmp_path):
    p = make_project(tmp_path)
    write_policy_raw(p, "{ broken")
    r = h3av("engines", "retire", "check", "--project", str(p), "--json")
    assert r.returncode == 1
    doc = json.loads(r.stdout)
    assert any(c["check_id"] == "engine_policy" and c["status"] == "FAIL" for c in doc["checks"])
    adv = h3av("engines", "retire", "stage", "--project", str(p),
               "--to", "converge", "--confirmed")
    assert adv.returncode == 2
    # 拒绝推进后策略文件原样保留，不写出一份「看起来合法」的新策略
    assert (p / "engine-policy.json").read_text(encoding="utf-8") == "{ broken"


def test_corrupt_policy_can_be_rebuilt_by_rollback(tmp_path):
    """修复通道：损坏时只允许 stage --to parallel --rollback --reason 重建。"""
    p = make_project(tmp_path)
    write_policy_raw(p, "{ broken")
    assert h3av("engines", "retire", "stage", "--project", str(p),
                "--to", "parallel", "--rollback").returncode == 2
    r = h3av("engines", "retire", "stage", "--project", str(p),
             "--to", "parallel", "--rollback", "--reason", "策略被手工改坏")
    assert r.returncode == 0, r.stdout + r.stderr
    doc = json.loads((p / "engine-policy.json").read_text(encoding="utf-8"))
    assert doc["stage"] == "parallel"
    assert doc["history"][-1]["by"] == "rollback-rebuild"


def test_absent_policy_is_still_compatible(tmp_path):
    """缺失兼容：历史工程没有策略文件时继续放行（不能被安全修复误伤）。"""
    p = make_project(tmp_path, engine="comfyui")
    r = h3av("build", "--project", str(p), "--json")
    assert "E_ENGINE_POLICY_INVALID" not in _codes(r), r.stdout
    assert "E_ENGINE_RETIRED" not in _codes(r), r.stdout


# ---------------------------------------------------------------- 全入口守卫
def _retire(p: Path) -> None:
    write_policy(p, stage="retired", default_engine="tela", retired_engines=["comfyui"])


def test_project_run_is_blocked(tmp_path):
    """`project run` 是对外正式入口，不能绕过守卫。"""
    p = make_project(tmp_path)
    _retire(p)
    marker = tmp_path / "ran.marker"
    (p / "task" / "build.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('x')\n", encoding="utf-8")
    (p / "run_all.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('x')\n", encoding="utf-8")
    r = subprocess.run([sys.executable, "-X", "utf8", str(REPO / "tools" / "project_cli.py"),
                        "project", "run", str(p)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, H3_SKILLPACK_ROOT=str(REPO)))
    assert r.returncode == 3, r.stdout + r.stderr
    assert "E_ENGINE_RETIRED" in (r.stdout + r.stderr)
    assert not marker.exists(), "守卫拦停后仍然执行了工程脚本"


def test_direct_run_all_is_blocked(tmp_path):
    """工程目录里的 run_all.py 可以直接执行：它自己必须认策略。"""
    p = make_project(tmp_path)
    _retire(p)
    shutil.copy(REPO / "runner" / "run_all.py", p / "run_all.py")
    r = subprocess.run([sys.executable, "-X", "utf8", str(p / "run_all.py"), "--check"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=str(p), env=dict(os.environ, H3_SKILLPACK_ROOT=str(REPO)))
    assert r.returncode != 0
    assert "E_ENGINE_RETIRED" in (r.stdout + r.stderr), r.stdout + r.stderr


def test_direct_build_template_is_blocked(tmp_path):
    """task/build.py 直接执行同样不能绕开退役。"""
    p = make_project(tmp_path)
    _retire(p)
    shutil.copy(REPO / "templates" / "build.py", p / "task" / "build.py")
    (p / "task" / "build-config.json").write_text(json.dumps({
        "schema": "build-config/v1", "mode": "drama", "engine": "comfyui",
    }), encoding="utf-8")
    r = subprocess.run([sys.executable, "-X", "utf8", str(p / "task" / "build.py")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=str(p), env=dict(os.environ, H3_SKILLPACK_ROOT=str(REPO)))
    assert r.returncode != 0
    assert "E_ENGINE_RETIRED" in (r.stdout + r.stderr), r.stdout + r.stderr


def test_task_start_is_blocked(tmp_path):
    """后台任务在入队前就拒绝，不留一条注定 BLOCKED 的任务。"""
    import task_control
    p = make_project(tmp_path)
    _retire(p)
    with pytest.raises(task_control.TaskError) as exc:
        task_control.start_task(p)
    assert "E_ENGINE_RETIRED" in str(exc.value)
    assert not (p / "runs").exists()


def test_ui_service_build_and_generate_are_blocked(tmp_path):
    """工程台不是后门。"""
    sys.path.insert(0, str(REPO / "apps" / "h3av_ui"))
    import importlib
    service = importlib.import_module("service")
    p = make_project(tmp_path)
    _retire(p)
    (p / "task" / "build.py").write_text("print('x')\n", encoding="utf-8")
    (p / "run_all.py").write_text("print('x')\n", encoding="utf-8")
    svc = service.H3avService()
    with pytest.raises(service.CliError) as exc:
        list(svc.build(str(p)))
    assert "E_ENGINE_RETIRED" in str(exc.value)
    with pytest.raises(service.CliError):
        list(svc.generate(str(p)))


def test_tela_is_allowed_under_retired(tmp_path):
    p = make_project(tmp_path, engine="tela")
    _retire(p)
    r = h3av("run", "--project", str(p), "--json")
    assert "E_ENGINE_POLICY_INVALID" not in _codes(r), r.stdout
    assert "E_ENGINE_RETIRED" not in _codes(r), r.stdout
