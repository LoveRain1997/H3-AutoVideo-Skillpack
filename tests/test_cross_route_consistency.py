"""Route-specific state semantics through the real Dance and Drama compilers.

The global consistency suite protects route-neutral state facts. These tests run
the actual route compilers/adapters: Dance compiles storyboard + composition into
a segment plan; Drama compiles a plan into per-Job contexts; engine adapters must
report a slot-capacity shortage instead of silently dropping required dimensions.
"""
import copy
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import analyze_workflow
import artifact_compiler as ac
import drama_binding as binding
import drama_state as ds
import engine_request_evidence as ere
import entry_preparation as ep
import expand_workflow_image_slots as expand
import storyboard_continuity as sc
from runner import run_all as runner
from execution_test_support import scaffold_dance_project, write_json


class DanceDramaCompiledStateTests(unittest.TestCase):
    STATES = (("ST-01", "ST-03"), ("ST-03", "ST-04"), ("ST-04", "ST-06"))

    def _compile_dance(self, root):
        comp, sb = scaffold_dance_project(root)
        comp_base, sb_base = comp["segments"][0], sb["segments"][0]
        comp["segments"], sb["segments"] = [], []
        for i, (entry, exit_) in enumerate(self.STATES, 1):
            c = copy.deepcopy(comp_base)
            c["id"] = f"SEG0{i}"
            c["motions"][0]["id"] = f"M0{i}"
            c["motions"][0]["expansion"]["state"].update(in_id=entry, out_id=exit_)
            s = copy.deepcopy(sb_base)
            s["id"] = f"SEG0{i}"
            s["seconds"] = c["seconds"]
            s["shots"] = [dict(s["shots"][0], id=f"SEG0{i}-SH01", start=0.0,
                               end=float(c["seconds"]), motion_refs=[f"M0{i}"])]
            # Execution contract declares the new-angle seam; textual art state no longer drives it.
            s["jobs"] = [{"id": f"SEG0{i}-J01", "shots": [f"SEG0{i}-SH01"],
                          **({"continuity_mode": "same_scene_new_angle"} if i == 2 else {})}]
            comp["segments"].append(c)
            sb["segments"].append(s)
        write_json(root / "task/dance-composition.json", comp)
        write_json(root / "task/storyboard.json", sb)
        (root / "task/audio").mkdir(parents=True)
        files = [f"task/audio/seg0{i}.mp3" for i in (1, 2, 3)]
        for name in files:
            (root / name).write_bytes(b"audio")
        write_json(root / "task/cuts_manifest.json", {"segments": [{"audio_file": f} for f in files]})
        result = ac.compile_target(root, "dance")
        self.assertEqual(result["status"], "COMPILED", result.get("issues"))
        plan = json.loads((root / "task/segment-plan.json").read_text(encoding="utf-8"))
        _, _, jobs = ep.plan_jobs(root, "dance")
        reqs = ep.seam_requirements(jobs, [], {})
        return plan, reqs

    def _compile_drama(self, root):
        plan = json.loads((ROOT / "tests/fixtures/drama-plan.legacy.json").read_text(encoding="utf-8"))
        write_json(root / "task/drama/drama-plan.json", plan)
        result = ac.compile_target(root, "drama")
        self.assertEqual(result["status"], "COMPILED", result.get("issues"))
        states = []
        for jid in ("S01", "S02", "S03"):
            context = json.loads((root / f"task/generation/contexts/{jid}.json").read_text(encoding="utf-8"))
            self.assertNotIn("handoff_in", context)
            self.assertNotIn("handoff_out", context)
            states.append((context["continuity_mode"],
                           (context.get("continuity_anchor") or {}).get("method")))
        _, _, jobs = ep.plan_jobs(root, "drama")
        reqs = ep.seam_requirements(jobs, [], {})
        return states, reqs

    def test_same_state_chain_survives_both_real_compilers_and_both_require_state_input(self):
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            dance_plan, dance_reqs = self._compile_dance(Path(d1))
            drama_states, drama_reqs = self._compile_drama(Path(d2))
        # Drama contexts carry only real execution continuity choices; never projected text state.
        self.assertEqual(drama_states, [
            ("scene_opening", None),
            ("same_scene_new_angle", "runtime_ref"),
            ("same_shot_continuation", "runtime_ref"),
        ])
        # Dance execution plan no longer duplicates art handoff prose or choreography summaries.
        for legacy in ("handoff_in", "handoff_out", "choreography_summary", "camera_summary"):
            self.assertNotIn(legacy, dance_plan["segments"][0])
        # Both routes still classify the new-angle seam as needing a real state carrier.
        dance_seg02 = next(v for k, v in dance_reqs.items() if k.startswith("seg02"))
        self.assertEqual(dance_seg02[3]["level"], "state")
        self.assertEqual(drama_reqs["s02"][3]["level"], "state")

    def test_v2_manuscript_first_compilation_preserves_time_range_strategy_and_prompt_prose(self):
        import dance_jobs
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "task").mkdir(parents=True)
            (root / "prompts").mkdir()
            sb = {
                "schema": "storyboard/v2", "singing": "none",
                "segments": [{
                    "id": "SEG01", "seconds": 18.0,
                    "shots": [
                        {"id": "SEG01-SH01", "start": 0.0, "end": 3.5},
                        {"id": "SEG01-SH02", "start": 3.5, "end": 18.0,
                         "generation_strategy": {"mode": "ref2va"}},
                    ],
                }],
            }
            sb_bytes = json.dumps(sb, ensure_ascii=False).encode("utf-8")
            (root / "task/storyboard.json").write_bytes(sb_bytes)
            (root / "task/director-manuscript.md").write_text(
                "月光长镜头下她从阴影走向街道，不需要任何表格或章节格式。", encoding="utf-8")
            prose = "The dancer moves from shadow into moonlight in one unbroken breath."
            p_bytes = f"## H3 BODY\n{prose}\n".encode("utf-8")
            (root / "prompts/seg01.md").write_bytes(p_bytes)
            self.assertFalse((root / "task/dance-composition.json").exists())
            result = ac.compile_target(root, "dance")
            self.assertEqual(result["status"], "COMPILED", result.get("issues"))
            self.assertEqual((root / "task/storyboard.json").read_bytes(), sb_bytes)
            self.assertEqual((root / "prompts/seg01.md").read_bytes(), p_bytes)
            plan = json.loads((root / "task/segment-plan.json").read_text(encoding="utf-8"))
            seg0 = plan["segments"][0]
            self.assertEqual(seg0["seconds"], 18.0)
            self.assertEqual(seg0["shots"], 2)
            self.assertEqual(seg0.get("generation_strategy"), {"mode": "ref2va"})

        single_sb = {"schema": "storyboard/v2", "singing": "none", "segments": [
            {"id": "SEG01", "seconds": 18.0, "shots": [{"id": "SEG01-SH01", "start": 0.0, "end": 18.0}]}]}
        jobs = dance_jobs.jobs_for_storyboard(single_sb)
        self.assertEqual(len(jobs), 1)
        self.assertEqual((jobs[0]["start"], jobs[0]["end"]), (0.0, 18.0))


