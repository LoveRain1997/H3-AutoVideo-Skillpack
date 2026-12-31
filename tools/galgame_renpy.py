#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Galgame 原生 Ren'Py 工程工具（固定 CLI，也由 `h3av galgame` 子命令调用）。

定位：Galgame 路线以 Ren'Py 为默认原生工程格式、运行引擎和最终交付标准。
本模块只做机械与工程事务，不做艺术判断：

- 资产台账 ``task/galgame/assets.json`` 的读取与校验（原 galgame.json 的资产/生图配置段）；
- 图片资产生成能力：ComfyUI / Tela 客户端、workflow 映射与校验、占位图（mock）；
- Ren'Py 工程脚手架：``game/{options,gui,screens,guisupport,characters,script}.rpy``、
  ``game/images``、``game/audio/{music,voice,sfx}``、``game/video``、``distributions/``；
- Ren'Py SDK 定位与 ``lint / run / distribute / web_build`` 调用；
- ``.rpy`` 轻量静态投影（label / scene·show / jump·menu / voice / flags），
  供 visual-plan、配音批处理与门禁消费。语法权威仍是 Ren'Py 引擎的 ``lint``。

用法：
  python tools/galgame_renpy.py init     --project <工程根> [--title 标题]
  python tools/galgame_renpy.py check    --project <工程根> [--filled]
  python tools/galgame_renpy.py starter  --project <工程根> [--force]   # 从 story-master 生成初始 game/script.rpy
  python tools/galgame_renpy.py mock-images --project <工程根> [--force]
  python tools/galgame_renpy.py lint     --project <工程根>
  python tools/galgame_renpy.py run      --project <工程根>
  python tools/galgame_renpy.py build    --project <工程根> [--dest 目录]
  python tools/galgame_renpy.py web-build --project <工程根> [--dest 目录]
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import deque
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

TOOL_VERSION = "1.0.0"
REPO = Path(__file__).resolve().parents[1]
TEMPLATE_GAME_DIR = REPO / "templates" / "galgame-renpy" / "game"

STATE_REL = "task/galgame/.assets-state.json"
STORY_REL = "task/galgame/story-master.json"
ASSETS_REL = "task/galgame/assets.json"
VOICE_MAP_REL = "task/galgame/voice-map.json"
ASSETS_SCHEMA_REL = "schemas/galgame-assets.schema.json"
GAME_SUBDIRS = (
    "game/images",
    "game/audio/music",
    "game/audio/voice",
    "game/audio/sfx",
    "game/video",
    "distributions",
)
SCRIPT_REL = "game/script.rpy"
CHARACTERS_REL = "game/characters.rpy"
# Ren'Py 默认 GUI 模板文件（来自 Ren'Py SDK gui/ 模板，MIT License）。
SCAFFOLD_TEMPLATE_FILES = (
    "options.rpy",
    "gui.rpy",
    "screens.rpy",
    "guisupport.rpy",
)


# ---------------------------------------------------------------------------
# 基础文件工具
# ---------------------------------------------------------------------------
def read_json(path: Path, default=None):
    path = Path(path)
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


IMAGE_TYPES = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}
MOCK_KEY = "H3-AutoVideo-Mock"


def image_status(path: Path, aid=None):
    """Inspect format and decode integrity locally. No visual judgement or external service."""
    path = Path(path)
    if not path.exists():
        return "missing"
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("正式图片校验需要 Pillow") from exc
    try:
        with Image.open(path) as image:
            if image.info.get(MOCK_KEY):
                return "mock"
            if image.format != IMAGE_TYPES.get(path.suffix.lower()) or min(image.size) <= 1:
                return "invalid"
            # Older demo PNGs have no marker. Compare exact generated pixel bytes only.
            if aid and image.mode == "RGBA" and image.format == "PNG":
                if image.size == (420, 860) and image.tobytes() == _mock_character(None, aid):
                    return "mock"
                if image.size == (960, 540) and any(
                        image.tobytes() == _mock_background(None, key) for key in (aid, aid + "_cg")):
                    return "mock"
            image.load()
        return "ready"
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        return "invalid"


def asset_state(project):
    state = read_json(project.root / STATE_REL, {"anchors_confirmed": False, "generated": {}})
    if (not isinstance(state, dict) or not isinstance(state.get("generated", {}), dict)
            or any(not isinstance(row, dict) for row in state.get("generated", {}).values())):
        raise ValueError(f"{STATE_REL} 不是有效的资产状态")
    return state


def safe_relative_file(root: Path, value: str) -> Path:
    p = Path(value)
    if p.is_absolute():
        raise ValueError(f"只允许项目目录内的相对路径：{value}")
    root = Path(root).resolve()
    resolved = (root / p).resolve()
    if root not in resolved.parents and resolved != root:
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


def _local_images():
    try:
        import local_image  # type: ignore
    except ImportError:
        from tools import local_image  # type: ignore
    return local_image


# ---------------------------------------------------------------------------
# 占位图片（标准库 PNG 写出，--mock-images 用；不连 ComfyUI）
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
        raw.append(0)
        raw += pixels[y * stride:(y + 1) * stride]
    blob = (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", _struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"tEXt", MOCK_KEY.encode("ascii") + b"\x00demo")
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
            if d < radius:
                k = 1 - d / radius
                r, g, b = min(255, r + int(120 * k)), min(255, g + int(110 * k)), min(255, min(255, b + int(90 * k)))
            if x % 190 < 10 and y < h * 0.78:
                r, g, b = int(r * 0.62), int(g * 0.62), int(b * 0.62)
            if y > h * 0.8:
                r, g, b = int(r * 0.55), int(g * 0.55), int(b * 0.55)
            i = (y * w + x) * 4
            px[i], px[i + 1], px[i + 2], px[i + 3] = r, g, b, 255
    if path is None:
        return px
    _write_png_rgba(path, w, h, px)


def _mock_character(path: Path, aid: str):
    w, h = 420, 860
    px = bytearray(w * h * 4)
    hue = _mock_asset_hue(aid)
    cloth = _hsv_to_rgb(hue, 0.55, 0.66)
    hair = _hsv_to_rgb((hue + 180) % 360, 0.45, 0.32)
    skin = (238, 205, 180)
    pants = _hsv_to_rgb((hue + 20) % 360, 0.5, 0.3)
    cx = w // 2
    for y in range(h):
        for x in range(w):
            col = None
            if ((x - cx) / 78) ** 2 + ((y - int(h * 0.16)) / 96) ** 2 <= 1:
                col = hair if (y < h * 0.13 or (abs(x - cx) > 62 and y < h * 0.20)) else skin
            elif h * 0.30 <= y <= h * 0.66 and abs(x - cx) <= 40 + (y - h * 0.30) * 0.30:
                col = cloth
            elif h * 0.66 < y <= h * 0.96 and (abs(x - cx - 38) < 18 or abs(x - cx + 38) < 18):
                col = pants
            if col:
                i = (y * w + x) * 4
                px[i], px[i + 1], px[i + 2], px[i + 3] = col[0], col[1], col[2], 255
    if path is None:
        return px
    _write_png_rgba(path, w, h, px)


def generate_mock_assets(project: "Assets", force: bool = False, *, aids=None):
    """Create visible placeholder PNGs for every declared asset (no ComfyUI)."""
    written = []
    for aid in project.assets if aids is None else aids:
        asset = project.assets[aid]
        target = project.asset_path(aid)
        if target.suffix.lower() != ".png":
            continue
        if target.exists() and (not force or image_status(target, aid) != "mock"):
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


# ---------------------------------------------------------------------------
# 资产台账 task/galgame/assets.json
# ---------------------------------------------------------------------------
class Assets:
    """task/galgame/assets.json：资产登记 + 母版/变体链 + 图片生成配置。

    取代原 galgame.json 的 ``assets`` / ``image_generation`` / ``project`` 段；
    可玩节点与演出由 ``game/*.rpy``（Ren'Py 原生脚本）承担。
    """

    def __init__(self, root, assets_path: Optional[Path] = None):
        self.root = Path(root).resolve()
        self.config_path = (Path(assets_path).resolve() if assets_path
                            else (self.root / ASSETS_REL).resolve())
        self.data = read_json(self.config_path)
        if not isinstance(self.data, dict):
            raise ValueError(f"资产台账必须是 JSON 对象：{self.config_path}")
        proj = self.data.get("project") if isinstance(self.data.get("project"), dict) else {}
        self.title = str(proj.get("title") or self.data.get("title") or "未命名 Galgame")
        self.project_id = str(proj.get("id") or self.title)
        raw_assets = self.data.get("assets", [])
        if not isinstance(raw_assets, list) or not all(isinstance(a, dict) for a in raw_assets):
            raise ValueError("assets 必须是对象数组")
        if len({str(a.get("id")) for a in raw_assets}) != len(raw_assets):
            raise ValueError("assets 中存在重复 id")
        self.assets = {str(a.get("id")): a for a in raw_assets}
        self.image_generation = self.data.get("image_generation") or {}
        if not isinstance(self.image_generation, dict):
            raise ValueError("image_generation 必须是对象")
        self.validate()

    def validate(self):
        if not self.assets:
            raise ValueError("assets 为空：至少登记一个资产")
        paths = {}
        for aid, asset in self.assets.items():
            if not aid or aid == "None":
                raise ValueError("assets 中存在缺少 id 的资产")
            if not asset.get("file"):
                asset["file"] = f"game/images/{aid}.png"
            path = self.asset_path(aid)
            if path in paths:
                raise ValueError(f"资产 {aid} 与 {paths[path]} 不能共用输出文件 {asset['file']}")
            paths[path] = aid

    def asset_path(self, aid: str) -> Path:
        return safe_relative_file(self.root, str(self.assets[aid]["file"]))


def load_project(root) -> Assets:
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"工程目录不存在：{root}")
    return Assets(root)


