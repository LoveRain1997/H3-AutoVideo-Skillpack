"""动态参数描述 + 模型清单（规格 P1）回归测试。

钉的是这几件事：
  1. Tela 的参数描述来自包内模板的**真实输入槽**（节点号 1 + 真实字段名）；
  2. ComfyUI 的参数描述来自真实 API 工作流里的 Loader / 采样节点；
  3. 账本解析出的生效值能叠到目录上（当前值 + 继承来源 + LoRA 强度模式）；
  4. 目录能反过来校验账本：未知参数 → 警告；值不在已装清单 / 枚举外 → 错误；
  5. 模型清单只登记真实文件（.metadata.json / 预览图不算权重）；
  6. 兼容性检查按仓内权威文档（tela-engine.md §8 §9）给结论，不编上游表。

这些测试不依赖本机装了什么模型：模型清单用假目录现场搭。
"""
from __future__ import annotations

import importlib.util
import json
import sys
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


pc = load("parameter_catalog")
mc = load("model_catalog")
led = load("parameter_ledger")

TELA_TEMPLATE = json.loads(
    (REPO / "templates" / "tela" / "tela-video-ref2va.json").read_text(encoding="utf-8"))


def fake_models(*, checkpoints=None, loras=None, installed_ckpts=(), installed_loras=()):
    """一份假的模型清单（不碰本机）。"""
    ckpts = [{"file": f, "quant": "dit=int8,vae-video-dec=int8", "format": "INT8",
              "installed": f in installed_ckpts, "capabilities": {}, "auto_select": True}
             for f in (checkpoints or [])]
    lo = [{"file": f, "id": None, "repo": None, "note": None, "required_mode": "branch",
           "registered": True, "installed": f in installed_loras} for f in (loras or [])]
    return {"schema_version": "model-catalog/v1",
            "engines": {"tela": {"checkpoints": ckpts, "loras": lo,
                                 "text_encoders": [], "vae": []}}}


def cf_graph():
    return {
        "170": {"class_type": "UNETLoader",
                "inputs": {"unet_name": "h3.safetensors", "weight_dtype": "fp8"}},
        "169": {"class_type": "LoraLoaderModelOnly",
                "inputs": {"model": ["170", 0], "lora_name": "pika.safetensors",
                           "strength_model": 0.8}},
        "123": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "136": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"prompt": "x"}},
    }


