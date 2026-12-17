import hashlib
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import private_workflow as pw


class PrivateWorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "library"
        self.folder = self.root / "workflows/comfyui"
        self.folder.mkdir(parents=True)
        self.project = self.base / "project"
        self.project.mkdir()
        self.source = self.folder / "dance.json"
        self.source.write_text('{"1":{"class_type":"SaveVideo","inputs":{}}}', encoding="utf-8")
        self.info = {"read": "ask", "state": "READY", "root": str(self.root)}
        def child(root, name):
            p = root / name
            if not p.resolve().is_relative_to(root):
                raise ValueError("escape")
            return p
        self.writes = []
        def analyze(path, output_node, *, raw):
            encoded = raw
            return {"workflow": {"sha256": hashlib.sha256(encoded).hexdigest()},
                    "outputs": {"video": {"node_id": "1"}}, "video_map_draft": {}}, encoded
        def write(report, encoded, directory):
            directory.mkdir(parents=True, exist_ok=False)
            (directory / "workflow.api.json").write_bytes(encoded)
            self.writes.append(directory)
        mocks = {"private_library": types.SimpleNamespace(status=lambda *a: self.info,
                    _safe=lambda p, r: Path(p).resolve(), _child=child),
                 "analyze_workflow": types.SimpleNamespace(analyze_candidate=analyze, write_intake=write),
                 "capability_decision": types.SimpleNamespace(_graph_options=lambda *a: {
                     "sampling": {"selected": "workflow_native"}, "condition_bindings": {},
                     "continuity": {}, "features": [], "runtime_requirements": {}}),
                 "reading_receipt": types.SimpleNamespace(locked_platform=lambda p: {"engine": "comfyui"},
                    require_scope=lambda *a: None)}
        ctx = patch.dict(sys.modules, mocks)
        ctx.start()
        self.addCleanup(ctx.stop)

    def inspect(self, **kwargs):
        return pw.inspect(self.base, self.base / "repo", **kwargs)

    def test_read_authorization_precedes_listing(self):
        self.assertEqual(self.inspect()["state"], "read_not_authorized")
        self.info["read"] = "deny"
        self.assertEqual(self.inspect(confirmed=True)["state"], "read_not_authorized")

    def test_listing_does_not_parse_files(self):
        self.source.write_text("invalid json")
        result = self.inspect(confirmed=True)
        self.assertEqual(result["candidates"][0]["state"], "not_inspected")
        self.assertEqual(self.writes, [])

    def test_engine_mismatch(self):
        self.assertEqual(self.inspect(engine="tela", confirmed=True)["state"], "engine_mismatch")

    def test_preview_is_read_only(self):
        original = self.source.read_bytes()
        result = self.inspect(name="dance.json", confirmed=True)
        self.assertEqual(result["source_sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(result["state"], "candidate_only")
        self.assertFalse(result["platform_verified"])
        self.assertEqual(result["authorization"], "not_granted")
        self.assertEqual(self.writes, [])
        self.assertEqual(self.source.read_bytes(), original)

    def test_intake_is_pinned_and_non_overwriting(self):
        digest = self.inspect(name="dance.json", confirmed=True)["source_sha256"]
        args = dict(name="dance.json", confirmed=True, project=self.project,
                    source_sha256=digest, output_node="1")
        self.source.write_text("{}")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.inspect(**args)
        self.source.write_text('{"1":{"class_type":"SaveVideo","inputs":{}}}')
        result = self.inspect(**args)
        self.assertEqual(result["state"], "intake_candidate")
        self.assertEqual((self.project / result["intake"] / "workflow.api.json").read_bytes(), self.source.read_bytes())
        with self.assertRaises(FileExistsError):
            self.inspect(**args)
        self.assertFalse((self.project / "task/build-config.json").exists())

    def test_intake_requires_lock_and_selected_output(self):
        digest = self.inspect(name="dance.json", confirmed=True)["source_sha256"]
        args = dict(name="dance.json", confirmed=True, project=self.project, source_sha256=digest)
        with self.assertRaisesRegex(ValueError, "output node"):
            self.inspect(**args)
        with patch.object(sys.modules["reading_receipt"], "locked_platform", return_value={"engine": "tela"}):
            with self.assertRaisesRegex(ValueError, "ComfyUI project lock"):
                self.inspect(**args, output_node="1")
        self.assertEqual(self.writes, [])

    def test_outside_and_large_files_rejected(self):
        for name in ("../outside.json", "/tmp/test.json", "C:/test.json"):
            with self.assertRaises(ValueError):
                self.inspect(name=name, confirmed=True)
        with patch.object(pw, "MAX_BYTES", 4):
            with self.assertRaisesRegex(ValueError, "limit"):
                self.inspect(name="dance.json", confirmed=True)

    def test_tela_graph_not_cf_candidate(self):
        self.source.write_text('{"1":{"class_type":"TelaVideo","inputs":{}}}')
        with self.assertRaisesRegex(ValueError, "Tela nodes"):
            self.inspect(name="dance.json", confirmed=True)


if __name__ == "__main__":
    unittest.main()
