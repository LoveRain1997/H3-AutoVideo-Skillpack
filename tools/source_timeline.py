# -*- coding: utf-8 -*-
"""Source-driven timeline contract and integrity checks.

``task/shot-spec.json`` is the single source-side authority for source-driven
projects.  It records what the source actually contains (shots, hard cuts,
continuous takes, micro cuts) and what the user authorised the director to
change.  Execution plans (``master/transfer-plan.json``) are compiled outputs:
they may split one continuous take into engine windows, or group adjacent
micro cuts into one fast-cut generation job, but may not invent cuts, drop
source time, or silently compress normal shots.

This module only verifies deterministic facts.  Artistic decisions remain with
the director/review layers.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

SCHEMA_VERSION = "shot-spec/v1"
SPEC_REL = "task/shot-spec.json"
TOL = 0.012


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _issue(code: str, reason: str, *, path: str = SPEC_REL, **extra) -> dict:
    out = {"code": code, "path": path, "reason": reason,
           "repair_class": "requires_author", "validator": "source_timeline"}
    out.update(extra)
    return out


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def spec_issues(spec) -> list[dict]:
    """Structural + source coverage checks for a parsed shot-spec document."""
    issues: list[dict] = []
    if not isinstance(spec, dict):
        return [_issue("E_SHOT_SPEC_INVALID", "shot-spec 必须是 JSON 对象")]
    if spec.get("schema_version") != SCHEMA_VERSION:
        issues.append(_issue("E_SHOT_SPEC_VERSION", "schema_version 必须为 shot-spec/v1"))
    mode = spec.get("mode")
    if mode not in ("faithful_remake", "motion_transfer", "creative_adaptation"):
        issues.append(_issue("E_SHOT_SPEC_MODE", f"未知 mode: {mode!r}"))
    policy = spec.get("authority_policy")
    if not isinstance(policy, dict):
        issues.append(_issue("E_AUTHORITY_POLICY_INVALID", "缺少 authority_policy"))
        policy = {}
    for key, allowed in (
        ("timeline", ("preserve", "source_with_authorized_changes", "creative")),
        ("cuts", ("preserve", "may_replan", "creative")),
        ("camera", ("preserve", "may_redesign", "creative")),
        ("action", ("preserve", "core_preserve", "creative")),
    ):
        if policy.get(key) not in allowed:
            issues.append(_issue("E_AUTHORITY_POLICY_INVALID", f"authority_policy.{key} 无效"))
    for key in ("allow_shorten", "allow_add_cuts", "allow_drop_actions"):
        if not isinstance(policy.get(key), bool):
            issues.append(_issue("E_AUTHORITY_POLICY_INVALID", f"authority_policy.{key} 必须为 boolean"))

    sources = spec.get("sources")
    if not isinstance(sources, list) or not sources:
        issues.append(_issue("E_SHOT_SPEC_SOURCES", "sources 必须是非空数组"))
        return issues
    seen_sources: set[str] = set()
    for si, src in enumerate(sources, 1):
        where = f"sources[{si}]"
        if not isinstance(src, dict):
            issues.append(_issue("E_SHOT_SPEC_SOURCE", f"{where} 必须是对象"))
            continue
        sid = src.get("source_id")
        if not isinstance(sid, str) or not sid.strip():
            issues.append(_issue("E_SHOT_SPEC_SOURCE", f"{where} 缺少 source_id"))
            continue
        if sid in seen_sources:
            issues.append(_issue("E_DUPLICATE_SOURCE_ID", f"重复 source_id {sid}"))
        seen_sources.add(sid)
        duration = src.get("duration")
        fps = src.get("fps")
        if not _num(duration) or float(duration) <= 0:
            issues.append(_issue("E_SHOT_SPEC_SOURCE", f"{sid} duration 无效"))
            continue
        if not _num(fps) or float(fps) <= 0:
            issues.append(_issue("E_SHOT_SPEC_SOURCE", f"{sid} fps 无效"))
        if not isinstance(src.get("file"), str) or not src["file"].strip():
            issues.append(_issue("E_SHOT_SPEC_SOURCE", f"{sid} 缺少 file"))
        if not isinstance(src.get("sha256"), str) or len(src.get("sha256", "")) != 64:
            issues.append(_issue("E_SHOT_SPEC_SOURCE", f"{sid} sha256 无效"))
        shots = src.get("shots")
        if not isinstance(shots, list) or not shots:
            issues.append(_issue("E_SHOT_SPEC_SHOTS", f"{sid} shots 必须为非空数组"))
            continue
        seen_shots: set[str] = set()
        cursor = 0.0
        for hi, shot in enumerate(shots, 1):
            hwhere = f"{sid}.shots[{hi}]"
            if not isinstance(shot, dict):
                issues.append(_issue("E_SHOT_SPEC_SHOT", f"{hwhere} 必须是对象"))
                continue
            hid = shot.get("shot_id")
            if not isinstance(hid, str) or not hid.strip():
                issues.append(_issue("E_SHOT_SPEC_SHOT", f"{hwhere} 缺少 shot_id"))
            elif hid in seen_shots:
                issues.append(_issue("E_DUPLICATE_SHOT_ID", f"重复 shot_id {hid}"))
            else:
                seen_shots.add(hid)
            start, end = shot.get("start"), shot.get("end")
            if not _num(start) or not _num(end) or float(start) < 0 or float(end) <= float(start):
                issues.append(_issue("E_SHOT_WINDOW_INVALID", f"{hwhere} start/end 无效"))
                continue
            if float(start) < cursor - TOL:
                issues.append(_issue("E_SHOT_OVERLAP", f"{hwhere} 与上一镜头重叠或倒序"))
            elif abs(float(start) - cursor) > TOL:
                issues.append(_issue("E_SHOT_GAP", f"{hwhere} 与上一镜头之间有空洞：上一镜头止于 {cursor:g}s，本镜头起于 {start:g}s"))
            if float(end) > float(duration) + TOL:
                issues.append(_issue("E_SHOT_BEYOND_SOURCE", f"{hwhere} end={end} 超出源时长 {duration}"))
            if shot.get("kind") not in ("continuous_take", "normal", "micro_cut"):
                issues.append(_issue("E_SHOT_KIND_INVALID", f"{hwhere} kind 无效"))
            cursor = float(end)
        if not issues and abs(cursor - float(duration)) > TOL:
            issues.append(_issue("E_SHOT_COVERAGE", f"{sid} 镜头表止于 {cursor:g}s，未覆盖完整源时长 {duration:g}s"))
    return issues


def source_file_issues(root: Path, spec: dict) -> list[dict]:
    """Source fingerprint must match the file on disk when the file is present."""
    issues = []
    for src in spec.get("sources") or []:
        if not isinstance(src, dict) or not isinstance(src.get("file"), str):
            continue
        path = (root / src["file"]).resolve()
        if not path.is_file():
            issues.append(_issue("E_SOURCE_FILE_MISSING", f"{src.get('source_id')}: 找不到源文件 {src['file']}"))
            continue
        actual = _sha256(path)
        if actual != src.get("sha256"):
            issues.append(_issue("E_SOURCE_FILE_CHANGED",
                                 f"{src.get('source_id')}: 源文件指纹与分析时不一致（{actual[:12]} != {str(src.get('sha256'))[:12]}）",
                                 actual=actual, expected=src.get("sha256")))
    return issues


def _overlaps(shots: list[dict], start: float, end: float) -> list[dict]:
    out = []
    for shot in shots:
        s, e = float(shot["start"]), float(shot["end"])
        if min(end, e) - max(start, s) > TOL:
            out.append(shot)
    return out


def transfer_issues(spec: dict, transfer: dict) -> list[dict]:
    """Validate a transfer-plan execution split against the source shot spec."""
    issues: list[dict] = []
    if not isinstance(transfer, dict):
        return [_issue("E_TRANSFER_INVALID", "transfer-plan 必须是对象")]
    policy = spec.get("authority_policy") or {}
    mode = spec.get("mode")
    sources = {s["source_id"]: s for s in spec.get("sources") or [] if isinstance(s, dict) and s.get("source_id")}
    segs = transfer.get("segments")
    if not isinstance(segs, list) or not segs:
        return [_issue("E_TRANSFER_INVALID", "transfer-plan 缺少 segments")]

    by_source: dict[str, list[dict]] = {sid: [] for sid in sources}
    for idx, seg in enumerate(segs, 1):
        if not isinstance(seg, dict):
            issues.append(_issue("E_TRANSFER_INVALID", f"segments[{idx}] 必须是对象"))
            continue
        sid = seg.get("source")
        if sid not in sources:
            issues.append(_issue("E_UNKNOWN_SOURCE", f"{seg.get('id')}: source {sid!r} 不在 shot-spec 中"))
            continue
        start, end = seg.get("start"), seg.get("end")
        if not _num(start) or not _num(end) or float(end) <= float(start):
            issues.append(_issue("E_TRANSFER_WINDOW", f"{seg.get('id')}: start/end 无效"))
            continue
        by_source[sid].append({"seg": seg, "start": float(start), "end": float(end), "index": idx})

    preserve_timeline = (mode in ("faithful_remake", "motion_transfer")
                         and policy.get("timeline") != "creative")
    preserve_cuts = (mode in ("faithful_remake", "motion_transfer")
                     and policy.get("cuts") == "preserve")
    allow_shorten = bool(policy.get("allow_shorten"))

    for sid, src in sources.items():
        shots = sorted(src.get("shots") or [], key=lambda x: float(x["start"]))
        duration = float(src["duration"])
        rows = sorted(by_source.get(sid) or [], key=lambda r: (r["start"], r["end"]))
        if not rows:
            if preserve_timeline and not allow_shorten:
                issues.append(_issue("E_SOURCE_NOT_COVERED", f"{sid}: transfer-plan 没有任何执行段覆盖该源片"))
            continue
        # no overlap, ordered; full coverage unless shortening is explicitly allowed
        cursor = 0.0
        for r in rows:
            seg = r["seg"]
            sid_seg = seg.get("id")
            if r["start"] < cursor - TOL:
                issues.append(_issue("E_SEGMENT_OVERLAP", f"{sid_seg}: 与上一段重叠或倒序（{r['start']:g} < {cursor:g}）"))
            elif abs(r["start"] - cursor) > TOL:
                if preserve_timeline and not allow_shorten:
                    issues.append(_issue("E_SOURCE_GAP", f"{sid_seg}: {sid} 在 {cursor:g}–{r['start']:g}s 存在未授权空洞"))
                elif preserve_timeline and allow_shorten:
                    # allowed only when the gap is explicitly listed in authorised changes
                    changes = " ".join(str(x) for x in (policy.get("authorized_changes") or []))
                    if f"{sid}:" not in changes:
                        issues.append(_issue("E_UNAUTHORIZED_SHORTEN", f"{sid_seg}: {sid} 缺少授权缩短记录"))
            cursor = r["end"] if r["end"] > cursor else cursor
        if preserve_timeline and not allow_shorten:
            if rows[0]["start"] > TOL:
                issues.append(_issue("E_SOURCE_NOT_COVERED", f"{sid}: 从 0s 开始即遗漏 {rows[0]['start']:g}s"))
            if abs(cursor - duration) > TOL:
                issues.append(_issue("E_SOURCE_COVERAGE", f"{sid}: 执行段只覆盖到 {cursor:g}s，源总时长 {duration:g}s；未授权不得缩短/遗漏"))
        elif preserve_timeline and allow_shorten:
            changes = " ".join(str(x) for x in (policy.get("authorized_changes") or []))
            shortened = rows[0]["start"] > TOL or abs(cursor - duration) > TOL
            if shortened and f"{sid}:" not in changes:
                issues.append(_issue("E_UNAUTHORIZED_SHORTEN",
                                     f"{sid}: allow_shorten=true 但 authorized_changes 未记录 {sid}: 的明确授权"))

        # shot-boundary rules
        for r in rows:
            seg = r["seg"]
            sid_seg = seg.get("id")
            overlaps = _overlaps(shots, r["start"], r["end"])
            if not overlaps:
                issues.append(_issue("E_SEGMENT_NO_SOURCE_SHOT", f"{sid_seg}: 未落在任何源镜头内"))
                continue
            if len(overlaps) > 1:
                # allowed only when every overlapped shot is a micro_cut and the
                # segment covers each entire micro shot exactly (fast-cut group)
                all_micro = all(s.get("kind") == "micro_cut" for s in overlaps)
                exact = (abs(r["start"] - float(overlaps[0]["start"])) <= TOL
                         and abs(r["end"] - float(overlaps[-1]["end"])) <= TOL)
                if not (all_micro and exact):
                    ids = ", ".join(str(s.get("shot_id")) for s in overlaps)
                    issues.append(_issue("E_MULTI_SHOT_SEGMENT",
                                         f"{sid_seg}: 一个执行段跨过多个源镜头（{ids}）；只有相邻 micro_cut 可合并为快切组，不得把正常镜头/动作塞进同一段",
                                         segment=sid_seg, shots=[s.get("shot_id") for s in overlaps]))
                continue
            shot = overlaps[0]
            s0, s1 = float(shot["start"]), float(shot["end"])
            kind = shot.get("kind")
            # crossing a boundary partially: segment starts/ends outside the one shot it should be in
            if r["start"] < s0 - TOL or r["end"] > s1 + TOL:
                issues.append(_issue("E_SHOT_BOUNDARY_BROKEN",
                                     f"{sid_seg}: 与源镜头 {shot.get('shot_id')} 的边界不对齐（段 {r['start']:g}–{r['end']:g}，镜头 {s0:g}–{s1:g}）",
                                     segment=sid_seg, shot=shot.get("shot_id")))
            # splitting a normal shot into multiple segments is not a faithful free choice
            if kind == "normal" and preserve_cuts:
                if r["start"] > s0 + TOL or r["end"] < s1 - TOL:
                    issues.append(_issue("E_NORMAL_SHOT_SPLIT",
                                         f"{sid_seg}: 拆分普通源镜头 {shot.get('shot_id')}（{s0:g}–{s1:g}）；忠实翻拍默认普通镜头独立完整生成",
                                         segment=sid_seg, shot=shot.get("shot_id")))

        # continuous take windows: adjacent execution windows inside one shot
        # must be bridged continuously, not declared as hard cuts.
        if preserve_cuts:
            for prev, nxt in zip(rows, rows[1:]):
                if abs(prev["end"] - nxt["start"]) > TOL:
                    continue
                shared = _overlaps(shots, prev["end"] - TOL, nxt["start"] + TOL)
                shared = [s for s in shared
                          if abs(float(s["start"]) - prev["end"]) > TOL
                          and abs(float(s["end"]) - nxt["start"]) > TOL]
                if shared and shared[0].get("kind") == "continuous_take":
                    gs = prev["seg"].get("generation_strategy") or {}
                    bridge = gs.get("motion_bridge")
                    if bridge in ("cut", "dissolve"):
                        issues.append(_issue("E_CONTINUOUS_TAKE_FAKE_CUT",
                                             f"{prev['seg'].get('id')}→{nxt['seg'].get('id')}: 它们属于同一连续长镜 {shared[0].get('shot_id')}，但执行段声明 motion_bridge={bridge!r}；不得伪造硬切",
                                             shot=shared[0].get("shot_id"), bridge=bridge))
    return issues


def load_shot_spec(root: Path) -> tuple[dict | None, list[dict]]:
    path = Path(root) / SPEC_REL
    if not path.is_file():
        return None, []
    try:
        spec = _load_json(path)
    except (OSError, ValueError) as exc:
        return None, [_issue("E_SHOT_SPEC_UNREADABLE", f"无法读取 {SPEC_REL}: {exc}")]
    issues = spec_issues(spec)
    if issues:
        return spec, issues
    return spec, source_file_issues(Path(root), spec)


def validate_project(root: Path, transfer: dict | None = None) -> list[dict]:
    """Validate shot-spec (if present) and transfer-plan against it."""
    spec, issues = load_shot_spec(root)
    if spec is None or issues:
        return issues
    if transfer is None:
        tp = Path(root) / "master/transfer-plan.json"
        if tp.is_file():
            try:
                transfer = _load_json(tp)
            except (OSError, ValueError) as exc:
                return [_issue("E_TRANSFER_UNREADABLE", f"无法读取 transfer-plan: {exc}", path="master/transfer-plan.json")]
    if transfer is not None:
        issues.extend(transfer_issues(spec, transfer))
    return issues


def coverage_report(spec: dict, transfer: dict) -> dict:
    """Deterministic source→execution coverage map (for inspection/compilation)."""
    sources_out = []
    for src in spec.get("sources") or []:
        sid = src.get("source_id")
        rows = []
        for seg in (transfer.get("segments") or []):
            if isinstance(seg, dict) and seg.get("source") == sid:
                rows.append({
                    "segment_id": seg.get("id"),
                    "start": float(seg["start"]),
                    "end": float(seg["end"]),
                    "shots": [s.get("shot_id") for s in _overlaps(src.get("shots") or [], float(seg["start"]), float(seg["end"]))],
                })
        rows.sort(key=lambda r: (r["start"], r["end"]))
        sources_out.append({
            "source_id": sid,
            "duration": float(src["duration"]),
            "shots": [{"shot_id": s.get("shot_id"), "start": float(s["start"]), "end": float(s["end"]), "kind": s.get("kind")}
                      for s in src.get("shots") or []],
            "segments": rows,
            "covered_seconds": round(sum(max(0.0, r["end"] - r["start"]) for r in rows), 6),
        })
    return {"schema_version": "source-coverage/v1", "sources": sources_out}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="校验源镜头时间轴与执行分段（shot-spec/v1）")
    ap.add_argument("action", choices=["check", "coverage"])
    ap.add_argument("--project", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        root = args.project.resolve()
        spec, issues = load_shot_spec(root)
        if spec is None:
            print(json.dumps({"ok": False, "issues": [{"code": "E_SHOT_SPEC_MISSING",
                                                        "reason": f"未找到 {SPEC_REL}"}]}, ensure_ascii=False, indent=2))
            return 1
        if not issues:
            tp = root / "master/transfer-plan.json"
            transfer = _load_json(tp) if tp.is_file() else None
            if transfer is not None:
                issues = transfer_issues(spec, transfer)
            if args.action == "coverage" and transfer is not None:
                print(json.dumps(coverage_report(spec, transfer), ensure_ascii=False, indent=2))
                return 0 if not issues else 2
        print(json.dumps({"ok": not issues, "issues": issues}, ensure_ascii=False, indent=2))
        return 0 if not issues else 2
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"ok": False, "issues": [{"code": "E_SOURCE_TIMELINE", "reason": str(exc)}]},
                         ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())