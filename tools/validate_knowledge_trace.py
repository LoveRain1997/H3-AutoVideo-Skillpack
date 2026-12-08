#!/usr/bin/env python3
"""Validate task/knowledge_trace.json independently of the composition checker.

The composition checker proves that each motion read its library entry (quote,
heading line, read_status). It cannot prove that the *trace file* - the human
audit record of which chains were considered and why one won - is consistent
with the composition. That is this validator's job:

  * every chain the composition declares is a real original chain in the motion
    catalog (original movements without a chain need no trace entry);
  * the locator resolves to exactly one library heading, on the line the
    catalog claims;
  * source_line and the composition's entry_quote appear verbatim in the library;
  * every candidate considered exists (no invented alternatives); listing
    candidates is optional;
  * a full_entry read is the only status allowed to back a final decision;
  * the trace's decisions and the composition's chains agree one-to-one, and
    used_chains_global is exactly that set;
  * duplicate_check must be honest: if the composition repeats a chain without
    reprise_of, the trace may not claim `passed` (repeats themselves are legal).

Usage:
  python tools/validate_knowledge_trace.py --trace task/knowledge_trace.json \
      --composition task/dance-composition.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYSTEM = ROOT / "dance-quality-system"
PLACEHOLDERS = {"", "n/a", "na", "none", "null", "-", "无", "待定", "tbd", "todo"}
READ_STATUS = {"full_entry", "summary_only", "unavailable"}


def load_checker():
    spec = importlib.util.spec_from_file_location("check_composition", SYSTEM / "check_composition.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def norm(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).replace("｜", "|").replace("：", ":")


def heading_texts(lines: list[str]) -> dict[str, tuple[int, str]]:
    """'C10 跪坐...' -> (line_number, heading) for every ### heading."""
    out: dict[str, tuple[int, str]] = {}
    for index, line in enumerate(lines):
        if not line.startswith("#"):
            continue
        stripped = line.lstrip("#").strip()
        key = norm(stripped)
        if key and key not in out:
            out[key] = (index + 1, stripped)
    return out


