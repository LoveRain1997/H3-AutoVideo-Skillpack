# -*- coding: utf-8 -*-
"""Tela 官方超分执行层：只测命令合同、版本门槛与默认 dry-run。"""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]


def load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


up = load("tela_upscale_under_test", "tools/tela_upscale.py")


class UpscaleCommandTests(unittest.TestCase):
    def test_route_specs_are_tela_native(self):
        self.assertEqual(up._route_spec("relayvsr", 2), "relayvsr:x2")
        self.assertEqual(up._route_spec("seedvr2-7b", 4), "seedvr2-7b:x4")
        with self.assertRaises(up.UpscaleError):
            up._route_spec("local-tool", 2)

    def test_common_modifiers_apply_to_every_route(self):
        for route in ("relayvsr", "seedvr2", "seedvr2-7b"):
            spec = up._route_spec(route, 2, {"seed": "7", "quant": "bf16"})
            self.assertIn(":seed=7", spec)
            self.assertIn(":quant=bf16", spec)
        self.assertIn(":detail=0.8",
                      up._route_spec("relayvsr", 2, {"detail": "0.8"}))
        with self.assertRaises(up.UpscaleError):
            up._route_spec("relayvsr", 2, {"color-fix": "lab"})

    def test_command_is_standalone_render(self):
        cmd = up.build_upscale_command(
            "tela", "in.mp4", "out.mp4", route="relayvsr", scale=2,
        )
        self.assertEqual(cmd[:2], ["tela", "render"])
        self.assertIn("--upscaler", cmd)
        self.assertIn("relayvsr:x2", cmd)
        self.assertIn("-o", cmd)
        with_models = up.build_upscale_command(
            "tela", "in.mp4", "out.mp4", route="seedvr2", models_dir=r"E:\models",
        )
        self.assertEqual(with_models[2:4], ["--models", r"E:\models"])

    def test_default_is_dry_run(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "in.mp4"
            src.write_bytes(b"x" * 2048)
            with mock.patch.object(up, "tela_version", return_value=(0, 5, 19)):
                rep = up.run_upscale(src, Path(td) / "out.mp4", tela_bin=str(src))
        self.assertTrue(rep["dry_run"])
        self.assertFalse(rep["executed"])
        self.assertFalse(Path(td, "out.mp4").exists())

    def test_old_tela_is_hard_failure(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "in.mp4"
            src.write_bytes(b"x" * 2048)
            with mock.patch.object(up, "tela_version", return_value=(0, 5, 4)):
                with self.assertRaisesRegex(up.UpscaleError, "0.5.19"):
                    up.run_upscale(src, Path(td) / "out.mp4", tela_bin=str(src))

    def test_official_defaults_contract(self):
        profiles = json.loads((REPO / "templates/tela/profiles.json").read_text(encoding="utf-8"))
        conf = profiles["official_defaults"]["upscaler"]
        self.assertFalse(conf["enabled_by_default"])
        self.assertEqual(conf["min_tela_version"], "0.5.19")
        self.assertEqual(conf["source"], "tela-native")
        self.assertEqual(conf["quality_route"], "seedvr2-7b")
        self.assertTrue(conf["preserve_audio"])
        self.assertTrue(conf["preserve_fps"])
        for route in ("relayvsr", "seedvr2", "seedvr2-7b"):
            self.assertIn(route, conf["routes"])


class RunnerUpscaleSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runner = load("runner_upscale_under_test", "runner/run_all.py")

    def _args(self, upscale=None, scale=None):
        return type("A", (), {"upscale": upscale, "upscale_scale": scale})()

    def test_policy_default_off(self):
        self.assertIsNone(self.runner.resolve_upscale_settings(self._args(), {}))

    def test_policy_enables_and_cli_off_overrides(self):
        policy = {"upscale": {"enabled": True, "route": "seedvr2-7b", "scale": 2}}
        got = self.runner.resolve_upscale_settings(self._args(), policy)
        self.assertEqual(got["route"], "seedvr2-7b")
        self.assertIsNone(self.runner.resolve_upscale_settings(self._args("off"), policy))

    def test_output_path_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            merged = Path(td) / "merged.mp4"
            merged.write_bytes(b"x")
            out = self.runner._upscale_output_path(merged, "relayvsr", 2)
            self.assertNotEqual(out, merged)
            self.assertIn("relayvsr_x2", out.name)


class OfficialModelTierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = load("tela_env_under_test", "tools/tela_env.py")
        cls.profiles = json.loads(
            (REPO / "templates/tela/profiles.json").read_text(encoding="utf-8"))

    def test_blackwell_16gb_uses_official_nvfp4(self):
        key, item = self.env._pick_official_tier(
            self.profiles, {"cc": 120, "vram_total_mb": 16 * 1024}, "auto")
        self.assertEqual(key, "nvfp4_16gb")
        self.assertTrue(item["official"])
        self.assertEqual(item["lora_mode"], "branch")

    def test_8gb_auto_refuses_to_pull_21gb_int8(self):
        with self.assertRaises(self.env.ProbeError) as cm:
            self.env._pick_official_tier(
                self.profiles, {"cc": 86, "vram_total_mb": 8 * 1024}, "auto")
        self.assertIn("W6A8", str(cm.exception))

    def test_24gb_uses_official_int8(self):
        key, item = self.env._pick_official_tier(
            self.profiles, {"cc": 89, "vram_total_mb": 24 * 1024}, "auto")
        self.assertEqual(key, "int8_21gb")
        self.assertTrue(item["official"])
        self.assertEqual(item["lora_mode"], "fold")

    def test_official_int8_is_registered_for_download(self):
        ck = self.profiles["profiles"]["int8"]["checkpoints"]["ref2va_official"]
        self.assertEqual(ck["repo"], "Comfy-Org/MiniMax-H3")
        self.assertTrue(ck["path_in_repo"].startswith("diffusion_models/"))
        self.assertTrue(ck["official"])

    def test_official_tiers_carry_download_and_lora(self):
        tiers = self.profiles["official_defaults"]["ref2va"]["tiers"]
        self.assertEqual(tiers["int8_21gb"]["repo"], "Comfy-Org/MiniMax-H3")
        self.assertEqual(tiers["int8_21gb"]["lora_mode"], "fold")
        self.assertEqual(tiers["nvfp4_16gb"]["repo"], "sfumato-ai/MiniMax-H3-NVFP4")
        self.assertEqual(tiers["nvfp4_16gb"]["lora_mode"], "branch")
        self.assertFalse(self.profiles["official_defaults"]["ref2va"]["allow_fallback"])

    def test_ensure_nvfp4_moves_download_from_dit_to_diffusion_models(self):
        """官方 NVFP4 仓库路径是 dit/，Tela 只认 diffusion_models/；下载后必须归位。"""
        with tempfile.TemporaryDirectory() as td:
            models = Path(td)
            (models / "dit").mkdir()
            fname = "minimax-h3-ref2va-nvfp4.safetensors"
            target = models / "diffusion_models" / fname
            args = type("A", (), {
                "json": True, "tela_bin": "tela", "models": str(models),
                "tier": "auto", "yes": True, "dry_run": False,
            })()
            report = {"gpu": {"cc": 120, "vram_total_mb": 16 * 1024},
                      "models": {"dir": str(models), "checkpoints": []}}

            def fake_run(cmd, **kwargs):
                (models / "dit" / fname).write_bytes(b"x" * 2048)
                return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

            with mock.patch.object(self.env, "run_doctor", return_value=report), \
                 mock.patch.object(self.env.shutil, "which", return_value=r"C:\hf.exe"), \
                 mock.patch.object(self.env.subprocess, "run", side_effect=fake_run):
                code = self.env.ensure_ref2va(args)
            self.assertEqual(code, 0)
            self.assertTrue(target.is_file())
            self.assertFalse((models / "dit" / fname).exists())


class OneClickScriptTests(unittest.TestCase):
    def test_menu_has_official_upscale_default_off(self):
        text = (REPO / "templates/start_gen.ps1").read_text(encoding="utf-8")
        self.assertIn("官方超分", text)
        self.assertIn("--upscale", text)
        self.assertIn("seedvr2-7b", text)
        self.assertIn("不超分（默认）", text)


class BuildWeightInjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = load("build_upscale_under_test", "templates/build.py")

    def _vid(self):
        return {"1": {"inputs": {"lora": ["old:1.0:fold"]}}}

    def test_nvfp4_uses_branch_lora(self):
        vid = self._vid()
        self.build.apply_tela_weight(vid, {
            "checkpoint": "minimax-h3-ref2va-nvfp4.safetensors",
            "quant": "dit=nvfp4a8,vae-video-dec=int8",
            "lora": "pika:1.0:branch",
        })
        self.assertEqual(vid["1"]["inputs"]["quant"], "dit=nvfp4a8,vae-video-dec=int8")
        self.assertEqual(vid["1"]["inputs"]["lora"], ["pika:1.0:branch"])

    def test_explicit_lora_override_wins(self):
        vid = self._vid()
        self.build.apply_tela_weight(
            vid, {"checkpoint": "x", "quant": "q", "lora": "resolver:1.0:branch"},
            {"lora": ["explicit:1.0:ref"]})
        self.assertEqual(vid["1"]["inputs"]["lora"], ["old:1.0:fold"])

    def test_unspecified_lora_clears_template_instead_of_reusing_fold(self):
        vid = self._vid()
        self.build.apply_tela_weight(
            vid, {"checkpoint": "custom.safetensors", "quant": "dit=nvfp4a8",
                  "lora": None})
        self.assertNotIn("lora", vid["1"]["inputs"])


if __name__ == "__main__":
    unittest.main()
