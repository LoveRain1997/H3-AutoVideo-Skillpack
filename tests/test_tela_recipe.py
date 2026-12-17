"""Fact-only regression for official Tela model bundle compilation."""
import copy
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import model_plan as mp
import parameter_ledger as pl
import effective_job as ej


class TestTelaRecipe(unittest.TestCase):
    def setUp(self):
        self.catalog = mp.load_catalog(REPO)
        self.profiles = mp.profile_map(self.catalog)

    def test_nvfp4_requires_explicit_trial(self):
        profile = self.profiles["h3-ref2va-nvfp4"]
        self.assertEqual(profile["engine_support"]["tela"]["status"], "documented")
        self.assertTrue(mp.profile_problems(profile, "tela"))
        self.assertFalse(mp.profile_problems(profile, "tela", allow_unverified=True))
        self.assertTrue(mp.profile_problems(profile, "comfyui", allow_unverified=True))

    def compile_jobs(self):
        plan = {"engine": "tela", "project_default": {
            "profile_id": "h3-ref2va-nvfp4", "reason": "synthetic trial fixture",
            "allow_unverified": True}, "jobs": {
                "S02": {"profile_id": "pih3-1.0-dwd-4step", "reason": "synthetic alternate route"}}}
        res = mp.resolve_plan(plan, self.catalog, engine="tela", scene_ids=["S01", "S02"])
        cfg = mp.apply_to_build_config({}, res)
        graphs = {}
        for jid, name in (("S01", "ref2va"), ("S02", "fl2va")):
            graph = json.loads((REPO / f"templates/tela/tela-video-{name}.json").read_text(encoding="utf-8"))
            # Mirror build.tela_mode_graph's optional native input normalization.
            graph["1"]["inputs"].setdefault("lora", [])
            graph["1"]["inputs"].setdefault("knots", "")
            graphs[jid] = ej.compile_job(pl, cfg["parameters"], "tela", jid, graph, strict=True)["graph"]
        return res, graphs

    def test_recipe_lands_and_dwd_clears_curve(self):
        res, graphs = self.compile_jobs()
        one, two = (graphs[j]["1"]["inputs"] for j in ("S01", "S02"))
        self.assertEqual(one["lora"], ["pika_h3_flex_ref2va_v1_bf16.safetensors:1:branch"])
        self.assertEqual(one["knots"], self.profiles["h3-ref2va-nvfp4"]["knots"])
        self.assertEqual(one["steps"], 6)
        self.assertEqual(two["knots"], "")
        self.assertEqual(two["lora"], [])
        self.assertEqual(two["steps"], 4)
        self.assertEqual(ej.tela_profile_errors(res["project_default"], graphs["S01"]), [])
        self.assertEqual(ej.tela_profile_errors(res["jobs"]["S02"], graphs["S02"]), [])

    def test_wrong_curve_and_wrong_lora_detected(self):
        res, graphs = self.compile_jobs()
        graph = copy.deepcopy(graphs["S01"])
        graph["1"]["inputs"]["knots"] = ""
        graph["1"]["inputs"]["lora"] = []
        issues = ej.tela_profile_errors(res["project_default"], graph)
        self.assertTrue(any("E_TELA_RECIPE_BINDING" in i for i in issues))
        self.assertTrue(any("E_TELA_RECIPE_LORA_BINDING" in i for i in issues))

    def test_spark_not_visual_identity(self):
        res, graphs = self.compile_jobs()
        graph = graphs["S01"]
        graph["1"]["inputs"]["spark"] = "off"
        self.assertEqual(ej.tela_profile_errors(res["project_default"], graph), [])


if __name__ == "__main__":
    unittest.main()
