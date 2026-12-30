"""P0-B..E: complex action storyboard reference loop (schema → preview → binding → gate)."""
import hashlib
import importlib.util
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import storyboard_preview as sp  # noqa: E402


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


def make_project(root, with_plan=True):
    write_png(root / "assets/set.png", 64, 64, (10, 20, 30))
    write_png(root / "assets/hero.png", 64, 64, (30, 20, 10))
    (root / "task/drama").mkdir(parents=True, exist_ok=True)
    (root / "task/reference-map.json").write_text("{}", encoding="utf-8")
    resolution = {"segments": {"S01": {"references": [
        {"file": "assets/set.png", "role": "world_scene", "picture_label": "<Picture 1>", "input_slot": "ref_image_1"},
        {"file": "assets/hero.png", "role": "identity_costume", "picture_label": "<Picture 2>", "input_slot": "ref_image_2"},
    ]}}}
    (root / "reference-resolution.json").write_text(json.dumps(resolution), encoding="utf-8")
    project = {
        "mode": "drama",
        "output": {"aspect_ratio": "9:16 (Portrait Widescreen)"},
        "reference_resolution": {"file": "reference-resolution.json"},
        "scenes": [{
            "id": "S01",
            "ref_files": ["assets/set.png", "assets/hero.png"],
            "action_previsualization": {
                "status": "required", "reason": "complex_weapon_combat",
                "delivery": {"control": "storyboard_panels", "required_model_input": True},
                "moments": [
                    {"id": "A01", "shot": 2, "scene_time": 0.5, "job_local_time": 0.5,
                     "purpose": "preparation",
                     "delivery": {"control": "storyboard_panels", "required_model_input": True}},
                    {"id": "A02", "shot": 2, "scene_time": 1.6, "job_local_time": 1.6,
                     "purpose": "weapon_contact",
                     "delivery": {"control": "storyboard_panels", "required_model_input": True}},
                ],
            },
            "prompt": "detailed_description:\n[Shot 1] Hero waits.\n[Shot 2] At 00:00.500 Hero strikes.\n",
        }],
    }
    (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
    if with_plan:
        plan = {"scenes": [{
            "scene_id": "SC01",
            "location_asset_id": "set",
            "art_direction": "ink wash cliff",
            "shots": [
                {"shot_id": "SC01-SH01", "pov": "wide", "camera_design": {"mode": "locked"}},
                {"shot_id": "SC01-SH02", "pov": "medium", "camera_design": {"mode": "whip_pan"},
                 "action_previsualization": action_plan(BASE_MOMENTS)},
            ],
            "jobs": [{"job_id": "S01", "shot_refs": ["SC01-SH01", "SC01-SH02"],
                      "scene_time_range": [0, 3], "duration_seconds": 3, "h3_mode": "ref2va"}],
            "scene_timeline": {"actor_events": [{"event_id": "ACT-01", "start": 0.2, "end": 1.0,
                                                 "character_id": "C1", "action": "draws jian"}]},
        }]}
        (root / "task/drama/drama-plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    return project


def fake_render(root, packet, images):
    stem = sp._key(packet["job"], packet["shot"], packet["moment"])
    child = root / "previews/storyboard/render01" / stem
    child.mkdir(parents=True, exist_ok=True)
    (child / "source.json").write_text(json.dumps(packet, ensure_ascii=False), encoding="utf-8")
    image = child / "still.png"
    write_png(image, 256, 256, images[stem])
    (child / "preview-run.json").write_text(json.dumps({
        "purpose": "preview_only", "seed": 336, "aspect_ratio": "9:16",
        "workflow_sha256": "0" * 64, "image_prompt_sha256": "0" * 64,
        "runtime_preview_substitutions": [],
        "images": [{"file": "still.png", "sha256": sha(image)}],
    }), encoding="utf-8")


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
        # 动作节点数量不限：超过九格时由 storyboard_preview pack 按 Scene 时钟顺序拆成多张动作宫格。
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


class ActionMomentDagTests(unittest.TestCase):
    def test_action_moments_topological_order_and_rejections(self):
        def ap(moments):
            return {"status": "required", "reason": "complex_weapon_combat", "moments": moments}

        scene = {"id": "S01", "action_previsualization": ap([
            {"id": "B", "shot": 1, "scene_time": 1.0, "purpose": "impact_reaction",
             "depends_on": [{"moment_id": "A", "inherit": ["pose"]}]},
            {"id": "A", "shot": 1, "scene_time": 1.0, "purpose": "preparation"},
        ])}
        rows = sp.action_moments(scene, 1)
        self.assertEqual([r["id"] for r in rows], ["A", "B"])
        self.assertEqual(rows[1]["depends_on"], [{"moment_id": "A", "inherit": ["pose"]}])
        cycle = {"id": "S01", "action_previsualization": ap([
            {"id": "A", "shot": 1, "scene_time": 1.0, "purpose": "preparation",
             "depends_on": [{"moment_id": "B"}]},
            {"id": "B", "shot": 1, "scene_time": 1.0, "purpose": "impact_reaction",
             "depends_on": [{"moment_id": "A"}]},
        ])}
        with self.assertRaisesRegex(ValueError, "cycle"):
            sp.action_moments(cycle, 1)
        unknown = {"id": "S01", "action_previsualization": ap([
            {"id": "A", "shot": 1, "scene_time": 1.0, "purpose": "preparation",
             "depends_on": [{"moment_id": "Z"}]},
        ])}
        with self.assertRaisesRegex(ValueError, "unknown moment"):
            sp.action_moments(unknown, 1)

    def test_action_previsualization_tri_state_controls_moments(self):
        moments = [{"id": "A", "shot": 1, "scene_time": 1.0, "purpose": "preparation"}]
        not_required = {"id": "S01", "action_previsualization": {
            "status": "not_required", "reason": "static_framing_no_action_previsualization"}}
        self.assertEqual(sp.action_moments(not_required, 1), [])
        unresolved = {"id": "S01", "action_previsualization": {
            "status": "unresolved", "reason": "director_not_decided_yet"}}
        with self.assertRaisesRegex(ValueError, "unresolved"):
            sp.action_moments(unresolved, 1)
        # A boolean false plus moments is not a valid way to suppress previsualization.
        bad_not_required = {"id": "S01", "action_previsualization": {
            "status": "not_required", "reason": "static", "moments": moments}}
        with self.assertRaisesRegex(ValueError, "not_required"):
            sp.action_moments(bad_not_required, 1)

    def test_strip_action_ref_keeps_same_line_visual_semantics(self):
        # R06: only the structured <ActionRef:...> token is filtered, never the whole line.
        kept = sp._strip_action_ref_clauses("The character closes her eyes. <ActionRef:deadbeef>")
        self.assertIn("closes her eyes", kept)
        self.assertNotIn("ActionRef", kept)


class ActionPreviewPipelineTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
    def test_multi_moment_preview_pack_and_binding(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            draft = root / "previews/storyboard/draft01"
            renders = root / "previews/storyboard/render01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            self.assertEqual([r[0] for r in rows],
                             ["S01-shot01.json", "S01-shot02-action-A01.json", "S01-shot02-action-A02.json"])
            packets = [r[1] for r in rows]
            self.assertEqual(packets[1]["moment"], "action:A01")
            self.assertEqual(packets[1]["action_moment"]["purpose"], "preparation")
            ins = packets[1]["instruction"].lower()
            for phrase in ("director-designed still", "visual hierarchy", "foreground/midground/background",
                           "scale reference", "silhouette readability", "not a poster", "start/state"):
                self.assertIn(phrase, ins)
            self.assertTrue(packets[1]["content_fingerprint"].startswith("sha256:"))
            images = {sp._key(p["job"], p["shot"], p["moment"]): (60 + i, 90, 130)
                      for i, p in enumerate(packets)}
            for packet in packets:
                fake_render(root, packet, images)
            pack_path = sp.pack(root, project, draft, renders, root / "previews/storyboard/pack01")
            doc = json.loads(pack_path.read_text(encoding="utf-8"))
            self.assertEqual(doc["schema_version"], "storyboard-preview/v2")
            self.assertEqual(len(doc["action_montages"]), 1)
            mg = doc["action_montages"][0]
            self.assertEqual((mg["job"], mg["shot"], mg["panels"], mg["columns"]), ("S01", 2, 2, 2))
            self.assertEqual([m["id"] for m in mg["moments"]], ["A01", "A02"])
            self.assertEqual(mg["moments"][0]["image_sha256"], sp.sha(root / "previews/storyboard/render01/S01-shot02-action-A01/still.png"))
            plate = root / mg["file"]
            self.assertTrue(plate.is_file())
            self.assertEqual(sp.sha(plate), mg["sha256"])
            target = sp.approve(root, pack_path, "user", "checked both action moments and identities")
            self.assertEqual(sp.approved_errors(root), [])

            # Re-binding only (add an action_storyboard Picture, rewrite <Picture N> usage text):
            # execution config changes, director content does not → existing stills are reused.
            resolution = json.loads((root / "reference-resolution.json").read_text(encoding="utf-8"))
            plate_rel = plate.relative_to(root).as_posix()
            resolution["segments"]["S01"]["references"].append({
                "file": plate_rel, "role": "action_storyboard", "roles": [],
                "asset_id": "img_action", "picture_label": "<Picture 3>", "input_slot": "ref_image_3",
                "keyframe_control": "storyboard_panels", "file_sha256": sha(plate),
                "controls": ["body_mechanics", "weapon_trajectories", "contact_relationships"],
                "preserve": [], "forbid": ["identity_takeover", "costume_takeover", "scene_takeover"]})
            (root / "reference-resolution.json").write_text(json.dumps(resolution), encoding="utf-8")
            project["scenes"][0]["ref_files"].append(plate_rel)
            project["scenes"][0]["prompt"] += (
                "<Picture 3> is the ordered action-planning reference; read panels left to right. "
                "Use it for body mechanics, spacing, trajectories, contact relationships and reaction poses; "
                "the authored shot timeline determines timing.\n")
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            codes = {i["code"] for i in sp.approved_errors(root)}
            self.assertIn("E_STORYBOARD_PREVIEW_STALE", codes)
            self.assertNotIn("E_STORYBOARD_PREVIEW_CONTENT_STALE", codes)
            pack2 = sp.pack(root, project, draft, renders, root / "previews/storyboard/pack02")
            doc2 = json.loads(pack2.read_text(encoding="utf-8"))
            self.assertEqual(doc2["action_montages"][0]["sha256"], mg["sha256"])
            sp.approve(root, pack2, "user", "re-approved binding after action reference registration")
            self.assertEqual(sp.approved_errors(root), [])
            self.assertEqual(sp.action_binding_errors(root), [])
            self.assertEqual(doc2["shots"][1]["sha256"], doc["shots"][1]["sha256"])

            # R01: action storyboard is a soft reference; a native Tela pin on its slot is rejected
            # by the shared binding check (not only by a separate Runner copy).
            project["scenes"][0]["pins"] = ["none", "none", "1"]
            reasons = [i["reason"] for i in sp.action_binding_errors(root, project)
                       if i["code"] == "E_ACTION_REF_INPUT"]
            self.assertTrue(any("native pin" in r for r in reasons), reasons)
            project["scenes"][0].pop("pins")

            # Binding gate facts: missing label / unreviewed image are caught.
            resolution["segments"]["S01"]["references"][2].pop("picture_label")
            (root / "reference-resolution.json").write_text(json.dumps(resolution), encoding="utf-8")
            self.assertIn("E_ACTION_REF_INPUT",
                          {i["code"] for i in sp.action_binding_errors(root, project)})

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
    def test_more_than_nine_moments_paginate_into_multiple_action_montages(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root, with_plan=False)
            moments = [{"id": f"A{i:02d}", "shot": 2, "scene_time": round(0.2 + i * 0.2, 3),
                        "job_local_time": round(0.2 + i * 0.2, 3), "purpose": "dash",
                        "delivery": {"control": "storyboard_panels", "required_model_input": True}}
                       for i in range(1, 13)]
            project["scenes"][0]["action_previsualization"]["moments"] = moments
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            draft = root / "previews/storyboard/draft01"
            renders = root / "previews/storyboard/render01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            self.assertEqual(len([r for r in rows if "action" in r[0]]), 12)
            packets = [r[1] for r in rows]
            images = {sp._key(p["job"], p["shot"], p["moment"]): (40 + i, 80, 120)
                      for i, p in enumerate(packets)}
            for packet in packets:
                fake_render(root, packet, images)
            out = root / "previews/storyboard/pack01"
            pack_path = sp.pack(root, project, draft, renders, out)
            doc = json.loads(pack_path.read_text(encoding="utf-8"))
            self.assertEqual(len(doc["action_montages"]), 2)
            first, second = doc["action_montages"]
            self.assertEqual((first["part"], first["parts"], first["panels"]), (1, 2, 9))
            self.assertEqual((second["part"], second["parts"], second["panels"]), (2, 2, 3))
            self.assertEqual(first["file"], "previews/storyboard/pack01/action-S01-shot02-01.png")
            self.assertEqual(second["file"], "previews/storyboard/pack01/action-S01-shot02-02.png")
            self.assertEqual([m["id"] for m in first["moments"]], [f"A{i:02d}" for i in range(1, 10)])
            self.assertEqual([m["id"] for m in second["moments"]], ["A10", "A11", "A12"])
            self.assertTrue((root / first["file"]).is_file() and (root / second["file"]).is_file())
            self.assertEqual(sp.approved_errors(root), [])
            receipt = json.loads((root / sp.APPROVED_PATH).read_text(encoding="utf-8"))
            self.assertEqual(receipt["validation"]["status"], "PASS")
            self.assertNotIn("review", receipt)
            sp.approve(root, pack_path, "user", "checked 12 action moments across two montage pages")
            self.assertEqual(sp.approved_errors(root), [])
            # Dropping one page breaks the joined coverage check.
            broken = json.loads(pack_path.read_text(encoding="utf-8"))
            broken["action_montages"] = broken["action_montages"][:1]
            codes = {i["code"] for i in sp.validate_manifest(root, broken, project=project)}
            self.assertIn("E_STORYBOARD_PREVIEW_ACTION", codes)
            # Removing a part in the middle leaves a numbering gap, rejected by manifest validation.
            gap = json.loads(pack_path.read_text(encoding="utf-8"))
            gap["action_montages"][0]["part"] = 2
            gap["action_montages"][0]["parts"] = 2
            gap["action_montages"][1]["part"] = 3
            gap["action_montages"][1]["parts"] = 2
            codes = {i["code"] for i in sp.validate_manifest(root, gap, project=project)}
            self.assertIn("E_STORYBOARD_PREVIEW_ACTION", codes)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
    def test_cross_shot_binding_and_missing_moment_coverage_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            draft = root / "previews/storyboard/draft01"
            renders = root / "previews/storyboard/render01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            images = {sp._key(p["job"], p["shot"], p["moment"]): (55 + i, 95, 125)
                      for i, p in enumerate([r[1] for r in rows])}
            for _, packet in rows:
                fake_render(root, packet, images)
            pack_path = sp.pack(root, project, draft, renders, root / "previews/storyboard/pack01")
            doc = json.loads(pack_path.read_text(encoding="utf-8"))
            sp.approve(root, pack_path, "user", "ok")
            plate_rel = doc["action_montages"][0]["file"]
            plate_sha = doc["action_montages"][0]["sha256"]
            resolution = json.loads((root / "reference-resolution.json").read_text(encoding="utf-8"))
            act_entry = {"file": plate_rel, "role": "action_storyboard", "roles": [],
                         "asset_id": "img_action", "picture_label": "<Picture 3>",
                         "input_slot": "ref_image_3", "keyframe_control": "storyboard_panels",
                         "file_sha256": plate_sha}
            resolution["segments"]["S01"]["references"].append(dict(act_entry))
            project["scenes"][0]["ref_files"].append(plate_rel)
            (root / "reference-resolution.json").write_text(json.dumps(resolution), encoding="utf-8")
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            self.assertEqual(sp.action_binding_errors(root), [])
            # S02 may not borrow S01's approved montage even though its hash is in the receipt.
            s02 = {"id": "S02", "ref_files": ["assets/set.png", "assets/hero.png", plate_rel],
                   "action_previsualization": {
                       "status": "required", "reason": "complex_contact",
                       "delivery": {"control": "storyboard_panels", "required_model_input": True},
                       "moments": [{"id": "B01", "shot": 1, "scene_time": 0.4, "job_local_time": 0.4,
                                    "purpose": "weapon_contact",
                                    "delivery": {"control": "storyboard_panels", "required_model_input": True}}]},
                   "prompt": "detailed_description:\n[Shot 1] At 00:00.400 Blades meet.\n"}
            project["scenes"].append(s02)
            resolution["segments"]["S02"] = {"references": [
                {"file": "assets/set.png", "role": "world_scene", "picture_label": "<Picture 1>", "input_slot": "ref_image_1"},
                {"file": "assets/hero.png", "role": "identity_costume", "picture_label": "<Picture 2>", "input_slot": "ref_image_2"},
                dict(act_entry, file_sha256=plate_sha)]}
            (root / "reference-resolution.json").write_text(json.dumps(resolution), encoding="utf-8")
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            codes = [i["code"] for i in sp.action_binding_errors(root)]
            self.assertIn("E_ACTION_REF_UNVERIFIED", codes)
            # control=reference_images must match an approved action-moment still (not a hero still).
            resolution["segments"]["S02"]["references"][2] = {
                "file": "assets/hero.png", "role": "action_storyboard", "roles": [],
                "asset_id": "img_hero", "picture_label": "<Picture 3>", "input_slot": "ref_image_3",
                "keyframe_control": "reference_images", "file_sha256": sha(root / "assets/hero.png")}
            (root / "reference-resolution.json").write_text(json.dumps(resolution), encoding="utf-8")
            codes = [i["code"] for i in sp.action_binding_errors(root)]
            self.assertIn("E_ACTION_REF_UNVERIFIED", codes)
            # Every required action moment must be covered; an added moment is flagged.
            project["scenes"][0]["action_previsualization"]["moments"].append({
                "id": "A03", "shot": 2, "scene_time": 2.2, "job_local_time": 2.2,
                "purpose": "recovery",
                "delivery": {"control": "storyboard_panels", "required_model_input": True}})
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            reasons = [i["reason"] for i in sp.action_binding_errors(root) if i["code"] == "E_ACTION_REF_MISSING"]
            self.assertTrue(any("A03" in r for r in reasons), reasons)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
    def test_required_control_must_match_binding_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            # A02 must be supplied as an independent key-contact still, not only as a montage panel.
            project["scenes"][0]["action_previsualization"]["moments"][1]["delivery"] = {
                "control": "reference_images", "required_model_input": True}
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            draft = root / "previews/storyboard/draft01"
            renders = root / "previews/storyboard/render01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            images = {sp._key(p["job"], p["shot"], p["moment"]): (75 + i, 85, 115)
                      for i, p in enumerate([r[1] for r in rows])}
            for _, packet_obj in rows:
                fake_render(root, packet_obj, images)
            pack_path = sp.pack(root, project, draft, renders, root / "previews/storyboard/pack01")
            doc = json.loads(pack_path.read_text(encoding="utf-8"))
            sp.approve(root, pack_path, "user", "ok")
            plate_rel = doc["action_montages"][0]["file"]
            resolution = json.loads((root / "reference-resolution.json").read_text(encoding="utf-8"))
            resolution["segments"]["S01"]["references"].append({
                "file": plate_rel, "role": "action_storyboard", "roles": [],
                "asset_id": "img_action", "picture_label": "<Picture 3>", "input_slot": "ref_image_3",
                "keyframe_control": "storyboard_panels", "file_sha256": sha(root / plate_rel)})
            project["scenes"][0]["ref_files"].append(plate_rel)
            (root / "reference-resolution.json").write_text(json.dumps(resolution), encoding="utf-8")
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            reasons = [i["reason"] for i in sp.action_binding_errors(root) if i["code"] == "E_ACTION_REF_MISSING"]
            self.assertTrue(any("A02" in r for r in reasons), reasons)
            # Binding the approved A02 still with its declared control satisfies the requirement.
            a02_rel = "previews/storyboard/render01/S01-shot02-action-A02/still.png"
            resolution["segments"]["S01"]["references"].append({
                "file": a02_rel, "role": "action_storyboard", "roles": [],
                "asset_id": "img_action_a02", "picture_label": "<Picture 4>", "input_slot": "ref_image_4",
                "keyframe_control": "reference_images", "file_sha256": sha(root / a02_rel)})
            project["scenes"][0]["ref_files"].append(a02_rel)
            (root / "reference-resolution.json").write_text(json.dumps(resolution), encoding="utf-8")
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            self.assertEqual(sp.action_binding_errors(root), [])
            # Same sha matching multiple approved moments is ambiguous, not silently first-match.
            approved_doc = json.loads((root / sp.APPROVED_PATH).read_text(encoding="utf-8"))
            a02_row = next(r for r in approved_doc["shots"] if r["moment"] == "action:A02")
            a01_row = next(r for r in approved_doc["shots"] if r["moment"] == "action:A01")
            a02_row["sha256"] = a01_row["sha256"]
            a01_rel = "previews/storyboard/render01/S01-shot02-action-A01/still.png"
            resolution["segments"]["S01"]["references"][-1]["file"] = a01_rel
            resolution["segments"]["S01"]["references"][-1]["file_sha256"] = sha(root / a01_rel)
            project["scenes"][0]["ref_files"][-1] = a01_rel
            (root / "reference-resolution.json").write_text(json.dumps(resolution), encoding="utf-8")
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            (root / sp.APPROVED_PATH).write_text(json.dumps(approved_doc), encoding="utf-8")
            dup_codes = {i["code"] for i in sp.action_binding_errors(root)}
            self.assertIn("E_ACTION_REF_INVALID", dup_codes)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
    def test_dependency_inputs_are_passed_and_prompt_change_invalidates(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            project["scenes"][0]["action_previsualization"]["moments"][1]["depends_on"] = [
                {"moment_id": "A01", "inherit": ["pose", "equipment"]}]
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            draft = root / "previews/storyboard/draft01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            packets = {r[0]: r[1] for r in rows}
            self.assertEqual(packets["S01-shot02-action-A02.json"]["action_dependencies"][0]["inherit"],
                             ["pose", "equipment"])
            for name in packets:
                text = "Keep <image1> scene and <image2> hero."
                if name == "S01-shot02-action-A02.json":
                    text += " Carry <image3> pose and equipment into the contact."
                (draft / name.replace(".json", ".txt")).write_text(text, encoding="utf-8")
            seen = {}

            def fake_backend(spec, *, prompt_file, out_dir, references, seed, aspect_ratio,
                             workflow_out=None, base=None):
                seen[Path(prompt_file).parent.name] = [r.get("slot") for r in references]
                write_png(Path(out_dir) / "still.png", 256, 256, (40, 60 + len(seen), 110))

            with mock.patch.object(sp.iea, "render_preview", side_effect=fake_backend):
                imgs = sp.render_all(root, project, draft, root / "previews/storyboard/render01")
            self.assertEqual(len(imgs), 3)
            self.assertEqual(seen["S01-shot02-action-A02"], [1, 2, "dep_A01"])
            run_a02 = json.loads((root / "previews/storyboard/render01/S01-shot02-action-A02/preview-run.json")
                                 .read_text(encoding="utf-8"))
            dep = run_a02["action_dependency_inputs"][0]
            self.assertEqual(dep["moment_id"], "A01")
            self.assertEqual(dep["input_index"], 3)
            self.assertEqual(dep["sha256"], sha(root / "previews/storyboard/render01/S01-shot02-action-A01/still.png"))
            # R02: reference authority is compiled into the actual image prompt, not only the packet note.
            compiled = (root / "previews/storyboard/render01/S01-shot02-action-A02/image-prompt.txt").read_text(
                encoding="utf-8")
            self.assertIn("Reference scope (binding contract, compiler-applied)", compiled)
            self.assertIn("<image3> is the preceding action-moment still for moment A01; it contributes pose, equipment to this still.",
                          compiled)
            self.assertIn("This shot's own references and director description remain the authority for framing", compiled)
            pack_path = sp.pack(root, project, draft, root / "previews/storyboard/render01",
                                root / "previews/storyboard/pack01")
            doc = json.loads(pack_path.read_text(encoding="utf-8"))
            a02_row = next(r for r in doc["shots"] if r["moment"] == "action:A02")
            self.assertEqual(a02_row["action_dependency_inputs"][0]["moment_id"], "A01")
            sp.approve(root, pack_path, "user", "dependency chain checked")
            self.assertEqual(sp.approved_errors(root), [])
            # R05: manifest validation reconciles the required dependency set; a dropped record is caught.
            approved_doc = json.loads((root / sp.APPROVED_PATH).read_text(encoding="utf-8"))
            a02_approved = next(r for r in approved_doc["shots"] if r["moment"] == "action:A02")
            a02_approved["action_dependency_inputs"] = []
            dep_issues = sp.validate_manifest(root, approved_doc, project=project)
            self.assertTrue(any(i["code"] == "E_STORYBOARD_PREVIEW_ACTION"
                                and "missing=['A01']" in i["reason"] for i in dep_issues), dep_issues)
            # Real prompt content change while plan stays untouched must invalidate the still.
            project["scenes"][0]["prompt"] = project["scenes"][0]["prompt"].replace(
                "Hero strikes.", "Hero closes eyes.")
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            stale = {i["code"] for i in sp.approved_errors(root)}
            self.assertIn("E_STORYBOARD_PREVIEW_CONTENT_STALE", stale)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
    def test_render_all_resume_reselects_candidate_without_rerun(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            draft = root / "previews/storyboard/draft01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            for name, _ in rows:
                (draft / name.replace(".json", ".txt")).write_text(
                    "Keep <image1> and <image2>.", encoding="utf-8")
            calls = []

            def fake_backend(spec, *, prompt_file, out_dir, references, seed, aspect_ratio,
                             workflow_out=None, base=None):
                stem = Path(prompt_file).parent.name
                calls.append(stem)
                if stem == "S01-shot01":
                    write_png(Path(out_dir) / "a.png", 256, 256, (1, 2, 3))
                    write_png(Path(out_dir) / "b.png", 256, 256, (4, 5, 6))
                else:
                    write_png(Path(out_dir) / "still.png", 256, 256, (7, 8, 9))

            with mock.patch.object(sp.iea, "render_preview", side_effect=fake_backend):
                with self.assertRaisesRegex(ValueError, "select one explicitly"):
                    sp.render_all(root, project, draft, root / "previews/storyboard/render01")
                self.assertEqual(calls, ["S01-shot01"])
                record = json.loads((root / "previews/storyboard/render01/S01-shot01/preview-run.json")
                                    .read_text(encoding="utf-8"))
                self.assertIsNone(record["selected_candidate"])
                self.assertEqual(len(record["images"]), 2)
                imgs = sp.render_all(root, project, draft, root / "previews/storyboard/render01",
                                     selections={"S01-shot01": 2}, resume=True)
            self.assertEqual(len(imgs), 3)
            self.assertEqual(calls, ["S01-shot01", "S01-shot02-action-A01", "S01-shot02-action-A02"])
            run = json.loads((root / "previews/storyboard/render01/S01-shot01/preview-run.json")
                             .read_text(encoding="utf-8"))
            self.assertEqual(run["selected_candidate"]["file"], "b.png")
            self.assertEqual(run["selected_candidate"]["policy"], "explicit_index")

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
    def test_upstream_reselect_invalidates_dependent_resume_node(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            project["scenes"][0]["action_previsualization"]["moments"][1]["depends_on"] = [
                {"moment_id": "A01", "inherit": ["pose", "equipment"]}]
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            draft = root / "previews/storyboard/draft01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            for name, _ in rows:
                text = "Keep <image1> and <image2>."
                if name == "S01-shot02-action-A02.json":
                    text += " Carry <image3>."
                (draft / name.replace(".json", ".txt")).write_text(text, encoding="utf-8")
            calls = []

            def fake_backend(spec, *, prompt_file, out_dir, references, seed, aspect_ratio,
                             workflow_out=None, base=None):
                stem = Path(prompt_file).parent.name
                calls.append(stem)
                if stem == "S01-shot02-action-A01":
                    write_png(Path(out_dir) / "a.png", 256, 256, (10, 20, 30))
                    write_png(Path(out_dir) / "b.png", 256, 256, (40, 50, 60))
                else:
                    write_png(Path(out_dir) / "still.png", 256, 256, (70, 80, 90))

            with mock.patch.object(sp.iea, "render_preview", side_effect=fake_backend):
                sp.render_all(root, project, draft, root / "previews/storyboard/render01",
                              selections={"S01-shot02-action-A01": 1})
                self.assertEqual(calls, ["S01-shot01", "S01-shot02-action-A01", "S01-shot02-action-A02"])
                old_a02 = json.loads((root / "previews/storyboard/render01/S01-shot02-action-A02/preview-run.json")
                                     .read_text(encoding="utf-8"))
                self.assertEqual(old_a02["action_dependency_inputs"][0]["sha256"],
                                 sha(root / "previews/storyboard/render01/S01-shot02-action-A01/a.png"))
                sp.render_all(root, project, draft, root / "previews/storyboard/render01",
                              selections={"S01-shot02-action-A01": 2}, resume=True)
            self.assertEqual(calls, ["S01-shot01", "S01-shot02-action-A01", "S01-shot02-action-A02",
                                     "S01-shot02-action-A02"])
            run_a01 = json.loads((root / "previews/storyboard/render01/S01-shot02-action-A01/preview-run.json")
                                 .read_text(encoding="utf-8"))
            self.assertEqual(run_a01["selected_candidate"]["file"], "b.png")
            new_a02 = json.loads((root / "previews/storyboard/render01/S01-shot02-action-A02/preview-run.json")
                                 .read_text(encoding="utf-8"))
            self.assertEqual(new_a02["action_dependency_inputs"][0]["sha256"],
                             sha(root / "previews/storyboard/render01/S01-shot02-action-A01/b.png"))
            self.assertTrue((root / "previews/storyboard/render01/_superseded/S01-shot02-action-A02-1").is_dir())

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
    def test_director_content_change_invalidates_only_that_shot(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            draft = root / "previews/storyboard/draft01"
            renders = root / "previews/storyboard/render01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            images = {sp._key(p["job"], p["shot"], p["moment"]): (70, 100 + i, 120) for i, p in enumerate([r[1] for r in rows])}
            for _, packet in rows:
                fake_render(root, packet, images)
            pack_path = sp.pack(root, project, draft, renders, root / "previews/storyboard/pack01")
            sp.approve(root, pack_path, "user", "ok")
            # Real director content change: camera design of the action shot changes in the plan.
            plan_path = root / "task/drama/drama-plan.json"
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            plan["scenes"][0]["shots"][1]["camera_design"] = {"mode": "handheld_chase"}
            plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            issues = sp.approved_errors(root)
            stale = [i for i in issues if i["code"] == "E_STORYBOARD_PREVIEW_CONTENT_STALE"]
            self.assertEqual(len(stale), 2)   # both action moments of Shot 2
            self.assertTrue(all("shot02" in i["reason"] for i in stale))
            with self.assertRaises(ValueError):
                sp.pack(root, project, draft, renders, root / "previews/storyboard/pack02")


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