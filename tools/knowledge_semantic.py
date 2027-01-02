# -*- coding: utf-8 -*-
"""Semantic knowledge units, taxonomy mapping and local HNSW retrieval.

Single sources:
* ``core/quality/route-reading-contract.json`` ``progressive.knowledge_architecture.semantic``
  declares the 17-domain taxonomy, HNSW parameters, embedding model and exact
  path/locator -> domain metadata assignments (never prose keyword matching).
* ``knowledge_architecture`` resolves four-state authorization and ``related``
  edges live at query time from project ``knowledge_policy``.

Original knowledge stays in its one Markdown file. Persisted units hold locators,
line spans and a short locator excerpt, never a second copy of the full prose.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import statistics
import time
import uuid
from pathlib import Path

import numpy as np

import knowledge_architecture as ka
from knowledge_hnsw import HNSWIndex

SCHEMA = "knowledge-semantic/v1"
STATE_PRIORITY = ("excluded", "selected", "required", "available", "incompatible")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_ITEM_LINE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_COMMENT_LINE = re.compile(r"^\s*<!--.*-->\s*$")


def semantic_cfg(contract=None) -> dict:
    return ka.architecture(contract).get("semantic", {})


def domain_name_map(contract=None) -> dict[str, str]:
    return {row["id"]: row["name"] for row in semantic_cfg(contract).get("domains", [])
            if isinstance(row, dict) and row.get("id") and row.get("name")}


def _canonical_sha(obj) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def corpus_paths(contract=None, *, corpus_root: Path | None = None) -> list[str]:
    contract = ka._contract(contract)
    prog = ka.progressive(contract)
    cfg = semantic_cfg(contract)
    base = Path(corpus_root).resolve() if corpus_root else ka.REPO.resolve()
    corpus_cfg = cfg.get("corpus") or {}
    excluded = set(corpus_cfg.get("exclude_paths") or [])
    excluded_prefixes = tuple(corpus_cfg.get("exclude_prefixes") or ())

    def is_excluded(rel: str) -> bool:
        return rel in excluded or any(rel.startswith(prefix) for prefix in excluded_prefixes)

    out: list[str] = []
    if corpus_cfg.get("include_knowledge_entries", True):
        for entry in (prog.get("knowledge_entries") or {}).values():
            for p in ka.entry_paths(entry):
                if p not in out and not is_excluded(p):
                    out.append(p)
    for lib in (prog.get("knowledge_libraries") or {}).values():
        for p in lib.get("files") or []:
            if p not in out and not is_excluded(p):
                out.append(p)
    for p in corpus_cfg.get("extra_paths") or []:
        if p not in out and not is_excluded(p):
            out.append(p)
    exclude_names = set(corpus_cfg.get("exclude_names") or ["README.md"])
    for d in corpus_cfg.get("include_dirs") or []:
        d_abs = (base / d).resolve()
        if not d_abs.is_relative_to(base) or not d_abs.is_dir():
            continue
        for md in sorted(d_abs.rglob("*.md")):
            if md.name in exclude_names:
                continue
            rel = md.relative_to(base).as_posix()
            if rel not in out and not is_excluded(rel):
                out.append(rel)
    return out


def _rules_for_file(path: str, cfg: dict) -> list[dict]:
    """Exact path rules override directory prefix defaults for a file.

    Directory prefix domains are explicitly declared by maintainers (never guessed
    from prose keywords), so a new Markdown dropped into a declared directory gets
    classified without editing JSON per file.
    """
    rules = cfg.get("domain_assignments") or []
    exact = [r for r in rules if r.get("path") == path]
    if exact:
        return exact
    return [r for r in rules if r.get("prefix") and path.startswith(r["prefix"])]


def unit_classification(path: str, locator: str, cfg: dict, taxonomy_order: dict[str, int]):
    domains: set[str] = set()
    provider = "general"
    for rule in _rules_for_file(path, cfg):
        if "locator" in rule and rule["locator"] != locator:
            continue
        domains.update(rule.get("domains") or [])
        if rule.get("provider"):
            provider = rule["provider"]
    ordered = sorted(domains, key=lambda d: (taxonomy_order.get(d, 999), d))
    return ordered, provider


_AUTHORITY = {"原理": "technique", "实测案例": "case_evidence", "候选": "hypothesis",
              "失败观察": "failure_observation", "已淘汰": "retired"}


def _parse_headings(lines: list[str]) -> list[dict]:
    raw_headings = []
    fence = None
    for idx, line in enumerate(lines):
        fm = _FENCE.match(line)
        if fm:
            marker = fm.group(1)
            if fence is None:
                fence = marker
            elif line.strip().startswith(fence[0]) and len(line.strip()) >= len(fence) and line.strip().strip(fence[0]) == "":
                fence = None
            continue
        if fence is not None:
            continue
        m = _HEADING.match(line)
        if m:
            raw = line.strip()
            clean = m.group(2).strip()
            raw_headings.append({"level": len(m.group(1)), "locator": raw, "title": clean, "start_line": idx + 1})

    # Section end via level stack; own_end via immediate next heading.
    stack: list[dict] = []
    n = len(lines)
    for i, h in enumerate(raw_headings):
        while stack and stack[-1]["level"] >= h["level"]:
            stack.pop()["section_end_line"] = h["start_line"] - 1
        h["ancestors"] = [x["title"] for x in stack if x["level"] >= 2]
        h["authority"] = stack[-1]["authority"] if stack else None
        # Only explicit editorial metadata immediately below the heading.
        for j in range(h["start_line"], n):
            row = lines[j].strip()
            if not row:
                continue
            if row.startswith("> 知识性质："):
                kind = row.removeprefix("> 知识性质：").strip()
                if kind not in _AUTHORITY:
                    raise ValueError(f"{h['locator']}:{j + 1} 未知知识性质 {kind}")
                h["authority"] = _AUTHORITY[kind]
            elif row.startswith("> 适用问题："):
                h["context"] = row.removeprefix("> 适用问题：").strip()
            else:
                break
        stack.append(h)
    while stack:
        stack.pop()["section_end_line"] = n
    for i, h in enumerate(raw_headings):
        h["own_end_line"] = (raw_headings[i + 1]["start_line"] - 1
                             if i + 1 < len(raw_headings) else n)
    return raw_headings


def _line_blocks(lines: list[str], start: int, end: int, soft_max: int) -> list[tuple[int, int, str]]:
    """Group own-body lines into natural blocks (paragraphs, lists, tables, code).

    ``start``/``end`` are inclusive 1-based line numbers. Fenced code blocks (including
    verbatim prompt examples and configs) are atomic and never split internally. Outside
    code blocks, never cuts mid-block at a fixed character stride: oversized multi-item
    blocks split only at item/row boundaries, and a single giant line splits only at
    sentence punctuation.
    """
    blocks: list[tuple[int, int, list[str], bool]] = []
    cur: list[str] = []
    cur_start = start
    fence = None
    cur_is_code = False

    def flush():
        nonlocal cur, cur_is_code
        if cur:
            blocks.append((cur_start, cur_start + len(cur) - 1, cur, cur_is_code))
            cur = []
            cur_is_code = False

    for ln in range(start, end + 1):
        line = lines[ln - 1]
        fm = _FENCE.match(line)
        if fm:
            tok = fm.group(1)
            if fence is None:
                fence = tok
            elif line.strip().startswith(fence[0]) and line.strip().strip(fence[0]) == "":
                fence = None
        is_blank = not line.strip()
        if is_blank and fence is None:
            flush()
            continue
        if _COMMENT_LINE.match(line) or line.strip() == "---":
            flush()
            continue
        if not cur:
            cur_start = ln
            cur_is_code = fence is not None
        cur.append(line)
    flush()

    sized: list[tuple[int, int, str]] = []
    for s, e, blines, is_code in blocks:
        text = "\n".join(blines).strip()
        if not text:
            continue
        if is_code or len(text) <= int(soft_max * 1.5):
            sized.append((s, e, text))
            continue
        # Oversized block: pack whole list items / table rows together.
        group: list[str] = []
        gs = s
        gchars = 0

        def gflush():
            nonlocal group, gchars
            if group:
                sized.append((gs, gs + len(group) - 1, "\n".join(group).strip()))
                group = []
                gchars = 0

        for offset, ln_text in enumerate(blines):
            is_item = bool(_ITEM_LINE.match(ln_text) or ln_text.lstrip().startswith("|"))
            ln_chars = len(ln_text) + 1
            if group and ((is_item and gchars + ln_chars > soft_max) or gchars + ln_chars > int(soft_max * 1.5)):
                gflush()
            if not group:
                gs = s + offset
            group.append(ln_text)
            gchars += ln_chars
        gflush()

    # Any still-oversized single-line text splits only on sentence punctuation.
    final: list[tuple[int, int, str]] = []
    for s, e, text in sized:
        if len(text) <= soft_max or s != e:
            final.append((s, e, text))
            continue
        sentences = re.split(r"(?<=[。！？.!?])", text)
        buf = ""
        for sent in sentences:
            if buf and len(buf) + len(sent) > soft_max:
                final.append((s, e, buf.strip()))
                buf = sent
            else:
                buf += sent
        if buf.strip():
            final.append((s, e, buf.strip()))
    return final


def _excerpt_of(text: str, limit: int = 200) -> str:
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(("#", "|", "```", ">")):
            continue
        s = re.sub(r"^[-*+]\s+|^\d+[.)]\s+", "", s)
        s = re.sub(r"[*`]+", "", s)
        if len(s) >= 12:
            return s[:limit]
    compact = re.sub(r"\s+", " ", text).strip()
    return compact[:limit]


_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_ASCII_WORD = re.compile(r"[a-z0-9]+")
_LEXICAL_STOP = frozenset({
    "什么", "怎么", "可以", "一个", "这个", "那个", "我们", "你们", "他们",
    "以及", "或者", "如果", "因为", "所以", "但是", "进行", "通过", "如何",
    "the", "and", "for", "with", "from", "into", "that", "this", "are", "is",
    "of", "to", "in", "on", "a", "an", "or", "as", "it", "be", "by", "not",
})


def _lexical_tokens(text: str) -> list[str]:
    """Deterministic CJK bigram + ASCII word tokens for exact/lexical recall."""
    text = str(text or "").lower()
    tokens: set[str] = set()
    for run in _CJK_RUN.findall(text):
        if len(run) == 1:
            tokens.add(run)
        else:
            tokens.update(run[i:i + 2] for i in range(len(run) - 1))
    for word in _ASCII_WORD.findall(text):
        if len(word) >= 2:
            tokens.add(word)
    return sorted(t for t in tokens if t not in _LEXICAL_STOP)


def _lexical_hits(units: list[dict], allowed: np.ndarray, queries: list[str],
                  limit: int, rrf_k: float) -> list[list[tuple[int, float]]]:
    """Rank allowed units by IDF-weighted lexical overlap plus exact-phrase bonus.

    This is a deterministic exact-term channel complementary to vector recall: it
    prevents rare names/prop terms from being lost by semantic compression, while
    IDF and a bounded RRF weight keep generic overlapping words from dominating.
    """
    allowed_ids = [i for i in range(len(units)) if bool(allowed[i])]
    if not allowed_ids:
        return [[] for _ in queries]
    docs: list[set[str]] = []
    for i in allowed_ids:
        tokens = units[i].get("lexical_tokens")
        if tokens is None:
            tokens = _lexical_tokens(f"{units[i].get('title', '')}\n{units[i].get('heading_path', '')}\n"
                                     f"{units[i].get('excerpt', '')}")
        docs.append(set(tokens))
    df: dict[str, int] = {}
    for dtokens in docs:
        for token in dtokens:
            df[token] = df.get(token, 0) + 1
    n_docs = len(allowed_ids)
    idf = {t: float(np.log((n_docs + 1.0) / (c + 1.0)) + 1.0) for t, c in df.items()}
    per_query: list[list[tuple[int, float]]] = []
    for query in queries:
        q_tokens = _lexical_tokens(query)
        if not q_tokens:
            per_query.append([])
            continue
        q_total = sum(idf.get(t, 0.0) for t in q_tokens) or 1.0
        q_lower = re.sub(r"\s+", " ", query).strip().lower()
        scored: list[tuple[int, float]] = []
        for pos, i in enumerate(allowed_ids):
            matched = [t for t in q_tokens if t in docs[pos]]
            if not matched:
                continue
            raw = sum(idf.get(t, 0.0) for t in matched)
            u = units[i]
            hay = f"{u.get('title', '')}\n{u.get('heading_path', '')}\n{u.get('excerpt', '')}".lower()
            if len(q_lower) >= 3 and q_lower in hay:
                raw += q_total * 0.8
            title_tokens = set(_lexical_tokens(f"{u.get('title', '')} {u.get('heading_path', '')}"))
            if any(t in title_tokens for t in matched):
                raw *= 1.35
            scored.append((i, raw / q_total))
        scored.sort(key=lambda item: (-item[1], item[0]))
        per_query.append(scored[:max(1, int(limit))])
    return per_query


def extract_units(contract=None, *, include_body: bool = True,
                  corpus_root: Path | None = None) -> list[dict]:
    contract = ka._contract(contract)
    base = Path(corpus_root).resolve() if corpus_root else ka.REPO.resolve()
    cfg = semantic_cfg(contract)
    unit_cfg = cfg.get("unitization") or {}
    soft_max = int(unit_cfg.get("soft_max_chars", 2200))
    min_body = int(unit_cfg.get("min_body_chars", 50))
    taxonomy_order = {d: i for i, d in enumerate(domain_name_map(contract))}
    ents = ka.entries(contract)
    units: list[dict] = []

    for rel in corpus_paths(contract, corpus_root=corpus_root):
        full = (base / rel).resolve()
        if not full.is_relative_to(base) or not full.is_file():
            raise ValueError(f"semantic corpus file missing: {rel}")
        data = full.read_bytes().replace(b"\r\n", b"\n")
        sha = hashlib.sha256(data).hexdigest()
        text = data.decode("utf-8-sig")
        lines = text.splitlines()
        headings = _parse_headings(lines)
        eids = ka.entries_for_path(rel, contract)
        layers = {ents[e].get("layer", "") for e in eids if e in ents}
        layer = next((lv for lv in ("L1", "L2", "L3") if lv in layers), "")
        kind_hint = "case" if any(ents[e].get("case") for e in eids if e in ents) else "creative_method"
        authority = "case_evidence" if kind_hint == "case" else (
            "scoped_style" if any(ents[e].get("style") for e in eids if e in ents) else "technique")

        by_start = {hh["start_line"]: hh for hh in headings}
        ordered_starts = sorted(by_start)
        for h in headings:
            parent_h = None
            for s0 in reversed([x for x in ordered_starts if x < h["start_line"]]):
                cand = by_start[s0]
                if cand["level"] < h["level"] and cand["section_end_line"] >= h["section_end_line"]:
                    parent_h = cand
                    break
            parent_locator = parent_h["locator"] if parent_h else h["locator"]
            parent_title = parent_h["title"] if parent_h else h["title"]
            if h["start_line"] >= h["own_end_line"]:
                continue
            blocks = _line_blocks(lines, h["start_line"] + 1, h["own_end_line"], soft_max)
            if not blocks:
                continue
            has_children = h["own_end_line"] < h["section_end_line"]
            parts: list[list[tuple[int, int, str]]] = []
            cur: list[tuple[int, int, str]] = []
            cur_chars = 0
            for blk in blocks:
                bchars = len(blk[2])
                if cur and cur_chars + bchars + 2 > soft_max:
                    parts.append(cur)
                    cur, cur_chars = [], 0
                cur.append(blk)
                cur_chars += bchars + 2
            if cur:
                parts.append(cur)

            domains, provider = unit_classification(rel, h["locator"], cfg, taxonomy_order)
            crumb = h["ancestors"] + [h["title"]]
            crumb_text = " > ".join(crumb)
            for pi, part in enumerate(parts, 1):
                body = "\n\n".join(p[2] for p in part)
                if len(body) < min_body:
                    continue
                part_start = part[0][0]
                part_end = part[-1][1]
                uid_seed = f"{rel}:{part_start}:{h['locator']}:{pi}"
                u = {
                    "unit_id": hashlib.sha256(uid_seed.encode("utf-8")).hexdigest()[:16],
                    "title": h["title"],
                    "locator": h["locator"],
                    "section_locator": h["locator"],
                    "parent_locator": parent_locator,
                    "parent_title": parent_title,
                    "parent_path": rel,
                    "heading_path": crumb_text,
                    "path": rel,
                    "start_line": part_start,
                    "end_line": part_end,
                    "section_end_line": h["section_end_line"],
                    "section_start_line": h["start_line"],
                    "parent_start_line": (parent_h or h)["start_line"],
                    "parent_end_line": (parent_h or h)["section_end_line"],
                    "part": pi,
                    "part_count": len(parts),
                    "domains": domains,
                    "provider": provider,
                    "entry_ids": list(eids),
                    "layer": layer,
                    "kind_hint": kind_hint,
                    "authority": h["authority"] or authority,
                    "source_sha256": sha,
                    "excerpt": _excerpt_of(body),
                    "lexical_tokens": _lexical_tokens(f"{h['title']}\n{crumb_text}\n{body}"),
                }
                if include_body:
                    domain_labels = [domain_name_map(contract).get(d, d) for d in domains]
                    context = h.get("context") if pi > 1 else None
                    u["_embed_text"] = (
                        f"知识域：{'、'.join(domain_labels)}\n"
                        f"章节：{crumb_text}\n\n" + (context + "\n" if context else "") + body)
                units.append(u)
    return units


def vector_namespace(cfg: dict) -> str:
    """Invalidate local vectors when the actual encoder changes, even on mutable revisions."""
    from knowledge_embed import model_dir_for
    emb = cfg.get("embedding") or {}
    model = model_dir_for(emb)
    files = {}
    for name in (emb.get("model_file"), "tokenizer.json", "tokenizer_config.json"):
        if name and (model / name).is_file():
            stat = (model / name).stat()
            files[name] = (stat.st_size, stat.st_mtime_ns, stat.st_ino)
    versions = {}
    for package in ("onnxruntime", "onnxruntime-gpu", "tokenizers"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            pass
    return _canonical_sha({
        "encoder_files": files, "runtime": versions, "processor": platform.processor(),
        "max_seq_length": emb.get("max_seq_length", 1024),
        "repo": emb.get("repo"),
        "revision": emb.get("revision", "main"),
        "model_file": emb.get("model_file"),
        "dimension": int(emb.get("dimension", 1024)),
        "embed_version": int(emb.get("embed_version", 1)),
        "pooling": "last-token-unpadded-solo-v2",
    })[:32]


def index_compat(contract=None) -> dict:
    """All parameters that invalidate vectors or graph structure when changed."""
    cfg = semantic_cfg(contract)
    emb = cfg.get("embedding") or {}
    hnsw = cfg.get("hnsw") or {}
    return {
        "schema": cfg.get("schema"),
        "metric": cfg.get("metric", hnsw.get("metric", "cosine")),
        "namespace": vector_namespace(cfg),
        "dimension": int(emb.get("dimension", 1024)),
        "unitization": cfg.get("unitization") or {},
        "hnsw_m": int(hnsw.get("M", 16)),
        "hnsw_ef_construction": hnsw.get("ef_construction", 200),
        "section_format": 4,
    }


def corpus_fingerprint(contract=None, *, corpus_root: Path | None = None) -> tuple[str, dict[str, str]]:
    contract = ka._contract(contract)
    cfg = semantic_cfg(contract)
    base = Path(corpus_root).resolve() if corpus_root else ka.REPO.resolve()
    entries = ka.entries(contract)
    file_hashes = {}
    for rel in corpus_paths(contract, corpus_root=corpus_root):
        p = base / rel
        if not p.is_file():
            file_hashes[rel] = "MISSING"
            continue
        data = p.read_bytes().replace(b"\r\n", b"\n")
        file_hashes[rel] = hashlib.sha256(data).hexdigest()
    fp = _canonical_sha({
        "files": file_hashes,
        "classification": [cfg.get("domains"), cfg.get("domain_assignments")],
        "entries": {rel: [(eid, bool(entries[eid].get("case")),
                            bool(entries[eid].get("style")))
                           for eid in ka.entries_for_path(rel, contract)] for rel in file_hashes},
        "compat": index_compat(contract),
    })
    return fp, file_hashes


def index_dir() -> Path:
    from knowledge_embed import cache_root
    return cache_root() / "index"


INDEX_MANIFEST_SCHEMA = "knowledge-index-manifest/v1"
INDEX_BUNDLE_FILES = ("graph.npz", "graph.json", "units.json", "manifest.json")


class _IndexLock:
    """Cross-process exclusive mutex on the derived index directory (no daemon)."""

    def __init__(self, idir: Path, timeout: float = 240.0):
        self.idir = Path(idir)
        self.path = self.idir.parent / (self.idir.name + ".lock")
        self.timeout = float(timeout)
        self._fd: int | None = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fd = os.open(str(self.path), os.O_CREAT | os.O_RDWR, 0o666)
        deadline = time.monotonic() + self.timeout
        if os.name == "nt":
            import msvcrt
            while True:
                try:
                    os.lseek(self._fd, 0, os.SEEK_SET)
                    msvcrt.locking(self._fd, msvcrt.LK_NBLCK, 1)
                    return self
                except OSError:
                    if time.monotonic() >= deadline:
                        os.close(self._fd)
                        self._fd = None
                        raise RuntimeError(f"knowledge index lock timeout: {self.path}")
                    time.sleep(0.1)
        import fcntl
        while True:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.monotonic() >= deadline:
                    os.close(self._fd)
                    self._fd = None
                    raise RuntimeError(f"knowledge index lock timeout: {self.path}")
                time.sleep(0.1)

    def __exit__(self, *exc):
        if self._fd is None:
            return False
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(self._fd, 0, os.SEEK_SET)
                msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._fd, fcntl.LOCK_UN)
        finally:
            os.close(self._fd)
            self._fd = None
        return False


def _load_graph_class():
    return HNSWIndex


def _inspect_bundle(idir: Path) -> tuple[str, dict, list[dict], str, HNSWIndex | None]:
    """Validate bundle shape/consistency without trusting manifest alone.

    Returns (bundle_state, manifest, units, detail, graph) where bundle_state is
    'missing', 'corrupt' or 'ok'.
    """
    idir = Path(idir)
    if not all((idir / f).is_file() for f in INDEX_BUNDLE_FILES):
        return "missing", {}, [], "index bundle files missing", None
    try:
        manifest = json.loads((idir / "manifest.json").read_text(encoding="utf-8"))
        units = json.loads((idir / "units.json").read_text(encoding="utf-8"))
        if manifest.get("schema") != INDEX_MANIFEST_SCHEMA or not isinstance(units, list):
            return "corrupt", {}, [], "manifest schema or units list invalid", None
        graph = HNSWIndex.load(idir / "graph.npz", idir / "graph.json")
        if len(units) != len(graph.vectors) or manifest.get("units") != len(units):
            return "corrupt", manifest, units, (
                f"units({len(units)})/manifest({manifest.get('units')})/vectors({len(graph.vectors)}) mismatch"), None
        if len(graph.graph) != len(units):
            return "corrupt", manifest, units, "graph adjacency count mismatch", None
        return "ok", manifest, units, "", graph
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        return "corrupt", {}, [], f"{type(exc).__name__}: {exc}", None


def check_semantic_config(contract=None) -> list[dict]:
    doc = ka._contract(contract)
    cfg = semantic_cfg(doc)
    issues: list[dict] = []
    if not isinstance(cfg, dict) or cfg.get("schema") != SCHEMA:
        return [ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                          f"knowledge_architecture.semantic.schema 必须为 {SCHEMA}")]
    metric = cfg.get("metric", (cfg.get("hnsw") or {}).get("metric", "cosine"))
    hnsw = cfg.get("hnsw") or {}
    if metric != "cosine" or hnsw.get("metric", "cosine") != "cosine":
        issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL, "HNSW metric 必须为 cosine"))
    for key, low in (("M", 2), ("ef_construction", 1), ("ef_search", 1), ("top_k", 1)):
        val = hnsw.get(key)
        if not isinstance(val, int) or isinstance(val, bool) or val < low:
            issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL, f"hnsw.{key} 必须为 >= {low} 的整数"))
    emb = cfg.get("embedding") or {}
    for key in ("repo", "model_file"):
        if not emb.get(key):
            issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL, f"embedding.{key} 不能为空"))
    files = emb.get("files") or []
    if not files or not any(str(x).endswith(".onnx") for x in files):
        issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL, "embedding.files 须包含模型 .onnx 文件"))

    domain_rows = cfg.get("domains") or []
    ids = [r.get("id") for r in domain_rows if isinstance(r, dict)]
    names = [r.get("name") for r in domain_rows if isinstance(r, dict)]
    if not domain_rows or len(ids) != len(domain_rows) or len(set(ids)) != len(ids) \
            or any(not isinstance(n, str) or not n for n in names) or len(set(names)) != len(names):
        issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL, "domains 必须是非空且 id/name 均唯一的列表"))
    domain_set = set(ids)

    paths = corpus_paths(doc)
    path_set = set(paths)
    mapped_paths = set()
    mapped_paths = set()
    prefix_rules = []
    for d in (cfg.get("corpus") or {}).get("include_dirs") or []:
        pd = (ka.REPO / d).resolve()
        if Path(d).is_absolute() or ".." in Path(d).parts or not pd.is_relative_to(ka.REPO.resolve()) or not pd.is_dir():
            issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                    f"corpus.include_dirs 目录不存在或越界：{d}"))
    for rule in cfg.get("domain_assignments") or []:
        rpath = rule.get("path")
        rprefix = rule.get("prefix")
        rdoms = rule.get("domains")
        if (rpath is None) == (rprefix is None):
            issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                    "domain_assignments 每条规则须且只须含 path 或 prefix 之一"))
            continue
        if rprefix is not None:
            if "locator" in rule:
                issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                        f"prefix 规则不支持 locator：{rprefix}"))
            pdir = (ka.REPO / rprefix).resolve()
            if not rprefix.endswith("/") or not pdir.is_relative_to(ka.REPO.resolve()) or not pdir.is_dir():
                issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                        f"prefix 目录无效（须为仓库内以 / 结尾的目录）：{rprefix}"))
            else:
                prefix_rules.append(rprefix)
        elif rpath not in path_set:
            issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                    f"domain_assignments 路径不在语义语料内：{rpath}"))
        else:
            mapped_paths.add(rpath)
        if not isinstance(rdoms, list) or not rdoms or any(d not in domain_set for d in rdoms):
            issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                    f"domain_assignments 含未知/空知识域：{rpath or rprefix} -> {rdoms}"))
        if rpath and "locator" in rule:
            loc = rule["locator"]
            target = ka.chapter_source({"path": rpath, "locator": loc}) if rpath in path_set else {}
            if target.get("status") == "locator_unresolved" or not target.get("sha256"):
                issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                        f"domain_assignments.locator 未命中章节：{rpath} -> {loc}"))
    for rel in paths:
        p = ka.REPO / rel
        if Path(rel).is_absolute() or ".." in Path(rel).parts or not p.is_file():
            issues.append(ka._issue("E_KNOWLEDGE_FILE_MISSING", rel, f"语义语料文件不存在或越界：{rel}"))
        if rel not in mapped_paths and not any(rel.startswith(pr) for pr in prefix_rules):
            issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                    f"语义语料文件缺少知识域分类（无 path 或目录 prefix 规则）：{rel}"))
    ret = cfg.get("retrieval") or {}
    if ret.get("backend", "exact") not in ("exact", "hnsw"):
        issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                "retrieval.backend 必须是 exact 或 hnsw"))
    for key, lo, hi in (("rrf_k", 1, 10000), ("mmr_lambda", 0.0, 1.0), ("parent_max_chars", 1, 100000),
                        ("lexical_weight", 0.0, 2.0)):
        if key in ret and (not isinstance(ret[key], (int, float)) or isinstance(ret[key], bool)
                           or not (lo <= float(ret[key]) <= hi)):
            issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                    f"retrieval.{key} 取值超出允许范围 [{lo}, {hi}]"))
    for rel in (cfg.get("corpus") or {}).get("extra_paths") or []:
        if rel in set((cfg.get("corpus") or {}).get("exclude_paths") or []):
            issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                    f"corpus.extra_paths 仍包含已排除文件：{rel}"))
    return issues


def index_status(contract=None, *, index_path: Path | None = None, _bundle=None,
                 corpus_root: Path | None = None) -> dict:
    from knowledge_embed import model_dir_for
    cfg = semantic_cfg(contract)
    idir = Path(index_path) if index_path else index_dir()
    mdir = model_dir_for(cfg.get("embedding") or {})
    fp, _ = corpus_fingerprint(contract, corpus_root=corpus_root)
    bundle_state, manifest, _, detail, _ = _bundle or _inspect_bundle(idir)
    current = index_compat(contract)
    compatible = manifest.get("index_compat") == current
    model_ok = (mdir / (cfg.get("embedding") or {}).get("model_file", "")).is_file() \
        and (mdir / "tokenizer.json").is_file()

    if bundle_state == "missing":
        state = "not_built"
    elif bundle_state == "corrupt":
        state = "corrupt"
    elif not compatible:
        state = "incompatible"
        previous = manifest.get("index_compat")
        previous = previous if isinstance(previous, dict) else {}
        changed = sorted(k for k in set(previous) | set(current) if previous.get(k) != current.get(k))
        detail = "索引配置变化：" + ", ".join(changed) + "。重建前请使用原文导航。"
    elif manifest.get("fingerprint") != fp:
        state = "stale"
    else:
        state = "ready"

    return {
        "status": state,
        "cache_dir": str(idir),
        "model_dir": str(mdir),
        "model_ready": model_ok,
        "model_repo": (cfg.get("embedding") or {}).get("repo"),
        "fingerprint": fp,
        "built_fingerprint": manifest.get("fingerprint"),
        "index_compat_match": compatible,
        "units": manifest.get("units"),
        "source_files": manifest.get("source_files"),
        "hnsw": cfg.get("hnsw"),
        "build_command": "python scripts/h3av.py knowledge index --build",
        "rebuild_command": "python scripts/h3av.py knowledge index --rebuild",
        "detail": detail,
        "model_download_hint": "knowledge index --build 会自动下载缺失的本地 ONNX 模型（默认 hf-mirror.com）",
    }


def _default_embedder(emb_cfg: dict):
    from knowledge_embed import Qwen3OnnxEmbedder, ensure_model_files
    mdir = ensure_model_files(emb_cfg, progress=None)
    return Qwen3OnnxEmbedder(mdir, emb_cfg)


def build_index(*, force: bool = False, rebuild: bool = False, progress=None,
                contract=None, index_path: Path | None = None, embedder=None,
                corpus_root: Path | None = None, max_attempts: int = 3) -> dict:
    """Incrementally encode changed text hashes, rebuild clean HNSW graph, atomically publish.

    ``rebuild=True`` re-encodes every unit even if cached (model migration / repair).
    Raises RuntimeError if concurrent writers keep changing corpus fingerprints.
    """
    idir = Path(index_path) if index_path else index_dir()
    with _IndexLock(idir):
        return _build_index_locked(force=force, rebuild=rebuild, progress=progress,
                                   contract=contract, idir=idir, embedder=embedder,
                                   corpus_root=corpus_root, max_attempts=max_attempts)


def _build_index_locked(*, force: bool, rebuild: bool, progress, contract,
                        idir: Path, embedder, corpus_root: Path | None,
                        max_attempts: int) -> dict:
    from knowledge_embed import VectorCache
    cfg = semantic_cfg(contract)
    if contract is None:
        issues = check_semantic_config(None)
        if issues:
            raise ValueError("semantic config invalid: " + "; ".join(i["reason"] for i in issues[:3]))
    st0 = index_status(contract, index_path=idir, corpus_root=corpus_root)
    if st0["status"] == "ready" and not force and not rebuild:
        return {**st0, "rebuilt": False, "reencoded": 0, "cache_hits": st0.get("units") or 0,
                "pruned_vectors": 0, "message": "索引已与当前知识原文指纹一致，无需重建"}

    emb_cfg = cfg["embedding"]
    emb = embedder if embedder is not None else _default_embedder(emb_cfg)
    hcfg = cfg["hnsw"]
    cache_path = idir.parent / "vector_cache.npz"
    vcache = VectorCache(cache_path, namespace=vector_namespace(cfg))

    started = time.time()
    last_err = None
    for attempt in range(1, max(1, int(max_attempts)) + 1):
        t_attempt = time.time()
        fp_start, hashes_start = corpus_fingerprint(contract, corpus_root=corpus_root)
        units = extract_units(contract, include_body=True, corpus_root=corpus_root)
        uncategorized = [u["unit_id"] for u in units if not u["domains"]]
        if uncategorized:
            raise ValueError(f"{len(uncategorized)} 个知识单元缺少知识域分类（如 {uncategorized[:3]}）")
        fp_after_extract, _ = corpus_fingerprint(contract, corpus_root=corpus_root)
        if fp_after_extract != fp_start:
            last_err = "corpus changed during unit extraction"
            continue

        t_emb0 = time.time()
        vectors = vcache.encode_with_cache([u["_embed_text"] for u in units], emb,
                                           use_cache=not rebuild)
        emb_seconds = round(time.time() - t_emb0, 3)

        t_g0 = time.time()
        graph = HNSWIndex(vectors, m=int(hcfg["M"]), ef_construction=int(hcfg["ef_construction"]),
                          ef_search=int(hcfg["ef_search"]))
        graph_seconds = round(time.time() - t_g0, 3)

        fp_end, hashes_end = corpus_fingerprint(contract, corpus_root=corpus_root)
        if fp_end != fp_start or hashes_end != hashes_start:
            last_err = "corpus changed while building vectors/graph"
            continue

        staging = idir.parent / f"{idir.name}.staging.{uuid.uuid4().hex[:8]}"
        backup = idir.parent / f"{idir.name}.old.{uuid.uuid4().hex[:8]}"
        staging.mkdir(parents=True, exist_ok=False)
        try:
            graph.save(staging / "graph.npz", staging / "graph.json")
            clean_units = [{k: v for k, v in u.items() if k != "_embed_text"} for u in units]
            (staging / "units.json").write_text(json.dumps(clean_units, ensure_ascii=False),
                                               encoding="utf-8")
            manifest = {
                "schema": INDEX_MANIFEST_SCHEMA,
                "fingerprint": fp_start,
                "index_compat": index_compat(contract),
                "files": hashes_start,
                "units": len(units),
                "source_files": len(hashes_start),
                "domains": sorted({d for u in units for d in u["domains"]}),
                "model": {"repo": emb_cfg["repo"], "revision": emb_cfg.get("revision", "main"),
                          "model_file": emb_cfg["model_file"], "dimension": vectors.shape[1]},
                "hnsw": hcfg,
                "elapsed_seconds": round(time.time() - started, 2),
            }
            (staging / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

            ok_state, _, _, why, _ = _inspect_bundle(staging)
            if ok_state != "ok":
                raise RuntimeError(f"staged index failed self-check: {why}")

            moved_old = False
            try:
                if idir.exists():
                    os.replace(idir, backup)
                    moved_old = True
                os.replace(staging, idir)
            except BaseException:
                if moved_old and not idir.exists() and backup.exists():
                    os.replace(backup, idir)
                raise
            if backup.exists():
                shutil.rmtree(backup, ignore_errors=True)
        finally:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)

        out = index_status(contract, index_path=idir, corpus_root=corpus_root)
        return {
            **out,
            "status": "ready" if out["status"] == "ready" else out["status"],
            "rebuilt": True,
            "full_reencode": bool(rebuild),
            "attempt": attempt,
            "reencoded": vcache.last_stats["encoded"],
            "cache_hits": vcache.last_stats["cache_hits"],
            "pruned_vectors": vcache.last_stats["pruned"],
            "embed_seconds": emb_seconds,
            "graph_seconds": graph_seconds,
            "elapsed_seconds": round(time.time() - t_attempt, 2) if attempt == 1 else out.get("elapsed_seconds"),
        }
    raise RuntimeError(
        f"语料在索引构建期间持续变化，未发布未一致索引（请稍后重试 knowledge index --build）：{last_err}")


def _fallback_navigation(queries: list[str]) -> dict:
    return {
        "rule": "语义索引暂不可用时直接读权威 Markdown 原文或精确导航，不把词面命中冒充语义召回。",
        "browse_command": "python scripts/h3av.py knowledge browse --route <dance|drama|motion_transfer>",
        "chapter_command": "python scripts/h3av.py knowledge chapter --path <文件> [--locator '<完整标题>']",
        "known_term_search": ["python scripts/h3av.py knowledge search", "<已知精确术语>", "--library", "all"],
        "queries": queries,
    }


def _search_snapshot(contract, idir, corpus_root, embedder, auto_refresh, queries):
    """Check and consume one locked snapshot. Encode queries only after releasing the lock."""
    state = "unknown"
    try:
        with _IndexLock(idir):
            bundle = _inspect_bundle(idir)
            st = index_status(contract, index_path=idir, corpus_root=corpus_root, _bundle=bundle)
            state = st["status"]
            if state == "ready":
                return bundle, False, None
            if not auto_refresh:
                return None, False, {
                    **st, "status": "INDEX_" + state.upper(), "index_status": state,
                    "reason": "本地语义索引未就绪，已关闭自动刷新。",
                    "next": "python scripts/h3av.py knowledge index --build",
                    "fallback": _fallback_navigation(queries),
                }
            _build_index_locked(force=True, rebuild=state in ("incompatible", "corrupt"),
                                progress=None, contract=contract, idir=idir, embedder=embedder,
                                corpus_root=corpus_root, max_attempts=3)
            bundle = _inspect_bundle(idir)
            after = index_status(contract, index_path=idir, corpus_root=corpus_root, _bundle=bundle)
            if after["status"] != "ready":
                raise RuntimeError(f"refresh finished but index status is {after['status']}")
            return bundle, True, None
    except (OSError, RuntimeError, ValueError) as exc:
        return None, False, {
            "status": "INDEX_UNAVAILABLE", "index_status": state,
            "reason": f"语义索引读取失败：{type(exc).__name__}: {exc}",
            "next": "检查本地模型与依赖，或执行 python scripts/h3av.py knowledge index --build",
            "fallback": _fallback_navigation(queries),
        }


def _expand_results(rows, units, detail, corpus_root, parent_limit):
    """Read each source once and expand only within its current indexed boundaries."""
    base = Path(corpus_root).resolve() if corpus_root else ka.REPO.resolve()
    sources = {}
    delivered = {}
    for row, unit in zip(rows, units):
        path = unit["path"]
        if path not in sources:
            target = (base / path).resolve()
            if not target.is_relative_to(base) or not target.is_file():
                sources[path] = None
            else:
                data = target.read_bytes().replace(b"\r\n", b"\n")
                lines = data.decode("utf-8-sig").splitlines(keepends=True)
                retired = [h["start_line"] for h in _parse_headings(lines)
                           if h["authority"] == "retired"] if detail == "l3" else []
                sources[path] = (hashlib.sha256(data).hexdigest(), lines, retired)
        source = sources[path]
        if not source or source[0] != unit["source_sha256"]:
            row.update(text=None, text_error=f"source missing or changed: {path}")
            continue
        _, lines, retired = source
        start, end = unit["start_line"], unit["end_line"]
        row["text_scope"] = "unit"
        if detail == "l3":
            a, b = unit["parent_start_line"], unit["parent_end_line"]
            if any(a <= line <= b for line in retired):
                row["parent_skipped"] = "retired_section"
            elif sum(map(len, lines[a - 1:b])) > parent_limit:
                row["parent_skipped"] = "size"
            else:
                start, end = a, b
                row["text_scope"] = "parent"
        row.update(text_start_line=start, text_end_line=end)
        key = (path, start, end)
        if key in delivered:
            row["text_ref"] = delivered[key]
            continue
        delivered[key] = row["unit_id"]
        text = "".join(lines[start - 1:end])
        row.update(text=text, text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest())


def _file_state(path: str, contract, states: dict) -> tuple[str, str]:
    ents = ka.entries(contract)
    eids = ka.entries_for_path(path, contract)
    if not eids:
        return "", "available"
    sts = [states.get(e, "") for e in eids]
    for rank in STATE_PRIORITY:
        if rank in sts:
            layer = next((ents[e].get("layer", "") for e in eids if states.get(e) == rank), "")
            return layer, rank
    return ents[eids[0]].get("layer", ""), sts[0]


def _resolve_domain_filter(values, contract=None) -> set[str]:
    dmap = domain_name_map(contract)
    id_to_name = dmap
    name_to_id = {v: k for k, v in dmap.items()}
    out: set[str] = set()
    for raw in values or []:
        for token in str(raw).split(","):
            t = token.strip()
            if not t:
                continue
            if t in id_to_name:
                out.add(t)
            elif t in name_to_id:
                out.add(name_to_id[t])
            else:
                raise ValueError(f"未知知识域：{t}；可选 " + ", ".join(sorted(id_to_name)))
    return out


def semantic_search(queries, *, route=None, root=None, limit=None, ef=None, domains=None,
                    contract=None, index_path: Path | None = None, embedder=None,
                    auto_refresh: bool = True, mmr: bool = False,
                    mmr_lambda: float | None = None, exact: bool | None = None,
                    detail: str = "l1", corpus_root: Path | None = None,
                    _builder=None) -> dict:
    """Multi-intent retrieval: batch query encoding -> HNSW (or exact) -> RRF -> optional MMR.

    Parent-child metadata and progressive detail (`l1` locator+excerpt, `l2` unit
    body from source file, `l3` parent section body from source file) keep context
    cost proportional to what the director actually asks for.
    """
    cfg = semantic_cfg(contract)
    contract = ka._contract(contract)
    if isinstance(queries, str):
        queries = [queries]
    clean_q = [q.strip() for q in (queries or []) if isinstance(q, str) and q.strip()]
    clean_q = list(dict.fromkeys(clean_q))
    if not clean_q:
        raise ValueError("至少提供一个非空语义检索意图")
    if len(clean_q) > 16:
        raise ValueError("单次语义检索最多 16 个检索意图；请按创作批次分批查询")
    if detail not in ("l1", "l2", "l3"):
        raise ValueError("detail 必须为 l1 / l2 / l3")
    domain_filter = _resolve_domain_filter(domains, contract)
    hcfg = cfg["hnsw"]
    ret_cfg = cfg.get("retrieval") or {}
    if exact is None:
        exact = ret_cfg.get("backend", "exact") == "exact" and ef is None
    top_k = int(limit or hcfg["top_k"])
    if not 1 <= top_k <= 50:
        raise ValueError("top_k/limit 必须在 1..50 之间")
    rrf_k = float(ret_cfg.get("rrf_k", 60))

    idir = Path(index_path) if index_path else index_dir()

    # Load consistent snapshot under the shared writer lock; auto-refresh stale/missing/corrupt.
    policy = ka.resolve(route, root=root, contract=contract)
    states_map = policy["entry_states"]
    ents = ka.entries(contract)

    bundle, auto_refreshed, err = _search_snapshot(
        contract, idir, corpus_root, embedder, auto_refresh, clean_q)
    if err is not None:
        return err
    _, _, units, _, graph = bundle
    path_state_cache: dict[str, tuple[str, str]] = {}
    allowed = np.ones(len(units), dtype=bool)
    excluded_entries: set[str] = set()
    for i, u in enumerate(units):
        p = u["path"]
        if p not in path_state_cache:
            path_state_cache[p] = _file_state(p, contract, states_map)
        layer, state = path_state_cache[p]
        if u["authority"] == "retired":
            allowed[i] = False
            continue
        if domain_filter and not (set(u["domains"]) & domain_filter):
            allowed[i] = False
            continue
        if state == "excluded":
            allowed[i] = False
            for eid in u["entry_ids"]:
                if states_map.get(eid) == "excluded":
                    excluded_entries.add(eid)

    if embedder is None:
        embedder = _default_embedder(cfg["embedding"])
    qvecs = embedder.encode_queries(clean_q)

    recall_k = min(max(1, int(allowed.sum())), max(top_k * 3, top_k + 12))
    rrf_scores: dict[int, float] = {}
    best_score: dict[int, float] = {}
    best_rank: dict[int, int] = {}
    matched: dict[int, list[dict]] = {}
    backend = "exact_cosine" if exact else "hnsw"
    ef_eff = max(int(ef or hcfg["ef_search"]), recall_k)

    for qi, q in enumerate(clean_q):
        if exact:
            hits = graph.exact_search(qvecs[qi], top_k=recall_k, allowed_mask=allowed)
        else:
            hits = graph.search(qvecs[qi], top_k=recall_k, ef=ef_eff, allowed_mask=allowed)
        for rank, (idx, score) in enumerate(hits, 1):
            rrf_scores[idx] = rrf_scores.get(idx, 0.0) + 1.0 / (rrf_k + rank)
            best_score[idx] = max(best_score.get(idx, -1.0), float(score))
            best_rank[idx] = min(best_rank.get(idx, 999999), rank)
            matched.setdefault(idx, []).append(
                {"query": q, "score": score, "rank": rank})

    # Exact-term/lexical channel fused into the same RRF ordering. It is kept
    # separate from ``matched_queries`` so vector diagnostics stay unambiguous.
    lexical_weight = float(ret_cfg.get("lexical_weight", 0.0))
    lexical_rrf: dict[int, float] = {}
    lexical_best: dict[int, float] = {}
    lexical_leaders: dict[str, int] = {}
    if lexical_weight > 0:
        lex_limit = max(top_k * 4, 12)
        lex_per_query = _lexical_hits(units, allowed, clean_q, lex_limit, rrf_k)
        for q, lex_hits in zip(clean_q, lex_per_query):
            if lex_hits:
                lexical_leaders[q] = lex_hits[0][0]
            for rank, (idx, lex_score) in enumerate(lex_hits, 1):
                add = lexical_weight / (rrf_k + rank)
                rrf_scores[idx] = rrf_scores.get(idx, 0.0) + add
                lexical_rrf[idx] = lexical_rrf.get(idx, 0.0) + add
                lexical_best[idx] = max(lexical_best.get(idx, 0.0), float(lex_score))

    # Collapse multiple natural-block parts of the same heading into one section candidate
    # so a long section cannot occupy several top-k slots with adjacent fragments.
    section_groups: dict[tuple[str, int], list[int]] = {}
    for idx in rrf_scores:
        u = units[idx]
        section_groups.setdefault((u["path"], u["section_start_line"]), []).append(idx)
    rep_for_group: list[tuple[tuple[str, int], int, list[int]]] = []
    for key, members in section_groups.items():
        ordered_members = sorted(
            members, key=lambda i: (
                -rrf_scores[i], -best_score.get(i, -1.0), best_rank.get(i, 999999), i))
        rep_for_group.append((key, ordered_members[0], ordered_members))

    group_members = {rep: members for _, rep, members in rep_for_group}
    sec_rrf: dict[int, float] = {}
    leaders = {}
    for _, rep, members in rep_for_group:
        q_best_rank: dict[str, int] = {}
        for m_idx in members:
            for item in matched.get(m_idx, []):
                q_best_rank[item["query"]] = min(q_best_rank.get(item["query"], 999999), item["rank"])
        for q, rank in q_best_rank.items():
            if rank == 1:
                leaders[q] = rep
        sec_rrf[rep] = sum(1.0 / (rrf_k + r) for r in q_best_rank.values()) \
            + sum(lexical_rrf.get(m, 0.0) for m in members)
    candidate_ids = [rep for _, rep, _ in rep_for_group]
    candidates_rrf = [sec_rrf[i] for i in candidate_ids]

    # Protect each independent question's best chapter before filling by fusion.
    seed_order = [leaders[q] for q in clean_q if q in leaders]
    seed_order += [lexical_leaders[q] for q in clean_q
                   if q not in leaders and q in lexical_leaders]
    seeds = list(dict.fromkeys(seed_order))[:top_k]
    if mmr and candidate_ids:
        lam = float(mmr_lambda if mmr_lambda is not None else ret_cfg.get("mmr_lambda", 0.7))
        max_rrf = max(candidates_rrf) or 1.0
        remaining = [i for i, ci in enumerate(candidate_ids) if ci not in seeds]
        picked = [candidate_ids.index(ci) for ci in seeds]
        while remaining and len(picked) < top_k:
            best_choice = None
            best_val = None
            for pos in remaining:
                ci = candidate_ids[pos]
                rel_norm = sec_rrf[ci] / max_rrf
                div_pen = 0.0
                if picked:
                    vec_ci = graph.vectors[ci]
                    div_pen = max(float(vec_ci @ graph.vectors[candidate_ids[p0]])
                                  for p0 in picked)
                val = lam * rel_norm - (1.0 - lam) * div_pen
                if best_val is None or val > best_val + 1e-12:
                    best_val, best_choice = val, pos
            picked.append(best_choice)
            remaining.remove(best_choice)
        final_idxs = [candidate_ids[p] for p in picked]
        order_ranks = {ci: rank for rank, ci in enumerate(final_idxs, 1)}
    else:
        ordered_reps = sorted(
            candidate_ids,
            key=lambda i: (-sec_rrf[i], -lexical_best.get(i, 0.0), -best_score.get(i, -1.0),
                           best_rank.get(i, 999999), i))
        final_idxs = (seeds + [ci for ci in ordered_reps if ci not in seeds])[:top_k]
        order_ranks = {ci: rank for rank, ci in enumerate(final_idxs, 1)}

    def quote(value):
        return "'" + str(value).replace("'", "''") + "'"

    scope = (" --project " + quote(root) if root else "") + (" --route " + quote(route) if route else "")
    rel_map = ka.browse_relation_map(states_map, contract)
    results = []
    dmap = domain_name_map(contract)
    for ci in final_idxs:
        u = units[ci]
        layer, state = path_state_cache[u["path"]]
        related = {}
        for eid in u["entry_ids"]:
            for rk, vals in (rel_map.get(eid) or {}).items():
                bucket = related.setdefault(rk, [])
                for v in vals:
                    if v not in bucket and len(bucket) < 6:
                        bucket.append(v)
        merged_q: dict[str, dict] = {}
        for m_idx in group_members[ci]:
            for item in matched.get(m_idx, []):
                prev = merged_q.get(item["query"])
                if prev is None or item["rank"] < prev["rank"]:
                    merged_q[item["query"]] = item
        mq_list = sorted(merged_q.values(), key=lambda x: x["rank"])
        # Cross-query union RRF score for the section representative
        row_rrf = sec_rrf[ci]
        row = {
            "unit_id": u["unit_id"],
            "score": round(best_score.get(ci, 0.0), 6),
            "lexical_score": round(lexical_best.get(ci, 0.0), 6),
            "rrf_score": round(row_rrf, 6),
            "best_rank": order_ranks[ci],
            "matched_queries": mq_list,
            "collapsed_parts": len(group_members[ci]),
            "title": u["title"],
            "heading_path": u["heading_path"],
            "path": u["path"],
            "locator": u["locator"],
            "section_locator": u.get("section_locator", u["locator"]),
            "parent_locator": u.get("parent_locator", u["locator"]),
            "parent_title": u.get("parent_title", u["title"]),
            "parent_path": u.get("parent_path", u["path"]),
            "start_line": u["start_line"],
            "end_line": u["end_line"],
            "section_end_line": u["section_end_line"],
            "part": u.get("part", 1),
            "part_count": u.get("part_count", 1),
            "domains": u["domains"],
            "domain_names": [dmap.get(d, d) for d in u["domains"]],
            "provider": u["provider"],
            "entry_ids": u["entry_ids"],
            "layer": layer or u["layer"],
            "state": state,
            "cross_route": state == "incompatible",
            "kind_hint": u["kind_hint"],
            "authority": u["authority"],
            "excerpt": u["excerpt"],
            "source_version": u["source_sha256"][:12],
            "related": related,
            "chapter_command": (
                f"python scripts/h3av.py knowledge chapter --path {quote(u['path'])} "
                f"--locator {quote(u['locator'])} --line {u['section_start_line']}{scope}"),
        }
        results.append(row)
    if detail != "l1":
        _expand_results(results, [units[i] for i in final_idxs], detail, corpus_root,
                        int(ret_cfg.get("parent_max_chars", 6000)))

    out = {
        "status": "OK",
        "method": "hnsw_semantic_cosine" if not exact else "exact_cosine",
        "retrieval_backend": backend,
        "fusion": "rrf+mmr" if mmr else "rrf",
        "lexical_weight": lexical_weight,
        "rrf_k": rrf_k,
        "detail": detail,
        "auto_refreshed": auto_refreshed,
        "index_status": "ready",
        "model": cfg["embedding"]["repo"],
        "parameters": {"M": hcfg["M"], "ef_search": ef or hcfg["ef_search"], "top_k": top_k},
        "queries": clean_q,
        "queries_without_top_hit": [q for q in clean_q if leaders.get(q) not in final_idxs],
        "domain_filter": sorted(domain_filter) if domain_filter else [],
        "available_units": int(allowed.sum()),
        "total_units": len(units),
        "unique_hits": len(results),
        "results": results,
        "authority_boundary": ("向量相似度与 RRF 只定位候选知识，不是模型支持状态、Provider 参数版本或生产合同的技术权威；"
                               "精确状态查 capability list --id，参数与合同以 Schema/能力目录为准。"
                               "l1 摘要不是已读正文；l2/l3 正文实时读自当前 Markdown 原文，仍需导演判断创作适用性。"),
        "next": "按需用 --detail l2 读命中原文，l3 在预算内展开父节，text_ref 指向已返回的 unit_id。完整章节用 knowledge chapter；关联扩展用 knowledge browse --route R --around <entry_ids>",
    }
    if excluded_entries:
        out["excluded_skipped"] = sorted(excluded_entries)
    if any(r["cross_route"] for r in results):
        out["cross_route_note"] = ("cross_route=True 表示知识原文来自其他业务路线，业务标签不阻断跨域语义召回；"
                                   "只借鉴机制并适配当前作品，不照搬其路线专属字段。Provider 技术支持在执行阶段用 capability list 核实。")
    if policy.get("issues"):
        out["policy_issues"] = policy["issues"]
    return out


def runtime_view(result: dict) -> dict:
    """Compact runtime projection for CLI/agent consumption.

    Full scores, parameters, model metadata and graph diagnostics remain in
    ``semantic_search`` and can be requested with ``knowledge search --diagnostics``.
    """
    if not isinstance(result, dict):
        return {"status": "ERROR", "reason": "invalid semantic result"}
    if result.get("status") != "OK":
        return {k: result[k] for k in ("status", "reason", "next", "fallback", "index_status")
                if k in result}
    rows = []
    for item in result.get("results", []):
        row = {
            "title": item.get("title"),
            "heading_path": item.get("heading_path"),
            "path": item.get("path"),
            "locator": item.get("locator"),
            "layer": item.get("layer"),
            "domains": item.get("domain_names") or item.get("domains") or [],
        }
        if item.get("text") is not None:
            row["text"] = item["text"]
            row["text_scope"] = item.get("text_scope", "unit")
            if item.get("parent_skipped"):
                row["parent_skipped"] = item["parent_skipped"]
            if item.get("text_error"):
                row["text_error"] = item["text_error"]
            if item.get("text_ref"):
                row["text_ref"] = item["text_ref"]
        else:
            row["excerpt"] = item.get("excerpt", "")
        if item.get("cross_route"):
            row["cross_route"] = True
        if item.get("chapter_command"):
            row["chapter_command"] = item["chapter_command"]
        rows.append(row)
    out = {
        "status": "OK",
        "detail": result.get("detail", "l1"),
        "results": rows,
        "next": "候选仅为定位摘要；判断前用 --detail l2/l3 读原文，完整章节用 knowledge chapter。",
    }
    if result.get("queries_without_top_hit"):
        out["queries_without_top_hit"] = result["queries_without_top_hit"]
    if result.get("cross_route_note"):
        out["cross_route_note"] = result["cross_route_note"]
    if result.get("policy_issues"):
        out["policy_issues"] = result["policy_issues"]
    return out


def benchmark_index(*, contract=None, index_path: Path | None = None, sample_size: int = 200,
                    top_k: int = 10, seed: int = 42, embedder=None, corpus_root=None) -> dict:
    """Compare HNSW recall/latency against exact brute-force cosine search on unit vectors."""
    import random
    idir = Path(index_path) if index_path else index_dir()
    st = index_status(contract, index_path=idir, corpus_root=corpus_root)
    if st["status"] != "ready":
        build_index(contract=contract, index_path=idir, embedder=embedder, corpus_root=corpus_root)
    with _IndexLock(idir):
        graph = HNSWIndex.load(idir / "graph.npz", idir / "graph.json")
    n = len(graph.vectors)
    rng = random.Random(seed)
    sample_n = min(n, max(1, int(sample_size)))
    indices = rng.sample(range(n), sample_n)
    k = min(int(top_k), n)
    hnsw_times: list[float] = []
    exact_times: list[float] = []
    hits_sum = 0
    for idx in indices:
        q = graph.vectors[idx]
        t0 = time.perf_counter()
        h_hits = graph.search(q, top_k=k)
        hnsw_times.append((time.perf_counter() - t0) * 1000.0)
        t1 = time.perf_counter()
        e_hits = graph.exact_search(q, top_k=k)
        exact_times.append((time.perf_counter() - t1) * 1000.0)
        e_set = {i for i, _ in e_hits}
        hits_sum += sum(1 for i, _ in h_hits if i in e_set) / max(1, k)

    def pct(vals, p):
        s = sorted(vals)
        return round(s[min(len(s) - 1, int(len(s) * p))], 4)

    return {
        "status": "OK",
        "units": n,
        "sample_queries": sample_n,
        "top_k": k,
        "hnsw_recall_at_k_vs_exact": round(hits_sum / sample_n, 4),
        "hnsw_avg_ms": round(statistics.mean(hnsw_times), 4),
        "hnsw_p95_ms": pct(hnsw_times, 0.95),
        "exact_avg_ms": round(statistics.mean(exact_times), 4),
        "exact_p95_ms": pct(exact_times, 0.95),
        "note": "近邻准确率不等于知识语义相关率；语义相关性需独立标注问题集验证。",
    }