def load_story_master(root):
    doc = read_json(Path(root) / STORY_REL)
    return doc if isinstance(doc, dict) else None


def asset_image_name(asset: dict) -> str:
    """Ren'Py 图像名：优先 renpy_name，否则取 game/images 下文件名（属性以空格分隔）。"""
    name = asset.get("renpy_name")
    if name:
        return " ".join(str(name).lower().split())
    stem = Path(str(asset.get("file") or "")).stem
    return " ".join(stem.replace("_", " ").lower().split())


def image_name_map(project: "Assets") -> dict:
    """Ren'Py 图像名 -> 资产 ID（同图名保留首个）。"""
    out = {}
    for aid, asset in project.assets.items():
        out.setdefault(asset_image_name(asset), aid)
    return out


def canonical_of(project: "Assets", aid: str):
    asset = project.assets.get(aid) or {}
    for key in ("canonical_asset_id", "variant_of"):
        ref = asset.get(key)
        if ref and ref != aid:
            return str(ref)
    return None


def asset_kind_checks(project: "Assets", referenced=None):
    """Structural quality gate for asset registry + canonical/variant chain.

    ``referenced``: optional dict mapping where -> asset id (from .rpy projection).
    Returns problem strings.
    """
    problems = []
    assets = project.assets
    norm = lambda k: "character" if k in ("character", "character_anchor") else (
        "background" if k in ("background", "scene_anchor") else k)
    for aid, a in assets.items():
        if a.get("variant_of") and a.get("canonical_asset_id") not in (None, a["variant_of"]):
            problems.append(f"资产 {aid} 的 variant_of 与 canonical_asset_id 不一致")
        kind = a.get("kind")
        master = canonical_of(project, aid)
        if master:
            if master not in assets:
                problems.append(f"资产 {aid} 的母版 {master} 不存在")
            else:
                mkind = assets[master].get("kind")
                if norm(kind) != norm(mkind):
                    problems.append(f"资产 {aid}({kind}) 与母版 {master}({mkind}) 类别不一致；变体必须同类别")
        if a.get("owner_id") and master and assets.get(master):
            mowner = assets[master].get("owner_id")
            if mowner and mowner != a.get("owner_id"):
                problems.append(f"资产 {aid} 的 owner_id 与母版 {master} 不一致（换脸/换场景风险）")
        if a.get("variant_of") or a.get("canonical_asset_id"):
            refs = a.get("refs") or []
            if not refs and not (assets.get(master) or {}).get("is_canonical"):
                problems.append(f"变体 {aid} 没有 refs 参考图，且母版 {master} 未标记 is_canonical；无法保证一致性")
    for where, aid in (referenced or {}).items():
        if aid not in assets:
            problems.append(f"{where} 引用的资产 {aid} 未登记在 {ASSETS_REL}")
            continue
        if where.startswith("scene:"):
            kind = assets[aid].get("kind")
            if kind not in ("background", "cg", "scene_anchor"):
                problems.append(f"{where} 使用 {aid}（kind={kind}）；场景背景只应用 background/cg 资产")
        elif where.startswith("show:"):
            kind = assets[aid].get("kind")
            if kind not in ("character", "character_anchor"):
                problems.append(f"{where} 使用 {aid}（kind={kind}）；立绘只应用 character/character_anchor 资产")
    return problems


def order_by_master(project: "Assets", aids):
    remaining = list(aids)
    out, seen = [], set()
    while remaining:
        progressed = False
        for aid in list(remaining):
            master = canonical_of(project, aid)
            if master and master in remaining and master not in seen:
                continue
            out.append(aid); seen.add(aid); remaining.remove(aid); progressed = True
        if not progressed:
            out.extend(remaining); break
    return out


# ---------------------------------------------------------------------------
# 图片生成客户端（ComfyUI / Tela），从原 galgame_launcher 迁出
# ---------------------------------------------------------------------------
class ComfyClient:
    def __init__(self, base_url: str, timeout_s=900, poll_s=2):
        self.base = _local_images().local_url(base_url.rstrip("/"))
        self.timeout_s = float(timeout_s)
        self.poll_s = float(poll_s)
        self.client_id = uuid.uuid4().hex
        self._cf_http_state = {"legacy": False}

    def request(self, path, data=None, method="GET", headers=None, timeout=60):
        import cf_http
        return cf_http.request_bytes(
            self.base, path, data=data, method=method, headers=headers,
            timeout=timeout, opener=_local_images().open_local,
            state=self._cf_http_state)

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
        path = Path(path)
        boundary = "----Galgame" + uuid.uuid4().hex
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        data = path.read_bytes()
        filename = f"h3-{sha256_bytes(data)}{path.suffix.lower()}"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{filename}\"\r\n"
                f"Content-Type: {ctype}\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
        raw = self.request("/upload/image", body, "POST",
                           {"Content-Type": f"multipart/form-data; boundary={boundary}"}, 120)
        out = json.loads(raw.decode("utf-8"))
        if not out.get("name"):
            raise RuntimeError("ComfyUI 上传参考图没有返回文件名")
        return "/".join(part for part in (out.get("subfolder"), out["name"]) if part)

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


TELA_IMAGE_CLASS = "TelaImage"
TELA_IMAGE_EXT_SET = (".png", ".jpg", ".jpeg", ".webp")
TELA_REF_EXT_SET = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


def tela_slot_order(keys, prefix):
    picked = []
    for k in keys:
        if not str(k).startswith(prefix):
            continue
        tail = str(k)[len(prefix):]
        picked.append((int(tail) if tail.isdigit() else 10 ** 6, k))
    return [k for _, k in sorted(picked)]


class TelaImageClient:
    """图片任务客户端的 Tela 实现（health / submit / wait / upload_image / download）。"""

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

    def _run(self, args, timeout=None):
        env = dict(os.environ)
        env["NO_COLOR"] = "1"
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

    def upload_image(self, path: Path):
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
            out.unlink()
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


