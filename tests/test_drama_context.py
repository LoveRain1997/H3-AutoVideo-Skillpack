# -*- coding: utf-8 -*-
"""生成上下文编译器：八节完整性、引用闭合、错误路径与集成断言。

关键断言：上下文确实携带用户原话、人物锚定、时间轴与验收标准——
"模型实际收到"由调用方传入保证，这里验证编译产物包含全部必备内容。
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
V3 = REPO / "examples" / "drama" / "director-plan-v3.example.json"
CONTRACT = REPO / "examples" / "drama" / "drama-contract.example.json"
TOOL = REPO / "tools" / "build_drama_generation_context.py"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


compiler = _load("build_drama_generation_context")


class CompileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def compile_to_dir(self, plan=V3, contract=CONTRACT):
        out = Path(self.tmp.name) / "ctx"
        r = subprocess.run([sys.executable, "-X", "utf8", str(TOOL), str(plan), str(contract),
                            "--out", str(out)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        return r, out

    def test_all_scenes_compiled_with_eight_sections(self):
        r, out = self.compile_to_dir()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        files = sorted(p.name for p in out.glob("scene_*.json"))
        self.assertEqual(files, ["scene_SC01.json", "scene_SC02.json"])
        for f in out.glob("scene_*.json"):
            c = json.loads(f.read_text(encoding="utf-8"))
            for section in ("user_intent", "sources", "dramatic_purpose",
                            "characters_assets", "technique_decisions",
                            "performance_timeline", "camera_timeline", "acceptance"):
                self.assertTrue(c.get(section), f"{f.name}: section {section} empty")

    def test_context_carries_user_requests_and_priority(self):
        _, out = self.compile_to_dir()
        c = json.loads((out / "scene_SC01.json").read_text(encoding="utf-8"))
        self.assertTrue(any("旧事" in r for r in c["user_intent"]["verbatim_requests"]))
        self.assertEqual(c["user_intent"]["constraint_priority"][0], "user_requests")
        self.assertTrue(any("不要改写" in x for x in c["user_intent"]["verbatim_requests"]))
        self.assertTrue(any("逐字保留" in x for x in c["user_intent"]["immutable_conditions"]))

    def test_context_carries_characters_and_timeline(self):
        _, out = self.compile_to_dir()
        c = json.loads((out / "scene_SC02.json").read_text(encoding="utf-8"))
        chars = {x.get("character_id") for x in c["characters_assets"]["characters"]}
        self.assertEqual(chars, {"林", "来客"})
        s05 = c["camera_timeline"][1]
        self.assertEqual(s05["camera_events"][0]["mode"], "moving")
        self.assertEqual(s05["camera_events"][0]["trigger_event_id"], "P01")
        self.assertEqual(c["performance_timeline"][0]["performance_events"][0]["sync_mode"],
                         "action_leads")
        # 验收标准与执行提示都在
        self.assertTrue(any("逐字" in x for x in c["acceptance"]["hard_requirements"]))
        self.assertTrue(any("Before composing the H3 prompt" in n
                            for n in c["acceptance"]["execution_notes"]))

    def test_line_reference_closure_enforced(self):
        plan = json.loads(V3.read_text(encoding="utf-8"))
        for sc in plan["scenes"]:
            for jb in sc["jobs"]:
                tl = jb.get("timeline") or {}
                for ev in tl.get("performance_events") or []:
                    ev["line_id"] = "L99"
        bad = Path(self.tmp.name) / "plan.json"
        bad.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        r, _ = self.compile_to_dir(plan=bad)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("L99", r.stdout + r.stderr)

    def test_incomplete_contract_fails(self):
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        contract["acceptance"]["hard_requirements"] = []
        bad = Path(self.tmp.name) / "contract.json"
        bad.write_text(json.dumps(contract, ensure_ascii=False), encoding="utf-8")
        r, _ = self.compile_to_dir(contract=bad)
        self.assertNotEqual(r.returncode, 0)

    def test_scene_filter(self):
        r, out = self.compile_to_dir()
        args = [sys.executable, "-X", "utf8", str(TOOL), str(V3), str(CONTRACT),
                "--out", str(Path(self.tmp.name) / "ctx_single"), "--scene", "SC01"]
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        self.assertEqual(r.returncode, 0)
        single = Path(self.tmp.name) / "ctx_single"
        self.assertEqual([p.name for p in single.glob("scene_*.json")], ["scene_SC01.json"])


if __name__ == "__main__":
    unittest.main()
