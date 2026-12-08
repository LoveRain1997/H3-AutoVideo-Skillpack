# -*- coding: utf-8 -*-
"""Tests for the two independent validators: reference map and knowledge trace."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


refs = load("validate_dance_references")
trace_tool = load("validate_knowledge_trace")
checker = trace_tool.load_checker()
LINES = checker.load_library(checker.DEFAULT_LIBRARY)
REG, _PROBLEMS, _COUNTS = checker.build_registry(LINES, checker.CATALOG_DIR)


def example(part: str) -> dict:
    return json.loads((ROOT / "dance-quality-system" / "examples" / f"segment-01.{part}.json").read_text(encoding="utf-8"))


def heading_for(chain: str) -> tuple[int, str, str]:
    line = REG[chain]["line"]
    heading = LINES[line - 1].lstrip("#").strip()
    source = ""
    for probe in LINES[line:line + 12]:
        if probe.startswith("#"):
            break
        if "来源" in probe:
            source = probe.strip()
            break
    return line, heading, source


def trace_doc(comp: dict) -> dict:
    entries = []
    for seg in comp["segments"]:
        for motion in seg["motions"]:
            _line, heading, source = heading_for(motion["chain"])
            entries.append({
                "source_file": "references/source-library/dance-motion-chain-h3-Rev1.14.md",
                "locator": heading, "source_line": source, "read_status": "full_entry",
                "candidates_considered": [motion["chain"]], "decision": motion["chain"],
                "reason": "入态与本段起始状态一致，替代链高度层不合",
                "used_in": f"{seg['id']} {motion['range'][0]:g}-{motion['range'][1]:g}s",
            })
    chains = [e["decision"] for e in entries]
    return {"task_id": "T-1", "entries": entries, "used_chains_global": chains,
            "duplicate_check": {"passed": True, "duplicates": []}}


class ReferenceMapTests(unittest.TestCase):
    def base(self, root: Path) -> dict:
        (root / "img.png").write_bytes(b"x")
        return {
            "references": [{"picture": 1, "file": "img.png", "role": "identity_costume", "scopes": ["SEG01"]}],
            "assets": [{"label": "<Picture 1>", "source": "img.png", "controls": ["身份"],
                        "preserve": ["脸"], "forbid": ["换脸"], "scope": "SEG01"}],
            "subjects": [{"id": "<Subject 1>", "initial_position": "中间"}],
            "picture_subject_map": {"<Picture 1>": "<Subject 1>"},
        }

    def test_clean_map_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            comp = {"segments": [{"id": "SEG01"}]}
            self.assertEqual(refs.check(self.base(root), root, comp), [])

    def test_missing_file_and_orphan_asset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = self.base(root)
            doc["references"][0]["file"] = "nope.png"
            errors = refs.check(doc, root)
            self.assertTrue(any(e.startswith("FILE-MISSING") for e in errors))

    def test_duplicate_picture_and_prompt_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = self.base(root)
            doc["references"].append(dict(doc["references"][0]))
            errors = refs.check(doc, root, prompts="<Picture 2>")
            self.assertTrue(any(e.startswith("PICTURE-DUP") for e in errors))
            self.assertTrue(any(e.startswith("PROMPT-UNDECLARED") for e in errors))

    def test_scope_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = self.base(root)
            doc["references"].append({"picture": 2, "file": "img.png", "role": "identity_costume",
                                      "scopes": ["SEG01"]})
            doc["assets"].append({"label": "<Picture 2>", "source": "img.png", "controls": ["身份"],
                                  "preserve": ["脸"], "forbid": ["换脸"], "scope": "SEG01"})
            errors = refs.check(doc, root)
            self.assertTrue(any(e.startswith("ROLE-CONFLICT") for e in errors))


class KnowledgeTraceTests(unittest.TestCase):
    def test_example_trace_passes(self):
        comp = example("composition")
        self.assertEqual(trace_tool.check(trace_doc(comp), comp, LINES, REG), [])

    def test_invented_source_line_is_caught(self):
        comp = example("composition")
        doc = trace_doc(comp)
        doc["entries"][0]["source_line"] = "来源：《不存在》99s"
        errors = trace_tool.check(doc, comp, LINES, REG)
        self.assertTrue(any(e.startswith("SOURCE-LINE-MISS") for e in errors))

    def test_unknown_decision_and_orphan(self):
        comp = example("composition")
        doc = trace_doc(comp)
        doc["entries"][0]["decision"] = "C99"
        errors = trace_tool.check(doc, comp, LINES, REG)
        self.assertTrue(any(e.startswith("CHAIN-UNKNOWN") for e in errors))
        self.assertTrue(any(e.startswith("TRACE-MISSING") for e in errors))

    def test_partial_read_cannot_back_a_decision(self):
        comp = example("composition")
        doc = trace_doc(comp)
        doc["entries"][0]["read_status"] = "summary_only"
        errors = trace_tool.check(doc, comp, LINES, REG)
        self.assertTrue(any(e.startswith("READ-PARTIAL") for e in errors))

    def test_all_original_dance_needs_no_trace_entry(self):
        # how many library entries a dance uses is not a quality score: a fully
        # original / connective composition declares no chain and has nothing to trace.
        comp = example("composition")
        for seg in comp["segments"]:
            for motion in seg["motions"]:
                motion["chain"] = None
                motion["source"] = None
                motion["description"] = "重心从左脚推到右脚，躯干顺势折叠后回收"
        doc = {"task_id": "T-1", "entries": [], "used_chains_global": []}
        self.assertEqual(trace_tool.check(doc, comp, LINES, REG), [])


if __name__ == "__main__":
    unittest.main()
