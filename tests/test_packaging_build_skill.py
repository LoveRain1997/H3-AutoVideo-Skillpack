# -*- coding: utf-8 -*-
"""Release packaging tests for packaging/build_skill.py."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
PACKAGING = REPO / "packaging"
sys.path.insert(0, str(PACKAGING))
import build_skill  # noqa: E402
sys.path.pop(0)


class TestBuildSkillRelease(unittest.TestCase):
    def test_stage_and_reject_incomplete_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            root.mkdir()

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root)

            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Release Test")
            for name in build_skill.REQUIRED:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture\n")
            (root / "VERSION.json").write_text('{"package_version":"1.0.0"}')
            (root / "dev.txt").write_text("development only")
            (root / "PACKAGE_MANIFEST.json").write_text("{}")
            git("add", ".")
            git("commit", "-qm", "fixture")
            commit = git("rev-parse", "HEAD").decode().strip()
            decisions = {"commit": commit, "include": sorted(build_skill.REQUIRED),
                         "exclude": {"dev.txt": "development fixture"}}
            with patch.object(build_skill, "ROOT", root):
                output = base / "release"
                result = build_skill.build("HEAD", decisions, output)
                self.assertEqual(result["status"], "STAGED_NOT_ACCEPTED")
                self.assertFalse((output / "dev.txt").exists())
                manifest = json.loads((output / "PACKAGE_MANIFEST.json").read_text())
                self.assertEqual(manifest["file_count"], len(build_skill.REQUIRED))
                for row in manifest["files"]:
                    data = (output / row["path"]).read_bytes().replace(b"\r\n", b"\n")
                    self.assertEqual(row["sha256"], hashlib.sha256(data).hexdigest())
                with self.assertRaises(ValueError):
                    build_skill.build("HEAD", decisions, output)
                with self.assertRaises(ValueError):
                    build_skill.build("HEAD", dict(decisions, exclude={}), base / "bad")
                with self.assertRaises(ValueError):
                    build_skill.build("HEAD", dict(decisions, commit="wrong"), base / "bad")


if __name__ == "__main__":
    unittest.main()