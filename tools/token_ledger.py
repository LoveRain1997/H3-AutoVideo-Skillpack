#!/usr/bin/env python3
"""按路线给必读文件记 token 账（core/quality/route-reading-contract.json）。

用法：
    python tools/token_ledger.py --tokenizer <tokenizer.json> [--route dance] [--json]
    H3AV_TOKENIZER=<tokenizer.json> python tools/token_ledger.py

为什么要有它：必读范围的真实成本是 token，不是字节。同一串字节，中文规则和
ASCII schema 的 token 数差一倍以上，字节数两者都说不清。“精简文档”的每一个
决定都先要有这个单位。

原则：
  - tokenizer 由调用方指定（--tokenizer 或 H3AV_TOKENIZER）。没有字节兜底，也没有
    内置估算：一个不声不响的替代口径比没有数字更糟。
  - 正文按 tools/reading_receipt.py 的同一口径读取（CRLF → LF），不加对话框架，
    所以账本和阅读回执描述的是同一份字节。
  - 需要 `tokenizers` 包；runner 的 venv 不带它，用带它的解释器运行。

退出码：0 正常；2 没有 tokenizer 或读不出来。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CONTRACT = Path("core/quality/route-reading-contract.json")
ENTRY = "SKILL.md"  # 宿主最先加载的入口索引；不属于任何路线的合同
RULE = "规则"
CONTRACT_KIND = "合同"
MATERIAL = "资料"
SCHEMA = "h3av-token-ledger/v1"


class NoTokenizer(RuntimeError):
    pass


def resolve_tokenizer(path: str | None) -> Path:
    raw = path or os.environ.get("H3AV_TOKENIZER", "")
    if not raw:
        raise NoTokenizer("未指定 tokenizer：传 --tokenizer <tokenizer.json> 或设置 H3AV_TOKENIZER；"
                          "本工具不退回字节估算")
    p = Path(raw).expanduser()
    if not p.is_file():
        raise NoTokenizer(f"tokenizer 文件不存在：{p}")
    return p


def load_counter(path: Path):
    """→ (count(text) -> int, vocab_size)。"""
    try:
        from tokenizers import Tokenizer
    except ImportError as exc:
        raise NoTokenizer("当前解释器没有 tokenizers 包：pip install tokenizers，"
                          "或换一个带它的解释器运行") from exc
    encode = Tokenizer.from_file(str(path)).encode

    def count(text: str) -> int:
        return len(encode(text, add_special_tokens=False).ids)

    return count, None


def normalized_text(path: Path) -> str:
    # 与 reading_receipt._normalized 同一口径：回执登记的是 CRLF 归一后的哈希
    return path.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")


def kind_of(rel: str) -> str:
    if rel.startswith("references/source-library/"):
        return MATERIAL
    if rel.startswith("schemas/"):
        return CONTRACT_KIND
    return RULE


def _row(rel: str, text: str, count) -> dict:
    return {"path": rel, "kind": kind_of(rel), "bytes": len(text.encode("utf-8")),
            "lines": len(text.splitlines()), "tokens": count(text)}


def _by_kind(rows: list[dict]) -> dict[str, int]:
    out = {RULE: 0, CONTRACT_KIND: 0, MATERIAL: 0}
    for r in rows:
        out[r["kind"]] += r["tokens"]
    return out


def ledger(repo: Path = REPO, count=None, routes: list[str] | None = None,
           tokenizer_path: Path | None = None) -> dict:
    """→ {tokenizer, entry, routes{name: {files, total_tokens, by_kind, entries[]}}, union}。"""
    repo = Path(repo)
    contract = json.loads((repo / CONTRACT).read_text(encoding="utf-8"))
    out_routes: dict[str, dict] = {}
    union: dict[str, dict] = {}
    for name, spec in (contract.get("routes") or {}).items():
        if routes and name not in routes:
            continue
        rows = []
        for item in spec.get("files") or []:
            rel = str(item.get("path") or "")
            row = _row(rel, normalized_text(repo / rel), count)
            row["why"] = item.get("why", "")
            rows.append(row)
            # 多条路线共用的文件（入口、合同）只进一次并集；share 属于单条路线，不带过去
            union.setdefault(rel, {k: v for k, v in row.items() if k != "why"})
        total = sum(r["tokens"] for r in rows)
        for r in rows:
            r["share"] = round(r["tokens"] / total, 4) if total else 0.0
        out_routes[name] = {"files": len(rows), "total_tokens": total, "by_kind": _by_kind(rows),
                            "entries": sorted(rows, key=lambda r: (-r["tokens"], r["path"]))}

    tk = {"path": str(tokenizer_path or ""), "sha256": "", "bytes": 0}
    if tokenizer_path:
        data = Path(tokenizer_path).read_bytes()
        tk.update(sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))
    entry = _row(ENTRY, normalized_text(repo / ENTRY), count) if (repo / ENTRY).is_file() else None
    union_rows = list(union.values())
    return {
        "schema": SCHEMA,
        "tokenizer": tk,
        "entry": entry,
        "routes": out_routes,
        "union": {"files": len(union_rows), "total_tokens": sum(r["tokens"] for r in union_rows),
                  "by_kind": _by_kind(union_rows)},
    }


def render(doc: dict) -> str:
    tk = doc["tokenizer"]
    out = [f"tokenizer: {tk.get('label') or Path(tk['path']).name}"
           f"  sha256:{(tk.get('sha256') or '')[:12]}",
           f"入口 {ENTRY}（不在合同内）: {doc['entry']['tokens']} tokens"]
    for name, r in doc["routes"].items():
        bk = r["by_kind"]
        out.append(f"\n路线 {name}: {r['files']} 个文件，{r['total_tokens']} tokens"
                   f"（{RULE} {bk[RULE]} / {CONTRACT_KIND} {bk[CONTRACT_KIND]} / {MATERIAL} {bk[MATERIAL]}）")
        out.append(f"  {'tokens':>8}  {'占比':>6}  类别  path")
        for e in r["entries"]:
            out.append(f"  {e['tokens']:>8}  {e['share']:6.1%}  {e['kind']}  {e['path']}")
    u = doc["union"]
    out.append(f"\n全部路线合计（去重）: {u['files']} 个文件，{u['total_tokens']} tokens")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="按路线给必读文件记 token 账")
    ap.add_argument("--tokenizer", help="tokenizer.json 路径；缺省读 H3AV_TOKENIZER")
    ap.add_argument("--label", help="报告里显示的 tokenizer 名称；缺省用文件名")
    ap.add_argument("--route", action="append", help="只统计这些路线（可重复）")
    ap.add_argument("--json", action="store_true", help="stdout 仅输出机器对象")
    args = ap.parse_args(argv)
    try:
        path = resolve_tokenizer(args.tokenizer)
        count, _ = load_counter(path)
    except NoTokenizer as exc:
        print(f"TOKEN LEDGER UNAVAILABLE: {exc}", file=sys.stderr)
        return 2
    doc = ledger(REPO, count, args.route, tokenizer_path=path)
    if args.label:
        doc["tokenizer"]["label"] = args.label
    print(json.dumps(doc, ensure_ascii=False, indent=2) if args.json else render(doc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
