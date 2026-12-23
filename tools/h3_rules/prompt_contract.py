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
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:  # package import in gates
    from . import syntax as h3syntax
except ImportError:  # generated build.py loads this file by path, not as a package
    import importlib.util as _ilu
    _spec = _ilu.spec_from_file_location(
        "_h3_syntax_for_prompt_contract", Path(__file__).with_name("syntax.py"))
    h3syntax = _ilu.module_from_spec(_spec)
    sys.modules[_spec.name] = h3syntax
    _spec.loader.exec_module(h3syntax)

try:
    import timeunits as _timeunits
except ImportError:
    _tu_spec = _ilu.spec_from_file_location(
        "_h3_timeunits_for_prompt_contract", Path(__file__).resolve().parents[1] / "timeunits.py")
    _timeunits = _ilu.module_from_spec(_tu_spec)
    sys.modules[_tu_spec.name] = _timeunits
    _tu_spec.loader.exec_module(_timeunits)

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


def parse_audit_fields(text: str) -> dict[str, str]:
    """Parse prompt-audit header key/value lines once for all callers.

    Accepts the historical markdown variants: leading bullets, bold/backtick
    wrapping around labels, and ``G1 结论`` / ``G1 Result`` / ``G1`` verdict
    spellings.  Values are returned verbatim (outer whitespace removed) so
    callers keep their own strict formatting/verdict checks.
    """
    fields: dict[str, str] = {}
    normalized = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    for raw in normalized.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^[ \t]*[-*][ \t]+", "", line)
        line = line.strip().strip("*` ").lstrip("- ").strip()
        m = re.match(r"^(.+?)\s*[:：]\s*(.*?)\s*$", line)
        if not m:
            continue
        label = re.sub(r"\s+", " ", m.group(1)).strip().strip("*`_ ").strip()
        value = m.group(2).strip()
        if not label:
            continue
        fields.setdefault(label, value)
        base = re.sub(r"\s+(?:结论|Result)$", "", label, flags=re.I).strip()
        if base and base != label:
            fields.setdefault(base, value)
    return fields


@dataclass
class Issue:
    code: str
    message: str
    path: str = ""
    severity: str = "ERROR"
    line: int | None = None
    shot: int | None = None
    actual: str | None = None
    expected: str | None = None
    action: str | None = None
    repair_class: str = "requires_author"
    validator: str = "prompt_contract"

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "message": self.message,
                               "path": self.path, "severity": self.severity}
        location = {}
        if self.line is not None:
            location["line"] = self.line
        if self.shot is not None:
            location["shot"] = self.shot
        if location:
            out["location"] = location
        for key in ("actual", "expected", "action"):
            value = getattr(self, key)
            if value is not None:
                out[key] = value
        out["repair_class"] = self.repair_class
        out["validator"] = self.validator
        return out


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


def _dance_segment(root: Path, index: int) -> tuple[dict | None, Issue | None]:
    """The storyboard is the only Shot authority for a dance segment."""
    path = root / "task" / "storyboard.json"
    if not path.is_file():
        return None, Issue(
            "E_SHOT_DESIGN_MISSING",
            "dance prompt has no task/storyboard.json: write the Shot Timeline "
            "before prompts; a Segment is a generation window, not one shot",
            str(path))
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, Issue("E_SHOT_DESIGN_INVALID", f"storyboard unreadable: {exc}", str(path))
    segments = doc.get("segments") if isinstance(doc, dict) else None
    if not isinstance(segments, list) or not (1 <= index <= len(segments)):
        return None, Issue(
            "E_SHOT_DESIGN_INVALID",
            f"storyboard has no segment #{index}; prompts and storyboard must be in the same order",
            str(path))
    seg = segments[index - 1]
    return (seg if isinstance(seg, dict) else None), None


def _drama_job(plan: dict | None, index: int) -> dict | None:
    if not isinstance(plan, dict):
        return None
    jobs = [j for sc in plan.get("scenes", []) if isinstance(sc, dict)
            for j in sc.get("jobs", []) if isinstance(j, dict)]
    return jobs[index - 1] if 0 < index <= len(jobs) else None


