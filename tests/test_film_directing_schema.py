"""Structural checks for the film-directing knowledge layer's optional schema fields.

These tests do not judge directing quality. They only prove that the new design
fields are valid JSON Schema and that the expected optional keys exist.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

try:
    import jsonschema
except ImportError:  # pragma: no cover
    jsonschema = None

ROOT = Path(__file__).resolve().parents[1]


def load(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


@unittest.skipIf(jsonschema is None, "jsonschema 未安装")
class FilmDirectingSchemaTests(unittest.TestCase):
    def test_storyboard_schema_has_optional_dancer_space(self):
        schema = load("dance-quality-system/schemas/storyboard.schema.json")
        jsonschema.Draft202012Validator.check_schema(schema)
        shot = schema["$defs"]["shot"]["properties"]
        self.assertIn("dancer_space", shot)
        self.assertIn("dancerSpace", schema["$defs"])
        self.assertIn("dancerPlacement", schema["$defs"])

    def test_art_direction_schema_has_directing_declaration_fields(self):
        schema = load("schemas/art-direction-v1.schema.json")
        jsonschema.Draft202012Validator.check_schema(schema)
        for key in ("spine", "type_contract", "point_of_view", "form",
                    "performance_grammar", "sound_dramaturgy", "fulcrum"):
            self.assertIn(key, schema["properties"])

    def test_drama_thesis_has_directing_judgment_fields(self):
        schema = load("schemas/drama-plan-v2.schema.json")
        jsonschema.Draft7Validator.check_schema(schema)
        thesis = schema["properties"]["directorial_thesis"]["properties"]
        for key in ("spine", "type_contract", "point_of_view", "form", "fulcrum"):
            self.assertIn(key, thesis)


if __name__ == "__main__":
    unittest.main()
