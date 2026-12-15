"""全参数账本（parameter-ledger/v1）回归测试。

规格：《H3 生成工程系统改造方案》§二 / P0-2——四层覆盖（Run > Job > Target > 项目默认 >
引擎默认）、模型与 LoRA 是独立对象、参数映射必须落在真实工作流上、生效快照要写出来。

这些测试钉的是四件事：
  1. 覆盖优先级真的按 Run > Job > Target > 项目默认 生效；
  2. 模型 / LoRA 是对象，LoRA 带 file / strength / mode，模式写进 Tela 的 lora 槽；
  3. 映射指向不存在的节点或字段 → 报错（防止编造节点 ID）；
  4. LoRA 模式与预量化基础模型不相容 → 报错；lcm 采样必须配 LoRA。
"""
from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "runner") not in sys.path:
    sys.path.insert(0, str(REPO / "runner"))


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


led = load("parameter_ledger", REPO / "tools" / "parameter_ledger.py")


def tela_template() -> dict:
    return json.loads((REPO / "templates" / "tela" / "tela-video-ref2va.json")
                      .read_text(encoding="utf-8"))


def cf_graph() -> dict:
    return {
        "170": {"class_type": "UNETLoader", "inputs": {"unet_name": "h3.safetensors",
                                                        "weight_dtype": "fp8"}},
        "169": {"class_type": "LoraLoaderModelOnly", "inputs": {"lora_name": "pika.safetensors",
                                                                "strength_model": 0.8}},
        "123": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
    }


class ResolvePrecedenceTests(unittest.TestCase):
    def ledger(self) -> dict:
        return {
            "schema_version": "parameter-ledger/v1",
            "project": {"sampler.cfg": 1.0, "sampler.name": "euler"},
            "targets": {"tela": {"sampler.cfg": 1.1}},
            "jobs": {"S09": {"sampler.cfg": 1.2}},
            "runs": {"try01": {"sampler.cfg": 1.3}},
        }

    def test_project_default_only(self):
        r = led.resolve(self.ledger(), "comfyui")
        self.assertEqual(r["params"]["sampler.cfg"]["value"], 1.0)
        self.assertEqual(r["params"]["sampler.cfg"]["source"], "project")

    def test_target_beats_project(self):
        r = led.resolve(self.ledger(), "tela")
        self.assertEqual(r["params"]["sampler.cfg"]["value"], 1.1)
        self.assertEqual(r["params"]["sampler.cfg"]["source"], "target")

    def test_job_beats_target(self):
        r = led.resolve(self.ledger(), "tela", job_id="S09")
        self.assertEqual(r["params"]["sampler.cfg"]["value"], 1.2)
        self.assertEqual(r["params"]["sampler.cfg"]["source"], "job")

    def test_run_beats_job(self):
        r = led.resolve(self.ledger(), "tela", job_id="S09", run_id="try01")
        self.assertEqual(r["params"]["sampler.cfg"]["value"], 1.3)
        self.assertEqual(r["params"]["sampler.cfg"]["source"], "run")

    def test_other_engine_target_does_not_leak(self):
        r = led.resolve(self.ledger(), "comfyui", job_id="S09")
        self.assertEqual(r["params"]["sampler.cfg"]["value"], 1.2)