class EngineSlotCapacityTests(unittest.TestCase):
    def test_required_state_dimensions_are_not_silently_dropped_for_one_slot(self):
        effective, dropped, _ = sc.filter_inherit(
            ["pose", "equipment", "environment"], node_kind="shot", node_is_entry=True, same_scene=True)
        self.assertEqual(effective, ["pose", "equipment", "environment"])
        self.assertEqual(dropped, [])

        graph = {
            "1": {"class_type": "LoadImage", "inputs": {"image": "pose.png"}},
            "2": {"class_type": "MiniMaxH3ReferenceToVideo",
                  "inputs": {"ref_images.ref_image_0": ["1", 0]}},
            "3": {"class_type": "SaveVideo", "inputs": {"images": ["2", 0]}},
        }
        vm = {"video_output": {"node": "3"}, "image_input_slots": [{"node": "1", "field": "image"}]}
        budget = ere.picture_budget(graph, "comfyui", vm, len(effective))
        self.assertEqual((budget["selected"], budget["capacity"], budget["state"]), (3, 1, "overflow"))
        advice = expand.expansion_advice(graph, "comfyui", 3, 1)
        self.assertIn("widen the workflow by 2 slot(s)", advice)
        self.assertIn("dropping a continuity input to fit is not a fix", advice)

        tela_graph = {
            "1": {"class_type": "LoadImage", "inputs": {"image": "pose.png"}},
            "2": {"class_type": "TelaVideo", "inputs": {"ref_image_0": ["1", 0]}},
        }
        tela = ere.picture_budget(tela_graph, "tela", {"video_output": {"node": "2"}}, 3)
        self.assertEqual((tela["selected"], tela["capacity"], tela["state"]), (3, 1, "overflow"))
        tela_advice = expand.expansion_advice(tela_graph, "tela", 3, 1)
        self.assertIn("template with more image slots", tela_advice)
        self.assertIn("dropping a continuity input to fit is not a fix", tela_advice)


