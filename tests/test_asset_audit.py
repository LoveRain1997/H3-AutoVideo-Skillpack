"""资产链审计：角色/场景/道具图 → reference-map → project.assets → 段引用。"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools import asset_audit  # noqa: E402


class AssetAuditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="h3asset_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.img = self.root / "assets" / "char.png"
        self.img.parent.mkdir(parents=True)
        self.img.write_bytes(b"fake-png")
        self.sha = hashlib.sha256(b"fake-png").hexdigest()

    def write(self, name: str, doc: dict) -> None:
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    def project(self, *, first_frame: str = "assets/char.png",
                ref_assets: list | None = None) -> None:
        self.write("project.json", {
            "assets": [{"id": "CHAR-001", "kind": "character", "prompt": "a woman",
                        "file": "assets/char.png", "sha256": self.sha}],
            "scenes": [{"id": "S01", "ref_assets": ref_assets or ["CHAR-001"],
                        "first_frame": first_frame}],
        })

    def reference_map(self, *, scope: str = "job:S01") -> None:
        self.write("task/reference-map.json", {
            "assets": [{"label": "<Picture 1>", "source": "assets/char.png",
                        "role": "opening_hero_keyframe", "character_id": "CHAR-001",
                        "instance_id": "CHAR-001-INST-01",
                        "subject_binding": "<Subject 1>",
                        "temporal_role": "opening_keyframe",
                        "keyframe_control": "native_keyframe",
                        "keyframe_order": 1, "time_position": 0,
                        "effective_scope": [scope]}],
        })

    def test_complete_chain_is_ok(self):
        self.project()
        self.reference_map()
        out = asset_audit.audit(self.root)
        self.assertEqual(out["errors"], [])

    def test_sha_mismatch_is_error(self):
        self.project()
        self.reference_map()
        doc = json.loads((self.root / "project.json").read_text(encoding="utf-8"))
        doc["assets"][0]["sha256"] = "0" * 64
        self.write("project.json", doc)
        out = asset_audit.audit(self.root)
        self.assertEqual(out["errors"][0]["code"], "E_ASSET_SHA_MISMATCH")

    def test_opening_scope_all_is_error(self):
        self.project()
        self.reference_map(scope="all")
        out = asset_audit.audit(self.root)
        self.assertTrue(any(e["code"] == "E_OPENING_SCOPE_ALL" for e in out["errors"]))

    def test_unknown_scene_asset_is_error(self):
        self.project(ref_assets=["CHAR-404"])
        self.reference_map()
        out = asset_audit.audit(self.root)
        self.assertTrue(any(e["code"] == "E_SCENE_ASSET_UNKNOWN" for e in out["errors"]))


if __name__ == "__main__":
    unittest.main()
