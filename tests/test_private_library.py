import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import private_library as pl


class PrivateLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Match the real library resolver: Windows TEMP can use 8.3 aliases.
        self.base = Path(self.tmp.name).resolve()
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.home = self.base / "user"
        self.home.mkdir()
        self.loras = self.base / "ComfyUI" / "models" / "loras"
        self.loras.mkdir(parents=True)
        (self.home / "engine-paths.json").write_text(json.dumps({"comfyui_root": str(self.loras.parent.parent)}))
        env = patch.dict(os.environ, {"H3_PRIVATE_ROOT": ""})
        env.start()
        self.addCleanup(env.stop)

    def test_default_and_idempotence_preserve_metadata(self):
        meta = self.loras / "a.metadata.json"
        meta.write_text('{"usage_tips":"{}"}')
        result = pl.initialize(self.home, self.repo)
        self.assertEqual(Path(result["root"]), self.loras / ".h3-private")
        self.assertTrue(result["created"])
        self.assertFalse(pl.initialize(self.home, self.repo)["created"])
        self.assertEqual(meta.read_text(), '{"usage_tips":"{}"}')

    def test_old_manifest_preserved(self):
        legacy = self.base / "old"
        legacy.mkdir()
        manifest = legacy / "manifest.json"
        old = '{"version":1,"routes":{"dance":{"enabled":false}}}'
        manifest.write_text(old)
        with patch.dict(os.environ, {"H3_PRIVATE_ROOT": str(legacy)}):
            self.assertEqual(Path(pl.initialize(self.home, self.repo)["root"]), legacy)
        self.assertEqual(manifest.read_text(), old)

    def test_no_cf_fallback_stays_put(self):
        with patch.object(pl, "find_loras_dir", return_value=None):
            self.assertEqual(Path(pl.initialize(self.home, self.repo)["root"]), self.home / "private")
        self.assertEqual(Path(pl.initialize(self.home, self.repo)["root"]), self.home / "private")

    def test_consent_and_route_and_deduplication(self):
        args = dict(route="dance", category="lora", title="Example", evidence="user_reported", body="A reusable observation")
        with self.assertRaises(ValueError):
            pl.save(self.home, self.repo, **args, confirmed=False)
        self.assertTrue(pl.save(self.home, self.repo, **args, confirmed=True)["saved"])
        self.assertTrue(pl.save(self.home, self.repo, **args, confirmed=True)["duplicate"])
        with self.assertRaises(ValueError):
            pl.search(self.home, self.repo, "dance", [])
        self.assertEqual(len(pl.search(self.home, self.repo, "dance", ["observation"], confirmed=True)), 1)
        self.assertEqual(pl.search(self.home, self.repo, "drama", [], confirmed=True), [])

    def test_engine_preference_is_explicit_and_separate(self):
        self.assertEqual(pl.engine_preference(self.home, self.repo), "auto")
        with self.assertRaises(ValueError):
            pl.set_engine_preference(self.home, self.repo, "tela")
        pl.set_engine_preference(self.home, self.repo, "tela", confirmed=True)
        self.assertEqual(pl.engine_preference(self.home, self.repo), "tela")
        self.assertFalse((self.home / "profile/private-library.json").exists())
        pl.set_engine_preference(self.home, self.repo, "auto", confirmed=True)
        self.assertEqual(pl.engine_preference(self.home, self.repo), "auto")

    def test_private_selection_requires_read_permission(self):
        pl.initialize(self.home, self.repo)
        with patch("lora_metadata.read_lora", side_effect=AssertionError("must not read")):
            result = pl.decision_context(self.home, self.repo, self.base, "comfyui", "dance", ["dance"])
        self.assertEqual(result["state"], "read_not_authorized")

    def test_private_selection_returns_metadata_not_authority(self):
        pl.initialize(self.home, self.repo)
        (self.loras / "dance.safetensors").write_bytes(b"synthetic")
        (self.loras / "dance.metadata.json").write_text(json.dumps({
            "base_model": "H3", "usage_tips": {"strength": 0.6}, "description": "dance"}))
        pl.save(self.home, self.repo, route="dance", category="technical", title="dance",
                body="prior dance run", evidence="user_reported", confirmed=True)
        result = pl.decision_context(self.home, self.repo, self.base, "comfyui", "dance", ["dance"], confirmed=True)
        self.assertEqual(result["experiences"][0]["evidence"], "user_reported")
        row = result["loras"][0]
        self.assertEqual(row["recommendation"]["model_strength"], 0.6)
        self.assertEqual(row["compatibility"], "not_verified")
        self.assertEqual(row["authorization"], "not_granted")

    def test_private_selection_rejects_path_escape(self):
        pl.initialize(self.home, self.repo)
        with self.assertRaises(ValueError):
            pl.decision_context(self.home, self.repo, self.base, "comfyui", "dance", [],
                                confirmed=True, names=["../other.safetensors"])

    def test_repo_rejected(self):
        with patch.dict(os.environ, {"H3_PRIVATE_ROOT": str(self.repo / "private")}):
            with self.assertRaises(ValueError):
                pl.initialize(self.home, self.repo)


class RunObservationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run_id = "tela-test"
        self.run_dir = self.root / "runs" / self.run_id
        self.run_dir.mkdir(parents=True)
        self.product = self.run_dir / "S01.mp4"
        self.product.write_bytes(b"synthetic video bytes")
        self.manifest = self.run_dir / "run.json"
        self.recipe = {"schema": "submitted-recipe/v1", "origin_run_id": self.run_id,
                       "nodes": [{"node": "1", "class_type": "TelaVideo", "inputs": {"steps": 6}}]}
        self.row = {"id": "S01", "fingerprint": "fixture", "skipped": False,
                    "submitted_recipe": self.recipe, "archived_product": "runs/tela-test/S01.mp4",
                    "product_sha256": hashlib.sha256(self.product.read_bytes()).hexdigest()}
        self.run = {"run_id": self.run_id, "engine": "tela", "mode": "drama", "segments": [self.row]}
        self.write_manifest()

    def write_manifest(self):
        self.manifest.write_text(json.dumps(self.run), encoding="utf-8")

    def inspect(self):
        return pl.run_observation(self.root, self.run_id, "S01")

    def test_current_config_cannot_replace_historical_recipe(self):
        (self.root / "parameter-snapshot.json").write_text('{"steps": 99}')
        self.assertEqual(self.inspect()["recipe"]["nodes"][0]["inputs"]["steps"], 6)

    def test_changed_product_rejected(self):
        self.product.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.inspect()

    def test_legacy_recipe_rejected(self):
        self.row.pop("submitted_recipe")
        self.write_manifest()
        with self.assertRaises(ValueError):
            self.inspect()

    def test_cross_run_reuse_rejected(self):
        self.recipe["origin_run_id"] = "tela-other"
        self.write_manifest()
        with self.assertRaises(ValueError):
            self.inspect()

    def test_duplicate_job_rejected(self):
        self.run["segments"].append(self.row)
        self.write_manifest()
        with self.assertRaises(ValueError):
            self.inspect()

    def test_archive_outside_run_rejected(self):
        self.row["archived_product"] = "other.mp4"
        (self.root / "other.mp4").write_bytes(self.product.read_bytes())
        self.write_manifest()
        with self.assertRaises(ValueError):
            self.inspect()

    def test_reused_is_not_independent(self):
        self.row["skipped"] = True
        self.write_manifest()
        self.assertTrue(self.inspect()["reused"])

    def test_save_requires_confirmation_and_fresh_manifest(self):
        digest = self.inspect()["run_manifest_sha256"]
        with patch.object(pl, "save") as save:
            with self.assertRaises(ValueError):
                pl.save_run_observation(self.root, self.root, self.root, self.run_id, "S01", digest)
            self.row["skipped"] = True
            self.write_manifest()
            with self.assertRaises(ValueError):
                pl.save_run_observation(self.root, self.root, self.root, self.run_id, "S01", digest, confirmed=True)
            save.assert_not_called()
            pl.save_run_observation(self.root, self.root, self.root, self.run_id, "S01",
                                    self.inspect()["run_manifest_sha256"], confirmed=True)
            self.assertEqual(save.call_args.kwargs["evidence"], "observed")
            self.assertEqual(json.loads(save.call_args.kwargs["body"])["recipe"], self.recipe)


if __name__ == "__main__":
    unittest.main()
