"""P8-D2 任务能力匹配：需求不被引擎偏好降级。"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import director_capability_match as m  # noqa: E402


def snap(engine, facts, workflows=None):
    wfs = workflows or [{"label": "workflows[0]",
                         "business": {"role": "default_video_workflow"}}]
    for f in facts:
        f.setdefault("scope", "workflows[0]")
    return {"project": {"engine": engine}, "facts": facts,
            "sources": {"workflows": wfs}}


def fact(fid, status, allowed=True, scope="workflows[0]"):
    return {"id": fid, "status": status, "allowed": allowed, "scope": scope}


def test_tela_long_take_uses_windowed_long_video():
    s = snap("tela", [fact("window_latent_carry", "available")])
    r = m.match({"single_unbroken_take": True, "duration_seconds": 24}, s)
    assert r["decision"] == "proceed"
    assert "Tela 窗口化长镜头" in r["satisfied"]


def test_tela_long_take_without_window_capability_switches_to_comfyui():
    s = snap("tela", [fact("window_latent_carry", "unavailable")])
    r = m.match({"single_unbroken_take": True, "duration_seconds": 24}, s)
    assert r["decision"] == "switch_engine"
    assert r["recommended_engine"] == "comfyui"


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


def test_opposite_workflow_states_do_not_merge():
    wfs = [{"label": "workflows[0]", "business": {"role": "default_video_workflow"}},
           {"label": "workflows[1]", "business": {"segment_ids": ["S02"]}}]
    s = snap("comfyui", [fact("addguide", "available", scope="workflows[0]"),
                         fact("addguide", "unavailable", scope="workflows[1]")], wfs)
    r = m.match({"segment_id": "S02", "single_unbroken_take": True,
                 "duration_seconds": 24}, s)
    assert r["scope"] == "workflows[1]"
    assert r["decision"] == "blocked"
    assert r["satisfied"] == []


def test_available_but_policy_denied_is_not_satisfied():
    s = snap("comfyui", [fact("guide_video", "available", allowed=False)])
    r = m.match({"source_video_reference": True}, s)
    assert r["decision"] == "blocked"
    assert r["policy_denied"] == ["源视频动作参考"]
    assert r["satisfied"] == []


def test_available_but_policy_null_is_unknown_not_true():
    s = snap("comfyui", [fact("guide_video", "available", allowed=None)])
    r = m.match({"source_video_reference": True}, s)
    assert r["decision"] == "unknown"
    assert r["policy_unconfirmed"] == ["源视频动作参考"]
    assert r["satisfied"] == []


def test_multiple_workflows_without_target_scope_is_unknown():
    wfs = [{"label": "workflows[0]", "business": {}},
           {"label": "workflows[1]", "business": {}}]
    s = snap("comfyui", [fact("addguide", "available", scope="workflows[0]"),
                         fact("addguide", "available", scope="workflows[1]")], wfs)
    r = m.match({"single_unbroken_take": True, "duration_seconds": 24}, s)
    assert r["decision"] == "unknown"
    assert r["scope"] is None


def test_default_scope_requires_explicit_inheritance():
    wfs = [{"label": "workflows[0]", "business": {"role": "default_video_workflow"}},
           {"label": "workflows[1]", "business": {}}]
    s = snap("comfyui", [fact("addguide", "available", scope="workflows[0]")], wfs)
    r = m.match({"single_unbroken_take": True, "duration_seconds": 24,
                 "uses_default_workflow": True}, s)
    assert r["scope"] == "workflows[0]"
    assert r["decision"] == "proceed"


def test_derivation_is_not_written_as_final_execution():
    s = snap("comfyui", [fact("addguide", "available_after_derivation")])
    r = m.match({"single_unbroken_take": True, "duration_seconds": 24}, s)
    assert r["decision"] == "derive"
    assert r["satisfied"] == []
    assert r["needs_derivation"] == ["同一不中断镜头"]
