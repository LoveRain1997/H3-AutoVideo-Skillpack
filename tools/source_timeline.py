# -*- coding: utf-8 -*-
"""Source-driven timeline contract and integrity checks.

``task/shot-spec.json`` is the single source-side authority for source-driven
projects.  It records what the source actually contains (shots, hard cuts,
continuous takes, micro cuts) and what the user authorised the director to
change.  Director plans (``master/transfer-plan.json``) are authored inputs:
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
TRANSFER_REL = "master/transfer-plan.json"
PLAN_REL = "task/execution-plan.json"
LOCK_REL = "task/source-plan-lock.json"
TOL = 1e-6  # compare source intervals before rounding the delivery clock

_MODE_RULES = {
    "faithful_remake": {
        "timeline": ("preserve", "source_with_authorized_changes"),
        "cuts": ("preserve",),
        "camera": ("preserve",),
        "action": ("preserve",),
        "allow_add_cuts": False,
        "allow_drop_actions": False,
    },
    "motion_transfer": {
        "timeline": ("preserve", "source_with_authorized_changes"),
        "cuts": ("preserve", "may_replan"),
        "camera": ("preserve", "may_redesign"),
        "action": ("preserve", "core_preserve"),
        "allow_drop_actions": False,
    },
    "creative_adaptation": {},
}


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


def permission_issues(spec) -> list[dict]:
    """Mode -> policy permission matrix (faithful/motion/creative cannot overreach)."""
    if not isinstance(spec, dict):
        return []
    mode = spec.get("mode")
    rules = _MODE_RULES.get(mode) if isinstance(mode, str) else None
    policy = spec.get("authority_policy")
    if not rules or not isinstance(policy, dict):
        return []
    issues = []
    if mode == "motion_transfer" and policy.get("cuts") == "preserve" and policy.get("allow_add_cuts"):
        issues.append(_issue("E_MODE_POLICY_CONFLICT", "保留原切点与新增切点冲突；重剪需选择 cuts=may_replan"))
    for key, allowed in rules.items():
        if key.startswith("allow_"):
            if policy.get(key) is True:
                issues.append(_issue("E_MODE_POLICY_CONFLICT",
                                     f"mode={mode} 不允许 authority_policy.{key}=true"))
        elif policy.get(key) not in allowed:
            issues.append(_issue("E_MODE_POLICY_CONFLICT",
                                 f"mode={mode} 不允许 authority_policy.{key}={policy.get(key)!r}（允许：{', '.join(allowed)}）"))
    return issues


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
    changes = policy.get("authorized_changes", [])
    if not isinstance(changes, list) or any(not isinstance(row, str) for row in changes):
        issues.append(_issue("E_AUTHORITY_POLICY_INVALID", "authorized_changes 必须为字符串数组"))
    issues.extend(permission_issues(spec))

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
        seen_phrases: set[str] = set()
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
            phrases = shot.get("motion_phrases")
            if phrases is not None:
                if not isinstance(phrases, list):
                    issues.append(_issue("E_MOTION_PHRASE_INVALID", f"{hwhere} motion_phrases 必须是数组"))
                else:
                    for pi, phrase in enumerate(phrases, 1):
                        pwhere = f"{hwhere}.motion_phrases[{pi}]"
                        if not isinstance(phrase, dict):
                            issues.append(_issue("E_MOTION_PHRASE_INVALID", f"{pwhere} 必须是对象"))
                            continue
                        pid = phrase.get("phrase_id")
                        if not isinstance(pid, str) or not pid.strip():
                            issues.append(_issue("E_MOTION_PHRASE_INVALID", f"{pwhere} 缺少 phrase_id"))
                        elif pid in seen_phrases:
                            issues.append(_issue("E_MOTION_PHRASE_INVALID", f"{pwhere} 重复 phrase_id {pid}"))
                        else:
                            seen_phrases.add(pid)
                        if phrase.get("kind") not in ("body_motion", "spatial_displacement", "camera_motion"):
                            issues.append(_issue("E_MOTION_PHRASE_INVALID",
                                                 f"{pwhere} kind 必须为 body_motion / spatial_displacement / camera_motion"))
                        ps, pe = phrase.get("start"), phrase.get("end")
                        if not _num(ps) or not _num(pe) or float(pe) <= float(ps):
                            issues.append(_issue("E_MOTION_PHRASE_INVALID", f"{pwhere} start/end 无效"))
                        elif (float(ps) < float(start) - TOL or float(pe) > float(end) + TOL):
                            issues.append(_issue("E_MOTION_PHRASE_INVALID",
                                                 f"{pwhere} 时间窗 {ps}–{pe} 超出所在镜头 {start}–{end}"))
            cursor = float(end)
        if abs(cursor - float(duration)) > TOL:
            issues.append(_issue("E_SHOT_COVERAGE", f"{sid} 镜头表止于 {cursor:g}s，未覆盖完整源时长 {duration:g}s"))
    return issues


def source_file_issues(root: Path, spec: dict) -> list[dict]:
    """Source fingerprint must match the file on disk when the file is present."""
    issues = []
    sequence = root / "master/motion-sequence.json"
    if sequence.is_file():
        try:
            doc = _load_json(sequence)
            facts = doc.get("sources") if isinstance(doc, dict) else None
        except (OSError, ValueError):
            facts = None
        if not isinstance(facts, list) or not all(isinstance(row, dict) for row in facts):
            return [_issue("E_SOURCE_FACTS", "无法核对 master/motion-sequence.json 的 sources")]
        sources = spec["sources"]
        if [s["source_id"] for s in sources] != [f.get("id") for f in facts]:
            issues.append(_issue("E_SOURCE_FACTS", "shot-spec 源片清单与 motion-sequence.sources 不一致，核对顺序及遗漏"))
        for src, fact in zip(sources, facts):
            if (fact.get("sha256") != src["sha256"] or not _num(fact.get("duration_seconds"))
                    or abs(fact["duration_seconds"] - src["duration"]) > TOL
                    or not _num(fact.get("fps")) or abs(fact["fps"] - src["fps"]) > TOL):
                issues.append(_issue("E_SOURCE_FACTS", f"{src['source_id']} 指纹、时长或帧率与 motion-sequence 不符"))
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


_ENGINE_CONTINUATIONS = {
    "cf": {"addguide_chain", "tail_frame_chain", "prompt_state_chain"},
    "tela": {"windowed_long_video", "tail_frame_chain", "prompt_state_chain"},
}


def continuation_issues(spec: dict, transfer: dict) -> list[dict]:
    """Continuous takes split across Jobs need an explicit engine-compatible handoff."""
    issues = []
    engine = str(((transfer.get("engine") or {}).get("name") if isinstance(transfer.get("engine"), dict) else "") or "").lower()
    supported = _ENGINE_CONTINUATIONS.get(engine, set())
    sources = {s["source_id"]: s for s in spec.get("sources") or []
               if isinstance(s, dict) and s.get("source_id")}
    policy = spec.get("authority_policy") or {}
    recut = policy.get("cuts") != "preserve" and policy.get("allow_add_cuts") is True
    segments = transfer.get("segments") or []
    for _pseg, _nseg in zip(segments, segments[1:]):
        if not isinstance(_pseg, dict) or not isinstance(_nseg, dict):
            continue
        sid = _pseg.get("source")
        pe, ns = _pseg.get("end"), _nseg.get("start")
        if (not isinstance(sid, str) or sid not in sources or sid != _nseg.get("source") or not _num(pe)
                or not _num(ns) or abs(pe - ns) > TOL):
            continue
        shot = next((s for s in sources[sid]["shots"]
                     if s["start"] + TOL < pe < s["end"] - TOL), None)
        if not shot:
            continue
        gs = _pseg.get("generation_strategy") or {}
        if not isinstance(gs, dict):
            gs = {}
        bridge = gs.get("motion_bridge")
        if recut and bridge in ("cut", "dissolve"):
            continue
        if shot["kind"] != "continuous_take" and policy.get("cuts") == "preserve":
            continue
        shot_id = shot["shot_id"]
        if bridge != "chain":
            code = "E_CONTINUOUS_TAKE_FAKE_CUT" if bridge in ("cut", "dissolve") else "E_CONTINUATION_NOT_DECLARED"
            issues.append(_issue(code, f"{_pseg.get('id')}→{_nseg.get('id')}: {shot_id} 镜内分段必须声明 chain 与续接方式"))
            continue
        cont = gs.get("continuation")
        prev_id = _pseg.get("id")
        if not isinstance(cont, dict) or not cont.get("mechanism"):
            issues.append(_issue("E_CONTINUATION_NOT_DECLARED",
                                 f"{prev_id}: 连续长镜 {shot_id} 声明 motion_bridge=chain，但未声明 generation_strategy.continuation.mechanism",
                                 segment=prev_id, shot=shot_id))
            continue
        mech = cont.get("mechanism")
        if supported and mech not in supported:
            issues.append(_issue("E_CONTINUATION_INCOMPATIBLE",
                                 f"{prev_id}: 引擎 {engine} 不支持 continuation.mechanism={mech!r}（可用：{', '.join(sorted(supported))}）",
                                 segment=prev_id, shot=shot_id, mechanism=mech))
        if mech == "addguide_chain" and cont.get("handoff_frames") != 22:
            issues.append(_issue("E_CONTINUATION_HANDOFF_FRAMES",
                                 f"{prev_id}: addguide_chain 的 handoff_frames 必须为 22（源尾 22 帧复刻并在合并时裁头）",
                                 segment=prev_id, shot=shot_id))
    return issues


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
    source_order = {sid: i for i, sid in enumerate(sources)}
    previous = -1
    seen = set()
    for idx, seg in enumerate(segs, 1):
        if not isinstance(seg, dict):
            issues.append(_issue("E_TRANSFER_INVALID", f"segments[{idx}] 必须是对象"))
            continue
        sid = seg.get("source")
        if not isinstance(sid, str) or sid not in sources:
            issues.append(_issue("E_UNKNOWN_SOURCE", f"{seg.get('id')}: source {sid!r} 不在 shot-spec 中"))
            continue
        start, end = seg.get("start"), seg.get("end")
        if not _num(start) or not _num(end) or float(end) <= float(start):
            issues.append(_issue("E_TRANSFER_WINDOW", f"{seg.get('id')}: start/end 无效"))
            continue
        jid = seg.get("id")
        if not isinstance(jid, str) or not jid.strip() or jid in seen:
            issues.append(_issue("E_DUPLICATE_SEGMENT_ID", f"非法或重复的 Job ID: {jid!r}"))
        else:
            seen.add(jid)
        if policy.get("timeline") != "creative" and source_order[sid] < previous:
            issues.append(_issue("E_SOURCE_ORDER", f"{jid}: 源片顺序与 shot-spec 不符"))
        previous = source_order[sid]
        if start < 0 or end > sources[sid]["duration"] + TOL:
            issues.append(_issue("E_TRANSFER_WINDOW", f"{jid}: 超出 {sid} 允许范围"))
        by_source[sid].append({"seg": seg, "start": float(start), "end": float(end), "index": idx})

    preserve_timeline = (mode in ("faithful_remake", "motion_transfer")
                         and policy.get("timeline") != "creative")
    preserve_cuts = (mode in ("faithful_remake", "motion_transfer")
                     and policy.get("cuts") == "preserve")
    allow_shorten = bool(policy.get("allow_shorten"))

    for sid, src in sources.items():
        shots = sorted(src.get("shots") or [], key=lambda x: float(x["start"]))
        duration = float(src["duration"])
        rows = by_source[sid]  # validate the actual playback order, never a sorted copy
        authorized = allow_shorten and any(
            isinstance(item, str) and item.startswith(sid + ":") and item[len(sid)+1:].strip()
            for item in policy.get("authorized_changes") or [])
        if not rows:
            if preserve_timeline and not authorized:
                issues.append(_issue("E_UNAUTHORIZED_SHORTEN" if allow_shorten else "E_SOURCE_NOT_COVERED",
                                     f"{sid}: 整部源片缺失且没有对应的省略授权"))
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
                elif preserve_timeline and not authorized:
                    issues.append(_issue("E_UNAUTHORIZED_SHORTEN", f"{sid_seg}: {sid} 缺少授权缩短记录"))
            cursor = r["end"] if r["end"] > cursor else cursor
        if preserve_timeline and not allow_shorten:
            if rows[0]["start"] > TOL:
                issues.append(_issue("E_SOURCE_NOT_COVERED", f"{sid}: 从 0s 开始即遗漏 {rows[0]['start']:g}s"))
            if abs(cursor - duration) > TOL:
                issues.append(_issue("E_SOURCE_COVERAGE", f"{sid}: 执行段只覆盖到 {cursor:g}s，源总时长 {duration:g}s；未授权不得缩短/遗漏"))
        elif preserve_timeline and allow_shorten:
            if abs(cursor - duration) > TOL and not authorized:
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
            if not preserve_cuts:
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
            if kind in ("normal", "micro_cut"):
                if r["start"] > s0 + TOL or r["end"] < s1 - TOL:
                    issues.append(_issue("E_NORMAL_SHOT_SPLIT",
                                         f"{sid_seg}: 拆分普通源镜头 {shot.get('shot_id')}（{s0:g}–{s1:g}）；忠实翻拍默认普通镜头独立完整生成",
                                         segment=sid_seg, shot=shot.get("shot_id")))

    issues.extend(continuation_issues(spec, transfer))
    return issues


def _r(value: float) -> float:
    return round(float(value), 6)


def _json_sha(doc) -> str:
    data = json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _file_sha_norm(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def prompt_file_issues(root: Path, transfer: dict) -> list[dict]:
    """Every execution segment must bind an existing, non-empty prompt file."""
    issues = []
    root = Path(root)
    seen = set()
    for seg in transfer.get("segments") or []:
        if not isinstance(seg, dict):
            continue
        seg_id = seg.get("id")
        pf = seg.get("prompt_file")
        if not isinstance(pf, str) or not pf.strip():
            issues.append(_issue("E_JOB_PROMPT_MISSING", f"{seg_id}: 缺少 prompt_file 绑定",
                                 path=TRANSFER_REL, segment=seg_id))
            continue
        path = (root / pf).resolve()
        if not path.is_relative_to(root.resolve() / "prompts") or path.suffix.lower() != ".md":
            issues.append(_issue("E_JOB_PROMPT_PATH", f"{seg_id}: 提示词须在工程 prompts 内", path=TRANSFER_REL))
        elif path in seen:
            issues.append(_issue("E_JOB_PROMPT_DUPLICATE", f"{seg_id}: 重复绑定 {pf}", path=TRANSFER_REL))
        elif not path.is_file():
            issues.append(_issue("E_JOB_PROMPT_MISSING", f"{seg_id}: 找不到提示词文件 {pf}",
                                 path=pf, segment=seg_id))
        elif not path.read_text(encoding="utf-8-sig", errors="replace").strip():
            issues.append(_issue("E_JOB_PROMPT_EMPTY", f"{seg_id}: 提示词文件为空 {pf}",
                                 path=pf, segment=seg_id))
        seen.add(path)
    return issues


def _derive_materials(root: Path | None, job_id: str) -> list[dict]:
    """Derive per-Job reference materials from task/reference-map.json."""
    if root is None:
        return []
    rm_path = Path(root) / "task/reference-map.json"
    if not rm_path.is_file():
        return []
    try:
        rm = _load_json(rm_path)
    except (OSError, ValueError):
        return []
    refs = rm.get("references") if isinstance(rm, dict) else None
    if not isinstance(refs, list):
        return []
    out = []
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        scopes = ref.get("scopes")
        if isinstance(scopes, list) and scopes and job_id not in scopes and "*" not in scopes:
            continue
        file_rel = ref.get("file")
        digest = None
        if isinstance(file_rel, str) and file_rel:
            fp = Path(root) / file_rel
            if fp.is_file():
                digest = _sha256(fp)
        out.append({
            "ref_id": ref.get("id"),
            "slot": ref.get("slot"),
            "picture": ref.get("picture"),
            "file": file_rel,
            "sha256": digest,
            "roles": ref.get("role") or ref.get("roles") or [],
        })
    return out


def compile_execution_plan(spec: dict, transfer: dict, root: Path | None = None) -> dict:
    """Compile deterministic Generation Job + EDL placements from source shots.

    Source shots remain the authoritative identity; jobs are derived execution
    windows.  No creative decision is made here.
    """
    sources = {}
    for src in spec.get("sources") or []:
        shots = sorted(src.get("shots") or [], key=lambda s: float(s["start"]))
        sources[src["source_id"]] = {"src": src, "shots": shots}

    raw_segs = [s for s in (transfer.get("segments") or []) if isinstance(s, dict)]
    out_fps = float((transfer.get("output") or {}).get("fps") or 24)
    jobs = []
    timeline_cursor = 0.0
    for idx, seg in enumerate(raw_segs, 1):
        sid = seg.get("source")
        start, end = float(seg["start"]), float(seg["end"])
        src = sources.get(sid)
        src_fps = float(src["src"].get("fps") or out_fps) if src and src["src"].get("fps") else out_fps
        overlaps = _overlaps(src["shots"], start, end) if src else []
        sec = _r(end - start)
        t0_frame = int(round(timeline_cursor * out_fps))
        t1_frame = int(round((timeline_cursor + sec) * out_fps))
        row = {
            "job_id": str(seg.get("id")),
            "job_index": idx,
            "source": sid,
            "source_start": _r(start),
            "source_end": _r(end),
            "source_start_frame": int(round(start * src_fps)),
            "source_end_frame": int(round(end * src_fps)),
            "duration": sec,
            "timeline_start": _r(timeline_cursor),
            "timeline_end": _r(timeline_cursor + sec),
            "timeline_start_frame": t0_frame,
            "timeline_end_frame": t1_frame,
            "frame_count": max(0, t1_frame - t0_frame),
            "prompt_file": seg.get("prompt_file"),
            "prompt_sha256": (_file_sha_norm(Path(root) / seg["prompt_file"])
                              if root is not None and isinstance(seg.get("prompt_file"), str)
                              and (Path(root) / seg["prompt_file"]).is_file() else None),
            "generation_strategy": seg.get("generation_strategy"),
            "continuation": (seg.get("generation_strategy") or {}).get("continuation")
                            if isinstance(seg.get("generation_strategy"), dict) else None,
            "materials": _derive_materials(root, str(seg.get("id"))),
        }
        preserve = (spec.get("authority_policy") or {}).get("cuts") == "preserve"
        if not preserve:
            row["generation_unit"] = "director_recut"
        elif len(overlaps) > 1 and all(s.get("kind") == "micro_cut" for s in overlaps):
            row["generation_unit"] = "grouped_micro_cut"
        elif overlaps and overlaps[0].get("kind") == "continuous_take":
            s0, s1 = float(overlaps[0]["start"]), float(overlaps[0]["end"])
            row["generation_unit"] = ("single_shot"
                                      if abs(start - s0) <= TOL and abs(end - s1) <= TOL
                                      else "continuous_window")
        else:
            row["generation_unit"] = "single_shot"
        row["source_shots"] = []
        for shot in overlaps:
            s0, s1 = float(shot["start"]), float(shot["end"])
            ls = max(start, s0)
            le = min(end, s1)
            full = abs(ls - s0) <= TOL and abs(le - s1) <= TOL
            row["source_shots"].append({
                "shot_id": shot.get("shot_id"),
                "kind": shot.get("kind"),
                "source_start": _r(s0),
                "source_end": _r(s1),
                "local_start": _r(ls - start),
                "local_end": _r(le - start),
                "coverage": "full" if full else "window",
                **{k: shot[k] for k in ("evidence", "confidence") if k in shot},
            })
        row["internal_cuts"] = []
        if preserve and len(overlaps) > 1:
            ordered = sorted(overlaps, key=lambda s: float(s["start"]))
            for before, after in zip(ordered, ordered[1:]):
                cut_time = float(before["end"])
                local = max(0.0, cut_time - start)
                row["internal_cuts"].append({
                    "shot_id_before": before.get("shot_id"),
                    "shot_id_after": after.get("shot_id"),
                    "source_time": _r(cut_time),
                    "local_time": _r(local),
                    "local_frame": round((timeline_cursor + local) * out_fps) - t0_frame,
                })
        row["motion_phrases"] = []
        for shot in overlaps:
            for phrase in shot.get("motion_phrases") or []:
                if not isinstance(phrase, dict):
                    continue
                ps, pe = float(phrase["start"]), float(phrase["end"])
                ls, le = max(start, ps), min(end, pe)
                if le - ls <= TOL:
                    continue
                row["motion_phrases"].append({
                    "phrase_id": phrase.get("phrase_id"),
                    **{k: phrase[k] for k in ("description", "confidence") if k in phrase},
                    "kind": phrase.get("kind"),
                    "source_shot": shot.get("shot_id"),
                    "source_start": _r(ps),
                    "source_end": _r(pe),
                    "local_start": _r(ls - start),
                    "local_end": _r(le - start),
                })
        jobs.append(row)
        timeline_cursor += sec

    # continuation links between adjacent jobs that touch inside the same source
    for prev, nxt in zip(jobs, jobs[1:]):
        if prev["source"] != nxt["source"]:
            continue
        if abs(prev["source_end"] - nxt["source_start"]) > TOL:
            continue
        gs = prev.get("generation_strategy") or {}
        bridge = gs.get("motion_bridge") if isinstance(gs, dict) else None
        prev["next_job"] = nxt["job_id"]
        nxt["previous_job"] = prev["job_id"]
        prev["next_bridge"] = bridge

    # source shot -> timeline fragments
    shots_out = []
    for sid, item in sources.items():
        for shot in item["shots"]:
            s0, s1 = float(shot["start"]), float(shot["end"])
            fragments = []
            for job in jobs:
                if job["source"] != sid:
                    continue
                for fs in job["source_shots"]:
                    if fs["shot_id"] != shot["shot_id"]:
                        continue
                    fragments.append({
                        "job_id": job["job_id"],
                        "source_start": _r(job["source_start"] + fs["local_start"]),
                        "source_end": _r(job["source_start"] + fs["local_end"]),
                        "timeline_start": _r(job["timeline_start"] + fs["local_start"]),
                        "timeline_end": _r(job["timeline_start"] + fs["local_end"]),
                        "grouped_with": [x["shot_id"] for x in job["source_shots"] if x is not fs],
                    })
            complete = bool(fragments) and abs(fragments[0]["source_start"] - s0) <= TOL and (
                abs(fragments[-1]["source_end"] - s1) <= TOL and all(
                    abs(a["source_end"] - b["source_start"]) <= TOL for a, b in zip(fragments, fragments[1:])))
            shots_out.append({
                "shot_id": shot.get("shot_id"),
                "source": sid,
                "kind": shot.get("kind"),
                "source_start": _r(s0),
                "source_end": _r(s1),
                "fragments": fragments,
                "complete": complete,
            })

    edl = [{
        "order": job["job_index"],
        "job_id": job["job_id"],
        "timeline_start": job["timeline_start"],
        "timeline_end": job["timeline_end"],
        "timeline_start_frame": job["timeline_start_frame"],
        "timeline_end_frame": job["timeline_end_frame"],
        "frame_count": job["frame_count"],
        "duration": job["duration"],
        "source": job["source"],
        "source_start": job["source_start"],
        "source_end": job["source_end"],
        "source_start_frame": job["source_start_frame"],
        "source_end_frame": job["source_end_frame"],
        "generation_unit": job["generation_unit"],
        "source_shots": [x["shot_id"] for x in job["source_shots"]],
        "internal_cuts": job.get("internal_cuts") or [],
    } for job in jobs]

    return {
        "schema_version": "execution-plan/v1",
        "source_spec": SPEC_REL,
        "transfer_plan": TRANSFER_REL,
        "mode": spec.get("mode"),
        "authority_policy": spec.get("authority_policy"),
        "sources": [{"source_id": sid, "file": item["src"].get("file"),
                     "sha256": item["src"].get("sha256"), "duration": item["src"].get("duration"),
                     "fps": item["src"].get("fps")} for sid, item in sources.items()],
        "shots": shots_out,
        "jobs": jobs,
        "edl": edl,
        "output_fps": out_fps,
        "total_duration": _r(timeline_cursor),
    }


def edl_issues(plan: dict) -> list[dict]:
    """Validate EDL frame placement is dense, ordered and matches total duration."""
    issues = []
    edl = plan.get("edl")
    if not isinstance(edl, list) or not edl:
        return [_issue("E_EDL_INVALID", "execution-plan 缺少 edl", path=PLAN_REL)]
    fps = float(plan.get("output_fps") or 24)
    prev_end = 0
    for i, row in enumerate(edl, 1):
        if not isinstance(row, dict):
            issues.append(_issue("E_EDL_INVALID", f"edl[{i}] 必须是对象", path=PLAN_REL))
            continue
        if row.get("order") != i:
            issues.append(_issue("E_EDL_ORDER", f"edl[{i}] order={row.get('order')!r}，应为 {i}", path=PLAN_REL))
        s, e = row.get("timeline_start_frame"), row.get("timeline_end_frame")
        if not isinstance(s, int) or not isinstance(e, int) or e <= s:
            issues.append(_issue("E_EDL_INVALID", f"edl[{i}] 帧边界无效：{s!r}–{e!r}", path=PLAN_REL))
            continue
        if s != prev_end:
            issues.append(_issue("E_EDL_GAP_OVERLAP",
                                 f"edl[{i}] {row.get('job_id')} 起始帧 {s} 与上一行结束帧 {prev_end} 不衔接",
                                 path=PLAN_REL))
        if row.get("frame_count") != e - s:
            issues.append(_issue("E_EDL_FRAME_COUNT",
                                 f"edl[{i}] {row.get('job_id')} frame_count={row.get('frame_count')} 与 {e - s} 不一致",
                                 path=PLAN_REL))
        previous_cut = 0
        for cut in row.get("internal_cuts") or []:
            lf = cut.get("local_frame")
            if not isinstance(lf, int) or lf <= previous_cut or lf >= (e - s):
                issues.append(_issue("E_EDL_INTERNAL_CUT",
                                     f"edl[{i}] {row.get('job_id')} 内部切点 local_frame={lf!r} 不在 (0, {e - s}) 内",
                                     path=PLAN_REL))
            else:
                previous_cut = lf
        prev_end = e
    expected = int(round(float(plan.get("total_duration") or 0) * fps))
    if prev_end != expected:
        issues.append(_issue("E_EDL_TOTAL_FRAMES",
                             f"edl 结束帧 {prev_end} 与总时长帧数 {expected} 不一致", path=PLAN_REL))
    return issues


def delivery_merge_issues(plan: dict, scene_ids: list[str], *, fps: float | None,
                          frames: int | None, seconds: float | None,
                          full_scope: bool = True, audio_seconds=None,
                          native_duration: bool = False) -> list[dict]:
    """Verify merged media against the source EDL.

    The source EDL is a source-reference plan.  Under Native Duration First the
    final picture may legitimately differ from its frame grid, so only order
    and decodability are checked; explicit legacy delivery still compares the
    retained frame clock with the EDL.
    """
    base = edl_issues(plan)
    if base or not full_scope:
        return base
    issues = []
    edl = plan.get("edl") or []
    expected_ids = [row.get("job_id") for row in edl]
    got_ids = [str(x) for x in (scene_ids or [])]
    if got_ids != expected_ids:
        issues.append(_issue("E_EDL_MERGE_ORDER",
                             f"合并段顺序 {got_ids} 与 EDL {expected_ids} 不一致", path=PLAN_REL))
        return issues
    expected_frames = int(edl[-1].get("timeline_end_frame"))
    expected_seconds = float(edl[-1].get("timeline_end"))
    plan_fps = float(plan.get("output_fps") or 24)
    if frames is None or fps is None:
        issues.append(_issue("E_EDL_MERGE_UNPROBED", "无法读取合并成片的帧数/帧率，不能核对 EDL", path=PLAN_REL))
        return issues
    if native_duration:
        return issues
    if abs(float(fps) - plan_fps) > 0.01:
        issues.append(_issue("E_EDL_MERGE_FPS",
                             f"合并成片 {fps:g}fps 与执行计划 {plan_fps:g}fps 不一致", path=PLAN_REL))
    if abs(int(frames) - expected_frames) > 1:
        issues.append(_issue("E_EDL_MERGE_FRAMES",
                             f"合并成片 {frames} 帧与 EDL 结束帧 {expected_frames} 不一致", path=PLAN_REL))
    if audio_seconds is not None:
        try:
            offset = abs(float(audio_seconds) - expected_seconds)
        except (ValueError, TypeError):
            offset = math.inf
        if not math.isfinite(offset) or offset > 1.5 / plan_fps:
            issues.append(_issue("E_EDL_MERGE_AUDIO", f"音轨时长 {audio_seconds!r}s 与 EDL {expected_seconds}s 不符", path=PLAN_REL))
    got_seconds = seconds if seconds is not None else (float(frames) / float(fps) if fps else None)
    if got_seconds is None or abs(float(got_seconds) - expected_seconds) > 1.5 / plan_fps:
        issues.append(_issue("E_EDL_MERGE_DURATION",
                             f"合并成片时长 {got_seconds!r}s 与 EDL 结束时间 {expected_seconds}s 不一致",
                             path=PLAN_REL))
    return issues


def build_lock(root: Path, spec: dict, transfer: dict, plan: dict) -> dict:
    """Stable hash lock binding source spec, transfer plan, prompts and plan."""
    inputs = {}
    for rel in (SPEC_REL, TRANSFER_REL, "master/motion-sequence.json", "task/motion-reference-policy.json"):
        path = Path(root) / rel
        if path.is_file():
            inputs[rel] = _file_sha_norm(path)
    ref_map = Path(root) / "task/reference-map.json"
    if ref_map.is_file():
        inputs["task/reference-map.json"] = _file_sha_norm(ref_map)
    for seg in transfer.get("segments") or []:
        pf = seg.get("prompt_file") if isinstance(seg, dict) else None
        if isinstance(pf, str) and pf:
            path = Path(root) / pf
            if path.is_file() and pf not in inputs:
                inputs[pf] = _file_sha_norm(path)
    for job in plan.get("jobs") or []:
        for mat in job.get("materials") or []:
            file_rel = mat.get("file")
            if isinstance(file_rel, str) and file_rel and file_rel not in inputs:
                path = Path(root) / file_rel
                if path.is_file():
                    inputs[file_rel] = _file_sha_norm(path)
    # 全局锁控制是否可执行。重编后只使实际依赖变化的段与其续接下游失效。
    shared = _json_sha([spec, {k: v for k, v in transfer.items() if k != "segments"},
                        inputs.get("task/reference-map.json"), inputs.get("task/motion-reference-policy.json")])
    hashes = {}
    upstream = None
    for job, segment in zip(plan["jobs"], transfer["segments"]):
        digest = _json_sha([shared, job, segment, upstream])
        hashes[job["job_id"]] = digest
        upstream = digest if job.get("next_bridge") == "chain" else None
    return {
        "job_sha256": hashes,
        "schema_version": "source-plan-lock/v1",
        "inputs": inputs,
        "execution_plan_sha256": _json_sha(plan),
        "shot_spec_sha256": inputs.get(SPEC_REL),
        "transfer_plan_sha256": inputs.get(TRANSFER_REL),
    }


def plan_segments(spec, engine):
    """Read-only candidate. Only authored boundaries can divide a continuous take."""
    from engine_limits import MIN_JOB_SECONDS, limits_for
    limits = limits_for(engine)
    rows, errors = [], []

    def partition(points):
        # Fewest windows, preferring even spans. A greedy cut can strand a short tail.
        best = {points[0]: (0, 0, None)}
        for i, end in enumerate(points[1:], 1):
            for j in range(i - 1, -1, -1):
                start = points[j]
                span = _r(end - start)
                if span > limits.max_segment_seconds:
                    break
                if start in best and span > MIN_JOB_SECONDS:
                    count, cost, _ = best[start]
                    candidate = (count + 1, cost + span ** 2, start)
                    if end not in best or candidate < best[end]:
                        best[end] = candidate
        windows = []
        end = points[-1]
        while end in best and end != points[0]:
            start = best[end][2]
            windows.append((start, end))
            end = start
        return reversed(windows) if windows else None

    for source in spec["sources"]:
        shots = sorted(source["shots"], key=lambda shot: shot["start"])
        i = 0
        while i < len(shots):
            shot = shots[i]
            i += 1
            points = {shot["start"], shot["end"]}
            if shot["kind"] == "micro_cut":
                while i < len(shots) and shots[i]["kind"] == "micro_cut":
                    points.add(shots[i]["end"])
                    i += 1
            elif shot["kind"] == "continuous_take":
                for phrase in shot.get("motion_phrases") or []:
                    points.update((phrase["start"], phrase["end"]))
            windows = partition(sorted(points))
            if not windows:
                reason = ("补充可续接的 motion_phrases 边界" if shot["kind"] == "continuous_take"
                          else "核对源镜类型及相邻微镜，无法自动并入普通镜头")
                errors.append(_issue("E_SOURCE_BREAKPOINT_REQUIRED",
                                     f"{shot['shot_id']} 无法满足 ({MIN_JOB_SECONDS}, {limits.max_segment_seconds}]s，{reason}"))
                continue
            for start, end in windows:
                jid = f"SEG{len(rows)+1:02d}"
                rows.append({"id": jid, "source": source["source_id"], "start": start, "end": end,
                             "prompt_file": f"prompts/{jid.lower()}.md",
                             "source_shots": [s["shot_id"] for s in _overlaps(shots, start, end)],
                             "needs_continuation": end < shot["end"] - TOL,
                             "needs_windows": end - start > limits.single_pass_seconds})
    return {"ok": not errors, "engine": engine, "issues": errors, "candidates": [] if errors else rows}


def execution_issues(spec, transfer, *, engine=None):
    """The same build bounds apply before a prompt or receipt can be issued."""
    from engine_limits import limits_for, MIN_JOB_SECONDS
    issues = transfer_issues(spec, transfer)
    if issues:
        return issues
    selected = "cf" if engine == "comfyui" else engine
    declared = transfer.get("engine")
    engine = declared.get("name") if isinstance(declared, dict) else None
    if selected and selected != engine:
        return [_issue("E_SOURCE_ENGINE", f"迁移计划 {engine} 与执行引擎 {selected} 不符", path=TRANSFER_REL)]
    if engine not in _ENGINE_CONTINUATIONS:
        return [_issue("E_SOURCE_ENGINE", f"未知执行引擎 {engine!r}", path=TRANSFER_REL)]
    output = transfer.get("output")
    if not isinstance(output, dict) or not _num(output.get("fps")) or output["fps"] <= 0:
        return [_issue("E_SOURCE_FPS", "transfer-plan.output.fps 必须为正数", path=TRANSFER_REL)]
    limit = limits_for(engine).max_segment_seconds
    for seg in transfer["segments"]:
        duration = round(seg["end"] - seg["start"], 6)
        if not MIN_JOB_SECONDS < duration <= limit:
            issues.append(_issue("E_SOURCE_JOB_DURATION",
                                 f"{seg['id']} {duration:g}s 超出 {engine} 的 ({MIN_JOB_SECONDS:g}, {limit:g}]s，"
                                 "用 source_timeline.py plan 核对源镜头、动作边界和微镜组。", path=TRANSFER_REL))
    return issues


def scene_issues(plan, scenes):
    """Check the full assembled scene list before any selected subset is run."""
    jobs = plan["jobs"]
    if [s.get("id") for s in scenes] != [job["job_id"] for job in jobs]:
        return [_issue("E_SOURCE_SCENE_ORDER", "实际段号或顺序与源计划不符，请重新构建", path=PLAN_REL)]
    issues = []
    for scene, job in zip(scenes, jobs):
        seconds = scene.get("seconds")
        offset = scene.get("source_start")
        if (not _num(seconds) or abs(seconds - job["duration"]) > TOL
                or (offset is not None and (not _num(offset) or abs(offset - job["source_start"]) > TOL))
                or (scene.get("video_ref") and not scene.get("addguide") and offset is None and job["source_start"])):
            issues.append(_issue("E_SOURCE_SCENE_WINDOW",
                                 f"{job['job_id']} 实际时长或源偏移与执行计划不符，请核对分段覆盖项", path=PLAN_REL))
    return issues


def compile_project(root: Path, transfer: dict | None = None, *, write: bool = False, engine=None) -> dict:
    """Validate and optionally write task/execution-plan.json + source-plan-lock.json."""
    root = Path(root)
    spec, issues = load_shot_spec(root)
    if issues:
        return {"ok": False, "issues": issues, "written": []}
    if transfer is None:
        transfer, issues = read_transfer(root)
    issues = issues or execution_issues(spec, transfer, engine=engine)
    if not issues:
        issues = prompt_file_issues(root, transfer)
    if issues:
        return {"ok": False, "issues": issues, "written": []}
    plan = compile_execution_plan(spec, transfer, root=root)
    plan_errs = edl_issues(plan)
    if plan_errs:
        return {"ok": False, "issues": plan_errs, "written": []}
    lock = build_lock(root, spec, transfer, plan)
    written = []
    result = {"ok": True, "issues": [], "written": written,
              "plan": plan, "lock": lock}
    if write:
        from artifact_compiler import _atomic_commit, _json_bytes
        changes, _ = _atomic_commit(root, {PLAN_REL: _json_bytes(plan), LOCK_REL: _json_bytes(lock)})
        written.extend(item["path"] for item in changes if item["changed"])
    return result


def lock_issues(root: Path, spec: dict | None = None, transfer: dict | None = None, *, engine=None, scenes=None) -> list[dict]:
    """Detect stale or missing execution plan lock when a shot-spec project has one."""
    root = Path(root)
    lock_path = root / LOCK_REL
    if spec is None:
        spec, spec_errs = load_shot_spec(root)
        if spec_errs:
            return spec_errs
    if transfer is None:
        transfer, errors = read_transfer(root)
        if errors:
            return errors
    errors = execution_issues(spec, transfer, engine=engine) or prompt_file_issues(root, transfer)
    if errors:
        return errors
    if not lock_path.is_file():
        return [_issue("E_SOURCE_PLAN_LOCK_MISSING",
                       "缺少 task/source-plan-lock.json；运行 python tools/source_timeline.py compile --project <工程> --write",
                       path=LOCK_REL)]
    try:
        lock = _load_json(lock_path)
    except (OSError, ValueError) as exc:
        return [_issue("E_SOURCE_PLAN_LOCK_UNREADABLE", f"无法读取 {LOCK_REL}: {exc}", path=LOCK_REL)]
    plan = compile_execution_plan(spec, transfer, root=root)
    expected = build_lock(root, spec, transfer, plan)
    issues = scene_issues(plan, scenes) if scenes is not None else []
    if not isinstance(lock, dict) or not isinstance(lock.get("inputs"), dict):
        return [_issue("E_SOURCE_PLAN_STALE", "源计划锁结构损坏，须重新编译", path=LOCK_REL)]
    if lock.get("job_sha256") != expected["job_sha256"]:
        issues.append(_issue("E_SOURCE_JOB_STALE", "逐段绑定缺失或过期，须重新编译", path=LOCK_REL))
    if lock.get("execution_plan_sha256") != expected["execution_plan_sha256"]:
        issues.append(_issue("E_EXECUTION_PLAN_STALE",
                             "task/execution-plan.json 与当前 shot-spec/transfer-plan 不一致（旧编排已失效）",
                             path=PLAN_REL))
    if lock.get("inputs") != expected["inputs"]:
        changed = sorted(set(expected["inputs"]) ^ set(lock.get("inputs") or {})
                         | {k for k in expected["inputs"]
                            if k in (lock.get("inputs") or {}) and expected["inputs"][k] != (lock.get("inputs") or {})[k]})
        issues.append(_issue("E_SOURCE_PLAN_STALE",
                             f"源计划锁定输入已变化，旧产物与旧提示词不得复用：{', '.join(changed[:8])}",
                             path=LOCK_REL, changed=changed))
    plan_path = root / PLAN_REL
    if plan_path.is_file():
        try:
            on_disk = _load_json(plan_path)
        except (OSError, ValueError):
            on_disk = None
        if on_disk != plan:
            issues.append(_issue("E_EXECUTION_PLAN_STALE",
                                 "task/execution-plan.json 内容与当前源镜头表/transfer-plan 不一致，请重新 compile",
                                 path=PLAN_REL))
    else:
        issues.append(_issue("E_EXECUTION_PLAN_MISSING", "缺少 task/execution-plan.json，请运行 compile", path=PLAN_REL))
    return issues


def acceptance_report(root: Path) -> dict:
    """Four-level acceptance projection: source, technical, visual, artistic.

    Never collapses technical contract PASS into visual/artistic acceptance.
    """
    root = Path(root)
    issues = lock_issues(root)
    source = {"state": "BLOCKED" if issues else "PASS", "issues": issues}

    gate_path = root / "task/gate-status.json"
    if gate_path.is_file():
        try:
            gate = _load_json(gate_path)
            contract = gate.get("contract") if isinstance(gate, dict) else None
            technical = {
                "state": str((contract or {}).get("state") or "NOT_RUN"),
                "stage": (contract or {}).get("stage"),
                "basis": "task/gate-status.json",
            }
        except (OSError, ValueError) as exc:
            technical = {"state": "BLOCKED", "basis": "task/gate-status.json", "error": str(exc)}
    else:
        technical = {"state": "NOT_RUN", "basis": "task/gate-status.json 缺失"}

    try:
        import review_receipt
        review = review_receipt.read_review_state(root)
        dims = review_receipt.final_acceptance_dimensions(root, review)
        visual = {"state": dims.get("visual", "not_run"),
                  "review_state": review.get("state")}
        artistic = {"state": dims.get("artistic", "NOT_RUN"),
                    "blocking_open": dims.get("blocking_open", 0),
                    "acceptance_state": dims.get("state", "NOT_RUN")}
    except Exception as exc:  # pragma: no cover - optional receipt module missing
        visual = {"state": "NOT_RUN", "error": str(exc)}
        artistic = {"state": "NOT_RUN", "error": str(exc)}

    levels = {
        "source_timeline": source,
        "technical_build": technical,
        "visual_verification": visual,
        "artistic_acceptance": artistic,
    }
    eligible = (source["state"] == "PASS" and technical["state"] == "PASS"
                and technical.get("stage") == "final" and visual["state"] == "verified"
                and artistic["state"] == "PASS" and artistic.get("acceptance_state") == "ACCEPTED"
                and artistic["blocking_open"] == 0)
    if eligible:
        technical["delivery_errors"] = review_receipt.delivery_review_errors(root, review)
    all_passed = eligible and not technical.get("delivery_errors")
    any_blocked = (source["state"] == "BLOCKED" or technical["state"] == "BLOCKED"
                   or technical.get("delivery_errors") or artistic["state"] in ("BLOCK", "FIX")
                   or artistic.get("acceptance_state") == "BLOCKED" or artistic.get("blocking_open"))
    return {
        "schema_version": "acceptance-status/v1",
        "project": str(root),
        "levels": levels,
        "overall": "ACCEPTED" if all_passed else ("BLOCKED" if any_blocked else "IN_PROGRESS"),
    }


def load_shot_spec(root: Path) -> tuple[dict | None, list[dict]]:
    path = Path(root) / SPEC_REL
    if (Path(root) / "task/shot_spec.json").is_file():
        return None, [_issue("E_SHOT_SPEC_LEGACY", "检测到 task/shot_spec.json。请核对并迁移到 task/shot-spec.json，移走旧名副本。")]
    if not path.is_file():
        return None, [_issue("E_SHOT_SPEC_MISSING", f"源片驱动任务缺少 {SPEC_REL}，先确认源片完整镜头表。")]
    try:
        spec = _load_json(path)
    except (OSError, ValueError) as exc:
        return None, [_issue("E_SHOT_SPEC_UNREADABLE", f"无法读取 {SPEC_REL}: {exc}")]
    issues = spec_issues(spec)
    if issues:
        return spec, issues
    return spec, source_file_issues(Path(root), spec)


def read_transfer(root):
    path = Path(root) / TRANSFER_REL
    if not path.is_file():
        return None, [_issue("E_TRANSFER_MISSING", f"缺少 {TRANSFER_REL}", path=TRANSFER_REL)]
    try:
        return _load_json(path), []
    except (OSError, ValueError) as exc:
        return None, [_issue("E_TRANSFER_UNREADABLE", str(exc), path=TRANSFER_REL)]


def validate_project(root: Path, transfer: dict | None = None) -> list[dict]:
    spec, issues = load_shot_spec(root)
    if issues:
        return issues
    if transfer is None:
        transfer, issues = read_transfer(root)
    return issues or execution_issues(spec, transfer)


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
    ap.add_argument("action", choices=["check", "coverage", "compile", "status", "plan"])
    ap.add_argument("--project", type=Path, required=True)
    ap.add_argument("--engine", choices=["cf", "tela"], help="仅供 plan 试算，不改变工程引擎")
    ap.add_argument("--write", action="store_true", help="compile 时写入 task/execution-plan.json 与 source-plan-lock.json")
    args = ap.parse_args(argv)
    try:
        root = args.project.resolve()
        if args.action == "status":
            print(json.dumps(acceptance_report(root), ensure_ascii=False, indent=2))
            return 0
        if args.action == "compile":
            report = compile_project(root, write=args.write)
            if report.get("ok") and args.write:
                report["written"] = report.get("written", [])
            print(json.dumps({k: v for k, v in report.items() if k not in ("plan", "lock")} |
                             ({"total_duration": report["plan"].get("total_duration"),
                               "job_count": len(report["plan"].get("jobs") or [])} if report.get("ok") else {}),
                             ensure_ascii=False, indent=2))
            return 0 if report.get("ok") else 2
        spec, issues = load_shot_spec(root)
        if args.action == "plan" and not issues:
            from engine_limits import infer_engine
            report = plan_segments(spec, args.engine or ("tela" if infer_engine(root) == "tela" else "cf"))
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["ok"] else 2
        if not issues:
            transfer, issues = read_transfer(root)
            if not issues:
                issues = execution_issues(spec, transfer)
                if args.action == "coverage" and not issues:
                    print(json.dumps(coverage_report(spec, transfer), ensure_ascii=False, indent=2))
                    return 0
                if not issues and (root / LOCK_REL).is_file():
                    issues = lock_issues(root, spec, transfer)
        print(json.dumps({"ok": not issues, "issues": issues}, ensure_ascii=False, indent=2))
        return 0 if not issues else 2
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"ok": False, "issues": [{"code": "E_SOURCE_TIMELINE", "reason": str(exc)}]},
                         ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())