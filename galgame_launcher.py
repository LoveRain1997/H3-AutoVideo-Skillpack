#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimal, zero-third-party-dependency Galgame launcher + optional ComfyUI image prefetch.

Run from a generated Galgame project:
    python galgame_launcher.py --project galgame.json

The UI is served locally by Python's standard library. ComfyUI performs image generation;
this script only submits API workflow JSON, polls /history, and downloads image outputs.

本文件要单文件复制进生成工程，因此自带图片任务客户端实现；
客户端统一提供 health / submit / wait / upload_image / download 五个方法，
以后接 Tela 图片链时实现同一组方法即可替换，调用方不用动。
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import mimetypes
import os
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

VERSION = "0.2.0"


def read_json(path: Path, default=None):
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def is_valid_image_file(path: Path) -> bool:
    try:
        if not path.is_file() or path.stat().st_size < 256:
            return False
        with path.open("rb") as f:
            header = f.read(16)
        suffix = path.suffix.lower()
        if header.startswith(b"\x89PNG\r\n\x1a\n"):
            return suffix == ".png"
        if header.startswith(b"\xff\xd8\xff"):
            return suffix in (".jpg", ".jpeg")
        if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
            return suffix == ".webp"
        return False
    except OSError:
        return False


def safe_relative_file(root: Path, value: str) -> Path:
    p = Path(value)
    if p.is_absolute():
        raise ValueError(f"只允许项目目录内的相对路径：{value}")
    resolved = (root / p).resolve()
    if root.resolve() not in resolved.parents and resolved != root.resolve():
        raise ValueError(f"路径越界：{value}")
    return resolved


def resolve_config_file(root: Path, value: str) -> Path:
    if not value:
        raise ValueError("缺少工作流文件路径")
    p = Path(value).expanduser()
    return p.resolve() if p.is_absolute() else safe_relative_file(root, value)


def stable_seed(base: int, asset_id: str) -> int:
    n = int.from_bytes(hashlib.sha256(asset_id.encode("utf-8")).digest()[:4], "big")
    return (int(base) + n) % 2147483647


def node_id_of(node):
    return str(node.get("id", ""))


# ---------------------------------------------------------------------------
# Mock image generator: standard-library-only PNG writer used by --mock-images.
# It never talks to ComfyUI. Purpose: make the whole UI (background / sprites /
# CG / dialogue / branches / saves) visible and testable with distinguishable
# placeholder artwork, with zero third-party dependencies.
# ---------------------------------------------------------------------------
import struct as _struct
import zlib as _zlib


def _hsv_to_rgb(h, s, v):
    h = h % 360
    c = v * s
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = v - c
    if h < 60:
        r, g, b = c, x, 0
    elif h < 120:
        r, g, b = x, c, 0
    elif h < 180:
        r, g, b = 0, c, x
    elif h < 240:
        r, g, b = 0, x, c
    elif h < 300:
        r, g, b = x, 0, c
    else:
        r, g, b = c, 0, x
    return (int((r + m) * 255), int((g + m) * 255), int((b + m) * 255))


def _write_png_rgba(path: Path, width: int, height: int, pixels: bytearray):
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (_struct.pack(">I", len(data)) + tag + data
                + _struct.pack(">I", _zlib.crc32(tag + data) & 0xFFFFFFFF))
    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)  # PNG filter: none
        raw += pixels[y * stride:(y + 1) * stride]
    blob = (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", _struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", _zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b""))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(blob))


def _mock_asset_hue(aid: str) -> int:
    return int(hashlib.sha256(aid.encode("utf-8")).hexdigest()[:4], 16) % 360


def _mock_background(path: Path, aid: str):
    w, h = 960, 540
    px = bytearray(w * h * 4)
    hue = _mock_asset_hue(aid)
    top = _hsv_to_rgb(hue, 0.42, 0.62)
    bottom = _hsv_to_rgb((hue + 28) % 360, 0.68, 0.16)
    cx, cy, radius = int(w * 0.72), int(h * 0.28), int(h * 0.16)
    for y in range(h):
        t = y / (h - 1)
        for x in range(w):
            r = int(top[0] * (1 - t) + bottom[0] * t)
            g = int(top[1] * (1 - t) + bottom[1] * t)
            b = int(top[2] * (1 - t) + bottom[2] * t)
            d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            if d < radius:  # moon / lamp glow so different backgrounds read differently
                k = 1 - d / radius
                r, g, b = min(255, r + int(120 * k)), min(255, g + int(110 * k)), min(255, b + int(90 * k))
            if x % 190 < 10 and y < h * 0.78:  # shelf-like columns
                r, g, b = int(r * 0.62), int(g * 0.62), int(b * 0.62)
            if y > h * 0.8:  # floor
                r, g, b = int(r * 0.55), int(g * 0.55), int(b * 0.55)
            i = (y * w + x) * 4
            px[i], px[i + 1], px[i + 2], px[i + 3] = r, g, b, 255
    _write_png_rgba(path, w, h, px)


def _mock_character(path: Path, aid: str):
    w, h = 420, 860
    px = bytearray(w * h * 4)  # all-zero = fully transparent
    hue = _mock_asset_hue(aid)
    cloth = _hsv_to_rgb(hue, 0.55, 0.66)
    hair = _hsv_to_rgb((hue + 180) % 360, 0.45, 0.32)
    skin = (238, 205, 180)
    pants = _hsv_to_rgb((hue + 20) % 360, 0.5, 0.3)
    cx = w // 2
    for y in range(h):
        for x in range(w):
            col = None
            if ((x - cx) / 78) ** 2 + ((y - int(h * 0.16)) / 96) ** 2 <= 1:  # head
                col = hair if (y < h * 0.13 or (abs(x - cx) > 62 and y < h * 0.20)) else skin
            elif h * 0.30 <= y <= h * 0.66 and abs(x - cx) <= 40 + (y - h * 0.30) * 0.30:  # body
                col = cloth
            elif h * 0.66 < y <= h * 0.96 and (abs(x - cx - 38) < 18 or abs(x - cx + 38) < 18):  # legs
                col = pants
            if col:
                i = (y * w + x) * 4
                px[i], px[i + 1], px[i + 2], px[i + 3] = col[0], col[1], col[2], 255
    _write_png_rgba(path, w, h, px)


def generate_mock_assets(project: "Project", force: bool = False):
    """Create visible placeholder PNGs for every declared asset so the full UI can
    be tested without any ComfyUI service. Returns the list of asset ids written."""
    written = []
    for aid, asset in project.assets.items():
        target = project.asset_path(aid)
        if target.exists() and not force:
            continue
        kind = str(asset.get("kind", "")).lower()
        if "char" in kind or "sprite" in kind or "立绘" in kind:
            _mock_character(target, aid)
        elif "cg" in kind:
            _mock_background(target, aid + "_cg")
        else:
            _mock_background(target, aid)
        written.append(aid)
    return written


class Project:
    def __init__(self, config_path: Path):
        self.config_path = config_path.resolve()
        self.root = self.config_path.parent
        self.data = read_json(self.config_path)
        if not isinstance(self.data, dict):
            raise ValueError("galgame.json 必须是 JSON 对象")
        self.title = (self.data.get("project") or {}).get("title") or self.data.get("title") or "未命名 Galgame"
        self.project_id = (self.data.get("project") or {}).get("id") or self.title
        raw_nodes = self.data.get("nodes", [])
        raw_assets = self.data.get("assets", [])
        if not isinstance(raw_nodes, list) or not all(isinstance(n, dict) for n in raw_nodes):
            raise ValueError("nodes 必须是对象数组")
        if not isinstance(raw_assets, list) or not all(isinstance(a, dict) for a in raw_assets):
            raise ValueError("assets 必须是对象数组")
        if len({node_id_of(n) for n in raw_nodes}) != len(raw_nodes):
            raise ValueError("nodes 中存在重复 id")
        if len({str(a.get("id")) for a in raw_assets}) != len(raw_assets):
            raise ValueError("assets 中存在重复 id")
        self.nodes = {node_id_of(n): n for n in raw_nodes}
        self.assets = {str(a.get("id")): a for a in raw_assets}
        self.start_node = str(self.data.get("start_node") or "")
        self.settings = self.data.get("settings") or {}
        self.image_generation = self.data.get("image_generation") or {}
        self.validate()

    def validate(self):
        if not self.nodes:
            raise ValueError("galgame.json 没有 nodes")
        if self.start_node not in self.nodes:
            raise ValueError(f"start_node 不存在：{self.start_node}")
        for aid, asset in self.assets.items():
            if not aid:
                raise ValueError("assets 中存在缺少 id 的资产")
            if not asset.get("file"):
                asset["file"] = f"assets/{asset.get('kind', 'images')}/{aid}.png"
            safe_relative_file(self.root, asset["file"])
        transitions = {}
        for nid, node in self.nodes.items():
            if not nid:
                raise ValueError("nodes 中存在缺少 id 的节点")
            if node.get("type", "dialogue") not in ("dialogue", "narration", "choice", "end"):
                raise ValueError(f"节点 {nid} type 不支持：{node.get('type')}")
            if not isinstance(node.get("text", ""), str):
                raise ValueError(f"节点 {nid} 的 text 必须是字符串")
            self.node_sound(nid)
            self.node_sound(nid,"bgm_file")
            self.node_sound(nid,"voice_file",allow_missing=True)
            target = node.get("next")
            transitions[nid] = []
            if target:
                if str(target) not in self.nodes:
                    raise ValueError(f"节点 {nid} 的 next 指向不存在节点：{target}")
                transitions[nid].append(str(target))
            choices = node.get("choices", []) or []
            if node.get("type") == "choice" and not choices:
                raise ValueError(f"choice 节点 {nid} 没有可用 choices")
            choice_ids = [str(c.get("id", "")) for c in choices]
            if len(set(choice_ids)) != len(choice_ids) or any(not x for x in choice_ids):
                raise ValueError(f"节点 {nid} 的 choice id 缺失或重复")
            for choice in choices:
                target = choice.get("target", choice.get("next"))
                if not target or str(target) not in self.nodes:
                    raise ValueError(f"节点 {nid} 的分支 {choice.get('id')} 指向不存在节点：{target}")
                transitions[nid].append(str(target))
            for aid in self.node_asset_ids(node):
                if aid not in self.assets:
                    raise ValueError(f"节点 {nid} 引用了不存在的图片资产：{aid}")
        # Fail early on orphan nodes: every authored story node must be reachable from start_node.
        reachable, todo = set(), [self.start_node]
        while todo:
            nid = todo.pop()
            if nid in reachable:
                continue
            reachable.add(nid)
            todo.extend(transitions.get(nid, []))
        orphaned = sorted(set(self.nodes) - reachable)
        if orphaned:
            raise ValueError("存在从 start_node 无法到达的剧情节点：" + ", ".join(orphaned))
        # Route-state validation catches choice nodes whose requirements can never be met.
        route_todo = deque([(self.start_node, {})])
        route_seen = set()
        while route_todo:
            nid, flags = route_todo.popleft()
            node = self.nodes[nid]
            flags = dict(flags)
            flags.update(node.get("set_flags") or {})
            flags_key = tuple(sorted((str(k), json.dumps(v, sort_keys=True, ensure_ascii=False))
                                     for k, v in flags.items()))
            key = (nid, flags_key)
            if key in route_seen:
                continue
            route_seen.add(key)
            visible = self.visible_choices(node, flags)
            if node.get("type") == "choice" and not visible:
                raise ValueError(f"choice 节点 {nid} 在当前可达路线状态下没有可选分支，请检查 requires/flags")
            if node.get("next"):
                route_todo.append((str(node["next"]), dict(flags)))
            for choice in visible:
                next_flags = dict(flags)
                next_flags.update(choice.get("set_flags") or {})
                route_todo.append((str(choice.get("target", choice.get("next"))), next_flags))

    @staticmethod
    def node_asset_ids(node):
        out = []
        for key in ("background", "cg"):
            if node.get(key):
                out.append(str(node[key]))
        for char in node.get("characters", []) or []:
            if char.get("sprite"):
                out.append(str(char["sprite"]))
        return out

    def node_sound(self,nid,key="sfx_file",allow_missing=False):
        value=self.nodes.get(nid,{}).get(key)
        if not value:
            return None
        path=safe_relative_file(self.root,value)
        if path.suffix.lower()!=".wav" or (not allow_missing and not path.is_file()):
            raise ValueError("节点音效需为工程内 WAV")
        return path

    def asset_path(self, aid: str) -> Path:
        return safe_relative_file(self.root, self.assets[aid]["file"])

    def assets_for_node(self, nid: str):
        return self.node_asset_ids(self.nodes[nid])

    def visible_choices(self, node, flags):
        out = []
        for choice in node.get("choices", []) or []:
            req = choice.get("requires") or {}
            if all(flags.get(k) == v for k, v in req.items()):
                out.append(choice)
        return out


