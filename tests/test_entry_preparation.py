"""Focused product-contract tests, no artistic keyword checks."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import entry_preparation as ep


class EntryPreparationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "task").mkdir()
        (self.root / "project.manifest.json").write_text(json.dumps({"entry_preparation_required": True}))

    def tearDown(self):
        self.tmp.cleanup()

    def plan(self, entry=None):
        seg = {"id": "SEG01", "shots": [{}]}
        if entry is not None:
            seg["entry_preparation"] = entry
        (self.root / "task/storyboard.json").write_text(json.dumps({"segments": [seg]}))

    def test_coverage_and_legacy(self):
        self.plan()
        self.assertTrue(ep.design_errors(self.root, "dance", "design_only"))
        (self.root / "project.manifest.json").write_text("{}")
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))

    def test_reuse_and_inline(self):
        self.plan({"method": "reuse_reference", "source_fit": "compatible",
                   "reason": "user description", "target_state": "opening pose"})
        self.assertFalse(ep.design_errors(self.root, "dance", "build"))
        self.plan({"method": "inline_recomposition", "source_fit": "mismatch",
                   "reason": "viewpoint", "target_state": "high angle"})
        self.assertTrue(ep.binding_errors(self.root, "dance",
                        {"scenes": [{"id": "SEG01", "first_frame": "original.png"}]}))

    def test_derived_gate_and_real_order(self):
        entry = {"method": "derived_keyframe", "source_fit": "mismatch",
                 "reason": "geometry", "target_state": "new camera",
                 "derived": {"original_file": "original.png", "prompt_file": "image.md",
                             "image_file": "entry.png", "image_recipe": "qwen i2i"}}
        self.plan(entry)
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        self.assertTrue(ep.design_errors(self.root, "dance", "build"))
        # Minimal valid file signatures for deterministic tests; no visual claim.
        (self.root / "original.png").write_bytes(bytes.fromhex("89504e470d0a1a0a") + b"original")
        (self.root / "entry.png").write_bytes(bytes.fromhex("89504e470d0a1a0a") + b"derived")
        (self.root / "image.md").write_text("static image prompt")
        entry["derived"]["materialization"] = ep.fingerprint(self.root, entry)
        self.plan(entry)
        good = {"scenes": [{"id": "SEG01", "ref_files": ["entry.png", "original.png"]}]}
        self.assertFalse(ep.binding_errors(self.root, "dance", good))
        good["scenes"][0]["ref_files"].reverse()
        self.assertTrue(ep.binding_errors(self.root, "dance", good))
        (self.root / "image.md").write_text("changed prompt")
        self.assertTrue(ep.design_errors(self.root, "dance", "build"))

    def test_drama_job_not_internal_shot(self):
        p = self.root / "task/drama"
        p.mkdir()
        job = {"job_id": "J01", "shot_refs": ["S01", "S02"], "h3_mode": "Ref2VA",
               "entry_preparation": {"method": "inherit_state", "source_fit": "compatible",
                                     "reason": "continuity", "target_state": "same pose"}}
        (p / "drama-plan.json").write_text(json.dumps({"scenes": [{"jobs": [job]}]}))
        self.assertFalse(ep.design_errors(self.root, "drama", "design_only"))


if __name__ == "__main__":
    unittest.main()
