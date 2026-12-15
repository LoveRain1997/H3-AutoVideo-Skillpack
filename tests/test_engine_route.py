# -*- coding: utf-8 -*-
"""新工程引擎路由：Capability-aware Tela-first。

这些用例不启动模型、不真的读显卡：能力事实用构造的 facts 注入，
只验证「什么条件下选谁、理由怎么写、用户指定是否优先」。
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import engine_capability as ec  # noqa: E402


def facts(*, tela_ready: bool = True, comfy: bool = True,
          hardware: str = "supported", weight_ok: bool = True,
          templates_ok: bool = True, runtime: bool = True) -> dict:
    return {
        "schema": "engine-facts/v1",
        "mode": "dance",
        "tela": {
            "runtime": {"installed": True, "ready": runtime, "version": "0.5.4",
                        "reason": "" if runtime else "Tela 0.4.0 低于兼容下限"},
            "hardware": {"state": hardware, "name": "RTX 4090", "cc": 89,
                         "reason": "" if hardware == "supported" else "显卡不在支持范围"},
            "weights": {"ok": weight_ok, "checkpoint": "minimax_h3_int8.safetensors",
                        "reason": "" if weight_ok else "没有可自动使用的 Ref2VA 权重"},
            "templates": {"ok": templates_ok,
                          "reason": "" if templates_ok else "缺少 tela-video-ref2va.json"},
        },
        "comfyui": {"available": comfy, "reason": ""},
    }


def route(cfg: dict, f: dict | None = None) -> dict:
    return ec.decide(cfg, f if f is not None else facts())


# ---------------------------------------------------------------- 默认路由
def test_nvidia_ready_picks_tela():
    doc = route({"mode": "dance"})
    assert doc["engine"] == "tela"
    assert doc["source"] == "capability_tela_first"
    assert doc["tela_ready"] is True


def test_amd_unsupported_falls_back_to_comfyui():
    doc = route({"mode": "dance"}, facts(hardware="unsupported", comfy=True))
    assert doc["engine"] == "comfyui"
    assert doc["source"] == "capability_fallback"
    assert any("hardware" in r for r in doc["reasons"])


def test_missing_weights_falls_back_to_comfyui():
    doc = route({"mode": "drama"}, facts(weight_ok=False))
    assert doc["engine"] == "comfyui"
    assert any("weights" in r for r in doc["reasons"])


def test_missing_template_falls_back_to_comfyui():
    doc = route({"mode": "motion_transfer"}, facts(templates_ok=False))
    assert doc["engine"] == "comfyui"
    assert any("templates" in r for r in doc["reasons"])


def test_old_runtime_falls_back():
    doc = route({"mode": "dance"}, facts(runtime=False))
    assert doc["engine"] == "comfyui"
    assert any("runtime" in r for r in doc["reasons"])


def test_both_unavailable_asks_user():
    doc = route({"mode": "dance"}, facts(hardware="unsupported", comfy=False))
    assert doc["engine"] == ""
    assert doc["ask_user"] is True


def test_non_video_mode_does_not_probe_engine():
    doc = route({"mode": "design_only"})
    assert doc["engine"] == ""
    assert doc["ask_user"] is True


# ---------------------------------------------------------------- 用户优先
def test_explicit_comfyui_wins_over_ready_tela():
    doc = route({"mode": "dance", "engine": "comfyui"})
    assert doc["engine"] == "comfyui"
    assert doc["source"] == "explicit"
    assert doc["warnings"] == []


def test_explicit_tela_on_unsupported_hardware_fails_loudly():
    doc = route({"mode": "dance", "engine": "tela"}, facts(hardware="unsupported"))
    assert doc["engine"] == ""
    assert doc["source"] == "explicit_unavailable"
    assert doc["error"]
    assert any("hardware" in r for r in doc["reasons"])


def test_explicit_tela_with_probe_disabled_is_honored_with_warning():
    f = facts(hardware="unsupported")
    f["probe_disabled"] = True
    doc = route({"mode": "dance", "engine": "tela"}, f)
    assert doc["engine"] == "tela"
    assert doc["warnings"], "探测关闭时无法验证，必须留 warning"
    assert doc["source"] == "explicit"


def test_existing_project_engine_is_preserved_not_rerouted():
    doc = route({"mode": "dance", "existing_engine": "tela"},
                facts(hardware="unsupported"))
    assert doc["engine"] == "tela"
    assert doc["source"] == "existing_project"
    assert doc["warnings"], "已有工程能力不足只警告，不改路由"


def test_preference_counts_as_explicit():
    doc = route({"mode": "dance", "engine_policy": {"preference": "comfyui"}})
    assert doc["engine"] == "comfyui"
    assert doc["source"] == "explicit"


def test_user_supplied_comfy_workflow_pins_comfyui():
    doc = route({"mode": "dance", "user_supplied_workflow": True})
    assert doc["engine"] == "comfyui"
    assert doc["source"] == "user_workflow"


def test_auto_keyword_follows_capability_not_literal():
    doc = route({"mode": "dance", "engine": "auto"})
    assert doc["engine"] == "tela"


# ---------------------------------------------------------------- 硬件探测
def test_hardware_parse_supported(monkeypatch):
    monkeypatch.setattr(ec, "_run", lambda *a, **k: (0, "NVIDIA GeForce RTX 4090, 8.9\n"))
    doc = ec.probe_hardware()
    assert doc["state"] == "supported" and doc["cc"] == 89


def test_hardware_sm75_is_unsupported(monkeypatch):
    monkeypatch.setattr(ec, "_run", lambda *a, **k: (0, "NVIDIA GeForce RTX 2080, 7.5\n"))
    assert ec.probe_hardware()["state"] == "unsupported"


def test_hardware_untested_arch_is_not_default(monkeypatch):
    monkeypatch.setattr(ec, "_run", lambda *a, **k: (0, "NVIDIA H100, 9.0\n"))
    assert ec.probe_hardware()["state"] == "untested"


def test_hardware_amd_reported_as_unsupported(monkeypatch):
    calls = {"n": 0}

    def fake(cmd, timeout=20):
        calls["n"] += 1
        if cmd[0] == "nvidia-smi":
            return 127, ""
        return 0, "Name\nAMD Radeon RX 9070 XT\n"

    monkeypatch.setattr(ec, "_run", fake)
    doc = ec.probe_hardware()
    assert doc["vendor"] == "amd"
    assert doc["state"] == "unsupported"
    assert "AMD" in doc["reason"]


def test_parse_version_accepts_tela_output():
    assert ec.parse_version("tela 0.5.4 (abi v4)") == (0, 5, 4)
    assert ec.parse_version("no digits here") is None


# ---------------------------------------------------------------- 构建接线
def _load_build_module():
    spec = importlib.util.spec_from_file_location("_h3_build_under_test",
                                                  REPO / "templates" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_build_project_writes_engine_even_for_comfyui():
    build = _load_build_module()
    project = build.build_project(
        {"mode": "dance", "video_workflow": "wf.json", "video_map": {"prompt": "1"}},
        [], engine="comfyui")
    assert project["engine"] == "comfyui"


def test_resolve_route_declared_engine_no_probe():
    build = _load_build_module()
    doc = build.resolve_engine_route({"mode": "dance", "engine": "tela"}, REPO)
    assert doc["engine"] == "tela" and doc["source"] == "explicit"


# ---------------------------------------------------------------- P8-A：G1/G2
def _shim(build, monkeypatch, fact_doc):
    import types
    monkeypatch.setattr(build, "find_skillpack_root", lambda cfg: REPO)
    monkeypatch.setattr(build, "load_repo_module", lambda *a: types.SimpleNamespace(
        route_new_project=lambda cfg, repo, **kwargs: ec.decide(cfg, fact_doc)))


def test_explicit_tela_build_passes_when_all_gates_ready(monkeypatch):
    build = _load_build_module()
    _shim(build, monkeypatch, facts())
    doc = build.resolve_engine_route({"mode": "dance", "engine": "tela"}, REPO)
    assert doc["engine"] == "tela" and doc["source"] == "explicit"
    assert doc["tela_ready"] is True


def test_explicit_tela_build_fails_when_any_gate_fails(monkeypatch):
    build = _load_build_module()
    _shim(build, monkeypatch, facts(weight_ok=False))
    with pytest.raises(build.BuildError) as ei:
        build.resolve_engine_route({"mode": "dance", "engine": "tela"}, REPO)
    assert "weights" in str(ei.value)


def test_explicit_tela_with_probe_disabled_builds_with_warning(monkeypatch):
    build = _load_build_module()
    monkeypatch.setenv("H3AV_DISABLE_TELA_PROBE", "1")
    doc = build.resolve_engine_route({"mode": "dance", "engine": "tela"}, REPO)
    assert doc["engine"] == "tela"
    assert doc["warnings"], "探测关闭时必须留下未验证 warning"


def test_existing_project_engine_tela_is_preserved(tmp_path):
    build = _load_build_module()
    (tmp_path / "project.json").write_text(json.dumps({"engine": "tela"}),
                                           encoding="utf-8")
    doc = build.resolve_engine_route({"mode": "dance"}, tmp_path)
    assert doc["engine"] == "tela" and doc["source"] == "existing_project"


def test_existing_project_engine_comfyui_is_preserved(tmp_path):
    build = _load_build_module()
    (tmp_path / "project.json").write_text(json.dumps({"engine": "comfyui"}),
                                           encoding="utf-8")
    doc = build.resolve_engine_route({"mode": "dance"}, tmp_path)
    assert doc["engine"] == "comfyui" and doc["source"] == "existing_project"


def test_no_engine_new_project_is_rejected(tmp_path):
    build = _load_build_module()
    (tmp_path / "project.json").write_text(json.dumps({"mode": "dance"}),
                                           encoding="utf-8")
    try:
        build.resolve_engine_route({"mode": "dance"}, tmp_path)
    except build.BuildError as exc:
        assert "缺 engine" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("新工程缺引擎必须失败，不能默认 ComfyUI")


def test_resolve_route_auto_is_rejected(monkeypatch):
    build = _load_build_module()
    try:
        build.resolve_engine_route({"mode": "dance", "engine": "auto"}, REPO)
    except build.BuildError as exc:
        assert "auto" in str(exc) and "锁定" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("构建期不得再做 auto 路由")


def test_resolve_route_auto_without_module_is_rejected(monkeypatch):
    build = _load_build_module()

    def boom(cfg):
        raise build.BuildError("找不到 skillpack")

    monkeypatch.setattr(build, "find_skillpack_root", boom)
    try:
        build.resolve_engine_route({"mode": "dance", "engine": "auto"}, REPO)
    except build.BuildError as exc:
        assert "auto" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("auto 必须失败")


def test_resolve_route_auto_unsupported_is_rejected(monkeypatch):
    build = _load_build_module()
    fake = ec.decide({"mode": "dance"}, facts(hardware="unsupported", comfy=False))
    monkeypatch.setattr(build, "find_skillpack_root", lambda cfg: REPO)
    monkeypatch.setattr(build, "load_repo_module",
                        lambda repo, name: type("M", (), {"route_new_project": staticmethod(
                            lambda cfg, repo: fake)})())
    try:
        build.resolve_engine_route({"mode": "dance", "engine": "auto"}, REPO)
    except build.BuildError as exc:
        assert "auto" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("两者都不可用时也不能构建期自动选一个")


def test_build_route_never_downloads_missing_weights(monkeypatch):
    """构建期只读：模板权重没装也不能静默拉 20GB。"""
    calls = {}

    def fake_collect(repo, mode, tela_bin=None, *, ensure_missing=False):
        calls["ensure_missing"] = ensure_missing
        return facts()

    monkeypatch.setattr(ec, "collect_facts", fake_collect)
    doc = ec.route_new_project({"mode": "dance", "engine": "tela"}, ensure_missing=False)
    assert calls["ensure_missing"] is False
    assert doc["engine"] == "tela"


def test_route_new_project_defaults_to_no_download(monkeypatch):
    """显式 Tela 建工程也不得默认自动补权重；必须走 plan + 用户确认。"""
    calls = {}

    def fake_collect(repo, mode, tela_bin=None, *, ensure_missing=False):
        calls["ensure_missing"] = ensure_missing
        return facts()

    monkeypatch.setattr(ec, "collect_facts", fake_collect)
    ec.route_new_project({"mode": "dance", "engine": "tela"})
    assert calls["ensure_missing"] is False


# ---------------------------------------------------------------- 建工程
def test_project_create_records_route(tmp_path):
    r = subprocess.run([sys.executable, "-X", "utf8", str(REPO / "tools" / "project_cli.py"),
                        "project", "create", str(tmp_path / "p"), "--template", "dance"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={"PATH": "", "H3AV_DISABLE_TELA_PROBE": "1",
                            "H3AV_HOME": str(tmp_path / "home"),
                            "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 0, r.stdout + r.stderr
    cfg = json.loads((tmp_path / "p" / "task" / "build-config.json").read_text(encoding="utf-8"))
    assert cfg["engine"] == "comfyui", cfg          # 探测关闭 → 不许写 tela
    # 包默认视频引擎已是 ComfyUI，新建工程不再走能力回落；两条路径都不许写 tela。
    assert cfg["engine_route"]["source"] in ("package_default", "capability_fallback")
    assert cfg["engine_route"]["reasons"]
    assert cfg["engine_lock"]["schema"] == "engine-lock/v2"
    assert cfg["engine_lock"]["locked"] is False
    assert cfg["engine_lock"]["status"] == "PROVISIONAL"
    assert cfg["engine_lock"]["selected_by"] == cfg["engine_route"]["source"]
    steps = (tmp_path / "p" / "NEXT_STEPS.md").read_text(encoding="utf-8")
    assert "project engine confirm" in steps
    assert "项目锁定后不能中途切换" in steps
