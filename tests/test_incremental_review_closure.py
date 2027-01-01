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
    write_json(root / "project.manifest.json",
               {"mode": "dance", "delivery_scope": delivery_scope})
    write_json(root / "task/creative_context.json", {"route": "dance"})
    (root / "task/director-manuscript.md").write_text("# 舞蹈导演母稿\n全片统一风格。\n", encoding="utf-8")
    write_json(root / "task/art-direction.json", {"style_brief": "global style A"})
    write_json(root / "task/dance-composition.json", {"segments": []})
    write_json(root / "task/creative_decisions.json", {})
    write_json(root / "task/knowledge_trace.json", {})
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


class RouteWritingReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "prompts").mkdir()
        write_json(self.root / "task/creative_context.json", {"delivery_scope": "prompts"})
        (self.root / "task/director-manuscript.md").write_text("# 母稿\n测试母稿。\n", encoding="utf-8")

    def packet(self, route):
        import build_review_request
        write_json(self.root / "project.manifest.json", {"mode": route})
        packet, basis = build_review_request.compose_audit(self.root, route)
        self.assertTrue(rc.verify_packet(json.dumps(packet), basis, route, self.root))
        self.assertIn("文案与人物声音", packet["instruction"])
        self.assertIn("文案与人物声音", rc.batch_instruction(route))
        return packet

    def test_transfer_audit_uses_real_sequence_and_target(self):
        import knowledge_architecture as ka
        name = "prompts/seg01.md"
        (self.root / name).write_text("## H3 BODY\n[Shot 1] weight shift", encoding="utf8")
        write_json(self.root / "task/shot-spec.json", {
            "schema_version": "shot-spec/v1", "mode": "motion_transfer",
            "authority_policy": {"timeline": "preserve", "cuts": "preserve", "camera": "preserve",
                                 "action": "preserve", "allow_shorten": False, "allow_add_cuts": False,
                                 "allow_drop_actions": False},
            "sources": [{"source_id": "V01", "file": "source.mp4", "sha256": "a" * 64, "duration": 3,
                         "fps": 24, "shots": [{"shot_id": "V01-SH01", "kind": "normal", "start": 0, "end": 3,
                         "motion_phrases": [{"phrase_id": "P1", "kind": "body_motion", "start": 1, "end": 2,
                                             "description": "weight shift"}]}]}]})
        write_json(self.root / "master/transfer-plan.json", {
            "engine": {"name": "cf", "video_slot": False}, "output": {"fps": 24}, "segments": [
                {"id": "SEG01", "source": "V01", "start": 0, "end": 3,
                 "sequence_ids": ["MS02"], "prompt_file": name}]})
        write_json(self.root / "master/motion-sequence.json", {"timeline": [
            {"id": "MS01", "action": "unrelated"}, {"id": "MS02", "action": "shift"}]})
        write_json(self.root / "task/reference-map.json", {})
        write_json(self.root / "reverse-engineering/evidence.json", {"source": "V01"})
        context = ka.writing_context(self.root, "motion_transfer", shot_id="SEG01")
        self.assertEqual(set(context["writing"]["guidance"]), {"共通", "迁移", "画面"})
        design = context["design"]
        self.assertEqual(design["timeline"], [{"id": "MS02", "action": "shift"}])
        self.assertEqual(design["source_window"]["motion_phrases"][0]["description"], "weight shift")
        self.assertEqual(self.packet("motion_transfer")["design_slices"][name], design)
        write_json(self.root / "master/motion-sequence.json", {"timeline": []})
        ctx = ka.writing_context(self.root, "motion_transfer", shot_id="SEG01")
        self.assertIn("E_SEQUENCE_REF", [i["code"] for i in ctx["issues"]])

    def test_source_evidence_is_scoped_and_separate_from_performance_inference(self):
        import jsonschema
        import knowledge_architecture as ka
        evidence = json.loads((REPO / "examples/motion-transfer/source-evidence.template.json")
                              .read_text(encoding="utf8"))
        schema = json.loads((REPO / "schemas/source-evidence-v1.schema.json").read_text(encoding="utf8"))
        jsonschema.validate(evidence, schema)
        event = evidence["events"][0]
        event.update(source_start=1, source_end=2, notes="near shoulder in foreground")
        evidence["events"].extend([
            dict(event, id="E02", source_start=2, source_end=3, notes="future reveal"),
            dict(event, id="E03", source_start=0, source_end=1.5, notes="earlier reveal")])
        evidence["camera"][0].update(time=1, movement="background shifts", fact_state="uncertain")
        evidence["camera"].append(dict(evidence["camera"][0], time=2, movement="future close-up"))
        claim = dict(claim="testing a reaction", basis="looks away then back",
                     candidate_explanations=["waiting for a cue"])
        evidence["speculation"] = [dict(claim, event_ids=["E01"]),
                                   dict(claim, claim="both beats", event_ids=["E01", "E02"]),
                                   dict(claim, claim="partial", event_ids=["E03"]),
                                   dict(claim, claim="unscoped")]
        jsonschema.validate(evidence, schema)
        src = self.root / "reverse-engineering/V01.json"
        write_json(src, evidence)
        name = "prompts/seg01.md"
        (self.root / name).write_text("## H3 BODY\n[Shot 1] A glance.", encoding="utf8")
        write_json(self.root / "task/shot-spec.json", {
            "schema_version": "shot-spec/v1", "mode": "motion_transfer",
            "authority_policy": {"timeline": "preserve", "cuts": "preserve", "camera": "preserve",
                                 "action": "preserve", "allow_shorten": False, "allow_add_cuts": False,
                                 "allow_drop_actions": False},
            "sources": [{"source_id": "V01", "file": "source.mp4", "sha256": "b" * 64,
                         "duration": 3, "fps": 24, "shots": [
                             {"shot_id": f"S{i}", "kind": "normal", "start": i, "end": i+1}
                             for i in range(3)]}]})
        write_json(self.root / "master/transfer-plan.json", {"segments": [
            {"id": "SEG01", "source": "V01", "start": 1, "end": 2, "sequence_ids": ["M01"]}]})
        write_json(self.root / "master/motion-sequence.json", {"timeline": [{"id": "M01"}]})
        write_json(self.root / "task/reference-map.json", {})
        before = src.read_bytes()
        ctx = ka.writing_context(self.root, "motion_transfer", shot_id="SEG01")
        view = ctx["design"]["source_evidence"]
        self.assertEqual([e["id"] for e in view["events"]], ["E01", "E03"])
        self.assertTrue(view["events"][1]["partial"])
        self.assertEqual(view["events"][0]["notes"], event["notes"])
        self.assertEqual([c["fact_state"] for c in view["camera"]], ["uncertain"])
        self.assertEqual(view["speculation"], [evidence["speculation"][0]])
        for token in ("evidence_frame", "future", "earlier reveal", "source-frames"):
            self.assertNotIn(token, str(view))
        packet = self.packet("motion_transfer")
        self.assertEqual(packet["design_slices"][name], ctx["design"])
        self.assertIn(ctx["shot_direction"]["performance"], packet["instruction"])
        self.assertEqual(src.read_bytes(), before)
        evidence["source_id"] = "V02"
        write_json(src, evidence)
        self.assertNotIn("source_evidence", rc.transfer_design(self.root)[name])

    def test_galgame_image_prompts_count_assets_and_keep_branch_context(self):
        import knowledge_architecture as ka
        from h3_rules import prompt_contract as pc
        path = self.root / "task/galgame/story-master.json"
        master = {"scenes": [{"id": "SC01", "assets": ["A002"]}, {"id": "SC02", "assets": ["A001"]}],
                  "route_graph": {"nodes": [{"id": "N1", "scene": "SC01"}, {"id": "N2", "scene": "SC02"}]},
                  "asset_plan": [{"id": "A001"}, {"id": "A002"}]}
        write_json(path, master)
        (self.root / "game").mkdir(parents=True, exist_ok=True)
        write_json(self.root / "task/galgame/assets.json", {
            "schema_version": "galgame-assets/v1", "project": {"id": "g", "title": "g"},
            "assets": [{"id": "A001", "kind": "background", "file": "game/images/a001.png", "prompt": "x"},
                       {"id": "A002", "kind": "background", "file": "game/images/a002.png", "prompt": "y"}]})
        (self.root / "game/script.rpy").write_text(
            'label start:\n    "a"\n    return\n', encoding="utf8")
        (self.root / "prompts/scene01.md").write_text("rain over rooftops", encoding="utf8")
        self.assertIn("E_COUNT_MISMATCH", [i.code for i in pc.validate_design(self.root, "galgame")])
        (self.root / "prompts/scene02.md").write_text("an empty chair", encoding="utf8")
        self.assertEqual(pc.validate_design(self.root, "galgame"), [])
        context = ka.writing_context(self.root, "galgame", shot_id="SC01")
        self.assertNotIn("camera_cause", context["shot_direction"])
        self.assertIn("分支", context["shot_direction"]["visibility"])
        self.assertEqual(set(context["writing"]["guidance"]), {"共通", "互动", "画面"})
        design = context["design"]
        self.assertEqual(design["asset_plan"], [{"id": "A002"}])
        self.assertEqual(design["nodes"], [{"id": "N1", "scene": "SC01"}])
        packet = self.packet("galgame")
        self.assertEqual(packet["prompts"]["prompts/scene02.md"], "an empty chair")
        self.assertEqual(set(packet["review_targets"]), set(packet["prompts"]))
        self.assertEqual(packet["shared_design"]["route_graph"], master["route_graph"])
        write_json(path, {"asset_plan": {"assets": master["asset_plan"]}})
        self.assertEqual(pc.validate_design(self.root, "galgame"), [])