class TelaCatalogTests(unittest.TestCase):
    def setUp(self):
        self.inputs = TELA_TEMPLATE["1"]["inputs"]
        self.models = fake_models(
            checkpoints=["a-int8.safetensors", "b-nvfp4.safetensors"],
            loras=["pika.safetensors", "other.safetensors"],
            installed_ckpts=["a-int8.safetensors"], installed_loras=["pika.safetensors"])
        self.cat = pc.build_parameter_catalog(self.models, engine="tela",
                                               template_inputs=self.inputs)

    def ids(self):
        return [e["parameter_id"] for e in self.cat["parameters"]]

    def test_every_real_slot_becomes_a_parameter(self):
        """模板里有的槽位，目录里必须都有；且映射是节点 1 + 真实字段名。"""
        by_id = {e["parameter_id"]: e for e in self.cat["parameters"]}
        for field in self.inputs:
            hit = [e for e in self.cat["parameters"]
                   if (e.get("raw_field") == field)]
            self.assertTrue(hit, f"模板槽位 {field} 没进目录")
            self.assertEqual(hit[0]["mapping"], {"node": "1", "field": field})

    def test_ledger_ids_are_reused(self):
        """账本能改的参数，目录里用同一个 id（不另起一套命名）。"""
        by_id = {e["parameter_id"]: e for e in self.cat["parameters"]}
        for pid, slot in led.TELA_SLOT.items():
            self.assertIn(pid, by_id)
            self.assertEqual(by_id[pid]["mapping"]["field"], slot)
            self.assertTrue(by_id[pid]["addressable"])

    def test_default_value_comes_from_the_template(self):
        by_id = {e["parameter_id"]: e for e in self.cat["parameters"]}
        self.assertEqual(by_id["model.checkpoint"]["default"], self.inputs["checkpoint"])
        self.assertEqual(by_id["video.frames"]["default"], self.inputs["frames"])

    def test_audio_enum_is_the_documented_one(self):
        by_id = {e["parameter_id"]: e for e in self.cat["parameters"]}
        self.assertEqual(by_id["audio.mode"]["enum"], ["forced", "generate", "none"])

    def test_unknown_enum_is_not_invented(self):
        """采样器取值域本包没登记 → 不猜，只写明出处。"""
        by_id = {e["parameter_id"]: e for e in self.cat["parameters"]}
        self.assertEqual(by_id["sampler.name"]["enum"], [])
        self.assertTrue(any("官方 CLI" in n for n in by_id["sampler.name"]["compatibility"]["notes"]))

    def test_deprecated_slot_is_marked(self):
        """旧模板仍带 chain_last_frame 时，目录标 deprecated；新模板不再有该槽。"""
        self.assertNotIn("chain_last_frame", self.inputs)
        legacy_inputs = dict(self.inputs)
        legacy_inputs["chain_last_frame"] = ""
        legacy = pc.build_parameter_catalog(self.models, engine="tela",
                                           template_inputs=legacy_inputs)
        entry = [e for e in legacy["parameters"]
                 if e.get("raw_field") == "chain_last_frame"][0]
        self.assertEqual(entry["compatibility"]["status"], "deprecated")
        self.assertFalse(entry["requires_regenerate"])

    def test_runtime_submitted_prompt_does_not_need_a_rebuild(self):
        by_id = {e["parameter_id"]: e for e in self.cat["parameters"]}
        self.assertFalse(by_id["engine.prompt"]["requires_rebuild"])
        self.assertTrue(by_id["model.checkpoint"]["requires_rebuild"])
        self.assertTrue(by_id["model.checkpoint"]["requires_model_reload"])

    def test_options_come_from_installed_models_only(self):
        by_id = {e["parameter_id"]: e for e in self.cat["parameters"]}
        self.assertEqual(by_id["model.checkpoint"]["options"], ["a-int8.safetensors"])
        self.assertEqual(by_id["lora.list"]["options"], ["pika.safetensors"])

    def test_lora_pool_lists_every_known_lora(self):
        files = [l["file"] for l in self.cat["loras"]]
        self.assertEqual(files, ["pika.safetensors", "other.safetensors"])
        self.assertTrue(self.cat["loras"][0]["installed"])
        self.assertFalse(self.cat["loras"][1]["installed"])


class ComfyUICatalogTests(unittest.TestCase):
    def setUp(self):
        self.models = {"schema_version": "model-catalog/v1",
                       "engines": {"comfyui": {"dirs": {
                           "checkpoints": ["h3.safetensors"], "loras": ["pika.safetensors"],
                           "vae": ["v.safetensors"], "text_encoders": ["c.safetensors"]}}}}
        self.cat = pc.build_parameter_catalog(self.models, engine="comfyui", graph=cf_graph())

    def test_mapping_is_the_real_node_and_field(self):
        by_id = {e["parameter_id"]: e for e in self.cat["parameters"]}
        self.assertEqual(by_id["cf.node.170.unet_name"]["mapping"],
                         {"node": "170", "field": "unet_name"})
        self.assertEqual(by_id["cf.node.123.sampler_name"]["mapping"],
                         {"node": "123", "field": "sampler_name"})

    def test_unknown_node_class_is_not_invented(self):
        """MiniMaxH3ReferenceToVideo 不在参数表里 → 目录里不出现它的字段。"""
        ids = [e["parameter_id"] for e in self.cat["parameters"]]
        self.assertFalse([i for i in ids if "136" in i])

    def test_options_come_from_the_local_model_dirs(self):
        by_id = {e["parameter_id"]: e for e in self.cat["parameters"]}
        self.assertEqual(by_id["cf.node.170.unet_name"]["options"], ["h3.safetensors"])
        self.assertEqual(by_id["cf.node.169.lora_name"]["options"], ["pika.safetensors"])

    def test_definition_makes_a_parameter_addressable(self):
        cat = pc.build_parameter_catalog(self.models, engine="comfyui", graph=cf_graph(),
                                         definitions={"model.checkpoint": {
                                             "mapping": {"node": "170", "field": "unet_name"}}})
        by_id = {e["parameter_id"]: e for e in cat["parameters"]}
        self.assertTrue(by_id["cf.node.170.unet_name"]["addressable"])
        self.assertEqual(by_id["cf.node.170.unet_name"]["ledger_id"], "model.checkpoint")


