import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from generation_strategy import compare_job, comparison_errors


def job():
    return {"expected": {"model": "workflow_native", "sampling": "extended"}, "route_mode": "ref2va",
            "seconds": 12, "ref_files": ["hero.png"], "audio_file": "music.wav",
            "effective_workflow": {"sampling": {"selected": "extended", "control_coupling": [{"switch_id": "160"}],
                "candidates": [{"id": "direct", "nodes": {"1": {"scheduler": "simple", "steps": 20}}},
                               {"id": "extended", "nodes": {"2": {"scheduler": "beta", "steps": 12}},
                                "model_path": {"3": {"class_type": "LoraLoaderModelOnly", "inputs": {"lora_name": "turbo"}}}}]}}}


def model(pid, mode="ref2va", code=None):
    return {"id": pid, "mode": mode, "rejections": [{"code": code}] if code else [],
            "engine_support": {"status": "documented" if code else "runtime_verified"}}


class GenerationStrategyTests(unittest.TestCase):
    def test_branches_are_not_visual_labels(self):
        review = compare_job(job(), [], "dance")
        self.assertEqual([x["id"] for x in review["sampling"]], ["direct", "extended"])
        self.assertTrue(all(x["visual_evidence"] == "unknown" for x in review["sampling"]))

    def test_coupled_model_path_exposed(self):
        review = compare_job(job(), [], "dance")
        self.assertEqual(review["shared_controls"], [{"switch_id": "160"}])
        self.assertEqual(review["sampling"][1]["model_lora_path"][0]["inputs"]["lora_name"], "turbo")
        self.assertEqual(review["sampling"][0]["state"], "requires_derivation")

    def test_unresolved_switch_not_selected(self):
        j = job(); j["effective_workflow"]["sampling"]["candidates"][1]["unresolved_switches"] = ["160"]
        self.assertEqual(compare_job(j, [], "dance")["sampling"][1]["state"], "unknown")

    def test_unknown_sampling_not_guessed(self):
        j = job(); j["effective_workflow"]["sampling"]["selected"] = None
        self.assertTrue(all(x["state"] == "unknown" for x in compare_job(j, [], "dance")["sampling"]))

    def test_native_sampling_no_fake_cf_comparison(self):
        j = job(); j["expected"]["sampling"] = "native"
        j["effective_workflow"]["sampling"] = {"selected": "native", "candidates": [{"id": "native", "parameters": {"steps": 6}}]}
        r = compare_job(j, [], "drama")
        self.assertEqual(r["required_comparisons"]["sampling"], [])
        self.assertEqual(r["sampling"][0]["native_parameters"], {"steps": 6})

    def test_model_alternatives_scoped_to_route(self):
        r = compare_job(job(), [model("ref"), model("fl", "fl2va"), model("bad", code="E_MODEL_ENGINE_UNAVAILABLE")], "dance")
        self.assertEqual(r["required_comparisons"]["model"], ["ref"])
        self.assertEqual(r["models"][1]["state"], "route_change_requires_new_resolution")
        self.assertEqual(r["models"][2]["state"], "static_rejected")

    def test_documented_model_is_trial_only(self):
        r = compare_job(job(), [model("experimental", code="E_MODEL_UNVERIFIED")], "drama")
        self.assertEqual(r["models"][0]["state"], "trial_only")
        self.assertEqual(r["required_comparisons"]["model"], ["experimental"])

    def test_selected_model_not_its_own_alternative(self):
        j = job(); j["expected"]["model"] = "ref"
        r = compare_job(j, [model("ref")], "dance")
        self.assertEqual(r["required_comparisons"]["model"], [])

    def test_no_route_no_assumed_compatible_model(self):
        j = job(); j["route_mode"] = None
        self.assertEqual(compare_job(j, [model("ref")], "dance")["models"][0]["state"], "route_unknown")

    def test_missing_comparison_blocks(self):
        r = compare_job(job(), [], "dance")
        self.assertTrue(comparison_errors(r, {"sampling": {"reason": "looks good"}}))

    def test_wrong_candidate_cannot_clear_gate(self):
        r = compare_job(job(), [], "dance")
        e = comparison_errors(r, {"sampling": {"comparisons": {"static": "not chosen"}}})
        self.assertTrue(any("UNKNOWN" in x for x in e)); self.assertTrue(any("MISSING" in x for x in e))

    def test_real_alternative_with_reason_passes(self):
        r = compare_job(job(), [model("ref")], "dance")
        self.assertEqual(comparison_errors(r, {"sampling": {"comparisons": {"direct": "coupled model change needs a separate trial"}},
                                               "model": {"comparisons": {"ref": "no matching graph binding"}}}), [])

    def test_whitespace_not_reason(self):
        r = compare_job(job(), [], "dance")
        self.assertTrue(comparison_errors(r, {"sampling": {"comparisons": {"direct": " "}}}))

    def test_mode_questions_and_input_facts(self):
        r = compare_job(job(), [], "motion_transfer")
        self.assertIn("源视频", r["questions"][0]); self.assertTrue(r["job_context"]["has_audio"])
        self.assertEqual(r["job_context"]["reference_count"], 1)


class WindowPlanContractTests(unittest.TestCase):
    def test_empty_window_block_rejected(self):
        import tela_window_plan as tw
        p = tw.plan(seconds=6, render_strategy="windowed_long_video")
        self.assertEqual(p["expected_windows"], 2)
        self.assertTrue(tw.validate_plan(p, prompt="first||||second"))
        self.assertEqual(tw.validate_plan(p, prompt="first||second"), [])

    def test_invalid_window_arithmetic_returns_diagnostic(self):
        import tela_window_plan as tw
        p = tw.plan(seconds=6, render_strategy="windowed_long_video")
        p.update(frames=0, overlap=-1)
        self.assertTrue(tw.validate_plan(p, prompt="first||second"))


if __name__ == "__main__":
    unittest.main()