def image_engine_of(project: "Assets") -> str:
    ig = project.image_generation or {}
    declared = str(ig.get("engine") or ig.get("image_engine") or
                   (read_json(project.root / "project.json", {}) or {}).get("image_engine") or "").strip().lower()
    if declared and declared not in ("comfyui", "tela"):
        raise ValueError(f"未支持的本地图片引擎：{declared}")
    return declared or "comfyui"


def resolve_tela_bin(project: "Assets", tela_bin=None):
    ig = project.image_generation or {}
    tela = ig.get("tela") or {}
    policy = read_json(project.root / "execution-policy.json", {}) or {}
    for cand in (tela_bin, tela.get("bin"), policy.get("tela_bin"), os.environ.get("TELA_BIN")):
        if cand and Path(str(cand)).is_file():
            return str(Path(str(cand)))
    return str(tela_bin or tela.get("bin") or policy.get("tela_bin") or os.environ.get("TELA_BIN") or "")


def resolve_image_client(project: "Assets", base_url=None, tela_bin=None, interactive=True):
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
                           "在 task/galgame/assets.json 的 image_generation.tela.bin、"
                           "execution-policy.json 的 tela_bin 或环境变量 TELA_BIN 里给一个真实路径")
    workdir = tela.get("workdir") or str(project.root / ".tela-work")
    client = TelaImageClient(bin_path, workdir, models_dir=tela.get("models") or os.environ.get("TELA_MODELS", ""),
                             timeout_s=ig.get("timeout_s", 900))
    if not client.health():
        raise RuntimeError(f"tela 不可用：{bin_path}（--version 非 0）")
    return client, client.version() or "tela"


def resolve_comfy_url(project: "Assets", cli_url=None, interactive=True):
    ig = project.image_generation
    if cli_url:
        explicit = ComfyClient(str(cli_url).rstrip("/"), ig.get("timeout_s", 900), ig.get("poll_s", 2))
        if explicit.health():
            return str(cli_url).rstrip("/")
        print(f"显式指定的 ComfyUI 地址不可达：{cli_url}；后台生图关闭。")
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
        if not interactive or not sys.stdin.isatty():
            print("没有发现 ComfyUI 服务或当前无交互终端；后台生图关闭。")
            return None
        print("没有发现 ComfyUI 服务。")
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


def validate_workflow(project: "Assets"):
    ig = project.image_generation
    workflow_path = resolve_config_file(project.root, ig.get("workflow_api", ""))
    map_path = resolve_config_file(project.root, ig.get("workflow_map", ""))
    graph = read_json(workflow_path)
    mapping = read_json(map_path)
    if not isinstance(graph, dict) or not graph or any(not isinstance(v, dict) or "class_type" not in v for v in graph.values()):
        raise ValueError("生图工作流必须是 ComfyUI API 格式 JSON")
    _local_images().check_graph(graph, tela=image_engine_of(project) == "tela")
    if (not isinstance(mapping, dict)
            or any(not isinstance(mapping.get(k), dict) or not mapping[k].get("node")
                   for k in ("prompt", "image_output")) or not mapping["prompt"].get("field")):
        raise ValueError("workflow_map 需要 prompt 节点和字段，以及 image_output 节点")
    for key in ("prompt", "seed", "width", "height", "aspect_ratio", "megapixels", "image_input",
                "image_output", "image_input_slots", "switch_by_refs"):
        spec = mapping.get(key)
        if not isinstance(spec, dict) or not spec.get("node"):
            continue
        nid = str(spec["node"])
        if nid not in graph:
            raise ValueError(f"映射 {key} 指向不存在的节点：{nid}")
        field = spec.get("field")
        if field and key not in ("image_output", "image_input_slots") and field not in (graph[nid].get("inputs") or {}) and not spec.get("placeholder_field"):
            raise ValueError(f"映射 {key} 字段不存在：{nid}.{field}")
    variants = [a for a in project.assets.values()
                if a.get("canonical_asset_id") or a.get("variant_of")]
    if variants and not (mapping.get("image_input") or {}).get("node"):
        raise ValueError(
            f"项目有 {len(variants)} 个变体资产需要以图生图，但 workflow_map 没有 image_input 映射；"
            "请在工作流中映射参考图输入节点（支持 placeholder_field 多槽）")
    return graph, mapping, sha256_file(workflow_path), sha256_file(map_path)


def reference_paths(project, asset):
    """Resolve IDs and relative paths to the same physical inputs, canonical first."""
    aid = asset["id"]
    master = canonical_of(project, aid)
    if master and master not in project.assets:
        raise ValueError(f"资产 {aid} 的母版 {master} 不存在")
    refs = asset.get("refs", [])
    if not isinstance(refs, list) or not all(isinstance(ref, str) and ref.strip() for ref in refs):
        raise ValueError(f"资产 {aid} 的 refs 应为资产 ID 或工程内相对路径的数组")
    sources = ([master] if master else []) + refs
    paths = {}
    for ref in sources:
        path = project.asset_path(ref) if ref in project.assets else safe_relative_file(project.root, ref)
        if path == project.asset_path(aid):
            raise ValueError(f"资产 {aid} 不能把输出本身作为参考")
        if path not in paths:
            owner = ref if ref in project.assets else next(
                (k for k in project.assets if project.asset_path(k) == path), None)
            status = image_status(path, owner)
            if status != "ready":
                raise ValueError(f"资产 {aid} 参考图 {ref} 不可用（{status}）")
            paths[path] = None
    return list(paths)


def _asset_seed(project, asset):
    if "seed" in asset:
        return int(asset["seed"])
    return stable_seed(int(project.image_generation.get("seed", 20261203)), asset["id"])


def make_workflow(project: "Assets", graph, mapping, asset, client, *, paths=None):
    from asset_canvas import purpose_size, set_native_size
    g = copy.deepcopy(graph)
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
    set_value("seed", _asset_seed(project, asset))
    for key in ("width", "height", "aspect_ratio", "megapixels"):
        if key in asset and not size:
            if not isinstance(mapping.get(key), dict) or not mapping[key].get("node"):
                raise ValueError(f"资产 {asset['id']} 指定了 {key}，但工作流映射没有该动态参数；请移除该参数或补充真实映射")
            set_value(key, asset[key])
    refs = reference_paths(project, asset) if paths is None else paths
    # Bind locally first so missing slots cannot cause uploads or silent truncation.
    bindings = []
    sw = mapping.get("switch_by_refs") or {}
    if isinstance(sw, dict) and sw.get("node"):
        g[str(sw["node"])].setdefault("inputs", {})[sw.get("field", "switch")] = (
            sw.get("with_refs", False) if refs and not size else sw.get("without_refs", True))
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
            if "{i}" not in pattern:
                raise ValueError("参考槽映射缺失 {i}")
            for i, ref in enumerate(refs):
                field = pattern.replace("{i}", str(i))
                if field not in inputs:
                    raise ValueError(f"工作流 {nid} 没有参考图输入槽 {field}")
                bindings.append((inputs, field, ref))
        else:
            field = im.get("field", "image")
            if field not in inputs:
                raise ValueError(f"工作流 {nid} 没有参考图输入字段 {field}")
            bindings.append((inputs, field, refs[0]))
    if im.get("placeholder_field") and im.get("node"):
        inputs = g[str(im["node"])]["inputs"]
        pattern = im["placeholder_field"]
        keep = {key for _, key, _ in bindings}
        for field in list(inputs):
            if field not in keep and re.fullmatch(r"\d+".join(map(re.escape, pattern.split("{i}"))), field):
                del inputs[field]
    elif slots_cfg.get("node"):
        sink_node = g[str(slots_cfg["node"])]
        sink = sink_node.setdefault("inputs", {})
        pattern = slots_cfg.get("placeholder_field") or slots_cfg.get("field")
        start = int(slots_cfg.get("start_index", 2))
        if not pattern or pattern.count("{i}") != 1 or start < 1:
            raise ValueError("多图槽映射需要唯一的 {i} 编号")
        regex = r"(\d+)".join(map(re.escape, pattern.split("{i}")))
        for field in list(sink):
            match = re.fullmatch(regex, field)
            if match and int(match.group(1)) >= start:
                del sink[field]
        nxt = max((int(k) for k in g if k.isdigit()), default=0) + 1
        if sink_node["class_type"] == "TextEncodeQwenImage21":
            from gen_image import MAX_REFS
            if len(refs) > 1 and start + len(refs) - 2 > MAX_REFS:
                raise ValueError(f"参考图超出容量：最多 {MAX_REFS} 个槽位")
        for j, ref in enumerate(refs[1:], start=start):
            key = pattern.replace("{i}", str(j))
            if key == prim:
                raise ValueError(f"参考图槽位冲突或超出容量：{key}")
            lid = str(nxt)
            nxt += 1
            g[lid] = {"class_type": "LoadImage", "inputs": {}, "_meta": {"title": f"参考图 {j}"}}
            bindings.append((g[lid]["inputs"], "image", ref))
            sink[key] = [lid, 0]
    if len(bindings) != len(refs):
        raise ValueError(f"资产 {asset['id']} 的 {len(refs)} 张参考图未全部映射")
    for inputs, field, path in bindings:
        inputs[field] = client.upload_image(path)
    return g


