#!/usr/bin/env python3
"""Build the addressable rule index for the drama-director decision layer.

The vendored lapian corpus (references/source-library/lapian-research/
01_拍摄技巧总纲.md) lists its 558 IF->THEN director rules as unnumbered
bullets grouped by directorial intent, plus supplementary rules in the
"续批规则补充" section. This script assigns stable INDEX ALIASES in document
order so a director plan can cite them and a validator can resolve them:

  DR-<GROUP>-<nnn>   main rule, e.g. DR-POW-004  (558 rules)
  DR-XU<sec>-<nnn>   supplementary rule, e.g. DR-XU1-003

The aliases are an index, NOT numbering from the original research. Every
record keeps the source line number and the verbatim rule text, and the file
header pins the LF-normalized SHA-256 of the source so a stale index is
detectable with --check.

Usage:
  python tools/build_drama_rule_index.py            # (re)write the index
  python tools/build_drama_rule_index.py --check    # exit 1 if the index is stale
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE = REPO_ROOT / "references" / "source-library" / "lapian-research" / "01_拍摄技巧总纲.md"
INDEX = REPO_ROOT / "skills" / "drama-director" / "references" / "rule-index.json"
ORIGIN_URL = "https://github.com/LoveRain1997/h3-prompt-journal/tree/main/lapian-research"

# Directorial-intent groups of section 一, in document order.
GROUPS = [
    ("要悬念", "SUS"),
    ("要压迫感", "PRE"),
    ("要速度与力量感", "SPD"),
    ("要亲密感", "INT"),
    ("要悲伤", "SAD"),
    ("要心理外化", "PSY"),
    ("要信息误导与揭示", "REV"),
    ("要空间感", "SPC"),
    ("要权力落差", "POW"),
    ("要节奏控制", "RHY"),
    ("其他", "OTH"),
]
GROUP_CODE = dict(GROUPS)

MAIN_RULE = re.compile(r"^- `(IF .+?)` ——(.*)$")
GROUP_HEADING = re.compile(r"^### (\S+?)（(\d+)条）\s*$")
SUPP_RULE = re.compile(r"^\*\*决策规则\*\*：(IF .+)$")


def source_fingerprint(text: str) -> str:
    """SHA-256 over LF-normalized text, so CRLF checkouts do not break --check."""
    norm = text.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def split_rule(rule: str) -> tuple[str, str]:
    """Split 'IF <cond> THEN <action>' at the first THEN (extra IF/THEN pairs stay in `then`)."""
    pos = rule.find(" THEN ")
    if pos < 0:
        return rule, ""
    return rule[:pos].strip(), rule[pos + 1:].strip()


def split_tail(tail: str) -> tuple[str, str]:
    """'技巧名（出处）' -> (technique, source_episode); the last parenthetical is the source."""
    tail = tail.strip()
    if tail.endswith("）"):
        opener = tail.rfind("（")
        if opener > 0:
            return tail[:opener].strip(), tail[opener + 1:-1].strip()
    return tail, ""


def build(text: str) -> dict:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    rules: list[dict] = []
    groups: list[dict] = []
    problems: list[str] = []

    section = ""          # "", "main" (section 一), "supp" (section 十一)
    group = None          # current group code
    supp_no = 0
    supp_title = ""
    supp_seen = 0

    for lineno, line in enumerate(lines, start=1):
        if line.startswith("## "):
            section = ""
            group = None
            if line.startswith("## 一、"):
                section = "main"
            elif line.startswith("## 十一、"):
                section = "supp"
            continue

        if section == "main":
            m = GROUP_HEADING.match(line)
            if m:
                name, claimed = m.group(1), int(m.group(2))
                if name not in GROUP_CODE:
                    problems.append(f"line {lineno}: unknown rule group {name!r}")
                    group = None
                    continue
                group = GROUP_CODE[name]
                groups.append({"code": group, "name": name, "claimed": claimed,
                               "count": 0, "first_line": None, "last_line": None})
                continue
            m = MAIN_RULE.match(line)
            if m and group:
                rule = m.group(1)
                technique, episode = split_tail(m.group(2))
                g = groups[-1]
                g["count"] += 1
                if g["first_line"] is None:
                    g["first_line"] = lineno
                g["last_line"] = lineno
                cond, action = split_rule(rule)
                rules.append({"id": f"DR-{group}-{g['count']:03d}", "kind": "main",
                              "group": group, "group_name": g["name"], "line": lineno,
                              "technique": technique, "source_episode": episode,
                              "rule": rule, "if": cond, "then": action})
            elif line.startswith("### "):
                problems.append(f"line {lineno}: heading does not match '<name>（N条）': {line}")

        elif section == "supp":
            if line.startswith("### "):
                supp_no += 1
                supp_title = line[4:].strip()
                supp_seen = 0
                continue
            m = SUPP_RULE.match(line)
            if m:
                supp_seen += 1
                rule = m.group(1).strip()
                cond, action = split_rule(rule)
                rules.append({"id": f"DR-XU{supp_no}-{supp_seen:03d}", "kind": "supplement",
                              "section": supp_title, "line": lineno,
                              "rule": rule, "if": cond, "then": action})

    # The source declares how many rules each group holds; trust but verify.
    for g in groups:
        if g["count"] != g["claimed"]:
            problems.append(
                f"group {g['code']} {g['name']}: found {g['count']} rules, heading claims {g['claimed']}")
    expected = [name for name, _ in GROUPS]
    seen = [g["name"] for g in groups]
    if seen != expected:
        problems.append(f"group order/name drift: {seen}")
    main_total = sum(g["count"] for g in groups)
    if main_total != 558:
        problems.append(f"main rule total is {main_total}, expected 558")

    return {
        "schema": "drama-rule-index/v1",
        "_comment": (
            "GENERATED by tools/build_drama_rule_index.py - do not hand-edit. "
            "DR-* ids are index aliases assigned in document order; they are NOT "
            "numbering from the original research. Cite them in task/director_plan.json "
            "and resolve the full text here; the verbatim source is source.file at `line`."),
        "source": {
            "file": SOURCE.relative_to(REPO_ROOT).as_posix(),
            "origin_url": ORIGIN_URL,
            "sha256_lf": source_fingerprint(text),
        },
        "groups": groups,
        "counts": {
            "main": main_total,
            "supplement": sum(1 for r in rules if r["kind"] == "supplement"),
        },
        "rules": rules,
    }, problems


def load_source() -> str:
    return SOURCE.read_bytes().decode("utf-8")


def main() -> int:
    check = "--check" in sys.argv[1:]
    if not SOURCE.exists():
        print(f"missing source: {SOURCE}")
        return 1
    index, problems = build(load_source())
    if problems:
        print("RULE INDEX SOURCE SHAPE CHANGED:")
        for p in problems:
            print("  - " + p)
        return 1
    if check:
        if not INDEX.exists():
            print(f"missing index: {INDEX}")
            return 1
        current = json.loads(INDEX.read_text(encoding="utf-8"))
        if current == index:
            print(f"RULE INDEX OK (main={index['counts']['main']}, "
                  f"supplement={index['counts']['supplement']})")
            return 0
        print("RULE INDEX STALE - rerun tools/build_drama_rule_index.py")
        return 1
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"RULE INDEX WRITTEN {INDEX.relative_to(REPO_ROOT).as_posix()} "
          f"(main={index['counts']['main']}, supplement={index['counts']['supplement']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
