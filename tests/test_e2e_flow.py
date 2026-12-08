# -*- coding: utf-8 -*-
"""四路线固定测试流的回归测试：跑 tools/e2e_flow.py 并断言结构约束。

覆盖：工作区生命周期、动作迁移 ≤15s 切割（反推/降级硬切标注）、逐段提示词、
批量迁移映射、galgame 结构模板、最低清晰度 0.3MP。合成 fixture，不触真实生成。"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "e2e_flow.py"


class E2EFlow(unittest.TestCase):
    def test_four_routes_flow_all_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([sys.executable, str(TOOL), "--root", tmp],
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=300)
            self.assertEqual(r.returncode, 0, r.stdout[-800:] + r.stderr[-400:])
            report = json.loads((Path(tmp) / "e2e_flow_report.json").read_text(encoding="utf-8"))
            self.assertTrue(report["results"])
            self.assertTrue(all(x["status"] == "PASS" for x in report["results"]),
                            report["results"])
            self.assertEqual(report["min_megapixels"], 0.3)
            self.assertEqual(report["mt_max_segment_seconds"], 15.0)

    def test_mt_segments_respect_15s_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, str(TOOL), "--root", tmp],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=300)
            mt_roots = list(Path(tmp).glob("*_motion_transfer_qa_flow_v*"))
            self.assertEqual(len(mt_roots), 1)
            plan = json.loads((mt_roots[0] / "task" / "segment_plan.json")
                              .read_text(encoding="utf-8"))
            segs = plan["segments"]
            self.assertTrue(segs)
            self.assertTrue(all(s["seconds"] <= 15.05 for s in segs),
                            [s["seconds"] for s in segs])
            self.assertIn(plan["method"], ("N-to-N-unified", "scene-detect",
                                           "fixed-cap(无场景点，降级硬切)"))
            self.assertEqual(plan["source_count"], 2, "N-to-N 必须覆盖 2 个源视频")
            # N 份反推报告全部在案，且统一迁移方案晚于全部反推
            reverse = list((mt_roots[0] / "reverse-engineering").glob("source*.json"))
            self.assertEqual(len(reverse), 2)
            joint = json.loads((mt_roots[0] / "master" / "motion-sequence.json")
                               .read_text(encoding="utf-8"))
            self.assertEqual(joint["source_count"], 2)
            self.assertEqual(len(joint["reverse_reports"]), 2)
            self.assertTrue(all(json.loads(p.read_text(encoding="utf-8"))["observed"]
                                for p in reverse))
            # 复述确认门：QA fixture 已签收后才允许存在迁移提示词
            confirm = json.loads((mt_roots[0] / "task" / "confirmation_record.json")
                                 .read_text(encoding="utf-8"))
            self.assertTrue(confirm["confirmed"])
            self.assertEqual(confirm["signed_by"], "qa-fixture")
            # 逐段提示词与批量迁移映射
            cfg = json.loads((mt_roots[0] / "task" / "build-config.json")
                             .read_text(encoding="utf-8"))
            self.assertEqual(len(cfg["scenes"]["list"]), len(segs))
            for sc in cfg["scenes"]["list"]:
                self.assertIn("video_ref", sc)
                self.assertIn("synthetic_fixture", sc["prompt"])

    def test_manifest_inputs_registered_with_sha(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, str(TOOL), "--root", tmp],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=300)
            dance = list(Path(tmp).glob("*_dance_qa_flow_v*"))[0]
            m = json.loads((dance / "project.manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(len(m["source_inputs"]), 2)
            for e in m["source_inputs"]:
                self.assertRegex(e["sha256"], r"^[0-9a-f]{64}$")
                self.assertTrue(e["readonly"])


if __name__ == "__main__":
    unittest.main()
