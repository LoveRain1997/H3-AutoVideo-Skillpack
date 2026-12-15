# -*- coding: utf-8 -*-
"""Machine reading receipt: full-file hashes, stale detection, partial blocking."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import reading_receipt as rr  # noqa: E402


def _mini_repo(tmp: Path) -> Path:
    root = tmp / "repo"
    (root / "core" / "quality").mkdir(parents=True)
    (root / "skills" / "demo").mkdir(parents=True)
    (root / "core" / "quality" / "route-reading-contract.json").write_text(json.dumps({
        "schema_version": "route-reading-contract/v1",
        "routes": {"dance": {"files": [
            {"path": "AGENT_START_HERE.md", "why": "entry"},
            {"path": "skills/demo/SKILL.md", "why": "demo"},
        ]}},
    }), encoding="utf-8")
    (root / "AGENT_START_HERE.md").write_text("line1\nline2\nline3\n", encoding="utf-8")
    (root / "skills" / "demo" / "SKILL.md").write_text("a\nb\n", encoding="utf-8")
    return root


def test_open_reads_full_files_and_verify_passes(tmp_path, monkeypatch):
    repo = _mini_repo(tmp_path)
    monkeypatch.setattr(rr, "REPO", repo)
    project = tmp_path / "project"
    project.mkdir()
    readings = []
    doc = rr.open_receipt(project, "dance", "full_music_mv", readings=readings)
    assert len(readings) == len(doc["files"])
    for entry, source in zip(doc["files"], readings):
        assert source["text"] == (repo / entry["path"]).read_text(encoding="utf8")
        assert entry["sha256"] == source["sha256"]
        assert "text" not in entry
    assert doc["files"][0]["covered_lines"] == "1-3"
    assert doc["files"][1]["covered_lines"] == "1-2"
    assert rr.verify_receipt(project, "dance", "full_music_mv") == []
    receipt = json.loads((project / "task" / "reading-receipt.json").read_text(encoding="utf-8"))
    assert receipt["contract_sha256"]


def test_changed_file_makes_receipt_stale(tmp_path, monkeypatch):
    repo = _mini_repo(tmp_path)
    monkeypatch.setattr(rr, "REPO", repo)
    project = tmp_path / "project"
    project.mkdir()
    rr.open_receipt(project, "dance", "full_music_mv")
    (repo / "skills" / "demo" / "SKILL.md").write_text("a\nb\nc\n", encoding="utf-8")
    errors = rr.verify_receipt(project, "dance", "full_music_mv")
    assert any(e["code"] == "E_READING_RECEIPT_STALE" for e in errors)


def test_partial_entry_blocks(tmp_path, monkeypatch):
    repo = _mini_repo(tmp_path)
    monkeypatch.setattr(rr, "REPO", repo)
    project = tmp_path / "project"
    project.mkdir()
    rr.open_receipt(project, "dance", "full_music_mv")
    receipt_path = project / "task" / "reading-receipt.json"
    doc = json.loads(receipt_path.read_text(encoding="utf-8"))
    doc["files"][0]["full"] = False
    doc["files"][0]["covered_lines"] = "1-1"
    receipt_path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    errors = rr.verify_receipt(project, "dance", "full_music_mv")
    assert any(e["code"] == "E_READING_FILE_PARTIAL" for e in errors)


def test_missing_receipt_blocks(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    errors = rr.verify_receipt(project, "dance", "full_music_mv")
    assert errors and errors[0]["code"] == "E_READING_RECEIPT_MISSING"
