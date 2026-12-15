import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import storyboard_preview as sp

BODY = """subject_definitions:
<Subject 1>: the woman in <Picture 1>.
summary:
[Shot 1] is the start.
retention_analysis:
<Picture 1> controls identity.
detailed_description:
[Shot 1]
ENTRY: seated at hip-height camera. Then rises.
[Shot 2] At 00:04.000
She stands by the window.
overall_soundscape:
[Shot 3] ambient music.
non_diegetic_music:
None."""


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "a.png").write_bytes(b"first")
        (self.root / "b.png").write_bytes(b"second")
        self.scene = {"id": "S01", "prompt": BODY, "ref_assets": ["a"], "ref_files": ["b.png"]}
        self.project = {"mode": "dance", "scenes": [self.scene], "assets": [{"id": "a", "file": "a.png"}],
                        "output": {"aspect_ratio": "9:16"}}

    def test_only_visual_shot_markers_count(self):
        fields, shots = sp.shot_blocks(BODY)
        self.assertEqual(list(shots), [1, 2])
        self.assertNotIn("window", shots[1]["source"])
        self.assertNotIn("ambient", shots[2]["source"])
        self.assertEqual(shots[2]["start"], "At 00:04.000")

    def test_runner_order_and_raw_export(self):
        out = self.root / "prep"
        sp.prepare(self.root, self.project, out, ["S01"], "all")
        p = sp.read_json(out / "S01-shot01.json")
        self.assertEqual([r["file"] for r in p["references"]], ["a.png", "b.png"])
        self.assertEqual(p["purpose"], "preview_only")
        self.assertNotIn("She stands by the window", (out / "S01-shot01.raw.txt").read_text())
        self.assertEqual(len(list(out.glob("*.json"))), 2)

    def test_reference_resolution_override_and_pending(self):
        p = self.root / "rr.json"
        self.project["reference_resolution"] = {"file": "rr.json"}
        p.write_text(json.dumps({"segments": {"S01": {"references": []}}}))
        self.assertEqual([r["file"] for r in sp.ref_paths(self.root, self.project, self.scene)], ["b.png"])
        p.write_text(json.dumps({"segments": {"S01": {"references": [{"status": "pending"}]}}}))
        with self.assertRaisesRegex(ValueError, "pending"):
            sp.ref_paths(self.root, self.project, self.scene)

    def test_render_uses_new_canvas_and_unique_reference_names(self):
        prep = self.root / "prep"
        out = self.root / "out"
        sp.prepare(self.root, self.project, prep, ["S01"], "1")
        prompt = self.root / "prompt.txt"
        prompt.write_text("A static portrait using <Picture 1> and <image2>.\nLow viewpoint.")
        def fake(args, check):
            self.assertIn("--canvas-empty", args)
            self.assertEqual(Path(args[args.index("--prompt-file") + 1]).read_text(), "A static portrait using <image1> and <image2>. Low viewpoint.")
            Path(args[args.index("--workflow-out") + 1]).write_text("{}")
            self.assertEqual(args[args.index("--aspect-ratio") + 1], sp.RATIOS["9:16"])
            refs = [Path(args[i+1]) for i, a in enumerate(args) if a == "--image"]
            self.assertEqual([p.read_bytes() for p in refs], [b"first", b"second"])
            self.assertNotEqual(refs[0].name, refs[1].name)
            (out / "mock.png").write_bytes(b"image")
        with patch.object(sp.subprocess, "run", side_effect=fake):
            sp.render(self.root, self.project, prep / "S01-shot01.json", prompt, out, "http://localhost:8188", 336)
        self.assertEqual(sp.read_json(out / "preview-run.json")["purpose"], "preview_only")
        self.assertEqual((self.root / "a.png").read_bytes(), b"first")

    def test_stale_reference_blocks_before_network(self):
        prep = self.root / "prep"
        sp.prepare(self.root, self.project, prep, None, "1")
        (self.root / "a.png").write_bytes(b"changed")
        with patch.object(sp.subprocess, "run") as run, self.assertRaisesRegex(ValueError, "source changed"):
            sp.render(self.root, self.project, prep / "S01-shot01.json", self.root / "none", self.root / "out", "http://localhost:8188", 336)
        run.assert_not_called()

    def test_existing_native_frame_not_regenerated(self):
        self.scene["first_frame"] = "a.png"
        prep = self.root / "prep"
        sp.prepare(self.root, self.project, prep, None, "1")
        with patch.object(sp.subprocess, "run") as run, self.assertRaisesRegex(ValueError, "Native first/last"):
            sp.render(self.root, self.project, prep / "S01-shot01.json", self.root / "none", self.root / "out", "http://localhost:8188", 336)
        run.assert_not_called()

    def test_no_shot_field_not_guessed(self):
        with self.assertRaises(ValueError):
            sp.shot_blocks("raw unsupported prompt")

    def test_internal_moment_only_in_packet(self):
        row = sp.packet(self.root, self.project, self.scene, 1, "hero")
        self.assertEqual(row["moment"], "hero")
        self.assertEqual(sp.compile_image_prompt("A seated woman in <Picture 1>.", 2), "A seated woman in <image1>.")

    def test_h3_structure_requires_rewrite(self):
        for text in ("ENTRY: seated", "[Shot 1] seated", "<Subject 1> smiles", "<Audio 1>", "<d>hello</d>", "<Video 1>"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                sp.compile_image_prompt(text, 2)

    def test_unbound_image_not_substituted(self):
        with self.assertRaisesRegex(ValueError, "Unbound"):
            sp.compile_image_prompt("Copy <Picture 3>.", 2)

    def test_prepare_no_overwrite(self):
        out = self.root / "prep"
        sp.prepare(self.root, self.project, out, None, "1")
        with self.assertRaises(FileExistsError):
            sp.prepare(self.root, self.project, out, None, "1")


if __name__ == "__main__":
    unittest.main()