def make_drama_project(root: Path) -> None:
    """Three jobs across two scenes; job-local, scene-local and global plan edits."""
    (root / "task/drama").mkdir(parents=True, exist_ok=True)
    (root / "prompts").mkdir(parents=True, exist_ok=True)
    write_json(root / "project.manifest.json",
               {"mode": "drama", "delivery_scope": "prompts"})
    write_json(root / "task/creative_context.json", {"route": "drama"})
    (root / "task/director-manuscript.md").write_text("# 短剧导演母稿\n全片统一叙事与视觉。\n", encoding="utf-8")
    plan = {
        "schema_version": "drama-director-plan/v2",
        "plan_id": "drama-plan-a",
        "project_id": "drama-project-a",
        "plan_version": 1,
        "status": "draft",
        "created_at": "2026-12-25T00:00:00+00:00",
        "updated_at": "2026-12-25T00:00:00+00:00",
        "directorial_thesis": {"visual_motif": "the folder nobody admits opening"},
        "episode_engine": {"style_brief": "quiet tension"},
        "dialogue_lines": [
            {"line_id": "LINE-001", "character_id": "CHAR-A", "text": "Open it.",
             "voice_profile_id": "VOICE-A", "vocal_mode": "on_screen_dialogue"},
            {"line_id": "LINE-002", "character_id": "CHAR-B", "text": "Not here.",
             "voice_profile_id": "VOICE-B", "vocal_mode": "on_screen_dialogue"},
        ],
        "voice_profiles": [
            {"voice_id": "VOICE-A", "voice_description": "low steady voice"},
            {"voice_id": "VOICE-B", "voice_description": "light guarded voice"},
        ],
        "scenes": [
            {
                "scene_id": "SC01",
                "location_asset_id": "LOC01",
                "dramatic_change": "A presses B about the folder",
                "starting_state": {"A": "waiting", "B": "guarded"},
                "ending_state": {"A": "unsatisfied", "B": "withdrawn"},
                "audience_state": {"A": "in the dark"},
                "beats": [{"beat_id": "B01", "summary": "A asks"}],
                "blocking": {"A": "at table", "B": "by the door"},
                "shots": [
                    {"shot_id": "SC01-SH01", "scene_start": 0, "scene_end": 6},
                    {"shot_id": "SC01-SH02", "scene_start": 6, "scene_end": 12},
                ],
                "jobs": [
                    {"job_id": "S01", "duration_seconds": 6, "h3_mode": "Ref2VA",
                     "shot_refs": ["SC01-SH01"], "scene_time_range": [0, 6],
                     "continuity_mode": "scene_opening", "seam_method": "hard_cut",
                     "handoff_in": {"prompt_anchor": "A waits by the window"},
                     "handoff_out": {"prompt_anchor": "A waits for an answer"},
                     "acceptance": ["keep A seated"]},
                    {"job_id": "S02", "duration_seconds": 6, "h3_mode": "Ref2VA",
                     "shot_refs": ["SC01-SH02"], "scene_time_range": [6, 12],
                     "continuity_mode": "continuous", "seam_method": "hard_cut",
                     "handoff_in": {"prompt_anchor": "A waits for an answer"},
                     "handoff_out": {"prompt_anchor": "B looks away"},
                     "acceptance": ["keep B guarded"]},
                ],
                "art_direction": {"mood": "quiet tension"},
                "scene_timeline": {
                    "actor_events": [],
                    "performance_events": [],
                    "dialogue_events": [{"event_id": "D01", "line_id": "LINE-001",
                                         "start": 1, "end": 3}],
                    "reaction_events": [],
                    "camera_events": [],
                    "composition_events": [],
                    "sound_events": [],
                },
                "audio_direction": {"room_tone": "kitchen hum"},
            },
            {
                "scene_id": "SC02",
                "location_asset_id": "LOC02",
                "dramatic_change": "B refuses to continue",
                "starting_state": {"A": "unsatisfied", "B": "withdrawn"},
                "ending_state": {"A": "resolved to act", "B": "gone"},
                "audience_state": {"A": "knows the stake"},
                "beats": [{"beat_id": "B02", "summary": "B leaves"}],
                "blocking": {"A": "at table", "B": "at the stairs"},
                "shots": [{"shot_id": "SC02-SH01", "scene_start": 0, "scene_end": 6}],
                "jobs": [
                    {"job_id": "S03", "duration_seconds": 6, "h3_mode": "Ref2VA",
                     "shot_refs": ["SC02-SH01"], "scene_time_range": [0, 6],
                     "continuity_mode": "scene_opening", "seam_method": "hard_cut",
                     "handoff_in": {"prompt_anchor": "B at the stairs"},
                     "handoff_out": {"prompt_anchor": "A alone at the table"},
                     "acceptance": ["keep the silence"]}
                ],
                "art_direction": {"mood": "cold aftermath"},
                "scene_timeline": {
                    "actor_events": [],
                    "performance_events": [],
                    "dialogue_events": [{"event_id": "D02", "line_id": "LINE-002",
                                         "start": 1, "end": 3}],
                    "reaction_events": [],
                    "camera_events": [],
                    "composition_events": [],
                    "sound_events": [],
                },
                "audio_direction": {"room_tone": "stairwell echo"},
            },
        ],
    }
    write_json(root / "task/drama/drama-plan.json", plan)
    for index in range(1, 4):
        (root / f"prompts/job{index:02d}.md").write_text(
            f"## H3 BODY\n[Shot 1] body for drama job {index}\n", encoding="utf-8")


