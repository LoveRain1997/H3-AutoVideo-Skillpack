# -*- coding: utf-8 -*-
"""`h3av run` must use the project-local runner, not the Skillpack template.

The old command invoked Skillpack's runner/run_all.py whose BASE is its own
directory; it then looked for runner/project.json and failed.  This test pins
the supported entry: the generated project runner is the only owner.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import h3av  # noqa: E402


def _project(tmp_path: Path) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "project.json").write_text(json.dumps({
        "name": "run_contract", "engine": "tela", "mode": "dance",
    }), encoding="utf-8")
    (tmp_path / "task").mkdir(exist_ok=True)
    return tmp_path


def _patch_gates(monkeypatch):
    monkeypatch.setattr(h3av, "engine_policy_guard",
                        lambda root, allow_legacy: {"allowed": True})
    monkeypatch.setattr(h3av, "capability_gate", lambda root, **kwargs: [])
    monkeypatch.setattr(h3av, "_gate_contract_check",
                        lambda *a, **k: ("PASS", [], [], {}))
    monkeypatch.setattr(h3av, "_gate_format_check",
                        lambda root: ("PASS", [], []))
    monkeypatch.setattr(h3av, "_gate_scaffold_check",
                        lambda root: ("PASS", [], []))
    monkeypatch.setattr(h3av, "_gate_reading_check", lambda root, route, stage: [])


def _args(project: Path):
    return SimpleNamespace(project=str(project), route=None, allow_legacy_engine=False,
                           json=True, extra=[])


def test_missing_project_runner_blocks(tmp_path, monkeypatch):
    project = _project(tmp_path / "p")
    _patch_gates(monkeypatch)
    rc = h3av.cmd_run(_args(project))
    assert rc == 1


def test_existing_project_runner_is_the_entry(tmp_path, monkeypatch):
    project = _project(tmp_path / "p")
    runner = project / "run_all.py"
    runner.write_text("# stub\n", encoding="utf-8")
    _patch_gates(monkeypatch)
    seen = []
    monkeypatch.setattr(h3av, "_gate_run_tool",
                        lambda *a, **k: (seen.append((a, k)) or (0, "", "")))
    rc = h3av.cmd_run(_args(project))
    assert rc == 0
    assert seen
    assert Path(seen[0][0][0]) == runner
    assert seen[0][1]["cwd"] == project


def test_preflight_never_calls_runner_and_run_keeps_overrides(tmp_path, monkeypatch):
    project = _project(tmp_path / "preview")
    _patch_gates(monkeypatch)
    (project / "run_all.py").write_text("# stub", encoding="utf8")
    args = _args(project)
    (project / "project.json").write_text(json.dumps({
        "engine": "tela", "mode": "dance", "scenes": [{"id": "S03"}]}), encoding="utf8")
    args.extra = ["--", "--segments", "S03", "--megapixels", "1.2"]
    args.preflight_only = True
    calls = []
    monkeypatch.setattr(h3av, "_gate_run_tool",
                        lambda *a, **k: (calls.append(a) or (0, "", "")))
    assert h3av.cmd_run(args) == 0
    assert not calls
    args.preflight_only = False
    assert h3av.cmd_run(args) == 0
    assert list(calls[0][1:]) == args.extra[1:]


def test_project_run_stops_before_unverified_scripts(tmp_path):
    import subprocess
    import sys

    project = _project(tmp_path / "no-receipt")
    marker = project / "entered"
    for rel in ("task/build.py", "run_all.py"):
        (project / rel).write_text("from pathlib import Path\nPath('entered').touch()", encoding="utf8")
    for flags in ([], ["--generate-only"], ["--dry-run"]):
        result = subprocess.run([sys.executable, "-X", "utf8", str(REPO / "scripts/h3av.py"),
                                 "project", "run", str(project), *flags],
                                capture_output=True, text=True, encoding="utf8")
        assert result.returncode != 0
        assert "E_READING_RECEIPT_MISSING" in result.stdout
        assert not marker.exists()


def test_alternate_config_uses_its_own_capabilities(tmp_path, monkeypatch):
    project = _project(tmp_path / "alternate")
    _patch_gates(monkeypatch)
    (project / "run_all.py").write_text("# stub", encoding="utf8")
    view = {"mode": "dance", "engine": "tela", "continuity_capabilities": {"active": False}}
    (project / "project.alt.json").write_text(json.dumps(view), encoding="utf8")
    seen = []
    monkeypatch.setattr(h3av, "capability_gate",
                        lambda root, **kwargs: seen.append(kwargs) or [])
    args = _args(project)
    args.extra = ["--", "--config=project.alt.json"]
    args.preflight_only = True
    assert h3av.cmd_run(args) == 0
    assert seen == [{"runtime": True, "config": "project.alt.json"}]


def test_managed_templates_check_skill_before_bootstrap(tmp_path):
    import os
    import shutil
    import subprocess
    import sys

    project = _project(tmp_path / "managed")
    (project / "project.manifest.json").write_text('{"mode":"dance"}', encoding="utf8")
    (project / "task/build-config.json").write_text(
        '{"schema":"build-config/v1","mode":"dance","engine":"tela"}', encoding="utf8")
    for source, target in (("templates/build.py", "task/build.py"), ("runner/run_all.py", "run_all.py")):
        shutil.copyfile(REPO / source, project / target)
        result = subprocess.run([sys.executable, "-X", "utf8", str(project / target)],
                                cwd=project, env=dict(os.environ, H3_SKILLPACK_ROOT=str(REPO)),
                                capture_output=True, text=True, encoding="utf8")
        assert result.returncode != 0
        assert "E_READING_RECEIPT_MISSING" in result.stdout
        assert not (project / ".venv").exists()


def test_managed_run_does_not_invoke_runner_without_receipt(tmp_path, monkeypatch):
    project = _project(tmp_path / "p")
    (project / "run_all.py").write_text("# must not run\n", encoding="utf-8")
    monkeypatch.setattr(h3av, "engine_policy_guard",
                        lambda root, allow_legacy: {"allowed": True})
    seen = []
    monkeypatch.setattr(h3av, "_gate_run_tool", lambda *a, **k: seen.append(a))
    assert h3av.cmd_run(_args(project)) == 1
    assert not seen
