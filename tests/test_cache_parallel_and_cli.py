"""Execution efficiency tests split by responsibility (stage/reading, compiler/audit, cache/CLI)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from execution_test_support import *  # noqa: F401,F403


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

    def test_cut_in_task_audio_cuts_registers_canonical_manifest(self):
        import shutil
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("requires ffmpeg and ffprobe")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "task" / "audio_cuts"
            (root / "a.srt").write_text("1\n00:00:01,000 --> 00:00:04,000\nfirst\n\n"
                                        "2\n00:00:14,000 --> 00:00:17,000\nsecond\n", encoding="utf-8")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=400:duration=24",
                            root / "audio.wav"], check=True)
            proc = subprocess.run([sys.executable, "-X", "utf8", "-B",
                                   REPO / "tools/audio-lyric-splitter/scripts/cut_by_lyrics.py",
                                   "--audio", root / "audio.wav", "--srt", root / "a.srt",
                                   "--bpm", "120", "--first-beat", "0", "--outdir", out],
                                  capture_output=True, encoding="utf8")
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            local = out / "cuts_manifest.json"
            canonical = root / "task" / "cuts_manifest.json"
            self.assertTrue(local.is_file())
            self.assertTrue(canonical.is_file())
            self.assertEqual(canonical.read_bytes(), local.read_bytes())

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

    def test_measured_transients_survive_instrumental_split_and_manual_grid(self):
        import shutil
        try:
            import numpy as np
            from scipy.io import wavfile
        except ImportError:
            self.skipTest("requires numpy/scipy")
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("requires FFmpeg")
        scripts = REPO / "tools/audio-lyric-splitter/scripts"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, dest = root / "pulses.wav", root / "analysis.json"
            # 358/30 seconds of test noise bursts. One onset is deliberately off the grid.
            samples = np.zeros(286400, dtype="int16")
            for t in [n * .5 for n in range(1, 24)] + [3.29]:
                i = round(t * 24000)
                samples[i:i+2200] = np.random.default_rng(10).integers(-12000, 12000, 2200)
            wavfile.write(src, 24000, samples)
            cmd = [sys.executable, "-X", "utf8", "-B"]
            subprocess.run([*cmd, scripts / "analyze_audio.py", src, "--out", dest], check=True, capture_output=True)
            facts = json.loads(dest.read_bytes())
            self.assertAlmostEqual(facts["bpm"], 120, delta=.25)
            subprocess.run([*cmd, scripts / "cut_by_lyrics.py", "--audio", src, "--analysis", dest,
                            "--instrumental", "--bpm", "120", "--first-beat", "0",
                            "--outdir", root / "task/audio_cuts"], check=True, capture_output=True)
            manifest = json.loads((root / "task/cuts_manifest.json").read_bytes())
            self.assertEqual(manifest["meta"]["source_sha256"], facts["source_sha256"])
            row, = manifest["segments"]
            self.assertEqual(row["lyric_events"], [])
            self.assertTrue(any(abs(r["local"]-3.29) < .04 for r in row["onset_candidates"]))
            self.assertFalse(any(abs(r["local"]-3.29) < .04 for r in row["beats"]))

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
                # music-source binds the approved master without invalidating the facts digest.
                write_json(artifact, dict(info1, source_sha256=info1["analysis_identity"]["audio_sha256"]))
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
