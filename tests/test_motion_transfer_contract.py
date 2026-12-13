#!/usr/bin/env python3
"""Regression: motion_transfer mode + template shape match Runner contract."""
from __future__ import annotations

import ast
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    fails = []

    # 1) detect_mode accepts explicit motion_transfer and falls back on video_ref
    src = (ROOT / "runner" / "run_all.py").read_text(encoding="utf-8")
    ast.parse(src)
    m = re.search(r"def detect_mode\(cfg\):.*?(?=\ndef )", src, re.S)
    if not m:
        fails.append("detect_mode not found")
    else:
        body = m.group(0)
        if '"motion_transfer"' not in body:
            fails.append("detect_mode still rejects motion_transfer")
        if 'cfg.get("source_video")' not in body or "video_ref" not in body:
            fails.append("detect_mode missing video_ref/source_video fallback")

    # 2) template uses Runner's scene/ref_files/video_ref + top-level workflow
    tpl = json.loads((ROOT / "examples" / "motion-transfer" / "project.template.json").read_text(encoding="utf-8"))
    if tpl.get("mode") != "motion_transfer":
        fails.append("template mode is not motion_transfer")
    if "scenes" not in tpl or "segments" in tpl:
        fails.append("template uses segments[] instead of Runner scenes[]")
    if "input" in tpl or "video_workflow" not in tpl or "video_map" not in tpl:
        fails.append("template keeps input.* wrapper instead of top-level workflow fields")
    for sc in tpl.get("scenes", []):
        for key in ("ref_files", "video_ref", "seconds", "prompt"):
            if key not in sc:
                fails.append(f"template scene {sc.get('id')} missing {key}")

    # 3) schema defines video_ref used by template/Runner
    schema = json.loads((ROOT / "schemas" / "project.schema.json").read_text(encoding="utf-8"))
    props = schema.get("properties", {})
    scenes_node = props.get("scenes", {})
    item = scenes_node.get("items", {}) if isinstance(scenes_node, dict) else {}
    sp = item.get("properties", {})
    if "video_ref" not in sp:
        fails.append("project.schema.json does not define scenes[].video_ref")

    if fails:
        print("TEST FAILED")
        for f in fails:
            print("  - " + f)
        return 1
    print("TEST OK: motion_transfer mode + template + schema contract")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


class ScriptRegressionTests(unittest.TestCase):
    """这个文件原来是脚本式回归：pytest 收集 0 条，全量绿不代表它跑过。

    入口保持脚本可用（方便单跑），同时让 pytest 真收集到一条。
    """

    def test_script_reports_ok(self):
        self.assertEqual(main(), 0, "脚本式回归失败：看上面的 TEST FAILED / FAIL 行")
