#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a standalone, zero-dependency HTML player from a standard Galgame project.

Usage:
    python tools/galgame_ui_build.py <galgame_dir_or_galgame.json> [--out galgame.html]
                                     [--theme midnight|sakura|amber|forest] [--check] [--json]

The input is the unchanged standard galgame format (`galgame.json` + `assets/`), validated
through galgame_launcher.Project so the static player follows the same node/choice/flag rules
as the local server launcher. Output is one HTML file (template: templates/galgame-ui/player.html)
that opens directly from disk: progress lives in localStorage, images/audio are referenced
with relative paths, nothing is fetched from the network.

Exit codes: 0 success, 2 project/CLI error.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import galgame_launcher as G  # noqa: E402  (reuse Project validation / path rules)

TEMPLATE_PATH = REPO / "templates" / "galgame-ui" / "player.html"
THEMES = ("midnight", "sakura", "amber", "forest")
PLACEHOLDER_RE = re.compile(r"\{\{([A-Z_]+)\}\}")
LANG_RE = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")


def resolve_config(path_str: str) -> Path:
    p = Path(path_str).expanduser()
    if p.is_dir():
        p = p / "galgame.json"
    if not p.is_file():
        raise ValueError(f"找不到 galgame.json：{p}")
    return p.resolve()


def rel_url(target: Path, out_dir: Path) -> str:
    """URL for a project file relative to the output HTML location."""
    try:
        rel = os.path.relpath(str(target), str(out_dir))
    except ValueError:  # different drive on Windows
        return target.as_uri()
    rel = rel.replace(os.sep, "/")
    from urllib.parse import quote
    return quote(rel, safe="/")


def load_template() -> str:
    if not TEMPLATE_PATH.is_file():
        raise ValueError(f"缺少模板：{TEMPLATE_PATH}")
    return TEMPLATE_PATH.read_text(encoding="utf-8")


def build_payload(project: "G.Project", out_dir: Path, theme: str) -> Tuple[Dict[str, Any], List[str]]:
    """Project -> JSON payload consumed by the template. Returns (payload, warnings)."""
    data = project.data
    warnings: List[str] = []

    def asset_url(aid: Optional[str]) -> Optional[str]:
        if not aid:
            return None
        aid = str(aid)
        if aid not in project.assets:
            warnings.append(f"节点引用了不存在的资产：{aid}")
            return None
        path = project.asset_path(aid)
        if not path.is_file():
            warnings.append(f"资产文件缺失（界面将显示占位背景）：{aid} -> {project.assets[aid].get('file')}")
            return None
        return rel_url(path, out_dir)

    def sound_url(nid: str, key: str, allow_missing: bool) -> Optional[str]:
        value = project.nodes[nid].get(key)
        if not value:
            return None
        path = G.safe_relative_file(project.root, str(value))
        if not path.is_file():
            if not allow_missing:
                warnings.append(f"节点 {nid} 的 {key} 文件缺失：{value}")
            return None
        return rel_url(path, out_dir)

    nodes: Dict[str, Any] = {}
    for nid, node in project.nodes.items():
        cg_id = node.get("cg")
        cg_asset = project.assets.get(cg_id) if cg_id else None
        cg_fullscreen = bool(cg_asset and cg_asset.get("cg_mode") == "fullscreen")
        chars = []
        if not cg_fullscreen:
            for c in node.get("characters", []) or []:
                url = asset_url(c.get("sprite"))
                if not url:
                    continue
                chars.append({"id": c.get("id"), "name": c.get("name", ""), "url": url,
                              "position": c.get("position", "center")})
        bg_id = node.get("cg") or node.get("background")
        choices = []
        for c in node.get("choices", []) or []:
            choices.append({
                "id": str(c.get("id")),
                "label": c.get("label", "继续"),
                "target": str(c.get("target", c.get("next"))),
                "set_flags": c.get("set_flags") or {},
                "requires": c.get("requires") or {},
            })
        entry: Dict[str, Any] = {
            "id": nid,
            "type": node.get("type", "dialogue"),
            "speaker": node.get("speaker", ""),
            "text": node.get("text", ""),
            "chapter": node.get("chapter"),
            "bg": asset_url(bg_id),
            "characters": chars,
            "next": str(node["next"]) if node.get("next") else None,
            "choices": choices,
            "set_flags": node.get("set_flags") or {},
            "bgm": sound_url(nid, "bgm_file", allow_missing=False),
            "sfx": sound_url(nid, "sfx_file", allow_missing=False),
            "voice": sound_url(nid, "voice_file", allow_missing=True),
        }
        nodes[nid] = entry

    start = project.start_node
    start_node = project.nodes[start]
    cover = asset_url(start_node.get("cg") or start_node.get("background"))
    language = str((data.get("project") or {}).get("language") or "zh-CN")
    if not LANG_RE.match(language):
        language = "zh-CN"
    chapters = sorted({str(n.get("chapter")) for n in project.nodes.values()
                       if n.get("chapter") not in (None, "")})
    endings = sum(1 for n in project.nodes.values() if n.get("type") == "end")
    meta = {
        "id": str(project.project_id),
        "title": str(project.title),
        "lang": language,
        "start": start,
        "theme": theme,
        "autosave": bool(project.settings.get("autosave", True)),
        "save_slots": 3,
        "sfx_click": bool(project.settings.get("sfx_click", True)),
        "cover": cover,
        "stats": {"nodes": len(nodes), "chapters": len(chapters), "endings": endings,
                  "assets": len(project.assets)},
    }
    payload = {"meta": meta, "nodes": nodes}
    deduped = list(dict.fromkeys(warnings))
    return payload, deduped


