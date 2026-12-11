"""D3-A 公共导演合同：四状态、政策、scope 与派生行为。"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import director_capability_match as m  # noqa: E402


def _snap(facts, workflows=None):
    wfs = workflows or [{"label": "workflows[0]",
                         "business": {"role": "default_video_workflow"}}]
    return {"project": {"engine": "comfyui"}, "facts": facts,
            "sources": {"workflows": wfs}}


def _fact(fid, status, allowed=True, scope="workflows[0]"):
    return {"id": fid, "status": status, "allowed": allowed, "scope": scope}


def test_d3a01_unknown_is_neither_unsupported_nor_promised():
    r = m.match({"single_unbroken_take": True, "duration_seconds": 24},
                _snap([_fact("addguide", "unknown", allowed=None)]))
    assert r["decision"] == "unknown"
    assert r["unsatisfied"] == []
    assert "不支持" not in r["user_message"]


def test_d3a02_available_but_policy_denied_is_not_adopted():
    r = m.match({"source_video_reference": True},
                _snap([_fact("guide_video", "available", allowed=False)]))
    assert r["decision"] == "blocked"
    assert r["policy_denied"] == ["源视频动作参考"]
    assert r["satisfied"] == []


def test_d3a03_target_scope_only_never_borrows_other_workflow():
    wfs = [{"label": "workflows[0]", "business": {"role": "default_video_workflow"}},
           {"label": "workflows[1]", "business": {"job_ids": ["J02"]}}]
    s = _snap([_fact("addguide", "available", scope="workflows[0]"),
               _fact("addguide", "unavailable", scope="workflows[1]")], wfs)
    r = m.match({"job_id": "J02", "single_unbroken_take": True,
                 "duration_seconds": 24}, s)
    assert r["scope"] == "workflows[1]"
    assert r["decision"] == "blocked"
    assert r["satisfied"] == []


def test_d3a04_derivation_is_not_written_as_final_execution():
    r = m.match({"single_unbroken_take": True, "duration_seconds": 24},
                _snap([_fact("addguide", "available_after_derivation")]))
    assert r["decision"] == "derive"
    assert r["satisfied"] == []
    assert r["needs_derivation"] == ["同一不中断镜头"]


def test_d3a_contract_is_written_once_in_whole_work_first():
    text = (REPO / "core" / "quality" / "whole-work-first.md").read_text(encoding="utf-8")
    assert "执行能力事实与导演决策" in text
    assert "每个 Segment、Scene、Job 必须使用自己实际对应的工作流事实" in text
    assert "不要求 `snapshot PASS` 才能开始导演构思" in text