class GameState:
    def __init__(self, project: Project):
        self.project = project
        self.current_node = project.start_node
        self.flags = {}
        self.history = []
        self.choice_history = []
        self.started = False

    def snapshot(self):
        return {"version": 1, "project_id": self.project.project_id,
                "current_node": self.current_node, "flags": self.flags,
                "history": self.history, "choice_history": self.choice_history,
                "started": self.started, "saved_at": time.strftime("%Y-%m-%d %H:%M:%S")}

    def restore(self, data):
        if data.get("project_id") != self.project.project_id:
            raise ValueError("存档项目 ID 不匹配")
        nid = str(data.get("current_node", self.project.start_node))
        if nid not in self.project.nodes:
            raise ValueError(f"存档中的剧情节点不存在：{nid}")
        self.current_node = nid
        self.flags = dict(data.get("flags") or {})
        self.history = list(data.get("history") or [])
        self.choice_history = list(data.get("choice_history") or [])
        self.started = bool(data.get("started", True))

    def start_new(self):
        self.current_node = self.project.start_node
        self.flags = {}
        self.history = []
        self.choice_history = []
        self.started = True
        self._enter(self.current_node)

    def _enter(self, nid):
        self.current_node = str(nid)
        self.history.append(self.current_node)
        node = self.project.nodes[self.current_node]
        self.flags.update(node.get("set_flags") or {})

    def advance(self):
        node = self.project.nodes[self.current_node]
        choices = self.project.visible_choices(node, self.flags)
        if choices:
            raise ValueError("当前节点需要先选择分支")
        target = node.get("next")
        if not target:
            raise ValueError("当前已经是剧情末尾")
        self._enter(str(target))

    def choose(self, choice_id):
        node = self.project.nodes[self.current_node]
        choice = next((c for c in self.project.visible_choices(node, self.flags)
                       if str(c.get("id")) == str(choice_id)), None)
        if not choice:
            raise ValueError("分支不存在或当前条件不允许选择")
        self.flags.update(choice.get("set_flags") or {})
        self.choice_history.append({"node": self.current_node, "choice_id": str(choice_id),
                                    "label": choice.get("label", "")})
        self._enter(str(choice.get("target", choice.get("next"))))


def _local_images():
    if (Path(__file__).parent / "tools/local_image.py").is_file():
        from tools import local_image
    else:
        import local_image
    return local_image


class ComfyClient:
    def __init__(self, base_url: str, timeout_s=900, poll_s=2):
        self.base = _local_images().local_url(base_url.rstrip("/"))
        self.timeout_s = float(timeout_s)
        self.poll_s = float(poll_s)
        self.client_id = uuid.uuid4().hex

    def request(self, path, data=None, method="GET", headers=None, timeout=60):
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers or {})
        with _local_images().open_local(req, timeout=timeout) as r:
            return r.read()

    def health(self):
        try:
            self.request("/system_stats", timeout=3)
            return True
        except Exception:
            return False

    def submit(self, graph):
        _local_images().check_graph(graph)
        payload = json.dumps({"prompt": graph, "client_id": self.client_id}).encode("utf-8")
        try:
            raw = self.request("/prompt", payload, "POST", {"Content-Type": "application/json"}, 120)
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"ComfyUI 提交失败 HTTP {e.code}: {e.read().decode('utf-8','replace')[:1200]}")
        result = json.loads(raw.decode("utf-8"))
        if result.get("node_errors"):
            raise RuntimeError("ComfyUI node_errors: " + json.dumps(result["node_errors"], ensure_ascii=False))
        if not result.get("prompt_id"):
            raise RuntimeError("ComfyUI 未返回 prompt_id: " + json.dumps(result, ensure_ascii=False)[:1000])
        return str(result["prompt_id"])

    def history(self, prompt_id):
        raw = self.request("/history/" + urllib.parse.quote(prompt_id), timeout=20)
        data = json.loads(raw.decode("utf-8"))
        return data.get(prompt_id) or (next(iter(data.values())) if data else None)

    def wait(self, prompt_id):
        start = time.time()
        while time.time() - start < self.timeout_s:
            item = self.history(prompt_id)
            if item:
                status = item.get("status") or {}
                status_str = status.get("status_str") or status.get("status") or ""
                if status_str in ("error", "failed"):
                    raise RuntimeError("ComfyUI 执行失败: " + json.dumps(status, ensure_ascii=False)[:1500])
                outputs = item.get("outputs") or {}
                if outputs:
                    return outputs
                if status_str in ("success", "completed"):
                    raise RuntimeError("ComfyUI 报告完成，但 outputs 为空")
            time.sleep(self.poll_s)
        raise TimeoutError(f"等待 ComfyUI 超时：{prompt_id}")

    def upload_image(self, path: Path):
        boundary = "----Galgame" + uuid.uuid4().hex
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{path.name}\"\r\n"
                f"Content-Type: {ctype}\r\n\r\n").encode() + path.read_bytes() + (
                f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n"
                f"--{boundary}--\r\n").encode()
        raw = self.request("/upload/image", body, "POST",
                           {"Content-Type": f"multipart/form-data; boundary={boundary}"}, 120)
        out = json.loads(raw.decode("utf-8"))
        if not out.get("name"):
            raise RuntimeError("ComfyUI 上传参考图没有返回文件名")
        return out["name"]

    def download(self, info, target: Path):
        query = urllib.parse.urlencode({"filename": info["filename"],
                                        "subfolder": info.get("subfolder", ""),
                                        "type": info.get("type", "output")})
        raw = self.request("/view?" + query, timeout=120)
        if len(raw) < 256:
            raise RuntimeError("下载的图片文件过小，拒绝标记成功")
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            expected_ext = {".png"}
        elif raw.startswith(b"\xff\xd8\xff"):
            expected_ext = {".jpg", ".jpeg"}
        elif raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
            expected_ext = {".webp"}
        else:
            raise RuntimeError("ComfyUI /view 返回内容不是可识别的 PNG/JPEG/WebP 图片")
        if target.suffix.lower() not in expected_ext:
            raise RuntimeError(f"输出图片格式与资产路径扩展名不一致：数据要求 {sorted(expected_ext)}，文件名为 {target.name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)

    @staticmethod
    def pick_image(outputs, node_id=None):
        if node_id:
            node = outputs.get(str(node_id)) or {}
            if node.get("images"):
                return node["images"][0]
            raise RuntimeError(f"指定输出节点 {node_id} 没有 images 产物")
        for node in outputs.values():
            if node.get("images"):
                return node["images"][0]
        raise RuntimeError("ComfyUI outputs 中没有 images 产物")


# ---------- Tela 图片通道 ----------
# galgame 是单文件部署，起一个常驻 serve 要多管一个进程和一份显存；出图本来就是一任务一张，
# cli 通道（tela render 一次一图）的失败边界更清楚：退出码、产物缺失、产物不是图片都能立刻判。
# 参数纪律与 Runner 的 TelaCliClient 一致（同一张模板、同一套 flag、同样带单窗参数）。
TELA_IMAGE_CLASS = "TelaImage"
TELA_IMAGE_EXT_SET = (".png", ".jpg", ".jpeg", ".webp")
# tela render 的 --ref 按扩展名认输入类型，其它扩展名直接拒绝
TELA_REF_EXT_SET = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


def tela_slot_order(keys, prefix):
    """ref_image_0 / ref_image_1 / ref_image_10 按数字序，不能按字符串序（10 会排在 1 前面）。"""
    picked = []
    for k in keys:
        if not str(k).startswith(prefix):
            continue
        tail = str(k)[len(prefix):]
        picked.append((int(tail) if tail.isdigit() else 10 ** 6, k))
    return [k for _, k in sorted(picked)]


class TelaImageClient:
    """图片任务客户端的 Tela 实现（health / submit / wait / upload_image / download）。

    submit 是同步的：tela render 跑完才返回 job id，wait 立刻拿到产物。这不是取巧——
    cli 通道没有引擎侧队列，分两次查只会让「进程已退出但状态没记」的窗口更大。
    """

    name = "tela"
    transport = "cli"

    def __init__(self, tela_bin, workdir, models_dir="", timeout_s=900,
                 window_frames=39, window_rope="global"):
        self.tela_bin = str(tela_bin)
        self.workdir = Path(workdir)
        self.models_dir = str(models_dir or "")
        self.timeout_s = float(timeout_s)
        self.window_frames = int(window_frames)
        self.window_rope = str(window_rope)
        self._jobs = {}
        self._n = 0

    # ---- 进程 ----
    def _run(self, args, timeout=None):
        env = dict(os.environ)
        env["NO_COLOR"] = "1"          # 纯文本日志：预览 HUD 只在终端才开
        if self.models_dir:
            env["TELA_MODELS"] = self.models_dir
        try:
            proc = subprocess.run([self.tela_bin, *args], stdin=subprocess.DEVNULL,
                                  capture_output=True, timeout=timeout or self.timeout_s, env=env)
        except FileNotFoundError as e:
            raise RuntimeError(f"找不到 tela 可执行文件：{self.tela_bin}（{e}）") from e
        except subprocess.TimeoutExpired as e:
            raise TimeoutError(f"tela 超时未结束（{self.timeout_s:g}s）：{self.tela_bin}") from e
        out = (proc.stdout or b"").decode("utf-8", "replace")
        err = (proc.stderr or b"").decode("utf-8", "replace")
        return proc.returncode, out, err

    def health(self):
        try:
            rc, _, _ = self._run(["--version"], timeout=60)
            return rc == 0
        except Exception:
            return False

    def version(self):
        try:
            rc, out, err = self._run(["--version"], timeout=60)
        except Exception:
            return ""
        text = (out or err).strip()
        return text.splitlines()[0] if rc == 0 and text else ""

    # ---- 契约 ----
    def upload_image(self, path: Path):
        # cli 通道读本机文件，没有上传这一步；返回绝对路径即可（调用方只拿它填槽）
        return str(Path(path).resolve())

    def submit(self, graph):
        nid, node = self._single_tela_node(graph)
        ins = dict(node.get("inputs") or {})
        if int(ins.get("frames") or 1) != 1:
            raise ValueError(f"图片模板的 frames 必须是 1（实际 {ins.get('frames')}）；多帧是视频模板")
        for key in ("width", "height"):
            v = ins.get(key)
            if isinstance(v, int) and not isinstance(v, bool) and v > 0 and v % 32:
                raise ValueError(f"{key}={v} 不是 32 的倍数（Tela 硬约束）；请在资产或模板里对齐到 32")
        self._n += 1
        tag = hashlib.sha1(json.dumps(ins, sort_keys=True, ensure_ascii=False)
                           .encode("utf-8")).hexdigest()[:12] + f"-{self._n:04d}"
        out = self.workdir / "out" / (tag + ".png")
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists():
            out.unlink()               # tela 对已存在的 -o 会改名避让，绝不复用旧文件
        prompt_file = self.workdir / "prompts" / (tag + ".txt")
        prompt_file.parent.mkdir(parents=True, exist_ok=True)
        prompt_file.write_text(str(ins.pop("prompt", "") or ""), encoding="utf-8")
        args = ["render", "--window-frames", str(self.window_frames),
                "--window-rope", self.window_rope]
        neg = str(ins.pop("prompt_neg", "") or "")
        if neg:
            neg_file = self.workdir / "prompts" / (tag + ".neg.txt")
            neg_file.write_text(neg, encoding="utf-8")
            args += ["--prompt-neg", "@" + neg_file.as_posix()]
        for k in tela_slot_order(ins, "ref_image_"):
            ref = str(ins.pop(k) or "")
            if not ref:
                continue
            # 参考图可带 :WxH 尺寸后缀（Tela 语法），Windows 盘符里也有冒号，只剥尾部尺寸
            bare = re.sub(r":\d+x\d+$", "", ref)
            if Path(bare).suffix.lower() not in TELA_REF_EXT_SET:
                raise ValueError(f"参考图 {ref} 的扩展名 Tela 不认（只收 {TELA_REF_EXT_SET}）")
            args += ["--ref", ref]
        for key in ("checkpoint", "quant", "image_vae", "sampler", "cfg", "shift", "spark",
                    "steps", "seed", "frames", "width", "height", "audio"):
            v = ins.pop(key, None)
            if v is None or v == "" or (key == "steps" and not v):
                continue
            flag = "--" + key.replace("_", "-")
            if key == "quant":
                # quant 是 "dit=bf16,vae-video-dec=int8" 这种成对串，Tela 要逐项一个 flag
                for part in [t.strip() for t in str(v).split(",") if t.strip()]:
                    args += ["--quant", part]
                continue
            args += [flag, str(v)]
        leftovers = {k: v for k, v in ins.items() if v not in (None, "", [])}
        if leftovers:
            raise ValueError(f"图片模板里有 Tela 不认识/本客户端未接的字段：{sorted(leftovers)}"
                             "——宁可直接报错，也不静默丢掉参数")
        args += ["--prompt", "@" + prompt_file.as_posix(), "-o", out.as_posix()]
        rc, stdout, stderr = self._run(args)
        if rc != 0:
            tail = (stderr or stdout).strip().splitlines()[-1:] or ["（无输出）"]
            raise RuntimeError(f"tela render 退出码 {rc}：{tail[0][:600]}")
        if not out.is_file() or out.stat().st_size < 512:
            raise RuntimeError(f"tela render 没有产出有效图片（退出码 0，产物 {out.name} 缺失或过小）")
        jid = f"{nid}~tela-{tag}"
        self._jobs[jid] = {"nid": nid, "out": out}
        return jid

    def wait(self, job_id):
        job = self._jobs.get(job_id)
        if not job:
            raise RuntimeError(f"未知的 Tela 图片任务：{job_id}")
        return {str(job["nid"]): {"images": [{"filename": str(job["out"]),
                                              "subfolder": "", "type": "tela"}]}}

    def download(self, info, target: Path):
        src = Path(str((info or {}).get("filename") or ""))
        if not src.is_file():
            raise RuntimeError(f"Tela 产物不存在：{src}")
        raw = src.read_bytes()
        if raw[:8] != b"\x89PNG\r\n\x1a\n" and raw[:2] != b"\xff\xd8" and raw[:4] != b"RIFF":
            raise RuntimeError("Tela 产物不是可识别的 PNG/JPEG/WebP 图片")
        if target.suffix.lower() not in TELA_IMAGE_EXT_SET:
            raise RuntimeError(f"资产路径扩展名不支持：{target.name}（只收 {TELA_IMAGE_EXT_SET}）")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)

    @staticmethod
    def pick_image(outputs, node_id=None):
        return ComfyClient.pick_image(outputs, node_id)

    @staticmethod
    def _single_tela_node(graph):
        if not isinstance(graph, dict) or not graph:
            raise ValueError("生图工作流必须是 Tela 模板 JSON（一个 TelaImage 节点）")
        nodes = [n for n in graph.values() if isinstance(n, dict) and n.get("class_type") == TELA_IMAGE_CLASS]
        if len(nodes) != 1:
            raise ValueError(f"Tela 图片模板必须恰好一个 {TELA_IMAGE_CLASS} 节点，实际 {len(nodes)} 个")
        nid = next(k for k, v in graph.items() if isinstance(v, dict) and v is nodes[0])
        return str(nid), nodes[0]


