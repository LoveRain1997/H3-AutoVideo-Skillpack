import argparse
import sys
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import audio_production as ap
import audio_workshop as aw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audio_test_support import AudioBase


def _write_wav(path, seconds, rate=48000):
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, rate, 0, "NONE", ""))
        f.writeframes((800).to_bytes(2, "little") * int(rate * seconds))


class AudioWorkshopTests(AudioBase):
    def setUp(self):
        super().setUp()
        _write_wav(self.root / "speech.wav", 6)
        _write_wav(self.root / "ref.wav", 2)
        _write_wav(self.root / "short.wav", 1)

    def ns(self, tool, **kw):
        base = dict(
            tool=tool, input="speech.wav", reference="ref.wav", execute=False,
            op=None, stems=None, route="v2_vc", steps=30, seed=None, semitone_shift=0,
            max_tokens=0, min_free_mb=None, gpu_policy="auto", gpu_wait_seconds=0,
        )
        base.update(kw)
        return argparse.Namespace(**base)

    def test_preview_repair_cli(self):
        for op, feature in (("denoise", "denoise"), ("isolate", "isolate"), ("restore", "restore")):
            plan = self.audio_cli("repair", "--input", "speech.wav", "--op", op)
            self.assertFalse(plan["executed"])
            self.assertEqual(plan["capability"], "audio.speech_restoration")
            self.assertEqual(plan["feature"], feature)
            self.assertEqual(plan["implementation"], f"impl.audio.speech_restoration.{op}")
            self.assertTrue(plan["output"].startswith(f"audio/workshop/{op}/"))
            self.assertFalse((self.root / plan["output"]).exists())

    def test_preview_tools_cli(self):
        transcribe = self.audio_cli("transcribe", "--input", "speech.wav")
        self.assertEqual(transcribe["implementation"], "impl.audio.transcription.moss")
        self.assertEqual(transcribe["capability"], "audio.transcription")

        film = self.audio_cli("separate", "--input", "speech.wav", "--stems", "film")
        self.assertEqual(film["implementation"], "impl.audio.source_separation.bandit")
        self.assertEqual(film["feature"], "three_stem")
        song = self.audio_cli("separate", "--input", "speech.wav", "--stems", "song")
        self.assertEqual(song["implementation"], "impl.audio.source_separation.roformer")
        self.assertEqual(song["feature"], "six_stem")

        voice = self.audio_cli(
            "convert-voice", "--input", "speech.wav", "--reference", "ref.wav", "--route", "v1_svc"
        )
        self.assertEqual(voice["implementation"], "impl.audio.voice_conversion.seed_vc")
        self.assertEqual(voice["options"]["route"], "v1_svc")

        sheet = self.audio_cli("sheet", "--input", "speech.wav")
        self.assertEqual(sheet["implementation"], "impl.audio.score_transcription.sheetsage2")
        self.assertFalse(sheet["executed"])

    def test_preview_writes_nothing_and_needs_no_worker(self):
        plan = aw.run(self.root, self.ns("denoise"))
        self.assertFalse(plan["executed"])
        self.assertFalse((self.root / "audio/workshop").exists())
        self.assertEqual(list((self.root / "logs").glob("audio-workshop-*")) if (self.root / "logs").exists() else [], [])

    def test_input_and_reference_validation(self):
        with self.assertRaises(ValueError):
            aw.run(self.root, self.ns("denoise", input="../speech.wav"))
        with self.assertRaises(ValueError):
            aw.run(self.root, self.ns("denoise", input="missing.wav"))
        with self.assertRaises(ValueError):
            aw.run(self.root, self.ns("seed_vc", reference="missing.wav"))
        with self.assertRaises(ValueError):
            aw.run(self.root, self.ns("sheet", input="short.wav"))

    def test_sheet_duration_window(self):
        plan = aw.run(self.root, self.ns("sheet", max_tokens=0))
        self.assertEqual(plan["tool"], "sheet")
        self.assertFalse(plan["executed"])

    def test_tools_match_capability_catalog(self):
        for tool, spec in aw.TOOLS.items():
            impl = ap.audio_implementation(spec["capability"], features=[spec["feature"]])
            self.assertEqual(impl["provider"], "audio_cpp", tool)
            self.assertEqual(impl["path"], "tools/audio_workshop.py", tool)
            self.assertIn(spec["feature"], impl["adapter"]["supported_features"], tool)
            self.assertTrue(impl["id"].startswith("impl.audio."), tool)
        self.assertEqual(aw.ROUTES["v2_vc"], "vc")
        self.assertEqual(aw.ROUTES["v1_svc"], "svc")

    def test_layout_and_readiness(self):
        found = self.fake_paths()
        for key in ("audio_cpp", "cpp_runtime", "cpp_models"):
            self.assertIn(key, ap.LAYOUT)
        qwen = found["qwen"]
        torch_dir = qwen / ".venv/Lib/site-packages/torch"
        torch_dir.mkdir(parents=True, exist_ok=True)
        report = aw.readiness(found)
        self.assertTrue(report["ready"], report)
        self.assertEqual(set(report["tools"]), set(aw.TOOLS))

        (found["cpp_models"] / aw.TOOLS["denoise"]["weight"]).unlink()
        (found["cpp_runtime"] / "audiocpp.dll").unlink()
        blocked = aw.readiness(found)
        self.assertFalse(blocked["ready"])
        missing = blocked["tools"]["denoise"]["missing"]
        self.assertIn(aw.TOOLS["denoise"]["weight"], missing)
        self.assertIn("runtime/audio-cpp/audiocpp.dll", missing)

    def test_interrupted_cache_dir_does_not_crash_preview_or_execute(self):
        import hashlib
        req = {"tool": "denoise",
               "inputs": {"source": "speech.wav", "source_sha256": ap.assets._sha256_file(self.root / "speech.wav")},
               "options": {}}
        key = ap.digest(req)[:16]
        folder = self.root / f"audio/workshop/denoise/{key}"
        folder.mkdir(parents=True)
        (folder / "partial.wav").write_bytes(b"partial")
        prev = aw.run(self.root, self.ns("denoise", execute=False))
        self.assertFalse(prev["executed"])
        self.assertEqual(prev["ignored_partial_output"], f"audio/workshop/denoise/{key}")
        # Complete cache with valid result.json + matching output sha returns cached receipt cleanly
        out_wav = folder / "out.wav"
        _write_wav(out_wav, 1)
        import json as _json
        (folder / "result.json").write_text(_json.dumps({
            "executed": True, "tool": "denoise",
            "outputs": {"out.wav": ap.assets._sha256_file(out_wav)},
        }), encoding="utf-8")
        hit = aw.run(self.root, self.ns("denoise", execute=False))
        self.assertTrue(hit.get("cached"))

    def test_bandit_readiness_requires_qwen_python_and_torch(self):
        found = self.fake_paths()
        qpy = found["qwen"] / ".venv/Scripts/python.exe"
        self.assertTrue(qpy.is_file())
        qpy.unlink()
        report = aw.readiness(found)
        self.assertEqual(report["tools"]["bandit"]["status"], "MISSING")
        self.assertIn("services/tts-qwen/.venv (python+torch)", report["tools"]["bandit"]["missing"])
        # audio_cpp denoise does not depend on qwen python
        self.assertEqual(report["tools"]["denoise"]["status"], "READY")

    def test_normalize_and_srt_time(self):
        import numpy as np

        out = aw._normalize(np.array([0.25, -2.0, 1.0], dtype=np.float32))
        self.assertAlmostEqual(float(np.max(np.abs(out))), 1.0)
        self.assertEqual(aw._srt_time(3723004), "01:02:03,004")


if __name__ == "__main__":
    unittest.main()
