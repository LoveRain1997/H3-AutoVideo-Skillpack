# -*- coding: utf-8 -*-
"""Tempo contract tests: a slow design must fail the deterministic gate."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SYSTEM = ROOT / "dance-quality-system"
sys.path.insert(0, str(ROOT / "tools"))


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, SYSTEM / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load("check_composition")
spec = importlib.util.spec_from_file_location("final_format", ROOT / "tools" / "final_format.py")
final_format = importlib.util.module_from_spec(spec)
spec.loader.exec_module(final_format)

WORK = {"bpm": 85, "music": {"first_beat_offset": 0.103}}
FIRST = 0.103
BEAT = 0.7059
SECONDS = 14.22


def issue_codes(seg: dict, status: str = "final") -> set[str]:
    issues: list[dict] = []
    checker.check_tempo_contract(seg, "SEG01", SECONDS, WORK, status, issues)
    return {item["code"] for item in issues}


def event(beat: int, body: str = "right hand presses the stone; wrist loads") -> dict:
    return {
        "beat": beat,
        "time_s": round(FIRST + beat * BEAT, 3),
        "focus": "hand",
        "body": body,
    }


def contract(events: list[dict], holds: list[dict] | None = None) -> dict:
    return {
        "tempo_contract": {
            "bpm": 85,
            "beat_seconds": BEAT,
            "first_beat_s": FIRST,
            "max_gap_beats": 2,
            "events": events,
            "holds": holds or [],
        }
    }


def test_missing_tempo_contract_blocks_final():
    assert "E_TEMPO_MISSING" in issue_codes({}, "final")


def test_slow_six_events_fails_on_real_past_shape():
    slow = contract([event(beat) for beat in (0, 4, 8, 12, 16, 20)])
    codes = issue_codes(slow)
    assert "E_TEMPO_EVENTS" in codes
    assert "E_TEMPO_GAP" in codes


def test_sixteen_events_pass():
    beats = (0, 2, 4, 6, 7, 8, 9, 10, 11, 12, 13, 15, 16, 18, 19, 20)
    codes = issue_codes(contract([event(beat) for beat in beats]))
    assert not {code for code in codes if code.startswith("E_TEMPO")}


def test_hold_can_cover_a_long_gap_only_with_reason():
    events = [event(0), event(8)]
    covered = contract(events, [{
        "from_beat": 0, "to_beat": 8,
        "pose": "seated low, palm on stone, eyes on lens",
        "reason": "director-designed stillness before the rise",
    }])
    assert "E_TEMPO_GAP" not in issue_codes(covered)

    uncovered = contract(events, [{
        "from_beat": 0, "to_beat": 8,
        "pose": "seated low, palm on stone, eyes on lens",
        "reason": "",
    }])
    assert "E_TEMPO_GAP" in issue_codes(uncovered)


def test_static_pose_reference_needs_an_entry_motion():
    seg = contract([event(beat) for beat in (0, 2, 4, 6, 8)])
    seg["pose_reference"] = {
        "used": True,
        "picture_slot": 3,
        "risk": "static_pose_bias",
        "entry_motion": "",
        "first_move_at_s": 0.5,
    }
    codes = issue_codes(seg)
    assert "E_POSE_ENTRY" in codes


def test_prompt_omitting_a_designed_event_fails_its_binding(tmp_path):
    """The prompt is a projection: dropping an event must be a format error."""
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    seg = prompts / "seg01.md"
    seg.write_text("0.103 head lowers\n2.927 head lifts\n", encoding="utf-8")
    (tmp_path / "task").mkdir()
    (tmp_path / "task" / "dance-composition.json").write_text(
        json.dumps({
            "schema": "dance-composition/v1",
            "status": "review",
            "segments": [{
                "id": "SEG01",
                "kind": "dance",
                "seconds": 14.22,
                "motions": [{"id": "M01", "range": [0, 14.22]}],
                "tempo_contract": contract([
                    event(0), event(2), event(4),
                ])["tempo_contract"],
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    r = final_format.R()
    final_format.tempo_prompt_check(tmp_path, [seg], {seg: seg.read_text(encoding="utf-8")}, r)
    assert "E_TEMPO_PROMPT_MISSING" in {e["code"] for e in r.errors}


def test_prompt_carrying_every_designed_event_passes_binding(tmp_path):
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    seg = prompts / "seg01.md"
    seg.write_text("0.103 head lowers\n1.515 hand presses\n2.927 head lifts\n", encoding="utf-8")
    (tmp_path / "task").mkdir()
    (tmp_path / "task" / "dance-composition.json").write_text(
        json.dumps({
            "schema": "dance-composition/v1",
            "status": "review",
            "segments": [{
                "id": "SEG01",
                "kind": "dance",
                "seconds": 14.22,
                "motions": [{"id": "M01", "range": [0, 14.22]}],
                "tempo_contract": contract([event(0), event(2), event(4)])["tempo_contract"],
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    r = final_format.R()
    final_format.tempo_prompt_check(tmp_path, [seg], {seg: seg.read_text(encoding="utf-8")}, r)
    assert not r.errors
