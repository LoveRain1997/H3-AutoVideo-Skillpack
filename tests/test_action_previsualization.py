"""复杂动作镜头：导演动作决策 → H3 正式编译 → action_storyboard 真实绑定与门禁。"""
import hashlib
import json
import importlib.util
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))



def load_build_module():
    path = REPO / "templates" / "build.py"
    spec = importlib.util.spec_from_file_location("h3av_build_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_png(path, width, height, rgb=(120, 140, 160)):
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n"
                     + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw))
                     + chunk(b"IEND", b""))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def action_plan(moments):
    return {
        "status": "required",
        "reason": "complex_weapon_combat",
        "moments": moments,
        "delivery": {"control": "storyboard_panels", "required_model_input": True},
    }


BASE_MOMENTS = [
    {"id": "A01", "scene_time": 0.5, "purpose": "preparation"},
    {"id": "A02", "scene_time": 1.6, "purpose": "weapon_contact"},
]






class BuildActionPrevisualizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = load_build_module()

    def test_job_action_previsualization_maps_scene_clock_to_job_time(self):
        shots = {"SH1": {}, "SH2": {"scene_start": 2.0, "scene_end": 3.0,
                                    "action_previsualization": action_plan([
                                        {"id": "A02", "scene_time": 2.6, "purpose": "impact_reaction"},
                                        {"id": "A01", "scene_time": 2.2, "purpose": "weapon_contact"},
                                    ])}}
        jb = {"shot_refs": ["SH1", "SH2"]}
        ap = self.b._job_action_previsualization(jb, shots, "J01", 2.0, 4.0)
        self.assertEqual(ap["status"], "required")
        self.assertTrue(ap["required"])
        self.assertEqual([m["id"] for m in ap["moments"]], ["A01", "A02"])
        self.assertEqual(ap["moments"][0]["shot"], 2)
        self.assertAlmostEqual(ap["moments"][0]["job_local_time"], 0.2)
        self.assertEqual(ap["delivery"], {"control": "storyboard_panels", "required_model_input": True})

    def test_job_action_previsualization_dependency_dag_and_refs(self):
        moments = [
            {"id": "A01", "scene_time": 2.2, "purpose": "preparation",
             "state_ref": "ST-01", "camera_ref": "CAM-01"},
            {"id": "A02", "scene_time": 2.6, "purpose": "weapon_contact",
             "depends_on": [{"moment_id": "A01", "inherit": ["pose", "equipment"]}]},
            {"id": "A03", "scene_time": 2.8, "purpose": "impact_reaction",
             "depends_on": [{"moment_id": "A01", "inherit": ["blocking"]},
                            {"moment_id": "A02", "inherit": ["equipment"]}]},
        ]
        shots = {"SH2": {"scene_start": 2.0, "scene_end": 3.0,
                         "action_previsualization": action_plan(moments)}}
        ap = self.b._job_action_previsualization({"shot_refs": ["SH2"]}, shots, "J01", 2.0, 4.0)
        by_id = {m["id"]: m for m in ap["moments"]}
        self.assertEqual(by_id["A01"]["state_ref"], "ST-01")
        self.assertEqual(by_id["A01"]["camera_ref"], "CAM-01")
        self.assertEqual(by_id["A02"]["depends_on"][0]["inherit"], ["pose", "equipment"])
        self.assertEqual([d["moment_id"] for d in by_id["A03"]["depends_on"]], ["A01", "A02"])

        unknown = shots["SH2"]["action_previsualization"]["moments"]
        bad = {"SH2": {"action_previsualization": action_plan([
            {"id": "A01", "scene_time": 2.2, "purpose": "preparation",
             "depends_on": [{"moment_id": "A99"}]}])}}
        with self.assertRaisesRegex(self.b.BuildError, "未知节点"):
            self.b._job_action_previsualization({"shot_refs": ["SH2"]}, bad, "J01", 2.0, 4.0)
        future = {"SH2": {"action_previsualization": action_plan([
            {"id": "A01", "scene_time": 2.2, "purpose": "preparation",
             "depends_on": [{"moment_id": "A02"}]},
            {"id": "A02", "scene_time": 2.6, "purpose": "weapon_contact"}])}}
        with self.assertRaisesRegex(self.b.BuildError, "依赖未来节点"):
            self.b._job_action_previsualization({"shot_refs": ["SH2"]}, future, "J01", 2.0, 4.0)
        cycle = {"SH2": {"action_previsualization": action_plan([
            {"id": "A01", "scene_time": 2.2, "purpose": "preparation",
             "depends_on": [{"moment_id": "A02"}]},
            {"id": "A02", "scene_time": 2.2, "purpose": "weapon_contact",
             "depends_on": [{"moment_id": "A01"}]}])}}
        with self.assertRaisesRegex(self.b.BuildError, "循环"):
            self.b._job_action_previsualization({"shot_refs": ["SH2"]}, cycle, "J01", 2.0, 4.0)
        self.assertEqual(len(unknown), 3)

    def test_job_action_previsualization_rejects_out_of_window_and_allows_many_moments(self):
        shots = {"SH1": {"action_previsualization": action_plan([{"id": "A01", "scene_time": 9.0, "purpose": "dash"}])}}
        with self.assertRaises(self.b.BuildError):
            self.b._job_action_previsualization({"shot_refs": ["SH1"]}, shots, "J01", 0.0, 5.0)
        # 动作节点数量不限；超过九格时由导演按 Scene 时钟顺序拆成多张正式资产。
        many = [{"id": f"A{i:02d}", "scene_time": i * 0.1, "purpose": "dash"} for i in range(12)]
        shots = {"SH1": {"action_previsualization": action_plan(many)}}
        ap = self.b._job_action_previsualization({"shot_refs": ["SH1"]}, shots, "J01", 0.0, 5.0)
        self.assertEqual(len(ap["moments"]), 12)
        self.assertEqual([m["id"] for m in ap["moments"]], [f"A{i:02d}" for i in range(12)])

    def test_job_action_previsualization_explicit_tri_state(self):
        jb = {"shot_refs": ["SH1"]}
        not_required = {"SH1": {"action_previsualization": {
            "status": "not_required", "reason": "静态构图无需动作预演"}}}
        self.assertIsNone(self.b._job_action_previsualization(jb, not_required, "J01", 0.0, 5.0))

        unresolved = {"SH1": {"action_previsualization": {
            "status": "unresolved", "reason": "待导演决定是否预演"}}}
        with self.assertRaisesRegex(self.b.BuildError, "unresolved"):
            self.b._job_action_previsualization(jb, unresolved, "J01", 0.0, 5.0)

        not_required_minimal = {"SH1": {"action_previsualization": {"status": "not_required"}}}
        self.assertIsNone(self.b._job_action_previsualization(
            jb, not_required_minimal, "J01", 0.0, 5.0))

        required_missing_reason = {"SH1": {"action_previsualization": {
            "status": "required", "moments": BASE_MOMENTS,
            "delivery": {"control": "storyboard_panels", "required_model_input": True}}}}
        with self.assertRaisesRegex(self.b.BuildError, "reason"):
            self.b._job_action_previsualization(jb, required_missing_reason, "J01", 0.0, 5.0)

        bad_false = {"SH1": {"action_previsualization": {
            "required": False, "reason": "旧布尔值", "moments": BASE_MOMENTS}}}
        with self.assertRaisesRegex(self.b.BuildError, "not_required"):
            self.b._job_action_previsualization(jb, bad_false, "J01", 0.0, 5.0)

        bad_required = {"SH1": {"action_previsualization": {
            "status": "required", "reason": "complex_weapon_combat",
            "moments": BASE_MOMENTS,
            "delivery": {"control": "storyboard_panels", "required_model_input": False}}}}
        with self.assertRaisesRegex(self.b.BuildError, "required_model_input"):
            self.b._job_action_previsualization(jb, bad_required, "J01", 0.0, 5.0)

    def test_identity_slot_order_and_director_scope(self):
        import drama_binding
        assets = [dict(label=f"<Picture {i}>", scope="场内连续使用", source=f"{i}.png", role=role)
                  for i, role in enumerate(["identity_costume", "environment", "prop"], 1)]
        assets[0].update(character_id="A", subject_binding="<Subject 1>")
        refs = [dict(id=f"r{i}", file=a["source"], role=a["role"], scopes=["SC"])
                for i, a in enumerate(assets)]
        jobs = [dict(job_id=jid, reference_ids=["r0", "r1", "r2"]) for jid in ["J1", "J2"]]
        plan = dict(scenes=[dict(scene_id="SC", jobs=jobs)])
        with tempfile.TemporaryDirectory() as temp:
            def resolve():
                doc = drama_binding.scoped(dict(assets=assets, references=refs), plan)
                return self.b.resolve_reference_plan(doc, [{"id":"J1"}, {"id":"J2"}],
                                                     "tela", {}, Path(temp), preview=True)
            out, issues = resolve()
            for entries in out["slots"].values():
                self.assertEqual([x["asset_id"] for x in entries], [a["label"] for a in assets])
            self.assertFalse(any("E_REFERENCE_SCOPE" in e for e in issues))
            self.assertNotIn("effective_scope", assets[0])
            assets[2]["effective_scope"] = ["job:J1"]
            self.assertEqual(len(resolve()[0]["slots"]["J2"]), 2)
            refs[0]["scopes"] = ["OTHER"]
            self.assertTrue(any("E_REFERENCE_SCOPE" in e for e in resolve()[1]))

    def test_action_ref_is_soft_scoped_and_never_inherited(self):
        action = {"asset_id": "img_act", "file": "assets/images/act.png", "role": "action_storyboard",
                  "roles": [], "keyframe_control": "storyboard_panels", "controls": ["body_mechanics"],
                  "forbid": ["identity_takeover"], "preserve": []}
        identity = {"asset_id": "img_hero", "file": "assets/images/hero.png", "role": "identity_costume",
                    "roles": [], "controls": ["face"], "forbid": [], "preserve": []}
        rest = self.b._static_only([action, identity])
        self.assertEqual([e["asset_id"] for e in rest], ["img_hero"])
        self.assertEqual(self.b._action_ref_errors([action], "S01"), [])

    def test_keyframe_index_ignores_action_storyboard_control(self):
        action = {"asset_id": "img_act", "file": "assets/images/act.png", "role": "action_storyboard",
                  "roles": [], "keyframe_control": "storyboard_panels", "controls": ["body_mechanics"],
                  "forbid": ["identity_takeover"], "preserve": []}
        summary, errs = self.b._keyframe_index([action], "S01")
        self.assertEqual(errs, [])
        self.assertEqual(summary, [])
        entry = self.b._entry_from_asset({
            "role": "action_storyboard", "source": "assets/images/act.png",
            "keyframe_control": "storyboard_panels", "controls": ["body_mechanics"],
            "preserve": ["spacing"], "forbid": ["identity_takeover"]}, "img_act")
        self.assertEqual(entry["role"], "action_storyboard")
        self.assertEqual(entry["keyframe_control"], "storyboard_panels")

    def test_action_ref_validation_rejects_native_keyframe_and_identity_fields(self):
        bad = {"asset_id": "img_act", "file": "assets/images/act.mp4", "role": "action_storyboard",
               "roles": [], "keyframe_control": "native_keyframe", "controls": [], "forbid": [],
               "shot_id": "SH1", "temporal_role": "opening_keyframe"}
        errs = self.b._action_ref_errors([bad], "S01")
        joined = "\n".join(errs)
        self.assertIn("controls", joined)
        self.assertIn("keyframe_control", joined)
        self.assertIn("首帧", joined)
        self.assertIn("角色时间关键帧", joined)