def image_engine_of(project: Project) -> str:
    """本工程出图走哪个引擎。没声明按 ComfyUI。"""
    ig = project.image_generation or {}
    declared = str(ig.get("engine") or ig.get("image_engine") or
                   (read_json(project.root / "project.json", {}) or {}).get("image_engine") or "").strip().lower()
    return declared if declared in ("comfyui", "tela") else "comfyui"


def resolve_tela_bin(project: Project, tela_bin=None):
    ig = project.image_generation or {}
    tela = ig.get("tela") or {}
    policy = read_json(project.root / "execution-policy.json", {}) or {}
    for cand in (tela_bin, tela.get("bin"), policy.get("tela_bin"), os.environ.get("TELA_BIN")):
        if cand and Path(str(cand)).is_file():
            return str(Path(str(cand)))
    return str(tela_bin or tela.get("bin") or policy.get("tela_bin") or os.environ.get("TELA_BIN") or "")


def resolve_image_client(project: Project, base_url=None, tela_bin=None, interactive=True):
    """按工程声明造图片客户端。返回 (client, 描述串)；没有可用后端时 client 为 None。"""
    if image_engine_of(project) != "tela":
        url = resolve_comfy_url(project, base_url, interactive=interactive)
        if not url:
            return None, "comfyui（未发现可用服务）"
        ig = project.image_generation
        return (ComfyClient(url, ig.get("timeout_s", 900), ig.get("poll_s", 2)), url)

    ig = project.image_generation or {}
    tela = ig.get("tela") or {}
    bin_path = resolve_tela_bin(project, tela_bin)
    if not bin_path or not Path(bin_path).is_file():
        raise RuntimeError("图片引擎是 tela，但找不到 tela 可执行文件；"
                           "在 galgame.json 的 image_generation.tela.bin、"
                           "execution-policy.json 的 tela_bin 或环境变量 TELA_BIN 里给一个真实路径")
    workdir = tela.get("workdir") or str(project.root / ".tela-work")
    client = TelaImageClient(bin_path, workdir, models_dir=tela.get("models") or os.environ.get("TELA_MODELS", ""),
                             timeout_s=ig.get("timeout_s", 900))
    if not client.health():
        raise RuntimeError(f"tela 不可用：{bin_path}（--version 非 0）")
    return client, client.version() or "tela"


def resolve_comfy_url(project: Project, cli_url=None, interactive=True):
    ig = project.image_generation
    if cli_url:
        explicit = ComfyClient(str(cli_url).rstrip("/"), ig.get("timeout_s", 900), ig.get("poll_s", 2))
        if explicit.health():
            return str(cli_url).rstrip("/")
        print(f"显式指定的 ComfyUI 地址不可达：{cli_url}；后台生图关闭，Galgame 继续运行。")
        return None
    candidates = []
    if os.environ.get("COMFYUI_BASE_URL"):
        candidates.append(os.environ["COMFYUI_BASE_URL"])
    if ig.get("base_url"):
        candidates.append(ig["base_url"])
    policy = read_json(project.root / "execution-policy.json", {}) or {}
    if policy.get("base_url"):
        candidates.append(policy["base_url"])
    candidates.extend(ig.get("extra_candidates") or [])
    candidates.extend(["http://127.0.0.1:8188", "http://localhost:8188"])
    seen, found = set(), []
    for url in candidates:
        url = str(url).strip().rstrip("/")
        norm = url.replace("http://localhost:", "http://127.0.0.1:")
        if not url or norm in seen:
            continue
        seen.add(norm)
        client = ComfyClient(url, ig.get("timeout_s", 900), ig.get("poll_s", 2))
        if client.health():
            found.append(url)
    if len(found) == 1:
        chosen = found[0]
    elif len(found) > 1:
        if not interactive:
            return None
        print("发现多个可用 ComfyUI 服务：")
        for i, url in enumerate(found, 1):
            print(f"  [{i}] {url}")
        try:
            chosen = found[int(input("请选择地址编号，回车使用第 1 个：").strip() or "1") - 1]
        except Exception:
            return None
    else:
        if not interactive or not __import__("sys").stdin.isatty():
            print("没有发现 ComfyUI 服务或当前无交互终端；Galgame 仍可启动，后台生图关闭。")
            return None
        print("没有发现 ComfyUI 服务。Galgame 仍可启动，但不会预生成新图片。")
        entered = input("输入 ComfyUI 地址启用后台生图，直接回车跳过：\n> ").strip().rstrip("/")
        if not entered:
            return None
        if not entered.startswith(("http://", "https://")):
            print("地址格式不正确，后台生图已关闭。")
            return None
        client = ComfyClient(entered, ig.get("timeout_s", 900), ig.get("poll_s", 2))
        if not client.health():
            print("地址无法连接，后台生图已关闭。")
            return None
        chosen = entered
    if chosen:
        policy.update({"base_url": chosen, "auto_discovery": True})
        try:
            write_json(project.root / "execution-policy.json", policy)
        except Exception as ex:
            print(f"WARN 写入 execution-policy.json 失败：{ex}", file=sys.stderr)
    return chosen


