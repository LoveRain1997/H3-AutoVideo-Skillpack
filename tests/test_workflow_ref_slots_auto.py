"""Ref2VA autogrow video/audio reference slots must be wired before generation."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import expand_workflow_ref_slots as ers  # noqa: E402
import project_cli as pc  # noqa: E402


def _load_build():
    spec = importlib.util.spec_from_file_location("h3build_ref_slots", REPO / "templates" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class RefSlotAutoTest(unittest.TestCase):
    def test_expand_is_idempotent_and_keeps_existing(self):
        doc = {"136": {"class_type": "MiniMaxH3ReferenceToVideo",
                       "inputs": {"ref_videos.ref_video_0": ["9", 0]}},
               "9": {"class_type": "VHS_LoadVideo", "inputs": {"video": "keep.mp4"}}}
        out, changes = ers.ensure_slots(doc, videos=2, audios=1)
        self.assertEqual(out["136"]["inputs"]["ref_videos.ref_video_0"], ["9", 0])
        self.assertEqual(out["9"]["inputs"]["video"], "keep.mp4")
        self.assertEqual(len([k for k in out["136"]["inputs"] if k.startswith("ref_videos.")]), 2)
        self.assertIn("ref_audios.ref_audio_0", out["136"]["inputs"])
        self.assertTrue(changes)
        again, changes2 = ers.ensure_slots(out, videos=2, audios=1)
        self.assertEqual(changes2, [])
        self.assertEqual(again, out)

    def test_motion_transfer_default_workflow_wires_video_slot(self):
        graph, video_map = pc._default_comfy_workflow("motion_transfer", {})
        h3 = next(k for k, v in graph.items() if v.get("class_type") == "MiniMaxH3ReferenceToVideo")
        link = graph[h3]["inputs"].get("ref_videos.ref_video_0")
        self.assertIsInstance(link, list)
        self.assertEqual(graph[link[0]]["class_type"], "VHS_LoadVideo")
        self.assertEqual(video_map.get("video_input"), {"node": link[0], "field": "video"})

    def test_build_repairs_legacy_workflow_missing_video_slot(self):
        build = _load_build()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "workflow.api.json").write_text(json.dumps({
                "136": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"prompt": ["1", 0]}},
                "1": {"class_type": "PrimitiveStringMultiline", "inputs": {"value": ""}},
                "2": {"class_type": "SaveVideo", "inputs": {"video": ["136", 0]}},
            }), encoding="utf-8")
            cfg = {"mode": "motion_transfer", "engine": "comfyui", "source_video": "guide.mp4",
                   "workflows": [{"file": "workflow.api.json"}],
                   "video_map": {"prompt": {"node": "1", "field": "value"}}}
            graphs, _, _ = build.prepare_workflows(cfg, root)
            link = graphs["workflow.api.json"]["136"]["inputs"].get("ref_videos.ref_video_0")
            self.assertIsInstance(link, list)
            self.assertEqual(graphs["workflow.api.json"][link[0]]["class_type"], "VHS_LoadVideo")
            self.assertEqual(cfg["video_map"]["video_input"], {"node": link[0], "field": "video"})

    def test_build_does_not_add_empty_video_slot_without_video_declaration(self):
        build = _load_build()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "workflow.api.json").write_text(json.dumps({
                "136": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"prompt": ["1", 0]}},
                "1": {"class_type": "PrimitiveStringMultiline", "inputs": {"value": ""}},
                "2": {"class_type": "SaveVideo", "inputs": {"video": ["136", 0]}},
            }), encoding="utf-8")
            cfg = {"mode": "motion_transfer", "engine": "comfyui",
                   "workflows": [{"file": "workflow.api.json"}],
                   "scenes": {"from": "list", "list": [{
                       "id": "SEG01", "seconds": 5, "prompt_file": "prompts/seg01.md",
                       "source_start": 0.0, "source_end": 5.0, "ref_files": []}]},
                   "video_map": {"prompt": {"node": "1", "field": "value"}}}
            graphs, _, _ = build.prepare_workflows(cfg, root)
            graph = graphs["workflow.api.json"]
            self.assertNotIn("ref_videos.ref_video_0", graph["136"]["inputs"])
            self.assertFalse(any(v.get("class_type") == "VHS_LoadVideo" for v in graph.values()))
            self.assertNotIn("video_input", cfg["video_map"])

    def test_build_adds_video_slot_when_scene_declares_video_ref(self):
        build = _load_build()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "workflow.api.json").write_text(json.dumps({
                "136": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"prompt": ["1", 0]}},
                "1": {"class_type": "PrimitiveStringMultiline", "inputs": {"value": ""}},
                "2": {"class_type": "SaveVideo", "inputs": {"video": ["136", 0]}},
            }), encoding="utf-8")
            cfg = {"mode": "motion_transfer", "engine": "comfyui",
                   "workflows": [{"file": "workflow.api.json"}],
                   "scenes": {"from": "list", "list": [{
                       "id": "SEG01", "seconds": 5, "prompt_file": "prompts/seg01.md",
                       "video_ref": "guides/guide.mp4", "ref_files": []}]},
                   "video_map": {"prompt": {"node": "1", "field": "value"}}}
            graphs, _, _ = build.prepare_workflows(cfg, root)
            link = graphs["workflow.api.json"]["136"]["inputs"].get("ref_videos.ref_video_0")
            self.assertIsInstance(link, list)
            self.assertEqual(graphs["workflow.api.json"][link[0]]["class_type"], "VHS_LoadVideo")
            self.assertEqual(cfg["video_map"]["video_input"], {"node": link[0], "field": "video"})

    def test_dance_fusion_adds_video_slot_only_to_workflows_with_video_jobs(self):
        build = _load_build()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            graph_doc = {
                "136": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"prompt": ["1", 0]}},
                "1": {"class_type": "PrimitiveStringMultiline", "inputs": {"value": ""}},
                "2": {"class_type": "SaveVideo", "inputs": {"video": ["136", 0]}},
            }
            (root / "plain.api.json").write_text(json.dumps(graph_doc), encoding="utf-8")
            (root / "with_vref.api.json").write_text(json.dumps(graph_doc), encoding="utf-8")
            cfg = {"mode": "dance", "engine": "comfyui",
                   "workflows": [{"file": "plain.api.json"}, {"file": "with_vref.api.json"}],
                   "scenes": {"from": "list", "list": [
                       {"id": "SEG01", "seconds": 4, "prompt_file": "prompts/seg01.md",
                        "video_workflow": "plain.api.json", "ref_files": []},
                       {"id": "SEG02", "seconds": 5, "prompt_file": "prompts/seg02.md",
                        "video_workflow": "with_vref.api.json", "video_ref": "assets/video_clips/a.mp4",
                        "ref_files": [], "video_map": {"prompt": {"node": "1", "field": "value"}}}]},
                   "video_map": {"prompt": {"node": "1", "field": "value"}}}
            graphs, _, _ = build.prepare_workflows(cfg, root, scenes=cfg["scenes"]["list"])
            plain = graphs["plain.api.json"]
            with_vref = graphs["with_vref.api.json"]
            self.assertNotIn("ref_videos.ref_video_0", plain["136"]["inputs"])
            self.assertFalse(any(v.get("class_type") == "VHS_LoadVideo" for v in plain.values()))
            link = with_vref["136"]["inputs"].get("ref_videos.ref_video_0")
            self.assertIsInstance(link, list)
            self.assertEqual(with_vref[link[0]]["class_type"], "VHS_LoadVideo")
            self.assertNotIn("video_input", cfg["video_map"])
            self.assertEqual(cfg["scenes"]["list"][1]["video_map"]["video_input"],
                             {"node": str(link[0]), "field": "video"})
            self.assertNotIn("video_input", cfg["scenes"]["list"][0].get("video_map") or {})


if __name__ == "__main__":
    unittest.main()