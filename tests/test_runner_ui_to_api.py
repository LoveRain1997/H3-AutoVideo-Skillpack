#!/usr/bin/env python3
"""Regression: Runner's embedded UI->API converter matches the standalone tool.

Loads both converter implementations by AST-extracting their helper functions
(no ComfyUI needed) and feeds them the same UI document, including a NEW-style
dict widgets_values (previously caused KeyError: 0 in Runner).
"""
from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "runner" / "run_all.py"
TOOL = ROOT / "tools" / "workflow-tools" / "ui_to_api.py"


def _is_main_guard(node: ast.AST) -> bool:
    return isinstance(node, ast.If) and "__name__" in ast.dump(node.test)


def load_converter(path: Path) -> dict:
    """整体执行文件的顶层定义，只跳过 `if __name__ == "__main__"` 块。

    这里原来维护一份 wanted 名称白名单：工具里新增一个顶层常量就 NameError
    （tools/workflow-tools/ui_to_api.py 的 PRODUCT_OUTPUT_CLASSES 就是这么炸的），
    而 pytest 从没收集过本文件，坏了没人知道。白名单删掉，改成整体执行——
    新增任何常量/函数都自动带上，不再需要手同步。
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mod = ast.Module(body=[n for n in tree.body if not _is_main_guard(n)], type_ignores=[])
    ast.fix_missing_locations(mod)
    ns: dict = {"__file__": str(path), "__name__": "_loaded_" + path.stem}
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
    runner = load_converter(RUNNER)
    tool = load_converter(TOOL)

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


class ScriptRegressionTests(unittest.TestCase):
    """脚本式回归也要被 pytest 收集，否则全量绿是假的（见 tests/test_suite_hygiene.py）。"""

    def test_script_reports_ok(self):
        self.assertEqual(main(), 0, "脚本式回归失败：看上面的 TEST OK / FAIL 行")
