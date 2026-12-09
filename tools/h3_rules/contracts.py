#!/usr/bin/env python3
"""Deep contract checks for H3 dance prompt batches (2026-12-08 review).

Companion to tools/audit_h3_prompt_craft.py. This module holds the checks that
need cross-segment state or upstream artifact comparison:

  R1 Chain Reference contract: library/version/chain_id/chain_name/source +
     Adaptation retained/modified/duration_mapping. A bare "chain C10" is not
     traceable. Verified against the real library file when available.
  R2 Hero semantics: hero = dramatic status of a full chain, not a synonym for
     "spin burst" or a final pose.
  R3 Continuity: Recovery must not neutralise a Exit State that the next
     segment's Entry State continues; each segment's Entry must match the
     previous Exit (declarative consistency, not an artistic judgement).
  R4 Camera feasibility: viewpoint geometry contradictions (behind-shoulder
     camera + lens-contact eyes), vague/variable turn counts and time.
  R5 Capability risk: compound high-load moves get a RISK flag for the
     independent reviewer; the script never claims they are impossible.
  R6 Reference Manifest: a Picture slot may bind to different real assets per
     segment - the binding must be recorded, not inferred from the number.
  R7 Audio contract: non_diegetic_music must bind <Audio 1>; environment sound
     is global, per-segment action SFX only when the action occurs.
  R8 Field contract: integrated_multimodal_description (non-Ref2VA) or
     subject_definitions + detailed_description family (Ref2VA) present.
  R9 Appearance re-statement: a Picture declared as the visual identity
     authority must not be re-described in words (W_APPEARANCE_RESTATED);
     only an explicit APPEARANCE CHANGE declaration lifts the rule.

Usage:
  python tools/audit_h3_contracts.py <project-root> [--prompts-dir prompts] \
      [--merged-file "全部提示词合并.md"] [--json]
Exit code 1 only for E_* (decidable); W_* go to the independent reviewer.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LIBRARY_REL = "references/source-library/dance-motion-chain-h3-Rev1.14.md"

SEG_HEAD = re.compile(r"^##\s+SEG(\d{2})\b[^\n]*$", re.M)
CHAIN_MENTION = re.compile(
    r"(?i)\b(?:chain|chains|编号|链)\s*(?:id\s*)?[:：]?\s*([ABCD]\d{1,3})\b|"
    r"\b([ABCD]\d{1,3})\s*(?:chain|链)\b")
# returns tuples - normalise below
CHAIN_REF_BLOCK = re.compile(
    r"(?is)chain\s*reference\s*:?\s*(.{0,400}?)(?=\n\s*(?:adaptation|mechanics|peak|recovery|"
    r"camera|overall_soundscape|non_diegetic_music|summary|retention_analysis)\s*:|\Z)")
ADAPTATION_BLOCK = re.compile(
    r"(?is)adaptation\s*:?\s*(.{0,400}?)(?=\n\s*(?:mechanics|peak|recovery|camera|"
    r"overall_soundscape|non_diegetic_music|summary|retention_analysis)\s*:|\Z)")
VERSION_RE = re.compile(r"(?i)version\s*:\s*([^\n]+)")
CHAIN_NAME_RE = re.compile(r"(?i)chain_name\s*:\s*([^\n]+)")
SOURCE_RE = re.compile(r"(?i)source\s*:\s*([^\n]+)")
RETAINED_RE = re.compile(r"(?i)retained\s*:")
MODIFIED_RE = re.compile(r"(?i)modified\s*:")
DURATION_MAP_RE = re.compile(r"(?i)duration_mapping\s*:")

RECOVERY = re.compile(r"(?is)\brecovery\s*:\s*(.{0,400}?)(?=\n\s*(?:camera|"
                      r"segment ending|exit state|overall_soundscape|non_diegetic_music)\s*:?|\Z)")
EXIT_STATE = re.compile(r"(?is)exit\s*state\s*:?\s*(.{0,400}?)(?=\n\s*(?:overall_soundscape|"
                        r"non_diegetic_music)\s*:|\Z)")
ENTRY_STATE = re.compile(r"(?is)(?:entry\s*state|body\s*handoff)\s*:?\s*(.{0,400}?)(?=\n\s*"
                         r"(?:reference authority|mechanics|choreography|camera)\s*:?|\Z)")

BEHIND = re.compile(r"(?i)behind her (?:right|left) shoulder|behind the (?:right|left) shoulder")
LENS_EYE = re.compile(r"(?i)(?:find|meet|hold|lock)[^\n]{0,60}\b(?:lens|camera|lens early)\b|"
                      r"\beyes?[^\n]{0,40}\b(?:lens|camera)\b")
FACE_VISIBLE = re.compile(r"(?i)\b(?:face|eye|eyes|gaze|brow|cheek)\b")
VAGUE_COUNT = re.compile(r"(?i)\b(?:two|three|four|five|six|seven|eight|nine|ten)\s+"
                         r"(?:to|or|-)\s+(?:three|four|five|six|seven|eight|nine|ten)\s+"
                         r"(?:turns?|spins?|rotations?|revolutions?)\b|"
                         r"\b(?:two|three|four)\s+(?:fast\s+)?(?:flat\s+)?turns?\b")
VAGUE_TIME = re.compile(r"(?i)\b(?:around|about|roughly|approximately|near)\s+\d+(?:\.\d+)?\s*s\b")

HIGH_LOAD = re.compile(r"(?i)\b(?:two|three|four)\s+(?:to\s+\w+\s+)?(?:fast\s+)?(?:flat\s+)?"
                       r"(?:turns?|spins?)\b|\bback\s*bend\b|\bbridge\b|\bhead\s*(?:touch|near)\s*"
                       r"the\s*ground\b|\bkneel\s*(?:slide|glide)\b|\blift(?:ing)?\s+(?:one\s+)?leg\b")
HERO_BURST = re.compile(r"(?i)\bhero\s*(?:burst|spin|turn)\b|"
                        r"\bhero[^\n]{0,80}\b(?:three|four|fast|flat)\s+(?:turns?|spins?)\b")

AUDIO_TAG = re.compile(r"<Audio\s*(\d+)>", re.I)
# The audio supplied to a segment is ALREADY a pre-cut, complete file.
# Declaring original full-track offsets in the prompt is a contract error:
# it asks H3 to re-cut audio it cannot access.
GLOBAL_AUDIO_OFFSET = re.compile(
    r"(?i)(?:from|between)\s+\d+(?:\.\d+)?\s*s\b[^\n]{0,60}?"
    r"(?:to|and|until)\s+\d+(?:\.\d+)?\s*s\b[^\n]{0,80}?"
    r"(?:of\s+(?:the\s+)?(?:original|full|source)\s*(?:track|audio|song)|"
    r"in\s+(?:the\s+)?(?:original|full|source)\s*(?:track|audio|song))|"
    r"\b(?:original|full|source)\s*(?:track|song)\s*(?:offset|position|range)\b")
RE_CUT_AUDIO = re.compile(
    r"(?i)(?:cut|trim|slice|extract|split|crop)\s+(?:the\s+)?(?:audio|music|track)\b|"
    r"(?:audio|music|track)\s+(?:should|must|needs?\s+to)\s+be\s+(?:cut|trimmed|sliced|split)")
SFX_FABRIC = re.compile(r"(?i)fabric drag(?:ging|s)? once across the ground")
SFX_FOOT = re.compile(r"(?i)\b(?:foot|feet|shoe|sole|step)s?\b[^\n]{0,60}\b(?:contact|land|strike|touch)\b")
FIELD_IM = re.compile(r"(?m)^integrated_multimodal_description\s*:")
FIELD_SUBJ = re.compile(r"(?m)^subject_definitions\s*:")
FIELD_DETAIL = re.compile(r"(?m)^detailed_description\s*:")
MUSIC_SECTION = re.compile(r"(?is)^non_diegetic_music\s*:\s*(.{0,400}?)(?=\n---|\n##\s+SEG|\Z)", re.M)
PIC_BINDING = re.compile(r"(?i)<Picture\s*(\d+)>[^\n]{0,160}(?:owns|supplies|provides|reserved for)")

# Reference authority vs re-description (2026-12-09 default rule): when a
# Picture is declared the visual identity authority for a character, a
# second, textual appearance description of that character is forbidden —
# the image is the fact, the text only declares the mapping and retention.
APPEARANCE_AUTH = re.compile(
    r"(?i)(<Picture\s*\d+>)[^\n]{0,140}?(?:visual (?:identity|appearance) authorit|identity authorit)")
APPEARANCE_DESC = re.compile(
    r"(?i)\b(?:long|short|straight|curly|wavy|braided|tied)\s+(?:black|brown|blonde|red|"
    r"white|grey|gray|dark|silver)\s+hair\b|"
    r"\b(?:her|his|their|the character's|the person's)\s+(?:hair|hairstyle|eyes|skin|face|"
    r"facial features|body|figure|build|height|jawline|cheekbones)\b|"
    r"\b(?:pale|fair|olive|tan|dark|light)\s+skin\b|"
    r"\b(?:slender|curvy|petite|tall|short|muscular|thin|slim)\s+(?:build|figure|body|frame)\b|"
    r"\bchild's build\b")
APPEARANCE_CHANGE_DECL = re.compile(r"(?i)\b(?:APPEARANCE CHANGE|外观变更声明|requested change to appearance)\b")


class Report:
    def __init__(self):
        self.errors: list[dict] = []
        self.warnings: list[dict] = []

    def error(self, code, path, msg):
        self.errors.append({"code": code, "path": path, "message": msg})

    def warn(self, code, path, msg):
        self.warnings.append({"code": code, "path": path, "message": msg})


def split_segments(text: str) -> list[tuple[str, str]]:
    """Accept both the merged '## SEGNN' form and per-file segNN.md bodies."""
    heads = list(SEG_HEAD.finditer(text))
    if heads:
        return [(f"SEG{m.group(1)}", text[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)])
                for i, m in enumerate(heads)]
    return [("BATCH", text)]


def load_library_entries() -> dict[str, dict]:
    """Parse real library entries: id -> {name, line}. Used to VERIFY that a
    Chain Reference names the actual chain, not a plausible-sounding invention.
    """
    path = REPO / LIBRARY_REL
    if not path.is_file():
        return {}
    out: dict[str, dict] = {}
    for i, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
        m = re.match(r"\s*#{2,4}\s+([ABCD]\d{1,3})\s+([^\n(（]+)", line)
        if m:
            out[m.group(1)] = {"name": m.group(2).strip(), "line": i}
    return out


def audit_chain_reference_design(design_path: Path, rep: Report) -> dict:
    """Chain Reference belongs to the DESIGN artifact (dance-composition.json /
    knowledge_trace.json), NOT to the H3 body: the Rev.1.14 library's H3
    discipline says ids must be expanded into executable prose in the prompt.
    Field presence alone is not proof - every field is checked against the
    real library entry.
    """
    facts = {"design_file": str(design_path), "verified_chains": []}
    if not design_path.is_file():
        rep.error("E_CHAIN_DESIGN_MISSING", str(design_path),
                  "缺动作链设计文件；Chain Reference/Adaptation 必须在设计层记录并核验，"
                  "不能塞进 H3 正文")
        return facts
    try:
        doc = json.loads(design_path.read_text(encoding="utf-8", errors="ignore"))
    except json.JSONDecodeError as exc:
        rep.error("E_CHAIN_DESIGN_JSON", str(design_path), f"设计文件不是合法 JSON: {exc}")
        return facts

    lib_ids, lib_ver = load_library_ids()
    entries = load_library_entries()
    refs = doc.get("chain_references") or []
    if isinstance(refs, dict):
        refs = [dict(v, chain_id=k) for k, v in refs.items()]
    if not refs:
        rep.error("E_CHAIN_DESIGN_NO_REFS", str(design_path),
                  "设计文件没有 chain_references；每条选用链都要有可追溯记录")
    for i, ref in enumerate(refs, 1):
        loc = f"{design_path.name}:chain_references[{i}]"
        if not isinstance(ref, dict):
            rep.error("E_CHAIN_DESIGN_SHAPE", loc, "不是对象")
            continue
        cid = str(ref.get("chain_id") or "")
        if cid not in lib_ids:
            rep.error("E_CHAIN_ID_NOT_IN_LIBRARY", loc, f"链编号 {cid!r} 不在动作库")
            continue
        entry = entries.get(cid)
        if entry and str(ref.get("chain_name") or "").strip() != entry["name"]:
            rep.error("E_CHAIN_NAME_MISMATCH", loc,
                      f"chain_name {ref.get('chain_name')!r} 与库中真实名称 "
                      f"{entry['name']!r} 不一致")
        src = str(ref.get("source") or "")
        if entry and f"L{entry['line']}" not in src and str(entry["line"]) not in src:
            rep.error("E_CHAIN_SOURCE_LOCATION", loc,
                      f"source 未指向真实条目位置（库中 {cid} 在第 {entry['line']} 行）")
        declared = str(ref.get("version") or "")
        norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
        if lib_ver and norm(lib_ver) not in norm(declared):
            rep.error("E_CHAIN_REF_VERSION_MISMATCH", loc,
                      f"声明版本 {declared!r} 与库 {lib_ver} 不一致")
        adapt = ref.get("adaptation") or {}
        for field in ("retained", "modified", "duration_mapping"):
            if not adapt.get(field):
                rep.error(f"E_ADAPTATION_{field.upper()}", loc, f"Adaptation 缺 {field}")
        if all(not e["code"].startswith(("E_CHAIN", "E_ADAPTATION")) or e["path"] != loc
               for e in rep.errors):
            facts["verified_chains"].append(cid)
    return facts


def load_library_ids() -> tuple[set[str], str | None]:
    """Chain ids + the library's OWN version, read from authoritative positions.

    The version is taken from the library title line or the first version-log
    entry - NOT by scanning for 'Rev' in the first N chars, which used to pick
    up 'H3 视频动作迁移 Skill Rev2' mentioned inside a historical note.
    """
    path = REPO / LIBRARY_REL
    if not path.is_file():
        return set(), None
    text = path.read_text(encoding="utf-8", errors="ignore")
    ids = set(re.findall(r"(?m)^#{2,4}\s+([ABCD]\d{1,3})\b", text))
    ver = None
    for line in text.splitlines()[:12]:
        m = re.match(r"\s*#\s+.*?·\s*(Rev\.?\s*\d+(?:\.\d+)?)\b", line)
        if m:
            ver = m.group(1).replace(" ", "")
            break
        m = re.match(r"\s*>\s*(Rev\.?\s*\d+(?:\.\d+)?)\s*\|", line)
        if m:
            ver = m.group(1).replace(" ", "")
            break
    if ver is None:
        raise SystemExit(
            f"动作库无法从标题行或首条版本记录读到版本：{LIBRARY_REL}。"
            "拒绝猜测版本（不得用正文里提到的其它 Skill 版本号顶替）")
    return ids, ver


def audit_segments(segments: list[tuple[str, str]], rep: Report) -> dict:
    lib_ids, lib_ver = load_library_ids()
    facts = {"segments": len(segments), "library_version": lib_ver,
             "library_ids_found": len(lib_ids), "chain_ids": [],
             "risk_segments": [], "audio_bindings": [], "reference_bindings": {}}
    prev_exit: str | None = None
    prev_label: str | None = None

    for label, text in segments:
        loc = label

        # R1 H3 body discipline (Rev.1.14): chain IDs belong to the design
        # artifact, NOT the prompt body - they must be expanded into executable
        # prose. Chain Reference/Adaptation are verified in the design file.
        chains = sorted({a or b for a, b in CHAIN_MENTION.findall(text)})
        facts["chain_ids"].extend(chains)
        if chains:
            rep.error("E_CHAIN_ID_IN_H3_BODY", loc,
                      f"H3 正文出现动作库编号 {chr(39) + chr(44).join(chains) + chr(39)}；"
                      "Rev.1.14 纪律要求编号不进正文，须展开为可执行身体描述")

        # R2 Hero semantics
        if HERO_BURST.search(text):
            rep.error("E_HERO_SPIN_ALIAS", loc,
                      "Hero 被写成旋转高潮/结果姿势；Hero 是完整链的戏剧地位，"
                      "Spin 只是动作机制，Peak 只是链内重点节点")

        # R3 Continuity: Recovery vs Exit State
        recovery = RECOVERY.search(text)
        exit_state = EXIT_STATE.search(text)
        neutralise = re.compile(r"(?i)\b(?:return[s]? toward centre|centre|center|even[s]? out|"
                                r"fold[s]? back to the chest|settle[s]? evenly)\b")
        if recovery and exit_state:
            if neutralise.search(recovery.group(1)):
                held = re.compile(r"(?i)\b(?:held|twisted|diagonal|pushed out|pointing|"
                                  r"weight on the (?:left|right) foot)\b")
                if held.search(exit_state.group(1)):
                    rep.error("E_RECOVERY_EXIT_CONFLICT", loc,
                              "Recovery 让身体回中/卸力，Exit State 却保有扭转造型；"
                              "二者必须描述同一最终状态")
        if ENTRY_STATE.search(text) is None and label != segments[0][0]:
            rep.warn("W_ENTRY_STATE_MISSING", loc, "缺 Entry State/Body Handoff 声明")

        # R4 Camera feasibility
        if BEHIND.search(text) and FACE_VISIBLE.search(text) and LENS_EYE.search(text):
            rep.error("E_CAMERA_VIEWPOINT_CONFLICT", loc,
                      "镜头位于人物肩后却要求眼睛持续找镜头；正面眼神与肩后机位不可兼得")
        if VAGUE_COUNT.search(text):
            rep.error("E_MOTION_COUNT_VAGUE", loc,
                      "执行稿出现不确定旋转/圈数（如 two to three turns）；落点与节拍已知时必须给确定值")
        if VAGUE_TIME.search(text):
            rep.warn("W_TIME_VAGUE", loc, "出现 around/about 时间表达；执行阶段应给确定秒数")

        # R5 Capability risk (signals only - never claim infeasible)
        if HIGH_LOAD.search(text):
            facts["risk_segments"].append(label)
            rep.warn("W_CAPABILITY_HIGH_LOAD", loc,
                     "复合高负荷动作（旋转/后弯/桥式/落地滑行/抬腿）；"
                     "交 Capability Registry 与实际生成验证，不由脚本判定可行性")

        # R6 Reference Manifest binding
        binds = [int(n) for n in PIC_BINDING.findall(text)]
        if binds:
            facts["reference_bindings"][label] = binds
            if len(set(binds)) > 1:
                rep.warn("W_PICTURE_BINDING_DYNAMIC", loc,
                         "多张 Picture 声明了不同职责；必须在 Segment Reference Manifest "
                         "记录真实资产来源，编号相同不保证是同一张图")

        # R7 Audio contract: <Audio 1> is the pre-cut file for THIS segment.
        # No original-track offsets, no instructions to H3 to cut/slice audio.
        if GLOBAL_AUDIO_OFFSET.search(text):
            rep.error("E_AUDIO_GLOBAL_OFFSET", loc,
                      "提示词出现原曲全局时间偏移；<Audio 1> 是上游预切割好的本段完整文件，"
                      "H3 无法访问原曲，禁止写回偏移")
        if RE_CUT_AUDIO.search(text):
            rep.error("E_AUDIO_REQUIRE_H3_CUT", loc,
                      "提示词要求 H3 再次切割/裁剪音频；预切割已在上游完成，本段整段连续使用")
        if SFX_FABRIC.search(text) and not re.search(r"(?i)\b(?:sleeve|fabric|skirt)\b",
                                                      text[:len(text) // 2]):
            rep.warn("W_SFX_UNMOTIVATED", loc,
                     "每段重复袖子拖地音效，但该段动作没有对应的布料接触")

        # R9 Reference authority: a declared visual-identity-authority Picture
        # must not be re-described in words. Declaring the mapping is required;
        # restating face / hair / skin / body invents a second, conflicting fact.
        auth_lines = [ln for ln in text.splitlines() if APPEARANCE_AUTH.search(ln)]
        if auth_lines and not APPEARANCE_CHANGE_DECL.search(text):
            desc = [d for d in APPEARANCE_DESC.findall(text)]
            if desc:
                rep.warn("W_APPEARANCE_RESTATED", loc,
                         f"身份权威声明 {len(auth_lines)} 条，正文另有 {len(desc)} 处外观重述；"
                         "图片是事实，文字只声明映射与保留维度，不重述外观")

        # R8 Field contract
        if not FIELD_IM.search(text) and not (FIELD_SUBJ.search(text) and FIELD_DETAIL.search(text)):
            rep.error("E_FIELD_CONTRACT", loc,
                      "缺 integrated_multimodal_description（非 Ref2VA）或 "
                      "subject_definitions + detailed_description（Ref2VA）字段族")
        # A pre-cut <Audio 1> needs NO source offset - that fact belongs to the
        # upstream切割清单, never to the H3 body.

        # cross-segment state continuity (declarative)
        if prev_exit and exit_state:
            body = re.sub(r"(?i)\b(?:the|her|a|an|and|with|of|in|on|to|from|into|at)\b", " ",
                          exit_state.group(1)).lower()
            tokens = {w for w in re.findall(r"[a-z]{4,}", body)}
            if len(tokens) >= 4:
                entry = ENTRY_STATE.search(text)
                if entry:
                    e_tokens = {w for w in re.findall(r"[a-z]{4,}", entry.group(1).lower())}
                    if not (tokens & e_tokens):
                        rep.warn("W_STATE_HANDOFF_MISMATCH", f"{prev_label}->{loc}",
                                 "上段 Exit State 与本段 Entry State 没有共享任何姿态词；"
                                 "语义是否真的断裂交独立评审判断")
        if exit_state:
            prev_exit = exit_state.group(1)
            prev_label = loc

    return facts


def audit(root: Path, prompt_files: list[Path], merged: Path | None, rep: Report,
          design_file: Path | None = None) -> dict:
    segments: list[tuple[str, str]] = []
    for p in prompt_files:
        segments.append((f"SEG{int(re.search(r'(\d+)', p.stem).group(1)):02d}",
                         p.read_text(encoding="utf-8", errors="ignore")))
    if merged and merged.is_file():
        segments = split_segments(merged.read_text(encoding="utf-8", errors="ignore"))
    if not segments:
        rep.error("E_NO_SEGMENTS", str(root), "没有找到 segNN.md 或合并稿的 SEGNN 段")
        return {"segments": 0}
    facts = audit_segments(segments, rep)
    if design_file is not None:
        facts["design"] = audit_chain_reference_design(design_file, rep)
    return facts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--prompts-dir", default="prompts")
    ap.add_argument("--merged-file", default=None, help="optional merged '## SEGNN' markdown")
    ap.add_argument("--design-file", default=None,
                    help="dance-composition.json with chain_references; verifies real source")
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args(argv)
    root = Path(args.root).expanduser().resolve()
    pdir = Path(args.prompts_dir)
    pdir = pdir if pdir.is_absolute() else root / pdir
    files = sorted(p for p in pdir.glob("seg*.md") if re.fullmatch(r"seg\d{2,3}\.md", p.name, re.I))
    merged = Path(args.merged_file) if args.merged_file else None
    if merged and not merged.is_absolute():
        merged = root / merged
    rep = Report()
    design_file = Path(args.design_file) if args.design_file else None
    if design_file and not design_file.is_absolute():
        design_file = root / design_file
    facts = audit(root, files, merged, rep, design_file)
    if args.as_json:
        print(json.dumps({"status": "FAIL" if rep.errors else "PASS", "facts": facts,
                          "errors": rep.errors, "warnings": rep.warnings,
                          "checked_at": datetime.now().astimezone().isoformat(timespec="seconds")},
                         ensure_ascii=False, indent=2))
    else:
        for e in rep.errors:
            print(f"ERROR  {e['code']:<32} {e['path']}: {e['message']}")
        for w in rep.warnings:
            print(f"WARN   {w['code']:<32} {w['path']}: {w['message']}")
        if not rep.errors:
            print(f"H3-CONTRACT OK {facts.get('segments', 0)} segments, "
                  f"{len(rep.warnings)} review signal(s)")
    return 0 if not rep.errors else 1


if __name__ == "__main__":
    sys.exit(main())
