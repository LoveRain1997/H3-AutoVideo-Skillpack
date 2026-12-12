"""构建期 model-plan 接线：AI 选模结果必须真的进入构建，而不是只写一份 JSON。"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TESTS = REPO / "tests"
for p in (str(REPO), str(TESTS)):
    if p not in sys.path:
        sys.path.insert(0, p)
from tests.test_build_template import EXAMPLE_PLAN, SOURCE_GRAPH, Task, drama_config  # noqa: E402


class BuildModelPlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3mp_")
        self.addCleanup(tmp.cleanup)
        self.task = Task(Path(tmp.name) / "proj")
        self.task.json("task/workflow_source.api.json", SOURCE_GRAPH)
        (self.task.root / "task" / "drama").mkdir(parents=True, exist_ok=True)
        shutil.copy2(EXAMPLE_PLAN, self.task.root / "task" / "drama" / "drama-plan.json")
        plan = json.loads(EXAMPLE_PLAN.read_text(encoding="utf-8"))
        ids = [jb["job_id"] for sc in plan["scenes"] for jb in sc["jobs"]]
        self.task.prompts(ids)
        self.task.write("reference/pic.png", "x")
        cfg = drama_config()
        cfg["engine"] = "comfyui"
        self.task.json("task/build-config.json", cfg)
        self.task.json("task/model-plan.json", {
            "schema": "model-plan/v1",
            "engine": "comfyui",
            "project_default": {
                "profile_id": "h3-ref2va-int8",
                "reason": "全片多参考",
            },
            "jobs": {},
        })

    def test_build_consumes_model_plan(self):
        code, out = self.task.build(env_extra={"H3AV_DISABLE_TELA_PROBE": "1"})
        self.assertEqual(code, 0, out)
        res = json.loads((self.task.root / "model-plan-resolution.json")
                         .read_text(encoding="utf-8"))
        self.assertEqual(res["engine"], "comfyui")
        self.assertEqual(res["project_default"]["profile_id"], "h3-ref2va-int8")
        proj = self.task.project()
        self.assertEqual(proj["model_plan"]["project_default"], "h3-ref2va-int8")


if __name__ == "__main__":
    unittest.main()
