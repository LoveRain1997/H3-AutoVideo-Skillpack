"""Schema failures must identify the JSON path, not just 'invalid'."""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]


def load_checker():
    spec = importlib.util.spec_from_file_location(
        "_check_deliverables_schema_test", REPO / "tools" / "check_deliverables.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class SchemaPathTests(unittest.TestCase):
    def test_invalid_nested_field_reports_json_path(self):
        checker = load_checker()
        tmp = Path(tempfile.mkdtemp(prefix="h3schema_"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, True))
        (tmp / "schemas").mkdir()
        schema = {
            "type": "object",
            "properties": {"a": {"type": "object", "properties": {
                "b": {"type": "string"}}, "required": ["b"]}},
            "required": ["a"],
        }
        (tmp / "schemas" / "test.schema.json").write_text(
            json.dumps(schema), encoding="utf-8")
        instance = tmp / "instance.json"
        instance.write_text(json.dumps({"a": {"b": 3}}), encoding="utf-8")
        with mock.patch.object(checker, "ROOT", tmp):
            state, errors = checker.schema_check(instance, "schemas/test.schema.json")
        self.assertEqual("INVALID", state)
        self.assertTrue(errors)
        self.assertTrue(any(e["path"].startswith("$.a.b") for e in errors), errors)

    def test_missing_jsonschema_is_unavailable_not_present(self):
        checker = load_checker()
        tmp = Path(tempfile.mkdtemp(prefix="h3schema_"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, True))
        (tmp / "schemas").mkdir()
        (tmp / "schemas" / "test.schema.json").write_text("{}", encoding="utf-8")
        instance = tmp / "instance.json"
        instance.write_text("{}", encoding="utf-8")
        with mock.patch.object(checker, "HAVE_JSONSCHEMA", False):
            state, errors = checker.schema_check(instance, "schemas/test.schema.json")
        self.assertEqual("UNAVAILABLE", state)
        self.assertIn("jsonschema", errors[0]["message"])


if __name__ == "__main__":
    unittest.main()