def request_fingerprint(project, wf, asset, paths, *, confirmed=None):
    """Bind local render inputs, never a review verdict."""
    hashes = {p: sha256_file(p) for p in paths}
    for path, digest in (confirmed or {}).items():
        if path in hashes and hashes[path] != digest:
            raise ValueError(f"本次使用的锚点已变化，需重新确认：{path}")
    payload = {"workflow": wf[2], "mapping": wf[3], "engine": image_engine_of(project),
               "seed": _asset_seed(project, asset),
               "parameters": {k: asset.get(k) for k in ("prompt", "asset_role", "role", "kind", "width",
                                                        "height", "aspect_ratio", "megapixels")},
               "references": list(hashes.values())}
    return sha256_bytes(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf8"))


def fill_quality_gate(project: "Assets", referenced=None):
    """Filled-content gate for the asset ledger (placeholders / missing prompts / chains)."""
    problems = []
    try:
        generated = asset_state(project).get("generated", {})
    except (ValueError, OSError) as exc:
        problems.append(f"资产状态不可读：{exc}")
        generated = {}
    workflow = None
    blob = json.dumps(project.data, ensure_ascii=False)
    if "【模板占位" in blob:
        problems.append("仍存在【模板占位：…】文本——模板未填充，禁止交付")
    if str(project.project_id) == "template-project":
        problems.append("project.id 仍是 template-project，未按用户故事重命名")
    for aid, asset in project.assets.items():
        path = project.asset_path(aid)
        if path.suffix.lower() not in IMAGE_TYPES:
            if not path.is_file() or not path.stat().st_size:
                problems.append(f"资产 {aid} 文件缺失或为空")
            continue
        if not str(asset.get("prompt") or "").strip():
            problems.append(f"资产 {aid} 缺 prompt")
        try:
            status = image_status(path, aid)
            if status != "ready":
                problems.append(f"资产 {aid} 不能交付（{status}）：{asset.get('file')}，占位图只用于流程演示")
                continue
            record = generated.get(aid, {})
            if record.get("fingerprint"):
                workflow = workflow or validate_workflow(project)
                expected = request_fingerprint(project, workflow, asset, reference_paths(project, asset))
                if (record.get("status") != "completed" or record.get("mock")
                        or record["fingerprint"] != expected or record.get("sha256") != sha256_file(path)):
                    problems.append(f"资产 {aid} 已与生成输入或输出记录不符，请复核变更")
        except (ValueError, RuntimeError, OSError) as exc:
            problems.append(f"资产 {aid} 无法核验：{exc}")
    if not project.title or project.title == "【模板占位：游戏标题】":
        problems.append("缺少真实游戏标题")
    return problems


# ---------------------------------------------------------------------------
# Ren'Py 工程脚手架
# ---------------------------------------------------------------------------
def _renpy_str(text):
    s = str(text).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return '"' + s + '"'


def _renpy_name(value, prefix=""):
    out = []
    for ch in str(value):
        out.append(ch if (ch.isascii() and (ch.isalnum() or ch == "_")) else "_")
    name = "".join(out)
    if not name or name[0].isdigit():
        name = "_" + name
    return prefix + name


def _var_name(value):
    """Ren'Py 标识符（小写字母开头）；用于 Character 变量。"""
    name = re.sub(r"[^0-9a-zA-Z_]", "_", str(value)).lower()
    if not name or name[0].isdigit():
        name = "ch_" + name
    return name


def _replace_define(text, key, value_line):
    return re.sub(rf"^define {re.escape(key)} = .*$", value_line, text, count=1, flags=re.M)


def scaffold(root, title: Optional[str] = None, force: bool = False):
    """Create the Ren'Py project skeleton (game/*.rpy defaults + asset/audio dirs + distributions/)."""
    root = Path(root).resolve()
    created, kept = [], []
    root.mkdir(parents=True, exist_ok=True)
    for rel in GAME_SUBDIRS:
        (root / rel).mkdir(parents=True, exist_ok=True)
    game = root / "game"
    # 1) default GUI/options files from the bundled Ren'Py template
    for name in SCAFFOLD_TEMPLATE_FILES:
        src = TEMPLATE_GAME_DIR / name
        dst = game / name
        if dst.exists() and not force:
            kept.append(f"game/{name}")
            continue
        if not src.is_file():
            raise FileNotFoundError(f"缺少 Ren'Py 模板文件：{src}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        created.append(f"game/{name}")
    # bundled template resources (gui bubbles / libs)
    for sub in ("gui", "libs"):
        src_dir = TEMPLATE_GAME_DIR / sub
        if not src_dir.is_dir():
            continue
        for src in sorted(p for p in src_dir.rglob("*") if p.is_file()):
            rel = src.relative_to(TEMPLATE_GAME_DIR)
            dst = game / rel
            if dst.exists() and not force:
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            created.append("game/" + rel.as_posix())
    # 2) title / build name in options.rpy
    story = load_story_master(root)
    assets = None
    if (root / ASSETS_REL).is_file():
        try:
            assets = load_project(root)
        except Exception:
            assets = None
    if title is None:
        title = (story or {}).get("source", {}).get("title") if isinstance(story, dict) else None
        if not title and assets is not None:
            title = assets.title
    options = game / "options.rpy"
    if options.is_file() and title:
        text = options.read_text(encoding="utf-8")
        text = _replace_define(text, "config.name", f'define config.name = _({_renpy_str(title)})')
        pid = (assets.data.get("project") or {}).get("id") if assets is not None and isinstance(assets.data.get("project"), dict) else None
        raw_unit = (story or {}).get("unit") if isinstance((story or {}).get("unit"), str) else None
        build_name = _var_name(raw_unit or pid or title).strip("_")[:24] or "galgame"
        if build_name[0].isdigit():
            build_name = "g" + build_name
        text = re.sub(r'^define build\.name = ".*"$', f'define build.name = "{build_name}"', text, count=1, flags=re.M)
        options.write_text(text, encoding="utf-8")
    # 3) characters.rpy from story-master characters (if any)
    chars_path = game / "characters.rpy"
    if not chars_path.exists() or force:
        lines = ["# 角色定义：由 story-master.json characters 生成，可继续手工增改。"]
        for ch in (story or {}).get("characters", []) if isinstance(story, dict) else []:
            if not isinstance(ch, dict):
                continue
            cid = ch.get("id") or ch.get("name")
            name = ch.get("name") or ch.get("display_name") or cid
            if not cid:
                continue
            lines.append(f"define {_var_name(cid)} = Character({_renpy_str(name)})")
        if len(lines) == 1:
            lines.append("# define ch01 = Character(\"角色名\")")
        chars_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        created.append("game/characters.rpy")
    # 4) starter script.rpy
    script_path = game / "script.rpy"
    if not script_path.exists() or force:
        if story is not None:
            script = starter_script(root, story=story, assets=assets)
        else:
            script = ('# 剧情脚本入口。\n\nlabel start:\n    "（开场占位：按 story-master 写剧情或运行 h3av galgame starter 生成初始脚本）"\n    return\n')
        script_path.write_text(script, encoding="utf-8")
        created.append("game/script.rpy")
    return {"root": str(root), "created": created, "kept": kept, "title": title or ""}


def _scene_beats(story: dict, scene_id: str):
    for sc in story.get("scenes", []) or []:
        if isinstance(sc, dict) and str(sc.get("id")) == str(scene_id):
            return sc
    return None


def starter_script(root, story=None, assets=None) -> str:
    """Generate an initial ``game/script.rpy`` from story-master route_graph + scenes beats.

    只作起点：背景/立绘仅当资产图片文件已存在时写入 scene/show，否则留 TODO 注释；
    之后由 AI 直接改写 .rpy 做演出。
    """
    root = Path(root)
    story = story if isinstance(story, dict) else load_story_master(root)
    if not isinstance(story, dict):
        raise ValueError(f"缺少 {STORY_REL}")
    if assets is None and (root / ASSETS_REL).is_file():
        assets = load_project(root)
    chars = {}
    for ch in story.get("characters", []) or []:
        if isinstance(ch, dict) and (ch.get("id") or ch.get("name")):
            chars[str(ch.get("id") or ch.get("name"))] = ch.get("name") or ch.get("id")
    assets_by_id = assets.assets if assets is not None else {}
    image_names = {aid: asset_image_name(a) for aid, a in assets_by_id.items()}
    has_image = {aid: assets.asset_path(aid).is_file() for aid in assets_by_id}

    def pick_asset(scene, kinds):
        for aid in scene.get("assets", []) or []:
            a = assets_by_id.get(str(aid))
            if a and str(a.get("kind")) in kinds:
                return str(aid)
        return None

    rg = story.get("route_graph", {}) or {}
    nodes = [n for n in (rg.get("nodes") or []) if isinstance(n, dict) and n.get("id")]
    if not nodes:
        return 'label start:\n    "（story-master 尚无节点：先完成设计母稿）"\n    return\n'
    used = {}
    for n in nodes:
        used[str(n["id"])] = _var_name(n["id"])

    lines = ["# 由 story-master.json 生成的 Ren'Py 起点脚本；可直接改写为正式演出脚本。", ""]
    lines.append("label start:")
    lines.append(f"    jump {used[str(nodes[0]['id'])]}")
    lines.append("")
    for n in nodes:
        nid = str(n["id"])
        sc = _scene_beats(story, n.get("scene")) or {}
        lines.append(f"label {used[nid]}:")
        bg = pick_asset(sc, ("background", "scene_anchor"))
        if bg and has_image.get(bg):
            lines.append(f"    scene {image_names[bg]}")
        elif bg:
            lines.append(f"    # TODO scene {image_names[bg]}（资产 {bg} 尚未生成）")
        for ch_id in sc.get("characters", []) or []:
            if not isinstance(ch_id, str):
                continue
            sprite = None
            for aid in sc.get("assets", []) or []:
                a = assets_by_id.get(str(aid))
                if a and str(a.get("kind")) in ("character", "character_anchor") and str(a.get("owner_id")) == ch_id:
                    sprite = str(aid)
                    break
            if sprite and has_image.get(sprite):
                lines.append(f"    show {image_names[sprite]} at center")
            elif sprite:
                lines.append(f"    # TODO show {image_names[sprite]}（资产 {sprite} 尚未生成）")
        beats = sc.get("beats", []) if isinstance(sc, dict) else []
        if beats:
            for b in beats:
                if not isinstance(b, dict):
                    continue
                text = str(b.get("text") or "").strip()
                if not text:
                    continue
                spk = str(b.get("speaker") or "")
                if b.get("kind") == "dialogue" and spk in chars:
                    lines.append(f"    {_var_name(spk)} {_renpy_str(text)}")
                else:
                    lines.append(f"    {_renpy_str(text)}")
        else:
            lines.append("    # TODO 按场景节拍写台词与演出")
        if n.get("choices"):
            lines.append("    menu:")
            for c in n.get("choices", []) or []:
                if not isinstance(c, dict):
                    continue
                target = str(c.get("target") or c.get("next") or "")
                if target not in used:
                    continue
                lines.append(f"        {_renpy_str(c.get('label') or '继续')}:")
                for k, v in (c.get("set_flags") or {}).items():
                    lines.append(f"            $ fl_{_var_name(k)} = {_renpy_value(v)}")
                lines.append(f"            jump {used[target]}")
        elif n.get("next") and str(n["next"]) in used:
            lines.append(f"    jump {used[str(n['next'])]}")
        else:
            lines.append("    return")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _renpy_value(value):
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, (int, float)):
        return str(value)
    return _renpy_str(value)


# ---------------------------------------------------------------------------
# .rpy 轻量静态投影（不是 Ren'Py 语法权威；权威是 Ren'Py lint）
# ---------------------------------------------------------------------------
_LABEL_RE = re.compile(r"^label\s+([A-Za-z_][\w.]*)\s*(?:\(.*\))?\s*:")
_CHAR_RE = re.compile(r"^[ \t]*define\s+([A-Za-z_]\w*)\s*=\s*Character\s*\((.*)$", re.M)
_IMAGE_DEF_RE = re.compile(r"^\s*image\s+([^=]+?)\s*=")
_LAYERED_RE = re.compile(r"^\s*layeredimage\s+([A-Za-z_]\w*)")
_DEFAULT_RE = re.compile(r"^\s*default\s+([A-Za-z_]\w*)\s*=\s*(.+)$")
_IMAGE_STOP = re.compile(r"\s+(?:at|with|as|behind|onlayer|zorder)\s+|,")
_SAY_RE = re.compile(r'^\s*(?:(?P<who>[A-Za-z_]\w*)\s+)?(?P<q>"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')(?:\s*\(.*\))?\s*(?::.*)?$')
_VOICE_RE = re.compile(r'^\s*voice\s+(?:"([^"]+)"|\'([^\']+)\'|(\S+))')
_MENU_OPT_RE = re.compile(r'^("(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')\s*(?:if\s+(.+?))?\s*:$')
_PLAY_RE = re.compile(r'^\s*(?:play|queue)\s+(music|sound|voice|audio)\s+(?:"([^"]+)"|\'([^\']+)\')')
_FLAG_RE = re.compile(r"^\s*\$\s*([A-Za-z_]\w*)\s*=\s*(.+?)\s*$")


def _unquote(lit: str) -> str:
    return lit[1:-1].replace('\\"', '"').replace("\\'", "'").replace("\\n", "\n")


def _say_parts(line: str):
    m = _SAY_RE.match(line)
    if not m:
        return None
    return m.group("who") or "", _unquote(m.group("q"))


def parse_rpy(text: str, extra_texts=()):
    """Lightweight projection of Ren'Py scripts.

    Returns dict: characters {var: name}, defaults {var: literal}, labels {id: info},
    order [label ids in file order], voices [...], images_defined set, layered set.
    """
    text = text.replace("\r\n", "\n")
    all_texts = [text] + [str(t).replace("\r\n", "\n") for t in extra_texts]
    characters, defaults, images_defined, layered = {}, {}, set(), {}
    for t in all_texts:
        for m in _CHAR_RE.finditer(t):
            args = m.group(2)
            nm = re.search(r'(?:name\s*=\s*)?["\']([^"\']*)["\']', args)
            characters[m.group(1)] = nm.group(1) if nm else m.group(1)
        for line in t.splitlines():
            mi = _IMAGE_DEF_RE.match(line)
            if mi:
                images_defined.add(" ".join(mi.group(1).lower().split()))
            ml = _LAYERED_RE.match(line)
            if ml:
                layered[ml.group(1)] = set()
            md = _DEFAULT_RE.match(line)
            if md:
                defaults[md.group(1)] = md.group(2).strip()

    labels = {}
    order = []
    voices = []
    current = None
    cur_indent = 0
    menu_stack = None  # [{"indent": menu_indent, "options": [...], "cur": opt or None}]
    pending_voice = None

    def close_menu():
        nonlocal menu_stack
        if menu_stack and current is not None:
            labels[current]["menus"].append(menu_stack)
        menu_stack = None

    for ln, raw in enumerate(text.splitlines(), 1):
        line = raw.replace("\t", "    ")
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        lm = _LABEL_RE.match(line)
        if lm and indent == 0:
            close_menu()
            name = lm.group(1)
            current = name
            cur_indent = indent
            if name not in labels:
                order.append(name)
            labels[name] = {"id": name, "line": ln, "scene": [], "show": [], "hide": [],
                            "jumps": [], "menus": [], "returns": 0, "flags": {}, "voice": [],
                            "events": [], "raw": []}
            pending_voice = None
            continue
        if current is None:
            continue
        labels[current]["raw"].append(raw)
        if stripped.startswith("menu") and stripped.rstrip(":").strip() == "menu":
            close_menu()
            menu_stack = {"indent": indent, "options": [], "cur": None}
            continue
        if menu_stack is not None:
            mopt = _MENU_OPT_RE.match(stripped)
            if mopt and indent > menu_stack["indent"]:
                opt = {"label": _unquote(mopt.group(1)), "condition": (mopt.group(2) or "").strip(),
                       "sets": {}, "jumps": []}
                menu_stack["options"].append(opt)
                menu_stack["cur"] = opt
                continue
            if indent <= menu_stack["indent"]:
                close_menu()
            else:
                opt = menu_stack["cur"]
                if opt is not None:
                    mj = re.match(r"^jump\s+([A-Za-z_][\w.]*)", stripped)
                    if mj:
                        opt["jumps"].append(mj.group(1))
                        labels[current]["jumps"].append(mj.group(1))
                    mf = _FLAG_RE.match(stripped)
                    if mf:
                        opt["sets"][mf.group(1)] = mf.group(2).strip()
                        labels[current]["flags"][mf.group(1)] = mf.group(2).strip()
                continue
        m = re.match(r"^scene\s+(.+)$", stripped)
        if m:
            rest = m.group(1).strip()
            if rest.startswith("expression"):
                continue
            img = _IMAGE_STOP.split(rest)[0].strip()
            img = " ".join(img.lower().split())
            if img:
                labels[current]["scene"].append({"line": ln, "image": img})
                labels[current]["events"].append(("scene", img))
                pending_voice = None
            continue
        m = re.match(r"^show\s+(.+)$", stripped)
        if m:
            rest = m.group(1).strip()
            if rest.startswith("screen"):
                continue
            img = _IMAGE_STOP.split(rest)[0].strip()
            img = " ".join(img.lower().split())
            pos_m = re.search(r"\bat\s+([A-Za-z_]\w*)", rest)
            pos = pos_m.group(1) if pos_m else None
            if img:
                labels[current]["show"].append({"line": ln, "image": img, "at": pos})
                labels[current]["events"].append(("show", img))
            continue
        m = re.match(r"^hide\s+(\S+)", stripped)
        if m:
            img = " ".join(m.group(1).lower().split())
            labels[current]["hide"].append({"line": ln, "image": img})
            labels[current]["events"].append(("hide", img))
            continue
        mv = _VOICE_RE.match(line)
        if mv:
            pending_voice = mv.group(1) or mv.group(2) or mv.group(3)
            continue
        mp = _PLAY_RE.match(line)
        if mp:
            labels[current]["events"].append(("play:" + mp.group(1), mp.group(2) or mp.group(3)))
            continue
        mf = _FLAG_RE.match(line)
        if mf:
            labels[current]["flags"][mf.group(1)] = mf.group(2).strip()
            labels[current]["events"].append(("flag", mf.group(1)))
            continue
        if re.match(r"^jump\s+([A-Za-z_][\w.]*)", stripped):
            tgt = re.match(r"^jump\s+([A-Za-z_][\w.]*)", stripped).group(1)
            labels[current]["jumps"].append(tgt)
            pending_voice = None
            continue
        mc = re.match(r"^call\s+([A-Za-z_][\w.]*)", stripped)
        if mc and not stripped.startswith("call screen") and not stripped.startswith("call expression"):
            labels[current]["jumps"].append(mc.group(1))
            continue
        if stripped == "return" or stripped.startswith("return "):
            labels[current]["returns"] += 1
            pending_voice = None
            continue
        sp = _say_parts(line)
        if sp:
            who_var, said = sp
            entry = {"file": pending_voice, "speaker_var": who_var,
                     "speaker": characters.get(who_var, who_var) if who_var else "",
                     "text": said, "label": current, "line": ln}
            if pending_voice:
                labels[current]["voice"].append(entry)
                voices.append(entry)
                pending_voice = None
            continue
    close_menu()

    # simulate per-label visual state
    for name, info in labels.items():
        bg, sprites = None, []
        for ev, val in info["events"]:
            if ev == "scene":
                bg = val; sprites = []
            elif ev == "show":
                if val not in sprites:
                    sprites.append(val)
            elif ev == "hide":
                sprites = [s for s in sprites if s != val and not s.startswith(val + " ")]
        info["background"] = bg
        info["sprites"] = sprites
    return {"characters": characters, "defaults": defaults, "labels": labels, "order": order,
            "voices": voices, "images_defined": images_defined, "layered": layered}


def _read_game_texts(root: Path):
    game = Path(root) / "game"
    script = game / "script.rpy"
    others = [p for p in sorted(game.glob("*.rpy")) if p != script] if game.is_dir() else []
    main_text = script.read_text(encoding="utf-8", errors="replace") if script.is_file() else ""
    extra = [p.read_text(encoding="utf-8", errors="replace") for p in others]
    return main_text, extra, others


def rpy_projection(root):
    """Parse game/*.rpy and auto-defined image files into one projection."""
    root = Path(root)
    main_text, extra, others = _read_game_texts(root)
    proj = parse_rpy(main_text, extra)
    auto = set()
    img_dir = root / "game" / "images"
    if img_dir.is_dir():
        for p in img_dir.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".svg", ".avif"):
                auto.add(" ".join(p.stem.lower().replace("_", " ").split()))
    proj["auto_images"] = auto
    proj["script_exists"] = bool(main_text.strip())
    return proj


