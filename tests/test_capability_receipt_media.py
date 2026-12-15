import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import capability_decision as cd


class StaticReceiptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.policy = patch.object(cd, "_policy_hash", return_value="test-policy")
        self.policy.start()
        self.addCleanup(self.policy.stop)
        for name in (cd.REQUEST, cd.RESOLUTION, cd.DISCOVERY, cd.DECISIONS, "task/build-config.json", "execution-policy.json"):
            self.write(name, b"{}")
        for local, source in cd.EXECUTION_COPIES.items():
            self.write(local, (cd.REPO / source).read_bytes())
        self.write("workflow.json", b"{}")
        self.write("image-workflow.json", b"{}")
        self.write("hero.png", b"hero-original")
        self.write("music-source.wav", b"music-original")
        self.write("assets/generated.png", b"generated-old")
        self.write("segments/S01.mp4", b"old-segment")
        self.project = {"video_workflow": "workflow.json", "image_workflow": "image-workflow.json",
                        "assets": [{"id": "hero", "file": "assets/generated.png", "refs": ["hero.png"]}],
                        "scenes": [{"id": "S01", "file": "segments/S01.mp4", "ref_files": ["hero.png", "assets/generated.png"], "audio_file": "segments/audio.wav"},
                                   {"id": "S02", "file": "segments/S02.mp4", "video_ref": "./segments/S01.mp4"}]}

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def build(self):
        writes = {self.root / "project.json": json.dumps(self.project)}
        source = self.root / "music-source.wav"
        dest = self.root / "segments/audio.wav"
        receipt = cd.make_receipt(self.root, writes, {"workflow.json": {}, "image-workflow.json": {}}, [(source, dest)])
        for path, data in writes.items():
            path.write_text(data, encoding="utf-8")
        dest.write_bytes(source.read_bytes())
        self.write(cd.RECEIPT, json.dumps(receipt).encode("utf-8"))
        self.assertEqual(cd.verify_receipt(self.root), [])
        return receipt

    def test_replaced_same_name_image_blocks(self):
        self.build()
        self.write("hero.png", b"hero-different")
        self.assertTrue(cd.verify_receipt(self.root))

    def test_planned_copy_is_bound_and_replacement_blocks(self):
        receipt = self.build()
        self.assertEqual(receipt["files"]["segments/audio.wav"], cd.file_hash(self.root / "music-source.wav"))
        self.write("segments/audio.wav", b"music-different")
        self.assertTrue(cd.verify_receipt(self.root))

    def test_generated_outputs_can_change(self):
        receipt = self.build()
        self.assertNotIn("assets/generated.png", receipt["files"])
        self.assertNotIn("segments/S01.mp4", receipt["files"])
        self.write("assets/generated.png", b"generated-new")
        self.write("segments/S01.mp4", b"new-segment")
        self.assertEqual(cd.verify_receipt(self.root), [])

    def test_local_runner_replacement_blocks(self):
        self.build()
        self.write("run_all.py", b"# old runner")
        self.assertTrue(any("EXECUTION_COPY_STALE" in e for e in cd.verify_receipt(self.root)))

    def test_stale_builder_blocks_receipt_creation(self):
        self.write("task/build.py", b"# stale build")
        with self.assertRaisesRegex(ValueError, "EXECUTION_COPY_STALE"):
            self.build()

    def test_receipt_must_include_local_runner(self):
        receipt = self.build()
        del receipt["files"]["run_all.py"]
        self.write(cd.RECEIPT, json.dumps(receipt).encode("utf-8"))
        self.assertTrue(cd.verify_receipt(self.root))

    def test_missing_local_script_blocks_receipt_creation(self):
        (self.root / "run_all.py").unlink()
        with self.assertRaisesRegex(ValueError, "EXECUTION_COPY_MISSING"):
            self.build()

    def test_receipt_must_include_actual_workflow(self):
        receipt = self.build()
        del receipt["files"]["workflow.json"]
        self.write(cd.RECEIPT, json.dumps(receipt).encode("utf-8"))
        self.assertTrue(cd.verify_receipt(self.root))

    def test_receipt_must_include_static_media(self):
        receipt = self.build()
        del receipt["files"]["hero.png"]
        self.write(cd.RECEIPT, json.dumps(receipt).encode("utf-8"))
        self.assertTrue(cd.verify_receipt(self.root))


if __name__ == "__main__":
    unittest.main()
