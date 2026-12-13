# -*- coding: utf-8 -*-
"""tools/test_impact.py 的映射回归：只选相关测试，不把未知扩成全量。"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "test_impact.py"


def load_tool():
    spec = importlib.util.spec_from_file_location("_h3_test_impact", TOOL)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestImpactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool()
        cls.all_tests = cls.tool._all_tests()

    def names(self, changed):
        return [x["path"] for x in self.tool.suggested_tests(changed)]

    def test_docs_only_selects_the_doc_drift_gate(self):
        """文档改动不选业务测试，只选逐行读文档的漂移门禁。"""
        self.assertEqual(["tests/test_doc_drift.py"],
                         self.names(["README.md", "USER_PROMPT_TEMPLATES.md"]))

    def test_case_contract_change_selects_behavior_tests(self):
        """用例契约改动只选读它的两个测试：打包格式与机器判据。"""
        self.assertEqual(["tests/test_behavior_case_packets.py", "tests/test_behavior_probes.py"],
                         self.names(["tests/cases.json"]))

    def test_runner_change_selects_runner_tests(self):
        names = self.names(["runner/run_all.py"])
        self.assertIn("tests/test_runner_subtitles.py", names)
        self.assertIn("tests/test_runner_concat.py", names)
        self.assertLess(len(names), len(self.all_tests))

    def test_schema_change_selects_contract_tests(self):
        names = self.names(["schemas/project.schema.json"])
        self.assertIn("tests/test_contract_versions.py", names)
        self.assertIn("tests/test_build_template.py", names)

    def test_version_change_selects_portable_core(self):
        self.assertEqual(["tests/test_portable_core.py"],
                         self.names(["VERSION.json"]))

    def test_test_file_change_selects_itself(self):
        self.assertEqual(["tests/test_test_impact.py"],
                         self.names(["tests/test_test_impact.py"]))

    def test_unknown_file_does_not_expand_to_full_suite(self):
        self.assertEqual([], self.names(["some/unknown.bin"]))

    def test_report_command_is_pytest_subset(self):
        report = self.tool._report("HEAD", ["runner/run_all.py"])
        self.assertIn("-m", report["command"])
        self.assertIn("pytest", report["command"])
        self.assertLess(len(report["tests"]), len(self.all_tests))
        self.assertIn("python scripts/h3av.py doctor", report["checks"])


if __name__ == "__main__":
    unittest.main()
