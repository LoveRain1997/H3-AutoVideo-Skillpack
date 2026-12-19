import hashlib
import importlib.util
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import storyboard_preview as sp  # noqa: E402
import image_engine_adapter as iea  # noqa: E402
import asset_canvas  # noqa: E402


def write_png(path, width, height, rgb=(120, 140, 160)):
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n"
                     + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw))
                     + chunk(b"IEND", b""))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_project(root):
    write_png(root / "assets/set.png", 64, 64, (10, 20, 30))
    write_png(root / "assets/hero.png", 64, 64, (30, 20, 10))
    (root / "task").mkdir(parents=True, exist_ok=True)
    (root / "task/reference-map.json").write_text("{}", encoding="utf-8")
    resolution = {"segments": {
        "S01": {"references": [
            {"file": "assets/set.png", "role": "world_scene"},
            {"file": "assets/hero.png", "role": "identity_costume"},
        ]},
        "S02": {"references": [
            {"file": "assets/set.png", "role": "world_scene"},
            {"file": "runtime_refs/S02_S01_1.png", "role": "runtime_frame",
             "asset_id": "runtime_S01_1", "type": "generated_video_frame", "status": "pending",
             "source_job": "S01", "capture": {"mode": "end"}, "authority": ["body_pose"]},
        ]},
    }}
    (root / "reference-resolution.json").write_text(json.dumps(resolution), encoding="utf-8")
    project = {
        "mode": "drama",
        "output": {"aspect_ratio": "9:16 (Portrait Widescreen)"},
        "reference_resolution": {"file": "reference-resolution.json"},
        "scenes": [
            {"id": "S01", "ref_files": ["assets/set.png", "assets/hero.png"],
             "prompt": "detailed_description:\n[Shot 1] Hero enters.\n[Shot 2] At 00:02 Hero turns.\n"},
            {"id": "S02", "ref_files": ["assets/set.png", "runtime_refs/S02_S01_1.png"],
             "prompt": "detailed_description:\n[Shot 1] Hero sits at the table.\n"},
        ],
    }
    (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
    return project


class StoryboardPreviewTests(unittest.TestCase):
    def test_prepare_keeps_pending_runtime_slot_explicit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            draft = root / "previews/storyboard/draft01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            self.assertEqual([r[0] for r in rows],
                             ["S01-shot01.json", "S01-shot02.json", "S02-shot01.json"])
            s02 = json.loads((draft / "S02-shot01.json").read_text(encoding="utf-8"))
            self.assertEqual(s02["references"][1]["status"], "preview_pending")
            self.assertEqual(s02["references"][1]["source_job"], "S01")
            self.assertIsNone(s02["references"][1]["file"])

    def test_validate_rejects_placeholder_image_and_missing_review(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            preview = root / "previews/storyboard/bad"
            write_png(preview / "one.png", 1, 1)
            doc = {
                "schema_version": "storyboard-preview/v1",
                "purpose": "preview_only",
                "mode": "drama",
                "project_sha256": sha(root / "project.json"),
                "shots": [{"job": "S01", "shot": 1, "moment": "hero",
                           "image": "previews/storyboard/bad/one.png",
                           "sha256": sha(preview / "one.png")}],
                "pages": [{"file": "previews/storyboard/bad/one.png",
                           "sha256": sha(preview / "one.png"),
                           "shots": ["S01-shot01"]}],
            }
            issues = sp.validate_manifest(root, doc, project=project, require_review=True)
            codes = {i["code"] for i in issues}
            self.assertIn("E_STORYBOARD_PREVIEW_IMAGE", codes)
            self.assertIn("E_STORYBOARD_PREVIEW_COVERAGE", codes)
            self.assertIn("E_STORYBOARD_PREVIEW_NOT_APPROVED", codes)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
    def test_pack_and_approve_bind_current_project(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            draft = root / "previews/storyboard/draft01"
            renders = root / "previews/storyboard/render01"
            out = root / "previews/storyboard/pack01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            for name, packet in rows:
                stem = name.replace(".json", "")
                child = renders / stem
                child.mkdir(parents=True, exist_ok=True)
                (child / "source.json").write_text(json.dumps(packet, ensure_ascii=False), encoding="utf-8")
                image = child / "still.png"
                write_png(image, 256, 256, (40 + len(stem), 80, 120))
                substitutions = []
                for ref in packet["references"]:
                    if ref.get("status") == "preview_pending":
                        standin = renders / "S01-shot02/still.png"
                        substitutions.append({"slot": ref["slot"], "source_job": ref["source_job"],
                                              "capture": ref.get("capture"),
                                              "file": standin.relative_to(root).as_posix(),
                                              "sha256": sha(standin), "purpose": "preview_only_runtime_standin"})
                (child / "preview-run.json").write_text(json.dumps({
                    "purpose": "preview_only", "seed": 336, "aspect_ratio": "9:16",
                    "workflow_sha256": "0" * 64, "image_prompt_sha256": "0" * 64,
                    "runtime_preview_substitutions": substitutions,
                    "images": [{"file": "still.png", "sha256": sha(image)}],
                }), encoding="utf-8")
            pack_path = sp.pack(root, project, draft, renders, out)
            doc = json.loads(pack_path.read_text(encoding="utf-8"))
            self.assertEqual([s["job"] + "-" + str(s["shot"]) for s in doc["shots"]],
                             ["S01-1", "S01-2", "S02-1"])
            self.assertEqual(len(doc["pages"]), 1)
            self.assertEqual(sorted(p.name for p in out.iterdir()),
                             ["pack.json", "storyboard-01.png"])
            self.assertEqual(sp.approved_errors(root)[0]["code"], "E_STORYBOARD_PREVIEW_MISSING")
            target = sp.approve(root, pack_path, "director", "checked faces, costumes, props, framing across all shots")
            self.assertEqual(target, root / "task/storyboard-preview.json")
            self.assertEqual(sp.approved_errors(root), [])
            (root / "project.json").write_text((root / "project.json").read_text(encoding="utf-8") + "\n",
                                               encoding="utf-8")
            self.assertIn("E_STORYBOARD_PREVIEW_STALE",
                          {i["code"] for i in sp.approved_errors(root)})


    def test_registered_image_adapter_and_purpose_sizes(self):
        backend = iea.resolve_backend({"engines": {"image_source_engine": "qwen2.1"}})
        self.assertEqual(backend["engine"], "qwen")
        self.assertEqual(backend["implementation_id"], "impl.image_generation.qwen")
        self.assertEqual(backend["adapter"], "qwen_comfy_cli")
        # Future project declaring Tela resolves through registration, never silently Qwen.
        with self.assertRaisesRegex(ValueError, "not registered|not ready"):
            iea.resolve_backend({"engines": {"image_source_engine": "tela"}})
        self.assertEqual(asset_canvas.purpose_size({"asset_role": "scene"}), (2560, 1440))
        self.assertEqual(asset_canvas.purpose_size({"asset_role": "background"}), (2560, 1440))
        self.assertEqual(asset_canvas.purpose_size({"asset_role": "character"}), (1440, 1440))
        self.assertEqual(asset_canvas.purpose_size({"asset_role": "face"}), (1440, 1440))
        self.assertIsNone(asset_canvas.purpose_size({"asset_role": "character", "aspect_ratio": "9:16"}))
        self.assertIsNone(asset_canvas.purpose_size({"asset_role": "shot_entry", "aspect_ratio": "9:16"}))


if __name__ == "__main__":
    unittest.main()