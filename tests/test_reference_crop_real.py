"""用真实 Pillow 做像素级裁剪验证（本机没装 Pillow 时跳过）。

前面的 test_reference_crop.py 用替身 PIL 验流程：越界、缓存、命名、双哈希。
这一组验的是「裁出来的图真的是那个区域」——四象限色块，裁右下角就必须全是右下角的颜色。
另外验缓存完整性：坏文件和尺寸不符的缓存都必须重裁，不能被当成有效缓存。

Run with: python -X utf8 -B -m pytest tests/test_reference_crop_real.py -q
"""
from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

try:
    from PIL import Image
except Exception:                      # noqa: BLE001
    Image = None


def build_module():
    spec = importlib.util.spec_from_file_location("h3build_crop_real",
                                                  REPO / "templates" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@unittest.skipIf(Image is None, "本机没有 Pillow：真实裁剪验证只在装了 Pillow 的环境跑")
class RealCropTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3cropreal_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "reference").mkdir(parents=True, exist_ok=True)
        src = self.root / "reference" / "quad.png"
        im = Image.new("RGB", (200, 200))
        # 左上红 / 右上绿 / 左下蓝 / 右下黄，边界在 (100,100)
        for x0, y0, x1, y1, rgb in ((0, 0, 100, 100, (255, 0, 0)),
                                    (100, 0, 200, 100, (0, 255, 0)),
                                    (0, 100, 100, 200, (0, 0, 255)),
                                    (100, 100, 200, 200, (255, 255, 0))):
            im.paste(rgb, (x0, y0, x1, y1))
        im.save(src)
        self.src = src
        self.build = build_module()

    def asset(self, **crop) -> dict:
        area = {"left": 100, "top": 0, "width": 100, "height": 100}
        area.update(crop)
        return {"asset_id": "<Picture 1>", "source": "reference/quad.png", "crop": area}

    def test_crop_lands_on_the_declared_pixels(self):
        e = self.asset()                                  # 右上角：纯绿
        self.assertEqual(self.build._materialize_crop(e, self.root), "")
        out = self.root / e["file"]
        with Image.open(out) as im:
            self.assertEqual(im.size, (100, 100))
            self.assertEqual(im.convert("RGB").getpixel((10, 10)), (0, 255, 0))
            self.assertEqual(im.convert("RGB").getpixel((90, 90)), (0, 255, 0))
        self.assertEqual(e["crop"], {"left": 100, "top": 0, "width": 100, "height": 100})
        self.assertEqual(e["file"], e["file"].replace("\\", "/"))
        self.assertTrue(e["file"].startswith("refs/cropped/"))
        self.assertNotEqual(e["source_sha256"], e["file_sha256"])
        self.assertTrue(self.src.is_file())               # 原图不动

    def test_bottom_right_quadrant_is_yellow(self):
        e = self.asset(left=100, top=100, width=100, height=100)
        self.assertEqual(self.build._materialize_crop(e, self.root), "")
        with Image.open(self.root / e["file"]) as im:
            self.assertEqual(im.convert("RGB").getpixel((5, 5)), (255, 255, 0))

    def test_rebuild_reuses_the_cached_file(self):
        e = self.asset()
        self.build._materialize_crop(e, self.root)
        first = self.root / e["file"]
        stamp = first.stat().st_mtime_ns
        e2 = self.asset()
        self.assertEqual(self.build._materialize_crop(e2, self.root), "")
        self.assertEqual((self.root / e2["file"]).stat().st_mtime_ns, stamp)

    def test_truncated_cache_is_rebuilt(self):
        e = self.asset()
        self.build._materialize_crop(e, self.root)
        out = self.root / e["file"]
        out.write_bytes(out.read_bytes()[:40])            # 半截 PNG
        e2 = self.asset()
        self.assertEqual(self.build._materialize_crop(e2, self.root), "")
        with Image.open(out) as im:
            self.assertEqual(im.size, (100, 100))

    def test_cache_with_wrong_size_is_rebuilt(self):
        e = self.asset()
        self.build._materialize_crop(e, self.root)
        out = self.root / e["file"]
        Image.new("RGB", (30, 30), (1, 2, 3)).save(out)   # 能打开但尺寸不符
        e2 = self.asset()
        self.assertEqual(self.build._materialize_crop(e2, self.root), "")
        with Image.open(out) as im:
            self.assertEqual(im.size, (100, 100))

    def test_out_of_bounds_reports_real_source_size(self):
        e = self.asset(left=150, top=150, width=100, height=100)
        err = self.build._materialize_crop(e, self.root)
        self.assertIn("越界", err)
        self.assertIn("200×200", err)


if __name__ == "__main__":
    unittest.main()