class OverlayAndValidationTests(unittest.TestCase):
    def setUp(self):
        self.inputs = TELA_TEMPLATE["1"]["inputs"]
        self.models = fake_models(checkpoints=["a-int8.safetensors"],
                                  loras=["pika.safetensors"],
                                  installed_ckpts=["a-int8.safetensors"],
                                  installed_loras=["pika.safetensors"])
        self.cat = pc.build_parameter_catalog(self.models, engine="tela",
                                               template_inputs=self.inputs)

    def test_overlay_puts_value_and_source_on_the_entry(self):
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"sampler.cfg": 1.25},
                  "jobs": {"S09": {"sampler.cfg": 0.75}}}
        resolved = led.resolve(ledger, "tela", graph=TELA_TEMPLATE, job_id="S09")
        pc.overlay_resolved(self.cat, resolved)
        by_id = {e["parameter_id"]: e for e in self.cat["parameters"]}
        self.assertEqual(by_id["sampler.cfg"]["value"], 0.75)
        self.assertEqual(by_id["sampler.cfg"]["source"], "job")
        self.assertEqual(by_id["sampler.name"]["source"], "engine_default")

    def test_overlay_fills_lora_strength_and_mode(self):
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"loras": [{"file": "pika.safetensors", "strength": 0.6,
                                         "mode": "branch"}]}}
        resolved = led.resolve(ledger, "tela", graph=TELA_TEMPLATE)
        pc.overlay_resolved(self.cat, resolved)
        obj = [l for l in self.cat["loras"] if l["file"] == "pika.safetensors"][0]
        self.assertEqual(obj["strength"]["value"], 0.6)
        self.assertEqual(obj["mode"]["value"], "branch")

    def test_unknown_parameter_is_a_warning(self):
        issues = pc.validate_against_catalog(
            {"sampler.nonexistent": {"value": 1, "source": "project"}}, self.cat)
        codes = {i["code"] for i in issues}
        self.assertIn("PARAM_NOT_IN_CATALOG", codes)
        self.assertEqual([i for i in issues if i["code"] == "PARAM_NOT_IN_CATALOG"][0]["level"],
                         "warning")

    def test_value_outside_installed_list_is_an_error(self):
        issues = pc.validate_against_catalog(
            {"model.checkpoint": {"value": "not-installed.safetensors", "source": "project"}},
            self.cat)
        errs = [i for i in issues if i["level"] == "error"]
        self.assertTrue(errs)
        self.assertEqual(errs[0]["code"], "PARAM_VALUE_NOT_INSTALLED")

    def test_value_outside_enum_is_an_error(self):
        issues = pc.validate_against_catalog(
            {"audio.mode": {"value": "yolo", "source": "project"}}, self.cat)
        errs = [i for i in issues if i["level"] == "error"]
        self.assertEqual(errs[0]["code"], "PARAM_VALUE_NOT_ALLOWED")

    def test_lora_mode_outside_the_documented_set_is_an_error(self):
        issues = pc.validate_against_catalog(
            {"lora.pika.mode": {"value": "melt", "source": "project"}}, self.cat)
        errs = [i for i in issues if i["level"] == "error"]
        self.assertEqual(errs[0]["code"], "PARAM_VALUE_NOT_ALLOWED")

    def test_lora_not_in_the_pool_is_a_warning(self):
        issues = pc.validate_against_catalog(
            {"lora.unknown_lora.strength": {"value": 1.0, "source": "project"}}, self.cat)
        codes = {i["code"] for i in issues}
        self.assertIn("PARAM_LORA_NOT_IN_CATALOG", codes)


