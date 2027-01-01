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
    rel = Path(str(raw).replace("\\", "/")).as_posix().lstrip("./")
    target = (root / rel).resolve()
    if not rel or Path(rel).is_absolute() or not target.is_relative_to(root):
        raise PromptMasterError(f"{error_label} 不是工程内相对路径：{raw!r}")
    return rel


def declared_prompt_targets(root) -> dict[str, str]:
    """Map every declared Job/Segment id to its execution prompt file.

    Reuses the existing drama-plan / storyboard contracts; no second job registry is created.
    """
    root = Path(root).resolve()
    plan = _read_json(root / "task/drama/drama-plan.json")
    if isinstance(plan, dict):
        targets: dict[str, str] = {}
        index = 0
        for scene in plan.get("scenes") or []:
            if not isinstance(scene, dict):
                continue
            for job in scene.get("jobs") or []:
                index += 1
                if not isinstance(job, dict):
                    continue
                jid = job.get("job_id") or job.get("id")
                if not jid:
                    continue
                raw = (job.get("prompt_path") or job.get("prompt_file")
                       or f"prompts/job{index:02d}.md")
                rel = _safe_rel(root, raw, error_label=f"{jid} 的 prompt_file")
                if jid in targets:
                    raise PromptMasterError(f"drama-plan 中 Job 重复：{jid}")
                if rel in targets.values():
                    raise PromptMasterError(f"drama-plan 中多个 Job 指向同一提示词文件：{rel}")
                targets[str(jid)] = rel
        if targets:
            return targets

    board = _read_json(root / "task/storyboard.json")
    if isinstance(board, dict):
        try:
            import dance_jobs
            jobs = dance_jobs.jobs_for_storyboard(board)
        except Exception as exc:  # noqa: BLE001 - surface the existing validator message
            raise PromptMasterError(f"storyboard.json 的 Job 清单无法解析：{exc}") from exc
        targets = {}
        for job in jobs or []:
            jid = str(job.get("id") or "")
            rel_raw = str(job.get("prompt_file") or "")
            if not jid or not rel_raw:
                continue
            rel = _safe_rel(root, rel_raw, error_label=f"{jid} 的 prompt_file")
            if jid in targets:
                raise PromptMasterError(f"storyboard.json 中 Job 重复：{jid}")
            if rel in targets.values():
                raise PromptMasterError(f"storyboard.json 中多个 Job 指向同一提示词文件：{rel}")
            targets[jid] = rel
        if targets:
            return targets

    raise PromptMasterError(
        "无法定位工程提示词清单：需要 task/drama/drama-plan.json 的 scenes[].jobs[] "
        "或 task/storyboard.json 的段/Job 定义"
    )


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
    master_path = (root / master_rel).resolve()
    if not Path(str(master_rel)).is_absolute() and master_path.is_relative_to(root):
        master_display = master_path.relative_to(root).as_posix()
    else:
        master_display = str(master_rel)
    if not master_path.is_file():
        raise PromptMasterError(f"母文件不存在：{master_rel}")
    try:
        master_text = master_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise PromptMasterError(f"母文件无法读取：{exc}") from exc

    targets = declared_prompt_targets(root)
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

    written = []
    for row, (_, body) in zip(planned, blocks):
        if row["action"] in ("create", "overwrite"):
            target = root / row["prompt_file"]
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(body)
            written.append(row["prompt_file"])
    result["written"] = written
    result["status"] = "SPLIT"
    return result