class ModelAndLoraTests(unittest.TestCase):
    def test_model_is_an_object_with_its_own_fields(self):
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"model": {"checkpoint": "h3-int8.safetensors",
                                        "quant": "dit=int8,vae-video-dec=int8"}}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        self.assertEqual(r["model"]["checkpoint"], "h3-int8.safetensors")
        self.assertEqual(r["params"]["model.checkpoint"]["source"], "project")

    def test_lora_is_an_object_with_strength_and_mode(self):
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"loras": [{"file": "pika_h3_flex_ref2va_v1_bf16.safetensors",
                                         "strength": 0.8, "mode": "branch"}]}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        lora = r["loras"][0]
        self.assertEqual(lora["strength"], 0.8)
        self.assertEqual(lora["mode"], "branch")
        self.assertEqual(r["params"]["lora.pika_h3_flex_ref2va_v1_bf16.spec"]["value"],
                         "pika_h3_flex_ref2va_v1_bf16.safetensors:0.8:branch")

    def test_tela_lora_slot_is_a_composed_list(self):
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"loras": [{"file": "a.safetensors", "strength": 1.0,
                                         "mode": "branch"}]}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        self.assertEqual(r["params"]["lora.list"]["value"], ["a.safetensors:1:branch"])
        self.assertEqual(r["params"]["lora.list"]["mapping"],
                         {"node": "1", "field": "lora"})

    def test_explicit_empty_lora_list_clears_the_preset(self):
        ledger = {"schema_version": "parameter-ledger/v1", "project": {"loras": []}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        self.assertEqual(r["loras"], [])
        self.assertEqual(r["params"]["lora.list"]["value"], [])

    def test_preset_lora_survives_when_no_layer_declares_loras(self):
        """加一个 parameters 段不能把模板预置的 LoRA 抹掉（抹掉会让 lcm 直接不合法）。"""
        ledger = {"schema_version": "parameter-ledger/v1", "project": {"sampler.cfg": 1.2}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        self.assertEqual(len(r["loras"]), 1)
        self.assertEqual(r["loras"][0]["file"], "pika_h3_flex_ref2va_v1_bf16.safetensors")
        self.assertEqual(r["params"]["lora.list"]["value"],
                         ["pika_h3_flex_ref2va_v1_bf16.safetensors:1:fold"])

    def test_layer_lora_list_replaces_the_preset(self):
        """层里写了 loras → 该层说了算（预置不在列表里就不下发）。"""
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"loras": [{"file": "a.safetensors", "strength": 1.0,
                                         "mode": "branch"}]}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        self.assertEqual([l["file"] for l in r["loras"]], ["a.safetensors"])

    def test_flat_lora_field_override_reaches_the_engine_slot(self):
        """层里平铺写 lora.<stem>.strength → 引擎槽里的强度必须跟着变。"""
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"lora.pika_h3_flex_ref2va_v1_bf16.strength": 0.75}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        self.assertEqual(r["params"]["lora.pika_h3_flex_ref2va_v1_bf16.strength"]["value"], 0.75)
        self.assertEqual(r["params"]["lora.list"]["value"],
                         ["pika_h3_flex_ref2va_v1_bf16.safetensors:0.75:fold"])

    def test_nested_sampler_from_model_plan_reaches_engine_slots(self):
        """model-plan 的 sampler 是嵌套对象；账本必须展开成 sampler.* 参数。"""
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"sampler": {"sampler": "piflow", "steps": 4,
                                          "cfg": 1.0, "shift": "12/3"}}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        self.assertEqual(r["params"]["sampler.name"]["value"], "piflow")
        self.assertEqual(r["params"]["sampler.steps"]["value"], 4)
        self.assertEqual(r["params"]["sampler.shift"]["value"], "12/3")
        self.assertEqual(r["params"]["sampler.name"]["mapping"],
                         {"node": "1", "field": "sampler"})

    def test_disabled_lora_is_not_sent_to_the_engine(self):
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"loras": [{"file": "pika_h3_flex_ref2va_v1_bf16.safetensors",
                                         "enabled": False}]}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        self.assertEqual(r["params"]["lora.list"]["value"], [])


class MappingVerificationTests(unittest.TestCase):
    def test_missing_node_is_an_error(self):
        ledger = {"schema_version": "parameter-ledger/v1",
                  "definitions": {"model.checkpoint": {"mapping": {"node": "999",
                                                                    "field": "unet_name"}}},
                  "project": {"model": {"checkpoint": "x.safetensors"}}}
        r = led.resolve(ledger, "comfyui", graph=cf_graph())
        issues = led.verify(r, cf_graph(), "comfyui")
        codes = {i["code"] for i in issues}
        self.assertIn("PARAM_MAPPING_NODE_MISSING", codes)

    def test_missing_field_is_an_error(self):
        ledger = {"schema_version": "parameter-ledger/v1",
                  "definitions": {"model.checkpoint": {"mapping": {"node": "170",
                                                                    "field": "not_a_field"}}},
                  "project": {"model": {"checkpoint": "x.safetensors"}}}
        r = led.resolve(ledger, "comfyui", graph=cf_graph())
        issues = led.verify(r, cf_graph(), "comfyui")
        codes = {i["code"] for i in issues}
        self.assertIn("PARAM_MAPPING_FIELD_MISSING", codes)

    def test_parameter_without_mapping_is_only_a_warning(self):
        ledger = {"schema_version": "parameter-ledger/v1", "project": {"note.free": "x"}}
        r = led.resolve(ledger, "comfyui", graph=cf_graph())
        issues = led.verify(r, cf_graph(), "comfyui")
        w = [i for i in issues if i["code"] == "PARAM_NO_MAPPING"]
        self.assertTrue(w)
        self.assertEqual(w[0]["level"], "warning")