def validate_workflow(project: Project):
    ig = project.image_generation
    workflow_path = resolve_config_file(project.root, ig.get("workflow_api", ""))
    map_path = resolve_config_file(project.root, ig.get("workflow_map", ""))
    graph = read_json(workflow_path)
    mapping = read_json(map_path)
    if not isinstance(graph, dict) or not graph or any(not isinstance(v, dict) or "class_type" not in v for v in graph.values()):
        raise ValueError("生图工作流必须是 ComfyUI API 格式 JSON")
    if not isinstance(mapping, dict) or not mapping.get("prompt") or not mapping.get("image_output"):
        raise ValueError("workflow_map 至少需要 prompt 和 image_output 映射")
    for key in ("prompt", "seed", "width", "height", "aspect_ratio", "megapixels", "image_input", "image_output"):
        spec = mapping.get(key)
        if not isinstance(spec, dict) or not spec.get("node"):
            continue
        nid = str(spec["node"])
        if nid not in graph:
            raise ValueError(f"映射 {key} 指向不存在的节点：{nid}")
        field = spec.get("field")
        if field and key != "image_output" and field not in (graph[nid].get("inputs") or {}) and not spec.get("placeholder_field"):
            raise ValueError(f"映射 {key} 字段不存在：{nid}.{field}")
    out = mapping.get("image_output") or {}
    if out.get("node") and str(out["node"]) not in graph:
        raise ValueError("image_output 指向的节点不存在")
    # 以图生图门：存在变体资产（canonical_asset_id/variant_of）时，必须声明 image_input
    variants = [a for a in project.assets.values()
                if a.get("canonical_asset_id") or a.get("variant_of")]
    if variants and not (mapping.get("image_input") or {}).get("node"):
        raise ValueError(
            f"项目有 {len(variants)} 个变体资产需要以图生图，但 workflow_map 没有 image_input 映射；"
            "请在工作流中映射参考图输入节点（支持 placeholder_field 多槽）")
    return graph, mapping, sha256_file(workflow_path), sha256_file(map_path)


def make_workflow(project: Project, graph, mapping, asset, client: ComfyClient):
    # Official generation loads Skillpack tools in require_generation_review().
    if __package__ or (Path(__file__).parent / "tools/asset_canvas.py").is_file():
        from tools.asset_canvas import purpose_size, set_native_size
    else:
        from asset_canvas import purpose_size, set_native_size
    g = copy.deepcopy(graph)
    # 按用途对齐原生画布（与 IMAGE_GEN.md 规格表一致）：角色锚点/立绘 1440×1440，
    # 场景锚点/背景/CG 2560×1440；显式 width/height/aspect_ratio/megapixels 优先。
    role = asset.get("asset_role") or asset.get("role") or asset.get("kind")
    size = purpose_size({**asset, "asset_role": role})
    if size:
        set_native_size(g, size)
    def set_value(key, value):
        spec = mapping.get(key) or {}
        if not spec.get("node") or not spec.get("field") or value is None:
            return
        nid, field = str(spec["node"]), spec["field"]
        if nid not in g or field not in (g[nid].get("inputs") or {}):
            raise ValueError(f"参数映射失效：{key} -> {nid}.{field}")
        g[nid]["inputs"][field] = value
    set_value("prompt", asset.get("prompt", ""))
    base_seed = int(project.image_generation.get("seed", 20261203))
    set_value("seed", int(asset.get("seed", stable_seed(base_seed, asset["id"]))))
    for key in ("width", "height", "aspect_ratio", "megapixels"):
        if key in asset and not size:
            if not isinstance(mapping.get(key), dict) or not mapping[key].get("node"):
                raise ValueError(f"资产 {asset['id']} 指定了 {key}，但工作流映射没有该动态参数；请移除该参数或补充真实映射")
            set_value(key, asset[key])
    # 以图生图：变体自动把母版图作为第一张参考图（image_input 槽由 workflow_map 声明）
    master_ref = canonical_of(project, asset["id"])
    refs_sources = list(asset.get("refs") or [])
    if master_ref:
        if master_ref not in project.assets:
            raise ValueError(f"资产 {asset['id']} 的母版 {master_ref} 不存在")
        mf = project.asset_path(master_ref)
        if not is_valid_image_file(mf):
            raise FileNotFoundError(f"资产 {asset['id']} 的母版 {master_ref} 未准备；禁止无图降级")
        refs_sources.insert(0, str(mf.relative_to(project.root)))
    # 去重：母版可能在 refs 里已声明，按绝对路径归一
    seen_refs, dedup = set(), []
    for ref in refs_sources:
        key = str((project.root / ref).resolve()) if not Path(ref).is_absolute() else str(Path(ref).resolve())
        if key not in seen_refs:
            seen_refs.add(key); dedup.append(ref)
    refs_sources = dedup
    refs = []
    for ref in refs_sources:
        p = safe_relative_file(project.root, ref)
        if not p.is_file():
            raise FileNotFoundError(f"资产 {asset['id']} 的参考图不存在：{ref}")
        refs.append(client.upload_image(p))
    # switch_by_refs：一张工作流同时服务锚点图（无 refs=文生图）与变体图（有 refs=图生图），
    # 按 refs 有无切潜在源开关；主参考槽（image_input.primary_slot）随 refs 摘/接——
    # 无 refs 摘除主槽让底料桩图链（14→6）不可达，有 refs 接回缩放链。
    # 注意：画布尺寸只决定生成像素，不改变参考条件——有 refs 时必须走 TextEncodeQwenImage21
    # 参考 latent（switch=false），不能被 set_native_size 选中的空 latent 覆盖。
    sw = mapping.get("switch_by_refs") or {}
    if isinstance(sw, dict) and sw.get("node"):
        g[str(sw["node"])].setdefault("inputs", {})[sw.get("field", "switch")] = (
            sw.get("with_refs", False) if refs else sw.get("without_refs", True))
    im_cfg = mapping.get("image_input") or {}
    slots_cfg = mapping.get("image_input_slots") or {}
    prim, scale = im_cfg.get("primary_slot"), im_cfg.get("scale_node")
    if prim and slots_cfg.get("node"):
        sink = g[str(slots_cfg["node"])].setdefault("inputs", {})
        if refs and scale:
            sink[str(prim)] = [str(scale), 0]
        elif not refs:
            sink.pop(str(prim), None)
    im = mapping.get("image_input") or {}
    if refs and not im.get("node"):
        raise ValueError(f"资产 {asset['id']} 提供了参考图，但 workflow_map 未定义 image_input；拒绝静默丢弃参考图")
    if refs and im.get("node"):
        nid = str(im["node"])
        inputs = g[nid].setdefault("inputs", {})
        if im.get("placeholder_field"):
            pattern = im["placeholder_field"]
            for i in range(16):
                field_name = pattern.replace("{i}", str(i))
                if i < len(refs):
                    if field_name not in inputs:
                        raise ValueError(f"工作流 {nid} 没有参考图输入槽 {field_name}")
                    inputs[field_name] = refs[i]
                else:
                    inputs.pop(field_name, None)
        else:
            if len(refs) > 1 and not mapping.get("image_input_slots"):
                raise ValueError(f"资产 {asset['id']} 有 {len(refs)} 张参考图，但工作流只映射了单图输入；请提供 image_input_slots 多槽映射")
            field = im.get("field", "image")
            if field not in inputs:
                raise ValueError(f"工作流 {nid} 没有参考图输入字段 {field}")
            inputs[field] = refs[0]
    # 多参考图：第一张走 image_input 单槽，其余按 image_input_slots 动态扩
    # 与 tools/gen_image.wire_reference 同口径：第 2 张起裸 LoadImage 直连编码器槽（与 CF 工作流本体一致）
    slots = mapping.get("image_input_slots") or {}
    if refs and slots.get("node") and len(refs) > 1:
        start = int(slots.get("start_index", 2))
        pattern = slots.get("placeholder_field") or slots.get("field") or "image"
        nid = str(slots["node"])
        nxt = max(int(k) for k in g if k.isdigit()) + 1
        for j, ref in enumerate(refs[1:], start=start):
            lid = str(nxt)
            nxt += 1
            g[lid] = {"class_type": "LoadImage", "inputs": {"image": ref},
                      "_meta": {"title": f"参考图 {j + 1}"}}
            g[nid].setdefault("inputs", {})[pattern.replace("{i}", str(j))] = [lid, 0]
    return g


# ---------------------------------------------------------------------------
# Visual assets: canonical (master) + variants, image-to-image reference chain
# ---------------------------------------------------------------------------

def canonical_of(project: Project, aid: str):
    """Return the master asset id for a variant, or None if aid is already canonical."""
    asset = project.assets.get(aid) or {}
    for key in ("canonical_asset_id", "variant_of"):
        ref = asset.get(key)
        if ref and ref != aid:
            return str(ref)
    return None


def asset_kind_checks(project: Project):
    """Structural quality gate for asset reference chain. Returns problem strings."""
    problems = []
    assets = project.assets
    for aid, a in assets.items():
        kind = a.get("kind")
        master = canonical_of(project, aid)
        if master:
            if master not in assets:
                problems.append(f"资产 {aid} 的母版 {master} 不存在")
            else:
                mkind = assets[master].get("kind")
                # 锚点 kind (character_anchor/scene_anchor) 与变体 kind (character/background) 算同类
                norm = lambda k: "character" if k in ("character", "character_anchor") else (
                    "background" if k in ("background", "scene_anchor") else k)
                if norm(kind) != norm(mkind):
                    problems.append(f"资产 {aid}({kind}) 与母版 {master}({mkind}) 类别不一致；变体必须同类别")
        if a.get("owner_id") and master and assets.get(master):
            mowner = assets[master].get("owner_id")
            if mowner and mowner != a.get("owner_id"):
                problems.append(f"资产 {aid} 的 owner_id 与母版 {master} 不一致（换脸/换场景风险）")
        if a.get("variant_of") or a.get("canonical_asset_id"):
            # A variant must declare a real reference image (the master's file), either
            # directly in refs or via the master's asset id with is_canonical upstream.
            refs = a.get("refs") or []
            if not refs and not (assets.get(master) or {}).get("is_canonical"):
                problems.append(f"变体 {aid} 没有 refs 参考图，且母版 {master} 未标记 is_canonical；无法保证一致性")
    # node reference kind checks: background must be background, character must be character
    for nid, node in project.nodes.items():
        bg = node.get("background")
        if bg and bg in assets and assets[bg].get("kind") not in ("background", "cg"):
            problems.append(f"节点 {nid} 的 background={bg} 指向 {assets[bg].get('kind')} 资产（应为 background/cg）")
        cg = node.get("cg")
        if cg and cg in assets and assets[cg].get("kind") != "cg":
            problems.append(f"节点 {nid} 的 cg={cg} 指向 {assets[cg].get('kind')} 资产（应为 cg）")
        for ch in node.get("characters") or []:
            sp = ch.get("sprite") if isinstance(ch, dict) else None
            if sp and sp in assets and assets[sp].get("kind") != "character":
                problems.append(f"节点 {nid} 的立绘 {sp} 指向 {assets[sp].get('kind')} 资产（应为 character）")
    return problems


def order_by_master(project: Project, aids):
    """Topological-ish order: canonical masters before their variants (stable otherwise)."""
    remaining = list(aids)
    out, seen = [], set()
    while remaining:
        progressed = False
        for aid in list(remaining):
            master = canonical_of(project, aid)
            if master and master in remaining and master not in seen:
                continue
            out.append(aid); seen.add(aid); remaining.remove(aid); progressed = True
        if not progressed:  # cycle: keep deterministic order, gate will flag via canonical check
            out.extend(remaining); break
    return out




