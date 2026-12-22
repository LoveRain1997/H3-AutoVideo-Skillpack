"""Storyboard continuity tests (split by responsibility from the original module).

No engine is started and no image is opened or judged; backend behavior is mocked."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from storyboard_continuity_support import (  # noqa: E402
    build_story,
    load_build_module,
    sp,
    story_assets,
    story_plan,
    story_references,
)


class BuildCompileTests(unittest.TestCase):
    """Director addressing -> Job node identity, and whole-graph validation at build end."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        story_assets(self.root)
        self.build = load_build_module()

    def tearDown(self):
        self.temp.cleanup()

    def compile(self, plan, references=None):
        return build_story(self.root, plan, references or story_references(), build=self.build)

    def test_t25_compile_resolves_director_addressing_into_job_nodes(self):
        project, _ = self.compile(story_plan())
        by_id = {s["id"]: s for s in project["scenes"]}
        self.assertEqual(len(sp.expected_items(project)), 27)
        self.assertEqual([len([r for r in sp.expected_items(project) if r["job"] == j]) for j in ("S01", "S02", "S03")],
                         [9, 9, 9])
        s01 = by_id["S01"]["visual_dependencies"]
        self.assertEqual(s01, [{"shot": 3, "depends_on": [{
            "source": {"job_id": "S01", "shot": 2, "moment": "action:A01", "source_shot_id": "SC01-SH02",
                       "source_scene_id": "SC01"}, "inherit": ["pose", "blocking", "equipment", "damage"]}]}])
        s02 = by_id["S02"]["visual_dependencies"]
        self.assertEqual(s02[0]["shot"], 1)
        self.assertEqual(s02[0]["still_time"], 0.5)
        self.assertEqual(s02[0]["depends_on"][0]["source"],
                         {"job_id": "S01", "shot": 3, "moment": "action:A04", "source_shot_id": "SC01-SH03",
                          "source_scene_id": "SC01"})
        # A moment-level cross-Shot source is stored apart from the same-Shot action DAG.
        s02_moments = {m["id"]: m for m in by_id["S02"]["action_previsualization"]["moments"] if m["shot"] == 2}
        self.assertNotIn("depends_on", s02_moments["A02"])
        self.assertEqual(s02_moments["A02"]["visual_depends_on"][0]["source"],
                         {"job_id": "S02", "shot": 1, "moment": None, "source_shot_id": "SC02-SH01",
                          "source_scene_id": "SC02"})
        # The legacy action DAG keeps its storage shape.
        a02 = next(m for m in by_id["S01"]["action_previsualization"]["moments"] if m["shot"] == 2 and m["id"] == "A02")
        self.assertEqual(a02["depends_on"], [{"moment_id": "A01", "inherit": ["pose", "equipment"]}])
        self.assertNotIn("visual_depends_on", a02)
        # project.json carries only build output: the director's visual_continuity itself is not copied.
        self.assertNotIn("visual_continuity", json.dumps(project))

    def test_build_rejects_bad_addressing_and_state_declarations(self):
        plan = story_plan()
        shots = plan["scenes"][0]["shots"]
        shots[2]["visual_continuity"]["depends_on"][0]["source"] = {"shot_id": "SC01-SH03", "moment": "action:A01"}
        with self.assertRaisesRegex(self.build.BuildError, "依赖自己所在的 Shot"):
            self.compile(plan)
        plan = story_plan()
        plan["scenes"][0]["shots"][2]["visual_continuity"]["depends_on"][0]["source"] = {"shot_id": "NOPE"}
        with self.assertRaisesRegex(self.build.BuildError, "不在导演计划里"):
            self.compile(plan)
        plan = story_plan()
        plan["scenes"][0]["shots"][2]["visual_continuity"]["depends_on"][0]["source"] = {
            "shot_id": "SC01-SH01", "moment": "exit"}
        with self.assertRaisesRegex(self.build.BuildError, "无图可指"):
            self.compile(plan)
        plan = story_plan()
        plan["scenes"][0]["shots"][2]["visual_continuity"]["depends_on"][0]["source"] = {"shot_id": "SC01-SH02"}
        with self.assertRaisesRegex(self.build.BuildError, "action:<id>"):
            self.compile(plan)
        plan = story_plan()
        plan["scenes"][0]["shots"][2]["visual_continuity"]["depends_on"][0]["inherit"] = []
        with self.assertRaisesRegex(self.build.BuildError, "至少写一个继承维度"):
            self.compile(plan)
        plan = story_plan()
        plan["scenes"][1]["shots"][0]["visual_continuity"]["still_time"] = 4.0
        with self.assertRaisesRegex(self.build.BuildError, "不在本 Shot 的 Scene 时间区间"):
            self.compile(plan)
        plan = story_plan()
        plan["scenes"][0]["shots"][0]["visual_continuity"] = {"state_ref": "ST-99"}
        with self.assertRaisesRegex(self.build.BuildError, "不在本 Scene 的 blocking.state_timeline"):
            self.compile(plan)

    def test_duplicate_shot_ids_need_scene_id(self):
        plan = story_plan()
        # Two director Scenes use the same shot_id: addressing must say which one is meant.
        plan["scenes"][2]["shots"][0]["shot_id"] = plan["scenes"][0]["shots"][0]["shot_id"]
        plan["scenes"][2]["jobs"][0]["shot_refs"][0] = plan["scenes"][0]["shots"][0]["shot_id"]
        plan["scenes"][1]["shots"][0]["visual_continuity"]["depends_on"] = [
            {"source": {"shot_id": "SC01-SH01"}, "inherit": ["environment"]}]
        with self.assertRaisesRegex(self.build.BuildError, "重名"):
            self.compile(plan)
        plan["scenes"][1]["shots"][0]["visual_continuity"]["depends_on"][0]["source"] = {
            "scene_id": "SC03", "shot_id": "SC01-SH01"}
        project, _ = self.compile(plan)
        self.assertEqual(project["scenes"][1]["visual_dependencies"][0]["depends_on"][0]["source"]["job_id"], "S03")

    def test_build_end_validates_the_whole_graph(self):
        # A Shot that is not carried by any Job is unknown: caught while the declaration is compiled.
        plan = story_plan()
        plan["scenes"][2]["shots"][0]["visual_continuity"]["depends_on"][0]["source"] = {
            "shot_id": "SC01-SH01", "scene_id": "SC09"}
        with self.assertRaisesRegex(self.build.BuildError, "不在 Scene 'SC09' 里"):
            self.compile(plan)
        # A dependency across Jobs that closes a loop is caught at build end, after every Shot compiled.
        plan = story_plan()
        plan["scenes"][0]["shots"][0]["visual_continuity"] = {"depends_on": [
            {"source": {"shot_id": "SC02-SH02", "moment": "action:A01"}, "inherit": ["environment"]}]}
        project, _ = self.compile(plan)               # S01 -> S02 alone is a production dependency, not a loop
        self.assertEqual(len(sp.expected_items(project)), 27)
        plan["scenes"][1]["shots"][1]["action_previsualization"]["moments"][0]["depends_on"] = [
            {"source": {"shot_id": "SC01-SH01"}, "inherit": ["environment"]}]
        with self.assertRaises(self.build.BuildError) as caught:
            self.compile(plan)
        self.assertIn("视觉依赖：E_VISUAL_DEPENDENCY_CYCLE", str(caught.exception))
        self.assertIn("S01-shot01 -> S02-shot02-action-A01 -> S01-shot01", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
