"""P8-D2 任务能力匹配：需求不被引擎偏好降级。"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import director_capability_match as m  # noqa: E402


def snap(engine, facts):
    return {"project": {"engine": engine}, "facts": facts}


def fact(fid, status):
    return {"id": fid, "status": status}


def test_tela_long_take_switches_to_comfyui_instead_of_downgrading():
    s = snap("tela", [fact("addguide", "unavailable"), fact("guide_video", "available")])
    r = m.match({"single_unbroken_take": True, "duration_seconds": 24}, s)
    assert r["decision"] == "switch_engine"
    assert r["recommended_engine"] == "comfyui"
    assert "连续性" in r["user_message"]


def test_cf_bypassed_addguide_needs_derivation():
    s = snap("comfyui", [fact("addguide", "available_after_derivation")])
    r = m.match({"single_unbroken_take": True, "duration_seconds": 24}, s)
    assert r["decision"] == "derive"
    assert "连续" in r["user_message"]


def test_cf_wired_addguide_proceeds():
    s = snap("comfyui", [fact("addguide", "available")])
    r = m.match({"single_unbroken_take": True, "duration_seconds": 24}, s)
    assert r["decision"] == "proceed"


def test_tela_source_video_with_mapping_proceeds():
    s = snap("tela", [fact("guide_video", "available")])
    r = m.match({"source_video_reference": True}, s)
    assert r["decision"] == "proceed"


def test_tela_source_video_without_mapping_is_unknown():
    s = snap("tela", [fact("guide_video", "unknown")])
    r = m.match({"source_video_reference": True}, s)
    assert r["decision"] == "unknown"


def test_identity_lock_alone_does_not_switch_engine():
    s = snap("tela", [fact("guide_video", "available")])
    r = m.match({"identity_lock": True, "wardrobe_lock": True}, s)
    assert r["decision"] == "proceed"


def test_over_15_without_single_take_is_normal_multi_segment():
    s = snap("tela", [fact("addguide", "unavailable")])
    r = m.match({"duration_seconds": 24}, s)
    assert r["decision"] == "proceed"


def test_missing_engine_is_unknown():
    r = m.match({"single_unbroken_take": True, "duration_seconds": 24},
                {"project": {}, "facts": []})
    assert r["decision"] == "unknown"


def test_cf_source_video_unavailable_is_blocked_not_proceeding():
    s = snap("comfyui", [fact("guide_video", "unavailable")])
    r = m.match({"source_video_reference": True}, s)
    assert r["decision"] == "blocked"
