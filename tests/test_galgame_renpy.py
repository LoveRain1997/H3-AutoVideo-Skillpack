import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import galgame_renpy as gr
import galgame_visual_plan as gvp


STORY = {
    "schema_version": "galgame-story-master/v1",
    "source": {"title": "雨夜测试"},
    "characters": [{"id": "ax", "name": "阿汐", "identity_anchor": "短发，深蓝校服"}],
    "scenes": [{
        "id": "SC01", "title": "教室", "location": "教室", "characters": ["ax"],
        "assets": ["bg_room", "char_ax_calm"],
        "beats": [
            {"id": "b1", "kind": "narration", "purpose": "开场", "speaker": "", "text": "雨声停了。"},
            {"id": "b2", "kind": "choice", "purpose": "分支", "speaker": "",
             "text": "她看向你。",
             "choices": [{"id": "c1", "label": "留下", "target": "n02"},
                         {"id": "c2", "label": "离开", "target": "n03"}]},
        ],
    }],
    "route_graph": {
        "nodes": [
            {"id": "n01", "type": "dialogue", "scene": "SC01", "next": "n02"},
            {"id": "n02", "type": "dialogue", "scene": "SC01", "next": "n04"},
            {"id": "n03", "type": "end", "scene": "SC01", "end": "bad"},
            {"id": "n04", "type": "end", "scene": "SC01", "end": "good"},
        ],
        "endings": [{"id": "good", "title": "好结局"}, {"id": "bad", "title": "坏结局"}],
    },
    "asset_plan": [{"id": "bg_room", "kind": "background", "owner": "教室"},
                   {"id": "char_ax_calm", "kind": "character", "owner": "ax"}],
}

LEDGER = {
    "schema_version": "galgame-assets/v1",
    "project": {"id": "rain-test", "title": "雨夜测试"},
    "assets": [
        {"id": "bg_room_anchor", "kind": "scene_anchor", "owner_id": "SC01", "is_canonical": True,
         "state_key": "base", "prompt": "空教室 master", "file": "game/images/bg_room_anchor.png"},
        {"id": "bg_room", "kind": "background", "owner_id": "SC01",
         "canonical_asset_id": "bg_room_anchor", "variant_of": "bg_room_anchor", "state_key": "night",
         "prompt": "空教室 night", "file": "game/images/bg_room.png", "refs": ["bg_room_anchor"]},
        {"id": "char_ax_anchor", "kind": "character_anchor", "owner_id": "ax", "is_canonical": True,
         "state_key": "base", "prompt": "阿汐 master", "file": "game/images/char_ax_anchor.png"},
        {"id": "char_ax_calm", "kind": "character", "owner_id": "ax",
         "canonical_asset_id": "char_ax_anchor", "variant_of": "char_ax_anchor", "state_key": "calm",
         "prompt": "阿汐 calm", "file": "game/images/char_ax_calm.png", "refs": ["char_ax_anchor"]},
    ],
}


class GalgameRenpyTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        (self.root / "task/galgame").mkdir(parents=True, exist_ok=True)
        (self.root / "game").mkdir(parents=True, exist_ok=True)
        (self.root / "task/galgame/story-master.json").write_text(
            json.dumps(STORY, ensure_ascii=False), encoding="utf-8")
        (self.root / "task/galgame/assets.json").write_text(
            json.dumps(LEDGER, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        self._td.cleanup()

    def _script(self):
        return (
            'label start:\n'
            '    scene bg room\n'
            '    show char ax calm at center\n'
            '    ax "别回头。"\n'
            '    menu:\n'
            '        "留下":\n'
            '            $ ending = "good"\n'
            '            jump n04\n'
            '        "离开":\n'
            '            jump n03\n'
            '\nlabel n03:\n'
            '    hide char ax calm\n'
            '    "雨声停了。"\n'
            '    return\n'
            '\nlabel n04:\n'
            '    "她笑了。"\n'
            '    return\n'
        )

    def test_scaffold_and_starter_are_consistent(self):
        res = gr.scaffold(self.root, force=True)
        self.assertTrue((self.root / "game/options.rpy").is_file())
        self.assertTrue((self.root / "game/characters.rpy").is_file())
        self.assertIn('define config.name = _("雨夜测试")', (self.root / "game/options.rpy").read_text(encoding="utf-8"))
        self.assertIn('define build.name = "rain_test"', (self.root / "game/options.rpy").read_text(encoding="utf-8"))
        self.assertIn('define ax = Character("阿汐")', (self.root / "game/characters.rpy").read_text(encoding="utf-8"))
        self.assertTrue((self.root / "game/script.rpy").is_file())
        self.assertIn("game/script.rpy", res["created"])

    def test_static_check_reports_dangling_jump_and_missing_image(self):
        gr.scaffold(self.root, force=True)
        (self.root / "game/script.rpy").write_text(
            'label start:\n    scene bg nowhere\n    jump missing_label\n', encoding="utf-8")
        rep = gr.static_check(self.root, filled=False)
        self.assertFalse(rep["ok"])
        joined = "\n".join(rep["errors"])
        self.assertIn("missing_label", joined)
        self.assertIn("bg nowhere", joined)

    def test_mock_images_and_filled_gate(self):
        gr.scaffold(self.root, force=True)
        (self.root / "game/script.rpy").write_text(self._script(), encoding="utf-8")
        rep = gr.static_check(self.root, filled=False)
        self.assertTrue(rep["ok"], rep)
        # unfilled: images absent -> filled gate blocks
        self.assertFalse(gr.static_check(self.root, filled=True)["ok"])
        project = gr.load_project(self.root)
        written = gr.generate_mock_assets(project)
        self.assertEqual(sorted(written), ["bg_room", "bg_room_anchor", "char_ax_anchor", "char_ax_calm"])
        rep = gr.static_check(self.root, filled=True)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["labels"], 3)

    def test_visual_plan_projects_labels_and_continuity(self):
        gr.scaffold(self.root, force=True)
        (self.root / "game/script.rpy").write_text(self._script(), encoding="utf-8")
        doc, issues = gvp.derive_galgame_visual_plan(self.root)
        self.assertEqual(issues, [])
        by_id = {n["node_id"]: n for n in doc["nodes"]}
        self.assertIn("start", by_id)
        self.assertEqual(by_id["start"]["background"], "bg_room")
        self.assertEqual(by_id["start"]["type"], "choice")
        self.assertEqual(by_id["n03"]["type"], "end")
        start_chars = {c["character_id"]: c["sprite"] for c in by_id["start"]["characters"]}
        self.assertEqual(start_chars, {"ax": "char_ax_calm"})
        self.assertTrue(any(c["to"] == "n04" and c["from"] == "start" for c in doc["continuity"]))
        self.assertIn("game/script.rpy", doc["generated_from"]["script"]["file"])


if __name__ == "__main__":
    unittest.main()