class PrefetchManager:
    def __init__(self, project: Project, client: Optional[ComfyClient], workflow_info=None, generate_mode="near"):
        self.project = project
        # 生成范围：near=按剧情可达前批（默认）；all=全部资产；正整数=开局预生成张数
        self.generate_mode = generate_mode
        self.client = client
        self.workflow_info = workflow_info
        self.enabled = bool(client and workflow_info and project.image_generation.get("enabled", True))
        self.batch_size = max(1, int(project.image_generation.get("batch_size", 4)))
        self.lookahead_nodes = max(1, int(project.image_generation.get("lookahead_nodes", 8)))
        self.state_path = project.root / ".galgame_asset_state.json"
        self.state = read_json(self.state_path, {}) or {}
        self.pending = deque()
        self.queued = set()
        self.active = None
        self.lock = threading.Condition()
        self.stop_flag = False
        self.last_error = ""
        self.state_lock = threading.RLock()
        if self.enabled:
            self.thread = threading.Thread(target=self._worker, name="Galgame-CF-Prefetch", daemon=True)
            self.thread.start()

    def _save(self):
        with self.state_lock:
            write_json(self.state_path, self.state)

    def _fingerprint(self, asset):
        graph, mapping, wf_hash, map_hash = self.workflow_info
        refs = []
        # Include the automatically injected canonical image, not just explicit refs.
        # The same canonical-first order and deduplication as make_workflow.
        sources = list(asset.get("refs") or [])
        master = canonical_of(self.project, asset["id"])
        if master:
            if master in self.project.assets:
                sources.insert(0, str(self.project.asset_path(master).relative_to(self.project.root)))
            else:
                refs.append("MISSING_MASTER:" + master)
        seen = set()
        for ref in sources:
            p = safe_relative_file(self.project.root, ref)
            key = str(p.resolve())
            if key in seen:
                continue
            seen.add(key)
            refs.append(sha256_file(p) if p.is_file() else "MISSING:" + str(ref))
        material = {"workflow": wf_hash, "map": map_hash, "prompt": asset.get("prompt"),
                    "seed": asset.get("seed", stable_seed(self.project.image_generation.get("seed", 20261203), asset["id"])),
                    "refs": refs, "width": asset.get("width"), "height": asset.get("height"),
                    "aspect_ratio": asset.get("aspect_ratio"), "megapixels": asset.get("megapixels")}
        return sha256_bytes(json.dumps(material, sort_keys=True, ensure_ascii=False).encode())

    def plan(self, current_node, flags=None):
        """BFS over reachable story nodes; explores only branches allowed by current flags.
        generate_mode: 'near' 走可达前批；'all' 返回全部资产；正整数按张数截断。"""
        mode = str(self.generate_mode).lower()
        if mode == "all":
            return order_by_master(self.project, list(self.project.assets.keys()))
        flags = flags or {}
        todo = deque([(str(current_node), 0, dict(flags))])
        seen_states, ordered_assets = set(), []
        while todo and len(seen_states) < self.lookahead_nodes:
            nid, depth, path_flags = todo.popleft()
            if nid not in self.project.nodes:
                continue
            node = self.project.nodes[nid]
            path_flags = dict(path_flags)
            path_flags.update(node.get("set_flags") or {})
            flag_key = tuple(sorted((str(k), json.dumps(v, sort_keys=True, ensure_ascii=False))
                                    for k, v in path_flags.items()))
            state_key = (nid, flag_key)
            if state_key in seen_states:
                continue
            seen_states.add(state_key)
            for aid in self.project.assets_for_node(nid):
                if aid not in ordered_assets:
                    ordered_assets.append(aid)
            if node.get("next"):
                todo.append((str(node["next"]), depth + 1, dict(path_flags)))
            for choice in self.project.visible_choices(node, path_flags):
                target = choice.get("target", choice.get("next"))
                if target:
                    next_flags = dict(path_flags)
                    next_flags.update(choice.get("set_flags") or {})
                    todo.append((str(target), depth + 1, next_flags))
        ordered_assets = order_by_master(self.project, ordered_assets)
        limit = self.batch_size
        if str(self.generate_mode).isdigit():
            limit = max(1, int(self.generate_mode))
        return ordered_assets[:limit]

    def refresh(self, current_node, flags=None):
        if not self.enabled:
            return
        wanted = self.plan(current_node, flags)
        new = []
        with self.state_lock:
            for aid in wanted:
                asset = self.project.assets[aid]
                target = self.project.asset_path(aid)
                fp = self._fingerprint(asset)
                entry = self.state.get(aid) or {}
                if is_valid_image_file(target) and entry.get("fingerprint") == fp and entry.get("status") == "completed":
                    continue
                if is_valid_image_file(target) and (not entry or entry.get("source") == "preexisting_file" or asset.get("is_canonical") or asset.get("kind") in ("character_anchor", "scene_anchor")):
                    # Preserve existing user assets and canonical masters even when metadata changes.
                    # An authorized replacement must be a separate asset/file, not regeneration here.
                    self.state[aid] = {"fingerprint": fp, "status": "completed", "file": str(target.relative_to(self.project.root)),
                                       "source": "preexisting_file", "updated_at": time.time()}
                    self._save()
                    continue
                if entry.get("fingerprint") == fp and entry.get("status") in ("unknown", "failed"):
                    continue
                # Keep still-needed pending assets when the route horizon is recalculated.
                new.append((aid, fp))
        with self.lock:
            # Recheck active + state while committing the refreshed queue. This closes two races:
            # (1) a pending item may become active during planning; (2) an active item may finish
            # after the first state snapshot. Neither case may enqueue a duplicate generation.
            filtered = []
            with self.state_lock:
                for aid, fp in new:
                    if aid == self.active:
                        continue
                    entry = self.state.get(aid) or {}
                    if entry.get("fingerprint") == fp and entry.get("status") == "completed" \
                            and is_valid_image_file(self.project.asset_path(aid)):
                        continue
                    if entry.get("fingerprint") == fp and entry.get("status") in ("unknown", "failed"):
                        continue
                    filtered.append((aid, fp))
            self.pending = deque(filtered)
            self.queued = {aid for aid, _ in filtered}
            self.lock.notify_all()

    def _worker(self):
        graph, mapping, wf_hash, map_hash = self.workflow_info
        while True:
            with self.lock:
                while not self.pending and not self.stop_flag:
                    self.lock.wait(timeout=1)
                if self.stop_flag:
                    return
                aid, fp = self.pending.popleft()
                self.queued.discard(aid)
                self.active = aid
            try:
                self._generate(aid, fp, graph, mapping)
            except Exception as e:
                self.last_error = f"{aid}: {e}"
                with self.state_lock:
                    self.state[aid] = {"fingerprint": fp, "status": "failed", "error": str(e), "updated_at": time.time()}
                    self._save()
            finally:
                with self.lock:
                    self.active = None

    def _generate(self, aid, fp, graph, mapping):
        asset = self.project.assets[aid]
        target = self.project.asset_path(aid)
        with self.state_lock:
            previous = self.state.get(aid) or {}
        if is_valid_image_file(target) and (not previous or previous.get("source") == "preexisting_file" or asset.get("is_canonical") or asset.get("kind") in ("character_anchor", "scene_anchor")):
            with self.state_lock:
                self.state[aid] = {"fingerprint": fp, "status": "completed", "file": str(target.relative_to(self.project.root)),
                                   "source": "preexisting_file", "updated_at": time.time()}
                self._save()
            return
        # 变体必须等母版落盘才能以图生图；母版未就绪则本轮跳过，下轮 refresh 再排
        master = canonical_of(self.project, aid)
        if master and not self.project.asset_path(master).is_file():
            print(f"[Galgame] {aid} 等母版 {master} 生成后再以图生图，本轮跳过")
            return
        with self.state_lock:
            entry = dict(self.state.get(aid) or {})
        prompt_id = None
        if entry.get("fingerprint") == fp and entry.get("status") == "submitted" and entry.get("prompt_id"):
            prompt_id = entry["prompt_id"]
        elif entry.get("fingerprint") == fp and entry.get("status") == "intent":
            with self.state_lock:
                self.state[aid] = {"fingerprint": fp, "status": "unknown", "error": "上次提交前中断，禁止盲目重复提交", "updated_at": time.time()}
                self._save()
            return
        if not prompt_id:
            with self.state_lock:
                self.state[aid] = {"fingerprint": fp, "status": "intent", "updated_at": time.time()}
                self._save()
            rendered = make_workflow(self.project, graph, mapping, asset, self.client)
            prompt_id = self.client.submit(rendered)
            with self.state_lock:
                self.state[aid] = {"fingerprint": fp, "status": "submitted", "prompt_id": prompt_id, "updated_at": time.time()}
                self._save()
        outputs = self.client.wait(prompt_id)
        info = self.client.pick_image(outputs, (mapping.get("image_output") or {}).get("node"))
        self.client.download(info, target)
        with self.state_lock:
            self.state[aid] = {"fingerprint": fp, "status": "completed", "file": str(target.relative_to(self.project.root)),
                               "prompt_id": prompt_id, "updated_at": time.time()}
            self.last_error = ""
            self._save()

    def status(self):
        with self.state_lock:
            entries = list(self.state.values())
            completed_assets = sorted(aid for aid, entry in self.state.items()
                                      if entry.get("status") == "completed"
                                      and aid in self.project.assets
                                      and is_valid_image_file(self.project.asset_path(aid)))
        counts = {k: sum(1 for e in entries if e.get("status") == k)
                  for k in ("completed", "submitted", "failed", "unknown")}
        with self.lock:
            counts["queued"] = len(self.pending)
            active = self.active
        counts["active"] = active
        counts["enabled"] = self.enabled
        counts["last_error"] = self.last_error
        counts["completed_assets"] = completed_assets
        return counts

    def stop(self):
        with self.lock:
            self.stop_flag = True
            self.lock.notify_all()


# ---------------------------------------------------------------------------
# Standard Galgame format export: Ren'Py script.rpy.
# Grammar quoted from the Ren'Py quickstart: define Image/Character, label start,
# scene/show at left|center|right, say statements, menu: / jump / $ flags, return.
# A self-check quality gate must pass before any export is served (fail loudly,
# never hand the user a half-broken script).
# ---------------------------------------------------------------------------
def _renpy_name(value, prefix=""):
    out = []
    for ch in str(value):
        out.append(ch if (ch.isascii() and (ch.isalnum() or ch == "_")) else "_")
    name = "".join(out)
    if not name or name[0].isdigit():
        name = "_" + name
    return prefix + name


def _renpy_str(text):
    s = str(text).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return '"' + s + '"'


def _renpy_flag_key(key):
    return _renpy_name(key, prefix="fl_")


def _renpy_flag_value(value):
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, (int, float)):
        return str(value)
    return _renpy_str(value)


