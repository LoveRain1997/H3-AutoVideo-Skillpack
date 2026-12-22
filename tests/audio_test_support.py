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


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
class AudioBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="声音-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.planpath = self.root / ap.PLAN
        self.planpath.parent.mkdir(parents=True)
        self.jobs = [
            dict(job_id=k, duration_seconds=4, scene_time_range=[4 * i, 4 * i + 4])
            for i, k in enumerate("AB")
        ]
        self.plan = dict(
            audio_strategy="dialogue_drive",
            voice_profiles=[
                dict(
                    voice_id="V",
                    character_id="C",
                    reference_audio_id="voice",
                    language="zh",
                )
            ],
            dialogue_lines=[
                dict(
                    line_id="L",
                    character_id="C",
                    voice_profile_id="V",
                    text="试音",
                    audio_asset_id="line",
                )
            ],
            scenes=[
                dict(
                    scene_id="SC",
                    jobs=self.jobs,
                    scene_timeline=dict(
                        dialogue_events=[
                            dict(
                                event_id="D",
                                line_id="L",
                                character_id="C",
                                start=3.5,
                                end=4.5,
                            )
                        ],
                        sound_events=[
                            dict(event_id="S", start=1, end=2, audio_asset_id="door")
                        ],
                    ),
                )
            ],
        )
        self.planpath.write_text(json.dumps(self.plan), encoding="utf8")
        for i, (aid, kind) in enumerate(
            [("voice", "voice_sample"), ("line", "dialogue"), ("door", "sfx")]
        ):
            path = self.root / (aid + ".wav")
            with wave.open(str(path), "wb") as f:
                f.setparams((1, 2, 48000, 0, "NONE", ""))
                f.writeframes((1000 + i).to_bytes(2, "little") * 48000)
            ap.register(
                self.root,
                argparse.Namespace(
                    file=path,
                    kind=kind,
                    id=aid,
                    line="L",
                    character="C",
                    sha256=ap.assets._sha256_file(path),
                    approval="synthetic fixture",
                ),
            )
        self.cfg = dict(
            mode="drama",
            engine="tela",
            scenes={"from": "director_plan"},
            output={"fps": 24},
        )
        (self.root / "task/build-config.json").write_text(json.dumps(self.cfg))
        (self.root / "prompts").mkdir()
        for n in ("01", "02"):
            (self.root / f"prompts/job{n}.md").write_text("## H3 BODY\ntest")
        self.cfg["scenes"]["prompt_file"] = "prompts/job{nn}.md"
        (self.root / "task/build-config.json").write_text(json.dumps(self.cfg))

    def fake_paths(self):
        paths = {k: self.root / k for k in ap.LAYOUT}
        for k, (_, files) in ap.LAYOUT.items():
            for f in files:
                path = paths[k] / f
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
        return paths

    def audio_cli(self, *args):
        return json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    "-X",
                    "utf8",
                    str(ROOT / "scripts/h3av.py"),
                    "audio",
                    *args,
                    "--project",
                    str(self.root),
                ]
            )
        )

    def make_sound(self, kind, levels):
        path = self.root / f"{kind}.wav"
        with wave.open(str(path), "wb") as f:
            f.setparams((2, 2, 48000, 0, "NONE", ""))
            for level in levels:
                f.writeframes(level.to_bytes(2, "little", signed=True) * 96000)
        ap.register(
            self.root,
            argparse.Namespace(
                file=path,
                kind=kind,
                id=kind,
                sha256=ap.assets._sha256_file(path),
                approval="fixture",
            ),
        )

    def pcm_left(self, path):
        from array import array

        with wave.open(str(path)) as f:
            return array("h", f.readframes(f.getnframes()))[::2]
