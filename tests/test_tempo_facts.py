"""Optional timing metadata: test arithmetic and creative freedom, not dance quality."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tempo_facts_checker", ROOT / "dance-quality-system/check_composition.py")
checker = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = checker
spec.loader.exec_module(checker)


def codes(segment):
    issues = []
    checker.check_tempo_contract(segment, "SEG01", 14.22, {}, "final", issues)
    return {i["code"] for i in issues}


def timing(events, **extra):
    return {"tempo_contract": {"bpm": 120, "beat_seconds": 0.5,
                               "first_beat_s": 0.0, "events": events, **extra}}


def test_missing_optional_tempo_data_is_valid():
    assert not codes({})


def test_sparse_fractional_and_simultaneous_events_are_valid():
    assert not codes(timing([
        {"beat": 0, "time_s": 0, "body": "停顿"},
        {"beat": 12.5, "time_s": 6.25, "focus": "任意中文焦点", "body": "回眸"},
        {"beat": 12.5, "time_s": 6.25, "body": "蓄势"},
    ], max_gap_beats=2))


def test_false_beat_arithmetic_and_out_of_segment_time_are_invalid():
    assert "E_TEMPO_TIME" in codes(timing([{"beat": 4, "time_s": 3}]))
    assert "E_TEMPO_TIME" in codes(timing([{"beat": 30, "time_s": 15}]))


def test_hold_and_entry_are_checked_only_for_numeric_bounds():
    assert not codes(timing([], holds=[{"from_beat": 0, "to_beat": 16}]))
    assert "E_TEMPO_HOLD" in codes(timing([], holds=[{"from_beat": 16, "to_beat": 32}]))
    assert not codes({"pose_reference": {"used": True, "first_move_at_s": 3.0}})
    assert "E_POSE_ENTRY" in codes({"pose_reference": {"used": True, "first_move_at_s": 20}})


def test_optional_tempo_schema_accepts_free_prose_and_sparse_events():
    import json
    import jsonschema
    schema = json.loads((ROOT / "dance-quality-system/schemas/dance-composition.schema.json").read_text(encoding="utf-8"))
    defs = schema["$defs"]
    doc = {"bpm": 120, "beat_seconds": 0.5, "first_beat_s": 0,
           "events": [{"beat": 12.5, "time_s": 6.25, "focus": "凝视", "body": "停"}]}
    validator = jsonschema.Draft202012Validator({"$defs": defs, "$ref": "#/$defs/tempo_contract"})
    validator.validate(doc)