class LoraCompatibilityTests(unittest.TestCase):
    def test_prequant_base_requires_branch_or_ref(self):
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"model": {"quant": "dit=int8,vae-video-dec=int8"},
                              "loras": [{"file": "a.safetensors", "strength": 1.0}]}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        issues = led.verify(r, tela_template(), "tela")
        codes = {i["code"] for i in issues}
        self.assertIn("PARAM_LORA_MODE_REQUIRED", codes)

    def test_official_int8_fold_passes_with_model_layer(self):
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"model": {"quant": "dit=int8,vae-video-dec=int8"},
                              "loras": [{"file": "a.safetensors", "strength": 1.0, "mode": "fold"}]}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        self.assertNotIn("PARAM_LORA_MODE_REQUIRED", {i["code"] for i in led.verify(r, tela_template(), "tela")})

    def test_flat_model_override_does_not_get_overwritten_by_nested(self):
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"model": {"checkpoint": "default.safetensors"}},
                  "jobs": {"S02": {"model.checkpoint": "job.safetensors"}}}
        r = led.resolve(ledger, "tela", job_id="S02", graph=tela_template())
        self.assertEqual(r["params"]["model.checkpoint"]["value"], "job.safetensors")
        self.assertEqual(r["model"]["checkpoint"], "job.safetensors")

    def test_branch_mode_on_prequant_base_passes(self):
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"model": {"quant": "dit=int8,vae-video-dec=int8"},
                              "loras": [{"file": "a.safetensors", "strength": 1.0,
                                         "mode": "branch"}]}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        issues = led.verify(r, tela_template(), "tela")
        codes = {i["code"] for i in issues}
        self.assertNotIn("PARAM_LORA_MODE_REQUIRED", codes)

    def test_invalid_lora_mode_is_rejected(self):
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"loras": [{"file": "a.safetensors", "mode": "melt"}]}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        issues = led.verify(r, tela_template(), "tela")
        codes = {i["code"] for i in issues}
        self.assertIn("PARAM_LORA_MODE_INVALID", codes)

    def test_lcm_sampler_requires_a_lora(self):
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"sampler.name": "lcm", "loras": []}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        issues = led.verify(r, tela_template(), "tela")
        codes = {i["code"] for i in issues}
        self.assertIn("PARAM_SAMPLER_REQUIRES_LORA", codes)

    def test_lcm_sampler_is_fine_with_the_preset_lora(self):
        """模板预置的 LoRA 还在 → lcm 合法（清空预置才不合法）。"""
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"sampler.name": "lcm"}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        issues = led.verify(r, tela_template(), "tela")
        codes = {i["code"] for i in issues}
        self.assertNotIn("PARAM_SAMPLER_REQUIRES_LORA", codes)


class ApplyAndSnapshotTests(unittest.TestCase):
    def test_apply_writes_into_the_real_template(self):
        tpl = tela_template()
        ledger = {"schema_version": "parameter-ledger/v1",
                  "project": {"sampler.cfg": 1.25,
                              "loras": [{"file": "a.safetensors", "strength": 0.5,
                                         "mode": "branch"}]}}
        r = led.resolve(ledger, "tela", graph=tpl)
        changed = led.apply_to_graph(r, tpl, "tela")
        self.assertIn("1.cfg", changed)
        self.assertEqual(tpl["1"]["inputs"]["cfg"], 1.25)
        self.assertEqual(tpl["1"]["inputs"]["lora"], ["a.safetensors:0.5:branch"])

    def test_snapshot_records_value_source_and_hash(self):
        ledger = {"schema_version": "parameter-ledger/v1", "project": {"sampler.cfg": 1.0}}
        r = led.resolve(ledger, "tela", graph=tela_template())
        snap = led.snapshot(r, "tela")
        self.assertEqual(snap["params"]["sampler.cfg"]["value"], 1.0)
        self.assertEqual(snap["params"]["sampler.cfg"]["source"], "project")
        self.assertEqual(snap["params"]["model.checkpoint"]["source"], "engine_default")
        self.assertTrue(snap["effective_sha256"])

    def test_engine_default_is_read_from_the_real_template(self):
        tpl = tela_template()
        r = led.resolve({"schema_version": "parameter-ledger/v1"}, "tela", graph=tpl)
        self.assertEqual(r["params"]["model.checkpoint"]["value"], tpl["1"]["inputs"]["checkpoint"])
        self.assertEqual(r["params"]["model.checkpoint"]["source"], "engine_default")


if __name__ == "__main__":
    unittest.main()
