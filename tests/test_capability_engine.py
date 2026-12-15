"""DICI 能力目录与解析器：目录完整性、四维状态、硬要求/降级/缺口。"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools import capability_engine as ce  # noqa: E402


def request_doc(*requests: dict) -> dict:
    return {"schema": "capability-request/v1", "requests": list(requests)}


def req(capability_id: str, necessity: str = "hard", **extra) -> dict:
    item = {"request_id": "r1", "capability_id": capability_id, "necessity": necessity}
    item.update(extra)
    return item


class CapabilityCatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalog = ce.load_catalog()

    def test_catalog_is_consistent(self):
        index = ce.index_catalog(self.catalog)
        self.assertGreaterEqual(len(index["capabilities"]), 30)
        self.assertGreaterEqual(len(index["skills"]), 19)
        self.assertEqual(ce.validate_catalog(self.catalog), [])

    def test_catalog_schema(self):
        import jsonschema
        schema = json.loads(ce.CATALOG_SCHEMA.read_text(encoding="utf-8"))
        jsonschema.validate(self.catalog, schema)

    def test_every_capability_has_implementation(self):
        index = ce.index_catalog(self.catalog)
        for cid in index["capabilities"]:
            self.assertTrue(index["implementations"].get(cid), cid)

    def test_status_has_four_dimensions(self):
        for impl in self.catalog["implementations"]:
            status = impl["status"]
            self.assertEqual(set(status), set(ce.STATUS_VALUES))
            for dim, allowed in ce.STATUS_VALUES.items():
                self.assertIn(status[dim], allowed, impl["id"])

    def test_audit_finds_all_skills_and_reports_tools(self):
        report = ce.audit(self.catalog)
        self.assertEqual(report["unregistered_skills"], [])
        self.assertEqual(report["missing_skill_paths"], [])
        self.assertGreaterEqual(report["counts"]["tools_on_disk"], report["counts"]["tools_registered"])
        self.assertIn("visual.opening_hero_keyframe", report["multi_implementation_capabilities"])


class CapabilityResolveTests(unittest.TestCase):
    def setUp(self):
        self.catalog = ce.load_catalog()

    def test_opening_hero_and_first_frame_are_satisfied(self):
        doc = json.loads((REPO / "core" / "abstraction" / "examples"
                          / "opening-hero-capability-request.json").read_text(encoding="utf-8"))
        out = ce.resolve(doc, self.catalog, engine="tela", continuity={
            "capabilities": {"image_keyframe": {"available": True, "allowed": True}}})
        self.assertEqual(out["summary"]["satisfied"], 2)
        self.assertFalse(out["summary"]["hard_blocked"])
        self.assertEqual(out["requests"][0]["selected"]["provider"], "asset-art-director")
        self.assertEqual(out["requests"][1]["selected"]["implementation_id"],
                         "impl.first_frame.build")

    def test_unknown_capability_is_unknown_not_unavailable(self):
        out = ce.resolve(request_doc(req("visual.does_not_exist")), self.catalog)
        self.assertEqual(out["requests"][0]["outcome"], "unknown")
        self.assertEqual(out["requests"][0]["missing"], ["capability_not_in_catalog"])

    def test_hard_request_is_blocked_when_only_derivation_exists(self):
        catalog = copy.deepcopy(self.catalog)
        for impl in catalog["implementations"]:
            if impl["capability_id"] == "visual.image_generation":
                impl["status"]["executable"] = "needs_derivation"
        out = ce.resolve(request_doc(req("visual.image_generation")), catalog)
        self.assertEqual(out["requests"][0]["outcome"], "blocked")
        self.assertIn("needs_derivation", out["requests"][0]["missing"])
        self.assertTrue(out["summary"]["hard_blocked"])

    def test_preferred_does_not_silently_satisfy_missing(self):
        catalog = copy.deepcopy(self.catalog)
        for impl in catalog["implementations"]:
            if impl["capability_id"] == "post.subtitle":
                impl["status"]["executable"] = "unavailable"
        out = ce.resolve(request_doc(req("post.subtitle", "preferred")), catalog)
        self.assertEqual(out["requests"][0]["outcome"], "blocked")
        self.assertIsNone(out["requests"][0]["selected"])

    def test_soft_reference_fallback_is_explicit_degradation(self):
        catalog = copy.deepcopy(self.catalog)
        for impl in catalog["implementations"]:
            if impl["capability_id"] == "video.condition.first_frame":
                impl["status"]["executable"] = "unavailable"
        doc = request_doc(req("video.condition.first_frame", "hard",
                              fallback={"allow_soft_reference": True}))
        out = ce.resolve(doc, catalog, engine="tela", continuity={
            "capabilities": {"image_keyframe": {"available": True, "allowed": True}}})
        item = out["requests"][0]
        self.assertEqual(item["outcome"], "degraded")
        self.assertTrue(out["summary"]["hard_blocked"])
        self.assertEqual(item["selected"]["implementation_id"], "impl.soft_reference.build")
        self.assertTrue(any("不得对用户声称" in n for n in item["notes"]))

    def test_hard_first_frame_does_not_fallback_by_default(self):
        catalog = copy.deepcopy(self.catalog)
        for impl in catalog["implementations"]:
            if impl["capability_id"] == "video.condition.first_frame":
                impl["status"]["executable"] = "unavailable"
        out = ce.resolve(request_doc(req("video.condition.first_frame")), catalog,
                         engine="tela", continuity={
                             "capabilities": {"image_keyframe": {"available": True,
                                                                  "allowed": True}}})
        self.assertEqual(out["requests"][0]["outcome"], "blocked")
        self.assertTrue(out["summary"]["hard_blocked"])

    def test_approval_required_is_confirmation_not_silent_execution(self):
        out = ce.resolve(request_doc(req("visual.image_generation")), self.catalog)
        item = out["requests"][0]
        self.assertEqual(item["outcome"], "needs_confirmation")
        self.assertTrue(item["selected"]["approval_required"])

    def test_resolution_schema(self):
        import jsonschema
        doc = json.loads((REPO / "core" / "abstraction" / "examples"
                          / "opening-hero-capability-request.json").read_text(encoding="utf-8"))
        out = ce.resolve(doc, self.catalog, engine="tela", continuity={
            "capabilities": {"image_keyframe": {"available": True, "allowed": True}}})
        schema = json.loads(ce.RESOLUTION_SCHEMA.read_text(encoding="utf-8"))
        jsonschema.validate(out, schema)

    def test_request_schema_accepts_quality_words(self):
        import jsonschema
        doc = request_doc(req("visual.opening_hero_keyframe",
                              requirements={"output_quality": "high"}))
        schema = json.loads(ce.REQUEST_SCHEMA.read_text(encoding="utf-8"))
        jsonschema.validate(doc, schema)

    def test_all_h3_modes_are_registered_and_resolvable(self):
        continuity = {"capabilities": {"image_keyframe": {
            "available": True, "allowed": True}}}
        for mode in ("ref2va", "fl2va", "i2va", "l2va"):
            with self.subTest(mode=mode):
                out = ce.resolve(request_doc(req(f"video.h3.{mode}")), self.catalog,
                                 engine="tela", continuity=continuity)
                item = out["requests"][0]
                self.assertEqual(item["outcome"], "satisfied", item)
                self.assertEqual(item["selected"]["kind"], "engine", item)
                self.assertEqual(item["missing"], [], item)

    def test_t2va_is_registered_but_not_falsely_ready(self):
        out = ce.resolve(request_doc(req("video.h3.t2va")), self.catalog)
        item = out["requests"][0]
        self.assertEqual(item["outcome"], "blocked", item)
        self.assertIn("needs_derivation", item["missing"])
        self.assertIsNone(item["selected"])

    def test_h3_ref2va_is_not_reported_as_unknown(self):
        out = ce.resolve(request_doc(req("video.h3.ref2va")), self.catalog)
        self.assertEqual(out["requests"][0]["outcome"], "satisfied")
        self.assertFalse(out["summary"]["hard_blocked"])
        self.assertEqual(out["requests"][0]["selected"]["provider"], "runner/run_all.py")

    def test_unknown_asset_id_blocks_when_project_index_is_available(self):
        with tempfile.TemporaryDirectory(prefix="h3asset_") as td:
            root = Path(td)
            (root / "assets").mkdir()
            (root / "assets" / "manifest.json").write_text(
                json.dumps({"schema_version": "asset-manifest/v1", "assets": []}),
                encoding="utf-8",
            )
            doc = request_doc(req(
                "visual.opening_hero_keyframe",
                inputs={"opening_keyframe": {"asset_id": "DOES_NOT_EXIST_999"}},
            ))
            out = ce.resolve(doc, self.catalog, root=root)
            item = out["requests"][0]
            self.assertEqual(item["outcome"], "blocked", item)
            self.assertTrue(any(x.startswith("asset_ref_not_found:")
                                for x in item["missing"]), item)
            self.assertTrue(out["summary"]["hard_blocked"])

    def test_registered_asset_with_existing_file_is_satisfied(self):
        with tempfile.TemporaryDirectory(prefix="h3asset_") as td:
            root = Path(td)
            (root / "assets").mkdir()
            (root / "assets" / "opening.png").write_bytes(b"not-a-real-png")
            (root / "assets" / "manifest.json").write_text(
                json.dumps({"schema_version": "asset-manifest/v1", "assets": [
                    {"asset_id": "opening_keyframe_01", "path": "assets/opening.png"}
                ]}),
                encoding="utf-8",
            )
            doc = request_doc(req(
                "visual.opening_hero_keyframe",
                inputs={"opening_keyframe": {"asset_id": "opening_keyframe_01"}},
            ))
            out = ce.resolve(doc, self.catalog, root=root)
            item = out["requests"][0]
            self.assertEqual(item["outcome"], "satisfied", item)
            self.assertEqual(item["missing"], [], item)

    def test_registered_asset_with_missing_file_blocks(self):
        with tempfile.TemporaryDirectory(prefix="h3asset_") as td:
            root = Path(td)
            (root / "assets").mkdir()
            (root / "assets" / "manifest.json").write_text(
                json.dumps({"schema_version": "asset-manifest/v1", "assets": [
                    {"asset_id": "opening_keyframe_01", "path": "assets/missing.png"}
                ]}),
                encoding="utf-8",
            )
            doc = request_doc(req(
                "visual.opening_hero_keyframe",
                inputs={"opening_keyframe": {"asset_id": "opening_keyframe_01"}},
            ))
            out = ce.resolve(doc, self.catalog, root=root)
            item = out["requests"][0]
            self.assertEqual(item["outcome"], "blocked", item)
            self.assertTrue(any(x.startswith("asset_ref_file_missing:")
                                for x in item["missing"]), item)

    def test_asset_ref_without_project_context_is_warned_not_silent(self):
        doc = request_doc(req(
            "visual.opening_hero_keyframe",
            inputs={"opening_keyframe": {"asset_id": "DOES_NOT_EXIST_999"}},
        ))
        out = ce.resolve(doc, self.catalog)
        item = out["requests"][0]
        self.assertEqual(item["outcome"], "satisfied", item)
        self.assertTrue(any("asset_ref_unverified" in w for w in out["warnings"]),
                        out["warnings"])

    def test_engine_projection_blocks_when_image_keyframe_is_unavailable(self):
        continuity = {"schema_version": "continuity-capability/v1", "engine": "comfyui",
                      "capabilities": {"image_keyframe": {
                          "available": False, "allowed": True, "provider": "absent",
                          "reason": "工作流没有首尾帧输入"}}}
        out = ce.resolve(request_doc(req("video.condition.first_frame")),
                         self.catalog, engine="comfyui", continuity=continuity)
        item = out["requests"][0]
        self.assertEqual(item["outcome"], "blocked", item)
        self.assertIn("engine_capability_unavailable:image_keyframe", item["missing"])
        self.assertEqual(out["engine"], "comfyui")

    def test_engine_projection_accepts_available_and_allowed_keyframe(self):
        continuity = {"schema_version": "continuity-capability/v1", "engine": "tela",
                      "capabilities": {"image_keyframe": {
                          "available": True, "allowed": True, "provider": "template_slot"}}}
        out = ce.resolve(request_doc(req("video.condition.first_frame")),
                         self.catalog, engine="tela", continuity=continuity)
        self.assertEqual(out["requests"][0]["outcome"], "satisfied", out)
        self.assertEqual(out["engine"], "tela")

    def test_engine_without_continuity_facts_is_unknown_not_optimistic(self):
        out = ce.resolve(request_doc(req("video.condition.first_frame")),
                         self.catalog, engine="comfyui")
        item = out["requests"][0]
        self.assertEqual(item["outcome"], "unknown", out)
        self.assertIn("engine_capability_unverified:image_keyframe", item["missing"])
        self.assertTrue(any("engine_capability_unverified:image_keyframe" in w
                            for w in out["warnings"]), out["warnings"])

    def test_engine_dependent_capability_without_engine_is_unknown(self):
        out = ce.resolve(request_doc(req("video.condition.first_frame")), self.catalog)
        item = out["requests"][0]
        self.assertEqual(item["outcome"], "unknown", out)
        self.assertIn("engine_unverified:image_keyframe", item["missing"])


if __name__ == "__main__":
    unittest.main()
