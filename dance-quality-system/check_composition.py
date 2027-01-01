#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic contract checker of the dance quality system (wired into dance-director G5).

Four commands:

  catalogs   prove every catalog id against the motion library: the anchor must be
             exactly one library heading, the quote must occur verbatim in that
             section, a 原编号 id must literally exist in the library and an
             索引别名 must not collide with any library numbering.
  find       look ids up (kind, library line, name) before writing a storyboard/v2.
  contract   the contract gate for storyboard/v2: JSON Schema, motion_refs,
             time arithmetic and job partition. Three states only:
             CONTRACT_PASS / CONTRACT_BLOCKED / CONTRACT_NOT_RUN.
  check      contract first, plus the facts the art review needs. It never
             re-judges the choreography.

The checker verifies only what a machine can verify: ids, references, time
windows and shot coverage. It does not judge artistry, density, richness,
camera variety or musical feel, and it prints no metrics. Artistic judgement
belongs to the art review and the director manuscript.

Usage:
  python check_composition.py catalogs [--library PATH] [--json]
  python check_composition.py find 关键词... [--catalog motion] [--limit N]
  python check_composition.py contract --storyboard storyboard.json
                                  [--engine comfyui|tela]
                                  [--render-strategy single_pass|windowed_long_video]
                                  [--gate-status PATH] [--json]
  python check_composition.py check --storyboard storyboard.json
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
    if kind not in SCHEMA_FILES:
        return []
    if jsonschema is None:
        return [error("SCHEMA-UNAVAILABLE", kind, "jsonschema 未安装：G5 contract 不能跳过；请先安装 jsonschema")]
    schema_path = SCHEMA_FILES[kind]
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
    if schema != "storyboard/v2":
        issues.append(error("SB-SCHEMA", "$", "schema 必须是 storyboard/v2（最小执行合同；旧 storyboard/v1 与 dance-composition 已移除）"))
        return
    _check_storyboard_v2(sb, issues, ctx)


def run_contract(comp, sb, reg: Registry, lines: list[str], issues: list[dict],
                 limits: engine_limits.EngineLimits | None = None,
                 default_strategy: str | None = None) -> Checked:
    """Contract-level checks for the current storyboard/v2 execution contract only."""
    ctx = Checked()
    ctx.status = "final"
    if comp is not None:
        issues.append(error("COMP-RETIRED", "composition",
                            "dance-composition.json 已退役；请只提供 storyboard/v2 分镜"))
    if sb is None:
        if ctx.status == "final":
            issues.append(error("SB-MISSING", "storyboard", "必须附 storyboard/v2 分镜"))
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
    sb_path = paths.get("storyboard")
    if sb_path is None or not sb_path.exists():
        not_run.append(f"storyboard 文件不存在：{sb_path}" if sb_path is not None else "storyboard 未提供")
        sb_doc = None
    else:
        sb_doc = load_document(sb_path)
        issues.extend(schema_issues("storyboard", sb_doc))
    facts: list[dict] = []
    if not any(i["level"] == "ERROR" for i in issues) and sb_doc is not None:
        ctx = run_contract(None, sb_doc, reg, lines, issues, limits, default_strategy)
        facts = facts_of(ctx)
    state = contract_state(issues, not_run)
    for reason in not_run:
        issues.append(note("CONTRACT-NOT-RUN", "preflight", reason))
    return emit(state, check_summary(issues), facts, issues, as_json, gate_status, sb_path)


def cmd_check(paths: dict[str, Path | None], as_json: bool, reg: Registry, lines: list[str],
              gate_status: Path | None = None,
              limits: engine_limits.EngineLimits | None = None,
              default_strategy: str | None = None) -> int:
    not_run: list[str] = []
    contract_issues: list[dict] = []
    if jsonschema is None:
        not_run.append("jsonschema 未安装：schema 合同不能跳过")
    sb_path = paths.get("storyboard")
    sb = load_document(sb_path)
    if sb_path is not None and sb_path.exists():
        contract_issues.extend(schema_issues("storyboard", sb))
    if any(item["level"] == "ERROR" for item in contract_issues):
        for reason in not_run:
            contract_issues.append(note("CONTRACT-NOT-RUN", "preflight", reason))
        return emit("CONTRACT_BLOCKED", check_summary(contract_issues), [], contract_issues, as_json,
                    gate_status, sb_path)
    issues: list[dict] = []
    ctx = run_check(None, sb, reg, lines, issues, limits, default_strategy)
    for reason in not_run:
        issues.append(note("CONTRACT-NOT-RUN", "preflight", reason))
    state = contract_state(issues, not_run)
    return emit(state, check_summary(issues), facts_of(ctx), issues, as_json, gate_status, sb_path)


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
        usage = (f"usage: {command} --storyboard storyboard.json [--engine comfyui|tela] "
                 "[--render-strategy single_pass|windowed_long_video] [--gate-status PATH] [--json]")
        if paths["composition"] is not None:
            print("dance-composition.json 已退役；请用 --storyboard 提供 storyboard/v2 分镜")
            return 2
        if paths["storyboard"] is None:
            print(usage)
            return 2
        if failed:
            for problem in failed:
                print(f"ERROR [{problem['code']}] {problem['where']}: {problem['message']}")
            target = paths["storyboard"]
            if command == "contract":
                print("目录未通过溯源校验：合同无法解析引用，状态为 CONTRACT_NOT_RUN")
                return emit("CONTRACT_NOT_RUN",
                            [{"check_id": "catalogs", "status": "FAIL", "detail": f"{len(failed)} provenance error(s)"}],
                            [], failed, as_json, gate_status, target)
            print("目录未通过溯源校验：先运行 build_catalogs.py 与 check_composition.py catalogs")
            return 2
        engine = engine_arg or engine_limits.infer_engine(paths["storyboard"])
        fn = cmd_contract if command == "contract" else cmd_check
        return fn(paths, as_json, Registry(entries), lines, gate_status,
                  engine_limits.limits_for(engine), strategy_arg)
    print(f"unknown command {command!r}\n{__doc__}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
