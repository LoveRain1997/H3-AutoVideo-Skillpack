import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import audio_production as ap
import music_review as mr


class MusicReviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="music-review-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = {
            "genre": "synth pop",
            "creative_goal": "明亮但克制的夜晚流行曲",
            "bpm": 104,
            "creative_priorities": ["旋律清晰"],
            "review_focus": ["副歌不要过载"],
        }
        (self.root / "music-plan.json").write_text(
            json.dumps(self.plan, ensure_ascii=False), encoding="utf-8"
        )

    # -- fixtures ---------------------------------------------------------
    def request(self, *, bpm=104, priority="preferred", extra=None, include_plan=True):
        control = {
            "tempo": {"target_bpm": bpm, "priority": priority},
        }
        if extra:
            control.update(extra)
        request = {
            "prompt": "bright synth pop, clear female vocal, 104 bpm",
            "seconds": 200.0,
            "seed": 7,
            "lyrics": "[Verse]\nline\n[Chorus]\nshine",
            "music_control": control,
        }
        if include_plan:
            fields = {"bpm": bpm, "caption": request["prompt"], "duration": 200.0}
            plan_text = "# ACE plan fields submitted by H3 music adapter (test).\n"
            plan_text += "".join(f"{k}: {fields[k]}\n" for k in ("bpm", "caption", "duration"))
            request["ace_plan"] = {
                "schema": "ace-plan-fields/v1",
                "fields": fields,
                "priorities": {"bpm": priority},
                "unspecified": ["keyscale", "timesignature", "language"],
                "plan_sha256": mr._sha_text(plan_text),
                "ace_version": "0.3.2",
                "conflicts": None,
            }
            request["ace_controls"] = {
                "flags": {},
                "limitations": [],
                "warnings": ["required 字段已按计划字段提交，但是否被生成音频遵循尚未验证（UNVERIFIED）"]
                if priority == "required" else [],
            }
            return request, plan_text
        return request, None

    def add_candidate(self, key, *, bpm=104, priority="preferred", extra=None,
                      duration=200.0, model_plan=None, request=None, plan_text=None,
                      receipt_extra=None, include_request=True):
        folder = self.root / "audio" / "candidates" / key
        folder.mkdir(parents=True, exist_ok=True)
        audio = folder / "original.flac"
        audio.write_bytes(f"audio-{key}".encode())
        sha = ap.assets._sha256_file(audio)
        if request is None:
            request, generated_plan = self.request(bpm=bpm, priority=priority, extra=extra)
            if plan_text is None:
                plan_text = generated_plan
        receipt = {
            "backend": "ace",
            "inputs": {},
            "key": key,
            "install_fingerprint": "fixture-fingerprint",
            "output": str(audio),
            "status": "UNREVIEWED",
            "sha256": sha,
            "audio": {"codec_type": "audio", "duration": str(duration)},
        }
        if include_request:
            (folder / "music-request.json").write_text(
                json.dumps(request, ensure_ascii=False), encoding="utf-8"
            )
        if plan_text is not None:
            (folder / "ace-plan.txt").write_text(plan_text, encoding="utf-8")
            receipt["ace_plan_sha256"] = mr._sha_text(plan_text)
        if model_plan is not None:
            (folder / "model-plan.json").write_text(
                json.dumps(model_plan, ensure_ascii=False), encoding="utf-8"
            )
        if receipt_extra:
            receipt.update(receipt_extra)
        (folder / "result.json").write_text(
            json.dumps(receipt, ensure_ascii=False), encoding="utf-8"
        )
        return folder, audio, sha

    def analyze(self, key, *, bpm=102.0, duration=199.3, lufs=-16.0, peak=-1.0,
                candidates=None):
        facts = {
            "source": "original.flac", "duration": duration, "sample_rate": 22050,
            "bpm": bpm, "beat_sec": 60.0 / bpm, "bar_sec": 240.0 / bpm,
            "phrase_sec": 480.0 / bpm, "first_downbeat_sec": 0.1,
            "bpm_candidates": candidates or [[1.0, bpm]],
            "tested_half_double": [bpm / 2, bpm, bpm * 2],
            "low_energy_sec": [],
        }
        loud = {
            "status": "MEASURED", "integrated_lufs": lufs, "true_peak_dbfs": peak,
            "raw": {"integrated": str(lufs), "true_peak": str(peak)}, "error": None,
        }
        with patch.object(mr, "run_bpm_analyzer", return_value=facts), \
                patch.object(mr, "measure_loudness", return_value=loud):
            return mr.analyze_candidate(self.root, key)

    def receipt(self, key):
        return json.loads(
            (self.root / "audio" / "candidates" / key / "result.json").read_text(encoding="utf-8")
        )

    # -- D01 --------------------------------------------------------------
    def test_d01_legacy_receipt_compatible(self):
        key = "legacyCand"
        folder, audio, sha = self.add_candidate(key, include_request=False, plan_text=None)
        legacy = {
            "backend": "ace", "inputs": {}, "key": key,
            "install_fingerprint": "old", "output": str(audio),
            "status": "UNREVIEWED", "sha256": sha,
            "audio": {"codec_type": "audio", "duration": "180.0"},
        }
        (folder / "result.json").write_text(json.dumps(legacy), encoding="utf-8")
        snap = mr.review_candidate(self.root, key)
        self.assertEqual(snap["schema"], "music-review/v1")
        self.assertEqual(snap["decision"]["status"], "UNDECIDED")
        self.assertEqual(snap["listening"]["status"], "UNVERIFIED")
        self.assertFalse(snap["layers"]["submitted"]["available"])
        self.assertEqual(snap["technical_analysis"]["status"], "MISSING")
        stored = self.receipt(key)
        for field in ("backend", "inputs", "key", "install_fingerprint", "output", "status", "sha256", "audio"):
            self.assertEqual(stored[field], legacy[field])
        self.assertEqual(stored["review"]["schema"], mr.REVIEW_SCHEMA)
        self.assertEqual(stored["status"], "UNREVIEWED")
        # Old receipt still accepts feedback without music-request.json.
        added = mr.add_feedback(self.root, key, 0, 18, "前奏符合预期", reviewer="user",
                                capability="audio_capable")
        self.assertEqual(added["listening"]["status"], "PROVIDED")
        self.assertEqual(self.receipt(key)["status"], "UNREVIEWED")

    # -- D02 / D03 --------------------------------------------------------
    def test_d02_d03_reuses_existing_analysis_and_binds_audio_hash(self):
        key = "analyzeCand"
        folder, audio, sha = self.add_candidate(key)
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if cmd[0] == "ffmpeg":
                report = (b"Integrated loudness:\n    I: -15.6 LUFS\n"
                          b"True peak:\n    Peak: -0.8 dBFS\n")
                return subprocess.CompletedProcess(cmd, 0, b"", report)
            dest = Path(cmd[cmd.index("--out") + 1])
            facts = {
                "duration": 199.3, "sample_rate": 22050, "bpm": 102.0,
                "beat_sec": 0.588, "bar_sec": 2.353, "phrase_sec": 4.706,
                "first_downbeat_sec": 0.05, "bpm_candidates": [[1.0, 102.0]],
                "tested_half_double": [51.0, 102.0, 204.0], "low_energy_sec": [],
            }
            dest.write_text(json.dumps(facts), encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        with patch.object(subprocess, "run", side_effect=fake_run):
            result = mr.analyze_candidate(self.root, key)
        script_arg = next(str(x) for x in calls[0] if "analyze_audio.py" in str(x))
        self.assertIn("audio-lyric-splitter", script_arg)
        self.assertIn("ebur128=peak=true", calls[1])
        self.assertEqual(result["audio_sha256"], sha)
        self.assertEqual(result["summary"]["measured_bpm"], 102.0)
        self.assertEqual(result["summary"]["lufs_integrated"], -15.6)
        self.assertEqual(result["summary"]["true_peak_dbfs"], -0.8)
        self.assertEqual(result["summary"]["bpm_verification"], "ESTIMATED")
        analysis_file = folder / "analysis.json"
        self.assertTrue(analysis_file.is_file())
        self.assertEqual(result["analysis_sha256"], ap.assets._sha256_file(analysis_file))
        stored = self.receipt(key)
        ta = stored["review"]["technical_analysis"]
        self.assertEqual(ta["audio_sha256"], sha)
        self.assertEqual(ta["sha256"], ap.assets._sha256_file(analysis_file))
        self.assertEqual(ta["summary"]["measured_bpm"], 102.0)
        snap = mr.review_candidate(self.root, key, persist=False)
        self.assertEqual(snap["technical_analysis"]["status"], "CURRENT")

        # Audio changes after analysis -> old analysis is stale, never inherited.
        audio.write_bytes(b"changed-after-analysis")
        new_sha = ap.assets._sha256_file(audio)
        self.assertNotEqual(new_sha, sha)
        with self.assertRaisesRegex(ValueError, "SHA256 不一致"):
            mr.analyze_candidate(self.root, key)
        stale = mr.review_candidate(self.root, key, persist=False)
        self.assertEqual(stale["technical_analysis"]["status"], "STALE")
        self.assertEqual(stale["technical_analysis"]["stale_reason"], "AUDIO_CHANGED")
        self.assertFalse(stale["audio"]["matches_receipt"])
        self.assertEqual(stale["layers"]["generation_facts"]["technical_analysis"]["status"], "STALE")

    def test_d02_analysis_python_override_and_dependency_hint(self):
        key = "depCand"
        self.add_candidate(key)
        with patch.dict("os.environ", {"H3AV_ANALYSIS_PYTHON": sys.executable}):
            with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"", b"")) as run:
                # No --out file written -> explicit error, but command used the override.
                with self.assertRaisesRegex(ValueError, "未写出结果 JSON"):
                    mr.run_bpm_analyzer(ROOT / "USAGE.md")
                self.assertEqual(run.call_args.args[0][0], sys.executable)
        with patch.dict("os.environ", {"H3AV_ANALYSIS_PYTHON": "definitely-missing-python"}):
            with self.assertRaisesRegex(ValueError, "H3AV_ANALYSIS_PYTHON"):
                mr.run_bpm_analyzer(ROOT / "USAGE.md")
        missing = subprocess.CalledProcessError(
            1, ["python"], stderr=b"ModuleNotFoundError: No module named 'numpy'"
        )
        with patch.object(subprocess, "run", side_effect=missing):
            with self.assertRaisesRegex(ValueError, "H3AV_ANALYSIS_PYTHON"):
                mr.run_bpm_analyzer(ROOT / "USAGE.md")

    def test_d03_analysis_file_tamper_detected(self):
        key = "tamperCand"
        folder, _, _ = self.add_candidate(key)
        self.analyze(key, bpm=102.0)
        path = folder / "analysis.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["facts"]["bpm"] = 140.0
        path.write_text(json.dumps(doc), encoding="utf-8")
        snap = mr.review_candidate(self.root, key, persist=False)
        self.assertEqual(snap["technical_analysis"]["status"], "STALE")
        self.assertEqual(snap["technical_analysis"]["stale_reason"], "ANALYSIS_FILE_CHANGED")

    # -- D04 --------------------------------------------------------------
    def test_d04_four_layers_separated_with_model_plan_and_project_tolerance(self):
        self.plan["acceptance_criteria"] = {"tempo": {"max_abs_percent": 2.5}}
        (self.root / "music-plan.json").write_text(json.dumps(self.plan), encoding="utf-8")
        key = "fourLayers"
        self.add_candidate(key, bpm=104, priority="required",
                           model_plan={"schema": "ace-model-plan/v1", "fields": {"bpm": 103}})
        self.analyze(key, bpm=102.0, duration=199.3)
        snap = mr.review_candidate(self.root, key)
        layers = snap["layers"]
        self.assertEqual(layers["director_target"]["targets"]["tempo_bpm"]["value"], 104)
        self.assertEqual(layers["director_target"]["targets"]["tempo_bpm"]["priority"], "required")
        self.assertEqual(layers["submitted"]["plan_fields"]["bpm"], 104)
        self.assertEqual(layers["submitted"]["ace_plan_file"]["file"], "ace-plan.txt")
        self.assertTrue(layers["submitted"]["ace_plan_file"]["matches_receipt"])
        self.assertTrue(layers["model_plan"]["captured"])
        self.assertEqual(layers["model_plan"]["fields"]["bpm"], 103)
        self.assertEqual(layers["generation_facts"]["technical_analysis"]["summary"]["measured_bpm"], 102.0)
        tempo = snap["reconciliation"]["tempo_bpm"]
        self.assertEqual(tempo["target_bpm"], 104)
        self.assertEqual(tempo["submitted_bpm"], 104)
        self.assertEqual(tempo["model_plan_bpm"], 103)
        self.assertEqual(tempo["measured_bpm"], 102.0)
        self.assertEqual(tempo["deviation_from_target_percent"], -1.923)
        self.assertEqual(tempo["chain"]["target_to_submitted"], 0)
        self.assertEqual(tempo["chain"]["submitted_to_model_plan"], -1)
        self.assertEqual(tempo["chain"]["model_plan_to_measured"], -1)
        self.assertEqual(tempo["chain"]["target_to_measured"], -2)
        self.assertEqual(tempo["tolerance_evaluation"], "WITHIN")
        self.assertEqual(tempo["status"], "WITHIN_PROJECT_TOLERANCE")
        self.assertTrue(tempo["required_satisfied"])
        self.assertEqual(snap["reconciliation"]["required_summary"]["verdict"], "ALL_REQUIRED_VERIFIED")
        self.assertIn("acceptance_criteria.tempo.max_abs_percent", tempo["tolerance_source"])

    def test_d04_without_model_plan_does_not_pass_submitted_plan_as_model_plan(self):
        key = "noModelPlan"
        self.add_candidate(key, bpm=104)
        self.analyze(key, bpm=102.0)
        snap = mr.review_candidate(self.root, key, persist=False)
        mp = snap["layers"]["model_plan"]
        self.assertFalse(mp["captured"])
        self.assertIsNone(mp["fields"])
        self.assertIn("不能冒充模型内部计划", mp["note"])
        tempo = snap["reconciliation"]["tempo_bpm"]
        self.assertEqual(tempo["submitted_bpm"], 104)
        self.assertIsNone(tempo["model_plan_bpm"])
        self.assertIsNone(tempo["chain"]["model_plan_to_measured"])
        self.assertEqual(tempo["status"], "OBSERVED_NO_PROJECT_TOLERANCE")
        self.assertIsNone(tempo["required_satisfied"])

    # -- D05 / D10 --------------------------------------------------------
    def test_d05_listening_feedback_timeline_ranges(self):
        key = "feedbackCand"
        self.add_candidate(key, duration=200.0)
        first = mr.add_feedback(self.root, key, 0, 18, "前奏符合预期",
                                reviewer="user", capability="audio_capable")
        self.assertEqual(first["listening"]["status"], "PROVIDED")
        self.assertEqual(first["entry"]["start_seconds"], 0.0)
        self.assertEqual(first["entry"]["end_seconds"], 18.0)
        self.assertTrue(first["entry"]["audition_verified"])
        mr.add_feedback(self.root, key, 42, 63, "副歌旋律满意，但演唱力度不足",
                        reviewer="user", capability="audio_capable")
        mr.add_feedback(self.root, key, 96, 112, "桥段没有实现预期留白",
                        reviewer="user", capability="audio_capable")
        last = mr.add_feedback(self.root, key, 165, None, "尾声过于高能，希望逐渐收束",
                               reviewer="user", capability="audio_capable")
        self.assertTrue(last["entry"]["open_ended"])
        self.assertIsNone(last["entry"]["end_seconds"])
        snap = mr.review_candidate(self.root, key, persist=False)
        self.assertEqual(snap["listening"]["status"], "PROVIDED")
        self.assertEqual(snap["listening"]["verified_count"], 4)
        self.assertEqual([e["start_seconds"] for e in snap["listening"]["entries"]],
                         [0.0, 42.0, 96.0, 165.0])
        with self.assertRaisesRegex(ValueError, "end 秒必须大于"):
            mr.add_feedback(self.root, key, 10, 10, "x", capability="audio_capable")
        with self.assertRaisesRegex(ValueError, "超出候选时长"):
            mr.add_feedback(self.root, key, 190, 220, "x", capability="audio_capable")
        with self.assertRaisesRegex(ValueError, "不能为空"):
            mr.add_feedback(self.root, key, 0, 10, "   ", capability="audio_capable")
        with self.assertRaisesRegex(ValueError, "capability"):
            mr.add_feedback(self.root, key, 0, 10, "x", capability="telepathy")

    def test_d10_non_listening_capability_stays_unverified(self):
        key = "textOnlyCand"
        self.add_candidate(key)
        result = mr.add_feedback(self.root, key, 0, 18, "文本推断：前奏可能符合",
                                 reviewer="text-ai", capability="text_only")
        self.assertFalse(result["entry"]["audition_verified"])
        self.assertIn("不构成已试听证据", result["entry"]["note"])
        self.assertEqual(result["listening"]["status"], "UNVERIFIED")
        mr.add_feedback(self.root, key, 42, 63, "元数据推断", capability="metadata_only")
        snap = mr.review_candidate(self.root, key, persist=False)
        self.assertEqual(snap["listening"]["status"], "UNVERIFIED")
        self.assertEqual(snap["listening"]["verified_count"], 0)
        self.assertEqual(snap["listening"]["unverified_count"], 2)
        self.assertIn("UNVERIFIED", snap["listening"]["note"])
        # A real audio-capable entry later makes the listening status PROVIDED.
        later = mr.add_feedback(self.root, key, 0, 18, "实际听感符合预期",
                                reviewer="user", capability="audio_capable")
        self.assertEqual(later["listening"]["status"], "PROVIDED")
        # Audio change makes old feedback stale.
        (self.root / "audio" / "candidates" / key / "original.flac").write_bytes(b"changed")
        stale = mr.review_candidate(self.root, key, persist=False)
        self.assertEqual(stale["listening"]["status"], "UNVERIFIED")
        self.assertEqual(stale["listening"]["stale_count"], 3)
        self.assertEqual(stale["listening"]["entries"], [])

    # -- D06 --------------------------------------------------------------
    def test_d06_compare_multiple_candidates_facts_only(self):
        specs = [("candA", 102.0, 199.3, -16.0), ("candB", 104.0, 200.1, -14.0),
                 ("candC", 106.0, 198.6, -15.0)]
        for key, bpm, duration, lufs in specs:
            self.add_candidate(key, bpm=int(bpm), duration=duration)
            self.analyze(key, bpm=bpm, duration=duration, lufs=lufs)
        result = mr.compare_candidates(self.root, ["candA", "candB", "candC"])
        self.assertEqual(result["schema"], "music-compare/v1")
        self.assertEqual(result["order"], ["candA", "candB", "candC"])
        metrics = {row["metric"]: row for row in result["metrics"]}
        self.assertEqual(metrics["measured_bpm"]["values"],
                         {"candA": 102.0, "candB": 104.0, "candC": 106.0})
        self.assertEqual(metrics["measured_bpm"]["spread"], 4.0)
        self.assertEqual(metrics["duration_seconds"]["spread"], 1.5)
        self.assertEqual(metrics["lufs_integrated"]["spread"], 2.0)
        self.assertEqual(metrics["decision_status"]["values"]["candA"], "UNDECIDED")
        self.assertEqual(metrics["listening_status"]["values"]["candB"], "UNVERIFIED")
        for key in result["order"]:
            cand = result["candidates"][key]
            self.assertEqual(cand["decision_status"], "UNDECIDED")
            self.assertEqual(cand["listening_status"], "UNVERIFIED")
            self.assertIn("待试听", cand["artistic_review"]["melody"])
            self.assertIn("待试听", cand["artistic_review"]["vocal_performance"])
            self.assertIn("待试听", cand["artistic_review"]["arrangement"])
            self.assertEqual(cand["artistic_review"]["status"], "UNVERIFIED")
            self.assertNotIn("score", cand["artistic_review"])
        self.assertNotIn("artistic_score", json.dumps(result, ensure_ascii=False))
        with self.assertRaisesRegex(ValueError, "至少需要两个候选"):
            mr.compare_candidates(self.root, ["candA"])
        with self.assertRaisesRegex(ValueError, "重复"):
            mr.compare_candidates(self.root, ["candA", "candA"])

    # -- D07 --------------------------------------------------------------
    def test_d07_decision_record_and_retake_boundary(self):
        key = "decideCand"
        self.add_candidate(key, duration=200.0)
        mr.add_feedback(self.root, key, 0, 18, "前奏符合", reviewer="user", capability="audio_capable")
        mr.add_feedback(self.root, key, 42, 63, "副歌力度不足", reviewer="user",
                        capability="audio_capable")
        mr.add_feedback(self.root, key, 96, 112, "桥段缺留白", reviewer="user",
                        capability="audio_capable")
        adopt = mr.record_decision(self.root, key, "adopt", "整体符合创作目标", reviewer="director")
        self.assertEqual(adopt["status"], "ADOPTED")
        self.assertEqual(adopt["decision"]["evidence_at_decision"]["listening_status"], "PROVIDED")
        snap = mr.review_candidate(self.root, key, persist=False)
        self.assertEqual(snap["decision"]["status"], "ADOPTED")
        self.assertTrue(snap["decision"]["valid"])
        self.assertEqual(self.receipt(key)["status"], "ADOPTED")
        keep = mr.record_decision(self.root, key, "keep", "保留作为备选")
        self.assertEqual(keep["status"], "KEPT")
        retake = mr.record_decision(
            self.root, key, "retake", "从切点重做副歌后的演唱与桥段", at_seconds=60
        )
        self.assertEqual(retake["status"], "RETAKE_REQUESTED")
        info = retake["decision"]["retake"]
        self.assertEqual(info["at_seconds"], 60.0)
        self.assertIn("保留前缀", info["boundary_semantics"])
        self.assertIn("不能把时间轴反馈直接转换为任意区间局部编辑", info["not_supported"])
        relations = {row["start_seconds"]: row["relation"] for row in info["feedback_relations"]}
        self.assertEqual(relations[0.0], "fully_in_kept_prefix")
        self.assertEqual(relations[42.0], "spans_cut_boundary")
        self.assertEqual(relations[96.0], "inside_regenerated_suffix")
        self.assertEqual(self.receipt(key)["status"], "RETAKE_REQUESTED")
        self.assertEqual(len(self.receipt(key)["review"]["decisions"]), 3)
        with self.assertRaisesRegex(ValueError, "reason"):
            mr.record_decision(self.root, key, "reject", " ")
        with self.assertRaisesRegex(ValueError, "--at"):
            mr.record_decision(self.root, key, "adopt", "x", at_seconds=30)
        with self.assertRaisesRegex(ValueError, "decision"):
            mr.record_decision(self.root, key, "maybe", "x")

    def test_d07_decision_not_blocked_by_unverified_listening(self):
        key = "noGate"
        self.add_candidate(key)
        result = mr.record_decision(self.root, key, "reject", "方向不符合当前需求")
        self.assertEqual(result["status"], "REJECTED")
        self.assertEqual(result["evidence_at_decision"]["listening_status"], "UNVERIFIED")
        self.assertEqual(result["evidence_at_decision"]["technical_analysis"], "MISSING")

    def test_d07_stale_decision_after_audio_change(self):
        key = "staleDecision"
        folder, audio, _ = self.add_candidate(key)
        mr.record_decision(self.root, key, "adopt", "ok")
        audio.write_bytes(b"new-audio-bytes")
        snap = mr.review_candidate(self.root, key, persist=False)
        self.assertEqual(snap["decision"]["status"], "ADOPTED")
        self.assertFalse(snap["decision"]["valid"])
        self.assertTrue(snap["decision"]["stale"])
        self.assertEqual(snap["decision"]["stale_reason"], "AUDIO_CHANGED")

    # -- D08 --------------------------------------------------------------
    def test_d08_retake_parent_child_provenance(self):
        parent_key = "parentCand"
        _, parent_audio, parent_sha = self.add_candidate(parent_key, bpm=104)
        child_key = "childCand"
        child_request = {
            "mode": "retake", "song": "5e23201bb4d641c59c3e10f3ff711ec9",
            "at_seconds": 30.0, "seed": 9,
        }
        folder, _, _ = self.add_candidate(
            child_key, request=child_request, plan_text=None,
            receipt_extra={
                "output": str(self.root / "audio" / "candidates" / child_key / "original.flac"),
                "retake": {
                    "keeps": "ACE 曲库歌曲 --at 秒之前的前缀",
                    "regenerates": "--at 之后的部分（可用新 seed）",
                    "not_supported": "任意局部区间替换或中段编辑",
                    "verification": "UNVERIFIED",
                    "request": child_request,
                    "parent": {"key": parent_key, "sha256": parent_sha},
                },
            },
        )
        # Fix output path to the child's own audio after helper generated it.
        receipt = self.receipt(child_key)
        receipt["output"] = str(folder / "original.flac")
        (folder / "result.json").write_text(json.dumps(receipt), encoding="utf-8")
        child = mr.review_candidate(self.root, child_key, persist=False)
        prov = child["provenance"]
        self.assertEqual(prov["origin"], "retake")
        self.assertEqual(prov["mode"], "retake")
        self.assertEqual(prov["parent_candidate"]["key"], parent_key)
        self.assertEqual(prov["parent_candidate"]["sha256"], parent_sha)
        self.assertIn("保留前缀", prov["note"])
        self.assertIn("不是任意区间", prov["note"])
        self.assertIn("任意局部", prov["retake"]["not_supported"])
        self.assertFalse(child["layers"]["submitted"]["plan_fields"])
        self.assertIn("retake", child["layers"]["submitted"]["mode"])
        self.assertEqual(ap.assets._sha256_file(parent_audio), parent_sha)
        # Child decision with retake boundary keeps semantics explicit.
        decision = mr.record_decision(self.root, child_key, "retake", "只重做 30 秒后的后段",
                                      at_seconds=30)
        self.assertIn("不能把时间轴反馈直接转换为任意区间局部编辑",
                      decision["decision"]["retake"]["not_supported"])

    # -- D09 --------------------------------------------------------------
    def test_d09_required_control_unverified_not_marked_passed(self):
        key = "requiredNoTolerance"
        self.add_candidate(
            key, bpm=104, priority="required",
            extra={"tonality": {"target": "C major", "priority": "required"}},
        )
        self.analyze(key, bpm=102.0)
        snap = mr.review_candidate(self.root, key, persist=False)
        tempo = snap["reconciliation"]["tempo_bpm"]
        self.assertEqual(tempo["status"], "OBSERVED_NO_PROJECT_TOLERANCE")
        self.assertEqual(tempo["tolerance_evaluation"], "NOT_SPECIFIED")
        self.assertIsNone(tempo["required_satisfied"])
        self.assertIn("UNVERIFIED", tempo["note"])
        summary = snap["reconciliation"]["required_summary"]
        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["satisfied"], 0)
        self.assertEqual(summary["unverified"], 2)
        self.assertEqual(summary["verdict"], "UNVERIFIED_REQUIRED_CONTROLS")
        rows = {row["control"]: row for row in snap["reconciliation"]["required_controls"]}
        self.assertIsNone(rows["tempo"]["required_satisfied"])
        self.assertEqual(rows["tempo"]["verification"], "UNVERIFIED")
        self.assertIsNone(rows["tonality"]["required_satisfied"])
        self.assertEqual(rows["tonality"]["verification"], "UNVERIFIED")
        self.assertNotIn("PASS", json.dumps(summary))

    def test_d09_required_with_explicit_project_tolerance(self):
        self.plan["acceptance_criteria"] = {"tempo": {"max_abs_percent": 1.0}}
        (self.root / "music-plan.json").write_text(json.dumps(self.plan), encoding="utf-8")
        key = "requiredOutside"
        self.add_candidate(key, bpm=104, priority="required")
        self.analyze(key, bpm=102.0)
        snap = mr.review_candidate(self.root, key, persist=False)
        tempo = snap["reconciliation"]["tempo_bpm"]
        self.assertEqual(tempo["tolerance_evaluation"], "OUTSIDE")
        self.assertEqual(tempo["status"], "OUTSIDE_PROJECT_TOLERANCE")
        self.assertFalse(tempo["required_satisfied"])
        summary = snap["reconciliation"]["required_summary"]
        self.assertEqual(summary["deviated"], 1)
        self.assertEqual(summary["satisfied"], 0)
        self.assertEqual(summary["verdict"], "HAS_DEVIATION")
        # Invalid tolerance config is reported, not silently adopted or replaced by a global threshold.
        self.plan["acceptance_criteria"] = {"tempo": {"max_abs_percent": -1}}
        (self.root / "music-plan.json").write_text(json.dumps(self.plan), encoding="utf-8")
        snap2 = mr.review_candidate(self.root, key, persist=False)
        self.assertIsNone(snap2["tolerance"]["max_abs_percent"])
        self.assertIn("正数", snap2["tolerance"]["error"])
        self.assertIsNone(snap2["reconciliation"]["tempo_bpm"]["required_satisfied"])

    # -- D11 --------------------------------------------------------------
    def test_d11_intent_change_prompts_recheck_until_ack(self):
        key = "intentCand"
        self.add_candidate(key)
        first = mr.review_candidate(self.root, key)
        self.assertFalse(first["intent_recheck"]["recheck_required"])
        self.assertEqual(first["intent_recheck"]["reason"], "OK")
        baseline_sha = self.receipt(key)["review"]["intent_baseline"]["intent_sha256"]
        self.assertTrue(baseline_sha)

        self.plan["genre"] = "dark cinematic ballad"
        self.plan["creative_goal"] = "改成克制的悲剧主题"
        (self.root / "music-plan.json").write_text(json.dumps(self.plan), encoding="utf-8")
        changed = mr.review_candidate(self.root, key)
        recheck = changed["intent_recheck"]
        self.assertTrue(recheck["recheck_required"])
        self.assertTrue(recheck["intent_changed"])
        self.assertEqual(recheck["reason"], "INTENT_CHANGED")
        self.assertIn("不强制重新生成", recheck["message"])
        self.assertNotEqual(recheck["current_intent_sha256"], baseline_sha)
        self.assertEqual(self.receipt(key)["review"]["intent_baseline"]["intent_sha256"], baseline_sha)
        # Still flagged on next review without acknowledgement.
        again = mr.review_candidate(self.root, key)
        self.assertTrue(again["intent_recheck"]["recheck_required"])
        acked = mr.review_candidate(self.root, key, ack_intent=True)
        self.assertFalse(acked["intent_recheck"]["recheck_required"])
        self.assertEqual(acked["intent_recheck"]["reason"], "OK")
        self.assertEqual(
            self.receipt(key)["review"]["intent_baseline"]["intent_sha256"],
            changed["intent_recheck"]["current_intent_sha256"],
        )

    def test_d11_invalid_master_surfaces_error_instead_of_silent_fallback(self):
        key = "invalidMaster"
        self.add_candidate(key)
        mr.review_candidate(self.root, key)
        (self.root / "music-plan.json").write_text(
            json.dumps({"director_intent": {}}), encoding="utf-8"
        )
        snap = mr.review_candidate(self.root, key, persist=False)
        layer1 = snap["layers"]["director_target"]
        self.assertFalse(layer1["available"])
        self.assertEqual(layer1["error"]["code"], "E_DIRECTOR_INTENT_INVALID")
        self.assertTrue(snap["intent_recheck"]["recheck_required"])
        self.assertEqual(snap["intent_recheck"]["reason"], "INTENT_UNREADABLE")
        with self.assertRaisesRegex(ValueError, "无法解析"):
            mr.review_candidate(self.root, key, ack_intent=True)

    # -- D12 / D13 / D14 --------------------------------------------------
    def test_d12_d13_no_aesthetic_score_or_extra_quality_gate(self):
        key = "structuralCand"
        self.add_candidate(key, bpm=104, priority="required")
        self.analyze(key, bpm=102.0)
        snap = mr.review_candidate(self.root, key)
        # No numeric artistic score/rating fields are produced anywhere.
        def walk(node, path=""):
            if isinstance(node, dict):
                for k, v in node.items():
                    low = str(k).lower()
                    if any(word in low for word in ("artistic_score", "aesthetic_score", "overall_score",
                                                    "rating", "rank_score")):
                        self.fail(f"unexpected aesthetic scoring field {path}.{k}")
                    walk(v, f"{path}.{k}")
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{path}[{i}]")
        walk(snap)
        self.assertIn("脚本不计算艺术评分", snap["reconciliation"]["note"])
        key_b = "structuralCandB"
        self.add_candidate(key_b, bpm=106)
        self.analyze(key_b, bpm=106.0)
        compare = mr.compare_candidates(self.root, [key, key_b])
        for cand in compare["candidates"].values():
            self.assertIn("待试听", cand["artistic_review"]["melody"])
        # No new gate: decision persists regardless of review/analysis status.
        before = set(p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file())
        mr.record_decision(self.root, key, "adopt", "导演确认采用")
        after = set(p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file())
        self.assertEqual(after - before, set())
        self.assertEqual(self.receipt(key)["status"], "ADOPTED")
        # No BPM threshold in code or output when project tolerance absent.
        self.assertIsNone(snap["tolerance"]["max_abs_percent"])
        source = Path(mr.__file__).read_text(encoding="utf-8")
        self.assertNotIn("BPM_TOLERANCE", source)
        self.assertNotIn("MAX_BPM_DEVIATION", source)

    def test_d14_offline_review_commands_do_not_start_model_or_service(self):
        key_a, key_b = "offlineA", "offlineB"
        self.add_candidate(key_a)
        self.add_candidate(key_b, bpm=106, duration=198.0)
        self.analyze(key_a, bpm=102.0, duration=199.3)
        self.analyze(key_b, bpm=106.0, duration=198.0)
        # Review/feedback/decision/compare must not spawn subprocesses or services.
        def forbidden(*args, **kwargs):
            raise AssertionError("offline review command spawned a process")
        with patch.object(subprocess, "run", side_effect=forbidden), \
                patch.object(subprocess, "check_output", side_effect=forbidden):
            snap = mr.review_candidate(self.root, key_a)
            self.assertEqual(snap["technical_analysis"]["status"], "CURRENT")
            mr.add_feedback(self.root, key_a, 0, 18, "前奏符合预期",
                            reviewer="user", capability="audio_capable")
            mr.record_decision(self.root, key_a, "keep", "保留备选")
            result = mr.compare_candidates(self.root, [key_a, key_b])
            self.assertEqual(result["order"], [key_a, key_b])
            # CLI dispatch works without touching model/service.
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = ap.main([
                    "music-review", "--project", str(self.root), "--candidate", key_a,
                ])
            self.assertEqual(code, 0)
            payload = json.loads(buffer.getvalue())
            self.assertEqual(payload["schema"], "music-review/v1")
            self.assertEqual(payload["technical_analysis"]["status"], "CURRENT")
        self.assertFalse((self.root / "logs").exists())
        self.assertEqual(list(self.root.rglob("*.lock")), [])

    def test_e_model_plan_receipt_binding_and_score_provenance(self):
        key = "boundModelPlan"
        folder, audio, sha = self.add_candidate(
            key,
            bpm=104,
            priority="required",
            model_plan={"schema": "ace-model-plan/v1", "fields": {"bpm": 103}},
        )
        self.analyze(key, bpm=102.0, duration=199.3)
        unregistered = mr.review_candidate(self.root, key, persist=False)
        self.assertFalse(unregistered["layers"]["model_plan"]["receipt_registered"])
        self.assertIn("未在回执登记", unregistered["layers"]["model_plan"]["note"])
        receipt = self.receipt(key)
        receipt["model_plan"] = {
            "file": "model-plan.json",
            "sha256": ap.assets._sha256_file(folder / "model-plan.json"),
        }
        (folder / "result.json").write_text(
            json.dumps(receipt, ensure_ascii=False), encoding="utf-8"
        )
        registered = mr.review_candidate(self.root, key, persist=False)
        self.assertTrue(registered["layers"]["model_plan"]["receipt_registered"])
        self.assertIn("已登记", registered["layers"]["model_plan"]["note"])

        score_key = "scoreOutputProvenance"
        score_bytes = b"X:1\nT:Input\nK:C\nC2 C2 |\n"
        score_sha = mr._sha_text(score_bytes.decode("utf-8"))
        request, plan_text = self.request()
        request["ace_controls"]["score"] = {
            "source": "score.abc", "sha256": score_sha,
        }
        score_folder, _, _ = self.add_candidate(
            score_key, request=request, plan_text=plan_text,
            receipt_extra={"score_output": {
                "file": "score-output.abc", "format": "abc", "sha256": score_sha,
            }},
        )
        (score_folder / "score-output.abc").write_bytes(score_bytes)
        self.analyze(score_key, bpm=102.0, duration=199.3)
        same = mr.review_candidate(self.root, score_key, persist=False)
        output = same["layers"]["model_plan"]["score_output"]
        self.assertTrue(output["matches_input_score"])
        self.assertEqual(output["provenance"], "identical_to_input_score")
        self.assertEqual(output["input_score_sha256"], score_sha)
        other = b"X:1\nT:Other\nK:G\nG2 G2 |\n"
        (score_folder / "score-output.abc").write_bytes(other)
        receipt = self.receipt(score_key)
        receipt["score_output"]["sha256"] = ap.assets._sha256_file(score_folder / "score-output.abc")
        (score_folder / "result.json").write_text(
            json.dumps(receipt, ensure_ascii=False), encoding="utf-8"
        )
        differs = mr.review_candidate(self.root, score_key, persist=False)
        output = differs["layers"]["model_plan"]["score_output"]
        self.assertFalse(output["matches_input_score"])
        self.assertEqual(output["provenance"], "differs_from_input_score")


if __name__ == "__main__":
    unittest.main()