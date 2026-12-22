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
import tempfile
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
    "tools/design_binding.py": "tools/design_binding.py",
    "tools/dance_jobs.py": "tools/dance_jobs.py",
    "tools/run_dependencies.py": "tools/run_dependencies.py",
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


def _git_run(repo: Path, *args: str) -> tuple[bool, str, str]:
    """Return (ok, stdout, error). Never collapse execution failures into empty output."""
    try:
        proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, "", f"{type(exc).__name__}: {exc}"
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().replace("\n", " ")[:240]
        return False, "", f"git exited {proc.returncode}: {detail or 'no diagnostic output'}"
    return True, proc.stdout, ""


def _load_template_histories(repo: Path, rels: list[str],
                             cache: dict[str, dict] | None = None) -> dict[str, dict]:
    """Fetch blob histories for all requested template paths in one git log call."""
    cache = cache if cache is not None else {}
    missing = sorted({rel for rel in rels if rel not in cache})
    if missing:
        ok, output, error = _git_run(repo, "log", "--all", "--raw", "--no-abbrev", "--format=%H", "--", *missing)
        if not ok:
            for rel in missing:
                cache[rel] = {"ok": False, "blobs": set(), "error": error}
        else:
            blobs_by_rel = {rel: set() for rel in missing}
            for line in output.splitlines():
                if not _RAW_BLOB.match(line):
                    continue
                parts = line.split("\t")
                if len(parts) < 2:
                    continue
                for path in parts[1:]:
                    if path in blobs_by_rel:
                        for blob in _RAW_BLOB.match(line).groups():
                            if blob != "0" * 40:
                                blobs_by_rel[path].add(blob)
            for rel in missing:
                cache[rel] = {"ok": True, "blobs": blobs_by_rel[rel], "error": ""}
    return {rel: cache[rel] for rel in rels}


def template_provenance(repo: Path, dst: Path, template: Path, *,
                        history_cache: dict[str, dict] | None = None) -> dict:
    """Classify a project copy against the template's git history.

    status:
      old_template  unchanged copy of an earlier template revision
      user_modified template history is readable and the copy differs from it
      unverifiable  git history/hash failed; reason keeps the concrete diagnostic
    """
    try:
        repo = Path(repo).resolve()
        rel = Path(template).resolve().relative_to(repo).as_posix()
    except ValueError:
        return {"old_template": False, "status": "unverifiable", "reason": "template path is outside repo"}
    history = _load_template_histories(repo, [rel], history_cache)[rel]
    if not history["ok"]:
        return {"old_template": False, "status": "unverifiable", "reason": history["error"]}
    if not history["blobs"]:
        return {"old_template": False, "status": "user_modified", "reason": "template has no committed history for this path"}
    # --path 让 git 按模板路径的换行规则归一后再算 blob，和仓库里存的一致
    ok, output, error = _git_run(repo, "hash-object", f"--path={rel}", str(dst))
    blob = output.strip() if ok else ""
    if not ok or not blob:
        return {"old_template": False, "status": "unverifiable",
                "reason": error or "git hash-object returned no blob id"}
    if any(blob.startswith(seen) for seen in history["blobs"]):
        return {"old_template": True, "status": "old_template", "reason": ""}
    return {"old_template": False, "status": "user_modified", "reason": ""}


def prefetch_template_histories(repo: Path, templates: list[Path],
                                cache: dict[str, dict] | None = None) -> dict[str, dict]:
    rels = []
    for template in templates:
        try:
            rels.append(template.resolve().relative_to(Path(repo).resolve()).as_posix())
        except ValueError:
            continue
    return _load_template_histories(Path(repo).resolve(), rels, cache)


def is_untouched_older_template(repo: Path, dst: Path, template: Path, *,
                                history_cache: dict[str, dict] | None = None) -> bool:
    """工程里的文件与当前模板不一致时，判断它是不是某个旧版模板的原样副本。

    模板随仓库升级而变，从旧版模板原样复制出来的工程文件因此「与模板不一致」，但没有人手改它。
    只有 skillpack 是 git 仓库、且该文件与历史上某一版模板是同一个 blob 时才下这个结论；
    判断不了返回 False，由调用方用不指认手改的措辞。
    """
    return bool(template_provenance(repo, dst, template, history_cache=history_cache)["old_template"])


def _is_old_template(repo: Path, dst: Path, src: Path, *,
                     history_cache: dict[str, dict] | None = None) -> bool:
    return is_untouched_older_template(repo, dst, src, history_cache=history_cache)


def plan_runtime(project: Path, repo: Path = REPO) -> dict:
    project = Path(project).resolve()
    repo = Path(repo).resolve()
    rows = []
    stale_templates = []
    for rel, src_rel in RUNTIME_FILES.items():
        src = repo / src_rel
        if not src.is_file():
            continue
        dst = project / rel
        row = {"path": rel, "source": src_rel, "exists": dst.is_file(),
               "up_to_date": False, "status": "missing", "user_modified": False,
               "old_template": False, "template_provenance": "not_checked",
               "provenance_note": ""}
        if dst.is_file():
            same = _sha(dst) == _sha(src)
            row["up_to_date"] = same
            if same:
                row["status"] = "current"
                row["template_provenance"] = "current"
            else:
                row["status"] = "outdated"
                row["_template"] = src
                stale_templates.append(src)
        rows.append(row)
    history_cache: dict[str, dict] = {}
    if stale_templates:
        prefetch_template_histories(repo, stale_templates, history_cache)
    for row in rows:
        src = row.pop("_template", None)
        if src is None:
            continue
        provenance = template_provenance(repo, project / row["path"], src, history_cache=history_cache)
        row["old_template"] = bool(provenance["old_template"])
        row["user_modified"] = not row["old_template"]
        row["template_provenance"] = provenance["status"]
        row["provenance_note"] = provenance["reason"]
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
        fd, tmp_name = tempfile.mkstemp(prefix="." + dst.name + ".", suffix=".tmp",
                                        dir=str(dst.parent))
        os.close(fd)
        try:
            shutil.copyfile(src, tmp_name)
            os.replace(tmp_name, dst)
        finally:
            try:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
            except OSError:
                pass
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
    receipt_path = receipt_dir / f"{txn}.json"
    fd, tmp_name = tempfile.mkstemp(prefix="." + receipt_path.name + ".", suffix=".tmp",
                                    dir=str(receipt_dir))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
        os.replace(tmp_name, receipt_path)
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass
    receipt["receipt"] = receipt_path.relative_to(project).as_posix()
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