class ModelCatalogTests(unittest.TestCase):
    def test_only_weight_files_count(self):
        self.assertTrue(mc._is_weight("a.safetensors"))
        self.assertTrue(mc._is_weight("b.ckpt"))
        self.assertFalse(mc._is_weight("a.metadata.json"))
        self.assertFalse(mc._is_weight("a.webp"))
        self.assertFalse(mc._is_weight("a.mp4"))

    def test_comfyui_type_paths_from_real_extra_model_paths(self):
        """ComfyUI 的 extra_model_paths.yaml 是按类型写路径的，必须按类型认。"""
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            models = root / "models"
            (models / "diffusion_models").mkdir(parents=True)
            (models / "loras").mkdir(parents=True)
            (models / "diffusion_models" / "h3.safetensors").write_bytes(b"x")
            (models / "diffusion_models" / "h3.metadata.json").write_bytes(b"x")
            (models / "loras" / "pika.safetensors").write_bytes(b"x")
            (root / "extra_model_paths.yaml").write_text(
                "local:\n"
                f"  base_path: {models.as_posix()}\n"
                "  checkpoints: checkpoints\n"
                "  diffusion_models: diffusion_models\n"
                "  unet: diffusion_models\n"
                "  loras: loras\n", encoding="utf-8")
            roots, type_paths, other = mc.comfyui_paths(root)
            self.assertIn("diffusion_models", type_paths)
            self.assertIn("loras", type_paths)
            cat = mc.comfyui_models(roots, type_paths)
            self.assertEqual(cat["dirs"]["diffusion_models"], ["h3.safetensors"])
            self.assertEqual(cat["dirs"]["loras"], ["pika.safetensors"])

    def test_compatibility_flags_prequant_lora_without_branch(self):
        issues = mc.check_compatibility(
            "a-nvfp4.safetensors", "dit=nvfp4a8,vae-video-dec=int8",
            [{"file": "pika.safetensors", "mode": "fold"}])
        codes = {i["code"] for i in issues}
        self.assertIn("LORA_MODE_REQUIRES_PREDQUANT", codes)

    def test_model_catalog_accepts_official_int8_fold(self):
        issues = mc.check_compatibility("a-int8.safetensors", "dit=int8,vae-video-dec=int8",
                                        [{"file": "pika.safetensors", "mode": "fold"}])
        self.assertNotIn("LORA_MODE_REQUIRES_PREDQUANT", {i["code"] for i in issues})

    def test_cf_does_not_inherit_tela_mode_restrictions(self):
        issues = mc.check_compatibility("a-int8.safetensors", "dit=int8",
                                        [{"file": "pika.safetensors"}], engine="comfyui")
        self.assertEqual(issues, [])

    def test_compatibility_accepts_branch_on_prequant(self):
        issues = mc.check_compatibility(
            "a-int8.safetensors", "dit=int8,vae-video-dec=int8",
            [{"file": "pika.safetensors", "mode": "branch"}])
        self.assertEqual([i for i in issues if i["code"] == "LORA_MODE_REQUIRES_PREDQUANT"], [])

    def test_compatibility_flags_lcm_without_lora(self):
        issues = mc.check_compatibility("a.safetensors", None, [], sampler="lcm")
        codes = {i["code"] for i in issues}
        self.assertIn("SAMPLER_REQUIRES_LORA", codes)

    def test_compatibility_flags_invalid_mode(self):
        issues = mc.check_compatibility("a.safetensors", None,
                                       [{"file": "pika.safetensors", "mode": "melt"}])
        codes = {i["code"] for i in issues}
        self.assertIn("LORA_MODE_INVALID", codes)


if __name__ == "__main__":
    unittest.main()
