"""工程策略控制项（reference_assist / shot_execution）与参考解析命令。

钉的是补齐口径里的三条：
- 控制项进参数目录，但不是引擎节点参数（Tela 不出现一镜到底）；
- 走正式 CLI 接口就能改（不需要 --force），值域与引擎限制在保存前校验；
- Job 级一镜到底写到 scenes.overrides.<段 id>，工程级写到顶层块；
- 界面只读构建产物：project resolution 直接吐 reference-resolution.json。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
for p in (str(REPO), str(REPO / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
from tests.test_project_cli import make_project, run_cli  # noqa: E402


def read_cfg(proj: Path) -> dict:
    return json.loads((proj / "task" / "build-config.json").read_text(encoding="utf-8"))


def with_scenes(proj: Path) -> Path:
    """真工程一定有 scenes 块；测试工程补上，才测得到 Job 级写入。"""
    cfg = read_cfg(proj)
    cfg["scenes"] = {"from": "list",
                     "list": [{"id": "S01", "seconds": 5}, {"id": "S02", "seconds": 5}]}
    (proj / "task" / "build-config.json").write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return proj


class ControlCatalogTests(unittest.TestCase):
    def test_comfyui_catalog_exposes_both_controls(self):
        with tempfile.TemporaryDirectory() as td:
            home, proj = Path(td) / "home", make_project(Path(td) / "proj")
            code, out, _ = run_cli(["params", "list", "--project", str(proj), "--json"], home)
            self.assertEqual(code, 0)
            ids = [c["control_id"] for c in json.loads(out)["project_controls"]]
            self.assertEqual(ids, ["reference_assist.enabled", "shot_execution.mode"])

    def test_tela_catalog_hides_single_take(self):
        with tempfile.TemporaryDirectory() as td:
            home, proj = Path(td) / "home", make_project(Path(td) / "proj", engine="tela")
            code, out, _ = run_cli(["params", "list", "--project", str(proj), "--json"], home)
            self.assertEqual(code, 0)
            ids = [c["control_id"] for c in json.loads(out)["project_controls"]]
            self.assertEqual(ids, ["reference_assist.enabled"])

    def test_controls_are_not_engine_node_parameters(self):
        with tempfile.TemporaryDirectory() as td:
            home, proj = Path(td) / "home", make_project(Path(td) / "proj")
            _, out, _ = run_cli(["params", "list", "--project", str(proj), "--json"], home)
            cat = json.loads(out)
            for pid in ("reference_assist.enabled", "shot_execution.mode"):
                self.assertNotIn(pid, [e["parameter_id"] for e in cat["parameters"]])
                self.assertNotIn(pid, [e.get("ledger_id") for e in cat["parameters"]])


class ControlWriteTests(unittest.TestCase):
    def test_reference_assist_is_written_without_force(self):
        with tempfile.TemporaryDirectory() as td:
            home, proj = Path(td) / "home", make_project(Path(td) / "proj")
            code, out, err = run_cli(["config", "set", str(proj),
                                      "reference_assist.enabled", "true"], home)
            self.assertEqual(code, 0, err)
            self.assertTrue(read_cfg(proj)["reference_assist"]["enabled"])
            code, out, _ = run_cli(["config", "get", str(proj),
                                    "reference_assist.enabled", "--json"], home)
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertTrue(data["value"])
            self.assertEqual(data["source"], "project")

    def test_job_level_single_take_lands_in_scene_overrides(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            proj = with_scenes(make_project(Path(td) / "proj"))
            code, out, err = run_cli(["config", "set", str(proj), "shot_execution.mode",
                                      "single_take", "--layer", "job", "--job", "S02"], home)
            self.assertEqual(code, 0, err)
            cfg = read_cfg(proj)
            self.assertEqual(cfg["scenes"]["overrides"]["S02"]["shot_execution"]["mode"],
                             "single_take")
            self.assertNotIn("shot_execution", json.dumps(cfg.get("shot_execution") or {}))

    def test_resetting_job_to_normal_removes_the_override(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            proj = with_scenes(make_project(Path(td) / "proj"))
            run_cli(["config", "set", str(proj), "shot_execution.mode", "single_take",
                     "--layer", "job", "--job", "S02"], home)
            code, _, err = run_cli(["config", "set", str(proj), "shot_execution.mode", "normal",
                                    "--layer", "job", "--job", "S02"], home)
            self.assertEqual(code, 0, err)
            self.assertNotIn("S02", (read_cfg(proj).get("scenes") or {}).get("overrides") or {})

    def test_project_level_single_take_is_rejected_on_tela(self):
        with tempfile.TemporaryDirectory() as td:
            home, proj = Path(td) / "home", make_project(Path(td) / "proj", engine="tela")
            code, _, err = run_cli(["config", "set", str(proj), "shot_execution.mode",
                                    "single_take"], home)
            self.assertEqual(code, 2)
            self.assertIn("Tela", err)

    def test_bad_enum_value_is_rejected_before_writing(self):
        with tempfile.TemporaryDirectory() as td:
            home, proj = Path(td) / "home", make_project(Path(td) / "proj")
            code, _, err = run_cli(["config", "set", str(proj), "shot_execution.mode", "oner"],
                                   home)
            self.assertEqual(code, 2)
            self.assertIn("normal / single_take", err)
            self.assertFalse((read_cfg(proj).get("shot_execution") or {}).get("mode"))

    def test_job_layer_requires_a_job_id(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            proj = with_scenes(make_project(Path(td) / "proj"))
            code, _, err = run_cli(["config", "set", str(proj), "shot_execution.mode",
                                    "single_take", "--layer", "job"], home)
            self.assertEqual(code, 2)
            self.assertIn("--job", err)

    def test_nonexistent_job_is_rejected_before_writing(self):
        """写不存在的段等于没写：保存前就要拦，别留孤立覆盖。"""
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            proj = with_scenes(make_project(Path(td) / "proj"))   # project.json 只有 S01/S02
            code, _, err = run_cli(["config", "set", str(proj), "shot_execution.mode",
                                    "single_take", "--layer", "job", "--job", "S099"], home)
            self.assertEqual(code, 2)
            self.assertIn("S099", err)
            self.assertIn("不在 project.json", err)
            overrides = (read_cfg(proj).get("scenes") or {}).get("overrides") or {}
            self.assertEqual(overrides, {})


class ResolutionCommandTests(unittest.TestCase):
    def _resolution(self) -> dict:
        return {
            "schema": "reference-resolution/v1", "engine": "comfyui", "slot_limit": 4,
            "reference_assist": {"enabled": True},
            "segments": {
                "S02": {
                    "inherit_chain": ["S01"],
                    "shot_execution": {"mode": "single_take", "source": "job", "injected": True},
                    "references": [
                        {"asset_id": "<Picture 1>", "file": "reference/char.png",
                         "source": "reference/char.png", "role": "identity_costume",
                         "picture_label": "<Picture 1>", "input_slot": "58:image",
                         "inherited_from": "project"},
                        {"asset_id": "<Picture 2>", "file": "refs/cropped/char_ab12_0_0_512x768.png",
                         "source": "reference/char.png", "role": "prop",
                         "crop": {"left": 0, "top": 0, "width": 512, "height": 768},
                         "source_sha256": "a" * 64, "file_sha256": "b" * 64,
                         "picture_label": "<Picture 2>", "input_slot": "58:image_1",
                         "inherited_from": "S01"},
                    ],
                }
            },
        }

    def test_reads_the_build_artifact(self):
        with tempfile.TemporaryDirectory() as td:
            home, proj = Path(td) / "home", make_project(Path(td) / "proj")
            (proj / "reference-resolution.json").write_text(
                json.dumps(self._resolution(), ensure_ascii=False), encoding="utf-8")
            code, out, _ = run_cli(["project", "resolution", str(proj), "--json"], home)
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual(data["segments"]["S02"]["shot_execution"]["mode"], "single_take")
            self.assertEqual(data["segments"]["S02"]["references"][1]["crop"]["width"], 512)

    def test_missing_artifact_is_a_clear_failure(self):
        with tempfile.TemporaryDirectory() as td:
            home, proj = Path(td) / "home", make_project(Path(td) / "proj")
            code, _, err = run_cli(["project", "resolution", str(proj)], home)
            self.assertEqual(code, 2)
            self.assertIn("reference-resolution.json", err)


class UiViewModelTests(unittest.TestCase):
    def _vm(self):
        import importlib.util
        path = REPO / "apps" / "h3av_ui" / "view_model.py"
        spec = importlib.util.spec_from_file_location("_h3_vm", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_control_rows_show_value_and_scope(self):
        vm = self._vm()
        rows = vm.control_rows({"project_controls": [{
            "control_id": "shot_execution.mode", "label": "镜头执行",
            "value": "single_take", "scope": ["project", "job"],
            "compatibility": {"notes": ["Tela 没有一镜到底能力"]}}]})
        self.assertEqual(rows[0][0], "shot_execution.mode")
        self.assertEqual(rows[0][2], "single_take")
        self.assertIn("job", rows[0][3])
        self.assertIn("Tela", rows[0][4])

    def test_resolution_tree_groups_by_segment_and_shows_crop(self):
        vm = self._vm()
        doc = ResolutionCommandTests()._resolution()
        rows = vm.resolution_tree(doc)
        seg = [r for r in rows if r[0] == "seg:S02"][0]
        self.assertIn("single_take", seg[2])
        self.assertIn("已注入", seg[2])
        self.assertEqual(seg[3][0], "继承链 S01")
        children = [r for r in rows if r[1] == "seg:S02"]
        self.assertEqual(len(children), 2)
        self.assertIn("来源 S01 / 裁剪派生", children[1][3][0])
        crops = [r for r in rows if r[0].startswith("crop:S02")]
        self.assertEqual(len(crops), 1)
        self.assertIn("512×768", crops[0][3][0])

    def test_resolution_tree_marks_independent_segment(self):
        vm = self._vm()
        rows = vm.resolution_tree({"segments": {"S01": {"inherit_chain": [],
                                                       "references": []}}})
        self.assertEqual(rows[0][3][0], "（独立声明）")

    def test_window_modules_compile(self):
        """界面模块没有屏幕也能验：语法坏掉不该等到开窗口才发现。"""
        import py_compile
        for name in ("app.py", "service.py", "view_model.py"):
            py_compile.compile(str(REPO / "apps" / "h3av_ui" / name), doraise=True)

    def test_policy_help_matches_real_capability(self):
        """提示文案不能把「工程默认」说成「只能写 Job 层」。"""
        src = (REPO / "apps" / "h3av_ui" / "app.py").read_text(encoding="utf-8")
        self.assertIn("段 id 留空", src)
        self.assertIn("只覆盖该 Job", src)
        self.assertNotIn("段 id 必填", src)


if __name__ == "__main__":
    unittest.main()
