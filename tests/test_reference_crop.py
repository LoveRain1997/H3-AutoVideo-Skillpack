"""确定性裁剪（crop）与 Job 级一镜到底。

覆盖补齐口径：
- 不裁剪的图完全不依赖 Pillow；声明 crop 才要求 Pillow，缺了就失败，绝不拿原图冒充；
- left/top/width/height 以原图左上角为原点、越界直接失败；
- 缓存键 = 原图内容哈希 + 区域，重复构建不重复裁剪；
- 同一原图的两个区域 = 两个不同参考资产，不会被按原始路径去重合并；
- reference-resolution 记录原图路径、区域、结果路径与哈希；
- 一镜到底：工程默认 normal、按 Job 覆盖，只给目标 Job 注入；Tela 一律拒绝。

Run with: python -X utf8 -B -m pytest tests/test_reference_crop.py -q
"""
from __future__ import annotations

import importlib.util
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TESTS = REPO / "tests"
for p in (str(REPO), str(TESTS)):
    if p not in sys.path:
        sys.path.insert(0, p)
from tests.test_build_template import SOURCE_GRAPH, Task  # noqa: E402
from tests.test_reference_resolution import list_config  # noqa: E402

TAKE_MARK = "=== SINGLE-TAKE CONSTRAINT (script-generated; do not edit by hand) ==="

FAKE_PIL = '''
"""测试用的最小 PIL 替身：只做裁剪分支需要的四件事（open/size/crop/save）。"""
import builtins
import os
import struct

LOG = os.environ.get("FAKE_PIL_LOG")


class _Image:
    def __init__(self, path):
        self.path = str(path)
        with builtins.open(path, "rb") as f:
            head = f.read(33)
        self.size = struct.unpack(">II", head[16:24]) if head[12:16] == b"IHDR" else (640, 480)
        self.box = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def convert(self, mode):
        return self

    def crop(self, box):
        self.box = box
        return self

    def verify(self):
        return None

    def save(self, path, fmt=None):
        left, top, right, bottom = self.box
        w, h = right - left, bottom - top

        def chunk(tag, body):
            import zlib
            return (struct.pack(">I", len(body)) + tag + body
                    + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF))

        ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
        with builtins.open(path, "wb") as f:
            f.write(b"\\x89PNG\\r\\n\\x1a\\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b""))
        if LOG:
            with builtins.open(LOG, "a", encoding="utf-8") as f:
                f.write(os.path.basename(str(path)) + "\\n")


def open(path):
    return _Image(path)
'''

CHAR = {"label": "<Picture 1>", "role": "identity_costume", "source": "reference/char.png",
        "controls": ["identity"], "preserve": ["face"], "forbid": ["new props"],
        "scope": "全片"}
SCENE = {"label": "<Picture 2>", "role": "environment", "source": "reference/scene.png",
         "controls": ["environment"], "preserve": ["layout"], "forbid": ["new characters"],
         "scope": "全片"}


def png_bytes(w: int, h: int) -> bytes:
    """只含 IHDR + IEND 的合法 PNG：足够读出尺寸，够验证越界。"""
    def chunk(tag: bytes, body: bytes) -> bytes:
        return (struct.pack(">I", len(body)) + tag + body
                + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")


class CropTestBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3crop_")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.task = Task(base / "proj")
        self.log = base / "crop.log"
        self.fakepil = self._fake_pil(base)
        self.task.json("task/workflow_source.api.json", SOURCE_GRAPH)
        self.task.json("task/drama/drama-plan.json", {"scenes": []})
        self.task.prompts(["S01", "S02", "S03", "S04"], pics="the dancer")
        for rel in ("reference/char.png", "reference/scene.png"):
            p = self.task.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(png_bytes(1024, 1536))

    def _fake_pil(self, base: Path) -> Path:
        root = base / "fakepil"
        pkg = root / "PIL"
        pkg.mkdir(parents=True)
        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "Image.py").write_text(FAKE_PIL, encoding="utf-8")
        return root

    def reference_map(self, assets, per_segment=None) -> None:
        self.task.json("task/reference-map.json", {
            "schema": "reference-map/v1",
            "references": [{"picture": 1, "file": "reference/char.png",
                            "role": "identity_costume"}],
            "assets": assets,
            "per_segment": per_segment or {},
        })

    def env(self, with_pillow: bool = True) -> dict:
        env = {"H3AV_DISABLE_TELA_PROBE": "1", "FAKE_PIL_LOG": str(self.log)}
        if with_pillow:
            env["PYTHONPATH"] = str(self.fakepil)
        return env

    def build(self, cfg, *, with_pillow: bool = True):
        self.task.json("task/build-config.json", cfg)
        return self.task.build(env_extra=self.env(with_pillow))

    def resolution(self) -> dict:
        return json.loads((self.task.root / "reference-resolution.json").read_text(encoding="utf-8"))

    def seg(self, proj: dict, sid: str) -> dict:
        return next(s for s in proj["scenes"] if s["id"] == sid)

    def refs(self, sid: str) -> list[dict]:
        return self.resolution()["segments"][sid]["references"]

    def crop_log(self) -> list[str]:
        if not self.log.is_file():
            return []
        return [x for x in self.log.read_text(encoding="utf-8").splitlines() if x.strip()]


