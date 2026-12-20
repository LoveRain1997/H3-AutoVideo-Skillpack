"""Regression tests for systemic Skill fixes (model routes, DICI diagnosis,
dual-track bindings, schema consistency, scoped exceptions, diagnose)."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import capability_decision as cd
import capability_engine as ce
import diagnose as dg
import director_intent as di
import model_plan as mp
import review_coverage as rc


def _graph():
    # SaveVideo <- KSampler <- H3(positive) + UNETLoader(model)
    # H3.ref_audio_0 <- LoadAudio 301 (driver); CreateVideo.audio <- LoadAudio 300 (mix)
    return {
        "92": {"class_type": "SaveVideo", "inputs": {"images": ["11", 0]}},
        "10": {"class_type": "KSampler", "inputs": {
            "model": ["20", 0], "positive": ["30", 0], "latent_image": ["40", 0]}},
        "11": {"class_type": "CreateVideo", "inputs": {"images": ["10", 0], "audio": ["300", 0]}},
        "20": {"class_type": "UNETLoader", "inputs": {"unet_name": "custom_model.safetensors"}},
        "30": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {
            "ref_audios.ref_audio_0": ["301", 0]}},
        "40": {"class_type": "EmptyLatentImage", "inputs": {}},
        "300": {"class_type": "LoadAudio", "inputs": {"audio": "mix.wav"}},
        "301": {"class_type": "LoadAudio", "inputs": {"audio": "vocals.wav"}},
    }


class ModelRouteTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {"profiles": []}

    def test_workflow_native_and_custom_model_do_not_require_registered_profile(self):
        plan = {
            "schema": "model-plan/v1", "engine": "comfyui",
            "project_default": {
                "model_route": "workflow_native",
                "checkpoint": "custom_model.safetensors",
                "authority": "user_selected_workflow",
                "checkpoint_replacement": False,
                "reason": "用户已选定本地工作流与模型",
            },
            "jobs": {
                "SEG01": {
                    "model_route": "custom_model",
                    "checkpoint": "custom_model.safetensors",
                    "loader": "UNETLoader",
                    "reason": "指定自定义模型",
                }
            },
        }
        self.assertEqual(mp.check_plan(plan, self.catalog, engine="comfyui"), [])
        res = mp.resolve_plan(plan, self.catalog, engine="comfyui")
        self.assertEqual(res["project_default"]["model_route"], "workflow_native")
        self.assertEqual(res["jobs"]["SEG01"]["model_route"], "custom_model")
        self.assertEqual(mp.model_choice(res["jobs"]["SEG01"]), "custom_model")
        schema = json.loads((REPO / "schemas/model-plan.schema.json").read_text(encoding="utf-8"))
        import jsonschema
        jsonschema.validate(plan, schema)

    def test_custom_model_requires_checkpoint_and_forbids_auto_replacement(self):
        plan = {"schema": "model-plan/v1", "engine": "comfyui",
                "project_default": {"model_route": "custom_model", "reason": "x"},
                "jobs": {"SEG01": {"model_route": "custom_model",
                                   "checkpoint": "a.safetensors",
                                   "checkpoint_replacement": True,
                                   "profile_id": "official",
                                   "reason": "x"}}}
        codes = {i["code"] for i in mp.check_plan(plan, self.catalog, engine="comfyui")}
        self.assertIn("E_MODEL_PLAN_CHECKPOINT", codes)
        self.assertIn("E_MODEL_PLAN_CHECKPOINT_REPLACEMENT", codes)
        self.assertIn("E_MODEL_PLAN_PROFILE_FORBIDDEN", codes)

    def test_cf_graph_proves_custom_and_workflow_native_identity(self):
        g = _graph()
        vm = {"video_output": {"node": "92"}}
        custom = {"model_route": "custom_model",
                  "model": {"checkpoint": "custom_model.safetensors", "loader": "UNETLoader"}}
        self.assertEqual(cd._cf_profile_errors(custom, g, vm), [])
        bad = {"model_route": "custom_model", "model": {"checkpoint": "other.safetensors"}}
        self.assertTrue(any("E_CUSTOM_MODEL_CHECKPOINT_MISMATCH" in e
                            for e in cd._cf_profile_errors(bad, g, vm)))
        native = {"model_route": "workflow_native", "model": {}}
        self.assertEqual(cd._cf_profile_errors(native, g, vm), [])


class DualTrackAndConfigTests(unittest.TestCase):
    def test_dual_track_uses_driver_for_h3_and_delivery_for_mux(self):
        graph = _graph()
        vm = {"video_output": {"node": "92"},
              "audio_input": {"node": "300", "field": "audio"},
              "audio_driver_input": {"node": "301", "field": "audio"}}
        facts = cd._condition_bindings(graph, "comfyui", vm, audio_driver=True)
        self.assertIs(facts["audio_reference_binding"]["available"], True)
        self.assertTrue(any("301" in e for e in facts["audio_reference_binding"]["evidence"]))
        self.assertEqual(dg._audio_wiring_errors(graph, vm, "test"), [])

        conflict = {**vm, "audio_input": {"node": "301", "field": "audio"}}
        self.assertIs(cd._condition_bindings(graph, "comfyui", conflict,
                                             audio_driver=True)["audio_reference_binding"]["available"], False)
        self.assertTrue(any("E_AUDIO_TRACKS_NOT_DISTINCT" in e for e in
                            dg._audio_wiring_errors(graph, conflict, "test")))

    def test_build_config_schema_allows_image_slot_arrays(self):
        cfg = {
            "schema": "build-config/v1", "mode": "dance", "engine": "comfyui",
            "video_workflow": "workflow.api.json",
            "video_map": {
                "prompt": {"node": "1", "field": "prompt"},
                "audio_input": {"node": "300", "field": "audio"},
                "audio_driver_input": {"node": "301", "field": "audio"},
                "image_input_slots": [{"node": "137", "field": "image", "match": "a.png"}],
                "video_output": {"node": "92"},
            },
            "scenes": {"from": "list", "list": []},
        }
        import jsonschema
        schema = json.loads((REPO / "schemas/build-config.schema.json").read_text(encoding="utf-8"))
        resolver = jsonschema.RefResolver(base_uri=(REPO / "schemas").as_uri() + "/", referrer=schema)
        jsonschema.validate(cfg, schema, resolver=resolver)


class DirectorExceptionTests(unittest.TestCase):
    def _intent(self):
        return {
            "schema": "director-intent/v1", "task_type": "dance",
            "creative_goal": "全片真人写实独舞", "style_brief": "电影写实",
            "scoped_exceptions": [{
                "scope": ["SEG05", "SEG06"], "override": "允许回忆人物直接出场",
                "authority": "director_approved", "source": "episode-master.md#section-28",
            }],
        }

    def test_scoped_exceptions_validate_and_reach_art_packet(self):
        intent = di.validate_embedded_intent(self._intent())
        self.assertEqual(intent["scoped_exceptions"][0]["scope"], ["SEG05", "SEG06"])
        bad = self._intent()
        bad["scoped_exceptions"][0]["source"] = "  "
        with self.assertRaises(di.DirectorIntentError):
            di.validate_embedded_intent(bad)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "prompts").mkdir()
            (root / "prompts/job01.md").write_text("## H3 BODY\n[Shot 1] hold", encoding="utf-8")
            basis = {"prompt_sha256": "a", "basis_sha256": "b",
                     "review_targets": rc.targets(root, "drama"),
                     "drama_review": {"shots": []},
                     "director_intent": {"intent": intent}}
            packet = rc.art_request(root, basis, "drama")
            self.assertEqual(packet["brief"]["scoped_exceptions"],
                             intent["scoped_exceptions"])
            self.assertIn("局部例外", packet["instruction"])


class DiagnosisTests(unittest.TestCase):
    def test_repeated_failure_groups_into_one_root_and_marks_dependent(self):
        catalog = {"implementations": [
            {"id": "impl.a", "capability_id": "cap.a"},
            {"id": "impl.b", "capability_id": "cap.b", "requires_capabilities": ["cap.a"]},
        ]}
        rows = [
            {"request_id": "r1", "capability_id": "cap.a", "necessity": "hard",
             "outcome": "blocked", "missing": ["shared_fact"], "notes": ["root note"], "selected": None},
            {"request_id": "r2", "capability_id": "cap.a", "necessity": "hard",
             "outcome": "unknown", "missing": ["shared_fact"], "notes": [], "selected": None},
            {"request_id": "r3", "capability_id": "cap.b", "necessity": "hard",
             "outcome": "satisfied", "missing": [],
             "selected": {"implementation_id": "impl.b"}},
        ]
        scopes = {"r1": ["J1"], "r2": ["J1"], "r3": ["J1"]}
        diag = cd._diagnose_resolution(rows, catalog, scopes)
        self.assertEqual(len(diag), 1)
        self.assertEqual(diag[0]["code"], "shared_fact")
        self.assertEqual(set(diag[0]["affected_request_ids"]), {"r1", "r2", "r3"})
        self.assertEqual(rows[0]["diagnosis_state"], "ROOT_BLOCKED")
        self.assertEqual(rows[2]["diagnosis_state"], "DEPENDENCY_BLOCKED")

    def test_asset_id_case_mismatch_returns_exact_registry_id(self):
        req = {"inputs": {"ref": {"asset_id": "SEG05_char.jpg", "required": True}}}
        index = {"seg05_char.jpg": {"asset_id": "seg05_char.jpg", "path": "assets/x.jpg"}}
        problems, notes, _ = ce._check_input_assets(req, None, index, True)
        self.assertIn("asset_ref_case_mismatch:SEG05_char.jpg->seg05_char.jpg", problems)
        self.assertIn("seg05_char.jpg", " ".join(notes))


if __name__ == "__main__":
    unittest.main()