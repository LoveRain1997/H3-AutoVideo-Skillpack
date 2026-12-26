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


class CompiledWorldStateEquivalenceTests(unittest.TestCase):
    """Six complex world-state scenarios through the real Drama compiler.

    These assert compiled state projection and reference binding, not generated
    pixels. Dance's boundary strings and Tela's slot-capacity limit are separate
    contracts; this suite does not pretend those are equivalent to Drama's
    structured state timeline.
    """

    @staticmethod
    def _base_plan():
        return json.loads((ROOT / "examples/drama/drama-plan.example.json").read_text(encoding="utf-8"))

    @staticmethod
    def _rows(context, side, key="character_id"):
        return {row[key]: row for row in (context.get(side) or {}).get("characters" if key == "character_id" else "props", [])}

    def _compile(self, plan):
        self.assertEqual(
            [], [e for scene in plan["scenes"] for e in ds.state_errors(scene)],
            "test plan must be valid before checking compiler output")
        assets = {}
        for scene in plan["scenes"]:
            for row in scene["blocking"]["state_timeline"]:
                for character in row["characters"]:
                    for asset_id in character.get("appearance_state_asset_ids") or []:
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

    @staticmethod
    def _set_base_appearance(plan):
        for scene in plan["scenes"]:
            for row in scene["blocking"]["state_timeline"]:
                for character in row["characters"]:
                    suffix = character["character_id"].split("-")[-1]
                    character["appearance_state_asset_ids"] = [f"AST-{suffix}-BASE"]

    @staticmethod
    def _duplicate_scene(plan):
        """Clone SC01 as SC02 with valid, globally unique IDs for cross-scene checks."""
        base = plan["scenes"][0]
        scene2 = copy.deepcopy(base)
        lines = plan["dialogue_lines"]
        new_lines = []
        for line in lines:
            clone = copy.deepcopy(line)
            clone["line_id"] = "LINE-10" + clone["line_id"][-1]
            new_lines.append(clone)
        plan["dialogue_lines"] = lines + new_lines

        def remap(value):
            if isinstance(value, str):
                value = re.sub(r"^SC01", "SC02", value)
                value = re.sub(r"^S0([123])$", lambda m: f"S0{int(m.group(1)) + 3}", value)
                for prefix in ("ST", "ACT", "PERF", "DIA", "REA", "CAM", "CMP", "SND"):
                    value = re.sub(
                        rf"^{prefix}-0([1-9])$",
                        lambda m, pre=prefix: f"{pre}-1{m.group(1)}",
                        value,
                    )
                if value.startswith("LINE-"):
                    value = "LINE-10" + value[-1]
                return value
            if isinstance(value, list):
                return [remap(item) for item in value]
            if isinstance(value, dict):
                return {remap(k): remap(v) for k, v in value.items()}
            return value

        scene2 = remap(scene2)
        plan["scenes"].append(scene2)
        return scene2

    def test_two_characters_swap_world_positions_without_swapping_identity(self):
        plan = self._base_plan()
        self._set_base_appearance(plan)
        scene = plan["scenes"][0]
        for row in scene["blocking"]["state_timeline"]:
            for character in row["characters"]:
                cid = character["character_id"]
                at_opening = row["state_id"] == "ST-01"
                character["position"] = (
                    ("桌子左侧" if cid == "CHAR-A" else "桌子右侧") if at_opening
                    else ("桌子右侧" if cid == "CHAR-A" else "桌子左侧")
                )
        _, contexts = self._compile(plan)
        s01_in, s01_out = contexts["S01"]["handoff_in"], contexts["S01"]["handoff_out"]
        s02_in, s02_out = contexts["S02"]["handoff_in"], contexts["S02"]["handoff_out"]
        s03_in = contexts["S03"]["handoff_in"]
        self.assertEqual((s01_in["state_id"], s01_out["state_id"]), ("ST-01", "ST-03"))
        self.assertEqual(self._rows(contexts["S01"], "handoff_in")["CHAR-A"]["position"], "桌子左侧")
        self.assertEqual(self._rows(contexts["S01"], "handoff_out")["CHAR-A"]["position"], "桌子右侧")
        self.assertEqual(self._rows(contexts["S01"], "handoff_out")["CHAR-B"]["position"], "桌子左侧")
        self.assertEqual(s02_in["state_id"], "ST-03")
        self.assertEqual(self._rows(contexts["S02"], "handoff_in")["CHAR-B"]["position"], "桌子左侧")
        self.assertEqual(s02_out["state_id"], "ST-04")
        self.assertEqual(s03_in["state_id"], "ST-04")
        for context in contexts.values():
            for side in ("handoff_in", "handoff_out"):
                rows = self._rows(context, side)
                self.assertEqual(rows["CHAR-A"]["appearance_state_asset_ids"], ["AST-A-BASE"])
                self.assertEqual(rows["CHAR-B"]["appearance_state_asset_ids"], ["AST-B-BASE"])
            self.assertEqual(context["appearance_state_errors"], [])

    def test_three_characters_enter_and_exit_frame_while_offscreen_state_survives(self):
        plan = self._base_plan()
        self._set_base_appearance(plan)
        scene = plan["scenes"][0]
        scene["blocking"]["initial_positions"].append({
            "character_id": "CHAR-C", "zone": "画外左侧", "orientation": "朝向画面内",
        })
        for row in scene["blocking"]["state_timeline"]:
            row["characters"].append({
                "character_id": "CHAR-C",
                "position": "画面右侧" if row["state_id"] in ("ST-03", "ST-04") else "画外左侧",
                "pose": "站姿",
                "orientation": "朝向桌边",
                "support": "双脚接地",
                "appearance_state_asset_ids": ["AST-C-BASE"],
            })
        scene["shots"][1]["composition"]["frame_subjects"] = ["CHAR-A", "CHAR-C"]
        _, contexts = self._compile(plan)
        s01, s02, s03 = contexts["S01"], contexts["S02"], contexts["S03"]
        self.assertEqual(set(s01["characters_in_frame"]), {"CHAR-A", "CHAR-B"})
        self.assertIn("CHAR-C", s01["offscreen_characters"])
        self.assertEqual(set(s02["characters_in_frame"]), {"CHAR-A", "CHAR-C"})
        self.assertIn("CHAR-B", s02["offscreen_characters"])
        self.assertIn("CHAR-C", self._rows(s02, "handoff_in"))
        self.assertEqual(self._rows(s02, "handoff_in")["CHAR-C"]["position"], "画面右侧")
        self.assertEqual(self._rows(s03, "handoff_out")["CHAR-C"]["position"], "画外左侧")
        self.assertEqual(self._rows(s03, "handoff_out")["CHAR-B"]["pose"], "俯身站立，双手打开文件")
        for context in contexts.values():
            self.assertEqual(set(self._rows(context, "handoff_in")), {"CHAR-A", "CHAR-B", "CHAR-C"})
            self.assertEqual(set(self._rows(context, "handoff_out")), {"CHAR-A", "CHAR-B", "CHAR-C"})

    def test_prop_handoff_keeps_one_owner_and_never_duplicates_or_resets(self):
        plan = self._base_plan()
        self._set_base_appearance(plan)
        scene = plan["scenes"][0]
        for row in scene["blocking"]["state_timeline"]:
            folder = next(prop for prop in row["props"] if prop["asset_id"] == "AST-FOLDER")
            sid = row["state_id"]
            if sid in ("ST-01", "ST-02"):
                folder.update(holder="CHAR-A", location="CHAR-A右手", state="合上")
            elif sid in ("ST-03", "ST-04"):
                folder.update(holder="CHAR-B", location="CHAR-B左手", state="合上")
            else:
                folder.update(holder="CHAR-B", location="CHAR-B左手", state="打开")
        self.assertIn("AST-FOLDER.holder", str(ds.continuity_errors(plan)))
        scene["blocking"]["state_timeline"][2]["change_reasons"] = {
            "AST-FOLDER.holder": "甲把文件夹交给乙",
            "AST-FOLDER.location": "乙伸左手接住文件夹",
        }
        _, contexts = self._compile(plan)
        s01_in = self._rows(contexts["S01"], "handoff_in", "asset_id")["AST-FOLDER"]
        s01_out = self._rows(contexts["S01"], "handoff_out", "asset_id")["AST-FOLDER"]
        s02_in = self._rows(contexts["S02"], "handoff_in", "asset_id")["AST-FOLDER"]
        s02_out = self._rows(contexts["S02"], "handoff_out", "asset_id")["AST-FOLDER"]
        s03_out = self._rows(contexts["S03"], "handoff_out", "asset_id")["AST-FOLDER"]
        self.assertEqual((s01_in["holder"], s01_in["state"]), ("CHAR-A", "合上"))
        self.assertEqual((s01_out["holder"], s01_out["state"]), ("CHAR-B", "合上"))
        self.assertEqual(s02_in, s01_out)
        self.assertEqual(s02_out["holder"], "CHAR-B")
        self.assertEqual((s03_out["holder"], s03_out["state"]), ("CHAR-B", "打开"))
        for context in contexts.values():
            for side in ("handoff_in", "handoff_out"):
                props = (context.get(side) or {}).get("props", [])
                self.assertEqual([p["asset_id"] for p in props], ["AST-FOLDER"])

    def test_same_character_across_scenes_keeps_identity_but_takes_new_scene_state(self):
        plan = self._base_plan()
        self._set_base_appearance(plan)
        scene2 = self._duplicate_scene(plan)
        for row in scene2["blocking"]["state_timeline"]:
            for character in row["characters"]:
                if character["character_id"] == "CHAR-A":
                    character.update(position="新场景窗边", appearance_state_asset_ids=["AST-A-RAIN"])
                elif character["character_id"] == "CHAR-B":
                    character.update(position="新场景门外")
            folder = next(prop for prop in row["props"] if prop["asset_id"] == "AST-FOLDER")
            folder.update(holder="CHAR-A", location="新场景窗台", state="合上")
        self.assertIn("CHAR-A.AST-A-RAIN", str(ds.continuity_errors(plan)))
        scene2["blocking"]["state_timeline"][0]["change_reasons"] = {
            "CHAR-A.AST-A-BASE": "出门前脱下室内外套",
            "CHAR-A.AST-A-RAIN": "下雨后换上雨衣",
            "AST-FOLDER.holder": "乙把文件夹交还甲",
            "AST-FOLDER.location": "甲将文件夹带到新场景窗台",
            "AST-FOLDER.state": "乙交还前合上文件夹",
        }
        _, contexts = self._compile(plan)
        scene1_out = contexts["S03"]["handoff_out"]
        scene2_in = contexts["S04"]["handoff_in"]
        self.assertEqual(scene1_out["state_id"], "ST-06")
        self.assertEqual(scene2_in["state_id"], "ST-11")
        a_scene1 = self._rows(contexts["S03"], "handoff_out")["CHAR-A"]
        a_scene2 = self._rows(contexts["S04"], "handoff_in")["CHAR-A"]
        self.assertEqual(a_scene1["position"], "桌子左侧")
        self.assertEqual(a_scene1["appearance_state_asset_ids"], ["AST-A-BASE"])
        self.assertEqual(a_scene2["position"], "新场景窗边")
        self.assertEqual(a_scene2["appearance_state_asset_ids"], ["AST-A-RAIN"])
        self.assertEqual(self._rows(contexts["S04"], "handoff_in", "asset_id")["AST-FOLDER"]["holder"], "CHAR-A")
        self.assertEqual(contexts["S04"]["scene_id"], "SC02")
        self.assertEqual(contexts["S04"]["appearance_state_errors"], [])

    def test_costume_and_prop_state_survive_multi_shot_angle_and_continuation(self):
        plan = self._base_plan()
        self._set_base_appearance(plan)
        scene = plan["scenes"][0]
        for row in scene["blocking"]["state_timeline"]:
            sid = row["state_id"]
            for character in row["characters"]:
                if character["character_id"] == "CHAR-A":
                    character["appearance_state_asset_ids"] = (
                        ["AST-A-BASE"] if sid in ("ST-01", "ST-02", "ST-03") else ["AST-A-COAT"])
            folder = next(prop for prop in row["props"] if prop["asset_id"] == "AST-FOLDER")
            if sid in ("ST-01", "ST-02", "ST-03"):
                folder.update(holder="CHAR-A", location="CHAR-A右手", state="合上")
            else:
                folder.update(holder="CHAR-B", location="CHAR-B左手", state="打开" if sid == "ST-06" else "合上")
        self.assertIn("CHAR-A.AST-A-COAT", str(ds.continuity_errors(plan)))
        scene["blocking"]["state_timeline"][3]["change_reasons"] = {
            "CHAR-A.AST-A-BASE": "甲收起室内装束",
            "CHAR-A.AST-A-COAT": "甲准备离开，穿上外套",
            "AST-FOLDER.holder": "甲腾手穿衣，把文件夹交给乙",
            "AST-FOLDER.location": "乙左手接住文件夹",
        }
        _, contexts = self._compile(plan)
        self.assertEqual(contexts["S02"]["continuity_mode"], "same_scene_new_angle")
        self.assertEqual(contexts["S03"]["continuity_mode"], "same_shot_continuation")
        self.assertEqual(contexts["S02"]["handoff_in"]["state_id"], "ST-03")
        self.assertEqual(contexts["S02"]["handoff_out"]["state_id"], "ST-04")
        self.assertEqual(contexts["S03"]["handoff_in"]["state_id"], "ST-04")
        self.assertEqual(self._rows(contexts["S02"], "handoff_in")["CHAR-A"]["appearance_state_asset_ids"],
                         ["AST-A-BASE"])
        self.assertEqual(self._rows(contexts["S02"], "handoff_out")["CHAR-A"]["appearance_state_asset_ids"],
                         ["AST-A-COAT"])
        self.assertEqual(self._rows(contexts["S03"], "handoff_in")["CHAR-A"]["appearance_state_asset_ids"],
                         ["AST-A-COAT"])
        self.assertEqual(self._rows(contexts["S02"], "handoff_in", "asset_id")["AST-FOLDER"]["holder"], "CHAR-A")
        self.assertEqual(self._rows(contexts["S02"], "handoff_out", "asset_id")["AST-FOLDER"]["holder"], "CHAR-B")
        self.assertEqual(self._rows(contexts["S03"], "handoff_in", "asset_id")["AST-FOLDER"]["holder"], "CHAR-B")
        self.assertEqual(contexts["S02"]["appearance_state_errors"], [])
        self.assertEqual(contexts["S03"]["appearance_state_errors"], [])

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