"""参考清单解析的三个真实缺陷（都来自 19 段舞蹈工程切换 Tela 时的实测）。

1. scope 写区间（`S01-S19`）以前不认，整片区间的身份锚点被静默跳过；
2. 同一个提示词标签出现两次（S13 的 `<Picture 2>` 是第二人物）时字典互相覆盖，
   后登记的赢，先登记的那张图凭空消失；
3. `<Audio 1>` 也登记在 assets 里，注进图片基线后被当成 `<Picture N>` 去校验，
   报「参考图不存在 xxx.mp3」。

这些函数是纯的，测试不启动模型、不写工程。
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def load_build():
    spec = importlib.util.spec_from_file_location(
        "h3_build_template_scope", REPO / "templates" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class ScopeRangeTests(unittest.TestCase):
    def setUp(self):
        self.build = load_build()

    def test_range_scope_hits_every_segment_in_it(self):
        for sid, idx in (("S01", 1), ("S13", 13), ("S19", 19)):
            self.assertTrue(self.build._scope_hits("S01-S19", sid, idx), sid)

    def test_range_scope_does_not_hit_outside(self):
        self.assertFalse(self.build._scope_hits("S02-S05", "S01", 1))
        self.assertFalse(self.build._scope_hits("S02-S05", "S06", 6))

    def test_other_separators_and_bare_numbers(self):
        self.assertTrue(self.build._scope_hits("S03~S07", "S05", 5))
        self.assertTrue(self.build._scope_hits("1-3", "S02", 2))
        self.assertTrue(self.build._scope_hits("S01, S13", "S13", 13))

    def test_ordinary_scopes_unchanged(self):
        self.assertTrue(self.build._scope_hits("S13", "S13", 13))
        self.assertTrue(self.build._scope_hits("全片", "S09", 9))
        self.assertFalse(self.build._scope_hits("S13", "S12", 12))


class DuplicateLabelTests(unittest.TestCase):
    def setUp(self):
        self.build = load_build()

    def test_same_label_keeps_both_assets(self):
        doc = {"assets": [
            {"label": "<Picture 2>", "source": "reference/lead.png", "scope": "S01-S19"},
            {"label": "<Picture 2>", "source": "reference/second.png", "scope": "S13"},
        ]}
        labels = self.build._map_assets(doc)
        files = {a["source"] for a in labels.values()}
        self.assertEqual(files, {"reference/lead.png", "reference/second.png"})
        # 按 label 精确查仍是第一条：per_segment.add 的旧写法不能断
        self.assertEqual(labels["<Picture 2>"]["source"], "reference/lead.png")
        self.assertIn("<Picture 2>#2", labels)

    def test_duplicate_entries_get_distinct_asset_ids(self):
        doc = {"assets": [
            {"label": "<Picture 2>", "source": "reference/lead.png"},
            {"label": "<Picture 2>", "source": "reference/second.png"},
        ]}
        labels = self.build._map_assets(doc)
        ids = [self.build._entry_from_asset(a, k)["asset_id"] for k, a in labels.items()]
        self.assertEqual(len(ids), len(set(ids)), ids)


class AudioAssetTests(unittest.TestCase):
    """`<Audio 1>` 不能进图片基线。"""

    def test_audio_label_skipped_in_baseline(self):
        src = (REPO / "templates" / "build.py").read_text(encoding="utf-8")
        # 基线循环里必须先跳过音频标签，再判 scope
        head = src.index("baseline = []")
        seg = src[head:head + 900]
        self.assertIn('startswith("<audio")', seg)
        self.assertLess(seg.index('startswith("<audio")'), seg.index("_scope_hits"))


if __name__ == "__main__":
    unittest.main()
