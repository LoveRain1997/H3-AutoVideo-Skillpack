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
