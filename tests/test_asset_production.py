import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))
import asset_requirements as reqs
import drama_binding as binding
from tools import project_cli


def _plan():
    return {
        "schema_version": "drama-director-plan/v2",
        "project_id": "asset-closure-test",
        "scenes": [{
            "scene_id": "SC01",
            "location_asset_id": "SCN-SC01",
            "scene_timeline": {
                "composition_events": [
                    {"event_id": "CMP-1", "start": 0, "end": 5,
                     "frame_subjects": ["CHAR-A", "CHAR-B"]},
                ],
            },
            "blocking": {
                "prop_states": [
                    {"asset_id": "PROP-SWORD", "holder": "CHAR-A", "grip": "right", "state": "intact"},
                ],
                "state_timeline": [
                    {"state_id": "ST-1", "at": 0, "event_refs": [],
                     "characters": [
                         {"character_id": "CHAR-A", "appearance_state_asset_ids": ["AST-A-HURT"]},
                         {"character_id": "CHAR-B"},
                     ],
                     "props": [{"asset_id": "PROP-SWORD"}]},
                    {"state_id": "ST-2", "at": 3, "event_refs": [],
                     "characters": [
                         {"character_id": "CHAR-A", "appearance_state_asset_ids": ["AST-A-HURT"]},
                         {"character_id": "CHAR-B"},
                     ],
                     "props": [{"asset_id": "PROP-SWORD", "visual_state_asset_id": "AST-SWORD-BROKEN"}]},
                ],
            },
            "shots": [
                {"shot_id": "SH01", "reference_character_ids": ["CHAR-A", "CHAR-B"], "composition": {"frame_subjects": ["CHAR-A", "CHAR-B"]}},
                {"shot_id": "SH02", "reference_character_ids": ["CHAR-A", "CHAR-B"], "composition": {"frame_subjects": ["CHAR-A", "CHAR-B"]}},
            ],
            "jobs": [
                {"job_id": "S01", "h3_mode": "Ref2VA", "shot_refs": ["SH01"],
                 "scene_time_range": [0, 2]},
                {"job_id": "S02", "h3_mode": "Ref2VA", "shot_refs": ["SH02"],
                 "scene_time_range": [3, 5]},
            ],
        }],
    }


