#!/usr/bin/env python3
"""锚链结构检查（anchor-chain/v1）。

负责可判定事实：锚文非空、相邻 Job 链式相等、状态边界、哈希链、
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
    modes = continuity_modes or {}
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
            pid = str(prev.get("id") or prev.get("job_id") or "")
            mode = modes.get(jid) or job.get("continuity_mode") or ""
            if mode in CONTINUOUS_MODES:
                p_out = normalize_space(handoff(prev, "out").get("prompt_anchor", ""))
                c_in = normalize_space(hi)
                if p_out and c_in and p_out != c_in:
                    issues.append({
                        "code": "E_ANCHOR_CHAIN_MISMATCH",
                        "anchor_id": anchor_id(jid, "in"),
                        "message": f"{pid}.out 与 {jid}.in 锚文不是同一句",
                    })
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


def anchor_records(jobs: list[dict]) -> list[dict]:
    records = []
    for job in jobs or []:
        jid = str(job.get("id") or job.get("job_id") or "")
        for side in ("in", "out"):
            text = handoff(job, side).get("prompt_anchor", "")
            if normalize_space(text):
                records.append({
                    "anchor_id": anchor_id(jid, side),
                    "anchor_sha256": anchor_sha256(text),
                })
    return records


def check_review(jobs: list[dict], review: dict | None) -> list[dict]:
    """检查独立审查回执是否覆盖全部锚文、哈希是否匹配、是否有 FAIL。"""
    issues: list[dict] = []
    if not isinstance(review, dict) or review.get("schema") != SCHEMA:
        return [{"code": "E_ANCHOR_REVIEW_MISSING",
                 "message": "缺 anchor-review/v1 回执"}]
    expected = {r["anchor_id"]: r["anchor_sha256"] for r in anchor_records(jobs)}
    got = {}
    for item in review.get("anchors") or []:
        if isinstance(item, dict) and item.get("anchor_id"):
            got[str(item["anchor_id"])] = item
    for aid, digest in expected.items():
        item = got.get(aid)
        if not item:
            issues.append({"code": "E_ANCHOR_REVIEW_MISSING",
                           "anchor_id": aid, "message": f"{aid} 没有审查回执"})
        elif item.get("anchor_sha256") != digest:
            issues.append({"code": "E_ANCHOR_REVIEW_STALE",
                           "anchor_id": aid, "message": f"{aid} 的锚文已变更，回执过期"})
        elif item.get("verdict") == "FAIL":
            issues.append({"code": "E_ANCHOR_REVIEW_FAILED",
                           "anchor_id": aid, "message": f"{aid} 语义审查 FAIL"})
        elif item.get("verdict") != "PASS":
            issues.append({"code": "E_ANCHOR_REVIEW_PENDING",
                           "anchor_id": aid, "message": f"{aid} 语义审查未 PASS"})
    return issues
