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
import json
import os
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
    out: list[str] = []
    if corpus_cfg.get("include_knowledge_entries", True):
        for entry in (prog.get("knowledge_entries") or {}).values():
            for p in ka.entry_paths(entry):
                if p not in out:
                    out.append(p)
    for lib in (prog.get("knowledge_libraries") or {}).values():
        for p in lib.get("files") or []:
            if p not in out:
                out.append(p)
    for p in corpus_cfg.get("extra_paths") or []:
        if p not in out:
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
            if rel not in out:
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
                    "part": pi,
                    "part_count": len(parts),
                    "domains": domains,
                    "provider": provider,
                    "entry_ids": list(eids),
                    "layer": layer,
                    "kind_hint": kind_hint,
                    "authority": authority,
                    "source_sha256": sha,
                    "excerpt": _excerpt_of(body),
                }
                if include_body:
                    domain_labels = [domain_name_map(contract).get(d, d) for d in domains]
                    u["_embed_text"] = (
                        f"知识域：{'、'.join(domain_labels)}\n"
                        f"章节：{crumb_text}\n\n{body}")
                units.append(u)
    return units


def vector_namespace(cfg: dict) -> str:
    """Embedding compatibility namespace: model, revision, dimension, template version."""
    emb = cfg.get("embedding") or {}
    return _canonical_sha({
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
    }


def corpus_fingerprint(contract=None, *, corpus_root: Path | None = None) -> tuple[str, dict[str, str]]:
    contract = ka._contract(contract)
    cfg = semantic_cfg(contract)
    base = Path(corpus_root).resolve() if corpus_root else ka.REPO.resolve()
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


def _inspect_bundle(idir: Path) -> tuple[str, dict, list[dict], str]:
    """Validate bundle shape/consistency without trusting manifest alone.

    Returns (bundle_state, manifest, units, detail) where bundle_state is
    'missing', 'corrupt' or 'ok'.
    """
    idir = Path(idir)
    if not all((idir / f).is_file() for f in INDEX_BUNDLE_FILES):
        return "missing", {}, [], "index bundle files missing"
    try:
        manifest = json.loads((idir / "manifest.json").read_text(encoding="utf-8"))
        units = json.loads((idir / "units.json").read_text(encoding="utf-8"))
        if manifest.get("schema") != INDEX_MANIFEST_SCHEMA or not isinstance(units, list):
            return "corrupt", {}, [], "manifest schema or units list invalid"
        graph = HNSWIndex.load(idir / "graph.npz", idir / "graph.json")
        if len(units) != len(graph.vectors) or manifest.get("units") != len(units):
            return "corrupt", manifest, units, (
                f"units({len(units)})/manifest({manifest.get('units')})/vectors({len(graph.vectors)}) mismatch")
        if len(graph.graph) != len(units):
            return "corrupt", manifest, units, "graph adjacency count mismatch"
        return "ok", manifest, units, ""
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        return "corrupt", {}, [], f"{type(exc).__name__}: {exc}"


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
    for key, lo, hi in (("rrf_k", 1, 10000), ("mmr_lambda", 0.0, 1.0)):
        if key in ret and (not isinstance(ret[key], (int, float)) or isinstance(ret[key], bool)
                           or not (lo <= float(ret[key]) <= hi)):
            issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                    f"retrieval.{key} 取值超出允许范围 [{lo}, {hi}]"))
    return issues


def index_status(contract=None, *, index_path: Path | None = None,
                 corpus_root: Path | None = None) -> dict:
    from knowledge_embed import model_dir_for
    cfg = semantic_cfg(contract)
    idir = Path(index_path) if index_path else index_dir()
    mdir = model_dir_for(cfg.get("embedding") or {})
    fp, _ = corpus_fingerprint(contract, corpus_root=corpus_root)
    bundle_state, manifest, _units, detail = _inspect_bundle(idir)
    model_ok = (mdir / (cfg.get("embedding") or {}).get("model_file", "")).is_file() \
        and (mdir / "tokenizer.json").is_file()

    if bundle_state == "missing":
        state = "not_built"
    elif bundle_state == "corrupt":
        state = "corrupt"
    elif manifest.get("index_compat") != index_compat(contract):
        state = "incompatible"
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
        "index_compat_match": manifest.get("index_compat") == index_compat(contract),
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

            ok_state, _, _, why = _inspect_bundle(staging)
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


