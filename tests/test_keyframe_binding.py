"""连续镜头多关键帧：人物唯一性与时间绑定。

Run with: python -I -X utf8 -B -m unittest discover -s tests -p "test_keyframe_binding.py" -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TESTS = REPO / "tests"
for p in (str(REPO), str(TESTS)):
    if p not in sys.path:
        sys.path.insert(0, p)
from tests.test_build_template import CAPS, PROMPT, SOURCE_GRAPH, VIDEO_MAP, Task  # noqa: E402

MARK = "=== KEYFRAME TEMPORAL BINDING (script-generated; do not edit by hand) ==="


def config() -> dict:
    caps = dict(CAPS)
    caps["image_slots"] = 4
    return {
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
        "scenes": {"from": "list", "file": "task/drama/drama-plan.json", "list": [
            {"id": "S01", "seconds": 5},
            {"id": "S02", "seconds": 5},
        ]},
    }


def kf(n: int, *, subject: str = "<Subject 1>", instance: str = "CHAR-001-INST-01",
       kind: str | None = "primary", order: int | None = None,
       pos: float | None = None, role: str | None = None,
       control: str = "reference_images") -> dict:
    return {
        "label": f"<Picture {n}>",
        "role": "pose_structure",
        "source": f"reference/kf{n}.png",
        "controls": ["pose", "action"],
        "preserve": ["identity", "body"],
        "forbid": ["new people"],
        "scope": "S01",
        "character_id": "CHAR-001",
        "shot_id": "SHOT-012",
        "instance_id": instance,
        **({"instance_kind": kind} if kind else {}),
        "subject_binding": subject,
        "keyframe_order": n if order is None else order,
        "time_position": (n - 1) / 2 if pos is None else pos,
        "temporal_role": role or ("start" if n == 1 else "end" if n == 3 else "intermediate"),
        "keyframe_control": control,
    }


class KeyframeBindingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3kf_")
        self.addCleanup(tmp.cleanup)
        self.task = Task(Path(tmp.name) / "proj")
        self.task.json("task/workflow_source.api.json", SOURCE_GRAPH)
        self.task.json("task/drama/drama-plan.json", {"scenes": []})
        self.task.prompts(["S01", "S02"], pics="the woman")
        for n in (1, 2, 3):
            self.task.write(f"reference/kf{n}.png", "placeholder")

    def reference_map(self, assets):  # noqa: N802
        self.task.json("task/reference-map.json", {
            "schema": "reference-map/v1",
            "references": [{"picture": n, "file": f"reference/kf{n}.png",
                            "role": "pose_structure"} for n in (1, 2, 3)],
            "assets": assets,
            "per_segment": {},
        })

    def build(self):
        self.task.json("task/build-config.json", config())
        return self.task.build(env_extra={"H3AV_DISABLE_TELA_PROBE": "1"})

    def project(self) -> dict:
        return self.task.project()

    def test_three_keyframes_are_one_person_and_inject_temporal_block(self):
        self.reference_map([kf(1), kf(2), kf(3)])
        code, out = self.build()
        self.assertEqual(code, 0, out)
        doc = json.loads((self.task.root / "reference-resolution.json").read_text(encoding="utf-8"))
        groups = doc["segments"]["S01"]["keyframe_groups"]
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["character_id"], "CHAR-001")
        self.assertEqual(groups[0]["subject_binding"], "<Subject 1>")
        self.assertEqual(groups[0]["instance_ids"], ["CHAR-001-INST-01"])
        self.assertEqual([x["keyframe_order"] for x in groups[0]["keyframes"]], [1, 2, 3])
        body = next(s for s in self.project()["scenes"] if s["id"] == "S01")["prompt"]
        self.assertIn(MARK, body)
        self.assertIn("single visible performer instance", body)
        self.assertIn("ordinary Picture references (soft temporal ordering)", body)
        self.assertIn("not separate people", body)

    def test_same_character_with_two_subjects_is_rejected(self):
        self.reference_map([kf(1), kf(2, subject="<Subject 2>"), kf(3, subject="<Subject 2>")])
        code, out = self.build()
        self.assertEqual(code, 1, out)
        self.assertIn("多个 Subject", out)

    def test_two_primary_instances_are_rejected(self):
        self.reference_map([kf(1), kf(2, instance="CHAR-001-INST-02"),
                  kf(3, instance="CHAR-001-INST-02")])
        code, out = self.build()
        self.assertEqual(code, 1, out)
        self.assertIn("多个 primary 可见实例", out)

    def test_declared_reflection_is_allowed(self):
        self.reference_map([kf(1), kf(2, instance="CHAR-001-INST-02", kind="reflection"),
                  kf(3, instance="CHAR-001-INST-02", kind="reflection")])
        code, out = self.build()
        self.assertEqual(code, 0, out)
        doc = json.loads((self.task.root / "reference-resolution.json").read_text(encoding="utf-8"))
        group = doc["segments"]["S01"]["keyframe_groups"][0]
        self.assertEqual(group["primary_instance"], "CHAR-001-INST-01")
        self.assertEqual(group["instance_kinds"]["CHAR-001-INST-02"], "reflection")

    def test_missing_shot_id_is_rejected(self):
        a = kf(1)
        a.pop("shot_id")
        self.reference_map([a])
        code, out = self.build()
        self.assertEqual(code, 1, out)
        self.assertIn("shot_id", out)

    def test_native_keyframe_without_engine_evidence_is_rejected(self):
        self.reference_map([kf(1, control="native_keyframe"),
                            kf(2, control="native_keyframe"),
                            kf(3, control="native_keyframe")])
        code, out = self.build()
        self.assertEqual(code, 1, out)
        self.assertIn("原生时间码关键帧", out)
        self.assertIn("native_keyframe", out)

    def test_native_keyframe_with_real_timecode_slot_is_accepted(self):
        graph = dict(SOURCE_GRAPH)
        graph["300"] = {"class_type": "SomeH3Node",
                        "inputs": {"native_keyframe": "frames.json"}}
        self.task.json("task/workflow_source.api.json", graph)
        self.reference_map([kf(1, control="native_keyframe"),
                            kf(2, control="native_keyframe"),
                            kf(3, control="native_keyframe")])
        code, out = self.build()
        self.assertEqual(code, 0, out)
        body = next(s for s in self.project()["scenes"] if s["id"] == "S01")["prompt"]
        self.assertIn("native temporal keyframes", body)
        self.assertNotIn("soft temporal ordering", body)

    def test_opening_keyframe_must_be_order_one_at_zero(self):
        self.reference_map([kf(1, role="opening_keyframe", order=2, pos=0.2)])
        code, out = self.build()
        self.assertEqual(code, 1, out)
        self.assertIn("开场关键帧", out)
        self.assertIn("keyframe_order=1", out)
        self.assertIn("time_position 必须是 0", out)

    def test_opening_keyframe_with_real_first_frame_slot_is_native(self):
        graph = dict(SOURCE_GRAPH)
        graph["300"] = {"class_type": "SomeH3Node",
                        "inputs": {"first_frame": "opening.png"}}
        self.task.json("task/workflow_source.api.json", graph)
        opening = kf(1, role="opening_keyframe", order=1, pos=0.0,
                     control="native_keyframe")
        opening.pop("scope", None)
        opening["effective_scope"] = ["job:S01"]
        self.reference_map([opening])
        code, out = self.build()
        self.assertEqual(code, 0, out)
        sc = next(s for s in self.project()["scenes"] if s["id"] == "S01")
        self.assertEqual(sc["first_frame"], "reference/kf1.png")
        self.assertEqual(sc["generation_strategy"]["keyframes"]["first"]["asset_id"],
                         "<Picture 1>")
        self.assertNotIn("reference/kf1.png", sc.get("ref_files") or [])
        doc = json.loads((self.task.root / "reference-resolution.json").read_text(encoding="utf-8"))
        seg = doc["segments"]["S01"]
        self.assertEqual(seg["references"], [])
        self.assertEqual(len(seg["frame_conditions"]), 1)
        self.assertEqual(seg["frame_conditions"][0]["temporal_role"], "opening_keyframe")
        self.assertIn("native first-frame conditioning", sc["prompt"])

    def test_opening_keyframe_scope_all_is_rejected(self):
        a = kf(1, role="opening_keyframe", order=1, pos=0.0,
               control="native_keyframe")
        a["scope"] = "all"
        self.reference_map([a])
        code, out = self.build()
        self.assertEqual(code, 1, out)
        self.assertIn("不能写 all/全片", out)

    def test_opening_soft_reference_does_not_claim_first_frame(self):
        self.reference_map([kf(1, role="opening_keyframe", order=1, pos=0.0,
                               control="reference_images")])
        code, out = self.build()
        self.assertEqual(code, 0, out)
        sc = next(s for s in self.project()["scenes"] if s["id"] == "S01")
        self.assertNotIn("first_frame", sc)
        self.assertIn("reference/kf1.png", sc.get("ref_files") or [])

    def test_opening_native_rejects_model_profile_without_first_frame(self):
        graph = dict(SOURCE_GRAPH)
        graph["300"] = {"class_type": "SomeH3Node",
                        "inputs": {"first_frame": "opening.png"}}
        self.task.json("task/workflow_source.api.json", graph)
        self.reference_map([kf(1, role="opening_keyframe", order=1, pos=0.0,
                               control="native_keyframe")])
        self.task.json("task/model-plan.json", {
            "schema": "model-plan/v1",
            "engine": "comfyui",
            "project_default": {
                "profile_id": "h3-ref2va-int8",
                "reason": "test: deliberately wrong profile for opening first frame",
            },
            "jobs": {},
        })
        code, out = self.build()
        self.assertEqual(code, 1, out)
        self.assertIn("first_frame_anchor", out)
        self.assertIn("不是 native", out)

    def test_opening_native_wins_over_same_file_identity_duplicate(self):
        graph = dict(SOURCE_GRAPH)
        graph["300"] = {"class_type": "SomeH3Node",
                        "inputs": {"first_frame": "opening.png"}}
        self.task.json("task/workflow_source.api.json", graph)
        opening = kf(1, role="opening_keyframe", order=1, pos=0.0,
                     control="native_keyframe")
        identity = {"label": "<Picture 2>", "role": "identity_costume",
                    "source": "reference/kf1.png", "scope": "all",
                    "character_id": "CHAR-001"}
        self.reference_map([opening, identity])
        code, out = self.build()
        self.assertEqual(code, 0, out)
        sc = next(s for s in self.project()["scenes"] if s["id"] == "S01")
        self.assertEqual(sc["first_frame"], "reference/kf1.png")
        self.assertEqual(sc.get("ref_files") or [], [])
        doc = json.loads((self.task.root / "reference-resolution.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["segments"]["S01"]["references"], [])

    def test_opening_native_requires_tela_mode_with_first_frame(self):
        from templates import build as build_mod
        self.reference_map([kf(1, role="opening_keyframe", order=1, pos=0.0,
                               control="native_keyframe")])
        project = {"engine": "tela", "scenes": [
            {"id": "S01", "generation_strategy": {"mode": "ref2va"}},
        ]}
        with self.assertRaises(Exception) as ctx:
            build_mod.apply_opening_first_frames(project, self.task.root)
        self.assertIn("没有 first_frame 槽", str(ctx.exception))
        project["scenes"][0]["generation_strategy"]["mode"] = "i2va"
        notes = build_mod.apply_opening_first_frames(project, self.task.root)
        self.assertEqual(project["scenes"][0]["first_frame"], "reference/kf1.png")
        self.assertTrue(any("自动接成 first_frame" in n for n in notes))


class TelaPinsCompileTests(unittest.TestCase):
    """native_keyframe -> Tela pins 的纯编译：每张参考图一个帧号。"""

    def test_time_positions_become_real_frame_indices(self):
        from templates import build as build_mod
        entries = [
            {"asset_id": "A", "file": "reference/a.png", "keyframe_control": "native_keyframe",
             "time_position": 0.0},
            {"asset_id": "B", "file": "reference/b.png", "keyframe_control": "reference_images",
             "time_position": 0.5},
            {"asset_id": "C", "file": "reference/c.png", "keyframe_control": "native_keyframe",
             "time_position": 1.0},
        ]
        sc = {"id": "S01", "seconds": 1.625, "ref_assets": ["A", "B", "C"],
              "generation_strategy": {"mode": "ref2va"}}
        pins = build_mod._tela_native_pins(sc, entries, {"defaults": {"fps": 24}})
        # 2s -> 17k5 网格 = 39 帧，最后帧号 38。
        self.assertEqual(pins, "0,none,38")

    def test_non_native_entries_do_not_claim_pins(self):
        from templates import build as build_mod
        entries = [{"asset_id": "A", "file": "reference/a.png",
                    "keyframe_control": "reference_images", "time_position": 0.5}]
        sc = {"id": "S01", "seconds": 2, "ref_assets": ["A"],
              "generation_strategy": {"mode": "ref2va"}}
        self.assertEqual(build_mod._tela_native_pins(sc, entries, {"defaults": {"fps": 24}}), "")

    def test_fl2va_does_not_use_pins(self):
        from templates import build as build_mod
        entries = [{"asset_id": "A", "file": "reference/a.png",
                    "keyframe_control": "native_keyframe", "time_position": 0.0}]
        sc = {"id": "S01", "seconds": 2, "ref_assets": ["A"],
              "generation_strategy": {"mode": "fl2va"}}
        self.assertEqual(build_mod._tela_native_pins(sc, entries, {"defaults": {"fps": 24}}), "")

    def test_keyframe_until_is_mapped_only_when_declared(self):
        from templates import build as build_mod
        self.assertNotIn("keyframe_until",
                         build_mod.tela_video_map_for({"scenes": [{"id": "S01"}]}, mode="ref2va"))
        mapping = build_mod.tela_video_map_for(
            {"scenes": [{"id": "S01", "keyframe_until": 0.4}]}, mode="ref2va")
        self.assertEqual(mapping["keyframe_until"]["field"], "keyframe_until")
        self.assertEqual(mapping["keyframe_until"]["source"], "keyframe_until")


if __name__ == "__main__":
    unittest.main()

