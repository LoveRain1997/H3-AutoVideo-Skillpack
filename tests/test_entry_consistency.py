# -*- coding: utf-8 -*-
"""P8-C：工程入口一致性。

这些用例只跑 CLI/服务层，不启动模型、不建真实业务工程。核心合同：
- 新建工程一定写入具体 engine（不留下“以后再说”的工程）；
- 显式引擎不被静默替换，显式 tela 不可用就失败；
- 登记（add）、备份还原（restore）不重新路由、不改已有 engine；
- 工程台只转发 CLI 参数，自己不做能力判断；
- launcher 只委派 CLI，不自己建工程。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO))

CLI = REPO / "tools" / "project_cli.py"


def _env(tmp_path: Path, *, probe_disabled: bool = True, path: str = "") -> dict:
    env = {
        "PATH": path,
        "H3AV_HOME": str(tmp_path / "home"),
        "H3AV_PROJECTS_HOME": str(tmp_path / "projects"),
        "H3_SKILLPACK_ROOT": str(REPO),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    }
    if probe_disabled:
        env["H3AV_DISABLE_TELA_PROBE"] = "1"
    return env


def _cli(args: list[str], env: dict, timeout: int = 120):
    return subprocess.run([sys.executable, "-X", "utf8", str(CLI), *args],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, timeout=timeout)


def _cfg(project: Path) -> dict:
    return json.loads((project / "task" / "build-config.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 新建工程
def test_create_writes_concrete_engine(tmp_path):
    p = tmp_path / "p"
    r = _cli(["project", "create", str(p), "--template", "dance"],
             _env(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    cfg = _cfg(p)
    assert cfg["engine"] in ("comfyui", "tela"), cfg
    assert cfg["engine_route"]["source"], cfg
    assert "引擎已按本机能力选为" in (p / "NEXT_STEPS.md").read_text(encoding="utf-8")


def test_create_explicit_comfyui_is_not_replaced(tmp_path):
    p = tmp_path / "p"
    # 不关探测：本机若 Tela 可用，auto 会选 tela；显式 comfyui 必须原样保留。
    r = _cli(["project", "create", str(p), "--template", "dance",
              "--engine", "comfyui"], _env(tmp_path, probe_disabled=False))
    assert r.returncode == 0, r.stdout + r.stderr
    cfg = _cfg(p)
    assert cfg["engine"] == "comfyui"
    assert cfg["engine_route"]["source"] == "explicit"


def test_create_explicit_tela_fails_when_unavailable_and_leaves_no_project(tmp_path):
    p = tmp_path / "p"
    # PATH 为空 → 找不到 tela / nvidia-smi，四门必失败；显式 tela 必须失败。
    r = _cli(["project", "create", str(p), "--template", "dance",
              "--engine", "tela"], _env(tmp_path, probe_disabled=False))
    assert r.returncode == 2, r.stdout + r.stderr
    assert not (p / "task" / "build-config.json").exists(), "失败不应留下半成品配置"


# ---------------------------------------------------------------- 登记 / 还原
def test_project_add_does_not_touch_engine_files(tmp_path):
    p = tmp_path / "p"
    (p / "task").mkdir(parents=True)
    (p / "project.json").write_text(json.dumps({
        "schema": "project/v1", "name": "old", "mode": "dance",
        "engine": "tela", "engine_policy": {"preference": "tela"},
    }, ensure_ascii=False), encoding="utf-8")
    (p / "task" / "build-config.json").write_text(json.dumps({
        "schema": "build-config/v1", "mode": "dance", "engine": "tela",
    }), encoding="utf-8")
    before_proj = (p / "project.json").read_bytes()
    before_cfg = (p / "task" / "build-config.json").read_bytes()

    r = _cli(["project", "add", str(p)], _env(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    assert (p / "project.json").read_bytes() == before_proj
    assert (p / "task" / "build-config.json").read_bytes() == before_cfg


def test_restore_keeps_saved_engine_without_rerouting(tmp_path):
    src = tmp_path / "src"
    (src / "task").mkdir(parents=True)
    (src / "project.json").write_text(json.dumps({
        "schema": "project/v1", "name": "saved", "mode": "dance", "engine": "tela",
    }), encoding="utf-8")
    (src / "task" / "build-config.json").write_text(json.dumps({
        "schema": "build-config/v1", "mode": "dance", "engine": "tela",
    }), encoding="utf-8")
    archive = tmp_path / "saved.zip"
    r = _cli(["project", "backup", str(src), "--out", str(archive)], _env(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr

    dst = tmp_path / "restored"
    # PATH 为空：若还原链路偷偷重新探测，tela 会失败；必须原样保留 tela。
    r = _cli(["project", "restore", str(archive), "--to", str(dst), "--no-register"],
             _env(tmp_path, probe_disabled=False))
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads((dst / "project.json").read_text(encoding="utf-8"))["engine"] == "tela"
    assert _cfg(dst)["engine"] == "tela"


# ---------------------------------------------------------------- 工程台 / launcher
def _service():
    from apps.h3av_ui.service import H3avService
    return H3avService(repo=REPO)


def test_ui_create_forwards_engine(monkeypatch):
    svc = _service()
    seen = {}
    monkeypatch.setattr(svc, "run_json",
                        lambda *a: seen.setdefault("args", a) or {"path": "x"})
    svc.create_project(directory="D:/p", name="p", template="drama", engine="tela")
    args = list(seen["args"])
    assert args[:2] == ["project", "create"]
    assert "--engine" in args and args[args.index("--engine") + 1] == "tela"


def test_ui_route_refresh_requires_apply_for_yes(monkeypatch):
    svc = _service()
    seen = []
    monkeypatch.setattr(svc, "run_json",
                        lambda *a: seen.append(list(a)) or {"changed": False})
    svc.engine_refresh_route("D:/p")
    svc.engine_refresh_route("D:/p", apply=True)
    assert "--yes" not in seen[0]
    assert "--yes" in seen[1]
    assert seen[0][:4] == ["project", "engine", "refresh", "D:/p"]


def test_launcher_delegates_create_and_gui_without_creating_projects(monkeypatch):
    import launcher.entry as entry
    calls = []
    monkeypatch.setattr(entry, "_run",
                        lambda script, args, gui=False: calls.append((script.name, args, gui)) or 0)
    assert entry.main(["project", "create", "D:/p", "--engine", "comfyui"]) == 0
    assert entry.main([]) == 0
    assert calls[0][0] == "h3av.py" and calls[0][1][:2] == ["project", "create"]
    assert calls[1][0] == "h3av_ui.py" and calls[1][2] is True
