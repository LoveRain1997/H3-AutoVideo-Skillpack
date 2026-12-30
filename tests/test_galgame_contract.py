import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import artifact_compiler as compiler
import contract_service as cs


class GalgameAssetsContractTests(unittest.TestCase):
    """Ren'Py 路线：assets.json 管资产台账/生图配置，game/script.rpy 管可玩剧情，走现成 scaffold/validate/project apply。"""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        (self.root / "project.manifest.json").write_text(
            json.dumps({"mode": "galgame", "delivery_scope": "build"}, ensure_ascii=False),
            encoding="utf-8")
        (self.root / "task" / "galgame").mkdir(parents=True, exist_ok=True)
        (self.root / "game").mkdir(parents=True, exist_ok=True)
        self.doc = {
            "schema_version": "galgame-assets/v1",
            "project": {"id": "p1", "title": "测试"},
            "assets": [
                {"id": "bg_room", "kind": "background", "owner_id": "room", "state_key": "day",
                 "prompt": "空教室，白天", "file": "game/images/bg_room.png"},
            ],
        }
        (self.root / "task/galgame/assets.json").write_text(
            json.dumps(self.doc, ensure_ascii=False), encoding="utf-8")
        (self.root / "game/script.rpy").write_text(
            'label start:\n    scene bg room\n    "别回头。"\n    return\n', encoding="utf-8")

    def tearDown(self):
        self._td.cleanup()

    def test_validate_uses_attached_schema(self):
        ok = cs.validate_artifact(self.root, "galgame", "galgame_assets")
        self.assertEqual(ok["state"], "PASS", ok)
        bad = dict(self.doc, assets=[{"id": "bg_room", "kind": "background"}])
        (self.root / "task/galgame/assets.json").write_text(
            json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        res = cs.validate_artifact(self.root, "galgame", "galgame_assets")
        self.assertEqual(res["state"], "BLOCKED")
        self.assertTrue(any(i["code"] == "E_SCHEMA_INVALID" for i in res["issues"]), res)

    def test_validate_renpy_script_static_check(self):
        ok = cs.validate_artifact(self.root, "galgame", "renpy_script")
        self.assertEqual(ok["state"], "PASS", ok)
        (self.root / "game/script.rpy").write_text(
            'label start:\n    scene bg room\n    "你好"\n    jump missing_label\n', encoding="utf-8")
        res = cs.validate_artifact(self.root, "galgame", "renpy_script")
        self.assertEqual(res["state"], "BLOCKED")
        self.assertTrue(any("missing_label" in i["reason"] for i in res["issues"]), res)

    def test_scaffold_galgame_assets_is_ai_authored_and_lists_enums(self):
        info = cs.scaffold_artifact(self.root, "galgame", "galgame_assets", scope="build")
        self.assertEqual(info["authority"], "creative_source")
        self.assertIn("$.image_generation.engine", info.get("allowed_values", {}))
        self.assertIn("project.id", info["missing_facts"])
        doc = json.loads(info["content"])
        self.assertEqual(doc["schema_version"], "galgame-assets/v1")

    def test_scaffold_renpy_script_returns_text_skeleton(self):
        info = cs.scaffold_artifact(self.root, "galgame", "renpy_script", scope="build")
        self.assertEqual(info["format"], "renpy")
        self.assertIn("label start:", info["content"])

    def test_project_apply_op_edits_one_asset_prompt(self):
        op = {"op": "set", "target": "galgame_assets", "selector": {"asset_id": "bg_room"},
              "field": "prompt", "value": "空教室，黄昏，斜阳"}
        res = compiler.apply_design(self.root, "galgame", {"operations": [op]}, write=True)
        self.assertEqual(res["changed"], ["task/galgame/assets.json"])
        saved = json.loads((self.root / "task/galgame/assets.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["assets"][0]["prompt"], "空教室，黄昏，斜阳")
        with self.assertRaises(ValueError):
            compiler.apply_design(
                self.root, "galgame",
                {"operations": [dict(op, selector={"asset_id": "missing"})]},
                write=False)


if __name__ == "__main__":
    unittest.main()
