# -*- coding: utf-8 -*-
"""Source-plan derivation and request-boundary evidence."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import engine_request_evidence as ere  # noqa: E402
import galgame_visual_plan as gvp  # noqa: E402
import gen_build_config as gbc  # noqa: E402
import tela_window_plan as tw  # noqa: E402


def write_json(path: Path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


class PlanDerivationTests(unittest.TestCase):
    def test_bad_dance_bindings_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            sb = root / "task/storyboard.json"
            write_json(sb, {"segments": [{"id": "SEG01", "seconds": 10}]})
            # Stale extra choreography entry must not invent phantom jobs over storyboard/cuts.
            write_json(root / "task/dance-composition.json", {"segments": [{"id": "SEG03"}]})
            (root / "a.mp3").write_bytes(b"audio")
            write_json(root / "task/cuts_manifest.json", {"segments": [{"file": "a.mp3"}]})
            derived = gbc.derive_dance_segments(root, sb)[0]["segments"]
            self.assertEqual([row["id"] for row in derived], ["SEG01"])

            for cid, change in [("SEG01", {"length": 14}),
                                ("SEG01", {"start": 1, "end": 11}),
                                ("SEG01", {"seg": 2}), ("SEG01", {"file": "missing.mp3"})]:
                write_json(root / "task/dance-composition.json", {"segments": [{"id": cid}]})
                write_json(root / "task/cuts_manifest.json", {"segments": [{"file": "a.mp3", **change}]})
                with self.subTest(cid=cid, change=change), self.assertRaises(gbc.GenError):
                    gbc.derive_dance_segments(root, sb)

    def test_refresh_generated_audio_only(self):
        cfg, auto = {}, {}
        def update(path, previous):
            new = {}
            gbc.apply_segment_overrides(cfg, [{"id": "SEG01", "audio_file": path}], "segment_plan",
                                        previous_audio=previous, derived_audio=new)
            return new
        auto = update("old", auto)
        auto = update("new", auto)
        slot = cfg["scenes"]["overrides"]["SEG01"]
        self.assertEqual(slot["audio_file"], "new")
        slot["audio_file"] = "director"
        self.assertEqual(update("changed", auto), {})
        self.assertEqual(cfg["scenes"]["overrides"]["SEG01"]["audio_file"], "director")

    def test_recut_replaces_only_derived_bindings(self):
        with tempfile.TemporaryDirectory() as d:
            root, cfg, owned = Path(d), {}, {}
            row = dict(id="SEG01", audio_file="mix", audio_driver_file="old",
                       ref_files=["A"], video_ref="prev", source_start=0)
            gbc.refresh_segment_overrides(root, cfg, [row], "segment_plan", owned)
            trace = root / "task/build-config.source.json"
            write_json(trace, {"derived_overrides": owned})
            cfg["scenes"]["overrides"]["SEG01"]["video_ref"] = "explicit"
            new = dict(id="SEG01", audio_file="mix2", ref_files=["B"], audio_driver_file="new")
            for _ in range(2):
                owned = {}
                gbc.refresh_segment_overrides(root, cfg, [new], "segment_plan", owned)
                self.assertEqual(cfg["scenes"]["overrides"]["SEG01"],
                                 dict(audio_file="mix2", ref_files=["B"], audio_driver_file="new",
                                      video_ref="explicit"))
                self.assertNotIn("video_ref", owned["SEG01"])
                write_json(trace, {"derived_overrides": owned})
            gbc.refresh_segment_overrides(root, cfg, [], "segment_plan")
            self.assertEqual(cfg["scenes"]["overrides"], {"SEG01": {"video_ref": "explicit"}})

    def test_legacy_driver_ambiguity_needs_explicit_resolution(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_json(root / "task/build-config.source.json",
                       {"schema": "build-config-source/v1", "derived_audio": {},
                        "segments": [{"id": "A", "audio_driver_file": "old"}]})
            cfg = {"scenes": {"overrides": {"A": {"audio_driver_file": "old"}}}}
            with self.assertRaisesRegex(gbc.GenError, "audio_driver_file"):
                gbc.refresh_segment_overrides(root, cfg, [{"id": "A"}], "segment_plan")

    def test_run_coverage_and_scope(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            product = root / "S01.mp4"
            product.write_bytes(b"segment")
            doc = ere.build_evidence(root, job_key="scene:S01", run_id="r1", engine="tela",
                                     transport="cli", endpoint="tela", payload={}, prompt="p", prompt_id="1", inputs=[])
            rel = ere.write_evidence(root, "r1", "scene:S01", doc)
            ere.finalize_evidence(root, rel, output_file=product)
            write_json(root / "reference-resolution.json", {"segments": {"S02": {"references": [
                {"role": "action_storyboard", "file_sha256": "1"*64}]}}})
            self.assertFalse(ere.verify_run_evidence(root, "r1")["ok"])
            row = {"id": "S01", "product": str(product), "output_sha256": ere.sha256_file(product),
                   "request_evidence": rel}
            run = {"run_id": "r1", "segments": [row], "delivery": {"selected": ["S01"], "scope": "partial"},
                   "merged_file": "out.mp4"}
            manifest = root / "runs/r1/run.json"
            write_json(manifest, run)
            self.assertTrue(ere.verify_run_evidence(root, "r1")["ok"])
            project = {"scenes": [{"id": "S01"}]}
            write_json(root / "project.json", project)
            write_json(root / "task/last-run.json", {"delivery": {"run_id": "r1", "selected": ["S01"],
                       "scope": "full", "status": "merged", "file": "out.mp4"}})
            self.assertFalse(ere.verify_run_evidence(root, final=True)["ok"])
            run["delivery"]["scope"] = "full"
            run["config_sha256"] = hashlib.sha256(json.dumps(project, sort_keys=True).encode()).hexdigest()
            write_json(manifest, run)
            self.assertTrue(ere.verify_run_evidence(root, final=True)["ok"])
            row["request_evidence"] = None
            write_json(manifest, run)
            self.assertFalse(ere.verify_run_evidence(root, final=True)["ok"])

    def test_dance_derives_segment_plan_from_storyboard_and_composition(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ap = {
                "status": "required", "reason": "旋转急停需要接触时刻参考",
                "moments": [{"id": "A01", "shot": 1, "scene_time": 1.2, "purpose": "finish"}],
                "delivery": {"control": "storyboard_panels", "required_model_input": True},
            }
            write_json(root / "task/storyboard.json", {
                "schema": "storyboard/v1",
                "segments": [
                    {"id": "SEG01", "seconds": 12.0, "action_previsualization": ap, "shots": [
                        {"id": "SEG01-SH01", "start": 0.0, "end": 6.0, "size": "full",
                         "start_state": "起势", "end_state": "转体中",
                         "camera": {"movement": "缓慢推近"}},
                        {"id": "SEG01-SH02", "start": 6.0, "end": 12.0, "size": "close_up",
                         "start_state": "转体中", "end_state": "正面急停",
                         "camera": {"movement": "固定"}}]},
                    {"id": "SEG02", "seconds": 10.0, "shots": [
                        {"id": "SEG02-SH01", "start": 0.0, "end": 10.0, "size": "medium",
                         "start_state": "收势", "end_state": "微笑", "camera": {"movement": "横移"}}]},
                ]})
            write_json(root / "task/dance-composition.json", {
                "schema": "dance-composition/v1", "segments": [
                    {"id": "SEG01", "seconds": 12.0, "visual_event": "旋裙急停",
                     "motions": [{"id": "M1", "description": "step / turn"}]},
                    {"id": "SEG02", "seconds": 10.0, "visual_event": "",
                     "motions": [{"id": "M2", "description": "wave arm / smile"}]},
                ]})
            (root / "task/audio").mkdir(parents=True)
            (root / "task/audio/seg01.mp3").write_bytes(b"fake-audio-1")
            (root / "task/seg02.mp3").write_bytes(b"a2")
            write_json(root / "task/cuts_manifest.json", {"segments": [
                {"audio_file": "task/audio/seg01.mp3"},
                {"file": "seg02.mp3"},
            ]})
            doc, fact = gbc.derive_dance_segments(root, root / "task/storyboard.json")
            segs = doc["segments"]
            self.assertEqual([s["id"] for s in segs], ["SEG01", "SEG02"])
            self.assertEqual(segs[0]["seconds"], 12.0)
            # Execution plan carries real timing/binding only; choreography and camera prose
            # stay in the director design and native H3 prompt.
            for copied_art in ("choreography_summary", "camera_summary", "handoff_in", "handoff_out"):
                self.assertNotIn(copied_art, segs[0])
            self.assertEqual(segs[0]["audio_file"], "task/audio/seg01.mp3")
            self.assertEqual(segs[1]["audio_file"], "task/seg02.mp3")
            self.assertEqual(segs[0]["action_previsualization"]["moments"][0]["id"], "A01")
            self.assertNotIn("action_previsualization", segs[1])
            self.assertEqual(doc["generated_from"]["storyboard_sha256"],
                             hashlib.sha256((root / "task/storyboard.json").read_bytes()).hexdigest())
            # collect_segments picks the derived plan automatically, not a hand-maintained copy.
            cfg = {"mode": "dance", "scenes": {"from": "segment_plan"}}
            raw, source, src_fact = gbc.collect_segments(root, cfg)
            self.assertEqual(len(raw), 2)
            self.assertTrue(src_fact.get("_derived_doc"))
            self.assertEqual(src_fact.get("derived_from"), "task/storyboard.json")

    def test_transfer_plan_carries_director_action_previsualization(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ap = {"status": "required", "reason": "动作峰值",
                  "moments": [{"id": "A01", "shot": 1, "scene_time": 2.0, "purpose": "dash"}],
                  "delivery": {"control": "reference_images", "required_model_input": True}}
            write_json(root / "master/transfer-plan.json", {
                "schema_version": "transfer-plan/v1", "unit": "u1", "sequence": "seq",
                "engine": {"name": "h3", "video_slot": "ref_video_0"},
                "output": {"aspect": "9:16", "fps": 24},
                "segments": [{"id": "S01", "source": "V01", "start": 0, "end": 8,
                              "prompt_file": "prompts/seg01.md", "sequence_ids": ["MS01"],
                              "entry_state": "A", "exit_state": "B",
                              "action_previsualization": ap}],
            })
            doc, fact = gbc.derive_transfer_segments(root, root / "master/transfer-plan.json")
            self.assertEqual(doc["segments"][0]["action_previsualization"], ap)
            self.assertTrue(fact["generated"])

    def test_transfer_plan_duration_has_no_fixed_design_range(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_json(root / "master/transfer-plan.json", {
                "schema_version": "transfer-plan/v1", "unit": "u1", "sequence": "seq",
                "engine": {"name": "h3", "video_slot": "ref_video_0"},
                "output": {"aspect": "9:16", "fps": 24},
                "segments": [
                    {"id": "S01", "source": "V01", "start": 0, "end": 1,
                     "prompt_file": "prompts/seg01.md", "sequence_ids": ["MS01"],
                     "entry_state": "A", "exit_state": "B"},
                    {"id": "S02", "source": "V01", "start": 1, "end": 31,
                     "prompt_file": "prompts/seg02.md", "sequence_ids": ["MS02"],
                     "entry_state": "B", "exit_state": "C"},
                    {"id": "S03", "source": "V01", "start": 31, "end": 91,
                     "prompt_file": "prompts/seg03.md", "sequence_ids": ["MS03"],
                     "entry_state": "C", "exit_state": "D"},
                ],
            })
            doc, fact = gbc.derive_transfer_segments(root, root / "master/transfer-plan.json")
            self.assertEqual([s["seconds"] for s in doc["segments"]], [1.0, 30.0, 60.0])
            self.assertTrue(fact["generated"])

    def test_validate_config_requires_director_strategy_choice_over_15s(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cfg = {"schema": "build-config/v1", "mode": "dance", "engine": "tela",
                   "video_workflow": "wf", "video_map": {}, "workflows": [],
                   "scenes": {"from": "list", "list": [], "overrides": {}}}
            segments = [{"id": "A", "seconds": 30}, {"id": "B", "seconds": 60},
                        {"id": "C", "seconds": 1}]
            errors = []
            gbc.validate_config(root, cfg, segments, errors)
            self.assertTrue(any("请由导演显式选择" in e for e in errors), errors)
            self.assertNotIn("A", cfg["scenes"].get("overrides") or {})
            self.assertNotIn("B", cfg["scenes"].get("overrides") or {})
            cfg2 = json.loads(json.dumps(cfg))
            cfg2["scenes"]["overrides"] = {"A": {"render_strategy": "windowed_long_video"},
                                           "B": {"render_strategy": "windowed_long_video"},
                                           "C": {"render_strategy": "single_pass"}}
            errors2 = []
            gbc.validate_config(root, cfg2, segments, errors2)
            self.assertEqual(errors2, [])
            # 1s is a valid design duration; grid padding is an execution detail.
            self.assertTrue(tw.plan(seconds=1, fps=24, render_strategy="single_pass")["total_frames"] > 24)

    def test_galgame_visual_plan_derives_state_and_branch_continuity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_json(root / "task/galgame/story-master.json", {
                "schema_version": "galgame-story-master/v1",
                "route_graph": {"nodes": [{"id": "ND01", "type": "dialogue", "scene": "SC01"},
                                          {"id": "ND02", "type": "choice", "scene": "SC01"}]},
            })
            write_json(root / "task/galgame/assets.json", {
                "schema_version": "galgame-assets/v1", "project": {"id": "g", "title": "g"},
                "assets": [
                    {"id": "A001", "kind": "background", "file": "game/images/bg_room.png", "prompt": "x"},
                    {"id": "A002", "kind": "character_anchor", "file": "game/images/c_base.png",
                     "prompt": "x", "owner_id": "CH01", "state_key": "calm", "is_canonical": True},
                    {"id": "A003", "kind": "character", "file": "game/images/c_smile.png",
                     "prompt": "x", "owner_id": "CH01", "state_key": "smile",
                     "canonical_asset_id": "A002", "variant_of": "A002", "refs": ["A002"]},
                ],
            })
            (root / "game").mkdir(parents=True, exist_ok=True)
            (root / "game/script.rpy").write_text(
                'label ND01:\n'
                '    scene bg room\n'
                '    show c base\n'
                '    "a"\n'
                '    menu:\n'
                '        "笑":\n'
                '            jump ND02\n'
                '\nlabel ND02:\n'
                '    scene bg room\n'
                '    show c smile\n'
                '    "b"\n'
                '    jump ND01\n', encoding="utf-8")
            doc, issues = gvp.derive_galgame_visual_plan(root)
            self.assertEqual(issues, [])
            rows = {r["node_id"]: r for r in doc["nodes"]}
            self.assertEqual(rows["ND01"]["incoming"], ["ND02"])
            self.assertEqual(rows["ND02"]["characters"][0]["state_key"], "smile")
            self.assertEqual(rows["ND02"]["characters"][0]["canonical_asset_id"], "A002")
            edge = next(e for e in doc["continuity"] if e["from"] == "ND01" and e["to"] == "ND02")
            self.assertTrue(edge["same_background"])
            self.assertEqual(edge["changed_character_states"], ["CH01"])
            chain = next(a for a in doc["assets"] if a["asset_id"] == "A003")["canonical_chain"]
            self.assertEqual(chain, ["A003", "A002"])


class RequestEvidenceTests(unittest.TestCase):
    def test_active_picture_budget_and_request_order(self):
        graph = {
            "1": {"class_type": "LoadImage", "inputs": {"image": "a.png"}},
            "2": {"class_type": "LoadImage", "inputs": {"image": "b.png"}},
            "3": {"class_type": "LoadImage", "inputs": {"image": "unused.png"}},
            "4": {"class_type": "PrimitiveStringMultiline", "inputs": {"value": "original"}},
            "5": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {
                "ref_images.ref_image_1": ["2", 0], "prompt": ["4", 0], "ref_images.ref_image_0": ["1", 0]}},
            "6": {"class_type": "CreateVideo", "inputs": {"video": ["5", 0]}}}
        vm = {"video_output": {"node": "6"}, "prompt": {"node": "4", "field": "value"},
              "image_input_slots": [{"node": str(i)} for i in (1, 2, 3)]}
        self.assertEqual(ere.picture_budget(graph, "comfyui", vm, 3),
                         {"selected": 3, "capacity": 2, "state": "overflow"})
        self.assertFalse(ere.cf_binding_errors(graph, vm, "original", ["a.png", "b.png"]))
        self.assertTrue(ere.cf_binding_errors(graph, vm, "original", ["b.png", "a.png"]))
        self.assertTrue(ere.cf_binding_errors(graph, vm, "original", ["a.png"]))
        self.assertTrue(ere.cf_binding_errors(graph, vm, "changed", ["a.png", "b.png"]))
        graph["5"]["inputs"]["prompt"] = ["3", 0]
        self.assertTrue(ere.cf_binding_errors(graph, vm, "original", ["a.png", "b.png"]))
        tela = {"7": {"class_type": "TelaVideo", "inputs": {"ref_image_0": "", "ref_image_1": ""}}}
        self.assertEqual(ere.picture_budget(tela, "tela", {}, 1)["state"], "fits")
        self.assertEqual(ere.picture_budget({}, "comfyui", {}, 0)["state"], "unknown")

    def test_tela_job_body_and_order_are_bound_beyond_internal_hash(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            write_json(p / "project.json", {"engine": "tela", "scenes": [{"id": "A", "prompt": "approved"}]})
            images = []
            for i in (1, 2):
                images.append({"label": f"<Picture {i}>", "submitted_file": f"{i}.png",
                               "sha256": str(i)*64})
            write_json(p / "reference-resolution.json", {"segments": {"A": {"references": [
                {"file_sha256": image["sha256"]} for image in images]}}})
            def check(prompt="approved", refs=None, rows=images):
                doc = ere.build_evidence(p, job_key="scene:A", run_id="run", engine="tela",
                    transport="http", endpoint="/generate", payload={"refs": refs or ["1.png", "2.png"],
                    "prompt": prompt}, prompt=prompt, prompt_id="a", inputs=rows)
                ere.write_evidence(p, "run", "scene:A", doc)
                return ere.verify_run_evidence(p, "run")["ok"]
            self.assertTrue(check())
            self.assertFalse(check(prompt="unexpected"))
            self.assertFalse(check(refs=["2.png", "1.png"]))
            self.assertFalse(check(rows=[dict(images[0], sha256="0"*64), images[1]]))


    def test_comfy_chain_evidence_roundtrip_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            img = root / "assets/ref.png"
            img.parent.mkdir(parents=True)
            img.write_bytes(b"fake-png-bytes")
            out = root / "outputs/seg01.mp4"
            out.parent.mkdir(parents=True)
            out.write_bytes(b"fake-video")
            graph = {
                "1": {"class_type": "LoadImage", "inputs": {"image": "ref.png"}},
                "2": {"class_type": "H3Sampler", "inputs": {"image": ["1", 0], "prompt": "p"}},
                "3": {"class_type": "SaveVideo", "inputs": {"video": ["2", 0]}},
            }
            chain = ere.comfy_output_chain(graph, "3")
            node_ids = [x["node_id"] for x in chain if "node_id" in x]
            self.assertEqual(node_ids, ["1", "2", "3"])
            doc = ere.build_evidence(
                root, job_key="scene:S01", run_id="r1", engine="comfyui", transport="http",
                endpoint="/prompt", payload={"prompt": graph, "client_id": "c"},
                prompt="hello", prompt_id="pid1",
                inputs=[{"label": "<Picture 1>", "control": "reference", "source_file": "assets/ref.png",
                         "submitted_file": "ref.png", "sha256": ere.sha256_file(img)}],
                pins=[None], preprocessing=[], output_chain=chain,
                mapping={"video_output": {"node": "3"}})
            rel = ere.write_evidence(root, "r1", "scene:S01", doc)
            ere.finalize_evidence(root, rel, output_file=out)
            self.assertTrue(ere.verify_run_evidence(root, "r1")["ok"])
            # Tamper payload -> canonical hash mismatch.
            p = root / rel
            bad = json.loads(p.read_text(encoding="utf-8"))
            bad["payload"]["prompt"]["2"]["inputs"]["prompt"] = "rewritten"
            p.write_text(json.dumps(bad), encoding="utf-8")
            res = ere.verify_run_evidence(root, "r1")
            self.assertFalse(res["ok"])
            self.assertTrue(any("payload hash mismatch" in i for i in res["issues"]))

    def test_action_reference_bound_evidence_and_native_pin_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plate = root / "assets/plate.png"
            plate.parent.mkdir(parents=True)
            plate.write_bytes(b"approved-plating-image")
            h = ere.sha256_file(plate)
            write_json(root / "reference-resolution.json", {"segments": {"S01": {"references": [
                {"role": "action_storyboard", "file": "assets/plate.png", "file_sha256": h}]}}})
            doc = ere.build_evidence(
                root, job_key="scene:S01", run_id="r1", engine="tela", transport="cli",
                endpoint="tela render", payload={"argv": []}, prompt="p", prompt_id="jid",
                inputs=[{"label": "<Picture 1>", "control": "reference", "source_file": "assets/plate.png",
                         "submitted_file": "assets/plate.png", "sha256": h}], pins=["none"])
            ere.write_evidence(root, "r1", "scene:S01", doc)
            self.assertTrue(ere.verify_run_evidence(root, "r1")["ok"])
            doc["pins"] = ["1"]
            ere.write_evidence(root, "r1", "scene:S01", doc)
            res = ere.verify_run_evidence(root, "r1")
            self.assertFalse(res["ok"])
            self.assertTrue(any("native pin" in i for i in res["issues"]), res)


if __name__ == "__main__":
    unittest.main()