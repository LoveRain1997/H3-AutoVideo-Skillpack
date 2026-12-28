import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import dance_reference_analysis as dra


class DanceReferenceAnalysisContract(unittest.TestCase):
    def test_annotation_is_scoped_atomic_and_repeatable(self):
        import artifact_compiler as ac
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "task/reference-analysis.json"
            ref = {"reference_id": "v", "source": {"duration_seconds": 7, "sha256": "a"*64},
                   "analysis": {"cut_map": [{"start_time": 0}]}, "gaps": ["motion_events: pending"]}
            dra.save_reference(path, ref)
            before = path.read_bytes()
            op = {"op": "annotate_reference", "reference_id": "v", "analysis": {
                "motion_events": [{"start": 2, "end": 3, "observation": "lift"}]}}
            request = {"operations": [op]}
            self.assertTrue(ac.apply_design(root, "dance", request)["changed"])
            with self.assertRaises(ValueError):
                ac.apply_design(root, "dance", {"operations": [op, {**op, "analysis": {"cut_map": []}}]}, write=True)
            self.assertEqual(path.read_bytes(), before)
            self.assertTrue(ac.apply_design(root, "dance", request, write=True)["applied"])
            self.assertFalse(ac.apply_design(root, "dance", request, write=True)["changed"])
            row = dra.load_reference_container(path)["references"][0]
            self.assertEqual(row["source"], ref["source"])
            self.assertEqual(row["analysis"]["cut_map"], ref["analysis"]["cut_map"])
            self.assertEqual(row["gaps"], [])

    def test_parse_scene_metadata_and_min_gap(self):
        raw = (
            "frame:0    pts:23040   pts_time:1.5\n"
            "lavfi.scene_score=0.317210\n"
            "frame:1    pts:23100   pts_time:1.55\n"
            "lavfi.scene_score=0.410000\n"
            "frame:2    pts:76288   pts_time:4.966667\n"
            "lavfi.scene_score=0.310548\n"
        )
        parsed = dra.parse_scene_metadata(raw)
        self.assertEqual([row["time"] for row in parsed], [1.5, 1.55, 4.967])
        cuts = dra.build_cut_map(parsed, 8.0, 0.30, min_gap=0.20)
        # 1.55 replaces 1.5 because it is inside the min gap and has a higher score.
        self.assertEqual([c["start_time"] for c in cuts], [0.0, 1.55, 4.967])
        self.assertEqual([c["end_time"] for c in cuts], [1.55, 4.967, 8.0])
        self.assertEqual(cuts[0]["review_status"], "unreviewed_candidate")
        self.assertIn("ffmpeg scene_score", " ".join(cuts[1]["evidence_refs"]))
        # A single full-span map always exists even with no detected cuts.
        whole = dra.build_cut_map([], 8.0, 0.30)
        self.assertEqual(len(whole), 1)
        self.assertEqual((whole[0]["start_time"], whole[0]["end_time"]), (0.0, 8.0))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                         "ffmpeg/ffprobe not installed")
    def test_cli_extracts_evidence_without_inventing_analysis(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            video = root / "ref.mp4"
            make = subprocess.run([
                "ffmpeg", "-hide_banner", "-v", "error", "-y",
                "-f", "lavfi", "-i", "color=c=blue:s=320x180:d=1.6",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=1.6",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video),
            ], capture_output=True, text=True)
            if make.returncode != 0:
                self.skipTest(f"ffmpeg fixture creation failed: {make.stderr}")
            out = root / "task" / "reference-analysis.json"
            code = dra.main([
                str(video), "--out", str(out), "--reference-id", "ref_test",
                "--scene-threshold", "0.99", "--grid-fps", "2", "--frame-width", "160",
            ])
            self.assertEqual(code, 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["schema"], "reference-analysis/v1")
            self.assertEqual(len(data["references"]), 1)
            ref = data["references"][0]
            self.assertEqual(ref["reference_id"], "ref_test")
            self.assertEqual(ref["analysis_status"], "deterministic_candidates_only")
            self.assertEqual(ref["source"]["width"], 320)
            self.assertEqual(ref["source"]["height"], 180)
            self.assertTrue(ref["source"]["has_audio"])
            self.assertTrue((out.parent / ref["audio"]["path"]).is_file())
            self.assertGreaterEqual(len(ref["sampling"]["grid_frames"]), 2)
            self.assertTrue((out.parent / ref["sampling"]["grid_frames"][1]["path"]).is_file())
            self.assertEqual(ref["analysis"]["motion_events"], [])
            self.assertEqual(ref["analysis"]["camera_grammar"], [])
            self.assertEqual(ref["analysis"]["performance_events"], [])
            self.assertEqual(ref["analysis"]["visual_rhythm"], [])
            self.assertTrue(ref["analysis"]["cut_map"])
            self.assertEqual(ref["analysis"]["cut_map"][0]["start_time"], 0.0)

            ref["analysis"]["performance_events"] = [{"start": 0, "end": 1, "observation": "authored"}]
            dra.save_reference(out, ref)
            self.assertEqual(dra.analyze_reference(video, reference_id="ref_test", out_path=out), ref)
            with self.assertRaises(dra.ReferenceAnalysisError):
                dra.analyze_reference(video, reference_id="../bad", out_path=out)
            # Re-running with a second reference id keeps both in one container file.
            code = dra.main([
                str(video), "--out", str(out), "--reference-id", "ref_test_2",
                "--scene-threshold", "0.99", "--grid-fps", "2", "--frame-width", "160",
                "--no-frames", "--no-audio",
            ])
            self.assertEqual(code, 0)
            merged = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual([row["reference_id"] for row in merged["references"]],
                             ["ref_test", "ref_test_2"])
            self.assertEqual(merged["references"][1]["sampling"]["grid_frames"], [])


if __name__ == "__main__":
    unittest.main()