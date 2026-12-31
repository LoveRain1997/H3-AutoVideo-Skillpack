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
import re
import time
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


def corpus_paths(contract=None) -> list[str]:
    contract = ka._contract(contract)
    prog = ka.progressive(contract)
    cfg = semantic_cfg(contract)
    out: list[str] = []
    if (cfg.get("corpus") or {}).get("include_knowledge_entries", True):
        for entry in (prog.get("knowledge_entries") or {}).values():
            for p in ka.entry_paths(entry):
                if p not in out:
                    out.append(p)
    for lib in (prog.get("knowledge_libraries") or {}).values():
        for p in lib.get("files") or []:
            if p not in out:
                out.append(p)
    for p in (cfg.get("corpus") or {}).get("extra_paths") or []:
        if p not in out:
            out.append(p)
    return out


def _path_rules(path: str, cfg: dict) -> list[dict]:
    return [r for r in cfg.get("domain_assignments") or []
            if r.get("path") == path]


def unit_classification(path: str, locator: str, cfg: dict, taxonomy_order: dict[str, int]):
    domains: set[str] = set()
    provider = "general"
    for rule in _path_rules(path, cfg):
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

    ``start``/``end`` are inclusive 1-based line numbers. Never cuts mid-block at a
    fixed character stride; oversized multi-item blocks split only at item/row
    boundaries, and a single giant line splits only at sentence punctuation.
    """
    blocks: list[tuple[int, int, list[str]]] = []
    cur: list[str] = []
    cur_start = start
    fence = None

    def flush():
        nonlocal cur
        if cur:
            blocks.append((cur_start, cur_start + len(cur) - 1, cur))
            cur = []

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
        cur.append(line)
    flush()

    sized: list[tuple[int, int, str]] = []
    for s, e, blines in blocks:
        text = "\n".join(blines).strip()
        if not text:
            continue
        if len(text) <= int(soft_max * 1.5):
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


def extract_units(contract=None, *, include_body: bool = True) -> list[dict]:
    contract = ka._contract(contract)
    cfg = semantic_cfg(contract)
    unit_cfg = cfg.get("unitization") or {}
    soft_max = int(unit_cfg.get("soft_max_chars", 2200))
    min_body = int(unit_cfg.get("min_body_chars", 50))
    taxonomy_order = {d: i for i, d in enumerate(domain_name_map(contract))}
    ents = ka.entries(contract)
    units: list[dict] = []

    for rel in corpus_paths(contract):
        full = (ka.REPO / rel).resolve()
        if not full.is_relative_to(ka.REPO.resolve()) or not full.is_file():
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

        for h in headings:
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
                    u["_embed_text"] = crumb_text + "\n" + body
                units.append(u)
    return units


def corpus_fingerprint(contract=None) -> tuple[str, dict[str, str]]:
    contract = ka._contract(contract)
    cfg = semantic_cfg(contract)
    file_hashes = {}
    for rel in corpus_paths(contract):
        p = ka.REPO / rel
        if not p.is_file():
            file_hashes[rel] = "MISSING"
            continue
        data = p.read_bytes().replace(b"\r\n", b"\n")
        file_hashes[rel] = hashlib.sha256(data).hexdigest()
    fp = _canonical_sha({
        "files": file_hashes,
        "unitization": cfg.get("unitization"),
        "model": {k: (cfg.get("embedding") or {}).get(k) for k in ("repo", "revision", "model_file")},
    })
    return fp, file_hashes


def index_dir() -> Path:
    from knowledge_embed import cache_root
    return cache_root() / "index"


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
    for rule in cfg.get("domain_assignments") or []:
        rpath = rule.get("path")
        rdoms = rule.get("domains")
        if rpath not in path_set:
            issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                    f"domain_assignments 路径不在语义语料内：{rpath}"))
        else:
            mapped_paths.add(rpath)
        if not isinstance(rdoms, list) or not rdoms or any(d not in domain_set for d in rdoms):
            issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                    f"domain_assignments 含未知/空知识域：{rpath} -> {rdoms}"))
        if "locator" in rule:
            loc = rule["locator"]
            target = ka.chapter_source({"path": rpath, "locator": loc}) if rpath in path_set else {}
            if target.get("status") == "locator_unresolved" or not target.get("sha256"):
                issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                        f"domain_assignments.locator 未命中章节：{rpath} -> {loc}"))
    for rel in paths:
        p = ka.REPO / rel
        if Path(rel).is_absolute() or ".." in Path(rel).parts or not p.is_file():
            issues.append(ka._issue("E_KNOWLEDGE_FILE_MISSING", rel, f"语义语料文件不存在或越界：{rel}"))
        if rel not in mapped_paths:
            issues.append(ka._issue("E_KNOWLEDGE_SEMANTIC_CONFIG", ka.CONTRACT_REL,
                                    f"语义语料文件缺少知识域分类：{rel}"))
    return issues


def index_status(contract=None) -> dict:
    from knowledge_embed import model_dir_for
    cfg = semantic_cfg(contract)
    idir = index_dir()
    mdir = model_dir_for(cfg.get("embedding") or {})
    fp, _ = corpus_fingerprint(contract)
    manifest_path = idir / "manifest.json"
    manifest = {}
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            manifest = {}
    required_files = ["graph.npz", "graph.json", "units.json", "manifest.json"]
    files_ok = all((idir / f).is_file() for f in required_files)
    model_ok = (mdir / (cfg.get("embedding") or {}).get("model_file", "")).is_file() \
        and (mdir / "tokenizer.json").is_file()
    if not files_ok:
        state = "not_built"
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
        "units": manifest.get("units"),
        "source_files": manifest.get("source_files"),
        "hnsw": cfg.get("hnsw"),
        "build_command": "python scripts/h3av.py knowledge index --build",
        "model_download_hint": "knowledge index --build 会自动下载缺失的本地 ONNX 模型（默认 hf-mirror.com）",
    }


def build_index(*, force: bool = False, progress=print, contract=None) -> dict:
    from knowledge_embed import Qwen3OnnxEmbedder, VectorCache, ensure_model_files
    cfg = semantic_cfg(contract)
    issues = check_semantic_config(contract)
    if issues:
        raise ValueError("semantic config invalid: " + "; ".join(i["reason"] for i in issues[:3]))
    started = time.time()
    st = index_status(contract)
    if st["status"] == "ready" and not force:
        return {**st, "rebuilt": False, "message": "索引已与当前知识原文指纹一致，无需重建"}
    emb_cfg = cfg["embedding"]
    mdir = ensure_model_files(emb_cfg, progress=progress)
    fp = st["fingerprint"]
    idir = index_dir()
    idir.mkdir(parents=True, exist_ok=True)

    units = extract_units(contract, include_body=True)
    uncategorized = [u["unit_id"] for u in units if not u["domains"]]
    if uncategorized:
        raise ValueError(f"{len(uncategorized)} 个知识单元缺少知识域分类（如 {uncategorized[:3]}）")

    embedder = Qwen3OnnxEmbedder(mdir, emb_cfg)
    vcache = VectorCache(index_dir().parent / "vector_cache.npz",
                         namespace=f"{emb_cfg['repo']}@{emb_cfg.get('revision', 'main')}:{emb_cfg['model_file']}:last-token-v1")
    t_emb = time.time()
    vectors = vcache.encode_with_cache([u["_embed_text"] for u in units], embedder)
    emb_seconds = round(time.time() - t_emb, 2)

    hcfg = cfg["hnsw"]
    graph = HNSWIndex(vectors, m=int(hcfg["M"]), ef_construction=int(hcfg["ef_construction"]),
                      ef_search=int(hcfg["ef_search"]))
    t_graph = round(time.time() - t_emb - emb_seconds, 2)
    graph.save(idir / "graph.npz", idir / "graph.json")
    clean_units = [{k: v for k, v in u.items() if k != "_embed_text"} for u in units]
    (idir / "units.json").write_text(json.dumps(clean_units, ensure_ascii=False), encoding="utf-8")
    fp, file_hashes = corpus_fingerprint(contract)
    manifest = {
        "schema": "knowledge-index-manifest/v1",
        "fingerprint": fp,
        "files": file_hashes,
        "units": len(units),
        "source_files": len(file_hashes),
        "domains": sorted({d for u in units for d in u["domains"]}),
        "model": {"repo": emb_cfg["repo"], "revision": emb_cfg.get("revision", "main"),
                  "model_file": emb_cfg["model_file"]},
        "hnsw": hcfg,
        "elapsed_seconds": round(time.time() - started, 2),
    }
    (idir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {**index_status(contract), "status": "built", "rebuilt": True,
            "units": len(units), "source_files": len(file_hashes),
            "embed_seconds": emb_seconds, "graph_seconds": t_graph,
            "elapsed_seconds": manifest["elapsed_seconds"]}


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
                    contract=None, index_path: Path | None = None, embedder=None) -> dict:
    cfg = semantic_cfg(contract)
    contract = ka._contract(contract)
    if isinstance(queries, str):
        queries = [queries]
    clean_q = [q.strip() for q in (queries or []) if isinstance(q, str) and q.strip()]
    if not clean_q:
        raise ValueError("至少提供一个非空语义检索意图")
    if len(clean_q) > 16:
        raise ValueError("单次语义检索最多 16 个检索意图；请按创作批次分批查询")
    domain_filter = _resolve_domain_filter(domains, contract)

    idir = index_path or index_dir()
    required = ["graph.npz", "graph.json", "units.json", "manifest.json"]
    if not all((idir / f).is_file() for f in required):
        st = index_status(contract)
        return {**st, "status": "INDEX_NOT_BUILT",
                "reason": "本地 HNSW 索引尚未构建，语义检索不静默降级为关键词匹配。",
                "next": "由用户/维护者执行 python scripts/h3av.py knowledge index --build 构建索引；当前可先用 knowledge browse --around 或 knowledge chapter 读取已知入口。"}
    fp_now, _ = corpus_fingerprint(contract)
    manifest = json.loads((idir / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("fingerprint") != fp_now:
        return {**index_status(contract), "status": "INDEX_STALE",
                "reason": "知识 Markdown 原文已更新，当前 HNSW 索引过期。",
                "next": "执行 python scripts/h3av.py knowledge index --build 增量更新向量并重建索引；语义结论不沿用旧索引。"}

    units = json.loads((idir / "units.json").read_text(encoding="utf-8"))
    policy = ka.resolve(route, root=root, contract=contract)
    states_map = policy["entry_states"]
    ents = ka.entries(contract)

    path_state_cache: dict[str, tuple[str, str]] = {}
    allowed = np.ones(len(units), dtype=bool)
    excluded_entries: set[str] = set()
    incompatible_entries: set[str] = set()
    for i, u in enumerate(units):
        p = u["path"]
        if p not in path_state_cache:
            path_state_cache[p] = _file_state(p, contract, states_map)
        layer, state = path_state_cache[p]
        if domain_filter and not (set(u["domains"]) & domain_filter):
            allowed[i] = False
            continue
        if state in ("excluded", "incompatible"):
            allowed[i] = False
            for eid in u["entry_ids"]:
                est = states_map.get(eid)
                if est == "excluded":
                    excluded_entries.add(eid)
                elif est == "incompatible":
                    incompatible_entries.add(eid)

    if embedder is None:
        from knowledge_embed import Qwen3OnnxEmbedder, ensure_model_files
        mdir = ensure_model_files(cfg["embedding"], progress=None)
        embedder = Qwen3OnnxEmbedder(mdir, cfg["embedding"])
    qvecs = embedder.encode_queries(clean_q)

    hcfg = cfg["hnsw"]
    top_k = int(limit or hcfg["top_k"])
    if not 1 <= top_k <= 50:
        raise ValueError("top_k/limit 必须在 1..50 之间")
    graph = HNSWIndex.load(idir / "graph.npz", idir / "graph.json")
    rel_map = ka.browse_relation_map(states_map, contract)

    merged: dict[int, dict] = {}
    for qi, q in enumerate(clean_q):
        hits = graph.search(qvecs[qi], top_k=top_k, ef=ef, allowed_mask=allowed)
        for rank, (idx, score) in enumerate(hits, 1):
            row = merged.get(idx)
            if row is None:
                u = units[idx]
                layer, state = path_state_cache[u["path"]]
                related = {}
                for eid in u["entry_ids"]:
                    for rk, vals in (rel_map.get(eid) or {}).items():
                        bucket = related.setdefault(rk, [])
                        for v in vals:
                            if v not in bucket and len(bucket) < 6:
                                bucket.append(v)
                row = {
                    "unit_id": u["unit_id"],
                    "score": score,
                    "best_rank": rank,
                    "title": u["title"],
                    "heading_path": u["heading_path"],
                    "path": u["path"],
                    "locator": u["locator"],
                    "start_line": u["start_line"],
                    "end_line": u["end_line"],
                    "section_end_line": u["section_end_line"],
                    "domains": u["domains"],
                    "domain_names": [domain_name_map(contract).get(d, d) for d in u["domains"]],
                    "provider": u["provider"],
                    "entry_ids": u["entry_ids"],
                    "layer": layer or u["layer"],
                    "state": state,
                    "kind_hint": u["kind_hint"],
                    "authority": u["authority"],
                    "excerpt": u["excerpt"],
                    "source_version": u["source_sha256"][:12],
                    "related": related,
                    "matched_queries": [],
                }
                merged[idx] = row
            row["matched_queries"].append({"query": q, "score": score, "rank": rank})

    results = sorted(merged.values(), key=lambda r: (-r["score"], r["best_rank"]))
    out = {
        "status": "OK",
        "method": "hnsw_semantic_cosine",
        "route": route,
        "model": cfg["embedding"]["repo"],
        "parameters": {"M": hcfg["M"], "ef_search": ef or hcfg["ef_search"], "top_k": top_k},
        "queries": clean_q,
        "domain_filter": sorted(domain_filter) if domain_filter else [],
        "available_units": int(allowed.sum()),
        "total_units": len(units),
        "unique_hits": len(results),
        "results": results,
        "authority_boundary": ("向量相似度只定位候选知识，不是模型支持状态、Provider 参数版本或生产合同的技术权威；"
                               "精确状态查 capability list --id，参数与合同以 Schema/能力目录为准；"
                               "采用创作方法前先用 knowledge chapter 按 locator 读完整原文。"),
        "next": "python scripts/h3av.py knowledge chapter --path <path> --locator \"<locator>\" --route R [--project P]；需要协同/失败机制扩展时用 knowledge browse --route R --around <entry_ids>",
    }
    if excluded_entries:
        out["excluded_skipped"] = sorted(excluded_entries)
    if incompatible_entries:
        out["incompatible_skipped"] = sorted(incompatible_entries)
    if policy.get("issues"):
        out["policy_issues"] = policy["issues"]
    return out
