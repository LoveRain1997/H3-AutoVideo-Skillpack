import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import engine_profile  # noqa: E402
import engine_lock  # noqa: E402


class EngineProfileTests(unittest.TestCase):
    def test_video_and_image_are_separate(self):
        p = {"engine": "tela", "image_engine": "comfyui"}
        out = engine_profile.normalize(p)["engines"]
        self.assertEqual(out["video_engine"], "tela")
        self.assertEqual(out["image_source_engine"], "comfyui")
        self.assertEqual(out["model_template"], "tela-video-ref2va")

    def test_collision_is_error(self):
        with self.assertRaises(engine_profile.EngineProfileError) as ctx:
            engine_profile.normalize({"engine": "tela", "engines": {"video_engine": "comfyui"}})
        self.assertEqual(ctx.exception.code, "E_ENGINE_FIELD_COLLISION")

    def test_image_engine_never_falls_back_to_video(self):
        with self.assertRaises(engine_profile.EngineProfileError) as ctx:
            engine_profile.normalize({"engine": "tela"}, require_image=True)
        self.assertEqual(ctx.exception.code, "E_IMAGE_ENGINE_UNDECLARED")

    def test_explicit_image_engine_passes(self):
        out = engine_profile.normalize(
            {"engine": "tela", "engines": {"image_source_engine": "comfyui"}},
            require_image=True,
        )
        self.assertEqual(out["engines"]["image_source_engine"], "comfyui")


class EngineLockV2Tests(unittest.TestCase):
    def test_user_lock_is_confirmed(self):
        lock = engine_lock.build_lock("tela", selected_by="user")
        self.assertEqual(lock["schema"], "engine-lock/v2")
        self.assertEqual(lock["status"], "CONFIRMED")
        self.assertTrue(lock["protected"])
        self.assertTrue(engine_lock.can_run(lock)[0])

    def test_capability_lock_is_provisional_and_blocked(self):
        lock = engine_lock.build_lock("tela", selected_by="capability_route")
        self.assertEqual(lock["status"], "PROVISIONAL")
        ok, status = engine_lock.can_run(lock)
        self.assertFalse(ok)
        self.assertEqual(status, "PROVISIONAL")
        self.assertTrue(engine_lock.can_run(lock, allow_provisional=True)[0])

    def test_v1_migration(self):
        v1 = {"schema": "engine-lock/v1", "engine": "tela", "locked": True,
              "selected_by": "user", "status": "locked"}
        v2 = engine_lock.migrate_lock(v1)
        self.assertEqual(v2["schema"], "engine-lock/v2")
        self.assertEqual(v2["status"], "CONFIRMED")
        self.assertTrue(v2["protected"])

    def test_legacy_v1_capability_is_not_confirmed(self):
        v1 = {"schema": "engine-lock/v1", "engine": "tela", "locked": True,
              "selected_by": "capability", "status": "locked"}
        self.assertEqual(engine_lock.migrate_lock(v1)["status"], "PROVISIONAL")

    def test_blocked_status_refused(self):
        lock = engine_lock.build_lock("tela", selected_by="user")
        lock["status"] = "BLOCKED"
        self.assertFalse(engine_lock.can_run(lock)[0])


if __name__ == "__main__":
    unittest.main()
