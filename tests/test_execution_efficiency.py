# -*- coding: utf-8 -*-
"""Execution Efficiency Refactor (Batches A–F) regression tests.

Covers: reading execution card/resume, route-scoped contract identity,
structured errors, contract describe/scaffold/validate, local checks/time code,
deterministic compilation, audit shell/coverage sync, audio facts, metrics,
and optional parallel scheduling.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import artifact_compiler as ac  # noqa: E402
import contract_service as cs  # noqa: E402
import local_check as lc  # noqa: E402
import reading_receipt as rr  # noqa: E402
import review_coverage as rc  # noqa: E402
import run_metrics as rm  # noqa: E402
import scheduler  # noqa: E402
import timeunits as tu  # noqa: E402
from h3_rules import prompt_contract, syntax  # noqa: E402


def write_json(path: Path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def write_text(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def scaffold_dance_project(root: Path):
    """Schema-valid dance composition/storyboard based on the shipped templates."""
    comp = json.loads((REPO / "dance-quality-system/templates/composition.template.json").read_text(encoding="utf-8"))
    sb = json.loads((REPO / "dance-quality-system/templates/storyboard.template.json").read_text(encoding="utf-8"))
    seg1 = comp["segments"][0]
    seg2 = copy.deepcopy(seg1)
    seg2["id"] = "SEG02"
    seg2["motions"][0]["id"] = "M02"
    comp["segments"].append(seg2)
    sseg1 = sb["segments"][0]
    sseg2 = copy.deepcopy(sseg1)
    sseg2["id"] = "SEG02"
    sseg2["shots"][0]["id"] = "SEG02-SH01"
    sseg2["shots"][0]["motion_refs"] = ["M02"]
    sb["segments"].append(sseg2)
    write_json(root / "task/dance-composition.json", comp)
    write_json(root / "task/storyboard.json", sb)
    write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "prompts"})
    return comp, sb


class StageTransactionTests(unittest.TestCase):
    def test_brief_has_working_commands_and_bounded_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for route in ("dance", "drama", "motion_transfer", "galgame"):
                write_json(root/"project.manifest.json", {"mode": route, "delivery_scope": "design_only"})
                def query(*args):
                    return json.loads(subprocess.check_output([
                        sys.executable, "-B", "-X", "utf8", str(REPO/"scripts/h3av.py"),
                        "task", "next", str(root), "--json", *args]))
                short = query("--brief")
                self.assertEqual(set(short), {"agent_head"})
                head = short["agent_head"]
                self.assertTrue(head["required_outputs"])
                if route == "galgame":
                    self.assertEqual(head["director"], "galgame-director")
                    self.assertIn("--skill galgame-director", head["commands"]["reading_plan"])
                    self.assertNotIn("reading_open", head["commands"])
                    self.assertNotIn("build_after_fix", head["decision_commands"])
                else:
                    self.assertIn("reading open", head["commands"]["reading_open"])
                self.assertTrue(head["commands"]["recheck"].endswith("--brief"))
                self.assertEqual(head["recovery_status"], "ON_DEMAND")
                self.assertIn("reading page", head["read_source"])
                recovery = query("--section", "recovery")
                self.assertIn("recovery_context", recovery)
                self.assertNotIn("stage_context", recovery)
                self.assertEqual(recovery["action"], head["action"])
                sources = query("--section", "sources")
                self.assertIn("stage_context", sources)
                self.assertNotIn("recovery_context", sources)

    def test_case_repairs_are_narrow(self):
        motions = [{"origin": "original"}, {"origin": "adapted"}, {"origin": "original", "source": "keep"}]
        d = {"segments": [{"motions": motions}]}
        self.assertEqual(ac._normalize_design("dance_composition", d), 1)
        self.assertIsNone(motions[0]["source"])
        self.assertNotIn("source", motions[1])
        self.assertEqual(motions[2]["source"], "keep")
        rhythm = {"intentional_pauses": ["停顿一", "停顿二"]}
        self.assertEqual(ac._normalize_design("art_direction", {"director_intent": {"rhythm": rhythm}}), 1)
        self.assertEqual(rhythm["intentional_pauses"], "停顿一\n停顿二")

    def test_structured_edit_plan_commit_idempotence_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            comp, board = scaffold_dance_project(root)
            path = root / "task/storyboard.json"
            previous = path.read_bytes()
            op = {"op": "set", "target": "storyboard", "selector": {"shot_id": "SEG01-SH01"},
                  "field": "music_event", "value": "拍点落在回身时"}
            request = {"operations": [op]}
            self.assertFalse(ac.apply_design(root, "dance", request)["applied"])
            self.assertEqual(path.read_bytes(), previous)
            invalid = {"operations": [op, dict(op, field="end", value="bad")]}
            with self.assertRaises(ValueError):
                ac.apply_design(root, "dance", invalid, write=True)
            self.assertEqual(path.read_bytes(), previous)
            self.assertTrue(ac.apply_design(root, "dance", request, write=True)["applied"])
            self.assertFalse(ac.apply_design(root, "dance", request, write=True)["applied"])
            self.assertEqual(json.loads(path.read_bytes())["segments"][0]["shots"][0]["music_event"], op["value"])
            for target in ("prompt_audit", "gate_status", "../escape", "segment_plan"):
                with self.assertRaises(ValueError):
                    ac.apply_design(root, "dance", {"artifacts": {target: {}}}, write=True)
            with self.assertRaises(ValueError):
                ac.apply_design(root, "dance", {"expected_sha256": {"storyboard": "old"}}, write=True)
            with self.assertRaisesRegex(ValueError, "locked"):
                ac.apply_design(root, "dance", {"artifacts": {"dance_composition": dict(comp, permission={})}}, write=True)

    def test_mid_commit_failure_restores_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a").write_bytes(b"before")
            original = os.replace
            def fail_second(src, dest):
                if Path(dest).name == "b":
                    raise OSError("injected")
                original(src, dest)
            with patch("os.replace", side_effect=fail_second), self.assertRaises(RuntimeError):
                ac._atomic_commit(root, {"a": b"new", "b": b"other"})
            self.assertEqual((root / "a").read_bytes(), b"before")
            self.assertFalse((root / "b").exists())

    def test_bind_only_declared_asset_role_and_segment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "reference/ref.png", "fixture")
            write_json(root / "assets/manifest.json", {"assets": [{"asset_id": "A1", "path": "reference/ref.png"}]})
            row = {"label": "<Picture 1>", "asset_id": "A1", "role": "identity", "source": "reference/ref.png",
                   "effective_scope": ["SEG01"]}
            mapping = {"assets": [row], "per_segment": {"SEG01": {}, "SEG02": {}}}
            op = {"op": "bind_asset", "target": "SEG01", "asset_id": "A1", "role": "identity"}
            ac._bind_asset(root, mapping, op)
            ac._bind_asset(root, mapping, op)
            self.assertEqual(mapping["per_segment"]["SEG01"]["add"], ["<Picture 1>"])
            for bad in (dict(op, target="SEG02"), dict(op, role="costume")):
                with self.assertRaises(ValueError):
                    ac._bind_asset(root, mapping, bad)

    def test_advance_respects_scope_and_stops_without_receipts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "design_only"})
            base = [sys.executable, "-B", str(REPO / "scripts/h3av.py"), "task", "advance", str(root)]
            plan = subprocess.run(base + ["--plan", "--json"], capture_output=True)
            self.assertEqual(json.loads(plan.stdout)["stop_reason"], "PLANNED")
            self.assertFalse((root / "task").exists())
            for options, expected in ((["--until", "prompts", "--refresh-sources"], "NEEDS_SOURCE_READING"),
                                      (["--prepare"], "NEEDS_USER_AUTHORIZATION")):
                proc = subprocess.run(base + options, capture_output=True)
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertEqual(json.loads(proc.stdout)["stop_reason"], expected)
            self.assertFalse((root / "task/reading-receipt.json").exists())
            self.assertFalse((root / "prompts").exists())

    def test_section_cursor_and_stale_binding(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(rr, "REPO", Path(tmp)):
            doc = Path(tmp) / "source.md"
            write_text(doc, "# A\n## B\n正文\n## C\n后文\n")
            plan = {"current": [{"path": "source.md"}], "on_demand": [], "route": "dance", "stage": "design"}
            page = rr.reading_page(plan, "source.md", section="B", max_lines=1)
            more = rr.reading_page(plan, "source.md", cursor=page["next_cursor"])
            self.assertEqual(page["text"] + more["text"], "## B\n正文\n")
            write_text(doc, "# A\n## B\n变化\n## C\n后文\n")
            with self.assertRaises(ValueError):
                rr.reading_page(plan, "source.md", cursor=page["next_cursor"])

    def test_metrics_append_and_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rm.record(root, "first")
            with patch.object(Path, "read_text", side_effect=AssertionError("append must not read history")):
                rm.record(root, "second")
            with patch.object(rm, "ROTATE_BYTES", 1):
                rm.record(root, "third")
            self.assertEqual(rm.summary(root)["events"], {"first": 1, "second": 1, "third": 1})

    def test_incremental_deletion_and_exact_crlf(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "task/storyboard.json"
            path.parent.mkdir()
            path.write_bytes(b"{}\r\n")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            write_json(root / "task/gate-status.json", {"schema_version": "gate-status/v3",
                       "contract": {"evidence": [{"path": "task/storyboard.json", "artifact_sha256": digest}]}})
            self.assertEqual(lc.check_changed(root, "dance")["state"], "NO_CHANGES")
            path.unlink()
            self.assertEqual(lc.check_changed(root, "dance")["state"], "BLOCKED")


class ReadingExecutionTests(unittest.TestCase):
    def test_execution_card_is_bounded_and_index_only(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_text(root / "skills/alpha/SKILL.md", "核心执行卡 A\n" * 20)
            write_text(root / "skills/beta/SKILL.md", "核心执行卡 B\n" * 20)
            write_text(root / "core/long.md", "长专业规则\n" * 2000)
            plan = {"route": "dance", "stage": "design",
                    "current": [{"path": "skills/alpha/SKILL.md", "why": "核心"},
                                {"path": "core/long.md", "why": "专业规则"},
                                {"path": "skills/beta/SKILL.md", "why": "核心"}],
                    "on_demand": []}
            with patch.object(rr, "REPO", root):
                card = rr.stage_execution_card(plan, max_bytes=1024)
            self.assertEqual(card["status"], "EXECUTION_CARD")
            self.assertLessEqual(card["source_bytes"], 1024)
            self.assertEqual([p["path"] for p in card["execution_cards"]],
                             ["skills/alpha/SKILL.md", "skills/beta/SKILL.md"])
            self.assertEqual(len(card["sources_index"]), 3)
            self.assertEqual(card["pending_sections"], ["core/long.md"])
            self.assertIn("core/long.md", [i["path"] for i in card["sources_index"]])
            self.assertNotIn("长专业规则\n长专业规则", json.dumps(card, ensure_ascii=False))

    def test_route_scoped_identity_tolerates_unrelated_contract_change(self):
        route_hash = rr.route_contract_sha256("dance")
        self.assertEqual(route_hash, rr.route_contract_sha256("dance"))
        self.assertNotEqual(route_hash, rr.route_contract_sha256("drama"))
        current = rr._identity("dance", "full_music_mv")
        unrelated = dict(current, contract_sha256="old-global-hash")
        self.assertTrue(rr._identity_compatible(unrelated, current))
        affected = dict(current, contract_sha256="old-global-hash",
                        route_contract_sha256="different-route-slice")
        self.assertFalse(rr._identity_compatible(affected, current))
        self.assertFalse(rr._identity_compatible(dict(current, route="drama"), current))
        self.assertTrue(rr._identity_compatible(
            dict(current, contract_sha256="x", route_contract_sha256=None), current) is False)

    def test_verify_stages_reports_changes_and_skill_reload_flag(self):
        intake = {"files": [{"path": "skills/dance-director/SKILL.md", "sha256": "a"},
                            {"path": "task/creative_context.json", "sha256": "c1"}],
                  "detail_sources": [], "engine": None}
        design = {"files": [{"path": "skills/dance-choreography/SKILL.md", "sha256": "b"}],
                  "detail_sources": [], "engine": None}
        stored = {"intake": copy.deepcopy(intake), "design": copy.deepcopy(design)}

        def fake_stage_record(root, route, stage, readings=None, _fingerprints=None):
            if stage == "intake":
                rec = copy.deepcopy(intake)
                rec["files"][0]["sha256"] = "a2"  # skill source changed
                rec["files"][1]["sha256"] = "c2"  # project state changed
                return rec
            return copy.deepcopy(design)

        doc = {"stages": stored}
        with patch.object(rr, "stage_record", side_effect=fake_stage_record), \
                patch.object(rr, "reading_plan", return_value={"delivery_scope": "prompts"}):
            issues = rr.verify_stages(Path("."), "dance", doc, "design")
        self.assertEqual(len(issues), 1)
        issue = issues[0]
        self.assertEqual(issue["code"], "E_READING_STAGE_STALE")
        self.assertEqual(issue["stage"], "intake")
        self.assertEqual(issue["changes"]["modified"],
                         ["skills/dance-director/SKILL.md", "task/creative_context.json"])
        self.assertTrue(issue["changes"]["requires_source_reload"])
        self.assertIn("skill_source", issue["changes"]["changed_kinds"])
        self.assertIn("project_state", issue["changes"]["changed_kinds"])
        self.assertFalse(issue["requires_intake_reset"])

    def test_project_state_only_change_does_not_require_skill_reload(self):
        rec = {"files": [{"path": "task/creative_context.json", "sha256": "old"}],
               "detail_sources": [], "engine": None}
        current = {"files": [{"path": "task/creative_context.json", "sha256": "new"}],
                   "detail_sources": [], "engine": None}
        diff = rr._record_diff(rec, current)
        self.assertEqual(diff["modified"], ["task/creative_context.json"])
        self.assertFalse(diff["requires_source_reload"])

    def test_verify_receipt_missing_and_status_resume_shape(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "prompts"})
            issues = rr.verify_receipt(root, "dance")
            self.assertEqual(issues[0]["code"], "E_READING_RECEIPT_MISSING")
            status = rr.reading_status(root, "dance", "full_music_mv", "design")
            self.assertEqual(status["status"], "NO_RECEIPT")
            resume = rr.reading_resume(root, "dance", "full_music_mv", "design")
            self.assertEqual(resume["status"], "NO_RECEIPT")
            self.assertIn("next", resume)
            self.assertNotIn("stage_context", resume)


class ContractServiceTests(unittest.TestCase):
    def test_drama_draft_and_all_transaction_errors(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_json(root / "project.manifest.json", {"project_id": "draft", "mode": "drama"})
            data = cs.scaffold_artifact(root, "drama", "drama_plan", scope="prompts")
            draft = json.loads(data["content"])
            self.assertEqual(draft["schema_version"], "drama-director-plan/v2")
            self.assertEqual(draft["status"], "draft")
            self.assertIn("locked_rationale", data["row_templates"]["cameraDesign"])
            scene = draft["scenes"][0]
            self.assertEqual(scene["scene_timeline"]["actor_events"], [])
            self.assertIn("state_timeline", scene["blocking"])
            self.assertFalse((root / data["path"]).exists())
            with self.assertRaises(ac.DesignValidationError) as exc:
                ac.apply_design(root, "drama", {"artifacts":{"drama_plan":draft}}, write=True)
            self.assertGreater(len(exc.exception.issues), 3)
            self.assertFalse((root / data["path"]).exists())
            write_json(root / data["path"], draft)
            result = cs.validate_artifact(root, "drama", "drama_plan", scope="prompts")
            self.assertTrue(any(i.get("allowed_values") for i in result["issues"]))
            job = scene["jobs"][0]
            job.update(scene_time_range=[0, 5], shot_refs=None)
            scene["shots"][0]["scene_end"] = 5
            draft["voice_profiles"] = [{"voice_description":"dry measured tone"}]
            self.assertGreater(ac._normalize_design("drama_plan", draft), 0)
            self.assertEqual(job["shot_refs"], ["SC01-SH01"])
            self.assertEqual(job["duration_seconds"], 5)
            self.assertEqual(ac._normalize_design("drama_plan", draft), 0)

    def test_prompt_local_check_uses_only_current_speakers(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            job = {"h3_mode":"Ref2VA","scene_time_range":[0,6],"shot_refs":["SH01"]}
            scene = {"jobs":[job], "scene_timeline":{"dialogue_events":[{"start":1,"line_id":"L"}]}}
            plan = {"schema_version":"drama-director-plan/v2","scenes":[scene],
                    "dialogue_lines":[{"line_id":"L","voice_profile_id":"V"}],
                    "voice_profiles":[{"voice_id":"V","voice_description":"quiet steady voice"}]}
            write_json(root / "task/drama/drama-plan.json", plan)
            target = root / "prompts/job01.md"
            write_text(target, """## H3 BODY
