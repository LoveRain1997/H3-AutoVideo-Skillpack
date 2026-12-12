# -*- coding: utf-8 -*-
"""tools/setup_tela.py（Tela 权重引导）的静态合同。不联网、不下载。"""
from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def load_setup():
    spec = importlib.util.spec_from_file_location("setup_tela", REPO / "tools" / "setup_tela.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class SetupTelaTest(unittest.TestCase):
    def test_missing_plan_has_direct_urls_and_manual_lora(self):
        m = load_setup()
        with tempfile.TemporaryDirectory() as td:
            plan = m.build_plan(Path(td), "int8", "video", False)
            self.assertEqual(plan["schema"], "tela-setup-plan/v1")
            self.assertTrue(plan["requires_confirmation"])
            by_id = {x["id"]: x for x in plan["missing"]}
            self.assertIn("text_encoder", by_id)
            self.assertIn("ref2va_checkpoint", by_id)
            self.assertTrue(by_id["text_encoder"]["url"].startswith("https://huggingface.co/"))
            self.assertIn("resolve/main", by_id["ref2va_checkpoint"]["url"])
            self.assertFalse(by_id["pika_ref2va_lora"]["url"])
            self.assertTrue(by_id["pika_ref2va_lora"]["manual"])
            self.assertTrue(by_id["pika_ref2va_lora"]["source_url"])

    def test_partial_weight_is_not_treated_as_installed(self):
        m = load_setup()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            item = {"dir": "vae", "file": "x.safetensors", "approx_gb": 0.001}
            p = root / "vae" / "x.safetensors"
            p.parent.mkdir(parents=True)
            p.write_bytes(b"x" * 2048)
            self.assertIsNone(m.model_present(root, item))
            p.write_bytes(b"x" * 1_200_000)
            self.assertEqual(m.model_present(root, item), p)

    def test_plan_fingerprint_binds_content_and_ignores_itself(self):
        m = load_setup()
        plan = {"models_root": "x", "missing": [{"id": "a"}], "requires_confirmation": True}
        pinned = m.with_plan_fingerprint(plan)
        self.assertEqual(pinned["plan_sha256"], m.plan_fingerprint(pinned))
        changed = dict(pinned, models_root="y")
        self.assertNotEqual(pinned["plan_sha256"], m.plan_fingerprint(changed))

    def test_apply_refuses_manual_weight_before_downloading(self):
        m = load_setup()
        plan = {
            "models_root": tempfile.gettempdir(),
            "requires_confirmation": True,
            "dependencies": {"python": {"present": True, "required": True},
                             "tela": {"present": True, "required": True}},
            "missing": [{"id": "lora", "file": "x.safetensors", "dir": "loras",
                         "url": "", "repo": "Pika-Labs/Pika-H3-Flex",
                         "source_url": "https://huggingface.co/Pika-Labs/Pika-H3-Flex"}],
        }
        self.assertEqual(m.apply_plan(plan), 2)

    def test_plan_reports_tela_from_tela_bin_env(self):
        m = load_setup()
        with tempfile.TemporaryDirectory() as td:
            fake = Path(td) / "tela.exe"
            fake.write_text("", encoding="utf-8")
            old = m.os.environ.get("TELA_BIN")
            m.os.environ["TELA_BIN"] = str(fake)
            try:
                # 假的空 exe 跑不起来，但路径必须被识别为配置来源而不是直接 MISS。
                self.assertEqual(m.tela_binary(), str(fake))
            finally:
                if old is None:
                    m.os.environ.pop("TELA_BIN", None)
                else:
                    m.os.environ["TELA_BIN"] = old


if __name__ == "__main__":
    unittest.main()
