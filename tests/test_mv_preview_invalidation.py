# -*- coding: utf-8 -*-
"""MV Director 2.0 M1.4: fingerprint must not invalidate a still because a neighbour's
writing-only context changed; neighbour context stays in the packet for prompt authoring."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import storyboard_preview as sp  # noqa: E402
from test_storyboard_preview import make_project  # noqa: E402


class PreviewInvalidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.project = make_project(self.root)
        self.project["mode"] = "dance"
        self.project["scenes"][0]["prompt"] = "detailed_description:\n[Shot 1] Hero enters.\n[Shot 2] At 00:02 Hero turns.\n[Shot 3] Hero raises arm.\n"
        self.storyboard = {
            "segments": [{"id": "S01", "shots": [
                {"shot_id": "D01", "visual_goal": "建立空间", "size": "wide",
                 "still_design": {"facts": "白裙舞者站在窗边", "composition": "人物在左，窗在右",
                                  "narrative": "开头建立"}},
                {"shot_id": "D02", "visual_goal": "旋转蓄势", "size": "medium",
                 "still_design": {"facts": "白裙舞者单脚支撑", "composition": "裙摆居中",
                                  "narrative": "蓄势"}},
                {"shot_id": "D03", "visual_goal": "旋转高潮", "size": "close",
                 "still_design": {"facts": "白裙舞者旋裙", "composition": "脸在中心",
                                  "narrative": "高潮"}},
            ]}],
        }
        self.save_storyboard()

    def save_storyboard(self):
        (self.root / "task/storyboard.json").write_text(
            json.dumps(self.storyboard, ensure_ascii=False), encoding="utf-8")

    def fp(self, number):
        return sp.content_fingerprint(self.root, self.project, self.project["scenes"][0], number, "hero")

    def test_neighbour_text_does_not_invalidate_this_still(self):
        before = {n: self.fp(n) for n in (1, 2, 3)}
        # Packet keeps neighbour context for writing.
        ctx1 = sp._still_context(self.root, self.project, self.project["scenes"][0], 1)
        self.assertEqual(ctx1["next_shot"]["shot_id"], "D02")

        self.storyboard["segments"][0]["shots"][1]["visual_goal"] = "旋转蓄势改为回眸"
        self.storyboard["segments"][0]["shots"][1]["still_design"]["narrative"] = "蓄势改为回眸"
        self.save_storyboard()

        self.assertEqual(self.fp(1), before[1])
        self.assertEqual(self.fp(3), before[3])
        self.assertNotEqual(self.fp(2), before[2])

    def test_own_still_design_still_invalidates_this_still(self):
        before1, before2 = self.fp(1), self.fp(2)
        self.storyboard["segments"][0]["shots"][1]["still_design"]["composition"] = "人物偏左，右侧留白"
        self.save_storyboard()
        self.assertNotEqual(self.fp(2), before2)
        self.assertEqual(self.fp(1), before1)


if __name__ == "__main__":
    unittest.main()
