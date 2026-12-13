#!/usr/bin/env python3
"""Regression: tools/add_lora.py against both bundled LoRA mechanisms.

Covers the qwen image base's Power Lora Loader (rgthree dynamic lora_* slots,
no server-side limit) and the dance/drama LoraLoaderModelOnly chain insert /
replace paths. Runs the real CLIs via subprocess (no ComfyUI needed).
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "add_lora.py"
UI2API = ROOT / "tools" / "workflow-tools" / "ui_to_api.py"
QWEN_UI = ROOT / "templates" / "qwen21-image" / "qwen21-图生图-ui.json"


def run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable] + [str(a) for a in args],
                          capture_output=True, text=True)


def main() -> int:
    fails = []
    tmp = Path(tempfile.mkdtemp())

    def check(name, cond, detail=""):
        print(("PASS" if cond else "FAIL"), name, "" if cond else detail)
        if not cond:
            fails.append(f"{name}: {detail}")

    # ---- 真实 qwen 底料：ui_to_api 现场转换 → Power Lora Loader 追加 ----
    api_path = tmp / "image.api.json"
    r = run([UI2API, QWEN_UI, "-o", api_path])
    check("T1 qwen 底料转换成功", r.returncode == 0, r.stderr[-200:])

    out1 = tmp / "image.lora2.json"
    r = run([TOOL, api_path, "--manual", "--lora", "电影感loraV1.0正式版.safetensors",
             "--strength", "0.8", "--out", out1])
    check("T2 Power Lora Loader 追加成功", r.returncode == 0, (r.stderr or r.stdout)[-200:])
    g = json.loads(out1.read_text(encoding="utf-8"))
    l2 = g["3"]["inputs"].get("lora_2")
    check("T3 lora_2 追加且格式正确",
          l2 == {"on": True, "lora": "电影感loraV1.0正式版.safetensors", "strength": 0.8}, l2)
    check("T4 原有 lora_1 未被破坏",
          g["3"]["inputs"]["lora_1"]["lora"].endswith("一致性无偏移_GH_V1.0.safetensors"))

    out2 = tmp / "image.lora3.json"
    r = run([TOOL, out1, "--manual", "--lora", "b.safetensors", "--off", "--out", out2])
    check("T5 第二次追加编号连续（max+1）", r.returncode == 0, (r.stderr or r.stdout)[-200:])
    g2 = json.loads(out2.read_text(encoding="utf-8"))
    check("T6 lora_3 on=false 预登记",
          g2["3"]["inputs"].get("lora_3") == {"on": False, "lora": "b.safetensors", "strength": 1.0},
          g2["3"]["inputs"].get("lora_3"))

    out2b = tmp / "image.strengthTwo.json"
    r = run([TOOL, api_path, "--manual", "--lora", "b.safetensors", "--clip-strength", "0.5", "--out", out2b])
    g2b = json.loads(out2b.read_text(encoding="utf-8"))
    check("T7 clip-strength 写入 strengthTwo",
          g2b["3"]["inputs"]["lora_2"].get("strengthTwo") == 0.5,
          g2b["3"]["inputs"].get("lora_2"))

    # ---- LoraLoaderModelOnly：插链 / 替换（dance/drama 机制） ----
    mo = tmp / "video.api.json"
    mo.write_text(json.dumps({
        "4": {"class_type": "UNETLoader",
              "inputs": {"unet_name": "x.safetensors", "weight_dtype": "default"}},
        "169": {"class_type": "LoraLoaderModelOnly",
                "inputs": {"model": ["4", 0], "lora_name": "a.safetensors",
                           "strength_model": 0.6}},
        "26": {"class_type": "CFGGuider", "inputs": {"model": ["169", 0], "cfg": 1}},
        "13": {"class_type": "SaveVideo", "inputs": {"images": ["26", 1]}},
    }, ensure_ascii=False), encoding="utf-8")

    out3 = tmp / "video.add.json"
    r = run([TOOL, mo, "--manual", "--lora", "DANCE-minimax-h3.safetensors", "--strength", "1.0",
             "--out", out3])
    check("T8 LoraLoaderModelOnly 插链成功", r.returncode == 0, (r.stderr or r.stdout)[-200:])
    g3 = json.loads(out3.read_text(encoding="utf-8"))
    check("T9 新节点串在 169 之后且下游改接",
          g3["170"]["inputs"]["model"] == ["169", 0]
          and g3["170"]["inputs"]["lora_name"] == "DANCE-minimax-h3.safetensors"
          and g3["26"]["inputs"]["model"] == ["170", 0],
          json.dumps({k: g3.get(k, {}).get("inputs") for k in ("169", "170", "26")}, ensure_ascii=False))
    check("T10 原节点 lora_name 保持不动", g3["169"]["inputs"]["lora_name"] == "a.safetensors")

    out4 = tmp / "video.replace.json"
    r = run([TOOL, mo, "--manual", "--lora", "b.safetensors", "--strength", "0.9",
             "--replace", "--out", out4])
    g4 = json.loads(out4.read_text(encoding="utf-8"))
    check("T11 --replace 替换不插节点",
          g4["169"]["inputs"]["lora_name"] == "b.safetensors"
          and g4["169"]["inputs"]["strength_model"] == 0.9
          and "170" not in g4, g4["169"]["inputs"])

    # ---- 守卫 ----
    r = run([TOOL, mo, "--manual", "--lora", "b.safetensors", "--out", mo])
    check("T12 禁止覆盖原文件", r.returncode != 0)
    ui_fmt = tmp / "ui.json"
    ui_fmt.write_text(json.dumps({"nodes": [], "links": []}), encoding="utf-8")
    r = run([TOOL, ui_fmt, "--manual", "--lora", "b.safetensors", "--out", tmp / "x.json"])
    check("T13 UI 格式被拒绝并提示先转换", r.returncode != 0 and "ui_to_api" in (r.stderr or "") + (r.stdout or ""))

    multi = tmp / "multi.json"
    multi.write_text(json.dumps({
        "1": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["0", 0], "lora_name": "a", "strength_model": 1}},
        "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": "b", "strength_model": 1}},
        "3": {"class_type": "SaveVideo", "inputs": {"images": ["2", 0]}},
    }), encoding="utf-8")
    r = run([TOOL, multi, "--manual", "--lora", "c.safetensors", "--out", tmp / "y.json"])
    check("T14 多候选要求 --node", r.returncode != 0 and "--node" in (r.stderr or "") + (r.stdout or ""))
    r = run([TOOL, multi, "--manual", "--lora", "c.safetensors", "--node", "2", "--replace", "--out", tmp / "y.json"])
    gy = json.loads((tmp / "y.json").read_text(encoding="utf-8"))
    check("T15 --node 指定目标生效", r.returncode == 0 and gy["2"]["inputs"]["lora_name"] == "c.safetensors")

    if fails:
        print("TEST FAILED")
        for f in fails:
            print("  - " + f)
        return 1
    print("TEST OK: add_lora covers Power Lora Loader + LoraLoaderModelOnly + guards")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


class ScriptRegressionTests(unittest.TestCase):
    """脚本式回归也要被 pytest 收集，否则全量绿是假的（见 tests/test_suite_hygiene.py）。"""

    def test_script_reports_ok(self):
        self.assertEqual(main(), 0, "脚本式回归失败：看上面的 FAIL 行")