def _ensure_ready_for_search(*, contract, idir: Path, corpus_root, embedder,
                             auto_refresh: bool, queries: list[str],
                             force_rebuild_once: bool = False):
    """Return (status_dict, auto_refreshed_bool, error_result_or_None)."""
    st = index_status(contract, index_path=idir, corpus_root=corpus_root)
    need = st["status"] != "ready" or force_rebuild_once
    if not need:
        return st, False, None
    if not auto_refresh:
        code = {
            "not_built": "INDEX_NOT_BUILT",
            "stale": "INDEX_STALE",
            "incompatible": "INDEX_INCOMPATIBLE",
            "corrupt": "INDEX_CORRUPT",
        }.get(st["status"], "INDEX_NOT_READY")
        return st, False, {
            **st,
            "status": code,
            "index_status": st["status"],
            "reason": "本地 HNSW 索引未就绪（已按 --no-auto-refresh 关闭自动刷新）。",
            "next": "python scripts/h3av.py knowledge index --build（模型或结构迁移时用 --rebuild）",
            "fallback": _fallback_navigation(queries),
        }
    try:
        with _IndexLock(idir):
            st_now = index_status(contract, index_path=idir, corpus_root=corpus_root)
            if st_now["status"] != "ready" or force_rebuild_once:
                full = force_rebuild_once or st_now["status"] in ("incompatible", "corrupt")
                _build_index_locked(force=True, rebuild=full, progress=None, contract=contract,
                                    idir=idir, embedder=embedder, corpus_root=corpus_root,
                                    max_attempts=3)
            st_after = index_status(contract, index_path=idir, corpus_root=corpus_root)
            if st_after["status"] != "ready":
                raise RuntimeError(f"refresh finished but index status is {st_after['status']}")
        return st_after, True, None
    except (OSError, RuntimeError, ValueError) as exc:
        return st, False, {
            "status": "INDEX_UNAVAILABLE",
            "index_status": st["status"],
            "reason": f"语义索引自动恢复失败：{type(exc).__name__}: {exc}",
            "next": "检查 config/requirements-knowledge.txt 依赖与网络，或手动执行 python scripts/h3av.py knowledge index --build",
            "fallback": _fallback_navigation(queries),
        }


