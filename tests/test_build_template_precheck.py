"""Template-level regression tests for build.py precheck integration.

These tests execute the real templates/build.py entry points; py_compile alone
cannot catch NameError on the main/variant call paths.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import audio_binding as ab


def _load_build_template():
    path = REPO / "templates/build.py"
    spec = importlib.util.spec_from_file_location("h3_build_template_test_mod", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BUILD = _load_build_template()


def _graph(mux_audio="300", ref_audio="301", extra_node=None):
    graph = {
        "92": {"class_type": "SaveVideo", "inputs": {"images": ["11", 0]}},
        "11": {"class_type": "CreateVideo", "inputs": {"images": ["10", 0], "audio": [mux_audio, 0]}},
        "10": {"class_type": "KSampler", "inputs": {
            "model": ["20", 0], "positive": ["30", 0], "latent_image": ["40", 0]}},
        "20": {"class_type": "UNETLoader", "inputs": {"unet_name": "model.safetensors"}},
        "30": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {
            "prompt": ["50", 0], "ref_audios.ref_audio_0": [ref_audio, 0]}},
        "40": {"class_type": "EmptyLatentImage", "inputs": {}},
        "50": {"class_type": "PrimitiveString", "inputs": {"value": "p"}},
        "300": {"class_type": "LoadAudio", "inputs": {"audio": "mix.wav"}},
        "301": {"class_type": "LoadAudio", "inputs": {"audio": "drive.wav"}},
    }
    if extra_node:
        graph.update(extra_node)
    return graph


def _project(scene_extra=None, top_extra=None):
    scene = {"id": "SEG01", "seconds": 5, "prompt": "test prompt", "ref_files": []}
    scene.update(scene_extra or {})
    project = {
        "engine": "comfyui", "assets": [], "scenes": [scene],
        "video_workflow": "workflow.api.json",
        "video_map": {
            "prompt": {"node": "30", "field": "prompt"},
            "video_output": {"node": "92"},
        },
        "capabilities": {"audio_input": "supported"},
    }
    project["video_map"].update(top_extra or {})
    return project


def _root_with_files(tmp, audio=True):
    root = Path(tmp)
    (root / "audio").mkdir(exist_ok=True)
    if audio:
        (root / "audio/mix.wav").write_bytes(b"mix")
        (root / "audio/drive.wav").write_bytes(b"drive")
    return root


DUAL_MAP = {
    "audio_input": {"node": "300", "field": "audio"},
    "audio_driver_input": {"node": "301", "field": "audio"},
}
CFG = {"skillpack_root": str(REPO)}


class BuildPrecheckIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = _root_with_files(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_t01_main_precheck_call_has_no_nameerror(self):
        project = _project()
        errs = BUILD.precheck(project, {"workflow.api.json": _graph()}, self.root, "project", cfg=CFG)
        self.assertIsInstance(errs, list)

    def test_t02_variant_precheck_call_has_no_nameerror(self):
        project = _project()
        cfg = {**CFG, "variants": [{"name": "v1", "only": ["SEG01"]}]}
        variants = BUILD.build_variants(cfg, project, {"workflow.api.json": _graph()}, self.root)
        self.assertEqual(len(variants), 1)

    def test_t03_plain_no_audio_project_passes(self):
        project = _project()
        self.assertEqual(BUILD.precheck(project, {"workflow.api.json": _graph()}, self.root, "project", cfg=CFG), [])

    def test_t04_single_track_comfyui_passes(self):
        project = _project({"audio_file": "audio/mix.wav"},
                           top_extra={"audio_input": {"node": "300", "field": "audio"}})
        errs = BUILD.precheck(project, {"workflow.api.json": _graph(mux_audio="300", ref_audio="300")},
                              self.root, "project", cfg=CFG)
        self.assertEqual(errs, [])

    def test_t05_correct_dual_track_comfyui_passes(self):
        project = _project({"audio_file": "audio/mix.wav", "audio_driver_file": "audio/drive.wav"},
                           top_extra=DUAL_MAP)
        errs = BUILD.precheck(project, {"workflow.api.json": _graph()}, self.root, "project", cfg=CFG)
        self.assertEqual(errs, [])

    def test_t06_wrong_delivery_wiring_precisely_blocked(self):
        project = _project({"audio_file": "audio/mix.wav", "audio_driver_file": "audio/drive.wav"},
                           top_extra=DUAL_MAP)
        graph = _graph(mux_audio="301", ref_audio="301")
        errs = BUILD.precheck(project, {"workflow.api.json": graph}, self.root, "project", cfg=CFG)
        self.assertTrue(any("E_AUDIO_DELIVERY_BINDING" in e for e in errs), errs)
        self.assertFalse(any("E_AUDIO_REFERENCE_BINDING" in e for e in errs), errs)

    def test_t07_scene_partial_override_keeps_top_level_mapping(self):
        project = _project({"audio_file": "audio/mix.wav", "audio_driver_file": "audio/drive.wav",
                            "video_map": {"audio_driver_input": {"node": "301", "field": "audio"}}},
                           top_extra={**DUAL_MAP, "audio_driver_input": {"node": "300", "field": "audio"}})
        # Scene override changes only the driver slot; prompt/video_output/audio_input survive top merge.
        errs = BUILD.precheck(project, {"workflow.api.json": _graph()}, self.root, "project", cfg=CFG)
        self.assertEqual(errs, [])

    def test_t08_job_patch_changes_audio_binding_consistently(self):
        # Compiled job parameters switch CreateVideo.audio back to driver node 301;
        # precheck must inspect the effective graph, not the raw template only.
        graph = _graph(mux_audio="300", ref_audio="301")
        patch = {"p_audio": {"value": ["301", 0],
                             "mapping": {"node": "11", "field": "audio"}}}
        base_errs = BUILD.precheck(_project(), {"workflow.api.json": graph}, self.root, "project", cfg=CFG)
        self.assertEqual(base_errs, [])
        # Base graph itself is valid; applying the Job patch makes delivery wiring wrong.
        # Build a wrapper graph whose mux is patched by effective_job later in real build.
        proj = _project({"audio_file": "audio/mix.wav", "audio_driver_file": "audio/drive.wav",
                         "parameters": patch}, top_extra=DUAL_MAP)
        errs = BUILD.precheck(proj, {"workflow.api.json": graph}, self.root, "project", cfg=CFG)
        self.assertTrue(any("E_AUDIO_DELIVERY_BINDING" in e for e in errs), errs)
        # Unified resolver on the same effective graph agrees.
        eff = ab.resolve_audio_context(proj["scenes"][0], {**DUAL_MAP, "video_output": {"node": "92"}},
                                       {"11": {**graph["11"], "inputs": {**graph["11"]["inputs"], "audio": ["301", 0]}},
                                        **{k: v for k, v in graph.items() if k != "11"}}, "comfyui")
        self.assertIs(eff.delivery_fact["available"], False)

    def test_t09_crosstalk_diagnostic(self):
        # Audio mix node feeds both H3 reference and final mux; both tracks reach both sinks.
        graph = _graph(mux_audio="mixnode", ref_audio="mixnode")
        graph["mixnode"] = {"class_type": "AudioConcat", "inputs": {
            "audio1": ["300", 0], "audio2": ["301", 0]}}
        ctx = ab.resolve_audio_context({"audio_file": "a", "audio_driver_file": "b"},
                                       {**DUAL_MAP, "video_output": {"node": "92"}}, graph, "comfyui")
        self.assertIs(ctx.available(), False)
        diags = ctx.diagnostics("compiled_validation", "SEG01")
        self.assertEqual(diags[0]["code"], "E_AUDIO_TRACK_CROSSTALK")
        self.assertEqual(diags[0]["root_cause"], "audio_track_crosstalk")

    def test_t10_tela_dual_track_explicitly_rejected(self):
        graph = {"1": {"class_type": "TelaVideo", "inputs": {
            "ref_audio_0": ["300", 0], "audio": "generate"}},
            "300": {"class_type": "LoadAudio", "inputs": {"audio": "mix.wav"}}}
        ctx = ab.resolve_audio_context({"audio_file": "a", "audio_driver_file": "b"},
                                       {"audio_input": {"node": "300", "field": "audio"},
                                        "audio_driver_input": {"node": "301", "field": "audio"}},
                                       graph, "tela")
        self.assertIs(ctx.available(), False)
        diags = ctx.diagnostics("build_config", "SEG01")
        self.assertEqual(diags[0]["code"], "E_AUDIO_DUAL_TRACK_UNSUPPORTED")
        self.assertIs(ctx.reference_fact["available"], False)

    def test_t11_copied_new_project_template_imports(self):
        dst = Path(self.tmp.name) / "task"
        dst.mkdir()
        shutil.copy2(REPO / "templates/build.py", dst / "build.py")
        proc = subprocess.run([sys.executable, str(dst / "build.py"), "--help"],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr[-500:])

    def test_t12_legacy_config_uses_env_skillpack_root_without_nameerror(self):
        old_env = os.environ.get("H3_SKILLPACK_ROOT")
        os.environ["H3_SKILLPACK_ROOT"] = str(REPO)
        try:
            # cfg exists but has no skillpack_root; find_skillpack_root falls back to env.
            errs = BUILD.precheck(_project(), {"workflow.api.json": _graph()}, self.root, "project", cfg={})
            self.assertEqual(errs, [])
        finally:
            if old_env is None:
                os.environ.pop("H3_SKILLPACK_ROOT", None)
            else:
                os.environ["H3_SKILLPACK_ROOT"] = old_env

    def test_t13_empty_wired_vhs_slot_blocked_without_video_source(self):
        graph = _graph(extra_node={"211": {"class_type": "VHS_LoadVideo", "inputs": {"video": ""}}})
        graph["30"]["inputs"]["ref_videos.ref_video_0"] = ["211", 0]
        project = _project(top_extra={"video_input": {"node": "211", "field": "video"}})
        errs = BUILD.precheck(project, {"workflow.api.json": graph}, self.root, "project", cfg=CFG)
        self.assertTrue(any("E_EMPTY_VIDEO_SLOT" in e for e in errs), errs)

    def test_t14_wired_vhs_slot_allowed_with_declared_video_source(self):
        graph = _graph(extra_node={"211": {"class_type": "VHS_LoadVideo", "inputs": {"video": ""}}})
        graph["30"]["inputs"]["ref_videos.ref_video_0"] = ["211", 0]
        (self.root / "guide.mp4").write_bytes(b"guide")
        project = _project(top_extra={"video_input": {"node": "211", "field": "video"}})
        project["source_video"] = "guide.mp4"
        errs = BUILD.precheck(project, {"workflow.api.json": graph}, self.root, "project", cfg=CFG)
        self.assertFalse(any("E_EMPTY_VIDEO_SLOT" in e for e in errs), errs)

    def test_t15_wired_vhs_slot_blocked_when_video_input_not_mapped(self):
        graph = _graph(extra_node={"211": {"class_type": "VHS_LoadVideo", "inputs": {"video": ""}}})
        graph["30"]["inputs"]["ref_videos.ref_video_0"] = ["211", 0]
        project = _project()
        project["source_video"] = "guide.mp4"
        errs = BUILD.precheck(project, {"workflow.api.json": graph}, self.root, "project", cfg=CFG)
        self.assertTrue(any("E_EMPTY_VIDEO_SLOT" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main()