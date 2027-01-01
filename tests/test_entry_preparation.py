"""Focused product-contract tests, no artistic keyword checks."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import entry_preparation as ep


class EntryPreparationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "task").mkdir()
        (self.root / "project.manifest.json").write_text(json.dumps({"entry_preparation_required": True}))

    def tearDown(self):
        self.tmp.cleanup()

    def plan(self, entry=None):
        seg = {"id": "SEG01", "shots": [{}]}
        if entry is not None:
            seg["entry_preparation"] = entry
        (self.root / "task/storyboard.json").write_text(json.dumps({"segments": [seg]}))

    def test_coverage_and_legacy(self):
        self.plan()
        self.assertTrue(ep.design_errors(self.root, "dance", "design_only"))
        (self.root / "project.manifest.json").write_text("{}")
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))

    def test_optional_entry_does_not_disable_continuity_bindings(self):
        (self.root / "project.manifest.json").write_text("{}")
        units = [{"id": "SEG01", "shots": [{"id": "SEG01-SH01"}]},
                 {"id": "SEG02", "shots": [{"id": "SEG02-SH01", "continued_from": "SEG01-SH01"}]}]
        path = self.root / "task/storyboard.json"
        path.write_text(json.dumps({"segments": units}))
        project = {"scenes": [{"id": s["id"]} for s in units]}
        self.assertTrue(ep.design_errors(self.root, "dance", "design_only"))
        self.assertTrue(ep.binding_errors(self.root, "dance", project))
        del units[1]["shots"][0]["continued_from"]
        path.write_text(json.dumps({"segments": units}))
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        self.assertFalse(ep.binding_errors(self.root, "dance", project))

    def test_reuse_and_inline(self):
        self.plan({"method": "reuse_reference", "source_fit": "compatible",
                   "reason": "user description", "target_state": "opening pose"})
        self.assertFalse(ep.design_errors(self.root, "dance", "build"))
        self.plan({"method": "inline_recomposition", "source_fit": "mismatch",
                   "reason": "viewpoint", "target_state": "high angle"})
        self.assertTrue(ep.binding_errors(self.root, "dance",
                        {"scenes": [{"id": "SEG01", "first_frame": "original.png"}]}))

    def test_derived_gate_and_real_order(self):
        entry = {"method": "derived_keyframe", "source_fit": "mismatch",
                 "reason": "geometry", "target_state": "new camera",
                 "derived": {"original_file": "original.png", "prompt_file": "image.md",
                             "image_file": "entry.png", "image_recipe": "qwen i2i"}}
        self.plan(entry)
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        self.assertTrue(ep.design_errors(self.root, "dance", "build"))
        # Minimal valid file signatures for deterministic tests; no visual claim.
        (self.root / "original.png").write_bytes(bytes.fromhex("89504e470d0a1a0a") + b"original")
        (self.root / "entry.png").write_bytes(bytes.fromhex("89504e470d0a1a0a") + b"derived")
        (self.root / "image.md").write_text("static image prompt")
        entry["derived"]["materialization"] = ep.fingerprint(self.root, entry)
        self.plan(entry)
        good = {"scenes": [{"id": "SEG01", "ref_files": ["entry.png", "original.png"]}]}
        self.assertFalse(ep.binding_errors(self.root, "dance", good))
        good["scenes"][0]["ref_files"].reverse()
        self.assertFalse(ep.binding_errors(self.root, "dance", good))
        good["scenes"][0]["ref_files"] = ["original.png"]
        self.assertTrue(ep.binding_errors(self.root, "dance", good))
        (self.root / "image.md").write_text("changed prompt")
        self.assertTrue(ep.design_errors(self.root, "dance", "build"))

    def reference_map(self, per_segment):
        (self.root / "task/reference-map.json").write_text(json.dumps({"per_segment": per_segment}))

    def config(self, scenes):
        (self.root / "task/build-config.json").write_text(json.dumps({"scenes": scenes}))

    def two_segment_plan(self, entry):
        opening = {"method": "reuse_reference", "source_fit": "compatible",
                   "reason": "opening pose", "target_state": "standing, weight on both feet"}
        self.plan()
        (self.root / "task/storyboard.json").write_text(json.dumps({"segments": [
            {"id": "SEG01", "shots": [{}], "entry_preparation": opening},
            {"id": "SEG02", "shots": [{}], "entry_preparation": entry}]}))

    def test_seam_requirement_comes_from_the_design_not_the_entry_method(self):
        opening = {"method": "reuse_reference", "source_fit": "compatible",
                   "reason": "opening pose", "target_state": "standing"}
        entry = {"method": "reuse_reference", "source_fit": "compatible",
                 "reason": "cut to a new angle", "target_state": "weight on the left leg",
                 "boundary_tradeoff": {"previous_job": "SEG01", "intent": "new_angle",
                                       "preserve": "world and costume", "change": "shoulder close-up"}}
        static = {"scenes": [{"id": "SEG01", "ref_files": ["person.png"]},
                             {"id": "SEG02", "ref_files": ["person.png"]}]}
        frame = {"file": "runtime_refs/SEG02_SEG01_1.png", "type": "generated_video_frame",
                 "status": "pending", "source_job": "SEG01", "capture": {"mode": "start"},
                 "authority": ["body_pose"], "required": True}
        resolution = {"segments": {"SEG02": {"references": [{"file": "person.png"}]}}}
        decisions = {"boundaries": [{"from": "SEG01", "to": "SEG02", "addguide": {
            "decision": "unsupported", "reason": "no guide"}, "transition": {
            "decision": "not_use", "type": "normal_reference", "reason": "adjacent phrase",
            "camera_relation": "new_angle", "continuity_reference": ["previous_early_frames"]}}]}
        transition = decisions["boundaries"][0]["transition"]
        path = self.root / "task/creative_decisions.json"

        def plan(second_entry, shots=None):
            (self.root / "task/storyboard.json").write_text(json.dumps({"segments": [
                {"id": "SEG01", "shots": [{}], "entry_preparation": opening},
                {"id": "SEG02", "shots": shots or [{}], "entry_preparation": second_entry}]}))

        def design():
            return ep.design_errors(self.root, "dance", "design_only")

        def bound():
            return ep.binding_errors(self.root, "dance", static, resolution=resolution)

        plan(entry)
        path.write_text(json.dumps(decisions))
        # Explicit media continuity_reference demands real prior state input regardless
        # of entry_preparation.method or optional boundary_tradeoff.
        errors = design()
        self.assertTrue(any("继承前序媒体/状态" in e for e in errors), errors)
        self.assertIn("当前镜头声明依赖前序连续画面", errors[0])
        self.assertTrue(any("继承前序媒体/状态" in e for e in bound()))
        # Which frame of SEG01 carries it is the director's choice.
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG01", "authority": ["body_pose"]}]}})
        self.assertFalse(design())
        # Another unit's frame leaves the seam with SEG01 uncarried.
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG09", "authority": ["body_pose"]}]}})
        self.assertTrue(any("继承前序媒体/状态" in e for e in design()))
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG01", "authority": ["body_pose"]}]}})
        resolution["segments"]["SEG02"]["references"].append(frame)
        self.assertTrue(any("继承前序媒体/状态" in e for e in bound()))
        static["scenes"][1]["ref_files"].append(frame["file"])
        self.assertFalse(bound())
        # hard_cut with explicit previous_early_frames still inherits real media;
        # plain hard_cut (even with visual_consistency_ref text handoff) is an independent edit.
        transition.update(type="hard_cut", camera_relation="reset")
        path.write_text(json.dumps(decisions))
        static["scenes"][1]["ref_files"].remove(frame["file"])
        resolution["segments"]["SEG02"]["references"].remove(frame)
        self.reference_map({})
        errors = design()
        self.assertTrue(any("继承前序媒体/状态" in e for e in errors), errors)
        transition["continuity_reference"] = ["visual_consistency_ref"]
        path.write_text(json.dumps(decisions))
        self.assertFalse(design())  # hard_cut reuse_reference needs no prior media input
        # Explicit continuity_reference=["none"] breaks the seam.
        transition["continuity_reference"] = ["none"]
        path.write_text(json.dumps(decisions))
        self.assertFalse(design())
        self.assertFalse(bound())
        plan({**entry, "method": "inherit_state"})
        errors = design()
        self.assertEqual(len(errors), 1)
        self.assertIn("不承接任何前序内容", errors[0])
        # Explicit inherit_state on a hard cut still requires a real carrier when media exists.
        transition["continuity_reference"] = ["visual_consistency_ref"]
        path.write_text(json.dumps(decisions))
        errors = design()
        self.assertEqual(len(errors), 1)
        self.assertIn("inherit_state 显式声明继承前序状态", errors[0])
        # The same shot continued across units needs real continuity, not a soft frame.
        transition.update(type="normal_reference", camera_relation="continue",
                          continuity_reference=["visual_consistency_ref"])
        path.write_text(json.dumps(decisions))
        plan(entry, shots=[{"continued_from": "SEG01-SH01"}])
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG01", "authority": ["body_pose"]}]}})
        errors = design()
        self.assertEqual(len(errors), 1)
        self.assertIn("同一镜头跨单元连续", errors[0])
        self.config({"SEG02": {"overrides": {"addguide": True, "video_ref": "segments/SEG01.mp4"}}})
        self.assertFalse(design())
        # With no design statement at all, inherit_state still has to mean what it says.
        path.unlink()
        self.config({})
        self.reference_map({})
        plan({**entry, "method": "inherit_state"})
        errors = design()
        self.assertEqual(len(errors), 1)
        self.assertIn("inherit_state 显式声明继承前序状态", errors[0])
        # A registered temporal keyframe may be the carrier, but the compiled input must bind it.
        (self.root / "task/reference-map.json").write_text(json.dumps({
            "references": [{"asset_id": "k1", "keyframe_control": "native_keyframe",
                            "file": "entry.png", "temporal_role": "opening_keyframe"}]}))
        self.assertFalse(design())
        self.assertTrue(any("inherit_state 显式声明继承前序状态" in e for e in bound()))
        static["scenes"][1]["pins"] = "0"
        self.assertTrue(bound())               # a generic pin string is not a source
        static["scenes"][1]["first_frame"] = "entry.png"
        resolution["segments"]["SEG02"]["references"].append(
            {"file": "entry.png", "keyframe_control": "native_keyframe",
             "temporal_role": "opening_keyframe", "keyframe_order": 1, "source_job": "SEG01"})
        self.assertFalse(bound())

    def test_non_adjacent_state_source_and_hard_cut_semantics(self):
        entry = {"method": "inherit_state", "source_fit": "compatible",
                 "reason": "resume the same performance state", "target_state": "left leg support"}
        opening = {"method": "reuse_reference", "source_fit": "compatible",
                   "reason": "opening", "target_state": "standing"}
        segments = [
            {"id": "SEG01", "shots": [{"id": "SEG01-SH01"}], "entry_preparation": opening},
            {"id": "SEG02", "shots": [{}], "entry_preparation": entry},
            {"id": "SEG03", "shots": [{}], "entry_preparation": entry},
        ]
        boundaries = {"boundaries": [
            {"from": "SEG01", "to": "SEG02", "transition": {
                "type": "normal_reference", "camera_relation": "new_angle",
                "continuity_reference": ["visual_consistency_ref"]}},
            {"from": "SEG01", "to": "SEG03", "transition": {
                "type": "hard_cut", "camera_relation": "reset",
                "continuity_reference": ["previous_early_frames"]}},
        ]}
        (self.root / "task/storyboard.json").write_text(json.dumps({"segments": segments}))
        (self.root / "task/creative_decisions.json").write_text(json.dumps(boundaries))
        # SEG03 declares previous_early_frames across a hard cut; state lives in SEG01.
        ref = {"source_job": "SEG01", "capture": {"mode": "end"}, "authority": ["body_pose"],
               "required": True}
        self.reference_map({"SEG02": {"runtime_refs": [ref]}, "SEG03": {"runtime_refs": [ref]}})
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        # Removing SEG03's real state input fails the explicit media seam.
        self.reference_map({"SEG02": {"runtime_refs": [ref]}})
        errors = ep.design_errors(self.root, "dance", "design_only")
        self.assertTrue(any("继承前序媒体/状态" in e and "不必是紧邻上一段" in e for e in errors), errors)
        # A generic first_frame or pin string is not a previous-output state carrier.
        self.reference_map({"SEG02": {"runtime_refs": [ref]}, "SEG03": {"runtime_refs": [ref]}})
        static = {"scenes": [{"id": "SEG01"}, {"id": "SEG02", "ref_files": ["person.png"]},
                             {"id": "SEG03", "ref_files": ["person.png"], "first_frame": "opening.png",
                              "pins": "0"}]}
        resolution = {"segments": {"SEG02": {"references": []}, "SEG03": {"references": []}}}
        self.assertTrue(ep.binding_errors(self.root, "dance", static, resolution=resolution))
        # A real native start pin from the named source satisfies a same-shot seam.
        segments[2]["shots"] = [{"continued_from": "SEG01-SH01"}]
        boundaries["boundaries"][1]["transition"].update(
            type="normal_reference", continuity_reference=["visual_consistency_ref"])
        (self.root / "task/storyboard.json").write_text(json.dumps({"segments": segments}))
        (self.root / "task/creative_decisions.json").write_text(json.dumps(boundaries))
        pin = {"source_job": "SEG01", "capture": {"mode": "end"}, "authority": ["body_pose"],
               "required": True, "pin_start": True, "inherit_camera": True,
               "type": "generated_video_frame", "file": "runtime_refs/SEG03_SEG01_pin.png"}
        self.reference_map({"SEG02": {"runtime_refs": [ref]}, "SEG03": {"runtime_refs": [pin]}})
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        frame = {"source_job": "SEG01", "capture": {"mode": "end"}, "authority": ["body_pose"],
                 "required": True, "type": "generated_video_frame", "file": "runtime_refs/SEG02_SEG01.png"}
        static["scenes"][1] = {"id": "SEG02", "ref_files": ["person.png", frame["file"]]}
        resolution["segments"]["SEG02"]["references"] = [frame]
        static["scenes"][2] = {"id": "SEG03", "ref_files": ["person.png", pin["file"]], "pins": "none,0"}
        resolution["segments"]["SEG03"]["references"] = [pin]
        self.assertFalse(ep.binding_errors(self.root, "dance", static, resolution=resolution))
        resolution["segments"]["SEG03"]["references"] = [{**pin, "source_job": "SEG02"}]
        self.assertTrue(ep.binding_errors(self.root, "dance", static, resolution=resolution))
        # Ordinary hard_cut without explicit media/state inheritance needs no prior carrier.
        segments[1]["entry_preparation"] = opening
        segments[2]["shots"] = [{}]
        segments[2]["entry_preparation"] = {"method": "reuse_reference", "source_fit": "compatible"}
        boundaries["boundaries"][1]["transition"].update(
            type="hard_cut", camera_relation="reset", continuity_reference=["visual_consistency_ref"])
        (self.root / "task/storyboard.json").write_text(json.dumps({"segments": segments}))
        (self.root / "task/creative_decisions.json").write_text(json.dumps(boundaries))
        self.reference_map({})
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))

    def test_declared_continuity_reference_must_be_bound(self):
        entry = {"method": "reuse_reference", "source_fit": "compatible",
                 "reason": "cut to a new angle", "target_state": "weight on the left leg",
                 "boundary_tradeoff": {"previous_job": "SEG01", "intent": "new_angle",
                                       "preserve": "world and costume", "change": "shoulder close-up"}}
        decisions = {"boundaries": [{"from": "SEG01", "to": "SEG02", "addguide": {
            "decision": "unsupported", "reason": "no guide"}, "transition": {
            "decision": "not_use", "type": "normal_reference", "reason": "adjacent phrase",
            "camera_relation": "new_angle",
            "continuity_reference": ["visual_consistency_ref", "previous_early_frames"]}}]}
        path = self.root / "task/creative_decisions.json"
        static = {"scenes": [{"id": "SEG01", "ref_files": ["person.png"]},
                             {"id": "SEG02", "ref_files": ["person.png"]}]}
        frame = {"file": "runtime_refs/SEG02_SEG01_1.png", "type": "generated_video_frame",
                 "status": "pending", "source_job": "SEG01", "capture": {"mode": "start"},
                 "authority": ["body_pose"], "required": True}
        resolution = {"segments": {"SEG02": {"references": [
            {"file": "person.png", "picture_label": "<Picture 1>"}, frame]}}}
        self.two_segment_plan(entry)
        path.write_text(json.dumps(decisions))
        errors = ep.design_errors(self.root, "dance", "design_only")
        self.assertEqual(len(errors), 2)      # the seam itself, and the reference it names
        self.assertTrue(any("SEG02: continuity_reference=previous_early_frames names SEG01" in e for e in errors))
        self.assertTrue(ep.binding_errors(self.root, "dance", static, resolution=resolution))
        # Another unit's frames do not satisfy a decision about SEG01.
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG01", "authority": ["body_pose"]}]}})
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        static["scenes"][1]["ref_files"].append(frame["file"])
        resolution["segments"]["SEG02"]["references"][1]["source_job"] = "SEG03"
        self.assertTrue(ep.binding_errors(self.root, "dance", static, resolution=resolution))
        resolution["segments"]["SEG02"]["references"][1]["source_job"] = "SEG01"
        self.assertFalse(ep.binding_errors(self.root, "dance", static, resolution=resolution))
        # A guide-video decision needs a wired guide from the named source.
        transition = decisions["boundaries"][0]["transition"]
        transition["continuity_reference"] = ["workflow_guide_video"]
        path.write_text(json.dumps(decisions))
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG01", "authority": ["body_pose"]}]}})
        self.assertEqual(len(ep.design_errors(self.root, "dance", "design_only")), 1)
        self.config({"SEG02": {"overrides": {"addguide": True, "video_ref": "segments/SEG03.mp4"}}})
        self.assertEqual(len(ep.design_errors(self.root, "dance", "design_only")), 1)
        self.config({"SEG02": {"overrides": {"addguide": True, "video_ref": "segments/SEG01.mp4"}}})
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        static["scenes"][1]["addguide"] = True
        static["scenes"][1]["video_ref"] = "segments/SEG01.mp4"
        self.assertFalse(ep.binding_errors(self.root, "dance", static, resolution=resolution))
        # A designed state break uses the existing explicit marker, not transition.type=hard_cut.
        transition.update(type="hard_cut", camera_relation="reset", continuity_reference=["none"])
        path.write_text(json.dumps(decisions))
        self.reference_map({})
        self.config({})
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        # A hard cut that still carries the previous state is coherent, not contradictory.
        transition.update(continuity_reference=["visual_consistency_ref", "previous_early_frames"])
        path.write_text(json.dumps(decisions))
        self.assertEqual(len(ep.design_errors(self.root, "dance", "design_only")), 2)
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG01", "authority": ["body_pose"]}]}})
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))

    def test_temporal_keyframe_carrier_is_scoped_and_bound(self):
        opening = {"method": "reuse_reference", "source_fit": "compatible",
                   "reason": "opening", "target_state": "standing"}
        inherited = {"method": "inherit_state", "source_fit": "compatible",
                     "reason": "continue the performance", "target_state": "left leg support"}
        segments = [
            {"id": "SEG01", "shots": [{}], "entry_preparation": opening},
            {"id": "SEG02", "shots": [{}], "entry_preparation": inherited},
            {"id": "SEG03", "shots": [{}], "entry_preparation": inherited},
        ]
        (self.root / "task/storyboard.json").write_text(json.dumps({"segments": segments}))
        (self.root / "task/creative_decisions.json").write_text(json.dumps({"boundaries": [
            {"from": "SEG01", "to": "SEG02", "transition": {
                "type": "normal_reference", "camera_relation": "new_angle",
                "continuity_reference": ["visual_consistency_ref"]}},
            {"from": "SEG02", "to": "SEG03", "transition": {
                "type": "hard_cut", "camera_relation": "reset",
                "continuity_reference": ["visual_consistency_ref"]}},
        ]}))
        ref = {"source_job": "SEG01", "authority": ["body_pose"], "required": True}

        def write_assets(assets, runtime=True):
            (self.root / "task/reference-map.json").write_text(json.dumps({
                "per_segment": {"SEG02": {"runtime_refs": [ref]}} if runtime else {},
                "assets": assets}))

        keyframe = {"label": "<Picture 1>", "source": "state.png", "asset_id": "k1",
                    "role": "pose_structure", "controls": ["pose"], "preserve": ["pose"],
                    "forbid": ["identity redesign"], "scope": "SEG02", "temporal_role": "start",
                    "keyframe_order": 1, "time_position": 0,
                    "keyframe_control": "native_keyframe"}
        write_assets([{**keyframe, "effective_scope": ["job:SEG02"]}])
        errors = ep.design_errors(self.root, "dance", "design_only")
        self.assertEqual(len(errors), 1)
        self.assertIn("SEG03", errors[0])      # SEG02's keyframe is not SEG03's state
        write_assets([{**keyframe, "effective_scope": ["job:SEG03"]}], runtime=False)
        errors = ep.design_errors(self.root, "dance", "design_only")
        self.assertEqual(len(errors), 1)
        self.assertIn("SEG02", errors[0])
        # An action storyboard is a montage reference, never a state keyframe.
        storyboard = {**keyframe, "role": "action_storyboard", "effective_scope": ["job:SEG03"]}
        write_assets([storyboard])
        errors = ep.design_errors(self.root, "dance", "design_only")
        self.assertEqual(len(errors), 1)
        self.assertIn("SEG03", errors[0])
        write_assets([{**keyframe, "effective_scope": ["job:SEG03"]}])
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        # Compiled binding: the keyframe must be consumed by this unit, including frame_conditions.
        frame = {"file": "runtime_refs/SEG02_SEG01.png", "type": "generated_video_frame",
                 "source_job": "SEG01", "authority": ["body_pose"], "required": True}
        static = {"scenes": [
            {"id": "SEG01", "ref_files": ["person.png"]},
            {"id": "SEG02", "ref_files": ["person.png", frame["file"]]},
            {"id": "SEG03", "first_frame": "state.png"}]}
        resolution = {"segments": {
            "SEG02": {"references": [frame]},
            "SEG03": {"frame_conditions": [{"file": "state.png", "temporal_role": "start",
                                             "keyframe_control": "native_keyframe"}]}}}
        self.assertFalse(ep.binding_errors(self.root, "dance", static, resolution=resolution))
        resolution["segments"]["SEG03"]["frame_conditions"] = [
            {"file": "state.png", "keyframe_control": "native_keyframe"}]
        self.assertTrue(ep.binding_errors(self.root, "dance", static, resolution=resolution))

    def test_formal_state_asset_carries_state_without_previous_clip(self):
        entry = {"method": "inherit_state", "source_fit": "compatible",
                 "reason": "resume the injured state", "target_state": "same injury"}
        self.two_segment_plan(entry)
        (self.root / "task/creative_decisions.json").write_text(json.dumps({"boundaries": [
            {"from": "SEG01", "to": "SEG02", "transition": {
                "type": "hard_cut", "camera_relation": "reset",
                "continuity_reference": ["visual_consistency_ref"]}}]}))
        asset = {"label": "<Picture 1>", "source": "state.png", "asset_id": "AST-1",
                 "role": "identity_costume", "controls": ["costume"], "preserve": ["wound"],
                 "forbid": ["healed"], "scope": "SEG02", "state_key": "injured",
                 "effective_scope": ["job:SEG02"]}

        def write(scope):
            (self.root / "task/reference-map.json").write_text(json.dumps({
                "per_segment": {}, "assets": [{**asset, "effective_scope": [scope]}]}))

        write("job:SEG02")
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        write("job:SEG01")
        errors = ep.design_errors(self.root, "dance", "design_only")
        self.assertEqual(len(errors), 1)
        self.assertIn("SEG02", errors[0])
        # A formal state asset only counts when the compiled unit really consumes it.
        write("job:SEG02")
        static = {"scenes": [{"id": "SEG01", "ref_files": ["person.png"]},
                             {"id": "SEG02", "ref_files": ["state.png"]}]}
        resolution = {"segments": {"SEG02": {"references": [
            {"file": "state.png", "state_key": "injured"}]}}}
        self.assertFalse(ep.binding_errors(self.root, "dance", static, resolution=resolution))
        resolution["segments"]["SEG02"]["references"] = [{"file": "state.png"}]
        self.assertTrue(ep.binding_errors(self.root, "dance", static, resolution=resolution))

    def test_drama_job_not_internal_shot(self):
        p = self.root / "task/drama"
        p.mkdir()
        job = {"job_id": "J01", "shot_refs": ["S01", "S02"], "h3_mode": "Ref2VA",
               "entry_preparation": {"method": "inherit_state", "source_fit": "compatible",
                                     "reason": "continuity", "target_state": "same pose"}}
        (p / "drama-plan.json").write_text(json.dumps({"scenes": [{"jobs": [job]}]}))
        self.assertFalse(ep.design_errors(self.root, "drama", "design_only"))

    def test_boundary_tradeoff_optional_but_checked_for_contradictions(self):
        opening = {"method": "inline_recomposition", "source_fit": "mismatch",
                   "reason": "opening camera", "target_state": "high angle"}
        continuation = {"method": "inherit_state", "source_fit": "compatible",
                        "reason": "continue music and movement", "target_state": "right foot support"}
        first = {"id": "SEG01", "shots": [{}], "entry_preparation": opening}
        second = {"id": "SEG02", "shots": [{}], "entry_preparation": continuation}
        path = self.root / "task/storyboard.json"
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG01", "authority": ["body_pose"]}]}})
        def check():
            path.write_text(json.dumps({"segments": [first, second]}))
            return ep.design_errors(self.root, "dance", "design_only")
        self.assertFalse(check())
        continuation["method"] = "inline_recomposition"
        self.assertFalse(check())  # boundary_tradeoff is optional rationale, never mandatory
        continuation["boundary_tradeoff"] = {"previous_job": "SEG01", "intent": "match_cut",
                                              "preserve": "right foot support and beat",
                                              "change": "hand close-up"}
        self.assertFalse(check())
        # Present tradeoff still validates predecessor pointer and same-shot contradictions.
        continuation["boundary_tradeoff"]["previous_job"] = "SEG99"
        self.assertTrue(check())
        continuation["boundary_tradeoff"]["previous_job"] = "SEG01"
        second["shots"][0]["continued_from"] = "SEG01-SH01"
        self.assertTrue(check())
        # Removing boundary_tradeoff never bypasses real same-shot media mechanism checks.
        continuation.pop("boundary_tradeoff")
        continuation["method"] = "inherit_state"
        errors = check()
        self.assertEqual(len(errors), 1)
        self.assertIn("同一镜头跨单元连续", errors[0])
        self.assertIn("当前镜头声明依赖前序连续画面", errors[0])
        self.config({"SEG02": {"overrides": {"addguide": True, "video_ref": "segments/SEG01.mp4"}}})
        self.assertFalse(check())

    def test_drama_later_derived_same_shot_is_allowed_with_preserving_intent(self):
        previous = {"job_id": "J01", "entry_preparation": {
            "method": "reuse_reference", "source_fit": "compatible",
            "reason": "opening", "target_state": "lying with eyes closed"}}
        entry = {"method": "derived_keyframe", "source_fit": "mismatch",
                 "reason": "reconstruct same handoff", "target_state": "still eyes closed",
                 "derived": {"original_file": "original.png", "prompt_file": "image.md",
                             "image_file": "entry.png", "image_recipe": "qwen i2i"}}
        job = {"job_id": "J02", "continuity_mode": "same_shot_continuation",
               "h3_mode": "Ref2VA", "entry_preparation": entry}
        p = self.root / "task/drama"
        p.mkdir()
        def check():
            (p / "drama-plan.json").write_text(json.dumps({"scenes": [{"jobs": [previous, job]}]}))
            return ep.design_errors(self.root, "drama", "design_only")
        self.assertFalse(check())  # derived_keyframe needs target_state, not reason/boundary_tradeoff
        entry["boundary_tradeoff"] = {"previous_job": "J01", "intent": "preserve_motion",
                                       "preserve": "eyes closed, camera and body",
                                       "change": "none; reconstruct exact planned seam"}
        self.assertFalse(check())
        entry["boundary_tradeoff"]["intent"] = "intentional_discontinuity"
        self.assertTrue(check())  # optional tradeoff contradicting same_shot_continuation
        job["continuity_mode"] = "same_scene_new_angle"
        self.assertTrue(check())  # contradicting same_scene_new_angle
        entry["boundary_tradeoff"]["intent"] = "new_angle"
        self.assertFalse(check())
        job["continuity_mode"] = "time_jump"
        entry["boundary_tradeoff"]["intent"] = "intentional_discontinuity"
        self.assertFalse(check())
        # target_state is still required specifically for derived_keyframe.
        saved_target = entry.pop("target_state")
        self.assertTrue(check())
        entry["target_state"] = saved_target

    def test_boundary_tradeoff_change_invalidates_derived_receipt(self):
        entry = {"target_state": "match pose", "derived": {
            "original_file": "original.png", "prompt_file": "image.md", "image_file": "entry.png"},
            "boundary_tradeoff": {"previous_job": "SEG01", "intent": "match_cut",
                                  "preserve": "right foot", "change": "camera"}}
        for name in ("original.png", "entry.png"):
            (self.root / name).write_bytes(bytes.fromhex("89504e470d0a1a0a") + name.encode())
        (self.root / "image.md").write_text("static image prompt")
        before = ep.fingerprint(self.root, entry)
        entry["boundary_tradeoff"]["preserve"] = "left foot"
        self.assertNotEqual(before, ep.fingerprint(self.root, entry))

    def test_subject_definition_parses_duplicate_free(self):
        from h3_rules import syntax
        body = ("subject_definitions:\n<Subject 1>: The woman on the left.\n"
                "<Subject 2>\nThe woman on the right.\n"
                "detailed_description:\n[Shot 1]\n<Subject 2> is looking toward <Subject 1>.")
        parsed = syntax.parse_subjects(body)
        self.assertEqual(set(parsed.definitions), {1, 2})
        self.assertFalse(parsed.duplicates)
        self.assertFalse(parsed.undefined_refs)

    def test_mixed_action_and_cut_clocks(self):
        from h3_rules import craft
        folder = self.root / "prompts"
        folder.mkdir()
        (folder / "seg01.md").write_text(
            "## H3 BODY\nsubject_definitions:\n<Subject 1>: Woman.\n"
            "detailed_description:\n[Shot 1]\n0.01s: Opening state.\n"
            "[Shot 2] At 00:03.500, cut.\n", encoding="utf-8")
        report = craft.Report()
        craft.audit(self.root, folder, report)
        self.assertFalse(report.errors)

    def test_tela_distinct_guides_not_silently_concatenated(self):
        import importlib.util
        path = Path(__file__).resolve().parents[1] / "runner" / "run_all.py"
        spec = importlib.util.spec_from_file_location("_entry_test_runner", path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        self.assertEqual(mod.tela_guide_binding_count("slots", 2, 4, "0.5.4"), 2)
        with self.assertRaises(ValueError):
            mod.tela_guide_binding_count("slots", 2, 4, "0.4.31")
        with self.assertRaises(ValueError):
            mod.tela_guide_binding_count("slots", 2, 1, "0.5.4")
        self.assertEqual(mod.tela_guide_binding_count("concat", 2, 1, "0.4.31"), 1)
        authored = "Follow <Video 2> for the next gesture and <Video 1> for the opening."
        self.assertFalse(mod.guide_label_errors(authored, 2))
        self.assertTrue(mod.guide_label_errors(authored, 1))
        self.assertFalse(mod.guide_label_errors("Use <Video 1> as a continuous guide.", 1))
        self.assertFalse(mod.guide_label_errors("A still moment.", 1))

    def test_continue_camera_claims_need_real_mechanism_and_cannot_follow_none(self):
        opening = {"method": "reuse_reference", "source_fit": "compatible",
                   "reason": "opening pose", "target_state": "standing"}
        entry = {"method": "reuse_reference", "source_fit": "compatible",
                 "reason": "new phrase", "target_state": "step forward"}
        self.plan()
        (self.root / "task/storyboard.json").write_text(json.dumps({"segments": [
            {"id": "SEG01", "shots": [{}], "entry_preparation": opening},
            {"id": "SEG02", "shots": [{}], "entry_preparation": entry}]}))
        path = self.root / "task/creative_decisions.json"

        def use_transition(transition):
            path.write_text(json.dumps({"boundaries": [
                {"from": "SEG01", "to": "SEG02", "transition": transition}]}))
            return ep.design_errors(self.root, "dance", "design_only")

        # camera_relation=continue claims the camera continues, so a soft state ref is not enough.
        errors = use_transition({"type": "normal_reference", "camera_relation": "continue",
                                 "continuity_reference": ["visual_consistency_ref"]})
        self.assertTrue(any("同一镜头跨单元连续" in e for e in errors), errors)
        errors = use_transition({"type": "normal_reference", "camera_relation": "continue",
                                 "continuity_reference": ["none"]})
        self.assertTrue(any("conflicts with camera_relation=continue" in e for e in errors), errors)
        # An independent seam uses a standard transition relation instead.
        errors = use_transition({"type": "hard_cut", "camera_relation": "new_angle",
                                 "continuity_reference": ["none"]})
        self.assertFalse(any("continue" in e or "same shot" in e for e in errors), errors)

    def test_creative_schema_trajectory_and_short_prose(self):
        import jsonschema
        repo = Path(__file__).resolve().parents[1]
        sb = json.loads((repo / "dance-quality-system/schemas/storyboard.v1.schema.json").read_text(encoding="utf-8"))
        camera = sb["$defs"]["camera"]
        # A trajectory has its own timing; no redundant legacy movement/trigger.
        authored = {"viewpoint": "俯拍", "trajectory": [
            {"at": 0.0, "behavior": "静止", "end_framing": "脸"},
            {"at": 1.2, "behavior": "推进", "trigger_note": "抬眼", "end_framing": "近景"}]}
        jsonschema.Draft202012Validator(camera).validate(authored)
        legacy = {"viewpoint": "正面", "movement": None, "position": "高处",
                  "geometry": "远距", "path": "固定", "end_position": "全身"}
        jsonschema.Draft202012Validator(camera).validate(legacy)
        legacy["trigger_ref"] = "M01"
        self.assertFalse(jsonschema.Draft202012Validator(camera).is_valid(legacy))
        comp = json.loads((repo / "dance-quality-system/schemas/dance-composition.schema.json").read_text(encoding="utf-8"))
        self.assertNotIn("creative_contract", comp.get("$defs", {}))
        self.assertNotIn("creative_contract", comp["properties"]["work"]["properties"])
        jsonschema.Draft202012Validator(comp["properties"]["work"]["properties"]["music"]).validate(
            {"file": "", "beat_verified": False, "beats_per_phrase": 7})

    def test_entry_reason_and_target_state_optional_except_derived(self):
        import hashlib
        minimal = {"method": "reuse_reference", "source_fit": "compatible"}
        self.two_segment_plan(minimal)
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        # reason present but non-string is still structurally invalid
        self.two_segment_plan({**minimal, "reason": 123})
        self.assertTrue(ep.design_errors(self.root, "dance", "design_only"))
        # Drama minimal plan also needs no reason / target_state / boundary_tradeoff
        p = self.root / "task/drama"
        p.mkdir()
        (p / "drama-plan.json").write_text(json.dumps({"scenes": [{"jobs": [
            {"job_id": "J01", "entry_preparation": minimal}]}]}))
        self.assertFalse(ep.design_errors(self.root, "drama", "design_only"))
        # fingerprint tolerates absent target_state and hashes empty string safely
        saved = self.root / "entry.png"
        saved.write_bytes(bytes.fromhex("89504e470d0a1a0a") + b"img")
        (self.root / "original.png").write_bytes(bytes.fromhex("89504e470d0a1a0a") + b"orig")
        (self.root / "image.md").write_text("prompt")
        dk = {"method": "derived_keyframe", "source_fit": "compatible",
              "derived": {"original_file": "original.png", "prompt_file": "image.md",
                          "image_file": "entry.png", "image_recipe": "i2i"}}
        fp = ep.fingerprint(self.root, dk)
        self.assertEqual(fp["target_state_sha256"], hashlib.sha256(b"").hexdigest())
        self.two_segment_plan(dk)
        self.assertTrue(ep.design_errors(self.root, "dance", "design_only"))

    def test_boundaries_from_storyboard_without_creative_decisions(self):
        opening = {"method": "reuse_reference", "source_fit": "compatible"}
        second = {"method": "reuse_reference", "source_fit": "compatible"}
        segments = [
            {"id": "SEG01", "shots": [{"id": "SEG01-SH01"}], "entry_preparation": opening},
            {"id": "SEG02", "shots": [{"id": "SEG02-SH01", "transition_kind": "hard_cut",
                                       "start_state": "角色仍站在同一位置，光线不变"}],
             "entry_preparation": second},
        ]
        (self.root / "task/storyboard.json").write_text(json.dumps({"segments": segments}))
        # No task/creative_decisions.json at all: plan transition_kind still governs.
        self.assertFalse((self.root / "task/creative_decisions.json").exists())
        rows = ep._boundaries(self.root)
        self.assertTrue(rows)
        req = ep.seam_requirement({"shots": segments[1]["shots"]}, rows[0], {})
        self.assertIsNone(req["level"])
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        # creative_decisions.json rows act as overrides on top of plan facts
        override = {"boundaries": [{"from": "SEG01", "to": "SEG02", "transition": {
            "type": "normal_reference", "camera_relation": "continue"}}]}
        (self.root / "task/creative_decisions.json").write_text(json.dumps(override))
        merged = ep._boundaries(self.root)
        self.assertTrue(any(r.get("camera_relation") == "continue" or
                            (r.get("transition") or {}).get("camera_relation") == "continue"
                            for r in merged if r.get("to") == "SEG02"))
        errors = ep.design_errors(self.root, "dance", "design_only")
        self.assertTrue(any("当前镜头声明依赖前序连续画面" in e for e in errors), errors)
        # Top-level transitions list and continued_from also work without creative_decisions.json
        (self.root / "task/creative_decisions.json").unlink()
        segments[1]["shots"] = [{"id": "SEG02-SH01", "continued_from": "SEG01-SH01"}]
        (self.root / "task/storyboard.json").write_text(json.dumps({"segments": segments}))
        errors = ep.design_errors(self.root, "dance", "design_only")
        self.assertTrue(any("同一镜头跨单元连续" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
