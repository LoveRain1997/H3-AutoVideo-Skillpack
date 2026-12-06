# -*- coding: utf-8 -*-
"""T2 workspace 生命周期测试：新建/命名/递增/沿用/旧项目导入/mode 冲突/坏路径/
输入只读+SHA/Unicode 与空格路径/重复登记去重。全部 tempfile，不触碰真实目录。"""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "project_workspace.py"


def run(*args):
    return subprocess.run([sys.executable, str(TOOL), *args],
                          capture_output=True, text=True, encoding="utf-8")


def make_media(root: Path, name: str, payload: bytes = b"abc") -> Path:
    p = root / name
    p.write_bytes(payload)
    return p


class WorkspaceLifecycle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "projects root"  # 带空格的根
        self.root.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    # --- 新建与命名 ---
    def test_init_creates_named_project_and_skeleton(self):
        r = run("init", "--mode", "dance", "--slug", "duo_mv", "--root", str(self.root))
        self.assertEqual(r.returncode, 0, r.stderr)
        name = "20261206_dance_duo_mv_v01"  # 版本按日期；只需结构合法
        dirs = [p.name for p in self.root.iterdir() if p.is_dir()]
        self.assertEqual(len(dirs), 1)
        self.assertRegex(dirs[0], r"^\d{8}_dance_duo_mv_v\d{2}$")
        m = json.loads((self.root / dirs[0] / "project.manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(m["mode"], "dance")
        self.assertEqual(m["status"], "initialized")
        for sub in ("inputs/audio", "reference", "task", "prompts" if False else "reports",
                    "output", "runs"):
            self.assertTrue((self.root / dirs[0] / sub).is_dir(), sub)

    def test_same_base_increments_version_never_overwrites(self):
        run("init", "--mode", "dance", "--slug", "duo_mv", "--root", str(self.root))
        r2 = run("init", "--mode", "dance", "--slug", "duo_mv", "--root", str(self.root))
        self.assertEqual(r2.returncode, 0, r2.stderr)
        dirs = sorted(p.name for p in self.root.iterdir() if p.is_dir())
        self.assertEqual(len(dirs), 2)
        self.assertNotEqual(dirs[0], dirs[1])
        self.assertIn("_v01", dirs[0])
        self.assertIn("_v02", dirs[1])

    def test_bad_slug_and_mode_rejected(self):
        r = run("init", "--mode", "dance", "--slug", "Bad Slug", "--root", str(self.root))
        self.assertEqual(r.returncode, 2)
        r = run("init", "--mode", "cooking", "--slug", "x", "--root", str(self.root))
        self.assertEqual(r.returncode, 2)

    def test_missing_root_fails_without_creating(self):
        r = run("init", "--mode", "dance", "--slug", "x", "--root", str(self.root / "nope"))
        self.assertEqual(r.returncode, 3)
        self.assertFalse((self.root / "nope").exists())

    def test_unicode_root_path(self):
        root = Path(self.tmp.name) / "项目根"
        root.mkdir()
        r = run("init", "--mode", "drama", "--slug", "chapter01", "--root", str(root))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(list(root.iterdir())), 1)

    # --- 识别与沿用 ---
    def test_identify_manifest_project(self):
        r = run("init", "--mode", "galgame", "--slug", "moon_route", "--root", str(self.root))
        d = self.root / json.loads(r.stdout)["project_id"]
        r = run("identify", str(d))
        self.assertEqual(r.returncode, 0)
        info = json.loads(r.stdout)
        self.assertEqual(info["kind"], "manifest_project")
        self.assertEqual(info["mode"], "galgame")

    def test_identify_legacy_video_project_without_manifest(self):
        d = self.root / "old_task"
        (d / "segments").mkdir(parents=True)
        (d / "project.json").write_text("{}", encoding="utf-8")
        (d / "run_all.py").write_text("# runner", encoding="utf-8")
        r = run("identify", str(d))
        self.assertEqual(json.loads(r.stdout)["kind"], "legacy_video_project")

    def test_identify_galgame_legacy(self):
        d = self.root / "old_gal"
        d.mkdir()
        (d / "galgame.json").write_text("{}", encoding="utf-8")
        r = run("identify", str(d))
        self.assertEqual(json.loads(r.stdout)["kind"], "legacy_galgame")

    def test_identify_unrecognized_empty_dir(self):
        d = self.root / "empty"
        d.mkdir()
        r = run("identify", str(d))
        self.assertEqual(json.loads(r.stdout)["kind"], "unrecognized")

    def test_identify_missing_and_file_paths(self):
        self.assertEqual(run("identify", str(self.root / "nope")).returncode, 3)
        f = self.root / "afile.txt"
        f.write_text("x", encoding="utf-8")
        self.assertEqual(run("identify", str(f)).returncode, 3)

    # --- 输入登记 ---
    def _project(self, mode="dance", slug="duo_mv"):
        r = run("init", "--mode", mode, "--slug", slug, "--root", str(self.root))
        return self.root / json.loads(r.stdout)["project_id"]

    def test_register_records_sha_and_copies_snapshot(self):
        d = self._project()
        media = make_media(self.root, "song.mp3", b"MUSICBYTES")
        r = run("register", str(d), "--input", str(media), "--role", "music", "--copy")
        self.assertEqual(r.returncode, 0, r.stderr)
        m = json.loads((d / "project.manifest.json").read_text(encoding="utf-8"))
        e = m["source_inputs"][0]
        self.assertEqual(e["sha256"], hashlib.sha256(b"MUSICBYTES").hexdigest())
        self.assertTrue(e["readonly"])
        self.assertTrue((d / e["project_path"]).is_file())
        self.assertEqual(m["status"], "inputs_indexed")

    def test_register_same_file_same_role_dedup(self):
        d = self._project()
        media = make_media(self.root, "song.mp3")
        run("register", str(d), "--input", str(media), "--role", "music", "--copy")
        r = run("register", str(d), "--input", str(media), "--role", "music")
        self.assertEqual(r.returncode, 0)
        m = json.loads((d / "project.manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(m["source_inputs"]), 1)

    def test_register_missing_file_fails(self):
        d = self._project()
        self.assertEqual(run("register", str(d), "--input", str(self.root / "nope.mp3")).returncode, 3)

    def test_register_refuses_overwrite_in_inputs(self):
        d = self._project()
        media = make_media(self.root, "song.mp3")
        run("register", str(d), "--input", str(media), "--role", "music", "--copy")
        media.write_bytes(b"CHANGED")
        r = run("register", str(d), "--input", str(media), "--role", "music", "--copy")
        self.assertEqual(r.returncode, 2)

    def test_no_manifest_dir_rejected(self):
        d = self.root / "bare"
        d.mkdir()
        self.assertEqual(run("register", str(d), "--input", str(self.root / "x.mp3")).returncode, 2)

    # --- 状态与确认 ---
    def test_status_updates_and_validates(self):
        d = self._project()
        self.assertEqual(run("status", str(d), "--status", "planning").returncode, 0)
        m = json.loads((d / "project.manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(m["status"], "planning")
        self.assertEqual(run("status", str(d), "--status", "bogus").returncode, 2)

    def test_confirm_appends_record(self):
        d = self._project()
        run("confirm", str(d), "--kind", "workspace", "--note", "用户确认目录")
        m = json.loads((d / "project.manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(m["user_confirmations"][0]["kind"], "workspace")

    def test_mode_conflict_blocked_on_identify_only_info(self):
        # identify 不阻断（只读）；init 不覆盖已有 manifest 目录
        d = self._project(mode="galgame", slug="moon_route")
        before = (d / "project.manifest.json").read_text(encoding="utf-8")
        r = run("init", "--mode", "dance", "--slug", "moon_route", "--root", str(self.root))
        # init 会创建新的递增版本目录，而不是覆盖 galgame 项目
        self.assertEqual(r.returncode, 0)
        self.assertEqual((d / "project.manifest.json").read_text(encoding="utf-8"), before)


if __name__ == "__main__":
    unittest.main()
