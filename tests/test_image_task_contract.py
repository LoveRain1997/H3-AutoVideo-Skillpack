"""图片任务契约：Galgame 自带的 ComfyUI 客户端必须满足它。

galgame_launcher.py 会单文件复制进生成工程，不能 import 仓库模块，
所以这里用契约 + 测试锁住实现，而不是强行共享代码。
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LAUNCHER = REPO / "galgame_launcher.py"
CONTRACT = REPO / "tools" / "comfy_image_task.py"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class ImageTaskContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract = load(CONTRACT, "h3_image_contract")
        cls.launcher = load(LAUNCHER, "h3_galgame_launcher")

    def test_galgame_client_satisfies_contract(self):
        client = self.launcher.ComfyClient("http://127.0.0.1:8188")
        self.assertIsInstance(client, self.contract.ImageTaskClient)
        for name in self.contract.REQUIRED_METHODS:
            self.assertTrue(callable(getattr(client, name, None)), name)

    def test_engine_defaults_to_comfyui(self):
        self.assertEqual(self.contract.image_engine_of({}), "comfyui")
        self.assertEqual(self.contract.image_engine_of({"image_engine": "Tela"}), "tela")
        self.assertEqual(self.contract.image_engine_of({"image_engine": "bogus"}), "comfyui")

    def test_tela_client_satisfies_contract(self):
        """Tela 实现也走同一份契约；它必须能被 isinstance 认出来。"""
        client = self.launcher.TelaImageClient("tela.exe", Path(".") / "work")
        self.assertIsInstance(client, self.contract.ImageTaskClient)
        for name in self.contract.REQUIRED_METHODS:
            self.assertTrue(callable(getattr(client, name, None)), name)

    def test_launcher_picks_the_engine_from_project_config(self):
        """两套实现可以都在 launcher 里（单文件部署要求），但选谁是工程声明的，不是写死的。"""
        src = LAUNCHER.read_text(encoding="utf-8")
        self.assertIn("/prompt", src)                     # 自带 ComfyUI 实现
        self.assertIn("def image_engine_of", src)          # 引擎判定是一个函数
        self.assertIn('ig.get("engine")', src)             # 判定读工程配置
        self.assertIn("def resolve_image_client", src)     # 造客户端也只有这一个入口
        # 默认仍是 ComfyUI：没声明引擎时不能被悄悄判成 tela
        self.assertIn('return declared if declared in ("comfyui", "tela") else "comfyui"', src)


if __name__ == "__main__":
    unittest.main()
