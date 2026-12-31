# -*- coding: utf-8 -*-
"""Deterministic in-process HNSW graph index with cosine similarity.

Pure NumPy implementation so local semantic retrieval does not require a C++
compiler, an external vector database service or a GPU. Vectors are L2-normalized
at construction and query time, so cosine similarity is their inner product.

The graph is mechanical infrastructure only: it never decides which knowledge is
authorized (the caller passes an ``allowed_mask`` computed from current project
policy) and never ranks by hardcoded creative keywords.
"""
from __future__ import annotations

import heapq
import json
import math
import random
from pathlib import Path

import numpy as np


def normalize_rows(matrix: np.ndarray) -> np.ndarray:
    arr = np.asarray(matrix, dtype=np.float32)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (arr / norms).astype(np.float32, copy=False)


class HNSWIndex:
    """Hierarchical navigable small-world graph (Malkov & Yashunin algorithm)."""

    def __init__(self, vectors: np.ndarray, *, m: int = 16,
                 ef_construction: int = 200, ef_search: int = 64,
                 seed: int = 20260101):
        if m < 2:
            raise ValueError("HNSW M must be >= 2")
        if ef_construction < 1 or ef_search < 1:
            raise ValueError("efConstruction and efSearch must be >= 1")
        self.m = int(m)
        self.ef_construction = int(ef_construction)
        self.ef_search = int(ef_search)
        self.metric = "cosine"
        self._m_l = 1.0 / math.log(float(self.m))
        self._rng = random.Random(int(seed))
        self.vectors = normalize_rows(vectors)
        n = self.vectors.shape[0]
        self.levels: list[int] = []
        # graph[node][level] -> list of neighbor node indices
        self.graph: list[list[list[int]]] = []
        self.enterpoint = -1
        self.max_level = -1
        self._layer_nodes: list[list[int]] = []
        for i in range(n):
            self._insert(i)

    def _random_level(self) -> int:
        u = max(self._rng.random(), 1e-12)
        return min(int(-math.log(u) * self._m_l), 16)

    def _max_connections(self, level: int) -> int:
        return self.m * 2 if level == 0 else self.m

    def _search_layer(self, q: np.ndarray, entry_points: list[int], ef: int,
                      level: int, allowed_mask: np.ndarray | None = None) -> list[tuple[float, int]]:
        n = self.vectors.shape[0]
        visited = bytearray(n)
        cand: list[tuple[float, int]] = []
        found: list[tuple[float, int]] = []
        seed_dists = 1.0 - (self.vectors[entry_points] @ q)
        for ep, d in zip(entry_points, seed_dists):
            if allowed_mask is not None and not allowed_mask[ep]:
                continue
            if visited[ep]:
                continue
            visited[ep] = 1
            d = float(d)
            heapq.heappush(cand, (d, ep))
            heapq.heappush(found, (-d, ep))
        if not cand:
            return []
        while cand:
            d, v = heapq.heappop(cand)
            worst = -found[0][0]
            if len(found) >= ef and d > worst:
                break
            nbrs = [nb for nb in self.graph[v][level]
                    if not visited[nb] and (allowed_mask is None or allowed_mask[nb])]
            if not nbrs:
                continue
            dists = 1.0 - (self.vectors[nbrs] @ q)
            for nb, nd in zip(nbrs, dists):
                visited[nb] = 1
                nd = float(nd)
                if len(found) < ef or nd < -found[0][0]:
                    heapq.heappush(cand, (nd, nb))
                    heapq.heappush(found, (-nd, nb))
                    if len(found) > ef:
                        heapq.heappop(found)
        out = sorted(((-neg_d, idx) for neg_d, idx in found), key=lambda x: x[0])
        return out

    def _select_with_query(self, q: np.ndarray, candidates: list[tuple[float, int]], m: int) -> list[int]:
        if len(candidates) <= m:
            return [idx for _, idx in candidates]
        idxs = [idx for _, idx in candidates]
        mat = self.vectors[idxs]
        q_sims = mat @ q
        pair_sims = mat @ mat.T
        selected: list[int] = []
        for i in range(len(idxs)):
            if len(selected) >= m:
                break
            if not selected or bool(np.all(q_sims[i] > pair_sims[i, selected])):
                selected.append(i)
        if not selected:
            selected = [0]
        return [idxs[i] for i in selected]

    def _insert(self, idx: int) -> None:
        ql = self._random_level()
        self.levels.append(ql)
        self.graph.append([[] for _ in range(ql + 1)])
        while len(self._layer_nodes) <= ql:
            self._layer_nodes.append([])
        for l in range(ql + 1):
            self._layer_nodes[l].append(idx)
        if self.enterpoint == -1:
            self.enterpoint = idx
            self.max_level = ql
            return

        q = self.vectors[idx]
        ep = self.enterpoint
        for level in range(self.max_level, ql, -1):
            ep = self._greedy_descend_at(q, ep, level)
        lower = min(self.max_level, ql)
        for level in range(lower, -1, -1):
            found = self._search_layer(q, [ep], self.ef_construction, level)
            if not found:
                continue
            ep = found[0][1]
            chosen = self._select_with_query(q, found, self._max_connections(level))
            for nb in chosen:
                if nb not in self.graph[idx][level]:
                    self.graph[idx][level].append(nb)
                self.graph[nb][level].append(idx)
                max_c = self._max_connections(level)
                if len(self.graph[nb][level]) > max_c:
                    nb_vec = self.vectors[nb]
                    nbr_cands = sorted(
                        ((float(1.0 - self.vectors[c] @ nb_vec), c)
                         for c in set(self.graph[nb][level])),
                        key=lambda x: x[0])
                    self.graph[nb][level] = self._select_with_query(nb_vec, nbr_cands, max_c)
        if ql > self.max_level:
            self.max_level = ql
            self.enterpoint = idx

    def _greedy_descend_at(self, q: np.ndarray, ep: int, level: int,
                          allowed_mask: np.ndarray | None = None) -> int:
        cur_d = float(1.0 - self.vectors[ep] @ q)
        improved = True
        while improved:
            improved = False
            nbrs = [nb for nb in self.graph[ep][level]
                    if allowed_mask is None or allowed_mask[nb]]
            if not nbrs:
                break
            dists = 1.0 - (self.vectors[nbrs] @ q)
            best = int(np.argmin(dists))
            if float(dists[best]) < cur_d:
                ep = nbrs[best]
                cur_d = float(dists[best])
                improved = True
        return ep

    def search(self, query_vector: np.ndarray, *, top_k: int = 8,
               ef: int | None = None, allowed_mask: np.ndarray | None = None) -> list[tuple[int, float]]:
        """Return [(unit_index, cosine_similarity), ...] descending by similarity.

        ``allowed_mask`` filters both traversal and returned results so excluded or
        route-incompatible knowledge never participates in query traversal.
        """
        if self.enterpoint < 0 or not self.vectors.shape[0]:
            return []
        if top_k < 1:
            return []
        q = normalize_rows(np.asarray(query_vector, dtype=np.float32).reshape(1, -1))[0]
        ef_eff = max(int(ef or self.ef_search), top_k)
        if allowed_mask is not None and not np.any(allowed_mask):
            return []
        ep = self.enterpoint
        for level in range(self.max_level, 0, -1):
            pool = [n for n in self._layer_nodes[level]
                    if allowed_mask is None or allowed_mask[n]]
            if not pool:
                continue
            # Ensure current entry exists at this layer and is allowed; otherwise seed best allowed node.
            if level >= len(self.graph[ep]) or (allowed_mask is not None and not allowed_mask[ep]):
                pv = self.vectors[pool]
                ep = pool[int(np.argmin(1.0 - pv @ q))]
            ep = self._greedy_descend_at(q, ep, level, allowed_mask)
        if allowed_mask is not None and (ep >= len(self.graph) or not allowed_mask[ep]):
            allowed_idx = np.flatnonzero(allowed_mask)
            ep = int(allowed_idx[int(np.argmin(1.0 - self.vectors[allowed_idx] @ q))])
        found = self._search_layer(q, [ep], ef_eff, 0, allowed_mask)
        return [(idx, round(float(1.0 - dist), 6)) for dist, idx in found[:top_k]]

    def exact_search(self, query_vector: np.ndarray, *, top_k: int = 8,
                     allowed_mask: np.ndarray | None = None) -> list[tuple[int, float]]:
        """Brute-force cosine top-k used as the exact ground-truth baseline."""
        if not self.vectors.shape[0] or top_k < 1:
            return []
        if allowed_mask is not None and not np.any(allowed_mask):
            return []
        q = normalize_rows(np.asarray(query_vector, dtype=np.float32).reshape(1, -1))[0]
        sims = self.vectors @ q
        if allowed_mask is not None:
            sims = np.where(allowed_mask, sims, -np.inf)
        k = min(int(top_k), int(np.sum(np.isfinite(sims))))
        if k <= 0:
            return []
        idxs = np.argpartition(-sims, k - 1)[:k]
        idxs = idxs[np.argsort(-sims[idxs], kind="stable")]
        return [(int(i), round(float(sims[i]), 6)) for i in idxs]

    def save(self, npz_path, graph_json_path) -> None:
        levels = np.asarray(self.levels, dtype=np.int32)
        np.savez(npz_path, vectors=self.vectors, levels=levels)
        doc = {
            "format": "h3av-hnsw/v1",
            "metric": self.metric,
            "m": self.m,
            "ef_construction": self.ef_construction,
            "ef_search": self.ef_search,
            "enterpoint": self.enterpoint,
            "max_level": self.max_level,
            "count": int(self.vectors.shape[0]),
            "graph": self.graph,
        }
        Path(graph_json_path).write_text(
            json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    @classmethod
    def load(cls, npz_path, graph_json_path) -> "HNSWIndex":
        with np.load(npz_path) as z:
            vectors = np.array(z["vectors"], dtype=np.float32)
            levels = z["levels"].tolist()
        doc = json.loads(Path(graph_json_path).read_text(encoding="utf-8"))
        if doc.get("format") != "h3av-hnsw/v1" or doc.get("metric") != "cosine":
            raise ValueError("unsupported HNSW graph format or metric")
        if len(vectors) != len(levels) or doc.get("count") != len(levels):
            raise ValueError("HNSW vectors/levels/graph count mismatch")
        self = cls.__new__(cls)
        self.vectors = normalize_rows(vectors)
        self.levels = [int(x) for x in levels]
        self.graph = [[[int(v) for v in lst] for lst in node] for node in doc["graph"]]
        self.m = int(doc["m"])
        self.ef_construction = int(doc["ef_construction"])
        self.ef_search = int(doc["ef_search"])
        self.metric = doc["metric"]
        self._m_l = 1.0 / math.log(float(self.m))
        self.enterpoint = int(doc["enterpoint"])
        self.max_level = int(doc["max_level"])
        self._layer_nodes = []
        for i, lv in enumerate(self.levels):
            while len(self._layer_nodes) <= lv:
                self._layer_nodes.append([])
            for l in range(lv + 1):
                self._layer_nodes[l].append(i)
        return self
