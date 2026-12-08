# -*- coding: utf-8 -*-
"""Tela 测试共用件（不被 unittest 收集，文件名不以 test 开头）。

- MockTela：假 tela serve。路由、状态码、任务卡字段照 Tela 源码 native/apps/h3/serve.h：
  GET /health；GET /v1/models；POST /v1/videos → 202 任务卡；GET /v1/videos/{id}（未知 id → 404）；
  GET /v1/videos/{id}/content（未完成 → 409，完成后流出 mp4）；DELETE /v1/videos/{id}
  （进行中 → 409）；POST /v1/images/edits（没有 refs → 400）/ generations → 同步返回 b64_json。
- fake_tela_cli()：假 tela 命令行（--version / doctor --json / render），把收到的参数记进日志。
- 可解码的小视频 / 小图，以及在临时任务目录里真跑 run_all.py 的辅助函数。
只验证协议行为与 Runner 的请求构造，不代表真实 Tela 出片通过。
"""
from __future__ import annotations

import atexit
import base64
import copy
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RUNNER = REPO / "runner" / "run_all.py"
TELA_DIR = REPO / "templates" / "tela"
FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")

CHECKPOINT = "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors"
LORA = "pika_h3_flex_ref2va_v1_bf16.safetensors"

FAKE_TELA = r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""假 tela 命令行：只认测试用到的三个子命令，行为由环境变量控制。"""
import json, os, shutil, sys, time

args = sys.argv[1:]
log = os.environ.get("FAKE_TELA_LOG")
if log:                                   # 每次调用追加一行 JSON：收到的全部参数 + 关心的环境变量
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"argv": args,
                            "env": {k: os.environ.get(k) for k in ("TELA_MODELS", "NO_COLOR")},
                            "cwd": os.getcwd()}, ensure_ascii=False) + "\n")
if os.environ.get("FAKE_TELA_SLEEP"):
    time.sleep(float(os.environ["FAKE_TELA_SLEEP"]))
if args[:1] == ["--version"]:
    print("tela 0.4.26-mock")
    sys.exit(0)
if args[:2] == ["doctor", "--json"]:
    if os.environ.get("FAKE_TELA_NO_CUDA"):
        doc = {"ok": False, "gpu": {"ok": False, "name": "none", "cc": 0}}
    else:
        models = os.environ.get("FAKE_TELA_MODELS", "")
        cc = int(os.environ.get("FAKE_TELA_CC", "120"))
        diff = os.path.join(models, "diffusion_models") if models else ""
        names = sorted(os.listdir(diff)) if diff and os.path.isdir(diff) else []
        doc = {"ok": True,
               "gpu": {"ok": True, "device": 0, "name": "Mock RTX 5090", "cc": cc,
                       "support": "supported", "vram_free_mb": 30000, "vram_total_mb": 32000},
               "media": {"ffmpeg": "/mock/ffmpeg", "ffprobe": "/mock/ffprobe"},
               "models": {"dir": models or os.path.join(os.path.expanduser("~"), "ComfyUI", "models"),
                          "checkpoints": [{"name": n, "format": "INT8", "bytes": 1} for n in names]}}
    print("tela 0.4.26-mock  (mock doctor)")
    print(json.dumps(doc))
    sys.exit(0)
if args[:1] == ["render"]:
    for model in ("--models",):
        if model in args:
            i = args.index(model)
            args = args[:i] + args[i + 2:]
    out = args[args.index("-o") + 1]
    if os.environ.get("FAKE_TELA_RC"):
        sys.stderr.write("mock tela: render refused on purpose\n")
        sys.exit(int(os.environ["FAKE_TELA_RC"]))
    if os.environ.get("FAKE_TELA_NO_OUTPUT"):
        sys.stderr.write("mock tela: finished without writing anything\n")
        sys.exit(0)
    src = os.environ["FAKE_TELA_PNG" if out.lower().endswith(".png") else "FAKE_TELA_MP4"]
    shutil.copyfile(src, out)
    sys.stderr.write("clip ready\nsaved %s\n" % out)
    sys.exit(0)
sys.stderr.write("mock tela: unsupported arguments %r\n" % (args[:2],))
sys.exit(64)
'''


def make_video(path: Path, fps: int = 24, seconds: float = 1.0, audio: bool = False) -> bool:
    """生成一个真实可解码的小 mp4（指定帧率 / 时长 / 是否带音轨）；ffmpeg 不可用返回 False。"""
    if FFMPEG is None:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [FFMPEG, "-v", "error", "-y", "-f", "lavfi",
           "-i", f"testsrc=duration={seconds}:size=128x128:rate={fps}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=440:duration=%g" % seconds,
                "-c:a", "aac"]
    cmd += ["-pix_fmt", "yuv420p", str(path)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode == 0 and path.is_file() and path.stat().st_size > 512


def make_png(path: Path) -> bool:
    """生成一张 >512B 的真实 PNG（彩条测试图 256×256，约 16 KB）；ffmpeg 不可用返回 False。"""
    if FFMPEG is None:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=256x256:rate=24",
                        "-frames:v", "1", str(path)], capture_output=True, text=True)
    return r.returncode == 0 and path.is_file() and path.stat().st_size > 512


def write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


# 模块导入时生成一次共用媒体（约半秒）：可解码小视频 + 噪声 PNG。没有 ffmpeg 时退化为占位字节，
# 依赖真实解码的用例用 HAS_FFMPEG / HAS_PNG 跳过。
_MEDIA_TMP = tempfile.TemporaryDirectory(prefix="h3tela_media_")
atexit.register(_MEDIA_TMP.cleanup)
MEDIA_MP4 = Path(_MEDIA_TMP.name) / "t.mp4"
MEDIA_PNG = Path(_MEDIA_TMP.name) / "t.png"
HAS_FFMPEG = make_video(MEDIA_MP4)
HAS_PNG = make_png(MEDIA_PNG)
MP4_BYTES = MEDIA_MP4.read_bytes() if MEDIA_MP4.is_file() else b"v" * 4096
PNG_BYTES = MEDIA_PNG.read_bytes() if MEDIA_PNG.is_file() else b"p" * 2048


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def do_GET(self):
        self.server.mock._dispatch(self)

    def do_POST(self):
        self.server.mock._dispatch(self)

    def do_DELETE(self):
        self.server.mock._dispatch(self)

    def log_message(self, *args):
        pass


class MockTela:
    """场景可控的假 tela serve。scenario:
         hold=True            所有任务停在 in_progress 40%（tela 拒绝删除进行中的任务）
         hold="queued"        所有任务停在 queued（还在排队，删得掉）
         polls=n              每个任务先报 n 次 in_progress 再完成
         fail={"提示词子串": "错误消息"}   提示词含子串的任务失败
         drop_after_submit=True  提交成功但任务卡随即消失（模拟服务重启 / 任务表被清理）
         post_status=400       POST /v1/videos 一律返回该状态码（任务没进队列）
         get_status=500        查询任务一律返回该状态码（服务端故障）
         bytes=<mp4 字节>     content 端点流出的内容
    """

    def __init__(self, mp4: bytes = b"x" * 4096, png: bytes = b"", models=None,
                 version: str = "0.4.26"):
        self.scenario = {}
        self.requests = []          # [(方法, 路径, 请求体)]
        self.posts = []             # POST /v1/videos 的 JSON，按到达顺序
        self.image_posts = []       # (路径, JSON)
        self.jobs = {}
        self.models = list(models or [CHECKPOINT])
        self.version = version
        self.mp4, self.png = mp4, png
        self._seq, self._lock = 0, threading.Lock()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.server.daemon_threads = True
        self.server.mock = self
        self.server.handle_error = lambda *args: None    # Runner 被杀掉造成的断连是测试故意的
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def posts_for(self, needle: str):
        """提示词里含 needle 的视频请求。"""
        return [p for p in self.posts if needle in str(p.get("prompt") or "")]

    def _advance(self, card):
        sc = self.scenario
        if card["status"] == "failed":
            return                                   # 失败是终态（Tela 不会自己把任务改成完成）
        if sc.get("hold") == "queued":
            return
        if sc.get("hold"):
            card["status"], card["progress"] = "in_progress", 40
            return
        for needle, message in (sc.get("fail") or {}).items():
            if needle in card["_prompt"]:
                card.update(status="failed", progress=0,
                            error={"message": message, "type": "server_error", "code": 500})
                return
        left = int(sc.get("polls") or 0)
        if left and card.get("_polls", 0) < left:
            card["_polls"] = card.get("_polls", 0) + 1
            card["status"], card["progress"] = "in_progress", 16 + 60 * card["_polls"] // left
            return
        card.update(status="completed", progress=100, width=672, height=1184)

    def _dispatch(self, req):
        m = self
        try:
            body = req.rfile.read(int(req.headers.get("Content-Length") or 0)) if req.command == "POST" else b""
            path = urllib.parse.urlparse(req.path).path
            m.requests.append((req.command, path, body))
            if req.command == "GET" and path == "/health":
                return m._json(req, {"status": "ok", "ok": True, "ready": True, "version": m.version,
                                     "gpu": "Mock", "vram_free_mb": 1, "vram_total_mb": 1,
                                     "jobs_queued": 0, "jobs_in_progress": 0})
            if req.command == "GET" and path == "/v1/models":
                return m._json(req, {"object": "list", "data": [
                    {"id": i, "object": "model", "owned_by": "tela", "format": "NVFP4", "bytes": 1}
                    for i in m.models]})
            if req.command == "POST" and path == "/v1/videos":
                if m.scenario.get("post_status"):
                    return m._err(req, int(m.scenario["post_status"]), "prompt", "mock rejected the job")
                doc = json.loads(body.decode("utf-8"))
                m.posts.append(doc)
                if not str(doc.get("prompt") or "").strip():
                    return m._err(req, 400, "prompt",
                                  "render payload requires non-empty 'prompt' a string")
                if int(doc.get("frames") or 0) < 5:
                    return m._err(req, 400, "frames", "'frames' must be >= 5 for video generation")
                with m._lock:
                    m._seq += 1
                    jid = f"vid_{m._seq:04d}"
                frames = int(doc["frames"])
                card = {"id": jid, "object": "video", "model": doc.get("model", "tela"),
                        "status": "queued", "progress": 0, "created_at": int(time.time()),
                        "completed_at": None, "elapsed_s": 0.0,
                        "size": f"{doc.get('width')}x{doc.get('height')}", "frames": frames,
                        "seconds": round(frames / 24, 2), "error": None, "_prompt": doc["prompt"]}
                if m.scenario.get("drop_after_submit"):
                    return m._json(req, card, status=202)       # 收下了，但任务卡随即消失
                m.jobs[jid] = card
                return m._json(req, card, status=202)
            parts = path.split("/")
            if len(parts) >= 4 and parts[1] == "v1" and parts[2] == "videos":
                jid, rest = urllib.parse.unquote(parts[3]), [p for p in parts[4:] if p]
                with m._lock:
                    card = m.jobs.get(jid)
                    if req.command == "DELETE" and not rest:
                        if card is None:
                            return m._err(req, 404, "id", f"video job not found: {jid}")
                        if card["status"] == "in_progress":
                            return m._err(req, 409, "id", "cannot delete a video job while in_progress")
                        del m.jobs[jid]
                        return m._json(req, {"id": jid, "object": "video.deleted", "deleted": True})
                if card is None:
                    return m._err(req, 404, "id", f"video job not found: {jid}")
                if req.command == "GET" and not rest:
                    if m.scenario.get("get_status"):
                        return m._err(req, int(m.scenario["get_status"]), None, "mock server hiccup")
                    with m._lock:
                        m._advance(card)
                        out = {k: v for k, v in card.items() if not k.startswith("_")}
                    return m._json(req, out)
                if req.command == "GET" and rest == ["content"]:
                    if card["status"] != "completed":
                        return m._err(req, 409, "id", "video job is not completed yet (status="
                                      + card["status"] + ")")
                    data = m.scenario.get("bytes") or m.mp4
                    req.send_response(200)
                    req.send_header("Content-Type", "video/mp4")
                    req.send_header("Content-Length", str(len(data)))
                    req.end_headers()
                    return req.wfile.write(data)
            if req.command == "POST" and path in ("/v1/images/edits", "/v1/images/generations"):
                doc = json.loads(body.decode("utf-8"))
                m.image_posts.append((path, doc))
                if path.endswith("/edits") and not doc.get("refs"):
                    return m._err(req, 400, "image", "at least one 'image' or 'ref' is required for edits")
                if m.scenario.get("image_fail"):
                    return m._err(req, 500, "prompt", "mock image render failed")
                return m._json(req, {"created": int(time.time()),
                                     "data": [{"b64_json": m.scenario.get("image_b64")
                                               or base64.b64encode(m.png).decode()}],
                                     "tela": {"width": doc.get("width"), "height": doc.get("height"),
                                              "seed": doc.get("seed"), "wall_ms": 1}})
            return m._err(req, 404, None, "no route for " + req.command + " " + req.path)
        except Exception as e:  # noqa: BLE001
            try:
                m._err(req, 500, None, repr(e))
            except Exception:
                pass

    def _err(self, req, status, param, message):
        return self._json(req, {"error": {"message": message, "type": "invalid_request_error",
                                          "param": param, "code": status}}, status=status)

    def _json(self, req, obj, status=200):
        body = json.dumps(obj).encode("utf-8")
        req.send_response(status)
        req.send_header("Content-Type", "application/json")
        req.send_header("Content-Length", str(len(body)))
        req.end_headers()
        req.wfile.write(body)


def fake_tela_cli(root: Path, source: str = FAKE_TELA) -> Path:
    """在 root 下造一个假 tela 可执行文件（Windows 用 .bat 包一层），返回它的路径。
    source 是假 tela 的 Python 源码，缺省是标准版（--version / doctor --json / render）。"""
    root.mkdir(parents=True, exist_ok=True)
    script = root / "fake_tela.py"
    script.write_text(source, encoding="utf-8", newline="\n")
    if os.name == "nt":
        exe = root / "tela.bat"
        exe.write_text('@echo off\r\n"%s" -X utf8 "%s" %%*\r\nexit /b %%ERRORLEVEL%%\r\n'
                       % (sys.executable, script), encoding="utf-8", newline="")
    else:
        exe = root / "tela"
        exe.write_text('#!/bin/sh\nexec "%s" -X utf8 "%s" "$@"\n' % (sys.executable, script),
                       encoding="utf-8", newline="\n")
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    return exe


def fake_cli_env(log: Path, mp4: Path | None, png: Path | None, **extra) -> dict:
    env = {"FAKE_TELA_LOG": str(log), "FAKE_TELA_PNG": str(png or ""), "FAKE_TELA_MP4": str(mp4 or "")}
    env.update({k: str(v) for k, v in extra.items()})
    return env


def cli_calls(log: Path) -> list[dict]:
    """假 tela 收到的每次调用：{"argv": [...], "env": {...}, "cwd": ...}。"""
    if not log.is_file():
        return []
    return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x.strip()]


def runner_env(**extra) -> dict:
    """跑 run_all.py 子进程用的环境：关掉自举，清掉可能干扰的 TELA_* 变量，本地地址不走代理。"""
    drop = {"TELA_BASE_URL", "TELA_BIN", "TELA_MODELS", "H3_SKILLPACK_ROOT"}
    env = {k: v for k, v in os.environ.items() if k.upper() not in drop}
    env.update({"H3AV_BOOTSTRAP_DONE": "1", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
                "PYTHONDONTWRITEBYTECODE": "1", "NO_PROXY": "127.0.0.1,localhost",
                "no_proxy": "127.0.0.1,localhost"})
    env.update({k: str(v) for k, v in extra.items()})
    return env


def make_task(root: Path) -> Path:
    """临时任务目录：只放原样的 run_all.py（run.log / .run_state.json 都落在这里，不碰仓库）。"""
    root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(RUNNER, root / "run_all.py")
    return root


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def run_runner(task: Path, *args, env: dict | None = None, timeout: int = 240):
    r = subprocess.run([sys.executable, "-X", "utf8", "-B", "run_all.py", *args], cwd=str(task),
                       env=env or runner_env(), capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def read_log(task: Path) -> str:
    p = task / "run.log"
    return p.read_text(encoding="utf-8") if p.is_file() else ""


def tela_template(name: str = "tela-video-ref2va.json") -> dict:
    return json.loads((TELA_DIR / name).read_text(encoding="utf-8"))


VIDEO_MAP = {
    "prompt": {"node": "1", "field": "prompt", "source": "prompt"},
    "seed": {"node": "1", "field": "seed", "source": "seed"},
    "seconds": {"node": "1", "field": "frames", "source": "seconds", "transform": "seconds_to_frames_17k5"},
    "width": {"node": "1", "field": "width"},
    "height": {"node": "1", "field": "height"},
    "image_input": {"node": "1", "field": "ref_image_{i}", "placeholder_field": "ref_image_{i}"},
    "video_output": {"node": "1"},
}
AUDIO_MAP = {"node": "1", "field": "ref_audio_0", "source": "audio"}
CAPS = {
    "image_slots": 8, "audio_input": "supported",
    "aspect_ratio": {"status": "adjustable", "values": ["9:16"]},
    "megapixels": {"status": "adjustable", "range": {"min": 0.1, "max": 1.0}},
    "fps": {"status": "fixed", "values": [24]},
    "duration": {"status": "adjustable", "max_seconds": 15},
    "subtitles": "unsupported", "dialogue_audio": "supported",
}


def project(scenes, server: str, **extra) -> dict:
    """一份最小的 engine=tela 工程：视频模板已拷进任务目录的 workflow.api.json。
    传入的映射深拷贝一份：用例改自己工程里的映射时，不得污染模块级的 VIDEO_MAP 等常量。"""
    p = {"engine": "tela", "mode": "dance", "server": server, "timeout_s": 60, "poll_s": 0.2,
         "video_workflow": "workflow.api.json", "video_map": copy.deepcopy(VIDEO_MAP),
         "defaults": {"fps": 24},
         "output": {"aspect_ratio": "9:16", "megapixels": 0.8, "fps": 24, "align": 32},
         "capabilities": copy.deepcopy(CAPS),
         "features": {"music_sync": True, "dance_choreography": True, "dialogue_lipsync": False},
         "assets": [], "max_segment_seconds": 15, "scenes": scenes}
    p.update(extra)
    for key in ("video_map", "image_map", "capabilities", "output"):
        if isinstance(p.get(key), (dict, list)):
            p[key] = copy.deepcopy(p[key])
    return p


