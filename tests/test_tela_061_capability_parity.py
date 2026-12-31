"""Tela 0.6.1 上游能力全量适配的离线合同测试（不启动引擎、不出片）。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT), str(ROOT / "templates")]

from runner import run_all as runner


class TelaCapabilityParityTests(unittest.TestCase):
    def test_build_schema_accepts_new_scene_fields(self):
        schema = json.loads((ROOT / "schemas/build-config.schema.json").read_text(encoding="utf-8"))
        enum = schema["$defs"]["sceneFields"]["propertyNames"]["enum"]
        for key in ("ref_modifiers", "storyboard", "latent_extend", "prefix_noise_aug"):
            self.assertIn(key, enum)
        project = json.loads((ROOT / "schemas/project.schema.json").read_text(encoding="utf-8"))
        asset_props = project["properties"]["assets"]["items"]["properties"]
        for key in ("canvas", "mask", "denoise"):
            self.assertIn(key, asset_props)

    def test_inpaint_template_and_build_maps(self):
        import build
        tpl = json.loads((ROOT / "templates/tela/image/h3-image-inpaint.json").read_text(encoding="utf-8"))
        ins = tpl["1"]["inputs"]
        for key in ("canvas", "mask", "denoise", "prompt", "seed", "width", "height"):
            self.assertIn(key, ins)
        self.assertEqual(build.TELA_IMAGE_TEMPLATES["inpaint"], "image/h3-image-inpaint.json")
        for key in ("canvas", "mask", "denoise"):
            self.assertIn(key, build.TELA_IMAGE_MAP)
        mapping = {k: {"node": "1", "field": k} for k in ("canvas", "mask", "denoise", "image_output")}
        g = runner.render(tpl, mapping, canvas="a.png", mask="m.png:grow=8:feather=12", denoise=0.85)
        ins = g["1"]["inputs"]
        self.assertEqual(ins["canvas"], "a.png")
        self.assertEqual(ins["mask"], "m.png:grow=8:feather=12")
        self.assertEqual(ins["denoise"], 0.85)

    def test_split_mask_preserves_invert_grow_feather(self):
        self.assertEqual(runner.tela_split_mask("m.png:grow=8:feather=12"),
                         ("m.png", "grow=8:feather=12"))
        self.assertEqual(runner.tela_split_mask("m.png:invert"), ("m.png", "invert"))
        self.assertEqual(runner.tela_split_mask(r"C:\tmp\m.png"), (r"C:\tmp\m.png", ""))

    def test_storyboard_contract(self):
        self.assertEqual(runner.tela_storyboard_errors({"storyboard": {"shots": [
            {"prompt": "一镜", "seconds": 2},
            {"prompt": "二镜", "frames": 49, "chain": True},
        ]}}), [])
        errs = runner.tela_storyboard_errors({"storyboard": {"shots": [{"seconds": 2}]}})
        self.assertTrue(any("prompt" in e for e in errs), errs)
        errs = runner.tela_storyboard_errors({"storyboard": []})
        self.assertTrue(errs)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sb.json"
            p.write_text(json.dumps([{"prompt": "ok"}]), encoding="utf-8")
            self.assertEqual(runner.tela_storyboard_errors({"storyboard": "sb.json"}, Path(td)), [])

    def test_latent_bridge_uses_safetensors_without_media_bridge(self):
        with tempfile.TemporaryDirectory() as td:
            latent = Path(td) / "S01.latent.safetensors"
            latent.write_bytes(b"latent")
            req = {"audio_file": None, "audio_mode": "generate", "out": Path(td) / "S02.mp4"}
            args = ["render", "--window-frames", "124", "--frames", "73"]
            plan = {"overlap": 17, "keep": 56, "render_frames": 73, "forced": False, "latent": True}
            runner._bridge_args(req, args, plan, latent)
            self.assertEqual(args[args.index("--frames") + 1], "73")
            spec = args[args.index("--extend") + 1]
            self.assertTrue(spec.startswith(latent.as_posix() + ":17"))
            self.assertNotIn("bridge.mp4", " ".join(args))

    def test_tela_cli_submit_uses_shots_instead_of_prompt(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            sb = td / "storyboard.json"
            sb.write_text(json.dumps({"shots": [{"prompt": "a"}, {"prompt": "b"}]}), encoding="utf-8")
            out = td / "out.mp4"
            client = runner.TelaCliClient("tela.exe", td)
            client.storyboard = str(sb)
            client.expected_windows = 1
            req = {"tag": "S01", "nid": "1", "prompt": "ignored", "argv": ["--frames", "73"],
                   "refs": [], "audio_file": None, "audio_mode": "generate", "out": out}
            captured = {}

            def fake_render(args, target):
                captured["args"] = list(args)
                target.write_bytes(b"x" * 1024)
                return 0, "", ["windows=1"]

            with patch.object(client, "_prepare", return_value=req), \
                 patch.object(client, "_log_inputs"), \
                 patch.object(client, "_record_request"), \
                 patch.object(client, "_render_attempts", side_effect=fake_render), \
                 patch.object(runner, "tela_window_log_verdict", return_value=(True, "ok", {})):
                jid = client.submit({"1": {"inputs": {}}})
            args = captured["args"]
            self.assertIn("--shots", args)
            self.assertEqual(args[args.index("--shots") + 1], "@" + sb.as_posix())
            self.assertNotIn("--prompt", args)
            self.assertEqual(client._jobs[jid]["error"], None) if "error" in client._jobs[jid] else None

    def test_tela_cli_emit_latent_decodes_and_stores_latent_sidecar(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            out = td / "S01.mp4"
            latent_target = td / "S01.latent.safetensors"
            client = runner.TelaCliClient("tela.exe", td)
            client.emit_latent = True
            client.latent_target = str(latent_target)
            client.expected_windows = 1
            req = {"tag": "S01", "nid": "1", "prompt": "p", "argv": ["--frames", "73"],
                   "refs": [], "audio_file": None, "audio_mode": "generate", "out": out}
            calls = {}

            def fake_render(args, target):
                calls["render_args"] = list(args)
                target.write_bytes(b"L" * 1024)
                return 0, "", ["windows=1"]

            def fake_run(args, timeout=None):
                calls["decode_args"] = list(args)
                dest = Path(args[args.index("-o") + 1])
                dest.write_bytes(b"M" * 1024)
                return 0, "", ["ok"]

            with patch.object(client, "_prepare", return_value=req), \
                 patch.object(client, "_log_inputs"), \
                 patch.object(client, "_record_request"), \
                 patch.object(client, "_render_attempts", side_effect=fake_render), \
                 patch.object(client, "_run", side_effect=fake_run), \
                 patch.object(runner, "tela_window_log_verdict", return_value=(True, "ok", {})):
                jid = client.submit({"1": {"inputs": {}}})
            self.assertIn("--decode", calls["render_args"])
            self.assertEqual(calls["render_args"][calls["render_args"].index("--decode") + 1], "off")
            self.assertEqual(calls["decode_args"][0], "decode")
            self.assertTrue(latent_target.is_file())
            self.assertTrue(out.is_file())
            self.assertEqual(client._jobs[jid]["out"], out)

    def test_fl2va_25step_profile_is_selectable_without_lora(self):
        catalog = json.loads((ROOT / "references/model-profiles/catalog.json").read_text(encoding="utf-8"))
        prof = next(p for p in catalog["profiles"] if p["id"] == "h3-fl2va-int8-25step")
        self.assertEqual(prof["steps"], 25)
        self.assertEqual(prof["sampler"], "euler")
        self.assertEqual(prof["shift"], "6/3")
        self.assertEqual(prof["loras"], [])

    def test_capability_lookup_falls_back_to_tela_capability_units(self):
        import subprocess
        r = subprocess.run([sys.executable, str(ROOT / "scripts/h3av.py"), "capability", "list",
                            "--id", "video.latent_extend", "--id", "image.inpaint"],
                           cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        ids = [x["capability"]["id"] for x in out["results"]]
        self.assertEqual(ids, ["video.latent_extend", "image.inpaint"])


if __name__ == "__main__":
    unittest.main()
