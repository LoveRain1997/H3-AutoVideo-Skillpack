"""Offline resource/runtime contracts: Audio Doctor, GPU lease coordination, service lifecycle.

All external state (H3AV_HOME, nvidia-smi, ACE ps) is isolated or stubbed;
nothing here starts a real model or service.
"""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
sys.path[:0] = [str(TOOLS), str(ROOT)]
import audio_batch as batch
import audio_production as ap
import resource_runtime as rr

GPU1 = {"gpu": {"name": "mock-a", "driver": "1", "total_mb": 16000, "free_mb": 12000}}
GPU_TWO = {"gpu": {"name": "mock-b", "driver": "2", "total_mb": 32000, "free_mb": 15000}}
ROW_ONE = "0, mock-a, 1, 16000, 12000"


class Runtime(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="资源-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        env = patch.dict(os.environ, {
            "H3AV_HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / "xdg-config"),
            "XDG_DATA_HOME": str(self.home / "xdg-data"),
        })
        env.start()
        self.addCleanup(env.stop)
        for key in ("H3AV_RESOURCE_POLICY", "H3AV_GPU_WAIT_S", "H3AV_GPU_DEVICE",
                    "H3AV_KEEP_ACE_SERVICE", "ACEMUSIC_HOST", "CUDA_VISIBLE_DEVICES",
                    "H3AV_DISABLE_TELA_PROBE"):
            if key in os.environ:
                old = os.environ.pop(key)
                self.addCleanup(os.environ.__setitem__, key, old)

    def _ace_root(self):
        ace_root = self.home / "ace-root"
        for rel in ap.LAYOUT["ace"][1]:
            path = ace_root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
        (self.home / "audio-paths.json").write_text(
            json.dumps({"audio_root": str(self.home / "audio-root"), "ace_root": str(ace_root)}),
            encoding="utf-8")
        return ace_root

    # C01: default doctor is read-only and multi-dimensional; no model/service start.
    def test_c01_doctor_readonly_dimensions(self):
        self._ace_root()
        stopped = b'{"running": false, "host": "http://127.0.0.1:23765"}'
        report = {"status": "AVAILABLE", "devices": [
            {"index": "0", "name": "mock", "driver": "1", "total_mb": 16000, "free_mb": 12000}], "error": None}
        with patch.object(rr, "probe_gpu", return_value=report), \
                patch.object(subprocess, "check_output", return_value=stopped) as check, \
                patch.object(subprocess, "run", side_effect=AssertionError("doctor must not launch")) as run, \
                patch.object(ap.ace_adapter, "discover", side_effect=AssertionError("default doctor must stay light")):
            result = ap.doctor()
            self.assertEqual(result["services"]["ace"], "STOPPED")
            self.assertEqual(result["inference"], "NOT_RUN")
            self.assertIn("readonly", result["side_effects"])
            self.assertEqual(result["gpu_task_fit"]["status"], "UNKNOWN")
            self.assertIn("min-free-mb", result["gpu_task_fit"]["note"])
            dims = result["backends"]["ace"]["dimensions"]
            self.assertEqual(dims, {
                "config": "CONFIGURED", "files": "PRESENT", "runtime_env": "READY",
                "cli": "AVAILABLE", "service": "STOPPED", "model": "UNLOADED",
                "inference": "NOT_RUN", "gpu_resource": "AVAILABLE",
            })
            self.assertEqual(result["backends"]["index"]["dimensions"]["config"], "CONFIGURED")
            self.assertEqual(result["backends"]["index"]["dimensions"]["files"], "MISSING")
            self.assertTrue(result["backends"]["index"]["missing"])
            self.assertEqual(check.call_args.args[0][1:], ["ps", "--json"])
            self.assertNotIn("list", " ".join(check.call_args.args[0]))
            self.assertNotIn("show", " ".join(check.call_args.args[0]))
            run.assert_not_called()
            check.assert_called_once()
        with patch.object(rr, "probe_gpu", return_value=report), \
                patch.object(subprocess, "check_output", return_value=stopped), \
                patch.object(ap.ace_adapter, "discover", return_value={"controls": {}}) as discover:
            deep = ap.doctor(deep=True)
            self.assertTrue(deep["deep"])
            self.assertEqual(deep["backends"]["ace"]["capabilities"], {"controls": {}})
            discover.assert_called_once()

        # Device AVAILABLE with only 2970 MiB free is still not a claim that ACE can fit.
        tight = {"status": "AVAILABLE", "devices": [
            {"index": "0", "name": "mock", "driver": "1", "total_mb": 16303, "free_mb": 2970}], "error": None}
        with patch.object(rr, "probe_gpu", return_value=tight), \
                patch.object(subprocess, "check_output", return_value=stopped):
            tight_report = ap.doctor()
        self.assertEqual(tight_report["backends"]["ace"]["dimensions"]["gpu_resource"], "AVAILABLE")
        self.assertEqual(tight_report["gpu_task_fit"]["status"], "UNKNOWN")
        self.assertIsNone(tight_report["backends"]["ace"].get("task_fit"))

    def test_c01b_doctor_accepts_posix_binary_and_lm_precision(self):
        ace_root = self.home / "ace-portable"
        for rel in (
            "bin/acemusic",
            "models/lm-int4/model.safetensors",
            "models/lm-int4/loop/weights.safetensors",
            "models/dit/weights.safetensors",
            "models/decoder/weights.safetensors",
        ):
            path = ace_root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
        (self.home / "audio-paths.json").write_text(
            json.dumps({"audio_root": str(self.home / "audio-root"), "ace_root": str(ace_root)}),
            encoding="utf-8")
        stopped = b'{"running": false, "host": "http://127.0.0.1:23765"}'
        report = {"status": "AVAILABLE", "devices": [
            {"index": "0", "name": "mock", "driver": "1", "total_mb": 16000, "free_mb": 12000}], "error": None}
        with patch.object(rr, "probe_gpu", return_value=report), \
                patch.object(subprocess, "check_output", return_value=stopped):
            result = ap.doctor()
        row = result["backends"]["ace"]
        self.assertEqual(row["missing"], [])
        self.assertEqual(row["dimensions"]["files"], "PRESENT")
        self.assertEqual(row["dimensions"]["cli"], "AVAILABLE")
        self.assertEqual(row["dimensions"]["service"], "STOPPED")

    # C02: ACE stopped is recognized via `ps --json`; probe failure is UNKNOWN, never STOPPED.
    def test_c02_ace_service_status(self):
        exe = self.home / "acemusic.exe"
        with patch.object(rr.subprocess, "check_output", return_value=b'{"running": false, "host": "h"}') as call:
            state = rr.ace_service_status(exe)
            self.assertEqual(state["status"], "STOPPED")
            self.assertEqual(call.call_args.args[0][1:], ["ps", "--json"])
        with patch.object(rr.subprocess, "check_output", return_value=b'{"running": true}') as call:
            self.assertEqual(rr.ace_service_status(exe)["status"], "RUNNING")
            self.assertEqual(call.call_args.args[0][1:], ["ps", "--json"])
        with patch.object(rr.subprocess, "check_output", side_effect=OSError("no exe")):
            state = rr.ace_service_status(exe)
            self.assertEqual(state["status"], "UNKNOWN")
            self.assertNotEqual(state["status"], "STOPPED")
            self.assertIn("OSError", state["evidence"])
        with patch.object(rr.subprocess, "check_output", return_value=b'{"host": "h"}'):
            self.assertEqual(rr.ace_service_status(exe)["status"], "UNKNOWN")

    # C03: externally running ACE service is recognized and never stopped.
    def test_c03_external_service_kept(self):
        job = {"backend": "ace", "base": str(self.home), "key": "ext"}
        with patch.object(rr, "_ace_ps_raw", return_value={"running": True, "host": "h"}) as ps, \
                patch.object(rr.subprocess, "run", side_effect=AssertionError("must not stop external")):
            with rr.ace_session(job):
                service = job["service"]
                self.assertEqual(service["ownership"], "external")
                self.assertEqual(service["started_before"], "running")
                self.assertFalse(service["service_started_by_skill"])
        self.assertEqual(job["service"]["release_action"], "none_external")
        self.assertEqual(job["service"]["end_status"], "running")
        self.assertEqual(ps.call_count, 1)
        # ACEMUSIC_HOST env: external host, no ps call at all, never stopped.
        with patch.dict(os.environ, {"ACEMUSIC_HOST": "http://127.0.0.1:9999"}), \
                patch.object(rr, "_ace_ps_raw", side_effect=AssertionError("must not probe env host")), \
                patch.object(rr.subprocess, "run", side_effect=AssertionError("must not stop env host")):
            job2 = {"backend": "ace", "base": str(self.home), "key": "ext-env"}
            with rr.ace_session(job2):
                self.assertEqual(job2["service"]["ownership"], "external-host-env")
            self.assertEqual(job2["service"]["release_action"], "none_external_env")

    # C04: a service started by this Skill is released after the batch (unless kept by policy).
    def test_c04_skill_started_service_released(self):
        job = {"backend": "ace", "base": str(self.home), "key": "own"}
        calls = [{"running": False, "host": "h"},
                 {"running": True, "busy": False, "host": "h"},
                 {"running": False, "host": "h"}]
        with patch.object(rr, "_ace_ps_raw", side_effect=calls), \
                patch.object(rr.subprocess, "run") as run:
            with rr.ace_session(job):
                self.assertEqual(job["service"]["ownership"], "skill")
                self.assertTrue(job["service"]["service_started_by_skill"])
            self.assertEqual(run.call_args.args[0][1:3], ["service", "stop"])
            self.assertEqual(job["service"]["release_action"], "stopped")
            self.assertEqual(job["service"]["end_status"], "stopped")
            for key in ("ownership", "started_before", "gpu_device", "wait_seconds",
                        "warmup_seconds", "inference_seconds", "release_action",
                        "end_status", "error", "started_at", "ended_at"):
                self.assertIn(key, job["service"])
        with patch.dict(os.environ, {"H3AV_KEEP_ACE_SERVICE": "1"}), \
                patch.object(rr, "_ace_ps_raw", side_effect=[{"running": False}]), \
                patch.object(rr.subprocess, "run", side_effect=AssertionError("kept service must stay")):
            kept = {"backend": "ace", "base": str(self.home), "key": "keep"}
            with rr.ace_session(kept):
                self.assertEqual(kept["service"]["release_policy"], "keep")
            self.assertEqual(kept["service"]["release_action"], "kept_by_policy")
            self.assertEqual(kept["service"]["end_status"], "running")
        # busy service is not force-stopped
        busy = {"backend": "ace", "base": str(self.home), "key": "busy"}
        with patch.object(rr, "_ace_ps_raw", side_effect=[{"running": False}, {"running": True, "busy": True}]), \
                patch.object(rr.subprocess, "run", side_effect=AssertionError("busy service must not stop")):
            with rr.ace_session(busy):
                pass
            self.assertEqual(busy["service"]["release_action"], "busy_not_stopped")
        # ps probe failure yields UNKNOWN ownership and never pretends a stop happened
        failed = {"backend": "ace", "base": str(self.home), "key": "fail"}
        with patch.object(rr, "_ace_ps_raw", side_effect=OSError("probe failed")), \
                patch.object(rr.subprocess, "run", side_effect=AssertionError("no stop after failed probe")):
            with rr.ace_session(failed):
                self.assertEqual(failed["service"]["ownership"], "unknown")
            self.assertEqual(failed["service"]["release_action"], "probe_failed")

    # C05 + C08: cross-process contention (Tela child vs ACE parent) and crash lock recovery.
    def test_c05_c08_cross_process_lease_and_crash_recovery(self):
        marker = self.home / "child-held"
        code = (
            "import sys, time\n"
            f"sys.path.insert(0, {str(TOOLS)!r})\n"
            "import resource_runtime as rr\n"
            "gpu = {'gpu': {'name': 'mock-a', 'driver': '1', 'total_mb': 16000, 'free_mb': 12000}}\n"
            "with rr.acquire('tela', job='child-tela', policy='fail_fast', gpu=gpu) as lease:\n"
            "    open(sys.argv[1], 'w').write('held')\n"
            "    time.sleep(60)\n"
        )
        child = subprocess.Popen([sys.executable, "-c", code, str(marker)],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: child.poll() is None and child.kill())
        deadline = time.time() + 20
        while not marker.exists() and time.time() < deadline:
            if child.poll() is not None:
                self.fail("child exited early: " + (child.stderr.read() or "")[:500])
            time.sleep(0.05)
        self.assertTrue(marker.exists(), "child did not acquire its lease in time")
        with self.assertRaises(ValueError) as err:
            with rr.acquire("ace", job="parent-ace", policy="fail_fast", min_free_mb=4000, gpu=GPU1):
                pass
        self.assertIn("占用", str(err.exception))
        self.assertIn("child-tela", json.dumps(rr.active_leases(), ensure_ascii=False))
        # Crash (kill without release): OS drops the lock; next caller reclaims and marks stale.
        child.kill()
        child.wait(timeout=20)
        reclaimed = {}
        with rr.acquire("ace", job="after-crash", policy="fail_fast", min_free_mb=4000, gpu=GPU1) as lease:
            reclaimed = dict(lease)
        self.assertTrue(reclaimed["acquired"])
        self.assertTrue(reclaimed["lease"]["stale_recovered"])
        self.assertEqual(reclaimed["lease"]["stale_previous"]["job"], "child-tela")
        self.assertTrue(reclaimed["lease"]["released"])

    # C06: sufficient resources allow reasonable parallelism (another device, or explicit PARALLEL).
    def test_c06_parallel_when_resources_available(self):
        two = {"status": "AVAILABLE", "devices": [
            {"index": "0", "name": "a", "driver": "1", "total_mb": 16000, "free_mb": 8000},
            {"index": "1", "name": "b", "driver": "1", "total_mb": 16000, "free_mb": 12000}], "error": None}
        with rr.acquire("ace", job="holder", min_free_mb=4000, gpu=two) as first:
            self.assertEqual(first["device"], "1")
            # while device 1 is leased, device 0 with enough memory still runs concurrently
            with rr.acquire("tela", job="other-device", min_free_mb=4000, gpu=two) as second:
                self.assertEqual(second["device"], "0")
                self.assertNotEqual(first["lease"]["path"], second["lease"]["path"])
            # same device, explicit parallel: no exclusive lock, flagged in evidence
            with rr.acquire("moss", job="parallel-same", policy="parallel", min_free_mb=4000, gpu=two) as third:
                self.assertFalse(third["exclusive"])
                self.assertEqual(third["policy"], "parallel")
                self.assertIsNone(third["lease"])
        # too small memory still fails even under parallel (no silent downgrade)
        tiny = {"gpu": {"name": "small", "driver": "1", "total_mb": 16000, "free_mb": 3000}}
        with self.assertRaises(ValueError) as err:
            with rr.acquire("ace", job="too-big", policy="parallel", min_free_mb=4000, gpu=tiny):
                pass
        self.assertIn("显存", str(err.exception))

    # C07: insufficient resources wait (WAIT) or fail clearly (FAIL_FAST / zero wait).
    def test_c07_insufficient_memory_wait_or_fail(self):
        low = {"gpu": {"name": "low", "driver": "1", "total_mb": 16000, "free_mb": 3000}}
        for policy in ("fail_fast", "auto", "wait"):
            with self.assertRaises(ValueError) as err:
                with rr.acquire("ace", job="low", policy=policy, min_free_mb=8000,
                                wait_seconds=0, gpu=low):
                    pass
            self.assertIn("显存", str(err.exception))
        reports = [
            {"status": "AVAILABLE", "devices": [
                {"index": "0", "name": "a", "driver": "1", "total_mb": 16000, "free_mb": 3000}], "error": None},
            {"status": "AVAILABLE", "devices": [
                {"index": "0", "name": "a", "driver": "1", "total_mb": 16000, "free_mb": 12000}], "error": None},
        ]
        with patch.object(rr, "probe_gpu", side_effect=reports):
            with rr.acquire("ace", job="wait", policy="wait", min_free_mb=8000,
                            wait_seconds=5, poll_interval=0.05, gpu=None) as lease:
                self.assertTrue(lease["waited"])
                self.assertGreater(lease["waited_seconds"], 0)
                self.assertEqual(lease["device"], "0")
                self.assertTrue(lease["acquired"])
        # timeout path reports wait duration explicitly
        always_low = {"status": "AVAILABLE", "devices": [
            {"index": "0", "name": "a", "driver": "1", "total_mb": 16000, "free_mb": 3000}], "error": None}
        with patch.object(rr, "probe_gpu", return_value=always_low):
            with self.assertRaises(ValueError) as err:
                with rr.acquire("ace", job="timeout", policy="wait", min_free_mb=8000,
                                wait_seconds=0.15, poll_interval=0.05, gpu=None):
                    pass
            self.assertIn("已等待", str(err.exception))

    # C09 + C13: consecutive ACE batches share one service session; receipts get full evidence.
    def test_c09_c13_consecutive_jobs_reuse_service_and_receipts(self):
        root = (self.home / "project").resolve()
        root.mkdir()
        jobs = []
        for name in ("k1", "k2"):
            out = root / "audio/candidates" / name / "original.flac"
            out.parent.mkdir(parents=True)
            jobs.append({"backend": "ace", "key": name, "output": str(out), "request": {},
                         "inputs": {}, "install_fingerprint": "v", "base": str(self.home)})
        sessions = []

        @contextlib.contextmanager
        def fake_session(job):
            sessions.append(job["key"])
            job["service"] = {
                "ownership": "skill", "started_before": "stopped",
                "service_started_by_skill": True, "gpu_device": None, "wait_seconds": None,
                "warmup_seconds": 0.2, "warmup_inference_seconds": None,
                "inference_seconds": None, "release_policy": "stop_if_started",
                "release_action": "stopped", "end_status": "stopped", "error": None,
                "started_at": "t0", "ended_at": "t1",
            }
            yield

        launches = []
        launch_devices = []

        def fake_launch(grp, stream, device=None):
            launch_devices.append(device)
            for job in grp:
                path = Path(job["output"])
                path.write_bytes(b"audio")
                path.parent.joinpath("result.json").write_text(json.dumps({
                    "key": job["key"], "inputs": job["inputs"], "backend": job["backend"],
                    "install_fingerprint": job["install_fingerprint"], "sha256": "x"}),
                    encoding="utf-8")
                launches.append(job["key"])

        def fake_cached(job):
            return Path(job["output"]).is_file()

        with patch.object(batch, "ace_session", fake_session), \
                patch.object(batch, "exclusive_audio", contextlib.nullcontext), \
                patch.object(batch.audio, "cached", side_effect=fake_cached), \
                patch.object(batch.audio, "launch", fake_launch), \
                patch.object(batch.task_control, "active_tasks", return_value=False), \
                patch.object(batch.time, "time_ns", return_value=1), \
                patch.object(batch.host, "probe", return_value=GPU1):
            entries = batch.execute(root, jobs)
        self.assertEqual(sessions, ["k1"], "two ACE candidates must share one service session")
        self.assertEqual(launches, ["k1", "k2"])
        self.assertEqual(len(launch_devices), 2, "both ACE launches get the leased device")
        self.assertTrue(all(d is not None for d in launch_devices))
        self.assertEqual(len(entries), 2)
        for entry, job in zip(entries, jobs):
            self.assertIn("resource", entry)
            self.assertIn("service", entry)
            self.assertEqual(entry["service"]["ownership"], "skill")
            self.assertEqual(entry["service"]["inference_seconds"], entry["inference_seconds"])
            self.assertEqual(entry["service"]["wait_seconds"], entry["resource"]["waited_seconds"])
            self.assertEqual(entry["service"]["gpu_device"], entry["resource"]["device"])
            self.assertTrue(entry["resource"]["lease"]["released"])
            receipt = json.loads(Path(job["output"]).parent.joinpath("result.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["resource"]["backend"], "ace")
            self.assertEqual(receipt["service"]["release_action"], "stopped")
            self.assertIn("started_at", receipt["service"])
            self.assertIn("released_at", receipt["resource"])
        self.assertIsNotNone(entries[0]["service"]["warmup_inference_seconds"])
        self.assertIsNone(entries[1]["service"]["warmup_inference_seconds"])
        # Default execute() signature still works (old callers did not pass policy/wait).
        with patch.object(batch, "exclusive_audio", contextlib.nullcontext), \
                patch.object(batch.audio, "cached", side_effect=fake_cached):
            self.assertEqual(batch.execute(root, jobs), [], "cached jobs require no new lease")
        self.assertEqual(sessions, ["k1"])

    # C10: multi-GPU parsing, device selection, non-NVIDIA and disabled probe compatibility.
    def test_c10_multi_gpu_and_non_nvidia(self):
        rows = "0, a, 1, 16000, 14000\n1, b, 2, 8000, 7000"
        with patch.object(rr.shutil, "which", return_value="nvidia-smi"), \
                patch.object(rr.subprocess, "check_output", return_value=rows):
            report = rr.probe_gpu()
            self.assertEqual(report["status"], "AVAILABLE")
            self.assertEqual([d["index"] for d in report["devices"]], ["0", "1"])
            self.assertEqual(rr.primary_gpu(report)["free_mb"], 14000)
            os.environ["H3AV_GPU_DEVICE"] = "1"
            self.assertEqual(rr.primary_gpu(report)["free_mb"], 7000)
            os.environ.pop("H3AV_GPU_DEVICE")
            os.environ["CUDA_VISIBLE_DEVICES"] = "1"
            filtered = rr.probe_gpu()
            self.assertEqual([d["index"] for d in filtered["devices"]], ["1"])
            os.environ.pop("CUDA_VISIBLE_DEVICES")
            low = {"status": "AVAILABLE", "devices": [
                {"index": "0", "name": "a", "driver": "1", "total_mb": 16000, "free_mb": 9000}], "error": None}
            device, reason = rr.select_device(low["devices"], 4000, "7")
            self.assertIsNone(device)
            self.assertIn("指定 GPU", reason)
        with patch.object(rr.shutil, "which", return_value=None):
            report = rr.probe_gpu()
            self.assertEqual(report["status"], "UNAVAILABLE")
            self.assertEqual(report["devices"], [])
        with patch.object(rr.shutil, "which", return_value="nvidia-smi"), \
                patch.object(rr.subprocess, "check_output", side_effect=OSError("driver missing")):
            self.assertEqual(rr.probe_gpu()["status"], "UNKNOWN")
        with patch.dict(os.environ, {"H3AV_DISABLE_TELA_PROBE": "1"}), \
                patch.object(rr.shutil, "which", side_effect=AssertionError("must not probe")):
            self.assertEqual(rr.probe_gpu()["status"], "UNKNOWN")
        with patch.object(rr.shutil, "which", return_value="nvidia-smi"), \
                patch.object(rr.subprocess, "check_output", return_value="0, a, 1, 16000, 0"):
            self.assertEqual(rr.probe_gpu()["status"], "BUSY")
        # Non-NVIDIA environment: zero memory requirement still runs without inventing a GPU.
        with patch.object(rr, "probe_gpu", return_value={"status": "UNAVAILABLE", "devices": [], "error": "none"}):
            with rr.acquire("index", job="cpu", min_free_mb=0, gpu=None) as lease:
                self.assertIsNone(lease["device"])
                self.assertEqual(lease["gpu_status"], "UNAVAILABLE")
                self.assertEqual(lease["gpu_probe_error"], "none")

    # C11 + C12: legacy Caption+Lyrics preview keeps its key, stays NOT_RUN and touches no lease/service.
    def test_c11_c12_preview_compat_no_side_effects(self):
        self._ace_root()
        project = self.home / "project"
        project.mkdir()
        stopped = {"status": "STOPPED", "host": "h", "evidence": "ps --json running=false"}
        argv = ["render", "--project", str(project), "--backend", "ace",
                "--prompt", "pop rock", "--lyrics", "[Verse]\n你好", "--seconds", "5"]
        with patch.object(rr, "probe_gpu", return_value={
                "status": "AVAILABLE", "devices": [{"index": "0", "name": "mock", "driver": "1",
                                                    "total_mb": 16000, "free_mb": 12000}], "error": None}), \
                patch.object(rr, "ace_service_status", return_value=stopped), \
                patch.object(subprocess, "run", side_effect=AssertionError("preview must not execute")) as run, \
                patch.object(subprocess, "check_output", side_effect=AssertionError("preview must not probe service")):
            out1 = io.StringIO()
            with contextlib.redirect_stdout(out1):
                self.assertEqual(ap.main(argv), 0)
            first = json.loads(out1.getvalue())
            self.assertEqual(first["status"], "NOT_RUN")
            out2 = io.StringIO()
            with contextlib.redirect_stdout(out2):
                self.assertEqual(ap.main(argv + ["--gpu-policy", "parallel", "--gpu-wait-seconds", "9"]), 0)
            second = json.loads(out2.getvalue())
            self.assertEqual(first["key"], second["key"], "GPU policy must not change the cache key")
            self.assertEqual(first["backend"], "ace")
            self.assertNotIn("resource", first)
            self.assertNotIn("service", first)
            run.assert_not_called()
        self.assertFalse((self.home / "leases").exists(), "preview must not create or acquire leases")

    # C14: Runner guard and standalone Audio Runtime share the same lease mechanism.
    def test_c14_runner_and_audio_share_coordination(self):
        source = (ROOT / "runner/run_all.py").read_text(encoding="utf-8")
        self.assertIn("resource_runtime.guard_generation", source)
        report = {"status": "AVAILABLE", "devices": [
            {"index": "0", "name": "mock", "driver": "1", "total_mb": 16000, "free_mb": 12000}], "error": None}
        with patch.dict(os.environ, {"H3AV_RESOURCE_POLICY": "fail_fast"}), \
                patch.object(rr, "probe_gpu", return_value=report):
            with rr.acquire("ace", job="music-batch", min_free_mb=0, gpu=report) as held:
                self.assertEqual(held["device"], "0")
                with self.assertRaises(ValueError) as err:
                    with rr.guard_generation("tela", object(), "scene:1"):
                        pass
                self.assertIn("占用", str(err.exception))

            class CliClient:
                transport = "cli"

            with rr.guard_generation("tela", CliClient(), "scene:1") as lease:
                self.assertEqual(lease["backend"], "tela")
                self.assertEqual(lease["device"], "0")
                self.assertEqual(lease["service"]["ownership"], "ephemeral_child")
                self.assertEqual(lease["service"]["gpu_device"], "0")
                self.assertEqual(lease["service"]["wait_seconds"], lease["waited_seconds"])
                self.assertEqual(lease["policy"], "fail_fast")
            self.assertTrue(lease["lease"]["released"])
            self.assertIn("elapsed_seconds", lease)
            self.assertEqual(lease["service"]["inference_seconds"], lease["elapsed_seconds"])
            self.assertIn("ended_at", lease["service"])
            # server-style tela/comfyui is external and never closed
            with rr.guard_generation("comfyui", object(), "scene:2") as lease:
                self.assertEqual(lease["service"]["ownership"], "external")
                self.assertEqual(lease["service"]["release_action"], "none_external")
                self.assertEqual(lease["service"]["end_status"], "running")
            # same lease file namespace as audio runtime
            self.assertTrue(Path(lease["lease"]["path"]).is_relative_to(self.home / "leases"))

    def test_e_bind_service_gpu_keeps_symbolic_external_unverified(self):
        import resource_runtime as rr

        skill = {"service_started_by_skill": True, "gpu_device": "cuda"}
        rr.bind_service_gpu(skill, {"device": "0"})
        self.assertEqual(skill["gpu_device"], "0")
        self.assertEqual(skill["gpu_device_reported"], "cuda")
        self.assertTrue(skill["gpu_device_verified"])

        external = {"service_started_by_skill": False, "gpu_device": "cuda"}
        rr.bind_service_gpu(external, {"device": "0"})
        self.assertEqual(external["gpu_device"], "cuda")
        self.assertEqual(external["gpu_device_reported"], "cuda")
        self.assertFalse(external["gpu_device_verified"])

        external_numeric = {"service_started_by_skill": False, "gpu_device": "1"}
        rr.bind_service_gpu(external_numeric, {"device": "0"})
        self.assertEqual(external_numeric["gpu_device"], "1")
        self.assertFalse(external_numeric["gpu_device_verified"])


if __name__ == "__main__":
    unittest.main()