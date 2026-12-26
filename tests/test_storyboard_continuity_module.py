"""Storyboard continuity tests (split by responsibility from the original module).

No engine is started and no image is opened or judged; backend behavior is mocked."""
import copy
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from storyboard_continuity_support import (  # noqa: E402
    REPO,
    iea,
    load_build_module,
    sc,
    sha,
    sp,
)


class ContinuityModuleTests(unittest.TestCase):
    """T04, T05, T07-T11: nodes, edges, narrowing — no I/O."""

    @classmethod
    def setUpClass(cls):
        cls.build = load_build_module()

    def test_injury_and_hand_change_invalidate_still_and_reach_prompt(self):
        row = {
            "characters": [{"character_id": "A", "appearance_details": {"left_arm": "bandaged"}}],
            "props": [{"asset_id": "sword", "holder": "A", "hand": "left", "owner": "B",
                       "state": "broken", "visual_state_asset_id": "AST-BROKEN"}]}
        old = copy.deepcopy(row)
        old["characters"][0]["appearance_details"]["left_arm"] = "bleeding"
        old["props"][0]["hand"] = "right"
        effective, dropped, checked = sc.filter_inherit(
            ["damage", "equipment", "camera"], node_kind="action", node_is_entry=True,
            same_scene=True, node_state=row, source_state=old)
        self.assertTrue(checked)
        self.assertEqual(effective, ["camera"])
        self.assertEqual(len(dropped), 2)
        lines, missing = sp._world_state_lines(row, "compact", [])
        self.assertEqual(missing, ["AST-BROKEN"])
        lines, missing = sp._world_state_lines(row, "compact", [
            {"kind": "reference", "asset_id": "AST-BROKEN", "index": 2}])
        self.assertEqual(missing, [])
        for token in ("left_arm: bandaged", "hand: left", "owner: B", "<image2>"):
            self.assertIn(token, " ".join(lines))

    def test_inherit_dimensions_and_node_keys_are_shared_contracts(self):
        # One six-dimension list serves the action DAG and cross-Shot dependencies alike.
        self.assertEqual(tuple(sc.INHERIT_DIMS), tuple(self.build.ACTION_MOMENT_INHERIT))
        for job, number, moment in (("S01", 2, None), ("S01", 2, "action:A01"), ("J7", 11, "action:impact_1")):
            self.assertEqual(sc.node_key(job, number, moment), sp._key(job, number, moment))
        self.assertEqual(sc.node_key("S01", 2), "S01-shot02")
        self.assertEqual(sc.node_key("S01", 2, "action:A01"), "S01-shot02-action-A01")
        self.assertEqual(sc.action_moment_id("action:A01"), "A01")
        self.assertIsNone(sc.action_moment_id("hero"))

    def test_adapter_capacity_has_one_source_and_identity_is_honest(self):
        import gen_image
        spec = iea.resolve_backend(requested="qwen")
        caps = iea.describe_reference_capabilities(spec)
        self.assertEqual(caps["reference_inputs"]["capacity"], gen_image.MAX_REFS)
        self.assertEqual(caps["execution"]["max_concurrency"], 1)
        identity = iea.implementation_identity(spec)
        self.assertEqual(identity["implementation_id"], spec["implementation_id"])
        self.assertEqual(identity["evidence_missing"], ["model_weights", "comfyui_version", "output_resolution"])
        for entry in identity["files"].values():
            self.assertEqual(entry["sha256"], sha(REPO / entry["path"]))     # real evidence, not a placeholder
            self.assertFalse(Path(entry["path"]).is_absolute())              # and no machine path

    @staticmethod
    def scenes():
        return [
            {"id": "S01", "shots": 2, "prompt": "detailed_description:\n[Shot 1] a\n[Shot 2] b\n", "visual_dependencies": [
                {"shot": 2, "depends_on": [{"source": {"job_id": "S03", "shot": 1}, "inherit": ["environment"]}]}]},
            {"id": "S02", "prompt": "detailed_description:\n[Shot 1] a\n", "visual_dependencies": [
                {"shot": 1, "depends_on": [{"source": {"job_id": "S01", "shot": 2}, "inherit": ["pose"]}]}]},
            {"id": "S03", "prompt": "detailed_description:\n[Shot 1] a\n"},
        ]

    def test_t04_t05_cross_shot_and_cross_job_dependencies_resolve_and_order(self):
        nodes = sc.collect_nodes(self.scenes())
        edges = sc.resolve_edges(self.scenes(), nodes=nodes)
        self.assertEqual([n["key"] for n in nodes], ["S01-shot01", "S01-shot02", "S02-shot01", "S03-shot01"])
        self.assertEqual([(e["source_key"], e["target_key"], e["inherit"], e["kind"], e["via"]) for e in edges],
                         [("S03-shot01", "S01-shot02", ["environment"], "visual", "shot"),
                          ("S01-shot02", "S02-shot01", ["pose"], "visual", "shot")])
        # T05: a cross-Job upstream is produced before its consumer even though it sits later editorially
        # (stable order: ready stills are taken in editorial order).
        self.assertEqual(sc.topological_order(nodes, edges), ["S01-shot01", "S03-shot01", "S01-shot02", "S02-shot01"])
        self.assertEqual(sc.downstream(["S01-shot02"], edges), {"S01-shot02", "S02-shot01"})
        self.assertEqual(sc.upstream(["S02-shot01"], edges), {"S02-shot01", "S01-shot02", "S03-shot01"})
        self.assertEqual(sc.compiled_errors(self.scenes()), [])

    def test_t07_t08_unknown_node_and_cycle_are_blocked(self):
        unknown = self.scenes()
        unknown[0]["visual_dependencies"][0]["depends_on"][0]["source"]["shot"] = 9
        with self.assertRaises(sc.ContinuityDependencyError) as caught:
            sc.resolve_edges(unknown)
        self.assertEqual(caught.exception.code, "E_VISUAL_DEPENDENCY_UNKNOWN")
        self.assertEqual(caught.exception.args[0], "E_VISUAL_DEPENDENCY_UNKNOWN: " + caught.exception.message)
        # A non-action moment names no picture; it must not fall back to the Shot-level still.
        hero = self.scenes()
        hero[1]["visual_dependencies"][0]["depends_on"][0]["source"]["moment"] = "exit"
        with self.assertRaises(sc.ContinuityDependencyError) as caught:
            sc.resolve_edges(hero)
        self.assertEqual(caught.exception.code, "E_VISUAL_DEPENDENCY_SCOPE")
        self.assertIn("action:<id>", caught.exception.message)
        cycle = self.scenes()
        cycle[2]["visual_dependencies"] = [{"shot": 1, "depends_on": [
            {"source": {"job_id": "S01", "shot": 2}, "inherit": ["blocking"]}]}]
        with self.assertRaises(sc.ContinuityDependencyError) as caught:
            sc.topological_order(sc.collect_nodes(cycle), sc.resolve_edges(cycle))
        self.assertEqual(caught.exception.code, "E_VISUAL_DEPENDENCY_CYCLE")
        self.assertEqual(caught.exception.message, "视觉依赖成环：S01-shot02 -> S03-shot01 -> S01-shot02")
        errors = sc.compiled_errors(cycle)
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("E_VISUAL_DEPENDENCY_CYCLE: 视觉依赖成环"))

    def test_t09_t10_future_action_moment_blocked_but_flashback_allowed(self):
        future = [{"id": "S01", "prompt": "detailed_description:\n[Shot 1] a\n", "action_previsualization": {"status": "required", "reason": "complex_weapon_combat", "moments": [
            {"id": "A01", "shot": 1, "scene_time": 1.0, "depends_on": [{"moment_id": "A02", "inherit": ["pose"]}]},
            {"id": "A02", "shot": 1, "scene_time": 2.0}]}}]
        with self.assertRaises(sc.ContinuityDependencyError) as caught:
            sc.resolve_edges(future)
        self.assertEqual(caught.exception.code, "E_VISUAL_DEPENDENCY_SCOPE")
        self.assertIn("未来时刻", caught.exception.message)
        # A cross-Shot edge is a production dependency: story time may run either way.
        same_time = copy.deepcopy(future)
        same_time[0]["action_previsualization"]["moments"][0]["scene_time"] = 2.0
        self.assertEqual(len(sc.resolve_edges(same_time)), 1)

    def test_cross_shot_declaration_needs_a_dimension_and_rejects_self(self):
        scenes = self.scenes()
        scenes[0]["visual_dependencies"][0]["depends_on"][0]["inherit"] = []
        with self.assertRaises(sc.ContinuityDependencyError) as caught:
            sc.resolve_edges(scenes)
        self.assertEqual(caught.exception.code, "E_VISUAL_DEPENDENCY_SCOPE")
        self.assertIn("至少写一个继承维度", caught.exception.message)
        scenes = self.scenes()
        scenes[0]["visual_dependencies"][0]["depends_on"][0]["source"] = {"job_id": "S01", "shot": 2}
        with self.assertRaises(sc.ContinuityDependencyError) as caught:
            sc.resolve_edges(scenes)
        self.assertEqual(caught.exception.code, "E_VISUAL_DEPENDENCY_SCOPE")
        self.assertIn("依赖自己", caught.exception.message)
        scenes = self.scenes()
        scenes[0]["visual_dependencies"][0]["depends_on"][0]["inherit"] = ["identity"]
        with self.assertRaises(sc.ContinuityDependencyError) as caught:
            sc.resolve_edges(scenes)
        self.assertIn("identity", caught.exception.message)

    def test_t11_only_declared_dimensions_are_inherited_and_events_win(self):
        common = dict(node_kind="shot", node_is_entry=True, same_scene=True)
        # T11: a new camera that inherits only blocking never borrows the upstream framing.
        effective, dropped, _ = sc.filter_inherit(["blocking"], **common)
        self.assertEqual((effective, dropped), (["blocking"], []))
        # Shot-level instant dimensions reach only the entry node of an action Shot ...
        effective, dropped, _ = sc.filter_inherit(["pose", "blocking", "camera", "damage"], node_kind="action",
                                                   node_is_entry=False, same_scene=True, via="shot")
        self.assertEqual(effective, ["damage"])
        self.assertEqual([(d["dim"], d["reason"]) for d in dropped],
                         [("pose", "shot_level_instant"), ("blocking", "shot_level_instant"),
                          ("camera", "shot_level_instant")])
        # ... while the same Shot's entry node and a moment-level declaration keep them.
        self.assertEqual(sc.filter_inherit(["pose"], node_kind="action", node_is_entry=True,
                                           same_scene=True, via="shot")[0], ["pose"])
        self.assertEqual(sc.filter_inherit(["pose"], node_kind="action", node_is_entry=False,
                                           same_scene=True, via="moment")[0], ["pose"])
        # A still from another Scene lends pose/camera only.
        effective, dropped, _ = sc.filter_inherit(["pose", "camera", "blocking", "damage", "equipment"],
                                                  node_kind="shot", node_is_entry=True, same_scene=False)
        self.assertEqual(effective, ["pose", "camera"])
        self.assertEqual([d["reason"] for d in dropped], ["cross_scene"] * 3)
        # An upstream still never reverts a prop / injury the timeline changed in between.
        before = {"props": [{"asset_id": "sword", "holder": "C1", "location": "hand", "state": "gripped"}],
                  "characters": [{"character_id": "C1", "appearance_state_asset_ids": []}]}
        after = {"props": [{"asset_id": "sword", "holder": None, "location": "ground", "state": "dropped"}],
                 "characters": [{"character_id": "C1", "appearance_state_asset_ids": ["AST-INJURY"]}]}
        effective, dropped, checked = sc.filter_inherit(
            ["equipment", "damage", "environment", "pose"], node_kind="shot", node_is_entry=True,
            same_scene=True, node_state=after, source_state=before)
        self.assertEqual((effective, checked), (["environment", "pose"], True))
        self.assertEqual([(d["dim"], d["reason"]) for d in dropped],
                         [("equipment", "state_changed"), ("damage", "state_changed")])
        # Without a comparable timeline nothing is dropped silently; it is reported as unchecked.
        self.assertEqual(sc.filter_inherit(["equipment"], node_kind="shot", node_is_entry=True,
                                           same_scene=True)[2], False)

    def test_render_fingerprint_covers_every_execution_fact(self):
        base = {"prompt": "a", "inputs": [{"index": 1, "sha256": "x"}], "seed": 336, "aspect_ratio": "9:16",
                "count": None, "engine": {"files": {"cli": "1"}}}
        first = sc.render_fingerprint(base)
        self.assertTrue(first.startswith("sha256:"))
        self.assertEqual(first, sc.render_fingerprint(dict(reversed(list(base.items())))))   # key order is irrelevant
        for change in ({"seed": 337}, {"aspect_ratio": "1:1"}, {"count": 2},
                       {"inputs": [{"index": 1, "sha256": "y"}]}, {"prompt": "b"},
                       {"engine": {"files": {"cli": "2"}}}):
            self.assertNotEqual(first, sc.render_fingerprint({**base, **change}), change)
        with mock.patch.object(sc, "COMPILER_VERSION", "storyboard-continuity/2"):
            self.assertNotEqual(first, sc.render_fingerprint(base))


if __name__ == "__main__":
    unittest.main()
