import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import audio_production as ap
import gen_build_config as gen
import capability_decision as cd


sys.path.insert(0, str(Path(__file__).resolve().parent))
from audio_test_support import AudioBase


class AudioDeliveryMuxTests(AudioBase):
    def test_mux(self):
        folder, doc = ap.compose(self.root, self.plan, True)
        video = self.root / "video.mp4"
        ap.ff(
            "-f",
            "lavfi",
            "-i",
            "color=size=64x64:duration=8:rate=24",
            "-c:v",
            "libx264",
            video,
        )
        proc = subprocess.check_output(
            [
                sys.executable,
                "-B",
                "-X",
                "utf8",
                str(ROOT / "scripts/h3av.py"),
                "audio",
                "mux",
                "--project",
                str(self.root),
                "--video",
                str(video),
                "--replace-audio",
            ]
        )
        dest = json.loads(proc)["output"]
        info = json.loads(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "stream=codec_type,duration",
                    "-of",
                    "json",
                    dest,
                ]
            )
        )
        self.assertEqual([s["codec_type"] for s in info["streams"]], ["video", "audio"])
        self.assertAlmostEqual(float(info["streams"][1]["duration"]), 8, places=2)


if __name__ == "__main__":
    unittest.main()
