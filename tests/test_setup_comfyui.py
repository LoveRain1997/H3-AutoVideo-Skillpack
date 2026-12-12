# -*- coding: utf-8 -*-
"""tools/setup_comfyui.py（环境引导脚本）的契约。

只测试 plan/apply 的静态结构与解压定位，不联网、不下载任何模型。
"""
from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def load_setup():
    spec = importlib.util.spec_from_file_location("setup_comfyui", REPO / "tools" / "setup_comfyui.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class SetupComfyUITest(unittest.TestCase):
    def test_fresh_plan_has_download_url_and_install_target(self):
        m = load_setup()
        with tempfile.TemporaryDirectory() as td:
            plan = m.build_plan(None, "nvidia", True, "h3", install_root=td)
            self.assertEqual(plan["version"], 2)
            self.assertEqual(plan["install_root"], td)
            self.assertTrue(plan["requires_confirmation"])
            self.assertIn("dependencies", plan)
            self.assertTrue(any(x["id"] == "python" for x in plan["dependencies"]["items"]))
            comfy = plan["missing"]["comfy"]
            self.assertIn("ComfyUI_windows_portable_nvidia.7z", comfy["url"])
            self.assertEqual(comfy["target"], td)
            self.assertEqual(comfy["archive"], "ComfyUI_windows_portable_nvidia.7z")

    def test_existing_root_detects_missing_plugins(self):
        m = load_setup()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "ComfyUI"
            (root / "custom_nodes").mkdir(parents=True)
            (root / "main.py").write_text("", encoding="utf-8")
            plan = m.build_plan(root, "nvidia", False, "h3")
            names = {x["name"] for x in plan["missing"]["plugins"]}
            self.assertEqual(names, set(m.PLUGINS))
            self.assertIsNone(plan["missing"]["comfy"])

    def test_find_root_under_nested_portable_layout(self):
        m = load_setup()
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            root = base / "ComfyUI_windows_portable" / "ComfyUI"
            (root / "custom_nodes").mkdir(parents=True)
            (root / "main.py").write_text("", encoding="utf-8")
            self.assertEqual(m.find_root_under(base), root)

    def test_unet_choice_filters_the_other_trunk(self):
        m = load_setup()
        with tempfile.TemporaryDirectory() as td:
            dance = m.build_plan(None, "nvidia", False, "h3", install_root=td, unet="dance")
            ids = {x["id"] for x in dance["missing"]["models"]}
            self.assertIn("unet_dance", ids)
            self.assertNotIn("unet", ids)
            drama = m.build_plan(None, "nvidia", False, "h3", install_root=td, unet="drama")
            ids = {x["id"] for x in drama["missing"]["models"]}
            self.assertIn("unet", ids)
            self.assertNotIn("unet_dance", ids)

    def test_plan_fingerprint_binds_content_and_ignores_itself(self):
        m = load_setup()
        plan = {"root": "x", "missing": {"comfy": None, "plugins": [], "models": []},
                "requires_confirmation": True}
        pinned = m.with_plan_fingerprint(plan)
        self.assertEqual(pinned["plan_sha256"], m.plan_fingerprint(pinned))
        changed = dict(pinned, root="y")
        self.assertNotEqual(pinned["plan_sha256"], m.plan_fingerprint(changed))

    def test_apply_refuses_when_required_dependency_missing(self):
        m = load_setup()
        plan = {
            "requires_confirmation": True,
            "missing": {"comfy": None, "plugins": [], "models": []},
            "dependencies": {"items": [
                {"id": "git", "required": True, "present": False, "hint": "install git",
                 "url": "https://git-scm.com/download/win"},
            ]},
        }
        self.assertEqual(m.apply_plan(plan, None), 1)


if __name__ == "__main__":
    unittest.main()
