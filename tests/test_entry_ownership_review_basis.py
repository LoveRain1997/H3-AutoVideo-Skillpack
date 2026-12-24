# -*- coding: utf-8 -*-
"""Entry ownership and canonical review-basis contracts."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "scripts"))

import review_coverage as rc  # noqa: E402
import h3av  # noqa: E402


def _load_runner():
    spec = importlib.util.spec_from_file_location("runner_run_all_audit_test", REPO / "runner/run_all.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class EntryOwnershipTests(unittest.TestCase):
    def test_internal_flag_skips_reverse_cli_but_public_runner_still_preflights(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            project = tmp / "proj"
            project.mkdir()
            (project / "project.manifest.json").write_text(
                json.dumps({"mode": "dance", "delivery_scope": "prompts"}), encoding="utf-8")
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
            self.assertFalse(marker.exists(), "CLI-owned internal Runner must not call h3av back")
            public = subprocess.run(base + ["--check"], cwd=project, env=env,
                                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    timeout=60)
            self.assertNotEqual(public.returncode, 0)
            self.assertTrue(marker.exists(), "direct Runner launch must still pass through control preflight")

    def test_preflight_child_timeout_cleans_up(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            h3av._run_preflight_child(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                cwd=REPO, env=os.environ.copy(), timeout=1)


class MusicMasterStaticTests(unittest.TestCase):
    def test_master_problems_are_reported_before_rendering(self):
        runner = _load_runner()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "assets/audio").mkdir(parents=True)
            (root / "assets/cuts").mkdir(parents=True)
            src = root / "assets/audio/source.wav"
            src.write_bytes(b"music-source")
            cut = root / "assets/cuts/c1.wav"
            cut.write_bytes(b"cut")
            sha = hashlib.sha256(src.read_bytes()).hexdigest()
            scenes = [{"id": "S01", "audio_file": "assets/cuts/c1.wav", "seconds": 2.0}]
            manifest = root / "task/cuts_manifest.json"
            manifest.parent.mkdir(parents=True)
            old_base = runner.BASE
            runner.BASE = root
            try:
                def write_manifest(meta_source="assets/audio/source.wav", source_sha=sha,
                                   cuts=None, seconds=2.0):
                    scenes[0]["seconds"] = seconds
                    doc = {"meta": {"source": meta_source, "source_sha256": source_sha},
                           "segments": cuts if cuts is not None else [{
                               "file": "assets/cuts/c1.wav", "start": 0, "end": 2.0,
                               "mix_cut_key": [sha, "mix"]}]}
                    manifest.write_text(json.dumps(doc), encoding="utf-8")
                write_manifest()
                problems, spans, source = runner.music_master_static_problems(scenes)
                self.assertEqual(problems, [])
                self.assertEqual(spans, [(0.0, 2.0)])
                self.assertEqual(source, src)

                write_manifest(meta_source="assets/audio/missing.wav")
                self.assertTrue(any(p.startswith("E_MASTER_SOURCE_MISSING") for p in
                                    runner.music_master_static_problems(scenes)[0]))

                write_manifest(source_sha="0" * 64)
                self.assertTrue(any(p.startswith("E_MASTER_SOURCE_HASH_MISMATCH") for p in
                                    runner.music_master_static_problems(scenes)[0]))

                write_manifest(cuts=[{"file": "assets/cuts/other.wav", "start": 0, "end": 2.0}])
                self.assertTrue(any(p.startswith("E_MASTER_CUT_BINDING") for p in
                                    runner.music_master_static_problems(scenes)[0]))

                write_manifest(seconds=3.0)
                self.assertTrue(any(p.startswith("E_MASTER_CUT_DURATION") for p in
                                    runner.music_master_static_problems(scenes)[0]))
            finally:
                runner.BASE = old_base


class ReviewBasisCanonicalTests(unittest.TestCase):
    def test_json_reformat_keeps_review_target_hash_but_semantic_change_does_not(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "task/galgame/story-master.json"
            target.parent.mkdir(parents=True)
            target.write_text('{"b": [2, 3], "a": 1}', encoding="utf-8")
            before = rc.targets(root, "galgame")
            target.write_text('{\n  "a": 1,\n  "b": [\n    2,\n    3\n  ]\n}\n', encoding="utf-8")
            self.assertEqual(rc.targets(root, "galgame"), before)
            target.write_text('{"a": 2, "b": [2, 3]}', encoding="utf-8")
            self.assertNotEqual(rc.targets(root, "galgame"), before)

if __name__ == "__main__":
    unittest.main()
