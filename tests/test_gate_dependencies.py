"""Host gate dependency bootstrap must be visible and fail closed."""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
H3AV = REPO / "scripts" / "h3av.py"


def load_h3av():
    spec = importlib.util.spec_from_file_location("_h3av_gate_deps_test", H3AV)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class GateDependencyTests(unittest.TestCase):
    def test_requirements_file_is_tracked_and_names_jsonschema(self):
        req = REPO / "config" / "requirements-gate.txt"
        self.assertTrue(req.is_file())
        self.assertIn("jsonschema", req.read_text(encoding="utf-8").lower())

    def test_missing_dependency_returns_install_command(self):
        h3av = load_h3av()
        real = importlib.util.find_spec

        def fake(name, *args, **kwargs):
            if name == "jsonschema":
                return None
            return real(name, *args, **kwargs)

        with mock.patch.object(importlib.util, "find_spec", side_effect=fake):
            state = h3av.gate_deps_state()
        self.assertFalse(state["ok"])
        self.assertEqual(["jsonschema"], state["missing"])
        self.assertIn("requirements-gate.txt", state["install"])

    def test_doctor_reports_missing_gate_dependency(self):
        h3av = load_h3av()
        with mock.patch.object(h3av, "gate_deps_state", return_value={
                "ok": False, "missing": ["jsonschema"],
                "requirements": "config/requirements-gate.txt",
                "install": "python -m pip install -r config/requirements-gate.txt"}):
            with mock.patch.object(h3av, "DIRS", ()):
                with mock.patch.object(h3av, "INIT_FILE", Path("missing-init")):
                    with mock.patch.object(h3av, "INSTALL_FILE", Path("missing-install")):
                        with mock.patch.object(h3av, "KNOWLEDGE_MANIFEST", Path("missing-km")):
                            with mock.patch.object(h3av, "PACKAGE_MANIFEST", Path("missing-pm")):
                                with mock.patch.object(h3av, "VERSION_FILE", Path("missing-version")):
                                    code = h3av.cmd_doctor(mock.Mock(strict=False))
        self.assertEqual(1, code)


if __name__ == "__main__":
    unittest.main()
