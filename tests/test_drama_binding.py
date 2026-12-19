import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))
from templates import build
from runner import run_all
import drama_binding as binding
import capability_decision as cd
import drama_timeline


class Binding(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "task").mkdir()
        self.plan = json.loads(
            (ROOT / "examples/drama/drama-plan.example.json").read_bytes()
        )
        self.scene = self.plan["scenes"][0]
        self.scene["scene_timeline"]["composition_events"] = [
            dict(start=0, end=12, frame_subjects=["CHAR-A", "CHAR-B"]),
            dict(start=12, end=18, frame_subjects=["CHAR-B"]),
            dict(start=18, end=24, frame_subjects=["CHAR-A"]),
        ]
        for i, event in enumerate(self.scene["scene_timeline"]["composition_events"]):
            event["event_id"]=f"CMP-{i}"
        self.doc = dict(assets=[], per_segment={})
        for n, cid in enumerate(("", "CHAR-A", "CHAR-B"), 1):
            path = f"{n}.png"
            (self.root / path).write_bytes(b"fixture")
            self.doc["assets"].append(
                dict(
                    source=path,
                    label=f"<Picture {n}>",
                    character_id=cid,
                    role="identity_costume" if cid else "world_scene",
                    effective_scope=["全片"],
                )
            )

    def preview(self):
        (self.root / "task/reference-map.json").write_text(json.dumps(self.doc))
        return binding.preview(self.root, self.plan)

    def test_visibility(self):
        slots, errors = self.preview()
        self.assertEqual(errors, [])
        self.assertEqual([row["file"] for row in slots["S02"]], ["1.png", "3.png"])
        self.assertEqual(slots["S02"][1]["picture_label"], "<Picture 2>")
        self.assertEqual([row["file"] for row in slots["S03"]], ["1.png", "2.png"])
        self.doc["per_segment"]["S02"] = {"add": ["<Picture 2>"]}
        self.assertTrue(any("OFFSCREEN" in e for e in self.preview()[1]))

    def test_pending(self):
        self.doc["per_segment"]["S02"] = dict(
            runtime_refs=[
                dict(
                    source_job="S01",
                    source_type="generated_video_frame",
                    capture={"mode": "end"},
                    authority=["body_pose"],
                    inherit_camera=False,
                )
            ]
        )
        slots, errors = self.preview()
        self.assertFalse(errors)
        row = slots["S02"][-1]
        self.assertEqual(row["status"], "pending")
        project = {
            "mode": "drama",
            "reference_resolution": {"file": "reference-resolution.json"},
            "scenes": [{"id": "S02", "ref_files": [r["file"] for r in slots["S02"]]}],
        }
        resolution = dict(
            schema="reference-resolution/v1",
            segments={"S02": {"references": slots["S02"]}},
        )
        (self.root / "reference-resolution.json").write_text(json.dumps(resolution))
        path = self.root / row["file"]
        self.assertNotIn(path, cd._static_inputs(project, self.root))
        with patch.object(run_all, "BASE", self.root):
            pre = []
            run_all.check_reference_resolution(project, project["scenes"], pre)
            self.assertFalse(pre)
            path.parent.mkdir()
            path.write_bytes(b"x" * 68)
            project["scenes"][0]["ref_files"].insert(1, "extra.png")
            run_all.check_reference_resolution(project, project["scenes"], pre)
            self.assertEqual(len(pre), 2)
            self.assertIn("PENDING_FILE", pre[0])
            self.assertTrue(any("PENDING_FILE" in e for e in self.preview()[1]))

    def test_binding(self):
        row = dict(
            character_id="A", role="identity_costume", subject_binding="<Subject 1>"
        )
        self.assertEqual(build._keyframe_index([row], "S01")[1], [])
        body = "subject_definitions:\n<Subject 1>: <Picture 1>\nsummary: x\nretention_analysis:\n<Picture 1> fully_preserved\ndetailed_description: x"
        self.assertEqual(binding.picture_errors(body, 1, [row]), [])
        self.assertTrue(binding.picture_errors(body, 2, [row, {"status": "pending"}]))
        self.assertTrue(binding.picture_errors(body + " <Picture 2>", 1, [row]))
        self.assertTrue(
            binding.picture_errors(body.replace("<Subject 1>", "<Subject 2>"), 1, [row])
        )

    def test_dialogue(self):
        lines = {line["line_id"]: line for line in self.plan["dialogue_lines"]}
        first, second = self.scene["jobs"][:2]
        body = "<d>[Chinese] " + lines["LINE-001"]["text"] + "</d>"
        self.assertFalse(binding.dialogue_errors(self.scene, first, lines, body))
        self.assertTrue(binding.dialogue_errors(self.scene, first, lines, body * 2))
        self.assertTrue(binding.dialogue_errors(self.scene, second, lines, body))
        events = self.scene["scene_timeline"]["dialogue_events"]
        events[0]["end"] = 12.1
        self.assertTrue(
            any(
                "boundary" in x["message"]
                for x in drama_timeline.timeline_errors(self.plan)
            )
        )
        self.plan["audio_strategy"] = "dialogue_drive"
        self.assertFalse(
            any(
                "boundary" in x["message"]
                for x in drama_timeline.timeline_errors(self.plan)
            )
        )
        events[1]["start"] = 12
        lines["LINE-002"]["overlap"] = "none"
        self.assertTrue(
            any(
                "overlap=none" in x["message"]
                for x in drama_timeline.timeline_errors(self.plan)
            )
        )
        lines["LINE-002"]["overlap"] = "interrupt"
        self.assertFalse(
            any(
                "overlap=none" in x["message"]
                for x in drama_timeline.timeline_errors(self.plan)
            )
        )