class CropTests(CropTestBase):
    def cropped_asset(self, **crop) -> dict:
        area = {"left": 0, "top": 0, "width": 512, "height": 768}
        area.update(crop)
        return dict(CHAR, crop=area)

    def test_plain_image_needs_no_pillow(self):
        self.reference_map([CHAR, SCENE])
        code, out = self.build(list_config(reference_assist={"enabled": True}),
                               with_pillow=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.crop_log(), [])
        self.assertFalse((self.task.root / "refs" / "cropped").exists())

    def test_crop_writes_deterministic_copy_and_records_provenance(self):
        self.reference_map([self.cropped_asset(left=100, top=200), SCENE])
        code, out = self.build(list_config())
        self.assertEqual(code, 0, out)
        refs = self.refs("S02")
        first = refs[0]
        self.assertEqual(first["source"], "reference/char.png")
        self.assertEqual(first["crop"], {"left": 100, "top": 200, "width": 512, "height": 768})
        self.assertTrue(first["file"].startswith("refs/cropped/"))
        self.assertTrue(first["file"].endswith("_100_200_512x768.png"))
        self.assertTrue((self.task.root / first["file"]).is_file())
        self.assertEqual(len(first["source_sha256"]), 64)
        self.assertEqual(len(first["file_sha256"]), 64)
        self.assertIn(first["file"], self.seg(self.task.project(), "S02")["ref_files"])
        self.assertEqual(len(self.crop_log()), 1)

    def test_crop_is_cached_across_rebuilds(self):
        self.reference_map([self.cropped_asset(), SCENE])
        cfg = list_config()
        self.assertEqual(self.build(cfg)[0], 0)
        first = self.refs("S02")[0]["file"]
        self.assertEqual(self.build(cfg)[0], 0)
        self.assertEqual(self.refs("S02")[0]["file"], first)
        self.assertEqual(len(self.crop_log()), 1)      # 第二次没再裁

    def test_crop_out_of_bounds_is_rejected(self):
        self.reference_map([self.cropped_asset(left=800, top=0, width=512, height=768), SCENE])
        code, out = self.build(list_config())
        self.assertEqual(code, 1, out)
        self.assertIn("越界", out)
        self.assertIn("1024×1536", out)

    def test_crop_without_pillow_fails_instead_of_using_the_original(self):
        try:
            import PIL  # noqa: F401
        except Exception:                       # noqa: BLE001
            pass
        else:
            self.skipTest("本机装了 Pillow，测不到“缺 Pillow”分支")
        self.reference_map([self.cropped_asset(), SCENE])
        code, out = self.build(list_config(), with_pillow=False)
        self.assertEqual(code, 1, out)
        self.assertIn("没有 Pillow", out)
        self.assertFalse((self.task.root / "project.json").exists())
        self.assertEqual(self.crop_log(), [])

    def test_two_regions_of_one_source_stay_two_assets(self):
        wide = dict(self.cropped_asset(left=0, top=0, width=512, height=768),
                    label="<Picture 3>")
        close = dict(self.cropped_asset(left=256, top=384, width=256, height=384),
                     label="<Picture 4>")
        self.reference_map([CHAR, wide, close, SCENE])
        code, out = self.build(list_config())
        self.assertEqual(code, 0, out)
        files = [r["file"] for r in self.refs("S02")]
        self.assertEqual(len(files), 4, files)
        self.assertEqual(len(set(files)), 4)
        self.assertTrue(files[1].endswith("_0_0_512x768.png"))
        self.assertTrue(files[2].endswith("_256_384_256x384.png"))
        self.assertEqual(len(self.crop_log()), 2)

    def test_same_region_from_two_labels_is_still_deduped(self):
        twin = dict(self.cropped_asset(), label="<Picture 3>")
        self.reference_map([self.cropped_asset(), twin, SCENE])
        code, out = self.build(list_config())
        self.assertEqual(code, 0, out)
        files = [r["file"] for r in self.refs("S02")]
        self.assertEqual(len(files), len(set(files)))
        self.assertEqual(len(self.crop_log()), 1)

    def test_broken_cache_file_is_rebuilt_instead_of_trusted(self):
        self.reference_map([self.cropped_asset(), SCENE])
        cfg = list_config()
        self.assertEqual(self.build(cfg)[0], 0)
        out = self.task.root / self.refs("S02")[0]["file"]
        out.write_bytes(b"not a png at all")          # 模拟中断留下的半截文件
        code, log = self.build(cfg)
        self.assertEqual(code, 0, log)
        self.assertEqual(len(self.crop_log()), 2)
        self.assertTrue(out.read_bytes().startswith(b"\x89PNG"))

    def test_cache_with_wrong_size_is_rebuilt(self):
        self.reference_map([self.cropped_asset(), SCENE])
        cfg = list_config()
        self.assertEqual(self.build(cfg)[0], 0)
        out = self.task.root / self.refs("S02")[0]["file"]
        out.write_bytes(png_bytes(10, 10))            # 能打开，但尺寸与声明不符
        code, log = self.build(cfg)
        self.assertEqual(code, 0, log)
        self.assertEqual(len(self.crop_log()), 2)


