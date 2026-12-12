import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "dance-quality-system" / "check_composition.py"
EXAMPLE = ROOT / "dance-quality-system" / "examples" / "segment-01.composition.json"

sys.path.insert(0, str(ROOT / "tools"))
import engine_limits  # noqa: E402


def _composition(tmp_path: Path, seconds: float, strategy: str | None = None) -> Path:
    doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    doc["work"]["duration_seconds"] = seconds
    doc["segments"][0]["seconds"] = seconds
    if strategy:
        doc["segments"][0]["render_strategy"] = strategy
    path = tmp_path / "composition.json"
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return path


def _contract(path: Path, engine: str) -> dict:
    proc = subprocess.run(
        [sys.executable, str(CHECKER), "contract", str(path), "--engine", engine, "--json"],
        cwd=ROOT, capture_output=True, text=True,
    )
    return json.loads(proc.stdout)


def _codes(report: dict) -> set[str]:
    return {i["code"] for i in report.get("issues") or []}


def test_engine_limits_read_tela_profile():
    tela = engine_limits.limits_for("tela")
    assert tela.single_pass_seconds == 27.125
    assert tela.max_segment_seconds == 120
    assert tela.limit_for("single_pass") == 27.125
    assert tela.limit_for("windowed_long_video") == 120
    comfy = engine_limits.limits_for("comfyui")
    assert comfy.single_pass_seconds == 15
    assert comfy.max_segment_seconds == 15


def test_infer_engine_from_project_config(tmp_path, tmp_path_factory):
    project = tmp_path / "project.json"
    project.write_text('{"engine": "tela"}', encoding="utf-8")
    assert engine_limits.infer_engine(tmp_path / "task" / "dance-composition.json") == "tela"
    assert engine_limits.infer_engine(tmp_path / "unknown.json") == "tela"
    clean = tmp_path_factory.mktemp("no-project")
    assert engine_limits.infer_engine(clean / "composition.json") == "comfyui"


def test_tela_allows_20s_single_pass(tmp_path):
    report = _contract(_composition(tmp_path, 20.0), "tela")
    assert report["status"] == "CONTRACT_PASS"


def test_comfyui_rejects_20s(tmp_path):
    report = _contract(_composition(tmp_path, 20.0), "comfyui")
    assert report["status"] == "CONTRACT_BLOCKED"
    assert "SEG-SECONDS" in _codes(report)


def test_tela_over_single_pass_requires_windowed(tmp_path):
    report = _contract(_composition(tmp_path, 40.0), "tela")
    assert report["status"] == "CONTRACT_BLOCKED"
    assert "SEG-RENDER-STRATEGY" in _codes(report)


def test_tela_windowed_allows_40s(tmp_path):
    report = _contract(_composition(tmp_path, 40.0, "windowed_long_video"), "tela")
    assert report["status"] == "CONTRACT_PASS"


def test_tela_windowed_still_capped_at_120s(tmp_path):
    report = _contract(_composition(tmp_path, 130.0, "windowed_long_video"), "tela")
    assert report["status"] == "CONTRACT_BLOCKED"
    assert _codes(report) & {"SEG-SECONDS", "SCHEMA"}
