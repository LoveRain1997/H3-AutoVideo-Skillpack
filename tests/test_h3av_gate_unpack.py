"""h3av gate wrapper contract: capture=False still returns three values."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
H3AV = REPO / "scripts" / "h3av.py"


def load_h3av():
    spec = importlib.util.spec_from_file_location("_h3av_unpack", H3AV)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class GateRunToolTests(unittest.TestCase):
    def test_capture_false_returns_code_out_err(self):
        mod = load_h3av()
        result = mod._gate_run_tool("-c", "print('ok')", capture=False, cwd=REPO)
        self.assertEqual(3, len(result))
        code, out, err = result
        self.assertEqual(0, code)
        self.assertEqual("", out)
        self.assertEqual("", err)

    def test_capture_true_returns_code_out_err(self):
        mod = load_h3av()
        code, out, err = mod._gate_run_tool("-c", "print('ok')",
                                            capture=True, cwd=REPO)
        self.assertEqual(0, code)
        self.assertIn("ok", out)
        self.assertEqual("", err)

    def test_check_runs_isolated_without_pythonpath(self):
        with tempfile.TemporaryDirectory(prefix="h3check_") as tmp:
            root = Path(tmp) / "p"
            (root / "task").mkdir(parents=True)
            (root / "task" / "creative_context.json").write_text(
                '{"route":"drama"}', encoding="utf-8")
            env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
                       PYTHONDONTWRITEBYTECODE="1")
            env.pop("PYTHONPATH", None)
            r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(H3AV),
                                "check", "--project", str(root), "--stage", "design", "--json"],
                               cwd=tmp, capture_output=True, text=True,
                               encoding="utf-8", env=env)
            blob = (r.stdout or "") + (r.stderr or "")
            self.assertNotIn("ModuleNotFoundError", blob)
            self.assertNotIn("ImportError", blob)
            self.assertIn(r.returncode, (1, 3), blob)


if __name__ == "__main__":
    unittest.main()
