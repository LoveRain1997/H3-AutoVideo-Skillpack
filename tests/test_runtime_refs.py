"""运行时参考帧：start / end / seconds 必须真的从源成片截出不同画面。

Run with: python -I -X utf8 -B -m unittest discover -s tests -p "test_runtime_refs.py" -v
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
for p in (str(REPO), str(REPO / "runner")):
    if p not in sys.path:
        sys.path.insert(0, p)
import run_all  # noqa: E402


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipIf(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), "ffmpeg/ffprobe 不可用")
class RuntimeRefCaptureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3rtref_")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "runner"
        self.base.mkdir()
        self.old_base = run_all.BASE
        self.old_state = run_all.STATE_FILE
        self.old_log = run_all.LOG_FILE
        run_all.BASE = self.base
        run_all.STATE_FILE = self.base / ".run_state.json"
        run_all.LOG_FILE = self.base / "run.log"
        self.video = self.base / "source.mp4"
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
             "-i", "testsrc2=duration=2:size=128x128:rate=24",
             "-pix_fmt", "yuv420p", str(self.video)],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.state = run_all.State()
        self.state.data = {"S01": {"status": "completed", "file": str(self.video)}}

    def tearDown(self):
        run_all.BASE = self.old_base
        run_all.STATE_FILE = self.old_state
        run_all.LOG_FILE = self.old_log

    def capture(self, mode: str, **extra) -> Path:
        ref = f"runtime/{mode}.png"
        rr = {"segments": {"S02": {"references": [{
            "asset_id": f"REF-{mode}", "file": ref, "type": "generated_video_frame",
            "status": "pending", "source_job": "S01", "required": True,
            "capture": {"mode": mode, **extra},
        }]}}}
        sc = {"id": "S02", "ref_files": [ref]}
        out = run_all.resolve_runtime_refs(sc, rr, self.state, f"run_{mode}")
        self.assertEqual(len(out), 1)
        p = Path(out[0])
        self.assertTrue(p.is_file(), out)
        self.assertGreaterEqual(p.stat().st_size, 512)
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                "stream=codec_type", "-of", "csv=p=0", str(p)],
                               capture_output=True, text=True)
        self.assertIn("video", probe.stdout)
        return p

    def test_start_end_seconds_produce_different_frames(self):
        start = self.capture("start")
        end = self.capture("end")
        mid = self.capture("seconds", seconds=1.0)
        self.assertNotEqual(digest(start), digest(end))
        self.assertNotEqual(digest(start), digest(mid))
        # 源哈希进文件名：源产物一换，旧截图不可复用。
        self.assertIn("S02_S01_start_", start.name)

    def test_missing_source_job_is_required_failure(self):
        rr = {"segments": {"S02": {"references": [{
            "asset_id": "REF-X", "file": "runtime/x.png", "type": "generated_video_frame",
            "status": "pending", "source_job": "S99", "required": True,
            "capture": {"mode": "end"},
        }]}}}
        with self.assertRaises(RuntimeError) as cm:
            run_all.resolve_runtime_refs({"id": "S02", "ref_files": ["runtime/x.png"]},
                                         rr, self.state, "run_missing")
        self.assertIn("S99", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
