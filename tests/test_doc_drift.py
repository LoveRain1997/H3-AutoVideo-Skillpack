# -*- coding: utf-8 -*-
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import doc_drift  # noqa: E402


class LimitDriftAttributionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.facts = doc_drift.engine_facts()

    def drift(self, line):
        return doc_drift.limit_drift_in_line(line, self.facts)

    def test_nearest_engine_owns_value_when_earlier_engine_would_accept_it(self):
        """Earlier windowed 600 must not hide a wrong single_pass 600 in the same clause."""
        line = "Tela windowed_long_video 上限 600 秒，single_pass 上限 600 秒。"
        errors = self.drift(line)
        self.assertEqual(len(errors), 1)
        self.assertIn("single_pass", errors[0])

    def test_correct_parenthetical_windowed_limit_passes(self):
        line = "单 Job 可长于 single_pass（windowed_long_video 当前工程防呆上限 600 秒）"
        self.assertEqual(self.drift(line), [])

    def test_nearest_engine_does_not_borrow_value_from_other_engine(self):
        line = "ComfyUI 上限 15 秒，windowed_long_video 上限 15 秒。"
        errors = self.drift(line)
        self.assertEqual(len(errors), 1)
        self.assertIn("windowed_long_video", errors[0])

    def test_value_without_preceding_engine_is_ignored(self):
        line = "ComfyUI 当前工作流 15 秒；普通描述另说 12 秒。"
        self.assertEqual(self.drift(line), [])

    def test_frame_limit_uses_nearest_engine(self):
        self.assertEqual(
            self.drift("single_pass 651 帧，windowed_long_video 上限 651 帧。"), []
        )
        errors = self.drift("single_pass 651 帧，windowed_long_video 上限 600 帧。")
        self.assertEqual(len(errors), 1)
        self.assertIn("windowed_long_video", errors[0])


if __name__ == "__main__":
    unittest.main()