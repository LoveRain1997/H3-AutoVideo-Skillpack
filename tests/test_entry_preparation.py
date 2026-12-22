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
                 "status": "pending", "source_job": "SEG01", "capture": {"mode": "start"}}
        resolution = {"segments": {"SEG02": {"references": [{"file": "person.png"}]}}}
        decisions = {"boundaries": [{"from": "SEG01", "to": "SEG02", "addguide": {
            "decision": "unsupported", "reason": "no guide"}, "transition": {
            "decision": "not_use", "type": "normal_reference", "reason": "adjacent phrase",
            "camera_relation": "new_angle", "continuity_reference": ["visual_consistency_ref"]}}]}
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
        # The design continues the dance across the seam. Rebuilt entry, trade-off
        # recorded, nothing carried: the shortcut the entry method used to allow.
        errors = design()
        self.assertEqual(len(errors), 1)
        self.assertIn("the design continues the previous unit across this seam", errors[0])
        self.assertIn("Changing entry_preparation.method or recording boundary_tradeoff does not remove", errors[0])
        self.assertTrue(any("across this seam" in e for e in bound()))
        # Which frame of SEG01 carries it is the director's choice.
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG01", "capture": {"mode": "start"}}]}})
        self.assertFalse(design())
        # Another unit's frame leaves the seam with SEG01 uncarried.
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG09", "capture": {"mode": "end"}}]}})
        self.assertEqual(len(design()), 1)
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG01", "capture": {"mode": "start"}}]}})
        resolution["segments"]["SEG02"]["references"].append(frame)
        self.assertTrue(any("across this seam" in e for e in bound()))
        static["scenes"][1]["ref_files"].append(frame["file"])
        self.assertFalse(bound())
        # A designed break carries nothing, whatever the entry method says.
        transition.update(type="hard_cut", camera_relation="reset")
        path.write_text(json.dumps(decisions))
        static["scenes"][1]["ref_files"].remove(frame["file"])
        resolution["segments"]["SEG02"]["references"].remove(frame)
        self.reference_map({})
        self.assertFalse(design())
        self.assertFalse(bound())
        plan({**entry, "method": "inherit_state"})
        errors = design()
        self.assertEqual(len(errors), 1)
        self.assertIn("the design breaks this seam", errors[0])
        # The same shot continued across units needs real continuity, not a soft frame.
        transition.update(type="normal_reference", camera_relation="continue")
        path.write_text(json.dumps(decisions))
        plan(entry, shots=[{"continued_from": "SEG01-SH01"}])
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG01", "capture": {"mode": "end"}}]}})
        errors = design()
        self.assertEqual(len(errors), 1)
        self.assertIn("continues the same shot", errors[0])
        self.config({"SEG02": {"overrides": {"addguide": True, "video_ref": "segments/SEG01.mp4"}}})
        self.assertFalse(design())
        # With no design statement at all, inherit_state still has to mean what it says.
        path.unlink()
        self.config({})
        self.reference_map({})
        plan({**entry, "method": "inherit_state"})
        errors = design()
        self.assertEqual(len(errors), 1)
        self.assertIn("inherit_state claims the state of SEG01 but no input from it is declared", errors[0])
        # A registered temporal keyframe may be the carrier; only the compiled request settles it.
        (self.root / "task/reference-map.json").write_text(json.dumps({
            "references": [{"asset_id": "k1", "keyframe_control": "native_keyframe"}]}))
        self.assertFalse(design())
        self.assertTrue(any("inherit_state claims the state of SEG01" in e for e in bound()))
        static["scenes"][1]["pins"] = "0"
        self.assertFalse(bound())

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
                 "status": "pending", "source_job": "SEG01", "capture": {"mode": "start"}}
        resolution = {"segments": {"SEG02": {"references": [
            {"file": "person.png", "picture_label": "<Picture 1>"}, frame]}}}
        self.two_segment_plan(entry)
        path.write_text(json.dumps(decisions))
        errors = ep.design_errors(self.root, "dance", "design_only")
        self.assertEqual(len(errors), 2)      # the seam itself, and the reference it names
        self.assertTrue(any("SEG02: continuity_reference=previous_early_frames names SEG01" in e for e in errors))
        self.assertTrue(ep.binding_errors(self.root, "dance", static, resolution=resolution))
        # Another unit's frames do not satisfy a decision about SEG01.
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG01"}]}})
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        static["scenes"][1]["ref_files"].append(frame["file"])
        resolution["segments"]["SEG02"]["references"][1]["source_job"] = "SEG03"
        self.assertTrue(ep.binding_errors(self.root, "dance", static, resolution=resolution))
        resolution["segments"]["SEG02"]["references"][1]["source_job"] = "SEG01"
        self.assertFalse(ep.binding_errors(self.root, "dance", static, resolution=resolution))
        # A guide-video decision needs a wired guide; stating only the static reference needs nothing.
        transition = decisions["boundaries"][0]["transition"]
        transition["continuity_reference"] = ["workflow_guide_video"]
        path.write_text(json.dumps(decisions))
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG01"}]}})
        self.assertEqual(len(ep.design_errors(self.root, "dance", "design_only")), 1)
        self.config({"SEG02": {"overrides": {"addguide": True, "video_ref": "segments/SEG01.mp4"}}})
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        static["scenes"][1]["addguide"] = True
        static["scenes"][1]["video_ref"] = "segments/SEG01.mp4"
        self.assertFalse(ep.binding_errors(self.root, "dance", static, resolution=resolution))
        transition.update(type="hard_cut", camera_relation="reset",
                          continuity_reference=["visual_consistency_ref", "none"])
        path.write_text(json.dumps(decisions))
        self.reference_map({})
        self.config({})
        self.assertFalse(ep.design_errors(self.root, "dance", "design_only"))
        # A hard cut that still names the previous unit's pictures contradicts itself.
        transition["continuity_reference"] = ["visual_consistency_ref", "previous_early_frames"]
        path.write_text(json.dumps(decisions))
        errors = ep.design_errors(self.root, "dance", "design_only")
        self.assertEqual(len(errors), 1)
        self.assertIn("hard_cut uses no picture of the previous unit", errors[0])

    def test_drama_job_not_internal_shot(self):
        p = self.root / "task/drama"
        p.mkdir()
        job = {"job_id": "J01", "shot_refs": ["S01", "S02"], "h3_mode": "Ref2VA",
               "entry_preparation": {"method": "inherit_state", "source_fit": "compatible",
                                     "reason": "continuity", "target_state": "same pose"}}
        (p / "drama-plan.json").write_text(json.dumps({"scenes": [{"jobs": [job]}]}))
        self.assertFalse(ep.design_errors(self.root, "drama", "design_only"))

    def test_later_dance_decision_requires_tradeoff_not_extra_image(self):
        opening = {"method": "inline_recomposition", "source_fit": "mismatch",
                   "reason": "opening camera", "target_state": "high angle"}
        continuation = {"method": "inherit_state", "source_fit": "compatible",
                        "reason": "continue music and movement", "target_state": "right foot support"}
        first = {"id": "SEG01", "shots": [{}], "entry_preparation": opening}
        second = {"id": "SEG02", "shots": [{}], "entry_preparation": continuation}
        path = self.root / "task/storyboard.json"
        self.reference_map({"SEG02": {"runtime_refs": [{"source_job": "SEG01"}]}})
        def check():
            path.write_text(json.dumps({"segments": [first, second]}))
            return ep.design_errors(self.root, "dance", "design_only")
        self.assertFalse(check())
        continuation["method"] = "inline_recomposition"
        self.assertTrue(check())
        continuation["boundary_tradeoff"] = {"previous_job": "SEG01", "intent": "match_cut",
                                              "preserve": "right foot support and beat",
                                              "change": "hand close-up"}
        self.assertFalse(check())
        continuation["boundary_tradeoff"]["previous_job"] = "SEG99"
        self.assertTrue(check())
        continuation["boundary_tradeoff"]["previous_job"] = "SEG01"
        second["shots"][0]["continued_from"] = "SEG01-SH01"
        self.assertTrue(check())
        continuation["boundary_tradeoff"]["intent"] = "preserve_motion"
        continuation["boundary_tradeoff"]["change"] = "none; reconstruct same handoff"
        # The same shot across units is not carried by a soft frame alone.
        errors = check()
        self.assertEqual(len(errors), 1)
        self.assertIn("continues the same shot", errors[0])
        self.config({"SEG02": {"overrides": {"addguide": True, "video_ref": "segments/SEG01.mp4"}}})
        self.assertFalse(check())
        continuation["boundary_tradeoff"]["intent"] = "continue the same motion with reframing"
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
        self.assertTrue(check())
        entry["boundary_tradeoff"] = {"previous_job": "J01", "intent": "preserve_motion",
                                       "preserve": "eyes closed, camera and body",
                                       "change": "none; reconstruct exact planned seam"}
        self.assertFalse(check())
        entry["boundary_tradeoff"]["intent"] = "intentional_discontinuity"
        self.assertTrue(check())
        job["continuity_mode"] = "same_scene_new_angle"
        self.assertTrue(check())
        entry["boundary_tradeoff"]["intent"] = "new_angle"
        self.assertFalse(check())
        job["continuity_mode"] = "time_jump"
        entry["boundary_tradeoff"]["intent"] = "intentional_discontinuity"
        self.assertFalse(check())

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

    def test_handoff_paraphrase_and_subject_definition_are_not_errors(self):
        from h3_rules import anchor, syntax
        jobs = [
            {"job_id": "J01", "handoff_in": {"prompt_anchor": "Opening"},
             "handoff_out": {"prompt_anchor": "She rests with both eyes shut."}},
            {"job_id": "J02", "continuity_mode": "same_shot_continuation",
             "handoff_in": {"prompt_anchor": "Her eyes stay closed as she lies still."},
             "handoff_out": {"prompt_anchor": "Still resting"}},
        ]
        self.assertFalse(anchor.check_chain(jobs))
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

    def test_creative_schema_trajectory_and_short_prose(self):
        import jsonschema
        repo = Path(__file__).resolve().parents[1]
        sb = json.loads((repo / "dance-quality-system/schemas/storyboard.schema.json").read_text(encoding="utf-8"))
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
        contract = comp["$defs"]["creative_contract"]
        jsonschema.Draft202012Validator(contract).validate({
            "song_reading": "静", "lyric_reading": "无", "energy_arc": ["克制"],
            "camera_language": {"label": "近", "grammar": "伸缩臂与人物相向运动", "rationale": "迎镜"},
            "dance_language": {"style_label": "舞", "development_notes": "静", "rationale": "留白"}})
        jsonschema.Draft202012Validator(comp["properties"]["work"]["properties"]["music"]).validate(
            {"file": "", "beat_verified": False, "beats_per_phrase": 7})

if __name__ == "__main__":
    unittest.main()
