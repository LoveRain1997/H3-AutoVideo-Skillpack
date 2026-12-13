#!/usr/bin/env python3
"""Prompt Artifact Contract: one parser for design, build and final-format gates.

Authority lives in ``core/quality/route-units.json`` under
``routes.<route>.artifact_contract.prompts``.  This module never judges whether
a prompt is artistically good; it only decides what is mechanically decidable:
file name, sequence, marker spelling, marker uniqueness and non-empty body.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
ROUTE_UNITS = REPO / "core" / "quality" / "route-units.json"

CANONICAL_MARKER = "## H3 BODY"
LEGACY_MARKER = "## H3 BODY (English only)"

# A marker candidate is any line that mentions H3 BODY.  Exact spelling is
# checked separately so ``BODYtypo`` / trailing words are rejected, not
# silently accepted by a prefix search.
_MARKER_CANDIDATE = re.compile(r"(?m)^(?P<indent>[ \t]*)(?P<line>.*H3[ \t]+BODY.*)$")
_CANONICAL_LINE = re.compile(r"^##[ \t]+H3[ \t]+BODY[ \t]*$")
_LEGACY_LINE = re.compile(r"^##[ \t]+H3[ \t]+BODY[ \t]+\(English only\)[ \t]*$")
_PIC_REF = re.compile(r"<Picture\s*(\d+)>", re.I)
_NEGATION_TAIL = re.compile(
    r"(?:不要|不得|禁止|避免|不引用|不使用|不能|"
    r"do not|don't|does not|doesn't|never|without|no|not)\s*(?:\w+\s*){0,2}$",
    re.I)


def positive_picture_refs(text: str) -> list[int]:
    """Only affirmative ``<Picture N>`` tags count as image references.

    A negative sentence (“不要引用 <Picture 2>”) is prompt prose, not a
    declaration that a second input image exists.  The clause before each tag
    is inspected up to the nearest sentence punctuation.
    """
    out: list[int] = []
    raw = str(text or "")
    for m in _PIC_REF.finditer(raw):
        prefix = raw[max(0, m.start() - 48):m.start()]
        clause = re.split(r"[。！？；;，,\n.!?]", prefix)[-1].strip()
        if _NEGATION_TAIL.search(clause):
            continue
        out.append(int(m.group(1)))
    return out


def canonical_label(value) -> str:
    """Normalize Picture/Subject/Audio/Video labels without touching prose."""
    s = str(value or "").strip().replace("＜", "<").replace("＞", ">")
    s = re.sub(r"\s+", " ", s)
    m = re.fullmatch(r"<?\s*(picture|subject|audio|video)\s+(\d+)\s*>?", s, re.I)
    if m:
        return f"<{m.group(1).title()} {int(m.group(2))}>"
    return s


@dataclass
class Issue:
    code: str
    message: str
    path: str = ""
    severity: str = "ERROR"

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message,
                "path": self.path, "severity": self.severity}


@dataclass
class PromptContract:
    route: str
    path: str
    filename_pattern: str
    marker: str | None
    body_required: bool
    field_family: str | None
    count_source: str | None
    completion_rule: str | None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedPrompt:
    marker_style: str | None          # canonical | legacy | None
    body: str
    body_start_line: int | None
    issues: list[Issue] = field(default_factory=list)


def _repo_root(root: Path | None = None) -> Path:
    return Path(root) if root is not None else REPO


def load_contract_file(path: Path | None = None) -> dict:
    return json.loads((path or ROUTE_UNITS).read_text(encoding="utf-8"))


def load_route_contract(route: str, *, root: Path | None = None,
                        contract: dict | None = None) -> PromptContract | None:
    doc = contract if contract is not None else load_contract_file(
        _repo_root(root) / "core" / "quality" / "route-units.json")
    entry = ((doc.get("routes") or {}).get(route) or {}).get(
        "artifact_contract", {}).get("prompts")
    if not isinstance(entry, dict):
        return None
    path = str(entry.get("path") or "")
    pattern = str(entry.get("filename_pattern") or path)
    marker = entry.get("marker", CANONICAL_MARKER)
    return PromptContract(
        route=route,
        path=path,
        filename_pattern=pattern,
        marker=None if marker is None else str(marker),
        body_required=bool(entry.get("body_required", marker is not None)),
        field_family=entry.get("field_family"),
        count_source=entry.get("count_source"),
        completion_rule=entry.get("completion_rule"),
        raw=entry,
    )


def _marker_lines(text: str) -> list[tuple[int, str, str]]:
    """Return (line_no, indent, stripped_line) for every H3 BODY candidate."""
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        m = _MARKER_CANDIDATE.match(line)
        if m:
            out.append((i, m.group("indent"), m.group("line").strip()))
    return out


def parse_prompt(text: str, *, marker: str | None = CANONICAL_MARKER) -> ParsedPrompt:
    if marker is None:
        return ParsedPrompt(None, text.strip(), 1, [])

    candidates = _marker_lines(text)
    issues: list[Issue] = []
    if not candidates:
        return ParsedPrompt(None, "", None,
                            [Issue("E_H3_BODY_MISSING", f"缺少 '{marker}' 分隔标记")])

    valid: list[tuple[int, str, str]] = []
    for line_no, indent, line in candidates:
        if indent:
            issues.append(Issue("E_H3_BODY_INVALID",
                                f"第 {line_no} 行 marker 不在行首", severity="ERROR"))
        elif _CANONICAL_LINE.match(line):
            valid.append((line_no, "canonical", line))
        elif _LEGACY_LINE.match(line):
            valid.append((line_no, "legacy", line))
        else:
            issues.append(Issue("E_H3_BODY_INVALID",
                                f"第 {line_no} 行 marker 写法不合法：{line!r}"))

    if len(valid) > 1:
        issues.append(Issue("E_H3_BODY_DUPLICATE",
                            f"出现 {len(valid)} 个 H3 BODY marker，只允许一个"))
    if not valid:
        issues.append(Issue("E_H3_BODY_MISSING", f"缺少合法的 '{marker}' 分隔标记"))
        return ParsedPrompt(None, "", None, issues)

    line_no, style, _ = valid[0]
    body = "\n".join(text.splitlines()[line_no:]).strip()
    if not body:
        issues.append(Issue("E_H3_BODY_EMPTY", "H3 BODY 为空（正文为空）"))
    if style == "legacy":
        issues.append(Issue("N_PROMPT_MARKER_LEGACY",
                            "使用旧写法 '## H3 BODY (English only)'；v0.18 将移除",
                            severity="NOTE"))
    return ParsedPrompt(style, body, line_no + 1, issues)


def validate_file(path: Path, contract: PromptContract) -> list[Issue]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return [Issue("E_PROMPT_CONTRACT_UNREADABLE", f"读取失败：{exc}", str(path))]
    parsed = parse_prompt(text, marker=contract.marker)
    for issue in parsed.issues:
        issue.path = str(path)
    return parsed.issues


def _number_re(pattern: str) -> re.Pattern:
    escaped = re.escape(pattern)
    escaped = escaped.replace(r"\{nn\}", r"(\d{2,})")
    return re.compile(r"^" + escaped + r"$")


def _expected_count(root: Path, contract: PromptContract, plan: dict | None) -> int | None:
    src = contract.count_source or ""
    try:
        if src == "drama_plan.jobs":
            doc = plan or json.loads((root / "task" / "drama" / "drama-plan.json")
                                     .read_text(encoding="utf-8"))
            return sum(len(sc.get("jobs") or []) for sc in doc.get("scenes") or [])
        if src == "segment_plan":
            doc = json.loads((root / "task" / "segment-plan.json").read_text(encoding="utf-8"))
            return len(doc.get("segments") or [])
        if src == "transfer_plan.segments":
            doc = json.loads((root / "master" / "transfer-plan.json").read_text(encoding="utf-8"))
            return len(doc.get("segments") or [])
        if src == "story_master.asset_plan":
            doc = json.loads((root / "task" / "galgame" / "story-master.json")
                             .read_text(encoding="utf-8"))
            return len((doc.get("asset_plan") or {}).get("assets") or [])
    except (OSError, ValueError, TypeError):
        return None
    return None


def _prompt_dir(root: Path, contract: PromptContract) -> Path:
    return root / Path(contract.filename_pattern or contract.path).parent


def validate_design(root: Path, route: str, *, plan: dict | None = None,
                    build_config: dict | None = None,
                    contract: dict | None = None) -> list[Issue]:
    """Validate the prompt contract at design/prompts/build time.

    Missing prompt files are allowed at design time: the contract and declared
    count are still checked.  Once files exist, their names, sequence, marker
    and body are all checked before Build can read them.
    """
    root = Path(root)
    pc = load_route_contract(route, contract=contract)
    if pc is None:
        return [Issue("E_PROMPT_CONTRACT_MISSING",
                      f"route-units 缺少 {route}.artifact_contract.prompts")]

    issues: list[Issue] = []
    bc = build_config
    if bc is None:
        bc_path = root / "task" / "build-config.json"
        if bc_path.is_file():
            try:
                bc = json.loads(bc_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                bc = None
    if isinstance(bc, dict):
        sc = bc.get("scenes")
        declared = []
        if isinstance(sc, dict) and sc.get("prompt_file"):
            declared.append(str(sc["prompt_file"]))
        if isinstance(sc, list):
            declared.extend(str(x.get("prompt_file")) for x in sc if isinstance(x, dict)
                            and x.get("prompt_file"))
        for value in declared:
            if value != pc.filename_pattern:
                issues.append(Issue(
                    "E_PROMPT_NAME",
                    f"build-config.prompt_file={value!r} 与契约 {pc.filename_pattern!r} 不一致"))

    pdir = _prompt_dir(root, pc)
    files = sorted(pdir.glob("*.md")) if pdir.is_dir() else []
    if not files:
        return issues

    rx = _number_re(pc.filename_pattern)
    numbers: list[int] = []
    other_families: set[str] = set()
    for path in files:
        rel = path.relative_to(root).as_posix()
        m = rx.match(rel)
        if not m:
            issues.append(Issue("E_PROMPT_NAME",
                                f"{rel} 不符合契约 {pc.filename_pattern}", rel))
            for fam in ("job", "seg", "scene"):
                if path.name.startswith(fam):
                    other_families.add(fam)
            continue
        numbers.append(int(m.group(1)))
        issues.extend(validate_file(path, pc))

    if len(other_families) >= 1 and any(
            not Path(pc.filename_pattern).name.startswith(fam) for fam in other_families):
        issues.append(Issue(
            "E_PROMPT_MIXED_ROUTE",
            "prompts/ 下混放了不同路线的提示词命名："
            + "、".join(sorted(other_families))))

    if numbers:
        expected_seq = list(range(1, len(numbers) + 1))
        if sorted(numbers) != expected_seq:
            issues.append(Issue(
                "E_PROMPT_SEQUENCE",
                f"提示词序号必须从 01 连续；实际 {sorted(numbers)}"))

    expected = _expected_count(root, pc, plan)
    if expected is not None and len(files) != expected:
        issues.append(Issue(
            "E_COUNT_MISMATCH",
            f"{len(files)} 份提示词，契约要求 {expected} 份（{pc.count_source}）"))

    return issues
