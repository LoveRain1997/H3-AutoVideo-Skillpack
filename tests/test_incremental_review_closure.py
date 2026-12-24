"""Incremental independent review closure: signed evidence, scoped impact, closed-loop gate."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "dance-quality-system"))

import check_deliverables as cd  # noqa: E402
import review_coverage as rc  # noqa: E402
import review_receipt as rr  # noqa: E402

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
except ImportError:  # pragma: no cover - optional host verifier
    Ed25519PrivateKey = None


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def make_dance_project(root: Path, count: int = 29, *, motions: dict | None = None,
                       subjects: dict | None = None, vfx_segments=(), music_sections: dict | None = None,
                       delivery_scope: str = "prompts") -> None:
    (root / "task").mkdir(parents=True, exist_ok=True)
    (root / "prompts").mkdir(parents=True, exist_ok=True)
    write_json(root / "task/creative_context.json",
               {"route": "dance", "delivery_scope": delivery_scope})
    write_json(root / "task/art-direction.json", {"style_brief": "global style A"})
    write_json(root / "task/dance-composition.json", {"segments": []})
    write_json(root / "task/creative_decisions.json", {})
    write_json(root / "task/knowledge_trace.json", {})
    (root / "task/master-prompt.md").write_text("master prompt\n", encoding="utf-8")
    motions = motions or {}
    subjects = subjects or {}
    segments = []
    composition_segments = []
    for index in range(1, count + 1):
        name = f"prompts/seg{index:02d}.md"
        (root / name).write_text(f"## H3 BODY\n[Shot 1] body for segment {index}\n", encoding="utf-8")
        motion_refs = list(motions.get(index, [f"M{index}"]))
        subject = subjects.get(index, f"P{index:02d}")
        shot = {"id": f"SEG{index:02d}-SH01", "motion_refs": motion_refs, "subject": subject}
        if index in vfx_segments:
            shot["knowledge_refs"] = ["L2.dance_vfx"]
        segments.append({"id": f"SEG{index:02d}", "shots": [shot]})
        composition_segments.append({"id": f"SEG{index:02d}", "motions": [{"id": m} for m in motion_refs]})
    write_json(root / "task/storyboard.json", {"segments": segments})
    write_json(root / "task/dance-composition.json", {"segments": composition_segments})
    write_json(root / "task/segment-plan.json", {"segments": [
        {"id": f"SEG{index:02d}"} for index in range(1, count + 1)]})
    if music_sections:
        sections = {}
        for segment, section in music_sections.items():
            sections.setdefault(section, []).append({"segment_id": f"SEG{segment:02d}"})
        write_json(root / "task/music-analysis.json", {"full_analysis": {
            "section_readings": [{"id": sec, "manifest_ranges": ranges}
                                 for sec, ranges in sorted(sections.items())]}})


def bootstrap_g1(root: Path) -> None:
    basis = cd.audit_basis(root, "dance")
    design = basis["basis_components"]["design_sha256"]
    audit = "\n".join([
        "# H3 Prompt Audit — G1/G2/G3 回执",
        f"设计依据 SHA256：{design}",
        "G1 结论：PASS",
        "## G1 — Design Readiness",
        '分类复核：{"L0":"timeline checked","L1":"phrase checked","L2":"style checked","L3":"scope checked"}',
        "## G2 — Batch Prompt Integrity",
        "## G3 — Whole-Work Consistency",
        "",
    ])
    (root / "task/prompt-audit.md").write_text(audit, encoding="utf-8")


@unittest.skipIf(Ed25519PrivateKey is None, "cryptography host verifier unavailable")
class IncrementalReviewClosureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.signer = Ed25519PrivateKey.generate()
        self.public = self.signer.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        self.key_patch = patch.object(rr, "_host_review_key", return_value=self.public)
        self.key_patch.start()
        self.addCleanup(self.key_patch.stop)
        self.reading_patch = patch.object(cd.reading_receipt, "verify_receipt", return_value=[])
        self.reading_patch.start()
        self.addCleanup(self.reading_patch.stop)
        # build_review_request imports check_deliverables itself; the patch above
        # covers the shared module object used by _check_prompt_audit.

    def signed_run(self, *, mutate=None, sign=True, invoke_error=None):
        def fake(request, creator, timeout):
            if invoke_error:
                raise invoke_error
            targets = sorted(request["prompts"].keys(), key=rc._sequence_key)
            response = {"review_mode": "HOST_SUBAGENT", "g2_status": "PASS", "g3_status": "PASS",
                        "g2_coverage": targets,
                        "g2": "G2 review evidence for " + ", ".join(targets),
                        "g3": "G3 consistency evidence for mode=" + str(request.get("review_mode"))}
            if mutate:
                mutate(request, response)
            if sign:
                response["host_signature"] = self.signer.sign(rr.review_message(request, response)).hex()
            return response
        with patch("review_receipt.native_exchange", side_effect=fake):
            return rr.run_prompt_audit(self.root, "dance", native_creator="creator-session")

    def gate(self):
        result = cd.Result()
        cd._check_prompt_audit(self.root / "task/prompt-audit.md", result,
                               root=self.root, route="dance")
        facts = {row["fact_id"]: row["value"] for row in result.facts}
        return result, {e["code"] for e in result.errors}, facts

    def test_first_review_requires_all_29_prompts(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        doc = self.signed_run()
        self.assertEqual(doc["status"], "REVIEW_RETURNED", doc)
        self.assertEqual(doc["review_mode"], "full")
        self.assertEqual(len(doc["required_targets"]), 29)
        request = json.loads((self.root / "task/prompt-review-request.md").read_bytes())
        self.assertEqual(request["role"], "prompt_art_review/v2")
        self.assertEqual(request["review_mode"], "full")
        self.assertEqual(len(request["prompts"]), 29)
        self.assertEqual(request["context_prompts"], {})
        basis = cd.audit_basis(self.root, "dance")
        rc.verify_packet((self.root / "task/prompt-review-request.md").read_bytes(), basis, "dance", self.root)
        result, codes, facts = self.gate()
        self.assertEqual(codes, set(), result.errors)
        self.assertEqual(facts["prompt_audit_independence"], "INDEPENDENT_REVIEW")
        combined = rc.combined_audit_status(self.root, "dance", basis)
        self.assertTrue(combined["complete"])
        self.assertEqual(len(combined["coverage"]), 29)

    def test_overlapping_signed_calls_keep_single_current_owner_per_target(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        self.assertEqual(self.signed_run()["status"], "REVIEW_RETURNED")
        basis = cd.audit_basis(self.root, "dance")
        target = "prompts/seg12.md"
        request = rc.art_request(self.root, basis, "dance", scope={
            "review_mode": "incremental", "required": [target], "context": [], "affected_handoffs": []})
        request["call_id"] = "zzzz-overlap"
        response = {"review_mode": "HOST_SUBAGENT", "g2_status": "PASS", "g3_status": "PASS",
                    "g2_coverage": [target], "g2": "overlap G2 evidence", "g3": "overlap G3 evidence"}
        signature = self.signer.sign(rr.review_message(request, response)).hex()
        rr.write_evidence_record(self.root, request, response, signature)
        ev = rc.evaluate_evidence(self.root, "dance", basis)
        self.assertEqual(ev["coverage"][target]["call_id"], "zzzz-overlap")
        self.assertEqual(sum(len(row["valid_targets"]) for row in ev["verified_calls"]), 29)
        for row in ev["verified_calls"]:
            if row["call_id"] != "zzzz-overlap":
                self.assertNotIn(target, row["valid_targets"])
        combined = rc.combined_audit_status(self.root, "dance", basis, ev)
        self.assertTrue(combined["complete"], combined)
        with self.assertRaises(ValueError):
            rr.write_evidence_record(self.root, request, response, signature)

    def test_changing_one_segment_invalidates_only_affected_evidence(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        self.assertEqual(self.signed_run()["status"], "REVIEW_RETURNED")
        evidence_dir = self.root / rr.EVIDENCE_DIR_REL
        old_blob = next(evidence_dir.glob("*.json")).read_bytes()
        (self.root / "prompts/seg12.md").write_text(
            "## H3 BODY\n[Shot 1] repaired body for segment 12\n", encoding="utf-8")
        basis = cd.audit_basis(self.root, "dance")
        evidence = rc.evaluate_evidence(self.root, "dance", basis)
        self.assertEqual(len(evidence["coverage"]), 28)
        self.assertNotIn("prompts/seg12.md", evidence["coverage"])
        scope = rc.review_scope(self.root, basis, "dance")
        self.assertEqual(scope["review_mode"], "incremental")
        self.assertEqual(scope["required"], ["prompts/seg12.md"])
        self.assertEqual(scope["context"], ["prompts/seg11.md", "prompts/seg13.md"])
        doc = self.signed_run()
        self.assertEqual(doc["status"], "REVIEW_RETURNED", doc)
        self.assertEqual(doc["review_mode"], "incremental")
        self.assertEqual(doc["required_targets"], ["prompts/seg12.md"])
        files = sorted(evidence_dir.glob("*.json"))
        self.assertEqual(len(files), 2)
        self.assertIn(old_blob, [path.read_bytes() for path in files])
        result, codes, facts = self.gate()
        self.assertEqual(codes, set(), result.errors)
        self.assertEqual(facts["prompt_audit_independence"], "INDEPENDENT_REVIEW")

    def test_two_changed_segments_compute_minimal_scope(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        self.signed_run()
        for number in (12, 20):
            (self.root / f"prompts/seg{number:02d}.md").write_text(
                f"## H3 BODY\n[Shot 1] repaired body for segment {number}\n", encoding="utf-8")
        basis = cd.audit_basis(self.root, "dance")
        scope = rc.review_scope(self.root, basis, "dance")
        self.assertEqual(scope["review_mode"], "incremental")
        self.assertEqual(scope["required"], ["prompts/seg12.md", "prompts/seg20.md"])
        self.assertEqual(scope["context"], ["prompts/seg11.md", "prompts/seg13.md",
                                            "prompts/seg19.md", "prompts/seg21.md"])
        request = rc.art_request(self.root, basis, "dance", scope=scope)
        self.assertEqual(len(request["prompts"]), 2)
        self.assertEqual(len(request["context_prompts"]), 4)
        self.assertEqual(len(set(request["prompts"]) | set(request["context_prompts"])), 6)
        self.assertTrue(all(row["kind"] == "adjacent" for row in request["affected_handoffs"]))
        doc = self.signed_run()
        self.assertEqual(doc["status"], "REVIEW_RETURNED", doc)
        result, codes, _ = self.gate()
        self.assertEqual(codes, set(), result.errors)
        sync = rc.sync_pending(self.root, basis)
        self.assertEqual(sync["invalidated_files"], [])
        self.assertEqual(sync["operation"], "UNCHANGED")

    def test_dependency_scope_covers_motion_character_and_music_not_only_adjacency(self):
        make_dance_project(self.root,
                           motions={12: ["M12", "MOTIF-X"], 25: ["M25", "MOTIF-X"]},
                           subjects={12: "P12", 20: "P20", 5: "P20"},
                           music_sections={12: "SEC-A", 24: "SEC-A"})
        bootstrap_g1(self.root)
        self.signed_run()
        for number in (12, 20):
            (self.root / f"prompts/seg{number:02d}.md").write_text(
                f"## H3 BODY\n[Shot 1] repaired body for segment {number}\n", encoding="utf-8")
        basis = cd.audit_basis(self.root, "dance")
        scope = rc.review_scope(self.root, basis, "dance")
        self.assertEqual(scope["review_mode"], "incremental")
        self.assertEqual(set(scope["required"]), {"prompts/seg12.md", "prompts/seg20.md"})
        kinds = {(row["target"], row["context"], row["kind"]) for row in scope["affected_handoffs"]}
        self.assertIn(("prompts/seg12.md", "prompts/seg25.md", "motion_motif"), kinds)
        self.assertIn(("prompts/seg12.md", "prompts/seg24.md", "music_section"), kinds)
        self.assertIn(("prompts/seg20.md", "prompts/seg05.md", "character"), kinds)
        self.assertNotIn("prompts/seg25.md", scope["required"])
        self.assertIn("prompts/seg25.md", scope["context"])
        request = rc.art_request(self.root, basis, "dance", scope=scope)
        self.assertEqual(set(request["prompts"]), {"prompts/seg12.md", "prompts/seg20.md"})
        self.assertIn("prompts/seg25.md", request["context_prompts"])

    def test_delivery_scope_switch_does_not_trigger_art_review(self):
        make_dance_project(self.root, delivery_scope="prompts")
        bootstrap_g1(self.root)
        self.signed_run()
        before = cd.audit_basis(self.root, "dance")
        write_json(self.root / "task/creative_context.json",
                   {"route": "dance", "delivery_scope": "generate"})
        after = cd.audit_basis(self.root, "dance")
        self.assertEqual(before["basis_sha256"], after["basis_sha256"])
        self.assertEqual(before["basis_components"]["design_sha256"],
                         after["basis_components"]["design_sha256"])
        self.assertEqual(before["basis_components"]["prompt_basis"],
                         after["basis_components"]["prompt_basis"])
        self.assertNotEqual(before["basis_components"]["execution_basis"],
                            after["basis_components"]["execution_basis"])
        self.assertEqual(rc.review_scope(self.root, after, "dance")["status"], "COVERED")
        import build_review_request as builder
        with self.assertRaises(ValueError):
            builder.compose_audit(self.root, "dance")
        result, codes, _ = self.gate()
        self.assertEqual(codes, set(), result.errors)

    def test_basis_layers_separate_creative_prompt_and_execution(self):
        make_dance_project(self.root)
        first = cd.audit_basis(self.root, "dance")
        (self.root / "prompts/seg12.md").write_text(
            "## H3 BODY\n[Shot 1] altered body\n", encoding="utf-8")
        second = cd.audit_basis(self.root, "dance")
        self.assertEqual(first["basis_components"]["creative_basis"],
                         second["basis_components"]["creative_basis"])
        self.assertNotEqual(first["basis_components"]["prompt_basis"],
                            second["basis_components"]["prompt_basis"])
        self.assertNotEqual(second["basis_components"]["execution_basis"],
                            first["basis_components"]["execution_basis"])
        write_json(self.root / "task/art-direction.json", {"style_brief": "global style B"})
        third = cd.audit_basis(self.root, "dance")
        self.assertNotEqual(second["basis_components"]["creative_basis"],
                            third["basis_components"]["creative_basis"])
        self.assertNotEqual(second["basis_components"]["design_sha256"],
                            third["basis_components"]["design_sha256"])

    def test_global_dance_style_change_triggers_full_global_scope(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        self.signed_run()
        write_json(self.root / "task/art-direction.json", {"style_brief": "global style changed"})
        basis = cd.audit_basis(self.root, "dance")
        scope = rc.review_scope(self.root, basis, "dance")
        self.assertEqual(scope["review_mode"], "full")
        self.assertEqual(len(scope["required"]), 29)
        self.assertEqual(scope["context"], [])
        self.assertFalse(rc.evaluate_evidence(self.root, "dance", basis)["coverage"])

    def test_review_rule_change_only_reviews_affected_targets(self):
        make_dance_project(self.root, vfx_segments={12})
        bootstrap_g1(self.root)
        self.signed_run()
        basis = cd.audit_basis(self.root, "dance")
        self.assertIn("vfx", rc.target_focus(basis, "dance", "prompts/seg12.md"))
        with patch.dict(rc._QUESTIONS, {"vfx": rc._QUESTIONS["vfx"] + " (updated rule)"}):
            evidence = rc.evaluate_evidence(self.root, "dance", basis)
            self.assertEqual(len(evidence["coverage"]), 28)
            self.assertNotIn("prompts/seg12.md", evidence["coverage"])
            scope = rc.review_scope(self.root, basis, "dance")
            self.assertEqual(scope["review_mode"], "incremental")
            self.assertEqual(scope["required"], ["prompts/seg12.md"])
        original_protocol = rc._protocol_text()
        with patch.object(rc, "_protocol_text", return_value=original_protocol + " (global rule)"):
            evidence = rc.evaluate_evidence(self.root, "dance", basis)
            self.assertFalse(evidence["coverage"])
            scope = rc.review_scope(self.root, basis, "dance")
            self.assertEqual(scope["review_mode"], "full")
            self.assertEqual(len(scope["required"]), 29)

    def test_request_reserialization_does_not_fabricate_new_review_fact(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        self.signed_run()
        evidence_dir = self.root / rr.EVIDENCE_DIR_REL
        records_before = {p.name: p.read_bytes() for p in evidence_dir.glob("*.json")}
        request_path = self.root / "task/prompt-review-request.md"
        request = json.loads(request_path.read_bytes())
        request_path.write_text(json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8")
        basis = cd.audit_basis(self.root, "dance")
        rc.verify_packet(request_path.read_bytes(), basis, "dance", self.root)
        self.assertEqual(rc.review_scope(self.root, basis, "dance")["status"], "COVERED")
        sync = rc.sync_pending(self.root, basis)
        self.assertEqual(sync["operation"], "BASIS_MIGRATED")
        self.assertEqual(sync["invalidated_files"], [])
        records_after = {p.name: p.read_bytes() for p in evidence_dir.glob("*.json")}
        self.assertEqual(records_before, records_after)
        combined = rc.combined_audit_status(self.root, "dance", basis)
        self.assertTrue(combined["complete"])
        self.assertEqual(len(combined["verified_calls"]), 1)
        result, codes, _ = self.gate()
        self.assertEqual(codes, set(), result.errors)

    def test_manual_stale_hash_and_tampered_history_are_rejected(self):
        # Manual hand-filled old hash is rejected by coverage verification.
        make_dance_project(self.root)
        old_targets = rc.targets(self.root, "dance")
        (self.root / "prompts/seg12.md").write_text(
            "## H3 BODY\n[Shot 1] repaired body for segment 12\n", encoding="utf-8")
        basis = cd.audit_basis(self.root, "dance")
        old_batch = json.dumps({"files": {"prompts/seg12.md": old_targets["prompts/seg12.md"]},
                                "basis_sha256": basis["basis_sha256"], "status": "PASS"}, ensure_ascii=False)
        text = "\n".join([
            "审计对象：prompts/seg12.md",
            "审计对象 SHA256：" + basis["prompt_sha256"],
            "审计依据：design",
            "审计依据 SHA256：" + basis["basis_sha256"],
            "审计方式：HOST_SUBAGENT", "评审调用：call-1",
            "评审请求 SHA256：" + "a" * 64,
            "G1 结论：PASS", "G2 结论：PASS", "G3 结论：PASS",
            "## G1 — Design Readiness", "ready",
            "## G2 — Batch Prompt Integrity", "审核批次：" + old_batch, "claimed reviewed",
            "## G3 — Whole-Work Consistency", "seam", rr.RECHECK, "",
        ])
        (self.root / "task/prompt-audit.md").write_text(text, encoding="utf-8")
        result = cd.Result()
        cd._check_prompt_audit(self.root / "task/prompt-audit.md", result,
                               root=self.root, route="dance")
        codes = {e["code"] for e in result.errors}
        self.assertIn("E_PROMPT_AUDIT_COVERAGE_STALE", codes)

        # Tampered signed historical prose is rejected, never silently ignored.
        self.tmp.cleanup()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        self.signed_run()
        record_path = next((self.root / rr.EVIDENCE_DIR_REL).glob("*.json"))
        record = json.loads(record_path.read_bytes())
        record["response"]["g2"] = "tampered signed review prose"
        record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        result, codes, facts = self.gate()
        self.assertIn("E_PROMPT_AUDIT_EVIDENCE_TAMPERED", codes)
        self.assertNotEqual(facts.get("prompt_audit_independence"), "INDEPENDENT_REVIEW")

    def test_previsualization_policy_change_reuses_all_evidence(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        first = self.signed_run()
        self.assertEqual(first["status"], "REVIEW_RETURNED")
        before = cd.audit_basis(self.root, "dance")
        write_json(self.root / "task/art-direction.json", {
            "style_brief": "global style A",
            "previsualization": {"policy": "required", "keyframe_shots": ["SEG01-SH01"]},
        })
        after = cd.audit_basis(self.root, "dance")
        self.assertEqual(before["basis_sha256"], after["basis_sha256"])
        self.assertEqual(before["target_dependencies"], after["target_dependencies"])
        self.assertEqual(rc.review_scope(self.root, after, "dance")["status"], "COVERED")
        result, codes, facts = self.gate()
        self.assertEqual(codes, set(), result.errors)
        self.assertEqual(facts["prompt_audit_independence"], "INDEPENDENT_REVIEW")
        evidence_files = list((self.root / rr.EVIDENCE_DIR_REL).glob("*.json"))
        self.assertEqual(len(evidence_files), 1)

    def test_local_storyboard_change_invalidates_only_that_segment(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        self.assertEqual(self.signed_run()["status"], "REVIEW_RETURNED")
        storyboard_path = self.root / "task/storyboard.json"
        storyboard = json.loads(storyboard_path.read_text(encoding="utf-8"))
        storyboard["segments"][2]["shots"][0]["motion_refs"] = ["M03", "MOTIF-LOCAL-EDIT"]
        write_json(storyboard_path, storyboard)
        basis = cd.audit_basis(self.root, "dance")
        evidence = rc.evaluate_evidence(self.root, "dance", basis)
        self.assertEqual(len(evidence["coverage"]), 28)
        self.assertNotIn("prompts/seg03.md", evidence["coverage"])
        scope = rc.review_scope(self.root, basis, "dance")
        self.assertEqual(scope["review_mode"], "incremental")
        self.assertEqual(scope["required"], ["prompts/seg03.md"])
        self.assertEqual(scope["context"], ["prompts/seg02.md", "prompts/seg04.md"])
        result, codes, _ = self.gate()
        self.assertIn("E_PROMPT_AUDIT_INCREMENTAL_INCOMPLETE", codes)
        doc = self.signed_run()
        self.assertEqual(doc["status"], "REVIEW_RETURNED", doc)
        self.assertEqual(doc["required_targets"], ["prompts/seg03.md"])
        result, codes, facts = self.gate()
        self.assertEqual(codes, set(), result.errors)
        self.assertEqual(facts["prompt_audit_independence"], "INDEPENDENT_REVIEW")

    def test_reference_character_change_invalidates_global_scope(self):
        make_dance_project(self.root)
        write_json(self.root / "task/reference-map.json", {
            "schema_version": "reference-map/v1",
            "references": [{"id": "P12", "character_id": "her A", "file": "assets/a.png"}],
        })
        bootstrap_g1(self.root)
        self.assertEqual(self.signed_run()["status"], "REVIEW_RETURNED")
        write_json(self.root / "task/reference-map.json", {
            "schema_version": "reference-map/v1",
            "references": [{"id": "P12", "character_id": "her B", "file": "assets/b.png"}],
        })
        basis = cd.audit_basis(self.root, "dance")
        self.assertFalse(rc.evaluate_evidence(self.root, "dance", basis)["coverage"])
        scope = rc.review_scope(self.root, basis, "dance")
        self.assertEqual(scope["review_mode"], "full")
        self.assertEqual(len(scope["required"]), 29)

    def test_added_segment_reviews_only_new_target_and_context(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        self.assertEqual(self.signed_run()["status"], "REVIEW_RETURNED")
        # Append a new director shot segment, composition segment and prompt target.
        (self.root / "prompts/seg30.md").write_text("## H3 BODY\n[Shot 1] body for segment 30\n", encoding="utf-8")
        for rel, key in (("task/storyboard.json", "shots"), ("task/dance-composition.json", "motions")):
            doc = json.loads((self.root / rel).read_text(encoding="utf-8"))
            item = {"id": "SEG30"}
            item[key] = ([{"id": "SEG30-SH01", "motion_refs": ["M30"]}] if key == "shots"
                         else [{"id": "M30"}])
            doc["segments"].append(item)
            write_json(self.root / rel, doc)
        plan = json.loads((self.root / "task/segment-plan.json").read_text(encoding="utf-8"))
        plan["segments"].append({"id": "SEG30"})
        write_json(self.root / "task/segment-plan.json", plan)
        basis = cd.audit_basis(self.root, "dance")
        evidence = rc.evaluate_evidence(self.root, "dance", basis)
        self.assertEqual(len(evidence["coverage"]), 29)
        self.assertNotIn("prompts/seg30.md", evidence["coverage"])
        scope = rc.review_scope(self.root, basis, "dance")
        self.assertEqual(scope["review_mode"], "incremental")
        self.assertEqual(scope["required"], ["prompts/seg30.md"])
        self.assertIn("prompts/seg29.md", scope["context"])
        self.assertEqual(self.signed_run()["required_targets"], ["prompts/seg30.md"])
        self.assertEqual(self.gate()[1], set())

    def test_copied_project_reuses_signed_evidence_without_new_call(self):
        import shutil
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        self.assertEqual(self.signed_run()["status"], "REVIEW_RETURNED")
        copy_root = Path(self.tmp.name) / "copied-project"
        shutil.copytree(self.root, copy_root)
        before = list((copy_root / rr.EVIDENCE_DIR_REL).glob("*.json"))
        basis = cd.audit_basis(copy_root, "dance")
        scope = rc.review_scope(copy_root, basis, "dance")
        self.assertEqual(scope["status"], "COVERED")
        result = cd.Result()
        cd._check_prompt_audit(copy_root / "task/prompt-audit.md", result,
                               root=copy_root, route="dance")
        self.assertEqual([e["code"] for e in result.errors], [])
        self.assertEqual(len(list((copy_root / rr.EVIDENCE_DIR_REL).glob("*.json"))), len(before))

    def test_incremental_packet_cannot_drop_scope_context_or_widen_scope(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        self.signed_run()
        for number in (12, 20):
            (self.root / f"prompts/seg{number:02d}.md").write_text(
                f"## H3 BODY\n[Shot 1] repaired body for segment {number}\n", encoding="utf-8")
        basis = cd.audit_basis(self.root, "dance")
        scope = rc.review_scope(self.root, basis, "dance")
        self.assertEqual(scope["review_mode"], "incremental")
        request = rc.art_request(self.root, basis, "dance", scope=scope)
        rc.verify_packet(json.dumps(request), basis, "dance", self.root, scope=scope)
        graph = rc._dependency_graph(self.root, "dance", basis["review_targets"],
                                     sorted(basis["review_targets"], key=rc._sequence_key))
        # A packet that drops a scope-required context prompt AND the matching handoff used
        # to verify because handoffs were checked only against the request's own context.
        omitted = sorted(request["context_prompts"])[0]
        forged = json.loads(json.dumps(request))
        del forged["context_prompts"][omitted]
        forged["affected_handoffs"] = rc._handoffs_for(graph, set(forged["review_targets"]),
                                                       set(forged["context_prompts"]))
        with self.assertRaisesRegex(ValueError, "遗漏必要关联上下文"):
            rc.verify_packet(json.dumps(forged), basis, "dance", self.root)
        with self.assertRaisesRegex(ValueError, "遗漏必要关联上下文"):
            rc.verify_packet(json.dumps(forged), basis, "dance", self.root, scope=scope)
        # Widening beyond the computed scope (e.g. smuggling an unreviewed target) is rejected too.
        widened = json.loads(json.dumps(request))
        outside = next(name for name in basis["review_targets"] if name not in set(scope["required"]) | set(scope["context"]))
        widened["review_targets"][outside] = basis["review_targets"][outside]
        widened["prompts"][outside] = rc._prompt_bodies(
            self.root, {outside: basis["review_targets"][outside]})[outside]
        with self.assertRaisesRegex(ValueError, "超出当前审核范围"):
            rc.verify_packet(json.dumps(widened), basis, "dance", self.root)

    def test_missing_host_trust_root_stays_unverified(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        self.signed_run()
        with patch.object(rr, "_host_review_key", side_effect=OSError("no trust root")):
            result, codes, facts = self.gate()
        self.assertIn("E_PROMPT_AUDIT_UNVERIFIED", codes)
        self.assertEqual(facts.get("prompt_review_evidence"), "UNVERIFIED")
        self.assertNotEqual(facts.get("prompt_audit_independence"), "INDEPENDENT_REVIEW")

    def test_incremental_omitting_required_target_cannot_pass_final_gate(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        self.signed_run()
        for number in (12, 20):
            (self.root / f"prompts/seg{number:02d}.md").write_text(
                f"## H3 BODY\n[Shot 1] repaired body for segment {number}\n", encoding="utf-8")
        basis = cd.audit_basis(self.root, "dance")
        full_scope = rc.review_scope(self.root, basis, "dance")
        graph = rc._dependency_graph(self.root, "dance", basis["review_targets"],
                                     sorted(basis["review_targets"], key=rc._sequence_key))
        context12 = [row["context"] for row in graph["prompts/seg12.md"]]
        narrow = dict(full_scope, required=["prompts/seg12.md"], context=context12,
                      affected_handoffs=rc._handoffs_for(graph, {"prompts/seg12.md"}, set(context12)))
        request = rc.art_request(self.root, basis, "dance", scope=narrow)
        with self.assertRaises(ValueError):
            rc.verify_packet(json.dumps(request), basis, "dance", self.root)
        call_id = "narrow-call"
        request = dict(request, call_id=call_id)
        response = {"review_mode": "HOST_SUBAGENT", "g2_status": "PASS", "g3_status": "PASS",
                    "g2_coverage": ["prompts/seg12.md"], "g2": "reviewed seg12 only",
                    "g3": "seam check for seg12"}
        signature = self.signer.sign(rr.review_message(request, response)).hex()
        rr.write_evidence_record(self.root, request, response, signature)
        ev = rc.evaluate_evidence(self.root, "dance", basis)
        combined = rc.combined_audit_status(self.root, "dance", basis, ev)
        self.assertFalse(combined["complete"])
        self.assertEqual(combined["missing"], ["prompts/seg20.md"])
        self.assertIn("E_PROMPT_AUDIT_INCREMENTAL_INCOMPLETE", {e["code"] for e in combined["errors"]})
        request_text = json.dumps(request, ensure_ascii=False)
        (self.root / "task/prompt-review-request.md").write_text(request_text, encoding="utf-8")
        audit = rr._render_audit_receipt(
            request=request, basis=basis, response=response, signature=signature, verified=True,
            call_id=call_id, request_hash=hashlib.sha256(request_text.encode()).hexdigest(),
            mode="HOST_SUBAGENT", g1_status="PASS",
            g1_body='分类复核：{"L0":"timeline checked","L1":"phrase checked","L2":"style checked","L3":"scope checked"}',
            evidence_calls=ev["verified_calls"], combined=combined)
        (self.root / "task/prompt-audit.md").write_text(audit, encoding="utf-8")
        result, codes, facts = self.gate()
        self.assertIn("E_PROMPT_AUDIT_INCREMENTAL_INCOMPLETE", codes)
        self.assertNotEqual(facts.get("prompt_audit_independence"), "INDEPENDENT_REVIEW")

    def test_one_fix_target_preserves_passing_targets_and_narrows_next_review(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        failed = "prompts/seg07.md"

        def partial(request, response):
            targets = sorted(request["prompts"], key=rc._sequence_key)
            response["g2_targets"] = {p: ("FIX" if p == failed else "PASS") for p in targets}
            response["g2_status"] = "FIX"

        first = self.signed_run(mutate=partial)
        self.assertEqual(first["status"], "REVIEW_REQUIRED")
        basis = cd.audit_basis(self.root, "dance")
        ev = rc.evaluate_evidence(self.root, "dance", basis)
        self.assertEqual(len(ev["coverage"]), 28)
        self.assertNotIn(failed, ev["coverage"])
        scope = rc.review_scope(self.root, basis, "dance", evidence=ev)
        self.assertEqual(scope["review_mode"], "incremental")
        self.assertIn(failed, scope["required"])
        self.assertNotIn("prompts/seg01.md", scope["required"])

        second = self.signed_run()
        self.assertEqual(second["required_targets"], [failed])
        self.assertEqual(second["review_mode"], "incremental")
        basis = cd.audit_basis(self.root, "dance")
        combined = rc.combined_audit_status(self.root, "dance", basis)
        self.assertTrue(combined["complete"], combined)
        result, codes, facts = self.gate()
        self.assertEqual(codes, set(), result.errors)
        self.assertEqual(facts["prompt_audit_independence"], "INDEPENDENT_REVIEW")

    def test_design_slices_are_bound_to_the_request(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        basis = cd.audit_basis(self.root, "dance")
        request = rc.art_request(self.root, basis, "dance")
        self.assertEqual(set(request["design_slices"]), set(request["prompts"]))
        slice_doc = request["design_slices"]["prompts/seg01.md"]
        self.assertEqual(slice_doc["storyboard_segment"]["id"], "SEG01")
        self.assertEqual(slice_doc["dance_composition_segment"]["id"], "SEG01")
        forged = json.loads(json.dumps(request))
        forged["design_slices"]["prompts/seg01.md"]["storyboard_segment"]["shots"][0]["motion_refs"] = ["M999"]
        with self.assertRaisesRegex(ValueError, "设计切片"):
            rc.verify_packet(json.dumps(forged), basis, "dance", self.root)

    def test_g2_targets_must_cover_every_claimed_target(self):
        make_dance_project(self.root, count=2)
        bootstrap_g1(self.root)

        def malformed(request, response):
            response["g2_targets"] = {"prompts/seg01.md": "PASS"}

        with self.assertRaisesRegex(ValueError, "g2_targets"):
            self.signed_run(mutate=malformed)


if __name__ == "__main__":
    unittest.main()