def _image_defined(name: str, proj: dict) -> bool:
    name = " ".join(name.lower().split())
    if name in proj["images_defined"] or name in proj["auto_images"]:
        return True
    base = name.split(" ")[0]
    if base in proj["layered"]:
        return True
    return False


def static_check(root, filled=False, projection=None):
    """Static checks that do not need the Ren'Py SDK. Returns {ok, errors, warnings, labels, assets}."""
    root = Path(root).resolve()
    errors, warnings = [], []
    proj = projection or rpy_projection(root)
    if not proj["script_exists"]:
        errors.append(f"缺少 {SCRIPT_REL}（或文件为空）：Ren'Py 工程必须由 game/script.rpy 作为剧情脚本")
    labels = proj["labels"]
    if "start" not in labels:
        errors.append("game/script.rpy 缺少 label start 入口")
    assets = None
    if (root / ASSETS_REL).is_file():
        try:
            assets = load_project(root)
        except Exception as exc:
            errors.append(f"{ASSETS_REL} 无效：{exc}")
    elif filled:
        errors.append(f"缺少 {ASSETS_REL}")
    name_to_aid = image_name_map(assets) if assets is not None else {}
    # dangling jumps / calls
    for name, info in labels.items():
        for tgt in info["jumps"]:
            if tgt not in labels:
                errors.append(f"label {name} 的 jump/call 目标不存在：{tgt}")
    # images: defined by image statement, present in game/images, or declared in assets.json
    for name, info in labels.items():
        for item in list(info["scene"]) + list(info["show"]):
            if not _image_defined(item["image"], proj) and item["image"] not in name_to_aid:
                errors.append(f"label {name} 第 {item['line']} 行引用了未定义的 image：{item['image']}"
                              "（在 assets.json 登记同名资产、在 game/images/ 放同名文件，或用 image 语句定义）")
    # voices missing on disk (warning: voice may be batch-generated later)
    game = root / "game"
    for v in proj["voices"]:
        f = v.get("file")
        if not f:
            continue
        if not (game / str(f)).is_file():
            (errors if filled else warnings).append(f"label {v['label']} 第 {v['line']} 行 voice 文件尚未生成：{f}")
    # menus with no options
    for name, info in labels.items():
        for m in info["menus"]:
            if not m["options"]:
                errors.append(f"label {name} 的 menu 没有任何选项")
    # reachability (labels fall through sequentially in Ren'Py)
    if "start" in labels:
        succ = {}
        order = proj["order"]
        for i, name in enumerate(order):
            info = labels[name]
            nxt = set(info["jumps"])
            raw_lines = [r.strip() for r in info["raw"] if r.strip() and not r.strip().startswith("#")]
            ends_return = bool(raw_lines) and raw_lines[-1] == "return"
            has_uncond_jump = bool(raw_lines) and raw_lines[-1].startswith("jump ")
            has_menu = bool(info["menus"])
            if not ends_return and not has_uncond_jump:
                if not has_menu and i == 0:
                    pass
                nxt.add(order[i + 1] if i + 1 < len(order) else "__end__")
            succ[name] = nxt
        seen, todo = set(), ["start"]
        while todo:
            n = todo.pop()
            if n in seen or n not in labels:
                continue
            seen.add(n)
            todo.extend(succ.get(n, ()))
        unreachable = sorted(set(labels) - seen)
        if unreachable:
            warnings.append("从 label start 不可达的 label：" + ", ".join(unreachable))
    # asset ledger references
    referenced = {}
    if assets is not None:
        for name, info in labels.items():
            for item in info["scene"]:
                aid = name_to_aid.get(item["image"])
                if aid:
                    referenced[f"scene:{name}:{aid}"] = aid
            for item in info["show"]:
                aid = name_to_aid.get(item["image"])
                if aid:
                    referenced[f"show:{name}:{aid}"] = aid
        chain = asset_kind_checks(assets, referenced)
        errors.extend(chain)
        if filled:
            errors.extend(fill_quality_gate(assets, referenced))
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "labels": len(labels), "order": proj["order"],
            "characters": proj["characters"], "voices": len(proj["voices"]),
            "assets": len(assets.assets) if assets is not None else 0}


