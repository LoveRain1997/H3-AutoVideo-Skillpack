# -*- coding: utf-8 -*-
"""Derive a read-only visual state plan for Galgame from story-master + assets.json + game/script.rpy.

Source authorities (never duplicated):
- task/galgame/story-master.json : story/route/asset plan (design master)
- task/galgame/assets.json       : asset registry, canonical/variant chain
- game/script.rpy                : playable Ren'Py script (labels, scene/show, jump/menu)

Output: task/galgame/visual-plan.json (derived projection, not a new master plan).
It records per-label visible background/CG/character states, canonical variant chains and
branch continuity facts so Galgame visual state can be reviewed alongside Dance/Drama/Motion.
The .rpy projection is a lightweight static read (Regex based); Ren'Py ``lint`` remains the
syntax authority.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from runtime_paths import read_json, sha256_file  # noqa: E402
import galgame_renpy as gr  # noqa: E402

SCHEMA = "galgame-visual-plan/v1"


def _load(path: Path):
    return read_json(path, encoding="utf-8-sig")


def _sha(path: Path):
    return sha256_file(path) if path.is_file() else None


def derive_galgame_visual_plan(root) -> tuple[dict, list[str]]:
    root = Path(root)
    sm_path = root / gr.STORY_REL
    ga_path = root / gr.ASSETS_REL
    script_path = root / gr.SCRIPT_REL
    sm = _load(sm_path)
    ga = _load(ga_path)
    issues = []
    if not isinstance(sm, dict) or sm.get("schema_version") != "galgame-story-master/v1":
        issues.append("task/galgame/story-master.json is missing or not galgame-story-master/v1")
        sm = sm if isinstance(sm, dict) else {}
    assets = {}
    if isinstance(ga, dict):
        for a in ga.get("assets") or []:
            if isinstance(a, dict) and a.get("id"):
                assets[str(a["id"])] = a
    else:
        issues.append("task/galgame/assets.json is missing or unreadable")
    if not script_path.is_file() or not script_path.read_text(encoding="utf-8", errors="replace").strip():
        issues.append("game/script.rpy is missing or empty")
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
    name_to_aid = {}
    for aid, a in assets.items():
        name_to_aid.setdefault(gr.asset_image_name(a), aid)

    proj = gr.rpy_projection(root) if script_path.is_file() else {"labels": {}, "order": []}
    labels = proj["labels"]
    order = list(proj["order"])
    sm_nodes = {}
    rg = sm.get("route_graph") if isinstance(sm.get("route_graph"), dict) else {}
    for n in rg.get("nodes") or []:
        if isinstance(n, dict) and n.get("id"):
            sm_nodes[str(n["id"]).lower()] = n
    incoming = {name: [] for name in order}
    for name in order:
        info = labels[name]
        for tgt in info["jumps"]:
            if tgt in incoming and tgt != name:
                incoming[tgt].append(name)
            elif tgt not in labels and tgt != "start":
                issues.append(f"label {name} points to missing label {tgt}")
    node_rows = []
    for name in order:
        info = labels[name]
        bg_img = info.get("background")
        bg_aid = name_to_aid.get(bg_img) if bg_img else None
        cg_aid = bg_aid if bg_aid and str(assets[bg_aid].get("kind")) == "cg" else None
        if bg_img and bg_aid is None and bg_img not in proj.get("images_defined", set()) \
                and bg_img not in proj.get("auto_images", set()):
            issues.append(f"label {name} background image {bg_img!r} has no matching asset")
        chars = []
        for sprite in info.get("sprites", []):
            sid = name_to_aid.get(sprite)
            a = assets.get(sid) if sid else None
            if sid is None:
                issues.append(f"label {name} sprite {sprite!r} has no matching asset")
            chars.append({
                "character_id": (a or {}).get("owner_id"),
                "sprite": sid or "",
                "renpy_image": sprite,
                "state_key": (a or {}).get("state_key"),
                "canonical_asset_id": ((a or {}).get("canonical_asset_id") or (a or {}).get("variant_of") or sid) if sid else None,
                "owned": bool(a is not None and a.get("kind") in ("character", "character_anchor")),
            })
        sm_node = sm_nodes.get(name)
        choice_targets = []
        for m in info["menus"]:
            for opt in m["options"]:
                choice_targets.extend(opt.get("jumps", []))
        if not choice_targets:
            choice_targets = [t for t in info["jumps"] if t in labels]
        node_rows.append({
            "node_id": name,
            "type": "choice" if info["menus"] else ("end" if info["returns"] and not info["jumps"] else "dialogue"),
            "route": None, "chapter": None,
            "story_scene": sm_node.get("scene") if isinstance(sm_node, dict) else None,
            "background": bg_aid, "background_renpy_image": bg_img, "cg": cg_aid,
            "characters": chars,
            "incoming": sorted(set(incoming.get(name, []))),
            "set_flags": sorted(info.get("flags", {}).keys()),
            "choice_targets": sorted(set(choice_targets)),
        })
    by_id = {r["node_id"]: r for r in node_rows}
    continuity = []
    for row in node_rows:
        for prev in row["incoming"]:
            p = by_id.get(prev)
            if not p:
                continue
            prev_sprites = {(c.get("character_id") or c.get("renpy_image")): c.get("sprite")
                            for c in p["characters"] if (c.get("character_id") or c.get("renpy_image"))}
            cur_sprites = {(c.get("character_id") or c.get("renpy_image")): c.get("sprite")
                           for c in row["characters"] if (c.get("character_id") or c.get("renpy_image"))}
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
            "story_master": {"file": gr.STORY_REL, "sha256": _sha(sm_path)},
            "assets": {"file": gr.ASSETS_REL, "sha256": _sha(ga_path)},
            "script": {"file": gr.SCRIPT_REL, "sha256": _sha(script_path)},
        },
        "assets": asset_rows,
        "nodes": node_rows,
        "continuity": continuity,
    }
    return doc, issues


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Derive Galgame visual state plan from story-master + assets.json + game/script.rpy")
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
