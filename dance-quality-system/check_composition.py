#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic contract checker of the dance quality system (wired into dance-director G5).

Four commands:

  catalogs   prove every catalog id against the motion library: the anchor must be
             exactly one library heading, the quote must occur verbatim in that
             section, a 原编号 id must literally exist in the library and an
             索引别名 must not collide with any library numbering.
  find       look ids up (kind, library line, name) before writing a composition.
  contract   the contract gate: JSON Schemas, ids, references, permission status,
             time arithmetic and cross-file consistency. Three states only:
             CONTRACT_PASS / CONTRACT_BLOCKED / CONTRACT_NOT_RUN.
  check      contract first, plus the facts the art review needs. It never
             re-judges the choreography.

The checker verifies only what a machine can verify: ids, references, permission
level, time windows, state ids and shot coverage. It does not judge artistry,
density, richness, camera variety or musical feel, and it prints no metrics.
Artistic judgement belongs to the art review, which reads the whole work once and
owes no scores or findings records.

Usage:
  python check_composition.py catalogs [--library PATH] [--json]
  python check_composition.py find 关键词... [--catalog motion] [--limit N]
  python check_composition.py contract <composition.json> [--storyboard PATH]
                                  [--engine comfyui|tela]
                                  [--render-strategy single_pass|windowed_long_video]
                                  [--gate-status PATH] [--json]
  python check_composition.py check <composition.json> [--storyboard PATH]
                                  [--engine comfyui|tela]
                                  [--render-strategy single_pass|windowed_long_video]
                                  [--gate-status PATH] [--json]

Engine limits are read from the project when `--engine` is omitted: ComfyUI
15 s, Tela ordinary single_pass 124 frames, Tela long-shot windowed_long_video up to the 600 s policy ceiling in one Job.

