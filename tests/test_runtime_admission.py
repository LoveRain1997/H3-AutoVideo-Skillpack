"""Offline admission tests for runtime instruction and delivery boundaries."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import knowledge_architecture as ka
import reading_receipt as rr


class RuntimeAdmission(unittest.TestCase):
    def test_history_bad_command_and_missing_reference(self):
        issues = ka.runtime_text_issues("SKILL.md", "Batch G\nh3av invented\n[link](missing.md)", {"inspect"})
        self.assertEqual([i["code"] for i in issues],
                         ["E_RUNTIME_HISTORY", "E_RUNTIME_COMMAND", "E_RUNTIME_LINK"])
        self.assertFalse(ka.runtime_text_issues("SKILL.md", "h3av inspect 素材。固定机位、静默、快剪均可。", {"inspect"}))

    def test_business_director_and_conditional_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            for route in rr.load_contract()["routes"]:
                plan = rr.reading_plan(Path(tmp), route, "design")
                self.assertEqual([i["path"] for i in plan["current"] if i["path"].endswith("SKILL.md")],
                                 [f"skills/{plan['director']}/SKILL.md"])
                current_paths = [i["path"] for i in plan["current"]]
                self.assertIn("core/quality/director-manuscript.md", current_paths)
                self.assertLessEqual(len(current_paths), 6)
                self.assertNotIn("LORA_DECISION.md", current_paths)
                self.assertFalse(any("tela-engine" in p or "build-config.md" in p or
                                     "python-script-generator" in p for p in current_paths))
                camera = "skills/h3-camera-director/SKILL.md"
                self.assertTrue(any(i["path"] == camera and i["bind_source"] for i in plan["on_demand"]))
                self.assertFalse(any("h3-camera-director" in i["path"] for i in plan["focus_sources"]))

    def test_source_identity_tracks_stages_and_director(self):
        current = rr._identity("dance", "full_music_mv")
        contract = rr.load_contract()
        contract["progressive"]["stages"]["design"] = ["skills/dance-director/SKILL.md"]
        with mock.patch.object(rr, "load_contract", return_value=contract):
            self.assertNotEqual(current["route_contract_sha256"], rr.route_contract_sha256("dance"))
        with mock.patch.object(rr, "route_director", return_value="different"):
            self.assertFalse(rr._identity_compatible(current, rr._identity("dance", "full_music_mv")))

    def test_retired_preview_commands_are_structured_and_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            cli = [sys.executable, "-X", "utf8", "-B", str(ROOT / "scripts/h3av.py"), "image"]
            result = subprocess.run(cli + ["--project", tmp, "preview"], capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(json.loads(result.stdout)["code"], "E_IMAGE_COMMAND_RETIRED")
            self.assertFalse(list(Path(tmp).iterdir()))
            result = subprocess.run(cli + ["asset", "--help"], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            retired = subprocess.run(cli + ["--project", tmp, "preview", "--help"], capture_output=True)
            self.assertEqual(retired.returncode, 2)
            legacy = subprocess.run(cli[:-1] + ["storyboard", "--help"], capture_output=True)
            self.assertEqual(legacy.returncode, 2)