class AssetProductionClosure(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "project"
        (self.root / "task/drama").mkdir(parents=True)
        (self.root / "task/common").mkdir(parents=True)
        (self.root / "assets").mkdir(parents=True)
        (self.root / "project.json").write_text(json.dumps({"mode": "drama"}))
        (self.root / "task/drama/drama-plan.json").write_text(
            json.dumps(_plan(), ensure_ascii=False, indent=2))
        (self.root / "task/common/asset-registry.json").write_text(
            json.dumps({"schema_version": "asset-registry/v1", "assets": []}))
        self.plan = _plan()
        self.candidates = self.base / "candidates"
        self.candidates.mkdir()

    def image(self, name, payload=None):
        path = self.candidates / name
        path.write_bytes((payload or name).encode("utf-8") * 8)
        return path

    def fulfill_all(self, approve=True):
        results = []
        files = {
            "character_identity:CHAR-A": ("char_a.png", "CHAR-A"),
            "character_identity:CHAR-B": ("char_b.png", "CHAR-B"),
            "character_state:CHAR-A:AST-A-HURT": ("ast_a_hurt.png", "AST-A-HURT"),
            "scene:SC01:environment:master": ("scene_sc01.png", "SCN-SC01"),
            "prop:PROP-SWORD:visual": ("prop_sword.png", "PROP-SWORD"),
            "prop_state:PROP-SWORD:AST-SWORD-BROKEN": ("sword_broken.png", "AST-SWORD-BROKEN"),
        }
        for req_id, (name, asset_id) in files.items():
            result = reqs.fulfill(self.root, req_id, self.image(name), approve=approve)
            self.assertEqual(result["asset"]["asset_id"], asset_id)
            results.append(result)
        return results

    def test_requirements_derived_from_plan_and_reused(self):
        doc = reqs.derive_requirements(self.root, self.plan)
        self.assertEqual(doc["status"], "NEEDS_PRODUCTION")
        self.assertEqual(doc["summary"]["gaps"], 5)
        by_id = {r["requirement_id"]: r for r in doc["requirements"]}
        self.assertEqual(set(by_id), {
            "character_identity:CHAR-A",
            "character_identity:CHAR-B",
            "character_state:CHAR-A:AST-A-HURT",
            "prop:PROP-SWORD:visual",
            "prop_state:PROP-SWORD:AST-SWORD-BROKEN",
        })
        self.assertFalse(any(r["kind"] == "scene_environment" for r in doc["requirements"]))
        self.assertEqual(by_id["character_state:CHAR-A:AST-A-HURT"]["jobs"], ["S01", "S02"])
        self.assertEqual(by_id["prop_state:PROP-SWORD:AST-SWORD-BROKEN"]["jobs"], ["S02"])
        self.assertEqual(by_id["character_identity:CHAR-A"]["asset_role"], "character_sheet")
        self.assertEqual(by_id["character_state:CHAR-A:AST-A-HURT"]["reference_images"], [])

    def test_scene_views_declared_explicitly_produce_declared_roles(self):
        plan = json.loads(json.dumps(self.plan))
        plan["scenes"][0]["shots"][0]["scene_views"] = ["master", "reverse"]
        doc = reqs.derive_requirements(self.root, plan)
        by_id = {r["requirement_id"]: r for r in doc["requirements"]}
        self.assertIn("scene:SC01:environment:master", by_id)
        self.assertIn("scene:SC01:environment:reverse", by_id)
        self.assertNotIn("scene:SC01:environment:supplement:x", by_id)
        self.assertEqual(by_id["scene:SC01:environment:reverse"]["view_role"], "reverse")
        self.assertFalse(reqs.production_authorized_by_default("scene_environment", "master"))
        self.assertFalse(reqs.production_authorized_by_default("scene_environment", "reverse"))

    def test_declarations_do_not_expand_into_other_art_assets(self):
        # Only prop_states / state_timeline mentions without frame_subjects or scene_views:
        # no scene environment, no character identity, no prop identity auto-projection.
        bare = {
            "schema_version": "drama-director-plan/v2",
            "scenes": [{
                "scene_id": "SC09",
                "location_asset_id": "SCN-SC09",
                "blocking": {
                    "prop_states": [{"asset_id": "PROP-ORBIT", "holder": "CHAR-X"}],
                    "state_timeline": [{
                        "at": 0,
                        "characters": [{"character_id": "CHAR-X", "appearance_state_asset_ids": ["AST-X-WET"]}],
                    }],
                },
                "shots": [{"shot_id": "SH91"}],
                "jobs": [{"job_id": "J91", "shot_refs": ["SH91"], "scene_time_range": [0, 4]}],
            }],
        }
        doc = reqs.derive_requirements(self.root, bare)
        kinds = {r["kind"] for r in doc["requirements"]}
        self.assertNotIn("scene_environment", kinds)
        self.assertNotIn("character_identity", kinds)
        self.assertNotIn("prop", kinds)
        self.assertEqual(kinds, {"character_state"})

        # Explicitly declaring a single keyframe request expands into nothing else.
        (self.root / "task/drama/drama-plan.json").write_text(json.dumps(bare), encoding="utf-8")
        (self.root / "task/common/asset-registry.json").write_text(json.dumps({
            "schema_version": "asset-registry/v1", "assets": [],
            "requests": [{"kind": "keyframe", "asset_id": "KF-ONLY", "shot_id": "SH91",
                          "keyframe_order": 1, "temporal_role": "opening_keyframe",
                          "keyframe_control": "native_keyframe"}],
        }), encoding="utf-8")
        kdoc = reqs.derive_requirements(self.root, bare)
        self.assertEqual({r["kind"] for r in kdoc["requirements"]}, {"character_state", "keyframe"})

        # A single declared character identity gap does not expand into scene views or props.
        (self.root / "task/common/asset-registry.json").write_text(json.dumps({
            "schema_version": "asset-registry/v1", "assets": [], "requests": [],
        }), encoding="utf-8")
        only_char = json.loads(json.dumps(bare))
        only_char["scenes"][0]["shots"][0]["composition"] = {"frame_subjects": ["CHAR-ONLY"]}
        only_char["scenes"][0]["jobs"][0]["shot_refs"] = ["SH91"]
        self.assertNotIn("character_identity", {r["kind"] for r in
                         reqs.derive_requirements(self.root, only_char)["requirements"]})
        only_char["scenes"][0]["jobs"][0]["reference_character_ids"] = ["CHAR-ONLY"]
        odoc = reqs.derive_requirements(self.root, only_char)
        okinds = sorted(r["kind"] for r in odoc["requirements"])
        self.assertEqual(okinds, ["character_identity", "character_state"])
        job_refs = reqs.derive_job_reference_ids(only_char, {"assets": [], "references": []})
        self.assertEqual(job_refs["J91"], [])

    def test_storyboard_and_action_assets_use_generic_asset_lane_without_preview_artifacts(self):
        plan = json.loads(json.dumps(_plan()))
        scene = plan["scenes"][0]
        plan["lineart_keyframes"] = [{
            "id": "LK1", "shot_id": "SH01", "purpose": "complex blocking",
            "why_text_insufficient": "text cannot express multi-person spacing",
            "panels": [{"shot_id": "SH01"}, {"shot_id": "SH01"}],
        }]
        scene["shots"][0]["action_previsualization"] = {
            "status": "required", "reason": "weapon contact",
            "moments": [{"id": "A01", "purpose": "contact", "shot_id": "SH01"}],
            "delivery": {"control": "storyboard_panels", "required_model_input": True},
        }
        doc = reqs.derive_requirements(self.root, plan)
        by_id = {r["requirement_id"]: r for r in doc["requirements"]}
        self.assertEqual(by_id["storyboard_lineart:LK1"]["kind"], "storyboard_lineart")
        self.assertEqual(by_id["storyboard_lineart:LK1"]["asset_id"], "LINEART-LK1")
        self.assertEqual(by_id["storyboard_lineart:LK1"]["jobs"], ["S01"])
        self.assertEqual(by_id["storyboard_lineart:LK1"]["panels"][0]["shot_id"], "SH01")
        self.assertEqual(by_id["action_storyboard:S01"]["kind"], "action_storyboard")
        self.assertEqual(by_id["action_storyboard:S01"]["asset_id"], "ACTION-S01")
        self.assertEqual(by_id["action_storyboard:S01"]["moment_ids"], ["A01"])
        self.assertEqual(by_id["action_storyboard:S01"]["keyframe_control"], "storyboard_panels")
        self.assertTrue(reqs.production_authorized_by_default("storyboard_lineart"))
        self.assertTrue(reqs.production_authorized_by_default("action_storyboard"))
        self.assertTrue(reqs.production_authorized_by_default("keyframe"))

        (self.root / "task/drama/drama-plan.json").write_text(
            json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        (self.root / "previews/storyboard").mkdir(parents=True, exist_ok=True)
        (self.root / "previews/storyboard/stale.json").write_text("{}", encoding="utf-8")
        reqs.fulfill(self.root, "storyboard_lineart:LK1", self.image("lineart.png"), approve=True)
        reqs.fulfill(self.root, "action_storyboard:S01", self.image("action.png"), approve=True)
        refmap = json.loads((self.root / "task/reference-map.json").read_text(encoding="utf-8"))
        assets = {a["asset_id"]: a for a in refmap["assets"]}
        self.assertEqual(assets["LINEART-LK1"]["role"], "camera_composition")
        self.assertNotIn("keyframe_control", assets["LINEART-LK1"])
        self.assertNotIn("shot_id", assets["LINEART-LK1"])
        self.assertEqual(assets["ACTION-S01"]["role"], "action_storyboard")
        self.assertEqual(assets["ACTION-S01"]["keyframe_control"], "storyboard_panels")
        for field in ("shot_id", "keyframe_order", "time_position", "temporal_role"):
            self.assertNotIn(field, assets["ACTION-S01"])
        after = {r["requirement_id"]: r for r in reqs.derive_requirements(self.root, plan)["requirements"]}
        self.assertEqual(after["storyboard_lineart:LK1"]["status"], "covered")
        self.assertEqual(after["action_storyboard:S01"]["status"], "covered")
        self.assertFalse((self.root / "task/storyboard-preview.json").exists())

    def test_keyframe_requests_bind_native_first_last_and_intermediate_fields(self):
        (self.root / "task/drama/drama-plan.json").write_text("{}", encoding="utf-8")
        requests = [
            {"kind": "keyframe", "asset_id": "KF-OPEN", "shot_id": "SH01",
             "keyframe_order": 1, "temporal_role": "opening_keyframe", "keyframe_control": "native_keyframe"},
            {"kind": "keyframe", "asset_id": "KF-MID", "shot_id": "SH01",
             "keyframe_order": 2, "temporal_role": "intermediate", "keyframe_control": "native_keyframe",
             "time_position": 0.5},
            {"kind": "keyframe", "asset_id": "KF-END", "shot_id": "SH01",
             "keyframe_order": 3, "temporal_role": "end", "keyframe_control": "native_keyframe"},
        ]
        (self.root / "task/common/asset-registry.json").write_text(
            json.dumps({"schema_version": "asset-registry/v1", "assets": [], "requests": requests}),
            encoding="utf-8")
        doc = reqs.derive_requirements(self.root, {})
        self.assertEqual({r["requirement_id"] for r in doc["requirements"]},
                         {"request:KF-OPEN", "request:KF-MID", "request:KF-END"})
        for req_id, name in (("request:KF-OPEN", "open.png"), ("request:KF-MID", "mid.png"),
                             ("request:KF-END", "end.png")):
            reqs.fulfill(self.root, req_id, self.image(name), approve=True)
        refmap = json.loads((self.root / "task/reference-map.json").read_text(encoding="utf-8"))
        assets = {a["asset_id"]: a for a in refmap["assets"]}
        self.assertEqual(assets["KF-OPEN"]["role"], "opening_hero_keyframe")
        self.assertEqual(assets["KF-OPEN"]["temporal_role"], "opening_keyframe")
        self.assertEqual(assets["KF-OPEN"]["keyframe_control"], "native_keyframe")
        self.assertEqual(assets["KF-MID"]["keyframe_order"], 2)
        self.assertEqual(assets["KF-MID"]["time_position"], 0.5)
        self.assertEqual(assets["KF-END"]["temporal_role"], "end")
        self.assertEqual(assets["KF-END"]["keyframe_control"], "native_keyframe")
        self.assertEqual(reqs.fulfill(
            self.root, "request:KF-END", self.image("end.png"), approve=True)["duplicate"], False)

    def test_storyboard_root_lineart_derives_without_drama_plan(self):
        (self.root / "task/drama/drama-plan.json").rename(self.root / "task/drama/plan.bak")
        (self.root / "task/storyboard.json").write_text(json.dumps({
            "lineart_keyframes": [{
                "id": "D1", "shot_id": "SH01", "purpose": "formation",
                "why_text_insufficient": "complex spacing",
                "panels": [{"shot_id": "SH01"}, {"shot_id": "SH01"}],
            }],
        }), encoding="utf-8")
        doc = reqs.derive_requirements(self.root)
        self.assertEqual(doc["status"], "NEEDS_PRODUCTION")
        by_id = {r["requirement_id"]: r for r in doc["requirements"]}
        self.assertEqual(by_id["storyboard_lineart:D1"]["asset_id"], "LINEART-D1")

    def test_fulfill_registers_binds_and_closes_gaps(self):
        results = self.fulfill_all(approve=True)
        labels = [r["reference_map"]["label"] for r in results]
        self.assertEqual(labels, [f"<Picture {i}>" for i in range(1, 7)])
        doc = reqs.derive_requirements(self.root, self.plan)
        self.assertEqual(doc["status"], "READY")
        self.assertEqual(doc["gaps"], [])

        refmap = json.loads((self.root / "task/reference-map.json").read_text(encoding="utf-8"))
        import jsonschema
        schema = json.loads((ROOT / "schemas/reference-map.schema.json").read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(schema).validate(refmap)
        manifest = json.loads((self.root / "assets/manifest.json").read_text(encoding="utf-8"))
        registry = json.loads((self.root / "task/common/asset-registry.json").read_text(encoding="utf-8"))
        self.assertEqual({a["asset_id"] for a in manifest["assets"]}, {
            "CHAR-A", "CHAR-B", "AST-A-HURT", "SCN-SC01", "PROP-SWORD", "AST-SWORD-BROKEN"})
        reg = {a["asset_id"]: a for a in registry["assets"]}
        self.assertEqual(reg["AST-A-HURT"]["owner_id"], "CHAR-A")
        self.assertEqual(reg["AST-A-HURT"]["approval"]["status"], "approved")
        assets = {a["asset_id"]: a for a in refmap["assets"]}
        self.assertEqual(assets["CHAR-A"]["role"], "identity_costume")
        self.assertEqual(assets["CHAR-A"]["effective_scope"], ["all"])
        self.assertEqual(assets["SCN-SC01"]["effective_scope"], ["scene:SC01"])
        self.assertEqual(assets["AST-SWORD-BROKEN"]["effective_scope"], ["S02"])
        self.assertEqual(assets["AST-A-HURT"]["state_key"], "AST-A-HURT")

        # Stateful appearance/prop asset must not claim the base costume/prop
        # dimensions, otherwise build would see two authorities for one owner.
        self.assertNotIn("costume", assets["AST-A-HURT"]["authority_dimensions"])
        self.assertNotIn("material", assets["AST-SWORD-BROKEN"]["authority_dimensions"])

        # A second call with the same file is idempotent for coverage.
        again = reqs.fulfill(self.root, "character_identity:CHAR-A", self.image("char_a.png"), approve=True)
        self.assertEqual(again["asset"]["asset_id"], "CHAR-A")
        self.assertEqual(reqs.derive_requirements(self.root, self.plan)["status"], "READY")

    def test_draft_state_is_not_covered_and_scope_expands_by_design(self):
        self.fulfill_all(approve=False)
        doc = reqs.derive_requirements(self.root, self.plan)
        self.assertEqual(doc["status"], "NEEDS_PRODUCTION")
        gaps = {r["requirement_id"]: r for r in doc["gaps"]}
        self.assertEqual(set(gaps), {
            "character_state:CHAR-A:AST-A-HURT",
            "prop_state:PROP-SWORD:AST-SWORD-BROKEN",
        })
        self.assertIn("not_approved", gaps["character_state:CHAR-A:AST-A-HURT"]["gap"])
        # Approve the state files via a normal fulfill call on the same path.
        reqs.fulfill(self.root, "character_state:CHAR-A:AST-A-HURT",
                     self.image("ast_a_hurt.png"), approve=True)
        reqs.fulfill(self.root, "prop_state:PROP-SWORD:AST-SWORD-BROKEN",
                     self.image("sword_broken.png"), approve=True)
        self.assertEqual(reqs.derive_requirements(self.root, self.plan)["status"], "READY")

        # Adding a new on-screen character to an existing plan reuses the old
        # identity asset (no regeneration) and only asks for the new character.
        plan = _plan()
        plan["scenes"][0]["shots"][0]["composition"]["frame_subjects"].append("CHAR-C")
        plan["scenes"][0]["shots"][1]["composition"]["frame_subjects"].append("CHAR-C")
        self.assertEqual(reqs.derive_requirements(self.root, plan)["gaps"], [])
        plan["scenes"][0]["shots"][0]["reference_character_ids"].append("CHAR-C")
        doc2 = reqs.derive_requirements(self.root, plan)
        self.assertEqual(doc2["gaps"][0]["jobs"], ["S01"])
        new_gaps = {r["requirement_id"] for r in doc2["gaps"]}
        self.assertEqual(new_gaps, {"character_identity:CHAR-C"})

    def test_visible_character_does_not_expand_director_identity_binding(self):
        # Both shots show B. Only the first calls for B's reference.
        self.plan["scenes"][0]["shots"][1]["reference_character_ids"].remove("CHAR-B")
        (self.root / "task/drama/drama-plan.json").write_text(json.dumps(self.plan), encoding="utf-8")
        self.fulfill_all()
        refmap = json.loads((self.root / "task/reference-map.json").read_text(encoding="utf-8"))
        identity = next(a for a in refmap["assets"] if a.get("asset_id") == "CHAR-B")
        self.assertEqual(identity["effective_scope"], ["all"])
        scoped = binding.scoped(refmap, self.plan)
        bound = next(a for a in scoped["assets"] if a.get("asset_id") == "CHAR-B")
        self.assertEqual(bound["effective_scope"], ["S01"])
        self.assertEqual(identity["effective_scope"], ["all"])
        derived = reqs.derive_job_reference_ids(self.plan, refmap)
        self.assertIn("REF-CHAR-B", derived["S01"])
        self.assertNotIn("REF-CHAR-B", derived["S02"])
        slots, errors = binding.preview(self.root, self.plan)
        self.assertEqual(errors, [])
        self.assertIn("assets/images/char_b.png", [s["file"] for s in slots["S01"]])
        self.assertNotIn("assets/images/char_b.png", [s["file"] for s in slots["S02"]])
        # Moving the assignment must not regenerate B or inherit the original scope prose.
        shots = self.plan["scenes"][0]["shots"]
        shots[0]["reference_character_ids"].remove("CHAR-B")
        shots[1]["reference_character_ids"].append("CHAR-B")
        moved = reqs.derive_job_reference_ids(self.plan, refmap)
        self.assertNotIn("REF-CHAR-B", moved["S01"])
        self.assertIn("REF-CHAR-B", moved["S02"])
        self.assertFalse(reqs.derive_requirements(self.root, self.plan)["gaps"])

    def test_reference_ids_derived_without_handwritten_job_field(self):
        self.fulfill_all(approve=True)
        refmap = json.loads((self.root / "task/reference-map.json").read_text(encoding="utf-8"))
        # Without scene_views, no scene master environment image is auto-injected.
        derived = reqs.derive_job_reference_ids(self.plan, refmap)
        self.assertTrue(derived["S01"])
        self.assertTrue(derived["S02"])
        refs = {r["id"]: r for r in refmap["references"]}
        self.assertNotIn("REF-AST-SWORD-BROKEN", derived["S01"])
        self.assertIn("REF-AST-SWORD-BROKEN", derived["S02"])
        self.assertIn("REF-AST-A-HURT", derived["S01"])
        self.assertNotIn("REF-SCN-SC01", derived["S01"])
        self.assertNotIn("REF-SCN-SC01", derived["S02"])
        for jid in ("S01", "S02"):
            self.assertTrue(all(rid in refs for rid in derived[jid]))

        # Explicit scene_views declaration binds the declared view only for that Job.
        plan = json.loads(json.dumps(self.plan))
        plan["scenes"][0]["shots"][0]["scene_views"] = ["master"]
        (self.root / "task/drama/drama-plan.json").write_text(
            json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        derived_declared = reqs.derive_job_reference_ids(plan, refmap)
        self.assertIn("REF-SCN-SC01", derived_declared["S01"])
        self.assertNotIn("REF-SCN-SC01", derived_declared["S02"])
        slots, errors = binding.preview(self.root, plan)
        self.assertEqual(errors, [])
        s01_files = [row["file"] for row in slots["S01"]]
        s02_files = [row["file"] for row in slots["S02"]]
        self.assertIn("assets/images/char_a.png", s01_files)
        self.assertIn("assets/images/scene_sc01.png", s01_files)
        self.assertNotIn("assets/images/sword_broken.png", s01_files)
        self.assertIn("assets/images/sword_broken.png", s02_files)

    def test_asset_production_probe_and_stop_reason(self):
        plan = json.loads(json.dumps(self.plan))
        plan["scenes"][0]["shots"][0]["scene_views"] = ["master"]
        (self.root / "task/drama/drama-plan.json").write_text(
            json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        probe = project_cli._asset_production_probe(self.root, plan_doc=plan)
        self.assertEqual(probe["status"], "NEEDS_PRODUCTION")
        self.assertEqual(probe["summary"]["gaps"], 6)
        self.assertIn('knowledge context --project', probe["commands"]["job_context"])
        self.assertIn('--job "<JOB>"', probe["commands"]["job_context"])
        first = probe["requirements"][0]
        self.assertEqual(first["kind"], "character_identity")
        self.assertTrue(first["auto_produce"])
        self.assertIn("assets produce", first["produce_command"])
        self.assertNotIn("--authorized", first["produce_command"])
        scene = next(r for r in probe["requirements"] if r["kind"] == "scene_environment")
        self.assertFalse(scene["auto_produce"])
        self.assertIn("--authorized", scene["produce_command"])
        self.assertIn("--view-role master", scene["fulfill_command"])
        self.assertIn("assets fulfill", first["fulfill_command"])
        self.assertEqual(first["prompt_file"], f"assets/prompts/{reqs.prompt_slug(first['requirement_id'])}.txt")

        out = project_cli._advance_result(
            {"action": "PRODUCE_ASSETS", "stage": "design", "route": "drama",
             "next_query": "q", "issues": [], "asset_production": probe}, False)
        self.assertEqual(out["stop_reason"], "NEEDS_ASSET_PRODUCTION")
        self.assertIn("asset_production", out)
        task = project_cli._advance_task_context(
            {"stage": "design", "action": "PRODUCE_ASSETS", "asset_production": probe})
        self.assertEqual(task["asset_production"]["summary"]["gaps"], 6)

    def _produce_ns(self, req_id, prompt, **over):
        from types import SimpleNamespace
        base = dict(
            sub="produce", dir=str(self.root), requirement=req_id,
            prompt_file=str(prompt), image=None, out_dir="", asset_role="",
            count=1, seed=None, base=None, timeout=None, canvas_empty=False,
            aspect_ratio=None, workflow_out=None, authorized=False,
            dry_run=True, plan=None, json=False,
        )
        base.update(over)
        return SimpleNamespace(**base)

    def test_produce_requires_authorization_or_dry_run(self):
        """场景补充视角/道具/状态图：无授权只允许 --dry-run。"""
        probe = project_cli._asset_production_probe(self.root, plan_doc=self.plan)
        prop = next(r for r in probe["requirements"] if r["kind"] == "prop")
        prompt = self.root / prop["prompt_file"]
        prompt.parent.mkdir(parents=True, exist_ok=True)
        prompt.write_text("道具设定：长剑，钢制剑身，无人物无文字", encoding="utf-8")
        with patch("builtins.print"):
            self.assertEqual(project_cli.cmd_assets(self._produce_ns(prop["requirement_id"], prompt)), 0)
        with self.assertRaises(ValueError):
            project_cli.cmd_assets(self._produce_ns(prop["requirement_id"], prompt, dry_run=False))

    def test_produce_character_identity_authorized_by_default(self):
        """出镜角色身份缺口默认自动生成：无 --authorized 也直接进入生图，不触发模型。"""
        probe = project_cli._asset_production_probe(self.root, plan_doc=self.plan)
        first = probe["requirements"][0]
        self.assertEqual(first["kind"], "character_identity")
        prompt = self.root / first["prompt_file"]
        prompt.parent.mkdir(parents=True, exist_ok=True)
        prompt.write_text("角色设定板，中性灰棚，单一人物", encoding="utf-8")
        calls = []
        with patch("gen_image.main", side_effect=lambda argv: calls.append(list(argv)) or 0), \
             patch("builtins.print"):
            self.assertEqual(
                project_cli.cmd_assets(self._produce_ns(first["requirement_id"], prompt, dry_run=False)), 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][calls[0].index("--asset-role") + 1], "character_sheet")
        self.assertFalse(reqs.production_authorized_by_default("scene_environment"))
        self.assertFalse(reqs.production_authorized_by_default("scene_environment", None))
        self.assertFalse(reqs.production_authorized_by_default("scene_environment", "master"))
        self.assertFalse(reqs.production_authorized_by_default("scene_environment", "reverse"))
        self.assertFalse(reqs.production_authorized_by_default("scene_environment", "supplement"))
        self.assertFalse(reqs.production_authorized_by_default("scene_state", "master"))
        self.assertFalse(reqs.production_authorized_by_default("prop"))
        self.assertTrue(reqs.production_authorized_by_default("character_identity"))

    def test_produce_scene_environment_requires_explicit_authorized(self):
        plan = json.loads(json.dumps(self.plan))
        plan["scenes"][0]["shots"][0]["scene_views"] = ["master", "reverse"]
        (self.root / "task/drama/drama-plan.json").write_text(
            json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        probe = project_cli._asset_production_probe(self.root, plan_doc=plan)
        scene = next(r for r in probe["requirements"]
                     if r["kind"] == "scene_environment" and r.get("view_role") == "master")
        prompt = self.root / scene["prompt_file"]
        prompt.parent.mkdir(parents=True, exist_ok=True)
        prompt.write_text("场景主视角参考，空镜", encoding="utf-8")
        with patch("gen_image.main", return_value=0) as gen_main, patch("builtins.print"):
            with self.assertRaises(ValueError):
                project_cli.cmd_assets(self._produce_ns(
                    scene["requirement_id"], prompt, dry_run=False))
            gen_main.assert_not_called()
            self.assertEqual(project_cli.cmd_assets(self._produce_ns(
                scene["requirement_id"], prompt, dry_run=False, authorized=True)), 0)
            gen_main.assert_called_once()

    def test_produce_character_identity_dry_run_hint_uses_auto_authorization(self):
        probe = project_cli._asset_production_probe(self.root, plan_doc=self.plan)
        first = next(r for r in probe["requirements"] if r["kind"] == "character_identity")
        prompt = self.root / first["prompt_file"]
        prompt.parent.mkdir(parents=True, exist_ok=True)
        prompt.write_text("角色设定板，中性灰棚，单一人物", encoding="utf-8")
        printed = []
        with patch("builtins.print", side_effect=lambda *a, **k: printed.append(" ".join(map(str, a)))):
            self.assertEqual(
                project_cli.cmd_assets(self._produce_ns(first["requirement_id"], prompt)), 0)
        text = "\n".join(printed)
        self.assertIn("默认自动生成", text)
        self.assertNotIn("确认用户授权后加 --authorized", text)

    def test_reverse_view_requirement_derivation_binding_and_derived_from(self):
        """Shot 声明 master/reverse → 需求派生只认声明视角、fulfill 记 derived_from；Job 注入按视角过滤。"""
        plan = _plan()
        plan["scenes"][0]["shots"][0]["scene_views"] = ["master"]
        plan["scenes"][0]["shots"][1]["scene_views"] = ["reverse"]
        (self.root / "task/drama/drama-plan.json").write_text(
            json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        doc = reqs.derive_requirements(self.root, plan)
        by_id = {r["requirement_id"]: r for r in doc["requirements"]}
        self.assertIn("scene:SC01:environment:master", by_id)
        rev = by_id["scene:SC01:environment:reverse"]
        self.assertEqual(rev["view_role"], "reverse")
        self.assertEqual(rev["asset_id"], "SCN-SC01-REV")
        self.assertEqual(rev["depends_on_requirement_id"], "scene:SC01:environment:master")
        # 主视角未登记前，反打需求没有可派生参考图
        self.assertEqual(rev["reference_images"], [])

        self.fulfill_all(approve=True)
        doc2 = reqs.derive_requirements(self.root, plan)
        rev2 = {r["requirement_id"]: r for r in doc2["requirements"]}["scene:SC01:environment:reverse"]
        self.assertEqual(rev2["status"], "gap")
        self.assertEqual(rev2["reference_asset_ids"], ["SCN-SC01"])
        self.assertEqual(len(rev2["reference_images"]), 1)
        master_sha = reqs.sha256_file(self.root / "assets/images/scene_sc01.png")
        res = reqs.fulfill(self.root, "scene:SC01:environment:reverse",
                           self.image("scene_rev.png"), approve=True)
        self.assertEqual(res["asset"]["asset_id"], "SCN-SC01-REV")
        self.assertEqual(res["asset"]["view_role"], "reverse")
        self.assertEqual(res["asset"]["derived_from"], {"asset_id": "SCN-SC01", "sha256": master_sha})
        self.assertEqual(reqs.derive_requirements(self.root, plan)["status"], "READY")

        refmap = json.loads((self.root / "task/reference-map.json").read_text(encoding="utf-8"))
        rev_row = next(a for a in refmap["assets"] if a.get("asset_id") == "SCN-SC01-REV")
        controls = " ".join(rev_row.get("controls") or [])
        self.assertIn("导演场景设计", controls)
        self.assertNotIn("继承场景主视角", controls)
        derived = reqs.derive_job_reference_ids(plan, refmap)
        self.assertIn("REF-SCN-SC01", derived["S01"])
        self.assertNotIn("REF-SCN-SC01-REV", derived["S01"])
        self.assertIn("REF-SCN-SC01-REV", derived["S02"])
        self.assertNotIn("REF-SCN-SC01", derived["S02"])

        slots, errors = binding.preview(self.root, plan)
        self.assertEqual(errors, [])
        s01_files = [row["file"] for row in slots["S01"]]
        s02_files = [row["file"] for row in slots["S02"]]
        self.assertIn("assets/images/scene_sc01.png", s01_files)
        self.assertNotIn("assets/images/scene_rev.png", s01_files)
        self.assertIn("assets/images/scene_rev.png", s02_files)
        self.assertNotIn("assets/images/scene_sc01.png", s02_files)

        # 主视角内容变化（重新登记/替换后哈希变了）：只提示 derived_changed 由导演判断，不自动废弃、不阻塞 covered。
        new_master = self.root / "assets/images/scene_sc01.png"
        new_master.write_bytes(b"adjusted-exposure-master" * 8)
        new_sha = reqs.sha256_file(new_master)
        for rel in ("assets/manifest.json", "task/common/asset-registry.json"):
            path = self.root / rel
            docx = json.loads(path.read_text(encoding="utf-8"))
            for a in docx["assets"]:
                if a.get("asset_id") == "SCN-SC01":
                    a["sha256"] = new_sha
            path.write_text(json.dumps(docx, ensure_ascii=False, indent=2), encoding="utf-8")
        doc3 = reqs.derive_requirements(self.root, plan)
        rev3 = {r["requirement_id"]: r for r in doc3["requirements"]}["scene:SC01:environment:reverse"]
        self.assertEqual(rev3["status"], "covered")
        self.assertTrue(rev3.get("derived_changed"))
        self.assertEqual(doc3["status"], "READY")

    def test_reclassify_view_is_explicit_and_fulfill_does_not_silently_change_role(self):
        self.plan["scenes"][0]["shots"][0]["scene_views"] = ["master"]
        (self.root / "task/drama/drama-plan.json").write_text(
            json.dumps(self.plan, ensure_ascii=False), encoding="utf-8")
        self.fulfill_all(approve=True)
        manifest_path = self.root / "assets/manifest.json"
        before = next(a for a in json.loads(manifest_path.read_text(encoding="utf-8"))["assets"]
                      if a["asset_id"] == "SCN-SC01")
        out = reqs.reclassify_view(self.root, "SCN-SC01", "reverse")
        self.assertEqual(out["status"], "RECLASSIFIED")
        after = next(a for a in json.loads(manifest_path.read_text(encoding="utf-8"))["assets"]
                     if a["asset_id"] == "SCN-SC01")
        self.assertEqual(after["view_role"], "reverse")
        self.assertEqual(after["sha256"], before["sha256"])
        self.assertEqual(after["path"], before["path"])
        refmap = json.loads((self.root / "task/reference-map.json").read_text(encoding="utf-8"))
        ref_row = next(a for a in refmap["assets"] if a.get("asset_id") == "SCN-SC01")
        self.assertEqual(ref_row["view_role"], "reverse")
        registry = json.loads((self.root / "task/common/asset-registry.json").read_text(encoding="utf-8"))
        reg_row = next(a for a in registry["assets"] if a.get("asset_id") == "SCN-SC01")
        self.assertEqual(reg_row["view_role"], "reverse")

        # 普通 fulfill 不得悄悄改回已登记资产的视角职责。
        with self.assertRaises(ValueError):
            reqs.fulfill(self.root, "scene:SC01:environment:master",
                         self.image("scene_sc01.png"), asset_id="SCN-SC01", approve=True)
        # 纠正回 master 后场景主视角需求重新 covered。
        doc = reqs.derive_requirements(self.root, self.plan)
        by_id = {r["requirement_id"]: r for r in doc["requirements"]}
        self.assertEqual(by_id["scene:SC01:environment:master"]["status"], "gap")
        reqs.reclassify_view(self.root, "SCN-SC01", "master")
        doc = reqs.derive_requirements(self.root, self.plan)
        by_id = {r["requirement_id"]: r for r in doc["requirements"]}
        self.assertEqual(by_id["scene:SC01:environment:master"]["status"], "covered")
        self.assertEqual(doc["status"], "READY")

    def test_fulfill_rejects_view_role_that_contradicts_requirement(self):
        plan = _plan()
        plan["scenes"][0]["shots"][0]["scene_views"] = ["master"]
        plan["scenes"][0]["shots"][1]["scene_views"] = ["reverse"]
        (self.root / "task/drama/drama-plan.json").write_text(
            json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        self.fulfill_all(approve=True)
        with self.assertRaises(ValueError):
            reqs.fulfill(self.root, "scene:SC01:environment:reverse",
                         self.image("wrong_role.png"), view_role="master", approve=True)
        with self.assertRaises(ValueError):
            reqs.fulfill(self.root, "scene:SC01:environment:reverse",
                         self.image("wrong_id.png"), view_role="supplement", view_id="other", approve=True)
        with self.assertRaises(ValueError):
            reqs.fulfill(self.root, "prop:PROP-SWORD:visual",
                         self.image("prop_extra.png"), view_role="master", approve=True)
        doc = reqs.derive_requirements(self.root, plan)
        by_id = {r["requirement_id"]: r for r in doc["requirements"]}
        self.assertEqual(by_id["scene:SC01:environment:reverse"]["status"], "gap")
        self.assertEqual(by_id["scene:SC01:environment:master"]["status"], "covered")
        res = reqs.fulfill(self.root, "scene:SC01:environment:reverse",
                           self.image("scene_rev_ok.png"), approve=True)
        self.assertEqual(res["asset"]["asset_id"], "SCN-SC01-REV")
        self.assertEqual(res["asset"]["view_role"], "reverse")
        self.assertEqual(reqs.derive_requirements(self.root, plan)["status"], "READY")

    def test_gate_reports_character_identity_gaps_non_blocking(self):
        import gate
        allowed = {"allowed": True}
        with patch.object(gate, "_execution_scope_issues", return_value=[]), \
             patch.object(gate, "engine_policy_guard", return_value=allowed), \
             patch.object(gate, "capability_gate", return_value=[]), \
             patch.object(gate, "_gate_contract_check",
                          return_value=("PASS", [], [], None)):
            built = gate.build_project(self.root, route="drama", preflight_only=True)
            prompted = gate.check_stage(self.root, "prompts", route="drama")
        issues, advisories = gate._drama_asset_gate(self.root, "drama")
        self.assertEqual(issues, [])
        self.assertTrue(any("非阻断" in a and "视觉资产缺口" in a for a in advisories))
        for res in (built, prompted):
            codes = [i.get("code") for i in res.get("issues", [])]
            self.assertNotIn("E_ASSET_IDENTITY_GAP", codes)

    def test_task_advance_does_not_stop_on_unrequested_asset_gaps(self):
        import gate
        self.plan["scenes"][0]["shots"][0]["scene_views"] = ["master"]
        (self.root / "task/drama/drama-plan.json").write_text(
            json.dumps(self.plan, ensure_ascii=False), encoding="utf-8")
        (self.root / "project.manifest.json").write_text(
            json.dumps({"delivery_scope": "prompts"}), encoding="utf-8")
        with patch.object(gate, "gate_detect_route", return_value=("drama", "test")), \
             patch.object(gate, "check_stage", return_value={"status": "PASS", "issues": []}), \
             patch.object(project_cli, "_design_transaction", return_value={}), \
             patch("artifact_compiler.compile_target",
                   return_value={"status": "COMPILED", "generated_from": {"changed": []}}) as compile_target:
            doc = project_cli._walk(
                self.root, write=True, requested_scope="prompts")
            self.assertNotEqual(doc["action"], "PRODUCE_ASSETS", doc)
            self.assertGreaterEqual(compile_target.call_count, 1,
                                    "unrequested asset gaps must not block compile/advance")

        self.fulfill_all(approve=True)
        with patch.object(gate, "gate_detect_route", return_value=("drama", "test")), \
             patch.object(gate, "check_stage", return_value={"status": "PASS", "issues": []}), \
             patch.object(project_cli, "_design_transaction", return_value={}), \
             patch("artifact_compiler.compile_target",
                   return_value={"status": "COMPILED", "generated_from": {"changed": []}}) as compile_target:
            doc = project_cli._walk(
                self.root, write=True, requested_scope="prompts")
            self.assertGreaterEqual(compile_target.call_count, 1)
            self.assertEqual(doc["action"], "DELIVER")
            self.assertEqual(doc["stage"], "prompts")

    def test_existing_character_asset_is_reused_not_regenerated(self):
        # Pre-existing identity from an earlier episode: only CHAR-A exists;
        # CHAR-B and the new state/scene/prop remain gaps, CHAR-A is covered.
        old = self.image("legacy_char_a.png")
        import asset_manager
        imported = asset_manager.import_file(self.root, old, kind="character_sheet", asset_id="CHAR-A")
        manifest = asset_manager.load_manifest(self.root)
        asset = next(a for a in manifest["assets"] if a["asset_id"] == "CHAR-A")
        asset.update({"owner_id": "CHAR-A", "asset_type": "character_identity",
                      "status": "active", "approval": {"status": "approved"}})
        asset_manager.save_manifest(self.root, manifest)
        ref_path = self.root / "task/reference-map.json"
        ref_path.write_text(json.dumps({
            "schema_version": "reference-map/v1",
            "references": [{"id": "REF-CHAR-A", "file": asset["path"], "role": "identity_costume",
                            "scopes": ["all"]}],
            "assets": [{"label": "<Picture 1>", "role": "identity_costume",
                        "source": asset["path"], "asset_id": "CHAR-A",
                        "character_id": "CHAR-A", "controls": ["face and costume from this image"],
                        "preserve": ["same character"], "forbid": ["studio layout"],
                        "scope": "全片", "effective_scope": ["all"],
                        "authority_dimensions": ["identity", "costume", "body_proportion"]}],
            "per_segment": {},
        }, ensure_ascii=False), encoding="utf-8")
        doc = reqs.derive_requirements(self.root, self.plan)
        by_id = {r["requirement_id"]: r for r in doc["requirements"]}
        self.assertEqual(by_id["character_identity:CHAR-A"]["status"], "covered")
        self.assertEqual(by_id["character_identity:CHAR-A"]["matched_asset_ids"], ["CHAR-A"])
        self.assertEqual(by_id["character_identity:CHAR-B"]["status"], "gap")


if __name__ == "__main__":
    unittest.main()