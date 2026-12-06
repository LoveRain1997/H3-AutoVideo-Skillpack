# -*- coding: utf-8 -*-
"""Regression: ComfyUI model-path pre-start gate (validate_extra_model_paths.py).

Synthetic YAML only - no real model directories touched.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import validate_extra_model_paths as gate  # noqa: E402

DIRS = gate.REQUIRED_KEYS
try:
    import yaml  # noqa: F401
    HAS_YAML = True
except ImportError:
    HAS_YAML = False
needs_yaml = unittest.skipUnless(HAS_YAML, "PyYAML lives in the ComfyUI Python; run there")


def valid_yaml(base):
    lines = ["local:", f"  base_path: '{base}'"]
    lines += [f"  {k}: {k}" for k in DIRS]
    return "\n".join(lines) + "\n"


@needs_yaml
class TestModelPathGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.models = self.root / "models"
        self.models.mkdir()
        for k in DIRS:
            (self.models / k).mkdir()
        self.cfg = self.root / "extra_model_paths.yaml"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text):
        self.cfg.write_text(text, encoding="utf-8")
        return self.cfg

    def codes(self, text, **kw):
        return {i.code for i in gate.validate(self.write(text), **kw)}

    def test_all_12_mappings_valid(self):
        self.assertEqual(self.codes(valid_yaml(self.models.as_posix())), set())

    def test_unreplaced_placeholder(self):
        self.assertIn("PLACEHOLDER", self.codes(valid_yaml("<EDIT-ME: models>")))

    def test_unquoted_windows_drive_colon_breaks_yaml(self):
        # An unquoted drive path with a space after the colon is parsed as a
        # nested mapping and PyYAML rejects it ("mapping values not allowed").
        y = valid_yaml("X:/models").replace("'X:/models'", "X: /models")
        self.assertIn("YAML_SYNTAX", self.codes(y))

    def test_quoted_placeholder_still_caught(self):
        y = valid_yaml(self.models.as_posix()).replace(
            f"base_path: '{self.models.as_posix()}'", "base_path: '<EDIT-ME>'")
        self.assertIn("PLACEHOLDER", self.codes(y))

    def test_empty_base_path(self):
        self.assertIn("EMPTY_BASE_PATH", self.codes(valid_yaml("")))

    def test_relative_base_path(self):
        self.assertIn("RELATIVE_BASE_PATH", self.codes(valid_yaml("./models")))

    def test_nonexistent_base_path(self):
        self.assertIn("BASE_PATH_MISSING", self.codes(valid_yaml((self.root / "nope").as_posix())))

    def test_missing_one_mapping(self):
        y = valid_yaml(self.models.as_posix()).replace("  vae_approx: vae_approx\n", "")
        self.assertIn("MISSING_MAPPING", self.codes(y))

    def test_mapping_dir_missing(self):
        (self.models / "loras").rmdir()
        self.assertIn("MAPPING_DIR_MISSING", self.codes(valid_yaml(self.models.as_posix())))

    def test_chinese_and_space_in_path(self):
        d = self.root / "模型 目录"
        d.mkdir()
        for k in DIRS:
            (d / k).mkdir()
        self.assertEqual(self.codes(valid_yaml(d.as_posix())), set())

    def test_lint_only_needs_no_pyyaml(self):
        issues = gate._check_placeholders(valid_yaml("<EDIT-ME>"))
        self.assertTrue(any(i.code == "PLACEHOLDER" for i in issues))

    def test_tool_version_stable(self):
        self.assertEqual(gate.TOOL_VERSION, "1.0.0")


if __name__ == "__main__":
    unittest.main()
