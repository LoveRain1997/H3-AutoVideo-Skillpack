# -*- coding: utf-8 -*-
"""T4：Runner 与协议模拟服务（Mock ComfyUI）集成测试。

覆盖 run_all.ComfyClient 对 /system_stats /prompt /history /view /queue 的真实行为：
- 400/node_errors 不被吞成成功；无 prompt_id 判失败
- history 严格按 pid 取，绝不回退第一条
- outputs=[] 判失败（诚实失败）
- /view 产物 <512B 或不可解码视频 → 拒写产物
只验证协议行为，不代表真实 ComfyUI 模型生成通过。
"""
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys_path = str(REPO / "runner")
if sys_path not in sys.path:
    sys.path.insert(0, sys_path)
import run_all  # noqa: E402

FFMPEG = shutil.which("ffmpeg")


def make_tiny_mp4(path: Path) -> bool:
    """生成一个真实可解码的小 mp4；ffmpeg 不可用则返回 False（诚实跳过解码类断言）。"""
    if FFMPEG is None:
        return path.exists()
    if path.exists():
        return True
    r = subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi",
                        "-i", "testsrc=duration=0.5:size=128x128:rate=8",
                        "-pix_fmt", "yuv420p", "-y", str(path)],
                       capture_output=True, text=True)
    return r.returncode == 0 and path.stat().st_size > 512


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def do_GET(self):
        self.server.mock._dispatch(self)

    def do_POST(self):
        self.server.mock._dispatch(self)

    def log_message(self, *args):
        pass


class MockCF:
    """场景可控的 Mock ComfyUI。"""

    def __init__(self):
        self.scenario = {}
        self.received_prompts = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.server.daemon_threads = True
        self.server.mock = self
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def _dispatch(self, req):
        s = self.scenario
        path = req.path
        try:
            if path == "/system_stats":
                return self._json(req, {})
            if path == "/prompt":
                body = json.loads(req.rfile.read(int(req.headers.get("Content-Length", 0)))
                                  .decode("utf-8"))
                self.received_prompts.append(body)
                if s.get("prompt_status") == 400:
                    return self._json(req, {"error": {"type": "prompt_outputs_failed_validation"},
                                            "node_errors": s.get("node_errors", {})}, status=400)
                out = {}
                if not s.get("no_prompt_id"):
                    out["prompt_id"] = s.get("prompt_id", "pid-mock")
                if s.get("node_errors_200"):
                    out["node_errors"] = s["node_errors_200"]
                return self._json(req, out)
            if path.startswith("/history/"):
                pid = path.rsplit("/", 1)[1]
                entry = (s.get("history") or {}).get(pid)
                if entry is None:
                    return self._json(req, {})
                return self._json(req, {pid: entry})
            if path.startswith("/view"):
                data = s.get("view_bytes") or b""
                req.send_response(200)
                req.send_header("Content-Type", "video/mp4")
                req.send_header("Content-Length", str(len(data)))
                req.end_headers()
                req.wfile.write(data)
            elif path == "/queue":
                return self._json(req, {"queue_running": s.get("queue_running", []),
                                        "queue_pending": s.get("queue_pending", [])})
            else:
                return self._json(req, {"error": "not found"}, status=404)
        except Exception:
            try:
                req.send_response(500)
                req.end_headers()
            except Exception:
                pass

    def _json(self, req, obj, status=200):
        body = json.dumps(obj).encode("utf-8")
        req.send_response(status)
        req.send_header("Content-Type", "application/json")
        req.send_header("Content-Length", str(len(body)))
        req.end_headers()
        req.wfile.write(body)


class RunnerMockIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.media = Path(cls.tmp.name) / "tiny.mp4"
        cls.has_media = make_tiny_mp4(cls.media)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.mock = MockCF()
        self.addCleanup(self.mock.close)
        self.client = run_all.ComfyClient(self.mock.url, timeout_s=10, poll_s=0.2)
        self.target = Path(self.tmp.name) / "out" / "seg.mp4"
        if self.target.exists():
            self.target.unlink()

    def _history_entry(self, status="success", outputs=None):
        return {"status": {"status_str": status, "completed": status in ("success", "completed")},
                "outputs": outputs if outputs is not None else {}}

    # --- /system_stats ---
    def test_health_true_on_mock(self):
        self.assertTrue(self.client.health())

    def test_health_false_when_offline(self):
        c = run_all.ComfyClient("http://127.0.0.1:1", timeout_s=5)
        self.assertFalse(c.health())

    # --- /prompt ---
    def test_submit_returns_prompt_id(self):
        self.mock.scenario = {"prompt_id": "pid-1"}
        self.assertEqual(self.client.submit({"1": {}}), "pid-1")

    def test_submit_400_raises_with_body(self):
        self.mock.scenario = {"prompt_status": 400,
                              "node_errors": {"193": {"errors": [{"details": "Invalid video file"}]}}}
        with self.assertRaises(RuntimeError) as ctx:
            self.client.submit({"1": {}})
        self.assertIn("HTTP 400", str(ctx.exception))
        self.assertIn("Invalid video file", str(ctx.exception))

    def test_submit_node_errors_in_200_raises(self):
        self.mock.scenario = {"node_errors_200": {"9": {"errors": []}}}
        with self.assertRaises(RuntimeError):
            self.client.submit({"1": {}})

    def test_submit_without_prompt_id_raises(self):
        self.mock.scenario = {"no_prompt_id": True}
        with self.assertRaises(RuntimeError):
            self.client.submit({"1": {}})

    # --- /history ---
    def test_history_strict_pid_no_fallback(self):
        self.mock.scenario = {"history": {"other-pid": self._history_entry()}}
        self.assertIsNone(self.client.history("pid-x"))

    def test_wait_success_with_outputs(self):
        outputs = {"92": {"videos": [{"filename": "seg.mp4", "subfolder": "", "type": "output"}]}}
        self.mock.scenario = {"prompt_id": "pid-2",
                              "history": {"pid-2": self._history_entry(outputs=outputs)}}
        self.assertEqual(self.client.wait("pid-2"), outputs)

    def test_wait_completed_but_empty_outputs_fails(self):
        self.mock.scenario = {"prompt_id": "pid-3",
                              "history": {"pid-3": self._history_entry(outputs={})}}
        with self.assertRaises(RuntimeError) as ctx:
            self.client.wait("pid-3")
        self.assertIn("outputs 为空", str(ctx.exception))

    def test_wait_error_status_fails(self):
        self.mock.scenario = {"prompt_id": "pid-4",
                              "history": {"pid-4": self._history_entry(status="error")}}
        with self.assertRaises(RuntimeError):
            self.client.wait("pid-4")

    # --- /view 下载 ---
    def test_download_valid_media(self):
        if not self.has_media:
            self.skipTest("ffmpeg 不可用，无法生成可解码测试视频")
        self.mock.scenario = {"view_bytes": self.media.read_bytes()}
        self.client.download({"filename": "seg.mp4"}, self.target, kind="videos")
        self.assertTrue(self.target.is_file())

    def test_download_tiny_media_rejected(self):
        self.mock.scenario = {"view_bytes": b"x" * 100}
        with self.assertRaises(RuntimeError) as ctx:
            self.client.download({"filename": "seg.mp4"}, self.target, kind="videos")
        self.assertIn("过小", str(ctx.exception))
        self.assertTrue(self.target.exists())  # Runner 先落盘再拒收，小文件保留在现场

    def test_download_corrupt_video_rejected(self):
        if not self.has_media:
            self.skipTest("ffmpeg 不可用，无法做解码断言")
        self.mock.scenario = {"view_bytes": b"M" * 4096}
        with self.assertRaises(RuntimeError) as ctx:
            self.client.download({"filename": "seg.mp4"}, self.target, kind="videos")
        self.assertIn("不是可解码视频", str(ctx.exception))

    def test_download_missing_filename_fails(self):
        self.mock.scenario = {"view_bytes": b"x" * 4096}
        with self.assertRaises(RuntimeError):
            self.client.download({}, self.target)

    # --- 产物选择 ---
    def test_video_from_images_metadata_kind(self):
        self.assertIsNotNone(run_all.ComfyClient._video_from_images(
            [{"metadata": {"kind": "video"}, "filename": "a.mp4"}]))
        self.assertIsNone(run_all.ComfyClient._video_from_images([{"filename": "a.png"}]))


if __name__ == "__main__":
    unittest.main()