# ---------------------------------------------------------------------------
# Ren'Py SDK 定位与命令
# ---------------------------------------------------------------------------
def _sdk_from_dir(path: Path):
    path = Path(path)
    for cand in (path, path / "renpy", path / "renpy-8.6.2-sdk"):
        if (cand / "renpy.py").is_file() and (cand / "lib").is_dir():
            return cand
    return None


def find_sdk():
    """Locate the Ren'Py SDK: RENPY_SDK env → PATH → common install directories."""
    env = os.environ.get("RENPY_SDK")
    if env:
        hit = _sdk_from_dir(Path(env).expanduser())
        if hit:
            return hit
    if os.environ.get("RENPY_SDK_PY"):
        cand = Path(os.environ["RENPY_SDK_PY"]).resolve()
        if cand.is_file() and (cand.parent / "lib").is_dir():
            return cand.parent
    for exe in ("renpy", "renpy.sh", "renpy.exe"):
        found = shutil.which(exe)
        if found:
            hit = _sdk_from_dir(Path(found).resolve().parent)
            if hit:
                return hit
    patterns = []
    home = Path.home()
    for base in (home, Path("C:/renpy"), Path("D:/renpy"), Path("C:/Tools"), Path("D:/Tools"), Path("/opt"), Path("/usr/local")):
        if base.is_dir():
            patterns.extend([base / "renpy*", base / "renpy-sdk*"])
    for pat in patterns:
        for cand in sorted(Path(pat).parent.glob(Path(pat).name)) if pat.parent.is_dir() else []:
            hit = _sdk_from_dir(cand)
            if hit:
                return hit
    return None


