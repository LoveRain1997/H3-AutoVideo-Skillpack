"""扫描脚本与界面纯函数的最小回归。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))

from apps.h3av_ui import view_model as vm
import engine_scan
import project_cli


def test_engine_paths_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("H3AV_HOME", str(tmp_path))
    engine_scan.save_config(comfyui_root="D:/ComfyUI", tela_bin="D:/Tela/tela.exe")
    data = engine_scan.load_config()
    assert data["comfyui_root"] == "D:/ComfyUI"
    assert data["tela_bin"] == "D:/Tela/tela.exe"
    assert engine_scan.config_file() == tmp_path / "engine-paths.json"


def test_scan_comfy_counts_loras(tmp_path):
    models = tmp_path / "models"
    (models / "loras").mkdir(parents=True)
    (models / "loras" / "a.safetensors").write_bytes(b"x")
    (models / "diffusion_models").mkdir()
    (models / "diffusion_models" / "b.safetensors").write_bytes(b"x")
    data = engine_scan._scan_comfy(models, None, [])
    assert data["found"] is True
    assert data["counts"]["loras"] == 1
    assert data["loras"] == ["a.safetensors"]


def test_job_range_keeps_closed_interval():
    ids = ["S01", "S02", "S03", "S10"]
    assert project_cli._select_job_range(ids, "2", "3") == ["S02", "S03"]
    assert project_cli._select_job_range(ids, "S03", "") == ["S03", "S10"]
    assert project_cli._select_job_range(ids, "", "1") == ["S01"]


def test_episode_groups_only_uses_explicit_metadata():
    doc = {"scenes": [{"id": "S01", "episode": "1"}, {"id": "S02", "episode": "1"},
                      {"id": "S03", "episode": "2"}]}
    assert vm.episode_groups(doc) == [("1", "S01", "S02"), ("2", "S03", "S03")]
    assert vm.episode_groups({"scenes": [{"id": "S01"}]}) == []


def test_engine_scan_rows_readable():
    rows = vm.engine_scan_rows({
        "comfyui": {"found": True, "models_dir": "D:/ComfyUI/models",
                    "counts": {"loras": 3}, "checkpoints": ["a"], "runtime": {"reachable": True}},
        "tela": {"found": False, "counts": {}, "runtime": {}},
    })
    assert rows[0][0] == "ComfyUI" and rows[0][1] == "已找到"
    assert rows[0][4] == "已启动"
    assert rows[1][1] == "没找到"