class JobLevelTakeTests(CropTestBase):
    def test_job_override_only_touches_that_job(self):
        self.reference_map([CHAR, SCENE])
        cfg = list_config()
        cfg["scenes"]["overrides"] = {"S02": {"shot_execution": {"mode": "single_take"}}}
        code, out = self.build(cfg)
        self.assertEqual(code, 0, out)
        proj = self.task.project()
        self.assertIn(TAKE_MARK, self.seg(proj, "S02")["prompt"])
        self.assertNotIn(TAKE_MARK, self.seg(proj, "S01")["prompt"])
        self.assertNotIn(TAKE_MARK, self.seg(proj, "S03")["prompt"])
        seg = self.resolution()["segments"]
        self.assertEqual(seg["S02"]["shot_execution"],
                         {"mode": "single_take", "source": "job", "injected": True})
        self.assertEqual(seg["S01"]["shot_execution"]["mode"], "normal")
        self.assertFalse(seg["S01"]["shot_execution"]["injected"])

    def test_project_default_single_take_applies_to_every_job(self):
        self.reference_map([CHAR, SCENE])
        code, out = self.build(list_config(shot_execution={"mode": "single_take"}))
        self.assertEqual(code, 0, out)
        proj = self.task.project()
        for sid in ("S01", "S02", "S03", "S04"):
            self.assertIn(TAKE_MARK, self.seg(proj, sid)["prompt"])
        self.assertEqual(self.resolution()["segments"]["S03"]["shot_execution"]["source"],
                         "project")

    def test_explicit_project_normal_is_still_reported_as_project(self):
        """工程显式写 normal，来源要记 project；不能因为它等于默认值就写 default。"""
        self.reference_map([CHAR, SCENE])
        code, out = self.build(list_config(shot_execution={"mode": "normal"}))
        self.assertEqual(code, 0, out)
        seg = self.resolution()["segments"]
        for sid in ("S01", "S02"):
            self.assertEqual(seg[sid]["shot_execution"]["mode"], "normal")
            self.assertEqual(seg[sid]["shot_execution"]["source"], "project")

    def test_missing_project_default_is_reported_as_default(self):
        self.reference_map([CHAR, SCENE])
        self.assertEqual(self.build(list_config())[0], 0)
        seg = self.resolution()["segments"]
        self.assertEqual(seg["S01"]["shot_execution"]["source"], "default")

    def test_orphan_override_is_reported_not_silently_ignored(self):
        self.reference_map([CHAR, SCENE])
        cfg = list_config()
        cfg["scenes"]["overrides"] = {"S99": {"shot_execution": {"mode": "single_take"}}}
        code, out = self.build(cfg)
        self.assertEqual(code, 0, out)
        self.assertIn("段级覆盖指向不存在的段", out)
        self.assertIn("S99", out)
        proj = self.task.project()
        for sid in ("S01", "S02", "S03", "S04"):
            self.assertNotIn(TAKE_MARK, self.seg(proj, sid)["prompt"])

    def test_take_in_defaults_is_rejected(self):
        self.reference_map([CHAR, SCENE])
        cfg = list_config()
        cfg["scenes"]["defaults"] = {"seed": 336, "shot_execution": {"mode": "single_take"}}
        code, out = self.build(cfg)
        self.assertEqual(code, 1, out)
        self.assertIn("不能写在 scenes.defaults", out)

    def _build_module(self):
        spec = importlib.util.spec_from_file_location("h3build_under_test",
                                                      REPO / "templates" / "build.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_tela_allows_single_take_project_default(self):
        mod = self._build_module()
        cfg = {"shot_execution": {"mode": "single_take"}}
        project = {"scenes": [{"id": "S01", "prompt": "body"}]}
        mod.apply_reference_resolution(cfg, project, self.task.root, "tela", {}, {})
        self.assertIn(TAKE_MARK, project["scenes"][0]["prompt"])

    def test_tela_allows_job_level_single_take(self):
        mod = self._build_module()
        cfg = {"scenes": {"overrides": {"S02": {"shot_execution": {"mode": "single_take"}}}}}
        project = {"scenes": [{"id": "S01", "prompt": "body"},
                              {"id": "S02", "prompt": "body"}]}
        mod.apply_reference_resolution(cfg, project, self.task.root, "tela", {}, {})
        self.assertNotIn(TAKE_MARK, project["scenes"][0]["prompt"])
        self.assertIn(TAKE_MARK, project["scenes"][1]["prompt"])


class MediaRefTests(CropTestBase):
    """动作迁移的引导视频登记在 reference-map 里，但它不是图片槽里的东西。

    实测来源：19 段舞蹈工程切 Tela 后，一份 motion_transfer 工程的
    `<Video 1>`（reference/motion_S01.mp4）被并进 ref_files，
    Runner 预检报「参考图 .mp4 的扩展名 Tela 不认」而中止。
    """

    VIDEO = {"label": "<Video 1>", "role": "motion", "source": "reference/motion.mp4",
             "controls": ["choreography", "timing"], "preserve": ["arrival frames"],
             "forbid": ["identity", "costume"], "scope": "全片"}

    def setUp(self):
        super().setUp()
        p = self.task.root / "reference" / "motion.mp4"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 2048)

    def test_video_never_enters_picture_slots(self):
        self.reference_map([CHAR, self.VIDEO])
        code, out = self.build(list_config())
        self.assertEqual(code, 0, out)
        files = self.seg(self.task.project(), "S01")["ref_files"]
        self.assertFalse([f for f in files if f.endswith(".mp4")], files)
        self.assertIn("reference/char.png", files)

    def test_video_is_recorded_as_media_ref_not_reference(self):
        self.reference_map([CHAR, self.VIDEO])
        self.assertEqual(self.build(list_config())[0], 0)
        seg = self.resolution()["segments"]["S01"]
        self.assertFalse([r for r in seg["references"] if r["file"].endswith(".mp4")])
        self.assertTrue([r for r in seg["media_refs"] if r["file"].endswith(".mp4")])


if __name__ == "__main__":
    unittest.main()