Exit codes: 0 = CONTRACT_PASS, 1 = CONTRACT_BLOCKED, 2 = usage / unreadable input,
3 = CONTRACT_NOT_RUN (a required check could not run; never reported as PASS).
"""
from __future__ import annotations

import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path

try:
    import jsonschema
except ImportError:  # contracts must fail closed, but the error should be readable
    jsonschema = None

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))
import engine_limits  # noqa: E402
import dance_jobs  # noqa: E402
DEFAULT_LIBRARY = REPO_ROOT / "references" / "source-library" / "dance-motion-chain-h3-Rev1.14.md"
CATALOG_DIR = HERE / "catalogs"

CATALOGS = ("motion-catalog.md", "motion-catalog.k.md", "hero-catalog.md", "camera-catalog.md",
            "shot-catalog.md", "transition-catalog.md", "routine-catalog.md")
SCHEMA_FILES = {
    "composition": HERE / "schemas" / "dance-composition.schema.json",
    "storyboard": HERE / "schemas" / "storyboard.schema.json",
}
# 文件 → 逻辑目录名：K 章动作链独立成文件（体量大），逻辑上仍属动作链库
LOGICAL_CATALOG = {"motion-catalog.k.md": "motion-catalog.md"}
PROVENANCE_NAME = "provenance.json"
ORIGINAL = "原编号"
ALIAS = "索引别名"
LAYERS = ("MOTION", "CAMERA", "SHOT", "TRANSITION", "ROUTINE", "HERO")

# 旧版动作链展开的读取清单；原创改编字段不限定枚举，
# 不再要求每条动作填满：身体机制写在 motion.description 里。
TEN = {"state": "动作状态", "force_source": "受力来源", "entry_path": "进入路径",
       "beat_dynamics": "逐拍动力变化", "technical_peak": "技术峰值", "inertia": "惯性延续",
       "recovery_order": "回收顺序", "body_costume_physics": "身体/服装物理",
       "camera_geometry": "镜头几何", "music_trigger": "音乐触发"}
PERMISSIONS = ("L0", "L1", "L2")
ROLES = ("main", "link", "floor", "hero")
ROUTINE_ROLES = ("method", "structure_model", "discipline")
# Duration contracts are engine-specific and live in tools/engine_limits.py.
# 仅为俯拍视角事实记录，不限制摄影设计。
TOP_DOWN = ("I.7", "I.8", "I.9", "I.10")

ARCHIVE_ID = re.compile(r"^D\d{3}-A\d+[a-z]?$")
HEADING = re.compile(r"^(#{1,6}) (.+?)\s*$")
VIEWPOINT = re.compile(r"^I\.(\d+)$")
ID_SEGMENT = re.compile(r"SEG\d{2,}")
ID_SEGMENT = re.compile(r"SEG\d{2,}")
ID_MOTION = re.compile(r"M\d{2,}")
ID_SECTION = re.compile(r"SEC\d{2,}")


# ---------------------------------------------------------------- small helpers

def as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def as_list(value) -> list:
    return value if isinstance(value, list) else []


def filled(value, minimum: int = 1) -> bool:
    """A non-blank string with at least `minimum` characters."""
    return isinstance(value, str) and len(value.strip()) >= minimum


def number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def pair(value) -> tuple[float, float] | None:
    """[start, end] with start < end."""
    if not (isinstance(value, list) and len(value) == 2):
        return None
    start, end = number(value[0]), number(value[1])
    if start is None or end is None or start >= end:
        return None
    return start, end


def error(code: str, where: str, message: str) -> dict:
    return {"level": "ERROR", "code": code, "where": where, "message": message}


def note(code: str, where: str, message: str) -> dict:
    """A fact for the caller and the reviewer. It never blocks and is never a verdict.

    There is deliberately no WARN level: a signal that neither blocks nor is acted on
    trains everyone to ignore signals. State the fact, and let the review decide.
    """
    return {"level": "INFO", "code": code, "where": where, "message": message}


def schema_issues(kind: str, data) -> list[dict]:
    """Validate one document against its formal schema. This is the contract gate."""
    if jsonschema is None:
        return [error("SCHEMA-UNAVAILABLE", kind, "jsonschema 未安装：G5 contract 不能跳过；请先安装 jsonschema")]
    schema_path = SCHEMA_FILES[kind]
    if kind == "storyboard" and isinstance(data, dict) and data.get("schema") == "storyboard/v1":
        schema_path = HERE / "schemas" / "storyboard.v1.schema.json"
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as ex:
        return [error("SCHEMA-UNREADABLE", kind, f"无法读取 {schema_path}: {ex}")]
    validator = jsonschema.Draft202012Validator(schema)
    found = sorted(validator.iter_errors(data), key=lambda item: (list(item.absolute_path), item.message))
    issues = []
    for item in found:
        path = "/".join(str(part) for part in item.absolute_path) or kind
        issues.append(error("SCHEMA", path, item.message))
    return issues


def state_text(motion: dict, side: str) -> str | None:
    value = as_dict(motion.get("expansion")).get("state")
    value = as_dict(value).get(side)
    return value.strip() if isinstance(value, str) and value.strip() else None


def state_ref(motion: dict, side: str) -> str | None:
    """Structured state id: two motions referring to the same id are the same pose,
    even when the prose is written from a different side."""
    value = as_dict(motion.get("expansion")).get("state")
    value = as_dict(value).get(f"{side}_id")
    return value.strip() if isinstance(value, str) and value.strip() else None


# ---------------------------------------------------------------- library + catalogs

def load_library(path: Path) -> list[str]:
    text = path.read_bytes().decode("utf-8")
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def headings(lines: list[str]) -> list[tuple[int, int, str]]:
    return [(len(m.group(1)), i, m.group(2)) for i, line in enumerate(lines) if (m := HEADING.match(line))]


_INDEX: dict[int, tuple[list[tuple[int, int, str]], dict[str, tuple[int, str]]]] = {}


def _index(lines: list[str]) -> tuple[list[tuple[int, int, str]], dict[str, tuple[int, str]]]:
    """Headings and their bodies, built once per library text.

    Rebuilding this per catalog row used to cost a full regex sweep of the whole
    library per id (all catalog ids × ~5.8k lines). Build it once and look it up instead.
    """
    key = id(lines)
    hit = _INDEX.get(key)
    if hit is not None:
        return hit
    heads = list(headings(lines))
    bodies: dict[str, tuple[int, str]] = {}
    for n, (_lvl, start, text) in enumerate(heads):
        end = heads[n + 1][1] if n + 1 < len(heads) else len(lines)
        body = "\n".join(lines[start + 1:end])
        bodies[text] = (start, body) if text not in bodies else (start, None)  # duplicate heading: unusable
    hit = (heads, bodies)
    _INDEX[key] = hit
    return hit


def section(lines: list[str], anchor: str) -> tuple[int, str] | None:
    """(0-based heading line, body) of the single section with this exact heading."""
    _heads, bodies = _index(lines)
    found = bodies.get(anchor)
    if found is None or found[1] is None:
        return None
    return found


def has_token(text: str, token: str) -> bool:
    """`C8` matches `### C8 …` but not `C80`, `KC8` or the archive id `D016-A1`."""
    return re.search(rf"(?<![A-Za-z0-9_.\-]){re.escape(token)}(?![A-Za-z0-9_])", text) is not None


def unescape(cell: str) -> str:
    return cell.strip().replace("｜", "|")


def parse_catalog(path: Path) -> list[tuple[int, list[str]]]:
    """Data rows of a catalog table: (line number, cells). Inner pipes are escaped by the generator."""
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").split("\n"), start=1):
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in (line[1:-1] if line.endswith("|") else line[1:]).split("|")]
        if not cells or cells[0] == "编号" or all(set(c) <= set("-: ") for c in cells):
            continue
        rows.append((n, cells))
    return rows


def expected_ids(lines: list[str]) -> dict[str, set[str]]:
    """Every id the library numbers itself; each must have a catalog row."""
    expected: dict[str, set[str]] = {LOGICAL_CATALOG.get(name, name): set() for name in CATALOGS}
    for lvl, _i, text in headings(lines):
        if lvl != 3:
            continue
        head = text.split(" ")[0]
        rid = catalog = None
        if re.fullmatch(r"[ABCDN]\d+", head) or re.fullmatch(r"K\d+", head):
            rid, catalog = head, "motion-catalog.md"
        elif text.startswith("E6 附:"):
            rid, catalog = "E6 附", "camera-catalog.md"
        elif re.fullmatch(r"E\d+", head) or re.fullmatch(r"I\.\d+", head):
            rid, catalog = head, "camera-catalog.md"
        elif re.fullmatch(r"G\d\.", head):
            rid, catalog = head[:-1], "hero-catalog.md"
        elif re.fullmatch(r"J\d+", head) or re.fullmatch(r"L\d", head):
            rid, catalog = head, "routine-catalog.md"
        elif re.fullmatch(r"\d\d_\S", text):
            rid, catalog = f"H-{text[:2]}", "routine-catalog.md"
        if rid:
            expected[catalog].add(rid)
    whole = "\n".join(lines)
    expected["hero-catalog.md"].update(re.findall(r"^- (HERO-\d\d) ", whole, flags=re.M))
    for anchor in [text for _lvl, _i, text in headings(lines) if text.startswith("M. 整片档案库")]:
        _line, body = section(lines, anchor)
        expected["routine-catalog.md"].update(re.findall(r"^\|\s*(D\d{3})\s*\|", body, flags=re.M))
    return expected


def load_provenance(catalog_dir: Path, problems: list[dict]) -> dict[str, dict[str, dict]]:
    """The machine-only provenance file: every id's anchor and verbatim quote.

    The published .md catalogs stay slim (id / kind / name / note) because an agent
    reads them; the proof that an id is real lives here and is checked against the
    library below, so nothing is lost in rigor.
    """
    path = catalog_dir / PROVENANCE_NAME
    if not path.exists():
        problems.append(error("CAT-PROV-MISSING", PROVENANCE_NAME,
                              "缺少出处文件（运行 build_catalogs.py 生成）"))
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as ex:
        problems.append(error("CAT-PROV-BROKEN", PROVENANCE_NAME, f"出处文件无法解析：{ex}"))
        return {}
    if not isinstance(data, dict):
        problems.append(error("CAT-PROV-BROKEN", PROVENANCE_NAME, "出处文件格式不是对象"))
        return {}
    return data


def build_registry(lines: list[str], catalog_dir: Path) -> tuple[dict[str, dict], list[dict], dict[str, int]]:
    """All catalog ids with their provenance, plus every provenance problem found."""
    entries: dict[str, dict] = {}
    problems: list[dict] = []
    counts = {ORIGINAL: 0, ALIAS: 0}
    whole = "\n".join(lines)
    tokens = {t.rstrip(".-") for t in re.findall(r"[A-Za-z0-9_.\-]+", whole)}  # 与 has_token 的边界规则等价
    provenance = load_provenance(catalog_dir, problems)
    for name in CATALOGS:
        path = catalog_dir / name
        if not path.exists():
            problems.append(error("CAT-MISSING", name, "缺少目录（运行 build_catalogs.py 生成）"))
            continue
        text = path.read_text(encoding="utf-8")
        rows = parse_catalog(path)
        file_prov = provenance.get(name) or {}
        for lineno, cells in rows:
            where = f"{name}:{lineno}"
            if len(cells) != 4:
                problems.append(error("CAT-SHAPE", where, f"应为 4 列，实际 {len(cells)} 列"))
                continue
            rid, kind, title, note = cells
            if kind not in (ORIGINAL, ALIAS):
                problems.append(error("CAT-KIND", where, f"类型必须是 {ORIGINAL} 或 {ALIAS}，实际 {kind!r}"))
                continue
            if rid in entries:
                problems.append(error("CAT-ID-DUP", where, f"编号 {rid!r} 与 {entries[rid]['where']} 重复"))
                continue
            record = file_prov.get(rid)
            if not isinstance(record, dict):
                problems.append(error("CAT-PROV-MISSING", where,
                                      f"编号 {rid!r} 没有出处记录（provenance.json）——不得发明编号"))
                continue
            if (record.get("kind"), record.get("name"), record.get("note")) != (kind, title, note):
                problems.append(error("CAT-ROW-MISMATCH", where,
                                      f"编号 {rid!r} 的行与 provenance.json 记录不一致"))
                continue
            anchor, quote = unescape(str(record.get("anchor", ""))), unescape(str(record.get("quote", "")))
            found = section(lines, anchor)
            if found is None:
                problems.append(error("CAT-ANCHOR", where, f"编号 {rid!r} 的锚点「{anchor[:40]}」不是库中唯一的标题"))
            elif not quote or quote not in found[1]:
                problems.append(error("CAT-QUOTE", where, f"编号 {rid!r} 的引句不是该节正文里的逐字原文"))
            if kind == ORIGINAL and not (has_token(anchor, rid) or (found and has_token(found[1], rid))):
                problems.append(error("CAT-ORIGINAL-TOKEN", where,
                                      f"{rid!r} 标为原编号，但库内找不到这个编号——不得伪造原始编号，只能给索引别名"))
            if kind == ALIAS and rid in tokens:
                problems.append(error("CAT-ALIAS-COLLISION", where, f"索引别名 {rid!r} 与库内已有编号重合"))
            counts[kind] += 1
            entries[rid] = {"id": rid, "kind": kind, "catalog": LOGICAL_CATALOG.get(name, name), "where": where,
                            "name": title, "anchor": anchor, "quote": quote,
                            "line": found[0] + 1 if found else None,
                            **dance_jobs.chain_timing(title, found[1] if found else "")}
        footer = re.search(r"^共 (\d+) 条（原编号 (\d+)，索引别名 (\d+)）。", text, flags=re.M)
        tally = (len(rows), sum(1 for _n, c in rows if len(c) == 4 and c[1] == ORIGINAL),
                 sum(1 for _n, c in rows if len(c) == 4 and c[1] == ALIAS))
        if rows and (footer is None or tuple(int(x) for x in footer.groups()) != tally):
            problems.append(note("CAT-FOOTER", name, "目录末行的条数统计与实际行数不符"))
    for name, ids in expected_ids(lines).items():
        for rid in sorted(ids):
            if rid not in entries or entries[rid]["catalog"] != name:
                problems.append(error("CAT-COVERAGE", name, f"库内编号 {rid!r} 没有登记到目录（目录不得缺行）"))
    return entries, problems, counts


class Registry:
    def __init__(self, entries: dict[str, dict]):
        self.entries = entries

    def get(self, rid, catalog: str | None = None) -> dict | None:
        entry = self.entries.get(rid) if isinstance(rid, str) else None
        if entry is None or (catalog is not None and entry["catalog"] != catalog):
            return None
        return entry


# ---------------------------------------------------------------- composition

class Checked:
    """Ids and timing gathered from the files, for cross-file checks and evidence lookups."""

    def __init__(self) -> None:
        self.scope = "excerpt"
        self.status = "draft"
        self.level = "L0"
        self.segments: dict[str, dict] = {}
        self.motions: dict[str, dict] = {}
        self.sections: set[str] = set()
        self.routines: set[str] = set()
        self.gaps: set[str] = set()
        self.heroes: list[str] = []
        self.rotations: list[str] = []
        self.rotation_turns: float = 0.0   # 事实计数，供 facts 输出；不参与任何判定
        self.segment_offset: dict[str, float] = {}
        self.storyboarded: set[str] = set()
        self.shots: dict[str, list[dict]] = {}
        self.beat_verified: bool | None = None
        self.style = ""
        self.bpm: float | None = None
        self.phrase = 0.0
        self.offset = 0.0



def check_tempo_contract(seg: dict, sid: str, seconds: float, work: dict,
                         status: str, issues: list[dict]) -> None:
    """Optional declared timing facts, not choreography quality or density.

    Check arithmetic only when a beat grid is supplied. Sparse events,
    simultaneous events, fractional beats, original wording and deliberate
    stillness are all legitimate. No required tempo plan, keyword list, fixed
    motion onset, minimum event count or maximum interval.
    """
    contract = as_dict(seg.get("tempo_contract"))
    if contract:
        bpm = number(contract.get("bpm"))
        beat_seconds = number(contract.get("beat_seconds"))
        first_beat = number(contract.get("first_beat_s"))
        if bpm is None or bpm <= 0 or beat_seconds is None or beat_seconds <= 0 or first_beat is None or first_beat < 0:
            issues.append(error("E_TEMPO_TIME", sid, "声明拍网格时 bpm / beat_seconds 必须为正数，first_beat_s 为非负数"))
            return
        for index, raw in enumerate(as_list(contract.get("events"))):
            event = as_dict(raw)
            where = f"{sid}/tempo_contract.events[{index}]"
            beat = number(event.get("beat"))
            at = number(event.get("time_s"))
            if beat is None or beat < 0 or at is None:
                issues.append(error("E_TEMPO_TIME", where, "beat / time_s 必须是有限数值，beat 非负"))
                continue
            expected = first_beat + beat * beat_seconds
            if abs(at - expected) > 0.02 or at < 0 or at > seconds + 0.02:
                issues.append(error("E_TEMPO_TIME", where,
                                    f"time_s={at:g} 与声明拍点 {expected:.3f}s 或段长 {seconds:g}s 不一致"))
        for index, raw in enumerate(as_list(contract.get("holds"))):
            hold = as_dict(raw)
            start, end = number(hold.get("from_beat")), number(hold.get("to_beat"))
            if start is None or end is None or start < 0 or end <= start or first_beat + end * beat_seconds > seconds + 0.02:
                issues.append(error("E_TEMPO_HOLD", f"{sid}/tempo_contract.holds[{index}]",
                                    "声明的保持区间必须有合法顺序且位于段内"))
    pose = as_dict(seg.get("pose_reference"))
    if "first_move_at_s" in pose:
        at = number(pose["first_move_at_s"])
        if at is None or at < 0 or at > seconds + 0.02:
            issues.append(error("E_POSE_ENTRY", f"{sid}/pose_reference.first_move_at_s",
                                "声明的首次动作时间必须在段内；不限制入场延迟"))


def check_composition(comp, reg: Registry, lines: list[str], issues: list[dict],
                      limits: engine_limits.EngineLimits | None = None,
                      default_strategy: str | None = None) -> Checked:
    ctx = Checked()
    limits = limits or engine_limits.limits_for("comfyui")

    if not isinstance(comp, dict):
        issues.append(error("COMP-SCHEMA", "$", "编排方案必须是 JSON 对象"))
        return ctx
    if comp.get("schema") != "dance-composition/v1":
        issues.append(error("COMP-SCHEMA", "$", "schema 必须是 dance-composition/v1"))
    if comp.get("status") not in ("draft", "review", "final"):
        issues.append(error("COMP-STATUS", "status", "status 必须是 draft / review / final"))
    else:
        ctx.status = comp["status"]

    work = as_dict(comp.get("work"))
    if work.get("scope") not in ("full", "excerpt"):
        issues.append(error("WORK-SCOPE", "work.scope", "scope 必须是 full（完整舞蹈）或 excerpt（片段）"))
    else:
        ctx.scope = work["scope"]
    # No-audio rule: unavailable music must NOT carry a fabricated BPM.
    music_status = str((work.get("music") or {}).get("status") or "available")
    raw_bpm = number(work.get("bpm"))
    if music_status == "unavailable":
        ctx.bpm = None
        if raw_bpm:
            issues.append(error("WORK-BPM-FAKE", "work.bpm",
                                "music.status=unavailable 时禁止填写 BPM；不得编造节拍数据"))
    elif raw_bpm is None or raw_bpm <= 0:
        issues.append(error("WORK-BPM", "work.bpm",
                            f"music.status={music_status} 时必须有正数 bpm（无音频应标 unavailable）"))
        ctx.bpm = None
    else:
        ctx.bpm = raw_bpm
    for key, label in (("persistent_layer", "持续层"), ("micro_expression", "微表情层")):
        if work.get(key) is not None and not filled(work.get(key)):
            issues.append(note("LAYER-EMPTY", f"work.{key}", f"{label}写了空值；三层结构（持续层 + 动链层 + 微表情层）是创作方法，是否使用由导演决定"))
    ctx.style = work.get("style") if isinstance(work.get("style"), str) else ""
    music = as_dict(work.get("music"))
    ctx.phrase = number(music.get("beats_per_phrase")) or 0.0
    ctx.offset = number(music.get("first_beat_offset")) or 0.0
    ctx.beat_verified = music.get("beat_verified") if isinstance(music.get("beat_verified"), bool) else None

    perm = as_dict(comp.get("permission"))
    if perm.get("level") in PERMISSIONS:
        ctx.level = perm["level"]
    else:
        issues.append(error("PERM-LEVEL", "permission.level", "permission.level 若填写，必须是 L0 / L1 / L2（来源方式的历史标记，不限制创作）"))
    # L0/L1/L2 are provenance metadata only (how much of a motion is library /
    # adapted / original). They never gate whether a motion, an adaptation or an
    # original link may be written: the user's brief is the authorisation.
    floor = as_dict(comp.get("floor_layer"))
    if floor and not filled(floor.get("reason")):
        issues.append(note("FLOOR-REASON", "floor_layer", "声明了底层持续层但没写 reason；这是可选设计层，写一句它垫的是什么即可"))

    routines = as_list(comp.get("routines"))
    for raw in routines:
        routine = as_dict(raw)
        rid = routine.get("routine_id")
        where = f"routines[{rid!r}]"
        if reg.get(rid, "routine-catalog.md") is None:
            issues.append(error("ROUTINE-UNKNOWN", where, f"组合方案编号 {rid!r} 不在 routine-catalog；库里没有的方案写入 gaps[]，不得发明"))
        if routine.get("role") is not None and routine.get("role") not in ROUTINE_ROLES:
            issues.append(error("ROUTINE-ROLE", where, "role 若填写，必须是 method / structure_model / discipline"))
        if routine.get("how_applied") is not None and not filled(routine.get("how_applied")):
            issues.append(error("ROUTINE-APPLIED", where, "how_applied 写了空值：这个组合方案怎样用在这支舞上"))
        if isinstance(rid, str):
            ctx.routines.add(rid)

    for raw in as_list(comp.get("gaps")):
        gap = as_dict(raw)
        if gap.get("layer") not in LAYERS or not filled(gap.get("need")) or not filled(gap.get("workaround")):
            issues.append(error("GAP-FORM", "gaps[]", "缺口登记必须写 layer（MOTION/CAMERA/SHOT/TRANSITION/ROUTINE/HERO）、need、workaround"))
        else:
            ctx.gaps.add(gap["layer"])

    seen_chains: dict[str, str] = {}
    ordered: list[dict] = []
    total_seconds = 0.0
    state_id_missing: list[str] = []
    gaps_by_seg: dict[str, list[str]] = {}
    for raw in as_list(comp.get("segments")):
        seg = as_dict(raw)
        sid = seg.get("id")
        if not (isinstance(sid, str) and ID_SEGMENT.fullmatch(sid)):
            issues.append(error("SEG-ID", "segments[]", f"段编号必须是 SEGnn，实际 {sid!r}"))
            continue
        if sid in ctx.segments:
            issues.append(error("SEG-ID-DUP", sid, "段编号重复"))
            continue
        seconds = number(seg.get("seconds"))
        strategy = seg.get("render_strategy") or default_strategy
        # Tela composition segments are bounded by the project outer guard, not
        # by the ordinary production window. Window strategy is chosen later by
        # the compiler and must not become an art-composition defect here.
        limit = (limits.max_segment_seconds if limits.engine == "tela"
                 else limits.limit_for(strategy))
        if seconds is None or seconds <= 0:
            issues.append(error("SEG-SECONDS", sid,
                                f"seconds 必须 >0（engine={limits.engine}, "
                                f"render_strategy={strategy or 'single_pass'}），实际 {seg.get('seconds')!r}"))
            seconds = 0.0
        elif seconds > limit:
            issues.append(error("SEG-SECONDS", sid,
                                f"seconds 必须在 (0, {limit:g}] 内（engine={limits.engine}, "
                                f"render_strategy={strategy or 'single_pass'}），实际 {seg.get('seconds')!r}"))
        entry_mode = seg.get("entry", "continue")
        if entry_mode not in ("continue", "reset"):
            issues.append(error("SEG-ENTRY", sid, "entry 必须是 continue（承接上一段状态）或 reset（新场景新姿势）"))
            entry_mode = "continue"
        if entry_mode == "reset" and not filled(seg.get("reset_reason")):
            issues.append(error("SEG-RESET-REASON", sid, "entry=reset 必须写 reset_reason"))
        kind = seg.get("kind", "dance")
        if kind not in ("dance", "insert", "establishing"):
            issues.append(error("SEG-KIND", sid, f"kind 必须是 dance / insert / establishing，实际 {kind!r}"))
            kind = "dance"
        if kind != "dance":
            for key, label in (("visual_subject", "视觉主体"), ("visual_event", "视觉事件"), ("shot_purpose", "镜头目的")):
                if not filled(seg.get(key)):
                    issues.append(error("SEG-KIND-FIELD", sid,
                                        f"kind={kind} 必须写 {key}（{label}）——非舞蹈段不是放宽，是换一套评价"))
        if seg.get("tempo_contract") or seg.get("pose_reference"):
            check_tempo_contract(seg, sid, seconds, work, str(comp.get("status") or ""), issues)
        record = {"id": sid, "seconds": seconds, "entry": entry_mode, "kind": kind,
                  "motions": [], "holds": []}
        ctx.segments[sid] = record
        ctx.segment_offset[sid] = total_seconds
        total_seconds += seconds

        def check_motion(raw_motion, sid=sid, seconds=seconds) -> dict | None:
            motion = as_dict(raw_motion)
            mid = motion.get("id")
            if not (isinstance(mid, str) and ID_MOTION.fullmatch(mid)):
                issues.append(error("MOTION-ID", sid, f"动作编号必须是 Mnn，实际 {mid!r}"))
                return None
            where = f"{sid}/{mid}"
            if mid in ctx.motions:
                issues.append(error("MOTION-ID-DUP", where, "动作编号全片唯一，不得重复"))
            span = pair(motion.get("range"))
            if span is None:
                issues.append(error("MOTION-RANGE", where, "range 必须是 [起, 止] 秒，且起 < 止"))
                span = (0.0, 0.0)
            elif span[0] < 0 or span[1] > seconds + 1e-6:
                issues.append(error("MOTION-RANGE", where, f"range [{span[0]:g}, {span[1]:g}] 超出段落 [0, {seconds:g}]"))
            role = motion.get("role", "main")
            if role not in ROLES:
                issues.append(error("MOTION-ROLE", where, f"role 必须是 main / link / floor / hero，实际 {role!r}"))
                role = "main"

            # ---- origin: a motion is either a library chain (must be real) or an
            # original / adapted motion described in prose. A library id is never
            # required: the director's brief authorises original movement.
            custom = motion.get("custom")
            chain = motion.get("chain")
            entry = None
            if custom is not None:
                custom = as_dict(custom)
                if not filled(custom.get("name")):
                    issues.append(error("CUSTOM-FORM", where, "原创动作写 custom.name（叫什么）；reason 可选，只作追溯说明"))
                if chain:
                    issues.append(error("CUSTOM-CHAIN", where, "自创动作不得再填 chain 编号"))
            elif chain:
                if ARCHIVE_ID.match(chain):
                    issues.append(error("CHAIN-ARCHIVE-ID", where, f"{chain} 是整片档案内的动作号，包内不可检索（0 章规则 10）；请改用 motion-catalog 的动链编号"))
                else:
                    entry = reg.get(chain)
                    if entry is None:
                        issues.append(error("CHAIN-UNKNOWN", where, f"动链编号 {chain!r} 不在 motion-catalog——不得发明编号"))
                    elif entry["catalog"] != "motion-catalog.md" or entry["kind"] != ORIGINAL:
                        issues.append(error("CHAIN-NOT-ORIGINAL", where,
                                            f"{chain} 是{entry['catalog']}里的{entry['kind']}，不是可展开的动链；动链必须用库的原编号，如 C8"))
                        entry = None
            # reprise_of is optional provenance: when written it must point at a
            # real earlier motion. Repetition itself is a legitimate choreographic
            # choice and is never counted, capped or flagged.
            reprise_of = motion.get("reprise_of")
            if isinstance(reprise_of, str) and reprise_of:
                if reprise_of not in ctx.motions:
                    issues.append(error("REPRISE-REF", where, f"reprise_of {reprise_of!r} 指不到任何已登记动作"))
            if entry is not None:
                seen_chains[chain] = where

            # ---- proof of reading the full entry
            source = as_dict(motion.get("source"))
            if entry is not None:
                if source.get("read_status") != "full_entry":
                    issues.append(error("SOURCE-READ", where, f"read_status 必须是 full_entry（已读原文条目），实际 {source.get('read_status')!r}"))
                if source.get("heading_line") != entry["line"]:
                    issues.append(error("SOURCE-LINE", where, f"heading_line 应为 {entry['line']}（该动链标题在库中的行号），实际 {source.get('heading_line')!r}"))
                quote = source.get("entry_quote").strip() if isinstance(source.get("entry_quote"), str) else ""
                found = section(lines, entry["anchor"])
                if not quote or found is None or quote not in found[1]:
                    issues.append(error("SOURCE-QUOTE", where, f"entry_quote 必须是 {chain} 条目里的真实非空引句"))
                if not entry.get("loop") and span[1] > span[0]:
                    grid = as_dict(seg.get("tempo_contract"))
                    bpm = number(grid.get("bpm")) or ctx.bpm
                    times = dance_jobs.timing_view(entry, bpm)
                    length = span[1] - span[0]
                    source_s = times.get("source_seconds")
                    grid_s = times.get("beat_projection_s")
                    if source_s and length > source_s and (not grid_s or length > grid_s[-1]):
                        issues.append(note(
                            "CHAIN-DURATION", where,
                            f"{chain} 设计 {length:.2f}s，来源片段 {source_s:g}s，"
                            f"按标题拍数折算 {grid_s or '未知'} 秒。仅供比较。"
                            "复看重音、蓄力与回收，决定是慢放、母题变奏、原创发展还是有意留白。"))

            # ---- body mechanism: written as prose, not as ten filled boxes
            # v2: `description` is the place for the mechanism (force, path, peak,
            # inertia, recovery, costume physics). Legacy files may still carry the
            # ten-element `expansion`; it is accepted when it is substantive enough
            # to describe a body, but the ten boxes are no longer a quota.
            expansion = as_dict(motion.get("expansion"))
            described = filled(motion.get("description"))
            if not described:
                in_text = state_text({"expansion": expansion}, "in")
                out_text = state_text({"expansion": expansion}, "out")
                others = [key for key in TEN if key != "state" and filled(expansion.get(key))]
                if not (in_text and out_text) and not others:
                    issues.append(error("MOTION-DESCRIPTION", where,
                                        "动作没有身体描述：写 motion.description（发力 / 路径 / 峰值 / 惯性 / 回收），"
                                        "或保留已有的非空 legacy 状态/动作描述；描述是否充分交导演评审"))

            # ---- rotation is counted in whole turns, never inferred from a title
            rot = motion.get("rotation")
            if rot is not None:
                rot = as_dict(rot)
                turns = rot.get("full_turns")
                if isinstance(turns, bool) or not isinstance(turns, int) or turns < 0:
                    issues.append(error("ROTATION-FORM", where, "rotation.full_turns 必须是非负整数（完整旋转圈数）"))
                else:
                    ctx.rotation_turns += turns
                partial = rot.get("partial_turns")
                if partial is not None and (isinstance(partial, bool) or not isinstance(partial, int) or partial < 0):
                    issues.append(error("ROTATION-FORM", where, "rotation.partial_turns 必须是非负整数"))

            # ---- adaptations are optional provenance (what was changed from the
            # library entry and why). Any field may be adapted, at any level.
            for raw_adaptation in as_list(motion.get("adaptations")):
                adaptation = as_dict(raw_adaptation)
                field = adaptation.get("field")
                if not filled(field) or any(not filled(adaptation.get(k)) for k in ("from", "to", "reason")):
                    issues.append(error("ADAPTATION-FORM", f"{where}/adaptations[]",
                                        "每项改编须写非空 field、from、to、reason；不限定改编要素"))

            if entry is not None and motion.get("rotation") is not None:
                ctx.rotations.append(where)

            # ---- Hero: music peak + visual purpose + lock
            hero_raw = motion.get("hero")
            if role == "hero" and hero_raw is None:
                issues.append(error("HERO-MISSING", where, "role=hero 的动作必须带 hero 块（hero_id / visual_purpose；其余按需）"))
            if hero_raw is not None:
                hero = as_dict(hero_raw)
                hwhere = f"{where}/hero"
                if role != "hero":
                    issues.append(error("HERO-ROLE", hwhere, "带 hero 块的动作 role 必须是 hero"))
                # Hero IDs may be project-local; only explicit library references
                # must resolve. Classification and feasibility are director judgments.
                lib = hero.get("library_ref")
                if lib and reg.get(lib) is None:
                    issues.append(error("HERO-ID", hwhere, f"显式 library_ref {lib!r} 不存在"))
                peak = as_dict(hero.get("music_peak"))
                if hero.get("music_peak") is not None:
                    peak_time = number(peak.get("time"))
                    if peak_time is None or not span[0] <= peak_time <= span[1]:
                        issues.append(error("HERO-PEAK", hwhere, "已声明的峰值时间必须落在动作 range 内"))
                if not filled(hero.get("visual_purpose")):
                    issues.append(error("HERO-PURPOSE", hwhere, "Hero 必须写视觉目的"))
                if hero.get("lock") is not None:
                    lock = pair(hero.get("lock"))
                    if lock is None or lock[0] < span[0] or lock[1] > span[1]:
                        issues.append(error("HERO-LOCK", hwhere, "已声明的 lock 必须落在动作 range 内"))
                ctx.heroes.append(mid)

            return {"id": mid, "seg": sid, "start": span[0], "end": span[1], "role": role, "chain": chain,
                    "expansion": expansion}

        for raw_motion in as_list(seg.get("motions")):
            motion = check_motion(raw_motion)
            if motion:
                record["motions"].append(motion)
                ctx.motions[motion["id"]] = motion
        record["motions"].sort(key=lambda m: m["start"])
        for previous, following in zip(record["motions"], record["motions"][1:]):
            if following["start"] < previous["end"] - 1e-6:
                issues.append(error("MOTION-OVERLAP", f"{sid}/{following['id']}", f"与 {previous['id']}（止于 {previous['end']:g}s）时间上重叠"))
        if not record["motions"] and record["kind"] == "dance":
            issues.append(error("SEG-EMPTY", sid, "舞蹈段里没有任何动作；空镜/插入段请标 kind=insert / establishing"))

        # ---- stillness is designed, never accidental (0 章规则 4)
        for raw_hold in as_list(seg.get("holds")):
            hold = as_dict(raw_hold)
            hid = hold.get("id") if isinstance(hold.get("id"), str) else "H??"
            span = pair(hold.get("range"))
            if span is None or span[0] < 0 or span[1] > seconds + 1e-6:
                issues.append(error("HOLD-RANGE", f"{sid}/{hid}", f"range 必须是 [起, 止] 且落在段落 [0, {seconds:g}] 内"))
                continue
            pose = hold.get("pose").strip() if isinstance(hold.get("pose"), str) else ""
            if not pose:
                issues.append(error("HOLD-POSE", f"{sid}/{hid}", "静止必须明写：hold 要写 pose（定在哪个姿势上）"))
            for item in [*record["motions"], *record["holds"]]:
                if span[0] < item["end"] - 1e-6 and item["start"] < span[1] - 1e-6:
                    issues.append(error("HOLD-OVERLAP", f"{sid}/{hid}", f"静止 [{span[0]:g}, {span[1]:g}] 与 {item['id']} 重叠；动作内部的定格写在该动作的十要素里"))
                    break
            record["holds"].append({"id": hid, "start": span[0], "end": span[1], "pose": pose})
        timeline = sorted([*record["motions"], *record["holds"]], key=lambda item: item["start"])
        for before, after in zip(timeline, timeline[1:]):
            before_id = state_ref(before, "out")
            after_id = state_ref(after, "in")
            # v2: continuity is checked on structured ids, never by comparing prose.
            # Prose is written from different viewpoints and cannot be compared字面;
            # a text difference is a fact for the prompt compiler, not a contract error.
            if before_id and after_id:
                if before_id != after_id:
                    issues.append(error("STATE-BREAK", f"{sid}/{after['id']}",
                                        f"{before['id']} 的出态 id「{before_id}」≠ {after['id']} 的入态 id「{after_id}」"))
            elif "expansion" in before and "expansion" in after:
                state_id_missing.append(f"{sid}/{after['id']}")
            if after["start"] - before["end"] > 0.05:
                gaps_by_seg.setdefault(sid, []).append(f"{before['end']:.2f}–{after['start']:.2f}s")
        ordered.extend(record["motions"])

    declared = number(work.get("duration_seconds"))
    if declared is None or abs(declared - total_seconds) > 0.01:
        issues.append(error("WORK-DURATION", "work.duration_seconds", f"应为各段 seconds 之和 {total_seconds:g}，实际 {work.get('duration_seconds')!r}"))

    # ---- hand-off across segment borders (0 章规则 2): ids only
    #      Within one segment the pair was already compared above; repeating the
    #      same note here would double the noise without adding a fact.
    for before, after in zip(ordered, ordered[1:]):
        if after["seg"] == before["seg"]:
            continue
        if after["seg"] != before["seg"] and ctx.segments[after["seg"]]["entry"] == "reset":
            continue
        if ctx.segments[before["seg"]].get("kind", "dance") != "dance" or ctx.segments[after["seg"]].get("kind", "dance") != "dance":
            continue
        out_id, into_id = state_ref(before, "out"), state_ref(after, "in")
        out, into = state_text(before, "out"), state_text(after, "in")
        if out_id and into_id:
            if out_id != into_id:
                issues.append(error("STATE-BREAK", f"{after['seg']}/{after['id']}",
                                    f"{before['id']} 的出态 id「{out_id}」≠ {after['id']} 的入态 id「{into_id}」"
                                    f"（上一链的出态 = 下一链的入态）"))
        elif out and into:
            state_id_missing.append(f"{after['seg']}/{after['id']}")

    sections = as_list(comp.get("sections"))
    if ctx.scope == "full" and not sections:
        issues.append(note("SECTION-ABSENT", "sections", "完整舞蹈没有分节；分节是编排方法，不是合同义务，是否使用由导演决定"))
    covered = []
    for raw in sections:
        part = as_dict(raw)
        cid = part.get("id")
        if not (isinstance(cid, str) and ID_SECTION.fullmatch(cid)):
            issues.append(error("SECTION-ID", "sections[]", f"节编号必须是 SECnn，实际 {cid!r}"))
            continue
        if cid in ctx.sections:
            issues.append(error("SECTION-ID-DUP", cid, "节编号重复"))
            continue
        ctx.sections.add(cid)
        for sid in as_list(part.get("segment_ids")):
            if sid in ctx.segments:
                covered.append(sid)
            else:
                issues.append(error("SECTION-SEGMENT", cid, f"引用了不存在的段 {sid!r}"))
    for sid in ctx.segments:
        if sid not in covered:
            if sections:
                issues.append(note("SECTION-COVERAGE", sid, "这一段没有归入任何 section"))
        elif covered.count(sid) > 1:
            issues.append(error("SECTION-COVERAGE", sid, "这一段被归入了多个 section"))

    # Rotation is a movement choice, not a load to budget. The checker records
    # nothing about how many turns a work contains; the art review reads it.

    # Aggregated facts, one line each instead of per-item noise.
    if state_id_missing:
        issues.append(note("STATE-ID-MISSING", "work",
                           f"共 {len(state_id_missing)} 处：{', '.join(state_id_missing)}；"
                           "衔接未写结构化 state id，文字承接是否成立交评审核对"))
    for gid, intervals in gaps_by_seg.items():
        issues.append(note("GAP-UNCOVERED", gid,
                           f"缺口区间：{', '.join(intervals)}；既没有动作也没有静止声明，是否有意留白由导演确认"))
    return ctx


# ---------------------------------------------------------------- storyboard

def _check_storyboard_v2(sb: dict, issues: list[dict], ctx: Checked) -> None:
    """storyboard/v2 minimal execution checks, independent of dance-composition.json.

    Shot is the director's unit. Only structural ids, shot time bounds inside the
    segment and real generation Job partition coverage are checked. motion_refs,
    choreography correspondence and artistic prose fields are never required.
    """
    seen_seg: set[str] = set()
    seen_shots: set[str] = set()
    segments = as_list(sb.get("segments"))
    if not segments:
        issues.append(error("SB-EMPTY", "storyboard", "storyboard/v2 segments 不能为空"))
        return
    for raw in segments:
        part = as_dict(raw)
        sid = str(part.get("id") or "")
        where_seg = f"storyboard/{sid or '?'}"
        if sid in seen_seg:
            issues.append(error("SB-SEGMENT-DUP", where_seg, f"分镜段 id {sid!r} 重复"))
            continue
        seen_seg.add(sid)
        seconds = number(part.get("seconds"))
        shots_raw = as_list(part.get("shots"))
        if seconds is None or seconds <= 0:
            ends = [number(as_dict(s).get("end")) for s in shots_raw]
            ends = [e for e in ends if e is not None]
            if ends:
                seconds = max(ends)
            else:
                issues.append(error("SB-SECONDS", where_seg, "段 seconds 必须为正数（缺省时由镜头 end 推导）"))
                continue
        if not shots_raw:
            issues.append(error("SB-EMPTY", where_seg, "shots 不能为空"))
            continue
        shots = sorted(shots_raw, key=lambda s: number(as_dict(s).get("start")) or 0.0)
        kept: list[dict] = []
        prev_end = 0.0
        for raw_shot in shots:
            shot = as_dict(raw_shot)
            shid = shot.get("id")
            where = f"{sid}/{shid}"
            if not isinstance(shid, str) or not shid.strip():
                issues.append(error("SB-SHOT-ID", where_seg, "shot.id 必须是非空字符串"))
            elif shid in seen_shots:
                issues.append(error("SB-SHOT-DUP", where, f"shot id {shid!r} 重复"))
            else:
                seen_shots.add(shid)
            start, end = number(shot.get("start")), number(shot.get("end"))
            if start is None or end is None or start < 0 or end <= start:
                issues.append(error("SB-SHOT-RANGE", where, "start / end 必须是秒数且 0 <= start < end"))
                continue
            if start < prev_end - 0.001:
                issues.append(error("SB-COVERAGE", where,
                                    f"镜头起点 {start:.3f}s 与前一镜终点 {prev_end:.3f}s 重叠"))
            prev_end = max(prev_end, end)
            if end > seconds + 0.01:
                issues.append(error("SB-SHOT-BEYOND", where, f"镜头 end {end:.3f}s 超出段长 {seconds:.3f}s"))
            kept.append({"id": shid, "seg": sid, "start": start, "end": end, "shot": shot,
                         "size": None, "view": None, "movement": None,
                         "transition": shot.get("transition_kind") if isinstance(shot.get("transition_kind"), str) else None,
                         "refs": []})
        ctx.storyboarded.add(sid)
        ctx.segments.setdefault(sid, {"id": sid, "seconds": seconds, "motions": [], "holds": []})
        ctx.shots[sid] = kept
    try:
        dance_jobs.jobs_for_storyboard(sb)
    except dance_jobs.DanceJobsError as ex:
        issues.append(error("SB-JOB-PARTITION", "storyboard", f"生成 Job 分区/时间覆盖不成立：{ex}"))


def check_storyboard(sb, reg: Registry, issues: list[dict], ctx: Checked) -> None:
    if not isinstance(sb, dict):
        issues.append(error("SB-SCHEMA", "$", "分镜必须是 JSON 对象"))
        return
    schema = sb.get("schema")
    if schema not in ("storyboard/v1", "storyboard/v2"):
        issues.append(error("SB-SCHEMA", "$", "schema 必须是 storyboard/v2（最小执行合同）或 legacy storyboard/v1"))
    legacy = schema == "storyboard/v1"
    if not legacy:
        _check_storyboard_v2(sb, issues, ctx)
        return
    first_of_work = True
    previous: dict | None = None
    for raw in as_list(sb.get("segments")):
        part = as_dict(raw)
        sid = part.get("id")
        if sid not in ctx.segments:
            issues.append(error("SB-SEGMENT-UNKNOWN", "storyboard", f"分镜里的段 {sid!r} 不在编排方案中"))
            continue
        seg = ctx.segments[sid]
        ctx.storyboarded.add(sid)
        where_seg = f"storyboard/{sid}"
        seconds = number(part.get("seconds"))
        if seconds is None or abs(seconds - seg["seconds"]) > 0.01:
            issues.append(error("SB-SECONDS", where_seg, f"seconds 应等于编排方案的 {seg['seconds']:g}"))
        shots = sorted(as_list(part.get("shots")), key=lambda s: number(as_dict(s).get("start")) or 0.0)
        if not shots:
            issues.append(error("SB-EMPTY", where_seg, "每段必须有分镜计划：shots 不能为空"))
            continue
        motion_ids = {m["id"] for m in seg["motions"]}
        hold_ids = {h["id"] for h in seg["holds"]}
        beat_ids = motion_ids | hold_ids
        cursor = 0.0
        kept: list[dict] = []
        for index, raw_shot in enumerate(shots):
            shot = as_dict(raw_shot)
            shid = shot.get("id")
            where = f"{sid}/{shid}"
            if shid != f"{sid}-SH{index + 1:02d}":
                issues.append(error("SB-SHOT-ID", where_seg, f"第 {index + 1} 个镜头的编号应为 {sid}-SH{index + 1:02d}（按时间顺序）"))
            start, end = number(shot.get("start")), number(shot.get("end"))
            if start is None or end is None or end <= start:
                issues.append(error("SB-SHOT-RANGE", where, "start / end 必须是秒数且 start < end"))
                continue
            if abs(start - cursor) > 0.001:
                issues.append(error("SB-COVERAGE", where, f"镜头应从 {cursor:.2f}s 开始，实际 {start:.2f}s——镜头必须连续覆盖 [0, {seg['seconds']:g}]，不留缝、不重叠"))
            cursor = end

            # ---- ids: shot / camera / transition must all be catalog numbers
            view = None
            view_entry = None
            view_match = None
            movement = None
            transition = None
            if legacy:
                camera = as_dict(shot.get("camera"))
                transition = shot.get("transition_in")
                if transition is not None and reg.get(transition, "transition-catalog.md") is None:
                    known = reg.get(transition)
                    if known:
                        # 编号归错目录只是参考词表问题，物理衔接与用意交评审。
                        issues.append(note("SB-TRANSITION-KIND", where, f"{transition} 属于 {known['catalog']}；编号只是参考，衔接是否成立交评审"))
                    else:
                        # 转场编号只是参考词表；转场是摄影语言，物理衔接与用意交评审。
                        issues.append(note("SB-TRANSITION-UNKNOWN", where, f"转场编号 {transition!r} 不在 transition-catalog；编号只是参考，衔接是否成立交评审"))
                if first_of_work:
                    if transition is not None and transition != "TR-FADE-IN-FRAME":
                        # 首镜转场形式是艺术选择，编号只是参考。
                        issues.append(note("SB-FIRST-TRANSITION", where, "首镜入点转场未用 TR-FADE-IN-FRAME；编号只是参考，开场处理交评审"))
                elif transition is None:
                    # 转场是摄影语言：缺编号不阻断合同，衔接安排交评审。
                    issues.append(note("SB-TRANSITION-MISSING", where, "本镜未填入点转场编号；编号只是参考，转场安排是否成立交评审"))
                first_of_work = False
                if transition is not None and not filled(shot.get("transition_note")):
                    issues.append(note("SB-TRANSITION-NOTE", where, "有入点转场建议写 transition_note（与上一镜怎样衔接）；写作纪律，事实记录"))
                shot_id = shot.get("shot_id")
                if shot_id is None:
                    if "SHOT" not in ctx.gaps:
                        issues.append(note("SB-SHOT-UNKNOWN", where, "shot_id 未填；编号只是参考，构图是否成立交评审"))
                elif reg.get(shot_id, "shot-catalog.md") is None:
                    issues.append(note("SB-SHOT-UNKNOWN", where, f"构图编号 {shot_id!r} 不在 shot-catalog；编号只是参考，物理构图自洽与用意交评审"))
                view = camera.get("viewpoint")
                view_entry = reg.get(view, "camera-catalog.md")
                view_match = VIEWPOINT.fullmatch(view) if isinstance(view, str) else None
                # I.x 编号只是速记参考；自然语言物理描述（手写机位）完全合法，不出声。
                # 只有"看起来像 I.x 但编号不在库"才作一条事实记录，交评审。
                looks_like_code = isinstance(view, str) and view.startswith("I.")
                if looks_like_code and (view_entry is None or not view_match
                                        or not (1 <= int(view_match.group(1)) <= 21
                                                or int(view_match.group(1)) in (24, 25))):
                    issues.append(note("SB-VIEWPOINT", where,
                                       f"机位 {view!r} 看起来是 I 章编号但不在库；编号只是参考，物理描述自洽与用意交评审，手写机位合法"))
                movement = camera.get("movement")
                trig_t = camera.get("trigger_time")
                trig_ref = camera.get("trigger_ref")
                trajectory = [as_dict(t) for t in as_list(camera.get("trajectory"))]
                if not trajectory and movement is not None:
                    if reg.get(movement, "camera-catalog.md") is None:
                        issues.append(note("SB-CAMERA-UNKNOWN", where, f"运镜编号 {movement!r} 不在 camera-catalog；编号只是参考，路径物理自洽与是否服务本段动作交评审"))
                    # Moving cameras state WHEN and WHAT triggered them. Presence and window are
                    # trajectory facts reported as INFO; only a dangling motion reference is a
                    # deterministic contradiction. No physical numbers (m / mm / degrees) are parsed.
                    if trig_t is None or not isinstance(trig_t, (int, float)):
                        issues.append(note("CAM-TRIGGER-TIME", where,
                                           "移动镜头未写 trigger_time（段内绝对秒数）；事实记录，与动作共用时间线的写法交评审核对"))
                    elif not float(shot.get("start", 0)) <= float(trig_t) <= float(shot.get("end", 0)):
                        issues.append(note("CAM-TRIGGER-RANGE", where,
                                           f"trigger_time={trig_t} 不在本镜头 [{shot.get('start')}, {shot.get('end')}] 内；事实记录，交评审核对"))
                    if not filled(trig_ref, 1):
                        issues.append(note("CAM-TRIGGER-REF", where,
                                           "移动镜头未写 trigger_ref；事实记录，触发点指向哪个动作/静止交评审核对"))
                    elif trig_ref not in beat_ids:
                        issues.append(error("CAM-TRIGGER-UNKNOWN", where,
                                            f"trigger_ref {trig_ref!r} 不在本段动作/静止编号中"))
                elif not trajectory:
                    # Fixed camera: a declared null movement plus a trigger is a
                    # self-contradiction, not a style issue. The prose path is left to
                    # the prompt review: words like "orbit" cannot be judged by a list.
                    if trig_t is not None or (isinstance(trig_ref, str) and trig_ref.strip()):
                        issues.append(error("CAM-FIXED-TRIGGER", where,
                                            "固定机位不应声明运镜触发：movement=null 与 trigger_time/trigger_ref 互斥；如需触发请写明 movement 编号"))
                for lock in as_list(camera.get("locks")):
                    if reg.get(lock, "camera-catalog.md") is None:
                        issues.append(error("CAMERA-LOCK-UNKNOWN", where, f"防简化锁编号 {lock!r} 不在 camera-catalog"))
                if not filled(shot.get("size")):
                    issues.append(error("SB-SIZE", where, "size 缺少景别描述"))

            # ---- 描述性写作提示只作 NOTE 事实记录，不替代导演按作品复杂度设计；
            # 工程阻断留给结构事实（id/时间轴/size/motion_refs/camera 合同与镜头数对账）。
            if legacy:
                for key, label in (("motion_detail", "动作链执行细节"),
                                   ("visible_action_focus", "镜内可见动作焦点"), ("subject", "画面主体"),
                                   ("visual_goal", "视觉目标"), ("start_state", "起幅人物状态"),
                                   ("end_state", "结束人物状态"), ("handoff_point", "下一镜交接点")):
                    if not filled(shot.get(key)):
                        issues.append(note("SB-FIELD", where, f"未写 {key}（{label}）；是否影响表达交导演/评审核对"))
                if not filled(shot.get("music_event")) and not isinstance(shot.get("music_interval"), dict):
                    issues.append(note("SB-FIELD", where, "未写 music_event / music_interval；音乐时间关系由母稿或时间轴承接时忽略"))
            refs = [r for r in as_list(shot.get("motion_refs")) if isinstance(r, str)]
            non_dance = seg.get("kind", "dance") != "dance" or shot.get("shot_type") in ("insert", "establishing")
            if not refs and not non_dance:
                issues.append(error("SB-MOTION-REF", where, "motion_refs 不能为空：镜头必须写明承载的动作编号（非舞蹈镜头请标 shot_type）"))
            for ref in refs:
                if ref not in motion_ids:
                    issues.append(error("SB-MOTION-UNKNOWN", where, f"引用了 {sid} 里不存在的动作 {ref!r}"))
            if legacy:
                if not trajectory:
                    # 非 trajectory 摄影写法：只核对是否有机位表达（position/viewpoint），其余字段按需补充；
                    # 固定机位无需虚构 path/end_position。这里全部只作 NOTE 事实记录。
                    if not filled(camera.get("position")) and not filled(camera.get("viewpoint")):
                        issues.append(note("CAMERA-FIELD", f"{where}/camera", "未写 position 或 viewpoint 机位描述，交评审核对"))
                    for key, label in (("geometry", "距离 / 光轴 / 空间关系"),
                                       ("path", "运镜物理路径"), ("end_position", "画面终点")):
                        if movement is not None and key == "path" and not filled(camera.get(key)):
                            issues.append(note("CAMERA-FIELD", f"{where}/camera.path", "运动镜头未另写 path；若 movement 已写清路径则忽略"))
                else:
                    # 轨迹写法：每段行为的字段、触发引用与时刻都是事实记录（NOTE），交评审判断，
                    # 不阻断合同；不解析任何 m / mm / 度数。
                    for t_index, item in enumerate(trajectory):
                        t_where = f"{where}/camera.trajectory[{t_index}]"
                        if not filled(item.get("behavior"), 1) or not filled(item.get("end_framing"), 1):
                            issues.append(note("CAM-TRAJ-FIELD", t_where, "轨迹段缺 behavior / end_framing；事实记录，交评审核对"))
                        t_ref = item.get("trigger_ref")
                        if isinstance(t_ref, str) and t_ref and t_ref not in beat_ids:
                            issues.append(error("CAM-TRAJ-REF", t_where, f"显式 trigger_ref {t_ref!r} 不在本段动作 / 静止编号中"))
                        at = item.get("at")
                        if isinstance(at, (int, float)) and not start - 1e-6 <= at <= end + 1e-6:
                            issues.append(note("CAM-TRAJ-WINDOW", t_where,
                                               f"at={at:g} 不在本镜 [{start:g}, {end:g}] 内；事实记录，交评审核对"))
                if movement is not None and not trajectory:
                    trigger = number(camera.get("trigger_time"))
                    ref = camera.get("trigger_ref")
                    source = next((m for m in seg["motions"] if m["id"] == ref), None) or next((h for h in seg["holds"] if h["id"] == ref), None)
                    trig_facts = []
                    if trigger is None or not start - 1e-6 <= trigger <= end + 1e-6:
                        trig_facts.append("trigger_time 未写或不在镜头时间内")
                    elif source is not None and min(abs(trigger - source["start"]), abs(trigger - source["end"])) > 0.05:
                        trig_facts.append(f"起脚 {trigger:g}s 与 trigger_ref（{ref}）的起点/止点未对齐")
                    if trig_facts:
                        issues.append(note("CAMERA-TRIGGER", f"{where}/camera",
                                            "；".join(trig_facts) + "；事实记录，动作与运镜是否共用时间码、触发是否踩在动作上交评审核对"))
            record = {"id": shid, "seg": sid, "start": start, "end": end, "shot": shot, "size": shot.get("size"),
                      "view": view if view_entry and view_match else None, "movement": movement,
                      "transition": transition if isinstance(transition, str) else None,
                      "refs": [m for m in seg["motions"] if m["id"] in refs]}
            kept.append(record)

            # ---- viewpoint fact for review: top-down is an artistic choice, not a
            # contract violation. Recorded as INFO; whether the framing fits this
            # segment is the reviewer's call.
            if legacy and view in TOP_DOWN and not shot.get("concept_shot"):
                issues.append(note("TOP-DOWN", where, f"视角 {view} 为俯拍类视角；是否适配合本段动作交评审判断（概念镜头可标 concept_shot: true）"))
            # ---- the cut into this shot
            if previous is not None:
                inside = [m for m in seg["motions"] if m["start"] + 0.01 < start < m["end"] - 0.01]
                if previous["seg"] == sid and inside:
                    issues.append(note("CUT-MID-MOTION", where,
                                        f"切点 {start:.2f}s 位于 {inside[0]['id']} 动作中途；动作相位、视觉方向及剪辑意图交 AI 评审，不限定转场编号"))
            previous = record
        if abs(cursor - seg["seconds"]) > 0.001:
            issues.append(error("SB-COVERAGE", where_seg, f"镜头止于 {cursor:.2f}s，应覆盖到 {seg['seconds']:g}s"))
        ctx.shots[sid] = kept
        shown = {m["id"] for record in kept for m in record["refs"]}
        if seg.get("kind", "dance") == "dance":
            for motion in seg["motions"]:
                if motion["id"] not in shown:
                    issues.append(error("MOTION-UNCOVERED", f"{sid}/{motion['id']}", "这个动作没有被任何镜头承载（删掉它，或给它一个镜头）"))

    for sid in ctx.segments:
        if sid not in ctx.storyboarded:
            issues.append(error("SB-SEGMENT-MISSING", f"storyboard/{sid}", "每段都必须有分镜计划"))


# ---------------------------------------------------------------- facts

def facts_of(ctx: Checked) -> list[dict]:
    """Neutral numbers for this call and for the reviewer. Never persisted, never a gate.

    These are facts (counts and seconds), not quality: they must not be turned into
    a score, a verdict or an automatic repair trigger by any downstream consumer.
    """
    motions = [m for seg in ctx.segments.values() for m in seg["motions"]]
    shots = [s for seg in ctx.segments.values() for s in ctx.shots.get(seg["id"], [])]
    return [
        {"fact_id": "segments", "value": len(ctx.segments), "unit": "count"},
        {"fact_id": "motions", "value": len(motions), "unit": "count"},
        {"fact_id": "holds", "value": sum(len(seg["holds"]) for seg in ctx.segments.values()), "unit": "count"},
        {"fact_id": "shots", "value": len(shots), "unit": "count"},
        {"fact_id": "heroes", "value": len(ctx.heroes), "unit": "count"},
        {"fact_id": "rotation_full_turns", "value": ctx.rotation_turns, "unit": "turn"},
        {"fact_id": "clip_seconds", "value": round(sum(seg["seconds"] for seg in ctx.segments.values()), 3), "unit": "s"},
    ]


# ---------------------------------------------------------------- run

def run_contract(comp, sb, reg: Registry, lines: list[str], issues: list[dict],
                 limits: engine_limits.EngineLimits | None = None,
                 default_strategy: str | None = None) -> Checked:
    """Contract-level checks only: structure, ids, references, time, continuity ids."""
    sb_is_v2 = isinstance(sb, dict) and sb.get("schema") != "storyboard/v1"
    if comp is None and sb_is_v2:
        ctx = Checked()
        ctx.status = "final"
    else:
        ctx = check_composition(comp, reg, lines, issues, limits, default_strategy)
    if sb is None:
        if ctx.status == "final":
            issues.append(error("SB-MISSING", "storyboard", "定稿必须附分镜：定稿产物的分镜覆盖没有被检查过"))
        else:
            issues.append(note("SB-NOT-GIVEN", "storyboard", "未提供分镜：分镜覆盖、切点与运镜编号未检查"))
    else:
        check_storyboard(sb, reg, issues, ctx)
    return ctx


def run_check(comp, sb, reg: Registry, lines: list[str], issues: list[dict],
              limits: engine_limits.EngineLimits | None = None,
              default_strategy: str | None = None) -> Checked:
    ctx = run_contract(comp, sb, reg, lines, issues, limits, default_strategy)
    if ctx.beat_verified is not True and ctx.bpm is not None:
        issues.append(note("MUSIC-UNVERIFIED", "work.music",
                           "拍点未标记为实测；不以 Hero 或切镜数量推断节拍依赖，导演按实际音乐证据审核"))
    return ctx


# ---------------------------------------------------------------- commands

def cmd_catalogs(lines: list[str], as_json: bool) -> int:
    entries, problems, counts = build_registry(lines, CATALOG_DIR)
    failed = sum(1 for p in problems if p["level"] == "ERROR")
    if as_json:
        print(json.dumps({"ok": not failed, "ids": len(entries), "counts": counts, "problems": problems}, ensure_ascii=False, indent=1))
    else:
        for problem in problems:
            print(f"{problem['level']:5} [{problem['code']}] {problem['where']}: {problem['message']}")
        print(f"CATALOGS FAILED: {failed} 个溯源错误" if failed else
              f"CATALOGS VERIFIED: {len(CATALOGS)} 个目录，{len(entries)} 个编号（原编号 {counts[ORIGINAL]}，索引别名 {counts[ALIAS]}）"
              "——每个锚点都是库中唯一标题，每条引句都是该节逐字原文，原编号全部在库内，别名不与库内编号重合。")
    return 1 if failed else 0


def cmd_find(keywords: list[str], catalog: str | None, limit: int, lines: list[str]) -> int:
    entries, _problems, _counts = build_registry(lines, CATALOG_DIR)
    wanted = f"{catalog}-catalog.md" if catalog else None
    if wanted and wanted not in CATALOGS:
        print(f"unknown catalog {catalog!r}; choose from: motion hero camera shot transition routine")
        return 2
    needles = [k.lower() for k in keywords]
    hits = []
    for entry in entries.values():
        if wanted and entry["catalog"] != wanted:
            continue
        haystack = " ".join((entry["id"], entry["name"], entry["anchor"], entry["quote"])).lower()
        if all(needle in haystack for needle in needles):
            hits.append(entry)
    print("编号\t类型\t目录\t库内行号\t名称")
    for entry in hits[:limit]:
        print(f"{entry['id']}\t{entry['kind']}\t{entry['catalog'].split('-')[0]}\tL{entry['line']}\t{entry['name'][:48]}")
    print(f"共 {len(hits)} 条" + (f"，只显示前 {limit} 条（--limit 调整）" if len(hits) > limit else ""))
    return 0 if hits else 1


def load_document(path: Path | None):
    if path is None:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as ex:
        print(f"cannot read {path}: {ex}")
        raise SystemExit(2)


def file_hash(path: Path | None) -> str | None:
    if path is None:
        return None
    import hashlib
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


CHECK_GROUPS = (
    ("json_schema", ("SCHEMA", "COMP-SCHEMA", "SB-SCHEMA")),
    ("segment_and_motion_ids", ("SEG-ID", "MOTION-ID", "SECTION-ID", "SB-SHOT-ID")),
    ("source_references", ("CHAIN-", "SOURCE-", "CUSTOM-")),
    ("storyboard_references", ("SB-MOTION", "SB-SEGMENT", "SB-VIEWPOINT", "SB-CAMERA", "SB-SHOT", "SB-TRANSITION", "TOP-DOWN", "CAM-FIXED-TRIGGER", "MOTION-UNCOVERED")),
    ("time_ranges", ("MOTION-RANGE", "MOTION-OVERLAP", "HOLD-", "SB-COVERAGE", "SB-SHOT-RANGE", "SB-SECONDS", "WORK-DURATION", "SEG-SECONDS", "CAM-TRIGGER", "CAMERA-TRIGGER", "WINDOW-OVERLOAD")),
    ("continuity", ("STATE-BREAK", "FLOOR-", "PERM-", "ADAPTATION-", "REPRISE-REF")),
)


def check_summary(issues: list[dict]) -> list[dict]:
    summary = []
    for name, prefixes in CHECK_GROUPS:
        bad = [i for i in issues if i["level"] == "ERROR" and i["code"].startswith(prefixes)]
        summary.append({"check_id": name, "status": "FAIL" if bad else "PASS",
                        "detail": f"{len(bad)} error(s)" if bad else "ok"})
    return summary


def contract_state(issues: list[dict], not_run: list[str]) -> str:
    if not_run:
        return "CONTRACT_NOT_RUN"
    if any(i["level"] == "ERROR" for i in issues):
        return "CONTRACT_BLOCKED"
    return "CONTRACT_PASS"


def write_gate_status(path: Path, contract: str, summary: list[dict], issues: list[dict],
                      facts: list[dict], composition: Path | None) -> dict:
    """The gate status is produced, never written by hand, and carries no quality field of its own.
    Acceptance is not decided here: the art review decides whether the work is good, and only the
    user confirms delivery."""
    locks = {"contract_pass": contract == "CONTRACT_PASS"}
    if contract != "CONTRACT_PASS":
        final, reasons = "NOT_ACCEPTED", [f"合同未通过：{contract}"]
    else:
        final, reasons = "AWAITING_ART_REVIEW", ["合同通过；艺术审核与最终交付由人判定"]
    payload = {
        "schema_version": "gate-status/v2",
        "route": "dance",
        "generated_by": "dance-quality-system/check_composition.py",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "artifact": composition.name if composition else None,
        "artifact_sha256": file_hash(composition),
        "contract": {"state": contract, "checks": summary,
                     "errors": sum(1 for i in issues if i["level"] == "ERROR"),
                     "notes": [i for i in issues if i["level"] != "ERROR"]},
        "final": {"state": final, "locks": locks, "reasons": reasons,
                  "requires_user_confirmation": final == "AWAITING_ART_REVIEW"},
        "facts": facts,
        "statement": "Contract and configuration only. No artistic-quality judgement was performed.",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return payload


def emit(state: str, summary: list[dict], facts: list[dict], issues: list[dict], as_json: bool,
         gate_status: Path | None = None, composition: Path | None = None) -> int:
    if as_json:
        print(json.dumps({"status": state, "checks": summary, "facts": facts, "issues": issues,
                          "statement": "Contract and configuration only. No artistic-quality judgement was performed."},
                         ensure_ascii=False, indent=1))
    else:
        print(f"CONTRACT: {state.replace('CONTRACT_', '')}")
        for item in summary:
            print(f"- {item['check_id']}: {item['status']}" + (f" ({item['detail']})" if item["status"] != "PASS" else ""))
        if issues:
            print("== 明细 ==")
            for item in issues:
                print(f"{item['level']:5} [{item['code']}] {item['where']}: {item['message']}")
        facts_text = "，".join(f"{f['fact_id']}={f['value']}{f['unit']}" for f in facts)
        if facts_text:
            print(f"事实：{facts_text}")
        print()
        print("No artistic-quality judgement was performed.")
    payload = None
    if gate_status is not None:
        payload = write_gate_status(gate_status, state, summary, issues, facts, composition)
        if not as_json:
            print(f"FINAL: {payload['final']['state']}" + (f" — {'；'.join(payload['final']['reasons'])}"
                                                           if payload["final"]["reasons"] else ""))
    return {"CONTRACT_PASS": 0, "CONTRACT_BLOCKED": 1}.get(state, 3)


def cmd_contract(paths: dict[str, Path | None], as_json: bool, reg: Registry, lines: list[str],
                 gate_status: Path | None = None,
                 limits: engine_limits.EngineLimits | None = None,
                 default_strategy: str | None = None) -> int:
    issues: list[dict] = []
    not_run: list[str] = []
    if jsonschema is None:
        not_run.append("jsonschema 未安装：schema 合同不能跳过")
    for kind in ("composition", "storyboard"):
        path = paths.get(kind)
        if path is None or not path.exists():
            if path is not None:
                not_run.append(f"{kind} 文件不存在：{path}")
            continue
        issues.extend(schema_issues(kind, load_document(path)))
    facts: list[dict] = []
    comp_path = paths.get("composition")
    sb_path = paths.get("storyboard")
    sb_doc = load_document(sb_path) if sb_path is not None and sb_path.exists() else None
    sb_is_v2 = isinstance(sb_doc, dict) and sb_doc.get("schema") != "storyboard/v1"
    if not any(i["level"] == "ERROR" for i in issues):
        if comp_path is not None and comp_path.exists():
            comp = load_document(comp_path)
            ctx = run_contract(comp, sb_doc, reg, lines, issues, limits, default_strategy)
            facts = facts_of(ctx)
        elif sb_is_v2:
            ctx = run_contract(None, sb_doc, reg, lines, issues, limits, default_strategy)
            facts = facts_of(ctx)
        else:
            not_run.append("composition 文件不存在或未提供（仅 storyboard/v2 可脱离 dance-composition 校验）")
    state = contract_state(issues, not_run)
    for reason in not_run:
        issues.append(note("CONTRACT-NOT-RUN", "preflight", reason))
    return emit(state, check_summary(issues), facts, issues, as_json, gate_status, comp_path)


def cmd_check(paths: dict[str, Path | None], as_json: bool, reg: Registry, lines: list[str],
              gate_status: Path | None = None,
              limits: engine_limits.EngineLimits | None = None,
              default_strategy: str | None = None) -> int:
    not_run: list[str] = []
    contract_issues: list[dict] = []
    if jsonschema is None:
        not_run.append("jsonschema 未安装：schema 合同不能跳过")
    for kind in ("composition", "storyboard"):
        path = paths.get(kind)
        if path is not None and path.exists():
            contract_issues.extend(schema_issues(kind, load_document(path)))
    if any(item["level"] == "ERROR" for item in contract_issues):
        for reason in not_run:
            contract_issues.append(note("CONTRACT-NOT-RUN", "preflight", reason))
        return emit("CONTRACT_BLOCKED", check_summary(contract_issues), [], contract_issues, as_json,
                    gate_status, paths.get("composition"))

    comp = load_document(paths.get("composition"))
    sb = load_document(paths.get("storyboard"))
    sb_is_v2 = isinstance(sb, dict) and sb.get("schema") != "storyboard/v1"
    if comp is None and not sb_is_v2:
        comp_path = paths.get("composition")
        not_run.append(f"composition 文件不存在或未提供：{comp_path}" if comp_path else "composition 未提供")
    issues: list[dict] = []
    ctx = run_check(comp, sb, reg, lines, issues, limits, default_strategy)
    for reason in not_run:
        issues.append(note("CONTRACT-NOT-RUN", "preflight", reason))
    state = contract_state(issues, not_run)
    return emit(state, check_summary(issues), facts_of(ctx), issues, as_json, gate_status,
                paths.get("composition"))


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2

    def option(name: str) -> str | None:
        if name in argv and argv.index(name) + 1 < len(argv):
            return argv[argv.index(name) + 1]
        return None

    library = Path(option("--library") or DEFAULT_LIBRARY)
    if not library.exists():
        print(f"missing library: {library}")
        return 2
    lines = load_library(library)
    as_json = "--json" in argv
    gate_status = Path(option("--gate-status")) if option("--gate-status") else None
    command, rest = argv[0], argv[1:]
    engine_arg = option("--engine")
    strategy_arg = option("--render-strategy")
    if engine_arg and engine_arg not in ("comfyui", "tela"):
        print("--engine must be comfyui or tela")
        return 2
    if strategy_arg and strategy_arg not in ("single_pass", "windowed_long_video"):
        print("--render-strategy must be single_pass or windowed_long_video")
        return 2

    def positional() -> list[str]:
        skip = set()
        for index, item in enumerate(rest):
            if item.startswith("--") and item != "--json":
                skip.update({index, index + 1})
        return [item for index, item in enumerate(rest) if index not in skip]

    entries, problems, _counts = build_registry(lines, CATALOG_DIR)
    failed = [p for p in problems if p["level"] == "ERROR"]

    if command == "catalogs":
        return cmd_catalogs(lines, as_json)
    if command == "find":
        return cmd_find(positional(), option("--catalog"), int(option("--limit") or 20), lines)
    def doc_paths() -> dict[str, Path | None]:
        comp_path = None
        sb_path = Path(option("--storyboard")) if option("--storyboard") else None
        for raw_file in positional():
            p = Path(raw_file)
            is_sb = False
            if p.is_file():
                try:
                    doc = json.loads(p.read_text(encoding="utf-8-sig"))
                    is_sb = isinstance(doc, dict) and str(doc.get("schema") or "").startswith("storyboard/")
                except (OSError, ValueError):
                    is_sb = False
            if is_sb and sb_path is None:
                sb_path = p
            elif comp_path is None:
                comp_path = p
        return {"composition": comp_path, "storyboard": sb_path}

    if command in ("contract", "check"):
        paths = doc_paths()
        usage = (f"usage: {command} [composition.json] [--storyboard storyboard.json] [--engine comfyui|tela] "
                 "[--render-strategy single_pass|windowed_long_video] [--gate-status PATH] [--json]")
        if paths["composition"] is None and paths["storyboard"] is None:
            print(usage)
            return 2
        if failed:
            for problem in failed:
                print(f"ERROR [{problem['code']}] {problem['where']}: {problem['message']}")
            target = paths["composition"] or paths["storyboard"]
            if command == "contract":
                print("目录未通过溯源校验：合同无法解析引用，状态为 CONTRACT_NOT_RUN")
                return emit("CONTRACT_NOT_RUN",
                            [{"check_id": "catalogs", "status": "FAIL", "detail": f"{len(failed)} provenance error(s)"}],
                            [], failed, as_json, gate_status, target)
            print("目录未通过溯源校验：先运行 build_catalogs.py 与 check_composition.py catalogs")
            return 2
        engine = engine_arg or engine_limits.infer_engine(paths["composition"] or paths["storyboard"])
        fn = cmd_contract if command == "contract" else cmd_check
        return fn(paths, as_json, Registry(entries), lines, gate_status,
                  engine_limits.limits_for(engine), strategy_arg)
    print(f"unknown command {command!r}\n{__doc__}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
