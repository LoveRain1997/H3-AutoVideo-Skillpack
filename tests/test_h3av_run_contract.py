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
    monkeypatch.setattr(h3av, "_gate_reading_check", lambda root, route: [])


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

def test_managed_run_does_not_invoke_runner_without_receipt(tmp_path, monkeypatch):
    project = _project(tmp_path / "p")
    (project / "run_all.py").write_text("# must not run\n", encoding="utf-8")
    monkeypatch.setattr(h3av, "engine_policy_guard",
                        lambda root, allow_legacy: {"allowed": True})
    seen = []
    monkeypatch.setattr(h3av, "_gate_run_tool", lambda *a, **k: seen.append(a))
    assert h3av.cmd_run(_args(project)) == 1
    assert not seen
