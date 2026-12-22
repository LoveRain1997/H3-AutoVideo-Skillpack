#!/usr/bin/env python3
"""工程素材库（asset-manifest/v1）。

素材是工程资产，不是全局模型资源。本工具只管理 `assets/` 下的参考图、
视频、音频、遮罩与文档，计算 SHA256、去重、生成稳定 asset_id，并把来源
（本地文件 / URL）写进工程私有清单；不碰模型目录，不把权重复制进工程。

安全边界（URL 导入）：
- 只允许 http/https；
- 拒绝 localhost、私网、链路本地、保留地址与带账号密码的 URL；
- 每一跳重定向都重新校验目标地址；
- 流式下载到 `assets/.incoming/`，超过 --max-mb 立即中止；
- 校验通过后才原子移入正式素材目录并写清单。

用法：
    python tools/asset_manager.py add <project> --file D:/refs/person.png
    python tools/asset_manager.py add <project> --url https://example.com/ref.png
    python tools/asset_manager.py list <project>
    python tools/asset_manager.py remove <project> --id img_001
"""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import mimetypes
import os
import re
import shutil
import socket
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import runtime_paths

SCHEMA_VERSION = "asset-manifest/v1"
MANIFEST = "assets/manifest.json"
MEDIA_DIRS = {
    "image": "images",
    "video": "videos",
    "audio": "audio",
    "mask": "masks",
    "document": "documents",
}
MEDIA_PREFIX = {"image": "img", "video": "vid", "audio": "aud",
                "mask": "msk", "document": "doc"}
EXT_MEDIA = {
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
    ".bmp": "image", ".gif": "image", ".tif": "image", ".tiff": "image",
    ".mp4": "video", ".mov": "video", ".mkv": "video", ".webm": "video",
    ".avi": "video", ".m4v": "video",
    ".wav": "audio", ".mp3": "audio", ".flac": "audio", ".m4a": "audio",
    ".aac": "audio", ".ogg": "audio",
    ".png.mask": "mask",
    ".pdf": "document", ".txt": "document", ".md": "document",
    ".json": "document", ".csv": "document", ".srt": "document",
}
MIME_PREFIX = {
    "image/": "image", "video/": "video", "audio/": "audio",
    "text/": "document", "application/pdf": "document",
    "application/json": "document",
}
MAX_URL_BYTES = 512 * 1024 * 1024
USER_AGENT = "H3AutoVideo-AssetManager/1.0"


