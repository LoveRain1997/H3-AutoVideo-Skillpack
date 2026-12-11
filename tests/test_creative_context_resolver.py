# -*- coding: utf-8 -*-
"""creative-context/v2 resolver contracts (2026-12-11 C1)."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import creative_context_resolver as ccr  # noqa: E402


def _rng(lines, start, end, source_hash):
    body = "\n".join(lines[start - 1:end])
    return {"start_line": start, "end_line": end,
            "range_sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
            "char_count": len(body), "source_sha256": source_hash}


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "refs").mkdir()
        (self.root / "refs" / "a.png").write_bytes(b"PNGDATA")
        self.text = "line1\nline2\nline3\n"
        (self.root / "lyrics.txt").write_text(self.text, encoding="utf-8")
        self.text_hash = hashlib.sha256(self.text.encode("utf-8")).hexdigest()
        self.lines = self.text.splitlines()
        self.ctx = {
            "schema_version": "creative-context/v2",
            "task": {"route": "dance", "unit": "whole_music_work",
                     "task_type": "silent_choreography", "source_mode": "create_from_image",
                     "delivery_scope": "design_only"},
            "participation": {"audio": {"participation": "not_used"},
                              "lyrics": {"participation": "not_used"}},
            "user_requirements": [],
            "sources": [
                {"source_id": "img_01", "kind": "image", "path": "refs/a.png",
                 "content_class": "binary"},
                {"source_id": "lyr_01", "kind": "lyrics", "path": "lyrics.txt",
                 "content_class": "text", "declared_coverage": "full",
                 "read_ranges": [
                     _rng(self.lines, 1, 2, self.text_hash),
                     _rng(self.lines, 3, 3, self.text_hash),
                 ]},
            ],
            "computed": {},
        }

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, doc):
        p = self.root / "task" / "creative_context.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        return p

    def test_resolves_text_and_binary_with_locked_fingerprint(self):
        self._write(self.ctx)
        r = ccr.resolve_context(self.root)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["lock"]["state"], "LOCKED")
        self.assertEqual(len(r["lock"]["input_fingerprint"]), 64)
        by_id = {s["source_id"]: s for s in r["sources"]}
        self.assertEqual(by_id["img_01"]["integrity_state"], "INTACT")
        self.assertEqual(by_id["lyr_01"]["verified_coverage"], "full")

    def test_missing_source_is_missing_not_intact(self):
        self.ctx["sources"][0]["path"] = "refs/missing.png"
        self._write(self.ctx)
        r = ccr.resolve_context(self.root)
        self.assertFalse(r["ok"])
        by_id = {s["source_id"]: s for s in r["sources"]}
        self.assertEqual(by_id["img_01"]["availability"], "MISSING")
        self.assertEqual(by_id["img_01"]["integrity_state"], "MISSING")
        self.assertIn("E_PATH_MISSING", {e["code"] for e in r["errors"]})

    def test_path_traversal_is_rejected(self):
        r = ccr.safe_read(self.root, "../outside.txt")
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "E_PATH_TRAVERSAL")

    def test_duplicate_source_id_blocks(self):
        self.ctx["sources"][1]["source_id"] = "img_01"
        self._write(self.ctx)
        r = ccr.resolve_context(self.root)
        self.assertIn("E_SOURCE_ID_DUPLICATE", {e["code"] for e in r["errors"]})

    def test_uncovered_text_blocks(self):
        self.ctx["sources"][1]["read_ranges"] = [_rng(self.lines, 1, 2, self.text_hash)]
        self._write(self.ctx)
        r = ccr.resolve_context(self.root)
        self.assertIn("E_COVERAGE_INCOMPLETE", {e["code"] for e in r["errors"]})

    def test_existing_lock_becomes_stale_after_content_change(self):
        self._write(self.ctx)
        first = ccr.resolve_context(self.root)
        self.assertEqual(first["lock"]["state"], "LOCKED")
        # Persist the locked context, then change a source.
        ccr.resolve_context(self.root, write=True)
        (self.root / "refs" / "a.png").write_bytes(b"CHANGED")
        second = ccr.resolve_context(self.root)
        self.assertEqual(second["lock"]["state"], "STALE")
        self.assertNotEqual(second["lock"]["input_fingerprint"], second["lock"]["current_fingerprint"])

    def test_write_produces_v2_context_with_computed(self):
        p = self._write(self.ctx)
        ccr.resolve_context(self.root, write=True)
        doc = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema_version"], "creative-context/v2")
        self.assertIn("source_integrity", doc["computed"])
        self.assertEqual(doc["computed"]["lock"]["state"], "LOCKED")


if __name__ == "__main__":
    unittest.main()
