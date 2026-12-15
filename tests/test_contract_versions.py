# -*- coding: utf-8 -*-
"""C3 contract versions: route-units/v5 and music-analysis/v2."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

try:
    import jsonschema
except ImportError:  # pragma: no cover
    jsonschema = None


class ContractVersionTests(unittest.TestCase):
    def test_story_is_not_an_execution_route(self):
        schema = json.loads((REPO / "schemas/creative-context-v2.schema.json").read_text(encoding="utf-8"))
        routes = schema["properties"]["task"]["properties"]["route"]["enum"]
        self.assertNotIn("story_seed", routes)
        self.assertNotIn("story", routes)

    def test_route_units_is_v5_and_points_to_matrix(self):
        doc = json.loads((REPO / "core" / "quality" / "route-units.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], "route-units/v5")
        self.assertEqual(doc["task_type_matrix"], "core/quality/route-units-v5-task-type-matrix.json")
        self.assertTrue((REPO / doc["task_type_matrix"]).is_file())

    def test_condition_migration_uses_v5(self):
        doc = json.loads((REPO / "core" / "quality" / "condition-migration.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["baseline"]["route_units_schema"], "route-units/v5")

    def test_music_schema_is_v2(self):
        schema = json.loads((REPO / "schemas" / "music-analysis.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["title"], "music-analysis/v2")
        self.assertEqual(schema["properties"]["schema_version"]["const"], "music-analysis/v2")

    @unittest.skipIf(jsonschema is None, "jsonschema unavailable")
    def test_music_v2_reference_document_validates(self):
        schema = json.loads((REPO / "schemas" / "music-analysis.schema.json").read_text(encoding="utf-8"))
        doc = {
            "schema_version": "music-analysis/v2",
            "audio_source_id": "audio_main",
            "analysis_scope": "reference",
            "analysis_status": "complete",
            "summary": "reference reading",
            "reference_analysis": {
                "reference_goal": "camera energy",
                "observations": [{"category": "energy", "observation": "steady pulse"}],
                "creative_relevance": "keep the cut rate",
                "not_used_for": ["exact timing"],
            },
        }
        jsonschema.Draft202012Validator(schema).validate(doc)

    @unittest.skipIf(jsonschema is None, "jsonschema unavailable")
    def test_route_validator_registry_validates(self):
        schema = json.loads((REPO / "schemas" / "route-validators.schema.json").read_text(encoding="utf-8"))
        doc = json.loads((REPO / "core" / "quality" / "route-validators.json").read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(schema).validate(doc)


if __name__ == "__main__":
    unittest.main()
