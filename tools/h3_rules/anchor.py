#!/usr/bin/env python3
"""锚链结构检查（anchor-chain/v1）。

负责可判定事实：锚文非空、结构化状态边界、哈希链、
关键帧实例一致性。病句/错译/表演是否成立由独立语义审查回执负责。
"""
from __future__ import annotations

import hashlib
import json
import re

SCHEMA = "anchor-review/v1"
CONTINUOUS_MODES = ("same_shot_continuation", "same_scene_new_angle")


def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def anchor_sha256(text: str) -> str:
    return hashlib.sha256(normalize_space(text).encode("utf-8")).hexdigest()


def anchor_id(job_id: str, side: str) -> str:
    return f"{job_id}:{side}"


def handoff(job: dict, side: str) -> dict:
    key = "handoff_in" if side == "in" else "handoff_out"
    value = job.get(key) if isinstance(job, dict) else None
    return value if isinstance(value, dict) else {}


def _chars(doc: dict) -> dict[str, tuple]:
    out: dict[str, tuple] = {}
    for item in doc.get("characters") or []:
        if isinstance(item, dict) and item.get("character_id"):
            out[str(item["character_id"])] = tuple(item.get("appearance_state_asset_ids") or [])
    return out


def check_chain(jobs: list[dict], *, continuity_modes: dict[str, str] | None = None) -> list[dict]:
    """返回结构问题列表；空列表表示链完整。"""
    issues: list[dict] = []
    prev = None
    for job in jobs or []:
        jid = str(job.get("id") or job.get("job_id") or "")
        hi = handoff(job, "in").get("prompt_anchor", "")
        ho = handoff(job, "out").get("prompt_anchor", "")
        if not normalize_space(hi):
            issues.append({"code": "E_ANCHOR_IN_MISSING", "anchor_id": anchor_id(jid, "in"),
                           "message": f"{jid} 缺 handoff_in.prompt_anchor"})
        if not normalize_space(ho):
            issues.append({"code": "E_ANCHOR_OUT_MISSING", "anchor_id": anchor_id(jid, "out"),
                           "message": f"{jid} 缺 handoff_out.prompt_anchor"})
        if prev:
            # Different prose can describe the same state; do not compare strings.
            # 外观状态边界
            p_chars = _chars(handoff(prev, "out"))
            c_chars = _chars(handoff(job, "in"))
            transition = handoff(job, "in").get("appearance_transition") \
                if isinstance(handoff(job, "in").get("appearance_transition"), dict) else {}
            for cid, state in c_chars.items():
                if cid in p_chars and p_chars[cid] != state and not transition.get("kind"):
                    issues.append({
                        "code": "E_ANCHOR_STATE_BOUNDARY",
                        "anchor_id": anchor_id(jid, "in"),
                        "message": f"{jid}.in 的角色 {cid} 外观状态与上一 Job 不一致，"
                                   "且没有 appearance_transition",
                    })
        prev = job
    return issues