class AssetError(ValueError):
    pass


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json_atomic(path: Path, obj) -> None:
    path = Path(path)
    runtime_paths.atomic_write_if_changed(
        path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_name(name: str) -> str:
    name = Path(str(name or "")).name.strip()
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    name = name.strip(" .")
    return name or "asset.bin"


def _media_from(name: str, mime: str = "") -> str:
    mime = (mime or "").split(";", 1)[0].strip().lower()
    for prefix, media in MIME_PREFIX.items():
        if mime.startswith(prefix):
            return media
    suffix = Path(name).suffix.lower()
    return EXT_MEDIA.get(suffix, "document")


def _kind_for(media: str, kind: str = "") -> str:
    kind = str(kind or "").strip()
    return kind or f"reference_{media}"


def _asset_id_for(assets: list[dict], media: str) -> str:
    prefix = MEDIA_PREFIX.get(media, "ast")
    used = set()
    for item in assets:
        aid = str(item.get("asset_id") or "")
        if aid.startswith(prefix + "_"):
            tail = aid[len(prefix) + 1:]
            if tail.isdigit():
                used.add(int(tail))
    n = 1
    while n in used:
        n += 1
    return f"{prefix}_{n:03d}"


def manifest_path(project: Path) -> Path:
    return project / MANIFEST


def load_manifest(project: Path) -> dict:
    data = read_json(manifest_path(project))
    if data is None:
        return {"schema_version": SCHEMA_VERSION, "assets": []}
    if not isinstance(data, dict) or not isinstance(data.get("assets"), list):
        raise AssetError(f"{manifest_path(project)} 不是合法的 asset-manifest")
    data.setdefault("schema_version", SCHEMA_VERSION)
    return data


def save_manifest(project: Path, data: dict) -> None:
    data["schema_version"] = SCHEMA_VERSION
    data["updated_at"] = now()
    write_json_atomic(manifest_path(project), data)


def _ensure_dirs(project: Path) -> None:
    for sub in MEDIA_DIRS.values():
        (project / "assets" / sub).mkdir(parents=True, exist_ok=True)
    (project / "assets" / ".incoming").mkdir(parents=True, exist_ok=True)


def _resolve_asset(project: Path, rel: str) -> Path:
    path = (project / rel).resolve()
    assets = (project / "assets").resolve()
    try:
        path.relative_to(assets)
    except ValueError as ex:
        raise AssetError(f"素材路径越出 assets/：{rel}") from ex
    return path


def _find_duplicate(assets: list[dict], digest: str, kind: str) -> dict | None:
    for item in assets:
        if item.get("sha256") == digest and item.get("kind") == kind:
            return item
    return None


def import_file(project: Path, source: Path, *, kind: str = "",
                asset_id: str = "", source_info: dict | None = None) -> dict:
    """导入一个本地文件；同内容同 kind 去重，返回已有素材。"""
    project = project.expanduser().resolve()
    source = source.expanduser().resolve()
    if not source.is_file():
        raise AssetError(f"文件不存在：{source}")
    _ensure_dirs(project)
    manifest = load_manifest(project)
    assets = manifest["assets"]
    digest = _sha256_file(source)
    media = _media_from(source.name)
    kind = _kind_for(media, kind)
    duplicate = _find_duplicate(assets, digest, kind)
    if duplicate:
        return {"asset": duplicate, "duplicate": True, "project": str(project)}

    if asset_id:
        if not re.match(r"^[A-Za-z0-9_-]{1,64}$", asset_id):
            raise AssetError(f"asset_id 只允许字母、数字、下划线和短横线：{asset_id!r}")
        if any(str(a.get("asset_id")) == asset_id for a in assets):
            raise AssetError(f"asset_id 已存在：{asset_id}")
    else:
        asset_id = _asset_id_for(assets, media)

    dest_dir = project / "assets" / MEDIA_DIRS[media]
    dest = dest_dir / _safe_name(source.name)
    if dest.exists():
        same = dest.is_file() and _sha256_file(dest) == digest
        if not same:
            dest = dest_dir / f"{dest.stem}-{digest[:8]}{dest.suffix}"
    same_file = dest.exists() and source == dest.resolve()
    if not same_file:
        fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp",
                                        dir=str(dest_dir))
        os.close(fd)
        tmp = Path(tmp_name)
        try:
            shutil.copy2(source, tmp)
            os.replace(tmp, dest)
        finally:
            if tmp.exists():
                tmp.unlink()
    rel = dest.relative_to(project).as_posix()
    entry = {
        "asset_id": asset_id,
        "kind": kind,
        "media": media,
        "path": rel,
        "sha256": digest,
        "size": source.stat().st_size,
        "mime": mimetypes.guess_type(source.name)[0] or "application/octet-stream",
        "source": source_info or {"type": "file", "uri": str(source)},
        "created_at": now(),
    }
    assets.append(entry)
    save_manifest(project, manifest)
    return {"asset": entry, "duplicate": False, "project": str(project)}


def list_assets(project: Path) -> list[dict]:
    return list(load_manifest(project.expanduser().resolve())["assets"])


def remove_asset(project: Path, asset_id: str, *, delete_file: bool = False) -> dict:
    project = project.expanduser().resolve()
    manifest = load_manifest(project)
    found = None
    keep = []
    for item in manifest["assets"]:
        if str(item.get("asset_id")) == asset_id:
            found = item
        else:
            keep.append(item)
    if found is None:
        raise AssetError(f"素材不存在：{asset_id}")
    manifest["assets"] = keep
    save_manifest(project, manifest)
    deleted = False
    if delete_file:
        still_used = any(str(a.get("path")) == str(found.get("path")) for a in keep)
        if not still_used:
            path = _resolve_asset(project, str(found.get("path") or ""))
            if path.is_file():
                path.unlink()
                deleted = True
    return {"removed": found, "deleted_file": deleted}


# ---------------------------------------------------------------- URL 导入


