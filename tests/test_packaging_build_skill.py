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

# 测试夹具在运行时拼接，避免扫描器在测试源码自身命中这些形态。
FAKE_TOKEN = "sk" + "-" + "Q" * 24
FAKE_USER_PATH = "C" + ":" + "\\" + "Users" + "\\" + "somebody" + "\\proj\\a.py"
FAKE_WORKSPACE = "D:/" + "Studio" + "Projects" + "/demo/a.py"


def _fixture(root: Path, extra_files=None):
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
    for name, text in (extra_files or {"dev.txt": "development only"}).items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (root / "PACKAGE_MANIFEST.json").write_text("{}")
    git("add", ".")
    git("commit", "-qm", "fixture")
    return git


def _decisions(git, extra_names=()):
    commit = git("rev-parse", "HEAD").decode().strip()
    include = sorted(build_skill.REQUIRED) + sorted(extra_names)
    tracked = git("ls-files").decode().splitlines()
    exclude = {p: "not released in this fixture"
               for p in tracked if p not in set(include) | {"PACKAGE_MANIFEST.json"}}
    return {"commit": commit, "include": include, "exclude": exclude}


class TestBuildSkillRelease(unittest.TestCase):
    def test_stage_and_reject_incomplete_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            root.mkdir()
            git = _fixture(root)
            decisions = json.loads(json.dumps(_decisions(git)))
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

    def test_scan_rejects_leaked_credentials_and_private_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            root.mkdir()
            token_line = "token" + " = '" + FAKE_TOKEN + "'"
            leaked = "\n".join(["ok line", token_line, FAKE_USER_PATH, FAKE_WORKSPACE])
            git = _fixture(root, {"leak.txt": leaked})
            decisions = _decisions(git, extra_names=["leak.txt"])
            with patch.object(build_skill, "ROOT", root):
                with self.assertRaises(ValueError) as ctx:
                    build_skill.build("HEAD", decisions, base / "release")
            message = str(ctx.exception)
            self.assertIn("leak.txt:2", message)
            self.assertIn("leak.txt:3", message)
            self.assertIn("leak.txt:4", message)
            self.assertNotIn(FAKE_TOKEN, message)      # 不回显完整凭证
            self.assertFalse((base / "release").exists())

    def test_scan_allows_examples_models_and_hardware_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            root.mkdir()
            benign = "\n".join([
                "python tools/setup_comfyui.py plan --root D:\\ComfyUI_windows_portable",
                "python scripts/h3av.py upscale --input E:/work/proj/a.mp4",
                "服务默认 http://127.0.0.1:8188，示例 http://192.168.0.2:8188",
                "实测 RTX 5080 16GB / 1.0MP / 736x1344 / 328 帧峰值 14.99GB",
                r'字体回退 r"C:\Windows\Fonts\msyhbd.ttc" 与 /Users/你/ComfyUI/models',
                "sk- 只是说明里的前缀，不是凭证",
            ])
            git = _fixture(root, {"guide.md": benign})
            decisions = _decisions(git, extra_names=["guide.md"])
            with patch.object(build_skill, "ROOT", root):
                result = build_skill.build("HEAD", decisions, base / "release")
            self.assertEqual(result["status"], "STAGED_NOT_ACCEPTED")
            self.assertEqual(build_skill.scan_release({"guide.md": benign.encode()}), [])

    def test_scan_rejects_local_runtime_state_paths(self):
        issues = build_skill.scan_release({"out/run.log": b"log\n", "tmp_probe.json": b"{}\n",
                                           "__pycache__/a.pyc": b"\0\1\2"})
        self.assertEqual(len(issues), 3)
        self.assertTrue(all("[本地状态]" in i for i in issues))
        self.assertEqual(build_skill.scan_release({"tools/a.py": b"print('ok')\n"}), [])


if __name__ == "__main__":
    unittest.main()
