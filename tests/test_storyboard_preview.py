import hashlib
import importlib.util
import json
import shutil
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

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


class LocalImagePolicyTests(unittest.TestCase):
    def test_preview_stage_auto_packs_registers_and_recovers_without_user(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            project["scenes"].pop()
            (root / "project.json").write_text(json.dumps(project), encoding="utf-8")
            calls = []

            def backend(spec, *, out_dir, **kwargs):
                calls.append(1)
                write_png(Path(out_dir) / "still.png", 256, 256, (30, 40 + len(calls), 90))

            with mock.patch.object(sp.iea, "render_preview", side_effect=backend):
                result = sp.preview_stage(root, project, source="still", execute=True)
                self.assertEqual(result["action"], "WRITE_STILL_PROMPTS")
                self.assertEqual(len(result["missing"]), 2)
                for name in result["missing"]:
                    (Path(result["draft"]) / name).write_text("Keep <image1> scene and <image2> hero.", encoding="utf8")
                self.assertEqual(sp.preview_stage(root, project, source="still")["action"], "AWAIT_IMAGE_AUTHORIZATION")
                self.assertFalse(calls)
                limited = sp.preview_stage(root, project, source="still", execute=True, max_new=1)
                self.assertEqual(limited["action"], "CHECK_IMAGE_BUDGET")
                self.assertFalse(calls)
                done = sp.preview_stage(root, project, source="still", execute=True, max_new=2)
                self.assertEqual(done["action"], "READY")
                self.assertEqual(done["new_candidates"], 2)
                self.assertEqual(sp.preview_stage(root, project, source="still")["new_candidates_upper"], 0)
                self.assertEqual(done["pack"], sp.preview_stage(root, project, source="still", execute=True)["pack"])
                self.assertNotEqual(done["pack"], sp.preview_stage(root, project, source="still", execute=True, per_page=1)["pack"])
                self.assertEqual(len(calls), 2)
                receipt = json.loads((root / sp.APPROVED_PATH).read_text(encoding="utf-8"))
                self.assertEqual(receipt["validation"]["status"], "PASS")
                self.assertEqual(receipt["validation"]["kind"], "machine_check")
                self.assertNotIn("review", receipt)
                self.assertEqual(sp.approved_errors(root), [])
                # Auto-recovery: deleting the gate receipt is repaired from the valid existing pack,
                # without any new image generation and without fabricating a review record.
                (root / sp.APPROVED_PATH).unlink()
                recovered = sp.preview_stage(root, project, source="still", execute=True, per_page=1)
                self.assertEqual(recovered["action"], "READY")
                self.assertEqual(len(calls), 2)
                receipt = json.loads((root / sp.APPROVED_PATH).read_text(encoding="utf-8"))
                self.assertEqual(receipt["validation"]["status"], "PASS")
                self.assertNotIn("review", receipt)
                self.assertEqual(sp.approved_errors(root), [])
                receipt_path = root / sp.APPROVED_PATH
                original_receipt = receipt_path.read_text(encoding="utf-8")
                for bad_validation, code in (
                    ({"status": "PASS", "project_sha256": receipt["project_sha256"]},
                     "E_STORYBOARD_PREVIEW_NOT_REGISTERED"),
                    ({"status": "PASS", "kind": "machine_check"}, "E_STORYBOARD_PREVIEW_STALE"),
                ):
                    bad = json.loads(original_receipt)
                    bad["validation"] = bad_validation
                    receipt_path.write_text(json.dumps(bad), encoding="utf-8")
                    self.assertIn(code, [i["code"] for i in sp.approved_errors(root)])
                receipt_path.write_text(original_receipt, encoding="utf-8")
                project["scenes"][0]["prompt"] = project["scenes"][0]["prompt"].replace("turns", "waves")
                changed = sp.preview_stage(root, project, source="still")
                self.assertIn("S01-shot02.txt", changed["missing"])
                self.assertEqual(len(calls), 2)

    def test_no_forced_dialog_or_waiting_gate_in_storyboard_preview(self):
        import inspect
        source = inspect.getsource(sp)
        self.assertFalse(hasattr(sp, "_confirm_review"))
        self.assertNotIn("MessageBox", source)
        self.assertNotIn("AWAIT_USER_REVIEW", source)
        self.assertNotIn("ctypes.windll", source)

    def test_independent_stills_overlap_with_static_execution_check(self):
        import threading
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            project["scenes"].pop()
            (root / "project.json").write_text(json.dumps(project), encoding="utf-8")
            (root / "task/capability-execution-receipt.json").write_text("{}")
            draft = sp.preview_stage(root, project, source="still")
            for name in draft["missing"]:
                (Path(draft["draft"]) / name).write_text("Keep <image1> scene and <image2> hero.")
            barrier = threading.Barrier(3, timeout=5)
            def backend(spec, *, out_dir, **kwargs):
                barrier.wait()
                write_png(Path(out_dir) / "still.png", 256, 256)
            def inspect(*args, **kwargs):
                barrier.wait()
                return []
            with mock.patch.object(sp.iea, "render_preview", side_effect=backend), \
                    mock.patch("gate.capability_gate", side_effect=inspect):
                # Explicitly opt into two submissions: this test proves overlap with the static check.
                result = sp.preview_stage(root, project, source="still", execute=True, workers=2)
            self.assertEqual(result["new_candidates"], 2)
            self.assertEqual(result["execution_inputs"]["status"], "PASS")
            self.assertFalse(result["execution_inputs"]["full_preflight"])
            self.assertEqual([s["shot"] for s in sp.read_json(Path(result["pack"]))["shots"]], [1,2])

    def test_release_only_idle_local_queue(self):
        import io
        base = "http://127.0.0.1:8188"
        with mock.patch("local_image.open_local", return_value=io.BytesIO(b'{"queue_running":[1]}')) as call:
            self.assertIn("SKIPPED", sp._release_idle_preview(base))
            self.assertEqual(call.call_count, 1)
        idle = io.BytesIO(b'{"queue_running":[],"queue_pending":[]}')
        with mock.patch("local_image.open_local", side_effect=[idle, io.BytesIO()]) as call:
            self.assertIn("REQUESTED", sp._release_idle_preview(base))
            self.assertEqual(call.call_args[0][0].full_url, base + "/free")

    def test_shared_runtime_release_requires_board_files_in_this_project(self):
        import io
        import resource_runtime as rt
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            still = root / "previews/storyboard/production/renders/A-shot01/x.png"
            still.parent.mkdir(parents=True)
            still.write_bytes(b"x")
            (root / "task").mkdir(parents=True, exist_ok=True)
            (root / rt.PREVIEW_BOARD_REL).write_text(json.dumps({
                "review": {"status": "PASS"},
                "shots": [{"image": "previews/storyboard/production/renders/A-shot01/x.png"}]}), encoding="utf-8")
            history = {"1": {"outputs": {"9": {"images": [{"filename": "x.png"}]}}}}
            queue = {"queue_running": [], "queue_pending": []}
            calls = [io.BytesIO(json.dumps(history).encode()), io.BytesIO(json.dumps(queue).encode()), io.BytesIO()]
            with mock.patch("local_image.open_local", side_effect=calls) as call:
                self.assertEqual(rt.release_approved_preview(root, "http://127.0.0.1:8188"),
                                 "REQUESTED_CHECK_VRAM_BEFORE_VIDEO")
                self.assertEqual(call.call_args[0][0].full_url, "http://127.0.0.1:8188/free")
            # Same file name from another project cannot claim ownership once this project's still is gone.
            still.unlink()
            with mock.patch("local_image.open_local", side_effect=AssertionError("worker must not be contacted")):
                self.assertEqual(rt.release_approved_preview(root, "http://127.0.0.1:8188"), "SKIPPED_NO_APPROVAL")

    def test_offline_image_export_retains_text_and_seed_without_generation(self):
        import gen_image
        with tempfile.TemporaryDirectory() as tmp, mock.patch("gen_image.upload_image") as upload:
            target = Path(tmp) / "workflow.json"
            source = Path(tmp) / "prompt.txt"
            prompt = "同一位成年舞者，首帧双臂已经张开，马路在画面左侧"
            source.write_text(prompt, encoding="utf-8-sig")
            args = ["--export-txt2img", "--out", str(target), "--seed", "23",
                    "--asset-role", "shot_entry", "--aspect-ratio", "9:16 (Portrait Widescreen)"]
            for opt in (["--prompt", prompt], ["--prompt-file", str(source)], []):
                self.assertEqual(gen_image.main(args + opt), 0)
                graph = json.loads(target.read_text(encoding="utf8"))
                self.assertEqual(graph[gen_image.NODE_ENCODER]["inputs"]["prompt"], prompt if opt else "")
                self.assertEqual(graph[gen_image.NODE_SEED]["inputs"]["seed"], 23)
            with self.assertRaises(SystemExit):
                gen_image.main(args + ["--image", "missing.png"])
            upload.assert_not_called()

    def test_no_remote_image_service_or_adapter(self):
        import local_image
        import gen_image
        for url in ("https://example.org", "http://127.0.0.1@example.org", "http://192.168.0.2:8188",
                    "file:///x", "http://localhost.example.org", "http://[::ffff:127.0.0.1]/"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                local_image.open_local(url, timeout=1)
        with self.assertRaises(ValueError):
            gen_image.upload_image("https://example.org", Path("missing.png"))
        with mock.patch.object(iea.subprocess, "run") as run:
            opts = dict(prompt_file=Path("p"), out_dir=Path("."), references=[], seed=1, aspect_ratio="1:1")
            with self.assertRaises(ValueError):
                iea.render_preview(iea.resolve_backend(requested="qwen"), base="https://example.org", **opts)
            with self.assertRaises(ValueError):
                iea.render_preview({"path": "other.py", "adapter": "request_json_cli"}, **opts)
            run.assert_not_called()
        with self.assertRaises(ValueError):
            local_image.check_graph({"1": {"class_type": "CloudImageAPI"}})
        local_image.check_graph({"1": {"class_type": "TelaImage"}}, tela=True)
        self.assertEqual(local_image.local_url("http://localhost:8188"), "http://127.0.0.1:8188")
        self.assertEqual(local_image.local_url("http://[::1]:8188"), "http://[::1]:8188")

    def test_loopback_no_proxy_or_redirect(self):
        import local_image
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from threading import Thread
        calls = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_GET(self):
                calls.append(self.path)
                self.send_response(302 if self.path == "/redirect" else 200)
                self.send_header("Location", "/never")
                self.end_headers()
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            t = Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                with mock.patch.dict("os.environ", {"http_proxy": "http://127.0.0.1:1", "no_proxy": ""}):
                    url = "http://localhost:" + str(server.server_port)
                    with local_image.open_local(url + "/ok", timeout=2) as response:
                        self.assertEqual(response.status, 200)
                    with self.assertRaises(ValueError):
                        local_image.open_local(url + "/redirect", timeout=2)
                self.assertEqual(calls, ["/ok", "/redirect"])
            finally:
                server.shutdown()
                t.join()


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

    def test_validate_rejects_placeholder_image_and_missing_registration(self):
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
            self.assertIn("E_STORYBOARD_PREVIEW_NOT_REGISTERED", codes)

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
            # Machine checks auto-register the gate receipt without human confirmation.
            self.assertEqual(sp.approved_errors(root), [])
            receipt = json.loads((root / sp.APPROVED_PATH).read_text(encoding="utf-8"))
            self.assertEqual(receipt["validation"]["status"], "PASS")
            self.assertEqual(receipt["validation"]["kind"], "machine_check")
            self.assertNotIn("review", receipt)
            self.assertEqual(receipt["source_pack"]["sha256"], sha(pack_path))
            with self.assertRaisesRegex(ValueError, "ai-image-authorization"):
                sp.approve(root, pack_path, "ai", "review")
            # Optional review recording never prompts and never changes the machine gate.
            target = sp.approve(root, pack_path, "user", "checked faces, costumes, props, framing across all shots")
            # Windows TEMP may use an 8.3 alias. approve() resolves the project root.
            self.assertEqual(target, root.resolve() / "task/storyboard-preview.json")
            self.assertEqual(sp.approved_errors(root), [])
            receipt = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(receipt["review"]["reviewer"], "user")
            self.assertNotIn("confirmation", receipt["review"])
            (root / "project.json").write_text((root / "project.json").read_text(encoding="utf-8") + "\n",
                                               encoding="utf-8")
            self.assertIn("E_STORYBOARD_PREVIEW_STALE",
                          {i["code"] for i in sp.approved_errors(root)})


    def test_dance_storyboard_shot_timeline_is_preview_source_of_truth(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            project["mode"] = "dance"
            project["scenes"] = project["scenes"][:1]
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
            (root / "task/storyboard.json").write_text(json.dumps({
                "schema": "storyboard/v1",
                "segments": [{"id": "S01", "shots": [
                    {"id": "S01-SH01", "start": 0.0, "end": 1.0, "visual_goal": "enter"},
                    {"id": "S01-SH02", "start": 1.0, "end": 2.0, "visual_goal": "turn"},
                    {"id": "S01-SH03", "start": 2.0, "end": 3.0, "visual_goal": "whip pan"},
                ]}],
            }, ensure_ascii=False), encoding="utf-8")
            # project.json prompt only has two [Shot N] blocks; storyboard owns the third shot.
            expected = sp.expected_items(project, root=root)
            self.assertEqual([(r["job"], r["shot"]) for r in expected],
                             [("S01", 1), ("S01", 2), ("S01", 3)])
            draft = root / "previews/storyboard/draft01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            self.assertEqual([name for name, _ in rows],
                             ["S01-shot01.json", "S01-shot02.json", "S01-shot03.json"])
            packet3 = json.loads((draft / "S01-shot03.json").read_text(encoding="utf-8"))
            self.assertEqual(packet3["shot_source"]["director_shot_id"], "S01-SH03")
            self.assertIn("whip pan", packet3["shot_source"]["source"])
            self.assertTrue(packet3["content_fingerprint"].startswith("sha256:"))
            # Legacy projects without storyboard.json still read [Shot N] from the prompt.
            (root / "task/storyboard.json").unlink()
            self.assertEqual(len(sp.expected_items(project, root=root)), 2)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow dependency")
    def test_approve_registers_declared_keyframe_shots_as_assets_and_soft_refs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            project["mode"] = "dance"
            project["scenes"] = project["scenes"][:1]
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            (root / "task/art-direction.json").write_text(json.dumps({
                "style_brief": "test style",
                "previsualization": {"policy": "keyframe_only", "reason": "keyframe upgrade",
                                     "keyframe_shots": ["S01-SH02"],
                                     "pose_reference_shots": ["S01-SH02"]},
            }, ensure_ascii=False), encoding="utf-8")
            (root / "task/storyboard.json").write_text(json.dumps({"segments": [{
                "id": "S01", "shots": [{"id": "S01-SH01"}, {"id": "S01-SH02", "shot_id": "SHOT-01-B"}],
            }]}, ensure_ascii=False), encoding="utf-8")
            draft = root / "previews/storyboard/draft01"
            renders = root / "previews/storyboard/render01"
            out = root / "previews/storyboard/pack01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            self.assertEqual([name for name, _ in rows], ["S01-shot01.json", "S01-shot02.json"])
            for name, packet in rows:
                stem = name.replace(".json", "")
                child = renders / stem
                child.mkdir(parents=True, exist_ok=True)
                (child / "source.json").write_text(json.dumps(packet, ensure_ascii=False), encoding="utf-8")
                image = child / "still.png"
                write_png(image, 256, 256, (40 + len(stem), 80, 120))
                (child / "preview-run.json").write_text(json.dumps({
                    "purpose": "preview_only", "seed": 336, "aspect_ratio": "9:16",
                    "workflow_sha256": "0" * 64, "image_prompt_sha256": "0" * 64,
                    "runtime_preview_substitutions": [],
                    "images": [{"file": "still.png", "sha256": sha(image)}],
                }), encoding="utf-8")
            pack_path = sp.pack(root, project, draft, renders, out)
            target = sp.approve(root, pack_path, "user", "checked keyframe stills and framing")
            doc = json.loads(target.read_text(encoding="utf-8"))
            bindings = doc.get("keyframe_bindings") or []
            self.assertEqual(len(bindings), 1)
            self.assertEqual(bindings[0]["shot_id"], "S01-SH02")
            self.assertEqual(bindings[0]["shot"], 2)
            self.assertEqual(bindings[0]["scope"], "job:S01")
            asset_id = bindings[0]["asset_id"]
            manifest = json.loads((root / "assets/manifest.json").read_text(encoding="utf-8"))
            asset = next(a for a in manifest["assets"] if a["asset_id"] == asset_id)
            self.assertEqual(asset["kind"], "storyboard_keyframe")
            refmap = json.loads((root / "task/reference-map.json").read_text(encoding="utf-8"))
            row = next(a for a in refmap["assets"] if a["asset_id"] == asset_id)
            self.assertEqual(row["role"], "pose_structure")
            self.assertEqual(row["effective_scope"], ["job:S01"])
            self.assertTrue(row["label"].startswith("<Picture "))
            self.assertEqual(sp.approved_errors(root), [])
            # Removing the reference binding must block delivery instead of silently passing.
            refmap["assets"] = [a for a in refmap["assets"] if a.get("asset_id") != asset_id]
            (root / "task/reference-map.json").write_text(json.dumps(refmap, ensure_ascii=False), encoding="utf-8")
            self.assertIn("E_STORYBOARD_KEYFRAME_UNBOUND", {i["code"] for i in sp.approved_errors(root)})

    def test_render_pending_standin_exact_exit_and_rejects_tamper_missing_escape(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            draft = root / "previews/storyboard/draft01"
            rows = sp.prepare(root, project, draft, None, "all", "exit")
            prompts = root / "previews/storyboard/draft01"
            for row in rows:
                (prompts / (row[0].replace(".json", ".txt"))).write_text(
                    "Keep the scene and the hero identity as in <image1> and <image2>.", encoding="utf-8")
            calls = []

            def fake_backend(spec, *, prompt_file, out_dir, references, seed, aspect_ratio,
                             workflow_out=None, base=None):
                calls.append([(r.get("slot"), Path(r["file"]).name) for r in references])
                write_png(Path(out_dir) / "still.png", 256, 256, (50 + len(calls), 80, 120))

            with mock.patch.object(sp.iea, "render_preview", side_effect=fake_backend):
                renders = root / "previews/storyboard/render01"
                first = sp.render(root, project, draft / "S01-shot02.json",
                                  prompts / "S01-shot02.txt", renders / "S01-shot02", seed=336)
                self.assertEqual(first, None)
                run1 = json.loads((renders / "S01-shot02/preview-run.json").read_text(encoding="utf-8"))
                self.assertEqual(run1["selected_candidate"]["policy"], "single_output")
                standin = renders / "S01-shot02/still.png"
                second = sp.render(root, project, draft / "S02-shot01.json",
                                   prompts / "S02-shot01.txt", renders / "S02-shot01", seed=336,
                                   runtime_preview={"S01": standin})
                run2 = json.loads((renders / "S02-shot01/preview-run.json").read_text(encoding="utf-8"))
                sub = run2["runtime_preview_substitutions"][0]
                self.assertFalse(sub["approximate"])
                self.assertEqual(sub["upstream_moment"], "exit")
                self.assertEqual(sub["sha256"], sha(standin))
                # tampered upstream image no longer matches its receipt
                write_png(standin, 256, 256, (200, 10, 10))
                with self.assertRaisesRegex(ValueError, "hash does not match"):
                    sp.render(root, project, draft / "S02-shot01.json", prompts / "S02-shot01.txt",
                              renders / "S02-shot01-b", seed=336, runtime_preview={"S01": standin})
                # stand-in outside previews/storyboard
                with self.assertRaisesRegex(ValueError, "under previews/storyboard"):
                    sp.render(root, project, draft / "S02-shot01.json", prompts / "S02-shot01.txt",
                              renders / "S02-shot01-c", seed=336,
                              runtime_preview={"S01": root / "assets/hero.png"})
                # missing upstream receipt
                loose = root / "previews/storyboard/loose/still.png"
                write_png(loose, 256, 256, (10, 100, 10))
                with self.assertRaisesRegex(ValueError, "no upstream preview receipt"):
                    sp.render(root, project, draft / "S02-shot01.json", prompts / "S02-shot01.txt",
                              renders / "S02-shot01-d", seed=336, runtime_preview={"S01": loose})

    def test_render_all_does_not_promote_hero_to_start_end_without_authorization(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            draft = root / "previews/storyboard/draft01"
            sp.prepare(root, project, draft, None, "all", "hero")
            for name in ("S01-shot01", "S01-shot02", "S02-shot01"):
                (draft / f"{name}.txt").write_text("Keep <image1> scene and <image2> hero.", encoding="utf-8")
            calls = []

            def fake_backend(spec, *, prompt_file, out_dir, references, seed, aspect_ratio,
                             workflow_out=None, base=None):
                calls.append(1)
                write_png(Path(out_dir) / "still.png", 256, 256, (30, 40 + len(calls), 90))

            with mock.patch.object(sp.iea, "render_preview", side_effect=fake_backend):
                with self.assertRaises(ValueError):
                    sp.render_all(root, project, draft, root / "previews/storyboard/render01")
                project["storyboard_preview"] = {"allow_approximate_runtime_standin": True}
                imgs = sp.render_all(root, project, draft, root / "previews/storyboard/render02")
                self.assertEqual(len(imgs), 3)
                run = json.loads((root / "previews/storyboard/render02/S02-shot01/preview-run.json")
                                 .read_text(encoding="utf-8"))
                sub = run["runtime_preview_substitutions"][0]
                self.assertTrue(sub["approximate"])
                self.assertEqual(sub["upstream_moment"], "hero")

    def test_preview_stage_auto_plans_runtime_exit_before_prompt_authoring(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            first = sp.preview_stage(root, project, source="still")
            self.assertEqual(first["action"], "WRITE_STILL_PROMPTS")
            self.assertEqual(first["moment_plan"]["S01-shot01"], ["hero"])
            self.assertEqual(first["moment_plan"]["S01-shot02"], ["exit"])
            self.assertEqual(first["moment_plan"]["S02-shot01"], ["hero"])
            draft = Path(first["draft"])
            self.assertEqual(json.loads((draft / "S01-shot02.json").read_text(
                encoding="utf-8"))["moment"], "exit")
            s02 = json.loads((draft / "S02-shot01.json").read_text(encoding="utf-8"))
            self.assertEqual(s02["references"][-1]["status"], "preview_pending")
            for name in first["missing"]:
                (draft / name).write_text(
                    "Keep <image1> and <image2> from the references.", encoding="utf-8")
            calls = []

            def fake_backend(spec, *, out_dir, **kwargs):
                calls.append(1)
                write_png(Path(out_dir) / "still.png", 256, 256, (30, 50, 90))

            with mock.patch.object(sp.iea, "render_preview", side_effect=fake_backend):
                done = sp.preview_stage(root, project, source="still", execute=True)
            self.assertEqual(done["action"], "READY")
            self.assertEqual(len(calls), 3)
            run = json.loads((root / "previews/storyboard/production/renders/S02-shot01/"
                              "preview-run.json").read_text(encoding="utf-8"))
            sub = run["runtime_preview_substitutions"][0]
            self.assertFalse(sub["approximate"])
            self.assertEqual(sub["upstream_moment"], "exit")

    def test_plan_preview_project_reads_runtime_refs_before_build(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plan_file = root / "task/drama/drama-plan.json"
            plan_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / "examples/drama/drama-plan.example.json", plan_file)
            (root / "task/reference-map.json").write_text(json.dumps({
                "references": [], "assets": [],
                "per_segment": {
                    "S02": {"inherit_from": None, "runtime_refs": [{
                        "source_job": "S01", "capture": {"mode": "end"},
                        "authority": ["body_pose"], "inherit_camera": False,
                        "required": True, "picture_label": "<Picture 1>"}]},
                    "S03": {"inherit_from": None, "runtime_refs": [{
                        "source_job": "S02", "capture": {"mode": "end"},
                        "authority": ["body_pose"], "inherit_camera": False,
                        "required": True, "picture_label": "<Picture 1>"}]},
                },
            }, ensure_ascii=False), encoding="utf-8")
            project = sp.plan_preview_project(root)
            scenes = {s["id"]: s for s in project["scenes"]}
            self.assertEqual(scenes["S01"].get("runtime_refs") or [], [])
            self.assertEqual(scenes["S02"]["runtime_refs"][0]["source_job"], "S01")
            refs = sp.ref_paths(root, project, scenes["S02"])
            self.assertEqual(refs[0]["status"], "preview_pending")
            self.assertEqual(refs[0]["source_job"], "S01")
            plan = sp.preview_moment_plan(root, project)
            self.assertEqual(plan, {"S01-shot01": ["exit"], "S02-shot01": ["exit"],
                                    "S03-shot01": ["hero"]})

    def test_render_candidate_selection_and_native_frame_input(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            write_png(root / "assets/entry.png", 256, 256, (90, 90, 20))
            project["scenes"][0]["first_frame"] = "assets/entry.png"
            (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            draft = root / "previews/storyboard/draft01"
            sp.prepare(root, project, draft, ["S01"], "1", "hero")
            packet = json.loads((draft / "S01-shot01.json").read_text(encoding="utf-8"))
            self.assertTrue(packet["native_frames"]["first_frame"]["model_input"] == "appended_reference")
            prompt = draft / "S01-shot01.txt"
            prompt.write_text("Keep <image1>, <image2>, and <image3> (native entry frame).", encoding="utf-8")
            seen = []

            def fake_backend(spec, *, prompt_file, out_dir, references, seed, aspect_ratio,
                             workflow_out=None, base=None):
                seen.append([r.get("slot") for r in references])
                write_png(Path(out_dir) / "a.png", 256, 256, (1, 2, 3))
                write_png(Path(out_dir) / "b.png", 256, 256, (4, 5, 6))

            with mock.patch.object(sp.iea, "render_preview", side_effect=fake_backend):
                with self.assertRaisesRegex(ValueError, "select one explicitly"):
                    sp.render(root, project, draft / "S01-shot01.json", prompt,
                              root / "previews/storyboard/render01", seed=336)
                sp.render(root, project, draft / "S01-shot01.json", prompt,
                          root / "previews/storyboard/render02", seed=336, selected_candidate=2)
            self.assertEqual(seen[-1], [1, 2, "native_first_frame"])
            run = json.loads((root / "previews/storyboard/render02/preview-run.json").read_text(encoding="utf-8"))
            self.assertEqual(run["selected_candidate"]["file"], "b.png")
            self.assertEqual(run["selected_candidate"]["policy"], "explicit_index")
            self.assertEqual(len(run["images"]), 2)
            self.assertEqual(run["native_frame_inputs"][0]["input_role"], "native_first_frame")
            self.assertEqual(run["native_frame_inputs"][0]["input_index"], 3)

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
        self.assertEqual(asset_canvas.purpose_size({"asset_role": "character_sheet"}), (2560, 1440))
        self.assertEqual(asset_canvas.purpose_size({"asset_role": "character_design"}), (2560, 1440))
        self.assertEqual(asset_canvas.purpose_size({"asset_role": "turnaround"}), (2560, 1440))
        self.assertIsNone(asset_canvas.purpose_size({"asset_role": "character_sheet", "aspect_ratio": "9:16"}))
        self.assertIsNone(asset_canvas.purpose_size({"asset_role": "character", "aspect_ratio": "9:16"}))
        self.assertIsNone(asset_canvas.purpose_size({"asset_role": "shot_entry", "aspect_ratio": "9:16"}))
        # Aligned defaults for every declared role (prop / CG / galgame anchors).
        self.assertEqual(asset_canvas.purpose_size({"asset_role": "prop"}), (1440, 1440))
        self.assertEqual(asset_canvas.purpose_size({"kind": "prop"}), (1440, 1440))
        self.assertIsNone(asset_canvas.purpose_size({"asset_role": "prop", "aspect_ratio": "16:9 (Widescreen)"}))
        self.assertEqual(asset_canvas.purpose_size({"asset_role": "cg"}), (2560, 1440))
        self.assertEqual(asset_canvas.purpose_size({"asset_role": "character_anchor"}), (1440, 1440))
        self.assertEqual(asset_canvas.purpose_size({"asset_role": "scene"}), (2560, 1440))
        self.assertIsNone(asset_canvas.purpose_size({"asset_role": "scene_anchor", "aspect_ratio": "4:3"}))


class StillDesignContextTests(unittest.TestCase):
    """Director-authored still intent (facts / composition / narrative) reaches the preview packet."""

    @staticmethod
    def _plan():
        return {
            "directorial_thesis": {
                "audience_experience": "从优雅日常滑入不安",
                "dramatic_focus": "她在旋转中第一次感到世界不对",
                "visual_principle": "秩序与错误细节并置",
                "visual_motif": "圆环：满月 → 裙摆弧线 → 瞳孔 → 空椅",
            },
            "scenes": [{
                "scene_id": "SC01",
                "art_direction": {"color": "冷窗光为主，高潮加入暖金轮廓光"},
                "shots": [
                    {"shot_id": "SH01", "audience_purpose": "建立书房与人物",
                     "composition": {"shot_size": "wide", "visual_hierarchy": "窗边人物 > 桌面花"}},
                    {"shot_id": "SH02", "audience_purpose": "旋裙 Hero，情绪到达峰值",
                     "cut_in_reason": "建立之后进入动作", "cut_out_reason": "高潮后切开",
                     "composition": {"shot_size": "medium", "visual_hierarchy": "裙摆弧线 > 脸"},
                     "still_design": {
                         "facts": "金色长发、深蓝长裙，站在窗与书桌之间，裙摆刚展开",
                         "composition": "人物偏右，窗光勾出轮廓，裙摆弧线呼应拱窗，脸在视觉中心",
                         "narrative": "承接建立镜头，第一拍母题由月轮转为裙摆弧线，为结尾空椅埋伏笔",
                         "motif": "裙摆圆弧呼应拱窗",
                     }},
                    {"shot_id": "SH03", "audience_purpose": "空椅收束",
                     "composition": {"shot_size": "medium", "visual_hierarchy": "空椅 > 窗外"}},
                ],
                "jobs": [{"job_id": "S01", "shot_refs": ["SH01", "SH02", "SH03"],
                          "scene_time_range": [0, 9], "duration_seconds": 9}],
            }],
        }

    def test_drama_packet_carries_still_design_motif_and_neighbours(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            (root / "task/drama").mkdir(parents=True, exist_ok=True)
            (root / "task/drama/drama-plan.json").write_text(
                json.dumps(self._plan(), ensure_ascii=False), encoding="utf-8")
            scene = project["scenes"][0]
            pkt = sp.packet(root, project, scene, 2, "hero")
            ctx = pkt["director_still_context"]
            self.assertEqual(ctx["shot_id"], "SH02")
            self.assertEqual(ctx["still_design"]["composition"], self._plan()["scenes"][0]["shots"][1]["still_design"]["composition"])
            self.assertIn("圆环", ctx["visual_motif"])
            self.assertIn("冷窗光", ctx["scene_art_direction"]["color"])
            self.assertEqual(ctx["previous_shot"]["shot_id"], "SH01")
            self.assertEqual(ctx["next_shot"]["shot_id"], "SH03")
            self.assertEqual(ctx["edit"]["cut_out_reason"], "高潮后切开")
            for marker in ("FACT CONSISTENCY", "CAMERA COMPOSITION", "CINEMATIC NARRATIVE", "director_still_context"):
                self.assertIn(marker, pkt["instruction"])
            # Shot 1 has no still_design: context still carries motif + next shot, never invents still_design.
            pkt1 = sp.packet(root, project, scene, 1, "hero")
            ctx1 = pkt1["director_still_context"]
            self.assertEqual(ctx1["shot_id"], "SH01")
            self.assertNotIn("still_design", ctx1)
            self.assertEqual(ctx1["next_shot"]["shot_id"], "SH02")
            self.assertNotIn("previous_shot", ctx1)

    def test_still_design_change_invalidates_director_fingerprint(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            (root / "task/drama").mkdir(parents=True, exist_ok=True)
            plan_file = root / "task/drama/drama-plan.json"
            plan = self._plan()
            plan_file.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            scene = project["scenes"][0]
            before = sp.content_fingerprint(root, project, scene, 2, "hero")
            plan["scenes"][0]["shots"][1]["still_design"]["composition"] = "人物偏左，留出右侧负空间，裙摆弧线指向空椅方向"
            plan_file.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            after = sp.content_fingerprint(root, project, scene, 2, "hero")
            self.assertNotEqual(before, after)

    def test_dance_storyboard_still_design_and_motif_context(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "task").mkdir(parents=True, exist_ok=True)
            (root / "task/storyboard.json").write_text(json.dumps({
                "segments": [{"id": "S01", "shots": [
                    {"shot_id": "D01", "visual_goal": "旋转蓄势", "size": "full",
                     "still_design": {"facts": "白裙舞者，单脚支撑",
                                      "composition": "环形楼梯框住人物，裙摆弧线延续阶梯曲线",
                                      "narrative": "母题首次出现，为下一段旋转蓄势"}},
                    {"shot_id": "D02", "visual_goal": "旋裙 Hero", "size": "medium"},
                ]}],
            }, ensure_ascii=False), encoding="utf-8")
            (root / "task/art-direction.json").write_text(json.dumps({
                "visual_motif": "圆弧：裙摆、旋转、环形建筑",
                "motifs": [{"name": "圆弧", "returns_at": "旋裙 Hero / 终镜", "variation": "由建筑到身体再到空场"}],
            }, ensure_ascii=False), encoding="utf-8")
            ctx = sp._still_context(root, {"mode": "dance"}, {"id": "S01"}, 1)
            self.assertEqual(ctx["source"], "task/storyboard.json")
            self.assertEqual(ctx["shot_id"], "D01")
            self.assertEqual(ctx["still_design"]["facts"], "白裙舞者，单脚支撑")
            self.assertNotIn("motif", ctx["still_design"])
            self.assertIn("圆弧", ctx["visual_motif"])
            self.assertEqual(ctx["motifs"][0]["name"], "圆弧")
            self.assertEqual(ctx["next_shot"]["shot_id"], "D02")
            ctx2 = sp._still_context(root, {"mode": "dance"}, {"id": "S01"}, 2)
            self.assertNotIn("still_design", ctx2)
            self.assertEqual(ctx2["previous_shot"]["shot_id"], "D01")


class RoutePlanContextAndCandidateTests(unittest.TestCase):
    """P0-3/P0-2: route plan context reaches every preview packet; --count candidates stay explicit."""

    def test_dance_transfer_and_galgame_packets_carry_route_plan_and_bind_fingerprint(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            scene = project["scenes"][0]
            # dance: task/storyboard.json segment + shot
            project["mode"] = "dance"
            sb = {"segments": [{"id": "S01", "music_section": "verse", "shots": [
                {"shot_id": "D01", "visual_goal": "旋转蓄势", "size": "full"},
                {"shot_id": "D02", "visual_goal": "旋裙 Hero", "size": "medium"}]}]}
            (root / "task/storyboard.json").write_text(json.dumps(sb, ensure_ascii=False), encoding="utf-8")
            pkt = sp.packet(root, project, scene, 1, "hero")
            self.assertEqual(pkt["director_plan"]["source"], "task/storyboard.json")
            self.assertEqual(pkt["director_plan"]["shot"]["shot_id"], "D01")
            self.assertEqual(pkt["director_plan"]["segment"]["music_section"], "verse")
            fp_before = pkt["content_fingerprint"]
            sb["segments"][0]["shots"][0]["visual_goal"] = "旋转蓄势改为回眸"
            (root / "task/storyboard.json").write_text(json.dumps(sb, ensure_ascii=False), encoding="utf-8")
            self.assertNotEqual(fp_before, sp.content_fingerprint(root, project, scene, 1, "hero"))
            (root / "task/storyboard.json").unlink()

            # motion_transfer: master/transfer-plan.json segment
            project["mode"] = "motion_transfer"
            tp = {"unit": "seconds", "output": {"segments": 1}, "segments": [
                {"id": "S01", "source": "source.mp4", "start": 0, "end": 3.5,
                 "entry_state": "人物左移起势", "exit_state": "收势停在中线"}]}
            (root / "master").mkdir(parents=True, exist_ok=True)
            (root / "master/transfer-plan.json").write_text(json.dumps(tp, ensure_ascii=False), encoding="utf-8")
            pkt = sp.packet(root, project, scene, 1, "hero")
            self.assertEqual(pkt["director_plan"]["source"], "master/transfer-plan.json")
            self.assertEqual(pkt["director_plan"]["segment"]["exit_state"], "收势停在中线")
            self.assertEqual(pkt["director_plan"]["segment_order"], ["S01"])
            fp_before = pkt["content_fingerprint"]
            tp["segments"][0]["exit_state"] = "转身离开"
            (root / "master/transfer-plan.json").write_text(json.dumps(tp, ensure_ascii=False), encoding="utf-8")
            self.assertNotEqual(fp_before, sp.content_fingerprint(root, project, scene, 1, "hero"))

            # galgame: task/galgame/story-master.json scene + location + referenced characters
            project["mode"] = "galgame"
            gm = {"characters": [{"id": "CH01", "name": "沈清鸾"}, {"id": "CH02", "name": "路人"}],
                  "locations": [{"id": "LOC01", "name": "书房", "scene_anchor": "assets/set.png"}],
                  "scenes": [{"id": "S01", "location": "LOC01", "characters": ["CH01"],
                              "purpose": "建立书房日常"}]}
            (root / "task/galgame").mkdir(parents=True, exist_ok=True)
            (root / "task/galgame/story-master.json").write_text(json.dumps(gm, ensure_ascii=False), encoding="utf-8")
            pkt = sp.packet(root, project, scene, 1, "hero")
            self.assertEqual(pkt["director_plan"]["source"], "task/galgame/story-master.json")
            self.assertEqual(pkt["director_plan"]["location"]["name"], "书房")
            self.assertEqual([c["id"] for c in pkt["director_plan"]["characters"]], ["CH01"])
            fp_before = pkt["content_fingerprint"]
            gm["scenes"][0]["purpose"] = "改为深夜对峙"
            (root / "task/galgame/story-master.json").write_text(json.dumps(gm, ensure_ascii=False), encoding="utf-8")
            self.assertNotEqual(fp_before, sp.content_fingerprint(root, project, scene, 1, "hero"))

    def test_render_count_requests_candidates_and_keeps_selection_explicit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            draft = root / "previews/storyboard/draft01"
            sp.prepare(root, project, draft, ["S01"], "1", "hero")
            prompt = draft / "S01-shot01.txt"
            prompt.write_text("Keep <image1> scene and <image2> hero.", encoding="utf-8")
            seen = []

            def fake_backend(spec, *, prompt_file, out_dir, references, seed, aspect_ratio,
                             workflow_out=None, base=None, count=None):
                seen.append(count)
                n = int(count or 1)
                for i in range(n):
                    write_png(Path(out_dir) / f"cand{i + 1}.png", 256, 256, (10 * (i + 1), 60, 120))

            with mock.patch.object(sp.iea, "render_preview", side_effect=fake_backend):
                with self.assertRaisesRegex(ValueError, "select one explicitly"):
                    sp.render(root, project, draft / "S01-shot01.json", prompt,
                              root / "previews/storyboard/render01", seed=336, count=3)
                with self.assertRaisesRegex(ValueError, "--count must be 1..8"):
                    sp.render(root, project, draft / "S01-shot01.json", prompt,
                              root / "previews/storyboard/render01b", seed=336, count=9)
                sp.render(root, project, draft / "S01-shot01.json", prompt,
                          root / "previews/storyboard/render02", seed=336, count=3,
                          selected_candidate=2)
            self.assertEqual(seen[-1], 3)
            run = json.loads((root / "previews/storyboard/render02/preview-run.json").read_text(encoding="utf-8"))
            self.assertEqual(len(run["images"]), 3)
            self.assertEqual(run["selected_candidate"]["file"], "cand2.png")
            self.assertEqual(run["selected_candidate"]["policy"], "explicit_index")

    def test_image_adapter_passes_count_only_when_multiple_candidates(self):
        spec = iea.resolve_backend(requested="qwen")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            calls = []
            with mock.patch.object(iea.subprocess, "run", side_effect=lambda args, check=True: calls.append(args)):
                iea.render_preview(spec, prompt_file=root / "p.txt", out_dir=root / "o1",
                                   references=[], seed=336, aspect_ratio="9:16 (Portrait Widescreen)")
                iea.render_preview(spec, prompt_file=root / "p.txt", out_dir=root / "o2",
                                   references=[], seed=336, aspect_ratio="9:16 (Portrait Widescreen)",
                                   count=4)
            self.assertNotIn("--count", calls[0])
            self.assertIn("--count", calls[1])
            self.assertEqual(calls[1][calls[1].index("--count") + 1], "4")


class PlanFirstStoryboardTests(unittest.TestCase):
    """Storyboard creation is upstream of project.json, H3 prompts and generated videos."""

    def _fake_render(self, root, renders, packet):
        stem = packet["job"] + "-shot%02d" % packet["shot"]
        if packet.get("moment") and packet["moment"].startswith("action:"):
            stem += "-action-" + packet["moment"].split(":", 1)[1]
        child = renders / stem
        child.mkdir(parents=True, exist_ok=True)
        (child / "source.json").write_text(json.dumps(packet, ensure_ascii=False), encoding="utf-8")
        image = child / "still.png"
        write_png(image, 256, 256, (60, 90, 120))
        (child / "preview-run.json").write_text(json.dumps({
            "purpose": "preview_only", "seed": 336, "aspect_ratio": "16:9",
            "workflow_sha256": "0" * 64, "image_prompt_sha256": "0" * 64,
            "runtime_preview_substitutions": [],
            "images": [{"file": "still.png", "sha256": sha(image)}],
        }), encoding="utf-8")

    def _storyboard_root(self, root, *, jobs=False):
        (root / "task").mkdir(parents=True, exist_ok=True)
        (root / "assets/img").mkdir(parents=True, exist_ok=True)
        write_png(root / "assets/img/ref.png", 256, 256, (20, 30, 40))
        segment = {"id": "SEG01", "seconds": 4, "shots": [
            {"id": "SEG01-SH01", "start": 0, "end": 2, "visual_goal": "开场"},
            {"id": "SEG01-SH02", "start": 2, "end": 4, "visual_goal": "收势"}]}
        if jobs:
            segment["jobs"] = [
                {"id": "SEG01-J01", "shots": ["SEG01-SH01"]},
                {"id": "SEG01-J02", "shots": ["SEG01-SH02"]}]
        (root / "task/storyboard.json").write_text(
            json.dumps({"segments": [segment]}, ensure_ascii=False), encoding="utf-8")
        (root / "task/reference-map.json").write_text(json.dumps({
            "references": [{"file": "assets/img/ref.png", "role": ["identity"], "scopes": ["job:SEG01"]}],
            "assets": []}, ensure_ascii=False), encoding="utf-8")
        (root / "task/art-direction.json").write_text(json.dumps({
            "previsualization": {"policy": "keyframe_only", "reason": "plan first visual design"}},
            ensure_ascii=False), encoding="utf-8")

    def test_plan_only_storyboard_runs_without_project_json_or_prompts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._storyboard_root(root)
            self.assertFalse((root / "project.json").exists())
            project = sp.load_preview_project(root)
            self.assertEqual(project["mode"], "dance")
            self.assertTrue(project["_preview_plan_only"])
            self.assertEqual([s["id"] for s in project["scenes"]], ["SEG01"])
            draft = root / "previews/storyboard/draft01"
            renders = root / "previews/storyboard/render01"
            out = root / "previews/storyboard/pack01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            self.assertEqual([name for name, _ in rows], ["SEG01-shot01.json", "SEG01-shot02.json"])
            for _, packet in rows:
                self.assertEqual(len(packet["references"]), 1)
                self.assertTrue(packet["shot_source"]["source"])
                self.assertEqual(packet["prompt_sha256"], hashlib.sha256(b"").hexdigest())
                self._fake_render(root, renders, packet)
            pack_path = sp.pack(root, project, draft, renders, out)
            doc = json.loads(pack_path.read_text(encoding="utf-8"))
            self.assertEqual(doc["source"], "director_plan")
            self.assertEqual(doc["mode"], "dance")
            sp.approve(root, pack_path, "user", "plan only storyboard checked")
            self.assertEqual(sp.approved_errors(root), [])

    def test_plan_only_approval_survives_keyframe_binding_and_build_derivatives(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._storyboard_root(root)
            (root / "task/art-direction.json").write_text(json.dumps({
                "previsualization": {"policy": "keyframe_only", "reason": "plan first",
                                     "keyframe_shots": ["SEG01-SH01"]}},
                ensure_ascii=False), encoding="utf-8")
            project = sp.load_preview_project(root)
            draft = root / "previews/storyboard/draft01"
            renders = root / "previews/storyboard/render01"
            out = root / "previews/storyboard/pack01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            for _, packet in rows:
                self._fake_render(root, renders, packet)
            pack_path = sp.pack(root, project, draft, renders, out)
            sp.approve(root, pack_path, "user", "plan only keyframe approval checked")
            self.assertEqual(sp.keyframe_binding_errors(root), [])
            receipt = json.loads((root / "task/storyboard-preview.json").read_text(encoding="utf-8"))
            self.assertEqual(sp.validate_manifest(root, receipt), [])
            # A later build writes an engineered resolution and unrelated config;
            # neither may invalidate an approved visual storyboard.
            (root / "task/build-config.json").write_text(json.dumps({
                "engine": "tela", "concurrency": 2, "output": {"aspect_ratio": "16:9"}},
                ensure_ascii=False), encoding="utf-8")
            (root / "task/reference-resolution.json").write_text(json.dumps({
                "references": [{"file": "assets/img/ref.png", "slots": ["picture_1"]}]},
                ensure_ascii=False), encoding="utf-8")
            self.assertEqual(sp.validate_manifest(root, receipt), [])
            # Changing the director design still invalidates the receipt.
            board = json.loads((root / "task/storyboard.json").read_text(encoding="utf-8"))
            board["segments"][0]["shots"][0]["visual_goal"] = "改为新的起势"
            (root / "task/storyboard.json").write_text(
                json.dumps(board, ensure_ascii=False), encoding="utf-8")
            codes = [i["code"] for i in sp.validate_manifest(root, receipt)]
            self.assertIn("E_STORYBOARD_PREVIEW_STALE", codes)
            self.assertIn("E_STORYBOARD_PREVIEW_CONTENT_STALE", codes)

    def test_plan_only_packet_carries_whole_work_film_context(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._storyboard_root(root)
            art = {"previsualization": {"policy": "keyframe_only", "reason": "director visual study"},
                   "visual_thesis": "从被月光困住到主动走向镜头",
                   "remembered_image": "收势时逆光站定，披帛落成一条斜线",
                   "hero_visuals": [{"moment": "转身峰值", "why": "披帛与支撑脚形成对角"}],
                   "audience_experience": "先感到克制，再随转身释放"}
            (root / "task/art-direction.json").write_text(
                json.dumps(art, ensure_ascii=False), encoding="utf-8")
            project = sp.load_preview_project(root)
            rows1 = sp.prepare(root, project, root / "previews/storyboard/draft01", None, "all", "hero")
            packet1 = rows1[0][1]
            ctx1 = packet1["director_still_context"]["film_context"]
            self.assertEqual(ctx1["visual_thesis"], art["visual_thesis"])
            self.assertEqual(ctx1["remembered_image"], art["remembered_image"])
            self.assertEqual(ctx1["hero_visuals"], art["hero_visuals"])
            fp1 = packet1["content_fingerprint"]
            art["audience_experience"] = "先感到克制，再随转身主动走向镜头"
            (root / "task/art-direction.json").write_text(
                json.dumps(art, ensure_ascii=False), encoding="utf-8")
            project2 = sp.load_preview_project(root)
            rows2 = sp.prepare(root, project2, root / "previews/storyboard/draft02", None, "all", "hero")
            packet2 = rows2[0][1]
            self.assertEqual(packet2["director_still_context"]["film_context"]["audience_experience"],
                             art["audience_experience"])
            self.assertEqual(packet2["content_fingerprint"], fp1)

    def test_plan_only_receipt_stays_current_when_compiled_project_appears(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._storyboard_root(root, jobs=True)
            project = sp.load_preview_project(root)
            draft = root / "previews/storyboard/draft01"
            renders = root / "previews/storyboard/render01"
            out = root / "previews/storyboard/pack01"
            rows = sp.prepare(root, project, draft, None, "all", "hero")
            self.assertEqual([name for name, _ in rows], ["SEG01-J01-shot01.json", "SEG01-J02-shot01.json"])
            for _, packet in rows:
                self._fake_render(root, renders, packet)
            pack_path = sp.pack(root, project, draft, renders, out)
            sp.approve(root, pack_path, "user", "plan only checked")
            compiled = {"mode": "dance", "output": {"aspect_ratio": "16:9"}, "scenes": [
                {"id": "SEG01-J01", "ref_files": ["assets/img/ref.png"],
                 "prompt": "detailed_description:\n[Shot 1] Hero enters.\n"},
                {"id": "SEG01-J02", "ref_files": ["assets/img/ref.png"],
                 "prompt": "detailed_description:\n[Shot 1] Hero exits.\n"}]}
            (root / "project.json").write_text(json.dumps(compiled, ensure_ascii=False), encoding="utf-8")
            receipt = json.loads((root / "task/storyboard-preview.json").read_text(encoding="utf-8"))
            self.assertEqual(sp.validate_manifest(root, receipt, project=compiled), [])
            board = json.loads((root / "task/storyboard.json").read_text(encoding="utf-8"))
            board["segments"][0]["shots"][1]["visual_goal"] = "改为转身离开"
            (root / "task/storyboard.json").write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
            codes = [i["code"] for i in sp.validate_manifest(root, receipt, project=compiled)]
            self.assertIn("E_STORYBOARD_PREVIEW_STALE", codes)
            self.assertIn("E_STORYBOARD_PREVIEW_CONTENT_STALE", codes)

    def test_drama_plan_only_prepares_from_director_plan(self):
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "task/drama").mkdir(parents=True)
            shutil.copy(repo / "examples/drama/drama-plan.example.json",
                        root / "task/drama/drama-plan.json")
            write_png(root / "assets/hero.png", 256, 256, (30, 20, 10))
            (root / "task/reference-map.json").write_text(json.dumps({
                "references": [{"file": "assets/hero.png", "role": ["identity"]}],
                "assets": []}, ensure_ascii=False), encoding="utf-8")
            project = sp.load_preview_project(root)
            self.assertEqual(project["mode"], "drama")
            self.assertEqual([s["id"] for s in project["scenes"]], ["S01", "S02", "S03"])
            rows = sp.prepare(root, project, root / "previews/storyboard/draft01", None, "all", "hero")
            self.assertEqual([name for name, _ in rows],
                             ["S01-shot01.json", "S02-shot01.json", "S03-shot01.json"])
            self.assertTrue(all(packet["shot_source"]["fallback"] == "task/drama/drama-plan.json"
                                for _, packet in rows))
            self.assertTrue(all(packet["director_still_context"]["film_context"]["directorial_thesis"]
                                for _, packet in rows))


class LineartStoryboardTests(unittest.TestCase):
    """Layer 1: explicit multi-panel cinematic storyboard lineart, never a Qwen still."""

    def _panels(self, shot_id, spans):
        rows = []
        for i, (start, end) in enumerate(spans):
            rows.append({
                "shot_id": shot_id, "time_start": start, "time_end": end,
                "shot_size": "medium shot" if i == 0 else "close shot",
                "camera_position": f"physical camera at corridor side {i + 1}",
                "camera_movement": {
                    "type": "dolly_in" if i == 0 else "pan",
                    "direction": "toward doorway" if i == 0 else "left to right",
                    "path": "red path across floor mark" if i == 0 else "red arc toward exit",
                    "end_framing": "doorway medium framing" if i == 0 else "exit close framing",
                },
                "characters": [{
                    "label": "A",
                    "position": "left foreground" if i == 0 else "center midground",
                    "orientation": "facing right" if i == 0 else "turned toward camera",
                    "action": "steps forward" if i == 0 else "turns to exit",
                }],
                "blocking": "A crosses from left foreground to center midground; doorway occludes right edge",
                "action": "prepares crossing" if i == 0 else "completes crossing",
                "continuity": "opening state of the sequence" if i == 0 else "continues A's crossing path from panel 1",
                **({"time_gap_reason": "intentional beat between panel states"}
                   if i > 0 and start > spans[i - 1][1] + 0.05 else {}),
            })
        return rows

    def _root(self, root, *, selected=True):
        project = make_project(root)
        root.joinpath("task/drama").mkdir(parents=True, exist_ok=True)
        plan = {"scenes": [
            {"scene_id": "S01", "shots": [
                {"shot_id": "SC01-SH01", "duration_estimate": {"target": 3.0}},
                {"shot_id": "SC01-SH02", "duration_estimate": {"target": 3.0}}],
             "jobs": [{"job_id": "S01", "shot_refs": ["SC01-SH01", "SC01-SH02"]}]},
            {"scene_id": "S02", "shots": [
                {"shot_id": "SC01-SH03", "duration_estimate": {"target": 3.0}}],
             "jobs": [{"job_id": "S02", "shot_refs": ["SC01-SH03"]}]},
        ]}
        if selected:
            plan["lineart_keyframes"] = [
                {"id": "KF01", "shot_id": "SC01-SH01",
                 "purpose": "space and blocking study",
                 "why_text_insufficient": "corridor depth and doorway occlusion are hard to fix in prose",
                 "subject": "neutral hero proxy",
                 "scene": "corridor depth and doorway",
                 "panels": self._panels("SC01-SH01", [(0.0, 1.4), (1.5, 3.0)])},
                {"id": "KF02", "shot_id": "SC01-SH02",
                 "purpose": "contact pose study",
                 "why_text_insufficient": "two-proxy contact silhouette is ambiguous in text only",
                 "subject": "two neutral proxies",
                 "scene": "corridor medium shot",
                 "panels": self._panels("SC01-SH02", [(1.2, 1.8), (1.8, 2.4)])},
                {"id": "KF03", "shot_id": "SC01-SH03",
                 "purpose": "exit blocking study",
                 "why_text_insufficient": "exit doorway foreground occlusion is hard to specify in prose",
                 "subject": "neutral hero proxy",
                 "scene": "doorway frame",
                 "panels": self._panels("SC01-SH03", [(2.0, 2.5), (2.5, 3.0)])},
            ]
        (root / "task/drama/drama-plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        assets = []
        for i, (sid, kid) in enumerate(zip(("SC01-SH01", "SC01-SH02", "SC01-SH03"),
                                           ("KF01", "KF02", "KF03")), 1):
            rel = f"assets/images/{sid}.png"
            write_png(root / rel, 960, 540, (20 * i, 30, 40))
            assets.append({"asset_id": f"LINEART-{kid}", "kind": "storyboard_lineart", "media": "image",
                           "path": rel, "sha256": sha(root / rel), "mime": "image/png"})
        (root / "assets/manifest.json").write_text(
            json.dumps({"schema_version": "asset-manifest/v1", "assets": assets}, ensure_ascii=False), encoding="utf-8")
        return project

    def test_no_selected_lineart_keyframes_means_no_images(self):
        import project_cli
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = self._root(root, selected=False)
            with mock.patch.object(sp, "prepare", side_effect=AssertionError("unexpected still draft")), \
                    mock.patch.object(sp.iea, "render_preview", side_effect=AssertionError("unexpected render")):
                auto = sp.preview_stage(root, project, execute=True, source="auto")
                self.assertEqual(auto["action"], "NO_IMAGES_REQUIRED")
                self.assertEqual(auto["stills"], 0)
                explicit = sp.preview_stage(root, project, execute=True, source="lineart")
                self.assertEqual(explicit["action"], "NO_LINEART_SELECTED")
                self.assertEqual(explicit["keyframe_count"], 0)
                self.assertFalse((root / "previews").exists())
                self.assertFalse((root / sp.APPROVED_PATH).exists())
            self.assertEqual(project_cli._storyboard_probe(root)["status"], "NOT_REQUIRED")

    def test_zero_drawings_uses_plan_even_if_prompt_omits_shots(self):
        import project_cli
        import subprocess
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = self._root(root)
            project["scenes"][0]["prompt"] = "detailed_description:\n[Shot 1] Only one.\n"
            (root / "project.json").write_text(json.dumps(project), encoding="utf-8")
            (root / "assets/manifest.json").unlink()
            with mock.patch.object(sp, "prepare", side_effect=AssertionError("unexpected still draft")), \
                    mock.patch.object(sp.iea, "render_preview", side_effect=AssertionError("unexpected render")):
                for options in ({}, {"source": "auto", "execute": True}, {"source": "lineart"}):
                    result = sp.preview_stage(root, **options)
                    self.assertEqual(result["action"], "REPAIR_LINEART")
                    self.assertEqual(result["stills"], 0)
                    self.assertEqual([r["shot_id"] for r in result["missing"]],
                                     ["SC01-SH01", "SC01-SH02", "SC01-SH03"])
                self.assertEqual(project_cli._storyboard_probe(root)["source"], "storyboard_lineart")
            proc = subprocess.run([sys.executable, str(REPO / "scripts/h3av.py"), "image",
                                   "--project", str(root), "preview", "--execute"],
                                  capture_output=True, encoding="utf-8")
            self.assertEqual(proc.returncode, 2, proc.stderr + proc.stdout)
            self.assertEqual(json.loads(proc.stdout)["action"], "REPAIR_LINEART")
            # project create writes a shell before any actual Jobs have been built.
            (root / "project.json").write_text('{"mode":"drama","scenes":[]}', encoding="utf-8")
            self.assertEqual(project_cli._storyboard_probe(root)["missing"], result["missing"])
            (root / "project.json").unlink()
            self.assertEqual(project_cli._storyboard_probe(root)["action"], "REPAIR_LINEART")
            self.assertFalse((root / "previews").exists())
            self.assertFalse((root / sp.APPROVED_PATH).exists())

    def test_canvas_reopens_drawings_and_routes_feedback_to_exact_shot(self):
        import storyboard_canvas as canvas
        import project_cli
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = self._root(root)
            done = sp.preview_stage(root, project, execute=True)
            # Old still runs must never populate the lineart canvas.
            old = root / "previews/storyboard/production/board-old/pack.json"
            old.parent.mkdir(parents=True)
            old.write_text("{}", encoding="utf-8")
            board = canvas.build_canvas_data(root)
            self.assertEqual(board["pack"], done["pack"])
            self.assertTrue(board["lineart"])
            self.assertTrue(board["approved"])
            self.assertTrue(all(c["display"] and not c["candidates"] for c in board["cards"]))
            key = board["cards"][1]["key"]
            selection = root / "selection.json"
            selection.write_text(json.dumps({"schema": canvas.SELECTION_SCHEMA, "pack": board["pack"],
                "items": [{"key": key, "decision": "rework", "note": "检查越轴"}]}), encoding="utf-8")
            self.assertEqual(canvas.apply_selection(root, selection)["rework"], [key])
            self.assertEqual(sp.approved_errors(root)[0]["code"], "E_STORYBOARD_LINEART_REWORK")
            probe = project_cli._storyboard_probe(root)
            self.assertEqual(probe["action"], "REPAIR_LINEART")
            self.assertEqual([(r["shot_id"], r["note"]) for r in probe["missing"]],
                             [("SC01-SH02", "检查越轴")])
            self.assertEqual(sp.preview_stage(root, execute=True)["action"], "REPAIR_LINEART")
            manifest = root / "assets/manifest.json"
            doc = sp.read_json(manifest)
            changed = doc["assets"][1]
            write_png(root / changed["path"], 960, 540, (10, 20, 30))
            changed["sha256"] = sha(root / changed["path"])
            manifest.write_text(json.dumps(doc), encoding="utf-8")
            self.assertEqual(sp.preview_stage(root, execute=True)["action"], "READY")
            self.assertFalse(sp.approved_errors(root))
            with self.assertRaises(ValueError):
                canvas.apply_selection(root, selection)

    def test_interrupted_board_resumes_and_canvas_failure_is_visible(self):
        import storyboard_canvas
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._root(root)
            with mock.patch.object(sp, "_paste_grid", side_effect=OSError("interrupted")):
                with self.assertRaises(OSError):
                    sp.preview_stage(root, execute=True)
            self.assertFalse((root / sp.APPROVED_PATH).exists())
            with mock.patch.object(storyboard_canvas, "build_canvas", side_effect=OSError("canvas error")):
                result = sp.preview_stage(root, execute=True)
            self.assertEqual(result["action"], "REPAIR_CANVAS")
            self.assertIn("canvas error", result["reason"])
            resumed = sp.preview_stage(root, execute=True)
            self.assertEqual(resumed["action"], "READY")
            self.assertFalse(resumed["generated"])

    def test_board_registration_and_picture_authority_are_separate(self):
        import project_cli
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = self._root(root)
            resolution = root / "reference-resolution.json"
            doc = sp.read_json(resolution)
            for row in sp._lineart_plan_rows(root, project)[0]:
                refs = doc["segments"][row["job"]]["references"]
                refs.append({"asset_id": row["asset_id"], "file": row["image"],
                             "file_sha256": row["sha256"], "role": "camera_composition",
                             "picture_label": f"<Picture {len(refs) + 1}>"})
            resolution.write_text(json.dumps(doc), encoding="utf-8")
            done = sp.preview_stage(root, execute=True)
            self.assertEqual(done["picture_bindings"]["status"], "COMPILED")
            probe = project_cli._storyboard_probe(root)
            self.assertEqual(probe["status"], "REGISTERED")
            self.assertEqual(probe["picture_bindings"]["shots"][0]["picture"], "<Picture 3>")
            entry = doc["segments"]["S01"]["references"][-1]
            entry["asset_id"] = "<Picture 110>"
            resolution.write_text(json.dumps(doc), encoding="utf-8")
            self.assertEqual(sp.preview_stage(root)["picture_bindings"]["status"], "COMPILED")
            digest = entry.pop("file_sha256")
            resolution.write_text(json.dumps(doc), encoding="utf-8")
            self.assertEqual(sp.preview_stage(root)["picture_bindings"]["status"], "CHECK_REFERENCE_MAP")
            entry["file_sha256"] = digest
            doc["segments"]["S01"]["references"][-1]["keyframe_control"] = {"type": "start"}
            resolution.write_text(json.dumps(doc), encoding="utf-8")
            self.assertEqual(sp.preview_stage(root)["picture_bindings"]["status"], "CHECK_REFERENCE_MAP")

    def test_auto_does_not_start_declared_action_stills(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = self._root(root, selected=False)
            project["scenes"][0]["action_previsualization"] = {
                "status": "required", "reason": "contact", "moments": [{"id": "m1", "shot": 1}]}
            with mock.patch.object(sp, "prepare", side_effect=AssertionError("unexpected still draft")):
                result = sp.preview_stage(root, project, execute=True)
            self.assertEqual(result["action"], "REQUIRE_STILL")
            self.assertEqual(result["action_moments"], ["m1"])
            self.assertFalse((root / sp.APPROVED_PATH).exists())

    def test_lineart_is_default_formal_preview_without_image_generation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = self._root(root)
            with mock.patch.object(sp.iea, "render_preview", side_effect=AssertionError("Qwen must not run")):
                plan = sp.preview_stage(root, project, source="auto")
                self.assertEqual(plan["action"], "READY_LINEART")
                self.assertEqual(plan["source"], "storyboard_lineart")
                done = sp.preview_stage(root, project, execute=True, source="lineart")
            self.assertEqual(done["action"], "READY")
            self.assertEqual(done["stills"], 0)
            self.assertEqual(done["shot_count"], 3)
            self.assertEqual(len(done["pages"]), 1)
            self.assertTrue((root / "previews/storyboard/review/storyboard-canvas.html").is_file())
            self.assertFalse((root / "previews/storyboard/production/renders").exists())
            receipt = json.loads((root / sp.APPROVED_PATH).read_text(encoding="utf-8"))
            self.assertEqual(receipt["asset_kind"], "storyboard_lineart")
            self.assertEqual(receipt["validation"]["status"], "PASS")
            self.assertEqual(receipt["validation"]["asset_kind"], "storyboard_lineart")
            self.assertIn("lineart_assets", receipt["validation"]["checks"])
            self.assertNotIn("review", receipt)
            self.assertEqual([s["asset_id"] for s in receipt["shots"]],
                             ["LINEART-KF01", "LINEART-KF02", "LINEART-KF03"])
            self.assertEqual([s["keyframe_id"] for s in receipt["shots"]], ["KF01", "KF02", "KF03"])
            self.assertEqual(sp.approved_errors(root), [])
            # Auto-recovery restores a deleted receipt from the valid lineart board.
            (root / sp.APPROVED_PATH).unlink()
            recovered = sp.preview_stage(root, project, execute=True, source="auto")
            self.assertEqual(recovered["action"], "READY")
            self.assertFalse(recovered["generated"])
            self.assertEqual(sp.approved_errors(root), [])
            # Missing lineart is an explicit repair action, never a silent Qwen fallback.
            manifest = json.loads((root / "assets/manifest.json").read_text(encoding="utf-8"))
            manifest["assets"] = manifest["assets"][:-1]
            (root / "assets/manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            missing = sp.preview_stage(root, project, execute=True, source="lineart")
            self.assertEqual(missing["action"], "REPAIR_LINEART")
            self.assertEqual(missing["missing"][0]["shot_id"], "SC01-SH03")
            # Wrong shot binding is a machine error, not an approval.
            receipt["shots"][0]["asset_id"] = "LINEART-SC01-SH02"
            self.assertIn("E_STORYBOARD_LINEART_BINDING", [i["code"] for i in sp.validate_manifest(root, receipt)])

    def test_lineart_keyframes_are_multi_panel_with_shot_local_ranges_and_necessity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = self._root(root)
            plan_path = root / "task/drama/drama-plan.json"
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            plan["lineart_keyframes"][0]["panels"][0]["time_start"] = 0
            plan["lineart_keyframes"][1]["panels"][0]["time_start"] = "00:01.200"
            plan["lineart_keyframes"][2]["panels"][1]["time_end"] = 3.0
            plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            specs = sp.lineart_keyframe_specs(root, project)
            self.assertEqual([s["moment"] for s in specs], ["entry", "mid", "exit"])
            self.assertEqual([s["time_position_seconds"] for s in specs], [0.0, 1.2, 2.0])
            self.assertEqual([s["shot_duration"] for s in specs], [3.0, 3.0, 3.0])
            self.assertEqual([s["panel_count"] for s in specs], [2, 2, 2])
            self.assertEqual(specs[0]["panels"][0]["time_end_seconds"], 1.4)
            self.assertEqual(specs[1]["panels"][0]["time_start_seconds"], 1.2)
            self.assertTrue(all(s["why_text_insufficient"] for s in specs))
            with mock.patch.object(sp.iea, "render_preview", side_effect=AssertionError("no image model")):
                done = sp.preview_stage(root, project, execute=True, source="lineart")
            self.assertEqual(done["action"], "READY")
            receipt = json.loads((root / sp.APPROVED_PATH).read_text(encoding="utf-8"))
            self.assertEqual([s["moment"] for s in receipt["shots"]], ["entry", "mid", "exit"])
            self.assertEqual([s["time_position_seconds"] for s in receipt["shots"]], [0.0, 1.2, 2.0])
            self.assertEqual([s["panel_count"] for s in receipt["shots"]], [2, 2, 2])
            self.assertEqual([len(s["panels"]) for s in receipt["shots"]], [2, 2, 2])
            self.assertEqual(sp.approved_errors(root), [])

            def expect_error(mutator, pattern):
                import copy
                bad = copy.deepcopy(plan)
                mutator(bad)
                plan_path.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, pattern):
                    sp.lineart_keyframe_specs(root, project)

            expect_error(lambda p: p["lineart_keyframes"][1]["panels"][0].__setitem__("time_end", 3.5),
                         "outside shot")
            expect_error(lambda p: p["lineart_keyframes"][0].__setitem__(
                "panels", p["lineart_keyframes"][0]["panels"][:1]), "at least 2")
            expect_error(lambda p: p["lineart_keyframes"][0].pop("why_text_insufficient"),
                         "why_text_insufficient")
            expect_error(lambda p: p["lineart_keyframes"][0].__setitem__("why_text_insufficient", "太短"),
                         "why_text_insufficient")
            expect_error(lambda p: p["lineart_keyframes"][0].__setitem__("purpose", "好"),
                         "concrete visual control")
            expect_error(lambda p: p["lineart_keyframes"][0]["panels"][1].__setitem__("time_start", 1.0),
                         "starts before the previous panel ends")
            expect_error(lambda p: p["lineart_keyframes"][0]["panels"][1].pop("time_gap_reason"),
                         "time_gap_reason")
            expect_error(lambda p: p["lineart_keyframes"][0]["panels"][0].__setitem__("shot_id", "SC01-SH02"),
                         "goes backwards in Shot order")
            expect_error(lambda p: p["lineart_keyframes"][0]["panels"][1]["camera_movement"].__setitem__(
                "end_framing", ""), "camera_movement.end_framing")
            expect_error(lambda p: p["lineart_keyframes"][0]["panels"][0]["characters"].append(
                dict(p["lineart_keyframes"][0]["panels"][0]["characters"][0])), "duplicate label")
            expect_error(lambda p: p["lineart_keyframes"][0]["panels"][1].__setitem__(
                "camera_movement", {"type": "zoom", "direction": "in", "path": "p", "end_framing": "f"}),
                "camera_movement.type")
            expect_error(lambda p: p["lineart_keyframes"][0]["panels"][1].__setitem__("shot_id", "SC01-SH03"),
                         "belongs to Job")
            plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")

            # Moving a panel or editing its necessity reason is rejected against old receipt and invalidates it.
            moved = json.loads(json.dumps(plan))
            moved["lineart_keyframes"][0]["panels"][0]["time_end"] = 1.2
            plan_path.write_text(json.dumps(moved, ensure_ascii=False), encoding="utf-8")
            codes = [i["code"] for i in sp.validate_manifest(root, receipt)]
            self.assertIn("E_STORYBOARD_LINEART_BINDING", codes)
            self.assertIn("E_STORYBOARD_PREVIEW_STALE", codes)
            changed_why = json.loads(json.dumps(plan))
            changed_why["lineart_keyframes"][0]["why_text_insufficient"] = (
                "corridor depth and doorway occlusion need a visual blocking diagram")
            plan_path.write_text(json.dumps(changed_why, ensure_ascii=False), encoding="utf-8")
            codes = [i["code"] for i in sp.validate_manifest(root, receipt)]
            self.assertIn("E_STORYBOARD_LINEART_BINDING", codes)

    def test_storyboard_sheet_may_span_shots_in_one_job_and_extra_shots_add_no_lineart(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = self._root(root)
            plan_path = root / "task/drama/drama-plan.json"
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            plan["lineart_keyframes"][0]["panels"][1]["shot_id"] = "SC01-SH02"
            plan["lineart_keyframes"][0]["panels"][1]["time_start"] = 0.0
            plan["lineart_keyframes"][0]["panels"][1]["time_end"] = 1.0
            plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            specs = sp.lineart_keyframe_specs(root, project)
            self.assertEqual([p["shot_id"] for p in specs[0]["panels"]], ["SC01-SH01", "SC01-SH02"])
            self.assertEqual(len(specs), 3)
            # Adding ordinary Shots/Segments/Jobs never creates lineart by itself.
            plan["scenes"][0]["shots"].append({"shot_id": "SC01-SH04", "duration_estimate": {"target": 2.0}})
            plan["scenes"][0]["jobs"][0]["shot_refs"].append("SC01-SH04")
            plan["scenes"].append({"scene_id": "S03", "shots": [
                {"shot_id": "SC01-SH05", "duration_estimate": {"target": 2.0}}],
                "jobs": [{"job_id": "S03", "shot_refs": ["SC01-SH05"]}]})
            plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(len(sp.lineart_keyframe_specs(root, project)), 3)

    def test_schema_requires_why_reason_and_multi_panel_storyboard(self):
        import copy
        import jsonschema
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = self._root(root)
            plan = json.loads((root / "task/drama/drama-plan.json").read_text(encoding="utf-8"))
            item = plan["lineart_keyframes"][0]
            dance_schema = json.loads((REPO / "dance-quality-system/schemas/storyboard.schema.json")
                                      .read_text(encoding="utf-8"))
            drama_schema = json.loads((REPO / "schemas/drama-plan-v2.schema.json")
                                      .read_text(encoding="utf-8"))
            validators = [
                jsonschema.Draft202012Validator({
                    "$schema": dance_schema.get("$schema"),
                    "$defs": dance_schema["$defs"],
                    "$ref": "#/$defs/lineartKeyframe",
                }),
                jsonschema.Draft202012Validator(drama_schema["properties"]["lineart_keyframes"]["items"]),
            ]
            for validator in validators:
                validator.validate(item)
                missing_why = copy.deepcopy(item)
                missing_why.pop("why_text_insufficient")
                self.assertFalse(validator.is_valid(missing_why))
                single_panel = copy.deepcopy(item)
                single_panel["panels"] = single_panel["panels"][:1]
                self.assertFalse(validator.is_valid(single_panel))
                missing_camera = copy.deepcopy(item)
                missing_camera["panels"][0]["camera_movement"].pop("path")
                self.assertFalse(validator.is_valid(missing_camera))

    def test_lineart_render_requires_authorization_and_local_backend(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = self._root(root)
            manifest = json.loads((root / "assets/manifest.json").read_text(encoding="utf-8"))
            manifest["assets"] = []
            (root / "assets/manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with mock.patch.object(sp.iea, "render_preview", side_effect=AssertionError("must not render")):
                first = sp.lineart_render(root, project, prompt_dir="previews/storyboard/lineart-prompts")
                self.assertEqual(first["action"], "WRITE_LINEART_PROMPTS")
                self.assertEqual(sorted(first["missing_prompts"]),
                                 ["KF01.txt", "KF02.txt", "KF03.txt"])
                prompts = root / "previews/storyboard/lineart-prompts"
                prompts.mkdir(parents=True)
                for kid in ("KF01", "KF02", "KF03"):
                    (prompts / f"{kid}.txt").write_text("whitebox prompt", encoding="utf-8")
                denied = sp.lineart_render(root, project, prompt_dir="previews/storyboard/lineart-prompts")
                self.assertEqual(denied["action"], "AWAIT_IMAGE_AUTHORIZATION")
                self.assertFalse(denied["generated"])
                with mock.patch.object(sp.iea, "resolve_backend", side_effect=ValueError("no local backend")):
                    blocked = sp.lineart_render(root, project,
                                                prompt_dir="previews/storyboard/lineart-prompts",
                                                authorized=True)
                self.assertEqual(blocked["action"], "BLOCKED_LOCAL_IMAGE")
                self.assertEqual(blocked["code"], "E_IMAGE_LOCAL_ONLY")
                self.assertFalse(blocked["generated"])
            with self.assertRaisesRegex(ValueError, "E_IMAGE_AUTHORIZATION_REQUIRED"):
                sp.iea.require_authorized_local_image(project, authorized=False)
            with mock.patch.object(sp.iea, "resolve_backend", return_value={"implementation_id": "mock_local"}), \
                    mock.patch.object(sp.iea, "require_authorized_local_image",
                                      return_value={"implementation_id": "mock_local"}) as gate, \
                    mock.patch.object(sp.iea, "render_preview") as render:
                def fake_render(backend, *, out_dir, **kwargs):
                    fake_render.calls += 1
                    write_png(Path(out_dir) / "whitebox.png", 960, 540,
                              (10 * fake_render.calls, 20, 30))
                    return {"ok": True}
                fake_render.calls = 0
                render.side_effect = fake_render
                done = sp.lineart_render(root, project,
                                         prompt_dir="previews/storyboard/lineart-prompts",
                                         authorized=True)
            self.assertEqual(done["action"], "READY_LINEART")
            self.assertTrue(done["generated"])
            self.assertEqual(gate.call_count, 1)
            self.assertEqual(render.call_count, 3)
            self.assertEqual(sorted(i["asset_id"] for i in done["generated_items"]),
                             ["LINEART-KF01", "LINEART-KF02", "LINEART-KF03"])
            # Existing valid references are reused; no duplicate image generation.
            with mock.patch.object(sp.iea, "render_preview", side_effect=AssertionError("must reuse")):
                again = sp.lineart_render(root, project,
                                          prompt_dir="previews/storyboard/lineart-prompts",
                                          authorized=True)
            self.assertEqual(again["action"], "READY_LINEART")
            self.assertFalse(again["generated"])
            self.assertEqual(again["count"], 0)
            with mock.patch.object(sp.iea, "render_preview", side_effect=AssertionError("preview must not render")):
                receipt = sp.preview_stage(root, project, execute=True, source="lineart")
            self.assertEqual(receipt["action"], "READY")
            self.assertEqual(sp.approved_errors(root), [])


class MultiMomentPlanTests(unittest.TestCase):
    def _project(self, root, refs):
        project = make_project(root)
        project["scenes"] = [{
            "id": "S01", "ref_files": ["assets/set.png"],
            "prompt": "detailed_description:\n[Shot 1] Hero enters.\n"}, {
            "id": "S02", "ref_files": ["assets/set.png"],
            "prompt": "detailed_description:\n[Shot 1] Hero sits.\n"}]
        (root / "project.json").write_text(json.dumps(project), encoding="utf-8")
        resolution = {"segments": {
            "S01": {"references": [{"file": "assets/set.png"}]},
            "S02": {"references": [{"file": "assets/set.png"}] + refs}}}
        (root / "reference-resolution.json").write_text(json.dumps(resolution), encoding="utf-8")
        return project

    def _ref(self, name, mode):
        return {"file": f"runtime_refs/{name}.png", "status": "pending",
                "source_job": "S01", "capture": {"mode": mode}}

    def test_one_shot_can_plan_both_entry_and_exit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = self._project(root, [
                self._ref("entry", "start"), self._ref("exit", "end")])
            plan = sp.preview_moment_plan(root, project)
            self.assertEqual(plan["S01-shot01"], ["entry", "exit"])
            self.assertEqual(plan["S02-shot01"], ["hero"])
            out = root / "task/preview-drafts"
            sp.prepare(root, project, out, None, "all", moment_by_key=plan)
            rows = {p.stem: json.loads(p.read_text(encoding="utf-8"))
                    for p in out.glob("*.json")}
            self.assertEqual(rows["S01-shot01"]["moment"], "entry")
            self.assertEqual(rows["S01-shot01-exit"]["moment"], "exit")
            self.assertEqual(rows["S02-shot01"]["moment"], "hero")

    def test_seconds_capture_is_never_treated_as_exact_exit(self):
        for mode in ("seconds", "mid"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                ref = self._ref("mid", mode)
                if mode == "seconds":
                    ref["capture"]["time"] = 1.5
                project = self._project(root, [ref])
                plan = sp.preview_moment_plan(root, project)
                self.assertEqual(plan["S01-shot01"], ["hero"])
                out = root / "task/preview-drafts"
                sp.prepare(root, project, out, None, "all", moment_by_key=plan)
                docs = {p.stem: json.loads(p.read_text(encoding="utf-8"))
                        for p in out.glob("*.json")}
                by_job = {}
                for node in sp._project_nodes(project, root=root):
                    by_job.setdefault(node["job"], []).append(node)
                moment_of = lambda key: docs[key]["moment"]
                with self.assertRaisesRegex(ValueError, "mid-segment"):
                    sp._standin_requirements(project, "S02-shot01", docs["S02-shot01"],
                                             by_job, moment_of)
                project["storyboard_preview"] = {"allow_approximate_runtime_standin": True}
                reqs = sp._standin_requirements(project, "S02-shot01", docs["S02-shot01"],
                                                by_job, moment_of)
                self.assertTrue(reqs)
                self.assertTrue(all(not r["exact"] for r in reqs))

    def test_runtime_ref_beyond_sixteen_static_slots_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = make_project(root)
            refs = [f"assets/r{i}.png" for i in range(16)]
            for name in refs:
                write_png(root / name, 8, 8, (1, 2, 3))
            scene = {"id": "S02", "ref_files": refs,
                     "runtime_refs": [{"source_job": "S01", "capture": {"mode": "end"}}],
                     "prompt": "detailed_description:\n[Shot 1] x.\n"}
            project["scenes"] = [scene]
            project["reference_resolution"] = {"file": "empty-resolution.json"}
            (root / "empty-resolution.json").write_text(json.dumps({"segments": {}}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "16"):
                sp.ref_paths(root, project, scene)


if __name__ == "__main__":
    unittest.main()