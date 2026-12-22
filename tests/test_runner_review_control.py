# -*- coding: utf-8 -*-
"""Runner execution boundary, config identity, review migration and incremental cycle."""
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
    def test_no_shared_execution_cache(self):
        tools = Path(__file__).resolve().parents[1] / "tools"
        self.assertFalse((tools / ("execution" + "_context.py")).exists())

    def test_next_is_read_only_and_matches_cli(self):
        import project_cli
        import hashlib
        for route in ("dance", "drama", "motion_transfer", "galgame"):
            with self.subTest(route=route), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                write_json(root / "project.manifest.json", {"mode": route, "delivery_scope": "design_only"})

                def snapshot():
                    return {p: (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest()
                                if p.is_file() else None) for p in root.rglob("*")}

                before = snapshot()
                expected = project_cli.next_action(root, brief=True)
                raw = subprocess.check_output([sys.executable, "-X", "utf8", "-B", str(REPO / "scripts/h3av.py"),
                                               "task", "next", td, "--json", "--brief"])
                self.assertEqual(expected, json.loads(raw))
                project_cli.next_action(root)
                self.assertEqual(before, snapshot())

    def test_advance_compile_count_by_scope(self):
        import artifact_compiler as ac
        import project_cli
        from unittest.mock import Mock
        for scope, count in (("design_only", 0), ("prompts", 1)):
            with self.subTest(scope=scope), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                from test_execution_efficiency import scaffold_dance_project
                scaffold_dance_project(root)
                write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": scope})
                compute = Mock(return_value=("BLOCKED", [{"code": "TEST_STOP"}], {}))
                with patch.dict(ac.COMPUTERS, {"dance": compute}), patch("gate._gate_reading_check", return_value=[]), \
                        patch("gate.check_stage", return_value={"status": "PASS"}):
                    doc = project_cli.advance_stage(root)
                self.assertEqual(compute.call_count, count, doc)

    def test_adjacent_scopes_share_contract_only_within_walk(self):
        import gate
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            recorded = []

            def evaluate(*args, **kwargs):
                kwargs["on_record"](recorded.append)
                return "PASS", [], [], {}

            with patch.object(gate, "_gate_contract_check", side_effect=evaluate) as check, \
                    patch.object(gate, "_gate_reading_check", return_value=[]) as read, \
                    patch.object(gate, "_gate_format_check", return_value=("PASS", [], [])), \
                    patch.object(gate, "_gate_scaffold_check", return_value=("PASS", [], [])):
                results = list(gate.build_and_preflight(root, "dance", False, "full_music_mv"))
                self.assertEqual([r["stage"] for r in results], ["build", "preflight"])
                self.assertEqual(recorded, ["preflight"])
                self.assertEqual(check.call_count, 1)
                self.assertEqual(read.call_count, 2)

    def test_audit_uses_one_prompt_digest(self):
        import check_deliverables as cd
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = root / "task/prompt-audit.md"
            path.parent.mkdir()
            path.write_text("NOT_RUN", encoding="utf-8")
            with patch.object(cd, "prompt_set_digest", wraps=cd.prompt_set_digest) as digest, \
                    patch.object(cd, "audit_basis", wraps=cd.audit_basis) as basis:
                res = cd.Result()
                cd._check_prompt_audit(path, res, root=root, route="dance")
                basis.assert_called_once()
                digest.assert_called_once()
                self.assertTrue(res.errors)
                self.assertNotIn("E_PROMPT_AUDIT_BASIS_UNAVAILABLE", [e["code"] for e in res.errors])

    def test_review_projection_and_effective_tela_model(self):
        import check_deliverables as cd
        import effective_job as ej
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            task = root / "task"
            source = root / "sample.dat"
            source.write_bytes(b"source")
            write_json(task / "reference-map.json", {"references": [{"file": "./sample.dat", "role": "A"}]})
            write_json(task / "creative_context.json", {"execution": {"engine_locked": False}})
            graph = {"1": {"inputs": {"checkpoint": "nvfp4", "quant": "dit=nvfp4a8"}}}
            job = {"observed_model": ej.tela_model(graph), "render_strategy": "single_pass"}
            def snapshot():
                write_json(task / "capability-discovery.json", {"mode": "dance", "jobs": {"S": job}})
                return cd.audit_basis(root, "dance")
            a = snapshot()
            write_json(task / "segment-plan.json", {"frames": 311})
            write_json(task / "creative_context.json", {"execution": {"engine_locked": True}})
            write_json(task / "reference-map.json", {"references": [{"role": "A", "file": "sample.dat"}]})
            b = snapshot()
            self.assertEqual(a["basis_sha256"], b["basis_sha256"])
            self.assertNotEqual(a["basis_components"]["execution_basis"], b["basis_components"]["execution_basis"])
            write_json(task / "reference-map.json", {"references": [{"file": "sample.dat", "role": "B"}]})
            c = snapshot()
            self.assertNotEqual(b["basis_sha256"], c["basis_sha256"])
            job["render_strategy"] = "windowed_long_video"
            d = snapshot()
            self.assertNotEqual(c["basis_components"]["prompt_basis"], d["basis_components"]["prompt_basis"])
            graph["1"]["inputs"]["checkpoint"] = "int8"
            self.assertTrue(ej.tela_profile_errors({"model": job["observed_model"]}, graph))
            job["observed_model"] = ej.tela_model(graph)
            self.assertNotEqual(d["basis_sha256"], snapshot()["basis_sha256"])

    def test_all_diagnostics_are_read_only_and_scoped(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_json(root / "project.manifest.json", {"mode": "dance", "delivery_scope": "prompts"})
            write_json(root / "task/dance-composition.json", {"segments": "bad"})
            before = sorted(root.rglob("*"))
            proc = subprocess.run([sys.executable, "-X", "utf8", "-B", str(REPO / "scripts/h3av.py"),
                                   "check", "--stage", "all", "--project", td, "--json"], capture_output=True)
            doc = json.loads(proc.stdout)
            self.assertEqual(proc.returncode, 1, doc)
            self.assertEqual(sorted(root.rglob("*")), before)
            self.assertEqual(set(doc["stages"]), {"design", "prompts"})
            errors = [i for i in doc["issues"] if i["code"] == "E_SCHEMA_INVALID"]
            self.assertGreater(len(errors), 1)
            self.assertTrue(any(i.get("actual_type") == "string" and i.get("expected_type") == "array"
                                and i.get("field_path") == "$.segments" for i in errors), errors)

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

    def test_compile_rechecks_inputs_without_rewriting_outputs(self):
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
                first = ac.compile_target(root, "dance")
                second = ac.compile_target(root, "dance")
            self.assertEqual(first["status"], "COMPILED", first)
            self.assertEqual(second["status"], "UNCHANGED", second)
            self.assertEqual(calls["n"], 2)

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