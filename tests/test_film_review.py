"""成片审查工具只报真实可复核事实：时长、切点、联系表、字幕行宽/CPS。"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
for p in (str(REPO), str(REPO / "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)
import film_review  # noqa: E402


@unittest.skipIf(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), "ffmpeg 不可用")
class FilmReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3film_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.video = self.root / "clip.mp4"
        srt = self.root / "cue.srt"
        srt.write_text(
            "1\n00:00:00,000 --> 00:00:00,600\n这一行故意写得非常非常长用来触发行宽告警再多几个字\n\n"
            "2\n00:00:00,700 --> 00:00:02,000\n短句\n",
            encoding="utf-8")
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
             "-i", "testsrc2=duration=2:size=180x320:rate=24",
             "-i", str(srt), "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:s", "mov_text", "-shortest", str(self.video)],
            capture_output=True, text=True)
        if r.returncode != 0:
            self.skipTest("ffmpeg 无法生成带字幕的测试片：" + r.stderr[-200:])

    def test_review_extracts_real_facts_and_subtitle_warnings(self):
        result = film_review.review(self.video, self.root / "review", expect_subtitles=True)
        self.assertEqual(result["schema"], "film-review/v1")
        self.assertAlmostEqual(result["facts"]["duration_s"], 2.0, delta=0.2)
        self.assertEqual(result["orientation"], "portrait")
        self.assertTrue(Path(result["contact_sheet"]).is_file())
        self.assertTrue(result["subtitles"]["stream_present"])
        self.assertEqual(result["subtitles"]["cue_count"], 2)
        self.assertGreater(result["subtitles"]["max_line_visual_width"],
                           result["subtitles"]["line_limit"])
        self.assertTrue(any("行宽" in w for w in result["warnings"]))
        self.assertTrue((self.root / "review" / "film-review.md").is_file())
        saved = json.loads((self.root / "review" / "film-review.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["subtitles"]["cue_count"], 2)

    def test_expect_subtitles_without_stream_is_a_visual_warning(self):
        silent = self.root / "silent.mp4"
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
             "-i", "testsrc2=duration=1:size=128x128:rate=24",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", str(silent)],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        result = film_review.review(silent, self.root / "review2", expect_subtitles=True)
        self.assertFalse(result["errors"])
        self.assertTrue(any("subtitle-band" in w for w in result["warnings"]))
        self.assertTrue(Path(result["subtitle_band"]).is_file())


if __name__ == "__main__":
    unittest.main()
