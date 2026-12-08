#!/usr/bin/env python3
"""Import a standard Ren'Py project into galgame-story-master/v1 for contract testing.

  python tools/import_renpy_story.py <game-dir-or-script.rpy> --out story-master.json [--title ...] [--canon ...]

Ren'Py is the de-facto open format for visual novels; this importer maps its labels,
menus, jumps, scenes, shows and dialogue onto the story-master contract so that a real
open-source project can be checked by tools/validate_galgame_story_master.py.

What is imported: characters, locations (background tags), one scene per label, dialogue
beats, the label/menu/jump graph, endings at `return`.
What is NOT imported (declared in `import_notes`): sprite prompts, canon ledger,
art direction, adaptation policy. Those stay the director's job; the importer never
invents them.

canon_ledger is written as the path where the ledger *will* live (`--canon`, project
relative, default task/galgame/canon.json); the file itself is never created here.
A writer must extract the real source facts into a canon/v1 and only then may the
project pass the gate — an auto-generated empty ledger would fake a finished reading.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

CHAR_RE = re.compile(r'define\s+([A-Za-z_]\w*)\s*=\s*Character\(\s*_?\(\s*"([^"]+)"')
DEFAULT_RE = re.compile(r"default\s+([A-Za-z_]\w*)\s*=")
LABEL_RE = re.compile(r"label\s+([A-Za-z_][\w.]*)\s*:")
DIALOGUE_RE = re.compile(r'([A-Za-z_]\w*)\s+"((?:[^"\\]|\\.)*)"')
BARE_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')
CHOICE_RE = re.compile(r'"(?:[^"\\]|\\.)*"\s*:')
JUMP_RE = re.compile(r"jump\s+([A-Za-z_][\w.]*)")
DEFAULT_CANON = "task/galgame/canon.json"  # 相对项目根；导入器只登记位置，不代写内容
FLAG_SET_RE = re.compile(r"\$\s*([A-Za-z_]\w*)\s*=\s*(True|False)")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _clean(line: str) -> str:
    out, quote = [], False
    for ch in line:
        if ch == '"':
            quote = not quote
        if ch == "#" and not quote:
            break
        out.append(ch)
    return "".join(out).rstrip()


def parse_labels(text: str) -> tuple[dict[str, str], list[str]]:
    chars, defaults = {}, []
    labels: list[tuple[str, str]] = []
    current = None
    buf: list[str] = []
    for raw in text.splitlines():
        line = _clean(raw)
        m_char = CHAR_RE.search(line)
        if m_char:
            chars[m_char.group(1)] = m_char.group(2)
        m_def = DEFAULT_RE.search(line)
        if m_def:
            defaults.append(m_def.group(1))
        m_label = LABEL_RE.search(line)
        if m_label and _indent(raw) == 0:
            if current:
                labels.append((current, "\n".join(buf)))
            current, buf = m_label.group(1), []
            continue
        if current:
            buf.append(line)
    if current:
        labels.append((current, "\n".join(buf)))
    return chars, defaults, labels


def analyse_label(body: str) -> dict:
    result = {"scenes": [], "sprites": {}, "dialogue": [], "menu": [], "jump": None,
              "return": False, "flags_set": []}
    lines = body.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        ind = _indent(line)
        if not stripped:
            i += 1
            continue
        if stripped.startswith("scene "):
            tag = stripped.split()[1:]
            result["scenes"].append(" ".join(tag))
        elif stripped.startswith("show "):
            tok = stripped.split()[1:]
            if tok:
                result["sprites"][tok[0]] = " ".join(tok)
        elif stripped.startswith("hide "):
            tok = stripped.split()[1:]
            if tok:
                result["sprites"].pop(tok[0], None)
        elif stripped == "menu:":
            choices, j = [], i + 1
            while j < len(lines):
                ln = lines[j]
                st = ln.strip()
                if not st:
                    j += 1
                    continue
                if _indent(ln) < 8 and CHOICE_RE.search(st):
                    break
                if CHOICE_RE.search(st) and _indent(ln) >= 8:
                    label_text = st.split('"')[1] if '"' in st else st
                    target, k = None, j + 1
                    while k < len(lines):
                        nxt = lines[k].strip()
                        if not nxt:
                            k += 1
                            continue
                        if _indent(lines[k]) < 12:
                            break
                        mj = JUMP_RE.search(nxt)
                        if mj:
                            target = mj.group(1)
                            break
                        k += 1
                    choices.append({"label": label_text, "target": target})
                    j = k
                    continue
                j += 1
            result["menu"] = choices
            i = j
            continue
        mj = JUMP_RE.search(stripped)
        if mj:
            result["jump"] = mj.group(1)
        elif stripped == "return":
            result["return"] = True
        mf = FLAG_SET_RE.search(stripped)
        if mf:
            result["flags_set"].append(mf.group(1))
        elif stripped.startswith("$"):
            pass
        else:
            md = DIALOGUE_RE.fullmatch(stripped)
            mb = BARE_RE.fullmatch(stripped)
            if md:
                result["dialogue"].append({"speaker": md.group(1), "text": md.group(2)})
            elif mb:
                result["dialogue"].append({"speaker": None, "text": mb.group(1)})
        i += 1
    return result


def convert(script: Path, title: str, canon: str = DEFAULT_CANON) -> dict:
    text = script.read_text(encoding="utf-8-sig", errors="replace")
    chars, defaults, labels = parse_labels(text)
    label_names = [name for name, _ in labels]
    analysed = {name: analyse_label(body) for name, body in labels}

    char_ids = {key: f"CH{i:02d}" for i, key in enumerate(chars, 1)}
    loc_ids, asset_ids, sprite_assets = {}, {}, {}
    characters = [{"id": char_ids[k], "name": name, "identity_anchor": f"Ren'Py 角色 {name}（导入，待补身份锚点）"}
                  for k, name in chars.items()]
    locations, scenes, nodes, endings, asset_plan = [], [], [], [], []
    counter = {"loc": 0, "asset": 0}

    def loc_id(tag: str) -> str:
        if tag not in loc_ids:
            counter["loc"] += 1
            loc_ids[tag] = f"LOC{counter['loc']:02d}"
            locations.append({"id": loc_ids[tag], "name": tag,
                              "scene_anchor": f"Ren'Py 背景标签 {tag}（导入，待补空间锚点）"})
        return loc_ids[tag]

    def asset_id(kind: str, owner: str, key: str) -> str:
        if (kind, key) not in asset_ids:
            counter["asset"] += 1
            aid = f"A{counter['asset']:03d}"
            asset_ids[(kind, key)] = aid
            asset_plan.append({"id": aid, "kind": kind, "owner": owner,
                               "prompt_brief": f"Ren'Py {kind} {key}（导入，待写提示词）"})
        return asset_ids[(kind, key)]

    for idx, (name, _body) in enumerate(labels, 1):
        info = analysed[name]
        scene_id = f"SC{idx:02d}"
        first_scene = info["scenes"][0] if info["scenes"] else (locations[0]["name"] if locations else "black")
        used_locs = {loc_id(t) for t in info["scenes"]} or {loc_id(first_scene)}
        node_id = f"ND{idx:02d}"
        beats = []
        for j, d in enumerate(info["dialogue"], 1):
            speaker = char_ids.get(d["speaker"]) if d["speaker"] else None
            beat = {"id": f"B{j:02d}", "kind": "dialogue" if speaker else "narration",
                    "purpose": "imported dialogue"}
            if speaker:
                beat["speaker"] = speaker
            beat["text"] = d["text"]
            beats.append(beat)
        speaking = {b["speaker"] for b in beats if b.get("speaker")}
        scene_assets = []
        for lid in sorted(used_locs):
            scene_assets.append(asset_id("background", lid, lid))
        for cid in sorted(speaking):
            key = next((k for k, v in char_ids.items() if v == cid), cid)
            variant = info["sprites"].get(key, key)
            scene_assets.append(asset_id("character", cid, variant))
        scenes.append({"id": scene_id, "title": name, "location": loc_id(first_scene),
                       "characters": sorted(speaking), "assets": scene_assets,
                       "beats": beats or [{"id": "B01", "kind": "narration",
                                           "text": f"（{name} 无对白）", "purpose": "imported empty label"}]})

        is_end = info["return"] and not info["jump"] and not info["menu"]
        ntype = "end" if is_end else ("choice" if info["menu"] else "dialogue")
        node = {"id": node_id, "type": ntype, "scene": scene_id}
        if info["menu"]:
            choices = []
            for k, ch in enumerate(info["menu"], 1):
                target = ch["target"] or (label_names[idx] if idx < len(label_names) else None)
                if not target:
                    continue
                choices.append({"id": f"C{k}", "label": ch["label"], "target": f"ND{label_names.index(target) + 1:02d}"})
            node["choices"] = choices or [{"id": "C1", "label": "继续", "target": node_id}]
        elif info["jump"] and info["jump"] in label_names:
            node["next"] = f"ND{label_names.index(info['jump']) + 1:02d}"
        elif is_end:
            endings.append({"id": f"END{len(endings) + 1:02d}", "node": node_id, "label": f"{name} 结束"})
        elif idx < len(label_names):
            node["next"] = f"ND{idx + 1:02d}"
        else:
            node["type"] = "end"
            endings.append({"id": f"END{len(endings) + 1:02d}", "node": node_id, "label": f"{name} 结束"})
        nodes.append(node)

    if not endings:
        raise SystemExit("no ending imported: script has no return label")
    if any(n["type"] == "end" and n["id"] not in {e["node"] for e in endings} for n in nodes):
        raise SystemExit("internal: end node without ending entry")

    return {
        "schema_version": "galgame-story-master/v1",
        "unit": f"imported: {script.parent.name}",
        "source": {"title": title, "canon_ledger": canon,
                   "adaptation_policy": "strict"},
        "constraints": {"visual_style": "Ren'Py 默认视觉小说画风（导入）", "aspect": "16:9"},
        "characters": characters,
        "locations": locations,
        "scenes": scenes,
        "route_graph": {"entry": "ND01", "flags": [{"name": f, "default": False} for f in defaults],
                        "nodes": nodes, "endings": endings},
        "asset_plan": asset_plan,
        "import_notes": ["source format: Ren'Py",
                         "sprite prompts / art direction not imported",
                         f"canon ledger not imported: write the real source facts into {canon} "
                         "(canon/v1, non-empty) before this project can pass the gate"],
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="import Ren'Py script into galgame-story-master/v1")
    ap.add_argument("script", help="game directory or script.rpy")
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default=None)
    ap.add_argument("--canon", default=DEFAULT_CANON,
                    help="原文账本将来所在的项目内相对路径（只登记，不代写内容）")
    args = ap.parse_args(argv)

    path = Path(args.script)
    if path.is_dir():
        script = path / "script.rpy" if (path / "script.rpy").is_file() else path / "game" / "script.rpy"
    else:
        script = path
    if not script.is_file():
        print(f"no script.rpy at {script}")
        return 2
    doc = convert(script, args.title or script.parent.parent.name, args.canon)
    Path(args.out).write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"imported {len(doc['scenes'])} scenes / {len(doc['route_graph']['nodes'])} nodes / "
          f"{len(doc['route_graph']['endings'])} endings -> {args.out}")
    print(f"canon ledger pending at {args.canon}: 导入只搬结构，真实原文事实要自己写，"
          "写之前门禁会以 CANON-MISSING 阻断")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
