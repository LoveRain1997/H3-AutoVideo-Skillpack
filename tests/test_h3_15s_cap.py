"""H3 single-generation cap: a clip over 15s fails, a one-take claim over 15s is named."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "final_format.py"

SEG = """# {name}

- duration: {duration}s
- version: v1
- mode: Ref2VA
- pictures: <Picture 1>

## H3 BODY

@00:00-00:03 A slow push in from the doorway, dust drifting in the light.
@00:03-00:08 She turns from the window and steps toward the table.
"""


def run(tmp: Path, durations):
    for i, d in enumerate(durations, 1):
        (tmp / "task" / "prompts").mkdir(parents=True, exist_ok=True)
        body = SEG.format(name=f"seg{i:02d}", duration=d)
        if d > 15:
            body = body.replace("She turns from the window", "One-take, she turns from the window")
        (tmp / "task" / "prompts" / f"seg{i:02d}.md").write_text(body, encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-I", "-X", "utf8", str(TOOL), str(tmp), "--prompts", "task/prompts"],
        capture_output=True, text=True, encoding="utf-8",
    )


class SingleGenerationCapTests(unittest.TestCase):
    def test_clip_at_cap_passes(self):
        with tempfile.TemporaryDirectory() as t:
            p = run(Path(t), [15, 8])
            self.assertNotIn("E_H3_OVER_15S", p.stdout + p.stderr)

    def test_clip_over_cap_fails(self):
        with tempfile.TemporaryDirectory() as t:
            p = run(Path(t), [22])
            out = p.stdout + p.stderr
            self.assertIn("[FAIL] h3-15s-cap", out)
            self.assertIn("seg01=22.0s", out)
            self.assertNotEqual(p.returncode, 0)

    def test_one_take_over_cap_is_named(self):
        with tempfile.TemporaryDirectory() as t:
            p = run(Path(t), [40])
            self.assertIn("one-take claimed", p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
