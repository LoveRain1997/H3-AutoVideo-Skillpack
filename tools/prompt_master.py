# -*- coding: utf-8 -*-
"""Progressive-authoring container: split prompts/prompts-master.md into per-Job prompt files.

The master file is only a human/AI working container. It is appended one completed Job at a
time by the director AI; this module is a deterministic file operation and never writes or
edits prompt prose. Execution tools keep reading the per-Job prompt files exactly as before.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

MASTER_REL = "prompts/prompts-master.md"
MASTER_NAME = "prompts-master.md"
MARKER_RE = re.compile(
    r"^\s*<!--\s*JOB\s*:\s*([A-Za-z0-9][A-Za-z0-9_.-]*)\s*-->\s*$"
)


class PromptMasterError(ValueError):
    """The master file or the declared prompt targets cannot be split safely."""


def is_master_prompt_file(path) -> bool:
    return Path(str(path)).name.lower() == MASTER_NAME


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _safe_rel(root: Path, raw: str, *, error_label: str) -> str:
    path = Path(str(raw).strip().replace("\\", "/"))
    if (not path.name or path.anchor or ".." in path.parts or ":" in str(path)
            or (root / path).resolve() != root / path):
        raise PromptMasterError(f"{error_label} 不是工程内相对路径：{raw!r}")
    return path.as_posix()


def job_bindings(root, route, *, plan=None, board=None):
    """Execution order and names from the route's own Job resolver, including missing files."""
    root = Path(root).resolve()
    if route == "drama":
        from drama_binding import job_prompt_rel
        if plan is None:
            plan = _read_json(root / "task/drama/drama-plan.json")
        jobs = [job for scene in (plan or {}).get("scenes") or [] if isinstance(scene, dict)
                for job in scene.get("jobs") or [] if isinstance(job, dict)]
        pairs = [(job.get("job_id") or job.get("id"), job_prompt_rel(job, i))
                 for i, job in enumerate(jobs, 1)]
    elif route == "dance":
        import dance_jobs
        jobs = (dance_jobs.jobs_for_root(root) if board is None
                else dance_jobs.jobs_for_storyboard(board))
        pairs = [(job["id"], job["prompt_file"]) for job in jobs]
    else:
        return []
    seen = set()
    bindings = []
    for jid, raw in pairs:
        rel = _safe_rel(root, raw, error_label=f"{jid} 的 prompt_file")
        if not rel.startswith("prompts/") or is_master_prompt_file(rel) or not rel.endswith(".md"):
            raise PromptMasterError(f"{jid} 的执行提示词必须是 prompts/ 内独立的 Markdown 文件：{rel}")
        if Path(rel) in seen:
            raise PromptMasterError(f"多个 Job 指向同一提示词文件：{rel}")
        seen.add(Path(rel))
        bindings.append((jid, rel))
    return bindings


def dance_prompt_files(root, directory):
    """Keep standalone checks usable for legacy folders and include every bound Job."""
    root, directory = Path(root), Path(directory)
    files = sorted(p for p in directory.glob("*.md")
                   if re.fullmatch(r"(?:seg|job)\d{2,3}(?:-j\d{2,3})?\.md", p.name, re.I))
    if directory.resolve() != (root / "prompts").resolve():
        return files
    bound = [root / rel for _, rel in job_bindings(root, "dance") if (root / rel).is_file()]
    return list(dict.fromkeys(bound + files))


def declared_prompt_targets(root) -> dict[str, str]:
    """Split only to dedicated prompt files. An incomplete plan is never a partial split."""
    try:
        root = Path(root)
        mode = (_read_json(root / "project.manifest.json") or {}).get("mode")
        if not mode:
            mode = "drama" if (root / "task/drama/drama-plan.json").is_file() else "dance"
        pairs = job_bindings(root, mode)
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise PromptMasterError(f"Job 清单无法解析：{exc}") from exc
    if not pairs:
        raise PromptMasterError("无法定位工程提示词清单：需要 drama-plan.json 或 storyboard.json")
    targets = {}
    for jid, rel in pairs:
        if not jid or str(jid) in targets:
            raise PromptMasterError(f"Job 标识缺失或重复：{jid}")
        targets[str(jid)] = rel
    return targets