class ExpandedWorkflowClosedLoopTests(unittest.TestCase):
    PROMPT = "reviewed state continuity prompt"
    REFS = ["reference/identity.png", "reference/pose.png", "reference/damage.png"]

    def _one_slot_h3_graph(self):
        return {
            "1": {"class_type": "LoadImage", "inputs": {"image": "person.png"}},
            "2": {"class_type": "MiniMaxH3ReferenceToVideo",
                  "inputs": {"ref_images.ref_image_0": ["1", 0], "prompt": ["4", 0]}},
            "3": {"class_type": "SaveVideo", "inputs": {"video": ["2", 0], "save_output": True}},
            "4": {"class_type": "CR Prompt Text", "inputs": {"prompt": self.PROMPT}},
        }

    def test_expansion_rediscovery_and_injection_keep_every_required_input(self):
        base = self._one_slot_h3_graph()
        single_mapping = {"video_output": {"node": "3"}, "prompt": {"node": "4", "field": "prompt"},
                          "image_input": {"node": "1", "field": "image"}}
        self.assertEqual(ere.picture_budget(base, "comfyui", single_mapping, 3)["state"], "overflow")
        with self.assertRaises(RuntimeError) as raised:
            runner.render(base, single_mapping, prompt=self.PROMPT, refs=self.REFS)
        self.assertIn("只有单参考槽", str(raised.exception))

        expanded, added = expand.expand_workflow(base, 2)
        self.assertEqual(added, 2)
        self.assertEqual(expand.wired_slots(expanded)[1], [0, 1, 2])

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            workflow_path = root / "workflow.expanded.api.json"
            workflow_path.write_text(json.dumps(expanded, ensure_ascii=False, indent=2), encoding="utf-8")
            report = analyze_workflow.intake(workflow_path, root / "intake")
            self.assertEqual(report["outputs"]["video"]["node_id"], "3")
            self.assertTrue(report["inputs"]["image"]["available"])
            self.assertEqual(len(report["inputs"]["image"]["slots"]), 3)
            self.assertIn("image_input_slots", " ".join(report["review_required"]))

            discovered = {str(slot["node"]) for slot in report["inputs"]["image"]["slots"]}
            loader_by_index = [expanded["2"]["inputs"][f"ref_images.ref_image_{i}"][0] for i in range(3)]
            self.assertEqual(discovered, set(loader_by_index))
            mapping = {
                "video_output": report["video_map_draft"]["video_output"],
                "prompt": report["video_map_draft"]["prompt"],
                "image_input_slots": [
                    {"node": loader, "field": "image", "match": Path(ref).name}
                    for loader, ref in zip(loader_by_index, self.REFS)
                ],
            }
            rendered = runner.render(expanded, mapping, prompt=self.PROMPT, refs=self.REFS)
            self.assertEqual(rendered["1"]["inputs"]["image"], self.REFS[0])
            for loader, ref in zip(loader_by_index, self.REFS):
                self.assertEqual(rendered[loader]["inputs"]["image"], ref)
            self.assertEqual(ere.cf_binding_errors(rendered, mapping, self.PROMPT, self.REFS), [])
            self.assertEqual(ere.picture_budget(rendered, "comfyui", mapping, len(self.REFS)),
                             {"selected": 3, "capacity": 3, "state": "fits"})

    def test_tela_placeholder_slot_shortage_fails_instead_of_dropping_refs(self):
        one = {"1": {"class_type": "TelaVideo", "inputs": {"ref_image_0": "", "prompt": ""}}}
        mapping = {"video_output": {"node": "1"}, "prompt": {"node": "1", "field": "prompt"},
                   "image_input": {"node": "1", "placeholder_field": "ref_image_{i}", "start_index": 0}}
        with self.assertRaises(RuntimeError) as raised:
            runner.render(one, mapping, prompt=self.PROMPT, refs=self.REFS)
        self.assertIn("占位槽只有 1 个", str(raised.exception))
        self.assertIn("静默丢弃", str(raised.exception))

        three = {"1": {"class_type": "TelaVideo", "inputs": {
            f"ref_image_{i}": "" for i in range(3)} | {"prompt": ""}}}
        rendered = runner.render(three, mapping, prompt=self.PROMPT, refs=self.REFS)
        self.assertEqual([rendered["1"]["inputs"][f"ref_image_{i}"] for i in range(3)], self.REFS)
        self.assertEqual(ere.picture_budget(rendered, "tela", mapping, len(self.REFS))["state"], "fits")


