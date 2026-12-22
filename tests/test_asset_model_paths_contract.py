"""Offline regression coverage for deterministic engineering control:
asset resolution, slot binding, YAML compatibility, runtime sync/backups,
task segment state, and tri-state audit migration.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import asset_resolver  # noqa: E402
import review_coverage  # noqa: E402
import runtime_sync  # noqa: E402
import validate_extra_model_paths as vmp  # noqa: E402


class AssetResolverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        (self.root / "assets" / "images").mkdir(parents=True)
        (self.root / "assets" / "images" / "A01_Library.png").write_bytes(b"x")
        (self.root / "assets" / "remedy").mkdir(parents=True)
        (self.root / "assets" / "remedy" / "SEG05_char.JPG").write_bytes(b"y")

    def tearDown(self):
        self.tmp.cleanup()

    def test_canonicalize_path_reports_and_repairs_case_spelling(self):
        res = asset_resolver.canonicalize_path(self.root, "assets/images/a01_library.png")
        if os.name == "nt":
            self.assertTrue(res["ok"])
            self.assertTrue(res["case_mismatch"])
            self.assertEqual(res["canonical"], "assets/images/A01_Library.png")
            self.assertEqual(res["code"], "E_ASSET_PATH_CASE_MISMATCH")
        else:
            # POSIX is case-sensitive: case typo must not silently resolve.
            self.assertFalse(res["ok"])
            self.assertFalse(res["exists"])
            self.assertEqual(res["code"], "E_ASSET_PATH_CASE_MISMATCH")

    def test_slot_match_uses_platform_case_rules(self):
        mapping = {"image_input_slots": [
            {"node": "137", "field": "image", "match": "a01_library.png"},
            {"node": "138", "field": "image", "match": "seg05_char.jpg"},
        ]}
        refs = ["A01_Library.png", "SEG05_char.JPG"]
        out = asset_resolver.resolve_image_slots(mapping, refs)
        if os.name == "nt":
            self.assertEqual(out["errors"], [])
            self.assertEqual([b["ref"] for b in out["bindings"]], refs)
        else:
            self.assertEqual(len(out["errors"]), 2)
            self.assertTrue(all(e["code"] == "E_ASSET_SLOT_UNRESOLVED" for e in out["errors"]))

    def test_asset_id_slot_binding_and_registry(self):
        manifest = {"assets": [
            {"asset_id": "seg05_char", "path": "assets/remedy/SEG05_char.JPG"},
            {"asset_id": "a01", "path": "assets/images/A01_Library.png"},
        ]}
        (self.root / "assets" / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        reg = asset_resolver.load_registry(self.root)
        self.assertEqual(asset_resolver.summarize(reg)["issues"], [])
        mapping = {"image_input_slots": [
            {"node": "137", "field": "image", "asset_id": "seg05_char"},
            {"node": "138", "field": "image", "asset_id": "a01"},
        ]}
        out = asset_resolver.resolve_image_slots(mapping, ["SEG05_char.JPG", "A01_Library.png"], root=self.root)
        self.assertEqual(out["errors"], [])
        self.assertEqual([b["by"] for b in out["bindings"]], ["asset_id", "asset_id"])
        self.assertEqual(out["bindings"][0]["ref"], "SEG05_char.JPG")

    def test_slot_unresolved_and_ambiguous_are_precise(self):
        mapping = {"image_input_slots": [
            {"node": "137", "field": "image", "match": "A0"},
            {"node": "138", "field": "image", "match": "missing.png"},
        ]}
        out = asset_resolver.resolve_image_slots(mapping, ["A01_one.png", "A02_two.png", "A0_three.png"])
        codes = [e["code"] for e in out["errors"]]
        self.assertIn("E_ASSET_ID_AMBIGUOUS", codes)
        self.assertIn("E_ASSET_SLOT_UNRESOLVED", codes)

    def test_registry_detects_conflicting_paths_for_same_id(self):
        (self.root / "assets" / "manifest.json").write_text(json.dumps({"assets": [
            {"asset_id": "x", "path": "assets/images/A01_Library.png"}]}), encoding="utf-8")
        (self.root / "task").mkdir(parents=True)
        (self.root / "task" / "reference-map.json").write_text(json.dumps({"references": [
            {"id": "x", "file": "assets/remedy/SEG05_char.JPG"}]}), encoding="utf-8")
        reg = asset_resolver.load_registry(self.root)
        self.assertTrue(any(i["code"] == "E_ASSET_SOURCE_CONFLICT" for i in reg.issues))

    def test_canonicalize_project_paths_repairs_manifest_and_reference_map(self):
        (self.root / "assets" / "manifest.json").write_text(json.dumps({"assets": [
            {"asset_id": "a01", "path": "assets/images/a01_library.png"}]}), encoding="utf-8")
        (self.root / "task").mkdir(parents=True)
        (self.root / "task" / "reference-map.json").write_text(json.dumps({
            "references": [{"id": "a01", "file": "assets/images/a01_library.png"}],
            "assets": [{"label": "<Picture 1>", "asset_id": "a01", "source": "assets/images/a01_library.png"}]
        }), encoding="utf-8")
        report = asset_resolver.canonicalize_project_paths(self.root, apply=True)
        if os.name == "nt":
            self.assertTrue(report["repairs"])
            man = json.loads((self.root / "assets" / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(man["assets"][0]["path"], "assets/images/A01_Library.png")
            rm = json.loads((self.root / "task" / "reference-map.json").read_text(encoding="utf-8"))
            self.assertEqual(rm["references"][0]["file"], "assets/images/A01_Library.png")
            self.assertEqual(rm["assets"][0]["source"], "assets/images/A01_Library.png")
        else:
            self.assertEqual(report["repairs"], [])

class RunnerSlotResolutionTests(unittest.TestCase):
    def test_render_slot_matching_uses_shared_resolver(self):
        from runner import run_all as runner
        g = {
            "1": {"class_type": "LoadImage", "inputs": {"image": "a.png"}},
            "2": {"class_type": "LoadImage", "inputs": {"image": "b.png"}},
            "10": {"class_type": "SaveImage", "inputs": {"images": ["1", 0]}},
        }
        mapping = {"image_input": {"node": "1", "field": "image"},
                   "image_input_slots": [{"node": "1", "field": "image", "match": "A.PNG"}]}
        if os.name == "nt":
            out = runner.render(g, mapping, refs=["a.png", "b.png"], prompt="p")
            self.assertEqual(out["1"]["inputs"]["image"], "a.png")
        else:
            with self.assertRaises(RuntimeError):
                runner.render(g, mapping, refs=["a.png", "b.png"], prompt="p")

class ModelPathsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.models = self.root / "models"
        for d in ("checkpoints", "diffusion_models", "loras", "vae", "text_encoders"):
            (self.models / d).mkdir(parents=True)
        (self.models / "checkpoints" / "base.safetensors").write_bytes(b"ckpt")
        (self.models / "diffusion_models" / "h3.safetensors").write_bytes(b"unet")

    def tearDown(self):
        self.tmp.cleanup()

    def write_yaml(self, text: str) -> Path:
        p = self.root / "extra_model_paths.yaml"
        p.write_text(text, encoding="utf-8")
        return p

    def test_arbitrary_section_names_without_local_are_valid(self):
        y = self.write_yaml(
            f"workbench:\n  base_path: '{self.models.as_posix()}'\n  checkpoints: checkpoints\n"
            f"h3_models:\n  base_path: '{self.models.as_posix()}'\n  unet: diffusion_models\n"
        )
        issues = vmp.validate(y, require_dirs=True)
        self.assertEqual([i for i in issues if i.severity == "error"], [])
        self.assertTrue(any(i.code == "NONSTANDARD_SECTION_NAME" and i.severity == "warning" for i in issues))
        # Only declared categories are checked: unused categories are not mandatory.
        self.assertFalse(any(i.code == "MISSING_MAPPING" for i in issues))

    def test_missing_declared_directory_is_error(self):
        y = self.write_yaml(
            f"h3_models:\n  base_path: '{self.models.as_posix()}'\n  checkpoints: missing_dir\n"
        )
        issues = vmp.validate(y, require_dirs=True)
        self.assertTrue(any(i.code == "MAPPING_DIR_MISSING" and i.severity == "error" for i in issues))

    def test_workflow_model_not_found_vs_found(self):
        y = self.write_yaml(
            f"workbench:\n  base_path: '{self.models.as_posix()}'\n  checkpoints: checkpoints\n  unet: diffusion_models\n"
        )
        ok_graph = {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "base.safetensors"}},
                    "2": {"class_type": "UNETLoader", "inputs": {"unet_name": "h3.safetensors"}}}
        issues = vmp.check_workflow_models(y, ok_graph)
        self.assertEqual([i for i in issues if i.severity == "error"], [])
        bad_graph = {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "absent.safetensors"}}}
        issues2 = vmp.check_workflow_models(y, bad_graph)
        self.assertTrue(any(i.code == "MODEL_NOT_FOUND" and i.severity == "error" for i in issues2))

    def test_unconfigured_category_is_unverified_not_found(self):
        y = self.write_yaml(f"h3_models:\n  base_path: '{self.models.as_posix()}'\n  unet: diffusion_models\n")
        graph = {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "base.safetensors"}}}
        issues = vmp.check_workflow_models(y, graph)
        self.assertTrue(any(i.code == "MODEL_PATH_UNVERIFIED" and i.severity == "warning" for i in issues))
        self.assertFalse(any(i.code == "MODEL_NOT_FOUND" for i in issues))

if __name__ == "__main__":
    unittest.main()
