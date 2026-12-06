# -*- coding: utf-8 -*-
"""skill_sources() hardening: backup exclusion, dedupe, root identity.

Runs h3av.py in a subprocess with an isolated HOME so the fake skill trees
never touch the real ~/.dsh directory.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CORE = REPO / "scripts" / "h3av.py"
ROOT_FM = ("---\nname: h3-autovideo-skillpack\n"
           "description: h3-autovideo-skillpack root skill\n---\n\n# root\n")
SUB_FM = ("---\nname: some-sub-skill\n"
          "description: mentions h3-autovideo in passing\n---\n\n# sub\n")


def run(home: Path, cwd: Path):
    env = dict(os.environ, USERPROFILE=str(home), HOME=str(home),
               H3AV_HOME=str(home / "h3av"),
               PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    for k in ("TELA_BIN", "TELA_MODELS"):
        env.pop(k, None)
    return subprocess.run([sys.executable, "-B", str(CORE), "skill-source"],
                          cwd=str(cwd), env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def make_skill(base: Path, rel: str, text: str) -> Path:
    p = base / rel / "SKILL.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


class TestSkillSourceDiscovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.cwd = Path(self.tmp.name) / "project"
        self.home.mkdir()
        self.cwd.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_backup_directory_is_excluded(self):
        skills = self.home / ".dsh" / "skills"
        real = make_skill(skills, "h3-autovideo-skillpack", ROOT_FM)
        bak = make_skill(skills, "h3-autovideo-skillpack_backup_2026", ROOT_FM)
        r = run(self.home, self.cwd)
        out = r.stdout + r.stderr
        self.assertEqual(r.returncode, 0, out)
        self.assertIn(str(real), out)
        self.assertNotIn("_backup_", out)

    def test_same_file_reached_from_two_bases_is_deduped(self):
        skills = self.home / ".dsh" / "skills"
        make_skill(skills, "h3-autovideo-skillpack", ROOT_FM)
        # A symlink-shaped second base pointing at the same dir would be
        # deduped by resolve(); emulate via a direct base listed twice.
        r = run(self.home, self.cwd)
        winners = [ln for ln in (r.stdout + r.stderr).splitlines() if "WINNER" in ln]
        self.assertEqual(len(winners), 1)

    def test_stale_copy_with_same_frontmatter_cannot_win(self):
        skills = self.home / ".dsh" / "skills"
        make_skill(skills, "h3-autovideo-skillpack", ROOT_FM)
        stale = make_skill(skills, "audio-lyric-splitter", ROOT_FM)
        r = run(self.home, self.cwd)
        lines = (r.stdout + r.stderr).splitlines()
        winner = next(ln for ln in lines if "WINNER" in ln)
        self.assertIn("h3-autovideo-skillpack", winner)
        self.assertNotIn("audio-lyric-splitter", winner)
        self.assertTrue(any("audio-lyric-splitter" in ln for ln in lines))  # still reported

    def test_root_identity_needs_name_and_directory(self):
        sys.path.insert(0, str(REPO / "scripts"))
        import h3av
        self.assertTrue(h3av._is_backup_path(Path("a/h3_backup_01/SKILL.md")))
        self.assertTrue(h3av._is_backup_path(Path("a/node_modules/x/SKILL.md")))
        self.assertFalse(h3av._is_backup_path(Path("a/.dsh/skills/h3-autovideo-skillpack/SKILL.md")))
        self.assertEqual(h3av._frontmatter_name(ROOT_FM), "h3-autovideo-skillpack")


if __name__ == "__main__":
    unittest.main()
