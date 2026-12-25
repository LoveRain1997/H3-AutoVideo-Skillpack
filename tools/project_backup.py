#!/usr/bin/env python3
"""工程完整备份与还原（h3av-project-backup/v1）。

备份的是**一个工程**：创作源、提示词、素材、工程配置、引擎视图、参考解析、
Run 历史、分段与成片。模型权重、虚拟环境、引擎安装目录不进 ZIP，只在清单
里记录依赖，避免把几十 GB 权重复制进每个工程。

与 Run 产物归档的区别：`archive_product()` / `backup_product()` 只处理单次
生成产物；本工具做的是可还原的工程快照。

用法：
    python tools/project_backup.py backup <project>
    python tools/project_backup.py backup <project> --out D:/backups/demo.zip
    python tools/project_backup.py restore <backup.zip> --to D:/H3Projects/restored
    python tools/project_backup.py inspect <backup.zip>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

FORMAT = "h3av-project-backup/v1"
MANIFEST_NAME = "backup-manifest.json"
DEFAULT_DIRS = (
    "task", "prompts", "assets", "reference", "refs", "workflows", "tela",
    "segments", "output", "runs", "manifests", "scripts",
)
ROOT_FILES = (
    "project.json", "project.tela.json", "engine-views.json",
    "parameter-snapshot.json", "parameter-catalog.json", "model-catalog.json",
    "reference-resolution.json", "reference-map.json", "execution-policy.json",
    "video-job-spec.json", "workflow-capability.md",
)
WEIGHT_SUFFIXES = (".safetensors", ".ckpt", ".pt", ".pth", ".gguf", ".onnx",
                   ".bin", ".sft")
SKIP_PARTS = {"__pycache__", ".git", ".venv", "venv", "node_modules",
              "dist", ".engine-smoke", ".scaffold_backup", ".incoming",
              "backups", ".build-venv"}
RUNNING_STATES = {"queued", "running", "pause_requested",
                  "stop_requested", "stopping"}


class BackupError(ValueError):
    pass


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def backup_root(project: Path, txn: str | None = None) -> Path:
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", Path(project).resolve().name).strip("_") or "project"
    root = Path(project).resolve() / ".h3-autovideo" / "backups" / name
    return root / txn if txn else root


def backup_file(project: Path, src: Path, txn: str | None = None,
                label: str | None = None) -> Path:
    """Copy one existing project file into the standardized backup directory."""
    project = Path(project).resolve()
    src = Path(src)
    txn = txn or time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    try:
        rel = src.resolve().relative_to(project)
    except ValueError:
        rel = Path(label or src.name)
    dst = backup_root(project, txn) / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    return dst


def _repo_root() -> Path:
    env = os.environ.get("H3_SKILLPACK_ROOT")
    if env and (Path(env) / "VERSION.json").is_file():
        return Path(env).resolve()
    return Path(__file__).resolve().parents[1]


def _is_skipped(rel: Path) -> bool:
    if any(part in SKIP_PARTS for part in rel.parts):
        return True
    low = rel.name.lower()
    if low.endswith((".tmp", ".lock", ".pyc")):
        return True
    if low.endswith(".h3backup.zip"):
        return True
    if rel.suffix.lower() in WEIGHT_SUFFIXES:
        return True
    return False


def _referenced_files(project: Path):
    """把工程配置显式引用的工作流也收进来（文件名不一定含 workflow）。"""
    seen: set[str] = set()
    for name in ("project.json", "project.tela.json"):
        data = read_json(project / name)
        if not isinstance(data, dict):
            continue
        values = [data.get("video_workflow"), data.get("image_workflow")]
        values += [w.get("file") for w in data.get("workflows") or []
                   if isinstance(w, dict)]
        for scene in data.get("scenes") or []:
            if isinstance(scene, dict):
                values += [scene.get("video_workflow"), scene.get("image_workflow")]
        for value in values:
            if not isinstance(value, str) or not value.strip():
                continue
            rel = Path(value)
            if rel.is_absolute() or ".." in rel.parts:
                continue
            path = project / rel
            if path.is_file() and not path.is_symlink() and rel.as_posix() not in seen:
                seen.add(rel.as_posix())
                yield path


def _iter_files(project: Path, include_cache: bool = False):
    seen: set[str] = set()
    def add(path: Path):
        if not path.is_file() or path.is_symlink():
            return
        rel = path.relative_to(project)
        if _is_skipped(rel):
            return
        key = rel.as_posix()
        if key not in seen:
            seen.add(key)
            yield path
    for name in ROOT_FILES:
        path = project / name
        if path.is_file():
            yield from add(path)
    for path in sorted(project.glob("*.json")):
        if path.name in ROOT_FILES:
            continue
        if path.name.startswith(("project.", "workflow.")) \
                or "workflow" in path.name.lower():
            yield from add(path)
    for path in _referenced_files(project):
        yield from add(path)
    for name in DEFAULT_DIRS:
        root = project / name
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            yield from add(path)
    if include_cache:
        for name in (".cache", ".preview-cache"):
            root = project / name
            if root.is_dir():
                for path in sorted(root.rglob("*")):
                    yield from add(path)


def _running_tasks(project: Path) -> list[dict]:
    out = []
    runs = project / "runs"
    if not runs.is_dir():
        return out
    for state_file in sorted(runs.glob("*/task-state.json")):
        state = read_json(state_file) or {}
        if str(state.get("state") or "").lower() in RUNNING_STATES:
            out.append({"path": state_file.relative_to(project).as_posix(),
                        "state": state.get("state"),
                        "task_id": state.get("task_id")})
    return out


def _external_models(project: Path) -> list[dict]:
    found: dict[str, dict] = {}
    for name in ("model-catalog.json", "project.json", "project.tela.json",
                 "execution-policy.json"):
        data = read_json(project / name)
        if not isinstance(data, dict):
            continue
        for key in ("tela_checkpoint", "tela_models"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                found.setdefault(value, {"file": value, "engine": "tela"})
        for engine, body in (data.get("engines") or {}).items():
            if not isinstance(body, dict):
                continue
            for group, rows in body.items():
                if not isinstance(rows, list):
                    continue
                for item in rows:
                    if not isinstance(item, dict):
                        continue
                    file = item.get("file") or item.get("name")
                    if isinstance(file, str) and file.strip():
                        found.setdefault(file, {
                            "file": file, "engine": engine,
                            "group": group,
                            **({"size": item["size"]} if item.get("size") else {}),
                        })
    return sorted(found.values(), key=lambda x: (x.get("engine", ""), x["file"]))


def _active_engine(project: Path) -> str:
    index = read_json(project / "engine-views.json") or {}
    active = str(index.get("active_engine") or "").lower()
    if active:
        return active
    project_data = read_json(project / "project.json") or {}
    return str(project_data.get("engine") or "comfyui").lower()


def _acquire_lock(project: Path) -> Path:
    lock = project / ".h3av-backup.lock"
    for attempt in range(2):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode("ascii"))
            os.close(fd)
            return lock
        except FileExistsError:
            try:
                age = time.time() - lock.stat().st_mtime
            except OSError:
                age = 0
            if attempt == 0 and age > 3600:
                lock.unlink(missing_ok=True)
                continue
            raise BackupError(f"工程正在被另一个备份占用：{lock}") from None
    raise BackupError(f"无法获取备份锁：{lock}")


def _backup_path(project: Path, out: str | None) -> Path:
    if out:
        path = Path(out).expanduser()
        if path.is_dir() or str(out).endswith(("\\", "/")):
            path = path / f"{project.name}-{datetime.now():%Y%m%d-%H%M%S}.h3backup.zip"
        return path.resolve()
    return (project.parent / f"{project.name}-backup-{datetime.now():%Y%m%d-%H%M%S}.h3backup.zip").resolve()


def backup(project: Path, *, out: str | None = None, include_cache: bool = False,
           allow_running: bool = False) -> dict:
    project = project.expanduser().resolve()
    if not project.is_dir() or not (project / "project.json").is_file():
        raise BackupError(f"不是工程目录（缺 project.json）：{project}")
    running = _running_tasks(project)
    if running and not allow_running:
        raise BackupError(
            "工程有未结束的生成任务，拒绝生成看似完整、实际不一致的备份："
            + "、".join(f"{x.get('task_id') or x['path']}({x.get('state')})"
                        for x in running)
            + "；等任务结束，或明确用 --allow-running 记录运行中快照")
    target = _backup_path(project, out)
    if target == project or project in target.parents:
        raise BackupError("备份输出不能指向工程目录内部")
    target.parent.mkdir(parents=True, exist_ok=True)
    lock = _acquire_lock(project)
    try:
        source_files = list(_iter_files(project, include_cache=include_cache))
        if not source_files:
            raise BackupError("没有可备份的文件")
        rows = []
        for path in source_files:
            rel = path.relative_to(project).as_posix()
            rows.append({"path": rel, "size": path.stat().st_size,
                         "sha256": _sha256_file(path)})
        version = read_json(_repo_root() / "VERSION.json") or {}
        manifest = {
            "format": FORMAT,
            "project_name": (read_json(project / "project.json") or {}).get("name")
                            or project.name,
            "created_at": now(),
            "skillpack_version": version.get("package_version") or "",
            "active_engine": _active_engine(project),
            "files": rows,
            "external_dependencies": {
                "models": _external_models(project),
                "engines": [{"name": _active_engine(project)}],
            },
            "running_tasks": running,
        }
        fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp",
                                        dir=str(target.parent))
        os.close(fd)
        tmp = Path(tmp_name)
        if tmp.exists():
            tmp.unlink()
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED,
                                 compresslevel=6) as zf:
                zf.writestr(MANIFEST_NAME,
                            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
                for path, row in zip(source_files, rows):
                    zf.write(path, row["path"])
            with zipfile.ZipFile(tmp) as zf:
                bad = zf.testzip()
                names = set(zf.namelist())
                if bad:
                    raise BackupError(f"备份 ZIP 校验失败：{bad}")
                if MANIFEST_NAME not in names:
                    raise BackupError("备份 ZIP 缺少清单")
                missing = [r["path"] for r in rows if r["path"] not in names]
                if missing:
                    raise BackupError("备份 ZIP 缺文件：" + "、".join(missing[:5]))
            os.replace(tmp, target)
        finally:
            if tmp.exists():
                tmp.unlink()
        return {"ok": True, "backup": str(target), "manifest": manifest,
                "files": len(rows)}
    finally:
        lock.unlink(missing_ok=True)


def _safe_member(info: zipfile.ZipInfo) -> str:
    return _safe_rel(info.filename, info)


def _safe_rel(name: str, info: zipfile.ZipInfo | None = None) -> str:
    name = str(name or "")
    if "\\" in name or name.startswith("/") or name.startswith("\\"):
        raise BackupError(f"ZIP 含非法路径：{name}")
    rel = Path(name)
    if rel.is_absolute() or ".." in rel.parts or any(p in ("", ".") for p in rel.parts):
        raise BackupError(f"ZIP 含路径穿越：{name}")
    if info is not None:
        mode = (info.external_attr >> 16) & 0o170000
        if mode == 0o120000:
            raise BackupError(f"ZIP 含符号链接：{name}")
    return rel.as_posix()


def _read_manifest(zf: zipfile.ZipFile) -> dict:
    try:
        raw = zf.read(MANIFEST_NAME)
    except KeyError as ex:
        raise BackupError("不是 H3 工程备份：缺少 backup-manifest.json") from ex
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as ex:
        raise BackupError("backup-manifest.json 不是合法 JSON") from ex
    if manifest.get("format") != FORMAT:
        raise BackupError(f"不支持的备份格式：{manifest.get('format')!r}")
    if not isinstance(manifest.get("files"), list):
        raise BackupError("备份清单缺 files")
    return manifest


def inspect(archive: Path) -> dict:
    archive = archive.expanduser().resolve()
    if not archive.is_file():
        raise BackupError(f"备份文件不存在：{archive}")
    with zipfile.ZipFile(archive) as zf:
        manifest = _read_manifest(zf)
        names = {_safe_member(i) for i in zf.infolist() if not i.is_dir()}
        expected = set()
        for row in manifest["files"]:
            if not isinstance(row, dict) or not isinstance(row.get("path"), str) \
                    or not row["path"]:
                raise BackupError("备份清单含非法文件条目")
            expected.add(_safe_rel(row["path"]))
        extra = names - expected - {MANIFEST_NAME}
        missing = expected - names
        if extra:
            raise BackupError("备份含清单外文件：" + "、".join(sorted(extra)[:5]))
        if missing:
            raise BackupError("备份缺清单内文件：" + "、".join(sorted(missing)[:5]))
        return {"backup": str(archive), "manifest": manifest,
                "files": len(manifest["files"])}


def restore(archive: Path, to: Path, *, force: bool = False) -> dict:
    archive = archive.expanduser().resolve()
    to = to.expanduser().resolve()
    info = inspect(archive)
    manifest = info["manifest"]
    if to.exists() and any(to.iterdir()) and not force:
        raise BackupError(f"还原目标非空：{to}；换一个新目录，或明确用 --force 覆盖同名文件")
    to.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{to.name}.restore-", dir=str(to.parent)))
    try:
        with zipfile.ZipFile(archive) as zf:
            for item in zf.infolist():
                if item.is_dir():
                    continue
                rel = _safe_member(item)
                if rel == MANIFEST_NAME:
                    continue
                dest = staging / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(item) as src, dest.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=1 << 20)
        for row in manifest["files"]:
            path = staging / _safe_rel(row["path"])
            if not path.is_file():
                raise BackupError(f"还原缺文件：{row['path']}")
            if path.stat().st_size != row.get("size"):
                raise BackupError(f"文件大小不符：{row['path']}")
            if _sha256_file(path) != row.get("sha256"):
                raise BackupError(f"文件哈希不符：{row['path']}")
        if to.exists():
            shutil.copytree(staging, to, dirs_exist_ok=True)
        else:
            os.replace(staging, to)
        return {"ok": True, "restored": str(to), "files": len(manifest["files"]),
                "manifest": manifest}
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def summarize_manifest(manifest: dict) -> list[str]:
    return [
        f"工程：{manifest.get('project_name') or '-'}",
        f"创建：{manifest.get('created_at') or '-'}",
        f"Skillpack：{manifest.get('skillpack_version') or '-'}"
        f"｜引擎 {manifest.get('active_engine') or '-'}",
        f"文件：{len(manifest.get('files') or [])}",
        f"模型依赖：{len((manifest.get('external_dependencies') or {}).get('models') or [])}",
    ]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="工程完整备份与还原")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup")
    b.add_argument("project")
    b.add_argument("--out")
    b.add_argument("--include-cache", action="store_true")
    b.add_argument("--allow-running", action="store_true")
    b.add_argument("--json", action="store_true")
    i = sub.add_parser("inspect")
    i.add_argument("archive")
    i.add_argument("--json", action="store_true")
    r = sub.add_parser("restore")
    r.add_argument("archive")
    r.add_argument("--to", required=True)
    r.add_argument("--force", action="store_true")
    r.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "backup":
            result = backup(Path(args.project), out=args.out,
                            include_cache=args.include_cache,
                            allow_running=args.allow_running)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print(f"OK 备份 {result['files']} 个文件 -> {result['backup']}")
                for line in summarize_manifest(result["manifest"]):
                    print("  " + line)
            return 0
        if args.cmd == "inspect":
            result = inspect(Path(args.archive))
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print("\n".join(summarize_manifest(result["manifest"])))
            return 0
        result = restore(Path(args.archive), Path(args.to), force=args.force)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"OK 还原 {result['files']} 个文件 -> {result['restored']}")
        return 0
    except (BackupError, OSError, zipfile.BadZipFile) as ex:
        print(f"FAIL {ex}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raise SystemExit(main())