def bootstrap_g1(root: Path) -> None:
    """G1 is the main director's in-session self-check; no report file is required."""
    return None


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

    def signed_run(self, *, route="dance", mutate=None, sign=True, invoke_error=None):
        def fake(request, creator, timeout):
            if invoke_error:
                raise invoke_error
            targets = sorted(request["prompts"].keys(), key=rc._sequence_key)
            response = {"call_id": request["call_id"], "review_mode": "HOST_SUBAGENT",
                        "g2_status": "PASS", "g3_status": "PASS",
                        "g2_coverage": targets,
                        "g2": "G2 review evidence for " + ", ".join(targets),
                        "g3": "G3 consistency evidence for mode=" + str(request.get("review_mode"))}
            if mutate:
                mutate(request, response)
            if sign:
                response["host_signature"] = self.signer.sign(rr.review_message(request, response)).hex()
            return response
        with patch("review_receipt.native_exchange", side_effect=fake):
            return rr.run_prompt_audit(self.root, route, native_creator="creator-session")

    def gate(self, *, route="dance"):
        result = cd.Result()
        with patch.object(cd, "_independent_prompt_review_opted_in", return_value=True):
            cd._check_prompt_audit(self.root, result, route=route)
        facts = {row["fact_id"]: row["value"] for row in result.facts}
        return result, {e["code"] for e in result.errors}, facts

    def test_first_review_requires_all_29_prompts(self):
        make_dance_project(self.root)
        bootstrap_g1(self.root)
        doc = self.signed_run()
        self.assertEqual(doc["status"], "REVIEW_RETURNED", doc)
        self.assertEqual(doc["review_mode"], "full")
        self.assertEqual(len(doc["required_targets"]), 29)
        self.assertFalse((self.root / "task/prompt-review-request.md").exists())
        self.assertFalse((self.root / "task/prompt-audit.md").exists())
        record = json.loads((self.root / doc["evidence_record"]).read_text(encoding="utf-8"))
        request = record["request"]
        self.assertEqual(request["role"], "prompt_art_review/v2")
        self.assertEqual(request["review_mode"], "full")
        self.assertEqual(len(request["prompts"]), 29)
        self.assertEqual(request["context_prompts"], {})
        basis = cd.audit_basis(self.root, "dance")
        rc.verify_packet(json.dumps(request, ensure_ascii=False).encode("utf-8"), basis, "dance", self.root)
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
        self.assertTrue(rc.review_scope(self.root, basis, "dance")["status"] == "COVERED")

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
        write_json(self.root / "project.manifest.json",
                   {"mode": "dance", "delivery_scope": "generate"})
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

    def test_manual_markdown_is_not_a_review_gate_evidence_and_tampered_history_is_rejected(self):
        make_dance_project(self.root)
        (self.root / "task/prompt-audit.md").write_text(
            "G1 结论：PASS\nG2 结论：PASS\nG3 结论：PASS\n## G2\nclaimed reviewed\n", encoding="utf-8")
        default_result = cd.Result()
        cd._check_prompt_audit(self.root, default_result, route="dance")
        self.assertEqual(default_result.errors, [])
        result, codes, facts = self.gate()
        self.assertTrue(codes)
        self.assertNotEqual(facts.get("prompt_audit_independence"), "INDEPENDENT_REVIEW")

        # Tampered signed historical evidence is rejected, never silently ignored.
        self.tmp.cleanup()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        make_dance_project(self.root)
        self.signed_run()
        record_path = next((self.root / rr.EVIDENCE_DIR_REL).glob("*.json"))
        record = json.loads(record_path.read_bytes())
        record["response"]["g2"] = "tampered signed review prose"
        record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        result, codes, facts = self.gate()
        self.assertTrue(codes)
        self.assertNotEqual(facts.get("prompt_audit_independence"), "INDEPENDENT_REVIEW")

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
        cd._check_prompt_audit(copy_root, result, route="dance")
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

    def test_split_dance_jobs_share_exact_design_and_scoped_review(self):
        import knowledge_architecture as ka
        make_dance_project(self.root, count=3, motions={2: ["M2a", "M2b"]})
        path = self.root / "task/storyboard.json"
        board = json.loads(path.read_text(encoding="utf8"))
        segment = board["segments"][1]
        segment.update(seconds=4, shots=[], jobs=[])
        names = ["prompts/seg02-j01.md", "prompts/seg02-j02.md"]
        for i, name in enumerate(names):
            sid = f"SEG02-SH0{i+1}"
            segment["shots"].append({"id": sid, "motion_refs": [["M2a"], ["M2b"]][i],
                                     "start": i*2, "end": i*2+2})
            segment["jobs"].append({"id": f"SEG02-J0{i+1}", "shots": [sid]})
            (self.root / name).write_text(f"## H3 BODY\n[Shot 1] {sid}\n", encoding="utf8")
        write_json(path, board)
        (self.root / "prompts/seg02.md").unlink()
        bootstrap_g1(self.root)
        basis = cd.audit_basis(self.root, "dance")
        import build_review_request as builder
        packet, _ = builder.compose_audit(self.root, "dance")
        self.assertEqual(list(packet["review_targets"]), ["prompts/seg01.md", *names, "prompts/seg03.md"])
        import subprocess
        batch = json.loads(subprocess.check_output([
            sys.executable, "-X", "utf8", "-B", builder.__file__, "--route", "dance",
            "--project", str(self.root), "--prompt-audit", "--g2-batch", "2/2"]))
        for key in ("prompts", "design_slices", "target_rules_sha256", "target_dependencies_sha256"):
            self.assertEqual(list(batch[key]), [names[1], "prompts/seg03.md"])
        self.assertEqual({s["prompt"] for s in batch["shared_design"]["review_focus"]["shots"]},
                         set(batch["prompts"]))
        outside = batch["shared_design"]["neighbors"][names[1]]["previous"]
        self.assertEqual(outside["job_id"], "SEG02-J01")
        self.assertEqual(outside["draft_excerpt"], "[Shot 1] SEG02-SH01")
        self.assertNotIn("neighbors", packet["shared_design"])
        doc = ka.dance_job_context(self.root, "dance", "SEG02-J02")
        self.assertIn(doc["job"]["shot_direction"]["camera_cause"], packet["instruction"])
        self.assertEqual(set(doc["writing"]["guidance"]), {"共通", "舞蹈", "画面"})
        self.assertEqual([s["shot_id"] for s in doc["shots"]], ["SEG02-SH02"])
        self.assertEqual(doc["job"]["neighbors"]["previous"]["shot_id"], "SEG02-SH01")
        local = packet["design_slices"][names[1]]
        self.assertEqual(local, doc["job"]["design"])
        self.assertEqual(local["dance_composition_segment"]["motions"], [{"id": "M2b"}])
        self.assertEqual(local["storyboard_segment"]["shots"], [segment["shots"][1]])
        focus = packet["shared_design"]["review_focus"]
        self.assertEqual(focus["questions"], doc["job"]["questions"])
        self.assertIn("dance_frame", focus["questions"])
        self.assertTrue(rc.verify_packet(json.dumps(packet), basis, "dance", self.root))
        focus["questions"].clear()
        with self.assertRaisesRegex(ValueError, "共享设计"):
            rc.verify_packet(json.dumps(packet), basis, "dance", self.root)
        path = self.root / "task/dance-composition.json"
        composition = json.loads(path.read_text(encoding="utf8"))
        composition["segments"][1]["motions"][1]["description"] = "recover on the heel"
        write_json(path, composition)
        updated = cd.audit_basis(self.root, "dance")["target_dependencies"]
        self.assertEqual([k for k, v in basis["target_dependencies"].items() if updated[k] != v], [names[1]])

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

    def test_custom_drama_order_survives_review_and_local_edits(self):
        make_drama_project(self.root)
        path = self.root / "task/drama/drama-plan.json"
        plan = json.loads(path.read_text(encoding="utf-8"))
        names = ["prompts/zeta.md", "prompts/middle.md", "prompts/alpha.md"]
        jobs = [job for scene in plan["scenes"] for job in scene["jobs"]]
        for i, (job, rel) in enumerate(zip(jobs, names), 1):
            job["prompt_file"] = rel
            (self.root / f"prompts/job{i:02d}.md").rename(self.root / rel)
        write_json(path, plan)
        first = self.signed_run(route="drama")
        self.assertEqual(first["required_targets"], names)
        basis = cd.audit_basis(self.root, "drama")
        self.assertEqual(rc.review_scope(self.root, basis, "drama")["status"], "COVERED")
        jobs[1]["window_plan"] = {"schema": "window-plan/v1"}
        write_json(path, plan)
        scope = rc.review_scope(self.root, cd.audit_basis(self.root, "drama"), "drama")
        self.assertEqual(scope["required"], [names[1]])
        self.assertEqual(scope["context"], [names[0], names[2]])
        self.assertEqual(self.signed_run(route="drama")["review_mode"], "incremental")
        (self.root / names[0]).write_text("## H3 BODY\nchanged\n", encoding="utf-8")
        scope = rc.review_scope(self.root, cd.audit_basis(self.root, "drama"), "drama")
        self.assertEqual(scope["required"], [names[0]])

    def test_drama_job_edit_invalidates_only_that_target(self):
        make_drama_project(self.root)
        first = self.signed_run(route="drama")
        self.assertEqual(first["status"], "REVIEW_RETURNED", first)
        self.assertEqual(first["review_mode"], "full")
        self.assertEqual(first["required_targets"],
                         ["prompts/job01.md", "prompts/job02.md", "prompts/job03.md"])
        result, codes, facts = self.gate(route="drama")
        self.assertEqual(codes, set(), result.errors)
        plan_path = self.root / "task/drama/drama-plan.json"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan["scenes"][0]["jobs"][1]["window_plan"] = {"schema": "window-plan/v1"}
        write_json(plan_path, plan)
        basis = cd.audit_basis(self.root, "drama")
        evidence = rc.evaluate_evidence(self.root, "drama", basis)
        self.assertEqual(set(evidence["coverage"]),
                         {"prompts/job01.md", "prompts/job03.md"})
        scope = rc.review_scope(self.root, basis, "drama")
        self.assertEqual(scope["review_mode"], "incremental")
        self.assertEqual(scope["required"], ["prompts/job02.md"])
        self.assertEqual(set(scope["context"]), {"prompts/job01.md", "prompts/job03.md"})
        # Plan timestamps/version are mechanism metadata, not a design change.
        plan["updated_at"] = "2026-12-25T01:00:00+00:00"
        plan["plan_version"] = 2
        write_json(plan_path, plan)
        basis = cd.audit_basis(self.root, "drama")
        self.assertEqual(set(rc.evaluate_evidence(self.root, "drama", basis)["coverage"]),
                         {"prompts/job01.md", "prompts/job03.md"})
        second = self.signed_run(route="drama")
        self.assertEqual(second["review_mode"], "incremental")
        self.assertEqual(second["required_targets"], ["prompts/job02.md"])
        result, codes, facts = self.gate(route="drama")
        self.assertEqual(codes, set(), result.errors)
        self.assertEqual(facts["prompt_audit_independence"], "INDEPENDENT_REVIEW")

    def test_drama_scene_and_global_plan_edits_match_real_dependency_scope(self):
        make_drama_project(self.root)
        self.assertEqual(self.signed_run(route="drama")["status"], "REVIEW_RETURNED")
        plan_path = self.root / "task/drama/drama-plan.json"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan["scenes"][0]["blocking"]["A"] = "standing at table"
        write_json(plan_path, plan)
        basis = cd.audit_basis(self.root, "drama")
        self.assertEqual(set(rc.evaluate_evidence(self.root, "drama", basis)["coverage"]),
                         {"prompts/job03.md"})
        scope = rc.review_scope(self.root, basis, "drama")
        self.assertEqual(scope["review_mode"], "incremental")
        self.assertEqual(scope["required"], ["prompts/job01.md", "prompts/job02.md"])
        plan["directorial_thesis"]["visual_motif"] = "changed global thesis"
        write_json(plan_path, plan)
        basis = cd.audit_basis(self.root, "drama")
        self.assertEqual(rc.evaluate_evidence(self.root, "drama", basis)["coverage"], {})
        scope = rc.review_scope(self.root, basis, "drama")
        self.assertEqual(scope["review_mode"], "full")
        self.assertEqual(scope["required"],
                         ["prompts/job01.md", "prompts/job02.md", "prompts/job03.md"])

    def test_drama_referenced_dialogue_and_voice_edits_scope_to_their_scene(self):
        make_drama_project(self.root)
        self.assertEqual(self.signed_run(route="drama")["status"], "REVIEW_RETURNED")
        plan_path = self.root / "task/drama/drama-plan.json"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan["dialogue_lines"][0]["text"] = "Open it now."
        write_json(plan_path, plan)
        basis = cd.audit_basis(self.root, "drama")
        self.assertEqual(set(rc.evaluate_evidence(self.root, "drama", basis)["coverage"]),
                         {"prompts/job03.md"})
        scope = rc.review_scope(self.root, basis, "drama")
        self.assertEqual(scope["required"], ["prompts/job01.md", "prompts/job02.md"])
        self.assertEqual(self.signed_run(route="drama")["status"], "REVIEW_RETURNED")
        plan["voice_profiles"][1]["voice_description"] = "bright defensive voice"
        write_json(plan_path, plan)
        basis = cd.audit_basis(self.root, "drama")
        self.assertEqual(set(rc.evaluate_evidence(self.root, "drama", basis)["coverage"]),
                         {"prompts/job01.md", "prompts/job02.md"})
        scope = rc.review_scope(self.root, basis, "drama")
        self.assertEqual(scope["review_mode"], "incremental")
        self.assertEqual(scope["required"], ["prompts/job03.md"])

    def test_drama_review_slice_carries_authoritative_local_design(self):
        make_drama_project(self.root)
        basis = cd.audit_basis(self.root, "drama")
        request = rc.art_request(self.root, basis, "drama")
        first = request["design_slices"]["prompts/job01.md"]
        third = request["design_slices"]["prompts/job03.md"]
        shared = request["shared_design"]
        focus = shared["review_focus"]
        self.assertTrue(focus["questions"])
        self.assertIn("prompts/job01.md", {row["prompt"] for row in focus["shots"]})
        forged_focus = json.loads(json.dumps(request))
        forged_focus["shared_design"]["review_focus"]["questions"] = {}
        with self.assertRaises(ValueError):
            rc.verify_packet(json.dumps(forged_focus), basis, "drama", self.root)
        scene = shared["scenes"][first["scene_id"]]
        self.assertIn("scene_timeline", scene)
        self.assertIn("blocking", scene)
        self.assertIn("audio_direction", scene)
        self.assertNotIn("jobs", scene)
        for legacy in ("art_direction", "dramatic_change", "beats", "shots"):
            self.assertNotIn(legacy, scene)
        for legacy in ("acceptance", "handoff_in", "handoff_out", "seam_method"):
            self.assertNotIn(legacy, first["job"])
        self.assertIn("job_id", first["job"])
        self.assertEqual(first["dialogue_line_ids"], ["LINE-001"])
        self.assertEqual(first["voice_profile_ids"], ["VOICE-A"])
        self.assertEqual(third["dialogue_line_ids"], ["LINE-002"])
        self.assertEqual(third["voice_profile_ids"], ["VOICE-B"])
        self.assertNotIn("scene", first)
        self.assertNotIn("dialogue_lines", first)
        self.assertEqual(json.dumps(request["design_slices"], ensure_ascii=False).count("scene_timeline"), 0)
        self.assertIn("VOICE-A", [p["voice_id"] for p in shared["voice_profiles"]])
        self.assertTrue(rc.verify_packet(json.dumps(request), basis, "drama", self.root))
        forged = json.loads(json.dumps(request))
        forged["shared_design"]["scenes"][first["scene_id"]]["scene_timeline"]["dialogue_events"][0]["end"] = 5
        with self.assertRaisesRegex(ValueError, "共享设计上下文"):
            rc.verify_packet(json.dumps(forged), basis, "drama", self.root)