def render_html(project: "G.Project", out_dir: Path, theme: str) -> Tuple[str, Dict[str, Any], List[str]]:
    if theme not in THEMES:
        raise ValueError("未知主题：" + theme + "（可选：" + ", ".join(THEMES) + "）")
    template = load_template()
    payload, warnings = build_payload(project, out_dir, theme)
    meta = payload["meta"]
    # `<` escaped so a story text containing "</script>" can never close the JSON script tag.
    payload_text = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    values = {
        "TITLE": html.escape(meta["title"], quote=True),
        "LANG": html.escape(meta["lang"], quote=True),
        "THEME": html.escape(theme, quote=True),
        "PAYLOAD_JSON": payload_text,
    }
    for name in PLACEHOLDER_RE.findall(template):
        if name not in values:
            raise ValueError(f"模板含未知占位符：{{{{{name}}}}}")
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", value)
    leftover = PLACEHOLDER_RE.findall(template)
    if leftover:
        raise ValueError("模板仍有未替换占位符：" + ", ".join(sorted(set(leftover))))
    return template, payload, warnings


def build(path_str: str, out: Optional[str] = None, theme: str = "midnight",
          check: bool = False) -> Dict[str, Any]:
    config_path = resolve_config(path_str)
    project = G.Project(config_path)  # same validation as the launcher (nodes/choices/flags/assets)
    if out:
        out_path = Path(out).expanduser()
        if out_path.is_dir() or out.endswith(("/", os.sep)) or not out_path.suffix:
            out_path = out_path / "galgame.html"
    else:
        out_path = project.root / "galgame.html"
    out_path = out_path.resolve()
    html_text, payload, warnings = render_html(project, out_path.parent, theme)
    result = {
        "ok": True,
        "project": str(project.config_path),
        "title": project.title,
        "theme": theme,
        "out": None if check else str(out_path),
        "bytes": len(html_text.encode("utf-8")),
        "nodes": len(payload["nodes"]),
        "choices": sum(len(n["choices"]) for n in payload["nodes"].values()),
        "endings": payload["meta"]["stats"]["endings"],
        "warnings": warnings,
        "written": False,
    }
    if check:
        return result
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(f".{out_path.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
    try:
        tmp.write_text(html_text, encoding="utf-8")
        tmp.replace(out_path)
    finally:
        tmp.unlink(missing_ok=True)
    result["written"] = True
    return result


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="galgame_ui_build.py",
        description="用标准 galgame.json 生成可离线双击打开的单文件 HTML 界面（零依赖、无需启动服务）。")
    parser.add_argument("path", nargs="?", default=".", help="Galgame 工程目录或 galgame.json 路径（默认当前目录）")
    parser.add_argument("--out", help="输出 HTML 路径或目录（默认 <工程目录>/galgame.html）")
    parser.add_argument("--theme", default="midnight",
                        help="配色主题：" + " / ".join(THEMES) + "（默认 midnight）")
    parser.add_argument("--check", action="store_true", help="只校验工程与模板并输出清单，不写文件")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    args = parser.parse_args(argv)
    try:
        result = build(args.path, out=args.out, theme=args.theme, check=args.check)
    except Exception as exc:  # project validation / template errors -> concise CLI failure
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        else:
            print("FAIL " + str(exc), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        if result["written"]:
            print("OK " + result["out"])
            print(f"   title={result['title']} theme={result['theme']} nodes={result['nodes']} "
                  f"choices={result['choices']} endings={result['endings']} bytes={result['bytes']}")
        else:
            print(f"CHECK OK nodes={result['nodes']} choices={result['choices']} endings={result['endings']} "
                  f"bytes={result['bytes']}")
        for w in result["warnings"]:
            print("   警告：" + w)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
