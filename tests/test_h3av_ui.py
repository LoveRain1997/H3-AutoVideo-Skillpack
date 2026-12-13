"""本机图形界面（apps/h3av_ui）回归测试。

钉的是这几件事：
  1. 后端只经命令行（唯一执行入口），不 import 任何界面框架；
  2. 表格数据是纯函数（没有屏幕也能测，行对不对一眼看得见）；
  3. 界面本身能起来（没有桌面会话就跳过），且不引任何外部资源；
  4. 改参数、跑构建都真的落到工程文件 / 子进程上。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from apps.h3av_ui import view_model as vm  # noqa: E402
from apps.h3av_ui.service import CliError, H3avService  # noqa: E402

CF_GRAPH = {
    "170": {"class_type": "UNETLoader",
            "inputs": {"unet_name": "h3.safetensors", "weight_dtype": "default"}},
    "123": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
    "167": {"class_type": "BasicScheduler",
            "inputs": {"model": ["170", 0], "scheduler": "simple", "steps": 20, "denoise": 1}},
}


def make_project(root: Path, *, parameters=None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "task").mkdir(parents=True, exist_ok=True)
    (root / "workflow.api.json").write_text(json.dumps(CF_GRAPH, ensure_ascii=False, indent=2),
                                             encoding="utf-8")
    cfg = {
        "schema": "build-config/v1", "mode": "dance", "engine": "comfyui",
        "workflows": [{"file": "workflow.api.json"}],
        "video_workflow": "workflow.api.json",
    }
    if parameters is not None:
        cfg["parameters"] = parameters
    (root / "task" / "build-config.json").write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "project.json").write_text(json.dumps({
        "engine": "comfyui", "mode": "dance", "video_workflow": "workflow.api.json",
        "scenes": [{"id": "S01"}, {"id": "S02"}],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return root


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.home = Path(self.td.name) / "home"
        self.old_home = os.environ.get("H3AV_HOME")
        os.environ["H3AV_HOME"] = str(self.home)
        self.service = H3avService(repo=REPO)

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop("H3AV_HOME", None)
        else:
            os.environ["H3AV_HOME"] = self.old_home
        self.td.cleanup()

    def test_no_ui_framework_is_imported_by_the_backend(self):
        """后端不 import 界面框架：没有图形环境照样跑。"""
        self.assertNotIn("PySide6", sys.modules)
        self.assertNotIn("tkinter", sys.modules)

    def test_cli_path_points_at_the_one_entry(self):
        self.assertEqual(self.service.cli, REPO / "scripts" / "h3av.py")

    @unittest.skipUnless(os.name == "nt", "Windows console flag only")
    def test_cli_does_not_flash_a_console_window(self):
        with mock.patch("subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, "{}", "")
            self.service._run(["version"])
            kwargs = run.call_args.kwargs
            self.assertEqual(kwargs.get("creationflags"), 0x08000000)

    def test_project_roundtrip(self):
        proj = make_project(Path(self.td.name) / "proj")
        self.assertEqual(self.service.list_projects(), [])
        self.service.add_project(str(proj))
        rows = self.service.list_projects()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["engine"], "comfyui")
        state = self.service.show_project(str(proj))
        self.assertEqual(state["scenes"], 2)
        self.service.remove_project(str(proj))
        self.assertEqual(self.service.list_projects(), [])

    def test_set_parameter_writes_the_config(self):
        proj = make_project(Path(self.td.name) / "proj", parameters={
            "schema_version": "parameter-ledger/v1",
            "definitions": {"sampler.steps": {"mapping": {"node": "167", "field": "steps"}}},
        })
        self.service.set_parameter(str(proj), "sampler.steps", "12", layer="project")
        cfg = json.loads((proj / "task" / "build-config.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["parameters"]["project"]["sampler.steps"], 12)

    def test_failure_becomes_a_readable_error(self):
        with self.assertRaises(CliError) as ctx:
            self.service.show_project(str(Path(self.td.name) / "nope"))
        self.assertEqual(ctx.exception.code, 2)

    def test_task_commands_stay_on_the_cli(self):
        proj = make_project(Path(self.td.name) / "proj")
        with mock.patch.object(self.service, "run_json", return_value={}) as run:
            self.service.task_start(str(proj), from_seg="3", to_seg="7")
            self.assertIn("--from", run.call_args.args)
            self.assertIn("3", run.call_args.args)
            self.service.task_start(str(proj), segments="1,5")
            self.assertIn("--segments", run.call_args.args)
            self.service.task_start(str(proj), build_only=True, dry_run=True)
            self.assertIn("--build-only", run.call_args.args)
            self.assertIn("--dry-run", run.call_args.args)
            self.service.task_start(str(proj), generate_only=True)
            self.assertIn("--generate-only", run.call_args.args)
            self.service.task_rerun(str(proj), to_seg="7", purge=True, dry_run=True)
            self.assertIn("--purge", run.call_args.args)
            self.assertIn("--dry-run", run.call_args.args)
            self.service.task_control(str(proj), "stop", task_id="task-1")
            self.assertIn("--id", run.call_args.args)
            self.service.task_logs(str(proj), "task-1", lines=40)
            self.assertIn("--lines", run.call_args.args)

    def test_engine_commands_stay_on_the_cli(self):
        proj = make_project(Path(self.td.name) / "proj")
        with mock.patch.object(self.service, "run_json", return_value={}) as run:
            self.service.engine_list(str(proj))
            self.assertEqual(run.call_args.args, ("project", "engine", "list", str(proj)))
            self.service.engine_derive(str(proj), "tela", force=True)
            self.assertIn("--to", run.call_args.args)
            self.assertIn("--force", run.call_args.args)
            self.service.engine_switch(str(proj), "comfyui")
            self.assertIn("switch", run.call_args.args)

    def test_engine_validate_returns_report_on_exit_2(self):
        proj = make_project(Path(self.td.name) / "proj")
        report = {"ok": False, "config": "project.json", "issues": [
            {"code": "COMFYUI_VIEW_STALE", "message": "stale"}]}
        proc = mock.Mock(returncode=2, stdout=json.dumps(report), stderr="")
        with mock.patch.object(self.service, "_run", return_value=proc):
            result = self.service.engine_validate(str(proj), "comfyui")
        self.assertFalse(result["ok"])
        self.assertEqual(result["issues"][0]["code"], "COMFYUI_VIEW_STALE")

    def test_build_streams_output(self):
        proj = make_project(Path(self.td.name) / "proj")
        (proj / "task" / "build.py").write_text(
            "import sys\nprint('BUILD OK')\nsys.exit(0)\n", encoding="utf-8")
        lines = list(self.service.build(str(proj)))
        self.assertIn(("out", "BUILD OK"), lines)


class ViewModelTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {
            "parameters": [
                {"parameter_id": "cf.node.167.steps", "ledger_id": "sampler.steps",
                 "label": "步数", "type": "int", "value": 20, "source": "project",
                 "options": [], "enum": [], "scope": ["project", "job"],
                 "mapping": {"node": "167", "field": "steps"},
                 "requires_rebuild": True, "requires_model_reload": False,
                 "requires_regenerate": True,
                 "compatibility": {"status": "ok", "notes": []}},
                {"parameter_id": "cf.node.123.sampler_name", "label": "采样器",
                 "type": "string", "value": "euler", "source": "engine_default",
                 "options": [], "enum": ["euler", "dpmpp_2m"], "scope": ["project"],
                 "mapping": {"node": "123", "field": "sampler_name"},
                 "requires_rebuild": True, "requires_model_reload": False,
                 "requires_regenerate": True,
                 "compatibility": {"status": "ok", "notes": ["取值域以官方 CLI 为准"]}},
            ],
            "loras": [
                {"file": "pika.safetensors", "installed": True, "registered": True,
                 "required_mode": "branch",
                 "strength": {"value": 0.8}, "mode": {"value": "branch"}},
            ],
        }

    def test_param_rows_use_the_ledger_id(self):
        rows = vm.param_rows(self.catalog)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][0], "sampler.steps")
        self.assertEqual(rows[0][3], "20")
        self.assertEqual(rows[0][6], "167.steps")
        self.assertEqual(rows[0][8], "重建/不重载/重出片")

    def test_param_rows_filter_by_id_and_label(self):
        self.assertEqual(len(vm.param_rows(self.catalog, "steps")), 1)
        self.assertEqual(len(vm.param_rows(self.catalog, "采样器")), 1)
        self.assertEqual(len(vm.param_rows(self.catalog, "不存在的")), 0)

    def test_enum_shows_up_as_options(self):
        rows = vm.param_rows(self.catalog)
        self.assertIn("枚举 euler / dpmpp_2m", rows[1][5])
        self.assertEqual(vm.param_values(self.catalog, "sampler.steps"), [])
        self.assertEqual(vm.param_values(self.catalog, "cf.node.123.sampler_name"),
                         ["euler", "dpmpp_2m"])
        self.assertEqual(vm.param_values(
            {"parameters": [{"ledger_id": "flag", "type": "bool"}]}, "flag"),
            ["true", "false"])

    def test_lora_rows_and_param_names(self):
        rows = vm.lora_rows(self.catalog)
        self.assertEqual(rows[0][0], "pika.safetensors")
        self.assertEqual(rows[0][4], "0.8")
        self.assertEqual(vm.lora_strength_param("pika.safetensors"), "lora.pika.strength")
        self.assertIn("lora.pika.mode", vm.lora_detail(rows[0]))

    def test_model_rows_from_catalog(self):
        models = {"engines": {"tela": {
            "checkpoints": [{"file": "a.safetensors", "format": "INT8", "quant": "dit=int8",
                             "installed": True, "auto_select": True}],
            "loras": [{"file": "pika.safetensors", "installed": True, "registered": True,
                       "required_mode": "branch"}],
            "dirs": {"loras": ["pika.safetensors"]},
        }}}
        rows = vm.model_rows(models)
        self.assertEqual(rows[0][0], "tela 主干")
        self.assertEqual(rows[1][0], "tela LoRA")
        self.assertEqual(rows[2][0], "tela 目录")

    def test_artifact_rows(self):
        rows = vm.artifact_rows({"path": "E:/work/proj", "segments": ["S01.mp4"],
                                  "runs": ["comfyui-abc"]})
        self.assertEqual(rows[0][0], "分段")
        self.assertEqual(rows[1][2], "E:/work/proj/runs/comfyui-abc")

    def test_task_rows_and_detail(self):
        task = {"task_id": "task-1", "state": "running", "phase": "video",
                "created_at": "2026-12-10T21:00:00+08:00",
                "updated_at": "2026-12-10T21:03:00+08:00",
                "exit_code": None, "error": "boom", "log": "runs/task-1/task.log"}
        row = vm.task_rows([task])[0]
        self.assertEqual(row[0], "task-1")
        self.assertEqual(row[3], "2026-12-10 21:00:00")
        detail = vm.task_detail(task)
        self.assertIn("running", detail)
        self.assertIn("boom", detail)

    def test_engine_rows_and_summary(self):
        index = {"active_engine": "tela",
                 "source_fingerprint": "sha256:" + "a" * 64,
                 "views": {
                     "comfyui": {"status": "stale", "config": "project.json",
                                  "reason": "创作源已变化"},
                     "tela": {"status": "ready", "config": "project.tela.json",
                              "workflow": "workflow.tela.json"},
                 }}
        rows = vm.engine_rows(index)
        self.assertEqual(rows[0][0], "comfyui")
        self.assertEqual(rows[1][1], "是")
        self.assertEqual(rows[1][2], "ready")
        summary = vm.engine_summary(index)
        self.assertIn("当前 tela", summary)
        self.assertIn("comfyui=stale", summary)

    def test_friendly_labels_for_home(self):
        self.assertEqual(vm.friendly_engine("comfyui"), "ComfyUI")
        self.assertEqual(vm.friendly_engine("tela"), "Tela")
        self.assertEqual(vm.task_state_text("running"), "生成中")
        latest = vm.latest_task([
            {"task_id": "old", "created_at": "2026-12-10T10:00:00+08:00"},
            {"task_id": "new", "created_at": "2026-12-10T12:00:00+08:00"},
        ])
        self.assertEqual(latest["task_id"], "new")
        self.assertEqual(vm.latest_task([]), {})

    def test_layer_text_has_all_four_layers(self):
        text = vm.layer_text({"project": {"sampler.cfg": 1.2}, "targets": {"tela": {}},
                               "jobs": {"S09": {"sampler.cfg": 0.9}}, "runs": {}})
        self.assertIn("项目默认", text)
        self.assertIn("Target · tela", text)
        self.assertIn("Job · S09", text)
        self.assertIn("0.9", text)


class ReadinessTests(unittest.TestCase):
    """首页预检只做汇总：项目 / 工具 / 模型 / 成片，不另造业务规则。"""

    @staticmethod
    def _state(**over):
        base = {"path": "E:/work/demo", "name": "demo", "scenes": 3,
                "segments": ["S01.mp4"], "engine": "comfyui"}
        base.update(over)
        return base

    @staticmethod
    def _scan(found=True):
        return {"comfyui": {"found": found, "models_dir": "E:/comfy/models"},
                "tela": {"found": False}}

    @staticmethod
    def _models(installed=True):
        return {"engines": {"comfyui": {
            "checkpoints": [{"file": "h3.safetensors", "installed": installed}],
            "loras": [{"file": "pika.safetensors", "installed": installed}],
        }}}

    def test_no_project_blocks_and_points_to_project(self):
        data = vm.project_readiness()
        self.assertFalse(data["ready"])
        self.assertIn("还没有选择项目", data["blockers"])
        self.assertEqual(data["next_action_kind"], "project")

    def test_ready_project_points_to_generate(self):
        data = vm.project_readiness(self._state(), [], self._scan(),
                                    self._models(), output_exists=False)
        self.assertTrue(data["ready"])
        self.assertEqual(data["blockers"], [])
        self.assertEqual(data["next_action_kind"], "generate")
        self.assertTrue(all(item["status"] in ("ok", "warn")
                            for item in data["items"]))

    def test_missing_model_blocks_and_points_to_models(self):
        data = vm.project_readiness(self._state(), [], self._scan(),
                                    self._models(installed=False))
        self.assertFalse(data["ready"])
        self.assertIn("2 个模型没装", data["blockers"])
        models = next(item for item in data["items"] if item["key"] == "models")
        self.assertEqual(models["status"], "error")
        self.assertIn("没装", models["detail"])
        self.assertEqual(data["next_action_kind"], "models")

    def test_missing_engine_blocks_and_points_to_engine(self):
        data = vm.project_readiness(self._state(), [], self._scan(found=False),
                                    self._models())
        self.assertFalse(data["ready"])
        self.assertIn("本机没找到 ComfyUI", data["blockers"])
        self.assertEqual(data["next_action_kind"], "engine")

    def test_tela_optional_image_models_do_not_block(self):
        state = self._state(engine="tela")
        scan = {"tela": {"found": True,
                         "binary": "D:/tela/tela.exe",
                         "models_dir": "E:/models"}}
        models = {"engines": {"tela": {
            "checkpoints": [
                {"file": "minimax-h3-image-int4.safetensors",
                 "installed": False, "capabilities": {"video": False}},
                {"file": "minimax-h3-ref2va-int4.safetensors",
                 "installed": False, "capabilities": {"video": True}},
                {"file": "minimax-h3-ref2va-int8.safetensors",
                 "installed": True, "capabilities": {"video": True}},
            ],
            "text_encoders": [{"file": "te.safetensors", "required": True,
                               "installed": True}],
            "vae": [{"file": "vae.safetensors", "required": True,
                     "installed": True}],
        }}}
        data = vm.project_readiness(state, [], scan, models)
        self.assertTrue(data["ready"])
        self.assertEqual(data["blockers"], [])
        models_item = next(x for x in data["items"] if x["key"] == "models")
        self.assertEqual(models_item["status"], "ok")
        self.assertIn("视频底模可用", models_item["detail"])

    def test_tela_without_any_video_checkpoint_blocks(self):
        state = self._state(engine="tela")
        scan = {"tela": {"found": True}}
        models = {"engines": {"tela": {
            "checkpoints": [
                {"file": "minimax-h3-image-int4.safetensors",
                 "installed": False, "capabilities": {"video": False}},
            ],
            "text_encoders": [], "vae": [],
        }}}
        data = vm.project_readiness(state, [], scan, models)
        self.assertFalse(data["ready"])
        self.assertIn("没有已安装的 Tela 视频底模", data["blockers"])
        self.assertEqual(data["next_action_kind"], "models")

    def test_running_task_wins_the_next_action(self):
        tasks = [{"state": "running", "phase": "生成 S02"}]
        data = vm.project_readiness(self._state(), tasks, self._scan(),
                                    self._models())
        self.assertEqual(data["next_action_kind"], "task")
        self.assertEqual(data["next_action"], "查看生成进度")

    def test_existing_output_points_to_output(self):
        data = vm.project_readiness(self._state(), [], self._scan(),
                                    self._models(), output_exists=True)
        self.assertTrue(data["ready"])
        self.assertEqual(data["next_action_kind"], "output")


class WindowSmokeTests(unittest.TestCase):
    """界面能起来（没有桌面会话就跳过）。"""

    def test_window_builds_and_lists_a_project(self):
        try:
            import tkinter as tk
            root = tk.Tk()
        except Exception as ex:            # noqa: BLE001
            self.skipTest(f"起不了图形窗口：{ex}")
        try:
            from apps.h3av_ui.app import H3avApp
            with tempfile.TemporaryDirectory() as td:
                old = os.environ.get("H3AV_HOME")
                os.environ["H3AV_HOME"] = str(Path(td) / "home")
                try:
                    app = H3avApp(root, H3avService(repo=REPO))
                    root.update_idletasks()
                    self.assertEqual(app.project_list.size(), 0)
                    self.assertEqual(len(app.param_tree.get_children()), 0)
                    self.assertEqual(len(app.task_tree.get_children()), 0)
                    self.assertEqual(len(app.engine_tree.get_children()), 0)
                finally:
                    if old is None:
                        os.environ.pop("H3AV_HOME", None)
                    else:
                        os.environ["H3AV_HOME"] = old
        finally:
            try:
                root.destroy()
            except Exception:             # noqa: BLE001
                pass


if __name__ == "__main__":
    unittest.main()
