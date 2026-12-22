"""Route-specific state semantics through the real Dance and Drama compilers.

The global consistency suite protects route-neutral state facts. These tests run
the actual route compilers/adapters: Dance compiles storyboard + composition into
a segment plan; Drama compiles a plan into per-Job contexts; engine adapters must
report a slot-capacity shortage instead of silently dropping required dimensions.
"""
import copy
import json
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
            s["shots"] = [dict(s["shots"][0], id=f"SEG0{i}-SH01", motion_refs=[f"M0{i}"],
                               start_state=entry, end_state=exit_)]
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
        states = [(s["handoff_in"], s["handoff_out"]) for s in plan["segments"]]
        return states, reqs

    def _compile_drama(self, root):
        plan = json.loads((ROOT / "examples/drama/drama-plan.example.json").read_text(encoding="utf-8"))
        write_json(root / "task/drama/drama-plan.json", plan)
        result = ac.compile_target(root, "drama")
        self.assertEqual(result["status"], "COMPILED", result.get("issues"))
        states = []
        for jid in ("S01", "S02", "S03"):
            context = json.loads((root / f"task/generation/contexts/{jid}.json").read_text(encoding="utf-8"))
            states.append((context["handoff_in"].get("state_id"), context["handoff_out"].get("state_id")))
        _, _, jobs = ep.plan_jobs(root, "drama")
        reqs = ep.seam_requirements(jobs, [], {})
        return states, reqs

    def test_same_state_chain_survives_both_real_compilers_and_both_require_state_input(self):
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            dance_states, dance_reqs = self._compile_dance(Path(d1))
            drama_states, drama_reqs = self._compile_drama(Path(d2))
        self.assertEqual(dance_states, list(self.STATES))
        self.assertEqual(drama_states, list(self.STATES))
        self.assertEqual(dance_states, drama_states)
        for left, right in zip(dance_states, dance_states[1:]):
            self.assertEqual(left[1], right[0])
        # Both real plans expose the new-angle seam as a work-state seam needing a real carrier.
        self.assertEqual(dance_reqs["seg02"][3]["level"], "state")
        self.assertEqual(drama_reqs["s02"][3]["level"], "state")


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


if __name__ == "__main__":
    unittest.main()