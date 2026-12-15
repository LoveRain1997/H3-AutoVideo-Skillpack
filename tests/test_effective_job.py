import copy
import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from effective_job import (merge_profile_parameters, tela_mode_allowed, compile_job,
                           EffectiveJobError, tela_profile_errors, effective_fingerprint)


class StubLedger:
    def resolve(self, ledger, engine, *, job_id, graph):
        return {"params": copy.deepcopy(ledger[graph["1"]["inputs"]["checkpoint"]])}

    def verify(self, resolved, graph, engine):
        return []


def graph(ckpt, steps):
    return {"1": {"class_type": "TelaVideo", "inputs": {"checkpoint": ckpt, "steps": steps,
            "quant": "dit=int8", "sampler": "lcm", "dwd_adapter": ""}}}


def parameter(value, field, source="job"):
    return {"value": value, "mapping": {"node": "1", "field": field}, "source": source}


class EffectiveJobTests(unittest.TestCase):
    def setUp(self):
        self.profile = {"engine": "tela", "project_default": {
            "model": {"checkpoint": "A", "quant": "dit=int8", "dwd_adapter": "adapter"},
            "sampler": {"sampler": "piflow", "steps": 4}, "loras": []},
            "jobs": {"S02": {"model": {"checkpoint": "B"}, "sampler": {"sampler": "lcm", "steps": 6}, "loras": []}}}

    def test_project_default_written_to_consumed_layer(self):
        cfg = {}
        merge_profile_parameters(cfg, self.profile)
        self.assertNotIn("defaults", cfg["parameters"])
        self.assertEqual(cfg["parameters"]["project"]["model"]["checkpoint"], "A")
        self.assertEqual(cfg["parameters"]["project"]["sampler"]["steps"], 4)

    def test_job_clears_previous_adapter(self):
        cfg = {}
        merge_profile_parameters(cfg, self.profile)
        self.assertEqual(cfg["parameters"]["jobs"]["S02"]["model"]["dwd_adapter"], "")

    def test_explicit_overrides_preserved(self):
        cfg = {"parameters": {"project": {"model.checkpoint": "custom", "sampler.name": "euler", "loras": [{"file": "custom"}]}}}
        merge_profile_parameters(cfg, self.profile)
        p = cfg["parameters"]["project"]
        self.assertEqual(p["model.checkpoint"], "custom")
        self.assertNotIn("checkpoint", p["model"])
        self.assertNotIn("sampler", p["sampler"])
        self.assertEqual(p["loras"], [{"file": "custom"}])

    def test_cf_does_not_import_tela_parameters(self):
        cfg = {}
        merge_profile_parameters(cfg, {**self.profile, "engine": "comfyui"})
        self.assertEqual(cfg, {})

    def test_obsolete_defaults_rejected(self):
        with self.assertRaises(EffectiveJobError):
            merge_profile_parameters({"parameters": {"defaults": {}}}, self.profile)

    def test_int8_fold_allowed(self):
        self.assertTrue(tela_mode_allowed("h3-int8.safetensors", "dit=int8,vae-video-dec=int8", "fold"))
        self.assertFalse(tela_mode_allowed("h3-int8.safetensors", "dit=int8", None))

    def test_nvfp4_not_masked_by_int8_vae(self):
        self.assertFalse(tela_mode_allowed("h3-nvfp4.safetensors", "dit=nvfp4a8,vae-video-dec=int8", "fold"))
        self.assertTrue(tela_mode_allowed("h3-nvfp4.safetensors", "dit=nvfp4a8,vae-video-dec=int8", "branch"))

    def test_dit_quant_not_vae_quant(self):
        self.assertTrue(tela_mode_allowed("h3-bf16.safetensors", "dit=bf16,vae-video-dec=int4", "fold"))

    def test_each_job_reads_its_own_graph(self):
        a, b = graph("A", 12), graph("B", 20)
        ledger = {"A": {"sampler.steps": parameter(12, "steps", "engine_default")},
                  "B": {"sampler.steps": parameter(20, "steps", "engine_default")}}
        x = compile_job(StubLedger(), ledger, "tela", "S01", a)
        y = compile_job(StubLedger(), ledger, "tela", "S02", b)
        self.assertEqual(x["graph"]["1"]["inputs"]["steps"], 12)
        self.assertEqual(y["graph"]["1"]["inputs"]["steps"], 20)
        self.assertNotEqual(effective_fingerprint(x["parameters"]), effective_fingerprint(y["parameters"]))

    def test_job_patch_does_not_mutate_shared_graph(self):
        a = graph("A", 12)
        x = compile_job(StubLedger(), {"A": {"sampler.steps": parameter(4, "steps")}}, "tela", "S01", a)
        self.assertEqual(a["1"]["inputs"]["steps"], 12)
        self.assertEqual(x["graph"]["1"]["inputs"]["steps"], 4)

    def test_missing_mapping_field_is_rejected(self):
        with self.assertRaises(EffectiveJobError):
            compile_job(StubLedger(), {"A": {"sampler.steps": parameter(4, "not-real")}}, "tela", "S01", graph("A", 12))

    def test_duplicate_mapping_conflict_is_rejected(self):
        with self.assertRaisesRegex(EffectiveJobError, "PARAM_MAPPING_CONFLICT"):
            compile_job(StubLedger(), {"A": {"a": parameter(4, "steps"), "b": parameter(8, "steps")}}, "tela", "S01", graph("A", 12))

    def test_explicit_value_beats_alias_engine_default(self):
        x = compile_job(StubLedger(), {"A": {"a": parameter(4, "steps"), "b": parameter(12, "steps", "engine_default")}}, "tela", "S01", graph("A", 12))
        self.assertEqual(x["graph"]["1"]["inputs"]["steps"], 4)
        self.assertNotIn("b", x["parameters"])

    def test_unbound_semantic_param_is_error_in_managed_project(self):
        with self.assertRaisesRegex(EffectiveJobError, "PARAM_UNBOUND_EXECUTION_VALUE"):
            compile_job(StubLedger(), {"A": {"model.checkpoint": {"value": "B", "mapping": None, "source": "project"}}}, "comfyui", "S01", graph("A", 12), strict=True)

    def test_dwd_binding_rejects_wrong_adapter_and_steps(self):
        errs = tela_profile_errors(self.profile["project_default"], graph("A", 6))
        self.assertTrue(any("dwd_adapter" in e for e in errs))
        self.assertTrue(any("steps" in e for e in errs))

    def test_standard_route_rejects_inherited_dwd(self):
        g = graph("B", 6)
        g["1"]["inputs"]["dwd_adapter"] = "adapter"
        self.assertTrue(tela_profile_errors(self.profile["jobs"]["S02"], g))

    def test_correct_dwd_bundle_passes(self):
        g = graph("A", 4)
        g["1"]["inputs"].update(sampler="piflow", dwd_adapter="adapter")
        self.assertEqual(tela_profile_errors(self.profile["project_default"], g), [])


if __name__ == "__main__":
    unittest.main()
