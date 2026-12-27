"""模型清单只作推荐 + 一键启动自动恢复的离线合同测试。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]

import model_catalog as mc  # noqa: E402
import parameter_catalog as pc  # noqa: E402
import tela_env  # noqa: E402


class CustomModelCatalogTests(unittest.TestCase):
    def _catalog_with_custom(self, tmp: Path) -> dict:
        # model_catalog.load_sibling 每次按路径重新加载 tools/tela_env.py，
        # 所以把真实模块加载出来、patch 它的探测函数，再让 load_sibling 返回它。
        env_mod = mc.load_sibling("tela_env")
        with mock.patch.object(mc, "load_sibling", return_value=env_mod), \
             mock.patch.object(env_mod, "read_json", return_value={"profiles": {}}), \
             mock.patch.object(env_mod, "load_inventory", return_value={}), \
             mock.patch.object(env_mod, "run_doctor", return_value={"models": {"ok": True}}), \
             mock.patch.object(env_mod, "model_roots", return_value=[tmp]), \
             mock.patch.object(env_mod, "files_by_dir",
                               return_value={"diffusion_models": {"my_custom.safetensors"}}):
            tel = mc.tela_models(models_dir=str(tmp), tela_bin="tela")
        return {"schema_version": mc.CATALOG_SCHEMA, "engines": {"tela": tel}}

    def test_unregistered_installed_checkpoint_is_discovered_and_selectable(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cat = self._catalog_with_custom(tmp)
            ck = next(c for c in cat["engines"]["tela"]["checkpoints"]
                      if c["file"] == "my_custom.safetensors")
            self.assertTrue(ck["installed"])
            self.assertFalse(ck["registered"])
            self.assertFalse(ck["auto_select"])

            param_cat = pc.build_parameter_catalog(
                cat, engine="tela", template_inputs={"checkpoint": "my_custom.safetensors"})
            entry = next(e for e in param_cat["parameters"] if e.get("raw_field") == "checkpoint")
            self.assertIn("my_custom.safetensors", entry["options"])
            issues = pc.validate_against_catalog(
                {entry["parameter_id"]: {"value": "my_custom.safetensors"}}, param_cat)
            self.assertFalse([i for i in issues if i.get("level") == "error"])

    def test_missing_unregistered_checkpoint_still_errors(self):
        with tempfile.TemporaryDirectory() as td:
            cat = self._catalog_with_custom(Path(td))
            param_cat = pc.build_parameter_catalog(
                cat, engine="tela", template_inputs={"checkpoint": "missing.safetensors"})
            entry = next(e for e in param_cat["parameters"] if e.get("raw_field") == "checkpoint")
            issues = pc.validate_against_catalog(
                {entry["parameter_id"]: {"value": "missing.safetensors"}}, param_cat)
            codes = {i["code"] for i in issues}
            self.assertIn("PARAM_VALUE_NOT_INSTALLED", codes)

    def test_existing_local_custom_model_path_is_accepted(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            custom = tmp / "outside_model.safetensors"
            custom.write_bytes(b"custom-weight")
            cat = self._catalog_with_custom(tmp)
            param_cat = pc.build_parameter_catalog(
                cat, engine="tela", template_inputs={"checkpoint": "registered.safetensors"})
            entry = next(e for e in param_cat["parameters"] if e.get("raw_field") == "checkpoint")
            issues = pc.validate_against_catalog(
                {entry["parameter_id"]: {"value": str(custom)}}, param_cat)
            self.assertFalse([i for i in issues if i.get("level") == "error"])
            self.assertTrue(any(i["code"] == "PARAM_VALUE_LOCAL_PATH_UNREGISTERED"
                                for i in issues))

    def test_model_catalog_schema_allows_registered_flag(self):
        import json
        import jsonschema
        with tempfile.TemporaryDirectory() as td:
            cat = self._catalog_with_custom(Path(td))
        ck = next(c for c in cat["engines"]["tela"]["checkpoints"]
                  if c["file"] == "my_custom.safetensors")
        schema = json.loads(
            (ROOT / "schemas/model-catalog.schema.json").read_text(encoding="utf-8"))
        jsonschema.validate(ck, schema["$defs"]["checkpoint"])


class LauncherAutoRecoveryTests(unittest.TestCase):
    def test_runtime_weight_presence_accepts_existing_local_custom_path(self):
        from runner import run_all as runner
        with tempfile.TemporaryDirectory() as td:
            custom = Path(td) / "custom.safetensors"
            custom.write_bytes(b"weight")
            self.assertTrue(runner.tela_local_weight_file(str(custom)))
        self.assertFalse(runner.tela_local_weight_file("missing.safetensors"))
        self.assertFalse(runner.tela_local_weight_file("missing/custom.safetensors"))

    def test_one_click_launcher_always_injects_retry_failed(self):
        text = (ROOT / "templates/start_gen.ps1").read_text(encoding="utf-8")
        self.assertIn("$runnerOptions = @($runOptions)", text)
        self.assertIn("if ($runnerOptions -notcontains '--retry-failed') "
                      "{ $runnerOptions += '--retry-failed' }", text)
        runner_lines = [line.strip() for line in text.splitlines()
                        if "run_all.py" in line and not line.strip().startswith("#")]
        self.assertEqual(len(runner_lines), 3)
        for line in runner_lines:
            self.assertIn("@runnerOptions", line)
            self.assertIn("$engine", line)


if __name__ == "__main__":
    unittest.main()