# -*- coding: utf-8 -*-
"""MV Director 2.0 M1 contract wiring tests: optional storyboard dependencies and
dance generation strategy propagation into segment-plan/project.json."""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import gen_build_config as gbc  # noqa: E402


def write_json(path: Path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def shot(sid: str, start: float, end: float, **extra):
    row = {
        "id": sid,
        "start": start,
        "end": end,
        "music_event": "第一拍",
        "motion_refs": ["M01"],
        "motion_detail": "M01：起势、转身、收势",
        "visible_action_focus": "旋转时的裙摆展开",
        "shot_id": None,
        "size": "full",
        "subject": "舞者",
        "visual_goal": "展示旋转起势",
        "camera": {"viewpoint": "正面平视", "trajectory": [
            {"at": 0, "behavior": "固定机位", "end_framing": "全身构图"}]},
        "transition_in": None,
        "transition_note": None,
        "start_state": "站立",
        "end_state": "旋转中",
        "handoff_point": "旋转结束前接下一段",
    }
    row.update(extra)
    return row


def story_doc(segments):
    return {"schema": "storyboard/v1", "segments": segments}


class SchemaTests(unittest.TestCase):
    def setUp(self):
        self.schema = json.loads((REPO / "dance-quality-system/schemas/storyboard.v1.schema.json").read_text(encoding="utf-8"))
        try:
            import jsonschema
        except ImportError:  # pragma: no cover - repo requires jsonschema
            self.skipTest("jsonschema not installed")
        self.validator = jsonschema.Draft202012Validator(self.schema)

    def test_optional_visual_dependencies_is_valid_and_bad_dimension_rejected(self):
        seg = {
            "id": "SEG01",
            "seconds": 6,
            "shots": [shot("SEG01-SH01", 0, 3), shot("SEG01-SH02", 3, 6)],
            "visual_dependencies": [{
                "shot": 2,
                "depends_on": [{
                    "source": {"job_id": "SEG02", "shot": 1, "moment": None},
                    "inherit": ["pose", "camera"],
                }],
            }],
        }
        self.validator.validate(story_doc([seg]))
        bad = copy.deepcopy(seg)
        bad["visual_dependencies"][0]["depends_on"][0]["inherit"] = ["identity"]
        with self.assertRaises(Exception):
            self.validator.validate(story_doc([bad]))

    def test_optional_rhythm_views_are_valid_and_motion_refs_are_checked(self):
        seg = {
            "id": "SEG01",
            "seconds": 6,
            "music_interval": {"start": 0, "end": 6, "bpm": 132.35, "beats": [0.0, 0.453]},
            "performance_events": [{
                "event_id": "PE01",
                "time": 1.2,
                "end_time": 1.6,
                "description": "重拍前急停后反弹，胯部先动、肩部延迟跟上",
                "body_mechanics": "前脚掌制动，膝踝回弹带动骨盆",
                "energy": "high",
                "motion_refs": ["M01"],
            }],
            "shots": [shot("SEG01-SH01", 0, 3, music_interval={"start": 0, "end": 3},
                            performance_events=[{"event_id": "PE02", "time": 0.5,
                                                 "description": "手腕反拍切入", "motion_refs": ["M01"]}]),
                      shot("SEG01-SH02", 3, 6)],
        }
        self.validator.validate(story_doc([seg]))
        bad = copy.deepcopy(seg)
        bad["performance_events"][0]["motion_refs"] = ["X1"]
        with self.assertRaises(Exception):
            self.validator.validate(story_doc([bad]))

    def test_old_storyboard_without_new_field_stays_valid(self):
        self.validator.validate(story_doc([{
            "id": "SEG01",
            "seconds": 3,
            "shots": [shot("SEG01-SH01", 0, 3)],
        }]))


class DeriveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write(self, segments):
        write_json(self.root / "task/storyboard.json", story_doc(segments))
        write_json(self.root / "task/dance-composition.json", {
            "schema": "dance-composition/v1",
            "segments": [{"id": s["id"], "seconds": s["seconds"], "visual_event": "旋转"}
                         for s in segments],
        })

    def test_single_shot_keeps_full_strategy_and_visual_dependencies(self):
        gs = {"mode": "fl2va", "keyframes": {
            "first": {"source": "asset", "asset_id": "A1", "owner": "director"},
            "last": {"source": "generated", "owner": "director"},
        }, "motion_bridge": "chain", "rationale": {
            "visual_problem": "起止状态需要锁定",
            "why_this_mode": "首尾帧控制",
            "why_keyframes": "旋转起止是关键",
            "why_not_others": "直接生成易漂",
        }}
        deps = [{"shot": 1, "depends_on": [
            {"source": {"job_id": "SEG02", "shot": 1}, "inherit": ["pose", "environment"]}]}]
        self.write([{
            "id": "SEG01", "seconds": 4,
            "shots": [shot("SEG01-SH01", 0, 4, generation_strategy=gs)],
            "visual_dependencies": deps,
        }, {
            "id": "SEG02", "seconds": 4,
            "shots": [shot("SEG02-SH01", 0, 2, generation_strategy={"mode": "ref2va", "rationale": {
                "visual_problem": "直接生成", "why_this_mode": "ref2va",
                "why_keyframes": "不需要", "why_not_others": "足够"}}),
                shot("SEG02-SH02", 2, 4, generation_strategy={"mode": "ref2va", "rationale": {
                    "visual_problem": "直接生成", "why_this_mode": "ref2va",
                    "why_keyframes": "不需要", "why_not_others": "足够"}})],
        }])
        doc, _ = gbc.derive_dance_segments(self.root, self.root / "task/storyboard.json")
        by_id = {s["id"]: s for s in doc["segments"]}
        self.assertEqual(by_id["SEG01"]["generation_strategy"], gs)
        self.assertEqual(by_id["SEG01"]["visual_dependencies"], deps)
        # multi-shot job keeps only the shared mode, never invents a first/last frame
        self.assertEqual(by_id["SEG02"]["generation_strategy"], {"mode": "ref2va"})
        self.assertNotIn("visual_dependencies", by_id["SEG02"])

    def test_mixed_generation_modes_in_one_segment_are_rejected(self):
        self.write([{
            "id": "SEG01", "seconds": 4,
            "shots": [
                shot("SEG01-SH01", 0, 2, generation_strategy={"mode": "ref2va"}),
                shot("SEG01-SH02", 2, 4, generation_strategy={"mode": "fl2va"}),
            ],
        }])
        with self.assertRaisesRegex(gbc.GenError, "混用了多种 generation_strategy.mode"):
            gbc.derive_dance_segments(self.root, self.root / "task/storyboard.json")

    def test_unknown_generation_mode_is_rejected(self):
        self.write([{
            "id": "SEG01", "seconds": 4,
            "shots": [shot("SEG01-SH01", 0, 4, generation_strategy={"mode": "text2video"})],
        }])
        with self.assertRaisesRegex(gbc.GenError, "未知生成模式"):
            gbc.derive_dance_segments(self.root, self.root / "task/storyboard.json")


class BuildAssemblyTests(unittest.TestCase):
    def test_dance_assemble_scenes_receives_strategy_and_validates_dependencies(self):
        from test_action_previsualization import load_build_module
        build = load_build_module()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "prompts").mkdir()
            for sid, shots in (("SEG01", 1), ("SEG02", 2)):
                body = "\n".join(f"[Shot {n}] Hero turns." for n in range(1, shots + 1))
                (root / f"prompts/{sid}.md").write_text(
                    "## H3 BODY\ndetailed_description:\n" + body + "\n", encoding="utf-8")
            segs = [{
                "id": "SEG01", "seconds": 4, "shots": 1,
                "generation_strategy": {"mode": "ref2va"},
                "visual_dependencies": [{"shot": 1, "depends_on": [
                    {"source": {"job_id": "SEG02", "shot": 1}, "inherit": ["pose"]}]}],
            }, {
                "id": "SEG02", "seconds": 4, "shots": 2,
                "generation_strategy": {"mode": "ref2va"},
            }]
            cfg = {"skillpack_root": str(REPO), "mode": "dance",
                   "scenes": {"from": "list", "prompt_file": "prompts/{id}.md"}}
            scenes = build.assemble_scenes(cfg, root, source_items=segs)
            by_id = {s["id"]: s for s in scenes}
            self.assertEqual(by_id["SEG01"]["generation_strategy"], {"mode": "ref2va"})
            self.assertEqual(by_id["SEG01"]["visual_dependencies"][0]["depends_on"][0]["inherit"], ["pose"])
            self.assertEqual(by_id["SEG02"]["shots"], 2)

            bad = copy.deepcopy(segs)
            bad[0]["visual_dependencies"][0]["depends_on"][0]["inherit"] = ["identity"]
            with self.assertRaisesRegex(build.BuildError, "E_VISUAL_DEPENDENCY_SCOPE"):
                build.assemble_scenes(cfg, root, source_items=bad)


if __name__ == "__main__":
    unittest.main()
