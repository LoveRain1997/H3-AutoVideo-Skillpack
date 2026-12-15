"""Launcher entry selection and engine-lock display.

The launcher used to list every ``project*.json`` (including the package
manifest) and validate ``project.json`` before showing the file menu.  These
tests pin the two user-visible failures from the WorkBuddy report:

- ``project.manifest.json`` is never offered as a project config;
- an invalid/stale default does not block a valid ``project.tela.json``;
- the engine lock is a human state line, with raw fields only under --verbose.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LAUNCHER = REPO / "templates" / "start_gen.ps1"
PWSH = shutil.which("pwsh") or shutil.which("powershell")


def write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


@unittest.skipUnless(PWSH, "PowerShell is required for launcher tests")
class StartGenSelectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3start_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copy2(LAUNCHER, self.root / "start_gen.ps1")

    def run_launcher(self, *extra):
        return subprocess.run(
            [PWSH, "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", str(self.root / "start_gen.ps1"), *extra],
            cwd=str(self.root), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=60)

    def tela_project(self) -> dict:
        return {
            "engine": "tela",
            "engine_lock": {"locked": True, "selected_by": "explicit",
                            "selected_at": "2026-12-13T14:14:39+08:00"},
            "engine_route": {"source": "explicit"},
            "scenes": [],
        }

    def test_preview_uses_selected_config_without_launching(self):
        write_json(self.root / "project.json", {"engine": "comfyui"})
        view = self.tela_project()
        view["output"] = {"megapixels": 1.2}
        write_json(self.root / "project.test.json", view)
        marker = self.root / "entered"
        (self.root / "run_all.py").write_text("from pathlib import Path\nPath('entered').touch()",
                                               encoding="utf8")
        result = self.run_launcher("--preview", "--config=project.test.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("project.test.json", result.stdout)
        self.assertIn("1.2", result.stdout)
        self.assertFalse(marker.exists())
        self.assertFalse((self.root / "generation-profile.json").exists())

    def test_preview_includes_command_line_overrides(self):
        import os
        from unittest.mock import patch

        view = self.tela_project()
        view["scenes"] = [{"id": "S01"}, {"id": "S02"}]
        write_json(self.root / "project.json", view)
        with patch.dict(os.environ, H3_SKILLPACK_ROOT=str(REPO)):
            result = self.run_launcher("--preview", "--segments=S02", "--megapixels", "1.5")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("megapixels=1.5（cli）", result.stdout)
        self.assertIn("段范围 S02", result.stdout)
        self.assertNotIn("S01", result.stdout)

    def test_managed_project_stops_before_engine_lookup(self):
        import os
        from unittest.mock import patch

        write_json(self.root / "project.json", dict(self.tela_project(), mode="dance"))
        write_json(self.root / "project.manifest.json", {"mode": "dance"})
        with patch.dict(os.environ, H3_SKILLPACK_ROOT=str(REPO), TELA_BIN="missing-test-engine"):
            result = self.run_launcher("--silent")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("E_READING_RECEIPT_MISSING", result.stdout)

    def test_manifest_is_not_a_project_config(self):
        write_json(self.root / "project.manifest.json", {"files": []})
        write_json(self.root / "project.tela.json", self.tela_project())
        r = self.run_launcher("--silent")
        out = (r.stdout or "") + (r.stderr or "")
        self.assertIn("引擎：tela（已锁定｜用户显式指定）", out)
        self.assertNotIn("project.manifest.json", out)

    def test_valid_view_is_chosen_before_invalid_default_exits(self):
        write_json(self.root / "project.json", {"engine": "auto", "scenes": []})
        write_json(self.root / "project.tela.json", self.tela_project())
        r = self.run_launcher("--silent")
        out = (r.stdout or "") + (r.stderr or "")
        self.assertIn("引擎：tela（已锁定｜用户显式指定）", out)
        self.assertNotIn("engine 为空或 auto", out)

    def test_raw_lock_fields_only_under_verbose(self):
        write_json(self.root / "project.json", self.tela_project())
        plain = self.run_launcher("--silent")
        plain_out = (plain.stdout or "") + (plain.stderr or "")
        self.assertNotIn("selected_by=", plain_out)
        verbose = self.run_launcher("--silent", "--verbose")
        verbose_out = (verbose.stdout or "") + (verbose.stderr or "")
        self.assertIn("selected_by=explicit", verbose_out)
        self.assertIn("selected_at=2026-12-13T14:14:39+08:00", verbose_out)


if __name__ == "__main__":
    unittest.main()