class SchemaTests(unittest.TestCase):
    def test_schemas_declare_action_fields(self):
        plan_schema = json.loads((REPO / "schemas/drama-plan-v2.schema.json").read_text(encoding="utf-8"))
        shot_props = plan_schema["definitions"]["shot"]["properties"]
        self.assertIn("action_previsualization", shot_props)
        ap = shot_props["action_previsualization"]
        self.assertEqual(set(ap["required"]), {"status"})
        required_branch = next(b for b in ap.get("allOf", [])
                               if ((b.get("if") or {}).get("properties") or {}).get("status", {}).get("const") == "required")
        self.assertIn("reason", required_branch["then"]["required"])
        self.assertEqual(set(ap["properties"]["status"]["enum"]),
                         {"required", "not_required", "unresolved"})
        self.assertIn("moments", ap["properties"])
        # 动作节点不限数量；九格只是单张动作宫格的面板上限（pack 超九格拆多张）。
        self.assertNotIn("maxItems", ap["properties"]["moments"])
        self.assertIn("九格", ap["properties"]["moments"]["description"])
        moment_props = ap["properties"]["moments"]["items"]["properties"]
        for field in ("state_ref", "camera_ref", "depends_on"):
            self.assertIn(field, moment_props)

        def resolve(node):
            """Follow a { $ref: "#/definitions/x" } node to its definition."""
            ref = node.get("$ref") if isinstance(node, dict) else None
            return plan_schema["definitions"][ref.rsplit("/", 1)[1]] if ref else node

        # depends_on 项有两种形态：同 Shot 动作依赖 {moment_id, inherit}（原形态，继续有效），
        # 以及跨镜头依赖 {source, inherit}（Storyboard Continuity）。
        branches = moment_props["depends_on"]["items"]["oneOf"]
        by_required = {tuple(sorted(b["required"])): b for b in branches}
        self.assertEqual(set(by_required), {("moment_id",), ("inherit", "source")})
        inherit = resolve(by_required[("moment_id",)]["properties"]["inherit"])["items"]["enum"]
        self.assertEqual(set(inherit), {"pose", "blocking", "equipment", "damage", "environment", "camera"})
        cross = by_required[("inherit", "source")]
        self.assertEqual(resolve(cross["properties"]["inherit"])["minItems"], 1)
        source = resolve(cross["properties"]["source"])
        self.assertEqual(source["required"], ["shot_id"])
        self.assertEqual(set(source["properties"]), {"scene_id", "shot_id", "moment"})
        # Shot 级跨镜头声明 visual_continuity：普通镜头一张静帧，moment 只接受 action:<id>。
        continuity = shot_props["visual_continuity"]
        self.assertEqual(set(continuity["properties"]), {"still_time", "state_ref", "depends_on"})
        shot_dep = continuity["properties"]["depends_on"]["items"]
        self.assertEqual(tuple(sorted(shot_dep["required"])), ("inherit", "source"))
        self.assertEqual(resolve(shot_dep["properties"]["source"]), source)
        self.assertEqual(resolve(shot_dep["properties"]["inherit"])["minItems"], 1)
        self.assertIn("storyboard_panels", ap["properties"]["delivery"]["properties"]["control"]["enum"])
        self.assertTrue({"disengage", "reposition", "reacquire", "cast_release", "false_finish"}
                        <= set(moment_props["purpose"]["enum"]))
        self.assertTrue({"disengage", "reposition", "reacquire", "cast_release", "false_finish"}
                        <= set(load_build_module().ACTION_PREVIS_PURPOSES))
        seg = json.loads((REPO / "schemas/segment-plan.schema.json").read_text(encoding="utf-8"))
        seg_ap = seg["properties"]["segments"]["items"]["properties"]["action_previsualization"]
        self.assertEqual(set(seg_ap["required"]), {"status"})
        self.assertIn("moments", seg_ap["properties"])
        self.assertNotIn("maxItems", seg_ap["properties"]["moments"])
        self.assertIn("九格", seg_ap["properties"]["moments"]["description"])
        self.assertIn("depends_on", seg_ap["properties"]["moments"]["items"]["properties"])
        ref_schema = json.loads((REPO / "schemas/reference-map.schema.json").read_text(encoding="utf-8"))
        self.assertIn("action_storyboard", ref_schema["properties"]["references"]["items"]["properties"]["role"]["anyOf"][0]["enum"])
        self.assertIn("action_storyboard", json.dumps(ref_schema["properties"]["assets"], ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()