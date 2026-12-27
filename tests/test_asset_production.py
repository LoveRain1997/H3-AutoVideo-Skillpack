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
                {"shot_id": "SH01", "composition": {"frame_subjects": ["CHAR-A", "CHAR-B"]}},
                {"shot_id": "SH02", "composition": {"frame_subjects": ["CHAR-A", "CHAR-B"]}},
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
            "scene:SC01:environment": ("scene_sc01.png", "SCN-SC01"),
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
        self.assertEqual(doc["summary"]["gaps"], 6)
        by_id = {r["requirement_id"]: r for r in doc["requirements"]}
        self.assertEqual(set(by_id), {
            "character_identity:CHAR-A",
            "character_identity:CHAR-B",
            "character_state:CHAR-A:AST-A-HURT",
            "scene:SC01:environment",
            "prop:PROP-SWORD:visual",
            "prop_state:PROP-SWORD:AST-SWORD-BROKEN",
        })
        self.assertEqual(by_id["character_state:CHAR-A:AST-A-HURT"]["jobs"], ["S01", "S02"])
        self.assertEqual(by_id["prop_state:PROP-SWORD:AST-SWORD-BROKEN"]["jobs"], ["S02"])
        self.assertEqual(by_id["character_identity:CHAR-A"]["asset_role"], "character_sheet")
        self.assertEqual(by_id["character_state:CHAR-A:AST-A-HURT"]["reference_images"], [])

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
        doc2 = reqs.derive_requirements(self.root, plan)
        new_gaps = {r["requirement_id"] for r in doc2["gaps"]}
        self.assertEqual(new_gaps, {"character_identity:CHAR-C"})

    def test_reference_ids_derived_without_handwritten_job_field(self):
        self.fulfill_all(approve=True)
        refmap = json.loads((self.root / "task/reference-map.json").read_text(encoding="utf-8"))
        derived = reqs.derive_job_reference_ids(self.plan, refmap)
        self.assertTrue(derived["S01"])
        self.assertTrue(derived["S02"])
        refs = {r["id"]: r for r in refmap["references"]}
        # Scene, base prop, both characters and the active state appear in S01;
        # the broken prop state only appears after its state time in S02.
        self.assertNotIn("REF-AST-SWORD-BROKEN", derived["S01"])
        self.assertIn("REF-AST-SWORD-BROKEN", derived["S02"])
        self.assertIn("REF-AST-A-HURT", derived["S01"])
        self.assertIn("REF-SCN-SC01", derived["S01"])
        for jid in ("S01", "S02"):
            self.assertTrue(all(rid in refs for rid in derived[jid]))
        slots, errors = binding.preview(self.root, self.plan)
        self.assertEqual(errors, [])
        s01_files = [row["file"] for row in slots["S01"]]
        s02_files = [row["file"] for row in slots["S02"]]
        self.assertIn("assets/images/char_a.png", s01_files)
        self.assertIn("assets/images/scene_sc01.png", s01_files)
        self.assertNotIn("assets/images/sword_broken.png", s01_files)
        self.assertIn("assets/images/sword_broken.png", s02_files)

    def test_asset_production_probe_and_stop_reason(self):
        probe = project_cli._asset_production_probe(self.root, plan_doc=self.plan)
        self.assertEqual(probe["status"], "NEEDS_PRODUCTION")
        self.assertEqual(probe["summary"]["gaps"], 6)
        first = probe["requirements"][0]
        self.assertIn("assets produce", first["produce_command"])
        self.assertIn("--authorized", first["produce_command"])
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

    def test_produce_requires_authorization_or_dry_run(self):
        probe = project_cli._asset_production_probe(self.root, plan_doc=self.plan)
        req_id = probe["requirements"][0]["requirement_id"]
        prompt = self.root / probe["requirements"][0]["prompt_file"]
        prompt.parent.mkdir(parents=True, exist_ok=True)
        prompt.write_text("角色设定板，中性灰棚，左大特写与三视图", encoding="utf-8")
        from types import SimpleNamespace
        ns = SimpleNamespace(
            sub="produce", dir=str(self.root), requirement=req_id,
            prompt_file=str(prompt), image=None, out_dir="", asset_role="",
            count=1, seed=None, base=None, timeout=None, canvas_empty=False,
            aspect_ratio=None, workflow_out=None, authorized=False,
            dry_run=True, plan=None, json=False,
        )
        with patch("builtins.print"):
            self.assertEqual(project_cli.cmd_assets(ns), 0)
        ns.dry_run = False
        with self.assertRaises(ValueError):
            project_cli.cmd_assets(ns)

    def test_task_advance_stops_before_compile_on_asset_gaps(self):
        import gate
        (self.root / "project.manifest.json").write_text(
            json.dumps({"delivery_scope": "prompts"}), encoding="utf-8")
        with patch.object(gate, "gate_detect_route", return_value=("drama", "test")), \
             patch.object(gate, "check_stage", return_value={"status": "PASS", "issues": []}), \
             patch.object(project_cli, "_design_transaction", return_value={}), \
             patch("artifact_compiler.compile_target") as compile_target:
            doc = project_cli._walk(
                self.root, write=True, requested_scope="prompts")
            self.assertEqual(doc["action"], "PRODUCE_ASSETS")
            self.assertEqual(doc["stage"], "design")
            self.assertEqual(doc["asset_production"]["summary"]["gaps"], 6)
            compile_target.assert_not_called()

        self.fulfill_all(approve=True)
        with patch.object(gate, "gate_detect_route", return_value=("drama", "test")), \
             patch.object(gate, "check_stage", return_value={"status": "PASS", "issues": []}), \
             patch.object(project_cli, "_design_transaction", return_value={}), \
             patch("artifact_compiler.compile_target",
                   return_value={"status": "COMPILED", "generated_from": {"changed": []}}) as compile_target:
            doc = project_cli._walk(
                self.root, write=True, requested_scope="prompts")
            self.assertEqual(compile_target.call_count, 1)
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