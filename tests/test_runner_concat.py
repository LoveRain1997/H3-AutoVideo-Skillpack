# -*- coding: utf-8 -*-
"""run_all.make_concat 的回归：没有音轨的分段要补一路静音，合成才成立。补静音有两处坑：

1. 补静音的 lavfi 输入必须排在全部分段输入之后——滤镜图里的输入序号是按这个顺序写的。
   lavfi 源夹在分段中间追加会让序号错位，ffmpeg 报「Stream specifier ':a' ... matches no streams」，
   无声段后面还有分段时合成直接失败。
2. 静音长度必须等于该段视频的时长。concat 的每一段取其中最长的流，静音给成 3600 秒，
   合并结果就会被拖成每小时一段。

两处都是 2026-12-06 做 Tela 胶水层时由端到端用例暴露的既有缺陷（main 上的原代码即如此），
只有「唯一的无声段排在最后」这一种情况此前碰巧能跑，且带一小时尾巴。两个引擎共用这段
合成逻辑，与 Tela 无关。运行：
  python -I -X utf8 -B -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "runner") not in sys.path:
    sys.path.insert(0, str(REPO / "runner"))
import run_all  # noqa: E402

from tests.tela_support import FFPROBE, HAS_FFMPEG, make_video  # noqa: E402


def probe(path: Path) -> dict:
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries",
                        "stream=codec_type:format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True)
    return json.loads(r.stdout or "{}")


@unittest.skipIf(not HAS_FFMPEG or not FFPROBE, "ffmpeg / ffprobe 不可用")
class ConcatSilentSegments(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3concat_")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.addCleanup(setattr, run_all, "LOG_FILE", run_all.LOG_FILE)   # 日志落临时目录，不写仓库
        run_all.LOG_FILE = self.tmp / "run.log"

    def clip(self, name, audio):
        p = self.tmp / name
        self.assertTrue(make_video(p, fps=24, seconds=1.0, audio=audio))
        return p

    def assertMerged(self, merged, seconds):
        info = probe(merged)
        types = sorted(s["codec_type"] for s in info.get("streams", []))
        self.assertEqual(types, ["audio", "video"], "合成结果必须同时带画面和音轨")
        self.assertAlmostEqual(float(info["format"]["duration"]), seconds, delta=0.4)

    def test_two_silent_segments(self):
        out = self.tmp / "two_silent.mp4"
        self.assertTrue(run_all.make_concat([self.clip("a.mp4", False), self.clip("b.mp4", False)], out))
        self.assertMerged(out, 2)

    def test_silent_segment_between_two_with_audio(self):
        out = self.tmp / "mixed.mp4"
        clips = [self.clip("a.mp4", True), self.clip("b.mp4", False), self.clip("c.mp4", True)]
        self.assertTrue(run_all.make_concat(clips, out))
        self.assertMerged(out, 3)

    def test_two_silent_then_one_with_audio(self):
        out = self.tmp / "tail.mp4"
        clips = [self.clip("a.mp4", False), self.clip("b.mp4", False), self.clip("c.mp4", True)]
        self.assertTrue(run_all.make_concat(clips, out))
        self.assertMerged(out, 3)

    def test_all_with_audio(self):
        out = self.tmp / "all_audio.mp4"
        clips = [self.clip("a.mp4", True), self.clip("b.mp4", True)]
        self.assertTrue(run_all.make_concat(clips, out))
        self.assertMerged(out, 2)

    def test_without_ffmpeg_concat_is_skipped_not_fatal(self):
        real = shutil.which
        shutil.which = lambda name, *a, **k: None if name == "ffmpeg" else real(name, *a, **k)
        self.addCleanup(setattr, shutil, "which", real)
        self.assertFalse(run_all.make_concat([self.tmp / "a.mp4"], self.tmp / "m.mp4"))
        self.assertIn("跳过合并", run_all.LOG_FILE.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