def parse_master(text: str) -> list[tuple[str, str]]:
    """Parse ``<!-- JOB: <id> -->`` delimited blocks, preserving prose verbatim."""
    blocks: list[list[str]] = []
    ids: list[str] = []
    current = None
    for line in text.splitlines():
        match = MARKER_RE.match(line)
        if match:
            jid = match.group(1)
            if jid in ids:
                raise PromptMasterError(f"母文件内 Job 标记重复：{jid}")
            current = []
            ids.append(jid)
            blocks.append(current)
            continue
        if current is not None:
            current.append(line)
    if not ids:
        raise PromptMasterError(
            "母文件没有 Job 边界标记；每个 Job 前写一行 <!-- JOB: <job_id> -->"
        )
    parsed: list[tuple[str, str]] = []
    for jid, lines in zip(ids, blocks):
        body = "\n".join(lines).strip("\r\n")
        if not body.strip():
            raise PromptMasterError(f"Job 标记下没有正文：{jid}")
        parsed.append((jid, body + "\n"))
    return parsed


def _normalized(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def split_master(root, *, master_rel: str = MASTER_REL, force: bool = False,
                 check: bool = False) -> dict:
    """Split a complete master prompt file into the declared per-Job prompt files.

    Requires every declared Job exactly once; refuses partial splits, unknown Job ids,
    empty blocks and unsafe paths. Existing differing prompt files are never overwritten
    unless ``force=True``; ``check=True`` performs no writes.
    """
    root = Path(root).resolve()
    if not root.is_dir():
        raise PromptMasterError(f"工程目录不存在：{root}")
    master_display = _safe_rel(root, master_rel, error_label="母文件")
    master_path = root / master_display
    if not master_path.is_file():
        raise PromptMasterError(f"母文件不存在：{master_rel}")
    try:
        master_text = master_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise PromptMasterError(f"母文件无法读取：{exc}") from exc

    targets = declared_prompt_targets(root)
    if any(master_path == root / rel for rel in targets.values()):
        raise PromptMasterError("母文件不能同时作为拆分目标")
    blocks = parse_master(master_text)
    master_ids = [jid for jid, _ in blocks]
    unknown = [jid for jid in master_ids if jid not in targets]
    missing = [jid for jid in targets if jid not in master_ids]
    if unknown or missing:
        details = []
        if unknown:
            details.append(f"未声明的 Job：{unknown}")
        if missing:
            details.append(f"尚未完成的 Job：{missing}")
        raise PromptMasterError("母文件必须完整覆盖已声明 Job；" + "；".join(details))

    planned, conflicts, unchanged = [], [], []
    for jid, body in blocks:
        rel = targets[jid]
        target = (root / rel).resolve()
        if not target.is_relative_to(root):
            raise PromptMasterError(f"{jid} 的目标路径越界：{rel}")
        row = {"job_id": jid, "prompt_file": rel, "bytes": len(body.encode("utf-8")),
               "action": "create"}
        if target.is_file():
            try:
                old = _normalized(target.read_text(encoding="utf-8-sig"))
            except OSError as exc:
                raise PromptMasterError(f"目标提示词无法读取：{rel}（{exc}）") from exc
            if old == _normalized(body):
                row["action"] = "unchanged"
                unchanged.append(rel)
            elif check or not force:
                row["action"] = "conflict"
                conflicts.append(rel)
            else:
                row["action"] = "overwrite"
        planned.append(row)

    result = {
        "schema": "prompt-master-split/v1",
        "master": master_display,
        "jobs": len(planned),
        "planned": planned,
        "written": [],
        "unchanged": unchanged,
        "conflicts": conflicts,
    }
    if check:
        result["status"] = "IN_SYNC" if not conflicts and not any(
            row["action"] == "create" for row in planned) else "OUT_OF_SYNC"
        return result
    if conflicts:
        result["status"] = "CONFLICT"
        return result

    outputs = {row["prompt_file"]: body.encode("utf-8")
               for row, (_, body) in zip(planned, blocks)
               if row["action"] in ("create", "overwrite")}
    if outputs:
        from artifact_compiler import _atomic_commit
        try:
            changes, _ = _atomic_commit(root, outputs)
        except (OSError, ValueError, RuntimeError) as exc:
            raise PromptMasterError(f"拆分提示词失败：{exc}") from exc
        result["written"] = [item["path"] for item in changes if item["changed"]]
    result["status"] = "SPLIT"
    return result