def build_renpy_script(project: "Project") -> str:
    used_labels = set()

    def label_for(nid):
        base, n = _renpy_name(nid), 1
        name = base
        while name in used_labels or name == "start":
            name = f"{base}_{n}"
            n += 1
        used_labels.add(name)
        return name

    labels = {str(nid): label_for(nid) for nid in project.nodes}
    speakers = {}

    def speaker_var(name):
        if name not in speakers:
            speakers[name] = f"spk_{len(speakers) + 1}"
        return speakers[name]

    for node in project.nodes.values():
        sp = str(node.get("speaker") or "")
        if node.get("type", "dialogue") == "dialogue" and sp:
            speaker_var(sp)

    lines = []
    for aid, asset in project.assets.items():
        lines.append(f"define {_renpy_name(aid)} = Image({_renpy_str(asset.get('file'))})")
    for sp, var in speakers.items():
        lines.append(f"define {var} = Character({_renpy_str(sp)})")
    lines.append("")
    # 收集所有 flag 键（节点级/选项级 set_flags + requires）并声明默认值，
    # 否则 Ren'Py 在运行时遇到未初始化的 flag 比较会报错。
    flag_keys = set()
    for n in project.nodes.values():
        flag_keys.update((n.get("set_flags") or {}).keys())
        for c in (n.get("choices") or []):
            flag_keys.update((c.get("set_flags") or {}).keys())
            flag_keys.update((c.get("requires") or {}).keys())
    for k in sorted(flag_keys):
        lines.append(f"default {_renpy_flag_key(k)} = None")
    if flag_keys:
        lines.append("")
    # 运行设置落脚本头：存档槽数与自动存档（对齐 settings；Ren'Py 引擎配置层）。
    settings = project.settings or {}
    slots = settings.get("save_slots")
    if slots:
        lines.append(f"define config.save_slots = {int(slots)}")
    if settings.get("autosave", True):
        lines.append("define config.has_autosave = True")
    lines.append("")
    lines.append("label start:")
    lines.append(f"    jump {labels[str(project.start_node)]}")
    lines.append("")
    prev_sprites = set()
    for nid, node in project.nodes.items():
        lines.append(f"label {labels[str(nid)]}:")
        kind = node.get("type", "dialogue")
        bg_ref = node.get("cg") or node.get("background")
        cg_ref = node.get("cg")
        cg_asset = project.assets.get(str(cg_ref)) if cg_ref else None
        # 与 HTML 运行端一致：fullscreen CG 已含人物，不再叠加角色立绘。
        cg_fullscreen = bool(cg_asset and cg_asset.get("cg_mode") == "fullscreen")
        if bg_ref:
            lines.append(f"    scene {_renpy_name(bg_ref)}")
        chars = node.get("characters", []) or []
        cur_sprites = []
        if not cg_fullscreen:
            for c in chars:
                if c.get("sprite"):
                    cur_sprites.append(str(c["sprite"]))
        cur_set = set(cur_sprites)
        # 退场/换表情：隐藏上一节点在场、本节点已不再保留的立绘。
        # fullscreen CG 或无立绘节点会清空上一节点全部立绘。
        for old in sorted(prev_sprites - cur_set):
            lines.append(f"    hide {_renpy_name(old)}")
        prev_sprites = cur_set
        for c in chars:
            sp = str(c.get("sprite") or "")
            if sp and sp in cur_set:
                pos = str(c.get("position", "center"))
                pos = pos if pos in ("left", "right", "center") else "center"
                lines.append(f"    show {_renpy_name(sp)} at {pos}")
        text = str(node.get("text", ""))
        sp = str(node.get("speaker") or "")
        if node.get("voice_file"):
            lines.append(f"    voice {_renpy_str(node['voice_file'])}")
        if kind == "dialogue" and sp and sp in speakers:
            lines.append(f"    {speakers[sp]} {_renpy_str(text)}")
        else:
            lines.append(f"    {_renpy_str(text)}")
        if kind == "end":
            lines.append("    return")
            lines.append("")
            continue
        # 导出时必须保留所有带 requires 的选项：visible_choices(node, {})
        # 会按空 flags 提前过滤条件分支，编译成 Ren'Py if 的选项根本到不了导出。
        # 运行时可见性由生成的 `if <requires>` 承担（flags 在运行时才有值）。
        choices = list(node.get("choices") or [])
        for k, v in (node.get("set_flags") or {}).items():
            lines.append(f"    $ {_renpy_flag_key(k)} = {_renpy_flag_value(v)}")
        if choices:
            lines.append("    menu:")
            for c in choices:
                cond = " and ".join(
                    f"{_renpy_flag_key(k)} == {_renpy_flag_value(v)}"
                    for k, v in (c.get("requires") or {}).items())
                suffix = f" if {cond}" if cond else ""
                lines.append(f"        {_renpy_str(c.get('label', '继续'))}{suffix}:")
                for k, v in (c.get("set_flags") or {}).items():
                    lines.append(f"            $ {_renpy_flag_key(k)} = {_renpy_flag_value(v)}")
                target = str(c.get("target", c.get("next")))
                lines.append(f"            jump {labels[target]}")
        elif node.get("next"):
            lines.append(f"    jump {labels[str(node['next'])]}")
        else:
            lines.append("    return")
        lines.append("")
    script = "\n".join(lines).rstrip() + "\n"
    problems = renpy_export_selfcheck(script, project)
    if problems:
        raise ValueError("导出自检未通过（质量门）： " + "; ".join(problems))
    return script


def renpy_export_selfcheck(script: str, project: "Project"):
    """Export quality gate: structural completeness of the generated .rpy.
    Returns a list of problems; empty list = pass."""
    problems = []
    defined = set(re.findall(r"^define (\w+) = Image\(", script, re.M))
    labels = set(re.findall(r"^label (\w+):", script, re.M))
    jumps = set(re.findall(r"jump (\w+)", script))
    if "start" not in labels:
        problems.append("缺少 label start 入口")
    dangling = jumps - labels
    if dangling:
        problems.append("悬空 jump: " + ", ".join(sorted(dangling)))
    shown = set(re.findall(r"^(?:scene|show) (\w+)", script, re.M))
    missing = shown - defined
    if missing:
        problems.append("scene/show 引用了未定义 image: " + ", ".join(sorted(missing)))
    menu_count = len(re.findall(r"^    menu:", script, re.M))
    choice_nodes = sum(1 for n in project.nodes.values()
                       if n.get("type") != "end" and (n.get("choices") or []))
    if menu_count != choice_nodes:
        problems.append(f"menu 块数 {menu_count} 与 choice 节点数 {choice_nodes} 不一致")
    return_count = len(re.findall(r"^    return$", script, re.M))
    terminal = sum(1 for n in project.nodes.values()
                   if n.get("type") == "end" or (n.get("type") != "end"
                                                 and not n.get("next")
                                                 and not (n.get("choices") or [])))
    if return_count != terminal:
        problems.append(f"return 数 {return_count} 与结局节点数 {terminal} 不一致")
    unreachable = set(labels) - {"start"} - jumps
    if unreachable:
        problems.append("没有 jump 指向的孤立 label: " + ", ".join(sorted(unreachable)))
    # fullscreen CG 节点不得叠加角色立绘（对齐 HTML 运行端 cg_mode=fullscreen）。
    label_map = {str(nid): _renpy_name(nid) for nid in project.nodes}
    blocks: dict = {}
    current = None
    for line in script.splitlines():
        m = re.match(r"^label (\w+):", line)
        if m:
            current = m.group(1)
            blocks[current] = []
        elif current is not None:
            blocks[current].append(line)
    for nid, node in project.nodes.items():
        cg_ref = node.get("cg")
        if not cg_ref:
            continue
        asset = project.assets.get(str(cg_ref))
        if asset and asset.get("cg_mode") == "fullscreen":
            block = blocks.get(label_map[str(nid)], [])
            if any(re.match(r"^\s*show \w+", ln) for ln in block):
                problems.append(f"fullscreen CG 节点 {nid} 仍叠加了角色立绘")
    return problems


def fill_quality_gate(project: "Project"):
    """Generation-time quality gate (2026-12-03): the AI must run `--check-filled`
    on a filled project before delivery. Blocks placeholder residue and the
    structural sloppiness that structure checks cannot see.
    Returns a list of problems; empty list = pass."""
    problems = []
    blob = json.dumps(project.data, ensure_ascii=False)
    if "【模板占位" in blob:
        problems.append("仍存在【模板占位：…】文本——模板未填充，禁止交付")
    if str(project.project_id) == "template-project":
        problems.append("project.id 仍是 template-project，未按用户故事重命名")
    for nid, node in project.nodes.items():
        kind = node.get("type", "dialogue")
        if kind == "dialogue" and not str(node.get("speaker") or "").strip():
            problems.append(f"dialogue 节点 {nid} 缺 speaker")
        if not str(node.get("text") or "").strip():
            problems.append(f"节点 {nid} 缺 text")
        for c in node.get("choices", []) or []:
            if not str(c.get("label") or "").strip():
                problems.append(f"节点 {nid} 的分支 {c.get('id')} 缺 label")
    for aid, asset in project.assets.items():
        prompt = str(asset.get("prompt") or "").strip()
        if not prompt:
            problems.append(f"资产 {aid} 缺 prompt")
    if not project.title or project.title == "【模板占位：游戏标题】":
        problems.append("缺少真实游戏标题")
    # Asset reference chain gate (2026-12-03 P0): kind-correct refs + canonical/variant links
    problems.extend(asset_kind_checks(project))
    return problems


