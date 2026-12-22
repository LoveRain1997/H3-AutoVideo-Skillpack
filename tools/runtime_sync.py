#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Transactional sync of official runtime copies in a project.

One call lists every stale/missing runtime copy at once, backs up replaced
files under .h3-autovideo/backups/<project-id>/<transaction-id>/, copies the
official sources, verifies sha256, and writes a receipt under
.h3-autovideo/sync-receipts/<transaction-id>.json.

Never touches user assets, prompts, project.json, or extra_model_paths.yaml.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# Relative destination in project -> relative official source in Skillpack.
RUNTIME_FILES = {
    "run_all.py": "runner/run_all.py",
    "task/build.py": "templates/build.py",
    "start_gen.ps1": "templates/start_gen.ps1",
    "一键启动.bat": "templates/一键启动.bat",
    "tools/validate_extra_model_paths.py": "tools/validate_extra_model_paths.py",
    "tools/tela_env.py": "tools/tela_env.py",
    "tools/compat.py": "tools/compat.py",
    "tools/tela_upscale.py": "tools/tela_upscale.py",
    "tela/profiles.json": "templates/tela/profiles.json",
}

PRESERVED_CONFIG = ("extra_model_paths.yaml", "project.json", "execution-policy.json")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", text).strip("_") or "project"


def backup_root(project: Path, txn: str | None = None) -> Path:
    root = Path(project).resolve() / ".h3-autovideo" / "backups" / _safe_name(Path(project).resolve().name)
    return root / txn if txn else root


def backup_file(project: Path, src: Path, txn: str | None = None,
                label: str | None = None) -> Path:
    """Copy an existing project file into the standardized backup directory."""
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


_RAW_BLOB = re.compile(r"^:\d{6} \d{6} ([0-9a-f]+) ([0-9a-f]+)")


def _git(repo: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout if r.returncode == 0 else ""


def is_untouched_older_template(repo: Path, dst: Path, template: Path) -> bool:
    """工程里的文件与当前模板不一致时，判断它是不是某个旧版模板的原样副本。

    模板随仓库升级而变，从旧版模板原样复制出来的工程文件因此「与模板不一致」，但没有人手改它。
    只有 skillpack 是 git 仓库、且该文件与历史上某一版模板是同一个 blob 时才下这个结论；
    判断不了返回 False，由调用方用不指认手改的措辞。
    """
    try:
        rel = template.relative_to(repo).as_posix()
    except ValueError:
        return False
    # --no-abbrev：raw 行默认只给 7 位缩写 blob 号，和 hash-object 的全号比不上
    log = _git(repo, "log", "--all", "--raw", "--no-abbrev", "--format=%H", "--", rel)
    seen: set[str] = set()
    for line in log.splitlines():
        m = _RAW_BLOB.match(line)
        if m:
            seen.update(m.groups())
    seen.discard("0" * 40)
    if not seen:
        return False
    # --path 让 git 按模板路径的换行规则归一后再算 blob，和仓库里存的一致
    blob = _git(repo, "hash-object", f"--path={rel}", str(dst)).strip()
    return bool(blob) and any(blob.startswith(s) for s in seen)


def _is_old_template(repo: Path, dst: Path, src: Path) -> bool:
    return is_untouched_older_template(repo, dst, src)


def plan_runtime(project: Path, repo: Path = REPO) -> dict:
    project = Path(project).resolve()
    repo = Path(repo).resolve()
    rows = []
    for rel, src_rel in RUNTIME_FILES.items():
        src = repo / src_rel
        if not src.is_file():
            continue
        dst = project / rel
        row = {"path": rel, "source": src_rel, "exists": dst.is_file(),
               "up_to_date": False, "status": "missing", "user_modified": False,
               "old_template": False}
        if dst.is_file():
            same = _sha(dst) == _sha(src)
            row["up_to_date"] = same
            if same:
                row["status"] = "current"
            else:
                row["status"] = "outdated"
                old = _is_old_template(repo, dst, src)
                row["old_template"] = old
                row["user_modified"] = not old
        rows.append(row)
    return {"project": str(project), "repo": str(repo), "files": rows,
            "preserved_config": [p for p in PRESERVED_CONFIG if (project / p).exists()]}


def sync_runtime(project: Path, *, repo: Path = REPO, apply: bool = True) -> dict:
    project = Path(project).resolve()
    repo = Path(repo).resolve()
    plan = plan_runtime(project, repo)
    txn = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    changed = [r for r in plan["files"] if r["status"] in ("missing", "outdated")]
    receipt = {
        "schema": "h3av-runtime-sync/v1", "transaction_id": txn,
        "created_at": _now(), "project": str(project), "repo": str(repo),
        "applied": False, "planned": [r["path"] for r in changed], "files": [],
        "verification": {"ok": False},
    }
    if not apply or not changed:
        receipt["applied"] = bool(apply and not changed)
        receipt["verification"]["ok"] = True
        receipt["status"] = "up_to_date" if not changed else "planned"
        return receipt
    entries = []
    ok = True
    for row in changed:
        rel = row["path"]
        src = repo / row["source"]
        dst = project / rel
        before = _sha(dst) if dst.is_file() else None
        backup = None
        if dst.is_file():
            backup = backup_file(project, dst, txn).relative_to(project).as_posix()
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(f".{dst.name}.{os.getpid()}.tmp")
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
        after = _sha(dst)
        verified = after == _sha(src)
        ok = ok and verified
        entries.append({
            "path": rel, "source": row["source"], "status": "synced",
            "before_sha256": before, "after_sha256": after,
            "backup": backup, "user_modified": row["user_modified"],
            "old_template": row["old_template"], "verified": verified,
        })
    receipt.update(applied=True, files=entries, status="synced" if ok else "verification_failed",
                   verification={"ok": ok, "checked": len(entries)})
    receipt_dir = project / ".h3-autovideo" / "sync-receipts"
    receipt_dir.mkdir(parents=True, exist_ok=True)
    (receipt_dir / f"{txn}.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8", newline="\n")
    receipt["receipt"] = (receipt_dir / f"{txn}.json").relative_to(project).as_posix()
    return receipt


def sync_errors(root: Path, repo: Path = REPO) -> list[str]:
    """Check shell/runtime compatibility facts that do not need an engine."""
    errs: list[str] = []
    bat = Path(root) / "一键启动.bat"
    if bat.is_file():
        raw = bat.read_bytes()
        try:
            raw.decode("ascii")
        except UnicodeDecodeError:
            errs.append("一键启动.bat 含非 ASCII 字节：BAT 必须是纯 ASCII 转发入口")
        if b"\r\n" not in raw and b"\n" in raw:
            errs.append("一键启动.bat 必须使用 CRLF 换行（CMD 对 LF-only 批处理解析不可靠）")
    return errs