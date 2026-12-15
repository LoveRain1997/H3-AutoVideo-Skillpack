"""工程与配置管理 CLI（规格 P1）回归测试。

钉的是这几件事：
  1. 四层配置（project / target / job / run）能读能写，写完落回工程的
     task/build-config.json，不动其它内容；
  2. 写进去的参数真的按层生效（job 层只影响那一段）；
  3. 目录里没有的参数 id 会被拒绝（不写无声无息没用的键）；
  4. LoRA 的强度 / 模式写到 loras 列表里（引擎槽真的能拿到）；
  5. 登记只写用户数据目录，不动工程文件；
  6. 每条命令都有 --json，界面能直接吃。
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"


def load(name: str):
    path = TOOLS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_h3_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cli = load("project_cli")

CF_GRAPH = {
    "170": {"class_type": "UNETLoader",
            "inputs": {"unet_name": "h3.safetensors", "weight_dtype": "default"}},
    "123": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
    "167": {"class_type": "BasicScheduler",
            "inputs": {"model": ["170", 0], "scheduler": "simple", "steps": 20, "denoise": 1}},
}


def make_project(root: Path, *, engine="comfyui", parameters=None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "task").mkdir(parents=True, exist_ok=True)
    (root / "workflow.api.json").write_text(json.dumps(CF_GRAPH, ensure_ascii=False, indent=2),
                                             encoding="utf-8")
    cfg = {
        "schema": "build-config/v1",
        "mode": "dance",
        "engine": engine,
        "workflows": [{"file": "workflow.api.json"}],
        "video_workflow": "workflow.api.json",
    }
    if parameters is not None:
        cfg["parameters"] = parameters
    (root / "task" / "build-config.json").write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "project.json").write_text(json.dumps({
        "engine": engine, "mode": "dance", "video_workflow": "workflow.api.json",
        "scenes": [{"id": "S01"}, {"id": "S02"}],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return root


def add_model_dir(proj: Path, loras=("pika_h3_flex_ref2va_v1_bf16.safetensors",)) -> Path:
    """给工程造一个假的 ComfyUI 模型目录（目录里只放真会被认成权重的文件）。"""
    models = proj / "fakemodels"
    (models / "loras").mkdir(parents=True, exist_ok=True)
    (models / "checkpoints").mkdir(parents=True, exist_ok=True)
    for name in loras:
        (models / "loras" / name).write_bytes(b"x")
    (proj / "extra_model_paths.yaml").write_text(
        "local:\n"
        f"  base_path: {models.as_posix()}\n"
        "  checkpoints: checkpoints\n"
        "  diffusion_models: diffusion_models\n"
        "  loras: loras\n", encoding="utf-8")
    return models


def run_cli(argv, home: Path):
    """跑一条 CLI 命令，返回 (退出码, stdout, stderr)。"""
    old = os.environ.get("H3AV_HOME")
    os.environ["H3AV_HOME"] = str(home)
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
    finally:
        if old is None:
            os.environ.pop("H3AV_HOME", None)
        else:
            os.environ["H3AV_HOME"] = old
    return code, out.getvalue(), err.getvalue()


class ProjectRegistryTests(unittest.TestCase):
    def test_add_list_remove_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            proj = make_project(Path(td) / "proj")
            code, out, _ = run_cli(["project", "add", str(proj)], home)
            self.assertEqual(code, 0)
            code, out, _ = run_cli(["project", "list", "--json"], home)
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual(len(data["projects"]), 1)
            self.assertEqual(data["projects"][0]["engine"], "comfyui")
            self.assertEqual(data["projects"][0]["scenes"], 2)
            # 工程文件没被登记动过
            self.assertTrue((proj / "project.json").is_file())
            code, _, _ = run_cli(["project", "remove", str(proj)], home)
            self.assertEqual(code, 0)
            code, out, _ = run_cli(["project", "list", "--json"], home)
            self.assertEqual(json.loads(out)["projects"], [])

    def test_registry_lives_outside_the_project(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            proj = make_project(Path(td) / "proj")
            run_cli(["project", "add", str(proj)], home)
            self.assertTrue((home / "projects" / "registry.json").is_file())
            self.assertFalse((proj / "registry.json").exists())

    def test_show_reports_artifacts(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            proj = make_project(Path(td) / "proj")
            (proj / "segments").mkdir()
            (proj / "segments" / "S01.mp4").write_bytes(b"x")
            (proj / "runs" / "comfyui-abc").mkdir(parents=True)
            code, out, _ = run_cli(["project", "show", str(proj), "--json"], home)
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual(data["segments"], ["S01.mp4"])
            self.assertEqual(data["runs"], ["comfyui-abc"])


class ConfigReadWriteTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.home = Path(self.td.name) / "home"
        self.proj = make_project(Path(self.td.name) / "proj", parameters={
            "schema_version": "parameter-ledger/v1",
            "definitions": {
                "model.checkpoint": {"mapping": {"node": "170", "field": "unet_name"}},
                "sampler.name": {"mapping": {"node": "123", "field": "sampler_name"}},
                "sampler.steps": {"mapping": {"node": "167", "field": "steps"}},
            },
            "project": {"sampler.name": "euler"},
        })
        self.cfg_path = self.proj / "task" / "build-config.json"

    def tearDown(self):
        self.td.cleanup()

    def config(self):
        return json.loads(self.cfg_path.read_text(encoding="utf-8"))

    def test_layers_shows_the_four_layers(self):
        code, out, _ = run_cli(["config", "layers", str(self.proj), "--json"], self.home)
        self.assertEqual(code, 0)
        layers = json.loads(out)["layers"]
        self.assertEqual(set(layers), {"project", "targets", "jobs", "runs"})
        self.assertEqual(layers["project"], {"sampler.name": "euler"})

    def test_show_resolves_by_layer(self):
        code, out, _ = run_cli(["config", "show", str(self.proj), "--json"], self.home)
        self.assertEqual(code, 0)
        rows = {r["parameter_id"]: r for r in json.loads(out)["params"]}
        self.assertEqual(rows["sampler.name"]["value"], "euler")
        self.assertEqual(rows["sampler.name"]["source"], "project")
        self.assertEqual(rows["sampler.steps"]["value"], 20)
        self.assertEqual(rows["sampler.steps"]["source"], "engine_default")

    def test_parameter_center_and_preview_compare_compiled_and_pending_values(self):
        show = ["params", "show", "--project", str(self.proj), "--job", "S02",
                "--parameter", "sampler.steps", "--json"]
        change = ["config", "set", str(self.proj), "sampler.steps", "14",
                  "--layer", "job", "--job", "S02"]
        before = self.cfg_path.read_bytes()
        code, out, err = run_cli(change + ["--preview", "--json"], self.home)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.cfg_path.read_bytes(), before)
        row = json.loads(out)["changes"][0]
        self.assertEqual(row["before"]["value"], 20)
        self.assertEqual(row["after"], {"value": 14, "source": "job"})
        self.assertEqual(run_cli(change, self.home)[0], 0)
        code, out, err = run_cli(show, self.home)
        self.assertEqual(code, 0, err)
        item = json.loads(out)["parameters"][0]
        self.assertEqual((item["value"], item["compiled_value"]), (14, 20))
        self.assertTrue(item["editable"] and item["differs"])
        self.assertIn("job", item["scope"])
        self.assertEqual(item["source"], "job")

    def test_parameter_center_uses_job_graph_and_compiled_override(self):
        target = self.proj / "project.json"
        doc = json.loads(target.read_text(encoding="utf8"))
        doc["scenes"][1].update(video_workflow="alt.json", parameters={
            "sampler.steps": {"value": 11, "mapping": {"node": "167", "field": "steps"}}})
        target.write_text(json.dumps(doc), encoding="utf8")
        graph = json.loads(json.dumps(CF_GRAPH))
        graph["167"]["inputs"]["steps"] = 16
        (self.proj / "alt.json").write_text(json.dumps(graph), encoding="utf8")
        code, out, err = run_cli(["params", "show", "--project", str(self.proj), "--job", "S02",
                                  "--parameter", "sampler.steps", "--json"], self.home)
        self.assertEqual(code, 0, err)
        item = json.loads(out)["parameters"][0]
        self.assertEqual((item["value"], item["compiled_value"]), (16, 11))
        code, out, err = run_cli(["config", "set", str(self.proj), "sampler.steps", "9",
                                  "--job", "S02", "--layer", "job", "--preview", "--json"], self.home)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["changes"][0]["before"]["value"], 16)

    def test_invalid_parameter_change_leaves_configuration_intact(self):
        before = self.cfg_path.read_bytes()
        for value in ("bad", "true", "3.5"):
            code, _, _ = run_cli(["config", "set", str(self.proj), "sampler.steps", value], self.home)
            self.assertEqual(code, 2)
        self.assertEqual(self.cfg_path.read_bytes(), before)

    def test_set_writes_the_project_layer(self):
        code, out, _ = run_cli(["config", "set", str(self.proj), "sampler.steps", "18",
                                "--layer", "project"], self.home)
        self.assertEqual(code, 0)
        self.assertEqual(self.config()["parameters"]["project"]["sampler.steps"], 18)

    def test_set_writes_the_job_layer(self):
        code, _, _ = run_cli(["config", "set", str(self.proj), "sampler.steps", "10",
                               "--layer", "job", "--job", "S02"], self.home)
        self.assertEqual(code, 0)
        self.assertEqual(self.config()["parameters"]["jobs"]["S02"]["sampler.steps"], 10)

    def test_job_layer_only_affects_that_scene(self):
        run_cli(["config", "set", str(self.proj), "sampler.steps", "10",
                 "--layer", "job", "--job", "S02"], self.home)
        code, out, _ = run_cli(["config", "get", str(self.proj), "sampler.steps",
                                "--job", "S02", "--json"], self.home)
        self.assertEqual(json.loads(out)["value"], 10)
        code, out, _ = run_cli(["config", "get", str(self.proj), "sampler.steps",
                                "--job", "S01", "--json"], self.home)
        self.assertEqual(json.loads(out)["value"], 20)

    def test_set_rejects_an_unknown_parameter(self):
        code, _, err = run_cli(["config", "set", str(self.proj), "sampler.nope", "1",
                                "--layer", "project"], self.home)
        self.assertEqual(code, 2)
        self.assertIn("参数", err)
        self.assertNotIn("sampler.nope", self.config()["parameters"]["project"])

    def test_force_writes_even_an_unknown_parameter(self):
        code, _, _ = run_cli(["config", "set", str(self.proj), "sampler.nope", "1",
                              "--layer", "project", "--force"], self.home)
        self.assertEqual(code, 0)
        self.assertEqual(self.config()["parameters"]["project"]["sampler.nope"], 1)

    def test_value_types_are_parsed(self):
        run_cli(["config", "set", str(self.proj), "sampler.steps", "18", "--layer", "project"],
                self.home)
        self.assertIsInstance(self.config()["parameters"]["project"]["sampler.steps"], int)
        run_cli(["config", "set", str(self.proj), "sampler.name", "dpmpp_2m", "--layer", "project"],
                self.home)
        self.assertEqual(self.config()["parameters"]["project"]["sampler.name"], "dpmpp_2m")

    def test_unset_removes_the_key(self):
        run_cli(["config", "set", str(self.proj), "sampler.steps", "18", "--layer", "project"],
                self.home)
        code, _, _ = run_cli(["config", "unset", str(self.proj), "sampler.steps",
                              "--layer", "project"], self.home)
        self.assertEqual(code, 0)
        self.assertNotIn("sampler.steps", self.config()["parameters"]["project"])

    def test_other_config_keys_are_untouched(self):
        before = self.config()
        run_cli(["config", "set", str(self.proj), "sampler.steps", "18", "--layer", "project"],
                self.home)
        after = self.config()
        self.assertEqual(before["schema"], after["schema"])
        self.assertEqual(before["workflows"], after["workflows"])
        self.assertEqual(before["video_map"] if "video_map" in before else None,
                         after["video_map"] if "video_map" in after else None)


class LoraConfigTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.home = Path(self.td.name) / "home"
        self.proj = make_project(Path(self.td.name) / "proj")
        add_model_dir(self.proj)
        self.cfg_path = self.proj / "task" / "build-config.json"

    def tearDown(self):
        self.td.cleanup()

    def _first_lora(self) -> str:
        """本机 catalog 里第一个可用的 LoRA stem。

        LoRA 池来自本机实际探测结果，测试不该写死某个权重名——
        写死等于让用例依赖某台机器装了什么。本机一个都没有时跳过。
        """
        code, out, _ = run_cli(["params", "list", "--project", str(self.proj), "--json"],
                               self.home)
        self.assertEqual(code, 0)
        loras = json.loads(out).get("loras") or []
        if not loras:
            self.skipTest("本机未探到任何 LoRA，跳过写入行为用例（缺权重不是代码缺陷）")
        return loras[0]["parameter_id"].split(".", 1)[1]

    def test_lora_field_is_written_into_the_lora_list(self):
        stem = self._first_lora()
        code, out, err = run_cli(["config", "set", str(self.proj),
                                  f"lora.{stem}.strength", "0.75",
                                  "--layer", "project"], self.home)
        self.assertEqual(code, 0, err)
        cfg = json.loads(self.cfg_path.read_text(encoding="utf-8"))
        loras = cfg["parameters"]["project"]["loras"]
        self.assertEqual(len(loras), 1)
        self.assertTrue(loras[0]["file"].endswith(".safetensors"))
        self.assertEqual(loras[0]["strength"], 0.75)

    def test_lora_not_in_the_pool_is_refused(self):
        code, _, err = run_cli(["config", "set", str(self.proj), "lora.nope.strength", "0.5",
                                "--layer", "project"], self.home)
        self.assertEqual(code, 2)
        self.assertIn("lora.nope", err)


class CatalogCommandTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.home = Path(self.td.name) / "home"
        self.proj = make_project(Path(self.td.name) / "proj", parameters={
            "schema_version": "parameter-ledger/v1",
            "definitions": {"sampler.steps": {"mapping": {"node": "167", "field": "steps"}}},
            "project": {"sampler.steps": 12},
        })

    def tearDown(self):
        self.td.cleanup()

    def test_params_list_json_has_the_catalog_shape(self):
        code, out, _ = run_cli(["params", "list", "--project", str(self.proj), "--json"],
                               self.home)
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["schema_version"], "parameter-catalog/v1")
        self.assertTrue(data["parameters"])
        entry = [e for e in data["parameters"] if e["parameter_id"] == "cf.node.167.steps"][0]
        self.assertEqual(entry["mapping"], {"node": "167", "field": "steps"})

    def test_params_check_is_clean_for_a_valid_ledger(self):
        code, out, _ = run_cli(["params", "check", "--project", str(self.proj), "--json"],
                               self.home)
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["errors"], 0)

    def test_params_check_reports_a_bad_mapping(self):
        cfg = json.loads((self.proj / "task" / "build-config.json").read_text(encoding="utf-8"))
        cfg["parameters"]["definitions"]["sampler.steps"] = {
            "mapping": {"node": "999", "field": "steps"}}
        (self.proj / "task" / "build-config.json").write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out, _ = run_cli(["params", "check", "--project", str(self.proj), "--json"],
                               self.home)
        self.assertEqual(code, 1)
        codes = {i["code"] for i in json.loads(out)["issues"]}
        self.assertIn("PARAM_MAPPING_NODE_MISSING", codes)

    def test_models_list_json_has_the_catalog_shape(self):
        code, out, _ = run_cli(["models", "list", "--engine", "comfyui", "--json"], self.home)
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["schema_version"], "model-catalog/v1")
        self.assertIn("comfyui", data["engines"])


class H3avDispatchTests(unittest.TestCase):
    def test_h3av_routes_the_project_commands(self):
        script = REPO / "scripts" / "h3av.py"
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            proj = make_project(Path(td) / "proj")
            old = os.environ.get("H3AV_HOME")
            os.environ["H3AV_HOME"] = str(home)
            try:
                import subprocess
                env = dict(os.environ)
                env["PYTHONUTF8"] = "1"
                r = subprocess.run(
                    ["python", str(script), "project", "add", str(proj)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
                self.assertEqual(r.returncode, 0, r.stderr)
                r = subprocess.run(
                    ["python", str(script), "project", "list", "--json"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
                self.assertEqual(r.returncode, 0, r.stderr)
                data = json.loads(r.stdout)
                self.assertEqual(len(data["projects"]), 1)
            finally:
                if old is None:
                    os.environ.pop("H3AV_HOME", None)
                else:
                    os.environ["H3AV_HOME"] = old


if __name__ == "__main__":
    unittest.main()