def _validate_url(url: str) -> urllib.parse.ParseResult:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    if parsed.scheme not in ("http", "https"):
        raise AssetError("URL 只允许 http/https")
    if not parsed.hostname:
        raise AssetError("URL 缺少主机名")
    if parsed.username or parsed.password:
        raise AssetError("URL 不能带账号密码")
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or
                                   (443 if parsed.scheme == "https" else 80))
    except OSError as ex:
        raise AssetError(f"无法解析主机 {parsed.hostname}: {ex}") from ex
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            raise AssetError(f"拒绝不安全的目标地址：{parsed.hostname} -> {ip}")
    return parsed


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(url: str, dest: Path, *, max_bytes: int = MAX_URL_BYTES) -> dict:
    _validate_url(url)
    opener = urllib.request.build_opener(_SafeRedirect())
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with opener.open(request, timeout=30) as response:
            final_url = response.geturl()
            _validate_url(final_url)
            mime = response.headers.get_content_type() or ""
            if mime == "text/html":
                raise AssetError("下载内容是 HTML 页面，不是素材文件")
            length = response.headers.get("Content-Length")
            if length and length.isdigit() and int(length) > max_bytes:
                raise AssetError(f"文件超过 {max_bytes} 字节上限")
            total = 0
            with dest.open("wb") as f:
                while True:
                    chunk = response.read(1 << 20)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise AssetError(f"文件超过 {max_bytes} 字节上限")
                    f.write(chunk)
            return {"final_url": final_url, "mime": mime, "bytes": total}
    except urllib.error.HTTPError as ex:
        raise AssetError(f"下载失败 HTTP {ex.code}: {url}") from ex
    except urllib.error.URLError as ex:
        raise AssetError(f"下载失败：{ex.reason}") from ex


def import_url(project: Path, url: str, *, kind: str = "",
               asset_id: str = "", max_bytes: int = MAX_URL_BYTES) -> dict:
    project = project.expanduser().resolve()
    _ensure_dirs(project)
    incoming = project / "assets" / ".incoming"
    fd, temp_name = tempfile.mkstemp(prefix="url-", dir=str(incoming))
    os.close(fd)
    temp = Path(temp_name)
    downloaded: Path | None = None
    try:
        info = _download(url, temp, max_bytes=max_bytes)
        suffix = Path(urllib.parse.urlparse(info["final_url"]).path).suffix
        if not suffix:
            suffix = mimetypes.guess_extension(info.get("mime") or "") or ".bin"
        downloaded = temp.with_name(temp.name + suffix)
        os.replace(temp, downloaded)
        return import_file(
            project, downloaded, kind=kind, asset_id=asset_id,
            source_info={"type": "url", "uri": info["final_url"]})
    finally:
        for path in (temp, downloaded):
            if path is not None and path.exists():
                path.unlink()


# ---------------------------------------------------------------- CLI


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="工程素材库（asset-manifest/v1）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add", help="导入本地文件或 URL")
    add.add_argument("project")
    src = add.add_mutually_exclusive_group(required=True)
    src.add_argument("--file")
    src.add_argument("--url")
    add.add_argument("--kind", default="", help="素材用途，如 reference_image")
    add.add_argument("--id", dest="asset_id", default="")
    add.add_argument("--max-mb", type=int, default=512, help="URL 下载上限（默认 512 MB）")
    add.add_argument("--json", action="store_true")
    ls = sub.add_parser("list", help="列出素材")
    ls.add_argument("project")
    ls.add_argument("--json", action="store_true")
    rm = sub.add_parser("remove", help="从清单移除素材")
    rm.add_argument("project")
    rm.add_argument("--id", dest="asset_id", required=True)
    rm.add_argument("--delete-file", action="store_true",
                    help="同时删除 assets/ 下的实体文件（默认只移除登记）")
    rm.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        project = Path(args.project).expanduser().resolve()
        if args.cmd == "add":
            if args.file:
                result = import_file(project, Path(args.file), kind=args.kind,
                                     asset_id=args.asset_id)
            else:
                result = import_url(project, args.url, kind=args.kind,
                                    asset_id=args.asset_id,
                                    max_bytes=max(1, args.max_mb) * 1024 * 1024)
            asset = result["asset"]
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                dup = "（已存在，复用）" if result.get("duplicate") else ""
                print(f"OK {asset['asset_id']} {asset['kind']} -> {asset['path']}{dup}")
            return 0
        if args.cmd == "list":
            assets = list_assets(project)
            if args.json:
                print(json.dumps({"schema_version": SCHEMA_VERSION,
                                  "assets": assets}, ensure_ascii=False, indent=2))
            else:
                if not assets:
                    print("（还没有素材）")
                for a in assets:
                    print(f"  {a['asset_id']}｜{a['kind']}｜{a['path']}"
                          f"｜{a.get('size', 0)} B")
            return 0
        result = remove_asset(project, args.asset_id,
                              delete_file=args.delete_file)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"已移除 {args.asset_id}"
                  + ("，并删除实体文件" if result["deleted_file"] else ""))
        return 0
    except (AssetError, OSError) as ex:
        print(f"FAIL {ex}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raise SystemExit(main())