class CompiledExecutionStateTests(unittest.TestCase):
    """Compiled contexts carry execution facts and actual asset bindings.

    They never project pose/position prose into handoffs or claim that matching
    JSON text between independent Jobs inherits pixels.
    """

    @staticmethod
    def _base_plan():
        return json.loads((ROOT / "tests/fixtures/drama-plan.legacy.json").read_text(encoding="utf-8"))

    @staticmethod
    def _set_base_appearance(plan):
        for scene in plan["scenes"]:
            for row in scene["blocking"]["state_timeline"]:
                for character in row["characters"]:
                    suffix = character["character_id"].split("-")[-1]
                    character["appearance_state_asset_ids"] = [f"AST-{suffix}-BASE"]

    def _compile(self, plan):
        self.assertEqual(
            [], [e for scene in plan["scenes"] for e in ds.state_errors(scene)],
            "test plan must be valid before checking compiler output")
        assets = {}
        for scene in plan["scenes"]:
            for row in scene["blocking"]["state_timeline"]:
                for character in row["characters"]:
                    for asset_id in character.get("appearance_state_asset_ids") or []:
                        if asset_id.startswith("AST-"):
                            assets.setdefault(asset_id, {
                                "asset_id": asset_id,
                                "owner_id": character["character_id"],
                                "status": "active",
                                "asset_type": "character_state",
                                "state_key": asset_id,
                                "approval": {"status": "approved"},
                            })
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        plan["asset_registry_ref"] = "asset-registry.json"
        write_json(root / "asset-registry.json", {"assets": list(assets.values())})
        write_json(root / "task/drama/drama-plan.json", plan)
        result = ac.compile_target(root, "drama")
        self.assertEqual(result["status"], "COMPILED", result.get("issues"))
        contexts = {}
        for scene in plan["scenes"]:
            for job in scene["jobs"]:
                jid = job["job_id"]
                contexts[jid] = json.loads(
                    (root / f"task/generation/contexts/{jid}.json").read_text(encoding="utf-8"))
        return root, contexts

    def test_context_contains_execution_facts_not_projected_state_handoffs(self):
        plan = self._base_plan()
        self._set_base_appearance(plan)
        _, contexts = self._compile(plan)
        self.assertEqual(set(contexts), {"S01", "S02", "S03"})
        for context in contexts.values():
            for legacy in ("handoff_in", "handoff_out", "prop_states",
                           "appearance_continuity_warnings", "acceptance"):
                self.assertNotIn(legacy, context)
            self.assertEqual(context["appearance_state_errors"], [])
            text = json.dumps(context["world_state_intervals"], ensure_ascii=False)
            for prose_key in ("position", "pose", "orientation", "support", "gaze", "holder"):
                self.assertNotIn(f'"{prose_key}"', text)
        self.assertEqual({row["asset_ids"][0] for row in contexts["S01"]["appearance_state"]},
                         {"AST-A-BASE", "AST-B-BASE"})

    def test_matching_text_state_does_not_create_continuity_seam(self):
        plan = {
            "scenes": [{
                "scene_id": "SC01",
                "blocking": {"state_timeline": [
                    {"state_id": "ST-01", "at": 0, "characters": [
                        {"character_id": "A", "appearance_state_asset_ids": []}], "props": []},
                    {"state_id": "ST-02", "at": 2, "characters": [
                        {"character_id": "A", "appearance_state_asset_ids": []}], "props": []}]},
                "shots": [{"shot_id": "SH1", "scene_start": 0, "scene_end": 2},
                          {"shot_id": "SH2", "scene_start": 2, "scene_end": 4}],
                "jobs": [
                    {"job_id": "J1", "shot_refs": ["SH1"], "scene_time_range": [0, 2],
                     "duration_seconds": 2, "continuity_mode": "scene_opening"},
                    {"job_id": "J2", "shot_refs": ["SH2"], "scene_time_range": [2, 4],
                     "duration_seconds": 2, "continuity_mode": "time_jump"}],
            }],
        }
        self.assertEqual(ds.state_errors(plan["scenes"][0]), [])
        self.assertEqual(ds.seam_requirements(plan), {})

    def test_state_asset_binding_errors_come_from_registry_not_text_transitions(self):
        plan = self._base_plan()
        self._set_base_appearance(plan)
        scene = plan["scenes"][0]
        scene["blocking"]["state_timeline"][0]["characters"][0]["appearance_state_asset_ids"] = [
            "AST-A-UNKNOWN"]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        write_json(root / "asset-registry.json", {"assets": []})
        plan["asset_registry_ref"] = "asset-registry.json"
        write_json(root / "task/drama/drama-plan.json", plan)
        result = ac.compile_target(root, "drama")
        self.assertEqual(result["status"], "COMPILED", result.get("issues"))
        context = json.loads(
            (root / "task/generation/contexts/S01.json").read_text(encoding="utf-8"))
        self.assertIn("VISUAL_STATE_ASSET_MISSING",
                      json.dumps(context["appearance_state_errors"], ensure_ascii=False))

    def test_previous_video_frame_is_only_declared_state_reference_not_identity_or_background(self):
        plan = self._base_plan()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "task").mkdir()
        write_json(root / "task/drama/drama-plan.json", plan)
        for name in ("1.png", "2.png", "3.png"):
            (root / name).write_bytes(b"fixture")
        doc = {
            "assets": [
                {"source": "1.png", "label": "<Picture 1>", "character_id": "",
                 "role": "world_scene", "effective_scope": ["全片"]},
                {"source": "2.png", "label": "<Picture 2>", "character_id": "CHAR-A",
                 "role": "identity_costume", "effective_scope": ["全片"]},
                {"source": "3.png", "label": "<Picture 3>", "character_id": "CHAR-B",
                 "role": "identity_costume", "effective_scope": ["全片"]},
            ],
            "per_segment": {
                "S02": {"runtime_refs": [{
                    "source_job": "S01",
                    "source_type": "generated_video_frame",
                    "capture": {"mode": "end"},
                    "authority": ["body_pose"],
                    "inherit_camera": False,
                }]},
            },
        }
        write_json(root / "task/reference-map.json", doc)
        slots, errors = binding.preview(root, plan)
        self.assertFalse(errors)
        rows = slots["S02"]
        runtime = [row for row in rows if row.get("type") == "generated_video_frame"]
        self.assertEqual(len(runtime), 1)
        frame = runtime[0]
        self.assertEqual(frame["source_job"], "S01")
        self.assertEqual(frame["authority"], ["body_pose"])
        self.assertFalse(frame.get("inherit_camera"))
        self.assertEqual(frame["status"], "pending")
        self.assertNotIn(frame["file"], ("1.png", "2.png", "3.png"))
        self.assertNotIn(frame.get("role"), ("identity_costume", "world_scene"))
        self.assertIn("1.png", [row.get("file") for row in rows])
        self.assertIn("2.png", [row.get("file") for row in rows])
        self.assertFalse([row for row in slots.get("S03", [])
                          if row.get("type") == "generated_video_frame"])

        requirement = ds.seam_requirements(plan)["S02"]
        scene = {"ref_files": [row["file"] for row in rows]}
        good = dict(frame, required=True, input_slot="10.inputs.image")
        self.assertEqual(ds.binding_errors(requirement, scene, rows + [good], [], "comfyui", compiled=True), [])
        bad = dict(good, inherit_camera=True)
        self.assertTrue(ds.binding_errors(requirement, scene, rows + [bad], [], "comfyui", compiled=True))


if __name__ == "__main__":
    unittest.main()