if __name__ == "__main__":
    unittest.main()


class NativeReviewIdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        make_dance_project(self.root)

    def run_native(self, reviewer_session, *, call_id="echo", mutate=None):
        def fake(request, creator, timeout):
            targets = sorted(request["prompts"].keys(), key=rc._sequence_key)
            response = {"review_mode": "HOST_SUBAGENT", "g2_status": "PASS", "g3_status": "PASS",
                        "g2_coverage": targets,
                        "g2": "G2 evidence", "g3": "G3 evidence",
                        "reviewer_session": reviewer_session}
            if call_id == "echo":
                response["call_id"] = request["call_id"]
            elif call_id is not None:
                response["call_id"] = call_id
            if mutate:
                mutate(request, response)
            return response
        with patch("review_receipt.native_exchange", side_effect=fake):
            return rr.run_prompt_audit(self.root, "dance", native_creator="creator-session", timeout=30)

    def test_native_review_uses_request_call_id(self):
        doc = self.run_native("reviewer-session")
        record = json.loads((self.root / doc["evidence_record"]).read_text(encoding="utf-8"))
        self.assertEqual(record["host_call"]["call_id"], record["request"]["call_id"])
        self.assertEqual(doc["status"], "REVIEW_RETURNED")

    def test_native_review_rejects_missing_or_stale_call_id(self):
        with self.assertRaisesRegex(ValueError, "call_id"):
            self.run_native("reviewer-session", call_id=None)
        with self.assertRaisesRegex(ValueError, "call_id"):
            self.run_native("reviewer-session", call_id="previous-request-id")
        evidence = self.root / "task/reviews/prompt-review-calls"
        self.assertEqual(list(evidence.glob("*.json")) if evidence.exists() else [], [])

    def test_native_review_rejects_creator_identity(self):
        with self.assertRaises(ValueError):
            self.run_native("creator-session")
