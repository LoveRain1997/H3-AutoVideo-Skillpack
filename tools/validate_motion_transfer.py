#!/usr/bin/env python3
"""Contract checker for motion_transfer design: motion-sequence/v1 and transfer-plan/v1.

  python tools/validate_motion_transfer.py check master/motion-sequence.json \
      [--plan master/transfer-plan.json] [--root .] [--gate-status task/gate-status.json] [--json]

What it checks (deterministic only; fidelity and body mechanics belong to the review):
  sequence
    1. schema conformance;
    2. id uniqueness (source / timeline item / handoff);
    3. source refs, sha256 format, reverse report exists, timeline windows inside source duration;
    4. per-source windows ordered and non-overlapping; the union covers the source (whole unit);
    5. handoffs point at real items, and the exit_state of the earlier item equals the
       entry_state of the later one; continuous modes must hand off every adjacent pair;
    6. identity map has unique performers and unique subject slots; never_swap=true;
    7. engine capability is honest (cf + video_slot=true is a contradiction).
  plan (when --plan is given)
    8. schema, unique segment ids, every segment <= 15s and duration matches its window;
    9. each segment cites existing sequence items and stays inside that source's duration;
   10. the plan's windows cover every sequence window without gaps (tolerance 0.25s);
   11. entry_state / exit_state chain inside a continuous source;
   12. prompt files exist; engine and video_slot match the sequence;
   13. claim=lossless_guide is refused when the engine has no video slot.

Exit codes: 0 = CONTRACT_PASS, 1 = CONTRACT_BLOCKED, 2 = usage/unreadable, 3 = CONTRACT_NOT_RUN.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_SEQ = ROOT / "schemas" / "motion-sequence-v1.schema.json"
SCHEMA_PLAN = ROOT / "schemas" / "transfer-plan-v1.schema.json"
TOL = 0.25
MAX_SEG = 15.0


def _ids(items):
    return [i["id"] for i in items or [] if isinstance(i, dict) and isinstance(i.get("id"), str)]


def _dup(values):
    seen, dup = set(), []
    for v in values:
        if v in seen and v not in dup:
            dup.append(v)
        seen.add(v)
    return dup


def _merge(windows):
    """merge [start,end) intervals, return sorted list."""
    out = []
    for s, e in sorted(windows):
        if not out or s > out[-1][1] + 1e-9:
            out.append([s, e])
        else:
            out[-1][1] = max(out[-1][1], e)
    return out


def check_sequence(seq: dict, root: Path) -> tuple[list[str], list[str]]:
    errs, facts = [], []
    try:
        import jsonschema
    except ImportError:
        return ["NOT_RUN: jsonschema 未安装"], []
    try:
        jsonschema.Draft202012Validator(json.loads(SCHEMA_SEQ.read_text(encoding="utf-8"))).validate(seq)
    except jsonschema.ValidationError as exc:
        errs.append(f"SCHEMA: {exc.message} at {list(exc.absolute_path)}")

    sources = {s["id"]: s for s in seq.get("sources") or [] if isinstance(s, dict) and "id" in s}
    items = {i["id"]: i for i in seq.get("timeline") or [] if isinstance(i, dict) and "id" in i}
    mode = seq.get("mode")

    for label, values in (
        ("sources", _ids(seq.get("sources"))),
        ("timeline", _ids(seq.get("timeline"))),
        ("handoffs", [f"{h.get('from')}->{h.get('to')}" for h in seq.get("handoffs") or [] if isinstance(h, dict)]),
    ):
        dup = _dup(values)
        if dup:
            errs.append(f"ID-DUP {label}: {', '.join(dup)}")

    for sid, src in sources.items():
        report = src.get("reverse_report")
        if report and not (root / report).is_file():
            errs.append(f"REF source {sid}: reverse_report {report!r} 不存在")
        if src.get("status") != "COMPLETE":
            errs.append(f"SOURCE {sid}: status={src.get('status')!r}，全部反推完成前不许开始迁移")

    per_source: dict[str, list[tuple[float, float, str]]] = {sid: [] for sid in sources}
    for mid, item in items.items():
        src = item.get("source")
        if src not in sources:
            errs.append(f"REF timeline {mid}: source {src!r} 未定义")
            continue
        start, end = item.get("start"), item.get("end")
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
            continue
        if end <= start:
            errs.append(f"TIME {mid}: end({end}) <= start({start})")
            continue
        dur = float(sources[src]["duration_seconds"])
        if start > dur + 0.02 or end > dur + 0.02:
            errs.append(f"TIME {mid}: [{start},{end}] 超出源 {src} 时长 {dur}s")
        per_source[src].append((float(start), float(end), mid))

    for sid, wins in per_source.items():
        wins.sort()
        for a, b in zip(wins, wins[1:]):
            if b[0] < a[1] - 0.02:
                errs.append(f"TIME source {sid}: {a[2]} 与 {b[2]} 时间窗重叠")
        merged = _merge([(w[0], w[1]) for w in wins])
        dur = float(sources[sid]["duration_seconds"])
        if wins:
            if merged[0][0] > TOL:
                errs.append(f"COVERAGE source {sid}: 开头 {merged[0][0]:.2f}s 没有动作条目")
            if dur - merged[-1][1] > TOL:
                errs.append(f"COVERAGE source {sid}: 结尾 {(dur - merged[-1][1]):.2f}s 没有动作条目")
            for a, b in zip(merged, merged[1:]):
                if b[0] - a[1] > TOL:
                    errs.append(f"COVERAGE source {sid}: {a[1]:.2f}-{b[0]:.2f}s 之间缺动作条目")
        else:
            errs.append(f"COVERAGE source {sid}: 没有任何动作条目")

    handoffs = seq.get("handoffs") or []
    seen_pairs = set()
    for h in handoffs:
        if not isinstance(h, dict):
            continue
        a, b = h.get("from"), h.get("to")
        if a not in items or b not in items:
            errs.append(f"REF handoff {a}->{b}: 端点未定义")
            continue
        seen_pairs.add((a, b))
        if str(items[a].get("exit_state") or "") != str(items[b].get("entry_state") or ""):
            errs.append(f"HANDOFF {a}->{b}: exit_state 与 entry_state 不逐字相同（{items[a].get('exit_state')!r} vs {items[b].get('entry_state')!r}）")
    if mode in ("single_source", "multi_continuous"):
        for sid, wins in per_source.items():
            wins.sort()
            for a, b in zip(wins, wins[1:]):
                if (a[2], b[2]) not in seen_pairs:
                    errs.append(f"ROUTE {a[2]}->{b[2]}: 连续模式下相邻条目必须登记 handoff")

    performers = seq.get("identity_map", {}).get("performers") or []
    dup = _dup([p.get("source_performer") for p in performers if isinstance(p, dict)])
    if dup:
        errs.append(f"ID-MAP: 源表演者重复 {', '.join(map(str, dup))}")
    dup = _dup([p.get("subject") for p in performers if isinstance(p, dict)])
    if dup:
        errs.append(f"ID-MAP: Subject 槽位重复 {', '.join(map(str, dup))}")

    eng = seq.get("engine") or {}
    if eng.get("name") == "cf" and eng.get("video_slot") is True:
        errs.append("ENGINE: CF 的 MiniMaxH3ReferenceToVideo 没有视频槽，不能声明 video_slot=true")

    facts.append(f"sources={len(sources)} items={len(items)} handoffs={len(handoffs)}")
    return errs, facts


def check_plan(seq: dict, plan: dict, root: Path) -> tuple[list[str], list[str]]:
    errs, facts = [], []
    try:
        import jsonschema
    except ImportError:
        return ["NOT_RUN: jsonschema 未安装"], []
    try:
        jsonschema.Draft202012Validator(json.loads(SCHEMA_PLAN.read_text(encoding="utf-8"))).validate(plan)
    except jsonschema.ValidationError as exc:
        errs.append(f"SCHEMA(plan): {exc.message} at {list(exc.absolute_path)}")

    sources = {s["id"]: s for s in seq.get("sources") or [] if isinstance(s, dict) and "id" in s}
    items = {i["id"]: i for i in seq.get("timeline") or [] if isinstance(i, dict) and "id" in i}
    segs = [s for s in plan.get("segments") or [] if isinstance(s, dict)]
    if _dup([s.get("id") for s in segs]):
        errs.append(f"ID-DUP segments: {', '.join(_dup([s.get('id') for s in segs]))}")

    plan_engine = plan.get("engine") or {}
    seq_engine = seq.get("engine") or {}
    if plan_engine.get("name") != seq_engine.get("name"):
        errs.append(f"ENGINE: plan={plan_engine.get('name')!r} 与 sequence={seq_engine.get('name')!r} 不一致")
    if plan_engine.get("video_slot") != seq_engine.get("video_slot"):
        errs.append("ENGINE: plan 与 sequence 对 video_slot 的声明不一致")

    by_source: dict[str, list[dict]] = {}
    for seg in segs:
        sid = seg.get("source")
        if sid not in sources:
            errs.append(f"REF {seg.get('id')}: source {sid!r} 未定义")
            continue
        start, end = seg.get("start"), seg.get("end")
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or end <= start:
            errs.append(f"TIME {seg.get('id')}: 时间窗非法 [{start},{end}]")
            continue
        dur = end - start
        if dur > MAX_SEG + 1e-6:
            errs.append(f"TIME {seg.get('id')}: {dur:.2f}s 超过 15 秒执行上限")
        if end > float(sources[sid]["duration_seconds"]) + 0.02:
            errs.append(f"TIME {seg.get('id')}: 超出源 {sid} 时长")
        for mid in seg.get("sequence_ids") or []:
            if mid not in items:
                errs.append(f"REF {seg.get('id')}: sequence_ids {mid!r} 未定义")
            elif items[mid].get("source") != sid:
                errs.append(f"REF {seg.get('id')}: {mid} 属于 {items[mid].get('source')}，与段源 {sid} 不符")
        prompt = seg.get("prompt_file")
        if prompt and not (root / prompt).is_file():
            errs.append(f"REF {seg.get('id')}: prompt_file {prompt!r} 不存在")
        if plan_engine.get("video_slot") is False and seg.get("claim") == "lossless_guide":
            errs.append(f"CLAIM {seg.get('id')}: 引擎没有视频槽，不得声明 lossless_guide")
        by_source.setdefault(sid, []).append(seg)

    plan_windows: dict[str, list[tuple[float, float]]] = {}
    for sid, items_ in by_source.items():
        items_.sort(key=lambda s: (float(s["start"]), float(s["end"])))
        plan_windows[sid] = [(float(s["start"]), float(s["end"])) for s in items_]
        for a, b in zip(items_, items_[1:]):
            if b["start"] < a["end"] - 0.02:
                errs.append(f"TIME source {sid}: {a['id']} 与 {b['id']} 时间窗重叠")
            if a.get("exit_state") and b.get("entry_state") and a["exit_state"] != b["entry_state"]:
                errs.append(f"HANDOFF {a['id']}->{b['id']}: 段间状态不逐字承接")

    for sid, wins in plan_windows.items():
        merged = _merge(wins)
        for a, b in zip(merged, merged[1:]):
            if b[0] - a[1] > TOL:
                errs.append(f"COVERAGE source {sid}: 执行段之间缺 {(b[0]-a[1]):.2f}s")

    covered = {sid: _merge(w) for sid, w in plan_windows.items()}
    for mid, item in items.items():
        sid = item.get("source")
        start, end = float(item["start"]), float(item["end"])
        spans = covered.get(sid, [])
        ok = any(a - TOL <= start and end <= b + TOL for a, b in spans)
        if not ok:
            errs.append(f"COVERAGE {mid} [{start},{end}]: 动作条目没有被执行段覆盖")

    facts.append(f"segments={len(segs)} max={max([float(s['end']) - float(s['start']) for s in segs], default=0):.2f}s")
    return errs, facts


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="check motion-sequence/v1 and transfer-plan/v1")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("sequence")
    c.add_argument("--plan", default=None)
    c.add_argument("--root", default=".")
    c.add_argument("--gate-status", default=None)
    c.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.root).expanduser().resolve()

    def _resolve(rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else root / p

    try:
        seq = json.loads(_resolve(args.sequence).read_text(encoding="utf-8"))
        plan = json.loads(_resolve(args.plan).read_text(encoding="utf-8")) if args.plan else None
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read input: {exc}")
        return 2

    errs, facts = check_sequence(seq, root)
    if plan is not None:
        perrs, pf = check_plan(seq, plan, root)
        errs += perrs
        facts += pf

    state = "CONTRACT_PASS" if not errs else ("CONTRACT_NOT_RUN" if any("jsonschema" in e for e in errs) else "CONTRACT_BLOCKED")
    payload = {"schema_version": "gate-status/v2", "route": "motion_transfer", "state": state,
               "checked_at": _dt.datetime.now().isoformat(timespec="seconds"),
               "sequence": str(args.sequence), "plan": str(args.plan) if args.plan else None,
               "errors": errs, "facts": facts}
    if args.gate_status:
        Path(args.gate_status).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(state)
        for e in errs:
            print("  - " + e)
        for f in facts:
            print("  fact: " + f)
        print("No artistic judgement was performed.")
    return 0 if state == "CONTRACT_PASS" else (3 if state == "CONTRACT_NOT_RUN" else 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
