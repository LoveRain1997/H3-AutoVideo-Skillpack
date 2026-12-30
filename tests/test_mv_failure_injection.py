# -*- coding: utf-8 -*-
"""MV Director 2.0 M2.3: failure injection, resume, idempotence and cancellation."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "runner"))

SPEC = importlib.util.spec_from_file_location("_h3_runner_mv_failure", ROOT / "runner/run_all.py")
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)


class FakeClient:
    def __init__(self, *, fail_wait=None, fail_submit=None, fail_download=None):
        self.fail_wait = fail_wait
        self.fail_submit = fail_submit
        self.fail_download = fail_download
        self.submitted = []
        self.object_info = None
        self.last_request = {
            "engine": "comfyui", "transport": "http", "endpoint": "test",
            "payload": {"prompt": {}}, "prompt": "test", "inputs_detail": [], "preprocess": [],
        }

    def submit(self, graph):
        self.submitted.append(graph)
        if self.fail_submit:
            raise self.fail_submit
        return f"pid-{len(self.submitted)}"

    def wait(self, pid):
        if self.fail_wait:
            raise self.fail_wait
        return {"9": {"videos": [{"filename": "x.mp4"}]}}

    def pick_output(self, outs, node, kinds=("videos",)):
        return {"filename": "x.mp4"}

    def download(self, info, target, kind="videos"):
        if self.fail_download:
            raise self.fail_download
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        Path(target).write_bytes(b"valid-video-" + b"x" * 2048)


class FailureInjectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name) / "项目 中文 路径"
        (self.base / "segments").mkdir(parents=True)
        self.state_file = self.base / ".run_state.json"
        self.task_state = self.base / "task" / "task-state.json"
        self.task_state.parent.mkdir(parents=True)
        self.task_state.write_text(json.dumps({"state": "running", "segments": {}}), encoding="utf-8")
        self.env = mock.patch.dict(os.environ, {
            "H3AV_HOME": str(Path(self.tmp.name) / "home"),
            "H3AV_RESOURCE_POLICY": "parallel",
            "H3AV_DISABLE_TELA_PROBE": "1",
            "H3AV_TASK_STATE": str(self.task_state),
            "H3AV_CONTROL_FILE": "",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.patches = [
            mock.patch.object(RUNNER, "BASE", self.base),
            mock.patch.object(RUNNER, "STATE_FILE", self.state_file),
            mock.patch.object(RUNNER, "LOG_FILE", self.base / "run.log"),
            mock.patch.object(RUNNER, "cfg_defaults", {
                "width": 64, "height": 64, "fps": 24, "seed": 1,
                "aspect_ratio": "16:9", "megapixels": 0.4, "align": "center",
            }),
            mock.patch.object(RUNNER, "INTERACTIVE_RUN", False),
            mock.patch.object(RUNNER, "render", lambda *a, **k: {"9": {"class_type": "SaveVideo"}}),
            # FakeClient writes placeholder bytes, not decodable video.  Keep
            # media probing deterministic for these failure-injection tests;
            # real decodability checks are covered separately.
            mock.patch.object(RUNNER, "tela_probe_video", return_value=(24, 48, True)),
        ]
        import engine_request_evidence as ere
        self.patches.append(mock.patch.object(ere, "cf_binding_errors", return_value=[]))
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def run_scene(self, sid, client, *, fp=None, retry_failed=False, run_id="run1", seconds=2, **opts):
        return RUNNER.run_one(
            "scene:" + sid,
            graph={"9": {"class_type": "SaveVideo"}},
            mapping={"video_output": {"node": "9"}},
            client=client, state=RUNNER.State(), fingerprint=fp or ("fp-" + sid),
            target=self.base / "segments" / f"{sid}.mp4", prompt="test-" + sid,
            seed=1, seconds=seconds, refs=[], kinds=("videos",),
            node_key="video_output", retry_failed=retry_failed, run_id=run_id, **opts,
        )

    def test_changed_full_resume_keeps_old_clip_and_state(self):
        path = self.run_scene("S01", FakeClient())
        old = path.read_bytes(), self.state_file.read_bytes()
        client = FakeClient()
        with self.assertRaisesRegex(RuntimeError, "--segments S01"):
            self.run_scene("S01", client, fp="revised", protect_existing=True)
        self.assertEqual(client.submitted, [])
        self.assertEqual((path.read_bytes(), self.state_file.read_bytes()), old)

    def test_interrupted_replacement_preserves_old_clip_and_history(self):
        path = self.run_scene("S01", FakeClient())
        old = path.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            self.run_scene("S01", FakeClient(fail_wait=RuntimeError("interrupted")),
                           fp="revised", run_id="run2")
        self.assertEqual(path.read_bytes(), old)
        self.assertEqual((self.base / "runs/run1/segments/S01.mp4").read_bytes(), old)
        self.assertEqual(RUNNER.State().data["scene:S01"]["status"], "failed")

    def test_partial_alignment_success_records_fallback_for_all_delivery_jobs(self):
        segments = [
            {"id": "J01", "audio_alignment": {
                "status": "aligned", "record": "runs/r1/alignment/J01.json",
                "aligned_product": "runs/r1/aligned/J01.mp4", "visual_review_required": True}},
            {"id": "J02", "audio_alignment": {
                "status": "error", "record": "runs/r1/alignment/J02.json", "reason": "low confidence"}},
        ]
        summary = RUNNER.build_alignment_summary(
            segments, job_alignment_mode=True, alignment_ok=False,
            job_alignment_expected=True)
        self.assertEqual(summary["status"], "fallback")
        self.assertEqual(summary["aligned_jobs"], ["J01"])
        self.assertEqual(summary["unverified_jobs"], ["J02"])
        self.assertEqual(summary["fallback"], "raw_outputs")
        self.assertTrue(summary["fallback_used"] and summary["review_required"])
        self.assertTrue(all(not row["used_for_delivery"] for row in summary["jobs"]))
        self.assertIn("J02:error", summary["reason"])
        ok = RUNNER.build_alignment_summary(
            [{"id": "J01", "audio_alignment": {
                "status": "aligned", "visual_review_required": True}}],
            job_alignment_mode=True, alignment_ok=True, job_alignment_expected=True)
        self.assertEqual(ok["status"], "aligned")
        self.assertFalse(ok["fallback_used"])
        self.assertEqual(ok["visual_review_jobs"], ["J01"])
        self.assertTrue(ok["jobs"][0]["used_for_delivery"])
        not_run = RUNNER.build_alignment_summary(
            [{"id": "J01"}], job_alignment_mode=False, alignment_ok=True,
            job_alignment_expected=True, alignment_skip_reason="缺少音乐切片")
        self.assertEqual(not_run["status"], "fallback")
        self.assertEqual(not_run["unverified_jobs"], ["J01"])
        self.assertIn("缺少音乐切片", not_run["reason"])

    def test_raw_clock_issue_probes_decodability_without_trim_budget(self):
        with mock.patch.object(RUNNER, "tela_probe_video", return_value=(None, None, False)):
            issue = RUNNER.raw_clock_issue(self.base / "segments/S01.mp4", None)
            self.assertTrue(issue and "无法读取有效视频流" in issue)
        with mock.patch.object(RUNNER, "tela_probe_video", return_value=(24, 73, True)):
            self.assertIsNone(RUNNER.raw_clock_issue(self.base / "segments/S01.mp4", None))

    def test_legacy_trim_budget_is_not_reactivated_for_dance_music_sync(self):
        self.run_scene("S01", FakeClient())
        scenes = [{"id": "S01", "audio_file": "a.wav", "seconds": 4}]
        state = RUNNER.State().data
        legacy = {"trim_to_target": True, "segments": {"S01": {"trim_frames": 96}}}
        dance_cfg = {"mode": "dance", "features": {"music_sync": True}, "postprocess": legacy}
        with mock.patch.object(RUNNER, "tela_probe_video", return_value=(24, 73, True)):
            self.assertFalse(RUNNER.resume_conflicts(dance_cfg, scenes, state))
        other_cfg = {"mode": "drama", "features": {}, "postprocess": legacy}
        with mock.patch.object(RUNNER, "tela_probe_video", return_value=(24, 73, True)):
            issues = RUNNER.resume_conflicts(other_cfg, scenes, state)
            self.assertTrue(any("96" in item for item in issues))

    def test_resume_checks_raw_budget_before_trim_and_collects_missing(self):
        self.run_scene("S01", FakeClient())
        self.run_scene("S02", FakeClient()).unlink()
        scenes = [{"id": "S01"}, {"id": "S02"}]
        state = RUNNER.State().data
        budget = {"generation_frames": 107, "generation_fps": 24, "trim_frames": 96}
        cfg = {"postprocess": {"trim_to_target": True, "segments": {"S01": budget}}}
        with mock.patch.object(RUNNER, "tela_probe_video", return_value=(24, 96, True)):
            issues = RUNNER.resume_conflicts(cfg, scenes, state)
            self.assertEqual(len(issues), 1)
            self.assertIn("S02", issues[0])
        with mock.patch.object(RUNNER, "tela_probe_video", return_value=(24, 90, True)):
            issues = RUNNER.resume_conflicts(cfg, scenes, state)
            self.assertEqual(len(issues), 2)
            self.assertIn("96", issues[0])
            self.assertIn("S02", issues[1])
        with mock.patch.object(RUNNER, "tela_probe_video", return_value=(24, 107, True)):
            self.assertFalse(RUNNER.resume_conflicts(cfg, scenes[:1], state))

    def test_wrong_frame_count_never_replaces_existing_file(self):
        path = self.run_scene("S01", FakeClient())
        old = path.read_bytes()
        budget = {"generation_frames": 107, "generation_fps": 24, "trim_frames": 107}
        with mock.patch.object(RUNNER, "tela_probe_video", return_value=(24, 90, True)):
            with self.assertRaisesRegex(RuntimeError, "未替换"):
                self.run_scene("S01", FakeClient(), force=True, frame_budget=budget)
        self.assertEqual(path.read_bytes(), old)
        self.assertEqual(path.with_suffix(".prev.mp4").read_bytes(), old)
        self.assertEqual(RUNNER.State().data["scene:S01"]["status"], "failed")

    def test_lost_submission_requires_targeted_resume(self):
        RUNNER.State().set("scene:S01", "fp-S01", "submitted", prompt_id="pending")
        client = FakeClient()
        client.reclaim = lambda pid: None
        with self.assertRaisesRegex(RuntimeError, "保留 submitted"):
            self.run_scene("S01", client, protect_existing=True)
        self.assertFalse(client.submitted)
        self.assertEqual(RUNNER.State().data["scene:S01"]["status"], "submitted")
        self.run_scene("S01", client)
        self.assertEqual(len(client.submitted), 1)

    def test_interrupted_submission_reclaims_failed_history(self):
        RUNNER.State().set("scene:S01", "fp-S01", "submitted", prompt_id="dead")
        error = {"status_str": "error", "messages": [["execution_interrupted", {}]]}
        client = FakeClient()
        client.reclaim = lambda pid: {"status": "failed", "error": error}
        with self.assertRaisesRegex(RuntimeError, "引擎侧已失败"):
            self.run_scene("S01", client, protect_existing=True)
        self.assertEqual(client.submitted, [])
        self.assertEqual(RUNNER.State().data["scene:S01"]["status"], "submitted")

        client2 = FakeClient()
        client2.reclaim = client.reclaim
        self.run_scene("S01", client2, retry_failed=True)
        self.assertEqual(len(client2.submitted), 1)
        self.assertEqual(RUNNER.State().data["scene:S01"]["status"], "completed")

    def test_failed_segment_is_not_retried_forever_and_resume_only_runs_it(self):
        c1 = FakeClient()
        self.run_scene("S01", c1)
        self.assertEqual(len(c1.submitted), 1)

        c2 = FakeClient(fail_wait=RuntimeError("CUDA out of memory while allocating latent"))
        with self.assertRaisesRegex(RuntimeError, "out of memory"):
            self.run_scene("S02", c2)
        self.assertEqual(len(c2.submitted), 1)
        self.assertFalse((self.base / "segments/S02.mp4").exists())
        state = RUNNER.State()
        self.assertEqual(state.data["scene:S02"]["status"], "failed")
        self.assertNotIn("output_sha256", state.data["scene:S02"])

        # Agent rerun without --retry-failed: completed S01 is reused, failed S02 refuses blind retry.
        c3 = FakeClient()
        self.run_scene("S01", c3, retry_failed=False)
        self.assertEqual(len(c3.submitted), 0)
        with self.assertRaisesRegex(RuntimeError, "确定性错误"):
            self.run_scene("S02", c3, retry_failed=False)
        self.assertEqual(len(c3.submitted), 0)

        # Explicit --retry-failed submits only the failed segment; repeat is idempotent.
        c4 = FakeClient()
        self.run_scene("S02", c4, retry_failed=True)
        self.assertEqual(len(c4.submitted), 1)
        self.assertTrue((self.base / "segments/S02.mp4").is_file())
        again = FakeClient()
        self.run_scene("S02", again, retry_failed=False)
        self.assertEqual(len(again.submitted), 0)
        task = json.loads(self.task_state.read_text(encoding="utf-8"))
        self.assertEqual(task["segments"]["S02"]["status"], "COMPLETED")

    def test_cancelled_run_keeps_completed_product_and_registers_no_partial_segment(self):
        c = FakeClient()
        self.run_scene("S01", c)
        s01 = self.base / "segments/S01.mp4"
        before = hashlib.sha256(s01.read_bytes()).hexdigest()
        control = self.base / "control.json"
        control.write_text(json.dumps({"action": "stop"}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"H3AV_CONTROL_FILE": str(control)}):
            with self.assertRaises(RUNNER.TaskStopped):
                RUNNER._wait_for_control()
        task = json.loads(self.task_state.read_text(encoding="utf-8"))
        self.assertEqual(task["state"], "stopping")
        self.assertEqual(hashlib.sha256(s01.read_bytes()).hexdigest(), before)
        self.assertFalse((self.base / "segments/S02.mp4").exists())
        self.assertNotIn("S02", task.get("segments", {}))

    def test_truncated_completed_output_is_quarantined_and_not_reused(self):
        c = FakeClient()
        self.run_scene("S01", c)
        target = self.base / "segments/S01.mp4"
        original_sha = RUNNER.State().data["scene:S01"]["output_sha256"]
        target.write_bytes(b"x" * 600)  # >512 bytes but truncated/corrupt
        self.assertNotEqual(hashlib.sha256(target.read_bytes()).hexdigest(), original_sha)

        c2 = FakeClient(fail_download=RuntimeError("decode failed: moov atom not found"))
        with self.assertRaises(RuntimeError):
            self.run_scene("S01", c2, retry_failed=True)
        self.assertEqual(len(c2.submitted), 1, "corrupt product must not be treated as reusable")
        self.assertFalse(target.exists())
        corrupt = self.base / "segments/S01.corrupt.mp4"
        self.assertTrue(corrupt.is_file())
        self.assertEqual(corrupt.read_bytes(), b"x" * 600)
        state = RUNNER.State().data["scene:S01"]
        self.assertEqual(state["status"], "failed")
        self.assertNotIn("output_sha256", state)

        c3 = FakeClient()
        self.run_scene("S01", c3, retry_failed=True)
        self.assertEqual(len(c3.submitted), 1)
        self.assertTrue(target.is_file())
        self.assertEqual(len(target.read_bytes()), len(b"valid-video-" + b"x" * 2048))

    def test_single_changed_segment_reruns_only_itself(self):
        c = FakeClient()
        self.run_scene("S01", c, fp="fpA")
        self.run_scene("S02", c, fp="fpB")
        self.assertEqual(len(c.submitted), 2)
        c2 = FakeClient()
        self.run_scene("S01", c2, fp="fpA")
        self.run_scene("S02", c2, fp="fpB-changed")
        self.assertEqual(len(c2.submitted), 1)
        state = RUNNER.State().data
        self.assertEqual(state["scene:S01"]["fingerprint"], "fpA")
        self.assertEqual(state["scene:S02"]["fingerprint"], "fpB-changed")


if __name__ == "__main__":
    unittest.main()