"""Review coverage only: no semantic proxy and no proof of cognition."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path


def targets(root, route):
    root = Path(root).resolve()
    if route not in ("dance", "drama", "motion_transfer", "galgame"):
        raise ValueError("unknown review route: " + str(route))
    patterns = ("scene*.md",) if route == "galgame" else ("seg*.md", "job*.md")
    paths = [p for pattern in patterns for p in (root / "prompts").glob(pattern) if p.is_file()]
    if route == "galgame":
        paths += [p for p in (root / "task/galgame/story-master.json", root / "galgame.json") if p.is_file()]
    result = {}
    for path in sorted(set(paths)):
        if not path.resolve().is_relative_to(root):
            raise ValueError("review target escapes project: " + str(path))
        result[path.relative_to(root).as_posix()] = hashlib.sha256(
            path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return result


def issue(code, reason):
    return {"code": "E_PROMPT_AUDIT_" + code, "reason": reason}


def sections(text, headings):
    found = sorted((m.start(), m.end(), label) for label, pattern in headings.items()
                   for m in re.finditer(pattern, text))
    if [label for _, _, label in found] != list(headings):
        return {}
    return {label: text[end:found[i+1][0] if i+1 < len(found) else len(text)].strip()
            for i, (_, end, label) in enumerate(found)}


def prose_present(text):
    return any(line.strip() and not line.lstrip().startswith(("#", "审核批次：", "审核批次:", "\x60\x60\x60"))
               for line in text.splitlines())


def coverage_errors(text, expected, basis_sha256=None):
    """Verify explicit batch scope, currentness and presence of review prose."""
    errors = []
    covered = set()
    marks = list(re.finditer(r"(?m)^审核批次\s*[:：]\s*(.+)$", text))
    if not marks:
        errors.append(issue("COVERAGE_MISSING", "No reviewed batch declared; perform actual review."))
    for i, mark in enumerate(marks):
        try:
            row = json.loads(mark.group(1))
            files = row["files"]
            if not isinstance(files, dict) or not files or not all(isinstance(k, str) and isinstance(v, str) for k, v in files.items()):
                raise ValueError("files must map reviewed paths to SHA256")
            if basis_sha256 is not None and row.get("basis_sha256") != basis_sha256:
                errors.append(issue("BATCH_BASIS_STALE", f"batch {i+1}: review basis changed; re-review affected design"))
            if row.get("status") != "PASS":
                errors.append(issue("COVERAGE_NOT_PASS", f"batch {i+1}: {row.get('status')!r}"))
            body = text[mark.end():marks[i+1].start() if i+1 < len(marks) else len(text)]
            if not prose_present(body):
                errors.append(issue("BATCH_EMPTY", f"batch {i+1}: missing review evidence"))
            for name, digest in files.items():
                if name in covered:
                    errors.append(issue("COVERAGE_DUPLICATE", "duplicate reviewed path: " + name))
                covered.add(name)
                if name not in expected:
                    errors.append(issue("COVERAGE_UNKNOWN", "not a current review target: " + name))
                elif expected[name] != digest:
                    errors.append(issue("COVERAGE_STALE", "re-review changed target: " + name))
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            errors.append(issue("COVERAGE_INVALID", f"batch {i+1}: {exc}"))
    missing = sorted(set(expected) - covered)
    if missing:
        errors.append(issue("COVERAGE_PARTIAL", "unreviewed current targets: " + ", ".join(missing)))
    if not expected:
        errors.append(issue("COVERAGE_NO_TARGETS", "no current review targets"))
    return errors


def video_section_errors(parts, root, route, *, basis_sha256=None):
    if not parts:
        return [issue("SECTION_ORDER", "G1/G2/G3 must each occur once in order")]
    errors = []
    for label in ("G1", "G3"):
        if not prose_present(parts[label]):
            errors.append(issue(label + "_EMPTY", label + " has no review evidence"))
    if route in ("dance", "drama", "motion_transfer"):
        try:
            errors += coverage_errors(parts["G2"], targets(root, route), basis_sha256)
        except (OSError, ValueError, TypeError) as exc:
            errors.append(issue("COVERAGE_UNAVAILABLE", str(exc)))
    elif not prose_present(parts["G2"]):
        errors.append(issue("G2_EMPTY", "G2 has no review evidence"))
    return errors


def galgame_errors(text, basis):
    text = text.replace("\r\n", "\n")
    heading = r"(?m)^##\s+G10\s*[-—–]\s*Semantic Review\s*$"
    parts = sections(text, {"G10": heading})
    if not parts:
        return [issue("G10_MISSING", "Perform Galgame G10 review; missing unique G10 chapter")]
    header = re.split(heading, text, maxsplit=1)[0]
    errors = []
    for name, value in {"审计依据 SHA256": basis["basis_sha256"], "G10 结论": "PASS"}.items():
        match = re.findall(r"(?m)^" + re.escape(name) + r"\s*[:：]\s*(.+?)\s*$", header)
        if match != [value]:
            errors.append(issue("G10_STALE_OR_INCOMPLETE", name + " missing, stale or not PASS"))
    mode = re.findall(r"(?m)^审计方式\s*[:：]\s*(.+?)\s*$", header)
    if len(mode) != 1 or mode[0] not in ("SELF_REVIEW", "HOST_INDEPENDENT", "EXTERNAL_EXPLICIT"):
        errors.append(issue("G10_MODE", "record actual reviewer mode"))
    return errors + coverage_errors(parts["G10"], basis["review_targets"], basis["basis_sha256"])


def sync_pending(root, basis):
    """Refresh canonical video audit rows, never transfer a verdict to changed evidence."""
    import tempfile
    path = root / "task/prompt-audit.md"
    if basis["review_receipt_path"] != "task/prompt-audit.md" or path.resolve() != path:
        raise ValueError("仅支持工程内视频 prompt-audit.md")
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig").replace("\r\n", "\n")
    targets = basis["review_targets"]
    if not targets or not basis["prompt_sha256"]:
        raise ValueError("缺少可审提示词")
    head, sep, rest = text.partition("## G1")
    if not sep:
        raise ValueError("请先按模板创建审计标题与 G1/G2/G3")
    changed = set()
    def replace(label, value):
        nonlocal head
        regex = rf"(?m)^([ \t-]*{label}[ \t]*[:：][ \t]*)(.*)$"
        matches = list(re.finditer(regex, head))
        if len(matches) != 1:
            raise ValueError(f"审计模板字段应恰好一处：{label}")
        m = matches[0]
        if m[2].strip() == value:
            return False
        head = head[:m.start(2)] + value + head[m.end(2):]
        return True

    design = replace("审计依据 SHA256", basis["basis_sha256"])
    prompts = replace("审计对象 SHA256", basis["prompt_sha256"])
    seen = set()
    def batch(m):
        row = json.loads(m[1])
        files = row["files"]
        if not isinstance(files, dict) or not files or set(files) - targets.keys() or seen.intersection(files):
            raise ValueError("审核批次有重复或失效路径，请先人工调整覆盖范围")
        seen.update(files)
        current = {name: targets[name] for name in files}
        if design or files != current or row.get("basis_sha256") != basis["basis_sha256"]:
            changed.update(files)
            row.update(files=current, basis_sha256=basis["basis_sha256"], status="NOT_RUN")
            return "审核批次：" + json.dumps(row, ensure_ascii=False)
        return m[0]

    rest = re.sub(r"(?m)^审核批次[ \t]*[:：][ \t]*(.+)$", batch, rest)
    if set(targets) != seen:
        raise ValueError("请先为未覆盖文件划分真实审核批次：" + str(sorted(set(targets)-seen)))
    if design:
        replace("G1 结论", "NOT_RUN")
    if prompts or changed or design:
        replace("G2 结论", "NOT_RUN")
        replace("G3 结论", "NOT_RUN")
        data = head + sep + rest
        if b"\r\n" in raw:
            data = data.replace("\n", "\r\n")
        backup = path.with_suffix("." + hashlib.sha256(raw).hexdigest() + ".bak")
        if not backup.exists():
            with backup.open("xb") as f:
                f.write(raw)
        if backup.read_bytes() != raw:
            raise ValueError("备份内容不一致")
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(data.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf8"))
        try:
            if path.read_bytes() != raw:
                raise ValueError("审计文件已被其他进程修改")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    return {"invalidated_files": sorted(changed), "design_changed": design, "prompts_changed": prompts}
