# -*- coding: utf-8 -*-
"""Source shot timeline integrity regressions (Asuka V01/V02 failure modes)."""
from __future__ import annotations

import hashlib
import json
import sys
import shutil
import subprocess
from unittest.mock import patch
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import source_timeline as st  # noqa: E402


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _policy(**over):
    base = {
        "timeline": "preserve", "cuts": "preserve", "camera": "preserve",
        "action": "preserve", "allow_shorten": False, "allow_add_cuts": False,
        "allow_drop_actions": False, "authorized_changes": [],
    }
    base.update(over)
    return base


def _seg(sid, source, start, end, bridge="cut", continuation=None):
    gs = {"mode": "ref2va", "motion_bridge": bridge,
          "rationale": {"visual_problem": "p", "why_this_mode": "m",
                        "why_keyframes": "k", "why_not_others": "n"}}
    if bridge == "chain":
        gs["continuation"] = continuation if continuation is not None else {"mechanism": "tail_frame_chain"}
    return {
        "id": sid, "source": source, "start": start, "end": end,
        "prompt_file": f"prompts/{sid.lower()}.md", "sequence_ids": ["MS01"],
        "entry_state": "entry", "exit_state": "exit",
        "generation_strategy": gs,
    }


class SourceTimelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "task").mkdir(parents=True)
        (self.root / "master").mkdir(parents=True)
        v01 = self.root / "v01.mp4"
        v02 = self.root / "v02.mp4"
        v01.write_bytes(b"V01-source")
        v02.write_bytes(b"V02-source")
        self.spec = {
            "schema_version": "shot-spec/v1",
            "mode": "faithful_remake",
            "authority_policy": _policy(),
            "sources": [
                {"source_id": "V01", "file": "v01.mp4", "sha256": _sha(v01.read_bytes()),
                 "duration": 20.167, "fps": 60,
                 "shots": [{"shot_id": "V01-SH01", "start": 0.0, "end": 20.167,
                            "kind": "continuous_take"}]},
                {"source_id": "V02", "file": "v02.mp4", "sha256": _sha(v02.read_bytes()),
                 "duration": 8.4, "fps": 60,
                 "shots": [
                     {"shot_id": "V02-SH01", "start": 0.0, "end": 5.083, "kind": "normal"},
                     {"shot_id": "V02-SH02", "start": 5.083, "end": 7.617, "kind": "normal"},
                     {"shot_id": "V02-SH03", "start": 7.617, "end": 8.0, "kind": "micro_cut"},
                     {"shot_id": "V02-SH04", "start": 8.0, "end": 8.4, "kind": "micro_cut"},
                 ]},
            ],
        }

    def write(self, spec=None):
        (self.root / st.SPEC_REL).write_text(json.dumps(spec or self.spec, ensure_ascii=False), encoding="utf-8")

    def transfer(self, segs, engine="cf"):
        return {"schema_version": "transfer-plan/v1", "unit": "test", "sequence": "master/motion-sequence.json",
                "engine": {"name": engine, "video_slot": False}, "output": {"aspect": "9:16", "fps": 24},
                "segments": segs}

    def test_continuous_take_split_windows_pass_only_with_continuation_bridge(self):
        spec = dict(self.spec, sources=self.spec["sources"][:1])
        segs = [_seg("SEG01", "V01", 0.0, 6.5, "chain"), _seg("SEG02", "V01", 6.5, 15.5, "chain"),
                _seg("SEG03", "V01", 15.5, 20.167, "chain")]
        self.assertEqual(st.transfer_issues(spec, self.transfer(segs)), [])

    def test_continuous_take_fake_cut_rejected(self):
        segs = [_seg("SEG01", "V01", 0.0, 6.5, "cut"), _seg("SEG02", "V01", 6.5, 15.5, "chain"),
                _seg("SEG03", "V01", 15.5, 20.167, "chain")]
        codes = [i["code"] for i in st.transfer_issues(self.spec, self.transfer(segs))]
        self.assertIn("E_CONTINUOUS_TAKE_FAKE_CUT", codes)

    def test_v01_shortened_to_10s_rejected(self):
        segs = [_seg("SEG01", "V01", 0.0, 10.0, "chain"),
                _seg("SEG02", "V02", 0.0, 5.083), _seg("SEG03", "V02", 5.083, 7.617),
                _seg("SEG04", "V02", 7.617, 8.4)]
        codes = [i["code"] for i in st.transfer_issues(self.spec, self.transfer(segs))]
        self.assertIn("E_SOURCE_COVERAGE", codes)

    def test_v02_multiple_normal_shots_in_one_8s_segment_rejected(self):
        segs = [_seg("SEG01", "V01", 0.0, 20.167, "chain"),
                _seg("SEG02", "V02", 0.0, 8.4)]
        codes = [i["code"] for i in st.transfer_issues(self.spec, self.transfer(segs))]
        self.assertIn("E_MULTI_SHOT_SEGMENT", codes)

    def test_normal_shot_split_rejected(self):
        segs = [_seg("SEG01", "V01", 0.0, 20.167, "chain"),
                _seg("SEG02", "V02", 0.0, 2.5), _seg("SEG03", "V02", 2.5, 5.083),
                _seg("SEG04", "V02", 5.083, 7.617), _seg("SEG05", "V02", 7.617, 8.0)]
        codes = [i["code"] for i in st.transfer_issues(self.spec, self.transfer(segs))]
        self.assertIn("E_NORMAL_SHOT_SPLIT", codes)

    def test_micro_cut_group_allowed_when_exact(self):
        # merge the two micro cuts at the tail into one execution segment
        spec = self.spec
        spec["sources"][1]["shots"][2]["end"] = 7.8
        spec["sources"][1]["shots"][3]["start"] = 7.8
        segs = [_seg("SEG01", "V01", 0.0, 20.167, "chain"),
                _seg("SEG02", "V02", 0.0, 5.083), _seg("SEG03", "V02", 5.083, 7.617),
                _seg("SEG04", "V02", 7.617, 8.4)]
        self.assertEqual(st.transfer_issues(spec, self.transfer(segs)), [])

    def test_gap_rejected(self):
        spec = self.spec
        segs = [_seg("SEG01", "V01", 0.0, 6.5, "chain"), _seg("SEG02", "V01", 7.0, 20.167, "chain")]
        codes = [i["code"] for i in st.transfer_issues(spec, self.transfer(segs))]
        self.assertIn("E_SOURCE_GAP", codes)

    def test_source_file_changed_rejected(self):
        self.write()
        (self.root / "v01.mp4").write_bytes(b"changed-after-analysis")
        codes = [i["code"] for i in st.validate_project(self.root, self.transfer([]))]
        self.assertIn("E_SOURCE_FILE_CHANGED", codes)

    def test_authorized_shorten_requires_authorized_changes(self):
        self.spec["sources"] = self.spec["sources"][:1]
        self.spec["authority_policy"]["allow_shorten"] = True
        segs = [_seg("SEG01", "V01", 0.0, 10.0, "chain")]
        codes = [i["code"] for i in st.transfer_issues(self.spec, self.transfer(segs))]
        self.assertIn("E_UNAUTHORIZED_SHORTEN", codes)
        self.spec["authority_policy"]["authorized_changes"] = ["V01: user approved 10s cut"]
        codes = [i["code"] for i in st.transfer_issues(self.spec, self.transfer(segs))]
        self.assertNotIn("E_UNAUTHORIZED_SHORTEN", codes)

    def test_permission_matrix_rejects_overreach(self):
        self.spec["authority_policy"]["cuts"] = "may_replan"
        codes = [i["code"] for i in st.spec_issues(self.spec)]
        self.assertIn("E_MODE_POLICY_CONFLICT", codes)
        self.spec["authority_policy"]["cuts"] = "preserve"
        self.spec["mode"] = "motion_transfer"
        self.spec["authority_policy"]["camera"] = "may_redesign"
        self.spec["authority_policy"]["action"] = "core_preserve"
        self.assertEqual(st.spec_issues(self.spec), [])

    def test_compile_execution_plan_continuous_windows_and_continuation(self):
        spec = dict(self.spec, sources=self.spec["sources"][:1])
        segs = [_seg("SEG01", "V01", 0.0, 6.5, "chain"), _seg("SEG02", "V01", 6.5, 15.5, "chain"),
                _seg("SEG03", "V01", 15.5, 20.167, "chain")]
        plan = st.compile_execution_plan(spec, self.transfer(segs))
        self.assertEqual([j["generation_unit"] for j in plan["jobs"]],
                         ["continuous_window", "continuous_window", "continuous_window"])
        self.assertTrue(all(f["coverage"] == "window" for j in plan["jobs"] for f in j["source_shots"]))
        self.assertEqual(plan["jobs"][0]["next_bridge"], "chain")
        self.assertAlmostEqual(plan["total_duration"], 20.167, places=3)
        self.assertEqual(len(plan["edl"]), 3)
        self.assertTrue(plan["shots"][0]["complete"])

    def test_compile_execution_plan_groups_adjacent_micro_cuts(self):
        spec = self.spec
        spec["sources"][1]["shots"][2]["end"] = 7.8
        spec["sources"][1]["shots"][3]["start"] = 7.8
        segs = [_seg("SEG01", "V01", 0.0, 20.167, "chain"),
                _seg("SEG02", "V02", 0.0, 5.083), _seg("SEG03", "V02", 5.083, 7.617),
                _seg("SEG04", "V02", 7.617, 8.4)]
        plan = st.compile_execution_plan(spec, self.transfer(segs))
        group = [j for j in plan["jobs"] if j["job_id"] == "SEG04"][0]
        self.assertEqual(group["generation_unit"], "grouped_micro_cut")
        self.assertEqual([s["shot_id"] for s in group["source_shots"]], ["V02-SH03", "V02-SH04"])
        self.assertEqual(st.edl_issues(plan), [])
        row = [r for r in plan["edl"] if r["job_id"] == "SEG04"][0]
        self.assertEqual(len(row["internal_cuts"]), 1)
        self.assertAlmostEqual(row["internal_cuts"][0]["local_time"], 0.183, places=3)
        self.assertEqual(row["internal_cuts"][0]["shot_id_before"], "V02-SH03")
        self.assertEqual(row["internal_cuts"][0]["shot_id_after"], "V02-SH04")
        broken = json.loads(json.dumps(plan))
        broken["edl"][1]["timeline_start_frame"] += 1
        self.assertIn("E_EDL_GAP_OVERLAP", [i["code"] for i in st.edl_issues(broken)])

    def test_lock_detects_stale_prompt_and_plan(self):
        self.spec["sources"] = self.spec["sources"][:1]
        self.write()
        (self.root / "prompts").mkdir()
        (self.root / "prompts/seg01.md").write_text("v1", encoding="utf-8")
        (self.root / "assets").mkdir()
        (self.root / "assets/ref01.png").write_bytes(b"ref-v1")
        (self.root / "task/reference-map.json").write_text(json.dumps({
            "references": [{"id": "REF01", "slot": "<Picture 1>", "picture": 1,
                            "file": "assets/ref01.png", "role": ["identity_costume"],
                            "scopes": ["SEG01"]}],
        }), encoding="utf-8")
        seg = _seg("SEG01", "V01", 0.0, 20.167, "chain")
        seg["prompt_file"] = "prompts/seg01.md"
        (self.root / "master/transfer-plan.json").write_text(json.dumps(self.transfer([seg], "tela")), encoding="utf-8")
        report = st.compile_project(self.root, write=True)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["plan"]["jobs"][0]["materials"][0]["ref_id"], "REF01")
        self.assertEqual(st.lock_issues(self.root), [])
        (self.root / "assets/ref01.png").write_bytes(b"ref-v2")
        codes = [i["code"] for i in st.lock_issues(self.root)]
        self.assertIn("E_SOURCE_PLAN_STALE", codes)
        self.assertTrue(st.compile_project(self.root, write=True)["ok"])
        self.assertEqual(st.lock_issues(self.root), [])
        (self.root / "prompts/seg01.md").write_text("v2", encoding="utf-8")
        codes = [i["code"] for i in st.lock_issues(self.root)]
        self.assertIn("E_SOURCE_PLAN_STALE", codes)
        # recompiling refreshes the lock
        self.assertTrue(st.compile_project(self.root, write=True)["ok"])
        self.assertEqual(st.lock_issues(self.root), [])

    def test_compile_requires_bound_nonempty_prompt_and_records_hash(self):
        self.spec["sources"] = self.spec["sources"][:1]
        self.write()
        seg = _seg("SEG01", "V01", 0.0, 20.167, "chain")
        seg["prompt_file"] = "prompts/seg01.md"
        (self.root / "master/transfer-plan.json").write_text(json.dumps(self.transfer([seg], "tela")), encoding="utf-8")
        report = st.compile_project(self.root, write=False)
        self.assertFalse(report["ok"])
        self.assertIn("E_JOB_PROMPT_MISSING", [i["code"] for i in report["issues"]])
        (self.root / "prompts").mkdir()
        (self.root / "prompts/seg01.md").write_text("  \n", encoding="utf-8")
        report = st.compile_project(self.root, write=False)
        self.assertIn("E_JOB_PROMPT_EMPTY", [i["code"] for i in report["issues"]])
        (self.root / "prompts/seg01.md").write_text("## H3 BODY\nshot content\n", encoding="utf-8")
        report = st.compile_project(self.root, write=False)
        self.assertTrue(report["ok"], report)
        self.assertEqual(len(report["plan"]["jobs"][0]["prompt_sha256"]), 64)

    def test_continuation_mechanism_declared_and_engine_compatible(self):
        spec = dict(self.spec, sources=self.spec["sources"][:1])
        segs = [_seg("SEG01", "V01", 0.0, 6.5, "chain", continuation={}),
                _seg("SEG02", "V01", 6.5, 15.5, "chain"), _seg("SEG03", "V01", 15.5, 20.167, "chain")]
        codes = [i["code"] for i in st.transfer_issues(spec, self.transfer(segs))]
        self.assertIn("E_CONTINUATION_NOT_DECLARED", codes)
        segs[0] = _seg("SEG01", "V01", 0.0, 6.5, "chain",
                       continuation={"mechanism": "addguide_chain", "handoff_frames": 22})
        codes = [i["code"] for i in st.transfer_issues(spec, self.transfer(segs))]
        self.assertNotIn("E_CONTINUATION_NOT_DECLARED", codes)
        self.assertNotIn("E_CONTINUATION_HANDOFF_FRAMES", codes)
        segs[0] = _seg("SEG01", "V01", 0.0, 6.5, "chain",
                       continuation={"mechanism": "addguide_chain", "handoff_frames": 5})
        self.assertIn("E_CONTINUATION_HANDOFF_FRAMES",
                      [i["code"] for i in st.transfer_issues(spec, self.transfer(segs))])
        tela = self.transfer(segs)
        tela["engine"]["name"] = "tela"
        self.assertIn("E_CONTINUATION_INCOMPATIBLE",
                      [i["code"] for i in st.transfer_issues(spec, tela)])

    def test_transfer_derivation_maps_continuation_into_scene_contract(self):
        spec = dict(self.spec, sources=self.spec["sources"][:1])
        self.write(spec)
        seg1 = _seg("SEG01", "V01", 0.0, 6.5, "chain",
                    continuation={"mechanism": "addguide_chain", "handoff_frames": 22})
        seg2 = _seg("SEG02", "V01", 6.5, 15.5, "chain",
                    continuation={"mechanism": "addguide_chain", "handoff_frames": 22})
        seg3 = _seg("SEG03", "V01", 15.5, 20.167, "chain")
        segs = [seg1, seg2, seg3]
        (self.root / "master/transfer-plan.json").write_text(json.dumps(self.transfer(segs)), encoding="utf-8")
        import gen_build_config as gbc
        doc, _fact = gbc.derive_transfer_segments(self.root, self.root / "master/transfer-plan.json")
        rows = {r["id"]: r for r in doc["segments"]}
        self.assertEqual(rows["SEG01"]["shot_id"], "V01-SH01")
        self.assertEqual(rows["SEG02"]["shot_id"], "V01-SH01")
        self.assertNotIn("generation_preference", rows["SEG01"]["continuity_contract"])
        self.assertEqual(rows["SEG02"]["continuity_contract"]["generation_preference"], "addguide_chain")
        self.assertEqual(rows["SEG02"]["continuity_contract"]["handoff_frames"], 22)
        cfg = {"scenes": {}}
        gbc.apply_segment_overrides(cfg, doc["segments"], "segment_plan", derived={})
        self.assertEqual(cfg["scenes"]["overrides"]["SEG02"]["shot_id"], "V01-SH01")
        self.assertEqual(cfg["scenes"]["overrides"]["SEG02"]["continuity_contract"]["generation_preference"],
                         "addguide_chain")

    def test_motion_phrases_split_body_displacement_camera_and_project_to_jobs(self):
        shot = self.spec["sources"][0]["shots"][0]
        shot["motion_phrases"] = [
            {"phrase_id": "V01-P01", "kind": "body_motion", "start": 0.0, "end": 6.5},
            {"phrase_id": "V01-P02", "kind": "spatial_displacement", "start": 2.0, "end": 10.0},
            {"phrase_id": "V01-P03", "kind": "camera_motion", "start": 0.0, "end": 20.167},
        ]
        self.assertEqual(st.spec_issues(self.spec), [])
        spec = dict(self.spec, sources=self.spec["sources"][:1])
        segs = [_seg("SEG01", "V01", 0.0, 6.5, "chain"), _seg("SEG02", "V01", 6.5, 15.5, "chain"),
                _seg("SEG03", "V01", 15.5, 20.167, "chain")]
        plan = st.compile_execution_plan(spec, self.transfer(segs))
        p1 = {(p["phrase_id"], p["kind"]): p for p in plan["jobs"][0]["motion_phrases"]}
        self.assertEqual(p1[("V01-P01", "body_motion")]["local_start"], 0.0)
        self.assertEqual(p1[("V01-P01", "body_motion")]["local_end"], 6.5)
        self.assertEqual(p1[("V01-P03", "camera_motion")]["local_end"], 6.5)
        p2 = {p["phrase_id"]: p for p in plan["jobs"][1]["motion_phrases"]}
        self.assertEqual(p2["V01-P03"]["local_start"], 0.0)
        self.assertEqual(p2["V01-P03"]["local_end"], 9.0)
        shot["motion_phrases"][2]["end"] = 21.0
        self.assertIn("E_MOTION_PHRASE_INVALID", [i["code"] for i in st.spec_issues(self.spec)])

    def test_acceptance_levels_do_not_collapse_into_technical_pass(self):
        self.spec["sources"] = self.spec["sources"][:1]
        self.write()
        (self.root / "prompts").mkdir()
        (self.root / "prompts/seg01.md").write_text("prompt", encoding="utf-8")
        seg = _seg("SEG01", "V01", 0.0, 20.167, "chain")
        seg["prompt_file"] = "prompts/seg01.md"
        (self.root / "master/transfer-plan.json").write_text(json.dumps(self.transfer([seg], "tela")), encoding="utf-8")
        self.assertTrue(st.compile_project(self.root, write=True)["ok"])
        report = st.acceptance_report(self.root)
        self.assertEqual(report["levels"]["source_timeline"]["state"], "PASS")
        self.assertEqual(report["levels"]["technical_build"]["state"], "NOT_RUN")
        self.assertEqual(report["levels"]["visual_verification"]["state"], "not_run")
        self.assertNotEqual(report["overall"], "ACCEPTED")
        (self.root / "task/gate-status.json").write_text(json.dumps({
            "schema_version": "gate-status/v3",
            "contract": {"state": "PASS", "stage": "preflight"},
        }), encoding="utf-8")
        report = st.acceptance_report(self.root)
        self.assertEqual(report["levels"]["technical_build"]["state"], "PASS")
        self.assertEqual(report["levels"]["visual_verification"]["state"], "not_run")
        self.assertEqual(report["overall"], "IN_PROGRESS")

    def test_delivery_merge_check_matches_edl_frames_and_order(self):
        spec = dict(self.spec, sources=self.spec["sources"][:1])
        seg = _seg("SEG01", "V01", 0.0, 20.167, "chain")
        plan = st.compile_execution_plan(spec, self.transfer([seg]))
        end_frame = plan["edl"][-1]["timeline_end_frame"]
        end_seconds = plan["edl"][-1]["timeline_end"]
        fps = plan["output_fps"]
        self.assertEqual(st.delivery_merge_issues(
            plan, ["SEG01"], fps=fps, frames=end_frame, seconds=end_seconds), [])
        self.assertEqual(st.delivery_merge_issues(
            plan, ["SEG01"], fps=fps, frames=end_frame, seconds=end_seconds,
            audio_seconds=end_seconds + 0.25)[0]["code"], "E_EDL_MERGE_AUDIO")
        codes = [i["code"] for i in st.delivery_merge_issues(
            plan, ["SEG01"], fps=fps, frames=end_frame + 2, seconds=end_seconds)]
        self.assertIn("E_EDL_MERGE_FRAMES", codes)
        codes = [i["code"] for i in st.delivery_merge_issues(
            plan, ["SEG01"], fps=fps + 6, frames=end_frame, seconds=end_seconds)]
        self.assertIn("E_EDL_MERGE_FPS", codes)
        codes = [i["code"] for i in st.delivery_merge_issues(
            plan, ["SEG02"], fps=fps, frames=end_frame, seconds=end_seconds)]
        self.assertIn("E_EDL_MERGE_ORDER", codes)
        self.assertEqual(st.delivery_merge_issues(
            plan, ["SEG01"], fps=fps, frames=end_frame + 2,
            seconds=end_seconds, full_scope=False), [])

    def test_missing_and_legacy_spec_never_skip_validation(self):
        for fn in (st.validate_project, st.lock_issues):
            self.assertEqual(fn(self.root)[0]["code"], "E_SHOT_SPEC_MISSING")
        self.assertEqual(st.acceptance_report(self.root)["overall"], "BLOCKED")
        (self.root / "task/shot_spec.json").write_text("{}")
        self.assertEqual(st.compile_project(self.root)["issues"][0]["code"], "E_SHOT_SPEC_LEGACY")

    def test_engine_aware_candidate_and_bounds(self):
        self.assertFalse(st.plan_segments(self.spec, "cf")["ok"])
        shot = self.spec["sources"][0]["shots"][0]
        shot["motion_phrases"] = [{"phrase_id": "P1", "kind": "body_motion", "start": 6.5, "end": 15.5}]
        self.write()
        rows = st.plan_segments(self.spec, "cf")["candidates"]
        self.assertEqual(rows[-1]["source_shots"], ["V02-SH03", "V02-SH04"])
        self.assertTrue(rows[0]["needs_continuation"])
        self.assertEqual(rows[0]["end"], rows[1]["start"])
        self.assertFalse((self.root / st.PLAN_REL).exists())
        self.assertEqual(st.plan_segments(self.spec, "tela")["candidates"][0]["end"], 20.167)
        self.spec["sources"] = self.spec["sources"][:1]
        seg = _seg("SEG01", "V01", 0, 20.167)
        self.assertEqual(st.execution_issues(self.spec, self.transfer([seg]))[0]["code"], "E_SOURCE_JOB_DURATION")
        self.assertEqual(st.execution_issues(self.spec, self.transfer([seg], "tela"),
                                             engine="comfyui")[0]["code"], "E_SOURCE_ENGINE")
        segs = [_seg("SEG01", "V01", 0, 0.4, "chain"), _seg("SEG02", "V01", 0.4, 20.167)]
        self.assertEqual(st.execution_issues(self.spec, self.transfer(segs, "tela"))[0]["code"], "E_SOURCE_JOB_DURATION")

    def test_order_omission_and_unbridged_windows(self):
        segs = [_seg("SEG01", "V01", 0, 9, "none"), _seg("SEG02", "V01", 9, 20.167)]
        self.spec["authority_policy"].update(allow_shorten=True, authorized_changes=["V01: trim"])
        errors = st.transfer_issues(self.spec, self.transfer(segs))
        self.assertTrue({"E_UNAUTHORIZED_SHORTEN", "E_CONTINUATION_NOT_DECLARED"} <= {i["code"] for i in errors})
        errors = st.transfer_issues(self.spec, self.transfer(segs[::-1]))
        self.assertIn("E_SEGMENT_OVERLAP", [i["code"] for i in errors])

    def test_source_inventory_cannot_be_shortened_by_editing_the_spec(self):
        self.write()
        facts = [dict(id=s["source_id"], duration_seconds=s["duration"], fps=s["fps"], sha256=s["sha256"])
                 for s in self.spec["sources"]]
        path = self.root / "master/motion-sequence.json"
        path.write_text(json.dumps({"sources": facts}))
        self.assertEqual(st.load_shot_spec(self.root)[1], [])
        self.write(dict(self.spec, sources=self.spec["sources"][:1]))
        self.assertEqual(st.load_shot_spec(self.root)[1][0]["code"], "E_SOURCE_FACTS")

    def test_multiple_guides_follow_source_and_never_override_disabled_slot(self):
        import gen_build_config as gbc
        self.spec["mode"] = "motion_transfer"
        self.write()
        rows = [_seg("SEG01", "V01", 0, 20.167), _seg("SEG02", "V02", 0, 5.083),
                _seg("SEG03", "V02", 5.083, 7.617), _seg("SEG04", "V02", 7.617, 8.4)]
        spec = self.transfer(rows, "tela")
        path = self.root / st.TRANSFER_REL
        policy = self.root / "task/motion-reference-policy.json"
        policy.write_text(json.dumps({"mitigation": "direct_guide", "background_risk": "low"}))
        path.write_text(json.dumps(spec))
        doc, _ = gbc.derive_transfer_segments(self.root, path)
        self.assertFalse(any("video_ref" in row for row in doc["segments"]))
        spec["engine"]["video_slot"] = True
        path.write_text(json.dumps(spec))
        doc, _ = gbc.derive_transfer_segments(self.root, path)
        self.assertEqual([r["video_ref"] for r in doc["segments"]], ["v01.mp4"] + ["v02.mp4"] * 3)
        self.assertEqual(doc["segments"][2]["source_start"], 5.083)
        plan = st.compile_execution_plan(self.spec, spec)
        self.assertFalse(st.scene_issues(plan, doc["segments"]))
        self.assertTrue(st.scene_issues(plan, doc["segments"][::-1]))
        doc["segments"][2]["source_start"] = 0
        self.assertTrue(st.scene_issues(plan, doc["segments"]))
        policy.write_text(json.dumps({"mitigation": "pose_guidance", "background_risk": "high"}))
        with self.assertRaisesRegex(gbc.GenError, "E_SOURCE_GUIDE_AMBIGUOUS"):
            gbc.derive_transfer_segments(self.root, path)

    def test_motion_recut_only_when_authorized(self):
        spec = dict(self.spec, mode="motion_transfer", sources=self.spec["sources"][1:])
        spec["authority_policy"].update(cuts="may_replan", camera="may_redesign")
        segs = [_seg("SEG01", "V02", 0, 6), _seg("SEG02", "V02", 6, 8.4)]
        plan = self.transfer(segs)
        self.assertTrue(st.execution_issues(spec, plan))
        spec["authority_policy"]["allow_add_cuts"] = True
        self.assertEqual(st.spec_issues(spec) + st.execution_issues(spec, plan), [])
        row = st.compile_execution_plan(spec, plan)["jobs"][0]
        self.assertEqual(row["generation_unit"], "director_recut")
        self.assertEqual(row["internal_cuts"], [])
        self.assertTrue(st.spec_issues(dict(spec, mode="faithful_remake")))

    def test_design_before_prompts_and_local_recompile(self):
        import review_coverage
        import artifact_compiler as ac
        self.write()
        segs = [_seg("SEG01", "V01", 0, 9, "chain"), _seg("SEG02", "V01", 9, 20.167),
                _seg("SEG03", "V02", 0, 5.083), _seg("SEG04", "V02", 5.083, 7.617),
                _seg("SEG05", "V02", 7.617, 8.4)]
        for seg in segs:
            seg["generation_strategy"]["rationale"] = dict.fromkeys(
                seg["generation_strategy"]["rationale"], "preserve the original motion across this cut")
        (self.root / st.TRANSFER_REL).write_text(json.dumps(self.transfer(segs)))
        design = ac.compile_target(self.root, "motion_transfer", prepare_only=True)
        self.assertEqual(design["status"], "COMPILED", design)
        self.assertFalse((self.root / st.LOCK_REL).exists())
        self.assertEqual(ac.compile_target(self.root, "motion_transfer")["status"], "BLOCKED")
        context = review_coverage.transfer_design(self.root)
        self.assertEqual(context["prompts/seg02.md"]["source_window"]["source_start"], 9)
        seams = context["prompts/seg02.md"]["physical_seams"]
        self.assertEqual(seams["previous"]["bridge"], "chain")
        self.assertEqual(seams["next"]["incoming"], {"source": "V02", "time": 0, "state": "entry"})
        self.assertEqual(seams["next"], context["prompts/seg03.md"]["physical_seams"]["previous"])
        segs[1]["exit_state"] = "falling"
        (self.root / st.TRANSFER_REL).write_text(json.dumps(self.transfer(segs)))
        local = review_coverage.transfer_design(self.root, segment_id="SEG03")["prompts/seg03.md"]
        self.assertEqual(local["physical_seams"]["previous"]["outgoing"]["state"], "falling")
        self.assertEqual(len(context["prompts/seg05.md"]["source_window"]["internal_cuts"]), 1)
        (self.root / "prompts").mkdir()
        for seg in segs:
            (self.root / seg["prompt_file"]).write_text("v1")
        report = st.compile_project(self.root, write=True)
        self.assertEqual(report["plan"]["shots"][0]["fragments"][1]["source_start"], 9)
        self.assertEqual(st.compile_project(self.root, write=True)["written"], [])
        (self.root / segs[0]["prompt_file"]).write_text("v2")
        self.assertTrue(st.lock_issues(self.root))
        old = report["lock"]["job_sha256"]
        new = st.compile_project(self.root, write=True)["lock"]["job_sha256"]
        self.assertEqual([k for k in new if new[k] != old[k]], ["SEG01", "SEG02"])
        self.assertFalse(st.lock_issues(self.root))

    def test_status_requires_final_stage_and_no_open_blockers(self):
        dims = dict(visual="verified", artistic="PASS", state="ACCEPTED", blocking_open=0)
        with patch.object(st, "lock_issues", return_value=[]), patch(
                "review_receipt.final_acceptance_dimensions", return_value=dims):
            gate = self.root / "task/gate-status.json"
            gate.write_text(json.dumps({"contract": {"state": "PASS", "stage": "preflight"}}))
            self.assertEqual(st.acceptance_report(self.root)["overall"], "IN_PROGRESS")
            gate.write_text(json.dumps({"contract": {"state": "PASS", "stage": "final"}}))
            dims.update(state="BLOCKED", blocking_open=1)
            self.assertEqual(st.acceptance_report(self.root)["overall"], "BLOCKED")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg required")
    def test_mixed_frame_rate_alignment_in_both_orders(self):
        from runner import run_all as runner
        clips = [self.root / f"{fps}.mp4" for fps in (24, 30)]
        for path in clips:
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            f"color=black:s=64x64:r={path.stem}:d=1", "-f", "lavfi", "-i",
                            "anullsrc=r=44100:cl=stereo:d=1", "-c:v", "libx264", "-c:a", "aac", str(path)], check=True)
        dest = self.root / "out.mp4"
        for order in (clips, clips[::-1]):
            runner.make_concat(order, dest, 24)
            video, audio = runner._merge_streams(dest)[0]
            self.assertEqual(int(video["nb_frames"]), 48)
            self.assertAlmostEqual(float(audio["duration"]), 2, delta=1 / 24)

    def test_artifact_compiler_emits_execution_plan_and_lock(self):
        self.spec["sources"] = self.spec["sources"][:1]
        self.write()
        (self.root / "prompts").mkdir()
        (self.root / "prompts/seg01.md").write_text("prompt", encoding="utf-8")
        seg = _seg("SEG01", "V01", 0.0, 20.167, "chain")
        seg["prompt_file"] = "prompts/seg01.md"
        (self.root / "master/transfer-plan.json").write_text(json.dumps(self.transfer([seg], "tela")), encoding="utf-8")
        import artifact_compiler as ac
        state, issues, outputs = ac._compute_transfer(self.root)
        self.assertEqual(state, "READY", issues)
        self.assertIn("task/execution-plan.json", outputs)
        self.assertIn("task/source-plan-lock.json", outputs)
        self.assertIn("_fact", outputs)
        self.assertEqual(len(json.loads(outputs["task/execution-plan.json"])["jobs"]), 1)


if __name__ == "__main__":
    unittest.main()