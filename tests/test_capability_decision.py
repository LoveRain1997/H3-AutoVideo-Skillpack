"""Regression tests for the scoped capability decision gate (no GPU)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import capability_decision as cd


class DecisionGateTests(unittest.TestCase):
    def setUp(self):
        self.inventory = {"engine": "comfyui", "jobs": {"S01": {"expected": {
            "workflow": "wf.json", "model": "workflow_native", "sampling": "extended"},
            "audio_file": "music.wav", "ref_files": ["hero.png"]}}}
        caps = ["model.route_selection", "execution.workflow_analysis", "execution.video_generation", "video.h3.ref2va"]
        self.doc = {"requests": [{"request_id": c, "capability_id": c, "necessity": "hard"} for c in caps]}
        self.resolved = {"requests": [{"request_id": c, "outcome": "satisfied"} for c in caps]}
        axes = {a: {"choice": self.inventory["jobs"]["S01"]["expected"].get(a, "use"), "reason": "reviewed evidence"} for a in cd.AXES}
        self.decisions = {"schema": "capability-decisions/v1", "discovery_sha256": cd.digest(self.inventory), "jobs": {"S01": axes}}

    def check(self):
        return cd.review_errors(self.inventory, self.decisions, self.doc, self.resolved)

    def test_valid_review(self):
        self.assertEqual(self.check(), [])

    def test_real_strategy_candidate_cannot_be_ignored(self):
        from generation_strategy import compare_job
        job = self.inventory["jobs"]["S01"]
        job["route_mode"] = "ref2va"
        job["effective_workflow"] = {"sampling": {"selected": "extended",
            "candidates": [{"id": "extended"}, {"id": "direct"}]}}
        job["strategy_review"] = compare_job(job, [], "dance")
        self.decisions["discovery_sha256"] = cd.digest(self.inventory)
        self.assertTrue(any("E_STRATEGY_COMPARISON_MISSING" in e for e in self.check()))
        self.decisions["jobs"]["S01"]["sampling"]["comparisons"] = {
            "direct": "different model path; requires a separate explicit derivation"}
        self.assertEqual(self.check(), [])

    def test_missing_axis(self):
        del self.decisions["jobs"]["S01"]["sampling"]
        self.assertTrue(any("AXIS_COVERAGE" in x for x in self.check()))

    def test_pending_hard_authorization(self):
        self.resolved["requests"][0]["outcome"] = "needs_confirmation"
        self.assertTrue(any("UNSATISFIED" in x for x in self.check()))

    def test_stale_graph(self):
        self.inventory["graph"] = "changed"
        self.assertTrue(any("STALE" in x for x in self.check()))

    def test_wrong_active_sigma(self):
        self.decisions["jobs"]["S01"]["sampling"]["choice"] = "direct"
        self.assertTrue(any("SELECTION_MISMATCH" in x for x in self.check()))

    def test_audio_cannot_be_ignored(self):
        self.decisions["jobs"]["S01"]["audio"]["choice"] = "not_applicable"
        self.assertTrue(any("REQUIRED_INPUT_IGNORED" in x for x in self.check()))

    def test_scope_and_unknown(self):
        jobs = {"S01": {"scene_id": "A"}, "S02": {"scene_id": "B"}}
        self.assertEqual(cd.targets({"scope": {"job_id": "S02"}}, {}, jobs), ["S02"])
        with self.assertRaises(ValueError):
            cd.targets({"scope": {"job_id": "S03"}}, {}, jobs)
        facts = cd._common_continuity([{"x": {"available": True, "allowed": True}}, {"x": {"available": True, "allowed": None}}])
        self.assertIsNone(facts["capabilities"]["x"]["allowed"])

    def test_hard_route_conflict(self):
        self.inventory["jobs"]["S01"]["route_mode"] = "fl2va"
        self.decisions["discovery_sha256"] = cd.digest(self.inventory)
        self.assertTrue(any("MODEL_ROUTE_CONFLICT" in x for x in self.check()))

    def test_lora_active_branch_not_inactive_branch(self):
        graph = {
            "1": {"class_type": "UNETLoader", "inputs": {}},
            "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": "custom.safetensors", "strength_model": 1.5}},
            "3": {"class_type": "ComfySwitchNode", "inputs": {"switch": False, "on_true": ["2", 0], "on_false": ["1", 0]}},
            "4": {"class_type": "SaveVideo", "inputs": {"video": ["3", 0]}},
        }
        self.assertEqual(cd._lora_entries(graph, "comfyui", {"video_output": {"node": "4"}}), [])
        graph["3"]["inputs"]["switch"] = True
        self.assertEqual(cd._lora_entries(graph, "comfyui", {"video_output": {"node": "4"}}), [("custom.safetensors", 1.5, None)])
        with tempfile.TemporaryDirectory() as root:
            self.assertTrue(cd._lora_errors(root, [("custom.safetensors", 1.5, None)], "comfyui"))

    def test_tela_none_and_zero_strength_are_not_effect_loras(self):
        graph = {"1": {"class_type": "TelaVideo", "inputs": {
            "lora": ["none", "", "off.safetensors:0:fold", "active.safetensors:0.65:branch"]}}}
        self.assertEqual(cd._lora_entries(graph, "tela", {}), [("active.safetensors", 0.65, None)])

    def test_tela_malformed_lora_never_treated_as_disabled(self):
        for value in ("bad.safetensors", "bad.safetensors:nan:fold", "bad.safetensors:1:unknown"):
            graph = {"1": {"class_type": "TelaVideo", "inputs": {"lora": [value]}}}
            with self.subTest(value=value), self.assertRaises(ValueError):
                cd._lora_entries(graph, "tela", {})

    def test_missing_receipt_fails_closed(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertTrue(cd.verify_receipt(root))


if __name__ == "__main__":
    unittest.main()
