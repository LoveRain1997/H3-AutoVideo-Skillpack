import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import artifact_compiler as compiler
import contract_service as cs


class GalgameJsonContractTests(unittest.TestCase):
    """galgame.json 是导演编写的可玩节点/资产 ID 源文件：走现成 scaffold/validate/project apply。"""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        (self.root / "project.manifest.json").write_text(
            json.dumps({"mode": "galgame", "delivery_scope": "build"}, ensure_ascii=False),
            encoding="utf-8")
        self.doc = {
            "project": {"id": "p1", "title": "测试"},
            "start_node": "n1",
            "assets": [],
            "nodes": [
                {"id": "n1", "type": "dialogue", "speaker": "阿汐", "text": "别回头。", "next": "n2",
                 "emo_text": "平静"},
                {"id": "n2", "type": "end", "speaker": "", "text": "雨停了。"},
            ],
        }
        (self.root / "galgame.json").write_text(
            json.dumps(self.doc, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        self._td.cleanup()

    def test_validate_uses_attached_schema(self):
        ok = cs.validate_artifact(self.root, "galgame", "galgame_json")
        self.assertEqual(ok["state"], "PASS", ok)
        bad = dict(self.doc, nodes=[{"id": "n1", "type": "bogus", "text": "x"}])
        (self.root / "galgame.json").write_text(
            json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        res = cs.validate_artifact(self.root, "galgame", "galgame_json")
        self.assertEqual(res["state"], "BLOCKED")
        self.assertTrue(any(i["code"] == "E_SCHEMA_INVALID" for i in res["issues"]), res)

    def test_scaffold_is_ai_authored_and_lists_node_enums(self):
        info = cs.scaffold_artifact(self.root, "galgame", "galgame_json", scope="build")
        self.assertEqual(info["authority"], "creative_source")
        self.assertIn("$.nodes[].type", info.get("allowed_values", {}))
        self.assertIn("nodes", info["missing_facts"])
        self.assertIsInstance(json.loads(info["content"]), dict)

    def test_project_apply_op_edits_one_galgame_node(self):
        op = {"op": "set", "target": "galgame_json", "selector": {"node_id": "n1"},
              "field": "emo_text", "value": "压低声音"}
        res = compiler.apply_design(self.root, "galgame", {"operations": [op]}, write=True)
        self.assertEqual(res["changed"], ["galgame.json"])
        saved = json.loads((self.root / "galgame.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["nodes"][0]["emo_text"], "压低声音")
        self.assertNotIn("emo_text", saved["nodes"][1])
        with self.assertRaises(ValueError):
            compiler.apply_design(
                self.root, "galgame",
                {"operations": [dict(op, selector={"node_id": "missing"})]},
                write=False)


if __name__ == "__main__":
    unittest.main()
