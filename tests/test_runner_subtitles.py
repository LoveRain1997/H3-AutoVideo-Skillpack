# -*- coding: utf-8 -*-
"""字幕默认策略与 scene.lines 时间轴回归。

规则：短剧默认开启；舞蹈 / 动作反推默认关闭。字幕只从 scene.lines 来，
按实际产物时长累加偏移；没有台词不产出。
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "runner") not in sys.path:
    sys.path.insert(0, str(REPO / "runner"))
import run_all  # noqa: E402


def load_build():
    path = REPO / "templates" / "build.py"
    spec = importlib.util.spec_from_file_location("_h3_build_subtitle_test", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class SubtitlePolicyTests(unittest.TestCase):
    def test_drama_defaults_on(self):
        self.assertTrue(run_all.subtitle_enabled({"mode": "drama"}))
        self.assertTrue(run_all.resolve_features({}, "drama")["subtitles"])

    def test_dance_and_motion_transfer_default_off(self):
        self.assertFalse(run_all.subtitle_enabled({"mode": "dance"}))
        self.assertFalse(run_all.subtitle_enabled({"mode": "motion_transfer"}))
        self.assertFalse(run_all.resolve_features({}, "dance")["subtitles"])
        self.assertFalse(run_all.resolve_features({}, "motion_transfer")["subtitles"])

    def test_explicit_override_wins(self):
        self.assertFalse(run_all.subtitle_enabled({"mode": "drama", "features": {"subtitles": False}}))
        self.assertTrue(run_all.subtitle_enabled({"mode": "dance", "features": {"subtitles": True}}))
        self.assertTrue(run_all.resolve_features(
            {"features": {"subtitles": True}}, "motion_transfer")["subtitles"])


class SubtitleCueTests(unittest.TestCase):
    def test_offsets_follow_actual_product_duration(self):
        scenes = [
            {"id": "S01", "seconds": 99, "lines": [
                {"text": "第一段", "in": 1.0, "out": 2.0}]},
            {"id": "S02", "seconds": 99, "lines": [
                {"text": "第二段", "in": 1.0, "out": 3.0}]},
        ]
        metas = [
            {"duration": 10.0, "width": 1080, "height": 1920},
            {"duration": 5.0, "width": 1080, "height": 1920},
        ]
        with mock.patch.object(run_all, "_probe_video_meta", side_effect=metas):
            cues = run_all.collect_subtitle_cues({"mode": "drama"}, scenes, ["a.mp4", "b.mp4"])
        self.assertEqual(2, len(cues))
        self.assertAlmostEqual(1.0, cues[0]["start"])
        self.assertAlmostEqual(11.0, cues[1]["start"])
        self.assertAlmostEqual(13.0, cues[1]["end"])

    def test_clamps_line_to_segment(self):
        scenes = [{"id": "S01", "seconds": 4, "lines": [
            {"text": "越界", "in": 3.5, "out": 9.0}]}]
        with mock.patch.object(run_all, "_probe_video_meta",
                               return_value={"duration": 4.0, "width": 1080, "height": 1920}):
            cues = run_all.collect_subtitle_cues({"mode": "drama"}, scenes, ["a.mp4"])
        self.assertEqual(1, len(cues))
        self.assertAlmostEqual(4.0, cues[0]["end"])

    def test_no_lines_means_no_cues(self):
        scenes = [{"id": "S01", "seconds": 4}]
        with mock.patch.object(run_all, "_probe_video_meta",
                               return_value={"duration": 4.0, "width": 1080, "height": 1920}):
            cues = run_all.collect_subtitle_cues({"mode": "drama"}, scenes, ["a.mp4"])
        self.assertEqual([], cues)

    def test_writes_srt_and_ass(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3sub_")
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        cues = [{"start": 1.0, "end": 2.5, "text": "你从哪里拿到的？", "speaker": "CHAR-A"}]
        srt, ass = run_all.write_subtitle_files(cues, d, 1080, 1920)
        srt_text = srt.read_text(encoding="utf-8-sig")
        self.assertIn("00:00:01,000 --> 00:00:02,500", srt_text)
        self.assertIn("你从哪里拿到的？", srt_text)
        ass_text = ass.read_text(encoding="utf-8")
        self.assertIn("Dialogue: 0,0:00:01.00,0:00:02.50", ass_text)
        self.assertIn("PlayResY: 1920", ass_text)

    def test_long_line_wraps_without_dropping_text(self):
        text = "这是一句非常长的台词" * 8
        wrapped = run_all._wrap_subtitle(text, 18)
        self.assertEqual(text, "".join(wrapped))
        self.assertGreater(len(wrapped), 2)


class BuildDialogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = load_build()

    def test_director_plan_dialogue_is_converted_to_job_relative_lines(self):
        doc = {
            "dialogue_lines": [
                {"line_id": "L1", "character_id": "CHAR-A", "text": "你从哪里拿到的？"},
            ]
        }
        scene = {
            "scene_timeline": {
                "dialogue_events": [
                    {"line_id": "L1", "start": 19.0, "end": 23.0},
                ]
            }
        }
        lines = self.build._job_dialogue_lines(doc, scene, 12.0, 24.0)
        self.assertEqual(1, len(lines))
        self.assertEqual("你从哪里拿到的？", lines[0]["text"])
        self.assertAlmostEqual(7.0, lines[0]["in"])
        self.assertAlmostEqual(11.0, lines[0]["out"])

    def test_dialogue_outside_job_is_clipped(self):
        doc = {"dialogue_lines": [{"line_id": "L1", "text": "前半句"}]}
        scene = {"scene_timeline": {"dialogue_events": [
            {"line_id": "L1", "start": 0.0, "end": 2.0}]}}
        self.assertEqual([], self.build._job_dialogue_lines(doc, scene, 12.0, 24.0))

    def test_generated_line_matches_project_schema(self):
        try:
            import jsonschema
        except ImportError:  # pragma: no cover
            self.skipTest("jsonschema unavailable")
        doc = {"dialogue_lines": [{"line_id": "L1", "text": "别回头。"}]}
        scene = {"scene_timeline": {"dialogue_events": [
            {"line_id": "L1", "start": 1.0, "end": 2.0}]}}
        line = self.build._job_dialogue_lines(doc, scene, 0.0, 4.0)[0]
        self.assertNotIn("face_visible", line)
        self.assertNotIn("speaker", line)
        schema = json.loads(
            (REPO / "schemas" / "project.schema.json").read_text(encoding="utf-8"))
        item = schema["properties"]["scenes"]["items"]["properties"]["lines"]["items"]
        jsonschema.Draft7Validator(item).validate(line)


if __name__ == "__main__":
    unittest.main()
