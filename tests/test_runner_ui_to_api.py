#!/usr/bin/env python3
"""Regression: Runner's embedded UI->API converter matches the standalone tool.

Loads both converter implementations by AST-extracting their helper functions
(no ComfyUI needed) and feeds them the same UI document, including a NEW-style
dict widgets_values (previously caused KeyError: 0 in Runner).
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "runner" / "run_all.py"
TOOL = ROOT / "tools" / "workflow-tools" / "ui_to_api.py"


def load_converter(path: Path, extra_names: set[str]) -> dict:
    """Execute only converter functions/constants from a file in a sandbox."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    wanted = ("SKIP_TYPES", "OUTPUT_CLASSES", "WIDGET_TYPES", "_scope_warns",
              "UI_ONLY_WIDGETS", "_is_ui_only_widget", "_restore_named_widgets",
              "is_ui_format", "_Scope", "_norm_links", "_build_scope",
              "_resolve", "ui_to_api") + tuple(sorted(extra_names))
    nodes = []
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in wanted:
            nodes.append(n)
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            names = [t.id for t in targets if isinstance(t, ast.Name)]
            if any(x in wanted for x in names):
                nodes.append(n)
        elif isinstance(n, ast.ImportFrom):
            nodes.append(n)
    mod = ast.Module(body=nodes, type_ignores=[])
    ast.fix_missing_locations(mod)
    ns: dict = {}
    exec(compile(mod, str(path), "exec"), ns)
    return ns


def ui_doc(widgets) -> dict:
    """Minimal UI-format doc: 1 LoadImage -> 1 SaveImage; widgets either list or dict."""
    return {
        "nodes": [
            {"id": 1, "type": "LoadImage", "widgets_values": widgets,
             "inputs": [{"name": "image", "widget": {"name": "image"}, "type": "STRING"}],
             "outputs": [{"name": "IMAGE", "links": [10]}]},
            {"id": 2, "type": "SaveImage", "widgets_values": ["out"],
             "inputs": [{"name": "images", "link": 10, "type": "IMAGE"},
                        {"name": "filename_prefix", "widget": {"name": "filename_prefix"}, "type": "STRING"}],
             "outputs": []},
        ],
        "links": [[10, 1, 0, 2, 0, "IMAGE"]],
    }


def main() -> int:
    fails = []
    runner = load_converter(RUNNER, set())
    tool = load_converter(TOOL, set())

    # 1) NEW-style dict widgets_values: both must produce a valid graph.
    for label, ns in (("runner", runner), ("tool", tool)):
        try:
            api, warns = ns["ui_to_api"](ui_doc({"image": "char.png"}))
            if not isinstance(api.get("1", {}).get("inputs", {}).get("image"), str):
                fails.append(f"{label}: dict widgets_values did not set image input")
        except Exception as ex:
            fails.append(f"{label}: dict widgets_values raised {type(ex).__name__}: {ex}")

    # 2) two implementations must agree on the basic graph
    try:
        a, _ = runner["ui_to_api"](ui_doc({"image": "char.png"}))
        b, _ = tool["ui_to_api"](ui_doc({"image": "char.png"}))
        if a != b:
            fails.append(f"converter output differs:\n runner={a}\n tool={b}")
    except Exception as ex:
        fails.append(f"comparison failed: {ex}")

    # 3) virtual node warning present in both
    doc = ui_doc({"image": "char.png"})
    doc["nodes"][0]["type"] = "GetNode"
    for label, ns in (("runner", runner), ("tool", tool)):
        try:
            _, warns = ns["ui_to_api"](doc)
            if not any("[VIRTUAL NODE]" in w for w in warns):
                fails.append(f"{label}: missing [VIRTUAL NODE] warning")
        except Exception as ex:
            fails.append(f"{label}: virtual-node case raised {ex}")

    # 4) pure-widget node (no inputs entries) must get widgets_values_named restored
    #    in both implementations; UI-only widgets (divider/buttons) must stay out.
    named_doc = {
        "nodes": [
            {"id": 1, "type": "CLIPLoader", "mode": 0,
             "widgets_values": ["a.safetensors", "default"],
             "widgets_values_named": {"clip_name": "a.safetensors", "type": "default",
                                      "device": "default"},
             "inputs": [],
             "outputs": [{"name": "CLIP", "links": [10]}]},
            {"id": 2, "type": "SaveImage", "mode": 0,
             "inputs": [{"name": "clip", "link": 10, "type": "CLIP"},
                        {"name": "model", "link": 11, "type": "MODEL"}],
             "outputs": []},
            {"id": 3, "type": "Power Lora Loader (rgthree)", "mode": 0,
             "widgets_values_named": {"divider": {}, "lora_1": {"on": True, "lora": "x.safetensors",
                                                               "strength": 0.7},
                                      "➕ Add Lora": ""},
             "inputs": [],
             "outputs": [{"name": "MODEL", "links": [11]}]},
        ],
        "links": [[10, 1, 0, 2, 0, "CLIP"], [11, 3, 0, 2, 1, "MODEL"]],
    }
    for label, ns in (("runner", runner), ("tool", tool)):
        try:
            api, _ = ns["ui_to_api"](named_doc)
            ins = api.get("1", {}).get("inputs", {})
            if ins.get("clip_name") != "a.safetensors":
                fails.append(f"{label}: widgets_values_named not restored: {ins}")
            l3 = api.get("3", {}).get("inputs", {})
            if l3.get("lora_1") != {"on": True, "lora": "x.safetensors", "strength": 0.7}:
                fails.append(f"{label}: lora_1 not restored: {l3}")
            if any(k in l3 for k in ("divider", "➕ Add Lora")):
                fails.append(f"{label}: UI-only widgets leaked into API: {l3}")
        except Exception as ex:
            fails.append(f"{label}: named-widget case raised {ex}")

    if fails:
        print("TEST FAILED")
        for f in fails:
            print("  - " + f)
        return 1
    print("TEST OK: dict widgets + virtual-node warning + runner/tool parity")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