def renpy_command(sdk: Path, basedir: Path, *args):
    sdk = Path(sdk)
    if os.name == "nt":
        py = sdk / "lib" / "py3-windows-x86_64" / "python.exe"
        if not py.is_file():
            pys = sorted((sdk / "lib").glob("py3-windows-*/python.exe"))
            py = pys[0] if pys else py
        if py.is_file():
            return [str(py), str(sdk / "renpy.py"), str(basedir), *args]
        return [str(sdk / "renpy.exe"), str(basedir), *args]
    return [str(sdk / "renpy.sh"), str(basedir), *args]


def _run(cmd, timeout=1800, cwd=None):
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout, cwd=cwd)
    except FileNotFoundError as e:
        return 127, "", str(e)
    except subprocess.TimeoutExpired:
        return 124, "", f"命令超时（{timeout}s）：{' '.join(str(c) for c in cmd[:4])}"
    out = (proc.stdout or b"").decode("utf-8", "replace")
    err = (proc.stderr or b"").decode("utf-8", "replace")
    return proc.returncode, out, err


def _lint_messages(output: str):
    msgs = []
    for line in output.splitlines():
        s = line.strip()
        if not s:
            continue
        if re.match(r"^game/.*:\d+\s", s) or s.startswith("Error:") or s.startswith("Exception:"):
            msgs.append(s)
    return msgs


def _require_sdk():
    sdk = find_sdk()
    if sdk is None:
        raise RuntimeError("未找到 Ren'Py SDK：设置环境变量 RENPY_SDK 指向 SDK 根目录（含 renpy.py 与 lib/），"
                           "或把 renpy 加入 PATH。SDK 可从 https://www.renpy.org/latest.html 下载。")
    return sdk


def _tail(output: str, limit: int = 12) -> str:
    """Keep the last few meaningful lines (drop progress-bar spam)."""
    parts = re.split(r"[\r\n]+", output or "")
    keep = [p.strip() for p in parts if p.strip() and not re.search(r" - \d+ of \d+$", p.strip())]
    return "\n".join(keep[-limit:])


def lint(root):
    root = Path(root).resolve()
    sdk = _require_sdk()
    cmd = renpy_command(sdk, root, "lint", "--error-code")
    rc, out, err = _run(cmd, timeout=600)
    text = (out or "") + ("\n" + err if err.strip() else "")
    msgs = _lint_messages(text)
    head = "lint report" not in text and "lint" not in text.lower()
    ok = rc == 0 and not msgs
    return {"ok": ok, "returncode": rc, "sdk": str(sdk), "messages": msgs,
            "errors": msgs if not ok else [], "output": _tail(text, 20),
            "note": "" if not head else "Ren'Py lint 输出未包含统计段落，请检查 SDK 与工程结构"}


def run_game(root):
    root = Path(root).resolve()
    sdk = _require_sdk()
    cmd = renpy_command(sdk, root, "run")
    return subprocess.call(cmd)


