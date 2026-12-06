#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic checker of the dance quality system (wired into dance-director G5).

Three commands:

  catalogs   prove every catalog id against the motion library: the anchor must be
             exactly one library heading, the quote must occur verbatim in that
             section, a 原编号 id must literally exist in the library and an
             索引别名 must not collide with any library numbering.
  find       look ids up (kind, library line, name) before writing a composition.
  check      run the compliance gates on a composition, optionally with its
             storyboard and score, then print richness metrics.

The checker only verifies what a machine can verify: ids, permission level, the
ten-element expansion, time windows, state hand-offs, shot coverage and the
arithmetic of the score. Judgements (artistry, effective variety, musical feel)
belong to the independent reviewer, who must cite ids this checker can resolve.
See evaluation/*.md for the rubrics.

Usage:
  python check_composition.py catalogs [--library PATH] [--json]
  python check_composition.py find 关键词... [--catalog motion] [--limit N]
  python check_composition.py check <composition.json> [--storyboard PATH] [--score PATH]
                                  [--library PATH] [--json]

Exit codes: 0 = no errors (warnings allowed), 1 = compliance errors, 2 = usage or unreadable input.
"""
from __future__ import annotations

import itertools
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
DEFAULT_LIBRARY = REPO_ROOT / "references" / "source-library" / "dance-motion-chain-h3-Rev1.14.md"
CATALOG_DIR = HERE / "catalogs"

CATALOGS = ("motion-catalog.md", "motion-catalog.k.md", "hero-catalog.md", "camera-catalog.md",
            "shot-catalog.md", "transition-catalog.md", "routine-catalog.md")
# 文件 → 逻辑目录名：K 章动作链独立成文件（体量大），逻辑上仍属动作链库
LOGICAL_CATALOG = {"motion-catalog.k.md": "motion-catalog.md"}
PROVENANCE_NAME = "provenance.json"
ORIGINAL = "原编号"
ALIAS = "索引别名"
LAYERS = ("MOTION", "CAMERA", "SHOT", "TRANSITION", "ROUTINE", "HERO")

# 0 章规则 6「动作链十要素标准」：键名 -> 库内名称。展开必须十项齐全。
TEN = {"state": "动作状态", "force_source": "受力来源", "entry_path": "进入路径",
       "beat_dynamics": "逐拍动力变化", "technical_peak": "技术峰值", "inertia": "惯性延续",
       "recovery_order": "回收顺序", "body_costume_physics": "身体/服装物理",
       "camera_geometry": "镜头几何", "music_trigger": "音乐触发"}
CORE_FIELDS = ("force_source", "entry_path", "technical_peak")  # L1 不得改动：这是链的核心机制
SCALAR_FIELDS = ("range", "speed", "amplitude", "direction", "facing")
ADAPT_FIELDS = tuple(TEN) + ("state.in", "state.out") + SCALAR_FIELDS
PERMISSIONS = ("L0", "L1", "L2")
ROLES = ("main", "link", "floor", "hero")
MOVE_TYPES = ("旋转", "跳跃", "地板", "走位", "上肢", "躯干", "头颈", "造型定格")
BODY_GROUPS = {"上肢": ("肩", "臂", "肘", "腕", "手"), "头颈": ("头", "颈"),
               "躯干": ("胸", "腰", "胯", "脊柱"), "下肢": ("膝", "踝", "足")}
BODY_PARTS = tuple(part for parts in BODY_GROUPS.values() for part in parts)
LEVELS = ("stand", "kneel", "floor")          # E4 高度层：立 / 跪 / 地面
DYNAMICS = ("still", "slow", "medium", "fast", "accent")
ARC = ("建立", "发展", "扩展", "高光", "呼吸", "收束")  # 拼舞模板第 1 步：选弧线
FAMILIES = ("AIR", "TURN", "FLIP", "LINE", "ACCENT")   # G1 五大技术族
GRADES = ("A", "B", "C", "S")                          # G0 H3 实现度分级
SIZES = ("extreme_wide", "wide", "full", "medium", "medium_close", "close_up", "extreme_close_up", "macro", "insert")
ROUTINE_ROLES = ("method", "structure_model", "discipline")
SEGMENT_SECONDS_MAX = 15.0      # H3 单段上限
MIN_WINDOW_CHAIN = 0.6          # 0 章规则 9 容量表：0.6-1.2s 才装得下一条完整短链
MIN_WINDOW_CUSTOM = 0.3
HERO_LOCK_WINDOW = (0.2, 0.4)   # G3 实例 0.22-0.35s（重拍锁定 0.3s）
HERO_COUNT_FULL = (2, 4)        # G5：每支舞 2-4 处
HERO_NON_SELECTABLE = ("G0", "G1", "G2", "G3", "G5")  # 分级 / 写法纪律，不是可跳的 Hero
MID_ACTION_CUTS = ("TR-MATCH-ACTION", "TR-ROTATION-PHASE")  # 0 章规则 5：切在动作中必须 match-on-action
SCENE_RESET_CUTS = ("TR-STEP-IN-SWAP", "TR-WALK-AWAY", "TR-WHITE-FLASH", "TR-FADE-IN-FRAME", "TR-FLASH-BURST")
SHORT_SHOT_EXEMPT = ("TR-DETAIL-RELAY", "TR-SOLO-BREATH", "TR-FLASH-BURST")
TOP_DOWN = ("I.7", "I.8", "I.9", "I.10")  # E1 第 10 条 / E6 第 6 条：舞技镜头全部平视或仰拍
ORBIT = "CAM-E7-04"                       # E6 第 10 条：orbit 环绕只在旋转镜头用
DENSITY = (("慢板古风", 1.0, 2.0), ("快板古风", 4.0, 6.0), ("宅舞", 2.0, 3.0))  # 0 章规则 3：每 8 拍动链数实测基准
DIMENSIONS = {"source_integrity": 15, "choreography_richness": 20, "music_fit": 10, "camera_design": 15,
              "storyboard_editing": 15, "visual_richness": 10, "artistry": 10, "h3_executability": 5}
DIMENSION_LABELS = {"source_integrity": "动作来源与组合完整性", "choreography_richness": "编舞丰富度",
                    "music_fit": "音乐契合度", "camera_design": "运镜设计", "storyboard_editing": "分镜与剪辑设计",
                    "visual_richness": "视觉丰富度", "artistry": "艺术表现力", "h3_executability": "H3 可执行性"}
ARTISTRY_PARTS = ("visual_theme", "emotional_development", "motion_motivation", "visual_memory_point")
# 每个维度的证据应落在哪一层
EVIDENCE_LAYER = {"source_integrity": ("motion", "segment"), "choreography_richness": ("motion", "segment"),
                  "music_fit": ("motion", "segment", "shot"), "camera_design": ("shot",),
                  "storyboard_editing": ("shot",), "h3_executability": ("shot",),
                  "visual_richness": ("motion", "segment", "shot"), "artistry": ("motion", "segment", "shot")}
BANDS = ((90, "电影级设计目标"), (80, "可进入生成"), (70, "需要修改"), (60, "需要重新设计"), (0, "不予通过"))
DECISIONS = ((90, "approve"), (80, "approve"), (70, "repair"), (60, "redesign"), (0, "reject"))

ARCHIVE_ID = re.compile(r"^D\d{3}-A\d+[a-z]?$")
HEADING = re.compile(r"^(#{1,6}) (.+?)\s*$")
VIEWPOINT = re.compile(r"^I\.(\d+)$")
ROTATION_TITLE = re.compile(r"转|旋|翻身|[Ss]pin|[Pp]irouette|[Tt]wist")
JUMP_TITLE = re.compile(r"跳|跃|腾空|[Jj]ump|[Ll]eap|[Jj]et[eé]")
TITLE_TAGS = ((ROTATION_TITLE, "旋转"), (JUMP_TITLE, "跳跃"),
              (re.compile(r"跪|坐|卧|躺|地板|[Ff]loor"), "地板"),
              (re.compile(r"走|行进|圆场|垫步|位移|跑|[Tt]ravel|[Ww]alk"), "走位"))
# Naming an effect instead of defining its physical conditions (I.25 / E6 附). Azimuth of the
# camera position ("正前方偏右约 40 度", as I.12 itself is written) is allowed; tilt degrees are not.
ANGLE_WORDS = re.compile(
    r"(?i)\b(low[- ]angle|high[- ]angle|eye[- ]level|dutch[- ]angle|bird'?s[- ]eye|worm'?s[- ]eye|"
    r"top[- ]down|extreme low|extreme high)\b"
    r"|低角度|高角度|仰拍|俯拍|鸟瞰|虫眼|荷兰角"
    r"|(?:仰|俯|倾|tilt)[^，。；,.;]{0,8}?\d+(?:\.\d+)?\s*(?:°|度|degrees?)"
    r"|\d+(?:\.\d+)?\s*(?:°|度)\s*(?:仰|俯|倾)")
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


def warning(code: str, where: str, message: str) -> dict:
    return {"level": "WARN", "code": code, "where": where, "message": message}


def longest_run(items: list) -> int:
    return max((len(list(group)) for _key, group in itertools.groupby(items)), default=0)


def band_of(total: float) -> str:
    return next(label for threshold, label in BANDS if total >= threshold)


def decision_of(total: float, compliance_passed: bool) -> str:
    if not compliance_passed:
        return "reject"
    return next(name for threshold, name in DECISIONS if total >= threshold)


def state_text(motion: dict, side: str) -> str | None:
    value = as_dict(motion.get("expansion")).get("state")
    value = as_dict(value).get(side)
    return value.strip() if isinstance(value, str) and value.strip() else None


# ---------------------------------------------------------------- library + catalogs

def load_library(path: Path) -> list[str]:
    text = path.read_bytes().decode("utf-8")
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def headings(lines: list[str]) -> list[tuple[int, int, str]]:
    return [(len(m.group(1)), i, m.group(2)) for i, line in enumerate(lines) if (m := HEADING.match(line))]


def section(lines: list[str], anchor: str) -> tuple[int, str] | None:
    """(0-based heading line, body) of the single section with this exact heading."""
    hits = [i for _lvl, i, text in headings(lines) if text == anchor]
    if len(hits) != 1:
        return None
    start = hits[0]
    following = [i for _lvl, i, _text in headings(lines) if i > start]
    end = following[0] if following else len(lines)
    return start, "\n".join(lines[start + 1:end])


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
        if re.fullmatch(r"[ABCD]\d+", head) or re.fullmatch(r"K\d+", head):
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


def chain_beats(title: str) -> tuple[float, float] | None:
    """'…(4-8拍|…)' -> (4, 8); '…(8拍|…)' -> (8, 8)."""
    m = re.search(r"(\d+(?:\.\d+)?)(?:\s*-\s*(\d+(?:\.\d+)?))?\s?拍", title)
    if not m:
        return None
    return float(m.group(1)), float(m.group(2) or m.group(1))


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
            if kind == ALIAS and has_token(whole, rid):
                problems.append(error("CAT-ALIAS-COLLISION", where, f"索引别名 {rid!r} 与库内已有编号重合"))
            counts[kind] += 1
            entries[rid] = {"id": rid, "kind": kind, "catalog": LOGICAL_CATALOG.get(name, name), "where": where,
                            "name": title, "anchor": anchor, "quote": quote,
                            "line": found[0] + 1 if found else None,
                            "beats": chain_beats(title),
                            "rotation": bool(ROTATION_TITLE.search(title)), "jump": bool(JUMP_TITLE.search(title))}
        footer = re.search(r"^共 (\d+) 条（原编号 (\d+)，索引别名 (\d+)）。", text, flags=re.M)
        tally = (len(rows), sum(1 for _n, c in rows if len(c) == 4 and c[1] == ORIGINAL),
                 sum(1 for _n, c in rows if len(c) == 4 and c[1] == ALIAS))
        if rows and (footer is None or tuple(int(x) for x in footer.groups()) != tally):
            problems.append(warning("CAT-FOOTER", name, "目录末行的条数统计与实际行数不符"))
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
        self.storyboarded: set[str] = set()
        self.shots: dict[str, list[dict]] = {}
        self.beat_verified: bool | None = None
        self.style = ""
        self.bpm: float | None = None
        self.phrase = 0.0
        self.offset = 0.0

    def ref_kind(self, ref) -> str | None:
        if not isinstance(ref, str):
            return None
        if ref == "work":
            return "work"
        if ref in self.motions:
            return "motion"
        if ref in self.segments:
            return "segment"
        if ref in self.sections:
            return "section"
        if ref in self.routines:
            return "routine"
        if any(shot["id"] == ref for shots in self.shots.values() for shot in shots):
            return "shot"
        return None


def check_composition(comp, reg: Registry, lines: list[str], issues: list[dict]) -> Checked:
    ctx = Checked()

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
        if not filled(work.get(key), 4):
            issues.append(error("LAYER-MISSING", f"work.{key}", f"三层结构必须明写{label}（0 章规则 1：持续层 + 动链层 + 微表情层）"))
    ctx.style = work.get("style") if isinstance(work.get("style"), str) else ""
    music = as_dict(work.get("music"))
    ctx.phrase = number(music.get("beats_per_phrase")) or 0.0
    ctx.offset = number(music.get("first_beat_offset")) or 0.0
    ctx.beat_verified = music.get("beat_verified") if isinstance(music.get("beat_verified"), bool) else None

    perm = as_dict(comp.get("permission"))
    if perm.get("level") in PERMISSIONS:
        ctx.level = perm["level"]
    else:
        issues.append(error("PERM-LEVEL", "permission.level", "权限级别必须是 L0 / L1 / L2；缺省按最严的 L0 处理"))
    auth = as_dict(perm.get("authorization"))
    if ctx.level == "L2" and not (auth.get("granted") is True and auth.get("by") == "user" and filled(auth.get("note"), 4)):
        issues.append(error("L2-NO-AUTH", "permission", "L2 自由创作必须有用户的明确授权记录：authorization{granted: true, by: 'user', note}"))

    floor = as_dict(comp.get("floor_layer"))
    floor_chains: set[str] = set()
    if floor:
        if not filled(floor.get("reason"), 6):
            issues.append(error("FLOOR-REASON", "floor_layer", "声明底层重复层必须写 reason"))
        floor_chains = {c for c in as_list(floor.get("chains")) if isinstance(c, str)}

    routines = as_list(comp.get("routines"))
    if ctx.scope == "full" and not routines:
        issues.append(error("ROUTINE-MISSING", "routines", "完整舞蹈必须有组合方案编号（routines[] 不能为空）"))
    for raw in routines:
        routine = as_dict(raw)
        rid = routine.get("routine_id")
        where = f"routines[{rid!r}]"
        if reg.get(rid, "routine-catalog.md") is None:
            issues.append(error("ROUTINE-UNKNOWN", where, f"组合方案编号 {rid!r} 不在 routine-catalog；库里没有的方案写入 gaps[]，不得发明"))
        if routine.get("role") not in ROUTINE_ROLES:
            issues.append(error("ROUTINE-ROLE", where, "role 必须是 method / structure_model / discipline"))
        if not filled(routine.get("how_applied"), 6):
            issues.append(error("ROUTINE-APPLIED", where, "必须写 how_applied：这个组合方案怎样用在这支舞上"))
        if isinstance(rid, str):
            ctx.routines.add(rid)

    for raw in as_list(comp.get("gaps")):
        gap = as_dict(raw)
        if gap.get("layer") not in LAYERS or not filled(gap.get("need"), 2) or not filled(gap.get("workaround"), 2):
            issues.append(error("GAP-FORM", "gaps[]", "缺口登记必须写 layer（MOTION/CAMERA/SHOT/TRANSITION/ROUTINE/HERO）、need、workaround"))
        else:
            ctx.gaps.add(gap["layer"])

    seen_chains: dict[str, str] = {}
    ordered: list[dict] = []
    total_seconds = 0.0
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
        if seconds is None or not 0 < seconds <= SEGMENT_SECONDS_MAX:
            issues.append(error("SEG-SECONDS", sid, f"seconds 必须在 (0, {SEGMENT_SECONDS_MAX:g}] 内，实际 {seg.get('seconds')!r}"))
            seconds = seconds or 0.0
        entry_mode = seg.get("entry", "continue")
        if entry_mode not in ("continue", "reset"):
            issues.append(error("SEG-ENTRY", sid, "entry 必须是 continue（承接上一段状态）或 reset（新场景新姿势）"))
            entry_mode = "continue"
        if entry_mode == "reset" and not filled(seg.get("reset_reason"), 6):
            issues.append(error("SEG-RESET-REASON", sid, "entry=reset 必须写 reset_reason"))
        record = {"id": sid, "seconds": seconds, "entry": entry_mode, "motions": [], "holds": []}
        ctx.segments[sid] = record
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

            # ---- id: every motion is a library chain, never an invented number
            custom = motion.get("custom")
            chain = motion.get("chain")
            entry = None
            if custom is not None:
                custom = as_dict(custom)
                if ctx.level != "L2":
                    issues.append(error("CUSTOM-NOT-ALLOWED", where, f"L{ctx.level} 不允许自创动作；L2 需用户明确授权"))
                if not filled(custom.get("name"), 2) or not filled(custom.get("reason"), 6):
                    issues.append(error("CUSTOM-FORM", where, "自创动作必须写 custom.name 与 custom.reason"))
                if chain:
                    issues.append(error("CUSTOM-CHAIN", where, "自创动作不得再填 chain 编号"))
            elif not isinstance(chain, str) or not chain:
                issues.append(error("CHAIN-MISSING", where, "每个动作必须有动链编号 chain"))
            elif ARCHIVE_ID.match(chain):
                issues.append(error("CHAIN-ARCHIVE-ID", where, f"{chain} 是整片档案内的动作号，包内不可检索（0 章规则 10）；请改用 motion-catalog 的动链编号"))
            else:
                entry = reg.get(chain)
                if entry is None:
                    issues.append(error("CHAIN-UNKNOWN", where, f"动链编号 {chain!r} 不在 motion-catalog——不得发明编号，库里没有的写入 gaps[]"))
                elif entry["catalog"] != "motion-catalog.md" or entry["kind"] != ORIGINAL:
                    issues.append(error("CHAIN-NOT-ORIGINAL", where,
                                        f"{chain} 是{entry['catalog']}里的{entry['kind']}，不是可展开的动链；动链必须用库的原编号，如 C8"))
                    entry = None
            if role == "floor":
                if entry is None or chain not in floor_chains:
                    issues.append(error("FLOOR-UNDECLARED", where, "role=floor 的底层重复动作必须在 floor_layer.chains 里声明并写 reason"))
            elif entry is not None:
                if chain in seen_chains:
                    issues.append(error("CHAIN-REPEAT", where, f"动链 {chain} 已在 {seen_chains[chain]} 使用过；全片动链不得重复"))
                else:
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
                if len(quote) < 6 or found is None or quote not in found[1]:
                    issues.append(error("SOURCE-QUOTE", where, f"entry_quote 必须是 {chain} 条目里的逐字引句（至少 6 字）"))

            # ---- ten elements, fully expanded
            expansion = as_dict(motion.get("expansion"))
            for key in TEN:
                if key == "state":
                    for side in ("in", "out"):
                        if not state_text({"expansion": expansion}, side):
                            issues.append(error("EXPANSION-MISSING", f"{where}/expansion.state.{side}", "十要素①动作状态：入态与出态都要写"))
                elif not filled(expansion.get(key), 8):
                    issues.append(error("EXPANSION-THIN", f"{where}/expansion.{key}",
                                        f"十要素「{TEN[key]}」缺失或不足 8 字——只写编号或形容词不算展开（0 章规则 6）"))

            # ---- structured tags behind the richness metrics
            tags = as_dict(motion.get("tags"))
            raw_types = as_list(tags.get("move_types"))
            types = [t for t in raw_types if t in MOVE_TYPES]
            if not raw_types or len(types) != len(raw_types):
                issues.append(error("TAGS-TYPES", f"{where}/tags.move_types", f"move_types 至少一项，取自 {' / '.join(MOVE_TYPES)}"))
            raw_parts = as_list(tags.get("body_parts"))
            parts = [p for p in raw_parts if p in BODY_PARTS]
            if not raw_parts or len(parts) != len(raw_parts):
                issues.append(error("TAGS-PARTS", f"{where}/tags.body_parts", f"body_parts 至少一项，取自 {' / '.join(BODY_PARTS)}"))
            if tags.get("level") not in LEVELS:
                issues.append(error("TAGS-LEVEL", f"{where}/tags.level", f"level 必须是 {' / '.join(LEVELS)}（立 / 跪 / 地面）"))
            if tags.get("dynamics") not in DYNAMICS:
                issues.append(error("TAGS-DYNAMICS", f"{where}/tags.dynamics", f"dynamics 必须是 {' / '.join(DYNAMICS)}"))

            # ---- permission level
            for raw_adaptation in as_list(motion.get("adaptations")):
                adaptation = as_dict(raw_adaptation)
                field = adaptation.get("field")
                if field not in ADAPT_FIELDS or any(not filled(adaptation.get(k), 2) for k in ("from", "to", "reason")):
                    issues.append(error("ADAPTATION-FORM", f"{where}/adaptations[]",
                                        "每项改编必须写 field（十要素或 range/speed/amplitude/direction/facing）、from、to、reason"))
                if ctx.level == "L0":
                    issues.append(error("L0-ADAPTATION", where, "L0 严格组合不允许任何改编；确需改编先取得用户授权升到 L1"))
                elif ctx.level == "L1" and field in CORE_FIELDS:
                    issues.append(error("L1-CORE", f"{where}/adaptations[{field!r}]", "L1 受控改编不得改动核心机制：受力来源 / 进入路径 / 技术峰值"))

            text = json.dumps(expansion, ensure_ascii=False)
            if entry is not None:
                for pattern, label in TITLE_TAGS:
                    if pattern.search(entry["name"]) and label not in types:
                        issues.append(warning("TAG-TITLE", where, f"{chain} 标题含「{label}」类动作，move_types 未标注"))
                if entry["rotation"]:
                    ctx.rotations.append(where)
                    if not re.search("轴|角动量|支撑脚|轴心", text):
                        issues.append(warning("ROT-AXIS", where, f"{chain} 含旋转：十要素须补轴线与角动量（0 章规则 6）"))
                if entry["jump"] and not re.search("蹬|落地", text):
                    issues.append(warning("JUMP-ABSORB", where, f"{chain} 含跳跃：十要素须补起跳蹬地与落地吸收（0 章规则 6）"))

            # ---- Hero: music peak + visual purpose + lock
            hero_raw = motion.get("hero")
            if role == "hero" and hero_raw is None:
                issues.append(error("HERO-MISSING", where, "role=hero 的动作必须带 hero 块（hero_id / family / music_peak / visual_purpose / feasibility / lock）"))
            if hero_raw is not None:
                hero = as_dict(hero_raw)
                hwhere = f"{where}/hero"
                if role != "hero":
                    issues.append(error("HERO-ROLE", hwhere, "带 hero 块的动作 role 必须是 hero"))
                hid = hero.get("hero_id")
                target = reg.get(hid)
                selectable = target is not None and (
                    (target["catalog"] == "hero-catalog.md" and hid not in HERO_NON_SELECTABLE
                     and not hid.startswith(("HERO-G3-", "HERO-G5-")))
                    or (target["catalog"] == "motion-catalog.md" and target["kind"] == ORIGINAL and hid == chain))
                if not selectable:
                    issues.append(error("HERO-ID", hwhere, f"hero_id {hid!r} 不可选用：须是 HERO-01…08 模板、HERO-G2-xx 选型项、HERO-CHAIN-xx 或本动作的动链编号；"
                                                          "G0–G3、G5 与 HERO-G3/G5 是分级与写法纪律"))
                elif entry is not None and hid != chain and target["anchor"] != entry["anchor"]:
                    issues.append(error("HERO-MISMATCH", hwhere, f"hero_id {hid!r} 指向的是另一条动链，与本动作的 {chain} 不一致"))
                if hero.get("family") not in FAMILIES:
                    issues.append(error("HERO-FAMILY", hwhere, f"family 必须是 G1 五大技术族之一：{' / '.join(FAMILIES)}"))
                if hero.get("feasibility") not in GRADES:
                    issues.append(error("HERO-GRADE", hwhere, f"feasibility 必须是 G0 实现度分级 A / B / C / S，实际 {hero.get('feasibility')!r}"))
                template = hero.get("template")
                if template is not None and not (isinstance(template, str) and re.fullmatch(r"HERO-0[1-8]", template) and reg.get(template, "hero-catalog.md")):
                    issues.append(error("HERO-TEMPLATE", hwhere, f"template 必须是 G4 的 HERO-01…08，实际 {template!r}"))
                peak = as_dict(hero.get("music_peak"))
                peak_time = number(peak.get("time"))
                if peak_time is None or not span[0] <= peak_time <= span[1] or not filled(peak.get("event"), 4):
                    issues.append(error("HERO-PEAK", f"{hwhere}/music_peak", "Hero 必须有音乐峰值：time 落在本动作 range 内，event 写清是哪个重拍"))
                if not filled(hero.get("visual_purpose"), 6):
                    issues.append(error("HERO-PURPOSE", f"{hwhere}/visual_purpose", "Hero 必须写视觉目的：这个高光让观众看到什么"))
                lock = pair(hero.get("lock"))
                if lock is None or lock[0] < span[0] or lock[1] > span[1]:
                    issues.append(error("HERO-LOCK", f"{hwhere}/lock", "Hero 必须有 lock[起, 止] 且落在动作 range 内（G3：重拍锁定）"))
                elif not HERO_LOCK_WINDOW[0] <= lock[1] - lock[0] <= HERO_LOCK_WINDOW[1]:
                    issues.append(warning("HERO-LOCK-WINDOW", f"{hwhere}/lock", f"Hero Lock {lock[1] - lock[0]:.2f}s；G3 实例为 0.22-0.35s（重拍锁定 0.3s）"))
                if hero.get("feasibility") in ("C", "S") or hero.get("family") == "FLIP":
                    issues.append(warning("HERO-HIGH-RISK", hwhere, f"{hero.get('feasibility')} 级 / {hero.get('family')} 族真实性风险最高（G0 / G5），偶像团舞与汉服项目默认禁用，评审须单独说明"))
                ctx.heroes.append(mid)

            # ---- time window capacity (0 章规则 9)
            duration = span[1] - span[0]
            if duration < (MIN_WINDOW_CUSTOM if custom else MIN_WINDOW_CHAIN):
                issues.append(error("WINDOW-TOO-SHORT", where, f"{duration:.2f}s 装不下一条完整动链（0 章规则 9：0.3-0.6s 只够一个短促重拍）"))
            if entry and entry["beats"] and ctx.bpm:
                beats_min, beats_max = entry["beats"]
                beat = 60.0 / ctx.bpm
                if duration < beats_min * beat - 0.01:
                    issues.append(error("WINDOW-OVERLOAD", where,
                                        f"{chain} 标题 {beats_min:g} 拍，在 {ctx.bpm:g} BPM 下至少 {beats_min * beat:.2f}s，实际 {duration:.2f}s——时间决定动作容量，不要硬塞"))
                elif duration > beats_max * beat + beat + 0.01:
                    issues.append(warning("WINDOW-STRETCHED", where, f"{chain} 最多 {beats_max:g} 拍（约 {beats_max * beat:.2f}s），实际 {duration:.2f}s——小心原地重复或拖延"))

            return {"id": mid, "seg": sid, "start": span[0], "end": span[1], "role": role, "chain": chain, "expansion": expansion,
                    "types": types, "parts": parts, "level": tags.get("level"), "dynamics": tags.get("dynamics"),
                    "rotation": "旋转" in types or bool(entry and entry["rotation"])}

        for raw_motion in as_list(seg.get("motions")):
            motion = check_motion(raw_motion)
            if motion:
                record["motions"].append(motion)
                ctx.motions[motion["id"]] = motion
        record["motions"].sort(key=lambda m: m["start"])
        for previous, following in zip(record["motions"], record["motions"][1:]):
            if following["start"] < previous["end"] - 1e-6:
                issues.append(error("MOTION-OVERLAP", f"{sid}/{following['id']}", f"与 {previous['id']}（止于 {previous['end']:g}s）时间上重叠"))
        if not record["motions"]:
            issues.append(error("SEG-EMPTY", sid, "段里没有任何动作"))

        # ---- stillness is designed, never accidental (0 章规则 4)
        for raw_hold in as_list(seg.get("holds")):
            hold = as_dict(raw_hold)
            hid = hold.get("id") if isinstance(hold.get("id"), str) else "H??"
            span = pair(hold.get("range"))
            if span is None or span[0] < 0 or span[1] > seconds + 1e-6:
                issues.append(error("HOLD-RANGE", f"{sid}/{hid}", f"range 必须是 [起, 止] 且落在段落 [0, {seconds:g}] 内"))
                continue
            pose = hold.get("pose").strip() if isinstance(hold.get("pose"), str) else ""
            if len(pose) < 4:
                issues.append(error("HOLD-POSE", f"{sid}/{hid}", "静止必须明写：hold 要写 pose（定在哪个姿势上）"))
            for item in [*record["motions"], *record["holds"]]:
                if span[0] < item["end"] - 1e-6 and item["start"] < span[1] - 1e-6:
                    issues.append(error("HOLD-OVERLAP", f"{sid}/{hid}", f"静止 [{span[0]:g}, {span[1]:g}] 与 {item['id']} 重叠；动作内部的定格写在该动作的十要素里"))
                    break
            record["holds"].append({"id": hid, "start": span[0], "end": span[1], "pose": pose})
        timeline = sorted([*record["motions"], *record["holds"]], key=lambda item: item["start"])
        for before, after in zip(timeline, timeline[1:]):
            before_state = state_text(before, "out") if "expansion" in before else before["pose"]
            after_state = state_text(after, "in") if "expansion" in after else after["pose"]
            if before_state and after_state and before_state != after_state:
                issues.append(error("STATE-BREAK", f"{sid}/{after['id']}",
                                    f"{before['id']} 的出态 / 姿势 ≠ {after['id']} 的入态 / 姿势（同一时刻只能有一个状态描述）"))
            if after["start"] - before["end"] > 0.05:
                issues.append(warning("GAP-UNCOVERED", sid, f"{before['end']:.2f}–{after['start']:.2f}s 既没有动作也没有静止声明：所有动作须有编号，静止必须明写"))
        ordered.extend(record["motions"])

        if ctx.bpm and record["motions"]:
            per_phrase = len(record["motions"]) / (seconds * ctx.bpm / 60.0) * 8.0
            record["chains_per_8"] = per_phrase
            baseline = next(((lo, hi, name) for name, lo, hi in DENSITY if name in ctx.style), None)
            if baseline and not baseline[0] - 1e-9 <= per_phrase <= baseline[1] + 1e-9:
                issues.append(warning("DENSITY", sid, f"每 8 拍 {per_phrase:.1f} 条动链，{baseline[2]}的实测基准是 {baseline[0]:g}-{baseline[1]:g}（0 章规则 3）"))

    declared = number(work.get("duration_seconds"))
    if declared is None or abs(declared - total_seconds) > 0.01:
        issues.append(error("WORK-DURATION", "work.duration_seconds", f"应为各段 seconds 之和 {total_seconds:g}，实际 {work.get('duration_seconds')!r}"))

    # ---- hand-off across segment borders (0 章规则 2)
    for before, after in zip(ordered, ordered[1:]):
        if after["seg"] != before["seg"] and ctx.segments[after["seg"]]["entry"] == "reset":
            continue
        out, into = state_text(before, "out"), state_text(after, "in")
        if out and into and out != into:
            issues.append(error("STATE-BREAK", f"{after['seg']}/{after['id']}",
                                f"{before['id']} 的出态 ≠ {after['id']} 的入态（上一链的出态 = 下一链的入态）\n"
                                f"      出态：{out[:44]}\n      入态：{into[:44]}"))

    sections = as_list(comp.get("sections"))
    if ctx.scope == "full" and not sections:
        issues.append(error("SECTION-MISSING", "sections", "完整舞蹈必须按拼舞弧线分节：sections[]"))
    last_index, highlights, covered = -1, 0, []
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
        role = part.get("role")
        if role not in ARC:
            issues.append(error("SECTION-ROLE", cid, f"role 必须取自拼舞弧线：{' → '.join(ARC)}"))
        else:
            index = ARC.index(role)
            if index < last_index:
                issues.append(error("SECTION-ORDER", cid, f"{role} 出现在 {ARC[last_index]} 之后；弧线只能向前：{' → '.join(ARC)}"))
            last_index = max(last_index, index)
            highlights += role == "高光"
        for sid in as_list(part.get("segment_ids")):
            if sid in ctx.segments:
                covered.append(sid)
            else:
                issues.append(error("SECTION-SEGMENT", cid, f"引用了不存在的段 {sid!r}"))
    if highlights > 1:
        issues.append(error("SECTION-HIGHLIGHT", "sections", "全片唯一高潮：高光节只能有一个"))
    for sid in ctx.segments:
        if sid not in covered:
            issues.append(error("SECTION-COVERAGE", sid, "这一段没有归入任何 section" if sections else "没有 sections，段落无弧线归属"))
        elif covered.count(sid) > 1:
            issues.append(error("SECTION-COVERAGE", sid, "这一段被归入了多个 section"))

    if ctx.scope == "full" and not HERO_COUNT_FULL[0] <= len(ctx.heroes) <= HERO_COUNT_FULL[1]:
        issues.append(warning("HERO-COUNT", "work", f"Hero 共 {len(ctx.heroes)} 处；G5：每支舞 2-4 处，分布在 30% / 50% / 70% / 90% 进度，绝不为「更多」而加"))
    if len(ctx.rotations) > 2:
        issues.append(warning("ROTATION-BUDGET", "work", f"标题含旋转的动链 {len(ctx.rotations)} 条（{'、'.join(ctx.rotations)}）；库规则 4：整支舞旋转 ≤2 次，请人工确认"))
    return ctx


# ---------------------------------------------------------------- storyboard

def check_storyboard(sb, reg: Registry, issues: list[dict], ctx: Checked) -> None:
    if not isinstance(sb, dict):
        issues.append(error("SB-SCHEMA", "$", "分镜必须是 JSON 对象"))
        return
    if sb.get("schema") != "storyboard/v1":
        issues.append(error("SB-SCHEMA", "$", "schema 必须是 storyboard/v1"))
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
        if len(shots) == 1 and not filled(part.get("single_take_reason"), 8):
            issues.append(error("SB-SINGLE-TAKE-REASON", where_seg, "这一段只有一个镜头（长镜头）：必须写 single_take_reason 说明艺术理由"))
        opening = min([*seg["motions"], *seg["holds"]], key=lambda item: item["start"])
        motion_ids = {m["id"] for m in seg["motions"]}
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
            camera = as_dict(shot.get("camera"))
            transition = shot.get("transition_in")
            if transition is not None and reg.get(transition, "transition-catalog.md") is None:
                known = reg.get(transition)
                if known:
                    issues.append(error("SB-TRANSITION-KIND", where, f"{transition} 属于 {known['catalog']}，不是转场编号（须用 transition-catalog 的 TR-*）"))
                else:
                    issues.append(error("SB-TRANSITION-UNKNOWN", where, f"转场编号 {transition!r} 不在 transition-catalog；库里没有的写入 gaps[]，不得发明"))
            if first_of_work:
                if transition is not None and transition != "TR-FADE-IN-FRAME":
                    issues.append(error("SB-FIRST-TRANSITION", where, "全片第一个镜头没有入点转场：transition_in 应为 null（或 TR-FADE-IN-FRAME 黑场淡入）"))
            elif transition is None:
                issues.append(error("SB-TRANSITION-MISSING", where, "缺入点转场编号：除全片第一镜外，每个镜头都要有 TR-* 编号"))
            first_of_work = False
            if transition is not None and not filled(shot.get("transition_note"), 6):
                issues.append(error("SB-TRANSITION-NOTE", where, "有入点转场就必须写 transition_note（与上一镜怎样衔接）"))
            shot_id = shot.get("shot_id")
            if shot_id is None:
                if "SHOT" not in ctx.gaps:
                    issues.append(error("SB-SHOT-UNKNOWN", where, "shot_id 不能为空；库里没有合适的构图组件时，先在编排方案 gaps[] 登记缺口"))
            elif reg.get(shot_id, "shot-catalog.md") is None:
                issues.append(error("SB-SHOT-UNKNOWN", where, f"构图编号 {shot_id!r} 不在 shot-catalog；库里没有的写入 gaps[]，不得发明"))
            view = camera.get("viewpoint")
            view_entry = reg.get(view, "camera-catalog.md")
            view_match = VIEWPOINT.fullmatch(view) if isinstance(view, str) else None
            if view_entry is None or not view_match or not (1 <= int(view_match.group(1)) <= 21 or int(view_match.group(1)) in (24, 25)):
                issues.append(error("SB-VIEWPOINT", where, f"camera.viewpoint 必须是 I 章真实物理视角（I.1–I.21 / I.24–I.25；I.0/I.22/I.23 是锁编号），实际 {view!r}"))
            movement = camera.get("movement")
            trig_t = camera.get("trigger_time")
            trig_ref = camera.get("trigger_ref")
            if movement is not None:
                if reg.get(movement, "camera-catalog.md") is None:
                    issues.append(error("SB-CAMERA-UNKNOWN", where, f"运镜编号 {movement!r} 不在 camera-catalog；库里没有的写入 gaps[]，不得发明"))
                # Moving cameras must state WHEN and WHAT triggered them, on the
                # same segment-local absolute timeline as the dancer.
                if trig_t is None or not isinstance(trig_t, (int, float)):
                    issues.append(error("CAM-TRIGGER-TIME", where,
                                        "移动镜头必须有 trigger_time（段内绝对秒数），与动作共用同一时间线"))
                elif not float(shot.get("start", 0)) <= float(trig_t) <= float(shot.get("end", 0)):
                    issues.append(error("CAM-TRIGGER-RANGE", where,
                                        f"trigger_time={trig_t} 不在本镜头 [{shot.get('start')}, {shot.get('end')}] 内"))
                if not filled(trig_ref, 1):
                    issues.append(error("CAM-TRIGGER-REF", where,
                                        "移动镜头必须有 trigger_ref，指向本段实际动作/静止编号"))
                elif trig_ref not in motion_ids:
                    issues.append(error("CAM-TRIGGER-UNKNOWN", where,
                                        f"trigger_ref {trig_ref!r} 不在本段动作编号中"))
            else:
                # Fixed camera: no trigger, no path drift.
                if trig_t is not None or (isinstance(trig_ref, str) and trig_ref.strip()):
                    issues.append(warning("CAM-FIXED-TRIGGER", where,
                                          "固定机位不应声明运镜触发；如需触发请写明 movement 编号"))
                pth = str(camera.get("path") or "")
                if any(w in pth for w in ("环绕", "漂移", "orbit", "dolly", "推近", "后拉")):
                    issues.append(warning("CAM-FIXED-PATH", where,
                                          "movement=null 但 path 描述含运动；固定机位请写全程不动/locked"))
            for lock in as_list(camera.get("locks")):
                if reg.get(lock, "camera-catalog.md") is None:
                    issues.append(error("CAMERA-LOCK-UNKNOWN", where, f"防简化锁编号 {lock!r} 不在 camera-catalog"))
            if shot.get("size") not in SIZES:
                issues.append(error("SB-SIZE", where, f"size 必须是 {' / '.join(SIZES)}"))

            # ---- the delivery contract of every shot
            for key, label in (("music_event", "音乐事件"), ("motion_detail", "动作链执行细节"), ("subject", "画面主体"),
                               ("visual_goal", "视觉目标"), ("start_state", "起幅人物状态"),
                               ("end_state", "结束人物状态"), ("handoff_point", "下一镜交接点")):
                if not filled(shot.get(key), 4):
                    issues.append(error("SB-FIELD", where, f"缺 {key}（{label}）：每个镜头的交付契约必须写全"))
            refs = [r for r in as_list(shot.get("motion_refs")) if isinstance(r, str)]
            if not refs:
                issues.append(error("SB-MOTION-REF", where, "motion_refs 不能为空：镜头必须写明承载的动作编号"))
            for ref in refs:
                if ref not in motion_ids:
                    issues.append(error("SB-MOTION-UNKNOWN", where, f"引用了 {sid} 里不存在的动作 {ref!r}"))
            for key, label in (("position", "机位物理位置与高度"), ("geometry", "距离 / 光轴 / 空间关系"),
                               ("path", "运镜物理路径"), ("end_position", "画面终点")):
                if not filled(camera.get(key), 8):
                    issues.append(error("CAMERA-FIELD", f"{where}/camera.{key}", f"{label}缺失或不足 8 字——写产生效果的现实条件，不写效果名（I.25）"))
            prose = " ".join(camera.get(k) for k in ("position", "geometry", "path", "end_position") if isinstance(camera.get(k), str))
            if ANGLE_WORDS.search(prose):
                issues.append(warning("ANGLE-ADJECTIVE", where, "机位文字出现角度形容词或度数：应写成机位的物理位置、高度、距离与光轴（I.25 / E6 附 / CAM-E5-05）"))
            if movement is not None:
                trigger = number(camera.get("trigger_time"))
                ref = camera.get("trigger_ref")
                source = next((m for m in seg["motions"] if m["id"] == ref), None) or next((h for h in seg["holds"] if h["id"] == ref), None)
                if trigger is None or not start - 1e-6 <= trigger <= end + 1e-6:
                    issues.append(error("CAMERA-TRIGGER", f"{where}/camera", "有运镜就必须写 trigger_time，且落在镜头时间内——动作与运镜共用同一套时间码"))
                elif source is None or min(abs(trigger - source["start"]), abs(trigger - source["end"])) > 0.05:
                    issues.append(error("CAMERA-TRIGGER", f"{where}/camera",
                                        f"运镜起脚 {trigger:g}s 必须等于 trigger_ref（{ref if isinstance(ref, str) else '未填'}）的起点或止点——MOVEMENT TRIGGER 引用与动作链相同的时间码"))
            record = {"id": shid, "seg": sid, "start": start, "end": end, "shot": shot, "size": shot.get("size"),
                      "view": view if view_entry and view_match else None, "movement": movement,
                      "transition": transition if isinstance(transition, str) else None,
                      "refs": [m for m in seg["motions"] if m["id"] in refs]}
            kept.append(record)

            # ---- library rules that a machine can test
            if view in TOP_DOWN and not shot.get("concept_shot"):
                issues.append(warning("TOP-DOWN", where, f"用了俯拍视角 {view}：俯拍只给倒影 / 漂浮等概念镜头，舞技镜头全部平视或仰拍（E1 第 10 条 / E6 第 6 条）；确属概念镜头请标 concept_shot: true"))
            if movement == ORBIT and record["refs"] and not any(m["rotation"] for m in record["refs"]):
                issues.append(warning("ORBIT-NO-ROTATION", where, "orbit 环绕只用于旋转镜头（E6 第 10 条）；本镜承载的动作不含旋转"))
            if end - start < 1.5 and (record["transition"] is None or record["transition"] not in SHORT_SHOT_EXEMPT):
                issues.append(warning("SHOT-SHORT", where, f"镜头仅 {end - start:.2f}s：普通镜头每个景别停留 ≥1.5s 再换挡（E1 第 2 条）；只有细节插片 / solo 呼吸口 / 快闪可以更短"))
            if index == 0 and filled(shot.get("start_state"), 1):
                expected = state_text(opening, "in") if "expansion" in opening else (opening["pose"] or None)
                if expected and shot["start_state"].strip() != expected:
                    issues.append(error("SB-STATE-ENTRY", where, f"本段首镜的起幅状态应与 {opening['id']} 的入态 / 姿势逐字一致"))

            # ---- the cut into this shot
            if previous is not None:
                inside = [m for m in seg["motions"] if m["start"] + 0.01 < start < m["end"] - 0.01]
                if previous["seg"] == sid and inside and (record["transition"] is None or record["transition"] not in MID_ACTION_CUTS):
                    issues.append(error("CUT-MID-MOTION", where,
                                        f"切点 {start:.2f}s 落在 {inside[0]['id']}（{inside[0]['start']:.2f}–{inside[0]['end']:.2f}s）动作中途；"
                                        "切在动作中必须 match-on-action（TR-MATCH-ACTION / TR-ROTATION-PHASE）"))
                if record["transition"] in MID_ACTION_CUTS or inside:
                    pass  # cut on the action peak: allowed by 0 章规则 5, no beat hint
                elif record["transition"] and ctx.bpm and ctx.phrase:
                    beats = (start - ctx.offset) * ctx.bpm / 60.0
                    beat = 60.0 / ctx.bpm
                    if abs(beats - round(beats)) * beat > 0.1:
                        issues.append(warning("CUT-OFF-BEAT", where, f"切点 {start:.2f}s 不在拍点上（偏 {abs(beats - round(beats)) * beat:.2f}s）——硬切全部卡在音乐节拍上（E6 第 1 条）"))
                    elif round(beats) % ctx.phrase:
                        issues.append(warning("CUT-OFF-PHRASE", where, f"切点 {start:.2f}s 是第 {round(beats) + 1:g} 拍，不是乐句收点——切点落在乐句收点 / 动作收点（0 章规则 5）"))
                continued = previous["seg"] == sid or seg["entry"] == "continue"
                resets = record["transition"] in SCENE_RESET_CUTS
                if continued and not resets and filled(shot.get("start_state"), 1) and filled(previous["shot"].get("end_state"), 1) \
                        and shot["start_state"].strip() != previous["shot"]["end_state"].strip():
                    issues.append(error("SB-STATE-BREAK", where, f"起幅状态 ≠ 上一镜 {previous['id']} 的结束状态（同一时刻只能有一个状态描述，两边逐字一致）"))
            previous = record
        if abs(cursor - seg["seconds"]) > 0.001:
            issues.append(error("SB-COVERAGE", where_seg, f"镜头止于 {cursor:.2f}s，应覆盖到 {seg['seconds']:g}s"))
        ctx.shots[sid] = kept
        shown = {m["id"] for record in kept for m in record["refs"]}
        for motion in seg["motions"]:
            if motion["id"] not in shown:
                issues.append(error("MOTION-UNCOVERED", f"{sid}/{motion['id']}", "这个动作没有被任何镜头承载（删掉它，或给它一个镜头）"))

    for sid in ctx.segments:
        if sid not in ctx.storyboarded:
            issues.append(error("SB-SEGMENT-MISSING", f"storyboard/{sid}", "每段都必须有分镜计划"))


# ---------------------------------------------------------------- metrics

def richness(ctx: Checked, issues: list[dict]) -> dict:
    """Richness metrics for the reviewer, plus deterministic monotony / density hints."""
    motions = [m for seg in ctx.segments.values() for m in seg["motions"]]
    shots = [s for seg in ctx.segments.values() for s in ctx.shots.get(seg["id"], [])]
    types = sorted({t for m in motions for t in m["types"]})
    parts = {p for m in motions for p in m["parts"]}
    groups = [g for g, members in BODY_GROUPS.items() if parts & set(members)]
    levels = [m["level"] for m in motions]
    dynamics = [m["dynamics"] for m in motions]
    roles = Counter(m["role"] for m in motions)
    sizes = [s["size"] for s in shots]
    views = [s["view"] for s in shots]
    moves = [s["movement"] or "固定机位" for s in shots]
    transitions = sorted({s["transition"] for s in shots if s["transition"]})
    metrics = {
        "motions": len(motions), "roles": dict(roles), "heroes": len(ctx.heroes),
        "motion_types": len(types), "body_parts": len(parts), "body_groups": len(groups),
        "level_changes": sum(1 for a, b in zip(levels, levels[1:]) if a != b),
        "dynamics_changes": sum(1 for a, b in zip(dynamics, dynamics[1:]) if a != b),
        "shots": len(shots), "sizes": len(set(sizes)), "viewpoints": len(set(views)),
        "camera_moves": len(set(moves)), "focus_changes": sum(1 for s in shots if filled(as_dict(s["shot"].get("camera")).get("focus_change"), 2)),
        "transitions": len(transitions),
    }
    if motions and longest_run(list(zip(levels, dynamics))) >= 4:
        issues.append(warning("MONOTONY-DYNAMICS", "work", f"连续 {longest_run(list(zip(levels, dynamics)))} 个动作高度层与力度完全相同——丰富度看有效变化，不看编号数量"))
    for sid, seg in ctx.shots.items():
        if not seg:
            continue
        signature = [(s["view"], s["movement"], s["size"]) for s in seg]
        if any(s["movement"] for s in seg) and longest_run(signature) >= 3:
            issues.append(warning("MONOTONY-CAMERA", sid, f"连续 {longest_run(signature)} 镜同视角、同运镜、同景别——五个连续环绕就是单调，要换成有效变化"))
        static = [(s["view"], s["size"]) for s in seg]
        if not any(s["movement"] for s in seg) and longest_run(static) >= 4 \
                and any(s["transition"] not in ("TR-SNAP-LOCK", "TR-STEP-IN-SWAP") for s in seg[1:]):
            issues.append(warning("MONOTONY-STATIC", sid, f"连续 {longest_run(static)} 镜固定同机位同景别；只有 E10 型原位换装跳切才这样做"))
        mean = sum(s["end"] - s["start"] for s in seg) / len(seg)
        if mean < 1.2:
            issues.append(warning("SHOT-DENSE", sid, f"平均镜长 {mean:.2f}s——丰富度不等于无休止地增加镜头"))
    return metrics


def metric_lines(ctx: Checked, metrics: dict) -> list[str]:
    types = sorted({t for seg in ctx.segments.values() for m in seg["motions"] for t in m["types"]})
    groups = [g for g, members in BODY_GROUPS.items() if any(set(m["parts"]) & set(members) for seg in ctx.segments.values() for m in seg["motions"])]
    roles = metrics["roles"]
    lines = [f"动作：{metrics['motions']} 条动链（主链 {roles.get('main', 0)} / 连接 {roles.get('link', 0)} / "
             f"底层 {roles.get('floor', 0)} / Hero {roles.get('hero', 0)}），动作类型 {metrics['motion_types']}/{len(MOVE_TYPES)}"
             f"（{'、'.join(types) or '无'}）",
             f"      身体参与 {metrics['body_parts']}/{len(BODY_PARTS)}，覆盖 {'、'.join(groups) or '无'}（四大区块 {metrics['body_groups']}/4）；"
             f"高度层相邻换层 {metrics['level_changes']} 次，力度相邻变化 {metrics['dynamics_changes']} 次"]
    if metrics["shots"]:
        views = [s["view"] for seg in ctx.shots.values() for s in seg]
        moves = [s["movement"] or "固定机位" for seg in ctx.shots.values() for s in seg]
        sizes = [s["size"] for seg in ctx.shots.values() for s in seg]
        lines.append(f"摄影：{metrics['shots']} 镜，景别 {metrics['sizes']} 种，视角 {metrics['viewpoints']} 种，运镜 {metrics['camera_moves']} 种（含固定机位），"
                     f"焦点变化 {metrics['focus_changes']} 镜，转场 {metrics['transitions']} 种")
        lines.append(f"      最长连续同景别 {longest_run(sizes)} 镜，最长连续同视角 {longest_run(views)} 镜，最长连续同运镜 {longest_run(moves)} 镜")
    else:
        lines.append("摄影：未提供分镜，无法统计")
    return lines


# ---------------------------------------------------------------- score

def check_score(score, comp, ctx: Checked, issues: list[dict], errors_before: int) -> None:
    if not isinstance(score, dict):
        issues.append(error("SCORE-SCHEMA", "$", "评分必须是 JSON 对象"))
        return
    if score.get("schema") != "dance-score/v1":
        issues.append(error("SCORE-SCHEMA", "$", "schema 必须是 dance-score/v1"))

    # ---- the reviewer must be someone else
    reviewer = as_dict(score.get("reviewer"))
    if reviewer.get("role") != "independent_reviewer":
        issues.append(error("REVIEWER-ROLE", "reviewer.role", "评分必须由独立评审出具：role = independent_reviewer"))
    if reviewer.get("involved_in_choreography") is not False:
        issues.append(error("REVIEWER-INDEPENDENT", "reviewer", "评审必须声明 involved_in_choreography: false——AI 不允许自己给自己打分"))
    if not filled(reviewer.get("reviewed_at"), 6):
        issues.append(error("REVIEWER-DATE", "reviewer.reviewed_at", "必须写评审日期 reviewed_at"))
    author = as_dict(comp.get("author")) if isinstance(comp, dict) else {}
    if author.get("id") and author.get("id") == reviewer.get("id"):
        issues.append(error("SELF-REVIEW", "reviewer.id", "评审者与编舞者是同一个：需要另一个未参与编舞的评审"))
    passed = as_dict(score.get("compliance")).get("passed")
    if not isinstance(passed, bool):
        issues.append(error("SCORE-COMPLIANCE-FIELD", "compliance.passed", "compliance.passed 必须是 true / false"))

    dimensions: dict[str, dict] = {}
    for raw in as_list(score.get("dimensions")):
        dimension = as_dict(raw)
        key = dimension.get("key")
        if key not in DIMENSIONS:
            issues.append(error("SCORE-DIMENSION-UNKNOWN", "dimensions[]", f"未知评分维度 {key!r}"))
        elif key in dimensions:
            issues.append(error("SCORE-DIMENSION-DUP", f"dimensions[{key!r}]", "评分维度重复"))
        else:
            dimensions[key] = dimension

    scores: dict[str, float] = {}
    for key, maximum in DIMENSIONS.items():
        dimension = dimensions.get(key)
        if dimension is None:
            issues.append(error("SCORE-DIMENSION-MISSING", "dimensions[]", f"缺评分维度 {key}（{DIMENSION_LABELS[key]}，满分 {maximum}）"))
            continue
        where = f"dimensions[{key!r}]"
        # Structured subscores (if present) must sum to the dimension score.
        subs = dimension.get("subscores")
        if subs is not None:
            parts = as_dict(subs)
            total = 0.0
            bad = False
            for sk, sv in parts.items():
                nv = number(sv)
                if nv is None or nv < 0:
                    bad = True
                else:
                    total += nv
            value_check = number(dimension.get("score"))
            if bad or (value_check is not None and abs(total - value_check) > 1e-6):
                issues.append(error("SCORE-SUBSCORE-SUM", where + ".subscores",
                                    f"子分数之和 {total:g} 必须等于该维度得分 {dimension.get('score')!r}"))
        value = number(dimension.get("score"))
        if value is None or not 0 <= value <= maximum:
            issues.append(error("SCORE-RANGE", where, f"{DIMENSION_LABELS[key]} 得分必须在 0–{maximum} 内，实际 {dimension.get('score')!r}"))
        else:
            scores[key] = value

        # every point lost is itemised
        deducted = 0.0
        for raw_deduction in as_list(dimension.get("deductions")):
            deduction = as_dict(raw_deduction)
            points = number(deduction.get("points"))
            if points is None or points <= 0 or not filled(deduction.get("reason"), 4):
                issues.append(error("SCORE-DEDUCTION-FORM", f"{where}/deductions[]", "每项扣分必须写 points（正数）与 reason"))
            else:
                deducted += points
            if deduction.get("ref") is not None and ctx.ref_kind(deduction.get("ref")) is None:
                issues.append(error("SCORE-REF", f"{where}/deductions[]", f"扣分引用 {deduction.get('ref')!r} 无法定位到段 / 镜头 / 动作"))
        if value is not None and abs(maximum - value - deducted) > 0.01:
            issues.append(error("SCORE-ARITHMETIC", where, f"满分 {maximum} − 得分 {value:g} ≠ 扣分合计 {deducted:g}：每一分扣减都要逐条列出理由"))

        # every score is evidenced by something this checker can locate
        evidence = as_list(dimension.get("evidence"))
        if not evidence:
            issues.append(error("SCORE-EVIDENCE", where, f"{DIMENSION_LABELS[key]}没有证据：打分必须能定位到具体的段 / 镜头 / 动作"))
        kinds: set[str] = set()
        for raw_item in evidence:
            item = as_dict(raw_item)
            kind = ctx.ref_kind(item.get("ref"))
            if kind is None:
                issues.append(error("SCORE-REF", f"{where}/evidence[]", f"证据引用 {item.get('ref')!r} 无法定位到段 / 镜头 / 动作 / 节 / 组合方案"))
            else:
                kinds.add(kind)
            if not filled(item.get("note"), 6):
                issues.append(error("SCORE-EVIDENCE-NOTE", f"{where}/evidence[]", "每条证据都要写 note：在这里看到了什么"))
        if kinds and not kinds & set(EVIDENCE_LAYER[key]):
            issues.append(warning("SCORE-EVIDENCE-LAYER", where, f"{DIMENSION_LABELS[key]}的证据应落在 {' / '.join(EVIDENCE_LAYER[key])} 层，实际只有 {' / '.join(sorted(kinds))}"))

        if key == "artistry":
            parts = as_dict(dimension.get("parts"))
            total = 0.0
            for part in ARTISTRY_PARTS:
                part_value = number(parts.get(part))
                if part_value is None or not 0 <= part_value <= 2.5 or (part_value * 2) % 1:
                    issues.append(error("SCORE-ARTISTRY-PART", f"{where}/parts.{part}", "艺术表现力四项各 0–2.5 分，步长 0.5"))
                else:
                    total += part_value
            if value is not None and abs(total - value) > 0.01:
                issues.append(error("SCORE-ARTISTRY-SUM", where, f"艺术表现力得分 {value:g} ≠ 四项之和 {total:g}（艺术度与丰富度分开打）"))

    # ---- total, band and decision are recomputed, never trusted
    for raw in as_list(score.get("repair_suggestions")):
        suggestion = as_dict(raw)
        if ctx.ref_kind(suggestion.get("ref")) is None:
            issues.append(error("SCORE-REF", "repair_suggestions[]", f"返修建议引用 {suggestion.get('ref')!r} 无法定位到段 / 镜头 / 动作"))
        if not filled(suggestion.get("problem"), 4) or not filled(suggestion.get("fix"), 4):
            issues.append(error("SCORE-SUGGESTION-FORM", "repair_suggestions[]", "每条返修建议必须写 problem 与 fix"))
    if len(scores) == len(DIMENSIONS):
        computed = sum(scores.values())
        total = number(score.get("total"))
        if total is None or abs(total - computed) > 0.01:
            issues.append(error("SCORE-TOTAL", "total", f"总分应为八维之和 {computed:g}，实际 {score.get('total')!r}"))
        band = band_of(computed)
        if score.get("band") != band:
            issues.append(error("SCORE-BAND", "band", f"总分 {computed:g} 对应档位「{band}」，实际 {score.get('band')!r}"))
        expected = decision_of(computed, passed is True)
        if score.get("decision") != expected:
            issues.append(error("SCORE-DECISION", "decision", f"档位「{band}」对应 decision = {expected}，实际 {score.get('decision')!r}"))
        if ctx.status == "final" and expected != "approve":
            issues.append(error("FINAL-NOT-APPROVED", "status", "编排方案标为 final，但评分未达到「可进入生成」且合规通过"))

    # ---- compliance is a gate: it cannot be outvoted by a high score
    if isinstance(passed, bool):
        if errors_before and passed:
            issues.append(error("SCORE-COMPLIANCE-MASK", "compliance", f"校验器仍报 {errors_before} 条合规错误，评分却写 compliance.passed = true——合规不过不得被高分掩盖"))
        elif not errors_before and not passed:
            issues.append(error("SCORE-COMPLIANCE-STALE", "compliance", "校验器未发现合规错误，评分却写 compliance.passed = false；请复核后更新评分"))


def run_check(comp, sb, score, reg: Registry, lines: list[str]) -> tuple[list[dict], dict, Checked]:
    issues: list[dict] = []
    ctx = check_composition(comp, reg, lines, issues)
    if sb is None:
        if ctx.status == "final":
            issues.append(error("SB-MISSING", "storyboard", "定稿必须附带分镜：每段都必须有分镜计划"))
        else:
            issues.append(warning("SB-NOT-GIVEN", "storyboard", "未提供分镜：分镜连续覆盖、切点与运镜编号未校验"))
    else:
        check_storyboard(sb, reg, issues, ctx)
    if ctx.beat_verified is not True and (ctx.heroes or any(len(s) > 1 for s in ctx.shots.values())):
        level = error if ctx.status == "final" else warning
        issues.append(level("MUSIC-UNVERIFIED", "work.music", "拍点未经 onset 实测（beat_verified 不为 true），而方案里有依赖拍点的设计（Hero 音乐峰值 / 切点）：拍位是推算值，不得冒充已验证"))
    metrics = richness(ctx, issues)
    errors_before = sum(1 for i in issues if i["level"] == "ERROR")
    if score is not None:
        check_score(score, comp, ctx, issues, errors_before)
    elif ctx.status == "final":
        issues.append(error("FINAL-WITHOUT-SCORE", "score", "编排方案标为 final，但没有独立评审的评分"))
    return issues, metrics, ctx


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


def cmd_check(paths: dict[str, Path | None], as_json: bool, reg: Registry, lines: list[str]) -> int:
    def load(path: Path | None):
        if path is None:
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as ex:
            print(f"cannot read {path}: {ex}")
            raise SystemExit(2)

    comp, sb, score = (load(paths[key]) for key in ("composition", "storyboard", "score"))
    issues, metrics, ctx = run_check(comp, sb, score, reg, lines)
    errors = sum(1 for i in issues if i["level"] == "ERROR")
    warns = len(issues) - errors
    if as_json:
        print(json.dumps({"ok": not errors, "errors": errors, "warnings": warns, "issues": issues, "metrics": metrics},
                         ensure_ascii=False, indent=1))
    else:
        print("== 合规门禁 ==")
        for item in issues:
            print(f"{item['level']:5} [{item['code']}] {item['where']}: {item['message']}")
        if not issues:
            print("（无）")
        print("== 丰富度指标（评审参考，不参与门禁；有效变化 ≠ 编号数量）==")
        for line in metric_lines(ctx, metrics):
            print(line)
        print("== 结论 ==")
        print(("PASS" if not errors else "FAIL") + f"（errors {errors}，warnings {warns}）")
    return 1 if errors else 0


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
    command, rest = argv[0], argv[1:]

    def positional() -> list[str]:
        skip = set()
        for index, item in enumerate(rest):
            if item.startswith("--") and item != "--json":
                skip.update({index, index + 1})
        return [item for index, item in enumerate(rest) if index not in skip]

    if command == "catalogs":
        return cmd_catalogs(lines, as_json)
    if command == "find":
        return cmd_find(positional(), option("--catalog"), int(option("--limit") or 20), lines)
    if command == "check":
        files = positional()
        if not files:
            print("usage: check <composition.json> [--storyboard PATH] [--score PATH] [--json]")
            return 2
        entries, problems, _counts = build_registry(lines, CATALOG_DIR)
        failed = [p for p in problems if p["level"] == "ERROR"]
        if failed:
            for problem in failed:
                print(f"ERROR [{problem['code']}] {problem['where']}: {problem['message']}")
            print("目录未通过溯源校验：先运行 build_catalogs.py 与 check_composition.py catalogs")
            return 2
        paths = {"composition": Path(files[0]),
                 "storyboard": Path(option("--storyboard")) if option("--storyboard") else None,
                 "score": Path(option("--score")) if option("--score") else None}
        return cmd_check(paths, as_json, Registry(entries), lines)
    print(f"unknown command {command!r}\n{__doc__}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
