import json
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from PIL import Image
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

sys.path.insert(0, str(ROOT))
import galgame_assets as ga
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
        self.assertTrue(gr.static_check(self.root, filled=False)["ok"])
        rep = gr.static_check(self.root, filled=True)
        self.assertFalse(rep["ok"])
        self.assertIn("mock", str(rep["errors"]))
        for aid in written:
            self._image(project.asset_path(aid))
        rep = gr.static_check(self.root, filled=True)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["labels"], 3)

    @staticmethod
    def _image(path, color="blue"):
        path.parent.mkdir(exist_ok=True, parents=True)
        Image.new("RGB", (64, 64), color).save(path)

    def _workflow(self, project):
        import gen_image
        graph = gen_image.load_base_graph()
        gen_image.configure_canvas(graph, False, True)
        mapping = gr.read_json(ROOT / "templates/qwen21-image/galgame-image-map.json")
        gr.write_json(self.root / "workflow.json", graph)
        gr.write_json(self.root / "mapping.json", mapping)
        project.image_generation.update(workflow_api="workflow.json", workflow_map="mapping.json")
        return gr.validate_workflow(project)

    def test_real_qwen_mapping_deduplicates_ids_and_checks_before_upload(self):
        project = gr.load_project(self.root)
        graph, mapping, _, _ = self._workflow(project)
        graph["9"]["inputs"]["images.image_4"] = ["14", 0]
        client = Mock()
        client.upload_image.side_effect = lambda p: p.name
        asset = project.assets["bg_room"]
        with self.assertRaises(ValueError):
            gr.make_workflow(project, graph, mapping, asset, client)
        client.upload_image.assert_not_called()
        for aid in ga.collect_anchors(project):
            self._image(project.asset_path(aid))
        asset["refs"] = ["char_ax_anchor", "bg_room_anchor", "game/images/bg_room_anchor.png"]
        g = gr.make_workflow(project, graph, mapping, asset, client)
        self.assertEqual([c.args[0].name for c in client.upload_image.call_args_list],
                         ["bg_room_anchor.png", "char_ax_anchor.png"])
        self.assertEqual(g["14"]["inputs"]["image"], "bg_room_anchor.png")
        sink = g["9"]["inputs"]
        self.assertEqual(sink["images.image_1"], ["6", 0])
        self.assertEqual(g[sink["images.image_2"][0]]["inputs"]["image"], "char_ax_anchor.png")
        self.assertNotIn("images.image_4", sink)
        self.assertTrue(g["15"]["inputs"]["switch"])
        self.assertEqual(g["11"]["inputs"]["width"], 2560)
        client.reset_mock()
        g = gr.make_workflow(project, graph, mapping, project.assets["char_ax_anchor"], client)
        self.assertFalse(any(k.startswith("images.image_") for k in g["9"]["inputs"]))
        for n in range(15):
            path = f"ref-{n}.png"
            self._image(self.root / path)
            asset["refs"].append(path)
        with self.assertRaisesRegex(ValueError, "容量"):
            gr.make_workflow(project, graph, mapping, asset, client)
        client.upload_image.assert_not_called()

    def test_comfy_upload_keeps_distinct_same_named_assets(self):
        client = gr.ComfyClient("http://localhost:8188")
        with patch.object(client, "request", return_value=b'{"subfolder":"local","name":"chosen.png"}') as send:
            for color in ("red", "blue"):
                path = self.root / color / "master.png"
                self._image(path, color)
                self.assertEqual(client.upload_image(path), "local/chosen.png")
                data = send.call_args.args[1]
                self.assertIn(gr.sha256_file(path).encode(), data)
                self.assertNotIn(b'overwrite', data)

    def test_mock_scope_confirm_and_changed_anchor(self):
        p = gr.load_project(self.root)
        state = ga.load_state(p)
        self.assertEqual(ga.scope_assets(p, "ondemand"), [])
        with patch.object(ga, "resolve_client") as backend, self.assertRaises(SystemExit):
            ga.run_phase(p, "anchors", state, SimpleNamespace(mock_images=False, authorized=False))
        backend.assert_not_called()
        ga.run_phase(p, "anchors", state, SimpleNamespace(mock_images=True))
        self.assertFalse(p.asset_path("bg_room").exists())
        self.assertFalse((p.root / gr.STATE_REL).exists())
        with self.assertRaises(SystemExit):
            ga.confirm_anchors(p, state)
        for aid in ga.collect_anchors(p):
            self._image(p.asset_path(aid))
        self.assertEqual(gr.generate_mock_assets(p, force=True, aids=ga.collect_anchors(p)), [])
        self.assertFalse(ga.anchors_current(p, {"anchors_confirmed": True}))
        ga.confirm_anchors(p, state)
        self.assertTrue(ga.anchors_current(p, ga.load_state(p)))
        self._image(p.asset_path("bg_room_anchor"), "red")
        self.assertFalse(ga.anchors_current(p, ga.load_state(p)))
        client = Mock()
        with self.assertRaisesRegex(ValueError, "锚点已变化"):
            ga.generate_one(p, client, self._workflow(p), "bg_room", state)
        client.upload_image.assert_not_called()

    def test_resume_validates_sources_output_and_download(self):
        p = gr.load_project(self.root)
        wf = self._workflow(p)
        for aid in ga.collect_anchors(p):
            self._image(p.asset_path(aid))
        self._image(p.asset_path("char_ax_calm"))
        state = ga.load_state(p)
        client = Mock()
        client.submit.return_value = "request-1"
        client.upload_image.side_effect = lambda path: path.name
        target = p.asset_path("bg_room")
        client.download.side_effect = lambda info, path: path.write_bytes(b"bad")
        with self.assertRaises(SystemExit):
            ga.generate_one(p, client, wf, "bg_room", state)
        self.assertFalse(target.exists())
        client.download.side_effect = lambda info, path: self._image(path)
        ga.generate_one(p, client, wf, "bg_room", state)
        ga.generate_one(p, client, wf, "bg_room", ga.load_state(p))
        self.assertEqual(gr.fill_quality_gate(p), [])
        original = target.read_bytes()
        self._image(p.asset_path("bg_room_anchor"), "red")
        with self.assertRaises(SystemExit):
            ga.generate_one(p, client, wf, "bg_room", state)
        self.assertTrue(gr.fill_quality_gate(p))
        self.assertEqual(client.submit.call_count, 2)
        self.assertEqual(target.read_bytes(), original)

    def test_packages_require_new_nonempty_outputs_and_success(self):
        dest = self.root / "dist"
        dest.mkdir()
        (dest / "old.zip").write_bytes(b"old")
        (dest / "empty.zip").touch()
        gr.write_json(self.root / "web/manifest.json", {})

        def build(*args, **kwargs):
            (dest / "index.html").write_bytes(b"web")
            return 0, "", ""
        with patch.object(gr, "_require_sdk", return_value=self.root), patch.object(gr, "renpy_command"), \
                patch.object(gr, "_run", return_value=(0, "", "")) as run:
            self.assertFalse(gr.distribute(self.root, dest)["ok"])
            run.side_effect = build
            result = gr.web_build(self.root, dest)
            self.assertTrue(result["ok"])
            self.assertEqual(result["files"], ["index.html"])
            run.side_effect = None
            self.assertFalse(gr.web_build(self.root, dest)["ok"])
            def failed(*args, **kwargs):
                (dest / "new.zip").write_bytes(b"partial")
                return 1, "", "error"
            run.side_effect = failed
            self.assertFalse(gr.distribute(self.root, dest)["ok"])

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
