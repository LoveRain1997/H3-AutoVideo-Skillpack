import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import gate


class BuildSnapshotRefreshContract(unittest.TestCase):
    def test_build_refreshes_derived_config_before_task_build(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "task").mkdir()
            (root / "task/build-config.json").write_text("{}", encoding="utf-8")
            (root / "task/build.py").write_text("", encoding="utf-8")
            order = []

            def fake_generate(project, write=False, **kwargs):
                order.append(("generate", write))
                return {"ok": True}

            def fake_run(cmd, cwd=None, env=None, check=False):
                order.append(("build", str(cmd[-1])))
                return type("P", (), {"returncode": 0, "stdout": "", "stderr": ""})()

            with patch.object(gate, "_execution_scope_issues", return_value=[]), \
                 patch.object(gate, "engine_policy_guard", return_value={"allowed": True}), \
                 patch.object(gate, "capability_gate", side_effect=lambda *a, **k: []), \
                 patch("reading_receipt.verify_receipt", side_effect=AssertionError("optional receipt")), \
                 patch.object(gate, "_gate_contract_check", return_value=("PASS", [], [], None)), \
                 patch.object(gate.subprocess, "run", side_effect=fake_run), \
                 patch("gen_build_config.generate", side_effect=fake_generate):
                result = gate.build_project(root, route="dance")
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(order[0], ("generate", True))
            self.assertEqual(order[1][0], "build")


if __name__ == "__main__":
    unittest.main()