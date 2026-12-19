#!/usr/bin/env python3
"""H3 语法与引用共享解析器（h3-syntax/v1）。

只解析可判定事实：`[Shot N]` 时间码、`<Subject N>` 三种官方写法、
字段族、shot_refs 数量、跨 Job 声线哈希。不判断镜头好坏。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

SHOT_RE = re.compile(r"^\s*\[Shot\s+(\d+)\]\s*(.*)$")
TIME_RE = re.compile(r"\bAt\s+(\d{2}):(\d{2})\.(\d{3})\b")
# Any clock-looking token on the first shot line is illegal, with or without `At`.
CLOCK_RE = re.compile(r"\d{1,2}:\d{2}\.\d{2,3}")
SUBJECT_RE = re.compile(
    r"^\s*<Subject\s+(\d+)>\s*(?:(:|—)\s*(.*)|(is|supplies)\s+(.*))?$",
    re.IGNORECASE,
)
SUBJECT_REF_RE = re.compile(r"<Subject\s+(\d+)>")


@dataclass
class Shot:
    number: int
    timestamp_ms: int | None
    line: int
    text: str = ""


@dataclass
class ShotParse:
    shots: list[Shot] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)

    @property
    def first_has_timestamp(self) -> bool:
        return bool(self.shots and self.shots[0].timestamp_ms is not None)

    @property
    def later_all_timed(self) -> bool:
        return all(s.timestamp_ms is not None for s in self.shots[1:])


@dataclass
class SubjectParse:
    definitions: dict[int, str] = field(default_factory=dict)
    references: set[int] = field(default_factory=set)
    duplicates: list[int] = field(default_factory=list)
    undefined_refs: list[int] = field(default_factory=list)
    orphan_defs: list[int] = field(default_factory=list)


def _ms(minute: str, second: str, milli: str) -> int:
    return (int(minute) * 60 + int(second)) * 1000 + int(milli)


_FIELD_HEAD = re.compile(r"(?m)^\s*(subject_definitions|summary|retention_analysis|"
                         r"detailed_description|integrated_multimodal_description|"
                         r"overall_soundscape|non_diegetic_music)\s*:\s*")
_SHOT_FIELD_NAMES = ("detailed_description", "integrated_multimodal_description")


def shot_field_text(body: str) -> str:
    """[Shot N] 声明只属于镜头正文段（Ref2VA: detailed_description；T2VA 族:
    integrated_multimodal_description）。其余段落按官方指南引用 [Shot N]
    （storyboard 映射、appears-in 清单），不是镜头声明，不参与镜头语法计数。
    两个共用字段都没有时按整文处理（兼容旧格式）。"""
    for name in _SHOT_FIELD_NAMES:
        m = _FIELD_HEAD.search(body)
        while m and m.group(1) != name:
            m = _FIELD_HEAD.search(body, m.end())
        if m:
            nxt = _FIELD_HEAD.search(body, m.end())
            return body[m.end(): nxt.start()] if nxt else body[m.end():]
    return body


def parse_shots(body: str) -> ShotParse:
    out = ShotParse()
    for idx, line in enumerate(body.splitlines(), 1):
        m = SHOT_RE.match(line)
        if not m:
            continue
        number = int(m.group(1))
        rest = m.group(2) or ""
        tm = TIME_RE.search(rest)
        out.shots.append(Shot(number, _ms(*tm.groups()) if tm else None, idx, rest))
    if out.shots:
        first = out.shots[0]
        clock = CLOCK_RE.search(first.text)
        if first.timestamp_ms is not None or clock:
            out.errors.append({"code": "E_SHOT_FIRST_TIMESTAMP",
                               "message": "[Shot 1] 不带时间码，后续才写 At MM:SS.mmm",
                               "shot": 1, "line": first.line,
                               "matched": (clock.group(0) if clock else first.text.strip()[:24])})
        for prev, cur in zip(out.shots, out.shots[1:]):
            if cur.timestamp_ms is None:
                out.errors.append({"code": "E_SHOT_LATER_UNTIMED",
                                   "message": f"[Shot {cur.number}] 缺 At MM:SS.mmm",
                                   "shot": cur.number, "line": cur.line})
            elif prev.timestamp_ms is not None and cur.timestamp_ms <= prev.timestamp_ms:
                out.errors.append({"code": "E_SHOT_TIME_ORDER",
                                   "message": f"[Shot {cur.number}] 时间码未递增",
                                   "shot": cur.number, "line": cur.line,
                                   "actual": f"{cur.timestamp_ms}ms <= {prev.timestamp_ms}ms"})
    return out


def parse_subject_definition(line: str) -> tuple[int, str] | None:
    """Return (number, definition) for recognized definition forms.

    Canonical form is ``<Subject 1>: ...``.  ``is`` and ``supplies`` are
    accepted for compatibility, as are em-dash and standalone label headings.
    """
    m = SUBJECT_RE.match(line)
    if not m:
        return None
    return int(m.group(1)), (m.group(3) or m.group(5) or "").strip()


def parse_subjects(body: str) -> SubjectParse:
    out = SubjectParse()
    # Only the declared field defines subjects. Prose elsewhere may use the same
    # labels at the beginning of sentences without redeclaring a subject.
    m = re.search(r"(?ms)^\s*subject_definitions\s*[:：](.*?)(?=^\s*(?:summary|retention_analysis|detailed_description|integrated_multimodal_description|overall_soundscape|non_diegetic_music)\s*[:：]|\Z)", body)
    head = m.group(1) if m else body
    rest = body[:m.start(1)] + body[m.end(1):] if m else ""
    for line in head.splitlines():
        parsed = parse_subject_definition(line)
        if parsed:
            number, definition = parsed
            if number in out.definitions:
                out.duplicates.append(number)
            else:
                out.definitions[number] = definition
        else:
            for ref in SUBJECT_REF_RE.finditer(line):
                out.references.add(int(ref.group(1)))
    out.references.update(int(ref.group(1)) for ref in SUBJECT_REF_RE.finditer(rest))
    out.undefined_refs = sorted(n for n in out.references if n not in out.definitions)
    out.orphan_defs = sorted(n for n in out.definitions if n not in out.references)
    return out


def validate_field_family(body: str, family: str) -> list[dict]:
    issues: list[dict] = []
    if family == "ref2va":
        required = ("subject_definitions", "summary", "retention_analysis",
                    "detailed_description", "overall_soundscape", "non_diegetic_music")
        for name in required:
            if not re.search(rf"^\s*{re.escape(name)}\s*[:：]", body, re.MULTILINE | re.IGNORECASE):
                issues.append({"code": "E_FIELD_FAMILY_MISSING",
                               "message": f"ref2va 缺字段段 {name}"})
    elif family == "three_field":
        for name in ("subject_definitions", "summary", "detailed_description"):
            if not re.search(rf"^\s*{re.escape(name)}\s*[:：]", body, re.MULTILINE | re.IGNORECASE):
                issues.append({"code": "E_FIELD_FAMILY_MISSING",
                               "message": f"three_field 缺字段段 {name}"})
    elif family not in ("image_prompt", ""):
        issues.append({"code": "E_FIELD_FAMILY_UNKNOWN",
                       "message": f"未知字段族 {family!r}"})
    return issues


def validate_shot_refs(shot_refs, shots: ShotParse) -> list[dict]:
    issues: list[dict] = []
    if shot_refs is None:
        return issues
    if not isinstance(shot_refs, (list, tuple)):
        return [{"code": "E_SHOT_REFS_TYPE", "message": "shot_refs 必须是数组"}]
    if len(shot_refs) != len(shots.shots):
        issues.append({"code": "E_SHOT_REFS_COUNT",
                       "message": f"shot_refs={len(shot_refs)} 与 [Shot N]={len(shots.shots)} 不一致"})
    return issues


def validate_voice_bindings(contexts: list[dict]) -> list[dict]:
    """同一角色在不同 Job 的声线哈希必须一致。"""
    seen: dict[str, str] = {}
    issues: list[dict] = []
    for ctx in contexts or []:
        if not isinstance(ctx, dict):
            continue
        hashes = ctx.get("voice_profile_hashes")
        if not isinstance(hashes, dict):
            continue
        for character_id, digest in hashes.items():
            if character_id in seen and seen[character_id] != digest:
                issues.append({
                    "code": "E_VOICE_HASH_DRIFT",
                    "message": f"角色 {character_id} 的声线哈希在 Job 间不一致："
                               f"{seen[character_id]} != {digest}",
                })
            else:
                seen[character_id] = digest
    return issues
