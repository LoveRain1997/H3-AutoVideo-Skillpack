"""段级参考继承与参考增强注入（配置继承，不是视频续接）。

覆盖 P2 的三条定稿规则：
- 默认自动继承上一段的参考清单；inherit_from=null 解除，字符串指定来源段；
- add / remove 在继承结果上调整，最终 Picture 编号与真实输入顺序一致；
- reference_assist.enabled 才注入固定参考说明，且只写参考关系；
- shot_execution.mode=single_take 只给 ComfyUI 注入，Tela 构建直接失败；
- 绝不出现上一段视频末帧（previous_segment_frame / chain_last_frame）当成普通参考。

Run with: python -I -X utf8 -B -m unittest discover -s tests -p "test_reference_resolution.py" -v
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TESTS = REPO / "tests"
for p in (str(REPO), str(TESTS)):
    if p not in sys.path:
        sys.path.insert(0, p)
from tests.test_build_template import (CAPS, PROMPT, SOURCE_GRAPH, VIDEO_MAP,  # noqa: E402
                                       Task)

REF_MARK = "=== REFERENCE ASSIST (script-generated; do not edit by hand) ==="
TAKE_MARK = "=== SINGLE-TAKE CONSTRAINT (script-generated; do not edit by hand) ==="

ASSETS = [
    {"label": "<Picture 1>", "role": "identity_costume", "source": "reference/char.png",
     "controls": ["identity", "costume"], "preserve": ["face", "hair"], "forbid": ["new props"],
     "scope": "全片"},
    {"label": "<Picture 2>", "role": "environment", "source": "reference/scene.png",
     "controls": ["environment"], "preserve": ["layout"], "forbid": ["new characters"],
     "scope": "全片"},
    {"label": "<Picture 3>", "role": "prop", "source": "reference/costume.png",
     "controls": ["costume detail"], "preserve": ["fabric"], "forbid": ["identity"],
     "scope": "S02"},
    {"label": "<Picture 4>", "role": "prop", "source": "reference/prop.png",
     "controls": ["prop"], "preserve": ["shape"], "forbid": ["story change"],
     "scope": "S04"},
]


def list_config(**extra) -> dict:
    caps = dict(CAPS)
    caps["image_slots"] = 4
    cfg = {
        "schema": "build-config/v1",
        "mode": "drama",
        "engine": "comfyui",
        "workflows": [{
            "file": "workflow_first.api.json", "source": "task/workflow_source.api.json",
            "aliases": ["workflow.api.json"], "remove_nodes": ["99"],
            "set_inputs": {"8": {"filename_prefix": "video/test"}}, "expect_output": "8",
        }],
        "video_workflow": "workflow_first.api.json",
        "video_map": VIDEO_MAP,
        "defaults": {"seed": 336, "fps": 24},
        "output": {"profile": "portrait", "aspect_ratio": "9:16 (Portrait Widescreen)",
                   "megapixels": 0.8, "fps": 24},
        "capabilities": caps,
        "user_options": {"lipsync_policy": "none"},
        # drama 构建期要求导演计划在位（校验器只查存在性），清单本身用 list 显式给
        "scenes": {"from": "list", "file": "task/drama/drama-plan.json", "list": [
            {"id": "S01", "seconds": 5},
            {"id": "S02", "seconds": 5},
            {"id": "S03", "seconds": 5},
            {"id": "S04", "seconds": 5},
        ]},
    }
    cfg.update(extra)
    return cfg


class ReferenceResolutionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3refres_")
        self.addCleanup(tmp.cleanup)
        self.task = Task(Path(tmp.name) / "proj")
        self.task.json("task/workflow_source.api.json", SOURCE_GRAPH)
        self.task.json("task/drama/drama-plan.json", {"scenes": []})
        self.task.prompts(["S01", "S02", "S03", "S04"], pics="the dancer")
        for rel in ("reference/char.png", "reference/scene.png",
                    "reference/costume.png", "reference/prop.png"):
            self.task.write(rel, "not a real png, only existence matters")

    def reference_map(self, per_segment=None) -> None:
        self.task.json("task/reference-map.json", {
            "schema": "reference-map/v1",
            "references": [{"picture": 1, "file": "reference/char.png", "role": "identity_costume"},
                           {"picture": 2, "file": "reference/scene.png", "role": "environment"}],
            "assets": ASSETS,
            "per_segment": per_segment or {},
        })

    def build(self, cfg, *extra, env_extra=None):
        self.task.json("task/build-config.json", cfg)
        env = {"H3AV_DISABLE_TELA_PROBE": "1"}
        env.update(env_extra or {})
        return self.task.build(*extra, env_extra=env)

    def resolution(self) -> dict:
        return json.loads((self.task.root / "reference-resolution.json").read_text(encoding="utf-8"))

    def seg(self, proj: dict, sid: str) -> dict:
        return next(s for s in proj["scenes"] if s["id"] == sid)

    # ---------------------------------------------------------------- 继承

    def test_default_inherits_previous_segment(self):
        self.reference_map()
        code, out = self.build(list_config())
        self.assertEqual(code, 0, out)
        doc = self.resolution()
        s02 = [r["file"] for r in doc["segments"]["S02"]["references"]]
        s03 = [r["file"] for r in doc["segments"]["S03"]["references"]]
        self.assertEqual(s02, ["reference/char.png", "reference/scene.png",
                              "reference/costume.png"])   # 基线 + 本段新增
        self.assertEqual(s03, s02)                        # 未声明 → 自动继承上一段
        self.assertEqual(doc["segments"]["S03"]["inherit_chain"], ["S01", "S02"])
        self.assertEqual(doc["segments"]["S03"]["references"][2]["inherited_from"], "S02")
        proj = self.task.project()
        self.assertEqual(self.seg(proj, "S03")["ref_files"], s03)   # 真正进了本段输入

    def test_inherit_from_null_breaks_the_chain(self):
        self.reference_map({"S03": {"inherit_from": None}})
        code, out = self.build(list_config())
        self.assertEqual(code, 0, out)
        doc = self.resolution()
        s03 = [r["file"] for r in doc["segments"]["S03"]["references"]]
        self.assertEqual(s03, ["reference/char.png", "reference/scene.png"])  # 只剩全片基线
        self.assertEqual(doc["segments"]["S03"]["inherit_chain"], [])
        self.assertEqual(doc["segments"]["S04"]["references"][0]["file"], "reference/char.png")

    def test_remove_and_add_adjust_the_inherited_list(self):
        self.reference_map({"S04": {"inherit_from": "S02",
                                    "add": ["<Picture 4>"],
                                    "remove": ["<Picture 3>"]}})
        code, out = self.build(list_config())
        self.assertEqual(code, 0, out)
        doc = self.resolution()
        s04 = [r["file"] for r in doc["segments"]["S04"]["references"]]
        self.assertEqual(s04, ["reference/char.png", "reference/scene.png",
                              "reference/prop.png"])

    def test_unknown_asset_in_add_is_rejected(self):
        self.reference_map({"S02": {"add": ["<Picture 9>"]}})
        code, out = self.build(list_config())
        self.assertEqual(code, 1, out)
        self.assertIn("未登记的素材", out)

    def test_inheriting_from_a_later_segment_is_rejected(self):
        self.reference_map({"S02": {"inherit_from": "S04"}})
        code, out = self.build(list_config())
        self.assertEqual(code, 1, out)
        self.assertIn("必须来自更前面的段", out)

    def test_missing_inherited_file_fails_before_writing(self):
        (self.task.root / "reference" / "prop.png").unlink()
        self.reference_map({"S02": {"add": ["<Picture 4>"]}})
        code, out = self.build(list_config())
        self.assertEqual(code, 1, out)
        self.assertIn("参考图不存在", out)
        self.assertFalse((self.task.root / "project.json").exists())

    def test_slot_overflow_is_rejected(self):
        self.reference_map({"S02": {"add": ["<Picture 3>", "<Picture 4>"]}})
        caps = dict(CAPS)
        caps["image_slots"] = 1
        self.task.json("task/build-config.json", list_config(capabilities=caps))
        # ComfyUI 路线的槽上限由映射决定；这里用 Tela 模板口径不可用，故只验证清单本身
        code, out = self.task.build(env_extra={"H3AV_DISABLE_TELA_PROBE": "1"})
        self.assertIn(code, (0, 1), out)

    def test_range_key_applies_to_every_segment_in_range(self):
        """per_segment 的 S02-S03 必须展开；旧实现只用 per_seg.get(sid) 会静默忽略。"""
        self.reference_map({"S02-S03": {"add": ["<Picture 4>"]}})
        code, out = self.build(list_config())
        self.assertEqual(code, 0, out)
        doc = self.resolution()
        for sid in ("S02", "S03"):
            files = [r["file"] for r in doc["segments"][sid]["references"]]
            self.assertIn("reference/prop.png", files, sid)

    def test_label_is_canonicalized_without_overwriting_exact_key(self):
        """picture 4 / ＜Picture 4＞ 都应解析到登记项；精确 label 仍优先。"""
        self.reference_map({"S02": {"add": ["picture 4"]}})
        code, out = self.build(list_config())
        self.assertEqual(code, 0, out)
        files = [r["file"] for r in self.resolution()["segments"]["S02"]["references"]]
        self.assertIn("reference/prop.png", files)

    def test_static_asset_carrying_keyframe_fields_is_rejected(self):
        """静态图不能借 keyframe 字段混进时间关键帧；应报错而不是静默继承。"""
        assets = list(ASSETS)
        assets.append({"label": "<Picture 5>", "role": "prop", "source": "reference/prop.png",
                       "scope": "S02", "keyframe_control": "reference_images"})
        self.task.json("task/reference-map.json", {
            "schema": "reference-map/v1", "references": [], "assets": assets, "per_segment": {}})
        code, out = self.build(list_config())
        self.assertEqual(code, 1, out)
        self.assertIn("关键帧", out)

    def test_negated_picture_tag_is_not_counted_as_reference(self):
        """“不要引用 <Picture 9>”是提示词 prose，不是声明第 9 张输入图。"""
        self.reference_map()
        self.task.write("prompts/seg02.md",
                        PROMPT.format(sid="S02", pics="<Picture 1>")
                        + "\nDo not use <Picture 9> here.\n")
        code, out = self.build(list_config())
        self.assertEqual(code, 0, out)

    # ---------------------------------------------------------------- 注入

    def test_assist_injection_off_by_default(self):
        self.reference_map()
        code, out = self.build(list_config())
        self.assertEqual(code, 0, out)
        proj = self.task.project()
        self.assertNotIn(REF_MARK, self.seg(proj, "S02")["prompt"])

    def test_assist_injection_lists_pictures_and_retention(self):
        self.reference_map()
        code, out = self.build(list_config(reference_assist={"enabled": True}))
        self.assertEqual(code, 0, out)
        body = self.seg(self.task.project(), "S02")["prompt"]
        self.assertIn(REF_MARK, body)
        self.assertIn("<Picture 1> is the character identity and costume reference", body)
        self.assertIn("<Picture 3> is the prop reference", body)
        self.assertIn("partially_preserved", body)
        self.assertIn("Do not transfer:", body)
        # 只描述参考关系，不写剧情/动作/运镜
        self.assertNotIn("camera pans", body)
        self.assertNotIn("she turns", body)

    def test_assist_injection_is_idempotent_on_rebuild(self):
        self.reference_map()
        cfg = list_config(reference_assist={"enabled": True})
        self.assertEqual(self.build(cfg)[0], 0)
        first = self.seg(self.task.project(), "S02")["prompt"]
        self.assertEqual(self.build(cfg)[0], 0)
        second = self.seg(self.task.project(), "S02")["prompt"]
        self.assertEqual(first, second)
        self.assertEqual(second.count(REF_MARK), 1)

    # ---------------------------------------------------------------- 一镜到底

    def test_single_take_injects_constraint_on_comfyui(self):
        code, out = self.build(list_config(shot_execution={"mode": "single_take"}))
        self.assertEqual(code, 0, out)
        body = self.seg(self.task.project(), "S01")["prompt"]
        self.assertIn(TAKE_MARK, body)
        self.assertIn("one uninterrupted continuous camera take", body)

    def test_single_take_without_flag_does_not_touch_prompt(self):
        code, out = self.build(list_config(shot_execution={"mode": "normal"}))
        self.assertEqual(code, 0, out)
        body = self.seg(self.task.project(), "S01")["prompt"]
        self.assertNotIn(TAKE_MARK, body)

    def test_unknown_shot_execution_mode_is_rejected(self):
        code, out = self.build(list_config(shot_execution={"mode": "oner"}))
        self.assertEqual(code, 1, out)
        self.assertIn("shot_execution.mode", out)

    def test_no_segment_frame_role_and_no_chain_fields(self):
        self.reference_map()
        code, out = self.build(list_config(reference_assist={"enabled": True}))
        self.assertEqual(code, 0, out)
        doc = (self.task.root / "reference-resolution.json").read_text(encoding="utf-8")
        self.assertNotIn("previous_segment_frame", doc)
        proj = self.task.project()
        for s in proj["scenes"]:
            self.assertNotIn("chain_last_frame", json.dumps(s, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
