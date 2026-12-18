"""Focused orchestration regression; uses real JSON writes and fake static facts."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import capability_engine as ce
import capability_decision as cd
import reading_receipt as reading
import task_control


class PrepareTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "task").mkdir()
        self.inventory = {"engine": "tela", "mode": "drama", "jobs": {"S01": {}}}
        self.resolution = {"summary": {"hard_blocked": False}, "requests": []}
        self.request = {"schema": "capability-request/v1", "requests": []}
        self.write(cd.REQUEST, self.request)
        self.write(cd.DECISIONS, {"director": "unchanged"})
        self.original = (self.root / cd.DECISIONS).read_bytes()
        for target, name, value in (
            (reading, "require_scope", "build"),
            (reading, "locked_platform", {"engine": "tela"}),
            (task_control, "active_tasks", []),
            (ce, "load_requests", self.request),
            (ce, "load_catalog", {}),
            (cd, "discover", self.inventory),
            (cd, "resolve_project", self.resolution),
            (cd, "review_errors", ["E_CAPABILITY_DECISION_STALE"]),
        ):
            ctx = patch.object(target, name, return_value=value)
            mock = ctx.start()
            self.addCleanup(ctx.stop)
            setattr(self, name, mock)
        import jsonschema
        ctx = patch.object(jsonschema, "validate")
        ctx.start()
        self.addCleanup(ctx.stop)

    def write(self, rel, obj):
        (self.root / rel).write_text(json.dumps(obj), encoding="utf-8")

    def test_single_discovery_and_no_decision_rewrite(self):
        result = ce.prepare_project(self.root)
        self.assertEqual(result["state"], "REVIEW_REQUIRED")
        self.assertEqual(result["platform"], "not_probed")
        self.assertEqual(result["execution_authorization"], "not_granted")
        self.discover.assert_called_once()
        self.resolve_project.assert_called_once_with(self.root, self.request, {}, self.inventory)
        self.assertEqual(cd.read(self.root / cd.DISCOVERY), self.inventory)
        self.assertEqual(cd.read(self.root / cd.RESOLUTION), self.resolution)
        self.assertEqual((self.root / cd.DECISIONS).read_bytes(), self.original)
        self.assertEqual(cd.read(self.root / cd.REQUEST), self.request)

    def test_idempotent_and_static_ready(self):
        ce.prepare_project(self.root)
        self.review_errors.return_value = []
        result = ce.prepare_project(self.root)
        self.assertEqual(result["updated_derived_files"], [])
        self.assertEqual(result["state"], "STATIC_READY")

    def test_hard_blocker_cannot_pass(self):
        self.resolution["summary"]["hard_blocked"] = True
        self.review_errors.return_value = []
        self.assertEqual(ce.prepare_project(self.root)["state"], "BLOCKED")

    def test_active_task_or_wrong_lock_prevents_writes(self):
        self.active_tasks.return_value = [{"task_id": "active"}]
        with self.assertRaisesRegex(ValueError, "active task"):
            ce.prepare_project(self.root)
        self.active_tasks.return_value = []
        self.locked_platform.return_value = {"engine": "comfyui"}
        with self.assertRaisesRegex(ValueError, "differs"):
            ce.prepare_project(self.root)
        self.assertFalse((self.root / cd.DISCOVERY).exists())
        self.assertFalse((self.root / cd.RESOLUTION).exists())


if __name__ == "__main__":
    unittest.main()
