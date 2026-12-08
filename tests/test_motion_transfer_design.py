"""motion-sequence/v1 + transfer-plan/v1: structure, whole-unit coverage, honest engine claims."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import importlib.util

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "validate_motion_transfer.py"


def _load():
    spec = importlib.util.spec_from_file_location("motion_transfer_tool", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _seq() -> dict:
    return {
        "schema_version": "motion-sequence/v1",
        "unit": "demo sequence",
        "mode": "single_source",
        "sources": [{
            "id": "V01", "file": "src/demo.mp4", "sha256": "a" * 64,
            "duration_seconds": 20.0, "fps": 24.0,
            "reverse_report": "reverse-engineering/V01.md", "status": "COMPLETE"
        }],
        "authority": {
            "identity": "Picture 1 controls face and costume only",
            "motion": "Video 1 controls motion, timing and camera only",
            "audio": "Audio 1 controls sound content and timing"
        },
        "identity_map": {"never_swap": True, "performers": [{"source_performer": "left mannequin", "subject": "Subject 1"}]},
        "timeline": [
            {"id": "MS01", "source": "V01", "start": 0.0, "end": 10.0, "action": "起势后横移",
             "initiation": "右脚先动", "peak": "第 5 秒抬臂", "recovery": "第 9 秒收臂",
             "entry_state": "正面站立，双臂下垂", "exit_state": "左侧站立，右臂半举"},
            {"id": "MS02", "source": "V01", "start": 10.0, "end": 20.0, "action": "转身落袖",
             "initiation": "左肩先转", "peak": "第 15 秒转满", "recovery": "第 19 秒定住",
             "entry_state": "左侧站立，右臂半举", "exit_state": "背身站立，袖口下垂"}
        ],
        "handoffs": [{"from": "MS01", "to": "MS02", "anchor": "右臂半举落回肩线"}],
        "engine": {"name": "cf", "video_slot": False, "note": "CF 无视频槽，只能关键帧+文字重构"}
    }


def _project(tmp_path: Path) -> Path:
    (tmp_path / "reverse-engineering").mkdir()
    (tmp_path / "reverse-engineering" / "V01.md").write_text("反推报告", encoding="utf-8")
    (tmp_path / "prompts").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "demo.mp4").write_text("", encoding="utf-8")
    for i in (1, 2):
        (tmp_path / "prompts" / f"seg{i:02d}.md").write_text("prompt", encoding="utf-8")
    return tmp_path


def _plan() -> dict:
    return {
        "schema_version": "transfer-plan/v1",
        "unit": "demo sequence",
        "sequence": "master/motion-sequence.json",
        "engine": {"name": "cf", "video_slot": False},
        "output": {"aspect": "9:16", "fps": 24},
        "segments": [
            {"id": "SEG01", "source": "V01", "start": 0.0, "end": 10.0, "prompt_file": "prompts/seg01.md",
             "sequence_ids": ["MS01"], "entry_state": "正面站立，双臂下垂",
             "exit_state": "左侧站立，右臂半举", "claim": "reconstructed"},
            {"id": "SEG02", "source": "V01", "start": 10.0, "end": 20.0, "prompt_file": "prompts/seg02.md",
             "sequence_ids": ["MS02"], "entry_state": "左侧站立，右臂半举",
             "exit_state": "背身站立，袖口下垂", "claim": "reconstructed"}
        ]
    }


def test_sequence_and_plan_pass(tmp_path):
    mod = _load()
    root = _project(tmp_path)
    errs, _ = mod.check_sequence(_seq(), root)
    assert not errs, errs
    perrs, _ = mod.check_plan(_seq(), _plan(), root)
    assert not perrs, perrs


def test_whole_unit_coverage_and_states(tmp_path):
    mod = _load()
    root = _project(tmp_path)
    seq = _seq()
    seq["timeline"][1]["entry_state"] = "正面站立"
    errs, _ = mod.check_sequence(seq, root)
    assert any("HANDOFF" in e for e in errs)

    seq = _seq()
    seq["timeline"].pop()
    errs, _ = mod.check_sequence(seq, root)
    assert any("COVERAGE" in e or "尾" in e for e in errs)

    plan = _plan()
    plan["segments"][1]["start"] = 12.0
    perrs, _ = mod.check_plan(_seq(), plan, root)
    assert any("COVERAGE" in e for e in perrs)


def test_engine_and_segment_caps(tmp_path):
    mod = _load()
    root = _project(tmp_path)
    seq = _seq()
    seq["engine"] = {"name": "cf", "video_slot": True, "note": "谎称有槽"}
    errs, _ = mod.check_sequence(seq, root)
    assert any("视频槽" in e for e in errs)

    plan = _plan()
    plan["segments"][0]["end"] = 16.0
    perrs, _ = mod.check_plan(_seq(), plan, root)
    assert any("15 秒" in e for e in perrs)

    plan = _plan()
    plan["segments"][0]["claim"] = "lossless_guide"
    perrs, _ = mod.check_plan(_seq(), plan, root)
    assert any("lossless_guide" in e for e in perrs)
