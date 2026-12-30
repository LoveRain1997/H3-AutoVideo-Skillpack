import argparse
import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import audio_production as ap
import galgame_launcher as gl


def _write_wav(path, seconds=0.25, rate=24000):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, rate, 0, "NONE", ""))
        f.writeframes((600).to_bytes(2, "little") * int(rate * seconds))


class GalgameNativeVoiceTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        self.cfg = {
            "title": "配音测试",
            "start_node": "n1",
            "nodes": [
                {"id": "n1", "type": "dialogue", "speaker": "阿汐", "text": "别回头，听信号。",
                 "voice_file": "audio/voice/n1.wav", "next": "n2"},
                {"id": "n2", "type": "end", "speaker": "", "text": "雨声停了。"},
            ],
            "assets": [],
        }
        (self.root / "galgame.json").write_text(json.dumps(self.cfg, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        self._td.cleanup()

    def test_launcher_accepts_pending_voice_file_and_exports_voice(self):
        proj = gl.Project(self.root / "galgame.json")
        fp = proj.node_sound("n1", "voice_file", allow_missing=True)
        self.assertEqual(fp.name, "n1.wav")
        self.assertFalse(fp.exists())
        rpy = gl.build_renpy_script(proj)
        self.assertIn('voice "audio/voice/n1.wav"', rpy)
        # Unsafe or non-wav voice path still rejected
        self.cfg["nodes"][0]["voice_file"] = "../escape.wav"
        (self.root / "galgame.json").write_text(json.dumps(self.cfg, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(ValueError):
            gl.Project(self.root / "galgame.json")

    def _prepare_env(self):
        paths = {k: self.root / "env" / k for k in ap.LAYOUT}
        for k, (_, files) in ap.LAYOUT.items():
            for f in files:
                p = paths[k] / f
                p.parent.mkdir(parents=True, exist_ok=True)
                if not p.exists():
                    p.write_bytes(b"fixture")
        sample = self.root / "sample.wav"
        _write_wav(sample)
        row = {"asset_id": "VS-AX", "kind": "voice_sample",
               "sha256": ap.assets._sha256_file(sample),
               "source": {"character_id": "CHAR-AX", "approval": "user-approved"}}
        return paths, sample, row

    def test_official_galgame_voice_preview_and_candidate_batch(self):
        paths, sample, row = self._prepare_env()
        (self.root / "task/galgame").mkdir(parents=True, exist_ok=True)
        (self.root / "task/galgame/voice-map.json").write_text(
            json.dumps({"阿汐": "VS-AX"}, ensure_ascii=False), encoding="utf-8")

        def fake_batch_execute(root, jobs, **kw):
            for j in jobs:
                _write_wav(j["output"])
                out = Path(j["output"])
                receipt = {"key": j["key"], "inputs": j["inputs"], "backend": j["backend"],
                           "install_fingerprint": j["install_fingerprint"],
                           "sha256": ap.assets._sha256_file(out)}
                (out.parent / "result.json").write_text(json.dumps(receipt), encoding="utf-8")
            return [{"backend": "index", "count": len(jobs), "seconds": 0.2}]

        with mock.patch.object(ap, "locations", return_value=paths), \
             mock.patch.object(ap, "doctor", return_value={"backends": {"index": {"missing": []}, "qwen": {"missing": []}}}), \
             mock.patch.object(ap, "audio_file", return_value=(sample, row)), \
             mock.patch("audio_batch.execute", side_effect=fake_batch_execute):
            base_ns = dict(script="galgame.json", node=[], voice_map=None, backend="index",
                           prompt=None, temperature=None, seed=0, execute=False,
                           min_free_mb=None, gpu_policy=None, gpu_wait_seconds=None)
            # Preview writes nothing and builds real IndexTTS job from prepare()
            prev = ap.galgame_voice(self.root, argparse.Namespace(**base_ns))
            self.assertEqual(prev["status"], "NOT_RUN")
            self.assertEqual(prev["count"], 1)
            self.assertEqual(prev["items"][0]["backend"], "index")
            self.assertFalse((self.root / "audio/voice").exists())
            # Execute reuses batch queue + cached receipt and lands WAV at voice_file
            ex_ns = argparse.Namespace(**{**base_ns, "execute": True})
            res = ap.galgame_voice(self.root, ex_ns)
            self.assertEqual(res["status"], "COMPLETED", res)
            dest = self.root / "audio/voice/n1.wav"
            self.assertTrue(dest.is_file())
            with wave.open(str(dest), "rb") as w:
                self.assertEqual(w.getframerate(), 48000)
            self.assertTrue(gl.Project(self.root / "galgame.json")
                            .node_sound("n1", "voice_file", allow_missing=True).is_file())
            # User replaces voice_file externally: re-run must not overwrite or re-infer it
            _write_wav(dest, seconds=0.5)
            before_bytes = dest.read_bytes()
            with mock.patch("audio_batch.execute", side_effect=fake_batch_execute) as be:
                res2 = ap.galgame_voice(self.root, ex_ns)
            self.assertFalse(be.called)
            self.assertEqual(res2["items"][0]["status"], "SKIPPED_UNMANAGED_FILE")
            self.assertEqual(dest.read_bytes(), before_bytes)

    def test_missing_voice_map_is_clean_preview_status(self):
        r = ap.galgame_voice(self.root, argparse.Namespace(
            script="galgame.json", node=[], voice_map=None, backend=None, prompt=None,
            temperature=None, seed=0, execute=False, min_free_mb=None, gpu_policy=None, gpu_wait_seconds=None))
        self.assertEqual(r["status"], "NEEDS_VOICE_SAMPLE")
        self.assertEqual(r["missing_voice_samples"][0]["node_id"], "n1")
        self.assertFalse((self.root / "audio").exists())


if __name__ == "__main__":
    unittest.main()