HTML = r'''<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Galgame</title><style>
/* Style references (quoted, not invented):
   - Monogatari engine core CSS (demo.monogatari.io/engine/core/monogatari.css, MIT):
     text-box{background-color:var(--main-color);position:absolute;bottom:0;width:100%;min-height:25%;
              color:var(--text-box-text-color)} with --main-color:rgba(0,0,0,.5), text #fff,
     [data-content=name]{color:var(--character-name-color)} (#fff, no box),
     choice-container{position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);width:90%;
                      max-height:90%;z-index:11;flex-direction:column} (desktop width:70%),
     choice-container button{border-radius:.5em;margin:1em;padding:.5em;background:var(--main-color);color:#fff}
   - Monogatari official demo skin (demo.monogatari.io/style/main.css):
     button{background:#00acc1;color:#fff} button:hover{background:#00bcd4}
*/
:root{color-scheme:dark;--main-color:rgba(0,0,0,.5);--text-box-text-color:#fff;--character-name-color:#fff;--choice-text-color:#fff;--button-text-color:#f7f7f7;--accent:#00acc1;--accent-hover:#00bcd4}
*{box-sizing:border-box}
body{margin:0;background:#10131b;color:var(--text-box-text-color);font-family:'Open Sans','Noto Sans SC','PingFang SC','Microsoft YaHei',sans-serif;min-height:100vh;display:grid;place-items:center;padding:20px}
#app{width:min(1180px,100%)}
.top{display:flex;justify-content:space-between;align-items:center;margin:0 4px 10px;color:#9c9c9c;font-size:13px}
.top #title{font-size:16px;color:#fff}
.stage{position:relative;aspect-ratio:16/9;min-height:320px;max-height:76vh;overflow:hidden;border-radius:4px;background-color:#000;box-shadow:0 2px 5px rgba(0,0,0,.16),0 2px 5px rgba(0,0,0,.23)}
#bg{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:none}
#empty{position:absolute;inset:0;display:grid;place-items:center;color:rgba(255,255,255,.3);letter-spacing:.4em;text-indent:.4em;font-size:14px}
#shade{display:none}
#sprites{position:absolute;inset:0;pointer-events:none}
#sprites img{position:absolute;bottom:0;max-height:82%;max-width:36%;object-fit:contain;filter:drop-shadow(0 4px 10px rgba(0,0,0,.4))}
.quickbar{position:absolute;top:10px;right:10px;display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end;z-index:12}
.quickbar button{font-size:12px;padding:.4em .9em;background:var(--main-color);color:var(--button-text-color);border:none;border-radius:1em;cursor:pointer;font:inherit}
.quickbar button:hover{background:var(--accent-hover)}
.choices{position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);display:flex;flex-direction:column;justify-content:center;width:90%;max-height:90%;z-index:11;overflow-y:auto}
.choices:empty{display:none}
.choices button{color:var(--choice-text-color);border-radius:.5em;margin:.6em 0;padding:.5em 1em;background:var(--main-color);border:none;text-align:left;cursor:pointer;font:inherit;font-size:clamp(14px,1.6vw,16px);line-height:1.6;transition:background .2s}
.choices button:hover{background:var(--accent-hover)}
#dialogue{position:absolute;left:0;right:0;bottom:0;z-index:10;background-color:var(--main-color);min-height:25%;text-align:left}
#namebox{display:flex;padding:1rem 1rem 0;color:var(--character-name-color)}
#speaker{font-weight:600;letter-spacing:.05em;font-size:15px}
#text{white-space:pre-wrap;margin:0;padding:1rem;line-height:1.85;max-height:10em;overflow-y:auto;font-size:clamp(15px,1.9vw,18px)}
.actions{display:flex;justify-content:flex-end;align-items:center;gap:12px;padding:0 1rem 1rem}
#status{font-size:11px;color:#bdbdbd;margin-right:auto}
button.primary{background:var(--accent);color:#fff;border:none;border-radius:.4em;padding:.5em 1.1em;cursor:pointer;font:inherit;font-size:14px}
button.primary:hover{background:var(--accent-hover)}
#menu{position:absolute;inset:0;z-index:9;display:flex;flex-direction:column;justify-content:center;align-items:center;background:#0b0d14;text-align:center}
#menuTitle{font-size:clamp(28px,5vw,44px);font-weight:600;letter-spacing:.12em;margin:0 0 8px;color:#fff}
#menuInfo{color:#9c9c9c;font-size:13px;margin:0 0 26px;max-width:34em;line-height:1.8}
.menu-btns{display:flex;flex-direction:column;width:min(300px,80%)}
.menu-btns button{background:var(--main-color);color:#fff;border:none;border-radius:.5em;margin:.5em 0;padding:.6em;font:inherit;font-size:15px;letter-spacing:.2em;text-indent:.2em;cursor:pointer;transition:background .2s}
.menu-btns button:hover{background:var(--accent-hover)}
.hidden{display:none!important}
@media(min-width:48em){.choices{width:70%}}
@media(max-width:640px){body{padding:8px}.stage{aspect-ratio:3/4;max-height:84vh}#text{max-height:12em;font-size:15px}.choices{width:94%}#sprites img{max-width:52%}}
</style></head><body><div id="app">
<div class="top"><div id="title">Galgame</div><span>Local · stdlib only · no framework</span></div>
<div class="stage">
  <img id="bg" alt=""><div id="empty">VISUAL NOVEL</div><div id="sprites"></div><div id="shade"></div>
  <div class="quickbar">
    <button onclick="saveGame(1)">存档 1</button><button onclick="saveGame(2)">存档 2</button><button onclick="saveGame(3)">存档 3</button>
    <button onclick="loadGame(1)">读档 1</button><button onclick="loadGame(2)">读档 2</button><button onclick="loadGame(3)">读档 3</button>
    <button onclick="exportRenpy()" title="导出为 Ren'Py 标准 script.rpy">导出 .rpy</button>
    <button onclick="restartGame()">重新开始</button>
  </div>
  <div id="choices" class="choices"></div>
  <section id="dialogue">
    <div id="namebox"><span id="speaker"></span></div>
    <div id="text"></div>
    <div class="actions"><span id="status"></span><button id="replayVoice" style="display:none" onclick="replayVoice()">重播配音</button><button id="next" class="primary" onclick="nextNode()">下一步</button></div>
  </section>
  <div id="menu" class="">
    <h1 id="menuTitle">Galgame</h1>
    <p id="menuInfo">一个简单的故事、选择与存档体验。</p>
    <div class="menu-btns">
      <button class="primary" onclick="startGame('continue')" id="continueBtn">继续游戏</button>
      <button onclick="startGame('new')">开始新游戏</button>
    </div>
  </div>
</div>
<script>
let current=null, boot=null;
async function api(path,body){let r=await fetch(path,{method:body?'POST':'GET',headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});let j=await r.json();if(!r.ok||j.error)throw new Error(j.error||r.statusText);return j}
function showError(e){alert(e.message||String(e))}
function exportRenpy(){window.location.href='/api/export?format=renpy'}
let actx=null;
function tick(){try{if(boot&&!boot.sfx_click)return;actx=actx||new(window.AudioContext||window.webkitAudioContext)();let t=actx.currentTime,o=actx.createOscillator(),g=actx.createGain();o.type='triangle';o.frequency.setValueAtTime(880,t);g.gain.setValueAtTime(.001,t);g.gain.exponentialRampToValueAtTime(.18,t+.008);g.gain.exponentialRampToValueAtTime(.0001,t+.07);o.connect(g);g.connect(actx.destination);o.start(t);o.stop(t+.08)}catch(e){}}
async function init(){try{boot=await api('/api/bootstrap');document.title=boot.title;document.getElementById('title').textContent=boot.title;document.getElementById('menuTitle').textContent=boot.title;document.getElementById('menuInfo').textContent=(boot.mock_mode?'【模拟图片测试模式】占位背景 / 立绘已就绪，可测试分支与存档。':(boot.has_autosave?'发现自动存档，可以继续上次进度。':'一个简单的故事、选择与存档体验。'));document.getElementById('continueBtn').classList.toggle('hidden',!boot.has_autosave);await pollStatus()}catch(e){showError(e)}}
let nodeSound=null, voiceAudio=null, bgm=null, bgmPath=null;
function replayVoice(){if(!current)return;if(!voiceAudio&&current.node.voice)voiceAudio=new Audio(current.node.voice);if(voiceAudio){try{voiceAudio.currentTime=0}catch(e){}voiceAudio.play().catch(e=>console.warn(e))}}
function enterSound(play=true){
 const track=current.node.bgm;
 if(track!==bgmPath){
   if(bgm)bgm.pause();
   bgm=null;bgmPath=track;
   if(track){bgm=new Audio(track);bgm.loop=true;bgm.volume=.35;bgm.play().catch(e=>{bgmPath=null;console.warn(e)})}
 }
 if(nodeSound){nodeSound.pause();nodeSound=null}
 if(voiceAudio){voiceAudio.pause();voiceAudio=null}
 if(play && current.node.sfx){nodeSound=new Audio(current.node.sfx);nodeSound.play().catch(e=>console.warn(e))}
 if(play && current.node.voice){voiceAudio=new Audio(current.node.voice);voiceAudio.play().catch(e=>console.warn('voice not ready',e))}
}
async function startGame(mode){try{current=await api('/api/start',{mode});document.getElementById('menu').classList.add('hidden');enterSound(mode==='new');render();}catch(e){showError(e)}}
function render(){if(!current)return;let n=current.node;document.getElementById('speaker').textContent=n.speaker||'';document.getElementById('namebox').style.visibility=n.speaker?'visible':'hidden';document.getElementById('text').textContent=n.text||'';let bg=document.getElementById('bg'),empty=document.getElementById('empty');if(current.background_url){bg.src=current.background_url+'?t='+Date.now();bg.style.display='block';empty.style.display='none'}else{bg.style.display='none';empty.style.display='grid'}
let sprites=document.getElementById('sprites');sprites.innerHTML='';(current.characters||[]).forEach(c=>{if(c.url){let im=document.createElement('img');im.src=c.url+'?t='+Date.now();im.alt=c.name||'';if(c.position==='left'){im.style.left='8%'}else if(c.position==='right'){im.style.right='8%'}else{im.style.left='50%';im.style.transform='translateX(-50%)'}sprites.appendChild(im)}});
let choices=document.getElementById('choices');choices.innerHTML='';(n.choices||[]).forEach(c=>{let b=document.createElement('button');b.textContent=c.label;b.onclick=()=>choose(c.id);choices.appendChild(b)});document.getElementById('next').classList.toggle('hidden',(n.choices||[]).length>0||!n.next);document.getElementById('next').textContent=n.type==='end'?'已到结局':'下一步';document.getElementById('replayVoice').style.display=n.voice?'inline-block':'none';pollStatus()}
async function nextNode(){try{tick();current=await api('/api/next',{});enterSound(true);render()}catch(e){showError(e)}}
async function choose(id){try{tick();current=await api('/api/choose',{choice_id:id});enterSound(true);render()}catch(e){showError(e)}}
async function saveGame(slot){try{await api('/api/save',{slot});alert('已保存到存档 '+slot)}catch(e){showError(e)}}
async function loadGame(slot){try{current=await api('/api/load',{slot});document.getElementById('menu').classList.add('hidden');enterSound(false);render()}catch(e){showError(e)}}
async function restartGame(){if(!confirm('确定重新开始？当前进度会保留在存档槽，但自动存档会更新。'))return;try{current=await api('/api/start',{mode:'new'});document.getElementById('menu').classList.add('hidden');enterSound(true);render()}catch(e){showError(e)}}
let completedSnapshot='';
async function pollStatus(){try{let s=await api('/api/status');let t=boot&&boot.mock_mode?'模拟图片测试模式 · 无 ComfyUI':(s.enabled?`图片后台准备中 · 已完成 ${s.completed} · 排队 ${s.queued}${s.active?' · 正在生成':''}${s.last_error?' · 最近错误：'+s.last_error.slice(0,70):''}`:'图片预生成未启用');document.getElementById('status').textContent=t;let snap=(s.completed_assets||[]).join('|');if(current&&snap!==completedSnapshot){completedSnapshot=snap;current=await api('/api/view');render(false)}}catch(e){}}
setInterval(pollStatus,3500);init();
</script></body></html>'''


