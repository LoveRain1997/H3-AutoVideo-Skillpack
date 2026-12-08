#!/usr/bin/env python3
"""Contract checker for the galgame story master (galgame-story-master/v1).

  python tools/validate_galgame_story_master.py check <task/galgame/story-master.json> \
      [--json] [--gate-status task/galgame/gate-status.json]

What it checks (deterministic only; story quality belongs to the independent review):
  1. schema conformance;
  2. id uniqueness per collection (character / location / scene / beat / node / asset / ending);
  3. reference integrity: scene->location, scene->character, scene->asset, beat->speaker,
     node->scene / next / choice target, ending->node, asset refs;
  4. route graph: entry exists, every node reachable from entry, every reachable node can
     reach an end, every ending node really is type=end, flags used are declared;
  5. scene coverage: every scene is used by at least one node, every scene has a background
     asset for its own location, and every speaking character has a sprite asset in that scene;
  6. asset plan: ids are unique, character assets name an owner, prompts are non-empty.

Exit codes: 0 = CONTRACT_PASS, 1 = CONTRACT_BLOCKED, 2 = usage/unreadable, 3 = CONTRACT_NOT_RUN.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schemas" / "galgame-story-master-v1.schema.json"


def _ids(items, key="id"):
    out = []
    for item in items or []:
        if isinstance(item, dict) and isinstance(item.get(key), str):
            out.append(item[key])
    return out


def _dup(values):
    seen, dup = set(), []
    for value in values:
        if value in seen and value not in dup:
            dup.append(value)
        seen.add(value)
    return dup


def check(doc: dict) -> tuple[bool, list[str], list[str]]:
    errs: list[str] = []
    facts: list[str] = []

    try:
        import jsonschema  # noqa: F401
    except ImportError:
        return False, [], ["jsonschema 未安装：合同不能跳过"]

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    try:
        import jsonschema as _js
        _js.Draft202012Validator(schema).validate(doc)
    except _js.ValidationError as exc:
        errs.append(f"SCHEMA: {exc.message} at {list(exc.absolute_path)}")

    chars = {c["id"]: c for c in doc.get("characters") or [] if isinstance(c, dict) and "id" in c}
    locs = {l["id"]: l for l in doc.get("locations") or [] if isinstance(l, dict) and "id" in l}
    scenes = {s["id"]: s for s in doc.get("scenes") or [] if isinstance(s, dict) and "id" in s}
    assets = {a["id"]: a for a in doc.get("asset_plan") or [] if isinstance(a, dict) and "id" in a}
    rg = doc.get("route_graph") or {}
    nodes = {n["id"]: n for n in rg.get("nodes") or [] if isinstance(n, dict) and "id" in n}
    flags = {f["name"] for f in rg.get("flags") or [] if isinstance(f, dict) and f.get("name")}

    for label, values in (
        ("characters", _ids(doc.get("characters"))),
        ("locations", _ids(doc.get("locations"))),
        ("scenes", _ids(doc.get("scenes"))),
        ("nodes", _ids(rg.get("nodes"))),
        ("assets", _ids(doc.get("asset_plan"))),
        ("endings", _ids(rg.get("endings"))),
    ):
        dup = _dup(values)
        if dup:
            errs.append(f"ID-DUP {label}: {', '.join(dup)}")

    # ---- scenes, beats, assets
    for sid, scene in scenes.items():
        loc = scene.get("location")
        if loc not in locs:
            errs.append(f"REF scene {sid}: location {loc!r} 未定义")
        who = scene.get("characters") or []
        for cid in who:
            if cid not in chars:
                errs.append(f"REF scene {sid}: character {cid!r} 未定义")
        beat_ids = _ids(scene.get("beats"))
        dup = _dup(beat_ids)
        if dup:
            errs.append(f"ID-DUP scene {sid} beats: {', '.join(dup)}")
        speaking = []
        for beat in scene.get("beats") or []:
            if not isinstance(beat, dict):
                continue
            sp = beat.get("speaker")
            if beat.get("kind") == "dialogue":
                if not sp:
                    errs.append(f"BEAT scene {sid}/{beat.get('id')}: dialogue 缺 speaker")
                elif sp not in chars:
                    errs.append(f"REF scene {sid}/{beat.get('id')}: speaker {sp!r} 未定义")
                else:
                    speaking.append(sp)
        for aid in scene.get("assets") or []:
            if aid not in assets:
                errs.append(f"REF scene {sid}: asset {aid!r} 未定义")

        # background asset for this location
        ok_bg = any(a.get("kind") == "background" and a.get("owner") == loc for a in assets.values() if a.get("id") in (scene.get("assets") or []))
        if not ok_bg:
            errs.append(f"ASSET scene {sid}: 缺本场景 location({loc}) 的 background 资产")
        for cid in set(speaking):
            ok_sp = any(a.get("kind") == "character" and a.get("owner") == cid for a in assets.values() if a.get("id") in (scene.get("assets") or []))
            if not ok_sp:
                errs.append(f"ASSET scene {sid}: 说话角色 {cid} 在本场景没有 character 立绘资产")

    for aid, asset in assets.items():
        if asset.get("kind") == "character" and not asset.get("owner"):
            errs.append(f"ASSET {aid}: character 资产必须写 owner=CHxx")
        if asset.get("kind") == "background" and asset.get("owner") and asset.get("owner") not in locs:
            errs.append(f"REF asset {aid}: owner {asset.get('owner')!r} 不是已定义地点")
        for ref in asset.get("refs") or []:
            if ref not in assets:
                errs.append(f"REF asset {aid}: refs {ref!r} 未定义")

    # ---- route graph
    entry = rg.get("entry")
    if entry not in nodes:
        errs.append(f"ROUTE: entry {entry!r} 未定义")
    edge_to: dict[str, list[str]] = {nid: [] for nid in nodes}
    for nid, node in nodes.items():
        t = node.get("type")
        if node.get("scene") and node["scene"] not in scenes:
            errs.append(f"REF node {nid}: scene {node['scene']!r} 未定义")
        if t == "end":
            if node.get("next") or node.get("choices"):
                errs.append(f"ROUTE node {nid}: end 节点不得再有 next/choices")
            continue
        nxt = node.get("next")
        if nxt:
            if nxt not in nodes:
                errs.append(f"REF node {nid}: next {nxt!r} 未定义")
            else:
                edge_to[nid].append(nxt)
        choices = node.get("choices") or []
        if t == "choice" and len(choices) < 2:
            errs.append(f"ROUTE node {nid}: choice 节点至少两个选项")
        if t in ("dialogue", "narration") and not nxt and not choices:
            errs.append(f"ROUTE node {nid}: 非 end 节点必须有 next 或 choices")
        for ch in choices:
            if not isinstance(ch, dict):
                continue
            target = ch.get("target")
            if target not in nodes:
                errs.append(f"REF node {nid}/{ch.get('id')}: target {target!r} 未定义")
            else:
                edge_to[nid].append(target)
            for flag in (ch.get("set_flags") or []) + (ch.get("requires") or []):
                if flag not in flags:
                    errs.append(f"FLAG node {nid}/{ch.get('id')}: {flag!r} 未声明（route_graph.flags）")

    reachable: set[str] = set()
    stack = [entry] if entry in nodes else []
    while stack:
        cur = stack.pop()
        if cur in reachable:
            continue
        reachable.add(cur)
        stack.extend(t for t in edge_to.get(cur, []) if t not in reachable)
    unreachable = sorted(set(nodes) - reachable)
    if unreachable:
        errs.append(f"ROUTE: 不可达节点 {', '.join(unreachable)}")

    endings = rg.get("endings") or []
    end_nodes = {e.get("node") for e in endings if isinstance(e, dict)}
    for e in endings:
        if not isinstance(e, dict):
            continue
        if e.get("node") not in nodes:
            errs.append(f"REF ending {e.get('id')}: node {e.get('node')!r} 未定义")
        elif nodes[e["node"]].get("type") != "end":
            errs.append(f"ROUTE ending {e.get('id')}: node {e['node']} 不是 end 类型")
    for nid, node in nodes.items():
        if node.get("type") == "end" and nid not in end_nodes:
            errs.append(f"ROUTE node {nid}: end 节点没有对应 endings 条目")

    can_end: set[str] = {nid for nid, n in nodes.items() if n.get("type") == "end"}
    changed = True
    while changed:
        changed = False
        for nid in nodes:
            if nid in can_end:
                continue
            if any(t in can_end for t in edge_to.get(nid, [])):
                can_end.add(nid)
                changed = True
    dead = sorted(set(nodes) - can_end)
    if dead:
        errs.append(f"ROUTE: 这些节点走不到任何结局 {', '.join(dead)}")

    used_scenes = {n.get("scene") for n in nodes.values() if n.get("scene")}
    orphan = sorted(set(scenes) - used_scenes)
    if orphan:
        errs.append(f"SCENE: 没有节点使用的场景 {', '.join(orphan)}")

    facts.append(f"scenes={len(scenes)} nodes={len(nodes)} endings={len(endings)} assets={len(assets)}")
    return (not errs), errs, facts


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="check galgame-story-master/v1")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("file")
    c.add_argument("--json", action="store_true")
    c.add_argument("--gate-status", default=None)
    args = ap.parse_args(argv)

    path = Path(args.file)
    if not path.is_file():
        print(f"cannot read {path}")
        return 2
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"invalid JSON: {exc}")
        return 2

    ok, errs, facts = check(doc)
    state = "CONTRACT_PASS" if ok else ("CONTRACT_NOT_RUN" if any("jsonschema" in e for e in errs) else "CONTRACT_BLOCKED")
    payload = {"schema_version": "gate-status/v2", "route": "galgame", "state": state,
               "checked_at": _dt.datetime.now().isoformat(timespec="seconds"),
               "file": str(path), "errors": errs, "facts": facts}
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
