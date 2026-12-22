"""Global work-consistency facts, independent of entry_preparation and engines.

These tests protect cross-shot/cross-scene facts directly on the pure state and
dependency modules: identity authority stays with static references, lasting
state follows the authored timeline, and a stale still cannot overwrite it.
No model, bridge, ComfyUI node, Tela window or first-frame method is involved.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import drama_state as ds
import storyboard_continuity as sc


class PerformanceAndWorldStateFacts(unittest.TestCase):
    def test_identity_and_costume_never_inherit_from_an_upstream_still(self):
        scenes = [{"id": "S01", "shots": 2, "visual_dependencies": [{
            "shot": 2, "depends_on": [{
                "source": {"job_id": "S01", "shot": 1},
                "inherit": ["pose", "blocking", "damage"]}]}]}]
        edges = sc.resolve_edges(scenes)
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["inherit"], ["pose", "blocking", "damage"])
        self.assertEqual(sc.downstream(["S01-shot01"], edges), {"S01-shot01", "S01-shot02"})
        self.assertNotIn("identity", sc.INHERIT_DIMS)
        self.assertNotIn("costume", sc.INHERIT_DIMS)

        bad = [{"id": "S01", "shots": 2, "visual_dependencies": [{
            "shot": 2, "depends_on": [{
                "source": {"job_id": "S01", "shot": 1},
                "inherit": ["identity"]}]}]}]
        edges, errors = sc.resolve_edges(bad, strict=False)
        self.assertEqual(edges, [])
        self.assertTrue(any("E_VISUAL_DEPENDENCY_SCOPE" in e for e in errors))

    def test_state_change_drops_stale_damage_blocking_and_props_but_keeps_pose(self):
        source = {
            "characters": [{"character_id": "C1", "appearance_state_asset_ids": ["STATE-healthy"],
                            "position": "frame_left"}],
            "props": [{"asset_id": "sword", "holder": "C1", "location": "hand", "state": "sheathed"}],
        }
        node = {
            "characters": [{"character_id": "C1", "appearance_state_asset_ids": ["STATE-injured"],
                            "position": "frame_center"}],
            "props": [{"asset_id": "sword", "holder": "C1", "location": "hand", "state": "drawn"}],
        }
        effective, dropped, checked = sc.filter_inherit(
            ["pose", "damage", "blocking", "equipment"], node_kind="shot",
            node_is_entry=True, same_scene=True, node_state=node, source_state=source)
        self.assertTrue(checked)
        self.assertEqual(effective, ["pose"])
        reasons = {row["dim"]: row["reason"] for row in dropped}
        self.assertEqual(reasons, {"damage": sc.DROP_STATE_CHANGED,
                                   "blocking": sc.DROP_STATE_CHANGED,
                                   "equipment": sc.DROP_STATE_CHANGED})

        # Same declared state: lasting dimensions may be inherited.
        effective, dropped, checked = sc.filter_inherit(
            ["damage", "blocking", "equipment"], node_kind="shot",
            node_is_entry=True, same_scene=True, node_state=source, source_state=source)
        self.assertTrue(checked)
        self.assertEqual(effective, ["damage", "blocking", "equipment"])
        self.assertEqual(dropped, [])

    def test_cross_scene_still_cannot_import_persistent_state(self):
        effective, dropped, _ = sc.filter_inherit(
            ["pose", "camera", "damage", "equipment", "environment"],
            node_kind="shot", node_is_entry=True, same_scene=False)
        self.assertEqual(effective, ["pose", "camera"])
        self.assertEqual({r["dim"] for r in dropped}, {"damage", "equipment", "environment"})
        self.assertTrue(all(r["reason"] == sc.DROP_CROSS_SCENE for r in dropped))

    def test_regenerating_one_still_only_reaches_declared_dependents(self):
        scenes = [
            {"id": "S01", "shots": 1},
            {"id": "S02", "shots": 1, "visual_dependencies": [{
                "shot": 1, "depends_on": [{
                    "source": {"job_id": "S01", "shot": 1}, "inherit": ["environment"]}]}]},
            {"id": "S03", "shots": 1, "visual_dependencies": [{
                "shot": 1, "depends_on": [{
                    "source": {"job_id": "S02", "shot": 1}, "inherit": ["pose"]}]}]},
            {"id": "S04", "shots": 1},
        ]
        edges = sc.resolve_edges(scenes)
        self.assertEqual(sc.downstream(["S01-shot01"], edges),
                         {"S01-shot01", "S02-shot01", "S03-shot01"})
        self.assertEqual(sc.downstream(["S02-shot01"], edges), {"S02-shot01", "S03-shot01"})
        self.assertEqual(sc.downstream(["S04-shot01"], edges), {"S04-shot01"})


class SceneStateTimelineFacts(unittest.TestCase):
    def test_injury_persists_across_jobs_and_boundary_handoff(self):
        rows = [
            {"at": 0, "state_id": "ST1",
             "characters": [{"character_id": "C1", "appearance_state_asset_ids": ["STATE-healthy"],
                             "position": "left"}], "props": []},
            {"at": 2, "state_id": "ST2", "event_refs": ["E1"],
             "characters": [{"character_id": "C1", "appearance_state_asset_ids": ["STATE-injured"],
                             "position": "left"}], "props": []},
        ]
        scene = {"blocking": {"state_timeline": rows},
                 "jobs": [{"scene_time_range": [0, 4]}, {"scene_time_range": [4, 8]}]}
        self.assertEqual(ds.state_at(scene, 1)["state_id"], "ST1")
        self.assertEqual(ds.state_at(scene, 6)["state_id"], "ST2")
        segments = ds.job_world_state(scene, 0, 8)
        self.assertEqual([(s["start"], s["end"], s["state_id"]) for s in segments],
                         [(0, 2, "ST1"), (2, 8, "ST2")])
        job = {"scene_time_range": [4, 8], "handoff_in": {}, "handoff_out": {}}
        handoff = ds.projected_handoff(scene, job, "handoff_in")
        self.assertEqual(handoff["state_id"], "ST2")
        self.assertEqual(handoff["characters"][0]["appearance_state_asset_ids"], ["STATE-injured"])

    def test_off_screen_intermediate_job_does_not_heal_persistent_injury(self):
        rows = [
            {"at": 0, "state_id": "ST1",
             "characters": [{"character_id": "C1", "appearance_state_asset_ids": ["STATE-healthy"],
                             "position": "left"},
                            {"character_id": "C2", "appearance_state_asset_ids": [], "position": "right"}],
             "props": []},
            {"at": 3, "state_id": "ST2", "event_refs": ["E_injury"],
             "characters": [{"character_id": "C1", "appearance_state_asset_ids": ["STATE-injured"],
                             "position": "left"},
                            {"character_id": "C2", "appearance_state_asset_ids": [], "position": "right"}],
             "props": []},
        ]
        jobs = [
            {"job_id": "S01", "scene_time_range": [0, 4], "handoff_in": {}, "handoff_out": {}},
            {"job_id": "S02", "scene_time_range": [4, 8], "handoff_in": {}, "handoff_out": {}},
            {"job_id": "S03", "scene_time_range": [8, 12], "handoff_in": {}, "handoff_out": {}},
        ]
        scene = {"blocking": {"state_timeline": rows}, "jobs": jobs}
        # S02 frames only C2; C1's injury is off-screen there, not healed.
        self.assertEqual(ds.state_at(scene, 3.5)["state_id"], "ST2")
        self.assertEqual(ds.state_at(scene, 6.0)["state_id"], "ST2")
        self.assertEqual(ds.state_at(scene, 10.0)["state_id"], "ST2")
        self.assertEqual([(w["state_id"], w["start"], w["end"]) for w in ds.job_world_state(scene, 8, 12)],
                         [("ST2", 0, 4)])
        handoff = ds.projected_handoff(scene, jobs[2], "handoff_in")
        self.assertEqual(handoff["state_id"], "ST2")
        c1 = next(c for c in handoff["characters"] if c["character_id"] == "C1")
        self.assertEqual(c1["appearance_state_asset_ids"], ["STATE-injured"])


class CrossEngineStateContractFacts(unittest.TestCase):
    requirement = {"anchor": {"method": "runtime_ref"}, "source_job": "J01",
                   "mode": "same_scene_new_angle", "shot_refs": ["SH01"]}

    def frame(self, **extra):
        return {"type": "generated_video_frame", "source_job": "J01", "required": True,
                "authority": ["body_pose"], "input_slot": "58.inputs.image",
                "file": "runtime/J01.png", **extra}

    def test_same_state_requirement_is_judged_the_same_on_both_engines(self):
        scene = {"ref_files": ["runtime/J01.png"]}
        for engine in ("comfyui", "tela"):
            self.assertEqual(ds.binding_errors(self.requirement, scene, [self.frame()], [],
                                               engine, compiled=True), [], engine)
            missing_authority = self.frame(authority=[])
            self.assertTrue(ds.binding_errors(self.requirement, scene, [missing_authority], [],
                                              engine, compiled=True), engine)

    def test_engine_specific_continuation_is_accepted_only_where_it_really_exists(self):
        native = {"anchor": {"method": "native_start"}, "source_job": "J01",
                  "mode": "same_shot_continuation", "shot_refs": ["SH01"]}
        frame = self.frame(pin_start=True, inherit_camera=True, capture={"mode": "end"})
        scene = {"ref_files": ["runtime/J01.png"], "pins": "0"}
        self.assertEqual(ds.binding_errors(native, scene, [frame], [], "tela", compiled=True), [])
        self.assertTrue(ds.binding_errors(native, scene, [frame], [], "comfyui", compiled=True))


if __name__ == "__main__":
    unittest.main()