class App:
    def __init__(self, project: Project, state: GameState, prefetch: PrefetchManager):
        self.project = project
        self.state = state
        self.prefetch = prefetch
        self.lock = threading.RLock()
        self.autosave_path = project.root / "saves" / "autosave.json"
        self.save_dir = project.root / "saves"
        self.last_completed = set()
        if self.autosave_path.is_file():
            try:
                self.state.restore(read_json(self.autosave_path))
            except Exception as e:
                print(f"[Galgame] 自动存档读取失败，将从头开始：{e}")

    def autosave(self):
        if self.project.settings.get("autosave", True) and self.state.started:
            write_json(self.autosave_path, self.state.snapshot())

    def game_payload(self):
        with self.lock:
            return self._game_payload_unlocked()

    def _game_payload_unlocked(self):
        node = self.project.nodes[self.state.current_node]
        def asset_url(aid):
            if not aid:
                return None
            path = self.project.asset_path(aid)
            return f"/asset/{urllib.parse.quote(aid)}" if is_valid_image_file(path) else None
        # CG 显示模式：fullscreen 时不叠加角色立绘（CG 中已含人物，避免重复叠加）
        cg_id = node.get("cg")
        cg_asset = self.project.assets.get(cg_id) if cg_id else None
        cg_fullscreen = bool(cg_asset and cg_asset.get("cg_mode") == "fullscreen")
        chars = []
        if not cg_fullscreen:
            for c in node.get("characters", []) or []:
                chars.append({"id": c.get("id"), "name": c.get("name", ""),
                              "url": asset_url(c.get("sprite")), "position": c.get("position", "center")})
        view_node = {"id": node["id"], "type": node.get("type", "dialogue"),
                     "speaker": node.get("speaker", ""), "text": node.get("text", ""),
                     "bgm": "/node-bgm/"+urllib.parse.quote(node["bgm_file"],safe="") if node.get("bgm_file") else None,
                     "sfx": "/node-sfx/"+urllib.parse.quote(node["id"],safe="") if node.get("sfx_file") else None,
                     "voice": "/node-voice/"+urllib.parse.quote(node["id"],safe="") if node.get("voice_file") else None,
                     "next": node.get("next"),
                     "choices": [{"id": c.get("id"), "label": c.get("label", "继续")}
                                 for c in self.project.visible_choices(node, self.state.flags)]}
        bg_id = node.get("cg") or node.get("background")
        return {"title": self.project.title, "node": view_node, "background_url": asset_url(bg_id),
                "characters": chars, "flags": self.state.flags,
                "history_length": len(self.state.history)}

    def bootstrap(self):
        return {"title": self.project.title, "has_autosave": self.autosave_path.is_file(),
                "save_slots": 3, "mock_mode": bool(getattr(self.prefetch, "mock_mode", False)),
                "sfx_click": bool(self.project.settings.get("sfx_click", True))}

    def move(self, action, body):
        with self.lock:
            if action == "start":
                if body.get("mode") == "continue" and self.autosave_path.is_file():
                    self.state.restore(read_json(self.autosave_path))
                else:
                    self.state.start_new()
            elif action == "next":
                self.state.advance()
            elif action == "choose":
                self.state.choose(body.get("choice_id"))
            elif action == "save":
                slot = int(body.get("slot", 1))
                self._check_slot(slot)
                write_json(self.save_dir / f"slot_{slot}.json", self.state.snapshot())
            elif action == "load":
                slot = int(body.get("slot", 1))
                self._check_slot(slot)
                path = self.save_dir / f"slot_{slot}.json"
                if not path.is_file():
                    raise ValueError(f"存档槽 {slot} 为空")
                self.state.restore(read_json(path))
            else:
                raise ValueError("未知操作")
            self.autosave()
            if self.state.started:
                self.prefetch.refresh(self.state.current_node, self.state.flags)
            return self.game_payload()

    def _check_slot(self, slot):
        count = 3
        if slot < 1 or slot > count:
            raise ValueError(f"存档槽范围为 1–{count}")


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "GalgameLocal/0.2"
        def log_message(self, fmt, *args):
            return
        def send_bytes(self, data, ctype):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
        def send_json(self, data, status=200):
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)
        def do_GET(self):
            path = urllib.parse.urlparse(self.path).path
            try:
                if path == "/":
                    return self.send_bytes(HTML.encode("utf-8"), "text/html; charset=utf-8")
                if path == "/api/bootstrap":
                    return self.send_json(app.bootstrap())
                if path == "/api/view":
                    with app.lock:
                        if not app.state.started:
                            return self.send_json({"error": "游戏尚未开始"}, 409)
                        return self.send_json(app.game_payload())
                if path == "/api/status":
                    return self.send_json(app.prefetch.status())
                if path.startswith("/node-bgm/"):
                    name=urllib.parse.unquote(path[len("/node-bgm/"):])
                    nid=next((k for k,n in app.project.nodes.items() if n.get("bgm_file")==name),None)
                    if nid is None:
                        return self.send_json({"error":"未登记的 BGM"},404)
                    return self.send_bytes(app.project.node_sound(nid,"bgm_file").read_bytes(),"audio/wav")
                if path.startswith("/node-sfx/"):
                    fp=app.project.node_sound(urllib.parse.unquote(path[len("/node-sfx/"):]))
                    if not fp:
                        return self.send_json({"error":"无节点音效"},404)
                    return self.send_bytes(fp.read_bytes(),"audio/wav")
                if path.startswith("/node-voice/"):
                    fp=app.project.node_sound(urllib.parse.unquote(path[len("/node-voice/"):]),"voice_file",allow_missing=True)
                    if not fp:
                        return self.send_json({"error":"该节点无配音"},404)
                    if not fp.is_file():
                        return self.send_json({"error":"配音候选尚未生成","pending":True},404)
                    return self.send_bytes(fp.read_bytes(),"audio/wav")
                if path.startswith("/asset/"):
                    aid = urllib.parse.unquote(path[len("/asset/"):])
                    if aid not in app.project.assets:
                        return self.send_json({"error": "资产不存在"}, 404)
                    fp = app.project.asset_path(aid)
                    if not is_valid_image_file(fp):
                        return self.send_json({"error": "图片尚未生成或文件格式无效"}, 404)
                    return self.send_bytes(fp.read_bytes(), mimetypes.guess_type(fp.name)[0] or "application/octet-stream")
                if path == "/api/export":
                    fmt = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("format", ["renpy"])[0]
                    if fmt != "renpy":
                        return self.send_json({"error": f"暂不支持导出格式：{fmt}（当前支持 renpy）"}, 400)
                    try:
                        script = build_renpy_script(app.project)
                    except ValueError as e:
                        return self.send_json({"error": str(e)}, 422)
                    data = script.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.send_header("Content-Disposition", 'attachment; filename="script.rpy"')
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                    return
                return self.send_json({"error": "not found"}, 404)
            except Exception as e:
                return self.send_json({"error": str(e)}, 500)
        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length > 1024 * 1024:
                    return self.send_json({"error": "请求过大"}, 413)
                body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
                path = urllib.parse.urlparse(self.path).path
                if path == "/api/start": action = "start"
                elif path == "/api/next": action = "next"
                elif path == "/api/choose": action = "choose"
                elif path == "/api/save": action = "save"
                elif path == "/api/load": action = "load"
                else: return self.send_json({"error": "not found"}, 404)
                result = app.move(action, body)
                return self.send_json(result)
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)
    return Handler


def require_generation_review(project):
    """Production image submission needs current G10; offline/mock playback does not."""
    if project.config_path != (project.root / "galgame.json").resolve():
        raise ValueError("正式出图必须审核实际 galgame.json；不得用其他配置绕过 G10")
    explicit = os.environ.get("H3_SKILLPACK_ROOT")
    roots = ([Path(explicit).expanduser().resolve()] if explicit else
             list(Path(__file__).resolve().parents))
    repo = next((p for p in roots if (p / "tools/check_deliverables.py").is_file() and
                 (p / "tools/review_coverage.py").is_file()), None)
    if repo is None:
        raise ValueError("正式出图需要当前 Skillpack 审核检查器；设置 H3_SKILLPACK_ROOT 后重试。离线播放可用 --no-prefetch")
    sys.path.insert(0, str(repo / "tools"))
    import check_deliverables as gate
    errors = gate.review_execution_errors(project.root, "galgame")
    if errors:
        raise ValueError("G10 审核未完成或已过期：\n" + "\n".join(f"{e['code']}: {e['reason']}" for e in errors))


def main():
    if __import__("sys").version_info < (3, 9):
        raise RuntimeError("Galgame 启动器需要 Python 3.9 或更高版本")
    ap = argparse.ArgumentParser(description="零第三方依赖 Galgame 启动器（可选 ComfyUI 静默图片预生成）")
    ap.add_argument("--project", default="galgame.json", help="Galgame 项目 JSON")
    ap.add_argument("--host", default="127.0.0.1", help="本地 UI 监听地址；默认只监听本机")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--base-url", help="显式指定 ComfyUI HTTP 地址")
    ap.add_argument("--no-prefetch", action="store_true", help="只启动 Galgame，不连接 ComfyUI")
    ap.add_argument("--generate", default="near", metavar="near|all|N",
                    help="图片生成范围：near=按剧情可达前批（默认）；all=全部资产；N=开局预生成 N 张（正整数）")
    ap.add_argument("--mock-images", action="store_true", help="用标准库生成模拟占位背景/立绘/CG，打开 UI 即可测试，无需 ComfyUI")
    ap.add_argument("--mock-force", action="store_true", help="配合 --mock-images，覆盖已存在的图片")
    ap.add_argument("--check", action="store_true", help="检查剧情数据与生图工作流映射，不启动 UI")
    ap.add_argument("--check-filled", action="store_true", help="生成质量门：配合 --check，拦截占位残留/缺 speaker/缺 prompt 等未填充问题")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    gen = str(args.generate).strip().lower()
    if gen not in ("near", "all") and not gen.isdigit():
        print(f"[Galgame] --generate 参数无效：{args.generate}（应为 near / all / 正整数）")
        raise SystemExit(2)
    project = Project(Path(args.project))
    print(f"[Galgame] 项目：{project.title}")
    print(f"[Galgame] 剧情节点：{len(project.nodes)}；图片资产：{len(project.assets)}")
    print(f"[Galgame] 图片生成范围：{gen}（near=可达前批 / all=全部 / N=指定张数）")
    if args.mock_images:
        written = generate_mock_assets(project, force=args.mock_force)
        print(f"[Galgame] 模拟图片模式：已就绪 {len(project.assets)} 张占位图（本次生成 {len(written)} 张），不连接 ComfyUI。")
        args.no_prefetch = True
    workflow_info = None
    if project.image_generation.get("enabled") and project.image_generation.get("workflow_api") and project.image_generation.get("workflow_map"):
        try:
            workflow_info = validate_workflow(project)
            engine = image_engine_of(project)
            print(f"[Galgame] 出图模板与映射检查通过（引擎 {engine}）")
            if not workflow_info[1].get("seed"):
                print("[Galgame] 提示：工作流没有可映射的 seed 输入，图片生成结果可能不可复现。")
        except Exception as e:
            if args.check:
                raise
            print(f"[Galgame] 生图工作流不可用，关闭后台预生成但继续启动游戏：{e}")
    elif project.image_generation.get("enabled"):
        print("[Galgame] 未配置完整生图工作流，游戏可运行，后台预生成关闭")
    if args.check:
        # 资产引用链结构校验（始终执行；--check-filled 还会做内容填充检查）
        chain_problems = asset_kind_checks(project)
        if chain_problems:
            print("[Galgame] 资产引用链问题：")
            for problem in chain_problems:
                print(f"  - {problem}")
            raise SystemExit(1)
        if args.check_filled:
            problems = fill_quality_gate(project)
            if problems:
                print("[Galgame] 填充质量门未通过（生成质量门）——禁止交付：")
                for problem in problems:
                    print(f"  - {problem}")
                raise SystemExit(1)
            print("[Galgame] 填充质量门通过")
        print("[Galgame] 检查通过")
        return
    comfy_url = None
    client = None
    if not args.no_prefetch and workflow_info:
        require_generation_review(project)
        client, backend = resolve_image_client(project, args.base_url, interactive=True)
        comfy_url = backend if image_engine_of(project) != "tela" else None
        print(f"[Galgame] 图片引擎：{backend}")
    state = GameState(project)
    prefetch = PrefetchManager(project, client, workflow_info, generate_mode=gen)
    prefetch.mock_mode = bool(args.mock_images)
    app = App(project, state, prefetch)
    if app.state.started:
        prefetch.refresh(app.state.current_node, app.state.flags)
    else:
        # Warm the opening scene and its near-future assets before the player presses Start.
        prefetch.refresh(project.start_node, {})
    try:
        server = ThreadingHTTPServer((args.host, args.port), make_handler(app))
    except OSError as e:
        print(f"[Galgame] 端口 {args.port} 不可用（{e}），自动申请临时端口。")
        server = ThreadingHTTPServer((args.host, 0), make_handler(app))
    browser_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    url = f"http://{browser_host}:{server.server_port}/"
    print(f"[Galgame] 启动完成：{url}")
    print("[Galgame] UI 无第三方依赖；后台生图不会阻塞阅读。按 Ctrl+C 退出。")
    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\n[Galgame] 正在退出……")
    finally:
        prefetch.stop()
        server.server_close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"[Galgame] 启动失败：{type(exc).__name__}: {exc}")
        raise SystemExit(1)
