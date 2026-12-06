#!/usr/bin/env python3
"""Unified lapian-knowledge search: rules / cases / blueprints / show / check.

Every result carries source_file, exact locator, original text or summary,
applicable situation and source status. Summaries locate only - the original
passage must be opened before a rule is cited as `direct`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REF = REPO / "skills/drama-director/references"
RULE_INDEX = REF / "rule-index.json"
CASE_INDEX = REF / "case-index.json"
BLUEPRINT_INDEX = REF / "blueprint-index.json"
ADAPTATION = REF / "lapian-adaptation-rules.md"

FIT_LEVELS = ("direct", "adapted", "inspiration_only", "rejected", "not_used")


def load(path: Path) -> dict:
    if not path.is_file():
        raise SystemExit(f"missing index: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def text_lines(path: Path) -> list[str]:
    p = REPO / path if not path.is_absolute() else path
    return p.read_text(encoding="utf-8").splitlines()


def excerpt(path: str, start: int, end: int | None, limit: int = 12) -> str:
    ls = text_lines(Path(path))
    end = end or min(start + limit - 1, len(ls))
    return "\n".join(ls[start - 1:min(end, len(ls))])


def search_rules(terms: list[str], group: str | None, limit: int) -> list[dict]:
    idx = load(RULE_INDEX)
    out = []
    for r in idx.get("rules", []):
        if group and r.get("group") != group:
            continue
        hay = " ".join(str(r.get(k) or "") for k in ("rule", "technique", "if", "then", "group_name"))
        if terms and not any(t.lower() in hay.lower() for t in terms):
            continue
        out.append({"id": r["id"], "category": "rule",
                    "source_file": idx.get("source", {}).get("file", "references/source-library/lapian-research/01_拍摄技巧总纲.md"),
                    "locator": f"line {r.get('line')}", "original": r.get("rule", ""),
                    "applicable": r.get("if", ""), "source_status": "source_locator_verified",
                    "fit": "needs_adaptation_check", "group": r.get("group")})
        if len(out) >= limit:
            break
    return out


def search_cases(terms: list[str], topic: str | None, limit: int) -> list[dict]:
    idx = load(CASE_INDEX)
    out = []
    for c in idx.get("cases", []):
        if topic and topic not in (c.get("topic_tags") or []):
            continue
        hay = c.get("title", "") + " " + " ".join(c.get("topic_tags") or [])
        if terms and not any(t.lower() in hay.lower() for t in terms):
            continue
        out.append({"id": c["id"], "category": "case", "source_file": c["source_file"],
                    "locator": f"lines {c['source_line_start']}-{c['source_line_end']}",
                    "summary": c["title"], "applicable": ", ".join(c.get("topic_tags") or []) or "unclassified",
                    "source_status": c.get("evidence_status", "unverified"),
                    "fit": "inspiration_only", "note": c.get("note", "")})
        if len(out) >= limit:
            break
    return out


def search_blueprints(terms: list[str], limit: int) -> list[dict]:
    idx = load(BLUEPRINT_INDEX)
    out = []
    for b in idx.get("blueprints", []):
        hay = b.get("title", "") + " " + " ".join(b.get("title_keywords") or [])
        if terms and not any(t.lower() in hay.lower() for t in terms):
            continue
        out.append({"id": b["id"], "category": "blueprint", "source_file": b["source_file"],
                    "locator": f"lines {b['source_line_start']}-{b['source_line_end']}",
                    "summary": b["title"], "applicable": b.get("title_keywords", []),
                    "source_status": "title_and_range_only", "fit": "inspiration_only",
                    "note": b.get("note", "")})
        if len(out) >= limit:
            break
    return out


def show(ident: str) -> dict | None:
    for fn, cat, key in ((RULE_INDEX, "rule", "rules"), (CASE_INDEX, "case", "cases"),
                         (BLUEPRINT_INDEX, "blueprint", "blueprints")):
        idx = load(fn)
        for item in idx.get(key, []):
            if item.get("id") != ident:
                continue
            src = item.get("source_file") or idx.get("source", {}).get("file", "")
            loc = item.get("line") or item.get("source_line_start")
            return {"id": ident, "category": cat, "entry": item,
                    "original_excerpt": excerpt(src, int(loc), item.get("source_line_end")) if src and loc else ""}
    return None


def check() -> int:
    for fn in (RULE_INDEX, CASE_INDEX, BLUEPRINT_INDEX):
        idx = load(fn)
        print(f"{fn.name}: {idx.get('count', len(idx.get('rules', idx.get('cases', idx.get('blueprints', [])))))} entries, schema={idx.get('schema')}")
    if not ADAPTATION.is_file():
        print("MISSING lapian-adaptation-rules.md")
        return 1
    print("adaptation layer: present")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("rules"); p.add_argument("terms", nargs="*"); p.add_argument("--group"); p.add_argument("--limit", type=int, default=20)
    p = sub.add_parser("cases"); p.add_argument("terms", nargs="*"); p.add_argument("--topic"); p.add_argument("--limit", type=int, default=20)
    p = sub.add_parser("blueprints"); p.add_argument("terms", nargs="*"); p.add_argument("--limit", type=int, default=20)
    p = sub.add_parser("show"); p.add_argument("id")
    sub.add_parser("check")
    a = ap.parse_args()
    if a.cmd == "check":
        return check()
    if a.cmd == "show":
        found = show(a.id)
        if not found:
            print(f"not found: {a.id}")
            return 1
        print(json.dumps(found, ensure_ascii=False, indent=2))
        return 0
    if a.cmd == "rules":
        results = search_rules(a.terms, a.group, a.limit)
    elif a.cmd == "cases":
        results = search_cases(a.terms, a.topic, a.limit)
    else:
        results = search_blueprints(a.terms, a.limit)
    print(json.dumps({"query": {"cmd": a.cmd, "terms": getattr(a, "terms", [])},
                      "count": len(results), "results": results,
                      "note": "摘要仅用于定位；引用规则前必须打开原文对应段落。"},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
