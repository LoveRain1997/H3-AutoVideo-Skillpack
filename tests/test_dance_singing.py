"""Offline song clock, shot and audit boundary regression tests."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import dance_singing as ds
import review_coverage as rc


class SingingTests(unittest.TestCase):
    def test_commission_before_cuts_exposes_real_handoff_not_audio_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(ds.planning_audio(root, "comfyui"))
            plan = root / "task/music/music-plan.json"
            plan.parent.mkdir(parents=True)
            plan.write_text("{}", encoding="utf8")
            view = ds.planning_audio(root, "comfyui")
            self.assertEqual(view["status"], "NEEDS_TIMING")
            self.assertIn("--target dance", view["music_source"])
            self.assertFalse(view["verified_content"])

    def test_music_final_rejects_padded_concat(self):
        from unittest.mock import patch
        cfg = {"scenes": [{"audio_file": "track.wav", "seconds": 99.6}]}
        with patch.object(ds, "_master_evidence", return_value=99.6), patch("subprocess.run") as probe:
            for video, audio in [(99.58333, 99.6), (102.958, 102.292), (99.58333, 102.292)]:
                probe.return_value.stdout = json.dumps({"streams": [
                    {"codec_type": "video", "duration": video}, {"codec_type": "audio", "duration": audio}]})
                if audio == 99.6:
                    ds.check_music_duration(cfg, "movie.mp4", root=self.root)
                else:
                    with self.assertRaises(ValueError):
                        ds.check_music_duration(cfg, "movie.mp4", root=self.root)

    def test_master_evidence_rejects_equal_duration_substitution(self):
        import hashlib
        import shutil
        import subprocess
        if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
            self.skipTest("requires ffmpeg/ffprobe")
        source, movie = self.root / "master.wav", self.root / "delivery.mp4"
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i"]
        subprocess.run(cmd + ["sine=frequency=523:duration=2", str(source)], check=True)
        manifest = {"meta": {"source": source.name, "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest()},
                    "segments": [{"file": "cut.wav", "start": .5, "end": 1.5}]}
        (self.root / "task/cuts_manifest.json").write_text(json.dumps(manifest))
        cfg = {"scenes": [{"audio_file": "cut.wav", "seconds": 9.0}]}
        for same in (True, False):
            audio = (["-i", str(source), "-af", "atrim=start=0.5:end=1.5,asetpts=PTS-STARTPTS"]
                     if same else ["-f", "lavfi", "-i", "sine=frequency=760:duration=1"])
            subprocess.run(cmd + ["color=s=32x32:r=24:d=1", *audio, "-c:a", "aac", str(movie)], check=True)
            if same:
                ds.check_music_duration(cfg, movie, root=self.root)
            else:
                with self.assertRaisesRegex(ValueError, "交付音轨"):
                    ds.check_music_duration(cfg, movie, root=self.root)
        source.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "E_MASTER_SOURCE_HASH_MISMATCH"):
            ds.check_music_duration(cfg, movie, root=self.root)

    def test_alignment_fallback_is_preview_not_final_master(self):
        from unittest.mock import patch
        cfg = {"scenes": [{"audio_file": "track.wav", "seconds": 5.0}],
               "output": {"fps": 24}}
        fallback = {"audio_alignment": {
            "status": "fallback", "unverified_jobs": ["SEG08-J01"],
            "fallback_used": True, "review_required": True,
            "reason": "SEG08-J01:error(alignment failed)"}}
        with patch("subprocess.run") as probe:
            with self.assertRaises(ds.MusicAlignmentFallbackError) as ctx:
                ds.check_music_duration(cfg, "movie.mp4", root=self.root, delivery=fallback)
            self.assertIn("SEG08-J01", str(ctx.exception))
            self.assertIn("未校准预览", str(ctx.exception))
            probe.assert_not_called()
            # Even a structurally optimistic summary must not hide failed jobs.
            inconsistent = {"audio_alignment": {
                "status": "aligned", "unverified_jobs": ["SEG08-J01"],
                "fallback_used": False}}
            with self.assertRaises(ds.MusicAlignmentFallbackError):
                ds.check_music_duration(cfg, "movie.mp4", root=self.root, delivery=inconsistent)
        aligned = {"audio_alignment": {
            "status": "aligned", "unverified_jobs": [], "fallback_used": False}}
        with patch.object(ds, "_master_evidence", return_value=5), patch("subprocess.run") as probe:
            probe.return_value.stdout = json.dumps({"streams": [
                {"codec_type": "video", "duration": 5.0},
                {"codec_type": "audio", "duration": 5.0}]})
            ds.check_music_duration(cfg, "movie.mp4", root=self.root, delivery=aligned)
            # A verified master still gets the strict timeline check.
            probe.return_value.stdout = json.dumps({"streams": [
                {"codec_type": "video", "duration": 5.0},
                {"codec_type": "audio", "duration": 6.0}]})
            with self.assertRaises(ValueError):
                ds.check_music_duration(cfg, "movie.mp4", root=self.root, delivery=aligned)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "task").mkdir()
        self.shots = [{"id": "A", "start": 0, "end": 3}, {"id": "B", "start": 3, "end": 7}]
        self.board = {"singing": "selected", "segments": [{"id": "SEG01", "seconds": 7, "shots": self.shots}]}
        self.shots[1]["singing_cues"] = [{"line": 1, "text": "归来"}]
        self.event = {"text": "等你 归来", "local_start": 1, "local_end": 5,
                      "global_start": 11, "global_end": 15}
        self.cut = {"seg": 1, "start": 10, "end": 17, "file": "song.mp3", "lyric_events": [self.event]}
        self.save("task/cuts_manifest.json", {"segments": [self.cut]})
        self.save("task/lyrics_aligned.align.json", {"rows": [
            {"text": "等你 归来", "start": 11, "end": 15,
             "chars": [[11, 11.1], [12, 12.1], [13.5, 13.7], [14, 15]]}]})
        self.body = "[Shot 1] turn\n[Shot 2] At 00:03.000, <d>[Chinese] 归来</d>"

    def save(self, name, value):
        (self.root / name).write_text(json.dumps(value), encoding="utf8")

    def check(self):
        return ds.project(self.root, self.board, {1: self.body})

    def test_declared_clock_and_assets_survive_design_handoff(self):
        import reading_receipt as rr
        ctx = {"task": {"task_type": "silent_choreography"}, "sources": []}
        self.save("task/creative_context.json", ctx)
        self.save("project.manifest.json", {"task_type": "full_music_mv"})
        self.assertEqual(rr.detect_task_type(self.root, "dance"), "silent_choreography")
        self.save("task/storyboard.json", self.board)
        def codes():
            return {row[1] for row in ds.design_inputs(self.root, ctx, "full_music_mv")}
        self.assertIn("E_DANCE_CLOCK_CONFLICT", codes())
        self.board["singing"] = "none"
        self.save("task/storyboard.json", self.board)
        self.assertFalse(codes())
        ctx["sources"].append({"kind": "image", "source_id": "I"})
        self.assertIn("E_DANCE_IMAGE_BINDING", codes())
        ctx["sources"] = [{"kind": "audio", "source_id": "A"}]
        ctx["task"]["task_type"] = "music_only"
        ctx["participation"] = {"audio": {"participation": "reference_only"}}
        self.assertFalse(codes())
        del ctx["participation"]
        self.assertIn("E_DANCE_MUSIC_SOURCE", codes())
        self.assertIn("E_DANCE_MUSIC_CUTS", codes())

    def test_analysis_binding_only_on_author_submission_and_survives_cut_promotion(self):
        import artifact_compiler as ac
        import hashlib
        from unittest.mock import patch
        (self.root / "task/cuts_manifest.json").unlink()  # Exercise legacy cut promotion in isolation.
        cuts = self.root / "task/audio_cuts/cuts_manifest.json"
        cuts.parent.mkdir()
        cuts.write_bytes(b'{"segments": []}\r\n')
        reading = {"id": "A", "label": "theme", "interpretation": "pause",
                   "manifest_ranges": [{"segment_id": "SEG01", "local_start": 0, "local_end": 1}]}
        music = {"schema_version": "music-analysis/v2", "audio_source_id": "A", "analysis_scope": "full",
                 "analysis_status": "complete", "summary": "test", "full_analysis": {
                     "section_readings": [reading], "phrase_readings": [reading], "meter": "4/4",
                     "rhythmic_character": "offbeat", "tempo": {"bpm": 110, "confidence": 0.8},
                     "instrumentation": ["keys"], "dynamic_arc": ["rise"], "creative_consequences": ["pause"]}}
        def submit(write=True):
            return ac.apply_design(self.root, "dance", {"artifacts": {"music_analysis": music}}, write=write)
        target = self.root / "task/music-analysis.json"
        self.assertEqual(submit(False)["normalized"], {"music_analysis": 2})
        self.assertFalse(target.exists())
        self.assertTrue(submit()["applied"])
        self.assertFalse(submit()["changed"])
        original = target.read_bytes()
        self.assertEqual(json.loads(original)["full_analysis"]["cuts_manifest_sha256"],
                         hashlib.sha256(cuts.read_bytes()).hexdigest())
        with patch("gen_build_config.derive_dance_segments", return_value=({}, {})):
            _, _, outputs = ac._compute_dance(self.root)
            self.assertEqual(outputs["task/cuts_manifest.json"], cuts.read_bytes())
        cuts.write_bytes(b'{"segments": [{"seg":1}]}')
        self.assertFalse(ac.apply_design(self.root, "dance", {}, write=True, normalize=True)["changed"])
        with self.assertRaisesRegex(ValueError, "music_analysis"):
            submit()
        self.assertEqual(target.read_bytes(), original)
        reading["interpretation"] = "different pause"
        self.assertTrue(submit()["applied"])

    def test_music_clock_checks_actual_cut_and_registered_master(self):
        import hashlib
        ctx = {"sources": [{"kind": "audio", "source_id": "A"}],
               "computed": {"source_integrity": [{"source_id": "A", "locked_snapshot": {"source_sha256": "m"}}]}}
        self.save("task/storyboard.json", self.board)
        music = {"audio_source_id": "A", "analysis_scope": "full", "analysis_status": "complete",
                 "full_analysis": {"section_readings": [{"id": "P"}]}}
        path = self.root / "song.mp3"
        path.write_bytes(b"cut")
        self.cut["audio_sha256"] = hashlib.sha256(b"cut").hexdigest()
        manifest = {"meta": {"source_sha256": "m"}, "segments": [self.cut]}
        def codes(*, stale_analysis=False, missing_sha=False):
            self.save("task/cuts_manifest.json", manifest)
            sha = hashlib.sha256((self.root / "task/cuts_manifest.json").read_bytes()).hexdigest()
            if stale_analysis:
                sha = "0" * 64
            if missing_sha:
                music["full_analysis"].pop("cuts_manifest_sha256", None)
            else:
                music["full_analysis"]["cuts_manifest_sha256"] = sha
            self.save("task/music-analysis.json", music)
            return {row[1] for row in ds.design_inputs(self.root, ctx, "full_music_mv")}
        self.assertFalse(codes())
        self.assertIn("E_DANCE_MUSIC_SOURCE", codes(stale_analysis=True))
        self.assertIn("E_DANCE_MUSIC_SOURCE", codes(missing_sha=True))
        self.assertFalse(codes())
        path.write_bytes(b"bad")
        self.assertIn("E_DANCE_MUSIC_CUTS", codes())
        path.write_bytes(b"cut")
        manifest["meta"]["source_sha256"] = "other"
        self.assertIn("E_DANCE_MUSIC_SOURCE", codes())
        self.cut.pop("lyric_events")
        self.assertIn("E_DANCE_VOCAL_TIMING", codes())

    def test_spoken_event_does_not_replace_or_extend_a_singing_cue(self):
        import knowledge_architecture as ka
        self.save("task/storyboard.json", self.board)
        self.save("task/dance-composition.json", {"segments": [{"id": "SEG01", "motions": []}]})
        event = dict(event_id="D", start=.1, end=.8, kind="dialogue", text="开始",
                     production="embedded", source="on_screen", character_id="C1", lip_sync=True)
        self.save("task/art-direction.json", {"director_intent": {
            "schema": "director-intent/v1", "task_type": "dance", "creative_goal": "测试",
            "style_brief": "测试", "performance_events": [event]}})
        view = ka.writing_context(self.root, "dance", job_id="SEG01")["performance_audio"]
        self.assertEqual(view["events"][0]["local"], [.1, .8])
        self.assertEqual(view["segment_cues"][0]["local"], [3.5, 5])
        self.assertFalse(view["errors"])

    def test_selected_character_window_and_review(self):
        result = self.check()
        self.assertFalse(result["errors"])
        self.assertEqual(result["cues"][0]["local"], [3.5, 5])
        self.save("task/storyboard.json", self.board)
        review = rc.dance_review(self.root)
        self.assertNotIn("singing_cue", review["shots"][0]["focus"])
        self.assertIn("singing_cue", review["shots"][1]["focus"])
        self.body = self.body.replace("03.000", "05.500")
        self.assertTrue(self.check()["errors"])

    def test_missing_wrong_repeated_and_legacy(self):
        orig = self.body
        for text in ("", "其他", "归来</d><d>[Chinese] 归来"):
            self.body = orig.replace("归来", text)
            self.assertTrue(self.check()["errors"])
        del self.board["singing"]
        del self.shots[1]["singing_cues"]
        self.body = "[Shot 1] <d>[Chinese] 归来</d>\n[Shot 2] At 00:03.000, turn"
        self.assertTrue(self.check()["errors"])

    def test_line_only_does_not_invent_fragment_time(self):
        old = self.check()
        (self.root / "task/lyrics_aligned.align.json").unlink()
        result = self.check()
        self.assertNotEqual(old["source_sha256"], result["source_sha256"])
        self.assertEqual(result["cues"][0]["precision"], "line_only")
        self.assertTrue(result["warnings"])
        self.assertFalse(result["errors"])

    def test_relocated_track_needs_exact_digest(self):
        import hashlib
        base = self.root / "task/audio_cuts"
        base.mkdir()
        track = base / "audio.wav"
        track.write_bytes(b"cut")
        self.assertIsNone(ds.track_path(self.root, "audio.wav"))
        digest = hashlib.sha256(b"cut").hexdigest()
        self.assertEqual(ds.track_path(self.root, "audio.wav", digest), track.resolve())
        track.write_bytes(b"changed")
        self.assertIsNone(ds.track_path(self.root, "audio.wav", digest))

    def test_pure_dance_keeps_lyric_exposure_and_driver_dependency(self):
        self.shots[1].pop("singing_cues")
        self.board["singing"] = "none"
        result = ds.project(self.root, self.board)
        self.assertFalse(result["cues"])
        self.assertTrue(result["warnings"])
        self.assertEqual([item["shot"] for item in result["vocal_overlap"]], [1, 2])
        self.cut["audio_driver_file"] = "instrumental.wav"
        self.save("task/storyboard.json", self.board)
        self.save("task/cuts_manifest.json", {"meta": {"driver_role": "instrumental"}, "segments": [self.cut]})
        second = ds.project(self.root, self.board)
        self.assertNotEqual(second["source_sha256"], result["source_sha256"])
        self.assertEqual(second["vocal_overlap"][0]["driver"], "instrumental")
        self.assertIn("不支持双轨", ds.planning_audio(self.root, "tela")["advice"])
        self.assertFalse(ds.planning_audio(self.root, "comfyui")["verified_content"])
        self.save("project.json", {"scenes": [{"id": "SEG01", "audio_file": "song.mp3"}]})
        self.assertTrue(ds.audio_errors(self.root))

    def test_no_singing_and_full_with_legal_cut(self):
        del self.shots[1]["singing_cues"]
        self.board["singing"] = "none"
        self.body = "[Shot 1] turn\n[Shot 2] At 00:03.000, dance"
        self.assertFalse(self.check()["errors"])
        self.body = "[Shot 1] <d>[Chinese] 归来</d>\n[Shot 2] At 00:03.000, dance"
        self.assertTrue(self.check()["errors"])
        self.body = "[Shot 1] <d>[Chinese] 台词对白</d>\n[Shot 2] At 00:03.000, dance"
        self.assertFalse(self.check()["errors"])
        self.board["singing"] = "full"
        self.body = "[Shot 1] turn\n[Shot 2] At 00:03.000, dance"
        self.assertTrue(self.check()["errors"])
        self.body = self.body.replace("turn", "<d>[Chinese] 等你 归来</d>")
        result = self.check()
        self.assertFalse(result["errors"])
        self.assertEqual(result["cues"][0]["overlaps"], [1, 2])
        self.assertTrue(result["warnings"])

    def test_pure_dance_checks_clock_and_single_track(self):
        del self.shots[1]["singing_cues"]
        self.board["singing"] = "none"
        self.save("task/storyboard.json", self.board)
        self.save("project.json", {"scenes": [{"id": "SEG01", "audio_file": "other.mp3"}]})
        (self.root / "song.mp3").write_bytes(b"mix")
        (self.root / "other.mp3").write_bytes(b"changed")
        self.assertTrue(ds.audio_errors(self.root))
        (self.root / "other.mp3").write_bytes(b"mix")
        self.assertEqual(ds.audio_errors(self.root), [])
        self.event["global_start"] = 12
        self.save("task/cuts_manifest.json", {"segments": [self.cut]})
        self.assertTrue(ds.project(self.root, self.board)["errors"])

    def test_wrong_clock_and_audio_override(self):
        self.event["global_start"] = 12
        self.save("task/cuts_manifest.json", {"segments": [self.cut]})
        self.assertTrue(self.check()["errors"])
        self.save("task/storyboard.json", self.board)
        self.save("project.json", {"scenes": [{"id": "SEG01", "audio_file": "other.mp3"}]})
        (self.root / "song.mp3").write_bytes(b"mixed")
        (self.root / "other.mp3").write_bytes(b"wrong")
        self.assertTrue(ds.audio_errors(self.root))
        (self.root / "other.mp3").write_bytes(b"mixed")
        self.assertFalse(ds.audio_errors(self.root))

    def test_dual_track_sample_grid_and_distinct_files(self):
        import hashlib
        import wave
        self.save("task/storyboard.json", self.board)
        sr, frames = 48000, 7 * 48000

        def write_wav(path):
            with wave.open(str(path), "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(sr)
                w.writeframes(b"\x00\x00\x00\x00" * frames)

        mix, vocals = self.root / "mix.wav", self.root / "vocals.wav"
        write_wav(mix)
        write_wav(vocals)
        self.cut.update({
            "start": 0, "end": 7, "file": "mix.wav", "audio_file": "mix.wav",
            "audio_sha256": hashlib.sha256(mix.read_bytes()).hexdigest(),
            "audio_driver_file": "vocals.wav",
            "audio_driver_sha256": hashlib.sha256(vocals.read_bytes()).hexdigest(),
            "sample_rate": sr, "start_sample": 0, "end_sample": frames, "samples": frames,
            "audio_driver_start_sample": 0, "audio_driver_samples": frames,
        })
        self.save("task/cuts_manifest.json", {"segments": [self.cut]})
        self.save("project.json", {"scenes": [{"id": "SEG01", "audio_file": "mix.wav",
                                               "audio_driver_file": "vocals.wav"}]})
        self.assertEqual(ds.audio_errors(self.root), [])
        self.save("project.json", {"scenes": [{"id": "SEG01", "audio_file": "mix.wav",
                                               "audio_driver_file": "mix.wav"}]})
        self.assertTrue(ds.audio_errors(self.root))