def _build_package(cmd, dest_dir, *, web=False):
    def snapshot():
        suffixes = (".zip",) if web else (".zip", ".tar.bz2", ".tar.gz", ".tar.xz", ".exe", ".dmg", ".appimage")
        result = {}
        for path in dest_dir.rglob("*"):
            if not (path.name.lower().endswith(suffixes) or (web and path.name == "index.html")):
                continue
            if path.is_symlink() or not path.is_file() or dest_dir not in path.resolve().parents:
                continue
            stat = path.stat()
            if stat.st_size:
                result[path.relative_to(dest_dir).as_posix()] = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        return result

    before = snapshot()
    rc, out, err = _run(cmd, timeout=3600)
    files = sorted(name for name, stamp in snapshot().items() if before.get(name) != stamp)
    result = {"ok": rc == 0 and bool(files), "returncode": rc, "destination": str(dest_dir),
              "files": files, "output": _tail((out or "") + (err or ""))}
    if rc == 0 and not files:
        result["error"] = "SDK 已退出，未找到本次新建或更新的非空发行产物，请检查构建配置与目标目录。"
    return result


def distribute(root, dest=None):
    root = Path(root).resolve()
    sdk = _require_sdk()
    dest_dir = Path(dest).resolve() if dest else (root / "distributions")
    dest_dir.mkdir(parents=True, exist_ok=True)
    cmd = renpy_command(sdk, sdk / "launcher", "distribute", root, "--destination", dest_dir)
    return _build_package(cmd, dest_dir)


def web_build(root, dest=None):
    root = Path(root).resolve()
    sdk = _require_sdk()
    web = sdk / "web"
    if not (web / "manifest.json").is_file():
        return {"ok": False, "returncode": 2, "destination": "", "files": [],
                "error": "Ren'Py SDK 缺少 web 支持目录（web/）；请下载官方 renpy-<版本>-web.zip 解压到 SDK 根目录。", "output": ""}
    dest_dir = Path(dest).resolve() if dest else (root / "distributions" / "web")
    dest_dir.mkdir(parents=True, exist_ok=True)
    cmd = renpy_command(sdk, sdk / "launcher", "web_build", root, "--destination", dest_dir)
    result = _build_package(cmd, dest_dir, web=True)
    result["note"] = "Web 构建产物需通过 HTTP 服务访问。"
    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _print_result(args, payload):
    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for key in ("status", "ok", "created", "kept", "errors", "warnings", "messages", "destination", "files", "note", "error"):
            if key in payload and payload[key] not in (None, "", []):
                val = payload[key]
                if isinstance(val, list):
                    print(f"{key}:")
                    for item in val:
                        print(f"  - {item}")
                else:
                    print(f"{key}: {val}")
    if payload.get("status") in ("BLOCKED", "FAIL") or payload.get("ok") is False:
        raise SystemExit(1)


def cmd_init(args):
    root = Path(args.project).resolve()
    res = scaffold(root, title=args.title, force=args.force)
    payload = {"status": "OK", **res}
    _print_result(args, payload)


def cmd_check(args):
    root = Path(args.project).resolve()
    res = static_check(root, filled=args.filled)
    payload = {"status": "OK" if res["ok"] else "BLOCKED", **res}
    _print_result(args, payload)


def cmd_starter(args):
    root = Path(args.project).resolve()
    story = load_story_master(root)
    if not isinstance(story, dict):
        raise SystemExit(f"缺少 {STORY_REL}")
    script_path = root / SCRIPT_REL
    if script_path.exists() and not args.force:
        print(f"{SCRIPT_REL} 已存在；加 --force 才会覆盖（AI 手写脚本不要覆盖）")
        raise SystemExit(1)
    assets = load_project(root) if (root / ASSETS_REL).is_file() else None
    script_path.parent.mkdir(parents=True, exist_ok=True)
    script_path.write_text(starter_script(root, story=story, assets=assets), encoding="utf-8")
    payload = {"status": "OK", "script": SCRIPT_REL, "labels": len(rpy_projection(root)["labels"])}
    _print_result(args, payload)


def cmd_mock(args):
    root = Path(args.project).resolve()
    project = load_project(root)
    written = generate_mock_assets(project, force=args.force)
    payload = {"status": "OK", "written": written}
    _print_result(args, payload)


def cmd_lint(args):
    root = Path(args.project).resolve()
    try:
        res = lint(root)
    except RuntimeError as e:
        payload = {"status": "NOT_RUN", "ok": False, "error": str(e)}
        _print_result(args, payload)
        return
    payload = {"status": "OK" if res["ok"] else "FAIL", **res}
    _print_result(args, payload)


def cmd_run(args):
    root = Path(args.project).resolve()
    try:
        rc = run_game(root)
    except RuntimeError as e:
        print(str(e))
        raise SystemExit(2)
    raise SystemExit(rc)


def cmd_build(args):
    root = Path(args.project).resolve()
    try:
        res = distribute(root, args.dest)
    except RuntimeError as e:
        _print_result(args, {"status": "NOT_RUN", "ok": False, "error": str(e)})
        return
    payload = {"status": "OK" if res["ok"] else "FAIL", **res}
    _print_result(args, payload)


def cmd_web_build(args):
    root = Path(args.project).resolve()
    try:
        res = web_build(root, args.dest)
    except RuntimeError as e:
        _print_result(args, {"status": "NOT_RUN", "ok": False, "error": str(e)})
        return
    payload = {"status": "OK" if res["ok"] else "FAIL", **res}
    _print_result(args, payload)


def register_subcommands(subparsers, wrap=True):
    """Register galgame commands on an argparse subparsers object.

    wrap=True adds a ``galgame`` command group (for ``h3av``); wrap=False registers
    the commands directly (for this module's standalone CLI).
    """
    if wrap:
        ap = subparsers.add_parser("galgame", help="Galgame Ren'Py 原生工程（init/check/starter/mock-images/lint/run/build/web-build）")
        sub = ap.add_subparsers(dest="galgame_command", required=True)
    else:
        ap = subparsers
        sub = subparsers
    for name, fn, help_text in (
        ("init", cmd_init, "创建 Ren'Py 工程骨架（game/*.rpy 默认模板、目录与 distributions/）"),
        ("check", cmd_check, "静态自检：.rpy 结构 + 资产台账 + 资产引用链（不需要 Ren'Py SDK）"),
        ("starter", cmd_starter, "从 story-master 生成初始 game/script.rpy（不覆盖已有脚本，除非 --force）"),
        ("mock-images", cmd_mock, "用标准库生成占位图片（无需 ComfyUI）"),
        ("lint", cmd_lint, "调用 Ren'Py SDK lint --error-code"),
        ("run", cmd_run, "启动 Ren'Py 工程"),
        ("build", cmd_build, "调用 Ren'Py SDK distribute 打 Windows 发行包"),
        ("web-build", cmd_web_build, "调用 Ren'Py SDK web_build 构建 Web 版本（需 SDK 带 web 支持）"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--project", default=".", help="Galgame 工程根目录")
        p.add_argument("--json", action="store_true")
        p.set_defaults(fn=fn)
        if name == "init":
            p.add_argument("--title", help="游戏标题（默认取 story-master source.title / assets.json）")
            p.add_argument("--force", action="store_true", help="覆盖已有脚手架文件")
        elif name == "starter":
            p.add_argument("--force", action="store_true", help="覆盖已有 game/script.rpy")
        elif name == "mock-images":
            p.add_argument("--force", action="store_true", help="只重新生成已有占位图，保留正式图片")
        elif name == "check":
            p.add_argument("--filled", action="store_true", help="生成/填充门：拦截占位残留、缺 prompt、引用链问题")
        elif name in ("build", "web-build"):
            p.add_argument("--dest", help="输出目录（默认 distributions/ 或 distributions/web）")
    return ap


def main(argv=None):
    ap = argparse.ArgumentParser(description="Galgame Ren'Py 原生工程工具")
    sub = ap.add_subparsers(dest="command", required=True)
    register_subcommands(sub, wrap=False)
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"[galgame_renpy] {type(exc).__name__}: {exc}")
        raise SystemExit(1)
