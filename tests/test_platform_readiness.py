import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import platform_readiness as pr


def cf_graph():
    return {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "model.safetensors"}},
            "2": {"class_type": "LoadImage", "inputs": {"image": "not-uploaded.png"}},
            "3": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}}}


def cf_facts():
    return {"devices": [{"name": "AMD GPU"}], "object_info": {
        "UNETLoader": {"input": {"required": {"unet_name": [["model.safetensors"]]}}},
        "LoadImage": {"input": {"required": {"image": [[]]}}},
        "KSamplerSelect": {"input": {"required": {"sampler_name": ["COMBO", {"options": ["euler"]}]}}}}}


def tela_req():
    return {"checkpoint": "model", "quant": "dit=int8", "lora": ["a:1:fold"], "dwd_adapter": "adapter"}


def tela_facts():
    return {"observed": True, "runtime": {"version": "0.5.4", "ready": True},
            "gpu_state": "supported", "gpu": {"cc": 89, "vram_total_mb": 16000},
            "media": {"ffmpeg": "ffmpeg", "ffprobe": "ffprobe"},
            "files": {"diffusion_models": ["model"], "loras": ["a"], "vae": ["vae"]},
            "adapters": ["adapter"], "base_stack": [{"file": "vae", "dir": "vae"}],
            "weight_catalog": {"model": {"format": "INT8"}}, "quant_formats": {"dit=int8": ["INT8", "W6A8"]}}


class PlatformTests(unittest.TestCase):
    def test_cf_pass_does_not_require_cuda(self):
        self.assertEqual(pr.assess_cf(pr.requirements_for_graph(cf_graph(), "comfyui"), cf_facts())["state"], "preflight_pass")

    def test_unavailable_cf_is_unknown(self):
        self.assertEqual(pr.assess_cf({}, {})["state"], "unknown")

    def test_missing_cf_class_blocks(self):
        facts = cf_facts(); del facts["object_info"]["UNETLoader"]
        self.assertEqual(pr.assess_cf(pr.requirements_for_graph(cf_graph(), "comfyui"), facts)["state"], "blocked")

    def test_empty_model_combo_blocks(self):
        facts = cf_facts(); facts["object_info"]["UNETLoader"]["input"]["required"]["unet_name"] = [[]]
        self.assertEqual(pr.assess_cf(pr.requirements_for_graph(cf_graph(), "comfyui"), facts)["state"], "blocked")

    def test_wrong_sampler_combo_blocks(self):
        graph = cf_graph(); graph["3"]["inputs"]["sampler_name"] = "piflow"
        self.assertEqual(pr.assess_cf(pr.requirements_for_graph(graph, "comfyui"), cf_facts())["state"], "blocked")

    def test_mapped_media_not_required_to_be_uploaded(self):
        req = pr.requirements_for_graph(cf_graph(), "comfyui")
        self.assertNotIn("image", req["nodes"][1]["inputs"])

    def test_probe_offline_preserves_unknown(self):
        def fail(*args): raise OSError("offline")
        self.assertEqual(pr.assess_cf({}, pr.probe_cf("http://localhost:8188", fail))["state"], "unknown")

    def test_tela_pass(self):
        self.assertEqual(pr.assess_tela(tela_req(), tela_facts())["state"], "preflight_pass")

    def test_nvfp4_fold_blocks(self):
        r = tela_req(); r["quant"] = "dit=nvfp4a8"
        self.assertTrue(any("LORA_MODE_INCOMPATIBLE" in v for v in pr.assess_tela(r, tela_facts())["blockers"]))

    def test_cf_missing_combo_schema_is_unknown(self):
        f = cf_facts(); f["object_info"]["UNETLoader"]["input"]["required"]["unet_name"] = ["COMBO", {}]
        self.assertEqual(pr.assess_cf(pr.requirements_for_graph(cf_graph(), "comfyui"), f)["state"], "unknown")

    def test_tela_image_graph_requirements(self):
        g = {"1": {"class_type": "TelaImage", "inputs": {"checkpoint": "image"}}}
        self.assertEqual(pr.requirements_for_graph(g, "tela")["checkpoint"], "image")

    def test_local_doctor_not_server_identity(self):
        f = tela_facts(); f["server_identity_unverified"] = True
        self.assertEqual(pr.assess_tela(tela_req(), f)["state"], "unknown")

    def test_tela_missing_adapter(self):
        f = tela_facts(); f["adapters"] = []
        self.assertIn("TELA_DWD_ADAPTER_MISSING:adapter", pr.assess_tela(tela_req(), f)["blockers"])

    def test_tela_unknown_roots(self):
        f = tela_facts(); f["files"] = None
        self.assertEqual(pr.assess_tela(tela_req(), f)["state"], "unknown")

    def test_tela_missing_vae(self):
        f = tela_facts(); f["files"]["vae"] = []
        self.assertIn("TELA_WEIGHT_MISSING:vae/vae", pr.assess_tela(tela_req(), f)["blockers"])

    def test_tela_incompatible_gpu(self):
        f = tela_facts(); f["weight_catalog"]["model"]["requires_cc"] = [120]
        self.assertEqual(pr.assess_tela(tela_req(), f)["state"], "blocked")

    def test_tela_unknown_version(self):
        f = tela_facts(); f["runtime"] = {}
        self.assertEqual(pr.assess_tela(tela_req(), f)["state"], "unknown")

    def test_tela_quant_mismatch(self):
        f = tela_facts(); f["weight_catalog"]["model"]["format"] = "NVFP4"
        self.assertEqual(pr.assess_tela(tela_req(), f)["state"], "blocked")

    def test_job_reports_do_not_share_weight_state(self):
        a, b = tela_req(), tela_req(); b["checkpoint"] = "missing"
        inv = {"engine": "tela", "jobs": {"S01": {"workflow": "a", "runtime_requirements": a},
               "S02": {"workflow": "b", "runtime_requirements": b}}, "workflows": {}, "models": []}
        got = pr.report(inv, tela_facts())
        self.assertEqual(got["jobs"]["S01"]["selected"]["state"], "preflight_pass")
        self.assertEqual(got["jobs"]["S02"]["selected"]["state"], "blocked")


if __name__ == "__main__":
    unittest.main()
