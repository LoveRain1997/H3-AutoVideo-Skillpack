"""Contract and behavior tests for HNSW semantic knowledge retrieval."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import knowledge_architecture as ka  # noqa: E402
import knowledge_semantic as ks  # noqa: E402
import reading_receipt as rr  # noqa: E402

try:
    import numpy as np
    from knowledge_hnsw import HNSWIndex
except ImportError:  # pragma: no cover - optional dependency guard
    np = None
    HNSWIndex = None


def _topic_vector(text: str, dim: int = 32):
    """Deterministic toy embedder mapping marker words to orthogonal axes."""
    vec = np.zeros(dim, dtype=np.float32)
    axes = {"alpha": 0, "beta": 1, "ink": 2, "camera": 3}
    for word, axis in axes.items():
        if word in text.lower():
            vec[axis] = 1.0
    vec[7] = 0.05
    return vec / np.linalg.norm(vec)


class _FakeEmbedder:
    def encode_queries(self, queries):
        return np.array([_topic_vector(q) for q in queries], dtype=np.float32)


@unittest.skipIf(np is None, "numpy not installed")
class HNSWIndexTests(unittest.TestCase):
    def test_recall_mask_and_persistence_roundtrip(self):
        rng = np.random.default_rng(7)
        vecs = rng.normal(size=(300, 32)).astype(np.float32)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        idx = HNSWIndex(vecs, m=12, ef_construction=100, ef_search=64)
        queries = vecs[:5] + rng.normal(scale=0.02, size=(5, 32)).astype(np.float32)
        for q in queries:
            q /= np.linalg.norm(q)
        hits = idx.search(queries[0], top_k=8)
        self.assertEqual(len(hits), 8)
        exact = np.argsort(-(vecs @ queries[0]))[:8]
        overlap = len({i for i, _ in hits} & set(int(x) for x in exact))
        self.assertGreaterEqual(overlap, 5)

        mask = np.zeros(300, dtype=bool)
        mask[50:70] = True
        masked = idx.search(queries[0], top_k=5, allowed_mask=mask)
        self.assertTrue(all(50 <= i < 70 for i, _ in masked))

        with tempfile.TemporaryDirectory() as td:
            npz, meta = Path(td) / "graph.npz", Path(td) / "graph.json"
            idx.save(npz, meta)
            loaded = HNSWIndex.load(npz, meta)
            again = loaded.search(queries[0], top_k=8)
            self.assertEqual([i for i, _ in hits], [i for i, _ in again])


class SemanticCorpusTests(unittest.TestCase):
    def test_config_valid_and_units_reference_original_text(self):
        self.assertEqual(ks.check_semantic_config(), [])
        units = ks.extract_units(include_body=False)
        self.assertGreater(len(units), 500)
        self.assertEqual(len({u["unit_id"] for u in units}), len(units))
        for u in units[:40]:
            self.assertTrue(u["domains"], u["unit_id"])
            self.assertTrue(u["path"] and u["locator"])
            self.assertNotIn("body", u)
            self.assertLessEqual(len(u["excerpt"]), 200)

    def test_fenced_prompt_blocks_are_atomic_units(self):
        long_prompt = "\n\n".join(f"Paragraph {i}: " + ("Camera moves with clear velocity. " * 6) for i in range(12))
        fenced = "```text\n" + long_prompt + "\n```"
        src = ["## Prompt example", "Intro line.", "", *fenced.splitlines(), "", "After block."]
        blocks = ks._line_blocks(src, 2, len(src), soft_max=480)
        code_blocks = [b for b in blocks if "```" in b[2]]
        self.assertEqual(len(code_blocks), 1)
        self.assertEqual(code_blocks[0][2], fenced)

        rel = "references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md"
        text = (REPO / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
        lines = text.split("\n")
        units = [u for u in ks.extract_units(include_body=False) if u["path"] == rel]
        for block in re.findall(r"```text\n(.*?)\n```", text, re.S):
            b_start = text[:text.index(block)].count("\n") + 1
            b_end = b_start + block.count("\n")
            self.assertTrue(
                any(u["start_line"] <= b_start and u["end_line"] >= b_end for u in units),
                f"prompt block lines {b_start}-{b_end} split across units",
            )
        self.assertTrue(lines[0].startswith("# "))

    def test_domain_assignments_declared_not_lexical_and_alias_matcher_removed(self):
        self.assertFalse(hasattr(rr, "search_aliases"))
        self.assertFalse(hasattr(ka, "director_search"))
        for md in (REPO / "references").rglob("*.md"):
            text = md.read_text(encoding="utf-8")
            self.assertNotIn("检索用语：", text, str(md))
        import subprocess
        proc = subprocess.run(
            [sys.executable, str(REPO / "scripts/h3av.py"), "knowledge", "search", "--director", "test"],
            cwd=REPO, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)


@unittest.skipIf(np is None, "numpy not installed")
class SemanticSearchPolicyTests(unittest.TestCase):
    def _write_index(self, root: Path, units: list[dict], vecs):
        root.mkdir(parents=True, exist_ok=True)
        graph = HNSWIndex(vecs, m=8, ef_construction=64, ef_search=32)
        graph.save(root / "graph.npz", root / "graph.json")
        (root / "units.json").write_text(json.dumps(units, ensure_ascii=False), encoding="utf-8")
        fp, _ = ks.corpus_fingerprint()
        manifest = {"schema": ks.INDEX_MANIFEST_SCHEMA, "fingerprint": fp,
                    "index_compat": ks.index_compat(), "units": len(units), "files": {}}
        (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def test_not_built_stale_filtering_and_l3_exclusion(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            missing = base / "missing"
            out = ks.semantic_search(["alpha"], index_path=missing, embedder=_FakeEmbedder(),
                                     auto_refresh=False)
            self.assertEqual(out["status"], "INDEX_NOT_BUILT")

            # Pick real units from an L3 excluded file and an available multi-domain file.
            all_units = ks.extract_units(include_body=True)
            l3_units = [u for u in all_units if u["path"] == "references/style-packs/ink-wash-wuxia.md"][:2]
            ok_units = [u for u in all_units if u["path"] == "core/quality/mv-directing.md"][:3]
            self.assertTrue(l3_units and len(ok_units) >= 2)
            chosen = l3_units + ok_units
            vecs = np.array([_topic_vector("alpha ink" if i < 2 else "alpha camera") for i in range(len(chosen))])
            for u in chosen:
                u["domains"] = list(dict.fromkeys(u["domains"] + ["camera"]))

            idir = base / "idx"
            self._write_index(idir, [{k: v for k, v in u.items() if k != "_embed_text"} for u in chosen], vecs)
            res = ks.semantic_search(["alpha ink"], index_path=idir, embedder=_FakeEmbedder(),
                                     auto_refresh=False)
            self.assertEqual(res["status"], "OK")
            returned_paths = {r["path"] for r in res["results"]}
            self.assertNotIn("references/style-packs/ink-wash-wuxia.md", returned_paths)
            self.assertIn("L3.ink_wash_wuxia", res["excluded_skipped"])
            self.assertTrue(all(r["state"] != "excluded" for r in res["results"]))
            self.assertTrue(all(len(r["matched_queries"]) == 1 for r in res["results"]))

            # Multi-intent merges by unit and records each matching intent (RRF fusion).
            multi = ks.semantic_search(["alpha ink", "camera"], index_path=idir, embedder=_FakeEmbedder(),
                                       auto_refresh=False)
            self.assertEqual(multi["status"], "OK")
            ids = [r["unit_id"] for r in multi["results"]]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertTrue(any(len(r["matched_queries"]) >= 2 for r in multi["results"]))

            # Domain filter accepts both domain id and Chinese display name.
            by_id = ks.semantic_search(["alpha"], index_path=idir, embedder=_FakeEmbedder(), domains=["camera"], auto_refresh=False)
            by_name = ks.semantic_search(["alpha"], index_path=idir, embedder=_FakeEmbedder(), domains=["摄影设计"], auto_refresh=False)
            self.assertEqual({r["unit_id"] for r in by_id["results"]}, {r["unit_id"] for r in by_name["results"]})
            self.assertTrue(by_id["results"])
            with self.assertRaises(ValueError):
                ks.semantic_search(["alpha"], index_path=idir, embedder=_FakeEmbedder(), domains=["不存在的域"], auto_refresh=False)

            # Stale fingerprint is reported explicitly when auto-refresh is disabled.
            manifest = json.loads((idir / "manifest.json").read_text(encoding="utf-8"))
            manifest["fingerprint"] = "0" * 64
            (idir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            stale = ks.semantic_search(["alpha"], index_path=idir, embedder=_FakeEmbedder(), auto_refresh=False)
            self.assertEqual(stale["status"], "INDEX_STALE")


if __name__ == "__main__":
    unittest.main()