def validate_prompt_shots(path: Path, index: int, route: str, root: Path,
                          plan: dict | None = None) -> list[Issue]:
    """Shot syntax is a prompt-contract fact, not a late-stage format nicety.

    A dance Segment may contain one shot or many; the count comes from
    task/storyboard.json.  A drama Job uses its shot_refs.  The first `[Shot 1]`
    carries no timestamp; every later shot starts with `At MM:SS.mmm`.
    Independent problems are accumulated so one run surfaces all of them.
    """
    if route not in ("dance", "drama"):
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return [Issue("E_PROMPT_CONTRACT_UNREADABLE", f"读取失败：{exc}", str(path))]
    parsed_prompt = parse_prompt(text)
    body = parsed_prompt.body
    shot_text = h3syntax.shot_field_text(body)
    expected: int | None = None
    duration: float | None = None
    issues: list[Issue] = []
    singing_index = index
    if route == "dance":
        job = None
        try:
            import dance_jobs
            job = dance_jobs.job_for_prompt(root, path)
        except Exception:  # malformed storyboard is reported by the segment lookup below
            job = None
        if isinstance(job, dict):
            shots = job.get("shots") if isinstance(job.get("shots"), list) else None
            expected = len(shots) if isinstance(shots, list) else None
            seconds = job.get("seconds")
            duration = float(seconds) if isinstance(seconds, (int, float)) else None
            singing_index = int(job.get("segment_index") or index)
        else:
            seg, issue = _dance_segment(root, index)
            if issue is not None:
                issues.append(issue)
            else:
                shots = seg.get("shots") if isinstance(seg, dict) else None
                expected = len(shots) if isinstance(shots, list) else None
                seconds = seg.get("seconds") if isinstance(seg, dict) else None
                duration = float(seconds) if isinstance(seconds, (int, float)) else None
    else:
        if plan is None:
            source = root / "task/drama/drama-plan.json"
            if source.is_file():
                try:
                    plan = json.loads(source.read_text(encoding="utf-8-sig"))
                except (OSError, ValueError) as exc:
                    issues.append(Issue("E_DRAMA_PLAN", str(exc), str(source)))
        job = _drama_job(plan, index)
        if job and plan.get("schema_version") == "drama-director-plan/v2":
            from h3_rules import drama
            audit = drama.Audit()
            if job.get("h3_mode") == "Ref2VA":
                drama.audit_ref_sections(body, audit, str(path))
            scene = next(sc for sc in plan["scenes"] if isinstance(sc, dict) and job in sc.get("jobs", []))
            lines = {v["line_id"]:v for v in plan.get("dialogue_lines", []) if isinstance(v, dict) and v.get("line_id")}
            profiles = {v["voice_id"]:v for v in plan.get("voice_profiles", []) if isinstance(v, dict) and v.get("voice_id")}
            import audio_decision
            decision = audio_decision.resolve(plan)
            native = decision["state"] != "READY" or decision.get("strategy") == "native_av" or any(
                row.get("production_route") == "h3_native"
                for row in (decision.get("line_routes") or {}).values()
            )
            if lines and profiles and native:
                drama.audit_voice_prompt(body, drama.expected_lines(scene, job, lines), profiles,
                                         audit, str(path), native=True)
            issues.extend(Issue(e["code"], e["msg"], str(path)) for e in audit.errors)
        if job:
            refs = job.get("shot_refs") or ([job["shot_id"]] if job.get("shot_id") else [])
            expected = len(refs) if refs else None
            seconds = job.get("duration_seconds")
            duration = float(seconds) if isinstance(seconds, (int, float)) else None

    # Map shot numbers to absolute file lines so diagnostics point at the source.
    line_by_shot: dict[int, int] = {}
    start_at = max(0, (parsed_prompt.body_start_line or 1) - 1)
    for offset, raw_line in enumerate(text.splitlines()[start_at:], start_at + 1):
        m = re.match(r"\s*\[Shot\s+(\d+)\]", raw_line)
        if m and int(m.group(1)) not in line_by_shot:
            line_by_shot[int(m.group(1))] = offset

    parsed = h3syntax.parse_shots(shot_text)
    nums = [s.number for s in parsed.shots]
    if not nums:
        return issues + [Issue("E_SHOT_SYNTAX", "正文没有 [Shot 1]", str(path),
                               repair_class="requires_author",
                               action="补全镜头正文后复查")]
    if nums != list(range(1, len(nums) + 1)):
        issues.append(Issue("E_SHOT_SEQUENCE", f"镜头编号不连续：{nums[:8]}", str(path),
                            actual=str(nums[:8]), expected="1..N 连续",
                            repair_class="deterministic_renumber"))
    if expected is not None and len(nums) != expected:
        issues.append(Issue(
            "E_SHOT_COUNT",
            f"{len(nums)} 个 [Shot] 与分镜 {expected} 个镜头不一致", str(path),
            actual=f"{len(nums)} shots", expected=f"{expected} shots",
            repair_class="requires_author"))
    for parsed_issue in parsed.errors:
        code = parsed_issue["code"]
        line = line_by_shot.get(parsed_issue.get("shot")) or parsed_issue.get("line")
        if code == "E_SHOT_FIRST_TIMESTAMP":
            issues.append(Issue(
                "E_SHOT_FIRST_TS", "[Shot 1] 不得带时间码", str(path),
                line=line, shot=1, actual=parsed_issue.get("matched"),
                expected="Shot 1 整行不含 MM:SS.mmm",
                action="FIX_SHOT_SYNTAX: 首镜直接描述画面与动作；后续镜头用 'At MM:SS.mmm' 写切点",
                repair_class="semantic_preserving"))
        elif code == "E_SHOT_LATER_UNTIMED":
            issues.append(Issue("E_SHOT_SYNTAX", parsed_issue["message"], str(path),
                                line=line, shot=parsed_issue.get("shot"),
                                expected="后续镜头行首含 At MM:SS.mmm",
                                repair_class="requires_author"))
        elif code == "E_SHOT_TIME_ORDER":
            issues.append(Issue("E_SHOT_ORDER", parsed_issue["message"], str(path),
                                line=line, shot=parsed_issue.get("shot"),
                                actual=parsed_issue.get("actual"), expected="切点严格递增",
                                repair_class="requires_author"))
    if duration is not None:
        # Preserve audio measurement precision through the shared conversion
        # boundary; the 10 ms allowance absorbs float->ms serialization noise only.
        limit_ms = _timeunits.seconds_to_ms(duration) + 10
        for shot in parsed.shots[1:]:
            if shot.timestamp_ms is not None and shot.timestamp_ms > limit_ms:
                issues.append(Issue(
                    "E_SHOT_BEYOND",
                    f"[Shot {shot.number}] 切点 {_timeunits.format_h3_ms(shot.timestamp_ms)} "
                    f"超出本段 {_timeunits.format_h3_ms(_timeunits.seconds_to_ms(duration))}", str(path),
                    line=line_by_shot.get(shot.number), shot=shot.number,
                    actual=_timeunits.format_h3_ms(shot.timestamp_ms),
                    expected=f"<= {_timeunits.format_h3_ms(_timeunits.seconds_to_ms(duration))}",
                    repair_class="requires_author"))
    if route == "dance" and expected is not None and (root / "task/storyboard.json").is_file():
        try:
            import dance_singing
            board = json.loads((root / "task/storyboard.json").read_text(encoding="utf-8-sig"))
            singing = dance_singing.project(root, board, {singing_index: body}, only=singing_index)
            for message in singing.get("errors", []):
                issues.append(Issue("E_SINGING_CUE", message, str(path), repair_class="requires_author"))
        except (ValueError, OSError) as exc:
            issues.append(Issue("E_SINGING_CUE", str(exc), str(path)))
    return issues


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

    explicit_jobs = []
    if route == "dance":
        try:
            import dance_jobs
            explicit_jobs = dance_jobs.jobs_for_root(root)
        except Exception:
            explicit_jobs = []
        if explicit_jobs and not any(not j.get("legacy_single_job") for j in explicit_jobs):
            explicit_jobs = []
    if explicit_jobs:
        expected_map = {job["prompt_file"]: job for job in explicit_jobs}
        for path in files:
            rel = path.relative_to(root).as_posix()
            if rel not in expected_map:
                issues.append(Issue("E_PROMPT_NAME",
                                    f"{rel} 不属于当前多 Job 分镜的 prompt_file 清单", rel))
                continue
            issues.extend(validate_file(path, pc))
            job = expected_map[rel]
            issues.extend(validate_prompt_shots(path, int(job.get("job_index") or 1), route, root, plan))
        missing = [rel for rel in expected_map if not (root / rel).is_file()]
        for rel in missing:
            issues.append(Issue("E_COUNT_MISMATCH", f"缺少多 Job 提示词：{rel}", rel))
        if len(files) != len(expected_map) and not missing:
            issues.append(Issue("E_COUNT_MISMATCH",
                                f"{len(files)} 份提示词，契约要求 {len(expected_map)} 份（segment_plan）"))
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
        issues.extend(validate_prompt_shots(path, int(m.group(1)), route, root, plan))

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