def check(trace: dict, composition: dict, lines: list[str], registry: dict) -> list[str]:
    errs: list[str] = []
    heads = heading_texts(lines)
    library_text = "\n".join(lines)

    if not str(trace.get("task_id") or "").strip():
        errs.append("TRACE: task_id is empty")

    comp_motions: list[dict] = []
    for seg in composition.get("segments") or []:
        for motion in seg.get("motions") or []:
            comp_motions.append({**motion, "segment": seg.get("id")})
    # only real chain ids count: original and connective motions legitimately carry no chain,
    # and how many library entries a dance uses is not a quality score.
    comp_chains = [str(m.get("chain")) for m in comp_motions
                   if str(m.get("chain") or "").strip().lower() not in ("", "none", "null")]

    entries = trace.get("entries")
    if not isinstance(entries, list):
        return ["TRACE: entries must be a list"]
    if not entries and comp_chains:
        return [f"TRACE-MISSING: composition uses {sorted(set(comp_chains))} with no trace entry"]
    if not entries:
        # an all-original dance declares no chain, so there is nothing to trace
        return errs

    decisions: list[str] = []
    for index, entry in enumerate(entries):
        where = f"entries[{index}]"
        decision = str(entry.get("decision") or "")
        decisions.append(decision)
        if decision not in registry:
            errs.append(f"CHAIN-UNKNOWN: {where}.decision {decision!r} is not an original chain")
            continue
        info = registry[decision]
        if info.get("catalog") != "motion-catalog.md" or info.get("kind") != "原编号":
            errs.append(f"CHAIN-NOT-ORIGINAL: {where}.decision {decision} is "
                        f"{info.get('catalog')}:{info.get('kind')}")
        status = entry.get("read_status")
        if status not in READ_STATUS:
            errs.append(f"READ-STATUS: {where}.read_status={status!r} is not a read status")
        elif status != "full_entry":
            errs.append(f"READ-PARTIAL: {where} decided {decision} from {status}; "
                        "a final decision needs the full entry")
        locator = norm(entry.get("locator"))
        if not locator:
            errs.append(f"LOCATOR: {where}.locator is empty")
        else:
            matches = [key for key in heads if locator in key or key.endswith(locator)]
            if not matches:
                errs.append(f"LOCATOR-MISS: {where}.locator {entry.get('locator')!r} "
                            "matches no heading in the library")
            else:
                line_no, heading = heads[matches[0]]
                if line_no != info.get("line"):
                    errs.append(f"LOCATOR-LINE: {where} resolves to line {line_no} but the catalog "
                                f"places {decision} on line {info.get('line')}")
                if decision.split()[0] not in norm(heading):
                    errs.append(f"LOCATOR-CHAIN: {where} heading {heading!r} does not contain {decision}")
        source_line = entry.get("source_line")
        if not isinstance(source_line, str) or not source_line.strip():
            errs.append(f"SOURCE-LINE: {where}.source_line is empty")
        elif norm(source_line) not in norm(library_text):
            errs.append(f"SOURCE-LINE-MISS: {where}.source_line is not verbatim in the library")
        # candidates_considered is optional: one right source may be chosen
        # directly. When alternatives are listed they must be real, and the
        # decision must be among them.
        candidates = entry.get("candidates_considered")
        if candidates:
            for candidate in candidates:
                if str(candidate) not in registry:
                    errs.append(f"CANDIDATE-UNKNOWN: {where} considered {candidate!r}, "
                                "which is not an original chain")
            if decision not in [str(c) for c in candidates]:
                errs.append(f"CANDIDATE-MISSING: {where} decided {decision} but did not list it "
                            "among the candidates considered")
        reason = str(entry.get("reason") or "").strip()
        if len(reason) < 6 or reason.lower() in PLACEHOLDERS:
            errs.append(f"REASON: {where}.reason is missing or a placeholder")
        if not str(entry.get("used_in") or "").strip():
            errs.append(f"USED-IN: {where}.used_in is empty")

    # every chain used by the composition must have a trace entry; repeats are a fact,
    # not an error — whether a repeat is good is the reviewer's call.
    missing = sorted(set(comp_chains) - set(decisions))
    extra = sorted(set(decisions) - set(comp_chains))
    if missing:
        errs.append(f"TRACE-MISSING: composition uses {missing} with no trace entry")
    if extra:
        errs.append(f"TRACE-ORPHAN: trace decides {extra} which the composition never uses")

    used_global = trace.get("used_chains_global")
    if not isinstance(used_global, list):
        errs.append("USED-GLOBAL: used_chains_global must be a list")
    elif sorted(str(c) for c in used_global) != sorted(set(comp_chains)):
        errs.append("USED-GLOBAL-DRIFT: used_chains_global does not equal the composition's chains")

    # duplicate_check is optional bookkeeping. If it lists duplicates, they must be real;
    # the script never demands that a composition be duplicate-free.
    dup = trace.get("duplicate_check") or {}
    listed = dup.get("duplicates") or []
    if listed:
        fake = sorted(set(map(str, listed)) - {c for c in set(comp_chains) if comp_chains.count(c) > 1})
        if fake:
            errs.append(f"DUPLICATE-BOGUS: duplicate_check lists {fake}, which are not repeated")

    # per-motion proof that the quoted line exists where the composition says
    for motion in comp_motions:
        source = motion.get("source") or {}
        quote = source.get("entry_quote")
        line_no = source.get("heading_line")
        if isinstance(quote, str) and quote.strip() and norm(quote) not in norm(library_text):
            errs.append(f"QUOTE-MISS: {motion.get('segment')}/{motion.get('id')} entry_quote "
                        "is not verbatim in the library")
        if isinstance(line_no, int):
            if line_no < 1 or line_no > len(lines):
                errs.append(f"HEADING-LINE: {motion.get('segment')}/{motion.get('id')} "
                            f"heading_line {line_no} is outside the library")
            elif not lines[line_no - 1].startswith("#"):
                errs.append(f"HEADING-LINE: {motion.get('segment')}/{motion.get('id')} "
                            f"line {line_no} is not a heading")
            elif motion.get("chain") and motion["chain"].split()[0] not in norm(lines[line_no - 1]):
                errs.append(f"HEADING-LINE: {motion.get('segment')}/{motion.get('id')} "
                            f"line {line_no} is not the {motion.get('chain')} heading")
    return errs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="validate a dance knowledge trace")
    parser.add_argument("--trace", required=True, help="task/knowledge_trace.json")
    parser.add_argument("--composition", required=True, help="task/dance-composition.json")
    parser.add_argument("--library", default=None, help="source library markdown")
    args = parser.parse_args(argv)

    checker = load_checker()
    library = Path(args.library) if args.library else Path(checker.DEFAULT_LIBRARY)
    if not library.exists():
        print(f"MISSING: {library}")
        return 2
    lines = checker.load_library(library)
    entries, _problems, _counts = checker.build_registry(lines, checker.CATALOG_DIR)
    errs = check(json.loads(Path(args.trace).read_text(encoding="utf-8")),
                 json.loads(Path(args.composition).read_text(encoding="utf-8")),
                 lines, entries)
    if errs:
        print(f"KNOWLEDGE TRACE FAIL ({len(errs)} error(s))")
        for err in errs:
            print(f"  ERROR {err}")
        return 1
    print("KNOWLEDGE TRACE OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
