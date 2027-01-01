"""Regression checks for the 2027-01 architecture purification pass (no GPU)."""
import contextlib
import io
import json
import subprocess
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import capability_engine  # noqa: E402
import gate  # noqa: E402


class ArchitectureCleanupTests(unittest.TestCase):
    def test_capability_list_json_exposes_flat_capabilities(self):
        buf = io.StringIO()
        args = types.SimpleNamespace(json=True, ids=None, category=None, domain=None,
                                     catalog=capability_engine.CATALOG_PATH)
        with contextlib.redirect_stdout(buf):
            rc = capability_engine._cmd_list(args)
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["view"], "catalog_overview")
        self.assertIsInstance(payload["capabilities"], list)
        self.assertEqual(len(payload["capabilities"]), payload["capability_count"])
        self.assertGreater(len(payload["capabilities"]), 50)
        first = payload["capabilities"][0]
        for key in ("id", "label", "summary", "category", "owner_skills", "implementation_count", "providers"):
            self.assertIn(key, first)
        self.assertTrue(all(isinstance(item, dict) and item.get("id") for item in payload["capabilities"]))

    def test_manifest_excludes_development_and_research_files(self):
        manifest = json.loads((ROOT / "PACKAGE_MANIFEST.json").read_text(encoding="utf-8"))
        paths = [item["path"] for item in manifest.get("files", [])]
        for prefix in ("tests/", "research-archive/", "packaging/", "development/", "apps/", ".local-dev/"):
            self.assertFalse(any(p.startswith(prefix) for p in paths), prefix)
        proc = subprocess.run([sys.executable, str(ROOT / "scripts/h3av.py"), "manifest", "--check"],
                              cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_semantic_corpus_excludes_development_prefixes(self):
        contract = json.loads((ROOT / "core/quality/route-reading-contract.json").read_text(encoding="utf-8"))
        semantic = contract["progressive"]["knowledge_architecture"]["semantic"]
        excluded = semantic["corpus"]["exclude_prefixes"]
        for prefix in ("tests/", "research-archive/", "packaging/", "development/", "apps/", ".local-dev/"):
            self.assertIn(prefix, excluded)

    def test_shot_error_actions_do_not_reintroduce_shot_count_gate(self):
        self.assertNotIn("E_SHOT_COUNT", gate.GATE_ACTIONS)
        action, message = gate.GATE_ACTIONS["E_SHOT_DESIGN_MISSING"]
        self.assertEqual(action, "WRITE_STORYBOARD")
        self.assertIn("最小镜头执行时间轴", message)
        self.assertNotIn("Shot Timeline", message)

    def test_terminology_and_active_dance_docs_name_manuscript_authority(self):
        terminology = (ROOT / "TERMINOLOGY.md").read_text(encoding="utf-8")
        self.assertIn("最小执行合同", terminology)
        self.assertNotIn("中间表示 IR", terminology)
        self.assertNotIn("提示词由它派生", terminology)
        mv = (ROOT / "core/quality/mv-directing.md").read_text(encoding="utf-8")
        self.assertNotIn("写入 `dance-composition` 的现有 `motions[]`", mv)
        self.assertNotIn("storyboard `performance_events`", mv)
        self.assertNotIn("编译分段提示词", mv)
        dance_ref = (ROOT / "skills/h3-multimodal-prompt/references/dance.md").read_text(encoding="utf-8")
        self.assertNotIn("compile the already-designed `dance-composition` motions", dance_ref)
        self.assertNotIn("Compile every actual shot boundary", dance_ref)
        continuity = (ROOT / "skills/h3-shot-continuity/SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn("dance-composition motions and storyboard performance_events", continuity)

    def test_build_config_schema_has_no_dead_prompts_merged_field(self):
        schema = json.loads((ROOT / "schemas/build-config.schema.json").read_text(encoding="utf-8"))
        self.assertNotIn("prompts_merged_file", schema.get("properties", {}))


if __name__ == "__main__":
    unittest.main()
