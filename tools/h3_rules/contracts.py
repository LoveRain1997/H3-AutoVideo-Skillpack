#!/usr/bin/env python3
"""Deep contract checks for H3 dance prompt batches (2026-12-08 review).

Companion to tools/h3_rules/craft.py. This module verifies facts that
are decidable from text and upstream artifacts:

  R1 Chain Reference contract: library/version/chain_id/chain_name/source +
     Adaptation retained/modified/duration_mapping. A bare "chain C10" is not
     traceable. Verified against the real library file when available. Chain
     ids are design-artifact identifiers and do not belong in the H3 body.
  R8 Field contract: integrated_multimodal_description (non-Ref2VA) or
     subject_definitions + detailed_description family (Ref2VA) present.

Natural-language judgement (hero semantics, continuity state, camera geometry,
motion vagueness, capability feasibility, audio intent, appearance
re-description, lexical overlap) is intentionally NOT checked here: paraphrase
makes keyword/phrase detection neither a pass nor a fail, and those questions
belong to the independent review and to actual rendered output. Deterministic
asset binding is audited by tools/asset_audit.py against the manifest, not by
counting Picture slots in prose.

Usage:
  Invoked by tools/final_format.py as h3-contracts; standalone:
  python tools/h3_rules/contracts.py <project-root> [--prompts-dir prompts] \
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

FIELD_IM = re.compile(r"(?m)^integrated_multimodal_description\s*:")
FIELD_SUBJ = re.compile(r"(?m)^subject_definitions\s*:")
FIELD_DETAIL = re.compile(r"(?m)^detailed_description\s*:")
MUSIC_SECTION = re.compile(r"(?is)^non_diegetic_music\s*:\s*(.{0,400}?)(?=\n---|\n##\s+SEG|\Z)", re.M)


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
        rep.warn("W_CHAIN_DESIGN_MISSING", str(design_path),
                 "缺动作链设计文件；Chain Reference/Adaptation 建议在设计层记录，"
                 "但不再阻断提示词编译")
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
        rep.warn("W_CHAIN_DESIGN_NO_REFS", str(design_path),
                 "设计文件没有 chain_references；仅为来源事实提醒，不阻断")
    for i, ref in enumerate(refs, 1):
        loc = f"{design_path.name}:chain_references[{i}]"
        if not isinstance(ref, dict):
            rep.error("E_CHAIN_DESIGN_SHAPE", loc, "不是对象")
            continue
        cid = str(ref.get("chain_id") or "")
        if cid not in lib_ids:
            rep.warn("W_CHAIN_ID_NOT_IN_LIBRARY", loc, f"链编号 {cid!r} 不在动作库")
            continue
        entry = entries.get(cid)
        if entry and str(ref.get("chain_name") or "").strip() != entry["name"]:
            rep.warn("W_CHAIN_NAME_MISMATCH", loc,
                     f"chain_name {ref.get('chain_name')!r} 与库中真实名称 "
                     f"{entry['name']!r} 不一致")
        src = str(ref.get("source") or "")
        if entry and f"L{entry['line']}" not in src and str(entry["line"]) not in src:
            rep.warn("W_CHAIN_SOURCE_LOCATION", loc,
                     f"source 未指向真实条目位置（库中 {cid} 在第 {entry['line']} 行）")
        declared = str(ref.get("version") or "")
        norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
        if lib_ver and norm(lib_ver) not in norm(declared):
            rep.warn("W_CHAIN_REF_VERSION_MISMATCH", loc,
                     f"声明版本 {declared!r} 与库 {lib_ver} 不一致")
        adapt = ref.get("adaptation") or {}
        for field in ("retained", "modified", "duration_mapping"):
            if not adapt.get(field):
                rep.warn(f"W_ADAPTATION_{field.upper()}", loc, f"Adaptation 缺 {field}")
        if all(not w["code"].startswith(("W_CHAIN", "W_ADAPTATION")) or w["path"] != loc
               for w in rep.warnings):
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

    for label, text in segments:
        loc = label

        # R1 H3 body discipline (Rev.1.14): chain IDs belong to the design
        # artifact, NOT the prompt body - they must be expanded into executable
        # prose. Chain Reference/Adaptation are verified in the design file.
        chains = sorted({a or b for a, b in CHAIN_MENTION.findall(text)})
        facts["chain_ids"].extend(chains)
        if chains:
            rep.warn("W_CHAIN_ID_IN_H3_BODY", loc,
                     f"H3 正文出现动作库编号 {chr(39) + chr(44).join(chains) + chr(39)}；"
                     "Rev.1.14 建议编号不进正文，展开为可执行身体描述；仅提醒")

        # Field contract: required H3 field family present. Whether the prose
        # inside those fields is good is not decidable by a script.
        if not FIELD_IM.search(text) and not (FIELD_SUBJ.search(text) and FIELD_DETAIL.search(text)):
            rep.error("E_FIELD_CONTRACT", loc,
                      "缺 integrated_multimodal_description（非 Ref2VA）或 "
                      "subject_definitions + detailed_description（Ref2VA）字段族")

    return facts


def audit(root: Path, prompt_files: list[Path], merged: Path | None, rep: Report,
          design_file: Path | None = None) -> dict:
    segments: list[tuple[str, str]] = []
    for p in prompt_files:
        number = int(re.search(r"(\d+)", p.stem).group(1))
        segments.append((f"SEG{number:02d}",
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
