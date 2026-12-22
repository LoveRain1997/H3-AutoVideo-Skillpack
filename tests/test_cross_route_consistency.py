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
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import artifact_compiler as ac
import engine_request_evidence as ere
import entry_preparation as ep
import expand_workflow_image_slots as expand
import storyboard_continuity as sc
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


if __name__ == "__main__":
    unittest.main()