summary: test
detailed_description:
[Shot 1] Waits.""")
            codes = {i["code"] for i in cs.validate_prompt_file(root, "drama", target)["issues"]}
            self.assertTrue({"E_SECTION_MISSING","E_VOICE_DESCRIPTION_MISMATCH"} <= codes, codes)
            original = target.read_text(encoding="utf8")
            write_text(target, original + " Quiet steady voice: line")
            self.assertFalse(any(i["code"] == "E_VOICE_DESCRIPTION_MISMATCH"
                                 for i in cs.validate_prompt_file(root, "drama", target)["issues"]))
            write_text(target, original)
            plan["audio_strategy"] = "dialogue_drive"
            write_json(root / "task/drama/drama-plan.json", plan)
            self.assertFalse(any(i["code"] == "E_VOICE_DESCRIPTION_MISMATCH"
                                 for i in cs.validate_prompt_file(root, "drama", target)["issues"]))

    def test_describe_lists_artifact_contract_and_legal_routine_ids(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            doc = cs.describe_artifact(root, "dance", "dance_composition", scope="prompts")
            self.assertEqual(doc["authority"], "creative_source")
            self.assertEqual(doc["requirement"], "REQUIRED")
            self.assertTrue(doc["template"].endswith("composition.template.json"))
            self.assertIn("segments", doc["schema"]["properties"])
            res = doc["available_resources"]
            self.assertGreater(len(res["routine_ids"]), 0)
            self.assertTrue(res["original_choreography"]["allowed"])
            self.assertIn("knowledge search", res["motion_chain_catalog"]["query"])
            # Cross-route artifact id is rejected, not silently guessed.
            with self.assertRaises(ValueError):
                cs.describe_artifact(root, "dance", "not_an_artifact")

    def test_scaffold_fills_only_deterministic_facts(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "prompts",
                                                         "project_id": "P-7", "title": "测试作品"})
            doc = cs.scaffold_artifact(root, "dance", "dance_composition")
            body = json.loads(doc["content"])
            self.assertEqual(body["work"]["id"], "P-7")
            self.assertEqual(body["work"]["title"], "测试作品")
            # No measured audio facts yet → template sample numbers are cleared, not faked.
            self.assertIsNone(body["work"]["bpm"])
            self.assertIsNone(body["work"]["duration_seconds"])
            self.assertIn("work.bpm", doc["missing_facts"])
            self.assertIn("work.duration_seconds", doc["missing_facts"])
            self.assertNotIn("work.bpm", doc["deterministic_facts_filled"])
            write_json(root / "task/music-analysis.json", {"bpm": 123.4, "duration_seconds": 181.5,
                                                           "file": "assets/song.mp3"})
            doc2 = cs.scaffold_artifact(root, "dance", "dance_composition")
            body2 = json.loads(doc2["content"])
            self.assertEqual(body2["work"]["bpm"], 123.4)
            self.assertEqual(body2["work"]["duration_seconds"], 181.5)
            self.assertEqual(body2["work"]["music"]["file"], "assets/song.mp3")
            self.assertIn("work.bpm", doc2["deterministic_facts_filled"])

    def test_validate_artifact_reports_missing_and_schema_paths(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "prompts"})
            missing = cs.validate_artifact(root, "dance", "dance_composition")
            self.assertEqual(missing["state"], "MISSING")
            self.assertFalse(missing["full_gate"])
            write_json(root / "task/dance-composition.json", {"schema": "wrong"})
            bad = cs.validate_artifact(root, "dance", "dance_composition")
            self.assertEqual(bad["state"], "BLOCKED")
            self.assertTrue(any(i["code"] == "E_SCHEMA_INVALID" and "json_path" in i.get("location", {})
                                for i in bad["issues"]))


class StructuredErrorAndTimeTests(unittest.TestCase):
    def _prompt(self, root: Path, body: str, idx: int = 1):
        path = root / f"prompts/seg{idx:02d}.md"
        write_text(path, "# seg\n\n## H3 BODY\n" + body)
        return path

    def test_first_shot_timestamp_accumulates_with_other_errors_and_lines(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            comp, sb = scaffold_dance_project(root)
            sb["segments"] = [sb["segments"][0]]
            seg = sb["segments"][0]
            seg["seconds"] = 10.0
            seg["shots"] = [{"id": "SEG01-SH01", "start": 0.0, "end": 5.0, "size": "full",
                             "start_state": "a", "end_state": "b", "camera": {"movement": "固定"}},
                            {"id": "SEG01-SH02", "start": 5.0, "end": 10.0, "size": "close_up",
                             "start_state": "b", "end_state": "c", "camera": {"movement": "固定"}}]
            write_json(root / "task/dance-composition.json", comp)
            write_json(root / "task/storyboard.json", sb)
            text = (
                "Picture: <Picture 1> ref image\n"
                "Audio: <Audio 1> 10s music\n"
                "Duration: 10s\n\n"
                "Style: cinematic\n\n"
                "Shot:\n"
                "[Shot 1] 00:02.200 她转身\n"
                "[Shot 2] At 00:12.500 她停住\n"
            )
            path = self._prompt(root, text)
            issues = prompt_contract.validate_prompt_shots(path, 1, "dance", root)
            codes = {i.code for i in issues}
            self.assertIn("E_SHOT_FIRST_TS", codes)
            self.assertIn("E_SHOT_BEYOND", codes)  # independent error still surfaced in same run
            first = next(i for i in issues if i.code == "E_SHOT_FIRST_TS")
            as_dict = first.as_dict()
            self.assertEqual(as_dict["location"]["shot"], 1)
            self.assertIsInstance(as_dict["location"]["line"], int)
            self.assertEqual(as_dict["repair_class"], "semantic_preserving")
            self.assertEqual(as_dict["actual"], "00:02.200")

    def test_local_file_check_structured_and_never_signs_gate(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            scaffold_dance_project(root)
            body = ("Picture: <Picture 1>\nAudio: <Audio 1>\nDuration: 10s\n\nStyle: x\n\nShot:\n"
                    "[Shot 1] At 00:01.000 起\n")
            self._prompt(root, body)
            res = lc.check_file(root, "dance", "prompts/seg01.md")
            self.assertFalse(res["full_gate"])
            self.assertEqual(res["state"], "BLOCKED")
            self.assertTrue(any(i["code"] == "E_SHOT_FIRST_TS" for i in res["issues"]))
            self.assertFalse((root / "task/gate-status.json").exists())

    def test_changed_check_uses_baseline_and_detects_modification(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            scaffold_dance_project(root)
            self._prompt(root, "Picture: <Picture 1>\nAudio: <Audio 1>\nDuration: 10s\n\nStyle: x\n\n"
                               "Shot:\n[Shot 1] 起\n")
            first = lc.check_changed(root, "dance")
            self.assertEqual(first["baseline"], "MISSING")
            self.assertIn(first["state"], ("PASS", "BLOCKED"))
            self.assertTrue(any(c["path"] == "prompts/seg01.md" for c in first["changed"]))
            # Write a gate-status v3 baseline with current hashes.
            evidence = []
            for p in [root / "task/storyboard.json", root / "task/dance-composition.json",
                      root / "prompts/seg01.md"]:
                evidence.append({"artifact_id": "x", "path": p.relative_to(root).as_posix(),
                                 "artifact_sha256": lc._sha(p)})
            write_json(root / "task/gate-status.json",
                       {"schema_version": "gate-status/v3", "contract": {"evidence": evidence}})
            again = lc.check_changed(root, "dance")
            self.assertEqual(again["state"], "NO_CHANGES")
            write_text(root / "prompts/seg01.md", "changed")
            parallel = lc.check_changed(root, "dance", parallel=True)
            self.assertTrue(parallel["parallel"])
            self.assertIn("prompts/seg01.md", [c["path"] for c in parallel["changed"]])

    def test_timeunits_exact_frames_and_milliseconds(self):
        self.assertEqual(tu.frame_to_ms(24, "24000/1001"), 1001)
        self.assertEqual(tu.ms_to_frame(1001, "24000/1001"), 24)
        self.assertEqual(tu.seconds_to_ms(1.0005), 1001)
        self.assertEqual(tu.format_h3_ms(62200), "01:02.200")
        self.assertEqual(tu.parse_clock_ms("At 01:02.200"), 62200)
        self.assertEqual(tu.parse_clock_ms("01:02.2"), 62200)
        self.assertIsNone(tu.parse_clock_ms("01:99.000"))
        self.assertTrue(tu.within_window(1000, 0, 1000))
        self.assertFalse(tu.within_window(1001, 0, 1000))

    def test_syntax_parse_shots_reports_line_and_clocks(self):
        parsed = syntax.parse_shots("[Shot 1] 00:00.000–00:01.000 x\n[Shot 2] At 00:01.000 y\n[Shot 3] At 00:00.500 z")
        codes = [e["code"] for e in parsed.errors]
        self.assertIn("E_SHOT_FIRST_TIMESTAMP", codes)
        self.assertIn("E_SHOT_TIME_ORDER", codes)
        self.assertTrue(all("line" in e for e in parsed.errors))


class CompilerTests(unittest.TestCase):
    def test_dance_compile_is_transactional_idempotent_and_refuses_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            scaffold_dance_project(root)
            (root / "task/audio").mkdir(parents=True)
            (root / "task/audio/seg01.mp3").write_bytes(b"a1")
            (root / "task/seg02.mp3").write_bytes(b"a2")
            write_json(root / "task/cuts_manifest.json", {"segments": [
                {"audio_file": "task/audio/seg01.mp3"}, {"file": "seg02.mp3"}]})
            first = ac.compile_target(root, "dance")
            self.assertEqual(first["status"], "COMPILED", first)
            out = root / "task/segment-plan.json"
            self.assertTrue(out.is_file())
            snapshot = out.read_bytes()
            second = ac.compile_target(root, "dance")
            self.assertEqual(second["status"], "UNCHANGED", second)
            self.assertEqual(out.read_bytes(), snapshot)
            # Invalid schema → BLOCKED and no write.
            comp = json.loads((root / "task/dance-composition.json").read_text(encoding="utf-8"))
            comp["segments"] = "not-an-array"
            write_json(root / "task/dance-composition.json", comp)
            blocked = ac.compile_target(root, "dance")
            self.assertEqual(blocked["status"], "BLOCKED")
            self.assertTrue(blocked["issues"])
            self.assertEqual(out.read_bytes(), snapshot)

    def test_compile_detects_input_change_during_compute(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            scaffold_dance_project(root)
            (root / "task/audio").mkdir(parents=True)
            (root / "task/audio/seg01.mp3").write_bytes(b"a1")
            (root / "task/seg02.mp3").write_bytes(b"a2")
            write_json(root / "task/cuts_manifest.json", {"segments": [
                {"audio_file": "task/audio/seg01.mp3"}, {"file": "seg02.mp3"}]})
            real = ac._compute_dance

            def mutating(r):
                out = real(r)
                # simulate a concurrent author edit during compile
                p = r / "task/storyboard.json"
                p.write_text(p.read_text(encoding="utf-8").replace("SEG02", "SEG02 "), encoding="utf-8")
                return out

            with patch.dict(ac.COMPUTERS, {"dance": mutating}):
                result = ac.compile_target(root, "dance")
            self.assertEqual(result["status"], "CONFLICT")
            self.assertFalse((root / "task/segment-plan.json").exists())

    def test_galgame_compile_writes_visual_plan(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_json(root / "task/galgame/story-master.json", {
                "schema_version": "galgame-story-master/v1", "unit": "u1",
                "source": {"title": "测试标题", "canon_ledger": "task/galgame/canon.jsonl",
                           "adaptation_policy": "strict"},
                "constraints": {"visual_style": "anime style illustration with soft light",
                                "aspect": "16:9"},
                "characters": [{"id": "CH01", "name": "阿明",
                                "identity_anchor": "黑色短发，蓝色校服，身形瘦高，眼神坚定"}],
                "locations": [{"id": "LOC01", "name": "房间",
                               "scene_anchor": "靠窗的书桌与书架，午后暖光洒在地板上"}],
                "scenes": [{"id": "SC01", "title": "开场", "location": "LOC01",
                            "characters": ["CH01"],
                            "beats": [{"id": "B01", "kind": "dialogue",
                                       "purpose": "建立人物与场景关系的基本信息"}],
                            "assets": ["A001"]}],
                "route_graph": {"entry": "ND01",
                                "nodes": [{"id": "ND01", "type": "dialogue", "scene": "SC01"}],
                                "endings": [{"id": "END01", "label": "普通结局", "node": "ND01"}]},
                "asset_plan": [{"id": "A001", "kind": "background",
                                "prompt_brief": "房间靠窗书桌与书架，午后暖光"}],
            })
            write_json(root / "galgame.json", {
                "project": {"id": "g", "title": "g"}, "start_node": "ND01",
                "assets": [{"id": "A001", "kind": "background", "file": "assets/bg.png", "prompt": "x"}],
                "nodes": [{"id": "ND01", "type": "dialogue", "text": "a", "background": "A001"}],
            })
            res = ac.compile_target(root, "galgame")
            self.assertEqual(res["status"], "COMPILED", res)
            self.assertTrue((root / "task/galgame/visual-plan.json").is_file())


class AuditAssemblyTests(unittest.TestCase):
    def _basis(self, targets, basis_sha="B1", prompts_sha="P1"):
        return {"route": "dance", "review_receipt_path": "task/prompt-audit.md",
                "basis_sha256": basis_sha, "prompt_sha256": prompts_sha,
                "review_targets": targets,
                "inputs": [{"path": "task/storyboard.json", "state": "PRESENT", "sha256": "x"}]}

    def test_sync_initializes_shell_and_registers_pending_batch(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "prompts").mkdir()
            (root / "prompts/seg01.md").write_text("p1", encoding="utf-8")
            (root / "prompts/seg02.md").write_text("p2", encoding="utf-8")
            targets = {"prompts/seg01.md": hashlib.sha256(b"p1").hexdigest(),
                       "prompts/seg02.md": hashlib.sha256(b"p2").hexdigest()}
            basis = self._basis(targets)
            res = rc.sync_pending(root, basis)
            audit = (root / "task/prompt-audit.md").read_text(encoding="utf-8")
            self.assertTrue(res["initialized"])
            self.assertIn("审计依据 SHA256：B1", audit)
            self.assertIn("审计对象 SHA256：P1", audit)
            self.assertIn("G1 结论：NOT_RUN", audit)
            self.assertIn("评审调用：NO_CALL_RECORDED", audit)
            self.assertNotIn("<填写提示词文件", audit)
            rows = [json.loads(m.group(1)) for m in
                    __import__("re").finditer(r"(?m)^审核批次：(.+)$", audit)]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["status"], "NOT_RUN")
            self.assertEqual(set(rows[0]["files"]), set(targets))
            self.assertNotIn("PASS", [r.get("status") for r in rows])

    def test_sync_adjusts_coverage_on_add_remove_rename(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "prompts").mkdir()
            (root / "prompts/seg01.md").write_text("p1", encoding="utf-8")
            t1 = {"prompts/seg01.md": hashlib.sha256(b"p1").hexdigest()}
            rc.sync_pending(root, self._basis(t1))
            # rename seg01 -> seg10 and add seg02
            (root / "prompts/seg01.md").unlink()
            (root / "prompts/seg10.md").write_text("p1", encoding="utf-8")
            (root / "prompts/seg02.md").write_text("p2", encoding="utf-8")
            t2 = {"prompts/seg10.md": hashlib.sha256(b"p1").hexdigest(),
                  "prompts/seg02.md": hashlib.sha256(b"p2").hexdigest()}
            res = rc.sync_pending(root, self._basis(t2))
            self.assertEqual(res["removed_files"], ["prompts/seg01.md"])
            self.assertEqual(res["added_files"], ["prompts/seg02.md", "prompts/seg10.md"])
            audit = (root / "task/prompt-audit.md").read_text(encoding="utf-8")
            self.assertNotIn("prompts/seg01.md", audit)
            rows = [json.loads(m.group(1)) for m in
                    __import__("re").finditer(r"(?m)^审核批次：(.+)$", audit)]
            covered = set()
            for norm in rows:
                covered.update(norm["files"])
                self.assertNotEqual(norm.get("status"), "PASS")
            self.assertEqual(covered, set(t2))

    def test_sync_invalidates_batches_when_design_or_prompt_changes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "prompts").mkdir()
            p = root / "prompts/seg01.md"
            p.write_text("p1", encoding="utf-8")
            t1 = {"prompts/seg01.md": hashlib.sha256(b"p1").hexdigest()}
            rc.sync_pending(root, self._basis(t1))
            audit_path = root / "task/prompt-audit.md"
            text = audit_path.read_text(encoding="utf-8")
            # Pretend the reviewer had PASSed the batch with real prose.
            row = json.loads(__import__("re").search(r"(?m)^审核批次：(.+)$", text).group(1))
            row["status"] = "PASS"
            text = __import__("re").sub(r"(?m)^审核批次：.+$",
                                        "审核批次：" + json.dumps(row, ensure_ascii=False) +
                                        "\n\n已实际复核提示词与分镜。\n", text)
            text = text.replace("G2 结论：NOT_RUN", "G2 结论：PASS")
            audit_path.write_text(text, encoding="utf-8")
            # Prompt edited → batch must drop to NOT_RUN, never keep PASS.
            p.write_text("p1 edited", encoding="utf-8")
            t2 = {"prompts/seg01.md": hashlib.sha256(b"p1 edited").hexdigest()}
            res = rc.sync_pending(root, self._basis(t2, basis_sha="B2"))
            self.assertTrue(res["design_changed"])
            self.assertEqual(res["invalidated_files"], ["prompts/seg01.md"])
            new_text = audit_path.read_text(encoding="utf-8")
            self.assertIn("G2 结论：NOT_RUN", new_text)
            self.assertIn("G3 结论：NOT_RUN", new_text)
            row2 = json.loads(__import__("re").search(r"(?m)^审核批次：(.+)$", new_text).group(1))
            self.assertEqual(row2["status"], "NOT_RUN")
            self.assertEqual(row2["basis_sha256"], "B2")


class CacheMetricsParallelTests(unittest.TestCase):
    def test_dual_driver_role_and_cut_reuse(self):
        import shutil
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("requires ffmpeg and ffprobe")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for hz in (400, 800):
                subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={hz}:duration=24",
                                root / f"{hz}.wav"], check=True)
            write_text(root / "a.srt", "1\n00:00:01,000 --> 00:00:04,000\nfirst\n\n2\n00:00:14,000 --> 00:00:17,000\nsecond\n")
            for i in range(2):
                proc = subprocess.run([sys.executable, "-X", "utf8", "-B",
                    REPO / "tools/audio-lyric-splitter/scripts/cut_by_lyrics.py",
                    "--audio", root / "400.wav", "--driver-audio", root / "800.wav",
                    "--driver-role", "instrumental", "--srt", root / "a.srt", "--bpm", "120",
                    "--first-beat", "0", "--outdir", root / "task", "--zip", root / "dual.zip"],
                    capture_output=True, encoding="utf8")
                self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
                self.assertEqual(proc.stdout.count("已复用"), 2 * i)
            cuts = json.loads((root / "task/cuts_manifest.json").read_bytes())
            self.assertEqual(cuts["meta"]["driver_role"], "instrumental")
            import zipfile
            with zipfile.ZipFile(root / "dual.zip") as archive:
                self.assertEqual(set(archive.namelist()), {"cuts_manifest.json"} |
                    {c[k] for c in cuts["segments"] for k in ("file", "audio_driver_file")})
            for cut in cuts["segments"]:
                self.assertNotEqual(cut["audio_sha256"], cut["audio_driver_sha256"])
                self.assertEqual(cut["samples"], cut["audio_driver_samples"])
                self.assertTrue(cut["audio_driver_file"].endswith("_instrumental.wav"))

    def test_director_search_is_bounded_and_scoped(self):
        import knowledge_architecture as ka
        for query in ("原唱", "快切", "长镜头", "多人对白", "武打", "遮挡"):
            hit = ka.director_search([query], route="dance", limit=1)["matches"]
            self.assertEqual(len(hit), 1)
            self.assertFalse(hit[0]["local_verified"])
            self.assertIn("片段", hit[0]["text"])
        self.assertFalse(ka.director_search(["missing-example"])["matches"])

    def test_cut_cli_default_window_and_repeat(self):
        import shutil, zipfile, subprocess
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("requires ffmpeg and ffprobe")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "cut"
            out.mkdir()
            (out / "seg-old.mp3").write_bytes(b"old")
            (root / "a.srt").write_text("1\n00:00:01,000 --> 00:00:04,000\nfirst\n\n"
                                        "2\n00:00:14,000 --> 00:00:17,000\nsecond\n")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=400:duration=24",
                            root / "audio.wav"], check=True)
            for i in range(2):
                r = subprocess.run([sys.executable, "-X", "utf8", "-B",
                                    REPO / "tools/audio-lyric-splitter/scripts/cut_by_lyrics.py",
                                    "--audio", root / "audio.wav", "--srt", root / "a.srt",
                                    "--bpm", "120", "--first-beat", "0", "--outdir", out,
                                    "--zip", root / "result.zip"], capture_output=True, encoding="utf8")
                self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
                self.assertEqual(r.stdout.count("已复用"), 2 * i)
            with zipfile.ZipFile(root / "result.zip") as z:
                self.assertNotIn("seg-old.mp3", z.namelist())
            self.assertTrue((out / "seg-old.mp3").is_file())

    def test_cut_reuses_verified_bytes_and_keeps_previous_on_failure(self):
        import importlib.util
        from unittest.mock import patch
        spec = importlib.util.spec_from_file_location(
            "cuts", REPO / "tools/audio-lyric-splitter/scripts/cut_by_lyrics.py")
        cuts = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cuts)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            row = {"file": "seg01.mp3", "start": 0, "end": 11}
            def cut(bitrate="192k"):
                return cuts.cached_cut("ff", "a", row, root, bitrate, "hash", {"seg01.mp3": dict(row)})
            with patch.object(cuts, "cut_one", side_effect=lambda *a: a[4].write_bytes(b"audio")):
                self.assertFalse(cut())
                self.assertTrue(cut())
                (root / row["file"]).write_bytes(b"tampered")
                self.assertFalse(cut())
            with patch.object(cuts, "cut_one", side_effect=RuntimeError("failed")):
                with self.assertRaises(RuntimeError):
                    cut("128k")
            self.assertEqual((root / row["file"]).read_bytes(), b"audio")

    def test_project_analysis_reuses_same_facts_and_invalidates_on_params(self):
        try:
            import numpy  # noqa: F401
            import scipy  # noqa: F401
        except ImportError:
            self.skipTest("numpy/scipy not installed in this environment")
        spec = importlib.util.spec_from_file_location(
            "test_analyze_audio", REPO / "tools/audio-lyric-splitter/scripts/analyze_audio.py")
        aa = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(aa)
        calls = {"n": 0}

        def fake_analyze(path, low, high):
            calls["n"] += 1
            return {"bpm": 120.0 + low * 0, "duration": 10.0, "bpm_candidates": [120.0],
                    "low_energy_sec": [], "tested_half_double": []}

        with tempfile.TemporaryDirectory() as d:
            audio = Path(d) / "song.wav"
            audio.write_bytes(b"fake-audio-bytes")
            artifact = Path(d) / "analysis.json"
            with patch.object(aa, "analyze", side_effect=fake_analyze):
                info1, hit1 = aa.measured_facts(str(audio), existing=artifact)
                write_json(artifact, info1)
                info2, hit2 = aa.measured_facts(str(audio), existing=artifact)
                info3, hit3 = aa.measured_facts(str(audio), 60.0, 180.0, existing=artifact)
            self.assertFalse(hit1)
            self.assertTrue(hit2)
            self.assertFalse(hit3)
            self.assertEqual(info1, info2)
            self.assertEqual(calls["n"], 2)
            self.assertNotEqual(aa.analysis_identity(str(audio), 50.0, 180.0),
                                aa.analysis_identity(str(audio), 60.0, 180.0))

            with patch.object(aa, "analyze", side_effect=fake_analyze):
                write_json(artifact, dict(info1, bpm=91))
                self.assertFalse(aa.measured_facts(str(audio), existing=artifact)[1])
                write_json(artifact, info1)
                audio.write_bytes(b"other")
                self.assertFalse(aa.measured_facts(str(audio), existing=artifact)[1])

    def test_metrics_jsonl_record_and_summary(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            rm.record(root, "reading_open", bytes_out=120, cache_hit=False)
            rm.record(root, "local_check", state="BLOCKED", wall_ms=30)
            summary = rm.summary(root)
            self.assertEqual(summary["events"]["reading_open"], 1)
            self.assertEqual(summary["bytes_read"], 120)
            self.assertEqual(summary["local_blocked"], 1)
            self.assertIsNone(summary["tokens"])

    def test_scheduler_parallel_matches_serial_and_isolates_failure(self):
        tasks = [("a", lambda: 1), ("b", lambda: 2), ("c", lambda: 1 / 0)]
        serial = scheduler.run(tasks, parallel=False)
        parallel = scheduler.run(tasks, parallel=True, workers=2)
        for outcome in (serial, parallel):
            self.assertTrue(outcome["a"]["ok"])
            self.assertEqual(outcome["b"]["value"], 2)
            self.assertFalse(outcome["c"]["ok"])
            self.assertIn("division", outcome["c"]["error"])


class CLISurfaceTests(unittest.TestCase):
    def _run(self, *args, env=None):
        full_env = dict(os.environ)
        full_env.update(env or {})
        return subprocess.run([sys.executable, str(REPO / "scripts/h3av.py"), *args],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=full_env)

    def test_contract_scaffold_write_refuses_overwrite_without_force(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "prompts"})
            env = {"H3AV_HOME": str(root / "home")}
            first = self._run("contract", "scaffold", "--project", str(root),
                              "--artifact", "dance_composition", "--write", env=env)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertTrue((root / "task/dance-composition.json").is_file())
            second = self._run("contract", "scaffold", "--project", str(root),
                               "--artifact", "dance_composition", "--write", env=env)
            self.assertEqual(second.returncode, 1)
            self.assertIn("已存在", second.stdout)
            forced = self._run("contract", "scaffold", "--project", str(root),
                               "--artifact", "dance_composition", "--write", "--force", env=env)
            self.assertEqual(forced.returncode, 0, forced.stderr)

    def test_inspect_contracts_and_compile_and_metrics_commands_exist(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            scaffold_dance_project(root)
            (root / "task/audio").mkdir(parents=True)
            (root / "task/audio/seg01.mp3").write_bytes(b"a1")
            (root / "task/seg02.mp3").write_bytes(b"a2")
            write_json(root / "task/cuts_manifest.json", {"segments": [
                {"audio_file": "task/audio/seg01.mp3"}, {"file": "seg02.mp3"}]})
            env = {"H3AV_HOME": str(root / "home")}
            described = self._run("inspect", "--project", str(root), "--contracts", "--json", env=env)
            self.assertEqual(described.returncode, 0, described.stderr)
            doc = json.loads(described.stdout)
            self.assertEqual(doc["route"], "dance")
            self.assertTrue(any(a["artifact_id"] == "dance_composition" for a in doc["artifacts"]))
            art = self._run("inspect", "--project", str(root), "--artifact", "dance_composition", "--json", env=env)
            self.assertEqual(art.returncode, 0, art.stderr)
            self.assertIn("available_resources", json.loads(art.stdout))
            compiled = self._run("compile", "--project", str(root), "--json", env=env)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            self.assertEqual(json.loads(compiled.stdout)["status"], "COMPILED")
            metrics = (root / "task/metrics.jsonl").read_text(encoding="utf-8")
            self.assertIn("compile", metrics)
            summary = self._run("metrics", "--project", str(root), env=env)
            self.assertEqual(summary.returncode, 0, summary.stderr)
            self.assertIn("compile", json.loads(summary.stdout)["events"])


if __name__ == "__main__":
    unittest.main()