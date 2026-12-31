"""Tela 0.5.23+ 优化项裁决与 Runner 接入的离线回归。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
import tela_optimizations as topt
from runner import run_all as runner


class OptimizeResolverTests(unittest.TestCase):
    def test_defaults_on_0_5_26_lcm(self):
        ins = {"sampler": "lcm", "steps": 6, "audio": "generate"}
        extra, notes = topt.resolve(ins, kind="video", version=(0, 5, 26), policy={})
        self.assertEqual(extra.get("spectral"), "speed")
        self.assertNotIn("step_cache", extra)
        self.assertEqual(extra.get("video_codec"), "auto")
        self.assertEqual(extra.get("video_preset"), "p4")
        self.assertTrue(any("step_cache" in n for n in notes))

    def test_liteca_for_long_ode_when_spectral_off(self):
        ins = {"sampler": "euler", "steps": 25}
        policy = {"tela_spectral": "off"}
        extra, _ = topt.resolve(ins, kind="video", version=(0, 5, 26), policy=policy)
        self.assertEqual(extra.get("step_cache"), "liteca")
        self.assertNotIn("spectral", extra)

    def test_windowed_skips_spectral_and_step_cache(self):
        ins = {"sampler": "lcm", "steps": 25}
        extra, _ = topt.resolve(ins, kind="video", version=(0, 5, 26),
                                policy={"tela_spectral": "auto", "tela_step_cache": "liteca"},
                                windowed=True)
        self.assertNotIn("spectral", extra)
        self.assertNotIn("step_cache", extra)
        self.assertEqual(extra.get("video_codec"), "auto")

    def test_old_version_and_explicit_template_values(self):
        ins = {"sampler": "lcm", "steps": 6}
        extra, _ = topt.resolve(ins, kind="video", version=(0, 5, 22), policy={})
        self.assertEqual(extra, {})
        ins2 = {"sampler": "lcm", "steps": 6, "spectral": "on", "video_codec": "libx264"}
        extra2, _ = topt.resolve(ins2, kind="video", version=(0, 5, 26), policy={})
        self.assertNotIn("spectral", extra2)
        self.assertNotIn("video_codec", extra2)

    def test_conflict_blocks_spectral_not_step_cache_for_25_steps(self):
        ins = {"sampler": "euler", "steps": 25, "remake": "on"}
        extra, notes = topt.resolve(ins, kind="video", version=(0, 5, 26), policy={})
        self.assertNotIn("spectral", extra)
        self.assertEqual(extra.get("step_cache"), "liteca")
        self.assertTrue(any("remake" in n for n in notes))

    def test_image_kind_untouched(self):
        extra, _ = topt.resolve({"sampler": "lcm", "steps": 6}, kind="image",
                                version=(0, 5, 26), policy={})
        self.assertEqual(extra, {})

    def test_stochastic_lcm_does_not_enable_liteca(self):
        ins = {"sampler": "lcm", "steps": 25}
        extra, _ = topt.resolve(ins, kind="video", version=(0, 5, 26), policy={},
                                window_frames_active=False)
        self.assertNotIn("step_cache", extra)
        self.assertEqual(extra.get("spectral"), "speed")

    def test_window_frames_active_blocks_only_spectral(self):
        ins = {"sampler": "euler", "steps": 25}
        extra, notes = topt.resolve(ins, kind="video", version=(0, 5, 26), policy={},
                                    window_frames_active=True)
        self.assertNotIn("spectral", extra)
        self.assertEqual(extra.get("step_cache"), "liteca")
        self.assertTrue(any("window-frames" in n for n in notes))

    def test_prefix_noise_aug_only_for_pin_window(self):
        policy = {"tela_prefix_noise_aug": 0.05}
        ins = {"sampler": "lcm", "steps": 6}
        extra, _ = topt.resolve(ins, kind="video", version=(0, 6, 0), policy=policy,
                                windowed=True, window_blend="pin")
        self.assertEqual(extra.get("prefix_noise_aug"), "0.05")
        extra_old, _ = topt.resolve(ins, kind="video", version=(0, 5, 26), policy=policy,
                                    windowed=True, window_blend="pin")
        self.assertNotIn("prefix_noise_aug", extra_old)
        extra2, _ = topt.resolve(ins, kind="video", version=(0, 6, 0), policy=policy,
                                 windowed=False, window_blend="")
        self.assertNotIn("prefix_noise_aug", extra2)


class RunnerIntegrationTests(unittest.TestCase):
    def test_cli_graph_gets_optimizations(self):
        graph = json.loads((ROOT / "templates/tela/tela-video-ref2va.json").read_text(encoding="utf-8"))
        client = runner.TelaCliClient("tela.exe", Path(tempfile.gettempdir()))
        client.tela_version = (0, 5, 26)
        client.optimizations = {}
        client.window_frames = 0
        out, added = client._optimize_graph(graph)
        self.assertEqual(added.get("spectral"), "speed")
        self.assertEqual(added.get("video_codec"), "auto")
        self.assertEqual(out["1"]["inputs"]["spectral"], "speed")
        self.assertNotIn("spectral", graph["1"]["inputs"])  # 原图不被修改

    def test_cli_single_window_unlocks_spectral(self):
        graph = json.loads((ROOT / "templates/tela/tela-video-ref2va.json").read_text(encoding="utf-8"))
        client = runner.TelaCliClient("tela.exe", Path(tempfile.gettempdir()))
        client.tela_version = (0, 5, 26)
        client.optimizations = {}
        out, added = client._optimize_graph(graph)
        self.assertEqual(added.get("spectral"), "speed")
        self.assertEqual(added.get("video_codec"), "auto")
        self.assertEqual(out["1"]["inputs"]["video_preset"], "p4")

    def test_cli_windowed_skips_spectral(self):
        graph = json.loads((ROOT / "templates/tela/tela-video-ref2va.json").read_text(encoding="utf-8"))
        client = runner.TelaCliClient("tela.exe", Path(tempfile.gettempdir()))
        client.tela_version = (0, 5, 26)
        client.optimizations = {}
        client.expected_windows = 2
        out, added = client._optimize_graph(graph)
        self.assertNotIn("spectral", added)
        self.assertEqual(added.get("video_codec"), "auto")

    def test_server_body_uses_data_uri_and_drops_quant(self):
        graph = json.loads((ROOT / "templates/tela/tela-video-ref2va.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img = root / "ref.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
            graph["1"]["inputs"]["prompt"] = "smoke <Picture 1>"
            graph["1"]["inputs"]["width"] = 224
            graph["1"]["inputs"]["height"] = 416
            graph["1"]["inputs"]["frames"] = 22
            graph["1"]["inputs"]["ref_image_0"] = img.as_posix()
            client = runner.TelaClient("http://127.0.0.1:1", root / "work")
            (root / "work").mkdir()
            client.tela_version = (0, 5, 26)
            client.optimizations = {}
            client.window_frames = 0
            req = client._prepare(graph)
            body = req["body"]
            self.assertNotIn("quant", body)
            self.assertEqual(len(body["refs"]), 1)
            self.assertTrue(body["refs"][0].startswith("data:image/png;base64,"))
            opts = body.get("options") or []
            self.assertTrue(any(x.startswith("spectral=") for x in opts))
            self.assertTrue(any(x.startswith("video_codec=") for x in opts))
            self.assertEqual(req["refs"], [img.resolve().as_posix()])
            self.assertEqual(req["optimizations"].get("spectral"), "speed")


if __name__ == "__main__":
    unittest.main()