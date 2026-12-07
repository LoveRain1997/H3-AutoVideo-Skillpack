"""Standard contract cases for drama / motion transfer / galgame routes.

The runner is tools/selfcheck_routes.py; this test only guards that the
matrix stays green inside the pytest suite.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "tools" / "selfcheck_routes.py"


def test_route_standard_matrix_is_green():
    proc = subprocess.run([sys.executable, "-X", "utf8", str(RUNNER)],
                          cwd=ROOT, capture_output=True, text=True)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out
    assert "ROUTE STANDARD SELFCHECK: PASS (7/7)" in out, out


def test_each_case_reports_pass():
    proc = subprocess.run([sys.executable, "-X", "utf8", str(RUNNER)],
                          cwd=ROOT, capture_output=True, text=True)
    lines = [l for l in proc.stdout.splitlines() if l.startswith("[")]
    assert len(lines) == 7, lines
    assert all(l.startswith("[PASS]") for l in lines), lines
