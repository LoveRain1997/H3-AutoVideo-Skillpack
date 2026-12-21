"""Offline regression coverage for deterministic engineering control:
asset resolution, slot binding, YAML compatibility, runtime sync/backups,
task segment state, and tri-state audit migration.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import asset_resolver  # noqa: E402
import review_coverage  # noqa: E402
import runtime_sync  # noqa: E402
import validate_extra_model_paths as vmp  # noqa: E402


class DecisionDiagnosticsTests(unittest.TestCase):
    def test_review_host_missing_or_invalid_key_cannot_enroll(self):
        import review_receipt as rr
        from unittest.mock import patch
        with patch.object(rr, "_host_review_key", side_effect=FileNotFoundError):
            self.assertIn(rr.host_readiness()["state"], ("NO_KEY", "NO_VERIFIER"))
        with patch.object(rr, "_host_review_key", return_value="not-hex"):
            self.assertIn(rr.host_readiness()["state"], ("INVALID_KEY", "NO_VERIFIER"))

    def test_refresh_registered_changes_once(self):
        import reading_receipt as rr
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            receipt = root / rr.RECEIPT_REL
            receipt.parent.mkdir(parents=True)
            rel = "skills/drama-director/SKILL.md"
            data, lines = rr._normalized(rr.REPO / rel)
            identity = rr._identity("drama", "drama")
            stale = {"files": [{"path": rel, "sha256": "old"}]}
            current = {"files": [{"path": rel, "sha256": rr._sha(data), "total_lines": lines}]}
            receipt.write_text(json.dumps(dict(identity, stages={"intake": stale, "design": stale})))
            with patch.object(rr, "stage_record", return_value=current):
                doc = rr.open_changed(root, "drama", "drama", "design")
                self.assertEqual(len(doc["readings"]), 1)
                self.assertEqual(set(doc["changed_stages"]), {"intake","design"})
                with patch.object(rr, "_atomic_write") as write:
                    self.assertFalse(rr.open_changed(root, "drama", "drama", "design")["readings"])
                    write.assert_not_called()

    def test_template_never_decides(self):
        import capability_decision as cd
        inv = {"jobs": {"A": {"strategy_review": {"required_comparisons": {"model": ["m1", "m2"]}}}}}
        axes = cd.decision_template(inv)["jobs"]["A"]
        self.assertEqual(set(axes), set(cd.AXES))
        self.assertTrue(all(not x["reason"] and x["choice"] is None for x in axes.values()))
        self.assertEqual(axes["model"]["comparisons"], {"m1": "", "m2": ""})

    def test_infeasible_identifies_dependency_gap(self):
        from capability_combinations import resolve_rows
        rows = [dict(request_id=k, necessity="hard", selected={"implementation_id": k},
                     capability_id=k, outcome="satisfied", notes=[]) for k in ("route", "audio")]
        impl = {k: dict(capability_id=k, status=dict(executable="ready", policy="allowed",
                                                      technical="native")) for k in ("route", "audio")}
        impl["route"]["requires_capabilities"] = ["audio"]
        result, state, _ = resolve_rows(rows, rows, {"route": {"A", "B"}, "audio": {"A"}}, impl, None)
        self.assertEqual(state, "infeasible")
        self.assertIn("requires audio for ['B']", result[0]["notes"][0])

    def test_sync_submits_filled_decisions_only_when_valid(self):
        """Exercise the real capability_decision.review_errors validator on a minimal fixture."""
        import capability_decision as cd
        import capability_engine as ce
        from unittest.mock import patch
        inv = {"engine": "tela", "jobs": {"JOB-01": {
            "model": {"model_route": "registered_profile", "template_mode": "ref2va"},
            "expected": {},
            "strategy_review": {"required_comparisons": {}},
            "lora_review": {"state": "observed"},
            "continuity_review": {},
        }}}
        doc = {"schema": "capability-request/v1", "requests": [
            {"request_id": "R1", "capability_id": "model.route_selection",
             "necessity": "hard", "scope": {"job_id": "JOB-01"}},
            {"request_id": "R2", "capability_id": "execution.video_generation",
             "necessity": "hard", "scope": {"job_id": "JOB-01"}},
            {"request_id": "R3", "capability_id": "video.h3.ref2va",
             "necessity": "hard", "scope": {"job_id": "JOB-01"}},
        ]}
        resolution = {"requests": [{"request_id": rid, "outcome": "satisfied"} for rid in ("R1", "R2", "R3")],
                      "summary": {"hard_blocked": False, "satisfied": 3}, "diagnosis": []}
        decisions = {"schema": "capability-decisions/v1", "discovery_sha256": cd.digest(inv),
                     "jobs": {"JOB-01": {axis: {"choice": "retain", "reason": "fixture review"}
                                         for axis in cd.AXES}}}
        self.assertEqual(cd.review_errors(inv, decisions, doc, resolution), [])
        stale = json.loads(json.dumps(decisions))
        stale["discovery_sha256"] = "0" * 64
        wrong_schema = json.loads(json.dumps(decisions))
        wrong_schema["schema"] = "capability-decisions/v0"
        bad_axis = json.loads(json.dumps(decisions))
        bad_axis["jobs"]["JOB-01"]["lora"]["choice"] = "maybe"

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / cd.REQUEST).parent.mkdir(parents=True, exist_ok=True)
            (root / cd.REQUEST).write_text(json.dumps(doc), encoding="utf8")

            def run(payload):
                filled = root / "filled.json"
                filled.write_text(json.dumps(payload), encoding="utf8")
                with patch.object(ce, "load_catalog", return_value={}), \
                        patch("jsonschema.validate"), \
                        patch.object(cd, "discover", return_value=inv), \
                        patch.object(cd, "resolve_project", return_value=resolution), \
                        patch.object(cd, "verify", return_value=[]):
                    return ce.sync(root, decisions_from=filled)

            ok = run(decisions)
            self.assertEqual(ok["status"], "PASS", ok)
            self.assertIn(cd.DECISIONS, ok["updated"])
            accepted = (root / cd.DECISIONS).read_bytes()
            self.assertEqual(json.loads(accepted), decisions)

            for payload, code in ((stale, "E_CAPABILITY_DECISION_STALE"),
                                  (wrong_schema, "E_CAPABILITY_DECISION_STALE"),
                                  (bad_axis, "JOB-01/lora: E_CAPABILITY_DISPOSITION_MISSING")):
                with self.subTest(code=code):
                    blocked = run(payload)
                    self.assertEqual(blocked["status"], "BLOCKED")
                    self.assertIn(code, " | ".join(blocked["issues"]))
                    self.assertEqual((root / cd.DECISIONS).read_bytes(), accepted)


class AssetResolverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "assets" / "images").mkdir(parents=True)
        (self.root / "assets" / "images" / "A01_Library.png").write_bytes(b"x")
        (self.root / "assets" / "remedy").mkdir(parents=True)
        (self.root / "assets" / "remedy" / "SEG05_char.JPG").write_bytes(b"y")

    def tearDown(self):
        self.tmp.cleanup()

    def test_canonicalize_path_reports_and_repairs_case_spelling(self):
        res = asset_resolver.canonicalize_path(self.root, "assets/images/a01_library.png")
        self.assertTrue(res["ok"])
        if os.name == "nt":
            self.assertTrue(res["case_mismatch"])
            self.assertEqual(res["canonical"], "assets/images/A01_Library.png")
            self.assertEqual(res["code"], "E_ASSET_PATH_CASE_MISMATCH")
        else:
            # POSIX is case-sensitive: case typo must not silently resolve.
            self.assertFalse(res["exists"])
            self.assertEqual(res["code"], "E_ASSET_PATH_MISSING")

    def test_slot_match_uses_platform_case_rules(self):
        mapping = {"image_input_slots": [
            {"node": "137", "field": "image", "match": "a01_library.png"},
            {"node": "138", "field": "image", "match": "seg05_char.jpg"},
        ]}
        refs = ["A01_Library.png", "SEG05_char.JPG"]
        out = asset_resolver.resolve_image_slots(mapping, refs)
        if os.name == "nt":
            self.assertEqual(out["errors"], [])
            self.assertEqual([b["ref"] for b in out["bindings"]], refs)
        else:
            self.assertEqual(len(out["errors"]), 2)
            self.assertTrue(all(e["code"] == "E_ASSET_SLOT_UNRESOLVED" for e in out["errors"]))

    def test_asset_id_slot_binding_and_registry(self):
        manifest = {"assets": [
            {"asset_id": "seg05_char", "path": "assets/remedy/SEG05_char.JPG"},
            {"asset_id": "a01", "path": "assets/images/A01_Library.png"},
        ]}
        (self.root / "assets" / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        reg = asset_resolver.load_registry(self.root)
        self.assertEqual(asset_resolver.summarize(reg)["issues"], [])
        mapping = {"image_input_slots": [
            {"node": "137", "field": "image", "asset_id": "seg05_char"},
            {"node": "138", "field": "image", "asset_id": "a01"},
        ]}
        out = asset_resolver.resolve_image_slots(mapping, ["SEG05_char.JPG", "A01_Library.png"], root=self.root)
        self.assertEqual(out["errors"], [])
        self.assertEqual([b["by"] for b in out["bindings"]], ["asset_id", "asset_id"])
        self.assertEqual(out["bindings"][0]["ref"], "SEG05_char.JPG")

    def test_slot_unresolved_and_ambiguous_are_precise(self):
        mapping = {"image_input_slots": [
            {"node": "137", "field": "image", "match": "a0"},
            {"node": "138", "field": "image", "match": "missing.png"},
        ]}
        out = asset_resolver.resolve_image_slots(mapping, ["A01_one.png", "A02_two.png", "A0_three.png"])
        codes = [e["code"] for e in out["errors"]]
        self.assertIn("E_ASSET_ID_AMBIGUOUS", codes)
        self.assertIn("E_ASSET_SLOT_UNRESOLVED", codes)

    def test_registry_detects_conflicting_paths_for_same_id(self):
        (self.root / "assets" / "manifest.json").write_text(json.dumps({"assets": [
            {"asset_id": "x", "path": "assets/images/A01_Library.png"}]}), encoding="utf-8")
        (self.root / "task").mkdir(parents=True)
        (self.root / "task" / "reference-map.json").write_text(json.dumps({"references": [
            {"id": "x", "file": "assets/remedy/SEG05_char.JPG"}]}), encoding="utf-8")
        reg = asset_resolver.load_registry(self.root)
        self.assertTrue(any(i["code"] == "E_ASSET_SOURCE_CONFLICT" for i in reg.issues))

    def test_canonicalize_project_paths_repairs_manifest_and_reference_map(self):
        (self.root / "assets" / "manifest.json").write_text(json.dumps({"assets": [
            {"asset_id": "a01", "path": "assets/images/a01_library.png"}]}), encoding="utf-8")
        (self.root / "task").mkdir(parents=True)
        (self.root / "task" / "reference-map.json").write_text(json.dumps({
            "references": [{"id": "a01", "file": "assets/images/a01_library.png"}],
            "assets": [{"label": "<Picture 1>", "asset_id": "a01", "source": "assets/images/a01_library.png"}]
        }), encoding="utf-8")
        report = asset_resolver.canonicalize_project_paths(self.root, apply=True)
        if os.name == "nt":
            self.assertTrue(report["repairs"])
            man = json.loads((self.root / "assets" / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(man["assets"][0]["path"], "assets/images/A01_Library.png")
            rm = json.loads((self.root / "task" / "reference-map.json").read_text(encoding="utf-8"))
            self.assertEqual(rm["references"][0]["file"], "assets/images/A01_Library.png")
            self.assertEqual(rm["assets"][0]["source"], "assets/images/A01_Library.png")
        else:
            self.assertEqual(report["repairs"], [])


class RunnerSlotResolutionTests(unittest.TestCase):
    def test_render_slot_matching_uses_shared_resolver(self):
        from runner import run_all as runner
        g = {
            "1": {"class_type": "LoadImage", "inputs": {"image": "a.png"}},
            "2": {"class_type": "LoadImage", "inputs": {"image": "b.png"}},
            "10": {"class_type": "SaveImage", "inputs": {"images": ["1", 0]}},
        }
        mapping = {"image_input": {"node": "1", "field": "image"},
                   "image_input_slots": [{"node": "1", "field": "image", "match": "A.PNG"}]}
        if os.name == "nt":
            out = runner.render(g, mapping, refs=["a.png", "b.png"], prompt="p")
            self.assertEqual(out["1"]["inputs"]["image"], "a.png")
        else:
            with self.assertRaises(RuntimeError):
                runner.render(g, mapping, refs=["a.png", "b.png"], prompt="p")


class ModelPathsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.models = self.root / "models"
        for d in ("checkpoints", "diffusion_models", "loras", "vae", "text_encoders"):
            (self.models / d).mkdir(parents=True)
        (self.models / "checkpoints" / "base.safetensors").write_bytes(b"ckpt")
        (self.models / "diffusion_models" / "h3.safetensors").write_bytes(b"unet")

    def tearDown(self):
        self.tmp.cleanup()

    def write_yaml(self, text: str) -> Path:
        p = self.root / "extra_model_paths.yaml"
        p.write_text(text, encoding="utf-8")
        return p

    def test_arbitrary_section_names_without_local_are_valid(self):
        y = self.write_yaml(
            f"workbench:\n  base_path: '{self.models.as_posix()}'\n  checkpoints: checkpoints\n"
            f"h3_models:\n  base_path: '{self.models.as_posix()}'\n  unet: diffusion_models\n"
        )
        issues = vmp.validate(y, require_dirs=True)
        self.assertEqual([i for i in issues if i.severity == "error"], [])
        self.assertTrue(any(i.code == "NONSTANDARD_SECTION_NAME" and i.severity == "warning" for i in issues))
        # Only declared categories are checked: unused categories are not mandatory.
        self.assertFalse(any(i.code == "MISSING_MAPPING" for i in issues))

    def test_missing_declared_directory_is_error(self):
        y = self.write_yaml(
            f"h3_models:\n  base_path: '{self.models.as_posix()}'\n  checkpoints: missing_dir\n"
        )
        issues = vmp.validate(y, require_dirs=True)
        self.assertTrue(any(i.code == "MAPPING_DIR_MISSING" and i.severity == "error" for i in issues))

    def test_workflow_model_not_found_vs_found(self):
        y = self.write_yaml(
            f"workbench:\n  base_path: '{self.models.as_posix()}'\n  checkpoints: checkpoints\n  unet: diffusion_models\n"
        )
        ok_graph = {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "base.safetensors"}},
                    "2": {"class_type": "UNETLoader", "inputs": {"unet_name": "h3.safetensors"}}}
        issues = vmp.check_workflow_models(y, ok_graph)
        self.assertEqual([i for i in issues if i.severity == "error"], [])
        bad_graph = {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "absent.safetensors"}}}
        issues2 = vmp.check_workflow_models(y, bad_graph)
        self.assertTrue(any(i.code == "MODEL_NOT_FOUND" and i.severity == "error" for i in issues2))

    def test_unconfigured_category_is_unverified_not_found(self):
        y = self.write_yaml(f"h3_models:\n  base_path: '{self.models.as_posix()}'\n  unet: diffusion_models\n")
        graph = {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "base.safetensors"}}}
        issues = vmp.check_workflow_models(y, graph)
        self.assertTrue(any(i.code == "MODEL_PATH_UNVERIFIED" and i.severity == "warning" for i in issues))
        self.assertFalse(any(i.code == "MODEL_NOT_FOUND" for i in issues))


class RuntimeSyncTests(unittest.TestCase):
    def test_one_shot_sync_backup_receipt_and_ascii_bat(self):
        from tools import verify_task_scaffold as vts  # noqa: F401  (ensures helper import works)
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "DemoProj"
            (project / "task").mkdir(parents=True)
            (project / "run_all.py").write_text("# old runner\n", encoding="utf-8")
            (project / "task" / "build.py").write_text("# old build\n", encoding="utf-8")
            (project / "start_gen.ps1").write_text("# old launcher\n", encoding="utf-8")
            plan = runtime_sync.plan_runtime(project, ROOT)
            stale = {r["path"] for r in plan["files"] if r["status"] != "current"}
            self.assertTrue({"run_all.py", "task/build.py", "start_gen.ps1"} <= stale)
            receipt = runtime_sync.sync_runtime(project, repo=ROOT, apply=True)
            self.assertEqual(receipt["status"], "synced")
            self.assertTrue(receipt["verification"]["ok"])
            self.assertEqual((project / "run_all.py").read_bytes(),
                             (ROOT / "runner" / "run_all.py").read_bytes())
            self.assertEqual((project / "task" / "build.py").read_bytes(),
                             (ROOT / "templates" / "build.py").read_bytes())
            self.assertTrue(receipt["receipt"].startswith(".h3-autovideo/sync-receipts/"))
            for row in receipt["files"]:
                if row.get("backup"):
                    self.assertIn(".h3-autovideo/backups/DemoProj/", row["backup"])
                    self.assertTrue((project / row["backup"]).is_file())
            # Template BAT is pure ASCII + CRLF and passes compatibility checks.
            bat = project / "一键启动.bat"
            self.assertTrue(bat.is_file())
            bat.read_bytes().decode("ascii")
            self.assertIn(b"\r\n", bat.read_bytes())
            self.assertEqual(runtime_sync.sync_errors(project, ROOT), [])
            # Re-run is idempotent and reports up_to_date.
            again = runtime_sync.sync_runtime(project, repo=ROOT, apply=True)
            self.assertEqual(again["status"], "up_to_date")


class TaskSegmentStateTests(unittest.TestCase):
    def test_initial_segments_filters_requested_ids(self):
        import task_control
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "project.json").write_text(json.dumps({"scenes": [
                {"id": "SEG01"}, {"id": "SEG02"}, {"id": "SEG05"}]}), encoding="utf-8")
            seg = task_control._initial_segments(project, "SEG05,1")
            self.assertEqual(seg["SEG01"]["status"], "PENDING")
            self.assertEqual(seg["SEG02"]["status"], "SKIPPED")
            self.assertEqual(seg["SEG05"]["status"], "PENDING")


class AuditMigrationDecisionTests(unittest.TestCase):
    def test_tri_state_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "task").mkdir()
            audit = root / "task" / "prompt-audit.md"
            basis = {"route": "dance", "basis_sha256": "b1", "prompt_sha256": "p1",
                     "basis_components": {"design_sha256": "d1", "review_rules_sha256": "r1",
                                          "request_format_sha256": "f1"}}
            self.assertEqual(review_coverage.migration_decision(root, basis)["status"], "REVIEW_REQUIRED")
            audit.write_text(
                "# 提示词审核\n"
                "审计依据 SHA256：b1\n审计对象 SHA256：p1\n"
                "设计依据 SHA256：d1\n审核规则 SHA256：r1\n请求包格式 SHA256：f1\n"
                "## G1\n", encoding="utf-8")
            self.assertEqual(review_coverage.migration_decision(root, basis)["status"], "UNCHANGED")
            basis_fmt = json.loads(json.dumps(basis))
            basis_fmt["basis_components"]["request_format_sha256"] = "f2"
            self.assertEqual(review_coverage.migration_decision(root, basis_fmt)["status"], "MECHANICAL_REBIND")
            basis_design = json.loads(json.dumps(basis))
            basis_design["basis_components"]["design_sha256"] = "d2"
            self.assertEqual(review_coverage.migration_decision(root, basis_design)["status"], "REVIEW_REQUIRED")
            basis_rules = json.loads(json.dumps(basis))
            basis_rules["basis_components"]["review_rules_sha256"] = "r2"
            self.assertEqual(review_coverage.migration_decision(root, basis_rules)["status"], "REVIEW_REQUIRED")


if __name__ == "__main__":
    unittest.main()