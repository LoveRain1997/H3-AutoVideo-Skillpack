"""素材库（asset-manifest/v1）与工程备份（h3av-project-backup/v1）。

钉住：
  1. 本地素材导入、哈希去重、稳定 asset_id；
  2. URL 只允许 http/https，私网/回环地址在发起连接前就拒绝；
  3. 备份包含配置引用的工作流与素材，清单可读；
  4. 还原到新目录后文件哈希一致；
  5. 生成任务未结束时拒绝“完整”备份；ZIP 路径穿越被拒绝。
"""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"


def load(name: str):
    path = TOOLS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_h3_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


assets = load("asset_manager")
backup = load("project_backup")


def make_project(root: Path) -> Path:
    (root / "task").mkdir(parents=True, exist_ok=True)
    (root / "prompts").mkdir(parents=True, exist_ok=True)
    (root / "project.json").write_text(json.dumps({
        "engine": "comfyui",
        "name": "backup demo",
        "video_workflow": "custom-flow.json",
        "scenes": [{"id": "S01"}],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "custom-flow.json").write_text(
        json.dumps({"1": {"class_type": "X", "inputs": {}}}), encoding="utf-8")
    (root / "task" / "build-config.json").write_text(json.dumps({
        "schema": "build-config/v1", "mode": "dance",
    }), encoding="utf-8")
    (root / "prompts" / "seg01.md").write_text("shot\n", encoding="utf-8")
    return root


class AssetManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.project = make_project(Path(self.tmp.name) / "proj")

    def tearDown(self):
        self.tmp.cleanup()

    def test_import_dedupes_and_assigns_stable_id(self):
        src = Path(self.tmp.name) / "ref.png"
        src.write_bytes(b"\x89PNG\r\n\x1a\n")
        first = assets.import_file(self.project, src, kind="reference_image")
        self.assertFalse(first["duplicate"])
        self.assertEqual(first["asset"]["asset_id"], "img_001")
        second = assets.import_file(self.project, src, kind="reference_image")
        self.assertTrue(second["duplicate"])
        self.assertEqual(second["asset"]["asset_id"], "img_001")
        self.assertEqual(len(assets.list_assets(self.project)), 1)
        self.assertTrue((self.project / "assets" / "images" / "ref.png").is_file())

    def test_remove_can_keep_or_delete_file(self):
        src = Path(self.tmp.name) / "ref.png"
        src.write_bytes(b"x")
        item = assets.import_file(self.project, src, kind="reference_image")["asset"]
        removed = assets.remove_asset(self.project, item["asset_id"])
        self.assertFalse(removed["deleted_file"])
        self.assertTrue((self.project / item["path"]).is_file())
        self.assertEqual(assets.list_assets(self.project), [])

    def test_url_rejects_private_and_non_http(self):
        with self.assertRaises(assets.AssetError):
            assets.import_url(self.project, "http://127.0.0.1/x.png")
        with self.assertRaises(assets.AssetError):
            assets.import_url(self.project, "ftp://example.com/x.png")


class ProjectBackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.project = make_project(Path(self.tmp.name) / "proj")
        src = Path(self.tmp.name) / "ref.png"
        src.write_bytes(b"\x89PNG\r\n\x1a\n")
        assets.import_file(self.project, src, kind="reference_image")

    def tearDown(self):
        self.tmp.cleanup()

    def test_backup_and_restore_roundtrip(self):
        result = backup.backup(self.project, out=str(Path(self.tmp.name) / "b.zip"))
        self.assertGreater(result["files"], 0)
        names = zipfile.ZipFile(result["backup"]).namelist()
        self.assertIn("custom-flow.json", names)
        self.assertIn("assets/images/ref.png", names)
        self.assertIn("backup-manifest.json", names)
        target = Path(self.tmp.name) / "restored"
        restored = backup.restore(Path(result["backup"]), target)
        self.assertTrue(restored["ok"])
        self.assertEqual(
            (target / "custom-flow.json").read_text(encoding="utf-8"),
            (self.project / "custom-flow.json").read_text(encoding="utf-8"))
        self.assertEqual(
            (target / "assets" / "images" / "ref.png").read_bytes(),
            (self.project / "assets" / "images" / "ref.png").read_bytes())

    def test_backup_refuses_running_task(self):
        run = self.project / "runs" / "r1"
        run.mkdir(parents=True)
        (run / "task-state.json").write_text(json.dumps({
            "task_id": "t1", "state": "running"}), encoding="utf-8")
        with self.assertRaises(backup.BackupError):
            backup.backup(self.project, out=str(Path(self.tmp.name) / "b.zip"))

    def test_restore_rejects_zip_slip(self):
        evil = Path(self.tmp.name) / "evil.zip"
        with zipfile.ZipFile(evil, "w") as zf:
            zf.writestr("backup-manifest.json", json.dumps({
                "format": backup.FORMAT, "files": [{"path": "../evil.txt",
                                                    "size": 1, "sha256": "0"}],
            }))
            zf.writestr("../evil.txt", "x")
        with self.assertRaises(backup.BackupError):
            backup.restore(evil, Path(self.tmp.name) / "x")


if __name__ == "__main__":
    unittest.main()
