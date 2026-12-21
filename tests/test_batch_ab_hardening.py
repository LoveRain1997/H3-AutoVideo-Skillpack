# -*- coding: utf-8 -*-
"""Regressions for Batch A (execution boundary) and Batch B (incremental cycle)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))

import execution_context as ec  # noqa: E402
import gen_build_config as gbc  # noqa: E402
import review_coverage as rc  # noqa: E402
import runtime_paths as rp  # noqa: E402
import h3av  # noqa: E402


def write_json(path: Path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


class RunnerBoundaryTests(unittest.TestCase):
    def test_internal_marker_only_skips_recursive_preflight_for_check(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            project = tmp / "proj"
            project.mkdir()
            write_json(project / "project.manifest.json", {"mode": "dance", "delivery_scope": "prompts"})
            shutil.copyfile(REPO / "runner/run_all.py", project / "run_all.py")
            fake = tmp / "skillpack"
            (fake / "runner").mkdir(parents=True)
            (fake / "scripts").mkdir(parents=True)
            shutil.copyfile(REPO / "runner/run_all.py", fake / "runner/run_all.py")
            marker = tmp / "h3av-called.txt"
            (fake / "scripts/h3av.py").write_text(
                "import pathlib, sys\n"
                f"pathlib.Path(r'{marker}').write_text('called', encoding='utf-8')\n"
                "sys.exit(1)\n", encoding="utf-8")
            env = {**os.environ, "H3_SKILLPACK_ROOT": str(fake), "H3AV_PREFLIGHT_TIMEOUT_S": "30"}
            base = [sys.executable, "-X", "utf8", str(project / "run_all.py")]
            internal = subprocess.run(base + ["--_h3av-preflighted", "--check"], cwd=project, env=env,
                                      capture_output=True, text=True, encoding="utf-8", errors="replace",
                                      timeout=60)
            self.assertNotEqual(internal.returncode, 0)
            self.assertFalse(marker.exists(), "CLI-owned internal --check must not call h3av back")
            public = subprocess.run(base + ["--_h3av-preflighted"], cwd=project, env=env,
                                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    timeout=60)
            self.assertNotEqual(public.returncode, 0)
            self.assertTrue(marker.exists(), "marker without --check must still pass through preflight")


class ProcessTreeTests(unittest.TestCase):
    def test_timeout_falls_back_on_invalid_or_nonpositive_values(self):
        for raw in ("bad", "0", "-5", "nan", "inf", ""):
            with patch.dict(os.environ, {"H3AV_PREFLIGHT_TIMEOUT_S": raw}):
                self.assertEqual(rp.preflight_timeout(1800.0), 1800.0, raw)
        with patch.dict(os.environ, {"H3AV_PREFLIGHT_TIMEOUT_S": "2.5"}):
            self.assertEqual(rp.preflight_timeout(1800.0), 2.5)

    @staticmethod
    def _alive(pid: int) -> bool:
        if os.name == "nt":
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
            return str(pid) in out
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def test_preflight_timeout_kills_grandchild_tree(self):
        with tempfile.TemporaryDirectory() as td:
            pidfile = Path(td) / "grandchild.pid"
            script = (
                "import pathlib, subprocess, sys, time\n"
                "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
                "pathlib.Path(sys.argv[1]).write_text(str(p.pid), encoding='utf-8')\n"
                "time.sleep(30)\n"
            )
            with self.assertRaises(subprocess.TimeoutExpired):
                h3av._run_preflight_child(
                    [sys.executable, "-c", script, str(pidfile)],
                    cwd=REPO, env=os.environ.copy(), timeout=2)
            self.assertTrue(pidfile.is_file())
            pid = int(pidfile.read_text(encoding="utf-8"))
            try:
                deadline = time.time() + 5
                while self._alive(pid) and time.time() < deadline:
                    time.sleep(0.1)
                self.assertFalse(self._alive(pid), f"grandchild {pid} survived process-tree cleanup")
            finally:
                if self._alive(pid):
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
                    else:
                        os.kill(pid, 9)


class ConfigIdentityTests(unittest.TestCase):
    def test_stable_project_id_outweighs_directory_name_and_display_name(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "renamed-dir"
            root.mkdir()
            manifest = {"project_id": "20261221_dance_x_v01", "display_name": "新标题"}
            cfg = {"name": "旧标题"}
            same = {"project_id": "20261221_dance_x_v01", "project": str(Path(td) / "old-dir")}
            identity, foreign, _ = gbc.resolve_config_identity(root, cfg, manifest, same)
            self.assertEqual(identity, "20261221_dance_x_v01")
            self.assertFalse(foreign)
            other = {"project_id": "20261221_dance_other_v01", "project": str(Path(td) / "old-dir")}
            identity, foreign, reason = gbc.resolve_config_identity(root, cfg, manifest, other)
            self.assertEqual(identity, "20261221_dance_x_v01")
            self.assertTrue(foreign)
            self.assertIn("project_id", reason)

    def test_foreign_sanitize_keeps_explicit_params_but_drops_path_bindings(self):
        cfg = {
            "name": "旧工程", "mode": "dance", "engine": "comfyui",
            "copy": ["assets/cuts/old.mp3"],
            "scenes": {"overrides": {
                "SEG01": {"audio_file": "assets/cuts/old.mp3",
                          "ref_files": ["reference/old.png"],
                          "audio_driver_file": "assets/cuts/old_driver.wav",
                          "fps": 24},
                "SEG02": {"video_ref": "reference/old.mp4"},
            }},
        }
        trace = {"derived_overrides": {"SEG01": {"audio_file": "assets/cuts/old.mp3"}}}
        gbc.sanitize_foreign_config(cfg, trace)
        self.assertEqual(cfg["scenes"]["overrides"], {"SEG01": {"fps": 24}})
        self.assertNotIn("copy", cfg)
        self.assertEqual(cfg["mode"], "dance")
        self.assertEqual(cfg["engine"], "comfyui")

    def test_trace_identity_keeps_renamed_project_ownership(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "new-name"
            root.mkdir()
            write_json(root / "project.manifest.json", {"project_id": "stable-1"})
            write_json(root / "task/build-config.source.json", {
                "project": str(Path(td) / "old-name"), "project_id": "stable-1",
                "derived_overrides": {}})
            cfg = {"scenes": {"overrides": {}}}
            gbc.refresh_segment_overrides(root, cfg, [{"id": "SEG01", "audio_file": "a.wav"}], "segment_plan")
            self.assertEqual(cfg["scenes"]["overrides"]["SEG01"]["audio_file"], "a.wav")


class ReviewMigrationTests(unittest.TestCase):
    def test_mechanical_change_does_not_hide_unclassified_basis_change(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "task").mkdir()
            audit = root / "task/prompt-audit.md"
            audit.write_text(
                "# 提示词审核\n审计依据 SHA256：b1\n审计对象 SHA256：p1\n"
                "设计依据 SHA256：d1\n审核规则 SHA256：r1\n请求包格式 SHA256：f1\n## G1\n",
                encoding="utf-8")
            basis = {"route": "dance", "basis_sha256": "b2", "prompt_sha256": "p1",
                     "basis_components": {"design_sha256": "d1", "review_rules_sha256": "r1",
                                          "request_format_sha256": "f2"}}
            decision = rc.migration_decision(root, basis)
            self.assertEqual(decision["status"], "REVIEW_REQUIRED")
            self.assertIn("request_format_changed", decision["mechanical"])
            self.assertIn("unclassified_basis_change", decision["semantic"])


class IncrementalCycleTests(unittest.TestCase):
    def test_execution_context_reuses_reads_and_invalidates_on_edit(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.txt"
            path.write_bytes(b"one")
            with ec.activate() as ctx:
                self.assertEqual(ec.read_bytes(path), b"one")
                self.assertEqual(ec.read_bytes(path), b"one")
                self.assertEqual(ctx.files_read, 1)
                self.assertEqual(ctx.reused_reads, 1)
                time.sleep(0.01)
                path.write_bytes(b"two")
                self.assertEqual(ec.read_bytes(path), b"two")
                self.assertEqual(ctx.files_read, 2)

    def test_atomic_write_if_changed_noop_and_replace(self):
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "out.md"
            self.assertTrue(rp.atomic_write_if_changed(target, "abc"))
            mtime = target.stat().st_mtime_ns
            with patch("os.replace", side_effect=AssertionError("same bytes must not replace")):
                self.assertFalse(rp.atomic_write_if_changed(target, "abc"))
            self.assertEqual(target.stat().st_mtime_ns, mtime)
            self.assertTrue(rp.atomic_write_if_changed(target, "changed"))
            self.assertEqual(target.read_text(encoding="utf-8"), "changed")

    def test_compile_reuses_input_reads_within_one_cycle(self):
        from test_execution_efficiency import scaffold_dance_project
        import artifact_compiler as ac
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            scaffold_dance_project(root)
            (root / "task/audio").mkdir(parents=True)
            (root / "task/audio/seg01.mp3").write_bytes(b"a1")
            (root / "task/seg02.mp3").write_bytes(b"a2")
            write_json(root / "task/cuts_manifest.json", {"segments": [
                {"audio_file": "task/audio/seg01.mp3"}, {"file": "seg02.mp3"}]})
            calls = {"n": 0}
            real_compute = ac._compute_dance

            def counted(r):
                calls["n"] += 1
                return real_compute(r)

            with patch.dict(ac.COMPUTERS, {"dance": counted}):
                with ec.activate() as ctx:
                    first = ac.compile_target(root, "dance")
                    second = ac.compile_target(root, "dance")
            self.assertEqual(first["status"], "COMPILED", first)
            self.assertEqual(second["status"], "UNCHANGED", second)
            self.assertEqual(calls["n"], 1, "unchanged inputs must reuse the same-cycle compiled result")
            self.assertGreater(ctx.reused_reads, 0)

    def test_galgame_until_final_passes_argparse_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_json(root / "project.manifest.json", {"mode": "galgame", "delivery_scope": "design_only"})
            env = {**os.environ, "H3AV_HOME": str(root / "home")}
            proc = subprocess.run([sys.executable, "-X", "utf8", str(REPO / "scripts/h3av.py"),
                                   "task", "advance", str(root), "--until", "final", "--json"],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  env=env, timeout=120)
            self.assertNotIn("invalid choice", proc.stderr)
            doc = json.loads(proc.stdout)
            self.assertEqual(doc.get("route"), "galgame")
            self.assertEqual(doc.get("action"), "REPAIR")


if __name__ == "__main__":
    unittest.main()