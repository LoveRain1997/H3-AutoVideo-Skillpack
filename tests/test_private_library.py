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

    def test_repo_rejected(self):
        with patch.dict(os.environ, {"H3_PRIVATE_ROOT": str(self.repo / "private")}):
            with self.assertRaises(ValueError):
                pl.initialize(self.home, self.repo)


if __name__ == "__main__":
    unittest.main()