def _source_section_text(rel: str, locator: str, corpus_root: Path | None) -> dict:
    """Read a heading section (including nested headings) live from Markdown."""
    import reading_receipt as rr
    base = Path(corpus_root).resolve() if corpus_root else ka.REPO.resolve()
    target = (base / rel).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        return {"text": None, "text_error": f"source missing: {rel}"}
    data = target.read_bytes().replace(b"\r\n", b"\n")
    for row in rr._outline(data.splitlines(keepends=True)):
        span, title = row.decode("utf-8").strip().split(" ", 1)
        if title.strip() == locator.strip():
            s, e = (int(x) for x in span.split("-"))
            lines = data.splitlines(keepends=True)[s - 1:e]
            text = b"".join(lines).decode("utf-8")
            return {"text": text, "text_start_line": s, "text_end_line": e,
                    "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
    return {"text": None, "text_error": f"locator not found in current file: {locator}"}


def _source_units_text(units_list: list[dict], corpus_root: Path | None) -> dict:
    """Read full source text for all units represented by one (possibly collapsed) result."""
    if not units_list:
        return {"text": None, "text_error": "no units"}
    u0 = units_list[0]
    base = Path(corpus_root).resolve() if corpus_root else ka.REPO.resolve()
    target = (base / u0["path"]).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        return {"text": None, "text_error": f"source missing: {u0['path']}"}
    lines = target.read_bytes().replace(b"\r\n", b"\n").splitlines(keepends=True)
    s = min(int(x["start_line"]) for x in units_list)
    e = max(int(x["end_line"]) for x in units_list)
    text = b"".join(lines[s - 1:e]).decode("utf-8")
    return {"text": text, "text_start_line": s, "text_end_line": e,
            "text_units": len(units_list),
            "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}


def _source_unit_text(u: dict, corpus_root: Path | None) -> dict:
    return _source_units_text([u], corpus_root)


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
                    mmr_lambda: float | None = None, exact: bool = False,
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
    if not clean_q:
        raise ValueError("至少提供一个非空语义检索意图")
    if len(clean_q) > 16:
        raise ValueError("单次语义检索最多 16 个检索意图；请按创作批次分批查询")
    if detail not in ("l1", "l2", "l3"):
        raise ValueError("detail 必须为 l1 / l2 / l3")
    domain_filter = _resolve_domain_filter(domains, contract)
    hcfg = cfg["hnsw"]
    ret_cfg = cfg.get("retrieval") or {}
    top_k = int(limit or hcfg["top_k"])
    if not 1 <= top_k <= 50:
        raise ValueError("top_k/limit 必须在 1..50 之间")
    rrf_k = float(ret_cfg.get("rrf_k", 60))

    idir = Path(index_path) if index_path else index_dir()

    # Load consistent snapshot under the shared writer lock; auto-refresh stale/missing/corrupt.
    policy = ka.resolve(route, root=root, contract=contract)
    states_map = policy["entry_states"]
    ents = ka.entries(contract)

    auto_refreshed = False
    graph = None
    units = None
    last_problem = None
    for load_attempt in range(2):
        st, refreshed, err = _ensure_ready_for_search(
            contract=contract, idir=idir, corpus_root=corpus_root, embedder=embedder,
            auto_refresh=auto_refresh, queries=clean_q,
            force_rebuild_once=(load_attempt > 0))
        if err is not None:
            return err
        auto_refreshed = auto_refreshed or refreshed
        try:
            with _IndexLock(idir):
                st_lock = index_status(contract, index_path=idir, corpus_root=corpus_root)
                if st_lock["status"] != "ready":
                    last_problem = f"snapshot status {st_lock['status']}"
                    continue
                bundle_state, manifest, units, detail_msg = _inspect_bundle(idir)
                if bundle_state != "ok":
                    last_problem = detail_msg
                    continue
                graph = HNSWIndex.load(idir / "graph.npz", idir / "graph.json")
            break
        except (OSError, ValueError, KeyError, TypeError) as exc:
            last_problem = f"{type(exc).__name__}: {exc}"
            graph = None

    if graph is None or units is None:
        if not auto_refresh:
            return {"status": "INDEX_CORRUPT", "reason": f"索引读取异常：{last_problem}",
                    "fallback": _fallback_navigation(clean_q)}
        return {
            "status": "INDEX_UNAVAILABLE",
            "index_status": "corrupt",
            "reason": f"索引自恢复后仍无法读取一致快照：{last_problem}",
            "fallback": _fallback_navigation(clean_q),
        }

    path_state_cache: dict[str, tuple[str, str]] = {}
    allowed = np.ones(len(units), dtype=bool)
    excluded_entries: set[str] = set()
    for i, u in enumerate(units):
        p = u["path"]
        if p not in path_state_cache:
            path_state_cache[p] = _file_state(p, contract, states_map)
        layer, state = path_state_cache[p]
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

    # Collapse multiple natural-block parts of the same heading into one section candidate
    # so a long section cannot occupy several top-k slots with adjacent fragments.
    section_groups: dict[tuple[str, str], list[int]] = {}
    for idx in rrf_scores:
        u = units[idx]
        section_groups.setdefault((u["path"], u["locator"]), []).append(idx)
    rep_for_group: list[tuple[tuple[str, str], int, list[int]]] = []
    for key, members in section_groups.items():
        ordered_members = sorted(
            members, key=lambda i: (-rrf_scores[i], -best_score[i], best_rank[i], i))
        rep_for_group.append((key, ordered_members[0], ordered_members))

    group_members = {rep: members for _, rep, members in rep_for_group}
    sec_rrf: dict[int, float] = {}
    for _, rep, members in rep_for_group:
        q_best_rank: dict[str, int] = {}
        for m_idx in members:
            for item in matched.get(m_idx, []):
                q_best_rank[item["query"]] = min(q_best_rank.get(item["query"], 999999), item["rank"])
        sec_rrf[rep] = sum(1.0 / (rrf_k + r) for r in q_best_rank.values())
    candidate_ids = [rep for _, rep, _ in rep_for_group]
    candidates_rrf = [sec_rrf[i] for i in candidate_ids]

    if mmr and candidate_ids:
        lam = float(mmr_lambda if mmr_lambda is not None else ret_cfg.get("mmr_lambda", 0.7))
        max_rrf = max(candidates_rrf) or 1.0
        remaining = list(range(len(candidate_ids)))
        picked: list[int] = []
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
            key=lambda i: (-sec_rrf[i], -best_score[i], best_rank[i], i))
        final_idxs = ordered_reps[:top_k]
        order_ranks = {ci: rank for rank, ci in enumerate(final_idxs, 1)}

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
            "score": round(best_score[ci], 6),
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
                f"python scripts/h3av.py knowledge chapter --path {u['path']} "
                f"--locator '{u.get('parent_locator', u['locator'])}'"),
        }
        if detail == "l2":
            member_units = [units[i] for i in group_members.get(ci, [ci])]
            row.update(_source_units_text(member_units, corpus_root))
        elif detail == "l3":
            row.update(_source_section_text(u.get("parent_path", u["path"]),
                                            u.get("parent_locator", u["locator"]), corpus_root))
        results.append(row)

    out = {
        "status": "OK",
        "method": "hnsw_semantic_cosine" if not exact else "exact_cosine",
        "retrieval_backend": backend,
        "fusion": "rrf+mmr" if mmr else "rrf",
        "rrf_k": rrf_k,
        "detail": detail,
        "auto_refreshed": auto_refreshed,
        "index_status": "ready",
        "model": cfg["embedding"]["repo"],
        "parameters": {"M": hcfg["M"], "ef_search": ef or hcfg["ef_search"], "top_k": top_k},
        "queries": clean_q,
        "domain_filter": sorted(domain_filter) if domain_filter else [],
        "available_units": int(allowed.sum()),
        "total_units": len(units),
        "unique_hits": len(results),
        "results": results,
        "authority_boundary": ("向量相似度与 RRF 只定位候选知识，不是模型支持状态、Provider 参数版本或生产合同的技术权威；"
                               "精确状态查 capability list --id，参数与合同以 Schema/能力目录为准。"
                               "l1 摘要不是已读正文；l2/l3 正文实时读自当前 Markdown 原文，仍需导演判断创作适用性。"),
        "next": "按需用 --detail l2（命中单元正文）/ --detail l3（父章节完整正文）或 knowledge chapter 展开；关联扩展用 knowledge browse --route R --around <entry_ids>",
    }
    if excluded_entries:
        out["excluded_skipped"] = sorted(excluded_entries)
    if any(r["cross_route"] for r in results):
        out["cross_route_note"] = ("cross_route=True 表示知识原文来自其他业务路线，业务标签不阻断跨域语义召回；"
                                   "只借鉴机制并适配当前作品，不照搬其路线专属字段。Provider 技术支持在执行阶段用 capability list 核实。")
    if policy.get("issues"):
        out["policy_issues"] = policy["issues"]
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
