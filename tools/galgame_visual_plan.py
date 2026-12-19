# -*- coding: utf-8 -*-
"""Derive a read-only visual state plan for Galgame from story-master + galgame.json.

Source authorities (never duplicated):
- task/galgame/story-master.json : story/route/asset plan
- galgame.json                   : playable nodes and visible asset ids

Output: task/galgame/visual-plan.json (derived projection, not a new master plan).
It records per-node visible background/CG/character states, canonical variant chains and
branch continuity facts so Galgame visual state can be reviewed alongside Dance/Drama/Motion.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

SCHEMA = "galgame-visual-plan/v1"


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _sha(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def derive_galgame_visual_plan(root) -> tuple[dict, list[str]]:
    root = Path(root)
    sm_path = root / "task/galgame/story-master.json"
    gg_path = root / "galgame.json"
    sm = _load(sm_path)
    gg = _load(gg_path)
    issues = []
    if not isinstance(sm, dict) or sm.get("schema_version") != "galgame-story-master/v1":
        issues.append("task/galgame/story-master.json is missing or not galgame-story-master/v1")
        sm = sm if isinstance(sm, dict) else {}
    if not isinstance(gg, dict):
        issues.append("galgame.json is missing or unreadable")
        gg = {}
    assets = {}
    for a in gg.get("assets") or []:
        if isinstance(a, dict) and a.get("id"):
            assets[str(a["id"])] = a
    asset_rows = []
    for aid, a in sorted(assets.items()):
        canon = str(a.get("canonical_asset_id") or a.get("variant_of") or aid)
        chain, cur, guard = [], aid, set()
        while cur and cur in assets and cur not in guard:
            guard.add(cur)
            chain.append(cur)
            nxt = assets[cur]
            parent = nxt.get("canonical_asset_id") or nxt.get("variant_of")
            if not parent or str(parent) == cur:
                break
            cur = str(parent)
        if cur and cur not in assets:
            issues.append(f"asset {aid} references missing canonical/variant asset {cur}")
        asset_rows.append({
            "asset_id": aid, "kind": a.get("kind"), "owner_id": a.get("owner_id"),
            "state_key": a.get("state_key"), "canonical_asset_id": canon,
            "variant_of": a.get("variant_of"), "canonical_chain": chain,
            "file": a.get("file"), "sha256": _sha(root / str(a.get("file") or "")),
        })
    sm_scenes = {str(s.get("id")): s for s in (sm.get("scenes") or []) if isinstance(s, dict)}
    sm_nodes = {}
    rg = sm.get("route_graph") if isinstance(sm.get("route_graph"), dict) else {}
    for n in rg.get("nodes") or []:
        if isinstance(n, dict) and n.get("id"):
            sm_nodes[str(n["id"])] = n
    nodes = [n for n in (gg.get("nodes") or []) if isinstance(n, dict)]
    node_ids = {str(n.get("id")) for n in nodes}
    incoming = {nid: [] for nid in node_ids}
    for n in nodes:
        nid = str(n.get("id"))
        targets = []
        if n.get("next"):
            targets.append(str(n["next"]))
        for ch in n.get("choices") or []:
            if isinstance(ch, dict) and ch.get("target"):
                targets.append(str(ch["target"]))
        for t in targets:
            if t in incoming:
                incoming[t].append(nid)
            else:
                issues.append(f"node {nid} points to missing node {t}")
    node_rows = []
    for n in nodes:
        nid = str(n.get("id"))
        chars = []
        for c in n.get("characters") or []:
            if not isinstance(c, dict):
                continue
            sid = str(c.get("sprite") or "")
            a = assets.get(sid)
            if sid and a is None:
                issues.append(f"node {nid} character sprite {sid} is not declared in assets")
            chars.append({
                "character_id": c.get("id"), "sprite": sid,
                "state_key": a.get("state_key") if a else None,
                "canonical_asset_id": (a.get("canonical_asset_id") or a.get("variant_of") or sid) if a else None,
                "owned": bool(a is not None and a.get("kind") in ("character", "character_anchor")),
            })
        bg = n.get("background")
        cg = n.get("cg")
        for field, val in (("background", bg), ("cg", cg)):
            if val and str(val) not in assets:
                issues.append(f"node {nid} {field} {val} is not declared in assets")
        scene_ref = sm_nodes.get(nid, {}).get("scene")
        node_rows.append({
            "node_id": nid, "type": n.get("type"), "route": n.get("route"),
            "chapter": n.get("chapter"), "story_scene": scene_ref,
            "background": bg, "cg": cg, "characters": chars,
            "incoming": sorted(incoming.get(nid, [])),
            "set_flags": sorted((n.get("set_flags") or {}).keys()) if isinstance(n.get("set_flags"), dict) else [],
            "choice_targets": [str(c.get("target")) for c in (n.get("choices") or []) if isinstance(c, dict)],
        })
    by_id = {r["node_id"]: r for r in node_rows}
    continuity = []
    for row in node_rows:
        for prev in row["incoming"]:
            p = by_id.get(prev)
            if not p:
                continue
            prev_sprites = {c["character_id"]: c.get("sprite") for c in p["characters"] if c.get("character_id")}
            cur_sprites = {c["character_id"]: c.get("sprite") for c in row["characters"] if c.get("character_id")}
            continuity.append({
                "from": prev, "to": row["node_id"],
                "same_background": p.get("background") == row.get("background"),
                "same_cg": p.get("cg") == row.get("cg"),
                "retained_character_states": sorted(k for k in cur_sprites
                                                    if prev_sprites.get(k) == cur_sprites[k]),
                "changed_character_states": sorted(k for k in cur_sprites
                                                   if prev_sprites.get(k) != cur_sprites[k]),
            })
    doc = {
        "schema": SCHEMA,
        "generated_from": {
            "story_master": {"file": "task/galgame/story-master.json", "sha256": _sha(sm_path)},
            "galgame": {"file": "galgame.json", "sha256": _sha(gg_path)},
        },
        "assets": asset_rows,
        "nodes": node_rows,
        "continuity": continuity,
    }
    return doc, issues


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Derive Galgame visual state plan from story-master + galgame.json")
    ap.add_argument("project")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = Path(args.project).resolve()
    doc, issues = derive_galgame_visual_plan(root)
    if args.write:
        out = root / "task/galgame/visual-plan.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result = {"ok": not issues, "issues": issues, "nodes": len(doc["nodes"]),
              "assets": len(doc["assets"]), "continuity": len(doc["continuity"])}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(("OK" if result["ok"] else "ISSUES") + f" nodes={result['nodes']} assets={result['assets']}")
        for i in issues:
            print(" - " + i)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())