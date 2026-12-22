"""A unit is only as current as the upstream products it was made from."""
import json
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import run_dependencies as rd


def product(folder, name, content):
    (folder / "segments").mkdir(exist_ok=True)
    (folder / "segments" / name).write_bytes(content)
    return f"segments/{name}"


class RunDependenciesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def record(self, state, sid, file, deps=None, status="completed"):
        entry = {"status": status, "file": file}
        if deps is not None:
            entry["deps"] = deps
        state["scene:" + sid] = entry

    def test_changed_upstream_stales_its_dependents_in_order(self):
        a = product(self.root, "S01.mp4", b"version one")
        b = product(self.root, "S02.mp4", b"made from version one")
        c = product(self.root, "S03.mp4", b"made from S02")
        d = product(self.root, "S04.mp4", b"independent")
        state = {}
        import hashlib
        sha = lambda p: hashlib.sha256((self.root / p).read_bytes()).hexdigest()
        self.record(state, "S01", a)
        self.record(state, "S02", b, {"S01": sha(a)})
        self.record(state, "S03", c, {"S02": sha(b)})
        self.record(state, "S04", d, {})
        self.assertEqual(rd.stale_units(state, self.root), [])
        product(self.root, "S01.mp4", b"version two")
        rows = rd.stale_units(state, self.root)
        self.assertEqual([r["id"] for r in rows], ["S02", "S03"])
        self.assertEqual(rows[0]["sources"][0]["from"], "S01")
        self.assertNotEqual(rows[0]["sources"][0]["used"], rows[0]["sources"][0]["current"])
        self.assertEqual(rows[1]["sources"], [])
        self.assertEqual(rows[1]["via"], ["S02"])
        self.assertEqual(rd.describe(rows), ["S02（上游 S01 已变）", "S03（经 S02 间接受影响）"])
        # The whole chain is current again once every dependent was remade.
        product(self.root, "S02.mp4", b"made from version two")
        self.record(state, "S02", b, {"S01": sha(a)})
        rows = rd.stale_units(state, self.root)
        self.assertEqual([r["id"] for r in rows], ["S03"])
        self.assertEqual(rows[0]["sources"][0]["from"], "S02")

    def test_missing_source_product_and_unrecorded_history(self):
        a = product(self.root, "S01.mp4", b"version one")
        b = product(self.root, "S02.mp4", b"made from version one")
        state = {}
        self.record(state, "S01", a)
        self.record(state, "S02", b, {"S01": "0" * 64})
        self.record(state, "S03", b, {"S01": "0" * 64}, status="failed")
        # Made before deps existed, or never finished: nothing to judge.
        self.record(state, "S04", b)
        (self.root / "segments" / "S01.mp4").unlink()
        self.assertEqual([r["id"] for r in rd.stale_units(state, self.root)], ["S02"])
        self.assertIsNone(rd.stale_units(state, self.root)[0]["sources"][0]["current"])

    def test_unknown_sources_are_not_judged(self):
        b = product(self.root, "S02.mp4", b"made from a user guide video")
        state = {}
        self.record(state, "S02", b, {"guide": "0" * 64})
        self.assertEqual(rd.stale_units(state, self.root), [])
        self.assertEqual(rd.load_state(self.root), {})
        (self.root / ".run_state.json").write_text(json.dumps(state), encoding="utf-8")
        self.assertEqual(rd.load_state(self.root), state)
        (self.root / ".run_state.json").write_text("{", encoding="utf-8")
        self.assertEqual(rd.load_state(self.root), {})

    def test_project_scaffold_ships_dependency_module(self):
        import project_cli
        self.assertEqual(project_cli.STARTUP_FILES.get("tools/run_dependencies.py"),
                         ("tools", "run_dependencies.py"))
        self.assertTrue((Path(project_cli.REPO) / "tools" / "run_dependencies.py").is_file())


if __name__ == "__main__":
    unittest.main()
