# -*- coding: utf-8 -*-
"""P8-A：project engine refresh 事务语义。

不启动模型、不探测真实显卡：能力事实由 facts 注入。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import project_cli as pc  # noqa: E402


def facts(*, hardware: str = "supported", weight_ok: bool = True,
          templates_ok: bool = True, comfy: bool = True, runtime: bool = True) -> dict:
    return {
        "schema": "engine-facts/v1", "mode": "dance",
        "tela": {
            "runtime": {"installed": True, "ready": runtime, "version": "0.5.4",
                        "reason": "" if runtime else "版本过低"},
            "hardware": {"state": hardware, "name": "RTX 4090", "cc": 89,
                         "reason": "" if hardware == "supported" else "显卡不支持"},
            "weights": {"ok": weight_ok, "checkpoint": "w.safetensors",
                        "reason": "" if weight_ok else "缺 Ref2VA 权重"},
            "templates": {"ok": templates_ok,
                          "reason": "" if templates_ok else "缺模板"},
        },
        "comfyui": {"available": comfy, "reason": ""},
    }


def make_project(tmp: Path, *, cfg_engine="comfyui", proj_engine="comfyui") -> Path:
    root = tmp / "p"
    (root / "task").mkdir(parents=True)
    cfg = {"schema": "build-config/v1", "mode": "dance"}
    if cfg_engine is not None:
        cfg["engine"] = cfg_engine
    (root / "task" / "build-config.json").write_text(
        json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    if proj_engine is not None:
        (root / "project.json").write_text(
            json.dumps({"mode": "dance", "engine": proj_engine,
                        "engine_policy": {"preference": proj_engine}}, ensure_ascii=False),
            encoding="utf-8")
    return root


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_unconfirmed_reports_but_does_not_write(tmp_path):
    root = make_project(tmp_path)
    before_cfg = (root / "task" / "build-config.json").read_bytes()
    before_proj = (root / "project.json").read_bytes()
    report = pc.refresh_project_engine(root, apply=False, facts=facts())
    assert report["recommended"] == "tela" and report["changed"] is True
    assert report["applied"] is False
    assert (root / "task" / "build-config.json").read_bytes() == before_cfg
    assert (root / "project.json").read_bytes() == before_proj
    assert not (root / pc.ROUTE_HISTORY_REL).exists()


def test_confirmed_updates_both_configs_and_records_history(tmp_path):
    root = make_project(tmp_path)
    (root / "engine-views.json").write_text(
        json.dumps({"schema": "engine-views/v1", "active_engine": "comfyui"},
                   ensure_ascii=False), encoding="utf-8")
    report = pc.refresh_project_engine(root, apply=True, facts=facts())
    assert report["applied"] is True
    cfg = read(root / "task" / "build-config.json")
    proj = read(root / "project.json")
    assert cfg["engine"] == "tela"
    assert cfg["engine_route"]["source"] == "capability_tela_first"
    assert proj["engine"] == "tela"
    assert proj["engine_policy"]["preference"] == "tela"
    assert read(root / "engine-views.json")["active_engine"] == "tela"
    assert cfg["engine_lock"]["status"] == "CONFIRMED"
    assert cfg["engine_lock"]["selected_by"] == "capability_route_confirmed"
    assert proj["engine_lock"]["status"] == "CONFIRMED"
    history = read(root / pc.ROUTE_HISTORY_REL)
    assert history["schema"] == "engine-route-history/v1"
    entry = history["entries"][-1]
    assert entry["before"]["engine"] == "comfyui"
    assert entry["after"]["engine"] == "tela"
    assert entry["confirmed_by"] == "cli:--yes"
    assert entry["gates"]["hardware"]["ok"] is True


def test_same_engine_apply_confirms_lock_without_changing_engine(tmp_path):
    root = make_project(tmp_path, cfg_engine="tela", proj_engine="tela")
    before_engine = read(root / "task" / "build-config.json")["engine"]
    report = pc.refresh_project_engine(root, apply=True, facts=facts())
    assert report["changed"] is False
    assert report["applied"] is True and report["lock_changed"] is True
    assert read(root / "task" / "build-config.json")["engine"] == before_engine
    assert read(root / "task" / "build-config.json")["engine_lock"]["status"] == "CONFIRMED"
    assert read(root / "project.json")["engine_lock"]["status"] == "CONFIRMED"


def test_auto_project_refresh_requires_confirmation(tmp_path):
    root = make_project(tmp_path, cfg_engine="auto", proj_engine="comfyui")
    report = pc.refresh_project_engine(root, apply=False, facts=facts())
    assert read(root / "task" / "build-config.json")["engine"] == "auto"
    assert report["applied"] is False
    report = pc.refresh_project_engine(root, apply=True, facts=facts())
    assert report["applied"] is True
    assert read(root / "task" / "build-config.json")["engine"] == "tela"


def test_capability_drop_recommends_comfyui_only_after_confirmation(tmp_path):
    root = make_project(tmp_path, cfg_engine="tela", proj_engine="tela")
    bad = facts(hardware="unsupported")
    report = pc.refresh_project_engine(root, apply=False, facts=bad)
    assert report["recommended"] == "comfyui" and report["changed"] is True
    assert read(root / "task" / "build-config.json")["engine"] == "tela"
    report = pc.refresh_project_engine(root, apply=True, facts=bad)
    assert report["applied"] is True
    assert read(root / "task" / "build-config.json")["engine"] == "comfyui"
    assert read(root / "project.json")["engine"] == "comfyui"


def test_both_unavailable_changes_nothing(tmp_path):
    root = make_project(tmp_path, cfg_engine="tela", proj_engine="tela")
    before = (root / "task" / "build-config.json").read_bytes()
    report = pc.refresh_project_engine(
        root, apply=True, facts=facts(hardware="unsupported", comfy=False))
    assert report["recommended"] == ""
    assert report["error"]
    assert report["applied"] is False
    assert (root / "task" / "build-config.json").read_bytes() == before


def test_pair_write_rolls_back_when_second_file_fails(tmp_path, monkeypatch):
    root = make_project(tmp_path)
    before_cfg = (root / "task" / "build-config.json").read_bytes()
    before_proj = (root / "project.json").read_bytes()
    real = pc.write_json_atomic
    calls = {"n": 0}

    def flaky(path, obj):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("磁盘写入失败（模拟）")
        return real(path, obj)

    monkeypatch.setattr(pc, "write_json_atomic", flaky)
    try:
        pc.refresh_project_engine(root, apply=True, facts=facts())
    except OSError:
        pass
    else:  # pragma: no cover
        raise AssertionError("第二份配置写入失败时应当抛错")
    assert (root / "task" / "build-config.json").read_bytes() == before_cfg
    assert (root / "project.json").read_bytes() == before_proj
    assert not (root / pc.ROUTE_HISTORY_REL).exists()
