# -*- coding: utf-8 -*-
"""Parity contract between Runner's embedded UI->API converter and the standalone tool."""
import importlib.util
import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class RunnerUiToApiParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runner = _load("_h3_runner_ui_parity", REPO / "runner" / "run_all.py")
        cls.tool = _load("_h3_tool_ui_parity", REPO / "tools" / "workflow-tools" / "ui_to_api.py")

    def test_repository_ui_templates_match(self):
        templates = [
            REPO / "templates" / "dance-default-workflow" / "工作流-ui.json",
            REPO / "templates" / "drama-default-workflow" / "工作流-ui.json",
            REPO / "templates" / "qwen21-image" / "qwen21-图生图-ui.json",
        ]
        for path in templates:
            with self.subTest(path=path.name):
                doc = json.loads(path.read_text(encoding="utf-8"))
                runner_api, runner_warns = self.runner.ui_to_api(doc)
                tool_api, tool_warns = self.tool.ui_to_api(doc)
                self.assertEqual(runner_api, tool_api)
                self.assertEqual(runner_warns, tool_warns)

    def test_pure_widgets_restored_and_ui_only_skipped(self):
        doc = {
            "nodes": [
                {"id": 1, "type": "Loader", "mode": 0, "inputs": [],
                 "widgets_values": [],
                 "widgets_values_named": {"model": "model.safetensors", "divider": "ui"}},
                {"id": 2, "type": "PreviewImage", "mode": 0,
                 "inputs": [{"name": "images", "type": "IMAGE", "link": 1}],
                 "widgets_values": []},
            ],
            "links": [[1, 1, 0, 2, 0, "IMAGE"]],
        }
        for mod in (self.runner, self.tool):
            with self.subTest(converter=mod.__name__):
                api, warns = mod.ui_to_api(doc)
                self.assertEqual(api["1"]["inputs"], {"model": "model.safetensors"})
                self.assertEqual(api["2"]["inputs"], {"images": ["1", 0]})
                self.assertNotIn("divider", api["1"]["inputs"])
                self.assertTrue(any("纯 widget 值" in w for w in warns))

    def test_reroute_is_bypassed_not_emitted(self):
        doc = {
            "nodes": [
                {"id": 3, "type": "LoadImage", "mode": 0, "inputs": [], "widgets_values": []},
                {"id": 1, "type": "Reroute", "mode": 0,
                 "inputs": [{"name": "", "type": "IMAGE", "link": 1}], "widgets_values": []},
                {"id": 2, "type": "PreviewImage", "mode": 0,
                 "inputs": [{"name": "images", "type": "IMAGE", "link": 2}],
                 "widgets_values": []},
            ],
            "links": [[1, 3, 0, 1, 0, "IMAGE"], [2, 1, 0, 2, 0, "IMAGE"]],
        }
        for mod in (self.runner, self.tool):
            with self.subTest(converter=mod.__name__):
                api, _ = mod.ui_to_api(doc)
                self.assertNotIn("1", api)
                self.assertEqual(api["2"]["inputs"], {"images": ["3", 0]})


if __name__ == "__main__":
    unittest.main()