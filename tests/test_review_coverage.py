"""Deterministic review-contract tests, not reviewer reasoning tests."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import review_coverage as rc


def batch(files, evidence="Actual comparison evidence.", status="PASS", basis="current"):
    return "审核批次：" + json.dumps({"files": files, "status": status, "basis_sha256": basis}) + "\n" + evidence


class ReviewCoverageTests(unittest.TestCase):
    def test_native_session_does_not_require_machine_policy(self):
        import check_deliverables as cd
        import review_receipt as rr
        import io
        with tempfile.TemporaryDirectory() as temp, patch.dict("os.environ", {"H3AV_REVIEW_POLICY":"native"}), \
                patch.object(rr, "_host_review_key", side_effect=AssertionError("unexpected machine key")), \
                patch.dict(sys.modules, {"cryptography": None}):
            root = Path(temp)
            task = root / "task"
            task.mkdir()
            (root / "prompts").mkdir()
            for name, data in {"creative_context":{"route":"dance", "delivery_scope":"prompts"},
                               "storyboard":{"segments":[{"id":"SEG01", "shots":[{"id":"SH01"}]}]},
                               "segment-plan":{"segments":[{"id":"SEG01"}]},
                               "dance-composition":{"segments":[]}, "art-direction":{},
                               "creative_decisions":{}, "knowledge_trace":{}}.items():
                (task / (name+".json")).write_text(json.dumps(data))
            (task / "master-prompt.md").write_text("master")
            (root / "prompts/seg01.md").write_text("## H3 BODY\n[Shot 1] turn")
            import reading_receipt as reading
            for stage in ("intake", "design", "prompts"):
                reading.open_stage(root, "dance", reading.detect_task_type(root, "dance"), stage)
            design = cd.audit_basis(root, "dance")["basis_components"]["design_sha256"]
            audit = task / "prompt-audit.md"
            audit.write_text(f"设计依据 SHA256：{design}\nG1 结论：PASS\n## G1 — Design Readiness\n"
                             '分类复核：{"L0":"timeline","L1":"phrase","L2":"style","L3":"scope"}\n'
                             "## G2 — Batch Prompt Integrity\n## G3 — Whole-Work Consistency\n", encoding="utf8")

            def gate():
                result = cd.Result()
                cd._check_prompt_audit(audit, result, root=root, route="dance")
                return result.errors

            def relay(session):
                stream = io.StringIO()
                def reply():
                    packet = json.loads(stream.getvalue())["request"]
                    return json.dumps(dict(review_mode="HOST_SUBAGENT", reviewer_session=session,
                        call_id=packet["call_id"], g2_status="PASS", g3_status="PASS",
                        g2_coverage=list(packet["prompts"]), g2="Turn follows the beat.",
                        g3="The single shot sustains the visual motif."))
                with patch("sys.stdout", stream), patch("sys.stdin.readline", side_effect=reply):
                    return rr.run_prompt_audit(root, "dance", native_creator="writer")

            with self.assertRaisesRegex(ValueError, "UNVERIFIED"):
                relay("writer")
            doc = relay("reviewer")
            self.assertEqual(doc["assurance"], "HOST_RECORDED")
            self.assertEqual(doc["status"], "REVIEW_RETURNED")
            receipt_text = (root / "task/prompt-audit.md").read_text(encoding="utf-8")
            self.assertIn("审核证据等级：HOST_RECORDED", receipt_text)
            self.assertIn("不是身份认证", receipt_text)
            self.assertFalse(gate(), gate())
            with patch.dict("os.environ", {"H3AV_REVIEW_POLICY":"signed"}):
                self.assertTrue(gate())
            evidence = root / doc["evidence_record"]
            record = json.loads(evidence.read_bytes())
            record["response"]["g3"] += "changed"
            evidence.write_text(json.dumps(record))
            self.assertTrue(gate())

    def test_local_prompt_repair_retains_only_attributable_unchanged_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            files = {"a": "old", "b": "same"}
            rows = [{"job_id": name, "shot_id": "shot", "prompt": name} for name in files]
            basis = {"route": "dance", "review_receipt_path": rc.AUDIT_REL,
                     "basis_sha256": "design", "prompt_sha256": "original",
                     "review_targets": files, "dance_review": {"shots": rows}}
            rc.sync_pending(root, basis)
            path = root / rc.AUDIT_REL
            prefix = path.read_text(encoding="utf8").split("## G2")[0]
            evidence = "\n".join("镜头复核：" + json.dumps(dict(r, L0="time", L1="phrase",
                                  L2="style", L3="identity")) for r in rows)
            path.write_text(prefix + "## G2\n" + batch(files, evidence, basis="design") +
                            "\n## G3\nprior\n", encoding="utf8")
            result = rc.sync_pending(root, dict(basis, prompt_sha256="changed",
                                                review_targets={"a": "new", "b": "same"}))
            self.assertEqual(result["invalidated_files"], ["a"])
            text = path.read_text(encoding="utf8")
            self.assertIn('"job_id": "b"', text)
            self.assertNotIn('"job_id": "a"', text)
            self.assertIn("G3 结论：NOT_RUN", text)


    def test_drama_focus_by_intersection_and_voice(self):
        plan = {"dialogue_lines": [{"line_id": "A", "vocal_mode": "voiceover"},
                                   {"line_id": "B", "vocal_mode": "off_screen_dialogue"}],
                "scenes": [{"jobs": [{"job_id": "J1", "scene_time_range": [0, 4], "shot_refs": ["a", "b"]},
                                     {"job_id": "J2", "scene_time_range": [4, 8], "shot_refs": ["c", "d"]}],
                            "shots": [{"shot_id": key, "scene_start": 2*i, "scene_end": 2*i+2}
                                      for i, key in enumerate("abcd")],
                            "scene_timeline": {"dialogue_events": [
                                {"line_id": "A", "start": 0, "end": 2},
                                {"line_id": "B", "start": 3, "end": 5}]},
                            "combat_events": [{"start": 2, "end": 3}],
                            "vfx_events": [{"start": 4, "end": 6}]}]}
        shots = rc._drama_shots(plan)
        self.assertEqual([s["focus"] for s in shots], [
            ["voiceover"], ["off_screen_dialogue", "combat"],
            ["off_screen_dialogue", "carry", "vfx"], ["visual"]])
        self.assertEqual(shots[2]["line_ids"], ["B"])
        del plan["scenes"][0]["shots"][3]["scene_start"]
        self.assertEqual(rc._drama_shots(plan)[3]["focus"], ["unknown"])

    def test_dance_focus_is_scoped_to_authored_shot(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "task").mkdir()
            path = root / "task/storyboard.json"
            shots = [{"id": "a", "motion_refs": ["M01"]}, {"id": "b", "motion_refs": []}]
            plan = {"segments": [{"id": "SEG01", "shots": shots}]}
            path.write_text(json.dumps(plan))
            review = rc.dance_review(root)
            self.assertEqual(set(review["questions"]), {"phrase", "insert"})
            shots[1]["knowledge_refs"] = ["L2.dance_vfx", "L2.high_speed_camera"]
            path.write_text(json.dumps(plan))
            review = rc.dance_review(root)
            self.assertEqual(review["shots"][0]["focus"], ["phrase"])
            self.assertEqual(review["shots"][1]["focus"], ["insert", "vfx", "speed"])
            self.assertNotIn("voiceover", review["questions"])

    def test_short_art_review_keeps_file_coverage_and_g1(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "task").mkdir()
            (root / "prompts").mkdir()
            (root / "task/storyboard.json").write_text(json.dumps({
                "segments": [{"id": "SEG01", "shots": [{"id": "A"}, {"id": "B"}]}]}))
            (root / "prompts/seg01.md").write_text("body")
            g1 = "分类复核：" + json.dumps(dict(L0="time", L1="phrase", L2="style", L3="scope"))
            parts = {"G1": g1, "G2": batch(rc.targets(root, "dance"), "turn readable, cut preserves peak"),
                     "G3": "Opening and ending share the same movement theme."}
            self.assertFalse(rc.video_section_errors(parts, root, "dance"))
            for label in ("G1", "G2", "G3"):
                self.assertTrue(rc.video_section_errors({**parts, label: ""}, root, "dance"))
            (root / "prompts/seg01.md").write_text("changed")
            self.assertTrue(rc.video_section_errors(parts, root, "dance"))

    def test_art_packet_excludes_media_and_rejects_substitution(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "prompts").mkdir()
            (root / "prompts/job01.md").write_text("assets/private.png\n## H3 BODY\n[Shot 1] hold", encoding="utf8")
            basis = {"prompt_sha256": "a", "basis_sha256": "b", "review_targets": rc.targets(root, "drama"),
                     "review_job_inputs": {"file": "hidden.png"}, "drama_review": {"shots": []}}
            packet = rc.art_request(root, basis, "drama")
            self.assertNotIn(".png", json.dumps(packet))
            rc.verify_packet(json.dumps(packet), basis, "drama", root)
            for change in ({"prompts": {}}, {"route": "dance"}, {"design_sources": {"img": "x.png"}}):
                with self.assertRaises(ValueError):
                    rc.verify_packet(json.dumps({**packet, **change}), basis, "drama", root)

    def test_drama_plan_scope_and_independent_review(self):
        import check_deliverables as cd
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task/drama").mkdir(parents=True)
            (root / "prompts").mkdir()
            jobs = [{"job_id": "A", "shot_refs": ["X", "Y"]}, {"job_id": "B", "shot_refs": ["Y"]}]
            (root / "task/drama/drama-plan.json").write_text(
                json.dumps({"scenes": [{"jobs": jobs}]}), encoding="utf8")
            for filename in ("job01.md", "job02.md"):
                (root / "prompts" / filename).write_text("prompt", encoding="utf8")
            review = cd.audit_basis(root, "drama")["drama_review"]
            self.assertEqual(len(review["shots"]), 3)
            evidence = {"L0": "图一绑定主角", "L1": "抬头回应", "L2": "静默蓄势", "L3": "门在左侧"}
            overall = "分类复核：" + json.dumps(evidence)
            marks = ["镜头复核：" + json.dumps({**s, **evidence}) for s in review["shots"]]
            files = rc.targets(root, "drama")
            parts = {"G1": overall, "G2": batch(files, "\n".join(marks)), "G3": overall}
            self.assertFalse(rc.video_section_errors(parts, root, "drama"))
            for bad in (marks[:-1], marks + marks[:1], [marks[0].replace('"L1"', '"X"'), *marks[1:]]):
                self.assertTrue(rc.drama_errors({**parts, "G2": batch(files, "\n".join(bad))}, review))
            self.assertTrue(rc.drama_errors({**parts, "G1": "ready"}, review))
            self.assertTrue(rc.drama_errors({**parts, "G3": overall.replace('"L3"', '"X"')}, review))
            swapped = "\n".join(batch({name: files[name]}, "\n".join(group))
                                for name, group in zip(sorted(files), [marks[2:], marks[:2]]))
            self.assertTrue(rc.drama_errors({**parts, "G2": swapped}, review))
            path = root / "task/prompt-audit.md"
            def errors(mode, extra=""):
                path.write_text(f"审计方式：{mode}\n{extra}", encoding="utf8")
                result = cd.Result()
                cd._check_prompt_audit(path, result, root, "drama")
                return {e["code"] for e in result.errors}
            self.assertIn("E_PROMPT_AUDIT_INDEPENDENT_REQUIRED", errors("SELF_REVIEW"))
            self.assertIn("E_PROMPT_AUDIT_REQUEST_REQUIRED", errors("HOST_INDEPENDENT"))
            self.assertIn("E_PROMPT_AUDIT_REQUEST_REQUIRED",
                          errors("HOST_INDEPENDENT",
                                 "评审调用：NO_CALL_RECORDED\n评审请求 SHA256：" + "a" * 64))
            self.assertIn("E_PROMPT_AUDIT_REQUEST_MISMATCH",
                          errors("HOST_INDEPENDENT", "评审调用：session-1\n评审请求 SHA256：bad"))

    def test_dance_shot_scope_and_independence(self):
        import check_deliverables as cd
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task").mkdir()
            (root / "prompts").mkdir()
            (root / "task/storyboard.json").write_text(json.dumps({"segments": [
                {"id": "S01", "shots": [{"id": "A", "shot_id": "catalog"}, {"id": "B", "shot_id": "catalog"}]},
                {"id": "S02", "shots": [{"id": "A", "shot_id": "catalog"}]}]}))
            for name in ("seg01.md", "seg02.md"):
                (root / "prompts" / name).write_text("prompt")
            review = cd.audit_basis(root, "dance")["dance_review"]
            self.assertEqual([(r["job_id"], r["shot_id"]) for r in review["shots"]],
                             [("S01", "A"), ("S01", "B"), ("S02", "A")])
            evidence = {"L0": "actual binding", "L1": "weight transfer", "L2": "phrase peak", "L3": "no authorized VFX"}
            overall = "分类复核：" + json.dumps(evidence)
            marks = ["镜头复核：" + json.dumps({**row, **evidence}) for row in review["shots"]]
            files = rc.targets(root, "dance")
            parts = {"G1": overall, "G2": batch(files, "\n".join(marks)), "G3": overall}
            self.assertFalse(rc.video_section_errors(parts, root, "dance"))
            for altered in (marks[:-1], marks + marks[:1], [marks[0].replace('A', 'catalog'), *marks[1:]]):
                self.assertTrue(rc.video_section_errors({**parts, "G2": batch(files, "\n".join(altered))}, root, "dance"))
            for mode, code in (("SELF_REVIEW", "INDEPENDENT_REQUIRED"), ("HOST_SESSION", "REQUEST_REQUIRED")):
                path = root / "task/prompt-audit.md"
                path.write_text("审计方式：" + mode, encoding="utf-8")
                result = cd.Result()
                cd._check_prompt_audit(path, result, root, "dance")
                self.assertIn("E_PROMPT_AUDIT_" + code, {e["code"] for e in result.errors})

    def test_dance_final_receipt_must_cover_current_film(self):
        import review_receipt as rr
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task").mkdir()
            (root / "output").mkdir()
            (root / "task/review-request.md").write_text("review request")
            (root / "prompt.md").write_text("prompt")
            film = root / "output/final.mp4"
            film.write_bytes(b"test film bytes")
            (root / "task/last-run.json").write_text(json.dumps({"delivery": {
                "scope": "full", "status": "merged", "file": "output/final.mp4",
                "sha256": hashlib.sha256(film.read_bytes()).hexdigest()}}))
            rr.write_receipt(root, reviewer="test", artifacts=["prompt.md"])
            self.assertTrue(rr.delivery_review_errors(root, rr.inspect_review_state(root)))
            rr.write_receipt(root, reviewer="test", artifacts=["output/final.mp4"])
            self.assertFalse(rr.delivery_review_errors(root, rr.inspect_review_state(root)))
            film.write_bytes(b"changed")
            self.assertEqual(rr.inspect_review_state(root)["state"], "PENDING")

    def test_final_acceptance_requires_explicit_visual_and_artistic_verdict(self):
        import review_receipt as rr
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task").mkdir()
            (root / "task/review-request.md").write_text("review request")
            (root / "output").mkdir()
            film = root / "output/final.mp4"
            film.write_bytes(b"film")
            # legacy receipt without acceptance is REVIEWED but not finally accepted
            rr.write_receipt(root, reviewer="test", artifacts=["output/final.mp4"])
            state = rr.inspect_review_state(root)
            self.assertEqual(state["state"], "REVIEWED")
            self.assertIn("E_FINAL_ACCEPTANCE_NOT_RUN",
                          {x["code"] for x in rr.final_acceptance_errors(root, state)})
            # technical/contract pass with visual NOT_RUN cannot pass
            rr.write_receipt(root, reviewer="test", artifacts=["output/final.mp4"],
                             verdict="PASS", visual_verification="not_run", blocking_count=0)
            state = rr.inspect_review_state(root)
            self.assertEqual({x["code"] for x in rr.final_acceptance_errors(root, state)},
                             {"E_FINAL_VISUAL_NOT_VERIFIED"})
            self.assertEqual(rr.final_acceptance_dimensions(root, state)["state"], "NOT_RUN")
            # open blocking also blocks
            rr.write_receipt(root, reviewer="test", artifacts=["output/final.mp4"],
                             verdict="PASS", visual_verification="verified", blocking_count=2)
            state = rr.inspect_review_state(root)
            self.assertIn("E_FINAL_BLOCKING_OPEN",
                          {x["code"] for x in rr.final_acceptance_errors(root, state)})
            # fully explicit acceptance is the only accepted state
            rr.write_receipt(root, reviewer="test", artifacts=["output/final.mp4"],
                             verdict="PASS", visual_verification="verified", blocking_count=0)
            state = rr.inspect_review_state(root)
            self.assertFalse(rr.final_acceptance_errors(root, state))
            dims = rr.final_acceptance_dimensions(root, state)
            self.assertEqual((dims["state"], dims["visual"], dims["artistic"], dims["blocking_open"]),
                             ("ACCEPTED", "verified", "PASS", 0))
            with self.assertRaises(ValueError):
                rr.write_receipt(root, reviewer="test", artifacts=["output/final.mp4"],
                                 verdict="PASS", visual_verification="verified")

    def test_prompt_audit_request_is_separate_from_art_review_request(self):
        import check_deliverables as cd
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task").mkdir(parents=True)
            (root / "prompts").mkdir()
            (root / "prompts/job01.md").write_text("prompt", encoding="utf-8")
            prompt_sha, basis_sha = "a" * 64, "b" * 64
            prompt_request = json.dumps({"prompt_sha256": prompt_sha, "basis_sha256": basis_sha,
                                         "call_id": "call-1"}, ensure_ascii=False)
            (root / "task/prompt-review-request.md").write_text(prompt_request, encoding="utf-8")
            (root / "task/review-request.md").write_text("ART REVIEW FEED ONLY", encoding="utf-8")
            request_hash = hashlib.sha256(prompt_request.encode("utf-8")).hexdigest()
            audit = root / "task/prompt-audit.md"
            audit.write_text("\n".join([
                "审计对象：job01", "审计对象 SHA256：" + prompt_sha,
                "审计依据：plan", "审计依据 SHA256：" + basis_sha,
                "审计方式：HOST_SUBAGENT", "评审调用：subagent-session-7",
                "评审请求 SHA256：" + request_hash,
                "G1 结论：PASS", "G2 结论：PASS", "G3 结论：PASS",
                "## G1 — Design Readiness", "ready",
                "## G2 — Batch Prompt Integrity", "checked",
                "## G3 — Whole-Work Consistency", "checked", "Final Recheck：verified"]),
                encoding="utf-8")
            basis = {"prompt_sha256": prompt_sha, "basis_sha256": basis_sha}
            with patch.object(cd, "audit_basis", return_value=basis), \
                    patch.object(cd.reading_receipt, "verify_receipt", return_value=[]):
                res = cd.Result()
                cd._check_prompt_audit(audit, res, root=root, route="drama")
                self.assertNotIn("E_PROMPT_AUDIT_REQUEST_MISMATCH",
                                 {row["code"] for row in res.errors})
                facts = {row["fact_id"]: row["value"] for row in res.facts}
                self.assertEqual(facts.get("prompt_audit_independence"), "RECORDED_NOT_ATTESTED")
                self.assertEqual(facts["prompt_review_evidence"], "UNVERIFIED")
                self.assertIn("E_PROMPT_AUDIT_UNVERIFIED", {e["code"] for e in res.errors})
                # Using the art-review request hash must not satisfy the prompt-audit gate.
                art_hash = hashlib.sha256((root / "task/review-request.md").read_bytes()).hexdigest()
                audit.write_text(audit.read_text(encoding="utf-8").replace(request_hash, art_hash),
                                 encoding="utf-8")
                res2 = cd.Result()
                cd._check_prompt_audit(audit, res2, root=root, route="drama")
                self.assertIn("E_PROMPT_AUDIT_REQUEST_MISMATCH",
                              {row["code"] for row in res2.errors})

    def test_independent_host_binds_request_and_review(self):
        import review_receipt as rr
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        except ImportError:
            self.skipTest("optional host verifier unavailable")
        signer = Ed25519PrivateKey.generate()
        key = signer.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        packet = {"call_id": "test", "basis_sha256": "original", "prompts": {"P": "original"}}
        reply = dict(g2_status="PASS", g3_status="PASS", g2_coverage=["P"], g2="detail", g3="seam")
        signature = signer.sign(rr.review_message(packet, reply)).hex()
        sections = {"G2": '审核批次：{"status":"PASS","basis_sha256":"original","files":{"P":"x"}}\ndetail',
                    "G3": "seam\n\n" + rr.RECHECK}
        with patch.object(rr, "_host_review_key", return_value=key):
            def verify():
                return rr.verified_audit(json.dumps(packet), sections, "test",
                                         signature, "PASS", "PASS")
            self.assertTrue(verify())
            self.assertFalse(rr.verified_audit(json.dumps(packet), sections, "test", signature,
                                               "PASS", "PASS", "HOST_SESSION"))
            sections["G3"] = "edited" + sections["G3"]
            self.assertFalse(verify())
            sections["G3"] = sections["G3"][6:]
            packet["prompts"]["P"] = "replaced"
            self.assertFalse(verify())

    def test_run_prompt_audit_keeps_art_review_files_untouched(self):
        import review_receipt
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task/drama").mkdir(parents=True)
            (root / "prompts").mkdir()
            (root / "task/drama/drama-plan.json").write_text(
                json.dumps({"scenes": [{"jobs": [{"job_id": "J1", "shot_refs": ["S1"]}]}]}), encoding="utf-8")
            (root / "task/creative_context.json").write_text("{}", encoding="utf-8")
            (root / "task/episode-master.md").write_text("episode master", encoding="utf-8")
            (root / "prompts/job01.md").write_text("## H3 BODY\n[Shot 1] hold", encoding="utf-8")
            (root / "task/review-request.md").write_text("ART REVIEW INPUT", encoding="utf-8")
            (root / "task/art-review.md").write_text("ART REVIEW RESULT", encoding="utf-8")
            response = {"g2_status": "FIX", "g3_status": "PASS",
                        "g2_coverage": ["prompts/job01.md"],
                        "g2": "actual comparison", "g3": "actual seam check"}
            def reply(request, creator, timeout):
                return {"review_mode": "HOST_SUBAGENT", "reviewer_session": "reviewer-session",
                        "call_id": request["call_id"], **response}
            with patch("review_receipt.native_exchange", side_effect=reply):
                result = review_receipt.run_prompt_audit(root, "drama", native_creator="writer")
            self.assertEqual(result["status"], "REVIEW_REQUIRED")  # G1 stays creator-owned NOT_RUN
            request_path = root / "task/prompt-review-request.md"
            self.assertTrue(request_path.is_file())
            request = json.loads(request_path.read_bytes())
            self.assertNotIn("For dance", request["instruction"])
            self.assertNotIn("adopted_motion_sources", request)
            self.assertNotIn("drama_review", request)
            self.assertNotIn("design_sources", request)
            self.assertEqual(request["role"], "prompt_art_review/v2")
            self.assertEqual(request["review_mode"], "full")
            import check_deliverables as cd
            rc.verify_packet(request_path.read_bytes(), cd.audit_basis(root, "drama"), "drama", root)
            import subprocess
            cli = Path(__file__).resolve().parents[1] / "dance-quality-system/build_review_request.py"
            summary = json.loads(subprocess.check_output([sys.executable, "-X", "utf8", str(cli),
                                  "--project", str(root), "--route", "drama", "--prompt-audit", "--write", "--summary"]))
            self.assertEqual(summary["request_sha256"], hashlib.sha256(request_path.read_bytes()).hexdigest())
            self.assertEqual(summary["shots"], 1)
            self.assertNotIn("design_sources", summary)
            part = json.loads(subprocess.check_output([sys.executable, "-X", "utf8", str(cli),
                              "--project", str(root), "--route", "drama", "--prompt-audit", "--g2-batch", "1/1"]))
            self.assertEqual(part["parent_sha256"], summary["request_sha256"])
            self.assertEqual(part["prompts"], {"prompts/job01.md": "[Shot 1] hold"})
            self.assertIn("G2 结论：FIX", (root / "task/prompt-audit.md").read_text(encoding="utf-8"))
            self.assertEqual((root / "task/review-request.md").read_text(encoding="utf-8"), "ART REVIEW INPUT")
            self.assertEqual((root / "task/art-review.md").read_text(encoding="utf-8"), "ART REVIEW RESULT")

    def test_partial_stale_duplicate_and_empty_evidence(self):
        expected = {"prompts/job01.md": "a", "prompts/job02.md": "b"}
        self.assertFalse(rc.coverage_errors(batch(expected), expected, "current"))
        self.assertTrue(rc.coverage_errors(batch({"prompts/job01.md": "a"}), expected, "current"))
        self.assertTrue(rc.coverage_errors(batch({**expected, "prompts/job01.md": "old"}), expected))
        self.assertTrue(rc.coverage_errors(batch(expected, ""), expected))
        self.assertTrue(rc.coverage_errors(batch(expected, status="FIX"), expected))
        self.assertTrue(rc.coverage_errors(batch(expected, basis="old"), expected, "current"))
        self.assertTrue(rc.coverage_errors(batch(expected) + "\n" + batch(expected), expected))

    def test_g10_requires_current_config_and_declared_coverage(self):
        basis = {"basis_sha256": "current", "review_targets": {"galgame.json": "a", "task/galgame/story-master.json": "b"}}
        text = "审计依据 SHA256：current\n审计方式：SELF_REVIEW\nG10 结论：PASS\n## G10 — Semantic Review\n"
        self.assertFalse(rc.galgame_errors(text + batch(basis["review_targets"]), basis))
        self.assertTrue(rc.galgame_errors(text + batch({"galgame.json": "a"}), basis))
        self.assertTrue(rc.galgame_errors(text.replace("：current", "：old") + batch(basis["review_targets"]), basis))

    def test_actual_file_version_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "prompts").mkdir()
            p = root / "prompts/job01.md"
            p.write_text("one", encoding="utf-8")
            old = rc.targets(root, "drama")
            p.write_text("two", encoding="utf-8")
            self.assertTrue(rc.coverage_errors(batch(old), rc.targets(root, "drama")))

    def test_headings_without_evidence(self):
        self.assertTrue(rc.video_section_errors({"G1": "", "G2": "", "G3": ""}, Path("."), "drama"))

    def test_external_cli_transport_removed_from_normal_review(self):
        import inspect
        import subprocess
        import review_receipt
        source = inspect.getsource(review_receipt.run_prompt_audit)
        self.assertNotIn("drama_session", source)
        cli = Path(__file__).resolve().parents[1] / "scripts/h3av.py"
        proc = subprocess.run(
            [sys.executable, str(cli), "review", "audit", "--project", ".",
             "--native", "creator-session", "--reviewer-command", "external-cli"],
            cwd=cli.parent.parent, capture_output=True, text=True, timeout=60)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("unrecognized arguments", proc.stderr + proc.stdout)
        help_text = subprocess.check_output(
            [sys.executable, str(cli), "review", "audit", "--help"],
            cwd=cli.parent.parent, text=True, timeout=60)
        self.assertNotIn("--reviewer-command", help_text)


if __name__ == "__main__":
    unittest.main()
